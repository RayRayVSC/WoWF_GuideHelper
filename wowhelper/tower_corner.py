"""Smooth the verified Mage Tower outdoor exit on the recorded outgoing street."""
import copy
import math

import navmap


_EXIT = (51.3424, 86.7916)
_CORNER = (51.4400, 86.3544)
_MID = (51.2846, 86.3597)
_STREET_GATES = ((51.2500, 86.1960), (51.1230, 86.1243))


def _mix(a, b, t):
    return tuple(round(x + t * (y-x), 4) for x, y in zip(a, b))


def _clear(m, path, barriers=None):
    barriers = m if barriers is None else barriers
    for a, b in zip(path, path[1:]):
        start = m.to_yd(*a)
        end = m.to_yd(*b)
        if (barriers.line_blocked(*start, *end, r=2.5) is not None or
                m._against_stepdown(start, end) is not None or
                any(navmap.dist_pt_seg(x, y, *start, *end) <= 2.0 for x, y, _ in m.known_stalls)):
            return False
        steps = max(1, math.ceil(math.dist(start, end) / .25))
        for i in range(steps+1):
            p = _mix(a, b, i / steps)
            if m.in_field(*p) is not None or m.in_nostep(*p) is not None:
                return False
    return True


def _street_join(m, leg, stop):
    """Locate two cross-sections of the street even when the planner merges or splits its edges."""
    a = (leg[stop]["x"], leg[stop]["y"])
    first = m.to_yd(*a)
    last = m.to_yd(*_STREET_GATES[-1])
    gate_index = 0
    for i in range(stop+1, len(leg)):
        b = (leg[i]["x"], leg[i]["y"])
        if b[0] >= a[0]:
            return None
        while gate_index < len(_STREET_GATES) and b[0] <= _STREET_GATES[gate_index][0]:
            gate = _STREET_GATES[gate_index]
            crossing = _mix(a, b, (gate[0]-a[0]) / (b[0]-a[0]))
            if m.yd_dist(*crossing, *gate) > .45:
                return None
            gate_index += 1
            if gate_index == len(_STREET_GATES):
                # Preserve the first point beyond the join and its original restrictions.
                return (i, crossing) if m.yd_dist(*crossing, *b) >= .65 else None
        if navmap.dist_pt_seg(*m.to_yd(*b), *first, *last) > 1.25:
            return None
        a = b
    return None


_WEST_STOPS = ((51.2200, 86.5300), (51.1556, 86.5448),
               (50.9436, 86.1164), (50.9460, 86.0320))
_WEST_NEXT = (50.8804, 85.9964)


def _west_barriers(m, border):
    # line_blocked adds 2.5 yd to every radius. Only this approach has
    # independent single-floor proof for a 0.5 yd margin at the tower.
    # The live map and its no-step check keep the original circle.
    view = copy.copy(m)
    view.shapes = [dict(s, r=s["r"] - (2.5 - .5)) if s is border else s for s in m.shapes]
    return view


def _west_street(driver, leg, label):
    """Round the four recorded stops before the unchanged street enters the tower levels zone."""
    m = driver.m
    stops = [i for i, p in enumerate(leg) if "stop" in (p.get("flags") or ())][:4]
    if len(stops) != 4:
        return leg
    end = stops[-1]
    if end + 1 >= len(leg) or m.yd_dist(leg[end+1]["x"], leg[end+1]["y"], *_WEST_NEXT) > .30:
        return leg
    if any(m.yd_dist(leg[i]["x"], leg[i]["y"], *pt) > .30 for i, pt in zip(stops, _WEST_STOPS)):
        return leg
    original = [(p["x"], p["y"]) for p in leg[:end+1]]
    if sum(m.yd_dist(*a, *b) for a, b in zip(original, original[1:])) > 18:
        return leg
    for i, p in enumerate(leg[:end+1]):
        allowed = {"narrow", "stop"} if i in stops else {"narrow"}
        if (p.get("mode") != "run" or p.get("tol") is not None or p.get("portal") is not None
                or any(p.get(k) for k in ("zone", "conn_pt", "water_step", "slow_jump"))
                or {"tp", "jump"}.intersection(p.get("edges") or ())
                or not set(p.get("flags") or ()).issubset(allowed)):
            return leg
    indices = getattr(driver, "_hs_map", None)
    if indices is not None and len(indices) != len(leg):
        return leg
    candidate = [original[0], _MID, _STREET_GATES[-1], original[-1]]
    border = next((s for s in getattr(m, "shapes", ()) if s.get("cat") == "levels"
                   and s.get("kind") == "circle" and (s.get("x"), s.get("y"), s.get("r"))
                   == (48.8, 86.7, 38.0)), None)
    if border is None:
        return leg
    barriers = _west_barriers(m, border)
    # Both corridors must be on one unambiguous floor. The first point past
    # the last stop lies over stacked floors; its incoming line is preserved.
    for path, clearance in ((original, .8), (candidate, 1.15)):
        if not _clear(m, path, barriers):
            return leg
        checks = driver._mesh3d_check_walkable_segs([path], min_clr_yd=clearance)
        if not checks or len(checks) != 1 or not isinstance(checks[0], dict) or checks[0].get("ok") is not True or (
                checks[0].get("min_clr_yd") or 0) < clearance:
            return leg
    sources = [0, stops[0], stops[2], end] + list(range(end+1, len(leg)))
    driver._hs_map = [indices[i] for i in sources] if indices is not None else sources
    driver.log("%s: rounded the four verified outdoor street stops" % label)
    return [leg[0]] + [dict(leg[i], x=x, y=y, flags=["narrow"])
                       for i, (x, y) in zip(sources[1:4], candidate[1:])] + leg[end+1:]


def smooth_exit(driver, leg, label):
    """Leave other routes and protected stops intact. Keep indices for walk feedback."""
    m = driver.m
    if len(leg) < 6 or m.mapid != 1453 or not getattr(m, "built", False) or not getattr(m, "cls", None):
        return leg
    start = (leg[0]["x"], leg[0]["y"])
    if m.yd_dist(*start, *_EXIT) > .65:
        return leg
    stop = next((i for i, p in enumerate(leg) if "stop" in (p.get("flags") or ())), None)
    if stop is None or stop == 0:
        return leg
    corner = leg[stop]["x"], leg[stop]["y"]
    if m.yd_dist(*corner, *_CORNER) > .85:
        return _west_street(driver, leg, label)
    crossing = _street_join(m, leg, stop)
    if crossing is None:
        return leg
    end, join = crossing
    prefix = leg[:end+1]
    xy = [(p["x"], p["y"]) for p in prefix]
    # The number of samples leading into the bend varies. They must progress
    # along the same short outgoing strip, without doubling back or leaving it.
    ax, ay = m.to_yd(*start)
    bx, by = m.to_yd(*corner)
    dx, dy = bx-ax, by-ay
    previous = 0.0
    for pt in xy[1:stop]:
        x, y = m.to_yd(*pt)
        fraction = ((x-ax)*dx + (y-ay)*dy) / (dx*dx + dy*dy)
        if not previous <= fraction <= 1 or navmap.dist_pt_seg(x, y, ax, ay, bx, by) > .65:
            return leg
        previous = fraction
    for i, p in enumerate(prefix):
        allowed = {"narrow", "stop"} if i == stop else {"narrow"}
        if (p.get("mode") != "run" or p.get("tol") is not None or p.get("portal") is not None or
                any(p.get(k) for k in ("zone", "conn_pt", "water_step", "slow_jump")) or
                {"tp", "jump"}.intersection(p.get("edges") or ()) or
                not set(p.get("flags") or ()).issubset(allowed)):
            return leg
    indices = getattr(driver, "_hs_map", None)
    if indices is not None and len(indices) != len(leg):
        return leg
    # Rejoin the original straight section before it approaches the levels boundary.
    paths = [xy[:-1] + [join], [start, _MID, join]]
    yards = [m.to_yd(*pt) for pt in paths[1] + [xy[-1]]]
    headings = [math.degrees(math.atan2(b[1]-a[1], b[0]-a[0])) for a, b in zip(yards, yards[1:])]
    turns = [(b-a+180) % 360-180 for a, b in zip(headings, headings[1:])]
    if not all(-38 < turn < 0 for turn in turns):
        return leg
    for kind, path in zip(("recorded", "rounded"), paths):
        if not _clear(m, path):
            driver.log("%s: tower exit kept the stop: %s path failed the ground check" % (label, kind))
            return leg
    proof = driver._mesh3d_check_walkable_segs(paths, min_clr_yd=1.15)
    if not proof or len(proof) != 2 or not all(isinstance(r, dict) and r.get("ok") is True and
                                               (r.get("min_clr_yd") or 0) >= 1.15 for r in proof):
        driver.log("%s: tower exit kept the stop: floor or clearance check failed (%s)" % (label, proof))
        return leg
    sources = [0, stop, end-1] + list(range(end, len(leg)))
    driver._hs_map = [indices[i] for i in sources] if indices is not None else sources
    driver.log("%s: rounded the verified outdoor tower exit corner" % label)
    return [leg[0], dict(leg[stop], x=_MID[0], y=_MID[1], flags=["narrow"]),
            dict(leg[end-1], x=join[0], y=join[1], flags=["narrow"])] + leg[end:]
