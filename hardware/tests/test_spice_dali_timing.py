"""DALI half-bit timing through the TLP383 optocouplers, simulated in ngspice.

The optocoupler model is a phototransistor (Gummel-Poon) fitted to the
switching curves of the TLP383 datasheet. Toshiba states no switching minimum
or maximum, so the sweep covers more than the datasheet shows: current gain
120..400 % (rank BLL: 200..400 %) and stored charge 0.7..1.43 times typical
(turn-off rises from 28 to 40 us between 25 and 125 C). The scope check in
bench/bringup-v3.md Stage 2 stays required.
"""

import itertools
import math
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

import pytest
from board_variant import REPO
from test_circuit_physics import rx, tx
from test_spice_v3 import SETTLED, num, run_case, stim

NGSPICE = shutil.which("ngspice")
pytestmark = pytest.mark.skipif(NGSPICE is None, reason="ngspice not installed")

TIMING_HPP = (REPO / "gateway/src/dali/bus/Timing.hpp").read_text()


def firmware_us(name):
    return float(re.search(rf"std::uint32_t {name} = (\d+);", TIMING_HPP)[1])


TE_US = firmware_us("te_us")
TRIM_US = firmware_us("tx_active_trim_us")
TRIM_INTERNAL_US = firmware_us("tx_active_trim_internal_us")

BETA, CJC, CJE, TF, TR, BR, LED_US = 983.7, 2.078e-12, 2.0035e-11, 2.933e-9, 2.614e-6, 1.867, 0.2644
# TLP383 datasheet table 10 and the switching time - R_L curves, 25 C, VCC 5 V:
# LED current in mA, load in ohm, turn-off time in us
DATASHEET_TURN_OFF = [(16, 1.0e3, 22), (16, 1.9e3, 28), (16, 4.7e3, 46), (16, 10e3, 73),
                      (1.6, 4.7e3, 30), (1.6, 10e3, 60)]
BUS_V = (9.5, 16.0, 22.5)
CTR = (1.2, 2.0, 4.0)
STORED_CHARGE = (0.7, 1.0, 1.43)
MOSFET_VTH_V = (1.0, 1.6, 2.5)      # IRLML0060 V_GS(th) min / typ / max
ESP32_THRESHOLD_V = (0.825, 1.65, 2.475)    # ESP32-C6 V_IL max / middle / V_IH min at 3.3 V
# GRM21BR61H106KE43L at each bus voltage (curve at pim.murata.com), less its 10 % tolerance
BOOT_CAPACITANCE_LEFT = {9.5: 0.33, 16.0: 0.18, 22.5: 0.126}
BUS_LEVEL_V = 8.0
INTERNAL_LOAD_A = (0.002, 0.13, 0.16)
BUS_CAPACITANCE_F = (2e-9, 10e-9)


def opto(led_current, collector, emitter, ctr, charge=1.0):
    beta = BETA * charge
    return f"""
Bled led_i 0 V={{{led_current}}}
Rled led_i led_f 1
Cled led_f 0 {LED_US}u
Gph {collector} base led_f 0 {ctr / (beta + 1)}
Qph {collector} base {emitter} QPH
.model QPH NPN(IS=1e-14 BF={beta} BR={BR} VAF=80 CJC={CJC} CJE={CJE} TF={TF} TR={TR})
.model QN NPN(IS=2e-14 BF=300 CJC=4p CJE=10p TF=0.4n)
.model DBRIDGE D(IS=1e-9 N=1.8 RS=0.05 CJO=20p)
"""


def measure(body, tran, meas):
    deck = f"* dali timing\n{body}\n.options method=gear reltol=1e-3\n.tran {tran}\n.meas tran width {meas}\n" \
           ".control\nrun\n.endc\n.end\n"
    out = subprocess.run([NGSPICE, "-b"], check=False, input=deck, capture_output=True, text=True, timeout=60).stdout
    found = re.search(r"^width\s*=\s*([-\d.e+]+)", out, re.MULTILINE)
    assert found, out[-1500:]
    return float(found[1]) * 1e6


def sweep(function, *axes):
    with ThreadPoolExecutor(8) as pool:
        return list(pool.map(lambda corner: function(*corner), itertools.product(*axes)))


def datasheet_turn_off(led_ma, load):
    off = 1500
    body = f"Vcc vcc 0 5\nRload vcc c {load}\nVi i 0 PWL(0 0 1u 0 1.05u {led_ma}m {off}u {led_ma}m {off}.05u 0)" \
        + opto("V(i)", "c", "0", ctr=1.8)
    return measure(body, "0.5u 2500u 0 0.5u", f"TRIG AT={off}u TARG v(c) VAL=4.5 RISE=LAST")


@pytest.mark.parametrize("led_ma, load, expected", DATASHEET_TURN_OFF)
def test_optocoupler_model_follows_the_datasheet(led_ma, load, expected):
    assert datasheet_turn_off(led_ma, load) == pytest.approx(expected, rel=0.15)


def active_half_bit(bus_v, ctr, charge, vth, circuit):
    """Width of the low level our own transmitter puts on a 250 mA bus."""
    active = TE_US - TRIM_US
    body = f"""
Vsupply supply 0 {bus_v}
Bsupply supply bus I=0.25*tanh(V(supply,bus)/0.2)
Cbus bus 0 2n
Dbridge bus dap DBRIDGE
Dboot dap boot DSCHOTTKY
.model DSCHOTTKY D(IS=1e-6 N=1.05 RS=0.05 CJO=80p)
Cboot boot 0 {circuit["boot"] * BOOT_CAPACITANCE_LEFT[bus_v]} IC={bus_v - 1}
Vtx tx 0 PULSE(0 3.3 200u 50n 50n {active}u {2 * TE_US}u)
Rtx tx anode 330
Dtx anode 0 DLED
.model DLED D(IS=1e-17 N=1.45 RS=3)
Rseries gate_sw gate {circuit["series"]}
Rpulldown gate 0 {circuit["pulldown"]}
Dclamp 0 gate DZ12
.model DZ12 D(IS=1e-14 BV=12 IBV=5m RS=5 CJO=100p)
Mtx dap gate sense 0 MTX W=1 L=1
.model MTX NMOS(LEVEL=1 VTO={vth} KP=8 CGSO=250p CGDO=25p)
Rsense sense 0 {circuit["sense"]}
Qlimit gate sense 0 QN
""" + opto("max(0,(V(tx)-V(anode))/330)", "boot", "gate_sw", ctr, charge)
    return measure(body, "0.5u 4400u 0 0.5u",
                   f"TRIG v(bus) VAL={BUS_LEVEL_V} FALL=5 TARG v(bus) VAL={BUS_LEVEL_V} RISE=5")


@pytest.mark.parametrize("bus_v", BUS_V)
def test_gate_stays_driven_through_the_longest_low_level(bus_v):
    """The reservoir alone holds the gate while our own transmitter shorts the bus."""
    circuit = tx()
    low_level_s, gate_drive_min_v = 1.3e-3, 4.5     # IRLML0060: lowest V_GS with a specified R_DS(on)
    bridge_and_diode_v, opto_v = 1.4, 0.2
    load_ohm = circuit["series"] + circuit["pulldown"]
    reservoir = circuit["boot"] * BOOT_CAPACITANCE_LEFT[bus_v]
    boot_v = (bus_v - bridge_and_diode_v) * math.exp(-low_level_s / (load_ohm * reservoir))
    assert (boot_v - opto_v) * circuit["pulldown"] / load_ohm >= gate_drive_min_v


def tx_widths(circuit):
    return sweep(lambda *corner: active_half_bit(*corner, circuit), BUS_V, CTR, STORED_CHARGE, MOSFET_VTH_V)


def test_tx_active_half_bit_stays_inside_the_transmitter_window():
    widths = tx_widths(tx())
    print(f"\n  active half-bit {min(widths):.1f}..{max(widths):.1f} us")
    assert min(widths) >= firmware_us("tx_half_min_us")
    assert max(widths) <= firmware_us("tx_half_max_us")


def internal_supply_rise(load_a, capacitance):
    """Extra time the full v3 board needs, on its own supply, from MOSFET off to a high bus."""
    low_bit = "PWL 0 0 0.050 0 0.050005 3.3 0.050405 3.3 0.050410 0 999 0"
    result, _ = run_case(
        [*stim(psu_en=3.3, tx=low_bit), SETTLED,
         f"C_bus DA1 DA2 {capacitance}",
         f"B_bus DA1 DA2 I = {{{load_a} * 0.5 * (1.0 + tanh((V(DA1, DA2) - 6.0) / 0.8))}}",
         "E_busm busm GND DA1 DA2 1", "R_busm busm GND 1k",
         "E_gatem gatem GND DALI_GATE GNDD 1", "R_gatem gatem GND 1k",
         ".options gmin=1e-9 itl4=1000 itl1=1000 cshunt=2e-12"],
        tran=".tran 1u 0.0512 0.0495 1u uic", absmax=False,
        meas=[f".meas tran gate_off WHEN v(gatem)={MOSFET_VTH_V[1] + 0.4} FALL=LAST",
              f".meas tran bus_high WHEN v(busm)={BUS_LEVEL_V} RISE=LAST"])
    return (num(result, "bus_high") - num(result, "gate_off")) * 1e6


def test_tx_active_half_bit_fits_on_the_internal_supply_too():
    rise = sweep(internal_supply_rise, INTERNAL_LOAD_A, BUS_CAPACITANCE_F)
    widths = tx_widths(tx())
    extra_trim = TRIM_INTERNAL_US - TRIM_US
    shortest, longest = min(widths) + min(rise) - extra_trim, max(widths) + max(rise) - extra_trim
    print(f"\n  internal supply adds {min(rise):.1f}..{max(rise):.1f} us: {shortest:.1f}..{longest:.1f} us")
    assert shortest >= firmware_us("tx_half_min_us")
    assert longest <= firmware_us("tx_half_max_us")


def test_tx_sweep_catches_a_slow_gate_circuit():
    """The first v3 gate divider, 4k7 + 10k, loaded the optocoupler so lightly that no fixed trim fits."""
    widths = tx_widths({**tx(), "series": 4700.0, "pulldown": 10000.0})
    assert max(widths) - min(widths) > firmware_us("tx_half_max_us") - firmware_us("tx_half_min_us")


def received_half_bit(bus_v, ctr, charge, threshold, circuit):
    """Width of the high level at the MCU for one low half-bit on the bus."""
    body = f"""
Vbus bus 0 PULSE({bus_v} 0.5 200u 10u 10u {TE_US - 10}u {2 * TE_US}u)
Rbus bus bridge 10
Dbridge1 bridge br DBRIDGE
Dbridge2 br dap DBRIDGE
Rleak dap 0 1Meg
Dthreshold led_a dap DZ5V6
.model DZ5V6 D(IS=1e-14 BV=5.6 IBV=5m RS=10 CJO=150p)
Drx led_a led_k DLED
.model DLED D(IS=1e-17 N=1.45 RS=3 CJO=30p)
Vsense led_k limiter 0
Qpass limiter qb qe QN
Rbias limiter qb 100k
Remitter qe 0 {circuit["emitter"]}
Qsense qb qe 0 QN
Rpullup vcc mcu {circuit["pullup"]}
Vcc vcc 0 3.3
Cmcu mcu 0 15p
""" + opto("max(0,I(Vsense))", "mcu", "0", ctr, charge)
    return measure(body, "0.5u 3000u 900u 0.5u",
                   f"TRIG v(mcu) VAL={threshold} RISE=2 TARG v(mcu) VAL={threshold} FALL=2 TD=1100u")


def test_rx_half_bit_stays_inside_the_receiver_window():
    widths = sweep(lambda *corner: received_half_bit(*corner, rx()), BUS_V, CTR, STORED_CHARGE, ESP32_THRESHOLD_V)
    print(f"\n  received half-bit {min(widths):.1f}..{max(widths):.1f} us")
    assert min(widths) >= firmware_us("rx_half_min_us")
    assert max(widths) <= firmware_us("rx_half_max_us")
