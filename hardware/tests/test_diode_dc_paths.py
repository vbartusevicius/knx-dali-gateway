"""No supply may reach a switch node or a ground through forward-biased diodes
alone (zeners and TVS conduct forward too). Works on the routed board's pads:
KiCad diode footprints have the cathode on pad 1."""

import pcbnew
import pytest
from board_variant import VARIANT, layout_path

DIODE_FOOTPRINTS = ("D_SMA", "D_SMB", "D_SOD-123")
SUPPLIES = ("+24V", "+5V", "+3V3", "+3V3_TRX", "DALI_ISO16V", "VFILT")
PULLED_LOW = ("DALI_FLY_SW", "BUCK5_SW", "VSW1", "GND", "GNDK", "GNDD", "DALI_VISO_RTN")


def forward_edges(board):
    edges = {}
    for fp in board.Footprints():
        if str(fp.GetFPID().GetLibItemName()) not in DIODE_FOOTPRINTS:
            continue
        nets = {p.GetNumber(): p.GetNetname() for p in fp.Pads()}
        if "bidirectional" in fp.GetValue() or fp.GetValue().endswith("CA"):
            continue
        edges.setdefault(nets["2"], []).append((nets["1"], fp.GetReference()))
    return edges


def diode_path(edges, start, goals):
    stack, seen = [(start, [])], {start}
    while stack:
        net, path = stack.pop()
        for target, ref in edges.get(net, []):
            if target in goals:
                return [*path, ref], target
            if target not in seen:
                seen.add(target)
                stack.append((target, [*path, ref]))
    return None


@pytest.mark.skipif(VARIANT != "v3", reason="v3 supply topology")
@pytest.mark.parametrize("supply", SUPPLIES)
def test_no_supply_is_shorted_through_forward_diodes(supply):
    board = pcbnew.LoadBoard(str(layout_path("main")))
    assert board.FindNet(supply) is not None, f"{supply} is missing on the board"
    found = diode_path(forward_edges(board), supply, set(PULLED_LOW))
    assert found is None, f"{supply} conducts through {found[0]} into {found[1]}"
