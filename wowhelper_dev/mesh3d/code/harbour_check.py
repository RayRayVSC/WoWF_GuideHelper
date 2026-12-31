#!/usr/bin/env python3
"""harbour_check.py - why the Stormwind docks are cut off from the streets in the
3D walk grid, and the repaired grid out/harbour/walkgrid_dd_h.npz.

Commands (run from mesh3d/code with ../venv/Scripts/python.exe -B):
  terrain   count the winding of the terrain triangles in out/terrain.npz and write
            out/harbour/terrain_up.npz (same triangles, winding reversed so that the
            normals point up)
  grid      build a walk grid like doodad_collision.py grid (WMO collision + terrain
            + doodads, small-doodad tops not standable) but with terrain_up.npz;
            default output out/harbour/walkgrid_dd_h.npz
  tracks    test the harbour walk logs / route files against a grid (floor chain)
  route     route Cathedral Square 43.75,43.45 (z 96) -> harbour 23.9112,55.0364 (z 5.5)
            on a grid, distance of every route sample to the walked positions,
            floor at 30.17,28.62
  probe     every surface over map points (all WMO triangles incl. non-collision,
            terrain, doodads, liquid)
  stood     stood samples of the walk logs of a date: standable in grid A and grid B
  water     ADT water (MH2O) surface at map points
  jumps     the walking program's jump points in Stormwind with the 3D drop ahead
  seeddrops drops of more than 6 yd inside the recorded lines of seed.tsv (3D floor chain)
  dropcheck which recorded lines a proposed nogo circle cuts, and the 3D floors inside it

Nothing here talks to the game. Files outside out/harbour/ are only read.
ASCII source.
"""
import argparse
import glob
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
M3 = os.path.dirname(HERE)
OUT = os.path.join(M3, "out")
HOUT = os.path.join(OUT, "harbour")
RAW = os.path.join(M3, "raw")
PROJ = os.path.dirname(os.path.dirname(M3))
LOGS = os.path.join(PROJ, "logs", "nav2")
NAV = os.path.join(PROJ, "wowhelper", "data", "nav", "1453")
sys.path.insert(0, HERE)

import walkmesh as wm          # noqa: E402
wm._LOG_TO_FILE = False

CATH = (43.75, 43.45, 96.0)
HARB = (23.9112, 55.0364, 5.5)
DOCKN = (30.17, 28.62)

TRACK_LOGS = ["2636", "2637", "2638", "2639", "2640", "2641", "2649", "2650", "2651", "2652"]
TRACK_ROUTES = ["route_190839_0001.txt", "route_harbor_up_ramp.txt"]


def log(msg):
    print(time.strftime("%H:%M:%S ") + msg, flush=True)


def low_priority():
    wm.set_low_priority()


# ---------------------------------------------------------------- terrain winding

def cmd_terrain(a):
    z = np.load(os.path.join(OUT, "terrain.npz"))
    V = z["vertices"].astype(np.float64)
    T = z["triangles"].astype(np.int64)
    n = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    ln = np.linalg.norm(n, axis=1)
    cz = np.where(ln > 1e-12, n[:, 2] / np.maximum(ln, 1e-12), 0.0)
    lim = math.cos(math.radians(wm.P_SLOPE))
    up = int((cz > 0).sum())
    down = int((cz < 0).sum())
    walk_now = int((cz >= lim).sum())
    walk_flip = int((-cz >= lim).sum())
    log("terrain triangles %d: normal up %d, down %d; walkable as stored %d, after reversal %d"
        % (len(T), up, down, walk_now, walk_flip))
    T2 = T[:, [0, 2, 1]].astype(np.int32)
    os.makedirs(HOUT, exist_ok=True)
    out = os.path.join(HOUT, "terrain_up.npz")
    np.savez_compressed(out, vertices=z["vertices"], triangles=T2, files=z["files"])
    log("written %s" % out)
    return 0


# ---------------------------------------------------------------- ADT water (MH2O)

def adt_water(raw=RAW):
    """Liquid cells of the MH2O chunks of every ADT root file in raw/.
    -> float array (n, 5): x_lo, x_hi, y_lo, y_hi, surface z (world), one row per
    liquid cell (UNIT x UNIT), first layer only. Liquid x runs along the MCNK columns
    (world -y), liquid y along the rows (world -x), like the MCVT heights."""
    import struct
    import wmo_geom as wg
    rows = []
    for p in sorted(glob.glob(os.path.join(raw, "azeroth_*_*.adt"))):
        b = os.path.basename(p)
        if "_obj" in b or "_tex" in b:
            continue
        with open(p, "rb") as f:
            buf = f.read()
        cm = wg.chunk_map(buf)
        mh = wg.first(cm, "MH2O")
        if not mh:
            continue
        o0, sz = mh
        pos = {}
        for m, o, s in wg.iter_chunks(buf):
            if m != "MCNK" or s < 128:
                continue
            fl, ix, iy = struct.unpack_from("<3I", buf, o)
            px, py, pz = struct.unpack_from("<3f", buf, o + 0x68)
            pos[(ix, iy)] = (px, py)
        for ci in range(256):
            oi, nl, oa = struct.unpack_from("<3I", buf, o0 + 12 * ci)
            if nl == 0 or oi == 0:
                continue
            ix, iy = ci % 16, ci // 16
            if (ix, iy) not in pos:
                continue
            px, py = pos[(ix, iy)]
            q = o0 + oi
            ltype, lvf = struct.unpack_from("<HH", buf, q)
            hmin, hmax = struct.unpack_from("<2f", buf, q + 4)
            xo, yo, w, h = struct.unpack_from("<4B", buf, q + 12)
            oex, ovx = struct.unpack_from("<2I", buf, q + 16)
            if w == 0 or h == 0:
                continue
            nv = (w + 1) * (h + 1)
            heights = None
            if ovx and lvf in (0, 1, 3) and o0 + ovx + 4 * nv <= o0 + sz:
                heights = np.frombuffer(buf, np.float32, nv, o0 + ovx).reshape(h + 1, w + 1)
            exist = None
            if oex:
                nb = (w * h + 7) // 8
                bits = np.unpackbits(np.frombuffer(buf, np.uint8, nb, o0 + oex), bitorder="little")
                exist = bits[:w * h].reshape(h, w)
            for yy in range(h):
                for xx in range(w):
                    if exist is not None and not exist[yy, xx]:
                        continue
                    if heights is not None:
                        zs = float(heights[yy:yy + 2, xx:xx + 2].max())
                        if not (-1000 < zs < 1000):
                            zs = hmax
                    else:
                        zs = hmax
                    r0 = yo + yy        # row index along world -x
                    c0 = xo + xx        # column index along world -y
                    rows.append((px - (r0 + 1) * wg.UNIT, px - r0 * wg.UNIT,
                                 py - (c0 + 1) * wg.UNIT, py - c0 * wg.UNIT, zs, ltype))
    return np.array(rows, np.float64).reshape(-1, 6)


def water_at(W, wx, wy):
    m = (W[:, 0] <= wx) & (W[:, 1] >= wx) & (W[:, 2] <= wy) & (W[:, 3] >= wy)
    return W[m]


def cmd_water(a):
    W = adt_water()
    log("MH2O liquid cells: %d, types %s, surface z %.2f..%.2f"
        % (len(W), sorted(set(int(t) for t in W[:, 5])), W[:, 4].min() if len(W) else 0, W[:, 4].max() if len(W) else 0))
    for arg in a.points:
        mx, my = [float(v) for v in arg.split(",")]
        wx, wy = wm.map_to_world(mx, my)
        r = water_at(W, wx, wy)
        print("map %.4f,%.4f: %s" % (mx, my, ", ".join("z %.2f type %d" % (q[4], q[5]) for q in r) or "no ADT water"))
    return 0


# ---------------------------------------------------------------- grid

def cmd_grid(a):
    low_priority()
    terr = a.terrain or os.path.join(HOUT, "terrain_up.npz")
    dd = os.path.join(OUT, "doodad_collision.npz")
    V, T, G, gin, gnames = wm.load_meshes([
        (os.path.join(OUT, "stormwind_collision.npz"), "wmo", True),
        (terr, "terrain", False),
        (dd, "dd", True)])
    bbox = tuple(a.bbox) if a.bbox else wm.CITY_BBOX
    grid = wm.build_grid(V, T, G, gin, gnames, bbox=bbox)
    del V, T, G
    # same rule as doodad_collision.cmd_grid: tops of small solid doodads not standable
    z = np.load(dd, allow_pickle=False)
    wt = z["dd_walktop"].astype(bool)
    g0 = len(gnames) - len(wt)
    fg = np.asarray(grid["fg"], np.int64)
    ff = np.asarray(grid["ff"], np.uint8).copy()
    di = fg - g0
    small = (di >= 0) & (di < len(wt))
    small[small] = ~wt[di[small]]
    nclr = int(((ff & 1) > 0)[small].sum())
    ff[small] &= np.uint8(0xFE)
    nwat = 0
    if a.water_depth > 0:
        # terrain floors under ADT water (MH2O) deeper than water_depth: not standable
        # (the character would swim there; the sea bed must not become a route)
        W = adt_water()
        x0, x1, y0, y1 = [float(v) for v in grid["bbox"]]
        c = float(grid["cell"])
        nci, ncj = int(grid["nci"]), int(grid["ncj"])
        surf = np.full(nci * ncj, -1e9, np.float32)
        for xl, xh, yl, yh, zs, lt in W:
            i0 = max(0, int(math.ceil((xl - x0) / c - 0.5)))
            i1 = min(nci - 1, int(math.floor((xh - x0) / c - 0.5)))
            j0 = max(0, int(math.ceil((yl - y0) / c - 0.5)))
            j1 = min(ncj - 1, int(math.floor((yh - y0) / c - 0.5)))
            if i1 < i0 or j1 < j0:
                continue
            blk = surf.reshape(nci, ncj)[i0:i1 + 1, j0:j1 + 1]
            np.maximum(blk, np.float32(zs), out=blk)
        tg = [k for k, nm in enumerate(gnames) if nm == "terrain"]
        fcell = wm._fcell(grid["cs"], len(grid["fz"]))
        under = np.isin(fg, tg) & ((ff & 1) > 0) & (surf[fcell] - np.asarray(grid["fz"], np.float32) > a.water_depth)
        nwat = int(under.sum())
        ff[under] &= np.uint8(0xFE)
        del surf, fcell, under
        log("grid: %d terrain floors more than %.1f yd under ADT water made not standable" % (nwat, a.water_depth))
    grid["ff"] = ff
    cs = grid["cs"]
    fz64 = np.asarray(grid["fz"], np.float64)
    mask = np.zeros(len(fz64), np.uint8)
    wm._links(int(grid["nci"]), int(grid["ncj"]), cs, fz64, ff, wm.P_STEP, mask)
    fcell = wm._fcell(cs, len(fz64))
    grid["mask"] = mask
    log("grid: %d floors on top of small doodads made not standable" % nclr)
    if not a.keep_all_terrain:
        # terrain floors not linked to the street network (the ground under the city at
        # z 59..71, hills outside) are made not standable, so that a start pick without a
        # height (lowest floor) never lands on them; they still block the floors below
        import integrate_check as ic
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        ea, eb = ic._edges(cs, fz64, ff, mask, fcell, int(grid["ncj"]), wm.P_STEP)
        n = len(fz64)
        gg = coo_matrix((np.ones(len(ea), np.int8), (ea, eb)), shape=(n, n))
        nc, lab = connected_components(gg, directed=False)
        del gg, ea, eb
        G = wm.Grid(grid)
        sx, sy = wm.map_to_world(CATH[0], CATH[1])
        k0, how = wm.pick_start(G, sx, sy, CATH[2])
        del G
        tg = [k for k, nm in enumerate(gnames) if nm == "terrain"]
        off = np.isin(fg, tg) & ((ff & 1) > 0) & (lab != lab[k0])
        ff[off] &= np.uint8(0xFE)
        log("grid: %d terrain floors not linked to the street network (component of the Cathedral"
            " Square floor) made not standable" % int(off.sum()))
        del lab, off
        mask = np.zeros(len(fz64), np.uint8)
        wm._links(int(grid["nci"]), int(grid["ncj"]), cs, fz64, ff, wm.P_STEP, mask)
        grid["mask"] = mask
        grid["ff"] = ff
    grid["clr"] = wm._clearance(cs, fz64, ff, mask, fcell, int(grid["ncj"]), wm.P_STEP, 3)
    out = a.out or os.path.join(HOUT, "walkgrid_dd_h.npz")
    if os.path.abspath(out) == os.path.abspath(os.path.join(OUT, "walkgrid_dd.npz")):
        raise SystemExit("refusing to overwrite out/walkgrid_dd.npz")
    wm.save_grid(grid, out)
    log("grid: saved %s (%d floors, %d standable)" % (out, len(grid["fz"]), int((grid["ff"] & 1).sum())))
    return 0


# ---------------------------------------------------------------- tracks

def read_csv(p):
    pts = []
    with open(p, encoding="ascii", errors="replace") as f:
        h = f.readline().strip().split(",")
        ix, iy, ifl = h.index("x"), h.index("y"), h.index("flags1")
        for line in f:
            q = line.strip().split(",")
            try:
                mx, my = float(q[ix]), float(q[iy])
                fl = int(q[ifl], 16)
            except (ValueError, IndexError):
                continue
            if mx == 0 and my == 0:
                continue
            if pts and abs(pts[-1][0] - mx) < 1e-4 and abs(pts[-1][1] - my) < 1e-4:
                continue
            pts.append((mx, my, fl))
    return pts


def read_route(p, step=0.5):
    pts = []
    for line in open(p, encoding="utf-8", errors="replace"):
        q = line.split()
        if len(q) >= 3 and q[0] == "p":
            pts.append((float(q[1]), float(q[2])))
    out = []
    for a, b in zip(pts[:-1], pts[1:]):
        ax, ay = wm.map_to_world(*a)
        bx, by = wm.map_to_world(*b)
        n = max(1, int(math.hypot(bx - ax, by - ay) / step))
        for k in range(n):
            t = k / float(n)
            out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), 0))
    if pts:
        out.append((pts[-1][0], pts[-1][1], 0))
    return out


def harbour_tracks():
    tr = []
    for n in TRACK_LOGS:
        p = os.path.join(LOGS, "walk2_%s.csv" % n)
        tr.append(("walk2_%s.csv" % n, read_csv(p)))
    for n in TRACK_ROUTES:
        tr.append((n, read_route(os.path.join(LOGS, n))))
    return tr


def main_comp(gr, gpath):
    cache = os.path.join(HOUT, "_maincomp_%s.npy" % os.path.basename(gpath).replace(".npz", ""))
    if os.path.exists(cache) and os.path.getmtime(cache) > os.path.getmtime(gpath):
        return np.load(cache)
    # the street network = the linked component of the Cathedral Square floor (z 96);
    # with walkable terrain the largest component is Elwynn's ground, not the city
    import integrate_check as ic
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    ea, eb = ic._edges(gr.cs, gr.fz, gr.ff, gr.mask, gr.fcell, gr.ncj, wm.P_STEP)
    n = len(gr.fz)
    g = coo_matrix((np.ones(len(ea), np.int8), (ea, eb)), shape=(n, n))
    nc, lab = connected_components(g, directed=False)
    del g, ea, eb
    sx, sy = wm.map_to_world(CATH[0], CATH[1])
    k0, how = wm.pick_start(gr, sx, sy, CATH[2])
    mc = (lab == lab[k0]) & ((gr.ff & 1) > 0)
    log("street component (floor at Cathedral Square): %d floors of %d components" % (int(mc.sum()), nc))
    os.makedirs(HOUT, exist_ok=True)
    np.save(cache, mc)
    return mc


def track_test(gr, mc, pts, tol=1.0):
    """forward floor chain over standable floors in the 3 x 3 cells; returns rows
    (sample, status, z, falling, in_main)."""
    import doodad_collision as dc
    st = (gr.ff & 1) > 0
    M = np.array([(p[0], p[1]) for p in pts])
    W = np.array([wm.map_to_world(x, y) for x, y in M])
    C, _ = dc.grid_candidates(gr, st, W[:, 0], W[:, 1], 1)
    Cm, _ = dc.grid_candidates(gr, mc, W[:, 0], W[:, 1], 1)
    z = None
    rows = []
    for s in range(len(W)):
        h = C[s][~np.isnan(C[s])]
        hm = Cm[s][~np.isnan(Cm[s])]
        fall = (pts[s][2] & 0x200) != 0
        if len(h) == 0:
            rows.append((s, "nofloor", float("nan"), fall, False))
            continue
        if z is None:
            z = float(hm.min()) if len(hm) else float(h.min())
            stt = "start"
        else:
            d = np.abs(h - z)
            if d.min() <= tol:
                z = float(h[np.argmin(d)])
                stt = "ok"
            else:
                z2 = float(h[np.argmin(d)])
                stt = "break %.2f->%.2f" % (z, z2)
                z = z2
        inm = bool(len(hm) and np.min(np.abs(hm - z)) < 0.05)
        rows.append((s, stt, z, fall, inm))
    return M, rows


def stretches(M, rows):
    out = []
    cur = None
    for r in rows:
        key = "nofloor" if r[1] == "nofloor" else ("offmain" if not r[4] else "ok")
        if r[1].startswith("break"):
            out.append(("break", r[0], r[0], r[1]))
        if cur is None or cur[0] != key:
            if cur is not None and cur[0] != "ok":
                out.append(tuple(cur))
            cur = [key, r[0], r[0], "z %.2f" % r[2]]
        else:
            cur[2] = r[0]
    if cur is not None and cur[0] != "ok":
        out.append(tuple(cur))
    return out


def cmd_tracks(a):
    low_priority()
    gpath = a.grid or os.path.join(OUT, "walkgrid_dd.npz")
    gr = wm.Grid.load(gpath)
    mc = main_comp(gr, gpath)
    L = ["# harbour tracks on `%s`" % os.path.relpath(gpath, M3).replace(os.sep, "/"), "",
         "Floor chain: a standable floor in the 3 x 3 cells within %.1f yd in height of the previous"
         " sample's floor. `nofloor` = no standable floor at all; `offmain` = the chained floor is"
         " not in the street network (the linked component of the Cathedral Square floor); `break` = no floor within"
         " the tolerance (a jump in height)." % a.tol, "",
         "| track | samples | no floor | off main | breaks |", "|---|---|---|---|---|"]
    det = []
    for name, pts in harbour_tracks():
        M, rows = track_test(gr, mc, pts, a.tol)
        nf = sum(1 for r in rows if r[1] == "nofloor")
        om = sum(1 for r in rows if r[1] != "nofloor" and not r[4])
        br = sum(1 for r in rows if r[1].startswith("break"))
        L.append("| %s | %d | %d | %d | %d |" % (name, len(rows), nf, om, br))
        det.append("")
        det.append("## %s" % name)
        for kind, s0, s1, info in stretches(M, rows):
            det.append("- %s samples %d-%d map %.4f,%.4f -> %.4f,%.4f (%s)"
                       % (kind, s0, s1, M[s0, 0], M[s0, 1], M[s1, 0], M[s1, 1], info))
        step = max(1, len(rows) // 12)
        det.append("- profile: " + ", ".join("%.2f,%.2f z %.1f" % (M[r[0], 0], M[r[0], 1], r[2])
                                             for r in rows[::step]))
    text = "\n".join(L + det) + "\n"
    print(text)
    if a.out:
        with open(a.out, "w", encoding="ascii", newline="\n") as f:
            f.write(text)
    return 0


# ---------------------------------------------------------------- route

def walked_positions():
    P = []
    for name, pts in harbour_tracks():
        for p in pts:
            P.append(wm.map_to_world(p[0], p[1]))
    return np.array(P)


def cmd_route(a):
    low_priority()
    gpath = a.grid or os.path.join(HOUT, "walkgrid_dd_h.npz")
    gr = wm.Grid.load(gpath)
    L = ["# route Cathedral Square -> harbour on `%s`" % os.path.relpath(gpath, M3).replace(os.sep, "/"), ""]
    sx, sy = wm.map_to_world(CATH[0], CATH[1])
    st, how = wm.pick_start(gr, sx, sy, CATH[2])
    L.append("- start map %.4f,%.4f: %s" % (CATH[0], CATH[1], how))
    gx, gy = wm.map_to_world(HARB[0], HARB[1])
    ok = False
    if a.corridor and st is not None:
        # keep only standable floors whose cell centre lies within the corridor of the walked
        # positions; links and clearance recomputed with walkmesh's kernels
        from scipy.spatial import cKDTree
        P = walked_positions()
        kd = cKDTree(P)
        st_idx = np.nonzero(gr.ff & 1)[0]
        cc = gr.fcell[st_idx]
        cx = gr.x0 + (cc // gr.ncj + 0.5) * gr.c
        cy = gr.y0 + (cc % gr.ncj + 0.5) * gr.c
        box = ((cx >= P[:, 0].min() - a.corridor) & (cx <= P[:, 0].max() + a.corridor) &
               (cy >= P[:, 1].min() - a.corridor) & (cy <= P[:, 1].max() + a.corridor))
        keep = np.zeros(len(st_idx), bool)
        d, _ = kd.query(np.stack([cx[box], cy[box]], 1), distance_upper_bound=a.corridor)
        keep[np.nonzero(box)[0]] = np.isfinite(d)
        ff = gr.ff.copy()
        ff[st_idx[~keep]] &= np.uint8(0xFE)
        gr.ff = ff
        mask = np.zeros(len(gr.fz), np.uint8)
        wm._links(gr.nci, gr.ncj, gr.cs, gr.fz, ff, wm.P_STEP, mask)
        gr.mask = mask
        gr.clr = wm._clearance(gr.cs, gr.fz, ff, mask, gr.fcell, gr.ncj, wm.P_STEP, 3)
        L.append("- corridor: only floors within %.1f yd (2D) of the %d walked positions are used (%d floors)"
                 % (a.corridor, len(P), int(keep.sum())))
        st, how = wm.pick_start(gr, sx, sy, CATH[2])
        L.append("- start in the corridor: %s" % how)
    if st is not None:
        S, err = wm.find_route(gr, st, gx, gy, HARB[2])
        if S is None:
            L.append("- NO ROUTE: %s" % err)
        else:
            ok = True
            d2 = np.zeros(len(S["x"]))
            d2[1:] = np.cumsum(np.hypot(np.diff(S["x"]), np.diff(S["y"])))
            L.append("- route found: %.1f yd, %d samples, z %.2f -> %.2f"
                     % (d2[-1], len(S["x"]), S["z"][0], S["z"][-1]))
            P = walked_positions()
            from scipy.spatial import cKDTree
            kd = cKDTree(P)
            dist, _ = kd.query(np.stack([S["x"], S["y"]], 1))
            L.append("- distance of route samples to the nearest walked position (2D): max %.2f yd,"
                     " 95th pct %.2f, samples over 3 yd: %d of %d"
                     % (dist.max(), np.percentile(dist, 95), int((dist > 3.0).sum()), len(dist)))
            far = np.where(dist > 3.0)[0]
            if len(far):
                # stretches
                seg = []
                s0 = far[0]
                prev = far[0]
                for k in far[1:]:
                    if k != prev + 1:
                        seg.append((s0, prev))
                        s0 = k
                    prev = k
                seg.append((s0, prev))
                for s0, s1 in seg[:20]:
                    m0 = wm.world_to_map(S["x"][s0], S["y"][s0])
                    m1 = wm.world_to_map(S["x"][s1], S["y"][s1])
                    L.append("  - over 3 yd: at %.1f-%.1f yd, map %.4f,%.4f -> %.4f,%.4f, max %.1f yd"
                             % (d2[s0], d2[s1], m0[0], m0[1], m1[0], m1[1], dist[s0:s1 + 1].max()))
            if a.out_route:
                summ, pts = wm.write_route(gr, S, a.out_route, [
                    "harbour_check route Cathedral Square %.4f %.4f z %.1f -> harbour %.4f %.4f z %.1f"
                    % (CATH + HARB), "grid: %s" % gpath])
                L.append("- route file: `%s`" % os.path.relpath(a.out_route, M3).replace(os.sep, "/"))
                L.append("")
                L.append("```")
                L.append(summ.strip())
                L.append("```")
            # height profile every ~40 yd
            prof = []
            nxt = 0.0
            for k in range(len(d2)):
                if d2[k] >= nxt:
                    mm = wm.world_to_map(S["x"][k], S["y"][k])
                    prof.append("%.0f yd %.2f,%.2f z %.1f" % (d2[k], mm[0], mm[1], S["z"][k]))
                    nxt += 40.0
            L.append("- profile: " + "; ".join(prof))
    dx, dy = wm.map_to_world(*DOCKN)
    i, j = gr.cell_of(dx, dy)
    fl = [(round(float(gr.fz[k]), 2), int(gr.ff[k]), gr.gname(k), bin(int(gr.mask[k])).count("1"))
          for k in gr.floors(i, j)]
    L.append("- floors at map %.2f,%.2f (z, flags 1=standable 2=sky, group, links): %s" % (DOCKN + (fl,)))
    text = "\n".join(L) + "\n"
    print(text)
    if a.out:
        with open(a.out, "w", encoding="ascii", newline="\n") as f:
            f.write(text)
    return 0 if ok else 2


# ---------------------------------------------------------------- probe

def _full_models():
    import wmo_geom as wg
    idx = wg.scan_raw(RAW, manifest=os.path.join(OUT, "extract_manifest.json"))
    pls = {}
    for p, k in sorted(idx["kind"].items()):
        if k in ("adt_obj", "adt_root"):
            with open(p, "rb") as f:
                buf = f.read()
            for e in wg.parse_adt_obj(buf):
                e["src"] = os.path.basename(p)
                if e["uid"] not in pls and wg.in_city_ext(e["ext"]):
                    pls[e["uid"]] = e
    conv = json.loads(str(np.load(os.path.join(OUT, "stormwind_collision.npz"))["convention"]))
    cache = {}
    res = []
    for uid, pl in sorted(pls.items()):
        rp = wg.find_root(idx, pl)
        if rp is None:
            res.append((pl, None, None, None))
            continue
        if rp not in cache:
            root = wg.WmoRoot(rp)
            gps = wg.find_groups(idx, rp, root)
            cache[rp] = (root, [wg.WmoGroup(g) if g else None for g in gps])
        A, T = wg.placement_matrix(pl, conv)
        res.append((pl, rp, cache[rp], (A, T)))
    return res


def _hits(tv, wx, wy):
    lo = tv.min(1)
    hi = tv.max(1)
    sel = np.where((lo[:, 0] <= wx) & (hi[:, 0] >= wx) & (lo[:, 1] <= wy) & (hi[:, 1] >= wy))[0]
    out = []
    for k in sel:
        a, b, c = tv[k]
        d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(d) < 1e-12:
            continue
        l1 = ((b[1] - c[1]) * (wx - c[0]) + (c[0] - b[0]) * (wy - c[1])) / d
        l2 = ((c[1] - a[1]) * (wx - c[0]) + (a[0] - c[0]) * (wy - c[1])) / d
        l3 = 1 - l1 - l2
        if min(l1, l2, l3) < -1e-6:
            continue
        n = np.cross(b - a, c - a)
        ln = max(1e-12, float(np.linalg.norm(n)))
        out.append((float(l1 * a[2] + l2 * b[2] + l3 * c[2]), int(k), float(n[2] / ln)))
    return out


def cmd_probe(a):
    import wmo_geom as wg
    import doodad_collision as dc
    models = _full_models()
    ter = np.load(os.path.join(OUT, "terrain.npz"))
    TV = ter["vertices"].astype(np.float64)
    TT = ter["triangles"].astype(np.int64)
    dd = np.load(os.path.join(OUT, "doodad_collision.npz"))
    di = dc.TriIndex(dd["vertices"].astype(np.float64), dd["triangles"], cell=2.0)
    ti = dc.TriIndex(TV, TT, cell=4.0)
    lines = []
    for arg in a.points:
        mx, my = [float(v) for v in arg.split(",")]
        wx, wy = wm.map_to_world(mx, my)
        lines.append("### map %.4f,%.4f world %.2f,%.2f" % (mx, my, wx, wy))
        rows = []
        for pl, rp, rg, AT in models:
            if rp is None:
                continue
            A, T = AT
            for gi, g in enumerate(rg[1]):
                if g is None or len(g.tris) == 0:
                    continue
                Vw = wg.apply(A, T, g.verts)
                for z, k, nz in _hits(Vw[g.tris], wx, wy):
                    fl = int(g.tri_flags[k])
                    coll = bool(wg.collide_mask(np.array([fl]))[0])
                    rows.append("  z %7.2f  wmo %d group %d uid %d flags 0x%02x %s normal_z %+.2f"
                                % (z, pl["fdid"], gi, pl["uid"], fl, "collide" if coll else "NO-COLLIDE", nz))
                if g.has_mliq and len(g.liq_tris):
                    LV = wg.apply(A, T, g.liq_verts)
                    for z, k, nz in _hits(LV[g.liq_tris], wx, wy):
                        rows.append("  z %7.2f  liquid of wmo %d group %d" % (z, pl["fdid"], gi))
        for z, k, nz in _hits(TV[TT[ti.near(wx, wy, 0.0)]], wx, wy):
            rows.append("  z %7.2f  terrain normal_z %+.2f (as stored)" % (z, nz))
        for z, k, w in di.heights(wx, wy):
            rows.append("  z %7.2f  doodad placement %d" % (z, int(dd["tri_doodad"][k])))
        lines += sorted(rows) or ["  (nothing)"]
    text = "\n".join(lines) + "\n"
    print(text)
    return 0


# ---------------------------------------------------------------- stood samples

def cmd_stood(a):
    """stood samples of the walk logs of a date: chained floor on grid A (default
    walkgrid_dd) and whether grid B has a standable floor within 0.6 yd of it in the
    3 x 3 cells; also main-component membership in both."""
    low_priority()
    import doodad_collision as dc
    ga = a.grid_a or os.path.join(OUT, "walkgrid_dd.npz")
    gb = a.grid_b or os.path.join(HOUT, "walkgrid_dd_h.npz")
    tracks = dc.read_tracks(a.date)
    X, Y, TK = [], [], []
    for ti, (name, kind, pts) in enumerate(tracks):
        for mx, my in pts:
            wx, wy = wm.map_to_world(mx, my)
            if not (wm.CITY_BBOX[0] <= wx <= wm.CITY_BBOX[1] and wm.CITY_BBOX[2] <= wy <= wm.CITY_BBOX[3]):
                continue
            X.append(wx)
            Y.append(wy)
            TK.append(ti)
    X = np.array(X)
    Y = np.array(Y)
    TK = np.array(TK)
    res = {}
    for tag, gp in (("A", ga), ("B", gb)):
        gr = wm.Grid.load(gp)
        mc = main_comp(gr, gp)
        st = (gr.ff & 1) > 0
        C, cnt = dc.grid_candidates(gr, st, X, Y, 1)
        Cm, _ = dc.grid_candidates(gr, mc, X, Y, 1)
        res[tag] = (C, Cm)
        del gr, mc
    CA, CmA = res["A"]
    CB, CmB = res["B"]
    zA = dc.chain_z(CA, TK)
    hasA = ~np.isnan(zA)
    def near(Cx, z):
        d = np.abs(Cx - z[:, None])
        return np.nanmin(np.where(np.isnan(d), 99.0, d), axis=1) <= 0.6
    okB = near(CB, np.where(hasA, zA, -999))
    mainA = near(CmA, np.where(hasA, zA, -999))
    mainB = near(CmB, np.where(hasA, zA, -999))
    zB = dc.chain_z(CB, TK)
    hasB = ~np.isnan(zB)
    L = ["# stood samples of %s: grid A `%s`, grid B `%s`" % (a.date, os.path.basename(ga), os.path.basename(gb)), "",
         "- tracks %d, samples in the city box %d" % (len(tracks), len(X)),
         "- samples with any standable floor in the 3 x 3 cells: A %d, B %d" % (int(hasA.sum()), int(hasB.sum())),
         "- samples whose floor chained on A is standable in B (0.6 yd): %d of %d (lost %d)"
         % (int((hasA & okB).sum()), int(hasA.sum()), int((hasA & ~okB).sum())),
         "- of those, in the main component: A %d, B %d" % (int((hasA & mainA).sum()), int((hasA & mainB).sum())),
         "- samples with no floor on A but a floor on B: %d" % int((~hasA & hasB).sum())]
    lost = np.where(hasA & ~okB)[0]
    if len(lost):
        names = {}
        for k in lost:
            names[tracks[TK[k]][0]] = names.get(tracks[TK[k]][0], 0) + 1
        L.append("- lost samples by track (top 15): " + ", ".join(
            "%s %d" % kv for kv in sorted(names.items(), key=lambda kv: -kv[1])[:15]))
        for k in lost[:: max(1, len(lost) // 15)]:
            mx, my = wm.world_to_map(X[k], Y[k])
            L.append("  - lost: %s map %.4f,%.4f z %.2f; B floors near: %s"
                     % (tracks[TK[k]][0], mx, my, zA[k],
                        ", ".join("%.2f" % v for v in sorted(CB[k][~np.isnan(CB[k])])[:6])))
    gained = np.where(~hasA & hasB)[0]
    if len(gained):
        names = {}
        for k in gained:
            names[tracks[TK[k]][0]] = names.get(tracks[TK[k]][0], 0) + 1
        L.append("- gained samples by track (top 15): " + ", ".join(
            "%s %d" % kv for kv in sorted(names.items(), key=lambda kv: -kv[1])[:15]))
    text = "\n".join(L) + "\n"
    print(text)
    if a.out:
        with open(a.out, "w", encoding="ascii", newline="\n") as f:
            f.write(text)
    return 0


# ---------------------------------------------------------------- jumps (part 3)

def read_tsv(path):
    rows = []
    with open(path, encoding="utf-8", errors="replace") as f:
        hdr = f.readline().rstrip("\n").split("\t")
        for line in f:
            p = line.rstrip("\n").split("\t")
            rows.append(dict(zip(hdr, p + [""] * (len(hdr) - len(p)))))
    return rows


def _ff(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def liquid_surface(gr):
    """Highest liquid surface per grid cell (-1e9 = none): ADT water (MH2O) and the WMO liquids
    (MLIQ) of out/stormwind_collision.npz, each liquid cell / triangle filled over its box."""
    surf = np.full(gr.nci * gr.ncj, -1e9, np.float32)
    S2 = surf.reshape(gr.nci, gr.ncj)

    def fill(xl, xh, yl, yh, zs):
        i0 = max(0, int(math.ceil((xl - gr.x0) / gr.c - 0.5)))
        i1 = min(gr.nci - 1, int(math.floor((xh - gr.x0) / gr.c - 0.5)))
        j0 = max(0, int(math.ceil((yl - gr.y0) / gr.c - 0.5)))
        j1 = min(gr.ncj - 1, int(math.floor((yh - gr.y0) / gr.c - 0.5)))
        if i1 >= i0 and j1 >= j0:
            blk = S2[i0:i1 + 1, j0:j1 + 1]
            np.maximum(blk, np.float32(zs), out=blk)
    for xl, xh, yl, yh, zs, lt in adt_water():
        fill(xl, xh, yl, yh, zs)
    z = np.load(os.path.join(OUT, "stormwind_collision.npz"))
    LV = z["liquid_vertices"].astype(np.float64)
    LT = z["liquid_triangles"].astype(np.int64)
    for t in LT:
        p = LV[t]
        fill(p[:, 0].min(), p[:, 0].max(), p[:, 1].min(), p[:, 1].max(), p[:, 2].max())
    return surf


def drop_ahead(gr, st, mx, my, heading, z0, ahead=12.0, step=0.4, climb=1.5, surf=None):
    """Walk the 3D grid from (mx, my) at floor z0 along heading (0 = east = map x+, 90 = south =
    map y+, true yards): at each step the floor is the highest standable floor in the 3 x 3
    cells not higher than the current floor + climb. Returns (max drop, (mx, my, z) of the
    lowest floor reached, first distance where the drop exceeds 6 yd or None, gaps)."""
    hx, hy = math.cos(math.radians(heading)), math.sin(math.radians(heading))
    cur = z0
    low = (mx, my, z0)
    first6 = None
    gaps = 0
    water = [False]
    d = step
    while d <= ahead + 1e-9:
        qx = mx + hx * d / 17.374999
        qy = my + hy * d / 11.583333
        wx, wy = wm.map_to_world(qx, qy)
        i0, j0 = gr.cell_of(wx, wy)
        best = None
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for k in gr.floors(i0 + di, j0 + dj):
                    if st[k] and gr.fz[k] <= cur + climb and (best is None or gr.fz[k] > best):
                        best = float(gr.fz[k])
        if surf is not None:
            ws = float(surf[i0 * gr.ncj + j0]) if 0 <= i0 < gr.nci and 0 <= j0 < gr.ncj else -1e9
            if ws > -1e8 and ws <= cur + climb and (best is None or ws > best + 1.5):
                best = ws          # deep water: the character swims at the surface
                water[0] = True
        if best is None:
            gaps += 1
        else:
            cur = best
            if cur < low[2]:
                low = (qx, qy, cur)
            if first6 is None and z0 - cur > 6.0:
                first6 = d
        d += step
    return z0 - low[2], low, first6, gaps, water[0]


def cmd_jumps(a):
    """Part 3: every jump point of jumps.tsv (walking program, map 1453) with the 3D drop ahead."""
    low_priority()
    gpath = a.grid or os.path.join(HOUT, "walkgrid_dd_h.npz")
    gr = wm.Grid.load(gpath)
    mc = main_comp(gr, gpath)
    st = (gr.ff & 1) > 0
    surf = liquid_surface(gr)
    rows = read_tsv(os.path.join(NAV, "jumps.tsv"))
    # one row per place: same position within 0.5 yd and heading within 20 degrees
    places = []
    for r in rows:
        x, y, h = _ff(r.get("x")), _ff(r.get("y")), _ff(r.get("heading"))
        if x is None or y is None or h is None:
            continue
        for p in places:
            if math.hypot((p["x"] - x) * 17.7, (p["y"] - y) * 11.8) <= 0.5 and \
                    abs((p["h"] - h + 180.0) % 360.0 - 180.0) <= 20.0:
                p["n"] += 1
                p["states"].add(r.get("state", ""))
                break
        else:
            places.append({"x": x, "y": y, "h": h, "n": 1, "states": set([r.get("state", "")]),
                           "src": r.get("src", ""), "note": r.get("note", "")})
    out = []
    for p in places:
        wx, wy = wm.map_to_world(p["x"], p["y"])
        i0, j0 = gr.cell_of(wx, wy)
        cand = sorted(set(round(float(gr.fz[k]), 2) for di in (-1, 0, 1) for dj in (-1, 0, 1)
                          for k in gr.floors(i0 + di, j0 + dj) if st[k] and mc[k]))
        allst = sorted(set(round(float(gr.fz[k]), 2) for di in (-1, 0, 1) for dj in (-1, 0, 1)
                           for k in gr.floors(i0 + di, j0 + dj) if st[k]))
        # take-off floor candidates: distinct levels (more than 2.5 yd apart) of the street network
        lev = []
        for z in sorted(cand or allst, reverse=True):
            if all(abs(z - q) > 2.5 for q in lev):
                lev.append(z)
        res = []
        for z0 in lev:
            dr, low, f6, gaps, wet = drop_ahead(gr, st, p["x"], p["y"], p["h"], z0, a.ahead, surf=surf)
            d5 = drop_ahead(gr, st, p["x"], p["y"], p["h"], z0, 5.0, surf=surf)[0]
            res.append((z0, dr, low, f6, gaps, wet, d5))
        p["levels"] = res
        p["street"] = bool(cand)
        out.append(p)
    big = []
    for p in out:
        for (z0, dr, low, f6, gaps, wet, d5) in p["levels"]:
            if dr > a.min_drop:
                big.append((p, z0, dr, low, f6, gaps, wet, d5))
    big.sort(key=lambda t: -t[2])
    L = ["# jump points of `wowhelper/data/nav/1453/jumps.tsv` and the 3D drop ahead", "",
         "Grid `%s`. %d rows, %d places (same position within 0.5 yd and heading within 20 deg)."
         % (os.path.relpath(gpath, M3).replace(os.sep, "/"), len(rows), len(out)),
         "Drop = take-off floor minus the lowest floor reached within %.0f yd ahead along the row's heading"
         " (each 0.4 yd step takes the highest standable floor in the 3 x 3 cells that is at most 1.5 yd"
         " above the current one). A place with floors on several levels is computed once per level"
         " (levels of the street network, 2.5 yd apart); the heights of the character at the jump are not"
         " logged, so the level is NOT known. Where a liquid surface (ADT water or the WMO canal liquid) lies"
         " more than 1.5 yd above the floor, the surface counts as the floor (the character swims)." % a.ahead, "",
         "## Drops of more than %.0f yd" % a.min_drop, "",
         "| take-off (map) | heading | rows | states | take-off z | drop yd (12 yd) | drop yd (5 yd) | lowest floor reached (map, z) |"
         " drop > 6 yd after | lands in water | other levels here | first src |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for (p, z0, dr, low, f6, gaps, wet, d5) in big:
        others = ", ".join("%.1f" % q[0] for q in p["levels"] if q[0] != z0) or "-"
        L.append("| %.4f,%.4f | %.0f | %d | %s | %.2f | %.1f | %.1f | %.4f,%.4f z %.2f | %s | %s | %s | %s |"
                 % (p["x"], p["y"], p["h"], p["n"], "/".join(sorted(p["states"])), z0, dr, d5, low[0], low[1], low[2],
                    "%.1f yd" % f6 if f6 is not None else "-", "yes (surface)" if wet else "no", others, p["src"]))
    nofl = [p for p in out if not p["levels"]]
    L += ["", "## Summary", "",
          "- places with a drop of more than %.0f yd on at least one level: %d (on the highest level: %d)"
          % (a.min_drop, len(set(id(t[0]) for t in big)),
             sum(1 for p in out if p["levels"] and p["levels"][0][1] > a.min_drop)),
          "- places with no standable floor in the 3 x 3 cells (cannot be judged): %d" % len(nofl)]
    for p in nofl[:30]:
        L.append("  - %.4f,%.4f heading %.0f (%s)" % (p["x"], p["y"], p["h"], p["src"]))
    L += ["", "## All places", "", "| take-off | heading | rows | states | levels: z -> drop |", "|---|---|---|---|---|"]
    for p in sorted(out, key=lambda q: (q["x"], q["y"])):
        L.append("| %.4f,%.4f | %.0f | %d | %s | %s |" % (
            p["x"], p["y"], p["h"], p["n"], "/".join(sorted(p["states"])),
            "; ".join("%.1f -> %.1f" % (q[0], q[1]) for q in p["levels"]) or "no floor"))
    text = "\n".join(L) + "\n"
    if a.out:
        with open(a.out, "w", encoding="ascii", newline="\n") as f:
            f.write(text)
    print("\n".join(L[:12 + len(big)]))
    return 0


# ---------------------------------------------------------------- part 2: the drop at the Park plaza

def _lines(path, segcol="seg"):
    """consecutive rows of the same seg -> list of (seg, [(x, y)])"""
    segs = []
    cur = None
    with open(path, encoding="utf-8", errors="replace") as f:
        hdr = f.readline().rstrip("\n").split("\t")
        isg, ix, iy = hdr.index(segcol), hdr.index("x"), hdr.index("y")
        for line in f:
            p = line.split("\t")
            try:
                x, y = float(p[ix]), float(p[iy])
            except (ValueError, IndexError):
                continue
            if cur is None or cur[0] != p[isg]:
                cur = (p[isg], [])
                segs.append(cur)
            cur[1].append((x, y))
    return segs


def _seg_circle(ax, ay, bx, by, cx, cy, r, sx=17.7, sy=11.8):
    """navmap test: points every 0.25 yd on the segment (navmap yards) inside the circle"""
    ax, ay, bx, by, cx, cy = ax * sx, ay * sy, bx * sx, by * sy, cx * sx, cy * sy
    L = math.hypot(bx - ax, by - ay)
    k = max(1, int(L / 0.25))
    for q in range(0, k + 1):
        t = q / float(k)
        if math.hypot(ax + (bx - ax) * t - cx, ay + (by - ay) * t - cy) <= r:
            return True
    return False


def cmd_seeddrops(a):
    """Drops of more than --min-drop yd inside the recorded lines of seed.tsv (and optionally
    walked.tsv): a forward floor chain on the 3D grid per line; a break where the chained floor
    falls by more than min-drop between two samples is listed with both positions."""
    low_priority()
    import doodad_collision as dc
    gpath = a.grid or os.path.join(HOUT, "walkgrid_dd_h.npz")
    gr = wm.Grid.load(gpath)
    mc = main_comp(gr, gpath)
    st = (gr.ff & 1) > 0
    files = ["seed.tsv"] + (["walked.tsv"] if a.walked else [])
    L = ["# drops of more than %.0f yd inside the recorded lines (%s)" % (a.min_drop, ", ".join(files)), "",
         "Forward floor chain on `%s` per line (3 x 3 cells, 1.0 yd tolerance); a drop = the chained floor"
         " falls by more than %.0f yd from one sample to the next. The first floor of a line is the lowest"
         " street-network floor, so a line that starts on an upper floor can show a false first break."
         % (os.path.relpath(gpath, M3).replace(os.sep, "/"), a.min_drop), "",
         "| file | line | from (map, z) | to (map, z) | drop yd | 2D yd |", "|---|---|---|---|---|---|"]
    n = 0
    for fn in files:
        segs = _lines(os.path.join(NAV, fn))
        for seg, pts in segs:
            if len(pts) < 2:
                continue
            P = np.array(pts)
            if a.box:
                inb = ((P[:, 0] >= a.box[0]) & (P[:, 0] <= a.box[1]) & (P[:, 1] >= a.box[2]) & (P[:, 1] <= a.box[3]))
                if not inb.any():
                    continue
            M, rows = track_test(gr, mc, [(x, y, 0) for x, y in pts], 1.0)
            prevz = None
            prevk = None
            for r in rows:
                if r[1] == "nofloor":
                    continue
                if prevz is not None and prevz - r[2] > a.min_drop:
                    d2 = math.hypot((M[r[0], 0] - M[prevk, 0]) * 17.374999, (M[r[0], 1] - M[prevk, 1]) * 11.583333)
                    L.append("| %s | %s | %.4f,%.4f z %.1f | %.4f,%.4f z %.1f | %.1f | %.1f |"
                             % (fn, seg, M[prevk, 0], M[prevk, 1], prevz, M[r[0], 0], M[r[0], 1], r[2],
                                prevz - r[2], d2))
                    n += 1
                prevz, prevk = r[2], r[0]
    L += ["", "%d drops listed." % n]
    text = "\n".join(L) + "\n"
    print(text)
    if a.out:
        with open(a.out, "w", encoding="ascii", newline="\n") as f:
            f.write(text)
    return 0


def cmd_dropcheck(a):
    """Which recorded lines of the walking program cross a nogo circle, and which 3D floors lie in it."""
    low_priority()
    cx, cy, r = a.circle
    L = ["# nogo circle %.4f %.4f %.2f (navmap yards, scale 17.7 x 11.8)" % (cx, cy, r), ""]
    box = (cx - 0.6, cx + 0.6, cy - 0.8, cy + 0.8)
    for fn in ("seed.tsv", "walked.tsv"):
        cut = {}
        near = {}
        for seg, pts in _lines(os.path.join(NAV, fn)):
            for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:]):
                if not (box[0] <= ax <= box[1] and box[2] <= ay <= box[3]) and \
                        not (box[0] <= bx <= box[1] and box[2] <= by <= box[3]):
                    continue
                if math.hypot((bx - ax) * 17.7, (by - ay) * 11.8) > 6.0:
                    continue
                if _seg_circle(ax, ay, bx, by, cx, cy, r):
                    cut[seg] = cut.get(seg, 0) + 1
                elif _seg_circle(ax, ay, bx, by, cx, cy, r + 3.0):
                    near[seg] = near.get(seg, 0) + 1
        L.append("- %s: lines with an edge inside the circle: %s" % (fn, ", ".join(sorted(cut)) or "none"))
        L.append("- %s: lines passing within 3 yd outside it (kept): %s" % (fn, ", ".join(sorted(set(near) - set(cut))) or "none"))
    gpath = a.grid or os.path.join(HOUT, "walkgrid_dd_h.npz")
    gr = wm.Grid.load(gpath)
    st = (gr.ff & 1) > 0
    # 3D floors whose cell centre lies inside the circle (true yards; the navmap circle is in navmap yards,
    # which are 1.9 % larger in x and 1.9 % in y; the circle is mapped through map percent)
    wx, wy = wm.map_to_world(cx, cy)
    i0, j0 = gr.cell_of(wx, wy)
    rr = int(math.ceil((r + 1.0) / gr.c))
    zs = {}
    for di in range(-rr, rr + 1):
        for dj in range(-rr, rr + 1):
            for k in gr.floors(i0 + di, j0 + dj):
                if not st[k]:
                    continue
                qx, qy = gr.center(k)
                mx, my = wm.world_to_map(qx, qy)
                if math.hypot((mx - cx) * 17.7, (my - cy) * 11.8) <= r:
                    zz = round(float(gr.fz[k]))
                    zs[zz] = zs.get(zz, 0) + 1
    L.append("- standable 3D floors inside the circle (z rounded: cells): %s"
             % (", ".join("%d: %d" % kv for kv in sorted(zs.items())) or "none"))
    for name in a.tracks or []:
        p = os.path.join(LOGS, name)
        pts = read_csv(p) if name.endswith(".csv") else read_route(p)
        dmin = min(math.hypot((q[0] - cx) * 17.7, (q[1] - cy) * 11.8) for q in pts) if pts else float("nan")
        L.append("- %s: nearest sample %.1f yd from the centre (%s)" % (name, dmin, "INSIDE" if dmin <= r else "outside"))
    text = "\n".join(L) + "\n"
    print(text)
    if a.out:
        with open(a.out, "w", encoding="ascii", newline="\n") as f:
            f.write(text)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)
    sp.add_parser("terrain")
    g = sp.add_parser("grid")
    g.add_argument("--terrain")
    g.add_argument("--out")
    g.add_argument("--water-depth", type=float, default=1.5,
                   help="terrain floors deeper than this under ADT water are not standable (0 = off)")
    g.add_argument("--keep-all-terrain", action="store_true",
                   help="keep terrain floors that are not linked to the street network standable")
    g.add_argument("--bbox", nargs=4, type=float, metavar=("X0", "X1", "Y0", "Y1"))
    t = sp.add_parser("tracks")
    t.add_argument("--grid")
    t.add_argument("--tol", type=float, default=1.0)
    t.add_argument("--out")
    r = sp.add_parser("route")
    r.add_argument("--grid")
    r.add_argument("--out")
    r.add_argument("--out-route")
    r.add_argument("--corridor", type=float, default=0.0, help="use only floors within this 2D distance of the walked positions")
    pr = sp.add_parser("probe")
    pr.add_argument("points", nargs="+", help="map X,Y")
    s = sp.add_parser("stood")
    s.add_argument("--date", default=time.strftime("%Y-%m-%d"))
    s.add_argument("--grid-a")
    s.add_argument("--grid-b")
    s.add_argument("--out")
    wa = sp.add_parser("water")
    wa.add_argument("points", nargs="*", help="map X,Y")
    j = sp.add_parser("jumps")
    j.add_argument("--grid")
    j.add_argument("--out")
    j.add_argument("--ahead", type=float, default=12.0)
    j.add_argument("--min-drop", type=float, default=6.0)
    sdp = sp.add_parser("seeddrops")
    sdp.add_argument("--grid")
    sdp.add_argument("--walked", action="store_true", help="also walked.tsv (large)")
    sdp.add_argument("--box", type=float, nargs=4, metavar=("X0", "X1", "Y0", "Y1"), help="only lines with a sample in this map box")
    sdp.add_argument("--min-drop", type=float, default=6.0)
    sdp.add_argument("--out")
    dcp = sp.add_parser("dropcheck")
    dcp.add_argument("--circle", type=float, nargs=3, required=True, metavar=("X", "Y", "R_YD"))
    dcp.add_argument("--grid")
    dcp.add_argument("--tracks", nargs="*", help="files in logs/nav2 (walk2 csv or route txt)")
    dcp.add_argument("--out")
    a = p.parse_args(argv)
    return {"terrain": cmd_terrain, "grid": cmd_grid, "tracks": cmd_tracks, "route": cmd_route,
            "probe": cmd_probe, "stood": cmd_stood, "water": cmd_water, "dropcheck": cmd_dropcheck, "seeddrops": cmd_seeddrops, "jumps": cmd_jumps}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
