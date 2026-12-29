#include <cstring>
#include <vector>

#include <unity.h>

#include "dali/Commands.hpp"
#include "dali/TracingTransport.hpp"
#include "device/OledDisplay.hpp"
#include "device/OledPanel.hpp"
#include "diagnostics/DaliDebugTrace.hpp"
#include "diagnostics/DiagnosticLog.hpp"
#include "diagnostics/ErrorCode.hpp"
#include "lighting/LampFinder.hpp"
#include "lighting/LightingService.hpp"
#include "network/ApiCodec.hpp"
#include "network/HaDiscovery.hpp"
#include "network/NetworkConfig.hpp"
#include "unit/test_lighting/Fakes.hpp"

namespace {

using namespace gateway;

class MemoryLogBackend final : public diagnostics::LogBackend {
public:
    std::vector<std::uint8_t> blob;
    unsigned saves = 0;

    bool load(void* data, std::size_t size) noexcept override {
        if (blob.size() != size) {
            return false;
        }
        std::memcpy(data, blob.data(), size);
        return true;
    }

    bool save(const void* data, std::size_t size) noexcept override {
        blob.resize(size);
        std::memcpy(blob.data(), data, size);
        ++saves;
        return true;
    }
};

void test_error_catalog_has_descriptive_entries() {
    std::size_t count = 0;
    const auto* items = diagnostics::error_catalog(count);
    TEST_ASSERT_NOT_NULL(items);
    TEST_ASSERT_GREATER_OR_EQUAL_UINT32(25, count);
    const auto& lamp = diagnostics::describe_error(diagnostics::ErrorCode::DaliLampFailure);
    TEST_ASSERT_EQUAL_STRING("DALI_LAMP_FAILURE", lamp.symbol);
    TEST_ASSERT_TRUE(std::strlen(lamp.description) > 15);
    TEST_ASSERT_TRUE(std::strlen(lamp.remedy) > 15);
}

void test_diagnostic_log_persists_coalesces_and_backfills_epoch() {
    MemoryLogBackend backend;
    diagnostics::DiagnosticLog log{&backend};

    log.record(diagnostics::LogSource::Dali, diagnostics::LogSeverity::Error,
               diagnostics::ErrorCode::DaliLampFailure, 7, "A07 lamp open", 1'000);
    TEST_ASSERT_EQUAL_UINT32(1, log.size());
    TEST_ASSERT_EQUAL_UINT32(1, backend.saves);
    TEST_ASSERT_EQUAL_UINT64(0, log.latest()->epoch_ms);

    // Identical error within 30 s coalesces into the same entry and increments count.
    log.record(diagnostics::LogSource::Dali, diagnostics::LogSeverity::Error,
               diagnostics::ErrorCode::DaliLampFailure, 7, "A07 lamp open retry", 5'000);
    TEST_ASSERT_EQUAL_UINT32(1, log.size());
    TEST_ASSERT_EQUAL_UINT16(2, log.latest()->count);

    // Syncing wall clock backfills epoch_ms on earlier unsynced boot entries.
    log.sync_wall_clock(1'728'000'010'000ULL, 10'000);
    TEST_ASSERT_TRUE(log.clock_synced());
    TEST_ASSERT_EQUAL_UINT64(1'728'000'005'000ULL, log.latest()->epoch_ms);
    (void)log.flush_to_storage();

    // Reload into a fresh instance to verify power-loss persistence.
    diagnostics::DiagnosticLog restored{&backend};
    TEST_ASSERT_TRUE(restored.load_from_storage());
    TEST_ASSERT_EQUAL_UINT32(1, restored.size());
    TEST_ASSERT_EQUAL_UINT16(2, restored.latest()->count);
    TEST_ASSERT_EQUAL_UINT16(7, restored.latest()->address);
    TEST_ASSERT_EQUAL(static_cast<int>(diagnostics::ErrorCode::DaliLampFailure),
                      static_cast<int>(restored.latest()->code));
}

void test_diagnostic_log_ring_buffer_wraps_cleanly() {
    diagnostics::DiagnosticLog log;
    for (unsigned i = 0; i < 80; ++i) {
        log.record(diagnostics::LogSource::Knx, diagnostics::LogSeverity::Warning,
                   diagnostics::ErrorCode::KnxCommandQueueFull, static_cast<std::uint16_t>(i), "burst",
                   i * 100);
    }
    TEST_ASSERT_EQUAL_UINT32(diagnostics::DiagnosticLog::capacity, log.size());
    TEST_ASSERT_EQUAL_UINT16(16, log.entry_oldest_first(0).address);
    TEST_ASSERT_EQUAL_UINT16(79, log.latest()->address);
}

void test_dali_debug_trace_decodes_frames_and_auto_triggers() {
    diagnostics::DaliDebugTrace trace;
    trace.stop_session();
    trace.set_auto_trigger_from_dali(true);
    TEST_ASSERT_FALSE(trace.active());

    // Normal OK command while stopped does not trigger capture.
    trace.record(diagnostics::TraceKind::Command16, 0xFE80, 16, false, dali::TransportStatus::Ok, false, 0, 0,
                 100);
    TEST_ASSERT_FALSE(trace.active());

    // Unsolicited 24-bit DALI-2 input event automatically starts the debug session!
    trace.record(diagnostics::TraceKind::UnsolicitedEvent24, 0x060155, 24, false, dali::TransportStatus::Ok,
                 false, 0, 1'728'000'000'000ULL, 250);
    TEST_ASSERT_TRUE(trace.active());
    TEST_ASSERT_EQUAL_UINT32(1, trace.size());

    diagnostics::DecodedTrace dec{};
    diagnostics::decode_trace_entry(trace.entry_oldest_first(0), dec);
    TEST_ASSERT_EQUAL_STRING("DEV03/I01", dec.target.data());
    TEST_ASSERT_EQUAL_STRING("PART103_EVENT", dec.mnemonic.data());

    // Record a QUERY_STATUS with lamp failure bit set (0x02).
    trace.record(diagnostics::TraceKind::Query16, 0x0F90, 16, false, dali::TransportStatus::Ok, true, 0x06,
                 1'728'000'000'100ULL, 350);
    diagnostics::decode_trace_entry(trace.entry_oldest_first(1), dec);
    TEST_ASSERT_EQUAL_STRING("A07", dec.target.data());
    TEST_ASSERT_EQUAL_STRING("QUERY_STATUS", dec.mnemonic.data());
    TEST_ASSERT_NOT_NULL(std::strstr(dec.detail.data(), "lampFail=1"));

    // 24-bit Part 103 IDENTIFY_DEVICE & Part 303/304 timer/hysteresis opcodes.
    trace.record(diagnostics::TraceKind::DeviceCommand24, 0x05FE00, 24, true, dali::TransportStatus::Ok,
                 false, 0, 1'728'000'000'200ULL, 400);
    diagnostics::decode_trace_entry(trace.entry_oldest_first(2), dec);
    TEST_ASSERT_EQUAL_STRING("DEV02", dec.target.data());
    TEST_ASSERT_EQUAL_STRING("DEV_IDENTIFY_DEVICE", dec.mnemonic.data());

    trace.record(diagnostics::TraceKind::DeviceCommand24, 0x030021, 24, true, dali::TransportStatus::Ok,
                 false, 0, 1'728'000'000'300ULL, 450);
    diagnostics::decode_trace_entry(trace.entry_oldest_first(3), dec);
    TEST_ASSERT_EQUAL_STRING("DEV01/I00", dec.target.data());
    TEST_ASSERT_EQUAL_STRING("OCC_SET_HOLD_TIMER", dec.mnemonic.data());

    trace.record(diagnostics::TraceKind::DeviceCommand24, 0x030131, 24, true, dali::TransportStatus::Ok,
                 false, 0, 1'728'000'000'400ULL, 500);
    diagnostics::decode_trace_entry(trace.entry_oldest_first(4), dec);
    TEST_ASSERT_EQUAL_STRING("DEV01/I01", dec.target.data());
    TEST_ASSERT_EQUAL_STRING("LIGHT_SET_HYSTERESIS", dec.mnemonic.data());

    // 16-bit DALI-2 extended fade time & save persistent variables opcodes.
    trace.record(diagnostics::TraceKind::Command16, 0x0930, 16, true, dali::TransportStatus::Ok, false, 0,
                 1'728'000'000'500ULL, 550);
    diagnostics::decode_trace_entry(trace.entry_oldest_first(5), dec);
    TEST_ASSERT_EQUAL_STRING("A04", dec.target.data());
    TEST_ASSERT_EQUAL_STRING("SET_EXTENDED_FADE", dec.mnemonic.data());

    trace.record(diagnostics::TraceKind::Command16, 0x0922, 16, true, dali::TransportStatus::Ok, false, 0,
                 1'728'000'000'600ULL, 600);
    diagnostics::decode_trace_entry(trace.entry_oldest_first(6), dec);
    TEST_ASSERT_EQUAL_STRING("SAVE_PERSISTENT_VARS", dec.mnemonic.data());
}

void test_tracing_transport_logs_collisions_and_gear_faults() {
    testing::FakeDaliTransport raw;
    diagnostics::DaliDebugTrace trace;
    diagnostics::DiagnosticLog log;
    dali::TracingTransport traced{raw, trace, log, []() -> std::uint32_t { return 4200; }};

    raw.next_status = {dali::TransportStatus::Ok, std::uint8_t{0x03}};  // gear + lamp fault
    const auto st = traced.query_status(*dali::ShortAddress::from(3));
    TEST_ASSERT_EQUAL(static_cast<int>(dali::TransportStatus::Ok), static_cast<int>(st.status));
    TEST_ASSERT_EQUAL_UINT32(2, log.size());
    TEST_ASSERT_EQUAL(static_cast<int>(diagnostics::ErrorCode::DaliGearFailure),
                      static_cast<int>(log.latest()->code));
    TEST_ASSERT_EQUAL_UINT32(1, trace.size());
}

void test_oled_display_renders_both_128x64_and_64x128_geometries() {
    device::OledSystemState state{};
    state.knx_individual_address = 0x1114;  // 1.1.20
    state.present_gear_count = 12;
    state.active_lamp_count = 8;

    device::OledDisplay disp64{device::OledGeometry::Oled128x64};
    TEST_ASSERT_EQUAL_UINT8(128, disp64.width());
    TEST_ASSERT_EQUAL_UINT8(64, disp64.height());
    TEST_ASSERT_EQUAL_UINT32(1024, disp64.framebuffer_bytes());
    disp64.render(state, 100);
    TEST_ASSERT_TRUE(disp64.pixel(1, 0));

    // When asleep, first next_page() tap wakes on Overview without skipping to Page 2!
    disp64.set_page(device::OledPage::DaliMatrix, 100);
    TEST_ASSERT_TRUE(disp64.sleeping(70'000));
    disp64.next_page(70'000);
    TEST_ASSERT_FALSE(disp64.sleeping(70'000));
    TEST_ASSERT_EQUAL(static_cast<int>(device::OledPage::Overview), static_cast<int>(disp64.page()));

    // New ballast fault while asleep automatically wakes the screen to Overview!
    TEST_ASSERT_TRUE(disp64.sleeping(140'000));
    state.faulty_gear_count = 1;
    state.gear_faulty.set(7);
    disp64.render(state, 140'000);
    TEST_ASSERT_FALSE(disp64.sleeping(140'000));

    device::OledDisplay disp_portrait{device::OledGeometry::Oled64x128};
    TEST_ASSERT_EQUAL_UINT8(64, disp_portrait.width());
    TEST_ASSERT_EQUAL_UINT8(128, disp_portrait.height());
    TEST_ASSERT_EQUAL_UINT32(1024, disp_portrait.framebuffer_bytes());
    for (unsigned p = 0; p < device::oled_page_count; ++p) {
        disp_portrait.render(state, 200 + p * 10);
        disp_portrait.next_page(200 + p * 10);
    }
    TEST_ASSERT_EQUAL(static_cast<int>(device::OledPage::Overview), static_cast<int>(disp_portrait.page()));
}

void test_ha_discovery_and_mqtt_command_codec() {
    char topic[128]{};
    char payload[640]{};
    const auto ch = *dali::ShortAddress::from(5);
    dali::ColourCapabilities caps{};
    caps.tc_capable = true;
    caps.rgbwaf_channels = 3;

    TEST_ASSERT_GREATER_THAN_UINT32(
        0, network::format_ha_channel_discovery_topic("homeassistant", "gw01", ch, topic, sizeof(topic)));
    TEST_ASSERT_EQUAL_STRING("homeassistant/light/gw01_ch05/config", topic);

    TEST_ASSERT_GREATER_THAN_UINT32(
        0, network::format_ha_channel_discovery_payload("knx_dali", "gw01", ch, caps, payload,
                                                        sizeof(payload), "192.168.1.42", "26.10.15.1915"));
    TEST_ASSERT_NOT_NULL(std::strstr(payload, "\"rgb\",\"color_temp\",\"brightness\""));
    TEST_ASSERT_NOT_NULL(std::strstr(payload, "\"via_device\":\"gw01\""));
    TEST_ASSERT_NOT_NULL(std::strstr(payload, "\"ids\":[\"gw01_ch05\"]"));
    TEST_ASSERT_NOT_NULL(std::strstr(payload, "\"cu\":\"http://192.168.1.42/?ch=5\""));
    TEST_ASSERT_NOT_NULL(std::strstr(payload, "\"sw\":\"26.10.15.1915\""));

    network::HaDeviceMeta meta{"knx_dali", "gw01", "192.168.1.42", "26.10.15.1915"};
    TEST_ASSERT_GREATER_THAN_UINT32(
        0, network::format_ha_gateway_power_discovery_payload(meta, payload, sizeof(payload)));
    TEST_ASSERT_NOT_NULL(std::strstr(payload, "\"cu\":\"http://192.168.1.42/\""));
    TEST_ASSERT_NOT_NULL(std::strstr(payload, "total_power_w"));

    TEST_ASSERT_GREATER_THAN_UINT32(
        0, network::format_ha_channel_fault_discovery_payload(meta, ch, payload, sizeof(payload)));
    TEST_ASSERT_NOT_NULL(std::strstr(payload, "\"via_device\":\"gw01\""));
    TEST_ASSERT_NOT_NULL(std::strstr(payload, "\"dev_cla\":\"problem\""));

    const char* msg = "{\"state\":\"ON\",\"brightness\":190}";
    const auto cmd =
        network::parse_mqtt_command("knx_dali", "knx_dali/light/ch05/set", msg, std::strlen(msg));
    TEST_ASSERT_TRUE(cmd.has_value());
    TEST_ASSERT_TRUE(std::holds_alternative<control::SetLevel>(*cmd));
    const auto& set_lvl = std::get<control::SetLevel>(*cmd);
    TEST_ASSERT_EQUAL_UINT8(5, set_lvl.address.as_short()->value());
    TEST_ASSERT_EQUAL_UINT8(190, set_lvl.level.value());

    char ap_ssid[33]{};
    network::format_unique_ap_ssid("f5aa11f", ap_ssid, sizeof(ap_ssid));
    TEST_ASSERT_EQUAL_STRING("KNX-DALI-SETUP-f5aa11f", ap_ssid);

    char node_id[33]{};
    network::format_unique_node_id("knx-dali-gw", "f5aa11f", node_id, sizeof(node_id));
    TEST_ASSERT_EQUAL_STRING("knx-dali-gw-f5aa11f", node_id);
}

void test_api_codec_and_reconnect_backoff() {
    const char* json =
        "{\"action\":\"configure_gear\",\"index\":4,\"min_level\":15,\"max_level\":240,\"fade_time\":3,"
        "\"extended_fade_time\":34,\"fast_fade_time\":8}";
    const auto cmd = network::parse_api_command_json(json, std::strlen(json));
    TEST_ASSERT_TRUE(cmd.has_value());
    TEST_ASSERT_TRUE(std::holds_alternative<control::ConfigureGear>(*cmd));
    const auto& cfg_cmd = std::get<control::ConfigureGear>(*cmd);
    TEST_ASSERT_EQUAL_UINT8(4, cfg_cmd.address.value());
    TEST_ASSERT_EQUAL_UINT8(15, cfg_cmd.config.min_level);
    TEST_ASSERT_EQUAL_UINT8(240, cfg_cmd.config.max_level);
    TEST_ASSERT_EQUAL_UINT8(3, cfg_cmd.config.fade_time);
    TEST_ASSERT_EQUAL_UINT8(34, cfg_cmd.config.extended_fade_time);
    TEST_ASSERT_EQUAL_UINT8(8, cfg_cmd.config.fast_fade_time);

    const char* cfg_in_json =
        "{\"action\":\"configure_input\",\"index\":1,\"instance\":0,\"enabled\":true,"
        "\"event_priority\":3,\"event_filter\":27,\"hold_timer\":12,\"report_timer\":30,"
        "\"deadtime_timer\":4}";
    const auto cfg_in = network::parse_api_command_json(cfg_in_json, std::strlen(cfg_in_json));
    TEST_ASSERT_TRUE(cfg_in.has_value());
    TEST_ASSERT_TRUE(std::holds_alternative<control::ConfigureInputInstance>(*cfg_in));
    const auto& ci = std::get<control::ConfigureInputInstance>(*cfg_in);
    TEST_ASSERT_EQUAL_UINT8(1, ci.address.value());
    TEST_ASSERT_EQUAL_UINT8(0, ci.instance);
    TEST_ASSERT_EQUAL_UINT8(1, ci.config.enabled);
    TEST_ASSERT_EQUAL_UINT8(3, ci.config.event_priority);
    TEST_ASSERT_EQUAL_UINT32(27, ci.config.event_filter);
    TEST_ASSERT_EQUAL_UINT8(12, ci.config.hold_timer);
    TEST_ASSERT_EQUAL_UINT8(30, ci.config.report_timer);
    TEST_ASSERT_EQUAL_UINT8(4, ci.config.deadtime_timer);

    const char* id_gear_json = "{\"action\":\"identify\",\"index\":3}";
    const auto id_gear = network::parse_api_command_json(id_gear_json, std::strlen(id_gear_json));
    TEST_ASSERT_TRUE(id_gear.has_value());
    TEST_ASSERT_TRUE(std::holds_alternative<control::IdentifyDevice>(*id_gear));
    TEST_ASSERT_EQUAL_UINT8(3, std::get<control::IdentifyDevice>(*id_gear).address.value());

    const char* id_input_json = "{\"action\":\"identify_input\",\"index\":2}";
    const auto id_input = network::parse_api_command_json(id_input_json, std::strlen(id_input_json));
    TEST_ASSERT_TRUE(id_input.has_value());
    TEST_ASSERT_TRUE(std::holds_alternative<control::IdentifyInputDevice>(*id_input));
    TEST_ASSERT_EQUAL_UINT8(2, std::get<control::IdentifyInputDevice>(*id_input).address.value());

    network::ReconnectBackoff backoff;
    backoff.on_disconnected(1000);
    TEST_ASSERT_FALSE(backoff.should_attempt(1500));
    TEST_ASSERT_TRUE(backoff.should_attempt(2000));
    backoff.mark_attempt(2000);
    TEST_ASSERT_EQUAL_UINT32(2000, backoff.current_delay_ms());
}

void test_lighting_service_queries_and_configures_gear_details() {
    testing::FakeDaliTransport bus;
    testing::MemoryLevelStore store;
    lighting::LightingService service{bus, store};
    const auto ch = *dali::ShortAddress::from(2);
    bus.next_status = {dali::TransportStatus::Ok, std::uint8_t{0x04}};  // arc on

    lighting::GearConfig cfg{};
    cfg.min_level = 20;
    cfg.max_level = 250;
    cfg.fade_time = 4;
    cfg.extended_fade_time = 0x24;   // 5 s (5 x 1 s)
    cfg.fast_fade_time = 8;          // 200 ms (8 x 25 ms)
    cfg.full_power_deciwatts = 200;  // 20.0 W at 100%
    cfg.idle_power_centiwatts = 50;  // 0.50 W idle standby
    cfg.use_manual_power_override = 1;
    const auto res = service.configure_gear(ch, cfg);
    TEST_ASSERT_EQUAL(static_cast<int>(lighting::ControlError::None), static_cast<int>(res.error));
    TEST_ASSERT_EQUAL_UINT8(20, service.gear_details(ch).min_level);
    TEST_ASSERT_EQUAL_UINT8(250, service.gear_details(ch).max_level);
    TEST_ASSERT_EQUAL_UINT8(4, service.gear_details(ch).fade_time);
    TEST_ASSERT_EQUAL_UINT8(0x24, service.gear_details(ch).extended_fade_time);
    TEST_ASSERT_EQUAL_UINT8(8, service.gear_details(ch).fast_fade_time);

    // Verify DALI-2 extended fade (0x30), DT6 fast fade (0xE4), and NVM commit (0x22) were sent twice.
    auto has_cmd_twice = [&](std::uint8_t opcode) {
        for (const auto& w : bus.command_writes) {
            if (w.opcode == opcode && w.twice) {
                return true;
            }
        }
        return false;
    };
    TEST_ASSERT_TRUE(has_cmd_twice(dali::cmd::set_extended_fade_time));
    TEST_ASSERT_TRUE(has_cmd_twice(0xE4U));
    TEST_ASSERT_TRUE(has_cmd_twice(dali::cmd::save_persistent_variables));
    // At arc level 0 (off), effective power is the 0.5 W ballast idle power (5 deciwatts)
    TEST_ASSERT_EQUAL_UINT16(5, service.effective_power_deciwatts(ch));
    // At arc level 254 (100%), effective power is 20.0 W + 0.5 W = 20.5 W (205 deciwatts)
    (void)service.set_level(dali::Address::short_address(ch), *dali::ArcLevel::from(254));
    TEST_ASSERT_EQUAL_UINT16(205, service.effective_power_deciwatts(ch));
}

void test_lamp_finder_blinks_pulses_and_restores_previous_level() {
    lighting::LampFinder finder;
    const auto target = dali::Address::short_address(*dali::ShortAddress::from(9));
    const auto prev = dali::ArcLevel::from(115);

    const auto first = finder.start(target, lighting::FinderMode::BlinkOnOff, prev, 1000, 3000);
    TEST_ASSERT_TRUE(first.has_value());
    TEST_ASSERT_EQUAL_UINT8(254, first->level.value());
    TEST_ASSERT_FALSE(first->restore_final);

    // Next blink step at t=1600 ms -> OFF (0)
    const auto second = finder.poll(1600);
    TEST_ASSERT_TRUE(second.has_value());
    TEST_ASSERT_EQUAL_UINT8(0, second->level.value());

    // Switching to SmoothPulse on the same lamp keeps the original 115 saved level!
    const auto pulse = finder.start(target, lighting::FinderMode::SmoothPulse, second->level, 1800, 3000);
    TEST_ASSERT_TRUE(pulse.has_value());
    TEST_ASSERT_EQUAL_UINT8(254, pulse->level.value());
    const auto pulse2 = finder.poll(2050);
    TEST_ASSERT_TRUE(pulse2.has_value());
    TEST_ASSERT_EQUAL_UINT8(200, pulse2->level.value());

    // Stopping restores the original 115 level!
    const auto stopped = finder.stop();
    TEST_ASSERT_TRUE(stopped.has_value());
    TEST_ASSERT_TRUE(stopped->restore_final);
    TEST_ASSERT_EQUAL_UINT8(115, stopped->level.value());
    TEST_ASSERT_FALSE(finder.active());
}

void test_oled_strategy_supplies_ssd1306_registers_and_dimensions() {
    const auto& s64 = device::select_oled_strategy(device::OledGeometry::Oled128x64);
    TEST_ASSERT_EQUAL_UINT8(128, s64.width());
    TEST_ASSERT_EQUAL_UINT8(64, s64.height());
    TEST_ASSERT_EQUAL_UINT8(0x3F, s64.ssd1306_mux_ratio());
    TEST_ASSERT_EQUAL_UINT8(0x12, s64.ssd1306_com_pins());
    TEST_ASSERT_EQUAL_UINT8(0x14, s64.charge_pump_setting());

    const auto& s64p = device::select_oled_strategy(device::OledGeometry::Oled64x128);
    TEST_ASSERT_EQUAL_UINT8(64, s64p.width());
    TEST_ASSERT_EQUAL_UINT8(128, s64p.height());
    TEST_ASSERT_EQUAL_UINT8(0x3F, s64p.ssd1306_mux_ratio());
    TEST_ASSERT_EQUAL_UINT8(0x12, s64p.ssd1306_com_pins());
    TEST_ASSERT_EQUAL_UINT8(0x12, s64p.charge_pump_setting());

    device::OledSystemState state{};
    state.knx_individual_address = 0x1114;
    state.present_gear_count = 18;
    state.active_lamp_count = 12;
    device::OledDisplay disp_portrait{device::OledGeometry::Oled64x128};
    TEST_ASSERT_EQUAL_UINT32(1024, disp_portrait.framebuffer_bytes());
    for (unsigned p = 0; p < device::oled_page_count; ++p) {
        disp_portrait.render(state, 100 + p * 10);
        TEST_ASSERT_TRUE(disp_portrait.pixel(1, 0));
        disp_portrait.next_page(100 + p * 10);
    }
}

void test_oled_commands_stay_inside_the_controller_command_set() {
    // SSD1312 rev 1.0 table 1-1: 20h knows no mode 0, multiplex has 6 bits, pages are B0h..B7h.
    const auto init = device::oled_panel_init(device::select_oled_strategy(device::OledGeometry::Oled64x128));
    TEST_ASSERT_EQUAL_HEX8(0xA8, init[3]);
    TEST_ASSERT_EQUAL_HEX8(0x3F, init[4]);
    TEST_ASSERT_EQUAL_HEX8(0x8D, init[8]);
    TEST_ASSERT_EQUAL_HEX8(0x12, init[9]);
    TEST_ASSERT_EQUAL_HEX8(0x20, init[10]);
    TEST_ASSERT_EQUAL_HEX8(0x02, init[11]);
    TEST_ASSERT_EQUAL_HEX8(0xA1, init[12]);
    TEST_ASSERT_EQUAL_HEX8(0xB0, device::oled_panel_page_address(0)[0]);
    TEST_ASSERT_EQUAL_HEX8(0xB7, device::oled_panel_page_address(device::oled_panel_pages - 1)[0]);
}

void test_oled_scan_direction_does_not_mirror_the_picture() {
    // QG-6428TSWCG01 example code and U8g2's SSD1312 driver reverse one axis only; the SSD1306 needs both.
    const auto portrait =
        device::oled_panel_init(device::select_oled_strategy(device::OledGeometry::Oled64x128));
    const auto landscape =
        device::oled_panel_init(device::select_oled_strategy(device::OledGeometry::Oled128x64));
    TEST_ASSERT_EQUAL_HEX8(0xC0, portrait[13]);
    TEST_ASSERT_EQUAL_HEX8(0xC8, landscape[13]);
}

void test_oled_reacts_to_knx_loss_once_and_then_stays_usable() {
    device::OledSystemState state{};
    device::OledDisplay display{device::OledGeometry::Oled64x128};
    display.render(state, 100);
    display.set_page(device::OledPage::DaliMatrix, 200);

    state.knx_bus_ok = false;
    display.render(state, 70'000);
    TEST_ASSERT_FALSE(display.sleeping(70'000));
    TEST_ASSERT_EQUAL(static_cast<int>(device::OledPage::Overview), static_cast<int>(display.page()));

    display.set_page(device::OledPage::DaliMatrix, 71'000);
    display.render(state, 72'000);
    TEST_ASSERT_EQUAL(static_cast<int>(device::OledPage::DaliMatrix), static_cast<int>(display.page()));
    display.render(state, 140'000);
    TEST_ASSERT_TRUE(display.sleeping(140'000));
}

void test_oled_portrait_canvas_is_turned_into_the_controller_pages() {
    const device::OledSystemState state{};
    device::OledDisplay display{device::OledGeometry::Oled64x128};
    display.render(state, 100);
    unsigned lit = 0;
    for (std::uint8_t page = 0; page < device::oled_panel_pages; ++page) {
        const auto bytes = device::oled_panel_page(display, page);
        for (unsigned column = 0; column < device::oled_panel_columns; ++column) {
            for (unsigned bit = 0; bit < 8; ++bit) {
                const bool on = display.pixel(static_cast<std::uint8_t>(page * 8U + bit),
                                              static_cast<std::uint8_t>(127U - column));
                TEST_ASSERT_EQUAL(on, ((bytes[column] >> bit) & 1U) != 0U);
                lit += on ? 1U : 0U;
            }
        }
    }
    TEST_ASSERT_GREATER_THAN_UINT32(0, lit);
}

void test_oled_landscape_canvas_is_sent_unchanged() {
    const device::OledSystemState state{};
    device::OledDisplay display{device::OledGeometry::Oled128x64};
    display.render(state, 100);
    for (std::uint8_t page = 0; page < device::oled_panel_pages; ++page) {
        const auto bytes = device::oled_panel_page(display, page);
        TEST_ASSERT_EQUAL_UINT8_ARRAY(display.buffer().data() + page * bytes.size(), bytes.data(),
                                      bytes.size());
    }
}

void test_oled_button_hints_fit_their_screen_width() {
    // draw_text_medium silently clips at the edge, so every button hint must
    // fit from its x: portrait (64 px) and landscape (128 px) wording.
    device::OledCanvas canvas{};
    const auto fits = [&canvas](int width, int x, const char* text) {
        TEST_ASSERT_LESS_OR_EQUAL_MESSAGE(width, x + canvas.measure_text_medium(text), text);
    };
    fits(64, 4, "OR TAP RESET");
    fits(64, 4, "HOLD RESET");
    fits(64, 4, "5S TO EXIT");
    fits(64, 4, "HOLD SCROLL");
    fits(64, 2, "HOLD SCROLL");
    fits(128, 6, "WEBUI OR TAP RESET");
    fits(128, 6, "HOLD RESET 5S: EXIT");
    fits(128, 6, "HOLD SCROLL 5S: EXIT");
    fits(128, 3, "NO WIFI: SCROLL 5S");
}

}  // namespace

void run_diagnostics_and_network_tests() {
    UnitySetTestFile(__FILE__);
    RUN_TEST(test_error_catalog_has_descriptive_entries);
    RUN_TEST(test_diagnostic_log_persists_coalesces_and_backfills_epoch);
    RUN_TEST(test_diagnostic_log_ring_buffer_wraps_cleanly);
    RUN_TEST(test_dali_debug_trace_decodes_frames_and_auto_triggers);
    RUN_TEST(test_tracing_transport_logs_collisions_and_gear_faults);
    RUN_TEST(test_oled_display_renders_both_128x64_and_64x128_geometries);
    RUN_TEST(test_oled_button_hints_fit_their_screen_width);
    RUN_TEST(test_ha_discovery_and_mqtt_command_codec);
    RUN_TEST(test_api_codec_and_reconnect_backoff);
    RUN_TEST(test_lighting_service_queries_and_configures_gear_details);
    RUN_TEST(test_lamp_finder_blinks_pulses_and_restores_previous_level);
    RUN_TEST(test_oled_commands_stay_inside_the_controller_command_set);
    RUN_TEST(test_oled_scan_direction_does_not_mirror_the_picture);
    RUN_TEST(test_oled_reacts_to_knx_loss_once_and_then_stays_usable);
    RUN_TEST(test_oled_portrait_canvas_is_turned_into_the_controller_pages);
    RUN_TEST(test_oled_landscape_canvas_is_sent_unchanged);
    RUN_TEST(test_oled_strategy_supplies_ssd1306_registers_and_dimensions);
}
