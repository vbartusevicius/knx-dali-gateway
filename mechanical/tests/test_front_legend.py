"""The connector names engraved into the right side: next to their connectors,
clear of each other, legible in a powder print and backed by solid wall."""

import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "mechanical/scripts"))
import build_enclosure as be
import cadquery as cq
import enclosure_features as ef
import front_legend as fl
import legend_color_model as lcm
from matplotlib.path import Path as MplPath


@pytest.fixture(scope="module")
def side():
    return fl.side_labels()


@pytest.fixture(scope="module")
def base():
    return be.build_base().val()


def overlaps(a, b, margin):
    return a[0] < b[2] + margin and b[0] < a[2] + margin and a[1] < b[3] + margin and b[1] < a[3] + margin


def test_labels_clear_each_other(side):
    """The first print's closely set labels read "DADA"."""
    assert not [(a.text, b.text) for i, a in enumerate(side) for b in side[i + 1:]
                if overlaps(a.box(), b.box(), fl.LABEL_SPACING)]


def test_label_spacing_check_catches_touching_labels():
    a, b = (fl.Label("DA", x, 0, fl.LABEL_H).box() for x in (0.0, 5.0))
    assert overlaps(a, b, fl.LABEL_SPACING)


PIXEL = 0.02


def raster(path):
    """Filled path on a PIXEL grid (even-odd, so letter counters stay open)."""
    ext = path.get_extents()
    xs = np.arange(ext.x0 - 0.5, ext.x1 + 0.5, PIXEL)
    ys = np.arange(ext.y0 - 0.5, ext.y1 + 0.5, PIXEL)
    gx, gy = np.meshgrid(xs, ys)
    points = np.column_stack([gx.ravel(), gy.ravel()])
    inside = np.zeros(len(points), dtype=bool)
    for ring in path.to_polygons(closed_only=True):
        if len(ring) > 3:
            inside ^= MplPath(ring).contains_points(points)
    return inside.reshape(gx.shape)


def opened(mask, radius):
    """Morphological opening with a disc: what a tool of that radius can fill."""
    r = round(radius / PIXEL)
    offsets = [(dy, dx) for dy in range(-r, r + 1) for dx in range(-r, r + 1) if dx * dx + dy * dy <= r * r]

    def shifted(m, dy, dx):
        out = np.zeros_like(m)
        out[max(dy, 0):m.shape[0] + min(dy, 0), max(dx, 0):m.shape[1] + min(dx, 0)] = \
            m[max(-dy, 0):m.shape[0] + min(-dy, 0), max(-dx, 0):m.shape[1] + min(-dx, 0)]
        return out

    eroded = np.ones_like(mask)
    for dy, dx in offsets:
        eroded &= shifted(mask, dy, dx)
    dilated = np.zeros_like(mask)
    for dy, dx in offsets:
        dilated |= shifted(eroded, dy, dx)
    return dilated & mask


def thin_fraction(path, stroke=fl.MIN_STROKE):
    """Share of the ink in strokes narrower than `stroke`, which a powder
    print (MJF / SLS) fills in or smears."""
    mask = raster(path)
    return 1 - opened(mask, stroke / 2).sum() / mask.sum()


def test_legend_text_is_big_enough_for_a_powder_print(side):
    """The first MJF print (2026-11-09) had 0.85-2.6 mm letters 0.3 mm deep: unreadable."""
    assert lcm.INLAY_DEPTH >= 0.6
    assert all(lb.height >= fl.MIN_TEXT_H for lb in side), [(lb.text, lb.height) for lb in side]


def test_legend_strokes_are_wide_enough_for_a_powder_print(side):
    thin = {lb.text: round(thin_fraction(lb.path()), 3) for lb in side}
    assert all(v <= 0.2 for v in thin.values()), thin


def test_stroke_check_catches_the_old_small_text():
    assert thin_fraction(fl.Label("STATUS", 0, 0, 0.85).path()) > 0.5


def ink_points(label, n=12):
    mask = raster(label.path())
    ext = label.path().get_extents()
    ink = opened(mask, fl.MIN_STROKE / 2)
    ink[1:-1, 1:-1] &= ink[:-2, 1:-1] & ink[2:, 1:-1] & ink[1:-1, :-2] & ink[1:-1, 2:]   # off the outline
    ys, xs = np.nonzero(ink)
    pick = np.linspace(0, len(xs) - 1, n).astype(int)
    return [(ext.x0 - 0.5 + xs[i] * PIXEL, ext.y0 - 0.5 + ys[i] * PIXEL) for i in pick]


def test_connector_names_sit_on_the_right_side_next_to_their_connectors(side):
    """KNX beside its plug, 24V and DALI under the field terminal J3's
    screw holes, each centred over its poles (not on the front)."""
    by_text = {lb.text: lb for lb in side}
    assert set(by_text) == {"KNX", "24V", "DALI"}
    pocket = be.plug_pocket("J1")
    z, _ = fl.side_to_enc(by_text["KNX"].x, by_text["KNX"].y)
    assert pocket["z0"] < z < pocket["z1"]
    assert by_text["KNX"].box()[1] > pocket["y1"], "KNX above its pocket"
    j3 = next(b for b in ef.part_boxes("body") if (b["board"], b["ref"]) == ("main", "J3"))
    by_pin = {h["pin"]: h["z"] for h in ef.terminal_holes()["FIELD"]}
    hole_y_min = be.field_screw_holes_y()[0]
    # J3 pin order mirrored 2026-12-26: 24V poles are pins 4-5, DALI pins 1-2.
    for text, pins in (("24V", ("4", "5")), ("DALI", ("1", "2"))):
        z, _ = fl.side_to_enc(by_text[text].x, by_text[text].y)
        lo, hi = sorted(by_pin[p] for p in pins)
        assert j3["z0"] < z < j3["z1"] and lo - 3 < z < hi + 3 and \
            by_text[text].box()[3] < hole_y_min, text


def test_connector_names_are_engraved_into_solid_wall(side, base):
    depth = lcm.INLAY_DEPTH
    for label in side:
        assert label.height >= fl.MIN_TEXT_H and thin_fraction(label.path()) <= 0.2, label.text
        u0, v0, u1, v1 = label.box()
        z_lo, z_hi = sorted((fl.side_to_enc(u0, v0)[0], fl.side_to_enc(u1, v1)[0]))
        assert 0 < z_lo and z_hi < ef.BASE_TOP_Z and 0 < v0 and v1 < ef.HIDDEN_H, label.text
        for u, v in ink_points(label):
            z, y = fl.side_to_enc(u, v)
            assert not base.isInside(cq.Vector(ef.WIDTH / 2 - depth / 2, y, z)), f"{label.text} not engraved"
        for i in range(5):
            for j in range(3):
                u, v = u0 + (u1 - u0) * i / 4, v0 + (v1 - v0) * j / 2
                z, y = fl.side_to_enc(u, v)
                assert base.isInside(cq.Vector(ef.WIDTH / 2 - depth - 0.3, y, z)), f"no wall behind {label.text}"
