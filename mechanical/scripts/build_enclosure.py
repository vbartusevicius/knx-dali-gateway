"""CadQuery enclosure for the gateway (1 DIN module), two printed parts.

base   rail side, z -5..shoulder: a TS35 channel in the 5 mm deep back
       (EN 60715: 35 +-0.3 between lips, 1 mm lips) with a fixed hook under
       the top lip and a sprung sliding latch under the bottom lip, released
       by levering a flat screwdriver in the slot at the bottom edge; open
       on the left side, where the vertical main board slides in against the
       plug block and the posts on the right side wall (KNX plug pocket,
       terminal screw holes).
cover  left side wall with ribs behind the main board, shoulder plates and the
       front protrusion (OLED window, button tabs, LED windows: a thin skin
       over each LED inside a baffle tube); the UI board snaps in from behind
       past four sprung hooks in the protrusion's side walls and rests against
       four standoffs.

Assembly: slide the main board into the base, plug the UI cable, snap the UI
board into the cover, hook the cover's three tabs into the base's floor,
swing it shut and fit its two M2 x 4 screws from the front.
Coordinates: x centred, y up from the bottom, z from the rail's front face.
"""

import math
import sys
from pathlib import Path

import cadquery as cq

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "mechanical/scripts"))
from enclosure_features import (
    BASE_TOP_Z,
    FRONT_Y_END,
    FRONT_Y_START,
    HIDDEN_H,
    MIN_SKIN,
    PART_AIR,
    PLUG_REFS_V3,
    SHOULDER_Z,
    SPEC,
    TOTAL_D,
    VARIANT,
    WIDTH,
    board_point,
    board_slab,
    button_holes,
    components,
    field_axes,
    front_posts,
    knx_plug,
    led_windows,
    main_ribs,
    oled_module,
    oled_window,
    part_boxes,
    standoffs,
    tall_front_parts,
    wire_entries,
)
from ui_stackup import compute_ui_stackup

WALL = SPEC["enclosure"]["wall"]
MAIN_THICK = SPEC["boards"]["main"]["thickness"]
STACK = compute_ui_stackup()
UI_BOARD_Z = STACK.board_z
UI_BOARD_TOP_Z = STACK.board_top_z
UI_W = SPEC["boards"]["ui"]["max_outline"]["width"]

INNER_W = WIDTH - 2 * WALL
INNER_H = HIDDEN_H - 2 * WALL
FRONT_INNER_Z = TOTAL_D - WALL

LED_WINDOW = 2.2
BAFFLE_WALL = 0.6   # >= 0.6 mm for a powder print; tubes 3.4 mm OD at 4.1 mm pitch
BUTTON_HOLE = 2.6
SCREW_HOLE = 4.0   # a 3.0 mm screwdriver or wire, plus the terminal's height tolerance
LIP = {"thickness": 1.2, "depth": 2.0}
SNAP = {"overlap": 0.5, "width": 6.0, "slot": 0.5, "hook_height": 1.8, "free_end_below_board": 1.8,
        "y": (FRONT_Y_START + 18, FRONT_Y_END - 12)}

BOARD_EDGE_CLEARANCE = 0.2
RIB = {"half_y": 0.4, "half_z": 1.5, "gap": 0.1}
# The finger bump on each button pad tells the two apart (user 2026-11-11):
# SW1 (left, SCROLL) keeps a plain round bump, SW2 (right, RESET) gets an X
# recessed into it, its bars running out through the rim. At ~2 mm a powder
# print rounds corners by 0.2-0.3 mm, so plain versus grooved is the
# contrast that survives, by eye and by touch.
BUTTON_MARK = {"SW1": "dot", "SW2": "cross"}
BUTTON_CROSS = {"bar": 0.5, "depth": 0.35}
BUTTON_TAB = {"pad": 2.6, "arm": 2.6, "recess": 0.9, "pad_inward": 1.1, "slot": 0.45, "thickness": 0.55, "nub": 1.6,
              "nub_inward": 1.6,  # pressing swings the nub 0.8 mm outwards; it must still cover the switch
              "nub_gap": 0.2,  # the switch may be 0.15 mm higher; a held button is a factory reset
              "boss": 2.0, "boss_height": 0.6, "boss_round": 0.2}

RAIL = {"centre": HIDDEN_H / 2, "slot": 35.4, "lip": 1.0, "clearance": 0.1}
BACK_DEPTH = 5.0
HOOK_REACH = 1.5
MIN_PRINT_GAP = 0.6       # MJF/SLS: narrower gaps between separate features fuse
LATCH_MAX_STRAIN = 0.025  # PA12 / PETG flexure, repeated use
LATCH = {"half_width": 1.8, "tab_half_width": 3.0, "gap": 0.7,
         "tab_bottom": -6.0, "beam": 0.6, "y0": 3.0, "skin": 1.0, "hole": (3.0, 1.6), "hole_y": -4.0,
         "travel": HOOK_REACH + 0.3}
LATCH["reach"] = min(16.0, WIDTH / 2 - LATCH["skin"] - LATCH["gap"])


def latch_leg_length(latch=LATCH):
    """Free length of one spring leg between its two turns."""
    return latch["reach"] - (latch["half_width"] + latch["gap"]) - 2 * latch["beam"]


def latch_strain(legs, latch=LATCH):
    """Peak bending strain of a fixed-guided leg when the bar travels its full
    release travel, shared equally by `legs` legs in series: 3 t d / L^2."""
    return 3 * latch["beam"] * (latch["travel"] / legs) / latch_leg_length(latch) ** 2


LATCH["legs"] = next(n for n in range(1, 40, 2) if latch_strain(n) <= LATCH_MAX_STRAIN)


def box(x0, x1, y0, y1, z0, z1):
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def cylinder(x, y, z0, z1, diameter):
    return cq.Workplane("XY").circle(diameter / 2).extrude(z1 - z0).translate((x, y, z0))


def rail_edges():
    return RAIL["centre"] - RAIL["slot"] / 2, RAIL["centre"] + RAIL["slot"] / 2


def lip_z():
    """z band behind a rail lip, where hooks reach."""
    top = -(RAIL["lip"] + RAIL["clearance"])
    return top - 1.5, top


def rail_blocks():
    """Back blocks above and below the rail channel, with the fixed hook
    under the rail's top lip; hook the device on here first."""
    low, high = rail_edges()
    back = -BACK_DEPTH
    blocks = box(-WIDTH / 2, WIDTH / 2, 0, low, back, 0).union(box(-WIDTH / 2, WIDTH / 2, high, HIDDEN_H, back, 0))
    reach = min(15.0, WIDTH / 2 - 1.0)
    hook = box(-reach, reach, high - HOOK_REACH, high, *lip_z())
    return blocks.union(hook)


def latch_parts():
    """Sliding latch under the rail's bottom lip. A bar carries the lip at its
    top; its lower end is a wider tab below the case with a hole facing the
    front for a flat screwdriver. On each side of the bar a serpentine spring
    of LATCH["legs"] legs in series (enough that no leg bends past
    LATCH_MAX_STRAIN over the release travel) springs it back. Every gap is at
    least MIN_PRINT_GAP so powder prints do not fuse the latch to the case."""
    low, _ = rail_edges()
    back = -BACK_DEPTH
    w, g, b, n = LATCH["half_width"], LATCH["gap"], LATCH["beam"], LATCH["legs"]
    reach, pitch, y0 = LATCH["reach"], b + g, LATCH["y0"]
    y_last = y0 + (n - 1) * pitch
    pocket = box(-w - g, w + g, LATCH["tab_bottom"] - 1, low + 1, back - 1, 0).union(
        box(-reach - g, reach + g, y0 - LATCH["travel"] - g, y_last + b + g, back - 1, 0))
    bar_z = (back, -g)
    tw = LATCH["tab_half_width"]
    latch = box(-w, w, LATCH["tab_bottom"], low - g, *bar_z).union(
        box(-tw, tw, LATCH["tab_bottom"], -g, *bar_z))
    lip = box(-w, w, low - g, low + HOOK_REACH, *lip_z())
    latch = latch.union(lip.edges("|X and <Z and >Y").chamfer(1.0))
    x_in = w + g
    for s in (-1, 1):
        for i in range(n):
            y = y0 + i * pitch
            start = w if i == 0 else x_in
            end = reach + g + 0.5 if i == n - 1 else reach
            latch = latch.union(box(*sorted((s * start, s * end)), y, y + b, *bar_z))
            if i < n - 1:
                x_turn = (reach - b, reach) if i % 2 == 0 else (x_in, x_in + b)
                latch = latch.union(box(*sorted((s * x_turn[0], s * x_turn[1])), y, y + pitch + b, *bar_z))
    hole_w, hole_h = LATCH["hole"]
    hole = box(-hole_w / 2, hole_w / 2, LATCH["hole_y"] - hole_h / 2, LATCH["hole_y"] + hole_h / 2, back - 1, 1)
    return pocket, latch.cut(hole)


FIT_CLEAR = 0.2   # per side, between the two printed parts
HINGE = {"ys": ((16.0, 23.0), (38.0, 45.0), (62.0, 69.0)), "x": (-7.2, -6.0), "foot": 1.6, "depth": 0.8, "pocket": 1.0}
# M2 x 4 pan head, self-tapping, head flush with the shoulder. The upper one sits over T1, whose core may carry DALI
# potential: its pilot hole must stay closed at the bottom, and a longer screw must not fit.
COVER_SCREW = {"at": ((4.9, 15.5), (3.1, 65.4)), "pilot": 1.7, "clearance": 2.3, "head": 4.2, "pad": 1.2, "length": 4.0,
               "half": 2.2, "spare": 0.2}


def hinge_tab_bodies():
    """Tabs on the rail-side edge of the cover's left wall that drop into pockets in the base's floor behind its left
    edge, so nothing pushed into a terminal can force the wall off. The cover swings about that edge, which lifts the
    tabs out."""
    x0, x1 = HINGE["x"]
    z_wall = WALL + FIT_CLEAR
    return [box(-INNER_W / 2 - 0.01, x1, y0, y1, z_wall, z_wall + HINGE["foot"])
            .union(box(x0, x1, y0, y1, WALL - HINGE["depth"], z_wall + 0.01)) for y0, y1 in HINGE["ys"]]


def hinge_pockets():
    x0, x1 = HINGE["x"]
    return [box(x0 - FIT_CLEAR, x1 + 0.3, y0 - PART_AIR, y1 + PART_AIR, WALL - HINGE["pocket"], WALL + 1)
            for y0, y1 in HINGE["ys"]]


def cover_screw_bosses():
    """Bosses under the cover's shoulders. The lower one is a block on the right wall, sloped below to print without
    supports. The upper one reaches its screw from below the J3 screwdriver holes, which cross the corner beside it."""
    c = COVER_SCREW
    top, wall = BASE_TOP_Z - c["pad"], INNER_W / 2 + 0.01
    (x, y), _ = c["at"]
    left, low = x - 2.0, top - c["length"]
    profile = cq.Workplane("XZ").polyline([(left, top), (wall, top), (wall, low - (wall - left)), (left, low)]).close()
    lower = profile.extrude(2 * c["half"]).translate((0, y + c["half"], 0))
    z0 = max(b["z1"] for b in part_boxes("body") if b["ref"] == "T1") + PART_AIR
    upper = box(-1.0, wall, 57.5, 62.3, z0, top).union(box(-1.0, 5.4, 62.2, 67.8, z0, top))
    pilots = [cylinder(px, py, top - (c["length"] - c["pad"]) - c["spare"], top + 1, c["pilot"]) for px, py in c["at"]]
    return [boss.cut(pilot) for boss, pilot in zip((lower, upper), pilots)]


def cover_screw_pads():
    c = COVER_SCREW
    return [box(x - c["half"], x + c["half"], y - c["half"], y + c["half"], BASE_TOP_Z - c["pad"], BASE_TOP_Z + 0.01)
            for x, y in c["at"]]


def cover_screw_holes():
    c = COVER_SCREW
    return [cylinder(x, y, BASE_TOP_Z - c["pad"] - 1, BASE_TOP_Z + 2, c["clearance"])
            .union(cylinder(x, y, BASE_TOP_Z, BASE_TOP_Z + 2, c["head"])) for x, y in c["at"]]


PLUG_CLEARANCE = 0.3
PLUG_KEY = {"depth": 1.4, "from_back": (1.0, 7.0)}
BOARD_SUPPORT_GAP = 0.1


def plug_pocket(ref):
    """The mated plug plus PLUG_CLEARANCE all round, open to the right side
    (+x, where the plug goes in) and to the bottom (-y, wire entries)."""
    p, c = knx_plug(ref), PLUG_CLEARANCE
    return {"x0": p["x0"], "y1": p["y1"] + c, "z0": p["z0"] - c, "z1": p["z1"] + c}


def strip_box(ref):
    """The PST strip's plastic body on the board front, with clearance."""
    b, c = components("main")[ref]["bbox"], PLUG_CLEARANCE
    (x0, y0, za), (_, y1, zb) = board_point("main", b["x0"], b["y0"]), board_point("main", b["x1"], b["y1"])
    return x0 - 0.01, knx_plug(ref)["x0"] + c, min(y0, y1) - c, max(y0, y1) + c, min(za, zb) - c, max(za, zb) + c


def plug_openings():
    """Each plug's pocket through the base (open to the right side and the
    bottom) and its key slot on the -z wall."""
    cuts = []
    for ref in PLUG_REFS_V3:
        p, back = plug_pocket(ref), knx_plug(ref)["y1"]
        cuts.append(box(p["x0"], WIDTH / 2 + 1, -1, p["y1"], p["z0"], p["z1"]))
        cuts.append(box(p["x0"], WIDTH / 2 + 1, back - PLUG_KEY["from_back"][1], back - PLUG_KEY["from_back"][0],
                        p["z0"] - PLUG_KEY["depth"], p["z0"] + 0.01))
    return cuts


def plug_block():
    """Block in the bottom-right corner of the base holding the plug pocket.
    Its left face stops 0.1 mm short of the main board's front, so the board
    rests on it instead of on its parts; the PST strips sit in recesses and
    every other front part gets PART_AIR. Each pocket has a slot on its -z wall
    for the plug's butterfly key (its exact y position is not measured, so the
    slot covers 1..7 mm below the plug's back)."""
    pockets = [plug_pocket(r) for r in PLUG_REFS_V3]
    x_board = SPEC["boards"]["main"]["x"]
    block = box(x_board + BOARD_SUPPORT_GAP, WIDTH / 2, 0.0, max(p["y1"] for p in pockets) + 1.2,
                WALL - 0.01, max(p["z1"] for p in pockets) + 1.0)
    for opening in plug_openings():
        block = block.cut(opening)
    for ref in PLUG_REFS_V3:
        block = block.cut(box(*strip_box(ref)))
    for b in part_boxes():
        comp = components("main").get(b["ref"]) if b["board"] == "main" else None
        if comp and comp["side"] == "front" and b["ref"] not in PLUG_REFS_V3:
            block = block.cut(box(b["x0"] - PART_AIR - 1, b["x1"] + PART_AIR, b["y0"] - PART_AIR, b["y1"] + PART_AIR,
                                  b["z0"] - PART_AIR, b["z1"] + PART_AIR))
    return block


def dovetail_zy(z_wall, y_mid, x0, x1, neck=2.6, flare=3.5, depth=1.1, sign=-1):
    """30-deg 'half-butterfly' dovetail keyway on a z_wall (sign=-1 for -z wall,
    sign=+1 for +z wall) of the right-facing plug pocket, extruded along +x."""
    pts = [(z_wall - sign * 0.1, y_mid - neck / 2), (z_wall + sign * depth, y_mid - flare / 2),
           (z_wall + sign * depth, y_mid + flare / 2), (z_wall - sign * 0.1, y_mid + neck / 2)]
    return (cq.Workplane("YZ", origin=(x0, 0, 0)).polyline([(y, z) for z, y in pts]).close()
            .extrude(x1 - x0))


def walls_clip(solid):
    """Keep only what lies inside the outer envelope."""
    return solid.intersect(box(-WIDTH / 2, WIDTH / 2, 0, HIDDEN_H, -BACK_DEPTH, BASE_TOP_Z))


def board_edge_reliefs():
    """Clearance in the base's bottom and top walls along the path of a
    vertical main board, which slides in from the open left side."""
    slab, c = board_slab("main"), BOARD_EDGE_CLEARANCE
    bands = [(slab["y0"] - c, WALL + 0.01)] if slab["y0"] - c < WALL else []
    bands += [(HIDDEN_H - WALL - 0.01, slab["y1"] + c)] if slab["y1"] + c > HIDDEN_H - WALL else []
    return [box(-WIDTH / 2 - 1, slab["x1"] + PART_AIR, y0, y1, slab["z0"] - PART_AIR, slab["z1"] + PART_AIR)
            for y0, y1 in bands]


def main_back_face_x():
    return SPEC["boards"]["main"]["x"] - MAIN_THICK


POST_HALF = 1.0


def post_bodies():
    """Base posts from the right wall to 0.1 mm short of the vertical main
    board's front face (layout case.front_posts)."""
    x0 = SPEC["boards"]["main"]["x"] + BOARD_SUPPORT_GAP
    return [box(x0, INNER_W / 2 + 0.01, y - POST_HALF, y + POST_HALF, z - POST_HALF, z + POST_HALF)
            for _, y, z in front_posts()]


def rib_bodies():
    """Ribs on the cover's left wall that back the vertical main board, so the
    plug insertion force goes into the case instead of parts and solder joints."""
    return [box(-INNER_W / 2 - 0.01, main_back_face_x() - RIB["gap"], y - RIB["half_y"], y + RIB["half_y"],
                z - RIB["half_z"], z + RIB["half_z"]) for _, y, z in main_ribs()]


def back_part_reliefs():
    """Channels in the cover's left wall over back-side parts of the vertical
    main board that reach closer than PART_AIR to the wall; open towards the
    front."""
    wall_in = -INNER_W / 2
    reliefs = []
    for b in part_boxes():
        comp = components(b["board"]).get(b["ref"]) if b["board"] == "main" else None
        if comp is None or comp["side"] != "back" or b["x0"] >= wall_in + PART_AIR:
            continue
        x0 = b["x0"] - PART_AIR
        if x0 < -WIDTH / 2 + MIN_SKIN:
            raise ValueError(f"main {b['ref']} would leave less than {MIN_SKIN} mm of the left wall")
        reliefs.append(box(x0, wall_in + 0.01, b["y0"] - PART_AIR, b["y1"] + PART_AIR,
                           b["z0"] - PART_AIR, BASE_TOP_Z + 0.01))
    return reliefs


def front_part_reliefs():
    """Recesses in the base's right wall over tall front-side parts; the board
    slides in along +x, so a local recess suffices."""
    return [box(INNER_W / 2 - 0.01, x1, b["y0"] - PART_AIR, b["y1"] + PART_AIR,
                b["z0"] - PART_AIR, min(b["z1"] + PART_AIR, BASE_TOP_Z))
            for b, x1 in tall_front_parts() if b["z0"] < BASE_TOP_Z]


def protrusion_part_reliefs():
    """Channels in the cover's right protrusion wall over tall front-side parts
    above the base; open towards the base because the cover slides on along -z."""
    return [box(INNER_W / 2 - 0.01, x1, b["y0"] - PART_AIR, b["y1"] + PART_AIR,
                BASE_TOP_Z - 0.01, b["z1"] + PART_AIR)
            for b, x1 in tall_front_parts() if b["z1"] > BASE_TOP_Z]


def terminal_reliefs():
    """Clearance in the cover's shoulder plate over a vertical-board terminal
    whose body reaches the plate (the DALI terminal overhangs the board edge)."""
    reliefs = []
    for s in wire_entries():
        body = next(b for b in part_boxes("body") if (b["board"], b["ref"]) == ("main", s["ref"]))
        if body["z1"] + PART_AIR > BASE_TOP_Z:
            reliefs.append(box(s["x0"], s["x1"], body["y0"] - PART_AIR, HIDDEN_H + 1, BASE_TOP_Z - 0.01,
                               body["z1"] + PART_AIR))
    return reliefs


def button_top_z(ref):
    return UI_BOARD_TOP_Z + components("ui")[ref]["height"]


def button_lever_root(hole):
    """x where the lever stops bending: the end of the recess behind the front skin, inside the side wall."""
    return math.copysign(INNER_W / 2 + BUTTON_TAB["recess"], hole["x"])


def button_pad_x(hole):
    """The finger pad sits nearer the middle than its switch, for a longer lever."""
    return hole["x"] - math.copysign(BUTTON_TAB["pad_inward"], hole["x"])


def button_tab_outline(hole, grow=0.0):
    """Front outline of a button's spring lever (or of its slot with grow = slot): a round pad (x, y, d) and an arm
    (x0, x1, y0, y1) that runs over the switch to the inner face of the side wall."""
    t = BUTTON_TAB
    x, y = button_pad_x(hole), hole["y"]
    return ((x, y, t["pad"] + 2 * grow),
            (*sorted((x, math.copysign(INNER_W / 2, hole["x"]))), y - t["arm"] / 2 - grow, y + t["arm"] / 2 + grow))


def button_lever(hole, grow, z0, z1):
    (cx, cy, d), (x0, x1, y0, y1) = button_tab_outline(hole, grow)
    return cylinder(cx, cy, z0, z1, d).union(box(x0, x1, y0, y1, z0, z1))


def button_nub(hole, grow, z0, z1):
    half = BUTTON_TAB["nub"] / 2 + grow
    inner = hole["x"] - math.copysign(BUTTON_TAB["nub_inward"] + grow, hole["x"])
    return box(*sorted((inner, hole["x"] + math.copysign(half, hole["x"]))), hole["y"] - half, hole["y"] + half, z0, z1)


def button_lever_cuts(hole):
    """Slot around the lever, the space behind it, and a recess that lets the skin beside the lever bend with it. The
    recess makes the lever longer without a slot showing in the side wall."""
    t = BUTTON_TAB
    tab_back = TOTAL_D - t["thickness"]
    z0, z1 = FRONT_INNER_Z - 1, TOTAL_D + 1
    slot = button_lever(hole, t["slot"], z0, z1).cut(button_lever(hole, 0.0, z0, z1))
    half = t["arm"] / 2 + t["slot"]
    recess = box(*sorted((math.copysign(INNER_W / 2 - 0.01, hole["x"]), button_lever_root(hole))),
                 hole["y"] - half, hole["y"] + half, tab_back - MIN_PRINT_GAP, tab_back)
    return [slot, button_lever(hole, 0.0, z0, tab_back), recess]


def button_cross(x, y, top_z):
    """X groove for a button bump whose top is top_z: two BUTTON_CROSS bars
    at +/-45 degrees, longer than the bump so they run out through its rim."""
    c = BUTTON_CROSS
    length = BUTTON_TAB["boss"] + 1.0
    z0 = top_z - c["depth"]
    bar = cq.Workplane("XY").box(length, c["bar"], c["depth"] + 1, centered=(True, True, False))
    return (bar.rotate((0, 0, 0), (0, 0, 1), 45).union(bar.rotate((0, 0, 0), (0, 0, 1), -45))
            .translate((x, y, z0)))


def button_tab(ref, hole):
    """Spring tab in the front wall over a button that does not reach the
    front face: the slot frees a pad and its arm, both thinned to BUTTON_TAB
    thickness; a rounded bump on the pad takes the finger and a plunger over
    the switch ends just above the actuator. Returns (cuts, bodies)."""
    t = BUTTON_TAB
    tab_back = TOTAL_D - t["thickness"]
    pad_x = button_pad_x(hole)
    bump = cylinder(pad_x, hole["y"], TOTAL_D - 0.01, TOTAL_D + t["boss_height"], t["boss"]) \
        .faces(">Z").edges().fillet(t["boss_round"])
    if BUTTON_MARK[ref] == "cross":
        bump = bump.cut(button_cross(pad_x, hole["y"], TOTAL_D + t["boss_height"]))
    plunger = button_nub(hole, 0.0, button_top_z(ref) + t["nub_gap"], tab_back + 0.01)
    return button_lever_cuts(hole), [plunger, bump]


FILLER_BEVEL = (3.0, 0.6)   # x, z: the bar's inner front edge rises by this much while the cover swings shut


def slot_filler_bodies():
    """Bars on the cover's left wall that close each terminal slot beside the terminal. The slot is open to the left
    because the terminal sits in the end wall and the populated board slides in along +x."""
    board_top = board_slab("main")["y1"]
    bodies = []
    for s in wire_entries():
        y0, y1 = board_top + BOARD_EDGE_CLEARANCE, HIDDEN_H
        z0, z1, x1 = s["z0"] + FIT_CLEAR, s["z1"] - FIT_CLEAR, s["x0"] - FIT_CLEAR
        run, drop = FILLER_BEVEL
        bevel = cq.Workplane("XZ").polyline([(x1 - run, z1), (x1 + 1, z1 - drop * (run + 1) / run), (x1 + 1, z1)]).close()
        bar = box(-WIDTH / 2, x1, y0, y1, z0, z1).cut(bevel.extrude(y1 - y0 + 2).translate((0, y1 + 1, 0)))
        bodies.append(bar.union(box(-WIDTH / 2, -INNER_W / 2, HIDDEN_H - WALL - 0.5, y0 + 0.01, z0, z1)))
    return bodies


def field_bore(axis):
    """Way through the case for a screwdriver or a wire into one pole of J3."""
    return cq.Solid.makeCylinder(SCREW_HOLE / 2, 2 * WIDTH, cq.Vector(*axis.start, axis.z),
                                 cq.Vector(*axis.direction, 0))


def field_screw_holes_y():
    """(lowest, highest) y of the J3 screwdriver holes on the outer right face."""
    axis = field_axes("screw")[0]
    half = SCREW_HOLE / 2 / axis.direction[0]
    return axis.at_x(WIDTH / 2) - half, axis.at_x(WIDTH / 2) + half


def build_base():
    shell = box(-WIDTH / 2, WIDTH / 2, 0, HIDDEN_H, 0, BASE_TOP_Z).cut(
        box(-INNER_W / 2, INNER_W / 2, WALL, HIDDEN_H - WALL, WALL, BASE_TOP_Z + 1))
    base = shell.union(rail_blocks())
    pocket, latch = latch_parts()
    base = base.cut(pocket).union(latch)
    for slot in wire_entries():
        base = base.cut(box(-WIDTH / 2 - 1, slot["x1"], HIDDEN_H - WALL - 1, HIDDEN_H + 1, slot["z0"], slot["z1"]))
    # J1 (KNX red/black): pins point +x, wire entries face down (-y); the
    # plug sits on its PST strip in a pocket open to the right side and
    # the bottom (plug_block). The left side is open so main slides in
    # along +x until its front face meets the block; the cover closes the
    # left wall.
    base = base.cut(box(-WIDTH / 2 - 1, -INNER_W / 2 + 0.01, WALL, HIDDEN_H - WALL, WALL, BASE_TOP_Z + 1))
    base = base.union(plug_block())
    for opening in plug_openings():
        base = base.cut(opening)
    # Three passive convection micro-louvers on top and bottom walls
    for vx in (-2.2, 0.0, 2.2):
        base = base.cut(box(vx - 0.45, vx + 0.45, -0.1, WALL + 0.1, 7.5, 12.5))
        base = base.cut(box(vx - 0.45, vx + 0.45, HIDDEN_H - WALL - 0.1, HIDDEN_H + 0.1, 7.5, 12.5))
    for boss in cover_screw_bosses():
        base = base.union(boss)
    for axis in field_axes("screw") + field_axes("wire"):
        base = base.cut(field_bore(axis))
    for body in post_bodies():
        base = base.union(walls_clip(body))
    for cut in hinge_pockets() + board_edge_reliefs() + front_part_reliefs():
        base = base.cut(cut)
    for cut in side_legend_cuts():
        base = base.cut(cut)
    return base


def side_legend_cuts():
    """Connector names (front_legend.side_labels) engraved INLAY_DEPTH into
    the base's right side face."""
    import front_legend
    import legend_color_model
    return [legend_color_model.inlay(label.path(), 0.0).rotate((0, 0, 0), (0, 1, 0), 90).translate((WIDTH / 2, 0, 0))
            for label in front_legend.side_labels()]


def standoff_bodies():
    """Standoff blocks from the front wall onto the UI board."""
    z1 = FRONT_INNER_Z + STACK.pocket_depth + 0.1
    bodies = [box(p["x"] - p["w"] / 2, p["x"] + p["w"] / 2, p["y"] - p["h"] / 2, p["y"] + p["h"] / 2,
                  UI_BOARD_TOP_Z, z1) for p in standoffs()]
    # Locating ledge just below the OLED panel's bottom edge (enc y 31.75), between the button levers
    bodies.append(box(-1.4, 1.4, 30.85, 31.65, FRONT_INNER_Z - 1.5, z1))
    return bodies


def baffle_bodies():
    """A tube around each LED from just above the UI board to the front wall,
    so its light reaches only its own thin window."""
    outer = LED_WINDOW + 2 * BAFFLE_WALL
    return [cylinder(w["x"], w["y"], STACK.baffle_bottom_z, FRONT_INNER_Z + 0.01, outer)
            .cut(cylinder(w["x"], w["y"], STACK.baffle_bottom_z - 1, FRONT_INNER_Z + 1, LED_WINDOW))
            for w in led_windows()]


def snap_geometry():
    """For each UI snap: the U-slot cut into a protrusion side wall and the
    tongue left inside it. The tongue is rooted near the front wall; its free
    end, behind the UI board, carries a hook with a ramp on the side the board
    comes from, so the board pushes the tongues outward, passes, and the
    hooks spring back behind its edges."""
    z_free = UI_BOARD_Z - SNAP["free_end_below_board"]
    z_root = FRONT_INNER_Z - 0.4
    half, s = SNAP["width"] / 2, SNAP["slot"]
    x_hook = UI_W / 2 - SNAP["overlap"]
    parts = []
    for y in SNAP["y"]:
        for side in (1, -1):
            wall = sorted((side * INNER_W / 2, side * WIDTH / 2))
            slot = box(wall[0] - 0.01, wall[1] + 0.01, y - half - s, y + half + s, z_free - s, z_root)
            tongue = box(*wall, y - half, y + half, z_free, z_root + 0.01)
            hook = box(*sorted((side * x_hook, side * INNER_W / 2)), y - half, y + half,
                       UI_BOARD_Z - SNAP["hook_height"], UI_BOARD_Z)
            ramp_edge = "|Y and <Z and " + ("<X" if side > 0 else ">X")
            parts.append((slot, tongue.union(hook.edges(ramp_edge).chamfer(SNAP["overlap"] + 0.3))))
    return parts


def snap_bodies():
    return [tongue for _, tongue in snap_geometry()]


LIP_BOND = {"over_wall": 0.6, "height": 1.2}


def lip_bodies():
    """Locating lip on the inside of the base's right side wall. It hangs
    0.15 mm inside the base wall, so a LIP_BOND bridge on top ties it into the
    cover's side wall along its whole length. It is interrupted where a part
    passes, at the screw bosses, at the board's posts and over the plug block."""
    x_out = INNER_W / 2 - 0.15
    z0 = BASE_TOP_Z - LIP["depth"]
    top = BASE_TOP_Z + LIP_BOND["height"]
    lip = box(x_out - LIP["thickness"], x_out, WALL + 1, HIDDEN_H - WALL - 1, z0, BASE_TOP_Z)
    bond = box(x_out - LIP["thickness"], INNER_W / 2 + LIP_BOND["over_wall"],
               WALL + 1, HIDDEN_H - WALL - 1, BASE_TOP_Z - 0.01, top)
    lip = lip.union(bond)
    reach = x_out - LIP["thickness"] - PART_AIR
    notches = [box(b["x0"] - PART_AIR, b["x1"] + PART_AIR, b["y0"] - PART_AIR, b["y1"] + PART_AIR, z0 - 1, top + 1)
                for b in part_boxes("body")
                if b["board"] == "main" and b["z1"] > z0 and (b["x1"] > reach or b["x0"] < -reach)]
    for blocker in cover_screw_bosses() + [post for post in post_bodies() if post.val().BoundingBox().zmax > z0]:
        b = blocker.val().BoundingBox()
        notches.append(box(-WIDTH / 2, WIDTH / 2, b.ymin - PART_AIR, b.ymax + PART_AIR, z0 - 1, BASE_TOP_Z))
    bb = plug_block().val().BoundingBox()
    notches.append(box(-WIDTH / 2, WIDTH / 2, -1, bb.ymax + PART_AIR, z0 - 1, top + 1))
    for notch in notches:
        lip = lip.cut(notch)
    return [lip]


def shoulder_plate(side):
    """Plate and skirt of one shoulder, from the base's top edge up to that
    shoulder's face; open towards the protrusion."""
    face = SHOULDER_Z[side]
    y0, y1 = (0, FRONT_Y_START) if side == "bottom" else (FRONT_Y_END, HIDDEN_H)
    inner_y = (WALL, FRONT_Y_START + 1) if side == "bottom" else (FRONT_Y_END - 1, HIDDEN_H - WALL)
    shell = box(-WIDTH / 2, WIDTH / 2, y0, y1, BASE_TOP_Z, face)
    return shell.cut(box(-INNER_W / 2, INNER_W / 2, *inner_y, BASE_TOP_Z - 1, face - WALL))


def build_cover():
    protrusion = box(-WIDTH / 2, WIDTH / 2, FRONT_Y_START, FRONT_Y_END, BASE_TOP_Z, TOTAL_D).cut(
        box(-INNER_W / 2, INNER_W / 2, FRONT_Y_START + WALL, FRONT_Y_END - WALL, BASE_TOP_Z - 1, FRONT_INNER_Z))
    cover = protrusion.union(shoulder_plate("bottom")).union(shoulder_plate("top"))
    cover = cover.union(box(-WIDTH / 2, -INNER_W / 2, WALL - 0.01, HIDDEN_H - WALL + 0.01, WALL, BASE_TOP_Z + 0.01))
    for relief in back_part_reliefs() + terminal_reliefs() + protrusion_part_reliefs():
        cover = cover.cut(relief)
    for body in lip_bodies() + standoff_bodies() + hinge_tab_bodies() + cover_screw_pads() + slot_filler_bodies() + baffle_bodies() + rib_bodies():
        cover = cover.union(body)
    for slot, tongue in snap_geometry():
        cover = cover.cut(slot).union(tongue)
    for axis in field_axes("screw"):
        cover = cover.cut(field_bore(axis))
    for hole in cover_screw_holes():
        cover = cover.cut(hole)
    front = (FRONT_INNER_Z - 1, TOTAL_D + 1)
    for w in led_windows():
        cover = cover.cut(cylinder(w["x"], w["y"], FRONT_INNER_Z - 1, TOTAL_D - STACK.led_skin_mm, LED_WINDOW))
    for ref, hole in zip(("SW1", "SW2"), button_holes().values()):
        if button_top_z(ref) < TOTAL_D:
            cuts, bodies = button_tab(ref, hole)
            for cut in cuts:
                cover = cover.cut(cut)
            for body in bodies:
                cover = cover.union(body)
        else:
            cover = cover.cut(cylinder(hole["x"], hole["y"], *front, BUTTON_HOLE))
    win, module = oled_window(), oled_module()
    cover = cover.cut(box(win["cx"] - win["w"] / 2, win["cx"] + win["w"] / 2,
                          win["cy"] - win["h"] / 2, win["cy"] + win["h"] / 2, *front))
    margin = 0.5
    pocket = box(module["cx"] - module["w"] / 2 - margin, module["cx"] + module["w"] / 2 + margin,
                 module["cy"] - module["h"] / 2 - margin, module["cy"] + module["h"] / 2 + margin,
                 FRONT_INNER_Z - 1, FRONT_INNER_Z + STACK.pocket_depth)
    for body in standoff_bodies():
        pocket = pocket.cut(body)
    return cover.cut(pocket)


def export_parts(out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, part in (("base", build_base()), ("cover", build_cover())):
        cq.exporters.export(part, str(out_dir / f"{name}.step"), cq.exporters.ExportTypes.STEP)
        cq.exporters.export(part, str(out_dir / f"{name}.stl"), cq.exporters.ExportTypes.STL)
        print(f"{name}: {name}.step + {name}.stl")


if __name__ == "__main__":
    export_parts(sys.argv[1] if len(sys.argv) > 1 else REPO / "mechanical/build" / VARIANT)
