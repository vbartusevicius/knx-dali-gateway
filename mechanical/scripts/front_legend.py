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

    def path(self):
        raw = TextPath((0, 0), self.text, size=self.height, prop=FONT)
        ext = raw.get_extents()
        return raw.transformed(Affine2D().translate(self.x - ext.x0 - ext.width / 2,
                                                    self.y - ext.y0 - ext.height / 2))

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


def side_labels():
    """Connector names on the right side face: KNX above its plug pocket,
    24V and DALI below the 5-pole field terminal J3's screw holes, centred
    over their poles (+24V/0V = pins 4-5, DA1/DA2 = pins 1-2; pin 3 is the
    unpopulated NC barrier with no screwdriver hole — J3's pin order was
    mirrored in the 2026-12-26 placement so the front reads +24V, 0V, -,
    DA1, DA2 left to right). Label coordinates are (u, v) = (-z, y)."""
    above_pockets = be.plug_block().val().BoundingBox().ymax + SIDE_GAP + LABEL_H / 2
    p = be.plug_pocket("J1")
    labels = [Label("KNX", -(p["z0"] + p["z1"]) / 2, above_pockets, LABEL_H)]
    holes = ef.terminal_holes()["FIELD"]
    below = be.field_screw_holes_y()[0] - SIDE_GAP - LABEL_H / 2
    by_pin = {h["pin"]: h["z"] for h in holes}
    groups = {"24V": (by_pin["4"], by_pin["5"]), "DALI": (by_pin["1"], by_pin["2"])}
    for text, (za, zb) in groups.items():
        labels.append(Label(text, -(za + zb) / 2, below, LABEL_H))
    return labels
