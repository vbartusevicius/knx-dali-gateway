"""Pure Copper-Extracted End-to-End `ngspice` Simulation Gate (`libngspice` via `ctypes`).

Operates with ZERO imports from `hardware/circuits/` or any schematic generator:
1. Loads the final routed `.kicad_pcb` boards (`pcbnew`), asserts
   `GetConnectivity().GetUnconnectedCount(False) == 0`, and reconstructs every
   electrical node purely via geometric Union-Find (`STRtree`) over physical
   pads, tracks, vias and filled copper zones—including distributed copper trace
   `R`/`C` parasitics.
2. Reads all component values and MPNs strictly from the exported production BOM
   CSVs (`hardware/releases/<variant>/<board>/<board>_bom.csv`).
3. Stitches mated multi-PCB assemblies: board-to-board headers (`v2` `main` <->
   `interface`) strictly by 3D `(X, Y)` mating pad coordinates (`<= 0.05 mm`),
   and FFC/cable interconnects (`main` <-> `ui`) by physical pin rank.
4. Drives `libngspice.so.0` via `ctypes` across `.op`, `.dc`, `.ac`, `.noise`
   (`setplot noise1` / `noise2`) and `.tran` to verify input reverse-polarity
   and surge clamping, SCT2400 buck UVLO & regulation, 5 V priority mux
   handover & LM66100 USB reverse-blocking, power/ADC filter stability & noise,
   DALI internal supply current limiting & CTRL shut-off, DALI TX 250 mA low
   level + 1.3 ms bootstrap hold + fault clamp, DALI RX 6.5 V / 9.5 V zener
   thresholds, UI button ADC ladder states and 5 V WS2812B level shifting.
"""

from __future__ import annotations

import ast
import csv
import ctypes
import itertools
import json
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import pcbnew
import pytest
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree

REPO = Path(__file__).resolve().parents[2]
VARIANT = os.environ.get("HARDWARE_VARIANT", "v3")
LAYOUT_ROOT = REPO / "hardware/layout" / VARIANT
RELEASE_ROOT = REPO / "hardware/releases" / VARIANT
BOARDS = tuple(sorted(p.name for p in LAYOUT_ROOT.iterdir() if (p / f"{p.name}.kicad_pcb").exists()))


# ---------------------------------------------------------------------------
# 1. `libngspice.so.0` ctypes wrapper (singleton per process)
# ---------------------------------------------------------------------------

class NgComplex(ctypes.Structure):
    _fields_ = [("cx_real", ctypes.c_double), ("cx_imag", ctypes.c_double)]


class VectorInfo(ctypes.Structure):
    _fields_ = [
        ("v_name", ctypes.c_char_p),
        ("v_type", ctypes.c_int),
        ("v_flags", ctypes.c_short),
        ("v_realdata", ctypes.POINTER(ctypes.c_double)),
        ("v_compdata", ctypes.POINTER(NgComplex)),
        ("v_length", ctypes.c_int),
    ]


SEND_CHAR = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p)
SEND_STAT = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p)
CONTROLLED_EXIT = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.c_bool, ctypes.c_bool, ctypes.c_int, ctypes.c_void_p)


class NgSpiceRunner:
    def __init__(self) -> None:
        self.logs: list[str] = []
        self.errors: list[str] = []

        @SEND_CHAR
        def _on_char(msg, _ident, _user):
            if msg:
                text = msg.decode("utf-8", errors="replace")
                self.logs.append(text)
                if text.startswith("stderr Error:") and "no such vector" not in text.lower():
                    self.errors.append(text)
            return 0

        @SEND_STAT
        def _on_stat(_msg, _ident, _user):
            return 0

        @CONTROLLED_EXIT
        def _on_exit(status, _imm, _quit, _ident, _user):
            return status

        self._cb_char = _on_char
        self._cb_stat = _on_stat
        self._cb_exit = _on_exit
        self.lib = ctypes.CDLL("libngspice.so.0")
        self.lib.ngSpice_Init.argtypes = [
            SEND_CHAR, SEND_STAT, CONTROLLED_EXIT,
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ]
        self.lib.ngSpice_Init.restype = ctypes.c_int
        self.lib.ngSpice_Circ.argtypes = [ctypes.POINTER(ctypes.c_char_p)]
        self.lib.ngSpice_Circ.restype = ctypes.c_int
        self.lib.ngSpice_Command.argtypes = [ctypes.c_char_p]
        self.lib.ngSpice_Command.restype = ctypes.c_int
        self.lib.ngGet_Vec_Info.argtypes = [ctypes.c_char_p]
        self.lib.ngGet_Vec_Info.restype = ctypes.POINTER(VectorInfo)
        self.lib.ngSpice_Init(self._cb_char, self._cb_stat, self._cb_exit, None, None, None, None)

    def run_deck(self, deck: str) -> None:
        self.cmd("destroy all")
        self.cmd("remcirc")
        self.logs.clear()
        self.errors.clear()
        encoded = [line.encode("utf-8") for line in deck.splitlines() if line.strip()]
        arr = (ctypes.c_char_p * (len(encoded) + 1))(*encoded, None)
        rc = self.lib.ngSpice_Circ(arr)
        assert rc == 0, f"ngSpice_Circ failed (rc={rc}): {self.logs[-15:]}"
        rc = self.lib.ngSpice_Command(b"run")
        aborted = [l for l in self.logs if "simulation(s) aborted" in l.lower() or "singular matrix" in l.lower()]
        assert rc == 0 and not aborted, "ngspice run failed:\n" + "\n".join(self.logs[-25:])

    def cmd(self, command: str) -> None:
        self.lib.ngSpice_Command(command.encode("utf-8"))

    def vec(self, name: str) -> list[float]:
        ptr = self.lib.ngGet_Vec_Info(name.encode("utf-8"))
        assert ptr, f"ngspice vector {name!r} not found; recent logs: {self.logs[-10:]}"
        vi = ptr.contents
        if vi.v_realdata:
            return [float(vi.v_realdata[i]) for i in range(vi.v_length)]
        if vi.v_compdata:
            return [math.hypot(vi.v_compdata[i].cx_real, vi.v_compdata[i].cx_imag) for i in range(vi.v_length)]
        return []

    def cvec(self, name: str) -> list[complex]:
        ptr = self.lib.ngGet_Vec_Info(name.encode("utf-8"))
        assert ptr, f"ngspice complex vector {name!r} not found; recent logs: {self.logs[-10:]}"
        vi = ptr.contents
        if vi.v_compdata:
            return [complex(vi.v_compdata[i].cx_real, vi.v_compdata[i].cx_imag) for i in range(vi.v_length)]
        return [complex(vi.v_realdata[i], 0.0) for i in range(vi.v_length)]


_NGSPICE: NgSpiceRunner | None = None


def ngspice() -> NgSpiceRunner:
    global _NGSPICE
    if _NGSPICE is None:
        _NGSPICE = NgSpiceRunner()
    return _NGSPICE


# ---------------------------------------------------------------------------
# 2. Pure copper Union-Find + BOM parser + 3D B2B stitching (zero generator imports)
# ---------------------------------------------------------------------------

class UnionFind:
    def __init__(self) -> None:
        self.parent: dict[int, int] = {}

    def add(self, x: int) -> None:
        self.parent.setdefault(x, x)

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.parent[rb] = ra
            else:
                self.parent[ra] = rb


def poly_set_to_shapely(pset: pcbnew.SHAPE_POLY_SET) -> list[Polygon]:
    mm = pcbnew.ToMM
    out: list[Polygon] = []
    for i in range(pset.OutlineCount()):
        ext = pset.Outline(i)
        if ext.PointCount() < 3:
            continue
        shell = [(mm(ext.CPoint(k).x), -mm(ext.CPoint(k).y)) for k in range(ext.PointCount())]
        holes = []
        for h in range(pset.HoleCount(i)):
            ring = pset.Hole(i, h)
            if ring.PointCount() >= 3:
                holes.append([(mm(ring.CPoint(k).x), -mm(ring.CPoint(k).y)) for k in range(ring.PointCount())])
        p = Polygon(shell, holes)
        if not p.is_valid:
            p = p.buffer(0)
        if not p.is_empty:
            if p.geom_type == "Polygon":
                out.append(p)
            else:
                out.extend(g for g in p.geoms if g.geom_type == "Polygon")
    return out


def item_copper_poly(item, layer: int):
    pset = pcbnew.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(pset, layer, 0, pcbnew.FromMM(0.015), pcbnew.ERROR_INSIDE)
    polys = poly_set_to_shapely(pset)
    return unary_union(polys).buffer(0.002) if polys else None


def parse_bom(board: str) -> dict[str, dict[str, str]]:
    by_ref: dict[str, dict[str, str]] = {}
    with open(RELEASE_ROOT / board / f"{board}_bom.csv", newline="") as f:
        for row in csv.DictReader(f):
            for ref in (r.strip() for r in row["Designator"].split(",") if r.strip()):
                by_ref[ref] = {
                    "value": row["Value"].strip(),
                    "footprint": row["Footprint"].strip(),
                    "mpn": row["Manufacturer Part Number"].strip(),
                    "lcsc": row["LCSC Part #"].strip(),
                    "mount": row["Mount"].strip(),
                }
    return by_ref


SI_MULT = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "k": 1e3, "M": 1e6, "G": 1e9, "": 1.0}


def parse_si_value(val_str: str) -> float:
    tok = val_str.split()[0].strip()
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([pnuµmkMGR]?)(\d*)\s*[ΩFH]?", tok)
    assert m, f"cannot parse BOM passive value {val_str!r}"
    whole, pfx, frac = m.groups()
    unit = "" if pfx == "R" else pfx
    return float(f"{whole}.{frac}" if frac else whole) * SI_MULT[unit]


@dataclass
class BoardExtraction:
    name: str
    bom: dict[str, dict[str, str]]
    pad_node: dict[tuple[str, str], int]
    pad_xy: dict[tuple[str, str], tuple[float, float]]
    node_squares: dict[int, float] = field(default_factory=dict)
    node_length_mm: dict[int, float] = field(default_factory=dict)
    kicad_pad_nets: dict[tuple[str, str], str] = field(default_factory=dict)


def extract_board_copper(board_name: str) -> BoardExtraction:
    pcb = pcbnew.LoadBoard(str(LAYOUT_ROOT / board_name / f"{board_name}.kicad_pcb"))
    pcbnew.ZONE_FILLER(pcb).Fill(pcb.Zones())
    pcb.BuildConnectivity()
    unconn = pcb.GetConnectivity().GetUnconnectedCount(False)
    assert unconn == 0, f"{board_name}: {unconn} unconnected items in KiCad connectivity"

    bom = parse_bom(board_name)
    cu_layers = list(pcb.GetEnabledLayers().CuStack())
    outer_layers = {cu_layers[0], cu_layers[-1]}

    uf = UnionFind()
    next_id = 0

    def alloc_id() -> int:
        nonlocal next_id
        cid = next_id
        next_id += 1
        uf.add(cid)
        return cid

    layer_shapes: dict[int, list[tuple[int, object]]] = {l: [] for l in cu_layers}
    pad_ids: dict[tuple[str, str], list[int]] = {}
    pad_pts: dict[tuple[str, str], list[tuple[float, float]]] = {}
    kicad_pad_nets: dict[tuple[str, str], str] = {}
    track_metrics: list[tuple[int, float, float]] = []  # (item_id, squares, length_mm)

    for fp in pcb.Footprints():
        ref = fp.GetReference()
        for pad in fp.Pads():
            num = pad.GetNumber()
            if not num:
                continue
            on_cu = [l for l in cu_layers if pad.IsOnLayer(l)]
            if not on_cu:
                continue
            pid = alloc_id()
            pad_ids.setdefault((ref, num), []).append(pid)
            pad_pts.setdefault((ref, num), []).append(
                (pcbnew.ToMM(pad.GetPosition().x), -pcbnew.ToMM(pad.GetPosition().y))
            )
            if pad.GetNetname():
                kicad_pad_nets[(ref, num)] = pad.GetNetname()
            for l in on_cu:
                shp = item_copper_poly(pad, l)
                if shp is not None and not shp.is_empty:
                    layer_shapes[l].append((pid, shp))

    for trk in pcb.GetTracks():
        t_type = trk.Type()
        if t_type == pcbnew.PCB_VIA_T:
            vid = alloc_id()
            vx, vy = pcbnew.ToMM(trk.GetPosition().x), -pcbnew.ToMM(trk.GetPosition().y)
            for l in cu_layers:
                if trk.IsOnLayer(l):
                    r = pcbnew.ToMM(trk.GetWidth(l)) / 2.0 + 0.002
                    layer_shapes[l].append((vid, Point(vx, vy).buffer(r, quad_segs=8)))
        elif t_type in (pcbnew.PCB_TRACE_T, pcbnew.PCB_ARC_T):
            l = trk.GetLayer()
            if l not in layer_shapes:
                continue
            tid = alloc_id()
            shp = item_copper_poly(trk, l)
            if shp is not None and not shp.is_empty:
                layer_shapes[l].append((tid, shp))
            length_mm = pcbnew.ToMM(trk.GetLength())
            width_mm = max(0.05, pcbnew.ToMM(trk.GetWidth()))
            sheet_factor = 1.0 if l in outer_layers else 2.0  # 1 oz outer (0.5 mOhm/sq), 0.5 oz inner (1.0 mOhm/sq)
            track_metrics.append((tid, sheet_factor * (length_mm / width_mm), length_mm))

    for i in range(pcb.GetAreaCount()):
        zone = pcb.GetArea(i)
        if zone.GetIsRuleArea():
            continue
        for l in cu_layers:
            if not zone.IsOnLayer(l):
                continue
            for island in poly_set_to_shapely(zone.GetFilledPolysList(l)):
                zid = alloc_id()
                layer_shapes[l].append((zid, island.buffer(0.002)))

    # Spatial Union-Find per copper layer
    for l, items in layer_shapes.items():
        if len(items) < 2:
            continue
        ids = [it[0] for it in items]
        geoms = [it[1] for it in items]
        tree = STRtree(geoms)
        pairs = tree.query(geoms, predicate="intersects")
        for idx_a, idx_b in zip(pairs[0], pairs[1]):
            if idx_a < idx_b:
                uf.union(ids[int(idx_a)], ids[int(idx_b)])

    pad_node: dict[tuple[str, str], int] = {}
    pad_xy: dict[tuple[str, str], tuple[float, float]] = {}
    for key, pids in pad_ids.items():
        roots = {uf.find(pid) for pid in pids}
        # Connected duplicate-number pads on a routed board must be united by real copper
        if key in kicad_pad_nets:
            assert len(roots) == 1, f"{board_name}:{key} duplicate pads not united by copper: {roots}"
        root = min(roots)
        for r in roots:
            uf.union(root, r)
        pad_node[key] = uf.find(root)
        pts = pad_pts[key]
        pad_xy[key] = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))

    node_squares: dict[int, float] = {}
    node_length_mm: dict[int, float] = {}
    for tid, sq, l_mm in track_metrics:
        r = uf.find(tid)
        node_squares[r] = node_squares.get(r, 0.0) + sq
        node_length_mm[r] = node_length_mm.get(r, 0.0) + l_mm

    return BoardExtraction(
        name=board_name,
        bom=bom,
        pad_node={k: uf.find(v) for k, v in pad_node.items()},
        pad_xy=pad_xy,
        node_squares=node_squares,
        node_length_mm=node_length_mm,
        kicad_pad_nets=kicad_pad_nets,
    )


@dataclass
class StitchedSystem:
    boards: dict[str, BoardExtraction]
    global_pad_node: dict[tuple[str, str, str], str]
    trace_r_ohm: dict[str, float]
    trace_c_f: dict[str, float]
    b2b_matched_pairs: list[tuple[tuple[str, str, str], tuple[str, str, str], float]]
    cable_links: list[tuple[str, str]]
    gnd_node: str
    gnda_node: str
    gndd_node: str


def build_stitched_system() -> StitchedSystem:
    extracted = {b: extract_board_copper(b) for b in BOARDS}

    # Global Union-Find over (board, cluster_id) for rigid board-to-board headers
    g_uf = UnionFind()
    key_to_gid: dict[tuple[str, int], int] = {}

    def gid_of(board: str, cid: int) -> int:
        k = (board, cid)
        if k not in key_to_gid:
            nid = len(key_to_gid)
            key_to_gid[k] = nid
            g_uf.add(nid)
        return key_to_gid[k]

    for b, ext in extracted.items():
        for cid in set(ext.pad_node.values()):
            gid_of(b, cid)

    # 1. Rigid 3D (X, Y) mating pad stitching for stacked PCBs (`v2`: `main` <-> `interface`)
    b2b_matched: list[tuple[tuple[str, str, str], tuple[str, str, str], float]] = []
    if "interface" in extracted:
        main_ext = extracted["main"]
        intf_ext = extracted["interface"]
        sockets = [r for r, info in main_ext.bom.items() if info["footprint"].startswith("PinSocket_1x")]
        headers = [r for r, info in intf_ext.bom.items() if info["footprint"].startswith("PinHeader_1x")]
        assert sockets and len(sockets) == len(headers)

        def pads_of_ref(ext: BoardExtraction, ref: str) -> dict[str, tuple[float, float]]:
            return {num: xy for (r, num), xy in ext.pad_xy.items() if r == ref}

        # Derive unique rigid 2D board translation (dx, dy) from the 4-pin connector centroid,
        # then require EVERY pad across ALL board-to-board connectors to match strictly by (X, Y) <= 0.05 mm!
        s0 = max(sockets, key=lambda r: len(pads_of_ref(main_ext, r)))
        h0 = max(headers, key=lambda r: len(pads_of_ref(intf_ext, r)))
        sp0, hp0 = pads_of_ref(main_ext, s0), pads_of_ref(intf_ext, h0)
        dx = sum(v[0] for v in sp0.values()) / len(sp0) - sum(v[0] for v in hp0.values()) / len(hp0)
        dy = sum(v[1] for v in sp0.values()) / len(sp0) - sum(v[1] for v in hp0.values()) / len(hp0)

        all_spads = [(r, num, xy) for r in sockets for num, xy in pads_of_ref(main_ext, r).items()]
        all_hpads = [(r, num, (xy[0] + dx, xy[1] + dy)) for r in headers for num, xy in pads_of_ref(intf_ext, r).items()]
        assert len(all_spads) == len(all_hpads) >= 7

        used_h: set[int] = set()
        for sr, snum, (sx, sy) in all_spads:
            dists = [(idx, math.hypot(sx - hx, sy - hy)) for idx, (_, _, (hx, hy)) in enumerate(all_hpads)]
            best_idx, best_d = min(dists, key=lambda item: item[1])
            assert best_d <= 0.05 and best_idx not in used_h, (
                f"3D B2B pad mismatch for main:{sr}.{snum} at ({sx:.2f}, {sy:.2f}): min dist {best_d:.3f} mm"
            )
            used_h.add(best_idx)
            hr, hnum, _ = all_hpads[best_idx]
            g_uf.union(gid_of("main", main_ext.pad_node[(sr, snum)]),
                       gid_of("interface", intf_ext.pad_node[(hr, hnum)]))
            b2b_matched.append((("main", sr, snum), ("interface", hr, hnum), best_d))

    # Map global clusters to SPICE node names (`0` = SELV-KNX GND on main:J1 pin 2)
    gnd_root = g_uf.find(gid_of("main", extracted["main"].pad_node[("J1", "2")]))
    if VARIANT == "v2":
        gnda_root = g_uf.find(gid_of("main", extracted["main"].pad_node[("J2", "2")]))
        gndd_root = g_uf.find(gid_of("main", extracted["main"].pad_node[("JP1", "3")]))
    else:
        # v3: SYS GND is J3 pin 4 (pin order mirrored 2026-12-26:
        # 1=DA2 2=DA1 3=NC 4=0V 5=+24V); DALI GND is the bridge return.
        gnda_root = g_uf.find(gid_of("main", extracted["main"].pad_node[("J3", "4")]))
        bridge = next(r for r, i in extracted["main"].bom.items() if i["mpn"] == "DF06S-T")
        gndd_root = g_uf.find(gid_of("main", extracted["main"].pad_node[(bridge, "2")]))

    def spice_name(root_gid: int) -> str:
        if root_gid == gnd_root:
            return "0"
        if root_gid == gnda_root:
            return "n_gnda"
        if root_gid == gndd_root:
            return "n_gndd"
        return f"n_{root_gid}"

    global_pad_node: dict[tuple[str, str, str], str] = {}
    for b, ext in extracted.items():
        for (ref, num), cid in ext.pad_node.items():
            global_pad_node[(b, ref, num)] = spice_name(g_uf.find(gid_of(b, cid)))

    trace_r_ohm: dict[str, float] = {}
    trace_c_f: dict[str, float] = {}
    for b, ext in extracted.items():
        for cid, sq in ext.node_squares.items():
            sn = spice_name(g_uf.find(gid_of(b, cid)))
            trace_r_ohm[sn] = trace_r_ohm.get(sn, 0.0) + 0.0005 * sq
        for cid, l_mm in ext.node_length_mm.items():
            sn = spice_name(g_uf.find(gid_of(b, cid)))
            trace_c_f[sn] = trace_c_f.get(sn, 0.0) + 0.08e-12 * l_mm

    # 2. Cable / FFC link between `main:J4` and `ui:J1` (50 mOhm + 3 pF per conductor)
    cable_links: list[tuple[str, str]] = []
    main_j4_pins = sorted(
        int(num) for (r, num) in extracted["main"].pad_node if r == "J4" and num.isdigit() and int(num) <= 10 and
        not (extracted["main"].bom["J4"]["mpn"] == "KH-FPC0.5-H1.2SMT-8P-QCHF" and int(num) > 8)
    )
    for pin_i in main_j4_pins:
        pstr = str(pin_i)
        na = global_pad_node[("main", "J4", pstr)]
        nb = global_pad_node[("ui", "J1", pstr)]
        cable_links.append((na, nb))

    return StitchedSystem(
        boards=extracted,
        global_pad_node=global_pad_node,
        trace_r_ohm=trace_r_ohm,
        trace_c_f=trace_c_f,
        b2b_matched_pairs=b2b_matched,
        cable_links=cable_links,
        gnd_node="0",
        gnda_node="n_gnda",
        gndd_node="n_gndd",
    )


# ---------------------------------------------------------------------------
# 3. Smooth C^inf SPICE library + copper-extracted netlist emitter
# ---------------------------------------------------------------------------

SPICE_MODELS_AND_SUBCKTS = """\
.options rshunt=1e11 reltol=1e-3 abstol=1e-9 vntol=1e-6 itl1=400 itl4=100
.func stanh(x) {tanh(min(max(x, -10.0), 10.0))}
.func spos(x, w) {0.5 * ((x) + sqrt((x)*(x) + (w)*(w)))}
.model SW_TMR_INPUT SW(VT=17.0 VH=0.5 RON=0.08 ROFF=1e6)
.model SW_INPUT SW(VT=0.5 VH=0.1 RON=0.001 ROFF=1e9)

* Discrete semiconductor models
.model D_SS16 D(IS=50n N=1.04 RS=0.045 BV=60 IBV=100u CJO=110p)
.model D_B5819W D(IS=80n N=1.04 RS=0.055 BV=40 IBV=50u CJO=85p)
.model D_DF06S D(IS=2n N=1.75 RS=0.08 BV=600 CJO=25p)
.model D_Z5V6 D(IS=1p N=1.2 RS=1.5 BV=5.55 IBV=5m CJO=40p)
.model D_Z12V D(IS=1p N=1.2 RS=2.0 BV=11.9 IBV=5m CJO=25p)
.model D_TVS24 D(IS=10p N=1.2 RS=0.15 BV=26.7 IBV=1m CJO=300p)
.model D_TVS33 D(IS=10p N=1.2 RS=0.20 BV=36.7 IBV=1m CJO=250p)
.model D_TVS40_UNI D(IS=10p N=1.2 RS=0.15 BV=44.4 IBV=1m CJO=200p)
.model D_OPTO_LED D(IS=1e-16 N=1.65 RS=2.0 CJO=15p)
.model D_BODY D(IS=1e-12 N=1.1 RS=0.05 CJO=40p)

.model Q_BC847 NPN(IS=1.8e-14 BF=280 VAF=80 RB=30 RC=1.0 RE=0.4 CJE=11p CJC=4p TF=0.5n)
.model Q_BC857 PNP(IS=1.8e-14 BF=420 VAF=60 RB=30 RC=1.0 RE=0.4 CJE=12p CJC=5p TF=0.6n)
.model Q_MJD45H11 PNP(IS=2e-12 BF=90 VAF=60 RB=0.8 RC=0.05 RE=0.03 CJE=350p CJC=120p TF=8n)

.model M_IRLML0060 NMOS(LEVEL=1 VTO=1.75 KP=18 RD=0.045 RS=0.045 CBD=60p)
.model M_2N7002 NMOS(LEVEL=1 VTO=1.60 KP=0.6 RD=1.2 RS=0.5 CBD=10p)
.model M_AO3401A PMOS(LEVEL=1 VTO=-1.00 KP=22 RD=0.028 RS=0.028 CBD=90p)
.model M_AOD444 NMOS(LEVEL=1 VTO=1.80 KP=40 RD=0.012 RS=0.012 CBD=220p)

* v3 24 V input / flyback / limiter parts
.model D_SS36 D(IS=200n N=1.05 RS=0.030 BV=70 IBV=200u CJO=180p)
.model D_SS110 D(IS=1e-5 N=1.05 RS=0.05 BV=120 IBV=0.1m CJO=60p)
.model D_US1J D(IS=5n N=1.60 RS=0.10 BV=650 IBV=10u CJO=18p TT=75n)
.model D_1N4148W D(IS=2.5n N=1.75 RS=0.6 BV=110 IBV=10u CJO=2p TT=4n)
.model D_TVS22 D(IS=10p N=1.2 RS=0.20 BV=24.4 IBV=1m CJO=280p)

* AOS AOD444 60 V N-ch (TO-252): Rds(on) ~ 24 mOhm @ Vgs=10 V
.subckt SUB_AOD444 g s d
M1 d g s s M_AOD444 W=1 L=1
Dbody s d D_BODY
Cgs g s 900p
Cgd g d 120p
.ends

* TI ATL431 2.495 V shunt reference (1=K, 2=REF, 3=A): open-collector-like
* clamp — sinks hard once REF crosses 2.495 V, ~100 nA REF input.
* Knee: datasheet dynamic impedance |z_ka| <= 0.5 Ohm -> below REF=Vref the
* cathode draws only I_k(min) ~ 35 uA + leakage; a wide soft knee here leaks
* hundreds of uA of gate current through the 22k pull-up and pulls the
* limiter setpoint ~10% low (measured 149 mA vs 166 nominal). 8 mV knee +
* 20 A/V gain reproduces the sharp real clamp (REF settles within ~15 mV
* of 2.495 V -> I_lim 163-167 mA incl. the 1% R_s spread).
.subckt SUB_ATL431 k ref a
Rref ref a 25Meg
Rlk k a 25Meg
Bk k a I = {20.0 * spos(V(k,a) - 1.0, 0.05) * (0.5 * (1.0 + stanh((V(ref,a) - 2.495) / 0.008)))}
Ck k a 5n
.ends

* TI ISO7721DR dual digital isolator (1=VCC1,2=OUTA,3=INB,4=GND1,5=GND2,
* 6=OUTB,7=INA,8=VCC2): two buffered channels across the barrier.
.subckt SUB_ISO7721 vcc1 outa inb gnd1 gnd2 outb ina vcc2
Rin_a ina gnd1 1Meg
Rin_b inb gnd1 1Meg
Rvcc1 vcc1 gnd1 200k
Rvcc2 vcc2 gnd2 200k
Bouta outa_i gnd1 V = {V(vcc1,gnd1) * 0.5 * (1.0 + stanh((V(inb,gnd1) - 1.05) / 0.25))}
Routa outa_i outa 60
Coa outa gnd1 2n
Boutb outb_i gnd2 V = {V(vcc2,gnd2) * 0.5 * (1.0 + stanh((V(ina,gnd1) - 1.05) / 0.25))}
Routb outb_i outb 60
Cob outb gnd2 2n
.ends

* TI LM5180 PSR flyback controller (1=SW,2=FB,3=VIN,4=EN/UVLO,5=SS,6=TC,
* 7=RSET,8=GND,9=EP): quiescent + termination only; energy transfer is in
* the TA7788 behavioural transformer driven by the same EN node.
.subckt SUB_LM5180 sw fb vin en ss tc rset gg
Rin vin gg 180k
Ren en gg 1Meg
Rfb fb gg 1Meg
Rsw sw vin 8Meg
Rss ss gg 1Meg
Rtc tc gg 1Meg
Rrs rset gg 1Meg
.ends

* Coilcraft TA7788-ALD flyback transformer + LM5180 closed-loop behaviour
* (Doc1320: pri 2-3, sec1 8-6, sec2 7-5). The PSR loop regulates the
* rectified secondary to ~17.1 V behind ~6 ohm of droop+diode impedance
* (hardware/tests/spice/flyback_behav.cir), enabled by EN (SYS domain) and
* UVLO on the primary rail; input power is drawn at ~82% efficiency.
.subckt SUB_TA7788 p2 p3 s8 s6 s7 s5 en sysgnd
Rleak_p p2 p3 1G
Rleak_s1 s8 s6 1G
Rleak_s2 s7 s5 1G
Ciso_p_s p2 s8 8p
* LM5180 SS pin soft-start: small ramp on the enable sense so the feed
* does not slam on at a discontinuity; τ=47k*4n7 ~0.22 ms keeps the
* ms-scale DALI-bit test windows fully covered.
R_ss en enf 47k
C_ss enf sysgnd 4.7n
* Power-bounded current feed (not an ideal voltage source): delivers up to
* ~4.5 W / 0.55 A while the winding voltage sits below the 17.2 V PSR
* setpoint; folds to ~0 beyond it. Bound from LM5180 ISW-PEAK max 1.73 A
* through ~10 uH @ ~350 kHz (SNVSB06D): P ~ 0.5*L*I^2*f*eta ~ 4.3 W; the
* 166 mA limiter clamp needs >= ~2.6 W at a 15-16 V winding. An ideal
* B-voltage source goes numerically unstable (negative-resistance droop)
* against a shorted bus.
B_sec s8 s_int I = {min(0.55, 4.5 / spos(V(s6,s8) - 4.0, 0.5)) *
+  0.5 * (1.0 - stanh((V(s6,s8) - 17.2) / 0.15)) *
+  0.5 * (1.0 + stanh((V(enf,sysgnd) - 1.4) / 0.20)) *
+  0.5 * (1.0 + stanh((V(p2,sysgnd) - 8.0) / 1.5))}
V_sen s_int s6 DC 0
B_pin p2 p3 I = {min(abs(I(V_sen)), 0.5) * max(V(s6,s8), 0.5) / (0.82 * max(V(p2,sysgnd), 6.0)) *
+  0.5 * (1.0 + stanh((V(enf,sysgnd) - 1.4) / 0.20))}
.ends

* Bidirectional TVS SMAJ40CA
.subckt SUB_SMAJ40CA p1 p2
D1 p1 mid D_TVS40_UNI
D2 p2 mid D_TVS40_UNI
Rleak p1 p2 100Meg
.ends

* Bridge rectifier DF06S-T (1=+, 2=-, 3=~, 4=~)
.subckt SUB_DF06S pos neg ac1 ac2
Da1 ac1 pos D_DF06S
Da2 ac2 pos D_DF06S
Db1 neg ac1 D_DF06S
Db2 neg ac2 D_DF06S
.ends

* NMOS with explicit S->D body diode + realistic Ciss/Crss
.subckt SUB_IRLML0060 g s d
M1 d g s s M_IRLML0060 W=1 L=1
Dbody s d D_BODY
Cgs g s 250p
Cgd g d 35p
.ends

.subckt SUB_2N7002 g s d
M1 d g s s M_2N7002 W=1 L=1
Dbody s d D_BODY
.ends

* PMOS AO3401A (1=G, 2=S, 3=D; body tied to S so body diode points D -> S!)
.subckt SUB_AO3401A g s d
M1 d g s s M_AO3401A W=1 L=1
Dbody d s D_BODY
Cgs g s 300p
Cgd g d 50p
.ends

* Toshiba TLP383 optocoupler (1=A, 2=NC, 3=K, 4=E, 5=NC, 6=C)
.subckt SUB_TLP383 a nc2 k e nc5 c
Dled a a_int D_OPTO_LED
* LED current sensed as V(a_int,k)/10 across a small series resistor — a 0 V
* sense source here caused ngspice "timestep too small" aborts in long trans.
Rled a_int k 10
Cled a_int k 500p
Rnc2 nc2 k 1G
Rnc5 nc5 e 1G
* p_in = I_led[A] expressed in volts via a CCCS into 1k (stiff B-voltage
* sources on p_in caused ngspice timestep collapse in long transients).
Bp_in e p_in I = {spos(V(a_int, k) / 10.0, 1e-6) * 1e-3}
Rpi p_in e 1k
Rp p_in p_flt 1k
Cp p_flt e 2n
Bic c e I = {1.6 * V(p_flt, e) * stanh(V(c, e) / 0.10)}
Rce c e 100Meg
.ends

* SCT2400 40V buck regulator (1=BST, 2=GND, 3=FB, 4=EN, 5=VIN, 6=SW)
* Dominant pole referenced to GND; drives real external L2 + Cout + FB divider
.subckt SUB_SCT2400 bst gg fb en vin sw
Ren en gg 480k
Rbst bst sw 100k
Rin_q vin gg 150k
* ea_raw = Vexpr in volts via a CCCS into 1k (a stiff B V-source on this node
* caused ngspice "timestep too small" aborts in long transients).
Bea gg ea_raw I = {0.5e-3 * spos(V(vin, gg), 0.1) * (1.0 + stanh(30.0 * (0.765 - V(fb, gg))))}
Rea ea_raw gg 1k
Rpole ea_raw ea_flt 1k
Cpole ea_flt gg 159n
Bsw sw_int gg V = {V(ea_flt, gg) * 0.5 * (1.0 + stanh((V(en, gg) - 1.21) / 0.12)) * 0.5 * (1.0 + stanh((V(vin, gg) - 4.3) / 0.8))}
Cswi sw_int gg 200p
Rsw sw_int sw 0.15
.ends

* RECOM REM3-2415S/A/CTRL (1=CTRL, 2=VIN_N, 14=VOUT_P, 16=VOUT_N, 22=VIN_P, 23=VIN_P2)
.subckt SUB_REM3_CTRL ctrl vin_n vout_p vout_n vin_p vin_p2
Rvp vin_p vin_p2 1m
Rctrl ctrl vin_n 100k
Rin vin_p vin_n 12k
Bon en_n vout_n V = {0.5 * (1.0 + stanh((V(vin_p, vin_n) - 17.0) / 0.5)) * 0.5 * (1.0 - stanh((V(ctrl, vin_n) - 1.70) / 0.15))}
Rflt en_n en_f 1k
Cflt en_f vout_n 10n
Bvout v_int vout_n V = {15.0 * V(en_f, vout_n)}
Rout v_int vout_p 0.35
.ends

* TRACO TMR 2411 (1=VIN_N, 2=VIN_P, 3=REM, 6=VOUT_P, 7=VOUT_N)
* The output is high impedance below the 18 V minimum input range: losing the
* input must not leave an ideal 5 V source, nor actively short the output.
* The board's derated C21 is the declared output capacitance in the transient test.
.subckt SUB_TMR2411 vin_n vin_p rem vout_p vout_n
Rrem rem vin_n 100k
Rin vin_p vin_n 8k
Vconv conv_src vout_n DC 5.00
Sout conv_src conv_sw vin_p vin_n SW_TMR_INPUT
Vsense conv_sw vout_p DC 0
Rleak vout_p vout_n 1Meg
* Power is not free: output power is drawn from the input at 80% efficiency
* while the input is inside the 18-36 V range (TMR 2 p1-2; 24 Vin full-load
* current 117 mA max for the 5 V model).
Binput vin_p vin_n I = {(abs(I(Vsense)) * spos(V(vout_p, vout_n), 0.1) /
+                        (0.80 * spos(V(vin_p, vin_n), 0.5))) *
+                       0.5 * (1.0 + stanh((V(vin_p, vin_n) - 17.0) / 0.5))}
.ends

* TRACO TRN 3-2411 (1=VIN_N, 2=VIN_P, 3=VOUT_P, 5=VOUT_N)
.subckt SUB_TRN3_2411 vin_n vin_p vout_p vout_n
Rin vin_p vin_n 8k
Bon en_n vout_n V = {0.5 * (1.0 + stanh((V(vin_p, vin_n) - 17.0) / 0.5))}
Rflt en_n en_f 500
Cflt en_f vout_n 10n
Bvout v_int vout_n V = {5.00 * V(en_f, vout_n)}
Rout v_int vout_p 0.06
.ends

* TLV803M 4.38 V open-drain active-low supervisor (1=GND, 2=RESET_N, 3=VCC)
.subckt SUB_TLV803M gg rst_n vcc
Rvcc vcc gg 500k
Brst rst_n gg I = {0.015 * V(rst_n, gg) * 0.5 * (1.0 + stanh((4.38 - V(vcc, gg)) / 0.025))}
.ends

* TI LM66100DCKR ideal diode (1=VIN, 2=GND, 3=CE_N, 4=ST, 5=NC, 6=VOUT)
* Strictly monotonic C^inf RCB law: forward R_on ~ 85 mOhm, reverse leakage < 20 nA
.subckt SUB_LM66100 vin gg ce_n st nc5 vout
Rg gg 0 1G
Rst st gg 1G
Rnc nc5 gg 1G
Rce ce_n gg 10Meg
Bid vin vout I = {spos(V(vin, vout) - 0.020, 0.06) / 0.11}
.ends

* TI SN74AHCT1G125 5 V buffer with TTL VIH=2.0V threshold (1=OE_N, 2=A, 3=GND, 4=Y, 5=VCC)
.subckt SUB_74AHCT1G125 oe_n a gg y vcc
Rin_a a gg 10Meg
Rin_oe oe_n gg 10Meg
Rvcc vcc gg 500k
By y_int gg V = {V(vcc, gg) * 0.5 * (1.0 + stanh((V(a, gg) - 1.40) / 0.08)) * 0.5 * (1.0 - stanh((V(oe_n, gg) - 1.40) / 0.08))}
Rout y_int y 45
.ends

* WS2812B-MINI-V3J addressable RGB LED load & regenerating buffer (1=VDD, 2=DOUT, 3=GND, 4=DIN)
.subckt SUB_WS2812B vdd dout gg din
Rbias vdd gg 5k
Rdin din gg 5Meg
Cdin din gg 5p
Bdout d_int gg V = {V(vdd, gg) * 0.5 * (1.0 + stanh((V(din, gg) - 2.2) / 0.1))}
Rdout d_int dout 60
.ends
"""


def emit_system_netlist(
    sys_ext: StitchedSystem,
    *,
    extra_lines: list[str],
    jp1_closed: bool = True,
    sw1_closed: bool = False,
    sw2_closed: bool = False,
    v_led_gpio: str = "DC 0",
    v_sup_off_gpio: str = "DC 0",
    v_dali_tx_gpio: str = "DC 0",
    v33_ac_mag: float = 0.0,
) -> str:
    lines = ["Copper-extracted KNX-DALI Gateway SPICE Deck", SPICE_MODELS_AND_SUBCKTS]

    # Galvanic barrier leakage + isolation capacitance across SELV-KNX (0), SELV-AUX, DALI
    lines.append(f"R_iso_aux {sys_ext.gnda_node} 0 1G")
    lines.append(f"C_iso_aux {sys_ext.gnda_node} 0 15p")
    lines.append(f"R_iso_dali {sys_ext.gndd_node} 0 1G")
    lines.append(f"C_iso_dali {sys_ext.gndd_node} 0 20p")

    # Distributed trace C parasitics extracted from real copper track lengths
    for idx, (node, c_val) in enumerate(sorted(sys_ext.trace_c_f.items())):
        if node in ("0", sys_ext.gnda_node, sys_ext.gndd_node) or c_val <= 0:
            continue
        lines.append(f"C_cu_{idx} {node} 0 {c_val:.3e}")

    # Inter-board FFC / cable parasitic R + C links (`main:J4` <-> `ui:J1`)
    for idx, (na, nb) in enumerate(sys_ext.cable_links):
        if na == nb:
            continue
        lines.append(f"R_ffc_{idx} {na} {nb} 0.05")
        if na != "0":
            lines.append(f"C_ffc_{idx} {na} 0 3p")

    def pnode(board: str, ref: str, pin: str, default_nc: str | None = None) -> str:
        key = (board, ref, pin)
        if key in sys_ext.global_pad_node:
            return sys_ext.global_pad_node[key]
        assert default_nc is not None, f"missing physical pad {key}"
        return default_nc

    for bname, ext in sorted(sys_ext.boards.items()):
        for ref, info in sorted(ext.bom.items()):
            mpn = info["mpn"]
            val = info["value"]
            tag = f"{bname}_{ref}"
            r_trace = 0.0
            if (bname, ref, "1") in sys_ext.global_pad_node:
                r_trace = min(0.25, sys_ext.trace_r_ohm.get(sys_ext.global_pad_node[(bname, ref, "1")], 0.0))

            if ref.startswith("R"):
                n1, n2 = pnode(bname, ref, "1"), pnode(bname, ref, "2")
                ohms = parse_si_value(val) + r_trace
                lines.append(f"R_{tag} {n1} {n2} {ohms:.6g}")

            elif ref.startswith("C"):
                n1, n2 = pnode(bname, ref, "1"), pnode(bname, ref, "2")
                farads = parse_si_value(val)
                esr = 0.08 if farads >= 50e-6 else (0.02 if farads >= 1e-6 else 0.05)
                lines.append(f"R_esr_{tag} {n1} c_int_{tag} {esr + r_trace:.4g}")
                lines.append(f"C_{tag} c_int_{tag} {n2} {farads:.6g}")

            elif ref.startswith("L"):
                n1, n2 = pnode(bname, ref, "1"), pnode(bname, ref, "2")
                henries = parse_si_value(val)
                dcr = 0.35 if henries >= 100e-6 else 0.09
                lines.append(f"R_dcr_{tag} {n1} l_int_{tag} {dcr + r_trace:.4g}")
                lines.append(f"L_{tag} l_int_{tag} {n2} {henries:.6g}")

            elif ref.startswith("F"):
                # 1812L110/33MR PTC cold resistance ~0.12 Ohm
                n1, n2 = pnode(bname, ref, "1"), pnode(bname, ref, "2")
                lines.append(f"R_ptc_{tag} {n1} {n2} {0.12 + r_trace:.4g}")

            elif ref.startswith("Y"):
                n1, n2 = pnode(bname, ref, "1"), pnode(bname, ref, "2")
                lines.append(f"C_xtal0_{tag} {n1} {n2} 4p")
                lines.append(f"R_xtal_leak_{tag} {n1} {n2} 10Meg")

            elif ref.startswith("SW"):
                n1, n2 = pnode(bname, ref, "1"), pnode(bname, ref, "2")
                closed = (sw1_closed and ref == "SW1") or (sw2_closed and ref == "SW2")
                lines.append(f"R_{tag} {n1} {n2} {'0.05' if closed else '100Meg'}")

            elif ref == "JP1":
                p1, p2 = pnode(bname, ref, "1"), pnode(bname, ref, "2")
                p3, p4 = pnode(bname, ref, "3"), pnode(bname, ref, "4")
                r_jp = "0.02" if jp1_closed else "100Meg"
                lines.append(f"R_{tag}_a {p1} {p2} {r_jp}")
                lines.append(f"R_{tag}_b {p3} {p4} {r_jp}")

            elif mpn == "SS16":
                lines.append(f"D_{tag} {pnode(bname, ref, '2')} {pnode(bname, ref, '1')} D_SS16")
            elif mpn == "B5819W SL":
                lines.append(f"V_sns_{tag} {pnode(bname, ref, '2')} d_in_{tag} DC 0")
                lines.append(f"D_{tag} d_in_{tag} {pnode(bname, ref, '1')} D_B5819W")
            elif mpn == "MMSZ5V6T1G":
                lines.append(f"D_{tag} {pnode(bname, ref, '2')} {pnode(bname, ref, '1')} D_Z5V6")
            elif mpn == "MMSZ12T1G":
                lines.append(f"D_{tag} {pnode(bname, ref, '2')} {pnode(bname, ref, '1')} D_Z12V")
            elif mpn == "SMAJ24A":
                lines.append(f"D_{tag} {pnode(bname, ref, '2')} {pnode(bname, ref, '1')} D_TVS24")
            elif mpn == "SMAJ33A":
                lines.append(f"D_{tag} {pnode(bname, ref, '2')} {pnode(bname, ref, '1')} D_TVS33")
            elif mpn == "SMAJ40CA":
                lines.append(f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} SUB_SMAJ40CA")
            elif mpn == "DF06S-T":
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} "
                    f"{pnode(bname, ref, '3')} {pnode(bname, ref, '4')} SUB_DF06S"
                )
            elif mpn in ("BC847B", "BC847B,235"):
                # SOT-23: 1=B, 2=E, 3=C -> SPICE Q: C B E
                lines.append(
                    f"Q_{tag} {pnode(bname, ref, '3')} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} Q_BC847"
                )
            elif mpn == "BC857C":
                lines.append(
                    f"Q_{tag} {pnode(bname, ref, '3')} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} Q_BC857"
                )
            elif mpn in ("MJD45H11", "MJD45H11J"):
                # TO-252-2: 1=B, 2=C, 3=E -> SPICE Q: C B E
                lines.append(
                    f"Q_{tag} {pnode(bname, ref, '2')} {pnode(bname, ref, '1')} {pnode(bname, ref, '3')} Q_MJD45H11"
                )
            elif mpn == "IRLML0060TRPBF":
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} {pnode(bname, ref, '3')} SUB_IRLML0060"
                )
            elif mpn == "2N7002":
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} {pnode(bname, ref, '3')} SUB_2N7002"
                )
            elif mpn == "AO3401A":
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} {pnode(bname, ref, '3')} SUB_AO3401A"
                )
            elif mpn == "TLP383(D4BLLTL,E":
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2', f'nc2_{tag}')} "
                    f"{pnode(bname, ref, '3')} {pnode(bname, ref, '4')} "
                    f"{pnode(bname, ref, '5', f'nc5_{tag}')} {pnode(bname, ref, '6')} SUB_TLP383"
                )
            elif mpn == "SS36":
                lines.append(f"D_{tag} {pnode(bname, ref, '2')} {pnode(bname, ref, '1')} D_SS36")
            elif mpn == "SS110":
                lines.append(f"D_{tag} {pnode(bname, ref, '2')} {pnode(bname, ref, '1')} D_SS110")
            elif mpn == "US1J":
                lines.append(f"D_{tag} {pnode(bname, ref, '2')} {pnode(bname, ref, '1')} D_US1J")
            elif mpn == "1N4148W":
                lines.append(f"D_{tag} {pnode(bname, ref, '2')} {pnode(bname, ref, '1')} D_1N4148W")
            elif mpn == "BZT52C12":
                lines.append(f"D_{tag} {pnode(bname, ref, '2')} {pnode(bname, ref, '1')} D_Z12V")
            elif mpn == "SMAJ22A":
                lines.append(f"D_{tag} {pnode(bname, ref, '2')} {pnode(bname, ref, '1')} D_TVS22")
            elif mpn == "AOD444":
                # TO-252-2: 1=G, 2=D(tab), 3=S
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '3')} "
                    f"{pnode(bname, ref, '2')} SUB_AOD444"
                )
            elif mpn == "ATL431AIDBZR":
                # SOT-23-3 DBZ: 1=CATHODE, 2=REF, 3=ANODE
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} "
                    f"{pnode(bname, ref, '3')} SUB_ATL431"
                )
            elif mpn == "ISO7721DR":
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} {pnode(bname, ref, '3')} "
                    f"{pnode(bname, ref, '4')} {pnode(bname, ref, '5')} {pnode(bname, ref, '6')} "
                    f"{pnode(bname, ref, '7')} {pnode(bname, ref, '8')} SUB_ISO7721"
                )
            elif mpn == "LM5180NGUR":
                # WSON-8: 1=SW,2=FB,3=VIN,4=EN,5=SS,6=TC,7=RSET,8=GND,9=EP
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} {pnode(bname, ref, '3')} "
                    f"{pnode(bname, ref, '4')} {pnode(bname, ref, '5')} {pnode(bname, ref, '6')} "
                    f"{pnode(bname, ref, '7')} {pnode(bname, ref, '8')} SUB_LM5180"
                )
            elif mpn == "TA7788-ALD":
                # Pri 2(dot)-3, Sec1 8(dot)-6, Sec2 7-5; behavioural converter
                # gated by the LM5180 EN node (U5.4) against SYS ground.
                n_en = sys_ext.global_pad_node.get(("main", "U5", "4"), "nc_en")
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '2')} {pnode(bname, ref, '3')} "
                    f"{pnode(bname, ref, '8')} {pnode(bname, ref, '6')} "
                    f"{pnode(bname, ref, '7')} {pnode(bname, ref, '5')} "
                    f"{n_en} {sys_ext.gnda_node} SUB_TA7788"
                )
            elif mpn in ("SCT2400TVBR", "SGM61410XN6G(TOKMAS)", "SCT2601TVBR"):
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} {pnode(bname, ref, '3')} "
                    f"{pnode(bname, ref, '4')} {pnode(bname, ref, '5')} {pnode(bname, ref, '6')} SUB_SCT2400"
                )
            elif mpn == "REM3-2415S/A/CTRL":
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} {pnode(bname, ref, '14')} "
                    f"{pnode(bname, ref, '16')} {pnode(bname, ref, '22')} {pnode(bname, ref, '23')} SUB_REM3_CTRL"
                )
            elif mpn == "TMR 2411":
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} "
                    f"{pnode(bname, ref, '3', f'rem_{tag}')} {pnode(bname, ref, '6')} {pnode(bname, ref, '7')} SUB_TMR2411"
                )
            elif mpn == "TRN 3-2411":
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} "
                    f"{pnode(bname, ref, '3')} {pnode(bname, ref, '5')} SUB_TRN3_2411"
                )
            elif mpn == "TLV803MDBZR-TP":
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} {pnode(bname, ref, '3')} SUB_TLV803M"
                )
            elif mpn == "LM66100DCKR":
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} {pnode(bname, ref, '3')} "
                    f"{pnode(bname, ref, '5', f'st_{tag}')} {pnode(bname, ref, '4', f'nc_{tag}')} "
                    f"{pnode(bname, ref, '6')} SUB_LM66100"
                )
            elif mpn == "SN74AHCT1G125DBVR":
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2')} {pnode(bname, ref, '3')} "
                    f"{pnode(bname, ref, '4')} {pnode(bname, ref, '5')} SUB_74AHCT1G125"
                )
            elif mpn == "WS2812B-MINI-V3J":
                lines.append(
                    f"X_{tag} {pnode(bname, ref, '1')} {pnode(bname, ref, '2', f'dout_{tag}')} "
                    f"{pnode(bname, ref, '3')} {pnode(bname, ref, '4')} SUB_WS2812B"
                )
            elif mpn == "102010636":
                # Seeed XIAO ESP32C6: onboard 5V -> 3.30V buck on pin 12, GPIO drivers & high-Z inputs
                n_gnd = pnode(bname, ref, "13")
                n_5v = pnode(bname, ref, "14")
                n_3v3 = pnode(bname, ref, "12")
                lines.append(f"R_xiao_5v_{tag} {n_5v} {n_gnd} 120")  # ~40 mA MCU core load on +5V_XIAO
                lines.append(
                    f"B_xiao_3v3_{tag} x3v3_reg_{tag} {n_gnd} V = "
                    f"{{3.30 * 0.5 * (1.0 + stanh((V({n_5v}, {n_gnd}) - 3.4) / 0.15))}}"
                )
                lines.append(f"V_3v3_ac x3v3_ac_{tag} x3v3_reg_{tag} DC 0 AC {v33_ac_mag}")
                lines.append(f"R_xiao_3v3_{tag} x3v3_ac_{tag} {n_3v3} 0.12")
                # Controlled GPIO outputs (35 Ohm CMOS driver impedance)
                for pnum, pname, src_spec in [
                    ("1", "led", v_led_gpio),
                    ("2", "supoff", v_sup_off_gpio),
                    ("11", "dalitx", v_dali_tx_gpio),
                ]:
                    np = pnode(bname, ref, pnum)
                    lines.append(f"V_gpio_{pname} gpio_{pname}_{tag} {n_gnd} {src_spec}")
                    lines.append(f"R_gpio_{pname} gpio_{pname}_{tag} {np} 35")
                # High-impedance ADC / digital inputs
                for pnum in ("3", "4", "5", "6", "7", "8", "9", "10"):
                    if (bname, ref, pnum) in sys_ext.global_pad_node:
                        np = pnode(bname, ref, pnum)
                        lines.append(f"R_xin_{pnum}_{tag} {np} {n_gnd} 10Meg")
                        lines.append(f"C_xin_{pnum}_{tag} {np} {n_gnd} 4p")

            elif mpn == "NCN5130MNTWG":
                # Coupler drops ~2.5 V from VBUS1 (6) to VFILT (9); DC1 produces 3.30 V on VDD1 (19) when VFILT > 9.5 V
                n_vbus1 = pnode(bname, ref, "6")
                n_gnd = pnode(bname, ref, "1")
                n_vfilt = pnode(bname, ref, "9")
                n_v3t = pnode(bname, ref, "19")
                lines.append(f"R_ncn_vbus_{tag} {n_vbus1} {n_gnd} 150k")
                lines.append(f"D_ncn_sub_{tag} {n_gnd} {n_vbus1} D_BODY")
                lines.append(
                    f"B_ncn_cpl_{tag} {n_vbus1} {n_vfilt} I = "
                    f"{{0.0356 * stanh((spos(V({n_vbus1}, {n_vfilt}) - 2.2, 0.1) / 8.0) / 0.0356) * "
                    f"0.5 * (1.0 + stanh((V({n_vbus1}, {n_gnd}) - 10.0) / 0.5))}}"
                )
                lines.append(f"R_ncn_iq_{tag} {n_vfilt} {n_gnd} 8k")
                lines.append(
                    f"B_ncn_3v3_{tag} ncn33_{tag} {n_gnd} V = "
                    f"{{3.30 * 0.5 * (1.0 + stanh((V({n_vfilt}, {n_gnd}) - 9.4) / 0.25))}}"
                )
                lines.append(f"R_ncn_3v3_{tag} ncn33_{tag} {n_v3t} 0.5")
                # Tie remaining connected signal pins with realistic high-Z termination so zero pins float
                for pnum in ("3", "4", "5", "7", "8", "17", "20", "27", "28", "34", "35", "36", "38"):
                    np = pnode(bname, ref, pnum)
                    lines.append(f"R_ncn_p{pnum}_{tag} {np} {n_gnd} 2Meg")

            elif mpn in ("QG-6428TSWCG02", "WEA012864DWPP3N00003"):
                # OLED module quiescent load + pin terminations so all 4 or 14 pins are terminated
                n_gnd = pnode(bname, ref, "7" if mpn == "QG-6428TSWCG02" else "2")
                n_vcc = pnode(bname, ref, "8" if mpn == "QG-6428TSWCG02" else "1")
                lines.append(f"R_oled_load_{tag} {n_vcc} {n_gnd} 330")
                for (b_k, r_k, p_k), sn in sys_ext.global_pad_node.items():
                    if b_k == bname and r_k == ref and sn not in (n_gnd, n_vcc):
                        lines.append(f"R_oled_p{p_k}_{tag} {sn} {n_gnd} 5Meg")

    # Numerical dampers on the behavioural-converter secondary nodes: the
    # B_sec source edge otherwise produces a "timestep too small" abort at
    # the enable crossing (same fix as the v3 cycle deck's R_dmpr_* network).
    if "main" in sys_ext.boards:
        for _tag, _a, _b in (
            ("sec", ("main", "T1", "6"), ("main", "T1", "8")),
            ("viso", ("main", "D8", "1"), ("main", "D8", "2")),
        ):
            _na = sys_ext.global_pad_node.get(_a)
            _nb = sys_ext.global_pad_node.get(_b)
            if _na and _nb and _na != _nb:
                lines.append(f"R_dmpr_{_tag} {_na} {_nb} 47k")
                lines.append(f"C_dmp_{_tag} {_na} {_nb} 150p")

    lines.extend(extra_lines)
    lines.append(".end")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Pytest fixtures & verification suite
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def sys_ext() -> StitchedSystem:
    return build_stitched_system()


def find_mpn_pad_node(sys_ext: StitchedSystem, mpn: str, pin: str, board: str | None = None) -> str:
    for b, ext in sys_ext.boards.items():
        if board and b != board:
            continue
        for ref, info in ext.bom.items():
            if info["mpn"] == mpn:
                return sys_ext.global_pad_node[(b, ref, pin)]
    raise KeyError((mpn, pin, board))


def test_zero_circuit_generator_imports():
    forbidden = {"skidl", "kinet2pcb", "gen_circuits", "product_spec", "board_variant", "common", "layout", "blocks"}
    tree = ast.parse(Path(__file__).read_text())
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree) if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        node.module.split(".")[0]
        for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module
    }
    assert not (imported & forbidden), f"SPICE gate imports generator modules: {imported & forbidden}"


def test_copper_union_find_and_galvanic_isolation(sys_ext: StitchedSystem):
    """Physical copper Union-Find matches board connectivity 1-for-1, stitches 3D B2B
    connectors strictly by `(X, Y)` <= 0.05 mm, and proves all 3 grounds are isolated."""
    assert len({sys_ext.gnd_node, sys_ext.gnda_node, sys_ext.gndd_node}) == 3

    for b, ext in sys_ext.boards.items():
        # Every KiCad net maps to a unique copper Union-Find cluster (zero copper opens, zero shorts)
        net_to_clusters: dict[str, set[int]] = {}
        cluster_to_nets: dict[int, set[str]] = {}
        for pad_key, net_name in ext.kicad_pad_nets.items():
            cid = ext.pad_node[pad_key]
            net_to_clusters.setdefault(net_name, set()).add(cid)
            cluster_to_nets.setdefault(cid, set()).add(net_name)
        opens = {n: c for n, c in net_to_clusters.items() if len(c) != 1}
        shorts = {c: ns for c, ns in cluster_to_nets.items() if len(ns) != 1}
        assert not opens, f"{b}: copper open circuits detected by Union-Find: {opens}"
        assert not shorts, f"{b}: copper short circuits detected by Union-Find: {shorts}"

    if "interface" in sys_ext.boards:
        assert len(sys_ext.b2b_matched_pairs) == 7
        assert all(d <= 0.05 for _, _, d in sys_ext.b2b_matched_pairs)


def test_input_reverse_polarity_and_surge_clamping(sys_ext: StitchedSystem):
    """`.op`: +24 V normal feed on J3.5 vs -30 V reverse polarity and an 80 V
    surge clamped by SMAJ33A; KNX J1 feed checked on the same copper."""
    sim = ngspice()
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_knx_prot = find_mpn_pad_node(sys_ext, "NCN5130MNTWG", "6", "main")
    n_vin = sys_ext.global_pad_node[("main", "J3", "5")]
    n_24v = find_mpn_pad_node(sys_ext, "SCT2601TVBR", "5", "main")
    n_gnda = sys_ext.gnda_node

    # 1. Normal +24 V on the field terminal and the KNX bus
    deck_fwd = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_in {n_vin} {n_gnda} DC 24.0",
            ".tran 10u 20m uic",
        ],
    )
    sim.run_deck(deck_fwd)
    v_knx_prot = sim.vec(f"v({n_knx_prot})")[-1]
    v_24 = sim.vec(f"v({n_24v})")[-1] - sim.vec(f"v({n_gnda})")[-1]
    assert 23.2 <= v_knx_prot <= 24.0, f"forward KNX_P_PROT={v_knx_prot:.2f} V"
    assert 23.0 <= v_24 <= 24.0, f"forward +24V bus={v_24:.2f} V (PTC+SS36 drop)"

    # 2. Reverse -30 V on J3.5: D2 SS36 blocks; +24V rail stays near zero
    deck_rev = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_in {n_vin} {n_gnda} DC -30.0",
            ".tran 10u 20m uic",
        ],
    )
    sim.run_deck(deck_rev)
    v_rev = sim.vec(f"v({n_24v})")[-1] - sim.vec(f"v({n_gnda})")[-1]
    assert -0.3 <= v_rev <= 0.2, f"reverse -30V leaked onto +24V: {v_rev:.3f} V"

    # 3. 80 V surge through 10 Ohm: SMAJ33A clamps the +24V bus
    deck_surge = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_surge v_src {n_gnda} DC 80.0",
            f"R_surge v_src {n_vin} 10.0",
            ".tran 10u 20m uic",
        ],
    )
    sim.run_deck(deck_surge)
    v_clamp = sim.vec(f"v({n_24v})")[-1] - sim.vec(f"v({n_gnda})")[-1]
    assert 35.0 <= v_clamp <= 46.0, f"SMAJ33A surge clamp out of range: {v_clamp:.2f} V"


def test_sct2601_buck_uvlo_regulation_and_usb_reverse_blocking(sys_ext: StitchedSystem):
    """`.dc` + `.op`: SCT2601 EN UVLO divider (100k/20k -> on ~7.3 V) starts the
    5 V buck inside the 18-32 V spec, regulates +5V ~5.0 V, and LM66100 blocks
    USB 5 V back-feed into the system rail."""
    sim = ngspice()
    n_vin = sys_ext.global_pad_node[("main", "J3", "5")]
    n_gnda = sys_ext.gnda_node
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_5v = find_mpn_pad_node(sys_ext, "LM66100DCKR", "1")
    n_5v_xiao = find_mpn_pad_node(sys_ext, "LM66100DCKR", "6")
    n_3v3 = find_mpn_pad_node(sys_ext, "102010636", "12")

    # 1. DC sweep of the 24 V input 4 -> 32 V (KNX bus unpowered)
    deck_sweep = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 0",
            f"V_in {n_vin} {n_gnda} DC 24.0",
            f".dc V_in 4 32 0.5",
        ],
    )
    sim.run_deck(deck_sweep)
    vin_sweep = sim.vec("v-sweep")
    v5_rail = sim.vec(f"v({n_5v})")
    on = [v for vin, v in zip(vin_sweep, v5_rail) if vin >= 12.0]
    off = [v for vin, v in zip(vin_sweep, v5_rail) if vin <= 6.0]
    assert on and all(4.85 <= v <= 5.20 for v in on), (
        f"+5V out of regulation over 12..32 V in: {min(on):.2f}..{max(on):.2f}"
    )
    assert off and all(v < 1.0 for v in off), f"buck still on below UVLO: {max(off):.2f} V"
    assert sim.vec(f"v({n_3v3})")[-1] > 3.0, "XIAO 3V3 not up at 32 V input"

    # 2. USB supplies 5 V on +5V_XIAO with the 24 V input off: LM66100 must
    # block back-feed into +5V (reverse-current blocking ideal diode).
    deck_usb = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 0",
            f"V_in {n_vin} {n_gnda} DC 0",
            f"V_usb {n_5v_xiao} {n_gnda} DC 5.0",
            ".tran 10u 20m uic",
        ],
    )
    sim.run_deck(deck_usb)
    v_backfeed = sim.vec(f"v({n_5v})")[-1] - sim.vec(f"v({n_gnda})")[-1]
    assert v_backfeed < 0.5, f"USB 5V back-fed onto +5V: {v_backfeed:.2f} V"


def test_dali_flyback_supply_enable_and_loop(sys_ext: StitchedSystem):
    """LM5180/TA7788 isolated DALI supply on the real copper:

    - DALI_PSU_EN hi-Z/0 V (unprogrammed MCU) -> converter OFF (VISO ~ 0)
    - EN = 3.3 V -> VISO ~16.8 V behind the SS110 feed, idle DA bus in the
      DALI forward-window, and 160 mA bus load still >= 9.5 V."""
    sim = ngspice()
    n_vin = sys_ext.global_pad_node[("main", "J3", "5")]
    n_gnda = sys_ext.gnda_node
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_da1 = sys_ext.global_pad_node[("main", "J3", "2")]
    n_da2 = sys_ext.global_pad_node[("main", "J3", "1")]
    n_viso = sys_ext.global_pad_node[("main", "D8", "1")]   # DALI_ISO16V
    n_en = sys_ext.global_pad_node[("main", "U5", "4")]     # DALI_EN
    # DALI_ENGATE: with EN already pre-charged (.ic), the µs-order Q1 base
    # rise would let R_gp pull ENGATE high for an instant -> Q_DIS dumps C_EN
    # (real ~1.3 s hiccup retry). Initialising ENGATE low models "enable
    # already asserted", which is what the EN .ic intends.
    n_engate = sys_ext.global_pad_node[("main", "Q1", "3")]
    n_q1b = sys_ext.global_pad_node[("main", "Q1", "1")]
    ic_en = [f".ic v(c_int_main_C26)=4.0", f".ic v({n_en})=4.0", f".ic v({n_engate})=0", f".ic v({n_q1b})=0.7"]
    feed = [f"V_knx {n_knx_in} 0 DC 24.0", f"V_in {n_vin} {n_gnda} DC 24.0"]

    # 1. Unprogrammed MCU: GPIO hi-Z -> supply must stay OFF
    deck_off = emit_system_netlist(sys_ext, extra_lines=[*feed, ".tran 10u 50m uic"])
    sim.run_deck(deck_off)
    n_gndd = sys_ext.gndd_node
    assert abs(sim.vec(f"v({n_viso})")[-1] - sim.vec(f"v({n_gndd})")[-1]) < 1.0, (
        f"VISO up with EN floating: {sim.vec(f'v({n_viso})')[-1]:.2f} V"
    )
    assert abs(sim.vec(f"v({n_en})")[-1] - sim.vec(f"v({n_gnda})")[-1]) < 1.2, "DALI_EN must be low with GPIO hi-Z"

    # 2. Enabled: VISO regulates ~17 V no-load, idle bus within 12..18 V
    # (`.ic` pre-charges C_EN so the ~1.3 s enable delay does not dominate the sim)
    deck_on = emit_system_netlist(
        sys_ext, v_sup_off_gpio="DC 3.3", extra_lines=[*feed, *ic_en, ".tran 10u 50m uic"])
    sim.run_deck(deck_on)
    v_viso = sim.vec(f"v({n_viso})")[-1] - sim.vec(f"v({sys_ext.gndd_node})")[-1]
    v_bus = sim.vec(f"v({n_da1})")[-1] - sim.vec(f"v({n_da2})")[-1]
    assert 15.0 <= v_viso <= 18.5, f"DALI_ISO16V={v_viso:.2f} V"
    assert 12.0 <= v_bus <= 18.0, f"idle DA bus={v_bus:.2f} V"

    # 3. 160 mA bus load (DALI max per supply) still in the valid window
    deck_load = emit_system_netlist(
        sys_ext, v_sup_off_gpio="DC 3.3",
        extra_lines=[*feed, *ic_en, f"R_daload {n_da1} {n_da2} 100", ".tran 10u 50m uic"])
    sim.run_deck(deck_load)
    v_bus = sim.vec(f"v({n_da1})")[-1] - sim.vec(f"v({n_da2})")[-1]
    assert 9.5 <= v_bus <= 18.0, f"160 mA-loaded DA bus={v_bus:.2f} V"


def test_dali_external_supply_blocking(sys_ext: StitchedSystem):
    """Converter OFF, external DALI supply swept -25..+25 V across DA1/DA2:
    the SS110 series diode must keep it out of VISO and off the +24 V rail."""
    sim = ngspice()
    n_vin = sys_ext.global_pad_node[("main", "J3", "5")]
    n_gnda = sys_ext.gnda_node
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_da1 = sys_ext.global_pad_node[("main", "J3", "2")]
    n_da2 = sys_ext.global_pad_node[("main", "J3", "1")]
    n_viso = sys_ext.global_pad_node[("main", "D8", "1")]
    n_24v = find_mpn_pad_node(sys_ext, "SCT2601TVBR", "5", "main")
    deck = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_in {n_vin} {n_gnda} DC 24.0",
            f"V_ext {n_da1} {n_da2} DC 0",
            ".dc V_ext -25 25 0.5",
        ],
    )
    sim.run_deck(deck)
    viso = [a - b for a, b in zip(sim.vec(f"v({n_viso})"), sim.vec(f"v({sys_ext.gndd_node})"))]
    v24 = [a - b for a, b in zip(sim.vec(f"v({n_24v})"), sim.vec(f"v({n_gnda})"))]
    assert max(abs(v) for v in viso) < 1.0, (
        f"external bus leaked into VISO: max {max(abs(v) for v in viso):.2f} V"
    )
    assert min(v24) > 20.0, f"external supply dragged +24V: min {min(v24):.2f} V"


def test_dali_short_circuit_limit(sys_ext: StitchedSystem):
    """Hard short across DA1/DA2 with the supply enabled: the return-leg
    ATL431/AOD444 limiter must hold the bus inside its guaranteed window
    160..185 mA (2 x 2.5 V / 30 R = 166 mA nominal incl. ATL431-A +-1% +
    R_s 1%; DALI absolute max 250 mA, spec minimum deliverable 160 mA)."""
    sim = ngspice()
    n_vin = sys_ext.global_pad_node[("main", "J3", "5")]
    n_gnda = sys_ext.gnda_node
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_da1 = sys_ext.global_pad_node[("main", "J3", "2")]
    n_da2 = sys_ext.global_pad_node[("main", "J3", "1")]
    n_en5 = sys_ext.global_pad_node[("main", "U5", "4")]
    deck = emit_system_netlist(
        sys_ext, v_sup_off_gpio="DC 3.3",
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_in {n_vin} {n_gnda} DC 24.0",
            f".ic v(c_int_main_C26)=4.0",
            f".ic v({n_en5})=4.0",
            f".ic v({sys_ext.global_pad_node[('main', 'Q1', '3')]})=0",
            f".ic v({sys_ext.global_pad_node[('main', 'Q1', '1')]})=0.7",
            f"V_short {n_da1} da_short DC 0",
            f"R_short da_short {n_da2} 0.05",
            ".tran 0.05m 6m uic",
        ],
    )
    sim.run_deck(deck)
    t = sim.vec("time")
    i_short = [abs(v) for v in sim.vec("i(v_short)")]
    i_peak = max(i_short)
    i_after_2ms = [i for tt, i in zip(t, i_short) if tt > 0.002]
    i_lim = max(i_after_2ms)
    assert i_peak <= 0.250, f"short-circuit peak {i_peak*1e3:.0f} mA exceeds 250 mA"
    assert 0.160 <= i_lim <= 0.185, (
        f"limiter out of guaranteed band: max {i_lim*1e3:.0f} mA (want 160..185)"
    )

    # Same deck, now with a real 160 mA gear load instead of the hard short:
    # the copper bench must show the DALI bus still inside the >= 12 V band.
    sim2 = ngspice()
    deck2 = emit_system_netlist(
        sys_ext, v_sup_off_gpio="DC 3.3",
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_in {n_vin} {n_gnda} DC 24.0",
            f".ic v(c_int_main_C26)=4.0",
            f".ic v({n_en5})=4.0",
            f".ic v({sys_ext.global_pad_node[('main', 'Q1', '3')]})=0",
            f".ic v({sys_ext.global_pad_node[('main', 'Q1', '1')]})=0.7",
            f"B_load {n_da1} {n_da2} I = {{0.160 * 0.5 * (1.0 + stanh(time / 0.0005))}}",
            ".tran 0.05m 6m uic",
        ],
    )
    sim2.run_deck(deck2)
    t2 = sim2.vec("time")
    v_da1 = sim2.vec(f"v({n_da1})")
    v_da2 = sim2.vec(f"v({n_da2})")
    v_bus = [a - b for a, b in zip(v_da1, v_da2)][-1]
    assert v_bus >= 12.0, (
        f"DA bus at 160 mA gear load = {v_bus:.2f} V < 12 V guaranteed"
    )


def test_ac_filter_stability_and_adc_ladder_noise(sys_ext: StitchedSystem):
    """`.ac` + `.noise` (`setplot noise1` & `noise2`): verifies BTN_LADDER RC filter
    corner (~159 Hz, >30 dB HF rejection at 100 kHz, zero peaking) and integrated RMS noise."""
    sim = ngspice()
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_aux_in = sys_ext.global_pad_node[("main", "J3", "5")]
    n_btn = sys_ext.global_pad_node[("main", "U12", "3")]

    # 1. AC frequency response from +3V3 rail into BTN_LADDER ADC input (10k + 100nF -> fc ~ 159 Hz)
    deck_ac = emit_system_netlist(
        sys_ext,
        v33_ac_mag=1.0,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 24.0",
            ".ac dec 25 1 100k",
        ],
    )
    sim.run_deck(deck_ac)
    assert len(sim.vec("frequency")) > 50
    # Domain-referenced gain: SELV-SYS floats (only ~15 pF isolation to node 0),
    # so measure the RC transfer function against the UI board's own rail/GND.
    n_ui_gnd = sys_ext.global_pad_node[("ui", "J1", "2")]
    n_ui_3v3 = sys_ext.global_pad_node[("ui", "J1", "1")]
    v_btn = sim.cvec(f"v({n_btn})")
    v_uignd = sim.cvec(f"v({n_ui_gnd})")
    v_ui33 = sim.cvec(f"v({n_ui_3v3})")
    mag = [abs(a - b) / max(abs(c - b), 1e-12) for a, b, c in zip(v_btn, v_uignd, v_ui33)]
    assert max(mag) <= 1.02, f"undamped peaking detected on BTN_LADDER: max gain {max(mag):.3f}"
    gain_1hz = mag[0]
    gain_100khz = mag[-1]
    assert 0.98 <= gain_1hz <= 1.01
    assert gain_100khz < 0.005, f"BTN_LADDER HF rejection insufficient at 100 kHz: {gain_100khz:.4f}"

    # 1b. Closed-loop SCT2601 buck power-rail AC PSRR / LC damping check (+24V AC ripple -> +5V)
    n_v24 = find_mpn_pad_node(sys_ext, "SCT2601TVBR", "5", "main")
    n_5v = find_mpn_pad_node(sys_ext, "LM66100DCKR", "1", "main")
    deck_buck_ac = emit_system_netlist(
        sys_ext,
        extra_lines=[
            f"V_24v_ac {n_v24} {sys_ext.gnda_node} DC 24.0 AC 1.0",
            ".ac dec 25 10 1Meg",
        ],
    )
    sim.run_deck(deck_buck_ac)
    psrr_mag = [abs(a - b) for a, b in zip(sim.cvec(f"v({n_5v})"), sim.cvec(f"v({sys_ext.gnda_node})"))]
    # Closed-loop buck + real L + Cout must attenuate line ripple (< 0.25 V/V everywhere, no >6 dB LC spike)
    assert max(psrr_mag) < 0.25, f"SCT2601 buck loop peaking / poor PSRR: max |Vout/Vin|={max(psrr_mag):.3f}"

    # 2. Thermal noise analysis (.noise -> setplot noise1 spectral + noise2 integrated RMS)
    deck_noise = emit_system_netlist(
        sys_ext,
        v33_ac_mag=1.0,
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 24.0",
            f".noise v({n_btn},{sys_ext.gnda_node}) v_3v3_ac dec 20 1 100k",
        ],
    )
    sim.run_deck(deck_noise)
    sim.cmd("setplot noise1")
    spec = sim.vec("onoise_spectrum")
    assert len(spec) > 50 and max(spec) < 1e-6
    sim.cmd("setplot noise2")
    onoise_rms = sim.vec("onoise_total")[0]
    assert 50e-9 <= onoise_rms <= 10e-6, f"unexpected ADC ladder integrated RMS noise: {onoise_rms:.3e} V"


def test_dali_rx_thresholds_and_tx_low_bit(sys_ext: StitchedSystem):
    """DALI line interface on real copper:
    - RX path (bridge + zener + TLP383 U10): DALI_RX reads HIGH (<0.5 V bus
      activity) vs LOW for a valid forward-window bus.
    - TX path (DALI_TX GPIO -> TLP383 U9 -> Q7/Q8 IRLML0060 on DA_P): pulls
      the bus below 4.5 V for a low bit and releases it."""
    sim = ngspice()
    n_vin = sys_ext.global_pad_node[("main", "J3", "5")]
    n_gnda = sys_ext.gnda_node
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_da1 = sys_ext.global_pad_node[("main", "J3", "2")]
    n_da2 = sys_ext.global_pad_node[("main", "J3", "1")]
    n_dali_rx = sys_ext.global_pad_node[("main", "U12", "9")]
    feed = [f"V_knx {n_knx_in} 0 DC 24.0", f"V_in {n_vin} {n_gnda} DC 24.0"]

    # 1. RX thresholds with the internal supply OFF and an external bus sweep
    deck_rx = emit_system_netlist(
        sys_ext,
        extra_lines=[
            *feed,
            f"V_ext {n_da1} {n_da2} DC 0",
            ".dc V_ext 0 20 0.5",
        ],
    )
    sim.run_deck(deck_rx)
    vext = sim.vec("v-sweep")
    rx = [a - b for a, b in zip(sim.vec(f"v({n_dali_rx})"), sim.vec(f"v({n_gnda})"))]
    low_bus = [r for v, r in zip(vext, rx) if v <= 6.5]
    high_bus = [r for v, r in zip(vext, rx) if v >= 12.0]
    assert low_bus and min(low_bus) > 2.0, (
        f"DALI_RX not released on a low/absent bus: min {min(low_bus or [0]):.2f} V"
    )
    assert high_bus and max(high_bus) < 1.0, (
        f"DALI_RX not asserted on a valid bus: max {max(high_bus or [9]):.2f} V"
    )

    # 2. TX low bit: internal supply on, DALI_TX pulse drags DA bus < 4.5 V
    n_en_tx = sys_ext.global_pad_node[("main", "U5", "4")]
    deck_tx = emit_system_netlist(
        sys_ext,
        v_sup_off_gpio="DC 3.3",
        # Single low bit (explicit PWL: PULSE's per parameter repeats the
        # 0.9 ms pulse every 2 ms, which turns into permanent TX traffic).
        v_dali_tx_gpio="PWL(0 0 1.0m 0 1.01m 3.3 1.9m 3.3 1.91m 0 999m 0)",
        extra_lines=[*feed, f".ic v(c_int_main_C26)=4.0", f".ic v({n_en_tx})=4.0", f".ic v({sys_ext.global_pad_node[("main", "Q1", "3")]})=0",
            f".ic v({sys_ext.global_pad_node[("main", "Q1", "1")]})=0.7", ".tran 20u 9m uic"],
    )
    sim.run_deck(deck_tx)
    t = sim.vec("time")
    vbus = [a - b for a, b in zip(sim.vec(f"v({n_da1})"), sim.vec(f"v({n_da2})"))]
    during = [v for tt, v in zip(t, vbus) if 0.0012 <= tt <= 0.0018]
    # bounded-power feed needs ~3-4 ms to restore the bus cap after a
    # full low bit; check the recovered window, not the settling tail.
    after = [v for tt, v in zip(t, vbus) if tt >= 0.006]
    assert during and max(during) < 4.5, f"TX low bit only reached {max(during or [9]):.2f} V"
    assert after and min(after) > 12.0, f"bus did not recover after TX: {min(after or [0]):.2f} V"


def test_dcls_zdc_clamp_switching_level(sys_ext: StitchedSystem):
    """Switching-level deck driven by the copper-extracted node names of the
    real ZDC clamp: +24V -> T1 primary (Lp 25 uH + Llk 0.6 uH) -> SW with an
    ideal switch (Ron 0.45 Ohm, 1.2 us on / 2.0 us off) and Coss 150 pF.
    The series chain SMAJ22A + US1J is emitted with each diode's A/K taken
    from its PHYSICAL pads (D_SMA pin 1 = K, pin 2 = A), so a board on which
    D_CLS sits rotated lands the defect directly in the simulation.
    Gates: on-time current from +24V through the clamp chain into SW < 1 mA
    (a reversed D_CLS conducts +24V -> D_CLS -> D_CLAMP -> SW every on-time),
    and the leakage spike clamps SW below 95 V at 32 V input. A deck with
    D_CLS deliberately swapped must violate the 1 mA gate (mutation check)."""
    n_v24 = sys_ext.global_pad_node[("main", "D_CLS", "1")]
    n_mid = sys_ext.global_pad_node[("main", "D_CLS", "2")]
    n_sw = sys_ext.global_pad_node[("main", "D_CLAMP", "1")]
    n_gnd = sys_ext.gnda_node
    # Copper topology proof: the series midpoint really is D_CLS.2--D_CLAMP.2,
    # and SW really is T1.3 / U5.1 (LM5180 SW pin).
    assert n_mid == sys_ext.global_pad_node[("main", "D_CLAMP", "2")]
    assert n_sw == sys_ext.global_pad_node[("main", "T1", "3")]
    assert n_sw == sys_ext.global_pad_node[("main", "U5", "1")]
    assert n_v24 == sys_ext.global_pad_node[("main", "T1", "2")]

    def emit_deck(vin: float, *, dcls_reversed: bool = False) -> str:
        # US1J (D_SMA): pad 1 = cathode, pad 2 = anode. On the board pad 1
        # lands on +24V and pad 2 on the zener midpoint; the mutation swaps
        # the model terminals exactly as a 180-degree-rotated diode would.
        d_a, d_k = (n_v24, n_mid) if dcls_reversed else (n_mid, n_v24)
        return "\n".join([
            "ZDC clamp switching-level check (copper-extracted nodes)",
            # ground must be node 0 in ngspice: tie the extracted GNDA node to it
            f"Vgnd {n_gnd} 0 DC 0",
            f"V24 {n_v24} {n_gnd} DC {vin}",
            f"Lp {n_v24} lk_top 25u",
            f"Lk lk_top {n_sw} 0.6u",
            f"Dclamp {n_mid} {n_sw} DSMAJ22",
            f"Vcls {d_a} dcls_a DC 0",
            f"Dcls dcls_a {d_k} DUS1J",
            f"S1 {n_sw} {n_gnd} n_gate {n_gnd} SWM",
            f"Rs {n_sw} {n_gnd} 1e6",
            f"Vg n_gate {n_gnd} PULSE(0 5 0 1n 1n 1.2u 3.2u)",
            f"Coss {n_sw} {n_gnd} 150p",
            ".model SWM SW(Ron=0.45 Roff=1e6 Vt=2.5 Vh=0.5)",
            ".options gmin=1e-9 reltol=0.01",
            ".model DSMAJ22 D(Is=1e-9 N=1.0 Rs=0.9 BV=22 IBV=25m)",
            ".model DUS1J D(Is=3e-7 N=2.0 Rs=0.05 BV=650 IBV=5u)",
            ".tran 2n 30u uic",
            ".end",
        ])

    sim = ngspice()
    sim.run_deck(emit_deck(24.0))
    t = sim.vec("time")
    i_cls = sim.vec("i(vcls)")
    v_gate = sim.vec("v(n_gate)")
    i_on = [abs(i) for i, g in zip(i_cls, v_gate) if g > 2.5]
    assert max(i_on) < 1e-3, (
        f"on-time clamp-chain current {max(i_on)*1e3:.1f} mA >= 1 mA — "
        "+24V conducts through D_CLS into SW (D_CLS orientation defect)"
    )
    # Zener bound sanity: clamp must actually engage on the leakage spike
    # (peak above VIN, bounded by zener + diode, never the Coss runaway).
    v_sw = sim.vec(f"v({n_sw})")
    assert 26.0 < max(v_sw) < 60.0, f"SW peak {max(v_sw):.1f} V — clamp not engaging correctly"

    # 32 V worst-case input: SW peak must stay under the 95 V goal
    # (32 + 22 V zener + US1J drop ~= 57 V; LM5180 SW abs max 65 V is met,
    # 95 V is the design's own ceiling incl. margin).
    sim.run_deck(emit_deck(32.0))
    v_sw32 = sim.vec(f"v({n_sw})")
    assert max(v_sw32) < 95.0, f"SW peak at 32 V input = {max(v_sw32):.1f} V >= 95 V"

    # Mutation: D_CLS rotated 180 degrees — the 1 mA on-time gate MUST bite.
    sim.run_deck(emit_deck(24.0, dcls_reversed=True))
    t_m = sim.vec("time")
    i_cls_m = sim.vec("i(vcls)")
    v_gate_m = sim.vec("v(n_gate)")
    i_on_m = [abs(i) for i, g in zip(i_cls_m, v_gate_m) if g > 2.5]
    assert max(i_on_m) > 1e-3, (
        f"mutation not detected: reversed D_CLS on-time current "
        f"{max(i_on_m)*1e3:.2f} mA stayed under the 1 mA gate"
    )


def test_ui_button_ladder_states_and_ws2812b_5v_level_shifter(sys_ext: StitchedSystem):
    """`.op` + `.tran` across mated main<->ui boards: verifies all 4 button ADC
    states (>= 280 mV separation) and 3.3 V -> 5.0 V WS2812B data level shifting."""
    sim = ngspice()
    n_knx_in = sys_ext.global_pad_node[("main", "J1", "1")]
    n_aux_in = sys_ext.global_pad_node[("main", "J3", "5")]
    n_btn = sys_ext.global_pad_node[("main", "U12", "3")]
    n_d1_din = sys_ext.global_pad_node[("ui", "D1", "4")]

    levels: dict[str, float] = {}
    for label, sw1, sw2 in [
        ("none", False, False),
        ("reset", False, True),
        ("scroll", True, False),
        ("both", True, True),
    ]:
        deck = emit_system_netlist(
            sys_ext,
            sw1_closed=sw1,
            sw2_closed=sw2,
            extra_lines=[
                f"V_knx {n_knx_in} 0 DC 24.0",
                f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 24.0",
                ".tran 10u 20m uic",
            ],
        )
        sim.run_deck(deck)
        levels[label] = sim.vec(f"v({n_btn})")[-1] - sim.vec(f"v({sys_ext.gnda_node})")[-1]

    assert levels["none"] == pytest.approx(3.30, abs=0.05)
    assert levels["reset"] == pytest.approx(2.20, abs=0.06)
    assert levels["scroll"] == pytest.approx(1.65, abs=0.06)
    assert levels["both"] == pytest.approx(1.32, abs=0.06)
    ordered = [levels["none"], levels["reset"], levels["scroll"], levels["both"]]
    assert all(hi - lo >= 0.28 for hi, lo in itertools.pairwise(ordered))

    # 3.3 V LED_DATA pulse through SN74AHCT1G125 + 330R produces full 5 V swing at D1.DIN
    deck_led = emit_system_netlist(
        sys_ext,
        v_led_gpio="PULSE(0 3.3 2u 20n 20n 5u 10u)",
        extra_lines=[
            f"V_knx {n_knx_in} 0 DC 24.0",
            f"V_aux {n_aux_in} {sys_ext.gnda_node} DC 24.0",
            ".tran 100n 10u",
        ],
    )
    sim.run_deck(deck_led)
    v_din = sim.vec(f"v({n_d1_din})")
    assert min(v_din) <= 0.15 and max(v_din) >= 4.75, (
        f"WS2812B 5 V level shifter swing {min(v_din):.2f}..{max(v_din):.2f} V insufficient"
    )
