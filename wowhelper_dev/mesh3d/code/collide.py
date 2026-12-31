#!/usr/bin/env python3
"""collide.py - segment tests against the merged collision mesh (planner round 2, 2026-11-26).

The merged mesh = out/stormwind_collision.npz (WMO collision triangles of the city and the other placed WMOs)
+ out/doodad_collision.npz (placed M2 objects whose status is 'used', the same set as walkgrid_dd.npz).
Terrain is not included (ground only; it is never a wall beside a street floor).

Used by pace.py (is the empty cell beside the path an open drop or a wall?) and stand.py (is the line between
the stand and the NPC clear at chest height?). Nothing here talks to the game.

    ci = get_index()                      # loaded once per process (about 1 s)
    hit = ci.blocked(P, Q, za=None, zb=None, low=-1.0)
        P, Q: (n, 3) world points; returns a bool array, True = some triangle crosses the segment.
        low >= 0: a triangle whose highest vertex lies below (floor under the crossing point) + low is
        ignored (a counter, a crate): the floor under the crossing point is za + t (zb - za).
"""
import math
import os
import sys
import time

import numpy as np
from numba import njit

HERE = os.path.dirname(os.path.abspath(__file__))
MESH3D = os.path.dirname(HERE)
OUT = os.path.join(MESH3D, "out")
WMO_NPZ = os.path.join(OUT, "stormwind_collision.npz")
DD_NPZ = os.path.join(OUT, "doodad_collision.npz")
HASH_CELL = 2.0
BBOX = (-9160.0, -7990.0, -20.0, 1725.0)     # walkmesh.CITY_BBOX


@njit(cache=True)
def _cell_range(v0, v1, o, h, n):
    a = int(math.floor((v0 - o) / h))
    b = int(math.floor((v1 - o) / h))
    if a < 0:
        a = 0
    if b > n - 1:
        b = n - 1
    return a, b


@njit(cache=True)
def _count(tb, x0, y0, h, ni, nj):
    cnt = np.zeros(ni * nj + 1, np.int64)
    for t in range(tb.shape[0]):
        if tb[t, 1] < x0 or tb[t, 3] < y0:
            continue
        i0, i1 = _cell_range(tb[t, 0], tb[t, 1], x0, h, ni)
        j0, j1 = _cell_range(tb[t, 2], tb[t, 3], y0, h, nj)
        for i in range(i0, i1 + 1):
            for j in range(j0, j1 + 1):
                cnt[i * nj + j + 1] += 1
    return cnt


@njit(cache=True)
def _fill(tb, x0, y0, h, ni, nj, start, ids):
    pos = start[:-1].copy()
    for t in range(tb.shape[0]):
        if tb[t, 1] < x0 or tb[t, 3] < y0:
            continue
        i0, i1 = _cell_range(tb[t, 0], tb[t, 1], x0, h, ni)
        j0, j1 = _cell_range(tb[t, 2], tb[t, 3], y0, h, nj)
        for i in range(i0, i1 + 1):
            for j in range(j0, j1 + 1):
                c = i * nj + j
                ids[pos[c]] = t
                pos[c] += 1


@njit(cache=True)
def _seg_tri(px, py, pz, dx, dy, dz, V, T, t):
    """Moller-Trumbore for a segment P + s D, s in [0, 1]; returns s or -1"""
    ax, ay, az = V[T[t, 0], 0], V[T[t, 0], 1], V[T[t, 0], 2]
    e1x, e1y, e1z = V[T[t, 1], 0] - ax, V[T[t, 1], 1] - ay, V[T[t, 1], 2] - az
    e2x, e2y, e2z = V[T[t, 2], 0] - ax, V[T[t, 2], 1] - ay, V[T[t, 2], 2] - az
    pvx = dy * e2z - dz * e2y
    pvy = dz * e2x - dx * e2z
    pvz = dx * e2y - dy * e2x
    det = e1x * pvx + e1y * pvy + e1z * pvz
    if abs(det) < 1e-12:
        return -1.0
    inv = 1.0 / det
    tx, ty, tz = px - ax, py - ay, pz - az
    u = (tx * pvx + ty * pvy + tz * pvz) * inv
    if u < 0.0 or u > 1.0:
        return -1.0
    qx = ty * e1z - tz * e1y
    qy = tz * e1x - tx * e1z
    qz = tx * e1y - ty * e1x
    v = (dx * qx + dy * qy + dz * qz) * inv
    if v < 0.0 or u + v > 1.0:
        return -1.0
    s = (e2x * qx + e2y * qy + e2z * qz) * inv
    if s < 0.0 or s > 1.0:
        return -1.0
    return s


@njit(cache=True)
def _query(P, Q, ZA, ZB, LOW, V, T, tmaxz, x0, y0, h, ni, nj, start, ids, out, hit_t):
    for s in range(P.shape[0]):
        px, py, pz = P[s, 0], P[s, 1], P[s, 2]
        dx, dy, dz = Q[s, 0] - px, Q[s, 1] - py, Q[s, 2] - pz
        i0, i1 = _cell_range(min(px, Q[s, 0]), max(px, Q[s, 0]), x0, h, ni)
        j0, j1 = _cell_range(min(py, Q[s, 1]), max(py, Q[s, 1]), y0, h, nj)
        hit = False
        for i in range(i0, i1 + 1):
            if hit:
                break
            for j in range(j0, j1 + 1):
                if hit:
                    break
                c = i * nj + j
                for e in range(start[c], start[c + 1]):
                    t = ids[e]
                    r = _seg_tri(px, py, pz, dx, dy, dz, V, T, t)
                    if r < 0.0:
                        continue
                    if LOW[s] >= 0.0:
                        zf = ZA[s] + r * (ZB[s] - ZA[s])
                        if tmaxz[t] < zf + LOW[s]:
                            continue
                    hit = True
                    hit_t[s] = t
                    break
        out[s] = hit


class CollisionIndex(object):
    def __init__(self, wmo=WMO_NPZ, dd=DD_NPZ, h=HASH_CELL, bbox=BBOX):
        t0 = time.time()
        Vs, Ts, src = [], [], []
        off = 0
        self.files = []
        for p in (wmo, dd):
            if not p or not os.path.exists(p):
                continue
            z = np.load(p, allow_pickle=False)
            V = np.asarray(z["vertices"], np.float64)
            T = np.asarray(z["triangles"], np.int64)
            if "tri_doodad" in z.files and "dd_status" in z.files:
                st = z["dd_status"]
                used = np.array([str(s).startswith("used") for s in st], bool)
                td = np.asarray(z["tri_doodad"], np.int64)
                ok = (td >= 0) & (td < len(used))
                ok[ok] = used[td[ok]]
                T = T[ok]
            Vs.append(V)
            Ts.append(T + off)
            off += len(V)
            self.files.append("%s:%d" % (os.path.basename(p), len(T)))
        if not Vs:
            raise IOError("no collision mesh found (%s, %s)" % (wmo, dd))
        self.V = np.concatenate(Vs)
        self.T = np.concatenate(Ts)
        P0, P1, P2 = self.V[self.T[:, 0]], self.V[self.T[:, 1]], self.V[self.T[:, 2]]
        tb = np.stack([np.minimum(np.minimum(P0[:, 0], P1[:, 0]), P2[:, 0]),
                       np.maximum(np.maximum(P0[:, 0], P1[:, 0]), P2[:, 0]),
                       np.minimum(np.minimum(P0[:, 1], P1[:, 1]), P2[:, 1]),
                       np.maximum(np.maximum(P0[:, 1], P1[:, 1]), P2[:, 1])], 1)
        self.tmaxz = np.maximum(np.maximum(P0[:, 2], P1[:, 2]), P2[:, 2])
        x0, x1, y0, y1 = bbox
        self.x0, self.y0, self.h = float(x0), float(y0), float(h)
        self.ni = int(math.ceil((x1 - x0) / h))
        self.nj = int(math.ceil((y1 - y0) / h))
        # triangles entirely outside the box are left out (the box is the walk grid's)
        keep = (tb[:, 0] <= x1) & (tb[:, 1] >= x0) & (tb[:, 2] <= y1) & (tb[:, 3] >= y0)
        tb = np.where(keep[:, None], tb, np.array([[x0 - 10, x0 - 10, y0 - 10, y0 - 10]]))
        cnt = _count(tb, self.x0, self.y0, self.h, self.ni, self.nj)
        self.start = np.cumsum(cnt)
        self.ids = np.empty(int(self.start[-1]), np.int64)
        _fill(tb, self.x0, self.y0, self.h, self.ni, self.nj, self.start, self.ids)
        self.ntri = len(self.T)
        self.secs = time.time() - t0

    def blocked(self, P, Q, za=None, zb=None, low=-1.0, want_tri=False):
        P = np.ascontiguousarray(P, np.float64).reshape(-1, 3)
        Q = np.ascontiguousarray(Q, np.float64).reshape(-1, 3)
        n = len(P)
        ZA = np.zeros(n) if za is None else np.ascontiguousarray(np.broadcast_to(za, (n,)), np.float64)
        ZB = np.zeros(n) if zb is None else np.ascontiguousarray(np.broadcast_to(zb, (n,)), np.float64)
        LOW = np.ascontiguousarray(np.broadcast_to(np.float64(low), (n,)), np.float64)
        out = np.zeros(n, np.bool_)
        ht = np.full(n, -1, np.int64)
        if n:
            _query(P, Q, ZA, ZB, LOW, self.V, self.T, self.tmaxz, self.x0, self.y0, self.h, self.ni, self.nj,
                   self.start, self.ids, out, ht)
        return (out, ht) if want_tri else out


_INDEX = [None]


def get_index():
    if _INDEX[0] is None:
        _INDEX[0] = CollisionIndex()
        sys.stderr.write("collide: %s, %d triangles, index %.1f s\n"
                         % (" + ".join(_INDEX[0].files), _INDEX[0].ntri, _INDEX[0].secs))
    return _INDEX[0]


def selftest():
    """a wall (two triangles) between x 0 and the segment ends"""
    import tempfile
    d = tempfile.mkdtemp()
    p = os.path.join(d, "w.npz")
    V = np.array([[0, -2, 0], [0, 2, 0], [0, 2, 3], [0, -2, 3], [2, -2, 0], [2, 2, 0], [2, 2, 1.0], [2, -2, 1.0]],
                 np.float32)
    T = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]], np.int32)
    np.savez(p, vertices=V, triangles=T)
    ci = CollisionIndex(p, None, 2.0, (-10.0, 10.0, -10.0, 10.0))
    P = np.array([[-1, 0, 1.2], [-1, 0, 3.5], [1, 0, 1.2], [1, 0, 0.5]])
    Q = np.array([[1, 0, 1.2], [1, 0, 3.5], [3, 0, 1.2], [3, 0, 0.5]])
    r = ci.blocked(P, Q)
    ok1 = list(r) == [True, False, False, True]
    # the low part (top 1.0) is ignored with low 1.3 over a floor at 0
    r2 = ci.blocked(P[3:], Q[3:], za=0.0, zb=0.0, low=1.3)
    ok2 = list(r2) == [False]
    r3 = ci.blocked(P[:1], Q[:1], za=0.0, zb=0.0, low=1.3)
    ok3 = list(r3) == [True]
    for ok, m in ((ok1, "wall blocks at 1.2, not above its top, low wall blocks at 0.5"),
                  (ok2, "a 1.0 yd obstacle is ignored with low 1.3"), (ok3, "a 3 yd wall still blocks with low 1.3")):
        print(("  PASS " if ok else "  FAIL ") + m)
    return 0 if (ok1 and ok2 and ok3) else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    ci = get_index()
    print("triangles %d, entries %d, %.1f s" % (ci.ntri, len(ci.ids), ci.secs))
