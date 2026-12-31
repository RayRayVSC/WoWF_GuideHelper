# -*- coding: ascii -*-
"""walk_dedup.py - Redundant walk-ingest skip gate for navdrive.py.

When a completed walk2 leg runs cleanly over already-verified known ground
without any new safety or geometry facts (no stalls, contacts, reflex jumps,
combat, swim, falls, unseen/close-up water or void cells, or unseen/longer
step-downs, and no reverse-unverified / seed-only / connector / explore leg
edges), appending hundreds of duplicate rows to walked.tsv/mmcover.tsv/
open.tsv/stepdown.tsv forces an expensive 22 GB incremental graph rebuild and
a 2.85 GB build_v1.pkl rewrite (~90 s after arrival) while inflating the
30M-edge graph.

This module lives outside navmap.py so navmap._SOURCE_MD5 stays unchanged and
the existing build_v1.pkl remains valid. Every check fails open: any doubt or
unexpected data falls back to full navmap.ingest_walk().
"""
import math

import navmap


def _ang_diff(a, b):
    d = abs((a - b) % 360.0)
    return 360.0 - d if d > 180.0 else d


def _has_slide_contact(m, rows):
    """Exact same slide-contact detector as navmap.ingest_walk."""
    cos_lim = math.cos(math.radians(navmap.SLIDE_DEG))
    prev = None
    for r in rows:
        f1 = r["flags1"]
        ok = (f1 is not None and (f1 & (1 << navmap.F1_POS_VALID))
              and not (f1 & navmap.F1_DIRTY) and r["facing"] is not None)
        if ok and prev is not None and "W" in (r.get("keys") or ""):
            mx = (r["x"] - prev["x"]) * m.sx
            my = (r["y"] - prev["y"]) * m.sy
            mv = math.hypot(mx, my)
            hx = math.cos(math.radians(r["facing"]))
            hy = math.sin(math.radians(r["facing"]))
            if 0.04 < mv < 3.0:
                cosang = (mx / mv) * hx + (my / mv) * hy
                if cosang < cos_lim:
                    wx = hx - cosang * (mx / mv)
                    wy = hy - cosang * (my / mv)
                    if math.hypot(wx, wy) > 1e-6:
                        return True
        prev = r if ok else None
    return False


def stepdown_evidence(m):
    """Use the compact engine's filtered records. Legacy NavMap filters on load."""
    evidence = getattr(getattr(m, "_corridor_engine", None), "stepdown_evidence", None)
    if evidence is not None:
        return evidence
    return getattr(m, "stepdowns", None) or (), getattr(m, "stepdown_air", None) or {}


def _stepdown_already_known(m, ep):
    """True when step-down episode ep is already covered by a known record in m.stepdowns
    within 2.0 yd and 60 deg with compatible kind and at least as long recorded airtime.
    A real 'drop' is only matched by an existing 'drop' record (never masked by stairs/step)."""
    ax, ay = m.to_yd(ep["x0"], ep["y0"])
    bx, by = m.to_yd(ep["x1"], ep["y1"])
    mx, my = 0.5 * (ax + bx), 0.5 * (ay + by)
    eh = float(ep.get("heading", 0.0))
    ems = float(ep.get("longest_ms", ep.get("ms", 0.0)))
    need_drop = (ep.get("kind") == "drop")
    records, air = stepdown_evidence(m)
    for (ka, kb, khd, kv, kd) in records:
        if need_drop and kd != "drop":
            continue
        kmx, kmy = 0.5 * (ka[0] + kb[0]), 0.5 * (ka[1] + kb[1])
        if math.hypot(mx - kmx, my - kmy) > 2.0:
            continue
        if _ang_diff(eh, khd) > 60.0:
            continue
        rec_ms = float(air.get(tuple(kv), 0.0))
        if rec_ms >= ems:
            return True
    return False


def _has_unseen_water_or_void(m, res, csv_path):
    """True when any water or void cell file adds new safety info not already known to m.

    For close-up minimap water (sn is None or sn <= MM_NEAR_YD), navmap marks all 4 cells
    of grid_cells4(x, y) as buffered water (not mm_far): require all 4 cells to already be
    present in water_src AND not merely far-only (mm_far).
    """
    water_src = getattr(m, "water_src", None) or {}
    mm_far = getattr(m, "mm_far", None) or set()
    known_void = getattr(m, "void", None) or set()
    near_yd = float(getattr(navmap, "MM_NEAR_YD", 25.0))
    for wf in navmap.water_files_for(res, csv_path):
        for (x, y, sn) in navmap.read_cell_file(wf):
            if sn is None or sn <= near_yd:
                for c in m.grid_cells4(x, y):
                    if c not in water_src or c in mm_far:
                        return True
            else:
                c = m.grid_cell(x, y)
                if c not in water_src:
                    return True
    for vf in navmap.water_files_for(res, csv_path, "void"):
        for (x, y, _sn) in navmap.read_cell_file(vf):
            c = m.grid_cell(x, y)
            if c not in known_void:
                return True
    return False


def _leg_needs_learning(leg):
    """True when the planned leg itself uses any unverified, reverse-unverified, seed-only,
    connector, or explore segment whose traversal should be ingested into the map."""
    if not leg:
        return False
    for pt in leg[1:]:
        flags = pt.get("flags") or ()
        if "explore" in flags:
            return True
        edges = pt.get("edges")
        if edges:
            es = set(edges)
            if "ru" in es or "c" in es:
                return True
            if not (es & set(("fx", "rx"))):
                return True
    return False


def _check_track_coverage(m, clean_pts, max_yd, min_verified_frac):
    """Verify every sampled clean point's own cell is known (VERIFIED or SEED, never
    WATER/BLOCKED/HAZARD/UNKNOWN) and at least min_verified_frac (default 1.0) lies
    within max_yd of a VERIFIED cell. Returns (ok, verified_frac, reason)."""
    if not clean_pts:
        return False, 0.0, "no clean points"
    cls = getattr(m, "cls", None)
    if not cls:
        return False, 0.0, "empty map cls"
    # Sample at least every ~1.0 yd plus first and last points
    sampled = [clean_pts[0]]
    lx, ly = clean_pts[0]
    for (x, y) in clean_pts[1:-1]:
        if m.yd_dist(lx, ly, x, y) >= 1.0:
            sampled.append((x, y))
            lx, ly = x, y
    if len(clean_pts) > 1:
        sampled.append(clean_pts[-1])

    rad = int(math.ceil(max_yd)) + 1
    ver_hits = 0
    for (x, y) in sampled:
        wx, wy = m.to_yd(x, y)
        cx, cy = m.cell_of_yd(wx, wy)
        own = cls.get((cx, cy), navmap.UNKNOWN)
        if own not in (navmap.VERIFIED, navmap.SEED):
            return False, 0.0, "point %.4f,%.4f on cell class %s" % (
                x, y, navmap.CLASS_NAMES.get(own, str(own)))
        has_ver = (own == navmap.VERIFIED)
        if not has_ver:
            for di in range(-rad, rad + 1):
                for dj in range(-rad, rad + 1):
                    if cls.get((cx + di, cy + dj)) != navmap.VERIFIED:
                        continue
                    d = math.hypot((cx + di + 0.5) - wx, (cy + dj + 0.5) - wy)
                    if d <= max_yd:
                        has_ver = True
                        break
                if has_ver:
                    break
        if has_ver:
            ver_hits += 1
    frac = float(ver_hits) / float(len(sampled))
    if frac < min_verified_frac:
        return False, frac, "verified share %.0f%% < %.0f%%" % (frac * 100.0, min_verified_frac * 100.0)
    return True, frac, "ok"


def _int_field(res, key):
    v = (res or {}).get(key)
    if v in (None, "", "-"):
        return 0
    try:
        return int(float(v))
    except (ValueError, TypeError):
        return 1


def try_skip_redundant_ingest(drv, res, run_id, mode, forced, zone_leg, ov_free,
                              combat_stall, stepdown_max_ms, minimap_ok, leg=None):
    """Decide whether a completed walk2 leg can safely skip appending to map logs.

    Returns (skipped, info_dict, detail_str). When skipped is False, the caller
    must run the normal Driver.ingest() path unchanged.
    """
    cfg = drv.cfg
    if not cfg.get("skip_redundant_walk_ingest", False):
        return False, None, "switch off"
    m = drv.m
    if not getattr(m, "built", False) or m.build_held():
        return False, None, "map already dirty/held"
    if (res or {}).get("result") != "arrived":
        return False, None, "result=%s" % (res or {}).get("result")
    if mode != "known ground" or forced or zone_leg or ov_free is not None or combat_stall:
        return False, None, "mode=%s forced=%s zone=%s" % (mode, forced, zone_leg)
    if _leg_needs_learning(leg):
        return False, None, "leg has unverified/reverse/connector/explore edges"
    if str(res.get("combat_end", "")).strip() == "1" or _int_field(res, "combat_ms") > 0:
        return False, None, "combat seen"
    if _int_field(res, "stall_jumps") > 0 or (res.get("stall_jump_at") or "-") not in ("-", "") or \
            (res.get("stall_jump_failed") or "-") not in ("-", ""):
        return False, None, "reflex jump seen"
    if (res.get("contact") or "-") not in ("-", ""):
        return False, None, "contact=%s" % res.get("contact")
    if (res.get("stall") or "-") not in ("-", ""):
        return False, None, "stall=%s" % res.get("stall")
    if not minimap_ok:
        return False, None, "minimap zoom not ok"
    csv_path = res.get("csv")
    if not csv_path:
        return False, None, "no csv"

    try:
        rows = navmap.read_exec_csv(csv_path)
        if not rows:
            return False, None, "empty csv"
        eff_fall, _standing = navmap.falling_rows(m, rows)
        clean_pts = []
        last_track_pts = []
        for ri, r in enumerate(rows):
            f1 = r["flags1"]
            if f1 is None:
                continue
            if f1 & ((1 << navmap.F1_SWIM) | (1 << navmap.F1_SUBMERGED)
                     | (1 << navmap.F1_DEAD) | (1 << navmap.F1_GHOST)
                     | (1 << navmap.F1_COMBAT)):
                return False, None, "hazard/combat flag 0x%X" % f1
            if f1 & (1 << navmap.F1_POS_VALID):
                last_track_pts.append((r["x"], r["y"]))
            f1c = (f1 & ~(1 << navmap.F1_FALLING)) if ((f1 & (1 << navmap.F1_FALLING)) and not eff_fall[ri]) else f1
            if (f1c & (1 << navmap.F1_POS_VALID)) and not (f1c & navmap.F1_DIRTY):
                clean_pts.append((r["x"], r["y"]))
        if _has_slide_contact(m, rows):
            return False, None, "inferred slide contact"
        if _has_unseen_water_or_void(m, res, csv_path):
            return False, None, "unseen water or void cell"

        eps, places = navmap.detect_stepdowns(m, rows)
        stepdowns = 0
        stepdown_max = 0.0
        jumps_air = 0
        jump_air_max = 0.0
        for e in eps:
            if e["kind"] == "jump":
                jumps_air += 1
                jump_air_max = max(jump_air_max, float(e["longest_ms"]))
                continue
            if e.get("sparse"):
                return False, None, "sparse stepdown episode"
            stepdowns += 1
            stepdown_max = max(stepdown_max, float(e["longest_ms"]))
            if stepdown_max > stepdown_max_ms:
                return False, None, "stepdown_too_long %.0f > %.0f" % (stepdown_max, stepdown_max_ms)
            if not _stepdown_already_known(m, e):
                return False, None, "new or longer %s at %.4f,%.4f" % (e.get("kind", "stepdown"), e["x0"], e["y0"])

        max_yd = float(cfg.get("skip_redundant_walk_yd", 1.5))
        min_ver = float(cfg.get("skip_redundant_verified_pct", 1.0))
        cov_ok, ver_frac, cov_why = _check_track_coverage(m, clean_pts, max_yd, min_ver)
        if not cov_ok:
            return False, None, cov_why

        # Safe to skip: update last_track.json (in CACHE_SIG_SKIP) and return full info dict
        try:
            if last_track_pts:
                m.update_last_track(last_track_pts, run_id)
        except Exception:
            pass
        state = (res.get("mm_mode") or "").strip()
        if state not in ("out", "in", "mixed"):
            nin = sum(1 for r in rows if r["flags1"] is not None and r["flags1"] & (1 << navmap.F1_INDOORS))
            state = "in" if nin * 2 > len(rows) else "out"
        info = {
            "rows": len(rows),
            "clean": len(clean_pts),
            "swim": 0,
            "fall": 0,
            "stall": 0,
            "water_cells": 0,
            "void_cells": 0,
            "ground_cells": 0,
            "stepdowns": stepdowns,
            "stepdown_max_ms": stepdown_max,
            "standing_falling": places,
            "episodes": eps,
            "stepdown_too_long": False,
            "jumps_airborne": jumps_air,
            "jump_air_max_ms": jump_air_max,
            "state": state,
            "skipped_redundant": True,
            "verified_frac": ver_frac,
        }
        detail = "%d clean rows, %.0f%% verified within %.1f yd" % (len(clean_pts), ver_frac * 100.0, max_yd)
        return True, info, detail
    except Exception as e:
        return False, None, "error: %s" % e
