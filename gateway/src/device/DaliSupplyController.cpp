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
    case SupplyPhase::ResolveHigh:
    case SupplyPhase::ResolveLow:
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

const char* supply_variant_name(SupplyVariant variant) noexcept {
    switch (variant) {
    case SupplyVariant::Auto:
        return "auto";
    case SupplyVariant::V2:
        return "v2";
    case SupplyVariant::V3:
        return "v3";
    }
    return "auto";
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

SupplyPin DaliSupplyController::off_pin() const noexcept {
    // v2: HIGH on GPIO1 closes the CTRL opto -> REM3 off. v3: LOW/hi-Z -> off.
    // Variant unresolved: release (both hardware variants default to off only
    // on v3; on v2 a released pin leaves REM3 on, which Auto treats as
    // "externally powered" below - never fought, never enabled by us).
    switch (resolved_) {
    case SupplyVariant::V2:
        return SupplyPin::DriveHigh;
    case SupplyVariant::V3:
        return SupplyPin::DriveLow;
    case SupplyVariant::Auto:
        return SupplyPin::Release;
    }
    return SupplyPin::Release;
}

SupplyPin DaliSupplyController::on_pin() const noexcept {
    switch (resolved_) {
    case SupplyVariant::V2:
        return SupplyPin::DriveLow;
    case SupplyVariant::V3:
        return SupplyPin::DriveHigh;
    case SupplyVariant::Auto:
        return SupplyPin::Release;  // never reached: Auto resolves before enabling
    }
    return SupplyPin::Release;
}

SupplyPin DaliSupplyController::phase_pin(SupplyPhase phase) const noexcept {
    switch (phase) {
    case SupplyPhase::ResolveHigh:
        // HIGH is "on" for a v3 candidate and "off" for v2: safe either way.
        return SupplyPin::DriveHigh;
    case SupplyPhase::ResolveLow:
        // LOW is "on" for a v2 candidate and "off" for v3: safe either way.
        return SupplyPin::DriveLow;
    case SupplyPhase::Startup:
    case SupplyPhase::Internal:
        return on_pin();
    default:
        return off_pin();
    }
}

std::uint32_t DaliSupplyController::startup_ms() const noexcept {
    return resolved_ == SupplyVariant::V2 ? config_.startup_v2_ms : config_.startup_v3_ms;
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

    if (in.variant != SupplyVariant::Auto) {
        resolved_ = in.variant;
    }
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
            if (resolved_ == SupplyVariant::Auto) {
                enter(SupplyPhase::ResolveHigh, in.now_ms);
            } else {
                enter(SupplyPhase::Startup, in.now_ms);
            }
        } else if ((in.now_ms - entered_ms_) >= config_.observe_ms) {
            enter_external(in.now_ms);
            out.just_external = true;
        }
        break;

    case SupplyPhase::ResolveHigh:
        if (in.bus_high) {
            resolved_ = SupplyVariant::V3;
            phase_ = SupplyPhase::Internal;
            entered_ms_ = in.now_ms;
            settle_until_ms_ = in.now_ms + config_.gear_settle_ms;
            next_probe_ms_ = in.now_ms + config_.probe_interval_ms;
            out.just_enabled = true;
        } else if ((in.now_ms - entered_ms_) >= config_.startup_v3_ms) {
            enter(SupplyPhase::ResolveLow, in.now_ms);
        }
        break;

    case SupplyPhase::ResolveLow:
        if (in.bus_high) {
            resolved_ = SupplyVariant::V2;
            phase_ = SupplyPhase::Internal;
            entered_ms_ = in.now_ms;
            settle_until_ms_ = in.now_ms + config_.gear_settle_ms;
            next_probe_ms_ = in.now_ms + config_.probe_interval_ms;
            out.just_enabled = true;
        } else if ((in.now_ms - entered_ms_) >= config_.startup_v2_ms) {
            // Neither level raised the bus: short or dead supply. Resolve to
            // v3 polarity - "enable" then means DriveHigh, which is OFF on a
            // misdetected v2, so the fault retry can never energise a v2 rail.
            resolved_ = SupplyVariant::V3;
            ++trip_count_;
            enter(SupplyPhase::ShortBackoff, in.now_ms);
            out.just_short = true;
        }
        break;

    case SupplyPhase::Startup:
        if (in.bus_high) {
            enter(SupplyPhase::Internal, in.now_ms);
            settle_until_ms_ = in.now_ms + config_.gear_settle_ms;
            next_probe_ms_ = in.now_ms + config_.probe_interval_ms;
            out.just_enabled = true;
        } else if ((in.now_ms - entered_ms_) >= startup_ms()) {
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
        // v2 keeps its original semantics: latched OFF until an explicit
        // reset (gear must never be repeatedly power-cycled). v3 retries.
        if (!config_.latch_short && resolved_ != SupplyVariant::V2 &&
            (in.now_ms - entered_ms_) >= backoff_ms()) {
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
    out.resolved = resolved_;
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
