#!/usr/bin/env python3
# doorprobe.py - find a shop doorway by touch and talk to the NPC inside (map 1453, Stormwind).
# 2026-11-26. Standard library only. ASCII, LF.
#
# usage: python -B doorprobe.py <npc id> [--dry] [--from X Y] [--max-seconds N] [--max-probes N] [--no-return]
#                                [--siblings id:x:y,...] [--keep-barwatch-stop] [--outdir DIR]
# 2026-11-26 queue: --siblings (one interact2 each after the main NPC), the return walk is ON after a success too
# (--no-return switches it off), final line also= start= end= back= indoors=.
#
# Algorithm (see README_doorprobe.md):
#   0 checks (no keys)  1 talk from the start  2 approach toward the NPC until a wall stops it
#   3 ladder along the wall: stations +2,-2,+4,-4,+6,-6,+8,-8 yd, each one poke 3 yd into the wall line
#   4 a poke that passes the wall line = a gap: one enter poke (walk pace), then interact2
#   5 failure: walk back along the positions actually stood on.
# Every call to the game goes through class Executor (a simulator replaces it in sim_test.py).

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WOWHELPER = os.path.dirname(HERE)
DATA = os.path.join(WOWHELPER, "data", "nav")
MAPID = "1453"
SX, SY = 17.7, 11.8            # yards per map unit
STOP_FILE = os.path.join(DATA, "STOP")
BARWATCH_STOP = os.path.join(WOWHELPER, "BARWATCH_STOP")

# flags1 bits (navmap.py F1_*)
F_COMBAT, F_DEAD, F_GHOST, F_SWIM, F_SUBMERGED, F_FALLING, F_INDOORS = 0x10, 0x20, 0x40, 0x80, 0x100, 0x200, 0x400
F_DANGER = F_SWIM | F_SUBMERGED | F_FALLING

# ---- numbers (README lists them all)
MAX_SECONDS = 150.0       # forward budget, wall clock
MAX_PROBES = 45           # forward calls that may move the character (walk2 + interact2)
RET_MAX_SECONDS = 90.0    # the return walk has its own budget on top
RET_MAX_CALLS = 6
STRAIGHT_MAX_YD = 25.0    # the straight last try of the return walk
STRAIGHT_TIMEOUT = 20
START_MAX_YD, START_MIN_YD = 32.0, 3.0
STEP_YD = 3.0             # approach point spacing
APPROACH_SHORT_YD = 1.0   # approach ends this short of the NPC
STATIONS = (2.0, -2.0, 4.0, -4.0, 6.0, -6.0, 8.0, -8.0)
STANDOFF_YD = 1.5         # stations run 1.5 yd off the wall line
POKE_YD = 3.0             # a poke aims 3 yd past the wall line
GAP_DEPTH_YD = 1.5        # past the wall line by this much = gap
PILLAR_YD = 1.5           # a contact this much nearer the street than the line = pillar / rail
CONTACT_WALL_YD = 0.4     # character centre stands about this far from the wall it touched
ENTER_YD = 3.0
INDOOR_POKE_YD = 3.0
MAX_APPROACHES = 3
MAX_INTERACT = 3
MAX_SIBLINGS = 5          # --siblings: at most 5, one interact2 each, own budget of 40 s each
SIB_SECONDS = 40.0
SIB_STEPS = 10
SIB_SIGHT_YD = 24.0
SIGHT_YD = 22.0
IA_STEPS = 8
WATER_KEEP_YD = 2.5       # no route sample within this of a trusted water cell
WALKED_CLEAN_YD = 1.0     # a clean walked point this close to a water cell's centre = false water
LOAD_BOX_YD = 40.0
SAMPLE_YD = 0.5
NOGO_MARGIN = {"levels": 3.0, "avoid": 5.0, "noexplore": 1.0, "nostep": 2.0, "circle": 1.0, "field": 0.5,
               "wcircle": WATER_KEEP_YD}
REFUSE_KINDS = ("levels", "avoid", "noexplore", "nostep", "circle", "wcircle")
FALL_KEEP_YD = 3.0
WALK_TIMEOUT = 15
IA_TIMEOUT = 45
HUD_TIMEOUT = 20
PAD_S = 15
WALK_NEAR_YD = 8.0        # approach points this close to the NPC go at walk pace
FALLMS_IN = 400           # navset:fallms for approach / enter / inside pokes (prefix has 1000)
CSV_FALL_MS = 400         # FALLING longer than this in a probe track = a step: hud check (or a drop, see below)
CSV_FALL_HARD_MS = 900    # above this = a drop of about 4 yd (another floor): danger at once
CSV_FALL_HARD_IN_MS = 650 # the same indoors

GOOD_WALK = ("arrived", "stall", "offroute", "edgeahead", "voidahead", "waterahead", "levelchange")
# walk2 words that mean "the executor itself had trouble": stand still, send nothing more. Any OTHER word that is
# not "arrived" counts as a wall contact (never as arrived).
STOP_WALK = (None, "", "fail", "badroute", "toofar", "chatfocus", "keylost", "slowcapture", "walk_tap_not_sent",
             "stopped", "hudlost", "minimized", "options", "notexpected", "combat_skipped", "dead", "ghost")
# "not this time" words (wrongwindow, blocked, notseen, lostsight, stepsout, toofar, nolabel) are NOT here: talk()
# returns None for them and the algorithm goes on
STOP_IA = ("chatfocus", "keylost", "slowcapture", "stopped", "hudlost", "minimized", "options",
           "badroute", "fail")


def safe_int(s, default=0):
    try:
        return int(s)
    except (TypeError, ValueError):
        return default


class Stop(Exception):
    """End now and stand still (STOP file, executor trouble, danger)."""

    def __init__(self, result, msg):
        Exception.__init__(self, msg)
        self.result = result
        self.msg = msg


# ------------------------------------------------------------------ geometry (yards; x east, y south)
def yd(p):
    return (p[0] * SX, p[1] * SY)


def mp(q):
    return (q[0] / SX, q[1] / SY)


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def add(a, b, k=1.0):
    return (a[0] + k * b[0], a[1] + k * b[1])


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def unit(v):
    L = math.hypot(v[0], v[1])
    return (v[0] / L, v[1] / L) if L > 1e-9 else (1.0, 0.0)


def bearing(a, b):
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 360.0


def samples(a, b, step=SAMPLE_YD):
    L = dist(a, b)
    n = max(1, int(math.ceil(L / step)))
    return [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n + 1)]


def fit_line(pts, n_hint, goal):
    """Least squares line through pts (yards). Returns (point on line, n unit toward goal side, t)."""
    mx = sum(p[0] for p in pts) / len(pts)
    my = sum(p[1] for p in pts) / len(pts)
    sxx = sum((p[0] - mx) ** 2 for p in pts)
    syy = sum((p[1] - my) ** 2 for p in pts)
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pts)
    ang = 0.5 * math.atan2(2 * sxy, sxx - syy)
    t = (math.cos(ang), math.sin(ang))
    n = (-t[1], t[0])
    if dot(n, n_hint) < 0:
        n = (-n[0], -n[1])
    if dot(n, sub(goal, (mx, my))) < 0 and dot(n, n_hint) < 0.3:
        n = (-n[0], -n[1])
    return (mx, my), n, (n[1], -n[0])


# ------------------------------------------------------------------ data
def read_tsv(path):
    rows = []
    if not os.path.exists(path):
        return rows
    with open(path, encoding="utf-8", errors="replace") as f:
        hdr = f.readline().rstrip("\n").split("\t")
        for ln in f:
            v = ln.rstrip("\n").split("\t")
            rows.append(dict(zip(hdr, v)))
    return rows


def load_target(npc, datadir=DATA):
    for r in read_tsv(os.path.join(datadir, MAPID, "targets.tsv")):
        if r.get("npc_id") == str(npc):
            pos = pos_of((r.get("positions") or "").split(";")[0])
            if pos is None:
                return None
            return {"npc": str(npc), "name": r.get("name_en", ""), "x": pos[0], "y": pos[1],
                    "state": r.get("state", "")}
    return None


def load_hold(datadir=DATA):
    p = os.path.join(os.path.dirname(datadir), "npcmenu", "menu_config.json")
    try:
        with open(p, encoding="utf-8") as f:
            h = json.load(f).get("hold_npcs") or {}
        if isinstance(h, dict):
            return dict((str(k), v) for k, v in h.items())
        return dict((str(k), "hold") for k in h)
    except (OSError, ValueError, AttributeError, TypeError):
        return None


class Hazards(object):
    """Everything the tool must keep away from, in yards. Built by load_hazards() or directly by a test."""

    def __init__(self):
        self.water = set()        # (i, j) 1-yd cells, trusted (false ones already removed)
        self.water_raw = 0
        self.water_false = 0
        self.nogo = []            # (kind, cx, cy, r_yd, reason)
        self.nogo_poly = []       # (kind, [(x, y) yards], reason)
        self.drops = []           # (cx, cy, r)
        self.extra = []           # (cx, cy, r) learned this run (waterahead / edgeahead)

    def nogo_hit(self, q, kinds=None):
        for kind, cx, cy, r, why in self.nogo:
            if kinds and kind not in kinds:
                continue
            if dist(q, (cx, cy)) <= r + NOGO_MARGIN.get(kind, 1.0):
                return kind
        for kind, poly, why in self.nogo_poly:
            if kinds and kind not in kinds:
                continue
            if poly_inside(q, poly) or poly_edge_dist(q, poly) <= NOGO_MARGIN.get(kind, 1.0):
                return kind
        return None

    def water_near(self, q, keep=WATER_KEEP_YD):
        i0, j0 = int(math.floor(q[0] - keep - 1)), int(math.floor(q[1] - keep - 1))
        i1, j1 = int(math.floor(q[0] + keep + 1)), int(math.floor(q[1] + keep + 1))
        for i in range(i0, i1 + 1):
            for j in range(j0, j1 + 1):
                if (i, j) in self.water:
                    dx = max(i - q[0], 0.0, q[0] - (i + 1))
                    dy = max(j - q[1], 0.0, q[1] - (j + 1))
                    if dx * dx + dy * dy <= keep * keep:
                        return (i, j)
        return None

    def point_bad(self, q, a=None):
        """a = the segment start: a learned circle the character already stands in only forbids going deeper."""
        w = self.water_near(q)
        if w:
            return "water@%d,%d" % w
        k = self.nogo_hit(q)
        if k:
            return "nogo:" + k
        for cx, cy, r in self.drops:
            if dist(q, (cx, cy)) <= r:
                return "drop"
        for cx, cy, r in self.extra:
            d = dist(q, (cx, cy))
            if d <= r:
                if a is not None and dist(a, (cx, cy)) <= r and d >= dist(a, (cx, cy)) - 0.2:
                    continue
                return "learned"
        return None

    def segment_bad(self, a, b):
        for q in samples(a, b):
            why = self.point_bad(q, a)
            if why:
                return why
        return None

    def return_bad(self, a, b, free_yd=1.0):
        """Return walk: water / nogo / drop (not the circles learned this run), samples within free_yd of a skipped
        (the character stands there already and must be able to leave)."""
        for q in samples(a, b):
            if dist(q, a) <= free_yd:
                continue
            w = self.water_near(q)
            if w:
                return "water@%d,%d" % w
            k = self.nogo_hit(q)
            if k:
                return "nogo:" + k
            for cx, cy, r in self.drops:
                if dist(q, (cx, cy)) <= r:
                    return "drop"
        return None


def poly_inside(q, poly):
    x, y = q
    ins = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            ins = not ins
    return ins


def poly_edge_dist(q, poly):
    best = 1e18
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        ab = sub(b, a)
        L2 = dot(ab, ab)
        t = 0.0 if L2 < 1e-12 else max(0.0, min(1.0, dot(sub(q, a), ab) / L2))
        best = min(best, dist(q, add(a, ab, t)))
    return best


def nogo_kind(kind):
    """nogo.tsv kind -> the margin / refusal name used here (as navmap.read_nogo groups them)."""
    k = (kind or "").strip()
    if k.startswith("noexplore"):
        return "noexplore"
    if k in ("nostep", "levels", "avoid", "field"):
        return k
    if k in ("wcircle", "wpoly"):
        return "wcircle"
    return "circle"           # circle, poly and any other kind = HAZARD in navmap


def load_nogo(hz, datadir=DATA, log=print):
    """nogo.tsv rows -> hz.nogo (circles) and hz.nogo_poly (polygons), yards. Also used by build_queue.py."""
    for r in read_tsv(os.path.join(datadir, MAPID, "nogo.tsv")):
        try:
            v = [float(t) for t in (r.get("coords") or "").split()]
        except ValueError:
            log("nogo row not understood, kept as nothing: %s" % r)
            continue
        kind = nogo_kind(r.get("kind"))
        why = (r.get("reason") or "")[:60]
        if len(v) == 3:
            hz.nogo.append((kind, v[0] * SX, v[1] * SY, v[2], why))
        elif len(v) >= 6 and len(v) % 2 == 0:
            hz.nogo_poly.append((kind, [(v[i] * SX, v[i + 1] * SY) for i in range(0, len(v), 2)], why))
        elif v:
            log("nogo row not understood, kept as nothing: %s" % r)
    return hz


def load_hazards(goal_yd, datadir=DATA, log=print):
    hz = Hazards()
    d = os.path.join(datadir, MAPID)
    gx, gy = goal_yd
    B = LOAD_BOX_YD + 5

    def near(xm, ym):
        return abs(xm * SX - gx) <= B and abs(ym * SY - gy) <= B

    retract = set(r.get("src", "") for r in read_tsv(os.path.join(d, "retract.tsv")))
    raw = set()
    for r in read_tsv(os.path.join(d, "mmwater.tsv")):
        try:
            x, y = float(r["x"]), float(r["y"])
        except (KeyError, ValueError):
            continue
        if not near(x, y) or r.get("src", "") in retract:
            continue
        raw.add((int(math.floor(x * SX + 0.01)), int(math.floor(y * SY + 0.01))))
        try:
            if float(r.get("seen_yd", "99")) <= 25.0:
                i, j = int(round(x * SX)), int(round(y * SY))
                raw.update(((i - 1, j - 1), (i, j - 1), (i - 1, j), (i, j)))
        except ValueError:
            pass
    for r in read_tsv(os.path.join(d, "water.tsv")):
        try:
            x, y = float(r["x"]), float(r["y"])
        except (KeyError, ValueError):
            continue
        if near(x, y):
            raw.add((int(math.floor(x * SX + 0.01)), int(math.floor(y * SY + 0.01))))
    # clean walked points within the box: a water cell a clean track crosses is false water
    walked = set()
    p = os.path.join(d, "walked.tsv")
    if os.path.exists(p):
        t0 = time.time()
        with open(p, encoding="utf-8", errors="replace") as f:
            f.readline()
            for ln in f:
                v = ln.split("\t")
                if len(v) < 6:
                    continue
                try:
                    x, y = float(v[2]), float(v[3])
                except ValueError:
                    continue
                if not near(x, y):
                    continue
                try:
                    fl = int(v[5].strip(), 16)
                except ValueError:
                    continue
                if fl & F_DANGER:
                    continue
                walked.add((int(math.floor(x * SX)), int(math.floor(y * SY))))
        log("walked.tsv streamed in %.1f s: %d clean 1-yd cells within %d yd" % (time.time() - t0, len(walked), B))
    hz.water_raw = len(raw)
    for c in raw:
        cc = (c[0] + 0.5, c[1] + 0.5)
        false = False
        for i in range(c[0] - 1, c[0] + 2):
            for j in range(c[1] - 1, c[1] + 2):
                if (i, j) in walked and dist(cc, (i + 0.5, j + 0.5)) <= WALKED_CLEAN_YD + 0.01:
                    false = True
        if false:
            hz.water_false += 1
        else:
            hz.water.add(c)
    load_nogo(hz, datadir, log)
    for r in read_tsv(os.path.join(d, "falls.tsv")):
        for kx, ky in (("x0", "y0"), ("x1", "y1")):
            try:
                hz.drops.append((float(r[kx]) * SX, float(r[ky]) * SY, FALL_KEEP_YD))
            except (KeyError, ValueError):
                pass
    log("hazards: water cells %d trusted (%d raw, %d crossed by clean walked tracks), nogo shapes %d, drops %d"
        % (len(hz.water), hz.water_raw, hz.water_false, len(hz.nogo) + len(hz.nogo_poly), len(hz.drops)))
    return hz


# ------------------------------------------------------------------ executor
def parse_kv_line(out, step):
    found = None
    pat = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(step) + r" result=")
    for ln in (out or "").splitlines():
        m = pat.search(ln)
        if m:
            s = ln[m.start():].strip()
            d = {}
            for tok in s.split()[1:]:
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    d[k] = v
            d["raw"] = s
            found = d
    return found


def pos_of(s):
    try:
        v = [float(t) for t in s.split(",")[:2]]
        return (v[0], v[1])
    except (ValueError, AttributeError, IndexError):
        return None


def flags_of(s):
    try:
        return int(s, 16)
    except (TypeError, ValueError):
        return 0


class Executor(object):
    """The only place that talks to the game. Methods return plain dicts; positions in MAP units."""

    def __init__(self, cfg, outdir, log, route_dir):
        self.cfg = cfg
        self.log = log
        self.outdir = outdir
        self.route_dir = route_dir
        self.exe = os.path.join(WOWHELPER, cfg["exe"])
        self.prefix = list(cfg.get("prefix_steps") or []) + ["navset:combatrun:1", "navset:fallms:1000",
                                                              "navset:stalljump:0"]
        self.k = 0
        self.stamp = time.strftime("%H%M%S")

    def clock(self):
        return time.monotonic()

    def sleep(self, s):
        time.sleep(s)

    def _run(self, steps, timeout):
        if os.path.exists(STOP_FILE):
            raise Stop("stopped", "STOP file present before an executor call")
        line = ";".join(self.prefix + steps)
        self.log("exec: %s" % ";".join(steps))
        try:
            od = os.path.relpath(self.outdir, WOWHELPER)
        except ValueError:
            od = self.outdir
        try:
            cp = subprocess.run([self.exe, od, line], cwd=WOWHELPER,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise Stop("stopped", "executor did not return within %d s (killed; check the game for a held key)"
                       % timeout)
        out = cp.stdout.decode("utf-8", "replace")
        if "another helper process is already driving" in out:
            raise Stop("stopped", "another helper holds the executor's driver lock; nothing was sent")
        if any(ln.strip().startswith("MINIMIZED:") for ln in out.splitlines()):
            raise Stop("stopped", "the game window is minimized; nothing was sent")
        if "navset result=unknown name=stalljump" in out:
            raise Stop("stopped", "executor does not know navset:stalljump (reflex jumps cannot be switched off)")
        return out

    def hud(self):
        out = self._run(["hud"], HUD_TIMEOUT)
        d = parse_kv_line(out, "hud")
        if d is None or d.get("result") != "ok":
            raise Stop("stopped", "no good hud result line: %s" % out[-300:].replace("\n", " | "))
        return {"pos": pos_of(d.get("pos")), "flags1": flags_of(d.get("flags1")), "hash": d.get("hash"),
                "facing": d.get("heading"), "map": d.get("map"), "stalljump_ok": "StallJump=0" in out,
                "raw": d["raw"]}

    def walk(self, points, timeout=WALK_TIMEOUT, fallms=None):
        """points: [(x, y, flags)] in map units, the first is where the character stands."""
        self.k += 1
        path = os.path.join(self.route_dir, "route_probe_%s_%d.txt" % (self.stamp, self.k))
        with open(path, "w", encoding="ascii", newline="\n") as f:
            f.write("map %s\nscale %.1f %.1f\nmmscale 21.3\nmmscale_in 23.7\n" % (MAPID, SX, SY))
            for x, y, fl in points:
                f.write("p %.4f %.4f %s\n" % (x, y, fl))
        # the return walk (Probe.go_back sets return_jump) runs with the executor's reflex jump ON
        steps = (["navset:stalljump:1"] if getattr(self, "return_jump", False) else []) + \
            (["navset:fallms:%d" % fallms] if fallms else []) + \
            ["walk2:%s:%d" % (path.replace("\\", "/"), int(timeout))]
        out = self._run(steps, timeout + PAD_S)
        d = parse_kv_line(out, "walk2")
        if d is None:
            raise Stop("stopped", "no walk2 result line: %s" % out[-300:].replace("\n", " | "))
        idx = (d.get("idx") or "0/0").split("/")
        r = {"result": d.get("result"), "idx": safe_int(idx[0]), "n": safe_int(idx[-1]),
             "pos": pos_of(d.get("pos")), "flags1": flags_of(d.get("flags1")), "csv": None, "raw": d["raw"],
             "route": path, "fall_ms": 0, "csv_flags": 0}
        lg = d.get("log") or ""
        m = re.search(r"walk2_(\d+)\.csv", lg)
        if m:
            r["csv"] = int(m.group(1))
            r["fall_ms"], r["csv_flags"] = csv_scan(lg if os.path.isabs(lg) else os.path.join(WOWHELPER, lg))
        return r

    def interact(self, npc, x, y, steps, sight, face):
        out = self._run(["navset:iamaxyd:%d" % int(sight),
                         "interact2:%s:%.4f:%.4f:close:%d:%d:%d" % (npc, x, y, steps, int(sight), int(round(face)) % 360)],
                        IA_TIMEOUT + PAD_S)
        d = parse_kv_line(out, "interact2")
        if d is None:
            raise Stop("stopped", "no interact2 result line: %s" % out[-300:].replace("\n", " | "))
        path = []
        for t in (d.get("path") or "-").split("|"):
            p = pos_of(t)
            if p:
                path.append(p)
        return {"result": d.get("result"), "how": d.get("how", "-"), "stand": d.get("stand", "-"),
                "pos": pos_of(d.get("pos")), "path": path, "flags1": flags_of(d.get("flags1")), "raw": d["raw"]}


def csv_scan(path):
    """Longest FALLING run (ms) and the OR of all flags1 in a walk2 track."""
    longest, start, allf = 0, None, 0
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            hdr = f.readline().strip().split(",")
            im, ifl = hdr.index("ms"), hdr.index("flags1")
            for ln in f:
                v = ln.strip().split(",")
                try:
                    ms, fl = int(float(v[im])), int(v[ifl], 16)
                except (ValueError, IndexError):
                    continue
                allf |= fl
                if fl & F_FALLING:
                    start = ms if start is None else start
                    longest = max(longest, ms - start)
                else:
                    start = None
    except (OSError, ValueError):
        pass
    return longest, allf


# ------------------------------------------------------------------ the probe
class Probe(object):
    def __init__(self, ex, hz, npc, goal_map, log, max_seconds=MAX_SECONDS, max_probes=MAX_PROBES,
                 do_return=True, return_after_success=None, hash_want=None, siblings=None):
        self.ex, self.hz, self.npc, self.log = ex, hz, str(npc), log
        # 2026-11-26 queue: the return walk is ON after a success too unless switched off (do_return=False)
        if return_after_success is None:
            return_after_success = do_return
        self.siblings = list(siblings or [])[:MAX_SIBLINGS]     # [(id, (x, y) map units)]
        self.also = []                                          # [(id, "window"|"silent"|"no")]
        self.sib_calls = 0
        self.main_reached = None
        self.S = None
        self.back = None
        self.G = yd(goal_map)
        self.goal_map = goal_map
        self.max_seconds, self.max_probes = max_seconds, max_probes
        self.do_return, self.return_after_success = do_return, return_after_success
        self.hash_want = hash_want
        self.probes = 0
        self.interacts = 0
        self.csvs = []
        self.spine = []           # yards, positions the character actually stood on / passed, in order
        self.contacts = []
        self.indoors = False
        self.t0 = None
        self.stand = None

    # ---- the one place the budgets live
    def budget(self, what):
        if os.path.exists(STOP_FILE):
            raise Stop("stopped", "STOP file present")
        el = self.ex.clock() - self.t0
        if el >= self.max_seconds:
            raise Budget("seconds %.0f >= %.0f before %s" % (el, self.max_seconds, what))
        if self.probes >= self.max_probes:
            raise Budget("probes %d >= %d before %s" % (self.probes, self.max_probes, what))
        if what == "interact" and self.interacts >= MAX_INTERACT:
            raise Budget("interact2 calls %d >= %d" % (self.interacts, MAX_INTERACT))
        self.probes += 1

    def here(self):
        return self.spine[-1]

    def check_flags(self, r, what):
        fl = r.get("flags1", 0) | r.get("csv_flags", 0) & (F_SWIM | F_SUBMERGED)
        fm = r.get("fall_ms", 0) or 0
        indoor = self.indoors or bool(fl & F_INDOORS)
        hard_ms = CSV_FALL_HARD_IN_MS if indoor else CSV_FALL_HARD_MS
        hard = r.get("result") == "fall" or fl & (F_SWIM | F_SUBMERGED) or fm > hard_ms
        step = not hard and fm > CSV_FALL_MS
        if step:
            # 2026-11-26: a crate / porch step of 1-2 yd (484 ms in the air) is not danger: check the hud
            self.ex.sleep(0.6)
            h = self.ex.hud()
            hf = h.get("flags1", 0)
            if hf & F_DANGER or not h.get("pos"):
                hard = True
                fl |= hf
                if h.get("pos"):
                    r["pos"] = h["pos"]
            else:
                t = fm / 1000.0
                self.log("%s: step of %d ms (about %.1f yd), going on; hud pos %s flags1=0x%x"
                         % (what, fm, 0.5 * 19.3 * t * t, self.fmt(h["pos"]), hf))
                r["pos"] = h["pos"]
                if "pos_yd" in r:
                    r["pos_yd"] = yd(h["pos"])
                r["flags1"] = (r.get("flags1", 0) & ~F_FALLING) | (hf & (F_INDOORS | F_COMBAT | F_DEAD | F_GHOST))
                r["step"] = True
                fl = r["flags1"]
        if not hard and not step and fl & F_FALLING:
            # FALLING only in the last sample (a porch step of half a yard): wait, read the hud once (read-only)
            self.ex.sleep(0.6)
            h = self.ex.hud()
            hf = h.get("flags1", 0)
            if hf & F_DANGER or not h.get("pos"):
                hard = True
                fl |= hf
                if h.get("pos"):
                    r["pos"] = h["pos"]
            else:
                self.log("%s: small step (fall %s ms), going on; hud pos %s flags1=0x%x"
                         % (what, r.get("fall_ms", 0), self.fmt(h["pos"]), hf))
                if not r.get("pos") or dist(yd(h["pos"]), yd(r["pos"])) > 0.5:
                    r["pos"] = h["pos"]
                    if "pos_yd" in r:
                        r["pos_yd"] = yd(h["pos"])
                r["flags1"] = (r.get("flags1", 0) & ~F_FALLING) | (hf & (F_INDOORS | F_COMBAT | F_DEAD | F_GHOST))
        if hard:
            raise Stop("danger", "%s: fall/swim (result=%s flags1=0x%x fall_ms=%s) at %s; standing still, "
                       "human needed; character left at map %s (walk it back from there)"
                       % (what, r.get("result"), fl, r.get("fall_ms", 0), self.fmt(r.get("pos")),
                          self.fmt(r.get("pos"))))
        if r.get("flags1", 0) & (F_DEAD | F_GHOST):
            raise Stop("danger", "%s: dead or ghost" % what)
        if r.get("flags1", 0) & F_INDOORS:
            self.indoors = True
        if r.get("flags1", 0) & F_COMBAT:
            raise Budget("in combat after %s" % what)

    def fmt(self, p):
        return "%.4f,%.4f" % p if p else "-"

    def walk(self, pts_yd, flags, what, fallms=None, last_flags=None):
        """pts_yd: targets (yards). Route = here + targets. Returns the walk dict with 'pos_yd'."""
        self.budget("walk")
        route = [(mp(self.here())[0], mp(self.here())[1], "run")]
        for k, q in enumerate(pts_yd):
            fl = flags[k] if isinstance(flags, list) else flags
            if k == len(pts_yd) - 1:
                fl = (last_flags or flags) + " stop"
            m = mp(q)
            route.append((m[0], m[1], fl))
        r = self.ex.walk(route, WALK_TIMEOUT, fallms)
        if r.get("csv") is not None:
            self.csvs.append(r["csv"])
        res = r.get("result")
        if r.get("pos") is None:
            raise Stop("stopped", "%s: walk2 gave no position (%s)" % (what, res))
        r["pos_yd"] = yd(r["pos"])
        self.log("%s: walk2 %s idx=%s/%s pos=%s flags1=0x%x csv=%s" % (what, res, r.get("idx"), r.get("n"),
                                                                     self.fmt(r["pos"]), r.get("flags1", 0), r.get("csv")))
        self.check_flags(r, what)
        if res in STOP_WALK:
            raise Stop("stopped", "%s: walk2 result=%s; standing still" % (what, res))
        if r.get("step"):
            # a step down / up: a wall contact at the hud position, never "arrived"
            r["pos_yd"] = yd(r["pos"])
            if res == "arrived":
                res = r["result"] = "stall"
                r["idx"] = len(pts_yd)
        if res not in GOOD_WALK:
            self.log("%s: unknown walk2 result=%s counted as a wall contact" % (what, res))
        # spine: route points reached before the stop, then the real position
        reached = len(pts_yd) if res == "arrived" else max(0, min(r.get("idx", 1), len(pts_yd) + 1) - 1)
        for q in pts_yd[:reached]:
            if res != "arrived" or q is not pts_yd[-1]:
                self.spine.append(q)
        self.spine.append(r["pos_yd"])
        if res in ("waterahead", "edgeahead", "voidahead", "levelchange"):
            tgt = pts_yd[min(max(r.get("idx", 1) - 1, 0), len(pts_yd) - 1)]
            u = unit(sub(tgt, r["pos_yd"]))
            self.hz.extra.append((r["pos_yd"][0] + 3 * u[0], r["pos_yd"][1] + 3 * u[1], 3.0))
            self.log("%s: %s ahead -> learned hazard circle 3 yd at %s" % (what, res, self.fmt(mp(add(r["pos_yd"], u, 3)))))
        if r.get("step"):
            tgt = pts_yd[min(max(r.get("idx", 1) - 1, 0), len(pts_yd) - 1)]
            u = unit(sub(tgt, r["pos_yd"]))
            if dist(tgt, r["pos_yd"]) < 0.3 and len(self.spine) >= 2:
                u = unit(sub(r["pos_yd"], self.spine[-2]))
            c = add(r["pos_yd"], u, 1.5)
            self.hz.extra.append((c[0], c[1], 2.5))
            self.log("%s: step -> learned hazard circle 2.5 yd at %s" % (what, self.fmt(mp(c))))
        return r

    def talk(self, what):
        self.budget("interact")
        self.interacts += 1
        face = bearing(self.here(), self.G)
        r = self.ex.interact(self.npc, self.goal_map[0], self.goal_map[1], IA_STEPS, SIGHT_YD, face)
        self.after_ia(r, what)
        res = r.get("result")
        if res == "window" or (res == "silent" and r.get("how") == "hardkey"):
            self.last_ia = res
            st = r.get("stand") or "-"
            self.stand = st if st != "-" else self.fmt(r.get("pos"))
            return res
        if res in STOP_IA:
            raise Stop("stopped", "%s: interact2 result=%s" % (what, res))
        return None

    def after_ia(self, r, what):
        """Shared by talk() and the siblings: flags, one read-only hud, interact2 path + position onto the spine."""
        self.log("%s: interact2 %s how=%s stand=%s pos=%s path=%d pts" % (what, r.get("result"), r.get("how"),
                                                                        r.get("stand"), self.fmt(r.get("pos")),
                                                                        len(r.get("path") or [])))
        self.check_flags(r, what)
        # the interact2 line carries no flags1: read the hud (read-only, sends no key) for a fall / swim after its steps
        h = self.ex.hud()
        hc = {"flags1": h.get("flags1", 0), "pos": h.get("pos")}
        self.check_flags(hc, what + " (hud after interact2)")
        h = dict(h, pos=hc.get("pos"))
        if h.get("pos") and (not r.get("pos") or dist(yd(h["pos"]), yd(r["pos"])) > 1.0):
            self.log("%s: hud pos %s differs from interact2 pos %s; using the hud" % (what, self.fmt(h["pos"]),
                                                                                  self.fmt(r.get("pos"))))
            r["path"] = []
            r["pos"] = h["pos"]
        if r.get("pos"):
            p = yd(r["pos"])
            path = [yd(q) for q in (r.get("path") or [])]
            if path and dist(path[-1], p) <= 0.5:
                self.spine.extend(path)
            if dist(p, self.here()) > 0.3:
                self.spine.append(p)
        return r

    def try_siblings(self):
        """--siblings: one interact2 each from where the character stands; own budget (40 s and 1 call each)."""
        if not self.siblings:
            return
        t0 = self.ex.clock()
        limit = SIB_SECONDS * len(self.siblings)
        for sid, pos in self.siblings:
            if os.path.exists(STOP_FILE):
                raise Stop("stopped", "STOP file present before sibling %s" % sid)
            if self.ex.clock() - t0 >= limit or self.sib_calls >= len(self.siblings):
                self.log("sibling budget used up before %s" % sid)
                self.also.append((sid, "no"))
                continue
            self.sib_calls += 1
            face = bearing(self.here(), yd(pos))
            try:
                r = self.ex.interact(sid, pos[0], pos[1], SIB_STEPS, SIB_SIGHT_YD, face)
                self.after_ia(r, "sibling %s" % sid)
            except Budget as b:
                self.log("sibling %s: %s; no more siblings" % (sid, b))
                self.also.append((sid, "no"))
                for s2, p2 in self.siblings[len(self.also):]:
                    self.also.append((s2, "no"))
                return
            res = r.get("result")
            if res == "window" or (res == "silent" and r.get("how") == "hardkey"):
                self.also.append((sid, res))
            else:
                self.also.append((sid, "no"))
                if res in STOP_IA:
                    raise Stop("stopped", "sibling %s: interact2 result=%s" % (sid, res))

    def also_str(self):
        return ",".join("%s:%s" % (s, w) for s, w in self.also) or "-"

    def where_msg(self):
        """Appended to every final msg: back at the start or where the character stands."""
        if self.S is None or not self.spine:
            return ""
        d = dist(self.here(), self.S)
        self.back = d <= 2.0
        if self.back:
            return "back at the start (%.1f yd)" % d
        return "standing at %s, %.1f yd from the start" % (self.fmt(mp(self.here())), d)

    # ---- phases
    def approach(self, what):
        """Walk toward the NPC in 3 yd points until a wall. Returns ('near'|'contact'|'cut', n)."""
        a = self.here()
        u = unit(sub(self.G, a))
        L = dist(a, self.G) - APPROACH_SHORT_YD
        pts = []
        k = 1
        while k * STEP_YD < L and k < 20:
            pts.append(add(a, u, k * STEP_YD))
            k += 1
        if L > 0.5:
            pts.append(add(a, u, L))
        ok = []
        prev = a
        for q in pts:
            why = self.hz.segment_bad(prev, q)
            if why:
                self.log("%s: approach cut at %s (%s)" % (what, self.fmt(mp(q)), why))
                break
            ok.append(q)
            prev = q
        if not ok:
            return "cut", u
        # run pace on the street, walk pace within WALK_NEAR_YD of the NPC (a doorway, steps, a rail inside)
        fl = ["walk narrow noedge" if (self.indoors or dist(q, self.G) <= WALK_NEAR_YD) else "run narrow noedge"
              for q in ok]
        r = self.walk(ok, fl, what, fallms=FALLMS_IN, last_flags=fl[-1])
        res = r["result"]
        if res == "arrived":
            if dist(r["pos_yd"], self.G) <= APPROACH_SHORT_YD + 1.5 or self.indoors:
                return "near", u
            return "cut", u
        if self.indoors:
            return "near", u
        if res == "waterahead":
            return "cut", u
        self.contacts.append(r["pos_yd"])
        return "contact", u

    def ladder(self, c0, n):
        """Stations along the wall. Returns ('gap', None) or ('none', reason)."""
        face_contacts = [c0]
        base, nn = c0, n
        t = (nn[1], -nn[0])
        fails = {1: 0, -1: 0}
        dead = set()
        tried = 0
        for k in STATIONS:
            side = 1 if k > 0 else -1
            if side in dead:
                continue
            tried += 1
            wall = add(base, nn, CONTACT_WALL_YD)          # a point on the wall line
            w_k = add(wall, t, k)
            backoff = add(self.here(), nn, -STANDOFF_YD)
            standoff = add(w_k, nn, -STANDOFF_YD)
            poke = add(w_k, nn, POKE_YD)
            why = (self.hz.segment_bad(self.here(), backoff) or self.hz.segment_bad(backoff, standoff)
                   or self.hz.segment_bad(standoff, poke))
            if why:
                fails[side] += 1
                self.log("station %+.0f skipped (%s)" % (k, why))
                if fails[side] >= 2:
                    dead.add(side)
                continue
            # the poke goes past the wall line into ground nobody walked: walk pace and the short fall limit
            r = self.walk([backoff, standoff, poke], ["run narrow noedge", "run narrow noedge", "walk narrow noedge"],
                          "station %+.0f" % k, fallms=FALLMS_IN, last_flags="walk narrow noedge")
            res, idx, p = r["result"], r["idx"], r["pos_yd"]
            depth = dot(sub(p, wall), nn)
            if r.get("step"):
                # a crate / step on the way: this side ends here (no further station in that direction)
                self.log("station %+.0f: step down/up at %s -> side %s ends" % (k, self.fmt(mp(p)),
                                                                              "+" if side > 0 else "-"))
                dead.add(side)
                if len(dead) == 2:
                    break
                continue
            if self.indoors:
                return "gap", nn
            if res == "arrived" or depth >= GAP_DEPTH_YD:
                self.log("station %+.0f: past the wall line by %.1f yd -> gap" % (k, depth))
                return "gap", nn
            # stall, offroute or an unknown word on the poke leg = a contact; the "...ahead" words end the side below
            if res not in ("waterahead", "edgeahead", "voidahead", "levelchange") and idx >= 3:
                if depth < -PILLAR_YD:
                    self.log("station %+.0f: contact %.1f yd before the line (pillar/rail), ignored" % (k, depth))
                    fails[side] += 1
                else:
                    fails[side] = 0
                    face_contacts.append(p)
                    self.contacts.append(p)
                    near = [q for q in face_contacts if abs(dot(sub(q, base), nn)) <= PILLAR_YD]
                    if len(near) >= 2 and max(dist(a, b) for a in near for b in near) >= 1.5:
                        pt, n2, t2 = fit_line(near, nn, self.G)
                        # keep the station offsets measured from c0's foot on the new line
                        base = add(pt, t2, dot(sub(c0, pt), t2))
                        nn, t = n2, t2
                        self.log("refit wall: heading of n %.0f deg from %d contacts" % (bearing((0, 0), nn), len(near)))
                if fails[side] >= 2:
                    dead.add(side)
                continue
            # blocked on the way to the station, or water / edge ahead: that side ends
            self.log("station %+.0f: %s at idx %d -> side %s ends" % (k, res, idx, "+" if side > 0 else "-"))
            dead.add(side)
            if len(dead) == 2:
                break
        return "none", "ladder: %d stations, no gap" % tried

    def enter(self, n):
        """One walk-pace poke along the wall normal n past the gap."""
        q = add(self.here(), n, ENTER_YD)
        why = self.hz.segment_bad(self.here(), q)
        if why:
            self.log("enter poke skipped (%s)" % why)
            return
        self.walk([q], "walk narrow noedge", "enter", fallms=FALLMS_IN, last_flags="walk narrow noedge door")

    def run(self):
        self.t0 = self.ex.clock()
        h = self.ex.hud()
        if not h.get("pos"):
            return self.finish("stopped", "hud gave no position")
        self.log("hud: %s" % h["raw"])
        self.S = yd(h["pos"])
        self.spine = [self.S]
        self.indoors = bool(h.get("flags1", 0) & F_INDOORS)
        if not h.get("stalljump_ok"):
            return self.finish("stopped", "navset:stalljump:0 was not confirmed by the executor (reflex jumps)")
        if self.hash_want and str(h.get("hash")) != str(self.hash_want):
            return self.finish("refused", "hud hash=%s is not navchar %s" % (h.get("hash"), self.hash_want))
        fl = h["flags1"]
        if fl & (F_COMBAT | F_DEAD | F_GHOST | F_DANGER):
            return self.finish("refused", "flags1=0x%x (combat/dead/ghost/swim/falling)" % fl)
        S = yd(h["pos"])
        self.S = S
        self.spine = [S]
        d0 = dist(S, self.G)
        self.indoors = bool(fl & F_INDOORS)
        self.started_indoors = self.indoors
        if not self.indoors and (d0 > START_MAX_YD or d0 < START_MIN_YD):
            return self.finish("refused", "start is %.1f yd from the NPC (allowed %.0f-%.0f)" % (d0, START_MIN_YD,
                                                                                               START_MAX_YD))
        k = self.hz.nogo_hit(S, REFUSE_KINDS)
        if k:
            return self.finish("refused", "start lies in a nogo %s area" % k)
        try:
            # 1: talk from the start (catches the label seen through a doorway)
            if self.talk("start") :
                return self.success()
            for ap in range(MAX_APPROACHES):
                if self.indoors:
                    return self.inside()
                kind, u = self.approach("approach %d" % (ap + 1))
                if kind == "near":
                    return self.inside()
                if kind == "cut":
                    raise Budget("the line toward the NPC is closed (water / nogo / drop) or ends short of it")
                c0 = self.here()
                res, why = self.ladder(c0, u)
                if res == "none":
                    raise Budget(why)
                if not self.indoors:
                    self.enter(why)
                if self.indoors:
                    return self.inside()
                if self.talk("at gap"):
                    return self.success()
                if self.indoors:
                    return self.inside()
            raise Budget("%d approaches without getting in" % MAX_APPROACHES)
        except Budget as b:
            return self.fail(str(b))

    def inside(self):
        """Indoors (or close to the NPC): interact2, then at most one walk poke toward the NPC and again."""
        try:
            if self.talk("inside"):
                return self.success()
            u = unit(sub(self.G, self.here()))
            L = min(INDOOR_POKE_YD, dist(self.here(), self.G) - APPROACH_SHORT_YD)
            if L > 0.7:
                q = add(self.here(), u, L)
                why = self.hz.segment_bad(self.here(), q)
                if not why:
                    self.walk([q], "walk narrow noedge", "inside poke", fallms=FALLMS_IN)
                    if self.talk("inside 2"):
                        return self.success()
                else:
                    self.log("inside poke skipped (%s)" % why)
            raise Budget("inside but interact2 did not reach the NPC")
        except Budget as b:
            return self.fail(str(b))

    def success(self):
        res = "window" if self.stand else "silent"
        self.main_reached = self.last_ia or res
        msg = "reached"
        self.try_siblings()
        if self.siblings:
            msg += "; siblings %s" % self.also_str()
        if self.return_after_success:
            r = self.go_back()
            msg += "; " + r
        else:
            msg += "; --no-return: standing still"
        w = self.where_msg()
        if w and w not in msg:
            msg += "; " + w
        return self.finish(self.main_reached, msg)

    def fail(self, why):
        self.log("giving up: %s" % why)
        msg = why
        if getattr(self, "started_indoors", False):
            msg += "; started indoors: only the sight approach was tried; start from the street side"
        if self.indoors and self.siblings:
            self.try_siblings()
            msg += "; siblings %s" % self.also_str()
        if self.do_return:
            msg += "; " + self.go_back()
        else:
            msg += "; --no-return: standing still"
        w = self.where_msg()
        if w and w not in msg:
            msg += "; " + w
        return self.finish("notfound", msg)

    def go_back(self):
        """Return walk with stalljump:1; after two stalls on the spine one straight walk2 to S (<= 25 yd, checked);
        a final read-only hud sets the position the back= field is judged on."""
        self.ex.return_jump = True
        try:
            msg = self.go_back_spine()
            if msg.startswith("return stalled twice"):
                msg += "; " + self.straight_back()
        finally:
            self.ex.return_jump = False
        try:
            h = self.ex.hud()
            if h.get("pos"):
                p = yd(h["pos"])
                if dist(p, self.here()) > 0.3:
                    self.spine.append(p)
        except Stop as e:
            msg += "; hud after the return failed (%s)" % e.msg
        return msg

    def straight_back(self):
        a, S = self.here(), self.S
        L = dist(a, S)
        if L > STRAIGHT_MAX_YD:
            return "straight last try skipped (%.1f yd > %.0f)" % (L, STRAIGHT_MAX_YD)
        why = self.hz.return_bad(a, S, 1.0)
        if why:
            return "straight last try skipped (%s)" % why
        if os.path.exists(STOP_FILE):
            raise Stop("stopped", "STOP file present before the straight return; standing at %s" % self.fmt(mp(a)))
        r = self.ex.walk([(mp(a)[0], mp(a)[1], "run"), (mp(S)[0], mp(S)[1], "run narrow stop")], STRAIGHT_TIMEOUT,
                         None)
        if r.get("csv") is not None:
            self.csvs.append(r["csv"])
        self.log("return straight: walk2 %s idx=%s/%s pos=%s" % (r.get("result"), r.get("idx"), r.get("n"),
                                                              self.fmt(r.get("pos"))))
        try:
            self.check_flags(r, "return straight")
        except Budget:
            pass
        p = yd(r["pos"]) if r.get("pos") else self.here()
        self.spine.append(p)
        if r.get("result") in STOP_WALK:
            raise Stop("stopped", "return straight: walk2 result=%s; standing at %s" % (r.get("result"),
                                                                                       self.fmt(mp(p))))
        return "straight last try %s, %.1f yd from the start" % (r.get("result"), dist(p, S))

    def go_back_spine(self):
        """Walk the spine reversed (loops cut where the path passes the same spot), own budget."""
        path = list(reversed(self.spine))
        cut = []
        i = 0
        while i < len(path):
            cut.append(path[i])
            j = len(path) - 1
            while j > i + 1 and dist(path[j], path[i]) > 1.0:
                j -= 1
            i = j if j > i + 1 else i + 1
        pts = []
        for q in cut[1:]:
            if not pts or dist(q, pts[-1]) >= 0.7:
                pts.append(q)
        if not pts or dist(self.here(), self.S) <= 1.0:
            return "already at the start"
        if dist(pts[-1], self.S) > 0.3:
            pts.append(self.S)
        t0 = self.ex.clock()
        calls = 0
        retried = False
        while pts:
            if os.path.exists(STOP_FILE):
                raise Stop("stopped", "STOP file present during the return; standing at %s" % self.fmt(mp(self.here())))
            if calls >= RET_MAX_CALLS or self.ex.clock() - t0 > RET_MAX_SECONDS:
                return "return budget used up at %s" % self.fmt(mp(self.here()))
            chunk = pts[:8]
            prev = self.here()
            for q in chunk:
                why = self.hz.return_bad(prev, q, 1.0 if prev is self.here() else 0.0)
                if why:
                    return "return path closed (%s) toward %s; standing at %s" % (why, self.fmt(mp(q)),
                                                                                  self.fmt(mp(self.here())))
                prev = q
            calls += 1
            route = [(mp(self.here())[0], mp(self.here())[1], "run")]
            for k, q in enumerate(chunk):
                route.append((mp(q)[0], mp(q)[1], "run narrow" + (" stop" if k == len(chunk) - 1 else "")))
            r = self.ex.walk(route, 40, None)
            if r.get("csv") is not None:
                self.csvs.append(r["csv"])
            self.log("return: walk2 %s idx=%s/%s pos=%s" % (r.get("result"), r.get("idx"), r.get("n"),
                                                         self.fmt(r.get("pos"))))
            try:
                self.check_flags(r, "return")
            except Budget:
                pass
            p = yd(r["pos"]) if r.get("pos") else self.here()
            self.spine.append(p)
            if r.get("result") in STOP_WALK:
                raise Stop("stopped", "return: walk2 result=%s; standing at %s" % (r.get("result"), self.fmt(mp(p))))
            if r.get("result") == "arrived" and dist(p, chunk[-1]) <= 1.0:
                pts = pts[len(chunk):]
                continue
            if retried:
                return "return stalled twice; standing at %s" % self.fmt(mp(p))
            retried = True
            self.ex.sleep(2.0)
            k = min(range(len(pts)), key=lambda i: dist(pts[i], p))
            pts = pts[k:]
        return "back at the start (%.1f yd)" % dist(self.here(), self.S)

    last_ia = None

    def finish(self, result, msg):
        self.result, self.msg = result, msg
        return result


class Budget(Exception):
    pass


def pre_refuse(npc, G, hz, hold):
    """Reasons to refuse before any key: hold list, NPC in a levels / keep-away area."""
    if hold is None:
        return "menu_config.json unreadable (hold_npcs)"
    if str(npc) in hold:
        return "npc is in hold_npcs (%s)" % hold.get(str(npc), "hold")
    k = hz.nogo_hit(G, REFUSE_KINDS)
    if k:
        return "the NPC lies in a nogo %s area (with margin)" % k
    return None


# ------------------------------------------------------------------ main
def barwatch_running():
    try:
        out = subprocess.run(["tasklist"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=15).stdout
        return b"barwatch.exe" in out.lower()
    except (OSError, subprocess.TimeoutExpired):
        return True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("npc")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--from", dest="frm", nargs=2, type=float)
    ap.add_argument("--max-seconds", type=float, default=MAX_SECONDS)
    ap.add_argument("--max-probes", type=int, default=MAX_PROBES)
    ap.add_argument("--siblings", default="", help="id:x:y[,id:x:y...] map units, tried after the main NPC")
    ap.add_argument("--return", dest="ret", action="store_true", default=True,
                    help="walk back to the start after window / silent / notfound (default ON)")
    ap.add_argument("--no-return", action="store_true")
    ap.add_argument("--return-after-success", action="store_true", help="(kept for old commands; now the default)")
    ap.add_argument("--keep-barwatch-stop", action="store_true")
    ap.add_argument("--outdir", default=None)
    a = ap.parse_args(argv)
    with open(os.path.join(DATA, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    outdir = a.outdir or os.path.normpath(os.path.join(WOWHELPER, cfg.get("outdir", "..\\logs\\nav2")))
    stamp = time.strftime("%H%M%S")
    logf = None
    if not a.dry:
        logf = open(os.path.join(outdir, "doorprobe_%s_%s.txt" % (a.npc, stamp)), "a", encoding="utf-8",
                    newline="\n")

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
    state = {"result": "refused", "msg": "", "stand": "-", "csv": [], "probes": 0, "also": "-", "start": "-",
             "end": "-", "back": "1", "indoors": "0", "near": "-"}
    touched = False
    pr = None
    try:
        sibs = parse_siblings(a.siblings)
        if sibs is None:
            state["msg"] = "--siblings not understood (want id:x:y,id:x:y,...)"
            return 2
        tg = load_target(a.npc)
        hold = load_hold()
        if tg is None:
            state["msg"] = "npc %s not in targets.tsv" % a.npc
            return 2
        G = yd((tg["x"], tg["y"]))
        log("target %s %s at %.4f,%.4f (state %s)" % (a.npc, tg["name"], tg["x"], tg["y"], tg["state"]))
        hz = load_hazards(G, log=log)
        why = pre_refuse(a.npc, G, hz, hold)
        if why:
            state["msg"] = why
            return 2
        if a.dry:
            return dry_plan(a, tg, G, hz, log, state)
        if os.path.exists(STOP_FILE):
            state["result"], state["msg"] = "stopped", "STOP file present"
            return 3
        # remove BARWATCH_STOP at the end only when this run created it (the main session's hand work keeps its own)
        touched = not os.path.exists(BARWATCH_STOP)
        open(BARWATCH_STOP, "a").close()
        for i in range(10):
            if not barwatch_running():
                break
            time.sleep(1.0)
        else:
            state["msg"] = "barwatch.exe still running 10 s after BARWATCH_STOP"
            return 3
        ex = Executor(cfg, outdir, log, outdir)
        hw = None
        for s in cfg.get("prefix_steps") or []:
            if s.startswith("navchar:"):
                hw = s.split(":", 1)[1]
        do_ret = a.ret and not a.no_return
        pr = Probe(ex, hz, a.npc, (tg["x"], tg["y"]), log, a.max_seconds, a.max_probes, do_ret,
                   do_ret, hw, sibs)
        try:
            pr.run()
        except Stop as e:
            pr.result, pr.msg = e.result, e.msg
            if pr.main_reached:
                pr.msg += " (the main NPC had been reached: %s)" % pr.main_reached
        state.update(result=pr.result, msg=pr.msg, stand=pr.stand or "-", csv=pr.csvs, probes=pr.probes)
        return 0 if pr.result in ("window", "silent") else 1
    except KeyboardInterrupt:
        state["result"], state["msg"] = "stopped", "KeyboardInterrupt (an executor call may have been killed: " \
                                                   "check the game for a held key)"
        return 3
    except Exception as e:      # noqa: any bug ends here, standing still, BARWATCH_STOP still removed below
        state["result"], state["msg"] = "stopped", "internal error %s: %s" % (type(e).__name__, e)
        return 3
    finally:
        if touched and not a.keep_barwatch_stop:
            try:
                os.remove(BARWATCH_STOP)
            except OSError:
                pass
        if pr is not None:
            final_fields(pr, state)
        line = ("DOORPROBE npc=%s result=%s stand=%s csv=%s probes=%d seconds=%.0f also=%s start=%s end=%s back=%s "
                "indoors=%s near=%s msg=%s") % (
            a.npc, state["result"], state["stand"], ",".join(str(c) for c in state["csv"]) or "-",
            state["probes"], time.monotonic() - t_start, state["also"], state["start"], state["end"], state["back"],
            state["indoors"], state["near"], state["msg"].replace("\n", " "))
        log(line)
        if logf:
            logf.close()


def parse_siblings(s):
    """'id:x:y,id:x:y' -> [(id, (x, y))]; '' -> []; anything odd -> None."""
    out = []
    for tok in (s or "").replace(";", ",").split(","):
        tok = tok.strip()
        if not tok:
            continue
        v = tok.split(":")
        if len(v) != 3 or not v[0].isdigit():
            return None
        try:
            out.append((v[0], (float(v[1]), float(v[2]))))
        except ValueError:
            return None
    return out


def final_fields(pr, state):
    """also= start= end= back= indoors= of the final line, from a Probe that ran (or was refused)."""
    state["also"] = pr.also_str()
    state["indoors"] = "1" if pr.indoors else "0"
    moved = pr.probes > 0 or pr.sib_calls > 0
    if pr.S is None or not pr.spine:
        state["back"] = "0" if moved else "1"
        return
    if pr.result in ("notfound", "danger", "stopped"):
        state["near"] = "%.1f" % min(dist(q, pr.G) for q in pr.spine)
    state["start"] = "%.4f,%.4f" % mp(pr.S)
    state["end"] = "%.4f,%.4f" % mp(pr.here())
    if pr.result in ("danger", "stopped") and moved:
        state["back"] = "0"         # the last position is not trusted after a stop
    else:
        state["back"] = "1" if dist(pr.here(), pr.S) <= 2.0 else "0"


def dry_plan(a, tg, G, hz, log, state):
    if a.frm:
        S = yd(tuple(a.frm))
        src = "--from"
    else:
        S = suggest_start(G, log)
        src = "nearest clean walked point 6-25 yd from the NPC"
    if S is None:
        state["result"], state["msg"] = "notfound", "no start given and no walked point 6-25 yd away"
        return 1
    log("start %s (%s), %.1f yd from the NPC, bearing %.0f" % ("%.4f,%.4f" % mp(S), src, dist(S, G), bearing(S, G)))
    u = unit(sub(G, S))
    L = dist(S, G) - APPROACH_SHORT_YD
    prev = S
    k = 1
    while k * STEP_YD < L + STEP_YD:
        q = add(S, u, min(k * STEP_YD, L))
        why = hz.segment_bad(prev, q)
        log("approach point %d %.4f,%.4f %s" % (k, mp(q)[0], mp(q)[1], why or "ok"))
        if why:
            break
        prev = q
        k += 1
    c0 = prev
    t = (u[1], -u[0])
    wall = add(c0, u, CONTACT_WALL_YD)
    log("first ring (if the wall were met at the last approach point):")
    for s in STATIONS:
        w = add(wall, t, s)
        so, pk = add(w, u, -STANDOFF_YD), add(w, u, POKE_YD)
        why = hz.segment_bad(so, pk)
        log("  station %+.0f standoff %.4f,%.4f poke %.4f,%.4f %s" % (s, mp(so)[0], mp(so)[1], mp(pk)[0], mp(pk)[1],
                                                                   why or "ok"))
    near = sorted(hz.water, key=lambda c: dist((c[0] + .5, c[1] + .5), G))[:12]
    log("trusted water cells nearest the NPC (yd cells -> map): %s" % " ".join(
        "%.2f,%.2f" % mp((c[0] + .5, c[1] + .5)) for c in near) or "-")
    state["result"], state["msg"] = "notfound", "dry run, nothing sent"
    return 0


def suggest_start(G, log):
    best = None
    p = os.path.join(DATA, MAPID, "walked.tsv")
    with open(p, encoding="utf-8", errors="replace") as f:
        f.readline()
        for ln in f:
            v = ln.split("\t")
            if len(v) < 6:
                continue
            try:
                q = (float(v[2]) * SX, float(v[3]) * SY)
                fl = int(v[5].strip(), 16)
            except ValueError:
                continue
            if fl & (F_DANGER | F_INDOORS):
                continue
            d = dist(q, G)
            if 6.0 <= d <= 25.0 and (best is None or d < best[0]):
                best = (d, q)
    return best[1] if best else None


if __name__ == "__main__":
    sys.exit(main())
