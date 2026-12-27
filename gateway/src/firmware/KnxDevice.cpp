#include "firmware/KnxDevice.hpp"

#include <driver/gpio.h>
#include <esp_adc/adc_cali_scheme.h>
#include <esp_log.h>
#include <esp_system.h>
#include <esp_task_wdt.h>
#include <esp_timer.h>
#include <led_strip.h>

#include "device/ButtonLadder.hpp"
#include "device/StatusLeds.hpp"
#include "firmware/Application.hpp"
#include "firmware/NetworkServices.hpp"
#include "firmware/RuntimeState.hpp"

namespace gateway::firmware {
namespace {

constexpr const char* log_tag = "knx";

std::uint32_t now_ms() {
    return static_cast<std::uint32_t>(esp_timer_get_time() / 1000);
}

// 3-pixel SK6805-EC15 chain on D0/GPIO0: pixel 0 = D1 (STATUS), pixel 1 = D2
// (KNX), pixel 2 = D3 (DALI).
led_strip_handle_t status_strip = nullptr;

void show(const device::LedColours& colours) {
    if (!status_strip) {
        return;
    }
    for (std::size_t i = 0; i < colours.size(); ++i) {
        led_strip_set_pixel(status_strip, i, colours[i].r, colours[i].g, colours[i].b);
    }
    led_strip_refresh(status_strip);
}

}

KnxUartPlatform::KnxUartPlatform(uart_port_t uart_num) : Esp32IdfPlatform(uart_num) {}

void KnxUartPlatform::isolate_pins() noexcept {
    // E15: detach UART1 TX/RX and hold both as inputs with weak pull-down so
    // idle-high GPIO16 cannot back-power an unpowered NCN5130 via R9 (1 kOhm).
    const gpio_config_t isolated_in = {
        .pin_bit_mask = (1ULL << board::knx_tx) | (1ULL << board::knx_rx),
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_ENABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&isolated_in);
}

void KnxUartPlatform::set_isolated(bool isolated) {
    if (isolated) {
        isolated_ = true;
        closeUart();
        isolate_pins();
        return;
    }
    isolated_ = false;
    gpio_pulldown_dis(board::knx_tx);
    gpio_pulldown_dis(board::knx_rx);
    setupUart();
    flushUart();
}

void KnxUartPlatform::setupUart() {
    if (isolated_) {
        isolate_pins();
        return;
    }
    Esp32IdfPlatform::setupUart();
}

KnxDevice::KnxDevice(Queue<control::Command>& commands, Queue<control::StatusEvent>& statuses,
                     Queue<config::Configuration>& configuration, Queue<commissioning::Snapshot>& snapshots,
                     Queue<commissioning::InputSnapshot>& input_snapshots, dali::bus::SupplyGate& supply_gate,
                     NetworkServices* net) noexcept
    : commands_(commands),
      statuses_(statuses),
      configuration_(configuration),
      snapshots_(snapshots),
      input_snapshots_(input_snapshots),
      hooks_{
          [](void* ctx, const control::Command& command) {
              return static_cast<KnxDevice*>(ctx)->commands_.try_push(command);
          },
          [](void* ctx) { return static_cast<KnxDevice*>(ctx)->statuses_.pop(0); },
          [](void* ctx, const config::Configuration& config) {
              return static_cast<KnxDevice*>(ctx)->configuration_.overwrite(config);
          },
          [](void* ctx) { return static_cast<KnxDevice*>(ctx)->drain_snapshots(); },
          [](void* ctx) { return static_cast<KnxDevice*>(ctx)->drain_input_snapshots(); },
          [](void*, const char* message) { ESP_LOGW(log_tag, "%s", message); },
          this,
      },
      app_(knx_, hooks_),
      supply_gate_(supply_gate),
      net_(net) {
    led_strip_config_t strip_config = {};
    strip_config.strip_gpio_num = board::led_data;
    strip_config.max_leds = board::led_count;
    strip_config.led_model = LED_MODEL_WS2812;
    strip_config.color_component_format = LED_STRIP_COLOR_COMPONENT_FMT_GRB;
    led_strip_rmt_config_t rmt_config = {};
    rmt_config.clk_src = RMT_CLK_SRC_DEFAULT;
    rmt_config.resolution_hz = 10 * 1000 * 1000;
    rmt_config.mem_block_symbols = 48;
    if (led_strip_new_rmt_device(&strip_config, &rmt_config, &status_strip) != ESP_OK) {
        ESP_LOGW(log_tag, "status LED strip unavailable");
    }
}

void KnxDevice::init_button_adc() {
    const adc_oneshot_unit_init_cfg_t unit_cfg = {
        .unit_id = board::button_adc_unit,
        .clk_src = ADC_DIGI_CLK_SRC_DEFAULT,
        .ulp_mode = ADC_ULP_MODE_DISABLE,
    };
    if (adc_oneshot_new_unit(&unit_cfg, &adc_) != ESP_OK) {
        ESP_LOGW(log_tag, "button ladder ADC unavailable");
        return;
    }
    const adc_oneshot_chan_cfg_t chan_cfg = {
        .atten = ADC_ATTEN_DB_12,
        .bitwidth = ADC_BITWIDTH_DEFAULT,
    };
    adc_oneshot_config_channel(adc_, board::button_adc_channel, &chan_cfg);
    const adc_cali_curve_fitting_config_t cali_cfg = {
        .unit_id = board::button_adc_unit,
        .chan = board::button_adc_channel,
        .atten = ADC_ATTEN_DB_12,
        .bitwidth = ADC_BITWIDTH_DEFAULT,
    };
    adc_cali_create_scheme_curve_fitting(&cali_cfg, &adc_cali_);
}

device::Buttons KnxDevice::read_buttons() {
    if (!adc_) {
        return {};
    }
    int raw = 0;
    if (adc_oneshot_read(adc_, board::button_adc_channel, &raw) != ESP_OK) {
        return {};
    }
    int mv = (raw * 3300) / 4095;
    if (adc_cali_) {
        adc_cali_raw_to_voltage(adc_cali_, raw, &mv);
    }
    return device::classify_ladder(static_cast<std::uint16_t>(mv < 0 ? 0 : mv));
}

void KnxDevice::run() {
    // The DALI supply pin starts released (Hi-Z): on v3 the LM5180 stays off
    // (EN needs a driven HIGH) and on v2 the REM3 defaults on - both harmless
    // until DaliSupplyController classifies the bus and picks a drive level.
    const gpio_config_t supply_ctrl = {
        .pin_bit_mask = 1ULL << board::dali_supply_off,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&supply_ctrl);

    // PCB pulls NCN_SAVEB up to +3V3_TRX via 10 kOhm; leave the MCU pull-up
    // off so an unpowered NCN5130 is not back-powered through SAVEB (E14/E15).
    const gpio_config_t saveb_in = {
        .pin_bit_mask = 1ULL << board::ncn_saveb,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&saveb_in);

    init_button_adc();
    platform_.knxUartPins(static_cast<std::int8_t>(board::knx_rx), static_cast<std::int8_t>(board::knx_tx));
    platform_.knxUartBaudRate(board::knx_baud);
    (void)poll_bus_supervisor(now_ms(), false);
    app_.start();
    esp_task_wdt_add(nullptr);

    for (;;) {
        esp_task_wdt_reset();
        const auto now = now_ms();
        update_led(now);
        app_.loop();
        handle_button(now);
        vTaskDelay(1);
    }
}

commissioning::Snapshot KnxDevice::drain_snapshots() {
    while (const auto snapshot = snapshots_.pop(0)) {
        latest_snapshot_ = *snapshot;
    }
    return latest_snapshot_;
}

commissioning::InputSnapshot KnxDevice::drain_input_snapshots() {
    while (const auto snapshot = input_snapshots_.pop(0)) {
        latest_input_snapshot_ = *snapshot;
    }
    return latest_input_snapshot_;
}

void KnxDevice::handle_button(std::uint32_t now) {
    switch (panel_.sample(read_buttons(), now)) {
    case device::Gesture::Reboot:
        ESP_LOGW(log_tag, "RESET tapped: reboot");
        esp_restart();
    case device::Gesture::ToggleProgMode:
        knx_.toggleProgMode();
        break;
    case device::Gesture::FactoryReset:
        ESP_LOGW(log_tag, "both buttons held: factory reset");
        factory_reset();
    case device::Gesture::NextPage:
        runtime_state().next_oled_page(now);
        break;
    case device::Gesture::WifiSetup:
        ESP_LOGI(log_tag, "SCROLL held 5s: starting WiFi SoftAP setup portal");
        if (net_) {
            net_->start_wifi_setup_portal();
        }
        break;
    case device::Gesture::None:
        break;
    }
}

void KnxDevice::apply_supply_pin(device::SupplyPin pin) noexcept {
    if (pin == supply_pin_) {
        return;
    }
    supply_pin_ = pin;
    if (pin == device::SupplyPin::Release) {
        const gpio_config_t released = {
            .pin_bit_mask = 1ULL << board::dali_supply_off,
            .mode = GPIO_MODE_INPUT,
            .pull_up_en = GPIO_PULLUP_DISABLE,
            .pull_down_en = GPIO_PULLDOWN_DISABLE,
            .intr_type = GPIO_INTR_DISABLE,
        };
        gpio_config(&released);
        return;
    }
    const gpio_config_t driven = {
        .pin_bit_mask = 1ULL << board::dali_supply_off,
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_ENABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&driven);
    gpio_set_level(board::dali_supply_off, pin == device::SupplyPin::DriveHigh ? 1 : 0);
}

device::KnxBusActions KnxDevice::poll_bus_supervisor(std::uint32_t now, bool allow_link_reset) {
    const bool saveb_high = gpio_get_level(board::ncn_saveb) != 0;
    const bool rx_pin_high = gpio_get_level(board::dali_rx) != 0;
    const bool bus_idle_high = board::dali_invert_rx ? !rx_pin_high : rx_pin_high;
    const auto actions = bus_supervisor_.sample({.saveb_high = saveb_high}, now);

    if (actions.flush_power_loss) {
        runtime_state().on_power_fail_saveb(now);
    }
    if (actions.isolate_uart) {
        ESP_LOGW(log_tag, "SAVEB low: isolating KNX UART pins");
        platform_.set_isolated(true);
    } else if (actions.restore_uart) {
        ESP_LOGI(log_tag, "SAVEB restored: re-enabling KNX UART");
        platform_.set_isolated(false);
        if (allow_link_reset) {
            if (auto* link = bau_.getDataLinkLayer()) {
                link->reset();
            }
        }
    }

    const auto net_cfg = runtime_state().network_config();
    const auto supply = supply_ctl_.sample(
        {
            .bus_high = bus_idle_high,
            .variant = static_cast<device::SupplyVariant>(net_cfg.hardware_variant),
            .mode = net_cfg.internal_dali_psu_enabled ? device::SupplyMode::Auto
                                                     : device::SupplyMode::ForceOff,
            .allow_probe = supply_gate_.probe_allowed(now),
            .reset_request = runtime_state().consume_psu_reset_request(),
            .now_ms = now,
        });
    apply_supply_pin(supply.pin);
    // ProbeOff must report "off": the rail is down for <=probe_off_ms and no
    // frame may start inside that window. Starting the probe itself is already
    // serialized by SupplyGate::probe_allowed() (busy count + ready).
    supply_gate_.set_supply_on(supply.phase == device::SupplyPhase::Internal,
                               supply.settle_until_ms);
    dali_led_state_ = supply.led;
    runtime_state().set_dali_supply_state(static_cast<std::uint8_t>(supply.phase), supply.bus_powered,
                                          supply.phase == device::SupplyPhase::External,
                                          static_cast<std::uint8_t>(supply.resolved));
    if (supply.just_enabled) {
        ESP_LOGI(log_tag, "DALI bus powered by internal supply (%s)",
                 device::supply_variant_name(supply.resolved));
    }
    if (supply.just_short) {
        runtime_state().log().record(diagnostics::LogSource::Dali, diagnostics::LogSeverity::Critical,
                                     diagnostics::ErrorCode::DaliBusShort, diagnostics::no_address,
                                     "DALI bus short/unpowered; internal supply OFF (back-off retry)", now);
    }
    if (supply.just_external) {
        runtime_state().log().record(diagnostics::LogSource::Dali, diagnostics::LogSeverity::Info,
                                     diagnostics::ErrorCode::DaliExternalSupply, diagnostics::no_address,
                                     "external DALI bus supply detected; internal stays OFF", now);
    }
    if (supply.just_external_lost) {
        runtime_state().log().record(diagnostics::LogSource::Dali, diagnostics::LogSeverity::Error,
                                     diagnostics::ErrorCode::DaliNoPower, diagnostics::no_address,
                                     "External DALI bus power absent", now);
    }
    return actions;
}

void KnxDevice::update_led(std::uint32_t now) {
    const auto actions = poll_bus_supervisor(now, true);
    device::DeviceStatus status;
    status.knx_bus_ok = actions.knx_bus_ok;
    status.dali = dali_led_state_;
    status.knx_prog_mode = knx_.progMode();
    if (status.dali == device::DaliState::Ok) {
        for (const auto byte : latest_snapshot_.faulty) {
            if (byte != 0) {
                status.dali = device::DaliState::GearFault;
                break;
            }
        }
    }
    status.wifi = runtime_state().oled_state().wifi_state;
    status.hint = panel_.hint();
    runtime_state().update_knx_state(knx_.individualAddress(), knx_.configured(), status.knx_prog_mode,
                                     status.knx_bus_ok, status.hint, now);
    const auto colours = device::led_colours(status, now);
    if (!led_written_ || !(colours == shown_)) {
        led_written_ = true;
        shown_ = colours;
        show(colours);
    }
}

}
