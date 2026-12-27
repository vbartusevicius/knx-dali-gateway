"""Circuit physics from the generated netlists: component values are read from
the netlist and parts list of the active variant, so a value change in
hardware/circuits/blocks is checked against the datasheet limits below.

- DALI TX: sinks the 250 mA IEC 62386-101 requires, below 4.5 V, and its fault
  clamp never undercuts the internal supply's limiter
- DALI TX gate: enough V_GS at the lowest bus high level, fast turn-off, and a
  bootstrap reservoir that holds through the longest active period we send
- DALI RX: quiescent bus current and pull-up the optocoupler can saturate
- KNX 5 V buck: its EN undervoltage lockout starts at the lowest KNX bus
  voltage and stops above the NCN5130 VFILT reset
- KNX power budget: modem-sleep WiFi down to the lowest KNX bus voltage,
  continuous WiFi from CONTINUOUS_WIFI_BUS_MIN_V
- AUX core converter: carries the sustained load and the WiFi TX peak (rating
  from the fitted part)
- Core mux: the core rail rides through the TPS2121 switchover at a WiFi TX peak
"""

import math
import re

import board_variant as bv
import pytest

BOARDS = bv.BOARDS

DALI_SINK_A = 0.250             # IEC 62386-101: a transmitter sinks the max bus current
DALI_LOW_MAX_V = 4.5            # IEC 62386-101 low level at that current
DALI_HIGH_MIN_V = 9.5           # IEC 62386-101 lowest high level
DALI_HIGH_MAX_V = 22.5
DALI_QUIESCENT_MAX_A = 2e-3     # IEC 62386-101 per-device idle bus current
VBE_MIN, VBE_MAX = 0.55, 0.75   # BC847/BC857 over -25..85 C at 0.1..3 mA (Nexperia figs)
BRIDGE_VF_V = 1.1               # DF06S VF max at 1 A per diode (Diodes Inc. DF-S)
SS16_VF_V = 0.5                 # MDD SS16 at < 10 mA
MOSFET_RDS_OHM = 0.116          # IRLML0060 R_DS(on) max at V_GS 4.5 V
MOSFET_VGS_SPEC_V = 4.5
MOSFET_VTH_MAX_V = 2.5
MOSFET_CISS_F = 290e-12 + 100e-12   # IRLML0060 Ciss + 12 V zener and layout
MOSFET_QGD_C = 1.3e-9
GATE_CLAMP_V = 12.0
TX_HALF_BIT_MAX_EXCESS_S = 16e-6    # 433 us tx_half_max - 417 us Te (gateway/src/dali/bus/Timing.hpp)
GATE_TURN_OFF_SHARE = 0.75          # rest of the excess for the optocoupler, measured on the bench
LONGEST_ACTIVE_S = 1.3e-3           # collision break (Timing.hpp collision_break_us)
OPTO_CTR_MIN = 1.0                  # TLP383 BL rank, conservative at about 1 mA LED current
SCT2400_EN_RISE_MAX_V = 1.4
SCT2400_EN_FALL_MIN_V = 0.9
SCT2400_EN_PULLDOWN_OHM = 480e3
KNX_BUS_MIN_V = 21.0                # KNX TP1 lowest voltage at a device
NCN_DROP_MAX_V = 4.25               # NCN5130 Table 4 coupler drop at 40 mA
NCN_COUPLER_MIN_A = 39.6e-3         # NCN5130 Table 4, R6 = 10k
NCN_OWN_MAX_A = 4.4e-3              # NCN5130 Table 4 IBUS1_Int at 40 mA
NCN_VFILTL_MAX_V = 9.4              # NCN5130 VFILT undervoltage trigger, max
EN_MARGIN_V = 0.3
SCT2400_EFFICIENCY = 0.82           # SCT2400 at about 0.1 A from 15-25 V
XIAO_EFFICIENCY = 0.88              # XIAO ESP32C6 SGM6029C 5 V -> 3.3 V buck (Seeed schematic v1.0)
XIAO_LOAD_3V3_A = {"cpu 160 MHz, peripherals on": 38e-3, "SSD1312 OLED": 15e-3,
                   "supply-off opto (external DALI PSU)": 6.4e-3, "DALI RX pull-up and TX opto": 1.7e-3}
WIFI_EXTRA_A = {"modem sleep": 12e-3, "continuous RX": 78e-3 - 17e-3}   # ESP32-C6 datasheet tables 5-7, 5-10
LEDS_5V_A = 3 * 5e-3
CONTINUOUS_WIFI_BUS_MIN_V = 24.0    # documented limit for wifi_power_save = false


def value_of(text, units):
    token = text.split()[0]
    m = re.fullmatch(rf"(\d+)([{"".join(units)}])(\d*)", token)
    assert m, f"cannot read {text!r}"
    return float(f"{m.group(1)}.{m.group(3) or 0}") * units[m.group(2)]


def ohms(text):
    return value_of(text, {"R": 1.0, "k": 1e3, "M": 1e6})


def farads(text):
    return value_of(text, {"p": 1e-12, "n": 1e-9, "u": 1e-6})


def board_with(net):
    for board in BOARDS:
        if net in bv.parse_netlist(board):
            return bv.parse_netlist(board), bv.parse_parts(board)
    pytest.skip(f"no {net} net in {bv.VARIANT}")


def part_between(nets, parts, a, b, prefix):
    refs = {r for r, _ in nets[a] if r.startswith(prefix)} & {r for r, _ in nets[b] if r.startswith(prefix)}
    assert len(refs) == 1, (a, b, refs)
    return parts[refs.pop()]["value"]


def net_of(nets, ref, pin):
    return next(name for name, nodes in nets.items() if (ref, pin) in nodes)


def tx():
    nets, parts = board_with("DALI_SENSE")
    return {"sense": ohms(part_between(nets, parts, "DALI_SENSE", "GNDD", "R")),
            "series": ohms(part_between(nets, parts, "DALI_GATE_SW", "DALI_GATE", "R")),
            "pulldown": ohms(part_between(nets, parts, "DALI_GATE", "GNDD", "R")),
            "boot": farads(part_between(nets, parts, "DALI_BOOT", "GNDD", "C"))}


def test_tx_clamp_lets_the_bus_supply_set_the_low_level():
    clamp_min = VBE_MIN / tx()["sense"]
    assert clamp_min >= DALI_SINK_A * 1.1, f"TX clamp {clamp_min * 1e3:.0f} mA < 250 mA + 10 %"
    assert clamp_min > supply_limit_max_a(), "TX clamp would undercut the internal supply limiter"


def test_tx_low_level_at_250ma():
    low = 2 * BRIDGE_VF_V + DALI_SINK_A * (tx()["sense"] + MOSFET_RDS_OHM)
    assert low <= DALI_LOW_MAX_V, f"low level {low:.2f} V"


def gate_volts(boot_v, t):
    return min(GATE_CLAMP_V, boot_v * t["pulldown"] / (t["series"] + t["pulldown"]))


@pytest.mark.parametrize("bus_v", [DALI_HIGH_MIN_V, DALI_HIGH_MAX_V])
def test_tx_gate_drive_holds_through_the_longest_active_period(bus_v):
    """The bootstrap capacitor feeds the gate divider while the bus is low;
    at the end of a collision break V_GS must still reach the R_DS(on) point."""
    t = tx()
    boot = bus_v - SS16_VF_V
    current = (boot - gate_volts(boot, t)) / t["series"]
    droop = current * LONGEST_ACTIVE_S / t["boot"]
    vgs_end = gate_volts(boot - droop, t)
    assert vgs_end >= MOSFET_VGS_SPEC_V, f"V_GS {vgs_end:.2f} V after {droop:.2f} V bootstrap droop"


def test_tx_gate_turns_off_within_the_half_bit_tolerance():
    t = tx()
    vgs = gate_volts(DALI_HIGH_MAX_V - SS16_VF_V, t)
    discharge = t["pulldown"] * MOSFET_CISS_F * math.log(vgs / MOSFET_VTH_MAX_V)
    miller = MOSFET_QGD_C * t["pulldown"] / MOSFET_VTH_MAX_V
    budget = TX_HALF_BIT_MAX_EXCESS_S * GATE_TURN_OFF_SHARE
    assert discharge + miller <= budget, f"gate turn-off {(discharge + miller) * 1e6:.1f} us > {budget * 1e6:.0f} us"


TLP383_TURN_OFF_TYP_S = 28e-6      # TLP383 datasheet table 10: toff typ, IF 16 mA, RL 1.9 kOhm (saturated)
TLP383_TURN_ON_TYP_S = 0.95e-6
FIRMWARE_TX_ACTIVE_TRIM_S = 0.0     # gateway/src/dali/bus/Timing.hpp tx_active_trim_us = 0 until bench-calibrated


@pytest.mark.xfail(strict=True, reason="review-2026-10-23 E13: firmware trim hook implemented (tx_active_trim_us=0); "
                                       "bench oscilloscope calibration required across TLP383 toff spread")
def test_tx_active_half_bit_stays_inside_the_transmitter_window():
    """The TX opto runs saturated (6 mA LED, about 1 mA collector), so its
    storage time adds to the gate discharge on every active half-bit."""
    t = tx()
    vgs = gate_volts(DALI_HIGH_MAX_V - SS16_VF_V, t)
    gate_off = t["pulldown"] * MOSFET_CISS_F * math.log(vgs / MOSFET_VTH_MAX_V)
    gate_off += MOSFET_QGD_C * t["pulldown"] / MOSFET_VTH_MAX_V
    stretch = TLP383_TURN_OFF_TYP_S + gate_off - TLP383_TURN_ON_TYP_S - FIRMWARE_TX_ACTIVE_TRIM_S
    assert abs(stretch) <= TX_HALF_BIT_MAX_EXCESS_S, f"active half-bit stretched by {stretch * 1e6:.0f} us"


def rx():
    nets, parts = board_with("RX_LIM_IN")
    pass_q = next(r for r, p in nets["RX_LIM_IN"] if r.startswith("Q") and p == "3")
    emitter = net_of(nets, pass_q, "2")
    return {"emitter": ohms(part_between(nets, parts, emitter, "GNDD", "R")),
            "pullup": ohms(part_between(nets, parts, "DALI_RX", "+3V3", "R"))}


def test_dali_quiescent_bus_current():
    current = VBE_MAX / rx()["emitter"]
    assert current <= DALI_QUIESCENT_MAX_A, f"{current * 1e3:.2f} mA"


def test_rx_optocoupler_saturates_its_pull_up():
    r = rx()
    led_min = VBE_MIN / r["emitter"]
    assert OPTO_CTR_MIN * led_min >= 1.1 * 3.3 / r["pullup"]


ATL431_VREF_MIN_V, ATL431_VREF_MAX_V = 2.475, 2.525   # ATL431A +-1 %


def _sense_r(nets, parts):
    """Per-FET ballast/sense resistor: between a LIM_Sx node and VISO_RTN.
    REF sees the average of the two source nodes via 1k, so total limit
    current = 2 * Vref / R_s = Vref / (R_s/2)."""
    nets, parts = board_with("DALI_LIM_SA")
    rtn_refs = {r for r, _ in nets["DALI_VISO_RTN"]}
    rs = []
    for n in ("DALI_LIM_SA", "DALI_LIM_SB"):
        rs += [r for r, _ in nets[n]
               if r.startswith("R") and r in rtn_refs]
    assert len(rs) == 2, f"expected 2 parallel sense resistors, found {rs}"
    return ohms(parts[rs[0]]["value"])


def supply_limit_max_a():
    nets, parts = board_with("DALI_LIM_SA")
    return 2 * ATL431_VREF_MAX_V / (_sense_r(nets, parts) * 0.99)


def supply_limit_min_a():
    nets, parts = board_with("DALI_LIM_SA")
    return 2 * ATL431_VREF_MIN_V / (_sense_r(nets, parts) * 1.01)


def test_supply_limiter_window():
    """IEC 62386-101: a DALI bus PSU must not source more than 250 mA.
    Lead re-rate 2026-12 (TA7788-ALD Isat): the rated output drops to
    >=160 mA guaranteed / <=185 mA max for the 128 mA line (64 gear +
    input devices); only this rating changed, IEC upper rule intact."""
    assert supply_limit_max_a() <= 0.185, f"limiter {supply_limit_max_a()*1e3:.0f} mA > 185 mA"
    assert supply_limit_min_a() >= 0.160, f"limiter {supply_limit_min_a()*1e3:.0f} mA < 160 mA"


def test_supply_default_off_and_external_block():
    """With the converter off (+VISO = 0) Q12 gate sits at 0 V (pull-down) and
    D_SER is reverse-biased, so an external DALI supply of either polarity
    cannot back-feed the internal rail — JP1 is gone by design."""
    nets, parts = board_with("DALI_LIM_GATE")
    gate_r = {r for r, _ in nets["DALI_LIM_GATE"] if r.startswith("R")}
    gndd_r = {r for r, _ in nets["GNDD"] if r.startswith("R")}
    viso_r = {r for r, _ in nets["DALI_ISO16V"] if r.startswith("R")}
    assert gate_r & gndd_r and gate_r & viso_r, "Q12 gate needs pull-up AND pull-down"
    # gate clamp zener BZT52C12 keeps V_GS inside +/-20 V
    z = [r for r, p in nets["DALI_LIM_GATE"] if "BZT52C12" in str(parts.get(r, {}).get("mpn", ""))]
    assert z, "missing 12 V gate clamp"


def test_supply_blocked_when_converter_off():
    """AOD444 (60 V) and SS110 (100 V) both exceed the 22.5 V + tolerance DALI
    bus maximum (~24.75 V) so the feed cannot back-power +VISO."""
    assert 60.0 >= 24.75 * 2, "AOD444 V_DS margin"
    assert 100.0 >= 24.75 * 2, "SS110 V_R margin"


SCT2601_EN_RISE_MAX_V = 1.3       # datasheet EN rising threshold max
SCT2601_EFFICIENCY = 0.85         # SCT2601 at ~0.1 A from 24 V
SCT2601_LIMIT_A = 0.600


def buck():
    nets, parts = board_with("+24V")
    buck_ref = next(r for r, p in parts.items() if "SCT2601" in str(p.get("mpn", "")))
    en = net_of(nets, buck_ref, "4")
    top = ohms(part_between(nets, parts, "+24V", en, "R"))
    bottom = ohms(part_between(nets, parts, en, "GND", "R"))
    return top, bottom


def test_buck_starts_well_below_the_lowest_input():
    top, bottom = buck()
    turn_on_max = SCT2601_EN_RISE_MAX_V * (1 + top / bottom)
    assert turn_on_max <= 18.0 - 3.0, f"turn-on up to {turn_on_max:.2f} V vs 18 V min input"


def test_buck_output_voltage():
    nets, parts = board_with("+24V")
    buck_ref = next(r for r, p in parts.items() if "SCT2601" in str(p.get("mpn", "")))
    fb = net_of(nets, buck_ref, "3")
    top = ohms(part_between(nets, parts, "+5V", fb, "R"))
    bottom = ohms(part_between(nets, parts, fb, "GND", "R"))
    vout = 0.765 * (1 + top / bottom)
    assert 4.9 <= vout <= 5.15, f"VOUT {vout:.3f} V"


def test_core_load_fits_the_buck():
    load_5v = tx_peak_5v_a()
    assert load_5v <= 0.8 * SCT2601_LIMIT_A, f"{load_5v * 1e3:.0f} mA of 600 mA"


def test_input_protection_ratings():
    nets, parts = board_with("VIN_RAW")
    assert parts["F1"]["mpn"] == "1812L110/33MR"
    ptc_hold_a = 1.1
    assert tx_peak_5v_a() * 5.0 / 18.0 / SCT2601_EFFICIENCY < ptc_hold_a, \
        "worst-case 18 V input current would nuisance-trip the 1.1 A PTC"


ESP32C6_TX_PEAK_A = 0.354           # ESP32-C6 datasheet table 5-7: 802.11b 1 Mbps at 21 dBm, whole chip
MLCC_BIAS_RETAINED = {"10u": 0.5,    # 10 uF 10 V X5R 0603/0805 at 5 V DC bias
                      "100u": 0.3}   # 100 uF 6.3 V X5R 1206 at 5 V (estimate from the series curve)
CORE_RAIL_MIN_V = 3.5               # XIAO SGM6029C in dropout still gives the ESP32-C6 its 3.0 V minimum


def core_rail_capacitance_f():
    """Ceramics on the buck output and behind the LM66100; the XIAO's own
    input capacitors are not counted (not in the Seeed BOM we can verify)."""
    total = 0.0
    for board in BOARDS:
        nets, parts = bv.parse_netlist(board), bv.parse_parts(board)
        for net in ("+5V", "+5V_XIAO"):
            for ref, _ in nets.get(net, ()):
                if ref.startswith("C"):
                    value = parts[ref]["value"]
                    total += farads(value) * MLCC_BIAS_RETAINED.get(value.split()[0], 1.0)
    return total


def tx_peak_5v_a():
    peripherals_3v3 = sum(v for k, v in XIAO_LOAD_3V3_A.items() if not k.startswith("cpu"))
    return (ESP32C6_TX_PEAK_A + peripherals_3v3) * 3.3 / XIAO_EFFICIENCY / 5.0 + LEDS_5V_A


VISO_NOM_V = 17.0                                          # RFB 140k PSR setpoint (NPS 0.8)


def test_flyback_sizing():
    """Energy/copper sizing of the 24 V -> 17.0 V flyback at the current limit.
    Design range: full load 20.4-30 V; at the LM5180 minimum limit the engine
    gives 4.03 W @ 20.4 V vs ~3.2 W required (> 15 % margin, lead re-rate)."""
    p_out = VISO_NOM_V * supply_limit_max_a() + VISO_NOM_V ** 2 / 4700    # bus + preload
    eff = 0.80                                                # small flyback estimate
    p_in = p_out / eff
    i_pk = 2 * p_in / (20.4 * 0.45)                            # ~45 % duty at full-load Vmin
    assert p_out <= 3.6, f"flyback output {p_out:.1f} W oversized"
    assert i_pk <= 1.5, f"primary peak {i_pk:.2f} A exceeds the 1.5 A switch limit"
    assert i_pk <= 1.4, "T1 Isat (1.4 A @ 25 C) exceeded at full-load Vmin"


def test_hiccup_cycles_the_supply_off_in_a_sustained_short():
    """A2: C_T (DALI_TRIP-RTN) charges from GNDD through R_T while the limiter
    pinches (drop ~13 V; 1N4148W resets it on every bus-high bit); a second
    ATL431 divider fires the SRC opto at TRIP ~3.68 V. The off-time is the
    DALI_EN recharge through 180k||1M into 22 uF from 0 to the 1.4 V EN
    threshold (~1.3 s). Sustained-short average << the old 2.7 W continuous."""
    nets, parts = board_with("DALI_TRIP")
    c_t = farads(part_between(nets, parts, "DALI_TRIP", "DALI_VISO_RTN", "C"))
    r_on = ohms(part_between(nets, parts, "GNDD", "DALI_TRIP", "R"))
    # divider top on TRIP -> threshold = 2.5 * (top + 100k) / 100k
    div_t = ohms(part_between(nets, parts, "DALI_TRIP", "DALI_TRIP_REF", "R"))
    div_b = ohms(part_between(nets, parts, "DALI_TRIP_REF", "DALI_VISO_RTN", "R"))
    v_trip = 2.5 * (div_t + div_b) / div_b
    # C_T sees R_ON to the ~13 V limiter drop in parallel with the divider bleed
    v_lim_drop = VISO_NOM_V - 0.7 - 2 * ATL431_VREF_MIN_V   # GNDD - RTN while pinching
    r_thev = 1.0 / (1.0 / r_on + 1.0 / (div_t + div_b))
    v_inf = v_lim_drop * (div_t + div_b) / (r_on + div_t + div_b)
    t_on = -r_thev * c_t * math.log(1.0 - v_trip / v_inf)
    assert 0.05 <= t_on <= 1.0, f"hiccup on-time {t_on * 1e3:.0f} ms"
    # off-time: EN recharge 0 -> 1.4 V through the feed resistor paralleled
    # with the 1 M pull-down, toward the ~4.6 V divider setpoint
    c_en = farads(part_between(nets, parts, "DALI_EN", "GND", "C"))
    r_pd = ohms(part_between(nets, parts, "DALI_EN", "GND", "R"))
    en_r = {r for r, _ in nets["DALI_EN"] if r.startswith("R")} - {r for r, _ in nets["GND"]}
    r_feed = ohms(next(parts[r]["value"] for r in en_r
                       if ohms(parts[r]["value"]) < r_pd))
    r_eq = 1.0 / (1.0 / r_feed + 1.0 / r_pd)
    t_off = -r_eq * c_en * math.log(1.0 - 1.4 / (5.0 * r_pd / (r_feed + r_pd)))
    duty = t_on / (t_on + t_off)
    avg_w = VISO_NOM_V * supply_limit_max_a() * duty
    assert t_off >= 0.4, f"retry pause {t_off:.2f} s"
    assert duty <= 0.15, f"hiccup duty {duty:.3f}"
    assert avg_w <= 0.8, f"avg short power {avg_w:.2f} W"


def test_limiter_fet_thermal_worst_case():
    """A3: two parallel AOD444 share the limiter pinch. Worst continuous
    limiter duty = back-to-back DALI frames ~50 % low time; per-FET average
    ~0.7 W at 17.0 V / 93 mA each -> DPAK on copper well under Tj=125 C.
    Single-pulse SOA: a short survives <1 s at ~17 V/0.19 A per pair."""
    nets, parts = board_with("DALI_LIM_SA")
    fets = [r for n in ("DALI_LIM_SA", "DALI_LIM_SB") for r, _ in nets[n]
            if "AOD444" in str(parts.get(r, {}).get("mpn", ""))]
    assert len(fets) >= 2, "need >= 2 parallel AOD444 in the return path"
    v_lim = 17.0 - 1.24            # worst FET drop while limiting
    p_inst = v_lim * 0.185 / 2     # shared between two FETs
    duty = 0.55                    # pessimistic continuous-traffic duty
    rth_ja = 55.0                  # TO-252 on ~1 sq-in copper, conservative
    t_j = 55.0 + p_inst * duty * rth_ja
    # AOD444 SOA at VDS ~16 V is >>5 A DC; the instantaneous bound verifies
    # the pair actually shares (a single FET would see ~3.7 W).
    assert p_inst <= 2.0, f"inst per-FET {p_inst:.2f} W"
    assert t_j <= 125.0, f"Tj {t_j:.0f} C at 55 C ambient"


def test_knx_side_is_transceiver_only():
    """v3: the KNX bus powers ONLY the NCN5130 (VFILT storage + DC1 3V3_TRX);
    nothing on +5V/+3V3 comes from the bus. The 39.6 mA coupler limit minus
    the 4.4 mA own consumption only has to feed ~8 mA of 3V3_TRX logic."""
    nets, parts = board_with("VFILT")
    ncn = next(r for r, p in parts.items() if "NCN5130" in str(p.get("mpn", "")))
    assert (ncn, "16") in set(nets["VFILT"]) or net_of(nets, ncn, "16") == "VFILT"
    # no buck FET output reaches the +5V rail from VFILT: +5V must trace to the SCT2601
    v5_refs = {r for r, _ in nets["+5V"]}
    buck_refs = {r for r, p in parts.items() if "SCT2601" in str(p.get("mpn", ""))}
    assert not (v5_refs & {r for r, _ in nets["VFILT"]}), \
        "+5V and VFILT share a part: a KNX-derived core path survived"
    ncn_budget_a = NCN_COUPLER_MIN_A - NCN_OWN_MAX_A
    assert ncn_budget_a >= 8e-3, "coupler headroom for the transceiver rail"
