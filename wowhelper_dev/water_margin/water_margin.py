#!/usr/bin/env python3
"""water_margin.py v2 (2026-11-27) - how far each walking route keeps from water and from drops,
and where a blind straight run (keys held, nobody steering) would end. OFFLINE ONLY.
v2: both directions (the way back as route_talk.sh walks it), the 3.5 yd run at the heading
and +-15 deg, fall heights and the class "fatal" (20+ yd), every floor chain of a tie judged,
walk logs as floor evidence, --accept for route authors, --report over report_inputs.txt.
v1 is kept as water_margin_v1.py.

Reads (never writes) the 3D walk grid and the collision / liquid data of
wowhelper_dev/mesh3d (Stormwind) or wowhelper_dev/mesh3d_maps (other maps).
Writes only into wowhelper_dev/water_margin/ (its cache/ folder and the files named
on the command line).

Run with the mesh3d venv, at low priority, one process at a time:
  nice -n 19 wowhelper_dev/mesh3d/venv/Scripts/python.exe -B wowhelper_dev/water_margin/water_margin.py \
      <route file or folder> ... [--map 1453] [--png out.png] [--tsv out.tsv] [--stretches 5]
  ... water_margin.py --point 61.3728 55.4588 101 --headings 0,90,180,270
  ... water_margin.py --report          (every route of report_inputs.txt; writes report_routes.*)
  ... water_margin.py --accept wowhelper/hand_1126/routes/talk_<id>.sh   (exit 0 = acceptable)
  ... water_margin.py --accept <route file> [--back <way-back file>]
  ... water_margin.py --make-inputs     (writes report_inputs.txt once; --force to redo)
See README_water_margin.md for the method and the meaning of every number.
ASCII source, LF line ends.
"""
import argparse
import glob
import json
import math
import os
import re
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("NUMBA_CACHE_DIR", os.path.join(HERE, "cache", "numba"))

import numpy as np                     # noqa: E402
from numba import njit                 # noqa: E402

PROJ = os.path.dirname(os.path.dirname(HERE))
M3 = os.path.join(PROJ, "wowhelper_dev", "mesh3d")
MM = os.path.join(PROJ, "wowhelper_dev", "mesh3d_maps")
CACHE = os.path.join(HERE, "cache")

# ---------------------------------------------------------------- parameters (yards)
STEP = 0.9          # max step between neighbour floors (walkmesh P_STEP)
HEAD = 1.9          # body height (walkmesh P_HHI)
SWIM = 1.5          # water deeper than this over a floor = swimming
DROP3 = 3.0
DROP8 = 8.0
SAMPLE = 0.5        # sample spacing along a route
CAP = 15.0          # margins are searched up to this walking distance
BLIND_A = 3.5       # watchdog worst case
BLIND_B = 72.0      # the 05:59 run
RUNSPEED = 9.1
SUB = 0.1           # blind run sub-step
CONE = 15.0         # (v2) the 3.5 yd run is also tested at the heading +- CONE deg
FATAL = 20.0        # (v2) a fall of this many yd or more = class "fatal"
AMB_MARGIN = 1.0    # floor chains within this cost of the best are a tie (judged too, v2)
MAX_ALTS = 9        # (v2) alternative floor chains judged per route direction (3 per tie region)
GRAV = 19.29        # (v2) fall acceleration, yd/s^2 (fall height from a FALLING run's airtime)
JUMPV = 7.96        # (v2) take-off speed of a jump, yd/s

WALL, WATER, DROP, VOID, STEPDOWN = 1, 2, 3, 4, 5
# blind run result codes
R_GROUND, R_STOPPED, R_WATER, R_FALL, R_VOID = 0, 1, 2, 3, 4
RNAME = {0: "ground", 1: "stopped", 2: "water", 3: "fall", 4: "void"}

DI = np.array([1, 1, 0, -1, -1, -1, 0, 1], dtype=np.int64)
DJ = np.array([0, 1, 1, 1, 0, -1, -1, -1], dtype=np.int64)


def log(msg):
    print(time.strftime("%H:%M:%S ") + msg, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- map setup

class MapData(object):
    pass


def map_setup(map_id, grid_override=None):
    cfgp = os.path.join(MM, "maps", "%d.json" % map_id)
    if not os.path.exists(cfgp):
        raise SystemExit("no map config %s" % cfgp)
    cfg = json.load(open(cfgp, encoding="utf-8"))
    tr = cfg["transform"]
    M = MapData()
    M.map_id = map_id
    M.ox = float(tr["origin_x"])
    M.oy = float(tr["origin_y"])
    M.sx = float(tr["yd_per_pct_x"])
    M.sy = float(tr["yd_per_pct_y"])
    if map_id == 1453:
        out = os.path.join(M3, "out")
        M.raw = os.path.join(M3, "raw")
        hgrid = os.path.join(out, "harbour", "walkgrid_dd_h.npz")
        M.grid = grid_override or (hgrid if os.path.exists(hgrid) else os.path.join(out, "walkgrid_dd.npz"))
        if os.path.basename(M.grid) == "walkgrid_dd_h.npz":
            M.terrain = os.path.join(out, "harbour", "terrain_up.npz")
            M.terrain_flip = "no"
        else:
            M.terrain = os.path.join(out, "terrain.npz")
            M.terrain_flip = "no"
        M.coll = os.path.join(out, "stormwind_collision.npz")
        M.dd = os.path.join(out, "doodad_collision.npz")
    else:
        d = cfg.get("dirs", {})
        out = os.path.join(MM, d.get("out", "out_%d" % map_id))
        M.raw = os.path.join(MM, d.get("raw", "raw_%d" % map_id))
        f = cfg.get("files", {})
        M.grid = grid_override or os.path.join(out, f.get("grid_dd", "walkgrid_dd.npz"))
        M.terrain = os.path.join(out, f.get("terrain", "terrain.npz"))
        M.terrain_flip = "auto" if cfg.get("geom", {}).get("terrain_winding_fix") else "no"
        M.coll = os.path.join(out, f.get("collision", "collision.npz"))
        M.dd = os.path.join(out, f.get("doodad_npz", "doodad_collision.npz"))
    return M


def m2w(M, mx, my):
    return M.ox - my * M.sy, M.oy - mx * M.sx


def w2m(M, x, y):
    return (M.oy - y) / M.sx, (M.ox - x) / M.sy


def heading_to_world(h_deg):
    """map heading (0 = east, 90 = south, as walk2 prints it) -> world unit vector"""
    h = math.radians(h_deg)
    return -math.sin(h), -math.cos(h)


# ---------------------------------------------------------------- kernels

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
def _deep(cs, fz, wz, cell, k):
    """True when floor k lies more than SWIM under the water surface of its cell and no
    other floor lies between it and the surface (the character would swim there)."""
    w = wz[cell]
    if np.isnan(w):
        return False
    z = fz[k]
    if w - z <= 1.5 or w - z > 40.0:
        return False
    for q in range(cs[cell], cs[cell + 1]):
        if fz[q] > z + 0.05 and fz[q] < w:
            return False
    return True


@njit(cache=True)
def _span_down(ocs, olo, ohi, cell, z0, ztop):
    """the steep surface of a cell that continues a slope coming down from ztop: returns its
    bottom, -1e30 when none, 1e30 when the cell has a long face going down (a real cliff)"""
    bot = -1e30
    for s in range(ocs[cell], ocs[cell + 1]):
        if ohi[s] >= z0 - 3.0 and olo[s] < z0 - 3.0:
            return 1e30
        if ohi[s] >= ztop - 0.9 and ohi[s] <= z0 + 0.9:
            if bot < -1e29 or olo[s] < bot:
                bot = olo[s]
    return bot


@njit(cache=True)
def _floor_in(cs, fz, ff, cell, lo, hi):
    """the highest floor of a cell between lo and hi, standable ones first; -1 when none"""
    best = -1
    for q in range(cs[cell], cs[cell + 1]):
        if fz[q] >= lo and fz[q] <= hi:
            if best < 0 or ((ff[q] & 1) and not (ff[best] & 1)) or \
                    ((ff[q] & 1) == (ff[best] & 1) and fz[q] > fz[best]):
                best = q
    return best


@njit(cache=True)
def _bridge(cs, fz, ff, ocs, olo, ohi, nci, ncj, z0, ii, jj, di, dj):
    """(v2) SLOPE BRIDGE. Cell (ii, jj) holds no floor near z0 (its surface is steeper than
    50 deg, so the grid has no floor there) but a steep surface lies right under the feet
    (top within z0 +- 0.9) and goes down less than 3 yd (no long face going down). Following
    that steep surface straight on (the direction of the move (di, dj)) for up to 5 cells
    (2 yd), cell by cell while it keeps going down, the first cell with a floor between the
    surface's bottom - 0.9 and z0 + 0.9 (and above z0 - 3) is where the character slides to
    (in the first cell beyond, the two forward diagonals count too). Returns that floor
    (standable ones first; a non-standable one ends a blind run as "stopped"), or -1.
    Found at the Slaughtered Lamb: route_6122 reversed at 40.4670,84.4060 (a riser of the
    spiral ramp, 1 yd high, no floor: v1 let the run fall through it 37.4 yd to the cellar
    floor under the ramp) and at 42.97,82.09 (a steep ramp 1.6 yd high over 3 cells above the
    same cellar: 59.9 yd)."""
    if di == 0 and dj == 0:
        return -1
    if ii < 0 or jj < 0 or ii >= nci or jj >= ncj:
        return -1
    zb = _span_down(ocs, olo, ohi, ii * ncj + jj, z0, z0)
    if zb < -1e29 or zb > 1e29:
        return -1
    pi_ = -dj
    pj_ = di
    for t in range(1, 6):
        ci = ii + t * di
        cj = jj + t * dj
        lo = max(zb - 0.9, z0 - 3.0 + 1e-3)
        hi = z0 + 0.9
        if t == 1:
            for e in range(3):
                if e == 0:
                    ai, aj = ci, cj
                elif e == 1:
                    ai, aj = ci + pi_, cj + pj_
                else:
                    ai, aj = ci - pi_, cj - pj_
                if ai < 0 or aj < 0 or ai >= nci or aj >= ncj:
                    continue
                k = _floor_in(cs, fz, ff, ai * ncj + aj, lo, hi)
                if k >= 0:
                    return k
        else:
            if ci < 0 or cj < 0 or ci >= nci or cj >= ncj:
                return -1
            k = _floor_in(cs, fz, ff, ci * ncj + cj, lo, hi)
            if k >= 0:
                return k
        if ci < 0 or cj < 0 or ci >= nci or cj >= ncj:
            return -1
        nb = _span_down(ocs, olo, ohi, ci * ncj + cj, z0, zb)
        if nb < -1e29 or nb > 1e29:
            return -1
        if nb < zb:
            zb = nb
    return -1


@njit(cache=True)
def _classify(cs, fz, ff, ocs, olo, ohi, wz, nci, ncj, z0, ii, jj, di, dj):
    """What happens when a character on a floor at z0 moves into cell (ii, jj) (one cell
    step (di, dj)) and no standable floor there is within STEP of z0.
    Returns (class, landing floor, drop)."""
    if ii < 0 or jj < 0 or ii >= nci or jj >= ncj:
        return 1, -1, 0.0                       # WALL (grid edge)
    cell = ii * ncj + jj
    zb = -1e30
    kb = -1
    for q in range(cs[cell], cs[cell + 1]):
        z = fz[q]
        if z >= z0 - 0.9 and z <= z0 + 1.9:
            return 1, -1, 0.0                   # a floor in the body band that is not walkable from here
        if z < z0 - 0.9 and z > zb:
            zb = z
            kb = q
    for s in range(ocs[cell], ocs[cell + 1]):
        if olo[s] < z0 + 1.9 and ohi[s] > z0 + 0.9:
            return 1, -1, 0.0                   # wall / steep face / low ceiling at body height
    w = wz[cell]
    if not np.isnan(w):
        # WATER: the fall (or the step) ends in water. A non-standable surface less than 1 yd
        # over the water (the foot of a quay wall, with the wall right above it) does not hold.
        if w <= z0 + 1.9 and (kb < 0 or w > zb or ((ff[kb] & 1) == 0 and zb - w < 1.0)):
            return 2, -1, z0 - w
    if kb < 0 or z0 - zb >= 3.0:
        # (v2) NARROW GAP: a single cell (0.4 yd) without a floor near z0, with a standable floor
        # less than 3 yd below or up to 0.9 above z0 right beyond it (straight on or on a forward
        # diagonal of the move): the body steps over the crack onto that floor (a hole of the
        # grid, not a ledge; found at 49.50,87.71 in the Mage Quarter, a diagonal crack along a
        # 1.1 yd step, where v1 let a 72 yd run fall 79 yd into the cellar under the tower).
        if di != 0 or dj != 0:
            kg = -1
            for e in range(3):
                gi = ii + di + (0 if e == 0 else (-dj if e == 1 else dj))
                gj = jj + dj + (0 if e == 0 else (di if e == 1 else -di))
                if gi < 0 or gj < 0 or gi >= nci or gj >= ncj:
                    continue
                gc = gi * ncj + gj
                for q in range(cs[gc], cs[gc + 1]):
                    if (ff[q] & 1) and fz[q] > z0 - 3.0 and fz[q] <= z0 + 0.9:
                        if kg < 0 or fz[q] > fz[kg]:
                            kg = q
                if kg >= 0:
                    break
            if kg >= 0:
                return 5, kg, z0 - fz[kg]
        kbr = _bridge(cs, fz, ff, ocs, olo, ohi, nci, ncj, z0, ii, jj, di, dj)
        if kbr >= 0:
            return 5, kbr, z0 - fz[kbr]         # slides down a short steep surface (v2)
    if kb < 0:
        # RIM: no floor anywhere below, but a short steep surface whose top is at our level
        # (a raised rim, a bump steeper than 50 deg) and no long face going down: falling
        # through would mean falling out of the world, so the surface is taken to hold the
        # character -> treated like a wall. (Not applied when a floor lies below: the edge
        # face of an upper floor slab over a stairwell looks the same and is a real drop.)
        rim = False
        cliff = False
        for s in range(ocs[cell], ocs[cell + 1]):
            if ohi[s] >= z0 - 3.0:
                if olo[s] < z0 - 3.0:
                    cliff = True
                elif ohi[s] >= z0 - 0.9:
                    rim = True
        if rim and not cliff:
            return 1, -1, 0.0
    if kb < 0:
        return 4, -1, 999.0                     # VOID: nothing below in the grid
    h = z0 - zb
    if h >= 3.0:
        return 3, kb, h                         # DROP
    return 5, kb, h                             # STEPDOWN (lands and goes on)


@njit(cache=True)
def _sources(cs, fz, ff, ocs, olo, ohi, wz, nci, ncj, fcell, rnode,
             dw, d3, d8, eflag, ecell, sd_a, sd_b):
    n = fz.shape[0]
    m = 0
    over = 0
    for k in range(n):
        if not rnode[k] or not (ff[k] & 1):
            continue
        c = fcell[k]
        i = c // ncj
        j = c % ncj
        z0 = fz[k]
        if _deep(cs, fz, wz, c, k):
            dw[k] = 0.0
            eflag[k] |= 1
            ecell[c] = 1
        for d in range(0, 8, 2):
            ii = i + DI[d]
            jj = j + DJ[d]
            if ii >= 0 and jj >= 0 and ii < nci and jj < ncj:
                if _find(cs, fz, ff, ii * ncj + jj, z0, 0.9) >= 0:
                    continue
            cl, kb, h = _classify(cs, fz, ff, ocs, olo, ohi, wz, nci, ncj, z0, ii, jj, DI[d], DJ[d])
            if cl == 2:
                if dw[k] > 0.2:
                    dw[k] = 0.2
                eflag[k] |= 1
                ecell[ii * ncj + jj] = 1
            elif cl == 3:
                if d3[k] > 0.2:
                    d3[k] = 0.2
                eflag[k] |= 2
                if h >= 8.0:
                    if d8[k] > 0.2:
                        d8[k] = 0.2
                    eflag[k] |= 4
                # the fall is also a way to the water below it (quay -> ledge -> canal)
                if ff[kb] & 1:
                    if m < sd_a.shape[0]:
                        sd_a[m] = k
                        sd_b[m] = kb
                        m += 1
                    else:
                        over += 1
            elif cl == 4:
                d3[k] = min(d3[k], 0.2)
                d8[k] = min(d8[k], 0.2)
                eflag[k] |= 2 | 4 | 8
            elif cl == 5:
                if ff[kb] & 1:
                    if m < sd_a.shape[0]:
                        sd_a[m] = k
                        sd_b[m] = kb
                        m += 1
                    else:
                        over += 1
    return m, over


@njit(cache=True)
def _hpush(hk, hv, size, key, val):
    i = size
    hk[i] = key
    hv[i] = val
    while i > 0:
        p = (i - 1) // 2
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
def _hpop(hk, hv, size):
    k = hk[0]
    v = hv[0]
    size -= 1
    hk[0] = hk[size]
    hv[0] = hv[size]
    i = 0
    while True:
        a = 2 * i + 1
        b = a + 1
        s = i
        if a < size and hk[a] < hk[s]:
            s = a
        if b < size and hk[b] < hk[s]:
            s = b
        if s == i:
            break
        tk = hk[s]
        tv = hv[s]
        hk[s] = hk[i]
        hv[s] = hv[i]
        hk[i] = tk
        hv[i] = tv
        i = s
    return k, v, size


@njit(cache=True)
def _dijkstra(cs, fz, ff, mask, fcell, ncj, c, dist, rnode, sdptr, sdsrc, cap, heapcap):
    """Walking distance from every floor to the nearest source (dist < cap at the start),
    over the links of the walk grid (8 neighbours) and the step-down edges (reversed)."""
    hk = np.empty(heapcap, np.float32)
    hv = np.empty(heapcap, np.int32)
    size = 0
    n = fz.shape[0]
    for k in range(n):
        if dist[k] < cap and rnode[k]:
            if size >= heapcap:
                return -1
            size = _hpush(hk, hv, size, dist[k], k)
    diag = c * 1.4142135
    while size > 0:
        key, u, size = _hpop(hk, hv, size)
        if key > dist[u] + 1e-6:
            continue
        cu = fcell[u]
        i = cu // ncj
        j = cu % ncj
        for d in range(8):
            if not ((mask[u] >> d) & 1):
                continue
            v = _find(cs, fz, ff, (i + DI[d]) * ncj + (j + DJ[d]), fz[u], 0.9)
            if v < 0 or not rnode[v]:
                continue
            nd = key + (c if (d & 1) == 0 else diag)
            if nd < dist[v] and nd <= cap:
                dist[v] = nd
                if size >= heapcap:
                    return -1
                size = _hpush(hk, hv, size, nd, v)
        for q in range(sdptr[u], sdptr[u + 1]):
            v = sdsrc[q]
            if not rnode[v]:
                continue
            nd = key + c
            if nd < dist[v] and nd <= cap:
                dist[v] = nd
                if size >= heapcap:
                    return -1
                size = _hpush(hk, hv, size, nd, v)
    return 0


@njit(cache=True)
def _blind_end(code, ev, fell, s, x, y, z):
    if fell >= 3.0:
        return 3, ev, x, y, z, fell, 0.0
    return code, s * 0.1, x, y, z, fell, 0.0


@njit(cache=True)
def _blind(cs, fz, ff, ocs, olo, ohi, wz, nci, ncj, x0, y0, c, sx, sy, k0, ux, uy, dist, slide):
    """Straight run from (sx, sy) on floor k0 along (ux, uy) for dist yards.
    slide = 0: a wall stops the run. slide = 1: the blocked axis is dropped and the
    other one goes on (sliding along the wall at the projected speed).
    A fall of 3+ yd onto a standable floor is recorded and the run goes on from the
    landing floor (the keys are still held); water ends the run.
    Returns (code, evd, end x, end y, end z, fall, wfall):
    code 0 ground, 1 stopped, 2 water, 3 fall, 4 void; evd = distance of the first hazard
    (water / fall of 3+ / void; else the distance run); fall = the largest fall onto a floor
    on the run (999 for void; also for code 2: the falls before the water); wfall = (v2) for
    code 2 the height of the fall into the water (the floor height minus the surface; 0 or
    less = walked in), else 0."""
    x = sx
    y = sy
    k = k0
    z = fz[k]
    i = int(math.floor((x - x0) / c))
    j = int(math.floor((y - y0) / c))
    if _deep(cs, fz, wz, i * ncj + j, k):
        return 2, 0.0, x, y, z, 0.0, 0.0
    ev = -1.0
    fell = 0.0
    nst = int(dist / 0.1 + 0.5)
    for s in range(nst):
        moved = False
        for ax in range(2):
            dd = 0.1 * (ux if ax == 0 else uy)
            if abs(dd) < 1e-9:
                continue
            if ax == 0:
                nx = x + dd
                ny = y
                ni_ = int(math.floor((nx - x0) / c))
                nj_ = j
            else:
                nx = x
                ny = y + dd
                ni_ = i
                nj_ = int(math.floor((ny - y0) / c))
            if ni_ == i and nj_ == j:
                x = nx
                y = ny
                moved = True
                continue
            if ni_ < 0 or nj_ < 0 or ni_ >= nci or nj_ >= ncj:
                nb = -1
            else:
                nb = _find(cs, fz, ff, ni_ * ncj + nj_, z, 0.9)
            if nb >= 0:
                k = nb
                z = fz[k]
                i = ni_
                j = nj_
                x = nx
                y = ny
                moved = True
                if _deep(cs, fz, wz, i * ncj + j, k):
                    if ev < 0:
                        ev = (s + 1) * 0.1
                    return 2, ev, x, y, z, fell, 0.0
                continue
            cl, kb, h = _classify(cs, fz, ff, ocs, olo, ohi, wz, nci, ncj, z, ni_, nj_, ni_ - i, nj_ - j)
            if cl == 1:
                if slide == 0:
                    return _blind_end(1, ev, fell, s, x, y, z)
                continue
            if cl == 2:
                if ev < 0:
                    ev = (s + 1) * 0.1
                return 2, ev, nx, ny, z, fell, h
            if cl == 4:
                if ev < 0:
                    ev = (s + 1) * 0.1
                return 4, ev, nx, ny, z, 999.0, 0.0
            if cl == 3:
                if ev < 0:
                    ev = (s + 1) * 0.1
                if h > fell:
                    fell = h
            # step down or fall: go on from the landing floor
            if not (ff[kb] & 1):
                return _blind_end(1, ev, fell, s, nx, ny, fz[kb])
            k = kb
            z = fz[k]
            i = ni_
            j = nj_
            x = nx
            y = ny
            moved = True
            if _deep(cs, fz, wz, i * ncj + j, k):
                if ev < 0:
                    ev = (s + 1) * 0.1
                return 2, ev, x, y, z, fell, 0.0
        if not moved:
            return _blind_end(1, ev, fell, s, x, y, z)
    if fell >= 3.0:
        return 3, ev, x, y, z, fell, 0.0
    return 0, dist, x, y, z, 0.0, 0.0


@njit(cache=True)
def _blind_many(cs, fz, ff, ocs, olo, ohi, wz, nci, ncj, x0, y0, c, SX, SY, K, UX, UY, dist, slide,
                code, evd, ex, ey, ez, drop, wdrop):
    for q in range(SX.shape[0]):
        if K[q] < 0:
            code[q] = -1
            continue
        r = _blind(cs, fz, ff, ocs, olo, ohi, wz, nci, ncj, x0, y0, c, SX[q], SY[q], K[q],
                   UX[q], UY[q], dist, slide)
        code[q] = r[0]
        evd[q] = r[1]
        ex[q] = r[2]
        ey[q] = r[3]
        ez[q] = r[4]
        drop[q] = r[5]
        wdrop[q] = r[6]


@njit(cache=True)
def _merge_spans(cell, lo, hi, gap):
    n = cell.shape[0]
    oc = np.empty(n, np.int64)
    ol = np.empty(n, np.float32)
    oh = np.empty(n, np.float32)
    m = 0
    for q in range(n):
        if m > 0 and oc[m - 1] == cell[q] and lo[q] <= oh[m - 1] + gap:
            if hi[q] > oh[m - 1]:
                oh[m - 1] = hi[q]
        else:
            oc[m] = cell[q]
            ol[m] = lo[q]
            oh[m] = hi[q]
            m += 1
    return oc[:m], ol[:m], oh[:m]


@njit(cache=True)
def _liq_tris(V, T, wz, x0, y0, c, ni, nj):
    for t in range(T.shape[0]):
        a = V[T[t, 0]]
        b = V[T[t, 1]]
        d = V[T[t, 2]]
        z = max(a[2], max(b[2], d[2]))
        xl = min(a[0], min(b[0], d[0]))
        xh = max(a[0], max(b[0], d[0]))
        yl = min(a[1], min(b[1], d[1]))
        yh = max(a[1], max(b[1], d[1]))
        i0 = max(0, int((xl - x0) / c))
        i1 = min(ni - 1, int((xh - x0) / c))
        j0 = max(0, int((yl - y0) / c))
        j1 = min(nj - 1, int((yh - y0) / c))
        den = (b[1] - d[1]) * (a[0] - d[0]) + (d[0] - b[0]) * (a[1] - d[1])
        if abs(den) < 1e-9:
            continue
        for i in range(i0, i1 + 1):
            px = x0 + (i + 0.5) * c
            for j in range(j0, j1 + 1):
                py = y0 + (j + 0.5) * c
                l1 = ((b[1] - d[1]) * (px - d[0]) + (d[0] - b[0]) * (py - d[1])) / den
                l2 = ((d[1] - a[1]) * (px - d[0]) + (a[0] - d[0]) * (py - d[1])) / den
                l3 = 1 - l1 - l2
                if l1 >= -0.02 and l2 >= -0.02 and l3 >= -0.02:
                    cc = i * nj + j
                    if np.isnan(wz[cc]) or z > wz[cc]:
                        wz[cc] = z


@njit(cache=True)
def _adt_fill(R, wz, x0, y0, c, ni, nj):
    for r in range(R.shape[0]):
        i0 = max(0, int(math.floor((R[r, 0] - x0) / c)))
        i1 = min(ni - 1, int(math.floor((R[r, 1] - x0) / c)))
        j0 = max(0, int(math.floor((R[r, 2] - y0) / c)))
        j1 = min(nj - 1, int(math.floor((R[r, 3] - y0) / c)))
        z = R[r, 4]
        for i in range(i0, i1 + 1):
            for j in range(j0, j1 + 1):
                cc = i * nj + j
                if np.isnan(wz[cc]) or z > wz[cc]:
                    wz[cc] = z


# ---------------------------------------------------------------- grid + obstacle / water cache

class World(object):
    pass


def _file_sig(p):
    st = os.stat(p)
    return "%s|%d|%d" % (os.path.basename(p), st.st_size, int(st.st_mtime))


def _load_tris(path, flip):
    z = np.load(path, allow_pickle=False)
    V = np.asarray(z["vertices"], np.float64).reshape(-1, 3)
    T = np.asarray(z["triangles"], np.int64).reshape(-1, 3)
    if flip != "no":
        n = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
        down = int((n[:, 2] < 0).sum())
        if flip == "yes" or (flip == "auto" and down > len(T) // 2):
            T = T[:, [0, 2, 1]]
            log("terrain %s: %d of %d triangles faced down, order reversed" % (os.path.basename(path), down, len(T)))
    return V, T


def build_cache(M, W, cpath):
    """Obstacle spans per cell (every non-walkable triangle of the same meshes the grid was
    built from, rasterised by walkmesh's own kernels) + water surface per cell."""
    sys.path.insert(0, os.path.join(M3, "code"))
    import walkmesh as wm
    wm._LOG_TO_FILE = False
    t0 = time.time()
    parts = []
    voff = 0
    Vs, Ts = [], []
    for p, fl in ((M.coll, "no"), (M.terrain, M.terrain_flip), (M.dd, "no")):
        if not os.path.exists(p):
            log("mesh missing, skipped: %s" % p)
            continue
        V, T = _load_tris(p, fl)
        Vs.append(V)
        Ts.append(T + voff)
        voff += len(V)
        log("mesh %s: %d triangles" % (os.path.basename(p), len(T)))
    V = np.concatenate(Vs)
    T = np.concatenate(Ts)
    del Vs, Ts
    p0 = V[T[:, 0]]
    p1 = V[T[:, 1]]
    p2 = V[T[:, 2]]
    nrm = np.cross(p1 - p0, p2 - p0)
    ln = np.linalg.norm(nrm, axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        cosz = np.where(ln > 1e-9, nrm[:, 2] / np.maximum(ln, 1e-12), 0.0)
    walk = (cosz >= math.cos(math.radians(50.0))).astype(np.uint8)
    xmin = np.minimum(np.minimum(p0[:, 0], p1[:, 0]), p2[:, 0])
    xmax = np.maximum(np.maximum(p0[:, 0], p1[:, 0]), p2[:, 0])
    ymin = np.minimum(np.minimum(p0[:, 1], p1[:, 1]), p2[:, 1])
    ymax = np.maximum(np.maximum(p0[:, 1], p1[:, 1]), p2[:, 1])
    del p0, p1, p2, nrm, ln, cosz
    x0, y0, c, nci, ncj = W.x0, W.y0, W.c, W.nci, W.ncj
    x1 = x0 + nci * c
    y1 = y0 + ncj * c
    e = 1e-3
    inside = (walk == 0) & (xmax >= x0) & (xmin <= x1) & (ymax >= y0) & (ymin <= y1)
    idx = np.nonzero(inside)[0]
    tile = 256
    ci0 = np.clip(np.floor((xmin[idx] - e - x0) / c), 0, nci - 1).astype(np.int64)
    ci1 = np.clip(np.floor((xmax[idx] + e - x0) / c), 0, nci - 1).astype(np.int64)
    cj0 = np.clip(np.floor((ymin[idx] - e - y0) / c), 0, ncj - 1).astype(np.int64)
    cj1 = np.clip(np.floor((ymax[idx] + e - y0) / c), 0, ncj - 1).astype(np.int64)
    nti = (nci + tile - 1) // tile
    ntj = (ncj + tile - 1) // tile
    ti0, ti1, tj0, tj1 = ci0 // tile, ci1 // tile, cj0 // tile, cj1 // tile
    total = int(((ti1 - ti0 + 1) * (tj1 - tj0 + 1)).sum())
    tid, tri = wm._tile_entries(ti0, ti1, tj0, tj1, ntj, total)
    tri = idx[tri]
    order = np.argsort(tid, kind="stable")
    tid = tid[order]
    tri = tri[order]
    starts = np.searchsorted(tid, np.arange(nti * ntj + 1))
    G = np.zeros(len(T), np.int64)
    log("obstacles: %d steep triangles in the box, %d tiles" % (len(idx), nti * ntj))
    for ti in range(nti):
        for tj in range(ntj):
            k = ti * ntj + tj
            tl = tri[starts[k]:starts[k + 1]]
            if len(tl) == 0:
                continue
            gi0 = ti * tile
            gj0 = tj * tile
            ni = min(tile, nci - gi0)
            nj = min(tile, ncj - gj0)
            tx0 = x0 + gi0 * c
            ty0 = y0 + gj0 * c
            cap = wm._raster_count(V, T, tl, tx0, ty0, c, ni, nj)
            wcell = np.empty(1, np.int64)
            wzz = np.empty(1, np.float64)
            wg = np.empty(1, np.int64)
            ocell = np.empty(cap, np.int64)
            olo = np.empty(cap, np.float64)
            ohi = np.empty(cap, np.float64)
            nw, no = wm._raster_fill(V, T, tl, walk, G, tx0, ty0, c, ni, nj, wcell, wzz, wg, ocell, olo, ohi)
            oc = ocell[:no]
            gc = (gi0 + oc // nj) * ncj + (gj0 + oc % nj)
            lo = olo[:no].astype(np.float32)
            hi = ohi[:no].astype(np.float32)
            o2 = np.lexsort((lo, gc))
            mc, ml, mh = _merge_spans(gc[o2], lo[o2], hi[o2], np.float32(0.05))
            parts.append((mc, ml, mh))
    gc = np.concatenate([p[0] for p in parts])
    gl = np.concatenate([p[1] for p in parts])
    gh = np.concatenate([p[2] for p in parts])
    del parts
    order = np.argsort(gc, kind="stable")
    gc = gc[order]
    gl = gl[order]
    gh = gh[order]
    ncell = nci * ncj
    cnt = np.bincount(gc, minlength=ncell)
    ocs = np.zeros(ncell + 1, np.int64)
    np.cumsum(cnt, out=ocs[1:])
    del cnt, gc
    log("obstacles: %d merged spans, %.1f s" % (len(gl), time.time() - t0))
    # water
    wz = np.full(ncell, np.nan, np.float32)
    zc = np.load(M.coll, allow_pickle=False)
    nwmo = 0
    if "liquid_vertices" in zc.files and len(zc["liquid_triangles"]):
        LV = np.asarray(zc["liquid_vertices"], np.float64)
        LT = np.asarray(zc["liquid_triangles"], np.int64)
        _liq_tris(LV, LT, wz, x0, y0, c, nci, ncj)
        nwmo = int((~np.isnan(wz)).sum())
    nadt = 0
    try:
        import harbour_check as hc
        R = hc.adt_water(M.raw)
        if len(R):
            wa = np.full(ncell, np.nan, np.float32)
            _adt_fill(np.ascontiguousarray(R[:, :5], np.float64), wa, x0, y0, c, nci, ncj)
            nadt = int((~np.isnan(wa)).sum())
            log("ADT water cells %d, surface z %.2f..%.2f" % (nadt, np.nanmin(wa), np.nanmax(wa)))
            wz = np.fmax(wz, wa)
    except Exception as ex:      # no ADT files for this map
        log("ADT water not read: %s" % ex)
    log("water cells: WMO liquid %d, ADT %d" % (nwmo, nadt))
    np.savez(cpath, ocs=ocs, olo=gl, ohi=gh, wz=wz, sig=np.array(_file_sig(M.grid) + "|" + _file_sig(M.coll)))
    log("cache written %s (%.1f s)" % (cpath, time.time() - t0))


def load_world(M, rebuild=False):
    t0 = time.time()
    W = World()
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
    log("grid %s: %d x %d cells, %d floors (%.1f s)" % (os.path.basename(M.grid), W.nci, W.ncj, len(W.fz), time.time() - t0))
    os.makedirs(CACHE, exist_ok=True)
    cpath = os.path.join(CACHE, "obst_%d_%s.npz" % (M.map_id, os.path.splitext(os.path.basename(M.grid))[0]))
    ok = False
    if os.path.exists(cpath) and not rebuild:
        z = np.load(cpath, allow_pickle=False)
        if str(z["sig"]) == _file_sig(M.grid) + "|" + _file_sig(M.coll):
            ok = True
        else:
            log("cache is for other input files, rebuilding")
    if not ok:
        build_cache(M, W, cpath)
        z = np.load(cpath, allow_pickle=False)
    W.ocs = np.asarray(z["ocs"], np.int64)
    W.olo = np.asarray(z["olo"], np.float32)
    W.ohi = np.asarray(z["ohi"], np.float32)
    W.wz = np.asarray(z["wz"], np.float32)
    log("world ready (%.1f s)" % (time.time() - t0))
    return W


# ---------------------------------------------------------------- margin fields

def compute_fields(W, wpts, radius=CAP + 4.0):
    """Margins (walking distance) to enterable water, to drops >= 3 yd and >= 8 yd, for
    every floor within `radius` yd of the given world points."""
    t0 = time.time()
    B = 10
    nbi = (W.nci + B - 1) // B
    nbj = (W.ncj + B - 1) // B
    rb = np.zeros((nbi, nbj), bool)
    rr = int(math.ceil(radius / (B * W.c))) + 1
    if len(wpts):
        P = np.asarray(wpts, np.float64)
        bi = np.floor((P[:, 0] - W.x0) / W.c / B).astype(np.int64)
        bj = np.floor((P[:, 1] - W.y0) / W.c / B).astype(np.int64)
        ub = np.unique(np.stack([bi, bj], 1), axis=0)
        for a in range(-rr, rr + 1):
            for b in range(-rr, rr + 1):
                ii = np.clip(ub[:, 0] + a, 0, nbi - 1)
                jj = np.clip(ub[:, 1] + b, 0, nbj - 1)
                rb[ii, jj] = True
    fi = W.fcell // W.ncj
    fj = W.fcell % W.ncj
    rnode = rb[fi // B, fj // B]
    del fi, fj
    nreg = int(rnode.sum())
    n = len(W.fz)
    inf = np.float32(1e9)
    dw = np.full(n, inf, np.float32)
    d3 = np.full(n, inf, np.float32)
    d8 = np.full(n, inf, np.float32)
    eflag = np.zeros(n, np.uint8)
    ecell = np.zeros(W.nci * W.ncj, np.uint8)
    sd_a = np.empty(4000000, np.int32)
    sd_b = np.empty(4000000, np.int32)
    m, over = _sources(W.cs, W.fz, W.ff, W.ocs, W.olo, W.ohi, W.wz, W.nci, W.ncj, W.fcell, rnode,
                       dw, d3, d8, eflag, ecell, sd_a, sd_b)
    if over:
        log("WARNING: %d step-down edges not stored (buffer full)" % over)
    sd_a = sd_a[:m].astype(np.int64)
    sd_b = sd_b[:m].astype(np.int64)
    order = np.argsort(sd_b, kind="stable")
    sdsrc = sd_a[order].astype(np.int32)
    sdptr = np.zeros(n + 1, np.int64)
    np.cumsum(np.bincount(sd_b, minlength=n), out=sdptr[1:])
    heapcap = 3 * nreg + 1000000
    for name, arr in (("water", dw), ("drop3", d3), ("drop8", d8)):
        r = _dijkstra(W.cs, W.fz, W.ff, W.mask, W.fcell, W.ncj, W.c, arr, rnode, sdptr, sdsrc,
                      np.float32(CAP), heapcap)
        if r < 0:
            raise SystemExit("heap overflow in the %s field" % name)
    F = World()
    F.dw, F.d3, F.d8, F.eflag, F.ecell, F.rnode = dw, d3, d8, eflag, ecell, rnode
    log("fields: %d floors in the region, %d step-down edges, %.1f s" % (nreg, m, time.time() - t0))
    return F


# ---------------------------------------------------------------- routes

class Route(object):
    pass


def read_route(path, M):
    pts = []
    mp = None
    for ln in open(path, encoding="utf-8", errors="replace"):
        t = ln.split()
        if not t or t[0].startswith("#"):
            continue
        if t[0] == "map" and len(t) > 1:
            try:
                mp = int(t[1])
            except ValueError:
                pass
        elif t[0] == "p" and len(t) >= 3:
            try:
                pts.append((float(t[1]), float(t[2]), t[3] if len(t) > 3 else "run"))
            except ValueError:
                pass
    R = Route()
    R.path = path
    R.name = os.path.basename(path)
    R.map = mp
    R.pts = pts
    R.zpts = None
    zp = path + ".z.tsv"
    if os.path.exists(zp):
        zs = []
        cx, cy, cz = 1, 2, 5
        for ln in open(zp, encoding="utf-8", errors="replace"):
            t = ln.rstrip("\n").split("\t")
            if not t or not t[0]:
                continue
            if t[0] == "n":
                # header: mesh routes have "wz", the harbour builder writes "z"
                cz = t.index("wz") if "wz" in t else (t.index("z") if "z" in t else 5)
                cx = t.index("mapx") if "mapx" in t else 1
                cy = t.index("mapy") if "mapy" in t else 2
                continue
            try:
                zs.append((float(t[cx]), float(t[cy]), float(t[cz])))
            except (ValueError, IndexError):
                pass
        if len(zs) == len(pts):
            R.zpts = [q[2] for q in zs]
        elif zs:
            # match by position
            R.zpts = []
            for (mx, my, _) in pts:
                q = min(zs, key=lambda r: (r[0] - mx) ** 2 + (r[1] - my) ** 2)
                R.zpts.append(q[2])
    return R


def sample_route(R, M):
    """Samples every SAMPLE yd: seg index, world x y, map x y, heading (map deg), world unit vector,
    z guess, (v2) arc length from the route start (yd)."""
    S = []
    W_ = [m2w(M, p[0], p[1]) for p in R.pts]
    R.length = 0.0
    carry = 0.0
    for s in range(len(R.pts) - 1):
        ax, ay = W_[s]
        bx, by = W_[s + 1]
        L = math.hypot(bx - ax, by - ay)
        if L < 1e-6:
            continue
        dmx = (R.pts[s + 1][0] - R.pts[s][0]) * M.sx
        dmy = (R.pts[s + 1][1] - R.pts[s][1]) * M.sy
        h = (math.degrees(math.atan2(dmy, dmx)) + 360.0) % 360.0
        ux, uy = (bx - ax) / L, (by - ay) / L
        za = zb = None
        if R.zpts is not None:
            za, zb = R.zpts[s], R.zpts[s + 1]
        t = carry
        while t < L - 1e-9:
            f = t / L
            x = ax + (bx - ax) * f
            y = ay + (by - ay) * f
            mx, my = w2m(M, x, y)
            zg = None if za is None else za + (zb - za) * f
            S.append((s, x, y, mx, my, h, ux, uy, zg, R.length + t))
            t += SAMPLE
        carry = t - L
        R.length += L
    if len(R.pts) >= 2 and S:
        # the end point itself
        s = len(R.pts) - 2
        while s > 0 and math.hypot(W_[s + 1][0] - W_[s][0], W_[s + 1][1] - W_[s][1]) < 1e-6:
            s -= 1
        x, y = W_[-1]
        last = S[-1]
        zg = None if R.zpts is None else R.zpts[-1]
        S.append((s, x, y, R.pts[-1][0], R.pts[-1][1], last[5], last[6], last[7], zg, R.length))
    return S


def _cands(W, x, y, rmax=2):
    """standable floors of the sample's cell and of the cells up to rmax rings around it:
    (list of floors, list of their ring numbers); per 0.5 yd height band only the floor
    of the nearest ring is kept"""
    i0 = int(math.floor((x - W.x0) / W.c))
    j0 = int(math.floor((y - W.y0) / W.c))
    best = {}
    for r in range(0, rmax + 1):
        for di in range(-r, r + 1):
            for dj in range(-r, r + 1):
                if max(abs(di), abs(dj)) != r:
                    continue
                i, j = i0 + di, j0 + dj
                if i < 0 or j < 0 or i >= W.nci or j >= W.ncj:
                    continue
                cc = i * W.ncj + j
                for k in range(W.cs[cc], W.cs[cc + 1]):
                    if W.ff[k] & 1:
                        band = int(math.floor(W.fz[k] * 2.0))
                        if band not in best:
                            best[band] = (int(k), r)
    out = sorted(best.values(), key=lambda t: W.fz[t[0]])
    return [t[0] for t in out], [t[1] for t in out]


def choose_floors(W, S):
    """Floor node per sample. With z guesses (mesh routes): the standable floor nearest to the
    guess. Without (hand routes): the chain of floors with the fewest impossible height changes
    (Viterbi over the standable floors within 2 cells of each sample, 0.6 per ring away; a step
    of up to 1.2 yd between samples 0.5 yd apart is free, a drop costs 3 + 0.5 per yd, a climb
    costs 20 + its height, an isolated floor costs 0.5, a floor more than 1.5 yd under water (a
    canal bed) costs 10). A sample is ambiguous when another floor more than 2 yd higher or
    lower allows a chain within AMB_MARGIN of the best.
    (v2) Returns also the alternative chains: for every ambiguous (sample, floor) the cheapest
    chain through that floor (forward and backward pointers of the Viterbi), deduplicated,
    at most MAX_ALTS, cheapest first: list of dict(K, cost (more than the best), q_from, q_to
    (the samples where it differs from the best chain))."""
    n = len(S)
    K = np.full(n, -1, np.int64)
    amb = np.zeros(n, bool)
    off = np.zeros(n, np.int64)
    if n == 0:
        return K, amb, off, "none", []
    if S[0][8] is not None:
        for q, smp in enumerate(S):
            cand, rr = _cands(W, smp[1], smp[2])
            if cand:
                a = min(range(len(cand)), key=lambda t: abs(W.fz[cand[t]] - smp[8]) + 0.3 * rr[t])
                if abs(W.fz[cand[a]] - smp[8]) <= 2.5:
                    K[q] = cand[a]
                    off[q] = rr[a]
        return K, amb, off, "z file", []
    C = []
    RING = {}
    for smp in S:
        cand, rr = _cands(W, smp[1], smp[2])
        C.append(cand)
        for k, r in zip(cand, rr):
            RING[k] = r
    INF = 1e18

    def trans(z1, z2):
        dz = z2 - z1
        if abs(dz) <= 1.2:
            return 0.0
        if dz < 0:
            return 3.0 + 0.5 * (-dz)
        return 20.0 + dz

    DEEP = {}

    def ncost(k):
        if k not in DEEP:
            DEEP[k] = 10.0 if _is_deep_py(W, int(W.fcell[k]), k) else 0.0
        return (0.5 if W.mask[k] == 0 else 0.0) + 0.6 * RING.get(k, 0) + DEEP[k]
    # forward
    f = []
    back = []
    prev_c = None
    prev_f = None
    for q in range(n):
        cq = C[q]
        if not cq:
            f.append([])
            back.append([])
            continue
        fq, bq = [], []
        for k in cq:
            if prev_c:
                best, arg = INF, -1
                for a, kp in enumerate(prev_c):
                    v = prev_f[a] + trans(W.fz[kp], W.fz[k])
                    if v < best:
                        best, arg = v, a
                fq.append(best + ncost(k))
                bq.append(arg)
            else:
                fq.append(ncost(k) + (5.0 if q > 0 else 0.0))
                bq.append(-1)
        f.append(fq)
        back.append(bq)
        prev_c, prev_f = cq, fq
    # backward costs and pointers
    g = [None] * n
    gn = [None] * n
    nxt_c, nxt_g = None, None
    for q in range(n - 1, -1, -1):
        cq = C[q]
        if not cq:
            g[q] = []
            gn[q] = []
            continue
        gq, nq = [], []
        for k in cq:
            if nxt_c:
                best, arg = INF, -1
                for a, kn in enumerate(nxt_c):
                    v = nxt_g[a] + trans(W.fz[k], W.fz[kn]) + ncost(kn)
                    if v < best:
                        best, arg = v, a
                gq.append(best)
                nq.append(arg)
            else:
                gq.append(5.0 if q < n - 1 else 0.0)
                nq.append(-1)
        g[q] = gq
        gn[q] = nq
        nxt_c, nxt_g = cq, gq
    # best chain by backtracking from the last sample with candidates
    q = n - 1
    while q >= 0 and not C[q]:
        q -= 1
    if q < 0:
        return K, amb, off, "found", []
    a = int(np.argmin(f[q]))
    while q >= 0:
        if not C[q]:
            q -= 1
            while q >= 0 and not C[q]:
                q -= 1
            if q < 0:
                break
            a = int(np.argmin(f[q]))
            continue
        K[q] = C[q][a]
        a = back[q][a]
        q -= 1
        if a < 0:
            while q >= 0 and not C[q]:
                q -= 1
            if q >= 0:
                a = int(np.argmin(f[q]))
    alts = {}
    for q in range(n):
        if K[q] < 0 or len(C[q]) < 2:
            continue
        tot = [f[q][a] + g[q][a] for a in range(len(C[q]))]
        best = min(tot)
        zc = W.fz[K[q]]
        for a, k in enumerate(C[q]):
            if abs(W.fz[k] - zc) > 2.0 and tot[a] <= best + AMB_MARGIN:
                amb[q] = True
                Ka = K.copy()
                Ka[q] = k
                b, qq = back[q][a], q - 1
                while qq >= 0 and b >= 0 and C[qq]:
                    Ka[qq] = C[qq][b]
                    b = back[qq][b]
                    qq -= 1
                b, qq = gn[q][a], q + 1
                while qq < n and b >= 0 and C[qq]:
                    Ka[qq] = C[qq][b]
                    b = gn[qq][b]
                    qq += 1
                diff = np.nonzero(Ka != K)[0]
                if len(diff) == 0:
                    continue
                sig = (tuple(diff.tolist()), tuple(Ka[diff].tolist()))
                dc = tot[a] - best
                if sig not in alts or dc < alts[sig]["cost"]:
                    alts[sig] = dict(K=Ka, cost=float(dc), q_from=int(diff[0]), q_to=int(diff[-1]))
    al = sorted(alts.values(), key=lambda d: (d["cost"], d["q_from"], d["q_to"]))
    # keep per tie region (overlapping stretches) the cheapest chain, the one that leaves the
    # best chain first and the one that rejoins it last; at most MAX_ALTS in all
    regions = []
    for d in al:
        for r in regions:
            if d["q_from"] <= r["hi"] + 2 and d["q_to"] >= r["lo"] - 2:
                r["lo"] = min(r["lo"], d["q_from"])
                r["hi"] = max(r["hi"], d["q_to"])
                r["m"].append(d)
                break
        else:
            regions.append(dict(lo=d["q_from"], hi=d["q_to"], m=[d]))
    keep = []
    for r in regions:
        for d in (r["m"][0], min(r["m"], key=lambda e: (e["q_from"], e["cost"])),
                  max(r["m"], key=lambda e: (e["q_to"], -e["cost"]))):
            if not any(d is e for e in keep):
                keep.append(d)
    keep.sort(key=lambda d: (d["cost"], d["q_from"], d["q_to"]))
    return K, amb, off, "found", keep[:MAX_ALTS]


# ---------------------------------------------------------------- analysis

def blind_set(W, SX, SY, K, H, offsets, dist):
    """slide-model blind runs from every sample on map heading H + offset, for each offset."""
    out = {}
    n = len(SX)
    for o in offsets:
        hh = np.radians(H + o)
        UX = np.ascontiguousarray(-np.sin(hh))
        UY = np.ascontiguousarray(-np.cos(hh))
        code = np.zeros(n, np.int64)
        evd = np.zeros(n)
        ex = np.zeros(n)
        ey = np.zeros(n)
        ez = np.zeros(n)
        dr = np.zeros(n)
        wd = np.zeros(n)
        _blind_many(W.cs, W.fz, W.ff, W.ocs, W.olo, W.ohi, W.wz, W.nci, W.ncj, W.x0, W.y0, W.c,
                    SX, SY, K, UX, UY, float(dist), 1, code, evd, ex, ey, ez, dr, wd)
        out[o] = dict(code=code, evd=evd, ex=ex, ey=ey, ez=ez, dr=dr, wd=wd, ux=UX, uy=UY)
    return out


def hz_kind(code, dr):
    """per-sample hazard: 0 none, 1 fall 3-8, 2 fall 8-20 or void, 3 water, 4 fatal (a fall of
    FATAL yd or more onto a floor, also before water)"""
    k = np.zeros(len(code), np.int64)
    k[(code == R_FALL) & (dr < DROP8)] = 1
    k[((code == R_FALL) & (dr >= DROP8)) | (code == R_VOID)] = 2
    k[code == R_WATER] = 3
    k[((code == R_FALL) | (code == R_WATER)) & (dr >= FATAL) & (dr < 900.0)] = 4
    return k


HZN = {1: "fall3-8", 2: "fall8-20", 3: "water", 4: "fatal"}
CLS72 = {0: "none", 1: "fall3-8", 2: "fall8-20", 3: "water", 4: "fatal"}
VRANK = {"fatal": 0, "exposed": 1, "near": 2, "clear": 3}


def combine(runs, offsets):
    """worst hazard over the offsets per sample; ties go to the first offset (0 first)."""
    hz = np.stack([hz_kind(runs[o]["code"], runs[o]["dr"]) for o in offsets])
    w = np.argmax(hz, axis=0)
    idx = np.arange(hz.shape[1])
    C = dict(hz=hz[w, idx], off=np.array(offsets, float)[w], fails=hz > 0)
    for key in ("code", "evd", "dr", "wd", "ux", "uy"):
        C[key] = np.stack([runs[o][key] for o in offsets])[w, idx]
    return C


def hazard_text(st):
    dr, wd = st["dr"], st["wd"]
    if st["water"]:
        if wd > 0.3:
            return "water (falls %.1f yd into it%s)" % (wd, (", after a fall of %.1f yd" % dr) if dr >= DROP3 else "")
        return "water (walks in%s)" % ((", after a fall of %.1f yd" % dr) if dr >= DROP3 else "")
    if dr >= 900:
        return "void (nothing below in the grid)"
    return "fall %.1f yd" % dr


class Judge(object):
    pass


def judge(W, F, R, M, K):
    """all numbers of one route direction on one chain of floors"""
    S = R.samples
    n = len(S)
    J = Judge()
    J.K = K
    SX = np.array([s[1] for s in S], np.float64)
    SY = np.array([s[2] for s in S], np.float64)
    H = np.array([s[5] for s in S], np.float64)
    ok = K >= 0
    inf = 1e9
    J.dw = np.full(n, inf)
    J.d3 = np.full(n, inf)
    J.d8 = np.full(n, inf)
    J.dw[ok] = F.dw[K[ok]]
    J.d3[ok] = F.d3[K[ok]]
    J.d8[ok] = F.d8[K[ok]]
    offs = (0.0, -CONE, CONE)
    A = blind_set(W, SX, SY, K, H, offs, BLIND_A)
    J.A = combine(A, offs)
    J.A["hx"] = SX + J.A["evd"] * J.A["ux"]
    J.A["hy"] = SY + J.A["evd"] * J.A["uy"]
    B = blind_set(W, SX, SY, K, H, (0.0,), BLIND_B)
    J.B = combine(B, (0.0,))
    J.hz_a = J.A["hz"]
    J.hz_b = J.B["hz"]
    J.nofloor = int((~ok).sum())
    # drops on the route line itself
    od = []
    for q in range(1, n):
        if K[q] >= 0 and K[q - 1] >= 0:
            h = W.fz[K[q - 1]] - W.fz[K[q]]
            if h >= DROP3:
                od.append((h, q))
    J.route_drops = od
    J.route_climbs = [(W.fz[K[q]] - W.fz[K[q - 1]], q) for q in range(1, n)
                      if K[q] >= 0 and K[q - 1] >= 0 and W.fz[K[q]] - W.fz[K[q - 1]] >= DROP3]
    J.min_water = float(np.min(np.where(ok, J.dw, inf))) if ok.any() else inf
    J.min_drop3 = float(np.min(np.where(ok, J.d3, inf))) if ok.any() else inf
    J.min_drop8 = float(np.min(np.where(ok, J.d8, inf))) if ok.any() else inf
    if (J.hz_a == 4).any():
        J.verdict = "fatal"
    elif (J.hz_a > 0).any():
        J.verdict = "exposed"
    elif J.min_water <= 5.0 or J.min_drop3 <= 5.0:
        J.verdict = "near"
    else:
        J.verdict = "clear"
    J.cls72 = int(J.hz_b.max()) if n else 0
    J.st_a = stretches(R, S, J.hz_a, J.A, M, offs)
    J.st_b = stretches(R, S, J.hz_b, J.B, M, (0.0,))
    return J


def judge_key(J):
    return (VRANK[J.verdict], -int(J.hz_a.max() if len(J.hz_a) else 0), -int((J.hz_a > 0).sum()),
            -J.cls72, -int((J.hz_b > 0).sum()), min(J.min_water, 1e8), min(J.min_drop3, 1e8))


def stretches(R, S, hz, C, M, offs, limit=50):
    out = []
    n = len(hz)
    q = 0
    while q < n:
        if hz[q] == 0:
            q += 1
            continue
        a = q
        while q < n and hz[q] > 0:
            q += 1
        b = q - 1
        seg = hz[a:b + 1]
        worst = int(seg.max())
        qs = [t for t in range(a, b + 1) if hz[t] == worst]
        qw = min(qs, key=lambda t: (C["evd"][t], t))
        failed = sorted(set(float(offs[i]) for t in range(a, b + 1) for i in range(len(offs)) if C["fails"][i, t]))
        st = dict(q_from=a, q_to=b, p_from=S[a][0] + 1, p_to=S[b][0] + 2, m_from=(S[a][3], S[a][4]),
                  m_to=(S[b][3], S[b][4]), length=(b - a + 1) * SAMPLE, cls=worst, hazard=HZN[worst],
                  evd=float(C["evd"][qw]), dr=float(C["dr"][qw]), wd=float(C["wd"][qw]),
                  water=bool(C["code"][qw] == R_WATER),
                  heading=float(S[qw][5]), off=float(C["off"][qw]), offs_failed=failed, q_worst=qw,
                  dr_max=float(max([C["dr"][t] for t in range(a, b + 1) if hz[t] in (1, 2, 4)] or [0.0])))
        if "hx" in C:
            hmx, hmy = w2m(M, C["hx"][qw], C["hy"][qw])
            st["hz_at"] = (hmx, hmy)
            hr = math.radians(S[qw][5])
            dx = (hmx - S[qw][3]) * M.sx
            dy = (hmy - S[qw][4]) * M.sy
            st["along"] = math.cos(hr) * dx + math.sin(hr) * dy
            st["cross"] = math.cos(hr) * dy - math.sin(hr) * dx     # > 0: on the right (map y down)
        out.append(st)
        if len(out) >= limit:
            break
    return out


def orig_p(R, p):
    """point number in the source file of a reversed route"""
    return len(R.pts) - p + 1


def fmt_stretch(R, st, with_heading=True):
    s = "p%d-p%d" % (st["p_from"], st["p_to"])
    if getattr(R, "reversed_of", None):
        s += " (= p%d-p%d of %s)" % (orig_p(R, st["p_from"]), orig_p(R, st["p_to"]), os.path.basename(R.reversed_of))
    s += " %.4f,%.4f..%.4f,%.4f %.1fyd %s: %s after %.1fyd" % (
        st["m_from"][0], st["m_from"][1], st["m_to"][0], st["m_to"][1], st["length"], st["hazard"],
        hazard_text(st), st["evd"])
    if with_heading:
        s += " heading %03.0f%s" % (st["heading"] % 360, "" if st["off"] == 0 else "%+.0f" % st["off"])
        if len(st["offs_failed"]) > 1 or (st["offs_failed"] and st["offs_failed"][0] != st["off"]):
            s += " (fails at %s)" % "/".join("%+.0f" % o if o else "0" for o in st["offs_failed"])
    return s


def cure_line(R, J, st):
    """a first idea of the cure for one stretch (one line)"""
    rd = [h for (h, q) in J.route_drops if st["q_from"] - 2 <= q <= st["q_to"] + 6]
    rc = [h for (h, q) in J.route_climbs if st["q_from"] - 2 <= q <= st["q_to"] + 6]
    hz = st["hazard"] if st["hazard"] != "fatal" else "fall %.0f yd" % st["dr"]
    if rc and getattr(R, "unit", None) is not None and R.unit.direction == "back":
        return "this way back climbs a %.1f yd ledge (the way in drops there): give the launcher an own _back file that goes round by stairs" % max(rc)
    if rd:
        if getattr(R, "unit", None) is not None and R.unit.direction == "back" and R.unit.how == "reversed":
            return "the way in drops %.1f yd here, so the reversed way back would have to climb it: give the launcher an own _back file that goes round (other stairs)" % max(rd)
        return "the line itself goes down a %.1f yd ledge here: find a way down by stairs or a ramp; if there is none, report it (rule 1: no walking to make it safe)" % max(rd)
    lat = abs(st.get("cross", 0.0))
    along = st.get("along", 0.0)
    if lat < 0.6 and st["off"] == 0:
        return "the line heads straight at the %s %.1f yd ahead (heading %03.0f): turn earlier / a wider bend so that no heading within 15 deg points at it closer than 3.5 yd" % (
            hz, max(along, st["evd"]), st["heading"] % 360)
    side = "right" if st.get("cross", 0.0) > 0 else "left"
    other = "left" if side == "right" else "right"
    need = max(0.5, math.ceil((1.3 - lat + (3.5 - st["evd"]) * math.sin(math.radians(CONE))) * 2.0) / 2.0)
    return "move p%d-p%d about %.1f yd to the %s (the %s is %.1f yd to the %s of the line)" % (
        max(1, st["p_from"] - 1), st["p_to"] + 1, need, other, hz, lat, side)


def analyse(W, F, R, M, logidx=None):
    S = R.samples
    K, amb, off, src, alts = choose_floors(W, S)
    R.amb, R.floor_src = amb, src
    chains = [dict(name="best", K=K, cost=0.0, q_from=None, q_to=None)]
    for i, A in enumerate(alts):
        chains.append(dict(name="alt%d" % (i + 1), K=A["K"], cost=A["cost"], q_from=A["q_from"], q_to=A["q_to"]))
    for ch in chains:
        ch["J"] = judge(W, F, R, M, ch["K"])
    # walk logs
    R.logs = logidx.logs_for(R, M) if logidx is not None else []
    R.floor_log = "no log" if logidx is not None else "-"
    use = list(chains)
    notes = []
    if R.logs:
        cdb = chain_drops(W, S, K)
        res = [agree(cdb, L["drops"], -1e9, 1e9) for L in R.logs]
        nag = sum(1 for r in res if r[0])
        logs_s = ", ".join(L["name"] for L in R.logs[:3]) + (" +%d" % (len(R.logs) - 3) if len(R.logs) > 3 else "")
        if nag * 2 >= len(res) and nag > 0:
            nd = sum(len(L["drops"]) for L in R.logs[:1])
            R.floor_log = "log agrees (%s; %d drop(s) in the first log)" % (logs_s, nd)
        else:
            r0 = [r for r in res if not r[0]][0]
            bits = ["chain drop %.1f yd at p%d not in the log" % (d[1], S[d[2]][0] + 1) for d in r0[1][:2]] + \
                   ["log drop %.1f yd (%d ms) at p%d not in the chain" % (e["h"], e["ms"], S[e["q"]][0] + 1) for e in r0[2][:2]]
            R.floor_log = "log disagrees (%s: %s)" % (logs_s, "; ".join(bits))
        # floor ties: the logs decide where they can
        for ch in chains[1:]:
            lo = S[ch["q_from"]][9] - 3.0
            hi = S[ch["q_to"]][9] + 3.0
            cda = chain_drops(W, S, ch["K"])
            ab = sum(1 for L in R.logs if agree(cdb, L["drops"], lo, hi)[0])
            aa = sum(1 for L in R.logs if agree(cda, L["drops"], lo, hi)[0])
            nl = len(R.logs)
            okb = ab * 2 >= nl and ab > 0
            oka = aa * 2 >= nl and aa > 0
            if okb and not oka:
                ch["log"] = "log rules it out"
                use = [c for c in use if c is not ch]
            elif oka and not okb:
                ch["log"] = "log confirms it, not the best chain"
                if chains[0] in use:
                    use = [c for c in use if c is not chains[0]]
            else:
                ch["log"] = "log does not decide"
            notes.append("%s p%d-p%d: %s" % (ch["name"], S[ch["q_from"]][0] + 1, S[ch["q_to"]][0] + 2, ch["log"]))
        if not use:
            use = list(chains)
    elif len(chains) > 1:
        for ch in chains[1:]:
            ch["log"] = "no log" if logidx is not None else "-"
    pick = min(use, key=lambda c: judge_key(c["J"]))
    J = pick["J"]
    R.chains, R.J, R.pick = chains, J, pick
    R.K = J.K
    R.dw, R.d3, R.d8 = J.dw, J.d3, J.d8
    R.hz_a, R.hz_b = J.hz_a, J.hz_b
    R.st_a, R.st_b = J.st_a, J.st_b
    res = {}
    u = getattr(R, "unit", None)
    res["group"] = u.group if u else "-"
    res["route"] = u.route if u else R.name
    res["direction"] = u.direction if u else "as file"
    res["walked_as"] = u.walked_as if u else rel(R.path)
    res["launchers"] = (", ".join(u.launchers) or "-") if u else "-"
    res["file"] = rel(R.path)
    res["verdict"] = J.verdict
    res["worst_a"] = HZN.get(int(J.hz_a.max()) if len(J.hz_a) else 0, "-")
    fo = sorted(set(o for st in J.st_a for o in st["offs_failed"]))
    res["cone_fail"] = "/".join("%+.0f" % o if o else "0" for o in fo) or "-"
    for nm, cl in (("water", 3), ("fall3", 1), ("fall8", 2), ("fatal", 4)):
        res["a_%s_yd" % nm] = float((J.hz_a == cl).sum()) * SAMPLE
    res["a_max_fall"] = float(max([st["dr_max"] for st in J.st_a] or [0.0]))
    res["stretches_a"] = " | ".join(fmt_stretch(R, st) for st in J.st_a[:4]) + (" | +%d more" % (len(J.st_a) - 4) if len(J.st_a) > 4 else "") or "-"
    res["cure"] = " | ".join(cure_line(R, J, st) for st in J.st_a[:2]) or "-"
    res["verdict_72"] = CLS72[J.cls72]
    res["b_water_yd"] = float((J.hz_b == 3).sum()) * SAMPLE
    res["b_fall3_yd"] = float(((J.hz_b == 1) | (J.hz_b == 2) | (J.hz_b == 4)).sum()) * SAMPLE
    res["b_fatal_yd"] = float((J.hz_b == 4).sum()) * SAMPLE
    bm = [float(J.B["dr"][q]) for q in range(len(S)) if J.hz_b[q] in (1, 2, 4) or (J.hz_b[q] == 3 and J.B["dr"][q] >= 3)]
    res["b_max_fall"] = max(bm) if bm else 0.0
    res["b_first"] = fmt_stretch(R, J.st_b[0], False) if J.st_b else "-"

    def where(arr):
        ok = J.K >= 0
        if not ok.any():
            return 1e9, "-"
        q = int(np.argmin(np.where(ok, arr, 1e9)))
        if arr[q] >= 1e9:
            return 1e9, "-"
        return float(arr[q]), "p%d %.4f,%.4f" % (S[q][0] + 1, S[q][3], S[q][4])
    res["min_water"], res["min_water_at"] = where(J.dw)
    res["min_drop3"], res["min_drop3_at"] = where(J.d3)
    res["min_drop8"], res["min_drop8_at"] = where(J.d8)
    od = J.route_drops
    res["route_drops"] = "-" if not od else "%d, max %.1f yd at p%d %.4f,%.4f" % (
        len(od), max(od)[0], S[max(od)[1]][0] + 1, S[max(od)[1]][3], S[max(od)[1]][4])
    fs = src
    n = len(S)
    if J.nofloor:
        fs += " (%d of %d samples no floor)" % (J.nofloor, n)
    na = int(amb.sum())
    if na:
        fs += " (ambiguous %.0f%%)" % (100.0 * na / max(n, 1))
    res["floor_source"] = fs
    if len(chains) > 1:
        res["floor_chains"] = "; ".join("%s p%d-p%d z %s->%s (+%.2f) %s" % (
            c["name"], S[c["q_from"]][0] + 1, S[c["q_to"]][0] + 2,
            _zr(W, chains[0]["K"], c["q_from"], c["q_to"]), _zr(W, c["K"], c["q_from"], c["q_to"]), c["cost"],
            "%s%s" % (c["J"].verdict, (", " + c.get("log", "")) if c.get("log") else "")) for c in chains[1:])
    else:
        res["floor_chains"] = "-"
    res["floor_judged"] = pick["name"] if len(chains) > 1 else "only"
    res["floor_log"] = R.floor_log
    res["length_yd"] = R.length
    res["points"] = len(R.pts)
    R.res = res
    return res


def _zr(W, K, a, b):
    zs = [W.fz[K[q]] for q in range(a, b + 1) if K[q] >= 0]
    if not zs:
        return "-"
    return "%.1f" % float(np.median(zs))


TSV_COLS = ["group", "route", "direction", "walked_as", "launchers", "verdict", "worst_a", "cone_fail",
            "a_water_yd", "a_fall3_yd", "a_fall8_yd", "a_fatal_yd", "a_max_fall", "stretches_a", "cure",
            "verdict_72", "b_water_yd", "b_fall3_yd", "b_fatal_yd", "b_max_fall", "b_first",
            "min_water", "min_water_at", "min_drop3", "min_drop3_at", "min_drop8", "min_drop8_at",
            "route_drops", "floor_source", "floor_chains", "floor_judged", "floor_log", "length_yd", "points", "file"]


def tsv_line(R):
    out = []
    for c in TSV_COLS:
        v = R.res[c]
        if isinstance(v, float):
            out.append("-" if v >= 1e8 else ("%.1f" % v))
        else:
            out.append(str(v).replace("\t", " "))
    return "\t".join(out)


def sort_key(R):
    r = R.res
    return (VRANK[r["verdict"]], -int(R.hz_a.max() if len(R.hz_a) else 0),
            -(r["a_water_yd"] + r["a_fall3_yd"] + r["a_fall8_yd"] + r["a_fatal_yd"]),
            -CLS_ORDER[r["verdict_72"]], min(r["min_water"], 1e8), min(r["min_drop3"], 1e8),
            r["group"], r["route"], r["direction"], r["walked_as"])


CLS_ORDER = {"none": 0, "fall3-8": 1, "fall8-20": 2, "water": 3, "fatal": 4}


# ---------------------------------------------------------------- walk logs (floor check)

def chain_drops(W, S, K):
    """drops of 1.2 yd or more between neighbour samples of a floor chain, merged when closer
    than 1 yd: list of [arc yd, height, sample]"""
    out = []
    for q in range(1, len(S)):
        if K[q] >= 0 and K[q - 1] >= 0:
            dz = W.fz[K[q - 1]] - W.fz[K[q]]
            if dz >= 1.2:
                if out and S[q][9] - out[-1][0] <= 1.0:
                    out[-1][1] += dz
                else:
                    out.append([S[q][9], dz, q])
    return out


def agree(cd, ld, lo, hi):
    """do the chain's drops and the log's drops tell the same story between arc lo and hi?"""
    miss_c = [d for d in cd if lo <= d[0] <= hi and d[1] >= 2.5 and
              not any(abs(e["s"] - d[0]) <= 3.0 and e["h"] >= 1.0 for e in ld)]
    miss_l = [e for e in ld if lo <= e["s"] <= hi and e["h"] >= 2.5 and
              not any(abs(d[0] - e["s"]) <= 3.0 and d[1] >= 1.2 for d in cd)]
    return (not miss_c and not miss_l), miss_c, miss_l


def _polyline_yd(R, M):
    P = np.array([[p[0] * M.sx, p[1] * M.sy] for p in R.pts], np.float64)
    seg = P[1:] - P[:-1]
    L = np.hypot(seg[:, 0], seg[:, 1])
    cum = np.concatenate([[0.0], np.cumsum(L)])
    return P, seg, L, cum


def project(R, M, xy):
    """(distance to the route line, arc length) for map points xy (n x 2)"""
    P, seg, L, cum = _polyline_yd(R, M)
    Q = np.asarray(xy, np.float64) * np.array([M.sx, M.sy])
    if len(Q) == 0:
        return np.zeros(0), np.zeros(0)
    good = L > 1e-9
    A = P[:-1][good]
    D = seg[good]
    LL = L[good]
    C0 = cum[:-1][good]
    rel_ = Q[:, None, :] - A[None, :, :]
    t = np.clip((rel_ * D[None, :, :]).sum(2) / (LL ** 2)[None, :], 0.0, 1.0)
    pr = A[None, :, :] + t[:, :, None] * D[None, :, :]
    d = np.hypot(Q[:, None, 0] - pr[:, :, 0], Q[:, None, 1] - pr[:, :, 1])
    j = np.argmin(d, axis=1)
    idx = np.arange(len(Q))
    return d[idx, j], C0[j] + t[idx, j] * LL[j]


def read_walk_csv(path):
    rows = []
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return rows
    for ln in fh:
        t = ln.strip().split(",")
        if len(t) < 10 or t[0] == "ms":
            continue
        try:
            rows.append((float(t[0]), float(t[1]), float(t[2]), int(t[5], 16), t[9]))
        except ValueError:
            continue
    fh.close()
    return rows


def walk_falls(rows):
    """FALLING runs (flags1 bit 9) of a walk2 csv with the character displacing: list of dict
    (x, y at the start, ms, jump, h = the fall height the airtime gives: no jump 0.5 g t^2,
    after a jump ((g t - v)^2 - v^2) / 2g)"""
    out = []
    n = len(rows)
    q = 0
    while q < n:
        if not (rows[q][3] & 0x200):
            q += 1
            continue
        a = q
        while q < n and (rows[q][3] & 0x200):
            q += 1
        t1 = rows[q][0] if q < n else rows[q - 1][0]
        ms = t1 - rows[a][0]
        moved = math.hypot((rows[min(q, n - 1)][1] - rows[a][1]) * 17.7, (rows[min(q, n - 1)][2] - rows[a][2]) * 11.8)
        if moved < 0.05:
            continue
        jump = any("J" in rows[t][4] for t in range(max(0, a - 6), min(n, q)) if rows[a][0] - rows[t][0] <= 300.0)
        ts = ms / 1000.0
        if jump:
            h = ((GRAV * ts - JUMPV) ** 2 - JUMPV ** 2) / (2.0 * GRAV) if GRAV * ts > JUMPV else -1.0
        else:
            h = 0.5 * GRAV * ts * ts
        out.append(dict(x=rows[a][1], y=rows[a][2], ms=ms, jump=jump, h=h))
    return out


class LogIndex(object):
    """successful walks of the hand routes, from the menu logs named in report_inputs.txt"""

    def __init__(self, menu_logs):
        self.walks = []          # (kind, in file, walked file, csv path, menu log)
        rx_head = re.compile(r"route_talk v\d+ npc=(\d+) route=(\S+)")
        rx_bf = re.compile(r"backfile=(\S+)")
        rx_wb = re.compile(r"way back: (\S+)")
        rx_in = re.compile(r"route in: result=arrived .*log=(\S+)")
        rx_bk = re.compile(r"route back: result=arrived .*log=(\S+)")
        for ml in menu_logs:
            cur_in = cur_back = None
            try:
                lines = open(ml, encoding="utf-8", errors="replace").read().split("\n")
            except OSError:
                continue
            for ln in lines:
                m = rx_head.search(ln)
                if m:
                    cur_in = _norm(m.group(2))
                    b = rx_bf.search(ln)
                    cur_back = _norm(b.group(1)) if b else None
                    continue
                m = rx_wb.search(ln)
                if m:
                    cur_back = _norm(m.group(1))
                    continue
                m = rx_in.search(ln)
                if m and cur_in:
                    self.walks.append(("in", cur_in, cur_in, _csv_path(m.group(1)), ml))
                    continue
                m = rx_bk.search(ln)
                if m and cur_in and cur_back:
                    self.walks.append(("back", cur_in, cur_back, _csv_path(m.group(1)), ml))
        self.cache = {}

    def logs_for(self, R, M):
        u = getattr(R, "unit", None)
        if u is None or u.kind != "hand":
            return []
        cands = []
        for (kind, fin, walked, csv, ml) in self.walks:
            if u.direction == "in" and kind == "in" and fin == _norm(R.path):
                cands.append(csv)
            elif u.direction == "back" and kind == "back":
                if u.how == "reversed" and fin == _norm(u.source) and "route_back_" in walked:
                    cands.append(csv)
                elif u.how != "reversed" and walked == _norm(R.path):
                    cands.append(csv)
        out = []
        for csv in sorted(set(cands)):
            if csv not in self.cache:
                rows = read_walk_csv(csv)
                self.cache[csv] = (rows, walk_falls(rows))
            rows, falls = self.cache[csv]
            if len(rows) < 5:
                continue
            xy = np.array([[r[1], r[2]] for r in rows if r[1] > 0])
            d, s = project(R, M, xy)
            if len(d) == 0:
                continue
            fit = float((d <= 1.5).mean())
            if fit < 0.9 or s.max() < 0.85 * R.length or s.min() > max(3.0, 0.15 * R.length):
                continue
            drops = []
            if falls:
                fd, fs = project(R, M, np.array([[f["x"], f["y"]] for f in falls]))
                for f, dd, ss in zip(falls, fd, fs):
                    if dd <= 2.5 and f["h"] >= 1.0:
                        q = int(np.argmin([abs(smp[9] - ss) for smp in R.samples]))
                        drops.append(dict(s=float(ss), h=float(f["h"]), ms=f["ms"], jump=f["jump"], q=q))
            out.append(dict(name=os.path.basename(csv), path=csv, fit=fit, drops=drops))
        return out


def _norm(p):
    p = p.replace("\\", "/")
    if p.startswith("/e/"):
        p = "E:/" + p[3:]
    if not (len(p) > 1 and p[1] == ":"):
        p = os.path.join(PROJ, "wowhelper", p).replace("\\", "/")
    return os.path.normpath(p).replace("\\", "/").lower()


def _csv_path(p):
    return os.path.join(PROJ, "logs", "nav2", os.path.basename(p.replace("\\", "/")))


# ---------------------------------------------------------------- picture

def draw_png(W, F, R, M, out):
    from PIL import Image, ImageDraw
    S = R.samples
    xs = [s[1] for s in S]
    ys = [s[2] for s in S]
    pad = 10.0
    i0 = max(0, int((min(xs) - pad - W.x0) / W.c))
    i1 = min(W.nci - 1, int((max(xs) + pad - W.x0) / W.c))
    j0 = max(0, int((min(ys) - pad - W.y0) / W.c))
    j1 = min(W.ncj - 1, int((max(ys) + pad - W.y0) / W.c))
    ni, nj = i1 - i0 + 1, j1 - j0 + 1
    ok = R.K >= 0
    if not ok.any():
        return
    from scipy.spatial import cKDTree
    P = np.stack([np.array(xs)[ok], np.array(ys)[ok]], 1)
    Z = W.fz[R.K[ok]]
    tree = cKDTree(P)
    ii, jj = np.mgrid[i0:i1 + 1, j0:j1 + 1]
    cx = W.x0 + (ii + 0.5) * W.c
    cy = W.y0 + (jj + 0.5) * W.c
    _, nn = tree.query(np.stack([cx.ravel(), cy.ravel()], 1))
    zref = Z[nn].reshape(ni, nj)
    cells = (ii * W.ncj + jj)
    flat = cells.ravel()
    zr = zref.ravel()
    col = np.zeros((len(flat), 3), np.uint8) + 30
    wz = W.wz[flat]
    wat = np.zeros(len(flat), bool)
    for q in range(len(flat)):
        cc = flat[q]
        a, b = W.cs[cc], W.cs[cc + 1]
        best = -1
        bd = 3.0
        anyst = False
        topbelow = -1e30
        for k in range(a, b):
            z = W.fz[k]
            if z < zr[q] + 2.0 and z > topbelow:
                topbelow = z
            if W.ff[k] & 1:
                anyst = True
                d = abs(z - zr[q])
                if d < bd:
                    bd, best = d, k
        w = wz[q]
        haswater = (not np.isnan(w)) and w > topbelow and w < zr[q] + 2.0
        if best >= 0 and not (haswater and _is_deep_py(W, cc, best)):
            ef = F.eflag[best]
            if ef & 1:
                col[q] = (0, 200, 255)
            elif ef & 4:
                col[q] = (210, 40, 40)
            elif ef & 2:
                col[q] = (235, 150, 40)
            else:
                col[q] = (150, 140, 120)
        elif haswater:
            wat[q] = True
        elif anyst:
            col[q] = (75, 70, 62)
    from scipy import ndimage
    lab, nlab = ndimage.label(wat.reshape(ni, nj), structure=np.ones((3, 3)))
    labf = lab.ravel()
    entl = np.zeros(nlab + 1, bool)
    hit = labf[(labf > 0) & (F.ecell[flat] > 0)]
    entl[hit] = True
    col[wat & entl[labf]] = (60, 120, 220)
    col[wat & ~entl[labf]] = (110, 50, 50)
    img = col.reshape(ni, nj, 3)
    img = img[::-1, ::-1, :]
    f = max(1, min(6, int(2400 / max(ni, nj))))
    H, Wd = ni * f, nj * f
    im = Image.fromarray(img).resize((Wd, H), Image.NEAREST)
    LEG = 78
    canvas = Image.new("RGB", (max(Wd, 1100), H + LEG), (20, 20, 20))
    canvas.paste(im, (0, 0))
    dr = ImageDraw.Draw(canvas)

    def P2(x, y):
        fi_ = (x - W.x0) / W.c - i0
        fj_ = (y - W.y0) / W.c - j0
        return ((nj - fj_) * f, (ni - fi_) * f)
    mxa, mya = w2m(M, W.x0 + i1 * W.c, W.y0 + j1 * W.c)
    mxb, myb = w2m(M, W.x0 + i0 * W.c, W.y0 + j0 * W.c)
    mx_lo, mx_hi = min(mxa, mxb), max(mxa, mxb)
    my_lo, my_hi = min(mya, myb), max(mya, myb)
    step = 0.5 if (mx_hi - mx_lo) < 12 else 1.0
    gx = math.ceil(mx_lo / step) * step
    while gx < mx_hi:
        a = P2(*m2w(M, gx, my_lo))
        b = P2(*m2w(M, gx, my_hi))
        major = abs(gx - round(gx)) < 1e-6
        dr.line([a, b], fill=(200, 200, 200) if major else (90, 90, 90), width=1)
        if major:
            dr.text((a[0] + 2, 2), "%d" % round(gx), fill=(255, 255, 255))
        gx += step
    gy = math.ceil(my_lo / step) * step
    while gy < my_hi:
        a = P2(*m2w(M, mx_lo, gy))
        b = P2(*m2w(M, mx_hi, gy))
        major = abs(gy - round(gy)) < 1e-6
        dr.line([a, b], fill=(200, 200, 200) if major else (90, 90, 90), width=1)
        if major:
            dr.text((2, a[1] + 2), "%d" % round(gy), fill=(255, 255, 255))
        gy += step
    mg = np.minimum(R.dw, R.d3)
    for q in range(len(S) - 1):
        m_ = mg[q]
        c_ = (40, 200, 60) if m_ > 10 else (150, 230, 80) if m_ > 5 else (255, 230, 0) if m_ > 3.5 else \
            (255, 140, 0) if m_ > 2 else (255, 30, 30)
        if R.K[q] < 0:
            c_ = (128, 128, 128)
        dr.line([P2(S[q][1], S[q][2]), P2(S[q + 1][1], S[q + 1][2])], fill=c_, width=3)
    for q in range(len(S)):
        if R.hz_b[q] > 0:
            x, y = P2(S[q][1], S[q][2])
            dr.ellipse([x - 2, y - 2, x + 2, y + 2], outline=(170, 90, 255))
    for q in range(len(S)):
        if R.hz_a[q] > 0:
            x, y = P2(S[q][1], S[q][2])
            dr.ellipse([x - 5, y - 5, x + 5, y + 5], outline=(255, 0, 255), width=2)
            hx, hy = P2(R.J.A["hx"][q], R.J.A["hy"][q])
            dr.line([(x, y), (hx, hy)], fill=(255, 0, 255), width=1)
    x, y = P2(S[0][1], S[0][2])
    dr.text((x + 6, y - 6), "S", fill=(255, 255, 255))
    x, y = P2(S[-1][1], S[-1][2])
    dr.text((x + 6, y - 6), "E", fill=(255, 255, 255))
    t = H + 4
    dr.text((6, t), "%s  %s  %s   water min %s  drop3 min %s" % (R.res["route"], R.res["direction"], R.res["verdict"], _f(R.res["min_water"]), _f(R.res["min_drop3"])), fill=(255, 255, 255))
    dr.text((6, t + 14), "floor at route level: tan=floor  cyan=floor edge into water  orange=edge of a 3-8 yd drop  red=edge of an 8+ yd drop  dark=other level", fill=(230, 230, 230))
    dr.text((6, t + 28), "blue=enterable water  brown-red=water nobody can get into from here (behind walls)  grey-black=nothing", fill=(230, 230, 230))
    dr.text((6, t + 42), "route colour = margin to water or a 3+ yd drop: red <2  orange <3.5  yellow <5  light green <10  green >=10 yd  grey=no floor", fill=(230, 230, 230))
    dr.text((6, t + 56), "magenta ring + line = a 3.5 yd blind run (heading +-%g deg) ends in water / a 3+ yd fall at the line's end   violet dot = a 72 yd run does" % CONE, fill=(230, 230, 230))
    canvas.save(out)


def _is_deep_py(W, cc, k):
    w = W.wz[cc]
    if np.isnan(w):
        return False
    z = W.fz[k]
    if w - z <= SWIM:
        return False
    for q in range(W.cs[cc], W.cs[cc + 1]):
        if W.fz[q] > z + 0.05 and W.fz[q] < w:
            return False
    return True


def _f(v):
    return "-" if v >= 1e8 else "%.1f" % v


# ---------------------------------------------------------------- point mode

def pick_node(W, x, y, z=None):
    cand, rr = _cands(W, x, y)
    if not cand:
        return -1, "no standable floor within 0.8 yd"
    if z is not None:
        k = min(cand, key=lambda q: abs(W.fz[q] - z))
        return k, "floor nearest to z %.2f: %.2f" % (z, W.fz[k])
    sky = [q for q in cand if W.ff[q] & 2]
    k = min(sky or cand, key=lambda q: W.fz[q])
    return k, "%s floor z %.2f" % ("lowest open-sky" if sky else "lowest", W.fz[k])


def point_report(W, M, mx, my, z, headings, F=None):
    x, y = m2w(M, mx, my)
    if F is None:
        F = compute_fields(W, [(x, y)])
    k, how = pick_node(W, x, y, z)
    lines = ["point %.4f,%.4f: %s" % (mx, my, how)]
    if k < 0:
        return lines, None
    lines.append("  margin: water %s yd, drop>=3 %s yd, drop>=8 %s yd (walking distance on the grid, cap %.0f)"
                 % (_f(F.dw[k]), _f(F.d3[k]), _f(F.d8[k]), CAP))
    rows = []
    for h in headings:
        ux, uy = heading_to_world(h)
        for dist in (BLIND_A, BLIND_B):
            for slide in (0, 1):
                r = _blind(W.cs, W.fz, W.ff, W.ocs, W.olo, W.ohi, W.wz, W.nci, W.ncj, W.x0, W.y0, W.c,
                           x, y, k, ux, uy, float(dist), slide)
                emx, emy = w2m(M, r[2], r[3])
                rows.append((h, dist, slide, r))
                extra = ""
                if r[0] in (R_FALL, R_VOID):
                    extra = "  drop %.1f" % r[5]
                elif r[0] == R_WATER:
                    extra = "  falls %.1f into the water%s" % (r[6], ("  after a fall of %.1f" % r[5]) if r[5] >= DROP3 else "")
                lines.append("  heading %5.1f  run %4.1f yd  %-5s -> %-7s at %5.1f yd  end %.4f,%.4f z %.2f%s" % (
                    h, dist, "slide" if slide else "stop", RNAME[r[0]], r[1], emx, emy, r[4], extra))
    return lines, rows


# ---------------------------------------------------------------- units: a route file walked one way

class Unit(object):
    def __init__(self, group, kind, route, direction, path, how, source=None, launchers=(), walked=True, note=""):
        self.group = group            # report group (hand / hand, no launcher / plan folder name)
        self.kind = kind              # hand / plan / file
        self.route = route            # display name of the route (the way-in file)
        self.direction = direction    # in / back
        self.path = path              # the file holding the points (for "reversed": the source file)
        self.how = how                # file / back file / reversed / rev file
        self.source = source or path  # the way-in file this direction belongs to
        self.launchers = list(launchers)
        self.walked = walked          # False: nothing walks this direction (judged anyway)
        self.note = note

    @property
    def walked_as(self):
        if self.how == "reversed":
            return "%s reversed%s" % (os.path.basename(self.path), "" if self.walked else " (not walked by anything)")
        if self.how == "back file":
            return "%s (way-back file of the launcher)" % os.path.basename(self.path)
        if self.how == "rev file":
            return "%s (the plan's _rev file)" % os.path.basename(self.path)
        return os.path.basename(self.path) + ("" if self.walked else " (no launcher walks it)")


RX_RT = re.compile(r"route_talk\.sh\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)((?:\s+\d+:[0-9.]+:[0-9.]+)*)")
RX_BF = re.compile(r"ROUTE_TALK_BACKFILE=(\S+)")


def parse_launcher(path):
    """route_talk.sh calls of a launcher: list of dict(npc, in_file, back_file or None, extra)."""
    out = []
    for ln in open(path, encoding="utf-8", errors="replace"):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        m = RX_RT.search(s)
        if not m:
            continue
        b = RX_BF.search(s)
        out.append(dict(npc=m.group(1), in_file=_wh(m.group(4)), back_file=_wh(b.group(1)) if b else None,
                        extra=[e.split(":")[0] for e in m.group(5).split()], launcher=path))
    return out


def _wh(p):
    """a path as the launchers write it (relative to wowhelper/) -> absolute, / separators"""
    p = p.strip("'\"")
    if len(p) > 1 and p[1] == ":":
        return os.path.normpath(p).replace("\\", "/")
    if p.startswith("/e/"):
        return os.path.normpath("E:/" + p[3:]).replace("\\", "/")
    return os.path.normpath(os.path.join(PROJ, "wowhelper", p)).replace("\\", "/")


def _same(a, b):
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def hand_units(hand_files, launchers):
    """units of the hand routes: the way in (the file) and the way back exactly as
    route_talk.sh walks it (the launcher's ROUTE_TALK_BACKFILE, else the way-in file reversed)."""
    uses = []
    for lp in launchers:
        uses.extend(parse_launcher(lp))
    units, notes = [], []
    files = sorted(set(os.path.normpath(f).replace("\\", "/") for f in hand_files))
    for u in uses:
        if not any(_same(u["in_file"], f) for f in files):
            notes.append("%s walks %s, which is not in report_inputs.txt" % (rel(u["launcher"]), rel(u["in_file"])))
        if u["back_file"] and not any(_same(u["back_file"], f) for f in files):
            notes.append("%s names the way back %s, which is not in report_inputs.txt" % (rel(u["launcher"]), rel(u["back_file"])))
    used_backs = set()
    for f in files:
        b = os.path.basename(f)
        if b.endswith("_back.txt"):
            continue
        mine = [u for u in uses if _same(u["in_file"], f)]
        if not mine:
            units.append(Unit("hand, no launcher", "hand", b, "in", f, "file", walked=False))
            units.append(Unit("hand, no launcher", "hand", b, "back", f, "reversed", source=f, walked=False))
            continue
        by = {}
        for u in mine:
            by.setdefault(u["back_file"] or "", []).append(u)
        multi = len(by) > 1
        for bk in sorted(by):
            ls = sorted(set(os.path.basename(u["launcher"]) for u in by[bk]))
            name = b if not multi else "%s [back: %s]" % (b, os.path.basename(bk) if bk else "reversed")
            units.append(Unit("hand", "hand", name, "in", f, "file", launchers=ls))
            if bk:
                used_backs.add(os.path.normcase(os.path.normpath(bk)))
                units.append(Unit("hand", "hand", name, "back", bk, "back file", source=f, launchers=ls))
            else:
                units.append(Unit("hand", "hand", name, "back", f, "reversed", source=f, launchers=ls))
    for f in files:
        b = os.path.basename(f)
        if b.endswith("_back.txt") and os.path.normcase(os.path.normpath(f)) not in used_backs:
            units.append(Unit("hand, no launcher", "hand", b, "back", f, "file", walked=False,
                              note="a _back file no launcher names"))
    return units, notes


def _has_points(f):
    try:
        with open(f, encoding="utf-8", errors="replace") as fh:
            return any(ln.startswith("p ") for ln in fh)
    except OSError:
        return False


def plan_units(folder):
    files = sorted(glob.glob(os.path.join(folder, "*.txt")) + glob.glob(os.path.join(folder, "plan", "*.txt")))
    files = [os.path.normpath(f).replace("\\", "/") for f in files if _has_points(f)]
    fs = set(files)
    label = os.path.basename(os.path.normpath(folder))
    units = []
    for f in files:
        if f.endswith("_rev.txt"):
            if f[:-8] + ".txt" not in fs:
                units.append(Unit(label, "plan", os.path.basename(f), "back", f, "rev file"))
            continue
        b = os.path.basename(f)
        units.append(Unit(label, "plan", b, "in", f, "file"))
        rv = f[:-4] + "_rev.txt"
        if rv in fs:
            units.append(Unit(label, "plan", b, "back", rv, "rev file", source=f))
        else:
            units.append(Unit(label, "plan", b, "back", f, "reversed", source=f, walked=False))
    return units


def read_inputs(path):
    I = dict(launcher=[], hand=[], plan=[], log=[], skip=[])
    for ln in open(path, encoding="utf-8"):
        s = ln.rstrip("\n")
        if not s.strip() or s.lstrip().startswith("#"):
            continue
        t = s.split(None, 2)
        kind = t[0]
        if kind not in I or len(t) < 2:
            raise SystemExit("report_inputs.txt: bad line: %s" % s)
        p = os.path.normpath(os.path.join(PROJ, t[1])).replace("\\", "/")
        I[kind].append((p, t[2] if len(t) > 2 else ""))
    return I


def make_inputs(path):
    """write report_inputs.txt from what is on the disk now (run once; the report then reads only
    this list, so two runs judge the same files)."""
    rd = os.path.join(PROJ, "wowhelper", "hand_1126", "routes")
    L = ["# water_margin v2 --report inputs: a fixed list, written once by --make-inputs (%s)." % time.strftime("%Y-%m-%d %H:%M"),
         "# Paths relative to the project root. Lines:",
         "#   launcher <path>   a launcher; its route_talk.sh call names the way in and (ROUTE_TALK_BACKFILE) the way back",
         "#   hand <path>       a hand route file (way in, _back, _in_pm)",
         "#   plan <folder>     a chase / seek plan folder (its *.txt and plan/*.txt; X.txt + X_rev.txt = way in + way back)",
         "#   log <path>        a menu log; its successful walks (walk2 csv) are the floor evidence",
         "#   skip <path> <why> on disk, deliberately not judged",
         ""]
    for f in sorted(glob.glob(os.path.join(rd, "*.sh"))):
        L.append("launcher %s" % rel(f))
    names = sorted(os.listdir(rd))
    for b in names:
        f = os.path.join(rd, b)
        if not b.endswith(".txt"):
            continue
        if b.endswith("_in.txt") or b.endswith("_back.txt") or b.endswith("_in_pm.txt"):
            L.append("hand %s" % rel(f))
        elif b.endswith("_harbourstart.txt"):
            L.append("skip %s old harbour route kept by hand_routes.tsv, no launcher walks it" % rel(f))
        elif b.endswith("_out.txt"):
            L.append("skip %s no launcher walks it" % rel(f))
        else:
            L.append("skip %s unknown kind" % rel(f))
    logs = os.path.join(PROJ, "logs", "nav2")
    for d in ("chase_1721_1127_054813", "chase_2198_1127_074728", "chase_3518_1127_051138",
              "seek_1423_1126_201115", "seek_1721_x23", "seek_4982_x23", "seek_8666_x23b"):
        if os.path.isdir(os.path.join(logs, d)):
            L.append("plan %s" % rel(os.path.join(logs, d)))
    for f in sorted(glob.glob(os.path.join(logs, "menu_hand*.txt"))):
        L.append("log %s" % rel(f))
    open(path, "w", encoding="utf-8", newline="\n").write("\n".join(L) + "\n")
    return path


# ---------------------------------------------------------------- loading and running

def collect(paths):
    files = []
    for p in paths:
        if os.path.isdir(p):
            for f in sorted(glob.glob(os.path.join(p, "*.txt"))):
                files.append(f)
            pl = os.path.join(p, "plan")
            if os.path.isdir(pl):
                files.extend(sorted(glob.glob(os.path.join(pl, "*.txt"))))
        else:
            files.extend(sorted(glob.glob(p)) or [p])
    return files


def reverse_route(R):
    Q = Route()
    Q.path = R.path
    Q.name = R.name + " reversed"
    Q.map = R.map
    Q.pts = list(reversed(R.pts))
    Q.zpts = None if R.zpts is None else list(reversed(R.zpts))
    Q.reversed_of = R.path
    return Q


def load_unit(u, M):
    R = read_route(u.path, M)
    if u.how == "reversed":
        R = reverse_route(R)
    R.unit = u
    return R


def load_routes(files, M, units=None):
    """routes of plain files (judged as written), or of units (one direction each)"""
    out, skipped = [], []
    items = units if units is not None else [None] * len(files)
    for n_, it in enumerate(items):
        f = it.path if it is not None else files[n_]
        try:
            R = load_unit(it, M) if it is not None else read_route(f, M)
        except OSError as ex:
            skipped.append((f, str(ex)))
            continue
        if len(R.pts) < 2:
            skipped.append((f, "fewer than 2 points"))
            continue
        if R.map is not None and R.map != M.map_id:
            skipped.append((f, "map %d" % R.map))
            continue
        R.samples = sample_route(R, M)
        if not R.samples:
            skipped.append((f, "zero length"))
            continue
        out.append(R)
    return out, skipped


def run_routes(W, M, routes, extra_pts=(), logidx=None):
    pts = []
    for R in routes:
        pts.extend((s[1], s[2]) for s in R.samples)
    pts.extend(extra_pts)
    F = compute_fields(W, pts)
    t0 = time.time()
    for R in routes:
        analyse(W, F, R, M, logidx)
    log("analysed %d route directions, %d samples, %.1f s" % (len(routes), len(pts), time.time() - t0))
    return F


def rel(p):
    try:
        return os.path.relpath(p, PROJ).replace("\\", "/")
    except ValueError:
        return p


def read_hand_routes():
    p = os.path.join(PROJ, "wowhelper", "data", "npcmenu", "hand_routes.tsv")
    rows = {}
    if os.path.exists(p):
        for ln in open(p, encoding="utf-8", errors="replace"):
            t = ln.rstrip("\n").split("\t")
            if len(t) >= 2 and t[0].isdigit():
                rows[t[0]] = t
    return rows


def npc_of(name):
    b = os.path.basename(name)
    if b.startswith("route_"):
        return b.split("_")[1]
    return "-"


# ---------------------------------------------------------------- accept mode (route authors)

def accept_units(paths, back=None):
    """units for --accept: a launcher, or a route file (+ its launcher's way back, or --back, or
    its _rev partner, else the file reversed)"""
    rd = os.path.join(PROJ, "wowhelper", "hand_1126", "routes")
    units = []
    for p in paths:
        p = os.path.normpath(os.path.abspath(p)).replace("\\", "/")
        if not os.path.exists(p):
            raise SystemExit("--accept: not found: %s" % p)
        if p.endswith(".sh"):
            us = parse_launcher(p)
            if not us:
                raise SystemExit("--accept: %s calls no route_talk.sh (nothing to judge)" % p)
            for u in us:
                nm = os.path.basename(u["in_file"])
                units.append(Unit("accept", "hand", nm, "in", u["in_file"], "file", launchers=[os.path.basename(p)]))
                if u["back_file"]:
                    units.append(Unit("accept", "hand", nm, "back", u["back_file"], "back file", source=u["in_file"],
                                      launchers=[os.path.basename(p)]))
                else:
                    units.append(Unit("accept", "hand", nm, "back", u["in_file"], "reversed", source=u["in_file"],
                                      launchers=[os.path.basename(p)]))
            continue
        nm = os.path.basename(p)
        units.append(Unit("accept", "file", nm, "in", p, "file"))
        if back:
            units.append(Unit("accept", "file", nm, "back", os.path.normpath(os.path.abspath(back)).replace("\\", "/"),
                              "back file", source=p))
            continue
        uses = []
        for lp in sorted(glob.glob(os.path.join(rd, "*.sh"))):
            uses.extend(u for u in parse_launcher(lp) if _same(u["in_file"], p))
        rv = p[:-4] + "_rev.txt"
        if uses:
            by = {}
            for u in uses:
                by.setdefault(u["back_file"] or "", []).append(os.path.basename(u["launcher"]))
            units[-1].launchers = sorted(set(sum(by.values(), [])))
            for bk in sorted(by):
                if bk:
                    units.append(Unit("accept", "file", nm, "back", bk, "back file", source=p, launchers=sorted(by[bk])))
                else:
                    units.append(Unit("accept", "file", nm, "back", p, "reversed", source=p, launchers=sorted(by[bk])))
        elif os.path.exists(rv):
            units.append(Unit("accept", "file", nm, "back", rv, "rev file", source=p))
        else:
            units.append(Unit("accept", "file", nm, "back", p, "reversed", source=p))
    return units


def do_accept(W, M, a):
    units = accept_units(a.accept, a.back)
    routes, skipped = load_routes(None, M, units)
    for f, why in skipped:
        print("ACCEPT cannot read %s: %s" % (rel(f), why))
    if skipped or not routes:
        print("RESULT ERROR")
        return 2
    run_routes(W, M, routes)
    bad = 0
    for R in routes:
        J = R.J
        nf = J.nofloor
        n = len(R.samples)
        fail = bool(J.st_a) or nf > 0.02 * n
        bad += fail
        print("ACCEPT %s %s (%s; launcher %s): %s" % (R.res["route"], R.res["direction"], R.res["walked_as"],
                                                     R.res["launchers"], "FAIL" if fail else "PASS"))
        print("  verdict %s, 72 yd run: %s, water margin %s yd, 3+ drop margin %s yd, floors: %s, judged chain: %s" % (
            J.verdict, CLS72[J.cls72], _f(J.min_water), _f(J.min_drop3), R.res["floor_source"], R.res["floor_judged"]))
        if nf > 0.02 * n:
            print("  no floor under %d of %d samples: cannot be judged there" % (nf, n))
        for st in J.st_a:
            print("  stretch " + fmt_stretch(R, st))
            print("    cure: " + cure_line(R, J, st))
        if R.res["floor_chains"] != "-":
            print("  floor ties: " + R.res["floor_chains"])
    print("RESULT %s (%d of %d directions fail)" % ("FAIL" if bad else "PASS", bad, len(routes)))
    return 1 if bad else 0


# ---------------------------------------------------------------- report

def build_report_units(I):
    units, notes = hand_units([p for p, _ in I["hand"]], [p for p, _ in I["launcher"]])
    for p, _ in I["plan"]:
        units.extend(plan_units(p))
    rd = os.path.join(PROJ, "wowhelper", "hand_1126", "routes")
    listed = set(os.path.normcase(os.path.normpath(p)) for k in ("launcher", "hand", "skip") for p, _ in I[k])
    for b in sorted(os.listdir(rd)):
        f = os.path.join(rd, b)
        if (b.endswith(".txt") or b.endswith(".sh")) and os.path.normcase(os.path.normpath(f)) not in listed:
            notes.append("on disk, not in report_inputs.txt (not judged): %s" % rel(f))
    return units, notes


def do_report(W, M, a, outdir=None, pngs=True, inputs=None):
    outdir = outdir or HERE
    inp = inputs or os.path.join(HERE, "report_inputs.txt")
    if not os.path.exists(inp):
        raise SystemExit("no %s: write it once with --make-inputs" % inp)
    I = read_inputs(inp)
    units, notes = build_report_units(I)
    logidx = LogIndex([p for p, _ in I["log"]])
    allr, skipped = load_routes(None, M, units)
    F = run_routes(W, M, allr, logidx=logidx)
    allr.sort(key=sort_key)
    with open(os.path.join(outdir, "report_routes.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(TSV_COLS) + "\n")
        for R in allr:
            f.write(tsv_line(R) + "\n")
    hr = read_hand_routes()
    worst = [R for R in allr if R.res["verdict"] in ("fatal", "exposed")][:10]
    if pngs:
        pngd = os.path.join(outdir, "png")
        os.makedirs(pngd, exist_ok=True)
        for n_, R in enumerate(worst):
            nm = "%02d_%s_%s.png" % (n_ + 1, os.path.splitext(R.res["route"].split(" ")[0])[0], R.res["direction"])
            R.png = "png/" + nm
            draw_png(W, F, R, M, os.path.join(pngd, nm))
    groups = []
    for R in allr:
        if R.res["group"] not in groups:
            groups.append(R.res["group"])
    order = {"hand": 0, "hand, no launcher": 1}
    groups.sort(key=lambda g: (order.get(g, 2), g))
    L = []
    L.append("# water_margin v2 report over the routes in report_inputs.txt")
    L.append("")
    L.append("Written by `water_margin.py --report` (grid %s; inputs `report_inputs.txt`, %d launchers, %d hand files, %d plan folders, %d menu logs). "
             "Offline; nothing was sent to the game. Two runs over the same inputs give the same files." % (
                 os.path.basename(M.grid), len(I["launcher"]), len(I["hand"]), len(I["plan"]), len(I["log"])))
    L.append("")
    L.append("Summary for the account owner (zh-TW): NOTES_water_margin.md. Method: README_water_margin.md.")
    L.append("")
    L.append("Each line = one route walked one way: `in` = the file as written, `back` = the way back exactly as it is walked "
             "(the launcher's ROUTE_TALK_BACKFILE, else the way-in file reversed; for plans the chunk's _rev file). "
             "Verdict (3.5 yd blind run = the x25 watchdog's worst case, slide model, at the segment heading and at +-%g deg): "
             "fatal = some run ends in a fall of %g yd or more; exposed = some run ends in water or a fall of 3 yd or more; "
             "near = neither, but water or a 3+ yd drop within 5 yd walking distance; clear = none of these. "
             "72 yd column = the run without a watchdog (05:59 case), segment heading only: the worst it meets." % (CONE, FATAL))
    L.append("")
    L.append("## Counts")
    L.append("")
    L.append("| group | direction | lines | fatal | exposed | near | clear | 72 yd: fatal / water / fall8-20 / fall3-8 / none | not walked by anything |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    tot = {}
    for g in groups:
        for d in ("in", "back"):
            rs = [R for R in allr if R.res["group"] == g and R.res["direction"] == d]
            if not rs:
                continue
            c = {}
            c7 = {}
            for R in rs:
                c[R.res["verdict"]] = c.get(R.res["verdict"], 0) + 1
                c7[R.res["verdict_72"]] = c7.get(R.res["verdict_72"], 0) + 1
                tk = (d, R.res["verdict"])
                tot[tk] = tot.get(tk, 0) + 1
            nw = sum(1 for R in rs if not R.unit.walked)
            L.append("| %s | %s | %d | %d | %d | %d | %d | %d / %d / %d / %d / %d | %d |" % (
                g, d, len(rs), c.get("fatal", 0), c.get("exposed", 0), c.get("near", 0), c.get("clear", 0),
                c7.get("fatal", 0), c7.get("water", 0), c7.get("fall8-20", 0), c7.get("fall3-8", 0), c7.get("none", 0), nw))
    for d in ("in", "back"):
        L.append("| **all** | %s | %d | %d | %d | %d | %d | | |" % (
            d, sum(v for (dd, _), v in tot.items() if dd == d), tot.get((d, "fatal"), 0), tot.get((d, "exposed"), 0),
            tot.get((d, "near"), 0), tot.get((d, "clear"), 0)))
    L.append("")
    L.append("## Fatal and exposed, worst first")
    L.append("")
    L.append("| # | route | dir | walked as | launchers | verdict | stretches (3.5 yd run within the cone) | first idea of the cure | floors | png |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    k = 0
    for R in allr:
        r = R.res
        if r["verdict"] not in ("fatal", "exposed"):
            continue
        k += 1
        fl = r["floor_judged"]
        if r["floor_chains"] != "-":
            fl += " of %d chains; %s" % (len(R.chains), r["floor_log"])
        else:
            fl += "; " + r["floor_log"]
        L.append("| %d | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            k, r["route"] + ("" if r["group"].startswith("hand") else " (%s)" % r["group"]), r["direction"], r["walked_as"],
            r["launchers"], r["verdict"], r["stretches_a"].replace("|", ";"), r["cure"].replace("|", ";"), fl,
            getattr(R, "png", "")))
    if not k:
        L.append("| - | none | | | | | | | | |")
    L.append("")
    L.append("## 72 yd run (no watchdog): fatal falls and water, not already above")
    L.append("")
    L.append("| route | dir | group | 72 yd class | yd of route: water / fall3+ / fatal | largest fall | first stretch |")
    L.append("|---|---|---|---|---|---|---|")
    for R in allr:
        r = R.res
        if r["verdict"] in ("fatal", "exposed") or r["verdict_72"] not in ("fatal", "water"):
            continue
        L.append("| %s | %s | %s | %s | %.1f / %.1f / %.1f | %.1f | %s |" % (
            r["route"], r["direction"], r["group"], r["verdict_72"], r["b_water_yd"], r["b_fall3_yd"], r["b_fatal_yd"],
            r["b_max_fall"], r["b_first"]))
    L.append("")
    L.append("## Floor ties (hand routes without heights): every chain within %.1f of the best judged" % AMB_MARGIN)
    L.append("")
    L.append("| route | dir | chains (where they differ, median height best -> alt, extra cost, verdict, log) | judged | walk log |")
    L.append("|---|---|---|---|---|")
    for R in sorted(allr, key=lambda R: (R.res["route"], R.res["direction"], R.res["walked_as"])):
        if R.res["floor_chains"] == "-":
            continue
        L.append("| %s | %s | %s | %s | %s |" % (R.res["route"], R.res["direction"], R.res["floor_chains"],
                                                R.res["floor_judged"], R.res["floor_log"]))
    L.append("")
    L.append("## Walk logs of the hand routes (floor check)")
    L.append("")
    L.append("A successful walk (menu log line `route in/back: result=arrived ... log=walk2_<n>.csv`) is used when 90 % of its rows lie "
             "within 1.5 yd of the route line and it covers the route. Its FALLING runs (flags1 0x200) give fall heights "
             "(airtime; after a jump `JW` the jump is taken out); they are compared with the drops of the floor chain.")
    L.append("")
    cnt = {}
    for R in allr:
        if R.unit.kind != "hand":
            continue
        key = R.res["floor_log"].split(" (")[0]
        cnt[key] = cnt.get(key, 0) + 1
    L.append("Hand route directions: " + ", ".join("%s %d" % (k_, v) for k_, v in sorted(cnt.items())) + ".")
    L.append("")
    L.append("| route | dir | floor log |")
    L.append("|---|---|---|")
    for R in sorted(allr, key=lambda R: (R.res["route"], R.res["direction"], R.res["walked_as"])):
        if R.unit.kind == "hand" and R.res["floor_log"] != "no log":
            L.append("| %s | %s | %s |" % (R.res["route"], R.res["direction"], R.res["floor_log"]))
    L.append("")
    L.append("## Near (hand routes)")
    L.append("")
    L.append("| route | dir | water min (at) | 3+ drop min (at) | 72 yd |")
    L.append("|---|---|---|---|---|")
    for R in allr:
        r = R.res
        if r["verdict"] == "near" and r["group"].startswith("hand"):
            L.append("| %s | %s | %s (%s) | %s (%s) | %s |" % (r["route"], r["direction"], _f(r["min_water"]), r["min_water_at"],
                                                         _f(r["min_drop3"]), r["min_drop3_at"], r["verdict_72"]))
    L.append("")
    cl = [R for R in allr if R.res["verdict"] == "clear" and R.res["group"].startswith("hand")]
    L.append("Clear hand route directions: %d (%s)." % (len(cl), ", ".join("%s %s" % (R.res["route"], R.res["direction"]) for R in cl) or "-"))
    L.append("")
    L.append("## Plans: fatal / exposed chunks")
    L.append("")
    for g in groups:
        if g.startswith("hand"):
            continue
        ex = [R for R in allr if R.res["group"] == g and R.res["verdict"] in ("fatal", "exposed")]
        L.append("- %s: %s" % (g, "; ".join("%s %s %s" % (R.res["route"], R.res["direction"], fmt_stretch(R, R.st_a[0])) for R in ex) or "none"))
    L.append("")
    if notes or skipped:
        L.append("## Notes on the inputs")
        L.append("")
        for nt in notes:
            L.append("- " + nt)
        for f, why in skipped:
            L.append("- skipped %s: %s" % (rel(f), why))
        for p, why in I["skip"]:
            L.append("- not judged (report_inputs.txt): %s: %s" % (rel(p), why))
        L.append("")
    L.append("## hand_routes.tsv notes of the fatal / exposed hand routes")
    L.append("")
    seen = set()
    for R in allr:
        if R.res["verdict"] in ("fatal", "exposed") and R.unit.kind == "hand":
            nid = npc_of(R.res["route"])
            if nid in seen:
                continue
            seen.add(nid)
            row = hr.get(nid)
            L.append("- %s: %s" % (nid, row[-1][:160] if row else "not listed"))
    L.append("")
    open(os.path.join(outdir, "report_routes.md"), "w", encoding="utf-8", newline="\n").write("\n".join(L) + "\n")
    log("report written: %s (%d lines), %d pictures" % (os.path.join(outdir, "report_routes.tsv"), len(allr), len(worst) if pngs else 0))
    return allr


def main(argv=None):
    ap = argparse.ArgumentParser(description="distance of walking routes to water and drops; blind-run test (offline)")
    ap.add_argument("paths", nargs="*", help="route files or folders (a folder: its *.txt and plan/*.txt), judged as written")
    ap.add_argument("--both", action="store_true", help="with paths: judge each file also reversed")
    ap.add_argument("--map", type=int, default=1453)
    ap.add_argument("--grid", help="walk grid npz (default: the harbour-repaired Stormwind grid when present)")
    ap.add_argument("--png", help="picture file (one route) or name stem (several routes)")
    ap.add_argument("--tsv", help="write the summary lines here too")
    ap.add_argument("--stretches", type=int, default=5, help="hazard stretches printed per route (default 5)")
    ap.add_argument("--point", nargs="+", type=float, metavar="V", help="X Y [Z]: margins and blind runs from one point")
    ap.add_argument("--headings", default="0,90,180,270", help="for --point: map headings, 0 = east, 90 = south")
    ap.add_argument("--report", action="store_true", help="every route of report_inputs.txt -> report_routes.tsv / .md / png/")
    ap.add_argument("--make-inputs", action="store_true", help="write report_inputs.txt from the disk (once)")
    ap.add_argument("--force", action="store_true", help="with --make-inputs: overwrite")
    ap.add_argument("--accept", nargs="+", metavar="FILE", help="acceptance test: launcher(s) or route file(s); exit 0 = no 3.5 yd hazard in the cone, both directions")
    ap.add_argument("--back", help="with --accept and one route file: the way-back file to judge")
    ap.add_argument("--rebuild-cache", action="store_true")
    a = ap.parse_args(argv)
    if a.make_inputs:
        p = os.path.join(HERE, "report_inputs.txt")
        if os.path.exists(p) and not a.force:
            raise SystemExit("%s exists (the report's fixed list); --force to overwrite" % p)
        print(make_inputs(p))
        return 0
    M = map_setup(a.map, a.grid)
    W = load_world(M, a.rebuild_cache)
    if a.accept:
        return do_accept(W, M, a)
    if a.report:
        do_report(W, M, a)
        return 0
    if a.point:
        if len(a.point) < 2:
            raise SystemExit("--point X Y [Z]")
        z = a.point[2] if len(a.point) > 2 else None
        hs = [float(h) for h in a.headings.split(",") if h.strip()]
        lines, _ = point_report(W, M, a.point[0], a.point[1], z, hs)
        print("\n".join(lines))
        if not a.paths:
            return 0
    files = collect(a.paths)
    units = []
    for f in files:
        units.append(Unit("files", "file", os.path.basename(f), "in", os.path.normpath(f).replace("\\", "/"), "file"))
        if a.both:
            units.append(Unit("files", "file", os.path.basename(f), "back", os.path.normpath(f).replace("\\", "/"), "reversed"))
    routes, skipped = load_routes(None, M, units)
    for f, why in skipped:
        log("skipped %s: %s" % (f, why))
    if not routes:
        return 1
    F = run_routes(W, M, routes)
    routes.sort(key=sort_key)
    print("\t".join(TSV_COLS))
    for R in routes:
        print(tsv_line(R))
    if a.stretches:
        for R in routes:
            if R.st_a or R.st_b:
                print("# %s %s" % (R.res["route"], R.res["direction"]))
                for s in R.st_a[:a.stretches]:
                    print("#   3.5 yd: " + fmt_stretch(R, s))
                for s in R.st_b[:a.stretches]:
                    print("#   72 yd:  " + fmt_stretch(R, s, False))
    if a.tsv:
        with open(a.tsv, "w", encoding="utf-8", newline="\n") as f:
            f.write("\t".join(TSV_COLS) + "\n")
            for R in routes:
                f.write(tsv_line(R) + "\n")
    if a.png:
        if len(routes) == 1:
            draw_png(W, F, routes[0], M, a.png)
        else:
            stem = os.path.splitext(a.png)[0]
            for R in routes:
                draw_png(W, F, R, M, "%s_%s_%s.png" % (stem, os.path.splitext(R.name.split(" ")[0])[0], R.res["direction"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
