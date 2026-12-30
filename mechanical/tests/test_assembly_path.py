"""Closing the case, checked along the way and not only in the final position: the cover with the UI board swings
shut over the populated main board and is then held by its tabs and two screws."""

import itertools
import math
import sys
from pathlib import Path

import cadquery as cq
import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "mechanical/scripts"))
import build_enclosure as be
import enclosure_features as ef

HINGE_AXIS = (-ef.WIDTH / 2, be.WALL)   # (x, z): the outer left edge of the base's floor
TOUCH = 0.05                           # mm3
ROUNDING = 0.02                        # mm, faces that touch are modelled 0.01 mm into each other
TAIL = 1.5                             # solder tails are trimmed to this length (assembly parts list)
REINFORCED = 5.5                       # mm, DALI to anything a user can touch (AGENTS.md)
CORE_TO_DALI = 3.1
FFC_LENGTH = 50.0
FFC_INSERTED = 3.5                     # mm of the cable inside each connector
UI_SLOT_CENTRE = (2.4, 16.2)           # board mm, layout_ui.yaml
GUIDE_OPENING = 15                     # degrees, "Assembly sequence" in README.md
DALI_PARTS = {"J3", "D16", "D17", "Q4", "Q7", "Q8", "R41"}   # those near the upper cover screw


def compound(boxes):
    return cq.Compound.makeCompound([be.box(b["x0"], b["x1"], b["y0"], b["y1"], b["z0"], b["z1"]).val() for b in boxes])


def overlap(a, b):
    solids = ((s.Volume(), s.BoundingBox()) for s in a.intersect(b).Solids())
    return sum(volume for volume, bb in solids if min(bb.xlen, bb.ylen, bb.zlen) > ROUNDING)


def solder_tails():
    back = ef.board_slab("main")["x0"]
    points = [ef.board_point("main", x, y) for c in ef.components("main").values() for x, y in c.get("tht_pads", [])]
    return [{"x0": back - TAIL, "x1": back, "y0": y - 0.6, "y1": y + 0.6, "z0": z - 0.6, "z1": z + 0.6} for _, y, z in points]


@pytest.fixture(scope="module")
def base():
    return be.build_base().val()


@pytest.fixture(scope="module")
def cover():
    return be.build_cover().val()


@pytest.fixture(scope="module")
def main_assembly():
    parts = [p for p in ef.part_boxes("body") if p["board"] == "main"]
    return compound([ef.board_slab("main"), *solder_tails(), *parts])


@pytest.fixture(scope="module")
def sliding_board():
    """The populated board without the KNX plug, which is pushed on from outside once the board is in."""
    parts = [p for p in ef.part_boxes("body") if p["board"] == "main" and p["ref"] != "J1"]
    return compound([ef.board_slab("main"), *solder_tails(), *parts])


@pytest.fixture(scope="module")
def ui_assembly():
    return compound([*ef.board_slabs("ui"), *(p for p in ef.part_boxes("body") if p["board"] == "ui")])


def swung(shape, degrees):
    x, z = HINGE_AXIS
    return shape.rotate(cq.Vector(x, 0, z), cq.Vector(x, 1, z), -degrees)


@pytest.mark.parametrize("degrees", [0, 0.25, 0.5, 1, 2, 3, 4, 6, 8, 11, 15, 20, 25, 30])
def test_cover_with_ui_board_swings_shut_over_the_main_board(base, cover, main_assembly, ui_assembly, degrees):
    turned, ui = swung(cover, degrees), swung(ui_assembly, degrees)
    assert overlap(turned, base) < TOUCH
    assert overlap(turned, main_assembly) < TOUCH
    assert overlap(ui, base) < TOUCH
    assert overlap(ui, main_assembly) < TOUCH


def ffc_length_needed(degrees):
    """Shortest way from main J4 over L3 and round the board's front edge to the tilted UI board, both ends inserted."""
    parts = {(p["board"], p["ref"]): p for p in ef.part_boxes("body")}
    j4, coil, j1, board = parts["main", "J4"], parts["main", "L3"], parts["ui", "J1"], ef.board_slab("main")
    slot_x, slot_y = ef.ui_to_enc(*UI_SLOT_CENTRE)
    slot = swung(cq.Vertex.makeVertex(slot_x, 0, be.UI_BOARD_Z), degrees)
    path = [((j4["x0"] + j4["x1"]) / 2, j4["z1"]), (coil["x1"], coil["z0"]), (coil["x1"], coil["z1"]),
            (board["x1"], board["z1"]), (slot.X, slot.Z)]
    run = math.hypot(sum(math.dist(a, b) for a, b in itertools.pairwise(path)), slot_y - (j4["y0"] + j4["y1"]) / 2)
    return run + be.UI_BOARD_TOP_Z - be.UI_BOARD_Z + abs(j1["x0"] - slot_x) + 2 * FFC_INSERTED


def test_flat_cable_reaches_while_the_board_slides_in():
    """J4 is out of reach in the base, so the cable is locked first and the cover travels with the board."""
    assert ffc_length_needed(GUIDE_OPENING) <= FFC_LENGTH - 2.0
    assert ffc_length_needed(30) > FFC_LENGTH   # why the guide limits the angle


def test_open_cover_lifts_off_the_hinge(base, cover):
    assert overlap(swung(cover, 30).translate(cq.Vector(0, 0, 5)), base) < TOUCH


@pytest.mark.parametrize("aside", [0, 0.5, 1, 2, 4, 8, 12, 16, 20])
def test_main_board_slides_into_the_base_from_the_left(base, sliding_board, aside):
    assert overlap(sliding_board.translate(cq.Vector(-aside, 0, 0)), base) < TOUCH


def test_terminal_slot_is_closed_beside_the_terminal(base, cover):
    """The slot the board slides in through must not leave a hole to the DALI and 24 V parts."""
    for slot in ef.wire_entries():
        for x in (-8.5, -7.0, slot["x0"] - 0.6):
            for z in (slot["z0"] + 0.5, (slot["z0"] + slot["z1"]) / 2, slot["z1"] - 1.5):
                point = cq.Vector(x, ef.HIDDEN_H - be.WALL / 2, z)
                assert cover.isInside(point) and not base.isInside(point), (x, z)


def test_closed_cover_wall_cannot_be_pushed_off_to_the_left(base, cover):
    """A screwdriver in a terminal pushes the board and the cover's wall towards -x."""
    pushed = cover.translate(cq.Vector(-0.6, 0, 0))
    held = [s.BoundingBox() for s in base.intersect(pushed).Solids() if s.Volume() > 0.05]
    for y0, y1 in be.HINGE["ys"]:
        assert any(b.zmax < be.WALL + 0.1 and b.ymin >= y0 - 0.1 and b.ymax <= y1 + 0.1 for b in held), (y0, y1)


@pytest.mark.parametrize(("x", "y"), be.COVER_SCREW["at"])
def test_cover_screws_line_up_and_can_be_driven_from_the_front(base, cover, x, y):
    c = be.COVER_SCREW
    top, tip = ef.BASE_TOP_Z - c["pad"], ef.BASE_TOP_Z - c["length"]
    shank = be.cylinder(x, y, tip, ef.BASE_TOP_Z, 1.6).val()
    assert overlap(shank, base) < TOUCH and overlap(shank, cover) < TOUCH
    assert overlap(be.cylinder(x, y, tip, top, 2.0).val(), base) > 2.0, "the thread finds too little plastic"
    ring = be.cylinder(x, y, tip, top - 0.1, c["pilot"] + 2 * 0.9).val().cut(be.cylinder(x, y, tip - 1, top + 1, c["pilot"]).val())
    assert overlap(ring, base) == pytest.approx(ring.Volume(), rel=0.01), "less than 0.9 mm of wall round the pilot"
    seat = be.cylinder(x, y, ef.BASE_TOP_Z - 0.5, ef.BASE_TOP_Z - 0.01, 4.0).val().cut(be.cylinder(x, y, 0, 99, c["clearance"]).val())
    assert overlap(seat, cover) == pytest.approx(seat.Volume(), rel=0.01), "the head has no seat"
    driver = be.cylinder(x, y, ef.BASE_TOP_Z + 0.01, ef.TOTAL_D + 20, 4.0).val()
    assert overlap(driver, cover) < TOUCH


def test_cover_screws_keep_the_reinforced_distance_from_dali():
    """T1's bare core counts as a conductor 3.1 mm from DALI copper (layout_main.yaml); the screw heads can be touched."""
    c = be.COVER_SCREW
    boxes = [b for b in ef.part_boxes("body") if b["board"] == "main"]
    t1 = compound(b for b in boxes if b["ref"] == "T1")
    dali = compound(b for b in boxes if b["ref"] in DALI_PARTS)
    for x, y in c["at"]:
        screw = be.cylinder(x, y, ef.BASE_TOP_Z - c["length"], ef.BASE_TOP_Z, 2.0).val()
        assert CORE_TO_DALI + screw.distance(t1) >= REINFORCED
        assert screw.distance(dali) >= REINFORCED
