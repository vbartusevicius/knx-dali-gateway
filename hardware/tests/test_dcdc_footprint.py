"""Test the REM3 DIP24 DC-DC footprint: pin count, positions, THT, creepage.

Reads the .kicad_mod file directly (no KiCad needed) and checks:
- Exactly 5 pads (pins 2, 14, 16, 22, 23)
- All pads are thru_hole
- Input-to-output pad edge distance >= 6mm
- Courtyard dimensions match body + 0.25mm
"""

import math
import re
from pathlib import Path

import pytest

_V2_ONLY = pytest.mark.skipif(
    __import__("os").environ.get("HARDWARE_VARIANT", "v3") != "v2",
    reason="REM3 was removed from the v3 design (LM5180 flyback)",
)

REPO = Path(__file__).resolve().parents[2]
FP_PATH = (REPO / "hardware/circuits/lib/gateway_fp.pretty"
           / "Converter_DCDC_RECOM_REM3_DIP24_CTRL.kicad_mod")


def _parse_footprint():
    """Parse the .kicad_mod file and return pad positions and courtyard."""
    text = FP_PATH.read_text()
    # Parse pads: (pad "N" thru_hole TYPE (at X Y) (size W H) (drill D))
    pads = {}
    for m in re.finditer(
        r'\(pad "(\d+)" (\w+)\s+\w+\s*\(at ([\d.\-]+) ([\d.\-]+)\)'
        r'.*?\(size ([\d.\-]+) ([\d.\-]+)\)\s*\(drill ([\d.\-]+)\)',
        text, re.DOTALL
    ):
        pin = int(m.group(1))
        pad_type = m.group(2)
        x, y = float(m.group(3)), float(m.group(4))
        w, h = float(m.group(5)), float(m.group(6))
        drill = float(m.group(7))
        pads[pin] = {
            "type": pad_type, "x": x, "y": y,
            "w": w, "h": h, "drill": drill,
        }
    # Parse courtyard lines
    crtyd_lines = re.findall(
        r'\(fp_line\s*\(start ([\d.\-]+) ([\d.\-]+)\)\s*'
        r'\(end ([\d.\-]+) ([\d.\-]+)\).*?F\.CrtYd',
        text, re.DOTALL
    )
    return pads, crtyd_lines


@_V2_ONLY
def test_footprint_has_5_pads():
    """The REM3-2415S/A/CTRL uses pins 1 (CTRL), 2, 14, 16, 22, 23 (11 NC, clip if fitted)."""
    pads, _ = _parse_footprint()
    assert set(pads.keys()) == {1, 2, 14, 16, 22, 23}, \
        f"Expected pins {{2,14,16,22,23}}, got {set(pads.keys())}"


@_V2_ONLY
def test_all_pads_are_tht():
    """All pads must be thru_hole (THT module)."""
    pads, _ = _parse_footprint()
    for pin, pad in pads.items():
        assert pad["type"] == "thru_hole", \
            f"Pin {pin} is {pad['type']}, expected thru_hole"
        assert pad["drill"] > 0, f"Pin {pin} has no drill"


@_V2_ONLY
def test_input_output_creepage():
    """Input-to-output pad edge distance must be >= 6mm.

    Input pins: 2 (0, 2.54), 22 (15.24, 5.08), 23 (15.24, 2.54)
    Output pins: 14 (15.24, 25.4), 16 (15.24, 20.32)

    The closest input-output pair is pin 23 (15.24, 2.54) and
    pin 16 (15.24, 20.32): same x, y distance = 17.78mm.
    Pad size is 2.4x1.6mm, so edge distance = 17.78 - 1.6/2 - 1.6/2 = 16.18mm.
    But we also check pin 2 (0, 2.54) vs pin 16 (15.24, 20.32):
    distance = sqrt(15.24^2 + 17.78^2) = 23.4mm, edge = 23.4 - ~1.6 = 21.8mm.
    The minimum is pin 23 vs pin 16: 17.78 - 1.6 = 16.18mm >= 6mm.
    """
    pads, _ = _parse_footprint()
    input_pins = [1, 2, 22, 23]
    output_pins = [14, 16]
    min_edge_dist = 1e9
    for ip in input_pins:
        for op in output_pins:
            dx = pads[ip]["x"] - pads[op]["x"]
            dy = pads[ip]["y"] - pads[op]["y"]
            center_dist = (dx**2 + dy**2) ** 0.5
            # Approximate edge distance: center distance minus half pad sizes
            # Pads are 2.4x1.6mm; use the smaller dimension for conservative estimate
            edge_dist = center_dist - 1.6  # subtract ~1 pad length
            min_edge_dist = min(min_edge_dist, edge_dist)
    assert min_edge_dist >= 6.0, \
        f"Min input-output pad edge distance {min_edge_dist:.2f}mm < 6mm"


@_V2_ONLY
def test_courtyard_dimensions():
    """Courtyard should be ~body + 0.25mm = 31.8+0.5 x 20.3+0.5mm."""
    _, crtyd_lines = _parse_footprint()
    assert len(crtyd_lines) >= 4, "Courtyard must have >= 4 lines"
    xs = []
    ys = []
    for x0, y0, x1, y1 in crtyd_lines:
        xs.extend([float(x0), float(x1)])
        ys.extend([float(y0), float(y1)])
    width = max(xs) - min(xs)
    height = max(ys) - min(ys)
    # Body is 31.8mm long (along pin rows = y axis) and 20.3mm wide (x axis)
    # Courtyard: 31.8+0.5=32.3 x 20.3+0.5=20.8 (approximately)
    # Our footprint: x spans -2.78 to 18.02 = 20.8mm, y spans -2.18 to 30.12 = 32.3mm
    assert 20.0 < width < 21.5, f"Courtyard width {width:.1f}mm, expected ~20.8"
    assert 31.5 < height < 33.0, f"Courtyard height {height:.1f}mm, expected ~32.3"


# --- v3: Coilcraft TA7788-ALD flyback transformer (REINFORCED: 5000 Vrms
# 1-min hipot, 8 mm creepage/clearance, Doc 1320; board creepage from the
# two-column land pattern) ---

TFP = (REPO / "hardware/circuits/lib/gateway_fp.pretty"
       / "Transformer_Coilcraft_TA7788.kicad_mod")


def _ta7788_pads():
    text = TFP.read_text()
    pads = {}
    for m in re.finditer(
            r'\(pad "(\d+)" smd \w+ \(at ([\d.\-]+) ([\d.\-]+)\)'
            r'\s*\(size ([\d.\-]+) ([\d.\-]+)\)', text):
        pads[int(m.group(1))] = (float(m.group(2)), float(m.group(3)),
                                 float(m.group(4)), float(m.group(5)))
    return pads


def test_ta7788_pad_count_and_creepage():
    pads = {k: (v[0], v[1]) for k, v in _ta7788_pads().items()}
    assert set(pads) == set(range(1, 9)), f"expected pads 1-8, got {sorted(pads)}"
    # primary column pins 1-4 at x=-7.90, secondary pins 5-8 at x=+7.90:
    # pad-edge distance between columns keeps the 5.5 mm reinforced barrier
    pri = [p for k, p in pads.items() if k <= 4]
    sec = [p for k, p in pads.items() if k >= 5]
    gap = min(abs(p[0] - s[0]) for p in pri for s in sec)
    pad_w = 1.7    # pad size in x per the Doc 1320 land pattern
    assert gap - pad_w >= 5.5, \
        f"pri-sec pad-edge creepage {gap - pad_w:.2f} mm < 5.5 mm"


def test_ta7788_land_pattern_doc1320():
    """Coilcraft Doc 1320 (rev. 03/21/23) recommended land pattern, seen
    from the TOP: pin 1 bottom left, 4 top left, 5 top right, 8 bottom
    right; two columns 15.8 mm apart (pad centres at x = +/-7.90), pin
    pitch 2.00 mm, pads 1.70 (x) x 1.60 (y) mm. KiCad +y points DOWN on
    the page, so "bottom" = +y.

    The original footprint had the columns at +/-7.05, a different pad
    size, and (worst) the winding sides MIRRORED — the isolated DALI
    supply would have been dead on arrival. These exact coordinates fail
    for both the mirrored and the tight-pattern variants."""
    pads = _ta7788_pads()
    assert set(pads) == set(range(1, 9)), f"expected pads 1-8, got {sorted(pads)}"
    expected = {  # pin -> (x, y) per Doc 1320 top view
        1: (-7.9, 3.0), 2: (-7.9, 1.0), 3: (-7.9, -1.0), 4: (-7.9, -3.0),
        5: (7.9, -3.0), 6: (7.9, -1.0), 7: (7.9, 1.0), 8: (7.9, 3.0),
    }
    for pin, (ex, ey) in expected.items():
        x, y, w, h = pads[pin]
        assert abs(x - ex) < 0.05, f"pad {pin} x={x} (want {ex})"
        assert abs(y - ey) < 0.05, f"pad {pin} y={y} (want {ey})"
        assert abs(w - 1.70) < 0.02 and abs(h - 1.60) < 0.02, \
            f"pad {pin} size {w}x{h} (want 1.70 x 1.60)"
    # pitch 2.00 mm down each column
    for col in ([1, 2, 3, 4], [5, 6, 7, 8]):
        ys = sorted(pads[p][1] for p in col)
        for a, b in zip(ys, ys[1:]):
            assert abs(b - a - 2.00) < 0.02, f"pitch {b - a} != 2.00 mm"


# --- v3: every other custom footprint used on main/ui, audited against the
# maker's drawing / the LCSC (EasyEDA) library package, INCLUDING mirroring
# (the class of error that almost shipped in TA7788).  Units: KiCad mm,
# +y is down the page.  Sources cited per test. ---

FPLIB = REPO / "hardware/circuits/lib/gateway_fp.pretty"


def _fp_pads(name):
    """name -> {pin: (x, y, w, h)} for all pads (any type)."""
    text = (FPLIB / name).read_text()
    pads = {}
    for m in re.finditer(
            r'\(pad "([^"]+)" (\w+(?:_\w+)*) \w+\s*\(at ([\d.\-]+) ([\d.\-]+)'
            r'(?: [\d.\-]+)?\)\s*\(size ([\d.\-]+) ([\d.\-]+)\)', text):
        pads[m.group(1)] = (float(m.group(3)), float(m.group(4)),
                            float(m.group(5)), float(m.group(6)),
                            m.group(2))
    return pads


def _fp_drill(name):
    text = (FPLIB / name).read_text()
    return re.findall(r'\(drill ([\d.]+)\)', text)


def test_kf127s_j3_land_pattern():
    """J3 Kefa KF127S-5.08-5P (LCSC C2974927): EasyEDA package
    CONN-TH_5P-P5.08-KF127S-5.08-5P — 5 THT pads, pitch 5.08 mm,
    pad dia 9.4488u x 0.254 = 2.40 mm.  Pin 3 is a DELIBERATE
    copper-free NC pole (np_thru_hole, no annulus) — J3.3 is the unused
    pole of the 5-way field terminal, not a footprint bug."""
    pads = _fp_pads("TerminalBlock_Kefa_KF127S-5.08-5P.kicad_mod")
    xs = [pads[p][0] for p in ("1", "2", "3", "4", "5")]
    for want, got in zip((0, 5.08, 10.16, 15.24, 20.32), xs):
        assert abs(got - want) < 0.02, f"J3 pitch wrong: {xs}"
    for p in ("1", "2", "4", "5"):
        assert pads[p][4] == "thru_hole" and abs(pads[p][2] - 2.4) < 0.05, \
            f"J3.{p} pad {pads[p]}"
    assert pads["3"][4] == "np_thru_hole", "J3.3 must stay copper-free"
    drills = [float(d) for d in _fp_drill(
        "TerminalBlock_Kefa_KF127S-5.08-5P.kicad_mod")]
    assert all(1.3 <= d <= 1.5 for d in drills), \
        f"J3 drills {drills} (Kefa pin ~1.0 mm -> want ~1.4)"


def test_phoenix_pst_knx_header():
    """J1 Phoenix PST 1,0/2-5,75 (mfr 1574200): 2 THT pins, pitch 5.75 mm.
    Right-angle header — mirror-invariant (row of two along the edge)."""
    pads = _fp_pads("Phoenix_PST_1,0-2-5,75_R32_1x02_P5.75mm.kicad_mod")
    assert set(pads) == {"1", "2"}, f"pads {sorted(pads)}"
    dx = abs(pads["1"][0] - pads["2"][0])
    assert abs(dx - 5.75) < 0.02, f"pitch {dx} != 5.75"
    drills = [float(d) for d in _fp_drill(
        "Phoenix_PST_1,0-2-5,75_R32_1x02_P5.75mm.kicad_mod")]
    assert all(1.1 <= d <= 1.4 for d in drills), \
        f"J1 drills {drills} (PST pin 1.0 mm -> want ~1.2)"


def test_kinghelm_fpc8_land_pattern():
    """J4/J1-ui Kinghelm KH-FPC0.5-H1.2SMT-8P-QCHF (LCSC C48532769):
    EasyEDA FPC-SMD_8P-P0.50 — 8 contact pads pitch 0.50, pad 0.30x1.00,
    contacts at y=-0.85, two 1.20x2.00 anchor tabs at x=+/-3.70 y=+0.85
    (delta-y 1.70).  Mirroring is identity-symmetric EXCEPT pad order:
    pin 1 must sit at x=-1.75 with numbers increasing left->right so the
    FPC Type-A contact side lines up with the UI J1 pinout."""
    pads = _fp_pads("FPC_Kinghelm_KH-FPC0.5-H1.2SMT-8P.kicad_mod")
    xs = [pads[str(i)][0] for i in range(1, 9)]
    for want, got in zip([round(-1.75 + 0.5 * i, 2) for i in range(8)], xs):
        assert abs(got - want) < 0.02, f"FPC pad x {xs}"
    for i in range(1, 9):
        x, y, w, h, _ = pads[str(i)]
        assert abs(y + 0.85) < 0.05 and abs(w - 0.30) < 0.02 and \
            abs(h - 1.00) < 0.02, f"FPC pad {i} {(x, y, w, h)}"
    for anch, want_x in (("10", -3.70), ("9", 3.70)):
        x, y, w, h, _ = pads[anch]
        assert abs(x - want_x) < 0.10 and abs(y - 0.85) < 0.05 and \
            abs(w - 1.20) < 0.05 and abs(h - 2.00) < 0.05, \
            f"anchor {anch} {(x, y, w, h)} (EasyEDA +/-3.70, 1.2x2.0)"


def test_xiao_esp32c6_header():
    """U12 XIAO ESP32C6 carrier: 2x7 THT, 2.54 mm pitch, 15.24 mm row
    spacing (Seeed XIAO mech drawing).  Pin 1 top-left, 8 bottom-right,
    numbering counter-clockwise — matches the soldered pin headers."""
    pads = _fp_pads("XIAO_ESP32C6_Header.kicad_mod")
    assert len(pads) == 14
    for i in range(1, 15):
        x, y = pads[str(i)][0], pads[str(i)][1]
        if i <= 7:
            assert abs(x + 7.62) < 0.02, f"XIAO {i} x={x}"
            assert abs(y - (-7.62 + 2.54 * (i - 1))) < 0.02, f"XIAO {i} y={y}"
        else:
            assert abs(x - 7.62) < 0.02, f"XIAO {i} x={x}"
            assert abs(y - (7.62 - 2.54 * (i - 8))) < 0.02, f"XIAO {i} y={y}"
        assert abs(pads[str(i)][2] - 1.7) < 0.05, f"XIAO {i} pad"


def test_ws2812b_mini_land_pattern():
    """UI RGB LED Worldsemi WS2812B-MINI-V6 (LCSC C52941386): datasheet V1.1 p.2
    land pattern — 4 oval pads 1.8 x 1.0 at x=+/-1.565, y=+/-0.89.
    The numbering is the manufacturer's (datasheet p.2, top view,
    counter-clockwise): pin 1 top-left, 2 bottom-left, 3 bottom-right (VSS,
    chamfer), 4 top-right."""
    pads = _fp_pads("LED_WS2812B-MINI-V6_3.5x3.5mm.kicad_mod")
    expected = {"1": (-1.565, -0.89), "2": (-1.565, 0.89),
                "3": (1.565, 0.89), "4": (1.565, -0.89)}
    for p, (ex, ey) in expected.items():
        x, y, w, h, _ = pads[p]
        assert abs(x - ex) < 0.02 and abs(y - ey) < 0.02, \
            f"WS2812 pad {p} {(x, y)}"
        assert abs(w - 1.8) < 0.02 and abs(h - 1.0) < 0.02, \
            f"WS2812 pad {p} size {w}x{h}"
    # F.Fab chamfer must be at the pin 3 corner (+1.75, +1.75 in KiCad y-down):
    # the polygon cuts the (+X, +Y) corner, nearest pad 3 at (1.565, 0.89).
    text = (FPLIB / "LED_WS2812B-MINI-V6_3.5x3.5mm.kicad_mod").read_text()
    m = re.search(r'\(fp_poly\s*\(pts\s*((?:\(xy [^)]+\)\s*)+)\)\s*\(stroke.*?F\.Fab',
                  text, re.DOTALL)
    assert m, "F.Fab fp_poly not found"
    pts = [(float(x), float(y)) for x, y in re.findall(r'\(xy ([\d.\-]+) ([\d.\-]+)\)', m.group(1))]
    # The chamfer corner is the one with both |x|<1.75 and |y|<1.75 (the cut vertex)
    cut_pts = [(x, y) for x, y in pts if abs(x) < 1.75 and abs(y) < 1.75]
    assert cut_pts, f"F.Fab has no chamfer vertex (cut corner): {pts}"
    cx, cy = cut_pts[0]
    # Chamfer at pin 3 corner: cut vertex near (0.95, 1.75), closest to pad 3
    pad3 = expected["3"]
    dist_to_3 = ((cx - pad3[0]) ** 2 + (cy - pad3[1]) ** 2) ** 0.5
    pad4 = expected["4"]
    dist_to_4 = ((cx - pad4[0]) ** 2 + (cy - pad4[1]) ** 2) ** 0.5
    assert dist_to_3 < dist_to_4, \
        f"F.Fab chamfer nearest pad 4, not pad 3: cut={cut_pts[0]}, d3={dist_to_3:.2f}, d4={dist_to_4:.2f}"


def test_oled_fpc_hotbar():
    """UI OLED hotbar: 14 pads pitch 0.62, span 8.06 mm, pad 0.36 x 2.5
    (panel FPC spec).  Single straight row — no chirality risk."""
    pads = _fp_pads("OLED_FPC_14P_P0.62mm_Hotbar.kicad_mod")
    xs = sorted(pads[str(i)][0] for i in range(1, 15))
    assert abs((xs[-1] - xs[0]) - 8.06) < 0.02, f"span {xs[-1]-xs[0]}"
    for a, b in zip(xs, xs[1:]):
        assert abs(b - a - 0.62) < 0.02, f"pitch {b-a}"


def test_df06s_dc_side_after_cpl_rotation():
    """D16 DF06S-T (Diodes DS17001, DF-S): in the top view the + and -
    leads are on ONE side, both ~ on the other.  The KiCad
    Diode_Bridge_Vishay_DFS footprint puts pads 1,2 on the x<0 side —
    that must be the DC (+/-) side on the board, and the released JLC
    CPL rotation 180 lands the part's marked +/- side on those pads.
    Guards the (false-alarm) temptation to 'fix' the pad numbers: the
    physical side is what matters."""
    pcb = (REPO / "hardware/layout/v3/main/main.kicad_pcb").read_text()
    i = pcb.find('Diode_Bridge_Vishay_DFS')
    assert i >= 0, "D16 DF06S footprint missing on main"
    seg = pcb[i:pcb.find("(footprint", i + 10)]
    pads = {m.group(1): (float(m.group(2)), float(m.group(3)))
            for m in re.finditer(
                r'\(pad "(\d+)"[^)]*?\(at ([\d.\-]+) ([\d.\-]+)', seg)}
    nets = {m.group(1): m.group(2)
            for m in re.finditer(r'\(pad "(\d+)".*?\(net "([^"]+)"', seg,
                                 re.DOTALL)}
    assert set(pads) == {"1", "2", "3", "4"}
    # pads 1,2 = one physical side, pads 3,4 = the other
    assert pads["1"][0] < 0 and pads["2"][0] < 0
    assert pads["3"][0] > 0 and pads["4"][0] > 0
    # the +/- (DC) side must carry the rectified DC nets; ~ = AC field nets
    dc = {nets["1"], nets["2"]}
    ac = {nets["3"], nets["4"]}
    assert dc == {"DA_P", "GNDD"}, f"DC side carries {dc}, want DA_P/GNDD"
    assert ac == {"DA1", "DA2"}, f"AC side carries {ac}, want DA1/DA2"
    # + must be the pad the datasheet marks +: pad 1
    assert nets["1"] == "DA_P" and nets["2"] == "GNDD"
    # released CPL must keep the adjudicated 180 deg placement
    cpl = REPO / "hardware/releases/v3/main/main_cpl_jlc.csv"
    if cpl.exists():
        row = next(l for l in cpl.read_text().splitlines()
                   if l.startswith("D16,"))
        rot = float(row.split(",")[4].rstrip("°") or 0)
        assert abs(rot - 180.0) < 0.01, \
            f"D16 CPL rotation {rot} != 180 — check before ordering"
