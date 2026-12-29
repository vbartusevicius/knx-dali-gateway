#include "device/KnxBusSupervisor.hpp"

#include <cstdint>

namespace gateway::device {

KnxBusActions KnxBusSupervisor::sample(const KnxBusInputs& inputs, std::uint32_t now_ms) noexcept {
    KnxBusActions out{};

    if (!initialized_) {
        initialized_ = true;
        if (!inputs.saveb_high) {
            isolated_ = true;
            out.isolate_uart = true;
            out.flush_power_loss = true;
        }
    } else if (!isolated_) {
        if (!inputs.saveb_high) {
            isolated_ = true;
            restore_tracking_ = false;
            out.isolate_uart = true;
            out.flush_power_loss = true;
        }
    } else {
        if (!inputs.saveb_high) {
            restore_tracking_ = false;
        } else if (!restore_tracking_) {
            restore_tracking_ = true;
            restore_since_ms_ = now_ms;
        } else if ((now_ms - restore_since_ms_) >= restore_debounce_ms) {
            isolated_ = false;
            restore_tracking_ = false;
            out.restore_uart = true;
        }
    }

    if (link_was_connected_ && !inputs.link_connected && !isolated_) {
        out.flush_power_loss = true;
    }
    link_was_connected_ = inputs.link_connected;

    out.uart_isolated = isolated_;
    out.knx_bus_ok = !isolated_ && inputs.link_connected;
    return out;
}

}  // namespace gateway::device
