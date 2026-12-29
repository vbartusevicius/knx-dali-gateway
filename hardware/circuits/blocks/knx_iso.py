"""V3 KNX domain: NCN5130 powered ONLY from the KNX bus (no 5 V buck, no
AUX mux) + digital-isolated UART to the SYS domain + SAVEB -> BUS_OK opto.

Domain split:
  KNX side (GNDK): NCN5130, bus protection, VFILT storage, +3V3_TRX (the
    NCN5130's own DC1 3.3 V regulator also powers isolator side 1).
  SYS side (GND):  XIAO, 24 V buck — powered only when 24 V is present.

UART isolation: TI ISO7721DR (SOIC-8 D package, 3000 Vrms, default-HIGH).
  Ch B forward: INB(3) <- NCN SDO/TXD      -> OUTB(6) -> MCU D7 (KNX_TXD_SYS)
  Ch A reverse: INA(7) <- MCU D6 (KNX_RXD_SYS) -> OUTA(2) -> 1k -> NCN SDI/RXD
  Default-high fail-safe on both channels: whichever side loses power, both
  UART ends idle HIGH — no false KNX transmit, no garbage MCU RX byte
  (datasheet truth table: unpowered input side -> preset-high output).

SAVEB path (open-collector NCN pin, KNX side): 3V3_TRX -> 680R -> LED ->
SAVEB. TLP383 transistor on the SYS side pulls KNX_SAVEB low while the NCN
asserts save mode — same polarity as the old direct connection, so firmware
semantics on D9/GPIO20 are unchanged.

The old SCT2400 KNX-side 5 V buck (U2 + L/D/C) is deleted in v3: +5V comes
exclusively from the 24 V SYS buck (sys24.py).
"""

from common import block, part, src
from skidl import Net

from blocks import knx

R_SMD = "Resistor_SMD:R_0805_2012Metric"
C_SMD = "Capacitor_SMD:C_0805_2012Metric"
SOT23_6 = "Package_TO_SOT_SMD:TSOT-23-6"
SOIC8 = "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"
SO6L = "Package_SO:SO-6L_10x3.84mm_P1.27mm"


def res(value, fields=None, footprint=R_SMD):
    return part("Device", "R", value, footprint, fields)


def cap(value, fields=None, footprint=C_SMD):
    return part("Device", "C", value, footprint, fields)


def build(gndk, gnd, v3, *, smd_storage=True):
    """gndk: KNX-domain ground; gnd/v3: SYS-domain ground and 3.3 V.
    Returns dict of SYS-domain nets knx_txd_sys, knx_rxd_sys, saveb_sys.
    """
    knx_nets = knx.build(gndk, smd_storage=smd_storage, thermal_vias=False,
                         compact_bus_caps=True, buck=False, v5_name=None)
    knx_txd = knx_nets["knx_txd"]   # NCN SDO/TXD output, GNDK domain
    knx_rxd = knx_nets["knx_rxd"]   # NCN SDI/RXD input,  GNDK domain
    saveb = knx_nets["saveb"]       # NCN SAVEB open-collector, GNDK domain
    v3t = knx_nets["v3t"]           # +3V3_TRX net object from knx.build (same-name Nets split!)

    knx_txd_sys = Net("KNX_TXD_SYS")
    knx_rxd_sys = Net("KNX_RXD_SYS")
    saveb_sys = Net("KNX_SAVEB")

    block("knx_iso")
    u11 = part("gateway", "ISO7721", "ISO7721DR", SOIC8,
               src(mpn="ISO7721DR", mfr="TI", lcsc="C366164",
                   source="TI ISO7721: 2-ch digital isolator 1 fwd + 1 rev, SOIC-8 D, "
                          "3000 Vrms (D package; DW = 5000 Vrms), 100 Mbps, 100 kV/us CMTI, "
                          "default-HIGH fail-safe — functional KNX|SYS barrier, not safety "
                          "reinforced; LCSC C366164 (alt ADuM1201ARZ C529163)"))
    u11["VCC1"] += v3t
    u11["GND1"] += gndk
    u11["INB"] += knx_txd
    u11["OUTA"] += knx_rxd        # through the existing 1k into NCN SDI/RXD
    u11["GND2"] += gnd
    u11["VCC2"] += v3
    u11["INA"] += knx_rxd_sys
    u11["OUTB"] += knx_txd_sys
    for net_, net_name in ((v3t, "side-1"), (v3, "side-2")):
        c = cap("100n 50V", src(source=f"ISO7721 {net_name} supply decoupling"))
        c[1] += net_
        c[2] += gndk if net_ is v3t else gnd

    block("knx_saveb_iso")
    u14 = part("gateway", "TLP383", "TLP383", SO6L,
               src(mpn="TLP383(D4BLLTL,E", mfr="Toshiba", lcsc="C3002263",
                   source="SAVEB -> KNX_SAVEB: LED on while NCN asserts save (low)"))
    r_led = res("680R", src(source="opto LED from 3V3_TRX: (3.3-1.2)/680R = 3.1 mA; NCN5130 SAVEB sinks 4 mA"))
    r_led[1] += v3t
    r_led[2] += u14["A"]
    u14["K"] += saveb
    u14["C"] += saveb_sys
    u14["E"] += gnd
    r_pu = res("4k7", src(source="KNX_SAVEB pull-up on SYS side"))
    r_pu[1] += v3
    r_pu[2] += saveb_sys
    r_pd_txd = res("10k", src(source="MCU-off defined state: KNX_RXD_SYS low? no - UART idles high; "
                                     "pull-down only guards against float input to ISO7721 INA"))
    r_pd_txd[1] += knx_rxd_sys
    r_pd_txd[2] += gnd

    return {"knx_txd_sys": knx_txd_sys, "knx_rxd_sys": knx_rxd_sys,
            "saveb_sys": saveb_sys, **knx_nets}


NET_CLASSES = {
    "SELV-KNX": ["GNDK", "+3V3_TRX", "KNX_P", "KNX_P_PROT", "KNX_TXD", "KNX_RXD",
                 "NCN_SAVEB", "VFILT", "CCP", "CAV", "CEQ1", "CEQ2", "VSW1",
                 "DC1_MON", "Net-*"],
    "KNX-Power": ["KNX_P", "KNX_P_PROT", "VFILT"],
    "SELV-SYS": ["KNX_TXD_SYS", "KNX_RXD_SYS", "KNX_SAVEB"],
}
