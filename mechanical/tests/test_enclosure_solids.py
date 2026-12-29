"""Exact solid checks of the assembled case (base + cover) against the boards.

test_enclosure_probe.py samples points; these tests intersect real solids, so
thin interferences (a board 0.1 mm wider than its slot, a diode 0.4 mm into a
wall) fail too. Part bodies use the layout heights, which test_fit.py holds at
or above the datasheet maxima in hardware/product/package_heights.yaml; solder
tails use the same table.
"""

import math
import sys
from pathlib import Path

import cadquery as cq
import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "mechanical/scripts"))
import build_enclosure as be
import enclosure_features as ef

SPEC = ef.SPEC
BOARDS = SPEC["variants"][ef.VARIANT]["boards"]
PACKAGES = yaml.safe_load((REPO / "hardware/product/package_heights.yaml").read_text())
TRIM_THT_TO = SPEC.get("assembly", {}).get("trim_tht_to")
TOLERANCE_MM3 = 1e-2
TAIL_DIAMETER = 1.6
CONTACT_GAP = 0.2


@pytest.fixture(scope="module")
def case():
    return be.build_base().union(be.build_cover())


@pytest.fixture(scope="module")
def cover():
    return be.build_cover()


def overlap(a, b):
    try:
        return a.intersect(b).val().Volume()
    except (ValueError, IndexError):
        return 0.0


def solid(b):
    return be.box(b["x0"], b["x1"], b["y0"], b["y1"], b["z0"], b["z1"])


def collisions(case, boxes):
    return {b["ref"]: round(v, 3) for b in boxes
            if b["x1"] > b["x0"] and b["y1"] > b["y0"] and b["z1"] > b["z0"]
            for v in [overlap(solid(b), case)] if v > TOLERANCE_MM3}


@pytest.mark.parametrize("board", BOARDS)
def test_no_case_material_inside_a_board(case, board):
    hits = [round(overlap(solid(s), case), 3) for s in ef.board_slabs(board)]
    assert not [v for v in hits if v > TOLERANCE_MM3], hits


def test_case_misses_every_part_body(case):
    boxes = [b for b in ef.part_boxes("body") if not b.get("through_front")]
    assert not collisions(case, boxes)


def test_part_collision_check_catches_a_buried_part(case):
    wall = {"ref": "probe", "x0": -ef.WIDTH / 2 + 0.2, "x1": -ef.WIDTH / 2 + 1.0, "y0": 20, "y1": 22, "z0": 10, "z1": 12}
    assert collisions(case, [wall]) == {"probe": pytest.approx(3.2, abs=0.01)}


def tail_length(footprint, board):
    tail = PACKAGES.get(footprint, {}).get("tail_max")
    if tail is None:
        return None
    if TRIM_THT_TO is not None:
        return min(tail - SPEC["boards"][board]["thickness"], TRIM_THT_TO)
    return tail - SPEC["boards"][board]["thickness"]


def tail_boxes():
    boxes = []
    for board in BOARDS:
        thick = SPEC["boards"][board]["thickness"]
        for ref, c in ef.components(board).items():
            length = tail_length(c["footprint"].split(":")[-1], board)
            if not length:
                continue
            r = TAIL_DIAMETER / 2
            n0, n1 = (0.0, length) if c["side"] == "back" else (-thick - length, -thick)
            for px, py in c["tht_pads"]:
                boxes.append(dict(ef.span_box(ef.board_point(board, px - r, py - r, n0),
                                              ef.board_point(board, px + r, py + r, n1)),
                                  ref=f"{board}/{ref}@{px:.1f},{py:.1f}"))
    return boxes


def test_solder_tails_clear_the_case(case):
    """Through-hole leads stick out of the far side of the board; after the
    trim the variant's assembly list asks for, they must not touch the case."""
    assert not collisions(case, tail_boxes())


def faces_touching(case, board):
    """Case contacts within CONTACT_GAP of the board's back face, as (y, z)."""
    cfg = SPEC["boards"][board]
    back = cfg["x"] - cfg["thickness"]
    contacts = []
    for s in ef.board_slabs(board):
        probe = be.box(back - CONTACT_GAP, back, s["y0"], s["y1"], s["z0"], s["z1"])
        try:
            found = probe.intersect(case).val().Solids()
        except (ValueError, IndexError):
            found = []
        contacts += [(sol.Center().y, sol.Center().z) for sol in found if sol.Volume() > TOLERANCE_MM3]
    return contacts


def test_vertical_main_board_is_backed_by_the_case_over_its_area(case):
    """The plug pins push the board towards the cover; ribs on the cover must
    take that load near all four corners instead of parts or solder joints."""
    contacts = faces_touching(case, "main")
    slab = ef.board_slab("main")
    mid_y, mid_z = (slab["y0"] + slab["y1"]) / 2, (slab["z0"] + slab["z1"]) / 2
    quadrants = {(y > mid_y, z > mid_z) for y, z in contacts}
    assert len(quadrants) == 4, contacts


# Omron B3U-1000P: height 1.6 +0.15/-0.1 mm, pretravel 0.15 +0.2/-0.1 mm, button 1.5 mm wide
SWITCH_TOP_MAX, SWITCH_TOP_MIN, SWITCH_TRAVEL_MAX, SWITCH_BUTTON_D = 1.75, 1.5, 0.35, 1.5
STRAIN_MAX = 0.025  # PA12 flexure, repeated use


def lever(cover, hole, strain=0.0):
    """One button's lever cut out of the finished cover, bent by a finger on its pad until its root reaches strain.
    A cantilever loaded at its end a sinks by k x^2 (3a - x) / 3 and tilts by k x (2a - x) at x, k = strain / (a t);
    near the switch that equals turning about a line sink / tilt back from it. A plate model with the slots and the
    recess gave slightly more travel, so this errs on the safe side."""
    t = be.BUTTON_TAB
    root, pad_x = be.button_lever_root(hole), be.button_pad_x(hole)
    a, x = abs(root - pad_x), abs(root - hole["x"])
    k = strain / (a * t["thickness"])
    tilt, back = k * x * (2 * a - x), x * (3 * a - x) / (3 * (2 * a - x))
    inside = cq.Vector(hole["x"], hole["y"], be.TOTAL_D - t["thickness"] / 2)
    around = cover.intersect(be.button_lever(hole, t["slot"] / 2, be.UI_BOARD_TOP_Z, be.TOTAL_D + 2))
    part = cq.Workplane(obj=next(s for s in around.solids().vals() if s.isInside(inside)))
    side = math.copysign(1, hole["x"])
    pivot = (hole["x"] + side * back, hole["y"], inside.z)
    return part.rotate(pivot, (pivot[0], pivot[1] - side, pivot[2]), math.degrees(tilt))


def switch_button(hole, top):
    return be.cylinder(hole["x"], hole["y"], be.UI_BOARD_TOP_Z, be.UI_BOARD_TOP_Z + top, SWITCH_BUTTON_D)


def shared_volume(a, b):
    return sum(s.Volume() for s in a.intersect(b).solids().vals())


@pytest.mark.parametrize("name", ["PROG", "RESET"])
def test_a_finger_can_press_each_button(cover, name):
    hole = ef.button_holes()[name]
    pressed = switch_button(hole, SWITCH_TOP_MIN - SWITCH_TRAVEL_MAX)
    assert shared_volume(pressed, lever(cover, hole, STRAIN_MAX)) > 0.001, "the lever strains too far before the switch closes"
    assert shared_volume(switch_button(hole, SWITCH_TOP_MAX), cover) == 0, "the cover holds the button down"


@pytest.mark.parametrize("name", ["PROG", "RESET"])
def test_each_lever_is_free_except_at_its_root(cover, name):
    hole, t = ef.button_holes()[name], be.BUTTON_TAB
    z0, z1 = be.UI_BOARD_TOP_Z + SWITCH_TOP_MAX, be.TOTAL_D - t["thickness"]
    air = be.button_nub(hole, t["slot"] - 0.01, z0, z1).cut(be.button_nub(hole, 0.01, z0 - 1, z1 + 1))
    assert shared_volume(air, cover) < 0.001, "the plunger is close enough to fuse to its surroundings"
    collar = be.button_lever(hole, t["slot"] * 0.9, be.FRONT_INNER_Z, be.TOTAL_D).cut(
        be.button_lever(hole, t["slot"] * 0.1, be.FRONT_INNER_Z - 1, be.TOTAL_D + 1)).intersect(
        be.box(-be.INNER_W / 2, be.INNER_W / 2, 0, ef.HIDDEN_H, be.FRONT_INNER_Z, be.TOTAL_D))
    assert shared_volume(collar, cover) < 0.001, "the slot is not open all round"
    root = be.button_lever_root(hole)
    behind = be.TOTAL_D - t["thickness"] - be.MIN_PRINT_GAP / 2
    side = math.copysign(1, hole["x"])
    assert not cover.val().isInside(cq.Vector(root - side * 0.1, hole["y"], behind)), "the lever is fused to the side wall"
    assert cover.val().isInside(cq.Vector(root + side * 0.1, hole["y"], be.TOTAL_D - 0.3)), "no root"
    side_wall = be.box(*sorted((side * (be.INNER_W / 2 + 0.01), side * be.WIDTH / 2)), hole["y"] - 3, hole["y"] + 3,
                       be.TOTAL_D - t["thickness"], be.TOTAL_D)
    assert shared_volume(side_wall, cover) > 0.999 * side_wall.val().Volume(), "a slot shows in the side wall"
    assert be.WIDTH / 2 - abs(root) >= 0.6, "the side wall is too thin beside the root"


def test_the_two_levers_leave_a_web_between_them():
    t = be.BUTTON_TAB
    left, right = sorted(be.button_pad_x(h) for h in ef.button_holes().values())
    assert right - left - t["pad"] - 2 * t["slot"] >= 2.0
