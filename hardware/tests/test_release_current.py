"""The newest committed release is what the current boards produce: its
KiCad files are the stored layouts, its JLCPCB and generic BOM and placement
files match a fresh, fully checked export, and every board and the panel ship
Gerbers with drills and netlist plus ODB++ for any board house. A board change therefore needs a new
release before anything is ordered."""

import csv
import filecmp
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "hardware/scripts"))
import fab_outputs
import release

LATEST = REPO / "hardware/releases" / release.RELEASE


def test_release_checks_live_supplier_data_by_default(monkeypatch):
    modes = []

    def check(pcb, parts, *, live):
        modes.append(live)
        return []

    monkeypatch.setattr(release.jlc_parts, "check_board", check)
    release.assembly_checks("ui")
    assert modes == [True]


@pytest.mark.parametrize("board", release.BOARDS)
def test_release_holds_the_stored_layout(board):
    for suffix in (".kicad_pcb", ".kicad_pro", ".kicad_dru"):
        stored = release.layout_path(board).with_suffix(suffix)
        assert filecmp.cmp(stored, LATEST / board / stored.name, shallow=False), f"{LATEST.name}/{board}/{stored.name}"


@pytest.mark.parametrize("board", release.BOARDS)
def test_release_assembly_files_match_a_fresh_export(board, tmp_path):
    release.assembly_files(board, tmp_path, release.assembly_checks(board, live=False))
    for name in (f"{board}_bom_jlc.csv", f"{board}_cpl_jlc.csv", f"{board}_hand_fit.csv"):
        assert (tmp_path / name).read_text() == (LATEST / board / name).read_text(), f"{LATEST.name}/{board}/{name}"


@pytest.mark.parametrize("board", release.BOARDS)
def test_release_generic_assembly_files_match_a_fresh_export(board, tmp_path):
    parts = {p["ref"]: p for p in release.parts(board)}
    fab_outputs.generic_assembly(release.layout_path(board), tmp_path, board, parts)
    for name in (f"{board}_bom.csv", f"{board}_cpl.csv"):
        assert (tmp_path / name).read_text() == (LATEST / board / name).read_text(), f"{LATEST.name}/{board}/{name}"


@pytest.mark.parametrize("folder", (*release.BOARDS, "panel"))
def test_release_has_files_for_any_board_house(folder):
    with zipfile.ZipFile(LATEST / folder / f"{folder}_gerbers.zip") as z:
        names = z.namelist()
    assert any(n.endswith("-Edge_Cuts.gbr") for n in names)
    assert any(n.endswith("-PTH.drl") for n in names) and any(n.endswith("-NPTH.drl") for n in names)
    assert f"{folder}.d356" in names
    with zipfile.ZipFile(LATEST / folder / f"{folder}_odb.zip") as z:
        odb = z.namelist()
    assert any(n.endswith("matrix/matrix") for n in odb), odb[:10]
    assert any("steps/" in n and n.endswith("/profile") for n in odb), odb[:10]
    for name in (f"{folder}_bom.csv", f"{folder}_cpl.csv"):
        assert (LATEST / folder / name).stat().st_size > 0


def test_release_order_files_match_a_fresh_export(tmp_path):
    release.order_files(tmp_path)
    names = ("order_lcsc.csv", "order_elsewhere.csv", "assembly_parts.csv")
    for name in names:
        assert (tmp_path / name).read_text() == (LATEST / name).read_text(), f"{LATEST.name}/{name}"
    assert sorted(p.name for p in LATEST.glob("*.csv")) == sorted(names), "only these order / parts lists"
    with open(LATEST / "order_lcsc.csv") as f:
        numbers = [line.split(",")[0] for line in f.readlines()[1:]]
    assert len(numbers) == len(set(numbers)), "one line per LCSC part"


def test_order_elsewhere_holds_only_electronics_lcsc_does_not_sell():
    with open(LATEST / "assembly_parts.csv") as f:
        kinds = {row["Item"]: row["Kind"] for row in csv.DictReader(f)}
    with open(LATEST / "order_elsewhere.csv") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        assert kinds[row["Item"]] == "electronics", row["Item"]
        assert "LCSC C" not in row["Part"] + row["TME"] + row["Source"], row["Item"]
        assert row["Mouser"] or row["Digi-Key"] or row["TME"] or row["Source"], row["Item"]


def test_ffc_cable_is_the_opposite_side_a_variant():
    import yaml

    items = yaml.safe_load((REPO / "hardware/circuits/variants" / release.VARIANT / "assembly_parts.yaml").read_text())
    row = next(item for item in items if item["item"] == "Main-to-UI FFC cable")
    assert row["contact_side"] == "opposite"
    assert "FC-0.5A-8P-50mm" in row["part"]
    assert "C5242661" in row["part"] + row.get("lcsc", "") + row.get("tme", "")
