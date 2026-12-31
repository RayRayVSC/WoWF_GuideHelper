#!/usr/bin/env python3
# mmpath.py - walk the character NEAR an NPC over streets nobody walked, by reading routes off the game's minimap
# (map 1453, Stormwind). 2026-11-26. Standard library + Pillow. ASCII, LF.
#
# usage: python -B mmpath.py --npc <id> | --to X Y  [--dry --shot <png> --pos X Y --mode in|out]
#                            [--max-seconds 150] [--max-walks 8] [--stop-yd 6] [--debug-dir DIR]
#        python -B mmpath.py --back <spine file>
#
# Loop: hud (refusals, mmset / mmzoom) -> fullshot -> classify the minimap pixels -> plan on the pixel grid
# (eroded walkable ground, hazards from doorprobe.load_hazards, learned blocked discs) -> one walk2 (reflex jump ON)
# -> arrived and still > 32 yd: plan again; stall: blocked disc, plan again.
# All game calls go through doorprobe.Executor (subclass MMExecutor). --dry never builds an executor.

import argparse
import colorsys
import heapq
import json
import math
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import doorprobe as dp  # noqa: E402

try:
    from PIL import Image, ImageDraw
except ImportError:          # the planner cannot work without Pillow
    Image = ImageDraw = None

SX, SY = dp.SX, dp.SY
WOWHELPER = dp.WOWHELPER
sys.path.append(WOWHELPER)
import navhome  # noqa: E402
STOP_FILE = dp.STOP_FILE
BARWATCH_STOP = dp.BARWATCH_STOP

# ---- budgets (the one place)
MAX_SECONDS = 150.0
MAX_WALKS = 8
STOP_YD = 6.0
NEAR_DONE_YD = 32.0           # within this of the target the door finder (doorprobe) takes over
PLAN_RANGE_YD = 45.0          # target farther than this (or outside the disc) = progress step
MAX_POINTS = 12               # route points per walk2 (without the start)
SEG_MAX_YD = 9.0
STALL_AREA_YD = 5.0
STALL_AREA_MAX = 3            # replans around the same 5 yd area
BLOCK_STALL_YD, BLOCK_AHEAD_YD, BLOCK_WATER_YD = 1.8, 1.2, 4.0
BACK_OK_YD = 2.5
BACK_MAX_SECONDS, BACK_MAX_CALLS, BACK_CHUNK = 90.0, 6, 8
SHOT_TIMEOUT = 20

# ---- minimap geometry (wowhelper\hand_1126\mm.py, measured 2026-11-26)
MM_CX, MM_CY, MM_R = 1866.0, 164.0, 112.0      # at frame width 2000
RIM_IN = 118.0 / 132.384                      # map pixels end 118 px out of 132.4 (2364 wide): rim beyond
RIM_KEEP_PX = 8.0                             # unknown within 8 px of the rim
CENTRE_PX = 12.0                              # player arrow + blue dot (frame px at 2364; blue measured to 11.2 px)
CENTRE_NOWATER_PX = 16.0                      # blue within this of the centre = the arrow, not water
MMSCALE = {"in": 23.7, "out": 21.3}           # px per 10 yd at frame width 2364
MMZOOM = {"in": "3", "out": "5"}

# ---- classes
BLACK, GREY, GREEN, TAN, ROOF, WATER, OTHER, MASK = range(8)
CLASS_NAMES = ["BLACK", "WALK_GREY", "WALK_GREEN", "WALK_TAN", "ROOF", "WATER", "OTHER", "MASK"]
WALKCLS = (GREY, GREEN, TAN)
CLASS_RGB = [(0, 0, 0), (150, 150, 150), (40, 170, 40), (200, 150, 80), (120, 50, 150), (40, 90, 255),
             (255, 255, 0), (40, 0, 0)]

# thresholds (measured on the four hand_10xx samples, see mmpath_test.py histograms)
V_BLACK = 45           # value < 45 (0-255): unknown / interior / wall
GREY_S = 0.22          # saturation below this: grey
GREY_V = (75, 215)     # cobbles 80-160, stone floors 80-120 measured
WATER_KEEP_YD = 3.0
ERODE_YD = 0.9
NEAR_WALL_YD = 2.0
NEAR_WALL_MUL = 1.6
CHANGE_PEN = 15.0
START_SNAP_YD = 6.0           # the centre disc alone is 5 yd across


def classify_rgb(r, g, b):
    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    h *= 360.0
    v *= 255.0
    if v < V_BLACK:
        return BLACK
    if v > 215 and s < 0.15:
        return OTHER                       # white icons
    if 40 <= h < 70 and s > 0.7 and v > 200:
        return OTHER                       # yellow "!" / gold
    if 170 <= h <= 250 and s > 0.35 and v > 60:
        return WATER
    if 255 <= h <= 345 and s >= 0.18:
        return ROOF
    if 65 <= h <= 160 and s >= 0.25:
        return GREEN
    if (h < 50 or h > 345) and s >= GREY_S and v > 60:
        return TAN
    if s < GREY_S and GREY_V[0] <= v <= GREY_V[1]:
        return GREY
    if s < GREY_S:
        return BLACK                       # dim or too bright low-saturation: unknown
    return OTHER


class MiniMap(object):
    """The classified minimap: N x N flat lists, centre (gx, gy) in grid px, ppy grid px per yard."""

    def __init__(self, img, mode):
        W = img.size[0]
        s = W / 2000.0
        mx, my, r = MM_CX * s, MM_CY * s, MM_R * s
        k = W / 2364.0
        self.ppy = MMSCALE[mode] / 10.0 * k
        self.x0, self.y0 = int(math.floor(mx - r)), int(math.floor(my - r))
        self.N = N = int(math.ceil(2 * r)) + 2
        self.gx, self.gy = mx - self.x0, my - self.y0
        self.r_use = r * RIM_IN - RIM_KEEP_PX * k
        self.r_centre = CENTRE_PX * k
        px = img.convert("RGB").crop((self.x0, self.y0, self.x0 + N, self.y0 + N)).load()
        cls = [MASK] * (N * N)
        for j in range(N):
            for i in range(N):
                d = math.hypot(i + 0.5 - self.gx, j + 0.5 - self.gy)
                if d > self.r_use or d <= self.r_centre:
                    continue
                c = classify_rgb(*px[i, j])
                if c == WATER and d <= CENTRE_NOWATER_PX * k:
                    c = OTHER
                cls[j * N + i] = c
        self.raw = list(cls)
        self.cls = smooth(cls, N)
        self.fill_centre()

    def fill_centre(self):
        N = self.N
        ring = {}
        tot = 0
        for j in range(N):
            for i in range(N):
                d = math.hypot(i + 0.5 - self.gx, j + 0.5 - self.gy)
                if self.r_centre < d <= self.r_centre + 4:
                    tot += 1
                    c = self.cls[j * N + i]
                    if c in WALKCLS:
                        ring[c] = ring.get(c, 0) + 1
        best = max(ring.items(), key=lambda t: t[1]) if ring else None
        self.centre_cls = best[0] if best and sum(ring.values()) >= 0.15 * tot else MASK
        for j in range(N):
            for i in range(N):
                if math.hypot(i + 0.5 - self.gx, j + 0.5 - self.gy) <= self.r_centre:
                    self.cls[j * N + i] = self.centre_cls

    def histogram(self, raw=True):
        h = [0] * 8
        for c in (self.raw if raw else self.cls):
            h[c] += 1
        return dict((CLASS_NAMES[i], h[i]) for i in range(8))

    # pixel <-> offsets in yards from the centre (x east, y south)
    def px_to_off(self, i, j):
        return ((i + 0.5 - self.gx) / self.ppy, (j + 0.5 - self.gy) / self.ppy)

    def off_to_px(self, dx, dy):
        return (self.gx + dx * self.ppy - 0.5, self.gy + dy * self.ppy - 0.5)


def smooth(cls, N):
    """Majority filter among the walkable classes only (cobble speckle grey<->tan); unknown stays unknown."""
    out = list(cls)
    for _ in range(2):
        src = list(out)
        for j in range(1, N - 1):
            for i in range(1, N - 1):
                k = j * N + i
                c = src[k]
                if c not in WALKCLS and c != OTHER:
                    continue
                cnt = {}
                for kk in (k - N - 1, k - N, k - N + 1, k - 1, k + 1, k + N - 1, k + N, k + N + 1):
                    cc = src[kk]
                    if cc in WALKCLS:
                        cnt[cc] = cnt.get(cc, 0) + 1
                if cnt:
                    bc, bn = max(cnt.items(), key=lambda t: t[1])
                    if bc != c and (bn >= 5 if c != OTHER else sum(cnt.values()) >= 5):
                        out[k] = bc
    return out


def dist_transform(obst, N):
    """Two-pass chamfer (1, sqrt 2): distance in px from each pixel to the nearest obstacle pixel."""
    INF = 1e9
    r2 = 1.41421356
    d = [0.0 if o else INF for o in obst]
    for j in range(N):
        row = j * N
        for i in range(N):
            k = row + i
            v = d[k]
            if v == 0.0:
                continue
            if i > 0 and d[k - 1] + 1.0 < v:
                v = d[k - 1] + 1.0
            if j > 0:
                if d[k - N] + 1.0 < v:
                    v = d[k - N] + 1.0
                if i > 0 and d[k - N - 1] + r2 < v:
                    v = d[k - N - 1] + r2
                if i < N - 1 and d[k - N + 1] + r2 < v:
                    v = d[k - N + 1] + r2
            d[k] = v
    for j in range(N - 1, -1, -1):
        row = j * N
        for i in range(N - 1, -1, -1):
            k = row + i
            v = d[k]
            if v == 0.0:
                continue
            if i < N - 1 and d[k + 1] + 1.0 < v:
                v = d[k + 1] + 1.0
            if j < N - 1:
                if d[k + N] + 1.0 < v:
                    v = d[k + N] + 1.0
                if i < N - 1 and d[k + N + 1] + r2 < v:
                    v = d[k + N + 1] + r2
                if i > 0 and d[k + N - 1] + r2 < v:
                    v = d[k + N - 1] + r2
            d[k] = v
    return d


# ------------------------------------------------------------------ hazards on the grid
def hazard_mask(mm, pos_map, hz):
    """Per pixel: True when doorprobe's Hazards calls the spot bad (water cells + 2.5 yd, nogo, falls)."""
    N = mm.N
    bad = [False] * (N * N)
    if hz is None:
        return bad
    P = dp.yd(pos_map)
    reach = mm.N / mm.ppy + 10
    keep = dp.WATER_KEEP_YD
    wcells = set()
    for (i, j) in hz.water:
        if abs(i - P[0]) > reach or abs(j - P[1]) > reach:
            continue
        for a in range(-3, 4):
            for b in range(-3, 4):
                if max(0, abs(a) - 1) ** 2 + max(0, abs(b) - 1) ** 2 <= keep * keep:
                    wcells.add((i + a, j + b))
    sub = dp.Hazards()
    for t in hz.nogo:
        if dp.dist((t[1], t[2]), P) <= reach + t[3] + 6:
            sub.nogo.append(t)
    for t in hz.nogo_poly:
        if min(dp.dist(q, P) for q in t[1]) <= reach + 200:
            sub.nogo_poly.append(t)
    drops = [d for d in hz.drops if dp.dist((d[0], d[1]), P) <= reach + d[2]]
    if not wcells and not sub.nogo and not sub.nogo_poly and not drops:
        return bad
    for j in range(N):
        for i in range(N):
            k = j * N + i
            if mm.cls[k] not in WALKCLS:
                continue
            dx, dy = mm.px_to_off(i, j)
            q = (P[0] + dx, P[1] + dy)
            if (int(math.floor(q[0])), int(math.floor(q[1]))) in wcells:
                bad[k] = True
                continue
            if (sub.nogo or sub.nogo_poly) and sub.nogo_hit(q):
                bad[k] = True
                continue
            for cx, cy, r in drops:
                if dp.dist(q, (cx, cy)) <= r:
                    bad[k] = True
                    break
    return bad


# ------------------------------------------------------------------ planner
class Plan(object):
    """Every attribute any caller reads is set here, so an early return never leaves one missing."""

    def __init__(self):
        self.ok, self.msg, self.seconds = False, "", 0.0
        self.pos = self.target = self.goal_map = None
        self.blocked, self.waypoints, self.path_px = [], [], []
        self.goal_px = self.start_px = None
        self.target_walkable = self.progress_step = False
        self.target_yd = self.goal_target_yd = self.end_target_yd = 0.0
        self.length_yd = 0.0
        self.walk = self.near = self.hzbad = None
        self.counts = {}


AVOID_YD = 6.0                # progress steps: goal pixels within 6 yd of earlier walk ends cost this much more


def plan_route(mm, pos_map, target_map, hz=None, blocked=(), stop_yd=STOP_YD, log=None, avoid=()):
    """Plan on the classified minimap. blocked: [(x, y, r_yd)] map units / yards. Returns a Plan:
    ok, msg, waypoints [(x, y) map], path_px, goal_px, target_walkable, goal_target_yd, reach_best."""
    t0 = time.time()
    N = mm.N
    ppy = mm.ppy
    cls = mm.cls
    P = dp.yd(pos_map)
    T = dp.yd(target_map)
    pl = Plan()
    pl.pos, pl.target = pos_map, target_map
    pl.blocked = list(blocked)
    hzbad = hazard_mask(mm, pos_map, hz)
    w0 = [cls[k] in WALKCLS and not hzbad[k] for k in range(N * N)]
    wdt = dist_transform([c == WATER for c in cls], N)
    keep = WATER_KEEP_YD * ppy
    for k in range(N * N):
        if w0[k] and wdt[k] <= keep:
            w0[k] = False
    ddt = dist_transform([not w for w in w0], N)
    er = ERODE_YD * ppy
    nw = NEAR_WALL_YD * ppy
    walk = [w0[k] and ddt[k] > er for k in range(N * N)]
    near = [ddt[k] < nw for k in range(N * N)]
    for (bx, by, br) in blocked:
        B = dp.yd((bx, by))
        ci, cj = mm.off_to_px(B[0] - P[0], B[1] - P[1])
        rp = br * ppy
        for j in range(max(0, int(cj - rp - 1)), min(N, int(cj + rp + 2))):
            for i in range(max(0, int(ci - rp - 1)), min(N, int(ci + rp + 2))):
                if math.hypot(i - ci, j - cj) <= rp:
                    walk[j * N + i] = False
    pl.walk, pl.near, pl.hzbad = walk, near, hzbad
    pl.counts = {"walkable_raw": sum(1 for c in cls if c in WALKCLS), "hazard_px": sum(hzbad),
                 "walkable_eroded": sum(walk)}
    # start: the centre pixel, or the nearest eroded walkable pixel within 3 yd
    ci, cj = int(mm.gx), int(mm.gy)
    starts = []
    if walk[cj * N + ci]:
        starts = [cj * N + ci]
    else:
        rs = int(START_SNAP_YD * ppy) + 1
        best = None
        for j in range(max(0, cj - rs), min(N, cj + rs + 1)):
            for i in range(max(0, ci - rs), min(N, ci + rs + 1)):
                d = math.hypot(i - ci, j - cj)
                if walk[j * N + i] and d <= START_SNAP_YD * ppy and (best is None or d < best[0]):
                    best = (d, j * N + i)
        if best:
            starts = [best[1]]
    pl.start_px = starts[0] if starts else None
    pl.waypoints, pl.path_px, pl.goal_px = [], [], None
    pl.target_walkable = False
    pl.target_yd = dp.dist(P, T)
    if not starts:
        pl.ok, pl.msg = False, "no walkable minimap ground within %.0f yd of the character" % START_SNAP_YD
        pl.end_target_yd = pl.goal_target_yd = pl.target_yd
        pl.goal_map = pos_map
        pl.seconds = time.time() - t0
        return pl
    # Dijkstra over the whole disc
    INF = 1e18
    dist = [INF] * (N * N)
    prev = [-1] * (N * N)
    r2 = 1.41421356
    nb = ((-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0), (-1, -1, r2), (1, -1, r2), (-1, 1, r2), (1, 1, r2))
    hq = []
    for s in starts:
        dist[s] = 0.0
        hq.append((0.0, s))
    heapq.heapify(hq)
    while hq:
        d, k = heapq.heappop(hq)
        if d > dist[k]:
            continue
        i, j = k % N, k // N
        ck = cls[k]
        nk = near[k]
        for di, dj, c in nb:
            ii, jj = i + di, j + dj
            if ii < 0 or jj < 0 or ii >= N or jj >= N:
                continue
            kk = jj * N + ii
            if not walk[kk]:
                continue
            step = c * (NEAR_WALL_MUL if (nk or near[kk]) else 1.0)
            if cls[kk] != ck:
                step += CHANGE_PEN
            nd = d + step
            if nd < dist[kk]:
                dist[kk] = nd
                prev[kk] = k
                heapq.heappush(hq, (nd, kk))
    # goal
    ti, tj = mm.off_to_px(T[0] - P[0], T[1] - P[1])
    t_in = math.hypot(ti + 0.5 - mm.gx, tj + 0.5 - mm.gy) <= mm.r_use and pl.target_yd <= PLAN_RANGE_YD
    goal = None
    if t_in:
        kt = int(round(tj)) * N + int(round(ti))
        if 0 <= kt < N * N and dist[kt] < INF:
            goal = kt
            pl.target_walkable = True
    if goal is None:
        # earlier walk ends of this run (not the current position): goal pixels near them cost AVOID_YD more,
        # so successive progress steps do not swing back and forth
        av = []
        for a in avoid:
            A = dp.yd(a)
            if dp.dist(A, P) > 1.0:
                av.append(mm.off_to_px(A[0] - P[0], A[1] - P[1]))
        avr = AVOID_YD * ppy
        bestd = None
        for k in range(N * N):
            if dist[k] < INF:
                i, j = k % N, k // N
                dd = math.hypot(i - ti, j - tj)
                for (ai, aj) in av:
                    if (i - ai) ** 2 + (j - aj) ** 2 <= avr * avr:
                        dd += avr
                        break
                if bestd is None or dd < bestd - 1e-9 or (abs(dd - bestd) <= 1e-9 and dist[k] < dist[goal]):
                    bestd, goal = dd, k
    pl.goal_px = goal
    pl.progress_step = not t_in
    gi, gj = goal % N, goal // N
    go = mm.px_to_off(gi, gj)
    pl.goal_map = dp.mp((P[0] + go[0], P[1] + go[1]))
    pl.goal_target_yd = dp.dist((P[0] + go[0], P[1] + go[1]), T)
    path = []
    k = goal
    while k != -1:
        path.append(k)
        k = prev[k]
    path.reverse()
    # cut: stop_yd before a target that is not walkable (never closer than 2 yd), 2 yd before a walkable one
    lim = max(2.0, 2.0 if pl.target_walkable else stop_yd)
    for n, k in enumerate(path):
        o = mm.px_to_off(k % N, k // N)
        if dp.dist((P[0] + o[0], P[1] + o[1]), T) <= lim:
            path = path[:n + 1]
            break
    pl.path_px = path
    # simplify with line of sight on the eroded grid, segments <= 9 yd
    def los(a, b):
        ai, aj, bi, bj = a % N, a // N, b % N, b // N
        L = math.hypot(bi - ai, bj - aj)
        n = max(1, int(L * 2))
        for t in range(n + 1):
            i = int(round(ai + (bi - ai) * t / float(n)))
            j = int(round(aj + (bj - aj) * t / float(n)))
            if not walk[j * N + i]:
                return False
        return True
    seg = SEG_MAX_YD * ppy
    keys = [0]
    i = 0
    while i < len(path) - 1:
        j = i + 1
        for m in range(len(path) - 1, i, -1):
            a, b = path[i], path[m]
            if math.hypot(a % N - b % N, a // N - b // N) <= seg and los(a, b):
                j = m
                break
        keys.append(j)
        i = j
    wps = []
    for n in keys[1:]:
        k = path[n]
        o = mm.px_to_off(k % N, k // N)
        wps.append(dp.mp((P[0] + o[0], P[1] + o[1])))
    # a start snapped off the centre: the snap pixel is the first way point
    if starts[0] != cj * N + ci:
        o = mm.px_to_off(starts[0] % N, starts[0] // N)
        wps.insert(0, dp.mp((P[0] + o[0], P[1] + o[1])))
    pl.waypoints = [w for n, w in enumerate(wps) if n == 0 or dp.dist(dp.yd(w), dp.yd(wps[n - 1])) > 0.3]
    end = dp.yd(pl.waypoints[-1]) if pl.waypoints else P
    pl.end_target_yd = dp.dist(end, T)
    pl.length_yd = 0.0
    prevq = P
    for w in pl.waypoints:
        pl.length_yd += dp.dist(prevq, dp.yd(w))
        prevq = dp.yd(w)
    pl.ok = bool(pl.waypoints) and pl.length_yd >= 1.0
    pl.msg = ("%s: %d way points, %.1f yd, ends %.1f yd from the target (goal px %.1f yd from it, target %s)"
              % ("route" if pl.ok else "no move", len(pl.waypoints), pl.length_yd, pl.end_target_yd,
                 pl.goal_target_yd, "walkable" if pl.target_walkable else
                 ("outside the disc / > %.0f yd: progress step" % PLAN_RANGE_YD if pl.progress_step
                  else "not walkable / not reachable")))
    pl.seconds = time.time() - t0
    return pl


# ------------------------------------------------------------------ debug picture
def debug_picture(mm, pl, path_out, K=4):
    if Image is None:
        return None
    N = mm.N
    im = Image.new("RGB", (N, N))
    pix = im.load()
    for j in range(N):
        for i in range(N):
            k = j * N + i
            c = CLASS_RGB[mm.cls[k]]
            if pl is not None and mm.cls[k] in WALKCLS and not pl.walk[k]:
                c = (c[0] // 2, c[1] // 2, c[2] // 2)          # walkable class but eroded / blocked / hazard
            if pl is not None and pl.hzbad[k]:
                c = (255, 0, 255)
            pix[i, j] = c
    im = im.resize((N * K, N * K), Image.NEAREST)
    d = ImageDraw.Draw(im)
    P = dp.yd(pl.pos) if pl is not None else (0, 0)
    px0, py0 = pl.pos if pl is not None else (0, 0)

    def xy_map(x, y):
        q = dp.yd((x, y))
        i, j = mm.off_to_px(q[0] - P[0], q[1] - P[1])
        return ((i + 0.5) * K, (j + 0.5) * K)
    if pl is not None:
        x = math.floor((px0 - 5) * 2) / 2.0
        while x < px0 + 5:
            p = xy_map(x, py0)[0]
            if 0 < p < N * K:
                d.line([(p, 0), (p, N * K)], fill=(255, 255, 0), width=1)
                d.text((p + 2, 2), "%.1f" % x, fill=(255, 255, 0))
            x += 0.5
        y = math.floor((py0 - 6) * 2) / 2.0
        while y < py0 + 6:
            p = xy_map(px0, y)[1]
            if 0 < p < N * K:
                d.line([(0, p), (N * K, p)], fill=(0, 255, 255), width=1)
                d.text((2, p + 2), "%.1f" % y, fill=(0, 255, 255))
            y += 0.5
        for (bx, by, br) in pl.blocked:
            cx, cy = xy_map(bx, by)
            rr = br * mm.ppy * K
            d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=(255, 128, 0), width=3)
        if pl.path_px:
            pts = [((k % N + 0.5) * K, (k // N + 0.5) * K) for k in pl.path_px]
            if len(pts) > 1:
                d.line(pts, fill=(255, 0, 0), width=2)
        prevp = xy_map(px0, py0)
        for w in pl.waypoints:
            p = xy_map(w[0], w[1])
            d.line([prevp, p], fill=(255, 255, 255), width=2)
            d.ellipse([p[0] - 5, p[1] - 5, p[0] + 5, p[1] + 5], outline=(255, 255, 255), width=2)
            prevp = p
        if pl.goal_px is not None:
            g = ((pl.goal_px % N + 0.5) * K, (pl.goal_px // N + 0.5) * K)
            d.ellipse([g[0] - 8, g[1] - 8, g[0] + 8, g[1] + 8], outline=(0, 255, 0), width=3)
        t = xy_map(pl.target[0], pl.target[1])
        t = (min(max(t[0], 6), N * K - 6), min(max(t[1], 6), N * K - 6))
        d.line([(t[0] - 8, t[1] - 8), (t[0] + 8, t[1] + 8)], fill=(255, 0, 0), width=3)
        d.line([(t[0] - 8, t[1] + 8), (t[0] + 8, t[1] - 8)], fill=(255, 0, 0), width=3)
    base, ext = os.path.splitext(path_out)
    n = 2
    while os.path.exists(path_out):
        path_out = "%s_%d%s" % (base, n, ext)
        n += 1
    im.save(path_out)
    return path_out


# ------------------------------------------------------------------ executor (live only)
class MMExecutor(dp.Executor):
    """doorprobe's Executor; hud() also returns mmzoom / mmset, read from the whole executor output."""

    def hud(self):
        out = self._run(["hud"], dp.HUD_TIMEOUT)
        d = dp.parse_kv_line(out, "hud")
        if d is None or d.get("result") != "ok":
            raise dp.Stop("stopped", "no good hud result line: %s" % out[-300:].replace("\n", " | "))
        mz = re.findall(r"mmzoom=(\S+)", out)
        ms = re.findall(r"mmset=(\S+)", out)
        return {"pos": dp.pos_of(d.get("pos")), "flags1": dp.flags_of(d.get("flags1")), "hash": d.get("hash"),
                "facing": d.get("heading"), "map": d.get("map"), "raw": d["raw"],
                "mmzoom": d.get("mmzoom") or (mz[-1] if mz else None),
                "mmset": d.get("mmset") or (ms[-1] if ms else None)}

    def shot(self, name):
        if os.path.exists(STOP_FILE):
            raise dp.Stop("stopped", "STOP file present before a screenshot")
        try:
            od = os.path.relpath(self.outdir, WOWHELPER)
        except ValueError:
            od = self.outdir
        path = os.path.join(self.outdir, name)
        t0 = time.time()
        try:
            exe = navhome.program("barwatch_probe.exe", WOWHELPER, print)
            cp = subprocess.run([os.path.join(WOWHELPER, exe), od, "fullshot:%s" % name],
                                cwd=WOWHELPER, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=SHOT_TIMEOUT)
        except navhome.NotSet as e:
            raise dp.Stop("stopped", str(e))
        except subprocess.TimeoutExpired:
            raise dp.Stop("stopped", "screenshot did not return within %d s" % SHOT_TIMEOUT)
        if not os.path.exists(path) or os.path.getmtime(path) < t0 - 2:
            raise dp.Stop("stopped", "no fresh screenshot %s: %s" % (path, cp.stdout.decode("utf-8", "replace")[-200:]))
        return path


def mode_of(h):
    """(mode, error) from a hud dict: only (in, 3) and (out, 5) are accepted."""
    ms, mz = h.get("mmset"), h.get("mmzoom")
    for m in ("in", "out"):
        if ms == m and str(mz) == MMZOOM[m]:
            return m, None
    return None, ("minimap zoom not usable: mmset=%s mmzoom=%s (need mmset=in with zoom 3 or mmset=out with zoom 5; "
                  "the scales 23.7 / 21.3 hold only there): set the zoom in the game (numpad + / -), then rerun"
                  % (ms, mz))


def refuse_hud(h, hz):
    fl = h.get("flags1", 0)
    if not h.get("pos"):
        return "hud gave no position"
    for bit, name in ((dp.F_COMBAT, "COMBAT"), (dp.F_DEAD, "DEAD"), (dp.F_GHOST, "GHOST"), (dp.F_SWIM, "SWIM"),
                      (dp.F_SUBMERGED, "SUBMERGED"), (dp.F_FALLING, "FALLING")):
        if fl & bit:
            return "flags1=0x%x has %s" % (fl, name)
    if h.get("map") and str(h.get("map")) != dp.MAPID:
        return "map %s is not %s" % (h.get("map"), dp.MAPID)
    if hz is not None:
        k = hz.nogo_hit(dp.yd(h["pos"]), ("levels", "avoid"))
        if k:
            return "the character stands in a nogo %s area" % k
    return None


# ------------------------------------------------------------------ live run
class Run(object):
    def __init__(self, ex, hz, target, log, a, outdir, hash_want=None):
        self.ex, self.hz, self.target, self.log, self.a = ex, hz, target, log, a
        self.outdir = outdir
        self.hash_want = hash_want
        self.walks = 0
        self.csvs = []
        self.spine = []
        self.blocked = []
        self.stalls = []
        self.t0 = time.monotonic()
        self.pos = None
        self.result, self.msg = "stopped", ""
        self.last_plan = None
        self.stamp = time.strftime("%H%M%S")
        self.probe = dp.Probe(ex, hz, "0", target, log)       # only for check_flags (danger / small steps)

    def tyd(self, p=None):
        return dp.dist(dp.yd(p or self.pos), dp.yd(self.target))

    def budget_left(self):
        if os.path.exists(STOP_FILE):
            raise dp.Stop("stopped", "STOP file present")
        el = time.monotonic() - self.t0
        if el >= self.a.max_seconds:
            return "seconds %.0f >= %.0f" % (el, self.a.max_seconds)
        if self.walks >= self.a.max_walks:
            return "walks %d >= %d" % (self.walks, self.a.max_walks)
        return None

    def add_spine(self, p):
        if p and (not self.spine or dp.dist(dp.yd(p), dp.yd(self.spine[-1])) > 0.3):
            self.spine.append(p)

    def read_hud(self, first=False):
        h = self.ex.hud()
        if self.hash_want and h.get("hash") and h["hash"] != self.hash_want:
            raise dp.Stop("refused", "hud hash %s is not navchar %s" % (h["hash"], self.hash_want))
        why = refuse_hud(h, self.hz)
        if why:
            raise dp.Stop("refused" if first else "danger" if h.get("flags1", 0) & dp.F_DANGER else "stopped", why)
        mode, err = mode_of(h)
        if err:
            raise dp.Stop("refused", err)
        self.pos = h["pos"]
        self.add_spine(self.pos)
        return mode, h

    def run(self):
        mode, h = self.read_hud(first=True)
        self.start_yd = self.tyd()
        self.log("start %s mode=%s target %.4f,%.4f %.1f yd" % (fmt(self.pos), mode, self.target[0], self.target[1],
                                                               self.start_yd))
        k = 0
        while True:
            d = self.tyd()
            if d <= self.a.stop_yd + 2:
                return self.done("arrived", "within %.1f yd of the target" % d)
            why = self.budget_left()
            if why:
                return self.done(None, "budget: " + why)
            k += 1
            if k > 1:
                mode, h = self.read_hud()
                d = self.tyd()
                if d <= self.a.stop_yd + 2:
                    return self.done("arrived", "within %.1f yd of the target" % d)
            png = self.ex.shot("mmpath_%s_%d.png" % (self.stamp, k))
            img = Image.open(png)
            mm = MiniMap(img, mode)
            pl = plan_route(mm, self.pos, self.target, self.hz, self.blocked, self.a.stop_yd, self.log,
                            avoid=self.spine[:-1])
            self.last_plan = pl
            dbg = debug_picture(mm, pl, os.path.join(self.a.debug_dir, "mmpath_%s_class.png" % time.strftime("%H%M%S")))
            self.log("plan %d: %s (%.1f s) debug %s" % (k, pl.msg, pl.seconds, dbg))
            for w in pl.waypoints:
                self.log("   wp %.4f,%.4f" % w)
            if not pl.ok:
                if d <= NEAR_DONE_YD:
                    return self.done("arrived", "on the goal pixel, target %.1f yd (%s)" % (d, pl.msg))
                return self.done(None, pl.msg)
            pts = pl.waypoints[:MAX_POINTS]
            r = self.walk(pts)
            res = r.get("result")
            if res == "arrived":
                if self.tyd() <= NEAR_DONE_YD and len(pts) == len(pl.waypoints) and not pl.progress_step:
                    return self.done("arrived", "at the planned end, target %.1f yd" % self.tyd())
                continue
            # stall / offroute / edgeahead / waterahead / other contact
            route = [self.prev_pos] + pts
            idx = min(max(r.get("idx", 1), 1), len(route) - 1)
            here = dp.yd(self.pos)
            u = dp.unit(dp.sub(dp.yd(route[idx]), here))
            if dp.dist(dp.yd(route[idx]), here) < 0.3:
                u = dp.unit(dp.sub(dp.yd(route[idx]), dp.yd(route[idx - 1])))
            rad = BLOCK_WATER_YD if res == "waterahead" else BLOCK_STALL_YD
            c = dp.mp(dp.add(here, u, BLOCK_AHEAD_YD))
            self.blocked.append((c[0], c[1], rad))
            self.log("walk2 %s at %s: blocked disc %.1f yd at %s" % (res, fmt(self.pos), rad, fmt(c)))
            n_area = sum(1 for s in self.stalls if dp.dist(dp.yd(s), here) <= STALL_AREA_YD)
            self.stalls.append(self.pos)
            if n_area >= STALL_AREA_MAX:
                return self.done("blocked", "%d stalls within %.0f yd of %s" % (n_area + 1, STALL_AREA_YD,
                                                                               fmt(self.pos)))

    def walk(self, pts):
        if self.budget_left():
            raise dp.Stop("stopped", "budget used before a walk2 (should not happen)")
        self.walks += 1
        self.prev_pos = self.pos
        route = [(self.pos[0], self.pos[1], "run")]
        for n, w in enumerate(pts):
            route.append((w[0], w[1], "run narrow stop" if n == len(pts) - 1 else "run narrow"))
        L = 0.0
        prevq = dp.yd(self.pos)
        for w in pts:
            L += dp.dist(prevq, dp.yd(w))
            prevq = dp.yd(w)
        tmo = int(min(40, max(15, 8 + L / 5.0)))
        self.ex.return_jump = True          # reflex jump ON for these outdoor walks (kerbs)
        try:
            r = self.ex.walk(route, tmo, None)
        finally:
            self.ex.return_jump = False
        if r.get("csv") is not None:
            self.csvs.append(r["csv"])
        res = r.get("result")
        self.log("walk2 %d: %s idx=%s/%s pos=%s flags1=0x%x csv=%s" % (self.walks, res, r.get("idx"), r.get("n"),
                                                                      fmt(r.get("pos")), r.get("flags1", 0),
                                                                      r.get("csv")))
        if r.get("pos") is None:
            raise dp.Stop("stopped", "walk2 gave no position (%s)" % res)
        self.pos = r["pos"]                 # the real position, also when check_flags raises below
        try:
            self.probe.check_flags(r, "walk2 %d" % self.walks)      # Stop("danger") on fall / swim / dead
        except dp.Budget as e:
            raise dp.Stop("stopped", "%s; standing still" % e)
        self.pos = r["pos"]
        self.add_spine(self.pos)
        if res in dp.STOP_WALK:
            raise dp.Stop("stopped", "walk2 result=%s; standing still" % res)
        return r

    def done(self, result, msg):
        d = self.tyd()
        if result is None:
            result = "near" if d < self.start_yd - 3 else "blocked"
        self.result, self.msg = result, msg
        return result


def final_pos(ex, run, log):
    """Read-only hud at the end so the MMPATH line carries the real last position (danger / stopped too)."""
    if os.path.exists(STOP_FILE):
        return
    try:
        h = ex.hud()
        if h.get("pos"):
            if run.pos and dp.dist(dp.yd(h["pos"]), dp.yd(run.pos)) > 0.5:
                log("final hud: position %s (last known %s)" % (fmt(h["pos"]), fmt(run.pos)))
            run.pos = h["pos"]
            run.add_spine(run.pos)
    except Exception as e:      # noqa
        log("final hud failed (%s); pos= is the last walk2 position" % e)


def fmt(p):
    return "%.4f,%.4f" % (p[0], p[1]) if p else "-"


def write_spine(spine, outdir, stamp):
    path = os.path.join(outdir, "mmpath_spine_%s.txt" % stamp)
    with open(path, "w", encoding="ascii", newline="\n") as f:
        for p in spine:
            f.write("%.4f,%.4f\n" % (p[0], p[1]))
    return path


def read_spine(path):
    pts = []
    with open(path, encoding="ascii", errors="replace") as f:
        for ln in f:
            p = dp.pos_of(ln.strip())
            if p:
                pts.append(p)
    return pts


# ------------------------------------------------------------------ --back
def go_back(ex, hz, spine, log):
    """Walk the spine reversed; returns (result, msg, csvs, end pos). result back / stopped / danger."""
    probe = dp.Probe(ex, hz, "0", spine[0], log)
    csvs = []
    h = ex.hud()
    why = refuse_hud(h, hz)
    if why:
        return "refused", why, csvs, h.get("pos")
    here = dp.yd(h["pos"])
    path = [dp.yd(p) for p in reversed(spine)]
    k = min(range(len(path)), key=lambda i: dp.dist(path[i], here))
    pts = [q for q in path[k:] if dp.dist(q, here) > 0.7 or q is path[-1]]
    t0 = time.monotonic()
    calls = 0
    retried = False
    ex.return_jump = True
    try:
        while pts and dp.dist(here, path[-1]) > 1.0:
            if os.path.exists(STOP_FILE):
                raise dp.Stop("stopped", "STOP file present during the return")
            if calls >= BACK_MAX_CALLS or time.monotonic() - t0 > BACK_MAX_SECONDS:
                break
            chunk = pts[:BACK_CHUNK]
            prev = here
            for n, q in enumerate(chunk):
                why = hz.return_bad(prev, q, 1.0 if n == 0 else 0.0)
                if why:
                    return "stopped", "return path closed (%s) toward %s" % (why, fmt(dp.mp(q))), csvs, dp.mp(here)
                prev = q
            calls += 1
            route = [(dp.mp(here)[0], dp.mp(here)[1], "run")]
            for n, q in enumerate(chunk):
                m = dp.mp(q)
                route.append((m[0], m[1], "run narrow" + (" stop" if n == len(chunk) - 1 else "")))
            r = ex.walk(route, 40, None)
            if r.get("csv") is not None:
                csvs.append(r["csv"])
            log("back: walk2 %s idx=%s/%s pos=%s" % (r.get("result"), r.get("idx"), r.get("n"), fmt(r.get("pos"))))
            try:
                probe.check_flags(r, "back")
            except dp.Budget:
                pass
            if r.get("pos"):
                here = dp.yd(r["pos"])
            if r.get("result") in dp.STOP_WALK:
                raise dp.Stop("stopped", "back: walk2 result=%s" % r.get("result"))
            if r.get("result") == "arrived" and dp.dist(here, chunk[-1]) <= 1.0:
                pts = pts[len(chunk):]
                continue
            if retried:
                break
            retried = True
            time.sleep(2.0)
            k = min(range(len(pts)), key=lambda i: dp.dist(pts[i], here))
            pts = pts[k:]
    finally:
        ex.return_jump = False
    h = ex.hud()
    if h.get("pos"):
        here = dp.yd(h["pos"])
    return "back", "%.1f yd from the spine start" % dp.dist(here, path[-1]), csvs, dp.mp(here)


# ------------------------------------------------------------------ main
def wait_barwatch(limit_s=15):
    """BARWATCH_STOP is already there: wait until barwatch.exe has left tasklist (as hand_1126/h.sh)."""
    for _ in range(limit_s + 1):
        if not dp.barwatch_running():
            return True
        time.sleep(1.0)
    return False


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--npc")
    ap.add_argument("--to", nargs=2, type=float)
    ap.add_argument("--back", default=None, help="spine file to walk back")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--shot", default=None)
    ap.add_argument("--pos", nargs=2, type=float)
    ap.add_argument("--mode", choices=("in", "out"), default=None)
    ap.add_argument("--max-seconds", type=float, default=MAX_SECONDS)
    ap.add_argument("--max-walks", type=int, default=MAX_WALKS)
    ap.add_argument("--stop-yd", type=float, default=STOP_YD)
    ap.add_argument("--debug-dir", default=None)
    ap.add_argument("--no-hazards", action="store_true", help="(dry tests) skip doorprobe.load_hazards")
    ap.add_argument("--outdir", default=None)
    a = ap.parse_args(argv)
    a.max_seconds = min(a.max_seconds, MAX_SECONDS)
    a.max_walks = min(a.max_walks, MAX_WALKS)
    a.stop_yd = max(2.0, a.stop_yd)
    with open(os.path.join(dp.DATA, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    outdir = a.outdir or os.path.normpath(os.path.join(WOWHELPER, cfg.get("outdir", "..\\logs\\nav2")))
    a.debug_dir = a.debug_dir or outdir
    stamp = time.strftime("%H%M%S")
    logf = None
    if not a.dry:
        logf = open(os.path.join(outdir, "mmpath_%s.txt" % stamp), "a", encoding="utf-8", newline="\n")

    def log(s):
        line = "%s %s" % (time.strftime("%H:%M:%S"), s)
        print(line)
        sys.stdout.flush()
        if logf:
            logf.write(line + "\n")
            logf.flush()

    t_start = time.monotonic()
    try:
        import signal
        if hasattr(signal, "SIGBREAK"):
            signal.signal(signal.SIGBREAK, signal.default_int_handler)
    except (ImportError, ValueError):
        pass
    st = {"result": "refused", "pos": None, "tyd": None, "walks": 0, "csv": [], "spine": "-", "msg": "", "back": None}
    touched = False
    run = None
    try:
        if Image is None:
            st["msg"] = "Pillow (PIL) is not installed"
            return 2
        # ---------------- back
        if a.back:
            spine = read_spine(a.back)
            if len(spine) < 2:
                st["msg"] = "spine file has fewer than 2 points"
                return 2
            if a.dry:
                st["result"], st["msg"] = "dry", "would walk %d spine points back to %s" % (len(spine), fmt(spine[0]))
                return 0
            mid = spine[len(spine) // 2]
            far = max(dp.dist(dp.yd(p), dp.yd(mid)) for p in spine)
            dp.LOAD_BOX_YD = max(45.0, far + 10)
            hz = dp.load_hazards(dp.yd(mid), log=log)
            if os.path.exists(STOP_FILE):
                st["result"], st["msg"] = "stopped", "STOP file present"
                return 3
            touched = not os.path.exists(BARWATCH_STOP)
            open(BARWATCH_STOP, "a").close()
            if not wait_barwatch():
                st["msg"] = "barwatch.exe still running 15 s after BARWATCH_STOP"
                return 3
            ex = MMExecutor(cfg, outdir, log, outdir)
            res, msg, csvs, end = go_back(ex, hz, spine, log)
            st.update(result=res, msg=msg, csv=csvs, pos=end, spine=a.back)
            st["back"] = 1 if (end and dp.dist(dp.yd(end), dp.yd(spine[0])) <= BACK_OK_YD) else 0
            return 0 if st["back"] else 1
        # ---------------- target
        if a.npc:
            tg = dp.load_target(a.npc)
            if tg is None:
                st["msg"] = "npc %s not in targets.tsv" % a.npc
                return 2
            target = (tg["x"], tg["y"])
            log("target npc %s %s at %.4f,%.4f" % (a.npc, tg["name"], target[0], target[1]))
        elif a.to:
            target = (a.to[0], a.to[1])
        else:
            st["msg"] = "give --npc <id> or --to X Y"
            return 2
        # ---------------- dry
        if a.dry:
            if not (a.shot and a.pos and a.mode):
                st["msg"] = "--dry needs --shot, --pos and --mode"
                return 2
            pos = (a.pos[0], a.pos[1])
            hz = None
            if not a.no_hazards:
                mid = dp.mp(((dp.yd(pos)[0] + dp.yd(target)[0]) / 2, (dp.yd(pos)[1] + dp.yd(target)[1]) / 2))
                dp.LOAD_BOX_YD = max(45.0, dp.dist(dp.yd(pos), dp.yd(target)) / 2 + 55)
                hz = dp.load_hazards(dp.yd(mid), log=log)
            mm = MiniMap(Image.open(a.shot), a.mode)
            log("classes (raw): %s" % mm.histogram(True))
            log("classes (smoothed, centre filled %s): %s" % (CLASS_NAMES[mm.centre_cls], mm.histogram(False)))
            pl = plan_route(mm, pos, target, hz, [], a.stop_yd, log)
            dbg = debug_picture(mm, pl, os.path.join(a.debug_dir, "mmpath_%s_class.png" % stamp))
            log("plan: %s (%.1f s) counts %s" % (pl.msg, getattr(pl, "seconds", 0), pl.counts))
            for w in pl.waypoints:
                log("   wp %.4f,%.4f  %.1f yd from the start, %.1f yd from the target"
                    % (w[0], w[1], dp.dist(dp.yd(w), dp.yd(pos)), dp.dist(dp.yd(w), dp.yd(target))))
            if pl.goal_px is not None:
                log("goal pixel %s, %.1f yd from the target" % (fmt(pl.goal_map), pl.goal_target_yd))
            log("debug picture %s" % dbg)
            end = pl.waypoints[-1] if pl.waypoints else pos
            st.update(result="dry", pos=end, tyd=dp.dist(dp.yd(end), dp.yd(target)),
                      msg=pl.msg + "; wp=" + (" ".join("%.4f,%.4f" % w for w in pl.waypoints) or "-"))
            return 0
        # ---------------- live
        if os.path.exists(STOP_FILE):
            st["result"], st["msg"] = "stopped", "STOP file present"
            return 3
        touched = not os.path.exists(BARWATCH_STOP)
        open(BARWATCH_STOP, "a").close()
        if not wait_barwatch():
            st["msg"] = "barwatch.exe still running 15 s after BARWATCH_STOP"
            return 3
        ex = MMExecutor(cfg, outdir, log, outdir)
        hw = None
        for s in cfg.get("prefix_steps") or []:
            if s.startswith("navchar:"):
                hw = s.split(":", 1)[1]
        h = ex.hud()
        if not h.get("pos"):
            st["result"], st["msg"] = "stopped", "first hud gave no position"
            return 3
        P, T = dp.yd(h["pos"]), dp.yd(target)
        dp.LOAD_BOX_YD = max(45.0, dp.dist(P, T) / 2 + 55)
        hz = dp.load_hazards(((P[0] + T[0]) / 2, (P[1] + T[1]) / 2), log=log)
        run = Run(ex, hz, target, log, a, outdir, hw)
        try:
            run.run()
        except dp.Stop as e:
            run.result, run.msg = e.result, e.msg
        except Exception as e:      # noqa: a bug after moving: still read where the character is (below)
            run.result, run.msg = "stopped", "internal error %s: %s" % (type(e).__name__, e)
        final_pos(ex, run, log)
        st.update(result=run.result, msg=run.msg)
        return 0 if run.result in ("arrived", "near") else 1
    except KeyboardInterrupt:
        st["result"], st["msg"] = "stopped", "KeyboardInterrupt (check the game for a held key)"
        return 3
    except Exception as e:      # noqa: any bug ends here, standing still
        st["result"], st["msg"] = "stopped", "internal error %s: %s" % (type(e).__name__, e)
        return 3
    finally:
        if touched:
            try:
                os.remove(BARWATCH_STOP)
            except OSError:
                pass
        if run is not None:
            st["walks"], st["csv"] = run.walks, run.csvs
            st["pos"] = run.pos
            if run.pos:
                st["tyd"] = run.tyd()
            if run.spine:
                try:
                    st["spine"] = write_spine(run.spine, outdir, run.stamp)
                except OSError as e:
                    st["msg"] += "; spine not written (%s)" % e
        line = "MMPATH result=%s pos=%s target_yd=%s walks=%d csv=%s spine=%s seconds=%.0f%s msg=%s" % (
            st["result"], fmt(st["pos"]), "%.1f" % st["tyd"] if st["tyd"] is not None else "-", st["walks"],
            ",".join(str(c) for c in st["csv"]) or "-", st["spine"], time.monotonic() - t_start,
            " back=%d" % st["back"] if st["back"] is not None else "", st["msg"].replace("\n", " "))
        log(line)
        if logf:
            logf.close()


if __name__ == "__main__":
    sys.exit(main())
