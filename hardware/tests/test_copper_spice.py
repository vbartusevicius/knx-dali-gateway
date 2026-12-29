"""The simulated system is really the routed copper: no generator imports, no
opens or shorts, and three isolated grounds. The simulations themselves are in
test_copper_spice_v2.py and test_copper_spice_v3.py."""

import ast
from pathlib import Path

import copper_spice
import pytest
from copper_spice import StitchedSystem, build_stitched_system


@pytest.fixture(scope="module")
def sys_ext() -> StitchedSystem:
    return build_stitched_system()


def test_zero_circuit_generator_imports():
    forbidden = {"skidl", "kinet2pcb", "gen_circuits", "product_spec", "board_variant", "common", "layout", "blocks"}
    tree = ast.parse(Path(copper_spice.__file__).read_text())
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
