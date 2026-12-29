#pragma once

#include <atomic>
#include <cstdint>

#include "dali/bus/Timing.hpp"

namespace gateway::dali::bus {

// Shared supply/activity gate between the KNX task (which owns the
// DaliSupplyController and the enable GPIO) and the DALI worker (the only
// frame sender). The worker must not transmit while the supply is off or
// still settling, and the controller must not run its power-off probe while
// a transaction, reply window or commissioning job is in flight.
class SupplyGate final {
public:
    // Called by the supply side whenever the rail changes.
    void set_supply_on(bool on, bool internal, std::uint32_t settle_until_ms) noexcept {
        internal_.store(internal, std::memory_order_release);
        settle_until_ms_.store(settle_until_ms, std::memory_order_release);
        const bool was_on = on_.exchange(on, std::memory_order_acq_rel);
        if (on && !was_on) {
            generation_.fetch_add(1, std::memory_order_acq_rel);
        }
    }

    // True once the rail is on and the gear start-up settle time elapsed.
    [[nodiscard]] bool ready(std::uint32_t now_ms) const noexcept {
        return on_.load(std::memory_order_acquire) &&
               static_cast<std::int32_t>(now_ms - settle_until_ms_.load(std::memory_order_acquire)) >= 0;
    }

    // The rise of the released bus, and so the transmitter's trim, depends on which supply feeds it.
    [[nodiscard]] std::uint32_t tx_active_trim_us() const noexcept {
        return internal_.load(std::memory_order_acquire) ? timing::tx_active_trim_internal_us
                                                         : timing::tx_active_trim_us;
    }

    // Bumped each time the supply transitions to on; the worker re-queries
    // bus state once per generation after the settle delay.
    [[nodiscard]] std::uint32_t generation() const noexcept {
        return generation_.load(std::memory_order_acquire);
    }

    // No transaction or commissioning job in flight and the bus is up:
    // safe for the controller's <=probe_off_ms supply-off window.
    [[nodiscard]] bool probe_allowed(std::uint32_t now_ms) const noexcept {
        return busy_.load(std::memory_order_acquire) == 0 && ready(now_ms);
    }

    // RAII guard around any worker activity that must not overlap a probe.
    class Activity final {
    public:
        explicit Activity(SupplyGate& gate) noexcept : gate_(gate) {
            gate_.busy_.fetch_add(1, std::memory_order_acq_rel);
        }
        ~Activity() { gate_.busy_.fetch_sub(1, std::memory_order_acq_rel); }
        Activity(const Activity&) = delete;
        Activity& operator=(const Activity&) = delete;

    private:
        SupplyGate& gate_;
    };

private:
    std::atomic<bool> on_{false};
    std::atomic<bool> internal_{false};
    std::atomic<std::uint32_t> settle_until_ms_{0};
    std::atomic<std::uint32_t> generation_{0};
    std::atomic<unsigned> busy_{0};
};

}  // namespace gateway::dali::bus
