"""MCU block: Seeed XIAO ESP32C6 on 2x7 female 2.54mm headers, powered
from the core 5 V rail via a TI LM66100 ideal diode so a USB-powered XIAO
cannot back-feed the core rail.

XIAO ESP32C6 pinout (Seeed wiki, verified against schematic v1.0):
  Edge header (2x7, 2.54mm pitch, 15.24mm row spacing), counter-clockwise:
    1=D0/GPIO0   2=D1/GPIO1    3=D2/GPIO2    4=D3/GPIO21
    5=D4/GPIO22  6=D5/GPIO23   7=D6/GPIO16   8=D7/GPIO17
    9=D8/GPIO19  10=D9/GPIO20  11=D10/GPIO18 12=3V3
    13=GND       14=5V
  EN/CHIP_PU is not on the castellated header (bottom pad only) and
  cannot be reached through female headers — pad 15 removed.

Power path: +5V core rail (AUX converter or KNX buck) -> LM66100 -> XIAO 5V pin.
XIAO's onboard regulator produces +3V3 from 5V; the XIAO 3V3 pin
outputs +3V3 for our low-power logic (optos, LEDs, OLED, pull-ups).

Pin map (XIAO GPIO -> function):
  D0/GPIO0   = LED_DATA (addressable RGB LED chain on the UI board)
  D1/GPIO1   = spare (its cable wire now carries +5V to the UI board LEDs)
  D2/GPIO2   = ADC ladder (PROG + RESET buttons, on UI board)
  D3/GPIO21  = NC (unconnected spare GPIO)
  D4/GPIO22  = I2C SDA (OLED, on UI board)
  D5/GPIO23  = I2C SCL (OLED, on UI board)
  D6/GPIO16  = KNX UART TX (MCU -> NCN5130 SDI/RXD)
  D7/GPIO17  = KNX UART RX (NCN5130 SDO/TXD -> MCU)
  D8/GPIO19  = DALI RX
  D9/GPIO20  = NCN SAVEB
  D10/GPIO18 = DALI TX
  EN/CHIP_PU = not wired (bottom pad, unreachable via headers)
  NCN RESETB = NC (internal pull-up; SAVEB on D9 is sufficient)
  UI RESET   = firmware reboot (config kept); hard reset via XIAO button
               or power cycle
"""

from builtins import NC

from common import block, part, src
from product_spec import load_spec
from skidl import Net

R_SMD = "Resistor_SMD:R_0805_2012Metric"   # hand-solderable size (user, 2026-11-11)
C_SMD = "Capacitor_SMD:C_0805_2012Metric"
SC70_6 = "Package_TO_SOT_SMD:SOT-363_SC-70-6"
XIAO_FP = "gateway_fp:XIAO_ESP32C6_Header"

MCU_PINS = {
    "led_data": {"pin": "D0/GPIO0", "net": "LED_DATA", "note": "RMT, WS2812B-MINI-V6 chain via 5 V buffer on UI"},
    "dali_supply_off": {"pin": "D1/GPIO1", "net": "DALI_SUPPLY_OFF",
                        "note": "high switches the isolated DALI supply off via the CTRL optocoupler"},
    "button_ladder": {"pin": "D2/GPIO2", "net": "BTN_LADDER",
                      "note": "ADC ladder: PRG/RST + FUNC on UI board"},
    "i2c_sda": {"pin": "D4/GPIO22", "net": "I2C_SDA",
                "note": "OLED on UI board"},
    "i2c_scl": {"pin": "D5/GPIO23", "net": "I2C_SCL",
                "note": "OLED on UI board"},
    "knx_uart_tx": {"pin": "D6/GPIO16", "net": "KNX_RXD",
                    "note": "MCU TX -> NCN5130 SDI/RXD"},
    "knx_uart_rx": {"pin": "D7/GPIO17", "net": "KNX_TXD",
                    "note": "NCN5130 SDO/TXD -> MCU RX"},
    "dali_rx": {"pin": "D8/GPIO19", "net": "DALI_RX",
               "note": "RX optocoupler -> RMT RX"},
    "ncn_saveb": {"pin": "D9/GPIO20", "net": "NCN_SAVEB",
                  "note": "NCN5130 SAVEB (open-collector)"},
    "dali_tx": {"pin": "D10/GPIO18", "net": "DALI_TX",
                "note": "RMT TX -> TX optocoupler"},
}

# v3: UART + SAVEB go through the ISO7721/opto isolation boundary (nets have
# _SYS suffix on the MCU side) and D1 is an ACTIVE-HIGH DALI supply enable
# (hardware default OFF via R25 pull-down — firmware must drive it high).
MCU_PINS_V3 = dict(MCU_PINS)
MCU_PINS_V3.update({
    "dali_supply_off": {"pin": "D1/GPIO1", "net": "DALI_PSU_EN",
                        "note": "active-HIGH enable: drive high to power the DALI rail (default off, opposite polarity of v2 DALI_SUPPLY_OFF)"},
    "knx_uart_tx": {"pin": "D6/GPIO16", "net": "KNX_RXD_SYS",
                    "note": "MCU TX -> ISO7721 ch.A -> 1k -> NCN5130 SDI/RXD"},
    "knx_uart_rx": {"pin": "D7/GPIO17", "net": "KNX_TXD_SYS",
                    "note": "NCN5130 SDO/TXD -> ISO7721 ch.B -> MCU RX"},
    "ncn_saveb": {"pin": "D9/GPIO20", "net": "KNX_SAVEB",
                  "note": "NCN5130 SAVEB via TLP383 (same polarity: low = save request)"},
})


SPEC = load_spec()
XIAO_SOCKETS = {"v2": "8.5 mm tall (PM2.54-1x7PZZ-H8.5, LCSC C54876729)",
                "v3": "5.0 mm tall (CST 1165SDIG-07, LCSC C2886701, or E-Tec BB1-107-S500-55)"}


def res(value, fields=None, footprint=R_SMD):
    return part("Device", "R", value, footprint, fields)


def cap(value, fields=None, footprint=C_SMD):
    return part("Device", "C", value, footprint, fields)


def build(gnd, v3, v5_knx, knx_txd, knx_rxd, dali_tx, dali_rx, saveb, dali_supply_off=None):
    """Build the MCU block.

    Args:
        gnd: KNX-domain ground
        v5_knx: +5V core rail (AUX converter ORed with the KNX buck)
        knx_txd, knx_rxd: NCN5130 UART signals
        dali_tx, dali_rx: DALI logic signals
        saveb: NCN5130 SAVEB signal
        dali_supply_off: optional D1/GPIO1 output wired to the DALI supply
            enable net. v3: net DALI_PSU_EN is ACTIVE-HIGH enable
            (low/hi-Z = supply OFF); firmware must drive HIGH to power DALI.

    Returns dict of UI-board signals: btn_ladder, led_prog (LED_DATA),
        led_dali, sda, scl, v3 (XIAO 3V3 output for logic)
    """
    v5 = Net("+5V_XIAO")
    btn_ladder = Net("BTN_LADDER")
    sda = Net("I2C_SDA")
    scl = Net("I2C_SCL")
    led_prog = Net("LED_DATA")

    # CE on VOUT enables the LM66100's always-on reverse current blocking
    # (datasheet 8.3.2); with CE on GND it is a plain switch and USB VBUS on
    # the XIAO 5V pin would back-feed the core rail and the KNX buck.
    block("mcu_power")
    d_ideal = part("Power_Management", "LM66100DCK", "LM66100", SC70_6,
                   src(mpn="LM66100DCKR", mfr="TI", lcsc="C2869734",
                       source="TI LM66100 datasheet; SC70-6; CE on VOUT for reverse current blocking, ST NC"))
    d_ideal["VIN"] += v5_knx
    d_ideal["~{CE}"] += v5
    d_ideal["GND"] += gnd
    d_ideal["VOUT"] += v5
    d_ideal["ST"] += NC
    c_v5 = cap("10u 25V", src(source="XIAO 5V decoupling"))
    c_v5[1] += v5
    c_v5[2] += gnd

    # --- XIAO ESP32C6 on female headers (counter-clockwise pin map) ---
    block("mcu")
    u1 = part("gateway", "XIAO_ESP32C6", "XIAO ESP32C6", XIAO_FP,
              src(mpn="102010636", mfr="Seeed Studio", hand=True, footprint_ref="C9900124963",
                  source="XIAO ESP32C6 Pre-Soldered (pin headers fitted; the bare 113991254 ships without); "
                         f"plugs into 2x 1x7 female headers, {XIAO_SOCKETS[SPEC['active_variant']]}"))
    u1["1"] += led_prog        # D0/GPIO0
    if dali_supply_off is not None:
        u1["2"] += dali_supply_off  # D1/GPIO1
    u1["3"] += btn_ladder      # D2/GPIO2 (ADC)
    u1["4"] += NC              # D3/GPIO21 (spare, unconnected)
    u1["5"] += sda             # D4/GPIO22
    u1["6"] += scl             # D5/GPIO23
    u1["7"] += knx_rxd         # D6/GPIO16 — MCU TX -> NCN5130
    u1["8"] += knx_txd         # D7/GPIO17 — NCN5130 -> MCU RX
    u1["9"] += dali_rx         # D8/GPIO19
    u1["10"] += saveb          # D9/GPIO20
    u1["11"] += dali_tx        # D10/GPIO18
    u1["12"] += v3             # 3V3 — XIAO onboard regulator OUTPUT
    u1["13"] += gnd            # GND
    u1["14"] += v5             # 5V — fed via LM66100 from the core rail

    # I2C pull-ups (on main board, near XIAO)
    for net_ in (sda, scl):
        r = res("4k7", src(source="I2C pull-up"))
        r[1] += v3
        r[2] += net_

    return {"v3": v3, "btn_ladder": btn_ladder,
            "led_prog": led_prog,
            "sda": sda, "scl": scl}


NET_CLASSES = {
    "SELV-KNX": ["GND", "+3V3", "+5V_XIAO", "BTN_LADDER", "LED_DATA",
                 "I2C_SDA", "I2C_SCL", "KNX_TXD",
                 "KNX_RXD", "DALI_TX", "DALI_RX", "NCN_SAVEB", "DALI_SUPPLY_OFF", "Net-*"],
}
