# v3 power-architecture redesign

Status: **placed, routed and released; not measured on a board**. Every number
below is datasheet-quoted or computed by a committed script; the bench gates are
listed under "Pending gates".

## 1. What changed vs v2/old-v3

| Item | Old v3 | New v3 |
| --- | --- | --- |
| Core 5 V | KNX bus → SCT2400 buck (+ AUX TMR/TRN + TPS2121/TLV803 hand-over) | mandatory 24 V → SCT2601 600 mA buck only |
| MCU power | KNX-derived | +5V from the 24 V buck (XIAO behind LM66100, unchanged) |
| DALI PSU | REM3-2415S/A/CTRL DIP-24 (unavailable) | LT8301 PSR flyback + Coilcraft TA7788-ALD (~17.0 V) |
| DALI on/off | JP1 jumpers + CTRL opto (active-low OFF) | no JP1; GPIO1 = `DALI_PSU_EN` **active-HIGH enable**, hardware default OFF |
| DALI limiter | MJD45H11 + BC857 PNP pair, ~2.7 W in a sustained short | 2× AOD444 + ATL431A limiter in the transformer return ≈166 mA (rated: ≥160 mA guaranteed, ≤185 mA — lead re-rate for TA7788 Isat) + separate DA2 blocking FET + continuous-limit hiccup on LT8301 EN |
| KNX↔MCU UART | direct (1 k series R only) | TI ISO7721DR digital isolator (1 fwd + 1 rev, 3000 Vrms — D package; DW would be 5000 Vrms) |
| SAVEB | direct | TLP383, same polarity (low = save request) |
| Connectors | J2 AUX 2-pin + J3 DALI 2-pin + JP1 | J2 (24 V) = 1 GND, 2 +24 V; J3 (DALI) = 1 DA2, 2 DA1; both DG127-5.08-02P since 2026-12-30 (front reads +24V 0V DA1 DA2) |
| Domains | GND / GNDA / GNDD | GND (SYS) / GNDK (KNX) / GNDD (DALI); GNDK↔GND bridged only by U3, U4; GNDD↔GND only by T1, U7, U8, U9 |

## 2. Blocks

- `blocks/sys24.py` — J2.2/1 input → F1 PTC 1.1 A/33 V → D2 SS36 reverse block
  → `+24V` → D1 SMCJ30A TVS → SCT2601 buck → `+5V`.
- `blocks/knx_iso.py` — NCN5130 on the bus only; ISO7721DR UART crossing;
  TLP383 SAVEB crossing.
- `blocks/dali_psu.py` — LT8301 flyback (+24V → ~17.0 V @ GNDD), ZDC primary
  clamp (SMAJ16A + US1J), default-off EN chain, SS110/AOD444/ATL431
  feed+limiter, TLP383 hiccup, unchanged bridge/TX/RX interface.
- `variants/v3/main.py` — wires the four blocks + terminals J2 and J3.

## 3. Key numbers

### 24 V input / core rail
- Input spec 18–32 V. PTC hold 1.1 A > worst-case input current. SMCJ30A
  (breakdown ≥ 33.3 V) clamps ≤ 39.6 V at 7.5 A and ≤ 42 V at 13.9 A, the abs
  max of the LT8301 input (10/1000 µs pulse, 25 °C; a longer surge heats D1 and is
  not covered); SS36 60 V, SCT2601 65 V. A stiff supply above 45 V
  (48 V wired in by mistake) is not survivable. Plugging in a live supply can ring
  above it too: wire first, then switch the supply on.
- SCT2601: EN UVLO 100k/20k → on ≈ 7.3–7.8 V « 18 V; FB divider → 5.0 V;
  L2 22 µH (Isat 1.1 A); catch SS36.

### Isolated DALI supply (cycle-engine proof, see §6)
- **Transformer selection (lead decision 2026-12)**: Wuerth 750318207 was
  rejected for safety (datasheet states BASIC insulation, 567 Vrms) and no
  catalogue part met (reinforced, L 25-40 µH, n 1.2-1.5, Isat ≥1.73 A,
  ≤12 mm, stocked).  Resolution: **Coilcraft TA7788-ALD** — manufacturer-
  documented REINFORCED insulation (Doc 1320: "designed to meet reinforced
  insulation class with 8 mm creepage and clearance"), 5000 Vrms 1-min
  hipot — combined with a **reduced rated output**: 64 gear × 2 mA =
  128 mA line → supply guarantees **≥160 mA** (max 160 mA for gear+input
  devices is the new spec limit), limiter nominal ~166 mA, **≤185 mA**
  absolute.  At ~3.0 W output the steady full-load Ipk ≈ 0.91-1.04 A
  (analytic BCM + engine) vs Isat 1.4 A typ at 25 °C.  **TA7788-ALD data**
  (Doc 1320): Lp 25 µH ±5 %, ratio 1:1.25:0.75 (Pri 2·–3, Sec1 8·–6,
  Sec2 7·–5 open, pins 1/4 NC), Llk ≤0.6 µH, DCRmax 0.265/0.437/0.235 Ω,
  Isat 1.4 A (30 % L drop, 25 °C), AEC-Q200 G1 −40..+125 °C, max part
  temp +160 °C, 10×17×6 mm (vs 12 mm height limit).  Rated example:
  Si828x 7–24 V → 15 V/0.13 A + 9 V/0.13 A ≈ 2 W @ 250 kHz — our ~3.0 W
  is above that; justification by loss budget below (T1 copper ~0.15 W +
  core est ~0.15-0.25 W (est.) → ΔT est ~20-30 K, T_part ≪ 160 °C) —
  **bench gate**.
- Hot saturation: Coilcraft publishes no L(T) for TA7788; the 100 °C Isat
  ~1.0-1.15 A figure is an **estimate** from the 30%-drop point scaled by
  typical power-ferrite Bsat fall (~22-30 % @100 °C).  Full-load Ipk
  1.04 A max ≈ that estimate — margin thin at the 185 mA/18 V corner,
  flagged for bench (engine + estimate, not proven).
- **T1 is below two LT8301 data sheet recommendations**: a saturation current above
  2 A (T1: 1.4 A at 25 °C), and about 30 % more inductance than the 21.7 µH minimum
  (T1: 23.75 µH at −5 %, 9 % more). Steady load stays below saturation; start-up
  runs at the 1.375–1.55 A limit and can saturate a hot T1 — **bench gate**.
- LT8301 PSR (replaced the LM5180, which no shop had in stock, on 2027-01-01):
  VOUT = 100 µA·140k/0.8 − ~0.45 ≈ **17.0 V**; with all tolerances 15.96–18.19 V
  (DALI needs 12–20.5 V). No RSET, TC or soft-start parts. EN/UVLO must not exceed
  VIN, so 10k (R15) sits between C_EN and the pin.
- SW peak (cycle engine, worst-case clamp): **54 V** at 32 V input and **62 V** during
  a 7.5 A surge, limit 65 V. Not modelled: a few ns of overshoot from the clamp
  loop (about 17 nH estimated) — **bench gate**, at start-up and full load. D_FLY PIV ≤ 57 V « 100 V.
- **Power margin**: 3.95 W at the 1.20 A MIN limit and 20.4 V vs 3.21 W required
  → **1.23×**; 3.74 W at 18 V → 1.17×. All tolerances together with a hot, saturating
  transformer: weakest unit 163 mA (160 mA rated).
- **Overload**: at the 1.55 A max limit the ramp reaches 1.8 A (25 °C Isat) or 2.0 A
  (hot estimate), below the 2.2 A overcurrent threshold.
- ZDC clamp: SMAJ16A + US1J across the primary. The data sheet asks for a zener
  below 65 V − VIN(MAX) = 33 V; it must also stay above the 14 V reflected voltage.
- Feed: +VISO → SS110 → DA1; **limiter in the secondary return**:
  T1.8 → VISO_RTN → per-FET 30R 1% ballast (1210, C620679) → 2× AOD444
  (D=GNDD,S=LIM_Sx) → GNDD — every loop incl. TX-clamp passes the limiter.
  ATL431A pinches the gates so avg source drop = 2.5 V →
  I_lim = 2×2.495 V/30 Ω ≈ **166 mA** (163–170 mA incl. ATL431-A ±1 % +
  R 1 %; ≥160 mA guaranteed, ≤185 mA — lead re-rate). Per-FET ballast
  tolerates ±0.4 V Vth spread.
- Separate blocking FET: DA2 → AOD444 → GNDD, gate pulled to +VISO,
  BZT52C12 clamp.
- Hiccup: TRIP = 4.7 µF integrates the limiter drop via 100k; 1N4148W
  resets it every bus-high half-bit; second ATL431 (47k/100k divider,
  ~3.7 V) sinks the TLP383 LED → opto discharges 22 µF C_EN → converter
  off; EN recharges via 180k||1M (~1.3 s retry). Traffic keeps TRIP reset;
  only continuous limiting trips.
- Default OFF: GPIO1 hi-Z/low → Q_EN1 off → g_en high → AO3401A off and
  2N7002 clamps EN to GND < 1 ms. Driven-HIGH GPIO1 charges C_EN through
  180k (≈1.3 s to 1.24 V). Unprogrammed MCU → supply OFF.
- NCN5130 VDD1M: NO decoupling capacitor — datasheet Table 1: pin 20 is
  "Current Monitor Input 1 of Voltage Regulator 1" (analog input,
  ≤3.6 V), not a supply rail; Table 6 assigns the DC1 load cap (C10,
  8-10 µF) to VDD1 only, with R2 0.47-1 Ω between VDD1M and VDD1.
  Net renamed DC1_MON so `schematic_erc_audit.py` does not misclassify it
  (MISSING_IC_DECOUPLING exception documented here).

### KNX side
- NCN5130 on GNDK; UART through ISO7721DR; SAVEB through TLP383.

## 4. Firmware change (documented, required)

`D1/GPIO1`: was `DALI_SUPPLY_OFF` (active-low off), is now `DALI_PSU_EN`
(active-**HIGH** enable). Everything else unchanged.

## 5. Parts (new/changed)

| Ref | Part | LCSC | Note |
| --- | --- | --- | --- |
| U1 | SCT2601TVBR | C2931912 | TSOT-23-6 |
| U5 | LT8301ES5#TRMPBF | C68269 | TSOT-23-5, no pad underneath |
| T1 | Coilcraft TA7788-ALD | — (Mouser 994-TA7788-ALD, DigiKey 240-TA7788-ALD-ND) | reinforced 5 kVrms, 8 mm, 6 mm tall |
| D_CLAMP | SMAJ16A | C74561 | ZDC clamp zener |
| D_CLS | US1JW | C169407 | ZDC blocking diode |
| U3 | ISO7721DR | C366164 | TI, 5 kVrms, default-high |
| Q_LIM A/B, Q_BLK | AOD444 | C33216 | 3× DPAK |
| R_S ×2 | 30R 1% 1210 | C620679 | UNI-ROYAL 1210W2F300JT5E, stock ~9.4k |
| R_FB | 140k 1% | C17460 | RFB for NPS 0.8 |
| R_E2 | 180k 1% | C17501 | EN feed (was wrongly mapped to C17622=30R — fixed) |
| R_DIV_T | 47k 1% | C17713 | TRIP divider top |
| U_LIM, U_TRIP | ATL431AIDBZR | C134067 | DBZ 1=K/2=REF/3=A — ATL432 swaps pins, do not substitute |
| U7–U9 | TLP383 | C3002263 | hiccup/TX/RX optos |
| F1 | 1812L110/33MR | C142747 | PTC 1.1 A hold |
| D1 | SMCJ30A | C224048 | input TVS |
| D2,D9 | SS36 | C16015 | rev-polarity + catch |
| D_FLY,D_SER | SS110 | C2482 | 100 V diodes |
| J2, J3 | DG127-5.08-02P-14-02A(H) | C691860 | 5.08 mm 2-pole |

## 6. Verification status

- SKiDL ERC: **0 errors** (`gen_circuits.py`, 2027-01-01).
- **Cycle-by-cycle proof (`test_spice_v3_flyback.py`, 17/17 pass)** runs the
  deterministic engine `hardware/scripts/lt8301_cycle.py`: analytic BCM
  phases (ON ramp through Lp+DCR, demag at NPS·Ipk, 430 kHz clamp), per-cycle
  PSR plateau integration toward IRFB·RFB = 14.0 V, foldback ~10 kHz
  + burst skip below the tON-MIN floor, 2.2 A overcurrent bound, real 150 pF
  Coss ring capped by the board ZDC clamp. NO injected clock, NO lumped
  2.2 nF Coss. Engine constants are guarded 1:1 against `dali_psu.py`.
  - An averaged ngspice deck (`spice_emit.py`) proves the board-level cases.
- `test_spice_v3.py` (averaged full-board ngspice): limiter window,
  hiccup trip/retry, external-supply both polarities,
  reverse/surge, TX-low clamp, unpowered domains, default-off: pass.
- Layout-dependent gates (independent_pinout, boards_routed, copper_spice): pass
  on the routed board of 2027-01-01.
- `hardware-product-os/scripts/schematic_erc_audit.py` runs on every
  regenerated netlist; the DC1_MON rename is the documented exception for
  the VDD1M monitor pin (see §3 KNX note).

### Loss budget (hand calc, 24 V / 170 mA → ~2.9 W, in lt8301_cycle.py header)
primary DCR ~0.04 + secondary DCR ~0.10 + D_FLY ~0.08 + Rds ~0.07 +
Coss/ring ~0.02 + ZDC clamp ~0.10 + bias ~0.02 W → η ≈ 0.82.
T1 share ≈ copper ~0.14 W + core ~0.15-0.25 W (est.) → est ΔT ~20-30 K —
the 2 W Si828x example rating is output power, not a thermal limit.

### Pending gates (bench)
1. SW peak with a short ground spring at 30–32 V: below 65 V. The engine caps SW at
   the clamp voltage, so it does not prove this margin.
2. Bench: flyback start-up/regulation at 18/24/32 V, limiter ~166 mA,
   hiccup duty, isolation hipot, KNX UART through ISO7721, VISO ≤ 22.5 V
   overshoot at load dump (sim says 17.4 V max).
3. T1 hot-saturation: prove Ipk < hot Isat at 100 °C on the bench
   (estimate says ~1.04 A vs ~1.0-1.15 A — thin margin at the 185 mA
   corner); measure T1 temp rise at 3.0 W.
4. Overload: measure true peak incl. sense delay at 100 °C vs the
   2.2 A overcurrent threshold (engine estimate 2.0 A).

## 7. Risks / open decisions for the owner

- **TA7788-ALD not on JLC** — external/consignment line (Mouser/DigiKey).
- **Min-limit margin** — 1.23× at 20.4 V (≥1.15 required).
- **BOM delta**: −REM3 (~€9), −JP1, −MJD45H11+BC857, −TMR/TRN+TPS2121+TLV803;
  +LT8301 (~€5.5), +T1 TA7788-ALD (~€3-4 est.), +ISO7721 (~€0.5), +3×AOD444,
  +clamp diodes, +~25 passives ≈ **−€4…−€6/unit**.
- Firmware: `DALI_PSU_EN` polarity change — one-line change + soak test.
