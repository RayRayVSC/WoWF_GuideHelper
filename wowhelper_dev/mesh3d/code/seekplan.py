#!/usr/bin/env python3
"""seekplan.py - plans for meeting walking NPCs actively (no game input).

The account owner (2026-11-26): walking NPCs: go and find them, do not wait blindly.

Commands
  loop --npc ID --outdir DIR [--from-map X Y] [--z Z] [--indoors 0|1]
       The NPC's way point loop (wowhelper/data/cmangos_classicdb/patrol_points.tsv) as a 3D polyline on the
       walk grid (walkmesh routes between consecutive way points at their heights), the loop period (walking
       time + waits), the join point, and the traversal AGAINST the NPC's direction cut into chunks (route
       files in the walker's format, plus each chunk reversed for a turn-round), with a worst-case meeting time
       from a simulation over every NPC phase. An NPC without way points but listed in AREA_WALKERS gets the
       area plan instead (mode=area). "meshnav.py loop" forwards here.
  area --at X Y --radius YD [--z Z] --outdir DIR [--from-map X Y] [--npc ID]
       Walkers without way points: a closed ring at about 60 % of the radius over the walkable floor on that
       height, in chunks of at most 20 yd, a full look after each.
  reroute --from-map X Y [--z Z] --to X Y Z --out FILE
       A walk-grid route from where the character stands to a point (used by seek.sh after a stall or after a
       sight approach moved the character off the plan); prints REROUTE ok=1 len_yd= points= file= | ok=0 why=
  walkers
       (2026-11-26, menu b7) the NPCs this planner can plan for, without loading the grid; one line:
       SEEKWALKERS area=<id,id,..|-> patrol=<id,id,..|->  (area: AREA_WALKERS; patrol: npc ids with rows in
       patrol_points.tsv). navmenu.py asks this instead of keeping its own copy of AREA_WALKERS.
  --selftest   synthetic checks of the schedule / meeting / chunk parts (no grid needed)

Output line (last line printed):
  SEEKPLAN npc=<id> ok=1 mode=<loop|line|area> start=<x,y> start_kind=<given|known_point> join=<x,y>
           approach_yd=<n> loop_yd=<n> period_s=<n|-> chunks=<n> traverse_s=<n> worst_meet_s=<n|-> limit_s=<n> plan=<dir>
  SEEKPLAN npc=<id> ok=0 why=<word>
Files in DIR: plan.tsv (chunk table read by seek.sh), plan.env (KEY=value), plan_summary.txt, loop.tsv,
  approach.txt (only when the start is more than 3 yd from the join point), chunk_NN.txt, chunk_NN_rev.txt
  (+ .z.tsv next to each).

(chase round 2, 2026-11-27, wowhelper_dev/chase2) the approach (loop and area), the closing leg of a loop / ring
  and 'reroute' end EXACTLY on their goal (close_gap; walkmesh's routes stop up to 3 yd short); the SEEKPLAN line
  and plan.env carry join_gap_yd / wrap_gap_yd (0.00 when closed, '-' when not applicable), REROUTE gap_yd.

Map 1453 percent <-> world as in walkmesh.py. Headings: 0 = east, 90 = south, 180 = west, 270 = north.
Python: mesh3d/venv (numpy, numba). Runs at low priority. ASCII, LF.
"""
import argparse
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import seek_ready

MESH3D = os.path.dirname(HERE)
OUT = os.path.join(MESH3D, "out")
ROOT = os.path.dirname(os.path.dirname(MESH3D))
WH = os.path.join(ROOT, "wowhelper")
PATROL = os.path.join(WH, "data", "cmangos_classicdb", "patrol_points.tsv")
HAND_ROUTES = os.path.join(WH, "data", "npcmenu", "hand_routes.tsv")
DOODADS = os.path.join(OUT, "doodads.tsv")

# speeds (yd/s) and costs (s); assumptions, see seek_notes.md
V_NPC = 2.5          # cmangos NPC walk speed (task text)
V_RUN = 7.0          # the character running outdoors (task text)
V_WALK = 2.5         # the character on 'walk narrow noedge' points (indoor / steep): counted at walking pace
# (planner round 2, 2026-11-26) the route files get the flags of pace.py (run everywhere; walk on slopes above 0.45,
# beside drops in turns, in one-cell gaps in sharp turns, on samples without a floor); --pace old = the former flags.
# The chunk cutting and the time estimates still count indoor / steep / unknown samples at V_WALK (unchanged,
# conservative: shorter chunks, longer time limits than the running character needs).
PACE_MODE = "new"
T_EXE = 1.5          # start of one executor call (walk2), character standing
T_LOOK_FAST = 3.0    # look:1:3 (no turn: the +-33 deg ahead, up to 3 label clicks of <= 0.9 s)
T_LOOK_FULL = 10.0   # look:6:4 (five turns of 60 deg, up to 4 clicks); the click box is +-33 deg wide
T_FACE = 1.5         # one face2 call
LOOK_R = 32.0        # label range counted on (yd): the gap may close by at most this much during one chunk
CHUNK_MAX = 30.0     # contract: chunks of at most 30 yd (loop), 20 yd (area)
AREA_CHUNK_MAX = 20.0
FULL_EVERY = 3       # every third chunk ends with a full look (and the last one)
FACE_DEG = 25.0      # face along the path ahead before a fast look when it turns more than this
LIMIT_LOOP_MAX = 720.0
LIMIT_AREA = 360.0

# Walkers without way points (listed spot, floor z, radius). 11827 / 11828: walk together round the Park lawn
# (main session 2026-11-26: they moved 15 to 35 yd between looks of 5 to 15 s). Radius: a guess (see notes).
AREA_WALKERS = {
    11827: (37.80, 64.80, 90.0, 30.0, "Kimberly Grant, Park lawn"),
    11828: (37.82, 64.85, 90.0, 30.0, "Kelly Grant, Park lawn"),
}

_wm = None


def grid_default(given=None):
    """The walk grid: --grid, else out/walkgrid_dd.npz (furniture / doodads closed, made by the runner part's
    doodad_collision.py) when it exists, else out/walkgrid.npz (same rule as meshnav.grid_path)."""
    if given:
        return given
    dd = os.path.join(OUT, "walkgrid_dd.npz")
    return dd if os.path.exists(dd) else os.path.join(OUT, "walkgrid.npz")


def wm():
    global _wm
    if _wm is None:
        import walkmesh
        _wm = walkmesh
    return _wm


# ---------------------------------------------------------------- (rule1_planners2 2026-11-27) the safety gate
# Every route file a plan hands out is checked by plangate.py (the water_margin v2 --accept rule): chunk files as
# written (their _rev files are their own direction), the approach in and back (seek.sh walks it back reversed),
# a reroute as written. A failing plan is made again on the grid with plangate's discs closed (at most
# plangate.TRIES times); one that still fails prints ok=0 why=gate_<why> (PLAN_GATE=warn: ok=1) with the fields
# gate= gate_tries= gate_why= gate_at= gate_file= gate_ms= at the end; its files stay in the folder.
_GRIDS = {}


def load_grid_once(path):
    """the walk grid, loaded once per process (a re-plan of the gate does not load it again)"""
    if path not in _GRIDS:
        _GRIDS[path] = wm().Grid.load(path)
    return _GRIDS[path]


def gate_grid(gr, a):
    """gr with the discs of the gate's failed checks closed (a._gate_blocks), else gr itself"""
    bl = getattr(a, "_gate_blocks", None)
    if not bl:
        return gr
    import plangate
    return plangate.close_on(gr, bl)[0]


def gate_plan(a, items, again, loop=False):
    """check the files of a plan; (result, None) = go on and print with result; (None, rc) = a re-plan with more
    discs closed was made by again(a) and printed its own line (rc is its return code)"""
    import plangate
    if plangate.mode() == "off":
        return plangate.off_result(), None
    t = getattr(a, "_gate_try", 0)
    g = plangate.check(items)
    g.tries = t
    if g.state == "fail" and g.blocks and t < plangate.TRIES:
        # A short patch from a nearby node back to the start can aim a
        # blind run off the bridge. The impact discs alone miss that turn.
        if loop and g.why == "water":
            a._direct_close = True
        a._gate_blocks = list(getattr(a, "_gate_blocks", None) or []) + plangate.learned_blocks(g, t)
        a._gate_try = t + 1
        return None, again(a)
    return g, None


def set_low_priority():
    try:
        import ctypes
        # The current process pseudo-handle is pointer-sized on 64-bit Windows.
        # Keep these ctypes prototypes local to this planner.
        k = ctypes.WinDLL("kernel32")
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
        k.SetPriorityClass(k.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


def world_to_map(x, y):
    return (1722.9166 - y) / 17.374999, (-7995.8333 - x) / 11.583333


def map_to_world(mx, my):
    return -7995.8333 - my * 11.583333, 1722.9166 - mx * 17.374999


def heading_of(dx_world, dy_world):
    """Heading (0 E, 90 S, 180 W, 270 N) of a world-coordinate step (x north, y west)."""
    east, south = -dy_world, -dx_world
    if abs(east) + abs(south) < 1e-9:
        return None
    return math.degrees(math.atan2(south, east)) % 360.0


def angdiff(a, b):
    return abs((a - b + 180.0) % 360.0 - 180.0)


# ---------------------------------------------------------------- inputs

def load_waypoints(npc, path=PATROL):
    """Way points of one NPC: list of dict(seq, mx, my, z, wait_s, wx, wy); the spawn guid with most rows."""
    rows = {}
    if not os.path.exists(path):
        return [], None
    with open(path, encoding="utf-8") as f:
        head = f.readline().rstrip("\n").split("\t")
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) < len(head):
                continue
            r = dict(zip(head, p))
            if r.get("npc_id") != str(npc):
                continue
            try:
                d = dict(seq=int(r["seq"]), mx=float(r["mx"]), my=float(r["my"]), z=float(r["z"]),
                         wait_s=float(r.get("wait_ms") or 0) / 1000.0, name=r.get("name", ""))
            except ValueError:
                continue
            d["wx"], d["wy"] = map_to_world(d["mx"], d["my"])
            rows.setdefault(r.get("guid", ""), []).append(d)
    if not rows:
        return [], None
    guid = max(rows, key=lambda g: len(rows[g]))
    wps = sorted(rows[guid], key=lambda d: d["seq"])
    return wps, guid


def known_points():
    """Points the walking program reaches: the start points of hand_routes.tsv (deduplicated within 2 yd).
    If a meshnav.py next to this file offers known_points(Paths()) (the runner part: hand route starts plus the
    stand points of NPCs the program reached), its points are added."""
    pts = []
    try:
        with open(HAND_ROUTES, encoding="utf-8") as f:
            head = None
            for line in f:
                if line.startswith("#"):
                    continue
                p = line.rstrip("\n").split("\t")
                if head is None:
                    head = p
                    continue
                r = dict(zip(head, p))
                try:
                    pts.append((float(r["start_x"]), float(r["start_y"]), "hand_routes:" + r.get("npc_id", "?")))
                except (KeyError, ValueError):
                    pass
    except OSError:
        pass
    try:
        import importlib
        mn = importlib.import_module("meshnav")
        fn = getattr(mn, "known_points", None)
        pc = getattr(mn, "Paths", None)
        if callable(fn) and callable(pc):
            for q in fn(pc()):
                try:
                    pts.append((float(q[0]), float(q[1]), "meshnav"))
                except (TypeError, ValueError, IndexError):
                    pass
    except Exception:
        pass
    out = []
    for x, y, s in pts:
        if all(math.hypot((x - a) * 17.7, (y - b) * 11.8) > 2.0 for a, b, _ in out):
            out.append((x, y, s))
    return out


def load_doodads(path=DOODADS):
    try:
        a = np.loadtxt(path, delimiter="\t", skiprows=1, usecols=(7, 8, 9), dtype=np.float64)
        return a.reshape(-1, 3)
    except Exception:
        return np.zeros((0, 3))


# ---------------------------------------------------------------- polyline helpers

class Poly(object):
    """Dense 3D polyline: x, y, z (world), n (grid node or -1), corner (bool), plus 3D arc length s."""

    def __init__(self):
        self.x, self.y, self.z, self.n, self.corner = [], [], [], [], []

    def add(self, x, y, z, n, corner=False):
        if self.x and abs(self.x[-1] - x) < 1e-6 and abs(self.y[-1] - y) < 1e-6 and abs(self.z[-1] - z) < 1e-6:
            self.corner[-1] = self.corner[-1] or corner
            return
        self.x.append(float(x))
        self.y.append(float(y))
        self.z.append(float(z))
        self.n.append(int(n))
        self.corner.append(bool(corner))

    def arrays(self):
        x = np.array(self.x)
        y = np.array(self.y)
        z = np.array(self.z)
        s = np.zeros(len(x))
        if len(x) > 1:
            s[1:] = np.cumsum(np.sqrt(np.diff(x) ** 2 + np.diff(y) ** 2 + np.diff(z) ** 2))
        return x, y, z, np.array(self.n, np.int64), np.array(self.corner, bool), s


def node_at(gr, x, y, z, tol=1.5):
    i0, j0 = gr.cell_of(x, y)
    best, bd = -1, tol
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            for k in gr.floors(i0 + di, j0 + dj):
                if not (gr.ff[k] & 1):
                    continue
                d = abs(gr.fz[k] - z) + 0.2 * (abs(di) + abs(dj))
                if d <= bd:
                    best, bd = k, d
    return best


def route_poly(gr, start_node, gx, gy, gz):
    """walkmesh route from a node to a goal point; returns (x, y, z, n, corner) arrays or None, why."""
    S, err = wm().find_route(gr, int(start_node), gx, gy, gz, None)
    if S is None:
        return None, err
    m = len(S["x"])
    corner = np.zeros(m, bool)
    for c in S["corner"]:
        if 0 <= int(c) < m:
            corner[int(c)] = True
    return (S["x"], S["y"], S["z"], S["n"], corner), None


def plen(x, y, z):
    if len(x) < 2:
        return 0.0
    return float(np.sum(np.sqrt(np.diff(x) ** 2 + np.diff(y) ** 2 + np.diff(z) ** 2)))


# ---------------------------------------------------------------- (chase round 2) exact route ends
# walkmesh.find_route takes every standable floor within 3 yd (2D) of the goal as a goal (goal_nodes r2d=3.0) at an
# extra cost of only 0.3 x its distance, so A* stops at the near edge of that disc: every route ends up to 3 yd
# short of its goal. The joins of a plan must be exact (walk2 refuses a route whose first segments are more than
# 3 yd away, toofar; a narrow first segment refuses 2.5 yd, offroute): 2026-11-27 npc 1721 and 05:15 npc
# 2198 (approach end 3.1 yd from chunk_01's first point), 04:52 npc 11827 (ring end 2.97 yd from chunk_01).
# close_gap extends a route from its last node to the goal's own node (A* with that single goal node, the same
# kernels and sampling as find_route) and ends it exactly at the goal; a detour longer than max(2.5 x gap, gap +
# 3 yd) or a gap over maxgap is not closed (the gap is reported).

GAP_OK_YD = 0.3
GAP_MAX_YD = 3.5


def route_to_node(gr, start, goal_node, look=400):
    """find_route with ONE goal node (no 3 yd disc): (x, y, z, n, corner) arrays, or None."""
    W = wm()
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


def close_gap(gr, got, gx, gy, gz, maxgap=GAP_MAX_YD):
    """got = (x, y, z, n, corner) of a route meant to end at (gx, gy, gz). Returns (got', gap_left_yd): the route
    extended to end exactly at the goal (gap 0.0), or the route unchanged and the 2D gap it leaves."""
    x, y, z, n, corner = got
    if len(x) == 0:
        return got, float("inf")
    gap = math.hypot(float(x[-1]) - gx, float(y[-1]) - gy)
    if gap <= GAP_OK_YD:
        return got, round(gap, 2)
    if gap > maxgap or int(n[-1]) < 0:
        return got, round(gap, 2)
    gnode = node_at(gr, gx, gy, gz, 1.5)
    if gnode < 0:
        return got, round(gap, 2)
    if gnode == int(n[-1]):
        tx, ty, tz, tn, tc = (np.array([float(x[-1])]), np.array([float(y[-1])]), np.array([float(z[-1])]),
                              np.array([gnode], np.int64), np.array([True]))
    else:
        t = route_to_node(gr, int(n[-1]), gnode)
        if t is None:
            return got, round(gap, 2)
        tx, ty, tz, tn, tc = t
        L = plen(tx, ty, tz)
        if L > max(2.5 * gap, gap + 3.0):
            return got, round(gap, 2)
    # tail without its first sample (the route's last node centre), then the goal itself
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


def route_exact(gr, start_node, gx, gy, gz):
    """route_poly, then close_gap: (got, why, gap_left_yd)."""
    got, why = route_poly(gr, start_node, gx, gy, gz)
    if got is None:
        return None, why, None
    got, gap = close_gap(gr, got, gx, gy, gz)
    return got, None, gap


def build_path(gr, pts, closed, log, direct_close=False):
    """Polyline through world points pts [(x, y, z), ...] (closed: back to the first). Each leg is a walkmesh
    route; a leg without a route, or one more than 2.5 x (or 15 yd more than) the straight line, is taken
    straight (the NPC walks it) and counted as a fallback. Returns Poly, leg_start_index list, fallbacks."""
    P = Poly()
    x0, y0, z0 = pts[0]
    n0 = node_at(gr, x0, y0, z0, 2.0)
    if n0 < 0:
        st, how = wm().pick_start(gr, x0, y0, z0)
        n0 = st if st is not None else -1
    if n0 >= 0:
        cx, cy = gr.center(n0)
        P.add(cx, cy, gr.fz[n0], n0, True)
    else:
        P.add(x0, y0, z0, -1, True)
    cur = n0
    leg_idx = []
    fall = []
    nleg = len(pts) if closed else len(pts) - 1
    for i in range(nleg):
        leg_idx.append(len(P.x) - 1)
        bx, by, bz = pts[(i + 1) % len(pts)]
        closing = closed and i == nleg - 1
        if closing:
            # (chase round 2) the closing leg ends exactly on the polyline's first sample (the wrap point of
            # the traversal: index m-1 must be the same place as index 0)
            bx, by, bz = P.x[0], P.y[0], P.z[0]
        ax, ay, az = P.x[-1], P.y[-1], P.z[-1]
        straight = math.sqrt((bx - ax) ** 2 + (by - ay) ** 2 + (bz - az) ** 2)
        if straight < 0.5 and not closing:
            continue
        if straight < 0.05:
            continue
        if cur < 0:
            got, why = None, "no start node"
        elif closing:
            # Only on a water re-plan of a loop. Aim the entire closing
            # leg at the original grid node, including its floor, instead
            # of approaching a goal disc and appending another segment.
            got = route_to_node(gr, cur, n0) if direct_close and n0 >= 0 else None
            if (got is None or not len(got[3]) or got[3][-1] != n0 or
                    plen(*got[:3]) > max(2.5 * straight, straight + 15.0)):
                got, why, _gap = route_exact(gr, cur, bx, by, bz)
            else:
                log("  closing leg: water re-plan to start node %d" % n0)
                why, _gap = None, 0.0
            if got is not None and _gap and _gap > GAP_OK_YD:
                log("  closing leg: %.2f yd gap left to the first sample" % _gap)
        else:
            got, why = route_poly(gr, cur, bx, by, bz)
        ok = got is not None
        if ok:
            L = plen(got[0], got[1], got[2])
            if L > max(2.5 * straight, straight + 15.0):
                ok = False
                why = "detour %.0f yd for %.0f yd straight" % (L, straight)
        if ok:
            gx, gy, gz, gn, gc = got
            for k in range(len(gx)):
                P.add(gx[k], gy[k], gz[k], gn[k], bool(gc[k]) or k == len(gx) - 1)
            cur = int(gn[-1])
        else:
            fall.append((i, why))
            log("  leg %d: straight fallback (%s)" % (i + 1, why))
            nstep = max(1, int(math.ceil(straight / 0.5)))
            for k in range(1, nstep + 1):
                t = k / float(nstep)
                qx, qy, qz = ax + t * (bx - ax), ay + t * (by - ay), az + t * (bz - az)
                q = node_at(gr, qx, qy, qz, 1.5)
                P.add(qx, qy, (gr.fz[q] if q >= 0 else qz), q, k == nstep)
            cur = node_at(gr, bx, by, bz, 2.0)
    return P, leg_idx, fall


# ---------------------------------------------------------------- schedule and meeting (pure)

def npc_knots(s_wp, waits, L, v=V_NPC):
    """Piecewise-linear arc(t) of the NPC over one period. s_wp: arc of each way point (ascending, first 0),
    waits (s) at each way point, L loop length (the NPC is back at way point 1 at arc L).
    Way point 1's wait is at t = 0. Returns (kt, ks, period)."""
    kt, ks = [0.0], [0.0]
    t = 0.0
    for i in range(len(s_wp)):
        si = s_wp[i]
        if i > 0:
            t += (si - s_wp[i - 1]) / v
            kt.append(t)
            ks.append(si)
        if waits[i] > 0:
            t += waits[i]
            kt.append(t)
            ks.append(si)
    t += (L - s_wp[-1]) / v
    kt.append(t)
    ks.append(L)
    return np.array(kt), np.array(ks), t


def npc_arc(kt, ks, period, L, tau):
    """NPC arc (unwrapped: + L per period) at times tau (array)."""
    tau = np.asarray(tau, np.float64)
    k = np.floor(tau / period)
    r = tau - k * period
    return np.interp(r, kt, ks) + k * L


def pos_at(s, x, y, z, q):
    """3D position on a polyline at arc q (array, clipped)."""
    q = np.clip(q, 0.0, s[-1])
    return np.interp(q, s, x), np.interp(q, s, y), np.interp(q, s, z)


def meet_sim(npc_poly, kt, ks, period, char_poly, ct, cs, radius, dt=0.1, phase_step=1.0, tmax=None):
    """Simulate every NPC phase (start of the character's traversal at t = 0, NPC at schedule time = phase).
    npc_poly / char_poly: (s, x, y, z) of the NPC loop and of the character's path; (ct, cs): the character's
    arc over time (piecewise linear; it stands still after the end). Meeting = 3D distance <= radius.
    Returns (worst_s or None if some phase never met, mean_s, met_share, worst_phase)."""
    ns, nx, ny, nz = npc_poly
    sc, cx, cy, cz = char_poly
    L = ns[-1]
    if tmax is None:
        tmax = ct[-1] + 1.0
    T = np.arange(0.0, tmax + dt, dt)
    qc = np.interp(T, ct, cs)
    px, py, pz = pos_at(sc, cx, cy, cz, qc)
    res = []
    for ph in np.arange(0.0, period, phase_step):
        # The first hit is the entire result for this phase. Slice the
        # original clock, preserving its exact samples at tile boundaries.
        first = None
        for begin in range(0, len(T), 2048):
            take = slice(begin, begin + 2048)
            a = npc_arc(kt, ks, period, L, ph + T[take]) % L
            ax, ay, az = pos_at(ns, nx, ny, nz, a)
            d = np.sqrt((ax - px[take]) ** 2 + (ay - py[take]) ** 2 + (az - pz[take]) ** 2)
            hit = np.nonzero(d <= radius)[0]
            if len(hit):
                first = float(T[begin + hit[0]])
                break
        res.append((first, float(ph)))
    met = [r for r in res if r[0] is not None]
    share = len(met) / float(len(res)) if res else 0.0
    if not met:
        return None, None, 0.0, None
    mean = sum(r[0] for r in met) / len(met)
    if len(met) < len(res):
        miss = [r for r in res if r[0] is None][0]
        return None, mean, share, miss[1]
    w = max(met, key=lambda r: r[0])
    return w[0], mean, share, w[1]


def char_timeline(chunks, start_wait=0.0):
    """chunks: list of dict(len_yd, walk_s, look_s, face_s). Returns (ct, cs) knots of the character's arc."""
    ct, cs = [0.0], [0.0]
    t, s = start_wait, 0.0
    if start_wait > 0:
        ct.append(t)
        cs.append(s)
    for c in chunks:
        t += T_EXE
        ct.append(t)
        cs.append(s)
        for seg_len, seg_s in c["segs"]:
            t += seg_s
            s += seg_len
            ct.append(t)
            cs.append(s)
        t += c["face_s"] + c["look_s"]
        ct.append(t)
        cs.append(s)
    return np.array(ct), np.array(cs)


def cut_chunks(s, slow, chunk_max, look_r, v_npc=V_NPC):
    """Indices where chunks end on a path with arc s; slow[k] = the segment k -> k+1 is walked at V_WALK.
    A chunk ends when its length reaches chunk_max or when the gap closed during it (length x (1 + v_npc / v))
    reaches look_r. Returns list of (i0, i1) sample index pairs."""
    out = []
    i0 = 0
    m = len(s)
    clo = 0.0
    for k in range(m - 1):
        dl = s[k + 1] - s[k]
        v = V_WALK if slow[k] else V_RUN
        clo += dl * (1.0 + v_npc / v)
        ln = s[k + 1] - s[i0]
        if (ln >= chunk_max - 1e-6 or clo >= look_r - 1e-6) and k + 1 > i0:
            out.append((i0, k + 1))
            i0 = k + 1
            clo = 0.0
    if i0 < m - 1:
        if out and s[m - 1] - s[i0] < 3.0:
            out[-1] = (out[-1][0], m - 1)
        else:
            out.append((i0, m - 1))
    return out


# ---------------------------------------------------------------- route file writing

def sample_flags(gr, x, y, z, n):
    """Per sample: indoor (node group indoor; unknown node = 1), steep (slope > 1 in 4 over +-0.5 yd),
    near a door (within 2 yd of an indoor/outdoor change). Same rules as walkmesh.analyse."""
    m = len(x)
    d2 = np.zeros(m)
    if m > 1:
        d2[1:] = np.cumsum(np.hypot(np.diff(x), np.diff(y)))
    ind = np.array([gr.indoor(int(k)) if k >= 0 else 1 for k in n], np.int64)
    slope = np.zeros(m)
    hi = np.clip(np.searchsorted(d2, d2 + 0.5, side="left"), 0, m - 1)
    lo = np.clip(np.searchsorted(d2, d2 - 0.5, side="right") - 1, 0, m - 1)
    span = d2[hi] - d2[lo]
    ok = span > 1e-6
    slope[ok] = np.abs(z[hi][ok] - z[lo][ok]) / span[ok]
    steep = slope > 0.25
    near = np.zeros(m, bool)
    for k in range(1, m):
        if ind[k] != ind[k - 1]:
            near |= np.abs(d2 - d2[k]) <= 2.0
    unknown = np.array([k < 0 for k in n], bool)
    return d2, ind, steep, near, unknown


def write_route_file(path, x, y, z, n, corner, comments, gr):
    """Route file in the walker's format (points 1 yd apart on indoor / steep / unknown floor and near doors,
    2.5 yd elsewhere, corners kept, last + ' stop'; flags from pace.point_flags with PACE_MODE, no 'last 5 yd' rule:
    a chunk end is a look point, not an NPC) plus <path>.z.tsv. Returns the number of points written."""
    d2, ind, steep, near, unknown = sample_flags(gr, x, y, z, n)
    m = len(x)
    out = [0]
    for i in range(1, m - 1):
        last = out[-1]
        d = d2[i] - d2[last]
        fine = steep[i] or near[i] or steep[last] or ind[i] or unknown[i]
        sp = 1.0 if fine else 2.5
        if (corner[i] and d >= 0.3) or d >= sp:
            out.append(i)
    if m > 1:
        if d2[m - 1] - d2[out[-1]] < 0.3 and len(out) > 1:
            out[-1] = m - 1
        else:
            out.append(m - 1)
    import pace as pacemod
    pfl, pwhy, pinfo = pacemod.point_flags(gr, x, y, z, n, out, mode=PACE_MODE, npc_route=False, ind=ind,
                                           unknown=unknown)
    lines = ["# " + c for c in comments]
    lines.append("# pace %s: run %.1f yd, walk %.1f yd (%s)" % (PACE_MODE, pinfo["run_yd"], pinfo["walk_yd"],
                                                                pacemod.counts_word(pinfo)))
    lines += ["map 1453", "scale 17.7 11.8", "mmscale 21.3", "mmscale_in 23.7"]
    zr = ["n\tmapx\tmapy\twx\twy\twz\tnode\tindoor\tsteep"]
    for q, i in enumerate(out):
        mx, my = world_to_map(x[i], y[i])
        fl = pfl[q]
        if q == len(out) - 1:
            fl += " stop"
        lines.append("p %.4f %.4f %s" % (mx, my, fl))
        zr.append("%d\t%.4f\t%.4f\t%.3f\t%.3f\t%.3f\t%d\t%d\t%d" % (q + 1, mx, my, x[i], y[i], z[i], n[i], ind[i], int(steep[i])))
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="ascii", errors="replace", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    with open(path + ".z.tsv", "w", encoding="ascii", errors="replace", newline="\n") as f:
        f.write("\n".join(zr) + "\n")
    return len(out)


# ---------------------------------------------------------------- planning

def end_heading(x, y, i1, i0, back=3.0):
    """Travel heading at sample i1 of a path walked from i0 to i1 (either direction), over the last 'back' yd."""
    step = 1 if i1 > i0 else -1
    k = i1
    while k != i0:
        if math.hypot(x[i1] - x[k], y[i1] - y[k]) >= back:
            break
        k -= step
    return heading_of(x[i1] - x[k], y[i1] - y[k])


def ahead_heading(x, y, s, i, direction, dist=20.0, closed=False):
    """Heading from sample i to the point 'dist' yd further along the path (direction +1 / -1); None at the end."""
    m = len(x)
    k = i
    for _ in range(m):
        kn = k + direction
        if closed:
            kn %= m
        elif kn < 0 or kn >= m:
            break
        k = kn
        if math.hypot(x[k] - x[i], y[k] - y[i]) >= dist:
            break
    if k == i:
        return None
    return heading_of(x[k] - x[i], y[k] - y[i])


def doodads_near(dd, x, y, z, r=1.2):
    if len(dd) == 0 or len(x) == 0:
        return 0
    xs = np.asarray(x)[::3]
    ys = np.asarray(y)[::3]
    zs = np.asarray(z)[::3]
    box = (dd[:, 0] > xs.min() - r) & (dd[:, 0] < xs.max() + r) & (dd[:, 1] > ys.min() - r) & (dd[:, 1] < ys.max() + r)
    d = dd[box]
    if len(d) == 0:
        return 0
    hit = np.zeros(len(d), bool)
    for k in range(len(xs)):
        hit |= (np.hypot(d[:, 0] - xs[k], d[:, 1] - ys[k]) <= r) & (np.abs(d[:, 2] - zs[k]) <= 2.5)
    return int(hit.sum())


def pick_floor(gr, x, y, z, indoors, near_z):
    """Start floor at a map point: given z -> nearest floor; indoors=1 -> a floor without open sky, the one
    nearest near_z; else walkmesh.pick_start (open sky)."""
    if z is not None:
        return wm().pick_start(gr, x, y, z)
    if indoors:
        i0, j0 = gr.cell_of(x, y)
        cand = []
        for di in range(-5, 6):
            for dj in range(-5, 6):
                for k in gr.floors(i0 + di, j0 + dj):
                    if (gr.ff[k] & 1) and not (gr.ff[k] & 2):
                        cand.append(k)
        if cand:
            k = min(cand, key=lambda q: abs(gr.fz[q] - near_z))
            return k, "indoor floor nearest z %.1f (%.2f)" % (near_z, gr.fz[k])
    return wm().pick_start(gr, x, y, None)


def start_candidates(gr, x, y, z, indoors, near_z):
    """Floors to start from at a world point, in order of preference: pick_floor's choice first, then the
    other standable floors there (the hud gives no height; a known point's open-sky floor can be a roof)."""
    out = []
    st, how = pick_floor(gr, x, y, z, indoors, near_z)
    if st is not None:
        out.append((int(st), how))
    if z is not None:
        return out
    i0, j0 = gr.cell_of(x, y)
    for k in sorted([k for k in gr.floors(i0, j0) if gr.ff[k] & 1], key=lambda q: gr.fz[q]):
        if all(abs(gr.fz[k] - gr.fz[q]) > 1.0 for q, _ in out):
            out.append((int(k), "other floor here (z %.2f)" % gr.fz[k]))
    return out


def choose_join_multi(gr, x, y, z, n, s, starts, cand_idx, log):
    """starts: [(node, how)] in order of preference; the first one with a route to the loop is used.
    Returns (join_index, route or None, len, node, how) or None."""
    for node, how in starts:
        r = choose_join(gr, x, y, z, n, s, node, cand_idx, log)
        if r[0] is not None:
            return r[0], r[1], r[2], node, how
        log("  start floor z %.2f (%s): no route to the loop" % (gr.fz[node], how))
    return None


def choose_join(gr, x, y, z, n, s, start_node, cand_idx, log):
    """Among loop samples cand_idx: the three nearest (2D + 2 x height difference) to the start, at least
    10 yd apart; a walkmesh route to each; the shortest wins. Returns (join_index, route arrays or None, len)."""
    sx, sy = gr.center(start_node)
    sz = gr.fz[start_node]
    d = np.hypot(x[cand_idx] - sx, y[cand_idx] - sy) + 2.0 * np.abs(z[cand_idx] - sz)
    order = cand_idx[np.argsort(d)]
    picks = []
    for k in order:
        if all(math.hypot(x[k] - x[p], y[k] - y[p]) >= 10.0 for p in picks):
            picks.append(int(k))
        if len(picks) >= 3:
            break
    best = None
    for k in picks:
        if math.hypot(x[k] - sx, y[k] - sy) < 3.0 and abs(z[k] - sz) < 1.5:
            return k, None, 0.0
        # (chase round 2) the approach ends exactly on the join sample (route_exact = route_poly + close_gap)
        got, why, gap = route_exact(gr, start_node, x[k], y[k], z[k])
        if got is not None and gap and gap > GAP_OK_YD:
            log("  join candidate %.4f,%.4f: approach ends %.2f yd short (gap kept)" % (world_to_map(x[k], y[k]) + (gap,)))
        if got is None:
            log("  join candidate %.4f,%.4f: no route (%s)" % (world_to_map(x[k], y[k]) + (why,)))
            continue
        L = plen(got[0], got[1], got[2])
        if best is None or L < best[2]:
            best = (k, got, L)
    if best is None:
        return None, None, None
    return best


def detect_line(x, y, z, s, tol=3.0):
    """Out-and-back loop: the sample farthest (path arc) ... returns apex index when the part apex -> end lies
    within tol yd (3D) of the part start -> apex and vice versa, else None."""
    m = len(x)
    if m < 4:
        return None
    d0 = np.sqrt((x - x[0]) ** 2 + (y - y[0]) ** 2 + (z - z[0]) ** 2)
    apex = int(np.argmax(d0))
    if apex <= 0 or apex >= m - 1:
        return None
    A = np.stack([x[:apex + 1], y[:apex + 1], z[:apex + 1]], 1)[::2]
    B = np.stack([x[apex:], y[apex:], z[apex:]], 1)[::2]

    def within(P, Q):
        for k in range(0, len(P), 64):
            p = P[k:k + 64]
            dd = np.sqrt(((p[:, None, :] - Q[None, :, :]) ** 2).sum(-1)).min(1)
            if dd.max() > tol:
                return False
        return True

    if within(B, A) and within(A, B):
        return apex
    return None


def make_chunks(gr, outdir, x, y, z, n, corner, s, order, closed_ahead, chunk_max, look_r, dd, all_full, tag):
    """Cut the traversal (sample index list 'order' into the arrays) into chunks and write chunk files.
    Returns the chunk rows."""
    ox, oy, oz = x[order], y[order], z[order]
    on = n[order]
    oc = corner[order]
    os_ = np.zeros(len(order))
    if len(order) > 1:
        os_[1:] = np.cumsum(np.sqrt(np.diff(ox) ** 2 + np.diff(oy) ** 2 + np.diff(oz) ** 2))
    d2, ind, steep, near, unknown = sample_flags(gr, ox, oy, oz, on)
    slow = (ind | steep | unknown)[:-1] if len(order) > 1 else np.zeros(0, bool)
    if len(slow):
        slow = slow | (ind | steep | unknown)[1:]
    cuts = cut_chunks(os_, slow, chunk_max, look_r)
    rows = []
    nck = len(cuts)
    for k, (i0, i1) in enumerate(cuts):
        sl = slice(i0, i1 + 1)
        f = "chunk_%02d.txt" % (k + 1)
        fr = "chunk_%02d_rev.txt" % (k + 1)
        cx, cy, cz, cn, cc = ox[sl], oy[sl], oz[sl], on[sl], oc[sl].copy()
        cc[0] = cc[-1] = True
        npts = write_route_file(os.path.join(outdir, f), cx, cy, cz, cn, cc,
                                ["seekplan %s chunk %d of %d (traversal order)" % (tag, k + 1, nck)], gr)
        write_route_file(os.path.join(outdir, fr), cx[::-1], cy[::-1], cz[::-1], cn[::-1], cc[::-1],
                         ["seekplan %s chunk %d of %d reversed (for a turn-round)" % (tag, k + 1, nck)], gr)
        segs = []
        for q in range(i0, i1):
            dl = os_[q + 1] - os_[q]
            segs.append((dl, dl / (V_WALK if slow[q] else V_RUN)))
        walk_s = sum(b for a, b in segs)
        ln = os_[i1] - os_[i0]
        eh = end_heading(ox, oy, i1, i0)
        ah = ahead_heading(ox, oy, os_, i1, +1, 20.0, closed_ahead)
        reh = end_heading(ox, oy, i0, i1)
        rah = ahead_heading(ox, oy, os_, i0, -1, 20.0, closed_ahead)
        full = all_full or (k % FULL_EVERY == FULL_EVERY - 1) or k == nck - 1
        face = ah if (ah is not None and eh is not None and angdiff(ah, eh) > FACE_DEG and not full) else None
        rface = rah if (rah is not None and reh is not None and angdiff(rah, reh) > FACE_DEG) else None
        emx, emy = world_to_map(ox[i1], oy[i1])
        smx, smy = world_to_map(ox[i0], oy[i0])
        rows.append(dict(k=k + 1, file=f, rev=fr, points=npts, len_yd=ln, walk_s=walk_s,
                         timeout_s=int(math.ceil(walk_s * 2.0 + 15.0)), sx=smx, sy=smy, sz=oz[i0],
                         ex=emx, ey=emy, ez=oz[i1], end_head=eh, ahead=ah, rev_end_head=reh, rev_ahead=rah,
                         look="full" if full else "fast", face=face, rev_face=rface,
                         look_s=T_LOOK_FULL if full else T_LOOK_FAST, face_s=T_FACE if face is not None else 0.0,
                         indoor=float(np.mean(ind[sl])), doodads=doodads_near(dd, cx, cy, cz),
                         unknown=int(np.sum(unknown[sl])), segs=segs, i0=i0, i1=i1, wait_s=0.0))
    return rows, (ox, oy, oz, os_)


def fmt_h(v):
    return "-" if v is None else "%.0f" % v


def fmt_gap(v):
    """(chase round 2) a gap in yd for plan.env / the SEEKPLAN line; '-' = not applicable"""
    return "-" if v is None else "%.2f" % v


def write_plan_files(outdir, rows, env, summary_lines):
    cols = ["k", "file", "rev_file", "points", "len_yd", "walk_s", "timeout_s", "start_x", "start_y", "start_z",
            "end_x", "end_y", "end_z", "look", "face", "end_head", "rev_face", "rev_end_head", "npc_wait_s",
            "indoor_share", "doodads_near", "unknown_floor"]
    lines = ["\t".join(cols)]
    for r in rows:
        lines.append("\t".join([
            str(r["k"]), r["file"], r["rev"], str(r["points"]), "%.1f" % r["len_yd"], "%.1f" % r["walk_s"],
            str(r["timeout_s"]), "%.4f" % r["sx"], "%.4f" % r["sy"], "%.2f" % r["sz"],
            "%.4f" % r["ex"], "%.4f" % r["ey"], "%.2f" % r["ez"], r["look"], fmt_h(r["face"]), fmt_h(r["end_head"]),
            fmt_h(r["rev_face"]), fmt_h(r["rev_end_head"]), "%.0f" % r["wait_s"], "%.2f" % r["indoor"],
            str(r["doodads"]), str(r["unknown"])]))
    with open(os.path.join(outdir, "plan.tsv"), "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(outdir, "plan.env"), "w", encoding="ascii", newline="\n") as f:
        for k, v in env:
            f.write("%s=%s\n" % (k, v))
    with open(os.path.join(outdir, "plan_summary.txt"), "w", encoding="ascii", errors="replace", newline="\n") as f:
        f.write("\n".join(summary_lines) + "\n")


def cmd_loop(a):
    set_low_priority()
    os.makedirs(a.outdir, exist_ok=True)
    seek_ready.mark(a.outdir)
    logf = open(os.path.join(a.outdir, "seekplan.log"), "w", encoding="ascii", errors="replace", newline="\n")

    def log(msg):
        logf.write(msg + "\n")
        if a.verbose:
            print(msg)

    wps, guid = load_waypoints(a.npc)
    if not wps:
        if a.npc in AREA_WALKERS:
            mx, my, z, r, desc = AREA_WALKERS[a.npc]
            log("npc %d has no way points; area walker (%s): area plan" % (a.npc, desc))
            a.at, a.radius, a.z_area = [mx, my], r, z
            logf.close()
            return cmd_area(a)
        logf.close()
        print("SEEKPLAN npc=%d ok=0 why=no_waypoints" % a.npc)
        return 2
    gr = gate_grid(load_grid_once(grid_default(a.grid)), a)     # (rule1_planners2) discs of a failed gate check
    t0 = time.time()
    log("npc %d %s guid %s: %d way points" % (a.npc, wps[0]["name"], guid, len(wps)))
    pts = [(w["wx"], w["wy"], w["z"]) for w in wps]
    P, leg_idx, fall = build_path(gr, pts, True, log, direct_close=getattr(a, "_direct_close", False))
    x, y, z, n, corner, s = P.arrays()
    L = float(s[-1])
    if L < 2.0:
        print("SEEKPLAN npc=%d ok=0 why=loop_too_short" % a.npc)
        return 2
    s_wp = [float(s[i]) for i in leg_idx]
    waits = [w["wait_s"] for w in wps][:len(s_wp)]
    kt, ks, period = npc_knots(s_wp, waits, L)
    apex = detect_line(x, y, z, s)
    mode = "line" if apex is not None else "loop"
    log("loop %.1f yd, period %.1f s (walk %.1f s + waits %.1f s), legs %d, straight fallbacks %d, mode %s"
        % (L, period, L / V_NPC, sum(waits), len(s_wp), len(fall), mode))
    # loop.tsv
    with open(os.path.join(a.outdir, "loop.tsv"), "w", encoding="ascii", newline="\n") as f:
        f.write("arc_yd\tmapx\tmapy\tz\tnode\tway_point\twait_s\n")
        wpat = dict((int(i), q) for q, i in enumerate(leg_idx))
        last = -9.0
        for i in range(len(x)):
            if i in wpat or s[i] - last >= 1.0 or i == len(x) - 1:
                mx, my = world_to_map(x[i], y[i])
                q = wpat.get(i)
                f.write("%.1f\t%.4f\t%.4f\t%.2f\t%d\t%s\t%s\n" % (s[i], mx, my, z[i], n[i],
                        "-" if q is None else str(wps[q]["seq"]), "-" if q is None else "%.0f" % waits[q]))
                last = s[i]
    # start and join. Line mode: only the part of the out leg on the walk grid (contiguous, from way point 1)
    m = len(x)
    run_end = apex
    if mode == "line":
        run_end = 0
        while run_end + 1 <= apex and n[run_end + 1] >= 0:
            run_end += 1
        cand = np.array(sorted(set([0, run_end])), np.int64)
    else:
        cand = np.arange(0, m, 4)
        cand = cand[n[cand] >= 0] if np.any(n[cand] >= 0) else cand
    if a.from_map is not None:
        sx, sy = map_to_world(a.from_map[0], a.from_map[1])
        starts = start_candidates(gr, sx, sy, a.z, int(a.indoors or 0), float(np.median(z)))
        if not starts:
            print("SEEKPLAN npc=%d ok=0 why=no_start_floor" % a.npc)
            return 2
        jr = choose_join_multi(gr, x, y, z, n, s, starts, cand, log)
        start_xy, start_kind = (a.from_map[0], a.from_map[1]), "given"
    else:
        kp = known_points()
        if not kp:
            print("SEEKPLAN npc=%d ok=0 why=no_known_points" % a.npc)
            return 2
        kd = []
        for (kx, ky, src) in kp:
            wx, wy = map_to_world(kx, ky)
            kd.append((float(np.min(np.hypot(x[cand] - wx, y[cand] - wy))), kx, ky, src))
        kd.sort()
        jr, start_xy = None, None
        for d, kx, ky, src in kd[:4]:
            wx, wy = map_to_world(kx, ky)
            r = choose_join_multi(gr, x, y, z, n, s, start_candidates(gr, wx, wy, None, 0, float(np.median(z))), cand, log)
            if r is None:
                log("  known point %.4f,%.4f (%s): no route to the loop" % (kx, ky, src))
                continue
            if jr is None or r[2] < jr[2]:
                jr, start_xy = (r[0], r[1], r[2], r[3], r[4] + " (" + src + ")"), (kx, ky)
        start_kind = "known_point"
    if jr is None:
        print("SEEKPLAN npc=%d ok=0 why=no_route_to_loop" % a.npc)
        return 2
    J, appr, appr_len, start_node, start_how = jr
    log("start %s %.4f,%.4f: %s" % (start_kind, start_xy[0], start_xy[1], start_how))
    jmx, jmy = world_to_map(x[J], y[J])
    # (chase round 2) what the runners can check: approach end -> join sample, last sample -> first (loop)
    join_gap = (math.hypot(float(appr[0][-1]) - x[J], float(appr[1][-1]) - y[J])
                if (appr is not None and appr_len > 3.0) else None)
    wrap_gap = math.hypot(x[-1] - x[0], y[-1] - y[0]) if mode == "loop" else None
    approach_file = "-"
    if appr is not None and appr_len > 3.0:
        approach_file = "approach.txt"
        write_route_file(os.path.join(a.outdir, approach_file), appr[0], appr[1], appr[2], appr[3], appr[4],
                         ["seekplan npc %d approach from %s %.4f,%.4f to the join point %.4f,%.4f"
                          % (a.npc, start_kind, start_xy[0], start_xy[1], jmx, jmy)], gr)
    # traversal order
    if mode == "loop":
        # against the NPC: decreasing arc from J, wrapping, one full loop (index m-1 is the same place as 0)
        order = [J]
        k = J
        for _ in range(m - 1):
            k = k - 1
            if k < 0:
                k = m - 2
            order.append(k)
            if k == J:
                break
        if order[-1] != J:
            order.append(J)
        closed_ahead = True
        radius = 1.5
    else:
        # out and back: sweep the on-grid part of the out leg once, from the join end to the other end; the
        # part off the grid (no floor in the 3D map) is not walked: the character waits there with looks
        if J == 0:
            order = list(range(0, run_end + 1))
        else:
            order = list(range(run_end, -1, -1))
        if len(order) < 2:
            order = [J, J]
        closed_ahead = False
        radius = 3.5
    order = np.array(order, np.int64)
    dd = load_doodads()
    rows, cpath = make_chunks(gr, a.outdir, x, y, z, n, corner, s, order, closed_ahead,
                              a.chunk_max, a.look_r, dd, False, "npc %d %s" % (a.npc, mode))
    # NPC stops inside each chunk
    for r in rows:
        idxs = set(order[r["i0"]:r["i1"] + 1].tolist())
        r["wait_s"] = sum(waits[q] for q, i in enumerate(leg_idx) if int(i) in idxs)
    # the first look at the join point is a full one, counted as standing time before the first chunk
    ct, cs = char_timeline(rows, start_wait=T_LOOK_FULL)
    traverse = float(ct[-1])
    ox, oy, oz, os_ = cpath
    tmax = traverse + (period + 5.0 if mode == "line" else 1.0)
    worst, mean, share, wph = meet_sim((s, x, y, z), kt, ks, period, (os_, ox, oy, oz), ct, cs, radius, tmax=tmax)
    approach_s = (appr_len / V_RUN + T_EXE) if approach_file != "-" else 0.0
    end_wait = 0.0
    if mode == "line":
        # after the sweep: looks at the end point until the NPC must have come by
        end_wait = (max(0.0, worst - traverse) if worst is not None else period) + 10.0
    limit = min(LIMIT_LOOP_MAX, math.ceil(1.2 * (traverse + approach_s) + end_wait))
    off_grid = int(np.sum(n < 0))
    env = [("MODE", mode), ("NPC", a.npc), ("NCHUNK", len(rows)), ("TRAVERSE_S", "%.0f" % traverse),
           ("LIMIT_S", "%d" % limit), ("JOIN_X", "%.4f" % jmx), ("JOIN_Y", "%.4f" % jmy),
           ("START_X", "%.4f" % start_xy[0]), ("START_Y", "%.4f" % start_xy[1]), ("START_KIND", start_kind),
           ("APPROACH", approach_file), ("APPROACH_YD", "%.1f" % (appr_len or 0.0)),
           ("APPROACH_TIMEOUT_S", "%d" % int(math.ceil((appr_len or 0.0) / V_WALK + 20))),
           ("PERIOD_S", "%.0f" % period), ("LOOP_YD", "%.1f" % L), ("WORST_MEET_S", fmt_h(worst)),
           ("FIRST_LOOK", "full"), ("END_WAIT_S", "%.0f" % end_wait),
           ("JOIN_GAP_YD", fmt_gap(join_gap)), ("WRAP_GAP_YD", fmt_gap(wrap_gap))]
    summ = ["seekplan loop npc %d (%s), guid %s, %d way points, mode %s" % (a.npc, wps[0]["name"], guid, len(wps), mode),
            "loop length %.1f yd, period %.0f s = walking %.0f s at %.1f yd/s + waits %.0f s" % (L, period, L / V_NPC, V_NPC, sum(waits)),
            "legs routed on the walk grid %d, straight fallbacks %d%s" % (len(s_wp) - len(fall), len(fall),
                                                                         "" if not fall else ": " + "; ".join("leg %d %s" % (i + 1, w) for i, w in fall)),
            "start (%s) %.4f,%.4f; join %.4f,%.4f z %.1f; approach %.1f yd (%s)" % (start_kind, start_xy[0], start_xy[1], jmx, jmy, z[J], appr_len or 0.0, approach_file),
            "traversal %s: %.1f yd in %d chunks, %.0f s with the walks, looks and executor starts" % (
                "against the NPC (one full loop)" if mode == "loop" else "one sweep of the out-and-back line",
                float(os_[-1]), len(rows), traverse),
            "meeting (simulation, every NPC phase in 1 s steps, meet = within %.1f yd): worst %s s, mean %s s, met in %.0f %% of phases%s" % (
                radius, fmt_h(worst), fmt_h(mean), 100 * share, "" if worst is not None else (" (first phase not met: %s s)" % fmt_h(wph))),
            "loop samples without a floor in the 3D map: %d of %d%s" % (off_grid, m, "" if mode != "line" else
                "; line mode: walked part = way point 1 side up to the last sample on the grid (%.1f yd of the %.1f yd out leg), then looks at its end for up to %.0f s" % (float(s[run_end]), float(s[apex]), end_wait)),
            "time limit for seek.sh: %d s (1.2 x (traversal + approach) + end wait, at most %.0f)" % (limit, LIMIT_LOOP_MAX),
            "assumptions: NPC %.1f yd/s, character %.1f yd/s on run points and %.1f on walk points, executor start %.1f s, look fast %.1f s / full %.1f s, face %.1f s; label range %.0f yd"
            % (V_NPC, V_RUN, V_WALK, T_EXE, T_LOOK_FAST, T_LOOK_FULL, T_FACE, a.look_r),
            "grid: %s; planning took %.1f s" % (os.path.basename(grid_default(a.grid)), time.time() - t0)]
    write_plan_files(a.outdir, rows, env, summ)
    for line in summ:
        log(line)
    logf.close()
    # (rule1_planners2) the safety gate over every file of the plan
    items = [(os.path.join(a.outdir, approach_file), True)] if approach_file != "-" else []
    for r in rows:
        items += [(os.path.join(a.outdir, r["file"]), False), (os.path.join(a.outdir, r["rev"]), False)]
    before = seek_ready.snapshot(a.outdir, a.npc)[0]
    g, rc = gate_plan(a, items, cmd_loop, loop=(mode == "loop"))
    if rc is not None:
        return rc
    if g.refuse():
        print("SEEKPLAN npc=%d ok=0 why=gate_%s mode=%s plan=%s%s" % (a.npc, g.why, mode,
                                                                    os.path.abspath(a.outdir).replace("\\", "/"),
                                                                    g.fields()))
        return 2
    seek_ready.publish(a.outdir, a.npc, before, items, g)
    print("SEEKPLAN npc=%d ok=1 mode=%s start=%.4f,%.4f start_kind=%s join=%.4f,%.4f approach_yd=%.1f loop_yd=%.1f "
          "period_s=%.0f chunks=%d traverse_s=%.0f worst_meet_s=%s limit_s=%d join_gap_yd=%s wrap_gap_yd=%s plan=%s"
          % (a.npc, mode, start_xy[0], start_xy[1], start_kind, jmx, jmy, appr_len or 0.0, L, period, len(rows),
             traverse, fmt_h(worst), limit, fmt_gap(join_gap), fmt_gap(wrap_gap),
             os.path.abspath(a.outdir).replace("\\", "/")) + g.fields())
    return 0


def ring_points(gr, cx, cy, z0, radius, frac=0.6, nang=None, ztol=2.0):
    """Points of a ring at frac x radius around (cx, cy) on standable open-sky floors within ztol of z0;
    where the ring point has no such floor the radius is shrunk for that angle (0.9 .. 0.3 of it)."""
    r = frac * radius
    if nang is None:
        nang = max(8, int(math.ceil(2 * math.pi * r / 6.0)))
    out = []
    for q in range(nang):
        ang = 2 * math.pi * q / nang
        for f in (1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3):
            px = cx + f * r * math.cos(ang)
            py = cy + f * r * math.sin(ang)
            i0, j0 = gr.cell_of(px, py)
            best = None
            for k in gr.floors(i0, j0):
                if (gr.ff[k] & 1) and (gr.ff[k] & 2) and abs(gr.fz[k] - z0) <= ztol:
                    if best is None or abs(gr.fz[k] - z0) < abs(gr.fz[best] - z0):
                        best = k
            if best is not None:
                out.append((px, py, float(gr.fz[best]), f))
                break
    return out


def cmd_area(a):
    set_low_priority()
    os.makedirs(a.outdir, exist_ok=True)
    seek_ready.mark(a.outdir)
    npc = a.npc if a.npc is not None else 0
    z0 = getattr(a, "z_area", None)
    if z0 is None:
        z0 = a.z
    gr = gate_grid(load_grid_once(grid_default(a.grid)), a)     # (rule1_planners2) discs of a failed gate check
    cx, cy = map_to_world(a.at[0], a.at[1])
    if z0 is None:
        nd, how = wm().pick_start(gr, cx, cy, None)
        if nd is None:
            print("SEEKPLAN npc=%d ok=0 why=no_floor_at_area" % npc)
            return 2
        z0 = float(gr.fz[nd])
    t0 = time.time()
    rp = ring_points(gr, cx, cy, z0, a.radius)
    if len(rp) < 4:
        print("SEEKPLAN npc=%d ok=0 why=no_ring" % npc)
        return 2
    notes = []
    shr = [p for p in rp if p[3] < 1.0]
    if shr:
        notes.append("%d of %d ring points pulled inward (no open floor at %.0f %% of the radius there)" % (len(shr), len(rp), 60))
    # start: given point (its floors in order of preference) or the 4 known points nearest the centre; the ring
    # is walked from the ring point nearest the start
    if a.from_map is not None:
        sx, sy = map_to_world(a.from_map[0], a.from_map[1])
        # forwarded from 'loop' (z_area set): --z is the character's height; in 'area' --z is the area's floor
        zs = a.z if getattr(a, "z_area", None) is not None else None
        tries = [((a.from_map[0], a.from_map[1]), "given", start_candidates(gr, sx, sy, zs, int(a.indoors or 0), z0))]
    else:
        kp = known_points()
        if not kp:
            print("SEEKPLAN npc=%d ok=0 why=no_known_points" % npc)
            return 2
        kp.sort(key=lambda q: math.hypot(*(np.array(map_to_world(q[0], q[1])) - np.array([cx, cy]))))
        tries = []
        for kq in kp[:4]:
            wx, wy = map_to_world(kq[0], kq[1])
            tries.append(((kq[0], kq[1]), "known_point", start_candidates(gr, wx, wy, None, 0, z0)))
    logl = []
    best = None
    for sxy, skind, starts in tries:
        for st, how in starts:
            gx, gy = gr.center(st)
            q0 = min(range(len(rp)), key=lambda q: math.hypot(rp[q][0] - gx, rp[q][1] - gy))
            got, why = route_poly(gr, st, rp[q0][0], rp[q0][1], rp[q0][2])
            if got is None:
                logl.append("start %.4f,%.4f floor z %.2f: no route to the ring (%s)" % (sxy[0], sxy[1], gr.fz[st], why))
                continue
            L0 = plen(got[0], got[1], got[2])
            if best is None or L0 < best[0]:
                best = (L0, sxy, skind, q0, got)
            break
    if best is None:
        print("SEEKPLAN npc=%d ok=0 why=no_route_to_area" % npc)
        return 2
    appr_len, start_xy, start_kind, q0, got = best
    ring = rp[q0:] + rp[:q0]
    P, leg_idx, fall = build_path(gr, [(p[0], p[1], p[2]) for p in ring], True, logl.append)
    # (chase round 2) an area walker has no direction: walk the ring the way that turns least where the approach
    # meets it (04:52 npc 11827: the approach came in heading east, the ring left heading west, a U-turn at the
    # join; rules_check: 175 deg, rule 2 pair). Both orientations start at the same ring point.
    ah = end_heading(np.asarray(got[0]), np.asarray(got[1]), len(got[0]) - 1, 0) if len(got[0]) > 1 else None
    if ah is not None and len(ring) > 2:
        P2, leg2, fall2 = build_path(gr, [(p[0], p[1], p[2]) for p in [ring[0]] + ring[:0:-1]], True, logl.append)
        x1, y1 = np.array(P.x), np.array(P.y)
        x2, y2 = np.array(P2.x), np.array(P2.y)
        h1 = ahead_heading(x1, y1, None, 0, +1, 3.0, False)
        h2 = ahead_heading(x2, y2, None, 0, +1, 3.0, False)
        if h1 is not None and h2 is not None and angdiff(h2, ah) + 10.0 < angdiff(h1, ah):
            logl.append("ring walked the other way: turn at the join %.0f deg instead of %.0f deg"
                        % (angdiff(h2, ah), angdiff(h1, ah)))
            P, leg_idx, fall = P2, leg2, fall2
    x, y, z, n, corner, s = P.arrays()
    jmx, jmy = world_to_map(x[0], y[0])
    # (chase round 2) the approach ends exactly on the ring's first sample (it was routed to the ring point,
    # whose node centre is P[0], and stopped up to 3 yd short of it)
    got, join_gap = close_gap(gr, got, float(x[0]), float(y[0]), float(z[0]))
    appr_len = plen(got[0], got[1], got[2])
    if join_gap > GAP_OK_YD:
        logl.append("approach ends %.2f yd from the ring start (gap kept)" % join_gap)
    wrap_gap = math.hypot(x[-1] - x[0], y[-1] - y[0])
    approach_file = "-"
    if appr_len > 3.0:
        approach_file = "approach.txt"
        write_route_file(os.path.join(a.outdir, approach_file), got[0], got[1], got[2], got[3], got[4],
                         ["seekplan area approach from %s %.4f,%.4f to the ring start %.4f,%.4f"
                          % (start_kind, start_xy[0], start_xy[1], jmx, jmy)], gr)
    order = np.arange(len(x), dtype=np.int64)
    dd = load_doodads()
    rows, cpath = make_chunks(gr, a.outdir, x, y, z, n, corner, s, order, True, AREA_CHUNK_MAX,
                              a.look_r, dd, True, "area %.4f,%.4f r %.0f" % (a.at[0], a.at[1], a.radius))
    ct, cs = char_timeline(rows, start_wait=T_LOOK_FULL)
    traverse = float(ct[-1])
    limit = int(LIMIT_AREA)
    with open(os.path.join(a.outdir, "loop.tsv"), "w", encoding="ascii", newline="\n") as f:
        f.write("arc_yd\tmapx\tmapy\tz\tnode\tway_point\twait_s\n")
        last = -9.0
        for i in range(len(x)):
            if s[i] - last >= 1.0 or i == len(x) - 1:
                mx, my = world_to_map(x[i], y[i])
                f.write("%.1f\t%.4f\t%.4f\t%.2f\t%d\t-\t-\n" % (s[i], mx, my, z[i], n[i]))
                last = s[i]
    env = [("MODE", "area"), ("NPC", npc), ("NCHUNK", len(rows)), ("TRAVERSE_S", "%.0f" % traverse),
           ("LIMIT_S", "%d" % limit), ("JOIN_X", "%.4f" % jmx), ("JOIN_Y", "%.4f" % jmy),
           ("START_X", "%.4f" % start_xy[0]), ("START_Y", "%.4f" % start_xy[1]), ("START_KIND", start_kind),
           ("APPROACH", approach_file), ("APPROACH_YD", "%.1f" % appr_len),
           ("APPROACH_TIMEOUT_S", "%d" % int(math.ceil(appr_len / V_WALK + 20))),
           ("PERIOD_S", "-"), ("LOOP_YD", "%.1f" % float(s[-1])), ("WORST_MEET_S", "-"), ("FIRST_LOOK", "full"), ("END_WAIT_S", "0"),
           ("AREA", "%.4f,%.4f,%.1f,%.1f" % (a.at[0], a.at[1], a.radius, z0)),
           ("JOIN_GAP_YD", fmt_gap(join_gap if approach_file != "-" else None)), ("WRAP_GAP_YD", fmt_gap(wrap_gap))]
    summ = ["seekplan area npc %d: centre %.4f,%.4f z %.1f radius %.0f yd (ring at 60 %% = %.0f yd)" % (npc, a.at[0], a.at[1], z0, a.radius, 0.6 * a.radius),
            "ring %.1f yd through %d ring points, %d chunks (<= %.0f yd), a full look (look:6:4) after each; %s"
            % (float(s[-1]), len(ring), len(rows), AREA_CHUNK_MAX, "; ".join(notes) if notes else "all ring points at 60 %"),
            "legs routed %d, straight fallbacks %d" % (len(leg_idx) - len(fall), len(fall)),
            "start (%s) %.4f,%.4f; ring start %.4f,%.4f; approach %.1f yd (%s)" % (start_kind, start_xy[0], start_xy[1], jmx, jmy, appr_len, approach_file),
            "one round %.0f s with the walks, looks and executor starts; time limit %d s (several rounds)" % (traverse, limit),
            "no way points: no meeting guarantee; every look point is within about %.0f yd of any point of the disc" % (max(0.6 * a.radius, 0.4 * a.radius) + AREA_CHUNK_MAX / 2),
            "grid: %s; planning took %.1f s" % (os.path.basename(grid_default(a.grid)), time.time() - t0)]
    write_plan_files(a.outdir, rows, env, summ)
    with open(os.path.join(a.outdir, "seekplan.log"), "a", encoding="ascii", errors="replace", newline="\n") as f:
        f.write("\n".join(logl + summ) + "\n")
    # (rule1_planners2) the safety gate over every file of the plan
    items = [(os.path.join(a.outdir, approach_file), True)] if approach_file != "-" else []
    for r in rows:
        items += [(os.path.join(a.outdir, r["file"]), False), (os.path.join(a.outdir, r["rev"]), False)]
    before = seek_ready.snapshot(a.outdir, npc)[0]
    g, rc = gate_plan(a, items, cmd_area)
    if rc is not None:
        return rc
    if g.refuse():
        print("SEEKPLAN npc=%d ok=0 why=gate_%s mode=area plan=%s%s" % (npc, g.why,
                                                                      os.path.abspath(a.outdir).replace("\\", "/"),
                                                                      g.fields()))
        return 2
    seek_ready.publish(a.outdir, npc, before, items, g)
    print("SEEKPLAN npc=%d ok=1 mode=area start=%.4f,%.4f start_kind=%s join=%.4f,%.4f approach_yd=%.1f loop_yd=%.1f "
          "period_s=- chunks=%d traverse_s=%.0f worst_meet_s=- limit_s=%d join_gap_yd=%s wrap_gap_yd=%s plan=%s"
          % (npc, start_xy[0], start_xy[1], start_kind, jmx, jmy, appr_len, float(s[-1]), len(rows), traverse, limit,
             fmt_gap(join_gap if approach_file != "-" else None), fmt_gap(wrap_gap),
             os.path.abspath(a.outdir).replace("\\", "/")) + g.fields())
    return 0


# ---------------------------------------------------------------- self test (pure parts, no grid)

def selftest():
    bad = []

    def check(c, msg):
        print(("ok   " if c else "FAIL ") + msg)
        if not c:
            bad.append(msg)

    # schedule: square loop 40 yd, wait 10 s at way point 3
    kt, ks, P = npc_knots([0.0, 10.0, 20.0, 30.0], [0, 0, 10.0, 0], 40.0, v=2.5)
    check(abs(P - (16.0 + 10.0)) < 1e-9, "period = walk 16 s + wait 10 s")
    a = npc_arc(kt, ks, P, 40.0, np.array([0.0, 8.0, 10.0, 17.0, 26.0, 30.0]))
    check(np.allclose(a, [0.0, 20.0, 20.0, 20.0, 40.0, 50.0]), "arc over time incl. the wait (8..18 s) and the next period")
    # meeting on a circle loop: NPC and character on the same polyline, opposite directions
    th = np.linspace(0, 2 * np.pi, 401)
    R = 20.0
    x = R * np.cos(th)
    y = R * np.sin(th)
    z = np.zeros_like(x)
    s = np.zeros(len(x))
    s[1:] = np.cumsum(np.hypot(np.diff(x), np.diff(y)))
    L = s[-1]
    kt, ks, P = npc_knots([0.0], [0.0], L)
    cx, cy, cz = x[::-1], y[::-1], z[::-1]
    ct = np.array([0.0, L / 7.0])
    cs = np.array([0.0, L])
    w, mean, share, _ = meet_sim((s, x, y, z), kt, ks, P, (s, cx, cy, cz), ct, cs, 1.5, dt=0.05)
    check(share == 1.0 and w is not None, "opposite directions on a loop: met in every phase")
    check(w <= L / (7.0 + 2.5) + 0.5, "worst meeting <= L / (v_char + v_npc) (%.1f <= %.1f)" % (w, L / 9.5 + 0.5))
    # same direction: a phase exists where they never meet within one traversal
    ct2 = np.array([0.0, L / 7.0])
    w2, mean2, share2, _ = meet_sim((s, x, y, z), kt, ks, P, (s, x, y, z), ct2, cs, 1.5, dt=0.05)
    check(share2 < 1.0, "same direction: not met in every phase (%.0f %%)" % (100 * share2))
    # chunk cutting
    ss = np.arange(0, 101, 1.0)
    cuts = cut_chunks(ss, np.zeros(100, bool), 30.0, 32.0)
    lens = [ss[b] - ss[a] for a, b in cuts]
    check(all(l <= 30.0 + 1e-6 for l in lens) and abs(sum(lens) - 100) < 1e-6, "outdoor chunks <= 30 yd and cover the path")
    check(max(lens) <= 32.0 / (1 + 2.5 / 7.0) + 1.0, "outdoor chunk length limited by the closing rule (%.1f)" % max(lens))
    cuts = cut_chunks(ss, np.ones(100, bool), 30.0, 32.0)
    check(max(ss[b] - ss[a] for a, b in cuts) <= 16.0 + 1e-6, "indoor (walk) chunks <= 16 yd")
    check(abs(heading_of(0.0, -1.0) - 0.0) < 1e-9 and abs(heading_of(-1.0, 0.0) - 90.0) < 1e-9
          and abs(heading_of(1.0, 0.0) - 270.0) < 1e-9, "headings: world -y = east 0, -x = south 90, +x = north 270")
    mx, my = world_to_map(*map_to_world(60.2, 57.03))
    check(abs(mx - 60.2) < 1e-6 and abs(my - 57.03) < 1e-6, "map <-> world round trip")
    print("selftest: %d failed" % len(bad))
    return 1 if bad else 0


def cmd_reroute(a):
    """A walk-grid route from where the character stands (map X Y, height Z) to a point (map X Y Z), for the
    runner after a stall or after a sight approach moved the character off the plan. One line:
    REROUTE ok=1 len_yd=<n> points=<n> file=<path> | REROUTE ok=0 why=<word>"""
    set_low_priority()
    gr = gate_grid(load_grid_once(grid_default(a.grid)), a)     # (rule1_planners2) discs of a failed gate check
    sx, sy = map_to_world(a.from_map[0], a.from_map[1])
    gx, gy = map_to_world(a.to[0], a.to[1])
    gz = a.to[2]
    starts = start_candidates(gr, sx, sy, a.z, 0, gz)
    for st, how in starts:
        # (chase round 2) exact end (seek.sh walks the chunk from its first point right after a rejoin)
        got, why, gap = route_exact(gr, st, gx, gy, gz)
        if got is None:
            continue
        npts = write_route_file(a.out, got[0], got[1], got[2], got[3], got[4],
                                ["seekplan reroute from map %.4f,%.4f (%s) to %.4f,%.4f z %.2f"
                                 % (a.from_map[0], a.from_map[1], how, a.to[0], a.to[1], gz)], gr)
        # (rule1_planners2) the safety gate (the reroute is walked as written)
        g, rc = gate_plan(a, [(a.out, False)], cmd_reroute)
        if rc is not None and (rc == 0 or getattr(a, "_gate_done", False)):
            return rc
        a._gate_done = True
        if g is None:
            # the re-plan with the discs found no route: the file at a.out is still this one
            import plangate
            g = plangate.check([(a.out, False)])
            g.tries = getattr(a, "_gate_try", 0)
        if g.refuse():
            print("REROUTE ok=0 why=gate_%s file=%s%s" % (g.why, os.path.abspath(a.out).replace("\\", "/"), g.fields()))
            return 2
        print("REROUTE ok=1 len_yd=%.1f points=%d gap_yd=%.2f file=%s" % (plen(got[0], got[1], got[2]), npts, gap,
                                                                         os.path.abspath(a.out).replace("\\", "/"))
              + g.fields())
        return 0
    # (rule1_planners2 fix round 2) inside a gate re-plan the caller prints the one REROUTE line: this one to stderr
    print("REROUTE ok=0 why=%s" % ("no_start_floor" if not starts else "no_route"),
          file=sys.stderr if getattr(a, "_gate_try", 0) else sys.stdout)
    return 2


def patrol_ids(path=PATROL):
    """(menu b7) npc ids with at least one row in patrol_points.tsv, sorted by number."""
    ids = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            head = f.readline().rstrip("\n").split("\t")
            if "npc_id" in head:
                k = head.index("npc_id")
                for line in f:
                    p = line.rstrip("\n").split("\t")
                    if len(p) > k and p[k].strip().isdigit():
                        ids.add(int(p[k]))
    return sorted(ids)


def cmd_walkers(a):
    """(menu b7) One line naming the walkers this planner knows; no grid, no files written."""
    area = sorted(AREA_WALKERS)
    pat = patrol_ids()
    print("SEEKWALKERS area=%s patrol=%s" % (",".join(str(i) for i in area) or "-",
                                             ",".join(str(i) for i in pat) or "-"))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="plans for meeting walking NPCs (no game input)")
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("walkers")
    rr = sub.add_parser("reroute")
    rr.add_argument("--from-map", type=float, nargs=2, metavar=("X", "Y"), required=True)
    rr.add_argument("--z", type=float)
    rr.add_argument("--to", type=float, nargs=3, metavar=("X", "Y", "Z"), required=True)
    rr.add_argument("--out", required=True)
    rr.add_argument("--grid")
    rr.add_argument("--pace", choices=("new", "old"), default="new")
    for name in ("loop", "area"):
        p = sub.add_parser(name)
        p.add_argument("--npc", type=int, required=(name == "loop"))
        p.add_argument("--outdir", required=True)
        p.add_argument("--from-map", type=float, nargs=2, metavar=("X", "Y"))
        p.add_argument("--z", type=float)
        p.add_argument("--indoors", type=int, choices=(0, 1), default=0)
        p.add_argument("--grid")
        p.add_argument("--look-r", type=float, default=LOOK_R)
        p.add_argument("--verbose", action="store_true")
        p.add_argument("--pace", choices=("new", "old"), default="new",
                       help="route file flags: new (pace.py) or old (walk on indoor / steep / unknown)")
        if name == "loop":
            p.add_argument("--chunk-max", type=float, default=CHUNK_MAX)
        else:
            p.add_argument("--at", type=float, nargs=2, metavar=("X", "Y"), required=True)
            p.add_argument("--radius", type=float, required=True)
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    global PACE_MODE
    PACE_MODE = getattr(a, "pace", None) or "new"
    if a.cmd == "loop":
        a.chunk_max = min(a.chunk_max, CHUNK_MAX)
        return cmd_loop(a)
    if a.cmd == "area":
        return cmd_area(a)
    if a.cmd == "reroute":
        return cmd_reroute(a)
    if a.cmd == "walkers":
        return cmd_walkers(a)
    ap.print_help()
    return 9


if __name__ == "__main__":
    sys.exit(main())
