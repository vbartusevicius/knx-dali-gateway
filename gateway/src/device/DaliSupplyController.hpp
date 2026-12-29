#pragma once

#include <cstdint>

#include "device/StatusLeds.hpp"

namespace gateway::device {

// Which hardware revision drives board::dali_psu_en. Both variants share one
// firmware image; Auto resolves the polarity safely from the bus itself:
//   - pin released (Hi-Z) powers the v2 REM3 (CTRL open = on) and leaves the
//     v3 LM5180 off (EN needs a driven HIGH), so a bus that is low while the
//     pin floats can only be a v3 (or an unpowered v2 line: short/dead supply).
//   - while the variant is unresolved the pin is only ever driven to a level
//     that is "off" on the candidate variant, so a wrong guess can never
//     enable a supply against an already-powered (external) bus.
enum class SupplyVariant : std::uint8_t {
    Auto = 0,
    V2 = 2,
    V3 = 3
};

// There is deliberately no ForceOn: "internal PSU enabled" means auto-run it
// whenever no external supply is detected, never push power into a live bus.
enum class SupplyMode : std::uint8_t {
    Auto = 0,
    ForceOff = 1
};

enum class SupplyPhase : std::uint8_t {
    Observe = 0,   // supply off; classifying the bus (boot, external loss, retry)
    ResolveHigh,   // Auto + bus seen low: probe whether HIGH brings the rail up (=v3)
    ResolveLow,    // then probe whether LOW brings it up (=v2)
    Startup,       // enable driven; waiting for the converter to raise the bus
    Internal,      // our supply powers the bus
    ProbeOff,      // brief off-window inside Internal: is an external supply holding the bus?
    Decay,         // fault drop: supply off, waiting for the rail to decay
    Classify,      // after decay: bus high -> External, still low -> ShortBackoff
    External,      // bus powered by something else; our supply stays off
    ShortBackoff,  // short/open fault: off, retrying with capped back-off
    ForcedOff      // user disabled the internal supply; still observing
};

enum class SupplyPin : std::uint8_t {
    Release = 0,
    DriveLow = 1,
    DriveHigh = 2
};

struct DaliSupplyConfig {
    // Bus-level classification. A continuous low longer than traffic_low_ms
    // cannot be legal traffic: worst case is a 24-bit device frame (~10.4 ms)
    // plus a collision break (>=22*Te = 9.17 ms, IEC 62386-101) -> 32 ms.
    std::uint32_t observe_ms = 200;        // boot/retry observation window
    std::uint32_t traffic_low_ms = 32;     // > this continuous low = bus unpowered
    std::uint32_t startup_v2_ms = 150;     // REM3 released -> bus high
    std::uint32_t startup_v3_ms = 3'000;   // C_EN charges for 1.3-1.9 s, then up to 0.7 s ramp under load
    std::uint32_t short_low_ms = 80;       // Internal: sustained low = short/opposite polarity
    std::uint32_t decay_ms = 100;          // rail decay before classifying (est.)
    std::uint32_t external_loss_ms = 500;  // External: sustained low = supply lost
    // Internal can switch off briefly to look for an external supply added while running. 0 = never: the
    // output capacitor holds a lightly loaded bus up longer than probe_off_ms, which reads as an external
    // supply, and v3 needs startup_v3_ms to come back, long enough for gear to go to its system failure
    // level.
    std::uint32_t probe_interval_ms = 0;
    std::uint32_t probe_off_ms = 10;
    // Gear start-up after the rail returns: no DALI frames before now+settle.
    std::uint32_t gear_settle_ms = 600;  // conservative (est.)
    bool latch_short = false;            // v2 semantics: latched OFF until reset_request
    // Retry back-off after a short/open fault: 1, 2, 5, 10, 30 s then pinned at 30 s.
    static constexpr std::size_t backoff_count = 5;
    std::uint32_t backoff_ms[backoff_count] = {1'000, 2'000, 5'000, 10'000, 30'000};
};

struct DaliSupplyInput {
    bool bus_high = false;  // bus powered, polarity already corrected by the caller
    SupplyVariant variant = SupplyVariant::Auto;
    SupplyMode mode = SupplyMode::Auto;
    bool allow_probe = false;    // no transaction / reply window / commissioning job active
    bool reset_request = false;  // re-arm after a (latched) short
    std::uint32_t now_ms = 0;
};

struct DaliSupplyOutput {
    SupplyPin pin = SupplyPin::Release;
    SupplyPhase phase = SupplyPhase::Observe;
    SupplyVariant resolved = SupplyVariant::Auto;  // variant actually in effect
    DaliState led = DaliState::NoPower;
    bool bus_powered = false;
    bool bus_usable = false;            // powered by us or by an external supply: frames may be sent
    bool pin_changed = false;           // pin drive differs from the previous sample
    bool just_enabled = false;          // bus came up on our supply
    bool just_external = false;         // an external supply was detected
    bool just_external_lost = false;    // the external supply went away
    bool just_short = false;            // entered ShortBackoff
    std::uint32_t settle_until_ms = 0;  // hold off DALI frames until this time
};

const char* supply_phase_name(SupplyPhase phase) noexcept;
const char* supply_variant_name(SupplyVariant variant) noexcept;

// Deterministic DALI bus-supply supervisor: observes the line through the RX
// opto, runs the internal supply only when the bus is not already powered and
// the user allows it, trips on shorts with back-off retry and detects an
// external supply both at boot and while running. Pure logic; the caller maps
// SupplyPin to the GPIO and feeds the bus level.
class DaliSupplyController final {
public:
    explicit DaliSupplyController(DaliSupplyConfig config = {}) noexcept : config_(config) {}

    DaliSupplyOutput sample(const DaliSupplyInput& in) noexcept;

    [[nodiscard]] SupplyPhase phase() const noexcept { return phase_; }
    [[nodiscard]] SupplyVariant resolved_variant() const noexcept { return resolved_; }
    [[nodiscard]] std::uint32_t short_trip_count() const noexcept { return trip_count_; }

private:
    void enter(SupplyPhase phase, std::uint32_t now_ms) noexcept;
    void enter_external(std::uint32_t now_ms) noexcept;
    void track_forced_off_bus(bool bus_high, std::uint32_t low_for, std::uint32_t now_ms) noexcept;
    bool bus_usable() const noexcept;
    SupplyPin off_pin() const noexcept;
    SupplyPin on_pin() const noexcept;
    SupplyPin phase_pin(SupplyPhase phase) const noexcept;
    std::uint32_t startup_ms() const noexcept;
    std::uint32_t backoff_ms() const noexcept;

    DaliSupplyConfig config_;
    SupplyPhase phase_ = SupplyPhase::Observe;
    SupplyVariant resolved_ = SupplyVariant::Auto;
    SupplyPin last_pin_ = SupplyPin::Release;
    std::uint32_t entered_ms_ = 0;
    std::uint32_t low_since_ms_ = 0;
    bool low_tracking_ = false;
    bool forced_off_bus_up_ = false;
    std::uint32_t next_probe_ms_ = 0;
    std::uint32_t settle_until_ms_ = 0;
    bool first_sample_ = true;
    std::size_t retry_index_ = 0;
    std::uint32_t trip_count_ = 0;
};

}  // namespace gateway::device
