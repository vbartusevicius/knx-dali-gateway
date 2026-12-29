"""The newest committed release is what the current boards produce: its
KiCad files are the stored layouts, its JLCPCB and generic BOM and placement
files match a fresh, fully checked export, and every board and the panel ship
Gerbers with drills and netlist plus ODB++ for any board house. A board change therefore needs a new
release before anything is ordered."""

import csv
import filecmp
import sys
import zipfile
from collections import Counter
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "hardware/scripts"))
import order_parts
import release

LATEST = REPO / "hardware/releases" / release.RELEASE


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
    release.generic_assembly_files(board, tmp_path)
    for name in (f"{board}_bom.csv", f"{board}_cpl.csv"):
        assert (tmp_path / name).read_text() == (LATEST / board / name).read_text(), f"{LATEST.name}/{board}/{name}"


@pytest.mark.parametrize("folder", (*release.BOARDS, "panel"))
def test_release_has_files_for_any_board_house(folder):
    with zipfile.ZipFile(LATEST / folder / f"{folder}_gerbers.zip") as z:
        names = z.namelist()
    assert any(n.endswith("-Edge_Cuts.gbr") for n in names)
    assert any(n.endswith("-PTH.drl") for n in names) and any(n.endswith("-NPTH.drl") for n in names)
    assert f"{folder}-netlist.ipc" in names
    with zipfile.ZipFile(LATEST / folder / f"{folder}_odb.zip") as z:
        odb = z.namelist()
    assert any(n.endswith("matrix/matrix") for n in odb), odb[:10]
    assert any("steps/" in n and n.endswith("/profile") for n in odb), odb[:10]
    for name in (f"{folder}_bom.csv", f"{folder}_cpl.csv"):
        assert (LATEST / folder / name).stat().st_size > 0


def rows(name):
    with open(LATEST / name) as f:
        return list(csv.DictReader(f))


def on_board(ref):
    board, colon, _ = ref.partition(":")
    return bool(colon) and board in release.BOARDS


def test_parts_orders_match_a_fresh_export(tmp_path):
    release.write_assembly_parts(tmp_path)
    assert (tmp_path / "assembly_parts.csv").read_text() == (LATEST / "assembly_parts.csv").read_text()
    for name, lines in order_parts.orders(LATEST).items():
        assert order_parts.render(lines) == (LATEST / name).read_text(), f"{LATEST.name}/{name}"
    assert {p.name for p in LATEST.glob("*.csv")} == {"assembly_parts.csv", "order_lcsc.csv", "order_elsewhere.csv"}


def test_lcsc_order_has_one_line_per_number_and_every_machine_fitted_part_once():
    lines = rows("order_lcsc.csv")
    numbers = Counter(r["LCSC Part Number"] for r in lines)
    assert all(n == 1 for n in numbers.values()), numbers.most_common(3)
    ordered = Counter(ref for r in lines for ref in r["Designators"].split() if on_board(ref))
    ordered.update(ref for r in rows("order_elsewhere.csv") for ref in r["Item"].split() if on_board(ref))
    machine = {f"{b}:{p['ref']}" for b in release.BOARDS for p in release.parts(b) if p["assembly"] == "jlc"}
    assert machine <= set(ordered)
    assert all(n == 1 for n in ordered.values()), ordered.most_common(3)


def test_order_elsewhere_holds_only_electronics_lcsc_does_not_sell():
    kinds = {r["Item"]: r["Category"] for r in rows("assembly_parts.csv")}
    for r in rows("order_elsewhere.csv"):
        assert all(on_board(ref) for ref in r["Item"].split()) or kinds[r["Item"]] == "electronics", r["Item"]
        assert "LCSC C" not in r["Part"] + r["TME"] + r["Other sources"], r["Item"]
        assert r["Mouser"] or r["Digi-Key"] or r["TME"] or r["Other sources"], r["Item"]


@pytest.mark.skipif(release.VARIANT != "v3", reason="v2 has a wire cable, not a flat one")
def test_ffc_cable_is_the_opposite_side_a_variant():
    import yaml

    items = yaml.safe_load((REPO / "hardware/circuits/variants" / release.VARIANT / "assembly_parts.yaml").read_text())
    row = next(item for item in items if item["item"] == "Main-to-UI FFC cable")
    assert row["contact_side"] == "opposite"
    assert "FC-0.5A-8P-50mm" in row["part"]
    assert "C5242661" in row["part"] + row.get("lcsc", "") + row.get("tme", "")
