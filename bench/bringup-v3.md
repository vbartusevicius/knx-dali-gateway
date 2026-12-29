# EVT Bench Bring-Up & Closure Plan — KNX-DALI Gateway (`v3` 1-DIN / `v2` 2-DIN)

Generated: 2026-12-03. Scope: physical validation required to close open findings **E12–E17** (`hardware/docs/review-2026-10-23.md`), real **ETS 5.7/6** TP-bus commissioning, and **DALI RMT** waveform timing.
Log every capture (oscilloscope CSV/PNG, ETS log, serial trace) under `bench/results/<YYYY-MM-DD>-<test>/` before removing any `strict-xfail` marker in `hardware/tests/test_circuit_physics.py`.

## Safety & Isolation Rules (MANDATORY)
- **DALI is NOT assumed SELV** (`5.5 mm` reinforced barrier to KNX/AUX/USB).
- **NEVER plug USB-C while connected to a live KNX or DALI installation** unless using a verified USB galvanic isolator (`>= 2.5 kV`). Flash over USB-C with external wiring disconnected.
- Use a dedicated bench KNX PSU (e.g. `29 V` bus with choke) and an isolated bench DALI ballast/load — never point test harnesses at a live building KNX installation.

## Equipment Required
- Bench DC PSU (`24–30 V`, current-limited, set `0.5 A`) for the `v3` mandatory `24 V` field input (`J3`) / `v2` AUX input + bench KNX TP PSU (`29 V` + choke) + USB/IP KNX interface for ETS 5.7/6
- Oscilloscope (`>= 100 MHz`, 4-ch, isolated differential probe or battery-powered scope when probing DALI side)
- DMM + thermal camera (or thermocouple) + 1–2 real DALI-2 / DT8 ballasts + `68 Ω / 10 W` load resistor (simulating 220–250 mA DALI bus short)

---

## Stage 0 — Unpowered Inspection & Isolation Verification

| Step | Check | Pass Criterion |
| --- | --- | --- |
| 0.1 | Visual & rework check | Confirm rev C/D rework items (`hardware/docs/rework-*.md`), `NCN5130` QFN fillets, `TLP383` (`U4–U6` on v2 / `U9`,`U10` on v3) orientation, `D_CLS` (`US1J`) orientation (cathode to `+24V`), `JP1` jumper state (v2 only — removed on v3), and 8-pin FFC Type A/B orientation between `main J4` and `ui J1` |
| 0.2 | Galvanic isolation (DMM / `500 V` megaohmmeter) | DALI terminals to KNX/USB GND: `>= 100 MΩ` (open circuit); confirm the board is clean of flux and solder under `U4–U6` & `REM3` (v2: cutout slots) / around `T1` (v3: no slot, `2.75 mm` copper-free on both sides of its bare core) |
| 0.3 | Rail-to-GND resistance (XIAO unplugged) | `+5V_BUCK`, `+5V`, `+3V3_TRX`, `+3V3` all `> 1 kΩ` to `GND` |

---

## Stage 1 — Power-Up & Closure of Findings E12, E14, E15

| Finding | Test Procedure | Pass Window / Target | Evidence to Commit |
| --- | --- | --- | --- |
| **E12 (WiFi TX peak & AUX hot-unplug) — v2 only** | Power AUX at `24.0 V` (`I_lim = 300 mA`) + KNX at `29.0 V`. Trigger continuous Wi-Fi TX burst (`21 dBm`), then physically unplug AUX while monitoring `+5V` (`C23`) and `+3V3` on scope (`50 µs/div`, falling-edge trigger at `4.5 V`). **Not applicable to v3** — the 24 V field input is mandatory (no AUX converter, no TRN 3-2411). | `+5V` minimum stays `>= 4.2 V` (zero ESP32-C6 brownout reset); `+3V3` stays `>= 3.0 V` | `e12_aux_unplug_scope.png/.csv` |
| **E14 (KNX loss kills DALI PSU) — v2 only** | Power both AUX + KNX with internal DALI PSU enabled (`JP1` fitted). Disconnect KNX bus; verify `SAVEB` pulses low (v3: it reads high again once the NCN5130 is unpowered; the KNX LED must blink red within `6 s`), firmware logs & flushes WITHOUT asserting `DALI_SUPPLY_OFF`, and `DaliPsuMonitor` stays active. On **v3** the equivalent is: power `24 V` at `J3` + KNX at `29 V`, enable the internal flyback supply, disconnect KNX, same SAVEB/DaliPsuMonitor checks. | DALI bus remains `15–16 V` (v3: `VISO ~17 V`) continuously across KNX outage; DALI short protection still trips on fault | `e14_knx_outage_log.txt` |
| **E15 (UART TX back-power into unpowered NCN5130)** | Power the system rail only (v2: AUX; v3: `24 V` on `J3`), KNX bus disconnected. Measure voltage on `+3V3_TRX` and current through `R9` (`1 kΩ` on `GPIO16` / `KNX_RXD`). Reconnect KNX bus and verify clean `NCN5130` POR and TP communication recovery. | `+3V3_TRX < 0.3 V` when `GPIO16` is driven low/input on `SAVEB` low; 10/10 clean KNX reconnects | `e15_ncn_backpower.csv` |
| **KNX-only fallback — v2 only** | Disconnect AUX, power via KNX red/black (`21 V` worst-case bus, `40 mA`). Confirm boot, OLED pages, modem-sleep Wi-Fi, and ETS programmability. **v3 cannot run KNX-only** — `24 V` on `J3` is mandatory. | Boots cleanly at `21 V` KNX bus without reboot loop | `knx_only_21v_log.txt` |

---

## Stage 2 — DALI Physical Layer & Closure of Findings E13, E16, E17

| Finding | Test Procedure | Pass Window / Target | Evidence to Commit |
| --- | --- | --- | --- |
| **E13 (TX active half-bit stretch)** | Transmit `0xFF` / `0xAA` DALI forward frames via RMT; capture DALI bus waveform on scope (`50 µs/div`) across `100 mA` and `250 mA` external bus supplies **and on our internal supply**. Measure actual active-low half-bit width vs `IEC 62386-101` (`416.7 µs ± 16.7 µs`, i.e. `400–433 µs`). | Bus low half-bit `400–433 µs` with the firmware trim of `17 µs` on an external supply (`tx_active_trim_us`) and `25 µs` on ours (`tx_active_trim_internal_us`); simulated `406–428 µs` and `405–430 µs` over part, bus and temperature spread (`hardware/tests/test_spice_dali_timing.py`). If it is outside, adjust the trim of that supply and record the measured stretch | `e13_dali_tx_before_after.png/.csv` |
| **E16 (DALI RX switching threshold)** | Apply variable bench PSU (`6.0 V -> 10.5 V` in `0.2 V` steps) to DALI terminals; record exact bus voltage where `DALI_RX` toggles. | Low guaranteed `<= 6.5 V`, High guaranteed `>= 9.5 V` (`IEC 62386-101` window, predicted `~8.5 V` typ) | `e16_rx_threshold.csv` |
| **E17 (isolated DALI supply droop & sustained short)** | Monitor the isolated supply output (v2: `REM3` `+15V_DALI`; v3: LM5180 `VISO` `~17 V`) during a full 16-bit frame + `1.3 ms` collision break, then short DALI bus for `5 s` (both with MCU running AND with MCU unpowered/held in reset). Measure `Q1` (`MJD45H11`) temperature (v3 also `U5`/`T1`). | Supply recovers cleanly without latch-off (v3: LM5180 hiccup at `~166 mA`); `DaliPsuMonitor` shuts down short within spec; verify safe dissipation if MCU unpowered | `e17_dali_short_scope.png` |
| **Real Ballast DT8 / Multi-Master** | Connect real DALI-2 gear (+ input device if available); run discovery, addressing, arc dimming (`0..254`), DT8 Tc/xy/RGBWAF, and collision test. | 100% reliable commissioning & status readback | `dali_ballast_log.txt` |

---

## Stage 3 — Real ETS 5.7 / 6 & UI/Thermal Verification

1. **ETS `.knxprod` Validation:**
   - Import signed `KnxDaliGateway.knxprod` into real **ETS 5.7 / ETS 6** (verify zero XML/schema/checksum warnings).
   - Assign physical address via right-button `RESET` 5 s hold (KNX programming mode), execute full Application Download over TP bus, verify Group Object switching/dimming/DT8 status feedback.
   - Test ETS online-button JavaScript API (`DaliGateway.script.js`) — confirm API names work in real ETS (currently unverified).
2. **UI & Enclosure Fit:**
   - Verify OLED rotation, 3x `WS2812B` colors, left/right `B3U-1000P` ADC ladder button taps/holds through printed spring tabs, and `1-DIN` / `2-DIN` neighbor rail fit + thermal soak (v2: `Q1`, `REM3`, `NCN5130`, `TRN 3-2411`; v3: `Q1`, `U5`, `T1`, `NCN5130` < `75 °C` closed case at `25 °C` ambient).
