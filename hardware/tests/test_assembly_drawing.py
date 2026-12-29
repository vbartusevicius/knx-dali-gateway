"""Hand-assembly drawing: every placed part appears on the page of its own side with its pin-1 or polarity mark, and
each release folder ships the PDF."""

import json
import sys

import pcbnew
import pytest
from board_variant import BOARDS, REPO, VARIANT, build_path, layout_path

sys.path.insert(0, str(REPO / "hardware/scripts"))
import assembly_drawing


@pytest.fixture(params=BOARDS)
def drawing(request, tmp_path):
    pdf = tmp_path / f"{request.param}_assembly.pdf"
    return request.param, assembly_drawing.write(request.param, pdf), pdf


def test_drawing_covers_every_part_on_its_own_side(drawing):
    board, drawn, pdf = drawing
    pcb = pcbnew.LoadBoard(str(layout_path(board)))
    sourced = {p["ref"] for p in json.loads(build_path(board, "parts.json").read_text())}
    expected = {fp.GetReference(): "bottom" if fp.IsFlipped() else "top"
                for fp in pcb.Footprints() if fp.Pads() and fp.GetReference() in sourced}
    assert {ref: part["side"] for ref, part in drawn.items()} == expected
    assert pdf.read_bytes().startswith(b"%PDF") and pdf.stat().st_size > 10_000


def test_every_polarised_part_has_its_mark(drawing):
    _board, drawn, _pdf = drawing
    assert not [ref for ref, part in drawn.items() if part["mark"] == "missing"]


@pytest.mark.parametrize("board", BOARDS)
def test_release_ships_the_assembly_drawing(board):
    pdf = REPO / "hardware/releases" / VARIANT / board / f"{board}_assembly.pdf"
    assert pdf.exists() and pdf.read_bytes().startswith(b"%PDF")
