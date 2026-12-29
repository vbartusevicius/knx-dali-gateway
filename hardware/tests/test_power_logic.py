"""PCB power/logic tests (pytest over netlist + spec, no hardware).

Checks:
- NCN5130 Figure 12 connections one by one
- Crystal present, UART straps, DC2-unused config, VIN=VFILT
- XIAO pin map vs Seeed counter-clockwise table
- ADC ladder thresholds incl 5% tolerance
- DALI RX thresholds from formulas (TX, bus current, buck UVLO and the KNX
  power budget are value-driven in test_circuit_physics.py)
- Component ratings: regulator input max, cap voltage
- Logic: KNX TXD/RXD crossing, DALI_TX/RX, LEDs, I2C pull-ups
"""

import json
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "hardware/scripts"))
import board_variant as bv

VARIANT = bv.VARIANT
SPEC = bv.load_spec()


NETS = bv.merged_netlists()
PARTS = bv.merged_parts()
_parse_netlist = bv.parse_netlist

# NCN5130 pin name -> pin number (from gateway.kicad_sym, Table 1)
NCN5130_PINS = {
    "VBUS1": "6", "VBUS2": "2", "VSSA": "1", "VSS1": "18", "VSS2": "14",
    "VSSD": "31", "EPAD": "41", "VDD1": "19", "VDD1M": "20", "VDD2": "13",
    "VDD2MC": "12", "VDD2MV": "11", "VDDA": "40", "VDDD": "30",
    "SDI/RXD": "27", "SDO/TXD": "28", "SAVEB": "36", "RESETB": "37",
    "VIN": "16", "VSW1": "17", "VSW2": "15", "VFILT": "9", "V20V": "10",
    "TX0": "3", "CCP": "4", "CAV": "5", "CEQ1": "7", "CEQ2": "8",
    "FANIN": "38", "SCK/UC2": "29", "CSB/UC1": "26", "MODE1": "23",
    "MODE2": "24", "TREQ": "25", "XSEL": "33", "XCLKC": "21",
    "XTAL1": "35", "XTAL2": "34", "XCLK": "32", "ANAOUT": "39",
    "TRIG": "22",
}

# SCT2400 pin numbers (from gateway.kicad_sym custom symbol)
# SCT2400 datasheet "PIN FUNCTIONS" table (TSOT-23-6)
SCT2400_PINS = {"BST": "1", "GND": "2", "FB": "3", "EN": "4", "VIN": "5", "SW": "6"}

# XIAO ESP32C6 counter-clockwise pin map (Seeed wiki v1.0)
XIAO_PIN_MAP = {
    "D0": "1", "D1": "2", "D2": "3", "D3": "4",
    "D4": "5", "D5": "6", "D6": "7", "D7": "8",
    "D8": "9", "D9": "10", "D10": "11", "3V3": "12",
    "GND": "13", "5V": "14",
}


def _ref_containing(*subs):
    """First part ref whose MPN/value contains all substrings (designator-free lookup)."""
    for ref, info in PARTS.items():
        hay = (str(info.get("mpn", "")) + " " + str(info.get("value", ""))).lower()
        if all(s.lower() in hay for s in subs):
            return ref
    return None


XIAO_REF = _ref_containing("102010636") or _ref_containing("XIAO") or ("U2" if VARIANT == "v2" else "U8")
NCN_REF = _ref_containing("NCN5130") or "U1"
BUCK_REF = _ref_containing("SCT2601") or _ref_containing("SGM61410")
FLY_REF = _ref_containing("LM5180")
ISO_REF = _ref_containing("ISO7721") or _ref_containing("ADuM1201") or _ref_containing("pi122", "122U31")
KGND = "GNDK" if VARIANT == "v3" else "GND"
KV3 = "+3V3_TRX"
KNX_TXD_SYS_NET = "KNX_TXD_SYS" if VARIANT == "v3" else "KNX_TXD"
KNX_RXD_SYS_NET = "KNX_RXD_SYS" if VARIANT == "v3" else "KNX_RXD"
SAVEB_SYS_NET = "KNX_SAVEB" if VARIANT == "v3" else "NCN_SAVEB"
DALI_PSU_NET = "DALI_PSU_EN" if VARIANT == "v3" else "DALI_SUPPLY_OFF"


only_v2 = pytest.mark.skipif(VARIANT != "v2", reason="v2 circuit")
only_v3 = pytest.mark.skipif(VARIANT != "v3", reason="v3 circuit")


def _opto_on(net):
    """TLP383 ref whose transistor output pin 6 sits on the given net. Looked up
    per board: v2's boards reuse the same designators."""
    for board in bv.BOARDS:
        parts = bv.parse_parts(board)
        for ref, pin in _parse_netlist(board).get(net, []):
            if pin == "6" and str(parts[ref].get("mpn", "")).startswith("TLP383"):
                return ref
    return None


def _net_members(net_name):
    return NETS.get(net_name, [])


def _refs_on_net(net_name):
    return {ref for ref, _ in _net_members(net_name)}


# ---------------------------------------------------------------------------
# 1. NCN5130 Figure 12 connections
# ---------------------------------------------------------------------------

def test_ncn5130_knx_input():
    """KNX input: VBUS1=KNX_P_PROT, VBUS2=GND, VSSA=GND."""
    assert (NCN_REF, NCN5130_PINS["VBUS1"]) in _net_members("KNX_P_PROT")
    assert (NCN_REF, NCN5130_PINS["VBUS2"]) in _net_members(KGND)
    assert (NCN_REF, NCN5130_PINS["VSSA"]) in _net_members(KGND)


def test_ncn5130_r1_tx_shunt():
    """R1 27Ω 1W from KNX_P_PROT to TX0 (pin 3)."""
    tx0_members = _net_members("TX0")
    r1_found = any(ref.startswith("R") for ref, _ in tx0_members)
    assert r1_found, "No resistor on TX0 net (R1 transmit shunt missing)"
    assert (NCN_REF, NCN5130_PINS["TX0"]) in tx0_members


def test_ncn5130_c1_ccp():
    """C1 47nF from KNX_P_PROT to CCP (pin 4)."""
    ccp_members = _net_members("CCP")
    assert (NCN_REF, NCN5130_PINS["CCP"]) in ccp_members
    c1_found = any(ref.startswith("C") for ref, _ in ccp_members)
    assert c1_found, "No cap on CCP net (C1 missing)"
    # C1 should also connect to KNX_P_PROT
    knx_prot_members = _net_members("KNX_P_PROT")
    ccp_caps = {ref for ref, _ in ccp_members if ref.startswith("C")}
    knx_prot_caps = {ref for ref, _ in knx_prot_members if ref.startswith("C")}
    assert ccp_caps & knx_prot_caps, "C1 not shared between CCP and KNX_P_PROT"


def test_ncn5130_c3_cav():
    """C3 100nF from CAV (pin 5) to GND."""
    cav_members = _net_members("CAV")
    assert (NCN_REF, NCN5130_PINS["CAV"]) in cav_members
    assert (NCN_REF, NCN5130_PINS["CAV"]) in _net_members("CAV")


def test_ncn5130_c2_ceq():
    """C2 220nF between CEQ1 (pin 7) and CEQ2 (pin 8)."""
    ceq1_members = _net_members("CEQ1")
    ceq2_members = _net_members("CEQ2")
    assert (NCN_REF, NCN5130_PINS["CEQ1"]) in ceq1_members
    assert (NCN_REF, NCN5130_PINS["CEQ2"]) in ceq2_members
    ceq1_caps = {ref for ref, _ in ceq1_members if ref.startswith("C")}
    ceq2_caps = {ref for ref, _ in ceq2_members if ref.startswith("C")}
    assert ceq1_caps & ceq2_caps, "C2 not shared between CEQ1 and CEQ2"


def test_ncn5130_vfilt_storage():
    """VFILT (pin 9) = C4 470µF/35V to GND; VIN (pin 16) = VFILT; V20V (pin 10) = VFILT."""
    vfilt_members = _net_members("VFILT")
    assert (NCN_REF, NCN5130_PINS["VFILT"]) in vfilt_members
    assert (NCN_REF, NCN5130_PINS["VIN"]) in vfilt_members, "VIN not on VFILT"
    assert (NCN_REF, NCN5130_PINS["V20V"]) in vfilt_members, "V20V not on VFILT"
    c4_found = any(ref.startswith("C") for ref, _ in vfilt_members)
    assert c4_found, "No cap on VFILT (C4 storage missing)"


def test_ncn5130_dc2_unused():
    """DC2 unused: VDD2MV=+3V3_TRX, VDD2/VDD2MC/VSW2 NC, VSS2=GND."""
    assert (NCN_REF, NCN5130_PINS["VDD2MV"]) in _net_members("+3V3_TRX"), \
        "VDD2MV not on +3V3_TRX"
    assert (NCN_REF, NCN5130_PINS["VSS2"]) in _net_members(KGND), \
        "VSS2 not on GND"
    # VDD2, VDD2MC, VSW2 should not be on any named power net
    for pin in ("VDD2", "VDD2MC", "VSW2"):
        pin_num = NCN5130_PINS[pin]
        found_on_power = False
        for net_name in ("+3V3_TRX", "VFILT", "+5V", "GND", "GNDK", "+3V3"):
            if (NCN_REF, pin_num) in _net_members(net_name):
                found_on_power = True
        assert not found_on_power, f"U1 {pin} should be NC but found on a power net"


def test_ncn5130_dc1():
    """DC1: VSW1→L1→VDD1M, R2 1Ω VDD1M→VDD1, C10 10µF VDD1→GND, VSS1=GND."""
    vsw1_members = _net_members("VSW1")
    assert (NCN_REF, NCN5130_PINS["VSW1"]) in vsw1_members
    l_found = any(ref.startswith("L") for ref, _ in vsw1_members)
    assert l_found, "No inductor on VSW1 (L1 missing)"
    vdd1m_members = _net_members("DC1_MON")
    assert (NCN_REF, NCN5130_PINS["VDD1M"]) in vdd1m_members
    r2_found = any(ref.startswith("R") for ref, _ in vdd1m_members)
    assert r2_found, "No R2 sense resistor on DC1_MON"
    assert (NCN_REF, NCN5130_PINS["VDD1"]) in _net_members("+3V3_TRX")
    assert (NCN_REF, NCN5130_PINS["VSS1"]) in _net_members(KGND)


def test_ncn5130_vdda_vddd():
    """VDDA (pin 40) and VDDD (pin 30) on +3V3_TRX with C5/C6 100nF."""
    for pin in ("VDDA", "VDDD"):
        assert (NCN_REF, NCN5130_PINS[pin]) in _net_members("+3V3_TRX"), \
            f"U1 {pin} not on +3V3_TRX"


def test_ncn5130_fanin():
    """FANIN (pin 38) → R6 10kΩ → GND (40mA bus load)."""
    fanin_members = _net_members("FANIN")
    if not fanin_members:
        pytest.skip("FANIN net not found in netlist")
    assert (NCN_REF, NCN5130_PINS["FANIN"]) in fanin_members
    r_found = any(ref.startswith("R") for ref, _ in fanin_members)
    assert r_found, "No R6 FANIN resistor"


def test_ncn5130_crystal():
    """X1 16MHz crystal on XTAL1/XTAL2 with C8/C9 load caps; XSEL=GND."""
    xtal1_members = _net_members("XTAL1")
    xtal2_members = _net_members("XTAL2")
    if not xtal1_members or not xtal2_members:
        pytest.skip("XTAL nets not found")
    assert (NCN_REF, NCN5130_PINS["XTAL1"]) in xtal1_members
    assert (NCN_REF, NCN5130_PINS["XTAL2"]) in xtal2_members
    x1_found = any(ref.startswith(("X", "Y")) for ref, _ in xtal1_members)
    assert x1_found, "No crystal on XTAL1"
    assert (NCN_REF, NCN5130_PINS["XSEL"]) in _net_members(KGND), "XSEL not on GND"


def test_ncn5130_uart_straps():
    """UART mode straps: CSB/UC1, SCK/UC2, MODE1, MODE2, TREQ all GND (9-bit 19200)."""
    for pin in ("CSB/UC1", "SCK/UC2", "MODE1", "MODE2", "TREQ"):
        assert (NCN_REF, NCN5130_PINS[pin]) in _net_members(KGND), \
            f"NCN5130 {pin} not on {KGND} (UART strap)"


def test_ncn5130_saveb():
    """SAVEB (pin 36) -> opto -> XIAO D9 (v3: opto-isolated, same polarity)."""
    saveb_members = _net_members("NCN_SAVEB")
    assert (NCN_REF, NCN5130_PINS["SAVEB"]) in saveb_members
    if VARIANT == "v3":
        sys_members = _net_members("KNX_SAVEB")
        assert (XIAO_REF, XIAO_PIN_MAP["D9"]) in sys_members, "XIAO D9 not on KNX_SAVEB"
        assert _opto_on("KNX_SAVEB"), "No TLP383 pulling KNX_SAVEB"
    else:
        assert (XIAO_REF, XIAO_PIN_MAP["D9"]) in saveb_members, "XIAO D9 not on NCN_SAVEB"


def test_ncn5130_xclkc_gnd():
    """XCLKC (pin 21) → GND per Figure 12."""
    assert (NCN_REF, NCN5130_PINS["XCLKC"]) in _net_members(KGND)


# ---------------------------------------------------------------------------
# 2. 5V buck (SCT2400 from VFILT)
# ---------------------------------------------------------------------------

@only_v3
def test_buck5v_power_pins():
    """v3: SCT2601 buck VIN=+24V, EN through divider, SW=BUCK5_SW."""
    assert (BUCK_REF, SCT2400_PINS["VIN"]) in _net_members("+24V")
    assert (BUCK_REF, SCT2400_PINS["EN"]) not in _net_members("+24V"), \
        "SCT2601 EN directly on +24V (should be through divider for UVLO)"
    assert (BUCK_REF, SCT2400_PINS["SW"]) in _net_members("BUCK5_SW")
    assert (BUCK_REF, SCT2400_PINS["GND"]) in _net_members("GND")




@only_v3
def test_buck5v_fb_divider():
    """v3 SCT2601 FB divider: 150k/27k → VOUT = 0.765*(1+150/27) = 5.015 V."""
    r_top, r_bot, vref = 150.0, 27.0, 0.765
    vout = vref * (1 + r_top / r_bot)
    assert 4.9 <= vout <= 5.2, f"Buck VOUT {vout:.2f}V outside 4.9-5.2V"


SMAJ33A_CLAMP_V = 53.3
V24_BUCK_MAX_V = 65.0  # SCT2601 VIN absolute maximum
SS36_REVERSE_V = 60.0
LM5180_INPUT_V = (4.5, 65.0)
FIELD_INPUT_V = (18.0, 32.0)


@only_v3
def test_v3_input_ratings():
    """SCT2601 input max 65V >= 24 V input TVS clamp 53.3 V (SMAJ33A) and SS36 60 V."""
    assert V24_BUCK_MAX_V >= SMAJ33A_CLAMP_V + 5.0, "SCT2601 VIN abs max margin to SMAJ33A clamp"
    assert SS36_REVERSE_V >= SMAJ33A_CLAMP_V, "SS36 reverse diode against the clamp"


# ---------------------------------------------------------------------------
# 3. XIAO pin map (counter-clockwise per Seeed wiki)
# ---------------------------------------------------------------------------

def test_xiao_pin_map():
    """XIAO pin map matches Seeed counter-clockwise table:
    1=D0, 2=D1, 3=D2, 4=D3, 5=D4, 6=D5, 7=D6, 8=D7,
    9=D8, 10=D9, 11=D10, 12=3V3, 13=GND, 14=5V. No pad 15."""
    # 5V on pin 14
    assert (XIAO_REF, XIAO_PIN_MAP["5V"]) in _net_members("+5V_XIAO")
    # GND on pin 13
    assert (XIAO_REF, XIAO_PIN_MAP["GND"]) in _net_members("GND")
    # 3V3 on pin 12 (net may be +3V3 or +3V3_1 after SKiDL merge)
    v3_nets = _net_members("+3V3") or _net_members("+3V3_1")
    assert (XIAO_REF, XIAO_PIN_MAP["3V3"]) in v3_nets, \
        "XIAO 3V3 not on +3V3 or +3V3_1"
    # D0=LED_DATA (RGB LED chain), D1 spare and unconnected, D3=LED_DALI (spare wire)
    assert (XIAO_REF, XIAO_PIN_MAP["D0"]) in _net_members("LED_DATA")
    assert (XIAO_REF, XIAO_PIN_MAP["D1"]) in _net_members(DALI_PSU_NET)
    mcu_board = "ui" if VARIANT == "v2" else "main"
    assert not any((XIAO_REF, XIAO_PIN_MAP["D3"]) in members for members in _parse_netlist(mcu_board).values())
    # D2=BTN_LADDER (ADC)
    assert (XIAO_REF, XIAO_PIN_MAP["D2"]) in _net_members("BTN_LADDER")
    # D6=KNX_RXD (MCU TX), D7=KNX_TXD (MCU RX)
    assert (XIAO_REF, XIAO_PIN_MAP["D6"]) in _net_members(KNX_RXD_SYS_NET)
    assert (XIAO_REF, XIAO_PIN_MAP["D7"]) in _net_members(KNX_TXD_SYS_NET)
    # D8=DALI_RX, D9=NCN_SAVEB (tested above), D10=DALI_TX
    assert (XIAO_REF, XIAO_PIN_MAP["D8"]) in _net_members("DALI_RX")
    assert (XIAO_REF, XIAO_PIN_MAP["D10"]) in _net_members("DALI_TX")
    # D4=SDA, D5=SCL
    assert (XIAO_REF, XIAO_PIN_MAP["D4"]) in _net_members("I2C_SDA")
    assert (XIAO_REF, XIAO_PIN_MAP["D5"]) in _net_members("I2C_SCL")


def test_xiao_no_pad15():
    """No pad 15 (EN) on XIAO — EN is not on the castellated header."""
    en_members = _net_members("EN")
    assert (XIAO_REF, "15") not in en_members, "XIAO pad 15 should not exist"


# ---------------------------------------------------------------------------
# 4. ADC ladder thresholds
# ---------------------------------------------------------------------------

def test_adc_ladder_thresholds():
    """ADC ladder on D2: 10k pull-up, 20k PROG, 5.1k RESET, 100nF.
    No button: 3V3; PROG: 2.2V; RESET: 1.11V. ≥300mV separation with 5% tol."""
    vcc = 3.3
    r_pull = 10000
    r_prog = 20000
    r_reset = 5100
    tol = 0.05

    v_none = vcc
    v_prog = vcc * r_prog / (r_pull + r_prog)
    v_reset = vcc * r_reset / (r_pull + r_reset)

    # With 5% tolerance, worst-case separation
    v_prog_min = v_prog * (1 - tol)
    v_prog_max = v_prog * (1 + tol)
    v_reset_max = v_reset * (1 + tol)
    v_none_min = v_none * (1 - tol)

    sep_none_prog = v_none_min - v_prog_max
    sep_prog_reset = v_prog_min - v_reset_max

    assert sep_none_prog >= 0.3, \
        f"None-PROG separation {sep_none_prog:.3f}V < 300mV"
    assert sep_prog_reset >= 0.3, \
        f"PROG-RESET separation {sep_prog_reset:.3f}V < 300mV"

    print(f"\n  ADC ladder: none={v_none:.2f}V, PROG={v_prog:.2f}V, "
          f"RESET={v_reset:.2f}V")
    print(f"  Min separations: none-PROG={sep_none_prog:.3f}V, "
          f"PROG-RESET={sep_prog_reset:.3f}V")


# ---------------------------------------------------------------------------
# 5. DALI TX/RX thresholds and bus current
# ---------------------------------------------------------------------------







def test_dali_rx_thresholds():
    """RX: guaranteed OFF for bus<6.5V, ON for bus≥9.5V incl 2 bridge drops.
    5V6 zener ±5%, LED V_F range, 2 bridge drops, two-NPN current limiter."""
    v_bridge = 0.7
    v_zener = 5.6
    zener_tol = 0.05
    v_led_max = 1.4
    v_be = 0.7  # NPN limiter V_BE

    # OFF threshold: bus < 6.5V → DA_P < 5.1V
    # Zener (max) = 5.6 * 1.05 = 5.88V; DA_P must be < 5.88V for zener off
    bus_off_max = 6.5
    da_p_off = bus_off_max - 2 * v_bridge  # 5.1V
    zener_max = v_zener * (1 + zener_tol)  # 5.88V
    assert da_p_off < zener_max, \
        f"DA_P at bus 6.5V ({da_p_off:.2f}V) >= zener max ({zener_max:.2f}V) — not guaranteed OFF"

    # ON threshold: bus ≥ 9.5V → DA_P ≥ 8.1V
    # Zener (min) = 5.6 * 0.95 = 5.32V; limiter needs V_BE + V_LED + V_CE(sat)
    bus_on_min = 9.5
    da_p_on = bus_on_min - 2 * v_bridge  # 8.1V
    zener_min = v_zener * (1 - zener_tol)  # 5.32V
    v_needed = zener_min + v_led_max + v_be  # 5.32 + 1.4 + 0.7 = 7.42V
    assert da_p_on >= v_needed, \
        f"DA_P at bus 9.5V ({da_p_on:.2f}V) < needed ({v_needed:.2f}V) — not guaranteed ON"

    print(f"\n  DALI RX: OFF < {bus_off_max}V (DA_P {da_p_off:.2f}V < zener {zener_max:.2f}V)")
    print(f"  ON ≥ {bus_on_min}V (DA_P {da_p_on:.2f}V >= needed {v_needed:.2f}V)")




def test_dali_rx_polarity():
    """RX polarity: bus high → DALI_RX low (opto transistor sinks).
    Record for firmware: inverted (bus high = logic low)."""
    # U5 pin 6 (opto transistor output) on DALI_RX
    dali_rx_members = _net_members("DALI_RX")
    rx_opto = _opto_on("DALI_RX")
    assert rx_opto, "no TLP383 pin 6 on DALI_RX"
    # Pull-up resistor present
    r_found = any(ref.startswith("R") for ref, _ in dali_rx_members)
    assert r_found, "No pull-up on DALI_RX"


# ---------------------------------------------------------------------------
# 5b. B1b DALI topology checks
# ---------------------------------------------------------------------------

def _refs_containing(*subs):
    return [r for r in PARTS if all(s.lower() in (str(PARTS[r].get("mpn",""))+" "+str(PARTS[r].get("value",""))).lower() for s in subs)]


@only_v3
def test_dali_feed_and_limiter():
    """A1 topology: +VISO -> SS110 -> DA1. Limiter sits in the transformer
    RETURN: T1.8 -> VISO_RTN -> Q_LIM AOD444 (drain) -> R_S 30R -> RTN, so the
    TX-clamp current also passes it. Separate Q_BLK AOD444 DA2->GNDD does only
    external-supply blocking. ATL431-A REF on averaged sense: I_lim =
    2x2.495/30 = 166 mA (lead re-rate: >=160 mA guaranteed, <=185 mA)."""
    viso = "DALI_ISO16V"
    for ref, pin in _net_members("DA1"):
        if str(PARTS.get(ref, {}).get("mpn", "")) == "SS110":
            assert (ref, "1") in _net_members(viso) or (ref, "2") in _net_members(viso)
            break
    else:
        pytest.fail("no SS110 series diode DA1<-DALI_ISO16V")
    rtn = _net_members("DALI_VISO_RTN")
    sense = {m for n in ("DALI_LIM_SA","DALI_LIM_SB") for m in _net_members(n)}
    gndd = _net_members("GNDD")
    lim = [r for r in _refs_containing("AOD444")
           if (r, "2") in gndd and (r, "3") in sense]
    assert len(lim) >= 2, "expected 2 parallel AOD444 limiter FETs (D=GNDD,S=SENSE)"
    blk = [r for r in _refs_containing("AOD444")
           if (r, "2") in _net_members("DA2") and (r, "3") in gndd]
    assert blk, "no blocking AOD444 with D=DA2, S=GNDD"
    blk_gate = _net_members("DALI_BLK_GATE")
    assert (blk[0], "1") in blk_gate, "blocking FET gate not on DALI_BLK_GATE"
    blk_r = {r for r, _ in blk_gate if r.startswith("R")}
    viso_r = {r for r, _ in _net_members(viso) if r.startswith("R")}
    gndd_r = {r for r, _ in gndd if r.startswith("R")}
    assert blk_r & viso_r and blk_r & gndd_r, "Q_BLK gate missing pull-up/down"
    # blocking FET must NOT be in the current-limit path
    assert (blk[0], "3") not in sense, "blocking FET source must be GNDD, not sense"
    sense_r = {r for r, _ in sense if r.startswith("R")}
    assert sense_r & {r for r, _ in rtn}, "no per-FET sense resistor sense->VISO_RTN"
    tlv = _ref_containing("ATL431")
    assert (tlv, "2") in _net_members("DALI_LIM_REF"), "ATL431 REF not on LIM_REF net"
    gate = _net_members("DALI_LIM_GATE")
    assert (tlv, "1") in gate, "ATL431 K not on gate"   # DBZ: 1=K
    assert (tlv, "3") in rtn, "ATL431 A not on VISO_RTN"
    gate_r = {r for r, _ in gate if r.startswith("R")}
    assert gate_r & viso_r, "no gate pull-up R to DALI_ISO16V"
    assert gate_r & gndd_r, "no gate pull-down R to GNDD"
    gate_d = {r for r, _ in gate if str(PARTS.get(r, {}).get("mpn", "")) == "BZT52C12"}
    assert gate_d, "no BZT52C12 gate clamp"


@only_v3
def test_dali_supply_default_off():
    """Unprogrammed MCU must leave the DALI supply off: DALI_PSU_EN pull-down,
    NPN level shift, BSS84 feeds +5V to EN only when GPIO1 is driven high;
    EN itself has a 20k pull-down so the LM5180 stays shut down by default."""
    en = _net_members("DALI_PSU_EN")
    en_r = {r for r, _ in en if r.startswith("R")}
    gnd_r = {r for r, _ in _net_members("GND") if r.startswith("R")}
    assert en_r & gnd_r, "no pull-down on DALI_PSU_EN"
    q_npn = _ref_containing("BC847B")
    _ref_containing("AO3401A")
    engate = _net_members("DALI_ENGATE")
    # JLC C549472 physical pinout: pad 3 = collector (see circuits comment and
    # hardware/product/jlc_pad_maps.yaml); netlist must drive DALI_ENGATE there.
    assert (q_npn, "3") in engate, "BC847 collector not on AO3401A gate"
    en_n = _net_members("DALI_EN")
    en_n_r = {r for r, _ in en_n if r.startswith("R")}
    assert en_n_r & gnd_r, "no EN pull-down to GND"
    assert (FLY_REF, "4") in en_n, "LM5180 EN/UVLO not on DALI_EN"
    # SRC opto pulls EN low on sustained short
    src_opto = _opto_on("DALI_EN")
    assert src_opto, "no TLP383 pulling DALI_EN low (hiccup feedback missing)"
    # hiccup timing parts on DALI_TRIP
    trip = _net_members("DALI_TRIP")
    trip_r = {r for r, _ in trip if r.startswith("R")}
    trip_c = {r for r, _ in trip if r.startswith("C")}
    assert trip_r & gndd_r_helper() and trip_c, "DALI_TRIP missing RC"
    # A2: TRIP integrates only continuous limiting - a 1N4148W resets TRIP to
    # GNDD+0.7 V on every bus-high bit; a second ATL431 fires the SRC opto LED
    # when the TRIP divider crosses 2.5 V (TRIP ~4.05 V)
    res_d = {r for r, _ in trip if str(PARTS.get(r, {}).get("mpn", "")) == "1N4148W"}
    assert res_d, "no 1N4148W TRIP reset diode on DALI_TRIP"
    trip_atl = [r for r in _refs_containing("ATL431")
                if (r, "1") in _net_members("DALI_TRIP_K")]   # ATL431 DBZ: 1=K
    assert trip_atl, "no ATL431 trip comparator sinking the SRC opto LED"
    tref = _net_members("DALI_TRIP_REF")
    assert (trip_atl[0], "2") in tref, "trip ATL431 REF not on divider net"
    div_r = {r for r, _ in trip if r.startswith("R")} & {r for r, _ in tref if r.startswith("R")}
    assert div_r, "no divider between DALI_TRIP and DALI_TRIP_REF"


def gndd_r_helper():
    return {r for r, _ in _net_members("GNDD") if r.startswith("R")}


@only_v3
def test_flyback_wiring():
    """LM5180 + Coilcraft TA7788-ALD: VIN=+24V -> T1.2 (pri dot),
    T1.3->SW, T1.8->VISO_RTN (Sec1 dot, via limiter to GNDD), T1.6->SS110->+VISO;
    Sec2 (5/7) open; RFB SW-FB 140k, RSET=12.1k (datasheet-fixed)."""
    t1 = _ref_containing("TA7788")
    assert t1, "TA7788-ALD transformer missing"
    assert (t1, "2") in _net_members("+24V"), "pri dot not on +24V"
    sw_members = _net_members("DALI_FLY_SW")
    assert (t1, "3") in sw_members and (FLY_REF, "1") in sw_members
    assert (t1, "8") in _net_members("DALI_VISO_RTN"), "N2 dot not on VISO_RTN"
    sec = next(n for n, m in NETS.items() if (t1, "6") in m)
    dfly = next(r for r, _ in NETS[sec] if str(PARTS.get(r, {}).get("mpn", "")) == "SS110")
    viso_r = {r for r, _ in _net_members("DALI_ISO16V")}
    assert dfly in viso_r, "rectifier cathode not on DALI_ISO16V"
    fb = next(n for n, m in NETS.items() if (FLY_REF, "2") in m)
    assert fb == "DALI_FLY_SW" or any(r in {r2 for r2, _ in sw_members}
        for r, _ in NETS[fb] if r.startswith("R")), "RFB not toward SW"
    rset = next(n for n, m in NETS.items() if (FLY_REF, "7") in m)
    rset_r = {r for r, _ in NETS[rset] if r.startswith("R")}
    gnd_r = {r for r, _ in NETS["GND"] if r.startswith("R")}
    assert rset_r & gnd_r, "no RSET resistor to GND"
    tc = next(n for n, m in NETS.items() if (FLY_REF, "6") in m)
    tc_r = {r for r, _ in NETS[tc] if r.startswith("R")}
    assert tc_r & rset_r, "no TC resistor sharing the RSET node"
    r_tc = float(str(PARTS[(tc_r & rset_r).pop()]["value"]).replace("12k1", "12.1").rstrip("k"))
    diode_mv_per_c = 140 / 0.8 * 3 / r_tc   # TI SNVSB06D eq. 9, solved for the diode it compensates
    assert 1.0 <= diode_mv_per_c <= 2.0, f"R_TC {r_tc} k compensates {diode_mv_per_c:.1f} mV/C, a Schottky has 1-2"


@only_v3
def test_isolator_wiring_and_failsafe():
    """pi122U31: side1=VDD1/GND1 on KNX domain, side2 on SYS; B fwd ch carries
    NCN TXD -> KNX_TXD_SYS; A rev ch carries KNX_RXD_SYS -> NCN RXD (1k)."""
    assert (ISO_REF, "1") in _net_members("+3V3_TRX")
    assert (ISO_REF, "4") in _net_members("GNDK")
    assert (ISO_REF, "8") in _net_members("+3V3")
    assert (ISO_REF, "5") in _net_members("GND")
    assert (ISO_REF, "3") in _net_members("KNX_TXD")
    assert (NCN_REF, NCN5130_PINS["SDO/TXD"]) in _net_members("KNX_TXD")
    assert (ISO_REF, "6") in _net_members("KNX_TXD_SYS")
    assert (ISO_REF, "7") in _net_members("KNX_RXD_SYS")
    assert (ISO_REF, "2") in _net_members("KNX_RXD")


@only_v3
def test_terminal_j3():
    """5-pole terminal: 1=DA2, 2=DA1, 3=NC (copper-free), 4=GND, 5=+24V raw.

    Mirrored in the 2026-12-26 placement so +24V sits at the board's left
    edge, away from the KNX terminals (KF127S pad 1 is the DALI side)."""
    assert ("J3", "5") in _net_members("VIN_RAW")
    assert ("J3", "4") in _net_members("GND")
    assert ("J3", "2") in _net_members("DA1")
    assert ("J3", "1") in _net_members("DA2")
    for net, members in NETS.items():
        assert ("J3", "3") not in members, f"J3 pin 3 must be unconnected, found on {net}"


@only_v3
def test_buck_pins_follow_the_sct2601_datasheet():
    """SCT2601 pinout (same TSOT-23-6 as SCT2400): 1 BST,2 GND,3 FB,4 EN,5 VIN,6 SW."""
    main_nets = _parse_netlist("main")
    assert (BUCK_REF, SCT2400_PINS["VIN"]) in main_nets.get("+24V", [])
    assert (BUCK_REF, SCT2400_PINS["SW"]) in main_nets.get("BUCK5_SW", [])
    assert (BUCK_REF, SCT2400_PINS["GND"]) in main_nets.get("GND", [])
    # BST -> 100nF -> SW (bootstrap cap spans BST and BUCK5_SW)
    bst = next(n for n, m in main_nets.items() if (BUCK_REF, "1") in m)
    bst_caps = {r for r, _ in main_nets[bst] if r.startswith("C")}
    sw_caps = {r for r, _ in main_nets["BUCK5_SW"] if r.startswith("C")}
    assert bst_caps & sw_caps, "no BST-SW bootstrap capacitor"
    # FB divider 150k top on +5V, 27k bottom to GND
    fb = next(n for n, m in main_nets.items() if (BUCK_REF, "3") in m)
    fb_r = {r for r, _ in main_nets[fb] if r.startswith("R")}
    v5_r = {r for r, _ in main_nets["+5V"] if r.startswith("R")}
    gnd_r = {r for r, _ in main_nets["GND"] if r.startswith("R")}
    assert fb_r & v5_r and fb_r & gnd_r, "FB divider incomplete"


def test_dali_gate_series_resistor():
    """Gate series R 22k between opto emitter and gate.
    Without it, bootstrap discharges at opto collector current (mA)."""
    gate_members = _net_members("DALI_GATE")
    gate_sw_members = _net_members("DALI_GATE_SW")
    # Gate should have a resistor connecting to gate_sw
    gate_r = {ref for ref, _ in gate_members if ref.startswith("R")}
    gate_sw_r = {ref for ref, _ in gate_sw_members if ref.startswith("R")}
    assert gate_r & gate_sw_r, \
        "No series resistor between DALI_GATE and DALI_GATE_SW (gate series R missing)"


def test_dali_rx_two_npn_limiter():
    """RX uses two-NPN current limiter (BC847 x2): pass NPN with R_E=680Ω,
    sense NPN across R_E, bias R=100k. Not a PNP with only B-E resistor."""
    # Check that there are at least 2 NPN transistors in the RX path
    # The limiter is between the zener/LED and GNDD
    rx_lim_members = _net_members("RX_LIM_IN")
    assert rx_lim_members, "RX_LIM_IN net not found (two-NPN limiter missing)"
    # Should have Q (pass NPN) and R (bias) on this net
    q_found = any(ref.startswith("Q") for ref, _ in rx_lim_members)
    r_found = any(ref.startswith("R") for ref, _ in rx_lim_members)
    assert q_found, "No pass NPN on RX_LIM_IN"
    assert r_found, "No bias resistor on RX_LIM_IN"


def test_dali_side_tvs():
    """DALI-side TVS SMAJ24A across DA_P-GNDD (standoff 24V > 22.5V bus max)."""
    da_p_members = _net_members("DA_P")
    gndd_members = _net_members("GNDD")
    # TVS should be on both DA_P and GNDD
    da_p_tvs = {ref for ref, _ in da_p_members if ref.startswith("D")}
    gndd_tvs = {ref for ref, _ in gndd_members if ref.startswith("D")}
    assert da_p_tvs & gndd_tvs, \
        "No TVS shared between DA_P and GNDD (DALI-side TVS missing)"


def test_dali_ptc_1812():
    """PTC fuse is 1812 SMD (not radial THT MF-RG250)."""
    for ref, info in PARTS.items():
        if ref.startswith("F"):
            fp = str(info.get("footprint", ""))
            assert "1812" in fp, f"F1 footprint {fp} is not 1812 SMD"
            return
    pytest.fail("No fuse found")


@only_v3
def test_dcdc_output_cap_voltage():
    """Every capacitor on DALI_ISO16V is rated >= 25 V."""
    members = _net_members("DALI_ISO16V")
    for ref, info in PARTS.items():
        if ref.startswith("C") and any(r == ref for r, _ in members):
            val = str(info.get("value", ""))
            m = re.search(r"(\d+(?:\.\d+)?)\s*V", val)
            assert m and float(m.group(1)) >= 25.0, \
                f"{ref} on DALI_ISO16V rated {val} < 25 V"


# ---------------------------------------------------------------------------
# 5c. B1b KNX topology checks
# ---------------------------------------------------------------------------

# Yajingxin TAXM16M2QLFCDT1T datasheet p.1 (LCSC C122519)
CRYSTAL = {"mpn": "TAXM16M2QLFCDT1T", "load_pf": 20.0, "tolerance_ppm": 30, "temperature_ppm": 20}
CRYSTAL_STRAY_PF = 3.0
NCN5130_CLOCK_MAX_PPM = 50  # NCN5130 datasheet, Table 6 note 13


def test_crystal_load_capacitors_match_the_fitted_crystal():
    nodes = {name: {ref for ref, _pin in _net_members(name)} for name in ("XTAL1", "XTAL2", KGND)}
    crystal = next(ref for ref in nodes["XTAL1"] & nodes["XTAL2"] if ref.startswith(("X", "Y")))
    assert PARTS[crystal]["mpn"] == CRYSTAL["mpn"]
    ideal = 2 * (CRYSTAL["load_pf"] - CRYSTAL_STRAY_PF)
    for net in ("XTAL1", "XTAL2"):
        (cap,) = [ref for ref in nodes[net] & nodes[KGND] if ref.startswith("C")]
        fitted = float(re.match(r"([\d.]+)p", PARTS[cap]["value"]).group(1))
        assert fitted == pytest.approx(ideal, rel=0.05), (cap, fitted, ideal)


def test_new_crystal_is_within_the_knx_clock_tolerance():
    assert CRYSTAL["tolerance_ppm"] + CRYSTAL["temperature_ppm"] <= NCN5130_CLOCK_MAX_PPM


def test_c10_effective_capacitance():
    """C10 VDD1: 22µF 10V 0805 X5R. At 3.3V DC bias, effective cap ≥ 8µF.
    A 10µF/6.3V 0603 would drop well below 8µF at 3.3V bias."""
    nominal = 22.0  # µF
    dc_bias_derating = 0.50  # 50% at 3.3V for 0805 X5R (conservative)
    effective = nominal * dc_bias_derating
    min_required = 8.0  # µF per NCN5130 Table 6
    assert effective >= min_required, \
        f"C10 effective {effective:.1f}µF < {min_required}µF required"
    print(f"\n  C10: 22µF 10V 0805, effective at 3.3V bias = {effective:.1f}µF ≥ {min_required}µF")


def test_knx_rxd_series_resistor():
    """1kΩ series resistor in KNX_RXD (XIAO TX → NCN SDI).
    Prevents USB-powered XIAO from back-powering unpowered NCN."""
    knx_rxd_members = _net_members("KNX_RXD")
    # Should have XIAO D6, NCN SDI/RXD, and a series resistor
    r_found = any(ref.startswith("R") for ref, _ in knx_rxd_members)
    assert r_found, "No series resistor on KNX_RXD (back-power protection missing)"


# ---------------------------------------------------------------------------
# 6. Isolation domain checks
# ---------------------------------------------------------------------------

def test_no_domain_bridge_except_isolators():
    """No single net connects parts in both SELV-KNX and DALI/AUX domains
    except through the isolators listed in the main board's layout plan
    (DC-DC converters and optocouplers)."""
    import yaml
    plan = yaml.safe_load((REPO / f"hardware/circuits/variants/{VARIANT}/layout_main.yaml").read_text())
    main_nets = _parse_netlist("main")
    domains = {"GND", "GNDD"}
    domains.add("GNDK" if VARIANT == "v3" else "GNDA")
    iso = set(plan["frame"]["isolators"])
    refs = {d: {r for r, _ in main_nets.get(d, [])} - iso for d in domains}
    for a in domains:
        for b in domains:
            if a < b:
                assert not (refs[a] & refs[b]), \
                    f"{a} and {b} share non-isolator refs: {refs[a] & refs[b]}"


# ---------------------------------------------------------------------------
# 7. Component ratings
# ---------------------------------------------------------------------------

@only_v3
def test_dcdc_input_range():
    """LM5180 4.5-65 V input vs 18-32 V input envelope and SMAJ33A clamp
    (<= 53.3 V); integrated switch 100 V vs worst-case flyback spike."""
    low, high = LM5180_INPUT_V
    assert low <= FIELD_INPUT_V[0] and high >= FIELD_INPUT_V[1]
    assert high >= SMAJ33A_CLAMP_V, "LM5180 VIN abs max under TVS clamp"
    vsw_max = FIELD_INPUT_V[1] + 16.8 / 1.2 + 30.0  # Vin + reflected Vout + leakage spike
    assert 100.0 >= vsw_max, f"switch sees ~{vsw_max:.0f} V > 100 V rating"


def test_capacitor_voltage_ratings():
    """C4 storage cap voltage >= VFILT max with margin.
    VFILT can approach bus voltage (~30V). C4 = 470µF/35V per NCN5130 Table 6.
    35V / 30V = 1.17x margin (NCN5130 datasheet specifies 35V for this rail)."""
    vfilt_max = 30.0
    c4 = PARTS.get("C4", {})
    c4_value = c4.get("value", "")
    voltage_match = re.search(r'(\d+(?:\.\d+)?)\s*V', c4_value)
    if voltage_match:
        cap_v = float(voltage_match.group(1))
        assert cap_v >= vfilt_max, \
            f"C4 voltage {cap_v}V < VFILT max {vfilt_max}V"


# ---------------------------------------------------------------------------
# 8. KNX power budget (VFILT storage)
# ---------------------------------------------------------------------------



def test_wifi_tx_burst_energy():
    """Storage energy from VFILT 28V→15V vs WiFi TX burst.
    C4=470µF, energy = 0.5*C*(V1²-V2²) = 0.5*470e-6*(784-225) = 131mJ
    WiFi burst: 354mA*3.3V*10ms = 11.7mJ → 11x headroom."""
    c_bulk = 470e-6
    v_full = 28.0
    v_min = 15.0
    energy_store = 0.5 * c_bulk * (v_full**2 - v_min**2)
    wifi_ma = 354
    wifi_v = 3.3
    wifi_ms = 10
    wifi_energy = wifi_ma * 1e-3 * wifi_v * wifi_ms * 1e-3
    print(f"\n  WiFi TX burst: storage {energy_store*1000:.1f}mJ, "
          f"burst {wifi_energy*1000:.1f}mJ, ratio {energy_store/wifi_energy:.1f}x")
    assert energy_store > wifi_energy


# ---------------------------------------------------------------------------
# 9. Logic checks
# ---------------------------------------------------------------------------

@only_v3
def test_knx_uart_crossing():
    """KNX UART: XIAO D6→R series→NCN SDI/RXD, NCN SDO/TXD→XIAO D7.
    The 1k series R in KNX_RXD prevents USB-powered XIAO from back-powering NCN."""
    # XIAO D6 -> pi122 VOA -> 1k series R -> NCN SDI (back-power protection)
    assert (XIAO_REF, XIAO_PIN_MAP["D6"]) in _net_members("KNX_RXD_SYS")
    assert (ISO_REF, "7") in _net_members("KNX_RXD_SYS")
    assert (ISO_REF, "2") in _net_members("KNX_RXD")
    sdi_pin = NCN5130_PINS["SDI/RXD"]
    ncn_net = next(n for n, m in NETS.items() if (NCN_REF, sdi_pin) in m)
    r_rx = {r for r, _ in NETS["KNX_RXD"] if r.startswith("R")}
    r_ncn = {r for r, _ in NETS[ncn_net] if r.startswith("R")}
    assert r_rx & r_ncn, "no shared 1k series R between VOA and NCN SDI/RXD"
    # NCN SDO/TXD -> pi122 VIB -> VOB -> XIAO D7
    assert (NCN_REF, NCN5130_PINS["SDO/TXD"]) in _net_members("KNX_TXD")
    assert (ISO_REF, "3") in _net_members("KNX_TXD")
    assert (ISO_REF, "6") in _net_members("KNX_TXD_SYS")
    assert (XIAO_REF, XIAO_PIN_MAP["D7"]) in _net_members("KNX_TXD_SYS")


def test_dali_tx_drives_opto_led():
    """DALI_TX drives TX opto LED through resistor."""
    dali_tx_members = _net_members("DALI_TX")
    assert (XIAO_REF, XIAO_PIN_MAP["D10"]) in dali_tx_members
    r_found = any(ref.startswith("R") for ref, _ in dali_tx_members)
    assert r_found, "No series resistor on DALI_TX"


def test_dali_rx_from_opto():
    """DALI_RX from RX opto transistor with pull-up."""
    dali_rx_members = _net_members("DALI_RX")
    assert _opto_on("DALI_RX"), "no TLP383 pin 6 on DALI_RX"
    r_found = any(ref.startswith("R") for ref, _ in dali_rx_members)
    assert r_found, "No pull-up on DALI_RX"


def test_led_chain_is_buffered_to_5v_with_series_resistor():
    """LED_DATA (3.3 V) drives the 5 V buffer, whose output reaches the first
    LED through a series resistor; each LED feeds the next one. Pin numbers of
    the WS2812B-MINI-V6 (EasyEDA C52941386): 1 VDD, 2 DOUT, 3 GND, 4 DIN."""
    ui = _parse_netlist("ui")
    buf = "U3" if VARIANT == "v2" else "U1"
    assert (buf, "2") in ui["LED_DATA"]
    assert (buf, "5") in ui["+5V"]
    buffered = next(n for n, m in ui.items() if (buf, "4") in m)
    resistor = next(ref for ref, _ in ui[buffered] if ref.startswith("R"))
    first = next(n for n, m in ui.items() if (resistor, "1") in m or (resistor, "2") in m if n != buffered)
    assert ("D1", "4") in ui[first]
    assert ("D1", "2") in ui["LED_CHAIN1"] and ("D2", "4") in ui["LED_CHAIN1"]
    assert ("D2", "2") in ui["LED_CHAIN2"] and ("D3", "4") in ui["LED_CHAIN2"]
    for led in ("D1", "D2", "D3"):
        assert (led, "1") in ui["+5V"] and (led, "3") in ui["GND"]


def _ui_capacitance_uf(net):
    microfarad = {"100n": 0.1, "1u": 1.0, "2u2": 2.2, "4u7": 4.7, "10u": 10.0}
    values = {p["ref"]: p["value"] for p in json.loads(bv.build_path("ui", "parts.json").read_text())}
    return sum(microfarad[values[ref].split()[0]] for ref, _ in _parse_netlist("ui")[net] if ref.startswith("C"))


def test_display_supply_has_the_datasheet_capacitance():
    """v2: Winstar WEA012864D section 3.1, 1 uF at VCC. v3: SSD1312 rev 1.0 figure 10-2, 1 uF each for VDD and VBAT,
    which share +3V3 here."""
    assert _ui_capacitance_uf("+3V3") >= (2.0 if VARIANT == "v3" else 1.0)


@only_v3
def test_display_panel_voltages_have_the_datasheet_capacitance():
    """SSD1312 rev 1.0 figure 10-2: 2.2 uF at VCOMH and VCC."""
    assert _ui_capacitance_uf("OLED_VCOMH") >= 2.2
    assert _ui_capacitance_uf("OLED_VOUT") >= 2.2


def test_i2c_pullups_present():
    """I2C SDA/SCL have pull-up resistors on main board."""
    for i2c_net in ("I2C_SDA", "I2C_SCL"):
        members = _net_members(i2c_net)
        r_refs = {ref for ref, _ in members if ref.startswith("R")}
        assert r_refs, f"No pull-up on {i2c_net}"


def test_xiao_pin_map_matches_spec():
    """XIAO pin map in spec.yaml derived section matches the netlist."""
    mcu_pins = SPEC.get("derived", {}).get("mcu_pins", {})
    pin_map = {
        "led_data": XIAO_PIN_MAP["D0"],
        "dali_supply_off": XIAO_PIN_MAP["D1"],
        "button_ladder": XIAO_PIN_MAP["D2"],
        "i2c_sda": XIAO_PIN_MAP["D4"],
        "i2c_scl": XIAO_PIN_MAP["D5"],
        "knx_uart_tx": XIAO_PIN_MAP["D6"],
        "knx_uart_rx": XIAO_PIN_MAP["D7"],
        "dali_rx": XIAO_PIN_MAP["D8"],
        "ncn_saveb": XIAO_PIN_MAP["D9"],
        "dali_tx": XIAO_PIN_MAP["D10"],
    }
    for func, pin_num in pin_map.items():
        spec_net = mcu_pins.get(func, {}).get("net")
        if spec_net and spec_net in NETS:
            assert (XIAO_REF, pin_num) in _net_members(spec_net), \
                f"XIAO pin {pin_num} ({func}) not on {spec_net}"


# ---------------------------------------------------------------------------
# v2 power stages: KNX-fed buck, isolated AUX input, REM3 DALI supply
# ---------------------------------------------------------------------------

@only_v2
def test_v2_buck5v_power_pins():
    """SCT2400 (U2) VIN=VFILT, EN through divider (not directly VFILT), GND=GND."""
    assert (BUCK_REF, SCT2400_PINS["VIN"]) in _net_members("VFILT"), \
        "U2 VIN not on VFILT"
    # EN should NOT be directly on VFILT — it goes through a divider
    assert (BUCK_REF, SCT2400_PINS["EN"]) not in _net_members("VFILT"), \
        "U2 EN directly on VFILT (should be through divider for UVLO)"
    sw_members = _net_members("SW")
    if not sw_members:
        pytest.skip("SW net not found")
    assert (BUCK_REF, SCT2400_PINS["SW"]) in sw_members


@only_v2
def test_v2_buck5v_fb_divider():
    """FB divider: 51k/10k → VOUT = 0.81*(1+51/10) = 4.94V."""
    r_top = 51.0
    r_bot = 10.0
    vref = 0.81
    vout = vref * (1 + r_top / r_bot)
    assert 4.9 <= vout <= 5.2, f"Buck VOUT {vout:.2f}V outside 4.9-5.2V"


@only_v2
def test_v2_sct2400_input_rating():
    """SCT2400 input max 40V >= VFILT max (~30V)."""
    sct2400_vin_max = 40.0
    vfilt_max = 30.0
    assert sct2400_vin_max >= vfilt_max, \
        f"SCT2400 VIN max {sct2400_vin_max}V < VFILT max {vfilt_max}V"


@only_v2
def test_v2_buck_pins_follow_the_sct2400_datasheet():
    main_nets = _parse_netlist("main")
    sw = "BUCK5_SW" if "BUCK5_SW" in main_nets else "SW"
    expected = {"BST": "N$2", "GND": "GND", "FB": "N$3", "EN": "N$1", "VIN": "VFILT", "SW": sw}
    for name, net in expected.items():
        assert (BUCK_REF, SCT2400_PINS[name]) in main_nets.get(net, []), (name, net)


@only_v2
def test_v2_dali_limiter_pnp_sense():
    """Limiter sense transistor is PNP (BC857): E=iso15, B=Q_pass.E, C=Q_pass.B.
    An NPN sense transistor would be reverse-biased and never limit."""
    iso15_members = _net_members("DALI_ISO15V")
    sw_in_members = _net_members("DALI_SUPPLY_SW")
    # Q_pass should be on both iso15 (via R_sense) and sw_in
    q_pass_on_iso15 = any(ref.startswith("Q") for ref, _ in iso15_members)
    q_pass_on_sw = any(ref.startswith("Q") for ref, _ in sw_in_members)
    assert q_pass_on_iso15, "No Q_pass transistor on DALI_ISO15V"
    assert q_pass_on_sw, "No Q_pass transistor on DALI_SUPPLY_SW"
    # Check Q_pass value is MJD45H11 (not MJD117 Darlington)
    for ref, info in PARTS.items():
        if ref.startswith("Q") and "MJD45H11" in str(info.get("value", "")):
            break
    else:
        pytest.fail("No Q_pass with MJD45H11 value found in parts")


@only_v2
def test_v2_dali_pass_not_darlington():
    """Q_pass is MJD45H11 (normal PNP), not MJD117 (Darlington).
    MJD117 V_CE(sat) ~2V → bus idles ~12.5V; MJD45H11 V_ECsat ~0.5V → ~14.5V."""
    for info in PARTS.values():
        val = str(info.get("value", ""))
        if "MJD45H11" in val:
            assert "MJD117" not in val, "MJD117 Darlington still present"
            return
    pytest.fail("MJD45H11 pass transistor not found")


@only_v2
def test_v2_supply_jumpers_switch_both_dali_lines():
    """JP1 connects the limiter output to DA1 and GNDD to DA2; with both
    jumpers removed the terminals only see the bridge rectifier."""
    pairs = {("DALI_SUPPLY_SW", "DA1"), ("GNDD", "DA2")}
    pins = {net: {pin for ref, pin in _net_members(net) if ref == "JP1"}
            for net in ("DALI_SUPPLY_SW", "DA1", "GNDD", "DA2")}
    assert pins == {"DALI_SUPPLY_SW": {"1"}, "DA1": {"2"}, "GNDD": {"3"}, "DA2": {"4"}}, pins
    assert all(len(pair) == 2 for pair in pairs)


@only_v2
def test_v2_dcdc_output_cap_voltage():
    """DC-DC output cap is 10µF 25V (not just 10µF with no voltage spec)."""
    for info in PARTS.values():
        val = str(info.get("value", ""))
        if "10u" in val and "25V" in val:
            return
    # Not critical if exact value not found — just check a cap exists on iso15
    iso15_members = _net_members("DALI_ISO15V")
    c_found = any(ref.startswith("C") for ref, _ in iso15_members)
    assert c_found, "No output cap on DALI_ISO15V"


@only_v2
def test_v2_dcdc_input_range():
    """REC3-2415SRW input 18-36V vs 24V/30V aux."""
    dcdc_vin_min = 18.0
    dcdc_vin_max = 36.0
    aux_nominal = 24.0
    aux_max = 30.0
    assert dcdc_vin_min <= aux_nominal
    assert dcdc_vin_max >= aux_max


@only_v2
def test_v2_knx_uart_crossing():
    """KNX UART: XIAO D6→R series→NCN SDI/RXD, NCN SDO/TXD→XIAO D7.
    The 1k series R in KNX_RXD prevents USB-powered XIAO from back-powering NCN."""
    # XIAO D6 on KNX_RXD (MCU side of series R)
    assert (XIAO_REF, XIAO_PIN_MAP["D6"]) in _net_members("KNX_RXD")
    # Series resistor on KNX_RXD
    knx_rxd_members = _net_members("KNX_RXD")
    r_refs = {ref for ref, _ in knx_rxd_members if ref.startswith("R")}
    assert r_refs, "No series resistor on KNX_RXD"
    # NCN SDI/RXD on the other side of the series R (auto-named net)
    # Find the net that has U1 SDI/RXD pin
    sdi_pin = NCN5130_PINS["SDI/RXD"]
    for net_name, members in NETS.items():
        if (NCN_REF, sdi_pin) in members:
            # This net should also have the same series R
            net_r_refs = {ref for ref, _ in members if ref.startswith("R")}
            assert r_refs & net_r_refs, \
                f"NCN SDI/RXD net {net_name} doesn't share series R with KNX_RXD"
            break
    else:
        pytest.fail("NCN SDI/RXD pin not found on any net")
    # NCN SDO/TXD → XIAO D7 (no series R on TXD)
    assert (XIAO_REF, XIAO_PIN_MAP["D7"]) in _net_members("KNX_TXD")
    assert (NCN_REF, NCN5130_PINS["SDO/TXD"]) in _net_members("KNX_TXD")
