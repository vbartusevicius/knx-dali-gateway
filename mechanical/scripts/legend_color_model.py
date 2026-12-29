"""Legend outlines (front_legend.py) as solid bodies INLAY_DEPTH deep, which
build_enclosure.py cuts out of the case."""

import cadquery as cq
from matplotlib.path import Path as MplPath

INLAY_DEPTH = 0.6


def rings(path):
    """Closed outlines of a matplotlib path; nesting depth decides outline or hole."""
    polygons = [p for p in path.to_polygons(closed_only=True) if len(p) > 3]
    nested = []
    for i, ring in enumerate(polygons):
        depth = sum(MplPath(other).contains_point(ring[0]) for j, other in enumerate(polygons) if j != i)
        nested.append((depth, [tuple(map(float, pt)) for pt in ring[:-1]]))
    return sorted(nested, key=lambda item: item[0])


def prism(points, z0, height):
    return cq.Workplane("XY", origin=(0, 0, z0)).polyline(points).close().extrude(height)


def inlay(path, face_z):
    """Solid of a filled path, from face_z - INLAY_DEPTH up to the face."""
    solid = None
    for depth, points in rings(path):
        body = prism(points, face_z - INLAY_DEPTH, INLAY_DEPTH)
        if depth % 2 == 0:
            solid = body if solid is None else solid.union(body)
        elif solid is not None:
            solid = solid.cut(body)
    return solid
