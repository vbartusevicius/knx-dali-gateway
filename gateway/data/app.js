"use strict";

const CHEV_SVG =
  '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>';
const SUN_SVG =
  '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"/></svg>';
const MOON_SVG =
  '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>';

let ws = null;
let activeTab = "overview";
let lampFilter = "present";
let expandedCh = null;
let expandedSensor = null;
let expandedGrp = null;
let selectedScene = 0;
let inspectorTab = "control";
let selectedColorModeByCh = {};
let selectedColorModeByGrp = {};
let manualActiveGroups = new Set();
let logViewMode = "errors";
let busFrameFilter = "all";
let selectedLogIndex = 0;
let latestState = null;
let channelDetailsCache = {};
let lampsLedgerSig = "";
let sensorsLedgerSig = "";
let groupsLedgerSig = "";
let isPointerDragging = false;
let suppressNextRowClick = false;
let lastSeenTxFrames = -1;
let debugFetchTimer = null;
const BROWSER_TRACE_MAX = 10000;
let browserTraceMap = new Map();
window.lastLogData = { entries: [] };
window.lastTraceData = { entries: [] };

const DEVICE_TYPE_NAMES = {
  0: "Fluorescent Lamp (DT0)",
  1: "Emergency Light (DT1)",
  2: "Discharge / Arc Lamp (DT2)",
  3: "Low-Voltage Halogen (DT3)",
  4: "Incandescent Dimmer (DT4)",
  5: "0–10 V Converter (DT5)",
  6: "LED Driver (DT6)",
  7: "Relay Switch On/Off (DT7)",
  8: "Color / Tunable LED (DT8)",
};

const DEVICE_TYPE_SHORT = {
  0: "Fluor",
  1: "Emerg",
  2: "Arc",
  3: "Halogen",
  4: "Incand",
  5: "0-10V",
  6: "LED",
  7: "Switch",
  8: "LED",
};

const FADE_TIME_LABELS = [
  "0 - No fade (<0.7 s)",
  "1 - 0.7 s",
  "2 - 1.0 s",
  "3 - 1.4 s",
  "4 - 2.0 s",
  "5 - 2.8 s",
  "6 - 4.0 s",
  "7 - 5.7 s",
  "8 - 8.0 s",
  "9 - 11.3 s",
  "10 - 16.0 s",
  "11 - 22.6 s",
  "12 - 32.0 s",
  "13 - 45.3 s",
  "14 - 64.0 s",
  "15 - 90.5 s",
];

const FADE_RATE_LABELS = [
  "",
  "1 - 358 steps/s (0.7 s)",
  "2 - 253 steps/s (1.0 s)",
  "3 - 179 steps/s (1.4 s)",
  "4 - 127 steps/s (2.0 s)",
  "5 - 89.4 steps/s (2.8 s)",
  "6 - 63.3 steps/s (4.0 s)",
  "7 - 44.7 steps/s (5.7 s)",
  "8 - 31.6 steps/s (8.0 s)",
  "9 - 22.4 steps/s (11.3 s)",
  "10 - 15.8 steps/s (16.0 s)",
  "11 - 11.2 steps/s (22.6 s)",
  "12 - 7.9 steps/s (32.0 s)",
  "13 - 5.6 steps/s (45.3 s)",
  "14 - 4.0 steps/s (64.0 s)",
  "15 - 2.8 steps/s (90.5 s)",
];

const COLOR_PRESETS = [
  { name: "Warm White", r: 255, g: 190, b: 110, hex: "#ffbe6e" },
  { name: "Daylight", r: 240, g: 248, b: 255, hex: "#f0f8ff" },
  { name: "Amber", r: 255, g: 140, b: 20, hex: "#ff8c14" },
  { name: "Coral Red", r: 244, g: 63, b: 94, hex: "#f43f5e" },
  { name: "Emerald", r: 16, g: 185, b: 129, hex: "#10b981" },
  { name: "Sky Blue", r: 56, g: 189, b: 248, hex: "#38bdf8" },
  { name: "Indigo", r: 99, g: 102, b: 241, hex: "#6366f1" },
  { name: "Violet", r: 168, g: 85, b: 247, hex: "#a855f7" },
];

const MNEMONIC_PLAIN = {
  DAPC: "Set brightness",
  OFF: "Turn off",
  QUERY_STATUS: "Status query",
  QUERY_ACTUAL_LEVEL: "Read brightness",
  PART103_EVENT: "Input sensor event",
  GO_TO_SCENE: "Recall scene",
  STORE_SCENE: "Store scene",
  SET_LEVEL: "Set brightness",
  SWITCH_ON: "Switch on",
  SWITCH_OFF: "Switch off",
  SET_CCT: "Set color temperature",
  SET_RGB: "Set RGB color",
  SET_RGBW: "Set RGBW color",
  SET_XY: "Set CIE xy color",
  FIND_LAMP: "Lamp finder",
  CONFIGURE_GEAR: "Configure ballast",
  SCAN_BUS: "Scan DALI bus",
  SET_EXTENDED_FADE: "Set extended fade time",
  SAVE_PERSISTENT_VARS: "Commit ballast NVM",
  DEV_IDENTIFY_DEVICE: "Identify sensor LED",
  DEV_SET_EVENT_FILTER: "Set sensor event filter",
  DEV_SET_EVENT_PRIORITY: "Set sensor priority",
  DEV_ENABLE_INSTANCE: "Enable sensor channel",
  DEV_DISABLE_INSTANCE: "Disable sensor channel",
  OCC_SET_HOLD_TIMER: "Set occupancy hold timer",
  OCC_SET_REPORT_TIMER: "Set occupancy report timer",
  OCC_SET_DEADTIME_TIMER: "Set occupancy deadtime",
  LIGHT_SET_REPORT_TIMER: "Set lux report timer",
  LIGHT_SET_HYSTERESIS: "Set lux hysteresis",
  LIGHT_SET_DEADTIME_TIMER: "Set lux deadtime",
  LIGHT_SET_HYSTERESIS_MIN: "Set lux min hysteresis",
};

const EXTENDED_FADE_OPTIONS = [
  [0x00, "Disabled (use standard fade)"],
  [0x11, "200 ms (2 × 100 ms)"],
  [0x14, "500 ms (5 × 100 ms)"],
  [0x20, "1 s (1 × 1 s)"],
  [0x21, "2 s (2 × 1 s)"],
  [0x24, "5 s (5 × 1 s)"],
  [0x29, "10 s (10 × 1 s)"],
  [0x32, "30 s (3 × 10 s)"],
  [0x40, "1 min (1 × 1 min)"],
  [0x44, "5 min (5 × 1 min)"],
  [0x4e, "15 min (15 × 1 min)"],
];

const LIGHT_SOURCE_NAMES = {
  0: "Fluorescent",
  2: "HID",
  3: "Low-voltage halogen",
  4: "Incandescent",
  6: "LED",
  7: "OLED",
};

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtAddr(i) {
  return "A" + String(i).padStart(2, "0");
}

function fmtGrp(i) {
  return "G" + String(i).padStart(2, "0");
}

function fmtDev(i) {
  return "D" + String(i).padStart(2, "0");
}

function showToast(msg) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.remove("show"), 2400);
}

function applyTheme(theme) {
  const t = theme === "light" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", t);
  try {
    localStorage.setItem("knx_dali_theme", t);
  } catch (_) {}
  const btn = document.getElementById("btn-theme");
  if (btn) {
    btn.innerHTML = t === "dark" ? SUN_SVG : MOON_SVG;
    btn.title = t === "dark" ? "Switch to Light · Paper theme" : "Switch to Dark · Slate theme";
  }
}

function toggleTheme() {
  const cur = document.documentElement.getAttribute("data-theme") || "dark";
  applyTheme(cur === "dark" ? "light" : "dark");
}

function initTheme() {
  let saved = null;
  try {
    saved = localStorage.getItem("knx_dali_theme");
  } catch (_) {}
  const params = new URLSearchParams(location.search);
  if (params.get("theme") === "light" || params.get("theme") === "dark") {
    saved = params.get("theme");
  }
  applyTheme(saved || "dark");
}

function arcToPct(arc, minPct = 0) {
  if (!arc || arc <= 0) return minPct;
  if (arc >= 254) return 100;
  return Math.max(minPct, Math.round((arc * 100) / 254));
}

function pctToArc(pct, minArc = 0) {
  const p = Math.max(0, Math.min(100, Number(pct) || 0));
  if (p === 0) return minArc;
  if (p >= 100) return 254;
  return Math.max(minArc, Math.round((p * 254) / 100));
}

function daliArcToPowerRatio(arc) {
  if (!arc || arc <= 0) return 0.0;
  if (arc >= 254) return 1.0;
  return Math.pow(10, (arc - 254) / (253 / 3));
}

function kelvinToCss(k) {
  if (!k || k <= 2700) return "#ffb454";
  if (k <= 3500) return "#ffd180";
  if (k <= 4500) return "#fff1d0";
  return "#cfe8ff";
}

function rgbToHex(r, g, b) {
  const to2 = (v) => Math.max(0, Math.min(255, Number(v) || 0)).toString(16).padStart(2, "0");
  return "#" + to2(r) + to2(g) + to2(b);
}

function formatIa(ia) {
  if (!ia || ia === 0xffff) return "Unprogrammed";
  return ((ia >> 12) & 0xf) + "." + ((ia >> 8) & 0xf) + "." + (ia & 0xff);
}

function formatUptime(sec) {
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (d > 0) return `${d}d ${h}h`;
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}

function formatTimestamp(epochMs, uptimeMs) {
  if (epochMs && epochMs > 1700000000000) {
    return new Date(epochMs).toISOString().replace("T", " ").slice(0, 19);
  }
  return `+${(uptimeMs / 1000).toFixed(1)}s`;
}

function channelPowerBreakdown(ch, defaultFullW, defaultIdleW) {
  const [
    present,
    ,
    level,
    ,
    ,
    ,
    ,
    ,
    ,
    ,
    ,
    devType,
    d4iSupported,
    manualOverride,
    d4iPowerDeciwatts,
    fullPowerDeciwatts,
    idlePowerCentiwatts,
    powerConfigured,
    switchOnly,
  ] = ch;
  if (!present) return { totalW: 0, lampW: 0, idleW: 0, source: "off" };
  if (d4iSupported && !manualOverride) {
    const w = (d4iPowerDeciwatts || 0) / 10.0;
    return { totalW: w, lampW: w, idleW: 0, source: "D4i" };
  }
  const fullW = powerConfigured ? (fullPowerDeciwatts || 0) / 10.0 : defaultFullW;
  const idleW = powerConfigured ? (idlePowerCentiwatts || 0) / 100.0 : defaultIdleW;
  const isSwitch = Boolean(switchOnly || devType === 7);
  const ratio = level > 0 ? (isSwitch ? 1.0 : daliArcToPowerRatio(level)) : 0.0;
  const lampW = fullW * ratio;
  return { totalW: idleW + lampW, lampW, idleW, source: "calc" };
}

function decodeTypeShort(dt8, devType, switchOnly) {
  if (switchOnly || devType === 7) return "Switch";
  const base = DEVICE_TYPE_SHORT[devType] || `DT${devType}`;
  if (dt8 & 4) return `${base}·RGBW`;
  if (dt8 & 2) return `${base}·RGB`;
  if (dt8 & 1) return `${base}·CCT`;
  if (dt8 & 8) return `${base}·XY`;
  return base;
}

function lampFaultText(faulty, statusByte) {
  if (statusByte & 0x02) return "Lamp failed";
  if (statusByte & 0x01) return "Gear fault";
  if (statusByte & 0x08) return "Limit error";
  if (faulty) return "No reply";
  return "";
}

function lampErrorCode(faulty, statusByte) {
  if (statusByte & 0x02) return "E106";
  if (statusByte & 0x01) return "E107";
  if (statusByte & 0x08) return "E108";
  if (faulty) return "E104";
  return "";
}

function formatTelemetryHtml(ch, pwr) {
  const [present, faulty, , , dt8, kelvin, , , , statusByte, , , d4iSupported, manualOverride] = ch;
  const hasErr = Boolean(faulty || (statusByte & 0x03) !== 0);
  if (hasErr) {
    return `${lampErrorCode(faulty, statusByte)} · ${pwr.totalW.toFixed(1)} W`;
  }
  if (!present) return "-";
  const isLiveD4i = Boolean(d4iSupported && !manualOverride);
  const wHtml = isLiveD4i
    ? `<span class="w-d4i" title="Live D4i power telemetry (IEC 62386-252)">${pwr.totalW.toFixed(1)} W</span>`
    : `${pwr.totalW.toFixed(1)} W`;
  return dt8 & 1 && kelvin ? `${kelvin} K · ${wHtml}` : wHtml;
}

function lampCapabilityChipsHtml(ch, pwr) {
  const [, , , , dt8, , , , , , , devType, d4iSupported, manualOverride, d4iPowerDeciwatts, , , , switchOnly] = ch;
  const isSwitch = Boolean(switchOnly || devType === 7);
  const chips = [];
  if (d4iSupported) {
    const w = ((d4iPowerDeciwatts || 0) / 10).toFixed(1);
    chips.push(
      manualOverride
        ? `<span class="badge" title="D4i ballast overridden with manual wattage">D4i · manual</span>`
        : `<span class="badge ok" title="Live D4i power telemetry (IEC 62386-252)">D4i · ${w} W</span>`
    );
  }
  if (isSwitch) {
    chips.push('<span class="badge">DT7 Switch</span>');
  } else if (dt8) {
    const modes = [];
    if (dt8 & 1) modes.push("CCT");
    if (dt8 & 4) modes.push("RGBW");
    else if (dt8 & 2) modes.push("RGB");
    if (dt8 & 8) modes.push("xy");
    chips.push(`<span class="badge">DT8 · ${modes.join(" / ")}</span>`);
  }
  if (!d4iSupported) {
    chips.push(`<span class="badge" title="Estimated from configured full and idle wattage">Est. ${pwr.totalW.toFixed(1)} W</span>`);
  }
  return chips.length ? `<div class="cap-chips">${chips.join("")}</div>` : "";
}

function lampBarColor(ch) {
  const [, faulty, , , dt8, kelvin, r, g, b, statusByte] = ch;
  if (faulty || (statusByte & 0x03) !== 0) return "var(--bad)";
  if ((dt8 & 6) && (r || g || b)) return rgbToHex(r, g, b);
  if (dt8 & 1) return kelvinToCss(kelvin || 4000);
  return "#ffd485";
}

function preserveScroll(fn) {
  const el = document.getElementById("sch-scroll");
  const y = el ? el.scrollTop : 0;
  fn();
  if (el) el.scrollTop = y;
}

function activateTab(tabName) {
  const normalized = tabName === "firmware" ? "settings" : tabName;
  activeTab = normalized;
  document.querySelectorAll(".nav-tab").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === normalized);
  });
  document.querySelectorAll(".tab-panel").forEach((p) => {
    p.classList.toggle("active", p.id === "panel-" + normalized);
  });
  if (normalized === "settings") loadConfig();
  if (normalized === "logs") {
    setLogViewMode(logViewMode);
    loadErrorLogs();
    loadDebugTrace();
  }
}

function openFaultsTab() {
  logViewMode = "errors";
  activateTab("logs");
}

function initUi() {
  initTheme();
  const urlParams = new URLSearchParams(location.search);
  if (urlParams.has("ch")) {
    const c = Number(urlParams.get("ch"));
    if (c >= 0 && c < 64) expandedCh = c;
  }
  if (urlParams.has("inptab")) {
    inspectorTab = urlParams.get("inptab");
  }
  if (urlParams.has("logmode")) {
    logViewMode = urlParams.get("logmode");
  }

  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => activateTab(btn.dataset.tab));
  });

  if (urlParams.has("tab")) {
    activateTab(urlParams.get("tab"));
  }
}

function setLampFilter(filter, btn) {
  lampFilter = filter;
  document.querySelectorAll("#lamp-filter-seg button").forEach((b) => {
    b.classList.toggle("active", b.dataset.filter === filter);
  });
  if (btn) btn.classList.add("active");
  lampsLedgerSig = "";
  if (latestState) renderLampsLedger(latestState.channels || [], true);
}

function toggleLampPower(idx) {
  const ch = latestState?.channels?.[idx];
  if (!ch || !ch[0] || latestState?.dali?.psu_short) return;
  const isOn = ch[2] > 0;
  sendCmd({ action: isOn ? "switch_off" : "switch_on", target: "ch", index: idx });
}

function toggleLampRow(idx) {
  if (suppressNextRowClick) {
    suppressNextRowClick = false;
    return;
  }
  expandedCh = expandedCh === idx ? null : idx;
  lampsLedgerSig = "";
  if (latestState) {
    preserveScroll(() => renderLampsLedger(latestState.channels || [], true));
  }
}

function setInspectorTab(tab) {
  inspectorTab = tab;
  lampsLedgerSig = "";
  if (latestState) {
    preserveScroll(() => renderLampsLedger(latestState.channels || [], true));
  }
}

function setInspectorColorMode(chIdx, mode) {
  selectedColorModeByCh[chIdx] = mode;
  lampsLedgerSig = "";
  if (latestState) {
    preserveScroll(() => renderLampsLedger(latestState.channels || [], true));
  }
}

function selectSettingsSection() {
  activateTab("settings");
}

function patchLampRowInPlace(idx, ch) {
  const nomW = Number(document.getElementById("nominal-watts")?.value ?? 15.0);
  const idleW = Number(document.getElementById("idle-watts")?.value ?? 0.4);
  const [present, faulty, level, , dt8, kelvin, , , , statusByte, , devType, , , , , , , switchOnly] = ch;
  const hasErr = Boolean(faulty || (statusByte & 0x03) !== 0);
  const isSwitch = Boolean(switchOnly || devType === 7);
  const psuShort = Boolean(latestState?.dali?.psu_short);
  const pct = psuShort || hasErr ? 0 : arcToPct(level, 0);
  const pwr = channelPowerBreakdown(ch, nomW, idleW);

  const fill = document.getElementById(`bar-fill-${idx}`);
  const txt = document.getElementById(`bar-txt-${idx}`);
  const relayEl = document.getElementById(`relay-${idx}`);
  const relayTxt = document.getElementById(`relay-txt-${idx}`);
  const meta = document.getElementById(`meta-${idx}`);
  const pwrBtn = document.getElementById(`pwr-btn-${idx}`);
  const rowEl = document.getElementById(`lamp-row-${idx}`);

  if (relayEl && relayTxt) {
    const energized = Boolean(present && !psuShort && !hasErr && level > 0);
    relayEl.className = "sch-relay" + (hasErr ? " fault" : energized ? " on" : "");
    relayTxt.textContent = hasErr
      ? lampFaultText(faulty, statusByte)
      : psuShort
        ? "No bus power"
        : energized
          ? "Relay closed"
          : "Relay open";
  }
  if (fill) {
    const widthPct = !present || psuShort || hasErr ? 0 : pct;
    fill.style.width = `${widthPct}%`;
    fill.style.background = lampBarColor(ch);
  }
  if (txt) {
    txt.textContent = hasErr
      ? lampFaultText(faulty, statusByte)
      : !present
        ? "Unassigned"
        : psuShort
          ? "No bus power"
          : `${pct}%`;
  }
  if (meta) {
    meta.className = hasErr ? "sch-meta bad" : "sch-meta";
    meta.innerHTML = formatTelemetryHtml(ch, pwr);
  }
  if (pwrBtn) {
    if (hasErr) {
      pwrBtn.className = "sch-btn danger";
      pwrBtn.textContent = "Fault";
    } else {
      pwrBtn.className = "sch-btn" + (level > 0 && !psuShort ? " active" : "");
      pwrBtn.textContent = level > 0 && !psuShort ? "On" : "Off";
    }
  }
  if (rowEl) {
    const isFinding = Boolean(latestState?.dali?.finder_active && latestState?.dali?.finder_ch === idx);
    rowEl.classList.toggle("finding", isFinding);
    rowEl.classList.toggle("fault", hasErr);
  }
}

function onSlideLampLevel(chIdx, arcVal) {
  const lvl = Number(arcVal) || 0;
  const pct = arcToPct(lvl, 0);
  const lbl = document.getElementById(`val-lvl-${chIdx}`);
  if (lbl) lbl.textContent = `${pct}% (${lvl}/254)`;
  if (latestState?.channels?.[chIdx]) {
    latestState.channels[chIdx][2] = lvl;
    patchLampRowInPlace(chIdx, latestState.channels[chIdx]);
  }
}

function onSlideLampCct(chIdx, kelvin) {
  const k = Number(kelvin) || 4000;
  const lbl = document.getElementById(`val-k-${chIdx}`);
  if (lbl) lbl.textContent = `${k} K`;
  if (latestState?.channels?.[chIdx]) {
    latestState.channels[chIdx][5] = k;
    latestState.channels[chIdx][6] = 0;
    latestState.channels[chIdx][7] = 0;
    latestState.channels[chIdx][8] = 0;
    patchLampRowInPlace(chIdx, latestState.channels[chIdx]);
  }
}

function onSlideLampW(chIdx, wVal) {
  const pct = arcToPct(Number(wVal) || 0, 0);
  const lbl = document.getElementById(`val-w-${chIdx}`);
  if (lbl) lbl.textContent = `${pct}%`;
}

function startBarDrag(ev, kind, id) {
  ev.stopPropagation();
  if (latestState?.dali?.psu_short) return;
  if (kind === "lamp") {
    const ch = latestState?.channels?.[id];
    if (!ch || !ch[0] || ch[1] || (ch[9] & 0x03) !== 0) return;
  }
  const el = ev.currentTarget;
  if (el.setPointerCapture) el.setPointerCapture(ev.pointerId);
  isPointerDragging = true;

  const applyAt = (clientX, final) => {
    const r = el.getBoundingClientRect();
    const pct = Math.max(0, Math.min(100, Math.round(((clientX - r.left) / r.width) * 100)));
    const arc = pctToArc(pct, 0);
    if (kind === "lamp") {
      const ch = latestState?.channels?.[id];
      if (!ch) return;
      const isSwitch = Boolean(ch[18] || ch[11] === 7);
      ch[2] = isSwitch ? (pct > 0 ? 254 : 0) : arc;
      patchLampRowInPlace(id, ch);
      const sl = document.getElementById(`sl-lvl-${id}`);
      const lb = document.getElementById(`val-lvl-${id}`);
      if (sl) sl.value = String(ch[2]);
      if (lb) lb.textContent = `${arcToPct(ch[2], 0)}% (${ch[2]}/254)`;
      if (final) {
        if (isSwitch) {
          sendCmd({ action: ch[2] > 0 ? "switch_on" : "switch_off", target: "ch", index: id });
        } else {
          sendCmd({ action: "set_level", target: "ch", index: id, level: ch[2] });
        }
      }
    } else {
      const fill = document.getElementById(`gbar-fill-${id}`);
      const txt = document.getElementById(`gbar-txt-${id}`);
      if (fill) fill.style.width = `${pct}%`;
      if (txt) txt.textContent = `${pct}%`;
      const sl = document.getElementById(`grp-bri-slider-${id}`);
      const lb = document.getElementById(`grp-bri-text-${id}`);
      if (sl) sl.value = String(arc);
      if (lb) lb.textContent = `${pct}% (${arc}/254)`;
      if (final) {
        sendCmd({ action: "set_level", target: "grp", index: id, level: arc });
      }
    }
  };

  applyAt(ev.clientX, false);
  const onMove = (e) => applyAt(e.clientX, false);
  const onUp = (e) => {
    isPointerDragging = false;
    suppressNextRowClick = true;
    setTimeout(() => {
      suppressNextRowClick = false;
    }, 0);
    el.removeEventListener("pointermove", onMove);
    el.removeEventListener("pointerup", onUp);
    el.removeEventListener("pointercancel", onUp);
    applyAt(e.clientX, true);
  };
  el.addEventListener("pointermove", onMove);
  el.addEventListener("pointerup", onUp);
  el.addEventListener("pointercancel", onUp);
}

function pickXyPlane(ev, target, idx) {
  const r = ev.currentTarget.getBoundingClientRect();
  const nx = Math.max(0, Math.min(1, (ev.clientX - r.left) / r.width));
  const ny = Math.max(0, Math.min(1, (ev.clientY - r.top) / r.height));
  const x = (0.15 + nx * 0.5).toFixed(3);
  const y = (0.12 + (1 - ny) * 0.52).toFixed(3);
  const pfx = target === "grp" ? `grp-xy-${idx}` : `insp-xy-${idx}`;
  const xEl = document.getElementById(`${pfx}-x`);
  const yEl = document.getElementById(`${pfx}-y`);
  if (xEl) xEl.value = x;
  if (yEl) yEl.value = y;
  applyXy(target, idx);
}

function applyXy(target, idx) {
  const pfx = target === "grp" ? `grp-xy-${idx}` : `insp-xy-${idx}`;
  const xVal = Number(document.getElementById(`${pfx}-x`)?.value || 0.312);
  const yVal = Number(document.getElementById(`${pfx}-y`)?.value || 0.328);
  const liveLevel =
    target === "grp"
      ? latestState?.groups?.[idx] || 200
      : latestState?.channels?.[idx]?.[2] || 200;
  sendCmd({
    action: "set_xy",
    target,
    index: idx,
    x: Math.round(xVal * 65535),
    y: Math.round(yVal * 65535),
    brightness: liveLevel,
  });
}

function buildLampDrawerHtml(chIdx, ch) {
  const [
    present,
    faulty,
    level,
    ,
    dt8,
    kelvin,
    r,
    g,
    b,
    statusByte,
    groupsMask,
    devType,
    d4iSupported,
    manualOverride,
    d4iPowerDeciwatts,
    fullPowerDeciwatts,
    idlePowerCentiwatts,
    powerConfigured,
    switchOnly,
  ] = ch;
  const addrStr = fmtAddr(chIdx);
  const isSwitch = Boolean(switchOnly || devType === 7);
  const hasErr = Boolean(faulty || (statusByte & 0x03) !== 0);
  const pct = arcToPct(level, 0);
  const nomW = Number(document.getElementById("nominal-watts")?.value ?? 15.0);
  const idleW = Number(document.getElementById("idle-watts")?.value ?? 0.4);
  const pwr = channelPowerBreakdown(ch, nomW, idleW);
  const chName = latestState?.names?.ch?.[String(chIdx)] || "";
  const isFinding = Boolean(latestState?.dali?.finder_active && latestState?.dali?.finder_ch === chIdx);

  const d = channelDetailsCache[chIdx] || {
    device_type: devType ?? 6,
    min_level: 1,
    max_level: 254,
    power_on_level: 254,
    system_failure_level: 254,
    fade_time: 4,
    fade_rate: 7,
    dimming_curve: 0,
    w: 0,
    xy_x: 20480,
    xy_y: 21500,
  };

  let colorHtml = "";
  const effectiveDt8 = !isSwitch && (Number(devType) === 8 ? dt8 || 15 : dt8);
  if (effectiveDt8) {
    const availModes = [];
    if (effectiveDt8 & 1) availModes.push({ id: "cct", label: "White (CCT)" });
    if (effectiveDt8 & 6) availModes.push({ id: "rgb", label: effectiveDt8 & 4 ? "Color (RGBW)" : "Color (RGB)" });
    if (effectiveDt8 & 8) availModes.push({ id: "xy", label: "CIE xy" });

    let activeMode = selectedColorModeByCh[chIdx];
    if (!activeMode || !availModes.some((m) => m.id === activeMode)) {
      if ((effectiveDt8 & 6) && (r || g || b)) activeMode = "rgb";
      else if (effectiveDt8 & 1) activeMode = "cct";
      else activeMode = availModes[0].id;
      selectedColorModeByCh[chIdx] = activeMode;
    }

    const modeTabs =
      availModes.length > 1
        ? `<div class="sch-seg">
             ${availModes
               .map(
                 (m) =>
                   `<button type="button" class="${activeMode === m.id ? "active" : ""}" onclick="setInspectorColorMode(${chIdx},'${m.id}')">${m.label}</button>`
               )
               .join("")}
           </div>`
        : "";

    let modeBody = "";
    if (activeMode === "cct") {
      const kVal = kelvin || 4000;
      modeBody = `
        <div class="ctrl-block">
          <div class="ctrl-lbl-row"><span>Color temperature (Kelvin)</span><strong id="val-k-${chIdx}">${kVal} K</strong></div>
          <input type="range" class="s-range cct" min="2000" max="6500" step="100" value="${kVal}"
            oninput="onSlideLampCct(${chIdx},this.value)"
            onchange="sendCmd({action:'set_cct',target:'ch',index:${chIdx},kelvin:Number(this.value)})">
          <div class="btn-row">
            ${[2700, 3000, 4000, 5000, 6500]
              .map(
                (k) =>
                  `<button type="button" class="sch-btn ${kVal === k ? "active" : ""}" onclick="onSlideLampCct(${chIdx},${k});sendCmd({action:'set_cct',target:'ch',index:${chIdx},kelvin:${k}})">${k}K</button>`
              )
              .join("")}
          </div>
        </div>`;
    } else if (activeMode === "rgb") {
      const hexColor = r || g || b ? rgbToHex(r, g, b) : "#38bdf8";
      const wVal = d.w || 0;
      const wPct = arcToPct(wVal, 0);
      modeBody = `
        <div class="ctrl-block">
          <div class="ctrl-lbl-row"><span>RGB color presets</span><strong>${hexColor}</strong></div>
          <div class="swatch-row">
            ${COLOR_PRESETS.map(
              (p) =>
                `<button type="button" class="color-preset" style="background:${p.hex}" title="${p.name}"
                   onclick="sendCmd({action:'set_rgb',target:'ch',index:${chIdx},r:${p.r},g:${p.g},b:${p.b}})"></button>`
            ).join("")}
            <input type="color" class="color-input" title="Custom RGB color" value="${hexColor}" onchange="sendHexRgb('ch',${chIdx},this.value)">
          </div>
        </div>
        ${
          effectiveDt8 & 4
            ? `<div class="ctrl-block">
                 <div class="ctrl-lbl-row"><span>Dedicated White LED channel (W)</span><strong id="val-w-${chIdx}">${wPct}%</strong></div>
                 <input type="range" class="s-range" min="0" max="254" value="${wVal}"
                   oninput="onSlideLampW(${chIdx},this.value)"
                   onchange="sendCmd({action:'set_rgbw',target:'ch',index:${chIdx},r:${r || 0},g:${g || 0},b:${b || 0},w:Number(this.value)})">
                 <span class="ctrl-hint">Controls the separate white LED diode on RGBW fixtures independently of RGB color.</span>
               </div>`
            : ""
        }`;
    } else if (activeMode === "xy") {
      const xyX = ((d.xy_x || 20480) / 65535).toFixed(3);
      const xyY = ((d.xy_y || 21500) / 65535).toFixed(3);
      modeBody = `
        <div class="ctrl-block">
          <div class="ctrl-lbl-row"><span>CIE 1931 chromaticity (click plane or enter coordinates)</span><strong>x ${xyX} · y ${xyY}</strong></div>
          <div class="sch-xy" onclick="pickXyPlane(event,'ch',${chIdx})"><div class="sch-xy-dot" style="left:52%;top:46%"></div></div>
          <div class="form-grid-3">
            <label class="sch-field"><span>x (0..0.8)</span><input type="number" id="insp-xy-${chIdx}-x" min="0" max="0.8" step="0.005" value="${xyX}"></label>
            <label class="sch-field"><span>y (0..0.8)</span><input type="number" id="insp-xy-${chIdx}-y" min="0" max="0.8" step="0.005" value="${xyY}"></label>
            <div class="sch-field" style="justify-content:flex-end">
              <button type="button" class="sch-btn h32" onclick="applyXy('ch',${chIdx})">Apply xy</button>
            </div>
          </div>
        </div>`;
    }

    colorHtml = `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;padding-top:8px;border-top:1px solid var(--rule)">
        <span style="font-size:12px;font-weight:600">Color mode (DT8)</span>
        ${modeTabs}
      </div>
      ${modeBody}`;
  }

  const activeGroups = getVisibleGroupIndices(latestState?.channels || []);
  const groupBtns = activeGroups
    .map((gIdx) => {
      const isMem = (groupsMask & (1 << gIdx)) !== 0;
      const gLabel = latestState?.names?.grp?.[String(gIdx)];
      return `<button type="button" class="sch-btn ${isMem ? "active" : ""}" onclick="toggleLampInGroup(${chIdx},${gIdx})">${fmtGrp(gIdx)}${gLabel ? ` · ${esc(gLabel)}` : ""}</button>`;
    })
    .join("");

  const dtTypeOptions = Object.entries(DEVICE_TYPE_NAMES)
    .map(([k, label]) => `<option value="${k}" ${Number(devType) === Number(k) ? "selected" : ""}>${label}</option>`)
    .join("");
  const minPct = arcToPct(d.min_level ?? 1, 1);
  const maxPct = arcToPct(d.max_level ?? 254, 1);
  const ponPct = arcToPct(d.power_on_level ?? 254, 0);
  const failPct = arcToPct(d.system_failure_level ?? 254, 0);
  const dimCurve = Number(d.dimming_curve ?? 0);
  const ftOptions = FADE_TIME_LABELS.map((lbl, i) => `<option value="${i}" ${d.fade_time === i ? "selected" : ""}>${lbl}</option>`).join("");
  const frOptions = FADE_RATE_LABELS.slice(1)
    .map((lbl, i) => `<option value="${i + 1}" ${d.fade_rate === i + 1 ? "selected" : ""}>${lbl}</option>`)
    .join("");
  const fullWVal = ((powerConfigured ? fullPowerDeciwatts : Math.round(nomW * 10)) / 10).toFixed(1);
  const idleWVal = ((powerConfigured ? idlePowerCentiwatts : Math.round(idleW * 100)) / 100).toFixed(2);

  return `
    <div class="sch-drawer" onclick="event.stopPropagation()">
      <div class="sch-drawer-top">
        <div class="btn-row">
          <div class="sch-seg">
            <button type="button" class="${inspectorTab === "control" ? "active" : ""}" onclick="setInspectorTab('control')">Light &amp; Color</button>
            <button type="button" class="${inspectorTab === "config" ? "active" : ""}" onclick="setInspectorTab('config')">Ballast Settings</button>
          </div>
          ${lampCapabilityChipsHtml(ch, pwr)}
        </div>
        <div class="btn-row">
          <span class="ctrl-hint">Locate fixture (30s):</span>
          <button type="button" class="sch-btn ${isFinding ? "primary" : ""}"
            title="Hard On/Off flash every 0.6s (auto-restores after 30s)"
            onclick="sendCmd({action:'find_lamp',target:'ch',index:${chIdx},mode:'blink'})">Blink</button>
          ${
            !isSwitch
              ? `<button type="button" class="sch-btn"
                   title="Smooth 2-second breathing wave (auto-restores after 30s)"
                   onclick="sendCmd({action:'find_lamp',target:'ch',index:${chIdx},mode:'pulse'})">Pulse</button>`
              : ""
          }
          <button type="button" class="sch-btn ${isFinding ? "danger" : ""}"
            title="Stop lamp finder and restore previous brightness"
            onclick="sendCmd({action:'find_lamp',target:'ch',index:${chIdx},mode:'stop'})">Stop</button>
        </div>
      </div>

      ${
        hasErr
          ? `<div class="fault-callout"><strong>${lampFaultText(faulty, statusByte)} (${lampErrorCode(faulty, statusByte)}):</strong> Ballast status byte 0x${Number(statusByte || 0).toString(16).padStart(2, "0")}. Check luminaire wiring or use Replace Ballast in Settings.</div>`
          : ""
      }

      ${
        inspectorTab === "control"
          ? `
        <div class="sch-drawer-cols">
          <div class="form-stack">
            ${
              !isSwitch
                ? `<div class="ctrl-block">
                     <div class="ctrl-lbl-row"><span>Brightness level</span><strong id="val-lvl-${chIdx}">${pct}% (${level}/254)</strong></div>
                     <input id="sl-lvl-${chIdx}" type="range" class="s-range" min="0" max="254" value="${level}"
                       oninput="onSlideLampLevel(${chIdx},this.value)"
                       onchange="sendCmd({action:'set_level',target:'ch',index:${chIdx},level:Number(this.value)})">
                   </div>`
                : `<span class="ctrl-hint">Switch-only load (DT7) - supports On / Off switching only.</span>`
            }
            ${colorHtml}
          </div>

          <div class="ctrl-block">
            <div class="ctrl-lbl-row"><span>DALI group membership</span><strong>${countBits(groupsMask)} assigned</strong></div>
            <div class="btn-row">
              ${groupBtns}
              <button type="button" class="sch-btn" style="border-style:dashed;color:var(--ink2)" onclick="activateTab('groups');addNewGroup()">+ New group</button>
            </div>
          </div>
        </div>`
          : `
        <div class="param-groups">
          <div class="param-group">
            <div class="param-group-head">
              <span class="param-group-title">Identity</span>
              <span class="ctrl-hint mono">DALI v${d.version ?? 2} · Physical min ${d.physical_min ?? 1} · Light source: ${LIGHT_SOURCE_NAMES[d.light_source_type ?? 6] || `Type ${d.light_source_type}`}</span>
            </div>
            <div class="param-row">
              <label class="sch-field w-lg">
                <span>Luminaire name (Web UI &amp; HA)</span>
                <input type="text" id="gm-name" maxlength="23" placeholder="e.g. Kitchen Island" value="${esc(chName)}">
              </label>
              <label class="sch-field w-lg">
                <span>DALI device type</span>
                <select id="gm-devtype" onchange="onProfileOrSwitchChange(${chIdx})">${dtTypeOptions}</select>
              </label>
            </div>
          </div>

          ${
            !isSwitch
              ? `
          <div class="param-group">
            <div class="param-group-head">
              <span class="param-group-title">Dimming &amp; Fade</span>
              <span class="ctrl-hint">Extended &amp; DT6 fast fade apply when Fade time is 0</span>
            </div>
            <div class="param-row">
              <label class="sch-field w-xs">
                <span>Min level</span>
                <div class="num-unit"><input type="number" id="gm-min" min="1" max="100" value="${minPct}" onchange="clampMinMax()"><span>%</span></div>
              </label>
              <label class="sch-field w-xs">
                <span>Max level</span>
                <div class="num-unit"><input type="number" id="gm-max" min="1" max="100" value="${maxPct}" onchange="clampMinMax()"><span>%</span></div>
              </label>
              <label class="sch-field w-xs">
                <span>Power-on</span>
                <div class="num-unit"><input type="number" id="gm-pon" min="0" max="100" value="${ponPct}"><span>%</span></div>
              </label>
              <label class="sch-field w-xs">
                <span>Bus-fail</span>
                <div class="num-unit"><input type="number" id="gm-fail" min="0" max="100" value="${failPct}"><span>%</span></div>
              </label>
              <label class="sch-field w-sm">
                <span>Fast fade (DT6)</span>
                <div class="num-unit"><input type="number" id="gm-fast-ft" min="0" max="675" step="25" value="${(d.fast_fade_time ?? 0) * 25}"><span>ms</span></div>
              </label>
            </div>
            <div class="param-row">
              <label class="sch-field w-md">
                <span>Dimming curve</span>
                <select id="gm-curve">
                  <option value="0" ${dimCurve === 0 ? "selected" : ""}>Logarithmic (IEC 62386)</option>
                  <option value="1" ${dimCurve === 1 ? "selected" : ""}>Linear</option>
                </select>
              </label>
              <label class="sch-field w-md">
                <span>Fade time (scenes &amp; %)</span>
                <select id="gm-ft">${ftOptions}</select>
              </label>
              <label class="sch-field w-md">
                <span>Extended fade (DALI-2)</span>
                <select id="gm-ext-ft">${EXTENDED_FADE_OPTIONS.map(
                  ([v, lbl]) => `<option value="${v}" ${(d.extended_fade_time ?? 0) === v ? "selected" : ""}>${lbl}</option>`
                ).join("")}</select>
              </label>
              <label class="sch-field w-md">
                <span>Button dim speed</span>
                <select id="gm-fr">${frOptions}</select>
              </label>
            </div>
          </div>`
              : ""
          }

          <div class="param-group">
            <div class="param-group-head">
              <span class="param-group-title">Power Metering</span>
              <span class="ctrl-hint">Commits persistent variables to ballast NVM (0x22) on save</span>
            </div>
            <div class="param-row" style="align-items:center">
              <label class="sch-field w-sm">
                <span>Full load</span>
                <div class="num-unit"><input type="number" id="gm-full-w" min="0" max="1000" step="0.1" value="${fullWVal}"><span>W</span></div>
              </label>
              <label class="sch-field w-sm">
                <span>Standby idle</span>
                <div class="num-unit"><input type="number" id="gm-idle-w" min="0" max="50" step="0.05" value="${idleWVal}"><span>W</span></div>
              </label>
              ${
                d4iSupported
                  ? `<label class="sw-row" style="padding-top:16px">
                       <input type="checkbox" id="gm-pwr-override" ${manualOverride ? "checked" : ""}>
                       <span class="sw-track"></span>
                       <span>Override D4i telemetry with calculated wattage</span>
                     </label>`
                  : ""
              }
            </div>
          </div>

          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;padding-top:4px">
            <span class="ctrl-hint">ETS owns provisioning: a subsequent ETS download may overwrite local ballast settings.</span>
            <div class="btn-row">
              <button type="button" class="sch-btn" onclick="queryChannelDetails(${chIdx})">Read ballast</button>
              ${
                !present || hasErr
                  ? `<button type="button" class="sch-btn" onclick="sendCmd({action:'replace_device',index:${chIdx}});showToast('Replacing ballast at ${addrStr}…')">Assign new to ${addrStr}</button>`
                  : ""
              }
              <button type="button" class="sch-btn primary" onclick="saveGearParams(${chIdx})">Save to ballast</button>
            </div>
          </div>
        </div>`
      }
    </div>`;
}

function clampMinMax() {
  const minEl = document.getElementById("gm-min");
  const maxEl = document.getElementById("gm-max");
  if (!minEl || !maxEl) return;
  let lo = Math.max(1, Math.min(100, Math.round(Number(minEl.value) || 1)));
  let hi = Math.max(1, Math.min(100, Math.round(Number(maxEl.value) || 100)));
  if (lo > hi) hi = lo;
  minEl.value = String(lo);
  maxEl.value = String(hi);
}

function countBits(mask) {
  let m = mask || 0;
  let c = 0;
  while (m) {
    c += m & 1;
    m >>= 1;
  }
  return c;
}

function renderLampsLedger(channels, forceRebuild = false) {
  const host = document.getElementById("lamps-ledger");
  if (!host) return;
  const nomW = Number(document.getElementById("nominal-watts")?.value ?? 15.0);
  const idleW = Number(document.getElementById("idle-watts")?.value ?? 0.4);

  let cntPresent = 0;
  let cntOn = 0;
  let cntFault = 0;
  const visible = [];
  channels.forEach((ch, idx) => {
    const [present, faulty, level, , , , , , , statusByte] = ch;
    const hasErr = Boolean(faulty || (statusByte & 0x03) !== 0);
    if (present) cntPresent++;
    if (present && level > 0) cntOn++;
    if (hasErr) cntFault++;

    if (lampFilter === "present" && !present) return;
    if (lampFilter === "on" && (!present || level === 0)) return;
    if (lampFilter === "fault" && !hasErr) return;
    visible.push(idx);
  });

  document.getElementById("cnt-all").textContent = String(channels.length);
  document.getElementById("cnt-present").textContent = String(cntPresent);
  document.getElementById("cnt-on").textContent = String(cntOn);
  document.getElementById("cnt-fault").textContent = String(cntFault);
  document.getElementById("cnt-nav-lamps").textContent = String(cntPresent);

  const freeBar = document.getElementById("free-slots-bar");
  const freeText = document.getElementById("free-slots-text");
  const hiddenFree = channels.length - cntPresent;
  if (freeBar && freeText) {
    if (lampFilter === "present" && hiddenFree > 0) {
      freeBar.style.display = "flex";
      freeText.textContent = `${hiddenFree} unassigned DALI short address${hiddenFree === 1 ? "" : "es"} hidden`;
    } else {
      freeBar.style.display = "none";
    }
  }

  const expCh = expandedCh !== null && channels[expandedCh] ? channels[expandedCh] : null;
  const expSig = expCh
    ? `${expandedCh}:${inspectorTab}:${selectedColorModeByCh[expandedCh] || ""}:${expCh[0]}:${expCh[4]}:${expCh[10]}:${expCh[11]}:${expCh[18]}`
    : "none";
  const sig = `${lampFilter}|${visible.join(",")}|${expSig}|${JSON.stringify(latestState?.names?.ch || {})}`;

  if (!forceRebuild && sig === lampsLedgerSig) {
    if (!isPointerDragging) {
      visible.forEach((idx) => patchLampRowInPlace(idx, channels[idx]));
      if (expandedCh !== null && channels[expandedCh]) {
        const activeEl = document.activeElement;
        const sl = document.getElementById(`sl-lvl-${expandedCh}`);
        if (sl && activeEl !== sl) {
          const lvl = channels[expandedCh][2];
          sl.value = String(lvl);
          const lb = document.getElementById(`val-lvl-${expandedCh}`);
          if (lb) lb.textContent = `${arcToPct(lvl, 0)}% (${lvl}/254)`;
        }
      }
    }
    return;
  }
  lampsLedgerSig = sig;

  if (visible.length === 0) {
    host.innerHTML = `<div class="sch-collapse-bar" style="cursor:default"><span>${
      cntPresent === 0
        ? "No DALI ballasts discovered yet. Click Scan bus or Address new to commission connected fixtures."
        : "No luminaires match the selected filter."
    }</span></div>`;
    return;
  }

  const psuShort = Boolean(latestState?.dali?.psu_short);
  const parts = [];
  visible.forEach((idx) => {
    const ch = channels[idx];
    const [present, faulty, level, , dt8, kelvin, , , , statusByte, groupsMask, devType, , , , , , , switchOnly] = ch;
    const hasErr = Boolean(faulty || (statusByte & 0x03) !== 0);
    const isSwitch = Boolean(switchOnly || devType === 7);
    const isExp = expandedCh === idx;
    const isFinding = Boolean(latestState?.dali?.finder_active && latestState?.dali?.finder_ch === idx);
    const pct = psuShort || hasErr ? 0 : arcToPct(level, 0);
    const widthPct = !present || psuShort || hasErr ? 0 : isSwitch ? (level > 0 ? 100 : 0) : pct;
    const pwr = channelPowerBreakdown(ch, nomW, idleW);
    const customName = latestState?.names?.ch?.[String(idx)] || "";
    const typeShort = decodeTypeShort(dt8, devType, isSwitch);
    const chName = customName || (present ? (DEVICE_TYPE_NAMES[devType] || typeShort) : "Unassigned");
    const grpList = [];
    for (let g = 0; g < 16; g++) {
      if (groupsMask & (1 << g)) grpList.push(fmtGrp(g));
    }
    const subLine = present
      ? customName
        ? `${typeShort}${grpList.length ? " · " + grpList.join(", ") : ""}`
        : grpList.length
          ? `${typeShort} · ${grpList.join(", ")}`
          : typeShort
      : "Free short address";
    const telemetryHtml = formatTelemetryHtml(ch, pwr);
    const barTxt = hasErr
      ? lampFaultText(faulty, statusByte)
      : !present
        ? "Unassigned"
        : psuShort
          ? "No bus power"
          : isSwitch
            ? level > 0
              ? "On"
              : "Off"
            : `${pct}%`;

    const isEnergized = Boolean(present && !psuShort && !hasErr && level > 0);
    const outputCellHtml =
      present && isSwitch
        ? `<div class="sch-relay${hasErr ? " fault" : isEnergized ? " on" : ""}" id="relay-${idx}" onclick="event.stopPropagation()">
             <span class="sch-relay-state"><span class="sch-relay-pip"></span><span id="relay-txt-${idx}">${esc(
               hasErr ? lampFaultText(faulty, statusByte) : psuShort ? "No bus power" : isEnergized ? "Relay closed" : "Relay open"
             )}</span></span>
             <span class="sch-relay-tag">Non-dimmable</span>
           </div>`
        : `<div class="sch-bar${!present || hasErr ? " disabled" : ""}" onclick="event.stopPropagation()" onpointerdown="startBarDrag(event,'lamp',${idx})">
             <div class="sch-bar-fill" id="bar-fill-${idx}" style="width:${widthPct}%;background:${lampBarColor(ch)}"></div>
             <span class="sch-bar-txt" id="bar-txt-${idx}">${esc(barTxt)}</span>
           </div>`;

    parts.push(`
      <div id="lamp-row-${idx}" class="sch-row${isExp ? " expanded" : ""}${hasErr ? " fault" : ""}${!present ? " absent" : ""}${isFinding ? " finding" : ""}"
           onclick="toggleLampRow(${idx})">
        <div class="sch-lamp-id">
          <span class="sch-addr">${fmtAddr(idx)}</span>
          <div style="min-width:0">
            <div class="sch-lamp-name">${esc(chName)}</div>
            <div class="sch-lamp-sub">${esc(subLine)}</div>
          </div>
        </div>
        ${outputCellHtml}
        <div class="sch-meta${hasErr ? " bad" : ""}" id="meta-${idx}">${telemetryHtml}</div>
        <div class="sch-row-act">
          <button type="button" id="pwr-btn-${idx}" class="sch-btn ${hasErr ? "danger" : level > 0 && !psuShort ? "active" : ""}"
            style="min-width:50px" ${!present ? "disabled" : ""}
            onclick="event.stopPropagation();toggleLampPower(${idx})">
            ${hasErr ? "Fault" : level > 0 && !psuShort ? "On" : "Off"}
          </button>
          <span class="sch-chev">${CHEV_SVG}</span>
        </div>
      </div>
      ${isExp ? buildLampDrawerHtml(idx, ch) : ""}`);
  });

  preserveScroll(() => {
    host.innerHTML = parts.join("");
  });
}

async function onProfileOrSwitchChange(chIdx) {
  const devType = Number(document.getElementById("gm-devtype")?.value ?? 6);
  const curDt8 = latestState?.channels?.[chIdx]?.[4] || 0;
  const dt8Mask = devType === 8 ? curDt8 || 15 : 0;
  const swOnly = devType === 7;

  if (latestState?.channels?.[chIdx]) {
    latestState.channels[chIdx][4] = dt8Mask;
    latestState.channels[chIdx][11] = devType;
    latestState.channels[chIdx][18] = swOnly ? 1 : 0;
  }
  await sendCmd({
    action: "configure_gear",
    index: chIdx,
    device_type: devType,
    dt8_mask: dt8Mask,
    switch_only: swOnly,
  });
  lampsLedgerSig = "";
  if (latestState) renderLampsLedger(latestState.channels || [], true);
}

async function queryChannelDetails(chIdx) {
  try {
    await sendCmd({ action: "query_gear", index: chIdx });
    const res = await fetch(`/api/channel?ch=${chIdx}`);
    if (res.ok) {
      channelDetailsCache[chIdx] = await res.json();
      lampsLedgerSig = "";
      if (latestState) renderLampsLedger(latestState.channels || [], true);
      showToast(`Read live parameters from ${fmtAddr(chIdx)}`);
    }
  } catch (_) {}
}

async function saveGearParams(ch) {
  clampMinMax();
  const fullW = Math.round(Number(document.getElementById("gm-full-w").value) * 10);
  const idleW = Math.round(Number(document.getElementById("gm-idle-w").value) * 100);
  const overEl = document.getElementById("gm-pwr-override");
  const nameVal = (document.getElementById("gm-name")?.value || "").trim();
  const devType = Number(document.getElementById("gm-devtype").value ?? 6);
  const swOnly = devType === 7;
  const curDt8 = latestState?.channels?.[ch]?.[4] || 0;
  const dt8Mask = devType === 8 ? curDt8 || 15 : 0;

  if (latestState) {
    if (!latestState.names) latestState.names = { ch: {}, grp: {} };
    if (nameVal) latestState.names.ch[String(ch)] = nameVal;
    else delete latestState.names.ch[String(ch)];
  }

  const payload = {
    action: "configure_gear",
    index: ch,
    name: nameVal,
    device_type: devType,
    dt8_mask: dt8Mask,
    switch_only: swOnly,
    full_power_deciwatts: fullW,
    idle_power_centiwatts: idleW,
    use_manual_power_override: overEl ? overEl.checked : false,
  };
  const minEl = document.getElementById("gm-min");
  if (minEl) {
    payload.min_level = pctToArc(minEl.value, 1);
    payload.max_level = pctToArc(document.getElementById("gm-max").value, 1);
    payload.power_on_level = pctToArc(document.getElementById("gm-pon").value, 0);
    payload.system_failure_level = pctToArc(document.getElementById("gm-fail").value, 0);
    payload.fade_time = Number(document.getElementById("gm-ft").value);
    payload.fade_rate = Number(document.getElementById("gm-fr").value);
    payload.extended_fade_time = Number(document.getElementById("gm-ext-ft")?.value ?? 0);
    payload.fast_fade_time = Math.max(
      0,
      Math.min(27, Math.round(Number(document.getElementById("gm-fast-ft")?.value ?? 0) / 25))
    );
    payload.dimming_curve = Number(document.getElementById("gm-curve").value);
  }
  await sendCmd(payload);
  lampsLedgerSig = "";
  if (latestState) renderLampsLedger(latestState.channels || [], true);
  showToast(`Saved settings to ${fmtAddr(ch)}`);
}

function sendHexRgb(target, index, hex) {
  const clean = (hex || "#ffffff").replace("#", "");
  const r = parseInt(clean.slice(0, 2), 16) || 0;
  const g = parseInt(clean.slice(2, 4), 16) || 0;
  const b = parseInt(clean.slice(4, 6), 16) || 0;
  sendCmd({ action: "set_rgb", target, index, r, g, b });
}

/* ==================== TAB 02: SENSORS ==================== */
function decodeInputEvent(type, info) {
  if (type === 1) {
    if (info & 0x04) return "Short Press";
    if (info & 0x08) return "Double Press";
    if (info & 0x10) return "Long Press Start";
    if (info & 0x20) return "Long Press Repeat";
    if (info & 0x40) return "Long Press Stop";
    return `Button (0x${info.toString(16)})`;
  }
  if (type === 3) {
    if (info & 0x08) return "Movement Detected";
    if (info & 0x02) return "Occupied";
    if (info & 0x01) return "Vacant";
    return `Occupancy (0x${info.toString(16)})`;
  }
  if (type === 4) return `${info} lx`;
  return `Event 0x${info.toString(16)}`;
}

function inputTypeName(type) {
  if (type === 1) return "Push Button";
  if (type === 2) return "Switch";
  if (type === 3) return "Occupancy";
  if (type === 4) return "Light Sensor";
  return `Type ${type}`;
}

function sensorFilterOptionsHtml(t) {
  if (t === 1) {
    return `<option value="244" selected>Short + Long Press (0xF4)</option>
      <option value="4">Short Press Only (0x04)</option>
      <option value="12">Short + Double Press (0x0C)</option>
      <option value="255">All Button Events (0xFF)</option>`;
  }
  if (t === 3) {
    return `<option value="27" selected>Occupied + Vacant + Movement (0x1B)</option>
      <option value="3">Occupied + Vacant Only (0x03)</option>
      <option value="7">Occupied + Vacant + Repeat (0x07)</option>`;
  }
  if (t === 4) {
    return `<option value="1" selected>Report Lux Changes (0x01)</option><option value="0">Disabled (0x00)</option>`;
  }
  return `<option value="3" selected>On / Off (0x03)</option><option value="0">Disabled (0x00)</option>`;
}

async function saveSensorInstance(devIdx, instIdx, type) {
  const p = `si-${devIdx}-${instIdx}`;
  const payload = {
    action: "configure_input",
    index: devIdx,
    instance: instIdx,
    enabled: Boolean(document.getElementById(`${p}-en`)?.checked),
    event_filter: Number(document.getElementById(`${p}-flt`)?.value ?? 0),
    event_priority: Number(document.getElementById(`${p}-prio`)?.value ?? 4),
  };
  if (type === 3) {
    const holdSec = Number(document.getElementById(`${p}-hold`)?.value ?? 60);
    payload.hold_timer = Math.max(1, Math.min(254, Math.round(holdSec / 10)));
    payload.report_timer = Math.max(0, Math.min(255, Math.round(Number(document.getElementById(`${p}-rep`)?.value ?? 0))));
    const deadMs = Number(document.getElementById(`${p}-dead`)?.value ?? 100);
    payload.deadtime_timer = Math.max(0, Math.min(255, Math.round(deadMs / 50)));
  } else if (type === 4) {
    payload.hysteresis = Math.max(0, Math.min(25, Math.round(Number(document.getElementById(`${p}-hyst`)?.value ?? 5))));
    payload.hysteresis_min = Math.max(0, Math.min(255, Math.round(Number(document.getElementById(`${p}-hmin`)?.value ?? 10))));
    payload.report_timer = Math.max(0, Math.min(255, Math.round(Number(document.getElementById(`${p}-rep`)?.value ?? 30))));
    const deadMs = Number(document.getElementById(`${p}-dead`)?.value ?? 200);
    payload.deadtime_timer = Math.max(0, Math.min(255, Math.round(deadMs / 50)));
  }
  await sendCmd(payload);
  showToast(`Applied DALI-2 settings to ${fmtDev(devIdx)}/I${String(instIdx).padStart(2, "0")}`);
}

function toggleSensorRow(devIdx) {
  expandedSensor = expandedSensor === devIdx ? null : devIdx;
  sensorsLedgerSig = "";
  if (latestState) {
    preserveScroll(() => renderSensorsLedger(latestState.inputs || [], latestState.input_events || [], true));
  }
}

function renderSensorsLedger(inputs, inputEvents, forceRebuild = false) {
  const host = document.getElementById("sensors-ledger");
  if (!host) return;
  const evs = inputEvents || [];
  const presentIndices = [];
  inputs.forEach((item, idx) => {
    if (item && item[0]) presentIndices.push(idx);
  });

  const navCnt = document.getElementById("cnt-nav-sensors");
  if (navCnt) navCnt.textContent = String(presentIndices.length);

  const sig = `${presentIndices.join(",")}|${expandedSensor}|${JSON.stringify(evs)}`;
  if (!forceRebuild && sig === sensorsLedgerSig) return;
  sensorsLedgerSig = sig;

  if (presentIndices.length === 0) {
    host.innerHTML =
      '<div class="sch-collapse-bar" style="cursor:default"><span>No DALI-2 input devices found on the bus. Click Scan sensors to discover push buttons and sensors.</span></div>';
    return;
  }

  const parts = [];
  presentIndices.forEach((idx) => {
    const [, summary, instTypes] = inputs[idx];
    const instCount = summary & 0x1f;
    const instances = Array.isArray(instTypes) && instTypes.length > 0 ? instTypes : [];
    const typeCounts = {};
    if (instances.length > 0) {
      instances.forEach((t) => {
        const nm = inputTypeName(t);
        typeCounts[nm] = (typeCounts[nm] || 0) + 1;
      });
    } else {
      if (summary & 0x20) typeCounts["Push Button"] = instCount || 1;
      if (summary & 0x40) typeCounts["Occupancy"] = 1;
      if (summary & 0x80) typeCounts["Light Sensor"] = 1;
    }
    const typeSummary =
      Object.entries(typeCounts)
        .map(([nm, cnt]) => (cnt > 1 ? `${cnt}× ${nm}` : nm))
        .join(" · ") || "Input device";
    const lastEv = evs.find((e) => e[0] === idx);
    const latestStr = lastEv
      ? `I${String(lastEv[1]).padStart(2, "0")}: ${decodeInputEvent(lastEv[2], lastEv[3])}`
      : "Idle";
    const chanSummary =
      instances.length > 0
        ? instances.map((t, i) => `I${String(i).padStart(2, "0")} ${inputTypeName(t)}`).join(" · ")
        : `${instCount} instance${instCount === 1 ? "" : "s"}`;
    const isExp = expandedSensor === idx;

    let drawerHtml = "";
    if (isExp) {
      const cards = instances
        .map((t, iIdx) => {
          const iStr = "I" + String(iIdx).padStart(2, "0");
          const ev = evs.find((e) => e[0] === idx && e[1] === iIdx);
          const valStr = ev ? decodeInputEvent(ev[2], ev[3]) : "Idle";
          const p = `si-${idx}-${iIdx}`;
          const partExtra =
            t === 3
              ? `<div class="form-grid-3">
                   <label class="sch-field"><span>Hold time</span><div class="num-unit"><input type="number" id="${p}-hold" min="10" max="2540" step="10" value="60"><span>s</span></div></label>
                   <label class="sch-field"><span>Report timer</span><div class="num-unit"><input type="number" id="${p}-rep" min="0" max="255" value="0"><span>s</span></div></label>
                   <label class="sch-field"><span>Deadtime</span><div class="num-unit"><input type="number" id="${p}-dead" min="0" max="12750" step="50" value="100"><span>ms</span></div></label>
                 </div>`
              : t === 4
                ? `<div class="form-grid-2">
                     <label class="sch-field"><span>Hysteresis</span><div class="num-unit"><input type="number" id="${p}-hyst" min="0" max="25" value="5"><span>%</span></div></label>
                     <label class="sch-field"><span>Hysteresis min</span><div class="num-unit"><input type="number" id="${p}-hmin" min="0" max="255" value="10"><span>lx</span></div></label>
                     <label class="sch-field"><span>Report timer</span><div class="num-unit"><input type="number" id="${p}-rep" min="0" max="255" value="30"><span>s</span></div></label>
                     <label class="sch-field"><span>Deadtime</span><div class="num-unit"><input type="number" id="${p}-dead" min="0" max="12750" step="50" value="200"><span>ms</span></div></label>
                   </div>`
                : "";
          return `
            <div class="sensor-inst-card">
              <div class="sensor-inst-head">
                <div class="btn-row">
                  <strong class="mono">${iStr}</strong>
                  <span class="subbar-copy">${inputTypeName(t)}</span>
                </div>
                <div class="btn-row">
                  <span class="mono" style="font-size:11px;color:${ev ? "var(--ok)" : "var(--ink3)"}">${esc(valStr)}</span>
                  <label class="sw-row compact" title="Enable/disable DALI-2 instance">
                    <input type="checkbox" id="${p}-en" checked><span class="sw-track"></span>
                  </label>
                </div>
              </div>
              <div class="form-grid-2">
                <label class="sch-field"><span>Event filter</span><select id="${p}-flt">${sensorFilterOptionsHtml(t)}</select></label>
                <label class="sch-field"><span>Priority</span>
                  <select id="${p}-prio">
                    <option value="2">2 - Highest</option>
                    <option value="3">3 - High</option>
                    <option value="4" selected>4 - Normal</option>
                    <option value="5">5 - Lowest</option>
                  </select>
                </label>
              </div>
              ${partExtra}
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding-top:4px">
                <span class="ctrl-hint">${t === 3 || t === 4 ? "Read-only on KNX" : "Switch / Dim / Scene on KNX"}</span>
                <button type="button" class="sch-btn primary" onclick="saveSensorInstance(${idx},${iIdx},${t})">Apply ${iStr}</button>
              </div>
            </div>`;
        })
        .join("");

      drawerHtml = `
        <div class="sch-drawer" onclick="event.stopPropagation()">
          <div class="sch-drawer-top">
            <div>
              <strong style="font-size:13px">DALI-2 Channel Config &amp; ETS Mapping (IEC 62386-103 / 301–304)</strong>
              <div class="ctrl-hint">In ETS (Input 1..32), set Device Address = <strong>${idx}</strong> and Instance = <strong>0..${Math.max(0, instances.length - 1)}</strong>. Apply writes 24-bit DALI-2 commands directly to the sensor.</div>
            </div>
          </div>
          <div class="sensor-inst-grid">${cards || '<span class="ctrl-hint">No instances discovered on this address.</span>'}</div>
        </div>`;
    }

    parts.push(`
      <div class="sch-row sensors-cols${isExp ? " expanded" : ""}" onclick="toggleSensorRow(${idx})">
        <div class="sch-lamp-id">
          <span class="sch-addr">${fmtDev(idx)}</span>
          <div style="min-width:0">
            <div class="sch-lamp-name">${esc(typeSummary)}</div>
            <div class="sch-lamp-sub">${instances.length || instCount} channel${(instances.length || instCount) === 1 ? "" : "s"}</div>
          </div>
        </div>
        <span class="mono" style="font-size:11.5px;color:var(--ink2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(chanSummary)}</span>
        <span class="mono" style="font-size:11.5px;color:${lastEv ? "var(--ok)" : "var(--ink3)"}">${esc(latestStr)}</span>
        <div class="sch-row-act">
          <button type="button" class="sch-btn" title="Blink indicator LED on ${fmtDev(idx)} for 10s"
            onclick="event.stopPropagation();sendCmd({action:'identify_input',index:${idx}});showToast('Identify triggered on ${fmtDev(idx)}')">Identify</button>
          <span class="sch-chev">${CHEV_SVG}</span>
        </div>
      </div>
      ${drawerHtml}`);
  });

  preserveScroll(() => {
    host.innerHTML = parts.join("");
  });
}

/* ==================== TAB 03: GROUPS & SCENES ==================== */
function getVisibleGroupIndices(channels) {
  const active = [];
  for (let g = 0; g < 16; g++) {
    const hasMembers = (channels || []).some((ch) => ch[0] && (ch[10] & (1 << g)) !== 0);
    const hasName = Boolean(latestState?.names?.grp?.[String(g)]);
    if (hasMembers || hasName || manualActiveGroups.has(g)) {
      active.push(g);
    }
  }
  return active;
}

function addNewGroup() {
  const visible = new Set(getVisibleGroupIndices(latestState?.channels || []));
  let nextIdx = -1;
  for (let g = 0; g < 16; g++) {
    if (!visible.has(g)) {
      nextIdx = g;
      break;
    }
  }
  if (nextIdx < 0) {
    showToast("All 16 IEC 62386 DALI groups (G00–G15) are in use");
    return;
  }
  manualActiveGroups.add(nextIdx);
  expandedGrp = nextIdx;
  groupsLedgerSig = "";
  if (latestState) {
    renderGroupsLedger(latestState.groups || [], latestState.channels || [], true);
    const inp = document.getElementById(`grp-name-input-${nextIdx}`);
    if (inp) {
      inp.focus();
      inp.select();
    }
  }
  showToast(`Added ${fmtGrp(nextIdx)} - name it and click luminaires to assign`);
}

async function clearAndRemoveGroup(grpIdx) {
  if (!confirm(`Clear all assigned luminaires and remove ${fmtGrp(grpIdx)}?`)) return;
  const channels = latestState?.channels || [];
  for (let cIdx = 0; cIdx < channels.length; cIdx++) {
    if (channels[cIdx][0] && (channels[cIdx][10] & (1 << grpIdx)) !== 0) {
      const nextMask = channels[cIdx][10] & ~(1 << grpIdx);
      channels[cIdx][10] = nextMask;
      await sendCmd({ action: "configure_gear", index: cIdx, groups_mask: nextMask });
    }
  }
  if (latestState?.names?.grp) delete latestState.names.grp[String(grpIdx)];
  await sendCmd({ action: "set_group_name", index: grpIdx, name: "" });
  manualActiveGroups.delete(grpIdx);
  if (expandedGrp === grpIdx) expandedGrp = null;
  groupsLedgerSig = "";
  lampsLedgerSig = "";
  if (latestState) {
    renderGroupsLedger(latestState.groups || [], latestState.channels || [], true);
  }
  showToast(`Cleared ${fmtGrp(grpIdx)}`);
}

function toggleGroupRow(grpIdx) {
  if (suppressNextRowClick) {
    suppressNextRowClick = false;
    return;
  }
  expandedGrp = expandedGrp === grpIdx ? null : grpIdx;
  groupsLedgerSig = "";
  if (latestState) {
    preserveScroll(() => renderGroupsLedger(latestState.groups || [], latestState.channels || [], true));
  }
}

function setGroupColorMode(grpIdx, mode) {
  selectedColorModeByGrp[grpIdx] = mode;
  groupsLedgerSig = "";
  if (latestState) {
    preserveScroll(() => renderGroupsLedger(latestState.groups || [], latestState.channels || [], true));
  }
}

function onSlideGroupCct(grpIdx, kelvin) {
  const lbl = document.getElementById(`grp-cct-val-${grpIdx}`);
  if (lbl) lbl.textContent = `${Number(kelvin) || 4000} K`;
}

async function toggleLampInGroup(chIdx, grpIdx) {
  if (!latestState?.channels?.[chIdx]) return;
  const nextMask = (latestState.channels[chIdx][10] || 0) ^ (1 << grpIdx);
  latestState.channels[chIdx][10] = nextMask;
  if (nextMask & (1 << grpIdx)) manualActiveGroups.add(grpIdx);
  groupsLedgerSig = "";
  lampsLedgerSig = "";
  await sendCmd({ action: "configure_gear", index: chIdx, groups_mask: nextMask });
  if (latestState) {
    preserveScroll(() => {
      renderGroupsLedger(latestState.groups || [], latestState.channels || [], true);
      renderLampsLedger(latestState.channels || [], true);
    });
  }
}

async function saveGroupName(grpIdx) {
  const val = (document.getElementById(`grp-name-input-${grpIdx}`)?.value || "").trim();
  if (latestState) {
    if (!latestState.names) latestState.names = { ch: {}, grp: {} };
    if (val) latestState.names.grp[String(grpIdx)] = val;
    else delete latestState.names.grp[String(grpIdx)];
  }
  groupsLedgerSig = "";
  await sendCmd({ action: "set_group_name", index: grpIdx, name: val });
  if (latestState) renderGroupsLedger(latestState.groups || [], latestState.channels || [], true);
  showToast(`Saved name for ${fmtGrp(grpIdx)}`);
}

function renderGroupsLedger(groups, channels, forceRebuild = false) {
  const host = document.getElementById("groups-ledger");
  if (!host) return;
  const visibleGroups = getVisibleGroupIndices(channels);
  const freeSlots = 16 - visibleGroups.length;

  const navCnt = document.getElementById("cnt-nav-groups");
  if (navCnt) navCnt.textContent = String(visibleGroups.length);
  const addBtn = document.getElementById("btn-add-group");
  if (addBtn) {
    addBtn.textContent = `+ Add group (${freeSlots} free)`;
    addBtn.disabled = freeSlots === 0;
  }
  const freeText = document.getElementById("groups-free-text");
  if (freeText) {
    freeText.textContent = `IEC 62386 hardware supports up to 16 DALI groups (G00–G15) - ${freeSlots} slot${freeSlots === 1 ? "" : "s"} available`;
  }

  const membersSig = visibleGroups
    .map((g) => {
      const m = [];
      (channels || []).forEach((ch, ci) => {
        if (ch[0] && (ch[10] & (1 << g))) m.push(ci);
      });
      return `${g}:${m.join(".")}:${selectedColorModeByGrp[g] || ""}`;
    })
    .join("|");
  const sig = `${expandedGrp}|${membersSig}|${JSON.stringify(latestState?.names?.grp || {})}`;

  if (!forceRebuild && sig === groupsLedgerSig) {
    if (!isPointerDragging) {
      visibleGroups.forEach((gIdx) => {
        const lvl = groups[gIdx] || 0;
        const pct = arcToPct(lvl, 0);
        const fill = document.getElementById(`gbar-fill-${gIdx}`);
        const txt = document.getElementById(`gbar-txt-${gIdx}`);
        if (fill) fill.style.width = `${pct}%`;
        if (txt && txt.dataset.empty !== "1") txt.textContent = `${pct}%`;
      });
    }
    return;
  }
  groupsLedgerSig = sig;

  if (visibleGroups.length === 0) {
    host.innerHTML =
      '<div class="sch-collapse-bar" style="cursor:default"><span>No DALI groups configured yet. Click + Add group to create G00.</span></div>';
    return;
  }

  const psuShort = Boolean(latestState?.dali?.psu_short);
  const parts = [];
  visibleGroups.forEach((gIdx) => {
    const lvl = psuShort ? 0 : groups[gIdx] || 0;
    const pct = arcToPct(lvl, 0);
    const members = [];
    let grpDt8 = 0;
    let sampleK = 4000;
    let sampleR = 56;
    let sampleG = 189;
    let sampleB = 248;

    (channels || []).forEach((ch, cIdx) => {
      if (ch[0] && (ch[10] & (1 << gIdx))) {
        members.push(cIdx);
        grpDt8 |= Number(ch[11]) === 8 ? ch[4] || 15 : ch[4];
        if (ch[5]) sampleK = ch[5];
        if (ch[6] || ch[7] || ch[8]) {
          sampleR = ch[6];
          sampleG = ch[7];
          sampleB = ch[8];
        }
      }
    });

    const gName = latestState?.names?.grp?.[String(gIdx)] || "";
    const isExp = expandedGrp === gIdx;
    let drawerHtml = "";

    if (isExp) {
      let colorBlock = "";
      if (members.length > 0 && grpDt8) {
        const avail = [];
        if (grpDt8 & 1) avail.push({ id: "cct", label: "White (CCT)" });
        if (grpDt8 & 6) avail.push({ id: "rgb", label: grpDt8 & 4 ? "Color (RGBW)" : "Color (RGB)" });
        if (grpDt8 & 8) avail.push({ id: "xy", label: "CIE xy" });
        let mode = selectedColorModeByGrp[gIdx];
        if (!mode || !avail.some((m) => m.id === mode)) {
          mode = avail[0].id;
          selectedColorModeByGrp[gIdx] = mode;
        }
        const tabs =
          avail.length > 1
            ? `<div class="sch-seg">${avail
                .map(
                  (m) =>
                    `<button type="button" class="${mode === m.id ? "active" : ""}" onclick="setGroupColorMode(${gIdx},'${m.id}')">${m.label}</button>`
                )
                .join("")}</div>`
            : "";
        let cBody = "";
        if (mode === "cct") {
          cBody = `
            <div class="ctrl-block">
              <div class="ctrl-lbl-row"><span>Group color temperature (Kelvin)</span><strong id="grp-cct-val-${gIdx}">${sampleK} K</strong></div>
              <input type="range" class="s-range cct" min="2000" max="6500" step="100" value="${sampleK}"
                oninput="onSlideGroupCct(${gIdx},this.value)"
                onchange="sendCmd({action:'set_cct',target:'grp',index:${gIdx},kelvin:Number(this.value)})">
              <div class="btn-row">${[2700, 3000, 4000, 5000, 6500]
                .map(
                  (k) =>
                    `<button type="button" class="sch-btn" onclick="onSlideGroupCct(${gIdx},${k});sendCmd({action:'set_cct',target:'grp',index:${gIdx},kelvin:${k}})">${k}K</button>`
                )
                .join("")}</div>
            </div>`;
        } else if (mode === "rgb") {
          const hex = rgbToHex(sampleR, sampleG, sampleB);
          cBody = `
            <div class="ctrl-block">
              <div class="ctrl-lbl-row"><span>Group RGB color presets</span><strong>${hex}</strong></div>
              <div class="swatch-row">
                ${COLOR_PRESETS.map(
                  (p) =>
                    `<button type="button" class="color-preset" style="background:${p.hex}" title="${p.name}"
                       onclick="sendCmd({action:'set_rgb',target:'grp',index:${gIdx},r:${p.r},g:${p.g},b:${p.b}})"></button>`
                ).join("")}
                <input type="color" class="color-input" value="${hex}" onchange="sendHexRgb('grp',${gIdx},this.value)">
              </div>
            </div>
            ${
              grpDt8 & 4
                ? `<div class="ctrl-block">
                     <div class="ctrl-lbl-row"><span>Group Dedicated White LED channel (W)</span><strong id="grp-w-val-${gIdx}">0%</strong></div>
                     <input type="range" class="s-range" min="0" max="254" value="0"
                       oninput="document.getElementById('grp-w-val-${gIdx}').textContent=Math.round(this.value*100/254)+'%'"
                       onchange="sendCmd({action:'set_rgbw',target:'grp',index:${gIdx},r:${sampleR},g:${sampleG},b:${sampleB},w:Number(this.value)})">
                   </div>`
                : ""
            }`;
        } else {
          cBody = `
            <div class="ctrl-block">
              <div class="ctrl-lbl-row"><span>Group CIE 1931 chromaticity</span><strong>x 0.312 · y 0.328</strong></div>
              <div class="sch-xy" onclick="pickXyPlane(event,'grp',${gIdx})"><div class="sch-xy-dot" style="left:50%;top:48%"></div></div>
              <div class="form-grid-3">
                <label class="sch-field"><span>x (0..0.8)</span><input type="number" id="grp-xy-${gIdx}-x" min="0" max="0.8" step="0.005" value="0.312"></label>
                <label class="sch-field"><span>y (0..0.8)</span><input type="number" id="grp-xy-${gIdx}-y" min="0" max="0.8" step="0.005" value="0.328"></label>
                <div class="sch-field" style="justify-content:flex-end">
                  <button type="button" class="sch-btn h32" onclick="applyXy('grp',${gIdx})">Apply xy</button>
                </div>
              </div>
            </div>`;
        }
        colorBlock = `
          <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;padding-top:8px;border-top:1px solid var(--rule)">
            <span style="font-size:12px;font-weight:600">Group color control (DT8)</span>${tabs}
          </div>${cBody}`;
      }

      const memberBtns = [];
      (channels || []).forEach((ch, cIdx) => {
        if (!ch[0]) return;
        const inG = (ch[10] & (1 << gIdx)) !== 0;
        const nm = latestState?.names?.ch?.[String(cIdx)] || decodeTypeShort(ch[4], ch[11], ch[18]);
        memberBtns.push(
          `<button type="button" class="sch-btn ${inG ? "active" : ""}" onclick="toggleLampInGroup(${cIdx},${gIdx})">${fmtAddr(cIdx)} · ${esc(nm)}</button>`
        );
      });

      drawerHtml = `
        <div class="sch-drawer" onclick="event.stopPropagation()">
          <div class="sch-drawer-top">
            <div class="btn-row">
              <span class="subbar-copy">Group name:</span>
              <input type="text" id="grp-name-input-${gIdx}" class="sch-search" maxlength="23" placeholder="e.g. Living Room" value="${esc(gName)}">
              <button type="button" class="sch-btn primary" onclick="saveGroupName(${gIdx})">Save name</button>
            </div>
            <div class="btn-row">
              ${
                members.length > 0
                  ? `<button type="button" class="sch-btn" onclick="sendCmd({action:'switch_on',target:'grp',index:${gIdx}})">All on</button>
                     <button type="button" class="sch-btn" onclick="sendCmd({action:'switch_off',target:'grp',index:${gIdx}})">All off</button>`
                  : ""
              }
              <button type="button" class="sch-btn danger-outline" onclick="clearAndRemoveGroup(${gIdx})">Clear &amp; remove</button>
            </div>
          </div>

          <div class="sch-drawer-cols">
            <div class="form-stack">
              ${
                members.length > 0
                  ? `<div class="ctrl-block">
                       <div class="ctrl-lbl-row"><span>Group brightness</span><strong id="grp-bri-text-${gIdx}">${pct}% (${lvl}/254)</strong></div>
                       <input type="range" id="grp-bri-slider-${gIdx}" class="s-range" min="0" max="254" value="${lvl}"
                         oninput="document.getElementById('grp-bri-text-${gIdx}').textContent=Math.round(this.value*100/254)+'% ('+this.value+'/254)'"
                         onchange="sendCmd({action:'set_level',target:'grp',index:${gIdx},level:Number(this.value)})">
                     </div>
                     ${colorBlock}`
                  : '<span class="ctrl-hint">No luminaires assigned yet. Select fixtures on the right to activate dimming controls.</span>'
              }
            </div>

            <div class="ctrl-block">
              <div class="ctrl-lbl-row"><span>Assign installed luminaires to ${fmtGrp(gIdx)}</span><strong>${members.length} selected</strong></div>
              <div class="btn-row">${memberBtns.join("") || '<span class="ctrl-hint">No installed luminaires found.</span>'}</div>
            </div>
          </div>
        </div>`;
    }

    parts.push(`
      <div class="sch-row groups-cols${isExp ? " expanded" : ""}" onclick="toggleGroupRow(${gIdx})">
        <div class="sch-lamp-id">
          <span class="sch-addr">${fmtGrp(gIdx)}</span>
          <div style="min-width:0">
            <div class="sch-lamp-name">${esc(gName || `Group ${String(gIdx).padStart(2, "0")}`)}</div>
            <div class="sch-lamp-sub">${members.length} lamp${members.length === 1 ? "" : "s"}</div>
          </div>
        </div>
        <div class="sch-bar${members.length === 0 ? " disabled" : ""}" onclick="event.stopPropagation()" onpointerdown="${members.length ? `startBarDrag(event,'grp',${gIdx})` : ""}">
          <div class="sch-bar-fill" id="gbar-fill-${gIdx}" style="width:${members.length ? pct : 0}%;background:var(--signal)"></div>
          <span class="sch-bar-txt" id="gbar-txt-${gIdx}" data-empty="${members.length ? "0" : "1"}">${members.length ? `${pct}%` : "Empty - click row to assign"}</span>
        </div>
        <span class="mono" style="font-size:11px;color:var(--ink2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${members.map(fmtAddr).join(", ") || "None"}</span>
        <div class="sch-row-act">
          <button type="button" class="sch-btn" ${members.length === 0 ? "disabled" : ""}
            onclick="event.stopPropagation();sendCmd({action:'find_lamp',target:'grp',index:${gIdx},mode:'blink'})">Blink</button>
          <span class="sch-chev">${CHEV_SVG}</span>
        </div>
      </div>
      ${drawerHtml}`);
  });

  preserveScroll(() => {
    host.innerHTML = parts.join("");
  });
}

function selectScenePill(s) {
  selectedScene = s;
  if (latestState) renderScenes(latestState);
}

function storeSelectedScene() {
  sendCmd({ action: "store_scene", scene: selectedScene });
  showToast(`Saved current lamp levels into Scene ${selectedScene + 1}`);
}

function renderScenes(data) {
  const scenesBar = document.getElementById("scenes-bar");
  if (!scenesBar) return;
  scenesBar.innerHTML = "";
  const activeScenes = Array.isArray(data.active_scenes) ? data.active_scenes : null;
  for (let s = 0; s < 16; s++) {
    if (activeScenes && activeScenes.length > 0 && !activeScenes.includes(s)) continue;
    const b = document.createElement("button");
    b.type = "button";
    b.className = s === selectedScene ? "active" : "";
    b.textContent = `Scene ${s + 1}`;
    b.onclick = () => {
      selectScenePill(s);
      sendCmd({ action: "recall_scene", scene: s });
      showToast(`Recalled Scene ${s + 1}`);
    };
    scenesBar.appendChild(b);
  }
  const storeBtn = document.getElementById("btn-store-scene");
  if (storeBtn) storeBtn.textContent = `Save current levels to Scene ${selectedScene + 1}`;
}

/* ==================== LIVE STATE HANDLER ==================== */
function handleLiveState(data) {
  latestState = data;
  const dTx = data.dali ? data.dali.tx_frames || 0 : 0;
  if (lastSeenTxFrames !== dTx) {
    lastSeenTxFrames = dTx;
    if (activeTab === "logs" && !debugFetchTimer) {
      debugFetchTimer = setTimeout(() => {
        debugFetchTimer = null;
        loadDebugTrace();
      }, 500);
    }
  }

  const chipId = data.chip_id || "f5aa11f";
  const fwVer = data.fw_version || "-";
  const iaStr = formatIa(data.knx?.ia);
  const d = data.dali || {};

  // Passive top telemetry strip
  document.getElementById("sum-knx-ia").textContent = iaStr;
  const knxTag = document.getElementById("sum-knx-state");
  const dotKnx = document.getElementById("dot-knx");
  const knxOk = Boolean(data.knx?.bus_ok);
  const knxProg = Boolean(data.knx?.prog_mode);
  knxTag.textContent = knxOk ? (knxProg ? "PROG" : "OK") : "OFF";
  knxTag.className = "titem-tag " + (knxOk ? (knxProg ? "warn" : "ok") : "bad");
  dotKnx.className = "sch-dot " + (knxOk ? "ok" : "bad");

  const psuEl = document.getElementById("pwr-psu-state");
  const telPsu = document.getElementById("tel-psu");
  const dotPsu = document.getElementById("dot-psu");
  const shortBanner = document.getElementById("psu-short-banner");
  if (d.psu_short) {
    psuEl.textContent = "SHORT";
    telPsu.className = "sch-titem bad";
    dotPsu.className = "sch-dot bad";
    shortBanner.style.display = "flex";
  } else if (d.psu_on) {
    psuEl.textContent = "ON";
    telPsu.className = "sch-titem";
    dotPsu.className = "sch-dot ok";
    shortBanner.style.display = "none";
  } else {
    psuEl.textContent = "EXT";
    telPsu.className = "sch-titem";
    dotPsu.className = "sch-dot ok";
    shortBanner.style.display = "none";
  }

  // Active + standby power
  const nomW = Number(document.getElementById("nominal-watts")?.value ?? 15.0);
  const idleWDef = Number(document.getElementById("idle-watts")?.value ?? 0.4);
  let totalW = 0;
  (data.channels || []).forEach((ch) => {
    const p = channelPowerBreakdown(ch, nomW, idleWDef);
    if (p.source !== "off") totalW += p.totalW;
  });
  document.getElementById("pwr-active-w").textContent = `${(d.psu_short ? 0 : totalW).toFixed(1)} W`;

  // Fault link & nav error count
  const faultyCount = (d.faulty || 0) + (d.psu_short ? 1 : 0);
  const faultLink = document.getElementById("hdr-fault-link");
  const navErr = document.getElementById("cnt-nav-errors");
  if (faultyCount > 0 && !d.psu_short) {
    faultLink.style.display = "inline-flex";
    faultLink.textContent = `${faultyCount} fault${faultyCount === 1 ? "" : "s"} →`;
  } else {
    faultLink.style.display = "none";
  }
  if (navErr) {
    navErr.style.display = faultyCount > 0 ? "inline-block" : "none";
    navErr.className = "tab-cnt bad";
    navErr.textContent = String(faultyCount);
  }

  // MQTT subtle nav indicator
  const mqttPill = document.getElementById("sum-mqtt-pill");
  if (mqttPill) {
    mqttPill.textContent = data.net?.mqtt ? "MQTT ON" : "MQTT OFF";
    mqttPill.className = data.net?.mqtt ? "ok" : "";
  }

  // Commissioning scan banner
  const commBanner = document.getElementById("comm-progress-banner");
  if (commBanner) {
    if (d.comm_phase && d.comm_phase !== "idle") {
      commBanner.style.display = "flex";
      document.getElementById("comm-progress-text").textContent = `Commissioning (${d.comm_phase}) - ${d.comm_progress || 0}%`;
      document.getElementById("comm-progress-fill").style.width = `${d.comm_progress || 0}%`;
    } else {
      commBanner.style.display = "none";
    }
  }

  // Provenance footer
  document.getElementById("info-fw-ver").textContent = fwVer;
  document.getElementById("info-part").textContent = data.partition || "ota_0";
  document.getElementById("info-chip-id").textContent = chipId;
  document.getElementById("sum-uptime").textContent = formatUptime(data.uptime_s || 0);
  document.getElementById("sum-ram").textContent = `${Math.round((data.free_heap || 0) / 1024)} KB`;

  renderLampsLedger(data.channels || []);
  renderSensorsLedger(data.inputs || [], data.input_events || []);
  renderGroupsLedger(data.groups || [], data.channels || []);
  renderScenes(data);
}

/* ==================== WEBSOCKET & COMMANDS ==================== */
function connectLive() {
  const wsPill = document.getElementById("pill-ws");
  const wsText = document.getElementById("ws-text");
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const url = `${proto}//${location.host}/ws`;
  try {
    ws = new WebSocket(url);
  } catch (_) {
    setTimeout(connectLive, 2000);
    return;
  }
  ws.onopen = () => {
    wsPill.className = "conn-badge ok";
    wsText.textContent = "Live";
    syncGatewayTime();
  };
  ws.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      if (msg.type === "live") handleLiveState(msg);
    } catch (_) {}
  };
  ws.onclose = () => {
    wsPill.className = "conn-badge err";
    wsText.textContent = "Reconnecting";
    setTimeout(connectLive, 2000);
  };
}

async function sendCmd(payload) {
  if (ws && ws.readyState === WebSocket.OPEN && payload.action !== "query_gear") {
    ws.send(JSON.stringify(payload));
    return;
  }
  await fetch("/api/command", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

async function syncGatewayTime() {
  try {
    await fetch("/api/command", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "sync_time", epoch_ms: Date.now() }),
    });
  } catch (_) {}
}

/* ==================== SETTINGS & CONFIG ==================== */
function toggleSettingsCollapse() {
  const wifiOn = document.getElementById("cfg-wifi-enabled")?.checked;
  const mqttOn = document.getElementById("cfg-mqtt-enabled")?.checked;
  const wifiWrap = document.getElementById("wifi-fields-wrap");
  const mqttWrap = document.getElementById("mqtt-fields-wrap");
  if (wifiWrap) wifiWrap.style.display = wifiOn ? "flex" : "none";
  if (mqttWrap) mqttWrap.style.display = mqttOn ? "flex" : "none";
}

async function loadConfig() {
  try {
    const res = await fetch("/api/config");
    const c = await res.json();
    document.getElementById("cfg-wifi-enabled").checked = !!c.wifi_enabled;
    document.getElementById("cfg-wifi-ps").checked = !!c.wifi_power_save;
    document.getElementById("cfg-wifi-ssid").value = c.wifi_ssid || "";
    document.getElementById("cfg-wifi-pass").value = c.wifi_password || "";
    document.getElementById("cfg-hostname").value = c.hostname || "knx-dali-gw";
    document.getElementById("cfg-mqtt-enabled").checked = !!c.mqtt_enabled;
    document.getElementById("cfg-mqtt-host").value = c.mqtt_host || "";
    document.getElementById("cfg-mqtt-port").value = c.mqtt_port || 1883;
    document.getElementById("cfg-mqtt-user").value = c.mqtt_username || "";
    document.getElementById("cfg-mqtt-pass").value = c.mqtt_password || "";
    document.getElementById("cfg-mqtt-base").value = c.mqtt_base_topic || "knx_dali";
    document.getElementById("cfg-ha-prefix").value = c.ha_discovery_prefix || "homeassistant";
    document.getElementById("cfg-oled-geom").value = String(c.oled_geometry ?? 0);
    document.getElementById("cfg-oled-sleep").value = c.oled_sleep_seconds ?? 60;
    document.getElementById("cfg-dali-psu").checked = !!c.internal_dali_psu_enabled;
    toggleSettingsCollapse();
  } catch (_) {}
}

async function saveConfig(ev) {
  ev.preventDefault();
  const payload = {
    wifi_enabled: document.getElementById("cfg-wifi-enabled").checked,
    ap_fallback_enabled: true,
    wifi_power_save: document.getElementById("cfg-wifi-ps").checked,
    wifi_ssid: document.getElementById("cfg-wifi-ssid").value,
    wifi_password: document.getElementById("cfg-wifi-pass").value,
    hostname: document.getElementById("cfg-hostname").value,
    mqtt_enabled: document.getElementById("cfg-mqtt-enabled").checked,
    ha_discovery_enabled: true,
    mqtt_host: document.getElementById("cfg-mqtt-host").value,
    mqtt_port: Number(document.getElementById("cfg-mqtt-port").value),
    mqtt_username: document.getElementById("cfg-mqtt-user").value,
    mqtt_password: document.getElementById("cfg-mqtt-pass").value,
    mqtt_base_topic: document.getElementById("cfg-mqtt-base").value,
    ha_discovery_prefix: document.getElementById("cfg-ha-prefix").value,
    oled_geometry: Number(document.getElementById("cfg-oled-geom").value),
    oled_sleep_seconds: Number(document.getElementById("cfg-oled-sleep").value),
    internal_dali_psu_enabled: document.getElementById("cfg-dali-psu").checked,
  };
  await fetch("/api/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const msg = document.getElementById("cfg-save-msg");
  if (msg) {
    msg.textContent = "Settings saved.";
    setTimeout(() => (msg.textContent = ""), 3000);
  }
  showToast("Gateway settings saved");
}

/* ==================== TAB 04: ERRORS & BUS TRACE ==================== */
function jumpToDeviceFromLog(targetStr) {
  if (!targetStr) return;
  if (targetStr.startsWith("A")) {
    const ch = parseInt(targetStr.slice(1), 10);
    activateTab("overview");
    if (!Number.isNaN(ch)) {
      lampFilter = "all";
      document.querySelectorAll("#lamp-filter-seg button").forEach((b) => {
        b.classList.toggle("active", b.dataset.filter === "all");
      });
      expandedCh = ch;
      lampsLedgerSig = "";
      if (latestState) renderLampsLedger(latestState.channels || [], true);
    }
  } else if (targetStr.startsWith("D")) {
    const dev = parseInt(targetStr.slice(1), 10);
    activateTab("sensors");
    if (!Number.isNaN(dev)) {
      expandedSensor = dev;
      sensorsLedgerSig = "";
      if (latestState) renderSensorsLedger(latestState.inputs || [], latestState.input_events || [], true);
    }
  }
}

function setLogViewMode(mode) {
  logViewMode = mode;
  selectedLogIndex = 0;
  document.getElementById("log-mode-errors").classList.toggle("active", mode === "errors");
  document.getElementById("log-mode-bus").classList.toggle("active", mode === "bus");
  document.getElementById("bus-filter-pills").style.display = mode === "bus" ? "inline-flex" : "none";
  document.getElementById("log-actions-errors").style.display = mode === "errors" ? "flex" : "none";
  document.getElementById("log-actions-bus").style.display = mode === "bus" ? "flex" : "none";
  renderActiveLogTable();
}

function setBusFrameFilter(filter, btn) {
  busFrameFilter = filter;
  selectedLogIndex = 0;
  document.querySelectorAll("#bus-filter-pills button").forEach((b) => b.classList.remove("active"));
  if (btn) btn.classList.add("active");
  renderActiveLogTable();
}

function selectLogRow(idx) {
  selectedLogIndex = idx;
  renderActiveLogTable();
}

function renderActiveLogTable() {
  const tbody = document.getElementById("logs-unified-tbody");
  const pane = document.getElementById("log-inspector-content");
  if (!tbody || !pane) return;
  const query = (document.getElementById("log-search")?.value || "").trim().toLowerCase();
  tbody.innerHTML = "";

  const errEntries = window.lastLogData?.entries || [];
  const busEntries = window.lastTraceData?.entries || [];
  document.getElementById("cnt-log-errors").textContent = String(errEntries.length);
  document.getElementById("cnt-log-frames").textContent = String(busEntries.length);

  if (logViewMode === "errors") {
    const filtered = errEntries.filter((e) => {
      if (!query) return true;
      const addrStr = e.address === 65535 ? "bus system" : `a${String(e.address & 63).padStart(2, "0")}`;
      return `${addrStr} e${e.code} ${e.title} ${e.source} ${e.detail}`.toLowerCase().includes(query);
    });
    if (filtered.length === 0) {
      tbody.innerHTML = '<tr><td colspan="4" class="subbar-copy">No matching error entries.</td></tr>';
      pane.innerHTML = '<div class="subbar-copy">Select an error entry to inspect its cause and recommended fix.</div>';
      return;
    }
    if (selectedLogIndex >= filtered.length) selectedLogIndex = 0;

    filtered.forEach((e, idx) => {
      const tr = document.createElement("tr");
      if (idx === selectedLogIndex) tr.className = "selected";
      tr.onclick = () => selectLogRow(idx);
      const sevClass = e.severity === "INFO" ? "ok" : e.severity === "WARN" ? "warn" : "err";
      const targetStr = e.address === 65535 ? "Bus" : fmtAddr(e.address & 63);
      tr.innerHTML = `
        <td class="mono">${formatTimestamp(e.epoch_ms, e.uptime_ms)}</td>
        <td class="mono"><strong>${targetStr}</strong></td>
        <td><strong>${esc(e.title)}</strong> <span class="mono" style="color:var(--ink3);font-size:11px">E${e.code}${e.count > 1 ? ` ×${e.count}` : ""}</span></td>
        <td style="text-align:right"><span class="badge ${sevClass}">${e.severity}</span></td>`;
      tbody.appendChild(tr);
    });

    const sel = filtered[selectedLogIndex];
    const sevClass = sel.severity === "INFO" ? "ok" : sel.severity === "WARN" ? "warn" : "err";
    const isLamp = sel.address !== 65535;
    const targetStr = isLamp ? fmtAddr(sel.address & 63) : "Bus / System";
    pane.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px">
        <div>
          <strong style="font-size:14px">${esc(sel.title)}</strong>
          <div class="btn-row" style="margin-top:6px">
            <span class="badge ${sevClass}">${sel.severity}</span>
            <span class="badge">E${sel.code}</span>
            <span class="badge">${esc(sel.source)} · ×${sel.count}</span>
          </div>
        </div>
        ${isLamp ? `<button type="button" class="sch-btn primary" onclick="jumpToDeviceFromLog('${targetStr}')">Open ${targetStr} →</button>` : ""}
      </div>
      <div>
        <div class="info-pair"><span>Target</span><strong class="mono">${targetStr}</strong></div>
        <div class="info-pair"><span>Timestamp</span><strong class="mono">${formatTimestamp(sel.epoch_ms, sel.uptime_ms)}</strong></div>
        <div class="info-pair"><span>Detail</span><strong class="mono">${esc(sel.detail || "-")}</strong></div>
      </div>
      <div class="ctrl-block">
        <span style="font-size:11px;font-weight:600;color:var(--ink2)">What happened</span>
        <p style="font-size:12.5px">${esc(sel.description || sel.detail)}</p>
      </div>
      <div class="ctrl-block">
        <span style="font-size:11px;font-weight:600;color:var(--ink2)">Recommended fix</span>
        <p style="font-size:12.5px">${esc(sel.remedy || "Inspect wiring and ballast status.")}</p>
      </div>`;
    return;
  }

  const filtered = busEntries.filter((e) => {
    const isSensor = e.bits === 24 || (e.target && (e.target.startsWith("D") || e.target.startsWith("DEV")));
    const isErr = e.status !== "OK";
    if (busFrameFilter === "lamps" && isSensor) return false;
    if (busFrameFilter === "sensors" && !isSensor) return false;
    if (busFrameFilter === "err" && !isErr) return false;
    if (query) {
      const hay = `${e.target} ${e.mnemonic} ${e.detail} ${e.status}`.toLowerCase();
      if (!hay.includes(query)) return false;
    }
    return true;
  });

  if (filtered.length === 0) {
    tbody.innerHTML = '<tr><td colspan="4" class="subbar-copy">No matching DALI bus frames recorded.</td></tr>';
    pane.innerHTML = '<div class="subbar-copy">Select a bus frame to inspect decoded fields and raw hex.</div>';
    return;
  }
  if (selectedLogIndex >= filtered.length) selectedLogIndex = 0;

  filtered.forEach((e, idx) => {
    const tr = document.createElement("tr");
    if (idx === selectedLogIndex) tr.className = "selected";
    tr.onclick = () => selectLogRow(idx);
    const stClass = e.status === "OK" ? "ok" : e.status === "TIMEOUT" ? "warn" : "err";
    const plainTitle = MNEMONIC_PLAIN[e.mnemonic] || e.mnemonic;
    tr.innerHTML = `
      <td class="mono">${formatTimestamp(e.epoch_ms, e.uptime_ms)}</td>
      <td class="mono"><strong>${esc(e.target)}</strong></td>
      <td><strong>${esc(plainTitle)}</strong> <span class="mono" style="color:var(--ink2);font-size:11px">${esc(e.detail)}</span></td>
      <td style="text-align:right"><span class="badge ${stClass}">${esc(e.status)}</span></td>`;
    tbody.appendChild(tr);
  });

  const sel = filtered[selectedLogIndex];
  const byteCount = sel.bits === 24 ? 3 : 2;
  const rawNum = Number(sel.frame) >>> 0;
  const rawBytes = [];
  const binBytes = [];
  for (let i = byteCount - 1; i >= 0; i--) {
    const bv = (rawNum >>> (i * 8)) & 0xff;
    rawBytes.push("0x" + bv.toString(16).toUpperCase().padStart(2, "0"));
    binBytes.push(bv.toString(2).padStart(8, "0"));
  }
  const rawHex = "0x" + rawNum.toString(16).toUpperCase().padStart(byteCount * 2, "0");
  const wireBytesStr = rawBytes.join(" ");
  const wireBinStr = binBytes.join(" ");
  const replyHex = sel.has_reply
    ? `0x${Number(sel.reply || 0).toString(16).toUpperCase().padStart(2, "0")} (${Number(sel.reply || 0).toString(2).padStart(8, "0")})`
    : "None";
  const stClass = sel.status === "OK" ? "ok" : sel.status === "TIMEOUT" ? "warn" : "err";
  const isSensorFrame = sel.bits === 24 || (sel.target && (sel.target.startsWith("D") || sel.target.startsWith("DEV")));

  let etsHtml = "";
  if (isSensorFrame && sel.target && sel.target.includes("/I")) {
    const [devPart, instPart] = sel.target.split("/I");
    const devNum = parseInt(devPart.replace(/\D+/g, ""), 10) || 0;
    const instNum = parseInt(instPart, 10) || 0;
    etsHtml = `
      <div class="ctrl-block">
        <span style="font-size:11px;font-weight:600;color:var(--ink2)">ETS input channel mapping</span>
        <div class="info-pair"><span>Device address</span><strong class="mono">${devNum} (${fmtDev(devNum)})</strong></div>
        <div class="info-pair"><span>Instance number</span><strong class="mono">${instNum} (I${String(instNum).padStart(2, "0")})</strong></div>
      </div>`;
  }

  const jumpTarget =
    sel.target && sel.target.startsWith("A")
      ? sel.target.slice(0, 3)
      : isSensorFrame && sel.target
        ? fmtDev(parseInt(sel.target.replace(/\D+/g, ""), 10) || 0)
        : "";

  pane.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px">
      <div>
        <strong style="font-size:14px">Frame #${sel.seq} - ${esc(MNEMONIC_PLAIN[sel.mnemonic] || sel.mnemonic)}</strong>
        <div class="btn-row" style="margin-top:6px">
          <span class="badge ${stClass}">${esc(sel.status)}</span>
          <span class="badge">${sel.bits}-bit forward</span>
          ${sel.send_twice ? '<span class="badge warn">send-twice</span>' : ""}
          <span class="badge">${rawHex}</span>
        </div>
      </div>
      ${jumpTarget ? `<button type="button" class="sch-btn primary" onclick="jumpToDeviceFromLog('${jumpTarget}')">Open ${jumpTarget} →</button>` : ""}
    </div>
    <div>
      <div class="info-pair"><span>Target</span><strong class="mono">${esc(sel.target)}</strong></div>
      <div class="info-pair"><span>Mnemonic</span><strong class="mono">${esc(sel.mnemonic)}</strong></div>
      <div class="info-pair"><span>Decoded payload</span><strong class="mono">${esc(sel.detail)}</strong></div>
      <div class="info-pair"><span>Wire bytes (${sel.bits}-bit)</span><strong class="mono">${wireBytesStr}</strong></div>
      <div class="info-pair"><span>Wire binary</span><strong class="mono" style="font-size:11px">${wireBinStr}</strong></div>
      <div class="info-pair"><span>Backward reply (8-bit)</span><strong class="mono">${replyHex}</strong></div>
      <div class="info-pair"><span>Timestamp</span><strong class="mono">${formatTimestamp(sel.epoch_ms, sel.uptime_ms)}</strong></div>
    </div>
    <span class="ctrl-hint">DALI frames carry full payload in 16 bits (IEC 62386-102 gear) or 24 bits (IEC 62386-103 control device), plus an optional 8-bit backward reply.</span>
    ${etsHtml}`;
}

async function loadDebugTrace() {
  try {
    const res = await fetch("/api/debug");
    const d = await res.json();
    (d.entries || []).forEach((e) => {
      if (e && e.seq != null) browserTraceMap.set(e.seq, e);
    });
    if (browserTraceMap.size > BROWSER_TRACE_MAX) {
      const sortedKeys = Array.from(browserTraceMap.keys()).sort((a, b) => a - b);
      for (let i = 0; i < sortedKeys.length - BROWSER_TRACE_MAX; i++) {
        browserTraceMap.delete(sortedKeys[i]);
      }
    }
    const merged = Array.from(browserTraceMap.values()).sort((a, b) => b.seq - a.seq);
    d.entries = merged;
    window.lastTraceData = d;

    const autoEl = document.getElementById("dbg-autotrigger");
    if (autoEl) autoEl.checked = !!d.auto_trigger;
    const toggleBtn = document.getElementById("btn-trace-toggle");
    if (toggleBtn) {
      const cap = d.capacity || 1024;
      const hwBuf = d.buffered ?? 0;
      toggleBtn.className = "sch-btn" + (d.active ? " primary" : "");
      toggleBtn.textContent = d.active ? `Pause (${hwBuf}/${cap})` : `Record (${hwBuf}/${cap})`;
    }
    renderActiveLogTable();
  } catch (_) {}
}

function toggleDebugRecording() {
  const isRecording = Boolean(window.lastTraceData?.active);
  controlDebug(isRecording ? "stop" : "start");
}

async function controlDebug(action) {
  if (action === "clear") browserTraceMap.clear();
  const autoTrig = document.getElementById("dbg-autotrigger")?.checked ?? true;
  await fetch("/api/debug", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action, auto_trigger: autoTrig }),
  });
  await loadDebugTrace();
}

async function loadErrorLogs() {
  try {
    const res = await fetch("/api/logs");
    window.lastLogData = await res.json();
    renderActiveLogTable();
  } catch (_) {}
}

async function clearErrorLogs() {
  if (!confirm("Clear all recorded error entries from the gateway log?")) return;
  await fetch("/api/logs/clear", { method: "POST" });
  await loadErrorLogs();
}

function exportJson(filename, obj) {
  const blob = new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
}

/* ==================== OTA & REBOOT ==================== */
function onOtaDragOver(ev, el) {
  ev.preventDefault();
  el.classList.add("dragover");
}

function onOtaDragLeave(el) {
  el.classList.remove("dragover");
}

function onOtaDrop(ev, target) {
  ev.preventDefault();
  const dropEl = document.getElementById("drop-" + target);
  if (dropEl) dropEl.classList.remove("dragover");
  const files = ev.dataTransfer?.files;
  if (!files || files.length === 0) return;
  const fileInput = document.getElementById("file-" + target);
  if (fileInput) {
    fileInput.files = files;
    uploadOta(target);
  }
}

function uploadOta(target) {
  const fileInput = document.getElementById("file-" + target);
  const progWrap = document.getElementById("wrap-prog-" + target);
  const prog = document.getElementById("prog-" + target);
  const status = document.getElementById("status-" + target);
  if (!fileInput?.files || fileInput.files.length === 0) return;

  const file = fileInput.files[0];
  if (progWrap) progWrap.style.display = "block";
  status.textContent = `Uploading ${file.name} (${Math.round(file.size / 1024)} KB)…`;
  prog.style.width = "0%";

  const xhr = new XMLHttpRequest();
  xhr.open("POST", `/api/ota/${target}`, true);
  xhr.upload.onprogress = (ev) => {
    if (ev.lengthComputable) prog.style.width = Math.round((ev.loaded * 100) / ev.total) + "%";
  };
  xhr.onload = () => {
    if (xhr.status === 200) {
      prog.style.width = "100%";
      status.textContent = "Firmware updated. Gateway is restarting…";
      setTimeout(() => location.reload(), 3000);
    } else {
      status.textContent = `Update failed (${xhr.status}): ${xhr.responseText}`;
    }
  };
  xhr.onerror = () => {
    status.textContent = "Upload connection interrupted.";
  };
  xhr.send(file);
}

async function rebootDevice() {
  if (!confirm("Restart the gateway now? Saved settings and lamp states will be preserved.")) return;
  await fetch("/api/reboot", { method: "POST" });
  showToast("Restarting gateway…");
}

document.addEventListener("DOMContentLoaded", () => {
  initUi();
  connectLive();
});
