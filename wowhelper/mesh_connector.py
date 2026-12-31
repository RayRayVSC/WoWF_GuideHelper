"""mesh_connector.py - 3D walkmesh fallback connector for off-graph starts (map 1453).

Called by navdrive.Driver.connector_leg only after all 2D/minimap connectors fail
and right before raising HardStop('off_graph_no_seen_way'). Runs in a low-priority
mesh3d venv subprocess so the main driver does not import numpy/numba. Every route
is checked by plangate.py (water_margin v2 3.5-yd blind-run water/fall safety gate)
and respects nogo.tsv keep-away shapes and meshnav learned blocks.

Offline / read-only: never touches WoW or sends keys. Pure ASCII, LF, no tabs.
"""
import datetime
import json
import math
import os
import re
import subprocess
import sys
import tempfile


SUPPORTED_MAPS = (1453,)
DEFAULT_MAX_CANDS = 12
DEFAULT_MIN_SEP_YD = 3.0
DEFAULT_TIMEOUT_S = 60.0
LEARNED_COLS = ("t", "mapx", "mapy", "z", "radius_yd", "why")
_NON_WORD_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def mesh3d_paths(wowhelper_dir=None):
    wh = os.path.abspath(wowhelper_dir or os.path.dirname(os.path.abspath(__file__)))
    root = os.path.dirname(wh)
    m3d = os.path.join(root, "wowhelper_dev", "mesh3d")
    py = os.path.join(m3d, "venv", "Scripts", "python.exe")
    if not os.path.isfile(py):
        py = os.path.join(m3d, "venv", "bin", "python")
    code = os.path.join(m3d, "code")
    grid = os.path.join(m3d, "out", "walkgrid_dd.npz")
    plangate = os.path.join(code, "plangate.py")
    nogo = os.path.join(wh, "data", "nav", "1453", "nogo.tsv")
    # Match meshnav.py Paths.learned: <wowhelper>/data/mesh3d/learned_blocks.tsv
    learned = os.path.join(wh, "data", "mesh3d", "learned_blocks.tsv")
    return {
        "wowhelper": wh,
        "root": root,
        "mesh3d": m3d,
        "py": py,
        "code": code,
        "grid": grid,
        "plangate": plangate,
        "nogo": nogo,
        "learned": learned,
    }


def _clean_word(s):
    w = _NON_WORD_RE.sub("_", str(s or "").strip()).strip("_")
    return w or "block"


def append_learned_block(xy, why, radius_yd=1.2, z=None, wowhelper_dir=None, learned_path=None,
                         dedup_yd=0.5):
    """Append an obstacle disc to learned_blocks.tsv in exact meshnav.py cmd_block format.

    Deduplicates against existing rows within dedup_yd whose radius_yd >= requested radius.
    Returns (ok, path, appended). Pure ASCII, LF-only.
    """
    mx, my = float(xy[0]), float(xy[1])
    rad = float(radius_yd)
    if not (-10.0 <= mx <= 110.0 and -10.0 <= my <= 110.0):
        return False, "", False
    if not (0.1 <= rad <= 10.0):
        return False, "", False
    p = learned_path or mesh3d_paths(wowhelper_dir)["learned"]
    if os.path.isfile(p):
        try:
            with open(p, "r", encoding="ascii", errors="ignore") as f:
                hdr = None
                for ln in f:
                    s = ln.rstrip("\r\n")
                    if not s:
                        continue
                    cols = s.split("\t")
                    if hdr is None:
                        hdr = cols
                        continue
                    rec = dict(zip(hdr, cols))
                    try:
                        ex = float(rec.get("mapx", ""))
                        ey = float(rec.get("mapy", ""))
                        er = float(rec.get("radius_yd", ""))
                    except ValueError:
                        continue
                    if math.hypot((mx - ex) * 17.374999, (my - ey) * 11.583333) <= dedup_yd and er >= rad - 1e-6:
                        return True, p, False
        except OSError:
            pass
    try:
        os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
        need_hdr = not os.path.exists(p) or os.path.getsize(p) == 0
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        z_s = "" if z is None else "%.2f" % float(z)
        row = "\t".join([ts, "%.4f" % mx, "%.4f" % my, z_s, "%.2f" % rad, _clean_word(why)]) + "\n"
        with open(p, "a", encoding="ascii", newline="\n") as f:
            if need_hdr:
                f.write("\t".join(LEARNED_COLS) + "\n")
            f.write(row)
        return True, p, True
    except OSError:
        return False, p, False


def available(wowhelper_dir=None):
    p = mesh3d_paths(wowhelper_dir)
    return all(os.path.isfile(p[k]) for k in ("py", "grid", "plangate")) and os.path.isdir(p["code"])


def parse_route_points(path):
    """Parse 'p X Y ...' lines from a walkmesh route file into [(x, y), ...]."""
    pts = []
    with open(path, "r", encoding="ascii", errors="ignore") as f:
        for ln in f:
            s = ln.strip()
            if not s or not s.startswith("p "):
                continue
            parts = s.split()
            if len(parts) < 3:
                continue
            try:
                pts.append((float(parts[1]), float(parts[2])))
            except ValueError:
                continue
    return pts


def select_candidates(nodes_near_iter, is_reachable_fn, to_pct_fn, yd_xy_fn,
                      tried=(), max_cands=DEFAULT_MAX_CANDS, min_sep_yd=DEFAULT_MIN_SEP_YD,
                      max_checked=120):
    """Pick up to max_cands spatially separated reachable 2D graph nodes."""
    tried_set = set(tried or ())
    chosen = []
    chosen_yd = []
    checked = 0
    for d, nd in nodes_near_iter:
        if nd in tried_set:
            continue
        nx, ny = yd_xy_fn(nd)
        if any(math.hypot(nx - cx, ny - cy) < min_sep_yd for (cx, cy) in chosen_yd):
            continue
        checked += 1
        if checked > max_checked:
            break
        mx, my = to_pct_fn(nd)
        if not is_reachable_fn(nd, (mx, my)):
            continue
        chosen.append({"node": nd, "x": float(mx), "y": float(my), "dist_yd": float(d)})
        chosen_yd.append((nx, ny))
        if len(chosen) >= max_cands:
            break
    return chosen


def plan_mesh_connector(start_xy, candidates, mapid=1453, wowhelper_dir=None,
                        timeout_s=DEFAULT_TIMEOUT_S, runner=None, r2d=0.9, learned_path=None):
    """Ask the mesh3d worker to route from start_xy to one of candidates with plangate check.

    Returns dict with keys: ok (bool), why (str), and on ok=True: node, goal_xy, pts,
    length_yd, gate, gate_tries, summary.
    """
    if int(mapid) not in SUPPORTED_MAPS:
        return {"ok": False, "why": "unsupported_map_%s" % mapid}
    if not candidates:
        return {"ok": False, "why": "no_candidates"}
    paths = mesh3d_paths(wowhelper_dir)
    if runner is None and not available(wowhelper_dir):
        return {"ok": False, "why": "mesh3d_unavailable"}

    payload = {
        "start": [float(start_xy[0]), float(start_xy[1])],
        "candidates": [
            {"node": c["node"], "x": float(c["x"]), "y": float(c["y"]),
             "dist_yd": float(c.get("dist_yd", 0.0))}
            for c in candidates
        ],
        "r2d": float(r2d),
        "code": paths["code"],
        "grid": paths["grid"],
        "nogo": paths["nogo"],
        "learned": learned_path or paths["learned"],
    }

    if runner is not None:
        res = runner(payload)
        if not isinstance(res, dict):
            return {"ok": False, "why": "mesh3d_non_dict"}
        if res.get("ok") and res.get("gate") != "pass":
            return {"ok": False, "why": "gate_not_pass"}
        return res

    cmd = [paths["py"], "-B", os.path.abspath(__file__), "--worker"]
    env = dict(os.environ)
    env["PLAN_GATE"] = "on"
    try:
        cp = subprocess.run(
            cmd,
            input=json.dumps(payload).encode("ascii"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout_s,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "why": "mesh3d_timeout"}
    except OSError as e:
        return {"ok": False, "why": "mesh3d_exec_error_%s" % type(e).__name__}

    out = (cp.stdout or b"").decode("utf-8", "replace").strip()
    if not out:
        err = (cp.stderr or b"").decode("utf-8", "replace").strip()
        return {"ok": False, "why": "mesh3d_empty_output", "detail": err[-300:]}
    last_json = None
    for ln in reversed(out.splitlines()):
        s = ln.strip()
        if s.startswith("{") and s.endswith("}"):
            last_json = s
            break
    if last_json is None:
        return {"ok": False, "why": "mesh3d_bad_json", "detail": out[-300:]}
    try:
        res = json.loads(last_json)
    except ValueError:
        return {"ok": False, "why": "mesh3d_json_parse_error", "detail": last_json[:300]}
    if not isinstance(res, dict):
        return {"ok": False, "why": "mesh3d_non_dict"}
    # Hard safety invariant: never accept a route unless plangate explicitly passed.
    if res.get("ok") and res.get("gate") != "pass":
        return {"ok": False, "why": "gate_not_pass"}
    return res


def plan_mesh_shortcut(start_xy, goal_xy, mapid=1453, wowhelper_dir=None,
                       timeout_s=DEFAULT_TIMEOUT_S, runner=None, r2d=1.2, learned_path=None):
    """Plan a direct 3D walkmesh route from start_xy to goal_xy with mandatory plangate check.

    Used by navdrive.Driver._mesh3d_detour_shortcut when the 2D recorded-line graph forces a
    severe detour (e.g. a missing archway link causing a U-turn loop).
    """
    cands = [{"node": "goal", "x": float(goal_xy[0]), "y": float(goal_xy[1]), "dist_yd": 0.0}]
    return plan_mesh_connector(
        start_xy,
        cands,
        mapid=mapid,
        wowhelper_dir=wowhelper_dir,
        timeout_s=timeout_s,
        runner=runner,
        r2d=r2d,
        learned_path=learned_path,
    )


def _floor_query(paths, payload, timeout_s, prepared):
    if prepared is not None:
        answer = prepared.query(payload, timeout_s)
        if answer is not None:
            return answer
    return subprocess.run(
        [paths["py"], "-B", os.path.abspath(__file__), "--worker"],
        input=json.dumps(payload).encode("ascii"),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout_s,
    )


def check_segment_walkable_3d(pts_map, mapid=1453, max_step_up_yd=0.35, max_total_rise_yd=0.45,
                              min_clr_yd=0.8, wowhelper_dir=None, timeout_s=30.0, runner=None,
                              learned_path=None, prepared=None):
    """Verify via walkgrid_dd.npz that a short polyline is directly walkable without jumping.

    Requires every vertex and every 3D line-of-sight sample along each segment to lie on a
    single unambiguous walkable floor (no multi-floor roof/bridge/arch ambiguity), respect
    nogo.tsv and learned_blocks.tsv, pass walkmesh._los, keep clearance >= min_clr_yd, and
    stay within max_step_up_yd per step and max_total_rise_yd overall.
    """
    if int(mapid) not in SUPPORTED_MAPS:
        return {"ok": False, "why": "unsupported_map_%s" % mapid}
    if not pts_map or len(pts_map) < 2:
        return {"ok": False, "why": "too_few_points"}
    paths = mesh3d_paths(wowhelper_dir)
    if runner is None and not available(wowhelper_dir):
        return {"ok": False, "why": "mesh3d_unavailable"}

    payload = {
        "mode": "walkable_seg",
        "pts": [[float(p[0]), float(p[1])] for p in pts_map],
        "max_step_up_yd": float(max_step_up_yd),
        "max_total_rise_yd": float(max_total_rise_yd),
        "min_clr_yd": float(min_clr_yd),
        "code": paths["code"],
        "grid": paths["grid"],
        "nogo": paths["nogo"],
        "learned": learned_path or paths["learned"],
    }

    if runner is not None:
        res = runner(payload)
        if not isinstance(res, dict):
            return {"ok": False, "why": "mesh3d_non_dict"}
        return res

    try:
        cp = _floor_query(paths, payload, timeout_s, prepared)
    except subprocess.TimeoutExpired:
        return {"ok": False, "why": "mesh3d_timeout"}
    except OSError as e:
        return {"ok": False, "why": "mesh3d_exec_error_%s" % type(e).__name__}

    out = (cp.stdout or b"").decode("utf-8", "replace").strip()
    if not out:
        err = (cp.stderr or b"").decode("utf-8", "replace").strip()
        return {"ok": False, "why": "mesh3d_empty_output", "detail": err[-300:]}
    last_json = None
    for ln in reversed(out.splitlines()):
        s = ln.strip()
        if s.startswith("{") and s.endswith("}"):
            last_json = s
            break
    if last_json is None:
        return {"ok": False, "why": "mesh3d_bad_json", "detail": out[-300:]}
    try:
        res = json.loads(last_json)
    except ValueError:
        return {"ok": False, "why": "mesh3d_json_parse_error", "detail": last_json[:300]}
    if not isinstance(res, dict):
        return {"ok": False, "why": "mesh3d_non_dict"}
    return res


def check_segments_walkable_3d(segs_map, mapid=1453, max_step_up_yd=0.35, max_total_rise_yd=0.45,
                               min_clr_yd=0.8, wowhelper_dir=None, timeout_s=30.0, runner=None,
                               learned_path=None, prepared=None):
    """Batch version of check_segment_walkable_3d: loads walkgrid_dd.npz once and verifies a list of short
    polylines, returning a list of result dicts aligned with segs_map."""
    if not segs_map:
        return []
    if int(mapid) not in SUPPORTED_MAPS:
        return [{"ok": False, "why": "unsupported_map_%s" % mapid} for _ in segs_map]
    paths = mesh3d_paths(wowhelper_dir)
    if runner is None and not available(wowhelper_dir):
        return [{"ok": False, "why": "mesh3d_unavailable"} for _ in segs_map]

    payload = {
        "mode": "walkable_segs",
        "segs": [[[float(p[0]), float(p[1])] for p in seg] for seg in segs_map],
        "max_step_up_yd": float(max_step_up_yd),
        "max_total_rise_yd": float(max_total_rise_yd),
        "min_clr_yd": float(min_clr_yd),
        "code": paths["code"],
        "grid": paths["grid"],
        "nogo": paths["nogo"],
        "learned": learned_path or paths["learned"],
    }

    if runner is not None:
        res = runner(payload)
        if isinstance(res, list) and len(res) == len(segs_map):
            return res
        if isinstance(res, dict) and isinstance(res.get("results"), list) and len(res["results"]) == len(segs_map):
            return res["results"]
        return [{"ok": False, "why": "mesh3d_bad_batch"} for _ in segs_map]

    try:
        cp = _floor_query(paths, payload, timeout_s, prepared)
    except subprocess.TimeoutExpired:
        return [{"ok": False, "why": "mesh3d_timeout"} for _ in segs_map]
    except OSError as e:
        return [{"ok": False, "why": "mesh3d_exec_error_%s" % type(e).__name__} for _ in segs_map]

    out = (cp.stdout or b"").decode("utf-8", "replace").strip()
    if not out:
        return [{"ok": False, "why": "mesh3d_empty_output"} for _ in segs_map]
    last_json = None
    for ln in reversed(out.splitlines()):
        s = ln.strip()
        if s.startswith("{") and s.endswith("}"):
            last_json = s
            break
    if last_json is None:
        return [{"ok": False, "why": "mesh3d_bad_json"} for _ in segs_map]
    try:
        res = json.loads(last_json)
    except ValueError:
        return [{"ok": False, "why": "mesh3d_json_parse_error"} for _ in segs_map]
    if isinstance(res, dict) and isinstance(res.get("results"), list) and len(res["results"]) == len(segs_map):
        return res["results"]
    return [{"ok": False, "why": "mesh3d_bad_batch"} for _ in segs_map]


def _route_length_yd(pts_pct):
    if len(pts_pct) < 2:
        return 0.0
    total = 0.0
    for a, b in zip(pts_pct, pts_pct[1:]):
        total += math.hypot((b[0] - a[0]) * 17.374999, (b[1] - a[1]) * 11.583333)
    return total


def _find_route_tight(wm, gr, start, gx, gy, gz, r2d=0.9, look=400):
    """Like walkmesh.find_route, but tightens the 2D goal radius so the connector lands on the 2D graph node."""
    import numpy as np
    gn, ge = wm.goal_nodes(gr, gx, gy, gz, facing=None, r2d=r2d)
    if len(gn) == 0:
        gn, ge = wm.goal_nodes(gr, gx, gy, gz, facing=None, r2d=1.6)
    if len(gn) == 0:
        return None, "no_goal_floor"
    path, expanded, cost = wm._astar(
        gr.cs, gr.fz, gr.ff, gr.mask, gr.clr, gr.fcell, gr.ncj,
        gr.x0, gr.y0, gr.c, wm.P_STEP, gr.pen, int(start), gn, ge, gx, gy, r2d,
    )
    if len(path) == 0:
        return None, "no_connected_route"
    keep = wm._simplify(
        path, gr.cs, gr.fz, gr.ff, gr.mask, gr.clr, gr.fcell, gr.ncj,
        gr.x0, gr.y0, gr.c, wm.P_STEP, look,
    )
    verts = path[keep]
    cap = 64
    for a, b in zip(verts[:-1], verts[1:]):
        xa, ya = gr.center(a)
        xb, yb = gr.center(b)
        cap += int(math.ceil(math.hypot(xb - xa, yb - ya) / (0.2 * gr.c))) + 2
    sx = np.empty(cap)
    sy = np.empty(cap)
    sz = np.empty(cap)
    sn = np.empty(cap, np.int64)
    corner = [0]
    m = 0
    if len(verts) == 1:
        x, y = gr.center(verts[0])
        sx[0], sy[0], sz[0], sn[0] = x, y, gr.fz[verts[0]], verts[0]
        m = 1
    for a, b in zip(verts[:-1], verts[1:]):
        r = wm._los(
            gr.cs, gr.fz, gr.ff, gr.mask, gr.clr, gr.fcell, gr.ncj,
            gr.x0, gr.y0, gr.c, wm.P_STEP, int(a), int(b), 0, True, sx, sy, sz, sn, m,
        )
        if r < 0:
            return None, "los_lost"
        if m > 0:
            sx[m:r - 1] = sx[m + 1:r]
            sy[m:r - 1] = sy[m + 1:r]
            sz[m:r - 1] = sz[m + 1:r]
            sn[m:r - 1] = sn[m + 1:r]
            r -= 1
        m = r
        corner.append(m - 1)
    return dict(
        x=sx[:m].copy(), y=sy[:m].copy(), z=sz[:m].copy(), n=sn[:m].copy(),
        corner=np.array(corner, np.int64), cost=cost, expanded=expanded, goal_count=len(gn),
    ), None


def _worker_run(payload):
    code = payload["code"]
    if code not in sys.path:
        sys.path.insert(0, code)
    os.environ["PLAN_GATE"] = "on"

    import walkmesh as wm  # noqa: E402
    import meshnav as mn  # noqa: E402
    import plangate as pg  # noqa: E402

    wm._LOG_TO_FILE = False
    wm.set_low_priority()

    gr = wm.Grid.load(payload["grid"])
    shapes = []
    if payload.get("nogo") and os.path.isfile(payload["nogo"]):
        shapes, _ = mn.parse_nogo(payload["nogo"])
    blocks = []
    if payload.get("learned") and os.path.isfile(payload["learned"]):
        blocks = mn.read_blocks(payload["learned"])

    smx, smy = float(payload["start"][0]), float(payload["start"][1])
    sx, sy = wm.map_to_world(smx, smy)

    # Refuse ambiguous stacked multi-floor indoor starts (no open-sky disambiguation).
    si, sj = gr.cell_of(sx, sy)
    cell_floors = [k for k in gr.floors(si, sj) if gr.ff[k] & 1]
    sky_floors = [k for k in cell_floors if gr.ff[k] & 2]
    if len(cell_floors) > 1 and not sky_floors:
        return {"ok": False, "why": "ambiguous_multifloor_start", "floors": len(cell_floors)}

    st0, how0 = wm.pick_start(gr, sx, sy, None)
    if st0 is None:
        return {"ok": False, "why": "start_no_floor", "detail": how0}

    r2d = float(payload.get("r2d") or 0.9)
    reasons = []
    with tempfile.TemporaryDirectory(prefix="mesh_conn_") as td:
        tmp_route = os.path.join(td, "conn.txt")
        for idx, cand in enumerate(payload.get("candidates") or []):
            gmx, gmy = float(cand["x"]), float(cand["y"])
            gx, gy = wm.map_to_world(gmx, gmy)
            proxy, _warn, _notes, closer = mn.apply_closures(gr, shapes, blocks, (gx, gy), start_xy=(sx, sy))
            st, _how = wm.pick_start(proxy, sx, sy, float(gr.fz[st0]))
            if st is None:
                reasons.append("cand%d:start_closed" % idx)
                continue
            gn, ghow = wm.pick_start(proxy, gx, gy, None)
            if gn is None:
                reasons.append("cand%d:goal_no_floor" % idx)
                continue
            gz = float(proxy.fz[gn])
            S, err = _find_route_tight(wm, proxy, st, gx, gy, gz, r2d=r2d)
            if S is None:
                reasons.append("cand%d:noroute_%s" % (idx, err))
                continue
            summ, _pts_idx = wm.write_route(proxy, S, tmp_route, ["mesh_connector candidate %d" % idx])
            g = pg.check([(tmp_route, False)])
            tries = 0
            cur_closer = closer
            while g.state == "fail" and g.blocks and tries < pg.TRIES:
                extra = pg.learned_blocks(g, tries)
                tries += 1
                proxy2, cur_closer = pg.close_on(gr, extra, closer=cur_closer)
                st2, _ = wm.pick_start(proxy2, sx, sy, float(gr.fz[st0]))
                if st2 is None:
                    break
                S2, _ = _find_route_tight(wm, proxy2, st2, gx, gy, gz, r2d=r2d)
                if S2 is None:
                    break
                summ, _pts_idx = wm.write_route(proxy2, S2, tmp_route, ["mesh_connector retry %d" % tries])
                g = pg.check([(tmp_route, False)])
            if g.ok and g.state == "pass":
                pts = parse_route_points(tmp_route)
                if len(pts) >= 2:
                    pts_z = []
                    prev_z = float(gr.fz[st0])
                    for px, py in pts:
                        pwx, pwy = wm.map_to_world(px, py)
                        pk, _ = wm.pick_start(gr, pwx, pwy, prev_z)
                        if pk is not None:
                            prev_z = float(gr.fz[pk])
                            pts_z.append(round(prev_z, 2))
                        else:
                            pts_z.append(round(prev_z, 2))
                    return {
                        "ok": True,
                        "why": "ok",
                        "node": cand["node"],
                        "goal_xy": [gmx, gmy],
                        "pts": [[round(p[0], 4), round(p[1], 4)] for p in pts],
                        "pts_z": pts_z,
                        "canal_z": round(float(pg.CANAL_Z), 2),
                        "length_yd": round(_route_length_yd(pts), 2),
                        "gate": g.state,
                        "gate_tries": tries,
                        "summary": summ,
                    }
                reasons.append("cand%d:short_route" % idx)
            else:
                reasons.append("cand%d:gate_%s_%s" % (idx, g.state, g.why))
    return {"ok": False, "why": "no_safe_mesh_route", "tried": len(payload.get("candidates") or []),
            "reasons": reasons[:8]}


def _eval_walkable_seg(np, wm, proxy, _single_floor, pts, max_step_up, max_total_rise, min_clr):
    if not pts or len(pts) < 2:
        return {"ok": False, "why": "too_few_points"}
    nodes = []
    for p in pts:
        wx, wy = wm.map_to_world(float(p[0]), float(p[1]))
        ci, cj = proxy.cell_of(wx, wy)
        f, err = _single_floor(ci, cj)
        if f is None:
            return {"ok": False, "why": "pt_%s" % err}
        c_yd = float(proxy.clr[f]) * proxy.c
        if c_yd < min_clr:
            return {"ok": False, "why": "pt_low_clr_%.2f" % c_yd}
        nodes.append(f)

    max_up = 0.0
    min_seen_clr = 999.0
    z0 = float(proxy.fz[nodes[0]])
    z_max = z0
    z_last = z0
    for fa, fb in zip(nodes, nodes[1:]):
        if fa == fb:
            continue
        xa, ya = proxy.center(fa)
        xb, yb = proxy.center(fb)
        cap = int(math.ceil(math.hypot(xb - xa, yb - ya) / (0.2 * proxy.c))) + 16
        sx = np.empty(cap)
        sy = np.empty(cap)
        sz = np.empty(cap)
        sn = np.empty(cap, np.int64)
        r = wm._los(
            proxy.cs, proxy.fz, proxy.ff, proxy.mask, proxy.clr, proxy.fcell, proxy.ncj,
            proxy.x0, proxy.y0, proxy.c, wm.P_STEP, int(fa), int(fb), 0, True, sx, sy, sz, sn, 0,
        )
        if r < 0:
            return {"ok": False, "why": "los_blocked"}
        for idx in range(r):
            nf = int(sn[idx])
            fc = int(proxy.fcell[nf])
            ci, cj = fc // proxy.ncj, fc % proxy.ncj
            sf, err = _single_floor(ci, cj)
            if sf is None:
                return {"ok": False, "why": "sample_%s" % err}
            c_yd = float(proxy.clr[nf]) * proxy.c
            if c_yd < min_seen_clr:
                min_seen_clr = c_yd
            if c_yd < min_clr:
                return {"ok": False, "why": "sample_low_clr_%.2f" % c_yd}
        zs = sz[:r]
        if r >= 2:
            up = float(np.max(np.diff(zs)))
            if up > max_up:
                max_up = up
        seg_max = float(np.max(zs))
        if seg_max > z_max:
            z_max = seg_max
        z_last = float(zs[-1])

    total_rise = max(0.0, z_max - z0)
    if max_up > max_step_up:
        return {"ok": False, "why": "step_up_%.2f_gt_%.2f" % (max_up, max_step_up)}
    if total_rise > max_total_rise:
        return {"ok": False, "why": "total_rise_%.2f_gt_%.2f" % (total_rise, max_total_rise)}
    return {
        "ok": True,
        "why": "ok",
        "max_step_up_yd": round(max_up, 3),
        "total_rise_yd": round(total_rise, 3),
        "min_clr_yd": round(min_seen_clr if min_seen_clr < 999.0 else min_clr, 2),
        "z0": round(z0, 2),
        "z1": round(z_last, 2),
    }


def _worker_walkable_seg(payload, prepared=None):
    code = payload["code"]
    if code not in sys.path:
        sys.path.insert(0, code)

    import numpy as np  # noqa: E402
    import walkmesh as wm  # noqa: E402
    import meshnav as mn  # noqa: E402

    wm._LOG_TO_FILE = False
    wm.set_low_priority()

    pts = payload.get("pts") or []
    if len(pts) < 2:
        return {"ok": False, "why": "too_few_points"}
    max_step_up = float(payload.get("max_step_up_yd", 0.35))
    max_total_rise = float(payload.get("max_total_rise_yd", 0.45))
    min_clr = float(payload.get("min_clr_yd", 0.8))

    gr = prepared if prepared is not None else wm.Grid.load(payload["grid"])
    shapes = []
    if payload.get("nogo") and os.path.isfile(payload["nogo"]):
        shapes, _ = mn.parse_nogo(payload["nogo"])
    blocks = []
    if payload.get("learned") and os.path.isfile(payload["learned"]):
        blocks = mn.read_blocks(payload["learned"])

    w_start = wm.map_to_world(float(pts[0][0]), float(pts[0][1]))
    w_end = wm.map_to_world(float(pts[-1][0]), float(pts[-1][1]))
    proxy, _warn, _notes, _closer = mn.apply_closures(gr, shapes, blocks, w_end, start_xy=w_start)

    def _single_floor(ci, cj):
        if not (0 <= ci < proxy.nci and 0 <= cj < proxy.ncj):
            return None, "out_of_bounds"
        fls = [k for k in proxy.floors(ci, cj) if proxy.ff[k] & 1]
        if len(fls) == 0:
            return None, "no_floor"
        if len(fls) > 1:
            return None, "multifloor_%d" % len(fls)
        return int(fls[0]), None

    return _eval_walkable_seg(np, wm, proxy, _single_floor, pts, max_step_up, max_total_rise, min_clr)


def _worker_walkable_segs(payload, prepared=None):
    code = payload["code"]
    if code not in sys.path:
        sys.path.insert(0, code)

    import numpy as np  # noqa: E402
    import walkmesh as wm  # noqa: E402
    import meshnav as mn  # noqa: E402

    wm._LOG_TO_FILE = False
    wm.set_low_priority()

    segs = payload.get("segs") or []
    if not segs:
        return {"ok": True, "results": []}
    max_step_up = float(payload.get("max_step_up_yd", 0.35))
    max_total_rise = float(payload.get("max_total_rise_yd", 0.45))
    min_clr = float(payload.get("min_clr_yd", 0.8))

    gr = prepared if prepared is not None else wm.Grid.load(payload["grid"])
    shapes = []
    if payload.get("nogo") and os.path.isfile(payload["nogo"]):
        shapes, _ = mn.parse_nogo(payload["nogo"])
    blocks = []
    if payload.get("learned") and os.path.isfile(payload["learned"]):
        blocks = mn.read_blocks(payload["learned"])

    # Keep all nogo and learned_blocks closures strictly closed (conservative open-street check).
    proxy, _warn, _notes, _closer = mn.apply_closures(gr, shapes, blocks, (0.0, 0.0), start_xy=None)

    def _single_floor(ci, cj):
        if not (0 <= ci < proxy.nci and 0 <= cj < proxy.ncj):
            return None, "out_of_bounds"
        fls = [k for k in proxy.floors(ci, cj) if proxy.ff[k] & 1]
        if len(fls) == 0:
            return None, "no_floor"
        if len(fls) > 1:
            return None, "multifloor_%d" % len(fls)
        return int(fls[0]), None

    results = [_eval_walkable_seg(np, wm, proxy, _single_floor, pts, max_step_up, max_total_rise, min_clr)
               for pts in segs]
    return {"ok": True, "results": results}


def _prepare_request(code, path):
    # Drain the pipe immediately, even if loading NumPy takes longer than
    # usual. EOF without a request lets this private interpreter exit early.
    import threading
    prepared = []
    def load():
        sys.path.insert(0,code)
        import walkmesh as wm
        wm._LOG_TO_FILE = False
        wm.set_low_priority()
        prepared.append(wm.Grid.load(path))
    thread = threading.Thread(target=load, name="floor-loader", daemon=True)
    thread.start()
    if os.name == "nt":
        # A blocking CRT pipe read can stall native imports on Windows.
        # Wait for data or EOF without holding a CRT descriptor lock.
        import ctypes
        import msvcrt
        import time
        handle = ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno()))
        available = ctypes.c_ulong()
        while not available.value:
            if not ctypes.windll.kernel32.PeekNamedPipe(handle,None,0,None,ctypes.byref(available),None):
                return None,None
            if not available.value:
                time.sleep(.01)
    raw = sys.stdin.read()
    if not raw:
        return None,None
    thread.join()
    return raw,prepared[0] if prepared else None


def _leg_grid(code, path):
    """One route check, several requests. Only the immutable grid is shared."""
    import contextlib
    grid = None
    for seq, line in enumerate(sys.stdin):
        try:
            request = json.loads(line)
            payload = request["payload"]
            if request["seq"] != seq or (payload["code"], payload["grid"]) != (code, path):
                return 1
            mode = payload["mode"]
            if mode not in ("walkable_seg", "walkable_segs"):
                return 1
            with contextlib.redirect_stdout(sys.stderr):
                if grid is None:
                    sys.path.insert(0, code)
                    import walkmesh as wm
                    wm._LOG_TO_FILE = False
                    wm.set_low_priority()
                    grid = wm.Grid.load(path)
                # Preserve the two distinct closure rules. Each call reads
                # the current learned blocks and creates a fresh proxy.
                fn = _worker_walkable_seg if mode == "walkable_seg" else _worker_walkable_segs
                reply = fn(payload, grid)
            print(json.dumps({"seq":seq, "result":reply}), flush=True)
        except Exception:
            return 1
    return 0


def main():
    if "--worker" in sys.argv:
        if sys.argv[1:3] == ["--worker", "--leg-grid"]:
            return _leg_grid(*sys.argv[3:])
        grid = None
        if sys.argv[1:3] == ["--worker", "--prepare-grid"]:
            code, path = sys.argv[3:]
            raw,grid = _prepare_request(code,path)
            if not raw:
                return 0
            if grid is None:
                return 1
        else:
            raw = sys.stdin.read()
        try:
            payload = json.loads(raw)
        except ValueError as e:
            print(json.dumps({"ok": False, "why": "bad_input", "detail": str(e)}))
            return 1
        try:
            if grid is not None and ((code,path) != (payload["code"],payload["grid"])
                                     or payload.get("mode") not in ("walkable_seg","walkable_segs")):
                return 1
            if payload.get("mode") == "walkable_seg":
                res = _worker_walkable_seg(payload, grid)
            elif payload.get("mode") == "walkable_segs":
                res = _worker_walkable_segs(payload, grid)
            else:
                res = _worker_run(payload)
        except Exception as e:  # noqa: BLE001
            res = {"ok": False, "why": "worker_exception", "detail": "%s: %s" % (type(e).__name__, e)}
        print(json.dumps(res))
        return 0
    print("usage: mesh_connector.py --worker (reads JSON on stdin)")
    return 2


if __name__ == "__main__":
    sys.exit(main())
