"""Coloured multi-part 3D STEP models for project parts KiCad ships no 3D model for.

The STEP files next to this script are library assets referenced by
hardware/scripts/layout.py; rerun after changing a body size (`cad` container):

    python3 hardware/circuits/lib/gateway_3d/generate.py
"""

from pathlib import Path

import cadquery as cq

OUT_DIR = Path(__file__).resolve().parent

C_CHARCOAL = cq.Color(0.11, 0.11, 0.13)
C_LABEL = cq.Color(0.22, 0.22, 0.25)
C_BLACK = cq.Color(0.06, 0.06, 0.08)
C_SILVER = cq.Color(0.46, 0.48, 0.52)
C_ALU = cq.Color(0.56, 0.58, 0.62)
C_SHIELD = cq.Color(0.50, 0.51, 0.54)
C_GOLD = cq.Color(0.75, 0.60, 0.18)
C_BLACK_PCB = cq.Color(0.025, 0.025, 0.03)
C_GREEN_TERM = cq.Color(0.08, 0.46, 0.20)
C_GREEN_FUSE = cq.Color(0.08, 0.30, 0.15)
C_ORANGE = cq.Color(0.88, 0.36, 0.06)
C_IVORY = cq.Color(0.76, 0.74, 0.68)
C_WHITE = cq.Color(0.82, 0.82, 0.84)
C_LED_LENS = cq.Color(0.68, 0.72, 0.65)


def _export_asm(name: str, parts: list[tuple[cq.Workplane, cq.Color]]) -> Path:
    asm = cq.Assembly()
    for idx, (solid, color) in enumerate(parts):
        asm.add(solid, name=f"p{idx}", color=color)
    step_path = OUT_DIR / f"{name}.step"
    asm.save(str(step_path), exportType="STEP")
    print(f"  {name} -> {step_path.name}")
    return step_path


def make_xiao(socket_height: float):
    """XIAO ESP32C6 on its pin header and sockets; z = 0 is the underside of its board.

    Board 1.2 thick, shield 2.1 and 4.5 overall are caliper measurements
    (github.com/saudadez21/seeed-xiao-esp32c6-cad); the USB-C receptacle is the
    8.9 x 7.3 x 3.2 MTCONN UBF31-0171 of Seeed's own KiCad project."""
    header = 2.5
    pcb, overall, overhang = 1.2, 4.5, 1.37
    w, d = 17.8, 21.0
    shield_w, shield_d, shield_h, shield_y = 10.5, 12.65, 2.1, -3.0
    pin_y = [2.54 * k for k in range(-3, 4)]

    def block(x, y, z, cx, cy, z0):
        return cq.Workplane("XY").box(x, y, z, centered=(True, True, False)).translate((cx, cy, z0))

    def merged(solids):
        return cq.Workplane("XY").newObject([cq.Compound.makeCompound([s.val() for s in solids])])

    board = block(w, d, pcb, 0, 0, 0).edges("|Z").fillet(1.8)
    pads = [block(2.0, 1.7, 0.04, side * (w / 2 - 1.0), y, z)
            for side in (-1, 1) for y in pin_y for z in (-0.04, pcb)]
    edges = [block(0.04, 1.7, pcb, side * (w / 2 + 0.02), y, 0) for side in (-1, 1) for y in pin_y]
    shield = block(shield_w, shield_d, shield_h, 0, shield_y, pcb).faces(">Z").edges().fillet(0.3)

    shell_w, shell_d, shell_h = 8.9, 7.3, overall - pcb
    front = d / 2 + overhang
    usb = (block(shell_w, shell_d, shell_h, 0, front - shell_d / 2, pcb).edges("|Y").fillet(1.2)
           .cut(block(shell_w - 0.6, 6.2, shell_h - 0.6, 0, front - 3.1, pcb + 0.3).edges("|Y").fillet(0.9)))
    tongue = block(6.7, 4.5, 0.7, 0, front - 0.8 - 2.25 - 0.6, pcb + shell_h / 2 - 0.35)
    buttons = [block(2.0, 2.6, 0.6, x, 7.6, pcb) for x in (-6.0, 6.0)]
    plungers = [block(0.9, 1.2, 0.25, x, 7.6, pcb + 0.6) for x in (-6.0, 6.0)]
    antenna = block(7.0, 1.6, 0.03, 0, -d / 2 + 0.7 + 0.1, pcb)

    strip = header + socket_height
    plastic = [block(2.5, 17.8, z, x, 0, z0) for x in (-7.62, 7.62)
               for z, z0 in ((header - 0.05, -header + 0.05), (socket_height, -strip))]
    pins = [block(0.64, 0.64, pcb + 0.8, x, y, 0) for x in (-7.62, 7.62) for y in pin_y]
    parts = [(board, C_BLACK_PCB), (merged([*pads, *edges, *pins, antenna]), C_GOLD),
             (merged([shield, *plungers]), C_SHIELD), (usb, C_ALU),
             (merged([tongue, *plastic, *buttons]), C_BLACK)]
    _export_asm(f"XIAO_ESP32C6_H{socket_height}", parts)


def make_oled_header():
    """The v2 OLED module's own 1x4 header: plastic under the module, pins back through the UI board.
    z = 0 is the board's front face; lengths as front_ui.oled in product/spec.yaml."""
    module_back, module_board, plastic, tail, solder = 3.13, 1.0, 2.5, 6.0, 0.5
    bottom = module_back - plastic
    pin = bottom - tail, module_back + module_board + solder
    body = cq.Workplane("XY").box(2.54, 10.16, plastic, centered=(True, True, False)).translate((0, 0, bottom))
    pins = (cq.Workplane("XY", origin=(0, 0, pin[0])).pushPoints([(0, 2.54 * k - 3.81) for k in range(4)])
            .rect(0.64, 0.64).extrude(pin[1] - pin[0]))
    _export_asm("OLED_WEA012864D_Header_1x04", [(body.cut(pins), C_BLACK), (pins, C_GOLD)])


def make_rem3():
    # Vertical DIP-24 body matching Converter_DCDC_RECOM_REM3_DIP24_CTRL courtyard (20.3 x 31.8 x 10.7)
    body = cq.Workplane("XY").box(20.3, 31.8, 10.7, centered=(True, True, False))
    label = cq.Workplane("XY").box(16.0, 22.0, 0.08, centered=(True, True, False)).translate((0, 0, 10.7))
    _export_asm("REM3_DIP24", [(body, C_CHARCOAL), (label, C_LABEL)])


def make_traco_sip(name: str, w: float, d: float, h: float):
    body = cq.Workplane("XY").box(w, d, h, centered=(True, True, False))
    stripe = cq.Workplane("XY").box(w * 0.82, d * 0.55, 0.08, centered=(True, True, False)).translate((0, 0, h))
    _export_asm(name, [(body, C_CHARCOAL), (stripe, C_LABEL)])


def make_kf142r():
    w, d, h = 11.7, 14.2, 11.1
    body = cq.Workplane("XY").box(w, d, h, centered=(True, True, False))
    b1 = cq.Workplane("XY").box(2.4, 3.6, 1.4, centered=(True, True, False)).translate((-2.54, 1.2, h))
    b2 = cq.Workplane("XY").box(2.4, 3.6, 1.4, centered=(True, True, False)).translate((2.54, 1.2, h))
    _export_asm("TerminalBlock_Kefa_KF142R-5.08-2P", [(body, C_GREEN_TERM), (b1, C_ORANGE), (b2, C_ORANGE)])


def make_maixu():
    w, d, h = 11.6, 9.1, 8.0
    body = cq.Workplane("XY").box(w, d, h, centered=(True, True, False))
    s1 = cq.Workplane("XY").circle(1.4).extrude(0.3).translate((-2.5, 0, h))
    s2 = cq.Workplane("XY").circle(1.4).extrude(0.3).translate((2.5, 0, h))
    _export_asm("TerminalBlock_MaiXu_MX126-5.0-02P", [(body, C_GREEN_TERM), (s1, C_SILVER), (s2, C_SILVER)])


def make_kf350():
    w, d, h = 7.1, 6.9, 8.8
    # Pin centerline at y=0; wire entry face at y=-3.4 (KiCad +3.4), back face at y=+3.5 -> centre y=+0.05
    body = cq.Workplane("XY").box(w, d, h, centered=(True, True, False)).translate((0, 0.05, 0))
    s1 = cq.Workplane("XY").circle(1.25).extrude(0.25).translate((-1.75, 0, h))
    s2 = cq.Workplane("XY").circle(1.25).extrude(0.25).translate((1.75, 0, h))
    _export_asm("TerminalBlock_Kefa_KF350-3.5-2P", [(body, C_GREEN_TERM), (s1, C_SILVER), (s2, C_SILVER)])


def make_wago_2086():
    w, d, h, y = 7.7, 13.6, 8.15, -2.25
    body = cq.Workplane("XY").box(w, d, h, centered=(True, True, False)).translate((0, y, 0))
    l1 = cq.Workplane("XY").box(2.2, 3.8, 0.8, centered=(True, True, False)).translate((-1.75, y + 1.5, h))
    l2 = cq.Workplane("XY").box(2.2, 3.8, 0.8, centered=(True, True, False)).translate((1.75, y + 1.5, h))
    _export_asm("TerminalBlock_WAGO_2086-1202_SMD", [(body, C_CHARCOAL), (l1, C_ORANGE), (l2, C_ORANGE)])


def make_kf127s():
    # Kefa KF127S-5.08 drawing (LCSC C2974927): P x 5.08 + 1.0 long, 12.0 deep,
    # 10.9 +/-0.5 high (drawn at the maximum). Wire entries in the 4.1 mm wide
    # flank (-y), recessed screws in the steeper 2.8 mm one, both 4.2 mm high.
    # Origin = body centre (layout.py model_offset).
    length, half, height = 26.4, 12.0 / 2, 11.4
    body = (cq.Workplane("YZ", origin=(-length / 2, 0, 0))
            .polyline([(-half, 0), (half, 0), (half, height - 4.2), (half - 2.8, height),
                       (-half + 4.1, height), (-half, height - 4.2)]).close().extrude(length))
    _export_asm("TerminalBlock_Kefa_KF127S-5.08-5P", [(body, C_GREEN_TERM)])


def make_ta7788():
    # Coilcraft TA7788-ALD (Doc1320): 17.07 x 10.0 x 5.97 mm moulded body.
    body = cq.Workplane("XY").box(17.07, 10.0, 5.97, centered=(True, True, False))
    _export_asm("Transformer_Coilcraft_TA7788", [(body, C_CHARCOAL)])


def make_phoenix_pst():
    w, d, h = 8.55, 2.8, 9.9
    body = cq.Workplane("XY").box(w, d, h, centered=(True, True, False))
    p1 = cq.Workplane("XY").circle(0.55).extrude(h + 0.15).translate((-2.875, 0, 0))
    p2 = cq.Workplane("XY").circle(0.55).extrude(h + 0.15).translate((2.875, 0, 0))
    _export_asm("Phoenix_PST_1,0-2-5,75_R32", [(body, C_CHARCOAL), (p1, C_GOLD), (p2, C_GOLD)])


def make_fuse_1812():
    w, d, h = 4.5, 3.2, 1.2
    body = cq.Workplane("XY").box(w, d, h, centered=(True, True, False))
    c1 = cq.Workplane("XY").box(0.8, d + 0.04, h + 0.04, centered=(True, True, False)).translate((-w / 2 + 0.4, 0, 0))
    c2 = cq.Workplane("XY").box(0.8, d + 0.04, h + 0.04, centered=(True, True, False)).translate((w / 2 - 0.4, 0, 0))
    _export_asm("Fuse_1812_4532Metric", [(body, C_GREEN_FUSE), (c1, C_SILVER), (c2, C_SILVER)])


def make_ws2812b_v6():
    # WS2812B-Mini-V6: 3.5 x 3.5 x 1.9 mm body, 0.8 mm chamfer at pin 3 corner.
    # KiCad y-down pin 3 = (+1.75, +1.75); CadQuery y-up = (+1.75, -1.75).
    body = cq.Workplane("XY").box(3.5, 3.5, 1.9, centered=(True, True, False))
    # Chamfer cut at the pin 3 corner (+X, -Y in CadQuery): 0.8 mm triangular cut.
    chamfer = (cq.Workplane("XY")
               .workplane(offset=0)
               .moveTo(1.75 - 0.8, -1.75).lineTo(1.75, -1.75).lineTo(1.75, -1.75 + 0.8).close()
               .extrude(1.9))
    body = body.cut(chamfer)
    lens = cq.Workplane("XY").circle(1.25).extrude(0.15).translate((0, 0, 1.9))
    _export_asm("LED_WS2812B-MINI-V6_3.5x3.5mm", [(body, C_WHITE), (lens, C_LED_LENS)])


def make_fpc(name: str, w: float, d: float, h: float):
    body = cq.Workplane("XY").box(w, d, h, centered=(True, True, False))
    latch = cq.Workplane("XY").box(w * 0.84, d * 0.45, 0.35, centered=(True, True, False)).translate((0, -d * 0.15, h))
    _export_asm(name, [(body, C_IVORY), (latch, C_CHARCOAL)])


def make_bent_capacitor(name="CP_Radial_D10.0mm_P5.00mm_Horizontal_Bent", diameter=10.0, length=16.0,
                        pitch=5.0, bend=3.0, axis_height=7.0, lead=0.6, courtyard=(-1.25, 19.25)):
    """Capacitor lying on its side: leads rise from the pads, bend 90 deg and
    enter the body end. Centred on the footprint courtyard like the boxes
    (KiCad model y is the footprint's -y)."""
    centre = sum(courtyard) / 2
    pad_y, body_end = centre, centre - bend
    body = (cq.Workplane("XZ").center(0, axis_height).circle(diameter / 2).extrude(length)
            .translate((0, body_end, 0)))
    for x in (-pitch / 2, pitch / 2):
        rise = cq.Workplane("XY").center(x, pad_y).circle(lead / 2).extrude(axis_height)
        run = (cq.Workplane("XZ").center(x, axis_height).circle(lead / 2).extrude(bend)
               .translate((0, pad_y, 0)))
        body = body.union(rise).union(run)
    _export_asm(name, [(body, C_ALU)])


def main():
    print("Generating coloured 3D STEP models:")
    for socket_height in (5.0, 8.5):   # v3, v2
        make_xiao(socket_height)
    make_oled_header()
    make_rem3()
    make_traco_sip("TMR2_SIP8", 21.8, 9.1, 11.2)
    make_traco_sip("TRN3_SIP5", 11.9, 7.7, 11.0)
    make_traco_sip("TMR1_SIP6", 17.0, 6.0, 10.2)
    make_kf142r()
    make_kf350()
    make_kf127s()
    make_ta7788()
    make_maixu()
    make_wago_2086()
    make_phoenix_pst()
    make_fuse_1812()
    make_ws2812b_v6()
    make_fpc("FPC_Kinghelm_KH-FPC0.5-H1.2SMT-8P", 8.9, 4.2, 1.2)
    make_fpc("FPC_XUNPU_FPC-05F-14PH20", 11.6, 4.5, 2.0)
    make_bent_capacitor()
    print(f"\nAll models saved to {OUT_DIR}")


if __name__ == "__main__":
    main()
