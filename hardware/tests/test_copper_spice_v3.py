"""ngspice on v3's routed copper: 24 V input, LM5180 DALI flyback, return-leg
limiter and the DALI physical layer."""

import itertools

import pytest
from copper_spice import (
    StitchedSystem,
    build_stitched_system,
    emit_system_netlist,
    find_mpn_pad_node,
    ngspice,
)


@pytest.fixture(scope="module")
def sys_ext() -> StitchedSystem:
    return build_stitched_system()


def test_input_reverse_polarity_and_surge_clamping(sys_ext: StitchedSystem):
    """`.op`: +24 V normal feed on J3.5 vs -30 V reverse polarity and an 80 V
    surge clamped by SMAJ33A; KNX J1 feed checked on the same copper."""
    sim = ngspice()
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_knx_prot = find_mpn_pad_node(sys_ext, "NCN5130MNTWG", "6", "main")
    n_vin = sys_ext.global_pad_node[("main", "J3", "5")]
    n_24v = find_mpn_pad_node(sys_ext, "SCT2601TVBR", "5", "main")
    n_gnda = sys_ext.gnda_node

    # 1. Normal +24 V on the field terminal and the KNX bus
    deck_fwd = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_in {n_vin} {n_gnda} DC 24.0",
            ".tran 10u 20m uic",
        ],
    )
    sim.run_deck(deck_fwd)
    v_knx_prot = sim.vec(f"v({n_knx_prot})")[-1]
    v_24 = sim.vec(f"v({n_24v})")[-1] - sim.vec(f"v({n_gnda})")[-1]
    assert 23.2 <= v_knx_prot <= 24.0, f"forward KNX_P_PROT={v_knx_prot:.2f} V"
    assert 23.0 <= v_24 <= 24.0, f"forward +24V bus={v_24:.2f} V (PTC+SS36 drop)"

    # 2. Reverse -30 V on J3.5: D2 SS36 blocks; +24V rail stays near zero
    deck_rev = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_in {n_vin} {n_gnda} DC -30.0",
            ".tran 10u 20m uic",
        ],
    )
    sim.run_deck(deck_rev)
    v_rev = sim.vec(f"v({n_24v})")[-1] - sim.vec(f"v({n_gnda})")[-1]
    assert -0.3 <= v_rev <= 0.2, f"reverse -30V leaked onto +24V: {v_rev:.3f} V"

    # 3. 80 V surge through 10 Ohm: SMAJ33A clamps the +24V bus
    deck_surge = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_surge v_src {n_gnda} DC 80.0",
            f"R_surge v_src {n_vin} 10.0",
            ".tran 10u 20m uic",
        ],
    )
    sim.run_deck(deck_surge)
    v_clamp = sim.vec(f"v({n_24v})")[-1] - sim.vec(f"v({n_gnda})")[-1]
    assert 35.0 <= v_clamp <= 46.0, f"SMAJ33A surge clamp out of range: {v_clamp:.2f} V"


def test_sct2601_buck_uvlo_regulation_and_usb_reverse_blocking(sys_ext: StitchedSystem):
    """`.dc` + `.op`: SCT2601 EN UVLO divider (100k/20k -> on ~7.3 V) starts the
    5 V buck inside the 18-32 V spec, regulates +5V ~5.0 V, and LM66100 blocks
    USB 5 V back-feed into the system rail."""
    sim = ngspice()
    n_vin = sys_ext.global_pad_node[("main", "J3", "5")]
    n_gnda = sys_ext.gnda_node
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_5v = find_mpn_pad_node(sys_ext, "LM66100DCKR", "1")
    n_5v_xiao = find_mpn_pad_node(sys_ext, "LM66100DCKR", "6")
    n_3v3 = find_mpn_pad_node(sys_ext, "102010636", "12")

    # 1. DC sweep of the 24 V input 4 -> 32 V (KNX bus unpowered)
    deck_sweep = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 0",
            f"V_in {n_vin} {n_gnda} DC 24.0",
            ".dc V_in 4 32 0.5",
        ],
    )
    sim.run_deck(deck_sweep)
    vin_sweep = sim.vec("v-sweep")
    v5_rail = sim.vec(f"v({n_5v})")
    on = [v for vin, v in zip(vin_sweep, v5_rail) if vin >= 12.0]
    off = [v for vin, v in zip(vin_sweep, v5_rail) if vin <= 6.0]
    assert on and all(4.85 <= v <= 5.20 for v in on), (
        f"+5V out of regulation over 12..32 V in: {min(on):.2f}..{max(on):.2f}"
    )
    assert off and all(v < 1.0 for v in off), f"buck still on below UVLO: {max(off):.2f} V"
    assert sim.vec(f"v({n_3v3})")[-1] > 3.0, "XIAO 3V3 not up at 32 V input"

    # 2. USB supplies 5 V on +5V_XIAO with the 24 V input off: LM66100 must
    # block back-feed into +5V (reverse-current blocking ideal diode).
    deck_usb = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 0",
            f"V_in {n_vin} {n_gnda} DC 0",
            f"V_usb {n_5v_xiao} {n_gnda} DC 5.0",
            ".tran 10u 20m uic",
        ],
    )
    sim.run_deck(deck_usb)
    v_backfeed = sim.vec(f"v({n_5v})")[-1] - sim.vec(f"v({n_gnda})")[-1]
    assert v_backfeed < 0.5, f"USB 5V back-fed onto +5V: {v_backfeed:.2f} V"


def test_dali_flyback_supply_enable_and_loop(sys_ext: StitchedSystem):
    """LM5180/TA7788 isolated DALI supply on the real copper:

    - DALI_PSU_EN hi-Z/0 V (unprogrammed MCU) -> converter OFF (VISO ~ 0)
    - EN = 3.3 V -> VISO ~16.8 V behind the SS110 feed, idle DA bus in the
      DALI forward-window, and 160 mA bus load still >= 9.5 V."""
    sim = ngspice()
    n_vin = sys_ext.global_pad_node[("main", "J3", "5")]
    n_gnda = sys_ext.gnda_node
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_da1 = sys_ext.global_pad_node[("main", "J3", "2")]
    n_da2 = sys_ext.global_pad_node[("main", "J3", "1")]
    n_viso = sys_ext.global_pad_node[("main", "D8", "1")]   # DALI_ISO16V
    n_en = sys_ext.global_pad_node[("main", "U5", "4")]     # DALI_EN
    # DALI_ENGATE: with EN already pre-charged (.ic), the µs-order Q1 base
    # rise would let R_gp pull ENGATE high for an instant -> Q_DIS dumps C_EN
    # (real ~1.3 s hiccup retry). Initialising ENGATE low models "enable
    # already asserted", which is what the EN .ic intends.
    n_engate = sys_ext.global_pad_node[("main", "Q1", "3")]
    n_q1b = sys_ext.global_pad_node[("main", "Q1", "1")]
    ic_en = [".ic v(c_int_main_C26)=4.0", f".ic v({n_en})=4.0", f".ic v({n_engate})=0", f".ic v({n_q1b})=0.7"]
    feed = [f"V_knx {n_knx_in} 0 DC 24.0", f"V_in {n_vin} {n_gnda} DC 24.0"]

    # 1. Unprogrammed MCU: GPIO hi-Z -> supply must stay OFF
    deck_off = emit_system_netlist(sys_ext, extra_lines=[*feed, ".tran 10u 50m uic"])
    sim.run_deck(deck_off)
    n_gndd = sys_ext.gndd_node
    assert abs(sim.vec(f"v({n_viso})")[-1] - sim.vec(f"v({n_gndd})")[-1]) < 1.0, (
        f"VISO up with EN floating: {sim.vec(f'v({n_viso})')[-1]:.2f} V"
    )
    assert abs(sim.vec(f"v({n_en})")[-1] - sim.vec(f"v({n_gnda})")[-1]) < 1.2, "DALI_EN must be low with GPIO hi-Z"

    # 2. Enabled: VISO regulates ~17 V no-load, idle bus within 12..18 V
    # (`.ic` pre-charges C_EN so the ~1.3 s enable delay does not dominate the sim)
    deck_on = emit_system_netlist(
        sys_ext, v_psu_en_gpio="DC 3.3", extra_lines=[*feed, *ic_en, ".tran 10u 50m uic"])
    sim.run_deck(deck_on)
    v_viso = sim.vec(f"v({n_viso})")[-1] - sim.vec(f"v({sys_ext.gndd_node})")[-1]
    v_bus = sim.vec(f"v({n_da1})")[-1] - sim.vec(f"v({n_da2})")[-1]
    assert 15.0 <= v_viso <= 18.5, f"DALI_ISO16V={v_viso:.2f} V"
    assert 12.0 <= v_bus <= 18.0, f"idle DA bus={v_bus:.2f} V"

    # 3. 160 mA bus load (DALI max per supply) still in the valid window
    deck_load = emit_system_netlist(
        sys_ext, v_psu_en_gpio="DC 3.3",
        extra_lines=[*feed, *ic_en, f"R_daload {n_da1} {n_da2} 100", ".tran 10u 50m uic"])
    sim.run_deck(deck_load)
    v_bus = sim.vec(f"v({n_da1})")[-1] - sim.vec(f"v({n_da2})")[-1]
    assert 9.5 <= v_bus <= 18.0, f"160 mA-loaded DA bus={v_bus:.2f} V"


def test_dali_external_supply_blocking(sys_ext: StitchedSystem):
    """Converter OFF, external DALI supply ramped 0..+25..-25 V across DA1/DA2:
    the SS110 series diode must keep it out of VISO and off the +24 V rail.

    A ramp in time, not a .dc sweep: at some voltages ngspice's DC solver returns a point that breaks
    Kirchhoff's current law (21 A into the +24 V node with no path out), at others on x86-64 than on arm64."""
    sim = ngspice()
    n_vin = sys_ext.global_pad_node[("main", "J3", "5")]
    n_gnda = sys_ext.gnda_node
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_da1 = sys_ext.global_pad_node[("main", "J3", "2")]
    n_da2 = sys_ext.global_pad_node[("main", "J3", "1")]
    n_viso = sys_ext.global_pad_node[("main", "D8", "1")]
    n_24v = find_mpn_pad_node(sys_ext, "SCT2601TVBR", "5", "main")
    deck = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_in {n_vin} {n_gnda} DC 24.0",
            f"V_ext {n_da1} {n_da2} PWL(0 0 20m 25 40m 25 80m -25 100m -25)",
            ".tran 50u 100m",
        ],
    )
    sim.run_deck(deck)
    viso = [a - b for a, b in zip(sim.vec(f"v({n_viso})"), sim.vec(f"v({sys_ext.gndd_node})"))]
    v24 = [a - b for a, b in zip(sim.vec(f"v({n_24v})"), sim.vec(f"v({n_gnda})"))]
    v_ext = [a - b for a, b in zip(sim.vec(f"v({n_da1})"), sim.vec(f"v({n_da2})"))]
    assert max(v_ext) > 24.9 and min(v_ext) < -24.9, "the ramp did not cover -25..+25 V"
    assert max(abs(i) for i in sim.vec("i(v_in)")) < 0.1, "converter off: no real load on the 24 V input"
    assert max(abs(v) for v in viso) < 1.0, (
        f"external bus leaked into VISO: max {max(abs(v) for v in viso):.2f} V"
    )
    assert min(v24) > 20.0, f"external supply dragged +24V: min {min(v24):.2f} V"


def test_dali_short_circuit_limit(sys_ext: StitchedSystem):
    """Hard short across DA1/DA2 with the supply enabled: the return-leg
    ATL431/AOD444 limiter must hold the bus inside its guaranteed window
    160..185 mA (2 x 2.5 V / 30 R = 166 mA nominal incl. ATL431-A +-1% +
    R_s 1%; DALI absolute max 250 mA, spec minimum deliverable 160 mA)."""
    sim = ngspice()
    n_vin = sys_ext.global_pad_node[("main", "J3", "5")]
    n_gnda = sys_ext.gnda_node
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_da1 = sys_ext.global_pad_node[("main", "J3", "2")]
    n_da2 = sys_ext.global_pad_node[("main", "J3", "1")]
    n_en5 = sys_ext.global_pad_node[("main", "U5", "4")]
    deck = emit_system_netlist(
        sys_ext, v_psu_en_gpio="DC 3.3",
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_in {n_vin} {n_gnda} DC 24.0",
            ".ic v(c_int_main_C26)=4.0",
            f".ic v({n_en5})=4.0",
            f".ic v({sys_ext.global_pad_node[('main', 'Q1', '3')]})=0",
            f".ic v({sys_ext.global_pad_node[('main', 'Q1', '1')]})=0.7",
            f"V_short {n_da1} da_short DC 0",
            f"R_short da_short {n_da2} 0.05",
            ".tran 0.05m 6m uic",
        ],
    )
    sim.run_deck(deck)
    t = sim.vec("time")
    i_short = [abs(v) for v in sim.vec("i(v_short)")]
    i_peak = max(i_short)
    i_after_2ms = [i for tt, i in zip(t, i_short) if tt > 0.002]
    i_lim = max(i_after_2ms)
    assert i_peak <= 0.250, f"short-circuit peak {i_peak*1e3:.0f} mA exceeds 250 mA"
    assert 0.160 <= i_lim <= 0.185, (
        f"limiter out of guaranteed band: max {i_lim*1e3:.0f} mA (want 160..185)"
    )

    # Same deck, now with a real 160 mA gear load instead of the hard short:
    # the copper bench must show the DALI bus still inside the >= 12 V band.
    sim2 = ngspice()
    deck2 = emit_system_netlist(
        sys_ext, v_psu_en_gpio="DC 3.3",
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_in {n_vin} {n_gnda} DC 24.0",
            ".ic v(c_int_main_C26)=4.0",
            f".ic v({n_en5})=4.0",
            f".ic v({sys_ext.global_pad_node[('main', 'Q1', '3')]})=0",
            f".ic v({sys_ext.global_pad_node[('main', 'Q1', '1')]})=0.7",
            f"B_load {n_da1} {n_da2} I = {{0.160 * 0.5 * (1.0 + stanh(time / 0.0005))}}",
            ".tran 0.05m 6m uic",
        ],
    )
    sim2.run_deck(deck2)
    sim2.vec("time")
    v_da1 = sim2.vec(f"v({n_da1})")
    v_da2 = sim2.vec(f"v({n_da2})")
    v_bus = [a - b for a, b in zip(v_da1, v_da2)][-1]
    assert v_bus >= 12.0, (
        f"DA bus at 160 mA gear load = {v_bus:.2f} V < 12 V guaranteed"
    )


def test_ac_filter_stability_and_adc_ladder_noise(sys_ext: StitchedSystem):
    """`.ac` + `.noise` (`setplot noise1` & `noise2`): verifies BTN_LADDER RC filter
    corner (~159 Hz, >30 dB HF rejection at 100 kHz, zero peaking) and integrated RMS noise."""
    sim = ngspice()
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_aux_in = sys_ext.global_pad_node[("main", "J3", "5")]
    n_btn = sys_ext.global_pad_node[("main", "U12", "3")]

    # 1. AC frequency response from +3V3 rail into BTN_LADDER ADC input (10k + 100nF -> fc ~ 159 Hz)
    deck_ac = emit_system_netlist(
        sys_ext,
        v33_ac_mag=1.0,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 24.0",
            ".ac dec 25 1 100k",
        ],
    )
    sim.run_deck(deck_ac)
    assert len(sim.vec("frequency")) > 50
    # Domain-referenced gain: SELV-SYS floats (only ~15 pF isolation to node 0),
    # so measure the RC transfer function against the UI board's own rail/GND.
    n_ui_gnd = sys_ext.global_pad_node[("ui", "J1", "2")]
    n_ui_3v3 = sys_ext.global_pad_node[("ui", "J1", "1")]
    v_btn = sim.cvec(f"v({n_btn})")
    v_uignd = sim.cvec(f"v({n_ui_gnd})")
    v_ui33 = sim.cvec(f"v({n_ui_3v3})")
    mag = [abs(a - b) / max(abs(c - b), 1e-12) for a, b, c in zip(v_btn, v_uignd, v_ui33)]
    assert max(mag) <= 1.02, f"undamped peaking detected on BTN_LADDER: max gain {max(mag):.3f}"
    gain_1hz = mag[0]
    gain_100khz = mag[-1]
    assert 0.98 <= gain_1hz <= 1.01
    assert gain_100khz < 0.005, f"BTN_LADDER HF rejection insufficient at 100 kHz: {gain_100khz:.4f}"

    # 1b. Closed-loop SCT2601 buck power-rail AC PSRR / LC damping check (+24V AC ripple -> +5V)
    n_v24 = find_mpn_pad_node(sys_ext, "SCT2601TVBR", "5", "main")
    n_5v = find_mpn_pad_node(sys_ext, "LM66100DCKR", "1", "main")
    deck_buck_ac = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_24v_ac {n_v24} {sys_ext.gnda_node} DC 24.0 AC 1.0",
            ".ac dec 25 10 1Meg",
        ],
    )
    sim.run_deck(deck_buck_ac)
    psrr_mag = [abs(a - b) for a, b in zip(sim.cvec(f"v({n_5v})"), sim.cvec(f"v({sys_ext.gnda_node})"))]
    # Closed-loop buck + real L + Cout must attenuate line ripple (< 0.25 V/V everywhere, no >6 dB LC spike)
    assert max(psrr_mag) < 0.25, f"SCT2601 buck loop peaking / poor PSRR: max |Vout/Vin|={max(psrr_mag):.3f}"

    # 2. Thermal noise analysis (.noise -> setplot noise1 spectral + noise2 integrated RMS)
    deck_noise = emit_system_netlist(
        sys_ext,
        v33_ac_mag=1.0,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 24.0",
            f".noise v({n_btn},{sys_ext.gnda_node}) v_3v3_ac dec 20 1 100k",
        ],
    )
    sim.run_deck(deck_noise)
    sim.cmd("setplot noise1")
    spec = sim.vec("onoise_spectrum")
    assert len(spec) > 50 and max(spec) < 1e-6
    sim.cmd("setplot noise2")
    onoise_rms = sim.vec("onoise_total")[0]
    assert 50e-9 <= onoise_rms <= 10e-6, f"unexpected ADC ladder integrated RMS noise: {onoise_rms:.3e} V"


def test_dali_rx_thresholds_and_tx_low_bit(sys_ext: StitchedSystem):
    """DALI line interface on real copper:
    - RX path (bridge + zener + TLP383 U10): DALI_RX reads HIGH (<0.5 V bus
      activity) vs LOW for a valid forward-window bus.
    - TX path (DALI_TX GPIO -> TLP383 U9 -> Q7/Q8 IRLML0060 on DA_P): pulls
      the bus below 4.5 V for a low bit and releases it."""
    sim = ngspice()
    n_vin = sys_ext.global_pad_node[("main", "J3", "5")]
    n_gnda = sys_ext.gnda_node
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_da1 = sys_ext.global_pad_node[("main", "J3", "2")]
    n_da2 = sys_ext.global_pad_node[("main", "J3", "1")]
    n_dali_rx = sys_ext.global_pad_node[("main", "U12", "9")]
    feed = [f"V_knx {n_knx_in} 0 DC 24.0", f"V_in {n_vin} {n_gnda} DC 24.0"]

    # 1. RX thresholds with the internal supply OFF and an external bus sweep
    deck_rx = emit_system_netlist(
        sys_ext,
        extra_lines=[
            *feed,
            f"V_ext {n_da1} {n_da2} DC 0",
            ".dc V_ext 0 20 0.5",
        ],
    )
    sim.run_deck(deck_rx)
    vext = sim.vec("v-sweep")
    rx = [a - b for a, b in zip(sim.vec(f"v({n_dali_rx})"), sim.vec(f"v({n_gnda})"))]
    low_bus = [r for v, r in zip(vext, rx) if v <= 6.5]
    high_bus = [r for v, r in zip(vext, rx) if v >= 12.0]
    assert low_bus and min(low_bus) > 2.0, (
        f"DALI_RX not released on a low/absent bus: min {min(low_bus or [0]):.2f} V"
    )
    assert high_bus and max(high_bus) < 1.0, (
        f"DALI_RX not asserted on a valid bus: max {max(high_bus or [9]):.2f} V"
    )

    # 2. TX low bit: internal supply on, DALI_TX pulse drags DA bus < 4.5 V
    n_en_tx = sys_ext.global_pad_node[("main", "U5", "4")]
    deck_tx = emit_system_netlist(
        sys_ext,
        v_psu_en_gpio="DC 3.3",
        # Single low bit (explicit PWL: PULSE's per parameter repeats the
        # 0.9 ms pulse every 2 ms, which turns into permanent TX traffic).
        v_dali_tx_gpio="PWL(0 0 1.0m 0 1.01m 3.3 1.9m 3.3 1.91m 0 999m 0)",
        extra_lines=[*feed, ".ic v(c_int_main_C26)=4.0", f".ic v({n_en_tx})=4.0", f".ic v({sys_ext.global_pad_node[("main", "Q1", "3")]})=0",
            f".ic v({sys_ext.global_pad_node[("main", "Q1", "1")]})=0.7", ".tran 20u 9m uic"],
    )
    sim.run_deck(deck_tx)
    t = sim.vec("time")
    vbus = [a - b for a, b in zip(sim.vec(f"v({n_da1})"), sim.vec(f"v({n_da2})"))]
    during = [v for tt, v in zip(t, vbus) if 0.0012 <= tt <= 0.0018]
    # bounded-power feed needs ~3-4 ms to restore the bus cap after a
    # full low bit; check the recovered window, not the settling tail.
    after = [v for tt, v in zip(t, vbus) if tt >= 0.006]
    assert during and max(during) < 4.5, f"TX low bit only reached {max(during or [9]):.2f} V"
    assert after and min(after) > 12.0, f"bus did not recover after TX: {min(after or [0]):.2f} V"


def test_dcls_zdc_clamp_switching_level(sys_ext: StitchedSystem):
    """Switching-level deck driven by the copper-extracted node names of the
    real ZDC clamp: +24V -> T1 primary (Lp 25 uH + Llk 0.6 uH) -> SW with an
    ideal switch (Ron 0.45 Ohm, 1.2 us on / 2.0 us off) and Coss 150 pF.
    The series chain SMAJ22A + US1J is emitted with each diode's A/K taken
    from its PHYSICAL pads (D_SMA pin 1 = K, pin 2 = A), so a board on which
    D_CLS sits rotated lands the defect directly in the simulation.
    Gates: on-time current from +24V through the clamp chain into SW < 1 mA
    (a reversed D_CLS conducts +24V -> D_CLS -> D_CLAMP -> SW every on-time),
    and the leakage spike clamps SW below 95 V at 32 V input. A deck with
    D_CLS deliberately swapped must violate the 1 mA gate (mutation check)."""
    n_v24 = sys_ext.global_pad_node[("main", "D_CLS", "1")]
    n_mid = sys_ext.global_pad_node[("main", "D_CLS", "2")]
    n_sw = sys_ext.global_pad_node[("main", "D_CLAMP", "1")]
    n_gnd = sys_ext.gnda_node
    # Copper topology proof: the series midpoint really is D_CLS.2--D_CLAMP.2,
    # and SW really is T1.3 / U5.1 (LM5180 SW pin).
    assert n_mid == sys_ext.global_pad_node[("main", "D_CLAMP", "2")]
    assert n_sw == sys_ext.global_pad_node[("main", "T1", "3")]
    assert n_sw == sys_ext.global_pad_node[("main", "U5", "1")]
    assert n_v24 == sys_ext.global_pad_node[("main", "T1", "2")]

    def emit_deck(vin: float, *, dcls_reversed: bool = False) -> str:
        # US1J (D_SMA): pad 1 = cathode, pad 2 = anode. On the board pad 1
        # lands on +24V and pad 2 on the zener midpoint; the mutation swaps
        # the model terminals exactly as a 180-degree-rotated diode would.
        d_a, d_k = (n_v24, n_mid) if dcls_reversed else (n_mid, n_v24)
        return "\n".join([
            "ZDC clamp switching-level check (copper-extracted nodes)",
            # ground must be node 0 in ngspice: tie the extracted GNDA node to it
            f"Vgnd {n_gnd} 0 DC 0",
            f"V24 {n_v24} {n_gnd} DC {vin}",
            f"Lp {n_v24} lk_top 25u",
            f"Lk lk_top {n_sw} 0.6u",
            f"Dclamp {n_mid} {n_sw} DSMAJ22",
            f"Vcls {d_a} dcls_a DC 0",
            f"Dcls dcls_a {d_k} DUS1J",
            f"S1 {n_sw} {n_gnd} n_gate {n_gnd} SWM",
            f"Rs {n_sw} {n_gnd} 1e6",
            f"Vg n_gate {n_gnd} PULSE(0 5 0 1n 1n 1.2u 3.2u)",
            f"Coss {n_sw} {n_gnd} 150p",
            ".model SWM SW(Ron=0.45 Roff=1e6 Vt=2.5 Vh=0.5)",
            ".options gmin=1e-9 reltol=0.01",
            ".model DSMAJ22 D(Is=1e-9 N=1.0 Rs=0.9 BV=22 IBV=25m)",
            ".model DUS1J D(Is=3e-7 N=2.0 Rs=0.05 BV=650 IBV=5u)",
            ".tran 2n 30u uic",
            ".end",
        ])

    sim = ngspice()
    sim.run_deck(emit_deck(24.0))
    sim.vec("time")
    i_cls = sim.vec("i(vcls)")
    v_gate = sim.vec("v(n_gate)")
    i_on = [abs(i) for i, g in zip(i_cls, v_gate) if g > 2.5]
    assert max(i_on) < 1e-3, (
        f"on-time clamp-chain current {max(i_on)*1e3:.1f} mA >= 1 mA — "
        "+24V conducts through D_CLS into SW (D_CLS orientation defect)"
    )
    # Zener bound sanity: clamp must actually engage on the leakage spike
    # (peak above VIN, bounded by zener + diode, never the Coss runaway).
    v_sw = sim.vec(f"v({n_sw})")
    assert 26.0 < max(v_sw) < 60.0, f"SW peak {max(v_sw):.1f} V — clamp not engaging correctly"

    # 32 V worst-case input: SW peak must stay under the 95 V goal
    # (32 + 22 V zener + US1J drop ~= 57 V; LM5180 SW abs max 65 V is met,
    # 95 V is the design's own ceiling incl. margin).
    sim.run_deck(emit_deck(32.0))
    v_sw32 = sim.vec(f"v({n_sw})")
    assert max(v_sw32) < 95.0, f"SW peak at 32 V input = {max(v_sw32):.1f} V >= 95 V"

    # Mutation: D_CLS rotated 180 degrees — the 1 mA on-time gate MUST bite.
    sim.run_deck(emit_deck(24.0, dcls_reversed=True))
    sim.vec("time")
    i_cls_m = sim.vec("i(vcls)")
    v_gate_m = sim.vec("v(n_gate)")
    i_on_m = [abs(i) for i, g in zip(i_cls_m, v_gate_m) if g > 2.5]
    assert max(i_on_m) > 1e-3, (
        f"mutation not detected: reversed D_CLS on-time current "
        f"{max(i_on_m)*1e3:.2f} mA stayed under the 1 mA gate"
    )


def test_ui_button_ladder_states_and_ws2812b_5v_level_shifter(sys_ext: StitchedSystem):
    """`.op` + `.tran` across mated main<->ui boards: verifies all 4 button ADC
    states (>= 280 mV separation) and 3.3 V -> 5.0 V WS2812B data level shifting."""
    sim = ngspice()
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_aux_in = sys_ext.global_pad_node[("main", "J3", "5")]
    n_btn = sys_ext.global_pad_node[("main", "U12", "3")]
    n_d1_din = sys_ext.global_pad_node[("ui", "D1", "4")]

    levels: dict[str, float] = {}
    for label, sw1, sw2 in [
        ("none", False, False),
        ("reset", False, True),
        ("scroll", True, False),
        ("both", True, True),
    ]:
        deck = emit_system_netlist(
            sys_ext,
            sw1_closed=sw1,
            sw2_closed=sw2,
            extra_lines=[
                f"V_knx {n_knx_in} 0 DC 24.0",
                f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 24.0",
                ".tran 10u 20m uic",
            ],
        )
        sim.run_deck(deck)
        levels[label] = sim.vec(f"v({n_btn})")[-1] - sim.vec(f"v({sys_ext.gnda_node})")[-1]

    assert levels["none"] == pytest.approx(3.30, abs=0.05)
    assert levels["reset"] == pytest.approx(2.20, abs=0.06)
    assert levels["scroll"] == pytest.approx(1.65, abs=0.06)
    assert levels["both"] == pytest.approx(1.32, abs=0.06)
    ordered = [levels["none"], levels["reset"], levels["scroll"], levels["both"]]
    assert all(hi - lo >= 0.28 for hi, lo in itertools.pairwise(ordered))

    # 3.3 V LED_DATA pulse through SN74AHCT1G125 + 330R produces full 5 V swing at D1.DIN
    deck_led = emit_system_netlist(
        sys_ext,
        v_led_gpio="PULSE(0 3.3 2u 20n 20n 5u 10u)",
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 24.0",
            ".tran 100n 10u",
        ],
    )
    sim.run_deck(deck_led)
    v_din = sim.vec(f"v({n_d1_din})")
    assert min(v_din) <= 0.15 and max(v_din) >= 4.75, (
        f"WS2812B 5 V level shifter swing {min(v_din):.2f}..{max(v_din):.2f} V insufficient"
    )
