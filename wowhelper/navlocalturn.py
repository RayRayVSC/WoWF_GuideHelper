"""Smooth a short S bend at the start of an ordinary coordinate run."""
import math

import navbends
import navmap


def _smooth(m, xy):
    # Move each interior point towards the chord at its fractional distance.
    # Keep both ends fixed and limit displacement from the recorded line.
    current = xy[:7]
    for _ in range(3):
        out = list(current)
        for i in range(2,6):
            a,b,c = current[i-1:i+2]
            left,right = math.dist(a,b),math.dist(b,c)
            if min(left,right) < .5:
                return None
            q = tuple(.5*(y+(x*right+z*left)/(left+right)) for x,y,z in zip(a,b,c))
            delta = math.dist(q,xy[i])
            # Keep 0.01 yd for route rounding within the 0.5 yd band.
            if delta > .49:
                q = tuple(x+(y-x)*.49/delta for x,y in zip(xy[i],q))
            out[i] = q
        current = out
    return [tuple(round(z,4) for z in m.to_pct(*v)) for v in current[2:6]]


def _angles_ok(driver, pts):
    # Only the second stop remains. Check the two sides independently,
    # including the turns at the fixed endpoints and the 40 degree narrow limit.
    cfg = driver.cfg
    limit = min(48.,float(cfg.get("open_street_stop_max_deg",48.)))
    window = min(80.,float(cfg.get("open_street_window_same_deg",80.)))
    headings = [math.degrees(math.atan2(b[1]-a[1],b[0]-a[0])) for a,b in zip(pts,pts[1:])]
    turns = [(b-a+180.)%360.-180. for a,b in zip(headings,headings[1:])]
    return (all(math.dist(a,b) >= .65 for a,b in zip(pts,pts[1:]))
            and abs(turns[3]) <= limit
            and max(map(abs,turns[:3]+turns[4:])) <= min(39.5,limit)
            and all(sum(max(0.,s*t) for t in half) <= window
                    for half in (turns[:3],turns[3:]) for s in (-1,1)))


def _safe(driver, path):
    m = driver.m
    if not navbends._proven(m,path) or m.route_in_avoid(path) is not None:
        return False
    xy = [m.to_yd(*q) for q in path]
    for a,b in zip(xy,xy[1:]):
        if (not driver._seg_water_hazard_clear(*a,*b,2.5)
                or any(navmap.seg_seg_dist(*a,*b,*u,*v) <= 2. for u,v,*_ in m.stepdowns)):
            return False
        steps = max(1,math.ceil(math.dist(a,b)/.25))
        for i in range(steps+1):
            pt = m.to_pct(*(x+(y-x)*i/steps for x,y in zip(a,b)))
            if m.in_levels(*pt) is not None:
                return False
    return True


def _tracks(m, old, new):
    # Reuse hopsmooth's track cache. Check all intervening points, including
    # distances to recorded tracks and protected multi-floor shapes.
    import hopsmooth as hs
    tracks = hs.load_tracks(m.mapid,cache_dir=hs.CACHE_DIR,map_dir=m.dir)
    if tracks is None:
        return False
    floors = hs.load_floors(m.mapid,m.sx,m.sy,map_dir=m.dir)
    for path in (old,new):
        if any(hs.floor_near(floors,a,b) for a,b in zip(path,path[1:])):
            return False
    xs,ys = zip(*new)
    ground = hs.Ground(tracks,m.sx,m.sy,[(min(xs),min(ys),max(xs),max(ys))])
    return all(hs.certify(ground.dists,a,b,hs.GROUND_YD)[0] for a,b in zip(new,new[1:]))


def propose(driver, leg, xy, cum, turns):
    m = driver.m
    if (m.mapid != 1453 or not driver.cfg.get("rule1_run_all") or len(leg) < 9
            or not driver.cfg.get("hopsmooth") or not driver.stats.get("hopsmooth_legs")
            or not getattr(m,"built",False) or not getattr(m,"cls",None)
            or not 40 <= cum[-1] <= 100 or driver.named_shape() is not None
            or getattr(m,"stepdowns",None) is None or not navbends._supported(driver)
            or any(str(s).lower().startswith("navset:steerms") for s in driver.ex.prefix)):
        return None
    indices = getattr(driver,"_hs_map",None)
    if indices is not None and len(indices) != len(leg):
        return None
    # Require a clustered turn that the ordinary 80 degree limit prevents
    # relaxing, followed by a sharper opposite turn and a clear straight exit.
    if (not (35 < abs(turns[3]) <= 48 and 50 <= abs(turns[4]) <= 75
             and 35 < abs(turns[5]) <= 48 and abs(turns[6]) <= 20
             and turns[1]*turns[3] > 0 and turns[2]*turns[3] > 0
             and turns[3]*turns[4] < 0 and turns[4]*turns[5] > 0
             and 80 < abs(sum(turns[1:4])) <= 105 and cum[3]-cum[1] <= 4.6
             and 3 <= cum[6]-cum[5] <= 5 and cum[7]-cum[6] >= 5
             and cum[6] <= 15 and cum[-1]-cum[6] >= max(25.,float(driver.cfg.get("open_street_end_guard_yd",4.))))):
        return None
    if (leg[0].get("flags") or leg[0].get("portal") or leg[0].get("zone")
            or leg[0].get("mode") != "run" or leg[0].get("tol") is not None
            or any(not navbends._ordinary(q,i in (3,4,5)) for i,q in enumerate(leg[1:8],1))
            or any(set(q["edges"]) != {"fx"} for q in leg[2:7])):
        return None
    old = [(q["x"],q["y"]) for q in leg[1:7]]
    interior = _smooth(m,xy)
    if not interior:
        return None
    new = [old[0],*interior,old[-1]]
    # Linear interpolation between corresponding vertices keeps the whole
    # segment within the same 0.5 yd bound, in both directions.
    moved = [m.to_yd(*p) for p in new]
    if any(math.dist(a,b) > .5 for a,b in zip(xy[1:7],moved)):
        return None
    if not _angles_ok(driver,[xy[0],*moved,xy[7]]):
        return None
    if _safe(driver,old) and _safe(driver,new):
        try:
            if _tracks(m,xy[1:7],moved):
                return old,new
        except (ImportError, OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError) as exc:
            driver.log("go: keeping original starting turn; track check failed (%s)" % type(exc).__name__)
    return None


def apply(driver, leg, bend, checks, minimum):
    if len(checks) != 2 or not all(navbends._floor(q,max(1.15,minimum)) for q in checks):
        return leg
    if any(abs(checks[0][k]-checks[1][k]) > .05 for k in ("z0","z1")):
        return leg
    if (any(leg[i]["flags"] for i in (1,2,5))
            or any(set(leg[i]["flags"]) != {"narrow","stop"} for i in (3,4))):
        return leg
    out = list(leg)
    for i,(x,y) in enumerate(bend[1][1:-1],2):
        out[i] = dict(leg[i],x=x,y=y)
    out[3].update(flags=["narrow"],running_bend=True)
    driver.log("go: rounded the verified starting bend; kept the opposing stop")
    return out
