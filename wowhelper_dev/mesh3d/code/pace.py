#!/usr/bin/env python3
"""pace.py - run / walk flags of the route points (planner round 2, 2026-11-26).

The account owner's ruling (2026-11-15, asked again 2026-11-26 "why is it walking?"): run everywhere, walk only at
the NPC. Shared by meshnav.py (plan, and the replans meshgo.sh asks for) and seekplan.py (every route file).

Rule "new" (default), per route point (the flags of point q steer the segment q-1 -> q in walk2):
  "walk narrow noedge" only for
    last5   the last 5 yd before the stand of an NPC route (meshnav plan; not seekplan chunks)
    slope   slope above SLOPE_WALK (0.45 yd per yd); the slope of a point is the larger of the slope over +-0.5 yd
            (walkmesh.analyse) and over +-1.0 yd (on stairs the +-0.5 yd value alternates between about 0.27 and
            0.8 with the treads; the +-1.0 yd value gives the flight's own slope)
    drop    within DROP_R (1.2 yd) of a drop of more than DROP_H (3 yd) beside the path (a cell without a floor
            from 3 yd below to 2 yd above, or with only a floor that much lower; an empty cell counts only when
            the collision mesh shows nothing between the point and it at knee and chest height, so a wall is not
            a drop) while the path turns by more than DROP_TURN (35 deg) within 2 yd
    narrow  wall clearance 0 cells on both sides (the next cell to the left and to the right of the travel
            direction are both not linked) while the path turns by more than NARROW_TURN (60 deg) within 2 yd
    unknown (seekplan only) a sample with no floor in the 3D map (a straight fallback leg)
  every other point runs: "run narrow noedge" when indoor (walkmesh group rule) or a stair / ramp point (slope
  above 0.25, the old rule's "steep"), else "run".
  A walk stretch shorter than MERGE_MIN (3) points between two run stretches becomes "run narrow noedge", except
  the last stretch of the route. The first point is "run" as before.
Rule "old": the former flags ("walk narrow noedge" on indoor / steep points, seekplan also on unknown floors).
Rule 1 (2026-11-27, rule1_run): after either rule, every walk point runs (RULE1 below; RULE1_RUN=0 switches it off).

What the words do in walk2 (WowHelperNav.cs, read 2026-11-26): "walk" = the walk toggle (TnWalkSpeed 2.5 yd/s
instead of run); "narrow" = cross-track limit 0.5 yd instead of 1.5 (offroute at 2.5 yd instead of 4.5), look-ahead
1.0 yd, corners sharper than 40 deg are hard vertices (stop and turn) instead of 50, the walk dead band / stop-turn
angle, calm-steering tolerances 0.2 / 0.25 yd; "noedge" only matters on "explore" segments (switches edgeahead and
voidahead off); mesh routes carry no "explore", so noedge changes nothing there.
"""
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

SLOPE_WALK = 0.45
SLOPE_STAIR = 0.25
LAST_WALK_YD = 5.0
DROP_R = 1.2
DROP_H = 3.0
DROP_UP = 2.0          # a floor up to this above the point is an obstacle, not a drop
DROP_TURN = 35.0
NARROW_TURN = 60.0
TURN_WIN = 2.0
TURN_CHORD = 1.0
MERGE_MIN = 3
KNEE, CHEST = 0.4, 1.0
STEP = 0.9             # walkmesh.P_STEP

F_RUN = "run"
F_RUN_IN = "run narrow noedge"
F_WALK = "walk narrow noedge"

# (rule1_run 2026-11-27, wowhelper_dev/rule1_run) the account owner's rule 1 of 2026-11-27: only running; walking
# pace only within 3 yd of the target NPC, no exception for stairs, ledges, turns or doors (the shape solves those).
# None of the planners that use this module knows where the NPC stands relative to its route points (meshnav's stand
# is not the NPC; seekplan chunks and transfers have no NPC), so with the switch on every point that would walk
# runs, keeping its other words ("walk narrow noedge" -> "run narrow noedge": the narrow precision stays).
# The reason word keeps its old name with the prefix "r1_" (e.g. "r1_walk_slope") so that the z.tsv still says why
# the point was a walk point. Switch: environment RULE1_RUN=0 gives back the former flags (default on).
RULE1 = os.environ.get("RULE1_RUN", "1") != "0"


def rule1_flag(fl):
    """one point's flag text under rule 1: the word 'walk' becomes 'run' (switch RULE1 / RULE1_RUN)"""
    if not RULE1:
        return fl
    return " ".join("run" if w == "walk" else w for w in fl.split())


def rule1_apply(flags, why):
    """rule 1 over a point list (in place): every walk flag runs; why gets 'r1_' before the old reason"""
    if not RULE1:
        return flags, why
    for q in range(len(flags)):
        if "walk" in flags[q].split():
            flags[q] = rule1_flag(flags[q])
            why[q] = "r1_" + why[q]
    return flags, why


def _wm():
    import walkmesh
    return walkmesh


def slope_of(x, y, z, half=0.5):
    """d2 (2D arc) and slope over +-half yd (walkmesh.analyse uses 0.5)"""
    m = len(x)
    d2 = np.zeros(m)
    if m > 1:
        d2[1:] = np.cumsum(np.hypot(np.diff(x), np.diff(y)))
    slope = np.zeros(m)
    if m > 1:
        hi = np.clip(np.searchsorted(d2, d2 + half, side="left"), 0, m - 1)
        lo = np.clip(np.searchsorted(d2, d2 - half, side="right") - 1, 0, m - 1)
        span = d2[hi] - d2[lo]
        ok = span > 1e-6
        slope[ok] = np.abs(z[hi][ok] - z[lo][ok]) / span[ok]
    return d2, slope


def turn_profile(x, y, d2, chord=TURN_CHORD):
    """per sample: angle (deg) between the chord arriving over 'chord' yd and the chord leaving over 'chord' yd"""
    m = len(x)
    if m < 3:
        return np.zeros(m)
    a = np.clip(np.searchsorted(d2, d2 - chord, side="right") - 1, 0, m - 1)
    b = np.clip(np.searchsorted(d2, d2 + chord, side="left"), 0, m - 1)
    ix, iy = x - x[a], y - y[a]
    ox, oy = x[b] - x, y[b] - y
    li = np.hypot(ix, iy)
    lo = np.hypot(ox, oy)
    ok = (li > 0.3 * chord) & (lo > 0.3 * chord)
    cosv = np.where(ok, (ix * ox + iy * oy) / np.maximum(li * lo, 1e-9), 1.0)
    return np.degrees(np.arccos(np.clip(cosv, -1.0, 1.0)))


def heading_at(x, y, d2, i, chord=TURN_CHORD):
    m = len(x)
    a = max(0, int(np.searchsorted(d2, d2[i] - chord, side="right")) - 1)
    b = min(m - 1, int(np.searchsorted(d2, d2[i] + chord, side="left")))
    if b == a:
        return None
    return math.atan2(y[b] - y[a], x[b] - x[a])


def lateral_free(gr, k, ang, maxc=3):
    """linked cells from floor k toward world angle ang (radians), up to maxc"""
    wm = _wm()
    d = int(round(math.degrees(ang) / 45.0)) % 8
    cur, n = int(k), 0
    while n < maxc:
        nb = wm._neighbor(gr.cs, gr.fz, gr.ff, gr.mask, gr.fcell, gr.ncj, cur, d, STEP)
        if nb < 0:
            break
        cur = int(nb)
        n += 1
    return n


def drop_cells(gr, x, y, z, r=DROP_R):
    """cells whose centre lies within r + half a cell of (x, y) (not its own) with no floor from z - DROP_H to
    z + DROP_UP: [(cx, cy)]. The half cell: the grid gives a floor to every cell a surface touches, so the first
    empty cell beyond an edge can begin up to one cell past the real edge."""
    r = r + 0.5 * gr.c
    i0, j0 = gr.cell_of(x, y)
    rr = int(math.ceil(r / gr.c))
    out = []
    for di in range(-rr, rr + 1):
        for dj in range(-rr, rr + 1):
            if di == 0 and dj == 0:
                continue
            i, j = i0 + di, j0 + dj
            cx = gr.x0 + (i + 0.5) * gr.c
            cy = gr.y0 + (j + 0.5) * gr.c
            if math.hypot(cx - x, cy - y) > r:
                continue
            level = False
            for q in gr.floors(i, j):
                if z - DROP_H <= gr.fz[q] <= z + DROP_UP:
                    level = True
                    break
            if not level:
                out.append((cx, cy))
    return out


def open_drop(gr, x, y, z, ci):
    """True when some cell within DROP_R has no floor near z and the collision mesh shows nothing between the
    point and that cell at knee and at chest height (open air: a ledge, not a wall)"""
    cells = drop_cells(gr, x, y, z)
    if not cells:
        return False
    if ci is None:
        return True
    P, Q = [], []
    for cx, cy in cells:
        for hgt in (KNEE, CHEST):
            P.append((x, y, z + hgt))
            Q.append((cx, cy, z + hgt))
    hit = ci.blocked(np.array(P), np.array(Q))
    hit = hit.reshape(-1, 2)
    return bool(np.any(~hit[:, 0] & ~hit[:, 1]))


def point_flags(gr, x, y, z, n, pts, mode="new", npc_route=True, ind=None, unknown=None, coll=None):
    """Flags (without ' stop') for the route points pts (indices into the fine samples x, y, z, n).
    ind: per-sample indoor 0/1 (default from the grid; unknown nodes 1); unknown: per-sample bool (n < 0).
    coll: a collide.CollisionIndex, or None to load it on first need, or False for no wall test.
    Returns (flags, why, info): why per point (run / run_in / walk_<reason> / old_walk / old_run / merged),
    info dict(run_yd, walk_yd, counts)."""
    x = np.asarray(x, np.float64)
    y = np.asarray(y, np.float64)
    z = np.asarray(z, np.float64)
    n = np.asarray(n, np.int64)
    m = len(x)
    if unknown is None:
        unknown = n < 0
    if ind is None:
        ind = np.array([gr.indoor(int(k)) if k >= 0 else 1 for k in n], np.int64)
    d2, slope = slope_of(x, y, z)
    slope_w = np.maximum(slope, slope_of(x, y, z, 1.0)[1])
    pts = [int(i) for i in pts]
    N = len(pts)
    flags, why = [], []
    if mode == "old":
        for q, i in enumerate(pts):
            if q == 0:
                flags.append(F_RUN)
                why.append("old_run")
            elif ind[i] or slope[i] > SLOPE_STAIR or unknown[i]:
                flags.append(F_WALK)
                why.append("old_walk")
            else:
                flags.append(F_RUN)
                why.append("old_run")
        rule1_apply(flags, why)
        return flags, why, _yards(d2, pts, flags, why)
    turn = turn_profile(x, y, d2)
    end = d2[pts[-1]] if N else 0.0
    ci = [coll if coll not in (None, False) else None]

    def get_ci():
        if coll is False:
            return None
        if ci[0] is None:
            import collide
            ci[0] = collide.get_index()
        return ci[0]

    walk = []
    for q, i in enumerate(pts):
        if q == 0:
            walk.append(None)
            continue
        reason = None
        if unknown[i]:
            reason = "unknown"
        elif npc_route and end - d2[i] <= LAST_WALK_YD + 1e-6:
            reason = "last5"
        elif slope_w[i] > SLOPE_WALK:
            reason = "slope"
        else:
            lo = int(np.searchsorted(d2, d2[i] - TURN_WIN, side="left"))
            hi = int(np.searchsorted(d2, d2[i] + TURN_WIN, side="right"))
            tw = float(turn[lo:hi].max()) if hi > lo else 0.0
            k = int(n[i])
            if tw > DROP_TURN and k >= 0:
                if open_drop(gr, x[i], y[i], float(gr.fz[k]), get_ci()):
                    reason = "drop"
            if reason is None and tw > NARROW_TURN and k >= 0:
                h = heading_at(x, y, d2, i)
                if h is not None and lateral_free(gr, k, h + math.pi / 2) == 0 \
                        and lateral_free(gr, k, h - math.pi / 2) == 0:
                    reason = "narrow"
        walk.append(reason)
    merge_short(walk)
    for q, i in enumerate(pts):
        r = walk[q]
        if q == 0:
            flags.append(F_RUN)
            why.append("run")
        elif r is None or r == "merged":
            inside = bool(ind[i]) or slope[i] > SLOPE_STAIR
            if r == "merged" or inside:
                flags.append(F_RUN_IN)
                why.append("merged" if r == "merged" else "run_in")
            else:
                flags.append(F_RUN)
                why.append("run")
        else:
            flags.append(F_WALK)
            why.append("walk_" + r)
    rule1_apply(flags, why)
    return flags, why, _yards(d2, pts, flags, why)


def merge_short(walk):
    """walk: per point None (run) or a reason word; index 0 is the start and not part of any stretch.
    A walk stretch shorter than MERGE_MIN points with run points before and after it becomes 'merged' (in place);
    the last stretch of the route is kept. The start (index 0) counts as a run point."""
    N = len(walk)
    q = 1
    while q < N:
        if walk[q] is None:
            q += 1
            continue
        a = q
        while q < N and walk[q] is not None:
            q += 1
        b = q          # stretch a .. b-1
        if b - a < MERGE_MIN and walk[a - 1] is None and b < N:     # walk[a-1] is a run point (or the start)
            for t in range(a, b):
                walk[t] = "merged"
    return walk


def _yards(d2, pts, flags, why):
    run_yd = walk_yd = 0.0
    for q in range(1, len(pts)):
        seg = float(d2[pts[q]] - d2[pts[q - 1]])
        if flags[q].startswith("walk"):
            walk_yd += seg
        else:
            run_yd += seg
    counts = {}
    for w in why:
        counts[w] = counts.get(w, 0) + 1
    return dict(run_yd=run_yd, walk_yd=walk_yd, counts=counts)


def counts_word(info):
    return ",".join("%s_%d" % (k, v) for k, v in sorted(info["counts"].items()))


def write_route_paced(gr, S, path, header_comments, mode="new", npc_route=True, coll=None):
    """walkmesh.write_route with the flags of point_flags; z.tsv gets a last column 'pace' (the reason word).
    Returns (summary, pts, pace_info)."""
    wm = _wm()
    d2, ind, slope, steep, doors, neardoor = wm.analyse(gr, S)
    pts = wm.resample(S, d2, steep, neardoor)
    x, y, z, n = S["x"], S["y"], S["z"], S["n"]
    flags, why, info = point_flags(gr, x, y, z, n, pts, mode=mode, npc_route=npc_route, ind=ind, coll=coll)
    lines = ["# " + c for c in header_comments]
    lines.append("# pace %s: run %.1f yd, walk %.1f yd (%s)" % (mode, info["run_yd"], info["walk_yd"],
                                                                counts_word(info)))
    lines += ["map 1453", "scale 17.7 11.8", "mmscale 21.3", "mmscale_in 23.7"]
    zrows = ["n\tmapx\tmapy\twx\twy\twz\tgroup\tindoor\tslope\tpace"]
    for q, i in enumerate(pts):
        mx, my = wm.world_to_map(x[i], y[i])
        fl = flags[q]
        if q == len(pts) - 1:
            fl += " stop"
        lines.append("p %.4f %.4f %s" % (mx, my, fl))
        zrows.append("%d\t%.4f\t%.4f\t%.3f\t%.3f\t%.3f\t%s\t%d\t%.3f\t%s"
                     % (q + 1, mx, my, x[i], y[i], z[i], gr.gname(n[i]), ind[i], slope[i], why[q]))
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="ascii", errors="replace", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    with open(path + ".z.tsv", "w", encoding="ascii", errors="replace", newline="\n") as f:
        f.write("\n".join(zrows) + "\n")
    length, up, down, floors, dl = wm.route_summary(gr, S, d2, ind, steep, doors)
    ds = ", ".join("%s@%.4f,%.4f z%.1f" % d for d in dl) if dl else "none"
    summary = ("route: %d points, length %.1f yd, climb up %.1f down %.1f, floors changed %d, "
               "door portals %d: %s; pace %s run %.1f walk %.1f yd" % (len(pts), length, up, down, floors, len(dl),
                                                                       ds, mode, info["run_yd"], info["walk_yd"]))
    return summary, pts, info
