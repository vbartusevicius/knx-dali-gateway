"""The router may neck a supply track at a tight spot, not over a long run."""

import sys
from collections import defaultdict
from pathlib import Path

import pcbnew
import pytest
from board_variant import BOARDS, layout_path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from layout import load_plan

PLANNED_MM = 0.3
NECK_MM = 0.75 * PLANNED_MM
LONGEST_NECK_MM = 5.0


@pytest.mark.parametrize("board", BOARDS)
def test_supply_tracks_neck_only_for_short_runs(board):
    supplies = [n for n in load_plan(board)["frame"]["power_nets"] if n.startswith(("+", "VIN"))]
    necked = defaultdict(float)
    for track in pcbnew.LoadBoard(str(layout_path(board))).GetTracks():
        if track.Type() == pcbnew.PCB_VIA_T or track.GetNetname() not in supplies:
            continue
        if pcbnew.ToMM(track.GetWidth()) < NECK_MM - 0.001:
            necked[track.GetNetname()] += pcbnew.ToMM(track.GetLength())
    too_long = {net: round(length, 1) for net, length in necked.items() if length > LONGEST_NECK_MM}
    assert not too_long, f"{board}: supply tracks below {NECK_MM} mm (net: total mm): {too_long}"
