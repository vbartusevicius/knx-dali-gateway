"""Renders and assembly STEP of case, boards and fitted parts (VTK, offscreen).

    python3 mechanical/scripts/render_assembly3d.py

Boards are the KiCad STEP exports with their real part models and colours
(board_model.py). Drawn here is only what no board file holds: the mated KNX
plug and the OLED module.
Writes mechanical/build/<variant>/assembly.step and renders/*.png.
"""

import sys
from pathlib import Path

import cadquery as cq
import vtk

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "mechanical/scripts"))
import build_enclosure as be
import enclosure_features as ef
import legend_color_model as lcm
import oled_page1_bitmap as oled_bmp
from board_model import BoardModel
from build_enclosure import box, cylinder

OUT = REPO / "mechanical/build" / ef.VARIANT
RENDERS = OUT / "renders"

BOARDS = ef.SPEC["variants"][ef.VARIANT]["boards"]

CASE = (0.80, 0.81, 0.83)
CASE_DARK = (0.30, 0.32, 0.36)
SILK = (0.10, 0.10, 0.12)
SUPPORT = (0.45, 0.48, 0.53)
KNX_RED = (0.80, 0.13, 0.13)
KNX_BLACK = (0.15, 0.15, 0.17)
OLED_GLASS = (0.04, 0.06, 0.10)
OLED_BOARD = (0.15, 0.35, 0.22)
LED_GREEN = (0.10, 0.88, 0.32)

# How far each layer moves towards the front in the exploded view, mm
LIFT = {"base": -55.0, "main": 0.0, "interface": 18.0, "ui": 40.0, "cover": 100.0}


def board_plates():
    plates = []
    for board in BOARDS:
        slabs = ef.board_slabs(board)
        plate = box(slabs[0]["x0"], slabs[0]["x1"], slabs[0]["y0"], slabs[0]["y1"], slabs[0]["z0"], slabs[0]["z1"])
        for s in slabs[1:]:
            plate = plate.union(box(s["x0"], s["x1"], s["y0"], s["y1"], s["z0"], s["z1"]))
        plates.append(plate)
    return plates


def knx_plug_halves(plug):
    """The mated red/black KNX plug with its coding tab."""
    x0, x1, y0, y1, z0, z1 = (plug[k] for k in ("x0", "x1", "y0", "y1", "z0", "z1"))
    if ef.vertical_main():
        middle = (z0 + z1) / 2
        red = box(x0, x1, y0, y1, z0, middle).union(
            be.dovetail_zy(z0, y1 - 3.15, x0, x1, neck=2.4, flare=3.2, depth=0.95, sign=-1))
        black = box(x0, x1, y0, y1, middle, z1)
    else:
        middle = (x0 + x1) / 2
        black = box(x0, middle, y0, y1, z0, z1)
        red = box(middle, x1, y0, y1, z0, z1).union(
            be.dovetail_xy(x1, y1 - 3.15, z0, z1, neck=2.4, flare=3.2, depth=0.95))
    return [(red, KNX_RED, 1.0), (black, KNX_BLACK, 1.0)]


def fitted_parts():
    """Parts added after the boards are assembled, by the board that carries them."""
    parts = {board: [] for board in BOARDS}
    for b in ef.part_boxes():
        if (b["board"], b["ref"]) in ef.PLUG_REFS:
            parts[b["board"]] += knx_plug_halves(b)
        elif b["ref"] in ("OLED board", "OLED glass"):
            rgb = OLED_GLASS if b["ref"] == "OLED glass" else OLED_BOARD
            parts[b["board"]].append((box(b["x0"], b["x1"], b["y0"], b["y1"], b["z0"], b["z1"]), rgb, 1.0))
    return parts


def support_solids():
    bodies = (be.leg_bodies() + be.screw_tab_bodies() + be.peg_bodies() + be.standoff_bodies()
              + be.snap_bodies() + be.baffle_bodies() + be.capacitor_cradles())
    return [(b, SUPPORT, 1.0) for b in bodies]


def actor(shape, rgb, opacity):
    vertices, faces = shape.val().tessellate(0.1, 0.2)
    points = vtk.vtkPoints()
    for v in vertices:
        points.InsertNextPoint(v.x, v.y, v.z)
    polys = vtk.vtkCellArray()
    for face in faces:
        polys.InsertNextCell(3, face)
    data = vtk.vtkPolyData()
    data.SetPoints(points)
    data.SetPolys(polys)
    normals = vtk.vtkPolyDataNormals()
    normals.SetInputData(data)
    normals.SetFeatureAngle(35)
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(normals.GetOutputPort())
    a = vtk.vtkActor()
    a.SetMapper(mapper)
    a.GetProperty().SetColor(*rgb)
    a.GetProperty().SetOpacity(opacity)
    a.GetProperty().SetSpecular(0.15)
    return a


def label(text, position):
    a = vtk.vtkBillboardTextActor3D()
    a.SetInput(text)
    a.SetPosition(*position)
    a.GetTextProperty().SetFontSize(15)
    a.GetTextProperty().SetColor(0.85, 0.1, 0.1)
    a.GetTextProperty().SetBold(True)
    return a


def oled_pixels_actor(z_offset=0.0):
    """Build a crisp 3D VTK quad-mesh actor for the lit Page 1 OLED pixels inside oled_window()."""
    win = ef.oled_window()
    glass = next(b for b in ef.part_boxes() if b["ref"] == "OLED glass")
    rows = oled_bmp.PAGE1_64X128 if ef.VARIANT in ("v3", "v4") else oled_bmp.PAGE1_128X64
    h = len(rows)
    w = len(rows[0])
    x0 = win["cx"] - win["w"] / 2
    y1 = win["cy"] + win["h"] / 2
    pw = win["w"] / w
    ph = win["h"] / h
    z = glass["z1"] + 0.08 + z_offset

    points = vtk.vtkPoints()
    polys = vtk.vtkCellArray()
    idx = 0
    eps = 0.003
    for py, row in enumerate(rows):
        py1 = y1 - py * ph + eps
        py0 = y1 - (py + 1) * ph - eps
        px = 0
        while px < w:
            if row[px] != "#":
                px += 1
                continue
            end_px = px + 1
            while end_px < w and row[end_px] == "#":
                end_px += 1
            px0 = x0 + px * pw - eps
            px1 = x0 + end_px * pw + eps
            points.InsertNextPoint(px0, py0, z)
            points.InsertNextPoint(px1, py0, z)
            points.InsertNextPoint(px1, py1, z)
            points.InsertNextPoint(px0, py1, z)
            polys.InsertNextCell(3, (idx, idx + 1, idx + 2))
            polys.InsertNextCell(3, (idx, idx + 2, idx + 3))
            idx += 4
            px = end_px

    data = vtk.vtkPolyData()
    data.SetPoints(points)
    data.SetPolys(polys)
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(data)
    a = vtk.vtkActor()
    a.SetMapper(mapper)
    rgb = (0.29, 0.87, 0.50) if ef.VARIANT in ("v3", "v4") else (0.22, 0.74, 0.97)
    a.GetProperty().SetColor(*rgb)
    a.GetProperty().SetAmbient(1.0)
    a.GetProperty().SetDiffuse(0.0)
    return a


def render(name, items, position, focal=(0, 40.5, 25), up=(0, 1, 0), zoom=1.0, labels=(), extra_actors=(),
           size=(1400, 1400)):
    renderer = vtk.vtkRenderer()
    renderer.SetBackground(1, 1, 1)
    renderer.SetUseDepthPeeling(1)
    renderer.SetMaximumNumberOfPeels(30)
    for shape, rgb, opacity in items:
        renderer.AddActor(actor(shape, rgb, opacity))
    for a in extra_actors:
        renderer.AddActor(a)
    for text, pos in labels:
        renderer.AddActor(label(text, pos))
    window = vtk.vtkRenderWindow()
    window.SetOffScreenRendering(1)
    window.SetAlphaBitPlanes(1)
    window.SetMultiSamples(0)
    window.SetSize(*size)
    window.AddRenderer(renderer)
    camera = renderer.GetActiveCamera()
    camera.SetPosition(*position)
    camera.SetFocalPoint(*focal)
    camera.SetViewUp(*up)
    renderer.ResetCamera()
    camera.Zoom(zoom)
    window.Render()
    grab = vtk.vtkWindowToImageFilter()
    grab.SetInput(window)
    grab.Update()
    writer = vtk.vtkPNGWriter()
    writer.SetFileName(str(RENDERS / f"{name}.png"))
    writer.SetInputConnection(grab.GetOutputPort())
    writer.Write()
    print(f"{name}.png saved")


def board_views(plates, models, fitted):
    """Top and bottom of each board with its 3D parts, every part labelled."""
    for board, plate in zip(BOARDS, plates):
        boxes = [b for b in ef.part_boxes() if b["board"] == board]
        bb = plate.val().BoundingBox()
        cx, cy, cz = (bb.xmin + bb.xmax) / 2, (bb.ymin + bb.ymax) / 2, (bb.zmin + bb.zmax) / 2
        perp = ef.SPEC["boards"][board].get("plane") == "perpendicular-to-rail"
        for side, d in (("top", 1), ("bottom", -1)):
            if perp:
                on_side = [b for b in boxes if (b["x0"] >= bb.xmax - 0.01) == (side == "top")]
                labels = [(b["ref"], (b["x1"] + 0.5 if side == "top" else b["x0"] - 0.5,
                                      (b["y0"] + b["y1"]) / 2, (b["z0"] + b["z1"]) / 2)) for b in on_side]
                cam = ((bb.xmax if side == "top" else bb.xmin) + d * 250, cy, cz)
                foc = (cx, cy, cz)
            else:
                on_side = [b for b in boxes if (b["z0"] >= bb.zmax - 0.01) == (side == "top")]
                labels = [(b["ref"], ((b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2,
                                      b["z1"] + 0.5 if side == "top" else b["z0"] - 0.5)) for b in on_side]
                cam = (cx, cy, (bb.zmax if side == "top" else bb.zmin) + d * 250)
                foc = (cx, cy, bb.zmin)
            render(f"{board}_{side}", fitted[board], cam, focal=foc, labels=labels,
                   extra_actors=models[board].actors())


def shifted(items, dz):
    return [(s.translate((0, 0, dz)), rgb, op) for s, rgb, op in items]


def render_exploded(base, cover_items, models, fitted):
    items = shifted([(base, CASE_DARK, 1.0)], LIFT["base"]) + shifted(cover_items, LIFT["cover"])
    actors = [oled_pixels_actor(LIFT["ui"])]
    for board in BOARDS:
        items += shifted(fitted[board], LIFT[board])
        actors += models[board].actors(LIFT[board])
    render("exploded", items, (230, 120, 100), focal=(0, 40.5, 25), zoom=1.5, extra_actors=actors,
           size=(2200, 1200))


def main():
    RENDERS.mkdir(parents=True, exist_ok=True)
    base, cover = be.build_base(), be.build_cover()
    plates = board_plates()
    assembly = base.union(cover)
    for plate in plates:
        assembly = assembly.union(plate)
    cq.exporters.export(assembly, str(OUT / "assembly.step"), cq.exporters.ExportTypes.STEP)
    print("assembly.step saved")

    models = {board: BoardModel(board) for board in BOARDS}
    fitted = fitted_parts()
    parts = [item for board in BOARDS for item in fitted[board]]
    board_actors = [a for board in BOARDS for a in models[board].actors()]
    display = oled_pixels_actor()
    supports = support_solids()
    led_lenses = [
        (cylinder(w["x"], w["y"], ef.TOTAL_D - 0.6, ef.TOTAL_D + 0.02, be.LED_WINDOW), LED_GREEN, 1.0)
        for w in ef.led_windows()
    ]
    legend = lcm.legend_bodies()
    cover_silk = cover if legend is None else cover.cut(legend)
    cover_items = [(cover_silk, CASE, 1.0)] + ([] if legend is None else [(legend, SILK, 1.0)])
    closed = [(base, CASE, 1.0), *cover_items, *parts, *led_lenses]
    iso = (150, 150, 190)
    render("front", closed, (0, 40.5, 300), zoom=1.1, extra_actors=[*board_actors, display])
    render("iso", closed, iso, extra_actors=[*board_actors, display])
    render("inside", [(base, CASE, 0.12), (cover, CASE, 0.12), *parts, *supports], iso,
           extra_actors=[*board_actors, display])
    keep = box(-40, 0, -20, 100, -20, 80)
    section = [(base.intersect(keep), CASE_DARK, 1.0), (cover.intersect(keep), CASE, 1.0), *parts, *supports]
    render("section", section, (220, 40.5, 25), extra_actors=board_actors)
    render("back", [(base, CASE, 1.0)], (60, -60, -200), focal=(0, 40.5, 0))
    render_exploded(base, cover_items, models, fitted)
    board_views(plates, models, fitted)


if __name__ == "__main__":
    main()
