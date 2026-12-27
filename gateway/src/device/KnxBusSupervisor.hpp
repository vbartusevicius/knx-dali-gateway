#pragma once

#include <cstdint>

namespace gateway::device {

struct KnxBusInputs {
    bool saveb_high = true;
};

struct KnxBusActions {
    bool knx_bus_ok = true;
    bool uart_isolated = false;
    bool isolate_uart = false;
    bool restore_uart = false;
    bool flush_power_loss = false;
    bool power_restored = false;
};

// Tracks the NCN5130 SAVEB power-warning line (E14/E15). On v3 the NCN5130
// sits on the KNX side of the isolators, so a missing KNX bus drops SAVEB
// while the MCU keeps running: this is the runtime KNX bus loss/return
// detector, not just a power-fail warning.
//   - On SAVEB low, immediately requests NVS/log flush and KNX UART isolation
//     so idle-high GPIO16 cannot back-power an unpowered NCN5130.
//   - On SAVEB high after an outage, waits restore_debounce_ms before
//     requesting UART restoration and a TP-UART link reset so contact bounce
//     and the NCN5130 power-on reset settle first.
class KnxBusSupervisor final {
public:
    static constexpr std::uint32_t restore_debounce_ms = 50;

    [[nodiscard]] KnxBusActions sample(const KnxBusInputs& inputs, std::uint32_t now_ms) noexcept;

    [[nodiscard]] bool uart_isolated() const noexcept { return isolated_; }

private:
    bool initialized_ = false;
    bool isolated_ = false;
    bool restore_tracking_ = false;
    std::uint32_t restore_since_ms_ = 0;
};

}  // namespace gateway::device
