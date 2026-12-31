#!/usr/bin/env python3
# -*- coding: ascii -*-
"""corridor_smooth.py - Phase 3 3D-corridor curvature smoother & Rule 2/3 route optimizer.

Takes planned walk2 waypoints (either live CorridorMap dicts from nav_planner_v2 or
standalone route_*.txt files) and removes unnecessary zigzags, S-kinks, spurious
turn-stops, and over-conservative narrow flags while certifying every modified chord
against 3D clearance, water, hazards, closed_places, levels, and nostep boundaries.

Design goals (CLAUDE.md walking route rules + Phase 3 plan):
  - Rule 1: never introduces walking pace outside 3.0 yd of NPC stands.
  - Rule 2: collapses opposite-sign bends closer than 4.6 yd (~0.5 s at 9.1 yd/s)
            using corridor-safe elastic shortcuts (minimum-bend DP).
  - Rule 3: rounds open-street corners (R >= 3.2 yd) into smooth 'curve'-flagged
            circular arcs (supported natively by WowHelperNav.cs CurveSeg/CurveTurnAhead)
            and drops spurious 'stop'/'narrow' flags where 3D clearance is open.
  - Safety invariant: every modified segment is certified against hazards, water,
            closed barriers, avoid areas, and multi-floor/nostep zones; if any
            span regresses Rule 2/3 metrics or fails certification, the original
            span is preserved verbatim.

Pure ASCII, LF line endings, no tabs. Strictly offline / read-only toward WoW.
"""
from __future__ import print_function

import io
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import corridor_map as cm  # noqa: E402

# Rule 2 & 3 geometric constants (aligned with rules_check.py & WowHelperNav.cs)
RULE2_GAP_YD = 4.60         # 0.5 s at 9.1 yd/s (+ small margin above 4.55 yd)
BEND_DEG = 8.0              # 2 x TnCalmDeadDeg (4 deg)
BEND_MERGE_YD = 1.0
STOP_TURN_DEG = 35.0
CORNER_RUN_DEG = 50.0
CORNER_NARROW_DEG = 40.0
CORNER_WALK_DEG = 75.0
MIN_SEG_YD = 0.50
MAX_SEG_YD = 28.0
MIN_ARC_RADIUS_YD = 3.20    # Phase 3 minimum turning radius R >= 3.2 yd
FLOOR_GUARD_YD = 2.0        # P7 multi-floor / nostep buffer

PROTECTED_FLAGS = frozenset(("tp", "jump", "slow", "explore", "noedge", "door"))


def norm180(deg):
    a = math.fmod(deg, 360.0)
    if a <= -180.0:
        a += 360.0
    elif a > 180.0:
        a -= 360.0
    return a


def signed_turn_deg(ax, ay, bx, by, cx, cy):
    """Signed turn angle in degrees at B along A -> B -> C (+ = left/CCW, - = right/CW)."""
    v1x, v1y = bx - ax, by - ay
    v2x, v2y = cx - bx, cy - by
    l1 = math.hypot(v1x, v1y)
    l2 = math.hypot(v2x, v2y)
    if l1 <= 1e-6 or l2 <= 1e-6:
        return 0.0
    h1 = math.degrees(math.atan2(v1y, v1x))
    h2 = math.degrees(math.atan2(v2y, v2x))
    return norm180(h2 - h1)


def perp_dist_yd(px, py, ax, ay, bx, by):
    dx = bx - ax
    dy = by - ay
    l2 = dx * dx + dy * dy
    if l2 <= 1e-12:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
    return math.hypot(px - (ax + dx * t), py - (ay + dy * t))


def count_route_metrics(pts_xy, modes, flags_list):
    """Measure Rule-2 reversal pairs (at 9.1 yd/s) and Rule-3 predicted stops on a polyline.

    Matches rules_check.py route definitions closely enough to guarantee monotonic
    non-regression during self-certification.
    """
    n = len(pts_xy)
    if n < 3:
        return 0, 0
    # Cumulative arc distance
    s = [0.0] * n
    for i in range(1, n):
        s[i] = s[i - 1] + math.hypot(
            pts_xy[i][0] - pts_xy[i - 1][0],
            pts_xy[i][1] - pts_xy[i - 1][1],
        )

    bends = []
    stops = 0
    for i in range(1, n - 1):
        fl = flags_list[i]
        is_jump = "jump" in fl
        is_tp = "tp" in fl or "tp" in flags_list[i + 1]
        if is_tp:
            continue
        ang = signed_turn_deg(
            pts_xy[i - 1][0], pts_xy[i - 1][1],
            pts_xy[i][0], pts_xy[i][1],
            pts_xy[i + 1][0], pts_xy[i + 1][1],
        )
        abs_a = abs(ang)
        if not is_jump:
            in_curve = ("curve" in flags_list[i - 1]) and ("curve" in fl) and ("curve" in flags_list[i + 1])
            if "stop" in fl:
                stops += 1
            elif not in_curve:
                is_walk = (modes[i] == "walk") or (modes[i + 1] == "walk")
                is_narrow = ("narrow" in fl) or ("narrow" in flags_list[i + 1])
                thr = CORNER_WALK_DEG if is_walk else (CORNER_NARROW_DEG if is_narrow else CORNER_RUN_DEG)
                if abs_a > thr:
                    stops += 1
        if abs_a >= BEND_DEG:
            sgn = 1 if ang > 0.0 else -1
            if bends and bends[-1][1] == sgn and (s[i] - bends[-1][0]) < BEND_MERGE_YD:
                bends[-1] = (s[i], sgn, bends[-1][2] + ang)
            else:
                bends.append((s[i], sgn, ang))

    r2_pairs = 0
    for k in range(1, len(bends)):
        if bends[k][1] != bends[k - 1][1]:
            if (bends[k][0] - bends[k - 1][0]) < RULE2_GAP_YD:
                r2_pairs += 1
    return r2_pairs, stops


def _shape_dist_yd(sh, x, y):
    stype = sh.get("type") or sh.get("kind")
    if stype == "circle":
        cx = sh.get("cx", sh.get("x", 0.0))
        cy = sh.get("cy", sh.get("y", 0.0))
        return max(0.0, math.hypot(x - cx, y - cy) - sh["r"])
    if cm.shape_contains_yd(sh, x, y):
        return 0.0
    pts = sh.get("pts") or sh.get("pts_yd") or ()
    if not pts:
        return 99.0
    best = 99.0
    m = len(pts)
    for k in range(m):
        ax, ay = pts[k]
        bx, by = pts[(k + 1) % m]
        d = perp_dist_yd(x, y, ax, ay, bx, by)
        if d < best:
            best = d
    return best


def _near_floor_or_nostep(x, y, guard_shapes):
    for sh in guard_shapes:
        if _shape_dist_yd(sh, x, y) <= FLOOR_GUARD_YD:
            return True
    return False


def _segment_near_floor_or_nostep(ax, ay, bx, by, guard_shapes):
    if not guard_shapes:
        return False
    dist = math.hypot(bx - ax, by - ay)
    steps = max(1, int(math.ceil(dist / 0.5)))
    for k in range(steps + 1):
        t = k / float(steps)
        if _near_floor_or_nostep(ax + (bx - ax) * t, ay + (by - ay) * t, guard_shapes):
            return True
    return False


def _segment_hits_avoid(ax, ay, bx, by, avoid_shapes):
    if not avoid_shapes:
        return False
    dist = math.hypot(bx - ax, by - ay)
    steps = max(1, int(math.ceil(dist / 0.35)))
    for k in range(steps + 1):
        t = k / float(steps)
        px = ax + (bx - ax) * t
        py = ay + (by - ay) * t
        for sh in avoid_shapes:
            if cm.shape_contains_yd(sh, px, py):
                return True
    return False


def _merge_seg_dicts(wpts, a_idx, b_idx, chord_len, min_wd, min_clr):
    """Aggregate real verified/seed/unknown evidence from wpts[a_idx+1..b_idx] onto a smoothed chord."""
    v_sum = 0.0
    s_sum = 0.0
    u_sum = 0.0
    susp = 0
    edges = set()
    for k in range(a_idx + 1, b_idx + 1):
        sg = wpts[k].get("seg")
        if sg:
            v_sum += float(sg.get("ver", 0.0))
            s_sum += float(sg.get("seed", 0.0))
            u_sum += float(sg.get("unk", 0.0))
            susp += int(sg.get("suspect", 0))
        for e in (wpts[k].get("edges") or ()):
            edges.add(e)
    tot = v_sum + s_sum + u_sum
    if chord_len > 0.0 and tot > 1e-9:
        sc = chord_len / tot
        ver_l = v_sum * sc
        seed_l = s_sum * sc
        unk_l = u_sum * sc
    else:
        ver_l, seed_l, unk_l = chord_len, 0.0, 0.0
    return {
        "len": round(chord_len, 4),
        "ver": round(ver_l, 4),
        "seed": round(seed_l, 4),
        "unk": round(unk_l, 4),
        "wdist": round(min_wd, 2) if (min_wd is not None and min_wd < 90.0) else None,
        "kclear": round(min_clr, 2) if (min_clr is not None and min_clr >= 0.0 and min_clr < 90.0) else None,
        "odist": None,
        "suspect": susp,
        "noexp": 0,
        "graph": True,
    }, sorted(edges)


def _smooth_span_dp(
    pts_xy,
    clrs,
    wds,
    a_idx,
    b_idx,
    chord_ok_fn,
    max_seg_yd=MAX_SEG_YD,
):
    """Minimum-bend / minimum-reversal DP over certified corridor chords on [a_idx .. b_idx].

    Returns kept indices (subset of range(a_idx, b_idx + 1), inclusive of endpoints).
    """
    m = b_idx - a_idx + 1
    if m <= 2:
        return [a_idx, b_idx]

    # Precompute certified chords in local indices [0 .. m-1]
    adj = [[] for _ in range(m)]
    for i in range(m - 1):
        gi = a_idx + i
        ax, ay = pts_xy[gi]
        # Always allow original consecutive step
        adj[i].append(i + 1)
        for j in range(i + 2, m):
            gj = a_idx + j
            bx, by = pts_xy[gj]
            clen = math.hypot(bx - ax, by - ay)
            if clen > max_seg_yd:
                break
            if clen < MIN_SEG_YD and gj != b_idx:
                continue
            # Corridor-adaptive deviation cap
            min_clr = 99.0
            min_wd = 99.0
            has_clr = False
            for k in range(gi, gj + 1):
                c = clrs[k]
                if c is not None and c >= 0.0:
                    has_clr = True
                    if c < min_clr:
                        min_clr = c
                w = wds[k]
                if w is not None and w < min_wd:
                    min_wd = w
            if min_wd < 3.5 or (has_clr and min_clr < 1.2):
                max_dev = 0.20
            elif not has_clr:
                max_dev = 0.55
            elif min_clr < 2.0:
                max_dev = min(0.40 * min_clr, 0.70)
            else:
                max_dev = min(0.45 * min_clr, 1.25)

            dev_ok = True
            for k in range(gi + 1, gj):
                if perp_dist_yd(pts_xy[k][0], pts_xy[k][1], ax, ay, bx, by) > max_dev:
                    dev_ok = False
                    break
            if not dev_ok:
                continue
            if chord_ok_fn(ax, ay, bx, by, gi, gj):
                adj[i].append(j)

    # DP state: (prev_local, cur_local) -> (cost_tuple, prev_prev_local, last_bend_sgn, dist_since_bend)
    # Keep state space tiny by pruning to best incoming edge per (cur, last_sgn_bucket)
    INF = (10**9, 10**9, 10**9, 1e18)
    # dp_edge[(p, u)] = (r2_pen, hard_pen, bend_pen, length_yd, prev_p, bend_sgn, dist_from_bend)
    dp = {}
    for nxt in adj[0]:
        g0, gn = a_idx, a_idx + nxt
        seg_l = math.hypot(pts_xy[gn][0] - pts_xy[g0][0], pts_xy[gn][1] - pts_xy[g0][1])
        dp[(0, nxt)] = (0, 0, 0, seg_l, -1, 0, seg_l)

    for u in range(1, m - 1):
        # Collect best incoming states into node u
        incoming = [(p, st) for (p, uu), st in dp.items() if uu == u]
        if not incoming:
            continue
        # Keep top 8 incoming states into u (by lexicographic cost) to keep O(m^2) sub-millisecond
        incoming.sort(key=lambda item: item[1][:4])
        incoming = incoming[:8]
        gu = a_idx + u
        ux, uy = pts_xy[gu]
        for v in adj[u]:
            gv = a_idx + v
            vx, vy = pts_xy[gv]
            seg_l = math.hypot(vx - ux, vy - uy)
            best_st = None
            for p, st in incoming:
                gp = a_idx + p
                ang = signed_turn_deg(pts_xy[gp][0], pts_xy[gp][1], ux, uy, vx, vy)
                abs_a = abs(ang)
                r2_p, hard_p, bend_p, tot_l, _pp, last_sgn, d_since = st
                n_r2 = r2_p
                n_hard = hard_p
                n_bend = bend_p
                n_sgn = last_sgn
                n_dist = d_since + seg_l
                if abs_a >= BEND_DEG:
                    sgn = 1 if ang > 0.0 else -1
                    n_bend += 1
                    if last_sgn != 0 and sgn != last_sgn and d_since < RULE2_GAP_YD:
                        n_r2 += 1
                    if abs_a >= STOP_TURN_DEG:
                        n_hard += 1
                    n_sgn = sgn
                    n_dist = seg_l
                cand = (n_r2, n_hard, n_bend, tot_l + seg_l, p, n_sgn, n_dist)
                if best_st is None or cand[:4] < best_st[:4]:
                    best_st = cand
            if best_st is not None:
                prev_best = dp.get((u, v))
                if prev_best is None or best_st[:4] < prev_best[:4]:
                    dp[(u, v)] = best_st

    # Pick optimal state ending at m - 1
    end_cands = [((p, m - 1), st) for (p, u), st in dp.items() if u == m - 1]
    if not end_cands:
        return list(range(a_idx, b_idx + 1))
    end_cands.sort(key=lambda item: item[1][:4])
    (p_cur, u_cur), st_cur = end_cands[0]
    rev_path = [u_cur]
    while p_cur >= 0:
        rev_path.append(p_cur)
        prev_p = st_cur[4]
        if prev_p < 0:
            break
        u_cur = p_cur
        p_cur = prev_p
        st_cur = dp[(p_cur, u_cur)]
    rev_path.reverse()
    return [a_idx + idx for idx in rev_path]


def _try_fillet_corner(ax, ay, bx, by, cx, cy, min_clr, min_wd, chord_ok_fn, orig_idx):
    """Attempt R >= 3.2 yd circular-arc fillet for an open-street sharp bend A -> B -> C.

    Returns list of (wx, wy) arc points replacing B, or None if not safe/applicable.
    """
    if min_wd is not None and min_wd < 4.5:
        return None
    if min_clr is not None and min_clr >= 0.0 and min_clr < 1.8:
        return None
    ang = signed_turn_deg(ax, ay, bx, by, cx, cy)
    theta = abs(ang)
    if theta < 34.0 or theta > 105.0:
        return None
    d_ab = math.hypot(bx - ax, by - ay)
    d_bc = math.hypot(cx - bx, cy - by)
    min_arm = min(d_ab, d_bc)
    if min_arm < 2.8:
        return None

    half_rad = math.radians(theta * 0.5)
    tan_h = math.tan(half_rad)
    sec_m1 = (1.0 / max(1e-6, math.cos(half_rad))) - 1.0
    if tan_h <= 1e-6 or sec_m1 <= 1e-6:
        return None

    max_cut = min(0.45 * min_clr, 1.15) if (min_clr is not None and min_clr >= 0.0) else 0.75
    r_max_arm = (0.42 * min_arm) / tan_h
    r_max_cut = max_cut / sec_m1
    radius = min(4.5, r_max_arm, r_max_cut)
    if radius < MIN_ARC_RADIUS_YD:
        return None

    t_len = radius * tan_h
    if t_len < 1.1:
        return None

    # Unit vectors away from B along BA and BC
    u1x, u1y = (ax - bx) / d_ab, (ay - by) / d_ab
    u2x, u2y = (cx - bx) / d_bc, (cy - by) / d_bc
    p1x, p1y = bx + u1x * t_len, by + u1y * t_len
    p2x, p2y = bx + u2x * t_len, by + u2y * t_len

    # Bisector from B toward circle center
    bisx, bisy = u1x + u2x, u1y + u2y
    blen = math.hypot(bisx, bisy)
    if blen <= 1e-6:
        return None
    bisx /= blen
    bisy /= blen
    center_dist = radius / math.cos(half_rad)
    ox, oy = bx + bisx * center_dist, by + bisy * center_dist

    # Number of interior arc points so each sub-corner <= 26 deg and sub-segment >= 0.85 yd
    arc_len = radius * math.radians(theta)
    n_seg = max(2, min(4, int(math.ceil(theta / 24.0))))
    while n_seg > 2 and (arc_len / float(n_seg)) < 0.85:
        n_seg -= 1

    a1 = math.atan2(p1y - oy, p1x - ox)
    a2 = math.atan2(p2y - oy, p2x - ox)
    da = math.radians(norm180(math.degrees(a2 - a1)))
    arc_pts = []
    for k in range(n_seg + 1):
        ak = a1 + da * (k / float(n_seg))
        arc_pts.append((ox + radius * math.cos(ak), oy + radius * math.sin(ak)))

    # Certify every new chord (A -> p1, arc chords, p2 -> C)
    chain = [(ax, ay)] + arc_pts + [(cx, cy)]
    for k in range(len(chain) - 1):
        x0, y0 = chain[k]
        x1, y1 = chain[k + 1]
        if math.hypot(x1 - x0, y1 - y0) < MIN_SEG_YD:
            return None
        if not chord_ok_fn(x0, y0, x1, y1, orig_idx, orig_idx):
            return None
    return arc_pts


def smooth_corridor_waypoints(
    waypoints,
    cmap,
    closed_places=None,
    allow_avoid=False,
    enable_fillet=True,
    relax_open_narrow=True,
):
    """Smooth CorridorMap walk2 waypoints inside verified 3D corridor margins.

    Returns (smoothed_waypoints, stats_dict). Always preserves endpoints, portals,
    jumps, levels zones, nostep areas, walk-mode segments, and real seg evidence.
    """
    n = len(waypoints)
    if n < 3 or cmap is None:
        return waypoints, {"changed": False, "r2_before": 0, "r2_after": 0, "r3_before": 0, "r3_after": 0}

    pts_xy = [cmap.to_yd(pt["x"], pt["y"]) for pt in waypoints]
    modes = [pt.get("mode", "run") for pt in waypoints]
    flags_in = [list(pt.get("flags") or []) for pt in waypoints]
    r2_before, r3_before = count_route_metrics(pts_xy, modes, flags_in)

    exact_shapes = [
        sh for sh in (getattr(cmap, "shapes", None) or ())
        if sh["cat"] in ("circle", "poly", "field", "wcircle", "wpoly")
    ]
    guard_shapes = [
        sh for sh in (getattr(cmap, "shapes", None) or ())
        if sh["cat"] in ("levels", "nostep")
    ]
    avoid_shapes = [] if allow_avoid else [
        sh for sh in (getattr(cmap, "shapes", None) or ())
        if sh["cat"] == "avoid"
    ]
    cps = closed_places if closed_places is not None else getattr(cmap, "_closed_places", None)
    hz = getattr(cmap, "hazard_cells", set()) or set()
    wt = getattr(cmap, "water_cells", set()) or set()

    clrs = []
    wds = []
    for i, pt in enumerate(waypoints):
        c_val = pt.get("clr_3d")
        sg = pt.get("seg") or {}
        if c_val is None and sg.get("kclear") is not None:
            c_val = sg.get("kclear")
        clrs.append(float(c_val) if c_val is not None else None)
        w_val = sg.get("wdist")
        wds.append(float(w_val) if w_val is not None else None)

    # Identify protected anchors
    protected = set([0, n - 1])
    for i, pt in enumerate(waypoints):
        fl = set(pt.get("flags") or ())
        if pt.get("zone") or pt.get("portal") or (fl & PROTECTED_FLAGS):
            protected.add(i)
            if "tp" in fl or "jump" in fl or "slow" in fl:
                if i > 0:
                    protected.add(i - 1)
                if i + 1 < n:
                    protected.add(i + 1)
        if pt.get("mode") == "walk":
            protected.add(i)
            if i > 0:
                protected.add(i - 1)
        if _near_floor_or_nostep(pts_xy[i][0], pts_xy[i][1], guard_shapes):
            protected.add(i)
        # Keep segment transitions where verified/unknown status changes drastically
        sg = pt.get("seg") or {}
        if float(sg.get("unk", 0.0)) > 0.01 or int(sg.get("suspect", 0)) > 0:
            protected.add(i)
            if i > 0:
                protected.add(i - 1)

    def chord_ok(ax, ay, bx, by, _gi, _gj):
        if cmap._bad_edge_yd(ax, ay, bx, by, hz, wt, exact_shapes):
            return False
        if cps:
            for cp in cps:
                if cm._crosses_closed_yd(ax, ay, bx, by, cp):
                    return False
        if _segment_near_floor_or_nostep(ax, ay, bx, by, guard_shapes):
            return False
        if avoid_shapes and _segment_hits_avoid(ax, ay, bx, by, avoid_shapes):
            return False
        return True

    # Pass 1: corridor-safe DP smoothing between consecutive protected anchors (per-span certified!)
    anchors = sorted(protected)
    kept_idx = [anchors[0]]
    for a, b in zip(anchors, anchors[1:]):
        if b <= a + 1:
            kept_idx.append(b)
            continue
        # Never smooth across a portal or walk span
        if "tp" in (waypoints[b].get("flags") or ()) or waypoints[b].get("mode") == "walk":
            for k in range(a + 1, b + 1):
                kept_idx.append(k)
            continue
        sub = _smooth_span_dp(pts_xy, clrs, wds, a, b, chord_ok)
        # Per-span monotonicity check including boundary context (a-1 .. b+1)
        ctx_lo = max(0, a - 1)
        ctx_hi = min(n - 1, b + 1)
        orig_idxs = list(range(ctx_lo, ctx_hi + 1))
        cand_idxs = ([ctx_lo] if ctx_lo < a else []) + sub + ([ctx_hi] if ctx_hi > b else [])
        r2_o, r3_o = count_route_metrics(
            [pts_xy[k] for k in orig_idxs],
            [modes[k] for k in orig_idxs],
            [flags_in[k] for k in orig_idxs],
        )
        r2_c, r3_c = count_route_metrics(
            [pts_xy[k] for k in cand_idxs],
            [modes[k] for k in cand_idxs],
            [flags_in[k] for k in cand_idxs],
        )
        if r2_c <= r2_o and r3_c <= r3_o:
            kept_idx.extend(sub[1:])
        else:
            for k in range(a + 1, b + 1):
                kept_idx.append(k)

    # Build intermediate waypoint list with accurately merged seg evidence
    out = [dict(waypoints[kept_idx[0]])]
    out[0]["flags"] = list(out[0].get("flags") or [])
    out_orig_idx = [kept_idx[0]]
    for pos in range(1, len(kept_idx)):
        prev_i = kept_idx[pos - 1]
        cur_i = kept_idx[pos]
        pt = dict(waypoints[cur_i])
        pt["flags"] = list(pt.get("flags") or [])
        if cur_i > prev_i + 1:
            ax, ay = pts_xy[prev_i]
            bx, by = pts_xy[cur_i]
            clen = math.hypot(bx - ax, by - ay)
            span_w = [wds[k] for k in range(prev_i, cur_i + 1) if wds[k] is not None]
            span_c = [clrs[k] for k in range(prev_i, cur_i + 1) if clrs[k] is not None and clrs[k] >= 0.0]
            min_w = min(span_w) if span_w else None
            min_c = min(span_c) if span_c else None
            seg_d, edges_u = _merge_seg_dicts(waypoints, prev_i, cur_i, clen, min_w, min_c)
            pt["seg"] = seg_d
            pt["edges"] = edges_u
        out.append(pt)
        out_orig_idx.append(cur_i)

    # Pass 1B: bounded in-corridor elastic relaxation for remaining S-kink pairs (< 4.6 yd)
    # Pulls opposite-sign kink vertices partway toward the chord (i-1 -> i+2) strictly inside
    # verified 3D corridor margin so residual mild zigzags flatten without leaving safe ground.
    if len(out) >= 4:
        for _iter in range(2):
            moved_any = False
            cur_xy = [cmap.to_yd(pt["x"], pt["y"]) for pt in out]
            i = 1
            while i < len(out) - 2:
                if (
                    out_orig_idx[i] in protected
                    or out_orig_idx[i + 1] in protected
                    or (set(out[i].get("flags") or ()) & PROTECTED_FLAGS)
                    or (set(out[i + 1].get("flags") or ()) & PROTECTED_FLAGS)
                    or out[i].get("mode") == "walk"
                    or out[i + 1].get("mode") == "walk"
                ):
                    i += 1
                    continue
                ax, ay = cur_xy[i - 1]
                bx, by = cur_xy[i]
                cx, cy = cur_xy[i + 1]
                dx, dy = cur_xy[i + 2]
                gap_bc = math.hypot(cx - bx, cy - by)
                if gap_bc >= RULE2_GAP_YD:
                    i += 1
                    continue
                ang1 = signed_turn_deg(ax, ay, bx, by, cx, cy)
                ang2 = signed_turn_deg(bx, by, cx, cy, dx, dy)
                if abs(ang1) < BEND_DEG or abs(ang2) < BEND_DEG or (ang1 * ang2 >= 0.0):
                    i += 1
                    continue
                # Safe shift budget from 3D clearance & water distance
                c_vals = [
                    v for v in (
                        out[i].get("clr_3d"),
                        out[i + 1].get("clr_3d"),
                        (out[i].get("seg") or {}).get("kclear"),
                        (out[i + 1].get("seg") or {}).get("kclear"),
                    )
                    if v is not None and float(v) >= 0.0
                ]
                w_vals = [
                    v for v in (
                        (out[i].get("seg") or {}).get("wdist"),
                        (out[i + 1].get("seg") or {}).get("wdist"),
                    )
                    if v is not None
                ]
                min_c = min(c_vals) if c_vals else -1.0
                min_w = min(w_vals) if w_vals else 99.0
                if min_w < 3.5 or (0.0 <= min_c < 1.2):
                    max_shift = 0.15
                elif min_c < 0.0:
                    max_shift = 0.45
                elif min_c < 2.0:
                    max_shift = min(0.35 * min_c, 0.65)
                else:
                    max_shift = min(0.40 * min_c, 0.95)
                # Project B and C onto chord A -> D
                vx, vy = dx - ax, dy - ay
                v2 = vx * vx + vy * vy
                if v2 <= 1e-6:
                    i += 1
                    continue
                tb = max(0.08, min(0.92, ((bx - ax) * vx + (by - ay) * vy) / v2))
                tc = max(tb + 0.05, min(0.95, ((cx - ax) * vx + (cy - ay) * vy) / v2))
                pbx, pby = ax + vx * tb, ay + vy * tb
                pcx, pcy = ax + vx * tc, ay + vy * tc
                db = math.hypot(pbx - bx, pby - by)
                dc = math.hypot(pcx - cx, pcy - cy)
                max_d = max(db, dc)
                if max_d > 1e-4:
                    alpha = min(1.0, max_shift / max_d)
                    nbx, nby = bx + (pbx - bx) * alpha, by + (pby - by) * alpha
                    ncx, ncy = cx + (pcx - cx) * alpha, cy + (pcy - cy) * alpha
                    if (
                        math.hypot(nbx - ax, nby - ay) >= MIN_SEG_YD
                        and math.hypot(ncx - nbx, ncy - nby) >= MIN_SEG_YD
                        and math.hypot(dx - ncx, dy - ncy) >= MIN_SEG_YD
                        and chord_ok(ax, ay, nbx, nby, out_orig_idx[i - 1], out_orig_idx[i])
                        and chord_ok(nbx, nby, ncx, ncy, out_orig_idx[i], out_orig_idx[i + 1])
                        and chord_ok(ncx, ncy, dx, dy, out_orig_idx[i + 1], out_orig_idx[i + 2])
                    ):
                        # Check local window non-regression before accepting
                        lo = max(0, i - 2)
                        hi = min(len(out) - 1, i + 3)
                        loc_m = [out[k].get("mode", "run") for k in range(lo, hi + 1)]
                        loc_f = [list(out[k].get("flags") or ()) for k in range(lo, hi + 1)]
                        loc_o = [cur_xy[k] for k in range(lo, hi + 1)]
                        loc_n = list(loc_o)
                        loc_n[i - lo] = (nbx, nby)
                        loc_n[i + 1 - lo] = (ncx, ncy)
                        r2_o, r3_o = count_route_metrics(loc_o, loc_m, loc_f)
                        r2_n, r3_n = count_route_metrics(loc_n, loc_m, loc_f)
                        if (r2_n < r2_o and r3_n <= r3_o) or (r2_n <= r2_o and r3_n < r3_o):
                            mbx, mby = cmap.to_map(nbx, nby)
                            mcx, mcy = cmap.to_map(ncx, ncy)
                            out[i]["x"], out[i]["y"] = round(mbx, 4), round(mby, 4)
                            out[i + 1]["x"], out[i + 1]["y"] = round(mcx, 4), round(mcy, 4)
                            cur_xy[i] = (nbx, nby)
                            cur_xy[i + 1] = (ncx, ncy)
                            moved_any = True
                i += 1
            if not moved_any:
                break

    # Pass 2A: relax clearly-open 'narrow' flags BEFORE corner filleting so open bends can fillet!
    narrow_relaxed = 0
    if relax_open_narrow and len(out) >= 3:
        pre_xy = [cmap.to_yd(pt["x"], pt["y"]) for pt in out]
        for i in range(1, len(out) - 1):
            pt = out[i]
            fl = list(pt.get("flags") or [])
            if "narrow" not in fl or out_orig_idx[i] in protected or (set(fl) & PROTECTED_FLAGS):
                continue
            sg = pt.get("seg") or {}
            clr_v = pt.get("clr_3d")
            if clr_v is None:
                clr_v = sg.get("kclear")
            wd_v = sg.get("wdist")
            if (
                clr_v is not None
                and float(clr_v) >= 1.5
                and (wd_v is None or float(wd_v) >= 4.0)
                and not pt.get("zone")
                and not _near_floor_or_nostep(pre_xy[i][0], pre_xy[i][1], guard_shapes)
            ):
                pt["flags"] = [f for f in fl if f != "narrow"]
                narrow_relaxed += 1

    # Pass 2B: R >= 3.2 yd circular-arc corner filleting on open sharp bends
    fillets_added = 0
    if enable_fillet and len(out) >= 3:
        filleted = [out[0]]
        f_orig = [out_orig_idx[0]]
        i = 1
        while i < len(out) - 1:
            orig_i = out_orig_idx[i]
            pt_prev = filleted[-1]
            pt_cur = out[i]
            pt_nxt = out[i + 1]
            fl_cur = set(pt_cur.get("flags") or ())
            fl_nxt = set(pt_nxt.get("flags") or ())
            can_fillet = (
                orig_i not in protected
                and pt_cur.get("mode") == "run"
                and pt_nxt.get("mode") == "run"
                and not (fl_cur & PROTECTED_FLAGS)
                and not (fl_nxt & PROTECTED_FLAGS)
                and "narrow" not in fl_cur
                and "narrow" not in fl_nxt
            )
            arc_pts = None
            if can_fillet:
                ax, ay = cmap.to_yd(pt_prev["x"], pt_prev["y"])
                bx, by = cmap.to_yd(pt_cur["x"], pt_cur["y"])
                cx, cy = cmap.to_yd(pt_nxt["x"], pt_nxt["y"])
                sg_c = pt_cur.get("seg") or {}
                sg_n = pt_nxt.get("seg") or {}
                c_vals = [v for v in (pt_cur.get("clr_3d"), sg_c.get("kclear"), sg_n.get("kclear")) if v is not None]
                w_vals = [v for v in (sg_c.get("wdist"), sg_n.get("wdist")) if v is not None]
                min_c = min(c_vals) if c_vals else None
                min_w = min(w_vals) if w_vals else None
                arc_pts = _try_fillet_corner(ax, ay, bx, by, cx, cy, min_c, min_w, chord_ok, orig_i)

            if arc_pts is not None:
                fillets_added += 1
                base_seg = dict(pt_cur.get("seg") or {"len": 0.0, "ver": 0.0, "seed": 0.0, "unk": 0.0, "graph": True})
                tot_v = float(base_seg.get("ver", 0.0))
                tot_s = float(base_seg.get("seed", 0.0))
                tot_u = float(base_seg.get("unk", 0.0))
                tot_ev = tot_v + tot_s + tot_u
                v_frac = (tot_v / tot_ev) if tot_ev > 1e-9 else 1.0
                s_frac = (tot_s / tot_ev) if tot_ev > 1e-9 else 0.0
                u_frac = max(0.0, 1.0 - v_frac - s_frac)
                px_prev, py_prev = cmap.to_yd(pt_prev["x"], pt_prev["y"])
                for (wx_a, wy_a) in arc_pts:
                    mx_a, my_a = cmap.to_map(wx_a, wy_a)
                    dl = math.hypot(wx_a - px_prev, wy_a - py_prev)
                    ap = dict(pt_cur)
                    ap["x"] = round(mx_a, 4)
                    ap["y"] = round(my_a, 4)
                    fl_new = [f for f in (pt_cur.get("flags") or ()) if f != "stop"]
                    if "curve" not in fl_new:
                        fl_new.append("curve")
                    ap["flags"] = fl_new
                    sg_a = dict(base_seg)
                    sg_a["len"] = round(dl, 4)
                    sg_a["ver"] = round(dl * v_frac, 4)
                    sg_a["seed"] = round(dl * s_frac, 4)
                    sg_a["unk"] = round(dl * u_frac, 4)
                    ap["seg"] = sg_a
                    filleted.append(ap)
                    f_orig.append(orig_i)
                    px_prev, py_prev = wx_a, wy_a
            else:
                filleted.append(pt_cur)
                f_orig.append(orig_i)
            i += 1
        filleted.append(out[-1])
        f_orig.append(out_orig_idx[-1])
        # Refresh seg lengths after relaxation/filleting
        for k in range(1, len(filleted)):
            if "tp" in (filleted[k].get("flags") or ()):
                continue
            sg = filleted[k].get("seg")
            if sg is not None:
                x0, y0 = cmap.to_yd(filleted[k - 1]["x"], filleted[k - 1]["y"])
                x1, y1 = cmap.to_yd(filleted[k]["x"], filleted[k]["y"])
                dl = math.hypot(x1 - x0, y1 - y0)
                old_l = float(sg.get("len", 0.0))
                if abs(dl - old_l) > 0.05 and old_l > 1e-6:
                    sc = dl / old_l
                    sg["len"] = round(dl, 4)
                    sg["ver"] = round(float(sg.get("ver", 0.0)) * sc, 4)
                    sg["seed"] = round(float(sg.get("seed", 0.0)) * sc, 4)
                    sg["unk"] = round(float(sg.get("unk", 0.0)) * sc, 4)
        out = filleted
        out_orig_idx = f_orig

    # Pass 3: recompute post-smoothing turn angles; drop spurious stop flags
    out_xy = [cmap.to_yd(pt["x"], pt["y"]) for pt in out]
    stops_dropped = 0
    for i in range(1, len(out) - 1):
        pt = out[i]
        fl = list(pt.get("flags") or [])
        if out_orig_idx[i] in protected or (set(fl) & PROTECTED_FLAGS):
            continue
        ang = abs(signed_turn_deg(
            out_xy[i - 1][0], out_xy[i - 1][1],
            out_xy[i][0], out_xy[i][1],
            out_xy[i + 1][0], out_xy[i + 1][1],
        ))
        in_curve = (
            "curve" in fl
            and "curve" in (out[i - 1].get("flags") or ())
            and "curve" in (out[i + 1].get("flags") or ())
        )
        if "stop" in fl and (ang < STOP_TURN_DEG or in_curve):
            pt["flags"] = [f for f in fl if f != "stop"]
            stops_dropped += 1

    # Final self-certification: NEVER regress Rule 2 reversals or Rule 3 stops!
    out_modes = [pt.get("mode", "run") for pt in out]
    out_flags = [list(pt.get("flags") or []) for pt in out]
    r2_after, r3_after = count_route_metrics(out_xy, out_modes, out_flags)
    if r2_after > r2_before or r3_after > r3_before:
        return waypoints, {
            "changed": False,
            "rejected_regression": True,
            "r2_before": r2_before,
            "r2_after": r2_before,
            "r3_before": r3_before,
            "r3_after": r3_before,
            "pts_before": n,
            "pts_after": n,
        }

    return out, {
        "changed": True,
        "r2_before": r2_before,
        "r2_after": r2_after,
        "r3_before": r3_before,
        "r3_after": r3_after,
        "pts_before": n,
        "pts_after": len(out),
        "fillets": fillets_added,
        "stops_dropped": stops_dropped,
        "narrow_relaxed": narrow_relaxed,
    }


def smooth_route_file(in_path, out_path, nav_dir=None, walkgrid_path=None, band_yd=0.55):
    """Standalone offline smoother for walk2 route_*.txt files (for A/B & walksim benchmarks).

    Uses nogo.tsv/water_known.tsv/falls.tsv if nav_dir is provided, plus 3D clearance
    from walkgrid_dd.npz if walkgrid_path is provided. Never modifies in_path.
    """
    raw = io.open(in_path, "r", encoding="ascii").read()
    lines = raw.splitlines()
    header = []
    pts = []
    mapid = 1453
    sx, sy = 17.7, 11.8
    for ln in lines:
        s = ln.split("#", 1)[0].strip()
        if not s:
            continue
        toks = s.split()
        k = toks[0].lower()
        if k == "map":
            mapid = int(toks[1])
            header.append(ln)
        elif k == "scale":
            sx, sy = float(toks[1]), float(toks[2])
            header.append(ln)
        elif k in ("mmscale", "mmscale_in"):
            header.append(ln)
        elif k == "p":
            mx, my = float(toks[1]), float(toks[2])
            words = [w.lower() for w in toks[3:]]
            mode = "walk" if "walk" in words else "run"
            flags = [w for w in words if w not in ("run", "walk")]
            pts.append({"x": mx, "y": my, "mode": mode, "flags": flags, "zone": False})
        else:
            header.append(ln)
    if len(pts) < 3:
        io.open(out_path, "w", encoding="ascii", newline="\n").write(raw)
        return {"changed": False, "pts_before": len(pts), "pts_after": len(pts)}

    # Build lightweight CorridorMap shell for exact nogo/water/levels/nostep checking (NO full TSV build!)
    cmap = cm.CorridorMap(mapid=mapid, nav_dir=nav_dir, sx=sx, sy=sy)
    if nav_dir and os.path.isdir(nav_dir):
        obs = cmap._load_observations()
        cmap.hazard_cells = obs["shape_haz"] | obs["fall_haz"]
        cmap.water_cells = obs["shape_wat"] | obs["water_strong"]
        cmap._nonshape_water_cells = set(obs["water_strong"])
    if walkgrid_path and os.path.isfile(walkgrid_path):
        import numpy as np
        # Cast true horizontal 3D wall rays via corridor_map's compiled kernel (up to 6.0 yd)
        n_p = len(pts)
        wx_a = np.array([pts[k]["x"] * sx for k in range(n_p)], dtype=np.float32)
        wy_a = np.array([pts[k]["y"] * sy for k in range(n_p)], dtype=np.float32)
        hx_a = np.zeros(n_p, dtype=np.float32)
        hy_a = np.zeros(n_p, dtype=np.float32)
        for k in range(n_p):
            i0 = max(0, k - 1)
            i1 = min(n_p - 1, k + 1)
            hx_a[k] = wx_a[i1] - wx_a[i0]
            hy_a[k] = wy_a[i1] - wy_a[i0]
        cmap.nx = wx_a
        cmap.ny = wy_a
        cmap.n_ind = np.full(n_p, -1, dtype=np.int8)
        cmap.n_hx = hx_a
        cmap.n_hy = hy_a
        cmap.n_zone = np.zeros(n_p, dtype=np.uint8)
        cmap.n_flags = np.zeros(n_p, dtype=np.uint16)
        cmap.indptr = np.zeros(n_p + 1, dtype=np.int32)
        cmap.nbr = np.empty(0, dtype=np.int32)
        cmap.edge_dist = np.empty(0, dtype=np.float32)
        cmap.edge_kind = np.empty(0, dtype=np.uint8)
        cmap.edge_flags = np.empty(0, dtype=np.uint16)
        cmap.weight = np.empty(0, dtype=np.float32)
        cmap.inject_3d_clearance(walkgrid_path)
        for k in range(n_p):
            c3 = float(cmap.clr_min[k])
            if c3 >= 0.0:
                pts[k]["clr_3d"] = round(c3, 2)
            if int(cmap.floor_cnt[k]) > 1:
                pts[k]["zone"] = True

    smoothed, st = smooth_corridor_waypoints(pts, cmap, allow_avoid=False, enable_fillet=True)
    out_lines = list(header)
    for pt in smoothed:
        words = [pt.get("mode", "run")] + list(pt.get("flags") or ())
        out_lines.append("p %.4f %.4f %s" % (pt["x"], pt["y"], " ".join(words)))
    out_dir = os.path.dirname(os.path.abspath(out_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with io.open(out_path, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(out_lines) + "\n")
    return st


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.stderr.write("usage: corridor_smooth.py <in_route.txt> <out_route.txt> [--nav-dir DIR] [--walkgrid NPZ]\n")
        sys.exit(1)
    in_p, out_p = sys.argv[1], sys.argv[2]
    nav_d = None
    wg_p = None
    idx = 3
    while idx < len(sys.argv):
        if sys.argv[idx] == "--nav-dir" and idx + 1 < len(sys.argv):
            nav_d = sys.argv[idx + 1]
            idx += 2
        elif sys.argv[idx] == "--walkgrid" and idx + 1 < len(sys.argv):
            wg_p = sys.argv[idx + 1]
            idx += 2
        else:
            idx += 1
    info = smooth_route_file(in_p, out_p, nav_dir=nav_d, walkgrid_path=wg_p)
    print(
        "corridor_smooth: pts %d->%d r2 %d->%d r3 %d->%d fillets=%d stops_dropped=%d narrow_relaxed=%d"
        % (
            info.get("pts_before", 0),
            info.get("pts_after", 0),
            info.get("r2_before", 0),
            info.get("r2_after", 0),
            info.get("r3_before", 0),
            info.get("r3_after", 0),
            info.get("fillets", 0),
            info.get("stops_dropped", 0),
            info.get("narrow_relaxed", 0),
        )
    )
