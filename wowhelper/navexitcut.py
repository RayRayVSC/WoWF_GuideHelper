"""Move a risky two-leg checkpoint to an existing straight outdoor waypoint.

The first leg can only get shorter. The normal driver still ingests every observation
and certifies the remaining route and the final smoothed path before dispatch.
"""
import math
import os

import navmap
from navthrough import CUT
from street_continuation import outside_levels


def _plain(point):
    seg = point.get("seg") or {}
    return (point.get("mode") == "run" and not point.get("flags") and not point.get("zone")
            and seg.get("seed") == 0 and seg.get("wdist") is None and seg.get("odist") is None)


def prefix(driver, plan, old, limit, budget):
    """Select a two-leg split, never a join or permission to skip a map check."""
    m, cfg = driver.m, driver.cfg
    if (m.mapid != 1453 or limit != CUT or cfg.get("leg_max_yd") != CUT
            or os.environ.get("NAVDRIVE_MENU_HANDOFF") != "1" or not driver.menu_handoff
            or not getattr(driver, "_in_visit", False) or getattr(driver.ex, "ghost", False)
            or not cfg.get("kept_plan_enabled", True) or not cfg.get("rule1_run_all")
            or budget.get("legs") or budget.get("water_pass_walk") or budget.get("water_pass_row")
            or getattr(driver, "_defer_rec", None) or not m.built or m.build_held()
            or not plan.ok or plan.explore or getattr(plan, "explore_partial", False)
            or getattr(plan, "against_unproven", 0) or getattr(plan, "portals", 0)
            or plan.share.get("UNKNOWN") != 0 or not CUT < plan.length <= 1.5*CUT
            or not 3 <= len(old) < len(plan.points)+1 or len(plan.points) > 512
            or not any(q.get("zone") for q in old) or not getattr(m, "stepdowns", None)):
        return None
    points = plan.points
    if (any(q.get("portal") is not None or q.get("conn_pt") or "tp" in (q.get("edges") or ())
            or set(q.get("flags") or ()) & {"explore", "noedge"} for q in points)
            or any((q.get("seg") or {}).get("unk") != 0 or q["seg"].get("suspect") for q in points[1:])):
        return None
    old_xy = [m.to_yd(q["x"], q["y"]) for q in old]
    # _cut_leg stops at the previous vertex when at most 0.5 yard remains.
    # Establish separately that neither a seed nor an exploration limit cut it.
    length = sum(math.dist(a,b) for a,b in zip(old_xy,old_xy[1:]))
    if not CUT-.5 <= length <= CUT+1e-6:
        return None
    _, whole = navmap.cut_leg(m,points,cfg["leg_explore_yd"],cfg["leg_seed_yd"],2*CUT)
    if not whole:
        return None
    # A recorded step near the ordinary cut is a predictor only. Any step
    # observed on this walk remains subject to the unmodified evidence checks.
    if not m._eps_near(*old_xy[-1],40.):
        return None
    sig = getattr(m, "_inputs_sig_built", None)
    if not sig or sig != m._input_sig():
        return None
    xy = [m.to_yd(q["x"], q["y"]) for q in points]
    if not all(math.isfinite(v) for pair in xy for v in pair):
        return None
    arc = [0.]
    for a,b in zip(xy,xy[1:]):
        arc.append(arc[-1]+math.dist(a,b))
    # Leave space for the measured position correction on the second leg.
    for i in range(1,len(points)-1):
        if arc[i] > .6*CUT:
            break
        if arc[i] < .5*CUT or arc[-1]-arc[i] > CUT-2.:
            continue
        if not _plain(points[i]) or not _plain(points[i+1]):
            continue
        a,b,c = xy[i-1:i+2]
        if min(math.dist(a,b),math.dist(b,c)) < 3.:
            continue
        dx,dy = b[0]-a[0],b[1]-a[1]
        ex,ey = c[0]-b[0],c[1]-b[1]
        if dx*ex+dy*ey < math.cos(math.radians(25))*math.hypot(dx,dy)*math.hypot(ex,ey):
            continue
        if m._eps_near(*b,8.) or any(abs(arc[k]-arc[i]) <= 12. and
                set(q.get("flags") or ()) & {"jump","stop","slow"} for k,q in enumerate(points)):
            continue
        if any(q.get("zone") for q in points[i:]) or not outside_levels(m,xy[i:]):
            continue
        leg, full = navmap.cut_leg(m,points,cfg["leg_explore_yd"],cfg["leg_seed_yd"],arc[i])
        if full or leg != points[:i+1]:
            continue
        rest = navmap.rest_after_leg(m,points,leg)
        if not rest or rest[1:] != points[i+1:]:
            continue
        _, ends = navmap.cut_leg(m,rest,cfg["leg_explore_yd"],cfg["leg_seed_yd"],limit)
        if ends:
            return (leg, arc[i]) if sig == m._input_sig() else None
    return None
