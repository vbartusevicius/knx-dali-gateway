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
                     Queue<commissioning::InputSnapshot>& input_snapshots, NetworkServices* net) noexcept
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
    const bool psu_enabled = runtime_state().network_config().internal_dali_psu_enabled;
    const gpio_config_t supply_ctrl = {
        .pin_bit_mask = 1ULL << board::dali_supply_off,
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_ENABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&supply_ctrl);
    gpio_set_level(board::dali_supply_off, psu_enabled ? 0 : 1);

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

device::KnxBusActions KnxDevice::poll_bus_supervisor(std::uint32_t now, bool allow_link_reset) {
    const bool saveb_high = gpio_get_level(board::ncn_saveb) != 0;
    const bool rx_pin_high = gpio_get_level(board::dali_rx) != 0;
    const bool bus_idle_high = board::dali_invert_rx ? !rx_pin_high : rx_pin_high;
    const auto actions = bus_supervisor_.sample(
        {
            .saveb_high = saveb_high,
            .dali_bus_idle_high = bus_idle_high,
            .internal_dali_psu_enabled = runtime_state().network_config().internal_dali_psu_enabled,
            .reset_psu_trip = runtime_state().consume_psu_reset_request(),
        },
        now);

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

    gpio_set_level(board::dali_supply_off, actions.psu.supply_off_gpio ? 1 : 0);
    if (actions.psu.just_tripped_short) {
        runtime_state().log().record(diagnostics::LogSource::Dali, diagnostics::LogSeverity::Critical,
                                     diagnostics::ErrorCode::DaliBusShort, diagnostics::no_address,
                                     "DALI bus short >=80ms; internal supply latched OFF", now);
    } else if (actions.psu.just_lost_external_power) {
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
    status.dali = actions.psu.dali_led_state;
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
