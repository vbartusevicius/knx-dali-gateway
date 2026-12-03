#include <cstdint>

#include <unity.h>

#include "device/DaliPsuMonitor.hpp"
#include "device/KnxBusSupervisor.hpp"
#include "device/StatusLeds.hpp"

namespace {

using gateway::device::DaliPsuMonitor;
using gateway::device::DaliState;
using gateway::device::KnxBusSupervisor;
using gateway::device::PsuProtectionState;

void test_e14_saveb_low_keeps_dali_supply_and_short_protection_active() {
    KnxBusSupervisor sup;

    // Normal operation with KNX bus present and internal DALI PSU enabled.
    auto act = sup.sample({true, true, true, false}, 100);
    TEST_ASSERT_TRUE(act.knx_bus_ok);
    TEST_ASSERT_FALSE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.flush_power_loss);
    TEST_ASSERT_FALSE(act.psu.supply_off_gpio);
    TEST_ASSERT_EQUAL(static_cast<int>(DaliState::Ok), static_cast<int>(act.psu.dali_led_state));

    // KNX bus disappears (SAVEB low while AUX still powers core + DALI):
    // flush NVS/log once, isolate UART, but keep DALI supply ON.
    act = sup.sample({false, true, true, false}, 200);
    TEST_ASSERT_FALSE(act.knx_bus_ok);
    TEST_ASSERT_TRUE(act.flush_power_loss);
    TEST_ASSERT_FALSE(act.psu.supply_off_gpio);
    TEST_ASSERT_EQUAL(static_cast<int>(DaliState::Ok), static_cast<int>(act.psu.dali_led_state));

    // Continued SAVEB low does not re-trigger flush and still monitors DALI short.
    act = sup.sample({false, false, true, false}, 210);
    TEST_ASSERT_FALSE(act.flush_power_loss);
    TEST_ASSERT_FALSE(act.psu.supply_off_gpio);

    // Sustained 80 ms DALI short while KNX is absent MUST still latch supply OFF.
    act = sup.sample({false, false, true, false}, 210 + DaliPsuMonitor::short_trip_ms);
    TEST_ASSERT_TRUE(act.psu.supply_off_gpio);
    TEST_ASSERT_TRUE(act.psu.just_tripped_short);
    TEST_ASSERT_EQUAL(static_cast<int>(PsuProtectionState::ShortTripped), static_cast<int>(act.psu.state));
    TEST_ASSERT_EQUAL(static_cast<int>(DaliState::Short), static_cast<int>(act.psu.dali_led_state));
    TEST_ASSERT_EQUAL_UINT32(1, sup.psu_monitor().short_trip_count());

    // Explicit PSU reset still works while KNX bus stays absent.
    act = sup.sample({false, true, true, true}, 400);
    TEST_ASSERT_FALSE(act.psu.supply_off_gpio);
    TEST_ASSERT_EQUAL(static_cast<int>(DaliState::Ok), static_cast<int>(act.psu.dali_led_state));
}

void test_e15_saveb_low_isolates_uart_and_debounces_restore() {
    KnxBusSupervisor sup;

    // Start with KNX bus present: UART stays active.
    auto act = sup.sample({true, true, true, false}, 100);
    TEST_ASSERT_FALSE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.isolate_uart);
    TEST_ASSERT_FALSE(act.restore_uart);

    // SAVEB drops low: immediate isolation edge (0 ms delay).
    act = sup.sample({false, true, true, false}, 150);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_TRUE(act.isolate_uart);
    TEST_ASSERT_TRUE(act.flush_power_loss);
    TEST_ASSERT_FALSE(act.restore_uart);
    TEST_ASSERT_TRUE(sup.uart_isolated());

    // Subsequent low samples keep UART isolated without re-firing edges.
    act = sup.sample({false, true, true, false}, 160);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.isolate_uart);
    TEST_ASSERT_FALSE(act.flush_power_loss);

    // Brief high glitch shorter than restore_debounce_ms must NOT restore UART.
    act = sup.sample({true, true, true, false}, 200);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.restore_uart);
    act = sup.sample({true, true, true, false}, 200 + KnxBusSupervisor::restore_debounce_ms - 1);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.restore_uart);
    act = sup.sample({false, true, true, false}, 260);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.isolate_uart);
    TEST_ASSERT_FALSE(act.flush_power_loss);

    // Sustained SAVEB high restores UART cleanly once debounce settles.
    act = sup.sample({true, true, true, false}, 300);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.knx_bus_ok);
    act = sup.sample({true, true, true, false}, 300 + KnxBusSupervisor::restore_debounce_ms);
    TEST_ASSERT_FALSE(act.uart_isolated);
    TEST_ASSERT_TRUE(act.restore_uart);
    TEST_ASSERT_TRUE(act.power_restored);
    TEST_ASSERT_TRUE(act.knx_bus_ok);

    // Steady high after restore clears edge flags.
    act = sup.sample({true, true, true, false}, 400);
    TEST_ASSERT_FALSE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.restore_uart);
    TEST_ASSERT_FALSE(act.power_restored);

    // Second KNX outage re-isolates and re-flushes cleanly.
    act = sup.sample({false, true, true, false}, 500);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_TRUE(act.isolate_uart);
    TEST_ASSERT_TRUE(act.flush_power_loss);
}

void test_e15_boot_with_saveb_low_isolates_immediately_and_handles_tick_wrap() {
    KnxBusSupervisor sup;

    // AUX-only boot with KNX absent isolates immediately on the first sample.
    const std::uint32_t near_wrap = 0xFFFFFFE0U;
    auto act = sup.sample({false, true, true, false}, near_wrap);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_TRUE(act.isolate_uart);
    TEST_ASSERT_TRUE(act.flush_power_loss);
    TEST_ASSERT_FALSE(act.psu.supply_off_gpio);

    // SAVEB rises before 32-bit ms wrap-around and completes debounce after wrap.
    act = sup.sample({true, true, true, false}, near_wrap + 10U);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.restore_uart);

    const std::uint32_t after_wrap = near_wrap + 10U + KnxBusSupervisor::restore_debounce_ms;
    act = sup.sample({true, true, true, false}, after_wrap);
    TEST_ASSERT_FALSE(act.uart_isolated);
    TEST_ASSERT_TRUE(act.restore_uart);
    TEST_ASSERT_TRUE(act.power_restored);
    TEST_ASSERT_TRUE(act.knx_bus_ok);
}

}  // namespace

void run_knx_bus_supervisor_tests() {
    UnitySetTestFile(__FILE__);
    RUN_TEST(test_e14_saveb_low_keeps_dali_supply_and_short_protection_active);
    RUN_TEST(test_e15_saveb_low_isolates_uart_and_debounces_restore);
    RUN_TEST(test_e15_boot_with_saveb_low_isolates_immediately_and_handles_tick_wrap);
}
