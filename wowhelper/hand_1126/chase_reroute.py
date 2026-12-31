#!/usr/bin/env python3
# -*- coding: ascii -*-
"""chase_reroute.py - (2026-11-27, chase part) a walk-grid route from where the character stands to a point,
with the learned obstacles (data/mesh3d/learned_blocks.tsv, written by meshnav.py block) and the keep-away
shapes of data/nav/1453/nogo.tsv CLOSED, for chase.sh after a stalled walk.

Why not seekplan.py reroute: it routes on the bare walk grid and does not read learned_blocks.tsv (checked
2026-11-27: no 'learned' / 'block' in seekplan.py), so a block written for the stall would not change the new
route. This tool uses seekplan's route writer and meshnav's closures (both imported read-only from
wowhelper_dev/mesh3d/code; nothing is written there by this file. numba's cache: set NUMBA_CACHE_DIR to keep
compiled kernels out of mesh3d/code/__pycache__; chase.sh leaves it as seek.sh / meshgo.sh do).

(chase round 2, 2026-11-27, wowhelper_dev/chase2, NEVER RUN LIVE) the route ends EXACTLY on the goal: walkmesh's
find_route stops up to 3 yd short (every floor within 3 yd of the goal is a goal), so the next chunk, which starts
at the goal, was refused by walk2 (toofar / offroute). seekplan.route_exact is used when the imported seekplan has
it (the chase2 patch of seekplan.py); otherwise the copy below (same code). Also used by seek.sh (round 2) for its
way back when the reversed walked line has a gap.

usage: chase_reroute.py --from-map X Y [--z Z] --to X Y Z --out FILE [--wowhelper DIR] [--learned FILE]
                        [--grid NPZ] [--mesh3d-code DIR]
One line: REROUTE ok=1 len_yd=<n> points=<n> file=<path> closed=<note> warn=<w,..|-> gap_yd=<n>
        | REROUTE ok=0 why=<no_start_floor|no_route|import_<word>> warn=<..>
(gap_yd, round 2: the 2D distance the route's end leaves to the goal; 0.00 = exact)
Exit 0 ok, 2 no route, 9 usage. Runs at low priority. ASCII, LF.
"""
import argparse
import math
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DEF_CODE = os.path.join(ROOT, "wowhelper_dev", "mesh3d", "code")
DEF_WOWHELPER = os.path.join(ROOT, "wowhelper")

GAP_OK_YD = 0.3
GAP_MAX_YD = 3.5


# ---------------------------------------------------------------- (round 2) exact route end, copy of the chase2
# seekplan.py patch (route_to_node / close_gap / route_exact) for an installed seekplan.py without it
def route_to_node(sp, gr, start, goal_node, look=400):
    import numpy as np
    W = sp.wm()
    gx, gy = gr.center(int(goal_node))
    path, expanded, cost = W._astar(gr.cs, gr.fz, gr.ff, gr.mask, gr.clr, gr.fcell, gr.ncj,
                                    gr.x0, gr.y0, gr.c, W.P_STEP, gr.pen, int(start),
                                    np.array([int(goal_node)], np.int64), np.zeros(1), gx, gy, 0.5)
    if len(path) == 0:
        return None
    keep = W._simplify(path, gr.cs, gr.fz, gr.ff, gr.mask, gr.clr, gr.fcell, gr.ncj,
                       gr.x0, gr.y0, gr.c, W.P_STEP, look)
    verts = path[keep]
    cap = 64
    for a, b in zip(verts[:-1], verts[1:]):
        xa, ya = gr.center(a)
        xb, yb = gr.center(b)
        cap += int(math.ceil(math.hypot(xb - xa, yb - ya) / (0.2 * gr.c))) + 2
    sx, sy, sz, sn = np.empty(cap), np.empty(cap), np.empty(cap), np.empty(cap, np.int64)
    corner = [0]
    m = 0
    if len(verts) == 1:
        x, y = gr.center(verts[0])
        sx[0], sy[0], sz[0], sn[0] = x, y, gr.fz[verts[0]], verts[0]
        m = 1
    for a, b in zip(verts[:-1], verts[1:]):
        r = W._los(gr.cs, gr.fz, gr.ff, gr.mask, gr.clr, gr.fcell, gr.ncj, gr.x0, gr.y0,
                   gr.c, W.P_STEP, int(a), int(b), 0, True, sx, sy, sz, sn, m)
        if r < 0:
            return None
        if m > 0:
            sx[m:r - 1] = sx[m + 1:r]
            sy[m:r - 1] = sy[m + 1:r]
            sz[m:r - 1] = sz[m + 1:r]
            sn[m:r - 1] = sn[m + 1:r]
            r -= 1
        m = r
        corner.append(m - 1)
    cc = np.zeros(m, bool)
    for c in corner:
        if 0 <= c < m:
            cc[c] = True
    return sx[:m].copy(), sy[:m].copy(), sz[:m].copy(), sn[:m].copy(), cc


def close_gap(sp, gr, got, gx, gy, gz, maxgap=GAP_MAX_YD):
    import numpy as np
    x, y, z, n, corner = got
    if len(x) == 0:
        return got, float("inf")
    gap = math.hypot(float(x[-1]) - gx, float(y[-1]) - gy)
    if gap <= GAP_OK_YD:
        return got, round(gap, 2)
    if gap > maxgap or int(n[-1]) < 0:
        return got, round(gap, 2)
    gnode = sp.node_at(gr, gx, gy, gz, 1.5)
    if gnode < 0:
        return got, round(gap, 2)
    if gnode == int(n[-1]):
        tx, ty, tz, tn, tc = (np.array([float(x[-1])]), np.array([float(y[-1])]), np.array([float(z[-1])]),
                              np.array([gnode], np.int64), np.array([True]))
    else:
        t = route_to_node(sp, gr, int(n[-1]), gnode)
        if t is None:
            return got, round(gap, 2)
        tx, ty, tz, tn, tc = t
        L = sp.plen(tx, ty, tz)
        if L > max(2.5 * gap, gap + 3.0):
            return got, round(gap, 2)
    ex = list(tx[1:]) + [gx]
    ey = list(ty[1:]) + [gy]
    ez = list(tz[1:]) + [float(gr.fz[gnode])]
    en = list(tn[1:]) + [gnode]
    ec = list(tc[1:]) + [True]
    if len(ex) >= 2 and math.hypot(ex[-1] - ex[-2], ey[-1] - ey[-2]) < 0.05:
        for arr in (ex, ey, ez, en, ec):
            del arr[-2]
    c0 = np.array(corner, bool).copy()
    c0[-1] = True
    nx = np.concatenate([np.asarray(x, np.float64), np.array(ex)])
    ny = np.concatenate([np.asarray(y, np.float64), np.array(ey)])
    nz = np.concatenate([np.asarray(z, np.float64), np.array(ez)])
    nn = np.concatenate([np.asarray(n, np.int64), np.array(en, np.int64)])
    ncn = np.concatenate([c0, np.array(ec, bool)])
    return (nx, ny, nz, nn, ncn), 0.0


def route_exact(sp, gr, start_node, gx, gy, gz):
    """seekplan's own route_exact when it has one, else route_poly + the close_gap copy above."""
    fn = getattr(sp, "route_exact", None)
    if callable(fn):
        return fn(gr, start_node, gx, gy, gz)
    got, why = sp.route_poly(gr, start_node, gx, gy, gz)
    if got is None:
        return None, why, None
    got, gap = close_gap(sp, gr, got, gx, gy, gz)
    return got, None, gap


def main(argv=None):
    ap = argparse.ArgumentParser(description="reroute with learned blocks closed (no game input)")
    ap.add_argument("--from-map", type=float, nargs=2, required=True)
    ap.add_argument("--z", type=float)
    ap.add_argument("--to", type=float, nargs=3, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--wowhelper", default=DEF_WOWHELPER)
    ap.add_argument("--learned")
    ap.add_argument("--grid")
    ap.add_argument("--mesh3d-code", default=DEF_CODE)
    a = ap.parse_args(argv)
    if a.mesh3d_code not in sys.path:
        sys.path.insert(0, a.mesh3d_code)
    try:
        import seekplan as sp
        import meshnav as mn
    except Exception as e:  # noqa
        print("REROUTE ok=0 why=import_%s warn=-" % type(e).__name__)
        return 2
    sp.set_low_priority()
    gr = sp.wm().Grid.load(sp.grid_default(a.grid))
    paths = mn.Paths(a.wowhelper, a.learned)
    shapes, _ign = mn.parse_nogo(paths.nogo)
    blocks = mn.read_blocks(paths.learned)
    sx, sy = sp.map_to_world(a.from_map[0], a.from_map[1])
    gx, gy = sp.map_to_world(a.to[0], a.to[1])
    gz = a.to[2]
    # (rule1_planners2, 2026-11-27) the safety gate (mesh3d/code/plangate.py, the water_margin v2 --accept rule, the
    # route as written): a failing route is planned again with the gate's discs added to the closed blocks, at most
    # plangate.TRIES times; one that still fails: REROUTE ok=0 why=gate_<why> ... (PLAN_GATE=warn: ok=1), the file stays
    import plangate
    done = None          # (line tail, len, npts, notes, warn, gap) of the last written route and its gate result
    t = 0
    while True:
        proxy, warn, notes, _cl = mn.apply_closures(gr, shapes, blocks, (gx, gy), start_xy=(sx, sy), goal_z=gz)
        w = ",".join(warn) if warn else "-"
        starts = sp.start_candidates(proxy, sx, sy, a.z, 0, gz)
        wrote = False
        for st, how in starts:
            got, why, gap = route_exact(sp, proxy, st, gx, gy, gz)
            if got is None:
                continue
            d = os.path.dirname(os.path.abspath(a.out))
            if not os.path.isdir(d):
                os.makedirs(d)
            npts = sp.write_route_file(a.out, got[0], got[1], got[2], got[3], got[4],
                                       ["chase_reroute from map %.4f,%.4f (%s) to %.4f,%.4f z %.2f, learned blocks and nogo "
                                        "closed (%s)" % (a.from_map[0], a.from_map[1], how, a.to[0], a.to[1], gz,
                                                         ";".join(notes))], proxy)
            wrote = True
            g = plangate.check([(a.out, False)])
            g.tries = t
            done = (g, sp.plen(got[0], got[1], got[2]), npts, notes, w, gap)
            break
        if not wrote:
            if done is None:
                print("REROUTE ok=0 why=%s warn=%s" % ("no_start_floor" if not starts else "no_route", w))
                return 2
            break            # the gate's discs closed the way: the file at a.out is the route before them
        g = done[0]
        if g.state == "fail" and g.blocks and t < plangate.TRIES:
            blocks = list(blocks) + plangate.learned_blocks(g, t)
            t += 1
            continue
        break
    g, L, npts, notes, w, gap = done
    if g.refuse():
        print("REROUTE ok=0 why=gate_%s warn=%s file=%s%s" % (g.why, w, os.path.abspath(a.out).replace("\\", "/"),
                                                            g.fields()))
        return 2
    print("REROUTE ok=1 len_yd=%.1f points=%d file=%s closed=%s warn=%s gap_yd=%.2f" % (
        L, npts, os.path.abspath(a.out).replace("\\", "/"), ";".join(notes), w,
        gap if gap is not None else -1.0) + g.fields())
    return 0


if __name__ == "__main__":
    sys.exit(main())
