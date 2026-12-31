#!/usr/bin/env python3
"""walkmesh.py - layered walk grid and path finder over a triangle soup.

Turns the collision mesh of Stormwind (WMO groups + ADT terrain) into a
layered height field (several floors per 2D cell), links neighbouring floors
that a walking character can step between, and finds routes with A-star.
Routes are written in the key-press walker's route format (map 1453 percent).

Commands
  grid    build the walk grid from the mesh files and cache it (walkgrid.npz)
  route   find a route from a start to a goal, write route file + .z.tsv
  where   list the floors at a map / world position
  doors   list doorways (indoor floor linked to an outdoor floor) -> doors.tsv
  --selftest   synthetic house / cellar / terrace tests

World coordinates: x north, y west, z up, yards.
Map 1453 percent: mapX = (1722.9166 - y) / 17.374999 ; mapY = (-7995.8333 - x) / 11.583333

Mesh input (.npz), keys looked up by several names:
  vertices  : 'verts' | 'vertices' | 'V'           float N x 3 (world x y z)
  triangles : 'tris' | 'triangles' | 'faces' | 'T'  int M x 3
  tri group : 'tri_group' | 'group' | 'groups' | 'tri_groups' (optional, int M)
  indoor    : 'group_indoor' | 'indoor' | 'group_is_indoor' (optional, per group)
  names     : 'group_names' | 'names' (optional, per group)
Terrain groups are appended after the collision groups; terrain without group
data is one outdoor group named 'terrain'.

Requires numpy and numba (venv: mesh3d/venv).
"""
import argparse
import ctypes
import math
import os
import sys
import time

import numpy as np
from numba import njit

HERE = os.path.dirname(os.path.abspath(__file__))
MESH3D = os.path.dirname(HERE)
OUT = os.path.join(MESH3D, "out")
ROOT = os.path.dirname(os.path.dirname(MESH3D))
CREATURES = os.path.join(ROOT, "wowhelper", "data", "cmangos_classicdb", "sw_creatures.tsv")
LOGFILE = os.path.join(OUT, "walkmesh.log")

CITY_BBOX = (-9160.0, -7990.0, -20.0, 1725.0)

# parameters (yards)
P_CELL = 0.4
P_SLOPE = 50.0      # max walkable slope, degrees
P_MERGE = 0.3       # floors closer than this merge
P_HLO = 0.3         # head zone starts this far above a floor
P_HHI = 1.9         # head zone ends here
P_STEP = 0.9        # max height step between neighbour floors
P_WALLGAP = 0.6     # preferred distance to walls
P_SKYOUT = 0.5      # an indoor-flagged group with this share of open-sky floors counts as outdoor

DI = np.array([1, 1, 0, -1, -1, -1, 0, 1], dtype=np.int64)
DJ = np.array([0, 1, 1, 1, 0, -1, -1, -1], dtype=np.int64)

_LOG_TO_FILE = True


def log(msg):
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    if _LOG_TO_FILE:
        try:
            os.makedirs(OUT, exist_ok=True)
            with open(LOGFILE, "a", encoding="ascii", errors="replace") as f:
                f.write(line + "\n")
        except OSError:
            pass


def set_low_priority():
    try:
        k = ctypes.windll.kernel32
        # Keep all pointer bits of the current-process pseudo handle on Win64.
        k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), 0x4000)
    except Exception:
        pass


def world_to_map(x, y):
    return (1722.9166 - y) / 17.374999, (-7995.8333 - x) / 11.583333


def map_to_world(mx, my):
    return -7995.8333 - my * 11.583333, 1722.9166 - mx * 17.374999


# ---------------------------------------------------------------- kernels

@njit(cache=True)
def _clip(px, py, pz, n, axis, val, keep_ge, ox, oy, oz):
    m = 0
    if n == 0:
        return 0
    for k in range(n):
        ax = px[k]
        ay = py[k]
        az = pz[k]
        k2 = k + 1
        if k2 == n:
            k2 = 0
        bx = px[k2]
        by = py[k2]
        bz = pz[k2]
        if axis == 0:
            ca = ax
            cb = bx
        else:
            ca = ay
            cb = by
        if keep_ge:
            ina = ca >= val
            inb = cb >= val
        else:
            ina = ca <= val
            inb = cb <= val
        if ina:
            ox[m] = ax
            oy[m] = ay
            oz[m] = az
            m += 1
        if ina != inb and n > 1:
            t = (val - ca) / (cb - ca)
            ox[m] = ax + (bx - ax) * t
            oy[m] = ay + (by - ay) * t
            oz[m] = az + (bz - az) * t
            m += 1
    return m


@njit(cache=True)
def _raster_count(V, T, tl, x0, y0, c, ni, nj):
    e = 1e-3
    total = 0
    for q in range(tl.shape[0]):
        t = tl[q]
        xmin = 1e30
        xmax = -1e30
        ymin = 1e30
        ymax = -1e30
        for v in range(3):
            p = T[t, v]
            if V[p, 0] < xmin:
                xmin = V[p, 0]
            if V[p, 0] > xmax:
                xmax = V[p, 0]
            if V[p, 1] < ymin:
                ymin = V[p, 1]
            if V[p, 1] > ymax:
                ymax = V[p, 1]
        i0 = int(math.floor((xmin - e - x0) / c))
        i1 = int(math.floor((xmax + e - x0) / c))
        j0 = int(math.floor((ymin - e - y0) / c))
        j1 = int(math.floor((ymax + e - y0) / c))
        if i0 < 0:
            i0 = 0
        if j0 < 0:
            j0 = 0
        if i1 > ni - 1:
            i1 = ni - 1
        if j1 > nj - 1:
            j1 = nj - 1
        if i0 > i1 or j0 > j1:
            continue
        total += (i1 - i0 + 1) * (j1 - j0 + 1)
    return total


@njit(cache=True)
def _raster_fill(V, T, tl, walk, grp, x0, y0, c, ni, nj,
                 wcell, wz, wg, ocell, olo, ohi):
    e = 1e-3
    px = np.empty(16)
    py = np.empty(16)
    pz = np.empty(16)
    ax_ = np.empty(16)
    ay_ = np.empty(16)
    az_ = np.empty(16)
    bx_ = np.empty(16)
    by_ = np.empty(16)
    bz_ = np.empty(16)
    cx_ = np.empty(16)
    cy_ = np.empty(16)
    cz_ = np.empty(16)
    dx_ = np.empty(16)
    dy_ = np.empty(16)
    dz_ = np.empty(16)
    nw = 0
    no = 0
    for q in range(tl.shape[0]):
        t = tl[q]
        for v in range(3):
            p = T[t, v]
            px[v] = V[p, 0]
            py[v] = V[p, 1]
            pz[v] = V[p, 2]
        ux = px[1] - px[0]
        uy = py[1] - py[0]
        uz = pz[1] - pz[0]
        vx = px[2] - px[0]
        vy = py[2] - py[0]
        vz = pz[2] - pz[0]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        dpl = nx * px[0] + ny * py[0] + nz * pz[0]
        isw = walk[t] != 0
        xmin = min(px[0], min(px[1], px[2]))
        xmax = max(px[0], max(px[1], px[2]))
        i0 = int(math.floor((xmin - e - x0) / c))
        i1 = int(math.floor((xmax + e - x0) / c))
        if i0 < 0:
            i0 = 0
        if i1 > ni - 1:
            i1 = ni - 1
        for i in range(i0, i1 + 1):
            xa = x0 + i * c - e
            xb = x0 + (i + 1) * c + e
            n1 = _clip(px, py, pz, 3, 0, xa, True, ax_, ay_, az_)
            n1 = _clip(ax_, ay_, az_, n1, 0, xb, False, bx_, by_, bz_)
            if n1 == 0:
                continue
            ymin = 1e30
            ymax = -1e30
            for k in range(n1):
                if by_[k] < ymin:
                    ymin = by_[k]
                if by_[k] > ymax:
                    ymax = by_[k]
            j0 = int(math.floor((ymin - e - y0) / c))
            j1 = int(math.floor((ymax + e - y0) / c))
            if j0 < 0:
                j0 = 0
            if j1 > nj - 1:
                j1 = nj - 1
            for j in range(j0, j1 + 1):
                ya = y0 + j * c - e
                yb = y0 + (j + 1) * c + e
                n2 = _clip(bx_, by_, bz_, n1, 1, ya, True, cx_, cy_, cz_)
                n2 = _clip(cx_, cy_, cz_, n2, 1, yb, False, dx_, dy_, dz_)
                if n2 == 0:
                    continue
                zlo = 1e30
                zhi = -1e30
                for k in range(n2):
                    if dz_[k] < zlo:
                        zlo = dz_[k]
                    if dz_[k] > zhi:
                        zhi = dz_[k]
                cell = i * nj + j
                if isw:
                    ccx = x0 + (i + 0.5) * c
                    ccy = y0 + (j + 0.5) * c
                    zc = (dpl - nx * ccx - ny * ccy) / nz
                    if zc < zlo:
                        zc = zlo
                    if zc > zhi:
                        zc = zhi
                    wcell[nw] = cell
                    wz[nw] = zc
                    wg[nw] = grp[t]
                    nw += 1
                else:
                    ocell[no] = cell
                    olo[no] = zlo
                    ohi[no] = zhi
                    no += 1
    return nw, no


@njit(cache=True)
def _cells(ni, nj, wcell, wz, wg, nw, ocell, olo, ohi, no,
           merge, hlo, hhi, gi0, gj0, gnj,
           out_cell, out_z, out_g, out_f):
    ncell = ni * nj
    ws = np.zeros(ncell + 1, np.int64)
    for k in range(nw):
        ws[wcell[k] + 1] += 1
    for k in range(ncell):
        ws[k + 1] += ws[k]
    os_ = np.zeros(ncell + 1, np.int64)
    for k in range(no):
        os_[ocell[k] + 1] += 1
    for k in range(ncell):
        os_[k + 1] += os_[k]
    wpos = ws[:-1].copy()
    word = np.empty(nw, np.int64)
    for k in range(nw):
        cc = wcell[k]
        word[wpos[cc]] = k
        wpos[cc] += 1
    opos = os_[:-1].copy()
    oord = np.empty(no, np.int64)
    for k in range(no):
        cc = ocell[k]
        oord[opos[cc]] = k
        opos[cc] += 1
    maxw = 1
    for cc in range(ncell):
        d = ws[cc + 1] - ws[cc]
        if d > maxw:
            maxw = d
    tz = np.empty(maxw)
    tg = np.empty(maxw, np.int64)
    fz = np.empty(maxw)
    fg = np.empty(maxw, np.int64)
    m = 0
    for cc in range(ncell):
        a = ws[cc]
        b = ws[cc + 1]
        if a == b:
            continue
        n = b - a
        for k in range(n):
            tz[k] = wz[word[a + k]]
            tg[k] = wg[word[a + k]]
        # insertion sort by z
        for k in range(1, n):
            zk = tz[k]
            gk = tg[k]
            q = k - 1
            while q >= 0 and tz[q] > zk:
                tz[q + 1] = tz[q]
                tg[q + 1] = tg[q]
                q -= 1
            tz[q + 1] = zk
            tg[q + 1] = gk
        nf = 0
        for k in range(n):
            if nf > 0 and tz[k] - tz[k - 1] < merge:
                fz[nf - 1] = tz[k]
                fg[nf - 1] = tg[k]
            else:
                fz[nf] = tz[k]
                fg[nf] = tg[k]
                nf += 1
        oa = os_[cc]
        ob = os_[cc + 1]
        gi = gi0 + cc // nj
        gj = gj0 + cc % nj
        for f in range(nf):
            z = fz[f]
            blocked = False
            sky = True
            for f2 in range(f + 1, nf):
                if fz[f2] > z + hlo:
                    sky = False
                    if fz[f2] < z + hhi:
                        blocked = True
            for k in range(oa, ob):
                o = oord[k]
                if ohi[o] > z + hlo:
                    sky = False
                    if olo[o] < z + hhi:
                        blocked = True
            flag = 0
            if not blocked:
                flag |= 1
            if sky:
                flag |= 2
            out_cell[m] = gi * gnj + gj
            out_z[m] = z
            out_g[m] = fg[f]
            out_f[m] = flag
            m += 1
    return m


@njit(cache=True)
def _tile_entries(ti0, ti1, tj0, tj1, ntj, total):
    tid = np.empty(total, np.int64)
    tri = np.empty(total, np.int64)
    m = 0
    for t in range(ti0.shape[0]):
        for a in range(ti0[t], ti1[t] + 1):
            for b in range(tj0[t], tj1[t] + 1):
                tid[m] = a * ntj + b
                tri[m] = t
                m += 1
    return tid, tri


@njit(cache=True)
def _find(cs, fz, ff, cell, z, tol):
    best = -1
    bd = 0.0
    for k in range(cs[cell], cs[cell + 1]):
        if ff[k] & 1:
            d = abs(fz[k] - z)
            if d <= tol and (best < 0 or d < bd):
                best = k
                bd = d
    return best


@njit(cache=True)
def _links(ni, nj, cs, fz, ff, step, mask):
    for i in range(ni):
        for j in range(nj):
            cell = i * nj + j
            for k in range(cs[cell], cs[cell + 1]):
                if not (ff[k] & 1):
                    continue
                z = fz[k]
                m = 0
                for d in range(8):
                    ii = i + DI[d]
                    jj = j + DJ[d]
                    if ii < 0 or jj < 0 or ii >= ni or jj >= nj:
                        continue
                    nb = _find(cs, fz, ff, ii * nj + jj, z, step)
                    if nb < 0:
                        continue
                    if d & 1:
                        z2 = fz[nb]
                        o1 = _find(cs, fz, ff, ii * nj + j, z, step)
                        if o1 < 0 or abs(fz[o1] - z2) > step:
                            continue
                        o2 = _find(cs, fz, ff, i * nj + jj, z, step)
                        if o2 < 0 or abs(fz[o2] - z2) > step:
                            continue
                    m |= 1 << d
                mask[k] = m


@njit(cache=True)
def _fcell(cs, n):
    out = np.empty(n, np.int64)
    for c in range(cs.shape[0] - 1):
        for k in range(cs[c], cs[c + 1]):
            out[k] = c
    return out


@njit(cache=True)
def _neighbor(cs, fz, ff, mask, fcell, nj, k, d, step):
    if not ((mask[k] >> d) & 1):
        return -1
    c = fcell[k]
    i = c // nj
    j = c % nj
    return _find(cs, fz, ff, (i + DI[d]) * nj + (j + DJ[d]), fz[k], step)


@njit(cache=True)
def _clearance(cs, fz, ff, mask, fcell, nj, step, maxc):
    n = fz.shape[0]
    clr = np.zeros(n, np.uint8)
    for k in range(n):
        if (ff[k] & 1) and mask[k] == 255:
            clr[k] = maxc
    for it in range(maxc):
        new = clr.copy()
        for k in range(n):
            if clr[k] == 0:
                continue
            best = maxc
            for d in range(8):
                nb = _neighbor(cs, fz, ff, mask, fcell, nj, k, d, step)
                if nb >= 0:
                    v = clr[nb] + 1
                    if v < best:
                        best = v
            if best < new[k]:
                new[k] = best
        clr = new
    return clr


@njit(cache=True)
def _heap_push(hk, hv, size, key, val):
    i = size
    hk[i] = key
    hv[i] = val
    while i > 0:
        p = (i - 1) >> 1
        if hk[p] <= hk[i]:
            break
        tk = hk[p]
        tv = hv[p]
        hk[p] = hk[i]
        hv[p] = hv[i]
        hk[i] = tk
        hv[i] = tv
        i = p
    return size + 1


@njit(cache=True)
def _heap_pop(hk, hv, size):
    key = hk[0]
    val = hv[0]
    size -= 1
    hk[0] = hk[size]
    hv[0] = hv[size]
    i = 0
    while True:
        l = 2 * i + 1
        r = l + 1
        s = i
        if l < size and hk[l] < hk[s]:
            s = l
        if r < size and hk[r] < hk[s]:
            s = r
        if s == i:
            break
        tk = hk[s]
        tv = hv[s]
        hk[s] = hk[i]
        hv[s] = hv[i]
        hk[i] = tk
        hv[i] = tv
        i = s
    return key, val, size


@njit(cache=True)
def _astar(cs, fz, ff, mask, clr, fcell, nj, x0, y0, c, step, pen,
           start, goal_nodes, goal_extra, gx, gy, hr):
    n = fz.shape[0]
    sink = n
    if start < 0 or start >= n or goal_nodes.shape[0] != goal_extra.shape[0]:
        return np.empty(0, np.int64), 0, np.inf
    # Repeated short searches often touch only a few hundred floors. Keep
    # their status in a fresh byte per floor; write scores and predecessors
    # only on discovery. No buffer or route survives a change of grid.
    seen, closed, goal = 1, 2, 4
    state = np.zeros(n, np.uint8)
    g = np.empty(n + 1)
    par = np.empty(n + 1, np.int64)
    state[start] = seen
    par[start] = -1
    g[sink] = np.inf
    par[sink] = -1
    for q in range(goal_nodes.shape[0]):
        target = goal_nodes[q]
        if target < 0 or target >= n:
            return np.empty(0, np.int64), 0, np.inf
        state[target] |= goal
    cap = 1 << 16
    hk = np.empty(cap)
    hv = np.empty(cap, np.int64)
    size = 0
    g[start] = 0.0
    size = _heap_push(hk, hv, size, 0.0, start)
    diag = c * math.sqrt(2.0)
    expanded = 0
    while size > 0:
        key, u, size = _heap_pop(hk, hv, size)
        if u == sink:
            break
        if state[u] & closed:
            continue
        state[u] |= closed
        expanded += 1
        if state[u] & goal:
            ex = 0.0
            for q in range(goal_nodes.shape[0]):
                if goal_nodes[q] == u:
                    ex = goal_extra[q]
            ng = g[u] + ex
            if ng < g[sink]:
                g[sink] = ng
                par[sink] = u
                if size + 1 >= cap:
                    cap *= 2
                    hk2 = np.empty(cap)
                    hv2 = np.empty(cap, np.int64)
                    hk2[:size] = hk[:size]
                    hv2[:size] = hv[:size]
                    hk = hk2
                    hv = hv2
                size = _heap_push(hk, hv, size, ng, sink)
        cu = fcell[u]
        iu = cu // nj
        ju = cu % nj
        for d in range(8):
            if not ((mask[u] >> d) & 1):
                continue
            ii = iu + DI[d]
            jj = ju + DJ[d]
            v = _find(cs, fz, ff, ii * nj + jj, fz[u], step)
            if v < 0 or state[v] & closed:
                continue
            dl = diag if (d & 1) else c
            dz = fz[v] - fz[u]
            cost = math.sqrt(dl * dl + dz * dz) * (1.0 + pen[clr[v]])
            ng = g[u] + cost
            if ng < (g[v] if state[v] & seen else np.inf):
                g[v] = ng
                par[v] = u
                state[v] |= seen
                vx = x0 + (ii + 0.5) * c
                vy = y0 + (jj + 0.5) * c
                h = math.sqrt((vx - gx) ** 2 + (vy - gy) ** 2) - hr
                if h < 0.0:
                    h = 0.0
                if size + 1 >= cap:
                    cap *= 2
                    hk2 = np.empty(cap)
                    hv2 = np.empty(cap, np.int64)
                    hk2[:size] = hk[:size]
                    hv2[:size] = hv[:size]
                    hk = hk2
                    hv = hv2
                size = _heap_push(hk, hv, size, ng + h, v)
    if par[sink] < 0:
        return np.empty(0, np.int64), expanded, np.inf
    cnt = 0
    u = par[sink]
    while u >= 0:
        cnt += 1
        u = par[u]
    path = np.empty(cnt, np.int64)
    u = par[sink]
    k = cnt - 1
    while u >= 0:
        path[k] = u
        k -= 1
        u = par[u]
    return path, expanded, g[sink]


@njit(cache=True)
def _los(cs, fz, ff, mask, clr, fcell, nj, x0, y0, c, step, a, b, minclr,
         rec, sx, sy, sz, sn, off):
    ca = fcell[a]
    cb = fcell[b]
    ia = ca // nj
    ja = ca % nj
    ib = cb // nj
    jb = cb % nj
    xa = x0 + (ia + 0.5) * c
    ya = y0 + (ja + 0.5) * c
    xb = x0 + (ib + 0.5) * c
    yb = y0 + (jb + 0.5) * c
    L = math.sqrt((xb - xa) ** 2 + (yb - ya) ** 2)
    ns = int(math.ceil(L / (0.2 * c)))
    if ns < 1:
        ns = 1
    cur = a
    ci = ia
    cj = ja
    m = off
    if rec:
        sx[m] = xa
        sy[m] = ya
        sz[m] = fz[a]
        sn[m] = a
        m += 1
    for s in range(1, ns + 1):
        t = s / ns
        x = xa + (xb - xa) * t
        y = ya + (yb - ya) * t
        ii = int(math.floor((x - x0) / c))
        jj = int(math.floor((y - y0) / c))
        if ii != ci or jj != cj:
            di = ii - ci
            dj = jj - cj
            if di < -1 or di > 1 or dj < -1 or dj > 1:
                return -1
            d = -1
            for q in range(8):
                if DI[q] == di and DJ[q] == dj:
                    d = q
            if d < 0 or not ((mask[cur] >> d) & 1):
                return -1
            nb = _find(cs, fz, ff, ii * nj + jj, fz[cur], step)
            if nb < 0 or clr[nb] < minclr:
                return -1
            cur = nb
            ci = ii
            cj = jj
        if rec:
            sx[m] = x
            sy[m] = y
            sz[m] = fz[cur]
            sn[m] = cur
            m += 1
    if cur != b:
        return -1
    return m


@njit(cache=True)
def _simplify(path, cs, fz, ff, mask, clr, fcell, nj, x0, y0, c, step, look):
    n = path.shape[0]
    keep = np.empty(n, np.int64)
    nk = 0
    keep[nk] = 0
    nk += 1
    dummy = np.empty(1)
    dummyn = np.empty(1, np.int64)
    a = 0
    while a < n - 1:
        best = a + 1
        minc = clr[path[a]]
        if clr[path[a + 1]] < minc:
            minc = clr[path[a + 1]]
        b = a + 2
        while b < n and b - a <= look:
            if clr[path[b]] < minc:
                minc = clr[path[b]]
            r = _los(cs, fz, ff, mask, clr, fcell, nj, x0, y0, c, step,
                     path[a], path[b], minc, False, dummy, dummy, dummy, dummyn, 0)
            if r < 0:
                break
            best = b
            b += 1
        keep[nk] = best
        nk += 1
        a = best
    return keep[:nk]


@njit(cache=True)
def _door_cells(cs, fz, ff, mask, fcell, fg, gin, nj, step):
    n = fz.shape[0]
    cnt = 0
    out_k = np.empty(1024, np.int64)
    out_d = np.empty(1024, np.int64)
    for k in range(n):
        if not (ff[k] & 1) or gin[fg[k]] == 0:
            continue
        for d in range(8):
            nb = _neighbor(cs, fz, ff, mask, fcell, nj, k, d, step)
            if nb < 0 or gin[fg[nb]] != 0:
                continue
            if cnt >= out_k.shape[0]:
                ok2 = np.empty(cnt * 2, np.int64)
                od2 = np.empty(cnt * 2, np.int64)
                ok2[:cnt] = out_k[:cnt]
                od2[:cnt] = out_d[:cnt]
                out_k = ok2
                out_d = od2
            out_k[cnt] = k
            out_d[cnt] = d
            cnt += 1
    return out_k[:cnt], out_d[:cnt]


# ---------------------------------------------------------------- mesh io

def _pick(z, names):
    for n in names:
        if n in z.files:
            return z[n]
    return None


def load_mesh_file(path, default_name, default_indoor):
    z = np.load(path, allow_pickle=True)
    V = _pick(z, ("verts", "vertices", "V"))
    T = _pick(z, ("tris", "triangles", "faces", "T"))
    if V is None or T is None:
        raise SystemExit("%s: no vertex / triangle arrays (keys: %s)" % (path, z.files))
    V = np.asarray(V, np.float32).reshape(-1, 3)
    T = np.asarray(T, np.int64).reshape(-1, 3)
    G = _pick(z, ("tri_group", "group", "groups", "tri_groups"))
    G = np.zeros(len(T), np.int64) if G is None else np.asarray(G, np.int64).reshape(-1)
    ng = int(G.max()) + 1 if len(G) else 1
    ind = _pick(z, ("group_indoor", "indoor", "group_is_indoor"))
    if ind is None:
        ind = np.full(ng, 1 if default_indoor else 0, np.uint8)
    ind = np.asarray(ind).astype(np.uint8).reshape(-1)
    names = _pick(z, ("group_names", "names"))
    if names is None:
        names = [default_name if ng == 1 else "%s_%d" % (default_name, i) for i in range(ng)]
    names = [str(s) for s in list(names)]
    ng = max(ng, len(ind), len(names))
    if len(ind) < ng:
        ind = np.concatenate([ind, np.zeros(ng - len(ind), np.uint8)])
    while len(names) < ng:
        names.append("%s_%d" % (default_name, len(names)))
    return V, T, G, ind, names


def load_meshes(paths):
    """paths: list of (path, default_name, default_indoor). Missing files are skipped."""
    Vs, Ts, Gs, ins, nms = [], [], [], [], []
    voff = 0
    goff = 0
    for p, dn, di in paths:
        if not p or not os.path.exists(p):
            log("mesh file not found, skipped: %s" % p)
            continue
        V, T, G, ind, names = load_mesh_file(p, dn, di)
        log("mesh %s: %d vertices, %d triangles, %d groups (%d indoor)"
            % (p, len(V), len(T), len(names), int(ind.sum())))
        Vs.append(V)
        Ts.append(T + voff)
        Gs.append(G + goff)
        ins.append(ind)
        nms.extend(names)
        voff += len(V)
        goff += len(names)
    if not Vs:
        raise SystemExit("no mesh files could be read")
    return (np.concatenate(Vs), np.concatenate(Ts), np.concatenate(Gs),
            np.concatenate(ins), nms)


# ---------------------------------------------------------------- grid

def build_grid(V, T, G, gindoor, gnames, bbox=CITY_BBOX, cell=P_CELL, tile=256,
               slope=P_SLOPE, quiet=False):
    t0 = time.time()
    x0, x1, y0, y1 = [float(v) for v in bbox]
    c = float(cell)
    nci = int(math.ceil((x1 - x0) / c))
    ncj = int(math.ceil((y1 - y0) / c))
    V = np.ascontiguousarray(V, np.float64)
    T = np.ascontiguousarray(T, np.int64)
    G = np.ascontiguousarray(G, np.int64)
    p0 = V[T[:, 0]]
    p1 = V[T[:, 1]]
    p2 = V[T[:, 2]]
    nrm = np.cross(p1 - p0, p2 - p0)
    ln = np.linalg.norm(nrm, axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        cosz = np.where(ln > 1e-9, nrm[:, 2] / np.maximum(ln, 1e-12), 0.0)
    walk = (cosz >= math.cos(math.radians(slope))).astype(np.uint8)
    e = 1e-3
    xmin = np.minimum(np.minimum(p0[:, 0], p1[:, 0]), p2[:, 0])
    xmax = np.maximum(np.maximum(p0[:, 0], p1[:, 0]), p2[:, 0])
    ymin = np.minimum(np.minimum(p0[:, 1], p1[:, 1]), p2[:, 1])
    ymax = np.maximum(np.maximum(p0[:, 1], p1[:, 1]), p2[:, 1])
    del p0, p1, p2, nrm, ln, cosz
    inside = (xmax >= x0) & (xmin <= x1) & (ymax >= y0) & (ymin <= y1)
    idx = np.nonzero(inside)[0]
    ci0 = np.clip(np.floor((xmin[idx] - e - x0) / c), 0, nci - 1).astype(np.int64)
    ci1 = np.clip(np.floor((xmax[idx] + e - x0) / c), 0, nci - 1).astype(np.int64)
    cj0 = np.clip(np.floor((ymin[idx] - e - y0) / c), 0, ncj - 1).astype(np.int64)
    cj1 = np.clip(np.floor((ymax[idx] + e - y0) / c), 0, ncj - 1).astype(np.int64)
    nti = (nci + tile - 1) // tile
    ntj = (ncj + tile - 1) // tile
    ti0 = ci0 // tile
    ti1 = ci1 // tile
    tj0 = cj0 // tile
    tj1 = cj1 // tile
    total = int(((ti1 - ti0 + 1) * (tj1 - tj0 + 1)).sum())
    tid, tri = _tile_entries(ti0, ti1, tj0, tj1, ntj, total)
    tri = idx[tri]
    order = np.argsort(tid, kind="stable")
    tid = tid[order]
    tri = tri[order]
    starts = np.searchsorted(tid, np.arange(nti * ntj + 1))
    if not quiet:
        log("grid: bbox x %.1f..%.1f y %.1f..%.1f cell %.2f -> %d x %d cells, %d tiles, "
            "%d triangles in box (%d walkable)" % (x0, x1, y0, y1, c, nci, ncj, nti * ntj,
                                                    len(idx), int(walk[idx].sum())))
    parts_c, parts_z, parts_g, parts_f = [], [], [], []
    done = 0
    for ti in range(nti):
        for tj in range(ntj):
            k = ti * ntj + tj
            tl = tri[starts[k]:starts[k + 1]]
            done += 1
            if len(tl) == 0:
                continue
            gi0 = ti * tile
            gj0 = tj * tile
            ni = min(tile, nci - gi0)
            nj = min(tile, ncj - gj0)
            tx0 = x0 + gi0 * c
            ty0 = y0 + gj0 * c
            cap = _raster_count(V, T, tl, tx0, ty0, c, ni, nj)
            wcell = np.empty(cap, np.int64)
            wz = np.empty(cap, np.float64)
            wg = np.empty(cap, np.int64)
            ocell = np.empty(cap, np.int64)
            olo = np.empty(cap, np.float64)
            ohi = np.empty(cap, np.float64)
            nw, no = _raster_fill(V, T, tl, walk, G, tx0, ty0, c, ni, nj,
                                  wcell, wz, wg, ocell, olo, ohi)
            oc = np.empty(max(nw, 1), np.int64)
            oz = np.empty(max(nw, 1), np.float64)
            og = np.empty(max(nw, 1), np.int64)
            of = np.empty(max(nw, 1), np.uint8)
            m = _cells(ni, nj, wcell, wz, wg, nw, ocell, olo, ohi, no,
                       P_MERGE, P_HLO, P_HHI, gi0, gj0, ncj, oc, oz, og, of)
            del wcell, wz, wg, ocell, olo, ohi
            parts_c.append(oc[:m].copy())
            parts_z.append(oz[:m].astype(np.float32))
            parts_g.append(og[:m].astype(np.int32))
            parts_f.append(of[:m].copy())
            if not quiet and (done % 10 == 0):
                log("grid: tile %d/%d, %d triangles, %d spans -> %d floors"
                    % (done, nti * ntj, len(tl), nw + no, m))
    if parts_c:
        fc = np.concatenate(parts_c)
        fz = np.concatenate(parts_z)
        fg = np.concatenate(parts_g)
        ff = np.concatenate(parts_f)
    else:
        fc = np.zeros(0, np.int64)
        fz = np.zeros(0, np.float32)
        fg = np.zeros(0, np.int32)
        ff = np.zeros(0, np.uint8)
    del parts_c, parts_z, parts_g, parts_f
    order = np.argsort(fc, kind="stable")
    fc = fc[order]
    fz = fz[order]
    fg = fg[order]
    ff = ff[order]
    del order
    ncell = nci * ncj
    cnt = np.bincount(fc, minlength=ncell)
    cs = np.zeros(ncell + 1, np.int64)
    np.cumsum(cnt, out=cs[1:])
    del cnt, fc
    if not quiet:
        log("grid: %d floors (%d standable); linking" % (len(fz), int((ff & 1).sum())))
    fz64 = fz.astype(np.float64)
    mask = np.zeros(len(fz), np.uint8)
    _links(nci, ncj, cs, fz64, ff, P_STEP, mask)
    fcell = _fcell(cs, len(fz))
    maxc = 3
    clr = _clearance(cs, fz64, ff, mask, fcell, ncj, P_STEP, maxc)
    if not quiet:
        log("grid: links done, %d linked floors, %.1f s" % (int((mask != 0).sum()), time.time() - t0))
    return dict(bbox=np.array([x0, x1, y0, y1]), cell=np.float64(c),
                nci=np.int64(nci), ncj=np.int64(ncj), cs=cs, fz=fz, fg=fg, ff=ff,
                mask=mask, clr=clr, group_indoor=np.asarray(gindoor, np.uint8),
                group_names=np.array(gnames, dtype=object))


def save_grid(grid, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    g = dict(grid)
    g["group_names"] = np.array([str(s) for s in grid["group_names"]], dtype="U")
    np.savez(path, **g)


class Grid(object):
    def __init__(self, d):
        self.x0, self.x1, self.y0, self.y1 = [float(v) for v in d["bbox"]]
        self.c = float(d["cell"])
        self.nci = int(d["nci"])
        self.ncj = int(d["ncj"])
        self.cs = np.asarray(d["cs"], np.int64)
        self.fz32 = np.asarray(d["fz"], np.float32)
        self.fz = self.fz32.astype(np.float64)
        self.fg = np.asarray(d["fg"], np.int64)
        self.ff = np.asarray(d["ff"], np.uint8)
        self.mask = np.asarray(d["mask"], np.uint8)
        self.clr = np.asarray(d["clr"], np.uint8)
        self.gin_flag = np.asarray(d["group_indoor"], np.uint8)
        self.gnames = [str(s) for s in d["group_names"]]
        # The Stormwind WMO flags many street groups as indoor (0x2000). A group
        # counts as indoor only when it is flagged indoor AND less than
        # P_SKYOUT of its standable floors have open sky above them.
        ng = len(self.gin_flag)
        st = (self.ff & 1) > 0
        gi = np.clip(self.fg, 0, max(0, ng - 1))
        tot = np.bincount(gi[st], minlength=ng).astype(np.float64)
        sky = np.bincount(gi[st & ((self.ff & 2) > 0)], minlength=ng).astype(np.float64)
        self.gsky = sky / np.maximum(tot, 1.0)
        self.gin = (self.gin_flag.astype(bool) & (self.gsky < P_SKYOUT)).astype(np.uint8)
        self.fcell = _fcell(self.cs, len(self.fz))
        k = np.arange(4, dtype=np.float64)
        self.pen = np.maximum(0.0, 2.0 * (1.0 - k * self.c / P_WALLGAP))

    @staticmethod
    def load(path):
        return Grid(np.load(path, allow_pickle=False))

    def cell_of(self, x, y):
        i = int(math.floor((x - self.x0) / self.c))
        j = int(math.floor((y - self.y0) / self.c))
        return i, j

    def center(self, node):
        cc = int(self.fcell[node])
        i, j = divmod(cc, self.ncj)
        return self.x0 + (i + 0.5) * self.c, self.y0 + (j + 0.5) * self.c

    def floors(self, i, j):
        if i < 0 or j < 0 or i >= self.nci or j >= self.ncj:
            return range(0)
        cc = i * self.ncj + j
        return range(int(self.cs[cc]), int(self.cs[cc + 1]))

    def gname(self, node):
        g = int(self.fg[node])
        return self.gnames[g] if 0 <= g < len(self.gnames) else "g%d" % g

    def indoor(self, node):
        g = int(self.fg[node])
        return int(self.gin[g]) if 0 <= g < len(self.gin) else 0


# ---------------------------------------------------------------- start / goal

def pick_start(gr, x, y, z=None, search=2.0):
    """Returns (node, how) or (None, reason)."""
    i0, j0 = gr.cell_of(x, y)
    rr = int(math.ceil(search / gr.c))
    best = None
    for r in range(0, rr + 1):
        cand = []
        for di in range(-r, r + 1):
            for dj in range(-r, r + 1):
                if max(abs(di), abs(dj)) != r:
                    continue
                for k in gr.floors(i0 + di, j0 + dj):
                    if gr.ff[k] & 1:
                        cand.append(k)
        if not cand:
            continue
        if z is not None:
            k = min(cand, key=lambda q: abs(gr.fz[q] - z))
            best = (k, "floor nearest to z %.2f (%.2f)" % (z, gr.fz[k]))
        else:
            sky = [q for q in cand if gr.ff[q] & 2]
            if sky:
                k = min(sky, key=lambda q: gr.fz[q])
                best = (k, "floor with open sky above (z %.2f)" % gr.fz[k])
            else:
                k = min(cand, key=lambda q: gr.fz[q])
                best = (k, "lowest standable floor, no open sky here (z %.2f)" % gr.fz[k])
        if r > 0:
            best = (best[0], best[1] + ", %.1f yd from the given point" % (r * gr.c))
        break
    if best is None:
        return None, "no standable floor within %.1f yd" % search
    return best


def goal_nodes(gr, gx, gy, gz, facing=None, r2d=3.0, rz=1.5):
    i0, j0 = gr.cell_of(gx, gy)
    rr = int(math.ceil(r2d / gr.c)) + 1
    nodes, extra = [], []
    for di in range(-rr, rr + 1):
        for dj in range(-rr, rr + 1):
            for k in gr.floors(i0 + di, j0 + dj):
                if not (gr.ff[k] & 1):
                    continue
                cx, cy = gr.center(k)
                d = math.hypot(cx - gx, cy - gy)
                if d > r2d or abs(gr.fz[k] - gz) > rz:
                    continue
                ex = 0.3 * d
                if facing is not None and d > 1e-6:
                    cosang = ((cx - gx) * math.cos(facing) + (cy - gy) * math.sin(facing)) / d
                    ex += 1.5 * (1.0 - cosang)
                nodes.append(k)
                extra.append(ex)
    return np.array(nodes, np.int64), np.array(extra, np.float64)


def read_creatures(path=CREATURES):
    rows = []
    with open(path, encoding="utf-8") as f:
        head = f.readline().rstrip("\n").split("\t")
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) < len(head):
                continue
            rows.append(dict(zip(head, p)))
    return rows


# ---------------------------------------------------------------- route

def find_route(gr, start, gx, gy, gz, facing=None, look=400):
    gn, ge = goal_nodes(gr, gx, gy, gz, facing)
    if len(gn) == 0:
        return None, "no standable floor within 3 yd / 1.5 yd height of the goal"
    path, expanded, cost = _astar(gr.cs, gr.fz, gr.ff, gr.mask, gr.clr, gr.fcell, gr.ncj,
                                  gr.x0, gr.y0, gr.c, P_STEP, gr.pen, int(start),
                                  gn, ge, gx, gy, 3.0)
    if len(path) == 0:
        return None, "no connected route (%d nodes searched, %d goal floors)" % (expanded, len(gn))
    keep = _simplify(path, gr.cs, gr.fz, gr.ff, gr.mask, gr.clr, gr.fcell, gr.ncj,
                     gr.x0, gr.y0, gr.c, P_STEP, look)
    verts = path[keep]
    # fine samples along the simplified segments
    cap = 64
    for a, b in zip(verts[:-1], verts[1:]):
        xa, ya = gr.center(a)
        xb, yb = gr.center(b)
        cap += int(math.ceil(math.hypot(xb - xa, yb - ya) / (0.2 * gr.c))) + 2
    sx = np.empty(cap)
    sy = np.empty(cap)
    sz = np.empty(cap)
    sn = np.empty(cap, np.int64)
    corner = [0]
    m = 0
    if len(verts) == 1:
        x, y = gr.center(verts[0])
        sx[0], sy[0], sz[0], sn[0] = x, y, gr.fz[verts[0]], verts[0]
        m = 1
    for a, b in zip(verts[:-1], verts[1:]):
        minc = 0
        r = _los(gr.cs, gr.fz, gr.ff, gr.mask, gr.clr, gr.fcell, gr.ncj, gr.x0, gr.y0,
                 gr.c, P_STEP, int(a), int(b), minc, True, sx, sy, sz, sn, m)
        if r < 0:
            return None, "internal: line of sight lost on a simplified segment"
        if m > 0:
            # drop the duplicate start sample of this segment
            sx[m:r - 1] = sx[m + 1:r]
            sy[m:r - 1] = sy[m + 1:r]
            sz[m:r - 1] = sz[m + 1:r]
            sn[m:r - 1] = sn[m + 1:r]
            r -= 1
        m = r
        corner.append(m - 1)
    S = dict(x=sx[:m].copy(), y=sy[:m].copy(), z=sz[:m].copy(), n=sn[:m].copy(),
             corner=np.array(corner, np.int64), cost=cost, expanded=expanded,
             goal_count=len(gn))
    return S, None


def analyse(gr, S):
    x, y, z, n = S["x"], S["y"], S["z"], S["n"]
    m = len(x)
    d2 = np.zeros(m)
    if m > 1:
        d2[1:] = np.cumsum(np.hypot(np.diff(x), np.diff(y)))
    ind = np.array([gr.indoor(k) for k in n], np.int64)
    # slope over a +-0.5 yd window
    slope = np.zeros(m)
    hi = np.searchsorted(d2, d2 + 0.5, side="left")
    lo = np.searchsorted(d2, d2 - 0.5, side="right") - 1
    hi = np.clip(hi, 0, m - 1)
    lo = np.clip(lo, 0, m - 1)
    span = d2[hi] - d2[lo]
    ok = span > 1e-6
    slope[ok] = np.abs(z[hi][ok] - z[lo][ok]) / span[ok]
    steep = slope > 0.25
    doors = []
    for k in range(1, m):
        if ind[k] != ind[k - 1]:
            doors.append(k)
    neardoor = np.zeros(m, bool)
    for k in doors:
        neardoor |= np.abs(d2 - d2[k]) <= 2.0
    return d2, ind, slope, steep, doors, neardoor


def resample(S, d2, steep, neardoor):
    m = len(d2)
    corners = set(int(c) for c in S["corner"])
    out = [0]
    for i in range(1, m - 1):
        last = out[-1]
        d = d2[i] - d2[last]
        fine = steep[i] or neardoor[i] or steep[last]
        sp = 1.0 if fine else 2.5
        if (i in corners and d >= 0.3) or d >= sp:
            out.append(i)
    if m > 1:
        if d2[m - 1] - d2[out[-1]] < 0.3 and len(out) > 1:
            out[-1] = m - 1
        else:
            out.append(m - 1)
    return out


def route_summary(gr, S, d2, ind, steep, doors):
    x, y, z = S["x"], S["y"], S["z"]
    dz = np.diff(z)
    length = float(np.sum(np.sqrt(np.diff(x) ** 2 + np.diff(y) ** 2 + dz ** 2))) if len(z) > 1 else 0.0
    up = float(dz[dz > 0].sum()) if len(dz) else 0.0
    down = float(-dz[dz < 0].sum()) + 0.0 if len(dz) else 0.0
    # floors changed: runs of steep samples (gaps < 1 yd joined) with net |dz| >= 2
    runs = []
    k = 0
    m = len(z)
    while k < m:
        if steep[k]:
            a = k
            b = k
            while b + 1 < m:
                if steep[b + 1]:
                    b += 1
                    continue
                q = b + 1
                while q < m and not steep[q] and d2[q] - d2[b] < 1.0:
                    q += 1
                if q < m and steep[q] and d2[q] - d2[b] < 1.0:
                    b = q
                    continue
                break
            runs.append((a, b))
            k = b + 1
        else:
            k += 1
    floors = sum(1 for a, b in runs if abs(z[b] - z[a]) >= 2.0)
    dl = []
    for k in doors:
        mx, my = world_to_map(0.5 * (x[k] + x[k - 1]), 0.5 * (y[k] + y[k - 1]))
        dl.append(("in" if ind[k] else "out", mx, my, float(z[k])))
    return length, up, down, floors, dl


def _rule1_flag(fl):
    """(rule1_run 2026-11-27) the owner's rule 1 (only running) through pace.rule1_flag, the one place of the rule
    for the planners; switch RULE1_RUN=0. 'walk narrow noedge' -> 'run narrow noedge'."""
    try:
        import pace
    except ImportError:
        return fl if os.environ.get("RULE1_RUN", "1") == "0" else " ".join("run" if w == "walk" else w for w in fl.split())
    return pace.rule1_flag(fl)


def write_route(gr, S, path, header_comments):
    d2, ind, slope, steep, doors, neardoor = analyse(gr, S)
    pts = resample(S, d2, steep, neardoor)
    x, y, z, n = S["x"], S["y"], S["z"], S["n"]
    lines = ["# " + c for c in header_comments]
    lines += ["map 1453", "scale 17.7 11.8", "mmscale 21.3", "mmscale_in 23.7"]
    zrows = ["n\tmapx\tmapy\twx\twy\twz\tgroup\tindoor\tslope"]
    for q, i in enumerate(pts):
        mx, my = world_to_map(x[i], y[i])
        if q == 0:
            fl = "run"
        elif ind[i] or steep[i]:
            fl = "walk narrow noedge"
        else:
            fl = "run"
        fl = _rule1_flag(fl)
        if q == len(pts) - 1:
            fl += " stop"
        lines.append("p %.4f %.4f %s" % (mx, my, fl))
        zrows.append("%d\t%.4f\t%.4f\t%.3f\t%.3f\t%.3f\t%s\t%d\t%.3f"
                     % (q + 1, mx, my, x[i], y[i], z[i], gr.gname(n[i]), ind[i], slope[i]))
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="ascii", errors="replace", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    with open(path + ".z.tsv", "w", encoding="ascii", errors="replace", newline="\n") as f:
        f.write("\n".join(zrows) + "\n")
    length, up, down, floors, dl = route_summary(gr, S, d2, ind, steep, doors)
    ds = ", ".join("%s@%.4f,%.4f z%.1f" % d for d in dl) if dl else "none"
    summary = ("route: %d points, length %.1f yd, climb up %.1f down %.1f, floors changed %d, "
               "door portals %d: %s" % (len(pts), length, up, down, floors, len(dl), ds))
    return summary, pts


# ---------------------------------------------------------------- doors

def find_doors(gr):
    ks, ds = _door_cells(gr.cs, gr.fz, gr.ff, gr.mask, gr.fcell, gr.fg, gr.gin, gr.ncj, P_STEP)
    cells = {}
    for k, d in zip(ks.tolist(), ds.tolist()):
        v = cells.setdefault(k, [0.0, 0.0])
        # walk-in direction: from the outdoor neighbour into this indoor cell
        v[0] -= float(DI[d])
        v[1] -= float(DJ[d])
    keys = list(cells.keys())
    pos = {}
    for k in keys:
        cc = int(gr.fcell[k])
        pos[k] = divmod(cc, gr.ncj)
    bycell = {}
    for k in keys:
        bycell.setdefault(pos[k], []).append(k)
    parent = {k: k for k in keys}

    def root(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for k in keys:
        i, j = pos[k]
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for k2 in bycell.get((i + di, j + dj), []):
                    if k2 != k and gr.fg[k2] == gr.fg[k] and abs(gr.fz[k2] - gr.fz[k]) <= P_STEP:
                        ra, rb = root(k), root(k2)
                        if ra != rb:
                            parent[ra] = rb
    groups = {}
    for k in keys:
        groups.setdefault(root(k), []).append(k)
    rows = []
    for ks_ in groups.values():
        xs = [gr.center(k)[0] for k in ks_]
        ys = [gr.center(k)[1] for k in ks_]
        vx = sum(cells[k][0] for k in ks_)
        vy = sum(cells[k][1] for k in ks_)
        wx, wy = float(np.mean(xs)), float(np.mean(ys))
        mx, my = world_to_map(wx, wy)
        zz = float(np.mean([gr.fz[k] for k in ks_]))
        # project heading: 0 = E (+mapX = -worldY), 90 = S (+mapY = -worldX)
        hdg = math.degrees(math.atan2(-vx, -vy)) % 360.0
        o = math.atan2(vy, vx) % (2 * math.pi)
        rows.append(dict(mx=mx, my=my, wx=wx, wy=wy, z=zz, group=gr.gname(ks_[0]),
                         heading=hdg, o=o, cells=len(ks_)))
    rows.sort(key=lambda r: (r["group"], r["mx"], r["my"]))
    return rows


def _floor_near(gr, x, y, z, below=1.5, above=1.0):
    i, j = gr.cell_of(x, y)
    best = None
    for k in gr.floors(i, j):
        if not (gr.ff[k] & 1):
            continue
        dz = gr.fz[k] - z
        if -below <= dz <= above and (best is None or abs(dz) < abs(gr.fz[best] - z)):
            best = k
    return best


def _ceiling(V, T, x, y, z, lo=2.2, hi=25.0):
    """lowest surface of any slope between z+lo and z+hi above (x, y), or None"""
    a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    d = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
    ok = np.abs(d) > 1e-12
    a, b, c, d = a[ok], b[ok], c[ok], d[ok]
    l1 = ((b[:, 1] - c[:, 1]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (y - c[:, 1])) / d
    l2 = ((c[:, 1] - a[:, 1]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (y - c[:, 1])) / d
    l3 = 1.0 - l1 - l2
    m = (l1 >= 0) & (l2 >= 0) & (l3 >= 0)
    zz = l1[m] * a[m, 2] + l2[m] * b[m, 2] + l3[m] * c[m, 2]
    zz = zz[(zz > z + lo) & (zz < z + hi)]
    return float(zz.min()) if len(zz) else None


def find_portal_doors(gr, path, maxw=6.0, maxh=6.5, mesh=None):
    """door-sized vertical WMO portals (portals.tsv of wmo_geom.py) that stand on a
    walkable floor; walk-in side: see the rule in the loop (open-sky share of the
    floor groups 1.5 yd each side, then the lower ceiling in the collision mesh)."""
    rows = []
    if not path or not os.path.exists(path):
        return rows
    MV = MT = None
    if mesh and os.path.exists(mesh):
        z_ = np.load(mesh)
        MV = np.asarray(z_["vertices"], np.float64)
        MT = np.asarray(z_["triangles"], np.int64)
        tmin = np.minimum(np.minimum(MV[MT[:, 0], :2], MV[MT[:, 1], :2]), MV[MT[:, 2], :2])
        tmax = np.maximum(np.maximum(MV[MT[:, 0], :2], MV[MT[:, 1], :2]), MV[MT[:, 2], :2])
    with open(path, encoding="ascii", errors="replace") as f:
        hdr = f.readline().rstrip("\n").split("\t")
        for line in f:
            r = dict(zip(hdr, line.rstrip("\n").split("\t")))
            try:
                wx, wy, wz = float(r["wx"]), float(r["wy"]), float(r["wz"])
                w, h = float(r["width"]), float(r["height"])
                nx, ny, nz = float(r["nx"]), float(r["ny"]), float(r["nz"])
            except (KeyError, ValueError):
                continue
            if abs(nz) > 0.3 or w > maxw or h > maxh:
                continue
            zb = wz - h / 2.0
            k0 = _floor_near(gr, wx, wy, zb)
            if k0 is None:
                continue
            ln = math.hypot(nx, ny) or 1.0
            ux, uy = nx / ln, ny / ln
            side = []
            ceil = []
            near = None
            if MV is not None:
                near = MT[(tmin[:, 0] <= wx + 3) & (tmax[:, 0] >= wx - 3)
                          & (tmin[:, 1] <= wy + 3) & (tmax[:, 1] >= wy - 3)]
            for s in (1.0, -1.0):
                px, py = wx + s * 1.5 * ux, wy + s * 1.5 * uy
                k = _floor_near(gr, px, py, gr.fz[k0], 1.0, 1.0)
                side.append(gr.gsky[gr.fg[k]] if k is not None else 1.0)
                cz = _ceiling(MV, near, px, py, gr.fz[k0]) if near is not None and len(near) else None
                ceil.append(1e9 if cz is None else cz)
            # inside = the side whose floor group has clearly less open sky (share
            # differs by > 0.3); otherwise the side with the lower ceiling; tie ->
            # lower open-sky share. The walk-in vector points to it.
            if abs(side[0] - side[1]) > 0.3:
                s = 1.0 if side[0] < side[1] else -1.0
                how = "sky"
            elif abs(ceil[0] - ceil[1]) > 0.5:
                s = 1.0 if ceil[0] < ceil[1] else -1.0
                how = "ceiling"
            else:
                s = 1.0 if side[0] < side[1] else -1.0
                how = "sky"
            vx, vy = s * ux, s * uy
            mx, my = world_to_map(wx, wy)
            rows.append(dict(mx=mx, my=my, wx=wx, wy=wy, z=float(gr.fz[k0]),
                             group="%s|%s" % (r.get("name_a", ""), r.get("name_b", "")),
                             heading=math.degrees(math.atan2(-vx, -vy)) % 360.0,
                             o=math.atan2(vy, vx) % (2 * math.pi), cells=0,
                             source="portal_" + how))
    return rows


def write_doors(rows, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="ascii", errors="replace", newline="\n") as f:
        f.write("mapx\tmapy\tworld_z\tgroup\theading_in_deg\tfacing_in_rad\tcells\twx\twy\tsource\n")
        for r in rows:
            f.write("%.4f\t%.4f\t%.2f\t%s\t%.0f\t%.3f\t%d\t%.2f\t%.2f\t%s\n"
                    % (r["mx"], r["my"], r["z"], r["group"], r["heading"], r["o"],
                       r["cells"], r["wx"], r["wy"], r.get("source", "grid")))


# ---------------------------------------------------------------- selftest

class _MB(object):
    def __init__(self):
        self.v = []
        self.t = []
        self.g = []
        self.walls = []   # (x0,x1,y0,y1,z0,z1) solid boxes a path must not pass

    def face(self, pts, outward, g):
        b = len(self.v)
        self.v.extend(pts)
        p = np.array(pts, float)
        n = np.cross(p[1] - p[0], p[2] - p[0])
        if np.dot(n, outward) < 0:
            idx = list(range(len(pts)))[::-1]
        else:
            idx = list(range(len(pts)))
        for k in range(1, len(idx) - 1):
            self.t.append((b + idx[0], b + idx[k], b + idx[k + 1]))
            self.g.append(g)

    def box(self, x0, x1, y0, y1, z0, z1, g, wall=False):
        self.face([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], (0, 0, 1), g)
        self.face([(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)], (0, 0, -1), g)
        self.face([(x0, y0, z0), (x0, y1, z0), (x0, y1, z1), (x0, y0, z1)], (-1, 0, 0), g)
        self.face([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], (1, 0, 0), g)
        self.face([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], (0, -1, 0), g)
        self.face([(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)], (0, 1, 0), g)
        if wall:
            self.walls.append((x0, x1, y0, y1, z0, z1))

    def ramp_y(self, xa, xb, ya, yb, za, zb, zbase, g):
        """solid ramp along y: height za at ya, zb at yb, base zbase."""
        self.face([(xa, ya, za), (xb, ya, za), (xb, yb, zb), (xa, yb, zb)], (0, 0, 1), g)
        self.face([(xa, ya, zbase), (xb, ya, zbase), (xb, yb, zbase), (xa, yb, zbase)], (0, 0, -1), g)
        self.face([(xa, ya, zbase), (xa, yb, zbase), (xa, yb, zb), (xa, ya, za)], (-1, 0, 0), g)
        self.face([(xb, ya, zbase), (xb, yb, zbase), (xb, yb, zb), (xb, ya, za)], (1, 0, 0), g)
        sgn = 1.0 if yb > ya else -1.0
        if za > zbase + 1e-6:
            self.face([(xa, ya, zbase), (xb, ya, zbase), (xb, ya, za), (xa, ya, za)], (0, -sgn, 0), g)
        if zb > zbase + 1e-6:
            self.face([(xa, yb, zbase), (xb, yb, zbase), (xb, yb, zb), (xa, yb, zb)], (0, sgn, 0), g)


def build_scene():
    """Ground z 0 (outdoor); house x 0..12 y 0..10 (indoor): floor 0.2, door in the
    south wall (x 0..0.4, y 4..6), stairs x 8.5..11.4 y 2..8 up to an upper floor 3.7,
    cellar floor -4 reached by a ramp x 4..6 y 2..8 behind a partition wall
    x 3..3.4 y 0.4..7 (the door opens into a lobby x 0.4..3 left at y 7..9.6); terrace x -16..-6 y 10..20 top 3 with a ramp x -14..-10 y 20..28."""
    mb = _MB()
    G_GROUND, G_HOUSE, G_TERR = 0, 1, 2

    def ground_skip(qx, qy):
        if 0 <= qx < 12 and 0 <= qy < 10:
            return True
        if -16 <= qx < -6 and 10 <= qy < 20:
            return True
        if -14 <= qx < -10 and 20 <= qy < 28:
            return True
        return False

    for qx in range(-30, 30, 2):
        for qy in range(-30, 30, 2):
            if ground_skip(qx, qy):
                continue
            mb.face([(qx, qy, 0), (qx + 2, qy, 0), (qx + 2, qy + 2, 0), (qx, qy + 2, 0)],
                    (0, 0, 1), G_GROUND)
    H = G_HOUSE
    # cellar floor slab
    mb.box(0, 12, 0, 10, -4.2, -4.0, H)
    # ground floor slab with the ramp hole x 4..6 y 2..8
    for r in ((0, 4, 0, 10), (6, 12, 0, 10), (4, 6, 0, 2), (4, 6, 8, 10)):
        mb.box(r[0], r[1], r[2], r[3], 0.0, 0.2, H)
    # upper floor slab with the stair hole x 8.5..11.6 y 0..8
    for r in ((0, 8.5, 0, 10), (11.6, 12, 0, 10), (8.5, 11.6, 8, 10)):
        mb.box(r[0], r[1], r[2], r[3], 3.5, 3.7, H)
    # roof
    mb.box(0, 12, 0, 10, 7.0, 7.3, H)
    # outer walls (south wall has the door y 4..6, z 0.2..2.5)
    mb.box(0, 0.4, 0, 4, -4.2, 7.0, H, wall=True)
    mb.box(0, 0.4, 6, 10, -4.2, 7.0, H, wall=True)
    mb.box(0, 0.4, 4, 6, 2.5, 7.0, H, wall=True)
    mb.box(0, 0.4, 4, 6, -4.2, 0.0, H)
    mb.box(11.6, 12, 0, 10, -4.2, 7.0, H, wall=True)
    mb.box(0, 12, 0, 0.4, -4.2, 7.0, H, wall=True)
    mb.box(0, 12, 9.6, 10, -4.2, 7.0, H, wall=True)
    # partition wall between the lobby and the ramp (ground floor and up only)
    mb.box(3.0, 3.4, 0.4, 7.0, 0.2, 7.0, H, wall=True)
    # ramp down to the cellar
    mb.ramp_y(4.0, 6.0, 2.0, 8.0, 0.2, -4.0, -4.2, H)
    # stairs: 12 steps
    rise = 3.5 / 12.0
    for k in range(12):
        mb.box(8.5, 11.4, 2.0 + 0.5 * k, 2.5 + 0.5 * k, 0.2, 0.2 + rise * (k + 1), H)
    # terrace + ramp
    mb.box(-16, -6, 10, 20, 0.0, 3.0, G_TERR, wall=True)
    mb.ramp_y(-14, -10, 20, 28, 3.0, 0.0, 0.0, G_TERR)
    V = np.array(mb.v, np.float32)
    T = np.array(mb.t, np.int64)
    Gr = np.array(mb.g, np.int64)
    return V, T, Gr, np.array([0, 1, 0], np.uint8), ["ground", "house", "terrace"], mb.walls


def _wall_hits(walls, xs, ys, zs, shrink=0.05):
    hits = 0
    for x, y, z in zip(xs, ys, zs):
        for (a0, a1, b0, b1, c0, c1) in walls:
            if a0 + shrink < x < a1 - shrink and b0 + shrink < y < b1 - shrink:
                if c0 < z + 1.9 and c1 > z + 0.3:
                    # a terrace top is a wall only for points below its top
                    hits += 1
    return hits


def _dense(xs, ys, zs, step=0.1):
    ox, oy, oz = [xs[0]], [ys[0]], [zs[0]]
    for k in range(1, len(xs)):
        L = math.hypot(xs[k] - xs[k - 1], ys[k] - ys[k - 1])
        n = max(1, int(math.ceil(L / step)))
        for s in range(1, n + 1):
            t = s / n
            ox.append(xs[k - 1] + (xs[k] - xs[k - 1]) * t)
            oy.append(ys[k - 1] + (ys[k] - ys[k - 1]) * t)
            oz.append(min(zs[k - 1], zs[k]))
    return ox, oy, oz


def selftest():
    global _LOG_TO_FILE
    _LOG_TO_FILE = False
    outdir = os.path.join(OUT, "selftest")
    os.makedirs(outdir, exist_ok=True)
    V, T, Gr, gin, gnames, walls = build_scene()
    t0 = time.time()
    grid = build_grid(V, T, Gr, gin, gnames, bbox=(-30, 30, -30, 30), cell=0.4, tile=64, quiet=True)
    gpath = os.path.join(outdir, "selftest_grid.npz")
    save_grid(grid, gpath)
    gr = Grid.load(gpath)
    print("selftest: scene %d triangles, grid %d floors (%d standable), built in %.1f s"
          % (len(T), len(gr.fz), int((gr.ff & 1).sum()), time.time() - t0))
    fails = []

    def check(cond, msg):
        print(("  PASS " if cond else "  FAIL ") + msg)
        if not cond:
            fails.append(msg)

    # where
    i, j = gr.cell_of(6.1, 5.1)
    zs = sorted(round(float(gr.fz[k]), 2) for k in gr.floors(i, j))
    check(all(any(abs(a - b) < 0.05 for a in zs) for b in (-4.0, 0.2, 3.7, 7.3)),
          "where (6.1, 5.1) floors %s contain -4.0, 0.2, 3.7, 7.3" % zs)

    def run(name, sx, sy, sz, gx, gy, gz, facing=None):
        st, how = pick_start(gr, sx, sy, sz)
        if st is None:
            check(False, "%s: start: %s" % (name, how))
            return None, None
        S, err = find_route(gr, st, gx, gy, gz, facing)
        if S is None:
            check(False, "%s: %s" % (name, err))
            return None, None
        rp = os.path.join(outdir, "route_%s.txt" % name)
        summ, pts = write_route(gr, S, rp, ["selftest %s" % name, "start: " + how])
        print("  %s: %s" % (name, summ))
        px = [S["x"][k] for k in pts]
        py = [S["y"][k] for k in pts]
        pz = [S["z"][k] for k in pts]
        h1 = _wall_hits(walls, S["x"], S["y"], S["z"])
        dx, dy, dz = _dense(px, py, pz)
        h2 = _wall_hits(walls, dx, dy, dz)
        check(h1 == 0 and h2 == 0, "%s: never inside a wall (path samples %d hits, output "
              "segments %d hits)" % (name, h1, h2))
        return S, (px, py, pz, how, summ)

    # A: outside -> upstairs
    S, info = run("upstairs", -10, -10, None, 4.5, 5.0, 3.7)
    if S is not None:
        check("sky" in info[3], "upstairs: start chosen by open sky (%s)" % info[3])
        x, y, z = S["x"], S["y"], S["z"]
        door = np.any((x > 0.0) & (x < 0.4) & (y > 4.0) & (y < 6.0))
        check(bool(door), "upstairs: passes through the door")
        stairs = np.any((z > 1.0) & (z < 3.0) & (x > 8.5) & (x < 11.4) & (y > 2.0) & (y < 8.0))
        check(bool(stairs), "upstairs: climbs the stairs")
        check(abs(z[-1] - 3.7) < 0.1, "upstairs: ends on the upper floor (z %.2f)" % z[-1])
        check("door portals 1" in info[4] and "floors changed 1" in info[4],
              "upstairs: summary counts 1 door, 1 floor change")
    # B: outside -> cellar
    S, info = run("cellar", -10, -10, None, 9.5, 5.0, -4.0)
    if S is not None:
        x, y, z = S["x"], S["y"], S["z"]
        check(bool(np.any((x > 0.0) & (x < 0.4) & (y > 4.0) & (y < 6.0))), "cellar: passes through the door")
        ramp = np.any((x > 4.0) & (x < 6.0) & (y > 2.0) & (y < 8.0) & (z > -3.5) & (z < -0.5))
        check(bool(ramp), "cellar: goes down the ramp")
        around = np.any((x > 0.4) & (x < 3.0) & (y > 7.0) & (z > 0.1))
        check(bool(around), "cellar: goes round the end of the partition wall")
        check(abs(z[-1] + 4.0) < 0.1, "cellar: ends in the cellar (z %.2f)" % z[-1])
    # C: outside -> terrace
    S, info = run("terrace", -20, 0, None, -11.0, 12.0, 3.0)
    if S is not None:
        x, y, z = S["x"], S["y"], S["z"]
        ramp = np.any((x > -14) & (x < -10) & (y > 20) & (y < 28) & (z > 0.5) & (z < 2.5))
        check(bool(ramp), "terrace: uses the ramp")
        check(abs(z[-1] - 3.0) < 0.1, "terrace: ends on the terrace (z %.2f)" % z[-1])
    # D: facing preference: NPC on the upper floor at (5, 5) facing west (+y, o = pi/2)
    S, info = run("facing", -10, -10, None, 5.0, 5.0, 3.7, facing=math.pi / 2)
    if S is not None:
        check(S["y"][-1] > 5.0, "facing: ends on the side the NPC faces (y %.2f > 5)" % S["y"][-1])
    # E: start inside the house: without z the roof top (open sky) is taken, as
    # specified; with z the floor nearest to it
    st, how = pick_start(gr, 6.1, 5.1, None)
    check(st is not None and "sky" in how and abs(gr.fz[st] - 7.3) < 0.1,
          "start without z inside the house takes the open-sky roof (%s)" % how)
    st, how = pick_start(gr, 6.1, 5.1, 0.5)
    check(st is not None and abs(gr.fz[st] - 0.2) < 0.1,
          "start with z 0.5 inside the house takes the ground floor (%s)" % how)
    # F: a start under the terrace-free open ground with no sky floor: under the
    # upper slab at the stair foot there is no sky -> lowest
    st, how = pick_start(gr, 10.0, 9.0, None)
    check(st is not None, "start at the stair landing: %s" % how)
    # doors
    rows = find_doors(gr)
    write_doors(rows, os.path.join(outdir, "doors.tsv"))
    for r in rows:
        print("  door: world %.2f, %.2f z %.2f group %s heading %.0f cells %d"
              % (r["wx"], r["wy"], r["z"], r["group"], r["heading"], r["cells"]))
    ok = (len(rows) == 1 and -0.5 < rows[0]["wx"] < 0.9 and 4.0 < rows[0]["wy"] < 6.0
          and rows[0]["group"] == "house" and abs(((rows[0]["heading"] - 270 + 180) % 360) - 180) < 30)
    check(ok, "doors: exactly one door, in the south wall, walk-in heading north (270)")
    print("selftest: %s (%d failed)" % ("OK" if not fails else "FAILED", len(fails)))
    return 0 if not fails else 1


# ---------------------------------------------------------------- cli

def _grid_path(a):
    return a.grid or os.path.join(OUT, "walkgrid.npz")


def cmd_grid(a):
    set_low_priority()
    coll = a.collision or os.path.join(OUT, "stormwind_collision.npz")
    terr = a.terrain or os.path.join(OUT, "terrain.npz")
    V, T, G, gin, gnames = load_meshes([(coll, "wmo", True), (terr, "terrain", False)])
    grid = build_grid(V, T, G, gin, gnames, bbox=tuple(a.bbox), cell=a.cell, tile=a.tile)
    del V, T, G
    p = _grid_path(a)
    save_grid(grid, p)
    log("grid saved: %s" % p)
    return 0


def _parse_pos(vals, kind):
    vals = [float(v) for v in vals]
    if len(vals) not in (2, 3):
        raise SystemExit("%s needs X Y [Z]" % kind)
    return vals


def cmd_route(a):
    set_low_priority()
    gr = Grid.load(_grid_path(a))
    if a.from_map:
        v = _parse_pos(a.from_map, "--from-map")
        sx, sy = map_to_world(v[0], v[1])
        sz = v[2] if len(v) == 3 else None
        sdesc = "map %.4f %.4f" % (v[0], v[1])
    elif a.from_world:
        v = _parse_pos(a.from_world, "--from-world")
        sx, sy = v[0], v[1]
        sz = v[2] if len(v) == 3 else None
        sdesc = "world %.2f %.2f" % (sx, sy)
    else:
        raise SystemExit("give --from-map or --from-world")
    facing = None
    if a.to_npc is not None or a.to_guid is not None:
        rows = read_creatures()
        if a.to_npc is not None:
            sel = [r for r in rows if r.get("entry") == str(a.to_npc)]
            gdesc = "npc entry %s" % a.to_npc
        else:
            sel = [r for r in rows if r.get("guid") == str(a.to_guid)]
            gdesc = "npc guid %s" % a.to_guid
        if not sel:
            raise SystemExit("%s not found in %s" % (gdesc, CREATURES))
        if len(sel) > 1:
            log("note: %d spawns of %s, using guid %s" % (len(sel), gdesc, sel[0]["guid"]))
        r = sel[0]
        gx, gy, gz = float(r["x"]), float(r["y"]), float(r["z"])
        try:
            facing = float(r["o"])
        except (KeyError, ValueError):
            facing = None
        gdesc += " (%s) world %.2f %.2f %.2f" % (r.get("name", "?"), gx, gy, gz)
    elif a.to_map:
        v = [float(q) for q in a.to_map]
        gx, gy = map_to_world(v[0], v[1])
        gz = v[2]
        gdesc = "map %.4f %.4f z %.2f" % (v[0], v[1], gz)
    elif a.to_map_near:
        v = [float(q) for q in a.to_map_near]
        gx, gy = map_to_world(v[0], v[1])
        n, how = pick_start(gr, gx, gy, v[2])
        if n is None:
            raise SystemExit("goal: " + how)
        gz = float(gr.fz[n])
        gdesc = "map %.4f %.4f, floor nearest to z %.2f: %.2f" % (v[0], v[1], v[2], gz)
    elif a.to_world:
        v = [float(q) for q in a.to_world]
        gx, gy, gz = v
        gdesc = "world %.2f %.2f %.2f" % (gx, gy, gz)
    else:
        raise SystemExit("give a goal: --to-npc / --to-guid / --to-map / --to-map-near / --to-world")
    if a.no_facing:
        facing = None
    st, how = pick_start(gr, sx, sy, sz)
    if st is None:
        print("route: start %s: %s" % (sdesc, how))
        return 2
    S, err = find_route(gr, st, gx, gy, gz, facing)
    if S is None:
        print("route: no route: %s" % err)
        return 2
    out = a.out or os.path.join(OUT, "route.txt")
    summ, pts = write_route(gr, S, out, [
        "walkmesh route from %s to %s" % (sdesc, gdesc),
        "start: %s" % how,
        "grid: %s" % _grid_path(a),
    ])
    # (rule1_planners2 2026-11-27) the safety gate (plangate.py, the water_margin v2 --accept rule, in and back):
    # a failing route is searched again with the gate's discs closed (at most plangate.TRIES times); one that still
    # fails is renamed to <name>_gatefail<ext> (+ .z.tsv), so nothing finds it at --out, and the exit code is 3
    import plangate
    g = plangate.check([(out, True)])
    blocks, t = [], 0
    while g.state == "fail" and g.blocks and t < plangate.TRIES:
        blocks += plangate.learned_blocks(g, t)
        t += 1
        proxy = plangate.close_on(gr, blocks)[0]
        st2, how2 = pick_start(proxy, sx, sy, sz)
        if st2 is None:
            break
        S2, err2 = find_route(proxy, st2, gx, gy, gz, facing)
        if S2 is None:
            break
        summ, pts = write_route(proxy, S2, out, [
            "walkmesh route from %s to %s" % (sdesc, gdesc),
            "start: %s" % how2,
            "grid: %s; safety gate re-plan %d with %d discs closed" % (_grid_path(a), t, len(blocks)),
        ])
        g = plangate.check([(out, True)])
    g.tries = t
    print(summ)
    if g.refuse():
        base, ext = os.path.splitext(out)
        bad = base + "_gatefail" + ext
        os.replace(out, bad)
        os.replace(out + ".z.tsv", bad + ".z.tsv")
        print("route: GATE FAIL (%s at %s): not handed out; kept as %s (+ .z.tsv)%s" % (
            g.why, "-" if g.at is None else "%.4f,%.4f" % g.at, bad, g.fields()))
        for d in g.dirs:
            if not d["ok"]:
                print("  %s: %s" % (d["dir"], d["text"]))
        return 3
    print("written: %s (+ .z.tsv)" % out)
    if g.state != "off":
        print("route: gate%s" % g.fields())
    return 0


def cmd_where(a):
    gr = Grid.load(_grid_path(a))
    if a.map:
        x, y = map_to_world(float(a.map[0]), float(a.map[1]))
    elif a.world:
        x, y = float(a.world[0]), float(a.world[1])
    else:
        raise SystemExit("give --map X Y or --world X Y")
    i, j = gr.cell_of(x, y)
    mx, my = world_to_map(x, y)
    print("where: map %.4f %.4f world %.2f %.2f cell %d %d" % (mx, my, x, y, i, j))
    fl = list(gr.floors(i, j))
    if not fl:
        print("  no floors")
    for k in fl:
        print("  z %8.2f  %s%s  group %s (%s)  links %d  wall-clearance %d"
              % (gr.fz[k], "standable" if gr.ff[k] & 1 else "blocked  ",
                 " open-sky" if gr.ff[k] & 2 else "         ", gr.gname(k),
                 "indoor" if gr.indoor(k) else "outdoor", bin(int(gr.mask[k])).count("1"),
                 int(gr.clr[k])))
    return 0


def cmd_doors(a):
    gr = Grid.load(_grid_path(a))
    rows = find_doors(gr)
    pp = a.portals if a.portals is not None else os.path.join(OUT, "portals.tsv")
    prow = find_portal_doors(gr, pp, mesh=os.path.join(OUT, "stormwind_collision.npz")) if pp else []
    out = a.out or os.path.join(OUT, "doors.tsv")
    write_doors(rows + prow, out)
    print("doors: %d doorways written to %s (%d from the floor grid, %d from WMO portals)"
          % (len(rows) + len(prow), out, len(rows), len(prow)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__)
    ap.add_argument("--selftest", action="store_true", help="run the synthetic tests")
    sub = ap.add_subparsers(dest="cmd")
    g = sub.add_parser("grid", help="build the walk grid from the mesh files")
    g.add_argument("--collision", help="collision mesh npz (default out/stormwind_collision.npz)")
    g.add_argument("--terrain", help="terrain mesh npz (default out/terrain.npz)")
    g.add_argument("--bbox", type=float, nargs=4, default=list(CITY_BBOX),
                   metavar=("X0", "X1", "Y0", "Y1"), help="world box (default the city)")
    g.add_argument("--cell", type=float, default=P_CELL, help="cell size, yd (0.4)")
    g.add_argument("--tile", type=int, default=256, help="tile size in cells (256)")
    g.add_argument("--grid", help="output npz (default out/walkgrid.npz)")
    r = sub.add_parser("route", help="find a route and write it")
    r.add_argument("--grid", help="walk grid npz (default out/walkgrid.npz)")
    r.add_argument("--from-map", nargs="+", metavar="V", help="start map X Y [Z]")
    r.add_argument("--from-world", nargs="+", metavar="V", help="start world X Y [Z]")
    r.add_argument("--to-npc", type=int, help="goal: NPC entry in sw_creatures.tsv")
    r.add_argument("--to-guid", type=int, help="goal: NPC spawn guid in sw_creatures.tsv")
    r.add_argument("--to-map", nargs=3, metavar=("X", "Y", "Z"), help="goal: map X Y and height Z")
    r.add_argument("--to-map-near", nargs=3, metavar=("X", "Y", "Z"),
                   help="goal: map X Y, the floor nearest to height Z")
    r.add_argument("--to-world", nargs=3, metavar=("X", "Y", "Z"), help="goal: world X Y Z")
    r.add_argument("--no-facing", action="store_true", help="ignore the NPC facing")
    r.add_argument("--out", help="route file (default out/route.txt)")
    w = sub.add_parser("where", help="floors at a position")
    w.add_argument("--grid")
    w.add_argument("--map", nargs=2, metavar=("X", "Y"))
    w.add_argument("--world", nargs=2, metavar=("X", "Y"))
    d = sub.add_parser("doors", help="find doorways -> doors.tsv")
    d.add_argument("--grid")
    d.add_argument("--out", help="default out/doors.tsv")
    d.add_argument("--portals", help="portals.tsv of wmo_geom.py (default out/portals.tsv; '' = do not use)")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.cmd == "grid":
        return cmd_grid(a)
    if a.cmd == "route":
        return cmd_route(a)
    if a.cmd == "where":
        return cmd_where(a)
    if a.cmd == "doors":
        return cmd_doors(a)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
