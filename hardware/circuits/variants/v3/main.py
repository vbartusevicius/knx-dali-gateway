"""V3 main board — redesigned power architecture (see hardware/docs/v3-power-redesign.md).

Three power domains:
  SYS  (GND):   24 V in J3.5/4 -> PTC + SS36 + SMAJ33A -> +24V bus ->
                SCT2601 buck -> +5V -> XIAO; LM5180 flyback primary.
  KNX  (GNDK):  NCN5130 + bus parts + isolator side 1, powered ONLY by the
                KNX bus. UART crosses ISO7721; SAVEB crosses a TLP383.
  DALI (GNDD):  isolated flyback secondary (~16.8 V) -> SS110 -> DA1;
                DA2 <- AOD444 limiter/switch; bridge + TX/RX optos unchanged.

Removed vs previous v3: U9 TMR2411, U2 KNX buck, D11, Q9/Q10, U10, J2 AUX
terminal, JP1, REM3 U3 + its CTRL opto. J3 is now a single 5-pole 5.08 mm
screw terminal: 1=DA2 2=DA1 3=NC(copper-free) 4=0V 5=+24V — mirrored in the
2026-12-26 placement so the front reads +24V 0V - DA1 DA2 left to right;
pin 2 to pin 4 pad centres 10.16 mm, copper gap ~7.8 mm >= 5.5 mm reinforced.

DALI_PSU_EN (GPIO1): active-HIGH enable; hi-Z/unprogrammed = supply OFF
(opposite polarity of the old DALI_SUPPLY_OFF; firmware doc updated).
"""

from builtins import NC

from blocks import dali_psu, knx_iso, mcu_xiao, sys24
from common import block, part, power, power_flag, src
from skidl import Net

FPC_8P = "gateway_fp:FPC_Kinghelm_KH-FPC0.5-H1.2SMT-8P"
TERM_5P = "gateway_fp:TerminalBlock_Kefa_KF127S-5.08-5P"
UI_LINK = ("+3V3", "GND", "BTN_LADDER", "LED_DATA", "+5V", "I2C_SDA", "I2C_SCL", "GND")


def ffc(value, ref, source):
    return part("Connector", "Conn_01x08_Socket", value, FPC_8P,
                src(mpn="KH-FPC0.5-H1.2SMT-8P-QCHF", mfr="Kinghelm", lcsc="C48532769", source=source), ref=ref)


def wire(conn, names, nets):
    for pin, name in enumerate(names, start=1):
        conn[pin] += NC if name is None else nets[name]


def build():
    gnd = power("GND")          # SYS domain ground
    gndk = Net("GNDK")          # KNX-domain ground (no stock power symbol -> PWR_FLAG)
    power_flag(gndk)
    gndd = power("GNDD")        # DALI-domain ground
    v3 = power("+3V3")          # SYS 3.3 V (XIAO LDO output)
    psu_en = Net("DALI_PSU_EN") # GPIO1, active-high enable, default OFF

    # --- SYS: 24 V protection + 5 V buck ---
    sys_nets = sys24.build(gnd)
    v24, v5 = sys_nets["v24"], sys_nets["v5"]

    # --- KNX domain + UART/SAVEB isolation ---
    iso = knx_iso.build(gndk, gnd, v3, smd_storage=True)

    # --- Single 5-pole terminal J3: DA, DA, NC(copper-free), 0V, +24V ---
    block("terminal")
    da1 = Net("DA1")
    da2 = Net("DA2")
    j3 = part("Connector", "Screw_Terminal_01x05", "PWR+DALI", TERM_5P,
              src(mpn="KF127S-5.08-5P", mfr="Cixi Kefa Elec", lcsc="C2974927", hand=True,
                  source="5-pole 5.08 mm THT screw terminal; pole3 NC copper-free; "
                         "pin2-pin4 centres 10.16 mm -> ~7.8 mm copper gap >= 5.5 mm"),
              ref="J3")
    j3[1] += da2
    j3[2] += da1
    j3[3] += NC              # copper-free NC pole (NPTH hole only)
    j3[4] += gnd
    j3[5] += sys_nets["vin_raw"]
    power_flag(da1)
    power_flag(da2)
    power_flag(gndd)

    # --- Isolated DALI supply + limiter + bridge/TX/RX ---
    dali_nets = dali_psu.build(gnd, v3, v24, v5, psu_en, da1, da2, gndd)
    dali_tx, dali_rx = dali_nets["dali_tx"], dali_nets["dali_rx"]

    # --- MCU (5 V from SYS buck; DALI_PSU_EN on GPIO1, active high) ---
    ui = mcu_xiao.build(gnd, v3, v5, iso["knx_txd_sys"], iso["knx_rxd_sys"],
                        dali_tx, dali_rx, iso["saveb_sys"], dali_supply_off=psu_en)

    nets = {"BTN_LADDER": ui["btn_ladder"], "LED_DATA": ui["led_prog"], "I2C_SDA": ui["sda"], "I2C_SCL": ui["scl"],
            "+5V": v5, "+3V3": v3, "GND": gnd}
    block("int_ui")
    wire(ffc("UI board", "J4", "8-pin 0.5 mm FFC to the UI board J1"), UI_LINK, nets)


NET_CLASSES = {
    "SELV-SYS": ["GND", "+3V3", "+5V", "+5V_XIAO", "+24V", "VIN_RAW", "VIN_FUSED", "BUCK5_SW",
                 "BTN_LADDER", "LED_DATA", "I2C_SDA", "I2C_SCL", "DALI_PSU_EN",
                 "DALI_EN", "DALI_ENGATE", "KNX_TXD_SYS", "KNX_RXD_SYS", "KNX_SAVEB",
                 "DALI_TX", "DALI_RX", "Net-*"],
    "SELV-KNX": ["GNDK", "+3V3_TRX", "KNX_TXD", "KNX_RXD", "NCN_SAVEB",
                 "VFILT", "CCP", "CAV", "CEQ1", "CEQ2", "VSW1", "DC1_MON", "XTAL1", "XTAL2",
                 "TX0", "FANIN", "SW"],
    "KNX-Power": ["KNX_P", "KNX_P_PROT", "VFILT"],
    "DALI": ["GNDD", "DA1", "DA2", "DA_P", "DALI_ISO16V", "DALI_SEC", "DALI_FLY_SW",
             "DALI_LIM_GATE", "DALI_LIM_SA", "DALI_LIM_SB", "DALI_TRIP", "DALI_SENSE", "DALI_BOOT",
             "DALI_GATE", "DALI_GATE_SW", "RX_LIM_IN"],
}
