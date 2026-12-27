"""Generate KiCad netlists and schematics for the active variant's boards.

Runs inside the `eda` container:
    python3 hardware/scripts/gen_circuits.py

Outputs under hardware/build/<variant>/<board>/:
    <board>.net        KiCad XML netlist (kinet2pcb input)
    <board>.kicad_sch  generated schematic for manual proof
    skidl_log.txt      SKiDL ERC report

Also rewrites the derived section of hardware/product/spec.yaml
(mcu_pins + net classes) so firmware/board data stays generated.
"""

import builtins
import importlib
import io
import json
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "circuits"))
# SKiDL writes <script>.erc/.log into the working directory when imported.
(Path(__file__).resolve().parents[1] / "build").mkdir(exist_ok=True)
os.chdir(Path(__file__).resolve().parents[1] / "build")

import common
from product_spec import load_spec
from skidl import (
    ERC,
    KICAD9,
    generate_netlist,
    reset,
    set_default_tool,
)

BUILD = common.REPO_ROOT / "hardware" / "build"
SPEC = common.SPEC_PATH
DERIVED_BEGIN = "# --- BEGIN GENERATED (hardware/scripts/gen_circuits.py) ---"
DERIVED_END = "# --- END GENERATED ---"


def generate_board(variant, name, build_fn, net_classes):
    reset()
    set_default_tool(KICAD9)
    bdir = BUILD / variant / name
    bdir.mkdir(parents=True, exist_ok=True)
    import skidl as skidl_mod
    skidl_mod.config.backup_lib_file_name = str(BUILD / "gen_circuits_sklib.py")
    import logging
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    skidl_logger = logging.getLogger("skidl")
    skidl_logger.addHandler(handler)
    with redirect_stdout(buf), redirect_stderr(buf):
        build_fn()
        ERC()
        generate_netlist(file_=str(bdir / f"{name}.net"))
    skidl_logger.removeHandler(handler)
    out = buf.getvalue()
    bdir.mkdir(parents=True, exist_ok=True)
    (bdir / "skidl_log.txt").write_text(out)
    parts = [
        {
            "ref": p.ref,
            "value": p.value,
            "footprint": p.footprint,
            "place": p.fields.get("Place", "misc"),
            "lcsc": p.fields.get("LCSC", ""),
            "mpn": p.fields.get("Manufacturer_Part_Number", ""),
            "mfr": p.fields.get("Manufacturer", ""),
            "assembly": p.fields.get("Assembly", "jlc"),
            "source": p.fields.get("Source", ""),
            "footprint_ref": p.fields.get("Footprint_Reference", ""),
            "pins": {str(pin.num): pin.name for pin in p.pins},
        }
        for p in builtins.default_circuit.parts if not p.ref.startswith("#")
    ]
    (bdir / "parts.json").write_text(json.dumps(parts, indent=1))
    return out


def write_derived(variant, net_classes_by_board):
    from blocks import mcu_xiao
    text = SPEC.read_text()
    derived = {
        "mcu_pins": mcu_xiao.MCU_PINS_V3 if variant == "v3" else mcu_xiao.MCU_PINS,
        "net_classes": net_classes_by_board,
    }
    block = DERIVED_BEGIN + "\n" + yaml.safe_dump(
        {"derived": derived}, sort_keys=False) + DERIVED_END + "\n"
    if DERIVED_BEGIN in text and DERIVED_END in text:
        pre = text[: text.index(DERIVED_BEGIN)]
        text = pre + block
    else:
        if not text.endswith("\n"):
            text += "\n"
        text += "\n" + block
    SPEC.write_text(text)




def collect_assembly_parts(variant, spec):
    """Automatically build the off-board + hand-fitted assembly_parts list from
    parts.json of every board in `variant` and `spec.yaml`."""
    boards = spec["variants"][variant]["boards"]
    hand_by_mpn = {}
    all_parts = []
    for b in boards:
        for p in json.loads((BUILD / variant / b / "parts.json").read_text()):
            all_parts.append((b, p))
            if p["assembly"] == "hand":
                entry = hand_by_mpn.setdefault(p["mpn"], {"p": p, "locs": []})
                entry["locs"].append(f"{b} {p['ref']}")

    items = []
    # 1. Hand-fitted board parts (XIAO, REM3, PST 1,0 pin strips, THT OLED)
    if "102010636" in hand_by_mpn:
        locs = ", ".join(hand_by_mpn["102010636"]["locs"])
        sock_h = "5.0 mm" if variant == "v3" else "8.5 mm"
        items.append({
            "item": "MCU module (hand-fitted into sockets)",
            "qty": len(hand_by_mpn["102010636"]["locs"]),
            "kind": "electronics",
            "part": "Seeed Studio XIAO ESP32C6 Pre-Soldered (SKU 102010636)",
            "description": f"ESP32-C6 module with pre-soldered 2x7 pin headers; plugs into the two {sock_h} female sockets ({locs})",
            "mouser": "713-102010636 (or 713-113991254)",
            "digikey": "1597-102010636-ND (or 1597-113991254-ND)",
            "tme": "SEEED-113991254",
            "source": "Seeed Studio / Digi-Key / Mouser",
        })
        items.append({
            "item": "XIAO sockets (hand-soldered)",
            "qty": 2 * len(hand_by_mpn["102010636"]["locs"]),
            "kind": "electronics",
            "part": "1x7 2.54 mm female header, 5.0 mm tall (CST 1165SDIG-07, LCSC C2886701; or E-Tec BB1-107-S500-55)" if variant == "v3"
                    else "PM2.54-1x7PZZ-H8.5 (LCSC C54876729)",
            "description": f"1x7 female header, 2.54 mm, {sock_h} tall, soldered into {locs}; the XIAO stays detachable"
                + (" — E-Tec BB1-107-S500-55 verified: 5.00 mm body, 3.00 mm tail, accepts 0.64 mm sq pins (doc PC74);"
                   " Samtec SLW-107-01-G-S is NOT a substitute (4.57 mm body)" if variant == "v3" else ""),
            "mouser": "- (E-Tec BB1-107-S500-55 via e-tec.co.uk; Valcon B23-1x7-BG1-G via Toby)" if variant == "v3" else "200-SSW10701GS (or 855-M20-7820746)",
            "digikey": "- (E-Tec BB1-107-S500-55 via e-tec.co.uk)" if variant == "v3" else "SAM1123-07-ND (or S7040-ND)",
            "tme": "-" if variant == "v3" else "ZL262-7SG (LCSC C54876729)",
            "source": "Mouser / Digi-Key / TME / LCSC",
        })
    for dcdc_mpn in ("REM3-2415S/A/CTRL",):
        if dcdc_mpn in hand_by_mpn:
            locs = ", ".join(hand_by_mpn[dcdc_mpn]["locs"])
            items.append({
                "item": "Isolated DALI DC-DC converter (hand-soldered)",
                "qty": len(hand_by_mpn[dcdc_mpn]["locs"]),
                "kind": "electronics",
                "part": "RECOM REM3-2415S/A/CTRL (or REM3-2415SW/A/CTRL 9-36 V wide input)",
                "description": f"24 V -> 15 V 3 W reinforced isolated DC-DC converter (5 kVAC/1 min, 2xMOPP @ 250 VAC, 8 mm creepage), DIP-24 A-pinning with pin 1 CTRL ({locs}; clip unused pin 11 flush if fitted)",
                "mouser": "919-REM3-2415SACTRL (or 919-REM3-2415SWACTRL)",
                "digikey": "REM3-2415S/A/CTRL-ND (or REM3-2415SW/A/CTRL-ND)",
                "tme": "-",
                "source": "Mouser / Digi-Key / Newark (40Y1254) / RECOM",
            })
    for dcdc_mpn in ("LM5180NGUR",):
        if dcdc_mpn in hand_by_mpn:
            locs = ", ".join(hand_by_mpn[dcdc_mpn]["locs"])
            items.append({
                "item": "PSR flyback controller (hand-soldered)",
                "qty": len(hand_by_mpn[dcdc_mpn]["locs"]),
                "kind": "electronics",
                "part": "TI LM5180NGUR (or LM5180QNGURQ1 automotive)",
                "description": f"65-V PSR flyback, WSON-8 4x4 EP (LCSC C2868878 out of stock - hand-fit: "
                               f"pre-tin EP pad, place, hot-air/reflow from below, drag-solder 0.8 mm "
                               f"perimeter pins with flux; verify EP wicking) ({locs})",
                "mouser": "595-LM5180NGUR",
                "digikey": "296-LM5180NGURCT-ND",
                "tme": "-",
                "source": "Mouser / Digi-Key / TI",
            })
    for dcdc_mpn in ("TA7788-ALD",):
        if dcdc_mpn in hand_by_mpn:
            locs = ", ".join(hand_by_mpn[dcdc_mpn]["locs"])
            items.append({
                "item": "Isolated flyback transformer, reinforced (hand-soldered)",
                "qty": len(hand_by_mpn[dcdc_mpn]["locs"]),
                "kind": "electronics",
                "part": "Coilcraft TA7788-ALD (LM5180 flyback transformer)",
                "description": f"25 uH, Pri:Sec1 = 1:1.25, Isat 1.4 A (30% drop, 25C), "
                               f"5000 Vrms reinforced, 8 mm creepage, "
                               f"10x17x6 mm SMD ({locs})",
                "mouser": "994-TA7788-ALD",
                "digikey": "240-TA7788-ALD-ND",
                "tme": "-",
                "source": "Mouser / Digi-Key / Coilcraft",
            })
    for mpn, part_text, mouser, digikey, tme in (
            ("TRN 3-2411", "TRACO TRN 3-2411 (18-36 V in, 5 V 600 mA, 1.6 kVDC, SIP 11.9 x 7.7 x 11.0)",
             "-", "-", "-"),
            ("TMR 2411", "TRACO TMR 2411 (18-36 V in, 5 V 400 mA, 1.6 kVDC, SIP-8; or TMR 3-2411, same package)",
             "495-TMR-2411", "1951-2741-ND", "-")):
        if mpn in hand_by_mpn:
            locs = ", ".join(hand_by_mpn[mpn]["locs"])
            items.append({
                "item": "AUX-to-core isolated DC-DC converter (hand-soldered)",
                "qty": len(hand_by_mpn[mpn]["locs"]),
                "kind": "electronics",
                "part": part_text,
                "description": f"powers the gateway core from the AUX input, ORed with the KNX buck ({locs})",
                "mouser": mouser,
                "digikey": digikey,
                "tme": tme,
                "source": "Newark 47AC2160 / LCSC C5987491" if mpn == "TRN 3-2411" else "Mouser / Digi-Key / TME",
            })
    if "WEA012864DWPP3N00003" in hand_by_mpn:
        locs = ", ".join(hand_by_mpn["WEA012864DWPP3N00003"]["locs"])
        items.append({
            "item": "OLED display module (hand-soldered)",
            "qty": len(hand_by_mpn["WEA012864DWPP3N00003"]["locs"]),
            "kind": "electronics",
            "part": "Winstar WEA012864DWPP3N00003 / Midas MDOB128064V2V-WI / Display Elektronik DEP 128064F1-W / Raystar REA012864DWPP3N00003",
            "description": f"0.96 in 128x64 SSD1306 I2C OLED module (27.3 x 27.3 mm), 4-pin header (1 VCC, 2 GND, 3 SCL, 4 SDA); sits face-down in the cover pocket and solders into {locs}",
            "mouser": "485-326",
            "digikey": "3086-MDOB128064V2V-WI-ND (RS 225-6202)",
            "tme": "DEP128064F1-W (or DEP128064F1-Y)",
            "source": "RS / TME / Digi-Key / Mouser / AliExpress (VCC-GND-SCL-SDA 4-pin)",
        })
    if "KF127S-5.08-5P" in hand_by_mpn:
        locs = hand_by_mpn["KF127S-5.08-5P"]["locs"]
        items.append({
            "item": "5-pole field terminal (hand-soldered, THT)",
            "qty": len(locs),
            "kind": "electronics",
            "part": "Cixi Kefa KF127S-5.08-5P (LCSC C2974927)",
            "description": f"5-pole 5.08 mm vertical THT screw terminal (300 V / 15 A class): "
                           f"seen from the front = +24V, 0V, NC spare, DA1, DA2 "
                           f"(pad 5=+24V, 4=0V, 3=NC, 2=DA1, 1=DA2); solder onto "
                           f"{', '.join(locs)} and trim leads to <= 1.5 mm",
            "mouser": "-",
            "digikey": "-",
            "tme": "-",
            "source": "LCSC C2974927",
        })
    if "KF350-3.5-2P" in hand_by_mpn:
        locs = hand_by_mpn["KF350-3.5-2P"]["locs"]
        items.append({
            "item": "DALI screw terminal (hand-soldered, THT)",
            "qty": len(locs),
            "kind": "electronics",
            "part": "Cixi Kefa KF350-3.5-2P (LCSC C474892)",
            "description": f"2-pole 3.5 mm vertical THT screw terminal (300 V / 10 A, M2 screws, 7.0 x 6.9 x 8.8 mm, "
                           f"0.14-1.5 mm2); solder onto {', '.join(locs)} and trim leads to <= 1.5 mm",
            "mouser": "-",
            "digikey": "-",
            "tme": "-",
            "source": "LCSC C474892",
        })
    if "2086-1202/700-000/997-604" in hand_by_mpn:
        locs = hand_by_mpn["2086-1202/700-000/997-604"]["locs"]
        items.append({
            "item": "DALI push-in terminal (hand-soldered, SMD)",
            "qty": len(locs),
            "kind": "electronics",
            "part": "WAGO 2086-1202/700-000/997-604",
            "description": f"2-pole 3.5 mm SMD push-in terminal, push-buttons beside the wire entries, 0.14-1.5 mm2, "
                           f"strip 8-9 mm; solder onto {', '.join(locs)} (JLCPCB C3309855 has no stock)",
            "mouser": "-",
            "digikey": "2946-2086-1202/700-000/997-604CT-ND",
            "tme": "-",
            "source": "Digi-Key / Farnell",
        })
    if "1574200" in hand_by_mpn:
        locs = hand_by_mpn["1574200"]["locs"]
        items.append({
            "item": "KNX / AUX PCB pin strips (hand-soldered)" if len(locs) > 1 else "KNX PCB pin strip (hand-soldered)",
            "qty": len(locs),
            "kind": "electronics",
            "part": "Phoenix Contact PST 1,0/ 2-5,75 R32 (1574200)",
            "description": f"2-pin 5.75 mm pitch Ø 1.0 mm pin strip soldered into {', '.join(locs)}",
            "mouser": "651-1574200",
            "digikey": "277-1574200CT-ND",
            "tme": "1574200",
            "source": "Phoenix Contact / Digi-Key / Mouser",
        })
        items.append({
            "item": "KNX bus plug (red/black)",
            "qty": 1,
            "kind": "electronics",
            "part": "Phoenix Contact PTS 0,5/ 2-PH-5,75 BKRD (1574300) or WAGO 243-211",
            "description": "red/black KNX bus push-in connector mating the PST 1,0/2-5,75 pin strip (main J1)",
            "mouser": "651-1574300",
            "digikey": "277-1574300-ND",
            "tme": "WAGO 243-211",
            "source": "Phoenix Contact / Digi-Key / Mouser / WAGO",
        })
        if any(loc.endswith("J2") for loc in locs):
            items.append({
                "item": "AUX 20-32 V plug (yellow/white)",
                "qty": 1,
                "kind": "electronics",
                "part": "Phoenix Contact PTS 0,5/ 2-PH-5,75 GY35YE (1574299) or WAGO 243-212",
                "description": "yellow/grey auxiliary-voltage connector mating the rear PST 1,0/2-5,75 pin strip (main J2; 20-32 V for the internal DALI supply and the AUX core converter)",
                "mouser": "651-1574299",
                "digikey": "277-1574299-ND",
                "tme": "WAGO 243-212",
                "source": "Phoenix Contact / Digi-Key / Mouser / WAGO",
            })

    # 2. 0.96" 64x128 SSD1312 OLED + mounting tape (when QG-6428TSWCG02 or FPC-05F-14PH20 is on ui)
    if any(p["mpn"] in ("QG-6428TSWCG02", "FPC-05F-14PH20") for _, p in all_parts):
        items.append({
            "item": "OLED display (14-pin 0.62 mm solder FPC)",
            "qty": 1,
            "kind": "electronics",
            "part": "QG-6428TSWCG02 / JLX12864OLED-S096W / NFP1312-15AY (0.96 in 64x128 SSD1312 I2C)",
            "description": "0.96 in 64x128 portrait SSD1312 I2C OLED (14.0 x 28.0 x 1.22 mm); 12.0 mm x 9.3 mm flex tail folds through the 9.8 mm top notch on UI and solders directly onto the 14-pad 0.62 mm pitch footprint ui J2",
            "mouser": "-",
            "digikey": "-",
            "tme": "-",
            "source": "AliExpress (1005003749452625) / Panelook / JLX",
        })
        items.append({
            "item": "OLED backing foam",
            "qty": 1,
            "kind": "utility",
            "part": "open-cell PU or EPDM foam pad, 2.0-2.5 mm thick, 10 x 16 mm (or double-sided tape on cover ledges)",
            "description": "sits between the single-sided F.Cu UI components (<= 1.45 mm) and the 1.22 mm OLED back "
                           "(3.13 mm nominal air gap) to press the panel gently into its recess behind the 0.8 mm front skin",
            "mouser": "-",
            "digikey": "-",
            "tme": "-",
            "source": "any",
        })

    trim = spec.get("assembly", {}).get("trim_tht_to")
    if trim:
        items.append({
            "item": "Through-hole lead trim (hand)",
            "qty": 1,
            "kind": "utility",
            "part": "flush cutters",
            "description": f"after soldering, cut every through-hole lead on main to <= {trim} mm above the back "
                           "copper (KF127S terminal, PST pin strips, XIAO sockets); the cover wall is 2.0 mm away",
            "mouser": "-",
            "digikey": "-",
            "tme": "-",
            "source": "assembly step",
        })

    # 3. Board-to-board cables from spec["boards"]["interconnects"]
    ffc_links = [lk for lk in spec["boards"].get("interconnects", []) if lk.get("type") == "ffc"]
    cable_links = [lk for lk in spec["boards"].get("interconnects", []) if lk.get("type") == "cable"]
    if ffc_links:
        pairs = ", ".join(f"{lk['from']} {lk.get('refs', {}).get(lk['from'], 'J4')} <-> {lk['to']} {lk.get('refs', {}).get(lk['to'], 'J1')}" for lk in ffc_links)
        items.append({
            "item": "Main-to-UI FFC cable",
            "qty": len(ffc_links),
            "kind": "electronics",
            "part": "Wuerth WR-FFC 687708050002 (8-pin 0.5 mm Type 2 opposite-side, 50 mm; exact order part) — alts: DEALON FC-0.5A-8P-50mm / Molex 15166-0076 / GCT 05-08-D-0050-A / SHOU HAN FFC-0.5-8P-50mm-B",
            "description": f"8-pin 0.5 mm opposite-side-contact (1:1 pin-to-pin between these dual-contact connectors) FFC, 50 mm (0.3 mm insert thickness); {pairs}",
            "mouser": "710-687708050002 (or 538-15166-0076)",
            "digikey": "732-3577-ND (stocked alt: GCT 2073-05-08-D-0050-A-4-06-4-T-ND)",
            "tme": "05-08-D-0050-A (LCSC C5242661 / alt C42416274)",
            "contact_side": "opposite",
            "source": "Mouser / Digi-Key / TME / LCSC",
        })
    if cable_links:
        pairs = ", ".join(f"{lk['from']} {lk.get('refs', {}).get(lk['from'], 'J4')} <-> {lk['to']} {lk.get('refs', {}).get(lk['to'], 'J1')}" for lk in cable_links)
        items.append({
            "item": "Main-to-UI cable",
            "qty": len(cable_links),
            "kind": "electronics",
            "part": "JST A10SR10SR30K102A",
            "description": f"SH 1.0 mm 10-position jumper, 101.6 mm, 1:1 (pin 1 to pin 1); {pairs}",
            "mouser": "485-4396",
            "digikey": "455-3086-ND",
            "tme": "CAB-JST-SH-10P",
            "source": "Digi-Key / Mouser; any 1:1 JST-SH 10P cable of 80-120 mm works",
        })

    # 4. DALI supply jumper caps
    if any(p["ref"] == "JP1" for _, p in all_parts):
        items.append({
            "item": "DALI supply jumper caps",
            "qty": 2,
            "kind": "electronics",
            "part": "Wuerth 60900213421 / Sullins SPC02SYAN (LCSC C100114)",
            "description": "2.54 mm closed jumper cap, 3 A; both on main JP1 = internal DALI supply on",
            "mouser": "710-60900213421",
            "digikey": "732-2703-ND (or S9001-ND)",
            "tme": "MJ-0-6 (LCSC C100114)",
            "source": "Mouser / Digi-Key / TME / LCSC",
        })

    # 5. Case screws (when enclosure.screw_tabs or layout_main case.screw_tabs is non-empty) and printed case parts
    layout_main = yaml.safe_load(
        (common.REPO_ROOT / f"hardware/circuits/variants/{variant}/layout_main.yaml").read_text()
    )
    screws = spec.get("enclosure", {}).get("screw_tabs", None)
    if screws is None:
        screws = layout_main.get("case", {}).get("screw_tabs", [])
    if screws:
        items.append({
            "item": "Case screws",
            "qty": len(screws),
            "kind": "utility",
            "part": "2.5 x 10 mm thread-forming screw for plastics, pan head (e.g. EJOT PT K25x10 or Wuerth WUEPLAST 2.5x10)",
            "description": "through the top and bottom walls (the wire sides) into the cover's screw tabs (2.2 mm pilot)",
            "mouser": "710-97790803111",
            "digikey": "H742-ND",
            "tme": "B2.5X10/BN13257",
            "source": "any",
        })
    snap_note = " (snap-fit, no screws)" if not screws else ""
    items.append({
        "item": f"Case base{snap_note}",
        "qty": 1,
        "kind": "printed",
        "part": "enclosure/base.stl",
        "description": "PETG or ASA, 0.2 mm layers, rail channel face down",
        "mouser": "-",
        "digikey": "-",
        "tme": "-",
        "source": "printed",
    })
    items.append({
        "item": f"Case cover{snap_note}",
        "qty": 1,
        "kind": "printed",
        "part": "enclosure/cover.stl" + ("" if variant == "v3" else " (or cover_embossed.stl)"),
        "description": "PETG or ASA, 0.2 mm layers, front face down" + (
            " (no front text: the left button bump is plain, the right one carries an X)" if variant == "v3"
            else " (cover.stl plain smooth, cover_embossed.stl 0.6 mm recessed text)"),
        "mouser": "-",
        "digikey": "-",
        "tme": "-",
        "source": "printed",
    })
    return items


def sync_assembly_parts(variant, spec):
    target = common.REPO_ROOT / f"hardware/circuits/variants/{variant}/assembly_parts.yaml"
    header = ("# Automatically generated by hardware/scripts/gen_circuits.py from parts.json + spec.yaml.\n"
              "# Copied by hardware/scripts/release.py into the release as assembly_parts.csv.\n")
    target.write_text(header + yaml.safe_dump(collect_assembly_parts(variant, spec), sort_keys=False))


def main():
    spec = load_spec()
    variant = spec["active_variant"]
    BUILD.mkdir(parents=True, exist_ok=True)

    # import the variant's board modules
    pkg = f"variants.{variant}"
    modules = {name: importlib.import_module(f"{pkg}.{name}")
               for name in spec["variants"][variant]["boards"]}
    logs = {name: generate_board(variant, name, module.build, module.NET_CLASSES)
            for name, module in modules.items()}
    write_derived(variant, {name: module.NET_CLASSES for name, module in modules.items()})
    sync_assembly_parts(variant, spec)

    erc_errors = 0
    netlist_errors = 0
    for name, log in logs.items():
        print(f"=== {name} ===")
        for line in log.splitlines():
            if "ERC" in line or "error" in line.lower():
                print(" ", line)
        erc_errors += sum(
            1 for line in log.splitlines() if "ERC ERROR" in line)
        netlist_errors += sum(
            1 for line in log.splitlines()
            if line.startswith(("ERROR", "CRITICAL"))
            and "ERC" not in line
            and not ("No footprint for" in line and "/#" in line))
    (BUILD / "skidl_erc.txt").write_text(
        "\n\n".join(f"=== {n} ===\n{l}" for n, l in logs.items()))
    print(f"SKiDL ERC errors: {erc_errors}, "
          f"non-waived netlist errors: {netlist_errors}")
    return 1 if (erc_errors or netlist_errors) else 0


def draw_schematic(board, timeout_s=600):
    """Opt-in: draw one board's .kicad_sch under a hard timeout.

    Schematic auto-drawing is slow and can hang on dense circuits; the
    netlist + parts JSON are already produced by main(). This runs in a
    child process so a timeout kills it cleanly without leaving SKiDL
    state behind. Usage: python3 gen_circuits.py --schematic <board>
    """
    import subprocess
    spec = load_spec()
    variant = spec["active_variant"]
    bdir = BUILD / variant / board
    script = (
        f"import sys; sys.path.insert(0,'{common.REPO_ROOT}/hardware/circuits'); "
        f"from skidl import KICAD9, set_default_tool, generate_schematic, "
        f"reset; set_default_tool(KICAD9); "
        f"import variants.{variant}.{board} as m; m.build(); "
        f"generate_schematic(file_='{bdir}/{board}.kicad_sch')")
    try:
        subprocess.run(["python3", "-c", script], timeout=timeout_s,
                       check=False, cwd=str(BUILD))
        print(f"{board}: schematic drawn")
    except subprocess.TimeoutExpired:
        print(f"{board}: schematic timed out after {timeout_s}s "
              f"(netlist + parts JSON still valid); continuing")


if __name__ == "__main__":
    if "--schematic" in sys.argv:
        boards = [a for a in sys.argv[2:] if not a.startswith("-")]
        for b in boards:
            draw_schematic(b)
    else:
        sys.exit(main())
