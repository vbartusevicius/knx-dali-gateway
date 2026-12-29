"""What only this project knows (see boardkit.project)."""

from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
LIBRARY = "gateway"

PASSIVES = {
    ("R", "1R", "0603"): ("C22936", "UNI-ROYAL", "0603WAF100KT5E"),
    ("R", "330R", "0603"): ("C23138", "UNI-ROYAL", "0603WAF3300T5E"),
    ("R", "680R", "0603"): ("C23228", "UNI-ROYAL", "0603WAF6800T5E"),
    ("R", "750R", "0603"): ("C23241", "UNI-ROYAL", "0603WAF7500T5E"),
    ("R", "1k", "0603"): ("C21190", "UNI-ROYAL", "0603WAF1001T5E"),
    ("R", "4k7", "0603"): ("C23162", "UNI-ROYAL", "0603WAF4701T5E"),
    ("R", "5k1", "0603"): ("C23186", "UNI-ROYAL", "0603WAF5101T5E"),
    ("R", "10k", "0603"): ("C25804", "UNI-ROYAL", "0603WAF1002T5E"),
    ("R", "20k", "0603"): ("C4184", "UNI-ROYAL", "0603WAF2002T5E"),
    ("R", "22k", "0603"): ("C31850", "UNI-ROYAL", "0603WAF2202T5E"),
    ("R", "30k", "0603"): ("C22984", "UNI-ROYAL", "0603WAF3002T5E"),
    ("R", "51k", "0603"): ("C23196", "UNI-ROYAL", "0603WAF5102T5E"),
    ("R", "100k", "0603"): ("C25803", "UNI-ROYAL", "0603WAF1003T5E"),
    ("R", "120k", "0603"): ("C25808", "UNI-ROYAL", "0603WAF1203T5E"),
    ("R", "390k", "0603"): ("C23150", "UNI-ROYAL", "0603WAF3903T5E"),
    ("R", "2R", "1206"): ("C17942", "UNI-ROYAL", "1206W4F200KT5E"),
    ("R", "3R3", "1206"): ("C17945", "UNI-ROYAL", "1206W4F330KT5E"),
    ("R", "27R", "2512"): ("C25478", "UNI-ROYAL", "25121WJ0270T4E"),
    ("C", "18p C0G 50V", "0603"): ("C1647", "Samsung", "CL10C180JB8NNNC"),
    ("C", "47n 50V", "0603"): ("C1622", "Samsung", "CL10B473KB8NNNC"),
    ("C", "100n 50V", "0603"): ("C14663", "YAGEO", "CC0603KRX7R9BB104"),
    ("C", "220n 50V", "0603"): ("C64705", "Samsung", "CL10B224KB8NNNC"),
    ("C", "1u 50V", "0603"): ("C5199872", "Samsung", "CL10B105KB8NQNC"),
    ("C", "10u 10V", "0603"): ("C19702", "Samsung", "CL10A106KP8NNNC"),
    ("C", "100u 6.3V", "1206"): ("C15008", "Samsung", "CL31A107MQHNNNE"),
    ("C", "1u 50V", "0805"): ("C28323", "Samsung", "CL21B105KBFNNNE"),
    ("C", "10u 25V", "0805"): ("C15850", "Samsung", "CL21A106KAYNNNE"),
    ("C", "10u 50V", "0805"): ("C440198", "Murata", "GRM21BR61H106KE43L"),
    ("C", "22u 25V", "0805"): ("C45783", "Samsung", "CL21A226MAQNNNE"),
    # 0805 replacements for every 0603 value (hand soldering, user 2026-11-11), checked live 2026-11-11
    ("R", "1R", "0805"): ("C144579", "YAGEO", "AC0805FR-071RL"),
    ("R", "330R", "0805"): ("C17630", "UNI-ROYAL", "0805W8F3300T5E"),
    ("R", "680R", "0805"): ("C17798", "UNI-ROYAL", "0805W8F6800T5E"),
    ("R", "750R", "0805"): ("C17818", "UNI-ROYAL", "0805W8F7500T5E"),
    ("R", "1k", "0805"): ("C17513", "UNI-ROYAL", "0805W8F1001T5E"),
    ("R", "2k2", "0805"): ("C17520", "UNI-ROYAL", "0805W8F2201T5E"),
    ("R", "4k7", "0805"): ("C17673", "UNI-ROYAL", "0805W8F4701T5E"),
    ("R", "5k1", "0805"): ("C27834", "UNI-ROYAL", "0805W8F5101T5E"),
    ("R", "10k", "0805"): ("C17414", "UNI-ROYAL", "0805W8F1002T5E"),
    ("R", "20k", "0805"): ("C4328", "UNI-ROYAL", "0805W8F2002T5E"),
    ("R", "22k", "0805"): ("C17560", "UNI-ROYAL", "0805W8F2202T5E"),
    ("R", "30k", "0805"): ("C17621", "UNI-ROYAL", "0805W8F3002T5E"),
    ("R", "51k", "0805"): ("C17737", "UNI-ROYAL", "0805W8F5102T5E"),
    ("R", "100k", "0805"): ("C149504", "UNI-ROYAL", "0805W8F1003T5E"),
    ("R", "120k", "0805"): ("C17436", "UNI-ROYAL", "0805W8F1203T5E"),
    ("R", "390k", "0805"): ("C17656", "UNI-ROYAL", "0805W8F3903T5E"),
    ("R", "27k", "0805"): ("C17593", "UNI-ROYAL", "0805W8F2702T5E"),
    ("R", "47k", "0805"): ("C17713", "UNI-ROYAL", "0805W8F4702T5E"),
    ("R", "150k", "0805"): ("C17470", "UNI-ROYAL", "0805W8F1503T5E"),
    ("R", "12k1", "0805"): ("C17431", "UNI-ROYAL", "0805W8F1212T5E"),
    ("R", "140k", "0805"): ("C17460", "UNI-ROYAL", "0805W8F1403T5E"),
    ("R", "147k", "0805"): ("C17462", "UNI-ROYAL", "0805W8F1473T5E"),
    ("R", "1M", "0805"): ("C17514", "UNI-ROYAL", "0805W8F1004T5E"),
    ("R", "100R", "0805"): ("C17408", "UNI-ROYAL", "0805W8F1000T5E"),
    ("R", "160k", "0805"): ("C17485", "UNI-ROYAL", "0805W8F1603T5E"),
    ("R", "5R6", "1206"): ("C17970", "UNI-ROYAL", "1206W4F560KT5E"),
    ("R", "22R", "1210"): ("C99151", "UNI-ROYAL", "1210W2F220JT5E"),
    ("R", "470k", "0805"): ("C17709", "UNI-ROYAL", "0805W8F4703T5E"),
    ("C", "18p C0G 50V", "0805"): ("C1797", "FH (Guangdong Fenghua)", "0805CG180J500NT"),
    ("C", "33p C0G 50V", "0805"): ("C157687", "FH (Guangdong Fenghua)", "0805CG330J500NT"),
    ("C", "47n 50V", "0805"): ("C53134", "Samsung", "CL21B473KBCNNNC"),
    ("C", "100n 50V", "0805"): ("C28233", "Samsung", "CL21B104KCFNNNE"),
    ("C", "220n 50V", "0805"): ("C5378", "Samsung", "CL21B224KBFNNNE"),
    ("C", "10n 50V", "0805"): ("C52278", "FH (Guangdong Fenghua)", "0805B103K500NT"),
    ("C", "4u7 25V", "0805"): ("C98195", "Samsung", "CL21B475KAFNNNE"),
    ("R", "30R", "1210"): ("C620679", "UNI-ROYAL", "1210W2F300JT5E"),
    ("R", "180k", "0805"): ("C17501", "UNI-ROYAL", "0805W8F1803T5E"),
    ("R", "62k", "0805"): ("C17783", "UNI-ROYAL", "0805W8F6202T5E"),
}


def derived(variant):
    from blocks import mcu_xiao  # the blocks import this file through common

    return {"mcu_pins": mcu_xiao.MCU_PINS_V3 if variant == "v3" else mcu_xiao.MCU_PINS}


def assembly_parts(variant, spec, parts):
    """Hand-fitted and off-board parts of one complete gateway."""
    boards = spec["variants"][variant]["boards"]
    hand_by_mpn = {}
    all_parts = []
    for b in boards:
        for p in parts[b]:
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
            "mouser": "-",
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
                           f"{', '.join(locs)} with the square wire openings towards the board "
                           f"edge and the round screw openings towards T1, and trim leads to <= 1.5 mm",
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
            "tme": "",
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
            "source": "AliExpress (1005003749452625 option OLED Bare or 1005012822182995 option White 14Pin Solder; flex marked NFP1312-34A or NFP1312-15AY) / Panelook / JLX",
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
            "part": "DEALON FC-0.5A-8P-50mm (LCSC C5242661; 8-pin 0.5 mm opposite-side, 50 mm) — alts: Wuerth WR-FFC 687708050002 (Type 2) / Molex 15166-0076 / GCT 05-08-D-0050-A / SHOU HAN FFC-0.5-8P-50mm-B",
            "description": f"8-pin 0.5 mm opposite-side-contact (1:1 pin-to-pin between these dual-contact connectors) FFC, 50 mm (0.3 mm insert thickness), fitted without a twist; measure pin 1 to pin 1 before power-on; {pairs}",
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
            "mouser": "-",
            "digikey": "455-3667-ND",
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
        (REPO / f"hardware/circuits/variants/{variant}/layout_main.yaml").read_text()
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
