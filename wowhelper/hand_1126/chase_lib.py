#!/usr/bin/env python3
# -*- coding: ascii -*-
"""chase_lib.py - (2026-11-27, chase part C1/C2) the decisions of chase.sh, kept out of bash so that they can be
tested in one process. Sends nothing to the game and starts no process.

chase.sh walks a walking NPC's way point loop AGAINST his direction in chunks (the plan of
wowhelper_dev/mesh3d/code/seekplan.py loop), every walk with navset:softwatch:<id>;navset:softkey:1 (executor
round 23: walk2 stops "softseen" the moment the NPC is the hud's soft target and presses the interact key
itself), no look rounds. This file decides which walk comes next and parses the executor's lines.

Commands (each prints ONE line; chase.sh reads its fields)
  questonly --table T --npc N
        QO class=<nothing|gives|handin|none> detail=<text up to the line end>   (none: not in the table / no table)
  init --plan DIR --run DIR --npc N --now EPOCH [--laps 2] [--replans 2] [--limit S] [--back 1]
       [--nogo FILE] [--avoid-pad YD] [--start X,Y]
        checks the plan (plan.env / plan.tsv / the route files, mode loop|line|area, no point inside a closed
        nogo.tsv shape (circle, field, avoid (+pad), wcircle, poly, wpoly)), writes DIR/chase_state.json and
        prints the first action
  next --run DIR --now EPOCH --ev <walk|replan|noexec> [--out FILE] [--ok 0|1] [--file F] [--why W]
        the result of the last action -> the next action
  gate --first X,Y [--maxyd 3] [--map 1453]   (stdin: the executor's output of "<prefix>;hud")
        GATE ok=1 pos=<x,y>  |  GATE ok=0 code=<4|7> why=<word> pos=<x,y|unknown>
  parse --npc N   (stdin: the executor's output of one walk) -> the parsed fields as one WALK line (for logs)
  (chase round 2) next --ev presshud --out FILE   (FILE: the executor's output of "<B>;hud" before a press retry)
  (chase round 2) next --ev press --out FILE      (FILE: the executor's output of "<P>;softwait:<id>:<s>")
  (chase round 2) leadin --file F --pos X,Y --out G
        LEADIN ok=1 file=G gap_yd=<n> to_idx=<i> | LEADIN ok=0 why=<near|far|nopoints> gap_yd=<n>   (for seek.sh)
  (chase round 2) segadd --log TSV --file F --hout "<h.sh route output>"
        appends one walked segment (file, result, the end position when not arrived, idx) to TSV (for seek.sh);
        prints SEG ok=1 res=<w> | SEG ok=0 why=<word>
  (chase round 2) backplan --log TSV --pos X,Y --start X,Y --out F
        BACK ok=1 file=F len_yd=<n> first_leg_yd=<n> max_leg_yd=<n> timeout=<s> start_z=<z|->
        | BACK ok=1 none=1 (already within 1 yd of the start) | BACK ok=0 why=<nosegs|gap|nopos> max_leg_yd=<n>
          start_z=<z|->   (gap: a leg of the reversed walked line is longer than LEADIN_MAX_YD: seek.sh then asks
          the walk grid for the way back instead)
  (walkers3) next --ev steps [--cap N]   chase.sh counted more steps than the cap: the end 'steps' (code 4) with
        the way back (first time), else the end at once
  (walkers3) state --run DIR
        CHASE_STATE ok=1 chunks=<n> laps=<n> steps_max=<n> phase=<p> pos=<x,y|-> result=<w> met=<0|1> | ok=0

Actions (one line "CHASE_ACT act=<walk|replan|press|softwait|end> ...")
  act=walk kind=<approach|chunk|reroute|back> file=<abs path> timeout=<s> first=<x,y> soft=<0|1> k=<n> lap=<n>
          gate=<yd> [leadin=<yd>]   (chase round 2: gate = the largest distance of the fresh hud position from
          the file's first point that chase.sh accepts before this walk; 1.5 for a lead-in file, else 3)
  act=replan n=<n> at=<x,y> zhere=<z|-> block=<x,y|-> to=<x,y,z> out=<abs path>
          chase.sh: meshnav.py block at block= (when CHASE_BLOCK is not 0 and block is not -), then
          chase_reroute.py --from-map at --z zhere --to to --out out; then next --ev replan --ok 0|1 --file out
          (chase round 2: n=b1 is the one grid route of the way back when the reversed walked line has a gap)
  act=press n=<n> gap=<s> k=<n> lap=<n>
          (chase round 2) chase.sh: sleep gap s, stop file / barwatch checks, one hud read (no key) into a file,
          then next --ev presshud --out <file>
  act=softwait n=<n> wait=<s> err_type=<n|-> range=<hex|-> soft=<id|-> target=<id|-> k=<n> lap=<n>
          (chase round 2) chase.sh: stop file / barwatch checks, then "<P>;softwait:<npc>:<wait>" (stands, holds no
          key, presses the interact key when the NPC is the soft target on two frames, at most 2 presses), output
          into a file, then next --ev press --out <file>
  act=end code=<n> why=<word> result=<window|silent|none> met=<0|1> back=<ok|failed|no|skipped> laps=<n>
          chunks=<n> presses=<n> retries=<n> press_s=<n> pos=<x,y|-> detail=<free text to the line end>

Codes (CHASE_END of chase.sh)
  0 reached (the soft press opened his window, or 'silent': he was the soft target and nothing came)
  1 met, not answered (softseen, the press said nowindow / wrongwindow, or no press line)
  2 no plan (plan_<word>), plan refused (keepaway), the character not at the plan's start (notstart)
  3 stop file (chase.sh)
  4 a walk ended with a safety / other word (walk_<word>), a press ended on a safety word (press_<word>), a
    chunk stalled after the allowed replans (stall), the executor did not run twice (noexec), the hud says
    falling / swimming / dead (flags), edit box focused (chatfocus), not on map 1453 (map), the character more
    than 3 yd from the walk's first point (offplan), softwatch not acknowledged (nosoftwatch)
  5 the walk back to the start did not arrive (notback_<word>); result= keeps what the chase got
  6 not met: all laps walked (laps_walked), the time limit (timelimit), the loop did not close (loop_open)
  7 quest-only NPC with nothing for this character (questonly, nothing sent) | no position (nopos)
  8 barwatch.exe would not stop (chase.sh) | 9 usage (chase.sh)
After codes 0, 1, 4 why=stall and 6 the character walks back (back=ok|failed); after the safety words it does
not (back=no); with --back 0 never (back=skipped).

Chase round 2 (2026-11-27, wowhelper_dev/chase2, written offline, NEVER RUN LIVE):
  - press retry: a softseen press that said nowindow with a key error (soft_err=1) while the NPC is still the
    soft or the hard target does not end the chase: the character stands and tries again (act=press: a hud read;
    act=softwait: the executor's softwait step) at most --press-tries times, no try that cannot end before
    t0 + --press-span s; tries are skipped (no key) while the hud's soft-target range bits say farther than
    CheckInteractDistance index 3 (about 10 yd). No movement key in any retry. Only the soft press is used (the
    hard-target key test of interact2 can turn the character and click labels: dropped, see NOTES_chase2.md).
    The hud read before every try stops the retries: character moved (> 1.5 yd: press_moved, code 4, no walk
    back: someone else moved it), edit box, flags, map, no hud (code 4, no walk back), in combat
    (press_combat) or another unit as the hard target (press_foreign_target): code 1 with the walk back.
  - lead-in: a chunk / reroute walk whose first point is 1.0 .. 4.5 yd from where the last walk ended gets a
    lead-in file that starts at that position (chase.sh then accepts the walk only when the fresh hud position
    is within 1.5 yd of it); farther than 4.5 yd: code 4 offplan with the walk back. A lap ends loop_open only
    when the next lap's first point is more than 4.5 yd away.
  - walk words offroute / toofar / timeout end with the walk back (offroute / timeout record the walked part);
    the way back never starts with a straight leg longer than 4.5 yd: a gap in the reversed walked line asks the
    walk grid once (act=replan n=b1 to the start point).
  - presses, retries and the standing seconds of the retries (press_s) in the end line.

walkers3 (2026-11-27, wowhelper_dev/walkers3, written offline, NEVER RUN LIVE):
  - the step cap of chase.sh comes from the plan (steps_cap; init stores it as steps_max in the state) instead of
    the fixed 120 that cut the town crier's 111-chunk loop in its second lap (07:58)
  - the 'steps' end walks back like a 'not met' end (a reversed walked line too long for one back walk: one grid
    route instead); 'state' gives chase.sh the chunks / laps / position for its own end paths

ASCII source, LF. Python 3.8+ (stdlib only).
"""
import argparse
import json
import math
import os
import re
import sys

SX, SY = 17.7, 11.8               # yd per map unit on map 1453 (the walker's scale line)
START_YD = 3.0                    # walk2 refuses a route whose first segments are farther (toofar)
DUP_YD = 0.3
JOIN_STEP_MIN_YD = 2.0            # no approach file and farther than this from chunk 1: a straight step first
JOIN_STEP_MAX_YD = 6.0            # ... but not farther than this (else notstart)
LIMIT_CAP = 720
BACK_TIMEOUT_CAP = 170
REROUTE_TIMEOUT_MIN = 30
V_RUN = 7.0
PRESS_REACHED = ("window", "silent")
PRESS_UNANSWERED = ("nowindow", "wrongwindow")
CLOSED_KINDS = ("circle", "field", "avoid", "wcircle", "poly", "wpoly")
CIRCLE_KINDS = ("circle", "field", "avoid", "wcircle")
STATE = "chase_state.json"
# (chase round 2)
LEADIN_MIN_YD = 1.0               # a walk whose first point is farther than this from the last position gets a lead-in
LEADIN_MAX_YD = 4.5               # ... at most this far (also: no straight first leg / gap of the way back above it)
LEADIN_GATE_YD = 1.5              # the fresh hud position must be this close to the lead-in's first point
MOVED_YD = 1.5                    # standing between two executor calls: moved farther = someone else moved it
PRESS_TRIES = 3                   # press retries after a softseen press that said nowindow with a key error
PRESS_SPAN_S = 15.0               # no try that is expected to end later than t0 + this (t0 = the softseen result)
PRESS_TRY_S = 5.0                 # expected length of one try (gap + hud executor call + softwait call)
PRESS_GAP_S = 1.0                 # chase.sh sleeps this long before the hud read of a try (spacing on purpose)
PRESS_WAIT_S = 2                  # softwait's own wait for the soft target (executor bound 1..180 s)
PRESS_SKIPS = 3                   # tries skipped (no key) while the soft range bits say "farther than ~10 yd"
WALK_BACK_WORDS = ("offroute", "toofar", "timeout")
COMBAT_BIT = 0x10                 # flags1 IN_COMBAT (WowHelperNav.cs NavF1Names)


# ------------------------------------------------------------------ small helpers

def yd(a, b):
    return math.hypot((a[0] - b[0]) * SX, (a[1] - b[1]) * SY)


def fxy(p):
    return "%.4f,%.4f" % (p[0], p[1])


def pxy(s):
    try:
        a, b = s.split(",")[:2]
        return (float(a), float(b))
    except (ValueError, AttributeError):
        return None


def field(line, key):
    """value of ' key=' in a line (first occurrence after the start), or None."""
    m = re.search(r"(?:^|\s)" + re.escape(key) + r"=(\S*)", line or "")
    return m.group(1) if m else None


def read_env(path):
    env = {}
    with open(path, encoding="utf-8") as f:
        for ln in f:
            ln = ln.rstrip("\r\n")
            if "=" in ln and not ln.startswith("#"):
                k, v = ln.split("=", 1)
                env[k.strip()] = v.strip()
    return env


def read_tsv(path):
    rows, head = [], None
    with open(path, encoding="utf-8-sig") as f:
        for ln in f.read().split("\n"):
            ln = ln.rstrip("\r")
            if not ln.strip() or ln.startswith("#"):
                continue
            c = ln.split("\t")
            if head is None:
                head = [h.strip() for h in c]
                continue
            c += [""] * (len(head) - len(c))
            rows.append(dict(zip(head, c)))
    return rows


# ------------------------------------------------------------------ route files

def read_route(path):
    """(header lines, points [(x, y, flags list)], z list or None). z from <path>.z.tsv column wz when its row
    count matches the points."""
    head, pts = [], []
    with open(path, encoding="utf-8") as f:
        for ln in f:
            s = ln.strip()
            if s.startswith("p "):
                a = s.split()
                pts.append((float(a[1]), float(a[2]), [x for x in a[3:]]))
            elif s and not s.startswith("#"):
                head.append(s)
    zs = None
    zp = path + ".z.tsv"
    if os.path.exists(zp):
        try:
            rows = read_tsv(zp)
            z = [float(r.get("wz", "nan")) for r in rows]
            if len(z) == len(pts):
                zs = z
        except (ValueError, OSError):
            zs = None
    return head, pts, zs


RULE1 = os.environ.get("RULE1_RUN", "1") != "0"     # (rule1_run 2026-11-27) see write_route


def write_route(path, head, pts, zs=None, comment=None):
    """pts [(x, y, flags)]: the first point gets just its pace word, 'stop' only on the last."""
    with open(path, "w", encoding="ascii", newline="\n") as f:
        if comment:
            f.write("# %s\n" % comment)
        for h in head:
            f.write(h + "\n")
        n = len(pts)
        for i, (x, y, fl) in enumerate(pts):
            fl = [w for w in fl if w != "stop"]
            # (rule1_run 2026-11-27) the owner's rule 1: only running (a chased NPC moves: no fixed 3 yd zone);
            # every walk word runs, the other words stay. Switch: environment RULE1_RUN=0.
            if RULE1:
                fl = ["run" if w == "walk" else w for w in fl]
            pace = "walk" if "walk" in fl else "run"
            if i == 0:
                fl = [pace]
            if not fl:
                fl = [pace]
            if i == n - 1:
                fl = fl + ["stop"]
            f.write("p %.4f %.4f %s\n" % (x, y, " ".join(fl)))
    if zs is not None and len(zs) == len(pts):
        with open(path + ".z.tsv", "w", encoding="ascii", newline="\n") as f:
            f.write("n\tmapx\tmapy\twx\twy\twz\n")
            for i, ((x, y, _), z) in enumerate(zip(pts, zs)):
                f.write("%d\t%.4f\t%.4f\t-\t-\t%s\n" % (i + 1, x, y, "-" if z is None else "%.2f" % z))


def route_len(pts):
    return sum(yd(pts[i][:2], pts[i + 1][:2]) for i in range(len(pts) - 1))


def nearest_idx(pts, pos, upto=None):
    """index of the point nearest to pos; with upto, only among points 0..upto."""
    n = len(pts) if upto is None else min(len(pts), max(1, upto + 1))
    best, bd = 0, None
    for i in range(n):
        d = yd(pts[i][:2], pos)
        if bd is None or d < bd:
            best, bd = i, d
    return best


def walked_part(pts, zs, upto_pos, target_idx=None):
    """The part of a route that was walked: all of it (upto_pos None) or points 0..i, i = the point nearest to
    upto_pos among those before the point the walk was heading to (target_idx), then upto_pos itself."""
    if upto_pos is None:
        return list(pts), (list(zs) if zs else None)
    lim = len(pts) - 1
    if target_idx is not None and 0 < target_idx < len(pts):
        lim = target_idx - 1            # only points already passed
    i = nearest_idx(pts, upto_pos, lim)
    nxt = pts[min(i + 1, len(pts) - 1)]
    part = list(pts[:i + 1]) + [(upto_pos[0], upto_pos[1], list(nxt[2]))]
    zp = None
    if zs:
        zp = list(zs[:i + 1]) + [zs[i]]
    return part, zp


def dedupe(pts, zs):
    out, oz = [], []
    for i, p in enumerate(pts):
        if out and yd(out[-1][:2], p[:2]) < DUP_YD:
            continue
        out.append(p)
        oz.append(zs[i] if zs else None)
    return out, (oz if zs else None)


def build_back(segs, pos, start, start_z=None):
    """segs: [(points, zs)] walked in this order (each the walked part). Returns (points, zs) of the way back:
    pos, then every segment reversed in reverse order, then start (when more than 0.5 yd from the last point)."""
    pts, zs = [(pos[0], pos[1], ["run"])], [None]
    havez = True
    for p, z in reversed(segs):
        rp = list(reversed(p))
        rz = list(reversed(z)) if z else [None] * len(rp)
        if not z:
            havez = False
        pts.extend(rp)
        zs.extend(rz)
    if start is not None and yd(pts[-1][:2], start) > 0.5:
        pts.append((start[0], start[1], ["run"]))
        zs.append(start_z)
    pts, zs = dedupe(pts, zs)
    # the first point is where the character stands: its z is the next point's
    if zs and zs[0] is None and len(zs) > 1:
        zs[0] = zs[1]
    return pts, (zs if havez else None)


# ------------------------------------------------------------------ keep-away

def read_nogo(path, avoid_pad):
    shapes = []
    if not path or not os.path.exists(path):
        return shapes
    for r in read_tsv(path):
        kind = (r.get("kind") or "").strip()
        if kind not in CLOSED_KINDS:
            continue
        try:
            nums = [float(t) for t in (r.get("coords") or "").split()]
        except ValueError:
            continue
        if kind in CIRCLE_KINDS and len(nums) == 3:
            shapes.append((kind, "circle", (nums[0], nums[1], nums[2] + (avoid_pad if kind == "avoid" else 0.0)),
                           r.get("reason", "")))
        elif kind in ("poly", "wpoly", "avoid") and len(nums) >= 6 and len(nums) % 2 == 0:
            shapes.append((kind, "poly", list(zip(nums[0::2], nums[1::2])), r.get("reason", "")))
    return shapes


def in_poly(x, y, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-300) + x1:
            inside = not inside
    return inside


def keepaway_hit(points, shapes):
    """first (kind, point, reason) of a point inside a shape, or None."""
    for (x, y) in points:
        for kind, form, g, reason in shapes:
            if form == "circle":
                if yd((x, y), (g[0], g[1])) <= g[2]:
                    return kind, (x, y), reason
            elif in_poly(x, y, g):
                return kind, (x, y), reason
    return None


# ------------------------------------------------------------------ executor lines

def parse_walk(text, npc):
    """The executor's output of one '<prefix>;navset:softwatch:<id>;navset:softkey:1;walk2:<file>:<s>' call."""
    out = {"res": None, "soft": None, "pos": None, "idx": None, "press": None, "press_npc": None,
           "press_src": None, "soft_lost": None, "presses": None, "softwatch_ack": False, "softkey_ack": False,
           "walk_line": "", "press_line": "", "soft_err": None, "press_target": None, "press_soft": None}
    for ln in (text or "").splitlines():
        s = ln.strip()
        if "navset result=ok" in s:
            sw = field(s, "SoftWatch")
            if sw is not None and str(npc) in sw.split(","):
                out["softwatch_ack"] = True
            if field(s, "SoftKey") == "1":
                out["softkey_ack"] = True
        i = s.find("walk2 result=")
        if i >= 0 and out["res"] is None:
            w = s[i:]
            out["walk_line"] = w
            out["res"] = field(w, "result")
            out["soft"] = field(w, "soft")
            out["pos"] = pxy(field(w, "pos") or "")
            ix = field(w, "idx") or ""
            if "/" in ix and ix.split("/")[0].isdigit():
                out["idx"] = int(ix.split("/")[0])
            continue
        i = s.find("interact2 result=")
        if i >= 0 and out["res"] is not None and field(s[i:], "src") == "soft_walk2":
            w = s[i:]
            out["press_line"] = w
            out["press"] = field(w, "result")
            out["press_npc"] = field(w, "npc")
            out["press_src"] = field(w, "src")
            out["soft_lost"] = field(w, "soft_lost")
            out["presses"] = field(w, "presses")
            out["soft_err"] = field(w, "soft_err")
            out["press_target"] = field(w, "target")
            out["press_soft"] = field(w, "soft")
            pp = pxy(field(w, "pos") or "")
            if pp:
                out["pos"] = pp
    return out


def parse_softwait(text):
    """(chase round 2) The executor's output of one '<prefix>;softwait:<id>:<s>' call: the softwait line and its
    interact2 line (src=soft_softwait)."""
    out = {"res": None, "pos": None, "press": None, "presses": 0, "soft_err": None, "soft_lost": None,
           "how": None, "target": None, "soft": None, "moved_yd": None, "line": "", "press_line": ""}
    for ln in (text or "").splitlines():
        s = ln.strip()
        i = s.find("softwait result=")
        if i >= 0 and out["res"] is None:
            w = s[i:]
            out["line"] = w
            out["res"] = field(w, "result")
            out["pos"] = pxy(field(w, "pos") or "")
            out["moved_yd"] = field(w, "moved_yd")
            continue
        i = s.find("interact2 result=")
        if i >= 0 and field(s[i:], "src") == "soft_softwait":
            w = s[i:]
            out["press_line"] = w
            out["press"] = field(w, "result")
            try:
                out["presses"] = int(field(w, "presses") or 0)
            except ValueError:
                out["presses"] = 0
            out["soft_err"] = field(w, "soft_err")
            out["soft_lost"] = field(w, "soft_lost")
            out["how"] = field(w, "how")
            out["target"] = field(w, "target")
            out["soft"] = field(w, "soft")
            pp = pxy(field(w, "pos") or "")
            if pp:
                out["pos"] = pp
    return out


def hud_detail(text):
    """(chase round 2) err_type and the range bits of the hud's detail lines (StepHud prints NavHudText after
    the 'hud result=ok' line): (err_type or None, range int or None)."""
    m = re.search(r"\berr_type=(\d+)", text or "")
    r = re.search(r"\brange=0x([0-9A-Fa-f]+)", text or "")
    try:
        rv = int(r.group(1), 16) if r else None
    except ValueError:
        rv = None
    return (m.group(1) if m else None), rv


def soft_range(rv):
    """(chase round 2) the soft-target part of the hud range bits (NavHud.lua: target bits 0-5, soft target
    bits 6-11 = CheckInteractDistance index 1..5 + a valid bit): (valid, index3) as booleans, or (False, None)."""
    if rv is None:
        return False, None
    part = (rv >> 6) & 0x3F
    if not (part & 0x20):
        return False, None
    return True, bool(part & 0x04)


def in_combat(f1):
    """(chase round 2) True when a full five-digit flags1 value has the IN_COMBAT bit; a cut value: False."""
    if not f1 or not f1.lower().startswith("0x") or len(f1) != 7:
        return False
    try:
        return (int(f1[2:], 16) & COMBAT_BIT) != 0
    except ValueError:
        return False


def parse_hud(text):
    """fields of the 'hud result=ok' line, or None."""
    for ln in (text or "").splitlines():
        i = ln.find("hud result=")
        if i < 0:
            continue
        w = ln[i:]
        if field(w, "result") != "ok":
            return {"ok": False, "reason": field(w, "reason") or "fail"}
        return {"ok": True, "map": field(w, "map"), "pos": pxy(field(w, "pos") or ""),
                "flags1": field(w, "flags1"), "focus": field(w, "focus"), "soft": field(w, "soft"),
                "target": field(w, "target")}
    return None


def flags_bad(f1):
    """True when a full five-digit flags1 value has a falling / swimming / dead bit (0x3a0); a missing or cut
    value is not judged here (same rule as hand_1126/pick_lib.sh)."""
    if not f1 or not f1.lower().startswith("0x"):
        return False
    h = f1[2:]
    if len(h) != 5:
        return False
    try:
        return (int(h, 16) & 0x3a0) != 0
    except ValueError:
        return False


def gate(text, first, maxyd=START_YD, want_map="1453"):
    """(ok, code, why, pos) of the hud read before a walk."""
    h = parse_hud(text)
    if h is None or not h.get("ok"):
        return False, 7, "nopos", None
    pos = h.get("pos")
    if pos is None:
        return False, 7, "nopos", None
    if want_map and h.get("map") != want_map:
        return False, 4, "map", pos
    foc = h.get("focus")
    if foc is None or foc != "-":
        return False, 4, "chatfocus", pos
    if flags_bad(h.get("flags1")):
        return False, 4, "flags", pos
    if first is not None and yd(pos, first) > maxyd:
        return False, 4, "offplan", pos
    return True, 0, "ok", pos


# ------------------------------------------------------------------ questonly

def questonly_saved():
    """The accounts' Questie save files in the game's folder (navhome.py); [] when nobody knows that folder."""
    import glob
    sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))     # the wowhelper folder
    import navhome
    game = navhome.client_dir()
    return sorted(glob.glob(os.path.join(glob.escape(game), "WTF", "Account", "*", "SavedVariables",
                                         "Questie.lua"))) if game else []


def questonly_lookup(table, npc):
    """(class, detail) of the npc in the questonly table; ('none', '') when the table has no row for him.
    (menu b10, review note: a missing table must not fail open) ('missing', why) when no table is named or the file
    does not exist, ('unreadable', why) when it cannot be read or has no npc_id / class column: chase.sh then ends
    without sending anything (code 2 qotable_missing) unless CHASE_QUESTONLY=0."""
    if not table or not os.path.exists(table):
        return "missing", "no questonly table at %s" % (table or "-")
    try:
        rows = read_tsv(table)
        with open(table, encoding="utf-8-sig") as f:
            head = [ln for ln in f.read().split("\n") if ln.strip() and not ln.startswith("#")][:1]
    except (OSError, UnicodeDecodeError) as e:
        return "unreadable", "the questonly table cannot be read: %s" % e
    cols = [c.strip() for c in head[0].rstrip("\r").split("\t")] if head else []
    if "npc_id" not in cols or "class" not in cols:
        return "unreadable", "the questonly table %s has no npc_id / class header" % table
    for r in rows:
        if r.get("npc_id", "").strip() == str(npc):
            return (r.get("class", "").strip() or "none"), r.get("detail", "").strip()
    return "none", ""


def questonly_stale(table, saved=None):
    """(menu b10) '1' when the table is older than the game's Questie save file (the quest log may have changed
    since it was built: rebuild it with questonly_build.py), '0' when not, 'unknown' when no single save file is
    found. Reads only the two modification times."""
    try:
        cands = [saved] if saved else questonly_saved()
        if len(cands) != 1 or not os.path.exists(cands[0]) or not os.path.exists(table):
            return "unknown"
        return "1" if os.path.getmtime(table) < os.path.getmtime(cands[0]) else "0"
    except (OSError, TypeError):
        return "unknown"


# ------------------------------------------------------------------ the plan

class PlanError(Exception):
    def __init__(self, why, detail=""):
        Exception.__init__(self, why)
        self.why = why
        self.detail = detail


def load_plan(pdir):
    envp, tsvp = os.path.join(pdir, "plan.env"), os.path.join(pdir, "plan.tsv")
    if not (os.path.exists(envp) and os.path.exists(tsvp)):
        raise PlanError("plan_missing", "no plan.env / plan.tsv in %s" % pdir)
    env = read_env(envp)
    rows = read_tsv(tsvp)
    mode = env.get("MODE", "")
    if mode not in ("loop", "line", "area"):
        raise PlanError("plan_bad", "unknown MODE %r" % mode)
    try:
        n = int(env.get("NCHUNK", ""))
    except ValueError:
        raise PlanError("plan_bad", "NCHUNK missing")
    if n < 1 or len(rows) != n:
        raise PlanError("plan_bad", "NCHUNK %d but %d rows" % (n, len(rows)))
    chunks = []
    for k, r in enumerate(rows, 1):
        if r.get("k", "").strip() != str(k):
            raise PlanError("plan_bad", "row %d has k=%s" % (k, r.get("k")))
        f, fr = os.path.join(pdir, r["file"]), os.path.join(pdir, r["rev_file"])
        for p in (f, fr):
            if not os.path.exists(p):
                raise PlanError("plan_bad", "missing %s" % os.path.basename(p))
        try:
            to = int(float(r.get("timeout_s", "30")))
        except ValueError:
            to = 30
        chunks.append({"k": k, "file": f, "rev": fr, "timeout": max(10, to)})
    appr = env.get("APPROACH", "-")
    approach = None
    if appr and appr != "-":
        ap = os.path.join(pdir, appr)
        if not os.path.exists(ap):
            raise PlanError("plan_bad", "missing %s" % appr)
        try:
            ato = int(float(env.get("APPROACH_TIMEOUT_S", "40")))
        except ValueError:
            ato = 40
        approach = {"file": ap, "timeout": max(15, ato)}
    try:
        start = (float(env["START_X"]), float(env["START_Y"]))
        join = (float(env["JOIN_X"]), float(env["JOIN_Y"]))
    except (KeyError, ValueError):
        raise PlanError("plan_bad", "START_X/Y or JOIN_X/Y missing")
    try:
        lim = int(float(env.get("LIMIT_S", "0")))
    except ValueError:
        lim = 0
    return {"mode": mode, "n": n, "chunks": chunks, "approach": approach, "start": start, "join": join,
            "limit": lim, "env": env}


def all_points(plan):
    pts = []
    files = [c["file"] for c in plan["chunks"]]
    if plan["approach"]:
        files.append(plan["approach"]["file"])
    for f in files:
        pts.extend((p[0], p[1]) for p in read_route(f)[1])
    return pts


# ------------------------------------------------------------------ the state machine

def first_point(path):
    pts = read_route(path)[1]
    return (pts[0][0], pts[0][1]) if pts else None


def new_state(plan, pdir, rdir, npc, now, laps, replans, limit, back, start=None):
    lim = limit if limit and limit > 0 else min(LIMIT_CAP, max(60, plan["limit"]) * max(1, laps))
    return {"npc": int(npc), "plan_dir": os.path.abspath(pdir), "run_dir": os.path.abspath(rdir),
            "mode": plan["mode"], "n": plan["n"], "laps_max": max(1, laps), "replans_max": max(0, replans),
            "replans": 0, "limit": int(min(LIMIT_CAP, lim)), "t0": float(now), "back": bool(back),
            "start": list(start or plan["start"]), "phase": "approach" if plan["approach"] else "chase",
            "lap": 1, "k": 1, "met": False, "result": "none", "chunks_done": 0,
            "segs_appr": [], "segs_lap": [], "cur": None, "pending": None, "back_n": 0, "walk_n": 0,
            "replan_n": 0, "last_pos": None, "log": [],
            # (chase round 2)
            "press": None, "presses": 0, "retries": 0, "press_s": 0.0, "leadin_n": 0, "back_replan": 0,
            "press_cfg": {"tries": PRESS_TRIES, "span": PRESS_SPAN_S, "wait": PRESS_WAIT_S, "gap": PRESS_GAP_S,
                          "try_s": PRESS_TRY_S, "skips": PRESS_SKIPS}}


def save_state(st):
    p = os.path.join(st["run_dir"], STATE)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="ascii", newline="\n") as f:
        json.dump(st, f, indent=1, sort_keys=True)
    os.replace(tmp, p)


def load_state(rdir):
    with open(os.path.join(rdir, STATE), encoding="ascii") as f:
        return json.load(f)


def chunk_of(st, plan, lap, k):
    """(file, timeout) of chunk k of a lap: loop / area = the plan's files in order every lap; line = forward in
    odd laps, the reversed files in reverse order in even laps (out and back)."""
    c = plan["chunks"][k - 1]
    if st["mode"] == "line" and lap % 2 == 0:
        c = plan["chunks"][st["n"] - k]
        return c["rev"], c["timeout"]
    return c["file"], c["timeout"]


def act_walk(st, kind, path, timeout, soft, gate_yd=START_YD, leadin=None):
    st["cur"] = {"kind": kind, "file": path, "timeout": int(timeout), "soft": bool(soft)}
    fp = first_point(path)
    st["walk_n"] += 1
    return ("CHASE_ACT act=walk kind=%s file=%s timeout=%d first=%s soft=%d k=%d lap=%d gate=%.1f%s"
            % (kind, path.replace("\\", "/"), int(timeout), fxy(fp) if fp else "-", 1 if soft else 0,
               st["k"], st["lap"], gate_yd, (" leadin=%.1f" % leadin) if leadin is not None else ""))


def act_end(st, code, why, back, detail=""):
    st["phase"] = "done"
    st["final"] = {"code": code, "why": why, "back": back}
    lp = st.get("last_pos")
    return ("CHASE_ACT act=end code=%d why=%s result=%s met=%d back=%s laps=%d chunks=%d presses=%d retries=%d "
            "press_s=%.0f pos=%s detail=%s"
            % (code, why, st["result"], 1 if st["met"] else 0, back, st["lap"], st["chunks_done"],
               st.get("presses", 0), st.get("retries", 0), st.get("press_s", 0.0),
               fxy(lp) if lp else "-", (detail or "-").replace("\n", " ")))


# ------------------------------------------------------------------ (chase round 2) lead-in

def leadin_points(pts, zs, pos):
    """[pos] + the route from the latest of its first four points that is at most min(LEADIN_MAX_YD, gap to the
    first point + 1 yd) from pos (a small corner cut instead of a V back to the first point; review note N2), so
    the walk starts where the character stands. Returns (points, zs, index joined)."""
    gap = yd(pos, pts[0][:2])
    lim = min(LEADIN_MAX_YD, gap + 1.0)
    j = 0
    for i in range(1, min(4, len(pts))):
        if yd(pos, pts[i][:2]) <= lim:
            j = i
    out = [(pos[0], pos[1], ["run"])] + list(pts[j:])
    oz = ([zs[j]] + list(zs[j:])) if zs else None
    out, oz = dedupe(out, oz)
    return out, oz, j


def walk_or_leadin(st, plan, kind, path, timeout, soft):
    """a chunk / reroute walk; when the last position is 1.0 .. 4.5 yd from the file's first point, a lead-in file
    from that position instead (gate 1.5 yd: chase.sh refuses it when the character moved since); farther: the
    end (code 4 offplan) with the walk back."""
    pos = st.get("last_pos")
    h, pts, zs = read_route(path)
    if pos is None or not pts:
        return act_walk(st, kind, path, timeout, soft)
    gap = yd(pos, pts[0][:2])
    if gap <= LEADIN_MIN_YD:
        return act_walk(st, kind, path, timeout, soft)
    if gap > LEADIN_MAX_YD:
        return finish(st, plan, 4, "offplan", "the character is %.1f yd from the first point of %s (more than %.1f yd): "
                      "no lead-in" % (gap, os.path.basename(path), LEADIN_MAX_YD))
    lp, lz, j = leadin_points(pts, zs, tuple(pos))
    st["leadin_n"] += 1
    lpath = os.path.join(st["run_dir"], "leadin_%02d.txt" % st["leadin_n"])
    write_route(lpath, h, lp, lz, "chase npc %d: lead-in %.1f yd from %s onto %s (point %d)"
                % (st["npc"], gap, fxy(pos), os.path.basename(path), j + 1))
    return act_walk(st, kind, lpath, int(timeout) + int(gap / V_RUN + 3), soft, LEADIN_GATE_YD, gap)


def soft_on(st):
    return not st["met"]


def next_chunk_action(st, plan, now):
    """the walk of chunk st.k of lap st.lap, or the end of the chase."""
    if now - st["t0"] >= st["limit"]:
        return finish(st, plan, 6, "timelimit", "time limit %ds reached before chunk %d of lap %d"
                      % (st["limit"], st["k"], st["lap"]))
    f, to = chunk_of(st, plan, st["lap"], st["k"])
    st["goal"] = goal_of(f)
    return walk_or_leadin(st, plan, "chunk", f, to, soft_on(st))


def goal_of(path):
    h, pts, zs = read_route(path)
    if not pts:
        return None
    return [pts[-1][0], pts[-1][1], zs[-1] if zs else None]


def finish(st, plan, code, why, detail="", allow_back=True, long_to_grid=False):
    """end of the chase part: walk back first when wanted and allowed, else the end action."""
    st["pending"] = {"code": code, "why": why, "detail": detail}
    if not allow_back:
        return act_end(st, code, why, "no", detail)
    if not st["back"]:
        return act_end(st, code, why, "skipped", detail)
    return start_back(st, plan, long_to_grid)


def seg_parts(st, key):
    out = []
    for s in st[key]:
        h, pts, zs = read_route(s["file"])
        up = pxy(s["upto"]) if s.get("upto") else None
        out.append(walked_part(pts, zs, up, s.get("idx")))
    return out


def start_back(st, plan, long_to_grid=False):
    pos = st["last_pos"]
    start = tuple(st["start"])
    segs = seg_parts(st, "segs_appr") + seg_parts(st, "segs_lap")
    p = st["pending"]
    if pos is None:
        return act_end(st, p["code"], p["why"], "failed", (p.get("detail") or "") + "; no position for the way back")
    if yd(pos, start) <= 1.0:
        return act_end(st, p["code"], p["why"], "ok", p.get("detail", ""))
    sz = None
    if plan["approach"]:
        az = read_route(plan["approach"]["file"])[2]
        sz = az[0] if az else None
    else:
        z1 = read_route(plan["chunks"][0]["file"])[2]
        sz = z1[0] if z1 else None
    pts, zs = build_back(segs, pos, start, sz)
    if len(pts) < 2:
        return act_end(st, p["code"], p["why"], "ok", p.get("detail", ""))
    # (chase round 2, review M3) never a straight leg longer than LEADIN_MAX_YD on the way back: one grid route
    mx = max(yd(pts[i][:2], pts[i + 1][:2]) for i in range(len(pts) - 1))
    if mx > LEADIN_MAX_YD:
        return back_replan(st, plan, pos, start, sz, mx, here_z(segs, pos))
    if long_to_grid and int(route_len(pts) / V_RUN * 1.6 + 20) > BACK_TIMEOUT_CAP:
        # (walkers3) the steps end: a reversed walked line too long for one back walk (its timeout would be cut at
        # BACK_TIMEOUT_CAP) is replaced by one walk-grid route to the start point
        return back_replan(st, plan, pos, start, sz, mx, here_z(segs, pos),
                           "the reversed walked line is %.0f yd long" % route_len(pts))
    st["back_n"] += 1
    path = os.path.join(st["run_dir"], "back_%02d.txt" % st["back_n"])
    head = read_route(plan["chunks"][0]["file"])[0]
    write_route(path, head, pts, zs, "chase npc %d: the way back to %s (walked segments reversed)" % (st["npc"], fxy(start)))
    st["phase"] = "back"
    st["goal"] = [start[0], start[1], zs[-1] if zs else None]
    to = min(BACK_TIMEOUT_CAP, int(route_len(pts) / V_RUN * 1.6 + 20))
    return act_walk(st, "back", path, to, soft_on(st))


HERE_Z_MAX_YD = 6.0


def here_z(segs, pos, max_yd=HERE_Z_MAX_YD):
    """(chase round 2, review note) the height of the start of a grid route from pos: the z of the point nearest
    to pos in the LAST walked segment that has heights, when that point is at most max_yd away; else None (the
    route is then asked without a height, as before)."""
    if pos is None:
        return None
    for p, z in reversed(segs or []):
        if not p or not z or len(z) != len(p):
            continue
        i = nearest_idx(p, pos)
        if z[i] is None or yd(p[i][:2], pos) > max_yd:
            return None
        return z[i]
    return None


def back_replan(st, plan, pos, start, sz, mx, zhere=None, what=None):
    """(chase round 2) the reversed walked line has a leg longer than LEADIN_MAX_YD: one walk-grid route from
    the position to the start point instead (act=replan n=b1); a second time: code 5 notback_gap. zhere (review
    note): the height of the nearest point of the last walked segment, so the route starts on that floor.
    (walkers3) what: the reason text when it is not the straight leg (the steps end's long line)."""
    p = st["pending"]
    if st.get("back_replan", 0) >= 1 or sz is None:
        return act_end(st, 5, "notback_gap", "failed", (p.get("detail") or "") +
                       "; %s (%s)" % (what or ("the way back has a %.1f yd straight leg" % mx),
                                      "no height for a grid route" if sz is None else "the grid route was used"))
    st["back_replan"] = st.get("back_replan", 0) + 1
    st["phase"] = "back"
    st["goal"] = [start[0], start[1], sz]
    st["cur"] = {"kind": "back", "file": "-", "timeout": 0, "soft": soft_on(st)}
    out = os.path.join(st["run_dir"], "back_route_%02d.txt" % st["back_replan"])
    st["replan_out"] = out
    gz = sz if sz is not None else 0.0
    return ("CHASE_ACT act=replan n=b%d at=%s zhere=%s block=- to=%.4f,%.4f,%.2f out=%s"
            % (st["back_replan"], fxy(pos), "-" if zhere is None else "%.2f" % zhere, start[0], start[1], gz,
               out.replace("\\", "/")))


def record_seg(st, key, w, arrived):
    st[key].append({"file": st["cur"]["file"], "upto": None if arrived else (fxy(w["pos"]) if w["pos"] else None),
                    "idx": None if arrived else w["idx"]})


def replan_action(st, plan, w):
    st["replans"] += 1
    st["replan_n"] += 1
    pos = w["pos"]
    h, pts, zs = read_route(st["cur"]["file"])
    zhere = None
    if zs and pos:
        zhere = zs[nearest_idx(pts, pos)]
    block = None
    ti = w["idx"]
    if pos and ti is not None and 0 <= ti < len(pts):
        t = pts[ti]
        d = yd(pos, t[:2])
        if d < 0.05 and ti > 0:
            t = pts[ti - 1]
            d = yd(pos, t[:2])
        if d >= 0.05:
            block = (pos[0] + (t[0] - pos[0]) / d * 1.0, pos[1] + (t[1] - pos[1]) / d * 1.0)
    g = st["goal"]
    out = os.path.join(st["run_dir"], "reroute_%02d.txt" % st["replan_n"])
    st["replan_out"] = out
    gz = g[2] if g[2] is not None else (zhere if zhere is not None else 0.0)
    return ("CHASE_ACT act=replan n=%d at=%s zhere=%s block=%s to=%.4f,%.4f,%.2f out=%s"
            % (st["replans"], fxy(pos), "-" if zhere is None else "%.2f" % zhere,
               fxy(block) if block else "-", g[0], g[1], gz, out.replace("\\", "/")))


def on_walk(st, plan, w, now):
    cur = st["cur"] or {}
    kind = cur.get("kind")
    if w["pos"]:
        st["last_pos"] = list(w["pos"])
    if w["res"] is None:
        return act_end(st, 4, "noexec", "no", "the walk printed no walk2 result line")
    if cur.get("soft") and not (w["softwatch_ack"] and w["softkey_ack"]):
        # every walk with softwatch must show the executor's acknowledgement (an older exe ignores the setting)
        return act_end(st, 4, "nosoftwatch", "no",
                       "no 'navset result=ok SoftWatch=%d' / 'SoftKey=1' line: wrong executor?" % st["npc"])
    res = w["res"]
    seg_key = "segs_appr" if kind == "approach" else ("segs_lap" if kind in ("chunk", "reroute") else None)
    if res == "arrived":
        if seg_key:
            record_seg(st, seg_key, w, True)
        if kind == "back":
            p = st["pending"]
            return act_end(st, p["code"], p["why"], "ok", p.get("detail", ""))
        if kind == "approach":
            st["phase"] = "chase"
            st["k"], st["lap"] = 1, 1
            return next_chunk_action(st, plan, now)
        # chunk or the reroute of a chunk arrived: the chunk is done
        st["chunks_done"] += 1
        st["k"] += 1
        if st["k"] > st["n"]:
            return lap_end(st, plan, now)
        return next_chunk_action(st, plan, now)
    if res == "softseen":
        if seg_key:
            record_seg(st, seg_key, w, False)
        sid = w["soft"]
        if sid is not None and sid != str(st["npc"]):
            return finish(st, plan, 4, "softother", "softseen for id %s, not %d" % (sid, st["npc"]), allow_back=False)
        pr = w["press"]
        if pr is not None:
            try:
                st["presses"] += int(w["presses"] or 0)
            except ValueError:
                pass
        if press_retry_wanted(st, w):
            # (chase round 2) a key error while he is still in front: stand and try again as he comes nearer
            return start_press(st, plan, w, now, kind == "back")
        if kind == "back":
            # met on the way back (softwatch stays on while nobody was met)
            if pr in PRESS_REACHED:
                st["met"], st["result"] = True, pr
                st["pending"] = {"code": 0, "why": "reached_on_back", "detail": "met on the way back: " + pr}
            elif pr in PRESS_UNANSWERED or pr is None:
                st["met"] = True
                st["pending"] = {"code": 1, "why": "press_%s" % (pr or "none"),
                                 "detail": "met on the way back, not answered"}
            else:
                return act_end(st, 4, "press_%s" % pr, "failed", "press on the way back ended on a safety word")
            return back_from_here(st, plan)
        st["met"] = True
        if pr in PRESS_REACHED:
            st["result"] = pr
            return finish(st, plan, 0, "reached", "soft target in chunk %d of lap %d: %s" % (st["k"], st["lap"], pr))
        if pr in PRESS_UNANSWERED or pr is None:
            return finish(st, plan, 1, "press_%s" % (pr or "none"),
                          "soft target seen in chunk %d of lap %d, the press said %s" % (st["k"], st["lap"], pr or "nothing"))
        return finish(st, plan, 4, "press_%s" % pr, "the press ended on a safety word", allow_back=False)
    if res == "stall":
        if seg_key:
            record_seg(st, seg_key, w, False)
        if st["replans"] < st["replans_max"] and w["pos"] is not None:
            return replan_action(st, plan, w)
        if kind == "back":
            p = st["pending"]
            return act_end(st, 5, "notback_stall", "failed", (p.get("detail") or "") + "; the way back stalled")
        return finish(st, plan, 4, "stall", "%s %d of lap %d stalled after %d replans" % (
            kind, st["k"], st["lap"], st["replans"]))
    # any other word: no further walk
    if kind == "back" and res == "blindgap":
        # (callers_x25, 2026-11-27) executor round 25 (no fresh frames, or its latch file): a safety stop (code 4),
        # not "notback" (code 5, after which the menu's round would plan a 3D way home)
        return act_end(st, 4, "walk_blindgap", "failed", "the way back ended with blindgap")
    if kind == "back":
        return act_end(st, 5, "notback_%s" % res, "failed", "the way back ended with %s" % res)
    if res in WALK_BACK_WORDS:
        # (chase round 2) off the route / refused at the start / out of time: the walked part is recorded
        # (offroute / timeout moved the character; toofar did not) and the character walks back
        if seg_key and res != "toofar" and w["pos"] is not None:
            record_seg(st, seg_key, w, False)
        return finish(st, plan, 4, "walk_%s" % res, "%s %d ended with %s" % (kind, st["k"], res))
    return finish(st, plan, 4, "walk_%s" % res, "%s %d ended with %s" % (kind, st["k"], res), allow_back=False)


# ------------------------------------------------------------------ (chase round 2) press retries

def press_retry_wanted(st, w):
    """a softseen press that said nowindow with a key error while the NPC is still the soft or the hard target,
    and no other unit is the hard target (round 20: the key then acts on that unit)"""
    cfg = st.get("press_cfg") or {}
    if int(cfg.get("tries", 0)) <= 0:
        return False
    if w.get("press") != "nowindow" or w.get("soft_err") != "1":
        return False
    me = str(st["npc"])
    tg = w.get("press_target")
    if tg not in (None, "", "0", "-", me):
        return False
    return w.get("press_soft") == me or tg == me


def start_press(st, plan, w, now, on_back):
    st["met"] = True
    st["press"] = {"t0": float(now), "tries": 0, "skips": 0, "on_back": bool(on_back), "last": "nowindow",
                   "k": st["k"], "lap": st["lap"], "notes": []}
    return act_press(st)


def act_press(st):
    p = st["press"]
    cfg = st["press_cfg"]
    return ("CHASE_ACT act=press n=%d gap=%.1f k=%d lap=%d"
            % (p["tries"] + 1, float(cfg.get("gap", PRESS_GAP_S)), st["k"], st["lap"]))


def press_can_try(st, now):
    p = st["press"]
    cfg = st["press_cfg"]
    return (p["tries"] < int(cfg.get("tries", PRESS_TRIES))
            and float(now) + float(cfg.get("try_s", PRESS_TRY_S)) <= p["t0"] + float(cfg.get("span", PRESS_SPAN_S)))


def press_done(st, plan, now, outcome, why, detail):
    """outcome: reached (window / silent in st.result) | unanswered (code 1, walk back) | safety (code 4, no walk
    back). On the way back the walk back goes on from here (as back_from_here after a meeting)."""
    p = st["press"]
    st["press_s"] = round(st.get("press_s", 0.0) + max(0.0, float(now) - p["t0"]), 1)
    where = "on the way back" if p["on_back"] else "in chunk %d of lap %d" % (p["k"], p["lap"])
    det = "%s %s (retries %d, skipped %d, standing %.0f s)" % (detail, where, p["tries"], p["skips"],
                                                                 float(now) - p["t0"])
    if p.get("notes"):
        det += "; " + " ".join(p["notes"][-3:])
    st["press"] = None
    if outcome == "safety":
        return act_end(st, 4, why, "no" if not p["on_back"] else "failed", det)
    if p["on_back"]:
        if outcome == "reached":
            st["pending"] = {"code": 0, "why": "reached_on_back", "detail": det}
        else:
            st["pending"] = {"code": 1, "why": why, "detail": det}
        return back_from_here(st, plan)
    if outcome == "reached":
        return finish(st, plan, 0, "reached", det)
    return finish(st, plan, 1, why, det)


def on_presshud(st, plan, text, now):
    """the hud read before a press try (no key was sent): stop, skip, or run softwait"""
    p = st["press"]
    if p is None:
        return act_end(st, 9, "usage", "no", "presshud without a press in progress")
    h = parse_hud(text)
    if h is None or not h.get("ok") or h.get("pos") is None:
        return press_done(st, plan, now, "safety", "press_hudlost", "no hud before press try %d" % (p["tries"] + 1))
    pos = h["pos"]
    lp = st.get("last_pos")
    if h.get("map") != "1453":
        return press_done(st, plan, now, "safety", "press_map", "map %s before a press try" % h.get("map"))
    if h.get("focus") != "-":
        return press_done(st, plan, now, "safety", "press_chatfocus", "an edit box has the focus")
    if flags_bad(h.get("flags1")):
        return press_done(st, plan, now, "safety", "press_flags", "flags1 %s say falling / swimming / dead" % h.get("flags1"))
    if lp is not None and yd(pos, lp) > MOVED_YD:
        # nothing held a key: someone else moved the character (the owner's input or a knock-back)
        return press_done(st, plan, now, "safety", "press_moved", "the character moved %.1f yd while standing"
                          % yd(pos, lp))
    st["last_pos"] = list(pos)
    et, rv = hud_detail(text)
    valid, idx3 = soft_range(rv)
    me = str(st["npc"])
    soft, tg = h.get("soft"), h.get("target")
    p["notes"].append("try%d:err_type=%s,range=%s,soft=%s,target=%s" % (
        p["tries"] + 1, et or "-", ("0x%03X" % rv) if rv is not None else "-", soft or "-", tg or "-"))
    if in_combat(h.get("flags1")):
        return press_done(st, plan, now, "unanswered", "press_combat", "in combat before a press try: no more tries")
    if tg not in (None, "", "0", me):
        return press_done(st, plan, now, "unanswered", "press_foreign_target",
                          "unit %s is the hard target: the interact key would act on it" % tg)
    if not press_can_try(st, now):
        return press_done(st, plan, now, "unanswered", "press_nowindow", "the press said nowindow (key error)")
    if soft == me and valid and idx3 is False and p["skips"] < int(st["press_cfg"].get("skips", PRESS_SKIPS)):
        # the soft range bits say farther than CheckInteractDistance index 3 (about 10 yd): no press now
        p["skips"] += 1
        return ("CHASE_ACT act=press n=%d gap=%.1f k=%d lap=%d skip=far"
                % (p["tries"] + 1, float(st["press_cfg"].get("gap", PRESS_GAP_S)), st["k"], st["lap"]))
    return ("CHASE_ACT act=softwait n=%d wait=%d err_type=%s range=%s soft=%s target=%s k=%d lap=%d"
            % (p["tries"] + 1, int(st["press_cfg"].get("wait", PRESS_WAIT_S)), et or "-",
               ("0x%03X" % rv) if rv is not None else "-", soft or "-", tg or "-", st["k"], st["lap"]))


def on_press(st, plan, text, now):
    """the output of one softwait try"""
    p = st["press"]
    if p is None:
        return act_end(st, 9, "usage", "no", "press without a press in progress")
    s = parse_softwait(text)
    p["tries"] += 1
    st["retries"] += 1
    st["presses"] += int(s["presses"] or 0)
    if s["pos"] is not None:
        st["last_pos"] = list(s["pos"])
    r = s["res"]
    if r is None:
        return press_done(st, plan, now, "safety", "noexec", "the softwait step printed no result")
    pr = s["press"] or r
    if r in PRESS_REACHED and pr in PRESS_REACHED:
        st["result"] = r
        return press_done(st, plan, now, "reached", "reached", "retry %d: %s (how=%s)" % (p["tries"], r, s["how"] or "-"))
    if r == "nowindow":
        if s["target"] not in (None, "", "0", "-", str(st["npc"])):
            return press_done(st, plan, now, "unanswered", "press_foreign_target",
                              "unit %s became the hard target" % s["target"])
        if press_can_try(st, now):
            return act_press(st)
        return press_done(st, plan, now, "unanswered", "press_nowindow",
                          "the press said nowindow (soft_err=%s soft_lost=%s)" % (s["soft_err"], s["soft_lost"]))
    if r == "wrongwindow":
        return press_done(st, plan, now, "unanswered", "press_wrongwindow", "another window opened")
    if r == "timeout":
        return press_done(st, plan, now, "unanswered", "press_lost", "he was not the soft target within the wait")
    if r == "combat":
        return press_done(st, plan, now, "unanswered", "press_combat", "softwait ended in combat")
    if r == "moved":
        return press_done(st, plan, now, "safety", "press_moved", "softwait: the character moved %s yd while standing"
                          % (s["moved_yd"] or "?"))
    return press_done(st, plan, now, "safety", "press_%s" % r, "softwait ended with %s" % r)


def back_from_here(st, plan):
    """the rest of the current back file from where the character stands (after a meeting on the way back)."""
    pos = st["last_pos"]
    h, pts, zs = read_route(st["cur"]["file"])
    start = tuple(st["start"])
    if pos is None:
        p = st["pending"]
        return act_end(st, p["code"], p["why"], "failed", "no position")
    if yd(pos, start) <= 1.0:
        p = st["pending"]
        return act_end(st, p["code"], p["why"], "ok", p.get("detail", ""))
    i = nearest_idx(pts, pos)
    rest = [(pos[0], pos[1], ["run"])] + list(pts[i + 1:] if yd(pts[i][:2], pos) < DUP_YD else pts[i:])
    rz = None
    if zs:
        rz = [zs[i]] + list(zs[i + 1:] if yd(pts[i][:2], pos) < DUP_YD else zs[i:])
    rest, rz = dedupe(rest, rz)
    if len(rest) < 2:
        p = st["pending"]
        return act_end(st, p["code"], p["why"], "ok", p.get("detail", ""))
    st["back_n"] += 1
    path = os.path.join(st["run_dir"], "back_%02d.txt" % st["back_n"])
    write_route(path, h, rest, rz, "chase npc %d: the rest of the way back" % st["npc"])
    to = min(BACK_TIMEOUT_CAP, int(route_len(rest) / V_RUN * 1.6 + 20))
    return act_walk(st, "back", path, to, soft_on(st))


def lap_end(st, plan, now):
    """all chunks of a lap walked without a meeting."""
    pos = st["last_pos"]
    first1 = first_point(chunk_of(st, plan, st["lap"] + 1, 1)[0])
    if st["lap"] >= st["laps_max"]:
        return finish(st, plan, 6, "laps_walked", "%d lap(s) walked, not met" % st["lap"])
    if pos is None or first1 is None or yd(pos, first1) > LEADIN_MAX_YD:      # (round 2) a lead-in closes <= 4.5 yd
        return finish(st, plan, 6, "loop_open", "lap %d ended %s yd from the next lap's first point" % (
            st["lap"], "?" if pos is None or first1 is None else "%.1f" % yd(pos, first1)))
    # the character is back at the join point: the walked lap is not needed for the way back
    st["segs_lap"] = []
    st["lap"] += 1
    st["k"] = 1
    return next_chunk_action(st, plan, now)


# ------------------------------------------------------------------ (walkers3) the step cap from the plan

STEPS_MARGIN_MIN = 10


def steps_cap(n, laps, replans, tries, skips=PRESS_SKIPS):
    """(walkers3, 2026-11-27) the most actions (CHASE_ACT lines, chase.sh's step count N) a chase of this plan can
    need; chase.sh's fixed cap of 120 cut the town crier's 111-chunk loop inside its second lap (07:58).
      1                        the approach / join step
      + n x laps               one walk per chunk and lap (a lead-in replaces its chunk's walk: no step of its own)
      + 2 x replans            each stall replan = the replan action + its walk (the budget is shared with the
                               way back)
      + 2 x (2 x tries + skips) press retries (a press action + a softwait action per try, plus the far skips), on
                               the way out and once more on the way back
      + 4                      the way back: the back walk, the grid route of a gap (replan b1 + its walk), the rest
                               of the way back after a meeting on it
      + 1                      the end action
      + max(10, n x laps / 10) margin"""
    n, laps = max(1, int(n)), max(1, int(laps))
    replans, tries, skips = max(0, int(replans)), max(0, int(tries)), max(0, int(skips))
    return (1 + n * laps + 2 * replans + 2 * (2 * tries + skips) + 4 + 1
            + max(STEPS_MARGIN_MIN, (n * laps) // 10))


def on_steps(st, plan, cap):
    """(walkers3) chase.sh counted more steps than the cap: the first time the chase ends 'steps' (code 4) and walks
    back like a 'not met' end (the reversed walked line when it fits one back walk, else one walk-grid route); a
    second time, or when the cap is hit on the way back, the end at once (no further walk)."""
    det = "more than %s steps (the plan's cap)" % cap
    if st.get("steps_hit") or st["phase"] == "back" or (st.get("press") or {}).get("on_back"):
        st["press"] = None
        return act_end(st, 4, "steps", "failed", det + "; the way back was cut")
    st["steps_hit"] = True
    st["press"] = None
    return finish(st, plan, 4, "steps", "%s in chunk %d of lap %d" % (det, st["k"], st["lap"]), long_to_grid=True)


def on_replan(st, plan, ok, path, why, now):
    if not ok or not path or not os.path.exists(path):
        if st["phase"] == "back":
            p = st["pending"]
            return act_end(st, 5, "notback_noreplan", "failed", "replan of the way back failed: %s" % (why or "-"))
        return finish(st, plan, 4, "stall", "replan %d failed: %s" % (st["replans"], why or "-"))
    kind = "back" if st["phase"] == "back" else ("reroute" if st["cur"]["kind"] != "approach" else "approach")
    pts = read_route(path)[1]
    to = max(REROUTE_TIMEOUT_MIN, min(BACK_TIMEOUT_CAP, int(route_len(pts) / 2.5 + 20)))
    if kind == "approach":
        return act_walk(st, "approach", path, to, soft_on(st))
    return act_walk(st, kind, path, to, soft_on(st))


# ------------------------------------------------------------------ CLI

def cmd_init(a):
    try:
        plan = load_plan(a.plan)
    except PlanError as e:
        print("CHASE_ACT act=end code=2 why=%s result=none met=0 back=no laps=0 chunks=0 detail=%s" % (e.why, e.detail))
        return 0
    shapes = read_nogo(a.nogo, a.avoid_pad)
    hit = keepaway_hit(all_points(plan), shapes)
    if hit:
        print("CHASE_ACT act=end code=2 why=keepaway result=none met=0 back=no laps=0 chunks=0 detail=plan point %s "
              "inside nogo %s (%s)" % (fxy(hit[1]), hit[0], hit[2][:80]))
        return 0
    os.makedirs(a.run, exist_ok=True)
    start = pxy(a.start) if a.start else None
    st = new_state(plan, a.plan, a.run, a.npc, a.now, a.laps, a.replans, a.limit, a.back, start)
    if a.press_tries is not None:
        st["press_cfg"]["tries"] = max(0, min(5, a.press_tries))
    if a.press_span is not None:
        st["press_cfg"]["span"] = max(0.0, min(30.0, a.press_span))
    if a.press_wait is not None:
        st["press_cfg"]["wait"] = max(1, min(5, a.press_wait))
    # (walkers3) the step cap of this plan (chase.sh reads it with 'state')
    st["steps_max"] = steps_cap(st["n"], st["laps_max"], st["replans_max"], st["press_cfg"]["tries"],
                                st["press_cfg"].get("skips", PRESS_SKIPS))
    if a.pos:
        pp = pxy(a.pos)
        st["last_pos"] = list(pp) if pp else None
    pos = tuple(st["last_pos"]) if st["last_pos"] else None
    f1 = first_point(plan["chunks"][0]["file"])
    if plan["approach"]:
        st["goal"] = goal_of(plan["approach"]["file"])
        line = act_walk(st, "approach", plan["approach"]["file"], plan["approach"]["timeout"], True)
    elif pos is not None and f1 is not None and yd(pos, f1) > JOIN_STEP_MIN_YD:
        # seekplan writes no approach when its route to the join point is under 3 yd, but the hud position can
        # be farther from chunk 1's first point than walk2 accepts (4982 on 2026-11-26: 3.6 yd): a straight step
        d = yd(pos, f1)
        if d > JOIN_STEP_MAX_YD:
            line = act_end(st, 2, "notstart", "no", "the character stands %.1f yd from the loop's first point %s and "
                           "the plan has no approach" % (d, fxy(f1)))
        else:
            h, pts1, zs1 = read_route(plan["chunks"][0]["file"])
            path = os.path.join(st["run_dir"], "join_step.txt")
            write_route(path, h, [(pos[0], pos[1], ["run"]), (f1[0], f1[1], ["run"])],
                        [zs1[0], zs1[0]] if zs1 else None, "chase npc %d: straight step onto the loop (%.1f yd)" % (st["npc"], d))
            st["phase"] = "approach"
            st["goal"] = goal_of(path)
            line = act_walk(st, "approach", path, 15, True)
    else:
        line = next_chunk_action(st, plan, a.now)
    save_state(st)
    print(line)
    return 0


def cmd_next(a):
    st = load_state(a.run)
    if st["phase"] == "done":
        f = st.get("final", {})
        print("CHASE_ACT act=end code=%s why=%s result=%s met=%d back=%s laps=%d chunks=%d presses=%d retries=%d "
              "press_s=%.0f detail=already ended"
              % (f.get("code", 9), f.get("why", "done"), st["result"], 1 if st["met"] else 0, f.get("back", "no"),
                 st["lap"], st["chunks_done"], st.get("presses", 0), st.get("retries", 0), st.get("press_s", 0.0)))
        return 0
    plan = load_plan(st["plan_dir"])
    if a.ev == "walk":
        text = ""
        if a.out and os.path.exists(a.out):
            with open(a.out, encoding="utf-8", errors="replace") as f:
                text = f.read()
        line = on_walk(st, plan, parse_walk(text, st["npc"]), a.now)
    elif a.ev == "replan":
        line = on_replan(st, plan, a.ok == 1, a.file, a.why, a.now)
    elif a.ev in ("presshud", "press"):
        text = ""
        if a.out and os.path.exists(a.out):
            with open(a.out, encoding="utf-8", errors="replace") as f:
                text = f.read()
        if a.ev == "presshud":
            line = on_presshud(st, plan, text, a.now)
        else:
            line = on_press(st, plan, text, a.now)
    elif a.ev == "noexec":
        line = act_end(st, 4, "noexec", "no", "the executor printed no result twice")
    elif a.ev == "steps":
        # (walkers3) chase.sh counted more steps than the cap (--cap: the number it used)
        line = on_steps(st, plan, a.cap if a.cap else st.get("steps_max", "?"))
    else:
        line = act_end(st, 9, "usage", "no", "unknown event %s" % a.ev)
    st["log"].append(line[:300])
    save_state(st)
    print(line)
    return 0


def cmd_state(a):
    """(walkers3) one line from the run's state, for chase.sh's end paths that do not come from an end action (stop
    file, barwatch, a failed hud gate, the step cap): CHASE_STATE ok=1 chunks=<n> laps=<n> steps_max=<n>
    phase=<p> pos=<x,y|-> result=<w> met=<0|1> | CHASE_STATE ok=0 (no state: init did not write one)."""
    try:
        st = load_state(a.run)
    except (OSError, IOError, ValueError):
        print("CHASE_STATE ok=0 chunks=0 laps=0 steps_max=0 phase=- pos=- result=none met=0")
        return 0
    lp = st.get("last_pos")
    print("CHASE_STATE ok=1 chunks=%d laps=%d steps_max=%d phase=%s pos=%s result=%s met=%d"
          % (st.get("chunks_done", 0), st.get("lap", 0), int(st.get("steps_max", 0) or 0), st.get("phase", "-"),
             fxy(lp) if lp else "-", st.get("result", "none"), 1 if st.get("met") else 0))
    return 0


def cmd_gate(a):
    text = sys.stdin.read()
    first = pxy(a.first) if a.first and a.first != "-" else None
    ok, code, why, pos = gate(text, first, a.maxyd, a.map)
    if ok:
        h = parse_hud(text) or {}
        f1 = (h.get("flags1") or "")
        ind = "-"
        if f1.lower().startswith("0x") and len(f1) == 7:
            try:
                ind = "1" if int(f1[2:], 16) & 0x400 else "0"
            except ValueError:
                ind = "-"
        print("GATE ok=1 pos=%s indoors=%s" % (fxy(pos), ind))
    else:
        print("GATE ok=0 code=%d why=%s pos=%s%s" % (code, why, fxy(pos) if pos else "unknown",
                                                   (" dist_yd=%.1f" % yd(pos, first)) if (pos and first) else ""))
    return 0


def cmd_parse(a):
    w = parse_walk(sys.stdin.read(), a.npc)
    print("WALK res=%s soft=%s pos=%s idx=%s press=%s press_npc=%s src=%s soft_lost=%s softwatch_ack=%d softkey_ack=%d"
          % (w["res"], w["soft"], fxy(w["pos"]) if w["pos"] else "-", w["idx"], w["press"], w["press_npc"],
             w["press_src"], w["soft_lost"], 1 if w["softwatch_ack"] else 0, 1 if w["softkey_ack"] else 0))
    return 0


def cmd_leadin(a):
    """(chase round 2, for seek.sh) a lead-in file from where the character stands onto a route file."""
    pos = pxy(a.pos or "")
    try:
        h, pts, zs = read_route(a.file)
    except (OSError, ValueError):
        pts = []
    if pos is None or not pts:
        print("LEADIN ok=0 why=nopoints gap_yd=-")
        return 0
    gap = yd(pos, pts[0][:2])
    if gap <= LEADIN_MIN_YD:
        print("LEADIN ok=0 why=near gap_yd=%.1f" % gap)
        return 0
    if gap > LEADIN_MAX_YD:
        print("LEADIN ok=0 why=far gap_yd=%.1f" % gap)
        return 0
    lp, lz, j = leadin_points(pts, zs, pos)
    write_route(a.out, h, lp, lz, "lead-in %.1f yd from %s onto %s (point %d)" % (gap, fxy(pos), os.path.basename(a.file), j + 1))
    print("LEADIN ok=1 file=%s gap_yd=%.1f to_idx=%d" % (a.out.replace("\\", "/"), gap, j + 1))
    return 0


SEG_HEAD = ["file", "res", "upto", "idx"]


def cmd_segadd(a):
    """(chase round 2, for seek.sh) one walked segment from h.sh route's output line."""
    res = field(a.hout, "result")
    pos = pxy(field(a.hout, "pos") or "")
    ix = field(a.hout, "idx") or ""
    idx = int(ix.split("/")[0]) if ("/" in ix and ix.split("/")[0].isdigit()) else None
    if res is None:
        print("SEG ok=0 why=noresult")
        return 0
    if res == "toofar":
        print("SEG ok=0 why=notmoved res=toofar")
        return 0
    if res != "arrived" and pos is None:
        print("SEG ok=0 why=nopos res=%s" % res)
        return 0
    if not os.path.exists(a.file):
        print("SEG ok=0 why=nofile res=%s" % res)
        return 0
    new = not os.path.exists(a.log)
    with open(a.log, "a", encoding="ascii", newline="\n") as f:
        if new:
            f.write("\t".join(SEG_HEAD) + "\n")
        f.write("%s\t%s\t%s\t%s\n" % (os.path.abspath(a.file).replace("\\", "/"), res,
                                      "" if res == "arrived" else fxy(pos), "" if (res == "arrived" or idx is None) else idx))
    print("SEG ok=1 res=%s" % res)
    return 0


# (chase round 2 fix, review should-fix) the lap cut-out (shortcut_loops) is gone: it jumped straight between two
# walked points that were near each other without asking the walk grid, so a way back could cut through a thin
# wall, a fence or a building corner. The way back is now the walked line reversed, point for point; a way back
# that is too long (> BACK_TIMEOUT_CAP s) falls to seek.sh's one grid route (why=long), as a gap does.


def cmd_backplan(a):
    """(chase round 2, for seek.sh) the way back to the start along the walked segments (reversed, nothing cut).
    Every BACK line carries here_z= (the z of the nearest point of the last walked segment within 6 yd, '-' when
    none) for seek.sh's grid route of the way back (review note: a grid route asked without a height may start on
    the wrong floor)."""
    pos, start = pxy(a.pos or ""), pxy(a.start or "")
    if pos is None or start is None:
        print("BACK ok=0 why=nopos max_leg_yd=- start_z=- here_z=-")
        return 0
    rows = read_tsv(a.log) if os.path.exists(a.log) else []
    segs, head, sz = [], None, None
    for r in rows:
        f = r.get("file", "")
        if not f or not os.path.exists(f):
            continue
        h, pts, zs = read_route(f)
        if not pts:
            continue
        if head is None:
            head = h
            sz = zs[0] if zs else None
        up = pxy(r.get("upto", "")) if r.get("upto") else None
        try:
            ix = int(r.get("idx")) if r.get("idx") else None
        except ValueError:
            ix = None
        segs.append(walked_part(pts, zs, up, ix))
    szt = "-" if sz is None else "%.2f" % sz
    hz = here_z(segs, pos)
    hzt = "-" if hz is None else "%.2f" % hz
    if yd(pos, start) <= 1.0:
        print("BACK ok=1 none=1 start_z=%s here_z=%s" % (szt, hzt))
        return 0
    if not segs:
        print("BACK ok=0 why=nosegs max_leg_yd=- start_z=%s here_z=%s" % (szt, hzt))
        return 0
    pts, zs = build_back(segs, pos, start, sz)
    if len(pts) < 2:
        print("BACK ok=1 none=1 start_z=%s here_z=%s" % (szt, hzt))
        return 0
    legs = [yd(pts[i][:2], pts[i + 1][:2]) for i in range(len(pts) - 1)]
    L = sum(legs)
    to = int(L / V_RUN * 1.6 + 20)
    if max(legs) > LEADIN_MAX_YD:
        print("BACK ok=0 why=gap max_leg_yd=%.1f first_leg_yd=%.1f start_z=%s here_z=%s"
              % (max(legs), legs[0], szt, hzt))
        return 0
    if to > BACK_TIMEOUT_CAP:
        print("BACK ok=0 why=long len_yd=%.1f max_leg_yd=%.1f start_z=%s here_z=%s" % (L, max(legs), szt, hzt))
        return 0
    write_route(a.out, head or ["map 1453", "scale 17.7 11.8"], pts, zs,
                "the way back to %s (walked segments reversed)" % fxy(start))
    print("BACK ok=1 file=%s len_yd=%.1f first_leg_yd=%.1f max_leg_yd=%.1f timeout=%d start_z=%s here_z=%s"
          % (a.out.replace("\\", "/"), L, legs[0], max(legs), to, szt, hzt))
    return 0


def cmd_questonly(a):
    cl, det = questonly_lookup(a.table, a.npc)
    st = questonly_stale(a.table, a.saved) if cl not in ("missing", "unreadable") else "unknown"
    print("QO class=%s stale=%s detail=%s" % (cl, st, det.replace("\n", " ") or "-"))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="chase.sh decisions (no game input)")
    sub = ap.add_subparsers(dest="cmd")
    q = sub.add_parser("questonly")
    q.add_argument("--table", required=True)
    q.add_argument("--npc", type=int, required=True)
    q.add_argument("--saved", help="(menu b10) the Questie save file for the stale check (default: the only "
                                   "account Questie.lua under the game's WTF folder)")
    i = sub.add_parser("init")
    i.add_argument("--plan", required=True)
    i.add_argument("--run", required=True)
    i.add_argument("--npc", type=int, required=True)
    i.add_argument("--now", type=float, required=True)
    i.add_argument("--laps", type=int, default=2)
    i.add_argument("--replans", type=int, default=2)
    i.add_argument("--limit", type=int, default=0)
    i.add_argument("--back", type=int, default=1)
    i.add_argument("--nogo")
    i.add_argument("--avoid-pad", type=float, default=7.0)
    i.add_argument("--start")
    i.add_argument("--pos", help="where the character stands (x,y)")
    i.add_argument("--press-tries", type=int, help="(round 2) press retries, 0 = off (default %d)" % PRESS_TRIES)
    i.add_argument("--press-span", type=float, help="(round 2) s from the softseen within which a try must end "
                                                    "(default %.0f)" % PRESS_SPAN_S)
    i.add_argument("--press-wait", type=int, help="(round 2) softwait's wait in s (default %d)" % PRESS_WAIT_S)
    li = sub.add_parser("leadin")
    li.add_argument("--file", required=True)
    li.add_argument("--pos", required=True)
    li.add_argument("--out", required=True)
    sg = sub.add_parser("segadd")
    sg.add_argument("--log", required=True)
    sg.add_argument("--file", required=True)
    sg.add_argument("--hout", required=True)
    bp = sub.add_parser("backplan")
    bp.add_argument("--log", required=True)
    bp.add_argument("--pos", required=True)
    bp.add_argument("--start", required=True)
    bp.add_argument("--out", required=True)
    n = sub.add_parser("next")
    n.add_argument("--run", required=True)
    n.add_argument("--now", type=float, required=True)
    n.add_argument("--ev", required=True)
    n.add_argument("--out")
    n.add_argument("--ok", type=int, default=0)
    n.add_argument("--file")
    n.add_argument("--why")
    n.add_argument("--cap", type=int, default=0, help="(walkers3) with --ev steps: the cap chase.sh used")
    sa = sub.add_parser("state")
    sa.add_argument("--run", required=True)
    g = sub.add_parser("gate")
    g.add_argument("--first")
    g.add_argument("--maxyd", type=float, default=START_YD)
    g.add_argument("--map", default="1453")
    p = sub.add_parser("parse")
    p.add_argument("--npc", type=int, required=True)
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    except Exception:  # noqa
        pass
    if a.cmd == "questonly":
        return cmd_questonly(a)
    if a.cmd == "init":
        return cmd_init(a)
    if a.cmd == "next":
        return cmd_next(a)
    if a.cmd == "gate":
        return cmd_gate(a)
    if a.cmd == "state":
        return cmd_state(a)
    if a.cmd == "parse":
        return cmd_parse(a)
    if a.cmd == "leadin":
        return cmd_leadin(a)
    if a.cmd == "segadd":
        return cmd_segadd(a)
    if a.cmd == "backplan":
        return cmd_backplan(a)
    ap.print_help()
    return 9


if __name__ == "__main__":
    sys.exit(main())
