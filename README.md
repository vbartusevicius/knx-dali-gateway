<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme-banner-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/readme-banner-light.svg">
    <img alt="KNX-DALI Gateway — 1-DIN open-source KNX TP to DALI-2 lighting gateway" src="docs/assets/readme-banner-light.svg" width="840">
  </picture>
</p>

<p align="center">
  <strong>One DIN-rail box bridging a wired KNX TP line to 64 DALI/DALI-2 lights + 8 input devices — commissioned entirely in ETS.</strong>
</p>

<p align="center">
  <a href="https://github.com/vbartusevicius/knx-dali-gateway/actions"><img src="https://img.shields.io/github/actions/workflow/status/vbartusevicius/knx-dali-gateway/hardware.yml?label=Hardware%20CI" alt="Hardware CI status"></a>
  <img src="https://img.shields.io/badge/Stage-P2%20EVT%20Pre--Bench-d97706" alt="Stage: P2 EVT Pre-Bench">
  <img src="https://img.shields.io/badge/Width-1--DIN%20(18%20mm)-0284c7" alt="Width: 1 DIN module, 18 mm">
  <a href="LICENSE.md"><img src="https://img.shields.io/badge/License-Mixed%20(see%20LICENSE.md)-64748b" alt="License"></a>
</p>

<p align="center">
  <a href="#try-it-in-60-seconds">Try It</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#how-it-works">How It Works</a> ·
  <a href="#hardware">Hardware</a> ·
  <a href="#building-one">Building One</a> ·
  <a href="#downloads">Downloads</a> ·
  <a href="#development">Development</a>
</p>

<p align="center">
  <img src="docs/readme/hero.png" alt="KNX-DALI Gateway in its 1-DIN case" width="640">
</p>

---

## Try It in 60 Seconds

- **Run the Docker KNX/DALI integration lab** (full simulated bus + gateway firmware, no hardware needed):
  ```bash
  simulation/run-tests.sh
  ```
- **Flash an ESP32-C6 over USB-C** (download `firmware-full-usb.bin` from [Releases](https://github.com/vbartusevicius/knx-dali-gateway/releases/latest)):
  ```bash
  esptool.py --chip esp32c6 write_flash 0x0 firmware-full-usb.bin
  ```
- **Commission in ETS 5.7 / 6:** Import [`KnxDaliGateway.knxprod`](https://github.com/vbartusevicius/knx-dali-gateway/releases/latest) for 64 lamp channels (DT6/DT7/DT8), 16 groups, broadcast, and 8 DALI-2 input devices (`1,321` group objects).

---

## Key Capabilities

- **ETS-native lighting control:** Wired KNX TP (`NCN5130`) to DALI / DALI-2 (`64` control gear + `8` multi-master input devices); lighting and ETS provisioning never depend on Wi-Fi or MQTT.
- **Integrated isolated DALI supply:** The mandatory `24 V` input powers the ESP32 and the DALI rail (`GPIO1/D1 = DALI_PSU_EN`, active-high); KNX powers only the `NCN5130` behind isolation, so the bus can vanish while the gateway keeps running. The [`DaliSupplyController`](docs/dali-supply-controller.md) detects an external DALI PSU through the RX optocoupler (no jumpers) and never drives the internal supply into a live bus.
- **Offline Schaltplan Ledger Web UI:** `~34 KB` gzipped directly into ESP32-C6 flash (Dark Slate / Light Paper themes, live WebSocket updates, direct drag dimming, DT7/DT8 color, live D4i wattage, 10k-row DALI bus monitor, OTA).
- **Optional Home Assistant MQTT:** Auto-discovers the gateway (total power/energy) plus every populated lamp (on/off, dimming, color, power, and fault entities).

---

## Screenshots

![Web UI overview: Schaltplan Ledger DALI bus view with inline luminaire drawer](gateway/docs/screenshots/webui-overview.png)

<details>
<summary><strong>More of the Web UI</strong>: ballast settings, groups &amp; scenes, error log, bus monitor, settings &amp; OTA</summary>

<br>

| Ballast settings | Groups &amp; scenes |
| :---: | :---: |
| <img src="gateway/docs/screenshots/webui-lamp-settings.png" alt="Ballast settings" width="100%"> | <img src="gateway/docs/screenshots/webui-groups.png" alt="Groups and scenes" width="100%"> |
| Identity, dimming limits, DALI-2 extended &amp; DT6 fast fade, D4i or calculated power, NVM commit | 16 scenes, 16 groups (`G00–G15`) with `+ Add group`, group colour, membership written to ballasts |
| **Error log** | **Live DALI bus monitor** |
| <img src="gateway/docs/screenshots/webui-logs.png" alt="Error log" width="100%"> | <img src="gateway/docs/screenshots/webui-bus-monitor.png" alt="Bus monitor" width="100%"> |
| Persistent NVS history with remedies and direct device links | 8/16/24-bit wire bytes, binary &amp; replies: 1,024 rows on the device, 10,000 in the browser |
| **Settings &amp; OTA** | |
| <img src="gateway/docs/screenshots/webui-settings.png" alt="Settings and OTA" width="100%"> | |
| Wi-Fi, MQTT with Home Assistant auto-discovery, DALI supply defaults, OTA upload | |

</details>

<details>
<summary><strong>Front-panel OLED pages</strong>: portrait 64×128</summary>

<br>

![OLED pages](gateway/docs/oled-v3-portrait.svg)

Left button (`SCROLL`, plain bump) steps pages; hold 5 s for Wi-Fi setup portal. Right button (`RESET`, X bump) reboots on tap and toggles KNX programming mode on 5 s hold; both held 10 s triggers factory reset.

</details>

---

## How It Works

```mermaid
flowchart LR
  ETS["ETS 5.7 / 6<br/>.knxprod (1,321 GOs)"] --> KNX["KNX TP Bus"]
  KNX --> NCN["NCN5130<br/>KNX Transceiver"]
  NCN --> MCU["XIAO ESP32-C6<br/>OLED · Buttons · LEDs"]
  MCU -- "TLP383 Optos" --> BAR[["5.5 mm Reinforced<br/>Isolation Barrier"]]
  BAR --> DALI["DALI / DALI-2 Bus<br/>64 Gear + 8 Input Devices"]
  MCU -. "Optional Wi-Fi / MQTT" .-> HA["Offline Web UI &amp;<br/>Home Assistant"]
```

<details>
<summary><strong>Circuit &amp; isolation architecture details</strong></summary>

<br>

- **KNX side:** An onsemi `NCN5130` transceiver (TP1, 9-bit UART) charges a `470 µF` store and is the only part the bus powers; an `ISO7721` isolator carries its UART to the ESP32.
- **Core supply:** the mandatory `24 V` input (`J2`, via PTC + reverse-blocking diode + `SMAJ33A` TVS) feeds an `SCT2601` buck to `5 V`; a TI `LM66100` blocks USB backfeed.
- **DALI supply:** the 24 V input feeds an LM5180 PSR flyback (Coilcraft TA7788-ALD, reinforced 8 mm) giving an isolated ~17 V rail with a `~166 mA` hardware limiter + hiccup — rated **max 160 mA for gear and input devices** (the 64-gear line is 128 mA). The firmware switches it via `DALI_PSU_EN` (active-high): the [`DaliSupplyController`](docs/dali-supply-controller.md) detects external supplies, trips shorts with back-off, and never enables the internal supply into a live bus.
- **DALI transceiver:** MOSFET TX sink with bootstrap gate drive and `275–350 mA` fault clamp + zener/constant-current RX detector crossing a `5.5 mm` reinforced (IEC 60664-1 230 V OVC III) isolation barrier through `TLP383` optocouplers.

</details>

---

## Hardware

| Feature | |
| :--- | :--- |
| Width | `1 DIN` (`18 mm`) |
| Boards | `2`: two-sided vertical `main`, front `ui` |
| Power | mandatory `24 V` input (`SCT2601` buck); the KNX bus powers only its transceiver |
| Field / KNX terminals | two `Degson DG127-5.08-02P` screw terminals: `J2` = `+24V` `0V`, `J3` = `DA` `DA` · Phoenix `PST 1,0` KNX |
| Display &amp; link | `0.96"` `64×128` portrait `SSD1312` · 8-pin `0.5 mm` FFC |
| Case | Side-opening clamshell, three hooks and two `M2 × 6` screws |
| Release package | [`hardware/releases/v3/`](hardware/releases/v3/README.md) |

<details>
<summary><strong>Renders</strong>: assembly, boards, artwork &amp; fit drawings</summary>

<br>

![Exploded, inside and side section](docs/readme/v3-assembly.png)

![Boards, front and back](docs/readme/v3-boards.png)

PCB artwork: [`main` top](hardware/releases/v3/main/renders/top.svg) · [bottom](hardware/releases/v3/main/renders/bottom.svg) · [`ui` top](hardware/releases/v3/ui/renders/top.svg) · [bottom](hardware/releases/v3/ui/renders/bottom.svg) · Fit: [front](hardware/releases/v3/enclosure/fit_front.svg) · [side](hardware/releases/v3/enclosure/fit_side.svg).

</details>

Reference docs: [Design facts &amp; pin table](hardware/docs/variants.md) · [Review 2026-10-23](hardware/docs/review-2026-10-23.md) · [Rev-C rework](hardware/docs/rework-rev-c.md)

---

## Building One

1. **Order PCBs + SMT (JLCPCB or any fab):** Upload `panel/panel_gerbers.zip`, `panel/panel_bom_jlc.csv`, and `panel/panel_cpl_jlc.csv` from `hardware/releases/v3/` (**both sides**, 4 layers, `71.7 × 92.1 mm`, `1.2 mm`). ODB++, generic BOM/CPL, and per-board folders are also included.
2. **Order hand-fitted electronics:** `order_elsewhere.csv` and `assembly_parts.csv` list Mouser/Digi-Key/TME SKUs for the XIAO ESP32-C6 + sockets, Coilcraft `TA7788-ALD` flyback transformer + `LM5180`, the two `DG127-5.08-02P` field terminals, Phoenix `PST` headers/plugs, OLED, and FFC cable. The two `M2 × 6` screws and the display foam are only in `assembly_parts.csv`.
3. **3D-print the DIN case:** Print `enclosure/base.stl` and `cover.stl` in PETG or ASA at `0.2 mm` layers.

<details>
<summary><strong>Assembly sequence</strong></summary>

<br>

1. Break the panel apart, file the tabs flush and solder the hand-fitted parts in the order given in the [release guide](hardware/releases/v3/README.md#hand-fitted-parts). Make steps 1 and 2 of the [first power-up](hardware/releases/v3/README.md#first-power-up-sequence-bench) now.
2. Push the FFC from the back through the slot in `ui` and lock it in `ui J1`: the display covers that connector afterwards.
3. Make the [display's diode test](hardware/releases/v3/README.md#before-soldering-the-display), fold its flex tail through the top notch of `ui` and solder it to `J2`. Place the foam pad (`2.0–2.5 mm`) between display and `ui`, and snap `ui` into the cover.
4. Lock the other end of the FFC in `main J4`, without a twist, and [check it with a meter](hardware/releases/v3/README.md#checking-the-flat-cable). `J4` cannot be reached once `main` is in the base, so finish the power-up test before the next step.
5. Disconnect everything. Hold the cover beside the left edge of `main`, at most 15° open and about 1 mm higher than its closed position, so that the FFC is not pulled and the tabs clear the base's floor, and slide `main` into `base` from the open left side: the KNX pins enter the right-side pocket and `J2` and `J3` seat in the top openings.
6. Hook the cover's three tabs into the slots along the base's open left edge and swing it shut without pinching the FFC.
7. Fit the two `M2 × 6` self-tapping screws from the front, by hand, until their heads are flush.
8. Wire `J2` and `J3` before the next device goes on the rail: wires up to `1.5 mm²`, stripped `5 mm`, enter from the top; the screws (`2.5 mm` flat blade, at most `0.4 N·m`) are behind the round holes in the right side.

</details>

---

## Downloads

| Asset | Source | Use |
| :--- | :--- | :--- |
| **First install (USB)** | [`firmware-full-usb.bin`](https://github.com/vbartusevicius/knx-dali-gateway/releases/latest) | Full ESP32-C6 flash image at `0x0` (erases settings) |
| **OTA Update** | [`firmware.bin`](https://github.com/vbartusevicius/knx-dali-gateway/releases/latest) | Drop onto **Settings &amp; OTA** in the Web UI (keeps settings) |
| **ETS database** | [`KnxDaliGateway.knxprod`](https://github.com/vbartusevicius/knx-dali-gateway/releases/latest) | Import into ETS 5.7 / 6 (`64` lamps, `16` groups, `8` input devices) |
| **Hardware zip** | [`knx-dali-gateway-v3-hardware.zip`](https://github.com/vbartusevicius/knx-dali-gateway/releases/latest) | Gerbers, ODB++, BOM/CPL, STEP, STLs, fit drawings, order CSVs |
| **Checksums** | [`SHA256SUMS.txt`](https://github.com/vbartusevicius/knx-dali-gateway/releases/latest) | SHA-256 verification for every release artifact |

---

## Development

| Folder | Contents |
| :--- | :--- |
| [`gateway/`](gateway/) | ESP32-C6 firmware (C++17, ESP-IDF / PlatformIO), embedded Web UI, native unit tests |
| [`knxprod/`](knxprod/) | ETS product database source and `.knxprod` builder |
| [`simulation/`](simulation/) | DALI bus simulator and Docker KNX/DALI integration lab |
| [`hardware/`](hardware/) | SKiDL circuits, KiCad layouts, FastRoute scripts, SPICE/pinout tests, releases |
| [`mechanical/`](mechanical/) | Parametric CadQuery enclosures, fit drawings, and 3D renders |

<details>
<summary><strong>Build, test, lint &amp; release commands (Docker-first)</strong></summary>

<br>

| Task | Command |
| :--- | :--- |
| Build, route, render, release &amp; test | `python3 hardware/scripts/build.py` |
| Single step | `python3 hardware/scripts/build.py --eda` (`--cad`, `--release`, `--test`) |
| Refresh README renders | `docker compose --profile hardware run --rm -T cad "python3 mechanical/scripts/readme_images.py"` |
| Firmware tests &amp; ESP32-C6 build | `pio test -d gateway -e native && pio run -d gateway -e dev_c6 -e release_c6` |
| Integration lab | `simulation/run-tests.sh` |
| ETS `.knxprod` package | `ETS_CV_DIR=knxprod/ETS knxprod/scripts/package.sh` |
| Stage GitHub Release assets | `python3 scripts/package_release.py --clean` |
| Lint Python / C++ | `docker compose --profile lint run --rm lint check .` · `docker compose --profile lint run --rm cpp-lint gateway/scripts/check_cpp.sh` |

</details>

---

Licenses per folder: [LICENSE.md](LICENSE.md) · Contributor &amp; agent rules: [AGENTS.md](AGENTS.md) · Research history: [docs/research-notes.md](docs/research-notes.md).
