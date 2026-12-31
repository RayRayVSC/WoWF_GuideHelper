#!/usr/bin/env python3
"""meshnav.py - route planner on the 3D walk grid for the key-press walker (no game input).

Uses walkmesh.py as a library (grid, start floor, A-star, route writer). Sends nothing to the game.

Commands
  plan --npc ID [--from-map X Y] [--indoors 0|1] [--z Z] --out ROUTE
        one stdout line:
        MESHPLAN npc=<id> ok=1 start=<x,y> start_kind=<given|known_point> len_yd=<n> up=<n> down=<n>
                 doors=<n> route=<path> npc_xy=<x,y> npc_z=<z> stand=<x,y> grid=<file> start_floor=<how>
                 start_src=<src> warn=<w,...|-> note=<n,...|-> run_yd=<n> walk_yd=<n>
                 stand_kind=<same_floor|across_counter|old_rule>
        or  MESHPLAN npc=<id> ok=0 why=<word> grid=<file> warn=<...> note=<...> [stand_kind=<kind>]
        Round 2 (2026-11-26 evening): --pace new|old (default new: run everywhere, walk only in the last
        5 yd, on slopes above 0.45, beside drops in turns, in one-cell gaps in sharp turns; see pace.py),
        --stand new|old (default new: a floor reached from the NPC's feet by <= 6 yd of walking, else
        one with a clear line at chest height over a counter, else the old rule with warn stand_old_rule;
        see stand.py). The fields run_yd= walk_yd= stand_kind= are new and come last.
        Without --from-map the start is chosen: among the points the walking program is known to reach
        (start points of data/npcmenu/hand_routes.tsv, stand points of NPCs the program itself reached:
        targets.tsv class reached AND a reached 'visit' row in menu_runs.tsv, the rule of navmenu.py)
        within 250 yd (2D) of the NPC, on their open-sky floor in the main walkable area, the one with
        the shortest route (one reverse search from the NPC).
  block --at X Y [--z Z] --radius YD --why WORD   append a learned obstacle (map percent, yards)
  blocks                                         list the learned obstacles
  unblock --why WORD                             remove the learned obstacles with exactly this why word
                                                 (review 2026-11-26; a block within GOAL_KEEP_YD + its radius
                                                 of the goal NPC is not applied, warn goal_near_learned_block)
  loop --npc ID --outdir DIR                     patroller loop: belongs to the seek part (stub here
                                                 unless code/meshnav_loop.py provides main(argv))
  smoke [--outdir DIR]                           real-data smoke run: plans npc 1333 1315 3628 1733 267118
  --selftest                                     synthetic tests (walkmesh's house / cellar / terrace scene)

Closed for routes: learned obstacles (learned_blocks.tsv), keep-away shapes of data/nav/1453/nogo.tsv
(kinds circle, poly, field, avoid, wcircle, wpoly; NOT nostep / levels / noexplore: those describe the
flat map's two-floor ambiguity, which the 3D grid resolves). A shape that contains the goal NPC (or a
given start) stays open and adds a warn word.

Map 1453 percent <-> world: walkmesh.world_to_map / map_to_world.
"""
import argparse
import copy
import ctypes
import datetime
import math
import os
import re
import sys
import time

import numpy as np
from numba import njit

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import walkmesh as wm  # noqa: E402
import pace as pacemod  # noqa: E402  (planner round 2: run / walk flags)
import stand as standmod  # noqa: E402  (planner round 2: stand on the NPC's own side)
import plangate  # noqa: E402  (rule1_planners2 2026-11-27: the safety gate on every plan, see plangate.py)

wm._LOG_TO_FILE = False

MESH3D = wm.MESH3D
OUT = wm.OUT
ROOT = wm.ROOT
DEF_WOWHELPER = os.path.join(ROOT, "wowhelper")
GRID_DD = os.path.join(OUT, "walkgrid_dd.npz")
GRID_PLAIN = os.path.join(OUT, "walkgrid.npz")
MAX_CAND_YD = 250.0
BLOCK_Z_TOL = 1.5        # a block with z closes floors within this height of z
BLOCK_REF_TOL = 2.0      # a block without z: floors within this of the open-sky or the lowest floor
GOAL_KEEP_YD = 3.0       # (review) a learned block whose disc comes within this of the goal NPC is not applied
GOAL_KEEP_DZ = 2.0       # (review) ... when its z (if any) is within this of the NPC's z (another floor is not near)
LEARNED_COLS = ["t", "mapx", "mapy", "z", "radius_yd", "why"]
CLOSED_KINDS = ("circle", "poly", "field", "avoid", "wcircle", "wpoly")
IGNORED_KINDS = ("nostep", "levels", "noexplore")
REACHED_STATES = ("visited", "silent", "no_dialogue")            # navmenu.py STATE_CLASS -> reached
REACHED_VERDICTS = ("visited", "silent", "no_dialogue", "editbox")  # navmenu.py REACHED_VERDICTS
SMOKE_NPCS = (1333, 1315, 3628, 1733, 267118)
GATE = True              # (rule1_planners2) plan_core checks every written plan with plangate (both directions:
                         # meshgo walks it in and back); the selftest switches it off (its scenes are not Stormwind)


def err(msg):
    sys.stderr.write("meshnav: %s\n" % msg)
    sys.stderr.flush()


def set_low_priority():
    try:
        k = ctypes.windll.kernel32
        k.SetPriorityClass(k.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


def word(s):
    """one token for a key=value field"""
    s = re.sub(r"[^A-Za-z0-9_:.,+/-]+", "_", str(s)).strip("_")
    return s or "-"


def fnum(s):
    try:
        v = float(str(s).strip())
    except (TypeError, ValueError):
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return v


def read_tsv(path):
    """UTF-8 TSV with a header row -> list of dicts; '#' lines and blank lines skipped."""
    rows = []
    if not path or not os.path.exists(path):
        return rows
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        lines = f.read().split("\n")
    if not lines or not lines[0].strip():
        return rows
    head = [h.strip() for h in lines[0].rstrip("\r").split("\t")]
    for ln in lines[1:]:
        ln = ln.rstrip("\r")
        if not ln.strip() or ln.startswith("#"):
            continue
        cells = ln.split("\t")
        if len(cells) < len(head):
            cells += [""] * (len(head) - len(cells))
        rows.append(dict(zip(head, cells)))
    return rows


class Paths(object):
    def __init__(self, wowhelper=None, learned=None):
        w = wowhelper or DEF_WOWHELPER
        self.w = w
        self.creatures = os.path.join(w, "data", "cmangos_classicdb", "sw_creatures.tsv")
        self.npcs = os.path.join(w, "data", "npcmenu", "npcs.tsv")
        self.hand_routes = os.path.join(w, "data", "npcmenu", "hand_routes.tsv")
        self.menu_runs = os.path.join(w, "data", "npcmenu", "menu_runs.tsv")
        self.targets = os.path.join(w, "data", "nav", "1453", "targets.tsv")
        self.nogo = os.path.join(w, "data", "nav", "1453", "nogo.tsv")
        self.learned = learned or os.path.join(w, "data", "mesh3d", "learned_blocks.tsv")


def grid_path(given=None):
    if given:
        return given
    return GRID_DD if os.path.exists(GRID_DD) else GRID_PLAIN


# ---------------------------------------------------------------- kernels

@njit(cache=True)
def _label(cs, fz, ff, mask, fcell, nj, step):
    """connected components of the standable floors (links of the walk grid)"""
    n = fz.shape[0]
    lab = np.full(n, -1, np.int32)
    stack = np.empty(n, np.int64)
    cur = 0
    for s in range(n):
        if lab[s] >= 0 or not (ff[s] & 1):
            continue
        lab[s] = cur
        stack[0] = s
        top = 1
        while top > 0:
            top -= 1
            u = stack[top]
            for d in range(8):
                v = wm._neighbor(cs, fz, ff, mask, fcell, nj, u, d, step)
                if v >= 0 and lab[v] < 0:
                    lab[v] = cur
                    stack[top] = v
                    top += 1
        cur += 1
    return lab, cur


def main_component(gr):
    lab, n = _label(gr.cs, gr.fz, gr.ff, gr.mask, gr.fcell, gr.ncj, wm.P_STEP)
    if n == 0:
        return lab, -1
    cnt = np.bincount(lab[lab >= 0], minlength=n)
    return lab, int(np.argmax(cnt))


# ---------------------------------------------------------------- floors

def ring_nodes(gr, x, y, search=2.0, ff=None):
    """standable floors of the nearest ring of cells (around x, y) that has any, and the ring radius in yd"""
    ff = gr.ff if ff is None else ff
    i0, j0 = gr.cell_of(x, y)
    rr = int(math.ceil(search / gr.c))
    for r in range(0, rr + 1):
        cand = []
        for di in range(-r, r + 1):
            for dj in range(-r, r + 1):
                if max(abs(di), abs(dj)) != r:
                    continue
                for k in gr.floors(i0 + di, j0 + dj):
                    if ff[k] & 1:
                        cand.append(k)
        if cand:
            return cand, r * gr.c
    return [], None


def _cluster_means(zs, gap=1.5):
    """Group sorted Z values separated by > gap yd into clusters and return cluster means."""
    zs = sorted(float(v) for v in zs)
    groups = []
    for z in zs:
        if not groups or z - groups[-1][-1] > gap:
            groups.append([z])
        else:
            groups[-1].append(z)
    return [sum(g) / len(g) for g in groups]


def pick_floor(gr, x, y, mode, z=None, search=2.0, comp=None, strict_roofed=False):
    """mode 'z' (nearest to z), 'sky' (open sky, else lowest), 'roofed' (lowest without open sky, else
    'sky'; when strict_roofed=True and z is None, refuses when 2+ distinct roofed floor clusters overlap at (x, y)).
    With comp=(labels, main) the floors of the main walkable area are preferred for 'sky' and 'roofed'
    (a roof or a closed-off room is never taken when a main-area floor is there).
    Returns (node, how) or (None, reason)."""
    cand, rd = ring_nodes(gr, x, y, search)
    if not cand:
        return None, "no_standable_floor_within_%.1f_yd" % search
    if comp is not None and mode != "z":
        lab, main = comp
        cm = [q for q in cand if lab[q] == main]
        if cm:
            cand = cm
    if mode == "z" and z is not None:
        k = min(cand, key=lambda q: abs(gr.fz[q] - z))
        how = "z:%.2f" % gr.fz[k]
    elif mode == "roofed":
        ro = [q for q in cand if not (gr.ff[q] & 2)]
        if ro:
            means = _cluster_means([gr.fz[q] for q in ro], gap=1.5)
            if strict_roofed and len(means) > 1:
                zs_txt = "_".join("%.1f" % m for m in means[:4])
                return None, "ambiguous_roofed_floors_" + zs_txt
            k = min(ro, key=lambda q: gr.fz[q])
            how = "lowest_roofed:%.2f" % gr.fz[k]
        else:
            sky = [q for q in cand if gr.ff[q] & 2]
            k = min(sky or cand, key=lambda q: gr.fz[q])
            how = "no_roofed_floor_sky:%.2f" % gr.fz[k]
    else:
        sky = [q for q in cand if gr.ff[q] & 2]
        if sky:
            k = min(sky, key=lambda q: gr.fz[q])
            how = "sky:%.2f" % gr.fz[k]
        else:
            k = min(cand, key=lambda q: gr.fz[q])
            how = "lowest_no_sky:%.2f" % gr.fz[k]
    if rd:
        how += ":off_%.1fyd" % rd
    return k, how


def npc_floor(gr, x, y):
    """floor for an NPC known only by map x, y: the only one, or the open-sky one, or the lowest"""
    cand, rd = ring_nodes(gr, x, y, 3.0)
    if not cand:
        return None, "npc_no_floor"
    zs = sorted(set(round(float(gr.fz[q]), 1) for q in cand))
    clusters = []
    for z in zs:
        if clusters and z - clusters[-1][-1] <= 1.0:
            clusters[-1].append(z)
        else:
            clusters.append([z])
    if len(clusters) == 1:
        k = min(cand, key=lambda q: gr.fz[q])
        return k, "npc_floor_only_one_from_menu_xy"
    sky = [q for q in cand if gr.ff[q] & 2]
    if sky:
        k = min(sky, key=lambda q: gr.fz[q])
        return k, "npc_floor_open_sky_of_%d_from_menu_xy" % len(clusters)
    k = min(cand, key=lambda q: gr.fz[q])
    return k, "npc_floor_lowest_of_%d_no_sky_from_menu_xy" % len(clusters)


# ---------------------------------------------------------------- npc

def find_npc(paths, npc_id, gr):
    """dict(wx, wy, wz, facing, name, notes) or (None, why)"""
    sid = str(npc_id)
    notes = []
    rows = [r for r in read_tsv(paths.creatures) if r.get("entry", "").strip() == sid]
    rows = [r for r in rows if fnum(r.get("x")) is not None and fnum(r.get("y")) is not None
            and fnum(r.get("z")) is not None]
    if rows:
        r = rows[0]
        if len(rows) > 1:
            notes.append("spawns_%d_used_guid_%s" % (len(rows), word(r.get("guid", "?"))))
        if r.get("movetype", "0").strip() not in ("", "0"):
            notes.append("moving_npc_movetype_%s_spawn_point_only" % word(r.get("movetype")))
        return dict(wx=fnum(r["x"]), wy=fnum(r["y"]), wz=fnum(r["z"]), facing=fnum(r.get("o")),
                    name=r.get("name", ""), notes=notes, src="classicdb"), None
    for r in read_tsv(paths.npcs):
        if r.get("npc_id", "").strip() != sid or r.get("map_id", "").strip() != "1453":
            continue
        mx, my = fnum(r.get("x")), fnum(r.get("y"))
        if mx is None or my is None:
            continue
        wx, wy = wm.map_to_world(mx, my)
        if gr is None:
            return dict(wx=wx, wy=wy, wz=None, facing=None, name=r.get("name_en", ""),
                        notes=["not_in_classicdb"], src="menu"), None
        k, how = npc_floor(gr, wx, wy)
        if k is None:
            return None, "npc_no_floor"
        notes.append("not_in_classicdb")
        notes.append(how)
        return dict(wx=wx, wy=wy, wz=float(gr.fz[k]), facing=None, name=r.get("name_en", ""),
                    notes=notes, src="menu"), None
    return None, "npc_unknown"


# ---------------------------------------------------------------- shapes

def parse_nogo(paths_or_rows):
    """nogo.tsv -> (closed shapes, ignored count). Shape: dict(kind, circle=(mx,my,r) | poly=[(mx,my)..])"""
    rows = read_tsv(paths_or_rows) if isinstance(paths_or_rows, str) else paths_or_rows
    shapes, ignored = [], 0
    for r in rows:
        kind = (r.get("kind") or "").strip()
        nums = [fnum(t) for t in (r.get("coords") or "").split()]
        if not nums or any(v is None for v in nums):
            continue
        if kind.startswith("noexplore") or kind in IGNORED_KINDS:
            ignored += 1
            continue
        if kind not in CLOSED_KINDS:
            ignored += 1
            continue
        if len(nums) == 3 and kind in ("circle", "field", "avoid", "wcircle"):
            shapes.append(dict(kind=kind, circle=(nums[0], nums[1], nums[2])))
        elif len(nums) >= 6 and len(nums) % 2 == 0 and kind in ("poly", "avoid", "wpoly"):
            shapes.append(dict(kind=kind, poly=list(zip(nums[0::2], nums[1::2]))))
        else:
            ignored += 1
    return shapes, ignored


def _in_poly(px, py, poly):
    """vectorised ray casting; px, py arrays (map percent)"""
    inside = np.zeros(np.shape(px), bool)
    n = len(poly)
    for a in range(n):
        x1, y1 = poly[a]
        x2, y2 = poly[(a + 1) % n]
        cond = (y1 > py) != (y2 > py)
        with np.errstate(divide="ignore", invalid="ignore"):
            xin = (x2 - x1) * (py - y1) / (y2 - y1 + 1e-300) + x1
        inside ^= cond & (px < xin)
    return inside


def shape_contains(sh, wx, wy):
    if "circle" in sh:
        mx, my, r = sh["circle"]
        cx, cy = wm.map_to_world(mx, my)
        return math.hypot(wx - cx, wy - cy) <= r
    mx, my = wm.world_to_map(wx, wy)
    return bool(_in_poly(np.array([mx]), np.array([my]), sh["poly"])[0])


def read_blocks(path):
    out = []
    for r in read_tsv(path):
        mx, my, rad = fnum(r.get("mapx")), fnum(r.get("mapy")), fnum(r.get("radius_yd"))
        if mx is None or my is None or rad is None or rad <= 0:
            continue
        out.append(dict(mx=mx, my=my, z=fnum(r.get("z")), r=rad, why=r.get("why", ""), t=r.get("t", "")))
    return out


# ---------------------------------------------------------------- closing cells

def _cells_in_box(gr, wx0, wx1, wy0, wy1):
    i0, j0 = gr.cell_of(wx0, wy0)
    i1, j1 = gr.cell_of(wx1, wy1)
    i0, i1 = max(0, i0), min(gr.nci - 1, i1)
    j0, j1 = max(0, j0), min(gr.ncj - 1, j1)
    if i0 > i1 or j0 > j1:
        return None
    I, J = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), indexing="ij")
    I = I.ravel()
    J = J.ravel()
    cx = gr.x0 + (I + 0.5) * gr.c
    cy = gr.y0 + (J + 0.5) * gr.c
    return I, J, cx, cy


def _floors_of_cells(gr, cells):
    a = gr.cs[cells]
    b = gr.cs[cells + 1]
    cnt = b - a
    tot = int(cnt.sum())
    if tot == 0:
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    owner = np.repeat(np.arange(len(cells)), cnt)
    off = np.arange(tot) - np.repeat(np.cumsum(cnt) - cnt, cnt)
    return a[owner] + off, owner


class Closer(object):
    """a copy of ff (bit 0 cleared = closed) and of clr (lowered next to closed floors)"""

    def __init__(self, gr):
        self.gr = gr
        self.ff = gr.ff.copy()
        self.clr = gr.clr.copy()
        self.closed = 0

    def _lower_clr(self, nodes, dist):
        """dist = yards beyond the closed edge"""
        if len(nodes) == 0:
            return
        k = np.clip(np.floor(dist / self.gr.c), 0, 3).astype(np.uint8)
        self.clr[nodes] = np.minimum(self.clr[nodes], k)

    def close_disc(self, wx, wy, r, zmode="all", z=None):
        gr = self.gr
        m = r + 3 * gr.c
        box = _cells_in_box(gr, wx - m, wx + m, wy - m, wy + m)
        if box is None:
            return 0
        I, J, cx, cy = box
        d = np.hypot(cx - wx, cy - wy)
        sel = d <= m
        cells = (I * gr.ncj + J)[sel]
        d = d[sel]
        nodes, owner = _floors_of_cells(gr, cells)
        if len(nodes) == 0:
            return 0
        dn = d[owner]
        zn = gr.fz[nodes]
        if zmode == "z":
            zok = np.abs(zn - z) <= BLOCK_Z_TOL
        elif zmode == "ref":
            # per cell: the lowest standable open-sky floor and the lowest standable floor
            st = (gr.ff[nodes] & 1) > 0
            sky = st & ((gr.ff[nodes] & 2) > 0)
            big = 1e9
            lowest = np.full(len(cells), big)
            skyz = np.full(len(cells), big)
            np.minimum.at(lowest, owner[st], zn[st])
            np.minimum.at(skyz, owner[sky], zn[sky])
            zok = (np.abs(zn - lowest[owner]) <= BLOCK_REF_TOL) | (np.abs(zn - skyz[owner]) <= BLOCK_REF_TOL)
        else:
            zok = np.ones(len(nodes), bool)
        inner = (dn <= r) & zok
        ring = (dn > r) & zok
        nc = int(((self.ff[nodes[inner]] & 1) > 0).sum())
        self.ff[nodes[inner]] &= np.uint8(0xFE)
        self._lower_clr(nodes[ring], dn[ring] - r)
        self.closed += nc
        return nc

    def close_poly(self, poly):
        gr = self.gr
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        # map percent box -> world box (map x grows with -world y, map y with -world x)
        wxa, wya = wm.map_to_world(max(xs), max(ys))
        wxb, wyb = wm.map_to_world(min(xs), min(ys))
        box = _cells_in_box(gr, min(wxa, wxb), max(wxa, wxb), min(wya, wyb), max(wya, wyb))
        if box is None:
            return 0
        I, J, cx, cy = box
        mx, my = wm.world_to_map(cx, cy)
        sel = _in_poly(mx, my, poly)
        cells = (I * gr.ncj + J)[sel]
        nodes, owner = _floors_of_cells(gr, cells)
        nc = int(((self.ff[nodes] & 1) > 0).sum())
        self.ff[nodes] &= np.uint8(0xFE)
        self.closed += nc
        return nc

    def grid(self):
        g = copy.copy(self.gr)
        g.ff = self.ff
        g.clr = self.clr
        return g


def apply_closures(gr, shapes, blocks, goal_xy, start_xy=None, goal_z=None):
    """close keep-away shapes and learned blocks; returns (proxy grid, warn list, note list, closer)"""
    cl = Closer(gr)
    warn, notes = [], []
    gx, gy = goal_xy
    nshape = 0
    for sh in shapes:
        if shape_contains(sh, gx, gy):
            warn.append("goal_in_keepaway_%s" % sh["kind"])
            continue
        if start_xy is not None and shape_contains(sh, start_xy[0], start_xy[1]):
            warn.append("start_in_keepaway_%s" % sh["kind"])
            continue
        if "circle" in sh:
            mx, my, r = sh["circle"]
            cx, cy = wm.map_to_world(mx, my)
            cl.close_disc(cx, cy, r, "all")
        else:
            cl.close_poly(sh["poly"])
        nshape += 1
    nblk = 0
    for b in blocks:
        bx, by = wm.map_to_world(b["mx"], b["my"])
        if start_xy is not None and math.hypot(start_xy[0] - bx, start_xy[1] - by) <= b["r"]:
            warn.append("start_in_learned_block")
            continue
        # (review 2026-11-26) a learned block next to the NPC would close the floors to talk from (goal radius
        # about 3 yd) for every later plan to this NPC: it stays open near the goal
        if math.hypot(gx - bx, gy - by) <= b["r"] + GOAL_KEEP_YD and (
                b["z"] is None or goal_z is None or abs(b["z"] - goal_z) <= GOAL_KEEP_DZ):
            warn.append("goal_near_learned_block")
            continue
        if b["z"] is not None:
            cl.close_disc(bx, by, b["r"], "z", b["z"])
        else:
            cl.close_disc(bx, by, b["r"], "ref")
        nblk += 1
    notes.append("closed_shapes_%d_blocks_%d_floors_%d" % (nshape, nblk, cl.closed))
    return cl.grid(), warn, notes, cl


# ---------------------------------------------------------------- candidates

def known_points(paths):
    """[(mx, my, src)] the walking program is known to reach"""
    pts = []
    for r in read_tsv(paths.hand_routes):
        nid = r.get("npc_id", "").strip()
        x, y = fnum(r.get("start_x")), fnum(r.get("start_y"))
        if nid and x is not None and y is not None:
            pts.append((x, y, "hand:%s" % word(nid)))
    prog = set()
    for r in read_tsv(paths.menu_runs):
        if r.get("action", "") == "visit" and r.get("verdict", "") in REACHED_VERDICTS:
            prog.add(r.get("npc_id", "").strip())
    for r in read_tsv(paths.targets):
        nid = r.get("npc_id", "").strip()
        if r.get("state", "").strip() not in REACHED_STATES or nid not in prog:
            continue
        s = r.get("stand", "").strip().split(",")
        if len(s) == 2 and fnum(s[0]) is not None and fnum(s[1]) is not None:
            pts.append((fnum(s[0]), fnum(s[1]), "stand:%s" % word(nid)))
    # same place twice: keep the first
    seen, out = set(), []
    for x, y, src in pts:
        key = (round(x, 3), round(y, 3))
        if key in seen:
            continue
        seen.add(key)
        out.append((x, y, src))
    return out


def _clusters(zs, gap=1.0):
    zs = sorted(zs)
    n = 0
    last = None
    for z in zs:
        if last is None or z - last > gap:
            n += 1
        last = z
    return n


def cand_floor(gr, wx, wy, comp):
    """start floor of a known point: the open-sky floor of the main walkable area; when no main-area
    floor there has open sky (common in the streets: some collision geometry overhead clears the flag),
    the only main-area floor. Several main-area floors without open sky -> skipped ('ambig')."""
    lab, main = comp
    cand, rd = ring_nodes(gr, wx, wy, 2.0)
    if not cand:
        return None, "offgrid"
    cm = [q for q in cand if lab[q] == main]
    if not cm:
        return None, "offmain"
    sky = [q for q in cm if gr.ff[q] & 2]
    if sky and _clusters([gr.fz[q] for q in sky]) == 1:
        return min(sky, key=lambda q: gr.fz[q]), ""
    if _clusters([gr.fz[q] for q in cm]) == 1:
        return min(cm, key=lambda q: gr.fz[q]), ""
    return None, "ambig"


def choose_start(gr, proxy, cands_world, gx, gy, gz, facing, comp, shapes, maxyd=MAX_CAND_YD, goals=None):
    """cands_world: [(wx, wy, src)]. goals: (nodes, extra) of the stand rule (round 2), default the old
    walkmesh.goal_nodes. Returns (node, src, info) or (None, why, info)."""
    lab, main = comp
    info = dict(n=len(cands_world), far=0, offgrid=0, ambig=0, offmain=0, keepaway=0, used=0)
    nodes, srcs = [], []
    for wx, wy, src in cands_world:
        if math.hypot(wx - gx, wy - gy) > maxyd:
            info["far"] += 1
            continue
        if any(shape_contains(sh, wx, wy) and not shape_contains(sh, gx, gy) for sh in shapes):
            info["keepaway"] += 1
            continue
        k, why = cand_floor(gr, wx, wy, comp)
        if k is None:
            info[why] += 1
            continue
        if not (proxy.ff[k] & 1):
            info["keepaway"] += 1
            continue
        nodes.append(k)
        srcs.append(src)
    info["used"] = len(nodes)
    if not nodes:
        return None, "no_known_start", info
    gn, ge = goals if goals is not None else wm.goal_nodes(proxy, gx, gy, gz, facing)
    if len(gn) == 0:
        return None, "goal_no_floor", info
    # the reverse search starts on the best goal floor that belongs to the main walkable area (a goal floor
    # on the NPC's own platform or behind a counter can be an island the forward search never needs)
    inmain = np.array([lab[int(q)] == main for q in gn], bool)
    if not inmain.any():
        return None, "goal_off_main_area", info
    ge2 = np.where(inmain, ge, np.inf)
    g0 = int(gn[int(np.argmin(ge2))])
    path, expanded, cost = wm._astar(proxy.cs, proxy.fz, proxy.ff, proxy.mask, proxy.clr, proxy.fcell,
                                     proxy.ncj, proxy.x0, proxy.y0, proxy.c, wm.P_STEP, proxy.pen, g0,
                                     np.array(nodes, np.int64), np.zeros(len(nodes)), gx, gy, 1e12)
    info["goal_floor"] = g0
    info["expanded"] = int(expanded)
    if len(path) == 0:
        return None, "no_known_start_connected", info
    end = int(path[-1])
    i = nodes.index(end)
    info["rev_cost"] = float(cost)
    return end, srcs[i], info


# ---------------------------------------------------------------- plan

def fmt_xy(mx, my):
    return "%.4f,%.4f" % (mx, my)


def plan_core(gr, npc_id, goal, out, start=None, cands=None, shapes=(), blocks=(), comp=None,
              maxyd=MAX_CAND_YD, grid_name="-", extra_notes=(), pace="new", stand_rule="new", coll=None,
              _gate_try=0, both_ways=True):
    """goal: dict(wx, wy, wz, facing, notes). start: None (choose) or dict(wx, wy, mode, z).
    cands: [(wx, wy, src)] for the chosen start. pace: 'new' | 'old' (pace.py). stand_rule: 'new' | 'old'
    (stand.py). Returns (line, info dict).
    (rule1_planners2) with GATE on, the written route is checked by plangate in both directions; a failing route is
    planned again with plangate's discs added to the blocks (at most plangate.TRIES times); one that still fails
    gives ok=0 why=gate_<why> (PLAN_GATE=warn: ok=1) and the route file stays at out. The fields gate= gate_tries=
    gate_why= gate_at= gate_file= gate_ms= come last when the gate ran."""
    notes = list(extra_notes) + list(goal.get("notes", []))
    gx, gy, gz, facing = goal["wx"], goal["wy"], goal["wz"], goal.get("facing")
    sxy = (start["wx"], start["wy"]) if start else None
    proxy, warn, cnotes, _ = apply_closures(gr, shapes, blocks, (gx, gy), sxy, gz)
    notes += cnotes
    kind = [None]

    def fail(why):
        line = "MESHPLAN npc=%s ok=0 why=%s grid=%s warn=%s note=%s" % (
            npc_id, word(why), word(grid_name), word(",".join(warn)) if warn else "-",
            word(",".join(notes)) if notes else "-")
        if kind[0]:
            line += " stand_kind=%s" % kind[0]
        return line, dict(ok=0, why=why, warn=warn, notes=notes, stand_kind=kind[0])

    if comp is None:
        comp = main_component(gr)
    st = None
    scomp = comp
    if start is not None:
        mode = start.get("mode", "sky")
        st, how = pick_floor(
            proxy, start["wx"], start["wy"], mode, start.get("z"), comp=comp,
            strict_roofed=(mode == "roofed" and start.get("z") is None),
        )
        if st is None:
            return fail("start_" + how)
        start_kind, start_src = "given", "given"
        # (round 2) with a given start the walkable area is the start floor's own (the docks are not linked to
        # the street network: a start there must stand by an NPC on the docks)
        if comp[0][st] != comp[1]:
            scomp = (comp[0], int(comp[0][st]))
            notes.append("start_area_not_main_%d_floors" % int((comp[0] == comp[0][st]).sum()))
    # (round 2) where to stand: one goal set for the start choice and the route
    gn, ge, skind, sinfo = standmod.stand_goals(proxy, scomp, gx, gy, gz, facing, coll=coll, rule=stand_rule)
    kind[0] = skind
    snote = "stand_feet_%d_cands_%d_a_%d_b_%d_of_%d" % (sinfo["feet"], sinfo["cands"], sinfo["a"],
                                                         sinfo["b"], sinfo["b_tested"])
    notes.append(snote)
    if stand_rule == "old":
        notes.append("stand_rule_old_requested")
    if skind == "old_rule":
        warn.append("stand_old_rule")
    if pace == "old":
        notes.append("pace_old_requested")
    if start is None:
        st, src, cinfo = choose_start(gr, proxy, cands or [], gx, gy, gz, facing, comp, shapes, maxyd,
                                      goals=(gn, ge))
        notes.append("cands_%d_used_%d_far_%d_offmain_%d_ambig_%d_keepaway_%d" % (
            cinfo["n"], cinfo["used"], cinfo["far"], cinfo["offmain"], cinfo["ambig"], cinfo["keepaway"]))
        if st is None:
            return fail(src)
        how = "%s:%.2f" % ("sky" if proxy.ff[st] & 2 else "only_main", proxy.fz[st])
        start_kind, start_src = "known_point", src
    if stand_rule == "old":
        S, e = wm.find_route(proxy, st, gx, gy, gz, facing)
    else:
        S, e = standmod.find_route_goals(proxy, st, gn, ge, gx, gy)
    if S is None:
        return fail("goal_no_floor" if "no standable floor" in e else "noroute")
    smx, smy = wm.world_to_map(*proxy.center(st))
    if start is not None:
        smx, smy = wm.world_to_map(start["wx"], start["wy"])
    else:
        # the known point itself (the walking program's go target), not the cell centre
        for wx, wy, src in cands:
            if src == start_src:
                smx, smy = wm.world_to_map(wx, wy)
                break
    comments = ["meshnav plan npc %s (%s) start %s %s (%s)" % (npc_id, goal.get("name", ""), start_kind,
                                                              fmt_xy(smx, smy), start_src),
                "start floor: %s" % how, "grid: %s" % grid_name,
                "warn: %s" % (",".join(warn) or "-"), "note: %s" % (",".join(notes) or "-")]
    comments.append("stand: %s (%s)" % (skind, snote))
    summ, pts, pinfo = pacemod.write_route_paced(proxy, S, out, comments, mode=pace, npc_route=True, coll=coll)
    # first point = the start position itself (where the character stands / the go target)
    _fix_first_point(out, smx, smy)
    d2, ind, slope, steep, doors, neardoor = wm.analyse(proxy, S)
    length, up, down, floors, dl = wm.route_summary(proxy, S, d2, ind, steep, doors)
    lx, ly = wm.world_to_map(S["x"][pts[-1]], S["y"][pts[-1]])
    nmx, nmy = wm.world_to_map(gx, gy)
    notes.append("pace_" + (pacemod.counts_word(pinfo) or "-"))
    line = ("MESHPLAN npc=%s ok=1 start=%s start_kind=%s len_yd=%.1f up=%.1f down=%.1f doors=%d route=%s "
            "npc_xy=%s npc_z=%.2f stand=%s grid=%s start_floor=%s start_src=%s floors=%d points=%d warn=%s note=%s"
            " run_yd=%.1f walk_yd=%.1f stand_kind=%s"
            % (npc_id, fmt_xy(smx, smy), start_kind, length, up, down, len(dl), out.replace("\\", "/"),
               fmt_xy(nmx, nmy), gz, fmt_xy(lx, ly), word(grid_name), word(how), word(start_src), floors,
               len(pts), word(",".join(warn)) if warn else "-", word(",".join(notes)) if notes else "-",
               pinfo["run_yd"], pinfo["walk_yd"], skind))
    info = dict(ok=1, S=S, pts=pts, start_node=st, warn=warn, notes=notes, length=length,
                up=up, down=down, doors=len(dl), start=(smx, smy), stand=(lx, ly), summary=summ,
                stand_kind=skind, stand_z=float(S["z"][pts[-1]]), run_yd=pinfo["run_yd"],
                walk_yd=pinfo["walk_yd"], pace_counts=pinfo["counts"])
    if not GATE or plangate.mode() == "off":
        return line, info
    # (rule1_planners2) the safety gate: no 3.5 yd blind run into water / a 3+ yd fall within +-15 deg
    if not both_ways and "gate_one_way" not in notes:
        notes.append("gate_one_way")
    gres = plangate.check([(out, bool(both_ways))])
    gres.tries = _gate_try
    if gres.state == "fail" and gres.blocks and _gate_try < plangate.TRIES:
        more = plangate.learned_blocks(gres, _gate_try)
        l2, i2 = plan_core(gr, npc_id, goal, out, start=start, cands=cands, shapes=shapes,
                           blocks=list(blocks) + more, comp=comp, maxyd=maxyd, grid_name=grid_name,
                           extra_notes=list(extra_notes) + ["gate_try%d_discs_%d" % (_gate_try + 1, len(more))],
                           pace=pace, stand_rule=stand_rule, coll=coll, _gate_try=_gate_try + 1,
                           both_ways=both_ways)
        if i2.get("gate") is not None:
            return l2, i2
        # the re-plan found no route (its discs closed the way): the file at out is still this plan
        notes.append("gate_replan%d_%s" % (_gate_try + 1, word(i2.get("why", "-"))))
    info["gate"] = gres
    if gres.refuse():
        why = "gate_" + word(gres.why)
        line = "MESHPLAN npc=%s ok=0 why=%s grid=%s warn=%s note=%s stand_kind=%s" % (
            npc_id, why, word(grid_name), word(",".join(warn)) if warn else "-",
            word(",".join(notes)) if notes else "-", skind)
        info.update(ok=0, why=why)
    return line + gres.fields(), info


def _fix_first_point(path, mx, my):
    """replace the first 'p' line's coordinates by the exact start (the cell centre can be 0.3 yd off)"""
    with open(path, encoding="ascii") as f:
        lines = f.read().split("\n")
    for i, ln in enumerate(lines):
        if ln.startswith("p "):
            a = ln.split()
            lines[i] = "p %.4f %.4f %s" % (mx, my, " ".join(a[3:]))
            break
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(lines))


# ---------------------------------------------------------------- cli

def load_grid(given):
    p = grid_path(given)
    if not os.path.exists(p):
        raise SystemExit("meshnav: grid not found: %s" % p)
    err("grid %s (%s)" % (os.path.basename(p), "with doodads" if os.path.basename(p) == "walkgrid_dd.npz"
                          else "without doodads: walkgrid_dd.npz not found" if not given else "given"))
    return wm.Grid.load(p), os.path.basename(p)


def avoid_shapes_at(shapes, wx, wy):
    """(avoid_named) The nogo.tsv avoid shapes (keep-away areas, section 12.3) that hold the world point wx, wy."""
    return [sh for sh in shapes if sh["kind"] == "avoid" and shape_contains(sh, wx, wy)]


def named_entry_refusal(a, goal, shapes):
    """(avoid_named, 2026-11-28; the account owner's decision of 15:05: a walk enters the keep-away area round Dashel
    Stonefist only when the owner picks him by name in the menu) '' when plan may go on, else the why word:
      - named_entry_other_npc: --named-entry names another NPC than --npc (usage);
      - named_entry_not_in_avoid: --named-entry given, but the NPC's position lies in no avoid shape;
      - goal_in_keepaway_avoid: no --named-entry and the NPC's position lies inside an avoid shape. Before this
        round apply_closures left a shape holding the goal open (warn goal_in_keepaway_avoid) for every kind; for the
        kind avoid that let a plan walk into the keep-away area (today only Dashel Stonefist 4961's), contrary to
        NAV2_SPEC section 12.3. The other kinds (circle, poly, field, wcircle, wpoly) holding the goal stay open as
        before. With --named-entry <npc> the avoid shape holding his position is left open by apply_closures exactly
        as before; every other shape is closed as before (a start inside one is left open as before)."""
    ne = getattr(a, "named_entry", None)
    inside = avoid_shapes_at(shapes, goal["wx"], goal["wy"])
    if ne is not None:
        if int(ne) != int(a.npc):
            return "named_entry_other_npc"
        if not inside:
            return "named_entry_not_in_avoid"
        return ""
    if inside:
        return "goal_in_keepaway_avoid"
    return ""


def cmd_plan(a):
    set_low_priority()
    paths = Paths(a.wowhelper, a.learned)
    gr, gname = load_grid(a.grid)
    goal, why = find_npc(paths, a.npc, gr)
    if goal is None:
        print("MESHPLAN npc=%s ok=0 why=%s grid=%s warn=- note=-" % (a.npc, why, gname))
        return 2
    shapes, ign = parse_nogo(paths.nogo)
    blocks = read_blocks(paths.learned)
    extra = ["nogo_closed_%d_ignored_%d" % (len(shapes), ign)]
    nref = named_entry_refusal(a, goal, shapes)
    if nref:
        # (avoid_named, 2026-11-28) a goal inside a keep-away area (nogo.tsv avoid) is planned only with --named-entry
        # <that npc> (the account owner picked him by name in the menu); nothing else changes
        print("MESHPLAN npc=%s ok=0 why=%s grid=%s warn=- note=-" % (a.npc, nref, gname))
        return 2 if nref != "named_entry_other_npc" else 9
    if getattr(a, "named_entry", None) is not None:
        extra.append("named_entry_%d" % a.npc)
    start = None
    cands = None
    if a.from_map:
        wx, wy = wm.map_to_world(a.from_map[0], a.from_map[1])
        if a.z is not None:
            start = dict(wx=wx, wy=wy, mode="z", z=a.z)
        elif a.indoors == 1:
            start = dict(wx=wx, wy=wy, mode="roofed")
        else:
            start = dict(wx=wx, wy=wy, mode="sky")
    else:
        cands = [wm.map_to_world(x, y) + (src,) for x, y, src in known_points(paths)]
    out = a.out
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    line, info = plan_core(gr, a.npc, goal, out, start=start, cands=cands, shapes=shapes, blocks=blocks,
                           maxyd=a.max_yd, grid_name=gname, extra_notes=extra, pace=a.pace, stand_rule=a.stand,
                           both_ways=not getattr(a, "one_way", False))
    print(line)
    if info["ok"]:
        err(info["summary"])
    return 0 if info["ok"] else 2


def cmd_block(a):
    paths = Paths(a.wowhelper, a.learned)
    if not (0.1 <= a.radius <= 10.0):
        print("MESHBLOCK ok=0 why=radius_out_of_range")
        return 9
    if not (-10 <= a.at[0] <= 110 and -10 <= a.at[1] <= 110):
        print("MESHBLOCK ok=0 why=position_out_of_range")
        return 9
    p = paths.learned
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    new = not os.path.exists(p) or os.path.getsize(p) == 0
    t = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    row = [t, "%.4f" % a.at[0], "%.4f" % a.at[1], "" if a.z is None else "%.2f" % a.z,
           "%.2f" % a.radius, word(a.why)]
    with open(p, "a", encoding="ascii", newline="\n") as f:
        if new:
            f.write("\t".join(LEARNED_COLS) + "\n")
        f.write("\t".join(row) + "\n")
    n = len(read_blocks(p))
    print("MESHBLOCK ok=1 at=%s z=%s radius=%.2f why=%s rows=%d file=%s"
          % (fmt_xy(a.at[0], a.at[1]), row[3] or "-", a.radius, row[5], n, p.replace("\\", "/")))
    return 0


def cmd_unblock(a):
    """(review 2026-11-26) remove the learned rows whose why word is exactly a.why (meshgo.sh withdraws the block
    it has just written when the replan after it finds no route: that block may have closed the only door)."""
    paths = Paths(a.wowhelper, a.learned)
    p = paths.learned
    want = word(a.why)
    if not os.path.exists(p):
        print("MESHUNBLOCK ok=0 why=no_file file=%s" % p.replace("\\", "/"))
        return 2
    with open(p, encoding="ascii", errors="replace", newline="") as f:
        lines = f.read().split("\n")
    keep, removed = [], 0
    for i, ln in enumerate(lines):
        cells = ln.split("\t")
        if i > 0 and len(cells) >= 6 and cells[5].strip() == want:
            removed += 1
            continue
        keep.append(ln)
    if removed == 0:
        print("MESHUNBLOCK ok=0 why=not_found want=%s file=%s" % (want, p.replace("\\", "/")))
        return 2
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(keep))
    os.replace(tmp, p)
    print("MESHUNBLOCK ok=1 removed=%d rows=%d file=%s" % (removed, len(read_blocks(p)), p.replace("\\", "/")))
    return 0


def cmd_blocks(a):
    paths = Paths(a.wowhelper, a.learned)
    bl = read_blocks(paths.learned)
    print("MESHBLOCKS n=%d file=%s" % (len(bl), paths.learned.replace("\\", "/")))
    for i, b in enumerate(bl):
        print("block %d t=%s at=%s z=%s radius=%.2f why=%s" % (
            i + 1, word(b["t"]), fmt_xy(b["mx"], b["my"]), "-" if b["z"] is None else "%.2f" % b["z"],
            b["r"], word(b["why"])))
    return 0


def cmd_loop(a, rest):
    try:
        import meshnav_loop  # provided by the seek part, if present
    except ImportError:
        print("MESHLOOP npc=%s ok=0 why=not_implemented" % a.npc)
        err("'loop' belongs to the seek part (patrollers); put it in code/meshnav_loop.py as main(argv)")
        return 2
    return meshnav_loop.main(rest)


def cmd_smoke(a):
    set_low_priority()
    paths = Paths(a.wowhelper, a.learned)
    gr, gname = load_grid(a.grid)
    outdir = a.outdir or os.path.join(MESH3D, "scratch_runner", "smoke")
    os.makedirs(outdir, exist_ok=True)
    shapes, ign = parse_nogo(paths.nogo)
    blocks = read_blocks(paths.learned)
    cands = [wm.map_to_world(x, y) + (src,) for x, y, src in known_points(paths)]
    t0 = time.time()
    comp = main_component(gr)
    err("main component: label %d, %d floors, %.1f s; %d known points"
        % (comp[1], int((comp[0] == comp[1]).sum()), time.time() - t0, len(cands)))
    rc = 0
    for nid in (a.npcs or SMOKE_NPCS):
        t1 = time.time()
        goal, why = find_npc(paths, nid, gr)
        if goal is None:
            print("MESHPLAN npc=%s ok=0 why=%s grid=%s warn=- note=-" % (nid, why, gname))
            rc = 2
            continue
        out = os.path.join(outdir, "route_%s_mesh.txt" % nid)
        line, info = plan_core(gr, nid, goal, out, cands=cands, shapes=shapes, blocks=blocks, comp=comp,
                               grid_name=gname, extra_notes=["nogo_closed_%d_ignored_%d" % (len(shapes), ign)],
                               pace=a.pace, stand_rule=a.stand)
        print(line)
        err("npc %s: %.1f s" % (nid, time.time() - t1))
        if not info["ok"]:
            rc = 2
    return rc


# ---------------------------------------------------------------- selftest

def selftest():
    import tempfile
    global GATE
    GATE = False          # (rule1_planners2) the synthetic scenes lie outside Stormwind, the gate's world
    V, T, Gr, gin, gnames, walls = wm.build_scene()
    grid = wm.build_grid(V, T, Gr, gin, gnames, bbox=(-30, 30, -30, 30), cell=0.4, tile=64, quiet=True)
    gr = wm.Grid(grid)
    tmp = os.path.join(MESH3D, "scratch_runner", "selftest")
    os.makedirs(tmp, exist_ok=True)
    fails = []

    def check(cond, msg):
        print(("  PASS " if cond else "  FAIL ") + msg)
        if not cond:
            fails.append(msg)

    def mp(wx, wy):
        return wm.world_to_map(wx, wy)

    goal = dict(wx=4.5, wy=5.0, wz=3.7, facing=None, notes=[], name="upstairs")
    comp = main_component(gr)
    rx = re.compile(r"^MESHPLAN npc=(\d+) ok=1 start=(-?[\d.]+),(-?[\d.]+) start_kind=(given|known_point) "
                    r"len_yd=([\d.]+) up=([\d.]+) down=([\d.]+) doors=(\d+) route=(\S+) npc_xy=(-?[\d.]+),"
                    r"(-?[\d.]+) npc_z=(-?[\d.]+) stand=(-?[\d.]+),(-?[\d.]+)( |$)")
    rx0 = re.compile(r"^MESHPLAN npc=(\d+) ok=0 why=([A-Za-z0-9_:.,+/-]+)( |$)")

    # 1 plan line format, given start
    out = os.path.join(tmp, "t1.txt")
    line, info = plan_core(gr, 1, goal, out, start=dict(wx=-10, wy=-10, mode="sky"), comp=comp, grid_name="syn")
    print("  " + line)
    m = rx.match(line)
    check(m is not None, "plan line matches the contract format")
    if m:
        check(m.group(4) == "given" and int(m.group(8)) == 1 and float(m.group(6)) > 3.0,
              "given start: doors=1, up > 3 yd (%s, %s)" % (m.group(8), m.group(6)))
        sx, sy = mp(-10, -10)
        check(abs(float(m.group(2)) - sx) < 1e-3 and abs(float(m.group(3)) - sy) < 1e-3,
              "start= is the given point")
    with open(out) as f:
        txt = f.read()
    check(txt.count("\np ") >= 3 and "stop" in txt.split("\n")[-2] and "map 1453" in txt,
          "route file written in the walker format")
    plain_x, plain_y, plain_z = info["S"]["x"].copy(), info["S"]["y"].copy(), info["S"]["z"].copy()

    # 2 start choice
    cands = [(-10.0, -10.0, "a"), (-3.0, 5.0, "b"), (6.0, 5.0, "roof"), (25.0, 25.0, "d")]
    line, info = plan_core(gr, 2, goal, os.path.join(tmp, "t2.txt"), cands=cands, comp=comp, grid_name="syn")
    print("  " + line)
    check(info["ok"] == 1 and "start_src=b " in line and "start_kind=known_point" in line,
          "chosen start: the point just outside the door (b)")
    line, info = plan_core(gr, 2, goal, os.path.join(tmp, "t2b.txt"),
                           cands=[c for c in cands if c[2] != "b"], comp=comp, grid_name="syn")
    check(info["ok"] == 1 and "start_src=a " in line and ("offmain_1" in line or "ambig_1" in line),
          "without b: a (shorter route than d); the point over the house (roof / two floors) is not used")
    line, info = plan_core(gr, 2, goal, os.path.join(tmp, "t2c.txt"), cands=cands, comp=comp, maxyd=8.0,
                           grid_name="syn")
    check(info["ok"] == 1 and "start_src=b " in line, "250 yd rule (here 8 yd): b kept")
    line, info = plan_core(gr, 2, goal, os.path.join(tmp, "t2d.txt"), cands=cands, comp=comp, maxyd=5.0,
                           grid_name="syn")
    print("  " + line)
    check(rx0.match(line) is not None and "why=no_known_start" in line, "no candidate in range -> ok=0")

    # 3 learned blocks
    door = dict(mx=mp(0.2, 5.0)[0], my=mp(0.2, 5.0)[1], z=0.2, r=1.5, why="t")
    line, info = plan_core(gr, 3, goal, os.path.join(tmp, "t3a.txt"), start=dict(wx=-10, wy=-10, mode="sky"),
                           blocks=[door], comp=comp, grid_name="syn")
    print("  " + line)
    check(info["ok"] == 0 and "why=noroute" in line, "block over the only door (z 0.2) -> noroute")
    door2 = dict(door, z=3.7)
    line, info = plan_core(gr, 3, goal, os.path.join(tmp, "t3b.txt"), start=dict(wx=-10, wy=-10, mode="sky"),
                           blocks=[door2], comp=comp, grid_name="syn")
    check(info["ok"] == 1, "the same block on the upper floor (z 3.7) leaves the door open")
    # (review) a learned block on the NPC's own floor right at the NPC is not applied (warn word)
    atg = dict(mx=mp(4.5, 5.0)[0], my=mp(4.5, 5.0)[1], z=3.7, r=0.8, why="t")
    line, info = plan_core(gr, 3, goal, os.path.join(tmp, "t3g.txt"), start=dict(wx=-10, wy=-10, mode="sky"),
                           blocks=[atg], comp=comp, grid_name="syn")
    check(info["ok"] == 1 and "goal_near_learned_block" in line, "a learned block at the goal stays open (warn)")
    # a point on the plain route, outdoors, half way
    k = int(np.argmin(np.abs(plain_x - (-5.0)) + np.abs(plain_y - plain_y[np.argmin(np.abs(plain_x + 5))])))
    bx, by = float(plain_x[k]), float(plain_y[k])
    for zz, nm in ((None, "no z"), (0.0, "z 0")):
        b = dict(mx=mp(bx, by)[0], my=mp(bx, by)[1], z=zz, r=0.8, why="t")
        line, info = plan_core(gr, 3, goal, os.path.join(tmp, "t3c.txt"),
                               start=dict(wx=-10, wy=-10, mode="sky"), blocks=[b], comp=comp, grid_name="syn")
        if info["ok"]:
            S = info["S"]
            dmin = float(np.min(np.hypot(S["x"] - bx, S["y"] - by)))
            check(dmin > 0.8 - 0.2, "block (%s) at %.1f,%.1f r 0.8 on the route: new route keeps %.2f yd off"
                  % (nm, bx, by, dmin))
        else:
            check(False, "block (%s): no route" % nm)
    # start inside a block is not closed
    b = dict(mx=mp(-10, -10)[0], my=mp(-10, -10)[1], z=None, r=1.0, why="t")
    line, info = plan_core(gr, 3, goal, os.path.join(tmp, "t3d.txt"), start=dict(wx=-10, wy=-10, mode="sky"),
                           blocks=[b], comp=comp, grid_name="syn")
    check(info["ok"] == 1 and "start_in_learned_block" in line, "a block over the start stays open (warn)")

    # 4 keep-away
    cmx, cmy = mp(bx, by)
    rows = [dict(kind="circle", coords="%.6f %.6f 2.0" % (cmx, cmy)),
            dict(kind="nostep", coords="%.6f %.6f 30" % mp(0, 0)),
            dict(kind="levels", coords="%.6f %.6f 30" % mp(0, 0)),
            dict(kind="noexplore", coords="%.6f %.6f 30" % mp(0, 0))]
    shapes, ign = parse_nogo(rows)
    check(len(shapes) == 1 and ign == 3, "nogo: circle closed, nostep / levels / noexplore ignored")
    line, info = plan_core(gr, 4, goal, os.path.join(tmp, "t4a.txt"), start=dict(wx=-10, wy=-10, mode="sky"),
                           shapes=shapes, comp=comp, grid_name="syn")
    if info["ok"]:
        dmin = float(np.min(np.hypot(info["S"]["x"] - bx, info["S"]["y"] - by)))
        check(dmin > 2.0 - 0.3, "keep-away circle r 2 on the route: new route keeps %.2f yd off" % dmin)
    else:
        check(False, "keep-away circle: no route")
    gmx, gmy = mp(4.5, 5.0)
    shapes2, _ = parse_nogo([dict(kind="avoid", coords="%.6f %.6f 3" % (gmx, gmy)),
                             dict(kind="poly", coords="%.6f %.6f %.6f %.6f %.6f %.6f" % (
                                 mp(-12, -12) + mp(-12, -8) + mp(-8, -12)))])
    line, info = plan_core(gr, 4, goal, os.path.join(tmp, "t4b.txt"), start=dict(wx=-10, wy=-10, mode="sky"),
                           shapes=shapes2, comp=comp, grid_name="syn")
    print("  " + line)
    check(info["ok"] == 1 and "goal_in_keepaway_avoid" in line and "start_in_keepaway_poly" in line,
          "a keep-away shape containing the goal / the start stays open, with warn words")
    # (avoid_named) cmd_plan's gate before plan_core: a goal inside an avoid shape needs --named-entry <that npc>
    na = argparse.Namespace(npc=4, named_entry=None)
    check(named_entry_refusal(na, goal, shapes2) == "goal_in_keepaway_avoid",
          "avoid_named: goal inside an avoid shape, no --named-entry -> refused")
    na.named_entry = 4
    check(named_entry_refusal(na, goal, shapes2) == "", "avoid_named: --named-entry = --npc -> planned (as before)")
    na.named_entry = 5
    check(named_entry_refusal(na, goal, shapes2) == "named_entry_other_npc", "avoid_named: another npc -> usage")
    na.named_entry = 4
    check(named_entry_refusal(na, goal, shapes) == "named_entry_not_in_avoid",
          "avoid_named: --named-entry for a goal in no avoid shape -> refused")
    na.named_entry = None
    check(named_entry_refusal(na, goal, shapes) == "",
          "avoid_named: no avoid shape at the goal, no option -> as before")
    shapes3, _ = parse_nogo([dict(kind="poly", coords="%.6f %.6f %.6f %.6f %.6f %.6f %.6f %.6f" % (
        mp(-2, 3) + mp(-2, 7) + mp(-0.5, 7) + mp(-0.5, 3)))])
    line, info = plan_core(gr, 4, goal, os.path.join(tmp, "t4c.txt"), start=dict(wx=-10, wy=-10, mode="sky"),
                           shapes=shapes3, comp=comp, grid_name="syn")
    check(info["ok"] == 0, "a keep-away polygon in front of the only door -> no route (%s)" % line[:60])

    # 5 start floor modes
    for mode, z, want in (("sky", None, 7.3), ("roofed", None, -4.0), ("z", 0.5, 0.2)):
        k, how = pick_floor(gr, 1.5, 2.0, mode, z)
        check(k is not None and abs(gr.fz[k] - want) < 0.1, "start floor mode %s -> z %.1f (%s)" % (mode, want, how))
    ka, howa = pick_floor(gr, 1.5, 2.0, "roofed", None, strict_roofed=True)
    check(ka is None and howa.startswith("ambiguous_roofed_floors_"),
          "strict_roofed refuses stacked indoor floors (%s)" % howa)

    # 6 learned file round trip (temp file, not the real one)
    lf = os.path.join(tempfile.mkdtemp(dir=tmp), "learned_blocks.tsv")

    class A(object):
        pass
    a = A()
    a.wowhelper, a.learned, a.at, a.z, a.radius, a.why = tmp, lf, [50.0, 60.0], 101.5, 0.8, "stall test"
    rc1 = cmd_block(a)
    a.z = None
    rc2 = cmd_block(a)
    bl = read_blocks(lf)
    with open(lf, "rb") as f:
        raw = f.read()
    check(rc1 == 0 and rc2 == 0 and len(bl) == 2 and bl[0]["z"] == 101.5 and bl[1]["z"] is None
          and raw.startswith(b"t\tmapx\tmapy\tz\tradius_yd\twhy\n") and b"\r" not in raw and bl[0]["why"] == "stall_test",
          "block appends rows (header once, z optional, LF only)")
    # 7 round 2: stand rule and pace (synthetic scenes; the collision index is built from the scene itself)
    selftest_round2(gr, comp, tmp, check)
    print("selftest: %s (%d failed)" % ("OK" if not fails else "FAILED", len(fails)))
    return 0 if not fails else 1


def _scene_index(V, T, tmp, name, bbox):
    import collide
    p = os.path.join(tmp, name)
    np.savez(p, vertices=np.asarray(V, np.float32), triangles=np.asarray(T, np.int32))
    return collide.CollisionIndex(p, None, 2.0, bbox)


def _samples(gr, poly, z):
    """fine samples (0.08 yd) along a polyline [(x, y)] on the floors nearest z; corner flags; point indices
    about 1 yd apart plus the corners"""
    xs, ys = [], []
    corner_at = [0]
    for (xa, ya), (xb, yb) in zip(poly[:-1], poly[1:]):
        L = math.hypot(xb - xa, yb - ya)
        n = max(1, int(math.ceil(L / 0.08)))
        for s in range(0 if not xs else 1, n + 1):
            xs.append(xa + (xb - xa) * s / n)
            ys.append(ya + (yb - ya) * s / n)
        corner_at.append(len(xs) - 1)
    zs, ns = [], []
    for x, y in zip(xs, ys):
        k, _ = pick_floor(gr, x, y, "z", z, search=0.6)
        ns.append(-1 if k is None else int(k))
        zs.append(z if k is None else float(gr.fz[k]))
    xs, ys, zs, ns = np.array(xs), np.array(ys), np.array(zs), np.array(ns, np.int64)
    d2 = np.zeros(len(xs))
    d2[1:] = np.cumsum(np.hypot(np.diff(xs), np.diff(ys)))
    pts, last = [0], 0.0
    cs = set(corner_at)
    for i in range(1, len(xs)):
        if i in cs or d2[i] - last >= 1.0:
            pts.append(i)
            last = d2[i]
    return xs, ys, zs, ns, sorted(set(pts))


def selftest_round2(gr, comp, tmp, check):
    """stand: same_floor beats the old rule's cell outside the wall; a booth behind a 1.25 yd counter gives
    across_counter; pace: stairs walk, indoor runs (narrow noedge), last 5 yd walk, --pace old; drop beside a
    platform edge in a turn walks, a walled edge does not, a straight edge does not; a one-cell corridor turn
    walks; merge of short walk stretches."""
    V, T, Gr, gin, gnames, walls = wm.build_scene()
    ci = _scene_index(V, T, tmp, "scene_coll.npz", (-30.0, 30.0, -30.0, 30.0))
    # a) NPC inside the house by the wall at y 0..0.4, far from the door; the ground outside that wall is within 3 yd
    g = dict(wx=7.2, wy=1.2, wz=0.2, facing=None, notes=[], name="inside")
    st = dict(wx=-10, wy=-10, mode="sky")
    lo, io = plan_core(gr, 71, g, os.path.join(tmp, "r2a_old.txt"), start=st, comp=comp, grid_name="syn",
                       stand_rule="old", coll=ci)
    ln, inn = plan_core(gr, 71, g, os.path.join(tmp, "r2a_new.txt"), start=st, comp=comp, grid_name="syn", coll=ci)
    print("  " + lo)
    print("  " + ln)
    okold = io["ok"] == 1 and io["doors"] == 0 and io["S"]["y"][-1] < 0.0 and "stand_kind=old_rule" in lo \
        and "stand_old_rule" in lo
    oknew = inn["ok"] == 1 and inn["doors"] == 1 and inn["S"]["y"][-1] > 0.4 and lo != ln \
        and ln.endswith("stand_kind=same_floor") and " run_yd=" in ln and " walk_yd=" in ln
    check(okold, "stand old rule: the cell outside the wall (doors 0, y %.2f), warn stand_old_rule"
          % (io["S"]["y"][-1] if io["ok"] else -99))
    check(oknew, "stand new rule: inside the house through the door (doors %s, y %.2f), stand_kind=same_floor last"
          % (inn.get("doors"), inn["S"]["y"][-1] if inn["ok"] else -99))
    # b) booth: NPC at (5, 2) enclosed by walls N / S / E and a 1.25 yd counter on the W side
    mb = wm._MB()
    for qx in range(-10, 10, 2):
        for qy in range(-10, 10, 2):
            mb.face([(qx, qy, 0), (qx + 2, qy, 0), (qx + 2, qy + 2, 0), (qx, qy + 2, 0)], (0, 0, 1), 0)
    mb.box(3.0, 7.0, 3.6, 4.0, 0.0, 3.0, 0)
    mb.box(3.0, 7.0, 0.0, 0.4, 0.0, 3.0, 0)
    mb.box(6.6, 7.0, 0.4, 3.6, 0.0, 3.0, 0)
    mb.box(3.0, 3.4, 0.4, 3.6, 0.0, 1.25, 0)
    V2, T2 = np.array(mb.v, np.float32), np.array(mb.t, np.int64)
    gb = wm.Grid(wm.build_grid(V2, T2, np.array(mb.g, np.int64), np.array([1], np.uint8), ["booth"],
                               bbox=(-10, 10, -10, 10), cell=0.4, tile=64, quiet=True))
    cib = _scene_index(V2, T2, tmp, "booth_coll.npz", (-10.0, 10.0, -10.0, 10.0))
    compb = main_component(gb)
    gbo = dict(wx=5.0, wy=2.0, wz=0.0, facing=math.pi, notes=[], name="booth")
    lb, ib = plan_core(gb, 72, gbo, os.path.join(tmp, "r2b.txt"), start=dict(wx=-6, wy=2, mode="sky"), comp=compb,
                       grid_name="booth", coll=cib)
    print("  " + lb)
    check(ib["ok"] == 1 and "stand_kind=across_counter" in lb and ib["S"]["x"][-1] < 3.0,
          "booth behind a 1.25 yd counter: across_counter, stand in front (x %.2f)"
          % (ib["S"]["x"][-1] if ib["ok"] else -99))
    gs, ges, ks, infs = standmod.stand_goals(gb, compb, 5.0, 2.0, 0.0, None, coll=cib)
    ny = [int(k) for k in gs if gb.center(int(k))[1] > 4.0 and gb.center(int(k))[0] > 3.4]
    check(ks == "across_counter" and not ny, "booth: no stand behind the north wall (%d of %d)" % (len(ny), len(gs)))
    # c) pace on the route upstairs (stairs slope about 0.58); the NPC far from the stair top (not in the last 5 yd)
    goal = dict(wx=1.5, wy=2.0, wz=3.7, facing=None, notes=[], name="upstairs")
    lp, ip = plan_core(gr, 73, goal, os.path.join(tmp, "r2c_new.txt"), start=st, comp=comp, grid_name="syn", coll=ci)
    lq, iq = plan_core(gr, 73, goal, os.path.join(tmp, "r2c_old.txt"), start=st, comp=comp, grid_name="syn",
                       pace="old", coll=ci)
    with open(os.path.join(tmp, "r2c_new.txt")) as f:
        pl = [ln_.split(None, 3)[3] for ln_ in f.read().split("\n") if ln_.startswith("p ")]
    with open(os.path.join(tmp, "r2c_new.txt.z.tsv")) as f:
        zr = [r.split("\t") for r in f.read().strip().split("\n")[1:]]
    with open(os.path.join(tmp, "r2c_old.txt")) as f:
        po = [ln_.split(None, 3)[3] for ln_ in f.read().split("\n") if ln_.startswith("p ")]
    print("  " + lp)
    # (rule1_planners2) the checks look at the reason words (pace.py keeps them, with "r1_" in front when rule 1
    # turned the walk into a run); with rule 1 on (RULE1_RUN, default) no point may carry the word walk
    why = [r[-1] for r in zr]
    base = [w[3:] if w.startswith("r1_") else w for w in why]
    r1 = pacemod.RULE1
    pace_word = "run" if r1 else "walk"

    def walks(fl):
        return sum(1 for f in fl if "walk" in f.split())
    check("walk_slope" in base and "run_in" in base and "run" in base, "pace: stairs %s, indoor floor runs narrow "
          "noedge, outdoors runs (%s)" % ("walk (reason kept, run by rule 1)" if r1 else "walk",
                                           pacemod.counts_word(dict(counts=dict((w, why.count(w)) for w in set(why))))))
    # the last points within 5 yd of the stand walk (rule 1: run, reason r1_walk_last5), the point before them does not
    d = np.zeros(len(zr))
    xy = np.array([[float(r[3]), float(r[4])] for r in zr])
    d[1:] = np.cumsum(np.hypot(np.diff(xy[:, 0]), np.diff(xy[:, 1])))
    tail = [i for i in range(len(pl)) if d[-1] - d[i] <= 5.0 and i > 0]
    check(tail and all(pl[i].startswith(pace_word + " narrow noedge") and base[i] == "walk_last5" for i in tail)
          and pl[-1].endswith(" stop"),
          "pace: the last 5 yd %s (%d points, reason walk_last5), last point stop" % (pace_word, len(tail)))
    if r1:
        check(walks(pl) == 0 and walks(po) == 0 and ip["walk_yd"] == 0.0 and iq["walk_yd"] == 0.0
              and abs(ip["run_yd"] - iq["run_yd"]) < 0.5,
              "rule 1: no walk word in the new or the old pace (walk %.1f / %.1f yd)" % (ip["walk_yd"], iq["walk_yd"]))
        wo = [r.split("\t")[-1] for r in open(os.path.join(tmp, "r2c_old.txt.z.tsv")).read().strip().split("\n")[1:]]
        check(sum(1 for w in wo if w == "r1_old_walk") > sum(1 for w in base if w.startswith("walk")) and
              "pace_old_requested" in lq, "--pace old: the former flags (indoor walk reasons, run by rule 1)")
    else:
        check(ip["run_yd"] > iq["run_yd"] + 3.0 and abs(ip["run_yd"] + ip["walk_yd"] - iq["run_yd"] - iq["walk_yd"]) < 0.5,
              "pace new runs more than old (%.1f vs %.1f yd of %.1f)" % (ip["run_yd"], iq["run_yd"],
                                                                         iq["run_yd"] + iq["walk_yd"]))
        check(sum(1 for f in po if f.startswith("walk")) > sum(1 for f in pl if f.startswith("walk")) and
              "pace_old_requested" in lq, "--pace old: the former flags (indoor walks)")
    # d) drop beside a platform edge (top 4) in a turn; a walled edge; a straight edge; a one-cell corridor
    mb = wm._MB()
    for qx in range(-20, 30, 2):
        for qy in range(-10, 20, 2):
            if 0 <= qx < 10 and 0 <= qy < 10:
                continue
            if 14 <= qx < 24 and 0 <= qy < 10:
                continue
            mb.face([(qx, qy, 0), (qx + 2, qy, 0), (qx + 2, qy + 2, 0), (qx, qy + 2, 0)], (0, 0, 1), 0)
    mb.box(0, 10, 0, 10, 0.0, 4.0, 0)                 # open platform
    mb.box(14, 24, 0, 10, 0.0, 4.0, 0)                # walled platform: walls on its north and east edges
    mb.box(14, 24, 9.6, 10, 4.0, 7.0, 0)
    mb.box(23.6, 24, 0, 9.6, 4.0, 7.0, 0)
    V3, T3 = np.array(mb.v, np.float32), np.array(mb.t, np.int64)
    gd = wm.Grid(wm.build_grid(V3, T3, np.array(mb.g, np.int64), np.array([0], np.uint8), ["plat"],
                               bbox=(-20, 30, -10, 20), cell=0.4, tile=64, quiet=True))
    cid = _scene_index(V3, T3, tmp, "plat_coll.npz", (-20.0, 30.0, -10.0, 20.0))

    def flags_of(poly, z=4.0):
        x, y, zz, n, pts = _samples(gd, poly, z)
        fl, wy, inf = pacemod.point_flags(gd, x, y, zz, n, pts, npc_route=False, coll=cid)
        # (rule1_planners2) the reason words without rule 1's "r1_"; with rule 1 on no flag may say walk
        if pacemod.RULE1 and any("walk" in f.split() for f in fl):
            return ["rule1_broken_walk_flag"]
        return [w[3:] if w.startswith("r1_") else w for w in wy]

    w1 = flags_of([(2.0, 9.4), (9.4, 9.4), (9.4, 2.0)])
    w2 = flags_of([(2.0, 5.0), (5.0, 5.0), (5.0, 2.0)])
    w3 = flags_of([(16.0, 9.0), (23.0, 9.0), (23.0, 2.0)])
    w4 = flags_of([(2.0, 9.4), (8.0, 9.4)])
    check("walk_drop" in w1, "drop: the turn 0.6 yd from an open 4 yd edge walks (%s)" % ",".join(sorted(set(w1))))
    check("walk_drop" not in w2 and "walk_drop" not in w3 and "walk_drop" not in w4,
          "drop: no walk in the middle, along a walled edge, on a straight edge (%s / %s / %s)"
          % (",".join(sorted(set(w2))), ",".join(sorted(set(w3))), ",".join(sorted(set(w4)))))
    # one-cell corridor (0.8 yd wide, walls in the middle of cells: one standable column) with a right-angle turn
    mb = wm._MB()
    for qx in range(-4, 8, 2):
        for qy in range(-4, 8, 2):
            mb.face([(qx, qy, 0), (qx + 2, qy, 0), (qx + 2, qy + 2, 0), (qx, qy + 2, 0)], (0, 0, 1), 0)
    mb.box(0.0, 1.0, -2, 3.8, 0, 3, 0)
    mb.box(1.8, 2.8, -2, 3, 0, 3, 0)
    mb.box(1.0, 6, 3.8, 4.8, 0, 3, 0)
    V4, T4 = np.array(mb.v, np.float32), np.array(mb.t, np.int64)
    gd = wm.Grid(wm.build_grid(V4, T4, np.array(mb.g, np.int64), np.array([1], np.uint8), ["corr"],
                               bbox=(-4, 8, -4, 8), cell=0.4, tile=64, quiet=True))
    cid = _scene_index(V4, T4, tmp, "corr_coll.npz", (-4.0, 8.0, -4.0, 8.0))
    w5 = flags_of([(1.4, -1.0), (1.4, 3.4), (5.0, 3.4)], 0.0)
    w6 = flags_of([(1.4, -1.0), (1.4, 2.6)], 0.0)
    check("walk_narrow" not in w6, "narrow: the straight one-cell corridor runs (%s)" % ",".join(sorted(set(w6))))
    check("walk_narrow" in w5, "narrow: a turn in a one-cell corridor walks (%s)" % ",".join(sorted(set(w5))))
    # e) merge of short walk stretches
    t1 = pacemod.merge_short([None, None, "slope", None, None, "slope", "slope", "slope", None, "last5"])
    check(t1 == [None, None, "merged", None, None, "slope", "slope", "slope", None, "last5"],
          "merge: a 1-point walk between runs runs, a 3-point one and the last stretch stay (%s)" % t1)
    t2 = pacemod.merge_short([None, "drop", "drop", None])
    check(t2 == [None, "merged", "merged", None], "merge: a 2-point walk right after the start runs (%s)" % t2)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return selftest()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest="cmd")

    def common(p):
        p.add_argument("--wowhelper", help="wowhelper folder (default %s)" % DEF_WOWHELPER)
        p.add_argument("--learned", help="learned obstacles file (default <wowhelper>/data/mesh3d/learned_blocks.tsv)")
        p.add_argument("--grid", help="walk grid npz (default out/walkgrid_dd.npz, else out/walkgrid.npz)")

    def pacestand(p):
        p.add_argument("--pace", choices=("new", "old"), default="new",
                       help="run / walk flags: new (run everywhere, see pace.py) or old (walk indoors / on slopes)")
        p.add_argument("--stand", choices=("new", "old"), default="new",
                       help="where to stand: new (the NPC's own floor first, see stand.py) or old (3 yd / 1.5 yd)")

    p = sub.add_parser("plan", help="route to an NPC")
    common(p)
    p.add_argument("--npc", type=int, required=True)
    p.add_argument("--from-map", type=float, nargs=2, metavar=("X", "Y"))
    p.add_argument("--indoors", type=int, choices=(0, 1))
    p.add_argument("--z", type=float)
    p.add_argument("--out", required=True)
    p.add_argument("--max-yd", type=float, default=MAX_CAND_YD, help="candidate starts within this 2D distance")
    p.add_argument("--named-entry", type=int, metavar="NPC",
                   help="(avoid_named) NPC = --npc: the keep-away area (nogo.tsv avoid) holding his position stays "
                        "open for this one plan; without it a goal inside a keep-away area is refused")
    p.add_argument("--one-way", action="store_true",
                   help="check plangate forward direction only (use when no return walk will run, e.g. MESHGO_BACK=0)")
    pacestand(p)
    b = sub.add_parser("block", help="add a learned obstacle")
    common(b)
    b.add_argument("--at", type=float, nargs=2, metavar=("X", "Y"), required=True)
    b.add_argument("--z", type=float)
    b.add_argument("--radius", type=float, required=True)
    b.add_argument("--why", required=True)
    bs = sub.add_parser("blocks", help="list learned obstacles")
    common(bs)
    ub = sub.add_parser("unblock", help="remove the learned obstacles with exactly this why word")
    common(ub)
    ub.add_argument("--why", required=True)
    lp = sub.add_parser("loop", help="patroller loop (seek part)")
    lp.add_argument("--npc", type=int, required=True)
    lp.add_argument("--outdir")
    sm = sub.add_parser("smoke", help="real-data smoke run")
    common(sm)
    sm.add_argument("--outdir")
    sm.add_argument("--npcs", type=int, nargs="+")
    pacestand(sm)
    if argv and argv[0] == "loop":
        a, _ = ap.parse_known_args(argv)
        return cmd_loop(a, argv[1:])
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        return cmd_plan(a)
    if a.cmd == "block":
        return cmd_block(a)
    if a.cmd == "blocks":
        return cmd_blocks(a)
    if a.cmd == "unblock":
        return cmd_unblock(a)
    if a.cmd == "smoke":
        return cmd_smoke(a)
    ap.print_help()
    return 9


if __name__ == "__main__":
    sys.exit(main())
