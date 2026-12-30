"""Enclosure feature positions taken from the real board layouts.

build_enclosure.py (CadQuery model) and the fit tests both use this module,
so every hole follows the parts on the stored boards. Board data comes from
hardware/build/<variant>/<board>/components_<board>.json, which
hardware/scripts/layout.py writes on every save (run `layout.py <board> sync`
first on a fresh checkout).

Coordinates: enclosure x centred at 0, y up from the bottom of the hidden
part, z from the rail. Boards face the cover with their own x right / y up,
so a board point maps to the enclosure by a translation only.
"""

import json
import math
import sys
from itertools import pairwise
from pathlib import Path

import yaml
from ui_stackup import OLED_HEADER_SPACER, OLED_MODULE_BOARD, OLED_PANEL

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "hardware/circuits"))
from product_spec import load_spec

SPEC = load_spec()
VARIANT = SPEC["active_variant"]

DIN = SPEC["din_envelope"]
WALL = SPEC["enclosure"]["wall"]

WIDTH = DIN["modules"] * DIN["module_width"]
HIDDEN_H = DIN["hidden_part"]["height"]
FRONT_H = DIN["front_protrusion"]["height"]
FRONT_D = DIN["front_protrusion"]["depth"]
TOTAL_D = DIN["hidden_part"]["depth"] + FRONT_D

MAIN_H = SPEC["boards"]["main"]["max_outline"]["height"]
UI_W = SPEC["boards"]["ui"]["max_outline"]["width"]
UI_H = SPEC["boards"]["ui"]["max_outline"]["height"]

FRONT_Y_START = (HIDDEN_H - FRONT_H) / 2
FRONT_Y_END = (HIDDEN_H + FRONT_H) / 2


def components(board):
    path = REPO / "hardware/build" / VARIANT / board / f"components_{board}.json"
    return {c["ref"]: c for c in json.loads(path.read_text())}


def ui_to_enc(x, y):
    return x - UI_W / 2, y + FRONT_Y_START + (FRONT_H - UI_H) / 2


def board_point(board, x, y, n=0.0):
    """Board point (x, y) plus offset n along the front-side normal (+n = front,
    -n = back), in enclosure (x, y, z) coordinates."""
    config = SPEC["boards"][board]
    if config["plane"] == "perpendicular-to-rail":
        return config["x"] + n, y + config["y_offset"], config["z_front"] - x
    ex, ey = ui_to_enc(x, y)
    return ex, ey, SPEC["front_ui"]["board_top_z"] + n


def board_to_enc(board, x, y):
    ex, ey, _ = board_point(board, x, y)
    return ex, ey


def span_box(a, b, **extra):
    return {**extra, "x0": min(a[0], b[0]), "x1": max(a[0], b[0]),
            "y0": min(a[1], b[1]), "y1": max(a[1], b[1]), "z0": min(a[2], b[2]), "z1": max(a[2], b[2])}


def board_slab(board):
    config = SPEC["boards"][board]
    w, h = config["max_outline"]["width"], config["max_outline"]["height"]
    return span_box(board_point(board, 0, 0, -config["thickness"]), board_point(board, w, h, 0.0), board=board)


def board_slabs(board):
    """Axis-aligned slabs covering the board: two for the notched V3 carrier,
    one for rectangular boards."""
    config = SPEC["boards"][board]
    outline = layout_plan(board)["frame"].get("outline")
    if not outline:
        return [board_slab(board)]
    xs = sorted({x for x, _ in outline})
    edges = list(zip(outline, outline[1:] + outline[:1]))
    rects = []
    for x0, x1 in pairwise(xs):
        ys = [ay for (ax, ay), (bx, by) in edges if ay == by and min(ax, bx) <= x0 and max(ax, bx) >= x1]
        rects.append((x0, min(ys), x1, max(ys)))
    t = config["thickness"]
    return [span_box(board_point(board, x0, y0, -t), board_point(board, x1, y1, 0.0), board=board)
            for x0, y0, x1, y1 in rects]


def interconnect_corridor(link):
    """The space a board-to-board cable sweeps: the footprint of both
    connectors, between their mating faces."""
    ends = [next(p for p in part_boxes() if (p["board"], p["ref"]) == item) for item in link["refs"].items()]
    faces = [b["z1"] if b["z0"] >= board_slab(b["board"])["z1"] - 0.01 else b["z0"] for b in ends]
    return {"x0": min(b["x0"] for b in ends), "x1": max(b["x1"] for b in ends),
            "y0": min(b["y0"] for b in ends), "y1": max(b["y1"] for b in ends),
            "z0": min(faces), "z1": max(faces)}


def pad_points(comp):
    return [(p[0], p[1]) for p in comp["pads"]]


def bbox_centre(comp):
    b = comp["bbox"]
    return (b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2


FIELD_TERMINAL_REFS = ("J2", "J3")
# Degson DG127-5.08 drawing rev D0: screws 3.9 mm behind the wire-entry face; two ribs on the pin 1 side (towards the
# rail), the outer one within the case wall.
FIELD_TERMINAL = {"screw_from_face": 3.93, "rib": 0.6}


def field_terminals():
    """The 24 V (J2) and DALI (J3) terminal bodies."""
    boxes = {b["ref"]: b for b in part_boxes("body") if b["board"] == "main"}
    return [boxes[ref] for ref in FIELD_TERMINAL_REFS]


def terminal_holes():
    """KNX: one opening centred on the mated plug body. FIELD: the screws of J2 and J3, which face the right wall."""
    main = components("main")
    screws = []
    for body in field_terminals():
        for px, py, pin in main[body["ref"]]["pads"]:
            x, _, z = board_point("main", px, py)
            screws.append({"ref": body["ref"], "pin": pin, "x": x, "y": body["y1"] - FIELD_TERMINAL["screw_from_face"],
                           "z": z, "body_x1": body["x1"]})
    return {"KNX": [dict(zip(("x", "y", "z"), board_point("main", *bbox_centre(main["J1"]))))], "FIELD": screws}


WIRE_ENTRY_CLEARANCE = 0.2


def wire_entries():
    """Openings in the top wall that the terminals' wire-entry faces sit in, flush with the outside."""
    c = WIRE_ENTRY_CLEARANCE
    return [{"ref": b["ref"], "x0": b["x0"], "x1": b["x1"] + c, "z0": b["z0"] - FIELD_TERMINAL["rib"] - c,
             "z1": b["z1"] + c} for b in field_terminals()]


def layout_plan(board):
    return yaml.safe_load((REPO / "hardware/circuits/variants" / VARIANT / f"layout_{board}.yaml").read_text())


# WAGO 243-211 KNX plug, measured with calipers (2026-11-09): 11.5 mm along
# the pins, 10.2 mm along the wires and 10.2 mm along the pole pitch without
# the butterfly key; each socket 3.5 mm from the back (the face opposite the
# wire entries) and 2.5 mm from the key side. It seats on the PST 1,0 strip's
# 2.8 mm plastic body.
KNX_PLUG = {"along_pins": 11.5, "wire": 10.2, "pitch": 10.2, "socket_from_back": 3.5, "socket_from_key": 2.5,
            "seat": 2.8, "key_depth": 1.0}


def knx_plug(ref):
    """Mated plug on a PST strip as an enclosure box, its sockets on the pins
    and its wire entries facing -y: pins along +x, key on the -z side."""
    p = KNX_PLUG
    pins = [board_point("main", px, py) for px, py, _ in components("main")[ref]["pads"]]
    y1 = pins[0][1] + p["socket_from_back"]
    x0 = SPEC["boards"]["main"]["x"] + p["seat"]
    z0 = min(pz for _, _, pz in pins) - p["socket_from_key"]
    return {"board": "main", "ref": ref, "y0": y1 - p["wire"], "y1": y1, "through_front": False,
            "x0": x0, "x1": x0 + p["along_pins"], "z0": z0, "z1": z0 + p["pitch"]}


XIAO_BOARD_LENGTH = 21.0
XIAO_USB_OVERHANG = 1.37    # USB-C shell past the module's board edge (hardware/circuits/lib/gateway_3d/generate.py)
PART_AIR = 0.3
MIN_SKIN = 0.6
# v3 has one mated plug: J1 (KNX red/black). The field terminals J2 and J3 are
# fixed blocks, not plugs: their wires enter the top face directly.
PLUG_REFS_V3 = ("J1",)
SHOULDER_Z = dict.fromkeys(("bottom", "top"), SPEC["enclosure"]["shoulder_z"])
HIDDEN_D = max(SHOULDER_Z.values())
BASE_TOP_Z = min(SHOULDER_Z.values()) - WALL


def shoulder_of(y):
    return "bottom" if y < HIDDEN_H / 2 else "top"


def connector_faces():
    """Outer faces of the connector bodies at the case's top and bottom faces:
    the terminals' wire-entry faces and the KNX plug's underside."""
    return {**{b["ref"]: b["y1"] for b in field_terminals()}, "J1": knx_plug("J1")["y0"]}


def main_ribs():
    """Cover ribs behind a vertical main board, as enclosure (x, y, z) points
    on the board's back face (layout case.ribs, board coordinates)."""
    return [board_point("main", p["x"], p["y"], -SPEC["boards"]["main"]["thickness"])
            for p in layout_plan("main").get("case", {}).get("ribs", [])]


def front_posts():
    """Base posts in front of a vertical main board, as enclosure (x, y, z)
    points on the board's front face (layout case.front_posts)."""
    return [board_point("main", p["x"], p["y"])
            for p in layout_plan("main").get("case", {}).get("front_posts", [])]


def standoffs():
    """Standoffs from the cover's front wall onto the front of the UI board."""
    return [{**p, **dict(zip(("x", "y"), ui_to_enc(p["x"], p["y"])))}
            for p in layout_plan("ui")["case"]["standoffs"]]


def button_holes():
    ui = components("ui")
    return {name: dict(zip(("x", "y"), ui_to_enc(ui[ref]["x"], ui[ref]["y"])))
            for name, ref in (("PROG", "SW1"), ("RESET", "SW2"))}


def led_windows():
    ui = components("ui")
    holes = []
    for ref in ("D1", "D2", "D3"):
        pads = pad_points(ui[ref])
        cx = sum(x for x, _ in pads) / len(pads)
        cy = sum(y for _, y in pads) / len(pads)
        holes.append(dict(zip(("x", "y"), ui_to_enc(cx, cy))))
    return holes


def _oled(key):
    r = layout_plan("ui")["oled_module"][key]
    cx, cy = ui_to_enc(r["x"] + r["w"] / 2, r["y"] + r["h"] / 2)
    return {"cx": cx, "cy": cy, "w": r["w"], "h": r["h"]}


WINDOW_CLEARANCE = 0.2


def oled_window():
    """Window around the OLED glass, which sits flush in the front wall."""
    glass = _oled("glass")
    return dict(glass, w=glass["w"] + 2 * WINDOW_CLEARANCE, h=glass["h"] + 2 * WINDOW_CLEARANCE)


def oled_module():
    return _oled("outline")


THROUGH_FRONT = {"SW1", "SW2"}


PLUG_REFS = {("main", "J1")}

def with_usb_overhang(comp, box):
    """The XIAO's outline stretched over its USB-C shell; the shell faces +x of the board at -90 degrees."""
    if not comp["footprint"].startswith("XIAO_ESP32C6"):
        return box
    angle = math.radians(comp["rot"] + 90)
    reach = XIAO_BOARD_LENGTH / 2 + XIAO_USB_OVERHANG
    shell_x, shell_y = comp["x"] + reach * math.cos(angle), comp["y"] + reach * math.sin(angle)
    return {"x0": min(box["x0"], shell_x), "x1": max(box["x1"], shell_x),
            "y0": min(box["y0"], shell_y), "y1": max(box["y1"], shell_y)}


def part_boxes(outline="bbox"):
    """Every part as a box in enclosure coordinates: its outline (courtyard
    `bbox`, or the Fab-layer `body`) times its height, on the side it is
    mounted; the KNX strip as its mated plug."""
    boxes = []
    for board in SPEC["variants"][VARIANT]["boards"]:
        thick = SPEC["boards"][board]["thickness"]
        for ref, c in components(board).items():
            if (board, ref) in PLUG_REFS:
                boxes.append(knx_plug(ref))
                continue
            h = c["height"]
            n0, n1 = (-thick - h, -thick) if c["side"] == "back" else (0.0, h)
            b = with_usb_overhang(c, c.get(outline, c["bbox"]))
            boxes.append(span_box(board_point(board, b["x0"], b["y0"], n0),
                                  board_point(board, b["x1"], b["y1"], n1),
                                  board=board, ref=ref, through_front=board == "ui" and ref in THROUGH_FRONT))
    top = SPEC["front_ui"]["board_top_z"]
    module_z = top + OLED_HEADER_SPACER
    for ref, key, z0, z1, through in (("OLED board", "outline", module_z, module_z + OLED_MODULE_BOARD, False),
                                      ("OLED glass", "glass", module_z + OLED_MODULE_BOARD,
                                       module_z + OLED_MODULE_BOARD + OLED_PANEL, True)):
        r = _oled(key)
        boxes.append({"board": "ui", "ref": ref, "x0": r["cx"] - r["w"] / 2, "x1": r["cx"] + r["w"] / 2,
                      "y0": r["cy"] - r["h"] / 2, "y1": r["cy"] + r["h"] / 2, "z0": z0, "z1": z1,
                      "through_front": through})
    return boxes


def tall_front_parts():
    """Front-side parts of the vertical main board that reach closer than
    PART_AIR to the right wall (the XIAO's USB-C and the field terminal), with
    the outer x of the recess they need."""
    wall_in = WIDTH / 2 - WALL
    found = []
    for b in part_boxes():
        comp = components(b["board"]).get(b["ref"]) if b["board"] == "main" else None
        if comp is None or comp["side"] != "front" or b["x1"] <= wall_in - PART_AIR or b["ref"] in PLUG_REFS_V3:
            continue
        x1 = b["x1"] + PART_AIR
        if x1 > WIDTH / 2 - MIN_SKIN:
            raise ValueError(f"main {b['ref']} would leave less than {MIN_SKIN} mm of the right wall")
        found.append((b, x1))
    return found
