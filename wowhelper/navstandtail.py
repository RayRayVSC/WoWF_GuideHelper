"""Prefer a complete, single demonstration for the Sanctum portal arrival.

When several traces start at the exact same portal head, the graph ties
on node order. The selected trace can walk past the NPC several times
before a final join to the trace that actually opened the window.
"""
import hashlib
import math
import os

import navmap

# navmenu.MAGE_EXIT_NPCS and the first segment of route_F.
EXIT_START = (48.9792, 86.4952)
EXIT_NEXT = (49.0080, 86.7772)
ARRIVAL_STEP = "navset:corridoraim:1"
ARRIVAL_EXE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nav_bend_pair_1213.exe")
ARRIVAL_SHA = "761a9a2a435f56972d934e85adaf28c1eb6e1d8e8f0378d2e7bef04ef03c2bec"


def arrival_command(ex, steps):
    """Keep the configured executor for every other command and on rollback."""
    old = [s for s in steps if s != ARRIVAL_STEP]
    if (ex.mapid != 1453 or str(ex.keep_npc) != "211033" or steps.count(ARRIVAL_STEP) != 1
            or os.path.basename(ex.exe) != "nav_r33sel2.exe" or ex.ghost):
        return ex.exe, old
    pivot = steps.index(ARRIVAL_STEP)
    tail = steps[pivot+1:]
    if (not tail or not tail[0].startswith("walk2:") or len(tail) > 2
            or len(tail) == 2 and not tail[1].startswith("fullshot:")
            or any(not s.startswith("navset:") for s in steps[:pivot])):
        return ex.exe, old
    try:
        with open(ARRIVAL_EXE, "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() == ARRIVAL_SHA:
                return ARRIVAL_EXE, steps
    except OSError:
        pass
    return ex.exe, old


def xy(pt):
    return pt["x"], pt["y"]


def distance(m, a, b):
    return m.yd_dist(a[0], a[1], b[0], b[1])


def folded(m, points):
    count = 0
    for a, b, c in zip(points, points[1:], points[2:]):
        if "stop" not in (b.get("flags") or ()):
            continue
        x, y = m.to_yd(*xy(a))
        u, v = m.to_yd(*xy(b))
        s, t = m.to_yd(*xy(c))
        delta = math.degrees(math.atan2(t-v, s-u) - math.atan2(v-y, u-x))
        if abs((delta + 180) % 360 - 180) >= 155:
            count += 1
    return count >= 2


def window_head(m, portal, landing):
    # Must be the same directed arrival, tied to the same *graph head*
    # and also recorded at identical coordinates by the window demo.
    rows = [r for r in navmap.read_tsv(m.path("demo_stands.tsv"))
            if r.get("npc_id") == "211033" and r.get("window") == "1"]
    if len(rows) != 1 or tuple(navmap.ffloat(rows[0].get(k)) for k in ("x", "y")) != EXIT_START:
        return None
    src = rows[0].get("src") or ""
    if not src.startswith("demo:") or src == portal["src"]:
        return None
    ties = [p for p in m.gportals if p["src"] == src and p["head"] == portal["head"]
            and (p["x1"], p["y1"]) == landing and distance(m, (p["x0"], p["y0"]),
                                                           (portal["x0"], portal["y0"])) <= 2.0]
    if len(ties) != 1:
        return None
    prefix = "seed:demo_" + src[5:] + ":"
    heads = [i for dist, i in m.nodes_near(*m.to_yd(*landing), 0.01)
             if dist < 1e-5 and m.galive[i] and m.garc[i] == 0
             and (m.seed_line_src(i) or "").startswith(prefix)]
    return heads[0] if len(heads) == 1 else None


def single_line(d, head, points):
    m = d.m
    prev = head
    seed = 0.0
    for a, q in zip(points, points[1:]):
        seg = q.get("seg") or {}
        i = q.get("node")
        if (i is None or not 0 <= i < len(m.gpoly) or not m.galive[i] or m.gpoly[i] != m.gpoly[head]
                or not q.get("zone") or q.get("portal") or q.get("tol") is not None
                or (q.get("mode") == "walk" and q.get("why") != "npc")
                or set(q.get("flags") or ()) - {"narrow", "stop"}
                or not q.get("fwd_seed") or list(q.get("edges") or ()) != ["f"]
                or not seg.get("graph") or seg.get("suspect") or seg.get("noexp") or seg.get("unk") != 0
                or not 0 < seg.get("len", 0) <= 1.2 or not 0 <= seg.get("seed", -1) <= seg["len"]
                or seg.get("ver", 0) + seg["seed"] < seg["len"] - 1e-5
                or not any(j == i for j, _ in m.gadj[prev])
                or m.in_hazard_shape(*xy(q)) is not None or m.in_avoid(*xy(q)) is not None
                or not d._seg_water_hazard_clear(*m.to_yd(*xy(a)), *m.to_yd(*xy(q)), 1.5)):
            return False
        prev = i
        seed += seg["seed"]
    return seed <= 5.0


def select(d, original, portal, goal, alt, plan_from, max_leg):
    """Use normal planning, level proof and leg limits. Never splice routes."""
    m = d.m
    landing = (portal["x1"], portal["y1"])
    if (m.mapid != 1453 or str(getattr(d.ex, "keep_npc", "")) != "211033"
            or portal.get("head") is None or not (portal.get("src") or "").startswith("demo:")
            or not distance(m, d.pos, landing) <= 0.20 or not distance(m, goal, EXIT_START) <= 0.25
            or not distance(m, alt, EXIT_START) < 1.0 or not 10 <= len(original.points) <= 80
            or not distance(m, xy(original.points[-1]), EXIT_START) <= 0.25
            or not folded(m, original.points[-10:])):
        return None
    trusted = d.talk_trust("211033", alt)[:2]
    if not distance(m, trusted, EXIT_START) <= 0.25:
        return None
    head = window_head(m, portal, landing)
    if head is None:
        return None
    plan = plan_from(m.cont_of(head))
    if (not plan.ok or plan.approach != "followed" or plan.length + 5 > original.length
            or not 8 <= len(plan.points) <= 42 or getattr(plan, "portals", None)
            or not distance(m, xy(plan.points[0]), d.pos) <= 0.05
            or not distance(m, xy(plan.points[-1]), EXIT_START) <= 1.0):
        return None
    if distance(m, d.pos, landing) > 0.10:
        import navportalstep
        plan = navportalstep.advanced_start(d, plan, portal, head)
        if plan is None:
            return None
    pts, full = navmap.cut_leg(m, plan.points, d.cfg["leg_explore_yd"], d.cfg["leg_seed_yd"], max_leg)
    if not full or not single_line(d, head, pts):
        return None
    # Stop on a node of this recording, beside the next trip's exit line.
    # Never move a point or skip a planned safety stop.
    for i in range(len(pts)-2, max(0, len(pts)-7), -1):
        p = xy(pts[i])
        if (2.15 <= distance(m, p, alt) <= 3.25 and 2.2 <= distance(m, p, trusted) <= 2.7
                and pts[i]["seg"]["seed"] == 0 and at_checkpoint(m, p, p, trusted, alt)
                and all(not (set(q["flags"]) - {"narrow"}) for q in pts[i:])):
            return plan, p
    return None


def at_checkpoint(m, pos, stop, trusted, alt):
    """Deny a stale position before any key, turn or label selection."""
    return (distance(m, pos, stop) <= 0.35 and distance(m, pos, EXIT_START) <= 2.9
            and navmap.dist_pt_seg(*m.to_yd(*pos[:2]), *m.to_yd(*EXIT_START), *m.to_yd(*EXIT_NEXT)) <= 0.7
            and 2.0 <= distance(m, pos, trusted) <= 3.5 and 2.0 <= distance(m, pos, alt) <= 3.5)


def steer(ex, departure_speed=None):
    # Same 500 ms correction timer, speed, cross-track and hazard limits.
    # The short recorded kink needs a steadier aim, only for this dispatch.
    ex.walk_before_once = list(getattr(ex, "walk_before_once", None) or []) + [
        "navset:calmtolnarrowyd:0.40", "navset:steermsknarrow:0.60", "navset:revholddeg:20"]
    # At aspect speed, a 15 yd aim ends just before the bend. Look one
    # yard farther along the same narrow route. Keep the 0.40 yd chord
    # bound and all stop and re-aim limits, including at slower speeds.
    if departure_speed is not None and 9.05 <= departure_speed <= 9.15:
        ex.walk_before_once.append("navset:calmmaxyd:16")
    if (departure_speed is not None and (6.95 <= departure_speed <= 7.05 or 9.05 <= departure_speed <= 9.15)
            and getattr(ex, "mapid", None) == 1453 and str(getattr(ex, "keep_npc", "")) == "211033"):
        ex.walk_before_once.append(ARRIVAL_STEP)
