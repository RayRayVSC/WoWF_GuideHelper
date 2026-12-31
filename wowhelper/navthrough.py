"""Keep the artificial 800 yd boundary inside a single, monitored known-ground run."""
from contextlib import contextmanager
import math
import os
import threading

import navmap

# This only replaces a distance cut on an ordinary two-leg menu approach.
# Shorter configured limits, special leg types, zones and exploration keep their cuts.
CUT = 800.
CHECK_INTERVAL = .15


def outdoor(m, points):
    if any(p.get("portal") is not None or p.get("zone") or p.get("conn_pt") or
           any(f in p.get("flags", ()) for f in ("explore", "noedge")) for p in points):
        return False
    xy = [m.to_yd(p["x"], p["y"]) for p in points]
    if not all(math.isfinite(v) for pair in xy for v in pair):
        return False
    if any(s.get("cat") == "levels" for s in m.shapes):
        from street_continuation import outside_levels
        if not outside_levels(m, xy):
            return False
    # Only a normal running segment may span the former cut. No jump or
    # deliberate stop there, nor any doubling back onto the previous approach.
    segments = []
    arc = 0.
    for i, (a,b) in enumerate(zip(xy,xy[1:]),1):
        end = arc + math.dist(a,b)
        p = points[i]
        if arc <= CUT+6 and end >= CUT-6:
            if p.get("mode") != "run" or set(p.get("flags",())) - {"narrow"}:
                return False
        segments.append((a,b,arc,end))
        arc = end
    if not CUT < arc <= 2*CUT:
        return False
    for a,b,left,right in segments:
        if left >= CUT:
            break
        for u,v,begin,finish in segments:
            if finish <= CUT or begin < right+18:
                continue
            if navmap.seg_seg_dist(*a,*b,*u,*v) <= 12.:
                return False
    return True


def fall_limit(driver, leg):
    cfg = driver.cfg
    normal = cfg.get("fallms_default",600)
    if any(p.get("fwd_seed") for p in leg[1:]):
        normal = cfg.get("fallms_seed_forward",1100)
    recorded, _ = driver.fall_limit_records(leg)
    return max(normal, recorded or 0)


def try_join(driver, plan, leg, limit, budget):
    m, cfg, ex = driver.m, driver.cfg, driver.ex
    if (limit != CUT or cfg.get("leg_max_yd") != CUT or m.mapid != 1453
            or not driver.menu_handoff or not getattr(driver, "_in_visit",False)
            or not cfg.get("rule1_run_all") or not cfg.get("kept_plan_enabled",True)
            or os.environ.get("NAVDRIVE_MENU_HANDOFF") != "1"
            or not getattr(ex,"menu_stop", None) or getattr(ex, "ghost", False)
            or any(str(step).lower().startswith("navset:waterallsegs:") and
                   str(step).lower() != "navset:waterallsegs:1" for step in getattr(ex,"prefix",[]))
            or getattr(ex,"walk_before_once",None) or getattr(driver,"_defer_rec",None)
            or budget.get("water_pass_walk") or budget.get("water_pass_row") or budget.get("legs")
            or not plan.ok or plan.explore or getattr(plan,"explore_partial",False)
            or getattr(plan,"against_unproven",0) or getattr(plan,"portals",0)
            or plan.share.get("UNKNOWN") != 0 or not 0.98 <= plan.share["VERIFIED"] <= 1.000001
            or not 0 <= plan.share["SEED"] <= .02 or not CUT < plan.length <= 2*CUT
            or len(plan.points) > 512 or not m.built or m.build_held()):
        return None
    if not os.path.isabs(ex.menu_stop.flag) or os.path.normcase(os.path.abspath(
            os.path.join(ex.outdir,"nav_stop.flag"))) != os.path.normcase(ex.menu_stop.flag):
        return None
    signature = m._input_sig()
    if not signature or signature != getattr(m, "_inputs_sig_built", None):
        return None
    length = sum(m.yd_dist(a["x"],a["y"],b["x"],b["y"]) for a,b in zip(leg,leg[1:]))
    if not abs(length-CUT) <= .05:
        return None
    # plan_approach may have concatenated a second route after computing the
    # summary for the first. Inspect every segment, including the final approach.
    segments = [q.get("seg") for q in plan.points[1:]]
    if any(not s or s.get("unk") != 0 or s.get("suspect",0) or
           not 0 <= s.get("seed", -1) <= s.get("len", -1)+1e-6 for s in segments):
        return None
    if sum(s["seed"] for s in segments) > .02 * plan.length:
        return None
    # Keep the planner's exploration and seed budgets unchanged, even cumulatively.
    whole, full = navmap.cut_leg(m, plan.points,cfg["leg_explore_yd"],cfg["leg_seed_yd"],2*CUT)
    if not full or not outdoor(m,whole):
        return None
    rest = navmap.rest_after_leg(m,plan.points,leg)
    if not rest or len(rest)<2:
        return None
    # A single executor has one fall limit. Never relax either side, and
    # decline to join if the more restrictive limit could reject a known drop.
    limits = (fall_limit(driver,leg),fall_limit(driver,rest))
    cap = min(limits)
    if max(limits) > cap:
        factor = float(cfg.get("fallms_record_k",1.5))
        margin = float(cfg.get("fallms_record_add",150.))
        if (factor <= 0 or margin < 0 or max(limits) >= cfg.get("stepdown_max_ms",600)
                or (max(limits)+1-margin)/factor + margin > cap):
            return None
    return whole, cap, signature


@contextmanager
def monitor(driver, signature, stopped):
    """Stop through the executor's existing key-release path if map evidence changes.

    Never overwrite or remove a user stop. The menu owns clearing stop markers.
    """
    end = threading.Event()
    changed = threading.Event()
    stop = driver.ex.menu_stop

    def matches():
        try:
            return driver.m._input_sig() == signature
        except Exception:
            return False

    def watch():
        while not end.wait(CHECK_INTERVAL):
            cancelling = (stop.requested() or os.path.isfile(os.path.join(navmap.NAVROOT, "STOP"))
                          or os.path.isfile(os.path.join(driver.m.dir, "STOP")))
            if not cancelling and not changed.is_set() and matches():
                continue
            changed.set()
            try:
                with open(stop.flag, "xb") as f:
                    f.write(b"Stop requested.\n" if cancelling else
                            b"Map changed while following a continuous street. Stop and replan.\n")
                return
            except FileExistsError:
                return
            except OSError:
                continue

    driver.check_stop()
    if not matches():
        raise stopped("map evidence changed before continuous walk")
    watcher = threading.Thread(target=watch,name="nav-street-check",daemon=True)
    watcher.start()
    try:
        yield changed
    finally:
        end.set()
        watcher.join()
    if not matches():
        changed.set()
