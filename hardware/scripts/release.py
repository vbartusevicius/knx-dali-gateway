"""Package a fabrication release from the stored layouts (`eda` container).

    [HARDWARE_VARIANT=<variant>] python3 hardware/scripts/release.py [<version> [<board>...]]

Naming boards re-releases only those (the others' folders stay as they are);
the assembly parts list and the enclosure are always refreshed.

<version> defaults to the variant's product.release (v2 -> v2, v3 -> v3).

Writes hardware/releases/<version>/<board>/ for every board: KiCad sources,
Gerbers + drill + IPC-D-356 netlist (one zip), ODB++ (one zip, e.g. Aisler),
a generic BOM and placement file for any assembly house (fab_outputs.py),
JLCPCB BOM and placement files with JLC-fitted rotations, an assembly check
report, a hand-fit list, a STEP model, renders and the DRC report. The
variant root gets order_lcsc.csv / order_elsewhere.csv (orders for one complete
gateway, for building it yourself) and assembly_parts.csv. Stops without writing a board when its
DRC has an error or an unrouted connection, when a part is neither orderable
nor hand-fit, or when jlc_parts.py finds a JLC part that is not what the
circuit wants, would not land pin for pin, or is short of stock. Placement
rotations and centres come from that fit, not from KiCad's footprint origin.
Enclosure files are copied from mechanical/build/<variant>/ when present.
"""

import csv
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import assembly_drawing
import fab_outputs
import jlc_parts
import panelize
import pcbnew
import yaml

REPO = Path("/work")
sys.path.insert(0, str(REPO / "hardware/circuits"))
from product_spec import load_spec

SPEC = load_spec()
VARIANT = SPEC["active_variant"]
BOARDS = tuple(SPEC["variants"][VARIANT]["boards"])
RELEASE = SPEC["product"]["release"]


def assembly_parts_path():
    return REPO / "hardware/circuits/variants" / VARIANT / "assembly_parts.yaml"


def run(*cmd):
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def layout_path(board):
    return REPO / "hardware/layout" / VARIANT / board / f"{board}.kicad_pcb"


def parts(board):
    return json.loads((REPO / "hardware/build" / VARIANT / board / "parts.json").read_text())


def assembly_checks(board, *, live=True):
    return jlc_parts.check_board(pcbnew.LoadBoard(str(layout_path(board))), parts(board), live=live)


def gate(board, out, checks):
    report = out / "drc.json"
    run("kicad-cli", "pcb", "drc", "--format", "json", "--output", str(report),
        str(layout_path(board)))
    drc = json.loads(report.read_text())
    errors = [v for v in drc["violations"] if v["severity"] == "error"]
    unsourced = [p["ref"] for p in parts(board)
                 if not (p["assembly"] == "jlc" and p["lcsc"].startswith("C")
                         or p["assembly"] == "hand" and p["mpn"])]
    problems = [f"{len(errors)} DRC errors"] * bool(errors) \
        + [f"{len(drc['unconnected_items'])} unrouted"] * bool(drc["unconnected_items"]) \
        + [f"unsourced parts {unsourced}"] * bool(unsourced) \
        + [f"{c.ref} ({c.lcsc}): {problem}" for c in checks for problem in c.problems]
    return problems


def assembly_files(board, out, checks):
    checks = [c for c in checks if c.assembly == "jlc"]
    by_ref = {p["ref"]: p for p in parts(board)}
    # Group BOM strictly by LCSC Part # (one row per unique LCSC SKU, shortest canonical comment)
    groups = {}
    for p in by_ref.values():
        if p["assembly"] == "jlc":
            entry = groups.setdefault(p["lcsc"], {"values": set(), "footprint": p["footprint"].split(":")[1], "refs": []})
            entry["values"].add(p["value"])
            entry["refs"].append(p["ref"])
    with open(out / f"{board}_bom_jlc.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        rows = sorted(
            (min(e["values"], key=lambda v: (len(v), v)), ",".join(sorted(e["refs"])), e["footprint"], lcsc)
            for lcsc, e in groups.items()
        )
        w.writerows(rows)
    pcb = pcbnew.LoadBoard(str(layout_path(board)))
    with open(out / f"{board}_cpl_jlc.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for c in checks:
            layer = "Bottom" if pcb.FindFootprintByReference(c.ref).IsFlipped() else "Top"
            w.writerow([c.ref, f"{c.placement.x:.3f}mm", f"{c.placement.y:.3f}mm", layer, c.placement.rotation])
    turned, bottom = [], []
    with open(out / f"{board}_assembly_check.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "LCSC", "Manufacturer part", "JLCPCB footprint", "Layer",
                    "KiCad rotation", "JLCPCB rotation", "Stock", "Library", "Result"])
        for c in checks:
            fp = pcb.FindFootprintByReference(c.ref)
            kicad = round(fp.GetOrientationDegrees()) % 360
            layer = "Bottom" if fp.IsFlipped() else "Top"
            w.writerow([c.ref, c.lcsc, by_ref[c.ref]["mpn"], c.jlc_footprint, layer, kicad,
                        c.placement.rotation, c.stock, c.library, "lands pin for pin"])
            if c.placement.rotation != kicad:
                turned.append(c.ref)
            if fp.IsFlipped():
                bottom.append(c.ref)
    with open(out / f"{board}_hand_fit.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "Value", "Manufacturer part", "Notes"])
        for p in sorted(by_ref.values(), key=lambda p: p["ref"]):
            if p["assembly"] == "hand":
                w.writerow([p["ref"], p["value"], p["mpn"], p["source"]])
    return turned, bottom


LCSC_IN_TEXT = re.compile(r"LCSC (C\d+)")


def shop(number):
    return "" if str(number or "-").strip() == "-" else str(number)


def order_files(root):
    """Orders for one complete gateway (all boards): order_lcsc.csv for the LCSC
    BOM tool (every board part with an LCSC number, plus hand-fit electronics that
    name one) and order_elsewhere.csv (hand-fit electronics LCSC does not sell, with
    every Mouser / Digi-Key / TME number). Utility and printed items stay in
    assembly_parts.csv only."""
    lcsc = {}
    for board in BOARDS:
        for p in parts(board):
            if p["assembly"] == "jlc" and p["lcsc"].startswith("C"):
                line = lcsc.setdefault(p["lcsc"], {"qty": 0, "mpn": p["mpn"], "value": p["value"],
                                                   "footprint": p["footprint"].split(":")[-1], "refs": []})
                line["qty"] += 1
                line["refs"].append(f"{board}:{p['ref']}")
    hand_fit = yaml.safe_load(assembly_parts_path().read_text())
    with open(root / "assembly_parts.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Item", "Kind", "Qty", "Part", "Mouser", "DigiKey", "TME", "Description", "Source"])
        w.writerows([p["item"], p["kind"], p["qty"], p["part"], p.get("mouser", "-"), p.get("digikey", "-"),
                     p.get("tme", "-"), p["description"], p["source"]] for p in hand_fit)
    elsewhere = []
    for p in hand_fit:
        if p["kind"] != "electronics":
            continue
        text = f"{p['part']} {p.get('tme', '')} {p.get('source', '')}"
        if match := LCSC_IN_TEXT.search(text):
            line = lcsc.setdefault(match.group(1), {"qty": 0, "mpn": p["part"], "value": p["item"],
                                                    "footprint": "", "refs": []})
            line["qty"] += p["qty"]
            line["refs"].append("hand-fit")
        else:
            elsewhere.append([p["item"], p["qty"], p["part"], shop(p.get("mouser")), shop(p.get("digikey")),
                              shop(p.get("tme")), p["source"]])
    with open(root / "order_lcsc.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["LCSC Part Number", "Quantity", "Manufacturer Part Number", "Value", "Footprint", "Designators"])
        for number, line in sorted(lcsc.items(), key=lambda item: (item[1]["footprint"] == "", item[1]["value"])):
            w.writerow([number, line["qty"], line["mpn"], line["value"], line["footprint"], ",".join(sorted(line["refs"]))])
    with open(root / "order_elsewhere.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Item", "Quantity", "Part", "Mouser", "Digi-Key", "TME", "Source"])
        w.writerows(elsewhere)
    (root / "order_mouser.csv").unlink(missing_ok=True)


def release_board(board, root):
    out = root / board
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    checks = assembly_checks(board)
    problems = gate(board, out, checks)
    if problems:
        shutil.rmtree(out)
        return problems, ([], []), []
    for suffix in (".kicad_pcb", ".kicad_pro", ".kicad_dru"):
        shutil.copy(layout_path(board).with_suffix(suffix), out)
    fab_outputs.gerbers(layout_path(board), out, board)
    fab_outputs.odb(layout_path(board), out, board)
    fab_outputs.generic_assembly(layout_path(board), out, board, {p["ref"]: p for p in parts(board)})
    placement = assembly_files(board, out, checks)
    assembly_drawing.write(board, out / f"{board}_assembly.pdf")
    step = REPO / "hardware/build" / VARIANT / board / f"{board}.step"
    run("kicad-cli", "pcb", "export", "step", "--grid-origin", "--subst-models", "--force",
        "--output", str(step), str(layout_path(board)))
    shutil.copy(step, out)
    run("python3", str(REPO / "hardware/scripts/render_board.py"), board, "release")
    renders = REPO / "hardware/build" / VARIANT / board / "render/release"
    shutil.copytree(renders, out / "renders", ignore=shutil.ignore_patterns("drc.json", "zoom_*"))
    return [], placement, checks


def main(version, boards=BOARDS):
    root = REPO / "hardware/releases" / version
    root.mkdir(parents=True, exist_ok=True)
    failed = False
    board_checks = {}
    for board in boards:
        problems, (turned, bottom), checks = release_board(board, root)
        board_checks[board] = checks
        if problems:
            failed = True
            print(f"{board}: NOT released:")
            for problem in problems:
                print(f"  {problem}")
        else:
            print(f"{board}: released; every JLC part lands pin for pin. Rotation differs from KiCad's "
                  f"for {', '.join(turned) or 'none'}; bottom side: {', '.join(bottom) or 'none'} "
                  "(confirm these in JLCPCB's placement preview)")
    if not failed and tuple(boards) == BOARDS:
        panel_problems = panelize.build_panel(VARIANT, BOARDS, root, board_checks)
        if panel_problems:
            failed = True
            for problem in panel_problems:
                print(f"  {problem}")
    order_files(root)
    enclosure = REPO / "mechanical/build" / VARIANT
    if enclosure.exists():
        shutil.copytree(enclosure, root / "enclosure", dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("fit_*.png", "front_legend.*"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else RELEASE, tuple(sys.argv[2:]) or BOARDS))
