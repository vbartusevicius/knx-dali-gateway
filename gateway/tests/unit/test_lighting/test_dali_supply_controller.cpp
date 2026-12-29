#include <cstdint>

#include <unity.h>

#include "device/DaliSupplyController.hpp"
#include "device/StatusLeds.hpp"

namespace {

using gateway::device::DaliState;
using gateway::device::DaliSupplyConfig;
using gateway::device::DaliSupplyController;
using gateway::device::DaliSupplyInput;
using gateway::device::DaliSupplyOutput;
using gateway::device::SupplyMode;
using gateway::device::SupplyPhase;
using gateway::device::SupplyPin;
using gateway::device::SupplyVariant;

constexpr std::uint32_t v2_startup_ms = DaliSupplyConfig{}.startup_v2_ms;
constexpr std::uint32_t v3_startup_ms = DaliSupplyConfig{}.startup_v3_ms;

DaliSupplyInput in(bool bus_high, std::uint32_t now, SupplyVariant variant = SupplyVariant::V3,
                   SupplyMode mode = SupplyMode::Auto, bool allow_probe = false) {
    return {bus_high, variant, mode, allow_probe, false, now};
}

// The real v3 board: C_EN has to charge through 180k before the converter starts (1.3-1.9 s), any low level
// empties it at once, and with only a few gear on the bus the 100 uF output capacitor holds the bus up after
// switch-off.
class LightlyLoadedV3Board {
public:
    bool bus_high(SupplyPin pin, std::uint32_t now_ms) noexcept {
        if (pin != SupplyPin::DriveHigh) {
            enabled_ = false;
        } else if (!enabled_) {
            enabled_ = true;
            enabled_since_ms_ = now_ms;
        }
        if (enabled_ && now_ms - enabled_since_ms_ >= start_ms) {
            running_ = true;
            last_running_ms_ = now_ms;
        } else {
            running_ = false;
        }
        return running_ || (last_running_ms_ != 0 && now_ms - last_running_ms_ < hold_up_ms);
    }

private:
    static constexpr std::uint32_t start_ms = 1'900;
    static constexpr std::uint32_t hold_up_ms = 100;
    bool enabled_ = false;
    bool running_ = false;
    std::uint32_t enabled_since_ms_ = 0;
    std::uint32_t last_running_ms_ = 0;
};

void check_v3_board_starts_and_stays_on(SupplyVariant variant) {
    DaliSupplyController ctl;
    LightlyLoadedV3Board board;
    SupplyPin pin = SupplyPin::Release;
    for (std::uint32_t t = 0; t <= 120'000; t += 10) {
        const auto out = ctl.sample(in(board.bus_high(pin, t), t, variant, SupplyMode::Auto, true));
        pin = out.pin;
        if (t >= 3'000) {
            TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Internal), static_cast<int>(out.phase));
        }
    }
    TEST_ASSERT_EQUAL_UINT32(0, ctl.short_trip_count());
}

void test_v3_board_starts_and_stays_on() {
    check_v3_board_starts_and_stays_on(SupplyVariant::V3);
}

void test_v3_board_starts_and_stays_on_with_auto_variant() {
    check_v3_board_starts_and_stays_on(SupplyVariant::Auto);
}

// v3: DriveHigh enables the LM5180. "Bus" models the rail behind the RX opto.
void test_v3_boot_with_external_supply_stays_off() {
    DaliSupplyController ctl;
    for (std::uint32_t t = 0; t <= 200; t += 10) {
        const auto out = ctl.sample(in(true, t));
        TEST_ASSERT_NOT_EQUAL(static_cast<int>(SupplyPin::DriveHigh), static_cast<int>(out.pin));
    }
    const auto out = ctl.sample(in(true, 250));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::External), static_cast<int>(out.phase));
    TEST_ASSERT_TRUE(out.bus_powered);
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPin::DriveLow), static_cast<int>(out.pin));
    TEST_ASSERT_EQUAL(static_cast<int>(DaliState::Ok), static_cast<int>(out.led));
}

void test_v3_boot_low_enables_and_reaches_internal() {
    DaliSupplyController ctl;
    auto out = ctl.sample(in(false, 0));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Observe), static_cast<int>(out.phase));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPin::DriveLow), static_cast<int>(out.pin));

    // Traffic-like dips during observation are tolerated.
    out = ctl.sample(in(true, 20));
    out = ctl.sample(in(false, 30));
    out = ctl.sample(in(true, 40));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Observe), static_cast<int>(out.phase));

    // Sustained low >32 ms: bus unpowered -> enable.
    out = ctl.sample(in(false, 80));
    out = ctl.sample(in(false, 120));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Startup), static_cast<int>(out.phase));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPin::DriveHigh), static_cast<int>(out.pin));

    // Converter ramps: bus rises within startup_ms.
    out = ctl.sample(in(true, 160));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Internal), static_cast<int>(out.phase));
    TEST_ASSERT_TRUE(out.just_enabled);
    TEST_ASSERT_EQUAL_UINT32(160 + DaliSupplyConfig{}.gear_settle_ms, out.settle_until_ms);
}

void test_v3_startup_timeout_goes_short_and_retries_with_backoff() {
    DaliSupplyController ctl;
    ctl.sample(in(false, 0));
    ctl.sample(in(false, 50));  // sustained low -> Startup at ~82 ms? no:
    auto out = ctl.sample(in(false, 100));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Startup), static_cast<int>(out.phase));

    // Bus never rises within startup_ms -> short, off, first retry in 1 s.
    out = ctl.sample(in(false, 100 + v3_startup_ms));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::ShortBackoff), static_cast<int>(out.phase));
    TEST_ASSERT_TRUE(out.just_short);
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPin::DriveLow), static_cast<int>(out.pin));
    TEST_ASSERT_EQUAL(static_cast<int>(DaliState::Short), static_cast<int>(out.led));
    TEST_ASSERT_EQUAL_UINT32(1, ctl.short_trip_count());

    // Backoff steps 1,2,5 s: still waiting before each deadline.
    out = ctl.sample(in(false, 100 + v3_startup_ms + 999));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::ShortBackoff), static_cast<int>(out.phase));
    // Retry deadline met: Observe, then Startup on the next sample because
    // the bus has been continuously low.
    out = ctl.sample(in(false, 100 + v3_startup_ms + 1000));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Observe), static_cast<int>(out.phase));
    out = ctl.sample(in(false, 100 + v3_startup_ms + 1001));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Startup), static_cast<int>(out.phase));
}

void test_v3_short_in_internal_drops_supply_then_classifies() {
    DaliSupplyController ctl;
    ctl.sample(in(false, 0));
    ctl.sample(in(false, 60));
    ctl.sample(in(true, 120));  // Internal at t=120

    // Sustained low >80 ms while powered -> off, decay, classify.
    ctl.sample(in(false, 200));
    auto out = ctl.sample(in(false, 281));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Decay), static_cast<int>(out.phase));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPin::DriveLow), static_cast<int>(out.pin));

    // After 100 ms decay -> Classify; the still-low bus then lands in SHORT.
    out = ctl.sample(in(false, 381));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Classify), static_cast<int>(out.phase));
    out = ctl.sample(in(false, 390));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::ShortBackoff), static_cast<int>(out.phase));
    TEST_ASSERT_TRUE(out.just_short);
}

void test_v3_opposite_polarity_external_looks_like_short() {
    // An external supply of opposite polarity clamps the bus low while ours
    // runs; the opto can only see "low". Drop -> decay -> still low -> SHORT,
    // exactly the safe answer (we must not drive into it again until retry).
    DaliSupplyController ctl;
    ctl.sample(in(false, 0));
    ctl.sample(in(false, 60));
    ctl.sample(in(true, 120));
    ctl.sample(in(false, 200));
    ctl.sample(in(false, 300));  // Decay
    ctl.sample(in(false, 450));  // Classify
    const auto out = ctl.sample(in(false, 460));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::ShortBackoff), static_cast<int>(out.phase));
}

void test_v3_same_polarity_external_added_is_found_by_probe() {
    DaliSupplyConfig cfg;
    cfg.probe_interval_ms = 30'000;
    DaliSupplyController ctl{cfg};
    ctl.sample(in(false, 0));
    ctl.sample(in(false, 60));
    auto out = ctl.sample(in(true, 120));  // Internal at t=120
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Internal), static_cast<int>(out.phase));

    // Probe not allowed while a transaction is running.
    out = ctl.sample(in(true, 120 + 30'000, SupplyVariant::V3, SupplyMode::Auto, false));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Internal), static_cast<int>(out.phase));

    // Once idle, the probe drops the supply for <=10 ms.
    out = ctl.sample(in(true, 120 + 30'001, SupplyVariant::V3, SupplyMode::Auto, true));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::ProbeOff), static_cast<int>(out.phase));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPin::DriveLow), static_cast<int>(out.pin));
    out = ctl.sample(in(true, 120 + 30'001 + 9, SupplyVariant::V3, SupplyMode::Auto, true));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::ProbeOff), static_cast<int>(out.phase));

    // Bus stayed high without us -> external supply present -> External.
    out = ctl.sample(in(true, 120 + 30'001 + 10, SupplyVariant::V3, SupplyMode::Auto, true));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::External), static_cast<int>(out.phase));
    TEST_ASSERT_TRUE(out.just_external);
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPin::DriveLow), static_cast<int>(out.pin));
}

void test_v3_probe_without_external_returns_to_internal() {
    DaliSupplyConfig cfg;
    cfg.probe_interval_ms = 30'000;
    DaliSupplyController ctl{cfg};
    ctl.sample(in(false, 0));
    ctl.sample(in(false, 60));
    ctl.sample(in(true, 120));
    ctl.sample(in(true, 120 + 30'001, SupplyVariant::V3, SupplyMode::Auto, true));  // ProbeOff
    auto out = ctl.sample(in(false, 120 + 30'011, SupplyVariant::V3, SupplyMode::Auto, true));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Startup), static_cast<int>(out.phase));
    out = ctl.sample(in(true, 120 + 30'020, SupplyVariant::V3, SupplyMode::Auto, true));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Internal), static_cast<int>(out.phase));
}

void test_v3_external_supply_lost_recovers_to_internal() {
    DaliSupplyController ctl;
    ctl.sample(in(true, 0));
    auto out = ctl.sample(in(true, 250));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::External), static_cast<int>(out.phase));

    // <500 ms dips are tolerated (traffic on the externally-powered bus).
    out = ctl.sample(in(false, 300));
    out = ctl.sample(in(true, 340));
    out = ctl.sample(in(false, 400));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::External), static_cast<int>(out.phase));

    // Sustained low >500 ms -> external lost -> observe -> enable.
    out = ctl.sample(in(false, 901));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Observe), static_cast<int>(out.phase));
    TEST_ASSERT_TRUE(out.just_external_lost);
    out = ctl.sample(in(false, 940));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Startup), static_cast<int>(out.phase));
    out = ctl.sample(in(true, 1000));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Internal), static_cast<int>(out.phase));
}

void test_force_off_never_enables_and_recovers() {
    DaliSupplyController ctl;
    auto out = ctl.sample(in(false, 0, SupplyVariant::V3, SupplyMode::ForceOff));
    out = ctl.sample(in(false, 500, SupplyVariant::V3, SupplyMode::ForceOff));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::ForcedOff), static_cast<int>(out.phase));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPin::DriveLow), static_cast<int>(out.pin));
    TEST_ASSERT_EQUAL(static_cast<int>(DaliState::NoPower), static_cast<int>(out.led));

    // Back to auto: full observe -> enable cycle.
    out = ctl.sample(in(false, 600, SupplyVariant::V3, SupplyMode::Auto));
    out = ctl.sample(in(false, 700));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Startup), static_cast<int>(out.phase));
}

void test_auto_resolves_v3_and_never_drives_low_while_probing_high() {
    DaliSupplyController ctl;  // variant Auto, pin released at boot
    auto out = ctl.sample(in(false, 0, SupplyVariant::Auto));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPin::Release), static_cast<int>(out.pin));
    out = ctl.sample(in(false, 60, SupplyVariant::Auto));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::ResolveHigh), static_cast<int>(out.phase));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPin::DriveHigh), static_cast<int>(out.pin));

    // v3 board: HIGH powers the rail.
    out = ctl.sample(in(true, 80, SupplyVariant::Auto));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Internal), static_cast<int>(out.phase));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyVariant::V3), static_cast<int>(out.resolved));
}

void test_auto_resolves_v2() {
    DaliSupplyController ctl;
    ctl.sample(in(false, 0, SupplyVariant::Auto));
    auto out = ctl.sample(in(false, 60, SupplyVariant::Auto));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::ResolveHigh), static_cast<int>(out.phase));

    // v2 board: HIGH keeps the supply off; LOW turns the REM3 on.
    out = ctl.sample(in(false, 60 + v3_startup_ms, SupplyVariant::Auto));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::ResolveLow), static_cast<int>(out.phase));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPin::DriveLow), static_cast<int>(out.pin));
    out = ctl.sample(in(true, 60 + v3_startup_ms + 20, SupplyVariant::Auto));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Internal), static_cast<int>(out.phase));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyVariant::V2), static_cast<int>(out.resolved));
}

void test_auto_high_bus_is_treated_as_external_never_driven() {
    // v2 default-on rail or a real external PSU: indistinguishable and both
    // same-polarity powered -> keep the pin released (the only level that is
    // provably OFF on both variants is never guessed - we just never drive).
    DaliSupplyController ctl;
    for (std::uint32_t t = 0; t <= 250; t += 10) {
        const auto out = ctl.sample(in(true, t, SupplyVariant::Auto));
        TEST_ASSERT_EQUAL(static_cast<int>(SupplyPin::Release), static_cast<int>(out.pin));
    }
    const auto out = ctl.sample(in(true, 300, SupplyVariant::Auto));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::External), static_cast<int>(out.phase));
}

void test_auto_neither_level_powers_bus_is_safe_short() {
    // Bus stays low no matter what we drive (open supply / hard short).
    DaliSupplyController ctl;
    ctl.sample(in(false, 0, SupplyVariant::Auto));
    ctl.sample(in(false, 60, SupplyVariant::Auto));                  // ResolveHigh
    ctl.sample(in(false, 60 + v3_startup_ms, SupplyVariant::Auto));  // ResolveLow
    const auto out = ctl.sample(in(false, 60 + v3_startup_ms + v2_startup_ms, SupplyVariant::Auto));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::ShortBackoff), static_cast<int>(out.phase));
    // Resolved to v3 polarity: DriveHigh - which is OFF on a misdetected v2,
    // so the retry can never energise a v2 rail by mistake.
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyVariant::V3), static_cast<int>(out.resolved));
}

void test_v2_latch_mode_stays_off_until_reset() {
    DaliSupplyConfig cfg;
    cfg.latch_short = true;  // v2 semantics
    DaliSupplyController ctl{cfg};
    ctl.sample(in(false, 0, SupplyVariant::V2));
    ctl.sample(in(false, 60, SupplyVariant::V2));  // Startup
    ctl.sample(in(true, 120, SupplyVariant::V2));  // Internal
    ctl.sample(in(false, 200, SupplyVariant::V2));
    ctl.sample(in(false, 300, SupplyVariant::V2));  // Decay (low since 200: >80 ms)
    ctl.sample(in(false, 450, SupplyVariant::V2));  // Classify
    auto out = ctl.sample(in(false, 460, SupplyVariant::V2));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::ShortBackoff), static_cast<int>(out.phase));
    // Latched: no back-off retry even long after.
    out = ctl.sample(in(false, 400'000, SupplyVariant::V2));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::ShortBackoff), static_cast<int>(out.phase));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPin::DriveHigh), static_cast<int>(out.pin));  // v2 off

    // Explicit reset re-arms once the user cleared the short.
    auto reset_in = in(true, 400'100, SupplyVariant::V2);
    reset_in.reset_request = true;
    out = ctl.sample(reset_in);
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Observe), static_cast<int>(out.phase));
}

void test_chattering_bus_does_not_oscillate_states() {
    DaliSupplyController ctl;
    ctl.sample(in(false, 0));
    ctl.sample(in(false, 60));
    ctl.sample(in(true, 120));  // Internal

    // 40 ms low blips (legit multi-master traffic) never trip the 80 ms rule.
    for (std::uint32_t t = 200; t < 1000; t += 100) {
        ctl.sample(in(false, t));
        auto out = ctl.sample(in(true, t + 40));
        TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Internal), static_cast<int>(out.phase));
    }
}

void test_tick_wrap_is_safe() {
    DaliSupplyController ctl;
    const std::uint32_t w = 0xFFFFFFF0U;
    ctl.sample(in(false, w));
    ctl.sample(in(false, w + 60));
    ctl.sample(in(true, w + 120));
    const auto out = ctl.sample(in(true, w + 130));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Internal), static_cast<int>(out.phase));
    // Settle deadline wraps correctly too.
    TEST_ASSERT_EQUAL_UINT32(w + 120 + DaliSupplyConfig{}.gear_settle_ms, out.settle_until_ms);
}

void test_v3_internal_bus_loss_brownout_recovers() {
    DaliSupplyController ctl;
    ctl.sample(in(false, 0));
    ctl.sample(in(false, 60));
    ctl.sample(in(true, 120));  // Internal

    // Brown-out / our own rail collapsed: sustained low -> off -> decay ->
    // still low -> short backoff; when the rail returns, the retry powers it.
    ctl.sample(in(false, 300));
    ctl.sample(in(false, 400));
    ctl.sample(in(false, 600));  // Decay -> Classify
    auto out = ctl.sample(in(false, 610));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::ShortBackoff), static_cast<int>(out.phase));
    out = ctl.sample(in(false, 610 + 1000));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Observe), static_cast<int>(out.phase));
    out = ctl.sample(in(false, 610 + 1001));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Startup), static_cast<int>(out.phase));
    out = ctl.sample(in(true, 610 + 1100));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Internal), static_cast<int>(out.phase));
    TEST_ASSERT_TRUE(out.just_enabled);
}

void test_backoff_sequence_1_2_5_10_30() {
    DaliSupplyController ctl;
    std::uint32_t t = 0;
    auto out = ctl.sample(in(false, t));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Observe), static_cast<int>(out.phase));
    t += 40;
    out = ctl.sample(in(false, t));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Startup), static_cast<int>(out.phase));
    const std::uint32_t expected[] = {1'000, 2'000, 5'000, 10'000, 30'000, 30'000};
    for (const std::uint32_t backoff : expected) {
        // Fail to raise the bus within startup_ms -> ShortBackoff.
        t += v3_startup_ms;
        out = ctl.sample(in(false, t));
        TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::ShortBackoff), static_cast<int>(out.phase));
        out = ctl.sample(in(false, t + backoff - 1));
        TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::ShortBackoff), static_cast<int>(out.phase));
        t += backoff;
        // Retry deadline: Observe, then Startup on the next sample (bus still low).
        out = ctl.sample(in(false, t));
        TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Observe), static_cast<int>(out.phase));
        out = ctl.sample(in(false, t + 1));
        TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::Startup), static_cast<int>(out.phase));
        t += 1;
    }
}

void test_external_supply_allows_frames_after_gear_settles() {
    DaliSupplyController ctl;
    auto out = ctl.sample(in(true, 0));
    TEST_ASSERT_FALSE(out.bus_usable);
    out = ctl.sample(in(true, 200));
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPhase::External), static_cast<int>(out.phase));
    TEST_ASSERT_TRUE(out.bus_usable);
    TEST_ASSERT_EQUAL_UINT32(200 + DaliSupplyConfig{}.gear_settle_ms, out.settle_until_ms);
    out = ctl.sample(in(false, 210));  // a DALI frame pulls the bus low
    TEST_ASSERT_TRUE(out.bus_usable);
}

void test_external_supply_works_with_internal_supply_disabled() {
    DaliSupplyController ctl;
    auto out = ctl.sample(in(false, 0, SupplyVariant::V3, SupplyMode::ForceOff));
    TEST_ASSERT_FALSE(out.bus_usable);
    out = ctl.sample(in(true, 1'000, SupplyVariant::V3, SupplyMode::ForceOff));
    TEST_ASSERT_TRUE(out.bus_usable);
    TEST_ASSERT_EQUAL(static_cast<int>(SupplyPin::DriveLow), static_cast<int>(out.pin));
    ctl.sample(in(false, 1'100, SupplyVariant::V3, SupplyMode::ForceOff));
    out = ctl.sample(
        in(false, 1'101 + DaliSupplyConfig{}.external_loss_ms, SupplyVariant::V3, SupplyMode::ForceOff));
    TEST_ASSERT_FALSE(out.bus_usable);
}

}  // namespace

void run_dali_supply_controller_tests() {
    UnitySetTestFile(__FILE__);
    RUN_TEST(test_v3_board_starts_and_stays_on);
    RUN_TEST(test_v3_board_starts_and_stays_on_with_auto_variant);
    RUN_TEST(test_v3_boot_with_external_supply_stays_off);
    RUN_TEST(test_v3_boot_low_enables_and_reaches_internal);
    RUN_TEST(test_v3_startup_timeout_goes_short_and_retries_with_backoff);
    RUN_TEST(test_v3_short_in_internal_drops_supply_then_classifies);
    RUN_TEST(test_v3_opposite_polarity_external_looks_like_short);
    RUN_TEST(test_v3_same_polarity_external_added_is_found_by_probe);
    RUN_TEST(test_v3_probe_without_external_returns_to_internal);
    RUN_TEST(test_v3_external_supply_lost_recovers_to_internal);
    RUN_TEST(test_force_off_never_enables_and_recovers);
    RUN_TEST(test_auto_resolves_v3_and_never_drives_low_while_probing_high);
    RUN_TEST(test_auto_resolves_v2);
    RUN_TEST(test_auto_high_bus_is_treated_as_external_never_driven);
    RUN_TEST(test_auto_neither_level_powers_bus_is_safe_short);
    RUN_TEST(test_v2_latch_mode_stays_off_until_reset);
    RUN_TEST(test_chattering_bus_does_not_oscillate_states);
    RUN_TEST(test_tick_wrap_is_safe);
    RUN_TEST(test_v3_internal_bus_loss_brownout_recovers);
    RUN_TEST(test_backoff_sequence_1_2_5_10_30);
    RUN_TEST(test_external_supply_allows_frames_after_gear_settles);
    RUN_TEST(test_external_supply_works_with_internal_supply_disabled);
}
