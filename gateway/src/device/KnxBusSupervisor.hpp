#pragma once

#include <cstdint>

namespace gateway::device {

struct KnxBusInputs {
    bool saveb_high = true;
    bool link_connected = true;
};

struct KnxBusActions {
    bool knx_bus_ok = true;
    bool uart_isolated = false;
    bool isolate_uart = false;
    bool restore_uart = false;
    bool flush_power_loss = false;
};

// Tracks the KNX bus through the NCN5130's SAVEB power warning (E14/E15) and
// the TP-UART link. On v3 the NCN5130 sits on the KNX side of the isolators:
// while the bus voltage decays SAVEB pulses low, but an unpowered NCN5130
// cannot light the SAVEB optocoupler, so the line then reads high again. Only
// a TP-UART that still answers its state requests proves the bus is there.
//   - On SAVEB low, immediately requests NVS/log flush and KNX UART isolation
//     so idle-high GPIO16 cannot back-power an unpowered NCN5130.
//   - On SAVEB high after an outage, waits restore_debounce_ms before
//     requesting UART restoration and a TP-UART link reset so contact bounce
//     and the NCN5130 power-on reset settle first.
//   - Reports the bus as OK only while the TP-UART link is connected as well.
class KnxBusSupervisor final {
public:
    static constexpr std::uint32_t restore_debounce_ms = 50;

    [[nodiscard]] KnxBusActions sample(const KnxBusInputs& inputs, std::uint32_t now_ms) noexcept;

    [[nodiscard]] bool uart_isolated() const noexcept { return isolated_; }

private:
    bool initialized_ = false;
    bool isolated_ = false;
    bool restore_tracking_ = false;
    bool link_was_connected_ = false;
    std::uint32_t restore_since_ms_ = 0;
};

}  // namespace gateway::device
