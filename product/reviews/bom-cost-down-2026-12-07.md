# BOM Cost-Down Roadmap & Applied Swaps — `knx-dali-gateway` (2026-12-07)

Executed via `/hardware-product-os:bom-cost-down --apply` with live JLCPCB API verification (`2026-12-07`) and full Docker `eda` release (`v3` & `v2`) + pytest verification.

## 1. Quick Wins Applied (Zero Respin — Basic Swap + Critical Low-Stock Fix)

| Designator(s) / Key | Before | After | Live Stock | Impact |
| --- | --- | --- | ---: | --- |
| `47n 50V 0805` (`common.py`) | `C107154` (`CC0805KRX7R9BB473`, YAGEO Ext.) | **`C53134`** (`CL21B473KBCNNNC`, Samsung **Basic**) | `98,982` | `−$3.00/order` |
| `Q1` (`MJD45H11` DPAK pass PNP) | `C48580717` (`MJD45H11`, CJ — **ONLY `34` IN STOCK!**) | **`C551530`** (`MJD45H11J`, JSMC — identical `1/2/3` DPAK pads) | **`75,604`** | **2,200× stock**, removes imminent OOS blocker |

- **Totals Applied:** `Basic` parts **`21 -> 22`**, `Extended` parts **`39 -> 38`** (`−$3.00/order`), plus eliminated an imminent OOS stop-ship on `MJD45H11`.
- **Verification:** `jlc_parts.py snapshot` + `release.py v3` & `release.py v2` (all JLC parts pin-for-pin OK) + `v3` & `v2` pytest.

## 2. Rev-B Volume Cost-Down Roadmap (Deferred — Requires Respin)
1. **Reinforced isolated DALI DC-DC (`REM3-2415S/A/CTRL`, `$47–$70`/ea, 13 wk LT):** Source volume alternate (`TRACO THM 3-2413` / `Murata MGJ2` / custom push-pull transformer `SN6505B` + Wurth `750315240`, `~EUR 8/u` vs `EUR 45/u`) -> **`−EUR 35+/u`**.
2. **Single-sided consolidation & bare `ESP32-C6-MINI-1`:** Eliminates double-sided setup + XIAO socket hand-fit (`~EUR 4/u` + `10 min` labor).
3. **Dual-sourcing watch:** `C513000` (`NCN5130MNTWG`, stk `176`) and `C135248` (`SMNR4012-4R7MT`, stk `306`) — keep DigiKey/Mouser backup SKUs ready for pilot `qty_50`.
