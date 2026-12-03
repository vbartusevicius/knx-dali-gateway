# BOM Cost-Down & DFM Roadmap — KNX-DALI Gateway (`v3` -> `v4` Volume)

- **Date:** 2026-12-03
- **Baseline:** `product/economics.yaml` + `hardware/releases/v3/order_lcsc.csv` (55 unique LCSC lines across `main` + `ui`, plus heavy hand-fit modules)
- **Target:** Push `qty_100` Gross Margin from **~50%** to **>= 65%** (and `qty_500` to **>= 75%**) at `EUR 165 ex-VAT` retail without weakening KNX/DALI isolation or electrical margins.

---

## 1. Ranked Cost & Assembly-Labor Drivers (`v3` Baseline @ Qty 50–100)

| Rank | Driver | Current `v3` Part / Process | Est. Cost @ qty 100 | Engineering Fix | Est. Savings / Unit @ qty 100 | Effort / Risk |
| :---: | --- | --- | ---: | --- | ---: | --- |
| **1** | **AUX Isolated DC-DC (`U9`)** | TRACO `TMR 2411` (SIP-8, hand-fit, `$15–17` Mouser/DK) | **EUR 14.00** + 2 min solder | Replace with **Mornsun `URB2405YMD-6WR3` / `B2405S-2WR3` / `F2405S-2WR3`** or **RECOM `R2S` / `RKE` / `REM`** (2–3 W, 18–36 V in, 5 V 400–600 mA out, `>= 1.5–3 kVDC` functional SELV-AUX <-> SELV-KNX) | **EUR 8.00–10.00** | Medium (re-layout tongue, verify WiFi TX peak `298 mA` & `test_copper_spice.py`) |
| **2** | **Socketed MCU Module (`U3`)** | Seeed XIAO ESP32-C6 (`EUR 6.20`) + `2x` female headers (`EUR 2.00`) + hand solder (`4 min`) | **EUR 10.20** | Migrate to **bare SMT `ESP32-C6-MINI-1-N4`** (`~EUR 2.40` on LCSC/Mouser) + onboard USB-C + ESD + 3.3 V LDO (assembled by JLCPCB SMT) | **EUR 6.00–7.00** | High (`v4` respin + RF keepout + RED re-check) |
| **3** | **Enclosure & Assembly Labor** | 3D-printed 1-DIN case (`EUR 8–9`) + 2-board FFC + OLED hand-fold (`22 min` total assembly) | **EUR 19.50** | Adopt **off-the-shelf 1–2 DIN rail enclosure** (Italtronic Modulbox / CamdenBoss / Phoenix BC, `EUR 3.50–4.50` @ qty 100) with CNC-milled front window + optional **headless (no OLED/UI board)** installer SKU | **EUR 6.00–12.00** (w/ headless SKU) | Medium–High (CAD & mechanical redesign) |
| **4** | **DALI Isolated DC-DC (`REC3`)** | Hand-fit RECOM `REC3` SIP module | **EUR 7.00** | Audit required **reinforced isolation** (`>= 4 kVrms` / `5.5 mm` creepage) — evaluate reinforced SMT/THT Mornsun `G1515S-2WR3` / `QA` / `REM3` medical-grade (`2×MOPP`) at volume pricing | **EUR 1.50–3.00** *(plus closes compliance risk!)* | Medium (mandatory compliance audit) |
| **5** | **JLCPCB Extended Passives** | ~30+ Extended parts across 55 LCSC lines (e.g. `0805` 1% resistors, specialty caps, `B5819W` vs `SS14`/`SS16`, `BC847`/`BC857` vs `MMBT3904`/`3906`) | **EUR 2.00–3.50** @ qty 50 | Consolidate `R`/`C`/BJT/diode families to JLCPCB **Basic** parts (also cuts unique feeder count by 12–18 lines) | **EUR 1.20–2.50** (and **EUR 35–55/order** on small runs) | **Low (Quick Win, zero architecture change)** |
| **6** | **EOL Test Labor** | Manual bench check (`10–15 min/unit`) | **EUR 5.00–7.50** | Build pogo-pin **KNX+DALI loopback EOL jig** (`< 60 s/unit` automated flash + TP/DALI loopback + serial label) | **EUR 4.00–5.50** | Medium (pays back in < 30 units) |

---

## 2. Before vs. After Economics Impact (`EUR 165.00` ex-VAT Retail)

| Scenario | Landed COGS @ qty 50 | GM % @ qty 50 | Landed COGS @ qty 100 | GM % @ qty 100 | Landed COGS @ qty 500 | GM % @ qty 500 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Current `v3` baseline** | EUR 82.50 | 50.0% | ~EUR 71.00 | 57.0% | ~EUR 56.00 *(no respin)* | 66.1% |
| **Quick Wins (`v3.1`: Basic passives + Mornsun AUX + EOL jig)** | EUR 66.00 | **60.0%** | EUR 55.00 | **66.7%** | EUR 44.00 | 73.3% |
| **Volume `v4` (+ bare `ESP32-C6-MINI-1` + OTS DIN shell)** | EUR 54.00 | **67.3%** | EUR 43.00 | **73.9%** | EUR 33.50 | **79.7%** |

## Recommended Sequencing
1. **Do NOT respin to `v4` yet.** First close **E12–E15 + real ETS 5.7/6 bring-up** (`bench/bringup-v3.md`) on physical `v3` hardware.
2. Once EVT passes, execute **Quick Wins (`v3.1`)** + `REC3` reinforced isolation check before ordering a 25–50 unit pilot batch (already clears `>= 60%` GM!).
3. Trigger **`v4` bare-C6 + OTS DIN shell** only after selling out the first 25–50 units.
