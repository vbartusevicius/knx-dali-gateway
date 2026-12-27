"""Only low parts on the back of the v3 main board: the cover's left wall is
2.0 mm behind it (spec.yaml boards.main.x) and every part keeps 0.3 mm of air."""

import pcbnew
import pytest
import yaml
from board_variant import REPO, VARIANT, layout_path

BACK_MAX_MM = 1.7
HEIGHTS = yaml.safe_load((REPO / "hardware/product/package_heights.yaml").read_text())
LOW_WITHOUT_ENTRY = {"R_0805_2012Metric", "R_1210_3225Metric", "Crystal_SMD_5032-2Pin_5.0x3.2mm",
                     "WSON-8-1EP_4x4mm_P0.8mm_EP2.6x3mm_ThermalVias"}


@pytest.mark.skipif(VARIANT != "v3", reason="only v3 stands its main board against the case wall")
def test_back_side_carries_only_low_parts():
    tall = []
    for fp in pcbnew.LoadBoard(str(layout_path("main"))).Footprints():
        name = str(fp.GetFPID().GetLibItemName())
        if not fp.IsFlipped() or name in LOW_WITHOUT_ENTRY:
            continue
        height = HEIGHTS.get(name, {}).get("body_max")
        if height is None or height > BACK_MAX_MM:
            tall.append((fp.GetReference(), name, height))
    assert not tall
