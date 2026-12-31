#!/usr/bin/env python3
"""stand.py - where to stand for an NPC (planner round 2, 2026-11-26).

Problem seen live: the old goal rule (any standable floor within 3 yd 2D / 1.5 yd height of the NPC) took the
character into the enchanting shop (floor 96.33) when the staves merchants 1312 / 1315 stand on 97.42 in the next
shop behind the wall.

Rule (stand_goals):
  feet       standable floors within FEET_R (1.0 yd) 2D and FEET_DZ (0.6 yd) height of the NPC's feet (database z;
             for NPCs not in the database the floor meshnav.npc_floor chose)
  candidates standable floors of the main walkable area within CAND_R (4.5 yd) 2D of the NPC
  (a) same_floor      candidates reached from a feet floor by walking at most WALK_MAX (6 yd) on the grid
  (b) across_counter  else: candidates within B_DZ (2.0 yd) height whose line between chest heights (CHEST 1.2 yd
                      above each floor) no collision triangle crosses; a triangle whose top is lower than LOW
                      (1.3 yd) above the floor under the crossing point does not count (a counter, a crate)
  (c) old_rule        else: walkmesh.goal_nodes (3 yd / 1.5 yd, facing side preferred)
Goal cost added at each candidate (A* picks route cost + this): 0.3 d + 4.0 max(0, d - 2.5) + 1.5 (1 - cos) of the
NPC's facing, d = 2D distance to the NPC. The 4.0 per yd beyond 2.5 yd is more than one yd of grid walking can cost
(1 + wall penalty 2.0), so the route walks on until it is within 2.5 yd when it can (interact2 said "too far away"
live on 2026-11-26); the 0.3 d and the facing term are the old rule's.
"""
import heapq
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import walkmesh as wm  # noqa: E402

FEET_R = 1.0
FEET_DZ = 0.6
CAND_R = 4.5
WALK_MAX = 6.0
B_DZ = 2.0
CHEST = 1.2
LOW = 1.3
NEAR_YD = 2.5
NEAR_W = 4.0          # goal cost per yd beyond NEAR_YD: above the dearest grid step (1 + pen 2.0 = 3 per yd)


def goal_extra(gr, k, gx, gy, facing):
    cx, cy = gr.center(k)
    d = math.hypot(cx - gx, cy - gy)
    ex = 0.3 * d + NEAR_W * max(0.0, d - NEAR_YD)
    if facing is not None and d > 1e-6:
        cosang = ((cx - gx) * math.cos(facing) + (cy - gy) * math.sin(facing)) / d
        ex += 1.5 * (1.0 - cosang)
    return ex


def floors_near(gr, gx, gy, r):
    """(node, 2D distance) of all floors (any flag) whose cell centre lies within r of gx, gy"""
    i0, j0 = gr.cell_of(gx, gy)
    rr = int(math.ceil(r / gr.c)) + 1
    out = []
    for di in range(-rr, rr + 1):
        for dj in range(-rr, rr + 1):
            for k in gr.floors(i0 + di, j0 + dj):
                cx, cy = gr.center(k)
                d = math.hypot(cx - gx, cy - gy)
                if d <= r:
                    out.append((k, d))
    return out


def feet_nodes(gr, gx, gy, gz):
    return [(k, d) for k, d in floors_near(gr, gx, gy, FEET_R)
            if (gr.ff[k] & 1) and abs(gr.fz[k] - gz) <= FEET_DZ]


def walk_reach(gr, seeds, limit=WALK_MAX):
    """Dijkstra over the grid links from seeds [(node, start cost)]; {node: cost} within limit"""
    dist = {}
    h = []
    for k, d0 in seeds:
        if d0 < dist.get(k, 1e18):
            dist[k] = d0
            heapq.heappush(h, (d0, k))
    diag = gr.c * math.sqrt(2.0)
    while h:
        d, u = heapq.heappop(h)
        if d > dist.get(u, 1e18) + 1e-9:
            continue
        for di in range(8):
            v = wm._neighbor(gr.cs, gr.fz, gr.ff, gr.mask, gr.fcell, gr.ncj, u, di, wm.P_STEP)
            if v < 0:
                continue
            v = int(v)
            dl = diag if (di & 1) else gr.c
            dz = gr.fz[v] - gr.fz[u]
            nd = d + math.sqrt(dl * dl + dz * dz)
            if nd <= limit and nd < dist.get(v, 1e18) - 1e-9:
                dist[v] = nd
                heapq.heappush(h, (nd, v))
    return dist


def stand_goals(gr, comp, gx, gy, gz, facing=None, coll=None, rule="new"):
    """gr: the (proxy) grid with closures; comp: (labels, main) of the main walkable area.
    Returns (goal nodes array, extra array, kind, info dict)."""
    info = dict(feet=0, cands=0, a=0, b=0, b_tested=0)
    if rule == "old":
        gn, ge = wm.goal_nodes(gr, gx, gy, gz, facing)
        return gn, ge, "old_rule", info
    lab, main = comp
    cands = [(k, d) for k, d in floors_near(gr, gx, gy, CAND_R) if (gr.ff[k] & 1) and lab[k] == main]
    info["cands"] = len(cands)
    feet = feet_nodes(gr, gx, gy, gz)
    info["feet"] = len(feet)
    if feet:
        reach = walk_reach(gr, feet)
        A = [k for k, d in cands if k in reach]
        info["a"] = len(A)
        if A:
            return (np.array(A, np.int64), np.array([goal_extra(gr, k, gx, gy, facing) for k in A]),
                    "same_floor", info)
    Bc = [k for k, d in cands if abs(gr.fz[k] - gz) <= B_DZ]
    info["b_tested"] = len(Bc)
    if Bc:
        if coll is None:
            import collide
            coll = collide.get_index()
        P = np.array([(gr.center(k)[0], gr.center(k)[1], gr.fz[k] + CHEST) for k in Bc])
        Q = np.tile(np.array([[gx, gy, gz + CHEST]]), (len(Bc), 1))
        za = np.array([gr.fz[k] for k in Bc])
        hit = coll.blocked(P, Q, za=za, zb=np.full(len(Bc), gz), low=LOW)
        B = [k for k, h in zip(Bc, hit) if not h]
        info["b"] = len(B)
        if B:
            return (np.array(B, np.int64), np.array([goal_extra(gr, k, gx, gy, facing) for k in B]),
                    "across_counter", info)
    gn, ge = wm.goal_nodes(gr, gx, gy, gz, facing)
    return gn, ge, "old_rule", info


def find_route_goals(gr, start, gn, ge, gx, gy, look=400):
    """walkmesh.find_route with a given goal set (same A*, simplification and fine samples)"""
    if len(gn) == 0:
        return None, "no standable floor to stand on near the goal"
    path, expanded, cost = wm._astar(gr.cs, gr.fz, gr.ff, gr.mask, gr.clr, gr.fcell, gr.ncj,
                                     gr.x0, gr.y0, gr.c, wm.P_STEP, gr.pen, int(start),
                                     np.asarray(gn, np.int64), np.asarray(ge, np.float64), gx, gy, CAND_R)
    if len(path) == 0:
        return None, "no connected route (%d nodes searched, %d goal floors)" % (expanded, len(gn))
    keep = wm._simplify(path, gr.cs, gr.fz, gr.ff, gr.mask, gr.clr, gr.fcell, gr.ncj,
                        gr.x0, gr.y0, gr.c, wm.P_STEP, look)
    verts = path[keep]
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
        r = wm._los(gr.cs, gr.fz, gr.ff, gr.mask, gr.clr, gr.fcell, gr.ncj, gr.x0, gr.y0,
                    gr.c, wm.P_STEP, int(a), int(b), 0, True, sx, sy, sz, sn, m)
        if r < 0:
            return None, "internal: line of sight lost on a simplified segment"
        if m > 0:
            sx[m:r - 1] = sx[m + 1:r]
            sy[m:r - 1] = sy[m + 1:r]
            sz[m:r - 1] = sz[m + 1:r]
            sn[m:r - 1] = sn[m + 1:r]
            r -= 1
        m = r
        corner.append(m - 1)
    S = dict(x=sx[:m].copy(), y=sy[:m].copy(), z=sz[:m].copy(), n=sn[:m].copy(),
             corner=np.array(corner, np.int64), cost=cost, expanded=expanded, goal_count=len(gn))
    return S, None
