"""End the directed portal leg at its first transfer, before pace estimation."""
from contextlib import contextmanager
import hashlib
import math
import os

import build_nav
import navstandtail

SOURCE = (48.7272, 88.1252)
LAND = (48.1740, 88.1972)
PUSH = (48.5884, 88.1645)
ENTRY_RECORDS = {
    "demo:garion_1116": (SOURCE, LAND, 169.3),
    "demo:b_1117": ((48.6728, 88.0868), (48.1784, 88.1904), 147.7),
}


def requires_landing(ex, leg):
    """A current menu entry must not silently lose its transfer detector."""
    if (getattr(ex, "kind", None) != "live" or getattr(ex, "mapid", None) != 1453
            or str(getattr(ex, "keep_npc", "")) != "211033" or getattr(ex, "ghost", True)
            or getattr(ex, "dry_run", True) or not leg):
        return False
    edge = leg[-1].get("portal") or {}
    return (edge.get("x1"), edge.get("y1")) in (LAND, ENTRY_RECORDS["demo:b_1117"][1])


def _paired_landing(ex, leg, written, path):
    """Arm the executor in place for a proved tower entry only, and only the one that was built here (build_nav.py)."""
    exe = getattr(ex, "exe", "") or ""
    if not requires_landing(ex, leg) or len(leg) < 3 or len(written) < 3:
        return None
    import navmap
    try:
        edge = leg[-1].get("portal") or {}
        if (edge.get("level_transfer") is not True or edge.get("head_poly") is None or
                leg[-1].get("edges") != ["tp_push"] or leg[-2].get("node") != edge["tail"]):
            return None
        src, dst, hd = ENTRY_RECORDS[edge["src"]]
        if ((edge["x0"], edge["y0"]) != src or (edge["x1"], edge["y1"]) != dst
                or edge["heading"] != hd):
            return None
        push = (round(src[0] + navmap.PORTAL_PUSH_YD * math.cos(math.radians(hd)) / 17.7, 4),
                round(src[1] + navmap.PORTAL_PUSH_YD * math.sin(math.radians(hd)) / 11.8, 4))
        with open(path, "rb") as stream:
            if any(line.lstrip().startswith(b"# portalend ") for line in stream):
                return None
        actual = navmap.parse_route(path)
        if (actual["map"] != 1453 or actual["scale"] != (17.7, 11.8)
                or len(actual["points"]) != len(written)):
            return None
        for pts in (leg, written, actual["points"]):
            a, b = pts[-2:]
            if ((a["x"], a["y"]) != src or (round(b["x"], 4), round(b["y"], 4)) != push
                    or b.get("mode") != "run" or set(b.get("flags") or ()) != {"narrow"}):
                return None
        with open(exe, "rb") as stream:
            if hashlib.sha256(stream.read()).hexdigest() != build_nav.executor_sha256():
                return None
        return dst
    except (OSError, AttributeError, IndexError, KeyError, TypeError, ValueError):
        return None


def confirmed_path(ex, leg, written):
    if (getattr(ex, "mapid", None) != 1453 or str(getattr(ex, "keep_npc", "")) != "211033"
            or getattr(ex, "ghost", True) or getattr(ex, "kind", None) != "live"
            or os.path.basename(getattr(ex, "exe", "") or "") != "nav_r33sel2.exe"
            or len(leg)<3 or len(written)<3):
        return False
    edge = leg[-1].get("portal")
    if (not isinstance(edge, dict) or edge.get("src") != "demo:garion_1116" or edge.get("head_poly") is None
            or (edge.get("x0"),edge.get("y0")) != SOURCE or (edge.get("x1"),edge.get("y1")) != LAND
            or leg[-1].get("edges") != ["tp_push"]):
        return False
    for pts in (leg, written):
        a, b = pts[-2:]
        if ((a["x"],a["y"]) != SOURCE or (round(b["x"],4),round(b["y"],4)) != PUSH
                or b.get("mode") != "run" or set(b.get("flags") or ()) != {"narrow"}):
            return False
    try:
        with open(navstandtail.ARRIVAL_EXE,"rb") as f:
            return hashlib.sha256(f.read()).hexdigest() == navstandtail.ARRIVAL_SHA
    except OSError:
        return False


@contextmanager
def dispatch(ex, leg, written, path):
    landing = _paired_landing(ex, leg, written, path)
    if landing is not None:
        # No executable switch. The selected release implements portalend.
        with open(path, "ab") as stream:
            stream.write(("# portalend %.4f %.4f\n" % landing).encode("ascii"))
        yield landing
        return
    if not confirmed_path(ex, leg, written):
        yield False
        return
    # This route is new and private to this dispatch. Legacy readers ignore the comment.
    with open(path,"ab") as stream:
        stream.write(("# portalend %.4f %.4f\n" % LAND).encode("ascii"))
    previous = ex.exe
    ex.exe = navstandtail.ARRIVAL_EXE
    try:
        yield True
    finally:
        ex.exe = previous


def valid_result(m, res, armed):
    if res.get("result") != "portal_landed" or not armed:
        return False
    landing = LAND if armed is True else armed
    if landing not in (LAND, ENTRY_RECORDS["demo:b_1117"][1]):
        return False
    try:
        x, y = map(float, res["pos"].split(","))
        return math.isfinite(x) and math.isfinite(y) and m.yd_dist(x, y, *landing) <= 2.5
    except (TypeError, ValueError, KeyError, AttributeError):
        return False
