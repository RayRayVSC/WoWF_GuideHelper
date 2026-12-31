#!/usr/bin/env python3
# -*- coding: ascii -*-
"""corridor_map.py - Phase 1 Corridor Skeleton + Native CSR + 3D Width Engine.

Replaces the O(K^2) stacked-trajectory graph of navmap.py with:
  1. Single-corridor spatial skeleton (Leader Ball-Cover with R_MERGE < JOIN_YD)
     outside `levels` zones, preserving strict per-line isolation inside `levels`
     zones plus explicit `joins.tsv` and `portals.tsv` connectors.
  2. Flat NumPy CSR graph (int32/float32/uint16) with separated topology vs.
     dynamic observation weights so mmwater/contact/seed_suspect updates reprice
     in tens of milliseconds without touching topology.
  3. 3D corridor clearance injection from walkgrid_dd.npz (WMO/M2/ADT geometry).
  4. Walk ingest gate preventing duplicate verified walks from bloating topology.
  5. Compiled Numba A* planner over flat CSR arrays.

Strictly offline / read-only toward WoW and active navmap caches.
Pure ASCII, LF line endings, no tabs.
"""
from __future__ import print_function

import csv
import hashlib
import heapq
import json
import math
import os
import tempfile
import time
from collections import defaultdict, namedtuple
from contextvars import ContextVar

import numpy as np
from numba import njit


_menu_order = ContextVar("corridor_menu_order", default=None)


class _OrderCancelled(BaseException):
    """Bypass ordinary corrupt-cache and cold-rebuild recovery."""


def _stop_point():
    gate = _menu_order.get()
    if gate is not None and gate.requested():
        raise _OrderCancelled()

# Walked cell keys are in historical walking yards. Geometry uses the
# independent UI-map rectangle, never the rounded scale of an existing TSV.
MapSpec = namedtuple("MapSpec", "walk transform bbox grid models indoor_zoom")
MAPS = {
    1453: MapSpec((17.7, 11.8), (-7995.8333, 1722.9166, 17.374999, 11.583333),
                  (-9160., -7990., -20., 1725.), "mesh3d/out/walkgrid_dd.npz",
                  ("stormwind_collision.npz", "terrain.npz", "doodad_collision.npz", "no"), None),
    1455: MapSpec((7.906, 5.276), (-4569.241211, -713.591369, 7.90625428, 5.27604492),
                  (-5200., -4470., -1610., -610.), "mesh3d_1455/out/walkgrid_dd_1455.npz",
                  ("collision.npz", "terrain.npz", "doodad_collision.npz", "auto"), (3, 10.9158)),
    1429: MapSpec((34.7, 23.1), (-7939.582593, 1535.416531, 34.70833059, 23.14584481),
                  None, None, None, None),
    # Previously supported walking scale, no known world transform.
    2521: MapSpec((55.625, 37.083), None, None, None, None, None),
}
DEFAULT_SCALES = {k: v.walk for k, v in MAPS.items()}
# Retain the public constants used by legacy Stormwind-only consumers.
SW_WORLD_X0, SW_WORLD_Y0, SW_WORLD_SX, SW_WORLD_SY = MAPS[1453].transform


def map_spec(mapid):
    try:
        key = int(mapid)
        if isinstance(mapid, (float, np.floating)) and mapid != key:
            raise ValueError
        return MAPS[key]
    except (TypeError, ValueError, OverflowError, KeyError):
        raise ValueError("unregistered_map: %r" % (mapid,))


def map_to_world(mapid, mx, my):
    tr = map_spec(mapid).transform
    if tr is None:
        raise ValueError("no_world_transform")
    ox, oy, sx, sy = tr
    return ox - float(my) * sy, oy - float(mx) * sx


def grid_header(d, mapid):
    """Reject foreign grids before decompressing the large arrays. Allow local crops."""
    spec = map_spec(mapid)
    if not spec.grid:
        raise ValueError("no_walkgrid")
    if any(k in d and int(d[k]) != int(mapid) for k in ("mapid", "map_id")):
        raise ValueError("grid_map_mismatch")
    x0, x1, y0, y1 = map(float, d["bbox"])
    a, b, c, e = spec.bbox
    if not (a <= x0 < x1 <= b and c <= y0 < y1 <= e):
        raise ValueError("grid_map_mismatch")
    step, ni, nj = float(d["cell"]), int(d["nci"]), int(d["ncj"])
    if not (math.isfinite(step) and step > 0 and ni > 0 and nj > 0 and
            ni - 1 < (x1-x0) / step <= ni + 1e-6 and nj - 1 < (y1-y0) / step <= nj + 1e-6):
        raise ValueError("bad_grid_shape")
    return (x0, x1, y0, y1), step, ni, nj

# NavHud flags1 bit indices (matches navmap.py)
F1_POS_VALID = 0
F1_COMBAT = 4
F1_DEAD = 5
F1_GHOST = 6
F1_SWIM = 7
F1_SUBMERGED = 8
F1_FALLING = 9
F1_INDOORS = 10
F1_TAXI = 12
F1_FLYING = 13
F1_DIRTY = (
    (1 << F1_COMBAT)
    | (1 << F1_DEAD)
    | (1 << F1_GHOST)
    | (1 << F1_SWIM)
    | (1 << F1_SUBMERGED)
    | (1 << F1_FALLING)
    | (1 << F1_TAXI)
    | (1 << F1_FLYING)
)

# Geometry & cost constants (aligned with navmap.py)
NODE_STEP = 1.0          # yd resample step along a polyline
R_MERGE = 0.65           # yd (< navmap.JOIN_YD=0.70): max merge radius to anchor
CENTROID_CLAMP = 0.20    # yd max shift of verified centroid from fixed anchor
LINK_YD = 1.05           # yd max local safe junction link between non-levels nodes
JOIN_STEP_YD = 3.2       # yd max single sample step before splitting polyline
EXEC_JOIN_S = 1.0        # s max time gap for executor samples
SEED_JOIN_S = 0.3        # s max time gap for seed samples
PAUSE_STEP_YD = 2.2      # yd allowed step across a pause gap
JOIN_COST = 0.20         # extra cost for local junction transition
PORTAL_COST = 1.0        # cost of a portal jump edge
FALL_R = 1.2             # yd hazard radius around fall rows
STALL_AHEAD = 1.0        # yd ahead of stall heading
STALL_R = 0.7            # yd blocked disc radius
MM_NEAR_YD = 25.0        # yd threshold for close-up minimap water
WATER_BUF = 5.0          # yd cost penalty radius near water
OBST_RANGE = 2.0         # yd cost penalty radius near obstacle/contact
COST_VERIFIED = 1.0
COST_SEED = 1.25
WATER_K = 2.0
OBST_K = 0.7
SIDE_OK_YD = 2.5
SIDE_K_MAX = 1.8
WATER_SIDE_K_MAX = 2.5
REVERSE_OWN_K = 1.5
REVERSE_K = 3.0
AGAINST_COST_YD = 80.0
DROP_MS = 300.0
DROP_UP_JUMP_MS = 380.0
JOINS_SNAP_YD = 1.5
PORTAL_SNAP_YD = 2.0
PORTAL_SAMPLE_YD = 0.21  # recording precision, never the general snap radius

# Node flags bitmask (uint16)
NF_VERIFIED = 1 << 0
NF_SEED = 1 << 1
NF_LEVELS = 1 << 2
NF_NOSTEP = 1 << 3
NF_AVOID = 1 << 4
NF_SUSPECT = 1 << 5
NF_BRIDGE = 1 << 6
NF_OPEN_SKY = 1 << 7
NF_NARROW_3D = 1 << 8
NF_MULTIFLOOR_3D = 1 << 9
NF_OBS_BLOCKED = 1 << 10

# Edge kind enum (uint8)
EK_FWD_EXEC = 1          # fx: verified forward
EK_FWD_SEED = 2          # f:  seed forward
EK_REV_EXEC = 3          # rx: reverse of verified edge
EK_REV_SEED = 4          # ru: reverse of unverified seed edge
EK_JOIN = 5              # j:  local junction or explicit joins.tsv
EK_PORTAL = 6            # tp: directed portal edge

# Edge flags bitmask (uint16)
EF_VERIFIED = 1 << 0
EF_AVOID = 1 << 1
EF_AGAINST_DROP = 1 << 2
EF_STALL_BLOCKED = 1 << 3
EF_LEVELS = 1 << 4
EF_PORTAL = 1 << 5
EF_JOIN = 1 << 6
EF_REVERSE_UNVERIFIED = 1 << 7
EF_OBS_BLOCKED = 1 << 8
EF_CLOSED_BLOCKED = 1 << 9
EF_ANY_BLOCKED = EF_STALL_BLOCKED | EF_OBS_BLOCKED | EF_CLOSED_BLOCKED

# 3D walkgrid neighbor offsets (matches walkmesh.py)
DI8 = np.array([1, 1, 0, -1, -1, -1, 0, 1], dtype=np.int64)
DJ8 = np.array([0, 1, 1, 1, 0, -1, -1, -1], dtype=np.int64)


# ---------------------------------------------------------------------------
# Basic geometry & TSV helpers
# ---------------------------------------------------------------------------

def _ffloat(val, default=None):
    if val is None or val == "":
        return default
    try:
        v = float(val)
        if math.isfinite(v):
            return v
    except (TypeError, ValueError):
        pass
    return default


def _dist_pt_seg(px, py, ax, ay, bx, by):
    dx = bx - ax
    dy = by - ay
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
    return math.hypot(px - (ax + dx * t), py - (ay + dy * t))


def _seg_seg_dist(ax, ay, bx, by, cx, cy, dx, dy):
    def _ccw(p1x, p1y, p2x, p2y, p3x, p3y):
        return (p2x - p1x) * (p3y - p1y) - (p2y - p1y) * (p3x - p1x)

    def _on_seg(p1x, p1y, p2x, p2y, qx, qy):
        return (
            min(p1x, p2x) - 1e-9 <= qx <= max(p1x, p2x) + 1e-9
            and min(p1y, p2y) - 1e-9 <= qy <= max(p1y, p2y) + 1e-9
        )

    o1 = _ccw(ax, ay, bx, by, cx, cy)
    o2 = _ccw(ax, ay, bx, by, dx, dy)
    o3 = _ccw(cx, cy, dx, dy, ax, ay)
    o4 = _ccw(cx, cy, dx, dy, bx, by)
    if (o1 > 0.0 and o2 < 0.0 or o1 < 0.0 and o2 > 0.0) and (
        o3 > 0.0 and o4 < 0.0 or o3 < 0.0 and o4 > 0.0
    ):
        return 0.0
    if abs(o1) <= 1e-9 and _on_seg(ax, ay, bx, by, cx, cy):
        return 0.0
    if abs(o2) <= 1e-9 and _on_seg(ax, ay, bx, by, dx, dy):
        return 0.0
    if abs(o3) <= 1e-9 and _on_seg(cx, cy, dx, dy, ax, ay):
        return 0.0
    if abs(o4) <= 1e-9 and _on_seg(cx, cy, dx, dy, bx, by):
        return 0.0
    return min(
        _dist_pt_seg(ax, ay, cx, cy, dx, dy),
        _dist_pt_seg(bx, by, cx, cy, dx, dy),
        _dist_pt_seg(cx, cy, ax, ay, bx, by),
        _dist_pt_seg(dx, dy, ax, ay, bx, by),
    )


def _crosses_closed_yd(ax, ay, bx, by, cp):
    L = math.hypot(bx - ax, by - ay)
    if L < 1e-6:
        return False
    if math.hypot(cp["wx"] - ax, cp["wy"] - ay) > L + 3.0:
        return False
    if ((bx - ax) * cp["ux"] + (by - ay) * cp["uy"]) / L < 0.5:  # cos(60 deg)
        return False
    return _seg_seg_dist(ax, ay, bx, by, cp["b1"][0], cp["b1"][1], cp["b2"][0], cp["b2"][1]) == 0.0


def _parse_int_flags(val):
    if val is None or val == "":
        return None
    s = val.strip()
    if not s:
        return None
    try:
        return int(s, 0)
    except ValueError:
        return None


def _read_tsv(path):
    if not path or not os.path.isfile(path):
        return []
    rows = []
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        hdr = None
        for row_no, ln in enumerate(f):
            if row_no % 4096 == 0:
                _stop_point()
            ln = ln.rstrip("\r\n")
            if not ln or ln.startswith("#"):
                continue
            parts = ln.split("\t")
            if hdr is None:
                hdr = parts
                continue
            if len(parts) < len(hdr):
                parts.extend([""] * (len(hdr) - len(parts)))
            rows.append(dict(zip(hdr, parts)))
    return rows


def _hop_key(row):
    # Same identity as navmap.stepdown_hop_key. Incomplete proof does not
    # establish that a different fall at this spot was on level ground.
    return tuple((row.get(k) or "").strip() for k in ("x0", "y0", "x1", "y1", "src"))


def _level_hops(path):
    return {k for k in map(_hop_key, _read_tsv(path)) if all(k)}


def _drop_risks(step_path, hop_path):
    """Identical input to graph and cache signature. Retain unproven reverse
    jump risks even when their airtime is ineligible for the fall timer."""
    hops = _level_hops(hop_path)
    for r in _read_tsv(step_path):
        ms = _ffloat(r.get("longest_ms")) or _ffloat(r.get("ms"), 0.0)
        if ms < DROP_MS or (hops and _hop_key(r) in hops):
            continue
        x0, y0 = _ffloat(r.get("x0")), _ffloat(r.get("y0"))
        x1, y1 = _ffloat(r.get("x1")), _ffloat(r.get("y1"))
        if None not in (x0, y0, x1, y1):
            yield x0, y0, x1, y1, _ffloat(r.get("heading"), 0.0), ms


def _point_in_poly(x, y, pts):
    inside = False
    n = len(pts)
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if ((yi > y) != (yj > y)) and (
            x < (xj - xi) * (y - yi) / ((yj - yi) + 1e-18) + xi
        ):
            inside = not inside
        j = i
    return inside


def parse_nogo_shapes(path, sx, sy):
    """Parse nogo.tsv into list of geometry dicts in yard coordinates."""
    shapes = []
    for r in _read_tsv(path):
        kind = (r.get("kind") or "").strip().lower()
        toks = (r.get("coords") or "").split()
        vals = []
        for tk in toks:
            v = _ffloat(tk)
            if v is not None:
                vals.append(v)
        if not kind or len(vals) < 3:
            continue
        if kind in ("circle", "wcircle", "noexplore", "field", "nostep", "levels", "avoid"):
            if len(vals) >= 3:
                shapes.append({
                    "cat": kind,
                    "type": "circle",
                    "cx": vals[0] * sx,
                    "cy": vals[1] * sy,
                    "r": vals[2],
                    "r2": vals[2] * vals[2],
                    "reason": r.get("reason", ""),
                })
        elif kind in ("poly", "wpoly") or (kind in ("noexplore", "levels") and len(vals) >= 6):
            pts = [(vals[i] * sx, vals[i + 1] * sy) for i in range(0, len(vals) - 1, 2)]
            if len(pts) >= 3:
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                shapes.append({
                    "cat": kind,
                    "type": "poly",
                    "pts": pts,
                    "bbox": (min(xs), max(xs), min(ys), max(ys)),
                    "reason": r.get("reason", ""),
                })
    return shapes


def shape_contains_yd(sh, x, y):
    if sh["type"] == "circle":
        dx = x - sh["cx"]
        dy = y - sh["cy"]
        return dx * dx + dy * dy <= sh["r2"]
    x0, x1, y0, y1 = sh["bbox"]
    if x < x0 or x > x1 or y < y0 or y > y1:
        return False
    return _point_in_poly(x, y, sh["pts"])


def rasterize_disc(out_set, cx, cy, r):
    i0 = int(math.floor(cx - r))
    i1 = int(math.floor(cx + r))
    j0 = int(math.floor(cy - r))
    j1 = int(math.floor(cy + r))
    r2 = r * r
    for ci in range(i0, i1 + 1):
        px = min(max(cx, float(ci)), float(ci + 1))
        dx = cx - px
        dx2 = dx * dx
        if dx2 > r2:
            continue
        for cj in range(j0, j1 + 1):
            py = min(max(cy, float(cj)), float(cj + 1))
            dy = cy - py
            if dx2 + dy * dy <= r2:
                out_set.add((ci, cj))


def rasterize_capsule(out_set, ax, ay, bx, by, r):
    d = math.hypot(bx - ax, by - ay)
    steps = max(1, int(math.ceil(d / max(0.25, r * 0.5))))
    for k in range(steps + 1):
        t = k / float(steps)
        rasterize_disc(out_set, ax + (bx - ax) * t, ay + (by - ay) * t, r)


def rasterize_shapes(shapes, cats):
    cells = set()
    for sh in shapes:
        if sh["cat"] not in cats:
            continue
        if sh["type"] == "circle":
            rasterize_disc(cells, sh["cx"], sh["cy"], sh["r"])
        else:
            x0, x1, y0, y1 = sh["bbox"]
            for ci in range(int(math.floor(x0)), int(math.floor(x1)) + 1):
                for cj in range(int(math.floor(y0)), int(math.floor(y1)) + 1):
                    if _point_in_poly(ci + 0.5, cj + 0.5, sh["pts"]):
                        cells.add((ci, cj))
    return cells


@njit(cache=True)
def _dist_grid_kernel(sx_arr, sy_arr, radius, ox, oy, gx, gy):
    """Fast Euclidean distance transform over integer cell coordinates."""
    grid = np.full((gx, gy), np.float32(99.0), np.float32)
    r_int = int(math.ceil(radius))
    n = sx_arr.shape[0]
    for k in range(n):
        cx = sx_arr[k] - ox
        cy = sy_arr[k] - oy
        for di in range(-r_int, r_int + 1):
            ii = cx + di
            if ii < 0 or ii >= gx:
                continue
            for dj in range(-r_int, r_int + 1):
                jj = cy + dj
                if jj < 0 or jj >= gy:
                    continue
                d = math.hypot(float(di), float(dj))
                if d <= radius and d < grid[ii, jj]:
                    grid[ii, jj] = np.float32(d)
    return grid


@njit(cache=True)
def _node_penalties_kernel(
    nx,
    ny,
    n_flags,
    clr_min,
    wgrid,
    ogrid,
    sgrid,
    ox,
    oy,
    gx,
    gy,
):
    """Compute per-node water/obstacle/suspect penalties and side factors."""
    nn = nx.shape[0]
    node_pen = np.zeros(nn, np.float32)
    node_side_k = np.ones(nn, np.float32)
    has_3d = clr_min.shape[0] == nn
    clear_mask = np.uint16(0xFFFF ^ NF_SUSPECT)
    for i in range(nn):
        ci = int(math.floor(nx[i])) - ox
        cj = int(math.floor(ny[i])) - oy
        pen = 0.0
        sk = 1.0
        if 0 <= ci < gx and 0 <= cj < gy:
            wd = float(wgrid[ci, cj])
            if wd <= WATER_BUF:
                pen += WATER_K * max(0.0, (WATER_BUF - wd) / WATER_BUF)
                if wd < 3.0:
                    sk *= 1.0 + (WATER_SIDE_K_MAX - 1.0) * min(1.0, (3.0 - wd) / 2.5)
            od = float(ogrid[ci, cj])
            if od <= OBST_RANGE:
                pen += OBST_K * max(0.0, OBST_RANGE - od)
            if sgrid[ci, cj] != 0:
                pen += 1.0
                n_flags[i] |= np.uint16(NF_SUSPECT)
            else:
                n_flags[i] &= clear_mask
        else:
            n_flags[i] &= clear_mask
        if has_3d and clr_min[i] >= 0.0 and clr_min[i] < SIDE_OK_YD:
            sk *= 1.0 + (SIDE_K_MAX - 1.0) * ((SIDE_OK_YD - float(clr_min[i])) / SIDE_OK_YD)
        node_pen[i] = np.float32(pen)
        node_side_k[i] = np.float32(sk)
    return node_pen, node_side_k


# ---------------------------------------------------------------------------
# Fast streaming parsers for seed.tsv and walked.tsv
# ---------------------------------------------------------------------------

def _stream_polylines(path, sx, sy, is_exec, max_dt, return_meta=False, start_byte=0):
    """Stream TSV directly into compact per-sample arrays + polyline slices.

    Returns (px, py, pind, poly_starts, poly_is_exec, vcentre) by default, or
    adds (pt, poly_srcs) when return_meta=True for seed floor-proof fidelity.
    Each polyline slice is already resampled at NODE_STEP yd so memory stays tiny.
    """
    if not path or not os.path.isfile(path):
        base_empty = (
            np.empty(0, np.float32),
            np.empty(0, np.float32),
            np.empty(0, np.int8),
            np.zeros(1, np.int32),
            np.empty(0, np.uint8),
            set(),
        )
        if return_meta:
            return base_empty + (np.empty(0, np.float64), [])
        return base_empty

    out_x = []
    out_y = []
    out_ind = []
    out_t = []
    poly_starts = [0]
    poly_srcs = []
    vcentre = set()

    cur_seg = None
    last_x = 0.0
    last_y = 0.0
    last_t = -1e18
    acc_x = 0.0
    acc_y = 0.0
    acc_t = 0.0
    in_poly = False
    cur_len = 0

    with open(path, "r", encoding="utf-8", errors="replace") as f:
        header_line = f.readline().rstrip("\r\n")
        if not header_line:
            base_empty = (
                np.empty(0, np.float32),
                np.empty(0, np.float32),
                np.empty(0, np.int8),
                np.zeros(1, np.int32),
                np.empty(0, np.uint8),
                vcentre,
            )
            if return_meta:
                return base_empty + (np.empty(0, np.float64), [])
            return base_empty
        hdr = header_line.split("\t")
        hmap = {name: idx for idx, name in enumerate(hdr)}
        i_seg = hmap.get("seg", 0)
        i_t = hmap.get("t", 1)
        i_x = hmap.get("x", 2)
        i_y = hmap.get("y", 3)
        i_flags = hmap.get("flags", -1)
        i_in = hmap.get("in", -1)
        min_cols = max(i_seg, i_t, i_x, i_y) + 1

        step_sq = NODE_STEP * NODE_STEP
        join_sq = JOIN_STEP_YD * JOIN_STEP_YD
        pause_sq = PAUSE_STEP_YD * PAUSE_STEP_YD

        if start_byte:
            f.seek(start_byte)
        for row_no, ln in enumerate(f):
            if row_no % 4096 == 0:
                _stop_point()
            if not ln or ln[0] == "#":
                continue
            parts = ln.rstrip("\r\n").split("\t")
            if len(parts) < min_cols:
                continue
            try:
                wx = float(parts[i_x]) * sx
                wy = float(parts[i_y]) * sy
                t_s = parts[i_t]
                t = float(t_s) if t_s else 0.0
            except ValueError:
                continue
            seg_raw = parts[i_seg]
            seg = seg_raw[:-2] if (not is_exec and seg_raw.endswith(":a")) else seg_raw
            ind = -1
            if i_flags >= 0 and i_flags < len(parts):
                fl = _parse_int_flags(parts[i_flags])
                if fl is not None:
                    ind = 1 if (fl & (1 << F1_INDOORS)) else 0
            elif i_in >= 0 and i_in < len(parts):
                iv = parts[i_in].strip()
                if iv == "1":
                    ind = 1
                elif iv == "0":
                    ind = 0

            if is_exec:
                vcentre.add((int(math.floor(wx)), int(math.floor(wy))))

            same_seg = (seg == cur_seg)
            if same_seg and in_poly:
                dx = wx - last_x
                dy = wy - last_y
                d2 = dx * dx + dy * dy
                dt = t - last_t
                cont = (d2 <= join_sq and dt <= max_dt) or (
                    not is_exec and d2 <= pause_sq and dt <= 2.0
                )
            else:
                cont = False

            if not cont:
                if in_poly and cur_len > 0:
                    # Emit tail sample of previous polyline if moved meaningfully
                    if (last_x - acc_x) ** 2 + (last_y - acc_y) ** 2 > 0.04:
                        out_x.append(last_x)
                        out_y.append(last_y)
                        out_ind.append(out_ind[-1])
                        out_t.append(last_t)
                        cur_len += 1
                    poly_starts.append(len(out_x))
                poly_srcs.append(seg)
                out_x.append(wx)
                out_y.append(wy)
                out_ind.append(ind)
                out_t.append(t)
                acc_x = wx
                acc_y = wy
                acc_t = t
                cur_len = 1
                in_poly = True
            else:
                # Resample at ~NODE_STEP spacing along trajectory
                ddx = wx - acc_x
                ddy = wy - acc_y
                dd2 = ddx * ddx + ddy * ddy
                if dd2 >= step_sq:
                    dist = math.sqrt(dd2)
                    if dist > 1.75 * NODE_STEP:
                        n_sub = int(math.ceil(dist / NODE_STEP))
                        dt_span = t - acc_t
                        for k in range(1, n_sub + 1):
                            frac = k / float(n_sub)
                            out_x.append(acc_x + ddx * frac)
                            out_y.append(acc_y + ddy * frac)
                            out_ind.append(ind)
                            out_t.append(acc_t + dt_span * frac)
                            cur_len += 1
                    else:
                        out_x.append(wx)
                        out_y.append(wy)
                        out_ind.append(ind)
                        out_t.append(t)
                        cur_len += 1
                    acc_x = wx
                    acc_y = wy
                    acc_t = t

            cur_seg = seg
            last_x = wx
            last_y = wy
            last_t = t

        if in_poly and cur_len > 0:
            if (last_x - acc_x) ** 2 + (last_y - acc_y) ** 2 > 0.04:
                out_x.append(last_x)
                out_y.append(last_y)
                out_ind.append(out_ind[-1])
                out_t.append(last_t)
            poly_starts.append(len(out_x))

    n_polys = len(poly_starts) - 1
    res = (
        np.asarray(out_x, dtype=np.float32),
        np.asarray(out_y, dtype=np.float32),
        np.asarray(out_ind, dtype=np.int8),
        np.asarray(poly_starts, dtype=np.int32),
        np.full(n_polys, 1 if is_exec else 0, dtype=np.uint8),
        vcentre,
    )
    if return_meta:
        return res + (np.asarray(out_t, dtype=np.float64), poly_srcs)
    return res


def _walk_stamp(path):
    st = os.stat(path)
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _walk_hash(path, count):
    """Cover the entire prefix including comments, not just size and last timestamp."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while count:
            _stop_point()
            b = f.read(min(count, 1024 * 1024))
            if not b:
                raise ValueError("short walk prefix")
            h.update(b)
            count -= len(b)
    return h.hexdigest()


def _walk_boundary(path, at, size):
    """Only an unambiguous break between two different, valid segments can split the parser."""
    def seg(line):
        if not line.endswith(b"\n") or line.startswith(b"#"):
            raise ValueError("partial row")
        fields = line.rstrip(b"\r\n").decode("utf-8").split("\t")
        if (len(fields) < 4 or not fields[0] or
                not all(math.isfinite(float(v)) for v in fields[1:4])):
            raise ValueError("unknown walk row")
        return fields[0]
    if not 0 < at <= size:
        raise ValueError("truncated walk")
    with open(path, "rb") as f:
        if f.readline(4096).rstrip(b"\r\n").split(b"\t")[:4] != [b"seg", b"t", b"x", b"y"]:
            raise ValueError("nonstandard walk header")
        f.seek(max(0, at - 4096))
        last = f.read(min(4096, at)).splitlines(keepends=True)
        if len(last) < 2:
            raise ValueError("long row")
        prev = seg(last[-1])
        if at < size and prev == seg(f.readline(4096)):
            raise ValueError("unfinished segment")


def _walk_checkpoint(path, sx, sy, token):
    """Optional reparse accelerator. Never stores graph decisions, water, drops, or joins."""
    def read(offset=0):
        return _stream_polylines(path, sx, sy, True, EXEC_JOIN_S, start_byte=offset)
    if not token or not os.path.isfile(path):
        return read()
    _stop_point()
    before = _walk_stamp(path)
    size = before[2]
    folder = os.path.join(os.path.dirname(path), "cache")
    snapshot = os.path.join(folder, "corridor_walk_samples.npz")
    key = repr((token, float(sx), float(sy), EXEC_JOIN_S, NODE_STEP, JOIN_STEP_YD, F1_INDOORS))
    if not size:
        return read()
    cached = None
    offset = 0
    if os.path.isfile(snapshot):
        try:
            with np.load(snapshot, allow_pickle=False) as z:
                if str(z["key"].item()) != key:
                    raise ValueError("incompatible parser")
                offset = int(z["size"].item())
                _walk_boundary(path, offset, size)
                if _walk_hash(path, offset) != str(z["digest"].item()):
                    raise ValueError("previously read samples changed")
                x, y, ind, starts, cells = (z[k] for k in ("x","y","ind","starts","cells"))
                if (x.dtype != np.float32 or y.dtype != np.float32 or ind.dtype != np.int8 or
                        starts.dtype != np.int32 or cells.dtype != np.int32 or x.ndim != 1 or
                        x.shape != y.shape or x.shape != ind.shape or cells.ndim != 2 or cells.shape[1] != 2 or
                        starts.ndim != 1 or len(starts) < 2 or starts[0] != 0 or starts[-1] != len(x) or
                        np.any(starts[1:] <= starts[:-1])):
                    raise ValueError("invalid walk samples")
                cached = (x, y, ind, starts, np.ones(len(starts)-1, np.uint8), set(map(tuple, cells.tolist())))
        except Exception:
            # A missing, interrupted, old or corrupt checkpoint never prevents a normal parse.
            cached = None
    _stop_point()
    if cached is not None:
        if size == offset:
            result = cached
        else:
            tail = read(offset)
            x, y, ind, starts, flags, seen = cached
            seen.update(tail[5])
            result = (np.concatenate((x, tail[0])), np.concatenate((y, tail[1])),
                      np.concatenate((ind, tail[2])), np.concatenate((starts, tail[3][1:] + len(x))),
                      np.concatenate((flags, tail[4])), seen)
        if before != _walk_stamp(path):
            raise ValueError("walk changed during checkpoint read")
        # Bound the accumulated tail while avoiding a new multi-MB write on every visit.
        if size - offset < 4 * 1024 * 1024:
            return result
    else:
        result = read()
    _stop_point()
    tmpname = None
    try:
        _walk_boundary(path, size, size)
        digest = _walk_hash(path, size)
        _stop_point()
        os.makedirs(folder, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder, prefix="samples_", suffix=".tmp", delete=False) as f:
            tmpname = f.name
            np.savez(f, key=key, digest=digest, size=size, x=result[0], y=result[1], ind=result[2],
                     starts=result[3], cells=np.asarray(list(result[5]), dtype=np.int32).reshape((-1,2)))
        if before == _walk_stamp(path):
            os.replace(tmpname, snapshot)
            tmpname = None
    except (OSError, ValueError, OverflowError):
        pass
    finally:
        if tmpname:
            try:
                os.remove(tmpname)
            except OSError:
                pass
    if before != _walk_stamp(path):
        raise ValueError("walk changed during checkpoint creation")
    return result


# ---------------------------------------------------------------------------
# Numba kernels: Leader Ball-Cover Skeleton, Local Junctions, 3D Clearance, A*
# ---------------------------------------------------------------------------

@njit(cache=True)
def _cluster_skeleton(
    px,
    py,
    pind,
    pzone,
    palive,
    poly_starts,
    poly_is_exec,
    r_merge,
    clamp_r,
    min_x,
    min_y,
    cell_size,
    gx_dim,
    gy_dim,
):
    """Collapse overlapping non-levels polylines into a single corridor skeleton.

    - Inside `levels` zones (pzone == 1): nodes stay strictly isolated per polyline.
    - Outside `levels` zones (pzone == 0): leader ball-cover within r_merge (< JOIN_YD),
      never merging confirmed INDOORS=1 with INDOORS=0 points.
    Returns skeleton node arrays and sample->node mapping array.
    """
    n_samples = px.shape[0]
    n_polys = poly_starts.shape[0] - 1
    r2 = r_merge * r_merge
    clamp2 = clamp_r * clamp_r

    # Dynamic capacity upper bound (bounded by n_samples)
    cap = max(1024, min(n_samples, 200000))
    ax = np.empty(cap, np.float32)
    ay = np.empty(cap, np.float32)
    sum_x = np.zeros(cap, np.float64)
    sum_y = np.zeros(cap, np.float64)
    cnt_v = np.zeros(cap, np.int32)
    cnt_all = np.zeros(cap, np.int32)
    n_ind = np.full(cap, -1, np.int8)
    n_zone = np.zeros(cap, np.uint8)
    n_flags = np.zeros(cap, np.uint16)
    n_poly = np.full(cap, -1, np.int32)
    n_arc = np.zeros(cap, np.float32)

    # Spatial hash linked list for non-levels nodes
    n_cells = gx_dim * gy_dim
    head = np.full(n_cells, -1, np.int32)
    nxt = np.full(cap, -1, np.int32)

    sample_node = np.full(n_samples, -1, np.int32)
    nn = 0

    for pi in range(n_polys):
        s0 = poly_starts[pi]
        s1 = poly_starts[pi + 1]
        is_ex = poly_is_exec[pi] != 0
        arc = 0.0
        has_prev = False
        prev_x = 0.0
        prev_y = 0.0
        for si in range(s0, s1):
            x = px[si]
            y = py[si]
            if has_prev:
                arc += math.hypot(x - prev_x, y - prev_y)
            prev_x = x
            prev_y = y
            has_prev = True
            if palive[si] == 0:
                continue
            ind = pind[si]
            zn = pzone[si]

            chosen = -1
            if zn == 0:
                ci = int(math.floor((x - min_x) / cell_size))
                cj = int(math.floor((y - min_y) / cell_size))
                if ci < 0:
                    ci = 0
                elif ci >= gx_dim:
                    ci = gx_dim - 1
                if cj < 0:
                    cj = 0
                elif cj >= gy_dim:
                    cj = gy_dim - 1

                best_d2 = r2 + 1.0
                for di in range(-1, 2):
                    ii = ci + di
                    if ii < 0 or ii >= gx_dim:
                        continue
                    base = ii * gy_dim
                    for dj in range(-1, 2):
                        jj = cj + dj
                        if jj < 0 or jj >= gy_dim:
                            continue
                        k = head[base + jj]
                        while k != -1:
                            # Never merge confirmed indoor with confirmed outdoor
                            ki = n_ind[k]
                            if (ind == 0 and ki == 1) or (ind == 1 and ki == 0):
                                k = nxt[k]
                                continue
                            dx = x - ax[k]
                            dy = y - ay[k]
                            d2 = dx * dx + dy * dy
                            if d2 <= r2 and d2 < best_d2:
                                best_d2 = d2
                                chosen = k
                            k = nxt[k]

            if chosen == -1:
                if nn >= cap:
                    # Grow arrays
                    new_cap = cap * 2
                    ax2 = np.empty(new_cap, np.float32)
                    ay2 = np.empty(new_cap, np.float32)
                    sx2 = np.zeros(new_cap, np.float64)
                    sy2 = np.zeros(new_cap, np.float64)
                    cv2 = np.zeros(new_cap, np.int32)
                    ca2 = np.zeros(new_cap, np.int32)
                    ni2 = np.full(new_cap, -1, np.int8)
                    nz2 = np.zeros(new_cap, np.uint8)
                    nf2 = np.zeros(new_cap, np.uint16)
                    np2 = np.full(new_cap, -1, np.int32)
                    na2 = np.zeros(new_cap, np.float32)
                    nx2 = np.full(new_cap, -1, np.int32)
                    ax2[:cap] = ax
                    ay2[:cap] = ay
                    sx2[:cap] = sum_x
                    sy2[:cap] = sum_y
                    cv2[:cap] = cnt_v
                    ca2[:cap] = cnt_all
                    ni2[:cap] = n_ind
                    nz2[:cap] = n_zone
                    nf2[:cap] = n_flags
                    np2[:cap] = n_poly
                    na2[:cap] = n_arc
                    nx2[:cap] = nxt
                    ax, ay, sum_x, sum_y = ax2, ay2, sx2, sy2
                    cnt_v, cnt_all, n_ind, n_zone = cv2, ca2, ni2, nz2
                    n_flags, n_poly, n_arc, nxt = nf2, np2, na2, nx2
                    cap = new_cap

                chosen = nn
                nn += 1
                ax[chosen] = x
                ay[chosen] = y
                n_ind[chosen] = ind
                n_zone[chosen] = zn
                n_poly[chosen] = pi
                n_arc[chosen] = arc
                if zn != 0:
                    n_flags[chosen] |= np.uint16(NF_LEVELS)
                else:
                    ci = int(math.floor((x - min_x) / cell_size))
                    cj = int(math.floor((y - min_y) / cell_size))
                    if ci < 0:
                        ci = 0
                    elif ci >= gx_dim:
                        ci = gx_dim - 1
                    if cj < 0:
                        cj = 0
                    elif cj >= gy_dim:
                        cj = gy_dim - 1
                    cid = ci * gy_dim + cj
                    nxt[chosen] = head[cid]
                    head[cid] = chosen

            # Accumulate evidence on chosen node
            cnt_all[chosen] += 1
            if is_ex:
                n_flags[chosen] |= np.uint16(NF_VERIFIED)
                sum_x[chosen] += x
                sum_y[chosen] += y
                cnt_v[chosen] += 1
            else:
                n_flags[chosen] |= np.uint16(NF_SEED)
            if n_ind[chosen] == -1 and ind != -1:
                n_ind[chosen] = ind
            sample_node[si] = chosen

    # Compute final node positions: verified centroid clamped near fixed anchor
    nx = np.empty(nn, np.float32)
    ny = np.empty(nn, np.float32)
    for k in range(nn):
        if cnt_v[k] >= 3 and n_zone[k] == 0:
            mx = sum_x[k] / cnt_v[k]
            my = sum_y[k] / cnt_v[k]
            dx = mx - ax[k]
            dy = my - ay[k]
            d2 = dx * dx + dy * dy
            if d2 > clamp2:
                sc = clamp_r / math.sqrt(d2)
                mx = ax[k] + dx * sc
                my = ay[k] + dy * sc
            nx[k] = mx
            ny[k] = my
        else:
            nx[k] = ax[k]
            ny[k] = ay[k]

    return (
        nx,
        ny,
        n_ind[:nn].copy(),
        n_zone[:nn].copy(),
        n_flags[:nn].copy(),
        cnt_all[:nn].copy(),
        n_poly[:nn].copy(),
        n_arc[:nn].copy(),
        sample_node,
    )


@njit(cache=True)
def _edge_obs_blocked_kernel(src_idx, dst_idx, nx, ny, edge_kind, block_grid, ox, oy, gx, gy):
    """Sample every non-portal edge (endpoints + interior every <= 0.35 yd) against block_grid."""
    ne = src_idx.shape[0]
    out = np.zeros(ne, np.uint8)
    for ei in range(ne):
        if edge_kind[ei] == EK_PORTAL:
            continue
        u = src_idx[ei]
        v = dst_idx[ei]
        ax = float(nx[u])
        ay = float(ny[u])
        bx = float(nx[v])
        by = float(ny[v])
        dist = math.hypot(bx - ax, by - ay)
        steps = int(math.ceil(dist / 0.35))
        if steps < 1:
            steps = 1
        hit = 0
        for k in range(steps + 1):
            t = k / float(steps)
            px = ax + (bx - ax) * t
            py = ay + (by - ay) * t
            ii = int(math.floor(px)) - ox
            jj = int(math.floor(py)) - oy
            if 0 <= ii < gx and 0 <= jj < gy and block_grid[ii, jj] != 0:
                hit = 1
                break
        out[ei] = hit
    return out


@njit(cache=True)
def _find_local_junctions(nx, ny, n_ind, n_zone, link_yd, min_x, min_y, cell_size, gx_dim, gy_dim):
    """Find bounded local junction pairs among non-levels skeleton nodes within link_yd."""
    nn = nx.shape[0]
    n_cells = gx_dim * gy_dim
    head = np.full(n_cells, -1, np.int32)
    nxt = np.full(nn, -1, np.int32)

    for k in range(nn):
        if n_zone[k] != 0:
            continue
        ci = int(math.floor((nx[k] - min_x) / cell_size))
        cj = int(math.floor((ny[k] - min_y) / cell_size))
        if ci < 0:
            ci = 0
        elif ci >= gx_dim:
            ci = gx_dim - 1
        if cj < 0:
            cj = 0
        elif cj >= gy_dim:
            cj = gy_dim - 1
        cid = ci * gy_dim + cj
        nxt[k] = head[cid]
        head[cid] = k

    r2 = link_yd * link_yd
    rad = int(math.ceil(link_yd / cell_size))

    # Pass 1: count pairs
    cnt = 0
    for i in range(nn):
        if n_zone[i] != 0:
            continue
        xi = nx[i]
        yi = ny[i]
        ii_ind = n_ind[i]
        ci = int(math.floor((xi - min_x) / cell_size))
        cj = int(math.floor((yi - min_y) / cell_size))
        for di in range(-rad, rad + 1):
            ii = ci + di
            if ii < 0 or ii >= gx_dim:
                continue
            base = ii * gy_dim
            for dj in range(-rad, rad + 1):
                jj = cj + dj
                if jj < 0 or jj >= gy_dim:
                    continue
                j = head[base + jj]
                while j != -1:
                    if j > i:
                        ji = n_ind[j]
                        if not ((ii_ind == 0 and ji == 1) or (ii_ind == 1 and ji == 0)):
                            dx = nx[j] - xi
                            dy = ny[j] - yi
                            if dx * dx + dy * dy <= r2:
                                cnt += 1
                    j = nxt[j]

    u_out = np.empty(cnt, np.int32)
    v_out = np.empty(cnt, np.int32)
    idx = 0
    for i in range(nn):
        if n_zone[i] != 0:
            continue
        xi = nx[i]
        yi = ny[i]
        ii_ind = n_ind[i]
        ci = int(math.floor((xi - min_x) / cell_size))
        cj = int(math.floor((yi - min_y) / cell_size))
        for di in range(-rad, rad + 1):
            ii = ci + di
            if ii < 0 or ii >= gx_dim:
                continue
            base = ii * gy_dim
            for dj in range(-rad, rad + 1):
                jj = cj + dj
                if jj < 0 or jj >= gy_dim:
                    continue
                j = head[base + jj]
                while j != -1:
                    if j > i:
                        ji = n_ind[j]
                        if not ((ii_ind == 0 and ji == 1) or (ii_ind == 1 and ji == 0)):
                            dx = nx[j] - xi
                            dy = ny[j] - yi
                            if dx * dx + dy * dy <= r2:
                                u_out[idx] = i
                                v_out[idx] = j
                                idx += 1
                    j = nxt[j]
    return u_out, v_out


@njit(cache=True)
def _wm_find_floor(cs, fz, ff, cell_idx, target_z, step):
    """Find standable floor in cell_idx within step of target_z."""
    s = cs[cell_idx]
    e = cs[cell_idx + 1]
    best = -1
    best_dz = step + 1.0
    for k in range(s, e):
        if not (ff[k] & 1):
            continue
        dz = abs(fz[k] - target_z)
        if dz <= step and dz < best_dz:
            best_dz = dz
            best = k
    return best


@njit(cache=True)
def _wm_ray_walk_yd(cs, fz, ff, mask, nci, ncj, start_k, start_i, start_j, di_f, dj_f, cell_yd, max_steps, step_z):
    """Trace a 3D walkable ray along (di_f, dj_f) in walkgrid index space."""
    cur_k = start_k
    ci = start_i
    cj = start_j
    x = float(ci) + 0.5
    y = float(cj) + 0.5
    dist = 0.0
    for _ in range(max_steps):
        x += di_f
        y += dj_f
        ni = int(math.floor(x))
        nj = int(math.floor(y))
        if ni < 0 or ni >= nci or nj < 0 or nj >= ncj:
            break
        if ni == ci and nj == cj:
            continue
        ddi = ni - ci
        ddj = nj - cj
        # Convert delta to 8-neighbor direction index
        d = -1
        for k8 in range(8):
            if DI8[k8] == ddi and DJ8[k8] == ddj:
                d = k8
                break
        if d < 0:
            # Handle 2-step jump if diagonal rounded
            if ddi > 1:
                ddi = 1
            elif ddi < -1:
                ddi = -1
            if ddj > 1:
                ddj = 1
            elif ddj < -1:
                ddj = -1
            for k8 in range(8):
                if DI8[k8] == ddi and DJ8[k8] == ddj:
                    d = k8
                    break
            ni = ci + ddi
            nj = cj + ddj
        if d < 0 or not ((mask[cur_k] >> d) & 1):
            break
        nb = _wm_find_floor(cs, fz, ff, ni * ncj + nj, fz[cur_k], step_z)
        if nb < 0:
            break
        dist += math.hypot(float(ni - ci), float(nj - cj)) * cell_yd
        cur_k = nb
        ci = ni
        cj = nj
    return dist


@njit(cache=True)
def _inject_3d_kernel(
    nx,
    ny,
    n_ind,
    hx,
    hy,
    sx,
    sy,
    x0,
    y0,
    cell_yd,
    nci,
    ncj,
    cs,
    fz,
    ff,
    mask,
    max_ray_yd,
    transform,
    xmax,
    ymax,
    hints,
    strict_layers,
):
    """Query the selected map's walkgrid for every corridor node.

    Returns (clr_left, clr_right, clr_min, floor_z, floor_cnt, open_sky).
    """
    nn = nx.shape[0]
    clr_left = np.full(nn, -1.0, np.float32)
    clr_right = np.full(nn, -1.0, np.float32)
    clr_min = np.full(nn, -1.0, np.float32)
    floor_z = np.full(nn, np.nan, np.float32)
    floor_cnt = np.zeros(nn, np.uint8)
    open_sky = np.zeros(nn, np.uint8)

    max_steps = int(math.ceil(max_ray_yd / cell_yd)) + 1
    step_z = 0.9

    # 8 unit ray directions in grid index space (di, dj)
    r8_i = np.array([1.0, 0.70710678, 0.0, -0.70710678, -1.0, -0.70710678, 0.0, 0.70710678])
    r8_j = np.array([0.0, 0.70710678, 1.0, 0.70710678, 0.0, -0.70710678, -1.0, -0.70710678])

    for k in range(nn):
        mx = nx[k] / sx
        my = ny[k] / sy
        # map_to_world
        wx_w = transform[0] - my * transform[3]
        wy_w = transform[1] - mx * transform[2]
        if not (x0 <= wx_w < xmax and y0 <= wy_w < ymax):
            continue
        ci = int(math.floor((wx_w - x0) / cell_yd))
        cj = int(math.floor((wy_w - y0) / cell_yd))
        if ci < 0 or ci >= nci or cj < 0 or cj >= ncj:
            continue
        cid = ci * ncj + cj
        s = cs[cid]
        e = cs[cid + 1]
        if s >= e:
            continue

        # Count standable floors & pick best match based on indoors hint
        st_cnt = 0
        pick = -1
        best_open = -1
        best_roof = -1
        lowest = -1
        low_z = 1e30
        for fk in range(s, e):
            if not (ff[fk] & 1):
                continue
            st_cnt += 1
            is_sky = (ff[fk] & 2) != 0
            if fz[fk] < low_z:
                low_z = fz[fk]
                lowest = fk
            if is_sky and best_open == -1:
                best_open = fk
            if (not is_sky) and best_roof == -1:
                best_roof = fk
        if st_cnt == 0:
            continue
        floor_cnt[k] = np.uint8(min(st_cnt, 255))
        if math.isfinite(hints[k]):
            # An explicit anchor is usable only on one connected height band.
            for fk in range(s, e):
                if ff[fk] & 1 and abs(fz[fk] - hints[k]) <= step_z:
                    if pick >= 0:
                        pick = -1
                        break
                    pick = fk
            if pick < 0:
                continue
        elif strict_layers and st_cnt > 1:
            # Storage order is not travel order. Stacked floors need evidence.
            continue
        elif n_ind[k] == 1 and best_roof != -1:
            pick = best_roof
        elif best_open != -1:
            pick = best_open
        else:
            pick = lowest

        floor_z[k] = fz[pick]
        if (ff[pick] & 2) != 0:
            open_sky[k] = np.uint8(1)

        # Isotropic 8-ray minimum clearance
        min_d = max_ray_yd
        for d8 in range(8):
            rd = _wm_ray_walk_yd(
                cs, fz, ff, mask, nci, ncj, pick, ci, cj,
                r8_i[d8], r8_j[d8], cell_yd, max_steps, step_z,
            )
            if rd < min_d:
                min_d = rd
        clr_min[k] = min_d

        # Perpendicular left/right clearance from node heading (hx, hy) in navmap yd
        # navmap +x (east) -> world -y (dj = -1); navmap +y (south) -> world -x (di = -1)
        # heading unit (ux, uy) in navmap -> left normal (-uy, ux), right normal (uy, -ux)
        ux = hx[k]
        uy = hy[k]
        hl = math.hypot(ux, uy)
        if hl > 1e-6:
            ux /= hl
            uy /= hl
            # Left in navmap: (lx, ly) = (uy, -ux) since +y is south (right-handed screen)
            # In world grid: di = -ly = ux, dj = -lx = -uy
            ldi = ux
            ldj = -uy
            rdi = -ux
            rdj = uy
            clr_left[k] = _wm_ray_walk_yd(
                cs, fz, ff, mask, nci, ncj, pick, ci, cj,
                ldi, ldj, cell_yd, max_steps, step_z,
            )
            clr_right[k] = _wm_ray_walk_yd(
                cs, fz, ff, mask, nci, ncj, pick, ci, cj,
                rdi, rdj, cell_yd, max_steps, step_z,
            )
        else:
            clr_left[k] = min_d
            clr_right[k] = min_d

    return clr_left, clr_right, clr_min, floor_z, floor_cnt, open_sky


@njit(cache=True)
def _heap_push_f(hk, hv, size, key, val):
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
def _heap_pop_f(hk, hv, size):
    rk = hk[0]
    rv = hv[0]
    size -= 1
    if size > 0:
        hk[0] = hk[size]
        hv[0] = hv[size]
        i = 0
        while True:
            l = (i << 1) + 1
            if l >= size:
                break
            r = l + 1
            m = r if (r < size and hk[r] < hk[l]) else l
            if hk[i] <= hk[m]:
                break
            tk = hk[i]
            tv = hv[i]
            hk[i] = hk[m]
            hv[i] = hv[m]
            hk[m] = tk
            hv[m] = tv
            i = m
    return rk, rv, size


@njit(cache=True)
def _astar_csr(
    indptr,
    nbr,
    weight,
    eflags,
    nx,
    ny,
    starts,
    start_costs,
    goal_mask,
    gx_tgt,
    gy_tgt,
    forbid_mask,
    require_mask,
):
    """Compiled A* over flat CSR graph. Returns (goal_node, cost, expanded, parent)."""
    nn = nx.shape[0]
    gscore = np.full(nn, 1e30, np.float64)
    parent = np.full(nn, -1, np.int32)
    closed = np.zeros(nn, np.uint8)

    cap = max(4096, nn * 2)
    hk = np.empty(cap, np.float64)
    hv = np.empty(cap, np.int32)
    hsize = 0

    for idx in range(starts.shape[0]):
        s = starts[idx]
        sc = start_costs[idx]
        if sc < gscore[s]:
            gscore[s] = sc
            f = sc + math.hypot(nx[s] - gx_tgt, ny[s] - gy_tgt)
            hsize = _heap_push_f(hk, hv, hsize, f, s)

    expanded = 0
    found = -1
    found_cost = 1e30

    while hsize > 0:
        _, u, hsize = _heap_pop_f(hk, hv, hsize)
        if closed[u]:
            continue
        closed[u] = 1
        expanded += 1
        if goal_mask[u]:
            found = u
            found_cost = gscore[u]
            break

        gu = gscore[u]
        s_e = indptr[u]
        e_e = indptr[u + 1]
        for ei in range(s_e, e_e):
            ef = eflags[ei]
            if (ef & forbid_mask) != 0:
                continue
            if require_mask != 0 and (ef & require_mask) == 0:
                continue
            v = nbr[ei]
            if closed[v]:
                continue
            ng = gu + weight[ei]
            if ng < gscore[v]:
                gscore[v] = ng
                parent[v] = u
                f = ng + math.hypot(nx[v] - gx_tgt, ny[v] - gy_tgt)
                if hsize >= cap:
                    new_cap = cap * 2
                    hk2 = np.empty(new_cap, np.float64)
                    hv2 = np.empty(new_cap, np.int32)
                    hk2[:cap] = hk
                    hv2[:cap] = hv
                    hk, hv, cap = hk2, hv2, new_cap
                hsize = _heap_push_f(hk, hv, hsize, f, v)

    return found, found_cost, expanded, parent


# ---------------------------------------------------------------------------
# CorridorMap class
# ---------------------------------------------------------------------------

class CorridorMap(object):
    """Phase 1 Corridor Skeleton navigation graph with separated topology/weights."""

    def __init__(self, mapid=1453, nav_dir=None, sx=None, sy=None):
        spec = map_spec(mapid)
        self.mapid = int(mapid)
        self.nav_dir = nav_dir
        dsx, dsy = spec.walk
        self.sx = float(dsx if sx is None else sx)
        self.sy = float(dsy if sy is None else sy)
        if not all(math.isfinite(s) and s > 0 for s in (self.sx, self.sy)):
            raise ValueError("invalid walking scale")

        # Skeleton node arrays
        self.nx = np.empty(0, np.float32)
        self.ny = np.empty(0, np.float32)
        self.n_ind = np.empty(0, np.int8)
        self.n_zone = np.empty(0, np.uint8)
        self.n_flags = np.empty(0, np.uint16)
        self.n_passes = np.empty(0, np.int32)
        self.n_poly = np.empty(0, np.int32)
        self.n_arc = np.empty(0, np.float32)
        self.n_hx = np.zeros(0, np.float32)
        self.n_hy = np.zeros(0, np.float32)

        # 3D width attributes (populated by inject_3d_clearance)
        self.clr_left = np.empty(0, np.float32)
        self.clr_right = np.empty(0, np.float32)
        self.clr_min = np.empty(0, np.float32)
        self.floor_z = np.empty(0, np.float32)
        self.floor_cnt = np.empty(0, np.uint8)
        self.open_sky = np.empty(0, np.uint8)

        # CSR topology & pricing arrays
        self.indptr = np.zeros(1, np.int32)
        self.nbr = np.empty(0, np.int32)
        self.edge_dist = np.empty(0, np.float32)
        self.edge_kind = np.empty(0, np.uint8)
        self.edge_flags = np.empty(0, np.uint16)
        self.weight = np.empty(0, np.float32)

        # Observation / hazard state (used for fast incremental reweight)
        self.shapes = []
        self.hazard_cells = set()
        self.water_cells = set()
        self.avoid_cells = set()
        self.seed_suspect = set()
        self.vcentre = set()
        self.seed_cells = set()
        self.wdist = {}
        self.odist = {}
        self.contacts = []
        self._stalls = []
        self.known_stalls = []
        self._fall_hazard_cells = set()
        self._nonshape_water_cells = set()
        self._closed_places = []
        self._has_footprint_cells = False
        self._has_seed_proof_meta = False
        self.seed_poly_srcs = []
        self.seed_pt_starts = np.zeros(1, np.int32)
        self.seed_pt_x = np.empty(0, np.float32)
        self.seed_pt_y = np.empty(0, np.float32)
        self.seed_pt_t = np.empty(0, np.float64)
        self.joins_pairs = []
        self.portals_meta = []
        self._wgrid_meta = None
        self._ogrid_meta = None

        # Spatial hash for O(1) snapping & ingest gate
        self._cell_nodes = {}
        self.build_stats = {}

    def _path(self, name):
        return os.path.join(self.nav_dir, name) if self.nav_dir else ""

    def to_yd(self, mx, my):
        return float(mx) * self.sx, float(my) * self.sy

    def to_map(self, wx, wy):
        return float(wx) / self.sx, float(wy) / self.sy

    def _rebuild_spatial_index(self):
        buckets = defaultdict(list)
        nx = self.nx
        ny = self.ny
        for i in range(len(nx)):
            buckets[(int(math.floor(nx[i])), int(math.floor(ny[i])))].append(i)
        self._cell_nodes = dict(buckets)

    def _bad_pt_yd(self, x, y, hazard_cells, water_cells, exact_shapes):
        c = (int(math.floor(x)), int(math.floor(y)))
        if c in hazard_cells:
            # Check exact nogo shapes if present so narrow street next to disc stays open
            for sh in exact_shapes:
                if sh["cat"] in ("circle", "poly", "field") and shape_contains_yd(sh, x, y):
                    return True
            if c in self._fall_hazard_cells:
                return True
            return False
        if c in water_cells:
            for sh in exact_shapes:
                if sh["cat"] in ("wcircle", "wpoly") and shape_contains_yd(sh, x, y):
                    return True
            if c in self._nonshape_water_cells:
                return True
            return False
        return False

    def _bad_edge_yd(self, ax, ay, bx, by, hazard_cells, water_cells, exact_shapes):
        dist = math.hypot(bx - ax, by - ay)
        steps = max(1, int(math.ceil(dist / 0.35)))
        for k in range(1, steps):
            t = k / float(steps)
            if self._bad_pt_yd(
                ax + (bx - ax) * t,
                ay + (by - ay) * t,
                hazard_cells,
                water_cells,
                exact_shapes,
            ):
                return True
        return False

    def _load_observations(self):
        """Read nogo, falls, retract, mmwater, water_known, contacts, stalls, stepdowns."""
        shapes = parse_nogo_shapes(self._path("nogo.tsv"), self.sx, self.sy)
        self.shapes = shapes
        shape_haz = rasterize_shapes(shapes, ("circle", "poly", "field"))
        shape_wat = rasterize_shapes(shapes, ("wcircle", "wpoly"))
        self.avoid_cells = rasterize_shapes(shapes, ("avoid",))
        levels_shapes = [sh for sh in shapes if sh["cat"] == "levels"]
        nostep_shapes = [sh for sh in shapes if sh["cat"] == "nostep"]

        fall_haz = set()
        for r in _read_tsv(self._path("falls.tsv")):
            note = r.get("note") or ""
            src = r.get("src") or ""
            if "nohazard" in note or "nohazard" in src:
                continue
            x0, y0 = _ffloat(r.get("x0")), _ffloat(r.get("y0"))
            x1, y1 = _ffloat(r.get("x1")), _ffloat(r.get("y1"))
            if x0 is None or y0 is None:
                continue
            ax, ay = self.to_yd(x0, y0)
            if x1 is not None and y1 is not None:
                bx, by = self.to_yd(x1, y1)
                d = math.hypot(bx - ax, by - ay)
                if d > 0.1:
                    ex = ax + (bx - ax) / d * 0.8
                    ey = ay + (by - ay) / d * 0.8
                    rasterize_capsule(fall_haz, ax, ay, ex, ey, FALL_R)
                    continue
            rasterize_disc(fall_haz, ax, ay, FALL_R)
        self._fall_hazard_cells = fall_haz

        retracted = set(
            (r.get("src") or "").strip() for r in _read_tsv(self._path("retract.tsv"))
        )

        mm_near = set()
        mm_path = self._path("mmwater.tsv")
        if mm_path and os.path.isfile(mm_path):
            with open(mm_path, "r", encoding="utf-8", errors="replace") as f:
                hdr_ln = f.readline().rstrip("\r\n")
                if hdr_ln:
                    hm = {k: i for i, k in enumerate(hdr_ln.split("\t"))}
                    ix, iy = hm.get("x", 1), hm.get("y", 2)
                    isd, isrc = hm.get("seen_yd", 3), hm.get("src", 4)
                    for ln in f:
                        if not ln or ln[0] == "#":
                            continue
                        p = ln.rstrip("\r\n").split("\t")
                        if len(p) <= max(ix, iy):
                            continue
                        src = p[isrc] if isrc < len(p) else ""
                        if src in retracted:
                            continue
                        sd = _ffloat(p[isd], None) if isd < len(p) else None
                        if sd is not None and sd > MM_NEAR_YD:
                            continue
                        try:
                            wx = float(p[ix]) * self.sx
                            wy = float(p[iy]) * self.sy
                        except ValueError:
                            continue
                        # grid_cells4 equivalent around sample
                        ci = int(math.floor(wx))
                        cj = int(math.floor(wy))
                        mm_near.add((ci, cj))

        # water.tsv (optional) & water_known.tsv
        water_strong = set()
        for r in _read_tsv(self._path("water.tsv")):
            x, y = _ffloat(r.get("x")), _ffloat(r.get("y"))
            rr = _ffloat(r.get("r_yd"), 0.6)
            if x is None or y is None:
                continue
            kind = (r.get("kind") or "").strip()
            if kind == "minimap":
                if (r.get("src") or "") not in retracted:
                    wx, wy = self.to_yd(x, y)
                    mm_near.add((int(math.floor(wx)), int(math.floor(wy))))
                continue
            wx, wy = self.to_yd(x, y)
            if kind == "swim":
                rasterize_disc(water_strong, wx, wy, max(rr, 0.5))
            else:
                mm_near.add((int(math.floor(wx)), int(math.floor(wy))))

        for r in _read_tsv(self._path("water_known.tsv")):
            if (r.get("verdict") or "").strip().upper().startswith("FALSE"):
                continue
            x, y = _ffloat(r.get("x")), _ffloat(r.get("y"))
            if x is not None and y is not None:
                wx, wy = self.to_yd(x, y)
                mm_near.add((int(math.floor(wx)), int(math.floor(wy))))

        # Contacts & stalls
        contacts = []
        for r in _read_tsv(self._path("contacts.tsv")):
            x, y = _ffloat(r.get("x")), _ffloat(r.get("y"))
            if x is not None and y is not None:
                contacts.append(self.to_yd(x, y))
        self.contacts = contacts

        ignore_stalls = []
        for r in _read_tsv(self._path("stall_ignore.tsv")):
            x, y = _ffloat(r.get("x")), _ffloat(r.get("y"))
            if x is not None and y is not None:
                ignore_stalls.append(self.to_yd(x, y))

        stalls = []
        self.known_stalls = []
        for r in _read_tsv(self._path("stalls.tsv")):
            x, y, hd = _ffloat(r.get("x")), _ffloat(r.get("y")), _ffloat(r.get("heading"))
            if x is None or y is None or hd is None:
                continue
            wx, wy = self.to_yd(x, y)
            note = r.get("note") or ""
            if "ground=COMBAT" in note or "ground=LEVELS" in note:
                continue
            # NavMap.own_covers_segment uses only directional failures on
            # recorded tracks. An ignored *nearby* sample does not clear
            # a separate stall. Match NavMap's map-coordinate tolerance.
            if ("ground=SEED" in note or "ground=VERIFIED" in note) and not any(
                abs(ix - wx) < self.sx * 1e-4 and abs(iy - wy) < self.sy * 1e-4
                for ix, iy in ignore_stalls
            ):
                self.known_stalls.append((wx, wy, hd))
            # Keep the established, broader ignore radius for pricing.
            if any(math.hypot(wx - ix, wy - iy) <= 1.0 for ix, iy in ignore_stalls):
                continue
            stalls.append((wx, wy, hd))
        self._stalls = stalls

        drops = []
        for x0, y0, x1, y1, hd, ms in _drop_risks(self._path("stepdown.tsv"), self._path("stepdown_hops.tsv")):
            ax, ay = self.to_yd(x0, y0)
            bx, by = self.to_yd(x1, y1)
            drops.append((ax, ay, bx, by, hd, ms))

        return {
            "shapes": shapes,
            "shape_haz": shape_haz,
            "shape_wat": shape_wat,
            "fall_haz": fall_haz,
            "levels_shapes": levels_shapes,
            "nostep_shapes": nostep_shapes,
            "mm_near": mm_near,
            "water_strong": water_strong,
            "stalls": stalls,
            "drops": drops,
        }

    def build(self, walkgrid_path=None, quiet=True):
        """Build full Corridor Skeleton + CSR graph (+ optional 3D widths) from raw TSVs."""
        t_start = time.perf_counter()

        obs = self._load_observations()
        _stop_point()
        t_obs = time.perf_counter()

        # Stream seed.tsv & walked.tsv
        sx_a, sy_a, si_a, sp_a, se_a, _, st_a, seed_poly_srcs = _stream_polylines(
            self._path("seed.tsv"), self.sx, self.sy, False, SEED_JOIN_S, return_meta=True
        )
        wx_a, wy_a, wi_a, wp_a, we_a, vcentre = _walk_checkpoint(
            self._path("walked.tsv"), self.sx, self.sy, getattr(self, "_sample_token", None)
        )
        _stop_point()
        t_stream = time.perf_counter()

        self.seed_poly_srcs = list(seed_poly_srcs)
        self.seed_pt_starts = sp_a
        self.seed_pt_x = sx_a
        self.seed_pt_y = sy_a
        self.seed_pt_t = st_a
        self._has_seed_proof_meta = True

        self.vcentre = vcentre
        seed_cells = set()
        for k in range(len(sx_a)):
            seed_cells.add((int(math.floor(sx_a[k])), int(math.floor(sy_a[k]))))
        self.seed_cells = seed_cells

        # Classify water / hazard / seed_suspect matching navmap.py rules
        mm_kept = set(c for c in obs["mm_near"] if c not in vcentre)
        self.seed_suspect = set(c for c in mm_kept if c in seed_cells)
        water_weak = set(c for c in mm_kept if c not in seed_cells)
        walked_pts = seed_cells | vcentre
        shape_wat = set(c for c in obs["shape_wat"] if c not in walked_pts)
        # Keep dynamic observation water separate during base skeleton construction so
        # retract.tsv / water clearing can unblock edges via reweight_observations()
        # without losing underlying topology nodes or edges.
        dyn_nonshape_wat = obs["water_strong"] | water_weak
        self._nonshape_water_cells = set()
        topo_hz = obs["shape_haz"] | obs["fall_haz"]
        topo_wt = set(shape_wat)
        self.hazard_cells = set(topo_hz)
        self.water_cells = set(topo_wt)

        # Concatenate seed + walked resampled samples
        px = np.concatenate([sx_a, wx_a]) if len(wx_a) else sx_a
        py = np.concatenate([sy_a, wy_a]) if len(wy_a) else sy_a
        pind = np.concatenate([si_a, wi_a]) if len(wi_a) else si_a
        n_seed_pts = len(sx_a)
        if len(wp_a) > 1:
            poly_starts = np.concatenate([sp_a[:-1], wp_a + n_seed_pts])
            poly_is_exec = np.concatenate([se_a, we_a])
        else:
            poly_starts = sp_a
            poly_is_exec = se_a

        n_samples = len(px)
        if n_samples == 0:
            self._nonshape_water_cells = dyn_nonshape_wat
            self.water_cells = dyn_nonshape_wat | shape_wat
            self._has_footprint_cells = True
            self.build_stats = {"nodes": 0, "edges": 0, "total_s": time.perf_counter() - t_start}
            return self.build_stats

        # Mark levels zone & alive status per resampled point (static topology hazards only)
        pzone = np.zeros(n_samples, np.uint8)
        palive = np.ones(n_samples, np.uint8)
        levels_shapes = obs["levels_shapes"]
        exact_shapes = [sh for sh in self.shapes if sh["cat"] in ("circle", "poly", "field", "wcircle", "wpoly")]
        hz = topo_hz
        wt = topo_wt
        for i in range(n_samples):
            if i % 4096 == 0:
                _stop_point()
            x = float(px[i])
            y = float(py[i])
            if self._bad_pt_yd(x, y, hz, wt, exact_shapes):
                palive[i] = 0
                continue
            for sh in levels_shapes:
                if shape_contains_yd(sh, x, y):
                    pzone[i] = 1
                    break

        # Bounding box for Numba spatial hash
        min_x = float(px.min()) - 2.0
        max_x = float(px.max()) + 2.0
        min_y = float(py.min()) - 2.0
        max_y = float(py.max()) + 2.0
        cell_size = R_MERGE
        gx_dim = max(1, int(math.ceil((max_x - min_x) / cell_size)) + 1)
        gy_dim = max(1, int(math.ceil((max_y - min_y) / cell_size)) + 1)

        (
            self.nx,
            self.ny,
            self.n_ind,
            self.n_zone,
            self.n_flags,
            self.n_passes,
            self.n_poly,
            self.n_arc,
            sample_node,
        ) = _cluster_skeleton(
            px,
            py,
            pind,
            pzone,
            palive,
            poly_starts,
            poly_is_exec,
            R_MERGE,
            CENTROID_CLAMP,
            min_x,
            min_y,
            cell_size,
            gx_dim,
            gy_dim,
        )
        nn = len(self.nx)
        t_cluster = time.perf_counter()

        # Mark nostep / avoid flags on nodes
        nostep_shapes = obs["nostep_shapes"]
        avoid_shapes = [sh for sh in self.shapes if sh["cat"] == "avoid"]
        for i in range(nn):
            x = float(self.nx[i])
            y = float(self.ny[i])
            for sh in nostep_shapes:
                if shape_contains_yd(sh, x, y):
                    self.n_flags[i] |= np.uint16(NF_NOSTEP)
                    break
            for sh in avoid_shapes:
                if shape_contains_yd(sh, x, y):
                    self.n_flags[i] |= np.uint16(NF_AVOID)
                    break

        # Aggregate walked directed edges + dominant node headings
        # edge_map[(u, v)] = [exec_fwd, seed_fwd, is_join, is_portal]
        edge_exec = defaultdict(int)
        edge_seed = defaultdict(int)
        # Each directed pair has the same geometry within this build. Never reuse
        # the answer across builds or for the opposite direction. Keep every
        # individual heading contribution and its original order.
        hx = [0.0] * nn
        hy = [0.0] * nn
        tested = {}
        active = self.n_flags.tolist()
        path_nodes = sample_node.tolist()

        n_polys = len(poly_starts) - 1
        for pi in range(n_polys):
            if pi % 1024 == 0:
                _stop_point()
            s0 = int(poly_starts[pi])
            s1 = int(poly_starts[pi + 1])
            is_ex = int(poly_is_exec[pi]) != 0
            prev = -1
            for si in range(s0, s1):
                cur = path_nodes[si]
                if cur < 0:
                    prev = -1
                    continue
                if prev >= 0 and prev != cur:
                    pair = (prev, cur)
                    if pair not in tested:
                        dx = float(self.nx[cur] - self.nx[prev])
                        dy = float(self.ny[cur] - self.ny[prev])
                        d = math.hypot(dx, dy)
                        if d <= 3.6 and not self._bad_edge_yd(
                                float(self.nx[prev]), float(self.ny[prev]),
                                float(self.nx[cur]), float(self.ny[cur]), hz, wt, exact_shapes):
                            tested[pair] = (dx / d, dy / d) if d > 1e-6 else ()
                        else:
                            tested[pair] = None
                    heading = tested[pair]
                    if heading is not None:
                        if is_ex:
                            edge_exec[pair] += 1
                        else:
                            edge_seed[pair] += 1
                        if heading:
                            ux, uy = heading
                            hx[prev] += ux
                            hy[prev] += uy
                            hx[cur] += ux
                            hy[cur] += uy
                prev = cur

        self.n_hx = np.asarray(hx, dtype=np.float32)
        self.n_hy = np.asarray(hy, dtype=np.float32)
        del tested, path_nodes, hx, hy

        # Build unified directed edge table:
        # entries: (u, v) -> [kind, flags, dist]
        edges = {}
        walked_pairs = set(edge_exec.keys()) | set(edge_seed.keys())
        for u, v in walked_pairs:
            d = math.hypot(float(self.nx[v] - self.nx[u]), float(self.ny[v] - self.ny[u]))
            ex_f = edge_exec.get((u, v), 0)
            sd_f = edge_seed.get((u, v), 0)
            kind = EK_FWD_EXEC if ex_f > 0 else EK_FWD_SEED
            fl = EF_VERIFIED if ex_f > 0 else 0
            if self.n_zone[u] or self.n_zone[v]:
                fl |= EF_LEVELS
            edges[(u, v)] = [kind, fl, d]

        # Add reverse edges for one-way walked segments (matching navmap.py rx / ru)
        for u, v in list(walked_pairs):
            if (v, u) not in edges:
                d = math.hypot(float(self.nx[v] - self.nx[u]), float(self.ny[v] - self.ny[u]))
                ex_f = edge_exec.get((u, v), 0)
                if ex_f > 0:
                    kind = EK_REV_EXEC
                    fl = EF_VERIFIED
                else:
                    kind = EK_REV_SEED
                    fl = EF_REVERSE_UNVERIFIED
                if self.n_zone[u] or self.n_zone[v]:
                    fl |= EF_LEVELS
                edges[(v, u)] = [kind, fl, d]

        # Local safe junctions between non-levels skeleton nodes within LINK_YD
        _stop_point()
        ju, jv = _find_local_junctions(
            self.nx,
            self.ny,
            self.n_ind,
            self.n_zone,
            LINK_YD,
            min_x,
            min_y,
            cell_size,
            gx_dim,
            gy_dim,
        )
        n_local_joins = 0
        for k in range(len(ju)):
            if k % 4096 == 0:
                _stop_point()
            u = int(ju[k])
            v = int(jv[k])
            if (u, v) in edges and (v, u) in edges:
                continue
            # Never invent unverified cross-polyline shortcuts inside nostep circles
            if ((active[u] & NF_NOSTEP) or (active[v] & NF_NOSTEP)) and int(self.n_poly[u]) != int(self.n_poly[v]):
                continue
            if self._bad_edge_yd(
                float(self.nx[u]),
                float(self.ny[u]),
                float(self.nx[v]),
                float(self.ny[v]),
                hz,
                wt,
                exact_shapes,
            ):
                continue
            d = math.hypot(float(self.nx[v] - self.nx[u]), float(self.ny[v] - self.ny[u]))
            both_v = bool((active[u] & NF_VERIFIED) and (active[v] & NF_VERIFIED))
            fl = EF_JOIN | (EF_VERIFIED if both_v else 0)
            if (u, v) not in edges:
                edges[(u, v)] = [EK_JOIN, fl, d]
                n_local_joins += 1
            if (v, u) not in edges:
                edges[(v, u)] = [EK_JOIN, fl, d]
                n_local_joins += 1

        # Build spatial index now for joins.tsv & portals.tsv snapping
        self._rebuild_spatial_index()

        # Explicit joins.tsv (star-hub snapping: O(M+N) instead of O(M*N), works inside levels!)
        n_explicit_joins = 0
        joins_pairs = []
        for r in _read_tsv(self._path("joins.tsv")):
            x0, y0 = _ffloat(r.get("x0")), _ffloat(r.get("y0"))
            x1, y1 = _ffloat(r.get("x1")), _ffloat(r.get("y1"))
            if None in (x0, y0, x1, y1):
                continue
            ax, ay = self.to_yd(x0, y0)
            bx, by = self.to_yd(x1, y1)
            na = self._nodes_within(ax, ay, JOINS_SNAP_YD)
            nb = self._nodes_within(bx, by, JOINS_SNAP_YD)
            if not na or not nb:
                continue
            best_a = self._pick_snap_representatives(na, ax, ay)
            best_b = self._pick_snap_representatives(nb, bx, by)
            hub_a = best_a[0]
            hub_b = best_b[0]
            pairs_j = [(u, hub_b) for u in best_a] + [(hub_a, v) for v in best_b]
            for u, v in pairs_j:
                if u == v:
                    continue
                d = math.hypot(float(self.nx[v] - self.nx[u]), float(self.ny[v] - self.ny[u]))
                fl = EF_JOIN | EF_VERIFIED
                joins_pairs.append((int(u), int(v)))
                if (u, v) not in edges:
                    edges[(u, v)] = [EK_JOIN, fl, d]
                    n_explicit_joins += 1
                if (v, u) not in edges:
                    edges[(v, u)] = [EK_JOIN, fl, d]
                    n_explicit_joins += 1
        self.joins_pairs = joins_pairs

        # Explicit portals.tsv (heading-filtered star-hub directed tp edges)
        n_portals = 0
        portals_meta = []
        portal_seen = set()
        for r in _read_tsv(self._path("portals.tsv")):
            x0, y0 = _ffloat(r.get("x0")), _ffloat(r.get("y0"))
            x1, y1 = _ffloat(r.get("x1")), _ffloat(r.get("y1"))
            phd = _ffloat(r.get("heading"), None)
            if None in (x0, y0, x1, y1):
                continue
            ax, ay = self.to_yd(x0, y0)
            bx, by = self.to_yd(x1, y1)
            na = self._nodes_within(ax, ay, PORTAL_SNAP_YD)
            nb = self._nodes_within(bx, by, PORTAL_SNAP_YD)
            if not na or not nb:
                continue
            ua_all = self._pick_snap_representatives(na, ax, ay)
            if phd is not None and len(ua_all) > 1:
                ua = []
                for u in ua_all:
                    ux, uy = float(self.n_hx[u]), float(self.n_hy[u])
                    if ux * ux + uy * uy > 1e-6:
                        nhd = math.degrees(math.atan2(uy, ux)) % 360.0
                        if abs((nhd - phd + 180.0) % 360.0 - 180.0) <= 60.0:
                            ua.append(u)
                if not ua:
                    ua = ua_all[:4]
            else:
                ua = ua_all
            vb = self._pick_snap_representatives(nb, bx, by)
            hub_u = ua[0]
            hub_v = vb[0]
            pairs_p = [(u, hub_v) for u in ua] + [(hub_u, v) for v in vb]
            level_transfer = (any(self.n_zone[i] for _, i in na + nb) or
                              any(shape_contains_yd(sh, ax, ay) or shape_contains_yd(sh, bx, by)
                                  for sh in levels_shapes))
            psrc = r.get("src") or ""
            if level_transfer:
                if psrc.startswith("exec:") and psrc.endswith(":tp") and psrc[5:-3]:
                    pairs_p = self._explicit_transfer(na, nb, phd, levels_shapes)
                else:
                    pairs_p = self._level_portal(r, ax, ay, bx, by, phd, sample_node)
            pnote = r.get("note") or ""
            for u, v in pairs_p:
                if u == v:
                    continue
                if (u, v) not in edges or edges[(u, v)][0] != EK_PORTAL:
                    edges[(u, v)] = [EK_PORTAL, EF_PORTAL | EF_VERIFIED, PORTAL_COST]
                    n_portals += 1
                if (int(u), int(v)) not in portal_seen:
                    portal_seen.add((int(u), int(v)))
                    portals_meta.append({
                        "tail": int(u),
                        "head": int(v),
                        "x0": float(x0),
                        "y0": float(y0),
                        "x1": float(x1),
                        "y1": float(y1),
                        "heading": float(phd) if phd is not None else None,
                        "src": psrc,
                        "note": pnote,
                        "level_transfer": bool(level_transfer),
                        "head_poly": int(self.n_poly[v]),
                        "head_arc": float(self.n_arc[v]),
                    })
        self.portals_meta = portals_meta

        # Annotate edges with avoid & against-drop flags
        drop_cells = defaultdict(list)
        for ax, ay, bx, by, hd, ms in obs["drops"]:
            mx, my = 0.5 * (ax + bx), 0.5 * (ay + by)
            # Invert the same 3x3 lookup. Most edge midpoints have no nearby
            # drop, so they require neither nine lookups nor a heading.
            ci, cj = math.floor(mx), math.floor(my)
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    drop_cells[(ci + di, cj + dj)].append((mx, my, hd))

        for edge_no, ((u, v), rec) in enumerate(edges.items()):
            if edge_no % 4096 == 0:
                _stop_point()
            if (active[u] & NF_AVOID) or (active[v] & NF_AVOID):
                rec[1] |= EF_AVOID
            if rec[0] != EK_PORTAL:
                # Check if edge goes against a recorded drop without strong verified reverse
                if edge_exec.get((u, v), 0) == 0:
                    mx = 0.5 * (float(self.nx[u]) + float(self.nx[v]))
                    my = 0.5 * (float(self.ny[u]) + float(self.ny[v]))
                    ci, cj = int(math.floor(mx)), int(math.floor(my))
                    nearby = drop_cells.get((ci, cj))
                    if not nearby:
                        continue
                    ehd = math.degrees(
                        math.atan2(
                            float(self.ny[v] - self.ny[u]),
                            float(self.nx[v] - self.nx[u]),
                        )
                    ) % 360.0
                    for dmx, dmy, dhd in nearby:
                        if (mx - dmx) ** 2 + (my - dmy) ** 2 <= 2.25:
                            if abs((ehd - dhd + 180.0) % 360.0 - 180.0) >= 120.0:
                                rec[1] |= EF_AGAINST_DROP
                                break

        # Pack into flat CSR arrays
        adj_lists = [[] for _ in range(nn)]
        for edge_no, ((u, v), (kind, fl, d)) in enumerate(edges.items()):
            if edge_no % 4096 == 0:
                _stop_point()
            adj_lists[u].append((v, kind, fl, d))

        indptr = np.zeros(nn + 1, np.int32)
        total_e = 0
        for u in range(nn):
            adj_lists[u].sort(key=lambda item: item[0])
            total_e += len(adj_lists[u])
            indptr[u + 1] = total_e

        nbr = np.empty(total_e, np.int32)
        edge_kind = np.empty(total_e, np.uint8)
        edge_flags = np.empty(total_e, np.uint16)
        edge_dist = np.empty(total_e, np.float32)

        pos = 0
        for u in range(nn):
            for v, kind, fl, d in adj_lists[u]:
                nbr[pos] = v
                edge_kind[pos] = kind
                edge_flags[pos] = fl
                edge_dist[pos] = d
                pos += 1

        self.indptr = indptr
        self.nbr = nbr
        self.edge_kind = edge_kind
        self.edge_flags = edge_flags
        self.edge_dist = edge_dist
        t_csr = time.perf_counter()

        # Re-read observations directly from disk without rebuilding topology
        # Restore full observation water set before initial observation weighting & blocking
        self._nonshape_water_cells = dyn_nonshape_wat
        self.water_cells = dyn_nonshape_wat | shape_wat
        self._has_footprint_cells = True
        _stop_point()
        self.reweight_observations(
            water_cells=self.water_cells,
            contacts=self.contacts,
            seed_suspect=self.seed_suspect,
            stalls=obs["stalls"],
        )
        t_price = time.perf_counter()

        # Optional 3D corridor clearance injection
        t_3d_s = 0.0
        _stop_point()
        if walkgrid_path and os.path.isfile(walkgrid_path):
            t3_0 = time.perf_counter()
            self.inject_3d_clearance(walkgrid_path)
            t_3d_s = time.perf_counter() - t3_0

        t_end = time.perf_counter()
        self.build_stats = {
            "nodes": nn,
            "edges": total_e,
            "avg_degree": (total_e / float(nn)) if nn else 0.0,
            "levels_nodes": int(self.n_zone.sum()),
            "verified_nodes": int(((self.n_flags & NF_VERIFIED) != 0).sum()),
            "local_joins": n_local_joins,
            "explicit_joins": n_explicit_joins,
            "portals": n_portals,
            "input_resampled_samples": n_samples,
            "input_polylines": n_polys,
            "t_obs_s": t_obs - t_start,
            "t_stream_s": t_stream - t_obs,
            "t_cluster_s": t_cluster - t_stream,
            "t_csr_s": t_csr - t_cluster,
            "t_price_s": t_price - t_csr,
            "t_3d_s": t_3d_s,
            "t_2d_total_s": t_price - t_start,
            "t_total_s": t_end - t_start,
        }
        if not quiet:
            print(
                "CorridorMap built: nodes=%d edges=%d (avg_deg=%.2f) 2d=%.3fs 3d=%.3fs total=%.3fs"
                % (
                    nn,
                    total_e,
                    self.build_stats["avg_degree"],
                    self.build_stats["t_2d_total_s"],
                    t_3d_s,
                    self.build_stats["t_total_s"],
                )
            )
        return self.build_stats

    def _nodes_within(self, wx, wy, radius):
        r2 = radius * radius
        ri = int(math.ceil(radius))
        ci = int(math.floor(wx))
        cj = int(math.floor(wy))
        out = []
        for di in range(-ri, ri + 1):
            for dj in range(-ri, ri + 1):
                for nid in self._cell_nodes.get((ci + di, cj + dj), ()):
                    dx = float(self.nx[nid]) - wx
                    dy = float(self.ny[nid]) - wy
                    d2 = dx * dx + dy * dy
                    if d2 <= r2:
                        out.append((d2, nid))
        out.sort()
        return out

    def _explicit_transfer(self, na, nb, heading, levels):
        """An explicit executor link can connect two separate locations.

        Its two corridors must be independently unambiguous. This is never
        a fallback for an incomplete recording or for a same-building jump.
        """
        if (not na or not nb or heading is None or not 0 <= heading < 360 or
                any(candidates[0][0] > (NODE_STEP / 2.0) ** 2 or
                    len({int(self.n_poly[i]) for _, i in candidates}) != 1
                    for candidates in (na, nb))):
            return []
        u, v = na[0][1], nb[0][1]
        if (self.n_poly[u] == self.n_poly[v] or self.n_ind[u] < 0 or self.n_ind[u] != self.n_ind[v]
                or not (self.n_flags[u] & self.n_flags[v] & NF_VERIFIED)
                or math.hypot(self.nx[u] - self.nx[v], self.ny[u] - self.ny[v]) < 5.0
                or any(shape_contains_yd(sh, self.nx[u], self.ny[u])
                       and shape_contains_yd(sh, self.nx[v], self.ny[v]) for sh in levels)):
            return []
        hx, hy = float(self.n_hx[u]), float(self.n_hy[u])
        hd = math.degrees(math.atan2(hy, hx))
        return [(u, v)] if (math.hypot(hx, hy) > 1e-6 and
                            abs((hd - heading + 180.0) % 360.0 - 180.0) <= 15.0) else []

    def _level_portal(self, row, ax, ay, bx, by, heading, path_nodes):
        """A recorded transfer connects its own last and first samples only.

        Inside a levels area an unrelated road may pass directly underneath
        the portal. Proximity, heading and even INDOORS are not floor proof.
        Require the corresponding break of this recording, in its direction.
        """
        src = row.get("src") or ""
        if src.startswith("demo:"):
            src = "seed:demo_" + src[5:]
        if (not src.startswith("seed:") or not src[5:] or heading is None or
                not 0 <= heading < 360 or not math.hypot(bx - ax, by - ay) >= 5.0):
            return []
        hits = []
        for k, name in enumerate(self.seed_poly_srcs[:-1]):
            if name.rpartition(":")[0] != src:
                continue
            before = name.rpartition(":")[2]
            after = self.seed_poly_srcs[k + 1]
            if not before.isdecimal() or len(before) > 10 or after != src + ":" + str(int(before) + 1):
                continue
            j = int(self.seed_pt_starts[k + 1])
            u, v = int(path_nodes[j - 1]), int(path_nodes[j])
            if u < 0 or v < 0 or u == v or self.n_poly[u] != k or self.n_poly[v] != k + 1:
                continue
            if not 0 < self.seed_pt_t[j] - self.seed_pt_t[j - 1] <= SEED_JOIN_S + 1e-6:
                continue
            if not (math.hypot(self.nx[u] - ax, self.ny[u] - ay) <= PORTAL_SAMPLE_YD and
                    math.hypot(self.nx[v] - bx, self.ny[v] - by) <= PORTAL_SAMPLE_YD):
                continue
            hx, hy = float(self.n_hx[u]), float(self.n_hy[u])
            if not math.hypot(hx, hy) > 1e-6:
                continue
            hd = math.degrees(math.atan2(hy, hx))
            if abs((hd - heading + 180.0) % 360.0 - 180.0) <= 60.0:
                hits.append((u, v))
        return hits if len(hits) == 1 else []

    def _pick_snap_representatives(self, cand_list, wx, wy):
        """Pick nearest node outside levels, or nearest node per polyline inside levels."""
        if not cand_list:
            return []
        by_poly = {}
        non_lvl = None
        for d2, nid in cand_list:
            if self.n_zone[nid]:
                p = int(self.n_poly[nid])
                if p not in by_poly:
                    by_poly[p] = nid
            elif non_lvl is None:
                non_lvl = nid
        out = list(by_poly.values())
        if non_lvl is not None:
            out.append(non_lvl)
        return out

    def reload_observations_and_reweight(self):
        """Re-read observation TSVs (mmwater, contacts, stalls, retract, water_known)
        and reprice CSR edge weights in-place without rebuilding graph topology."""
        obs = self._load_observations()
        mm_kept = set(c for c in obs["mm_near"] if c not in self.vcentre)
        new_susp = set(c for c in mm_kept if c in self.seed_cells)
        water_weak = set(c for c in mm_kept if c not in self.seed_cells)
        walked_pts = self.seed_cells | self.vcentre
        shape_wat = set(c for c in obs["shape_wat"] if c not in walked_pts)
        self._nonshape_water_cells = obs["water_strong"] | water_weak
        new_water = self._nonshape_water_cells | shape_wat
        self.hazard_cells = obs["shape_haz"] | obs["fall_haz"]
        return self.reweight_observations(
            water_cells=new_water,
            contacts=self.contacts,
            seed_suspect=new_susp,
            stalls=obs["stalls"],
        )

    def reweight_observations(
        self,
        water_cells=None,
        contacts=None,
        seed_suspect=None,
        stalls=None,
    ):
        """Incrementally recompute CSR edge weights from current observations.

        Topology (indptr/nbr) is never rebuilt, eliminating the 33 GiB rebuild
        cliff when mmwater / seed_suspect / contacts change mid-session.
        Returns elapsed seconds.
        """
        t0 = time.perf_counter()
        if water_cells is not None:
            self.water_cells = set(water_cells)
        if contacts is not None:
            self.contacts = list(contacts)
        # The second price pass after 3D clearance has no observation
        # arguments. Keep the filtered stalls until a refresh replaces
        # them, including the explicit empty list after an ignore.
        if stalls is not None:
            self._stalls = list(stalls)
        if seed_suspect is not None:
            self.seed_suspect = set(seed_suspect)

        # Build sparse obstacle cell set (contacts + stall discs)
        obst_cells = set(self.hazard_cells) | set(self.water_cells)
        for cx, cy in self.contacts:
            obst_cells.add((int(math.floor(cx)), int(math.floor(cy))))
        if self._stalls:
            for sx, sy, hd in self._stalls:
                rad = math.radians(hd)
                ax = sx + math.cos(rad) * STALL_AHEAD
                ay = sy + math.sin(rad) * STALL_AHEAD
                rasterize_disc(obst_cells, ax, ay, STALL_R)

        nn = len(self.nx)
        if nn == 0:
            self.weight = np.empty(0, np.float32)
            return time.perf_counter() - t0

        # Tight bounding box around graph nodes for fast Numba distance grids
        pad = int(math.ceil(WATER_BUF)) + 2
        ox = int(math.floor(float(self.nx.min()))) - pad
        oy = int(math.floor(float(self.ny.min()))) - pad
        gx = int(math.floor(float(self.nx.max()))) + pad - ox + 1
        gy = int(math.floor(float(self.ny.max()))) + pad - oy + 1

        if self.water_cells:
            w_arr = np.array(list(self.water_cells), dtype=np.int32)
            wgrid = _dist_grid_kernel(w_arr[:, 0], w_arr[:, 1], WATER_BUF, ox, oy, gx, gy)
        else:
            wgrid = np.full((gx, gy), np.float32(99.0), np.float32)

        if obst_cells:
            o_arr = np.array(list(obst_cells), dtype=np.int32)
            ogrid = _dist_grid_kernel(o_arr[:, 0], o_arr[:, 1], OBST_RANGE, ox, oy, gx, gy)
        else:
            ogrid = np.full((gx, gy), np.float32(99.0), np.float32)

        sgrid = np.zeros((gx, gy), dtype=np.uint8)
        for cx, cy in self.seed_suspect:
            ii = cx - ox
            jj = cy - oy
            if 0 <= ii < gx and 0 <= jj < gy:
                sgrid[ii, jj] = 1

        self._wgrid_meta = (wgrid, ox, oy, gx, gy)
        self._ogrid_meta = (ogrid, ox, oy, gx, gy)
        clr_arg = self.clr_min if len(self.clr_min) == nn else np.empty(0, np.float32)
        node_pen, node_side_k = _node_penalties_kernel(
            self.nx,
            self.ny,
            self.n_flags,
            clr_arg,
            wgrid,
            ogrid,
            sgrid,
            ox,
            oy,
            gx,
            gy,
        )

        # Vectorized CSR weight calculation + full-segment dynamic water/hazard blocking
        total_e = len(self.nbr)
        weight = np.empty(total_e, np.float32)

        # Build combined dynamic cell-blocker grid for both nodes and edges
        cell_blk = set(getattr(self, "_nonshape_water_cells", ())) | set(getattr(self, "_fall_hazard_cells", ()))
        if not cell_blk and (self.water_cells or self.hazard_cells):
            exact_sh_chk = [
                sh for sh in self.shapes
                if sh["cat"] in ("circle", "poly", "field", "wcircle", "wpoly")
            ]
            if not exact_sh_chk:
                cell_blk = set(self.water_cells) | set(self.hazard_cells)
        else:
            shape_only = rasterize_shapes(self.shapes, ("wcircle", "wpoly", "circle", "poly", "field"))
            cell_blk |= (set(self.water_cells) - shape_only)

        bgrid = np.zeros((gx, gy), dtype=np.uint8)
        for cx, cy in cell_blk:
            ii = cx - ox
            jj = cy - oy
            if 0 <= ii < gx and 0 <= jj < gy:
                bgrid[ii, jj] = 1

        exact_shapes = [
            sh for sh in self.shapes
            if sh["cat"] in ("circle", "poly", "field", "wcircle", "wpoly")
        ]
        s_bgrid = None
        if exact_shapes:
            sh_cells = (set(self.water_cells) | set(self.hazard_cells)) - cell_blk
            if sh_cells:
                s_bgrid = np.zeros((gx, gy), dtype=np.uint8)
                for cx, cy in sh_cells:
                    ii = cx - ox
                    jj = cy - oy
                    if 0 <= ii < gx and 0 <= jj < gy:
                        s_bgrid[ii, jj] = 1

        # Update dynamic NF_OBS_BLOCKED on nodes so wet/hazardous nodes are un-snappable
        # while wet and revive automatically once water is retracted or cleared.
        ni_x = np.floor(self.nx).astype(np.int32) - ox
        ni_y = np.floor(self.ny).astype(np.int32) - oy
        in_b = (ni_x >= 0) & (ni_x < gx) & (ni_y >= 0) & (ni_y < gy)
        node_obs_blk = np.zeros(nn, dtype=np.bool_)
        if np.any(in_b):
            idx_in = np.flatnonzero(in_b)
            node_obs_blk[idx_in] = bgrid[ni_x[idx_in], ni_y[idx_in]] != 0
            if s_bgrid is not None:
                sh_node_idx = idx_in[(~node_obs_blk[idx_in]) & (s_bgrid[ni_x[idx_in], ni_y[idx_in]] != 0)]
                for i_n in sh_node_idx:
                    i_int = int(i_n)
                    if self._bad_pt_yd(float(self.nx[i_int]), float(self.ny[i_int]), self.hazard_cells, self.water_cells, exact_shapes):
                        node_obs_blk[i_int] = True
        nf_clean = self.n_flags & np.uint16(0xFFFF ^ NF_OBS_BLOCKED)
        self.n_flags = np.where(node_obs_blk, nf_clean | np.uint16(NF_OBS_BLOCKED), nf_clean).astype(np.uint16)

        if total_e > 0:
            src_idx = np.repeat(np.arange(nn, dtype=np.int32), np.diff(self.indptr))
            dst_idx = self.nbr
            L = self.edge_dist
            k = self.edge_kind

            obs_blk = _edge_obs_blocked_kernel(
                src_idx, dst_idx, self.nx, self.ny, k, bgrid, ox, oy, gx, gy
            ).astype(np.bool_)

            if s_bgrid is not None:
                sh_cand = _edge_obs_blocked_kernel(
                    src_idx, dst_idx, self.nx, self.ny, k, s_bgrid, ox, oy, gx, gy
                )
                for ei in np.flatnonzero(sh_cand):
                    if obs_blk[ei]:
                        continue
                    u = int(src_idx[ei])
                    v = int(dst_idx[ei])
                    ax = float(self.nx[u])
                    ay = float(self.ny[u])
                    bx = float(self.nx[v])
                    by = float(self.ny[v])
                    if (
                        self._bad_pt_yd(ax, ay, self.hazard_cells, self.water_cells, exact_shapes)
                        or self._bad_pt_yd(bx, by, self.hazard_cells, self.water_cells, exact_shapes)
                        or self._bad_edge_yd(ax, ay, bx, by, self.hazard_cells, self.water_cells, exact_shapes)
                    ):
                        obs_blk[ei] = True

            ef_clean = self.edge_flags & np.uint16(0xFFFF ^ EF_OBS_BLOCKED)
            self.edge_flags = np.where(obs_blk, ef_clean | np.uint16(EF_OBS_BLOCKED), ef_clean).astype(np.uint16)
            ef = self.edge_flags

            base = np.where(
                k == EK_PORTAL,
                PORTAL_COST,
                np.where(
                    k == EK_JOIN,
                    L + JOIN_COST,
                    np.where(
                        (ef & EF_VERIFIED) != 0,
                        L * COST_VERIFIED,
                        L * COST_SEED,
                    ),
                ),
            )
            pen_avg = 0.5 * (node_pen[src_idx] + node_pen[dst_idx])
            sk = np.maximum(node_side_k[src_idx], node_side_k[dst_idx])
            w = np.where(k == EK_PORTAL, PORTAL_COST, (base + L * pen_avg) * sk)
            w = np.where(k == EK_REV_EXEC, w * REVERSE_OWN_K, w)
            w = np.where(k == EK_REV_SEED, w * REVERSE_K, w)
            w = np.where((ef & EF_AGAINST_DROP) != 0, w + AGAINST_COST_YD, w)
            weight[:] = w.astype(np.float32)

        self.weight = weight
        return time.perf_counter() - t0

    def ensure_water_grid(self):
        """Ensure _wgrid_meta is populated from self.water_cells (e.g. after cold load_npz)."""
        nn = len(self.nx)
        if nn == 0:
            self._wgrid_meta = None
            return
        pad = int(math.ceil(WATER_BUF)) + 2
        ox = int(math.floor(float(self.nx.min()))) - pad
        oy = int(math.floor(float(self.ny.min()))) - pad
        gx = int(math.floor(float(self.nx.max()))) + pad - ox + 1
        gy = int(math.floor(float(self.ny.max()))) + pad - oy + 1
        if self.water_cells:
            w_arr = np.array(list(self.water_cells), dtype=np.int32)
            wgrid = _dist_grid_kernel(w_arr[:, 0], w_arr[:, 1], WATER_BUF, ox, oy, gx, gy)
        else:
            wgrid = np.full((gx, gy), np.float32(99.0), np.float32)
        self._wgrid_meta = (wgrid, ox, oy, gx, gy)

    def apply_closed_overlays(self, closed_places=None, closed_edges=None):
        """Apply directional closed_places and transfer/junction closed_edges onto EF_CLOSED_BLOCKED."""
        self._closed_places = list(closed_places or ())
        total_e = len(self.nbr)
        if total_e == 0:
            return 0
        ef = (self.edge_flags & np.uint16(0xFFFF ^ EF_CLOSED_BLOCKED)).astype(np.uint16)
        n_blk = 0
        nx = self.nx
        ny = self.ny
        indptr = self.indptr
        nbr = self.nbr
        ek = self.edge_kind
        buckets = self._cell_nodes

        # 1. Directional closed places (navmap.crosses_closed semantics)
        for cp in (closed_places or ()):
            ci = int(math.floor(cp["wx"]))
            cj = int(math.floor(cp["wy"]))
            for di in range(-4, 5):
                for dj in range(-4, 5):
                    for u in buckets.get((ci + di, cj + dj), ()):
                        ax = float(nx[u])
                        ay = float(ny[u])
                        s_e = int(indptr[u])
                        e_e = int(indptr[u + 1])
                        for ei in range(s_e, e_e):
                            if ek[ei] == EK_PORTAL:
                                continue
                            v = int(nbr[ei])
                            if _crosses_closed_yd(ax, ay, float(nx[v]), float(ny[v]), cp):
                                if (ef[ei] & EF_CLOSED_BLOCKED) == 0:
                                    ef[ei] |= np.uint16(EF_CLOSED_BLOCKED)
                                    n_blk += 1

        # 2. Transfer / junction closed edges (closed_edges.tsv, both directions)
        for rec in (closed_edges or ()):
            ax_, ay_, bx_, by_ = rec
            mx_ = 0.5 * (ax_ + bx_)
            my_ = 0.5 * (ay_ + by_)
            rad = int(math.ceil(math.hypot(bx_ - ax_, by_ - ay_) * 0.5 + 2.0))
            ci = int(math.floor(mx_))
            cj = int(math.floor(my_))
            for di in range(-rad, rad + 1):
                for dj in range(-rad, rad + 1):
                    for u in buckets.get((ci + di, cj + dj), ()):
                        ux = float(nx[u])
                        uy = float(ny[u])
                        if _dist_pt_seg(ux, uy, ax_, ay_, bx_, by_) > 0.6:
                            continue
                        s_e = int(indptr[u])
                        e_e = int(indptr[u + 1])
                        for ei in range(s_e, e_e):
                            if ek[ei] != EK_JOIN:
                                continue
                            v = int(nbr[ei])
                            if _dist_pt_seg(float(nx[v]), float(ny[v]), ax_, ay_, bx_, by_) <= 0.6:
                                if (ef[ei] & EF_CLOSED_BLOCKED) == 0:
                                    ef[ei] |= np.uint16(EF_CLOSED_BLOCKED)
                                    n_blk += 1

        self.edge_flags = ef
        return n_blk

    def inject_3d_clearance(self, walkgrid_path, max_ray_yd=6.0, z_hints=None):
        """Inject true 3D wall/drop clearance and floor elevation from walkgrid_dd.npz."""
        if not map_spec(self.mapid).grid:
            raise ValueError("no_walkgrid")
        hints = (np.full(len(self.nx), np.nan) if z_hints is None else np.asarray(z_hints, np.float64))
        if hints.shape != (len(self.nx),):
            raise ValueError("bad_height_count")
        with np.load(walkgrid_path, allow_pickle=False) as d:
            bbox, cell_yd, nci, ncj = grid_header(d, self.mapid)
            cs = np.asarray(d["cs"], np.int64)
            fz = np.asarray(d["fz"], np.float32)
            ff = np.asarray(d["ff"], np.uint8)
            mask = np.asarray(d["mask"], np.uint8)
        if (len(cs) != nci * ncj + 1 or cs[0] or cs[-1] != len(fz) or
                len(ff) != len(fz) or len(mask) != len(fz) or np.any(cs[1:] < cs[:-1])):
            raise ValueError("bad_grid_arrays")
        x0 = float(bbox[0])
        y0 = float(bbox[2])

        (
            self.clr_left,
            self.clr_right,
            self.clr_min,
            self.floor_z,
            self.floor_cnt,
            self.open_sky,
        ) = _inject_3d_kernel(
            self.nx,
            self.ny,
            self.n_ind,
            self.n_hx,
            self.n_hy,
            self.sx,
            self.sy,
            x0,
            y0,
            cell_yd,
            nci,
            ncj,
            cs,
            fz,
            ff,
            mask,
            float(max_ray_yd),
            map_spec(self.mapid).transform,
            bbox[1],
            bbox[3],
            hints,
            self.mapid == 1455,
        )

        # Update node 3D flags & reprice with 3D side clearance
        wg_meta = getattr(self, "_wgrid_meta", None)
        for i in range(len(self.nx)):
            if self.open_sky[i]:
                self.n_flags[i] |= np.uint16(NF_OPEN_SKY)
            if self.floor_cnt[i] > 1:
                self.n_flags[i] |= np.uint16(NF_MULTIFLOOR_3D)
            wd = 99.0
            if wg_meta is not None:
                wgrid, ox, oy, gx, gy = wg_meta
                ii = int(math.floor(self.nx[i])) - ox
                jj = int(math.floor(self.ny[i])) - oy
                if 0 <= ii < gx and 0 <= jj < gy:
                    wd = float(wgrid[ii, jj])
            is_narrow = (
                (self.clr_min[i] >= 0.0 and self.clr_min[i] < 1.2)
                or wd < 3.0
                or self.n_zone[i] != 0
            )
            if is_narrow:
                self.n_flags[i] |= np.uint16(NF_NARROW_3D)

        self.reweight_observations()

    def should_ingest_walk(
        self,
        samples_map_xy,
        has_new_contact=False,
        has_new_stall=False,
        has_new_water=False,
        has_new_drop=False,
        cover_radius_yd=0.80,
    ):
        """Walk ingest gate: decide whether a completed walk needs topology append.

        Returns (need_topology_append: bool, need_reweight: bool, reason: str).
        """
        r2 = cover_radius_yd * cover_radius_yd
        ri = int(math.ceil(cover_radius_yd))
        uncovered = 0
        for pt in samples_map_xy:
            mx, my = float(pt[0]), float(pt[1])
            ind = int(pt[2]) if len(pt) >= 3 else -1
            wx, wy = self.to_yd(mx, my)
            ci, cj = int(math.floor(wx)), int(math.floor(wy))
            covered = False
            for di in range(-ri, ri + 1):
                for dj in range(-ri, ri + 1):
                    for nid in self._cell_nodes.get((ci + di, cj + dj), ()):
                        if (self.n_flags[nid] & NF_VERIFIED) == 0:
                            continue
                        ni = int(self.n_ind[nid])
                        if (ind == 0 and ni == 1) or (ind == 1 and ni == 0):
                            continue
                        dx = float(self.nx[nid]) - wx
                        dy = float(self.ny[nid]) - wy
                        if dx * dx + dy * dy <= r2:
                            covered = True
                            break
                    if covered:
                        break
                if covered:
                    break
            if not covered:
                uncovered += 1
                break

        if uncovered > 0:
            return True, True, "new_ground"
        if has_new_stall or has_new_drop:
            return True, True, "new_hazard_or_drop"
        if has_new_contact or has_new_water:
            return False, True, "reweight_only"
        return False, False, "clean_verified_corridor"

    def connector_ok_yd(self, ax, ay, bx, by, nid=None, allow_avoid=False, closed_places=None):
        """Validate straight entry segment from (ax, ay) to candidate node (bx, by) in yards.

        Rejects any connector crossing directional closed_places, water, hazard, exact nogo
        shapes, or (when allow_avoid is False) avoid shapes. Recorded lines inside nostep
        circles remain usable (nostep only blocks off-line explore, sidesteps, and interact2).
        """
        if nid is not None:
            fl = int(self.n_flags[nid])
            if (fl & NF_OBS_BLOCKED):
                return False
            if (not allow_avoid) and (fl & NF_AVOID):
                return False
        cps = self._closed_places if closed_places is None else closed_places
        for cp in (cps or ()):
            if _crosses_closed_yd(ax, ay, bx, by, cp):
                return False
        exact_shapes = [
            sh for sh in self.shapes
            if sh["cat"] in ("circle", "poly", "field", "wcircle", "wpoly")
        ]
        avoid_shapes = [] if allow_avoid else [sh for sh in self.shapes if sh["cat"] == "avoid"]
        dist = math.hypot(bx - ax, by - ay)
        if dist <= 1e-6:
            if self._bad_pt_yd(bx, by, self.hazard_cells, self.water_cells, exact_shapes):
                return False
            for sh in avoid_shapes:
                if shape_contains_yd(sh, bx, by):
                    return False
            return True
        steps = max(1, int(math.ceil(dist / 0.25)))
        for k in range(1, steps + 1):
            t = k / float(steps)
            px = ax + (bx - ax) * t
            py = ay + (by - ay) * t
            if self._bad_pt_yd(px, py, self.hazard_cells, self.water_cells, exact_shapes):
                return False
            for sh in avoid_shapes:
                if shape_contains_yd(sh, px, py):
                    return False
        return True

    def snap_nodes(self, mx, my, max_yd=3.0, indoors=None, allow_avoid=False, strict_indoors=False):
        """Find candidate graph nodes within max_yd of map percent (mx, my)."""
        wx, wy = self.to_yd(mx, my)
        cands = self._nodes_within(wx, wy, max_yd)
        out = []
        for d2, nid in cands:
            fl = int(self.n_flags[nid])
            if (fl & NF_OBS_BLOCKED):
                continue
            if not allow_avoid and (fl & NF_AVOID):
                continue
            if indoors is not None and self.n_ind[nid] != -1 and int(self.n_ind[nid]) != int(indoors):
                continue
            out.append((math.sqrt(d2), nid))
        if not out and indoors is not None and not strict_indoors:
            # Never fall back to contradicting indoors inside a levels zone!
            for d2, nid in cands:
                if self.n_zone[nid] != 0:
                    continue
                fl = int(self.n_flags[nid])
                if (fl & NF_OBS_BLOCKED):
                    continue
                if not allow_avoid and (fl & NF_AVOID):
                    continue
                out.append((math.sqrt(d2), nid))
        return out

    def plan(
        self,
        start_map_xy,
        goal_map_xy,
        start_snap=3.5,
        goal_snap=3.5,
        allow_avoid=False,
        verified_only=False,
        start_indoors=None,
        goal_indoors=None,
        forced_start_nodes=None,
        forced_goal_nodes=None,
        only_poly=None,
        only_nodes=None,
    ):
        """Find optimal path on flat CSR graph using compiled Numba A*.

        Returns dict with ok, points_map, nodes, cost, length_yd, expanded,
        plan_ms, narrow_frac, portals, reason.
        """
        t0 = time.perf_counter()
        if len(self.nx) == 0:
            return {"ok": False, "reason": "empty_graph", "plan_ms": 0.0}

        sx_yd, sy_yd = self.to_yd(start_map_xy[0], start_map_xy[1])
        if forced_start_nodes is not None:
            scands = sorted(forced_start_nodes, key=lambda q: q[0])
            scands = [
                (d, nid) for d, nid in scands
                if (self.n_flags[nid] & NF_OBS_BLOCKED) == 0
                and (allow_avoid or (self.n_flags[nid] & NF_AVOID) == 0)
            ]
            if only_poly is not None:
                scands = [(d, nid) for d, nid in scands if int(self.n_poly[nid]) == int(only_poly)]
            if only_nodes is not None:
                scands = [(d, nid) for d, nid in scands if nid in only_nodes]
            if scands:
                d0_f = scands[0][0]
                scands = [
                    (d, nid) for d, nid in scands
                    if d <= d0_f + 0.3
                    and self.connector_ok_yd(
                        sx_yd, sy_yd, float(self.nx[nid]), float(self.ny[nid]),
                        nid=nid, allow_avoid=allow_avoid,
                    )
                ]
        else:
            scands = self.snap_nodes(
                start_map_xy[0], start_map_xy[1], max_yd=start_snap,
                indoors=start_indoors, allow_avoid=allow_avoid,
                strict_indoors=False,
            )
            if only_poly is not None:
                scands = [(d, nid) for d, nid in scands if int(self.n_poly[nid]) == int(only_poly)]
            if only_nodes is not None:
                scands = [(d, nid) for d, nid in scands if nid in only_nodes]
            scands = [
                (d, nid) for d, nid in scands
                if self.connector_ok_yd(
                    sx_yd, sy_yd, float(self.nx[nid]), float(self.ny[nid]),
                    nid=nid, allow_avoid=allow_avoid,
                )
            ]
        if not scands:
            return {
                "ok": False,
                "reason": "no_start_node",
                "plan_ms": (time.perf_counter() - t0) * 1000.0,
            }

        if forced_goal_nodes is not None:
            gcands = sorted(forced_goal_nodes, key=lambda q: q[0])
            gcands = [
                (d, nid) for d, nid in gcands
                if (self.n_flags[nid] & NF_OBS_BLOCKED) == 0
                and (allow_avoid or (self.n_flags[nid] & NF_AVOID) == 0)
            ]
        else:
            gcands = self.snap_nodes(
                goal_map_xy[0], goal_map_xy[1], max_yd=goal_snap,
                indoors=goal_indoors, allow_avoid=allow_avoid,
                strict_indoors=False,
            )
        if only_poly is not None:
            gcands = [(d, nid) for d, nid in gcands if int(self.n_poly[nid]) == int(only_poly)]
        if only_nodes is not None:
            gcands = [(d, nid) for d, nid in gcands if nid in only_nodes]
        if not gcands:
            return {
                "ok": False,
                "reason": "no_goal_node",
                "plan_ms": (time.perf_counter() - t0) * 1000.0,
            }

        # Keep closest snap band outside levels, plus nearest node per distinct
        # polyline inside levels zones so multi-floor stands never miss their floor.
        def _select_band(cands, band_yd):
            dmin = cands[0][0]
            out = []
            seen_poly = set()
            for d, nid in cands:
                if self.n_zone[nid]:
                    p = int(self.n_poly[nid])
                    if p not in seen_poly:
                        seen_poly.add(p)
                        out.append((d, nid))
                elif d <= dmin + band_yd and len(out) < 12:
                    out.append((d, nid))
            return out[:16]

        scands_use = scands if forced_start_nodes is not None else _select_band(scands, 0.3)
        gcands_use = gcands if forced_goal_nodes is not None else _select_band(gcands, 0.3)

        starts = np.array([nid for _, nid in scands_use], dtype=np.int32)
        start_costs = np.array([d for d, _ in scands_use], dtype=np.float64)
        goal_mask = np.zeros(len(self.nx), dtype=np.uint8)
        for _, nid in gcands_use:
            goal_mask[nid] = 1

        gx_tgt, gy_tgt = self.to_yd(goal_map_xy[0], goal_map_xy[1])
        forbid = np.uint16(EF_ANY_BLOCKED | (0 if allow_avoid else EF_AVOID))
        req = np.uint16(EF_VERIFIED if verified_only else 0)
        ef_use = self.edge_flags
        if only_poly is not None or only_nodes is not None:
            nn = len(self.nx)
            allowed = np.ones(nn, dtype=np.bool_)
            if only_poly is not None:
                allowed &= (self.n_poly == int(only_poly))
            if only_nodes is not None:
                m_nodes = np.zeros(nn, dtype=np.bool_)
                for nid in only_nodes:
                    if 0 <= nid < nn:
                        m_nodes[nid] = True
                allowed &= m_nodes
            if len(self.nbr) > 0:
                bad_v = ~allowed[self.nbr]
                ef_use = np.where(bad_v, ef_use | np.uint16(EF_STALL_BLOCKED), ef_use).astype(np.uint16)

        found, cost, expanded, parent = _astar_csr(
            self.indptr,
            self.nbr,
            self.weight,
            ef_use,
            self.nx,
            self.ny,
            starts,
            start_costs,
            goal_mask,
            float(gx_tgt),
            float(gy_tgt),
            forbid,
            req,
        )
        plan_ms = (time.perf_counter() - t0) * 1000.0
        if found < 0:
            return {
                "ok": False,
                "reason": "noroute",
                "expanded": int(expanded),
                "plan_ms": plan_ms,
            }

        # Reconstruct node path
        path = []
        cur = int(found)
        while cur >= 0:
            path.append(cur)
            cur = int(parent[cur])
        path.reverse()

        pts_map = []
        length_yd = 0.0
        n_narrow = 0
        portals = 0
        for idx, nid in enumerate(path):
            pts_map.append(self.to_map(self.nx[nid], self.ny[nid]))
            if self.n_flags[nid] & NF_NARROW_3D:
                n_narrow += 1
            if idx > 0:
                prev = path[idx - 1]
                d = math.hypot(
                    float(self.nx[nid] - self.nx[prev]),
                    float(self.ny[nid] - self.ny[prev]),
                )
                if d > 5.0:
                    portals += 1
                else:
                    length_yd += d

        return {
            "ok": True,
            "reason": "ok",
            "nodes": path,
            "points_map": pts_map,
            "cost": float(cost),
            "length_yd": float(length_yd),
            "expanded": int(expanded),
            "plan_ms": float(plan_ms),
            "narrow_frac": (n_narrow / float(len(path))) if path else 0.0,
            "portals": portals,
        }

    def save_npz(self, path):
        """Serialize compact CorridorMap to single compressed .npz file."""
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        joins_arr = (
            np.array(self.joins_pairs, dtype=np.int32).reshape(-1, 2)
            if self.joins_pairs
            else np.empty((0, 2), dtype=np.int32)
        )
        portals_bytes = np.frombuffer(
            json.dumps(self.portals_meta, ensure_ascii=True).encode("ascii"),
            dtype=np.uint8,
        )
        vc_arr = (
            np.array(sorted(self.vcentre), dtype=np.int32).reshape(-1, 2)
            if self.vcentre
            else np.empty((0, 2), dtype=np.int32)
        )
        sc_arr = (
            np.array(sorted(self.seed_cells), dtype=np.int32).reshape(-1, 2)
            if self.seed_cells
            else np.empty((0, 2), dtype=np.int32)
        )
        seed_srcs_bytes = np.frombuffer(
            json.dumps(list(self.seed_poly_srcs or ()), ensure_ascii=True).encode("ascii"),
            dtype=np.uint8,
        )
        np.savez_compressed(
            path,
            meta=np.array([self.mapid, self.sx, self.sy], dtype=np.float64),
            nx=self.nx,
            ny=self.ny,
            n_ind=self.n_ind,
            n_zone=self.n_zone,
            n_flags=self.n_flags,
            n_passes=self.n_passes,
            n_poly=self.n_poly,
            n_arc=self.n_arc,
            n_hx=self.n_hx,
            n_hy=self.n_hy,
            clr_left=self.clr_left,
            clr_right=self.clr_right,
            clr_min=self.clr_min,
            floor_z=self.floor_z,
            floor_cnt=self.floor_cnt,
            open_sky=self.open_sky,
            indptr=self.indptr,
            nbr=self.nbr,
            edge_dist=self.edge_dist,
            edge_kind=self.edge_kind,
            edge_flags=self.edge_flags,
            weight=self.weight,
            joins_pairs=joins_arr,
            portals_json=portals_bytes,
            vcentre_cells=vc_arr,
            seed_cells=sc_arr,
            has_footprint_cells=np.array([1], dtype=np.uint8),
            seed_poly_srcs_json=seed_srcs_bytes,
            seed_pt_starts=self.seed_pt_starts,
            seed_pt_x=self.seed_pt_x,
            seed_pt_y=self.seed_pt_y,
            seed_pt_t=self.seed_pt_t,
            has_seed_proof_meta=np.array([1], dtype=np.uint8),
        )

    @classmethod
    def load_npz(cls, path, nav_dir=None):
        """Load compact CorridorMap from single .npz file."""
        d = np.load(path, allow_pickle=False)
        meta = d["meta"]
        m = cls(mapid=int(meta[0]), nav_dir=nav_dir, sx=float(meta[1]), sy=float(meta[2]))
        m.nx = np.asarray(d["nx"], np.float32)
        m.ny = np.asarray(d["ny"], np.float32)
        m.n_ind = np.asarray(d["n_ind"], np.int8)
        m.n_zone = np.asarray(d["n_zone"], np.uint8)
        m.n_flags = np.asarray(d["n_flags"], np.uint16)
        m.n_passes = np.asarray(d["n_passes"], np.int32)
        m.n_poly = np.asarray(d["n_poly"], np.int32)
        m.n_arc = np.asarray(d["n_arc"], np.float32) if "n_arc" in d.files else np.zeros(len(m.nx), np.float32)
        m.n_hx = np.asarray(d["n_hx"], np.float32)
        m.n_hy = np.asarray(d["n_hy"], np.float32)
        m.clr_left = np.asarray(d["clr_left"], np.float32)
        m.clr_right = np.asarray(d["clr_right"], np.float32)
        m.clr_min = np.asarray(d["clr_min"], np.float32)
        m.floor_z = np.asarray(d["floor_z"], np.float32)
        m.floor_cnt = np.asarray(d["floor_cnt"], np.uint8)
        m.open_sky = np.asarray(d["open_sky"], np.uint8)
        m.indptr = np.asarray(d["indptr"], np.int32)
        m.nbr = np.asarray(d["nbr"], np.int32)
        m.edge_dist = np.asarray(d["edge_dist"], np.float32)
        m.edge_kind = np.asarray(d["edge_kind"], np.uint8)
        m.edge_flags = np.asarray(d["edge_flags"], np.uint16)
        m.weight = np.asarray(d["weight"], np.float32)
        if "joins_pairs" in d.files:
            ja = np.asarray(d["joins_pairs"], np.int32)
            m.joins_pairs = [(int(r[0]), int(r[1])) for r in ja] if len(ja) else []
        if "portals_json" in d.files:
            pb = np.asarray(d["portals_json"], np.uint8).tobytes()
            m.portals_meta = json.loads(pb.decode("ascii")) if pb else []
        if "has_footprint_cells" in d.files and "vcentre_cells" in d.files and "seed_cells" in d.files:
            vca = np.asarray(d["vcentre_cells"], np.int32)
            sca = np.asarray(d["seed_cells"], np.int32)
            m.vcentre = set((int(r[0]), int(r[1])) for r in vca) if len(vca) else set()
            m.seed_cells = set((int(r[0]), int(r[1])) for r in sca) if len(sca) else set()
            m._has_footprint_cells = True
        if "has_seed_proof_meta" in d.files and "seed_poly_srcs_json" in d.files:
            sb = np.asarray(d["seed_poly_srcs_json"], np.uint8).tobytes()
            m.seed_poly_srcs = json.loads(sb.decode("ascii")) if sb else []
            m.seed_pt_starts = np.asarray(d["seed_pt_starts"], np.int32)
            m.seed_pt_x = np.asarray(d["seed_pt_x"], np.float32)
            m.seed_pt_y = np.asarray(d["seed_pt_y"], np.float32)
            m.seed_pt_t = np.asarray(d["seed_pt_t"], np.float64)
            m._has_seed_proof_meta = True
        m._rebuild_spatial_index()
        return m
