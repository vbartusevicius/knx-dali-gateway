#include <cstdint>

#include <unity.h>

#include "device/KnxBusSupervisor.hpp"

namespace {

using gateway::device::KnxBusSupervisor;

void test_e15_saveb_low_isolates_uart_and_debounces_restore() {
    KnxBusSupervisor sup;

    // KNX bus present: UART stays active.
    auto act = sup.sample({true}, 100);
    TEST_ASSERT_TRUE(act.knx_bus_ok);
    TEST_ASSERT_FALSE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.isolate_uart);
    TEST_ASSERT_FALSE(act.restore_uart);

    // SAVEB drops low (KNX bus gone; v3: NCN5130 unpowered while MCU lives):
    // immediate isolation edge + one-shot flush request.
    act = sup.sample({false}, 150);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_TRUE(act.isolate_uart);
    TEST_ASSERT_TRUE(act.flush_power_loss);
    TEST_ASSERT_FALSE(act.restore_uart);
    TEST_ASSERT_TRUE(sup.uart_isolated());

    // Subsequent low samples keep UART isolated without re-firing edges.
    act = sup.sample({false}, 160);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.isolate_uart);
    TEST_ASSERT_FALSE(act.flush_power_loss);

    // Brief high glitch shorter than restore_debounce_ms must NOT restore UART.
    act = sup.sample({true}, 200);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.restore_uart);
    act = sup.sample({true}, 200 + KnxBusSupervisor::restore_debounce_ms - 1);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.restore_uart);
    act = sup.sample({false}, 260);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.restore_uart);
    TEST_ASSERT_FALSE(act.flush_power_loss);

    // Sustained SAVEB high restores UART cleanly once debounce settles:
    // the caller re-initialises UART1 and resets the TP-UART link layer -
    // this is the runtime KNX bus return path (no reboot) required on v3.
    act = sup.sample({true}, 300);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.knx_bus_ok);
    act = sup.sample({true}, 300 + KnxBusSupervisor::restore_debounce_ms);
    TEST_ASSERT_FALSE(act.uart_isolated);
    TEST_ASSERT_TRUE(act.restore_uart);
    TEST_ASSERT_TRUE(act.power_restored);
    TEST_ASSERT_TRUE(act.knx_bus_ok);

    // Steady high after restore clears edge flags.
    act = sup.sample({true}, 400);
    TEST_ASSERT_FALSE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.isolate_uart);
    TEST_ASSERT_FALSE(act.restore_uart);
    TEST_ASSERT_FALSE(act.power_restored);

    // Second KNX outage re-isolates and re-flushes cleanly.
    act = sup.sample({false}, 500);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_TRUE(act.isolate_uart);
    TEST_ASSERT_TRUE(act.flush_power_loss);
}

void test_e15_boot_with_saveb_low_isolates_immediately_and_handles_tick_wrap() {
    KnxBusSupervisor sup;

    // Boot with the KNX bus absent (v3: 24 V present, TP line unplugged)
    // isolates immediately on the first sample.
    const std::uint32_t near_wrap = 0xFFFFFFE0U;
    auto act = sup.sample({false}, near_wrap);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_TRUE(act.isolate_uart);
    TEST_ASSERT_TRUE(act.flush_power_loss);

    // SAVEB rises before 32-bit ms wrap-around and completes debounce after wrap.
    act = sup.sample({true}, near_wrap + 10U);
    TEST_ASSERT_TRUE(act.uart_isolated);
    TEST_ASSERT_FALSE(act.restore_uart);

    const std::uint32_t after_wrap = near_wrap + 10U + KnxBusSupervisor::restore_debounce_ms;
    act = sup.sample({true}, after_wrap);
    TEST_ASSERT_FALSE(act.uart_isolated);
    TEST_ASSERT_TRUE(act.restore_uart);
    TEST_ASSERT_TRUE(act.power_restored);
    TEST_ASSERT_TRUE(act.knx_bus_ok);
}

}  // namespace

void run_knx_bus_supervisor_tests() {
    UnitySetTestFile(__FILE__);
    RUN_TEST(test_e15_saveb_low_isolates_uart_and_debounces_restore);
    RUN_TEST(test_e15_boot_with_saveb_low_isolates_immediately_and_handles_tick_wrap);
}
