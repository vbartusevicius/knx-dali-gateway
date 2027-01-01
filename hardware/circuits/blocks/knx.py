"""KNX block: bus terminal + surge + reverse polarity + NCN5130 transceiver
+ DC-DC1 (3V3 transceiver). The KNX bus powers nothing but the transceiver.

Per NCN5130 datasheet Figure 12 (9-bit UART 19200 bps, single supply,
external FANIN). DC2 and V20V are unused per the lead's power-architecture
decision (storage on VFILT).
"""

from builtins import NC

from common import block, part, power_flag, src
from skidl import Net

R_SMD = "Resistor_SMD:R_0805_2012Metric"   # hand-solderable size (user, 2026-11-11)
R2512 = "Resistor_SMD:R_2512_6332Metric"
C_SMD = "Capacitor_SMD:C_0805_2012Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
D_SMA = "Diode_SMD:D_SMA"
QFN40 = "Package_DFN_QFN:QFN-40-1EP_6x6mm_P0.5mm_EP4.6x4.6mm"
XTAL5032 = "Crystal:Crystal_SMD_5032-2Pin_5.0x3.2mm"   # two large pads: hand-solderable
HDR_KNX = "gateway_fp:Phoenix_PST_1,0-2-5,75_R32_1x02_P5.75mm"
C_ELEC_SMD = "Capacitor_SMD:CP_Elec_10x10"


def knx_pin_strip(value, ref):
    """Phoenix PST 1,0/2-5,75 pin strip for the red/black KNX bus plug."""
    return part("Connector", "Conn_01x02_Pin", value, HDR_KNX,
                src(mpn="1574200", mfr="Phoenix Contact", hand=True,
                    source="Phoenix PST 1,0/2-5,75 R32; Mouser 651-1574200"), ref=ref)


def res(value, fields=None, footprint=R_SMD):
    return part("Device", "R", value, footprint, fields)


def cap(value, fields=None, footprint=C_SMD):
    return part("Device", "C", value, footprint, fields)


def input_protection(gnd, knx_p, knx_p_prot):
    """NCN5130 Figure 12 bus input: TVS across the bus, then the reverse-polarity diode."""
    d_tvs = part("Device", "D_TVS", "SMAJ40CA", D_SMA,
                 src(mpn="SMAJ40CA", mfr="MDD", lcsc="C113970",
                     source="NCN5130 Table 6: D2 TVS; SMAJ40CA equiv to 1SMA40CA; "
                            "40VWM 64.5VC bidirectional SMA"))
    d_tvs[1] += gnd
    d_tvs[2] += knx_p
    d_rev = part("Device", "D_Schottky", "SS16", D_SMA,
                 src(mpn="SS16", mfr="MDD", lcsc="C2481",
                     source="NCN5130 Table 6: D1 reverse polarity SS16; "
                            "anode at KNX+ per Figure 12"))
    d_rev["A"] += knx_p
    d_rev["K"] += knx_p_prot


def build(gnd):
    """Build the KNX block. Returns dict with knx_p, knx_p_prot, knx_txd, knx_rxd, saveb, vfilt, v3t.
    The exposed pad has no vias, which would come out on the other side."""
    knx_p = Net("KNX_P")
    knx_p_prot = Net("KNX_P_PROT")
    v3t = Net("+3V3_TRX")
    vfilt = Net("VFILT")
    knx_txd = Net("KNX_TXD")
    knx_rxd = Net("KNX_RXD")
    saveb = Net("NCN_SAVEB")
    for n in (knx_p, knx_p_prot):
        power_flag(n)

    # --- KNX bus terminal + TVS + reverse polarity (Figure 12) ---
    block("knx_in")
    j1 = knx_pin_strip("KNX bus terminal pins", "J1")
    j1[1] += knx_p
    j1[2] += gnd
    input_protection(gnd, knx_p, knx_p_prot)

    # --- U1 NCN5130 (Figure 12, 9-bit UART 19200 bps) ---
    block("ncn5130")
    u1 = part("gateway", "NCN5130", "NCN5130MNTWG", QFN40,
              src(mpn="NCN5130MNTWG", mfr="onsemi", lcsc="C513000",
                  source="onsemi NCN5130 datasheet Figure 12"))
    ccp = Net("CCP")
    cav = Net("CAV")
    ceq1 = Net("CEQ1")
    ceq2 = Net("CEQ2")
    vsw1 = Net("VSW1")
    vdd1m = Net("DC1_MON")
    fanin = Net("FANIN")
    xtal1 = Net("XTAL1")
    xtal2 = Net("XTAL2")

    u1["VBUS1"] += knx_p_prot
    u1["VBUS2"] += gnd
    u1["VSSA"] += gnd
    u1["VSS1"] += gnd
    u1["VSS2"] += gnd
    u1["VSSD"] += gnd
    u1["EPAD"] += gnd

    u1["VFILT"] += vfilt
    u1["V20V"] += vfilt
    u1["VIN"] += vfilt

    u1["CCP"] += ccp
    u1["CAV"] += cav
    u1["CEQ1"] += ceq1
    u1["CEQ2"] += ceq2

    u1["VSW1"] += vsw1
    u1["VDD1M"] += vdd1m
    u1["VDD1"] += v3t
    u1["VDDA"] += v3t
    u1["VDDD"] += v3t

    u1["VDD2MV"] += v3t
    u1["VDD2MC"] += NC
    u1["VDD2"] += NC
    u1["VSW2"] += NC

    for pin in ("MODE1", "MODE2", "TREQ", "CSB/UC1", "SCK/UC2",
                "XSEL", "XCLKC"):
        u1[pin] += gnd

    u1["SDO/TXD"] += knx_txd
    u1["SAVEB"] += saveb
    u1["RESETB"] += NC

    for pin in ("TRIG", "XCLK", "ANAOUT"):
        u1[pin] += NC

    r_fan = res("10k 1%", src(source="NCN5130 Table 6 R6 FANIN 10k 1% = 40mA"))
    r_fan.fields["Place"] = "ncn_right"
    u1["FANIN"] += fanin
    fanin += r_fan[1]
    r_fan[2] += gnd

    r_saveb = res("10k", src(source="NCN5130 SAVEB pull-up (open-collector)"))
    r_saveb.fields["Place"] = "ncn_right"
    r_saveb[1] += v3t
    r_saveb[2] += saveb

    # --- R1: KNX transmit shunt (Table 6, 27Ω 1W, KNX_P_PROT to TX0) ---
    tx0 = Net("TX0")
    r_tx = res("27R",
               src(source="NCN5130 Table 6 R1 transmit shunt 27Ω 1W"),
               footprint=R2512)
    r_tx.fields["Place"] = "ncn_left"
    r_tx[1] += knx_p_prot
    r_tx[2] += tx0
    u1["TX0"] += tx0

    # --- C1: CCP AC coupling (Table 6, 47nF/50V, KNX_P_PROT to CCP) ---
    # 0603 for the three bus-coupling caps at the NCN5130's crowded left side
    # on the 1-DIN board; every other passive stays 0805.
    bus_cap = "Capacitor_SMD:C_0603_1608Metric"
    c_ccp = cap("47n 50V", src(source="NCN5130 Table 6 C1 47nF 50V"), footprint=bus_cap)
    c_ccp.fields["Place"] = "ncn_left"
    c_ccp[1] += knx_p_prot
    c_ccp[2] += ccp

    # --- C3: CAV bus DC averaging (Table 6, 100nF/50V) ---
    c_cav = cap("100n 50V", src(source="NCN5130 Table 6 C3 100nF 50V"), footprint=bus_cap)
    c_cav.fields["Place"] = "ncn_left"
    c_cav[1] += cav
    c_cav[2] += gnd

    # --- C2: Equalization (Table 6, 220nF/50V, CEQ1 to CEQ2) ---
    c_ceq = cap("220n 50V", src(source="NCN5130 Table 6 C2 220nF 50V"), footprint=bus_cap)
    c_ceq.fields["Place"] = "ncn_left"
    c_ceq[1] += ceq1
    c_ceq[2] += ceq2

    # --- C4: VFILT storage (Table 6, 470µF/35V) ---
    c_vfilt = part("Device", "C_Polarized", "470u 35V", C_ELEC_SMD,
                   src(mpn="RYRVT35V470UF10*10", mfr="Honor Elec", lcsc="C48970703",
                       source="NCN5130 Table 6 C4 470µF 35V storage; SMD D10 x 10.2 mm for the 1-module "
                              "case (286 mA ripple at 120 Hz, 105 C 2000 h)"))
    c_vfilt.fields["Place"] = "ncn_left"
    c_vfilt[1] += vfilt
    c_vfilt[2] += gnd

    # --- C5: VDDA HF rejection (Table 6, 100nF) ---
    c_vdda = cap("100n 50V", src(source="NCN5130 Table 6 C5 VDDA 100nF"))
    c_vdda.fields["Place"] = "ncn_right"
    c_vdda[1] += v3t
    c_vdda[2] += gnd

    # --- C6: VDDD HF rejection (Table 6, 100nF) ---
    c_vddd = cap("100n 50V", src(source="NCN5130 Table 6 C6 VDDD 100nF"))
    c_vddd.fields["Place"] = "ncn_right"
    c_vddd[1] += v3t
    c_vddd[2] += gnd

    # --- C10: VDD1 load cap (Table 6 min 8µF effective; 22µF/10V 0805 X5R) ---
    c_vdd1 = cap("22u 25V",
                 src(source="NCN5130 Table 6 C10 min 8µF eff; 22µF/10V 0805 X5R "
                            "retains ~12µF at 3.3V DC bias; ESR<0.1Ω"),
                 footprint=C0805)
    c_vdd1.fields["Place"] = "ncn_bottom"
    c_vdd1[1] += v3t
    c_vdd1[2] += gnd

    # DC1_MON (pin 20) carries NO capacitor: NCN5130/D Table 1 defines it as
    # "Current Monitor Input 1 of Voltage Monitor 1" (analog input, abs max
    # +3.6 V), and Table 6 assigns the DC1 load capacitor (C10, 8-10 uF,
    # ESR<0.1R) to VDD1 ONLY - Figure 12 shows DC1_MON joined to the L1 output
    # side of the R2 sense resistor (0.47-1R), nothing else.  Bulk capacitance
    # on the monitor node would sit ahead of R2 and corrupt the DC1 current
    # measurement.  schematic_erc_audit MISSING_IC_DECOUPLING exception: the
    # heuristic names every VDD* net a supply rail; this node is a monitor
    # input, renamed DC1_MON so the audit classifies it correctly.
    # --- R2: DC1 sense resistor (Table 6, 1Ω between DC1_MON and VDD1) ---
    r_sense_dc1 = res("1R", src(source="NCN5130 Table 6 R2 DC1 sense 1Ω"))
    r_sense_dc1.fields["Place"] = "ncn_bottom"
    r_sense_dc1[1] += vdd1m
    r_sense_dc1[2] += v3t

    # --- L1: DC1 inductor (Table 6, 220µH) ---
    l1 = part("Device", "L", "220uH", "Inductor_SMD:L_Sunlord_SWPA6045S",
              src(mpn="SWPA6045S221MT", mfr="Sunlord", lcsc="C91047",
                  source="NCN5130 Table 6 L1 220µH; shielded 6x6, I_sat 590 mA"))
    l1.fields["Place"] = "ncn_bottom"
    l1[1] += vsw1
    l1[2] += vdd1m

    # --- X1: 16 MHz crystal (Table 6, mandatory, ≤50 ppm) ---
    x1 = part("Device", "Crystal", "16MHz", XTAL5032,
              src(mpn="SX5A16.000F1010F30G", mfr="Shenzhen SCTF Elec", lcsc="C5830632",
                  source="NCN5130 Table 6 X1 16MHz ≤50ppm, C8/C9 8-12pF: light load like its FA-238; "
                         "5032-2P, CL 10pF, ESR 50 Ohm, ±10ppm at 25C, ±30ppm over temperature (JLCPCB data)"))
    x1.fields["Place"] = "ncn_top"
    x1[1] += xtal1
    xtal1 += u1["XTAL1"]
    x1[2] += xtal2
    xtal2 += u1["XTAL2"]

    # --- C8, C9: Crystal load capacitors (C = 2*(CL - C_stray) = 2*(10-3) ≈ 15pF) ---
    c8 = cap("15p C0G 50V", src(source="Crystal CL=10pF, C_stray≈3pF → C=2*(10-3)≈15pF"))
    c8.fields["Place"] = "ncn_top"
    c8[1] += xtal1
    c8[2] += gnd
    c9 = cap("15p C0G 50V", src(source="Crystal CL=10pF, C_stray≈3pF → C=2*(10-3)≈15pF"))
    c9.fields["Place"] = "ncn_top"
    c9[1] += xtal2
    c9[2] += gnd

    # --- KNX_RXD series resistor (prevents USB-powered XIAO back-powering NCN) ---
    r_knx_rxd = res("1k", src(source="Series R in KNX_RXD near NCN; "
                                "isolates USB-powered XIAO from unpowered NCN I/O"))
    r_knx_rxd.fields["Place"] = "ncn_right"
    r_knx_rxd[1] += knx_rxd
    r_knx_rxd[2] += u1["SDI/RXD"]

    block("ncn5130")
    c_vin = cap("1u 50V",
                src(mpn="CL21B105KBFNNNE", mfr="Samsung", lcsc="C28323",
                    source="DC1 switching-loop decoupling at VIN/VSS1; "
                           "storage C4 sits off-chip"),
                footprint=C0805)
    c_vin.fields["Place"] = "ncn_bottom"
    c_vin[1] += vfilt
    c_vin[2] += gnd

    return {"knx_p": knx_p, "knx_p_prot": knx_p_prot, "knx_txd": knx_txd, "knx_rxd": knx_rxd, "saveb": saveb,
            "vfilt": vfilt, "v3t": v3t}


NET_CLASSES = {
    "SELV-KNX": ["GND", "+3V3_TRX", "KNX_P", "KNX_P_PROT", "KNX_TXD",
                 "KNX_RXD", "NCN_SAVEB", "VFILT", "CCP", "CAV", "CEQ1",
                 "CEQ2", "VSW1", "DC1_MON", "Net-*"],
    "KNX-Power": ["KNX_P", "KNX_P_PROT", "VFILT"],
}
