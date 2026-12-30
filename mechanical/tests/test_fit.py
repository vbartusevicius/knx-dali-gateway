"""Board-to-enclosure fit, using the parts on the stored layouts.

Every part height is checked against the surface in front of or behind it,
every case opening must lie on the face it belongs to without overlapping
another, and the standoffs must miss the parts on the front of the UI board.
Each check has a negative case that must fail.
"""

import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "mechanical/scripts"))
import enclosure_features as ef

SPEC = ef.SPEC
WALL = SPEC["enclosure"]["wall"]
MIN_GAP = SPEC["checks"]["component_to_cover_min_gap"]
MAIN_THICK = SPEC["boards"]["main"]["thickness"]
UI_TOP_Z = SPEC["front_ui"]["board_top_z"]
FRONT_INNER_Z = ef.TOTAL_D - WALL
THROUGH_FRONT = ef.THROUGH_FRONT


def heights(board):
    plan = yaml.safe_load((REPO / f"hardware/circuits/variants/{ef.VARIANT}/layout_{board}.yaml").read_text())
    return plan["heights"]


def part_height(board, ref):
    h = heights(board)
    return h.get(ref, h["default"])


def main_part_limits(comp, height):
    """Return (top, limit) along the board normal for a main-board part."""
    if comp["side"] == "back":
        return -ef.WIDTH / 2 + WALL, SPEC["boards"]["main"]["x"] - MAIN_THICK - height
    return SPEC["boards"]["main"]["x"] + height, ef.WIDTH / 2 - WALL


def main_height_violations(comps, height_of):
    bad = []
    recessed = {b["ref"]: x1 for b, x1 in ef.tall_front_parts()}
    for ref, comp in comps.items():
        top, limit = main_part_limits(comp, height_of(ref))
        limit, gap = (recessed[ref], ef.PART_AIR) if ref in recessed else (limit, MIN_GAP)
        if comp["side"] == "back" and limit < top + gap - 1e-6:
            bad.append((ref, round(limit, 2), top))
        if comp["side"] == "front" and top > limit - gap + 1e-6:
            bad.append((ref, round(top, 2), limit))
    return bad


PACKAGES = yaml.safe_load((REPO / "hardware/product/package_heights.yaml").read_text())


def understated_heights(comps_by_board):
    return [(board, ref, c["height"], PACKAGES[fp]["body_max"])
            for board, comps in comps_by_board.items() for ref, c in comps.items()
            for fp in [c["footprint"].split(":")[-1]]
            if "body_max" in PACKAGES.get(fp, {}) and c["height"] < PACKAGES[fp]["body_max"] - 1e-6]


def test_modelled_heights_cover_the_package_maxima():
    """Every fit check uses the layout's height table; a part modelled lower
    than its datasheet maximum hides real collisions."""
    assert not understated_heights({b: ef.components(b) for b in SPEC["variants"][ef.VARIANT]["boards"]})


def test_height_check_catches_an_understated_sma_diode():
    comps = {"D1": {"footprint": "Diode_SMD:D_SMA", "height": 1.4}}
    assert understated_heights({"main": comps}) == [("main", "D1", 1.4, 2.44)]


def test_main_parts_have_air_to_floor_shoulders_and_ui_board():
    assert not main_height_violations(ef.components("main"), lambda r: part_height("main", r))


def test_main_height_check_catches_a_tall_part():
    comps = ef.components("main")
    target = "C4"
    assert main_height_violations(comps, lambda r: 30.0 if r == target else part_height("main", r))


def test_the_xiao_usb_connector_gets_a_wall_recess():
    """5.0 sockets + 2.5 header plastic + 4.5 XIAO reach past the inner wall face."""
    assert ef.SPEC["boards"]["main"]["x"] + part_height("main", "U12") > ef.WIDTH / 2 - WALL
    assert "U12" in {b["ref"] for b, _ in ef.tall_front_parts()}


def test_the_xiao_usb_shell_is_part_of_its_box():
    """The shell ends 1.37 mm past the module's board edge, towards the rail."""
    xiao = next(b for b in ef.part_boxes() if (b["board"], b["ref"]) == ("main", "U12"))
    centre_x = ef.components("main")["U12"]["x"]
    shell_z = ef.board_point("main", centre_x + ef.XIAO_BOARD_LENGTH / 2 + ef.XIAO_USB_OVERHANG, 0)[2]
    assert xiao["z0"] == pytest.approx(shell_z)


def test_ui_front_parts_stay_behind_front_wall():
    bad = [(ref, UI_TOP_Z + part_height("ui", ref)) for ref, c in ef.components("ui").items()
           if c["side"] == "front" and ref not in THROUGH_FRONT
           and UI_TOP_Z + part_height("ui", ref) > FRONT_INNER_Z - MIN_GAP + 1e-6]
    assert not bad


FLUSH_TOLERANCE = 0.25
PLUG_RECESS_MAX = 3.0


def test_connector_faces_flush_with_the_top_and_bottom_faces():
    faces = ef.connector_faces()
    assert all(abs(faces[ref] - ef.HIDDEN_H) <= FLUSH_TOLERANCE for ref in ("J2", "J3"))
    # the plug sits where its sockets meet the pins (measured WAGO 243-211),
    # wire entries a little inside the open bottom of its pocket
    assert 0 <= faces["J1"] <= PLUG_RECESS_MAX


def test_knx_plug_top_below_the_shoulder_face():
    plug_top = max(b["z1"] for b in ef.part_boxes() if (b["board"], b["ref"]) in ef.PLUG_REFS)
    assert 0 <= ef.SHOULDER_Z["bottom"] - plug_top <= 8.0


def openings():
    front = [dict(h, w=2.2, h_=2.2, face="front") for h in ef.led_windows()]
    front += [dict(h, w=2.6, h_=2.6, face="front") for h in ef.button_holes().values()]
    win = ef.oled_window()
    front.append({"x": win["cx"], "y": win["cy"], "w": win["w"], "h_": win["h"], "face": "front"})
    return front


FACES = {"front": (ef.FRONT_Y_START + WALL, ef.FRONT_Y_END - WALL)}


def opening_violations(items):
    bad = []
    half_w = ef.WIDTH / 2 - WALL
    for o in items:
        y0, y1 = FACES[o["face"]]
        if not (abs(o["x"]) + o["w"] / 2 <= half_w and y0 <= o["y"] - o["h_"] / 2
                and o["y"] + o["h_"] / 2 <= y1):
            bad.append(("off-face", o))
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            if a["face"] == b["face"] and abs(a["x"] - b["x"]) < (a["w"] + b["w"]) / 2 \
                    and abs(a["y"] - b["y"]) < (a["h_"] + b["h_"]) / 2:
                bad.append(("overlap", a, b))
    return bad


def test_openings_sit_on_their_faces_without_overlap():
    assert not opening_violations(openings())


def test_opening_check_catches_an_opening_outside_its_face():
    items = openings()
    items[0] = dict(items[0], y=FACES[items[0]["face"]][1] + 3)
    assert opening_violations(items)


def contact_collisions(points, comps, side, to_enc):
    """Case contact points must miss the parts on the side they touch and the
    soldered pin ends of through-hole parts on the other side."""
    hits = []
    for p in points:
        hx, hy = p["w"] / 2, p["h"] / 2
        for ref, c in comps.items():
            b = c["bbox"]
            (x0, y0), (x1, y1) = to_enc(b["x0"], b["y0"]), to_enc(b["x1"], b["y1"])
            if c["side"] == side and x0 < p["x"] + hx and p["x"] - hx < x1 \
                    and y0 < p["y"] + hy and p["y"] - hy < y1:
                hits.append(ref)
            pins = [to_enc(x, y) for x, y in c["tht_pads"]]
            if c["side"] != side and any(abs(x - p["x"]) < hx + PIN_RADIUS and abs(y - p["y"]) < hy + PIN_RADIUS
                                         for x, y in pins):
                hits.append(f"{ref} pins")
    return hits


PIN_RADIUS = 1.6


def test_standoffs_miss_parts_and_pins():
    assert not contact_collisions(ef.standoffs(), ef.components("ui"), "front", ef.ui_to_enc)


def test_contact_check_catches_a_support_under_a_terminal_pin():
    comps = ef.components("main")
    x, y = comps["J3"]["tht_pads"][0]
    support = {"x": x, "y": y, "w": 5.0, "h": 5.0}
    assert "J3 pins" in contact_collisions([support], comps, "back", lambda bx, by: (bx, by))


@pytest.mark.parametrize("ref,hole", [("SW1", "PROG"), ("SW2", "RESET")])
def test_button_holes_follow_the_buttons(ref, hole):
    sw = ef.components("ui")[ref]
    x, y = ef.ui_to_enc(sw["x"], sw["y"])
    h = ef.button_holes()[hole]
    assert abs(h["x"] - x) <= 0.01 and abs(h["y"] - y) <= 0.01


THROUGH_WALL = {"main": {"J1", "J2", "J3"}, "ui": set()}


def wall_crossings(board, comps):
    """Parts other than the connectors, which may pass through their case
    openings, must stay inside the walls. Back-side parts of a vertical main
    board may reach into the cover's left wall reliefs and front-side parts
    into the base's right wall reliefs, down to MIN_SKIN of wall plus
    PART_AIR."""
    half = ef.WIDTH / 2 - WALL
    relief = ef.WIDTH / 2 - ef.MIN_SKIN - ef.PART_AIR
    vertical = SPEC["boards"][board]["plane"] == "perpendicular-to-rail"
    low, high = (WALL, ef.HIDDEN_H - WALL) if board != "ui" else         (ef.FRONT_Y_START + WALL, ef.FRONT_Y_END - WALL)
    bad = []
    thick = SPEC["boards"][board]["thickness"]
    for ref, c in comps.items():
        if ref in THROUGH_WALL[board]:
            continue
        h = c["height"]
        n0, n1 = (-thick - h, -thick) if c["side"] == "back" else (0.0, h)
        b = ef.span_box(ef.board_point(board, c["bbox"]["x0"], c["bbox"]["y0"], n0),
                        ef.board_point(board, c["bbox"]["x1"], c["bbox"]["y1"], n1))
        left = relief if vertical and c["side"] == "back" else half
        right = relief if vertical and c["side"] == "front" else half
        if b["x0"] < -left - 1e-6 or b["x1"] > right + 1e-6 or b["y0"] < low - 1e-6 or b["y1"] > high + 1e-6:
            bad.append(ref)
    return bad


@pytest.mark.parametrize("board", ["main", "ui"])
def test_part_bodies_stay_inside_the_case_walls(board):
    assert not wall_crossings(board, ef.components(board))


def test_wall_check_catches_a_part_overhanging_the_top_edge():
    comps = ef.components("main")
    ref = "J4"
    over = dict(comps[ref], bbox=dict(comps[ref]["bbox"], y1=ef.MAIN_H + 1))
    assert wall_crossings("main", dict(comps, **{ref: over})) == [ref]


def slot_misses(slots, comps):
    misses = []
    for slot in slots:
        pads_z = [ef.board_point("main", x, y)[2] for x, y in ef.pad_points(comps[slot["ref"]])]
        if not (slot["z0"] <= min(pads_z) and max(pads_z) <= slot["z1"]
                and slot["x0"] >= SPEC["boards"]["main"]["x"] and slot["x1"] <= ef.WIDTH / 2):
            misses.append(slot["ref"])
    return misses


def test_wire_slots_face_the_terminal_wire_openings():
    assert not slot_misses(ef.wire_entries(), ef.components("main"))


def test_wire_slot_check_catches_a_slot_beside_the_terminal():
    slots = [dict(s, x0=s["x0"] + 12, x1=s["x1"] + 12) for s in ef.wire_entries()]
    assert slot_misses(slots, ef.components("main"))


CABLE_LENGTH = 101.6
CABLE_BEND_ALLOWANCE = 20.0


def connector_gap():
    j4 = ef.components("main")["J4"]
    j1 = ef.components("ui")["J1"]
    mx, my, mz = ef.board_point("main", j4["x"], j4["y"])
    ux, uy, uz = ef.board_point("ui", j1["x"], j1["y"])
    return ((mx - ux) ** 2 + (my - uy) ** 2 + (mz - uz) ** 2) ** 0.5


def test_ui_cable_reaches_with_slack():
    assert connector_gap() + CABLE_BEND_ALLOWANCE <= CABLE_LENGTH
