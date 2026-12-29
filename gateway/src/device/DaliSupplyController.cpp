#include "device/DaliSupplyController.hpp"

#include <cstdint>

#include "device/StatusLeds.hpp"

namespace gateway::device {
namespace {

constexpr bool powered(SupplyPhase phase) noexcept {
    return phase == SupplyPhase::Internal || phase == SupplyPhase::ProbeOff || phase == SupplyPhase::External;
}

}  // namespace

const char* supply_phase_name(SupplyPhase phase) noexcept {
    switch (phase) {
    case SupplyPhase::Observe:
    case SupplyPhase::Classify:
        return "observe";
    case SupplyPhase::Startup:
        return "startup";
    case SupplyPhase::Internal:
        return "internal";
    case SupplyPhase::ProbeOff:
        return "probe";
    case SupplyPhase::Decay:
        return "decay";
    case SupplyPhase::External:
        return "external";
    case SupplyPhase::ShortBackoff:
        return "short";
    case SupplyPhase::ForcedOff:
        return "off";
    }
    return "unknown";
}

void DaliSupplyController::enter(SupplyPhase phase, std::uint32_t now_ms) noexcept {
    phase_ = phase;
    entered_ms_ = now_ms;
}

void DaliSupplyController::enter_external(std::uint32_t now_ms) noexcept {
    enter(SupplyPhase::External, now_ms);
    settle_until_ms_ = now_ms + config_.gear_settle_ms;
}

void DaliSupplyController::track_forced_off_bus(bool bus_high, std::uint32_t low_for,
                                                std::uint32_t now_ms) noexcept {
    if (bus_high && !forced_off_bus_up_) {
        forced_off_bus_up_ = true;
        settle_until_ms_ = now_ms + config_.gear_settle_ms;
    } else if (low_for > config_.external_loss_ms) {
        forced_off_bus_up_ = false;
    }
}

bool DaliSupplyController::bus_usable() const noexcept {
    return phase_ == SupplyPhase::Internal || phase_ == SupplyPhase::External ||
           (phase_ == SupplyPhase::ForcedOff && forced_off_bus_up_);
}

SupplyPin DaliSupplyController::phase_pin(SupplyPhase phase) noexcept {
    return phase == SupplyPhase::Startup || phase == SupplyPhase::Internal ? SupplyPin::DriveHigh
                                                                           : SupplyPin::DriveLow;
}

std::uint32_t DaliSupplyController::backoff_ms() const noexcept {
    const auto index =
        retry_index_ < DaliSupplyConfig::backoff_count ? retry_index_ : DaliSupplyConfig::backoff_count - 1;
    return config_.backoff_ms[index];
}

DaliSupplyOutput DaliSupplyController::sample(const DaliSupplyInput& in) noexcept {
    DaliSupplyOutput out{};
    if (first_sample_) {
        // entered_ms_ starts at 0: without this anchor a first sample near
        // ms-tick wrap-around would look like an absurd elapsed time.
        first_sample_ = false;
        entered_ms_ = in.now_ms;
        next_probe_ms_ = in.now_ms + config_.probe_interval_ms;
    }

    // Track a continuously-low bus separately from the phase timers so the
    // same threshold logic serves boot observation, fault trip and loss
    // detection. DALI traffic pulls the bus low only for bounded windows.
    if (in.bus_high) {
        low_tracking_ = false;
    } else if (!low_tracking_) {
        low_tracking_ = true;
        low_since_ms_ = in.now_ms;
    }
    const std::uint32_t low_for = low_tracking_ ? in.now_ms - low_since_ms_ : 0;
    const bool bus_unpowered = low_for > config_.traffic_low_ms;

    if (in.reset_request) {
        retry_index_ = 0;
        enter(SupplyPhase::Observe, in.now_ms);
    }
    if (in.mode == SupplyMode::ForceOff && phase_ != SupplyPhase::ForcedOff) {
        enter(SupplyPhase::ForcedOff, in.now_ms);
        forced_off_bus_up_ = false;
    }

    switch (phase_) {
    case SupplyPhase::ForcedOff:
        track_forced_off_bus(in.bus_high, low_for, in.now_ms);
        if (in.mode != SupplyMode::ForceOff) {
            enter(SupplyPhase::Observe, in.now_ms);
        }
        break;

    case SupplyPhase::Observe:
        if (bus_unpowered) {
            enter(SupplyPhase::Startup, in.now_ms);
        } else if ((in.now_ms - entered_ms_) >= config_.observe_ms) {
            enter_external(in.now_ms);
            out.just_external = true;
        }
        break;

    case SupplyPhase::Startup:
        if (in.bus_high) {
            enter(SupplyPhase::Internal, in.now_ms);
            settle_until_ms_ = in.now_ms + config_.gear_settle_ms;
            next_probe_ms_ = in.now_ms + config_.probe_interval_ms;
            out.just_enabled = true;
        } else if ((in.now_ms - entered_ms_) >= config_.startup_v3_ms) {
            ++trip_count_;
            enter(SupplyPhase::ShortBackoff, in.now_ms);
            out.just_short = true;
        }
        break;

    case SupplyPhase::Internal:
        if (low_for > config_.short_low_ms) {
            // Sustained low while powered: short, or an external supply of
            // opposite polarity fighting us. Drop the rail at once, let it
            // decay, then classify: high -> external supply present.
            enter(SupplyPhase::Decay, in.now_ms);
        } else if (config_.probe_interval_ms != 0 && in.allow_probe &&
                   static_cast<std::int32_t>(in.now_ms - next_probe_ms_) >= 0) {
            next_probe_ms_ = in.now_ms + config_.probe_interval_ms;
            enter(SupplyPhase::ProbeOff, in.now_ms);
        }
        break;

    case SupplyPhase::ProbeOff:
        if ((in.now_ms - entered_ms_) >= config_.probe_off_ms) {
            if (in.bus_high) {
                // The bus stayed up without us: an external supply of the same
                // polarity was added. Stay off.
                enter_external(in.now_ms);
                out.just_external = true;
            } else {
                enter(SupplyPhase::Startup, in.now_ms);
            }
        }
        break;

    case SupplyPhase::Decay:
        if ((in.now_ms - entered_ms_) >= config_.decay_ms) {
            low_tracking_ = in.bus_high ? false : low_tracking_;
            enter(SupplyPhase::Classify, in.now_ms);
        }
        break;

    case SupplyPhase::Classify:
        if (in.bus_high) {
            enter_external(in.now_ms);
            out.just_external = true;
        } else if (bus_unpowered || (in.now_ms - entered_ms_) >= config_.observe_ms) {
            ++trip_count_;
            enter(SupplyPhase::ShortBackoff, in.now_ms);
            out.just_short = true;
        }
        break;

    case SupplyPhase::External:
        if (low_for > config_.external_loss_ms) {
            enter(SupplyPhase::Observe, in.now_ms);
            out.just_external_lost = true;
        }
        break;

    case SupplyPhase::ShortBackoff:
        if ((in.now_ms - entered_ms_) >= backoff_ms()) {
            ++retry_index_;
            enter(SupplyPhase::Observe, in.now_ms);
        }
        break;
    }

    const SupplyPin pin = phase_pin(phase_);
    out.pin = pin;
    out.pin_changed = pin != last_pin_;
    last_pin_ = pin;
    out.phase = phase_;
    out.bus_powered = in.bus_high;
    out.bus_usable = bus_usable();
    out.settle_until_ms = settle_until_ms_;
    if (phase_ == SupplyPhase::ShortBackoff) {
        out.led = DaliState::Short;
    } else {
        out.led = powered(phase_) || in.bus_high ? DaliState::Ok : DaliState::NoPower;
    }
    return out;
}

}  // namespace gateway::device
