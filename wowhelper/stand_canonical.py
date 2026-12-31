#!/usr/bin/env python3
# -*- coding: ascii -*-
"""stand_canonical.py - Canonical stand table builder & runtime lock for fixed NPCs.

Phase 3 Track P3-B (U89 / C01):
  - Locks one verified canonical standing spot per fixed (non-patrol, non-roaming)
    NPC in data/nav/<map>/canonical_stands.tsv.
  - Preferred stand invariants:
      * Proven window stand (spots.tsv src=exec event=window with facing, or
        demo_stands.tsv window=1)
      * Distance from trusted NPC position: preferred 2.0-3.5 yd (aim 2.6 yd),
        hard max 4.5 yd (TALK_REACH_YD), hard min 0.5 yd
      * Outside nogo.tsv hazard shapes (avoid / circle / wcircle / poly / wpoly)
      * Verified 3D standable floor (walkgrid_dd.npz when available), preferring
        same floor as classic-db Z (|dz| <= 2.5 yd) and 3D clearance >= 0.8 yd
      * Excludes patrol NPCs (patrols.tsv path >= 40 yd) and roaming NPCs
  - Runtime helpers:
      * load_canonical_stands(nav_dir): mtime-cached loader (0 ms hot path)
      * get_canonical_stand(m, nid): returns locked canonical stand dict or None
      * should_skip_spot_write(m, nid, x, y): stops outward stand creep on
        routine revisits once an NPC has a locked canonical stand.

Pure ASCII, LF line endings, no tabs. Strictly offline / read-only toward WoW.
"""
from __future__ import print_function

import argparse
import csv
import io
import json
import math
import os
from statistics import median
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import corridor_map as cm  # noqa: E402
import nav_planner_v2 as npv2  # noqa: E402

CANONICAL_FILE = "canonical_stands.tsv"
CANONICAL_COLS = [
    "npc_id",
    "x",
    "y",
    "facing",
    "dist_yd",
    "z",
    "clr_yd",
    "floors",
    "wins",
    "source",
    "locked",
    "trust_src",
    "cluster_yd",
    "crowded",
    "status",
]

DEFAULT_SCALES = {
    1453: (17.7, 11.8),
    1429: (34.7, 23.1),
    2521: (55.625, 37.083),
}

# Distance / trust constants aligned with navdrive.py
TALK_REACH_YD = 4.5
TALK_PROVEN_YD = 6.0
TALK_TRUST_WIN_YD = 6.5
TALK_NEAR_ALT_YD = 15.0
PREF_MIN_YD = 2.0
PREF_MAX_YD = 3.5
CROWD_MIN_YD = 2.0
CROWD_MAX_YD = 2.8
AIM_YD = 2.6
HARD_MIN_YD = 0.5
CLUSTER_YD = 0.55
CREEP_LOCK_RADIUS_YD = 15.0
PATROL_MIN_YD = 40.0
FLOOR_DZ_MAX = 2.5

_HAZARD_KINDS = ("avoid", "circle", "wcircle", "poly", "wpoly", "field")

# Process-local mtime cache: abs_path -> (mtime_ns, size, {npc_id: dict})
_CANON_CACHE = {}


def _ffloat(val, default=None):
    if val is None:
        return default
    s = str(val).strip()
    if not s or s == "-":
        return default
    try:
        v = float(s)
        return v if math.isfinite(v) else default
    except ValueError:
        return default


def _fint(val, default=0):
    if val is None:
        return default
    s = str(val).strip()
    if not s or s == "-":
        return default
    try:
        return int(float(s))
    except ValueError:
        return default


def _read_tsv(path):
    if not path or not os.path.isfile(path):
        return []
    with io.open(path, "r", encoding="utf-8", errors="replace", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def map_scale(nav_dir, mapid=1453):
    """Resolve (sx, sy) yards-per-percent from meta.json or DEFAULT_SCALES."""
    mp = os.path.join(nav_dir, "meta.json") if nav_dir else ""
    if mp and os.path.isfile(mp):
        try:
            with io.open(mp, "r", encoding="utf-8", errors="replace") as f:
                meta = json.load(f)
            sx = _ffloat(meta.get("sx"))
            sy = _ffloat(meta.get("sy"))
            if sx and sy and sx > 0 and sy > 0:
                return (sx, sy)
        except Exception:
            pass
    return DEFAULT_SCALES.get(int(mapid), (17.7, 11.8))


def _yd_dist(x0, y0, x1, y1, sx, sy):
    return math.hypot((x1 - x0) * sx, (y1 - y0) * sy)


def _pt_in_poly(x, y, pts):
    inside = False
    n = len(pts)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-18) + xi):
            inside = not inside
        j = i
    return inside


def _load_nogo_hazards(nav_dir, sx, sy, unproven=False):
    """Parse current coords and legacy spec. Novel stands also avoid restricted exploration."""
    shapes = []
    for r in _read_tsv(os.path.join(nav_dir, "nogo.tsv")):
        kind = (r.get("kind") or "").strip().lower()
        extra = unproven and (kind in ("nostep", "levels") or kind.startswith("noexplore"))
        if kind not in _HAZARD_KINDS and not extra:
            continue
        spec = (r.get("coords") or r.get("spec") or "").strip()
        if not spec:
            continue
        if kind in ("circle", "wcircle", "field") or ((kind == "avoid" or extra) and len(spec.split()) == 3 and ";" not in spec):
            parts = spec.split()
            if len(parts) >= 3:
                cx, cy, rad = _ffloat(parts[0]), _ffloat(parts[1]), _ffloat(parts[2])
                if None not in (cx, cy, rad):
                    shapes.append({"kind": kind, "cx": cx, "cy": cy, "r": rad})
        else:
            pts = []
            tokens = spec.split(";")
            if len(tokens) == 1:
                flat = spec.replace(",", " ").split()
                tokens = [" ".join(flat[i:i + 2]) for i in range(0, len(flat), 2)]
            for tok in tokens:
                tok = tok.strip()
                if not tok:
                    continue
                xy = tok.replace(",", " ").split()
                if len(xy) >= 2:
                    px, py = _ffloat(xy[0]), _ffloat(xy[1])
                    if px is not None and py is not None:
                        pts.append((px, py))
            if len(pts) >= 3:
                shapes.append({"kind": kind, "pts": pts})
            elif len(pts) == 2 and kind == "avoid":
                # Box specification x0,y0;x1,y1
                x0, y0 = min(pts[0][0], pts[1][0]), min(pts[0][1], pts[1][1])
                x1, y1 = max(pts[0][0], pts[1][0]), max(pts[0][1], pts[1][1])
                shapes.append({
                    "kind": kind,
                    "pts": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
                })
    return shapes


def _in_hazard(x, y, hazards, sx, sy):
    for sh in hazards:
        if "cx" in sh:
            if _yd_dist(x, y, sh["cx"], sh["cy"], sx, sy) <= sh["r"]:
                return sh["kind"]
        elif _pt_in_poly(x, y, sh["pts"]):
            return sh["kind"]
    return None


def _load_patrol_ids(nav_dir, sx, sy, min_yd=PATROL_MIN_YD):
    """Return set of npc_ids with a patrol path length >= min_yd in patrols.tsv."""
    paths = {}
    for r in _read_tsv(os.path.join(nav_dir, "patrols.tsv")):
        nid = str(r.get("npc_id") or "").strip()
        pid = str(r.get("path") or "0").strip()
        seq = _fint(r.get("seq"), 0)
        x, y = _ffloat(r.get("x")), _ffloat(r.get("y"))
        if nid and x is not None and y is not None:
            paths.setdefault((nid, pid), []).append((seq, x, y))
    out = set()
    for (nid, _pid), pts in paths.items():
        pts.sort(key=lambda t: t[0])
        length = 0.0
        for a, b in zip(pts, pts[1:]):
            length += _yd_dist(a[1], a[2], b[1], b[2], sx, sy)
        if length >= float(min_yd):
            out.add(nid)
    return out


def _load_cdb_spawns(data_dir, mapid=1453):
    """Load classic-db static spawns {npc_id: [(mx, my, z)]} for map 1453."""
    if int(mapid) != 1453:
        return {}
    p = os.path.join(data_dir, "cmangos_classicdb", "sw_creatures.tsv")
    out = {}
    for r in _read_tsv(p):
        if str(r.get("movetype") or "0").strip() != "0":
            continue
        eid = str(r.get("entry") or "").strip()
        mx, my, z = _ffloat(r.get("mx")), _ffloat(r.get("my")), _ffloat(r.get("z"))
        if eid and mx is not None and my is not None:
            out.setdefault(eid, []).append((mx, my, z))
    return out


def _load_floor_z(data_dir, mapid=1453):
    """Fallback classic-db Z per npc_id from floors_1453.tsv."""
    if int(mapid) != 1453:
        return {}
    p = os.path.join(data_dir, "cmangos_classicdb", "floors_1453.tsv")
    out = {}
    for r in _read_tsv(p):
        nid = str(r.get("npc_id") or "").strip()
        z = _ffloat(r.get("z"))
        if nid and z is not None:
            out[nid] = z
    return out


def _load_crowd_npcs(nav_dir):
    """Return set of npc_ids with crowd refusals in label_probe.tsv."""
    out = set()
    for r in _read_tsv(os.path.join(nav_dir, "label_probe.tsv")):
        if (r.get("kind") or "").strip().lower() == "crowd":
            nid = str(r.get("npc_id") or "").strip()
            if nid:
                out.add(nid)
    return out


def _trusted_pos(nid, alt, exec_wins, cdb_rows, sx, sy):
    """Compute trusted NPC position matching navdrive.talk_trusted_pos.

    Returns (tx, ty, cdb_z, trust_src).
    """
    rows = cdb_rows.get(nid, [])
    c = None
    if rows and alt is not None:
        c = min(rows, key=lambda r: _yd_dist(r[0], r[1], alt[0], alt[1], sx, sy))
        if _yd_dist(c[0], c[1], alt[0], alt[1], sx, sy) > TALK_NEAR_ALT_YD:
            c = None
    elif len(rows) == 1:
        c = rows[0]

    w_pts = []
    for s in exec_wins:
        ok_alt = (alt is None) or (_yd_dist(s["x"], s["y"], alt[0], alt[1], sx, sy) <= TALK_NEAR_ALT_YD)
        ok_c = (c is not None) and (_yd_dist(s["x"], s["y"], c[0], c[1], sx, sy) <= TALK_NEAR_ALT_YD)
        if ok_alt or ok_c:
            w_pts.append((s["x"], s["y"]))

    if c is not None:
        mw = max(_yd_dist(w[0], w[1], c[0], c[1], sx, sy) for w in w_pts) if w_pts else None
        if mw is None or mw <= TALK_TRUST_WIN_YD:
            return (c[0], c[1], c[2], "classic-db")

    if w_pts:
        xs = sorted(w[0] for w in w_pts)
        ys = sorted(w[1] for w in w_pts)
        n = len(w_pts)
        mx = xs[n // 2] if (n % 2) else (xs[n // 2 - 1] + xs[n // 2]) / 2.0
        my = ys[n // 2] if (n % 2) else (ys[n // 2 - 1] + ys[n // 2]) / 2.0
        return (mx, my, c[2] if c is not None else None, "median_win")

    if alt is not None:
        return (alt[0], alt[1], None, "listed")
    return (None, None, None, "none")


def query_3d_stand_cell(mx, my, target_z=None, walkgrid_path=None, mapid=1453):
    """Query ALL standable 3D floors at (mx, my) in walkgrid_dd.npz.

    Returns dict: ok, floors, z, clr_yd, dz, open_sky.
    When target_z is given, selects the standable floor closest to target_z
    so multi-floor interiors (ground vs upstairs) verify exact floor matching.
    """
    gp = walkgrid_path if walkgrid_path is not None else npv2.default_walkgrid_path(mapid)
    if not gp or not os.path.isfile(gp):
        return {"ok": False, "floors": None, "z": None, "clr_yd": None, "dz": None, "open_sky": None}
    g = npv2._load_grid3d_arrays(gp)
    wx_w = cm.SW_WORLD_X0 - float(my) * cm.SW_WORLD_SY
    wy_w = cm.SW_WORLD_Y0 - float(mx) * cm.SW_WORLD_SX
    ci = int(math.floor((wx_w - g["x0"]) / g["c"]))
    cj = int(math.floor((wy_w - g["y0"]) / g["c"]))
    if ci < 0 or ci >= g["nci"] or cj < 0 or cj >= g["ncj"]:
        return {"ok": False, "floors": 0, "z": None, "clr_yd": 0.0, "dz": None, "open_sky": 0}

    cid = ci * g["ncj"] + cj
    s = int(g["cs"][cid])
    e = int(g["cs"][cid + 1])
    floors = []
    for k in range(s, e):
        ff = int(g["ff"][k])
        if not (ff & 1):
            continue
        floors.append((float(g["fz"][k]), float(g["clr"][k]) * g["c"], bool(ff & 2)))
    if not floors:
        return {"ok": True, "floors": 0, "z": None, "clr_yd": 0.0, "dz": None, "open_sky": 0}

    if target_z is not None:
        best = min(floors, key=lambda fl: abs(fl[0] - float(target_z)))
        dz = abs(best[0] - float(target_z))
    else:
        open_f = [fl for fl in floors if fl[2]]
        best = max(open_f, key=lambda fl: fl[0]) if open_f else min(floors, key=lambda fl: fl[0])
        dz = None
    return {
        "ok": True,
        "floors": len(floors),
        "z": round(best[0], 2),
        "clr_yd": round(best[1], 2),
        "dz": round(dz, 2) if dz is not None else None,
        "open_sky": sum(1 for fl in floors if fl[2]),
    }


def _parse_first_pos(pos_field):
    if not pos_field:
        return None
    first = str(pos_field).split(";")[0].strip()
    parts = first.split(",")
    if len(parts) < 2:
        return None
    x, y = _ffloat(parts[0]), _ffloat(parts[1])
    return (x, y) if (x is not None and y is not None) else None


def _in_band(d, crowded):
    return d is not None and PREF_MIN_YD <= d <= (CROWD_MAX_YD if crowded else PREF_MAX_YD)


def _stand_policy(r, crowded_now=False):
    trust = str(r.get("trust_src") or "unknown").strip()
    d = _ffloat(r.get("dist_yd")) if trust == "classic-db" else None
    # A missing crowd classification is not evidence of an uncrowded location.
    crowd = crowded_now or str(r.get("crowded")).lower() not in ("0", "false")
    locked = (str(r.get("locked")).lower() in ("1", "true")
              and str(r.get("crowded")).lower() in ("0", "1", "true", "false")
              and _in_band(d, crowd))
    return dict(trust_src=trust, dist_yd=d, cluster_yd=_ffloat(r.get("cluster_yd")),
                locked=locked, crowded=crowd, status="locked" if locked else "pending_field")


def build_canonical_stands(nav_dir, mapid=1453, data_dir=None, walkgrid_path=None):
    """Build deterministic canonical stand rows for all fixed NPCs with proven windows.

    Returns (rows_list, summary_dict).
    """
    nav_dir = os.path.abspath(nav_dir)
    if data_dir is None:
        # <wowhelper>/data/nav/<map> -> <wowhelper>/data
        data_dir = os.path.dirname(os.path.dirname(nav_dir))
    sx, sy = map_scale(nav_dir, mapid=mapid)
    hazards = _load_nogo_hazards(nav_dir, sx, sy)
    patrol_ids = _load_patrol_ids(nav_dir, sx, sy)
    cdb_spawns = _load_cdb_spawns(data_dir, mapid=mapid)
    floor_zs = _load_floor_z(data_dir, mapid=mapid)
    crowd_ids = _load_crowd_npcs(nav_dir)

    targets = {}
    roaming_ids = set()
    for r in _read_tsv(os.path.join(nav_dir, "targets.tsv")):
        nid = str(r.get("npc_id") or "").strip()
        if not nid:
            continue
        roles = [tok.strip().lower() for tok in (r.get("roles") or "").split(",") if tok.strip()]
        if "roaming" in roles:
            roaming_ids.add(nid)
        targets[nid] = {
            "alt": _parse_first_pos(r.get("positions")),
            "roles": roles,
            "state": (r.get("state") or "").strip(),
        }

    # Collect proven window stands per NPC
    spots_by_npc = {}
    exec_win_by_npc = {}
    for idx, r in enumerate(_read_tsv(os.path.join(nav_dir, "spots.tsv"))):
        nid = str(r.get("npc_id") or "").strip()
        if not nid:
            continue
        if (r.get("src") or "").strip() != "exec":
            continue
        ev = (r.get("event") or "").strip().lower()
        fc = _ffloat(r.get("facing"))
        x, y = _ffloat(r.get("x")), _ffloat(r.get("y"))
        t_val = _ffloat(r.get("t"), float(idx))
        if x is None or y is None or fc is None:
            continue
        if ev == "window":
            rec = {"x": x, "y": y, "facing": fc % 360.0, "t": t_val, "source": "exec_window"}
            spots_by_npc.setdefault(nid, []).append(rec)
            exec_win_by_npc.setdefault(nid, []).append(rec)

    for idx, r in enumerate(_read_tsv(os.path.join(nav_dir, "demo_stands.tsv"))):
        nid = str(r.get("npc_id") or "").strip()
        if not nid or str(r.get("window") or "0").strip() != "1":
            continue
        x, y = _ffloat(r.get("x")), _ffloat(r.get("y"))
        fc = _ffloat(r.get("heading"))
        if x is None or y is None:
            continue
        rec = {
            "x": x,
            "y": y,
            "facing": (fc % 360.0) if fc is not None else None,
            "t": 0.0,
            "source": "demo_window",
        }
        spots_by_npc.setdefault(nid, []).append(rec)

    if walkgrid_path is None:
        walkgrid_path = npv2.default_walkgrid_path(mapid)
    has_grid = bool(walkgrid_path and os.path.isfile(walkgrid_path))

    rows = []
    skipped = {
        "patrol": 0,
        "roaming": 0,
        "no_trust": 0,
        "no_valid_cand": 0,
    }
    in_pref_band = 0
    tightened = 0

    def _npc_sort_key(n):
        return (0, int(n)) if n.isdigit() else (1, n)

    for nid in sorted(spots_by_npc.keys(), key=_npc_sort_key):
        if nid in patrol_ids:
            skipped["patrol"] += 1
            continue
        if nid in roaming_ids:
            skipped["roaming"] += 1
            continue
        tinfo = targets.get(nid, {})
        alt = tinfo.get("alt")
        tx, ty, cdb_z, trust_src = _trusted_pos(
            nid, alt, exec_win_by_npc.get(nid, []), cdb_spawns, sx, sy
        )
        if tx is None or ty is None:
            skipped["no_trust"] += 1
            continue
        if cdb_z is None:
            cdb_z = floor_zs.get(nid)

        raw_cands = spots_by_npc[nid]
        # Track worst historical distance in spots.tsv to measure creep tightening
        max_hist_d = 0.0
        for s in raw_cands:
            d0 = _yd_dist(s["x"], s["y"], tx, ty, sx, sy)
            if d0 <= TALK_PROVEN_YD and d0 > max_hist_d:
                max_hist_d = d0

        scored = []
        is_crowd = nid in crowd_ids
        min_d = HARD_MIN_YD if trust_src == "classic-db" else 0.0
        for s in raw_cands:
            x, y = s["x"], s["y"]
            d = _yd_dist(x, y, tx, ty, sx, sy)
            if d < min_d or d > TALK_REACH_YD:
                continue
            if _in_hazard(x, y, hazards, sx, sy) is not None:
                continue
            g3 = query_3d_stand_cell(x, y, target_z=cdb_z, walkgrid_path=walkgrid_path, mapid=mapid) if has_grid else {
                "ok": False, "floors": None, "z": None, "clr_yd": None, "dz": None, "open_sky": None
            }
            if has_grid and g3["ok"] and g3["floors"] == 0:
                continue

            wins = sum(1 for o in raw_cands if _yd_dist(x, y, o["x"], o["y"], sx, sy) <= CLUSTER_YD)
            crowd_pen = 0 if (not is_crowd or (CROWD_MIN_YD <= d <= CROWD_MAX_YD)) else 1
            if trust_src == "classic-db":
                if PREF_MIN_YD <= d <= PREF_MAX_YD:
                    dist_tier = 0
                elif 1.2 <= d < PREF_MIN_YD:
                    dist_tier = 1
                elif PREF_MAX_YD < d <= TALK_REACH_YD:
                    dist_tier = 2
                else:
                    dist_tier = 3
            else:
                # Trusted pos is median of proven stands / listed pos: distance is cluster tightness
                dist_tier = 0 if d <= 1.5 else 1

            floor_pen = 0
            if g3.get("dz") is not None and g3["dz"] > FLOOR_DZ_MAX:
                floor_pen = 1

            clr_yd = g3.get("clr_yd")
            # Strictly penalize wall/counter-hugging cells (clr == 0) below unobstructed stands
            wall_pen = 1 if (clr_yd is not None and clr_yd < 0.4) else 0
            if clr_yd is None:
                clr_tier = 0
            elif clr_yd >= 0.8:
                clr_tier = 0
            elif clr_yd >= 0.4:
                clr_tier = 1
            else:
                clr_tier = 2

            src_tier = 0 if s["source"] == "exec_window" else 1
            aim_target = AIM_YD if trust_src == "classic-db" else 0.0
            aim_score = abs(d - aim_target) - min(wins, 10) * 0.05
            # Prefer verified in-band windows over other safe windows. A
            # fallback may remain in the audit table without becoming a lock.
            proven_band = (trust_src == "classic-db" and _in_band(d, is_crowd)
                           and not floor_pen and not wall_pen
                           and (not has_grid or (g3["ok"] and g3["floors"] and clr_tier == 0)))
            key = (not proven_band, floor_pen, wall_pen, crowd_pen, dist_tier, clr_tier, src_tier, aim_score, -s["t"])
            scored.append((key, s, d, wins, g3))

        if not scored:
            skipped["no_valid_cand"] += 1
            continue

        scored.sort(key=lambda item: item[0])
        _key, best, best_d, best_wins, g3 = scored[0]
        bx, by = round(best["x"], 4), round(best["y"], 4)
        actual = _yd_dist(bx, by, tx, ty, sx, sy) if trust_src == "classic-db" else None
        locked = not _key[0] and _in_band(actual, is_crowd)
        if _in_band(actual, is_crowd):
            in_pref_band += 1
        if actual is not None and max_hist_d - best_d >= 0.3:
            tightened += 1
        wins_for_center = exec_win_by_npc.get(nid) or raw_cands
        mx = median(s["x"] for s in wins_for_center)
        my = median(s["y"] for s in wins_for_center)

        rows.append({
            "npc_id": nid,
            "x": round(best["x"], 4),
            "y": round(best["y"], 4),
            "facing": round(best["facing"], 1) if best["facing"] is not None else None,
            "dist_yd": actual,
            "cluster_yd": _yd_dist(bx, by, mx, my, sx, sy),
            "crowded": is_crowd,
            "status": "locked" if locked else "pending_field",
            "z": g3.get("z"),
            "clr_yd": g3.get("clr_yd"),
            "floors": g3.get("floors"),
            "wins": int(best_wins),
            "source": best["source"],
            "locked": locked,
            "trust_src": trust_src,
            "max_hist_d": round(max_hist_d, 2),
        })

    summary = {
        "mapid": int(mapid),
        "locked_count": sum(1 for r in rows if r["locked"]),
        "pending_count": sum(1 for r in rows if not r["locked"]),
        "in_pref_band_2_35": in_pref_band,
        "tightened_from_creep": tightened,
        "has_3d_grid": has_grid,
        "skipped": skipped,
        "patrol_excluded": sorted(patrol_ids, key=_npc_sort_key),
        "roaming_excluded": sorted(roaming_ids, key=_npc_sort_key),
    }
    return rows, summary


def write_canonical_stands(path, rows):
    """Write canonical_stands.tsv with UTF-8 + LF atomically."""
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp.%d" % os.getpid()
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(CANONICAL_COLS) + "\n")
        for r in rows:
            meta = _stand_policy(r)
            vals = [
                str(r["npc_id"]),
                "%.4f" % float(r["x"]),
                "%.4f" % float(r["y"]),
                "%.1f" % float(r["facing"]) if r.get("facing") is not None else "-",
                "%.6f" % meta["dist_yd"] if meta["dist_yd"] is not None else "",
                "%.2f" % float(r["z"]) if r.get("z") is not None else "-",
                "%.2f" % float(r["clr_yd"]) if r.get("clr_yd") is not None else "-",
                str(int(r["floors"])) if r.get("floors") is not None else "-",
                str(int(r.get("wins", 1))),
                str(r.get("source") or "exec_window"),
                "1" if meta["locked"] else "0",
                meta["trust_src"],
                "%.6f" % meta["cluster_yd"] if meta["cluster_yd"] is not None else "",
                "1" if meta["crowded"] else "0",
                meta["status"],
            ]
            f.write("\t".join(vals) + "\n")
    os.replace(tmp, path)


def load_canonical_stands(nav_dir):
    """Load canonical_stands.tsv with mtime/size cache. Returns {npc_id: dict}."""
    if not nav_dir:
        return {}
    path = os.path.abspath(os.path.join(nav_dir, CANONICAL_FILE))
    try:
        st = os.stat(path)
    except OSError:
        _CANON_CACHE.pop(path, None)
        return {}
    sig = (int(st.st_mtime_ns), int(st.st_size))
    try:
        labels = os.stat(os.path.join(nav_dir, "label_probe.tsv"))
        sig += (labels.st_mtime_ns, labels.st_size)
    except OSError:
        pass
    hit = _CANON_CACHE.get(path)
    if hit is not None and hit[0] == sig:
        return hit[1]
    out = {}
    crowd = _load_crowd_npcs(nav_dir)
    for r in _read_tsv(path):
        nid = str(r.get("npc_id") or "").strip()
        x, y = _ffloat(r.get("x")), _ffloat(r.get("y"))
        if not nid or x is None or y is None:
            continue
        out[nid] = {
            "npc_id": nid,
            "x": x,
            "y": y,
            "facing": _ffloat(r.get("facing")),
            "z": _ffloat(r.get("z")),
            "clr_yd": _ffloat(r.get("clr_yd")),
            "floors": _fint(r.get("floors"), -1) if str(r.get("floors") or "-").strip() != "-" else None,
            "wins": _fint(r.get("wins"), 1),
            "source": (r.get("source") or "").strip() or "canonical",
        }
        out[nid].update(_stand_policy(r, nid in crowd))
    _CANON_CACHE[path] = (sig, out)
    return out


def clear_cache():
    """Reset in-process cache (used by tests)."""
    _CANON_CACHE.clear()


def get_canonical_stand(m, nid):
    """Return locked canonical stand dict for nid on NavMap m, or None."""
    if m is None or nid is None:
        return None
    nav_dir = getattr(m, "dir", None)
    if not nav_dir:
        return None
    rec = load_canonical_stands(nav_dir).get(str(nid))
    if rec is None or not rec.get("locked"):
        return None
    return rec


def should_skip_spot_write(m, nid, x, y, max_cluster_yd=CREEP_LOCK_RADIUS_YD):
    """Return (True, canonical_rec) when nid has a locked canonical stand in this
    spawn cluster, stopping outward spot creep in spots.tsv on routine revisits.
    """
    cs = get_canonical_stand(m, nid)
    if cs is None:
        return False, None
    try:
        d = m.yd_dist(float(x), float(y), cs["x"], cs["y"])
    except Exception:
        sx, sy = map_scale(getattr(m, "dir", ""), getattr(m, "mapid", 1453))
        d = _yd_dist(float(x), float(y), cs["x"], cs["y"], sx, sy)
    if d <= float(max_cluster_yd):
        return True, cs
    return False, cs


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build or audit canonical_stands.tsv for a map")
    ap.add_argument("--map", type=int, default=1453, help="Map ID (default 1453)")
    ap.add_argument("--nav-dir", default="", help="Override data/nav/<map> directory")
    ap.add_argument("--walkgrid", default="", help="Override walkgrid_dd.npz path")
    ap.add_argument("--write", action="store_true", help="Write canonical_stands.tsv")
    ap.add_argument("--json", action="store_true", help="Print JSON summary")
    args = ap.parse_args(argv)

    nav_dir = args.nav_dir or os.path.join(HERE, "data", "nav", str(args.map))
    wg = args.walkgrid or None
    rows, summary = build_canonical_stands(nav_dir, mapid=args.map, walkgrid_path=wg)
    out_path = os.path.join(nav_dir, CANONICAL_FILE)
    if args.write:
        write_canonical_stands(out_path, rows)
        summary["written_path"] = out_path

    if args.json:
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        print(
            "canonical_stands map=%d locked=%d pref_2_35=%d tightened=%d 3d=%s skipped=%s"
            % (
                summary["mapid"],
                summary["locked_count"],
                summary["in_pref_band_2_35"],
                summary["tightened_from_creep"],
                summary["has_3d_grid"],
                summary["skipped"],
            )
        )
        if args.write:
            print("wrote %s" % out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
