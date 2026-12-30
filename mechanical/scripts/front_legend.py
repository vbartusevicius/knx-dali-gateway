"""Legend artwork: the connector names as outlined text, engraved into the
base's right side (side_labels). No separate SVG/PDF artwork is written
(user, 2026-11-11).
"""

from dataclasses import dataclass

import build_enclosure as be
import enclosure_features as ef
from matplotlib.textpath import TextPath
from matplotlib.transforms import Affine2D

# Smallest legend a powder print (MJF / SLS) keeps legible when recessed
# INLAY_DEPTH deep: 3 mm letters, whose DejaVu Sans Bold strokes are about 0.5 mm.
MIN_TEXT_H = 3.0
MIN_STROKE = 0.4
LABEL_H = 3.0
LABEL_SPACING = 1.0   # at 3 mm, closer labels read as one word
FONT = {"family": "DejaVu Sans", "weight": "bold"}


@dataclass
class Label:
    """One line of outlined text centred on (x, y)."""
    text: str
    x: float
    y: float
    height: float
    angle: float = 0.0   # 90 = reading upwards

    def path(self):
        raw = TextPath((0, 0), self.text, size=self.height, prop=FONT)
        ext = raw.get_extents()
        return raw.transformed(Affine2D().translate(self.x - ext.x0 - ext.width / 2, self.y - ext.y0 - ext.height / 2)
                               .rotate_deg_around(self.x, self.y, self.angle))

    def box(self):
        ext = self.path().get_extents()
        return ext.x0, ext.y0, ext.x1, ext.y1


# The 18 mm front face has no room for words at MIN_TEXT_H, and the flat buttons
# sit right under the OLED window, so the front carries no legend: the finger
# bumps tell the buttons apart, plain on SCROLL (left) and with a recessed X
# on RESET (right) (build_enclosure.BUTTON_MARK). The LED row (STATUS, KNX,
# DALI from left to right) is unmarked; the release README explains both. The
# connector names sit on the right side face next to their connectors
# (side_labels), engraved into the base.
SIDE_GAP = 1.5


def side_to_enc(u, v):
    """Right side face (x = WIDTH / 2), seen from the right with the device
    upright: u runs from the front towards the rail (-z), v up (+y)."""
    return -u, v


FIELD_POLES = {("J2", "2"): "24V", ("J2", "1"): "0V", ("J3", "2"): "DA", ("J3", "1"): "DA"}


def side_labels():
    """Connector names on the right side face: KNX above its plug pocket, each field terminal pole's name reading
    upwards below its screw hole, and DALI below its two poles. Label coordinates are (u, v) = (-z, y)."""
    above_pockets = be.plug_block().val().BoundingBox().ymax + SIDE_GAP + LABEL_H / 2
    p = be.plug_pocket("J1")
    labels = [Label("KNX", -(p["z0"] + p["z1"]) / 2, above_pockets, LABEL_H)]
    holes = ef.terminal_holes()["FIELD"]
    top = be.field_screw_holes_y()[0] - SIDE_GAP
    poles = []
    for hole in holes:
        label = Label(FIELD_POLES[hole["ref"], hole["pin"]], -hole["z"], 0.0, LABEL_H, angle=90)
        label.y = top - (label.box()[3] - label.box()[1]) / 2
        poles.append(label)
    dali = [label for label in poles if label.text == "DA"]
    below = min(label.box()[1] for label in dali) - SIDE_GAP - LABEL_H / 2
    return [*labels, *poles, Label("DALI", sum(label.x for label in dali) / len(dali), below, LABEL_H)]
