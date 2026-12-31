"""Round ordinary recorded turns in a continuous run, keeping narrow guidance."""
import math
from typing import NamedTuple

import navmap
from tower_corner import _clear


class Bend(NamedTuple):
    first: int
    last: int
    old: list
    new: list
    # A running corner can only change once the regular floor and angle
    # checks have removed all stops around it. Never override a retained stop.
    running: bool = False


def _supported(driver):
    prefix = [str(s).lower() for s in getattr(driver.ex, "prefix", ())]
    # Only supplement the tested steering profile. Never override a custom one.
    required = {"turnrate":"0.18", "framems":"-1", "looknarrowsec":"0.22"}
    return (driver.cfg.get("exe") == "nav_r33sel2.exe"
            and not any(s.startswith("navset:revhold") for s in prefix)
            and all([s for s in prefix if s.startswith("navset:"+key+":")] == ["navset:"+key+":"+value]
                    for key,value in required.items()))


def _ordinary(p, stop=False):
    intended = {"narrow", "stop"} if stop else {"narrow"}
    return (p.get("mode") == "run" and set(p.get("flags") or ()) <= intended
            and ("stop" in (p.get("flags") or ())) == stop and p.get("tol") is None
            and p.get("portal") is None and not any(p.get(k) for k in
                ("zone", "conn_pt", "slow_jump", "water_step", "fwd_seed", "why"))
            and bool(p.get("edges")) and set(p["edges"]) <= {"fx", "f", "r", "j"})


def _towards(m, v, to, length):
    distance = math.dist(v, to)
    t = min(1., length / distance)
    return tuple(round(c, 4) for c in m.to_pct(*(x + t*(y-x) for x,y in zip(v,to))))


def _proven(m, path):
    if not _clear(m, path):
        return False
    xy = [m.to_yd(*p) for p in path]
    for a,b in zip(xy,xy[1:]):
        st = m._seg_stats(a,b)
        if any(st[k] for k in ("unk", "seed", "suspect", "noexp")):
            return False
        if not m.own_covers_segment(*a,*b):
            return False
    return True


def _running_corners(driver, leg, xy, cum, turns, guard, window, limit, marked):
    """Start a short opposing bend earlier, before an abrupt steering correction is needed."""
    m = driver.m
    for i in range(2,len(leg)-2):
        if cum[i] < 20 or cum[-1]-cum[i] < guard or abs(cum[i]-800.) < 12:
            continue
        prev,turn,nxt = turns[i-1:i+2]
        angle = abs(turn)
        if not (prev*turn < 0 and 6 <= abs(prev) <= 20 and 12 <= angle <= min(35.,limit)):
            continue
        incoming, outgoing = cum[i]-cum[i-1], cum[i+1]-cum[i]
        # 4.6 yd is about half a second at full run speed. At an S turn
        # preserve a straight piece on both sides of the new chord.
        midpoint = False
        if (angle <= 18 and 2.4 <= incoming <= 4.6 and outgoing >= 5.
                and abs(nxt) <= 8 and nxt*turn < 0):
            ahead, beyond = 1.75, 1.75
        elif (18 < angle <= 28 and incoming >= 5. and 3.5 <= outgoing <= 4.6 and nxt*turn < 0
              and 35 < abs(nxt) <= limit and _ordinary(leg[i+1], stop=True)):
            ahead, beyond = 2.25, 1.75
        elif (angle > 28 and incoming >= 6. and 4.6 <= outgoing <= 6.
              and 20 <= abs(nxt) <= 30 and nxt*turn > 0 and abs(prev) >= 15):
            # A long turn ending in a narrow lane needs an intermediate
            # tangent. Sample a quadratic curve at its halfway point.
            ahead, beyond, midpoint = 2.5, 2.5, True
        else:
            continue
        if (angle + abs(nxt) > window or abs(prev) + angle > window
                or any(abs(cum[i]-cum[k]) < 16 for b in marked for k in (b.first,b.last))):
            continue
        near = [k for k in range(1,len(leg)-1)
                if abs(i-k) <= 1 or abs(cum[i]-cum[k]) <= 12]
        if any(not _ordinary(leg[k]) and not (k == i+1 and _ordinary(leg[k],stop=True)) for k in near):
            continue
        # A flat grid alone cannot show a brief airborne episode. Guard both
        # travel directions within the 3.6 yd sample plus 2 yd at its ends.
        drops = getattr(m,"stepdowns",None)
        if drops is None or any(navmap.dist_pt_seg(*xy[i],*a,*b) <= 5.6 for a,b,*_ in drops):
            continue
        before = _towards(m,xy[i],xy[i-1],3.6)
        after = _towards(m,xy[i],xy[i+1],3.6)
        center = (leg[i]["x"],leg[i]["y"])
        old = [before,center,after]
        a = _towards(m,xy[i],xy[i-1],ahead)
        b = _towards(m,xy[i],xy[i+1],beyond)
        new = [before,a,b,after]
        if midpoint:
            new.insert(2,tuple(round((x+y+2*z)/4,4) for x,y,z in zip(a,b,center)))
        # Both the old trace and the new cut must lie on observed ground.
        if not (_proven(m,old) and _proven(m,new)):
            continue
        if any(not driver._seg_water_hazard_clear(*m.to_yd(*u),*m.to_yd(*v),2.5)
               for path in (old,new) for u,v in zip(path,path[1:])):
            continue
        marked.append(Bend(i,i,old,new,running=True))


def candidates(driver, leg, xy, cum, turns):
    """Submit old and proposed paths in the same batch as the ordinary floor checks."""
    m = driver.m
    if (m.mapid != 1453 or not driver.cfg.get("rule1_run_all") or driver.named_shape() is not None
            or not _supported(driver)):
        return []
    indices = getattr(driver, "_hs_map", None)
    if indices is not None and len(indices) != len(leg):
        return []
    result = []
    limit = min(49., float(driver.cfg.get("open_street_stop_max_deg", 49.)))
    window = min(80., float(driver.cfg.get("open_street_window_same_deg", 80.)))
    end_guard = max(25., float(driver.cfg.get("open_street_end_guard_yd", 4.)))
    for i in range(2, len(leg)-2):
        # A planner stop at a recorded turn. Never soften a step or a landing.
        angle = abs(turns[i])
        if not 35 < angle <= min(limit,window) or not _ordinary(leg[i], stop=True):
            continue
        # A second nearby bend in the same direction has to be rounded with
        # the first one. Otherwise the correction on its exit can break stride.
        pair = (turns[i]*turns[i+1] > 0 and 25 <= abs(turns[i+1]) <= 35
                and 3.3 <= cum[i+1]-cum[i] <= 4.6)
        j = i + int(pair)
        if j+2 >= len(leg) or cum[i] < 20 or cum[-1]-cum[j] < end_guard:
            continue
        if any(abs(cum[k]-800.) < 12 for k in (i,j)):
            continue
        if abs(turns[i-1]) > 20 or abs(turns[j+1]) > 20:
            continue
        if cum[i]-cum[i-1] < (2.2 if pair else 4.2) or cum[j+1]-cum[j] < 4.2:
            continue
        if pair and (angle > 45 or angle + abs(turns[j]) > window):
            continue
        if any(not _ordinary(leg[k]) for k in range(1,len(leg)-1)
               if k != i and (i-1 <= k <= j+1 or cum[i]-12 <= cum[k] <= cum[j]+12)):
            continue
        if result and cum[i]-cum[result[-1][1]] < 16:
            continue
        trim = 1.25 if pair else 1.
        before = _towards(m, xy[i], xy[i-1], 3.6)
        after = _towards(m, xy[j], xy[j+1], 3.6)
        old = [before] + [(leg[k]["x"],leg[k]["y"]) for k in range(i,j+1)] + [after]
        arc = [_towards(m,xy[k],xy[k+s],trim) for k in range(i,j+1) for s in (-1,1)]
        new = [before] + arc + [after]
        if _proven(m, old) and _proven(m, new):
            result.append(Bend(i,j,old,new))
    _running_corners(driver,leg,xy,cum,turns,end_guard,window,limit,result)
    return result


def _floor(check, minimum):
    fields = ("min_clr_yd", "max_step_up_yd", "total_rise_yd", "z0", "z1")
    if not isinstance(check, dict) or check.get("ok") is not True:
        return False
    if any(type(check.get(k)) not in (int,float) or not math.isfinite(check[k]) for k in fields):
        return False
    return (minimum <= check["min_clr_yd"] and 0 <= check["max_step_up_yd"] <= .35
            and 0 <= check["total_rise_yd"] <= .45 and abs(check["z0"]-check["z1"]) <= .45
            and check["total_rise_yd"] + check["z0"] - check["z1"] <= .45)


def apply(driver, leg, proposals, checks, minimum, label):
    if not proposals or len(checks) != 2*len(proposals):
        return leg
    edits = {}
    for n,bend in enumerate(proposals):
        i,j,new = bend.first,bend.last,bend.new
        if bend.running:
            if any(not _ordinary(q) for q in leg[i-1:i+2]):
                continue
        elif "stop" not in leg[i]["flags"]:
            continue
        a,b = checks[2*n:2*n+2]
        if not all(_floor(q,max(1.15,minimum)) for q in (a,b)):
            continue
        if any(abs(a[k]-b[k]) > .05 for k in ("z0","z1")):
            continue
        if bend.running:
            edits[i] = new[1:-1]
            continue
        for k in range(i,j+1):
            start = 1 + 2*(k-i)
            edits[k] = new[start:start+2]
    if not edits:
        return leg
    # Preserve the index correspondence used by the driver's recovery paths.
    indices = getattr(driver, "_hs_map", None)
    out, mapping = [], []
    for k,q in enumerate(leg):
        source = k if indices is None else indices[k]
        if k not in edits:
            out.append(q)
            mapping.append(source)
        else:
            for x,y in edits[k]:
                out.append(dict(q,x=x,y=y,flags=["narrow"],running_bend=True))
                mapping.append(source)
    driver._hs_map = mapping
    driver.log("%s: rounded %d verified running bends, retained narrow guidance" % (label,len(edits)))
    return out


def steer_once(ex, route):
    # LiveExecutor consumes this on walk(), even on a simulated dry run.
    # RevHold retains the existing 500 ms timer and high cross-track override.
    if any(p.get("running_bend") for p in route):
        ex.walk_before_once = list(getattr(ex, "walk_before_once", None) or []) + ["navset:revholddeg:14"]
