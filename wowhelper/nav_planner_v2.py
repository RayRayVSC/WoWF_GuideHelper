#!/usr/bin/env python3
# -*- coding: ascii -*-
"""nav_planner_v2.py - Phase 2 CorridorMap adapter, route translator, A01 3D check, and plangate auditor.

Attaches directly to a navmap.NavMap instance when map_engine == "corridor_v1"
without modifying navmap.py (preserving navmap._SOURCE_MD5 and full "legacy"
fallback compatibility). Bypasses the 6 legacy cache proxy layers (navsnap,
navsnap_delta, navstreetview, navprime, navfixed, navwatergate) by keeping the
entire Stormwind road network under ~400 MB peak RAM with < 40 ms cold load and
~20 ms incremental observation reweighting.

Pure ASCII, LF line endings, no tabs. Strictly offline / read-only toward WoW.
"""
from __future__ import print_function

import gc
import hashlib
import json
import math
import os
import struct
import sys
import threading
import time
import zipfile
from collections import defaultdict
from functools import wraps

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import corridor_map as cm  # noqa: E402
import corridor_smooth as cs  # noqa: E402
import navmap  # noqa: E402

ENGINE_LEGACY = "legacy"
ENGINE_CORRIDOR = "corridor_v1"
ENGINE_ENV = "NAVDRIVE_MAP_ENGINE"

CACHE_NPZ = "corridor_v1.npz"
CACHE_META = "corridor_v1.meta.json"
CACHE_VERSION = 6

# Topology files whose growth requires rebuilding the skeleton (~5.5 s).
# HARD_TOPO_INPUTS always require a full rebuild if modified.
# walked.tsv is append-only and checked via fast tail-delta coverage (< 1 ms)
# before triggering a rebuild. stepdown.tsv only affects topology when a real
# drop (>= DROP_MS, excluding proven stepdown_hops.tsv) is added.
HARD_TOPO_INPUTS = (
    "seed.tsv",
    "nogo.tsv",
    "falls.tsv",
    "joins.tsv",
    "portals.tsv",
    "stepdown_hops.tsv",
)
TOPOLOGY_INPUTS = (
    "seed.tsv",
    "walked.tsv",
    "nogo.tsv",
    "falls.tsv",
    "joins.tsv",
    "portals.tsv",
    "stepdown.tsv",
    "stepdown_hops.tsv",
)
OBS_INPUTS = (
    "mmwater.tsv",
    "water.tsv",
    "water_known.tsv",
    "retract.tsv",
    "contacts.tsv",
    "stalls.tsv",
    "stall_ignore.tsv",
    "jumps.tsv",
    "closed_places.tsv",
    "closed_edges.tsv",
)

EDGE_KIND_TO_STR = {
    cm.EK_FWD_EXEC: "fx",
    cm.EK_FWD_SEED: "f",
    cm.EK_REV_EXEC: "rx",
    cm.EK_REV_SEED: "ru",
    cm.EK_JOIN: "j",
    cm.EK_PORTAL: "tp",
}

# Process-local cached 3D grid handle for fast single-point queries (A01 / menu_stay Z)
_GRID3D_CACHE = {}


def map_engine_mode(cfg=None):
    """Resolve active map engine ('legacy' or 'corridor_v1'). Env overrides config."""
    env_val = os.environ.get(ENGINE_ENV, "").strip().lower()
    if env_val in (ENGINE_CORRIDOR, "corridor", "v2"):
        return ENGINE_CORRIDOR
    if env_val in (ENGINE_LEGACY, "navmap", "v1"):
        return ENGINE_LEGACY
    if isinstance(cfg, dict):
        val = str(cfg.get("map_engine", ENGINE_LEGACY) or ENGINE_LEGACY).strip().lower()
        if val in (ENGINE_CORRIDOR, "corridor", "v2"):
            return ENGINE_CORRIDOR
    return ENGINE_LEGACY


def corridor_wanted(cfg, args=None):
    """True when navdrive should use CorridorMap instead of legacy navmap/navsnap."""
    if args is not None:
        if getattr(args, "sim", None):
            return False
        cmd = getattr(args, "cmd", None)
        if cmd in ("seed", "tests", "learnspots", "events", "patrols", "rolecheck", "report"):
            return False
    return map_engine_mode(cfg) == ENGINE_CORRIDOR


def _find_repo_roots(wowhelper_dir=None):
    """Return candidate repo roots (handles both main tree and git worktrees)."""
    wh = os.path.abspath(wowhelper_dir or HERE)
    root = os.path.dirname(wh)
    roots = [root]
    # If inside <main>/wowhelper_dev/<wt>/wowhelper, parent of wowhelper_dev is main root
    parent = os.path.dirname(root)
    if os.path.basename(parent).lower() == "wowhelper_dev":
        roots.append(os.path.dirname(parent))
    return roots


def default_walkgrid_path(mapid=1453, wowhelper_dir=None):
    """Never apply the old Stormwind environment override to another city."""
    spec = cm.map_spec(mapid)
    if not spec.grid:
        return None
    names = ["WOWF_WALKGRID_PATH_%d" % int(mapid), "WOWF_WALKGRID_%d_PATH" % int(mapid)]
    if int(mapid) == 1453:
        names.append("WOWF_WALKGRID_PATH")
    for name in names:
        path = os.environ.get(name, "").strip()
        if path:
            return os.path.abspath(path) if os.path.isfile(path) else None
    for root in _find_repo_roots(wowhelper_dir):
        path = os.path.join(root, "wowhelper_dev", *spec.grid.split("/"))
        if os.path.isfile(path):
            return path
    return None


_HASH_CACHE = {}
# Arrays of the 3D map that tell how it was made, not where the ground is. The same map has other ones in another folder
# (model_paths), with other remarks in exclude.tsv (dd_status) or on another kind of processor (the last bits of the
# others). What is solid is in vertices, triangles and dd_walktop.
_BUILD_NOTES = frozenset(name + ".npy" for name in (
    "model_paths", "dd_status", "dd_bbox", "dd_height", "dd_map", "dd_pos", "dd_scale", "dd_width"))


def _bytes_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fp:
        for b in iter(lambda: fp.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def _arrays_sha256(path):
    """Of the name, CRC32 and size of every array, as the zip directory lists them. None: not a whole .npz file."""
    try:
        with zipfile.ZipFile(path) as z:
            rows = sorted((i.filename, i.CRC, i.file_size) for i in z.infolist() if i.filename not in _BUILD_NOTES)
    except (zipfile.BadZipFile, NotImplementedError, ValueError, struct.error):
        return None
    return hashlib.sha256(json.dumps(rows).encode("ascii")).hexdigest() if rows else None


def _map_hash(path):
    """Fingerprint of a 3D map file. Everybody makes the map out of his own game: its bytes differ with the folder and
    the zlib, its arrays do not. The bytes (_asset_hash) are right for a tile, a program or a cache of ours."""
    return _asset_hash(path, _arrays_sha256)


def _asset_hash(path, read=_bytes_sha256):
    if not path or not os.path.isfile(path):
        return None
    path = os.path.realpath(path)
    def stamp():
        s = os.stat(path)
        return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns
    before = stamp()
    old = _HASH_CACHE.get((path, read))
    if old and old[0] == before:
        return old[1]
    value = read(path)
    if before != stamp():
        raise OSError("geometry changed while reading")
    _HASH_CACHE[path, read] = before, value
    return value


def _geometry(mapid, path, sx, sy):
    spec = cm.map_spec(mapid)
    return dict(map_id=int(mapid), scale=[float(sx), float(sy)],
                transform=list(spec.transform or ()), bounds=list(spec.bbox or ()),
                grid_sha256=_map_hash(path) if spec.grid else None)


def default_plangate_code_dir(wowhelper_dir=None):
    """Locate wowhelper_dev/mesh3d/code containing plangate.py + sibling water_margin.py."""
    fallback = None
    for root in _find_repo_roots(wowhelper_dir):
        cand = os.path.join(root, "wowhelper_dev", "mesh3d", "code")
        if os.path.isfile(os.path.join(cand, "plangate.py")):
            wm_py = os.path.join(root, "wowhelper_dev", "water_margin", "water_margin.py")
            if os.path.isfile(wm_py):
                return cand
            if fallback is None:
                fallback = cand
    return fallback


def _load_grid3d_arrays(walkgrid_path, mapid=1453):
    """Bind cached arrays to their map and content. Keep only one full grid."""
    key = (int(mapid), _map_hash(walkgrid_path))
    if key[1] is None:
        raise ValueError("bad_grid_file")
    hit = _GRID3D_CACHE.get(key)
    if hit is not None:
        return hit
    _GRID3D_CACHE.clear()
    with np.load(walkgrid_path, allow_pickle=False) as d:
        bbox, step, ni, nj = cm.grid_header(d, mapid)
        obj = dict(x0=bbox[0], y0=bbox[2], c=step, bbox=bbox, nci=ni, ncj=nj,
                   cs=d["cs"], fz=d["fz"], ff=d["ff"], clr=d["clr"], mask=d["mask"])
    cs = obj["cs"]
    if (len(cs) != ni*nj+1 or cs[0] or np.any(cs[1:] < cs[:-1]) or
            any(len(obj[name]) != cs[-1] for name in ("fz", "ff", "clr", "mask"))):
        raise ValueError("bad_grid_arrays")
    _GRID3D_CACHE[key] = obj
    return obj


def _cell(g, x, y):
    x0, x1, y0, y1 = g["bbox"]
    if not (x0 <= x < x1 and y0 <= y < y1):
        return None
    return int((x-x0) / g["c"]) * g["ncj"] + int((y-y0) / g["c"])


def _floors(g, cell):
    return [k for k in range(int(g["cs"][cell]), int(g["cs"][cell+1]))
            if g["ff"][k] & 1 and math.isfinite(g["fz"][k])]


def query_3d_point(mx, my, indoors=None, walkgrid_path=None, mapid=1453,
                   anchor_z=None, previous_z=None):
    """Point evidence only. A floor does not constitute a traversable route."""
    try:
        spec = cm.map_spec(mapid)
    except ValueError:
        return {"ok": False, "reason": "unregistered_map"}
    gp = walkgrid_path or default_walkgrid_path(mapid)
    if not spec.grid or not gp or not os.path.isfile(gp):
        return {"ok": False, "reason": "no_walkgrid"}
    try:
        g = _load_grid3d_arrays(gp, mapid)
        cid = _cell(g, *cm.map_to_world(mapid, mx, my))
    except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        return {"ok": False, "reason": str(exc)}
    if cid is None:
        return {"ok": False, "reason": "out_of_bbox"}
    floors = _floors(g, cid)
    opened = [k for k in floors if g["ff"][k] & 2]
    roofed = [k for k in floors if not g["ff"][k] & 2]
    out = dict(ok=True, floors=len(floors), open_sky=len(opened), roofed=len(roofed),
               z=None, single_outdoor=False, clr_yd=0.0)
    if not floors:
        out.update(reason="no_floor", ok=(int(mapid) == 1453))
        return out
    candidates = floors
    for z in (anchor_z, previous_z):
        if z is not None:
            if not isinstance(z, (int, float, np.number)) or isinstance(z, bool) or not math.isfinite(z):
                return dict(out, ok=False, reason="bad_height")
            candidates = [k for k in candidates if abs(float(g["fz"][k])-z) <= 0.9]
    if not candidates:
        return dict(out, ok=False, reason="height_mismatch")
    if (len(candidates) > 1 and int(mapid) == 1453 and
            anchor_z is None and previous_z is None):
        # Keep the A01 unique open-sky exception. No guessing between stacked rooms.
        if indoors is False and len(opened) == 1:
            candidates = opened
        elif indoors is True and len(roofed) == 1:
            candidates = roofed
    if len(candidates) != 1:
        return dict(out, ok=(int(mapid) == 1453), reason="level_unknown")
    k = candidates[0]
    single = ((indoors is False and (len(floors) == 1 or (len(opened) == 1 and k in opened)))
              or (indoors is None and len(floors) == len(opened) == 1))
    return dict(out, z=round(float(g["fz"][k]), 2), single_outdoor=single,
                clr_yd=round(int(g["clr"][k]) * g["c"], 2))


def _file_sig(nav_dir, names):
    out = []
    for nm in names:
        fp = os.path.join(nav_dir, nm)
        try:
            st = os.stat(fp)
            out.append([nm, int(st.st_size), int(st.st_mtime_ns)])
        except OSError:
            out.append([nm, None, None])
    return out


def _walked_size(nav_dir):
    fp = os.path.join(nav_dir, "walked.tsv")
    try:
        return int(os.stat(fp).st_size)
    except OSError:
        return 0


def _stepdown_drop_sig(nav_dir):
    """Digest exactly the reverse risks consumed by CorridorMap."""
    hp = os.path.join(nav_dir, "stepdown_hops.tsv")
    h = hashlib.md5()
    sp = os.path.join(nav_dir, "stepdown.tsv")
    n_drops = 0
    for x0, y0, x1, y1, hd, ms in cm._drop_risks(sp, hp):
        line = "%.4f,%.4f,%.4f,%.4f,%.1f,%.0f\n" % (x0, y0, x1, y1, hd, ms)
        h.update(line.encode("ascii"))
        n_drops += 1
    return "%d:%s" % (n_drops, h.hexdigest())


def _read_walked_tail(nav_dir, start_offset, sx, sy):
    """Seek directly to start_offset in walked.tsv and parse only newly appended rows.

    Returns (ok, tail_pts_map_ind, tail_vcentre_cells, new_size).
    """
    fp = os.path.join(nav_dir, "walked.tsv")
    try:
        cur_size = int(os.stat(fp).st_size)
    except OSError:
        return False, [], set(), 0
    if start_offset <= 0 or cur_size < start_offset:
        return False, [], set(), cur_size
    if cur_size == start_offset:
        return True, [], set(), cur_size
    try:
        with open(fp, "rb") as f:
            hdr_b = f.readline()
            if not hdr_b:
                return False, [], set(), cur_size
            hdr = hdr_b.decode("utf-8", errors="replace").rstrip("\r\n").split("\t")
            hmap = {name: idx for idx, name in enumerate(hdr)}
            i_x = hmap.get("x", 2)
            i_y = hmap.get("y", 3)
            i_flags = hmap.get("flags", -1)
            i_in = hmap.get("in", -1)
            min_cols = max(i_x, i_y) + 1
            seek_pos = max(start_offset, f.tell())
            f.seek(seek_pos)
            tail_bytes = f.read()
    except OSError:
        return False, [], set(), cur_size

    pts = []
    vcentre = set()
    for row_no, raw_ln in enumerate(tail_bytes.splitlines()):
        if row_no % 4096 == 0:
            cm._stop_point()
        if not raw_ln or raw_ln.startswith(b"#"):
            continue
        parts = raw_ln.decode("utf-8", errors="replace").rstrip("\r\n").split("\t")
        if len(parts) < min_cols:
            continue
        try:
            mx = float(parts[i_x])
            my = float(parts[i_y])
        except ValueError:
            continue
        ind = -1
        if i_flags >= 0 and i_flags < len(parts):
            fl = cm._parse_int_flags(parts[i_flags])
            if fl is not None:
                ind = 1 if (fl & (1 << cm.F1_INDOORS)) else 0
        elif i_in >= 0 and i_in < len(parts):
            iv = parts[i_in].strip()
            if iv == "1":
                ind = 1
            elif iv == "0":
                ind = 0
        pts.append((mx, my, ind))
        vcentre.add((int(math.floor(mx * sx)), int(math.floor(my * sy))))
    return True, pts, vcentre, cur_size


def _cleanup_stale_cache_tmps(cache_dir, max_age_s=60.0):
    """Remove leftover corridor_v1.*.tmp.* files left behind by cancelled saves."""
    if not os.path.isdir(cache_dir):
        return 0
    now = time.time()
    removed = 0
    try:
        names = os.listdir(cache_dir)
    except OSError:
        return 0
    for nm in names:
        if not (nm.startswith(CACHE_NPZ + ".tmp.") or nm.startswith(CACHE_META + ".tmp.")):
            continue
        fp = os.path.join(cache_dir, nm)
        try:
            st = os.stat(fp)
            stale = (now - st.st_mtime) >= max_age_s
            if not stale:
                # Also remove immediately if owning PID is no longer alive
                parts = nm.split(".tmp.")
                if len(parts) >= 2:
                    pid_tok = parts[1].split(".")[0]
                    if pid_tok.isdigit() and int(pid_tok) != os.getpid():
                        try:
                            import psutil
                            if not psutil.pid_exists(int(pid_tok)):
                                stale = True
                        except Exception:
                            pass
            if stale:
                os.remove(fp)
                removed += 1
        except OSError:
            pass
    return removed


def _diff_sig_names(old_sig, new_sig):
    old_m = {row[0]: tuple(row[1:]) for row in (old_sig or ())}
    changed = []
    for row in (new_sig or ()):
        if old_m.get(row[0]) != tuple(row[1:]):
            changed.append(row[0])
    return changed


def _code_digest():
    h = hashlib.md5()
    for fn in ("corridor_map.py", "nav_planner_v2.py"):
        fp = os.path.join(HERE, fn)
        if os.path.isfile(fp):
            with open(fp, "rb") as f:
                h.update(f.read())
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Lightweight duck-typed CSR views for navmap.NavMap compatibility
# ---------------------------------------------------------------------------

class LazyCSRAdjView(object):
    """Read-only sequence view mimicking NavMap.gadj / gadj_all over flat CSR."""

    def __init__(self, indptr, nbr, weight, eflags=None, forbid_mask=0):
        self._indptr = indptr
        self._nbr = nbr
        self._weight = weight
        self._eflags = eflags
        self._forbid = int(forbid_mask)
        self._n = max(0, len(indptr) - 1)

    def __len__(self):
        return self._n

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[k] for k in range(*i.indices(self._n))]
        if i < 0:
            i += self._n
        if i < 0 or i >= self._n:
            raise IndexError(i)
        s = int(self._indptr[i])
        e = int(self._indptr[i + 1])
        nbr = self._nbr
        w = self._weight
        if self._forbid and self._eflags is not None:
            ef = self._eflags
            fb = self._forbid
            return [(int(nbr[k]), float(w[k])) for k in range(s, e) if (int(ef[k]) & fb) == 0]
        return [(int(nbr[k]), float(w[k])) for k in range(s, e)]


class LazyKindView(object):
    """Read-only mapping view mimicking NavMap.gekind over flat CSR."""

    def __init__(self, indptr, nbr, edge_kind):
        self._indptr = indptr
        self._nbr = nbr
        self._kind = edge_kind
        self._n = max(0, len(indptr) - 1)

    def __len__(self):
        # CSR packs one kind per distinct directed edge, including blocked
        # edges. Match get() without scanning rows or building a dict.
        return len(self._kind)

    def get(self, key, default=None):
        if not isinstance(key, tuple) or len(key) != 2:
            return default
        u, v = int(key[0]), int(key[1])
        if u < 0 or u >= self._n:
            return default
        s = int(self._indptr[u])
        e = int(self._indptr[u + 1])
        # CSR rows are sorted by destination node id
        lo, hi = s, e
        nbr = self._nbr
        while lo < hi:
            mid = (lo + hi) >> 1
            val = int(nbr[mid])
            if val < v:
                lo = mid + 1
            elif val > v:
                hi = mid
            else:
                return EDGE_KIND_TO_STR.get(int(self._kind[mid]), "f")
        return default

    def __getitem__(self, key):
        res = self.get(key, None)
        if res is None:
            raise KeyError(key)
        return res

    def __contains__(self, key):
        return self.get(key, None) is not None


# ---------------------------------------------------------------------------
# Corridor -> walk2 waypoint translator (with corridor-safe simplification)
# ---------------------------------------------------------------------------

def _perp_dist_yd(px, py, ax, ay, bx, by):
    dx = bx - ax
    dy = by - ay
    l2 = dx * dx + dy * dy
    if l2 <= 1e-12:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
    return math.hypot(px - (ax + dx * t), py - (ay + dy * t))


def _turn_angle_deg(ax, ay, bx, by, cx, cy):
    v1x, v1y = bx - ax, by - ay
    v2x, v2y = cx - bx, cy - by
    l1 = math.hypot(v1x, v1y)
    l2 = math.hypot(v2x, v2y)
    if l1 <= 1e-6 or l2 <= 1e-6:
        return 0.0
    cos_a = max(-1.0, min(1.0, (v1x * v2x + v1y * v2y) / (l1 * l2)))
    return math.degrees(math.acos(cos_a))


def _drop_repeat_jump_flags(cmap, points, sources):
    """Keep the first trigger per learned spot on each short open pass.

    Run after smoothing so all matched anchors protect the original chords.
    Do not remove geometry, change segment evidence or bridge a stop.
    """
    removed = 0
    prev = None
    for p in points:
        flags = p["flags"]
        source = sources.get(p.get("node"))
        if (source is None or "jump" not in flags or set(flags) - {"jump", "slow"} or
                p.get("zone") or p.get("portal") or p.get("mode") != "run"):
            prev = None
            continue
        xy = cmap.to_yd(p["x"], p["y"])
        if prev is not None:
            dist = span + math.hypot(xy[0] - prev[0], xy[1] - prev[1])
            if (source == last_source and ("slow" in flags) == slow and dist <= 1.5 + 1e-9):
                p["flags"] = [f for f in flags if f not in ("jump", "slow")]
                removed += 1
                span, prev = dist, xy
                continue
        span, prev, last_source, slow = 0.0, xy, source, "slow" in flags
    return removed


def translate_corridor_path(
    cmap,
    node_path,
    start_map_xy,
    goal_map_xy,
    final_walk=False,
    rule1_run_all=True,
    stop_turn_deg=35.0,
    jumps=None,
    seg_max_yd=28.0,
    closed_places=None,
    portal_edge_map=None,
):
    """Translate raw CorridorMap node ids into simplified walk2 waypoint dicts.

    Preserves:
      - All portal transitions (tp) with full portal records
      - All levels-zone vertices (node + zone preserved, no cross-floor shortcuts)
      - All matched jump points (jumps.tsv)
      - Verified/seed transition boundaries and real per-segment ver/seed/unk lengths
      - Safe corridor margins (tighter deviation where 3D clr < 1.5 yd or near water;
        never shortcuts across water, hazards, or closed_places barriers)
      - Owner Rule 1: run everywhere except final <= 3.0 yd approaching NPC stand.
    """
    if not node_path:
        return [], {}

    nn = len(node_path)
    exact_shapes = [
        sh for sh in cmap.shapes
        if sh["cat"] in ("circle", "poly", "field", "wcircle", "wpoly")
    ]
    wg_meta = getattr(cmap, "_wgrid_meta", None)
    if wg_meta is None and getattr(cmap, "water_cells", None):
        cmap.ensure_water_grid()
        wg_meta = getattr(cmap, "_wgrid_meta", None)
    has_3d = len(cmap.clr_min) == len(cmap.nx)
    if portal_edge_map is None:
        portal_edge_map = dict(
            ((int(pr["tail"]), int(pr["head"])), pr)
            for pr in (getattr(cmap, "portals_meta", None) or ())
        )

    def water_dist_at(wx, wy):
        if wg_meta is None:
            return 99.0
        wgrid, ox, oy, gx, gy = wg_meta
        ii = int(math.floor(wx)) - ox
        jj = int(math.floor(wy)) - oy
        if 0 <= ii < gx and 0 <= jj < gy:
            return float(wgrid[ii, jj])
        return 99.0

    # Pre-index valid jump spots (state ok / slow)
    jump_list = []
    for jp in (jumps or ()):
        st = (jp.get("state") or "").strip().lower()
        if st in ("ok", "slow"):
            jx, jy = cmap.to_yd(jp["x"], jp["y"])
            jump_list.append((jx, jy, float(jp.get("h", 0.0)), st == "slow"))

    # Build per-node attributes along raw path
    raw_x = [float(cmap.nx[u]) for u in node_path]
    raw_y = [float(cmap.ny[u]) for u in node_path]
    raw_zone = [int(cmap.n_zone[u]) for u in node_path]
    raw_clr = [float(cmap.clr_min[u]) if has_3d else -1.0 for u in node_path]
    raw_z = [float(cmap.floor_z[u]) if len(cmap.floor_z) == len(cmap.nx) else float("nan") for u in node_path]
    raw_wd = [water_dist_at(raw_x[i], raw_y[i]) for i in range(nn)]
    raw_verified = [bool(cmap.n_flags[u] & cm.NF_VERIFIED) for u in node_path]
    raw_seed = [bool(cmap.n_flags[u] & cm.NF_SEED) for u in node_path]
    raw_narrow = [bool(cmap.n_flags[u] & cm.NF_NARROW_3D) for u in node_path]
    seed_susp = getattr(cmap, "seed_suspect", set()) or set()

    # Identify mandatory keep indices (endpoints, portals, levels, jumps, narrow/ver transitions)
    keep = set([0, nn - 1])
    portal_after = set()
    jump_at = {}  # raw idx -> is_slow
    jump_sources = {}
    edge_kind_raw = ["fx"] * nn
    edge_flags_raw = [cm.EF_VERIFIED] * nn

    for i in range(nn):
        if raw_zone[i]:
            keep.add(i)
        if i > 0:
            u = node_path[i - 1]
            v = node_path[i]
            # Find edge kind & flags in CSR
            s_e = int(cmap.indptr[u])
            e_e = int(cmap.indptr[u + 1])
            ek = cm.EK_FWD_EXEC
            ef = cm.EF_VERIFIED if (raw_verified[i - 1] and raw_verified[i]) else 0
            for ei in range(s_e, e_e):
                if int(cmap.nbr[ei]) == v:
                    ek = int(cmap.edge_kind[ei])
                    ef = int(cmap.edge_flags[ei])
                    break
            edge_kind_raw[i] = EDGE_KIND_TO_STR.get(ek, "f")
            edge_flags_raw[i] = ef
            if ek == cm.EK_PORTAL:
                keep.add(i - 1)
                keep.add(i)
                portal_after.add(i - 1)
            if raw_narrow[i] != raw_narrow[i - 1]:
                keep.add(i - 1)
                keep.add(i)
            if raw_verified[i] != raw_verified[i - 1]:
                keep.add(i - 1)
                keep.add(i)
            # Match recorded jumps along travel heading
            if jump_list and ek != cm.EK_PORTAL:
                dx = raw_x[i] - raw_x[i - 1]
                dy = raw_y[i] - raw_y[i - 1]
                if dx * dx + dy * dy > 0.04:
                    hd = math.degrees(math.atan2(dy, dx)) % 360.0
                    best = None
                    for jx, jy, jh, is_slow in jump_list:
                        d2 = (raw_x[i] - jx) ** 2 + (raw_y[i] - jy) ** 2
                        if not (d2 <= 1.0 and abs((hd - jh + 180.0) % 360.0 - 180.0) <= 45.0):
                            continue
                        # Retain the original first-match pace policy. The
                        # nearest matching record only identifies repetitions.
                        jump_at.setdefault(i, is_slow)
                        if best is None or d2 < best:
                            best = d2
                            jump_sources[int(v)] = (jx, jy, jh)
                    if best is not None:
                        keep.add(i)
                        if i > 1:
                            keep.add(i - 1)

    # Rule 1 final-walk anchor: ensure simplification preserves a waypoint within 3.0 yd of goal
    if final_walk and nn >= 2:
        rem_acc = 0.0
        anchor_w = None
        for i in range(nn - 1, 0, -1):
            if (i - 1) in portal_after:
                break
            d_seg = math.hypot(raw_x[i] - raw_x[i - 1], raw_y[i] - raw_y[i - 1])
            if rem_acc + d_seg <= 3.0:
                rem_acc += d_seg
                anchor_w = i - 1
            else:
                break
        if anchor_w is not None:
            keep.add(anchor_w)

    # Corridor-safe Douglas-Peucker simplification between consecutive keep anchors
    def _chord_safe(a_idx, b_idx):
        if b_idx <= a_idx + 1:
            return True
        ax, ay = raw_x[a_idx], raw_y[a_idx]
        bx, by = raw_x[b_idx], raw_y[b_idx]
        chord_len = math.hypot(bx - ax, by - ay)
        if chord_len > seg_max_yd:
            return False
        # Strict check: never cross hazard/water cells or closed_places barriers
        if cmap._bad_edge_yd(ax, ay, bx, by, cmap.hazard_cells, cmap.water_cells, exact_shapes):
            return False
        if closed_places:
            for cp in closed_places:
                if cm._crosses_closed_yd(ax, ay, bx, by, cp):
                    return False
        # Deviation limit adapts to tightest 3D clearance & water distance in span
        min_clr = 99.0
        min_wd = 99.0
        for k in range(a_idx, b_idx + 1):
            if raw_clr[k] >= 0.0 and raw_clr[k] < min_clr:
                min_clr = raw_clr[k]
            if raw_wd[k] < min_wd:
                min_wd = raw_wd[k]
        if min_wd < 4.5 or min_clr < 1.5 or min_clr == 99.0:
            max_dev = 0.20
        elif min_clr < 2.5:
            max_dev = 0.30
        else:
            max_dev = 0.40
        for k in range(a_idx + 1, b_idx):
            if _perp_dist_yd(raw_x[k], raw_y[k], ax, ay, bx, by) > max_dev:
                return False
        return True

    def _simplify_span(a_idx, b_idx, out_indices):
        if b_idx <= a_idx + 1:
            return
        if _chord_safe(a_idx, b_idx):
            return
        ax, ay = raw_x[a_idx], raw_y[a_idx]
        bx, by = raw_x[b_idx], raw_y[b_idx]
        best_k = -1
        best_d = -1.0
        for k in range(a_idx + 1, b_idx):
            d = _perp_dist_yd(raw_x[k], raw_y[k], ax, ay, bx, by)
            if d > best_d:
                best_d = d
                best_k = k
        if best_k <= a_idx:
            best_k = (a_idx + b_idx) // 2
        _simplify_span(a_idx, best_k, out_indices)
        out_indices.append(best_k)
        _simplify_span(best_k, b_idx, out_indices)

    anchors = sorted(keep)
    kept_indices = [anchors[0]]
    for a, b in zip(anchors, anchors[1:]):
        if a in portal_after:
            kept_indices.append(b)
            continue
        _simplify_span(a, b, kept_indices)
        kept_indices.append(b)

    # Compute cumulative remaining distance to goal for Rule 1 final walk (<= 3.0 yd)
    m_pts = len(kept_indices)
    seg_lens = [0.0] * m_pts
    for idx in range(1, m_pts):
        i0 = kept_indices[idx - 1]
        i1 = kept_indices[idx]
        if i0 in portal_after:
            seg_lens[idx] = 0.0
        else:
            seg_lens[idx] = math.hypot(raw_x[i1] - raw_x[i0], raw_y[i1] - raw_y[i0])

    rem_to_goal = [0.0] * m_pts
    acc = 0.0
    for idx in range(m_pts - 1, 0, -1):
        acc += seg_lens[idx]
        rem_to_goal[idx - 1] = acc

    # Build navmap.write_route / cut_leg / walk_text compatible waypoint dicts
    waypoints = []
    portals_used = []
    tot_len = 0.0
    ver_len = 0.0
    seed_len = 0.0
    unk_len = 0.0
    min_clr_all = None
    min_wd_all = None
    yd_clr_lt1 = 0.0
    yd_near_w = 0.0
    n_jumps = 0
    n_rev_unver = 0

    for idx, ri in enumerate(kept_indices):
        mx, my = cmap.to_map(raw_x[ri], raw_y[ri])
        flags = []
        edges_used = []
        seg_l = seg_lens[idx]
        seg_dict = None
        portal_rec = None

        if idx > 0:
            prev_ri = kept_indices[idx - 1]
            is_portal = prev_ri in portal_after
            span_edges = set(edge_kind_raw[prev_ri + 1:ri + 1])
            edges_used = sorted(span_edges)
            if "ru" in span_edges:
                n_rev_unver += 1

            # Determine actual verified / seed / unknown distance breakdown along raw span
            raw_v = 0.0
            raw_s = 0.0
            raw_u = 0.0
            span_susp = 0
            for k in range(prev_ri + 1, ri + 1):
                if (k - 1) in portal_after:
                    continue
                d_step = math.hypot(raw_x[k] - raw_x[k - 1], raw_y[k] - raw_y[k - 1])
                if (edge_flags_raw[k] & cm.EF_VERIFIED) != 0:
                    raw_v += d_step
                elif raw_seed[k - 1] or raw_seed[k]:
                    raw_s += d_step
                else:
                    raw_u += d_step
                if (int(math.floor(raw_x[k])), int(math.floor(raw_y[k]))) in seed_susp:
                    span_susp += 1
            raw_tot = raw_v + raw_s + raw_u
            if seg_l > 0.0 and raw_tot > 1e-9:
                sc_seg = seg_l / raw_tot
                seg_v = raw_v * sc_seg
                seg_s = raw_s * sc_seg
                seg_u = raw_u * sc_seg
            elif seg_l > 0.0:
                if raw_verified[prev_ri] and raw_verified[ri]:
                    seg_v, seg_s, seg_u = seg_l, 0.0, 0.0
                elif raw_seed[prev_ri] or raw_seed[ri]:
                    seg_v, seg_s, seg_u = 0.0, seg_l, 0.0
                else:
                    seg_v, seg_s, seg_u = 0.0, 0.0, seg_l
            else:
                seg_v = seg_s = seg_u = 0.0

            # Determine if segment needs narrow tolerance
            span_narrow = any(raw_narrow[k] for k in range(prev_ri, ri + 1))
            span_wd = min(raw_wd[k] for k in range(prev_ri, ri + 1))
            span_clr_vals = [raw_clr[k] for k in range(prev_ri, ri + 1) if raw_clr[k] >= 0.0]
            span_clr = min(span_clr_vals) if span_clr_vals else None

            if span_clr is not None:
                min_clr_all = span_clr if min_clr_all is None else min(min_clr_all, span_clr)
                if span_clr < 1.0:
                    yd_clr_lt1 += seg_l
            if span_wd < 90.0:
                min_wd_all = span_wd if min_wd_all is None else min(min_wd_all, span_wd)
                if span_wd < 3.0:
                    yd_near_w += seg_l

            tot_len += seg_l
            ver_len += seg_v
            seed_len += seg_s
            unk_len += seg_u

            seg_dict = {
                "len": round(seg_l, 4),
                "ver": round(seg_v, 4),
                "seed": round(seg_s, 4),
                "unk": round(seg_u, 4),
                "wdist": round(span_wd, 2) if span_wd < 90.0 else None,
                "kclear": round(span_clr, 2) if span_clr is not None else None,
                "odist": None,
                "suspect": span_susp,
                "noexp": 0,
                "graph": True,
            }

            if is_portal:
                flags.append("tp")
                u_p = int(node_path[prev_ri])
                v_p = int(node_path[ri])
                pr_found = portal_edge_map.get((u_p, v_p))
                if pr_found is not None:
                    portal_rec = dict(pr_found)
                else:
                    px0, py0 = cmap.to_map(raw_x[prev_ri], raw_y[prev_ri])
                    portal_rec = {
                        "tail": u_p,
                        "head": v_p,
                        "x0": round(px0, 4),
                        "y0": round(py0, 4),
                        "x1": round(mx, 4),
                        "y1": round(my, 4),
                        "heading": None,
                        "src": "",
                        "note": "",
                        "head_poly": int(cmap.n_poly[v_p]),
                        "head_arc": float(cmap.n_arc[v_p]) if len(cmap.n_arc) > v_p else 0.0,
                    }
                portals_used.append(dict(portal_rec))
            elif span_narrow or span_wd < 3.0 or raw_zone[ri]:
                flags.append("narrow")

            if ri in jump_at:
                flags.append("jump")
                if jump_at[ri]:
                    flags.append("slow")
                n_jumps += 1

            # Turn stop flag only for genuinely sharp corners on constrained ground
            if 0 < idx < m_pts - 1 and not is_portal and ri not in portal_after:
                nxt_ri = kept_indices[idx + 1]
                ang = _turn_angle_deg(
                    raw_x[prev_ri], raw_y[prev_ri],
                    raw_x[ri], raw_y[ri],
                    raw_x[nxt_ri], raw_y[nxt_ri],
                )
                clr_here = raw_clr[ri] if raw_clr[ri] >= 0.0 else 1.0
                if ang >= stop_turn_deg and (clr_here < 1.8 or ang >= 55.0 or raw_zone[ri]):
                    flags.append("stop")

        # Owner Rule 1: run everywhere except within 3.0 yd of target NPC stand
        if idx == 0:
            mode = "walk"
            why = ""
        elif final_walk and rem_to_goal[idx - 1] <= 3.0:
            mode = "walk"
            why = "npc"
        elif rule1_run_all:
            mode = "run"
            why = ""
        else:
            mode = "run"
            why = ""

        pt = {
            "x": round(mx, 4),
            "y": round(my, 4),
            "mode": mode,
            "flags": flags,
            "why": why,
            "edges": edges_used,
            "tol": None,
            "node": int(node_path[ri]),
            "zone": bool(raw_zone[ri]),
            "clr_3d": round(raw_clr[ri], 2) if raw_clr[ri] >= 0.0 else None,
            "z": round(raw_z[ri], 2) if math.isfinite(raw_z[ri]) else None,
        }
        if seg_dict is not None:
            pt["seg"] = seg_dict
        if portal_rec is not None:
            pt["portal"] = portal_rec
        waypoints.append(pt)

    meta = {
        "length": tot_len,
        "verified_share": (ver_len / tot_len) if tot_len > 1e-6 else 1.0,
        "seed_share": (seed_len / tot_len) if tot_len > 1e-6 else 0.0,
        "unknown_share": (unk_len / tot_len) if tot_len > 1e-6 else 0.0,
        "min_clear": min_clr_all,
        "min_water": min_wd_all,
        "yd_clear_lt1": yd_clr_lt1,
        "yd_near_water": yd_near_w,
        "jumps_planned": n_jumps,
        "jump_sources": jump_sources,
        "reverse_unverified": n_rev_unver,
        "raw_nodes": nn,
        "simplified_points": len(waypoints),
        "portals": portals_used,
    }
    return waypoints, meta


# ---------------------------------------------------------------------------
# Plangate 3D static route safety auditor (in-process wrapper)
# ---------------------------------------------------------------------------

# Six flat-floor slide frames and the first airborne frame of walk2_4787.
# Preserve the observed contact band even though the static mesh has no wall here.
_BANK_CONTACT = ((33.6480, 65.3600), (33.6248, 65.3612), (33.5996, 65.3624),
                 (33.5768, 65.3640), (33.5504, 65.3652), (33.5252, 65.3648),
                 (33.4536, 65.3188))
_DIR_BITS = {(int(i), int(j)): 1 << k for k, (i, j) in enumerate(zip(cm.DI8, cm.DJ8))}


def _reject(why, at=None):
    return dict(ok=False, state="error", why=why, at=at, checked_3d=False)


def _check_segments(mid, points, closed, scale):
    sx, sy = scale
    for a, b in zip(points, points[1:]):
        ax, ay = a[0]*sx, a[1]*sy
        bx, by = b[0]*sx, b[1]*sy
        if any(cm._crosses_closed_yd(ax, ay, bx, by, cp) for cp in closed):
            return _reject("closed", b)
        if mid == 1455 and any(_perp_dist_yd(x*sx, y*sy, ax, ay, bx, by) <= 1.0
                               for x, y in _BANK_CONTACT):
            return _reject("A03_slide", b)
    return None


def _follow_floor(g, points, hints, anchor):
    """Follow one contiguous 1455 layer through every chord, including endpoints."""
    prev = prev_cell = None
    result = []
    for i, (x, y) in enumerate(points):
        bx, by = cm.map_to_world(1455, x, y)
        ax, ay = cm.map_to_world(1455, *points[i-1]) if i else (bx, by)
        steps = max(1, int(math.ceil(math.hypot(bx-ax, by-ay) / (0.5*g["c"]))))
        for j in range(1, steps+1):
            f = j / steps
            cell = _cell(g, ax+(bx-ax)*f, ay+(by-ay)*f)
            if cell is None:
                raise ValueError("out_of_bbox")
            opts = _floors(g, cell)
            if not opts:
                raise ValueError("no_floor")
            if prev_cell is not None and prev_cell != cell:
                a, b = divmod(prev_cell, g["ncj"])
                c, d = divmod(cell, g["ncj"])
                if not int(g["mask"][prev]) & _DIR_BITS.get((c-a, d-b), 0):
                    raise ValueError("closed_grid_edge")
            for z in (float(g["fz"][prev]) if prev is not None else anchor,
                      hints[i] if j == steps else None):
                if z is not None:
                    if not math.isfinite(float(z)):
                        raise ValueError("bad_height")
                    opts = [k for k in opts if abs(float(g["fz"][k])-float(z)) <= 0.9]
            if len(opts) != 1:
                raise ValueError("level_unknown" if opts else "height_mismatch")
            prev, prev_cell = opts[0], cell
            if not g["mask"][prev]:
                raise ValueError("closed_grid_edge")
            water = g["wz"][cell]
            # The forge also has magma. Reject contact even in shallow liquid.
            if math.isfinite(water) and 0 <= water - g["fz"][prev] < 40:
                raise ValueError("liquid")
        result.append(float(g["fz"][prev]))
    return result


def _read_audit_file(path, mid):
    import csv
    points, maps = [], []
    with open(path, encoding="utf-8-sig") as fp:
        for line in fp:
            a = line.partition("#")[0].split()
            if not a:
                continue
            if a[0].lower() == "map":
                maps.append(int(a[1]))
            if a[0].lower() == "p":
                points.append((float(a[1]), float(a[2])))
    if maps != [mid]:
        raise ValueError("map_changed")
    hints = [None] * len(points)
    sidecar = os.fspath(path) + ".z.tsv"
    if os.path.isfile(sidecar):
        with open(sidecar, encoding="utf-8-sig") as fp:
            records = list(csv.DictReader(fp, delimiter="\t"))
        if len(records) != len(points):
            raise ValueError("height_count_mismatch")
        for i, (row, (x, y)) in enumerate(zip(records, points)):
            if (abs(float(row["mapx"])-x) > .00011 or abs(float(row["mapy"])-y) > .00011 or
                    not all(math.isfinite(float(row[k])) for k in ("mapx", "mapy"))):
                raise ValueError("height_point_mismatch")
            if "wx" in row and "wy" in row:
                u, v = cm.map_to_world(mid, x, y)
                if not math.hypot(u-float(row["wx"]), v-float(row["wy"])) < .2:
                    raise ValueError("height_world_mismatch")
            hints[i] = float(row.get("wz", row.get("z")))
            if not math.isfinite(hints[i]):
                raise ValueError("bad_height")
    return points, hints


class PlangateAuditor(object):
    """Bind the same plangate kernels to one geometry set, without changing module globals."""

    def __init__(self, wowhelper_dir=None, mapid=1453, walkgrid_path=None, cache_dir=None):
        self.spec = cm.map_spec(mapid)
        self.mapid = int(mapid)
        self._code_dir = default_plangate_code_dir(wowhelper_dir)
        self._wh = wowhelper_dir
        self._path = walkgrid_path
        self._cache_dir = cache_dir or os.environ.get("WOWF_GATE_CACHE") or os.path.join(
            wowhelper_dir or HERE, "data", "nav", str(self.mapid), "cache", "gate")
        self._gate = self._key = None
        self.load_err = None

    def available(self):
        return bool(self.spec.grid and self._code_dir and os.path.isfile(os.path.join(self._code_dir, "plangate.py")))

    def _assets(self):
        import glob
        path = self._path or default_walkgrid_path(self.mapid, self._wh)
        if not self.spec.grid or not path or not os.path.isfile(path):
            raise ValueError("no_walkgrid")
        path = os.path.abspath(path)
        out = os.path.dirname(path)
        raw = os.path.join(os.path.dirname(out), "raw")
        names = self.spec.models
        # Stormwind's historical plangate uses the harbour terrain correction.
        if (self.mapid == 1453 and not self._path and os.path.basename(path) == "walkgrid_dd.npz"
                and os.path.isfile(os.path.join(out, "harbour", "walkgrid_dd_h.npz"))):
            path = os.path.join(out, "harbour", "walkgrid_dd_h.npz")
            names = (names[0], "harbour/terrain_up.npz", names[2], "no")
        assets = [path] + [os.path.join(out, f) for f in names[:3]]
        tiles = sorted(p for p in glob.glob(os.path.join(raw, "azeroth_*_*.adt"))
                       if "_obj" not in os.path.basename(p) and "_tex" not in os.path.basename(p))
        if not tiles or any(not os.path.isfile(p) for p in assets):
            raise ValueError("incomplete_geometry")
        files = tiles + [os.path.join(self._code_dir, "plangate.py"),
                         os.path.join(self._code_dir, "..", "..", "water_margin", "water_margin.py")]
        marks = [(os.path.basename(p), _map_hash(p)) for p in assets]
        if any(mark is None for _, mark in marks):
            raise ValueError("incomplete_geometry")
        signature = [self.mapid, self.spec, marks + [(os.path.basename(p), _asset_hash(p)) for p in files]]
        key = hashlib.sha256(json.dumps(signature).encode("ascii")).hexdigest()
        return assets, raw, names[3], key

    def _ensure_gate(self):
        import importlib.util
        import types
        if not self.available():
            self.load_err = "no_walkgrid" if not self.spec.grid else "plangate_not_found"
            return False
        try:
            assets, raw, flip, key = self._assets()
            if self._gate is not None and key == self._key:
                return True
            self._gate = None
            mod = importlib.util.spec_from_file_location("_map_gate", os.path.join(self._code_dir, "plangate.py"))
            pg = importlib.util.module_from_spec(mod)
            mod.loader.exec_module(pg)
            pg.CACHE = os.path.join(self._cache_dir, "numba")
            pg.OBST_CACHE = os.path.join(self._cache_dir, key)
            g = pg.Gate()
            with np.load(assets[0], allow_pickle=False) as d:
                bbox, _, _, _ = cm.grid_header(d, self.mapid)
            # The original Gate.load() always calls map_setup(1453). Inject
            # per-map geometry before check(), just as in the offline survey.
            old_path = sys.path[:]
            try:
                sys.path.insert(0, self._code_dir)
                w = g._import()
                g.wmg = types.SimpleNamespace(**vars(w))
                g.wmg.CACHE = pg.OBST_CACHE
                m = g.M = w.MapData()
                m.map_id = self.mapid
                m.ox, m.oy, m.sx, m.sy = self.spec.transform
                m.grid, m.coll, m.terrain, m.dd = assets
                m.raw, m.terrain_flip = raw, flip
                g.W = g._world(g.wmg, m)
            finally:
                sys.path[:] = old_path
            if self._assets()[3] != key:
                raise ValueError("geometry_changed")
            self._grid = dict(bbox=bbox, c=g.W.c, ncj=g.W.ncj, cs=g.W.cs, fz=g.W.fz,
                              ff=g.W.ff, mask=g.W.mask, wz=g.W.wz)
            self._gate, self._key, self.load_err = g, key, None
            return True
        except Exception as exc:
            self.load_err = str(exc)
            return False

    def check_points(self, points, heights=None, both=False, start_z=None,
                     closed=(), scale=None, expected_start=None, expected_end=None):
        """Validate exactly the points which would be dispatched, never join different maps."""
        t0 = time.perf_counter()
        mid = self.mapid
        if not self.spec.grid:
            return _reject("no_walkgrid")
        if len(points) < 2 or any(not (0 <= x <= 100 and 0 <= y <= 100) for x, y in points):
            return _reject("invalid_points")
        for q, ref in ((points[0], expected_start), (points[-1], expected_end)):
            if ref is not None and tuple(q) != tuple(ref):
                return _reject("endpoint_mismatch")
        hints = [None] * len(points) if heights is None else list(heights)
        if len(hints) != len(points):
            return _reject("height_count_mismatch")
        for pts in ([points, points[::-1]] if both else [points]):
            stop = _check_segments(mid, pts, closed or (), scale or self.spec.walk)
            if stop:
                return stop
        if not self._ensure_gate():
            return _reject(self.load_err or "load_error")
        gate = self._gate
        w, M = gate.wmg, gate.M
        R = w.Route()
        R.name = R.path = "corridor"
        R.map = mid
        R.pts = [(x, y, "run") for x, y in points]
        try:
            if mid == 1455:
                hints = _follow_floor(self._grid, points, hints, start_z)
                if both:
                    _follow_floor(self._grid, points[::-1], hints[::-1], hints[-1])
            R.zpts = hints if all(z is not None for z in hints) else None
            dirs = []
            for name, route in ([("in", R), ("back", w.reverse_route(R))] if both else [("in", R)]):
                route.samples = w.sample_route(route, M)
                if not route.samples:
                    return _reject("zero_length")
                fail, why, at, text, blocks, n, wet, missing = gate._judge(route)
                dirs.append(dict(dir=name, ok=not fail, why=why, at=at, text=text,
                                 n=n, under=wet, nofloor=missing))
                if fail or (mid == 1455 and missing):
                    return dict(_reject(why if fail else "no_floor", at), dirs=dirs, blocks=blocks)
        except (ValueError, IndexError, TypeError, OSError) as exc:
            return _reject(str(exc))
        return dict(ok=True, state="pass", why="-", dirs=dirs, at=None, blocks=[],
                    ms=round(1000*(time.perf_counter()-t0), 1), checked_3d=True, heights=hints)

    def check_route_file(self, route_path, both=False, **kw):
        if not self.spec.grid:
            return _reject("no_walkgrid")
        try:
            points, heights = _read_audit_file(route_path, self.mapid)
            return self.check_points(points, heights, both=both, **kw)
        except (OSError, TypeError, ValueError, IndexError, KeyError) as exc:
            return _reject(str(exc))


# ---------------------------------------------------------------------------
# NavMap adapter
# ---------------------------------------------------------------------------

def _menu_operation(func):
    """One cancellation observer across nested plan, ensure and build calls.

    Only latch markers from the watcher. Discard work at safe checkpoints,
    never inject a signal into a file commit or a native planning kernel.
    """
    @wraps(func)
    def guarded(self, *args, **kwargs):
        gate = getattr(self, "menu_stop", None)
        if gate is None:
            if cm._menu_order.get() is None:
                return func(self, *args, **kwargs)
            token = cm._menu_order.set(None)
            try:
                return func(self, *args, **kwargs)
            finally:
                cm._menu_order.reset(token)
        if cm._menu_order.get() is gate:
            cm._stop_point()
            answer = func(self, *args, **kwargs)
            cm._stop_point()
            return answer
        gate.check()
        done = threading.Event()

        def observe():
            while not done.wait(.04):
                if gate.requested():
                    return

        watcher = threading.Thread(target=observe, name="corridor-menu-stop", daemon=True)
        token = cm._menu_order.set(gate)
        try:
            watcher.start()
            try:
                result = func(self, *args, **kwargs)
            except cm._OrderCancelled:
                gate.check()
                raise
        finally:
            cm._menu_order.reset(token)
            done.set()
            if watcher.ident is not None:
                watcher.join(.15)
            if gate.requested():
                self.cmap = self._auditor = None
                self.m.built = self.m._built = False
                self.m._build_incomplete = True
                self.m.build_cache_autosave = False
        gate.check()
        return result
    return guarded


class CorridorNavEngine(object):
    """Backs a navmap.NavMap instance with CorridorMap (49k nodes / 217k edges)."""

    def __init__(self, m, log=None, cfg=None, walkgrid_path=None, stopped=None):
        self.m = m
        self.log = log
        self.cfg = cfg or {}
        spec = cm.map_spec(m.mapid)
        self._explicit_grid = walkgrid_path
        self.walkgrid_path = (walkgrid_path if walkgrid_path is not None else
                              default_walkgrid_path(m.mapid)) if spec.grid else None
        self._geometry_sig = None
        self._bound_map = int(m.mapid)
        self._auditor = None
        self.stopped = stopped
        self.cmap = None
        self._topo_sig = None
        self._hard_sig = None
        self._drop_sig = None
        self._walked_size = 0
        self._obs_sig = None
        self._loaded_from_cache = False
        self._build_count = 0
        self._reweight_count = 0
        self._tail_skip_count = 0
        self._last_rebuild_reason = ""

    def _say(self, msg):
        if self.log is not None:
            txt = "corridor_v1: %s" % msg
            try:
                if callable(self.log):
                    self.log(txt)
                elif hasattr(self.log, "write"):
                    self.log.write(txt + "\n")
            except Exception:
                pass

    def _current_geometry(self):
        if self._bound_map != int(self.m.mapid):
            raise ValueError("map_changed: rebind after a fresh HUD position")
        if self._explicit_grid is None:
            self.walkgrid_path = default_walkgrid_path(self._bound_map)
        return _geometry(self.m.mapid, self.walkgrid_path, self.m.sx, self.m.sy)

    def _cache_paths(self):
        cd = os.path.join(self.m.dir, "cache")
        return os.path.join(cd, CACHE_NPZ), os.path.join(cd, CACHE_META)

    def _try_load_cache(self, hard_sig, drop_sig, cur_walked_size, topo_sig):
        npz_p, meta_p = self._cache_paths()
        _cleanup_stale_cache_tmps(os.path.dirname(npz_p))
        if not (os.path.isfile(npz_p) and os.path.isfile(meta_p)):
            return None, None, False, "no_cache"
        try:
            with open(meta_p, "r", encoding="utf-8") as f:
                meta = json.load(f)
            if meta.get("version") != CACHE_VERSION:
                return None, None, False, "version_mismatch"
            if meta.get("mapid") != int(self.m.mapid):
                return None, None, False, "mapid_mismatch"
            if meta.get("geometry") != self._geometry_sig:
                return None, None, False, "geometry_mismatch"
            digest = meta.get("npz_sha256")
            if not digest or digest != _asset_hash(npz_p):
                return None, None, False, "npz_mismatch"
            if meta.get("code_md5") != _code_digest():
                return None, None, False, "code_changed"
            if meta.get("hard_sig") != hard_sig:
                ch = _diff_sig_names(meta.get("hard_sig"), hard_sig)
                return None, None, False, "hard_topo_changed:%s" % ",".join(ch)
            if meta.get("drop_sig") != drop_sig:
                return None, None, False, "real_drops_changed"
            cached_wsz = int(meta.get("walked_size", -1))
            if cached_wsz < 0 or cur_walked_size < cached_wsz:
                return None, None, False, "walked_shrunk"
            t0 = time.perf_counter()
            cm._stop_point()
            cmap = cm.CorridorMap.load_npz(npz_p, nav_dir=self.m.dir)
            cm._stop_point()
            if digest != _asset_hash(npz_p):
                return None, None, False, "npz_changed"
            if (cmap.mapid, cmap.sx, cmap.sy) != (self._bound_map, self.m.sx, self.m.sy):
                return None, None, False, "npz_map_mismatch"
            if not getattr(cmap, "_has_footprint_cells", False) or not getattr(cmap, "_has_seed_proof_meta", False):
                return None, None, False, "missing_meta_arrays"
            tail_folded = False
            if cur_walked_size > cached_wsz:
                ok_t, tail_pts, tail_vc, _ = _read_walked_tail(self.m.dir, cached_wsz, cmap.sx, cmap.sy)
                if not ok_t:
                    return None, None, False, "walked_tail_unreadable"
                if tail_pts:
                    need_topo, _, why_t = cmap.should_ingest_walk(tail_pts)
                    if need_topo:
                        return None, None, False, "walked_tail_%s(+%dB)" % (why_t, cur_walked_size - cached_wsz)
                    cmap.vcentre |= tail_vc
                    tail_folded = True
            # Populate lightweight observation metadata using exact serialized vcentre / seed_cells
            obs = cmap._load_observations()
            cm._stop_point()
            cmap._fall_hazard_cells = set(obs["fall_haz"])
            mm_kept = set(c for c in obs["mm_near"] if c not in cmap.vcentre)
            cmap.seed_suspect = set(c for c in mm_kept if c in cmap.seed_cells)
            water_weak = set(c for c in mm_kept if c not in cmap.seed_cells)
            shape_wat = set(c for c in obs["shape_wat"] if c not in (cmap.seed_cells | cmap.vcentre))
            cmap._nonshape_water_cells = obs["water_strong"] | water_weak
            cmap.water_cells = cmap._nonshape_water_cells | shape_wat
            cmap.hazard_cells = obs["shape_haz"] | obs["fall_haz"]
            # Always restore distance grid so cold-loaded maps preserve exact water distances & narrow flags
            cmap.ensure_water_grid()
            dt_load = time.perf_counter() - t0
            extra = " +tail(+%dB)" % (cur_walked_size - cached_wsz) if tail_folded else ""
            self._say("loaded %s in %.3f s (nodes=%d edges=%d%s)" % (
                CACHE_NPZ, dt_load, len(cmap.nx), len(cmap.nbr), extra
            ))
            self._bound_npz = digest
            return cmap, meta.get("obs_sig"), tail_folded, "ok"
        except Exception as e:
            self._say("cache load skipped (%s); rebuilding" % e)
            return None, None, False, "load_error:%s" % type(e).__name__

    def _write_cache_meta(self, meta_p):
        # A covered tail can refresh metadata long after the original load.
        # Never sign another writer's graph with this instance's observations.
        digest = getattr(self, "_bound_npz", None)
        if not digest or digest != _asset_hash(self._cache_paths()[0]):
            return False
        meta = {
            "version": CACHE_VERSION,
            "mapid": int(self.m.mapid),
            "geometry": self._geometry_sig,
            "npz_sha256": digest,
            "code_md5": _code_digest(),
            "topo_sig": self._topo_sig,
            "hard_sig": self._hard_sig,
            "drop_sig": self._drop_sig,
            "walked_size": int(self._walked_size),
            "obs_sig": self._obs_sig,
            "nodes": int(len(self.cmap.nx)),
            "edges": int(len(self.cmap.nbr)),
            "written": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        tmp_meta = meta_p + ".tmp.%d" % os.getpid()
        try:
            with open(tmp_meta, "w", encoding="utf-8", newline="\n") as f:
                json.dump(meta, f, indent=1, sort_keys=True)
                f.write("\n")
            os.replace(tmp_meta, meta_p)
            return True
        finally:
            if os.path.exists(tmp_meta):
                try:
                    os.remove(tmp_meta)
                except OSError:
                    pass

    def _save_cache(self):
        # The graph being published may replace a different map. Failed saves
        # must never authorize a subsequent metadata-only commit.
        self._bound_npz = None
        if self.cmap is None:
            return False
        npz_p, meta_p = self._cache_paths()
        tmp_npz = npz_p + ".tmp.%d.npz" % os.getpid()
        try:
            cache_dir = os.path.dirname(npz_p)
            os.makedirs(cache_dir, exist_ok=True)
            _cleanup_stale_cache_tmps(cache_dir)
            self.cmap.save_npz(tmp_npz)
            digest = _asset_hash(tmp_npz)
            os.replace(tmp_npz, npz_p)
            self._bound_npz = digest
            return self._write_cache_meta(meta_p)
        except OSError as e:
            self._say("cache save skipped: %s" % e)
            return False
        finally:
            if os.path.exists(tmp_npz):
                try:
                    os.remove(tmp_npz)
                except OSError:
                    pass

    def _reweight_view(self):
        # The on-disk weights and footprint now describe an older view.
        # A later covered tail must not certify that NPZ for newer inputs.
        # Only a fresh load or a complete publication may bind it again.
        self._bound_npz = None
        return self.cmap.reload_observations_and_reweight()

    def _read_closed_edges_yd(self):
        out = []
        for r in navmap.read_tsv(self.m.path("closed_edges.tsv")):
            vals = [cm._ffloat(r.get(k)) for k in ("x0", "y0", "x1", "y1")]
            if None in vals:
                continue
            ax, ay = self.m.to_yd(vals[0], vals[1])
            bx, by = self.m.to_yd(vals[2], vals[3])
            out.append((ax, ay, bx, by))
        return out

    def _sync_to_navmap(self):
        """Populate standard navmap.NavMap attributes from compact CorridorMap."""
        cm._stop_point()
        m = self.m
        c = self.cmap
        nn = len(c.nx)

        # Apply historical/live closed places and closed edges onto EF_CLOSED_BLOCKED
        m.closed = m._read_closed()
        c.apply_closed_overlays(m.closed, self._read_closed_edges_yd())

        m.gx = c.nx.tolist()
        m.gy = c.ny.tolist()
        m.gpoly = c.n_poly.tolist()
        m.garc = c.n_arc.tolist() if len(c.n_arc) == nn else [0.0] * nn
        m.gzone = [bool(z) for z in c.n_zone]
        m.gcov = [bool(f & cm.NF_VERIFIED) for f in c.n_flags]
        m.gkind = [navmap.VERIFIED if (f & cm.NF_VERIFIED) else navmap.SEED for f in c.n_flags]
        m.galive = [not bool(f & cm.NF_OBS_BLOCKED) for f in c.n_flags]
        m.gind = [None if int(v) == -1 else bool(v) for v in c.n_ind]
        m.gbridge = [bool(f & cm.NF_BRIDGE) for f in c.n_flags]
        m.gclr = [float(v) if v >= 0.0 else 1.5 for v in c.clr_min] if len(c.clr_min) == nn else [1.5] * nn
        m.gwside = [99.0] * nn
        m.gstep = [0] * nn
        m.gspd = [7.0] * nn
        m.gappr = [False] * nn
        gh_live = {}
        for cell, nids in c._cell_nodes.items():
            live_nids = [nid for nid in nids if (c.n_flags[nid] & cm.NF_OBS_BLOCKED) == 0]
            if live_nids:
                gh_live[cell] = live_nids
        m.ghash = gh_live
        m.gjoins = [{"a": int(a), "b": int(b)} for a, b in (getattr(c, "joins_pairs", None) or ())]
        m.gportals = [dict(pr) for pr in (getattr(c, "portals_meta", None) or ())]
        m.gportal_edge = dict(((pr["tail"], pr["head"]), pr) for pr in m.gportals)

        # Zero-bloat lazy CSR views (uses ~2.6 MB instead of 22 GiB!)
        m.gadj = LazyCSRAdjView(c.indptr, c.nbr, c.weight, c.edge_flags, cm.EF_ANY_BLOCKED)
        m.gadj_all = LazyCSRAdjView(c.indptr, c.nbr, c.weight)
        m.gekind = LazyKindView(c.indptr, c.nbr, c.edge_kind)
        m.gfailed = set()
        m.gfail_cause = {}

        # Sync shapes, avoid index, water, suspect, cls
        m.shapes = m.read_nogo()
        m.seed_suspect = set(c.seed_suspect)
        m.avoid_cells = set(c.avoid_cells)
        m._avoid_index()
        m.mm_far = set()
        m.void = set()
        m.contacts = list(c.contacts)
        m.water_src = dict((cell, "corridor_water") for cell in c.water_cells)

        cls_map = {}
        for cell in c.seed_cells:
            cls_map[cell] = navmap.SEED
        for cell in c.vcentre:
            cls_map[cell] = navmap.VERIFIED
        for cell in c.water_cells:
            cls_map[cell] = navmap.WATER
        for cell in c.hazard_cells:
            cls_map[cell] = navmap.HAZARD
        m.cls = cls_map
        m.known = set(c.seed_cells) | set(c.vcentre)
        m.cover = {}
        m.kclear = {}
        m.open = {}
        m.open_seen = set()
        m.noexplore = set()
        m.nostep_cells = m.nogo_cells(m.shapes, cat="nostep") | m.nogo_cells(m.shapes, cat="levels")
        m.against_unproven_edges = {}

        # Restore seed_poly_src, seed_polys, and _node_cache["seed"] so navmap.seed_line_src()
        # and navmap._proof_stretch() (single-pass & multi-pass window-time proof) work natively.
        seed_srcs = list(getattr(c, "seed_poly_srcs", None) or ())
        m.seed_poly_src = seed_srcs
        sp_starts = getattr(c, "seed_pt_starts", None)
        sp_x = getattr(c, "seed_pt_x", None)
        sp_y = getattr(c, "seed_pt_y", None)
        sp_t = getattr(c, "seed_pt_t", None)
        seed_polys = []
        if (
            sp_starts is not None
            and len(sp_starts) > 1
            and sp_x is not None
            and sp_y is not None
            and sp_t is not None
        ):
            for k in range(len(sp_starts) - 1):
                s0 = int(sp_starts[k])
                s1 = int(sp_starts[k + 1])
                seed_polys.append([
                    (float(sp_x[j]), float(sp_y[j]), False, float(sp_t[j]))
                    for j in range(s0, s1)
                ])
        m.seed_polys = seed_polys
        m.__dict__["_node_cache"] = {
            "seed_obj": seed_polys,
            "seed": [[True] for _ in range(len(seed_srcs))],
            "exec_obj": None,
            "exec": [],
        }
        m.__dict__.pop("_trust_cache", None)
        m.known_stalls = list(c.known_stalls)
        m.wdist = {}
        m.odist = {}

        # Load jump list in exact navmap format (with wx, wy and 0.7 yd dedup)
        jumps = []
        for r in navmap.read_tsv(m.path("jumps.tsv")):
            x, y, h = cm._ffloat(r.get("x")), cm._ffloat(r.get("y")), cm._ffloat(r.get("heading"))
            if None in (x, y, h):
                continue
            wx, wy = m.to_yd(x, y)
            st_val = (r.get("state") or "untested").strip() or "untested"
            src_val = r.get("src", "")
            same = [jp for jp in jumps if math.hypot(jp["wx"] - wx, jp["wy"] - wy) <= 0.7]
            if same:
                same[0].update({"state": st_val, "src": src_val})
            else:
                jumps.append({
                    "x": x, "y": y, "wx": wx, "wy": wy, "h": float(h),
                    "state": st_val, "src": src_val,
                })
        m.jumps = jumps
        m.jumps_retracted = 0
        self._sync_steps()
        m.built = True
        m.built_once = True
        m._built = True
        m._built_here = True
        m._build_incomplete = False
        m.__dict__["_corridor_engine"] = self

    def _sync_steps(self):
        m = self.m
        # Keep every geometric warning for route checks. Only real steps can
        # justify a longer fall timer or let the learner ignore a new event.
        sd_list = []
        sd_air = {}
        records, durations = [], {}
        hops = cm._level_hops(m.path("stepdown_hops.tsv"))
        for r in navmap.read_tsv(m.path("stepdown.tsv")):
            x0, y0 = cm._ffloat(r.get("x0")), cm._ffloat(r.get("y0"))
            x1, y1 = cm._ffloat(r.get("x1")), cm._ffloat(r.get("y1"))
            hd = cm._ffloat(r.get("heading"), 0.0)
            ms = cm._ffloat(r.get("longest_ms")) or cm._ffloat(r.get("ms"), 0.0)
            if None in (x0, y0, x1, y1):
                continue
            ax, ay = m.to_yd(x0, y0)
            bx, by = m.to_yd(x1, y1)
            kd = (r.get("kind") or ("drop" if ms >= cm.DROP_MS else "step")).strip() or "step"
            # NavMap stores yard-space endpoints for segment tests, but its
            # midpoint lookups and airtime keys require the original map units.
            kv = (x0, y0, x1, y1)
            sd_list.append(((ax, ay), (bx, by), float(hd), kv, kd))
            if ms > sd_air.get(kv, 0.0):
                sd_air[kv] = float(ms)
            if kd not in ("step", "drop", "stairs") or (hops and cm._hop_key(r) in hops):
                continue
            # Map coordinates for logs, yards for geometry. Keep a jump,
            # different heading or different kind from lending its duration.
            key = (x0, y0, x1, y1, hd, kd)
            records.append(((ax, ay), (bx, by), float(hd), key, kd))
            durations[key] = max(durations.get(key, 0.0), float(ms))
        self.stepdown_evidence = records, durations
        m.stepdowns = sd_list
        m.stepdown_air = sd_air

    @_menu_operation
    def build(self, quiet=True, full=False):
        """Build or fast-reweight CorridorMap. Never invokes legacy 33 GiB NavMap._build."""
        t0 = time.perf_counter()
        geometry = self._current_geometry()
        if geometry != self._geometry_sig:
            self.cmap = self._auditor = None
            self.m.built = False
            self._geometry_sig = geometry
        topo_sig = _file_sig(self.m.dir, TOPOLOGY_INPUTS)
        hard_sig = _file_sig(self.m.dir, HARD_TOPO_INPUTS)
        drop_sig = _stepdown_drop_sig(self.m.dir)
        cur_wsz = _walked_size(self.m.dir)
        obs_sig = _file_sig(self.m.dir, OBS_INPUTS)

        # Fast path 1: already loaded in memory with compatible hard topology + drop digest
        cm._stop_point()
        rebuild_reason = "full_requested" if full else ""
        if not full and self.cmap is not None:
            if self._hard_sig == hard_sig and self._drop_sig == drop_sig:
                if cur_wsz == self._walked_size:
                    if self._obs_sig != obs_sig:
                        dt_rw = self._reweight_view()
                        self._obs_sig = obs_sig
                        self._topo_sig = topo_sig
                        self._reweight_count += 1
                        self._sync_to_navmap()
                        self._say("reweighted observations in %.1f ms (no topology rebuild)" % (dt_rw * 1000.0))
                        info = {
                            "engine": ENGINE_CORRIDOR,
                            "graph_build": "reweight_only",
                            "reweight_ms": round(dt_rw * 1000.0, 2),
                            "nodes": len(self.cmap.nx),
                            "edges": len(self.cmap.nbr),
                        }
                        self.m.build_info = info
                        return info
                    if self._topo_sig != topo_sig:
                        # Short steps change evidence even on a graph hit.
                        self._sync_steps()
                    self._topo_sig = topo_sig
                    self.m.built = True
                    info = {
                        "engine": ENGINE_CORRIDOR,
                        "graph_build": "unchanged",
                        "nodes": len(self.cmap.nx),
                        "edges": len(self.cmap.nbr),
                    }
                    self.m.build_info = info
                    return info
                elif cur_wsz > self._walked_size:
                    # Append-only growth of walked.tsv: fast tail-delta coverage check (< 1 ms)
                    delta_b = cur_wsz - self._walked_size
                    ok_t, tail_pts, tail_vc, _ = _read_walked_tail(
                        self.m.dir, self._walked_size, self.cmap.sx, self.cmap.sy
                    )
                    if ok_t:
                        need_topo = False
                        gate_why = "empty_tail"
                        if tail_pts:
                            need_topo, _, gate_why = self.cmap.should_ingest_walk(tail_pts)
                        if not need_topo:
                            added_vc = tail_vc - self.cmap.vcentre
                            self.cmap.vcentre |= tail_vc
                            self._walked_size = cur_wsz
                            self._topo_sig = topo_sig
                            self._tail_skip_count += 1
                            dt_rw = 0.0
                            if self._obs_sig != obs_sig or added_vc:
                                dt_rw = self._reweight_view()
                                self._reweight_count += 1
                            self._obs_sig = obs_sig
                            self._sync_to_navmap()
                            cm._stop_point()
                            if not added_vc:
                                _, meta_p = self._cache_paths()
                                if os.path.isfile(meta_p):
                                    try:
                                        self._write_cache_meta(meta_p)
                                    except OSError:
                                        pass
                            self._say(
                                "skipped topology rebuild (walked_tail +%dB covered, added_vc=%d, reweight=%.1f ms)"
                                % (delta_b, len(added_vc), dt_rw * 1000.0)
                            )
                            info = {
                                "engine": ENGINE_CORRIDOR,
                                "graph_build": "tail_covered_skip",
                                "reweight_ms": round(dt_rw * 1000.0, 2),
                                "nodes": len(self.cmap.nx),
                                "edges": len(self.cmap.nbr),
                            }
                            self.m.build_info = info
                            return info
                        rebuild_reason = "walked_tail_%s(+%dB)" % (gate_why, delta_b)
                    else:
                        rebuild_reason = "walked_tail_unreadable"
                else:
                    rebuild_reason = "walked_shrunk"
            else:
                ch = _diff_sig_names(self._hard_sig, hard_sig)
                if self._drop_sig != drop_sig:
                    ch.append("stepdown.tsv(drops)")
                rebuild_reason = "topo_changed:%s" % ",".join(ch or ["unknown"])

        # Fast path 2: cold load compact .npz cache (~40 ms) + optional tail-delta & ~20 ms reweight
        if not full:
            cached, cached_obs_sig, tail_folded, cache_why = self._try_load_cache(
                hard_sig, drop_sig, cur_wsz, topo_sig
            )
            cm._stop_point()
            if cached is not None:
                self.cmap = cached
                self._topo_sig = topo_sig
                self._hard_sig = hard_sig
                self._drop_sig = drop_sig
                self._walked_size = cur_wsz
                self._loaded_from_cache = True
                dt_rw = 0.0
                if cached_obs_sig != obs_sig or tail_folded:
                    dt_rw = self._reweight_view()
                    self._reweight_count += 1
                self._obs_sig = obs_sig
                self._sync_to_navmap()
                info = {
                    "engine": ENGINE_CORRIDOR,
                    "graph_build": "cache_load",
                    "cache_loaded": True,
                    "reweight_ms": round(dt_rw * 1000.0, 2),
                    "build_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                    "nodes": len(self.cmap.nx),
                    "edges": len(self.cmap.nbr),
                }
                self.m.build_info = info
                return info
            if not rebuild_reason:
                rebuild_reason = cache_why

        # Full corridor build (~5.6 s): release old skeleton first so old & new never coexist in RAM!
        if self.cmap is not None:
            self.cmap = None
            gc.collect()
        self._last_rebuild_reason = rebuild_reason or "initial_build"
        cm._stop_point()
        cmap = cm.CorridorMap(self.m.mapid, nav_dir=self.m.dir, sx=self.m.sx, sy=self.m.sy)
        if not full:
            cmap._sample_token = _code_digest()
        st = cmap.build(walkgrid_path=self.walkgrid_path, quiet=quiet)
        cm._stop_point()
        if self._current_geometry() != self._geometry_sig:
            raise ValueError("geometry changed during build")
        cm._stop_point()
        self.cmap = cmap
        self._topo_sig = topo_sig
        self._hard_sig = hard_sig
        self._drop_sig = drop_sig
        self._walked_size = cur_wsz
        self._obs_sig = obs_sig
        self._build_count += 1
        self._loaded_from_cache = False
        self._sync_to_navmap()
        cm._stop_point()
        self._save_cache()
        cm._stop_point()
        self._say("built corridor skeleton in %.3f s (nodes=%d edges=%d reason=%s)" % (
            st.get("t_total_s", 0.0), len(cmap.nx), len(cmap.nbr), self._last_rebuild_reason
        ))
        info = dict(st)
        info["engine"] = ENGINE_CORRIDOR
        info["graph_build"] = "corridor_full"
        info["rebuild_reason"] = self._last_rebuild_reason
        info["cache_loaded"] = False
        info["build_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
        self.m.build_info = info
        return info

    @_menu_operation
    def ensure(self):
        if not self.m.built or self.cmap is None or self._current_geometry() != self._geometry_sig:
            self.build(quiet=True)
        return self.m

    @_menu_operation
    def refresh_late(self, closed=False, graph=False):
        """Apply late observation / closed-place / closed-edge updates without rebuilding topology.

        Matches navmap.NavMap.refresh_late(closed=False, graph=False) return contract (bool).
        """
        if not self.m.built or self.cmap is None or self._current_geometry() != self._geometry_sig:
            return False
        topo_sig = _file_sig(self.m.dir, TOPOLOGY_INPUTS)
        obs_sig = _file_sig(self.m.dir, OBS_INPUTS)
        if self._topo_sig != topo_sig:
            return False
        if closed or graph:
            if self._obs_sig != obs_sig:
                dt_rw = self._reweight_view()
                self._obs_sig = obs_sig
                self._reweight_count += 1
                self._say("reweighted observations in %.1f ms (refresh_late)" % (dt_rw * 1000.0))
            self._sync_to_navmap()
            self.m.refreshes = getattr(self.m, "refreshes", 0) + 1
            return True
        if self._obs_sig != obs_sig:
            dt_rw = self._reweight_view()
            self._obs_sig = obs_sig
            self._reweight_count += 1
            self._sync_to_navmap()
            self._say("reweighted observations in %.1f ms (no topology rebuild)" % (dt_rw * 1000.0))
            self.m.refreshes = getattr(self.m, "refreshes", 0) + 1
        return True

    def save_build_cache_quietly(self):
        gate = getattr(self, "menu_stop", None)
        if gate is not None and gate.requested():
            return
        if (not getattr(self.m, "build_cache_autosave", False) or not self.m.built
                or self.m.build_postponed() or getattr(self.m, "_build_incomplete", False)):
            return
        self._save_cache()

    def _levels_shape_at(self, mx, my):
        """Return matching levels shape dict at (mx, my) map percent from cmap or m.shapes, else None."""
        wx, wy = self.cmap.to_yd(mx, my)
        for sh in (getattr(self.cmap, "shapes", None) or ()):
            if sh.get("cat") == "levels" and cm.shape_contains_yd(sh, wx, wy):
                return sh
        sh_m = self.m.in_levels(mx, my)
        if sh_m is not None:
            return sh_m
        return None

    def resolve_levels_start(self, start_xy, start_snap=3.0, indoors=None):
        """A01 fix: if start lies in a levels zone (e.g. Mage District 50.3060,88.4448)
        and 3D walkgrid confirms a unique outdoor floor, allow wider outdoor snap."""
        if self.cmap is None:
            self.ensure()
        if self._levels_shape_at(start_xy[0], start_xy[1]) is None:
            return float(start_snap), indoors, False
        q3 = query_3d_point(
            start_xy[0], start_xy[1], indoors=indoors,
            walkgrid_path=self.walkgrid_path, mapid=self.m.mapid,
        )
        if q3.get("ok") and q3.get("single_outdoor"):
            return max(float(start_snap), 4.5), 0, True
        return float(start_snap), indoors, False

    @_menu_operation
    def plan(
        self,
        start,
        goal,
        explore=False,
        verified_only=False,
        goal_snap=3.0,
        start_snap=3.0,
        max_nodes=600000,
        final_walk=False,
        only_poly=None,
        only_nodes=None,
        allow_avoid=False,
        cont=None,
        indoors=None,
        reach_only=False,
        start_indoors=None,
        goal_indoors=None,
        **kw
    ):
        """CorridorMap-backed replacement for NavMap.plan returning navmap.Plan."""
        t0 = time.perf_counter()
        P = navmap.Plan()
        P.explore = bool(explore)
        P.portals = []
        P.checked_3d = False
        for key in ("map_id", "start_mapid", "goal_mapid", "start_map_id", "goal_map_id", "hud_mapid"):
            value = kw.get(key)
            if value is not None and str(value) != str(self._bound_map):
                P.ok, P.reason = False, "map_changed"
                return P
        if int(self.m.mapid) != self._bound_map:
            P.ok, P.reason = False, "map_changed"
            return P
        if self._bound_map == 1455 and not self._current_geometry()["grid_sha256"]:
            P.ok, P.reason = False, "no_walkgrid"
            return P
        self.ensure()
        if self._bound_map == 1429:
            P.notes.append("no_walkgrid: 1429 walking evidence only, no 3D check")

        # Preserve explicit False for indoors!
        eff_indoors = indoors if indoors is not None else start_indoors
        allow_av = bool(allow_avoid or kw.get("allow_avoid_shapes"))
        if not allow_av and self.m.in_avoid(start[0], start[1]) is not None:
            P.ok = False
            P.reason = "start inside an avoid area (leave it first)"
            P.ms = int(round((time.perf_counter() - t0) * 1000.0))
            return P

        sx_yd, sy_yd = self.cmap.to_yd(start[0], start[1])
        gx_yd, gy_yd = self.cmap.to_yd(goal[0], goal[1])
        zstart = self._levels_shape_at(start[0], start[1])
        zgoal = self._levels_shape_at(goal[0], goal[1])
        eff_start_snap = float(start_snap)
        eff_start_ind = None if eff_indoors is None else int(bool(eff_indoors))
        a01_applied = False
        forced_starts = None
        forced_goals = None
        notes_extra = []

        if zstart is not None:
            # First run exact navmap multi-floor continuity / stretch / INDOORS disambiguation
            sel, lwhy = self.m.level_start(sx_yd, sy_yd, cont=cont, indoors=eff_indoors)
            # Without continuity/portal proof, reject a single stretch whose recorded INDOORS
            # state explicitly contradicts the live HUD INDOORS bit.
            if sel is not None and eff_indoors is not None and not str(lwhy).startswith("continuity"):
                want_ind = int(bool(eff_indoors))
                sel_match = [
                    (d, i) for d, i in sel
                    if self.cmap.n_ind[i] == -1 or int(self.cmap.n_ind[i]) == want_ind
                ]
                if not sel_match:
                    sel = None
                    lwhy = "nearest stretch contradicts INDOORS=%d" % want_ind
                else:
                    sel = sel_match

            if cont is None and eff_indoors is False:
                # A01: query 3D walkgrid when HUD confirms outdoors in a levels zone
                a01_snap, a01_ind, a01_applied = self.resolve_levels_start(
                    start, start_snap=start_snap, indoors=eff_indoors
                )
                if a01_applied:
                    eff_start_snap = a01_snap
                    eff_start_ind = a01_ind
                    if sel is None:
                        # Allow wider outdoor snap ONLY on non-indoor nodes with clean start connector
                        out_cands = [
                            (d, nid)
                            for d, nid in self.cmap.snap_nodes(
                                start[0], start[1], max_yd=eff_start_snap,
                                indoors=0, allow_avoid=allow_av, strict_indoors=True,
                            )
                            if self.cmap.n_ind[nid] != 1
                            and self.m.gadj[nid]
                            and self.cmap.connector_ok_yd(
                                sx_yd, sy_yd, float(self.cmap.nx[nid]), float(self.cmap.ny[nid]),
                                nid=nid, allow_avoid=allow_av,
                            )
                        ]
                        if out_cands:
                            d0_out = out_cands[0][0]
                            forced_starts = [(d, nid) for d, nid in out_cands if d <= d0_out + 0.3][:16]

            if sel is not None:
                sel_orig = list(sel)
                if not allow_av:
                    sel = [(d, i) for d, i in sel if i not in self.m.avoid_nodes]
                if only_poly is not None:
                    sel = [(d, i) for d, i in sel if int(self.cmap.n_poly[i]) == int(only_poly)]
                if only_nodes is not None:
                    sel = [(d, i) for d, i in sel if i in only_nodes]
                sel = [
                    (d, i) for d, i in sel
                    if (self.cmap.n_flags[i] & cm.NF_OBS_BLOCKED) == 0
                ]
                if sel:
                    sel.sort(key=lambda q: q[0])
                    d0_s = sel[0][0]
                    sel_conn = [
                        (d, i) for d, i in sel
                        if d <= d0_s + 0.3
                        and self.cmap.connector_ok_yd(
                            sx_yd, sy_yd, float(self.cmap.nx[i]), float(self.cmap.ny[i]),
                            nid=i, allow_avoid=allow_av,
                        )
                    ]
                    if sel_conn:
                        forced_starts = sel_conn
                        notes_extra.append("levels zone: start node from %s" % lwhy)
                    else:
                        P.ok = False
                        P.reason = "start not within %.1f yd of allowed ground" % eff_start_snap
                        P.ms = int(round((time.perf_counter() - t0) * 1000.0))
                        return P
                elif sel_orig:
                    P.ok = False
                    P.reason = "start not within %.1f yd of allowed ground" % eff_start_snap
                    P.ms = int(round((time.perf_counter() - t0) * 1000.0))
                    return P

            if forced_starts is None:
                zname = (zstart.get("reason") or "levels zone")[:60]
                P.ok = False
                P.level_unknown = True
                P.reason = (
                    "level_unknown: the character is inside the multi-floor place '%s' "
                    "and the floor it is on cannot be told (%s)" % (zname, lwhy)
                )
                P.ms = int(round((time.perf_counter() - t0) * 1000.0))
                return P

        if zgoal is not None:
            # Exact navmap B.4 / round 46 multi-floor goal disambiguation (1.5 yd cap + proof lines)
            proof_ = (
                self.m.level_proof_lines(goal[0], goal[1])
                if getattr(self.m, "level_goal_proof_line", True)
                else None
            )
            gsel, gwhy = self.m.level_goal(
                gx_yd, gy_yd, min(float(goal_snap), navmap.LEVEL_GOAL_YD), proof=proof_
            )
            if gsel is None:
                zname_g = (zgoal.get("reason") or "levels zone")[:60]
                P.ok = False
                P.level_unknown = True
                P.reason = (
                    "level_unknown_goal: the goal lies inside the multi-floor place '%s' and %s"
                    % (zname_g, gwhy)
                )
                P.ms = int(round((time.perf_counter() - t0) * 1000.0))
                return P
            if only_poly is not None:
                gsel = [(d, i) for d, i in gsel if int(self.cmap.n_poly[i]) == int(only_poly)]
            if only_nodes is not None:
                gsel = [(d, i) for d, i in gsel if i in only_nodes]
            if verified_only:
                gsel = [(d, i) for d, i in gsel if (self.cmap.n_flags[i] & cm.NF_VERIFIED) != 0]
            gsel = [
                (d, i) for d, i in gsel
                if (self.cmap.n_flags[i] & cm.NF_OBS_BLOCKED) == 0
            ]
            gsel_all = list(gsel)
            if not allow_av:
                gsel = [(d, i) for d, i in gsel if i not in self.m.avoid_nodes]
            if not gsel:
                P.ok = False
                if gsel_all and not allow_av:
                    P.reason = "goal inside an avoid area (avoid_area)"
                else:
                    P.reason = "goal not within %.1f yd of allowed ground" % float(goal_snap)
                P.ms = int(round((time.perf_counter() - t0) * 1000.0))
                return P
            forced_goals = list(gsel)
            if "proof line" in gwhy:
                notes_extra.append("levels zone: goal %s" % gwhy)

        cm._stop_point()
        res = self.cmap.plan(
            start,
            goal,
            start_snap=eff_start_snap,
            goal_snap=float(goal_snap),
            allow_avoid=allow_av,
            verified_only=bool(verified_only),
            start_indoors=eff_start_ind,
            goal_indoors=(None if goal_indoors is None else int(bool(goal_indoors))),
            forced_start_nodes=forced_starts,
            forced_goal_nodes=forced_goals,
            only_poly=only_poly,
            only_nodes=only_nodes,
        )
        cm._stop_point()
        P.nodes = int(res.get("expanded", 0))
        P.ms = int(round((time.perf_counter() - t0) * 1000.0))
        if not res.get("ok"):
            P.ok = False
            reason = res.get("reason", "noroute")
            if reason == "noroute":
                P.reason = "no path (search exhausted)"
            elif reason == "no_goal_node":
                P.reason = "goal not within %.1f yd of allowed ground" % float(goal_snap)
            elif reason == "no_start_node":
                P.reason = "start not within %.1f yd of allowed ground" % eff_start_snap
            else:
                P.reason = reason
            return P

        wpts, meta = translate_corridor_path(
            self.cmap,
            res["nodes"],
            start,
            goal,
            final_walk=bool(final_walk),
            rule1_run_all=bool(self.cfg.get("rule1_run_all", True)),
            stop_turn_deg=float(getattr(self.m, "stop_turn_deg", 35.0)),
            jumps=getattr(self.m, "jumps", None),
            closed_places=getattr(self.m, "closed", None),
            portal_edge_map=getattr(self.m, "gportal_edge", None),
        )
        if self.cfg.get("corridor_smooth", True) and len(wpts) >= 3:
            wpts, sm_info = cs.smooth_corridor_waypoints(
                wpts,
                self.cmap,
                closed_places=getattr(self.m, "closed", None),
                allow_avoid=allow_av,
                enable_fillet=bool(self.cfg.get("corridor_smooth_fillet", True)),
                relax_open_narrow=bool(self.cfg.get("corridor_smooth_relax_narrow", True)),
            )
            if sm_info.get("changed"):
                # Recompute exact length & verified/seed/unknown shares from smoothed seg dicts
                sm_tot = 0.0
                sm_ver = 0.0
                sm_seed = 0.0
                sm_unk = 0.0
                for q in wpts[1:]:
                    sg = q.get("seg")
                    if sg:
                        sm_tot += float(sg.get("len", 0.0))
                        sm_ver += float(sg.get("ver", 0.0))
                        sm_seed += float(sg.get("seed", 0.0))
                        sm_unk += float(sg.get("unk", 0.0))
                if sm_tot > 1e-6:
                    meta["length"] = sm_tot
                    meta["verified_share"] = sm_ver / sm_tot
                    meta["seed_share"] = sm_seed / sm_tot
                    meta["unknown_share"] = sm_unk / sm_tot
                notes_extra.append(
                    "corridor_smooth: pts %d->%d r2 %d->%d r3 %d->%d fillets=%d"
                    % (
                        sm_info.get("pts_before", 0),
                        sm_info.get("pts_after", 0),
                        sm_info.get("r2_before", 0),
                        sm_info.get("r2_after", 0),
                        sm_info.get("r3_before", 0),
                        sm_info.get("r3_after", 0),
                        sm_info.get("fillets", 0),
                    )
                )
        if meta["jumps_planned"] > 1:
            removed = _drop_repeat_jump_flags(self.cmap, wpts, meta["jump_sources"])
            if removed:
                meta["jumps_planned"] -= removed
                notes_extra.append("corridor: removed %d duplicate jump trigger(s)" % removed)
        if self._bound_map == 1455:
            # Audit the actual, post-fillet chords. Never bridge a loading screen.
            if meta.get("portals") or any(p.get("portal") for p in wpts):
                P.ok, P.reason = False, "map_transition_requires_hud"
                return P
            if self._auditor is None:
                self._auditor = PlangateAuditor(mapid=1455, walkgrid_path=self.walkgrid_path)
            pts = [(p["x"], p["y"]) for p in wpts]
            zs = [p.get("z") for p in wpts]
            anchor = kw.get("start_z", kw.get("anchor_z"))
            if pts and pts[0] != tuple(start[:2]):
                pts.insert(0, tuple(start[:2]))
                zs.insert(0, anchor)
            if zs and kw.get("goal_z") is not None:
                zs[-1] = kw["goal_z"]
            audit = self._auditor.check_points(pts, zs, start_z=anchor,
                                                closed=getattr(self.m, "closed", ()),
                                                scale=(self.m.sx, self.m.sy))
            if not audit["ok"]:
                P.ok, P.reason = False, "plan_gate_" + audit["why"]
                return P
            for pt, z in zip(wpts, audit["heights"][-len(wpts):]):
                pt["z"] = round(z, 3)
            P.checked_3d = True
            P.notes.append("1455 continuous floor, closures and liquid gate passed")
        P.ok = True
        P.reason = "ok"
        P.points = wpts
        P.length = meta["length"]
        P.share = {
            "VERIFIED": meta["verified_share"],
            "SEED": meta["seed_share"],
            "UNKNOWN": meta["unknown_share"],
        }
        P.min_clear = meta["min_clear"]
        P.min_water = meta["min_water"]
        P.start_snap = self.m.yd_dist(start[0], start[1], wpts[0]["x"], wpts[0]["y"]) if wpts else 0.0
        P.goal_snap = self.m.yd_dist(goal[0], goal[1], wpts[-1]["x"], wpts[-1]["y"]) if wpts else 0.0
        P.jumps_planned = meta["jumps_planned"]
        P.reverse_unverified = meta["reverse_unverified"]
        P.against_unproven = 0
        P.relieved = 0
        P.portals = list(meta.get("portals") or [])
        P.side = {
            "side_min": meta["min_clear"],
            "yd_clear_lt1": meta["yd_clear_lt1"],
            "yd_near_water": meta["yd_near_water"],
        }
        P.notes.extend(notes_extra)
        for pr_ in P.portals:
            P.notes.append("portal %.4f,%.4f -> %.4f,%.4f (%s)" % (
                pr_["x0"], pr_["y0"], pr_["x1"], pr_["y1"], pr_.get("src", "")
            ))
        if a01_applied:
            P.notes.append("a01_3d_single_outdoor_snap")
        P.ms = int(round((time.perf_counter() - t0) * 1000.0))
        return P

    @_menu_operation
    def plan_approach(self, start, spot, length=20.0, **kw):
        """Plan to a proven standing spot with final_walk=True."""
        kw.setdefault("final_walk", True)
        P = self.plan(start, spot, **kw)
        P.approach = "corridor_direct" if P.ok else "none"
        return P

    @_menu_operation
    def plan_leave_avoid(self, start, start_snap=3.0):
        """Plan shortest known graph exit out of an avoid area (sets P.exit matching navmap.py)."""
        self.ensure()
        m = self.m
        sx, sy = m.to_yd(start[0], start[1])
        near = m.nodes_near(sx, sy, start_snap)
        P = navmap.Plan()
        if not near:
            P.reason = "start not within %.1f yd of known ground" % start_snap
            return P
        import heapq as _hq
        dist = {}
        heap = []
        d0 = near[0][0]
        for d, i in near:
            if d <= d0 + 0.3:
                dist[i] = d
                _hq.heappush(heap, (d, i))
        exit_node = None
        fallback_node = None
        while heap:
            d, k = _hq.heappop(heap)
            if d > dist.get(k, 1e18):
                continue
            if m.gadj[k]:
                px, py = m.to_pct(m.gx[k], m.gy[k])
                if m.in_avoid(px, py, margin=1.0) is None:
                    exit_node = k
                    break
                if fallback_node is None and m.in_avoid(px, py, margin=0.0) is None:
                    fallback_node = k
            for (j, _w) in m.gadj[k]:
                nd = d + math.hypot(m.gx[j] - m.gx[k], m.gy[j] - m.gy[k])
                if nd < dist.get(j, 1e18):
                    dist[j] = nd
                    _hq.heappush(heap, (nd, j))
        if exit_node is None:
            exit_node = fallback_node
        if exit_node is None:
            P.reason = "no known way out of the avoid area"
            return P
        goal = m.to_pct(m.gx[exit_node], m.gy[exit_node])
        P = self.plan(start, goal, goal_snap=0.6, start_snap=start_snap, final_walk=False, allow_avoid=True)
        if P.ok:
            for q in P.points:
                q["mode"] = "run"
            P.notes.append("leaves the avoid area by the shortest known way (%.1f yd along the graph)" % dist[exit_node])
            P.exit = goal
        return P

    @_menu_operation
    def check_walk_ingest(
        self,
        samples_map_xy,
        has_new_contact=False,
        has_new_stall=False,
        has_new_water=False,
        has_new_drop=False,
    ):
        """Walk ingest gate: skip appending clean repeat walks to walked.tsv."""
        self.ensure()
        return self.cmap.should_ingest_walk(
            samples_map_xy,
            has_new_contact=has_new_contact,
            has_new_stall=has_new_stall,
            has_new_water=has_new_water,
            has_new_drop=has_new_drop,
        )


def try_skip_corridor_ingest(
    drv,
    res,
    run_id,
    mode,
    forced,
    zone_leg,
    ov_free,
    combat_stall,
    stepdown_max_ms,
    minimap_ok,
    leg=None,
):
    """CorridorMap walk-ingest gate: skip redundant walked.tsv appends on clean repeat walks.

    Reuses walk_dedup's safety checks (combat/stall/contact/water/stepdown) and additionally
    verifies spatial coverage against the CorridorMap skeleton so clean repeat walks never
    inflate walked.tsv or trigger topology rebuilds. Fails open to full ingest on any doubt.
    """
    m = getattr(drv, "m", None)
    eng = getattr(m, "corridor_engine", None) if m is not None else None
    if eng is None:
        return False, None, "no corridor engine"
    gate = getattr(eng, "menu_stop", None)
    if gate is not None:
        gate.check()
    import walk_dedup

    class _MapProxy(object):
        def __init__(self, inner_m):
            self._inner_m = inner_m
            self.built = True

        def build_held(self):
            return False

        def __getattr__(self, name):
            return getattr(self._inner_m, name)

    class _CfgProxy(object):
        def __init__(self, inner, cfg_override, map_override):
            self._inner = inner
            self.cfg = cfg_override
            self.m = map_override

        def __getattr__(self, name):
            return getattr(self._inner, name)

    cfg_over = dict(drv.cfg or {})
    cfg_over["skip_redundant_walk_ingest"] = True
    # Allow skipping redundant micro-legs (e.g. 0.3 yd stand steps) even while a
    # visit_talk / lazy hold is active, provided CorridorMap skeleton is loaded and
    # every walk_dedup safety check + corridor coverage gate passes.
    map_over = _MapProxy(m) if eng.cmap is not None else m
    proxy = _CfgProxy(drv, cfg_over, map_over)
    skipped, info, detail = walk_dedup.try_skip_redundant_ingest(
        proxy, res, run_id, mode, forced, zone_leg, ov_free,
        combat_stall, stepdown_max_ms, minimap_ok, leg=leg,
    )
    if gate is not None:
        gate.check()
    if not skipped:
        return False, None, detail
    csv_path = (res or {}).get("csv")
    if csv_path:
        try:
            rows = navmap.read_exec_csv(csv_path)
            pts = [
                (r["x"], r["y"])
                for r in rows
                if r["flags1"] is not None
                and (r["flags1"] & (1 << navmap.F1_POS_VALID))
                and not (r["flags1"] & navmap.F1_DIRTY)
            ]
            need_topo, _need_reweight, gate_why = eng.check_walk_ingest(pts)
            if need_topo:
                return False, None, "corridor gate: %s" % gate_why
        except Exception as e:
            # An order cancelled during the coverage check must not be
            # reinterpreted as a reason to start a full recording ingest.
            if gate is not None:
                gate.check()
            return False, None, "corridor gate err: %s" % e
    return True, info, "corridor_gate: " + detail


def enable(m, log=None, cfg=None, walkgrid_path=None, stopped=None):
    """Attach CorridorNavEngine to a NavMap instance m (replaces build/plan cleanly)."""
    eng = CorridorNavEngine(m, log=log, cfg=cfg, walkgrid_path=walkgrid_path, stopped=stopped)
    m.build = eng.build
    m.ensure = eng.ensure
    m.plan = eng.plan
    m.plan_approach = eng.plan_approach
    m.plan_leave_avoid = eng.plan_leave_avoid
    m.refresh_late = eng.refresh_late
    m.save_build_cache_quietly = eng.save_build_cache_quietly
    m.__dict__["_corridor_engine"] = eng
    m.__dict__["corridor_engine"] = eng
    return eng
