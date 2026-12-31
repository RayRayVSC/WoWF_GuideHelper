#!/usr/bin/env python3
"""questdb.py - offline reader for the QuestieDB baked database (read only).

Decodes QuestieDB_Forever.toc ("baked mode": the whole DB lives in TOC metadata
lines "## X-<Key>: <value>"), including the zhTW localization blocks, and offers
search / dump / per-zone export commands.

Format (mirrors QuestieDB src/read/baked.lua, src/l10n/overlay.lua):
  value "~N~"            -> chunk header, real value = <Key>-1 .. <Key>-N joined
  X-<Type>-IDS           -> base64 -> zlib -> CBOR list of ids (ascending)
  X-<Type>-<id>-S        -> base64 -> CBOR map: scalar fields + 'p' table-presence mask
  X-<Type>-<id>-<field>  -> base64 -> CBOR table field (present when bit 2^(field-1) of p)
  X-l10n-zhTW-<Type>     -> base64 -> zlib -> CBOR list of columns; column[pos] aligned
                            with the ascending id list (Quest: 1 name, 2 objectivesText;
                            Npc: 1 name, 2 subName; Item/Object: 1 name)

Usage:
  python questdb.py find <text> [--out f]
  python questdb.py find --file names.txt [--out f]
  python questdb.py npc|quest|object|item <id> [--out f]
  python questdb.py zone <areaId> [--out f]
  python questdb.py export <areaId> <outdir>
Common: --toc <path>, --no-cache
Nothing is ever written next to the TOC; the cache lives in wowhelper/data/.
"""

import argparse
import base64
import hashlib
import json
import os
import pickle
import re
import struct
import sys
import zlib

import navhome

CLIENT = navhome.client_dir()        # the game's own folder, "" when nobody knows it
DEFAULT_TOC = CLIENT and os.path.join(CLIENT, "Interface", "AddOns", "QuestieDB", "QuestieDB_Forever.toc")
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(HERE, "data")
CACHE_VERSION = 4

# ---------------------------------------------------------------------------
# Field metadata (from QuestieDB src/meta/*Meta.lua)
# ---------------------------------------------------------------------------

FIELDS = {
    "Npc": ["name", "minLevelHealth", "maxLevelHealth", "minLevel", "maxLevel", "rank",
            "spawns", "waypoints", "zoneID", "questStarts", "questEnds", "factionID",
            "friendlyToFaction", "subName", "npcFlags"],
    "Quest": ["name", "startedBy", "finishedBy", "requiredLevel", "questLevel",
              "requiredRaces", "requiredClasses", "objectivesText", "triggerEnd",
              "objectives", "sourceItemId", "preQuestGroup", "preQuestSingle",
              "childQuests", "inGroupWith", "exclusiveTo", "zoneOrSort", "requiredSkill",
              "requiredMinRep", "requiredMaxRep", "requiredSourceItems", "nextQuestInChain",
              "questFlags", "specialFlags", "parentQuest", "reputationReward",
              "breadcrumbForQuestId", "breadcrumbs", "extraObjectives", "requiredSpell",
              "requiredSpecialization", "requiredMaxLevel", "availableUntilCompleted",
              "availableStartingWith", "requiredRanks", "disabledByQuest"],
    "Object": ["name", "questStarts", "questEnds", "spawns", "zoneID", "factionID",
               "waypoints"],
    "Item": ["name", "npcDrops", "objectDrops", "itemDrops", "startQuest", "questRewards",
             "flags", "foodType", "itemLevel", "requiredLevel", "ammoType", "class",
             "subClass", "vendors", "relatedQuests", "teachesSpell"],
}
TABLE_FIELDS = {
    "Npc": {7, 8, 10, 11},
    "Quest": {2, 3, 8, 9, 10, 12, 13, 14, 15, 16, 18, 19, 20, 21, 26, 28, 29, 35},
    "Object": {2, 3, 4, 7},
    "Item": {2, 3, 4, 6, 14, 15},
}
CONSTANTS = {"Npc": {2: 0, 3: 1}}
L10N_COLUMNS = {
    "Quest": ["name", "objectivesText"],
    "Npc": ["name", "subName"],
    "Item": ["name"],
    "Object": ["name"],
}
TYPES = ["Quest", "Npc", "Object", "Item"]

# npcFlags for the Forever flavor: QuestieDB src/corrections/enum/expansions.lua,
# constants.byExpansion.Forever.npcFlags
NPC_FLAGS = [
    (1, "gossip"), (2, "questgiver"), (4, "vendor"), (8, "flightmaster"),
    (16, "trainer"), (32, "spirithealer"), (64, "spiritguide"), (128, "innkeeper"),
    (256, "banker"), (512, "petitioner"), (1024, "tabard"), (2048, "battlemaster"),
    (4096, "auctioneer"), (8192, "stablemaster"), (16384, "repair"),
    (33554432, "barber"), (536870912, "transmogrifier"),
]
SERVICE_ROLES = {"vendor", "repair", "trainer", "flightmaster", "innkeeper",
                 "banker", "stablemaster", "auctioneer"}

# ---------------------------------------------------------------------------
# Minimal CBOR decoder (RFC 8949 subset)
# ---------------------------------------------------------------------------


class CBORError(Exception):
    pass


class _Break(object):
    pass


_BREAK = _Break()


class CBORTag(object):
    def __init__(self, tag, value):
        self.tag = tag
        self.value = value

    def __repr__(self):
        return "CBORTag(%d, %r)" % (self.tag, self.value)


def _half_to_float(h):
    s = (h >> 15) & 1
    e = (h >> 10) & 0x1F
    m = h & 0x3FF
    if e == 0:
        v = m * 2.0 ** -24
    elif e == 31:
        v = float("nan") if m else float("inf")
    else:
        v = (1 + m / 1024.0) * 2.0 ** (e - 15)
    return -v if s else v


def cbor_loads(data):
    pos = [0]
    n = len(data)

    def need(k):
        if pos[0] + k > n:
            raise CBORError("truncated CBOR at %d" % pos[0])

    def read_arg(ai):
        if ai < 24:
            return ai
        if ai == 24:
            need(1)
            v = data[pos[0]]
            pos[0] += 1
            return v
        if ai == 25:
            need(2)
            v = struct.unpack(">H", data[pos[0]:pos[0] + 2])[0]
            pos[0] += 2
            return v
        if ai == 26:
            need(4)
            v = struct.unpack(">I", data[pos[0]:pos[0] + 4])[0]
            pos[0] += 4
            return v
        if ai == 27:
            need(8)
            v = struct.unpack(">Q", data[pos[0]:pos[0] + 8])[0]
            pos[0] += 8
            return v
        if ai == 31:
            return None  # indefinite
        raise CBORError("bad additional info %d" % ai)

    def item():
        need(1)
        ib = data[pos[0]]
        pos[0] += 1
        mt = ib >> 5
        ai = ib & 0x1F
        if mt == 7:
            if ai == 31:
                return _BREAK
            if ai == 25:
                need(2)
                v = _half_to_float(struct.unpack(">H", data[pos[0]:pos[0] + 2])[0])
                pos[0] += 2
                return v
            if ai == 26:
                need(4)
                v = struct.unpack(">f", data[pos[0]:pos[0] + 4])[0]
                pos[0] += 4
                return v
            if ai == 27:
                need(8)
                v = struct.unpack(">d", data[pos[0]:pos[0] + 8])[0]
                pos[0] += 8
                return v
            sv = read_arg(ai)
            if sv == 20:
                return False
            if sv == 21:
                return True
            if sv in (22, 23):
                return None
            return ("simple", sv)
        arg = read_arg(ai)
        if mt == 0:
            return arg
        if mt == 1:
            return -1 - arg
        if mt in (2, 3):
            if arg is None:
                parts = []
                while True:
                    p = item()
                    if p is _BREAK:
                        break
                    parts.append(p)
                if mt == 2:
                    parts = [p.encode("utf-8") if isinstance(p, str) else p for p in parts]
                    joined = b"".join(parts)
                    try:
                        return joined.decode("utf-8")
                    except UnicodeDecodeError:
                        return joined
                return "".join(parts)
            need(arg)
            raw = data[pos[0]:pos[0] + arg]
            pos[0] += arg
            if mt == 2:
                # Lua strings are serialized as CBOR byte strings; this DB holds
                # no binary blobs, so treat valid UTF-8 as text.
                try:
                    return bytes(raw).decode("utf-8")
                except UnicodeDecodeError:
                    return bytes(raw)
            return raw.decode("utf-8", errors="replace")
        if mt == 4:
            out = []
            if arg is None:
                while True:
                    v = item()
                    if v is _BREAK:
                        break
                    out.append(v)
            else:
                for _ in range(arg):
                    out.append(item())
            return out
        if mt == 5:
            out = {}
            if arg is None:
                while True:
                    k = item()
                    if k is _BREAK:
                        break
                    out[_hashable(k)] = item()
            else:
                for _ in range(arg):
                    k = item()
                    out[_hashable(k)] = item()
            return out
        if mt == 6:
            v = item()
            if arg in (2, 3) and isinstance(v, bytes):  # bignums
                num = int.from_bytes(v, "big")
                return num if arg == 2 else -1 - num
            return CBORTag(arg, v)
        raise CBORError("unknown major type")

    v = item()
    return v


def _hashable(k):
    if isinstance(k, list):
        return tuple(k)
    if isinstance(k, float) and k.is_integer():
        return int(k)
    return k


# ---------------------------------------------------------------------------
# Lua-ish table helpers (CBOR from Lua: arrays may come as lists or int maps)
# ---------------------------------------------------------------------------


def lget(t, i):
    """1-based Lua index into a list or int-keyed dict."""
    if t is None:
        return None
    if isinstance(t, list):
        return t[i - 1] if 0 < i <= len(t) else None
    if isinstance(t, dict):
        return t.get(i)
    return None


def lvalues(t):
    """Values of a Lua array (list or dict), in index order, skipping None."""
    if t is None:
        return []
    if isinstance(t, list):
        return [v for v in t if v is not None]
    if isinstance(t, dict):
        return [t[k] for k in sorted(t, key=lambda x: (not isinstance(x, int), x))
                if t[k] is not None]
    return [t]


def jsonable(v):
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    if isinstance(v, bytes):
        return base64.b64encode(v).decode("ascii")
    if isinstance(v, CBORTag):
        return {"tag": v.tag, "value": jsonable(v.value)}
    if isinstance(v, float):
        return round(v, 4)
    return v


# ---------------------------------------------------------------------------
# TOC parsing and database decoding
# ---------------------------------------------------------------------------

LINE_RE = re.compile(r"^## (X-[^:]+): ?(.*)$")
CHUNK_RE = re.compile(r"^~(\d+)~$")


def parse_toc(path):
    meta = {}
    with open(path, "rb") as f:
        for raw in f:
            if not raw.startswith(b"## X-"):
                continue
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            m = LINE_RE.match(line)
            if m:
                meta[m.group(1)] = m.group(2).strip()
    return meta


def get_stored(meta, key):
    v = meta.get(key)
    if v is None:
        return None
    m = CHUNK_RE.match(v)
    if not m:
        return v
    parts = []
    for i in range(1, int(m.group(1)) + 1):
        p = meta.get("%s-%d" % (key, i))
        if p is None:
            raise CBORError("missing chunk %s-%d" % (key, i))
        parts.append(p)
    return "".join(parts)


def b64(s):
    s = s.strip()
    return base64.b64decode(s + "=" * (-len(s) % 4))


def decode_compressed(s):
    return cbor_loads(zlib.decompress(b64(s)))


def decode_plain(s):
    return cbor_loads(b64(s))


def build_db(toc):
    meta = parse_toc(toc)
    db = {"version": CACHE_VERSION, "errors": [], "header": {}}
    for k in ("X-Flavor", "X-Mode", "X-BUILD-COMMIT", "X-BUILD-TIME", "X-Contract-Version",
              "X-l10n-Version"):
        db["header"][k] = meta.get(k)
    for typ in TYPES:
        prefix = "X-%s-" % typ
        ids = decode_compressed(get_stored(meta, prefix + "IDS"))
        ids = [int(x) for x in lvalues(ids)]
        rows = {}
        for eid in ids:
            s = get_stored(meta, "%s%d-S" % (prefix, eid))
            if s is None:
                continue
            try:
                srow = decode_plain(s)
            except Exception as e:  # noqa
                db["errors"].append("%s %d scalar: %s" % (typ, eid, e))
                continue
            if not isinstance(srow, dict):
                srow = {}
            row = {}
            pmask = srow.get("p", 0) or 0
            for k, v in srow.items():
                if isinstance(k, int) and k not in CONSTANTS.get(typ, {}):
                    row[k] = v
            for fi in sorted(TABLE_FIELDS[typ]):
                if (int(pmask) >> (fi - 1)) & 1:
                    ts = get_stored(meta, "%s%d-%d" % (prefix, eid, fi))
                    if ts is None:
                        continue
                    try:
                        row[fi] = decode_plain(ts)
                    except Exception as e:  # noqa
                        db["errors"].append("%s %d field %d: %s" % (typ, eid, fi, e))
            rows[eid] = row
        # zhTW localization block
        zh = {}
        key = "X-l10n-zhTW-%s" % typ
        enc = get_stored(meta, key)
        if enc:
            try:
                block = decode_compressed(enc)
                for ci, cname in enumerate(L10N_COLUMNS[typ], start=1):
                    col = lget(block, ci)
                    if col is None:
                        continue
                    for pos, eid in enumerate(ids, start=1):
                        v = lget(col, pos)
                        if v is not None:
                            zh.setdefault(eid, {})[cname] = v
            except Exception as e:  # noqa
                db["errors"].append("l10n %s: %s" % (typ, e))
        else:
            db["errors"].append("l10n block %s missing" % key)
        db[typ] = {"ids": ids, "rows": rows, "zh": zh}
    return db


def load_db(toc, use_cache=True):
    if not toc:
        raise SystemExit("questdb: where is the game? Give --toc <...QuestieDB_Forever.toc>, or " + navhome.NO_GAME)
    st = os.stat(toc)
    stamp = "%d_%d" % (st.st_size, int(st.st_mtime))
    cache = os.path.join(CACHE_DIR, "questdb_cache_%s.pickle" % stamp)
    if use_cache and os.path.exists(cache):
        try:
            with open(cache, "rb") as f:
                db = pickle.load(f)
            if db.get("version") == CACHE_VERSION:
                return db
        except Exception:  # noqa
            pass
    sys.stderr.write("parsing %s (first run, may take a while)...\n" % toc)
    db = build_db(toc)
    if use_cache:
        os.makedirs(CACHE_DIR, exist_ok=True)
        for fn in os.listdir(CACHE_DIR):
            if fn.startswith("questdb_cache_") and fn.endswith(".pickle"):
                try:
                    os.remove(os.path.join(CACHE_DIR, fn))
                except OSError:
                    pass
        with open(cache, "wb") as f:
            pickle.dump(db, f, protocol=pickle.HIGHEST_PROTOCOL)
    return db


# ---------------------------------------------------------------------------
# Zone support files
# ---------------------------------------------------------------------------

def _support_dir(toc):
    return os.path.join(os.path.dirname(toc), "support", "Forever", "Zones")


def zone_sources(toc):
    sources = {}
    for name in ("areaIdToUiMapId.lua", "uiMapIdToAreaId.lua", "subZoneToParentZone.lua"):
        try:
            with open(os.path.join(_support_dir(toc), name), "rb") as f:
                sources[name] = f.read()
        except FileNotFoundError:
            sources[name] = None
    return sources


def zone_stamps(sources):
    return {"zone_" + name: hashlib.sha256(data).hexdigest() if data is not None else "missing"
            for name, data in sources.items()}


def _parse_int_map(data):
    out = {}
    names = {}
    if data is None:
        return out, names
    rx = re.compile(r"\[(\d+)\]\s*=\s*(\d+)\s*,?\s*(?:--\s*(.*))?$")
    for line in data.decode("utf-8", errors="replace").splitlines():
        m = rx.search(line.strip())
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            out[a] = b  # later (override) entries win
            if m.group(3):
                names[a] = m.group(3).strip()
    return out, names


class Zones(object):
    def __init__(self, toc):
        sources = zone_sources(toc)
        self.source_stamps = zone_stamps(sources)
        self.area_to_ui, self.area_names = _parse_int_map(sources["areaIdToUiMapId.lua"])
        self.ui_to_area, self.ui_names = _parse_int_map(sources["uiMapIdToAreaId.lua"])
        self.sub_to_parent, sub_names = _parse_int_map(sources["subZoneToParentZone.lua"])
        for k, v in sub_names.items():
            self.area_names.setdefault(k, v)

    def family(self, area):
        """area id plus every sub-area mapped to it."""
        fam = {area}
        changed = True
        while changed:
            changed = False
            for sub, par in self.sub_to_parent.items():
                if par in fam and sub not in fam:
                    fam.add(sub)
                    changed = True
        ui = self.area_to_ui.get(area)
        if ui:
            for a, u in self.area_to_ui.items():
                if u == ui:
                    fam.add(a)
        return fam

    def name(self, area):
        return self.area_names.get(area, "")


# ---------------------------------------------------------------------------
# Entity accessors
# ---------------------------------------------------------------------------

class DB(object):
    def __init__(self, raw, zones):
        self.raw = raw
        self.zones = zones

    def row(self, typ, eid):
        return self.raw[typ]["rows"].get(eid)

    def f(self, typ, eid, name):
        row = self.row(typ, eid)
        if row is None:
            return None
        idx = FIELDS[typ].index(name) + 1
        if idx in CONSTANTS.get(typ, {}):
            return CONSTANTS[typ][idx]
        return row.get(idx)

    def zh(self, typ, eid, col="name"):
        return self.raw[typ]["zh"].get(eid, {}).get(col)

    def en(self, typ, eid):
        return self.f(typ, eid, "name")

    def spawns(self, typ, eid):
        """dict zone -> list of (x, y)"""
        sp = self.f(typ, eid, "spawns")
        out = {}
        if isinstance(sp, dict):
            for z, pts in sp.items():
                lst = []
                for p in lvalues(pts):
                    x, y = lget(p, 1), lget(p, 2)
                    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
                        lst.append((float(x), float(y)))
                try:
                    out[int(z)] = lst
                except (TypeError, ValueError):
                    pass
        return out

    def entity_json(self, typ, eid):
        row = self.row(typ, eid)
        if row is None:
            return None
        out = {"type": typ, "id": eid}
        for i, name in enumerate(FIELDS[typ], start=1):
            if i in CONSTANTS.get(typ, {}):
                continue
            if i in row:
                v = row[i]
                if typ == "Npc" and name == "friendlyToFaction":
                    v = {3: None, 2: "AH", 1: "H", 0: "A"}.get(v, v) if isinstance(v, int) else v
                out[name] = jsonable(v)
        if typ == "Npc" and "npcFlags" in out:
            out["npcFlags_decoded"] = npc_roles(out["npcFlags"])
        out["zhTW"] = jsonable(self.raw[typ]["zh"].get(eid, {}))
        return out


def npc_roles(flags):
    flags = int(flags or 0)
    return [name for bit, name in NPC_FLAGS if flags & bit]


def friendly_str(v):
    if isinstance(v, int):
        return {3: "", 2: "AH", 1: "H", 0: "A"}.get(v, str(v))
    return v or ""


def fmt_xy(p):
    return "%.1f,%.1f" % (p[0], p[1])


def spawn_summary(db, typ, eid, maxper=5):
    parts = []
    for z, pts in sorted(db.spawns(typ, eid).items()):
        shown = " ".join("(%s)" % fmt_xy(p) for p in pts[:maxper])
        parts.append("zone %d [%s] n=%d: %s" % (z, db.zones.name(z), len(pts), shown))
    return parts


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def norm_text(s):
    return (s or "").lower()


DOTS = u"\u00b7\u30fb\u2027\u2022\u22c5\uff65\u0387\u00b7"


def search_variants(text):
    """Exact text, plus the pieces around a middle dot."""
    out = [text]
    for d in DOTS:
        if d in text:
            pieces = [p for p in text.split(d) if p]
            out.append(("AND", pieces))
            break
    return out


def matches(name, variant):
    if not name:
        return False
    if isinstance(variant, tuple):
        return all(norm_text(p) in norm_text(name) for p in variant[1])
    return norm_text(variant) in norm_text(name)


def do_find(db, terms, limit=200):
    lines = []
    results = {}
    for term in terms:
        hits = []
        variants = search_variants(term)
        used = None
        for var in variants:
            for typ in TYPES:
                for eid in db.raw[typ]["ids"]:
                    zh = db.zh(typ, eid)
                    en = db.en(typ, eid)
                    if matches(zh, var) or matches(en, var):
                        hits.append((typ, eid))
            if hits:
                used = var
                break
        lines.append("=== %s  (%d hits%s)" % (term, len(hits),
                     "" if used is None or not isinstance(used, tuple)
                     else ", matched by parts " + "+".join(used[1])))
        rlist = []
        for typ, eid in hits[:limit]:
            zh = db.zh(typ, eid) or ""
            en = db.en(typ, eid) or ""
            lines.append("%s %d | %s | %s" % (typ, eid, zh, en))
            rec = {"type": typ, "id": eid, "zh": zh, "en": en}
            if typ in ("Npc", "Object"):
                sp = db.spawns(typ, eid)
                for s in spawn_summary(db, typ, eid):
                    lines.append("    " + s)
                rec["spawns"] = {str(z): [list(p) for p in pts[:5]] for z, pts in sp.items()}
                rec["spawn_counts"] = {str(z): len(pts) for z, pts in sp.items()}
            if typ == "Npc":
                rec["subname_zh"] = db.zh("Npc", eid, "subName")
                rec["roles"] = npc_roles(db.f("Npc", eid, "npcFlags"))
            rlist.append(rec)
        if len(hits) > limit:
            lines.append("    ... %d more" % (len(hits) - limit))
        results[term] = rlist
    return "\n".join(lines) + "\n", results


def ids_in(t):
    return [int(x) for x in lvalues(t) if isinstance(x, (int, float))]


def quest_parts(db, qid):
    sb = db.f("Quest", qid, "startedBy")
    fb = db.f("Quest", qid, "finishedBy")
    return {
        "start_npcs": ids_in(lget(sb, 1)), "start_objects": ids_in(lget(sb, 2)),
        "start_items": ids_in(lget(sb, 3)),
        "end_npcs": ids_in(lget(fb, 1)), "end_objects": ids_in(lget(fb, 2)),
    }


OBJ_KINDS = ["creature", "object", "item", "reputation", "killcredit", "spell"]


def quest_objectives(db, qid):
    """list of dict kind,id,(count/text)"""
    obj = db.f("Quest", qid, "objectives")
    out = []
    if obj is None:
        return out
    for gi, kind in enumerate(OBJ_KINDS, start=1):
        group = lget(obj, gi)
        if group is None:
            continue
        if kind == "killcredit":
            # {{npcIds...}, rewardNpcId, text?} or list of those
            entries = lvalues(group)
            if entries and not isinstance(lget(group, 1), list) and not isinstance(lget(group, 1), dict):
                entries = [group]
            elif entries and isinstance(lget(group, 1), (list, dict)) and \
                    not isinstance(lget(lget(group, 1), 1), (list, dict)) and \
                    isinstance(lget(group, 2), (int, float)):
                entries = [group]
            for e in entries:
                out.append({"kind": kind, "ids": ids_in(lget(e, 1)), "id": lget(e, 2),
                            "text": lget(e, 3)})
            continue
        if kind == "reputation":
            if isinstance(lget(group, 1), (int, float)):
                out.append({"kind": kind, "id": lget(group, 1), "count": lget(group, 2)})
            else:
                for e in lvalues(group):
                    out.append({"kind": kind, "id": lget(e, 1), "count": lget(e, 2)})
            continue
        if kind == "spell":
            if isinstance(lget(group, 1), (int, float)):
                out.append({"kind": kind, "id": lget(group, 1), "text": lget(group, 2)})
            else:
                for e in lvalues(group):
                    out.append({"kind": kind, "id": lget(e, 1), "text": lget(e, 2)})
            continue
        for e in lvalues(group):
            if isinstance(e, (int, float)):
                out.append({"kind": kind, "id": int(e)})
            else:
                rec = {"kind": kind, "id": lget(e, 1)}
                t = lget(e, 2)
                if t is not None:
                    rec["text"] = t
                c = lget(e, 3)
                if c is not None:
                    rec["extra"] = c
                out.append(rec)
    return out


def objectives_compact(objs):
    short = {"creature": "C", "object": "O", "item": "I", "reputation": "R",
             "killcredit": "K", "spell": "S"}
    parts = []
    for o in objs:
        s = "%s:%s" % (short[o["kind"]], o.get("id"))
        if o["kind"] == "killcredit" and o.get("ids"):
            s += "<" + "/".join(str(i) for i in o["ids"]) + ">"
        if o.get("count") is not None:
            s += "x%s" % o["count"]
        parts.append(s)
    return " ".join(parts)


def zone_data(db, area):
    fam = db.zones.family(area)
    npcs, objs, quests = [], [], set()
    for eid in db.raw["Npc"]["ids"]:
        sp = db.spawns("Npc", eid)
        zones_hit = [z for z in sp if z in fam]
        zid = db.f("Npc", eid, "zoneID") or 0
        if not zones_hit and zid not in fam:
            continue
        starts = ids_in(db.f("Npc", eid, "questStarts"))
        ends = ids_in(db.f("Npc", eid, "questEnds"))
        roles = npc_roles(db.f("Npc", eid, "npcFlags"))
        rec = {"id": eid, "starts": starts, "ends": ends, "roles": roles,
               "spawns": {z: sp[z] for z in zones_hit}}
        npcs.append(rec)
    for eid in db.raw["Object"]["ids"]:
        sp = db.spawns("Object", eid)
        zones_hit = [z for z in sp if z in fam]
        zid = db.f("Object", eid, "zoneID") or 0
        if not zones_hit and zid not in fam:
            continue
        objs.append({"id": eid, "starts": ids_in(db.f("Object", eid, "questStarts")),
                     "ends": ids_in(db.f("Object", eid, "questEnds")),
                     "spawns": {z: sp[z] for z in zones_hit}})
    npc_set = set(n["id"] for n in npcs)
    obj_set = set(o["id"] for o in objs)
    for qid in db.raw["Quest"]["ids"]:
        qp = quest_parts(db, qid)
        zs = db.f("Quest", qid, "zoneOrSort") or 0
        if (set(qp["start_npcs"] + qp["end_npcs"]) & npc_set) or \
                (set(qp["start_objects"] + qp["end_objects"]) & obj_set) or zs in fam:
            quests.add(qid)
    return fam, npcs, objs, sorted(quests)


def npc_brief(db, nid):
    sp = db.spawns("Npc", nid)
    first = None
    for z in sorted(sp):
        if sp[z]:
            first = (z, sp[z][0])
            break
    return {"id": nid, "zh": db.zh("Npc", nid), "en": db.en("Npc", nid),
            "pos": None if first is None else [first[0], round(first[1][0], 2),
                                               round(first[1][1], 2)]}


def do_zone(db, area):
    fam, npcs, objs, quests = zone_data(db, area)
    lines = []
    ui = db.zones.area_to_ui.get(area)
    lines.append("zone %d [%s] uiMapId=%s  family(sub-areas)=%s" % (
        area, db.zones.name(area), ui, sorted(fam)))
    lines.append("counts: npcs=%d objects=%d quests=%d" % (len(npcs), len(objs), len(quests)))
    lines.append("npcFlags bits used (QuestieDB src/corrections/enum/expansions.lua, Forever): " +
                 ", ".join("%d=%s" % (b, n) for b, n in NPC_FLAGS))
    lines.append("")
    lines.append("-- (a) NPCs that give/end quests or offer services")
    for n in npcs:
        svc = [r for r in n["roles"] if r in SERVICE_ROLES]
        if not (n["starts"] or n["ends"] or svc):
            continue
        pts = [p for z in n["spawns"] for p in n["spawns"][z]]
        lines.append("Npc %d | %s | %s | <%s> | roles=%s | starts=%s ends=%s | %s" % (
            n["id"], db.zh("Npc", n["id"]) or "", db.en("Npc", n["id"]) or "",
            db.zh("Npc", n["id"], "subName") or db.f("Npc", n["id"], "subName") or "",
            ",".join(n["roles"]), n["starts"], n["ends"],
            " ".join("(%s)" % fmt_xy(p) for p in pts[:5]) + (" n=%d" % len(pts))))
    lines.append("")
    lines.append("-- (b) quests with starter/finisher in zone (or zoneOrSort in zone)")
    for q in quests:
        qp = quest_parts(db, q)
        lines.append("Quest %d | %s | %s | lvl %s req %s | start npc=%s obj=%s item=%s | end npc=%s obj=%s" % (
            q, db.zh("Quest", q) or "", db.en("Quest", q) or "",
            db.f("Quest", q, "questLevel"), db.f("Quest", q, "requiredLevel"),
            qp["start_npcs"], qp["start_objects"], qp["start_items"],
            qp["end_npcs"], qp["end_objects"]))
    lines.append("")
    lines.append("-- objects in zone")
    for o in objs:
        pts = [p for z in o["spawns"] for p in o["spawns"][z]]
        lines.append("Object %d | %s | %s | starts=%s ends=%s | n=%d %s" % (
            o["id"], db.zh("Object", o["id"]) or "", db.en("Object", o["id"]) or "",
            o["starts"], o["ends"], len(pts), " ".join("(%s)" % fmt_xy(p) for p in pts[:5])))
    return "\n".join(lines) + "\n"


def tsv_cell(v):
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return ",".join(str(x) for x in v)
    return str(v).replace("\t", " ").replace("\r", " ").replace("\n", " | ")


def write_tsv(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(header) + "\n")
        for r in rows:
            f.write("\t".join(tsv_cell(c) for c in r) + "\n")


def do_export(db, area, outdir):
    os.makedirs(outdir, exist_ok=True)
    fam, npcs, objs, quests = zone_data(db, area)
    jnpcs, jobjs, jquests = [], [], []
    nrows, srows = [], []
    for n in npcs:
        nid = n["id"]
        pts = [(z, p) for z in sorted(n["spawns"]) for p in n["spawns"][z]]
        x = round(pts[0][1][0], 2) if pts else None
        y = round(pts[0][1][1], 2) if pts else None
        flags = db.f("Npc", nid, "npcFlags") or 0
        roles = list(n["roles"])
        rec = {
            "id": nid, "name_zh": db.zh("Npc", nid), "name_en": db.en("Npc", nid),
            "subname_zh": db.zh("Npc", nid, "subName"), "subname_en": db.f("Npc", nid, "subName"),
            "min_level": db.f("Npc", nid, "minLevel"), "max_level": db.f("Npc", nid, "maxLevel"),
            "npc_flags": flags, "roles": roles,
            "friendly": friendly_str(db.f("Npc", nid, "friendlyToFaction")),
            "n_spawns": len(pts), "x": x, "y": y,
            "spawns": [[z, round(p[0], 2), round(p[1], 2)] for z, p in pts],
            "quest_starts": n["starts"], "quest_ends": n["ends"],
        }
        jnpcs.append(rec)
        nrows.append([nid, rec["name_zh"], rec["name_en"], rec["subname_zh"] or rec["subname_en"],
                      rec["min_level"], rec["max_level"], flags, roles, rec["friendly"],
                      len(pts), x, y, n["starts"], n["ends"]])
        for z, p in pts:
            srows.append([nid, z, round(p[0], 2), round(p[1], 2)])
    write_tsv(os.path.join(outdir, "npcs.tsv"),
              ["id", "name_zh", "name_en", "subname", "min_level", "max_level", "npc_flags",
               "roles", "friendly", "n_spawns", "x", "y", "quest_starts", "quest_ends"], nrows)
    write_tsv(os.path.join(outdir, "npc_spawns.tsv"), ["id", "zone", "x", "y"], srows)
    qrows = []
    for q in quests:
        qp = quest_parts(db, q)
        objs_q = quest_objectives(db, q)
        pre = ids_in(db.f("Quest", q, "preQuestSingle")) + ids_in(db.f("Quest", q, "preQuestGroup"))
        rec = {
            "id": q, "name_zh": db.zh("Quest", q), "name_en": db.en("Quest", q),
            "quest_level": db.f("Quest", q, "questLevel"),
            "required_level": db.f("Quest", q, "requiredLevel"),
            "objectives_text_zh": db.zh("Quest", q, "objectivesText"),
            "objectives_text_en": jsonable(db.f("Quest", q, "objectivesText")),
            "objectives": jsonable(objs_q),
            "pre_quest_single": ids_in(db.f("Quest", q, "preQuestSingle")),
            "pre_quest_group": ids_in(db.f("Quest", q, "preQuestGroup")),
            "next_in_chain": db.f("Quest", q, "nextQuestInChain"),
            "zone_or_sort": db.f("Quest", q, "zoneOrSort"),
        }
        rec.update(qp)
        jquests.append(rec)
        qrows.append([q, rec["name_zh"], rec["name_en"], rec["quest_level"], rec["required_level"],
                      qp["start_npcs"], qp["start_objects"], qp["start_items"],
                      qp["end_npcs"], qp["end_objects"], objectives_compact(objs_q),
                      pre, rec["next_in_chain"], rec["zone_or_sort"]])
    write_tsv(os.path.join(outdir, "quests.tsv"),
              ["id", "name_zh", "name_en", "quest_level", "required_level", "start_npcs",
               "start_objects", "start_items", "end_npcs", "end_objects", "objectives",
               "pre_quests", "next_in_chain", "zone_or_sort"], qrows)
    orows = []
    for o in objs:
        pts = [(z, p) for z in sorted(o["spawns"]) for p in o["spawns"][z]]
        rec = {"id": o["id"], "name_zh": db.zh("Object", o["id"]), "name_en": db.en("Object", o["id"]),
               "spawns": [[z, round(p[0], 2), round(p[1], 2)] for z, p in pts],
               "quest_starts": o["starts"], "quest_ends": o["ends"]}
        jobjs.append(rec)
        orows.append([o["id"], rec["name_zh"], rec["name_en"], len(pts),
                      " ".join("%d:%.2f,%.2f" % (z, p[0], p[1]) for z, p in pts),
                      o["starts"], o["ends"]])
    write_tsv(os.path.join(outdir, "objects.tsv"),
              ["id", "name_zh", "name_en", "n_spawns", "spawns", "quest_starts", "quest_ends"], orows)
    out = {"zone": area, "uiMapId": db.zones.area_to_ui.get(area), "name": db.zones.name(area),
           "family": sorted(fam), "npc_flag_bits": {str(b): n for b, n in NPC_FLAGS},
           "npcs": jnpcs, "quests": jquests, "objects": jobjs}
    with open(os.path.join(outdir, "zone_%d.json" % area), "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    return "exported zone %d: npcs=%d quests=%d objects=%d -> %s\n" % (
        area, len(jnpcs), len(jquests), len(jobjs), outdir)


def emit(text, out):
    if out:
        d = os.path.dirname(os.path.abspath(out))
        os.makedirs(d, exist_ok=True)
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        sys.stdout.write("wrote %s\n" % out)
    else:
        sys.stdout.write(text)


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa
        pass
    ap = argparse.ArgumentParser(description="QuestieDB baked TOC reader (read only)")
    ap.add_argument("--toc", default=DEFAULT_TOC)
    ap.add_argument("--no-cache", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("find")
    p.add_argument("text", nargs="*")
    p.add_argument("--file")
    p.add_argument("--json", help="also write results as JSON to this file")
    p.add_argument("--out")
    for t in ("npc", "quest", "object", "item"):
        p = sub.add_parser(t)
        p.add_argument("id", type=int, nargs="+")
        p.add_argument("--out")
    p = sub.add_parser("zone")
    p.add_argument("zone", type=int)
    p.add_argument("--out")
    p = sub.add_parser("export")
    p.add_argument("zone", type=int)
    p.add_argument("outdir")
    p.add_argument("--out")
    p = sub.add_parser("info")
    p.add_argument("--out")
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 2
    raw = load_db(args.toc, not args.no_cache)
    db = DB(raw, Zones(args.toc))
    if args.cmd == "find":
        terms = list(args.text or [])
        if args.file:
            with open(args.file, "r", encoding="utf-8-sig") as f:
                terms += [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
        text, res = do_find(db, terms)
        if args.json:
            with open(args.json, "w", encoding="utf-8", newline="\n") as f:
                json.dump(res, f, ensure_ascii=False, indent=1)
        emit(text, args.out)
    elif args.cmd in ("npc", "quest", "object", "item"):
        typ = {"npc": "Npc", "quest": "Quest", "object": "Object", "item": "Item"}[args.cmd]
        res = [db.entity_json(typ, i) or {"type": typ, "id": i, "missing": True} for i in args.id]
        emit(json.dumps(res if len(res) > 1 else res[0], ensure_ascii=False, indent=1) + "\n",
             args.out)
    elif args.cmd == "zone":
        emit(do_zone(db, args.zone), args.out)
    elif args.cmd == "export":
        emit(do_export(db, args.zone, args.outdir), args.out)
    elif args.cmd == "info":
        lines = ["header: %s" % raw["header"]]
        for t in TYPES:
            lines.append("%s: ids=%d rows=%d zhTW=%d" % (t, len(raw[t]["ids"]), len(raw[t]["rows"]),
                                                       len(raw[t]["zh"])))
        lines.append("decode errors: %d" % len(raw["errors"]))
        lines += raw["errors"][:50]
        emit("\n".join(lines) + "\n", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
