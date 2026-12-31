"""clickpick_core.py - (clickpick2, 2026-11-27, written offline, NEVER RUN LIVE in this form) the decisions of the click
pick: make an NPC whose name label the label reader cannot identify (a label of two Chinese characters, an imp hidden
behind the character) the HARD target by left clicks on where its body can be, then talk to it on the hard target.
Round 1 = talk3 (installed 2026-11-27 05:20, fix1 05:30). Round 2 = this file (wowhelper_dev/clickpick2/, plan
PLAN_clickpick2.md, critique CRITIQUE_clickpick2.md, notes NOTES_clickpick2.md).

What the first live picks showed (2026-11-27, logs/nav2/clickpick_1733_1127_053216.*, clickpick_4959_1127_053946.*):
  - a LEFT click on an NPC that has something to say opens its window (c3: target=1435 npc=1435 flags2 WIN_QUEST);
    on an NPC with nothing to say it only selects (4959 c1: target=4959 npc=0). A window is a normal event now: the
    wanted NPC's window = reached (closed by interact2's own close), another NPC's window is closed by the executor
    (interact2 with the WANTED id: NavWin0Handle -> NavCloseByStrip, clicks on the close button only, strip-checked)
    and the pick goes on with its next point; that NPC is never clicked again
  - the imp Zggi 1733 was hidden behind the own character at face = bearing; the old points 90 / 160 px under a
    two-line label hit the own robe and the floor: points are now FIXED PIXEL offsets under the label, never inside
    the own-body box SELF, and the first phase turns the neighbour (Zardeth 1435) behind the own body
  - a click on the floor does not move the character (c2), a click on the own body leaves target=0 (c1)

Executor facts it rests on (WowHelper.cs / WowHelperNav.cs, read 2026-11-27):
  blclick:<fx>:<fy>  WM_MOUSEMOVE, 150 ms, WM_LBUTTONDOWN, 70 ms, WM_LBUTTONUP, 80 ms at (fx*W, fy*H)
  hud line           pos heading speed flags1 flags2 hash target npc soft itype ... time_ms ... focus=
  FLAGS1             POS_VALID 0, FACING_VALID 1, WORLD_VALID 2, IN_COMBAT 4, DEAD 5, GHOST 6, SWIMMING 7,
                     SUBMERGED 8, FALLING 9, MOUNTED 11, ON_TAXI 12, FLYING 13, MOVING 14, FULL_CONTROL 17
  FLAGS2             NPC_EXISTS 3, WIN_* 5..13 (mask 0x3FE0), KEYBOARD_FOCUS 16, CHAT_EDIT 17
  interact2 faced    interact2:<id>:<x>:<y>:close:0:0:<face> with face = the current heading: no turn, no label click
                     (the !faced gate), no step (NavIaDecide gets dist 1e9 and maxSteps 0: never a step length).
                     Its FIRST frame goes through the life gate: during IN_COMBAT it ends result=combat before the
                     window handling (critique M1); then NavWin0Handle: a window of another NPC (or npc 0) is closed
                     by NavCloseByStrip (win0_closed=1|0; live example in driver_exec.log: npc 5518 closed 5519's
                     window, win0_close_how=click); the wanted NPC's own window -> how=open, then the final close
                     (NavCloseByStrip: closed=1|0, close_tries=n). With navset:iacloseesc:0 no ESC is sent by any
                     interact2 of the pick (round 3 changes nothing there); a wrong window INSIDE the call is closed
                     by the old unverified CloseNpcWindow (critique S1), so every interact2 of the pick is followed by
                     a fresh read-only hud.
Round 3 (wowhelper_dev/clickpick3/, NOTES_clickpick3.md; 2026-11-27): the pick itself MAY now send ONE Escape
  ("key:ESC:60") before a click, only to clear a hard target that is another unit (clear_decision: the hud is clean by
  judge(), no window, no edit box, the target bit set and the target neither 0 nor the wanted NPC). Live 07:36 the
  own pet was the hard target and the click on the imp opened Zardeth's window; 07:42 with no hard target the same
  click picked the imp (one sample each). A shot taken right after the Escape is checked for the game menu
  (game_menu_shown, the executor's GameMenuShown rule); an open game menu stops the pick.
                     A window with npc=0 in the first read is usually still filling in: the executor itself waits
                     400 ms (WowHelperNav.cs 4093; critique M3).
Round 4 (wowhelper_dev/clickpick4/, NOTES_clickpick4.md; 2026-11-27 night): the bottom interface (unit frame, bars)
  no longer refuses the whole phase: the click band ends above it (ui_split / ui_cut, UI_BOTTOM_Y / UI_CUT_MARGIN).
Round 4b (wowhelper_dev/clickpick4b/NOTES_clickpick4b.md): while a cut is active the blind ladder points are not made
  (candidates: info ladder_cut); a phase with no label point left then ends why=ui_cut_nolabel (clickpick.py).
Everything here is pure (no executor, no keys): clickpick.py does the file I/O, clickpick_lib.sh the executor calls.
Only HASH is read from a file: the character's number in data/nav/config.json (navhome.py).
"""
import math
import os
import re
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))     # the wowhelper folder
import navhome  # noqa: E402

W0, H0 = 2364, 1330
SIZE_TOL = 0.015
try:
    HASH = int(navhome.char_number())
except navhome.NotSet:
    HASH = "not set"         # never equal to the number of a hud: judge() and safety() refuse every one (code 4)
MAP = 1453
SX_R, SY_R = 17.7, 11.8      # route-file frame (rules_check, walk2)
MAX_YD = 4.5
CAP_CLICKS = 8
PER_PHASE = 4
PER_LABEL = {"default": 2, "small": 3}
TURN_GAP_S = 0.6
REF_YD = 0.3
REF_DEG = 3.0
FOCAL = 1182.0
CX0 = 1182.0
# camera distance behind the character, two measured zooms (guess, pinhole): 21.5 yd = the far camera of 05:32 / 05:39
# (own body 77-113 px high), 6 yd = the close camera of 11-26 (own body 365 px high). One camera is not known before a
# run, so the wanted NPC's column is a BAND between the two predictions (critique S6), widened by BAND_TOL.
CAM_FAR = 21.5
CAM_NEAR = 6.0
CAM_BACK = CAM_FAR
BAND_TOL = 40.0
OTHER_TOL = 30.0             # a label this near a known other NPC's band is that NPC's when it is nearer than ours
SIDE_MIN = 30.0              # side phase: the label must be at least this far from the centre column, on our side
CENTRE_MAX = 25.0            # centre phase: the label must be within this of the centre column
CENTRE_OFF = 15.0            # |offset| below this = a centre phase
# phases (critique / plan 2.1)
NEIGH_YD = 6.0
NEIGH_DEG = 70.0
SIDE_A = (30.0, 50.0)        # neighbour case: phase A turns the neighbour behind the own body, clamp(|d_o|, 30, 50)
SIDE_C = 35.0
# windows and combat (plan 2.4 / 2.5, critique M1 / M3)
WIN_NPC0_MS = 400
MAX_OTHER_WINDOWS = 2        # a third other window is closed and ends the pick (code 1 too_many_windows)
COMBAT_WAITS = 2
ESC_MAX = 3                  # round 3: Escape presses that clear another unit as hard target, per pick
F2_TARGET = 0x1              # TARGET_EXISTS
# the game menu (WowHelper.cs GameMenuShown / RedShare, reference frame 2370 x 1333): two red bands
REF_W, REF_H = 2370, 1333
MENU_BANDS = ((1075, 1295, 446, 466), (1075, 1295, 880, 900))
MENU_SHARE = 0.5
# flags
F1_NEED = {0x1: "pos", 0x2: "facing", 0x4: "world"}
F1_BAD = {0x20: "dead", 0x40: "ghost", 0x80: "swimming", 0x100: "submerged", 0x200: "falling", 0x800: "mounted",
          0x1000: "taxi", 0x2000: "flying", 0x4000: "moving"}
F1_COMBAT = 0x10
F1_CONTROL = 0x20000
F2_NPC = 0x8
F2_WIN = 0x3FE0
F2_FOCUS = 0x10000 | 0x20000
# labels
LBL_SEARCH = (700, 200, 1700, 1000)
LBL_MIN_N, LBL_W, LBL_H = 25, (10, 420), (5, 60)
LBL_BOTTOM = (380, 940)
MERGE_DX, MERGE_DY = 7, 5
JOIN_GAP_X, JOIN_GAP_Y = 16, 5
LINE_GAP = 2                 # rows without green between two text lines (the executor's NavLowLineH rule)
# the own character: no point inside (plan 2.3). Measured: 1165-1203 x 657-770 (05:32), 1170-1196 x 659-736 (05:39);
# the close camera of 11-26 (1130-1240 x 640-1005) sticks out by up to 18 px a side (a click there = target 0, budget)
SELF = (CX0 - 40, 652, CX0 + 40, 1075)
# click offsets under the label bottom, in pixels (plan 2.2; critique S5 for the small class)
OFFS = {
    # +31.5 proven 05:39 (Jorgen, far camera), +36 proven 11-26 17:06 (close camera); the head starts ~10 px under
    "default": [(0, 32), (0, 55), (0, 18)],
    # guess: a small body fills the first 12-50 px under its label; the pale figure at 05:32 was ~30 px right of the
    # name-line centre (critique S5), so both sides are tried, each kept only outside SELF
    "small": [(0, 18), (0, 32), (30, 28), (-30, 28), (0, 50), (30, 45), (-30, 45), (30, 12), (-30, 12)],
}
LADDER = {"default": (640, 690), "small": (690, 730)}
# service NPCs: their click can open a frame the close button does not close (Polestar advances single-option gossip,
# critique M4): never clicked; any angle within NEIGH_YD
SERVICE_ROLES = ("innkeeper", "flightmaster", "banker", "auctioneer", "battlemaster", "tabard", "petitioner",
                 "stablemaster", "transmogrifier", "barber", "guildmaster")
# interface frames (talk3 critique M2, unchanged)
FRAME_MARGIN = 40
FRAME_MIN_RUN = 150
FRAME_EDGE = 45
FRAME_FLAT = 10.0
# clickpick4 (2026-11-27 night, wowhelper_dev/clickpick4/NOTES_clickpick4.md): the owner's interface now shows the own
# unit frame (portrait, name, health / mana bars) at the bottom centre, 1112..1278 x 985..1044 on the 20:08 shot, inside
# the old frame zone; the whole phase was refused although the NPC's body stood 380 px higher. Now:
#   - an edge at or below UI_BOTTOM_Y belongs to the BOTTOM interface (bars, unit frames, icons above the action bar):
#     the click band ends UI_CUT_MARGIN px above the topmost such edge, over the whole band width; a point at or below
#     that row is dropped (why below_ui), the other points of the phase stay
#   - an edge above UI_BOTTOM_Y (a panel over the world in front of the character: a popup, the game menu) still
#     refuses the whole phase (why ui_frame), as in round 2: the detector sees one flat edge, not which side the panel
#     lies on, so no point near it can be proven free
# UI_BOTTOM_Y: the lowest proven click point of rounds 2 / 3 is y 785 (07:36 phase 2), the lowest point the label rule
# can give is 940 + 55; 860 keeps every proven point clear of the cut and still catches the 985 edge of tonight.
# UI_CUT_MARGIN: measured on the 20:08 shot, the interface pieces the edge detector does not see (no flat 150 px edge:
# the buff icon rows from y 913, the pet icon 1288..1330 x 922..965, the resting "zz" 960..980, the portrait ring
# 1040..1120 x 975..1060) start at most 72 px above the detected edge 985; + 8 px for the detector's row step (an edge
# is the row pair y / y+2) and the click's own pixel.
UI_BOTTOM_Y = 860
UI_CUT_MARGIN = 80


# ---------------------------------------------------------------- small helpers
def yd_r(a, b):
    return math.hypot((a[0] - b[0]) * SX_R, (a[1] - b[1]) * SY_R)


def bearing(a, b):
    """heading from map point a to b: 0 = east, 90 = south (the executor's convention; route frame)"""
    return math.degrees(math.atan2((b[1] - a[1]) * SY_R, (b[0] - a[0]) * SX_R)) % 360.0


def angdiff(a, b):
    d = (a - b) % 360.0
    return min(d, 360.0 - d)


def signed(a):
    """-180..180"""
    a = math.fmod(a, 360.0)
    if a <= -180.0:
        a += 360.0
    elif a > 180.0:
        a -= 360.0
    return a


def norm360(a):
    a = math.fmod(a, 360.0)
    return a + 360.0 if a < 0 else a


def fnum(s):
    try:
        v = float(str(s).strip())
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) != float("inf") else None


RX_KV = re.compile(r"(?:^|\s)([A-Za-z_0-9]+)=(\S*)")


def kv(line):
    out = {}
    for m in RX_KV.finditer(line or ""):
        if m.group(1) not in out:
            out[m.group(1)] = m.group(2)
    return out


def safe(s):
    """a progress line: never 'npc <digits>:' (navmenu parse_hand_output), never 'pos=' / ' at <x,y>' (last_pos),
    never 'interact2 result=' (written press=)"""
    s = re.sub(r"\bnpc (\d)", r"npc_\1", s)
    s = s.replace("pos=", "xy=").replace("interact2 result=", "press=")
    return re.sub(r" at (-?\d)", r" near \1", s)


# ---------------------------------------------------------------- hud
def parse_hud_line(ln):
    d = kv(ln)
    h = dict(raw=ln)
    p = (d.get("pos") or "").split(",")
    try:
        h["pos"] = (float(p[0]), float(p[1]))
    except (ValueError, IndexError):
        h["pos"] = None
    h["heading"] = fnum(d.get("heading"))
    h["speed"] = fnum(d.get("speed"))
    for k in ("flags1", "flags2"):
        v = d.get(k, "")
        h[k] = int(v[2:], 16) if re.match(r"^0x[0-9A-Fa-f]{5}$", v) else None
    for k in ("hash", "target", "npc", "soft", "itype", "map", "time_ms"):
        v = d.get(k, "")
        h[k] = int(v) if v.isdigit() else None
    h["focus"] = d.get("focus")
    return h


def parse_huds(text):
    """every 'hud result=ok' line of one executor output, in order. time_ms is on an indented line after the hud
    line (StepHud); it is attached to the hud line before it."""
    out = []
    for ln in (text or "").splitlines():
        i = ln.find("hud result=ok")
        if i >= 0:
            out.append(parse_hud_line(ln[i:]))
            continue
        if out and out[-1].get("time_ms") is None:
            m = re.search(r"\btime_ms=(\d+)", ln)
            if m and ln.startswith(" "):
                out[-1]["time_ms"] = int(m.group(1))
    return out


def any_window(h):
    return bool((h.get("flags2") or 0) & (F2_WIN | F2_NPC)) or bool(h.get("itype")) or bool(h.get("npc"))


def combat(h):
    return bool(h and (h.get("flags1") or 0) & F1_COMBAT)


def judge(h, npc_xy, ref=None, max_yd=MAX_YD):
    """None = a click may go out on this hud, else (code, why). 4 safety (the owner or the game is acting), 1 plain
    refusal. combat and window are code 1 / 4 words the lib handles itself (combat wait; window dispatch)."""
    if h is None:
        return 1, "nohud"
    if h.get("hash") != HASH:
        return 4, "hash_%s" % h.get("hash")
    f1, f2 = h.get("flags1"), h.get("flags2")
    if f1 is None or f2 is None:
        return 1, "noflags"
    for bit, nm in sorted(F1_NEED.items()):
        if not f1 & bit:
            return 1, "invalid_" + nm
    for bit, nm in sorted(F1_BAD.items()):
        if f1 & bit:
            return 4, "flags_" + nm
    if f1 & F1_COMBAT:
        return 1, "combat"
    if not f1 & F1_CONTROL:
        return 4, "no_control"
    if f2 & F2_FOCUS or h.get("focus") != "-":
        return 4, "editbox"
    if any_window(h):
        return 4, "window"
    if h.get("speed") is None or h["speed"] > 0.05:
        return 4, "moving"
    if h.get("map") != MAP:
        return 1, "map_%s" % h.get("map")
    if h.get("pos") is None or h.get("heading") is None:
        return 1, "nopos"
    d = yd_r(h["pos"], npc_xy)
    if d > max_yd:
        return 1, "far_%.1f" % d
    if ref is not None:
        if yd_r(h["pos"], ref[0]) > REF_YD:
            return 4, "moved"
        if angdiff(h["heading"], ref[1]) > REF_DEG:
            return 4, "turned"
    return None


def safety(h, ref=None):
    """the code-4 tests only (combat, window, distance and map are judged elsewhere): None or the why word"""
    if h is None:
        return "nohud"
    if h.get("hash") != HASH:
        return "hash_%s" % h.get("hash")
    f1, f2 = h.get("flags1"), h.get("flags2")
    if f1 is None or f2 is None:
        return "noflags"
    for bit, nm in sorted(F1_BAD.items()):
        if f1 & bit:
            return "flags_" + nm
    if not f1 & F1_CONTROL:
        return "no_control"
    if f2 & F2_FOCUS or h.get("focus") != "-":
        return "editbox"
    if h.get("speed") is None or h["speed"] > 0.05:
        return "moving"
    if ref is not None and h.get("pos") is not None and h.get("heading") is not None:
        if yd_r(h["pos"], ref[0]) > REF_YD:
            return "moved"
        if angdiff(h["heading"], ref[1]) > REF_DEG:
            return "turned"
    return None


def fresh_state(h, ref=None):
    """the state of one fresh read-only hud after a close / a talk / before a code-1 return (critique S1):
    (state, why). state: clean | window | combat | stop | nohud"""
    if h is None:
        return "nohud", "nohud"
    s = safety(h, ref)
    if s is not None:
        return "stop", s
    if any_window(h):
        return "window", "win_npc_%s" % (h.get("npc") or 0)
    if combat(h):
        return "combat", "combat"
    return "clean", "ok"


def clear_decision(h, nid, npc_xy, ref=None, max_yd=MAX_YD):
    """round 3 (C1): ('esc', why) when ONE Escape may clear the hard target before a click, else ('none', why).
    'esc' only when judge() passes on this hud (life / control flags, no combat, no edit box, no window, standing, not
    moved / turned against ref, near the NPC) AND the hard target is another unit: the TARGET_EXISTS bit is set and
    target is neither 0 nor nid. Never 'esc' with target 0 (an Escape would open the game menu) or with a window."""
    if h is None:
        return "none", "nohud"
    j = judge(h, npc_xy, ref, max_yd)
    if j is not None:
        return "none", "judge_" + j[1]
    # judge() covers both; kept as a second, explicit guard
    if any_window(h) or h.get("npc"):
        return "none", "window"
    if h.get("focus") != "-" or (h.get("flags2") or 0) & F2_FOCUS:
        return "none", "editbox"
    t = h.get("target")
    if t is None:
        return "none", "notarget_field"
    if t == 0:
        return "none", "target0"
    if t == int(nid):
        return "none", "wanted"
    if not (h.get("flags2") or 0) & F2_TARGET:
        return "none", "no_target_bit"
    return "esc", "target_%d" % t


# ---------------------------------------------------------------- interface regions
def load_regions(path):
    allow, deny = [], []
    with open(path, "r", encoding="utf-8") as f:
        for ln in f.read().split("\n"):
            ln = ln.strip()
            if not ln or ln.startswith("#"):
                continue
            c = ln.split("\t")
            if c[0] not in ("allow", "deny") or len(c) < 5:
                continue
            try:
                r = tuple(int(v) for v in c[1:5])
            except ValueError:
                continue
            (allow if c[0] == "allow" else deny).append(r + ((c[5] if len(c) > 5 else ""),))
    return allow, deny


def in_rect(x, y, r):
    return r[0] <= x <= r[2] and r[1] <= y <= r[3]


def point_allowed(x, y, regions, cut=None):
    """cut (clickpick4): the row where the click band ends above the detected bottom interface (ui_cut), or None"""
    allow, deny = regions
    if not any(in_rect(x, y, r) for r in allow):
        return False, "outside_band"
    if cut is not None and y >= cut:
        return False, "below_ui"
    for r in deny:
        if in_rect(x, y, r):
            return False, "deny_" + (r[4] or "rect")
    return True, "ok"


# ---------------------------------------------------------------- picture analysis (numpy arrays H x W x 3, RGB)
def green_mask(arr):
    import numpy as np
    r = arr[:, :, 0].astype(np.int16)
    g = arr[:, :, 1].astype(np.int16)
    b = arr[:, :, 2].astype(np.int16)
    return (g >= 170) & (r <= 110) & (b <= 110) & ((g - np.maximum(r, b)) >= 90)


def find_labels(arr, box=LBL_SEARCH):
    """short green name labels (relaxed FindNpcLabels): boxes [dict(x0, y0, x1, y1, n, cx, h)] in full-picture
    pixels (unchanged from talk3)"""
    import numpy as np
    x0, y0, x1, y1 = box
    sub = arr[y0:y1, x0:x1]
    m = green_mask(sub)
    ys, xs = np.nonzero(m)
    if len(xs) == 0:
        return []
    bx = xs // MERGE_DX
    by = ys // MERGE_DY
    keys = {}
    for i in range(len(xs)):
        k = (int(bx[i]), int(by[i]))
        keys.setdefault(k, []).append(i)
    par = dict((k, k) for k in keys)

    def find(k):
        while par[k] != k:
            par[k] = par[par[k]]
            k = par[k]
        return k
    for k in keys:
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                q = (k[0] + dx, k[1] + dy)
                if q in keys:
                    a, b = find(k), find(q)
                    if a != b:
                        par[a] = b
    groups = {}
    for k, idx in keys.items():
        groups.setdefault(find(k), []).extend(idx)
    boxes = []
    for idx in groups.values():
        gx = xs[idx]
        gy = ys[idx]
        boxes.append([int(gx.min()) + x0, int(gy.min()) + y0, int(gx.max()) + x0, int(gy.max()) + y0, len(idx)])
    changed = True
    while changed:
        changed = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                gap_x = max(a[0], b[0]) - min(a[2], b[2])
                gap_y = max(a[1], b[1]) - min(a[3], b[3])
                if gap_x <= JOIN_GAP_X and gap_y <= JOIN_GAP_Y:
                    boxes[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]), a[4] + b[4]]
                    del boxes[j]
                    changed = True
                    break
            if changed:
                break
    out = []
    for b in boxes:
        w, h = b[2] - b[0] + 1, b[3] - b[1] + 1
        if b[4] < LBL_MIN_N or not (LBL_W[0] <= w <= LBL_W[1]) or not (LBL_H[0] <= h <= LBL_H[1]):
            continue
        out.append(dict(x0=b[0], y0=b[1], x1=b[2], y1=b[3], n=b[4], cx=(b[0] + b[2]) / 2.0, h=h))
    return out


def split_lines(arr, lb):
    """the text lines of one label box: runs of rows with green pixels separated by >= LINE_GAP empty rows.
    [(y0, y1, x0, x1)] top first. Sets lb['lines'], lb['ncx'] (centre of the first = name line), lb['lh']."""
    import numpy as np
    sub = green_mask(arr[lb["y0"]:lb["y1"] + 1, lb["x0"]:lb["x1"] + 1])
    rows = sub.any(axis=1)
    lines = []
    y = 0
    n = len(rows)
    while y < n:
        if not rows[y]:
            y += 1
            continue
        a = y
        gap = 0
        b = y
        while y < n:
            if rows[y]:
                b = y
                gap = 0
            else:
                gap += 1
                if gap >= LINE_GAP:
                    break
            y += 1
        cols = np.nonzero(sub[a:b + 1].any(axis=0))[0]
        lines.append((lb["y0"] + a, lb["y0"] + b, lb["x0"] + int(cols.min()), lb["x0"] + int(cols.max())))
    if not lines:
        lines = [(lb["y0"], lb["y1"], lb["x0"], lb["x1"])]
    lb["lines"] = lines
    lb["ncx"] = (lines[0][2] + lines[0][3]) / 2.0
    lb["lh"] = lines[0][1] - lines[0][0] + 1
    return lines


def frame_zone(regions):
    allow = regions[0]
    if not allow:
        return None
    x0 = min(r[0] for r in allow) - FRAME_MARGIN
    y0 = min(r[1] for r in allow) - FRAME_MARGIN
    x1 = max(r[2] for r in allow) + FRAME_MARGIN
    y1 = max(r[3] for r in allow) + FRAME_MARGIN
    return max(0, x0), max(0, y0), min(W0 - 1, x1), min(H0 - 1, y1)


def ui_frames(arr, regions):
    """straight flat horizontal edges of interface panels in or next to the click band (talk3, unchanged; a guess)"""
    import numpy as np
    z = frame_zone(regions)
    if z is None:
        return [("no_band", 0, 0, 0)]
    x0, y0, x1, y1 = z
    sub = arr[y0:y1 + 1, x0:x1 + 1].astype(np.float32)
    lum = 0.299 * sub[:, :, 0] + 0.587 * sub[:, :, 1] + 0.114 * sub[:, :, 2]
    H, W = lum.shape
    ok = np.ones((H, W), dtype=bool)
    for r in regions[1]:
        a0, b0 = max(0, r[0] - x0), max(0, r[1] - y0)
        a1, b1 = min(W, r[2] - x0 + 1), min(H, r[3] - y0 + 1)
        if a1 > a0 and b1 > b0:
            ok[b0:b1, a0:a1] = False
    hits = []
    n = FRAME_MIN_RUN
    if W <= n or H <= 3:
        return hits
    a, b = lum[:-2, :], lum[2:, :]
    edge = (np.abs(a - b) >= FRAME_EDGE) & ok[:-2, :] & ok[2:, :]

    def wsum(v):
        c = np.cumsum(v, axis=1, dtype=np.float64)
        c = np.concatenate([np.zeros((c.shape[0], 1)), c], axis=1)
        return c[:, n:] - c[:, :-n]
    frac = wsum(edge.astype(np.float32)) / n
    ma, mb = wsum(a) / n, wsum(b) / n
    va = wsum(a * a) / n - ma * ma
    vb = wsum(b * b) / n - mb * mb
    good = (frac >= 0.9) & (va <= FRAME_FLAT ** 2) & (vb <= FRAME_FLAT ** 2)
    ys, xs = np.nonzero(good)
    seen = set()
    for y, x in zip(ys.tolist(), xs.tolist()):
        k = (y // 4, x // 40)
        if k in seen:
            continue
        seen.add(k)
        hits.append(("h", int(x0 + x), int(y0 + y), int(n)))
        if len(hits) >= 20:
            break
    return hits


def ui_split(frames):
    """clickpick4: (bottom, mid) of ui_frames hits. bottom = edges at or below UI_BOTTOM_Y (the bottom interface);
    mid = every other hit, also the ('no_band', 0, 0, 0) marker (row 0). The hits come top row first (np.nonzero is
    row-major), so a mid edge is never lost behind the 20-hit cap."""
    bottom = [f for f in frames if f[0] == "h" and f[2] >= UI_BOTTOM_Y]
    mid = [f for f in frames if not (f[0] == "h" and f[2] >= UI_BOTTOM_Y)]
    return bottom, mid


def ui_cut(bottom):
    """clickpick4: the row where the click band ends (UI_CUT_MARGIN above the topmost bottom edge), or None"""
    if not bottom:
        return None
    return min(f[2] for f in bottom) - UI_CUT_MARGIN


def size_ok(w, h):
    return abs(w - W0) <= W0 * SIZE_TOL and abs(h - H0) <= H0 * SIZE_TOL


def red_share(arr, x0, x1, y0, y1):
    """WowHelper.cs RedShare on a picture of any size near the reference: every 2nd pixel of the reference box,
    mapped to the picture; red = r >= 90, g <= 45, b <= 45"""
    import numpy as np
    H, W = arr.shape[0], arr.shape[1]
    xs = np.arange(x0, x1 + 1, 2)
    ys = np.arange(y0, y1 + 1, 2)
    sx = np.minimum(W - 1, ((xs + 0.5) * W / REF_W).astype(int))
    sy = np.minimum(H - 1, ((ys + 0.5) * H / REF_H).astype(int))
    sub = arr[np.ix_(sy, sx)].astype(np.int16)
    red = (sub[:, :, 0] >= 90) & (sub[:, :, 1] <= 45) & (sub[:, :, 2] <= 45)
    return float(red.mean()) if red.size else 0.0


def game_menu_shown(arr):
    """WowHelper.cs GameMenuShown: both red bands of the game menu at least half red"""
    return all(red_share(arr, *b) >= MENU_SHARE for b in MENU_BANDS)


# ---------------------------------------------------------------- tables (body class, other NPCs)
def read_tsv(path):
    """rows of a tab file with a header line (lines starting with '#' skipped); [] when missing"""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            txt = f.read()
    except OSError:
        return []
    head = None
    rows = []
    for ln in txt.split("\n"):
        ln = ln.rstrip("\r")
        if not ln or ln.startswith("#"):
            continue
        c = ln.split("\t")
        if head is None:
            head = c
            continue
        rows.append(dict(zip(head, c)))
    return rows


def body_class(rows, nid):
    """(class, sides) of body_class.tsv for nid: class default | small; sides auto | A | C (which side phase first in
    the neighbour case; set by the main session after the first-live read-only shots, critique S5)"""
    for r in rows:
        if (r.get("npc_id") or "").strip() == str(nid):
            c = (r.get("class") or "default").strip()
            s = (r.get("sides") or "auto").strip()
            return (c if c in OFFS else "default"), (s if s in ("auto", "A", "C") else "auto")
    return "default", "auto"


def npc_table(floor_rows, npcs_rows, map_id=MAP):
    """{id: dict(xy, roles)}: classicdb positions (floors_1453.tsv) first, npcs.tsv for the rest and for the roles"""
    out = {}
    for r in npcs_rows:
        if (r.get("map_id") or "").strip() != str(map_id):
            continue
        try:
            nid = int(r.get("npc_id", ""))
        except ValueError:
            continue
        x, y = fnum(r.get("x")), fnum(r.get("y"))
        if x is None or y is None:
            continue
        out[nid] = dict(xy=(x, y), roles=set((r.get("roles") or "").split(",")), src="npcs")
    for r in floor_rows:
        try:
            nid = int(r.get("npc_id", ""))
        except ValueError:
            continue
        x, y = fnum(r.get("x")), fnum(r.get("y"))
        if x is None or y is None:
            continue
        roles = out[nid]["roles"] if nid in out else set()
        out[nid] = dict(xy=(x, y), roles=roles, src="classicdb")
    return out


def is_service(roles):
    return any(r in SERVICE_ROLES for r in roles)


def others_near(table, pos, nid, radius=NEIGH_YD, extra=()):
    """[dict(id, xy, bearing, dist, service, learned)] of other NPCs within radius yd of pos, plus the extra ids
    (learned by a click: target / window of another NPC) wherever they stand when their position is known"""
    out = []
    seen = set()
    for oid, t in table.items():
        if oid == int(nid):
            continue
        d = yd_r(pos, t["xy"])
        if d <= radius:
            out.append(dict(id=oid, xy=t["xy"], bearing=bearing(pos, t["xy"]), dist=d, service=is_service(t["roles"]),
                            learned=oid in extra))
            seen.add(oid)
    for oid in extra:
        if oid in seen or oid == int(nid) or oid not in table:
            continue
        t = table[oid]
        out.append(dict(id=oid, xy=t["xy"], bearing=bearing(pos, t["xy"]), dist=yd_r(pos, t["xy"]),
                        service=is_service(t["roles"]), learned=True))
    return out


# ---------------------------------------------------------------- phases (plan 2.1)
def phase_plan(b, heading, others, sides="auto"):
    """[(kind, face)] and the neighbour (dict or None). Neighbour = the other NPC within NEIGH_YD and NEIGH_DEG of the
    bearing b with the smallest angle. Neighbour case: A = b + s*clamp(|d|, 30, 50) (the neighbour behind the own
    body, the wanted NPC to the other side), B = b, C = b - s*35: one turning direction A -> B -> C. sides = 'C' runs
    C, B, A (also one direction). Alone: B first (the proven Jorgen geometry), then A' / C' 35 deg to each side,
    the side nearer the current heading first."""
    neigh = None
    for o in others:
        d = signed(o["bearing"] - b)
        if abs(d) <= NEIGH_DEG and (neigh is None or abs(d) < abs(neigh["d"])):
            neigh = dict(o, d=d)
    if neigh is not None:
        s = 1.0 if neigh["d"] >= 0 else -1.0
        a = b + s * max(SIDE_A[0], min(SIDE_A[1], abs(neigh["d"])))
        c = b - s * SIDE_C
        seq = [("A", a), ("B", b), ("C", c)]
        if sides == "C":
            seq = [("C", c), ("B", b), ("A", a)]
        return [(k, norm360(f)) for k, f in seq], neigh
    s2 = signed(heading - b) if heading is not None else 0.0
    s2 = 1.0 if s2 >= 0 else -1.0
    return [("B", norm360(b)), ("A", norm360(b + SIDE_C * s2)), ("C", norm360(b - SIDE_C * s2))], None


# ---------------------------------------------------------------- columns and candidates
def x_pred(offset_deg, dist_yd=2.8, cam=CAM_BACK):
    """screen column of a point dist_yd away, offset_deg to the right (+) of the facing, camera cam yd behind the
    character (pinhole guess)"""
    o = math.radians(max(-80.0, min(80.0, offset_deg)))
    d = max(0.5, dist_yd)
    return CX0 + FOCAL * (d * math.sin(o)) / (cam + d * math.cos(o))


def band(offset_deg, dist_yd):
    """(lo, hi): the predicted column for the two camera distances, widened by BAND_TOL"""
    a, b = x_pred(offset_deg, dist_yd, CAM_FAR), x_pred(offset_deg, dist_yd, CAM_NEAR)
    return min(a, b) - BAND_TOL, max(a, b) + BAND_TOL


def band_dist(x, bd):
    if bd[0] <= x <= bd[1]:
        return 0.0
    return bd[0] - x if x < bd[0] else x - bd[1]


def in_self(x, y):
    return in_rect(x, y, SELF)


def label_points(lb, cls="default"):
    """the click points under one label: column = the centre of the name line (ncx, or cx), rows = fixed pixels under
    the label bottom (plan 2.2)"""
    cx = lb.get("ncx", lb["cx"])
    return [(cx + dx, lb["y1"] + dy) for dx, dy in OFFS.get(cls, OFFS["default"])]


def candidates(labels, off, dist, regions, others_off=(), marked=(), budget=PER_PHASE, used=None, cls="default",
               cut=None):
    """click points of one phase, best first, and counters. labels: find_labels boxes after split_lines; off = the
    wanted NPC's bearing minus the facing (+ = right); others_off = [(id, offset, dist)] of known other NPCs (within
    6 yd, service NPCs, learned ones); cut = ui_cut() of the phase picture or None (clickpick4). Returns
    (points [dict(x, y, src, label)], info dict)."""
    used = used if used is not None else {}
    centre = abs(off) < CENTRE_OFF
    wb = band(off, dist)
    xfar = x_pred(off, dist, CAM_FAR)
    obands = [(oid, band(o, d)) for oid, o, d in others_off]
    info = dict(skipped_other=0, skipped_side=0, self_dropped=0, labels_ok=0, centre=int(centre), ladder=0,
                ui_dropped=0, ladder_cut=0)
    lbs = []
    for lb in labels:
        if not (LBL_BOTTOM[0] <= lb["y1"] <= LBL_BOTTOM[1]):
            continue
        cx = lb.get("ncx", lb["cx"])
        key = (int(cx) // 8, int(lb["y1"]) // 8)
        if key in marked:
            info["skipped_other"] += 1
            continue
        if centre:
            if abs(cx - CX0) > CENTRE_MAX:
                info["skipped_side"] += 1
                continue
        else:
            side = 1.0 if off > 0 else -1.0
            if (cx - CX0) * side < SIDE_MIN:
                info["skipped_side"] += 1
                continue
        dw = band_dist(cx, wb)
        nearer_other = None
        for oid, ob in obands:
            do = band_dist(cx, ob)
            if do <= OTHER_TOL and do <= dw:
                nearer_other = oid
                break
        if nearer_other is not None:
            info["skipped_other"] += 1
            continue
        lbs.append((dw, abs(cx - xfar), key, lb))
    lbs.sort(key=lambda t: (t[0], t[1]))
    out = []
    side_hit = False
    cap = PER_LABEL.get(cls, 2)
    for _, _, key, lb in lbs:
        info["labels_ok"] += 1
        n = used.get(key, 0)
        for (x, y) in label_points(lb, cls):
            if n >= cap:
                break
            if in_self(x, y):
                info["self_dropped"] += 1
                continue
            ok, why = point_allowed(x, y, regions, cut)
            if not ok:
                if why == "below_ui":
                    info["ui_dropped"] += 1
                continue
            out.append(dict(x=x, y=y, src="label", label=key))
            n += 1
            side_hit = True
    # review F4: the blind ladder column is dropped when it lies on or near (OTHER_TOL) the band of a known other NPC
    # (neighbour, service NPC within 6 yd, an NPC learned by a click): a ladder point there would click him
    ladder_other = None
    for oid, ob in obands:
        if band_dist(xfar, ob) <= OTHER_TOL:
            ladder_other = oid
            break
    info["ladder_other"] = ladder_other if ladder_other is not None else "-"
    if not side_hit and ladder_other is not None:
        info["ladder"] = 0
    elif not side_hit and cut is not None:
        # clickpick4b (review of round 4, picture B5): while a cut is active (an edge of the bottom interface was
        # seen) the blind ladder is not used. A window whose top lies above the frame zone and whose bottom border is
        # at row >= UI_BOTTOM_Y hides the NPC's label and gives only a bottom edge; a ladder point would land ON that
        # window. Every proven point of tonight's layout (4959 20:08) and of 1733 comes from a label.
        info["ladder"] = 0
        info["ladder_cut"] = len(LADDER.get(cls, LADDER["default"]))
    elif not side_hit:
        info["ladder"] = 1
        for y in LADDER.get(cls, LADDER["default"]):
            x = xfar
            if in_self(x, y):
                info["self_dropped"] += 1
                continue
            ok, why = point_allowed(x, y, regions, cut)
            if ok:
                out.append(dict(x=x, y=y, src="ladder", label=None))
            elif why == "below_ui":
                info["ui_dropped"] += 1
    return out[:budget], info


def click_frac(x, y, w=W0, h=H0):
    return (x + 0.5) / float(w), (y + 0.5) / float(h)


def clamp_budget(v):
    try:
        n = int(v)
    except (TypeError, ValueError):
        n = CAP_CLICKS
    return max(0, min(CAP_CLICKS, n))


# ---------------------------------------------------------------- after a click (plan 2.4, critique M3 / S3)
def window_of(hs):
    """(win_npc, itype, first_index, decided) over the huds hs (in order). The newest window hud with npc != 0
    decides; npc 0 counts only when a window was still npc 0 at least WIN_NPC0_MS after the first window read.
    (None, 0, -1, True) = no window."""
    wins = [(i, h) for i, h in enumerate(hs) if any_window(h)]
    if not wins:
        return None, 0, -1, True
    first_i = wins[0][0]
    named = [(i, h) for i, h in wins if h.get("npc")]
    if named:
        i, h = named[-1]
        return h["npc"], h.get("itype") or 0, first_i, True
    t0 = wins[0][1].get("time_ms")
    tl = wins[-1][1].get("time_ms")
    span_ok = t0 is not None and tl is not None and tl - t0 >= WIN_NPC0_MS
    return 0, wins[-1][1].get("itype") or 0, first_i, span_ok


def after_click(text, nid, ref, more=""):
    """judge one click call ('hud;blclick;wait;hud;wait;hud'), optionally with a later read-only call (more):
    (verdict, why, hud, win_npc, itype). verdict: picked | other | none | window_own | window_other | window_unknown |
    window_wait | combat | stop. A window in the LEADING hud was there before this click (the previous click's or
    one opened between calls, critique S3): why = lead_window, and the new click's outcome is not attributed."""
    hs = parse_huds(text)
    if len(hs) < 2:
        return "stop", "nohud_after_click", (hs[-1] if hs else None), None, 0
    hs2 = hs + parse_huds(more)
    lead, trail = hs[0], hs2[-1]
    s = safety(lead, ref)
    if s is not None:
        return "stop", "lead_" + s, trail, None, 0
    for h in hs2[1:]:
        s = safety(h, ref)
        if s is not None:
            return "stop", "trail_" + s, trail, None, 0
    wn, it, fi, decided = window_of(hs2)
    if any(combat(h) for h in hs2):
        return "combat", "combat" + ("_window" if wn is not None else ""), trail, wn, it
    if wn is not None:
        why = "lead_window" if fi == 0 else "window"
        if not decided:
            return "window_wait", why + "_npc0", trail, 0, it
        if wn == int(nid):
            return "window_own", why, trail, wn, it
        if wn == 0:
            return "window_unknown", why + "_npc0", trail, 0, it
        return "window_other", why, trail, wn, it
    t = trail.get("target")
    if t == int(nid):
        return "picked", "target", trail, None, 0
    if t:
        return "other", "target_%d" % t, trail, None, 0
    return "none", "no_target", trail, None, 0


# ---------------------------------------------------------------- the closes (plan 3.1 / 3.2, critique M1 / M2 / S2)
def ia_line(text):
    """interact2's own result line of one executor output, or None"""
    for ln in (text or "").splitlines():
        i = ln.find("interact2 result=")
        if i >= 0:
            return ln[i:]
    return None


H_FIELDS = re.compile(r"result=[a-z]*|stand=[^ ]*|how=[a-z]*|dist_yd=[0-9.]*|wrong_npc=[^ ]*|seen_ids=[^ ]*|"
                      r"pos=[0-9.,]*|sight_state=[a-z]*|path=[^ ]*")


def h_filter(raw):
    return " ".join(m.group(0) for m in H_FIELDS.finditer(raw or ""))


def close_verdict(raw, nid, kind):
    """the close call interact2:<WANTED id>:..:close:0:0:<heading> (both kinds use the wanted id). Returns
    (word, info dict). words:
      reached    result=window npc=<nid> closed=1: the wanted NPC's own window was open (or opened) and is closed
      stuck_own  result=window npc=<nid> closed=0 (close clicks tried): reached, but its window stays open (code 5)
      closed     another window (kind foreign) was closed: win0_closed=1
      gone       kind foreign: no window when interact2 began (win0=0): nothing was closed, nothing needed
      stuck      another window did not close: win0_closed=0 or result=leftover (code 6)
      combat     result=combat: the life gate ended the call before any close (critique M1): wait, then once more
      chatfocus  the edit box has the keyboard (code 4)
      notwin     kind own: the line is no window of nid (the window closed by itself; no proof in this line)
      silent_hk  result=silent how=hardkey target=<nid> soft=0 (kind own: the key answered on the hard target)
      foreign    the line's npc= is not nid: never a verdict for nid (critique M2)
      noresult   no interact2 line"""
    if not raw:
        return "noresult", {}
    d = kv(raw)
    info = dict(result=d.get("result", "-"), closed=d.get("closed", "-"), close_tries=d.get("close_tries", "-"),
                close_how=d.get("close_how", "-"), close_esc=d.get("close_esc", "-"), win0=d.get("win0", "-"),
                win0_npc=d.get("win0_npc", "-"), win0_closed=d.get("win0_closed", "-"),
                win0_close_how=d.get("win0_close_how", "-"), how=d.get("how", "-"), target=d.get("target", "-"),
                soft=d.get("soft", "-"), itype=d.get("itype", "-"), line=h_filter(raw))
    if d.get("npc") != str(nid):
        return "foreign", info
    r = d.get("result", "")
    if r == "combat":
        return "combat", info
    if r == "chatfocus":
        return "chatfocus", info
    if r == "window":
        if d.get("closed") == "1":
            return "reached", info
        return "stuck_own", info
    if r == "leftover" or d.get("win0_closed") == "0":
        return "stuck", info
    if r == "silent" and d.get("how") == "hardkey" and d.get("target") == str(nid) and d.get("soft") == "0":
        return "silent_hk", info
    if kind == "foreign":
        if d.get("win0_closed") == "1":
            return "closed", info
        if d.get("win0") == "0":
            return "gone", info
        return "stuck", info
    return "notwin", info


# ---------------------------------------------------------------- the hard-target interact
def iplan(h, nid, npc_xy, others=(), turns_done=0):
    """what to do with the NPC as the hard target, from a fresh hud h (talk3, unchanged)"""
    if h is None:
        return "giveup", "nohud"
    if h.get("target") != int(nid):
        return "giveup", "target_lost_%s" % h.get("target")
    soft = h.get("soft") or 0
    if soft == 0 or soft == int(nid):
        return "interact", h["heading"]
    if turns_done >= 2:
        return "giveup", "soft_other_%d" % soft
    pos = h["pos"]
    for oid, oxy in others:
        if oid == soft and yd_r(pos, oxy) <= 10.0:
            b = bearing(pos, oxy)
            face = (b + 180.0) % 360.0 if turns_done == 0 else (b + 100.0) % 360.0
            return "turn", face
    return "turn", (h["heading"] + (120.0 if turns_done == 0 else 100.0)) % 360.0


def iverdict(raw, nid):
    """(verdict, line): reached | wrongwindow | unproven | combat | foreign | none. A line whose npc= is not nid is
    never a verdict for nid (critique M2): result=clickpick_foreign_line."""
    if not raw:
        return "none", "result=noresult"
    d = kv(raw)
    if d.get("npc") != str(nid):
        return "foreign", "result=clickpick_foreign_line (the line named the NPC numbered %s)" % d.get("npc", "-")
    r = d.get("result", "none")
    line = h_filter(raw)
    if r == "window":
        return "reached", line
    if r == "silent":
        if d.get("how") == "hardkey" and d.get("target") == str(nid) and d.get("soft") == "0":
            return "reached", line
        return "unproven", line.replace("result=silent", "result=unproven", 1) + \
            " unproven=target_%s_soft_%s" % (d.get("target", "-"), d.get("soft", "-"))
    if r == "wrongwindow":
        return "wrongwindow", line
    if r == "combat":
        return "combat", line
    return "none", line


def wrong_ids(raw):
    m = re.search(r"wrong_npc=(\S+)", raw or "")
    if not m or m.group(1) == "-":
        return []
    out = []
    for t in m.group(1).split("|"):
        try:
            out.append(int(t.split("@")[0]))
        except ValueError:
            pass
    return out


def npcs_near(rows, pos, radius=10.0):
    """[(id, (x, y))] of npcs.tsv rows (map 1453) within radius yd of pos (talk3, for iplan)"""
    out = []
    for r in rows:
        if r.get("map_id", "").strip() != "1453":
            continue
        x, y = fnum(r.get("x")), fnum(r.get("y"))
        try:
            nid = int(r.get("npc_id", ""))
        except ValueError:
            continue
        if x is None or y is None:
            continue
        if yd_r(pos, (x, y)) <= radius:
            out.append((nid, (x, y)))
    return out
