#!/usr/bin/env python3
"""servicenpc.py - service NPC positions (repair, vendor, trainer, innkeeper,
flightmaster, mailbox, spirit healer, banker, ...) merged from two sources.

Sources:
  1. forever_track addon, github.com/zefreestijl/forever_track, release 0.0.3,
     commit 6d504448. Its per-zone NPC lists were compiled by that project from
     wowhead.com/forever. Raw files (parsed as TEXT with regexes, never executed):
       data/forever_track/raw/db_map/*.lua     per-zone service NPC lists
       data/forever_track/raw/map_instance.lua T1_InstanceDB (dungeon entrances)
       data/forever_track/raw/map_data.lua     T1_ZoneDB (uiMapId -> slug, zhTW name)
  2. QuestieDB, read through questdb.py only (read only towards the game folder;
     nothing is ever written under the game directory).

Some forever_track zones use a different map frame from the one the Forever
client uses (e.g. Stormwind City). QuestieDB matches the live game, so a
QuestieDB spawn of the same id on the same map always wins. Where there is no
QuestieDB spawn, the zone's fitted linear transform (if any) is applied.

Coordinates are 0..100 map units. Distance: one x unit = 1.5 y units,
d = hypot(dx * 1.5, dy), expressed in y units.

Usage:
  python servicenpc.py build                       (needs QuestieDB)
  python servicenpc.py zones [--out f]
  python servicenpc.py list --map <id|name> [--cat c] [--out f]
  python servicenpc.py near --map <id|name> --at X Y [--cat c] [--n 5] [--out f]
Outputs go to data/forever_track/ (UTF-8, LF, tab separated).
"""

import argparse
import glob
import math
import os
import re
import statistics
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
FT_DIR = os.path.join(HERE, "data", "forever_track")
RAW_DIR = os.path.join(FT_DIR, "raw")
SERVICE_TSV = os.path.join(FT_DIR, "service_npcs.tsv")
ZONES_TSV = os.path.join(FT_DIR, "zones.tsv")
DUNGEON_TSV = os.path.join(FT_DIR, "dungeon_entrances.tsv")

OBJECT_CATS = ("mailbox", "forge", "book")
XW = 1.5            # one x unit is 1.5 y units
CONFLICT_D = 3.0
SAME_MIN_MATCHED = 5
SAME_MAX_MEDIAN = 0.6
FIT_RESID = 1.5
FIT_MIN_INLIERS = 8
FIT_MIN_SHARE = 0.60
FIT_MAX_RMS = 0.6

# Yards per y unit (an x unit is XW = 1.5 times that; the HUD world-coordinate
# fits of 2026-11-16 confirm the ratio: 2521 55.625 / 37.083, 1453 17.375 /
# 11.583, 1429 34.711 / 23.148 = 1.50). 1453 and 1429 keep the values the
# planner uses (1453 measured 1.8 % smaller, NAV2_SPEC 13.5); the scale of
# every other map is unknown.
MAP_SCALE_YD = {
    2521: 37.083, # Zephras Isle (HUD fit 2026-11-16; was the assumed 39.0)
    1453: 11.8,   # Stormwind City
    1429: 23.1,   # Elwynn Forest
}

SERVICE_COLS = ["map_id", "zone", "zone_zh", "category", "kind", "id", "name_en", "name_zh",
                "description", "sub_location", "ft_x", "ft_y", "q_x", "q_y", "d", "x", "y",
                "pos_src", "note"]
ZONE_COLS = ["map_id", "zone", "zone_zh", "entries", "matched", "median_d_raw", "frame",
             "ax", "bx", "ay", "by", "fit_inliers", "fit_rms", "median_d_after", "n_questie",
             "n_ft", "n_ft_fit", "n_ft_unverified", "n_conflict"]
DUNGEON_COLS = ["instance_id", "name", "map_id", "zone", "x", "y", "level", "floors", "comment"]


# ---------------------------------------------------------------------------
# Lua text parsing (no execution)
# ---------------------------------------------------------------------------

LUA_STR = r'"(?:[^"\\]|\\.)*"'
LUA_NUM = r'-?[0-9][0-9.eE+-]*'
KV_BRACKET = re.compile(r'\["(\w+)"\]\s*=\s*(' + LUA_STR + '|' + LUA_NUM + ')')
KV_PLAIN = re.compile(r'\b(\w+)\s*=\s*(' + LUA_STR + '|' + LUA_NUM + ')')


def lua_unquote(s):
    if s.startswith('"'):
        s = s[1:-1]
        return re.sub(r'\\(.)', lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), s)
    try:
        return float(s)
    except ValueError:
        return s


def read_text(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def parse_zone_file(path):
    t = read_text(path)
    zone = os.path.basename(path)
    if zone.endswith("-general.lua"):
        zone = zone[:-len("-general.lua")]
    else:
        zone = os.path.splitext(zone)[0]
    m = re.search(r'\["mapID"\]\s*=\s*(\d+)', t)
    map_id = int(m.group(1)) if m else 0
    starts = [mm.start() for mm in re.finditer(r'\{\s*\["category"\]', t)]
    entries = []
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else len(t)
        block = t[s:e]
        end = block.find("}")
        if end >= 0:
            block = block[:end]
        rec = {}
        for k, v in KV_BRACKET.findall(block):
            rec[k] = lua_unquote(v)
        entries.append(rec)
    return {"zone": zone, "map_id_raw": map_id, "entries": entries}


def parse_line_table(path, table):
    """[N] = { k = v, ... } one per line inside `table = { ... }`."""
    t = read_text(path)
    i = t.find(table)
    if i < 0:
        return {}
    out = {}
    for line in t[i:].splitlines():
        line = line.strip()
        if line.startswith("--"):
            continue
        m = re.match(r'\[(-?\d+)\]\s*=\s*\{(.*)\}\s*,?\s*(?:--.*)?$', line)
        if not m:
            continue
        rec = {}
        for k, v in KV_PLAIN.findall(m.group(2)):
            rec[k] = lua_unquote(v)
        out[int(m.group(1))] = rec
    return out


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------

def dist(x1, y1, x2, y2):
    return math.hypot((x2 - x1) * XW, y2 - y1)


def linfit(xs, ys):
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx < 1e-9:
        return 1.0, my - mx
    a = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    return a, my - a * mx


def robust_fit(pairs):
    """pairs: [(fx, fy, qx, qy)]. Returns (ax, bx, ay, by, inliers, rms) or None."""
    idx = list(range(len(pairs)))
    if len(idx) < 3:
        return None
    seen = set()
    for _ in range(100):
        sub = [pairs[i] for i in idx]
        ax, bx = linfit([p[0] for p in sub], [p[2] for p in sub])
        ay, by = linfit([p[1] for p in sub], [p[3] for p in sub])
        res = [dist(ax * p[0] + bx, ay * p[1] + by, p[2], p[3]) for p in pairs]
        new = [i for i in range(len(pairs)) if res[i] <= FIT_RESID]
        key = tuple(new)
        if new == idx or key in seen or len(new) < 3:
            idx = new if len(new) >= 3 else idx
            break
        seen.add(key)
        idx = new
    sub = [pairs[i] for i in idx]
    ax, bx = linfit([p[0] for p in sub], [p[2] for p in sub])
    ay, by = linfit([p[1] for p in sub], [p[3] for p in sub])
    res = [dist(ax * p[0] + bx, ay * p[1] + by, p[2], p[3]) for p in sub]
    rms = math.sqrt(sum(r * r for r in res) / len(res))
    return ax, bx, ay, by, len(idx), rms


def nearest(pts, x, y):
    best = None
    for qx, qy in pts:
        d = dist(x, y, qx, qy)
        if best is None or d < best[0]:
            best = (d, qx, qy)
    return best


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

def f1(v):
    return "" if v is None else "%.1f" % v


def f2(v):
    return "" if v is None else "%.2f" % v


def fnum(v, fmt):
    return "" if v is None else fmt % v


def resolve_map_id(z, zonedb, zones, log):
    """Map id for files with mapID = 0: exact client ui map name first, then T1_ZoneDB slug."""
    if z["map_id_raw"]:
        return z["map_id_raw"]
    name = z["zone"].lower()
    ui_hits = [k for k, v in zones.ui_names.items() if v.strip().lower() == name]
    slug = re.sub(r"[^a-z0-9]+", "-", name).strip("-")
    t1_hits = [k for k, v in zonedb.items() if str(v.get("zone", "")).lower() == slug]
    if not t1_hits and name == "mount hyjal":
        t1_hits = [k for k, v in zonedb.items() if str(v.get("zone", "")).lower() == "hyial"]
    pick = 0
    if len(ui_hits) == 1:
        pick = ui_hits[0]
    elif len(t1_hits) == 1:
        pick = t1_hits[0]
    log.append("mapID 0 in %s: client ui map by name %s, T1_ZoneDB %s -> %s" % (
        z["zone"], ui_hits or "none", t1_hits or "none", pick or "kept 0"))
    return pick


def do_build():
    sys.path.insert(0, HERE)
    import questdb  # project's own reader, read only
    raw = questdb.load_db(questdb.DEFAULT_TOC, True)
    zones = questdb.Zones(questdb.DEFAULT_TOC)
    db = questdb.DB(raw, zones)

    zonedb = parse_line_table(os.path.join(RAW_DIR, "map_data.lua"), "T1_ZoneDB")
    instdb = parse_line_table(os.path.join(RAW_DIR, "map_instance.lua"), "T1_InstanceDB")

    def ui_of(area):
        u = zones.area_to_ui.get(area)
        if u is None and area in zones.sub_to_parent:
            u = zones.area_to_ui.get(zones.sub_to_parent[area])
        return u

    spawn_cache = {}

    def spawns_on(typ, eid, map_id):
        key = (typ, eid)
        if key not in spawn_cache:
            per = {}
            if db.row(typ, eid) is not None:
                for area, pts in db.spawns(typ, eid).items():
                    u = ui_of(area)
                    if u is not None:
                        per.setdefault(u, []).extend(pts)
            spawn_cache[key] = per
        return spawn_cache[key].get(map_id, [])

    log = []
    files = sorted(glob.glob(os.path.join(RAW_DIR, "db_map", "*.lua")))
    out_rows = []
    zone_rows = []
    summary = []
    for path in files:
        z = parse_zone_file(path)
        map_id = resolve_map_id(z, zonedb, zones, log)
        zone_zh = str(zonedb.get(map_id, {}).get("comment", "")) if map_id else ""
        ents = []
        for e in z["entries"]:
            cat = str(e.get("category", ""))
            kind = "object" if cat in OBJECT_CATS else "npc"
            typ = "Object" if kind == "object" else "Npc"
            sid = e.get("id", "")
            sid = str(int(sid)) if isinstance(sid, float) else str(sid)
            try:
                eid = int(sid)
            except ValueError:
                eid = None
            fx = e.get("x")
            fy = e.get("y")
            fx = fx * 100.0 if isinstance(fx, float) else None
            fy = fy * 100.0 if isinstance(fy, float) else None
            pts = spawns_on(typ, eid, map_id) if (eid is not None and map_id) else []
            ents.append({"e": e, "cat": cat, "kind": kind, "typ": typ, "sid": sid, "eid": eid,
                         "fx": fx, "fy": fy, "pts": pts})

        # pass 0: raw nearest for every matched entry; unambiguous pairs for the fit
        raw_ds = []
        pairs = []
        for t in ents:
            if t["pts"] and t["fx"] is not None:
                b = nearest(t["pts"], t["fx"], t["fy"])
                raw_ds.append(b[0])
                if len(t["pts"]) == 1:
                    pairs.append((t["fx"], t["fy"], b[1], b[2]))
        matched = len(raw_ds)
        med_raw = statistics.median(raw_ds) if raw_ds else None
        frame = "unknown"
        ax, bx, ay, by = 1.0, 0.0, 1.0, 0.0
        fit_in = fit_rms = None
        why = ""
        if matched >= SAME_MIN_MATCHED and med_raw <= SAME_MAX_MEDIAN:
            frame = "same"
        else:
            fit = robust_fit(pairs) if len(pairs) >= 3 else None
            if fit:
                fit_in, fit_rms = fit[4], fit[5]
            if (fit and fit[4] >= FIT_MIN_INLIERS and fit[4] >= FIT_MIN_SHARE * len(pairs)
                    and fit[5] <= FIT_MAX_RMS):
                frame = "fit"
                ax, bx, ay, by = fit[:4]
            else:
                if matched == 0:
                    why = "no QuestieDB spawns on this map"
                elif fit is None:
                    why = "%d matched, %d unambiguous pairs: too few to fit" % (matched, len(pairs))
                else:
                    why = "%d matched; fit kept %d/%d pairs, rms %.2f" % (
                        matched, fit[4], len(pairs), fit[5])

        # pass 1: pair every entry with the fit applied
        counts = {"questie": 0, "ft": 0, "ft_fit": 0, "ft_unverified": 0, "conflict": 0}
        after_ds = []
        for t in ents:
            e = t["e"]
            fx, fy = t["fx"], t["fy"]
            ex = ey = None
            if fx is not None and fy is not None:
                ex, ey = ax * fx + bx, ay * fy + by
            qx = qy = d = None
            if t["pts"] and ex is not None:
                d, qx, qy = nearest(t["pts"], ex, ey)
                after_ds.append(d)
            note = ""
            if qx is not None:
                x, y, src = f2(qx), f2(qy), "questie"
                if d > CONFLICT_D:
                    note = "conflict"
                    counts["conflict"] += 1
            elif ex is None:
                x, y, src = "", "", ""
            elif frame == "same":
                x, y, src = f1(fx), f1(fy), "ft"
            elif frame == "fit":
                x, y, src = f1(ex), f1(ey), "ft_fit"
            else:
                x, y, src = f1(fx), f1(fy), "ft_unverified"
            if src:
                counts[src] += 1
            name_zh = ""
            if t["eid"] is not None and db.row(t["typ"], t["eid"]) is not None:
                name_zh = db.zh(t["typ"], t["eid"]) or ""
            out_rows.append([map_id, z["zone"], zone_zh, t["cat"], t["kind"], t["sid"],
                             e.get("name", ""), name_zh, e.get("description", ""),
                             e.get("subLocation", ""), f1(fx), f1(fy), f2(qx), f2(qy), f2(d),
                             x, y, src, note])
        med_after = statistics.median(after_ds) if after_ds else None
        zone_rows.append([map_id, z["zone"], zone_zh, len(ents), matched, f2(med_raw), frame,
                          "%.4f" % ax, "%.3f" % bx, "%.4f" % ay, "%.3f" % by,
                          "" if fit_in is None else fit_in, f2(fit_rms), f2(med_after),
                          counts["questie"], counts["ft"], counts["ft_fit"],
                          counts["ft_unverified"], counts["conflict"]])
        line = "%5d %-22s n=%3d match=%3d med_raw=%5s %-7s" % (
            map_id, z["zone"][:22], len(ents), matched, f2(med_raw) or "-", frame)
        if frame == "fit":
            line += " x'=%.3fx%+.2f y'=%.3fy%+.2f in=%d rms=%.2f med_after=%s" % (
                ax, bx, ay, by, fit_in, fit_rms, f2(med_after))
        line += "  q=%d ft=%d fit=%d unv=%d conf=%d" % (
            counts["questie"], counts["ft"], counts["ft_fit"], counts["ft_unverified"],
            counts["conflict"])
        if why:
            line += "  [" + why + "]"
        summary.append(line)

    # dungeon entrances
    drows = []
    for iid in sorted(instdb, key=lambda k: (instdb[k].get("level", 0), k)):
        r = instdb[iid]
        x = r.get("x")
        y = r.get("y")
        lvl = r.get("level")
        fl = r.get("floors")
        drows.append([iid, r.get("name", ""), fnum(r.get("zoneID"), "%d"), r.get("zone", ""),
                      f1(x * 100.0) if isinstance(x, float) else "",
                      f1(y * 100.0) if isinstance(y, float) else "",
                      fnum(lvl, "%d"), fnum(fl, "%d"), r.get("comment", "")])

    os.makedirs(FT_DIR, exist_ok=True)
    write_tsv(SERVICE_TSV, SERVICE_COLS, out_rows)
    write_tsv(ZONES_TSV, ZONE_COLS, zone_rows)
    write_tsv(DUNGEON_TSV, DUNGEON_COLS, drows)

    lines = list(log) + [""] + summary + [""]
    tot = {}
    for r in out_rows:
        tot[r[17] or "(no xy)"] = tot.get(r[17] or "(no xy)", 0) + 1
    frames = {}
    for r in zone_rows:
        frames[r[6]] = frames.get(r[6], 0) + 1
    lines.append("TOTAL zones=%d entries=%d  frames: %s" % (
        len(zone_rows), len(out_rows), ", ".join("%s=%d" % kv for kv in sorted(frames.items()))))
    lines.append("pos_src: %s  conflict=%d" % (
        ", ".join("%s=%d" % kv for kv in sorted(tot.items())),
        sum(1 for r in out_rows if r[18] == "conflict")))
    lines.append("dungeon entrances=%d" % len(drows))
    lines.append("wrote %s, %s, %s" % (SERVICE_TSV, ZONES_TSV, DUNGEON_TSV))
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# TSV io and printing
# ---------------------------------------------------------------------------

def tsv_cell(v):
    if v is None:
        return ""
    return str(v).replace("\t", " ").replace("\r", " ").replace("\n", " | ")


def write_tsv(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(header) + "\n")
        for r in rows:
            f.write("\t".join(tsv_cell(c) for c in r) + "\n")


def read_tsv(path):
    if not os.path.exists(path):
        raise SystemExit("missing %s - run: python servicenpc.py build" % path)
    with open(path, "r", encoding="utf-8") as f:
        lines = f.read().split("\n")
    head = lines[0].split("\t")
    return head, [dict(zip(head, ln.split("\t"))) for ln in lines[1:] if ln]


def dwidth(s):
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in s)


def table(head, rows):
    w = [dwidth(h) for h in head]
    for r in rows:
        for i, c in enumerate(r):
            w[i] = max(w[i], dwidth(c))
    out = []
    for r in [head] + rows:
        out.append("  ".join(c + " " * (w[i] - dwidth(c)) for i, c in enumerate(r)).rstrip())
    return "\n".join(out) + "\n"


def resolve_map(arg):
    _, zrows = read_tsv(ZONES_TSV)
    if re.match(r"^\d+$", arg):
        hits = [z for z in zrows if z["map_id"] == arg]
        if not hits:
            raise SystemExit("no zone with map_id %s (see: python servicenpc.py zones)" % arg)
        return int(arg), hits[0]["zone"]
    a = arg.lower()
    exact = [z for z in zrows if z["zone"].lower() == a]
    hits = exact or [z for z in zrows if a in z["zone"].lower()]
    if len(hits) == 1:
        return int(hits[0]["map_id"]), hits[0]["zone"]
    if not hits:
        raise SystemExit("no zone matches %r" % arg)
    raise SystemExit("ambiguous map %r: %s" % (arg, ", ".join(
        "%s (%s)" % (z["zone"], z["map_id"]) for z in hits)))


def map_rows(map_id, zone, cat):
    _, rows = read_tsv(SERVICE_TSV)
    rows = [r for r in rows if int(r["map_id"]) == map_id and r["zone"] == zone]
    if cat:
        rows = [r for r in rows if r["category"].lower() == cat.lower()]
    return rows


def do_zones():
    head, rows = read_tsv(ZONES_TSV)
    return table(head, [[r.get(h, "") for h in head] for r in rows])


def do_list(maparg, cat):
    map_id, zone = resolve_map(maparg)
    rows = map_rows(map_id, zone, cat)
    cols = ["category", "id", "name_zh", "name_en", "description", "x", "y", "pos_src",
            "ft_x", "ft_y", "d", "note"]
    txt = "%s (map %d)%s: %d rows\n" % (zone, map_id, " cat=" + cat if cat else "", len(rows))
    return txt + table(cols, [[r[c] for c in cols] for r in rows])


def do_near(maparg, x, y, cat, n):
    map_id, zone = resolve_map(maparg)
    rows = [r for r in map_rows(map_id, zone, cat) if r["x"] and r["y"]]
    scale = MAP_SCALE_YD.get(map_id)
    res = []
    for r in rows:
        d = dist(x, y, float(r["x"]), float(r["y"]))
        res.append((d, r))
    res.sort(key=lambda t: t[0])
    out = []
    for d, r in res[:n]:
        out.append(["%.2f" % d, "%.0f" % (d * scale) if scale else "?", r["category"],
                    r["name_zh"] or "-", r["name_en"], r["x"], r["y"], r["pos_src"], r["note"]])
    txt = "%s (map %d) near %.1f, %.1f%s; yards per y unit: %s\n" % (
        zone, map_id, x, y, " cat=" + cat if cat else "",
        scale if scale else "unknown for this map")
    return txt + table(["d", "yd", "category", "name_zh", "name_en", "x", "y", "pos_src", "note"],
                       out)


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
    ap = argparse.ArgumentParser(description="service NPC positions: forever_track + QuestieDB")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("build")
    p = sub.add_parser("zones")
    p.add_argument("--out")
    p = sub.add_parser("list")
    p.add_argument("--map", required=True)
    p.add_argument("--cat")
    p.add_argument("--out")
    p = sub.add_parser("near")
    p.add_argument("--map", required=True)
    p.add_argument("--at", nargs=2, type=float, required=True, metavar=("X", "Y"))
    p.add_argument("--cat")
    p.add_argument("--n", type=int, default=5)
    p.add_argument("--out")
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 2
    if args.cmd == "build":
        sys.stdout.write(do_build())
    elif args.cmd == "zones":
        emit(do_zones(), args.out)
    elif args.cmd == "list":
        emit(do_list(args.map, args.cat), args.out)
    elif args.cmd == "near":
        emit(do_near(args.map, args.at[0], args.at[1], args.cat, args.n), args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
