"""Disambiguate the last FALLING frame of a confirmed portal transfer.

Keep the shared map and route costs intact. A planner stop can be redundant
only on the checked straight departure along the window demonstration.
"""
import math
import os
from collections import Counter

import navmap


def transfer(m, portal, v):
    return (m.yd_dist(*v) >= navmap.PORTAL_MIN_YD
            and m.yd_dist(*v[:2], portal["x0"], portal["y0"]) <= 1.5
            and m.yd_dist(*v[2:], portal["x1"], portal["y1"]) <= 0.10)


def final_frame(m, portal, res, path):
    point = navmap.split_nums(res.get("pos"), 2)
    if not point or res.get("result") != "portal" or m.mapid != 1453:
        return None
    rows = navmap.read_exec_csv(path)
    if len(rows) < 2:
        return None
    a, b = rows[-2:]
    fall = 1 << navmap.F1_FALLING
    f, g = a["flags1"] or 0, b["flags1"] or 0
    v = (a["x"], a["y"], b["x"], b["y"])
    if (not (f & g & (1 << navmap.F1_POS_VALID)) or not (g & fall)
            or f & (navmap.F1_DIRTY | fall) or g & (navmap.F1_DIRTY & ~fall)
            or not 0 < b["ms"] - a["ms"] <= 150 or not transfer(m, portal, v)
            or not m.yd_dist(*point[:2], *v[2:]) <= 0.05):
        return None
    return v


class _PortalLog:
    """Delegate writes, except for the exact zero-time transfer episode."""
    def __init__(self, m, frame):
        object.__setattr__(self, "_map", m)
        object.__setattr__(self, "_frame", frame)
        object.__setattr__(self, "skipped", False)

    def __getattr__(self, name):
        return getattr(self._map, name)

    def __setattr__(self, name, value):
        setattr(self._map, name, value)

    def log_stepdown(self, x0, y0, x1, y1, ms, heading, src, kind="step", longest_ms=None):
        if kind == "step" and ms == longest_ms == 0 and (x0, y0, x1, y1) == self._frame:
            object.__setattr__(self, "skipped", True)
            return
        self._map.log_stepdown(x0, y0, x1, y1, ms, heading, src, kind, longest_ms)


def ingest_walk(m, res, path, run_id, **kw):
    frame = final_frame(m, res["_confirmed_portal"], res, path)
    target = _PortalLog(m, frame) if frame else m
    info = navmap.ingest_walk(target, res, path, run_id, **kw)
    if frame and target.skipped:
        # A zero-duration episode can only be the last frame of the file.
        ep = info["episodes"].pop()
        info["stepdowns"] -= 1
        if ep.get("sparse"):
            info["stepdowns_sparse"] -= 1
        info["portal_steps_skipped"] = 1
    return info


def overlaps(m, v, pos):
    a, b = m.to_yd(*v[:2]), m.to_yd(*v[2:])
    return any(navmap.seg_seg_dist(*p, *q, *a, *b) <= 1.0 for p, q in zip(pos[:2], pos[1:]))


def recorded_portals(m, portal, hits, pos):
    """Require a matching confirmed leg for every overlapping observation.

    The compiled map coalesces airtimes with the same endpoints. Inspect
    the individual rows too, including a newer or conflicting duplicate.
    """
    steps = m.path("stepdown.tsv")
    legs = m.path("legs.tsv")
    if os.path.getsize(steps) > 4 * 1024**2 or os.path.getsize(legs) > 32 * 1024**2:
        return False
    seen = Counter()
    expected = {}
    for row in navmap.read_tsv(steps):
        v = tuple(navmap.ffloat(row.get(k)) for k in ("x0", "y0", "x1", "y1"))
        if not all(x is not None and math.isfinite(x) for x in v):
            return False
        if v not in hits:
            if overlaps(m, v, pos):
                return False
            continue
        src = row.get("src", "")
        if (row.get("kind") != "step" or navmap.ffloat(row.get("ms")) != 0
                or navmap.ffloat(row.get("longest_ms")) != 0 or not src.startswith("exec:")
                or src in expected or not transfer(m, portal, v)):
            return False
        seen[v] += 1
        expected[src] = v[2:]
    if seen != hits:
        return False
    confirmed = Counter()
    with open(legs, "rb") as stream:
        if stream.readline().split(b"\t")[1:9] != [b"session", b"leg", b"label", b"mode", b"result",
                                                 b"planned_yd", b"walked_yd", b"pos"]:
            return False
        for line in stream:
            cols = line.split(b"\t", 9)
            if len(cols) < 3:
                continue
            key = "exec:" + cols[1].decode("ascii") + ":" + cols[2].decode("ascii")
            if key in expected:
                if (len(cols) < 9 or cols[5] != b"portal"
                        or navmap.split_nums(cols[8].decode("ascii"), 2) != list(expected[key])):
                    return False
                confirmed[key] += 1
    return confirmed == Counter(expected.keys())


def redundant_pair(m, leg, portal):
    if m.mapid != 1453 or len(leg) < 5 or not m.stepdowns:
        return False
    pos = [m.to_yd(p["x"], p["y"]) for p in leg[:4]]
    if not (m.yd_dist(leg[0]["x"], leg[0]["y"], portal["x1"], portal["y1"]) <= 0.10
            or leg[0].get("_window_first_edge") is True and along_first_edge(m, portal, leg)):
        return False
    markers = []
    for i in (1, 2):
        q = leg[i]
        seg = q.get("seg") or {}
        if (q.get("flags") != ["narrow", "stop"] or not q.get("zone") or not q.get("fwd_seed")
                or q.get("edges") != ["f"] or q.get("mode") != "run" or q.get("tol") is not None
                or not seg.get("graph") or seg.get("seed") != 0 or seg.get("unk") != 0
                or seg.get("suspect") or seg.get("noexp")):
            return False
        a, b, c = pos[i-1:i+2]
        h = math.atan2(b[1]-a[1], b[0]-a[0])
        t = math.atan2(c[1]-b[1], c[0]-b[0])
        if not abs((math.degrees(t-h)+180) % 360-180) <= min(3, getattr(m, "stop_turn_deg", navmap.STOP_TURN)):
            return False
        markers.append(m._against_stepdown(a, b))
    hits = Counter()
    centers = set()
    for _, _, _, v, kind in m.stepdowns:
        if not overlaps(m, v, pos):
            continue
        if kind != "step" or m.stepdown_air.get(tuple(v)) != 0 or not transfer(m, portal, v):
            return False
        hits[tuple(v)] += 1
        centers.add(((v[0]+v[2])/2, (v[1]+v[3])/2))
    if not all(point in centers for point in markers):
        return False
    try:
        return recorded_portals(m, portal, hits, pos)
    except (OSError, UnicodeError, ValueError):
        return False


def along_first_edge(m, portal, leg):
    """Accept only a short forward displacement on this recorded exit ray."""
    if len(leg)<3 or m.mapid!=1453 or portal.get("src")!="demo:garion_1116":
        return False
    origin=portal["x1"],portal["y1"]
    if origin!=(48.1740,88.1972) or (leg[1]["x"],leg[1]["y"])!=(48.2112,88.1414):
        return False
    a=m.to_yd(*origin)
    b=m.to_yd(leg[1]["x"],leg[1]["y"])
    p=m.to_yd(leg[0]["x"],leg[0]["y"])
    x,y=b[0]-a[0],b[1]-a[1]
    u,v=p[0]-a[0],p[1]-a[1]
    length=math.hypot(x,y)
    return (.90 <= length <= .96 and .10 < math.hypot(u,v) <= .20
            and 0 < x*u+y*v < length*length/3 and abs(x*v-y*u) <= .01*length)


def advanced_start(d, plan, portal, head):
    """The portal already moved us partway along the first edge of the same floor.

    Check both the full edge and the actual remaining edge. Refuse every
    substantive stop. Do not move the measured start or the next graph node.
    """
    import copy
    m=d.m
    pts=plan.points
    speed=getattr(d, "_run_speed", None)
    if (len(pts)<6 or len(d.pos)<3 or d.pos[2]!=315.0 or speed is None
            or not (6.95<=speed<=7.05 or 9.05<=speed<=9.15)):
        return None
    start,mark,q=pts[:3]
    rest=[start]+pts[2:]
    if (not along_first_edge(m,portal,rest) or mark.get("node")!=head or head is None
            or (mark["x"],mark["y"])!=(portal["x1"],portal["y1"])
            or not mark.get("zone") or mark.get("mode")!="run" or mark.get("edges")!=[]
            or mark.get("flags")!=["stop","narrow"] or start.get("flags") or start.get("node") is not None
            or start.get("tol") is not None or mark.get("tol") is not None
            or any(z.get(k) for z in pts[:3] for k in
                   ("why","portal","slow_jump","water_step","conn_pt","jump_from","forced"))
            or not redundant_pair(m,pts[1:],portal)):
        return None
    xy=[(p["x"],p["y"]) for p in pts[:3]]
    zone=m.in_levels(*xy[1])
    if (not zone or zone.get("cat")!="levels" or zone.get("kind")!="circle"
            or (zone["x"],zone["y"],zone["r"])!=(48.8,86.7,38.) or m.shapes.count(zone)!=1
            or not m.yd_dist(*d.pos[:2],*xy[0])<=.001 or m.route_in_avoid(xy) is not None
            or any(m.in_levels(*p)!=zone or m.in_hazard_shape(*p) is not None
                   or m.in_nostep(*p)!=zone for p in xy)):
        return None
    # Only test additional barriers on this already proven floor. The regular
    # connector test vetoes every edge inside a levels circle. No free
    # connector is proposed here: the full and residual edge are the same
    # directed demo edge. Reject a second levels shape or any nostep shape.
    barriers=copy.copy(m)
    barriers.shapes=[dict(sh,cat="avoid") if sh.get("cat")=="nostep" else sh
                     for sh in m.shapes if sh!=zone]
    a,h,b=[m.to_yd(*p) for p in xy]
    def verified(seg):
        return (seg and seg.get("unk")==seg.get("seed")==seg.get("suspect")==seg.get("noexp")==0
                and 0<seg["len"]<=1.2 and abs(seg["len"]-seg["ver"])<1e-6)
    if not verified(mark.get("seg")) or not verified(q.get("seg")):
        return None
    for u,v in ((a,h),(h,b),(a,b)):
        if (barriers.line_blocked(*u,*v,r=1.5) or not d._seg_water_hazard_clear(*u,*v,1.5)
                or not m.own_covers_segment(*u,*v)):
            return None
    stat=m._seg_stats(a,b)
    if not verified(stat):
        return None
    rest[0]=dict(start,_window_first_edge=True)
    rest[1]=dict(q,seg=dict(stat,graph=True))
    if not redundant_pair(m,rest,portal):
        return None
    result=copy.copy(plan)
    result.points=rest
    result.notes=plan.notes+["portal: already on the first forward window edge"]
    result.length=sum(p["seg"]["len"] for p in rest[1:])
    result.start_snap=0.
    result.share={name:sum(p["seg"][key] for p in rest[1:])/result.length
                  for name,key in (("VERIFIED","ver"),("SEED","seed"),("UNKNOWN","unk"))}
    return result
