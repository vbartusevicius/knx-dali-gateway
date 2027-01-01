"""V3 SYS domain: 24 V DC input protection + SCT2601 5 V / 600 mA buck.

Input 18-32 V (24 V supply or 30 V KNX auxiliary output) on J2 pins 2 (+24 V) / 1 (0 V):
  VIN_RAW -> F1 PTC 1.1 A/33 V -> D2 SS36 reverse block -> +24V bus
  D1 SMCJ30A TVS: V_BR 33.3-36.8 V, V_C 48.4 V @ 31 A, so at most 39.6 V at
  7.5 A and 42 V at 13.9 A (10/1000 us pulse, 25 C); that stays within the abs max of every
  downstream part (LT8301 42 V, SS36 60 V, SCT2601 65 V).
+24V feeds the SCT2601 buck AND the DALI flyback primary (dali_psu).
The ESP32/XIAO is powered ONLY from this rail (no KNX-derived power).

SCT2601TVBR (TSOT-23-6, same pinout as SCT2400): 4.5-60 V in (65 V abs max),
600 mA, 700 kHz, 80 ns min on-time. At 32 V in / 5 V out / 700 kHz the
required on-time is ~223 ns — comfortably above the 80 ns limit.
FB divider 150k/27k -> VOUT = 0.765 * (1 + 150/27) = 5.015 V.
"""

from common import block, part, power_flag, src
from skidl import Net

R_SMD = "Resistor_SMD:R_0805_2012Metric"
C_SMD = "Capacitor_SMD:C_0805_2012Metric"
SMA = "Diode_SMD:D_SMA"
SMC = "Diode_SMD:D_SMC"
FUSE_1812 = "Fuse:Fuse_1812_4532Metric"
TSOT23_6 = "Package_TO_SOT_SMD:TSOT-23-6"


def res(value, fields=None, footprint=R_SMD):
    return part("Device", "R", value, footprint, fields)


def cap(value, fields=None, footprint=C_SMD):
    return part("Device", "C", value, footprint, fields)


def build(gnd):
    """Returns {'v24': +24 V bus net, 'v5': +5 V rail}."""
    vin_raw = Net("VIN_RAW")
    vin_fused = Net("VIN_FUSED")
    v24 = Net("+24V")
    v5 = Net("+5V")
    sw = Net("BUCK5_SW")

    block("pwr_in")
    f1 = part("Device", "Polyfuse", "1.1A", FUSE_1812,
              src(mpn="1812L110/33MR", mfr="Littelfuse", lcsc="C142747",
                  source="24 V input PTC: 1.1 A hold / 2.2 A trip, 33 V, 1812"),
              ref="F1")
    f1[1] += vin_raw
    f1[2] += vin_fused

    d_rev = part("Device", "D_Schottky", "SS36", SMA,
                 src(mpn="SS36", mfr="MDD", lcsc="C16015",
                     source="reverse-polarity block; 60 V 3 A; TVS clamps below 42 V"),
                 ref="D2")
    d_rev["A"] += vin_fused
    d_rev["K"] += v24
    power_flag(v24)

    d_tvs = part("Device", "D_Zener", "SMCJ30A", SMC,
                 src(mpn="SMCJ30A", mfr="Littelfuse", lcsc="C224048",
                     source="input TVS: V_BR min 33.3 V > 32 V; 1500 W holds 42 V (LT8301 VIN abs max) up to 13.9 A"),
                 ref="D1")
    d_tvs["A"] += gnd
    d_tvs["K"] += v24

    # --- 24 V -> 5 V / 600 mA buck (SCT2601TVBR) ---
    block("buck5v")
    u2 = part("gateway", "SCT2601", "SCT2601TVBR", TSOT23_6,
              src(mpn="SCT2601TVBR", mfr="SCT", lcsc="C2931912",
                  source="SCT2601: 4.5-60 V in (65 V abs max), 600 mA, 700 kHz, 80 ns min on-time"))
    u2["VIN"] += v24
    u2["GND"] += gnd

    # UVLO divider 100k/20k -> on at ~7.3 V (input spec 18-32 V always enables)
    r_en_top = res("100k", src(source="SCT2601 EN UVLO top"))
    r_en_top[1] += v24
    r_en_top[2] += u2["EN"]
    r_en_bot = res("20k", src(source="SCT2601 EN UVLO bottom"))
    r_en_bot[1] += u2["EN"]
    r_en_bot[2] += gnd

    c_bst = cap("100n 50V", src(source="SCT2601 BST bootstrap"))
    c_bst[1] += u2["BST"]
    c_bst[2] += sw
    sw += u2["SW"]

    d_catch = part("Device", "D_Schottky", "SS36", SMA,
                   src(mpn="SS36", mfr="MDD", lcsc="C16015",
                       source="SCT2601 external catch diode (>= 60 V)"),
                   ref="D9")
    d_catch["A"] += gnd
    d_catch["K"] += sw

    l2 = part("Device", "L", "22uH", "Inductor_SMD:L_Sunlord_SWPA4020S",
              src(mpn="FNR4020S220MT", mfr="Changjiang Microelectronics", lcsc="C167838",
                  source="SCT2601 table 2: 22 uH for 5 V out; 1.1 A Isat / 0.87 A Irms, 4x4x2 mm shielded"),
              ref="L2")
    l2[1] += sw
    l2[2] += v5
    power_flag(v5)

    # FB divider: VOUT = 0.765 V * (1 + 150k/27k) = 5.015 V
    r_fb_top = res("150k", src(source="SCT2601 FB top: 5.015 V"))
    r_fb_top[1] += v5
    r_fb_top[2] += u2["FB"]
    r_fb_bot = res("27k", src(source="SCT2601 FB bottom"))
    r_fb_bot[1] += u2["FB"]
    r_fb_bot[2] += gnd

    for _ in range(2):
        c_in = cap("10u 50V", src(source="SCT2601 24 V input decoupling"))
        c_in[1] += v24
        c_in[2] += gnd
    c_in_hf = cap("100n 50V", src(source="SCT2601 HF input decoupling"))
    c_in_hf[1] += v24
    c_in_hf[2] += gnd

    for val in ("22u 25V", "22u 25V", "100n 50V"):
        c_out = cap(val, src(source="SCT2601 5 V output decoupling"))
        c_out[1] += v5
        c_out[2] += gnd

    return {"v24": v24, "v5": v5, "vin_raw": vin_raw, "gnd": gnd}


NET_CLASSES = {
    "SELV-SYS": ["GND", "+24V", "+5V", "VIN_RAW", "VIN_FUSED", "BUCK5_SW", "Net-*"],
}
