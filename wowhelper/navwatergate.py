"""Refuse an actual crossing of a manually mapped water shape at dispatch.

A cell with a recorded footstep can stay walkable next to a canal. It does
not prove that a new line through that cell stays outside the water itself.
"""
import math

import navmap


def _intersects(m, path, shape):
    if shape["kind"] == "circle":
        center = m.to_yd(shape["x"], shape["y"])
        radius = shape["r"]
        if not all(math.isfinite(x) for x in (*center, radius)) or radius < 0:
            raise ValueError("invalid water circle")
        for i, (a, b) in enumerate(zip(path, path[1:]), 1):
            if navmap.dist_pt_seg(*center, *a, *b) <= radius + 1e-9:
                return i
    else:
        polygon = [m.to_yd(*p) for p in shape["pts"]]
        if len(polygon) < 3 or not all(math.isfinite(x) for p in polygon for x in p):
            raise ValueError("invalid water polygon")
        edges = list(zip(polygon, polygon[1:] + polygon[:1]))
        for i, (a, b) in enumerate(zip(path, path[1:]), 1):
            if (navmap.point_in_poly(*a, polygon) or navmap.point_in_poly(*b, polygon)
                    or any(navmap.seg_seg_dist(*a, *b, *c, *d) <= 1e-9 for c, d in edges)):
                return i
    return None


def refusal(m, leg, start):
    """Check the final four-decimal route after cutting, merging and smoothing."""
    if not leg:
        return None
    try:
        # Read the tiny manual file again: a held graph can predate the edit.
        shapes = m.read_nogo() if hasattr(m, "read_nogo") else getattr(m, "shapes", ())
        water = [s for s in shapes if s.get("cat") == "water"]
        if not water:
            return None
        path = [m.to_yd(*start[:2])]
        path.extend(m.to_yd(float("%.4f" % p["x"]), float("%.4f" % p["y"])) for p in leg)
        if not all(math.isfinite(x) for p in path for x in p):
            return "invalid coordinates near mapped water"
        for shape in water:
            hit = _intersects(m, path, shape)
            if hit is not None:
                return "route to point %d intersects a manual water %s" % (hit, shape["kind"])
    except (OSError, ValueError, TypeError, KeyError, OverflowError, IndexError) as exc:
        return "cannot check mapped water (%s)" % type(exc).__name__
    return None
