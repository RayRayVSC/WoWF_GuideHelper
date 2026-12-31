"""integrate_check.py - checks of the Stormwind 3D mesh against known positions.

Reads (never writes) the project's ground truth and the mesh outputs:
  out/stormwind_collision.npz, out/terrain.npz   (wmo_geom.py build)
  out/doors.tsv                                   (walkmesh.py doors)
  wowhelper/data/cmangos_classicdb/sw_creatures.tsv
  wowhelper/data/npcmenu/districts_1453.tsv
  wowhelper/hand_1126/<routes>

Checks
  npc     standing NPCs: walkable floor within 1.5 yd below .. 0.3 above the feet;
          share per district, list of failures with the nearest surface heights
  routes  hand-walked routes: chain of floor heights, max jump 1.2 yd between
          samples 0.5 yd apart; start / end height vs the end NPC's database z
  doors   distance from known doors (map percent) to the nearest found doorway

Writes out/integrate_report.md (and prints it). ASCII, Python 3.10, numpy.
"""
import argparse
import ctypes
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
M3 = os.path.dirname(HERE)
OUT = os.path.join(M3, "out")
PROJ = os.path.dirname(os.path.dirname(M3))
WH = os.path.join(PROJ, "wowhelper")
CREAT = os.path.join(WH, "data", "cmangos_classicdb", "sw_creatures.tsv")
DISTR = os.path.join(WH, "data", "npcmenu", "districts_1453.tsv")
HAND = os.path.join(WH, "hand_1126")

ROUTES = [
    ("lamb/route_lamb_cellar_down.txt", [1435, 461]),
    ("si7/route_si7_up_to_shaw.txt", [332]),
    ("si7/route_si7_cellar_down_to_doc.txt", [7207]),
    ("pig/route_pig_up_to_kendor.txt", [340]),
    ("library/route_library_door_to_dellis_upstairs.txt", [5386]),
    ("cathedral/route_cathedral_wing_down_to_crypt.txt", [12336]),
    ("cityhall/route_10782_door_to_bathrilor_upstairs.txt", [10782]),
    ("hunterhall/route_5517_hall_to_thorfin_upstairs.txt", [5517]),
    ("routes/route_1307_in.txt", [1307]),
    ("routes/route_1304_in.txt", [1304]),
    ("routes/route_1339_in.txt", [1339]),
    ("routes/route_5510_in.txt", [5510]),
]

DOORS = [
    ("tavern", 42.15, 81.78), ("armour shop", 54.07, 58.05), ("library", 51.49, 73.76),
    ("enchanting shop", 53.55, 73.75), ("reagent shop", 48.02, 82.38),
    ("fireworks shop", 43.00, 77.55), ("cobbler", 71.13, 57.90), ("barber", 61.35, 65.75),
    ("shield shop", 69.95, 57.90), ("staff shop", 48.87, 54.22),
]

WALK_NZ = math.cos(math.radians(50.0))   # same slope limit as walkmesh.py
SX, SY = 17.374999, 11.583333            # yd per map percent


def map_to_world(mx, my):
    return -7995.8333 - my * SY, 1722.9166 - mx * SX


def world_to_map(x, y):
    return (1722.9166 - y) / SX, (-7995.8333 - x) / SY


class Mesh(object):
    """triangle soup with a 2D bucket index; heights(x, y) -> surfaces at a point"""

    def __init__(self, parts, bucket=4.0):
        V = []
        T = []
        off = 0
        for v, t in parts:
            V.append(v.astype(np.float64))
            T.append(t.astype(np.int64) + off)
            off += len(v)
        V = np.concatenate(V)
        T = np.concatenate(T)
        a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
        n = np.cross(b - a, c - a)
        ln = np.linalg.norm(n, axis=1)
        ok = ln > 1e-9
        a, b, c, n, ln = a[ok], b[ok], c[ok], n[ok], ln[ok]
        self.a, self.b, self.c = a, b, c
        self.nz = np.abs(n[:, 2]) / ln
        self.walk = self.nz >= WALK_NZ
        self.bk = bucket
        lo = np.minimum(np.minimum(a[:, :2], b[:, :2]), c[:, :2])
        hi = np.maximum(np.maximum(a[:, :2], b[:, :2]), c[:, :2])
        self.x0 = lo[:, 0].min()
        self.y0 = lo[:, 1].min()
        i0 = np.floor((lo[:, 0] - self.x0) / bucket).astype(np.int64)
        i1 = np.floor((hi[:, 0] - self.x0) / bucket).astype(np.int64)
        j0 = np.floor((lo[:, 1] - self.y0) / bucket).astype(np.int64)
        j1 = np.floor((hi[:, 1] - self.y0) / bucket).astype(np.int64)
        self.nj = int(j1.max()) + 2
        keys = []
        tris = []
        span = (i1 - i0 + 1) * (j1 - j0 + 1)
        small = span == 1
        keys.append(i0[small] * self.nj + j0[small])
        tris.append(np.nonzero(small)[0])
        for t in np.nonzero(~small)[0]:
            for i in range(i0[t], i1[t] + 1):
                for j in range(j0[t], j1[t] + 1):
                    keys.append(np.array([i * self.nj + j]))
                    tris.append(np.array([t]))
        keys = np.concatenate(keys)
        tris = np.concatenate(tris)
        o = np.argsort(keys, kind="stable")
        self.keys = keys[o]
        self.tris = tris[o]

    def heights(self, x, y, walk_only=True):
        i = int(math.floor((x - self.x0) / self.bk))
        j = int(math.floor((y - self.y0) / self.bk))
        k = i * self.nj + j
        s = np.searchsorted(self.keys, k, "left")
        e = np.searchsorted(self.keys, k, "right")
        t = self.tris[s:e]
        if walk_only:
            t = t[self.walk[t]]
        if len(t) == 0:
            return np.zeros(0)
        a, b, c = self.a[t], self.b[t], self.c[t]
        d = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
        ok = np.abs(d) > 1e-12
        a, b, c, d = a[ok], b[ok], c[ok], d[ok]
        l1 = ((b[:, 1] - c[:, 1]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (y - c[:, 1])) / d
        l2 = ((c[:, 1] - a[:, 1]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (y - c[:, 1])) / d
        l3 = 1.0 - l1 - l2
        eps = -1e-6
        m = (l1 >= eps) & (l2 >= eps) & (l3 >= eps)
        z = l1[m] * a[m, 2] + l2[m] * b[m, 2] + l3[m] * c[m, 2]
        return np.unique(np.round(z, 2))


class GridFloors(object):
    """standable floors of walkgrid.npz that belong to the largest linked
    component (the street network); heights(x, y) like Mesh.heights"""

    def __init__(self, path):
        sys.path.insert(0, HERE)
        import walkmesh as wm
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        gr = wm.Grid.load(path)
        a, b = _edges(gr.cs, gr.fz, gr.ff, gr.mask, gr.fcell, gr.ncj, wm.P_STEP)
        n = len(gr.fz)
        g = coo_matrix((np.ones(len(a), np.int8), (a, b)), shape=(n, n))
        nc, lab = connected_components(g, directed=False)
        st = (gr.ff & 1) > 0
        cnt = np.bincount(lab[st], minlength=nc)
        self.main = (lab == int(np.argmax(cnt))) & st
        self.gr = gr
        self.n_main = int(self.main.sum())
        self.n_comp = int(nc)

    def heights(self, x, y):
        i, j = self.gr.cell_of(x, y)
        r = getattr(self, "radius", 0)
        z = [self.gr.fz[k] for di in range(-r, r + 1) for dj in range(-r, r + 1)
             for k in self.gr.floors(i + di, j + dj) if self.main[k]]
        return np.unique(np.round(np.array(z, np.float64), 2))


def _edges(cs, fz, ff, mask, fcell, nj, step):
    from numba import njit
    import walkmesh as wm

    @njit(cache=False)
    def run(cs, fz, ff, mask, fcell, nj, step):
        n = fz.shape[0]
        cnt = 0
        for k in range(n):
            for d in range(8):
                if (mask[k] >> d) & 1:
                    cnt += 1
        A = np.empty(cnt, np.int64)
        B = np.empty(cnt, np.int64)
        m = 0
        for k in range(n):
            for d in range(8):
                nb = wm._neighbor(cs, fz, ff, mask, fcell, nj, k, d, step)
                if nb >= 0:
                    A[m] = k
                    B[m] = nb
                    m += 1
        return A[:m], B[:m]

    return run(cs, fz, ff, mask, fcell, nj, step)


def log(msg):
    import time
    line = time.strftime("%H:%M:%S ") + msg
    with open(os.path.join(OUT, "integrate.log"), "a", encoding="ascii", errors="replace") as f:
        f.write(line + "\n")


def load_mesh():
    c = np.load(os.path.join(OUT, "stormwind_collision.npz"))
    t = np.load(os.path.join(OUT, "terrain.npz"))
    return Mesh([(c["vertices"], c["triangles"]), (t["vertices"], t["triangles"])])


def read_creatures():
    rows = []
    with open(CREAT, encoding="utf-8") as f:
        hdr = f.readline().rstrip("\n").split("\t")
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) < len(hdr):
                continue
            r = dict(zip(hdr, p))
            for k in ("x", "y", "z", "mx", "my"):
                r[k] = float(r[k])
            r["entry"] = int(r["entry"])
            r["movetype"] = int(r["movetype"])
            rows.append(r)
    return rows


def read_districts():
    ds = []
    with open(DISTR, encoding="utf-8") as f:
        f.readline()
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) >= 6 and p[0] == "district" and p[4] == "polygon":
                pts = [tuple(float(v) for v in q.split(",")) for q in p[5].split()]
                ds.append((p[1], pts))
    return ds


def in_poly(x, y, pts):
    ins = False
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            xc = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < xc:
                ins = not ins
    return ins


def district(mx, my, ds):
    for k, pts in ds:
        if in_poly(mx, my, pts):
            return k
    return "canal/other"


def check_npcs(mesh, L):
    ds = read_districts()
    cr = [r for r in read_creatures() if r["movetype"] == 0]
    per = {}
    fails = []
    hit_n = 0
    for r in cr:
        hz = mesh.heights(r["x"], r["y"])
        ok = bool(np.any((hz >= r["z"] - 1.5) & (hz <= r["z"] + 0.3)))
        d = district(r["mx"], r["my"], ds)
        v = per.setdefault(d, [0, 0])
        v[1] += 1
        if ok:
            v[0] += 1
            hit_n += 1
        else:
            ha = mesh.heights(r["x"], r["y"], walk_only=False)
            below = hz[hz < r["z"]]
            above = hz[hz > r["z"]]
            fails.append((r, d, below.max() if len(below) else None,
                          above.min() if len(above) else None,
                          ha[np.argmin(np.abs(ha - r["z"]))] if len(ha) else None))
    L.append("## 1. NPC floor test")
    L.append("")
    L.append("Standing NPCs (movetype 0): %d. Hit = walkable surface (slope <= 50 deg, collision "
             "WMO or terrain) between 1.5 yd below and 0.3 yd above the feet." % len(cr))
    L.append("")
    L.append("**Hits: %d of %d = %.1f %%**" % (hit_n, len(cr), 100.0 * hit_n / max(1, len(cr))))
    L.append("")
    L.append("| district | hits | NPCs | share |")
    L.append("|---|---|---|---|")
    for d in sorted(per):
        h, n = per[d]
        L.append("| %s | %d | %d | %.1f %% |" % (d, h, n, 100.0 * h / n))
    L.append("")
    L.append("Failures (nearest walkable floor below / above the feet, nearest surface of any slope):")
    L.append("")
    L.append("| entry | name | district | map x,y | z | floor below | floor above | any surface |")
    L.append("|---|---|---|---|---|---|---|---|")
    f2 = lambda v: "-" if v is None else "%.2f" % v
    for r, d, b, a, any_ in fails:
        L.append("| %d | %s | %s | %.2f,%.2f | %.2f | %s | %s | %s |"
                 % (r["entry"], r["name"], d, r["mx"], r["my"], r["z"], f2(b), f2(a), f2(any_)))
    L.append("")
    return hit_n, len(cr)


def read_route(path):
    pts = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            p = line.split()
            if len(p) >= 3 and p[0] == "p":
                pts.append((float(p[1]), float(p[2])))
    return pts


def chain(mesh, pts, maxjump=1.2, step=0.5, start=None, maxgap=2):
    """samples along the route; returns (samples, heights per sample, reach sets, broke_at).
    start: optional filter(heights at the first sample) -> allowed start heights.
    Up to maxgap consecutive samples (0.5 yd each) without a matching floor are
    bridged (cracks between triangles, small objects); the route must end on a floor."""
    W = [map_to_world(mx, my) for mx, my in pts]
    S = []
    for i in range(len(W) - 1):
        (x1, y1), (x2, y2) = W[i], W[i + 1]
        n = max(1, int(math.ceil(math.hypot(x2 - x1, y2 - y1) / step)))
        for k in range(n):
            t = k / float(n)
            S.append((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, i))
    S.append((W[-1][0], W[-1][1], len(W) - 1))
    H = [mesh.heights(x, y) for x, y, _ in S]
    R = [H[0] if start is None else start(H[0])]
    if len(R[0]) == 0:
        return S, H, R, 0
    last = R[0]
    gap = 0
    for i in range(1, len(S)):
        h = H[i]
        r = np.zeros(0)
        if len(h):
            m = np.min(np.abs(h[:, None] - last[None, :]), axis=1) <= maxjump
            r = h[m]
        R.append(r)
        if len(r):
            last = r
            gap = 0
        else:
            gap += 1
            if gap > maxgap:
                return S, H, R, i - gap + 1
    return S, H, R, None


def backtrack(R, endz):
    """one height per sample (None in bridged gaps), ending nearest endz"""
    zs = [None] * len(R)
    cur = None
    for i in range(len(R) - 1, -1, -1):
        r = R[i]
        if len(r) == 0:
            continue
        ref = endz if cur is None else cur
        cur = float(r[np.argmin(np.abs(r - ref))])
        zs[i] = cur
    return zs


def _route_rows(src, L, label, start_filter, cr, res):
    L.append("### %s" % label)
    L.append("")
    L.append("| route | points | chain | start z | end z | min..max z on chain | end NPC | NPC z | end z - NPC z | note |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for rel, ents in ROUTES:
        path = os.path.join(HAND, rel.replace("/", os.sep))
        name = rel.split("/")[-1]
        if not os.path.exists(path):
            L.append("| %s | - | file missing | | | | | | | |" % name)
            continue
        pts = read_route(path)
        S, H, R, broke = chain(src, pts, start=start_filter(pts) if start_filter else None)
        ex, ey = map_to_world(*pts[-1])
        cand = [r for r in cr if r["entry"] in ents]
        npc = min(cand, key=lambda r: math.hypot(r["x"] - ex, r["y"] - ey)) if cand else None
        if broke is None:
            zs = backtrack(R, npc["z"] if npc else R[-1].max())
            zv = [z for z in zs if z is not None]
            ngap = sum(1 for z in zs if z is None)
            dz = zv[-1] - npc["z"] if npc else float("nan")
            L.append("| %s | %d | yes | %.2f | %.2f | %.2f..%.2f | %s %d | %.2f | %+.2f | %s |"
                     % (name, len(pts), zv[0], zv[-1], min(zv), max(zv),
                        npc["name"] if npc else "-", npc["entry"] if npc else 0,
                        npc["z"] if npc else 0, dz,
                        ("%d of %d samples bridged" % (ngap, len(zs))) if ngap else ""))
            res.append((label, name, True, dz))
        else:
            x, y, pi = S[broke]
            mx, my = world_to_map(x, y)
            note = ("no floor within 1.2 yd for more than 1 yd from sample %d (after route point %d, map %.2f,%.2f): floors here %s; "
                    "reachable before %s" % (broke, pi + 1, mx, my,
                                              ",".join("%.1f" % v for v in H[broke][:8]) or "none",
                                              ",".join("%.1f" % v for v in R[broke - 1][:8])
                                              if broke > 0 else "none"))
            L.append("| %s | %d | NO | %s | - | - | %s %d | %.2f | - | %s |"
                     % (name, len(pts), ",".join("%.1f" % v for v in H[0][:6]),
                        npc["name"] if npc else "-", npc["entry"] if npc else 0,
                        npc["z"] if npc else 0, note))
            res.append((label, name, False, None))
    L.append("")


def check_routes(mesh, gf, L):
    cr = read_creatures()
    L.append("## 2. Hand-walked routes")
    L.append("")
    L.append("Route points converted to world x,y, sampled every 0.5 yd; a chain = one floor "
             "height per sample, consecutive heights within 1.2 yd; gaps of at most 2 samples "
             "(1 yd) without a matching floor are bridged and counted. End NPC = the listed entry nearest "
             "to the route's last point (database z = feet).")
    L.append("")
    L.append("(a) floors of the walk grid (walkgrid.npz, standable = 1.9 yd headroom) that belong to its "
             "largest linked component (%d of %d components; %d floors). This drops the terrain and "
             "other surfaces buried under the city." % (1, gf.n_comp, gf.n_main))
    L.append("")
    L.append("(b) walkable triangles of the raw mesh (collision WMO + terrain, slope <= 50 deg), "
             "start restricted to heights within 0.5 yd of an (a) floor at the first point.")
    L.append("")
    res = []
    _route_rows(gf, L, "(a) walk grid, main component", None, cr, res)

    def sf(pts):
        x, y = map_to_world(*pts[0])
        ok = gf.heights(x, y)

        def f(h):
            if len(ok) == 0:
                return h[:0]
            return h[np.min(np.abs(h[:, None] - ok[None, :]), axis=1) <= 0.5]
        return f
    _route_rows(mesh, L, "(b) raw mesh", sf, cr, res)
    gf.radius = 1
    _route_rows(gf, L, "(c) walk grid, main component, floors of the 3 x 3 cells around each "
                "sample (hand-recorded points are off by up to about 0.5 yd)", None, cr, res)
    gf.radius = 0
    return res


def check_doors(L):
    p = os.path.join(OUT, "doors.tsv")
    rows = []
    with open(p, encoding="ascii") as f:
        hdr = f.readline().rstrip("\n").split("\t")
        for line in f:
            r = dict(zip(hdr, line.rstrip("\n").split("\t")))
            rows.append(r)
    L.append("## 3. Doorways (walkmesh.py doors) vs doors known from the walks")
    L.append("")
    L.append("doors.tsv rows: %d. Distance in yards (17.375 x 11.583 yd per map percent)." % len(rows))
    L.append("")
    L.append("| door | map x,y | nearest found | distance yd | found heading in | group |")
    L.append("|---|---|---|---|---|---|")
    ds = []
    for nm, mx, my in DOORS:
        best = None
        for r in rows:
            d = math.hypot((float(r["mapx"]) - mx) * SX, (float(r["mapy"]) - my) * SY)
            if best is None or d < best[0]:
                best = (d, r)
        d, r = best
        ds.append(d)
        L.append("| %s | %.2f,%.2f | %s,%s | %.1f | %s | %s |"
                 % (nm, mx, my, r["mapx"], r["mapy"], d, r["heading_in_deg"], r["group"]))
    L.append("")
    return ds


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(OUT, "integrate_report.md"))
    ap.add_argument("--skip-doors", action="store_true")
    a = ap.parse_args(argv)
    try:
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    except Exception:
        pass
    log("start; loading mesh")
    mesh = load_mesh()
    L = ["# integrate report", ""]
    check_npcs(mesh, L)
    log("loading walk grid and its components")
    gf = GridFloors(os.path.join(OUT, "walkgrid.npz"))
    log("grid: %d components, main %d floors" % (gf.n_comp, gf.n_main))
    check_routes(mesh, gf, L)
    if not a.skip_doors and os.path.exists(os.path.join(OUT, "doors.tsv")):
        check_doors(L)
    txt = "\n".join(L) + "\n"
    with open(a.out, "w", encoding="ascii", errors="replace", newline="\n") as f:
        f.write(txt)
    sys.stdout.write(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
