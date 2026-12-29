"""DALI bus interface: bridge rectifier + opto-isolated TX (bootstrap
reservoir) + RX (zener threshold). The bus supply is in blocks/dali_psu.py.

Returns: dali_tx, dali_rx (MCU-side logic signals).

TX design (fail-safe bootstrap reservoir):
  GPIO low / MCU reset / unpowered -> opto LED off -> MOSFET off -> bus released.
  GPIO high -> opto LED on -> opto transistor conducts -> gate pulled up
  toward bootstrap reservoir -> MOSFET on -> bus pulled low.
  Bootstrap reservoir: diode from DA_P + 10uF cap feeds opto collector.
  Gate divider 1k series / 2k2 pull-down: V_GS = 0.69 V_boot (>= 5.4 V at the
  end of a 1.3 ms collision break at the 9.5 V minimum bus high level). The
  3.2k load sets the opto's turn-off time: active half-bits are stretched by
  6..28 us, which the firmware's 17 us trim centres in the 400..433 us window
  (hardware/tests/test_spice_dali_timing.py).
  12V zener clamps V_GS at a 22.5 V bus.
  Q2/R_sense is only a fault clamp: R_sense=2R -> 275-350mA (V_BE 0.55-0.7V),
  above the 250 mA a DALI transmitter must sink and above the internal supply
  limit, so the bus supply's own limit always decides the low level.

  Low level at 250mA: 2 bridge drops (2.0V) + R_sense (0.5V) + R_DS(on)
  ~ 2.6V <= 4.5V.

RX design (zener threshold + two-NPN current limiter):
  5V6 zener + two-NPN limiter at ~0.9mA.
  Bus < 6.5V -> DA_P < 5.1V -> zener off -> LED off -> DALI_RX high (pull-up).
  Bus >= 9.5V -> DA_P >= 8.1V -> zener on -> limiter -> LED on ->
  DALI_RX low (opto transistor sinks).
  Polarity: bus high -> DALI_RX low; bus low -> DALI_RX high (inverted).
  4k7 pull-up: the opto leaves saturation sooner than with 10k, which halves
  the turn-off skew on rising DALI_RX edges.

  Quiescent bus current: RX 0.9mA (limited); the TX bootstrap only draws
  while transmitting. <= 2mA per IEC 62386-101. During an active bit the TX gate
  network takes up to about 9mA at a 22.5V bus, about 5mA on average.

DALI-side TVS SMAJ24A across DA_P-GNDD (24VWM > 22.5V bus max).
"""

from common import block, part, src
from skidl import Net

R_SMD = "Resistor_SMD:R_0805_2012Metric"   # hand-solderable size (user, 2026-11-11)
R1206 = "Resistor_SMD:R_1206_3216Metric"
C_SMD = "Capacitor_SMD:C_0805_2012Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
D_SMA = "Diode_SMD:D_SMA"
D_SOD123 = "Diode_SMD:D_SOD-123"
D_BRIDGE = "Diode_SMD:Diode_Bridge_Vishay_DFS"
SOT23 = "Package_TO_SOT_SMD:SOT-23"
SO6L = "Package_SO:SO-6L_10x3.84mm_P1.27mm"


def res(value, fields=None, footprint=R_SMD):
    return part("Device", "R", value, footprint, fields)


def cap(value, fields=None, footprint=C_SMD):
    return part("Device", "C", value, footprint, fields)


def build_interface(gnd, v3, gndd, da1, da2, da_p, dali_tx, dali_rx):
    block("dali_bridge")
    d5 = part("Diode_Bridge", "DF06S", "DF06S", D_BRIDGE,
              src(mpn="DF06S-T", mfr="Diodes Incorporated", lcsc="C460867",
                  source="DALI bridge rectifier; 600V 1A; 2 drops ~1.4V"))
    d5[3] += da1
    d5[4] += da2
    d5["+"] += da_p
    d5["-"] += gndd

    # --- DALI-side TVS across DA_P-GNDD (standoff 24V > 22.5V bus max) ---
    d_dali_tvs = part("Device", "D_Zener", "SMAJ24A", D_SMA,
                      src(mpn="SMAJ24A", mfr="Littelfuse", lcsc="C148222",
                          source="DALI bus TVS, unidirectional; V_RWM=24V > 22.5V "
                                 "bus max; V_C=38.9V"))
    d_dali_tvs["K"] += da_p
    d_dali_tvs["A"] += gndd

    # --- TX path: opto -> bootstrap reservoir -> MOSFET gate ---
    block("dali_tx_led")
    u4 = part("gateway", "TLP383", "TLP383(D4BLLTL,E", SO6L,
              src(mpn="TLP383(D4BLLTL,E", mfr="Toshiba", lcsc="C3002263",
                  source="DALI TX isolation; SO6L 8mm creepage; BL rank"))
    r_led_tx = res("330R", src(source="DALI TX opto LED: (3V3-1.2V)/330R=6mA"))
    r_led_tx[1] += dali_tx
    r_led_tx[2] += u4[1]
    u4[3] += gnd
    r_tx_pd = res("10k", src(source="MCU-off defined state: GPIO low -> opto off"))
    r_tx_pd[1] += dali_tx
    r_tx_pd[2] += gnd

    block("dali_tx")
    boot = Net("DALI_BOOT")
    gate = Net("DALI_GATE")
    gate_sw = Net("DALI_GATE_SW")
    # Bootstrap reservoir: diode from DA_P + 10uF cap
    d_boot = part("Device", "D_Schottky", "SS16", D_SMA,
                  src(mpn="SS16", mfr="MDD", lcsc="C2481",
                      source="Bootstrap charge diode from DA_P; 60V 1A SMA"))
    d_boot["A"] += da_p
    d_boot["K"] += boot
    c_boot = cap("10u 50V",
                 src(source="Bootstrap reservoir; >= 2.5 uF at bias, 1.4 V droop over a 1.3 ms break at 2.6 mA"),
                 footprint=C0805)
    c_boot[1] += boot
    c_boot[2] += gndd
    # Opto transistor: collector from bootstrap, emitter via r_gate to gate
    u4[6] += boot
    u4[4] += gate_sw
    r_gate = res("1k", src(source="Gate divider top; V_GS = 0.69 V_boot (>= 5.4V in a 1.3ms break at a 9.5V bus), "
                                   "12V zener clamps above; 3.2k opto load keeps its turn-off below 30 us"))
    r_gate[1] += gate_sw
    r_gate[2] += gate
    r_gate_pd = res("2k2", src(source="Gate pull-down; fail-safe off, discharges the gate in ~2us"))
    r_gate_pd[1] += gate
    r_gate_pd[2] += gndd
    # Gate zener (clamps V_GS to 12V at high bus voltage)
    dz_gate = part("Device", "D_Zener", "12V", D_SOD123,
                   src(mpn="MMSZ12T1G", mfr="onsemi", lcsc="C72599",
                       source="Gate zener 12V ±5% SOD-123; V_GS clamp"))
    dz_gate["K"] += gate
    dz_gate["A"] += gndd
    # MOSFET: 60V 2.7A SOT-23 (Infineon IRLML0060)
    q1 = part("Transistor_FET", "IRLML0030", "IRLML0060", SOT23,
              src(mpn="IRLML0060TRPBF", mfr="Infineon", lcsc="C67274",
                  source="DALI TX sink MOSFET; 60V 2.7A SOT-23; "
                         "V_GS(th) max 2.5V; R_DS(on) 92mΩ@10V"))
    q1["G"] += gate
    q1["D"] += da_p
    sense = Net("DALI_SENSE")
    q1["S"] += sense
    r_sense_tx = res("2R", src(source="TX fault clamp: 0.55-0.7V/2R = 275-350mA, above the 250mA DALI sink "
                                       "requirement and the internal supply limit"),
                     footprint=R1206)
    r_sense_tx[1] += sense
    r_sense_tx[2] += gndd
    # Q2 NPN current-limit clamp
    q2 = part("Transistor_BJT", "BC847", "BC847", SOT23,
              src(mpn="BC847B", mfr="Nexperia", lcsc="C57668",
                  source="TX current-limit clamp NPN"))
    q2["B"] += sense
    q2["E"] += gndd
    q2["C"] += gate

    # --- RX path: zener threshold + two-NPN current limiter + opto LED ---
    block("dali_rx")
    u5 = part("gateway", "TLP383", "TLP383(D4BLLTL,E", SO6L,
              src(mpn="TLP383(D4BLLTL,E", mfr="Toshiba", lcsc="C3002263",
                  source="DALI RX isolation; SO6L 8mm creepage; BL rank"))
    # 5V6 zener: bus < 6.5V -> DA_P < 5.1V -> zener off -> LED off
    #            bus >= 9.5V -> DA_P >= 8.1V -> zener on -> limiter -> LED on
    dz_rx = part("Device", "D_Zener", "5V6", D_SOD123,
                 src(mpn="MMSZ5V6T1G", mfr="onsemi", lcsc="C236111",
                     source="RX threshold zener 5V6 ±5% SOD-123"))
    dz_rx["K"] += da_p
    # Two-NPN current limiter (~0.9mA):
    # Q_rx_pass NPN: C=zener cathode, E=R_E->GNDD, B=biased by R_bias
    # Q_rx_sense NPN: B=Q_rx_pass.E (top of R_E), E=GNDD, C=Q_rx_pass.B
    # R_bias 100k: zener cathode -> Q_rx_pass.B
    # R_E 680R: Q_rx_pass.E -> GNDD; I_limit = 0.6V/680R = 0.88mA
    # LED opto in series between zener and limiter
    rx_lim_in = Net("RX_LIM_IN")
    dz_rx["A"] += u5[1]
    u5[3] += rx_lim_in
    q_rx_pass = part("Transistor_BJT", "BC847", "BC847", SOT23,
                     src(mpn="BC847B", mfr="Nexperia", lcsc="C57668",
                         source="RX limiter pass NPN"))
    q_rx_sense = part("Transistor_BJT", "BC847", "BC847", SOT23,
                      src(mpn="BC847B", mfr="Nexperia", lcsc="C57668",
                          source="RX limiter sense NPN"))
    r_rx_bias = res("100k", src(source="RX limiter bias R; Q_pass.B drive"))
    r_rx_e = res("680R", src(source="RX limiter R_E; I_limit=0.6V/680R=0.88mA"))
    q_rx_pass["C"] += rx_lim_in
    q_rx_pass["E"] += r_rx_e[1]
    r_rx_e[2] += gndd
    r_rx_bias[1] += rx_lim_in
    r_rx_bias[2] += q_rx_pass["B"]
    q_rx_sense["B"] += q_rx_pass["E"]
    q_rx_sense["E"] += gndd
    q_rx_sense["C"] += q_rx_pass["B"]
    u5[6] += dali_rx
    u5[4] += gnd

    block("dali_rx_selv")
    r_rx_pu = res("4k7", src(source="DALI_RX pull-up; bus high -> RX low; 0.7mA <= opto output at 0.8mA LED"))
    r_rx_pu[1] += v3
    r_rx_pu[2] += dali_rx

    return {"dali_tx": dali_tx, "dali_rx": dali_rx}


NET_CLASSES = {
    "DALI": ["GNDD", "DA1", "DA2", "DA_P", "DALI_GATE", "DALI_GATE_SW",
             "DALI_SENSE", "DALI_BOOT", "RX_LIM_IN"],
}
