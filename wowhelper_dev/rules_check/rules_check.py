#!/usr/bin/env python3
# rules_check.py - measures the account owner's three walking rules of 2026-11-27 (CLAUDE.md section
# "walking route rules", NAV2_SPEC section 43) on route files (mode routes) and on executor walk logs (mode walks).
# A measuring tool, not a gate: exit code 0 always. Reads only; writes only under wowhelper_dev/rules_check/.
# Plain CPython 3 standard library. One process, no subprocess, no thread, no sleep.
#
#   python -B rules_check.py routes [FILE ...] [--out DIR] [--tag NAME]
#   python -B rules_check.py walks  [CSV ...] [--since "2026-11-26"] [--until "..."] [--out DIR] [--tag NAME]
#   python -B rules_check.py all    [--since ...] [--until ...] [--out DIR] [--tag NAME]   (both, one report)
#   python -B rules_check.py selftest [--out DIR]
# common options: --talk-range 5.0 (yd, talking range of rule 3; TnIaClickYd), --run-speed 9.1
# Default --since for walks: the start of the last verify_* round log (one round, not the night; give --since
# for more).
#
# Plan: PLAN_rules_check.md; findings resolved: CRITIQUE_rules_check.md (MUST-1..7, SHOULD-1..10).

import io
import math
import os
import re
import sys
import time
import datetime as dtm

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
WH = os.path.join(ROOT, "wowhelper")
LOGS = os.path.join(ROOT, "logs", "nav2")
HAND = os.path.join(WH, "hand_1126")
ROUTES = os.path.join(HAND, "routes")
MAGE = os.path.join(HAND, "mage_tower")
MAGE_TOUR = os.path.join(HAND, "mage_tower_tour_b5.sh")
NPCS_TSV = os.path.join(WH, "data", "npcmenu", "npcs.tsv")
HAND_ROUTES_TSV = os.path.join(WH, "data", "npcmenu", "hand_routes.tsv")
CMANGOS_TSV = os.path.join(WH, "data", "cmangos_classicdb", "sw_creatures.tsv")

# ---------------------------------------------------------------- thresholds (sources in the report)
NPC_ZONE_YD = 3.0          # rule 1 (43.1)
REV_MS = 500.0             # rule 2 (43.2)
PAUSE_MS = 300.0           # rule 3 (43.3)
RUN_V = 9.1                # hunter with speed aspect, yd/s
RUN_V2 = 7.0               # plain run (TnRunSpeed), second column of rule 2
WALK_V = 2.5
TALK_RANGE = 5.0           # TnIaClickYd 5.0 (WowHelperNav.cs 331); owner to confirm
STILL_V = 0.5 / 0.3        # standing: under 0.5 yd in 300 ms (running covers 2.7 yd)
STILL_HALF_MS = 150.0      # centred window of the movement test
STARTUP_YD = 1.5           # start-up / end last until 1.5 yd from the start / final position
PORTAL_LOAD_MS = 3000.0    # load allowance after a position jump (stated assumption)
JUMP_PAD_YD = 1.5          # a step longer than RUN_V * dt + 1.5 yd is a jump (portal / teleport)
BEND_DEG = 8.0             # 2 x TnCalmDeadDeg 4 (WowHelperNav.cs 297, 3175)
BEND_MERGE_YD = 1.0
CALM_TOL, CALM_TOL_N = 0.3, 0.2          # TnCalmTolYd / TnCalmTolNarrowYd (296)
TOL_RUN, TOL_WALK = 0.6, 0.3             # TnTolRun / TnTolWalk (252)
CORNER_RUN, CORNER_WALK, CORNER_NARROW = 50.0, 75.0, 40.0   # TnCorner* (236-238), Prepare() 2246-2258
STOPTURN_RUN, STOPTURN_WALK = 50.0, 70.0                     # TnStopTurn* (234-235), Walk2Core 3183
LOOK_RUN, LOOK_WALK, LOOK_NARROW = 3.0, 1.5, 1.0             # TnLook* (228-230)
CROSS_LIM, CROSS_NARROW = 1.5, 0.5                           # TnCrossLim / TnCrossNarrow (258)
SCALE_1453 = (17.7, 11.8)
MECHS = ("vertex", "reaim", "turn", "tap", "runinplace", "stall", "recover", "wait", "air_stuck")
SAFETY_RESULTS = ("water", "waterahead", "stopped", "stop", "stopfile")
OWNER_RESULTS = ("chatfocus", "keylost")


def norm180(a):
    a = math.fmod(a, 360.0)
    if a <= -180.0:
        a += 360.0
    elif a > 180.0:
        a -= 360.0
    return a


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def r1f(v, n=1):
    return ("%." + str(n) + "f") % v


# ---------------------------------------------------------------- data: NPC positions and launchers

RX_RT = re.compile(r"route_talk\.sh (\d+) ([0-9.]+) ([0-9.]+) (\S+)((?: \d+:[0-9.]+:[0-9.]+)*)")


def load_tsv(path):
    rows = []
    if not os.path.isfile(path):
        return rows
    with io.open(path, encoding="utf-8", errors="replace") as f:
        head = None
        for line in f:
            line = line.rstrip("\n").rstrip("\r")
            if not line or line.startswith("#"):
                continue
            p = line.split("\t")
            if head is None:
                head = p
                continue
            rows.append(dict(zip(head, p + [""] * (len(head) - len(p)))))
    return rows


class Db(object):
    """NPC positions from three sources, launchers, mage tour order."""

    def __init__(self):
        self.npcs = {}          # id -> (x, y) map 1453 (npcs.tsv)
        self.names = {}
        for r in load_tsv(NPCS_TSV):
            if r.get("map_id") != "1453":
                continue
            try:
                self.npcs[r["npc_id"]] = (float(r["x"]), float(r["y"]))
                self.names[r["npc_id"]] = r.get("name_en") or r.get("name_zh") or ""
            except ValueError:
                pass
        self.cm = {}            # id -> [(x, y)]
        for r in load_tsv(CMANGOS_TSV):
            try:
                self.cm.setdefault(r["entry"], []).append((float(r["mx"]), float(r["my"])))
            except (ValueError, KeyError):
                pass
        self.launch = {}        # id -> dict(pos, route, extras[(id,(x,y))], script)
        self.route_launcher = {}  # abs route path -> id
        if os.path.isdir(ROUTES):
            for fn in sorted(os.listdir(ROUTES)):
                if not (fn.startswith("talk_") and fn.endswith(".sh")):
                    continue
                txt = io.open(os.path.join(ROUTES, fn), encoding="utf-8", errors="replace").read()
                m = RX_RT.search(txt)
                if not m:
                    continue
                ex = []
                for e in m.group(5).split():
                    a = e.split(":")
                    ex.append((a[0], (float(a[1]), float(a[2]))))
                rp = os.path.normcase(os.path.normpath(os.path.join(WH, m.group(4))))
                self.launch[m.group(1)] = dict(pos=(float(m.group(2)), float(m.group(3))), route=rp, extras=ex,
                                               script=fn)
                self.route_launcher[rp] = m.group(1)
        self.mage = self._mage()
        self.moving = {}        # id -> script (patrol / wait)
        for fn in ("patrol_1721.sh", "patrol_2198.sh", "wait_4982.sh"):
            p = os.path.join(ROUTES, fn)
            if os.path.isfile(p):
                m = re.search(r"ID=(\d+)", io.open(p, encoding="utf-8", errors="replace").read())
                if m:
                    self.moving[m.group(1)] = fn

    def _mage(self):
        """route file name -> dict(target id or None, stop npcs [(id,(x,y))]) from mage_tower_tour_b5.sh order."""
        res = {}
        if not os.path.isfile(MAGE_TOUR):
            return res
        lines = io.open(MAGE_TOUR, encoding="utf-8", errors="replace").read().split("\n")
        cur = None
        for s in lines:
            m = re.match(r"^walk (route_[A-Z]_\w+\.txt)\b", s)
            if m:
                cur = m.group(1)
                res[cur] = dict(target=None, stop=[])
                continue
            if re.match(r"^walkto ", s):
                cur = None
                continue
            m = re.match(r"^talk (\d+) ([0-9.]+) ([0-9.]+)", s)
            if m and cur:
                d = res[cur]
                pos = (float(m.group(2)), float(m.group(3)))
                if d["target"] is None:
                    d["target"] = (m.group(1), pos)
                d["stop"].append((m.group(1), pos))
        self.mage_talk = {}
        for s in lines:
            m = re.match(r"^talk (\d+) ([0-9.]+) ([0-9.]+)", s)
            if m:
                self.mage_talk[m.group(1)] = (float(m.group(2)), float(m.group(3)))
        return res

    def sources(self, nid):
        """[(src, (x,y))] in priority order: launcher, mage tour, cmangos (nearest to npcs.tsv), npcs.tsv."""
        out = []
        if nid in self.launch:
            out.append(("launcher", self.launch[nid]["pos"]))
        elif nid in getattr(self, "mage_talk", {}):
            out.append(("launcher", self.mage_talk[nid]))
        ref = self.npcs.get(nid) or (out[0][1] if out else None)
        if nid in self.cm:
            c = self.cm[nid]
            if ref is not None:
                c = sorted(c, key=lambda p: dist(p, ref))
            out.append(("cmangos", c[0]))
        if nid in self.npcs:
            out.append(("npcs", self.npcs[nid]))
        return out

    def pos(self, nid):
        s = self.sources(nid)
        return s[0][1] if s else None

    def stop_npcs(self, nid):
        """the NPCs one launcher talks to (target first)."""
        if nid in self.launch:
            return [(nid, self.launch[nid]["pos"])] + list(self.launch[nid]["extras"])
        p = self.pos(nid)
        return [(nid, p)] if p else []


# ---------------------------------------------------------------- route files

class Route(object):
    pass


def parse_route(path):
    rt = Route()
    rt.path = path
    rt.name = os.path.basename(path)
    rt.map = None
    rt.scale = None
    rt.pts = []         # dict(x, y, run, narrow, stop, jump, tol, explore, line)
    rt.notes = []
    with io.open(path, encoding="utf-8", errors="replace") as f:
        for no, line in enumerate(f, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            a = s.split()
            if a[0] == "p":
                try:
                    x, y = float(a[1]), float(a[2])
                except (ValueError, IndexError):
                    rt.notes.append("bad p line %d" % no)
                    continue
                d = dict(x=x, y=y, run=True, narrow=False, stop=False, jump=False, tol=None, explore=False, line=no)
                for t in a[3:]:
                    if t == "walk":
                        d["run"] = False
                    elif t == "run":
                        d["run"] = True
                    elif t in ("narrow", "stop", "jump", "explore"):
                        d[t] = True
                    elif t == "noedge":
                        pass
                    elif t.startswith("tol="):
                        try:
                            d["tol"] = float(t[4:])
                        except ValueError:
                            rt.notes.append("bad tol line %d" % no)
                    else:
                        rt.notes.append("unknown word %s line %d" % (t, no))
                rt.pts.append(d)
            elif a[0] == "map" and len(a) > 1:
                rt.map = a[1]
            elif a[0] == "scale" and len(a) > 2:
                try:
                    rt.scale = (float(a[1]), float(a[2]))
                except ValueError:
                    pass
    if rt.scale is None and rt.map == "1453":
        rt.scale = SCALE_1453
    return rt


def yd_pts(rt):
    sx, sy = rt.scale
    return [(p["x"] * sx, p["y"] * sy) for p in rt.pts]


def seg_inside_len(a, b, c, r):
    """length of segment a-b inside the circle (c, r)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    if L2 <= 1e-12:
        return 0.0
    fx, fy = a[0] - c[0], a[1] - c[1]
    B = 2 * (fx * dx + fy * dy)
    C = fx * fx + fy * fy - r * r
    disc = B * B - 4 * L2 * C
    if disc <= 0:
        return 0.0
    sq = math.sqrt(disc)
    t1, t2 = (-B - sq) / (2 * L2), (-B + sq) / (2 * L2)
    t1, t2 = max(0.0, t1), min(1.0, t2)
    return max(0.0, t2 - t1) * math.sqrt(L2)


def prepare_hard(rt, P):
    """Prepare() of WowHelperNav.cs 2246-2258 on the RAW points: corner, threshold, hard flag per point."""
    n = len(P)
    out = []
    for i in range(n):
        p = rt.pts[i]
        corner = 0.0
        if 0 < i < n - 1:
            a1 = math.atan2(P[i][1] - P[i - 1][1], P[i][0] - P[i - 1][0])
            a2 = math.atan2(P[i + 1][1] - P[i][1], P[i + 1][0] - P[i][0])
            corner = abs(norm180(math.degrees(a2 - a1)))
        narrow = p["narrow"] or (i < n - 1 and rt.pts[i + 1]["narrow"])
        walkish = (not p["run"]) or (i < n - 1 and not rt.pts[i + 1]["run"])
        thr = CORNER_NARROW if narrow else (CORNER_WALK if walkish else CORNER_RUN)
        hard = i == n - 1 or ((not p["jump"]) and (p["stop"] or corner > thr))
        out.append(dict(corner=corner, thr=thr, hard=hard))
    return out


def dp_simplify(P, idxs, eps_of):
    """Douglas-Peucker over the points idxs (list of indices into P); eps per point."""
    if len(idxs) <= 2:
        return list(idxs)
    a, b = P[idxs[0]], P[idxs[-1]]
    best, bi = -1.0, -1
    for k in range(1, len(idxs) - 1):
        p = P[idxs[k]]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy)
        if L < 1e-9:
            d = dist(p, a)
        else:
            d = abs(dx * (a[1] - p[1]) - dy * (a[0] - p[0])) / L
        d = d - eps_of(idxs[k])
        if d > best:
            best, bi = d, k
    if best > 0:
        left = dp_simplify(P, idxs[:bi + 1], eps_of)
        right = dp_simplify(P, idxs[bi:], eps_of)
        return left[:-1] + right
    return [idxs[0], idxs[-1]]


def route_bends(rt, P):
    """bends as the executor steers: merge points closer than the arrival radius, chord-simplify per pace
    stretch, turn >= 8 deg, same-sign bends closer than 1 yd merged. Returns (bends, kept indices)."""
    n = len(P)
    if n < 3:
        return [], list(range(n))
    kept = [0]
    for i in range(1, n):
        p = rt.pts[i]
        tol = p["tol"] if p["tol"] else (TOL_RUN if p["run"] else TOL_WALK)
        if dist(P[i], P[kept[-1]]) < tol:
            if i == n - 1 and len(kept) > 1:
                kept[-1] = i
            continue
        kept.append(i)
    # stretches of one pace (pace of a segment = pace of the point it ends at)
    simp = [kept[0]]
    start = 0
    for k in range(1, len(kept) + 1):
        if k == len(kept) or (k >= 2 and rt.pts[kept[k]]["run"] != rt.pts[kept[k - 1]]["run"]):
            stretch = kept[start:k]
            if len(stretch) >= 2:
                s = dp_simplify(P, stretch, lambda j: CALM_TOL_N if rt.pts[j]["narrow"] else CALM_TOL)
                simp.extend(s[1:])
            start = k - 1
    # dedupe keeping order
    sp = []
    for j in simp:
        if not sp or sp[-1] != j:
            sp.append(j)
    cum = [0.0]
    for k in range(1, len(sp)):
        cum.append(cum[-1] + dist(P[sp[k - 1]], P[sp[k]]))
    raw = []
    for k in range(1, len(sp) - 1):
        a1 = math.atan2(P[sp[k]][1] - P[sp[k - 1]][1], P[sp[k]][0] - P[sp[k - 1]][0])
        a2 = math.atan2(P[sp[k + 1]][1] - P[sp[k]][1], P[sp[k + 1]][0] - P[sp[k]][0])
        turn = norm180(math.degrees(a2 - a1))
        if abs(turn) >= BEND_DEG:
            raw.append(dict(pt=sp[k], turn=turn, s=cum[k], k=k))
    bends = []
    for b in raw:
        if bends and (b["turn"] > 0) == (bends[-1]["turn"] > 0) and b["s"] - bends[-1]["s_last"] < BEND_MERGE_YD:
            bends[-1]["turn"] += b["turn"]
            bends[-1]["s_last"] = b["s"]
            bends[-1]["pts"].append(b["pt"])
            bends[-1]["k_last"] = b["k"]
        else:
            bends.append(dict(pt=b["pt"], pts=[b["pt"]], turn=b["turn"], s=b["s"], s_last=b["s"], k=b["k"],
                              k_last=b["k"]))
    for b in bends:
        b["sp"] = sp
    return bends, sp


def route_pairs(rt, P, bends):
    pairs = []
    for i in range(1, len(bends)):
        a, b = bends[i - 1], bends[i]
        if (a["turn"] > 0) == (b["turn"] > 0):
            continue
        d = b["s"] - a["s_last"]
        sp = a["sp"]
        walk = any(not rt.pts[sp[k]]["run"] for k in range(a["k_last"] + 1, b["k"] + 1))
        v = WALK_V if walk else RUN_V
        v2 = WALK_V if walk else RUN_V2
        pairs.append(dict(p1=a["pts"][-1] + 1, p2=b["pt"] + 1, t1=a["turn"], t2=b["turn"], d=d,
                          sec=d / v, walk=walk, f91=d < 0.5 * v, f70=d < 0.5 * v2))
    return pairs


def ahead_point(P, hard, i, L):
    """point L yd ahead of P[i] along the polyline, clamped at the next hard point."""
    rem = L
    j = i
    cur = P[i]
    while j < len(P) - 1:
        nxt = P[j + 1]
        d = dist(cur, nxt)
        if d >= rem:
            f = rem / d if d > 0 else 0
            return (cur[0] + (nxt[0] - cur[0]) * f, cur[1] + (nxt[1] - cur[1]) * f)
        rem -= d
        cur = nxt
        j += 1
        if hard[j]["hard"]:
            return cur
    return cur


def route_softstops(rt, P, hard):
    """stop-turn at soft points: heading error to the look-ahead point above TnStopTurn*, judged at each raw point
    with the incoming bearing as heading (stated approximation of Walk2Core 3112-3184)."""
    out = []
    n = len(P)
    for i in range(1, n - 1):
        if hard[i]["hard"] or rt.pts[i]["jump"]:
            continue
        p1 = rt.pts[i + 1]
        narrow = rt.pts[i]["narrow"] or p1["narrow"]
        run = p1["run"]
        L = LOOK_NARROW if narrow else (LOOK_RUN if run else LOOK_WALK)
        hin = math.atan2(P[i][1] - P[i - 1][1], P[i][0] - P[i - 1][0])
        q = ahead_point(P, hard, i, L)
        if dist(q, P[i]) < 1e-6:
            continue
        hq = math.atan2(q[1] - P[i][1], q[0] - P[i][0])
        err = abs(norm180(math.degrees(hq - hin)))
        thr = STOPTURN_RUN if (run and not narrow) else STOPTURN_WALK
        if err > thr:
            out.append(dict(pt=i + 1, err=err, thr=thr))
    return out


def route_kind(db, path):
    """(kind, target id or None, stop npcs, left npc id). kind: target / transfer / unknown."""
    fn = os.path.basename(path)
    m = re.match(r"route_(\d+)_in", fn)
    if m:
        nid = m.group(1)
        return "target", nid, db.stop_npcs(nid), None
    m = re.match(r"route_(\d+)_(back|out)", fn)
    if m:
        return "transfer", None, [], m.group(1)
    if os.path.normcase(os.path.dirname(os.path.abspath(path))) == os.path.normcase(MAGE) and fn in db.mage:
        d = db.mage[fn]
        if d["target"]:
            return "target", d["target"][0], d["stop"], None
        return "transfer", None, [], None
    if fn.startswith("route_back_") or fn.startswith("route_hand_") or fn.startswith("verify_back_"):
        return "transfer", None, [], None
    return "unknown", None, [], None


def analyse_route(db, path, npc_override=None):
    rt = parse_route(path)
    row = dict(file=os.path.relpath(path, ROOT).replace("\\", "/"), points=len(rt.pts), notes=list(rt.notes))
    det = []
    kind, nid, stop, left = route_kind(db, path)
    if npc_override:
        kind, nid, stop = "target", npc_override[0], [(npc_override[0], npc_override[1])]
    row.update(kind=kind, npc=nid or "", left_npc=left or "")
    if rt.scale is None or not rt.pts:
        row.update(r1_state="undecided(noscale)" if rt.pts else "empty")
        return row, det, rt
    P = yd_pts(rt)
    sx, sy = rt.scale
    run_yd = walk_yd = 0.0
    for i in range(1, len(P)):
        d = dist(P[i - 1], P[i])
        if rt.pts[i]["run"]:
            run_yd += d
        else:
            walk_yd += d
    row.update(len_yd=run_yd + walk_yd, run_yd=run_yd, walk_yd=walk_yd)
    # ---- rule 1
    srcs = []
    if kind == "target":
        if npc_override:
            srcs = [("given", npc_override[1])]
        elif nid in db.mage_talk and os.path.normcase(os.path.dirname(os.path.abspath(path))) == os.path.normcase(MAGE):
            srcs = [("launcher", db.mage_talk[nid])] + [s for s in db.sources(nid) if s[0] != "launcher"]
        else:
            srcs = db.sources(nid)

    def r1_for(npos):
        c = (npos[0] * sx, npos[1] * sy)
        pts_out, yseg, yclip = [], 0.0, 0.0
        for i in range(1, len(P)):
            if rt.pts[i]["run"]:
                continue
            L = dist(P[i - 1], P[i])
            yclip += L - seg_inside_len(P[i - 1], P[i], c, NPC_ZONE_YD)
            dd = dist(P[i], c)
            if dd > NPC_ZONE_YD:
                pts_out.append((i + 1, dd))
                yseg += L
        # point 1 walk does not end a segment; count it as a point only
        if not rt.pts[0]["run"] and dist(P[0], c) > NPC_ZONE_YD:
            pts_out.insert(0, (1, dist(P[0], c)))
        return pts_out, yseg, yclip

    if kind == "target" and srcs:
        pts_out, yseg, yclip = r1_for(srcs[0][1])
        row.update(npc_src=srcs[0][0], npc_x=srcs[0][1][0], npc_y=srcs[0][1][1])
        spread = 0.0
        for a in srcs:
            for b in srcs:
                spread = max(spread, math.hypot((a[1][0] - b[1][0]) * sx, (a[1][1] - b[1][1]) * sy))
        row["npc_spread_yd"] = spread
        by_src = {}
        for s in srcs:
            by_src[s[0]] = r1_for(s[1])
        row["by_src"] = dict((k, (v[1], v[2])) for k, v in by_src.items())
        if spread > 1.5:
            vals = [v[2] for v in by_src.values()]
            row["notes"].append("pos_unsure clip %.1f..%.1f yd over %s" % (min(vals), max(vals), ",".join(by_src)))
        # nearest NPC of the stop (SHOULD-6)
        if len(stop) > 1:
            cs = [(p[0] * sx, p[1] * sy) for _, p in stop]
            yn = 0.0
            for i in range(1, len(P)):
                if rt.pts[i]["run"]:
                    continue
                L = dist(P[i - 1], P[i])
                # outside every circle: approximate by sampling 0.1 yd
                k = max(1, int(L / 0.1))
                for j in range(k):
                    f = (j + 0.5) / k
                    q = (P[i - 1][0] + (P[i][0] - P[i - 1][0]) * f, P[i - 1][1] + (P[i][1] - P[i - 1][1]) * f)
                    if min(dist(q, c) for c in cs) > NPC_ZONE_YD:
                        yn += L / k
            row["r1_yd_clip_nearest"] = yn
            row["stop_npcs"] = ",".join(s[0] for s in stop)
        row.update(r1_pts=len(pts_out), r1_yd_seg=yseg, r1_yd_clip=yclip,
                   r1_state="fail" if yclip > 0.005 or pts_out else "pass", end_to_npc_yd=dist(P[-1], (srcs[0][1][0] * sx, srcs[0][1][1] * sy)))
        for pn, dd in pts_out:
            det.append(("r1", "p%d" % pn, "%.1f" % dd, "3.0", "walk point %.1f yd from npc %s" % (dd, nid)))
    elif kind == "transfer":
        row.update(r1_pts=sum(1 for p in rt.pts if not p["run"]), r1_yd_seg=walk_yd, r1_yd_clip=walk_yd,
                   r1_state="fail" if walk_yd > 0 else "pass")
        if left:
            lp = db.pos(left)
            if lp:
                c = (lp[0] * sx, lp[1] * sy)
                near = 0.0
                for i in range(1, len(P)):
                    if not rt.pts[i]["run"]:
                        near += seg_inside_len(P[i - 1], P[i], c, NPC_ZONE_YD)
                row["walk_yd_near_left_npc"] = near
        for i, p in enumerate(rt.pts):
            if not p["run"]:
                det.append(("r1", "p%d" % (i + 1), "transfer", "0", "walk point on a transfer"))
    else:
        row.update(r1_state="undecided(npc_unknown)", r1_yd_seg=walk_yd, r1_yd_clip=walk_yd,
                   r1_pts=sum(1 for p in rt.pts if not p["run"]))
    # ---- rule 2
    bends, sp = route_bends(rt, P)
    pairs = route_pairs(rt, P, bends)
    p91 = [p for p in pairs if p["f91"]]
    p70 = [p for p in pairs if p["f70"]]
    row.update(bends=len(bends), r2_pairs_91=len(p91), r2_pairs_70=len(p70),
               r2_min_gap_yd=min([p["d"] for p in pairs]) if pairs else "")
    for p in p91:
        det.append(("r2", "p%d-p%d" % (p["p1"], p["p2"]), "%.2f yd %.2f s" % (p["d"], p["sec"]),
                    "%.2f yd" % (0.5 * (WALK_V if p["walk"] else RUN_V)),
                    "bends %+.0f / %+.0f deg%s" % (p["t1"], p["t2"], " (walk pace)" if p["walk"] else "")))
    # ---- rule 3 predicted
    hard = prepare_hard(rt, P)
    mids = [i for i in range(len(rt.pts) - 1) if rt.pts[i]["stop"] and not rt.pts[i]["jump"]]
    hv = [i for i in range(1, len(rt.pts) - 1) if hard[i]["hard"] and not rt.pts[i]["stop"]]
    soft = route_softstops(rt, P, hard)
    row.update(r3_stops_mid=len(mids), r3_hard_vertices=len(hv), r3_soft_stopturns=len(soft))
    for i in mids:
        det.append(("r3", "p%d" % (i + 1), "stop", "-", "stop flag before the last point (Walk2Core hard vertex)"))
    for i in hv:
        det.append(("r3", "p%d" % (i + 1), "%.1f deg" % hard[i]["corner"], "%.0f deg" % hard[i]["thr"],
                    "hard vertex by Prepare(): release W, turn in place, go"))
    for s in soft:
        det.append(("r3", "p%d" % s["pt"], "%.1f deg" % s["err"], "%.0f deg" % s["thr"],
                    "look-ahead heading error above TnStopTurn: stop-turn predicted"))
    row["hard_idx"] = [i for i in range(len(rt.pts)) if hard[i]["hard"]]
    return row, det, rt


def default_route_files(db):
    files = []
    if os.path.isdir(ROUTES):
        files += [os.path.join(ROUTES, f) for f in sorted(os.listdir(ROUTES)) if f.startswith("route_") and f.endswith(".txt")]
    if os.path.isdir(MAGE):
        files += [os.path.join(MAGE, f) for f in sorted(os.listdir(MAGE)) if f.endswith(".txt")]
    lamb = os.path.join(HAND, "lamb")
    if os.path.isdir(lamb):
        files += [os.path.join(lamb, f) for f in sorted(os.listdir(lamb)) if f.endswith(".txt")]
    # files named in the scripts of hand_routes.tsv and in talk_<id>.sh
    scripts = set()
    for r in load_tsv(HAND_ROUTES_TSV):
        s = r.get("script", "")
        if s and not s.startswith("#"):
            scripts.add(os.path.join(WH, s))
    if os.path.isdir(ROUTES):
        for f in os.listdir(ROUTES):
            if f.endswith(".sh"):
                scripts.add(os.path.join(ROUTES, f))
    for s in sorted(scripts):
        if not os.path.isfile(s):
            continue
        txt = io.open(s, encoding="utf-8", errors="replace").read()
        for m in re.finditer(r"hand_1126/([A-Za-z0-9_]+)/([A-Za-z0-9_.\-]+\.txt)", txt):
            p = os.path.join(HAND, m.group(1), m.group(2))
            if os.path.isfile(p):
                files.append(p)
    seen, out = set(), []
    for f in files:
        k = os.path.normcase(os.path.abspath(f))
        if k not in seen:
            seen.add(k)
            out.append(f)
    return out


def moving_rows(db):
    """patrol / wait scripts: rule 1 undecided(moving_npc); wait = standing by design (43.3)."""
    rows = []
    for nid, fn in sorted(db.moving.items()):
        p = os.path.join(ROUTES, fn)
        txt = io.open(p, encoding="utf-8", errors="replace").read()
        r = dict(file=os.path.relpath(p, ROOT).replace("\\", "/"), kind="patrol" if fn.startswith("patrol") else "wait",
                 npc=nid, r1_state="undecided(moving_npc)", notes=[])
        if fn.startswith("wait"):
            r["notes"].append("waits and looks for a walking NPC: rule 3 class wait_for_npc by design (43.3 says chase)")
            r["r3_wait_for_npc"] = 1
        else:
            ch = re.search(r"^CH=\((.*)\)$", txt, re.M)
            if ch:
                L = 0.0
                for c in re.findall(r'"([^"]*)"', ch.group(1)):
                    pts = [tuple(float(v) for v in q.split(",")) for q in c.split()]
                    for i in range(1, len(pts)):
                        L += math.hypot((pts[i][0] - pts[i - 1][0]) * 17.7, (pts[i][1] - pts[i - 1][1]) * 11.8)
                r["len_yd"] = L
            r["notes"].append("chunks walked by h.sh; pace not in the file; after each chunk a look (counted as standing, 43.5)")
        rows.append(r)
    return rows


# ---------------------------------------------------------------- walk logs

class Walk(object):
    pass


def read_csv(path):
    w = Walk()
    w.path = path
    w.name = os.path.basename(path)
    m = re.match(r"walk2_(\d+)\.csv$", w.name)
    w.num = int(m.group(1)) if m else -1
    w.mtime = os.path.getmtime(path)
    w.rows = []         # all rows: dict
    with io.open(path, encoding="utf-8", errors="replace") as f:
        head = f.readline().strip().split(",")
        for line in f:
            a = line.rstrip("\n").rstrip("\r").split(",")
            if len(a) < len(head):
                a += [""] * (len(head) - len(a))
            r = dict(zip(head, a))
            try:
                t = float(r.get("ms") or "nan")
            except ValueError:
                continue
            row = dict(t=t, keys=r.get("keys", "") or "", valid=False)
            try:
                row.update(x=float(r["x"]), y=float(r["y"]), facing=float(r["facing"]), speed=float(r["speed"]),
                           f1=int(r["flags1"], 16), f2=int(r["flags2"], 16),
                           idx=int(r["idx"]) if r.get("idx") not in (None, "") else -1,
                           cross=float(r["cross_yd"]) if r.get("cross_yd") not in (None, "") else 0.0, valid=True)
            except (ValueError, KeyError, TypeError):
                pass
            try:
                row["cyc"] = float(r.get("cycle_ms") or 0)
            except ValueError:
                row["cyc"] = 0.0
            w.rows.append(row)
    w.last_ms = w.rows[-1]["t"] if w.rows else 0.0
    w.start = w.mtime - w.last_ms / 1000.0
    w.end = w.mtime
    return w


def keyset(k):
    return set(k.split("+")) if k and k != "-" else set()


class Meta(object):
    def __init__(self):
        self.origin = "other"
        self.label = ""
        self.kind = "unknown"       # target / transfer / moving / unknown
        self.npc = None
        self.npc_pos = None
        self.stop = []
        self.result = ""
        self.route = None
        self.launcher = ""
        self.stamp = None
        self.portal_line = False
        self.flags = []


def analyse_walk(w, meta, owner_iv, talk_range=TALK_RANGE, scale=SCALE_1453, route_hard_pts=None):
    """returns (summary dict, events list). owner_iv: [(abs start, abs end)] of owner time."""
    sx, sy = scale
    R = [r for r in w.rows if r["valid"]]
    ev = []
    S = dict(csv=w.name, origin=meta.origin, label=meta.label, npc=meta.npc or "", kind=meta.kind,
             result=meta.result, rows=len(w.rows), valid_rows=len(R), dur_s=w.last_ms / 1000.0,
             hud_fail_rows=len(w.rows) - len(R), flags=list(meta.flags))
    if len(R) < 2:
        S["flags"].append("too_few_rows")
        return S, ev
    n = len(R)
    t = [r["t"] for r in R]
    P = [(r["x"] * sx, r["y"] * sy) for r in R]
    absT = lambda ms: w.start + ms / 1000.0
    owner_rows = [False] * n
    for i in range(n):
        at = absT(t[i])
        if any(a <= at <= b for a, b in owner_iv) or (R[i]["f2"] & 0x30000):
            owner_rows[i] = True
    # jumps (portals) - MUST-6
    jump = [False] * n
    for i in range(1, n):
        dt = max(1.0, t[i] - t[i - 1])
        if dist(P[i - 1], P[i]) > RUN_V * dt / 1000.0 + JUMP_PAD_YD:
            jump[i] = True
            ev.append((w.name, "portal", t[i - 1], t[i], "jump", "%.1f" % dist(P[i - 1], P[i]),
                       "position jump %.1f yd in %.0f ms" % (dist(P[i - 1], P[i]), dt)))
    S["jumps"] = sum(jump)
    cum = [0.0] * n
    for i in range(1, n):
        cum[i] = cum[i - 1] + (0.0 if jump[i] else dist(P[i - 1], P[i]))
    # standing by movement (MUST-1/2), speed column second witness
    still = [False] * n
    a = b = 0
    for i in range(n):
        while t[a] < t[i] - STILL_HALF_MS:
            a += 1
        while b + 1 < n and t[b + 1] <= t[i] + STILL_HALF_MS:
            b += 1
        lo, hi = a, b
        if hi - lo < 1:
            lo, hi = max(0, i - 1), min(n - 1, i + 1)
        span_ms = t[hi] - t[lo]
        v = (cum[hi] - cum[lo]) / (span_ms / 1000.0) if span_ms > 0 else 0.0
        still[i] = R[i]["speed"] < 0.05 or v < STILL_V
    # start-up / end limits
    su_end = t[-1]
    for i in range(n):
        if dist(P[i], P[0]) >= STARTUP_YD:
            su_end = t[i]
            break
    en_start = t[-1]
    for i in range(n - 1, -1, -1):
        if dist(P[i], P[-1]) >= STARTUP_YD:
            en_start = t[i]
            break
    if su_end >= en_start:
        en_start = t[-1]   # short walk: all start-up
    tgt = None
    if meta.kind == "target" and meta.npc_pos:
        tgt = (meta.npc_pos[0] * sx, meta.npc_pos[1] * sy)
    entered = None
    if tgt:
        for i in range(n):
            if dist(P[i], tgt) <= talk_range:
                entered = t[i]
                break
    # spans
    spans = []
    i = 0
    while i < n:
        if not still[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and still[j + 1]:
            j += 1
        t0 = t[i]
        t1 = t[j + 1] if j + 1 < n else t[j]
        spans.append((i, j, t0, t1))
        i = j + 1
    jump_t = [t[k] for k in range(n) if jump[k]]
    counts = dict(mid_n=0, mid_s=0.0, startup_s=0.0, tail_s=0.0, exempt_s=0.0, at_npc_s=0.0, owner_s=0.0,
                  portal_s=0.0, safety_s=0.0, air_s=0.0, fail_end_s=0.0, fail_end_n=0)
    cls_s = {}
    for (i, j, t0, t1) in spans:
        segs = []
        # split at start-up end and end start
        cuts = sorted(set([t0, t1] + [c for c in (su_end, en_start) if t0 < c < t1]))
        for k in range(len(cuts) - 1):
            segs.append((cuts[k], cuts[k + 1]))
        rows_in = list(range(i, j + 1))
        for (s0, s1) in segs:
            dur = s1 - s0
            if dur <= 0:
                continue
            if s1 <= su_end and s0 < su_end:
                phase = "startup"
            elif s0 >= en_start:
                phase = "tail"
            else:
                phase = "mid"
            rr = [k for k in rows_in if s0 <= t[k] <= s1] or rows_in
            ks = set()
            for k in rr:
                ks |= keyset(R[k]["keys"])
            # exemptions
            ex = None
            air = sum(1 for k in rr if R[k]["f1"] & (1 << 9)) >= max(1, len(rr) // 2)
            if any(owner_rows[k] for k in rr):
                ex = "owner"
            elif meta.result in OWNER_RESULTS and (phase == "tail" or s1 >= t[-1] - 3000):
                ex = "owner"
            elif any(0 <= s0 - jt <= PORTAL_LOAD_MS for jt in jump_t):
                ex = "portal"
            elif tgt and entered is not None and s0 >= entered and all(dist(P[k], tgt) <= talk_range for k in rr):
                ex = "at_npc"
            elif phase == "tail" and meta.result in SAFETY_RESULTS:
                ex = "safety"
            # mechanism
            fac = [R[k]["facing"] for k in rr]
            fturn = 0.0
            for k in range(1, len(rr)):
                if not jump[rr[k]]:
                    fturn += abs(norm180(fac[k] - fac[k - 1]))
            idx_up = R[rr[-1]]["idx"] > R[rr[0]]["idx"]
            if not idx_up:
                nx = rr[-1] + 1
                while nx < n and t[nx] <= s1 + 150:
                    if R[nx]["idx"] > R[rr[0]]["idx"]:
                        idx_up = True
                    nx += 1
            near_hard = False
            if route_hard_pts:
                for hp in route_hard_pts:
                    if dist(P[rr[0]], hp) <= TOL_RUN + 0.3:
                        near_hard = True
                        break
            before = rr[0] - 1
            cross_b = R[before]["cross"] if before >= 0 else 0.0
            moving_rows_in = 0
            prev_mov = False
            for k in rr:
                mv = R[k]["speed"] >= 0.05
                if mv and not prev_mov:
                    moving_rows_in += 1
                prev_mov = mv
            fast_frozen = sum(1 for k in rr if R[k]["speed"] > 2.0)
            if air:
                mech = "air_stuck"
            elif idx_up or near_hard:
                mech = "vertex"
            elif cross_b >= 1.4:
                mech = "reaim"
            elif fturn >= 5.0 and ("W" not in ks and "JW" not in ks):
                mech = "turn"
            elif moving_rows_in >= 2:
                mech = "tap"
            elif ks & set(["S", "J", "JW"]):
                mech = "recover"
            elif "W" in ks and fast_frozen >= max(2, len(rr) // 2):
                mech = "runinplace"
            elif "W" in ks:
                mech = "stall"
            elif fturn >= 5.0:
                mech = "turn"
            else:
                mech = "wait"
            hudgap = any(not w.rows[q]["valid"] for q in range(len(w.rows)) if s0 < w.rows[q]["t"] < s1)
            note = "%s%s" % (mech, " hudgap" if hudgap else "")
            if ex:
                counts["exempt_s"] += dur / 1000.0
                counts[ex + "_s"] += dur / 1000.0
                if dur > PAUSE_MS:
                    ev.append((w.name, "r3", s0, s1, "exempt_" + ex, "%.0f" % dur, note + " " + phase))
                continue
            if dur <= PAUSE_MS:
                continue
            if phase == "tail" and meta.result and meta.result != "arrived":
                counts["fail_end_n"] += 1
                counts["fail_end_s"] += dur / 1000.0
                ev.append((w.name, "r3", s0, s1, "fail_end", "%.0f" % dur, note))
            elif phase == "startup":
                counts["startup_s"] += dur / 1000.0
                ev.append((w.name, "r3", s0, s1, "startup", "%.0f" % dur, note))
            elif phase == "tail":
                counts["tail_s"] += dur / 1000.0
                ev.append((w.name, "r3", s0, s1, "tail", "%.0f" % dur, note))
            else:
                counts["mid_n"] += 1
                counts["mid_s"] += dur / 1000.0
                cls_s[mech] = cls_s.get(mech, 0.0) + dur / 1000.0
                ev.append((w.name, "r3", s0, s1, mech, "%.0f" % dur, note + " fast_frozen_rows=%d" % fast_frozen))
    S.update(counts)
    for c in MECHS:
        S["r3_" + c] = cls_s.get(c, 0.0)
    # rule 1 / pace (SHOULD-4: pace from speed alone)
    walk_s = walk_yd = r1_s = r1_yd = nr_s = nr_yd = walk_nokey_s = r1n_s = 0.0
    stop_c = [(p[0] * sx, p[1] * sy) for _, p in meta.stop if p] if meta.stop else []
    r1_on = None
    for i in range(n - 1):
        if jump[i + 1] or still[i] or owner_rows[i]:
            continue
        sp = R[i]["speed"]
        dt = min(1000.0, t[i + 1] - t[i]) / 1000.0
        dy = dist(P[i], P[i + 1])
        ks = keyset(R[i]["keys"])
        if 2.0 <= sp <= 2.6:
            walk_s += dt
            walk_yd += dy
            if not (ks & set(["W", "S", "JW"])):
                walk_nokey_s += dt
            viol = False
            if meta.kind == "transfer":
                viol = True
            elif meta.kind == "target" and tgt:
                viol = dist(P[i], tgt) > NPC_ZONE_YD
                if stop_c and min(dist(P[i], c) for c in stop_c) > NPC_ZONE_YD:
                    r1n_s += dt
            if viol:
                r1_s += dt
                r1_yd += dy
                if r1_on is None:
                    r1_on = [t[i], t[i + 1], dy]
                else:
                    r1_on[1] = t[i + 1]
                    r1_on[2] += dy
            elif r1_on is not None:
                ev.append((w.name, "r1", r1_on[0], r1_on[1], "walk_outside_3yd", "%.2f" % r1_on[2], ""))
                r1_on = None
        else:
            if r1_on is not None:
                ev.append((w.name, "r1", r1_on[0], r1_on[1], "walk_outside_3yd", "%.2f" % r1_on[2], ""))
                r1_on = None
            if 3.5 <= sp <= 5.5 and "S" in ks:
                nr_s += dt
                nr_yd += dy
    if r1_on is not None:
        ev.append((w.name, "r1", r1_on[0], r1_on[1], "walk_outside_3yd", "%.2f" % r1_on[2], ""))
    if meta.kind in ("target", "transfer") and (meta.kind == "transfer" or tgt):
        r1_state = "fail" if r1_s > 0 else "pass"
    elif meta.kind == "moving":
        r1_state = "undecided(moving_npc)"
    else:
        r1_state = "undecided(npc_unknown)"
    S.update(walk_s=walk_s, walk_yd=walk_yd, r1_walk_s=r1_s, r1_walk_yd=r1_yd, r1_state=r1_state,
             r1_walk_s_nearest=r1n_s if len(stop_c) > 1 else "", not_run_s=nr_s, not_run_yd=nr_yd,
             walk_nokey_s=walk_nokey_s)
    # rule 2: keys
    AR = w.rows
    key_ev = []
    sides = []
    for k, r in enumerate(AR):
        ks = keyset(r["keys"])
        sd = None
        if "L" in ks and "R" not in ks:
            sd = "L"
        elif "R" in ks and "L" not in ks:
            sd = "R"
        if sd:
            sides.append((k, sd))
    fac_rows = [(AR[k]["t"], AR[k].get("facing")) for k in range(len(AR)) if AR[k]["valid"]]

    def facing_moved(t0, t1):
        prev = None
        for tt, f in fac_rows:
            if tt < t0:
                prev = f
                continue
            if tt > t1:
                break
            if prev is not None and abs(norm180(f - prev)) >= 0.3:
                return True
            prev = f
        return False

    kd = kp = konly = 0
    for q in range(1, len(sides)):
        (ka, sa), (kb, sb) = sides[q - 1], sides[q]
        if sa == sb:
            continue
        upper = AR[kb]["t"] - AR[ka]["t"]
        lower = max(0.0, AR[kb - 1]["t"] - AR[ka + 1]["t"]) if kb - ka >= 2 else 0.0
        at = absT(AR[kb]["t"])
        if any(a0 <= at <= b0 for a0, b0 in owner_iv):
            continue
        if upper < REV_MS:
            kd += 1
            only = not facing_moved(AR[max(0, ka - 1)]["t"], AR[min(len(AR) - 1, kb + 1)]["t"])
            if only:
                konly += 1
            key_ev.append((AR[kb]["t"], "def"))
            ev.append((w.name, "r2", AR[ka]["t"], AR[kb]["t"], "key_def", "%.0f" % upper,
                       "%s->%s lower=%.0f%s" % (sa, sb, lower, " key_only" if only else "")))
        elif lower < REV_MS:
            kp += 1
            key_ev.append((AR[kb]["t"], "poss"))
            ev.append((w.name, "r2", AR[ka]["t"], AR[kb]["t"], "key_poss", "%.0f" % upper,
                       "%s->%s lower=%.0f" % (sa, sb, lower)))
    # rule 2: facing
    d = [0.0] * n
    for i in range(1, n):
        if jump[i] or owner_rows[i]:
            continue
        x = norm180(R[i]["facing"] - R[i - 1]["facing"])
        d[i] = x if abs(x) >= 0.3 else 0.0
    bounce = bounce_near = 0
    for i in range(1, n - 1):
        if d[i] == 0:
            continue
        j = i + 1
        while j < n and j <= i + 2 and d[j] == 0:
            j += 1
        if j >= n or j > i + 2 or d[j] == 0 or (d[i] > 0) == (d[j] > 0):
            continue
        if abs(norm180(R[j]["facing"] - R[i - 1]["facing"])) >= 0.15:
            continue
        ks = set()
        for k in range(i, j + 1):
            ks |= keyset(R[k]["keys"])
        if "L" in ks or "R" in ks:
            continue
        bounce += 1
        near = any(t[k] - t[k - 1] > 300 for k in range(i, j + 1)) or \
            bool((keyset(R[i - 1]["keys"]) | keyset(R[min(n - 1, j + 1)]["keys"])) & set(["L", "R"]))
        if near:
            bounce_near += 1
        d[i] = d[j] = 0.0
    eps = []
    cur = None
    for i in range(1, n):
        if d[i] == 0:
            continue
        sg = d[i] > 0
        if cur and cur["sg"] == sg:
            cur["e"] = i
            cur["tot"] += abs(d[i])
        else:
            cur = dict(sg=sg, s=i, e=i, tot=abs(d[i]))
            eps.append(cur)
    eps = [e for e in eps if e["tot"] >= 1.0]
    merged = []
    for e in eps:
        if merged and merged[-1]["sg"] == e["sg"]:
            merged[-1]["e"] = e["e"]
            merged[-1]["tot"] += e["tot"]
        else:
            merged.append(dict(e))
    fd = fp = 0
    face_ev = []
    for q in range(1, len(merged)):
        A, B = merged[q - 1], merged[q]
        a_, b_ = A["e"], B["s"]
        upper = t[b_] - t[a_ - 1]
        lower = max(0.0, t[b_ - 1] - t[a_])
        if upper < REV_MS:
            fd += 1
            face_ev.append((t[b_], "def"))
            ev.append((w.name, "r2", t[a_], t[b_], "face_def", "%.0f" % upper,
                       "%s %.1f deg -> %s %.1f deg lower=%.0f" % ("R" if A["sg"] else "L", A["tot"], "R" if B["sg"] else "L",
                                                                   B["tot"], lower)))
        elif lower < REV_MS:
            fp += 1
            face_ev.append((t[b_], "poss"))
            ev.append((w.name, "r2", t[a_], t[b_], "face_poss", "%.0f" % upper, "lower=%.0f" % lower))
    allv = sorted([e for e in key_ev + face_ev if e[1] == "def"])
    union = 0
    last = -1e9
    for tt, _ in allv:
        if tt - last > 200:
            union += 1
        last = tt
    allp = sorted(key_ev + face_ev)
    union_p = 0
    last = -1e9
    for tt, _ in allp:
        if tt - last > 200:
            union_p += 1
        last = tt
    S.update(r2_key_def=kd, r2_key_poss=kp, r2_key_only=konly, r2_face_def=fd, r2_face_poss=fp, r2_union=union,
             r2_union_incl_poss=union_p, facing_bounce=bounce, facing_bounce_near_pulse=bounce_near)
    S["move_s"] = max(0.0, (t[-1] - t[0]) / 1000.0 - sum((sp_[3] - sp_[2]) for sp_ in spans) / 1000.0)
    S["r3_n"] = counts["mid_n"] + counts["fail_end_n"]
    S["r3_s"] = counts["mid_s"] + counts["fail_end_s"]
    S["start_abs"] = w.start
    S["end_abs"] = w.end
    S["end_pos"] = (R[-1]["x"], R[-1]["y"])
    return S, ev


# ---------------------------------------------------------------- launcher / round logs

RX_STAMP = re.compile(r"^(\d\d):(\d\d):(\d\d) ")
RX_DSTAMP = re.compile(r"(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)")
RX_FNSTAMP = re.compile(r"_(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})(?:\.|_)")


def file_base_time(fn, mtime):
    m = RX_FNSTAMP.search(fn)
    if m:
        try:
            return dtm.datetime(2026, int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)),
                                int(m.group(5))).timestamp()
        except ValueError:
            pass
    return mtime


def stamp_abs(hh, mm, ss, base):
    b = dtm.datetime.fromtimestamp(base)
    c = b.replace(hour=hh, minute=mm, second=ss, microsecond=0)
    ts = c.timestamp()
    if ts < base - 3600:
        ts += 86400
    return ts


class Ev(object):
    def __init__(self, ts, kind, src, text, **kw):
        self.ts = ts
        self.kind = kind
        self.src = src
        self.text = text
        self.__dict__.update(kw)


def parse_pos(s, key):
    m = re.search(key + r"=([0-9.]+),([0-9.]+)", s)
    return (float(m.group(1)), float(m.group(2))) if m else None


def parse_logs(since, until):
    """all launcher, go and round logs touching [since-1h, until+1h]. Returns (csv_refs, events, rounds,
    launch_groups, mage_lines)."""
    refs = {}        # csv number -> Meta-like dict
    events = []
    rounds = []
    lgroups = []
    mage_lines = []
    if not os.path.isdir(LOGS):
        return refs, events, rounds, lgroups, mage_lines
    names = sorted(os.listdir(LOGS))
    for fn in names:
        if not fn.endswith(".txt"):
            continue
        if not (fn.startswith("menu_hand_") or fn.startswith("menu_handgo_") or re.match(r"verify_v\w+_\d{4}_\d{6}\.txt$", fn)):
            continue
        p = os.path.join(LOGS, fn)
        mt = os.path.getmtime(p)
        base = file_base_time(fn, mt)
        if mt < since - 3600 or base > until + 3600:
            continue
        lines = io.open(p, encoding="utf-8", errors="replace").read().split("\n")
        kind = "go" if fn.startswith("menu_handgo_") else ("hand" if fn.startswith("menu_hand_") else "round")
        mnpc = re.match(r"menu_hand(?:go)?_(\d+)_", fn)
        lnpc = mnpc.group(1) if mnpc else None
        ts_last = base
        header_route = None
        backfile = None
        first_ts = None
        last_ts = None
        rinfo = None
        if kind == "round":
            rinfo = dict(file=fn, label=re.match(r"verify_(\w+?)_\d{4}_", fn).group(1), start=None, end=None, groups=[])
        go_start = None
        for s in lines:
            if not s.strip():
                continue
            ts = None
            m = RX_STAMP.match(s)
            if m:
                ts = stamp_abs(int(m.group(1)), int(m.group(2)), int(m.group(3)), base)
            else:
                md = RX_DSTAMP.search(s)
                if md and (s.startswith("start ") or s.startswith("20")):
                    ts = dtm.datetime(*[int(x) for x in md.groups()]).timestamp()
                me = re.match(r"^exit=\S+ (\d\d):(\d\d):(\d\d)", s)
                if me:
                    ts = stamp_abs(int(me.group(1)), int(me.group(2)), int(me.group(3)), base)
            if ts is not None:
                ts_last = ts
                if first_ts is None:
                    first_ts = ts
                last_ts = ts
            T = ts if ts is not None else ts_last
            mh = re.search(r"route=(\S+\.txt)", s)
            if "route_talk v" in s and mh:
                header_route = mh.group(1)
                mb = re.search(r"backfile=(\S+\.txt)", s)
                backfile = mb.group(1) if mb else None
            mw = re.search(r"way back: (\S+\.txt)", s)
            if mw:
                backfile = mw.group(1)
            # csv references (SHOULD-1: generic)
            mc = re.search(r"walk2_(\d+)(?:\.csv|_water\.txt)", s)
            if mc:
                num = int(mc.group(1))
                lab = ""
                ml = re.match(r"^(?:\d\d:\d\d:\d\d )?(.*?):\s*(?:result=|walk2 result=)", s)
                if ml:
                    lab = ml.group(1)
                mlg = re.match(r"^LEG (\d+) (\w+)", s)
                res = re.search(r"result=(\w+)", s)
                d = dict(num=num, file=fn, ts=ts if ts is not None else None, ts_any=T, line=s, npc=lnpc,
                         kind_file=kind, result=res.group(1) if res else (mlg.group(2) if mlg else ""),
                         label=("go leg " + mlg.group(1)) if mlg else lab, route=None)
                if mlg:
                    d["origin"] = "go"
                elif lab.startswith("route in"):
                    d["origin"] = "route_in"
                    d["route"] = header_route
                elif re.match(r"(back )?chunk", lab):
                    d["origin"] = "patrol_back" if lab.startswith("back") else "patrol_chunk"
                elif lab.startswith("route back"):
                    d["origin"] = "back"
                    d["route"] = backfile
                elif lab.startswith("to the stand first") or lab.startswith("drifted"):
                    d["origin"] = "stand"
                    mr = re.search(r"(route_hand_\d+\.txt)", s)
                    d["route"] = os.path.join(LOGS, mr.group(1)) if mr else None
                elif lab.startswith("mesh back") or lab.startswith("walk back"):
                    d["origin"] = "round_transfer"
                    if lab.startswith("walk back") and rinfo:
                        pass
                else:
                    d["origin"] = "named"
                refs.setdefault(num, d)
            # mage tour walk lines (MUST-4)
            mm = re.match(r"^(\d\d:\d\d:\d\d) (route_[A-Z]_\w+\.txt|walkto [0-9.]+[ ,][0-9.]+ \([0-9.]+ yd\)): walk2 result=(\w+).*?ms=(\d+) cycles=(\d+)", s)
            if mm and ts is not None:
                mage_lines.append(dict(ts=ts, label=mm.group(2), result=mm.group(3), ms=int(mm.group(4)),
                                       cycles=int(mm.group(5)), file=fn, npc=lnpc, line=s))
            if "through the portal" in s and ts is not None:
                events.append(Ev(ts, "portal", fn, s))
                for ml_ in mage_lines[::-1]:
                    if ml_["file"] == fn and abs(ml_["ts"] - ts) <= 1:
                        ml_["portal"] = True
                        break
            if ts is None:
                if s.startswith("LEG "):
                    events.append(Ev(T, "leg", fn, s))
                continue
            # events
            mi = re.match(r"^\d\d:\d\d:\d\d (?:npc )?(\d+): (?:interact2 )?result=(\w+)(.*)$", s)
            if mi:
                path = None
                mp = re.search(r"path=(\S+)", s)
                if mp and mp.group(1) != "-":
                    try:
                        path = [tuple(float(v) for v in q.split(",")[:2]) for q in mp.group(1).split("|")]
                    except ValueError:
                        path = None
                stand = parse_pos(s, "stand")
                posv = parse_pos(s, "pos")
                events.append(Ev(ts, "interact", fn, s, npc=mi.group(1), result=mi.group(2), path=path,
                                 stand=stand, pos=posv, launcher_npc=lnpc))
                continue
            if re.match(r"^\d\d:\d\d:\d\d look( \d+)?: ", s):
                events.append(Ev(ts, "wait_look" if (lnpc and lnpc in ("4982",) and re.match(r"^\S+ look \d+:", s)) else "look",
                                 fn, s, pos=parse_pos(s, "pos")))
                continue
            if "no result word" in s:
                events.append(Ev(ts, "retry_start", fn, s))
                continue
            if "the retry ran" in s:
                events.append(Ev(ts, "retry", fn, s))
                continue
            if s.startswith("start "):
                mck = re.search(r"checks took (\d+) s", s)
                events.append(Ev(ts, "go_start", fn, s, checks=int(mck.group(1)) if mck else 0))
                go_start = ts
                continue
            if " exec: " in s:
                events.append(Ev(ts, "go_exec", fn, s))
                continue
            if "report first: map build" in s or s.startswith("exit="):
                events.append(Ev(ts, "go_wrapup", fn, s))
                continue
            if rinfo is not None:
                if "LOOP START" in s:
                    rinfo["start"] = ts
                elif "LOOP END" in s:
                    rinfo["end"] = ts
                mg = re.match(r"^\d\d:\d\d:\d\d group (\d+)/(\d+) ([\d,]+): start from", s)
                if mg:
                    rinfo["groups"].append(dict(i=int(mg.group(1)), n=int(mg.group(2)), npcs=mg.group(3), start=ts))
            events.append(Ev(ts, "line", fn, s))
        if rinfo is not None and rinfo["start"]:
            if rinfo["end"] is None:
                rinfo["end"] = last_ts
            rounds.append(rinfo)
        if kind in ("hand", "go") and first_ts is not None:
            m2 = re.search(r"_(\d{4}_\d{6})\.txt$", fn)
            st = first_ts
            if kind == "go" and go_start:
                for e in events[::-1]:
                    if e.src == fn and e.kind == "go_start":
                        st = e.ts - e.checks
                        break
            lgroups.append(dict(file=fn, key=(lnpc, m2.group(1) if m2 else fn), start=st, end=last_ts, kind=kind))
    return refs, events, rounds, lgroups, mage_lines


def parse_driver_log(since, until):
    """logs/nav2/driver_exec.log: every executor call ends with '=== <date time> rc=<n> <exe> <dir> "<steps>"'
    followed by its result lines. Gives csv -> (end time, result, route file) for walks no launcher names
    (the main session's own h.sh walks). Returns {num: dict}."""
    out = {}
    p = os.path.join(LOGS, "driver_exec.log")
    if not os.path.isfile(p):
        return out
    cur_ts = None
    cur_route = None
    with io.open(p, encoding="utf-8", errors="replace") as f:
        for s in f:
            if s.startswith("=== "):
                md = RX_DSTAMP.search(s)
                cur_ts = dtm.datetime(*[int(x) for x in md.groups()]).timestamp() if md else None
                mr = re.search(r"walk2:([A-Za-z]:/[^:;\"]+\.txt|[^:;\"]+\.txt)", s)
                cur_route = mr.group(1) if mr else None
                continue
            if cur_ts is None or cur_ts < since - 600 or cur_ts > until + 600:
                continue
            if s.startswith("walk2 result="):
                mc = re.search(r"walk2_(\d+)\.csv", s)
                if mc:
                    res = re.search(r"result=(\w+)", s).group(1)
                    out[int(mc.group(1))] = dict(ts=cur_ts, result=res, route=cur_route, line=s.strip()[:200])
    return out


def owner_intervals(since, until):
    """owner recordings (rec_*_owner*.txt + demo csv): end = mtime of the csv, start = end - last ms (MUST-5)."""
    out = []
    if not os.path.isdir(LOGS):
        return out
    for fn in os.listdir(LOGS):
        if not (fn.startswith("demo_") and "owner" in fn and fn.endswith(".csv")):
            continue
        p = os.path.join(LOGS, fn)
        mt = os.path.getmtime(p)
        if mt < since - 7200 or mt > until + 7200:
            continue
        with open(p, "rb") as f:
            f.seek(0, 2)
            sz = f.tell()
            f.seek(max(0, sz - 4096))
            tail = f.read().decode("ascii", "replace").strip().split("\n")
        try:
            last_ms = float(tail[-1].split(",")[0])
        except ValueError:
            continue
        out.append((mt - last_ms / 1000.0, mt, fn))
    return out


def assign_meta(db, walks, refs, mage_lines, events, drv=None):
    metas = {}
    drv = drv or {}
    used_mage = set()
    for w in walks:
        m = Meta()
        d = refs.get(w.num)
        if d:
            m.origin = d["origin"]
            m.label = d["label"]
            m.result = d["result"]
            m.launcher = d["file"]
            m.stamp = d["ts"]
            npc = d["npc"]
            if d["route"]:
                rp = d["route"]
                if not os.path.isabs(rp):
                    rp = os.path.join(WH, rp)
                m.route = rp
            if m.origin == "route_in" and npc:
                m.kind = "target"
                m.npc = npc
                m.npc_pos = db.pos(npc)
                m.stop = db.stop_npcs(npc)
            elif m.origin == "patrol_chunk":
                m.kind = "moving"
                m.npc = npc
            else:
                m.kind = "transfer"
            if m.stamp and abs(m.stamp - w.end) > 3:
                m.flags.append("time_unsure(%.0fs)" % (w.end - m.stamp))
        else:
            # mage tour: csv mtime within 1 s of the line and rows = cycles + 1 (MUST-4)
            best = None
            for k, ml in enumerate(mage_lines):
                if k in used_mage:
                    continue
                if abs(ml["ts"] - w.end) <= 1.5 and abs(len(w.rows) - (ml["cycles"] + 1)) <= 2:
                    best = k
                    break
            if best is not None:
                used_mage.add(best)
                ml = mage_lines[best]
                m.origin = "mage"
                m.launcher = ml["file"]
                m.result = ml["result"]
                m.stamp = ml["ts"]
                m.portal_line = bool(ml.get("portal"))
                lab = ml["label"]
                m.label = lab
                if lab.startswith("route_"):
                    m.route = os.path.join(MAGE, lab)
                    dd = db.mage.get(lab)
                    if dd and dd["target"]:
                        m.kind = "target"
                        m.npc = dd["target"][0]
                        m.npc_pos = dd["target"][1]
                        m.stop = dd["stop"]
                    else:
                        m.kind = "transfer"
                else:
                    m.kind = "transfer"
        if m.origin == "other" and w.num in drv:
            d = drv[w.num]
            m.origin = "driver"
            m.label = "driver_exec.log only (no launcher line)"
            m.result = d["result"]
            m.stamp = d["ts"]
            m.route = d["route"]
            m.kind = "unknown"
            if abs(d["ts"] - w.end) > 3:
                m.flags.append("time_unsure(%.0fs)" % (w.end - d["ts"]))
        if m.route and os.path.isfile(m.route) and os.path.getmtime(m.route) > w.end + 1:
            m.flags.append("route_changed_since")
        metas[w.num] = m
    return metas


# ---------------------------------------------------------------- group timeline (between walks)

COUNTED_GAP = ("startup", "tail", "look", "wait_for_npc", "process", "plan", "checks", "wrapup", "launch", "retry",
               "unaccounted")
EXEMPT_GAP = ("talk", "portal", "owner", "safety", "at_npc", "air")


def interval_sub(a, b, ivs):
    """split [a,b] into (piece, is_owner) by owner intervals."""
    out = []
    cur = a
    for (s, e, _) in sorted(ivs):
        if e <= cur or s >= b:
            continue
        if s > cur:
            out.append((cur, s, False))
        out.append((max(cur, s), min(b, e), True))
        cur = min(b, e)
    if cur < b:
        out.append((cur, b, False))
    return out


def timeline(db, containers, walk_sums, metas, events, owner_iv, talk_range):
    """per container (round group or launcher run): every second in a class."""
    rows = []
    gap_events = []
    evs = sorted(events, key=lambda e: e.ts)
    for c in containers:
        a, b = c["start"], c["end"]
        if b is None or b <= a:
            continue
        ws = [s for s in walk_sums if a <= (s["start_abs"] + s["end_abs"]) / 2 <= b]
        ws.sort(key=lambda s: s["start_abs"])
        acc = dict((k, 0.0) for k in COUNTED_GAP + EXEMPT_GAP)
        acc.update(move=0.0, pause_in_walk=0.0, unlogged=0.0, unlogged_move_yd=0.0, exempt_in_walk=0.0)
        n_gap = 0
        s_gap = 0.0
        for s in ws:
            acc["move"] += s.get("move_s", 0.0)
            acc["pause_in_walk"] += s.get("r3_s", 0.0)
            acc["startup"] += s.get("startup_s", 0.0)
            acc["tail"] += s.get("tail_s", 0.0)
            acc["exempt_in_walk"] += s.get("exempt_s", 0.0)
            for k in ("startup_s", "tail_s"):
                if s.get(k, 0.0) > PAUSE_MS / 1000.0:
                    n_gap += 1
                    s_gap += s[k]
        # gaps between walks
        bounds = []
        cur = a
        last_pos = None
        last_portal = False
        last_origin = ""
        for s in ws + [None]:
            g0 = cur
            g1 = s["start_abs"] if s else b
            if g1 > g0:
                bounds.append((g0, g1, last_pos, last_portal, last_origin, s.get("origin", "") if s else ""))
            if s:
                cur = max(cur, s["end_abs"])
                last_pos = s.get("end_pos")
                m = metas.get(int(re.match(r"walk2_(\d+)", s["csv"]).group(1)))
                last_portal = bool((m and m.portal_line) or s.get("jumps"))
                last_origin = s.get("origin", "")
        for (g0, g1, pos0, portal0, prev_o, next_o) in bounds:
            inside = [e for e in evs if g0 < e.ts <= g1 + 0.999]
            t_prev = g0
            pos = pos0
            pieces = []
            if portal0:
                pe = min(g1, g0 + PORTAL_LOAD_MS / 1000.0)
                pieces.append((g0, pe, "portal", "load allowance after a portal walk"))
                t_prev = pe
            for e in inside:
                te = min(max(e.ts, t_prev), g1)
                cls = "process"
                note = e.text[:90]
                if e.kind == "look":
                    cls = "look"
                elif e.kind == "wait_look":
                    cls = "wait_for_npc"
                elif e.kind == "retry":
                    cls = "retry"
                elif e.kind == "go_start":
                    ck = min(e.checks, te - t_prev)
                    if te - ck > t_prev:
                        pieces.append((t_prev, te - ck, "launch", "before navgo checks"))
                    pieces.append((te - ck, te, "checks", "navgo checks"))
                    t_prev = te
                    continue
                elif e.kind == "go_exec":
                    cls = "wrapup" if prev_o == "go" else "plan"
                elif e.kind == "go_wrapup":
                    cls = "wrapup"
                elif e.kind == "portal":
                    cls = "process"
                elif e.kind == "interact":
                    npos = None
                    for sid, sp in (db.stop_npcs(e.launcher_npc) if e.launcher_npc else []):
                        if sid == e.npc:
                            npos = sp
                    if npos is None and e.npc in db.mage_talk:
                        npos = db.mage_talk[e.npc]
                    if npos is None:
                        npos = db.pos(e.npc)
                    end_pos = e.pos or e.stand
                    moved = 0.0
                    if e.path:
                        pts = e.path
                        if pos:
                            moved += math.hypot((pts[0][0] - pos[0]) * 17.7, (pts[0][1] - pos[1]) * 11.8)
                        for k in range(1, len(pts)):
                            moved += math.hypot((pts[k][0] - pts[k - 1][0]) * 17.7, (pts[k][1] - pts[k - 1][1]) * 11.8)
                    elif pos and end_pos:
                        moved = math.hypot((end_pos[0] - pos[0]) * 17.7, (end_pos[1] - pos[1]) * 11.8)
                    in_range = bool(pos and npos and math.hypot((pos[0] - npos[0]) * 17.7, (pos[1] - npos[1]) * 11.8) <= talk_range)
                    if moved < 0.5 and in_range:
                        cls = "talk"
                    else:
                        cls = "unlogged"
                        acc["unlogged_move_yd"] += moved
                    note = "npc %s result=%s moved=%.1f yd start_in_range=%s" % (e.npc, e.result, moved, in_range)
                    if end_pos:
                        pos = end_pos
                elif e.kind == "line":
                    if e.src.startswith("menu_handgo_"):
                        # navdrive go lines: before its leg = planning, after a go leg = wrap-up
                        cls = "wrapup" if prev_o == "go" else "plan"
                    elif "route_talk v" in e.text or "wait_" in e.text[:20] or "PATROL" in e.text[:20]:
                        cls = "launch"
                if te > t_prev:
                    pieces.append((t_prev, te, cls, note))
                t_prev = te
                if getattr(e, "pos", None) and e.kind != "interact":
                    pos = e.pos
            if g1 > t_prev:
                pieces.append((t_prev, g1, "launch" if g1 < b else "unaccounted", "until the next walk starts" if g1 < b else "until the container ends"))
            for (p0, p1, cls, note) in pieces:
                for (q0, q1, own) in interval_sub(p0, p1, owner_iv):
                    k = "owner" if own else cls
                    dur = q1 - q0
                    if dur <= 0:
                        continue
                    acc[k] = acc.get(k, 0.0) + dur
                    if k in COUNTED_GAP and dur > PAUSE_MS / 1000.0:
                        n_gap += 1
                        s_gap += dur
                    gap_events.append((c["name"], k, q0, q1, dur, note))
        r = dict(container=c["name"], round=c.get("round", ""), npcs=c.get("npcs", ""), walks=len(ws),
                 span_s=b - a, r3_gap_n=n_gap, r3_gap_s=s_gap)
        r.update(acc)
        rows.append(r)
    return rows, gap_events


def build_containers(rounds, lgroups):
    cs = []
    rounds = sorted(rounds, key=lambda r: r["start"])
    for r in rounds:
        gs = sorted(r["groups"], key=lambda g: g["start"])
        if gs and gs[0]["start"] > r["start"]:
            cs.append(dict(name="%s g0 (round start)" % r["label"], round=r["label"], start=r["start"],
                           end=gs[0]["start"], npcs=""))
        for k, g in enumerate(gs):
            e = gs[k + 1]["start"] if k + 1 < len(gs) else r["end"]
            cs.append(dict(name="%s g%d %s" % (r["label"], g["i"], g["npcs"]), round=r["label"], start=g["start"],
                           end=e, npcs=g["npcs"]))
        if not gs:
            cs.append(dict(name="%s (no group)" % r["label"], round=r["label"], start=r["start"], end=r["end"], npcs=""))
    # launcher runs outside rounds
    by = {}
    for g in lgroups:
        by.setdefault(g["key"], []).append(g)
    for k, gl in by.items():
        st = min(g["start"] for g in gl)
        en = max(g["end"] for g in gl)
        if any(r["start"] - 1 <= st <= r["end"] + 1 for r in rounds):
            continue
        cs.append(dict(name="run %s %s" % (k[0], k[1]), round="", start=st, end=en, npcs=k[0] or ""))
    between = []
    for i in range(1, len(rounds)):
        g = rounds[i]["start"] - rounds[i - 1]["end"]
        if 0 < g < 3600:
            between.append((rounds[i - 1]["label"], rounds[i]["label"], g))
    return sorted(cs, key=lambda c: c["start"]), between


# ---------------------------------------------------------------- baseline variants of the 02:05 numbers

def baseline_variants(db, walks):
    """rule 2/3 variants on csv with mtime 23:08 - 02:05:30 (the main session's window)."""
    lo = dtm.datetime(2026, 11, 26, 23, 8).timestamp()
    hi = dtm.datetime(2026, 11, 27, 2, 5, 30).timestamp()
    ws = [w for w in walks if lo <= w.end <= hi]
    out = dict(n_csv=len(ws), n_csv_valid2=sum(1 for w in ws if sum(1 for r in w.rows if r["valid"]) >= 2))
    rev = 0
    rev_all = 0
    z_all_n = z_all_s = z_mid_n = z_mid_s = z_rowdur_n = z_rowdur_s = 0
    for w in ws:
        sides = []
        for r in w.rows:
            ks = keyset(r["keys"])
            sd = "L" if "L" in ks else ("R" if "R" in ks else None)
            if sd:
                sides.append((r["t"], sd))
        for k in range(1, len(sides)):
            if sides[k][1] != sides[k - 1][1]:
                rev_all += 1
                if sides[k][0] - sides[k - 1][0] < 500:
                    rev += 1
        R = [r for r in w.rows if r["valid"]]
        runs = []
        i = 0
        while i < len(R):
            if R[i]["speed"] < 0.05:
                j = i
                while j + 1 < len(R) and R[j + 1]["speed"] < 0.05:
                    j += 1
                end = R[j + 1]["t"] if j + 1 < len(R) else R[j]["t"]
                runs.append((i, j, end - R[i]["t"], R[j]["t"] - R[i]["t"]))
                i = j + 1
            else:
                i += 1
        for k, (i0, j0, dur, rd) in enumerate(runs):
            if dur > 300:
                z_all_n += 1
                z_all_s += dur / 1000.0
                if i0 != 0 and j0 != len(R) - 1:
                    z_mid_n += 1
                    z_mid_s += dur / 1000.0
            if rd > 300:
                z_rowdur_n += 1
                z_rowdur_s += rd / 1000.0
    out.update(rev_lt500=rev, rev_all=rev_all, z_all=(z_all_n, z_all_s), z_mid=(z_mid_n, z_mid_s),
               z_rowdur=(z_rowdur_n, z_rowdur_s))
    return out


# ---------------------------------------------------------------- output

def fmt(v):
    if isinstance(v, float):
        return "%.2f" % v
    if isinstance(v, (list, tuple)):
        return ";".join(str(x) for x in v)
    return str(v)


def write_tsv(path, cols, rows):
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(cols) + "\n")
        for r in rows:
            f.write("\t".join(fmt(r.get(c, "")).replace("\t", " ").replace("\n", " ") for c in cols) + "\n")


def byte_ok(path):
    with open(path, "rb") as f:
        b = f.read()
    try:
        b.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return b"\r" not in b


ROUTE_COLS = ["file", "kind", "npc", "npc_src", "npc_x", "npc_y", "npc_spread_yd", "stop_npcs", "points", "len_yd",
              "run_yd", "walk_yd", "end_to_npc_yd", "r1_state", "r1_pts", "r1_yd_seg", "r1_yd_clip",
              "r1_yd_clip_nearest", "walk_yd_near_left_npc", "bends", "r2_pairs_91", "r2_pairs_70", "r2_min_gap_yd",
              "r3_stops_mid", "r3_hard_vertices", "r3_soft_stopturns", "notes"]
WALK_COLS = ["csv", "origin", "label", "group", "npc", "kind", "result", "rows", "valid_rows", "dur_s", "move_s",
             "r1_state", "r1_walk_s", "r1_walk_yd", "r1_walk_s_nearest", "walk_s", "walk_nokey_s", "not_run_s",
             "not_run_yd", "r2_key_def", "r2_key_poss", "r2_key_only", "r2_face_def", "r2_face_poss", "r2_union",
             "r2_union_incl_poss", "facing_bounce", "facing_bounce_near_pulse", "r3_n", "r3_s", "r3_vertex",
             "r3_reaim", "r3_turn", "r3_tap", "r3_runinplace", "r3_stall", "r3_recover", "r3_wait", "r3_air_stuck", "fail_end_n",
             "fail_end_s", "startup_s", "tail_s", "exempt_s", "at_npc_s", "owner_s", "portal_s", "safety_s", "air_s",
             "jumps", "hud_fail_rows", "flags"]
GROUP_COLS = ["container", "round", "npcs", "walks", "span_s", "move", "pause_in_walk", "startup", "tail", "look",
              "wait_for_npc", "process", "launch", "checks", "plan", "wrapup", "retry", "unaccounted", "talk",
              "unlogged", "unlogged_move_yd", "portal", "owner", "exempt_in_walk", "r3_gap_n", "r3_gap_s"]


def run_routes(db, files, overrides):
    rows, det = [], []
    for f in files:
        r, d, rt = analyse_route(db, f, overrides.get(os.path.normcase(os.path.abspath(f))))
        rows.append(r)
        for x in d:
            det.append(dict(file=r["file"], rule=x[0], where=x[1], value=x[2], threshold=x[3], detail=x[4]))
    if not overrides:
        rows += moving_rows(db)
    return rows, det


def route_total(rows):
    T = dict(file="TOTAL", kind="%d files" % len(rows))
    T["r1_state"] = "fail %d / pass %d / undecided %d" % (
        sum(1 for r in rows if r.get("r1_state") == "fail"), sum(1 for r in rows if r.get("r1_state") == "pass"),
        sum(1 for r in rows if str(r.get("r1_state", "")).startswith("undecided")))
    for c in ("len_yd", "run_yd", "walk_yd", "r1_yd_seg", "r1_yd_clip", "r1_pts", "bends", "r2_pairs_91", "r2_pairs_70",
              "r3_stops_mid", "r3_hard_vertices", "r3_soft_stopturns"):
        T[c] = sum((r.get(c) or 0) for r in rows if r.get("r1_state") != "undecided(npc_unknown)" or c not in ("r1_yd_seg", "r1_yd_clip", "r1_pts"))
    return T


def run_walks(db, csvs, since, until, talk_range):
    walks = []
    for p in csvs:
        try:
            walks.append(read_csv(p))
        except (IOError, OSError):
            pass
    walks.sort(key=lambda w: (w.start, w.num))
    refs, events, rounds, lgroups, mage_lines = parse_logs(since, until)
    owner = owner_intervals(since, until)
    owner_iv = [(a, b) for a, b, _ in owner]
    drv = parse_driver_log(since, until)
    metas = assign_meta(db, walks, refs, mage_lines, events, drv)
    sums, evs = [], []
    skipped = []        # csv names with fewer than two valid rows (no times to place them; counted in the report)
    route_cache = {}
    for w in walks:
        if sum(1 for r in w.rows if r["valid"]) < 2:
            skipped.append(w.name)
            continue
        m = metas[w.num]
        hard_pts = None
        if m.route and os.path.isfile(m.route) and "route_changed_since" not in m.flags:
            if m.route not in route_cache:
                try:
                    rt = parse_route(m.route)
                    if rt.scale and rt.pts:
                        P = yd_pts(rt)
                        hd = prepare_hard(rt, P)
                        route_cache[m.route] = [P[i] for i in range(len(P)) if hd[i]["hard"] and i < len(P) - 1]
                    else:
                        route_cache[m.route] = None
                except (IOError, OSError):
                    route_cache[m.route] = None
            hard_pts = route_cache[m.route]
        if m.kind == "target" and m.npc and m.npc in db.moving:
            m.kind = "moving"
        S, E = analyse_walk(w, m, owner_iv, talk_range, route_hard_pts=hard_pts)
        if w.end > time.time() - 5:
            S["flags"].append("maybe_open")
        sums.append(S)
        evs += E
    containers, between = build_containers(rounds, lgroups)
    for s in sums:
        mid = (s["start_abs"] + s["end_abs"]) / 2
        for c in containers:
            if c["start"] <= mid <= c["end"]:
                s["group"] = c["name"]
                break
    grows, gevs = timeline(db, containers, sums, metas, events, owner, talk_range)
    return dict(walks=walks, sums=sums, events=evs, groups=grows, gap_events=gevs, between=between, owner=owner,
                rounds=rounds, skipped=skipped)


def walk_total(sums):
    T = dict(csv="TOTAL", origin="%d walks" % len(sums))
    for c in WALK_COLS:
        if c in ("csv", "origin", "label", "group", "npc", "kind", "result", "r1_state", "flags"):
            continue
        T[c] = sum((s.get(c) or 0) for s in sums if isinstance(s.get(c, 0), (int, float)))
    T["r1_state"] = "fail %d / pass %d / undecided %d" % (
        sum(1 for s in sums if s.get("r1_state") == "fail"), sum(1 for s in sums if s.get("r1_state") == "pass"),
        sum(1 for s in sums if str(s.get("r1_state", "")).startswith("undecided")))
    return T


def top(rows, key, n=10, filt=None):
    rr = [r for r in rows if isinstance(r.get(key), (int, float)) and r.get(key) > 0 and (filt is None or filt(r))]
    return sorted(rr, key=lambda r: -r[key])[:n]


def report(path, routes=None, walks=None, wall=0.0, files_written=(), args_text="", baseline=None):
    L = []
    L.append("# rules_check report")
    L.append("")
    L.append("## \u6458\u8981\uff08\u7d66\u5e33\u865f\u4e3b\u4eba\uff09")
    L.append("")
    if routes:
        rows = routes["rows"]
        lr = [r for r in rows if r.get("kind") in ("target", "transfer")]
        fail = [r for r in lr if r.get("r1_state") == "fail"]
        ins = [r for r in rows if re.search(r"/route_\d+_in\.txt$", r["file"])]
        insf = [r for r in ins if r.get("r1_state") == "fail"]
        L.append("- \u8def\u7dda\u6a94 %d \u500b\uff08\u542b\u6cd5\u5e2b\u5854\u3001\u53cd\u5411\u6a94\uff1b\u770b\u5f97\u51fa\u76ee\u6a19\u6216\u662f\u8f49\u5834\u7684 %d \u500b\uff09\u3002" % (len(rows), len(lr)))
        L.append("- \u898f\u5247\u4e00\uff083 \u78bc\u5916\u7528\u8d70\u7684\uff09\uff1a%d \u500b\u6a94\u9055\u898f\uff0c3 \u78bc\u5916\u8d70\u8def\u5408\u8a08 %.0f \u78bc\uff1b\u5176\u4e2d\u9304\u88fd\u7684 route_<id>_in.txt %d \u689d\u88e1 %d \u689d\u9055\u898f\u3001%.0f \u78bc\u3002" % (
            len(fail), sum(r.get("r1_yd_clip") or 0 for r in fail), len(ins), len(insf),
            sum(r.get("r1_yd_clip") or 0 for r in insf)))
        L.append("- \u898f\u5247\u4e8c\uff080.5 \u79d2\u5167\u53cd\u5411\u8f49\uff0c\u5f9e\u8def\u7dda\u5f62\u72c0\u9810\u6e2c\uff09\uff1a\u4ee5\u6bcf\u79d2 9.1 \u78bc\u7b97 %d \u5c0d\u3001\u4ee5\u6bcf\u79d2 7.0 \u78bc\u7b97 %d \u5c0d\uff0c\u5206\u4f48\u5728 %d \u500b\u6a94\u3002" % (
            sum(r.get("r2_pairs_91") or 0 for r in rows), sum(r.get("r2_pairs_70") or 0 for r in rows),
            sum(1 for r in rows if (r.get("r2_pairs_91") or 0) > 0)))
        L.append("- \u898f\u5247\u4e09\uff08\u9014\u4e2d\u505c\uff0c\u5f9e\u8def\u7dda\u6a94\u9810\u6e2c\uff09\uff1a\u4e2d\u9014 stop \u8a18\u865f %d \u500b\u3001\u6025\u5f4e\u786c\u9ede %d \u500b\u3001\u770b\u524d\u65b9\u504f\u592a\u591a\u8981\u505c\u4e0b\u8f49\u8eab %d \u500b\u3002" % (
            sum(r.get("r3_stops_mid") or 0 for r in rows), sum(r.get("r3_hard_vertices") or 0 for r in rows),
            sum(r.get("r3_soft_stopturns") or 0 for r in rows)))
    if walks:
        S = walks["sums"]
        T = walk_total(S)
        G = walks["groups"]
        gap_s = sum(g["r3_gap_s"] for g in G)
        gap_n = sum(g["r3_gap_n"] for g in G)
        L.append("- \u8d70\u8def\u7d00\u9304 %d \u8d9f\u3002\u898f\u5247\u4e00\uff1a3 \u78bc\u5916\u7528\u8d70\u7684 %.1f \u79d2\u3001%.0f \u78bc\uff08%d \u8d9f\u9055\u898f\uff09\uff1b\u5012\u9000\u8d70\uff08S\uff0c\u4e0d\u7b97\u8dd1\uff09%.1f \u79d2\u53e6\u5217\u3002" % (
            len(S), T["r1_walk_s"], T["r1_walk_yd"], sum(1 for s in S if s.get("r1_state") == "fail"), T["not_run_s"]))
        L.append("- \u898f\u5247\u4e8c\uff1a0.5 \u79d2\u5167\u53cd\u5411\u8f49 %d \u6b21\uff08\u6309\u9375\u78ba\u5b9a %d\u3001\u8f49\u5411\u89d2\u78ba\u5b9a %d\uff0c\u5169\u8005\u5408\u4f75\u53bb\u91cd\uff1b\u518d\u52a0\u300c\u53ef\u80fd\u300d\u5171 %d \u6b21\uff09\u3002" % (
            T["r2_union"], T["r2_key_def"], T["r2_face_def"], T["r2_union_incl_poss"]))
        L.append("- \u898f\u5247\u4e09\uff1a\u8d70\u8def\u9014\u4e2d\u505c\u8d85\u904e 0.3 \u79d2 %d \u6b21\u3001%.0f \u79d2\uff08\u542b\u6c92\u8d70\u5230\u6642\u6700\u5f8c\u5361\u4f4f\u7684 %d \u6b21\uff09\uff1b\u6bcf\u8d9f\u8d77\u6b65\u548c\u5230\u7ad9\u7684\u505c %.0f \u79d2\uff1b\u8d9f\u8207\u8d9f\u4e4b\u9593\uff08\u8173\u672c\u3001\u770b\u4e00\u5708\u3001\u7b49\u5f85\u7b49\uff09%.0f \u79d2\u3002\u5404\u7d44\u5408\u8a08\u8d85\u904e 0.3 \u79d2\u7684\u505c\u5171 %d \u6bb5\u3001%.0f \u79d2\u3002" % (
            T["r3_n"], T["r3_s"], T["fail_end_n"], T["startup_s"] + T["tail_s"],
            sum(g.get(k, 0.0) for g in G for k in ("look", "wait_for_npc", "process", "launch", "checks", "plan", "wrapup", "retry", "unaccounted")),
            gap_n, gap_s))
        L.append("- \u4e0d\u7b97\u9055\u898f\uff08\u5c0d\u8a71\u3001\u50b3\u9001\u9580\u3001\u5e33\u865f\u4e3b\u4eba\u63a5\u624b\u3001\u5b89\u5168\u505c\u3001\u5df2\u5728 NPC \u8eab\u908a\uff09%.0f \u79d2\uff1binteract2 \u81ea\u5df1\u8d70\u52d5\u3001\u6c92\u6709\u8d70\u8def\u7d00\u9304\u7684 %.0f \u79d2\uff08\u5171\u79fb\u52d5\u7d04 %.0f \u78bc\uff09\u7121\u6cd5\u5224\u65b7\u3002" % (
            T["exempt_s"] + sum(g.get(k, 0.0) for g in G for k in ("talk", "portal", "owner")),
            sum(g.get("unlogged", 0.0) for g in G), sum(g.get("unlogged_move_yd", 0.0) for g in G)))
    if walks:
        G = walks["groups"]
        zh = dict(look="\u770b\u4e00\u5708 look", wait_for_npc="\u7ad9\u8457\u7b49\u8d70\u52d5\u7684 NPC", process="\u8173\u672c\u96dc\u9805", launch="\u9078\u55ae\u555f\u52d5\u8173\u672c\u3001\u7b49\u4e0b\u4e00\u8d9f\u958b\u59cb",
                  checks="\u8d77\u6b65\u6aa2\u67e5", plan="\u8d70\u8def\u7a0b\u5f0f\u6392\u8def\u7dda", wrapup="\u8d70\u8def\u7a0b\u5f0f\u6536\u5c3e\uff08\u5efa\u5730\u5716\uff09", retry="\u91cd\u8a66", unaccounted="\u6c92\u6709\u8a18\u9304\u53ef\u5c0d",
                  startup="\u6bcf\u8d9f\u8d77\u6b65", tail="\u5230\u7ad9\u5f8c")
        tot = sorted(((sum(g.get(k, 0.0) for g in G), k) for k in zh), reverse=True)
        L.append("- \u8d9f\u8207\u8d9f\u4e4b\u9593\u505c\u8457\u7684\u6642\u9593\uff0c\u6700\u591a\u82b1\u5728\uff1a" + "\u3001".join("%s %.0f \u79d2" % (zh[k], v) for v, k in tot[:5] if v > 0) + "\u3002")
        sk = walks.get("skipped") or []
        L.append("- skipped: %d records without two valid rows%s" % (len(sk), (" (" + ", ".join(sk) + ")") if sk else ""))
    L.append("- \u9019\u652f\u5de5\u5177\u53ea\u91cf\u4e0d\u64cb\uff08\u7d50\u675f\u78bc\u4e00\u5f8b 0\uff09\u3002\u300c\u5c0d\u8a71\u8ddd\u96e2\u300d\u66ab\u5b9a 5 \u78bc\u3001\u5012\u9000\u8d70\uff08S\uff09\u7b97\u4e0d\u7b97\u9055\u898f\uff0c\u8981\u5e33\u865f\u4e3b\u4eba\u6c7a\u5b9a\u3002")
    L.append("")
    if baseline:
        L.append("## \u5c0d\u7167 02:05 \u7684\u8d77\u9ede\u6578\u5b57 / baseline of 02:05")
        L.append("")
        L.append("| item | 02:05 | this tool, variant | value | match |")
        L.append("|---|---|---|---|---|")
        for row in baseline:
            L.append("| " + " | ".join(str(x) for x in row) + " |")
        L.append("")
        L.append("\u5dee\u5728\u54ea\u3001\u70ba\u4ec0\u9ebc\uff0802:05 \u7684\u7a0b\u5f0f\u4e0d\u5728\u5c08\u6848\u88e1\uff0c\u53ea\u80fd\u7528\u7d50\u679c\u5c0d\u7b97\u6cd5\uff09\uff1a")
        L.append("")
        L.extend(BASELINE_WHY)
        L.append("")
    if routes:
        rows = routes["rows"]
        L.append("## Routes: ten worst per rule")
        L.append("")
        L.append("Rule 1 (yd of walk outside 3 yd, exact clip):")
        for r in top(rows, "r1_yd_clip", filt=lambda r: r.get("r1_state") == "fail"):
            L.append("- %s %s: %.1f yd (points %s), npc %s %s" % (r["file"], r.get("kind"), r["r1_yd_clip"], r.get("r1_pts"),
                                                               r.get("npc", ""), r.get("npc_src", "")))
        L.append("")
        L.append("Rule 2 (reversal pairs at 9.1 yd/s):")
        for r in top(rows, "r2_pairs_91"):
            L.append("- %s: %d pairs (7.0: %d), smallest gap %s yd, %s bends" % (r["file"], r["r2_pairs_91"], r.get("r2_pairs_70", 0),
                                                                             fmt(r.get("r2_min_gap_yd")), r.get("bends")))
        L.append("")
        L.append("Rule 3 (predicted stops: mid stop + hard vertex + soft stop-turn):")
        for r in rows:
            r["_r3"] = (r.get("r3_stops_mid") or 0) + (r.get("r3_hard_vertices") or 0) + (r.get("r3_soft_stopturns") or 0)
        for r in top(rows, "_r3"):
            L.append("- %s: %d (stop %d, hard %d, soft %d)" % (r["file"], r["_r3"], r.get("r3_stops_mid", 0),
                                                              r.get("r3_hard_vertices", 0), r.get("r3_soft_stopturns", 0)))
        L.append("")
    if walks:
        S = walks["sums"]
        L.append("## Walks: ten worst per rule")
        L.append("")
        L.append("Rule 1 (s of walk pace outside 3 yd / on a transfer):")
        for s in top(S, "r1_walk_s"):
            L.append("- %s %s %s npc %s: %.1f s, %.1f yd" % (s["csv"], s["origin"], s["label"][:40], s.get("npc", ""), s["r1_walk_s"], s["r1_walk_yd"]))
        L.append("")
        L.append("Rule 2 (reversals, union of key and facing, definite):")
        for s in top(S, "r2_union"):
            L.append("- %s %s %s: %d (keys %d, facing %d, key_only %d)" % (s["csv"], s["origin"], s["label"][:40], s["r2_union"],
                                                                        s["r2_key_def"], s["r2_face_def"], s["r2_key_only"]))
        L.append("")
        L.append("Rule 3 (s standing within the walk, > 0.3 s each, incl. fail_end):")
        for s in top(S, "r3_s"):
            cl = ", ".join("%s %.1f" % (c, s.get("r3_" + c, 0)) for c in MECHS if s.get("r3_" + c, 0) > 0)
            L.append("- %s %s %s result=%s: %d stops, %.1f s (%s%s)" % (s["csv"], s["origin"], s["label"][:40], s["result"], s["r3_n"], s["r3_s"], cl,
                                                                     ", fail_end %.1f" % s["fail_end_s"] if s.get("fail_end_s") else ""))
        L.append("")
        T = walk_total(S)
        L.append("Standing within walks by class (s): " + ", ".join("%s %.1f" % (c, T.get("r3_" + c, 0)) for c in
                                                                    MECHS) +
                 ", fail_end %.1f; start-up %.1f, end %.1f; exempt %.1f (at_npc %.1f, owner %.1f, portal %.1f, safety %.1f, air %.1f)" % (
                     T["fail_end_s"], T["startup_s"], T["tail_s"], T["exempt_s"], T["at_npc_s"], T["owner_s"], T["portal_s"], T["safety_s"], T["air_s"]))
        L.append("")
        G = walks["groups"]
        L.append("## Where the time between walks went (all containers)")
        L.append("")
        keys = ["move", "pause_in_walk", "startup", "tail", "look", "wait_for_npc", "process", "launch", "checks", "plan",
                "wrapup", "retry", "unaccounted", "talk", "unlogged", "portal", "owner", "exempt_in_walk"]
        tot = dict((k, sum(g.get(k, 0.0) for g in G)) for k in keys)
        span = sum(g["span_s"] for g in G)
        L.append("Containers %d (round groups and launcher runs outside rounds), %.0f s in all." % (len(G), span))
        L.append("")
        L.append("| class | s | share |")
        L.append("|---|---|---|")
        for k in keys:
            L.append("| %s | %.1f | %.0f %% |" % (k, tot[k], 100.0 * tot[k] / span if span else 0))
        L.append("")
        L.append("Gaps between rounds (printed apart, not in the groups): " + (", ".join("%s->%s %.0f s" % b for b in walks["between"]) or "none"))
        L.append("")
        L.append("Owner time used (recordings): " + (", ".join("%s %s-%s" % (o[2], dtm.datetime.fromtimestamp(o[0]).strftime("%H:%M:%S"),
                                                                            dtm.datetime.fromtimestamp(o[1]).strftime("%H:%M:%S")) for o in walks["owner"]) or "none"))
        L.append("")
        L.append("Ten containers with the most counted standing between walks:")
        for g in top(G, "r3_gap_s"):
            L.append("- %s: %d pieces, %.1f s (look %.1f, process+launch %.1f, checks %.1f, plan %.1f, wrapup %.1f, startup %.1f, tail %.1f, retry %.1f, unaccounted %.1f); unlogged %.1f s / %.1f yd" % (
                g["container"], g["r3_gap_n"], g["r3_gap_s"], g["look"], g["process"] + g["launch"], g["checks"], g["plan"], g["wrapup"],
                g["startup"], g["tail"], g["retry"], g["unaccounted"], g["unlogged"], g["unlogged_move_yd"]))
        L.append("")
        L.append("## One line per walk")
        L.append("")
        for s in S:
            L.append("- %s %s [%s] npc=%s %s r1=%s %.1fs/%.1fyd r2=%d r3=%d/%.1fs su=%.1f end=%.1f ex=%.1f %s" % (
                s["csv"], s["origin"], s.get("label", "")[:30], s.get("npc", ""), s.get("result", ""), s.get("r1_state"),
                s.get("r1_walk_s", 0), s.get("r1_walk_yd", 0), s.get("r2_union", 0), s.get("r3_n", 0), s.get("r3_s", 0),
                s.get("startup_s", 0), s.get("tail_s", 0), s.get("exempt_s", 0), " ".join(s.get("flags", []))))
        L.append("")
    if routes:
        L.append("## One line per route file")
        L.append("")
        for r in routes["rows"]:
            L.append("- %s %s npc=%s r1=%s clip %.1f yd seg %.1f yd pts %s; r2 %s/%s; r3 stop %s hard %s soft %s %s" % (
                r["file"], r.get("kind"), r.get("npc", ""), r.get("r1_state"), r.get("r1_yd_clip") or 0, r.get("r1_yd_seg") or 0,
                r.get("r1_pts", ""), r.get("r2_pairs_91", ""), r.get("r2_pairs_70", ""), r.get("r3_stops_mid", ""),
                r.get("r3_hard_vertices", ""), r.get("r3_soft_stopturns", ""), "; ".join(r.get("notes", []))))
        L.append("")
    L.append("## Definitions, thresholds and what is proven / a guess")
    L.append("")
    L.extend(DEFINITIONS)
    L.append("")
    L.append("## Run")
    L.append("")
    L.append("- command: `%s`" % args_text)
    L.append("- wall time %.2f s (one process)." % wall)
    for f in files_written:
        L.append("- %s: %s" % (os.path.relpath(f, ROOT).replace("\\", "/"), "UTF-8, LF, ok" if byte_ok(f) else "BYTE CHECK FAILED"))
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")


BASELINE_WHY = [
    "- \u898f\u5247\u4e00\uff1a\u7528 NPC \u4f4d\u7f6e\u3001\u628a\u8d70\u8def\u7dda\u6bb5\u5728 3 \u78bc\u5713\u4e0a\u7cbe\u78ba\u88c1\u5207\uff0c\u5f97 61 \u689d\u88e1 60 \u689d\u3001\u7d04 1870 \u78bc\uff0c\u548c 02:05 \u7684 1849 \u78bc\u5dee\u7d04 1%\uff0c"
    "\u7b97\u6cd5\u61c9\u8a72\u76f8\u540c\uff08\u4e09\u7a2e NPC \u4f4d\u7f6e\u4f86\u6e90\u53ea\u5dee\u5e7e\u78bc\uff09\uff1b\u53ea\u7b97\u300c\u6709\u6c92\u6709\u8d70\u8def\u300d\u4e0d\u770b NPC \u662f 1913 \u78bc\uff0c\u5dee 3.4%\uff0c\u4e0d\u662f\u5b83\u3002",
    "- \u8d9f\u6578 184\uff1a23:08 \u5230 02:05:30 \u4e4b\u9593\u5176\u5be6\u6709 193 \u500b\u8d70\u8def\u7d00\u9304\uff0c\u88ab\u8173\u672c\u6216\u8a18\u9304\u6a94\u9ede\u540d\u7684 154 \u500b\uff0c\u5169\u500b\u90fd\u4e0d\u662f 184\uff1b02:05 \u7684\u7be9\u9078\u689d\u4ef6\u627e\u4e0d\u5230\u3002",
    "- \u898f\u5247\u4e8c 226\uff1a\u53ea\u770b\u6309\u9375\u6b04\u3001\u5de6\u53f3\u63db\u908a\u76f8\u9694\u4e0d\u5230 500 \u6beb\u79d2\u7684\u7b97\u6cd5\u5f97 231\uff08\u5dee 2.2%\uff09\uff0c\u6700\u63a5\u8fd1\u3002\u9019\u652f\u5de5\u5177\u53e6\u5916\u770b\u8f49\u5411\u89d2\uff1a"
    "\u6309\u9375\u6b04\u53ea\u8a18\u64f7\u53d6\u90a3\u4e00\u523b\u6309\u8457\u7684\u9375\uff0c\u77ed\u65bc\u4e00\u500b\u9031\u671f\u7684\u8f49\u5411\u548c\u57f7\u884c\u7a0b\u5f0f\u539f\u5730\u8f49\u5728\u6309\u9375\u6b04\u770b\u4e0d\u5230\uff0c\u5728\u8f49\u5411\u89d2\u770b\u5f97\u5230\uff0c\u6240\u4ee5\u540c\u4e00\u6642\u6bb5\u78ba\u5b9a\u7684\u53cd\u5411\u8f49\u591a\u5f88\u591a\uff08\u898b\u8868\u4e2d THIS TOOL \u4e00\u5217\uff09\u3002",
    "- \u898f\u5247\u4e09 543 \u6b21 358 \u79d2\uff1a\u5e7e\u7a2e\u53ea\u770b\u901f\u5ea6\u6b04\u7684\u7b97\u6cd5\uff08\u5168\u90e8\u3001\u53bb\u6389\u982d\u5c3e\u3001\u7528\u5217\u6642\u9593\u7b97\uff09\u90fd\u5c0d\u4e0d\u4e0a\u3002\u9019\u652f\u5de5\u5177\u7528\u4f4d\u7f6e\u5224\u65b7\u505c\u4f4f"
    "\uff08\u901f\u5ea6\u6b04\u9084\u5beb 9.1 \u4f46\u4eba\u6c92\u52d5\u7684\u539f\u5730\u8dd1\u3001\u9ede\u4e00\u4e0b W \u7684\u788e\u6b65\u90fd\u7b97\uff09\uff0c\u8d77\u6b65\u548c\u5230\u7ad9\u53e6\u5217\uff0c\u540c\u4e00\u6642\u6bb5\u7684\u6578\u5b57\u898b\u8868\u4e2d THIS TOOL \u4e00\u5217\u3002",
]

DEFINITIONS = [
    "- Yards: map units x the file's scale (map 1453: 17.7 x 11.8). Walk logs are read with the 1453 scale.",
    "- NPC position (rule 1): launcher command line (talk_<id>.sh, mage tour `talk` lines) first, then cmangos "
    "sw_creatures.tsv (spawn nearest npcs.tsv), then npcs.tsv. Spread over 1.5 yd: note pos_unsure with the range.",
    "- Route rule 1: r1_yd_clip = walk-pace segment length outside the 3.0 yd circle, cut exactly (a segment's pace "
    "is the pace of the point it ends at, NAV2_SPEC 252); r1_yd_seg = whole segments ending at a walk point "
    "farther than 3 yd. Transfers (_back/_out, mage S/B/G/Z): every walk yard. r1_yd_clip_nearest: distance to the "
    "nearest NPC of the stop (SHOULD-6, a reading for the owner).",
    "- Route rule 2: points closer than the arrival radius (0.6 run / 0.3 walk / tol=) merged; Douglas-Peucker "
    "with the executor's chord tolerance 0.3 yd (0.2 narrow) per stretch of one pace; a bend is a vertex with "
    "|turn| >= 8 deg (2 x TnCalmDeadDeg); same-sign bends closer than 1.0 yd are one bend; a pair = consecutive "
    "opposite bends closer than 0.5 s of travel (4.55 yd at 9.1, 3.5 yd at 7.0, 1.25 yd at walk). GUESS: the "
    "spacing of bends in the file stands for the spacing of the turns (pure pursuit starts each turn about its "
    "look-ahead early, which shifts both turns alike).",
    "- Route rule 3: `stop` before the last point; a hard vertex by Prepare() (WowHelperNav.cs 2246-2258: corner "
    "at a RAW point above 40 deg narrow / 75 walk / 50 run, not on a jump point); a soft stop-turn = heading error "
    "from the incoming bearing to the look-ahead point (3.0 / 1.5 / 1.0 yd, clamped at the next hard point) above "
    "TnStopTurnRun 50 / TnStopTurnWalk 70 (Walk2Core 3183). GUESS for the soft case: the character's heading at a "
    "point equals the incoming bearing. Start-up turns, re-aims and stalls cannot be predicted from a file.",
    "- Walk standing (MUST-1/2): a row stands when its speed column is under 0.05 OR the path covered in a centred "
    "300 ms window is under 0.5 yd (1.67 yd/s; running covers 2.7 yd, walking 0.75 yd). This catches running in "
    "place (speed 9.10, position frozen) and correction taps. A standing span lasts from its first standing row to "
    "the next moving row. Counted when longer than 300 ms.",
    "- Start-up lasts until the character is 1.5 yd from its start position, the end from the last time it was "
    "1.5 yd from its final position. Standing there is start-up / end time (counted between walks), not a "
    "within-walk pause; for a walk that did not arrive the end is `fail_end` (within the walk).",
    "- Exempt standing: `owner` (FLAGS2 bit 16/17, inside an owner recording rec_*_owner*.txt / demo_*_owner*.csv "
    "[end = mtime, start = end - last ms], or the end of a walk whose result is chatfocus/keylost - ASSUMED from "
    "the result word); `portal` (within 3 s after a position jump: step > 9.1 yd/s x dt + 1.5 yd - the allowance "
    "of 3 s is an assumption); `air` (FALLING flag: not speed 0); `at_npc` (after first entering the talking range "
    "of the walk's target, all rows within it; range 5.0 yd = TnIaClickYd, owner to confirm); `safety` (end of a "
    "walk with result water/waterahead/stopped).",
    "- Within-walk classes (first that fits): vertex (idx rises during or 150 ms after, or within 0.9 yd of a hard "
    "point of the route), reaim (cross_yd >= 1.4 before), turn (facing turns >= 5 deg, no W), tap (two or more "
    "separate moving pulses inside: NavApproach taps), recover (S/J), runinplace (W held, speed column > 2 but no "
    "progress), stall (W held), turn, wait.",
    "- Walk rule 1: rows at 2.0-2.6 yd/s by speed alone (SHOULD-4), not standing, not owner, not across a jump; "
    "time = to the next row (max 1 s), yards = to the next row; violation when farther than 3.0 yd from the target "
    "(launcher position), any walk row on a transfer; patrol chunks: undecided(moving_npc); unnamed walks: "
    "undecided(npc_unknown). Back-pedal (S at 3.5-5.5 yd/s) printed as not_run (owner decision).",
    "- Walk rule 2, keys: a side change L<->R; upper = t(first other-side row) - t(last same-side row), lower = the "
    "inner row times; definite if upper < 500 ms, possible if lower < 500 <= upper. key_only = definite with no "
    "facing change around it (SHOULD-9). Facing: changes under 0.3 deg ignored; one-row bounces A-B-A within 0.15 "
    "deg without L/R are not turns (facing_bounce; _near_pulse when next to a row gap over 300 ms or an L/R row); "
    "episodes under 1.0 deg dropped; reversal bounds from the row intervals as for keys. Union = definite events "
    "of either source, merged within 200 ms. Jump rows and owner time are left out.",
    "- Between walks (groups): round groups from `group i/n` lines (round start piece = g0), launcher runs outside "
    "rounds (menu_handgo + menu_hand of one stamp). A gap between two walks is cut at the launcher lines in it; the "
    "piece before a line takes that line's class: look -> look (counted, NAV2_SPEC 43.5 overrules the turning "
    "look; ASSUMED: the NPC was reachable by one run), look k in wait_4982 -> wait_for_npc (counted, 43.3), "
    "interact2 -> talk (exempt) only when the character stood within the talking range of that NPC before it and "
    "it moved under 0.5 yd, otherwise `unlogged` (undecided: interact2 and look move and turn without a walk log, "
    "MUST-3); navgo checks / plan (start -> exec) / wrapup (map build, exit=) / retry (h.sh retry) / launch (until "
    "the next walk starts) / unaccounted (until the container ends). Launcher time stamps have 1 s resolution.",
    "- csv times: end = file mtime, start = end - last ms. Launcher line more than 3 s away: flag time_unsure. "
    "Mage tour walks (no log=) are matched by mtime within 1.5 s and rows = cycles + 1 (+-2) (MUST-4).",
    "- Proven: thresholds and line numbers above (read in WowHelperNav.cs round 23 source), csv semantics (keys "
    "held at capture time; empty rows on a hud failure). Guesses: bend spacing as turn spacing; the soft stop-turn "
    "heading; the 3 s portal allowance; owner time from result words and recording spans.",
]


# ---------------------------------------------------------------- self test

def selftest(out_dir):
    lines = []
    ok_all = [True]

    def chk(name, cond, info=""):
        lines.append("%s %s %s" % ("PASS" if cond else "FAIL", name, info))
        if not cond:
            ok_all[0] = False

    db = Db()
    sx, sy = SCALE_1453

    def mk_route(pts_yd, tmpname, npc=None):
        dd = os.path.join(out_dir, "_selftest")
        if not os.path.isdir(dd):
            os.makedirs(dd)
        p = os.path.join(dd, tmpname)
        with io.open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write("map 1453\nscale 17.7 11.8\n")
            for (x, y, fl) in pts_yd:
                f.write("p %.6f %.6f %s\n" % (x / sx, y / sy, fl))
        return p

    npc = (50.0 * sx, 50.0 * sy)
    nposm = (50.0, 50.0)
    tmp = []
    # 1 straight run, last two walk within 3 yd
    p = mk_route([(npc[0] - 20, npc[1], "run"), (npc[0] - 2, npc[1], "walk"), (npc[0] - 0.5, npc[1], "walk stop")], "t1.txt")
    tmp.append(p)
    r, d, _ = analyse_route(db, p, ("99", nposm))
    # segment -20 -> -2 is walk and starts outside: clip counts the part outside 3 yd (15 yd); seg 0 (point at 2 yd)
    chk("1 r1 points", r["r1_pts"] == 0, str(r["r1_pts"]))
    chk("1 r1 clip = part of the walk segment outside 3 yd", abs(r["r1_yd_clip"] - 17.0) < 0.05, "%.2f" % r["r1_yd_clip"])
    p = mk_route([(npc[0] - 20, npc[1], "run"), (npc[0] - 3.5, npc[1], "run"), (npc[0] - 2, npc[1], "walk"), (npc[0] - 0.5, npc[1], "walk stop")], "t1b.txt")
    tmp.append(p)
    r, d, _ = analyse_route(db, p, ("99", nposm))
    chk("1b clean route r1 0", r["r1_pts"] == 0 and r["r1_yd_clip"] < 0.6 and r["r1_yd_seg"] == 0, "%.2f" % r["r1_yd_clip"])
    # 2
    p = mk_route([(npc[0] - 6, npc[1], "run"), (npc[0] - 4, npc[1], "walk stop")], "t2.txt")
    tmp.append(p)
    r, d, _ = analyse_route(db, p, ("99", nposm))
    chk("2a 6->4 yd walk", r["r1_pts"] == 1 and abs(r["r1_yd_seg"] - 2) < 0.01 and abs(r["r1_yd_clip"] - 2) < 0.01)
    p = mk_route([(npc[0] - 6, npc[1], "run"), (npc[0] - 1, npc[1], "walk stop")], "t2b.txt")
    tmp.append(p)
    r, d, _ = analyse_route(db, p, ("99", nposm))
    chk("2b 6->1 yd walk", r["r1_pts"] == 0 and r["r1_yd_seg"] == 0 and abs(r["r1_yd_clip"] - 3) < 0.01, "%.2f" % r["r1_yd_clip"])
    # 3 transfer
    p = mk_route([(npc[0] - 1, npc[1], "walk"), (npc[0] - 6, npc[1], "walk"), (npc[0] - 20, npc[1], "run stop")], "route_99_back.txt")
    tmp.append(p)
    r, d, _ = analyse_route(db, p)
    chk("3 transfer counts all walk", r["kind"] == "transfer" and abs(r["r1_yd_clip"] - 5) < 0.01, "%s %.2f" % (r["kind"], r["r1_yd_clip"]))
    # 4 zigzag
    def zig(gap, s2=-1):
        a = math.radians(30)
        pts = [(0, 0, "run"), (10, 0, "run")]
        x, y = 10 + gap * math.cos(a), gap * math.sin(a)
        pts.append((x, y, "run"))
        b = a + s2 * a
        pts.append((x + 10 * math.cos(b), y + 10 * math.sin(b), "run stop"))
        return [(npc[0] + q[0], npc[1] + q[1], q[2]) for q in pts]
    for gap, e91, e70 in ((3.0, 1, 1), (4.0, 1, 0), (6.0, 0, 0)):
        p = mk_route(zig(gap), "t4_%d.txt" % gap)
        tmp.append(p)
        r, d, _ = analyse_route(db, p, ("99", nposm))
        chk("4 zigzag %.0f yd" % gap, r["r2_pairs_91"] == e91 and r["r2_pairs_70"] == e70, "%s %s" % (r["r2_pairs_91"], r["r2_pairs_70"]))
    p = mk_route(zig(2.0, s2=1), "t4_same.txt")
    tmp.append(p)
    r, d, _ = analyse_route(db, p, ("99", nposm))
    chk("4 same direction no pair", r["r2_pairs_91"] == 0, str(r["r2_pairs_91"]))
    # 5 wobble
    for off, want in ((0.2, 0), (0.4, 1)):
        pts = [(npc[0] + k * 2.0, npc[1] + (off if k % 2 else 0.0), "run") for k in range(10)]
        pts[-1] = (pts[-1][0], pts[-1][1], "run stop")
        p = mk_route(pts, "t5_%d.txt" % int(off * 10))
        tmp.append(p)
        r, d, _ = analyse_route(db, p, ("99", nposm))
        chk("5 wobble %.1f" % off, (r["bends"] > 0) == bool(want), str(r["bends"]))
    # 6 merge
    p = mk_route([(npc[0], npc[1], "run"), (npc[0] + 10, npc[1], "run"), (npc[0] + 10.3, npc[1] + 0.3, "run"),
                  (npc[0] + 20, npc[1], "run stop")], "t6.txt")
    tmp.append(p)
    r, d, _ = analyse_route(db, p, ("99", nposm))
    chk("6 close points merged", r["bends"] == 0, str(r["bends"]))
    # 7 Prepare corners
    def corner(deg, f1="run", f2="run", f0="run"):
        a = math.radians(deg)
        return [(npc[0], npc[1], "run"), (npc[0] + 10, npc[1], f0), (npc[0] + 10 + 10 * math.cos(a), npc[1] + 10 * math.sin(a), f2 + " stop")]
    for deg, f0, f2, want, nm in ((55, "run", "run", 1, "55 run"), (45, "run", "run", 0, "45 run"),
                                  (45, "run", "run narrow", 1, "45 narrow next"), (70, "walk", "walk", 0, "70 walk"),
                                  (80, "run jump", "run", 0, "80 jump")):
        p = mk_route(corner(deg, f0=f0, f2=f2), "t7_%s.txt" % nm.replace(" ", "_"))
        tmp.append(p)
        r, d, _ = analyse_route(db, p, ("99", nposm))
        chk("7 corner %s" % nm, r["r3_hard_vertices"] == want, str(r["r3_hard_vertices"]))
    p = mk_route([(npc[0], npc[1], "run"), (npc[0] + 10, npc[1], "run stop"), (npc[0] + 20, npc[1], "run stop")], "t7_stop.txt")
    tmp.append(p)
    r, d, _ = analyse_route(db, p, ("99", nposm))
    chk("7 stop mid", r["r3_stops_mid"] == 1, str(r["r3_stops_mid"]))
    # 8 unknown
    p = mk_route([(npc[0], npc[1], "run"), (npc[0] + 10, npc[1], "walk stop")], "lonely.txt")
    tmp.append(p)
    r, d, _ = analyse_route(db, p)
    chk("8 unknown npc", r["r1_state"] == "undecided(npc_unknown)", r["r1_state"])
    # SHOULD-10 tol=
    rt = parse_route(mk_route([(npc[0], npc[1], "run tol=1.2"), (npc[0] + 5, npc[1], "run stop")], "t10.txt"))
    tmp.append(os.path.join(out_dir, "_selftest", "t10.txt"))
    chk("10 tol= parsed", rt.pts[0]["tol"] == 1.2 and not rt.notes, str(rt.notes))
    # soft stop-turn: two 30 deg bends 1.5 yd apart -> 60 deg error within look-ahead 3 yd
    a1 = math.radians(35)
    pts = [(0, 0, "run"), (10, 0, "run"), (10 + 1.0 * math.cos(a1), 1.0 * math.sin(a1), "run")]
    a2 = math.radians(70)
    pts.append((pts[2][0] + 10 * math.cos(a2), pts[2][1] + 10 * math.sin(a2), "run stop"))
    p = mk_route([(npc[0] + q[0], npc[1] + q[1], q[2]) for q in pts], "t_soft.txt")
    tmp.append(p)
    r, d, _ = analyse_route(db, p, ("99", nposm))
    chk("SHOULD-5 soft stop-turn found", r["r3_hard_vertices"] == 0 and r["r3_soft_stopturns"] >= 1, "%s %s" % (r["r3_hard_vertices"], r["r3_soft_stopturns"]))
    for f in tmp:
        try:
            os.remove(f)
        except OSError:
            pass
    try:
        os.rmdir(os.path.join(out_dir, "_selftest"))
    except OSError:
        pass

    # synthetic walks
    def mkwalk(rows):
        w = Walk()
        w.name = "synthetic"
        w.num = 0
        w.rows = rows
        w.last_ms = rows[-1]["t"]
        w.end = 1e9
        w.start = w.end - w.last_ms / 1000.0
        return w

    def row(t, x, y, f=90.0, sp=9.1, keys="W", idx=1, cross=0.0, f1=0x20007, f2=0x04000, valid=True):
        r = dict(t=float(t), keys=keys, valid=valid, cyc=40.0)
        if valid:
            r.update(x=x / sx, y=y / sy, facing=f, speed=sp, f1=f1, f2=f2, idx=idx, cross=cross)
        return r

    def run_rows(t0, t1, x0, v=9.1, step=40, f=0.0, keys="W", y=0.0):
        out = []
        t = t0
        x = x0
        while t < t1:
            out.append(row(t, x, y, f=f, sp=v, keys=keys))
            t += step
            x += v * step / 1000.0
        return out, x

    def tgt_meta(kind="transfer", result="arrived", npos=None):
        m = Meta()
        m.kind = kind
        m.result = result
        m.npc_pos = npos
        m.npc = "99" if npos else None
        return m

    rr, x = run_rows(0, 5000, 0)
    S, E = analyse_walk(mkwalk(rr), tgt_meta(), [])
    chk("9 steady run", S["r3_n"] == 0 and S["r2_union"] == 0 and S["r1_walk_s"] == 0 and S["startup_s"] == 0)

    def with_stop(ms, keys="W", sp=0.0, face_turn=0.0, idx_up=False, cross=0.0, creep=False):
        a, x = run_rows(0, 2000, 0)
        if cross:
            a[-1]["cross"] = cross
        b = []
        t = 2000
        k = 0
        while t < 2000 + ms:
            f = 0.0 + face_turn * (t - 2000) / ms
            xx = x + (0.03 * k if creep else 0.0)
            spd = (2.5 if (creep and k % 4 == 0) else sp)
            b.append(row(t, xx, 0, f=f, sp=spd, keys=keys, idx=2 if (idx_up and t > 2000 + ms / 2) else 1))
            t += 40
            k += 1
        c, _ = run_rows(2000 + ms, 5000, x + (0.03 * k if creep else 0.0), f=face_turn)
        for q in c:
            q["idx"] = 2 if idx_up else 1
        return a + b + c

    S, E = analyse_walk(mkwalk(with_stop(200)), tgt_meta(), [])
    chk("10 stop 200 ms not counted", S["r3_n"] == 0, str(S["r3_n"]))
    S, E = analyse_walk(mkwalk(with_stop(400)), tgt_meta(), [])
    chk("10 stop 400 W still -> stall", S["r3_n"] == 1 and S["r3_stall"] > 0, "%s %s" % (S["r3_n"], [e for e in E if e[1] == "r3"]))
    S, E = analyse_walk(mkwalk(with_stop(400, keys="-", face_turn=40)), tgt_meta(), [])
    chk("10 turn in place -> turn", S["r3_turn"] > 0, str([e[4] for e in E if e[1] == "r3"]))
    S, E = analyse_walk(mkwalk(with_stop(400, idx_up=True)), tgt_meta(), [])
    chk("10 idx up -> vertex", S["r3_vertex"] > 0, str([e[4] for e in E if e[1] == "r3"]))
    S, E = analyse_walk(mkwalk(with_stop(400, cross=1.5)), tgt_meta(), [])
    chk("10 after cross 1.5 -> reaim", S["r3_reaim"] > 0, str([e[4] for e in E if e[1] == "r3"]))
    S, E = analyse_walk(mkwalk(with_stop(800, sp=9.1)), tgt_meta(), [])
    chk("MUST-1 running in place (speed 9.1, frozen) counted", S["r3_n"] == 1 and S["r3_runinplace"] > 0.6,
        str([(e[4], e[5]) for e in E if e[1] == "r3"]))
    S, E = analyse_walk(mkwalk(with_stop(1200, keys="W", creep=True)), tgt_meta(), [])
    chk("MUST-2 taps creeping counted as one stop", S["r3_n"] == 1 and S["r3_s"] > 1.0, str([(e[4], e[5]) for e in E if e[1] == "r3"]))
    # 11 keys
    def krows(spec, step=40, until=3000):
        out = []
        t = 0
        while t <= until:
            k = "W"
            for (ts, kk) in spec:
                if abs(t - ts) < step / 2:
                    k = kk
            out.append(row(t, 9.1 * t / 1000.0, 0, f=0.0, keys=k))
            t += step
        return out
    S, E = analyse_walk(mkwalk(krows([(1000, "W+L"), (1400, "W+R")])), tgt_meta(), [])
    chk("11 L then R 400 ms definite", S["r2_key_def"] == 1, str(S["r2_key_def"]))
    S, E = analyse_walk(mkwalk(krows([(1000, "W+L"), (1600, "W+R")])), tgt_meta(), [])
    chk("11 L then R 600 ms none", S["r2_key_def"] == 0 and S["r2_key_poss"] == 0)
    S, E = analyse_walk(mkwalk(krows([(1000, "W+L"), (1600, "W+R")], step=300)), tgt_meta(), [])
    chk("11 sparse rows possible", S["r2_key_def"] == 0 and S["r2_key_poss"] == 1, "%d %d" % (S["r2_key_def"], S["r2_key_poss"]))
    S, E = analyse_walk(mkwalk(krows([(1000, "W+L"), (1200, "W+L")])), tgt_meta(), [])
    chk("11 L then L none", S["r2_key_def"] == 0)
    # 12 facing
    rr = []
    for k in range(80):
        t = k * 40
        f = 90.0
        if 1000 <= t <= 1200:
            f = 90.0 - 10.0 * (t - 1000) / 200.0
        elif 1200 < t < 1500:
            f = 80.0
        elif 1500 <= t <= 1700:
            f = 80.0 + 10.0 * (t - 1500) / 200.0
        elif t > 1700:
            f = 90.0
        rr.append(row(t, 9.1 * t / 1000.0, 0, f=f, keys="W"))
    S, E = analyse_walk(mkwalk(rr), tgt_meta(), [])
    chk("12 facing reversal 300 ms definite, keys none", S["r2_face_def"] == 1 and S["r2_key_def"] == 0, "%d" % S["r2_face_def"])
    rr = [row(k * 40, 9.1 * k * 0.04, 0, f=(76.1 if k == 20 else 80.5)) for k in range(50)]
    S, E = analyse_walk(mkwalk(rr), tgt_meta(), [])
    chk("12 one-row bounce", S["facing_bounce"] == 1 and S["r2_face_def"] == 0)
    # 13 start-up and end
    a = [row(t, 0, 0, sp=0.0, keys="-") for t in range(0, 1000, 40)]
    b, x = run_rows(1000, 4000, 0)
    c = [row(t, x, 0, sp=0.0, keys="-") for t in range(4000, 4800, 40)]
    S, E = analyse_walk(mkwalk(a + b + c), tgt_meta(result="arrived"), [])
    chk("13 start-up 1.0 s, end 0.8 s, none within", abs(S["startup_s"] - 1.0) < 0.15 and abs(S["tail_s"] - 0.76) < 0.15 and S["r3_n"] == 0,
        "%.2f %.2f %d" % (S["startup_s"], S["tail_s"], S["r3_n"]))
    S, E = analyse_walk(mkwalk(a + b + c), tgt_meta(result="stall"), [])
    chk("13 stall end -> fail_end", S["fail_end_n"] == 1)
    S, E = analyse_walk(mkwalk(a + b + c), tgt_meta(result="water"), [])
    chk("13 water end exempt", S["fail_end_n"] == 0 and S["safety_s"] > 0.5)
    S, E = analyse_walk(mkwalk(a + b + c), tgt_meta(result="chatfocus"), [])
    chk("MUST-5 chatfocus end -> owner", S["fail_end_n"] == 0 and S["owner_s"] > 0.5)
    # 14 walk pace
    rr = [row(t, 5.0 * 0 + 2.5 * t / 1000.0, 5.0, sp=2.5) for t in range(0, 1040, 40)]
    S, E = analyse_walk(mkwalk(rr), tgt_meta(kind="target", npos=(0.0, 0.0)), [])
    chk("14 walk 5 yd from npc", abs(S["r1_walk_s"] - 1.0) < 0.05 and abs(S["r1_walk_yd"] - 2.5) < 0.1, "%.2f %.2f" % (S["r1_walk_s"], S["r1_walk_yd"]))
    rr = [row(t, 2.5 * t / 1000.0 - 1.0, 1.0, sp=2.5) for t in range(0, 1040, 40)]
    S, E = analyse_walk(mkwalk(rr), tgt_meta(kind="target", npos=(0.0, 0.0)), [])
    chk("14 walk within 2 yd", S["r1_walk_s"] == 0, "%.2f" % S["r1_walk_s"])
    S, E = analyse_walk(mkwalk(rr), tgt_meta(kind="transfer"), [])
    chk("14 walk on transfer counted", S["r1_walk_s"] > 0.9)
    rr = [row(t, 2.5 * t / 1000.0, 5.0, sp=2.5, keys="-") for t in range(0, 1040, 40)]
    S, E = analyse_walk(mkwalk(rr), tgt_meta(kind="transfer"), [])
    chk("SHOULD-4 walk pace without W counted", S["r1_walk_s"] > 0.9 and S["walk_nokey_s"] > 0.9)
    # 15 owner / air / portal
    rr = with_stop(600)
    for q in rr:
        if 2000 <= q["t"] < 2600:
            q["f2"] = 0x14000
    S, E = analyse_walk(mkwalk(rr), tgt_meta(), [])
    chk("15 FLAGS2 bit 16 -> owner exempt", S["r3_n"] == 0 and S["owner_s"] > 0.4)
    rr = with_stop(600)
    for q in rr:
        if 2000 <= q["t"] < 2600:
            q["f1"] = 0x20207
    S, E = analyse_walk(mkwalk(rr), tgt_meta(), [])
    chk("15 FALLING while standing -> counted as air_stuck (not an exemption of 43.3)", S["r3_n"] == 1 and S["r3_air_stuck"] > 0.4)
    a, x = run_rows(0, 2000, 0)
    b = [row(t, x + 9.7, 0, sp=0.0, keys="-") for t in range(2040, 3000, 40)]
    b[0]["facing"] = 169.0
    c, _ = run_rows(3000, 5000, x + 9.7)
    S, E = analyse_walk(mkwalk(a + b + c), tgt_meta(), [])
    chk("MUST-6 9.7 yd jump -> portal, no turn", S["jumps"] == 1 and S["r3_n"] == 0 and S["portal_s"] > 0.5 and S["r2_face_def"] == 0,
        "%d %d %.2f" % (S["jumps"], S["r3_n"], S["portal_s"]))
    # 16 hud gap
    rr = with_stop(600)
    for q in rr:
        if 2200 <= q["t"] < 2300:
            q["valid"] = False
    S, E = analyse_walk(mkwalk(rr), tgt_meta(), [])
    chk("16 hud gap flagged", any("hudgap" in e[6] for e in E if e[1] == "r3") and S["r3_n"] == 1)
    # SHOULD-3 at the npc
    a, x = run_rows(0, 2000, -18.2)
    b = [row(t, x, 0, sp=0.0, keys="-", f=0.0 + (t - 2000) / 20.0) for t in range(2000, 2900, 40)]
    c, _ = run_rows(2900, 3100, x, v=2.5)
    S, E = analyse_walk(mkwalk(a + b + c), tgt_meta(kind="target", npos=(0.0, 0.0)), [])
    chk("SHOULD-3 turn within talking range -> at_npc", S["r3_n"] == 0 and S["at_npc_s"] > 0.5, "%.2f %.2f" % (S["at_npc_s"], S["r3_s"]))

    # 17 group timeline with a fake launcher
    class FakeW(dict):
        pass
    base = 1.0e9
    sums = [dict(csv="walk2_1.csv", start_abs=base, end_abs=base + 5, move_s=4.0, r3_s=0.0, startup_s=0.5, tail_s=0.4,
                 exempt_s=0.0, end_pos=(50.0, 50.0), jumps=0),
            dict(csv="walk2_2.csv", start_abs=base + 15, end_abs=base + 20, move_s=4.5, r3_s=0.0, startup_s=0.0, tail_s=0.0,
                 exempt_s=0.0, end_pos=(50.0, 50.0), jumps=0)]
    evs = [Ev(base + 6, "look", "x", "look: pos=50.0,50.0", pos=(50.0, 50.0)),
           Ev(base + 9, "interact", "x", "npc 99: interact2 result=window", npc="99", result="window", path=None,
              stand=(50.0, 50.0), pos=(50.0, 50.0), launcher_npc=None),
           Ev(base + 12, "interact", "x", "npc 98: interact2 result=window", npc="98", result="window",
              path=[(50.0, 50.0), (50.3, 50.0)], stand=(50.3, 50.0), pos=(50.3, 50.0), launcher_npc=None)]
    db.npcs["99"] = (50.05, 50.0)
    db.npcs["98"] = (50.4, 50.0)
    cont = [dict(name="c", start=base, end=base + 21, npcs="99")]
    G, GE = timeline(db, cont, sums, {1: Meta(), 2: Meta()}, evs, [], TALK_RANGE)
    g = G[0]
    chk("17 look 1 s counted", abs(g["look"] - 1.0) < 0.01, "%.2f" % g["look"])
    chk("17 talk 3 s exempt", abs(g["talk"] - 3.0) < 0.01, "%.2f" % g["talk"])
    chk("17 interact2 that moved 5.3 yd -> unlogged", abs(g["unlogged"] - 3.0) < 0.01 and g["unlogged_move_yd"] > 5, "%.2f %.2f" % (g["unlogged"], g["unlogged_move_yd"]))
    chk("17 launch piece until next walk", abs(g["launch"] - 3.0) < 0.01 and abs(g["unaccounted"] - 1.0) < 0.01, "%.2f %.2f" % (g["launch"], g["unaccounted"]))

    # 18 csvs without two valid rows (walk2 that ended at once with toofar: one row; a file still empty;
    # rows all unreadable) are skipped and counted, not a KeyError on start_abs (seen 2026-11-27)
    dd = os.path.join(out_dir, "_selftest18")
    if not os.path.isdir(dd):
        os.makedirs(dd)
    hdr = "ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n"
    body = dict(one=hdr + "17,50.2624,45.5032,245.9,0.00,0x20407,0x04001,0,0.00,-,0\n",
                empty="",
                bad=hdr + "16,abc,45.2,218.3,0.00,0x20407,0x04011,0,0.00,-,0\n40,49.7,,218.3,0.00,zz,0x04011,0,0.00,-,0\n",
                good=hdr + "".join("%d,%.4f,50.0000,0.0,9.10,0x20007,0x04000,1,0.00,W,40\n" % (t, 50.0 + t / 1000.0 * 9.1 / sx)
                                   for t in range(0, 1000, 40)))
    t18 = 1.0e9 + 100000
    p18 = []
    for k, nm in enumerate(("one", "empty", "bad", "good")):
        p = os.path.join(dd, "walk2_%d.csv" % (900001 + k))
        with io.open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(body[nm])
        os.utime(p, (t18 + 10 * k, t18 + 10 * k))
        p18.append(p)
    try:
        res = run_walks(db, p18, t18 - 60, t18 + 60, TALK_RANGE)
        sk = res.get("skipped") or []
        chk("18 one-row / empty / all-invalid csvs skipped and counted", sorted(sk) == ["walk2_900001.csv", "walk2_900002.csv", "walk2_900003.csv"],
            str(sk))
        chk("18 the good csv still measured", len(res["sums"]) == 1 and res["sums"][0]["csv"] == "walk2_900004.csv"
            and "start_abs" in res["sums"][0], str([s["csv"] for s in res["sums"]]))
    except Exception as e:
        chk("18 run_walks with short csvs does not raise", False, repr(e))
    for p in p18:
        try:
            os.remove(p)
        except OSError:
            pass
    try:
        os.rmdir(dd)
    except OSError:
        pass

    # real walks of the night (hand-checked constants; skipped when the file is missing)
    def real(num):
        p = os.path.join(LOGS, "walk2_%d.csv" % num)
        return read_csv(p) if os.path.isfile(p) else None
    lo = dtm.datetime(2026, 11, 26, 23, 0).timestamp()
    hi = time.time()
    refs, events, rounds, lgroups, mage_lines = parse_logs(lo, hi)
    owner = owner_intervals(lo, hi)
    ow = [(a_, b_) for a_, b_, _ in owner]
    ws = dict((n_, real(n_)) for n_ in (2891, 2900, 2973, 2977, 2978, 2985))
    ws = dict((k, v) for k, v in ws.items() if v)
    metas = assign_meta(db, list(ws.values()), refs, mage_lines, events)
    if 2900 in ws:
        m = metas[2900]
        rt = parse_route(os.path.join(ROUTES, "route_11068_in.txt"))
        P = yd_pts(rt)
        hd = prepare_hard(rt, P)
        hp = [P[i] for i in range(len(P)) if hd[i]["hard"] and i < len(P) - 1]
        S, E = analyse_walk(ws[2900], m, ow, route_hard_pts=hp)
        r3 = [e for e in E if e[1] == "r3"]
        vt = [e for e in r3 if e[4] == "vertex"]
        chk("real 2900 origin route_in npc 11068", m.origin == "route_in" and m.npc == "11068", m.origin)
        chk("real 2900 start-up about 0.9 s", 0.8 <= S["startup_s"] <= 1.4, "%.2f" % S["startup_s"])
        chk("real 2900 one vertex pause about 0.8 s near 1856-2641 ms", len(vt) == 1 and 1700 <= vt[0][2] <= 2000 and 650 <= float(vt[0][5]) <= 1100,
            str([(e[4], e[2], e[5]) for e in r3]))
        chk("real 2900 all walk rows are rule-1 violations", S["r1_walk_s"] > 0 and abs(S["r1_walk_s"] - S["walk_s"]) < 0.05,
            "%.2f %.2f" % (S["r1_walk_s"], S["walk_s"]))
        chk("real 2900 bounce seen", S["facing_bounce"] >= 1, str(S["facing_bounce"]))
    if 2891 in ws:
        S, E = analyse_walk(ws[2891], metas[2891], ow)
        fe = [e for e in E if e[1] == "r3" and e[4] == "fail_end"]
        chk("real 2891 frozen at the end (speed 9.10, FALLING) -> fail_end >= 1.4 s", bool(fe) and float(fe[-1][5]) >= 1400, str([(e[4], e[2], e[5]) for e in E if e[1] == "r3"]))
    if 2978 in ws:
        S, E = analyse_walk(ws[2978], metas[2978], ow)
        chk("real 2978 mage route S matched", metas[2978].origin == "mage", metas[2978].origin)
        chk("real 2978 tap creeping inside start-up (>= 2.0 s; the critique saw 0-2578 ms)", S["startup_s"] >= 2.0, "%.2f" % S["startup_s"])
    if 2977 in ws:
        S, E = analyse_walk(ws[2977], metas[2977], ow)
        m = metas[2977]
        chk("real 2977 mage route A -> target 5498", m.origin == "mage" and m.npc == "5498" and m.portal_line, "%s %s" % (m.origin, m.npc))
        chk("real 2977 jump of 9.7 yd seen", S["jumps"] >= 1, str(S["jumps"]))
    if 2973 in ws:
        S, E = analyse_walk(ws[2973], metas[2973], ow)
        chk("real 2973 chatfocus during owner play -> no violation", S["r3_n"] == 0 and S["owner_s"] > 0, "%d %.2f" % (S["r3_n"], S["owner_s"]))
    if 2985 in ws:
        S, E = analyse_walk(ws[2985], metas[2985], ow)
        # the csv moves until 16965 ms and stands 0.18 s before it closes: the executor's stall word is not a
        # long stand in the log (the critique's reading); nothing over 0.3 s at the end
        chk("real 2985 stall: no long stand at the end of the csv", S["fail_end_n"] == 0, str([(e[4], e[2], e[5]) for e in E if e[1] == "r3"][-3:]))
    lines.append("")
    lines.append("selftest %s: %d checks, %d failed" % ("PASSED" if ok_all[0] else "FAILED", len([l for l in lines if l[:4] in ("PASS", "FAIL")]),
                                                    len([l for l in lines if l.startswith("FAIL")])))
    return lines


# ---------------------------------------------------------------- main

def parse_time(s):
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return dtm.datetime.strptime(s, f).timestamp()
        except ValueError:
            pass
    raise ValueError("bad time %r (use 'YYYY-MM-DD HH:MM[:SS]')" % s)


def default_since():
    best = None
    if os.path.isdir(LOGS):
        for fn in os.listdir(LOGS):
            if re.match(r"verify_v\w+_\d{4}_\d{6}\.txt$", fn):
                t = file_base_time(fn, os.path.getmtime(os.path.join(LOGS, fn)))
                if best is None or t > best:
                    best = t
    return best if best else time.time() - 3600


def baseline_table(routes, walks_res, db):
    tab = []
    if routes:
        ins = [r for r in routes["rows"] if re.search(r"/route_\d+_in\.txt$", r["file"])]
        for src in ("launcher", "cmangos", "npcs"):
            for meth, k in (("clip", 1), ("seg", 0)):
                nf = 0
                yd = 0.0
                for r in ins:
                    bs = r.get("by_src", {})
                    if src in bs:
                        v = bs[src][k]
                    elif "npcs" in bs and src == "launcher":
                        v = bs["npcs"][k]
                    else:
                        v = (r.get("by_src", {}).get(r.get("npc_src", ""), (0, 0)))[k]
                    if v > 0.005:
                        nf += 1
                    yd += v
                tab.append(("rule 1 routes", "60 of 61, 1849 yd", "%d in-routes, %s, NPC from %s (fallback primary)" % (len(ins), meth, src),
                            "%d of %d, %.0f yd" % (nf, len(ins), yd), "yes" if abs(yd - 1849) / 1849 <= 0.02 and nf == 60 else "no"))
        allw = sum(r.get("walk_yd") or 0 for r in ins)
        tab.append(("rule 1 routes", "60 of 61, 1849 yd", "all walk yards, NPC ignored", "%d of %d, %.0f yd" % (
            sum(1 for r in ins if (r.get("walk_yd") or 0) > 0), len(ins), allw), "yes" if abs(allw - 1849) / 1849 <= 0.02 else "no"))
        prim = sum(r.get("r1_yd_clip") or 0 for r in ins)
        tab.append(("rule 1 routes", "60 of 61, 1849 yd", "THIS TOOL: clip, primary source", "%d of %d, %.0f yd" % (
            sum(1 for r in ins if r.get("r1_state") == "fail"), len(ins), prim), "-"))
    if walks_res:
        b = baseline_variants(db, walks_res["walks"])
        tab.append(("walks", "184", "csv with mtime 23:08-02:05:30 / with >= 2 valid rows", "%d / %d" % (b["n_csv"], b["n_csv_valid2"]),
                    "yes" if 184 in (b["n_csv"], b["n_csv_valid2"]) else "no"))
        lo_ = dtm.datetime(2026, 11, 26, 23, 8).timestamp()
        hi_ = dtm.datetime(2026, 11, 27, 2, 5, 30).timestamp()
        ssw = [s for s in walks_res["sums"] if lo_ <= s["end_abs"] <= hi_]
        nn = sum(1 for s in ssw if s["origin"] not in ("other", "driver"))
        tab.append(("walks", "184", "same window, named by a launcher / round / go log or the mage tour", str(nn),
                    "yes" if nn == 184 else "no"))
        tab.append(("rule 2", "226", "key side change, last row -> first row < 500 ms", str(b["rev_lt500"]),
                    "yes" if abs(b["rev_lt500"] - 226) / 226.0 <= 0.02 else "no (%.1f %%)" % (100.0 * (b["rev_lt500"] - 226) / 226)))
        tab.append(("rule 2", "226", "every key side change (no time limit)", str(b["rev_all"]), "no" if abs(b["rev_all"] - 226) > 5 else "yes"))
        for nm, k in (("zero-speed runs > 0.3 s, all", "z_all"), ("zero-speed runs > 0.3 s, without first/last run", "z_mid"),
                      ("zero-speed runs, t(last zero row) - t(first) > 0.3 s", "z_rowdur")):
            nn, ss = b[k]
            okk = abs(nn - 543) / 543.0 <= 0.02 and abs(ss - 358) / 358.0 <= 0.02
            tab.append(("rule 3", "543, 358 s", nm, "%d, %.0f s" % (nn, ss), "yes" if okk else "no"))
        lo = dtm.datetime(2026, 11, 26, 23, 8).timestamp()
        hi = dtm.datetime(2026, 11, 27, 2, 5, 30).timestamp()
        ss = [s for s in walks_res["sums"] if lo <= s["end_abs"] <= hi]
        tab.append(("rule 2", "226", "THIS TOOL same window: union key+facing definite (key def / facing def)",
                    "%d (%d / %d)" % (sum(s.get("r2_union", 0) for s in ss), sum(s.get("r2_key_def", 0) for s in ss),
                                      sum(s.get("r2_face_def", 0) for s in ss)), "-"))
        tab.append(("rule 3", "543, 358 s", "THIS TOOL same window: within walks / + start-up and end > 0.3 s",
                    "%d, %.0f s / +%.0f s" % (sum(s.get("r3_n", 0) for s in ss), sum(s.get("r3_s", 0) for s in ss),
                                              sum(s.get("startup_s", 0) + s.get("tail_s", 0) for s in ss)), "-"))
    return tab


def main(argv):
    global RUN_V
    t_start = time.time()
    if len(argv) < 2 or argv[1] not in ("routes", "walks", "all", "selftest"):
        print(__doc__ if __doc__ else "usage: rules_check.py routes|walks|all|selftest ...")
        print("usage: python -B rules_check.py routes|walks|all|selftest [files] [--since T] [--until T] [--out DIR] [--tag NAME] [--talk-range YD] [--npc FILE=ID:X,Y]")
        return 0
    mode = argv[1]
    files = []
    opts = {"--out": os.path.join(HERE, "out"), "--tag": None, "--since": None, "--until": None,
            "--talk-range": str(TALK_RANGE), "--run-speed": str(RUN_V)}
    npc_over = {}
    i = 2
    while i < len(argv):
        a = argv[i]
        if a in opts and i + 1 < len(argv):
            opts[a] = argv[i + 1]
            i += 2
            continue
        if a == "--npc" and i + 1 < len(argv):
            m = re.match(r"(.+)=(\d+):([0-9.]+),([0-9.]+)$", argv[i + 1])
            if m:
                npc_over[os.path.normcase(os.path.abspath(m.group(1)))] = (m.group(2), (float(m.group(3)), float(m.group(4))))
            i += 2
            continue
        files.append(a)
        i += 1
    out = os.path.abspath(opts["--out"])
    if not os.path.normcase(out).startswith(os.path.normcase(HERE)):
        print("refused: --out must be under %s" % HERE)
        return 0
    if not os.path.isdir(out):
        os.makedirs(out)
    try:
        RUN_V = float(opts["--run-speed"])
        talk_range = float(opts["--talk-range"])
    except ValueError:
        print("bad --run-speed / --talk-range")
        return 0
    tag = opts["--tag"] or dtm.datetime.now().strftime("%y%m%d_%H%M")
    args_text = "python -B rules_check.py " + " ".join(argv[1:])
    if mode == "selftest":
        lines = selftest(out)
        lines.append("wall time %.2f s" % (time.time() - t_start))
        p = os.path.join(out, "selftest_output.txt")
        with io.open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
        print("\n".join(lines))
        print("written %s (%s)" % (p, "bytes ok" if byte_ok(p) else "BYTE CHECK FAILED"))
        return 0
    db = Db()
    written = []
    routes_res = walks_res = None
    if mode in ("routes", "all"):
        rf = [os.path.abspath(f) for f in files] if (files and mode == "routes") else default_route_files(db)
        rows, det = run_routes(db, rf, npc_over)
        rows_out = rows + [route_total(rows)]
        p1 = os.path.join(out, "routes_%s.tsv" % tag)
        p2 = os.path.join(out, "routes_%s_details.tsv" % tag)
        write_tsv(p1, ROUTE_COLS, rows_out)
        write_tsv(p2, ["file", "rule", "where", "value", "threshold", "detail"], det)
        written += [p1, p2]
        routes_res = dict(rows=rows, det=det)
    if mode in ("walks", "all"):
        since = parse_time(opts["--since"]) if opts["--since"] else default_since()
        until = parse_time(opts["--until"]) if opts["--until"] else time.time() + 60
        if files and mode == "walks":
            csvs = [os.path.abspath(f) for f in files]
        else:
            csvs = []
            for fn in os.listdir(LOGS):
                if re.match(r"walk2_\d+\.csv$", fn):
                    p = os.path.join(LOGS, fn)
                    mt = os.path.getmtime(p)
                    if since <= mt <= until:
                        csvs.append(p)
        walks_res = run_walks(db, csvs, since - 60, until, talk_range)
        S = walks_res["sums"]
        p1 = os.path.join(out, "walks_%s.tsv" % tag)
        p2 = os.path.join(out, "walks_%s_events.tsv" % tag)
        p3 = os.path.join(out, "groups_%s.tsv" % tag)
        p4 = os.path.join(out, "groups_%s_pieces.tsv" % tag)
        write_tsv(p1, WALK_COLS, S + [walk_total(S)])
        evrows = [dict(csv=e[0], rule=e[1], t0_ms="%.0f" % e[2], t1_ms="%.0f" % e[3], cls=e[4], value=e[5], detail=e[6])
                  for e in walks_res["events"]]
        write_tsv(p2, ["csv", "rule", "t0_ms", "t1_ms", "cls", "value", "detail"], evrows)
        G = walks_res["groups"]
        gt = dict(container="TOTAL")
        for c in GROUP_COLS[3:]:
            gt[c] = sum(g.get(c, 0) for g in G)
        write_tsv(p3, GROUP_COLS, G + [gt])
        write_tsv(p4, ["container", "cls", "from", "to", "s", "note"],
                  [dict(container=g[0], cls=g[1], **{"from": dtm.datetime.fromtimestamp(g[2]).strftime("%H:%M:%S"),
                                                     "to": dtm.datetime.fromtimestamp(g[3]).strftime("%H:%M:%S"), "s": g[4], "note": g[5]})
                   for g in walks_res["gap_events"]])
        written += [p1, p2, p3, p4]
    base = baseline_table(routes_res, walks_res, db)
    rp = os.path.join(out, "REPORT_%s.md" % tag)
    wall = time.time() - t_start
    report(rp, routes_res, walks_res, wall, written, args_text, base)
    written.append(rp)
    print("mode %s, wall %.2f s" % (mode, wall))
    for f in written:
        print("  %s %s" % (f, "ok" if byte_ok(f) else "BYTE CHECK FAILED"))
    return 0


if __name__ == "__main__":
    try:
        main(sys.argv)
    except Exception as e:     # a measuring tool: report and exit 0
        import traceback
        traceback.print_exc()
    sys.exit(0)
