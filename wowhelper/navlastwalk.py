"""Carry a clean outdoor approach across two interactive orders as a held build.

This is only an optimization for an ordinary, single visit. Never mark the saved
snapshot current, write a checkpoint, skip ingest or make a route using new edges.
"""
import copy
import math
import os
import re

import navmap


WALK = "walked.tsv"
COVER = "mmcover.tsv"
LIMIT = 1 << 20
MAX_ROWS = 4096
MAX_YARDS = 850.
HEADER = b"seg\tt\tx\ty\tsrc\tflags"


def single_visit(m, driver):
    """The caller supplies a driver only for the menu's one forced visit."""
    return bool(driver and driver.m is m and m.mapid == 1453 and driver.menu_handoff and driver.lazy_possible()
                and driver.cfg.get("deferred_end_at_walk", True)
                and driver.pos and getattr(driver, "_defer_rec", None) is None
                and os.environ.get("NAVDRIVE_MENU_HANDOFF") == "1"
                and os.environ.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") == "1"
                and os.environ.get("NAVMAP_FULL_BUILD") != "1")


def prepare(m, driver, attrs):
    import navsnap
    if not single_visit(m, driver):
        return None
    folder, meta, why = navsnap.current(m)
    if why or meta.get("format") != navsnap.SHARED_GROUND_FORMAT:
        return None
    sig = m._input_sig()
    if not sig:
        return None
    old = {n: (sz, ts) for n, sz, ts in meta["inputs"]}
    now = {n: (sz, ts) for n, sz, ts in sig}
    changed = {n for n in old.keys() | now.keys() if old.get(n) != now.get(n)}
    if changed not in ({WALK}, {WALK, COVER}) or not old.get(WALK) or not now.get(WALK):
        return None
    size, stamp = old[WALK]
    if not 0 < size < now[WALK][0] <= size + LIMIT or now[WALK][1] <= stamp:
        return None
    if any(name not in now or (name in old and now[name][0] <= old[name][0]) for name in changed):
        return None
    cells = m._cell_sig()
    if ([r for r in meta["cell_sig"] if r[0] not in changed] !=
            [list(r) for r in cells if r[0] not in changed]):
        return None
    if any((name, *now[name]) not in cells for name in changed):
        return None
    if navsnap.why_stale(m, folder, meta, attrs, check_inputs=False):
        return None
    # These signatures are for the before/after race check only. The map itself retains
    # the original signature, and its missing observations are folded by the regular builder.
    check = dict(meta, inputs=navsnap._norm(sig), cell_sig=navsnap._norm(cells))
    return folder, check, dict(driver=driver, before=meta["inputs"], sig=sig, cells=cells, size=size,
                               end=now[WALK], coverage=COVER in changed)


def _rows(m, data, cache):
    offset = data["size"]
    if not cache or cache.get("offset") != offset or type(cache.get("crc")) is not int:
        return
    path = m.path(WALK)
    if m._prefix_crc(path, offset) != cache["crc"]:
        return
    with open(path, "rb") as f:
        if f.readline(128).rstrip(b"\r\n") != HEADER:
            return
        f.seek(offset - 1)
        if f.read(1) != b"\n":
            return
        tail = f.read(LIMIT + 1)
        st = os.fstat(f.fileno())
        if (len(tail) > LIMIT or not tail.endswith(b"\n") or
                (st.st_size, st.st_mtime_ns) != data["end"] or len(tail) + offset != st.st_size):
            return
    lines = tail[:-1].split(b"\n")
    if not 2 <= len(lines) <= MAX_ROWS:
        return
    last = cache.get("last")
    name = None
    points = []
    length = 0.
    for line in lines:
        seg, t, x, y, source, flags = line.removesuffix(b"\r").decode("ascii").split("\t")
        if (source != "exec" or not re.fullmatch(r"[\w:.-]{1,120}", seg) or
                not re.fullmatch(r"0x[0-9a-fA-F]{1,8}", flags) or (name and name != seg)
                or (last and seg == last[0])):
            return
        name = seg
        bits = int(flags, 16)
        if not bits & (1 << navmap.F1_POS_VALID) or bits & (navmap.F1_DIRTY | 1 << navmap.F1_INDOORS):
            return
        t, x, y = float(t), float(x), float(y)
        if not (0. < x < 100. and 0. < y < 100. and math.isfinite(t) and t > 0):
            return
        wx, wy = m.to_yd(x, y)
        if points:
            a, b, old = points[-1]
            step = math.hypot(wx-a, wy-b)
            if step > 3. or not 0. < t-old <= navmap.EXEC_JOIN_S:
                return
            length += step
            if length > MAX_YARDS:
                return
        points.append((wx, wy, t))
    return points, length


def _clear(m, points):
    # A segment is never more than three yards long. Keep a margin from all level,
    # portal, avoidance and hazard shapes, including polygons crossing a segment.
    for shape in m.shapes:
        if shape["kind"] == "circle":
            sx, sy = m.to_yd(shape["x"], shape["y"])
            limit = shape["r"] + 4.5
            if any(math.hypot(x-sx, y-sy) <= limit for x, y, _ in points):
                return False
        elif shape["kind"] == "poly":
            xs, ys = zip(*(m.to_yd(*p) for p in shape["pts"]))
            low, high = min(xs)-4.5, max(xs)+4.5
            bot, top = min(ys)-4.5, max(ys)+4.5
            if any(low <= x <= high and bot <= y <= top for x, y, _ in points):
                return False
        else:
            return False
    for (a, b, _), (x, y, _) in zip(points, points[1:]):
        steps = max(1, math.ceil(math.hypot(x-a, y-b) / .5))
        for k in range(steps+1):
            u, v = a+(x-a)*k/steps, b+(y-b)*k/steps
            if m.cls_at(u/m.sx, v/m.sy) not in (navmap.VERIFIED, navmap.SEED):
                return False
            if not any(m.galive[i] and m.gkind[i] in (navmap.VERIFIED, navmap.SEED)
                       for _, i in m.nodes_near(u, v, .75)):
                return False
            if m._eps_near(u, v, 1.5):
                return False
    return True


def validate(m, st, data):
    import navsnap
    if navsnap._norm(st.get("_inputs_sig_built")) != data["before"]:
        return False
    track = _rows(m, data, st.get("_wcache"))
    if not track or not st.get("_built_here") or not st.get("built_once"):
        return False
    points, length = track
    view = copy.copy(m)
    vars(view).update(st)
    view.built = True
    start = data["driver"].pos[:2]
    if (view.in_nostep(*start) or view.in_hazard_shape(*start) or view.in_avoid(*start)
            or not view.nodes_near(*view.to_yd(*start), view.ON_GRAPH_YD)
            or not _clear(view, points)):
        return False
    data.update(length=length, count=len(points))
    return True


def hold(m, data):
    driver = data["driver"]
    m.built = False
    if not m.hold_build():
        raise ValueError("cannot hold old snapshot")
    driver._defer_rec = dict(kind="end", label="previous menu visit", leg=0, lazy=True, lazy_legs=1,
                             lazy_yd=data["length"], news=True, walks=0, walk_sig=data["sig"],
                             walk_cells=data["cells"])
    m._snap["last_walk_hold"] = m._snap["attached"]["folder"]


def unchanged(m, rec):
    return m._input_sig() == rec["walk_sig"] and m._cell_sig() == rec["walk_cells"]
