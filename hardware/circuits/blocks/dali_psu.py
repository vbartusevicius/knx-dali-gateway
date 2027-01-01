"""V3 DALI domain: LT8301 PSR flyback 24 V -> ~16.8 V isolated, hardware
current limiter + hiccup short protection, polarity-free feed to DA1/DA2,
and the shared DALI bridge/TX/RX interface (blocks/dali.build_interface).

Power path (isolated side; RTN = DALI_VISO_RTN is the converter return, NOT GNDD):
  T1 Coilcraft TA7788-ALD N2 pin6 -> D_FLY SS110 -> +VISO (~17.0 V)
  +VISO -> D_SER SS110 -> DA1        (series diode blocks external-bus back-feed)
  T1 Sec1 pin8 (dot) -> RTN          C_ISO / C_HF / preload sit across VISO-RTN
  GNDD -> Q_LIM(2x AOD444, D=GNDD S=LS) -> R_S 15R (2x 30R 1%) -> RTN
  DA2 -> Q_BLK AOD444 -> GNDD        (independent external-supply blocking FET)
  Sec2 (pins 7/5) and NC pins 1/4 are left open.

  Limiter placement (review A1): the limiter sits BETWEEN GNDD (bus-electronics
  ground) and RTN (winding return), so every converter-driven loop passes it:
  VISO -> D_SER -> DA1 -> bus/TX -> GNDD -> Q_LIM -> R_S -> RTN -> winding.
  C_ISO across VISO-RTN means its discharge also passes the limiter (fixes the
  old bypass where C_ISO sat on GNDD) and the limiter sees DC load current, not
  pulsed winding current. Q_BLK only gates the external DA2 return and is fully
  enhanced whenever +VISO is up.

Limiter: U_LIM ATL431AIDBZR (VKA<=36 V, Vref 2.5 V, IK(min) 35 uA; DBZ pinout
  1=K/2=REF/3=A - ATL432 swaps pins 1/2, do not substitute). A=RTN, REF=LS via
  1k, K=GATE; GATE pulled up 22k to +VISO, clamped 12 V to RTN; R+C K-REF loop
  compensation. I_lim = 2*2.495 V / 30 R = 166 mA typ (163-170 mA incl.
  ATL431-A +-1% and 1% resistors; rated output re-specified by lead
  2026-12: 64 gear x 2 mA = 128 mA line, supply must guarantee >=160 mA,
  limiter nominal ~170 mA, max <=185 mA). Two AOD444 in parallel, each with
  its own 100R gate resistor; worst-case unshared pulse is inside the
  AOD444 100 ms SOA (see report).

Hiccup (review A2): TRIP integrates the limiter DROP V(GNDD-RTN):
  - while NOT limiting, V(GNDD-RTN) ~ 0.1-0.5 V and the 1N4148W (A=TRIP, K=GNDD)
    clamps C_T to ~GNDD+0.7 V -> every bus-high half-bit resets TRIP;
  - while limiting, V(GNDD-RTN) ~ 13 V; C_T charges via 100k toward it (bleed:
    147k REF divider) -> V(TRIP-RTN) crosses ~3.68 V in ~0.2 s.
  U_TRIP (second ATL431, A=RTN, REF=divider(TRIP)) then sinks the TLP383 LED
  from +VISO via 4k7; the opto transistor discharges C_EN -> converter stops,
  +VISO collapses, GNDD-RTN -> 0, TRIP resets, and EN recharges via 180k/22u
  (~1.3 s retry >= 0.4 s spec; hiccup duty ~0.14 <= 0.15). DALI traffic and
  collision breaks keep
  resetting TRIP; only a continuous short trips.

Default-OFF enable chain (SYS side): DALI_PSU_EN (GPIO1, active HIGH) hi-Z or
low -> Q_EN1 off -> g_en high -> AO3401A off AND Q_DIS (2N7002) clamps EN to
GND in <1 ms -> converter OFF and the whole GNDD feed is dead. Unprogrammed
MCU (hi-Z + 100k pull-down) leaves the supply OFF. Enable ON charges C_EN
through 180k: EN crosses 1.24 V after ~1.3 s (bus live <1.55 s; retry same RC);
firmware fault shut-off via Q_DIS is <1 ms (firmware switches off ~80 ms,
hardware hiccup is the fallback for crashed firmware).

LT8301 values (Analog Devices data sheet Rev. A):
  RFB = NPS * (VOUT + VF) / 100 uA;  NPS = NP/NS = 1/1.25 = 0.8
  RFB = 0.8 * (17.0 + 0.45) / 100 uA = 139.6k -> 140k (E24) -> ~17.0 V.
  IRFB is 97.5..102.5 uA; DALI needs 12..20.5 V. There is no RSET, TC or
  soft-start pin: reference, compensation and soft-start are internal.
  Switch limit 1.20/1.375/1.55 A min/typ/max, T1 Isat 1.4 A.
  Off-time rule: Lp >= 450 ns * 14.0 V / 0.29 A = 21.7 uH; T1 has 23.75 uH min.
  VIN abs max 42 V: D1 (SMCJ30A) holds a surge below that up to 13.9 A
  (10/1000 us pulse, 25 C).
  SW abs max 65 V: ZDC clamp (SMAJ16A + US1J) holds SW at most 22.1 V above
  VIN: 54 V at 32 V input, 62 V during a 7.5 A surge (VIN 39.6 V), plus a few
  ns of overshoot from the clamp loop inductance (bench check).
  EN/UVLO abs max is VIN, but C_EN stays charged when the 24 V input is
  unplugged: 10k in series limits the current into the pin below 0.5 mA.

Transformer Coilcraft TA7788-ALD (Doc 1320, flyback for Si828x):
  Lp 25 uH +-5%, Llk <=0.6 uH, DCRmax 0.265/0.437/0.235 ohm,
  ratio 1:1.25:0.75 (Pri 2(dot)-3, Sec1 8(dot)-6, Sec2 7(dot)-5 open,
  pins 1/4 NC), Isat 1.4 A typ (30% L drop, 25 C), 5000 Vrms 1-min hipot,
  designed to meet REINFORCED insulation with 8 mm creepage/clearance,
  AEC-Q200 G1 -40..+125 C, max part temp +160 C, 10 x 17 x 6 mm
  (fits the 12 mm T1 height limit with margin vs 11.94 mm EP7).
  Rated example: Si828x, 7-24 V in, 15 V/0.13 A + 9 V/0.13 A = ~2 W at
  250 kHz; our use is ~3.0 W output - justified by the copper/core loss
  budget in docs/v3-power-redesign.md (physical temp rise = bench gate).
"""

import builtins

from common import block, part, power_flag, src
from skidl import Net

from blocks import dali

R_SMD = "Resistor_SMD:R_0805_2012Metric"
R1206 = "Resistor_SMD:R_1206_3216Metric"
C_SMD = "Capacitor_SMD:C_0805_2012Metric"
C_ELEC_SMD = "Capacitor_SMD:CP_Elec_6.3x7.7"
SMA = "Diode_SMD:D_SMA"
D_SOD123 = "Diode_SMD:D_SOD-123"
SOT23 = "Package_TO_SOT_SMD:SOT-23"
DPAK = "Package_TO_SOT_SMD:TO-252-2"
SO6L = "Package_SO:SO-6L_10x3.84mm_P1.27mm"
TSOT23_5 = "Package_TO_SOT_SMD:TSOT-23-5"
XFMR = "gateway_fp:Transformer_Coilcraft_TA7788"


def res(value, fields=None, footprint=R_SMD):
    return part("Device", "R", value, footprint, fields)


def cap(value, fields=None, footprint=C_SMD):
    return part("Device", "C", value, footprint, fields)


def build(gnd, v3, v24, v5, psu_en, da1, da2, gndd):
    """Build the isolated DALI supply + limiter + interface.

    Returns dict incl. dali_tx, dali_rx (SYS-domain logic nets).
    """
    viso = Net("DALI_ISO16V")
    viso_rtn = Net("DALI_VISO_RTN")
    fly_sw = Net("DALI_FLY_SW")
    sec = Net("DALI_SEC")
    gate = Net("DALI_LIM_GATE")
    gate_blk = Net("DALI_BLK_GATE")
    trip = Net("DALI_TRIP")
    en = Net("DALI_EN")
    en_pin = Net("DALI_EN_PIN")
    g_en = Net("DALI_ENGATE")
    da_p = Net("DA_P")
    dali_tx = Net("DALI_TX")
    dali_rx = Net("DALI_RX")
    power_flag(viso)

    # --- Isolated flyback: LT8301 + Coilcraft TA7788-ALD (reinforced, 8 mm) ---
    block("dcdc_iso")
    u10 = part("gateway", "LT8301", "LT8301ES5", TSOT23_5,
               src(mpn="LT8301ES5#TRMPBF", mfr="Analog Devices", lcsc="C68269",
                   source="LT8301 Rev. A: 2.7-42 V in, 65 V/1.2 A switch, no-opto flyback, internal "
                          "compensation and soft-start, short-circuit protection"))
    t1 = part("gateway", "TRANSF_TA7788", "TA7788-ALD", XFMR,
              src(mpn="TA7788-ALD", mfr="Coilcraft", hand=True,
                  source="Coilcraft Doc1320: Lp 25uH+-5%, Llk<=0.6uH, "
                         "DCRmax 0.265/0.437/0.235R, ratio 1:1.25:0.75, Isat 1.4 A "
                         "(30% L drop, 25 C), 5000 Vrms 1-min hipot, designed to meet "
                         "REINFORCED insulation 8 mm creepage/clearance, AEC-Q200 G1 "
                         "-40..+125 C, 10x17x6 mm; Mouser 994-TA7788-ALD, "
                         "DigiKey 240-TA7788-ALD-ND"), ref="T1")
    u10["VIN"] += v24
    u10["GND"] += gnd
    u10["SW"] += fly_sw
    t1["2"] += v24           # Pri dot -> +24V
    t1["3"] += fly_sw        # Pri non-dot -> SW
    t1["8"] += viso_rtn      # Sec1 dot -> limiter return (VISO-)
    t1["6"] += sec           # Sec1 non-dot -> rectifier anode
    # Sec2 (7 dot / 5) open; pins 1/4 are NC.
    d_fly = part("Device", "D_Schottky", "SS110", SMA,
                 src(mpn="SS110", mfr="MDD", lcsc="C2482",
                     source="flyback rectifier; 100 V 1 A; Vsec~22 V + ringing << 100 V"))
    d_fly["A"] += sec
    d_fly["K"] += viso

    c_iso = part("Device", "C_Polarized", "100u 25V", C_ELEC_SMD,
                 src(mpn="VEJ101M1ETR-0607", mfr="Lelon", lcsc="C176664",
                     source="flyback output bulk 100 uF 25 V D6.3x7.7; across VISO-RTN so "
                            "EVERY output loop (incl. TX clamp + bulk discharge) passes the "
                            "return-leg current limiter"))
    c_iso[1] += viso
    c_iso[2] += viso_rtn
    c_iso_hf = cap("1u 50V", src(source="flyback output HF decoupling (VISO-RTN)"))
    c_iso_hf[1] += viso
    c_iso_hf[2] += viso_rtn
    r_pre = res("4k7", src(source="minimum preload ~3.5 mA for no-load regulation (VISO-RTN)"))
    r_pre[1] += viso
    r_pre[2] += viso_rtn

    r_fb = res("140k", src(
                           source="LT8301 RFB = 0.8*(17.0 V + VF)/100 uA"))
    r_fb[1] += fly_sw
    r_fb[2] += u10["RFB"]
    r_en = res("10k", src(source="EN/UVLO abs max = VIN; C_EN stays charged when 24 V is unplugged"))
    r_en[1] += en
    r_en[2] += en_pin
    c_vin = cap("100n 50V", src(source="LT8301 VIN bypass at the pin"))
    c_vin[1] += v24
    c_vin[2] += gnd
    for _ in range(2):
        c_in = cap("10u 50V", src(source="flyback 24 V input decoupling"))
        c_in[1] += v24
        c_in[2] += gnd
    c_in_hf = cap("100n 50V", src(source="flyback HF input decoupling"))
    c_in_hf[1] += v24
    c_in_hf[2] += gnd
    u10["EN/UVLO"] += en_pin

    # --- Default-OFF enable chain (GPIO1 active-high enable; see docstring) ---
    block("dali_en")
    builtins.default_circuit.rmv_parts(res("10k"))  # R16 is retired: later resistors keep their numbers
    r_en_pd = res("1M", src(source="EN pull-down: default OFF (leak defined; EN pin is "
                                 "high-impedance; V_inf = 5*1M/1.1M = 4.55 V)"))
    r_en_pd[1] += en
    r_en_pd[2] += gnd
    c_en = cap("22u 25V", src(mpn="CL21A226MAQNNNE", mfr="Samsung", lcsc="C45783",
                              source="EN retry timing: opto dumps EN to ~0 while +VISO is "
                                     "still up; recharge via 180k -> t(1.24 V) = "
                                     "(180k||1M)*22u*ln(3.86/2.62) ~ 1.3 s (2.5 uA pin current); C_EN must stay "
                                     "small enough that the opto fully discharges it before "
                                     "the LED loses its +VISO feed (47u fails: dip ~1.1V, "
                                     "retry ~0.3s)"))
    c_en[1] += en
    c_en[2] += gnd
    r_psu_pd = res("100k", src(source="GPIO1 pull-down: unprogrammed MCU -> supply OFF"))
    r_psu_pd[1] += psu_en
    r_psu_pd[2] += gnd
    q_en1 = part("Transistor_BJT", "BC847", "BC847B", SOT23,
                 src(mpn="BC847B,235", mfr="Nexperia", lcsc="C549472",
                     source="EN level shift: GPIO high -> AO3401A gate low"))
    r_b1 = res("10k", src(source="Q_EN1 base"))
    r_b1[1] += psu_en
    r_b1[2] += q_en1["B"]
    # BC847 symbol pin NAMES match the Nexperia SOT-23 physical pads
    # (1=B, 2=E, 3=C) — E on pad 2 -> GND, C on pad 3 -> DALI_ENGATE.
    q_en1["E"] += gnd
    q_en1["C"] += g_en
    r_gp = res("100k", src(source="AO3401A gate pull-up to +5V (off)"))
    r_gp[1] += v5
    r_gp[2] += g_en
    q_en2 = part("Transistor_FET", "AO3401A", "AO3401A", SOT23,
                 src(mpn="AO3401A", mfr="AOS", lcsc="C15127",
                     source="P-ch 30 V Basic part: drains +5V to EN when GPIO1 high"))
    q_en2["S"] += v5
    q_en2["G"] += g_en
    r_e2 = res("180k", src(source="EN feed R: charges C_EN to 4.24 V; SRC opto discharges "
                                  "through it. Enable ~1.34 s (<1.55 s bus-live gate); "
                                  "retry pause ~1.3 s -> hiccup duty ~0.14 <= 0.15"))
    r_e2[1] += q_en2["D"]
    r_e2[2] += en
    # Firmware fast-off / probe path: when GPIO1 low, g_en -> +5V -> Q_DIS clamps EN to
    # GND in <1 ms, defeating the slow C_EN recharge. Needed for the external-supply
    # detection probe (off-time <=10 ms) and for firmware 80 ms fault shutoff.
    q_dis = part("Transistor_FET", "Q_NMOS_GSD", "2N7002", SOT23,
                 src(mpn="2N7002", mfr="Changjing", lcsc="C8545",
                     source="fast EN discharge: on whenever AO3401A gate is high (supply "
                            "disabled) -> EN hard to GND; off while enabled (g_en~0)"))
    q_dis["G"] += g_en
    q_dis["S"] += gnd
    q_dis["D"] += en

    # --- DALI-side series feed: +VISO -> SS110 -> DA1 ; DA2 -> Q_BLK -> GNDD ---
    block("dali_feed")
    d_ser = part("Device", "D_Schottky", "SS110", SMA,
                 src(mpn="SS110", mfr="MDD", lcsc="C2482",
                     source="series feed to DA1; 100 V blocks external bus either polarity"))
    d_ser["A"] += viso
    d_ser["K"] += da1
    q_blk = part("Transistor_FET", "Q_NMOS_GDS", "AOD444", DPAK,
                 src(mpn="AOD444", mfr="Alpha & Omega", lcsc="C33216",
                     source="DA2 blocking switch: on while +VISO up; blocks external-supply "
                            "return when converter off. D=DA2,S=GNDD; body diode only "
                            "conducts GNDD->DA2 (external negative leg), harmless <10 mA "
                            "path into bridge electronics. 60 V >= 22.5 V bus max"))
    q_blk["D"] += da2
    q_blk["S"] += gndd
    q_blk["G"] += gate_blk
    r_gb = res("47k", src(source="Q_BLK gate pull-up to +VISO"))
    r_gb[1] += viso
    r_gb[2] += gate_blk
    r_gbpd = res("100k", src(source="Q_BLK gate pull-down to GNDD: V_GS ~0 with the "
                                  "converter dead (explicit off state)"))
    r_gbpd[1] += gate_blk
    r_gbpd[2] += gndd
    d_zb = part("Device", "D_Zener", "BZT52C12", D_SOD123,
                src(mpn="BZT52C12", mfr="MDD", lcsc="C173429",
                    source="12 V Q_BLK gate clamp to GNDD (V_GS +/-20 V); gate pulled "
                           "from +VISO only -> OFF when converter off"))
    d_zb["K"] += gate_blk
    d_zb["A"] += gndd

    # --- Return-leg current limiter, all referred to RTN = DALI_VISO_RTN ---
    # Loop direction: converter current returns GNDD -> Q_LIM(D=GNDD,S=LS) -> R_S -> RTN.
    # Drain-to-source current (body diode reverse-biased); ATL431 pinches V_GS so
    # avg V(LS-RTN) = 2.495 V over 2x 30 R -> I_lim = 166 mA.
    block("dali_limiter")
    lim_ref = Net("DALI_LIM_REF")
    for tag in ("A", "B"):
        q_lim = part("Transistor_FET", "Q_NMOS_GDS", "AOD444", DPAK,
                     src(mpn="AOD444", mfr="Alpha & Omega", lcsc="C33216",
                         source="limiter FET in T1 secondary return: every output loop "
                                "(bulk discharge, TX clamp, gear load) passes it. "
                                "D=GNDD S=LIM_Sx; 2x parallel for die area; per-FET 30R "
                                "source degeneration forces sharing across Vth spread "
                                "(DeltaVgs = 30R*DeltaI; verified in ngspice)"))
        q_lim["D"] += gndd
        vs_f = Net(f"DALI_LIM_S{tag}")
        q_lim["S"] += vs_f
        g_lim = Net(f"DALI_LIM_G{tag}")
        q_lim["G"] += g_lim
        r_gs = res("100R", src(source="per-FET gate resistor (oscillation / drive sharing)"))
        r_gs[1] += gate
        r_gs[2] += g_lim
        r_s = res("30R 1%", src(mpn="1210W2F300JT5E", mfr="UNI-ROYAL", lcsc="C620679",
                                source="per-FET source ballast/sense 30R 1% 1210 (500 mW); "
                                       "I_lim = 2*2.495V/30R=166mA typ, 163-170mA incl "
                                       "ATL431-A +-1% + R 1% (lead re-rate 2026-12: "
                                       ">=160mA guaranteed, <=185mA max); P = 0.21 W"),
                  footprint="Resistor_SMD:R_1210_3225Metric")
        r_s[1] += vs_f
        r_s[2] += viso_rtn
        r_ref = res("1k", src(source="REF series R averaging each FET source node: "
                                     "REF = avg(Ia*30, Ib*30) -> Ia+Ib = 2*2.5/30 = 166mA"))
        r_ref[1] += vs_f
        r_ref[2] += lim_ref
    r_g = res("22k", src(source="limiter gate pull-up to +VISO: ON only while converter runs"))
    r_g[1] += viso
    r_g[2] += gate
    r_gpd = res("100k", src(source="limiter gate pull-down to GNDD: V_GS ~0 with the "
                                 "converter dead (explicit off state)"))
    r_gpd[1] += gate
    r_gpd[2] += gndd
    d_zg = part("Device", "D_Zener", "BZT52C12", D_SOD123,
                src(mpn="BZT52C12", mfr="MDD", lcsc="C173429",
                    source="12 V gate clamp to RTN (AOD444 V_GS +/-20 V)"))
    d_zg["K"] += gate
    d_zg["A"] += viso_rtn
    u_lim = part("gateway", "ATL431_DBZ", "ATL431AIDBZR", SOT23,
                 src(mpn="ATL431AIDBZR", mfr="TI", lcsc="C134067",
                     source="2.5 V shunt, VKA<=36 V, IK(min)=35 uA; DBZ pinout 1=K/2=REF/3=A "
                            "(ATL432 has swapped pins 1/2 - do not substitute); I_lim = "
                            "2 x 2.5 V / 30 R = 166 mA"))
    u_lim["K"] += gate
    u_lim["A"] += viso_rtn
    lim_comp = Net("DALI_LIM_COMP")
    u_lim["REF"] += lim_ref
    # Loop compensation K->REF (verified stable in ngspice limiter step response)
    c_comp = cap("10n 50V", src(source="limiter loop compensation K-REF"))
    c_comp[1] += lim_ref
    c_comp[2] += lim_comp
    r_comp = res("4k7", src(source="limiter loop compensation K-REF"))
    r_comp[1] += gate
    r_comp[2] += lim_comp

    # --- Hiccup: TRIP integrates limiter drop V(GNDD-RTN); 1N4148W resets every bus-high ---
    block("dali_hiccup")
    r_t = res("100k", src(source="C_T charge from GNDD while limiting (limiter drop ~13 V)"))
    r_t[1] += gndd
    r_t[2] += trip
    c_t = cap("4u7 25V", src(mpn="CL21B475KAFNNNE", mfr="Samsung", lcsc="C98195",
                             source="hiccup timing 4.7 uF X7R 25V"))
    c_t[1] += trip
    c_t[2] += viso_rtn
    d_rst = part("Device", "D", "1N4148W", D_SOD123,
                 src(mpn="1N4148W", mfr="Semtech", lcsc="C81598",
                     source="TRIP reset: A=TRIP K=GNDD clamps TRIP to ~GNDD+0.7 V every "
                            "bus-high bit -> hiccup fires only on CONTINUOUS limiting"))
    d_rst["A"] += trip
    d_rst["K"] += gndd
    # Second ATL431 compares V(TRIP-RTN) >= ~6.5 V (divider 160k/100k, bleeds 260k on TRIP)
    trip_ref = Net("DALI_TRIP_REF")
    trip_k = Net("DALI_TRIP_K")
    r_div_t = res("47k", src(mpn="0805W8F4702T5E", mfr="UNI-ROYAL", lcsc="C17713",
                             source="TRIP divider top: fires at TRIP = 2.5*147/100 = 3.68 V "
                                    "(t_trip ~0.21 s continuous limiting; hiccup duty "
                                    "<=0.15 with the ~1.3 s retry)"))
    r_div_t[1] += trip
    r_div_t[2] += trip_ref
    r_div_b = res("100k", src(source="TRIP divider bottom (load on C_T accounted in timing)"))
    r_div_b[1] += trip_ref
    r_div_b[2] += viso_rtn
    u_trip = part("gateway", "ATL431_DBZ", "ATL431AIDBZR", SOT23,
                  src(mpn="ATL431AIDBZR", mfr="TI", lcsc="C134067",
                      source="trip comparator: REF=divider(TRIP), K sinks TLP383 LED"))
    u_trip["K"] += trip_k
    u_trip["A"] += viso_rtn
    u_trip["REF"] += trip_ref
    u_src = part("gateway", "TLP383", "TLP383", SO6L,
                 src(mpn="TLP383(D4BLLTL,E", mfr="Toshiba", lcsc="C3002263",
                     source="short-report opto: LED from +VISO via 4k7 (~2.9 mA when "
                            "U_TRIP on); transistor discharges C_EN on SYS side"))
    r_led = res("4k7", src(source="SRC opto LED feed: (16.8-1.2-2)/4k7 ~ 2.9 mA"))
    r_led[1] += viso
    r_led[2] += u_src["A"]
    u_src["K"] += trip_k
    u_src["C"] += en
    u_src["E"] += gnd

    # --- Leakage-spike ZDC clamp across the primary (LT8301 "Snubbers"):
    # zener above the 14.0 V reflected voltage + fast blocking diode.
    # Without it the 0.7 uH leakage spike into ~150 pF Coss can over-stress SW.
    # Appended last so no existing reference designator renumbers.
    d_clz = part("Device", "D_Zener", "SMAJ16A", SMA,
                 src(mpn="SMAJ16A", mfr="Littelfuse", lcsc="C74561",
                     source="primary ZDC clamp zener: 17.8-19.7 V, 400 W; holds SW "
                            "below 65 V, also while D1 clamps a 7.5 A surge at 39.6 V"), ref="D_CLAMP")
    d_cld = part("Device", "D", "US1JW", D_SOD123,
                 src(mpn="US1JW", mfr="Shandong Jingdao", lcsc="C169407",
                     source="ZDC blocking diode: 600 V 1 A 75 ns, SOD-123FL; blocks +24V "
                            "rail through the zener during on-time"), ref="D_CLS")
    d_clz["K"] += fly_sw
    d_clz["A"] += d_cld["A"]
    d_cld["K"] += v24

    # --- Shared bridge/TX/RX interface ---
    block("dali_terminal")
    nets = {"da1": da1, "da2": da2, "gndd": gndd, "viso": viso, "en": en}
    iface = dali.build_interface(gnd, v3, gndd, da1, da2, da_p, dali_tx, dali_rx)
    return {**nets, **iface}


NET_CLASSES = {
    "SELV-SYS": ["GND", "+5V", "+3V3", "+24V", "DALI_PSU_EN", "DALI_EN", "DALI_ENGATE",
                 "KNX_TXD_ISO", "KNX_RXD_ISO", "KNX_SAVEB", "DALI_TX", "DALI_RX", "Net-*"],
    "DALI": ["GNDD", "DA1", "DA2", "DA_P", "DALI_ISO16V", "DALI_VISO_RTN", "DALI_SEC",
             "DALI_SENSE", "DALI_LIM_GATE", "DALI_LIM_GA", "DALI_LIM_GB", "DALI_LIM_SA", "DALI_LIM_SB",
             "DALI_LIM_REF", "DALI_LIM_COMP", "DALI_BLK_GATE", "DALI_TRIP", "DALI_TRIP_REF",
             "DALI_TRIP_K", "DALI_BOOT", "DALI_GATE_SW", "RX_LIM_IN"],
}
