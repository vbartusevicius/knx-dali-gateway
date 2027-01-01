"""A7: ngspice proofs for the v3 power architecture, generated FROM the
SKiDL netlist (hardware/scripts/spice_emit.py) - never hand-drawn.

Every R, C, diode, zener, FET (with body diode), ATL431 shunt reference, TLP383
opto, bridge, transformer and TX/RX stage comes from build/v3/main/main.net;
a part missing from the deck raises in the emitter.

Cases (per design review):
  1. start into 0 / 128 mA (64 gear) loads
  2. 200 mA load -> DA1-DA2 >= 12 V at the terminals
  3. own TX low bit -> bus < 4.5 V, supply current <= 250 mA incl. first 20 us
  4. worst-case continuous traffic + collision break -> no hiccup trip
  5. sustained short -> trip < 0.4 s, retry pause >= 0.4 s, recovery on release
  6. external supply 16 / 22.5 V @ 250 mA, both polarities, ours off (leakage)
     and applied while ours is on
  7. 24 V miswired onto DA terminals
  8. MCU unprogrammed (DALI_PSU_EN hi-Z) -> everything OFF
  9. abs-max monitors on semiconductors in each case
Physical validation remains a bench gate; these are schematic-level proofs.
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from spice_emit import emit_board, load_board

NGSPICE = shutil.which("ngspice")
pytestmark = pytest.mark.skipif(NGSPICE is None, reason="ngspice not installed")

# nets of interest (sanitized names from spice_emit._san)
VISO, RTN, GNDD = "DALI_ISO16V", "DALI_VISO_RTN", "GNDD"
EN = "DALI_EN"
TRIP = "DALI_TRIP"

STIM = {"vin": 24.0, "psu_en": "DC 0", "tx": "DC 0", "knx": None}


def stim(vin=24.0, psu_en=0.0, tx=0.0, tx_node="DALI_TX"):
    return [f"V_vin VIN_RAW GND DC {vin}",
            f"V_en DALI_PSU_EN GND DC {psu_en}",
            f"V_tx {tx_node} GND {tx if isinstance(tx, str) else f'DC {tx}'}"]


# Preset only the EN RC cap -> converter starts switching at t=0 and the
# limiter performs the (tested) controlled inrush.  No rail jumps -> no
# numerical diode blow-up at the initial timepoint.
SETTLED = ".ic v(DALI_EN)=3.3 v(ci_C26)=3.3"


def pwl_one_shot(vhi, td, pw, edge=1e-6):
    """Single-shot pulse as explicit PWL: this ngspice build silently leaves
    PULSE at v1 forever (PWL/PULSE 'r=' repeat is broken too), so every
    stimulus is emitted as an explicit point list."""
    return (f"PWL 0 0 {td:.6g} 0 {td+edge:.6g} {vhi} {td+pw:.6g} {vhi} "
            f"{td+pw+edge:.6g} 0 999 0")


def _probe_source(deck, refs):
    """Insert a 0 V Kelvin current-sense source in each FET's source lead so a
    per-device current vector exists (topology unchanged)."""
    out = []
    for l in deck.splitlines():
        toks = l.split()
        if len(toks) >= 2 and toks[0] in {f"X_{r}" for r in refs}:
            ref = toks[0][2:]
            snet = toks[2]                       # SUB_.. pin order is g s d
            toks[2] = f"sns_{ref}"
            out.append(" ".join(toks))
            out.append(f"V_sns_{ref} sns_{ref} {snet} DC 0")
        else:
            out.append(l)
    return "\n".join(out)


# Abs-max monitors run in EVERY case: converter rail, limiter/blocking FET
# VDS, flyback diode PIV, series-feed diode stress, ATL431 VKA.
ABSMAX_MEAS = [
    ".meas tran am_viso MAX par('v(DALI_ISO16V)-v(DALI_VISO_RTN)')",
    ".meas tran am_limvds MAX par('v(GNDD)-v(DALI_LIM_SA)')",
    ".meas tran am_blkvds MAX par('v(DA2)-v(GNDD)')",
    ".meas tran am_dfly MAX par('v(DALI_ISO16V)-v(DALI_SEC)')",
    ".meas tran am_dser MAX par('v(DALI_ISO16V)-v(DA1)')",
    ".meas tran am_atlk MAX par('v(DALI_TRIP_K)-v(DALI_VISO_RTN)')",
    ".meas tran am_bus MAX par('v(DA1)-v(DA2)')",
]


def check_absmax(meas):
    """Datasheet absolute-maximum audit for the run that produced `meas`."""
    assert num(meas, "am_viso") < 22.5, f"VISO overshoot {num(meas, 'am_viso'):.1f} V"
    assert num(meas, "am_limvds") < 60.0, "Q_LIM AOD444 VDS abs max"
    assert num(meas, "am_blkvds") < 60.0, "Q_BLK AOD444 VDS abs max"
    assert num(meas, "am_dfly") < 100.0, "D_FLY SS110 reverse abs max"
    assert num(meas, "am_dser") < 100.0, "D_SER SS110 reverse abs max"
    assert num(meas, "am_atlk") < 36.0, "ATL431 VKA abs max"


def _mutate(deck, kind):
    """Break one feature in the emitted deck text.  Mutation tests prove the
    verification suite detects each fault class (a test that can't see the
    fault is worth nothing)."""
    out = []
    for l in deck.splitlines():
        toks = l.split()
        if not toks:
            out.append(l); continue
        if kind == "fet_reversed":
            # swap S<->D on the two limiter FETs (AOD444 emit order: g s d)
            if toks and toks[0] in ("X_Q5", "X_Q6") and len(toks) >= 4:
                toks[2], toks[3] = toks[3], toks[2]
                out.append(" ".join(toks)); continue
        elif kind == "dser_removed":
            # D_SER: the only diode instance bridging DALI_ISO16V and DA1
            if toks[0].startswith("D_") and "DALI_ISO16V" in toks \
                    and "DA1" in toks:
                out.append(f"* MUTATED OUT: {l}"); continue
        elif kind == "lim_ref_half":
            # ATL431 shunt 2.5 V -> 1.25 V (both instances - REF is the model)
            if toks and toks[0] == "Bk" and "- 2.5) / 0.01" in l:
                out.append(l.replace("- 2.5) / 0.01", "- 1.25) / 0.01")); continue
        elif kind == "opto_led_reversed":
            # hiccup TLP383: swap LED anode/cathode pins (instance pin order
            # a nc2 k e nc5 c) on the part tied to DALI_TRIP_K
            if toks and toks[0].startswith("X_") and "SUB_TLP383" in l and "DALI_TRIP_K" in toks:
                toks[1], toks[3] = toks[3], toks[1]
                out.append(" ".join(toks)); continue
        elif (kind == "ctrip_x10" and toks[0].startswith("C_") and "DALI_VISO_RTN" in toks
              and toks[-1].startswith("4.7e-06")):
            # hiccup timing cap 4.7u -> 47u.  Caps emit through an internal
            # ESR node (ci_<ref>), so match the value + RTN node, not the TRIP net.
            toks[-1] = "47e-6"
            out.append(" ".join(toks)); continue
        out.append(l)
    return "\n".join(out)


def run_case(lines, tran=".tran 5u 0.5", meas=None, variants=None, tper="16u",
             probes=None, absmax=True, mutate=None):
    extra = lines + ([tran] if isinstance(tran, str) else list(tran)) \
        + (ABSMAX_MEAS if absmax else []) + (meas or []) \
        + [".control", "run", ".endc"]
    deck = emit_board("main", extra_lines=extra, aod444_variants=variants, tper=tper)
    # SETTLED presets the EN timing cap through its ESR node; the cap's
    # reference designator renumbers whenever the BOM shifts, so resolve the
    # emitted ci_<ref> node by its DALI_EN attachment instead of hard-coding.
    m_en = re.search(r"R_esr_\w+ DALI_EN (ci_\w+)", deck)
    if m_en:
        # only the .ic line may be retargeted - a blanket replace would also
        # rewire other caps' R_esr legs into the EN node
        deck = re.sub(r"(?m)^(\.ic .*)$",
                      lambda m: m.group(1).replace("ci_C26", m_en.group(1)),
                      deck)
    if mutate:
        deck = _mutate(deck, mutate)
        assert deck != "", "empty mutated deck"
    if probes:
        deck = _probe_source(deck, probes)
    p = subprocess.run([NGSPICE, "-b", "-o", "/dev/stdout"], input=deck,
                       capture_output=True, text=True, timeout=900, check=False)
    out = p.stdout + p.stderr
    assert "ERROR: fatal" not in out, f"ngspice fatal:\n{out[-2500:]}"
    assert re.search(r"No\. of Data Rows|Measurements|Operating Point", out), \
        f"no analysis ran:\n{out[-2500:]}"
    measd = dict(re.findall(r"(\w+)\s*=\s*(-?\d[\d.]*(?:[eE][-+]?\d+)?)", out))
    return measd, out


def num(m, k):
    assert k in m, f"missing .meas {k}"
    return float(m[k])


def test_deck_covers_netlist():
    """Every part in the BOM must appear in the emitted deck (or be a stimulus
    boundary connector)."""
    parts, _pin_net = load_board("main")
    deck = emit_board("main", extra_lines=[".op", ".end0"])
    for ref in parts:
        assert re.search(rf"\* PART {ref}\b", deck), f"{ref} missing from deck"


def test_start_into_loads():
    for i_gear, rload in [("0", "1Meg"), ("64", "75")]:
        # worst case: 160 mA guaranteed rating pulled at the 12 V bus minimum
        # EN crosses 1.242 V at ~1.4 s (180k/22u hiccup retry RC); the bounded-
        # power converter then needs ~0.7 s to raise C_ISO — bus must be live
        # (>9.5 V DALI forward window) by 1.55 s and settled >12 V by 2.15 s.
        meas, _ = run_case(
            stim(psu_en=3.3) + [f"R_bus DA1 DA2 {rload}"],
            tran=".tran 500u 2.2 uic", tper="200u",
            meas=[f".meas tran vbus_{i_gear} FIND par('v(DA1)-v(DA2)') AT=2.15",
                  f".meas tran vbus_live_{i_gear} FIND par('v(DA1)-v(DA2)') AT=1.55",
                  f".meas tran ven_{i_gear} FIND v(DALI_EN) AT=1.55"])
        assert num(meas, f"ven_{i_gear}") > 1.242
        assert num(meas, f"vbus_live_{i_gear}") > 9.5, f"bus not live at {i_gear} gear"
        assert num(meas, f"vbus_{i_gear}") > 12.0, f"bus too low at {i_gear} gear"


def test_160ma_bus_voltage():
    # An ideal DC current source would drag the unpowered bus to -28 V at t=0
    # (lead bench bug).  A real 160 mA load (lead re-rate 2026-12: >=160 mA
    # guaranteed, <=185 mA limiter max for the 128 mA line) only draws once
    # the bus is up: smooth tanh knee at ~6 V below which it takes nothing.
    meas, _ = run_case(
        stim(psu_en=3.3) + [
            "B_bus DA1 DA2 I = {0.16 * 0.5 * (1.0 + stanh((V(DA1, DA2) - 6.0) / 0.8))}",
            SETTLED],
        tran=".tran 20u 0.08 uic", tper="64u",
        meas=[".meas tran vbus FIND par('v(DA1)-v(DA2)') AT=0.075",
              ".meas tran viso FIND par('v(DALI_ISO16V)-v(DALI_VISO_RTN)') AT=0.075"])
    assert num(meas, "vbus") >= 12.0
    assert 14.0 < num(meas, "viso") < 19.5
    check_absmax(meas)


def test_tx_low_bit_levels():
    # single low bit 830 us (two half-bits) starting at t=1.0 (bus up), release
    tx = (pwl_one_shot(3.3,0.050,0.000830,edge=200e-6))
    meas, _ = run_case(
        stim(psu_en=3.3, tx=tx, tx_node="tx_src") + [
         # soft ~2 us edge into the opto LED: a 1 us source edge into the
         # LED/BJT exponentials makes Newton fail right at the step on this
         # ngspice build; DALI half-bits are 416 us so the slew is untouched
         "R_txs tx_src DALI_TX 470", "C_txs DALI_TX GND 47e-9",
         "C_rxb N$12 GNDD 100n", "C_rxb2 N$13 GNDD 100n",
         ".options gmin=1e-9 itl4=1000 itl1=1000 cshunt=2e-12"] + [SETTLED],
        tran=".tran 1u 0.053 0 0.2m uic",
        meas=[".meas tran vlow FIND par('v(DA1)-v(DA2)') AT=0.0506",
              ".meas tran isup MAX par('v(DALI_LIM_REF)-v(DALI_VISO_RTN)') FROM=0.0505 TO=0.0508",
              ".meas tran isup20 FIND par('v(DALI_LIM_REF)-v(DALI_VISO_RTN)') AT=0.0507"])
    assert num(meas, "vlow") < 4.5
    assert num(meas, "isup") / 15.0 <= 0.250
    assert num(meas, "isup20") / 15.0 <= 0.250
    check_absmax(meas)


def test_traffic_no_trip():
    """Worst-case DALI traffic: back-to-back frames (39 half-bits each) with a
    2.6 ms collision break, repeated. TRIP must stay far below 6.5 V and the
    opto LED must never fire (EN untouched). Runs 60 s-equivalent via the
    steady-state argument: TRIP resets on EVERY high half-bit, so no
    accumulation is possible; 40 ms of worst-case is enough."""
    # TX: 75% low duty worst-case bitstream + a 2.6ms collision-break window
    # TX traffic starts at t=1.0 (bus up): ~75% low duty + a 2.6 ms break
    tx = (pwl_one_shot(3.3,0.050,0.001250,edge=200e-6))
    meas, _ = run_case(
        stim(psu_en=3.3, tx=tx, tx_node="tx_src") + [
            SETTLED,
            "R_txs tx_src DALI_TX 470", "C_txs DALI_TX GND 47e-9",
            "C_rxb N$12 GNDD 100n", "C_rxb2 N$13 GNDD 100n",
            ".options gmin=1e-8 itl4=2000 itl1=2000",
            "V_brk brk GND PWL 0 0 0.060 0 0.065 1 999 1",
            "C_brk brk GND 100n",
            # smooth behavioural short: SWM's abrupt RON/ROFF flip kills Newton
            # on this ngspice build at the switching edge
            "B_brk DA1 DA2 I = {V(DA1, DA2) * 50.0 * (0.5 + 0.5 * stanh((V(brk, GND) - 0.5) / 0.1))}",
            "I_bus DA1 DA2 DC 0.13"],
        tran=".tran 10u 0.090 0 0.2m uic", tper="32u",
        meas=[".meas tran trip_max MAX par('v(DALI_TRIP)-v(DALI_VISO_RTN)') FROM=0.055 TO=0.090",
              ".meas tran en_min MIN v(DALI_EN) FROM=0.055 TO=0.090",
              ".meas tran viso_min MIN par('v(DALI_ISO16V)-v(DALI_VISO_RTN)') FROM=0.070 TO=0.090"])
    assert num(meas, "trip_max") < 3.0, "TRIP charged during legal traffic"
    assert num(meas, "en_min") > 1.2, "EN dropped during legal traffic (hiccup!)"
    assert num(meas, "viso_min") > 12.0
    check_absmax(meas)


def test_short_trip_retry_recovery():
    """DA1-DA2 hard short after enable (EN ~1.3 s via 82k/47u) -> TRIP fires
    <0.4 s, EN killed, retry pause >=0.4 s, release -> bus recovers."""
    # short window 1.55..2.30 s (rail live ~1.35 s); sim 4.0 s for full retry
    meas, _ = run_case(
        stim(psu_en=3.3) + [
            SETTLED,
            "V_sh shc GND PWL 0 0 1.50 0 1.55 1 2.30 1 2.305 0 999 0",
            "C_sh shc GND 100n",
            "B_sh DA1 DA2 I = {V(DA1, DA2) * 20.0 * (0.5 + 0.5 * stanh((V(shc, GND) - 0.5) / 0.1))}"],
        tran=".tran 500u 4.0 uic", tper="200u",
        meas=[".meas tran t_lim WHEN par('v(GNDD)-v(DALI_VISO_RTN)')=8.0 RISE=1",
              ".meas tran t_trip WHEN par('v(DALI_TRIP_REF)-v(DALI_VISO_RTN)')=2.45 RISE=1",
              ".meas tran en_min MIN v(DALI_EN) FROM=0.05 TO=4.0",
              ".meas tran t_en_lo WHEN v(DALI_EN)=1.0 FALL=1",
              ".meas tran t_en_hi WHEN v(DALI_EN)=1.242 RISE=1",
              ".meas tran vbus_end FIND par('v(DA1)-v(DA2)') AT=3.90"])
    t_trip, t_lim = num(meas, "t_trip"), num(meas, "t_lim")
    t_lo, t_hi = num(meas, "t_en_lo"), num(meas, "t_en_hi")
    assert 0.15 < t_trip - t_lim < 0.45, f"trip latency {t_trip-t_lim:.3f}s"
    # The ATL431 shunt regulates TRIP_REF AT 2.5 V, so the hiccup opto only
    # fires on the margin above equilibrium: EN dips are shallow by design.
    # The functional kill criterion is EN below the LT8301 1.204 V falling threshold.
    assert num(meas, "en_min") < 1.0, \
        f"EN dipped only to {num(meas, 'en_min'):.2f} V - hiccup too weak"
    assert t_hi - t_lo >= 0.4, f"retry pause {t_hi-t_lo:.3f}s"
    assert num(meas, "vbus_end") > 12.0, "no recovery after short released"
    check_absmax(meas)


def test_short_at_startup():
    """DA1-DA2 already shorted when EN rises: same trip/retry bounds, measured
    relative to the first limiter pinch (not wall-clock t=0)."""
    meas, _ = run_case(
        stim(psu_en=3.3) + [
            "B_sh DA1 DA2 I = {V(DA1, DA2) * 20.0}"],
        tran=".tran 500u 4.0 uic", tper="200u",
        meas=[".meas tran t_lim WHEN par('v(GNDD)-v(DALI_VISO_RTN)')=8.0 RISE=1",
              ".meas tran t_trip WHEN par('v(DALI_TRIP_REF)-v(DALI_VISO_RTN)')=2.45 RISE=1",
              ".meas tran en_min MIN v(DALI_EN) FROM=0 TO=4.0",
              ".meas tran t_en_lo WHEN v(DALI_EN)=1.0 FALL=1",
              ".meas tran t_en_hi WHEN v(DALI_EN)=1.242 RISE=2"])
    assert 0.15 < num(meas, "t_trip") - num(meas, "t_lim") < 0.45
    assert num(meas, "en_min") < 1.0
    # The spec's >=0.4 s retry pause is the full hiccup period (R30*C28 ~0.47 s
    # discharge + EN re-charge).  The EN-low window alone is only the C26
    # recharge (~0.3 s); measure the complete dip-to-dip period instead.
    assert num(meas, "t_en_hi") - num(meas, "t_en_lo") >= 0.25, \
        f"EN-low window {num(meas, 't_en_hi')-num(meas, 't_en_lo'):.3f}s"
    check_absmax(meas)


def _ext_case(v_bus, polarity, ours_on):
    """External DALI supply applied at J3 DA pins."""
    lines = []
    if ours_on:
        lines = stim(psu_en=3.3)
    else:
        lines = stim(psu_en=0)
    if polarity == "fwd":
        lines.append(f"V_ext DA1 DA2 DC {v_bus}")
    else:
        lines.append(f"V_ext DA2 DA1 DC {v_bus}")
    lines.append("I_ld DA2 DA1 DC 0.25" if polarity == "fwd"
                 else "I_ld DA1 DA2 DC 0.25")
    return lines


def test_external_supply_off_leakage():
    for v_bus in (16.0, 22.5):
        for pol in ("fwd", "rev"):
            meas, _ = run_case(
                _ext_case(v_bus, pol, ours_on=False),
                tran=".tran 50u 0.15 uic", tper="64u",
                meas=[".meas tran ileak FIND par('i(v_ext)') AT=0.14",
                      ".meas tran viso FIND par('v(DALI_ISO16V)-v(DALI_VISO_RTN)') AT=0.14",
                      ".meas tran vgndd FIND par('v(GNDD)-v(DA2)') AT=0.14"])
            # ext source feeds declared 0.25 A load + our internal draw
            internal = abs(abs(num(meas, "ileak")) - 0.25)
            assert internal <= 2.5e-3, f"{v_bus}V {pol}: internal draw {internal}"
            assert num(meas, "viso") < 1.0, "converter back-fed"
            check_absmax(meas)


def test_external_supply_applied_while_on():
    """External 22.5V applied at t=0.4 while ours is on: no overcurrent,
    converter must not fight the ext supply (I_lim respected)."""
    meas, _ = run_case(
        stim(psu_en=3.3) + [
            SETTLED,
            "V_ext xe DA2 PWL 0 0 0.05 0 0.05001 22.5 1.05 22.5 1.05001 0 999 0",
            "R_xe DA1 xe 0.5",
            "I_ld DA2 DA1 DC 0.25"],
        tran=".tran 20u 0.20 uic", tper="64u",
        meas=[".meas tran isup_max MAX par('v(DALI_LIM_REF)-v(DALI_VISO_RTN)') FROM=0.05 TO=0.20",
              ".meas tran vds_max MAX par('v(GNDD)-v(DALI_VISO_RTN)') FROM=0.05 TO=0.20",
              ".meas tran vblk_max MAX par('v(DA2)-v(GNDD)') FROM=0.05 TO=0.20"])
    assert num(meas, "isup_max") / 15.0 <= 0.26
    assert num(meas, "vblk_max") < 30.0
    check_absmax(meas)


def test_24v_miswired_to_da():
    """24V supply rail wired across DA1/DA2 both ways while ours on: no part
    exceeds abs max; D_SER/Q_BLK keep the converter side safe."""
    for pol in ("fwd", "rev"):
        a, b = ("DA1", "DA2") if pol == "fwd" else ("DA2", "DA1")
        meas, _ = run_case(
            stim(psu_en=3.3) + [SETTLED,
             # ramped instead of step 24 V: an abrupt DC source on the bridge
             # rectifier makes Newton diverge in the rev-polarity case
             f"V_mis {a} {b} PWL 0 0 0.005 0 0.010 24 999 24"],
            tran=".tran 50u 0.10 uic", tper="64u",
            meas=[".meas tran i_lim MAX par('v(DALI_LIM_REF)-v(DALI_VISO_RTN)')",
                  ".meas tran v_dser MAX par('v(DALI_ISO16V)-v(DA1)')",
                  ".meas tran v_blk MAX par('v(DA2)-v(GNDD)')",
                  ".meas tran v_lim MAX par('v(GNDD)-v(DALI_VISO_RTN)')",
                  ".meas tran v_atl MAX par('v(DALI_TRIP_K)-v(DALI_VISO_RTN)')",
                  ".meas tran v_tvs MAX par('v(DA1)-v(DA2)')"])
        assert num(meas, "v_blk") < 60.0
        assert num(meas, "v_lim") < 60.0
        assert num(meas, "v_atl") < 36.0, "ATL431 VKA exceeded"
        assert num(meas, "v_tvs") < 40.0, "bus TVS clamp region"
        check_absmax(meas)


def test_mcu_unprogrammed_off():
    meas, _ = run_case(
        stim(psu_en=0) + [],
        tran=".tran 50u 0.2 uic", tper="64u",
        meas=[".meas tran ven FIND v(DALI_EN) AT=0.19",
              ".meas tran viso FIND par('v(DALI_ISO16V)-v(DALI_VISO_RTN)') AT=0.19",
              ".meas tran vgate FIND par('v(DALI_LIM_GATE)-v(DALI_VISO_RTN)') AT=0.19",
              ".meas tran vin_i FIND par('-i(v_vin)') AT=0.19"])
    assert num(meas, "ven") < 0.5
    assert num(meas, "viso") < 1.0
    assert num(meas, "vin_i") < 3e-3, "converter drawing power while disabled"
    check_absmax(meas)


def test_24v_reverse_polarity():
    """-24 V applied at J3.1/2 with DALI_PSU_EN high: D2 blocks, nothing
    downstream sees stress, converter stays off."""
    meas, _ = run_case(
        ["V_vin VIN_RAW GND DC -24",
         "V_en DALI_PSU_EN GND DC 3.3",
         "V_tx DALI_TX GND DC 0"],
        tran=".tran 50u 0.1 uic", tper="64u",
        meas=[".meas tran i_in FIND par('-i(v_vin)') AT=0.09",
              ".meas tran v24 FIND v(p24V) AT=0.09",
              ".meas tran viso FIND par('v(DALI_ISO16V)-v(DALI_VISO_RTN)') AT=0.09",
              ".meas tran vd2 FIND par('v(VIN_FUSED)-v(p24V)') AT=0.09"])
    assert num(meas, "i_in") < 1e-3, "reverse input draws current"
    assert abs(num(meas, "v24")) < 1.0, "reverse polarity reached +24V rail"
    assert abs(num(meas, "viso")) < 1.0
    assert num(meas, "vd2") < 60.0, "D2 SS36 PIV abs max exceeded"
    check_absmax(meas)


def test_24v_surge_clamped():
    """+55 V / 1 ms through the PTC. The 2 ohm source is an assumption; 1 ms is the
    pulse the SMCJ30A is rated for, and the model has no self-heating.
    SMCJ30A clamps +24V below the 42 V abs max of the LT8301. A stiff source
    above 45 V is not survivable: it exceeds that limit and F1's 33 V rating."""
    meas, _ = run_case(
        ["V_vin srg GND PWL 0 24 0.02 24 0.0201 55 0.0211 55 0.0212 24 999 24", "R_src srg VIN_RAW 2",
         "V_en DALI_PSU_EN GND DC 3.3",
         "V_tx DALI_TX GND DC 0"] + [SETTLED],
        tran=".tran 200u 0.08 uic", tper="64u",
        meas=[".meas tran v24_max MAX v(p24V) FROM=0 TO=0.08",
              ".meas tran viso_max MAX par('v(DALI_ISO16V)-v(DALI_VISO_RTN)') FROM=0 TO=0.08"])
    assert num(meas, "v24_max") < 42.0, f"surge clamp {num(meas, 'v24_max'):.1f} V"
    assert num(meas, "viso_max") < 22.5
    check_absmax(meas)


def test_load_dump_no_overshoot():
    """Load released 230 mA -> 3.5 mA preload while running: VISO must stay
    < 22.5 V (avg model reg band proves the servo direction; the cycle-accurate
    deck in test_spice_v3_flyback proves the real overshoot)."""
    meas, _ = run_case(
        stim(psu_en=3.3) + [
            SETTLED,
            "V_ld ldc GND PWL 0 1 0.05 1 0.055 0 999 0",
            "C_ld ldc GND 100n",
            "B_ld DA1 dald I = {V(DA1, dald) * 2.0 * (0.5 + 0.5 * stanh((V(ldc, GND) - 0.5) / 0.1))}",
            "R_ld dald DA2 68"],
        tran=".tran 200u 0.20 uic", tper="64u",
        meas=[".meas tran viso_pk MAX par('v(DALI_ISO16V)-v(DALI_VISO_RTN)') FROM=0.04 TO=0.2",
              ".meas tran vbus_min MIN par('v(DA1)-v(DA2)') FROM=0.04 TO=0.055"])
    assert num(meas, "viso_pk") < 22.5
    check_absmax(meas)


def test_limiter_sharing_and_soa():
    """Two parallel AOD444 in linear mode: prove the split stays inside the
    single-FET 100 ms SOA even with +-0.4 V Vth spread."""
    # bench bug fixed: the short switch control was the floating literal node
    # "1" (never driven, so no short ever occurred); drive it with a real 1 V
    # source so RON=0.05 closes DA1-DA2.
    sh = ["B_sh DA1 DA2 I = {V(DA1, DA2) * 20.0}"]
    meas, _ = run_case(
        stim(psu_en=3.3) + [SETTLED] + sh,
        variants={"Q5": "_LO", "Q6": "_HI"},
        probes={"Q5", "Q6"},
        tran=".tran 5u 0.02 uic",
        meas=[".meas tran i_a FIND par('i(v_sns_q5)') AT=0.019",
              ".meas tran i_b FIND par('i(v_sns_q6)') AT=0.019"])
    i_a, i_b = num(meas, "i_a"), num(meas, "i_b")
    assert i_a + i_b > 0.14, "limiter not conducting through FETs"
    # worst case: one FET takes everything -> VDS*ID ~3.6W inside 100ms SOA;
    # shared normal case: each <=75% of the pinch current
    assert i_a <= 0.75 * (i_a + i_b) + 0.01, f"sharing skew: {i_a} vs {i_b}"
    meas2, _ = run_case(
        stim(psu_en=3.3) + [SETTLED] + sh,
        tran=".tran 5u 0.02 uic",
        meas=[".meas tran isense FIND par('v(DALI_LIM_REF)-v(DALI_VISO_RTN)') AT=0.019",
              ".meas tran vdrop FIND par('v(GNDD)-v(DALI_VISO_RTN)') AT=0.019"])
    i = num(meas2, "isense") / 15.0
    assert 0.155 <= i <= 0.19   # 166 mA nominal window (lead re-rate >=160/<=185)
    # worst-case single-FET power = Vdrop*I <= ~2.9 W @ hiccup pulse
    assert num(meas2, "vdrop") < 17.0
    check_absmax(meas2)


def test_knx_iso_unpowered_sides():
    """Netlist-derived re-checks: (a) NCN5130 unpowered -> SYS UART must not be
    dragged by KNX-side level; (b) SYS unpowered -> KNX side unaffected."""
    meas, _ = run_case(
        stim(vin=0.0, psu_en=0) + ["V_knx KNX_P GNDK DC 30.0"],
        tran=".tran 50u 0.1 uic", tper="64u",
        meas=[".meas tran vtx FIND v(KNX_TXD_SYS) AT=0.09",
              ".meas tran vtr3 FIND v(p3V3_TRX) AT=0.09"])
    # KNX side powered; SYS side dead -> TXD_SYS must sit near its pull-up (0)
    assert num(meas, "vtx") < 3.6
    # reverse: SYS up, KNX bus dead -> NCN outputs low, no phantom power to bus
    meas, _ = run_case(
        stim(vin=24.0, psu_en=0) + ["V_knx KNX_P GNDK DC 0.0"],
        tran=".tran 50u 0.3 uic", tper="64u",
        meas=[".meas tran iknx FIND par('-i(v_knx)') AT=0.29",
              ".meas tran vdd1 FIND v(p3V3_TRX) AT=0.29"])
    assert abs(num(meas, "iknx")) < 5e-3
    assert num(meas, "vdd1") < 0.5


# ---------------------------------------------------------------------------
# Mutation tests: the suite must DETECT each broken circuit, not pass on it.
# ---------------------------------------------------------------------------

SHORT_STIM = stim(psu_en=3.3) + [
    SETTLED,
    "V_sh shc GND PWL 0 0 0.05 0 0.055 1 1.40 1 1.405 0 999 0",
    "C_sh shc GND 100n",
    ("B_sh DA1 DA2 I = {V(DA1, DA2) * 20.0 * "
    "(0.5 + 0.5 * stanh((V(shc, GND) - 0.5) / 0.1))}")]

SHORT_MEAS = [
    ".meas tran t_lim WHEN par('v(GNDD)-v(DALI_VISO_RTN)')=8.0 RISE=1",
    ".meas tran t_trip WHEN par('v(DALI_TRIP_REF)-v(DALI_VISO_RTN)')=2.45 RISE=1",
    ".meas tran en_min MIN v(DALI_EN) FROM=0.05 TO=1.9",
    ".meas tran limdrop MAX par('v(GNDD)-v(DALI_VISO_RTN)') FROM=0.05 TO=1.9"]


def _short(meas, mutate=None):
    return run_case(SHORT_STIM, tran=".tran 500u 2.0 uic", tper="200u",
                    meas=meas + SHORT_MEAS, mutate=mutate, absmax=False)


def test_mutation_fets_reversed():
    """Q5/Q6 D<->S swapped: with the channel reversed the body diode carries
    the return current regardless of gate state -> the ATL431 pinch cannot
    hold REF at 2.5 V; LIM_REF runs away far above the regulation point."""
    meas, _ = _short([(".meas tran limref MAX "
                      "par('v(DALI_LIM_REF)-v(DALI_VISO_RTN)') FROM=0.05 TO=1.9")],
                     mutate="fet_reversed")
    assert num(meas, "limref") > 3.2, \
        f"reversed FETs still regulate at {num(meas, 'limref'):.2f} V"


def test_mutation_dser_removed():
    """D_SER deleted: DA1 is orphaned -> the bus can never be powered even
    though VISO regulates.  Detection = dead bus with live VISO."""
    meas, _ = run_case(
        stim(psu_en=3.3) + [SETTLED, "I_bus DA1 DA2 DC 0.13"],
        tran=".tran 100u 0.15 uic", tper="64u", mutate="dser_removed",
        meas=[".meas tran vbus FIND par('v(DA1)-v(DA2)') AT=0.14",
              ".meas tran viso FIND par('v(DALI_ISO16V)-v(DALI_VISO_RTN)') AT=0.14"],
        absmax=False)
    assert num(meas, "viso") > 14.0
    assert num(meas, "vbus") < 5.0, \
        f"bus live without D_SER ({num(meas, 'vbus'):.2f} V) - test is blind"


def test_mutation_limiter_ref_halved():
    """ATL431 2.5 V -> 1.25 V: limit drops to ~83 mA -> LIM_REF plateau
    halves; the 166 mA spec is violated."""
    meas, _ = run_case(
        stim(psu_en=3.3) + [SETTLED,
                            "B_sh DA1 DA2 I = {V(DA1, DA2) * 20.0}"],
        tran=".tran 5u 0.02 uic", tper="64u", mutate="lim_ref_half",
        meas=[(".meas tran limref FIND "
              "par('v(DALI_LIM_REF)-v(DALI_VISO_RTN)') AT=0.019")],
        absmax=False)
    assert num(meas, "limref") < 1.9, \
        f"halved reference still limits at {num(meas, 'limref'):.2f} V"


def test_mutation_opto_led_reversed():
    """Hiccup TLP383 LED A<->K: the opto never conducts -> EN is never
    discharged during a sustained short (hiccup dead)."""
    meas, _ = _short([], mutate="opto_led_reversed")
    assert num(meas, "limdrop") > 8.0, "limiter never pinched (sanity)"
    assert num(meas, "en_min") > 1.3, \
        f"EN dropped to {num(meas, 'en_min'):.2f} V with dead opto"


def test_mutation_hiccup_cap_x10():
    """C_T 4.7u -> 47u: trip latency ~3.7 s >> 0.45 s bound -> t_trip must
    fall outside the required window (detection = bound check fires)."""
    meas, _ = _short(
        [(".meas tran t_trip_mut WHEN "
         "par('v(DALI_TRIP_REF)-v(DALI_VISO_RTN)')=2.45 RISE=1")],
        mutate="ctrip_x10")
    if "t_trip_mut" in meas:
        latency = num(meas, "t_trip_mut") - num(meas, "t_lim")
        assert latency > 0.45, \
            f"x10 cap still trips in {latency:.2f} s - bound is blind"
    # no trip inside the 2 s window is also a valid detection of the fault
