"""approach_core.py - (approach r1.1, talk3, 2026-11-27, written offline, NEVER RUN LIVE; r1 = wowhelper_dev/approach)
the decisions of the continuous approach to an NPC: plan one short move on a patch of the 3D walk grid, judge the
executor's answers, compose the line the talk scripts print. Standard library only (no numpy); no keys, no executor:
approach.py and approach_lib.sh do the I/O.

Order of the account owner, 2026-11-27 01:55 (zh-TW, "do not walk step by step when approaching"): when the character
has to get closer to an NPC: ONE continuous move to talking range and then the key (executor round 23:
navset:softwatch + navset:softkey:1 end walk2 with result=softseen the moment the NPC is the soft target on two
frames, and press).

r1.1 changes against r1 (wowhelper_dev/talk3/PLAN_talk3.md section 3, CRITIQUE_talk3.md):
  A1   stage C retry (soft_err) and the F2 turn start from the press line's pos= (read after the coast), not from the
       walk2 stop frame; the press position joins the trail when it lies 0.3 yd or more past the stop (N8)
  A2   way_points keeps the whole trail (no maxpts); points dropped only where the grid proves the chord free (S3)
  A3   owner rule 1: every point is "run" unless it lies within WALK_R (2.85 yd in the route file's 17.7 / 11.8 frame,
       S4) of BOTH the caller's NPC position and the database position (S5); the last segment is split ON that circle
  A4   owner rules 2 and 3: a candidate route with a hard vertex (narrow corner > 40 deg), two opposite bends closer
       than 4.55 yd (0.5 s at 9.1 yd/s) or a predicted stop-turn is not walked; corners are first rounded with arc
       points when the grid allows (the shape of the route, not the pace); none left -> no_rule_route (reported; a
       turn and a press where it stands, never a move: S6)
  A5   act "soft" (code 5: no more sends to this NPC, the caller walks its way back): combat, nohud / noexec of the
       lib; everything else that stops stays act "stop" (code 4); moving after the lib's 0.6 s re-read is code 4 (S2)
  A7   keep-away polygons get the 0.6 yd body margin
  A8   multi-floor start: no_link / near_wall / ddrop < 1 on another floor of the start column also refuse
  A9   the trail carries the NPC id of each point (x,y@id) and break marks "|" (the lib adds one after a fallback)
Flow per NPC (step()):
  start   pre-check of the hud line (flags, validity / control bits, edit box, the owner moving the character)
          soft target already this NPC -> "softwait:<id>:1" (press, no move)           stage A
          else plan():
            face (no move)  NPC within FACE_YD, nostep area, doubtful position, or no rule-shaped route (S6)
                            -> "face2:<b>:5;softwait:<id>:2"                              stage F
            move            one route on the grid patch (<= 4 segments, <= min(12, 1.5 d + 1) yd), run, walking only
                            inside WALK_R of the NPC, last point tol=0.9 and no stop flag
                            -> "navset:stalljump:0;navset:verifyrunend:0;navset:softwatch:<id>;navset:softkey:1;
                                walk2:<file>:<s>"                                         stage C
            still           no rule-shaped route and no soft target after the turn: one interact2 with 0 steps and
                            0 sight (no move) -> act "still" (the lib runs it and returns 0 or 6)
            fallback        no patch, start floor unknown, keep-away, too far ... (the caller runs its OLD lines)
  after   judge(): window -> done (code 0); arrived without the soft target -> one face2 + softwait (stage F2);
          soft_lost -> face2 + softwait; soft_err -> one grid-checked move of <= 1.5 yd toward the NPC (stage C2);
          stall / offroute / ... -> fallback; combat -> soft (5); dead / falling / edit box / ... -> stop (4).
At most 2 moves (C and C2) and 1 retry per NPC; every executor call is bounded.
"""
import base64
import gzip
import json
import math
import os
import re
import time

# ---------------------------------------------------------------- constants
SX_W, SY_W = 17.374999, 11.583333   # yd per map unit (walkmesh.py map_to_world): the grid's own frame
SX_R, SY_R = 17.7, 11.8             # yd per map unit of the route files ("scale 17.7 11.8"): walk2, rules_check (S4)
P_STEP = 0.9
DI = (1, 1, 0, -1, -1, -1, 0, 1)
DJ = (0, 1, 1, 1, 0, -1, -1, -1)

DROP_PATH = 2.5        # yd from a drop edge: path cells (critique M3: >= walk2's 2.5 yd narrow corridor)
DROP_STAND = 2.0       # yd: the stand
WALL_MIN = 0.6         # yd from a wall / counter edge
WALL_SOFT = 1.0        # below this a path cell costs a little more
FACE_YD = 4.5          # NPC this near: turn and wait, no move (windows opened at 4.1-5.5 yd on 2026-11-26)
START_MAX = 13.0       # NPC further than this from the character: no approach (fallback)
MAX_LEN = 12.0         # yd of route at most
BAND_NEAR = (2.5, 3.5)     # stand distance to the NPC, preferred (S2: end at 3-3.5 yd)
BAND_WIDE = (2.0, 4.5)     # ... when no stand of the preferred band can be reached
NOTHING_MOVE_YD = 8.0  # quest-only "nothing" NPC: move only when further than this (S9) ...
NOTHING_BAND = (5.0, 6.0)  # ... and stop this far from him
POS_DISAGREE_YD = 3.0  # the caller's x,y and the patch's position differ more: no move (S5)
HINT_DISAGREE_DEG = 45.0   # the look's bearing and the bearing to x,y differ more: no move
WALK_R = 2.85          # owner rule 1 (3.0 yd) with a margin, in the route-file frame (critique S4)
WALK_MIN_LEN = 0.4     # a walking stretch shorter than this is run (no split point)
RETRY_MOVE_MAX = 1.5   # the soft_err retry move
MIN_NPC_YD = 2.0       # never plan closer than this to the NPC
MAX_SEGS = 4
CAND_EVAL = 8          # stands evaluated after the grid search (the cheapest ones)
END_DEV_W = 0.04       # yd of route per degree between the last segment and the bearing to the NPC (S2)
OWNER_YD = 1.5         # the character moved this far since our last call: the owner moved it (S8)
OWNER_DEG = 10.0       # ... or turned this much
PREV_YD = 1.5          # --prev / ctx point accepted within this of the hud position
BODY_YD = 0.6          # keep-away shapes are widened by this (the body; polygons too since r1.1, A7)
# owner rules 2 and 3 as walk2 executes a route file (ported from wowhelper_dev/rules_check/rules_check.py, which
# took them from WowHelperNav.cs Prepare() 2246-2258 / Walk2Core 3112-3184; route-file frame)
RUN_V = 9.1            # yd/s, hunter with the speed aspect
REV_MS = 500.0         # rule 2
REV_YD = RUN_V * REV_MS / 1000.0     # 4.55 yd between opposite bends
BEND_DEG = 8.0
BEND_MERGE_YD = 1.0
CALM_TOL, CALM_TOL_N = 0.3, 0.2
TOL_RUN, TOL_WALK = 0.6, 0.3
CORNER_RUN, CORNER_WALK, CORNER_NARROW = 50.0, 75.0, 40.0
STOPTURN_RUN, STOPTURN_WALK = 50.0, 70.0
LOOK_RUN, LOOK_WALK, LOOK_NARROW = 3.0, 1.5, 1.0
ROUND_MAX_DEG = 34.0   # an arc point turns at most this (a narrow corner above 40 deg is a hard vertex)
ROUND_RADII = (2.0, 1.5, 1.0, 0.7)   # yd, tried in this order when a corner is rounded
# flags1 bits (WowHelperNav.cs F1*): combat 4, dead 5, ghost 6, swim 7, submerged 8, falling 9, mounted 11,
# taxi 12, flying 13, moving 14 (critique S8)
BAD_FLAGS = {0x10: "combat", 0x20: "dead", 0x40: "ghost", 0x80: "swimming", 0x100: "submerged",
             0x200: "falling", 0x800: "mounted", 0x1000: "taxi", 0x2000: "flying", 0x4000: "moving"}
NEED_FLAGS = {0x1: "pos", 0x2: "facing", 0x4: "world"}   # POS_VALID, FACING_VALID, WORLD_VALID (F1 0..2)
F1_CONTROL = 0x20000   # FULL_CONTROL (F1 17): clear = stunned, feared, charmed, cut-scene
SOFT_WORDS = ("combat",)   # A5: words that end this NPC but let the caller walk its way back (code 5)
CLOSED_KINDS = ("circle", "field", "avoid", "wcircle", "poly", "wpoly")
# walk2 words after which the character is fine (NavEndRunWanted) or nothing was walked: the old lines may run
WALK_BENIGN = ("stall", "offroute", "timeout", "waterahead", "voidahead", "edgeahead", "levelchange", "nojump",
               "slowcapture", "notexact", "toofar", "badroute")
FACE_OK = ("ok", "notexact")

RX_WORD = re.compile(r"[^A-Za-z0-9_]+")


def word(s):
    w = RX_WORD.sub("_", str(s or "")).strip("_")
    return w or "none"


# ---------------------------------------------------------------- geometry
def map_to_world(mx, my):
    return -7995.8333 - my * SY_W, 1722.9166 - mx * SX_W


def world_to_map(wx, wy):
    return (1722.9166 - wy) / SX_W, (-7995.8333 - wx) / SY_W


def yd(a, b):
    return math.hypot((a[0] - b[0]) * SX_W, (a[1] - b[1]) * SY_W)


def yd_r(a, b):
    """yards in the route-file frame (17.7 / 11.8): every owner-rule distance (critique S4)"""
    return math.hypot((a[0] - b[0]) * SX_R, (a[1] - b[1]) * SY_R)


def bearing(a, b):
    """heading from map point a to b: 0 = east, 90 = south (the executor's convention)"""
    h = math.degrees(math.atan2((b[1] - a[1]) * SY_W, (b[0] - a[0]) * SX_W))
    return h % 360.0


def angdiff(a, b):
    d = (a - b) % 360.0
    return min(d, 360.0 - d)


def norm180(a):
    a = math.fmod(a, 360.0)
    if a <= -180.0:
        a += 360.0
    elif a > 180.0:
        a -= 360.0
    return a


def fmt_xy(p):
    return "%.4f,%.4f" % (p[0], p[1])


def parse_xy(s):
    try:
        a, b = str(s).split(",")[:2]
        return float(a), float(b)
    except (ValueError, AttributeError):
        return None


def parse_xyz(s):
    try:
        t = [float(v) for v in str(s).split(",")]
        return (t[0], t[1], t[2]) if len(t) >= 3 else None
    except (ValueError, AttributeError):
        return None


# ---------------------------------------------------------------- patch
class Patch(object):
    def __init__(self, d):
        self.d = d
        self.id = int(d["id"])
        self.c = float(d["cell"])
        self.x0, self.y0 = float(d["x0"]), float(d["y0"])
        self.ci, self.cj = int(d["ci"]), int(d["cj"])
        self.menu_xy = tuple(d["menu_xy"])
        self.db_xy = tuple(d["db_xy"]) if d.get("db_xy") else None
        self.npc_z = float(d["npc_z"])
        self.stand_kind = d.get("stand_kind", "none")
        self.N = [tuple(n) for n in d["nodes"]]
        self.cell = {}
        for k, n in enumerate(self.N):
            self.cell.setdefault((n[0], n[1]), []).append(k)

    @staticmethod
    def load(path):
        with gzip.open(path, "rb") as f:
            return Patch(json.loads(f.read().decode("ascii")))

    def z(self, k):
        return self.N[k][2]

    def ddrop(self, k):
        return self.N[k][4]

    def dwall(self, k):
        return self.N[k][5]

    def stacked(self, k):
        return self.N[k][6]

    def is_stand(self, k):
        return self.N[k][7] == 1

    def cell_of_map(self, mx, my):
        wx, wy = map_to_world(mx, my)
        i = int(math.floor((wx - self.x0) / self.c))
        j = int(math.floor((wy - self.y0) / self.c))
        return i - self.ci, j - self.cj

    def map_of(self, k):
        n = self.N[k]
        wx = self.x0 + (self.ci + n[0] + 0.5) * self.c
        wy = self.y0 + (self.cj + n[1] + 0.5) * self.c
        return world_to_map(wx, wy)

    def nodes_at(self, di, dj):
        return self.cell.get((di, dj), [])

    def nbr(self, k, d):
        n = self.N[k]
        if not ((n[3] >> d) & 1):
            return -1
        best, bd = -1, 0.0
        for q in self.nodes_at(n[0] + DI[d], n[1] + DJ[d]):
            dz = abs(self.N[q][2] - n[2])
            if dz <= P_STEP and (best < 0 or dz < bd):
                best, bd = q, dz
        return best

    def step_to(self, k, di, dj):
        """the node linked from k into the adjacent cell (di, dj), or -1"""
        n = self.N[k]
        for d in range(8):
            if n[0] + DI[d] == di and n[1] + DJ[d] == dj:
                return self.nbr(k, d)
        return -1


def load_patch(datadir, nid):
    p = os.path.join(datadir, "p_%d.json.gz" % int(nid))
    if not os.path.exists(p):
        return None
    try:
        return Patch.load(p)
    except (OSError, ValueError, KeyError):
        return None


# ---------------------------------------------------------------- tables
def read_tsv(path):
    rows = []
    if not path or not os.path.exists(path):
        return rows
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        lines = f.read().split("\n")
    head = None
    for ln in lines:
        ln = ln.rstrip("\r")
        if not ln.strip() or ln.startswith("#"):
            continue
        cells = ln.split("\t")
        if head is None:
            head = [h.strip() for h in cells]
            continue
        cells += [""] * (len(head) - len(cells))
        rows.append(dict(zip(head, cells)))
    return rows


def fnum(s):
    try:
        v = float(str(s).strip())
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) != float("inf") else None


def read_nogo(path):
    """nogo.tsv -> (closed shapes, nostep circles, levels circles); circle = (mx, my, r_yd), poly = [(mx, my)..]"""
    closed, nostep, levels = [], [], []
    for r in read_tsv(path):
        kind = (r.get("kind") or "").strip()
        nums = [fnum(t) for t in (r.get("coords") or "").split()]
        if not nums or any(v is None for v in nums):
            continue
        if kind == "nostep" and len(nums) == 3:
            nostep.append(("circle", tuple(nums)))
        elif kind == "levels" and len(nums) == 3:
            levels.append(("circle", tuple(nums)))
        elif kind in CLOSED_KINDS:
            if len(nums) == 3 and kind in ("circle", "field", "avoid", "wcircle"):
                closed.append(("circle", tuple(nums), kind))
            elif len(nums) >= 6 and len(nums) % 2 == 0:
                closed.append(("poly", list(zip(nums[0::2], nums[1::2])), kind))
    return closed, nostep, levels


def read_blocks(path):
    out = []
    for r in read_tsv(path):
        mx, my, rad = fnum(r.get("mapx")), fnum(r.get("mapy")), fnum(r.get("radius_yd"))
        if mx is None or my is None or rad is None or rad <= 0:
            continue
        out.append((mx, my, fnum(r.get("z")), rad, r.get("why", "")))
    return out


def read_nothing(path):
    s = set()
    for r in read_tsv(path):
        if (r.get("class") or "").strip() == "nothing":
            try:
                s.add(int(r.get("npc_id", "")))
            except ValueError:
                pass
    return s


def menu_xy(npcs_path, nid):
    for r in read_tsv(npcs_path):
        if r.get("map_id", "").strip() == "1453" and r.get("npc_id", "").strip() == str(nid):
            x, y = fnum(r.get("x")), fnum(r.get("y"))
            if x is not None and y is not None:
                return (x, y)
    return None


def in_poly(px, py, poly):
    inside = False
    n = len(poly)
    for a in range(n):
        x1, y1 = poly[a]
        x2, y2 = poly[(a + 1) % n]
        if (y1 > py) != (y2 > py):
            xin = (x2 - x1) * (py - y1) / (y2 - y1) + x1
            if px < xin:
                inside = not inside
    return inside


def seg_point_yd(p, a, b):
    """distance in yd (grid frame) from map point p to the segment a-b"""
    ax, ay = a[0] * SX_W, a[1] * SY_W
    bx, by = b[0] * SX_W, b[1] * SY_W
    px, py = p[0] * SX_W, p[1] * SY_W
    vx, vy = bx - ax, by - ay
    l2 = vx * vx + vy * vy
    t = 0.0 if l2 < 1e-12 else max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / l2))
    return math.hypot(px - (ax + vx * t), py - (ay + vy * t))


def shape_hit(sh, p, extra=0.0):
    if sh[0] == "circle":
        mx, my, r = sh[1]
        return yd(p, (mx, my)) <= r + extra
    poly = sh[1]
    if in_poly(p[0], p[1], poly):
        return True
    if extra > 0:
        # A7 (review note): the body margin for polygons too
        n = len(poly)
        for a in range(n):
            if seg_point_yd(p, poly[a], poly[(a + 1) % n]) <= extra:
                return True
    return False


# ---------------------------------------------------------------- the planning context
class Env(object):
    """what plan() needs besides the patch: live tables and the start"""

    def __init__(self, nogo=((), (), ()), blocks=(), nothing=(), npc_row_xy=None):
        self.closed, self.nostep, self.levels = nogo
        self.blocks = list(blocks)
        self.nothing = set(nothing)
        self.npc_row_xy = npc_row_xy


def closed_nodes(pt, env, stand_cands=()):
    """node -> reason for nodes closed by keep-away shapes (+ body) and learned blocks (S6: every block, except that a
    block covering a stand candidate does not close that stand node itself)"""
    out = {}
    sc = set(stand_cands)
    for k in range(len(pt.N)):
        p = pt.map_of(k)
        for sh in env.closed:
            if shape_hit(sh, p, BODY_YD):
                out[k] = "keepaway_" + sh[2]
                break
        if k in out:
            continue
        for (bx, by, bz, br, why) in env.blocks:
            if yd(p, (bx, by)) <= br + 0.3 and (bz is None or abs(bz - pt.z(k)) <= 1.5):
                if k not in sc:
                    out[k] = "learned_block"
                break
    return out


def start_floor(pt, s, prev=None, ctx_z=None):
    """(node, zsrc, candidates) for the hud position s. zsrc: prev | ctx | unique | multi; node -1 when no floor"""
    di, dj = pt.cell_of_map(s[0], s[1])
    cands = list(pt.nodes_at(di, dj))
    if not cands:
        for ddi in (-1, 0, 1):
            for ddj in (-1, 0, 1):
                cands += pt.nodes_at(di + ddi, dj + ddj)
    if not cands:
        return -1, "none", []
    zs = sorted(set(round(pt.z(k), 1) for k in cands))
    groups = []
    for z in zs:
        if groups and z - groups[-1][-1] <= 1.0:
            groups[-1].append(z)
        else:
            groups.append([z])
    if prev is not None and yd(s, prev[:2]) <= PREV_YD:
        k = min(cands, key=lambda q: abs(pt.z(q) - prev[2]))
        if abs(pt.z(k) - prev[2]) <= 1.0:
            return k, "prev", cands
    if ctx_z is not None:
        k = min(cands, key=lambda q: abs(pt.z(q) - ctx_z))
        if abs(pt.z(k) - ctx_z) <= 1.5:
            return k, "ctx", cands
    if len(groups) == 1:
        k = min(cands, key=lambda q: (abs(pt.z(q) - pt.npc_z), yd(pt.map_of(q), s)))
        if pt.stacked(k):
            # another floor 1.5..20 yd above / below that the patch does not hold (outside its height band): the
            # character may stand on it and the line there is not checked
            return k, "stacked_unverified", cands
        return k, "unique", cands
    k = min(cands, key=lambda q: (abs(pt.z(q) - pt.npc_z), yd(pt.map_of(q), s)))
    return k, "multi", cands


def seg_walk(pt, a_xy, k0, b_xy, closed, end_drop, allow_start_cell=True, step=0.1):
    """follow the straight line a -> b on the grid from node k0 (the floor at a). Returns (ok, why, end node,
    min ddrop, samples [(mx, my, z)]). Every cell crossed must be linked from the previous one, open, and keep the
    margins (drop DROP_PATH, the last cell end_drop; wall WALL_MIN); the start cell is exempt."""
    L = yd(a_xy, b_xy)
    n = max(1, int(math.ceil(L / step)))
    cur = k0
    c0 = (pt.N[k0][0], pt.N[k0][1])
    mind = 99.0
    samples = [(a_xy[0], a_xy[1], pt.z(k0))]
    cend = pt.cell_of_map(b_xy[0], b_xy[1])
    for s in range(1, n + 1):
        t = s / float(n)
        p = (a_xy[0] + (b_xy[0] - a_xy[0]) * t, a_xy[1] + (b_xy[1] - a_xy[1]) * t)
        di, dj = pt.cell_of_map(p[0], p[1])
        cn = pt.N[cur]
        if (di, dj) != (cn[0], cn[1]):
            if max(abs(di - cn[0]), abs(dj - cn[1])) > 1:
                return False, "jump_cells", cur, mind, samples
            nx = pt.step_to(cur, di, dj)
            if nx < 0:
                return False, "no_link", cur, mind, samples
            cur = nx
            last = (di, dj) == cend
            if not (allow_start_cell and (di, dj) == c0):
                if cur in closed:
                    return False, closed[cur], cur, mind, samples
                need = end_drop if last else DROP_PATH
                if pt.ddrop(cur) < need:
                    return False, "near_drop", cur, mind, samples
                if pt.dwall(cur) < WALL_MIN:
                    return False, "near_wall", cur, mind, samples
                mind = min(mind, pt.ddrop(cur))
            samples.append((p[0], p[1], pt.z(cur)))
    if not samples or samples[-1][:2] != b_xy:
        samples.append((b_xy[0], b_xy[1], pt.z(cur)))
    return True, "ok", cur, mind, samples


def walk_pts(pt, pts, k0, closed):
    """seg_walk over a whole polyline from node k0; the last segment ends with DROP_STAND. (ok, why, samples, end)"""
    cur = k0
    smp = []
    for a in range(len(pts) - 1):
        last = a == len(pts) - 2
        okk, why, cur, mind, s = seg_walk(pt, pts[a], cur, pts[a + 1], closed, DROP_STAND if last else DROP_PATH)
        if not okk:
            return False, why, smp, cur
        smp += s if not smp else s[1:]
    return True, "ok", smp, cur


def dijkstra(pt, k0, goals, closed, lmax):
    """grid Dijkstra from k0 over passable nodes up to the length limit; path cells keep the margins (goal nodes may
    be nearer a drop: DROP_STAND). Returns (dist, prev)"""
    import heapq
    ok = {}

    def passable(k):
        if k == k0:
            return True
        if k in ok:
            return ok[k]
        r = (k not in closed) and pt.dwall(k) >= WALL_MIN and (pt.ddrop(k) >= DROP_PATH or
                                                                 (k in goals and pt.ddrop(k) >= DROP_STAND))
        ok[k] = r
        return r

    dist = {k0: 0.0}
    prev = {}
    h0 = [(0.0, k0)]
    limit = lmax * 1.15 + 0.6
    while h0:
        du, u = heapq.heappop(h0)
        if du > dist[u] + 1e-9:
            continue
        for d in range(8):
            v = pt.nbr(u, d)
            if v < 0 or not passable(v):
                continue
            dl = pt.c * (1.41421356 if d & 1 else 1.0)
            dz = pt.z(v) - pt.z(u)
            w = math.sqrt(dl * dl + dz * dz)
            if pt.dwall(v) < WALL_SOFT:
                w *= 1.3
            nd = du + w
            if nd > limit:
                continue
            if nd < dist.get(v, 1e18) - 1e-9:
                dist[v] = nd
                prev[v] = u
                heapq.heappush(h0, (nd, v))
    return dist, prev


def path_to(prev, k0, k):
    path = [k]
    while path[-1] != k0:
        path.append(prev[path[-1]])
    path.reverse()
    return path


def pull(pt, s_xy, k0, path, closed):
    """string-pull the grid path from the hud position: greedy farthest safe straight segments.
    Returns (points [(mx,my)], samples, why)"""
    pts = [s_xy]
    samples = []
    cur_xy, cur_k, i = s_xy, k0, 0
    last = len(path) - 1
    guard = 0
    while i < last:
        guard += 1
        if guard > 50:
            return None, None, "pull_loop"
        found = None
        for j in range(last, i, -1):
            b = pt.map_of(path[j])
            okk, why, endk, mind, smp = seg_walk(pt, cur_xy, cur_k, b, closed,
                                                 DROP_STAND if j == last else DROP_PATH)
            if okk and endk == path[j]:
                found = (j, b, smp)
                break
            if okk and abs(pt.z(endk) - pt.z(path[j])) <= 0.5 and \
                    (pt.N[endk][0], pt.N[endk][1]) == (pt.N[path[j]][0], pt.N[path[j]][1]):
                found = (j, b, smp)
                break
        if found is None:
            # two linked path cells (both passed the margins in the grid search): the straight line between their
            # centres may touch a corner cell that is nearer an edge; the step itself is one grid link
            if i + 1 <= last and pt.step_to(cur_k, pt.N[path[i + 1]][0], pt.N[path[i + 1]][1]) == path[i + 1]:
                b = pt.map_of(path[i + 1])
                found = (i + 1, b, [(cur_xy[0], cur_xy[1], pt.z(cur_k)), (b[0], b[1], pt.z(path[i + 1]))])
            else:
                return None, None, "pull_failed"
        j, b, smp = found
        pts.append(b)
        samples += smp if not samples else smp[1:]
        cur_xy, cur_k, i = b, path[j], j
    return pts, samples, "ok"


def corners(pts):
    out = []
    for a in range(1, len(pts) - 1):
        b1 = bearing(pts[a - 1], pts[a])
        b2 = bearing(pts[a], pts[a + 1])
        out.append(angdiff(b1, b2))
    return out


def route_len(pts):
    return sum(yd(pts[a], pts[a + 1]) for a in range(len(pts) - 1))


# ---------------------------------------------------------------- owner rule 1: the pace (A3)
def npc_far(p, gl):
    """distance (route frame) to the farther of the NPC positions gl: walking is allowed only inside all circles"""
    return max(yd_r(p, g) for g in gl)


def pace_points(pts, gl, cycle_ms=None):
    """[(mx, my, flags)] for the route file (owner rule 1, A3): first point "run" (the hud position, as h.sh walk
    writes it), every other point "run narrow"; only a stretch inside WALK_R of every NPC position in gl is walked:
    the last segment is split ON that circle (collinear, so no hard vertex) and the last point is "walk narrow
    tol=0.9"; a last point outside the circle is "run narrow tol=0.9". No stop flag (critique S3 of r1).
    cycle_ms is ignored since r1.1 (r1 walked whole routes at a low frame rate: rule 1 forbids it).
    Returns (points, walk_yd)."""
    out = [(pts[0][0], pts[0][1], "run")]
    body = list(pts[1:])
    b = pts[-1]
    a = pts[-2]
    walk_yd = 0.0
    if npc_far(b, gl) <= WALK_R:
        if npc_far(a, gl) <= WALK_R:
            sp = None               # the whole last segment is inside (an intersection of discs is convex)
            walk_yd = yd_r(a, b)
        else:
            lo, hi = 0.0, 1.0       # a outside, b inside: the boundary on a-b by bisection
            for _ in range(40):
                mid = (lo + hi) / 2.0
                q = (a[0] + (b[0] - a[0]) * mid, a[1] + (b[1] - a[1]) * mid)
                if npc_far(q, gl) <= WALK_R:
                    hi = mid
                else:
                    lo = mid
            sp = (a[0] + (b[0] - a[0]) * hi, a[1] + (b[1] - a[1]) * hi)
            walk_yd = yd_r(sp, b)
        if walk_yd < WALK_MIN_LEN:
            walk_yd = 0.0
        elif sp is not None:
            body = body[:-1] + [sp, b]
    for q, p in enumerate(body):
        lastp = q == len(body) - 1
        if lastp:
            fl = "walk narrow tol=0.9" if walk_yd > 0 else "run narrow tol=0.9"
        else:
            fl = "run narrow"
        out.append((p[0], p[1], fl))
    return out, walk_yd


# ---------------------------------------------------------------- owner rules 2 and 3: the shape (A4)
def _rpts(ppts):
    """route-file points -> dicts as rules_check.parse_route makes them"""
    out = []
    for (x, y, fl) in ppts:
        t = fl.split()
        d = dict(x=x, y=y, run="walk" not in t, narrow="narrow" in t, stop="stop" in t, jump="jump" in t, tol=None)
        for w in t:
            if w.startswith("tol="):
                d["tol"] = fnum(w[4:])
        out.append(d)
    return out


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _prepare_hard(R, P):
    n = len(P)
    out = []
    for i in range(n):
        p = R[i]
        corner = 0.0
        if 0 < i < n - 1:
            a1 = math.atan2(P[i][1] - P[i - 1][1], P[i][0] - P[i - 1][0])
            a2 = math.atan2(P[i + 1][1] - P[i][1], P[i + 1][0] - P[i][0])
            corner = abs(norm180(math.degrees(a2 - a1)))
        narrow = p["narrow"] or (i < n - 1 and R[i + 1]["narrow"])
        walkish = (not p["run"]) or (i < n - 1 and not R[i + 1]["run"])
        thr = CORNER_NARROW if narrow else (CORNER_WALK if walkish else CORNER_RUN)
        hard = i == n - 1 or ((not p["jump"]) and (p["stop"] or corner > thr))
        out.append(dict(corner=corner, thr=thr, hard=hard))
    return out


def _dp(P, idxs, eps_of):
    if len(idxs) <= 2:
        return list(idxs)
    a, b = P[idxs[0]], P[idxs[-1]]
    best, bi = -1.0, -1
    for k in range(1, len(idxs) - 1):
        p = P[idxs[k]]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy)
        d = _dist(p, a) if L < 1e-9 else abs(dx * (a[1] - p[1]) - dy * (a[0] - p[0])) / L
        d = d - eps_of(idxs[k])
        if d > best:
            best, bi = d, k
    if best > 0:
        left = _dp(P, idxs[:bi + 1], eps_of)
        right = _dp(P, idxs[bi:], eps_of)
        return left[:-1] + right
    return [idxs[0], idxs[-1]]


def _bends(R, P):
    n = len(P)
    if n < 3:
        return []
    kept = [0]
    for i in range(1, n):
        p = R[i]
        tol = p["tol"] if p["tol"] else (TOL_RUN if p["run"] else TOL_WALK)
        if _dist(P[i], P[kept[-1]]) < tol:
            if i == n - 1 and len(kept) > 1:
                kept[-1] = i
            continue
        kept.append(i)
    simp = [kept[0]]
    start = 0
    for k in range(1, len(kept) + 1):
        if k == len(kept) or (k >= 2 and R[kept[k]]["run"] != R[kept[k - 1]]["run"]):
            stretch = kept[start:k]
            if len(stretch) >= 2:
                s = _dp(P, stretch, lambda j: CALM_TOL_N if R[j]["narrow"] else CALM_TOL)
                simp.extend(s[1:])
            start = k - 1
    sp = []
    for j in simp:
        if not sp or sp[-1] != j:
            sp.append(j)
    cum = [0.0]
    for k in range(1, len(sp)):
        cum.append(cum[-1] + _dist(P[sp[k - 1]], P[sp[k]]))
    bends = []
    for k in range(1, len(sp) - 1):
        a1 = math.atan2(P[sp[k]][1] - P[sp[k - 1]][1], P[sp[k]][0] - P[sp[k - 1]][0])
        a2 = math.atan2(P[sp[k + 1]][1] - P[sp[k]][1], P[sp[k + 1]][0] - P[sp[k]][0])
        turn = norm180(math.degrees(a2 - a1))
        if abs(turn) < BEND_DEG:
            continue
        if bends and (turn > 0) == (bends[-1]["turn"] > 0) and cum[k] - bends[-1]["s_last"] < BEND_MERGE_YD:
            bends[-1]["turn"] += turn
            bends[-1]["s_last"] = cum[k]
        else:
            bends.append(dict(turn=turn, s=cum[k], s_last=cum[k], pt=sp[k]))
    return bends


def _ahead(P, hard, i, L):
    rem = L
    j = i
    cur = P[i]
    while j < len(P) - 1:
        nxt = P[j + 1]
        d = _dist(cur, nxt)
        if d >= rem:
            f = rem / d if d > 0 else 0
            return (cur[0] + (nxt[0] - cur[0]) * f, cur[1] + (nxt[1] - cur[1]) * f)
        rem -= d
        cur = nxt
        j += 1
        if hard[j]["hard"]:
            return cur
    return cur


def shape_problems(ppts):
    """owner rules 2 and 3 on route-file points [(mx, my, flags)] as walk2 executes them (rules_check's route mode):
    hard vertices before the last point (rule 3: stop and turn), opposite bends closer than REV_YD (rule 2), predicted
    stop-turns at soft points (rule 3). Returns a list of words like 'hard@3:62', 'rev@2-4:3.1', 'stopturn@5:75'."""
    R = _rpts(ppts)
    P = [(r["x"] * SX_R, r["y"] * SY_R) for r in R]
    out = []
    if len(P) < 3:
        return out
    hard = _prepare_hard(R, P)
    for i in range(1, len(P) - 1):
        if hard[i]["hard"]:
            out.append("hard@%d:%.0f" % (i + 1, hard[i]["corner"]))
    bends = _bends(R, P)
    for i in range(1, len(bends)):
        a, b = bends[i - 1], bends[i]
        if (a["turn"] > 0) != (b["turn"] > 0):
            d = b["s"] - a["s_last"]
            if d < REV_YD:
                out.append("rev@%d-%d:%.1f" % (a["pt"] + 1, b["pt"] + 1, d))
    for i in range(1, len(P) - 1):
        if hard[i]["hard"] or R[i]["jump"]:
            continue
        p1 = R[i + 1]
        narrow = R[i]["narrow"] or p1["narrow"]
        run = p1["run"]
        L = LOOK_NARROW if narrow else (LOOK_RUN if run else LOOK_WALK)
        hin = math.atan2(P[i][1] - P[i - 1][1], P[i][0] - P[i - 1][0])
        q = _ahead(P, hard, i, L)
        if _dist(q, P[i]) < 1e-6:
            continue
        hq = math.atan2(q[1] - P[i][1], q[0] - P[i][0])
        err = abs(norm180(math.degrees(hq - hin)))
        thr = STOPTURN_RUN if (run and not narrow) else STOPTURN_WALK
        if err > thr:
            out.append("stopturn@%d:%.0f" % (i + 1, err))
    return out


def round_corner_pts(a, p, b, radius, max_deg=ROUND_MAX_DEG, shift=False):
    """arc points replacing the corner p of a-p-b (map points), radius in yd (grid frame); None when the tangent
    points do not fit on the two legs. Each vertex of the result turns at most max_deg. shift: the corner is first
    moved outward (away from the inside of the turn) so that the arc passes THROUGH p instead of cutting inside it (a
    string-pulled corner hugs the inner edge: an arc inside it would break the wall / drop margin)."""
    ax, ay = a[0] * SX_W, a[1] * SY_W
    px, py = p[0] * SX_W, p[1] * SY_W
    bx, by = b[0] * SX_W, b[1] * SY_W
    h1 = math.atan2(py - ay, px - ax)
    h2 = math.atan2(by - py, bx - px)
    th = norm180(math.degrees(h2 - h1))
    if abs(th) < 1e-6:
        return [p]
    if shift:
        half = math.radians(abs(th)) / 2.0
        dlt = radius * (1.0 / math.cos(half) - 1.0)
        ox, oy = math.cos(h1) - math.cos(h2), math.sin(h1) - math.sin(h2)
        on = math.hypot(ox, oy)
        if on > 1e-9:
            px, py = px + ox / on * dlt, py + oy / on * dlt
            h1 = math.atan2(py - ay, px - ax)
            h2 = math.atan2(by - py, bx - px)
            th = norm180(math.degrees(h2 - h1))
    t = radius * math.tan(math.radians(abs(th)) / 2.0)
    l1 = math.hypot(px - ax, py - ay)
    l2 = math.hypot(bx - px, by - py)
    if t > l1 - 0.3 or t > l2 - 0.3:
        return None
    k = int(math.ceil(abs(th) / max_deg))
    ta = (px - math.cos(h1) * t, py - math.sin(h1) * t)
    sgn = 1.0 if th > 0 else -1.0
    # the centre lies to the side of the turn, radius away from the tangent point ta
    cx = ta[0] + math.cos(h1 + sgn * math.pi / 2) * radius
    cy = ta[1] + math.sin(h1 + sgn * math.pi / 2) * radius
    a0 = math.atan2(ta[1] - cy, ta[0] - cx)
    out = []
    for s in range(k + 1):
        ang = a0 + sgn * math.radians(abs(th)) * s / float(k)
        wx, wy = cx + math.cos(ang) * radius, cy + math.sin(ang) * radius
        out.append((wx / SX_W, wy / SY_W))
    return out


def round_route(pt, pts, k0, closed, gl):
    """A4: replace corners whose pace points would break rules 2 / 3 by arcs (largest radius that the grid allows).
    Returns (pts, samples, ppts, problems) of the best version (problems empty = rule-shaped)."""
    cur = list(pts)
    for _ in range(MAX_SEGS + 2):
        ppts, _w = pace_points(cur, gl)
        prob = shape_problems(ppts)
        if not prob:
            break
        # the first corner of the polyline (not the start point) that turns more than ROUND_MAX_DEG
        idx = None
        for i in range(1, len(cur) - 1):
            b1 = bearing(cur[i - 1], cur[i])
            b2 = bearing(cur[i], cur[i + 1])
            if angdiff(b1, b2) > ROUND_MAX_DEG:
                idx = i
                break
        if idx is None:
            break
        done = False
        for r in ROUND_RADII:
            for sh in (True, False):
                arc = round_corner_pts(cur[idx - 1], cur[idx], cur[idx + 1], r, shift=sh)
                if arc is None:
                    continue
                cand = cur[:idx] + arc + cur[idx + 1:]
                okk, why, smp, endk = walk_pts(pt, cand, k0, closed)
                if okk:
                    cur = cand
                    done = True
                    break
            if done:
                break
        if not done:
            break
    okk, why, smp, endk = walk_pts(pt, cur, k0, closed)
    ppts, _w = pace_points(cur, gl)
    prob = shape_problems(ppts) if okk else ["grid_" + why]
    return cur, smp, ppts, prob


def route_text(nid, ppts, why):
    lines = ["# approach r1.1 npc_id %s: %s" % (nid, why), "map 1453", "scale 17.7 11.8", "mmscale 21.3",
             "mmscale_in 23.7"]
    for (x, y, fl) in ppts:
        lines.append("p %.4f %.4f %s" % (x, y, fl))
    return "\n".join(lines) + "\n"


def walk_timeout(ppts):
    t = 0.0
    for a in range(len(ppts) - 1):
        L = yd(ppts[a][:2], ppts[a + 1][:2])
        t += L / (2.5 if ppts[a + 1][2].startswith("walk") else 7.0)
    return int(max(5, math.ceil(t + 3)))


# ---------------------------------------------------------------- plan
class Plan(object):
    def __init__(self, act, why="", **kw):
        self.act = act          # face | move | fallback
        self.why = why
        self.kw = kw

    def __repr__(self):
        return "Plan(%s,%s,%s)" % (self.act, self.why, self.kw)


NEAR_FACE_REASONS = ("no_safe_route", "route_complex", "route_too_long", "pull_failed", "pull_loop",
                     "start_floor_unknown", "start_near_drop", "levels_start_floor_unknown", "start_not_on_grid")
NEAR_FACE_YD = 6.0     # no route, the NPC this near: a turn and a 2 s wait first (no move), then the old lines
REASON_ORDER = ("no_rule_route", "route_too_long", "route_complex", "start_floor_unknown", "nostep_area",
                "pull_failed", "pull_loop")


def npc_positions(g_xy, pt):
    """the NPC positions of owner rule 1 (critique S5): the caller's, and the database's when it differs"""
    gl = [tuple(g_xy)]
    if pt is not None and pt.db_xy is not None and yd_r(pt.db_xy, g_xy) > 0.05:
        gl.append(tuple(pt.db_xy))
    return gl


def plan(pt, nid, g_xy, s_xy, env, prev=None, ctx_z=None, face_hint=None, face_only=False, cycle_ms=None,
         band=None, max_len=None, expect_soft=None, no_face=False):
    """the next approach action from the hud position s_xy toward the caller's NPC position g_xy; when no move can be
    planned and the NPC is within NEAR_FACE_YD, a turn toward him and a wait for the soft target (no move). No
    rule-shaped route (no_rule_route): a turn at any distance (S6), act face with norule=1 (expect_soft 0: still)."""
    p = _plan(pt, nid, g_xy, s_xy, env, prev, ctx_z, face_hint, face_only, band, max_len, expect_soft, no_face)
    near = p.kw.get("dist", 99) <= NEAR_FACE_YD
    if p.act == "fallback" and p.why == "no_rule_route" and not no_face:
        kw = dict(p.kw)
        kw["norule"] = 1
        if not kw.get("expect_soft", 1):
            return Plan("still", "no_rule_route", **kw)
        return Plan("face", "no_rule_route", **kw)
    if p.act == "fallback" and p.why in NEAR_FACE_REASONS and not no_face and p.kw.get("expect_soft", 1) and near:
        kw = dict(p.kw)
        return Plan("face", "near_" + p.why, **kw)
    return p


def _multi_bad(pt, pts, cands, k0):
    """A8: the same 2D line on every other floor of the start column must keep the drop margin and stay linked"""
    seen = set()
    for q in cands:
        if abs(pt.z(q) - pt.z(k0)) <= 1.0 or round(pt.z(q)) in seen:
            continue
        seen.add(round(pt.z(q)))
        if pt.ddrop(q) < 1.0:
            return True
        cur = q
        for a in range(len(pts) - 1):
            okk, w2, cur, mind, smp = seg_walk(pt, pts[a], cur, pts[a + 1], {}, DROP_STAND)
            if not okk:
                if w2 in ("near_drop", "jump_cells", "no_link", "near_wall"):
                    return True
                break
    return False


def _plan(pt, nid, g_xy, s_xy, env, prev, ctx_z, face_hint, face_only, band, max_len, expect_soft, no_face):
    d = yd(s_xy, g_xy)
    b_to = bearing(s_xy, g_xy)
    fb = face_hint if face_hint is not None else b_to
    if expect_soft is None:
        expect_soft = 0 if int(nid) in env.nothing else 1
    common = dict(dist=d, bearing=fb, expect_soft=expect_soft)
    if d < 1.0 and face_hint is None:
        return Plan("fallback", "no_bearing", **common)
    if face_only:
        return Plan("face", "face_only", **common)
    if expect_soft == 0:
        # S9: a quest-only "nothing" NPC is never a soft target: no wait for one; move only from far away
        if d <= NOTHING_MOVE_YD:
            return Plan("fallback", "nothing_npc_near", **common)
        band = NOTHING_BAND
    if d > START_MAX:
        return Plan("fallback", "too_far", **common)
    if face_hint is not None and angdiff(face_hint, b_to) > HINT_DISAGREE_DEG and d > 1.0:
        if d <= FACE_YD + 1.5 and expect_soft:
            return Plan("face", "look_disagree", **common)
        return Plan("fallback", "look_disagree", **common)
    if pt is None:
        if d <= FACE_YD and expect_soft and not no_face:
            return Plan("face", "near_no_patch", **common)
        return Plan("fallback", "no_patch", **common)
    ref = pt.db_xy or pt.menu_xy
    if env.npc_row_xy is not None and yd(env.npc_row_xy, pt.menu_xy) > 0.5:
        return Plan("fallback", "data_stale", **common)
    if yd(g_xy, ref) > POS_DISAGREE_YD:
        if d <= FACE_YD + 1.5 and expect_soft and not no_face:
            return Plan("face", "pos_disagree", **common)
        return Plan("fallback", "pos_disagree", **common)
    in_nostep = any(shape_hit(sh, s_xy) or shape_hit(sh, g_xy) for sh in env.nostep)
    if d <= FACE_YD and expect_soft and not no_face:
        return Plan("face", "near", **common)
    if in_nostep:
        # critique M1: inside a nostep circle no move at all (the SI:7 fall of 2026-11-15 was such a step)
        if expect_soft and not no_face and d <= FACE_YD + 1.5:
            return Plan("face", "nostep_area", **common)
        return Plan("fallback", "nostep_area", **common)
    for sh in env.closed:
        if shape_hit(sh, s_xy):
            return Plan("fallback", "start_in_keepaway", **common)
        if shape_hit(sh, g_xy):
            return Plan("fallback", "npc_in_keepaway", **common)
    k0, zsrc, cands = start_floor(pt, s_xy, prev, ctx_z)
    if k0 < 0:
        return Plan("fallback", "start_not_on_grid", **common)
    if zsrc == "stacked_unverified":
        return Plan("fallback", "start_floor_unknown", zsrc=zsrc, **common)
    in_levels = any(shape_hit(sh, s_xy) or shape_hit(sh, g_xy) for sh in env.levels)
    if in_levels and zsrc not in ("prev", "ctx"):
        return Plan("fallback", "levels_start_floor_unknown", zsrc=zsrc, **common)
    if pt.ddrop(k0) < 1.0:
        return Plan("fallback", "start_near_drop", zsrc=zsrc, **common)
    gl = npc_positions(g_xy, pt)
    lmax = min(MAX_LEN, 1.5 * d + 1.0) if max_len is None else max_len
    bands = [band] if band is not None else ([BAND_WIDE] if pt.stand_kind == "across_counter" else [BAND_NEAR, BAND_WIDE])
    stands_all = [k for k in range(len(pt.N)) if pt.is_stand(k)]
    if band is not None and band[1] > BAND_WIDE[1]:
        # the quest-only NPC's 5-6 yd band lies beyond the builder's stand radius (4.5 yd): his floor height instead
        stands_all = [k for k in range(len(pt.N)) if abs(pt.z(k) - pt.npc_z) <= 1.5]
    if not stands_all:
        # no stand from the builder (old_rule may list none): floors within the band on the NPC's floor height
        stands_all = [k for k in range(len(pt.N)) if abs(pt.z(k) - pt.npc_z) <= 1.5]
    closed = closed_nodes(pt, env, [k for k in stands_all if yd(pt.map_of(k), g_xy) <= 6.0])
    why_seen = []
    rule_seen = []
    for bnd in bands:
        goals = {}
        for k in stands_all:
            p = pt.map_of(k)
            dk = yd(p, g_xy)
            if not (bnd[0] <= dk <= bnd[1]) or dk < MIN_NPC_YD:
                continue
            if pt.ddrop(k) < DROP_STAND or pt.dwall(k) < WALL_MIN or k in closed:
                continue
            if any(shape_hit(sh, p) for sh in env.nostep):
                continue
            # S2: the near side (the stand toward the character) and the middle of the band
            ang = angdiff(bearing(g_xy, p), bearing(g_xy, s_xy))
            goals[k] = 2.0 * (1.0 - math.cos(math.radians(ang))) + 0.8 * abs(dk - sum(bnd) / 2.0)
        if not goals:
            continue
        dist, prevk = dijkstra(pt, k0, goals, closed, lmax)
        reach = sorted((dist[k] + goals[k], k) for k in goals if k in dist)
        if not reach:
            continue
        # S2: of the cheapest few stands, the one whose last segment looks at the NPC (end_dev) and is short; since
        # r1.1 every candidate is checked in full (bounds, floors, rules) and only a passing one can be chosen
        best = None
        for _, kg in reach[:CAND_EVAL]:
            path = path_to(prevk, k0, kg)
            pts0, smp0, why0 = pull(pt, s_xy, k0, path, closed)
            if pts0 is None:
                why_seen.append(why0)
                continue
            if len(pts0) - 1 > MAX_SEGS:
                why_seen.append("route_complex")
                continue
            if zsrc == "multi" and _multi_bad(pt, pts0, cands, k0):
                why_seen.append("start_floor_unknown")
                continue
            pts1, smp1, ppts1, prob = round_route(pt, pts0, k0, closed, gl)
            if prob:
                rule_seen.append(prob)
                why_seen.append("no_rule_route")
                continue
            L = route_len(pts1)
            if L > lmax + 0.05:
                why_seen.append("route_too_long")
                continue
            if any(shape_hit(sh, (x, y)) for sh in env.nostep for (x, y, z) in smp1):
                why_seen.append("nostep_area")
                continue
            if zsrc == "multi" and _multi_bad(pt, pts1, cands, k0):
                why_seen.append("start_floor_unknown")
                continue
            ed = angdiff(bearing(pts1[-2], pts1[-1]), bearing(pts1[-1], g_xy)) if len(pts1) >= 2 else 0.0
            score = L + goals[kg] + END_DEV_W * ed + (0.5 * (len(pts0) - 2))
            if best is None or score < best[0]:
                best = (score, path, pts1, smp1, ppts1, len(pts0) - 1)
        if best is None:
            continue
        _, path, pts, samples, ppts, segs0 = best
        L = route_len(pts)
        stand = pts[-1]
        end_dev = angdiff(bearing(pts[-2], pts[-1]), bearing(stand, g_xy)) if len(pts) >= 2 else 0.0
        walk_yd = 0.0
        for a in range(1, len(ppts)):
            if ppts[a][2].startswith("walk"):
                walk_yd += yd_r(ppts[a - 1][:2], ppts[a][:2])
        zend = samples[-1][2] if samples else pt.z(path[-1])
        return Plan("move", "ok", zsrc=zsrc, pts=pts, ppts=ppts, samples=samples, len_yd=L, stand=stand,
                    stand_d=yd(stand, g_xy), stand_d_r=npc_far(stand, gl), end_dev=end_dev,
                    end_bearing=bearing(stand, g_xy), zend=zend, walk_yd=walk_yd, segs=segs0, arcs=len(pts) - 1 - segs0,
                    band=bnd, stand_kind=pt.stand_kind, npc_pos=len(gl), **common)
    for w in REASON_ORDER:
        if w in why_seen:
            kw = dict(common)
            if w == "no_rule_route" and rule_seen:
                kw["rule"] = ",".join(rule_seen[0][:3])
            return Plan("fallback", w, zsrc=zsrc, **kw)
    return Plan("fallback", "no_safe_route", zsrc=zsrc, **common)


def plan_retry_move(pt, g_xy, s_xy, z_now, env):
    """S4 of r1: after a key error (soft_err) one straight move of at most RETRY_MOVE_MAX yd toward the NPC,
    grid-checked; r1.1: from the newest position (A1) and paced by owner rule 1 (A3)"""
    if pt is None:
        return Plan("fallback", "retry_no_patch")
    if any(shape_hit(sh, s_xy) or shape_hit(sh, g_xy) for sh in env.nostep):
        return Plan("fallback", "retry_nostep_area")
    d = yd(s_xy, g_xy)
    L = min(RETRY_MOVE_MAX, d - MIN_NPC_YD)
    if L < 0.5:
        return Plan("fallback", "retry_too_close")
    di, dj = pt.cell_of_map(s_xy[0], s_xy[1])
    cands = pt.nodes_at(di, dj)
    if not cands or z_now is None:
        return Plan("fallback", "retry_start_floor_unknown")
    k0 = min(cands, key=lambda q: abs(pt.z(q) - z_now))
    if abs(pt.z(k0) - z_now) > 1.0:
        return Plan("fallback", "retry_start_floor_unknown")
    t = L / d
    b = (s_xy[0] + (g_xy[0] - s_xy[0]) * t, s_xy[1] + (g_xy[1] - s_xy[1]) * t)
    closed = closed_nodes(pt, env)
    okk, why, endk, mind, smp = seg_walk(pt, s_xy, k0, b, closed, DROP_STAND)
    if not okk:
        return Plan("fallback", "retry_" + why)
    pts = [s_xy, b]
    gl = npc_positions(g_xy, pt)
    ppts, walk_yd = pace_points(pts, gl)
    return Plan("move", "retry", pts=pts, ppts=ppts, samples=smp, len_yd=L, stand=b, stand_d=yd(b, g_xy),
                stand_d_r=npc_far(b, gl), end_dev=0.0, end_bearing=bearing(b, g_xy), zend=pt.z(endk),
                walk_yd=walk_yd, segs=1, arcs=0, zsrc="prev", bearing=bearing(b, g_xy), expect_soft=1, dist=d)


# ---------------------------------------------------------------- executor output
RX_KV = re.compile(r"(?:^|\s)([A-Za-z_0-9]+)=(\S*)")


def kv(line):
    out = {}
    for m in RX_KV.finditer(line or ""):
        if m.group(1) not in out:
            out[m.group(1)] = m.group(2)
    return out


def find_line(text, head):
    for ln in (text or "").splitlines():
        s = ln.strip()
        i = s.find(head)
        if i >= 0:
            return s[i:]
    return None


def parse_hud(text):
    """dict of the 'hud result=ok' line (pos, heading, flags1, target, soft, focus, hash) or None"""
    ln = find_line(text, "hud result=ok")
    if ln is None:
        return None
    d = kv(ln)
    out = dict(raw=ln)
    out["pos"] = parse_xy(d.get("pos", ""))
    out["heading"] = fnum(d.get("heading"))
    f = d.get("flags1", "")
    out["flags1"] = int(f[2:], 16) if re.match(r"^0x[0-9A-Fa-f]{5}$", f) else None
    for key in ("target", "soft", "hash"):
        v = d.get(key, "")
        out[key] = int(v) if v.isdigit() else None
    out["focus"] = d.get("focus")
    return out


def parse_exec(text):
    """the result lines of one executor call: walk2, softwait, face2, interact2 (the press), navset refusals"""
    o = dict(walk=None, soft=None, face=None, press=None, navset_bad=[])
    w = find_line(text, "walk2 result=")
    if w is not None:
        o["walk"] = kv(w)
        o["walk"]["_raw"] = w
    s = find_line(text, "softwait result=")
    if s is not None:
        o["soft"] = kv(s)
    f = find_line(text, "face2 result=")
    if f is not None:
        o["face"] = kv(f)
    p = find_line(text, "interact2 result=")
    if p is not None:
        o["press"] = kv(p)
        o["press"]["_raw"] = p
    for ln in (text or "").splitlines():
        if "navset result=bad" in ln or "navset result=unknown" in ln:
            o["navset_bad"].append(ln.strip()[:120])
    return o


H_FIELDS = re.compile(r"result=[a-z]*|stand=[^ ]*|how=[a-z]*|dist_yd=[0-9.]*|wrong_npc=[^ ]*|seen_ids=[^ ]*|"
                      r"pos=[0-9.,]*|sight_state=[a-z]*|path=[^ ]*")


def h_filter(raw):
    """an interact2 line filtered as hand_1126/h.sh talk filters it (same fields, same order)"""
    return " ".join(m.group(0) for m in H_FIELDS.finditer(raw or ""))


def compose_line(press_raw, src, mode, walked, ms):
    """AP_LINE: the press line filtered as hand_1126/h.sh talk filters an interact2 line (same fields, same order),
    then src= and approach=<mode>/<walked yd>/<ms> (never a pos= of a planned point: critique M4)"""
    return "%s src=%s approach=%s/%.1f/%d" % (h_filter(press_raw), word(src), word(mode), walked, int(ms))


def verify_still(raw, nid):
    """(reached, line) of the still interact2 (act still, critique M1 of talk3): window of this NPC, or silent
    how=hardkey only while the line's own last frame has target=<id> and soft=0; another silent is rewritten to
    result=unproven (a failed word for the menu)"""
    d = kv(raw or "")
    r = word(d.get("result", "none"))
    if r == "window" and d.get("npc") == str(nid):
        return True, h_filter(raw)
    if r == "silent":
        if d.get("how") == "hardkey" and d.get("target") == str(nid) and d.get("soft") == "0":
            return True, h_filter(raw)
        f = h_filter(raw).replace("result=silent", "result=unproven", 1)
        return False, f + " unproven=target_%s_soft_%s" % (word(d.get("target", "-")), word(d.get("soft", "-")))
    return False, h_filter(raw)


def safe_note(s):
    """a line the lib echoes: never 'npc <digits>:' (navmenu parse_hand_output), never 'pos=' or ' at <x,y>'
    (navmenu last_pos), never 'interact2 result=' (critique M4, plan section 5)"""
    s = re.sub(r"\bnpc (\d)", r"npc_\1", s)
    s = s.replace("pos=", "xy=").replace("interact2 result=", "press=")
    s = re.sub(r" at (-?\d)", r" near \1", s)
    return s


# ---------------------------------------------------------------- state
def st_new():
    return dict(stage="start", moves=0, retry=0, faces=0, walked=0.0, t0=time.time(), trail=[], mode="-",
                g=None, last=None, lasthead=None, zend=None, plan=None, cyc=None, nexec=0, norule=0)


def st_dump(st):
    return base64.urlsafe_b64encode(json.dumps(st, separators=(",", ":")).encode("ascii")).decode("ascii")


def st_load(s):
    if not s or s == "-":
        return st_new()
    return json.loads(base64.urlsafe_b64decode(s.encode("ascii")).decode("ascii"))


# ---------------------------------------------------------------- decisions
class Act(object):
    """what the lib does next. act: exec (steps = executor list after the h.sh prefix) | done | fallback | stop (code 4)
    | soft (code 5, A5) | still (one interact2 with 0 steps / 0 sight, then code 0 or 6)"""

    def __init__(self, act, why="", steps="", route_text=None, route_name=None, line="", notes=None, end=None,
                 last=None, lasthead=None):
        self.act, self.why, self.steps = act, why, steps
        self.route_text, self.route_name = route_text, route_name
        self.line = line
        self.notes = notes or []
        self.end = end
        self.last = last
        self.lasthead = lasthead


def precheck(hud, lastpos=None, lasthead=None):
    """None = fine, else (code, why): 4 for a safety refusal (the caller stops), 5 for combat (A5: the caller records
    a miss and walks its way back); nothing sent either way"""
    if hud is None:
        return 4, "nohud"
    if hud["pos"] is None:
        return 4, "nopos"
    if hud["flags1"] is None:
        return 4, "noflags"
    for bit, name in sorted(BAD_FLAGS.items()):
        if hud["flags1"] & bit:
            return (5 if name in SOFT_WORDS else 4), "flags_" + name
    for bit, name in sorted(NEED_FLAGS.items()):
        if not hud["flags1"] & bit:
            return 4, "invalid_" + name
    if not hud["flags1"] & F1_CONTROL:
        return 4, "no_control"
    if hud.get("focus") not in ("-",):
        return 4, "editbox"
    if lastpos is not None and yd(hud["pos"], lastpos) > OWNER_YD:
        return 4, "owner_moved"
    if lasthead is not None and hud["heading"] is not None and angdiff(hud["heading"], lasthead) > OWNER_DEG:
        return 4, "owner_turned"
    return None


SAFETY_PRESS = ("chatfocus", "leftover", "notsent", "stopped", "hudlost", "dead", "combat", "notexpected", "keylost",
                "mapchange",
                # (callers_x25, 2026-11-27) executor round 25: a face2 that ended blindgap is a stop (code 4), not a
                # fallback to the old stepping lines
                "blindgap")


def stop_act(w, notes):
    """A5: combat ends this NPC softly (code 5); every other stop word is a hard stop (code 4)"""
    base = w.split("_")[-1] if w.startswith(("walk_", "face_", "softwait_", "press_")) else w
    if base in SOFT_WORDS or w in ("flags_combat",):
        return Act("soft", w, notes=notes)
    return Act("stop", w, notes=notes)


def move_steps(nid, route_path, timeout):
    return "navset:stalljump:0;navset:verifyrunend:0;navset:softwatch:%d;navset:softkey:1;walk2:%s:%d" % (
        int(nid), route_path, timeout)


def face_steps(nid, b, secs=2):
    return "face2:%.0f:5;softwait:%d:%d" % (b % 360.0, int(nid), secs)


def still_steps(nid, g):
    """S6: interact2 with 0 steps and 0 sight from where the character stands (no move; a label click and the key
    only); no navset:iamaxyd (N9: the default 12 yd keeps toofar off)"""
    return "interact2:%d:%.4f:%.4f:close:0:0" % (int(nid), g[0], g[1])


def _tp(p, nid):
    return [p[0], p[1], int(nid)]


def trail_add(st, pts, stop_xy, nid=0):
    """add the walked part of a move: the planned points before the stop, then the stop (S7: cumulative); each point
    carries the NPC id whose patch planned it (A9)"""
    tr = st["trail"]
    if not pts:
        return
    if not tr or yd(tr[-1], pts[0]) > 0.3:
        tr.append(_tp(pts[0], nid))
    if stop_xy is None:
        return
    best, bi = 1e18, 0
    for a in range(len(pts) - 1):
        ax, ay = pts[a]
        bx, by = pts[a + 1]
        vx, vy = (bx - ax) * SX_W, (by - ay) * SY_W
        l2 = vx * vx + vy * vy
        t = 0.0 if l2 < 1e-9 else max(0.0, min(1.0, ((stop_xy[0] - ax) * SX_W * vx + (stop_xy[1] - ay) * SY_W * vy) / l2))
        px, py = ax + (bx - ax) * t, ay + (by - ay) * t
        dd = yd((px, py), stop_xy)
        if dd < best:
            best, bi = dd, a
    for a in range(1, bi + 1):
        if yd(tr[-1], pts[a]) > 0.3:
            tr.append(_tp(pts[a], nid))
    if yd(tr[-1], stop_xy) > 0.3:
        tr.append(_tp(stop_xy, nid))


def z_at(samples, xy):
    best, bz = 1e18, None
    for (x, y, z) in samples or []:
        dd = yd((x, y), xy)
        if dd < best:
            best, bz = dd, z
    return bz if best <= PREV_YD else None


def _plan_to_act(nid, p, st, logdir, stamp):
    """turn a Plan into an Act (and record it in the state)"""
    if p.kw.get("norule"):
        st["norule"] = 1
    if p.act == "fallback":
        return Act("fallback", p.why, notes=["plan: %s (%s)" % (p.why, _plan_note(p))])
    if p.act == "still":
        st["stage"] = "S"
        st["mode"] = "still"
        return Act("still", p.why, steps=still_steps(nid, st["g"]),
                   notes=["plan: no rule-shaped route (%s): one press where it stands, no move" % _plan_note(p)])
    if p.act == "face":
        st["stage"] = "F"
        st["faces"] += 1
        st["mode"] = "face"
        return Act("exec", p.why, steps=face_steps(nid, p.kw["bearing"]),
                   notes=["plan: face %s bearing=%.0f d=%.1f yd (no move)%s" % (
                       p.why, p.kw["bearing"], p.kw["dist"], (" rule=" + p.kw["rule"]) if p.kw.get("rule") else "")])
    # move
    name = "approach_%d_%s_%d.txt" % (int(nid), stamp, st["nexec"] + 1)
    path = (logdir.rstrip("/\\") + "/" + name) if logdir else name
    text = route_text(nid, p.kw["ppts"], "plan %s len %.1f yd zsrc %s" % (p.why, p.kw["len_yd"], p.kw.get("zsrc")))
    to = walk_timeout(p.kw["ppts"])
    st["stage"] = "C2" if p.why == "retry" else "C"
    st["moves"] += 1
    st["mode"] = ("line" if p.kw["segs"] == 1 else "route") if p.why != "retry" else "retry"
    smp = p.kw["samples"]
    smp = (smp[::4] + [smp[-1]]) if smp else []     # every 0.4 yd: keeps the state token short
    st["plan"] = dict(pts=[list(q) for q in p.kw["pts"]], samples=[[round(v, 4) for v in q] for q in smp],
                      end_bearing=p.kw["end_bearing"], zend=p.kw["zend"], expect_soft=p.kw.get("expect_soft", 1),
                      len_yd=p.kw["len_yd"])
    note = ("plan: %s mode=%s len_yd=%.1f segs=%d arcs=%d stand_xy=%s stand_d=%.1f end_dev=%.0f zsrc=%s walk_yd=%.1f "
            "timeout=%d route=%s" % (p.why, st["mode"], p.kw["len_yd"], p.kw["segs"], p.kw.get("arcs", 0),
                                     fmt_xy(p.kw["stand"]), p.kw["stand_d"], p.kw["end_dev"], p.kw.get("zsrc"),
                                     p.kw.get("walk_yd", 0.0), to, name))
    return Act("exec", p.why, steps=move_steps(nid, path, to), route_text=text, route_name=name, notes=[note])


def _plan_note(p):
    kw = p.kw
    s = "d=%.1f" % kw.get("dist", -1)
    if "zsrc" in kw:
        s += " zsrc=%s" % kw["zsrc"]
    if "len_yd" in kw:
        s += " len_yd=%.1f" % kw["len_yd"]
    if kw.get("rule"):
        s += " rule=%s" % kw["rule"]
    return s


def step_start(nid, g_xy, hud, st, pt, env, prev=None, ctx_z=None, face_hint=None, face_only=False,
               lastpos=None, lasthead=None, logdir="", stamp="000000"):
    st["g"] = list(g_xy)
    st["nid"] = int(nid)
    pc = precheck(hud, lastpos, lasthead)
    if pc is not None:
        if pc[0] == 5:
            return Act("soft", pc[1], notes=["pre-check: %s (nothing sent; this NPC is missed)" % pc[1]])
        return Act("stop", pc[1], notes=["pre-check: %s (nothing sent)" % pc[1]])
    s_xy = hud["pos"]
    st["last"] = list(s_xy)
    st["lasthead"] = hud["heading"]
    st["start"] = list(s_xy)
    st["prev_in"] = list(prev) if prev else None
    st["ctx_z"] = ctx_z
    st["face_hint"] = face_hint
    st["face_only"] = bool(face_only)
    if hud.get("soft") == int(nid):
        st["stage"] = "A"
        st["mode"] = "soft"
        return Act("exec", "soft_already", steps="softwait:%d:1" % int(nid),
                   notes=["the soft target is this NPC already: press, no move"])
    p = plan(pt, nid, g_xy, s_xy, env, prev=prev, ctx_z=ctx_z, face_hint=face_hint, face_only=face_only)
    return _plan_to_act(nid, p, st, logdir, stamp)


def _press_verdict(nid, press):
    """(kind, word): kind done | fallback | lost | err | stop"""
    w = word(press.get("result", "none"))
    if w == "window":
        if press.get("npc", str(nid)) != str(nid):
            return "fallback", "window_other_npc"
        return "done", w
    if w == "silent":
        return "fallback", "silent_" + word(press.get("how", "none"))
    if w == "wrongwindow":
        return "fallback", "wrongwindow"
    if w == "nowindow":
        if press.get("soft_err") == "1":
            return "err", "nowindow_soft_err"
        if press.get("soft_lost") == "1":
            return "lost", "nowindow_soft_lost"
        return "fallback", "nowindow"
    if w in SAFETY_PRESS:
        return "stop", w
    return "stop", "press_" + w


def step_after(nid, out_text, st, pt, env, logdir="", stamp="000000"):
    """judge one executor answer (the stage in st) and decide the next action"""
    a = _step_after(nid, out_text, st, pt, env, logdir, stamp)
    if st.get("norule") and a.act == "fallback":
        # S6: no rule-shaped route: never the old stepping lines; one press where it stands (act still)
        st["stage"] = "S"
        st["mode"] = "still"
        return Act("still", "no_rule_route_" + word(a.why), steps=still_steps(nid, st["g"]),
                   notes=a.notes + ["no rule-shaped route: one press where it stands, no move"])
    return a


def _step_after(nid, out_text, st, pt, env, logdir, stamp):
    g = tuple(st["g"])
    o = parse_exec(out_text)
    st["nexec"] += 1
    stage = st["stage"]
    pr = o["press"]
    # the last position / facing the executor read (hud positions after the call, never planned points)
    for src in (pr, o["walk"], o["soft"]):
        if src and parse_xy(src.get("pos", "")):
            st["last"] = list(parse_xy(src["pos"]))
            hd = fnum(src.get("facing"))
            if hd is not None:
                st["lasthead"] = hd
            break
    if o["face"] is not None and fnum(o["face"].get("facing")) is not None and not (pr or o["soft"]):
        st["lasthead"] = fnum(o["face"].get("facing"))
    if o["navset_bad"]:
        return Act("stop", "navset_refused", notes=["executor refused a setting: %s" % o["navset_bad"][0]])
    ms = (time.time() - st["t0"]) * 1000.0

    def done(word_src):
        line = compose_line(pr["_raw"], word_src, st["mode"], st["walked"], ms)
        return Act("done", "window", line=line, notes=["window, %.1f yd walked, %.0f ms" % (st["walked"], ms)])

    if stage in ("A", "F", "F2"):
        f = o["face"]
        if stage != "A" and f is not None and word(f.get("result")) not in FACE_OK:
            w = word(f.get("result"))
            if w in SAFETY_PRESS:
                return stop_act("face_" + w, ["face2 ended %s" % w])
            return Act("fallback", "face_" + w, notes=["face2 ended %s" % w])
        s = o["soft"]
        if pr is not None:
            kind, w = _press_verdict(nid, pr)
            if kind == "done":
                return done("soft_softwait")
            if kind == "stop":
                return stop_act(w, ["press ended %s" % w])
            if stage == "A" and kind in ("lost", "err") and st["moves"] == 0:
                p = plan(pt, nid, g, tuple(st["last"]), env, prev=_prev(st), ctx_z=st.get("ctx_z"),
                         face_hint=st.get("face_hint"), face_only=st.get("face_only"), no_face=False)
                return _plan_to_act(nid, p, st, logdir, stamp)
            return Act("fallback", w, notes=["press ended %s" % w])
        if s is None:
            return Act("stop", "noresult", notes=["no softwait line"])
        w = word(s.get("result"))
        if w == "moved":
            return Act("stop", "owner_moved", notes=["the character moved while standing (softwait moved)"])
        if w == "timeout":
            if stage == "A" and st["moves"] == 0:
                p = plan(pt, nid, g, tuple(st["last"]), env, prev=_prev(st), ctx_z=st.get("ctx_z"),
                         face_hint=st.get("face_hint"), face_only=st.get("face_only"))
                return _plan_to_act(nid, p, st, logdir, stamp)
            return Act("fallback", "nosoft_" + ("face" if stage == "F" else "after_move"),
                       notes=["the soft target did not come"])
        return stop_act("softwait_" + w, ["softwait ended %s" % w])
    if stage in ("C", "C2"):
        wk = o["walk"]
        if wk is None:
            return Act("stop", "noresult", notes=["no walk2 line"])
        w = word(wk.get("result"))
        cyc = (wk.get("cycle_ms") or "").split("/")[0]
        if cyc.isdigit():
            st["cyc"] = int(cyc)
        stop_xy = parse_xy(wk.get("pos", ""))
        # A1: the newest position: the press line's pos= (read after the coast), else the walk2 stop frame
        press_xy = parse_xy(pr.get("pos", "")) if pr else None
        s_now = press_xy or stop_xy or tuple(st["last"])
        plan_d = st.get("plan") or {}
        pts = [tuple(q) for q in plan_d.get("pts", [])]
        if stop_xy is not None and pts:
            before = len(st["trail"])
            trail_add(st, pts, stop_xy, nid)
            # N8: the coast after the stop joins the trail (the way back covers it; the retry starts on it)
            if press_xy is not None and yd(tuple(st["trail"][-1]), press_xy) > 0.3:
                st["trail"].append(_tp(press_xy, nid))
            st["walked"] += route_len([tuple(q[:2]) for q in st["trail"][max(0, before - 1):]])
            st["zend"] = z_at(plan_d.get("samples"), s_now)
        else:
            st["zend"] = None
        notes = ["walk: %s cycle_ms=%s walked_yd=%.1f end_probe=%s%s" % (
            w, cyc or "-", st["walked"], wk.get("end_probe", "-"),
            (" coast_yd=%.2f" % yd(stop_xy, press_xy)) if (stop_xy and press_xy) else "")]
        if w == "softseen":
            if pr is None:
                return Act("fallback", "softseen_no_press", notes=notes)
            kind, pw = _press_verdict(nid, pr)
            if kind == "done":
                return Act("done", "window", line=compose_line(pr["_raw"], "soft_walk2", st["mode"], st["walked"], ms),
                           notes=notes + ["window"])
            if kind == "stop":
                return stop_act(pw, notes + ["press ended %s" % pw])
            if kind == "lost" and st["retry"] == 0 and stage == "C":
                st["retry"] = 1
                st["stage"] = "F2"
                b = bearing(s_now, g)
                return Act("exec", "retry_face", steps=face_steps(nid, b),
                           notes=notes + ["soft target lost after the stop: one face2 + softwait (the retry)"])
            if kind == "err" and st["retry"] == 0 and stage == "C":
                st["retry"] = 1
                p = plan_retry_move(pt, g, s_now, z_at(plan_d.get("samples"), s_now), env)
                if p.act == "move":
                    return _plan_to_act(nid, p, st, logdir, stamp)
                return Act("fallback", p.why, notes=notes + ["key error after the stop; %s" % p.why])
            return Act("fallback", pw, notes=notes + ["press ended %s" % pw])
        if w == "arrived":
            if not plan_d.get("expect_soft", 1):
                return Act("fallback", "nothing_npc", notes=notes + ["quest-only NPC: no wait for a soft target"])
            if stage == "C" and st["faces"] == 0:
                st["faces"] += 1
                st["stage"] = "F2"
                b = bearing(s_now, g)
                return Act("exec", "arrived_face", steps=face_steps(nid, b),
                           notes=notes + ["arrived without the soft target: face2 + softwait"])
            return Act("fallback", "nosoft_after_move", notes=notes)
        if w in WALK_BENIGN:
            return Act("fallback", "walk_" + w, notes=notes)
        return stop_act("walk_" + w, notes)
    return Act("stop", "bad_stage_" + word(stage))


def end_z(st):
    """the floor height under the last position: from the move's samples, else the --prev given at the start when
    the character is still within PREV_YD of it (a turn or a press does not change the floor)"""
    if st.get("zend") is not None:
        return st["zend"]
    p = st.get("prev_in")
    if p and st.get("last") and yd(tuple(st["last"][:2]), tuple(p[:2])) <= PREV_YD:
        return p[2]
    return None


def _prev(st):
    z = end_z(st)
    if z is not None and st.get("last"):
        return (st["last"][0], st["last"][1], z)
    p = st.get("prev_in")
    return tuple(p) if p else None


# ---------------------------------------------------------------- the way back (A2, A9, critique S3)
def chord_free(a, b, ids, patches, env):
    """True when the straight line a -> b is proven walkable on the grid patch of one of the NPC ids: the start floor
    is unique there (no guess between floors), and seg_walk keeps the path margins up to b's cell"""
    for nid in ids:
        pt = patches(nid)
        if pt is None:
            continue
        k0, zsrc, cands = start_floor(pt, a)
        if k0 < 0 or zsrc != "unique":
            continue
        closed = closed_nodes(pt, env)
        okk, why, endk, mind, smp = seg_walk(pt, a, k0, b, closed, DROP_PATH)
        if okk and (pt.N[endk][0], pt.N[endk][1]) == pt.cell_of_map(b[0], b[1]):
            return True
    return False


def way_points(trail, now_xy, to_xy, maxpts=None, patches=None, env=None):
    """the walk back (S7 of r1): the cumulative trail reversed, without its last point (where the character is) and
    without points within 1 yd of the target (h.sh walk adds the hud position first and the target last).
    trail: [[x, y(, id)], ...] or a list of such segments split at the break marks (A9). r1.1: never cut (A2); after
    a break the earlier segment joins only when the chord to it is proven free on the grid (critique S3); a point is
    dropped where the chord between its neighbours is proven free. maxpts is ignored (kept for the r1 signature).
    Returns the point list (x, y); way_info(...) gives the notes."""
    pts, info = way_plan(trail, now_xy, to_xy, patches, env)
    return pts


def _segments(trail):
    if not trail:
        return []
    if isinstance(trail[0], (list, tuple)) and trail[0] and isinstance(trail[0][0], (list, tuple)):
        return [[tuple(p) for p in s] for s in trail]
    return [[tuple(p) for p in trail]]


def way_plan(trail, now_xy, to_xy, patches=None, env=None):
    """(points, info dict: segs_used, break_unproven, thinned, rule=[problems])"""
    env = env or Env()
    segs = [s for s in _segments(trail)]
    info = dict(segs_used=0, break_unproven=0, thinned=0, rule=[])
    while segs and not segs[-1]:
        segs.pop()
    if not segs or len(segs[-1]) < 2:
        return [], info
    last = segs[-1]
    chain = list(reversed(last[:-1]))
    info["segs_used"] = 1
    oldest = last[0]
    for j in range(len(segs) - 2, -1, -1):
        sj = segs[j]
        if not sj:
            continue
        ids = [p[2] for p in (oldest, sj[-1]) if len(p) > 2 and p[2]]
        if patches is not None and chord_free(oldest[:2], sj[-1][:2], ids, patches, env):
            chain += list(reversed(sj))
            info["segs_used"] += 1
            oldest = sj[0]
        else:
            info["break_unproven"] = 1
            break
    out = []
    for p in chain:
        if yd(p, to_xy) <= 1.0:
            continue
        if now_xy is not None and not out and yd(p, now_xy) <= 0.5:
            continue
        if out and yd(p, out[-1]) <= 0.3:
            continue
        out.append(p)
    # thinning: a point goes only where the grid proves the chord between its neighbours free
    if patches is not None and out:
        full = [tuple(now_xy) if now_xy else None] + out + [tuple(to_xy)]
        changed = True
        guard = 0
        while changed and guard < 64:
            changed = False
            guard += 1
            for i in range(1, len(full) - 1):
                a, b = full[i - 1], full[i + 1]
                if a is None:
                    continue
                ids = [p[2] for p in (full[i - 1], full[i], full[i + 1]) if p is not None and len(p) > 2 and p[2]]
                if ids and chord_free(a[:2], b[:2], ids, patches, env):
                    del full[i]
                    info["thinned"] += 1
                    changed = True
                    break
        out = full[1:-1]
    pts = [(p[0], p[1]) for p in out]
    if now_xy is not None:
        ppts = [(now_xy[0], now_xy[1], "run")] + [(p[0], p[1], "run narrow") for p in pts] + \
               [(to_xy[0], to_xy[1], "run narrow stop")]
        info["rule"] = shape_problems(ppts)
    return pts, info
