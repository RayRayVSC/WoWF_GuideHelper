#!/usr/bin/env python3
"""plangate.py - (rule1_planners2, 2026-11-27) the safety gate on every route the 3D planners hand out for walking.

Why: the account owner's rule 1 of 2026-11-27 (run only; walking pace only within 3 yd of the target NPC; a ledge,
a water edge or a stair is solved by the SHAPE of the route). With RULE1_RUN on (pace.py) the points the planners
used to walk for a reason (walk_drop: a turn 0.6 yd from an open 4 yd edge, walk_narrow, walk_slope) now run on the
same line. So every plan is checked here, with the code of wowhelper_dev/water_margin/water_margin.py v2 imported
in-process (read only), the same rule as its --accept: no 3.5 yd blind straight run (the x25 watchdog's worst case)
at the segment heading or at +-15 deg may end in water or in a fall of 3 yd or more, and floors must be found under
98 % of the samples. A plan whose floor lies under water (the canal bed under a street) fails too ("underwater").
A failing plan is planned again with discs closed around the places where the blind runs leave the floor (the
learned-block lever of meshnav.apply_closures / meshnav.Closer), at most TRIES times; a plan that still fails is
handed out marked failing: the planner's result line says ok=0 why=gate_<why> ... gate=fail (every caller of
2026-11-27 refuses ok=0), and the route file stays where it was written so that a person can look at it.

Switch: environment PLAN_GATE = on (default: a failing plan gets ok=0), warn (ok stays as it was, the line says
gate=fail; only for a person who looked at the plan), off (no gate, no gate fields).

Cost: the gate world (water_margin's grid + obstacle / water cache) is loaded once per process, on the first
check (about 3-6 s); one check of a route then takes milliseconds to a few hundred ms (see the delivery notes).
numba's compiled kernels of water_margin go into code/__pycache__/plangate_numba (never into water_margin/);
the obstacle cache is read from water_margin/cache when it matches the grid, else built once into
code/__pycache__/plangate_cache.

Nothing here talks to the game. ASCII, LF.
"""
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
WM_DIR = os.path.join(ROOT, "wowhelper_dev", "water_margin")
CACHE = os.path.join(HERE, "__pycache__", "plangate_numba")
OBST_CACHE = os.path.join(HERE, "__pycache__", "plangate_cache")

TRIES = 2                  # re-plans after a failing check
BLOCK_R = (1.2, 2.0)       # radius (yd) of the discs closed on re-plan try 1, 2
BLOCK_SPACING = 0.8        # yd between two discs of one failing stretch
BLOCK_MAX = 24             # discs per try
END_KEEP = 2.0             # no disc within this (2D yd) of a route end: the ends cannot move
NOFLOOR_SHARE = 0.02       # water_margin --accept: no floor under more than 2 % of the samples = cannot be judged
UNDER_R = 3.0              # yd: a liquid surface this near (2D) counts for "floor under water" (holes of the mesh)
SWIM = 1.5                 # yd: a floor this far under the surface = swimming (water_margin.SWIM)
# "lowfloor" (map 1453): a roofed floor at canal-bed height (LOW_MIN .. LOW_MAX) under an open-sky standable floor at
# street height (DECK_MIN .. DECK_MAX, within one cell). OFF by default since fix round 2 (2026-11-27): the floor
# 87.49 at 53.6528,78.8302 it was made for is DRY lower street at the foot of the Mage Quarter ramp (route_1312_in
# starts there, walked in and back at run speed 08:25; water_margin: no water within 15 yd on that floor). Height
# below the canal surface is no evidence of water; water is judged from the game's water data (_under) only.
# Opt-in: PLANGATE_LOWFLOOR=1.
CANAL_Z = 95.47
LOW_MIN, LOW_MAX = 80.0, 91.5
DECK_MIN, DECK_MAX = 100.0, 106.0


def mode():
    m = os.environ.get("PLAN_GATE", "on").strip().lower()
    return m if m in ("on", "warn", "off") else "on"


def word(s):
    import re
    s = re.sub(r"[^A-Za-z0-9_:.,+/-]+", "_", str(s)).strip("_")
    return s or "-"


class Result(object):
    """ok: True / False; state: pass / fail / error / off; why: word; at: (mx, my) or None; file: the failing
    file; dirs: per checked direction dict(file, dir, ok, why, at, text, n, under, nofloor); blocks: discs for a
    re-plan [dict(wx, wy, z, mx, my)]; ms: time of the check."""

    def __init__(self):
        self.ok = True
        self.state = "pass"
        self.why = "-"
        self.at = None
        self.file = "-"
        self.dirs = []
        self.blocks = []
        self.ms = 0.0
        self.tries = 0

    def fields(self):
        """the key=value fields for a planner's result line ('' when the gate is off)"""
        if self.state == "off":
            return ""
        at = "-" if self.at is None else "%.4f,%.4f" % self.at
        return " gate=%s gate_tries=%d gate_why=%s gate_at=%s gate_file=%s gate_ms=%.0f" % (
            self.state, self.tries, word(self.why), at, (self.file or "-").replace("\\", "/"), self.ms)

    def refuse(self):
        """True when the planner must hand the plan out as failing (ok=0)"""
        return (not self.ok) and mode() == "on"


def off_result():
    r = Result()
    r.state = "off"
    return r


class Gate(object):
    def __init__(self):
        self.wmg = None
        self.W = None
        self.M = None
        self.load_s = 0.0
        self.err = None
        self.last_spans = []

    # ------------------------------------------------------------ loading (once per process)
    def _import(self):
        try:
            import numba.core.config as ncfg
        except Exception:      # noqa
            ncfg = None
        old = ncfg.CACHE_DIR if ncfg is not None else None
        env_old = os.environ.get("NUMBA_CACHE_DIR")
        try:
            os.makedirs(CACHE, exist_ok=True)
            if ncfg is not None:
                ncfg.CACHE_DIR = CACHE       # the dispatchers of water_margin take their cache folder at definition
            os.environ["NUMBA_CACHE_DIR"] = CACHE
            if WM_DIR not in sys.path:
                sys.path.insert(0, WM_DIR)
            import water_margin as wmg       # noqa: E402
        finally:
            if ncfg is not None:
                ncfg.CACHE_DIR = old
            if env_old is None:
                os.environ.pop("NUMBA_CACHE_DIR", None)
            else:
                os.environ["NUMBA_CACHE_DIR"] = env_old
        return wmg

    def _world(self, wmg, M):
        """water_margin.load_world without writing into water_margin/: its obstacle cache when it matches the
        grid and the collision file, else ours (built once)"""
        import numpy as np
        W = wmg.World()
        W.M = M
        g = np.load(M.grid, allow_pickle=False)
        W.x0, W.x1, W.y0, W.y1 = [float(v) for v in g["bbox"]]
        W.c = float(g["cell"])
        W.nci = int(g["nci"])
        W.ncj = int(g["ncj"])
        W.cs = np.asarray(g["cs"], np.int64)
        W.fz = np.asarray(g["fz"], np.float32).astype(np.float64)
        W.ff = np.asarray(g["ff"], np.uint8)
        W.mask = np.asarray(g["mask"], np.uint8)
        del g
        W.fcell = np.repeat(np.arange(len(W.cs) - 1, dtype=np.int64), np.diff(W.cs))
        name = "obst_%d_%s.npz" % (M.map_id, os.path.splitext(os.path.basename(M.grid))[0])
        sig = wmg._file_sig(M.grid) + "|" + wmg._file_sig(M.coll)
        z = None
        for p in (os.path.join(wmg.CACHE, name), os.path.join(OBST_CACHE, name)):
            if os.path.exists(p):
                zz = np.load(p, allow_pickle=False)
                if str(zz["sig"]) == sig:
                    z = zz
                    break
        if z is None:
            os.makedirs(OBST_CACHE, exist_ok=True)
            p = os.path.join(OBST_CACHE, name)
            wmg.build_cache(M, W, p)
            z = np.load(p, allow_pickle=False)
        W.ocs = np.asarray(z["ocs"], np.int64)
        W.olo = np.asarray(z["olo"], np.float32)
        W.ohi = np.asarray(z["ohi"], np.float32)
        W.wz = np.asarray(z["wz"], np.float32)
        return W

    def load(self):
        if self.W is not None or self.err is not None:
            return self.err is None
        t0 = time.time()
        try:
            self.wmg = self._import()
            self.M = self.wmg.map_setup(1453)
            self.W = self._world(self.wmg, self.M)
        except Exception as e:      # noqa
            self.err = "%s: %s" % (type(e).__name__, e)
            self.W = None
        self.load_s = time.time() - t0
        return self.err is None

    # ------------------------------------------------------------ floors under water
    def _under(self, K, SX, SY):
        """per sample True when its floor lies under water: the highest liquid surface of the cells within UNDER_R yd
        (water_margin's raster of the WMO liquid + ADT water) is more than SWIM above the floor (and at most 40 yd),
        and no floor of the sample's own cell lies between them. water_margin's own rule looks only at the sample's
        cell; the radius covers holes of the WMO liquid mesh at the canal's edges (test B: canal bed 85.89 under the
        95.47 canal at 64.99,51.93; test B3: canal bed 90.24 at 62.05,52.50)."""
        import numpy as np
        W = self.W
        n = len(K)
        out = np.zeros(n, bool)
        ok = K >= 0
        if n == 0 or not ok.any():
            return out
        rr = int(math.ceil(UNDER_R / W.c))
        a = np.arange(-rr, rr + 1)
        DX, DY = np.meshgrid(a, a, indexing="ij")
        sel = (DX * DX + DY * DY) * W.c * W.c <= UNDER_R * UNDER_R
        DX, DY = DX[sel], DY[sel]
        ci = np.floor((SX - W.x0) / W.c).astype(np.int64)
        cj = np.floor((SY - W.y0) / W.c).astype(np.int64)
        I = ci[:, None] + DX[None, :]
        J = cj[:, None] + DY[None, :]
        valid = (I >= 0) & (J >= 0) & (I < W.nci) & (J < W.ncj)
        idx = np.where(valid, I * W.ncj + J, 0)
        wv = W.wz[idx].astype(np.float64)
        wv[~valid] = np.nan
        wv = np.where(np.isnan(wv), -1e9, wv)
        wmax = wv.max(axis=1)
        z = np.where(ok, W.fz[np.maximum(K, 0)], 1e9)
        cand = ok & (wmax - z > SWIM) & (wmax - z <= 40.0)
        for q in np.nonzero(cand)[0]:
            cc = ci[q] * W.ncj + cj[q]
            if 0 <= ci[q] < W.nci and 0 <= cj[q] < W.ncj:
                fl = W.fz[W.cs[cc]:W.cs[cc + 1]]
                if np.any((fl > z[q] + 0.05) & (fl < wmax[q])):
                    continue
            out[q] = True
        return out

    def _lowfloor(self, K, SX, SY):
        """per sample True for a "lowfloor" (see LOW_MIN above): map 1453, floor in LOW_MIN .. LOW_MAX, no open sky
        over it, an open-sky standable floor in DECK_MIN .. DECK_MAX in its cell or a neighbour cell. Opt-in only
        (PLANGATE_LOWFLOOR=1; fix round 2)"""
        import numpy as np
        W = self.W
        n = len(K)
        out = np.zeros(n, bool)
        if os.environ.get("PLANGATE_LOWFLOOR", "0") != "1" or self.M.map_id != 1453:
            return out
        for q in range(n):
            k = int(K[q])
            if k < 0:
                continue
            z = W.fz[k]
            if not (LOW_MIN <= z <= LOW_MAX) or (W.ff[k] & 2):
                continue
            i = int(math.floor((SX[q] - W.x0) / W.c))
            j = int(math.floor((SY[q] - W.y0) / W.c))
            hit = False
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    ii, jj = i + di, j + dj
                    if ii < 0 or jj < 0 or ii >= W.nci or jj >= W.ncj:
                        continue
                    cc = ii * W.ncj + jj
                    for t in range(W.cs[cc], W.cs[cc + 1]):
                        if DECK_MIN <= W.fz[t] <= DECK_MAX and (W.ff[t] & 3) == 3:
                            hit = True
                            break
                    if hit:
                        break
                if hit:
                    break
            out[q] = hit
        return out

    # ------------------------------------------------------------ one direction
    def _judge(self, R):
        """the --accept rule on one route direction: (fail, why, at, text, blocks, n, under, nofloor)"""
        import numpy as np
        wmg, W, M = self.wmg, self.W, self.M
        S = R.samples
        n = len(S)
        K0, amb, off, src, alts = wmg.choose_floors(W, S)
        chains = [K0] + [a["K"] for a in alts]
        SX = np.array([s[1] for s in S], np.float64)
        SY = np.array([s[2] for s in S], np.float64)
        H = np.array([s[5] for s in S], np.float64)
        offs = (0.0, -wmg.CONE, wmg.CONE)
        worst = None
        for K in chains:
            A = wmg.blind_set(W, SX, SY, K, H, offs, wmg.BLIND_A)
            C = wmg.combine(A, offs)
            C["hx"] = SX + C["evd"] * C["ux"]
            C["hy"] = SY + C["evd"] * C["uy"]
            hz = C["hz"]
            nof = int((K < 0).sum())
            wet = self._under(K, SX, SY)
            low = self._lowfloor(K, SX, SY) & ~wet
            deep = wet | low
            under = int(deep.sum())
            sts = wmg.stretches(R, S, hz, C, M, offs)
            fail = bool(sts) or nof > NOFLOOR_SHARE * n or under > 0
            key = (fail, under, int((hz > 0).sum()), nof)
            if worst is None or key > worst[0]:
                worst = (key, K, C, hz, sts, nof, under, fail, deep, wet)
        key, K, C, hz, sts, nof, under, fail, deep, wet = worst
        spans = [(t["p_from"], t["p_to"]) for t in sts]
        if getattr(R, "reversed_of", None):
            spans = [(wmg.orig_p(R, b), wmg.orig_p(R, a)) for a, b in spans]
        self.last_spans = spans
        if not fail:
            return False, "-", None, "", [], n, 0, nof
        if wet.any():
            q = int(np.nonzero(wet)[0][0])
            why = "underwater"
            at = (S[q][3], S[q][4])
            text = "%d of %d samples on a floor under water (first p%d %.4f,%.4f z %.2f)" % (
                int(wet.sum()), n, S[q][0] + 1, S[q][3], S[q][4], W.fz[K[q]])
        elif under:
            q = int(np.nonzero(deep)[0][0])
            why = "lowfloor"
            at = (S[q][3], S[q][4])
            text = ("%d of %d samples on a roofed floor at canal-bed height (below the canal level %.2f) under an "
                    "open-sky street floor (first p%d %.4f,%.4f z %.2f; no water data there: canal bed or a dry lower "
                    "level)" % (under, n, CANAL_Z, S[q][0] + 1, S[q][3], S[q][4], W.fz[K[q]]))
        elif sts:
            st = max(sts, key=lambda t: (t["cls"], -t["evd"]))
            why = {1: "fall", 2: "fall", 3: "water", 4: "fatal"}.get(st["cls"], "exposed")
            at = st["m_from"]
            text = " | ".join(wmg.fmt_stretch(R, t) for t in sts[:3]) + (" | +%d more" % (len(sts) - 3) if len(sts) > 3 else "")
        else:
            why = "nofloor"
            q = int(np.nonzero(K < 0)[0][0])
            at = (S[q][3], S[q][4])
            text = "no floor under %d of %d samples (first p%d %.4f,%.4f)" % (nof, n, S[q][0] + 1, S[q][3], S[q][4])
        # discs for a re-plan: where the failing blind runs leave the floor (for a floor under water: the sample)
        blocks = []
        e0 = (S[0][1], S[0][2])
        e1 = (S[-1][1], S[-1][2])
        for q in range(n):
            if not (hz[q] > 0 or deep[q]) or K[q] < 0:
                continue
            bx, by = (S[q][1], S[q][2]) if deep[q] else (float(C["hx"][q]), float(C["hy"][q]))
            if math.hypot(bx - e0[0], by - e0[1]) < END_KEEP or math.hypot(bx - e1[0], by - e1[1]) < END_KEEP:
                continue
            if any(math.hypot(bx - b["wx"], by - b["wy"]) < BLOCK_SPACING for b in blocks):
                continue
            mx, my = wmg.w2m(M, bx, by)
            blocks.append(dict(wx=bx, wy=by, z=float(W.fz[K[q]]), mx=mx, my=my))
            if len(blocks) >= BLOCK_MAX:
                break
        return True, why, at, text, blocks, n, under, nof

    # ------------------------------------------------------------ public
    def check(self, items):
        """items: [(route file, both)] (both: judge the reversed line too, for a plan that is also walked back).
        Returns a Result."""
        r = Result()
        if mode() == "off":
            return off_result()
        t0 = time.time()
        if not self.load():
            r.ok, r.state, r.why = False, "error", "error_" + word(self.err)[:60]
            r.ms = (time.time() - t0) * 1000.0
            return r
        wmg, M = self.wmg, self.M
        for path, both in items:
            try:
                R = wmg.read_route(path, M)
            except (IOError, OSError) as e:
                r.ok, r.state, r.why, r.file = False, "error", "error_unreadable", path
                r.dirs.append(dict(file=path, dir="in", ok=False, why="unreadable", at=None, text=str(e), n=0,
                                   under=0, nofloor=0))
                continue
            if len(R.pts) < 2:
                r.dirs.append(dict(file=path, dir="in", ok=True, why="-", at=None, text="fewer than 2 points", n=0,
                                   under=0, nofloor=0))
                continue
            dirs = [("in", R)] + ([("back", wmg.reverse_route(R))] if both else [])
            for dn, D in dirs:
                D.samples = wmg.sample_route(D, M)
                if not D.samples:
                    r.dirs.append(dict(file=path, dir=dn, ok=True, why="-", at=None, text="zero length", n=0,
                                       under=0, nofloor=0))
                    continue
                fail, why, at, text, blocks, n, under, nof = self._judge(D)
                r.dirs.append(dict(file=path, dir=dn, ok=not fail, why=why, at=at, text=text, n=n, under=under,
                                   nofloor=nof, spans=list(self.last_spans)))
                if fail:
                    if r.ok:
                        r.why, r.at, r.file = why, at, path
                    elif why == "underwater" and r.why != "underwater":
                        r.why, r.at, r.file = why, at, path
                    r.ok = False
                    r.state = "fail"
                    for b in blocks:
                        if not any(math.hypot(b["wx"] - o["wx"], b["wy"] - o["wy"]) < BLOCK_SPACING for o in r.blocks):
                            r.blocks.append(b)
        r.blocks = r.blocks[:BLOCK_MAX]
        r.ms = (time.time() - t0) * 1000.0
        return r


_GATE = [None]


def get():
    if _GATE[0] is None:
        _GATE[0] = Gate()
    return _GATE[0]


def check(items):
    return get().check(items)


def learned_blocks(res, tries_done):
    """discs of a failing Result in meshnav's learned-block form (map percent; radius by the try number)"""
    r = BLOCK_R[min(tries_done, len(BLOCK_R) - 1)]
    return [dict(mx=b["mx"], my=b["my"], z=b["z"], r=r, why="plangate_try%d" % (tries_done + 1), t="-")
            for b in res.blocks]


def close_on(gr, blocks, closer=None):
    """a proxy grid with the discs of learned_blocks(...) closed on their floor (meshnav.Closer, zmode z);
    closer: an existing meshnav.Closer to add to. Returns (proxy grid, closer)."""
    import meshnav as mn
    import walkmesh as wm
    cl = closer if closer is not None else mn.Closer(gr)
    for b in blocks:
        wx, wy = wm.map_to_world(b["mx"], b["my"])
        cl.close_disc(wx, wy, b["r"], "z", b["z"])
    return cl.grid(), cl
