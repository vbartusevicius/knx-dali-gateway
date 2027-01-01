# Hardware design facts (v3)

The gateway is one 1-DIN device (`18 mm`) with two boards. v2 (2 DIN) was dropped on 2026-12-29; its files are in
the git history (`38a1903`).

| Topic | Fact |
|---|---|
| Boards | `main` two-sided vertical, `ui` single-sided `F.Cu` SMT + `B.Cu` hotbar `J2` |
| Power | mandatory `24 V` input on `J2`; the KNX bus powers only the `NCN5130`, behind an isolator |
| DALI supply | **LT8301 PSR flyback** (Coilcraft `TA7788-ALD`, reinforced, 8 mm creepage, ~17 V) with a hardware current limiter: **max 160 mA for DALI gear and input devices** (64 gear × 2 mA is 128 mA; the limiter window is 163–185 mA) |
| Main-to-UI link | 8-pin 0.5 mm opposite-side-contact FFC (`50 mm`, `C5242661` / alt `C42416274`) through a `1.6 × 6.0 mm` UI slot |
| Field terminals | two Degson `DG127-5.08-02P-14-02A(H)` (`C691860`) 2-pole 5.08 mm THT screw terminals (IEC 250 V / 15 A, `1.5 mm²`): `J2` = 1 `0V`, 2 `+24V`; `J3` = 1 `DA2`, 2 `DA1`; wires enter from the top, screws face round holes in the right wall |
| KNX terminal | one Phoenix `PST 1,0` pin strip on `main` (red/black, right-side pocket) |
| Display | `QG-6428TSWCG02`, flex `NFP1312-34A` or `NFP1312-15AY`: 0.96" `64×128` portrait `SSD1312` (`14 × 28 mm`, 14-pin 0.62 mm solder FPC), same as esp-measurement-platform |
| Case | side-opening clamshell, 3 hooks on the left and 2 `M2 × 6` screws from the front, UI snaps |

## Unified XIAO ESP32-C6 Pin Map

| XIAO Pin | ESP32-C6 GPIO | Schematic Net | Direction | Function |
|---|---|---|---|---|
| **1 (`D0`)** | `GPIO0` | `LED_DATA` | Output (RMT) | Drives the 5 V `SN74AHCT1G125` level-shifter (`U1` on UI) into the 3-LED `WS2812B-MINI-V6` chain |
| **2 (`D1`)** | `GPIO1` | `DALI_PSU_EN` | Output | **Active-HIGH** enable of the LT8301 flyback DALI rail (default off) |
| **3 (`D2`)** | `GPIO2` (`ADC1_CH2`) | `BTN_LADDER` | Analog in | Reads the two-button resistor ladder on the UI board (`SW1` SCROLL left, `SW2` RESET right) |
| **4 (`D3`)** | `GPIO21` | `NC` | Unused | Unconnected spare GPIO |
| **5 (`D4`)** | `GPIO22` | `I2C_SDA` | I2C | SSD1312 OLED data (`4.7k` pull-up to `+3V3`, I2C address `0x3C`) |
| **6 (`D5`)** | `GPIO23` | `I2C_SCL` | I2C | SSD1312 OLED clock (`4.7k` pull-up to `+3V3`) |
| **7 (`D6`)** | `GPIO16` | `KNX_RXD_SYS` | Output (`UART1 TX`) | MCU TX -> `NCN5130` pin 27 (`SDI/RXD`, 19200 baud 9-bit) via the `ISO7721` digital isolator + `1k` series resistor |
| **8 (`D7`)** | `GPIO17` | `KNX_TXD_SYS` | Input (`UART1 RX`) | `NCN5130` pin 28 (`SDO/TXD`) -> MCU RX via the `ISO7721` digital isolator |
| **9 (`D8`)** | `GPIO19` | `DALI_RX` | Input (RMT RX) | From DALI RX optocoupler (`U6` on `main`); bus idle high = `DALI_RX` low (`dali_invert_rx = true`) |
| **10 (`D9`)** | `GPIO20` | `KNX_SAVEB` | Input | `NCN5130` pin 36 (`SAVEB`, open-drain with `10k` pull-up to `+3V3`); goes low when KNX bus voltage drops; crosses the barrier through a `TLP383` optocoupler (same polarity: low = save request) |
| **11 (`D10`)** | `GPIO18` | `DALI_TX` | Output (RMT TX) | Drives DALI TX optocoupler LED (`U5` on `main`); high = bus pulled low (`dali_invert_tx = false`) |
| **12 (`3V3`)** | — | `+3V3` | Power out | 3.3 V output from the XIAO's onboard regulator, powering SELV logic, pull-ups and the OLED |
| **13 (`GND`)** | — | `GND` | Ground | SELV-SYS ground |
| **14 (`5V`)** | — | `+5V_XIAO` | Power in | Fed from the `24 V` `SCT2601` buck (`+5V`) through the `LM66100` ideal diode so USB-C power cannot back-feed the buck. |

Core rail: the mandatory `24 V` field input (`J2` pin 2) feeds F1 PTC + `D2` reverse block + `D1` `SMCJ30A` TVS into the `SCT2601` buck for `+5V`.

## Addressable Status LEDs (`D0 / GPIO0 = LED_DATA`)

Three `WS2812B-MINI-V6` addressable RGB LEDs (leads bent under the body, LCSC C52941386) (`D1 -> D2 -> D3`) sit on the UI board,
buffered to 5 V by `U1` (`SN74AHCT1G125`) through a `330R` series resistor
(`gateway/src/device/StatusLeds.hpp`):

| Chain Index | Ref on UI PCB | Front Label | Meaning (`StatusLeds.cpp`) |
|---|---|---|---|
| **`0`** (`device::status_led`) | **`D1`** (left) | `STATUS` | Device & WiFi status: green = normal (with brief cyan beacon every 5 s when WiFi is connected, or slow blue blink in WiFi setup); fast white blink = ETS/dashboard identify; fast red blink = both buttons held (factory-reset arming); solid red = internal/config fault |
| **`1`** (`device::knx_led`) | **`D2`** (middle) | `KNX` | KNX bus & programming mode: **solid red = KNX programming mode active**; green (flickering dim-green on telegram activity) = KNX bus OK; slow red blink = KNX bus missing (`NCN_SAVEB` low, or no answer from the `NCN5130`) |
| **`2`** (`device::dali_led`) | **`D3`** (right) | `DALI` | DALI line state: green (flickering dim-green on frame activity, brief cyan on multi-master frame) = DALI OK; slow amber blink = commissioning in progress; slow red blink = lamp/gear fault; fast red blink = DALI bus short / no power |

## Button Ladder (`D2 / GPIO2 = BTN_LADDER`) & Reset / Programming Behaviour

On the UI board, `BTN_LADDER` has a `10k` pull-up (`R1`) to `+3V3` and a `100nF`
filter capacitor (`C1`) to `GND`:
- **`SW1` (`SCROLL`, left button, plain bump):** switches `10k` to `GND`.
- **`SW2` (`RESET`, right button, X bump):** switches `20k` to `GND`.

| Buttons Pressed | Equivalent Pull-Down | Nominal Voltage (`BTN_LADDER`) | ADC Threshold Window (`ButtonLadder.hpp`) | Gestures (`FrontPanel.hpp` / `KnxDevice.cpp`) |
|---|---|---|---|---|
| **None (idle)** | `open` | **`3300 mV`** | `>= 2750 mV` | Idle |
| **`SW2` (`RESET`) only** | `20.0 kΩ` | **`2200 mV`** | `1925 .. 2749 mV` | **Tap (`< 5 s`):** `Gesture::Reboot` — calls `esp_restart()`, which reboots the ESP32-C6 and, on startup (`app_.start()`), sends the TP-UART `U_Reset.req` (`0x01`) command over `KNX_RXD` (`D6/GPIO16`) to reset the `NCN5130` transceiver state machine while preserving all NVS configuration.<br>**Hold `5 s`:** `Gesture::ToggleProgMode` — calls `knx_.toggleProgMode()`, putting the `thelsing/knx` stack into ETS programming mode (reported on the KNX bus via TP-UART and indicated by `D2 KNX` turning solid red). |
| **`SW1` (`SCROLL`) only** | `10.0 kΩ` | **`1650 mV`** | `1485 .. 1924 mV` | **Tap (`< 5 s`):** `Gesture::NextPage` — wakes the OLED and advances the status page.<br>**Hold `5 s`:** `Gesture::WifiSetup` — enters WiFi provisioning mode. |
| **Both `SW1 + SW2`** | `6.67 kΩ` (`20k ∥ 10k`) | **`1320 mV`** | `< 1485 mV` | **Hold `10 s`:** `Gesture::FactoryReset` (`PanelHint::FactoryResetArming` blinks `D1 STATUS` fast red while held) — erases KNX (`eeprom`) and DALI (`targets_v1`) NVS namespaces and calls `esp_restart()`. |

## Cover

`enclosure/cover.stl` / `cover.step` is one plain cover without front text; its button bumps are plain (SCROLL) and
X-grooved (RESET).

## PCB & 3D-Printing Finishing Specs

- **PCB surface finish & stackup (`v3`):** **4-layer `1.2 mm` FR-4**, **Lead-Free HASL (`HASL-LF`)** (`ENIG` optional; `1.2 mm` thickness is mandatory for the 1-DIN enclosure card guides).
- **Conformal coating:** None required (dry indoor electrical distribution cabinet).
- **3D-printed enclosure (`enclosure/`):** **Indoor `PETG`** (own FDM or Craftcloud EU) or **MJF/SLS `PA12`** (`JLC3DP` / Craftcloud EU; `0.15 mm` precision suits the `v3` hooks and button levers). For commercial CE/LVD volume in distribution cabinets, use **UL94 V-0 `PC-FR` or `PA12-FR`**.
