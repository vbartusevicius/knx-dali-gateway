#pragma once

#include <cstdint>

#include "device/DaliPsuMonitor.hpp"

namespace gateway::device {

struct KnxBusInputs {
    bool saveb_high = true;
    bool dali_bus_idle_high = true;
    bool internal_dali_psu_enabled = true;
    bool reset_psu_trip = false;
};

struct KnxBusActions {
    bool knx_bus_ok = true;
    bool uart_isolated = false;
    bool isolate_uart = false;
    bool restore_uart = false;
    bool flush_power_loss = false;
    bool power_restored = false;
    PsuSampleResult psu{};
};

// Coordinates NCN5130 SAVEB power-loss handling (E14/E15) with DaliPsuMonitor:
//   - On SAVEB low, immediately requests NVS/log flush and KNX UART isolation
//     so idle-high GPIO16 cannot back-power an unpowered NCN5130, while keeping
//     DaliPsuMonitor and the internal DALI supply running unconditionally.
//   - On SAVEB high after an outage, waits restore_debounce_ms before
//     requesting UART restoration and a TP-UART link reset so contact bounce
//     and NCN5130 power-on reset settle first.
class KnxBusSupervisor final {
public:
    static constexpr std::uint32_t restore_debounce_ms = 50;

    [[nodiscard]] KnxBusActions sample(const KnxBusInputs& inputs, std::uint32_t now_ms) noexcept;

    [[nodiscard]] bool uart_isolated() const noexcept { return isolated_; }
    [[nodiscard]] const DaliPsuMonitor& psu_monitor() const noexcept { return psu_monitor_; }

private:
    DaliPsuMonitor psu_monitor_;
    bool initialized_ = false;
    bool isolated_ = false;
    bool restore_tracking_ = false;
    std::uint32_t restore_since_ms_ = 0;
};

}
