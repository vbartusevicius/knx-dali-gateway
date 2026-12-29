"""ngspice on v2's routed copper: KNX-fed buck, isolated AUX input with priority
hand-over, and the REM3 DALI supply with its limiter and shut-off."""

import itertools

import pytest
from copper_spice import (
    VARIANT,
    StitchedSystem,
    build_stitched_system,
    emit_system_netlist,
    find_mpn_pad_node,
    ngspice,
)

pytestmark = pytest.mark.skipif(VARIANT != "v2", reason="v2 supply topology")


@pytest.fixture(scope="module")
def sys_ext() -> StitchedSystem:
    return build_stitched_system()


def test_input_reverse_polarity_and_surge_clamping(sys_ext: StitchedSystem):
    """`.op` + `.dc`: +24V normal feed vs -30V reverse polarity and surge clamping
    on both KNX (J1) and AUX (J2) terminals."""
    sim = ngspice()
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_knx_prot = find_mpn_pad_node(sys_ext, "NCN5130MNTWG", "6", "main")
    n_aux_in = sys_ext.global_pad_node[("main", "J2", "1")]
    n_aux_p = find_mpn_pad_node(sys_ext, "REM3-2415S/A/CTRL", "22", "main")
    n_gnda = sys_ext.gnda_node

    # 1. Normal +24 V on KNX and +24 V on AUX
    deck_fwd = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_aux {n_aux_in} {n_gnda} DC 24.0",
            ".op",
        ],
    )
    sim.run_deck(deck_fwd)
    v_knx_prot = sim.vec(f"v({n_knx_prot})")[0]
    v_aux_p = sim.vec(f"v({n_aux_p})")[0] - sim.vec(f"v({n_gnda})")[0]
    assert 23.2 <= v_knx_prot <= 24.0, f"forward KNX_P_PROT={v_knx_prot:.2f} V"
    assert 23.0 <= v_aux_p <= 24.0, f"forward AUX_P={v_aux_p:.2f} V"

    # 2. Reverse -30 V on BOTH KNX and AUX: Schottky diodes block reverse bias cleanly
    deck_rev = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC -30.0",
            f"V_aux {n_aux_in} {n_gnda} DC -30.0",
            ".op",
        ],
    )
    sim.run_deck(deck_rev)
    v_knx_rev = sim.vec(f"v({n_knx_prot})")[0]
    v_aux_rev = sim.vec(f"v({n_aux_p})")[0] - sim.vec(f"v({n_gnda})")[0]
    assert -0.25 <= v_knx_rev <= 0.1, f"reverse -30V leaked onto KNX_P_PROT={v_knx_rev:.3f} V"
    assert -0.25 <= v_aux_rev <= 0.1, f"reverse -30V leaked onto AUX_P={v_aux_rev:.3f} V"

    # 3. Surge overload clamping on AUX via 10 Ohm source resistance (80 V surge clamped by SMAJ33A < 45 V)
    deck_surge = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_aux_s aux_src {n_gnda} DC 80.0",
            f"R_aux_s aux_src {n_aux_in} 10.0",
            ".op",
        ],
    )
    sim.run_deck(deck_surge)
    v_aux_clamp = sim.vec(f"v({n_aux_p})")[0] - sim.vec(f"v({n_gnda})")[0]
    assert 35.0 <= v_aux_clamp <= 44.0, f"SMAJ33A surge clamp out of range: {v_aux_clamp:.2f} V"


def test_buck_uvlo_regulation_and_usb_reverse_blocking(sys_ext: StitchedSystem):
    """`.dc` + `.op`: SGM61410 EN UVLO starts below 16.4 V (21 V KNX bus), stops above
    9.7 V (NCN5130 VFILT reset), regulates +5V_BUCK ~4.94 V, and LM66100 blocks USB 5 V back-feed."""
    sim = ngspice()
    n_vfilt = find_mpn_pad_node(sys_ext, "SGM61410XN6G(TOKMAS)", "5", "main")
    n_5v = find_mpn_pad_node(sys_ext, "LM66100DCKR", "1")
    n_5v_xiao = find_mpn_pad_node(sys_ext, "LM66100DCKR", "6")
    n_3v3 = find_mpn_pad_node(sys_ext, "102010636", "12")
    n_aux_in = sys_ext.global_pad_node[("main", "J2", "1")]

    # 1. DC sweep VFILT 8 V -> 26 V with AUX=0 (KNX-only power)
    deck_uvlo = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_vfilt {n_vfilt} 0 DC 20.0",
            f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 0.0",
            ".dc V_vfilt 8.0 26.0 0.25",
        ],
    )
    sim.run_deck(deck_uvlo)
    vfilt_sweep = sim.vec("v-sweep")
    v5_rail = sim.vec(f"v({n_5v})")
    v33_rail = sim.vec(f"v({n_3v3})")

    # At VFILT <= 9.7 V (NCN5130 reset guard), buck must be OFF (< 0.5 V)
    off_vals = [v5 for vf, v5 in zip(vfilt_sweep, v5_rail) if vf <= 9.7]
    assert max(off_vals) < 0.5, f"buck failed to shut off before NCN5130 reset: {max(off_vals):.2f} V"

    # At VFILT >= 16.5 V (21 V KNX bus minus coupler drop), buck + 3V3 must be fully ON
    on_v5 = [v5 for vf, v5 in zip(vfilt_sweep, v5_rail) if vf >= 16.5]
    on_v33 = [v3 for vf, v3 in zip(vfilt_sweep, v33_rail) if vf >= 16.5]
    assert all(4.45 <= v5 <= 4.95 for v5 in on_v5), f"KNX-only +5V rail out of regulation: {min(on_v5):.2f}..{max(on_v5):.2f}"
    assert all(3.25 <= v3 <= 3.35 for v3 in on_v33), f"XIAO +3V3 out of regulation: {min(on_v33):.2f}..{max(on_v33):.2f}"

    # 2. USB-only service mode (+5V_XIAO driven to 5.0 V while KNX=0 and AUX=0): LM66100 blocks back-feed
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    deck_usb = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 0.0",
            f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 0.0",
            f"V_usb {n_5v_xiao} 0 DC 5.0",
            ".op",
        ],
    )
    sim.run_deck(deck_usb)
    v5_backfed = sim.vec(f"v({n_5v})")[0]
    assert v5_backfed < 0.05, f"LM66100 failed to block USB 5V back-feed onto +5V core rail: {v5_backfed:.3f} V"


def test_core_power_priority_mux_and_hot_unplug_transient(sys_ext: StitchedSystem):
    """`.op` + `.tran`: AUX converter takes priority (~4.98 V via AO3401A PMOS while
    B5819W reverse-blocks KNX buck), and hot-unplugging AUX hands over seamlessly to KNX."""
    sim = ngspice()
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_aux_in = sys_ext.global_pad_node[("main", "J2", "1")]
    n_gnda = sys_ext.gnda_node
    n_5v = find_mpn_pad_node(sys_ext, "AO3401A", "2", "main")
    n_5v_aux = find_mpn_pad_node(sys_ext, "AO3401A", "3", "main")
    n_pfet_g = find_mpn_pad_node(sys_ext, "AO3401A", "1", "main")
    n_3v3 = find_mpn_pad_node(sys_ext, "102010636", "12")

    # 1. Both AUX (24 V) and KNX (24 V) present: Q9 PMOS gate pulled near 0 V, +5V fed from +5V_AUX
    deck_dual = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_aux {n_aux_in} {n_gnda} DC 24.0",
            ".op",
        ],
    )
    sim.run_deck(deck_dual)
    assert sim.vec(f"v({n_pfet_g})")[0] < 0.2, "Q9 PMOS gate not pulled low when AUX is healthy"
    assert 4.90 <= sim.vec(f"v({n_5v})")[0] <= 5.05
    assert abs(sim.vec(f"v({n_5v_aux})")[0] - sim.vec(f"v({n_5v})")[0]) < 0.05

    # 2. Transient hot-unplug of AUX at t=200 us while KNX (24 V) is present
    deck_tran = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_aux {n_aux_in} {n_gnda} PULSE(24.0 0.0 200u 20u 20u 10m 20m)",
            ".tran 5u 1.5m",
        ],
    )
    sim.run_deck(deck_tran)
    v5_t = sim.vec(f"v({n_5v})")
    v33_t = sim.vec(f"v({n_3v3})")
    assert min(v5_t) >= 4.40, f"+5V drooped below 4.40 V during AUX->KNX handover: {min(v5_t):.2f} V"
    assert min(v33_t) >= 3.25, f"+3V3 glitched during AUX->KNX handover: {min(v33_t):.2f} V"


def test_ac_filter_stability_and_adc_ladder_noise(sys_ext: StitchedSystem):
    """`.ac` + `.noise` (`setplot noise1` & `noise2`): verifies BTN_LADDER RC filter
    corner (~159 Hz, >30 dB HF rejection at 100 kHz, zero peaking) and integrated RMS noise."""
    sim = ngspice()
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_aux_in = sys_ext.global_pad_node[("main", "J2", "1")]
    n_btn = find_mpn_pad_node(sys_ext, "102010636", "3")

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
    mag = [abs(c) for c in sim.cvec(f"v({n_btn})")]
    assert max(mag) <= 1.02, f"undamped peaking detected on BTN_LADDER: max gain {max(mag):.3f}"
    gain_1hz = mag[0]
    gain_100khz = mag[-1]
    assert 0.98 <= gain_1hz <= 1.01
    assert gain_100khz < 0.005, f"BTN_LADDER HF rejection insufficient at 100 kHz: {gain_100khz:.4f}"

    # 1b. Closed-loop SGM61410 buck power-rail AC PSRR / LC damping check (VFILT AC ripple -> +5V_BUCK)
    n_vfilt = find_mpn_pad_node(sys_ext, "SGM61410XN6G(TOKMAS)", "5", "main")
    n_5v_buck = find_mpn_pad_node(sys_ext, "B5819W SL", "2", "main")
    deck_buck_ac = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_vfilt_ac {n_vfilt} 0 DC 20.0 AC 1.0",
            f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 0.0",
            ".ac dec 25 10 1Meg",
        ],
    )
    sim.run_deck(deck_buck_ac)
    psrr_mag = [abs(c) for c in sim.cvec(f"v({n_5v_buck})")]
    # Closed-loop buck + real L2 (4.7uH) + 2x22uF Cout must attenuate line ripple (< 0.25 V/V everywhere, no >6 dB LC spike)
    assert max(psrr_mag) < 0.25, f"SGM61410 buck loop peaking / poor PSRR: max |Vout/Vin|={max(psrr_mag):.3f}"

    # 2. Thermal noise analysis (.noise -> setplot noise1 spectral + noise2 integrated RMS)
    deck_noise = emit_system_netlist(
        sys_ext,
        v33_ac_mag=1.0,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 24.0",
            f".noise v({n_btn}) v_3v3_ac dec 20 1 100k",
        ],
    )
    sim.run_deck(deck_noise)
    sim.cmd("setplot noise1")
    spec = sim.vec("onoise_spectrum")
    assert len(spec) > 50 and max(spec) < 1e-6
    sim.cmd("setplot noise2")
    onoise_rms = sim.vec("onoise_total")[0]
    assert 50e-9 <= onoise_rms <= 10e-6, f"unexpected ADC ladder integrated RMS noise: {onoise_rms:.3e} V"


def test_dali_supply_limiter_ctrl_shutoff_tx_and_rx_thresholds(sys_ext: StitchedSystem):
    """End-to-end DALI verification on copper-extracted circuit:
    - Internal supply idle voltage (14..15 V) & quiescent sink (< 2 mA)
    - Short-circuit current limiting via MJD45H11 + 3R3 + BC857C (150..240 mA <= 250 mA)
    - DALI_SUPPLY_OFF GPIO shuts off REC3 via optocoupler + 5.6 V CTRL clamp
    - DALI RX zener + two-NPN limiter: HIGH (>3 V) at <=6.5 V bus, LOW (<0.4 V) at >=9.5 V bus
    - DALI TX: <4.5 V at 250 mA sink, V_GS held >=4.5 V across 1.3 ms collision break, 12 V zener clamp, fault clamp."""
    sim = ngspice()
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_aux_in = sys_ext.global_pad_node[("main", "J2", "1")]
    n_da1 = sys_ext.global_pad_node[("main", "J3", "1")]
    n_da2 = sys_ext.global_pad_node[("main", "J3", "2")]
    n_dali_rx = find_mpn_pad_node(sys_ext, "102010636", "9")
    n_dali_gate = find_mpn_pad_node(sys_ext, "IRLML0060TRPBF", "1")
    n_gndd = sys_ext.gndd_node

    # 1. Internal DALI supply idle (JP1 closed, DALI_SUPPLY_OFF = 0 V)
    deck_idle = emit_system_netlist(
        sys_ext,
        jp1_closed=True,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 24.0",
            ".op",
        ],
    )
    sim.run_deck(deck_idle)
    v_bus_idle = sim.vec(f"v({n_da1})")[0] - sim.vec(f"v({n_da2})")[0]
    assert 13.8 <= v_bus_idle <= 15.2, f"internal DALI idle bus voltage={v_bus_idle:.2f} V"
    assert sim.vec(f"v({n_dali_rx})")[0] < 0.35, "DALI_RX must be active-low when bus idles high"

    # 2. Sustained DALI bus short (0.05 Ohm across DA1-DA2): MJD45H11 + BC857C + 3R3 limits current <= 250 mA
    deck_short = emit_system_netlist(
        sys_ext,
        jp1_closed=True,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 24.0",
            f"V_short {n_da1} da_sh DC 0",
            f"R_short da_sh {n_da2} 0.05",
            ".op",
        ],
    )
    sim.run_deck(deck_short)
    i_short = abs(sim.vec("i(v_short)")[0])
    assert 0.145 <= i_short <= 0.245, f"DALI internal supply short-circuit current {i_short * 1e3:.1f} mA outside 145..245 mA"

    # 3. DALI_SUPPLY_OFF = 3.3 V shuts off REC3 isolated supply via CTRL optocoupler
    deck_off = emit_system_netlist(
        sys_ext,
        jp1_closed=True,
        v_sup_off_gpio="DC 3.3",
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 24.0",
            ".op",
        ],
    )
    sim.run_deck(deck_off)
    v_bus_off = abs(sim.vec(f"v({n_da1})")[0] - sim.vec(f"v({n_da2})")[0])
    assert v_bus_off < 0.5, f"DALI_SUPPLY_OFF failed to disable REC3 output: {v_bus_off:.2f} V"

    # 4. External DALI bus DC sweep (0..22.5 V, JP1 open): quiescent sink <= 2 mA & RX thresholds (6.5 V / 9.5 V)
    deck_rx = emit_system_netlist(
        sys_ext,
        jp1_closed=False,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 24.0",
            f"V_ext_dali {n_da1} {n_da2} DC 16.0",
            f"R_da2_ref {n_da2} {n_gndd} 1Meg",
            ".dc V_ext_dali 0.0 22.5 0.5",
        ],
    )
    sim.run_deck(deck_rx)
    v_sweep = sim.vec("v-sweep")
    v_rx_out = sim.vec(f"v({n_dali_rx})")
    i_bus_q = [abs(i) for i in sim.vec("i(v_ext_dali)")]
    assert max(i_bus_q) <= 2.0e-3, f"quiescent DALI bus current {max(i_bus_q) * 1e3:.2f} mA > 2 mA IEC limit"
    rx_below_6v5 = [vr for vb, vr in zip(v_sweep, v_rx_out) if vb <= 6.5]
    rx_above_9v5 = [vr for vb, vr in zip(v_sweep, v_rx_out) if vb >= 9.5]
    assert min(rx_below_6v5) >= 3.0, f"DALI_RX not guaranteed HIGH below 6.5 V: {min(rx_below_6v5):.2f} V"
    assert max(rx_above_9v5) <= 0.35, f"DALI_RX not guaranteed LOW above 9.5 V: {max(rx_above_9v5):.2f} V"

    # 5. DALI TX 250 mA low-level voltage (< 4.5 V) + 1.3 ms collision-break bootstrap gate hold + 12 V gate zener clamp
    for bus_v in (9.5, 22.5):
        # External 250 mA current-limited DALI PSU modeled by 250 mA source clamped to bus_v
        deck_tx = emit_system_netlist(
            sys_ext,
            jp1_closed=False,
            v_dali_tx_gpio="PULSE(0 3.3 200u 2u 2u 1.3m 3.0m)",
            extra_lines=[
                f"V_knx {n_knx_in} 0 DC 24.0",
                f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 24.0",
                f"B_psu {n_da2} {n_da1} I = {{0.250 * 0.5 * (1.0 + stanh(({bus_v} - V({n_da1}, {n_da2})) / 0.15))}}",
                ".tran 10u 1.8m",
            ],
        )
        sim.run_deck(deck_tx)
        t_vec = sim.vec("time")
        v_da = [a - b for a, b in zip(sim.vec(f"v({n_da1})"), sim.vec(f"v({n_da2})"))]
        v_gs = [g - s for g, s in zip(sim.vec(f"v({n_dali_gate})"), sim.vec(f"v({n_gndd})"))]

        # Sample across the active window [0.4 ms .. 1.45 ms] (up to end of 1.3 ms collision break)
        active_da = [vd for t, vd in zip(t_vec, v_da) if 0.4e-3 <= t <= 1.45e-3]
        active_vgs = [vg for t, vg in zip(t_vec, v_gs) if 0.4e-3 <= t <= 1.45e-3]
        assert max(active_da) <= 4.5, f"TX low level {max(active_da):.2f} V > 4.5 V at bus_v={bus_v} V"
        assert min(active_vgs) >= 4.5, f"bootstrap drooped V_GS to {min(active_vgs):.2f} V < 4.5 V at bus_v={bus_v} V"
        assert max(v_gs) <= 13.2, f"12 V gate zener failed to clamp V_GS: {max(v_gs):.2f} V"

    # 6. TX hardware fault clamp: hard 16 V stiff supply across DA1-DA2 while TX active -> BC847B + 2R limits sink current
    deck_tx_fault = emit_system_netlist(
        sys_ext,
        jp1_closed=False,
        v_dali_tx_gpio="PULSE(0 3.3 50u 2u 2u 300u 1m)",
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 24.0",
            f"V_stiff {n_da1} da_stiff DC 16.0",
            f"R_stiff da_stiff {n_da2} 0.5",
            ".tran 5u 250u",
        ],
    )
    sim.run_deck(deck_tx_fault)
    t_flt = sim.vec("time")
    i_flt = [abs(i) for t, i in zip(t_flt, sim.vec("i(v_stiff)")) if 120e-6 <= t <= 240e-6]
    assert 0.260 <= max(i_flt) <= 0.420, f"TX fault clamp current {max(i_flt) * 1e3:.1f} mA outside 260..420 mA"


def test_ui_button_ladder_states_and_ws2812b_5v_level_shifter(sys_ext: StitchedSystem):
    """`.op` + `.tran` across mated main<->ui boards: verifies all 4 button ADC
    states (>= 280 mV separation) and 3.3 V -> 5.0 V WS2812B data level shifting."""
    sim = ngspice()
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_aux_in = sys_ext.global_pad_node[("main", "J2", "1")]
    n_btn = find_mpn_pad_node(sys_ext, "102010636", "3")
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
                ".op",
            ],
        )
        sim.run_deck(deck)
        levels[label] = sim.vec(f"v({n_btn})")[0]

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
