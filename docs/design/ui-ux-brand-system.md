# UI/UX, Brand & Design System SSOT - DIN Lighting Gateway (`Schaltplan Ledger`)

- **Product:** DIN Lighting Gateway (KNX TP · IEC 62386, `v2` 2-DIN & `v3` 1-DIN)
- **Direction:** **Schaltplan Ledger** - ISA-101 Swiss Technical Instrument
- **Theme Pair:** **Dark · Slate** (default) + **Light · Paper** (daylight electrical-cabinet mode)
- **Last Updated:** 2026-12-09
- **Compliance & Trademark Rule:** Never display KNX or DALI-2 certification logos or claim "KNX Certified" / "DALI-2 Certified" (`product/compliance/dossier-2026-12-03.md`). Use clean functional naming: **`DIN Lighting Gateway`** and **`KNX TP · IEC 62386`**.

---

## 1. Visual Identity & Architectural Philosophy

**Schaltplan Ledger** treats the embedded gateway console as a precision electrical-cabinet instrument (Braun / Dieter Rams / Siemens iX / ANSI/ISA-101.01 lineage) rather than a consumer smart-home card grid:

1. **ISA-101 4-Level Display Hierarchy:**
   - **Level 1 (Passive Header Telemetry):** Read-only `KNX IA -> DALI PSU -> Load W` status strip. Never add fake pointer cursors or mystery-meat navigation to passive telemetry. Explicit actions appear only when actionable (`<N> faults ->` in the header, or the full-width crimson `Re-arm DALI PSU` banner on latched short-circuit).
   - **Level 2 (Primary Control Overview):** Calm 4-column hairline ledger (`Luminaire`, `Output level`, `Telemetry`, `Power` + rotating `16x16` SVG chevron). Installed fixtures are shown by default; empty addresses collapse into a quiet footer bar (`Show all 64`). Switch-only (`DT7`) fixtures render a non-draggable discrete relay state (`Relay closed` / `Relay open · Non-dimmable`) instead of a dimming slider. Live D4i wattage (IEC 62386-252) renders in `--ok` green on the row to distinguish measured load from estimated wattage.
   - **Level 3 (Inline Accordion Drawer):** Clicking any luminaire, sensor, or group expands its control/parameter drawer directly beneath the row (zero eye ping-pong across wide screens; scroll position preserved synchronously). Luminaire drawers show compact capability badges (`D4i · X.X W`, `DT8 · CCT / RGBW`, `DT7 Switch`) beside the mode switcher.
   - **Level 4 (Provenance Footer):** Quiet bottom bar (`FW`, `Slot`, `Chip ID`, `Uptime`, `Free RAM`, `ETS is the primary provisioning source · Offline local console`).
2. **Quiet Neutral Chrome:** Reserve strong color strictly for **(a) real light output** on photometric bars, **(b) abnormal fault states**, **(c) live D4i telemetry (`--ok`)**, and **(d) the single active primary action / focus border (`--signal`)**.
3. **Recognition Over Recall & Grouped Compact Parameters:**
   - Plain-language fault labels (`Lamp failed`, `Gear fault`, `Limit error`, `No reply`) on rows, with raw `E10x` codes and `QUERY_STATUS` hex in detail views.
   - Explicit label + live value + unit directly above every slider (`Brightness level`, `Color temperature (Kelvin)`, `Dedicated White LED channel (W)`).
   - **Ballast Settings** are organized into three compact hairline groups (**Identity**, **Dimming & Fade**, **Power Metering**) with content-sized numeric fields (`112 px`-`132 px`) covering IEC 62386-102 Ed. 2 (`min/max/power-on/bus-fail`, `fade time/rate`, `extended fade time 0x30`, `light source 0x9F`, NVM commit `0x22`) and DT6 (`dimming curve 0xE3`, `fast fade time 0xE4`).
   - **Sensors (`02 · Sensors`)** expose real 24-bit IEC 62386-103 / 301-304 controls per channel (instance enable, event filter, priority `2..5`, occupancy hold/report/deadtime timers, light sensor hysteresis/min/report/deadtime, and 24-bit `Identify` LED) while enforcing read-only KNX exposure for Occupancy (`DPT 1.001`) and Illuminance (`DPT 9.004`).
   - **Errors & Trace (`04 · Errors & Trace`)** locks the right-hand Frame/Error detail pane sticky while the left table scrolls independently, displaying full 16/24-bit wire hex bytes, wire binary, `send-twice` flag, and 8-bit backward reply.
   - Clean `Blink` and `Pulse` finder labels (hover tooltips document `600 ms` hard On/Off vs `2 s` breathing wave; `Pulse` hidden on DT7 switch loads). No em dashes (`—`) anywhere in UI copy.
4. **Spatial Stability & Direct Manipulation:**
   - Dragging output bars or sliders patches live DOM nodes **in place** (60 fps, zero `innerHTML` rebuild mid-drag) and never toggles row expansion.
   - Live 1 s WebSocket ticks never clobber focused inputs, active sliders, or scroll position.
   - Groups & Scenes open **collapsed by default**, with `+ Add group (N free)` allocating the next available IEC 62386 slot (`G00-G15`).
   - No simulated Front OLED preview widget in Settings.

---

## 2. Semantic Color Token Table (`gateway/data/app.css`)

| Token | Role | Dark · Slate (`data-theme="dark"`) | Light · Paper (`data-theme="light"`) |
| --- | --- | --- | --- |
| `--bg` | Canvas / drawer ground | `#1c2026` | `#eae6de` |
| `--paper` | Primary ledger surface & bars | `#232830` | `#f7f5f0` |
| `--paper2` | Hover / expanded row / elevated surface | `#2b313b` | `#eeeadf` |
| `--well` | Recessed tracks, telemetry boxes, dropzones, wide-screen outer surround | `#16191f` | `#e3dfd5` |
| `--ink` | Primary text & active solid toggle | `#f1f3f6` | `#17191c` |
| `--ink2` | Secondary labels & telemetry units | `#a8b1bd` | `#545961` |
| `--ink3` | Muted metadata, captions & provenance | `#7d8794` | `#7f858e` |
| `--rule` | Structural `1 px` hairline dividers | `#353d49` | `#cdc7ba` |
| `--rule-hi` | Interactive control borders | `#4c5666` | `#9e988c` |
| `--signal` | Brand / active tab / expanded focus / primary CTA | `#eb6a24` *(Signal Orange)* | `#c94806` |
| `--signal-fg` | Ink on `--signal` | `#ffffff` | `#ffffff` |
| `--ok` | Healthy bus / connected / live D4i power / sensor event / closed relay | `#46b873` | `#1f7a44` |
| `--warn` | Programming mode / warning / lamp finder / `send-twice` | `#e0aa32` | `#946400` |
| `--bad` | Lamp failure / gear fault / PSU short interlock | `#ea5b50` | `#bf2c21` |
| `--bad-bg` | Subtle fault row & callout wash | `rgba(234, 91, 80, 0.14)` | `rgba(191, 44, 33, 0.09)` |
| `--link` | High-contrast anchor links (`a:not(.sch-btn)`) | `#7cb3f5` | `#1c5fae` |

- `color-scheme: dark` / `color-scheme: light` and thin theme-matched scrollbars (`scrollbar-width: thin` + `::-webkit-scrollbar-*`) are enforced globally.
- Viewport framing: `.sch-app` is centered at `max-width: 1280px` with `1 px` vertical hairlines over `--well` on wide monitors, collapsing full-bleed on `<= 1280px`.
- All corners are crisp `0 px` architectural geometry with `1 px` rules; zero decorative drop-shadows on cards.
- Photometric output readouts on bars (`.sch-bar-txt`) sit inside a translucent contrast backing (`rgba(22,25,31,0.78)` dark / `rgba(247,245,240,0.86)` light) guaranteeing readability across `0-100%` on any Kelvin or RGB fill.

---

## 3. Typography, Iconography & Offline Flash Discipline

- **100% Offline (Zero External CDNs):**
  - UI Sans: `-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", sans-serif` (`13 px` base, `font-variant-numeric: tabular-nums`).
  - Technical Mono: `ui-monospace, SFMono-Regular, "Cascadia Mono", Menlo, Consolas, monospace` (addresses `A00`, `D00`, `G00`, Kelvin, wattage, hex/binary frames, timestamps).
  - Sentence case across tabs, buttons, and form labels (no wall-to-wall `ALL CAPS`; uppercase reserved only for quiet `11 px` parameter group headings).
- **Inline SVG Icons:** `15-16 px`, `1.8-2 px` stroke (`CHEV_SVG`, `SUN_SVG`, `MOON_SVG`, inline SVG favicon). Zero raw Unicode control symbols (`⏻`, `⇄`, `◎`, `✓`, `●`).
- **Height Alignment:** Inline form controls (`select`, `input`, `.num-unit`, `.sch-btn.h32`) share a deterministic `32 px` height (`30 px` in toolbars).
- **Embedded Flash Budget (`gateway/scripts/pack_webui.py` + `gateway/src/firmware/NetworkServices.cpp`):**
  - Assets are pre-compressed deterministically at build time with `gzip.compress(..., compresslevel=9, mtime=0)` into `gateway/src/firmware/WebAssets.hpp` and served with `Content-Encoding: gzip` + `Cache-Control: no-cache`.
  - Footprint reduced from `123 KB` uncompressed to **`~34.5 KB` gzipped** (inside ESP32-C6 `1.94 MB` `ota_0`/`ota_1` partitions).
  - Never hand-edit `gateway/src/firmware/WebAssets.hpp`; always edit `gateway/data/{index.html,app.css,app.js}` and run `python3 gateway/scripts/pack_webui.py`.

---

## 4. Physical Enclosure CMF Alignment (`v3` 1-DIN / `v2` 2-DIN)

| Physical Element | Schaltplan Ledger Alignment |
| --- | --- |
| **DIN Enclosure Shell** | **RAL 7035 Light Grey** (matches Light · Paper & standard EU DIN panels) or **RAL 7016 Anthracite** (matches Dark · Slate). |
| **Accent Mark** | **Signal Orange (RAL 2003 / `#eb6a24`)** reserved strictly for the recessed `RESET` actuator pip or single tactile hairline. |
| **Front Legend & Marking** | Crisp black-on-grey (RAL 7035) or white-on-anthracite (RAL 7016) technical marking: *"DIN Lighting Gateway · KNX TP · IEC 62386"* (zero KNX/DALI-2 certification logos). |
| **OLED Display** | Monochrome 64x128 portrait (`v3`) or 128x64 landscape (`v2`), hardware-driven without duplicating a live OLED emulator inside the Web UI. |
