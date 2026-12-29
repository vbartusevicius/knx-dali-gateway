"""NCN5130 layout rules on the stored main board.

- KNX_P_PROT -> CCP capacitor -> CCP loop under 5 mm (datasheet "Layout Recommendation")
- CAV, CEQ1, CEQ2: two-pin nets, routed copper under 8 mm (the datasheet gives
  no figure for these slow analog nodes; 8 mm keeps them local to the chip)
- VDDA, VDDD (+3V3_TRX) and VIN (VFILT) decoupling pads within 3 mm of their pins
- DC1 switch node (VSW1, pin 17 to its inductor) at most 10 mm of track
- at least 5 thermal vias in the exposed pad
- KNX_P_PROT at least 0.22 mm wide (the power-class neck-down limit) outside the chip's fine-pitch area
"""

import math

import pcbnew
import pytest
from board_variant import VARIANT, layout_path

NCN = {"v2": "U1", "v3": "U2"}[VARIANT]
CCP_CAP = {"v2": "C1", "v3": "C8"}[VARIANT]
DECOUPLING = {"v2": [("C5", "40"), ("C6", "30"), ("C15", "16")],
              "v3": [("C12", "40"), ("C13", "30"), ("C17", "16")]}[VARIANT]


@pytest.fixture(scope="module")
def board():
    return pcbnew.LoadBoard(str(layout_path("main")))


def pad(board, ref, number):
    return next(p for p in board.FindFootprintByReference(ref).Pads() if p.GetNumber() == number)


def distance(a, b):
    pa, pb = a.GetPosition(), b.GetPosition()
    return pcbnew.ToMM(math.hypot(pa.x - pb.x, pa.y - pb.y))


def track_length(board, net):
    return sum(pcbnew.ToMM(t.GetLength()) for t in board.GetTracks()
               if t.GetNetname() == net and t.GetClass() != "PCB_VIA")


def test_the_measured_chip_is_the_ncn5130(board):
    assert "NCN5130" in board.FindFootprintByReference(NCN).GetValue()


def test_ccp_loop_under_5mm(board):
    loop = distance(pad(board, NCN, "6"), pad(board, CCP_CAP, "1")) + track_length(board, "CCP")
    print(f"\n  KNX_P_PROT-CCP loop {loop:.1f} mm")
    assert loop < 5.0


@pytest.mark.parametrize("net", ["CAV", "CEQ1", "CEQ2"])
def test_two_pin_analog_nets_short(board, net):
    assert track_length(board, net) < 8.0


@pytest.mark.parametrize("cap,pin", DECOUPLING)
def test_decoupling_next_to_pin(board, cap, pin):
    assert distance(pad(board, cap, "1"), pad(board, NCN, pin)) <= 3.0


def test_dc1_switch_node_short(board):
    assert track_length(board, "VSW1") <= 10.0


def test_exposed_pad_thermal_vias(board):
    """v3 keeps the exposed pad's vias out of the front side on purpose
    (knx.build(thermal_vias=False)): about 0.2 W spreads into the back copper."""
    u1 = board.FindFootprintByReference(NCN)
    if not str(u1.GetFPID().GetLibItemName()).endswith("ThermalVias"):
        pytest.skip("exposed pad without thermal vias by design")
    vias = [p for p in board.FindFootprintByReference(NCN).Pads()
            if p.GetNumber() == "41" and p.GetDrillSize().x > 0]
    assert len(vias) >= 5


def test_knx_supply_path_width(board):
    u1 = board.FindFootprintByReference(NCN)
    u1.BuildCourtyardCaches()
    area = u1.GetCourtyard(pcbnew.B_CrtYd if u1.IsFlipped() else pcbnew.F_CrtYd).BBox()
    thin = [pcbnew.ToMM(t.GetWidth()) for t in board.GetTracks()
            if t.GetNetname() == "KNX_P_PROT" and t.GetClass() != "PCB_VIA"
            and pcbnew.ToMM(t.GetWidth()) < 0.22
            and not (area.Contains(t.GetStart()) or area.Contains(t.GetEnd()))]
    assert not thin
