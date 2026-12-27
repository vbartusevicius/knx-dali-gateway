<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme-banner-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/readme-banner-light.svg">
    <img alt="KNX-DALI Gateway — 1-DIN / 2-DIN open-source KNX TP to DALI-2 lighting gateway" src="docs/assets/readme-banner-light.svg" width="840">
  </picture>
</p>

<p align="center">
  <strong>One DIN-rail box bridging a wired KNX TP line to 64 DALI/DALI-2 lights + 8 input devices — commissioned entirely in ETS.</strong>
</p>

<p align="center">
  <a href="https://github.com/vbartusevicius/knx-dali-gateway/actions"><img src="https://img.shields.io/github/actions/workflow/status/vbartusevicius/knx-dali-gateway/hardware.yml?label=Hardware%20CI" alt="Hardware CI status"></a>
  <img src="https://img.shields.io/badge/Stage-P2%20EVT%20Pre--Bench-d97706" alt="Stage: P2 EVT Pre-Bench">
  <img src="https://img.shields.io/badge/Variants-1--DIN%20V3%20%7C%202--DIN%20V2-0284c7" alt="1-DIN V3 and 2-DIN V2 variants">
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
  <img src="docs/readme/hero.png" alt="V3 (1-DIN) and V2 (2-DIN) KNX-DALI Gateway enclosures" width="640">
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
- **Integrated isolated DALI supply:** On v3 the mandatory `24 V` input powers the ESP32 and the DALI rail (`GPIO1/D1 = DALI_PSU_EN`, active-high); KNX powers only the `NCN5130` behind isolation, so the bus can vanish while the gateway keeps running. The [`DaliSupplyController`](docs/dali-supply-controller.md) detects an external DALI PSU through the RX optocoupler (no jumpers) and never drives the internal supply into a live bus.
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
<summary><strong>Front-panel OLED pages</strong>: V3 portrait 64×128 &amp; V2 landscape 128×64</summary>

<br>

![V3 portrait OLED pages](gateway/docs/oled-v3-portrait.svg)

![V2 landscape OLED pages](gateway/docs/oled-v2-landscape.svg)

Left button (`SCROLL`, plain bump) steps pages; hold 5 s for Wi-Fi setup portal. Right button (`RESET`, X bump) reboots on tap and toggles KNX programming mode on 5 s hold; both held 10 s triggers factory reset.

</details>

---

## How It Works

```mermaid
flowchart LR
  ETS["ETS 5.7 / 6<br/>.knxprod (1,321 GOs)"] --> KNX["KNX TP Bus"]
  KNX --> NCN["NCN5130<br/>KNX Transceiver"]
  NCN --> MCU["XIAO ESP32-C6<br/>OLED · Buttons · LEDs"]
  MCU -- "TLP383 Optos" --> BAR[["5.5 mm Reinforced<br/>Milled Barrier"]]
  BAR --> DALI["DALI / DALI-2 Bus<br/>64 Gear + 8 Input Devices"]
  MCU -. "Optional Wi-Fi / MQTT" .-> HA["Offline Web UI &amp;<br/>Home Assistant"]
```

<details>
<summary><strong>Circuit &amp; isolation architecture details</strong></summary>

<br>

- **KNX side:** An onsemi `NCN5130` transceiver (TP1, 9-bit UART) charges a `470 µF` store; an `SCT2400` buck produces `5 V` with UVLO above the NCN5130 reset level.
- **Core supply (v2):** AUX feeds an isolated TRACO converter (`SELV-AUX` -> `SELV-KNX`). A priority switch (`TLV803` + `2N7002` + `AO3401A`) prefers AUX and falls back cleanly through a `B5819W` Schottky to the KNX buck; a TI `LM66100` blocks USB backfeed. **(v3):** the mandatory `24 V` input (`J3` pin 5, via PTC + reverse-blocking diode + `SMAJ33A` TVS) feeds an `SCT2601` buck to `5 V`; there is no AUX input or `JP1` jumper.
- **DALI supply:** v3: 24 V input feeds an LM5180 PSR flyback (Coilcraft TA7788-ALD, reinforced 8 mm) giving an isolated ~17 V rail with a `~166 mA` hardware limiter + hiccup — rated **max 160 mA for gear and input devices** (the 64-gear line is 128 mA). v2: AUX (PTC, TVS, reverse diode) feeds `REM3-2415S/A/CTRL`/`REC3-2415SRW/H2/A/CTRL` + `MJD45H11` linear limiter. Both firmware-switchable via `DALI_PSU_EN` (active-high on v3, legacy active-low `CTRL` opto on v2). The [`DaliSupplyController`](docs/dali-supply-controller.md) auto-detects the board variant and external supplies, trips shorts with back-off, and never enables the internal supply into a live bus.
- **DALI transceiver:** MOSFET TX sink with bootstrap gate drive and `275–350 mA` fault clamp + zener/constant-current RX detector crossing a `5.5 mm` reinforced (IEC 60664-1 230 V OVC III) milled barrier through `TLP383` optocouplers.

</details>

---

## Hardware

Two enclosure variants share the same circuit blocks (`hardware/circuits/blocks/`), XIAO ESP32-C6 pinout, and firmware:

| Feature | **V3 (`v3`) — Compact 1-DIN** | **V2 (`v2`) — Classic 2-DIN** |
| :--- | :--- | :--- |
| Width | `1 DIN` (`18 mm`) | `2 DIN` (`36 mm`) |
| Boards | `2`: two-sided vertical `main`, front `ui` | `3`: `main`, `interface`, `ui` |
| AUX core converter | none — mandatory `24 V` input (`SCT2601` buck) | TRACO `TRN 3-2411` (`3 W`) on back of `main` |
| Field / KNX terminals | `Kefa KF127S-5.08-5P` 5-pole screw terminal (`DA2` / `DA1` / `NC` / `0V` / `+24V` (pins 1-5)) · Phoenix `PST 1,0` KNX | `MX126` screw DALI/AUX · Phoenix `PST 1,0` KNX |
| Display &amp; link | `0.96"` `64×128` portrait `SSD1312` · 8-pin `0.5 mm` FFC | `0.96"` `128×64` `SSD1306` · 10-pin JST-SH |
| Case | Side-opening snap-fit clamshell | `2×` `2.5×10` screws + snap UI |
| Release package | [`hardware/releases/v3/`](hardware/releases/v3/README.md) | [`hardware/releases/v2/`](hardware/releases/v2/README.md) |

<details>
<summary><strong>V3 renders</strong>: assembly, boards, artwork &amp; fit drawings</summary>

<br>

![V3 exploded, inside and side section](docs/readme/v3-assembly.png)

![V3 boards, front and back](docs/readme/v3-boards.png)

PCB artwork: [`main` top](hardware/releases/v3/main/renders/top.svg) · [bottom](hardware/releases/v3/main/renders/bottom.svg) · [`ui` top](hardware/releases/v3/ui/renders/top.svg) · [bottom](hardware/releases/v3/ui/renders/bottom.svg) · Fit: [front](hardware/releases/v3/enclosure/fit_front.svg) · [side](hardware/releases/v3/enclosure/fit_side.svg).

</details>

<details>
<summary><strong>V2 renders</strong>: assembly, boards, artwork &amp; fit drawings</summary>

<br>

![V2 exploded, inside and side section](docs/readme/v2-assembly.png)

![V2 boards, front and back](docs/readme/v2-boards.png)

PCB artwork: [`main` top](hardware/releases/v2/main/renders/top.svg) · [bottom](hardware/releases/v2/main/renders/bottom.svg) · [`interface` top](hardware/releases/v2/interface/renders/top.svg) · [bottom](hardware/releases/v2/interface/renders/bottom.svg) · [`ui` top](hardware/releases/v2/ui/renders/top.svg) · [bottom](hardware/releases/v2/ui/renders/bottom.svg) · Fit: [front](hardware/releases/v2/enclosure/fit_front.svg) · [side](hardware/releases/v2/enclosure/fit_side.svg).

</details>

Reference docs: [Variants &amp; pin table](hardware/docs/variants.md) · [Review 2026-10-23](hardware/docs/review-2026-10-23.md) · [Rev-C rework](hardware/docs/rework-rev-c.md)

---

## Building One

1. **Order PCBs + SMT (JLCPCB or any fab):** Upload `panel/panel_gerbers.zip`, `panel/panel_bom_jlc.csv`, and `panel/panel_cpl_jlc.csv` from `hardware/releases/<v3|v2>/` (**both sides**, 4 layers; `V3`: `79.9 × 85.0 mm`, `1.2 mm`; `V2`: `98.5 × 76.6 mm`, `1.6 mm`). ODB++, generic BOM/CPL, and per-board folders are also included.
2. **Order hand-fitted electronics:** `order_elsewhere.csv` and `assembly_parts.csv` list Mouser/Digi-Key/TME SKUs for the XIAO ESP32-C6 + sockets, Coilcraft `TA7788-ALD` flyback transformer + `LM5180`, the `KF127S-5.08-5P` field terminal, Phoenix `PST` headers/plugs, OLED, and FFC cable (v2 additionally: isolated DALI &amp; AUX DC-DC converters and `JP1` jumpers).
3. **3D-print the DIN case:** Print `enclosure/base.stl` and `cover.stl` (`cover_embossed.stl` on V2) in PETG or ASA at `0.2 mm` layers.

<details>
<summary><strong>V3 assembly sequence</strong></summary>

<br>

1. Lay the OLED face down in the cover recess, fold its flex tail through the UI board's top notch and solder to `J2`, place the `4 mm` foam pad on `ui`, and snap `ui` in.
2. Slide `main` into `base` from the open left side so the KNX pins enter the right-side pocket and `J3` seats in the top opening.
3. Connect the 8-pin FFC between `main J4` and `ui J1`, then close the cover until all four side snaps lock.

</details>

---

## Downloads

| Asset | Source | Use |
| :--- | :--- | :--- |
| **First install (USB)** | [`firmware-full-usb.bin`](https://github.com/vbartusevicius/knx-dali-gateway/releases/latest) | Full ESP32-C6 flash image at `0x0` (erases settings) |
| **OTA Update** | [`firmware.bin`](https://github.com/vbartusevicius/knx-dali-gateway/releases/latest) | Drop onto **Settings &amp; OTA** in the Web UI (keeps settings) |
| **ETS database** | [`KnxDaliGateway.knxprod`](https://github.com/vbartusevicius/knx-dali-gateway/releases/latest) | Import into ETS 5.7 / 6 (`64` lamps, `16` groups, `8` input devices) |
| **Hardware zips** | [`v3-hardware.zip` / `v2-hardware.zip`](https://github.com/vbartusevicius/knx-dali-gateway/releases/latest) | Gerbers, ODB++, BOM/CPL, STEP, STLs, fit drawings, order CSVs |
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
| Build, route, render, release &amp; test both variants | `python3 hardware/scripts/build.py` |
| Single variant or step | `python3 hardware/scripts/build.py v3 --eda` (`--cad`, `--release`, `--test`) |
| Refresh README renders | `docker compose --profile hardware run --rm -T cad "python3 mechanical/scripts/readme_images.py"` |
| Firmware tests &amp; ESP32-C6 build | `pio test -d gateway -e native && pio run -d gateway -e dev_c6 -e release_c6` |
| Integration lab | `simulation/run-tests.sh` |
| ETS `.knxprod` package | `ETS_CV_DIR=knxprod/ETS knxprod/scripts/package.sh` |
| Stage GitHub Release assets | `python3 scripts/package_release.py --clean` |
| Lint Python / C++ | `docker compose --profile lint run --rm lint check .` · `docker compose --profile lint run --rm cpp-lint gateway/scripts/check_cpp.sh` |

</details>

---

Licenses per folder: [LICENSE.md](LICENSE.md) · Contributor &amp; agent rules: [AGENTS.md](AGENTS.md) · Research history: [docs/research-notes.md](docs/research-notes.md).
