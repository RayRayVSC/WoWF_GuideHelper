#!/usr/bin/env python3
"""npcmenu_build.py - build the data set of the NPC menu (navmenu.py).

Reads the installed QuestieDB through questdb.load_db (read only, the same way
servicenpc.py does), plus a few project files, and writes
wowhelper/data/npcmenu/:

  npcs.tsv        one row per NPC and UiMap (quest-related and service NPCs)
  quests.tsv      the quests those NPCs start or end
  maps.tsv        one row per UiMap that has at least one NPC row
  build_info.txt  which Questie file the set was built from, counts
  change_report.txt / npcs_prev.tsv  differences against the previous npcs.tsv

Hand-maintained inputs in the same folder (UTF-8 TSV, tab separated):
  categories.tsv               menu categories (role -> first level,
                               English-title keywords -> second level)
  districts_1453.tsv           Stormwind districts, sub-places, city outline
  district_overrides_1453.tsv  npc id -> district key, with the reason.
                               Rows with if_src are menu-only location hints.
  names_hand.tsv               kind map: zh names of maps; kind title: zh
                               titles Questie lacks (wins over borrowing);
                               kind side: the side words of the canal hint;
                               kind event: event word of an NPC that
                               data/nav/event_npcs.tsv (walking targets only)
                               does not list
  removed_npcs.tsv             optional (2026-11-26): npc_id, map_id, date,
                               reason; every listed (map_id, npc_id) row is
                               left out of npcs.tsv and of everything built
                               from the rows (quests.tsv, maps.tsv counts,
                               build_info.txt). build_info.txt then gets
                               hand_removed_npcs.tsv, removed_by_list
                               (<count>:<map>/<id>,...) and, for listed rows
                               the data does not have, removed_list_unknown;
                               change_report.txt gets a section "removed by
                               removed_npcs.tsv". Without the file the output
                               is the same as before the list existed.

Other inputs, read only:
  data/nav/event_npcs.tsv            festival / event NPCs
  data/nav/scales.tsv                yards per map unit (change report)
  data/forever_track/service_npcs.tsv  positions Questie lacks (src ft)
  data/forever_track/zones.tsv       zh names of outdoor zones
  data/nav/<map>/targets.tsv         only checked for existence (has_walk_data)

Additions to the fixed data format of 2026-11-25 (the menu reads them):
  npcs.tsv       title_src also 'hand'; title_zh holds the English title when
                 no zh exists (title_src 'en'); src is questie, ft (a Forever
                 Track position), ft_fit (converted from another map frame,
                 never checked in the game) or ft_unverified; district_note
                 tokens: free text (canal neighbour hint), border, multi,
                 override (district set by district_overrides_1453.tsv),
                 unverified (Stormwind: an ft_fit / ft_unverified position;
                 such rows go to district nopos with the point kept).
  districts_1453.tsv  shape also 'outline' (canal) and 'none' (unassigned,
                 nopos), both with empty points.
  maps.tsv       kind also 'continent'.
  build_info.txt hand_<file>=<size>:<sha1> of the four hand-maintained inputs
                 (--check compares them too).
  Extra files: names_hand.tsv (input), change_report.txt, npcs_prev.tsv.
  Forever Track rows are merged only for the service categories of FT_ROLE
  (bosses, treasures and the like are left out).

Nothing outside the output folder is written. When the questdb cache for the
installed TOC does not exist yet, the database is parsed without writing a
cache (questdb.load_db would otherwise write into wowhelper/data/).

Usage:
  python -B npcmenu_build.py              build all maps
  python -B npcmenu_build.py --check      does the installed Questie file still
                                          match build_info.txt (exit 0 yes,
                                          1 no, 2 cannot tell)
  options: --toc PATH  --out DIR  --no-ft  --quiet
"""

from __future__ import print_function

import argparse
import collections
import datetime
import io
import math
import os
import re
import shutil
import sys

import navhome
import npcmenu_store
import npcmenu_wdb
import questdb as quest_sources

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
OUT_DIR = os.path.join(DATA, "npcmenu")
NAV_DIR = os.path.join(DATA, "nav")
FT_DIR = os.path.join(DATA, "forever_track")

BUILDER_VERSION = "3"

NPCS_HEADER = ["map_id", "zone_ids", "npc_id", "name_zh", "name_en", "title_zh",
               "title_en", "title_src", "npc_flags", "roles", "cats", "friendly",
               "min_level", "max_level", "n_pos", "x", "y", "positions", "patrol",
               "quest_starts", "quest_ends", "event", "district", "subplace",
               "district_note", "src", "name_src"]
QUESTS_HEADER = ["quest_id", "name_zh", "name_en", "quest_level", "required_level",
                 "required_classes", "required_races", "start_npcs", "end_npcs"]
MAPS_HEADER = ["map_id", "zone_id", "name_en", "name_zh", "n_npcs", "kind",
               "has_walk_data"]

CITY_MAPS = {1453, 1454, 1455, 1456, 1457, 1458}
BATTLEGROUND_MAPS = {1459, 1460, 1461}
CONTINENT_MAPS = {1414, 1415, 947}

# Forever Track category -> questdb role name
FT_ROLE = {"vendor": "vendor", "trainer": "trainer", "repair": "repair",
           "flightmaster": "flightmaster", "innkeeper": "innkeeper",
           "banker": "banker", "stablemaster": "stablemaster",
           "spirithealer": "spirithealer", "battlemaster": "battlemaster",
           "auctioneer": "auctioneer"}

# Forever Track pos_src -> how unreliable (the least reliable point wins)
FT_SRC_RANK = {"ft": 0, "ft_fit": 1, "ft_unverified": 2}
UNVERIFIED_SRC = ("ft_fit", "ft_unverified")

HAND_FILES = ("categories.tsv", "districts_1453.tsv", "district_overrides_1453.tsv",
              "names_hand.tsv")
# optional hand-kept list of rows taken out of the menu (2026-11-26): its
# stamp goes into build_info.txt only when the file exists
REMOVED_FILE = "removed_npcs.tsv"

# yards per map unit used for district geometry when the outline row gives none
DEFAULT_YD_1453 = (17.7, 11.8)
BORDER_YD = 18.0
MOVED_YD = 2.0
MOVED_UNITS_FALLBACK = 0.1   # maps without a known scale


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def say(msg, quiet=False):
    if not quiet:
        try:
            sys.stdout.write(msg + "\n")
        except UnicodeEncodeError:
            sys.stdout.write(msg.encode("ascii", "replace").decode("ascii") + "\n")


def read_tsv(path):
    """List of dict rows. Tolerates a byte-order mark, CRLF and blank lines,
    and lines starting with '#' (comments in hand-maintained files)."""
    rows = []
    if not os.path.exists(path):
        return rows
    with io.open(path, "r", encoding="utf-8-sig", newline="") as f:
        text = f.read()
    lines = [ln.rstrip("\r") for ln in text.split("\n")]
    lines = [ln for ln in lines if ln.strip() and not ln.startswith("#")]
    if not lines:
        return rows
    header = lines[0].split("\t")
    for ln in lines[1:]:
        cells = ln.split("\t")
        if len(cells) < len(header):
            cells += [""] * (len(header) - len(cells))
        rows.append(dict(zip(header, cells)))
    return rows


def cell(v):
    if v is None:
        return ""
    if isinstance(v, float):
        return fmt_num(v)
    return str(v).replace("\t", " ").replace("\r", " ").replace("\n", " ")


def fmt_num(v):
    s = "%.2f" % v
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s if s not in ("-0", "") else "0"


def write_tsv(path, header, rows):
    """Write atomically (temp file then replace), UTF-8, LF, no BOM."""
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(header) + "\n")
        for r in rows:
            f.write("\t".join(cell(r.get(h)) for h in header) + "\n")
    os.replace(tmp, path)


def write_text(path, text):
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def parse_points(s):
    pts = []
    for tok in (s or "").split():
        if "," in tok:
            a, b = tok.split(",", 1)
            pts.append((float(a), float(b)))
        else:
            pts.append((float(tok), None))
    return pts


def note_tokens(note):
    """'k=v; free text' -> {k: v} for the leading key=value tokens."""
    out = {}
    for part in (note or "").split(";"):
        part = part.strip()
        m = re.match(r"^([a-z_]+)=([^\s]+)$", part)
        if m:
            out[m.group(1)] = m.group(2)
    return out


# ---------------------------------------------------------------------------
# Questie table shapes
# ---------------------------------------------------------------------------

def area_table(t):
    """A Lua table keyed by area id -> {int area: value}.

    The CBOR decoder gives a Lua table whose keys are exactly 1..n as a list,
    so Dun Morogh (area 1) arrives as a one-element list. questdb.DB.spawns
    only accepts a dict and drops it; this handles both shapes."""
    out = {}
    if isinstance(t, dict):
        for k, v in t.items():
            try:
                out[int(k)] = v
            except (TypeError, ValueError):
                pass
    elif isinstance(t, list):
        for i, v in enumerate(t):
            if v is not None:
                out[i + 1] = v
    return out


def _lvalues(t):
    if t is None:
        return []
    if isinstance(t, list):
        return [v for v in t if v is not None]
    if isinstance(t, dict):
        return [t[k] for k in sorted(t, key=lambda x: (not isinstance(x, int), x))
                if t[k] is not None]
    return [t]


def _lget(t, i):
    if isinstance(t, list):
        return t[i - 1] if 0 < i <= len(t) else None
    if isinstance(t, dict):
        return t.get(i)
    return None


def spawn_points(spawns):
    """Raw spawns field -> {area: [(x, y), ...]} with instance (-1,-1) and
    out-of-range points dropped (areas left empty are kept as empty lists)."""
    out = {}
    for area, pts in area_table(spawns).items():
        lst = []
        for p in _lvalues(pts):
            x, y = _lget(p, 1), _lget(p, 2)
            if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
                continue
            x, y = float(x), float(y)
            if x < 0 or y < 0 or x > 100 or y > 100:
                continue
            lst.append((x, y))
        out[area] = lst
    return out


def waypoint_areas(waypoints):
    """Areas that carry at least one waypoint path."""
    out = set()
    for area, paths in area_table(waypoints).items():
        if _lvalues(paths):
            out.add(area)
    return out


def ids_of(t):
    out = []
    for v in _lvalues(t):
        if isinstance(v, (int, float)):
            out.append(int(v))
    return out


def dedupe_points(pts):
    seen = set()
    out = []
    for x, y in pts:
        k = (round(x, 2), round(y, 2))
        if k in seen:
            continue
        seen.add(k)
        out.append(k)
    return out


# ---------------------------------------------------------------------------
# categories
# ---------------------------------------------------------------------------

class Categories(object):
    """categories.tsv: first level (parent empty) rule = role names separated
    by '|' or '*' (only when no other first-level entry matched); second level
    rule = English-title keywords separated by '|' or '*' (fallback), matched
    case-insensitively at the start of a word, first entry in 'order' wins."""

    def __init__(self, rows):
        self.first = []
        self.second = collections.OrderedDict()
        rows = sorted(rows, key=lambda r: (r.get("parent", ""), _int(r.get("order"), 0)))
        for r in rows:
            key = r.get("key", "").strip()
            if not key:
                continue
            rule = r.get("rule", "").strip()
            parent = r.get("parent", "").strip()
            words = [w.strip() for w in rule.split("|") if w.strip()]
            if not parent:
                self.first.append((key, words))
            else:
                pats = []
                for w in words:
                    if w == "*":
                        pats.append("*")
                    else:
                        pats.append(re.compile(r"(?<![a-z])" + re.escape(w.lower())))
                self.second.setdefault(parent, []).append((key, pats))

    def classify(self, roles, title_en):
        roles = set(roles)
        cats = []
        fallback = None
        for key, words in self.first:
            if words == ["*"]:
                fallback = key
                continue
            if roles & set(words):
                cats.append(key)
        if not cats and fallback:
            cats.append(fallback)
        t = (title_en or "").lower()
        for parent in list(cats):
            subs = self.second.get(parent)
            if not subs:
                continue
            hit = None
            fb = None
            for key, pats in subs:
                for p in pats:
                    if p == "*":
                        fb = fb or key
                    elif t and p.search(t):
                        hit = key
                        break
                if hit:
                    break
            if hit or fb:
                cats.append(hit or fb)
        return cats


def _int(v, default=None):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# districts (geometry in yards: x and y scaled separately)
# ---------------------------------------------------------------------------

def point_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y):
            xc = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < xc:
                inside = not inside
        j = i
    return inside


def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    if L <= 0:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / L
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


class Shape(object):
    def __init__(self, kind, key, label, order, shape, points, note, scale):
        self.kind, self.key, self.label, self.order = kind, key, label, order
        self.shape, self.note = shape, note
        self.tokens = note_tokens(note)
        self.parent = self.tokens.get("parent", "")
        self.sx, self.sy = scale
        pts = parse_points(points) if shape in ("polygon", "box", "circle") else []
        self.poly = None
        self.circle = None
        if shape == "polygon":
            self.poly = pts
        elif shape == "box" and len(pts) >= 2:
            (x1, y1), (x2, y2) = pts[0], pts[1]
            x1, x2 = min(x1, x2), max(x1, x2)
            y1, y2 = min(y1, y2), max(y1, y2)
            self.poly = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
        elif shape == "circle" and len(pts) >= 2:
            self.circle = (pts[0][0], pts[0][1], float(pts[1][0]))

    @property
    def geometric(self):
        return self.poly is not None or self.circle is not None

    def contains(self, x, y):
        if self.poly:
            return point_in_poly(x, y, self.poly)
        if self.circle:
            cx, cy, r = self.circle
            return math.hypot((x - cx) * self.sx, (y - cy) * self.sy) <= r
        return False

    def edge_yd(self, x, y):
        """Distance in yards from (x, y) to the shape's border."""
        if self.poly:
            P = [(a * self.sx, b * self.sy) for a, b in self.poly]
            px, py = x * self.sx, y * self.sy
            best = None
            n = len(P)
            for i in range(n):
                ax, ay = P[i]
                bx, by = P[(i + 1) % n]
                d = seg_dist(px, py, ax, ay, bx, by)
                if best is None or d < best:
                    best = d
            return best if best is not None else float("inf")
        if self.circle:
            cx, cy, r = self.circle
            return abs(math.hypot((x - cx) * self.sx, (y - cy) * self.sy) - r)
        return float("inf")

    def nearest_edge_point(self, x, y):
        """(qx, qy) in map units: the closest point of the polygon border."""
        if not self.poly:
            return None
        P = [(a * self.sx, b * self.sy) for a, b in self.poly]
        px, py = x * self.sx, y * self.sy
        best = None
        n = len(P)
        for i in range(n):
            ax, ay = P[i]
            bx, by = P[(i + 1) % n]
            dx, dy = bx - ax, by - ay
            L = dx * dx + dy * dy
            t = 0.0 if L <= 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L))
            qx, qy = ax + t * dx, ay + t * dy
            d = math.hypot(px - qx, py - qy)
            if best is None or d < best[0]:
                best = (d, qx, qy)
        return (best[1] / self.sx, best[2] / self.sy) if best else None

    def centre(self):
        if self.poly:
            xs = [p[0] for p in self.poly]
            ys = [p[1] for p in self.poly]
            return ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)
        if self.circle:
            return (self.circle[0], self.circle[1])
        return None


class Districts(object):
    """districts_1453.tsv. Rows: kind district | subplace | outline.
    shape polygon | box | circle for real shapes; a district row with shape
    'outline' is the remainder inside the city outline (the canal), one with
    shape 'none' and key 'nopos' / 'unassigned' takes NPCs without a position
    / outside the outline. Districts are tested in 'order', first hit wins;
    sub-places too, restricted to their 'parent=' district when given."""

    def __init__(self, rows, overrides=None):
        scale = DEFAULT_YD_1453
        for r in rows:
            if r.get("kind") == "outline":
                t = note_tokens(r.get("note"))
                if "yd_per_unit" in t:
                    a, b = t["yd_per_unit"].split(",")
                    scale = (float(a), float(b))
        self.scale = scale
        self.outline = None
        self.districts = []
        self.subplaces = []
        self.rest_key = None
        self.unassigned_key = None
        self.nopos_key = None
        for r in rows:
            kind = r.get("kind", "").strip()
            key = r.get("key", "").strip()
            if not kind or not key:
                continue
            s = Shape(kind, key, r.get("label_zh", ""), _int(r.get("order"), 999),
                      r.get("shape", "").strip(), r.get("points", ""), r.get("note", ""),
                      scale)
            if kind == "outline":
                self.outline = s
            elif kind == "district":
                if s.shape == "outline":
                    self.rest_key = key
                elif s.shape == "none":
                    if key == "nopos":
                        self.nopos_key = key
                    else:
                        self.unassigned_key = key
                if s.geometric:
                    self.districts.append(s)
            elif kind == "subplace":
                self.subplaces.append(s)
        self.districts.sort(key=lambda s: s.order)
        self.subplaces.sort(key=lambda s: s.order)
        self.keys = set(s.key for s in self.districts)
        for k in (self.rest_key, self.unassigned_key, self.nopos_key):
            if k:
                self.keys.add(k)
        self.overrides = {}
        for r in overrides or []:
            if r.get("if_src"):
                # The menu checks the current source. Never bake a fallback
                # location into a fresh Questie spawn or the raw position.
                continue
            nid = _int(r.get("npc_id"))
            d = (r.get("district") or "").strip()
            if nid is not None and d:
                self.overrides[nid] = (d, r.get("reason", ""))

    def district_of(self, x, y):
        for s in self.districts:
            if s.contains(x, y):
                return s.key
        if self.outline is not None and self.outline.contains(x, y):
            return self.rest_key or ""
        return self.unassigned_key or ""

    def subplace_of(self, x, y, district):
        for s in self.subplaces:
            if s.parent and s.parent != district:
                continue
            if s.contains(x, y):
                return s.key
        return ""

    def by_key(self, key):
        for s in self.districts:
            if s.key == key:
                return s
        return None

    def nearest_other(self, x, y, own):
        best = None
        for s in self.districts:
            if s.key == own:
                continue
            d = s.edge_yd(x, y)
            if best is None or d < best[0]:
                best = (d, s)
        return best

    def across_edge(self, x, y, own, steps_yd=(1.5, 3.0, 6.0, 9.0, 12.0, 15.0, 18.0)):
        """District key just outside the nearest border of 'own', probed at
        a few distances beyond the closest border point, up to BORDER_YD (the
        outline and the district polygons do not share edges exactly: east of
        the mage quarter a sliver of 'outside' lies between them); '' when
        every probe is outside the city."""
        q = own.nearest_edge_point(x, y)
        if q is None:
            return ""
        vx, vy = (q[0] - x) * self.scale[0], (q[1] - y) * self.scale[1]
        L = math.hypot(vx, vy)
        if L <= 1e-9:
            return ""
        for step in steps_yd:
            tx = q[0] + vx / L * step / self.scale[0]
            ty = q[1] + vy / L * step / self.scale[1]
            d = self.district_of(tx, ty)
            if d and d != self.unassigned_key and d != own.key:
                return d
        return ""

    def side_of(self, x, y, s):
        """Which side of district s the point lies on: N, S, E or W
        (map y grows southwards)."""
        c = s.centre()
        if c is None:
            return ""
        dx = (x - c[0]) * self.scale[0]
        dy = (y - c[1]) * self.scale[1]
        if abs(dx) >= abs(dy):
            return "E" if dx > 0 else "W"
        return "S" if dy > 0 else "N"

    def assign(self, nid, pts, side_words=None):
        """-> (district, subplace, district_note) as written to npcs.tsv.
        district_note tokens separated by ';', in this order:
          <neighbour hint>  only for NPCs outside every district polygon
                            (the canal): label of the nearest district plus
                            the side word, e.g. the zh for 'Trade District,
                            west side' (side words from names_hand.tsv)
          border            another district (or the canal) within 18 yd
          multi             the NPC's points lie in more than one district
          override          the district comes from district_overrides_1453.tsv
        The machine-readable detail is assign_detail()."""
        d, sub, detail = self.assign_detail(nid, pts)
        return d, sub, self.display_note(detail, side_words or {})

    def display_note(self, detail, side_words):
        out = []
        for tok in detail.split(";"):
            if tok.startswith("near:"):
                key, side = tok[5:].split("=", 1)
                s = self.by_key(key)
                label = (s.label if s is not None and s.label else key)
                out.append(label + side_words.get(side, "(" + side + ")"))
        if any(t.startswith("border:") for t in detail.split(";")):
            out.append("border")
        if any(t.startswith("multi:") for t in detail.split(";")):
            out.append("multi")
        if "override" in detail.split(";"):
            out.append("override")
        return ";".join(out)

    def assign_detail(self, nid, pts):
        """-> (district, subplace, detail). detail tokens separated by ';':
        override | near:<key>=<side> | border:<key>=<yd> | multi:<key>=<n>,..."""
        notes = []
        if not pts:
            return (self.nopos_key or ""), "", ""
        x, y = pts[0]
        d = self.district_of(x, y)
        if nid in self.overrides:
            od = self.overrides[nid][0]
            if od in self.keys:
                d = od
                notes.append("override")
        sub = self.subplace_of(x, y, d)
        if "override" not in notes:
            own = self.by_key(d)
            if own is None:
                near = self.nearest_other(x, y, d)
                if near is not None:
                    notes.append("near:%s=%s" % (near[1].key, self.side_of(x, y, near[1])))
                    if near[0] <= BORDER_YD:
                        notes.append("border:%s=%d" % (near[1].key, int(math.ceil(near[0]))))
            else:
                cands = []
                near = self.nearest_other(x, y, d)
                if near is not None:
                    cands.append((near[0], near[1].key))
                across = self.across_edge(x, y, own)
                if across and across == self.rest_key:
                    cands.append((own.edge_yd(x, y), self.rest_key))
                cands = [c for c in cands if c[0] <= BORDER_YD]
                if cands:
                    cands.sort()
                    notes.append("border:%s=%d" % (cands[0][1], int(math.ceil(cands[0][0]))))
        if len(pts) > 1:
            cnt = collections.Counter(self.district_of(px, py) for px, py in pts)
            if len(cnt) > 1:
                parts = sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))
                notes.append("multi:" + ",".join("%s=%d" % kv for kv in parts))
        return d, sub, ";".join(notes)


# ---------------------------------------------------------------------------
# questdb access
# ---------------------------------------------------------------------------

def load_questdb(toc=None, quiet=False):
    sys.path.insert(0, HERE)
    import questdb  # project's own reader, read only
    toc = toc or questdb.DEFAULT_TOC
    if not os.path.exists(toc):
        raise SystemExit("npcmenu_build: Questie file not found: %s (give it with --toc)" % (toc or navhome.NO_GAME))
    st = os.stat(toc)
    stamp = "%d_%d" % (st.st_size, int(st.st_mtime))
    cache = os.path.join(questdb.CACHE_DIR, "questdb_cache_%s.pickle" % stamp)
    # The cache is read here, not through questdb.load_db: that one parses
    # again, deletes the old caches and writes a new one into wowhelper/data
    # when the pickle is unreadable or of another CACHE_VERSION.
    raw = None
    if os.path.exists(cache):
        try:
            import pickle
            with open(cache, "rb") as f:
                db = pickle.load(f)
            if isinstance(db, dict) and db.get("version") == questdb.CACHE_VERSION:
                raw = db
            else:
                say("note: the questdb cache is of another version; parsing without "
                    "writing a cache", quiet)
        except Exception as e:  # noqa
            say("note: the questdb cache could not be read (%s); parsing without "
                "writing a cache" % e, quiet)
    else:
        say("note: no questdb cache for this TOC; parsing without writing a cache "
            "(run questdb.py info once to create it)", quiet)
    if raw is None:
        raw = questdb.build_db(toc)
    zones = questdb.Zones(toc)
    return questdb, questdb.DB(raw, zones), toc


def toc_identity(questdb, toc):
    st = os.stat(toc)
    meta = questdb.parse_toc(toc)
    return {"toc_path": toc, "toc_size": str(st.st_size),
            "toc_mtime": str(int(st.st_mtime)),
            "build_commit": meta.get("X-BUILD-COMMIT") or "",
            "build_time": meta.get("X-BUILD-TIME") or ""}


def ui_of(zones, area):
    seen = set()
    a = area
    while a is not None and a not in seen:
        seen.add(a)
        u = zones.area_to_ui.get(a)
        if u:
            return u
        a = zones.sub_to_parent.get(a)
    return None


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------

def borrow_table(db):
    """English title -> most frequent zh title among all NPCs that have both."""
    per = collections.defaultdict(collections.Counter)
    for eid in db.raw["Npc"]["ids"]:
        en = db.f("Npc", eid, "subName")
        zh = db.zh("Npc", eid, "subName")
        if isinstance(en, str) and en and isinstance(zh, str) and zh:
            per[en][zh] += 1
    out = {}
    for en, c in per.items():
        out[en] = sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    return out


def resolve_title(zh, en, hand, borrow):
    """-> (title_zh, title_src). title_zh holds the English title when no zh
    rendering exists (title_src 'en'), so a reader can always show title_zh."""
    if zh:
        return zh, "zh"
    if not en:
        return "", "none"
    if en in hand:
        return hand[en], "hand"
    if en in borrow:
        return borrow[en], "borrowed"
    return en, "en"


def load_hand_names(out_dir):
    maps, titles, sides, events = {}, {}, {}, {}
    for r in read_tsv(os.path.join(out_dir, "names_hand.tsv")):
        k = (r.get("key") or "").strip()
        v = (r.get("text_zh") or "").strip()
        if not k or not v:
            continue
        if r.get("kind") == "map":
            n = _int(k)
            if n is not None:
                maps[n] = v
        elif r.get("kind") == "title":
            titles[k] = v
        elif r.get("kind") == "side":
            sides[k] = v
        elif r.get("kind") == "event":
            n = _int(k)
            if n is not None:
                events[n] = v
    return maps, titles, sides, events


def apply_game_names(recs, entries, hand_titles):
    conflicts = []
    for row in recs:
        entry = entries.get(row["npc_id"])
        if entry is None:
            continue
        row["name_zh"], title = entry
        row["name_src"] = "game"
        manual = hand_titles.get(row["title_en"])
        if manual and manual != title:
            row["title_zh"], row["title_src"] = manual, "hand"
            conflicts.append((row["map_id"], row["npc_id"], manual, title))
        else:
            row["title_zh"], row["title_src"] = title, "game"
    return conflicts


def load_removed(out_dir):
    """removed_npcs.tsv (hand-kept, optional): rows the account owner took
    out of the menu. -> (exists, OrderedDict (map_id, npc_id) -> reason,
    list of notes about rows that could not be read)."""
    path = os.path.join(out_dir, REMOVED_FILE)
    listed = collections.OrderedDict()
    notes = []
    if not os.path.exists(path):
        return False, listed, notes
    for i, r in enumerate(read_tsv(path), 1):
        m = _int(r.get("map_id"))
        nid = _int(r.get("npc_id"))
        if m is None or nid is None:
            notes.append("row %d ignored (map_id %r, npc_id %r)" % (
                i, (r.get("map_id") or "").strip(), (r.get("npc_id") or "").strip()))
            continue
        listed[(m, nid)] = (r.get("reason") or "").strip()
    return True, listed, notes


def apply_removed(recs, listed):
    """Leave out every record whose (map_id, npc_id) is listed.
    -> (kept records, keys removed (sorted), listed keys not in recs)."""
    present = set((_int(r["map_id"]), _int(r["npc_id"])) for r in recs)
    kept = [r for r in recs if (_int(r["map_id"]), _int(r["npc_id"])) not in listed]
    done = sorted(k for k in listed if k in present)
    unknown = sorted(k for k in listed if k not in present)
    return kept, done, unknown


def _keys_text(keys):
    return ",".join("%d/%d" % k for k in keys)


def format_removed(done, unknown, notes):
    """The change-report section about removed_npcs.tsv."""
    lines = ["", "-- removed by %s (%d)" % (REMOVED_FILE, len(done))]
    by_map = collections.OrderedDict()
    for m, nid in done:
        by_map.setdefault(m, []).append(nid)
    for m, ids in by_map.items():
        lines.append("map %d: %d rows: %s" % (m, len(ids), ", ".join(str(n) for n in ids)))
    for m, nid in unknown:
        lines.append("note: %s lists map %d npc %d, not in the generated data (nothing removed)"
                     % (REMOVED_FILE, m, nid))
    for n in notes:
        lines.append("note: %s %s" % (REMOVED_FILE, n))
    return "\n".join(lines) + "\n"


def load_events():
    out = {}
    for r in read_tsv(os.path.join(NAV_DIR, "event_npcs.tsv")):
        n = _int(r.get("npc_id"))
        if n is not None:
            out[n] = (r.get("event") or "").strip() or "event"
    return out


def load_scales():
    out = {}
    for r in read_tsv(os.path.join(NAV_DIR, "scales.tsv")):
        m = _int(r.get("map"))
        try:
            out[m] = (float(r.get("sx")), float(r.get("sy")))
        except (TypeError, ValueError):
            pass
    return out


def load_ft():
    return read_tsv(os.path.join(FT_DIR, "service_npcs.tsv"))


def load_ft_zone_names():
    out = {}
    for r in read_tsv(os.path.join(FT_DIR, "zones.tsv")):
        m = _int(r.get("map_id"))
        if m and (r.get("zone_zh") or "").strip():
            out[m] = r["zone_zh"].strip()
    return out


def build_records(questdb, db, cats, hand_titles, events, ft_rows, districts,
                  side_words=None):
    """-> (records list, stats dict). Records are dicts keyed by NPCS_HEADER."""
    zones = db.zones
    borrow = borrow_table(db)
    stats = collections.Counter()
    recs = {}

    def make(eid, m, areas, pts, patrol, roles_extra=(), src="questie"):
        flags = int(db.f("Npc", eid, "npcFlags") or 0) if db.row("Npc", eid) else 0
        starts = ids_of(db.f("Npc", eid, "questStarts"))
        ends = ids_of(db.f("Npc", eid, "questEnds"))
        roles = questdb.npc_roles(flags)
        for r in roles_extra:
            if r not in roles:
                roles.append(r)
        if starts or ends:
            roles.append("quest")
        en_title = db.f("Npc", eid, "subName")
        en_title = en_title if isinstance(en_title, str) else ""
        zh_title = db.zh("Npc", eid, "subName")
        zh_title = zh_title if isinstance(zh_title, str) else ""
        title_zh, title_src = resolve_title(zh_title, en_title, hand_titles, borrow)
        name_zh = db.zh("Npc", eid) if db.row("Npc", eid) else ""
        name_en = db.en("Npc", eid) if db.row("Npc", eid) else ""
        pts = dedupe_points(pts)
        rec = {
            "map_id": m, "zone_ids": ";".join(str(a) for a in areas), "npc_id": eid,
            "name_zh": name_zh if isinstance(name_zh, str) else "",
            "name_src": "questie" if name_zh else "none",
            "name_en": name_en if isinstance(name_en, str) else "",
            "title_zh": title_zh, "title_en": en_title, "title_src": title_src,
            "npc_flags": flags, "roles": ",".join(roles),
            "cats": ",".join(cats.classify(roles, en_title)),
            "friendly": questdb.friendly_str(db.f("Npc", eid, "friendlyToFaction")),
            "min_level": db.f("Npc", eid, "minLevel"),
            "max_level": db.f("Npc", eid, "maxLevel"),
            "n_pos": len(pts),
            "x": fmt_num(pts[0][0]) if pts else "", "y": fmt_num(pts[0][1]) if pts else "",
            "positions": ";".join("%s,%s" % (fmt_num(a), fmt_num(b)) for a, b in pts),
            "patrol": 1 if patrol else 0,
            "quest_starts": ";".join(str(q) for q in starts),
            "quest_ends": ";".join(str(q) for q in ends),
            "event": events.get(eid, ""),
            "district": "", "subplace": "", "district_note": "", "src": src,
            "_pts": pts,
        }
        return rec

    for eid in db.raw["Npc"]["ids"]:
        if db.row("Npc", eid) is None:
            continue
        flags = int(db.f("Npc", eid, "npcFlags") or 0)
        starts = ids_of(db.f("Npc", eid, "questStarts"))
        ends = ids_of(db.f("Npc", eid, "questEnds"))
        if flags == 0 and not starts and not ends:
            continue
        stats["interactable"] += 1
        sp = spawn_points(db.f("Npc", eid, "spawns"))
        wp_areas = waypoint_areas(db.f("Npc", eid, "waypoints"))
        per_map = collections.OrderedDict()
        for area in sorted(sp):
            m = ui_of(zones, area)
            if m is None:
                continue
            e = per_map.setdefault(m, {"areas": [], "pts": [], "patrol": False})
            if area not in e["areas"]:
                e["areas"].append(area)
            e["pts"].extend(sp[area])
            if area in wp_areas:
                e["patrol"] = True
        # an NPC keeps a row only on maps where it has a position, unless it
        # has no position anywhere: then one row on its zoneID map (n_pos 0)
        with_pos = collections.OrderedDict((m, e) for m, e in per_map.items() if e["pts"])
        if with_pos:
            per_map = with_pos
            stats["with_position"] += 1
        else:
            zid = _int(db.f("Npc", eid, "zoneID"))
            m = ui_of(zones, zid) if zid else None
            if m is None and per_map:
                m = list(per_map)[0]
            if m is None:
                stats["no_map"] += 1
                continue
            areas = per_map[m]["areas"] if m in per_map else ([zid] if zid else [])
            per_map = collections.OrderedDict([(m, {"areas": areas, "pts": [], "patrol": False})])
            stats["no_position_row"] += 1
        for m, e in per_map.items():
            recs[(m, eid)] = make(eid, m, e["areas"], e["pts"], e["patrol"])

    # Forever Track: only positions Questie lacks on that map
    ft_by_key = collections.OrderedDict()
    for r in ft_rows:
        if r.get("kind") != "npc" or r.get("pos_src", "") == "questie":
            continue
        if r.get("category", "") not in FT_ROLE:
            # bosses, treasures, vignettes ...: not NPCs to walk to
            stats["ft_skipped_category"] += 1
            continue
        m = _int(r.get("map_id"))
        nid = _int(r.get("id"))
        if not m or nid is None:
            continue
        try:
            x, y = float(r.get("x")), float(r.get("y"))
        except (TypeError, ValueError):
            continue
        e = ft_by_key.setdefault((m, nid), {"row": r, "pts": [], "roles": [], "src": "ft"})
        e["pts"].append((x, y))
        ps = r.get("pos_src", "") or "ft_unverified"
        if ps not in FT_SRC_RANK:
            ps = "ft_unverified"
        if FT_SRC_RANK[ps] > FT_SRC_RANK[e["src"]]:
            e["src"] = ps
        role = FT_ROLE.get(r.get("category", ""))
        if role and role not in e["roles"]:
            e["roles"].append(role)
    for (m, nid), e in ft_by_key.items():
        old = recs.get((m, nid))
        if old is not None and old["n_pos"] > 0:
            continue
        r = e["row"]
        if db.row("Npc", nid) is not None:
            rec = make(nid, m, [], e["pts"], False, roles_extra=e["roles"], src=e["src"])
        else:
            roles = list(e["roles"])
            title_en = (r.get("description") or "").strip()
            title_zh, title_src = resolve_title("", title_en, hand_titles, borrow)
            pts = dedupe_points(e["pts"])
            rec = {
                "map_id": m, "zone_ids": "", "npc_id": nid,
                "name_zh": (r.get("name_zh") or "").strip(),
                "name_src": "ft" if (r.get("name_zh") or "").strip() else "none",
                "name_en": (r.get("name_en") or "").strip(),
                "title_zh": title_zh, "title_en": title_en, "title_src": title_src,
                "npc_flags": 0, "roles": ",".join(roles),
                "cats": ",".join(cats.classify(roles, title_en)),
                "friendly": "", "min_level": "", "max_level": "",
                "n_pos": len(pts), "x": fmt_num(pts[0][0]), "y": fmt_num(pts[0][1]),
                "positions": ";".join("%s,%s" % (fmt_num(a), fmt_num(b)) for a, b in pts),
                "patrol": 0, "quest_starts": "", "quest_ends": "",
                "event": events.get(nid, ""), "district": "", "subplace": "",
                "district_note": "", "src": e["src"], "_pts": pts,
            }
        if old is not None:
            rec["zone_ids"] = old["zone_ids"]
        recs[(m, nid)] = rec
        stats["ft_added" if old is None else "ft_filled"] += 1

    # rows without a position are kept only on maps that have positioned NPCs
    # (otherwise they land on 'Referenced dungeon area' maps nobody can walk)
    live_maps = set(k[0] for k, r in recs.items() if r["n_pos"] > 0)
    for k in [k for k, r in recs.items() if r["n_pos"] == 0 and k[0] not in live_maps]:
        del recs[k]
        stats["no_position_row"] -= 1
        stats["no_map"] += 1

    # districts (map 1453 only)
    if districts is not None:
        for (m, nid), rec in recs.items():
            if m != 1453:
                continue
            if rec["src"] in UNVERIFIED_SRC:
                # a converted position never checked in the game: do not file
                # the NPC under a district on its strength (point kept)
                rec["district"], rec["subplace"] = districts.nopos_key or "", ""
                rec["district_note"] = "unverified"
                continue
            d, sub, note = districts.assign(nid, rec["_pts"], side_words)
            rec["district"], rec["subplace"], rec["district_note"] = d, sub, note

    out = [recs[k] for k in sorted(recs)]
    stats["rows"] = len(out)
    stats["maps"] = len(set(k[0] for k in recs))
    return out, stats


def build_quests(db, recs):
    from_npcs = set()
    for r in recs:
        for col in ("quest_starts", "quest_ends"):
            for q in (r[col] or "").split(";"):
                if q:
                    from_npcs.add(int(q))
    rows = []
    for qid in sorted(from_npcs):
        if db.row("Quest", qid) is None:
            continue
        sb = db.f("Quest", qid, "startedBy")
        fb = db.f("Quest", qid, "finishedBy")
        name_zh = db.zh("Quest", qid)
        name_en = db.en("Quest", qid)
        rows.append({
            "quest_id": qid,
            "name_zh": name_zh if isinstance(name_zh, str) else "",
            "name_en": name_en if isinstance(name_en, str) else "",
            "quest_level": db.f("Quest", qid, "questLevel"),
            "required_level": db.f("Quest", qid, "requiredLevel"),
            "required_classes": db.f("Quest", qid, "requiredClasses") or "",
            "required_races": db.f("Quest", qid, "requiredRaces") or "",
            "start_npcs": ";".join(str(n) for n in ids_of(_lget(sb, 1))),
            "end_npcs": ";".join(str(n) for n in ids_of(_lget(fb, 1))),
        })
    return rows, len(from_npcs)


def build_maps(db, recs, hand_maps, ft_zone_names):
    zones = db.zones
    count = collections.Counter(r["map_id"] for r in recs)
    rows = []
    for m in sorted(count):
        zid = zones.ui_to_area.get(m)
        if zid is None:
            for r in recs:
                if r["map_id"] == m and r["zone_ids"]:
                    zid = _int(r["zone_ids"].split(";")[0])
                    break
        name_en = zones.ui_names.get(m) or (zones.area_names.get(zid, "") if zid else "")
        if m in CITY_MAPS:
            kind = "city"
        elif m in BATTLEGROUND_MAPS:
            kind = "battleground"
        elif m in CONTINENT_MAPS:
            kind = "continent"
        else:
            kind = "zone"
        walk = os.path.exists(os.path.join(NAV_DIR, str(m), "targets.tsv"))
        rows.append({"map_id": m, "zone_id": zid if zid is not None else "",
                     "name_en": name_en, "name_zh": hand_maps.get(m) or ft_zone_names.get(m, ""),
                     "n_npcs": count[m], "kind": kind, "has_walk_data": 1 if walk else 0})
    return rows


# ---------------------------------------------------------------------------
# change report
# ---------------------------------------------------------------------------

def _first_xy(r):
    try:
        return float(r.get("x")), float(r.get("y"))
    except (TypeError, ValueError):
        return None


def compare_npcs(old_rows, new_rows, scales):
    """-> dict of lists: added, removed, moved, renamed, retitled, roles,
    district (each item a tuple starting with (map_id, npc_id))."""
    def key(r):
        return (_int(r.get("map_id")), _int(r.get("npc_id")))
    old = dict((key(r), r) for r in old_rows)
    new = dict((key(r), r) for r in new_rows)
    res = collections.OrderedDict((k, []) for k in
                                  ("added", "removed", "moved", "positions", "renamed",
                                   "retitled", "roles", "cats", "district", "quests",
                                   "other"))
    for k in sorted(set(new) - set(old)):
        res["added"].append((k, new[k]))
    for k in sorted(set(old) - set(new)):
        res["removed"].append((k, old[k]))
    for k in sorted(set(old) & set(new)):
        a, b = old[k], new[k]
        pa, pb = _first_xy(a), _first_xy(b)
        if pa and pb:
            sc = scales.get(k[0])
            if sc:
                d = math.hypot((pa[0] - pb[0]) * sc[0], (pa[1] - pb[1]) * sc[1])
                if d > MOVED_YD:
                    res["moved"].append((k, b, "%.1f yd" % d, pa, pb))
            else:
                d = math.hypot(pa[0] - pb[0], pa[1] - pb[1])
                if d > MOVED_UNITS_FALLBACK:
                    res["moved"].append((k, b, "%.2f units" % d, pa, pb))
        elif bool(pa) != bool(pb):
            res["moved"].append((k, b, "position %s" % ("gained" if pb else "lost"), pa, pb))
        if not res["moved"] or res["moved"][-1][0] != k:
            why = _positions_change(a, b, scales.get(k[0]))
            if why:
                res["positions"].append((k, b, why))
        if a.get("name_zh") != b.get("name_zh") or a.get("name_en") != b.get("name_en"):
            res["renamed"].append((k, b, a.get("name_zh", ""), a.get("name_en", "")))
        if a.get("title_zh") != b.get("title_zh") or a.get("title_en") != b.get("title_en"):
            res["retitled"].append((k, b, a.get("title_zh", ""), a.get("title_en", "")))
        if a.get("roles") != b.get("roles"):
            res["roles"].append((k, b, a.get("roles", "")))
        if a.get("cats") != b.get("cats"):
            res["cats"].append((k, b, a.get("cats", "")))
        if a.get("district") != b.get("district"):
            res["district"].append((k, b, a.get("district", "")))
        if (_idset(a.get("quest_starts")) != _idset(b.get("quest_starts"))
                or _idset(a.get("quest_ends")) != _idset(b.get("quest_ends"))):
            res["quests"].append((k, b, a.get("quest_starts", ""), a.get("quest_ends", "")))
        other = [c for c in ("event", "friendly", "patrol", "src", "subplace", "district_note")
                 if (a.get(c) or "") != (b.get(c) or "")]
        if other:
            res["other"].append((k, b, ", ".join("%s %r -> %r" % (c, a.get(c) or "", b.get(c) or "")
                                                 for c in other)))
    return res


def _idset(s):
    return set(t for t in (s or "").split(";") if t)


def _points(r):
    out = []
    for p in (r.get("positions") or "").split(";"):
        if "," in p:
            try:
                a, b = p.split(",", 1)
                out.append((float(a), float(b)))
            except ValueError:
                pass
    return out


def _positions_change(a, b, scale):
    """Text when the position lists differ beyond the move rule (other
    points than the first, or a different count), else ''."""
    pa, pb = _points(a), _points(b)
    if not pa and not pb:
        return ""
    if len(pa) != len(pb):
        return "%d -> %d points" % (len(pa), len(pb))

    def dist(p, q):
        if scale:
            return math.hypot((p[0] - q[0]) * scale[0], (p[1] - q[1]) * scale[1])
        return math.hypot(p[0] - q[0], p[1] - q[1])
    lim = MOVED_YD if scale else MOVED_UNITS_FALLBACK
    moved = sum(1 for q in pb if min(dist(p, q) for p in pa) > lim)
    if moved:
        return "%d of %d points moved" % (moved, len(pb))
    return ""


def format_report(res, old_info, new_info, had_old):
    lines = []
    lines.append("npcmenu change report, built %s" % new_info.get("built_at", ""))
    if not had_old:
        lines.append("first build: no previous npcs.tsv to compare with")
        return "\n".join(lines) + "\n"
    lines.append("previous build: %s commit %s; this build: commit %s" % (
        old_info.get("built_at", "?"), old_info.get("build_commit", "?")[:8],
        new_info.get("build_commit", "?")[:8]))
    lines.append("summary: " + ", ".join("%s %d" % (k, len(v)) for k, v in res.items()))

    def nm(r):
        return "%s %s" % (r.get("name_zh") or "", r.get("name_en") or "")

    for k, items in res.items():
        if not items:
            continue
        lines.append("")
        lines.append("-- %s (%d)" % (k, len(items)))
        for it in items:
            (m, nid), r = it[0], it[1]
            if k in ("added", "removed"):
                lines.append("%s\t%s\t%s\t%s,%s" % (m, nid, nm(r), r.get("x", ""), r.get("y", "")))
            elif k == "moved":
                lines.append("%s\t%s\t%s\t%s\t%s -> %s" % (m, nid, nm(r), it[2], it[3], it[4]))
            elif k == "renamed":
                lines.append("%s\t%s\t%s %s -> %s" % (m, nid, it[2], it[3], nm(r)))
            elif k == "retitled":
                lines.append("%s\t%s\t%s\t%s / %s -> %s / %s" % (
                    m, nid, nm(r), it[2], it[3], r.get("title_zh", ""), r.get("title_en", "")))
            elif k == "roles":
                lines.append("%s\t%s\t%s\t%s -> %s" % (m, nid, nm(r), it[2], r.get("roles", "")))
            elif k == "cats":
                lines.append("%s\t%s\t%s\t%s -> %s" % (m, nid, nm(r), it[2], r.get("cats", "")))
            elif k == "district":
                lines.append("%s\t%s\t%s\t%s -> %s" % (m, nid, nm(r), it[2], r.get("district", "")))
            elif k == "positions":
                lines.append("%s\t%s\t%s\t%s" % (m, nid, nm(r), it[2]))
            elif k == "quests":
                lines.append("%s\t%s\t%s\tstarts %s -> %s; ends %s -> %s" % (
                    m, nid, nm(r), it[2], r.get("quest_starts", ""), it[3], r.get("quest_ends", "")))
            elif k == "other":
                lines.append("%s\t%s\t%s\t%s" % (m, nid, nm(r), it[2]))
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# build_info / check
# ---------------------------------------------------------------------------

def read_info(path):
    out = {}
    if not os.path.exists(path):
        return out
    with io.open(path, "r", encoding="utf-8-sig") as f:
        for ln in f:
            ln = ln.rstrip("\r\n")
            if "=" in ln and not ln.startswith("#"):
                k, v = ln.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def format_info(info):
    keys = ["builder_version", "built_at", "toc_path", "toc_size", "toc_mtime",
            "build_commit", "build_time"]
    lines = ["# npcmenu_build.py output; --check compares toc_size, toc_mtime and "
             "build_commit with the installed Questie file, and the hand_* stamps "
             "with the hand-maintained inputs"]
    for k in keys:
        lines.append("%s=%s" % (k, info.get(k, "")))
    for k in sorted(info):
        if k not in keys:
            lines.append("%s=%s" % (k, info[k]))
    return "\n".join(lines) + "\n"


def hand_stamp(path):
    """'<size>:<sha1>' of a hand-maintained input, or 'missing'."""
    import hashlib
    try:
        with open(path, "rb") as f:
            b = f.read()
    except (IOError, OSError):
        return "missing"
    return "%d:%s" % (len(b), hashlib.sha1(b).hexdigest())


def check_installed(out_dir, toc=None, quiet=False):
    """0 = build_info matches the installed TOC, 1 = it does not, 2 = cannot tell."""
    info = npcmenu_store.read_set(out_dir, lambda folder: read_info(folder / "build_info.txt"))
    if not info:
        say("check: no build_info.txt in %s (never built)" % out_dir, quiet)
        return 2
    sys.path.insert(0, HERE)
    import questdb
    toc = toc or info.get("toc_path") or questdb.DEFAULT_TOC
    if not os.path.exists(toc):
        say("check: Questie file not found: %s" % (toc or navhome.NO_GAME), quiet)
        return 2
    now = toc_identity(questdb, toc)
    diffs = [k for k in ("toc_size", "toc_mtime", "build_commit")
             if (info.get(k) or "") != (now.get(k) or "")]
    if diffs:
        for k in diffs:
            say("check: %s differs: built from %s, installed %s" % (k, info.get(k), now.get(k)), quiet)
        say("check: the menu data is older than the installed Questie; run npcmenu_build.py", quiet)
        return 1
    for key, stamp in questdb.zone_stamps(questdb.zone_sources(toc)).items():
        if info.get(key) != stamp:
            say("check: zone source changed or was not recorded: " + key[5:], quiet)
            return 1
    hdiff = []
    cache_stamp = npcmenu_wdb.load(toc)[1]
    if cache_stamp != info.get("creature_cache_sha256", "unavailable"):
        say("check: creature cache differs from the last build", quiet)
        return 1
    for fn in HAND_FILES:
        k = "hand_" + fn
        if k in info and info[k] != hand_stamp(os.path.join(out_dir, fn)):
            hdiff.append(fn)
    # removed_npcs.tsv: stamped only when it existed at build time, so a list
    # added after the build counts as a change too
    rstamp = hand_stamp(os.path.join(out_dir, REMOVED_FILE))
    if info.get("hand_" + REMOVED_FILE, "missing") != rstamp:
        hdiff.append(REMOVED_FILE)
    if hdiff:
        say("check: hand-maintained input changed after the build: %s; run npcmenu_build.py"
            % ", ".join(hdiff), quiet)
        return 1
    say("check: menu data matches the installed Questie (commit %s, built %s)" % (
        now["build_commit"][:8], info.get("built_at", "?")), quiet)
    return 0


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def validate_tables(stage, info):
    npcs = read_tsv(stage / "npcs.tsv")
    quests = read_tsv(stage / "quests.tsv")
    maps = read_tsv(stage / "maps.tsv")
    counts = collections.Counter(r["map_id"] for r in npcs)
    listed = {r["map_id"]: int(r["n_npcs"]) for r in maps}
    if (len(npcs) != int(info["npc_rows"]) or len(maps) != int(info["maps"])
            or len(quests) != int(info["quests"]) or len(listed) != len(maps)
            or dict(counts) != listed or len({(r["map_id"], r["npc_id"]) for r in npcs}) != len(npcs)
            or len({r["quest_id"] for r in quests}) != len(quests)):
        raise ValueError("inconsistent staged NPC, quest or map table")


def build(out_dir=OUT_DIR, toc=None, use_ft=True, quiet=False):
    os.makedirs(out_dir, exist_ok=True)
    cat_rows = read_tsv(os.path.join(out_dir, "categories.tsv"))
    if not cat_rows:
        raise SystemExit("categories.tsv missing or empty in %s" % out_dir)
    cats = Categories(cat_rows)
    drows = read_tsv(os.path.join(out_dir, "districts_1453.tsv"))
    districts = None
    if drows:
        districts = Districts(drows, read_tsv(os.path.join(out_dir, "district_overrides_1453.tsv")))
        for nid, (d, _) in districts.overrides.items():
            if d not in districts.keys:
                say("warning: override %d -> unknown district key %r (ignored)" % (nid, d), quiet)
    else:
        say("warning: districts_1453.tsv missing; districts left empty", quiet)
    hand_maps, hand_titles, side_words, hand_events = load_hand_names(out_dir)

    questdb, db, toc = load_questdb(toc, quiet)
    ident = toc_identity(questdb, toc)
    events = dict(hand_events)
    events.update(load_events())   # the walking programs' list wins
    recs, stats = build_records(questdb, db, cats, hand_titles, events,
                                load_ft() if use_ft else [], districts, side_words)
    has_removed, removed_listed, removed_notes = load_removed(out_dir)
    removed_done, removed_unknown = [], []
    if has_removed:
        recs, removed_done, removed_unknown = apply_removed(recs, removed_listed)
    entries, cache_stamp, cache_error = npcmenu_wdb.load(toc)
    if cache_error:
        say("note: creature cache unavailable (%s); using existing translations" % cache_error, quiet)
    conflicts = apply_game_names(recs, entries, hand_titles)
    quests, n_qref = build_quests(db, recs)
    maps = build_maps(db, recs, hand_maps, load_ft_zone_names())

    info = dict(ident)
    # Stamp the exact byte strings parsed for this build. Synthetic callers
    # that supply precomputed rows have no Zones instance.
    if db is not None:
        info.update(db.zones.source_stamps)
    else:
        info.update(quest_sources.zone_stamps(quest_sources.zone_sources(toc)))
    info["builder_version"] = BUILDER_VERSION
    info["creature_cache_sha256"] = cache_stamp
    info["creature_cache_ids"] = str(len(entries))
    info["built_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    info["npc_rows"] = str(len(recs))
    info["maps"] = str(len(maps))
    info["quests"] = str(len(quests))
    info["quest_ids_referenced"] = str(n_qref)
    for k in ("interactable", "with_position", "no_position_row", "no_map",
              "ft_added", "ft_filled", "ft_skipped_category"):
        info["npcs_" + k] = str(stats.get(k, 0))
    for fn in HAND_FILES:
        info["hand_" + fn] = hand_stamp(os.path.join(out_dir, fn))
    if has_removed:
        info["hand_" + REMOVED_FILE] = hand_stamp(os.path.join(out_dir, REMOVED_FILE))
        info["removed_by_list"] = "%d:%s" % (len(removed_done), _keys_text(removed_done))
        if removed_unknown:
            info["removed_list_unknown"] = "%d:%s" % (len(removed_unknown),
                                                      _keys_text(removed_unknown))
    s1453 = [r for r in recs if r["map_id"] == 1453]
    info["rows_1453"] = str(len(s1453))
    dc = collections.Counter(r["district"] for r in s1453)
    info["districts_1453"] = ",".join("%s:%d" % kv for kv in sorted(dc.items()))

    with npcmenu_store.publication(out_dir) as stage:
        npcs_path = os.path.join(out_dir, "npcs.tsv")
        had_old = os.path.exists(npcs_path)
        res = compare_npcs(read_tsv(npcs_path), [dict((h, cell(r.get(h))) for h in NPCS_HEADER) for r in recs],
                           load_scales())
        report = format_report(res, read_info(os.path.join(out_dir, "build_info.txt")), info, had_old)
        if conflicts:
            report += "\nHand titles retained over the game cache (map, NPC, hand, game):\n"
            report += "".join("%s\t%s\t%s\t%s\n" % item for item in conflicts)
        if has_removed:
            report += format_removed(removed_done, removed_unknown, removed_notes)

        write_tsv(str(stage / "npcs.tsv"), NPCS_HEADER, recs)
        write_tsv(str(stage / "quests.tsv"), QUESTS_HEADER, quests)
        write_tsv(str(stage / "maps.tsv"), MAPS_HEADER, maps)
        write_text(str(stage / "change_report.txt"), report)
        write_text(str(stage / "build_info.txt"), format_info(info))
        validate_tables(stage, info)
        if had_old:
            with open(npcs_path, "rb") as f:
                old_bytes = f.read()
            if old_bytes != (stage / "npcs.tsv").read_bytes() or not os.path.exists(os.path.join(out_dir, "npcs_prev.tsv")):
                (stage / "npcs_prev.tsv").write_bytes(old_bytes)

    say("npcmenu: %d NPC rows on %d maps, %d quests (Questie commit %s)" % (
        len(recs), len(maps), len(quests), ident["build_commit"][:8]), quiet)
    say("npcmenu: interactable %d, with position %d, rows without position %d, "
        "no map %d, Forever Track added %d / filled %d" % (
            stats["interactable"], stats["with_position"], stats["no_position_row"],
            stats["no_map"], stats["ft_added"], stats["ft_filled"]), quiet)
    say("npcmenu: Stormwind %d rows; districts %s" % (len(s1453), info["districts_1453"]), quiet)
    if has_removed:
        say("npcmenu: %s removed %d rows: %s" % (REMOVED_FILE, len(removed_done),
                                                 _keys_text(removed_done) or "-"), quiet)
        for m, nid in removed_unknown:
            say("npcmenu: note: %s lists map %d npc %d, not in the generated data"
                % (REMOVED_FILE, m, nid), quiet)
        for n in removed_notes:
            say("npcmenu: note: %s %s" % (REMOVED_FILE, n), quiet)
    if had_old:
        say("npcmenu: changes against the previous npcs.tsv: " +
            ", ".join("%s %d" % (k, len(v)) for k, v in res.items()), quiet)
    else:
        say("npcmenu: first build, no previous npcs.tsv", quiet)
    say("npcmenu: written to %s (details in change_report.txt)" % out_dir, quiet)
    return recs, quests, maps, res


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the NPC menu data set (data/npcmenu).")
    ap.add_argument("--check", action="store_true",
                    help="compare build_info.txt with the installed Questie file and exit")
    ap.add_argument("--toc", default=None, help="Questie TOC file (default: questdb.DEFAULT_TOC)")
    ap.add_argument("--out", default=OUT_DIR, help="output folder (default data/npcmenu)")
    ap.add_argument("--no-ft", action="store_true", help="do not merge Forever Track positions")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    if a.check:
        return check_installed(a.out, a.toc, a.quiet)
    build(a.out, a.toc, not a.no_ft, a.quiet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
