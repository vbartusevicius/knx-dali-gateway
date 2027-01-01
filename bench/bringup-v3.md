# EVT Bench Bring-Up & Closure Plan — KNX-DALI Gateway (`v3`, 1-DIN)

Generated: 2026-12-03. Scope: physical validation required to close open findings **E13–E17** (`hardware/docs/review-2026-10-23.md`), real **ETS 5.7/6** TP-bus commissioning, and **DALI RMT** waveform timing.
Log every capture (oscilloscope CSV/PNG, ETS log, serial trace) under `bench/results/<YYYY-MM-DD>-<test>/` before removing any `strict-xfail` marker in `hardware/tests/test_circuit_physics.py`.

## Safety & Isolation Rules (MANDATORY)
- **DALI is NOT assumed SELV** (`5.5 mm` reinforced barrier to KNX/AUX/USB).
- **NEVER plug USB-C while connected to a live KNX or DALI installation** unless using a verified USB galvanic isolator (`>= 2.5 kV`). Flash over USB-C with external wiring disconnected.
- Use a dedicated bench KNX PSU (e.g. `29 V` bus with choke) and an isolated bench DALI ballast/load — never point test harnesses at a live building KNX installation.

## Equipment Required
- Bench DC PSU (`24–30 V`, current-limited, set `0.5 A`) for the mandatory `24 V` field input (`J2`) + bench KNX TP PSU (`29 V` + choke) + USB/IP KNX interface for ETS 5.7/6
- Oscilloscope (`>= 100 MHz`, 4-ch, isolated differential probe or battery-powered scope when probing DALI side)
- DMM + thermal camera (or thermocouple) + 1–2 real DALI-2 / DT8 ballasts + `68 Ω / 10 W` load resistor (simulating 220–250 mA DALI bus short)

---

## Stage 0 — Unpowered Inspection & Isolation Verification

| Step | Check | Pass Criterion |
| --- | --- | --- |
| 0.1 | Visual check | Confirm `NCN5130` QFN fillets, `TLP383` (`U9`, `U10`) orientation, `D_CLS` (`US1J`) orientation (cathode to `+24V`), and the flat cable with the meter check of `hardware/releases/v3/README.md` |
| 0.2 | Galvanic isolation (DMM / `500 V` megaohmmeter) | DALI terminals to KNX/USB GND: `>= 100 MΩ` (open circuit); confirm the board is clean of flux and solder around `T1` (no slot, `2.75 mm` copper-free on both sides of its bare core) |
| 0.3 | Rail-to-GND resistance (XIAO unplugged) | `+5V`, `+3V3_TRX`, `+3V3` all `> 1 kΩ` to `GND` |

---

## Stage 1 — Power-Up & Closure of Findings E14, E15

| Finding | Test Procedure | Pass Window / Target | Evidence to Commit |
| --- | --- | --- | --- |
| **E14 (KNX loss must not stop the DALI supply)** | Power `24 V` at `J2` + KNX at `29 V`, enable the internal DALI supply, then disconnect the KNX bus. Verify `SAVEB` pulses low and reads high again once the `NCN5130` is unpowered, the KNX LED blinks red within `6 s`, the firmware logs & flushes WITHOUT releasing `DALI_PSU_EN`, and `DaliPsuMonitor` stays active. | DALI bus stays up (`VISO ~17 V`) continuously across the KNX outage; DALI short protection still trips on fault | `e14_knx_outage_log.txt` |
| **E15 (UART TX back-power into unpowered NCN5130)** | Power the system rail only (`24 V` on `J2`), KNX bus disconnected. Measure voltage on `+3V3_TRX` and current through `R9` (`1 kΩ` on `GPIO16` / `KNX_RXD`). Reconnect KNX bus and verify clean `NCN5130` POR and TP communication recovery. | `+3V3_TRX < 0.3 V` when `GPIO16` is driven low/input on `SAVEB` low; 10/10 clean KNX reconnects | `e15_ncn_backpower.csv` |

---

## Stage 2 — DALI Physical Layer & Closure of Findings E13, E16, E17

| Finding | Test Procedure | Pass Window / Target | Evidence to Commit |
| --- | --- | --- | --- |
| **E13 (TX active half-bit stretch)** | Transmit `0xFF` / `0xAA` DALI forward frames via RMT; capture DALI bus waveform on scope (`50 µs/div`) across `100 mA` and `250 mA` external bus supplies **and on our internal supply**. Measure actual active-low half-bit width vs `IEC 62386-101` (`416.7 µs ± 16.7 µs`, i.e. `400–433 µs`). | Bus low half-bit `400–433 µs` with the firmware trim of `17 µs` on an external supply (`tx_active_trim_us`) and `25 µs` on ours (`tx_active_trim_internal_us`); simulated `406–428 µs` and `405–430 µs` over part, bus and temperature spread (`hardware/tests/test_spice_dali_timing.py`). If it is outside, adjust the trim of that supply and record the measured stretch | `e13_dali_tx_before_after.png/.csv` |
| **E16 (DALI RX switching threshold)** | Apply variable bench PSU (`6.0 V -> 10.5 V` in `0.2 V` steps) to DALI terminals; record exact bus voltage where `DALI_RX` toggles. | Low guaranteed `<= 6.5 V`, High guaranteed `>= 9.5 V` (`IEC 62386-101` window, predicted `~8.5 V` typ) | `e16_rx_threshold.csv` |
| **E17 (isolated DALI supply droop & sustained short)** | Monitor the isolated supply output (LT8301 `VISO` `~17 V`) during a full 16-bit frame + `1.3 ms` collision break, then short DALI bus for `5 s` (both with MCU running AND with MCU unpowered/held in reset). Measure the temperature of the limiter FETs `Q4`, `Q5`, `Q6` (`AOD444`), `U5`, `D_CLAMP` and `T1`. Also measure `U5` `SW` (pin 4, short ground spring) at start-up and full load from `30 V`: `< 65 V`; `U5` `VIN` when the supply is switched on: `< 42 V`; and `VISO` with an idle bus: `15.5-19.5 V`. Restart under full load with `T1` hot: `SW` current peaks below `2 A` and no repeated restarts. | Supply recovers cleanly without latch-off (ATL431 limiter at `~166 mA`, then hiccup through the `U5` enable pin); `DaliPsuMonitor` shuts down short within spec; verify safe dissipation if MCU unpowered | `e17_dali_short_scope.png` |
| **Real Ballast DT8 / Multi-Master** | Connect real DALI-2 gear (+ input device if available); run discovery, addressing, arc dimming (`0..254`), DT8 Tc/xy/RGBWAF, and collision test. | 100% reliable commissioning & status readback | `dali_ballast_log.txt` |

---

## Stage 3 — Real ETS 5.7 / 6 & UI/Thermal Verification

1. **ETS `.knxprod` Validation:**
   - Import signed `KnxDaliGateway.knxprod` into real **ETS 5.7 / ETS 6** (verify zero XML/schema/checksum warnings).
   - Assign physical address via right-button `RESET` 5 s hold (KNX programming mode), execute full Application Download over TP bus, verify Group Object switching/dimming/DT8 status feedback.
   - Test ETS online-button JavaScript API (`DaliGateway.script.js`) — confirm API names work in real ETS (currently unverified).
2. **UI & Enclosure Fit:**
   - Verify OLED rotation, 3x `WS2812B` colors, left/right `B3U-1000P` ADC ladder button taps/holds through the printed spring levers (they click and spring back), the cover hooks and its two `M2 × 6` screws, and `1-DIN` neighbor rail fit + thermal soak (`Q4`–`Q6`, `U5`, `T1`, `NCN5130` < `75 °C` closed case at `25 °C` ambient).
