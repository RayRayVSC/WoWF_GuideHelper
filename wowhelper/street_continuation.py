"""Check a completed exit from a levels zone before reusing a known outdoor route."""
from array import array
import csv
import math
import os
import re

import navmap


# Only the normal append-only outputs of ingest for this leg may change.
SOURCES = {"walked.tsv": "seg", "mmwater.tsv": "src", "mmcover.tsv": "src",
           "open.tsv": "src", "void.tsv": "src", "stepdown.tsv": "src",
           "contacts.tsv": "src", "jumps.tsv": "src"}


def own_appends(m, before, prefix, route, reach, segments=None):
    if not before:
        return None
    after = m._input_sig()
    if not after:
        return None
    old = {n: (size, stamp) for n, size, stamp in before}
    new = {n: (size, stamp) for n, size, stamp in after}
    if old.keys() - new.keys():
        return None
    remaining = 8 << 20
    for name, state in new.items():
        if old.get(name) == state:
            continue
        offset = old.get(name, (0, None))[0]
        if name not in SOURCES or offset is None or not offset < state[0] <= offset + remaining:
            return None
        remaining -= state[0] - offset
        with open(m.path(name), "rb") as stream:
            columns = stream.readline(512).decode("utf-8-sig").rstrip("\r\n").split("\t")
            if SOURCES[name] not in columns:
                return None
            ix = columns.index(SOURCES[name])
            if offset:
                stream.seek(offset - 1)
                if stream.read(1) != b"\n":
                    return None
            payload = stream.read(state[0] - stream.tell())
            st = os.fstat(stream.fileno())
            if not payload.endswith(b"\n") or (st.st_size, st.st_mtime_ns) != state:
                return None
            for row in csv.reader(payload.decode("utf-8").splitlines(), delimiter="\t"):
                if len(row) != len(columns) or not (row[ix] == prefix or row[ix].startswith(prefix + ":")):
                    return None
                if name == "open.tsv" and row[columns.index("cls")] != "G":
                    return None
                if name in ("mmwater.tsv", "contacts.tsv", "stepdown.tsv", "jumps.tsv"):
                    record = dict(zip(columns, row))
                    if name == "stepdown.tsv":
                        a = m.to_yd(float(record["x0"]), float(record["y0"]))
                        b = m.to_yd(float(record["x1"]), float(record["y1"]))
                    else:
                        a = b = m.to_yd(float(record["x"]), float(record["y"]))
                    if not all(map(math.isfinite, a+b)) or any(
                            navmap.seg_seg_dist(*a, *b, *u, *v) <= reach for u, v in zip(route, route[1:])):
                        return None
                    if name == "jumps.tsv" and record.get("state") != "ok":
                        return None
                    if segments is not None:
                        segments.extend((*a, *b))
    return after if m._input_sig() == after else None


def outside_levels(m, xy):
    # Disjoint bounds are a conservative proof for every point on every segment,
    # including the short correction from the actual arrival to the retained plan.
    xs, ys = zip(*xy)
    bounds = min(xs), max(xs), min(ys), max(ys)
    zones = [s for s in m.read_nogo() if s.get("cat") == "levels"]
    for shape in zones:
        if shape["kind"] == "circle":
            x, y = m.to_yd(shape["x"], shape["y"])
            r = shape["r"]
            left, right, bottom, top = x-r, x+r, y-r, y+r
        elif shape["kind"] == "poly":
            x, y = zip(*(m.to_yd(*p) for p in shape["pts"]))
            left, right, bottom, top = min(x), max(x), min(y), max(y)
        else:
            return False
        if not (bounds[1] + 3 < left or bounds[0] - 3 > right or
                bounds[3] + 3 < bottom or bounds[2] - 3 > top):
            return False
    return bool(zones)


def clear_water_file(m, res, xy, reach, cells=None):
    """Validate the executor's complete, sorted WaterAll.Save output before reusing the route."""
    count = re.fullmatch(r"cells=(\d{1,7})/\d+", res.get("water") or "")
    files = navmap.water_files_for(res, res.get("csv"))
    if not count or int(count[1]) == 0 or len(files) != 1 or not res.get("waterfile") or res["waterfile"] == "-":
        return False
    path = files[0]
    expected = int(count[1])
    xs, ys = zip(*xy)
    left, right = min(xs) - reach, max(xs) + reach
    bottom, top = min(ys) - reach, max(ys) + reach
    last = None
    rows = 0
    try:
        named = res["waterfile"]
        if not os.path.isabs(named):
            named = os.path.join(os.path.dirname(res.get("csv") or ""), named)
        if not os.path.samefile(named, path):
            return False
        with open(path, "rb") as stream:
            st = os.fstat(stream.fileno())
            if not 0 < st.st_size <= (8 << 20):
                return False
            for line in iter(lambda: stream.readline(128), b""):
                if len(line) >= 128 or not line.endswith(b"\n") or rows >= expected:
                    return False
                x, y, seen = map(float, line.split())
                if not (0 <= x <= 100 and 0 <= y <= 100 and math.isfinite(seen) and seen >= 0):
                    return False
                if last is not None and (x, y) <= last:
                    return False
                last = (x, y)
                rows += 1
                a, b = m.to_yd(x, y)
                if cells is not None:
                    cells.extend((a, b))
                if left <= a <= right and bottom <= b <= top and any(
                        navmap.dist_pt_seg(a, b, *u, *v) <= reach for u, v in zip(xy, xy[1:])):
                    return False
            end = os.stat(path)
            return rows == expected and (st.st_ino, st.st_size, st.st_mtime_ns) == (
                end.st_ino, end.st_size, end.st_mtime_ns)
    except (OSError, ValueError):
        return False


def certify(driver, leg, rest, res, info, plan, before, outdoor_origin, history):
    """Return the validated signature, or None to use the ordinary fresh-plan path."""
    if not before or not rest or len(rest) < 2 or not leg:
        return None
    if any(p.get("zone") for p in rest) or any(p.get("portal") is not None for p in leg + rest):
        return None
    if not plan.ok or plan.explore or getattr(plan, "explore_partial", False) or getattr(plan, "against_unproven", 0):
        return None
    if not info.get("rows") or info["rows"] != info.get("clean") or info.get("contact_pts"):
        return None
    m = driver.m
    try:
        if not outdoor_origin and m.in_levels(leg[0]["x"], leg[0]["y"]) is None:
            return None
        if not driver.pos or not 0 <= float(res["arr_err_yd"]) <= .5:
            return None
        p = tuple(map(float, res["pos"].split(",")))
        if len(p) != 2 or not all(map(math.isfinite, p)) or m.yd_dist(*p, *driver.pos[:2]) > .05:
            return None
        if not m.yd_dist(*p, rest[0]["x"], rest[0]["y"]) <= .5:
            return None
        observed = (array("d"), array("d"))
        sig = certify_route(driver, rest, res, before, driver.leg_no, history, observed)
        if sig is None:
            return None
        evidence = history + (observed,)
        if sum(a.itemsize * len(a) for pair in evidence for a in pair) > (8 << 20):
            return None
        return sig, evidence
    except (OSError, KeyError, IndexError, UnicodeError, ValueError, csv.Error):
        return None


def prior_clear(history, xy, water_reach, terrain_reach):
    """Check observations retained since the last build against this exact new polyline."""
    xs, ys = zip(*xy)
    left, right = min(xs), max(xs)
    bottom, top = min(ys), max(ys)
    for cells, segments in history:
        coords = iter(cells)
        for a, b in zip(coords, coords):
            if left-water_reach <= a <= right+water_reach and bottom-water_reach <= b <= top+water_reach and any(
                    navmap.dist_pt_seg(a, b, *u, *v) <= water_reach for u, v in zip(xy, xy[1:])):
                return False
        coords = iter(segments)
        for a, b, c, d in zip(coords, coords, coords, coords):
            if (max(a,c) < left-terrain_reach or min(a,c) > right+terrain_reach or
                    max(b,d) < bottom-terrain_reach or min(b,d) > top+terrain_reach):
                continue
            if any(navmap.seg_seg_dist(a, b, c, d, *u, *v) <= terrain_reach for u, v in zip(xy, xy[1:])):
                return False
    return True


def certify_route(driver, route, res, before, leg_no, history=(), observed=(None, None)):
    """Check the actual starting position and path, including any final smoothing."""
    m = driver.m
    try:
        if len(route) < 2 or not driver.pos or any(p.get("zone") or p.get("portal") is not None for p in route):
            return None
        xy = [m.to_yd(*driver.pos[:2])] + [m.to_yd(q["x"], q["y"]) for q in route]
        if not all(math.isfinite(v) for point in xy for v in point):
            return None
        if not outside_levels(m, xy):
            return None
        # Check even previously known cells. Another reading at close range can
        # upgrade an old distant sighting. Only test points inside the padded box.
        reach = max(6.0, float(driver.cfg.get("kept_plan_water_yd", 6.0))) + .5
        if not clear_water_file(m, res, xy, reach, observed[0]):
            return None
        # Map water can also mark both sides and the end margins of a bridge.
        margin = (float(getattr(m, "bridge_side_yd", navmap.BRIDGE_SIDE_YD)) +
                  float(getattr(m, "bridge_margin_yd", navmap.BRIDGE_MARGIN_YD)) + 1.5)
        terrain_reach = max(reach, margin)
        if not prior_clear(history, xy, reach, terrain_reach):
            return None
        return own_appends(m, before, "exec:%s:%d" % (driver.session, leg_no), xy, terrain_reach, observed[1])
    except (OSError, KeyError, IndexError, UnicodeError, ValueError, csv.Error):
        return None
