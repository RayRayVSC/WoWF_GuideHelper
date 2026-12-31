# hopsmooth.py - (route post-processor, round 2) replace the sideways "hops" of a planned route by a gentle lane change.
#
# A planned route (navmap.py plan / the walking program's route_HHMMSS_000N.txt) follows the recorded lines of the map.
# Where nearly identical lines lie side by side the planner jumps from one line to a parallel one: a short piece of
# 0.3-1.2 yd with a sharp corner at each end, the two corners of opposite sign. navmap.py (_annotate) flags every corner
# above stop_turn_deg (35 deg) "stop", and walk2's Prepare makes every stop and every corner above 40 deg (narrow) /
# 50 (run) / 75 (walk) a hard vertex: the character halts and turns in place there, twice per hop.
#
# This tool only REMOVES points (and the turn-stop word of a kept point whose corner is gone). For each hop (or chain of
# hops) it removes the hop's points and joins the point before to the point after, when ALL of these proofs hold (else
# the hop stays as it is and is reported):
#   P1 band      every point of each new segment lies within 0.5 yd of the original polyline it replaces (certified,
#                function certify: samples every 0.05 yd, the distance is 1-Lipschitz along the segment, intervals whose
#                bound exceeds the limit are halved down to 0.0002 yd)
#   P2 ground    every point of each new segment lies within 0.6 yd of a recorded track of the map (walked.tsv clean
#                rows, seed.tsv; certified the same way against the tracks densified every 0.2 yd)
#   P3 words     a removed point carries only run / walk / narrow / stop, the pace and narrow of the point the new
#                segment ends at, and that end point carries none of noedge / explore / door (round 2: the longer new
#                segment would inherit them); a removed "stop" is a turn stop (its corner in the file is above 35 deg);
#                nothing next to a jump / slow point is removed and a jump / slow point is never an anchor; for the
#                walking program also no point with zone / portal / conn_pt; the first and the last point never move
#   P4 corners   every corner at a joined point is under 35 deg; a corner of 35 deg or more may remain only on an
#                untouched vertex; no new segment shorter than 0.5 yd
#   P4b window   no vertex near the stretch is left turning more than 35 deg in total over at most 4.6 yd of route with no
#                hard vertex between, unless it already did; a turn stop on a joined point is kept where dropping it would
#                break this
#   P5 steps     no new or removed segment passes within 1.0 yd (exact segment distance) of a logged step-down against its
#                direction (more than 120 deg off); round 2: a stop on a KEPT point is dropped only when neither its
#                arriving segment before the change nor after it climbs a step-down against its direction (navmap
#                _annotate puts "narrow stop" on the END point of such a segment: that stop is not a turn stop)
#   P6 rule 2    the route's count of opposite bends closer than 0.5 s (at 9.1 and at 7.0 yd/s) does not grow
#   P7 floors    (round 2) no removed point, anchor or point of a new segment within 2.0 yd of a levels / nostep shape of
#                nogo.tsv (several floors over one map position: a 2D ground proof could come from another floor)
#   P8 slalom    (round 2, OFF as delivered: REV_ON) no NEW slalom run through without a halt: a vertex of the
#                stretch left soft with a corner of 15 deg or more inside a run of 3 or more alternating corners of 10
#                deg or more, each within 8 yd of the next, where a hard vertex lay inside the run before the change
#                (REV_* below; built for the one place where the simulated turn-key reversals grew over 30 walks; off
#                because that growth is within the simulator's spread and the rule cost the gate route 3 stops a walk)
# Self-checks (both entry points): a subsequence with the same ends, no protected word removed, no new segment under
# 0.5 yd, no vertex hard after that was not hard before (walk2 Prepare), hard vertices and rule-2 pairs not more.
#
# Use:   python -B hopsmooth.py <in route> <out route> <map id> [--data-dir D] [--cache-dir C] [--report R.json]
#                                                                 [--no-comment]
# Exit:  0 = out written; 2 = refused as a whole (out is a byte copy of in); 1 = usage
# Module: smooth_file(in_path, out_path, mapid, ...) -> (code, report)
#         smooth_leg(points, mapid, sx, sy, ...) -> (new list, report); report["index_map"][new index] = old index
#
# Reads only. Writes only the out file, the report and (when a cache dir is given) one track cache file per map.
import io, os, sys, math, json, shutil, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
# installed beside the walking program (wowhelper/hopsmooth.py): data in wowhelper/data/nav, cache in logs/nav2;
# in a development folder (wowhelper_dev/<name>/hopsmooth.py) the same project paths
if os.path.isdir(os.path.join(HERE, "data", "nav")):
    _WH = HERE
else:
    _WH = os.path.join(os.path.dirname(os.path.dirname(HERE)), "wowhelper")
DATA_DIR = os.path.join(_WH, "data", "nav")
CACHE_DIR = os.path.join(os.path.dirname(_WH), "logs", "nav2", "hopsmooth_cache")

SCALES = {1453: (17.7, 11.8), 1429: (34.7, 23.1), 1455: (7.906, 5.276)}

# (2026-12-02 item #9) broadened from 1.5 yd / 25 deg to 3.0 yd / 12 deg so mild S-kinks (e.g. 1.2-2.0 yd,
# 15-24 deg opposite bends that trigger rule-2 reversals) are also smoothed when all P1..P7 proofs hold.
HOP_MAX_YD = 3.0
HOP_MIN_DEG = 12.0
CHAIN_YD = 5.0
BAND_YD = 0.5             # P1
GROUND_YD = 0.6           # P2
CERT_STEP = 0.05          # P1 / P2 certification: first sample step ...
CERT_TOL = 0.0002         # ... intervals halved down to this (the proof holds to CERT_TOL / 2 = 0.1 mm)
STOP_TURN = 35.0
MIN_SEG_YD = 0.5
WINDOW_YD = 4.6
STEP_YD = 1.0
STEP_DEG = 120.0
FLOOR_YD = 2.0            # P7
TRACK_GAP_YD = 2.5
DENSE_YD = 0.2
GRID_YD = 2.0             # P2: cell size of the track grid ...
GROUND_CAP_YD = 1.0       # ... distances are exact up to this (it must stay above GROUND_YD)
BOX_MARGIN_YD = 3.0
BAD_F1 = 0x20 | 0x40 | 0x80 | 0x100 | 0x200 | 0x1000 | 0x2000   # dead, ghost, swim, submerged, falling, taxi, flying
TOL_RUN, TOL_WALK = 0.6, 0.3
CALM_TOL, CALM_TOL_N = 0.3, 0.2
BEND_DEG, BEND_MERGE_YD = 8.0, 1.0
RUN_V, RUN_V2, WALK_V = 9.1, 7.0, 2.5
CORNER_RUN, CORNER_WALK, CORNER_NARROW = 50.0, 75.0, 40.0
# P8 (round 2, from the reversal analysis of round 1: NOTES_hopsmooth2.md section "Reversals")
REV_ON = False            # P8 is off as delivered: its one case lay within the simulator's spread (NOTES)
REV_SOFT_LO = 15.0        # a vertex of the stretch left soft with a corner of at least this ...
REV_PAIR_LO = 10.0        # ... in a run of corners of at least this that alternate in sign ...
REV_S_YD = 8.0            # ... each within this of the next ...
REV_RUN_N = 3             # ... at least this many, with a halt in the run before the change and none after: refused

MOVABLE = ("run", "walk", "narrow", "stop")
SEG_FLAGS = ("noedge", "explore", "door")
LEG_PROTECT_KEYS = ("zone", "portal", "conn_pt")


def norm180(a):
    a = (a + 180.0) % 360.0 - 180.0
    return 180.0 if a == -180.0 else a


# ------------------------------------------------------------------ route file
class Route(object):
    pass


def parse_route(path):
    """lines kept verbatim; points [dict(x, y, words, line)]; raises ValueError on anything unexpected"""
    rt = Route()
    raw = io.open(path, "rb").read()
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        raise ValueError("not ascii")
    rt.raw = raw
    rt.lines = text.split("\n")
    rt.map, rt.scale, rt.pts = None, None, []
    for no, line in enumerate(rt.lines):
        s = line.split("#", 1)[0].strip()
        if not s:
            continue
        a = s.split()
        k = a[0].lower()
        if k == "p":
            if len(a) < 3:
                raise ValueError("bad p line %d" % (no + 1))
            words = [w.lower() for w in a[3:]]
            rt.pts.append(dict(x=float(a[1]), y=float(a[2]), words=words, line=no))
        elif k == "map":
            rt.map = int(a[1])
        elif k == "scale":
            rt.scale = (float(a[1]), float(a[2]))
        elif k in ("mmscale", "mmscale_in"):
            pass
        else:
            raise ValueError("line %d: line type %s not handled (sim lines are not passed through)" % (no + 1, a[0]))
    if len(rt.pts) < 2:
        raise ValueError("fewer than 2 points")
    return rt


def is_run(p):
    run = True
    for w in p["words"]:
        if w == "walk":
            run = False
        elif w == "run":
            run = True
    return run


def has(p, w):
    return w in p["words"]


# ------------------------------------------------------------------ geometry
def seg_dist(px, py, ax, ay, bx, by):
    vx, vy = bx - ax, by - ay
    l2 = vx * vx + vy * vy
    t = 0.0 if l2 < 1e-12 else max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / l2))
    return math.hypot(px - ax - t * vx, py - ay - t * vy)


def _cross(ox, oy, ax, ay, bx, by):
    return (ax - ox) * (by - oy) - (ay - oy) * (bx - ox)


def seg_seg_dist(a, b, c, d):
    """exact distance between segments a-b and c-d"""
    d1, d2 = _cross(c[0], c[1], d[0], d[1], a[0], a[1]), _cross(c[0], c[1], d[0], d[1], b[0], b[1])
    d3, d4 = _cross(a[0], a[1], b[0], b[1], c[0], c[1]), _cross(a[0], a[1], b[0], b[1], d[0], d[1])
    if ((d1 > 0 > d2) or (d1 < 0 < d2)) and ((d3 > 0 > d4) or (d3 < 0 < d4)):
        return 0.0
    return min(seg_dist(a[0], a[1], c[0], c[1], d[0], d[1]), seg_dist(b[0], b[1], c[0], c[1], d[0], d[1]),
               seg_dist(c[0], c[1], a[0], a[1], b[0], b[1]), seg_dist(d[0], d[1], a[0], a[1], b[0], b[1]))


def poly_dist(P, x, y):
    return min(seg_dist(x, y, P[k][0], P[k][1], P[k + 1][0], P[k + 1][1]) for k in range(len(P) - 1))


def samples(a, b, step=CERT_STEP):
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    n = max(1, int(math.ceil(L / step)))
    return [(a[0] + (b[0] - a[0]) * k / float(n), a[1] + (b[1] - a[1]) * k / float(n)) for k in range(n + 1)]


def certify(f, a, b, limit, tol=CERT_TOL):
    """Is every point of segment a-b within `limit` of a set whose distance function is f (f maps a list of points to
    their distances; any distance to a set is 1-Lipschitz)? Samples every CERT_STEP; an interval of length h between
    two samples with values fa, fb cannot hold a value above (fa + fb + h) / 2, so intervals whose bound exceeds the
    limit are halved until the bound is under it, or a sample exceeds it (False), or the interval is shorter than
    tol (then the bound exceeds the limit by at most tol / 2: accepted). Returns (ok, the largest sample seen)."""
    S = samples(a, b)
    v = list(f(S))
    best = max(v)
    if best > limit:
        return False, best
    stack = []
    for k in range(len(S) - 1):
        h = math.hypot(S[k + 1][0] - S[k][0], S[k + 1][1] - S[k][1])
        if (v[k] + v[k + 1] + h) / 2.0 > limit:
            stack.append((S[k], S[k + 1], v[k], v[k + 1], h))
    while stack:
        p, q, fp, fq, h = stack.pop()
        if h <= tol:
            continue
        m = ((p[0] + q[0]) / 2.0, (p[1] + q[1]) / 2.0)
        fm = list(f([m]))[0]
        best = max(best, fm)
        if fm > limit:
            return False, fm
        for (u, w, fu, fw) in ((p, m, fp, fm), (m, q, fm, fq)):
            if (fu + fw + h / 2.0) / 2.0 > limit:
                stack.append((u, w, fu, fw, h / 2.0))
    return True, best


def band_bound(a, b, sub):
    """(reports only) the largest distance of the CERT_STEP samples of segment a-b from the polyline sub"""
    ok, best = certify(lambda S: [poly_dist(sub, x, y) for (x, y) in S], a, b, float("inf"))
    return best


def corner_s(a, b, c):
    a1 = math.atan2(b[1] - a[1], b[0] - a[0])
    a2 = math.atan2(c[1] - b[1], c[0] - b[0])
    return norm180(math.degrees(a2 - a1))


def corners(P):
    out = [0.0] * len(P)
    for i in range(1, len(P) - 1):
        out[i] = corner_s(P[i - 1], P[i], P[i + 1])
    return out


def find_hops(P):
    C = corners(P)
    out = []
    for i in range(1, len(P) - 2):
        if math.hypot(P[i + 1][0] - P[i][0], P[i + 1][1] - P[i][1]) <= HOP_MAX_YD and \
                abs(C[i]) >= HOP_MIN_DEG and abs(C[i + 1]) >= HOP_MIN_DEG and C[i] * C[i + 1] < 0:
            out.append((i, i + 1))
    return out


def cumlen(P):
    cum = [0.0]
    for k in range(1, len(P)):
        cum.append(cum[-1] + math.hypot(P[k][0] - P[k - 1][0], P[k][1] - P[k - 1][1]))
    return cum


# ------------------------------------------------------------------ rule 2 measure (port of rules_check)
def _dp(P, idxs, eps_of):
    if len(idxs) <= 2:
        return list(idxs)
    a, b = P[idxs[0]], P[idxs[-1]]
    best, bi = -1.0, -1
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy)
    for k in range(1, len(idxs) - 1):
        p = P[idxs[k]]
        d = math.hypot(p[0] - a[0], p[1] - a[1]) if L < 1e-9 else abs(dx * (a[1] - p[1]) - dy * (a[0] - p[0])) / L
        d -= eps_of(idxs[k])
        if d > best:
            best, bi = d, k
    if best > 0:
        return _dp(P, idxs[:bi + 1], eps_of)[:-1] + _dp(P, idxs[bi:], eps_of)
    return [idxs[0], idxs[-1]]


def rule2_pairs(pts, P):
    n = len(P)
    if n < 3:
        return 0, 0
    run = [is_run(p) for p in pts]
    kept = [0]
    for i in range(1, n):
        tol = TOL_RUN if run[i] else TOL_WALK
        for w in pts[i]["words"]:
            if w.startswith("tol="):
                try:
                    tol = float(w[4:]) or tol
                except ValueError:
                    pass
        if math.hypot(P[i][0] - P[kept[-1]][0], P[i][1] - P[kept[-1]][1]) < tol:
            if i == n - 1 and len(kept) > 1:
                kept[-1] = i
            continue
        kept.append(i)
    simp, start = [kept[0]], 0
    for k in range(1, len(kept) + 1):
        if k == len(kept) or (k >= 2 and run[kept[k]] != run[kept[k - 1]]):
            st = kept[start:k]
            if len(st) >= 2:
                simp.extend(_dp(P, st, lambda j: CALM_TOL_N if has(pts[j], "narrow") else CALM_TOL)[1:])
            start = k - 1
    sp = []
    for j in simp:
        if not sp or sp[-1] != j:
            sp.append(j)
    cum = [0.0]
    for k in range(1, len(sp)):
        cum.append(cum[-1] + math.hypot(P[sp[k]][0] - P[sp[k - 1]][0], P[sp[k]][1] - P[sp[k - 1]][1]))
    bends = []
    for k in range(1, len(sp) - 1):
        t = corner_s(P[sp[k - 1]], P[sp[k]], P[sp[k + 1]])
        if abs(t) < BEND_DEG:
            continue
        if bends and (t > 0) == (bends[-1]["t"] > 0) and cum[k] - bends[-1]["s_last"] < BEND_MERGE_YD:
            bends[-1]["t"] += t
            bends[-1]["s_last"] = cum[k]
            bends[-1]["k_last"] = k
        else:
            bends.append(dict(t=t, s=cum[k], s_last=cum[k], k=k, k_last=k))
    f91 = f70 = 0
    for i in range(1, len(bends)):
        a, b = bends[i - 1], bends[i]
        if (a["t"] > 0) == (b["t"] > 0):
            continue
        d = b["s"] - a["s_last"]
        walk = any(not run[sp[k]] for k in range(a["k_last"] + 1, b["k"] + 1))
        if d < 0.5 * (WALK_V if walk else RUN_V):
            f91 += 1
        if d < 0.5 * (WALK_V if walk else RUN_V2):
            f70 += 1
    return f91, f70


def hard_vertices(pts, P):
    """walk2 Prepare: indices of hard vertices before the last point (stop, or a corner above 40 / 50 / 75)"""
    n = len(P)
    C = corners(P)
    out = []
    for i in range(n - 1):
        p = pts[i]
        narrow = has(p, "narrow") or (i < n - 1 and has(pts[i + 1], "narrow"))
        walkish = (not is_run(p)) or (i < n - 1 and not is_run(pts[i + 1]))
        thr = CORNER_NARROW if narrow else (CORNER_WALK if walkish else CORNER_RUN)
        if not has(p, "jump") and (has(p, "stop") or abs(C[i]) > thr):
            out.append(i)
    return out


# ------------------------------------------------------------------ map data (read-only)
_MEMO = {}          # per data folder of one map: the parsed tracks, kept for the life of the process


def _crc_window(path, off, size=65536):
    """crc32 of the first `size` bytes and of the `size` bytes before off (walked.tsv is append-only: a rewrite or a
    compaction changes one of them, or the file gets shorter than off)"""
    with io.open(path, "rb") as f:
        head = f.read(min(size, off))
        f.seek(max(0, off - size))
        tail = f.read(min(size, off))
    return "%08x:%08x" % (zlib.crc32(head) & 0xffffffff, zlib.crc32(tail) & 0xffffffff)


def _parse_rows(data, walked, last):
    """rows of a track file (bytes of complete lines) -> (xs, ys, bs, last); last = the seg of the row before (None when
    the row before broke the track), as round 1's load_tracks"""
    xs, ys, bs = [], [], []
    for l in data.decode("ascii", "replace").split("\n"):
        if not l:
            continue
        a = l.rstrip("\r").split("\t")
        if len(a) < 4:
            last = None
            continue
        if walked:
            fl = a[5].strip() if len(a) > 5 else ""
            if not fl.startswith("0x"):
                last = None
                continue
            try:
                if int(fl, 16) & BAD_F1:
                    last = None
                    continue
            except ValueError:
                last = None
                continue
        try:
            x, y = float(a[2]), float(a[3])
        except ValueError:
            last = None
            continue
        xs.append(x)
        ys.append(y)
        bs.append(last != a[0])
        last = a[0]
    return xs, ys, bs, last


def _read_file_part(path, off):
    """bytes of complete lines from off on (and the new offset); off 0 skips the header line"""
    with io.open(path, "rb") as f:
        f.seek(off)
        data = f.read()
    k = data.rfind(b"\n")
    if k < 0:
        return b"", off
    data = data[:k + 1]
    new_off = off + k + 1
    if off == 0:
        j = data.find(b"\n")
        data = data[j + 1:]
    return data, new_off


def _sig(path):
    st = os.stat(path)
    return "%d_%d" % (st.st_size, int(st.st_mtime))


def _mdir(mapid, data_dir=None, map_dir=None):
    """the map's data folder: map_dir itself (the walking program passes its NavMap's folder), else <data_dir>/<map id>"""
    return map_dir or os.path.join(data_dir or DATA_DIR, str(mapid))


def load_tracks(mapid, data_dir=None, cache_dir=CACHE_DIR, stats=None, map_dir=None):
    """recorded tracks of the map as (xs, ys, brk) in map units: brk[k] True = sample k does not join k - 1.
    walked.tsv (rows with a hex flags1 and none of BAD_F1) then seed.tsv, as round 1.
    walked.tsv is append-only: the parsed rows are kept in this process and on disk (cache_dir/tracks_<map>_<folder crc>.npz) with
    the byte offset parsed so far and two crc windows; a later call parses only the rows appended since. seed.tsv is
    rewritten as a whole: it is re-parsed when its size / mtime change. stats (dict) gets how the call was served."""
    import numpy as np
    d = _mdir(mapid, data_dir, map_dir)
    wp, sp = os.path.join(d, "walked.tsv"), os.path.join(d, "seed.tsv")
    hw, hsd = os.path.isfile(wp), os.path.isfile(sp)
    if not hw and not hsd:
        return None
    st = stats if stats is not None else {}
    key = os.path.abspath(d)
    mem = _MEMO.get(key)
    # one cache file per map folder (the folder's path in the name: a test map with the same id never shares it)
    cp = os.path.join(cache_dir, "tracks_%d_%08x.npz" % (mapid, zlib.crc32(os.path.normcase(key).encode("utf-8")) &
                                                          0xffffffff)) if cache_dir else None
    # ---- walked part
    W = None        # dict(off, crc, last, x, y, b)
    if hw:
        size = os.path.getsize(wp)
        if mem and mem.get("w") and mem["w"]["off"] <= size and _crc_window(wp, mem["w"]["off"]) == mem["w"]["crc"]:
            W = mem["w"]
            st["walked"] = "memory"
        elif cp and os.path.isfile(cp):
            try:
                with np.load(cp, allow_pickle=False) as z:
                    meta = json.loads(str(z["meta"]))
                    if meta.get("w_off", 0) <= size and meta.get("w_off", 0) > 0 and \
                            _crc_window(wp, meta["w_off"]) == meta.get("w_crc"):
                        W = dict(off=meta["w_off"], crc=meta["w_crc"], last=meta.get("w_last"),
                                 x=z["wx"], y=z["wy"], b=z["wb"])
                        st["walked"] = "disk cache"
                    if hsd and meta.get("s_sig") == _sig(sp):
                        st["_seed_from_cache"] = (z["sx"], z["sy"], z["sb"], meta["s_sig"])
            except Exception:       # a damaged / foreign cache file: parse
                W = None
        if W is None:
            data, off = _read_file_part(wp, 0)
            xs, ys, bs, last = _parse_rows(data, True, None)
            W = dict(off=off, crc=_crc_window(wp, off) if off else "", last=last, x=np.array(xs), y=np.array(ys),
                     b=np.array(bs, dtype=bool))
            st["walked"] = "parsed"
            st["dirty"] = True
        if W["off"] < size:
            data, off = _read_file_part(wp, W["off"])
            if off > W["off"]:
                xs, ys, bs, last = _parse_rows(data, True, W["last"])
                W = dict(off=off, crc=_crc_window(wp, off), last=last, x=np.concatenate([W["x"], np.array(xs)]),
                         y=np.concatenate([W["y"], np.array(ys)]),
                         b=np.concatenate([W["b"], np.array(bs, dtype=bool)]))
                st["walked_appended_rows"] = len(xs)
                if len(xs) > 20000:
                    st["dirty"] = True
    # ---- seed part
    S = None
    if hsd:
        sg = _sig(sp)
        if mem and mem.get("s") and mem["s"]["sig"] == sg:
            S = mem["s"]
            st["seed"] = "memory"
        elif st.get("_seed_from_cache"):
            a, b_, c, sg_ = st.pop("_seed_from_cache")
            S = dict(sig=sg_, x=a, y=b_, b=c)
            st["seed"] = "disk cache"
        else:
            data, _off = _read_file_part(sp, 0)
            xs, ys, bs, _last = _parse_rows(data, False, None)
            S = dict(sig=sg, x=np.array(xs), y=np.array(ys), b=np.array(bs, dtype=bool))
            st["seed"] = "parsed"
            st["dirty"] = True
    st.pop("_seed_from_cache", None)
    _MEMO[key] = dict(w=W, s=S)
    if cp and st.get("dirty"):
        try:
            os.makedirs(cache_dir, exist_ok=True)
            tmp = "%s.%d.tmp" % (cp, os.getpid())
            emp = np.zeros(0)
            meta = dict(w_off=W["off"] if W else 0, w_crc=W["crc"] if W else "", w_last=W["last"] if W else None,
                        s_sig=S["sig"] if S else "")
            with io.open(tmp, "wb") as f:
                np.savez(f, meta=np.array(json.dumps(meta)), wx=W["x"] if W else emp, wy=W["y"] if W else emp,
                         wb=W["b"] if W else np.zeros(0, dtype=bool), sx=S["x"] if S else emp,
                         sy=S["y"] if S else emp, sb=S["b"] if S else np.zeros(0, dtype=bool))
            os.replace(tmp, cp)
            st["cache_written"] = True
        except OSError:
            try:
                os.remove(tmp)
            except (OSError, UnboundLocalError):
                pass
    parts = [p for p in (W, S) if p is not None]
    x = np.concatenate([p["x"] for p in parts])
    y = np.concatenate([p["y"] for p in parts])
    b = np.concatenate([p["b"] for p in parts])
    if len(b) and W is not None and S is not None and len(W["b"]) < len(b):
        b = b.copy()
        b[len(W["b"])] = True       # the first seed row never joins the last walked row
    return x, y, b


class Ground(object):
    """recorded tracks inside the given boxes (script yd), densified every DENSE_YD, in a grid of GRID_YD cells (numpy
    only: scipy starts a process at import, the walking program must not). dists(points) is the distance to the nearest
    densified point (exact up to GROUND_CAP_YD, larger distances are reported as GROUND_CAP_YD), every one of which lies
    on a recorded polyline: an upper bound of the distance to the recorded tracks."""

    def __init__(self, tracks, sx, sy, boxes):
        import numpy as np
        self.np = np
        x, y, b = tracks
        X, Y = x * sx, y * sy
        sel = np.zeros(len(X), dtype=bool)
        for (x0, y0, x1, y1) in boxes:
            m = BOX_MARGIN_YD
            sel |= (X >= x0 - m) & (X <= x1 + m) & (Y >= y0 - m) & (Y <= y1 + m)
        idx = np.nonzero(sel)[0]
        pts = [np.column_stack([X[idx], Y[idx]])] if len(idx) else []
        if len(idx) > 1:
            i0, i1 = idx[:-1], idx[1:]
            ok = (i1 == i0 + 1) & (~b[i1])
            i0, i1 = i0[ok], i1[ok]
            dx, dy = X[i1] - X[i0], Y[i1] - Y[i0]
            L = np.hypot(dx, dy)
            ok = (L > 1e-9) & (L <= TRACK_GAP_YD)
            i0, i1, dx, dy, L = i0[ok], i1[ok], dx[ok], dy[ok], L[ok]
            n = np.ceil(L / DENSE_YD).astype(int)
            rep = np.repeat(np.arange(len(n)), np.maximum(n - 1, 0))
            if len(rep):
                start = np.cumsum(np.maximum(n - 1, 0)) - np.maximum(n - 1, 0)
                j = np.arange(len(rep)) - start[rep] + 1
                t = j / n[rep].astype(float)
                pts.append(np.column_stack([X[i0][rep] + dx[rep] * t, Y[i0][rep] + dy[rep] * t]))
        allp = np.vstack(pts) if pts else np.zeros((0, 2))
        self.n = len(allp)
        self.cells = {}
        if self.n:
            ij = np.floor(allp / GRID_YD).astype(np.int64)
            key = ij[:, 0] * 1000003 + ij[:, 1]
            order = np.argsort(key, kind="stable")
            ks, starts = np.unique(key[order], return_index=True)
            ends = list(starts[1:]) + [len(order)]
            for k_, a_, e_ in zip(ks.tolist(), starts.tolist(), ends):
                self.cells[k_] = allp[order[a_:e_]]

    def _cand(self, x0, y0, x1, y1):
        np = self.np
        r = GROUND_CAP_YD
        i0, i1 = int(np.floor((x0 - r) / GRID_YD)), int(np.floor((x1 + r) / GRID_YD))
        j0, j1 = int(np.floor((y0 - r) / GRID_YD)), int(np.floor((y1 + r) / GRID_YD))
        got = [self.cells[i * 1000003 + j] for i in range(i0, i1 + 1) for j in range(j0, j1 + 1)
               if (i * 1000003 + j) in self.cells]
        return np.vstack(got) if got else None

    def dists(self, S):
        """distance of each point of S from the densified tracks, capped at GROUND_CAP_YD (an upper bound of the
        distance to the recorded polylines whenever it is under the cap)"""
        np = self.np
        A = np.asarray(S, dtype=float).reshape(-1, 2)
        out = []
        for c0 in range(0, len(A), 32):         # 32 neighbouring samples at a time: small candidate sets, small arrays
            B = A[c0:c0 + 32]
            C = self._cand(B[:, 0].min(), B[:, 1].min(), B[:, 0].max(), B[:, 1].max()) if self.n else None
            if C is None:
                out.extend([GROUND_CAP_YD] * len(B))
                continue
            d = np.sqrt(((B[:, None, :] - C[None, :, :]) ** 2).sum(axis=2)).min(axis=1)
            out.extend(min(GROUND_CAP_YD, float(v)) for v in d)
        return out

    def bound(self, S):
        return max(self.dists(S))

    def near(self, x, y, r=GROUND_YD):
        return self.dists([(x, y)])[0] <= r


def _rows(path):
    if not os.path.isfile(path):
        return []
    with io.open(path, encoding="ascii", errors="replace") as f:
        hd = f.readline().rstrip("\n").split("\t")
        return [dict(zip(hd, l.rstrip("\n").split("\t"))) for l in f if l.strip()]


def load_steps(mapid, sx, sy, data_dir=None, map_dir=None):
    """step-downs of kind step / drop (stepdown.tsv less stepdown_hops.tsv): [(a, b, heading)] in script yd"""
    d = _mdir(mapid, data_dir, map_dir)
    p = os.path.join(d, "stepdown.tsv")
    if not os.path.isfile(p):
        return []
    key = ("steps", os.path.abspath(p), _sig(p), sx, sy,
           _sig(os.path.join(d, "stepdown_hops.tsv")) if os.path.isfile(os.path.join(d, "stepdown_hops.tsv")) else "")
    if key in _MEMO:
        return _MEMO[key]
    hk = set(tuple((r.get(k) or "").strip() for k in ("x0", "y0", "x1", "y1", "src"))
             for r in _rows(os.path.join(d, "stepdown_hops.tsv")))
    out = []
    for r in _rows(p):
        try:
            v = [float(r[k]) for k in ("x0", "y0", "x1", "y1")]
        except (KeyError, ValueError, TypeError):
            continue
        if tuple((r.get(k) or "").strip() for k in ("x0", "y0", "x1", "y1", "src")) in hk:
            continue
        kd = (r.get("kind") or "step").strip()
        if kd not in ("step", "drop"):
            continue
        a, b = (v[0] * sx, v[1] * sy), (v[2] * sx, v[3] * sy)
        if math.hypot(b[0] - a[0], b[1] - a[1]) >= 0.2:
            hd = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 360.0
        else:
            try:
                hd = float(r.get("heading"))
            except (TypeError, ValueError):
                hd = 0.0
        out.append((a, b, hd))
    _MEMO[key] = out
    return out


def load_floors(mapid, sx, sy, data_dir=None, map_dir=None):
    """levels / nostep shapes of nogo.tsv (several floors over one map position) in script yd:
    [("c", cx, cy, r)] or [("p", [(x, y), ...])] (navmap read_nogo: circle radius in yd, coordinates in map units)"""
    p = os.path.join(_mdir(mapid, data_dir, map_dir), "nogo.tsv")
    if not os.path.isfile(p):
        return []
    key = ("floors", os.path.abspath(p), _sig(p), sx, sy)
    if key in _MEMO:
        return _MEMO[key]
    out = []
    for r in _rows(p):
        kind = (r.get("kind") or "").strip()
        if kind not in ("levels", "nostep"):
            continue
        try:
            nums = [float(t) for t in (r.get("coords") or "").split()]
        except ValueError:
            continue
        if len(nums) == 3:
            out.append(("c", nums[0] * sx, nums[1] * sy, nums[2]))
        elif len(nums) >= 6 and len(nums) % 2 == 0:
            out.append(("p", [(nums[k] * sx, nums[k + 1] * sy) for k in range(0, len(nums), 2)]))
    _MEMO[key] = out
    return out


def _in_poly(x, y, poly):
    ins = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            ins = not ins
    return ins


def floor_near(floors, a, b=None, r=FLOOR_YD):
    """segment a-b (or point a) inside or within r yd of a levels / nostep shape"""
    if b is None:
        b = a
    for sh in floors:
        if sh[0] == "c":
            if seg_dist(sh[1], sh[2], a[0], a[1], b[0], b[1]) <= sh[3] + r:
                return True
        else:
            poly = sh[1]
            if _in_poly(a[0], a[1], poly) or _in_poly(b[0], b[1], poly):
                return True
            for i in range(len(poly)):
                if seg_seg_dist(a, b, poly[i], poly[(i + 1) % len(poly)]) <= r:
                    return True
    return False


def against_step(steps, a, b):
    """a segment a-b (script yd) passing within STEP_YD (exact) of a step-down while heading more than STEP_DEG off its
    direction"""
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    if L < 0.05 or not steps:
        return False
    h = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 360.0
    lo_x, hi_x = min(a[0], b[0]) - STEP_YD - 1, max(a[0], b[0]) + STEP_YD + 1
    lo_y, hi_y = min(a[1], b[1]) - STEP_YD - 1, max(a[1], b[1]) + STEP_YD + 1
    for (p0, p1, hd) in steps:
        if max(p0[0], p1[0]) < lo_x or min(p0[0], p1[0]) > hi_x or max(p0[1], p1[1]) < lo_y or min(p0[1], p1[1]) > hi_y:
            continue
        if abs(norm180(h - hd)) <= STEP_DEG:
            continue
        if seg_seg_dist(a, b, p0, p1) <= STEP_YD:
            return True
    return False


# ------------------------------------------------------------------ the rule
class Ctx(object):
    """what a route is checked against: ground (Ground or None), steps, floors"""

    def __init__(self, ground, steps, floors=()):
        self.ground, self.steps, self.floors = ground, steps, list(floors or [])


def removable(pts, P, C, j, end_idx, ctx=None):
    """why point j may not be removed (None = it may), the new segment ending at end_idx"""
    p = pts[j]
    for w in p["words"]:
        if w not in MOVABLE:
            return "word %s" % w
    for k_ in LEG_PROTECT_KEYS:
        if p.get(k_):
            return "%s point" % k_
    e = pts[end_idx]
    if is_run(p) != is_run(e):
        return "pace differs from the point the new segment ends at"
    if has(p, "narrow") != has(e, "narrow"):
        return "narrow differs from the point the new segment ends at"
    for w in SEG_FLAGS:
        if has(e, w):
            return "the point the new segment ends at carries %s (the longer segment would inherit it)" % w
    if has(p, "stop") and abs(C[j]) <= STOP_TURN:
        return "stop that is not a turn stop (corner %.0f deg)" % abs(C[j])
    for q in (j - 1, j + 1):
        if 0 <= q < len(pts) and (has(pts[q], "jump") or has(pts[q], "slow")):
            return "next to a jump point"
    if ctx is not None and ctx.floors and floor_near(ctx.floors, P[j]):
        return "within %.1f yd of a levels / nostep shape" % FLOOR_YD
    return None


def solve_stretch(pts, P, C, L, R, ctx, cache, Lprev=None):
    """best subsequence L = k0 < k1 < ... < km = R of the points L..R that passes P1-P5, P7 (P4b, P6, P8 by the
    caller). Returns (kept list, None) or (None, reasons)."""
    n = len(P)
    for k in (L, R):
        if has(pts[k], "jump") or has(pts[k], "slow"):
            return None, ["anchor %d is a jump point" % k]
        if any(pts[k].get(k_) for k_ in ("zone", "portal")):
            return None, ["anchor %d is a zone / portal point" % k]

    def edge_ok(i, j):
        key = (i, j)
        if key in cache:
            return cache[key]
        why = None
        if j == i + 1:
            cache[key] = None
            return None
        for k in range(i + 1, j):
            w = removable(pts, P, C, k, j, ctx)
            if w is not None:
                why = "point %d: %s" % (k, w)
                break
        a, b = P[i], P[j]
        if why is None and math.hypot(b[0] - a[0], b[1] - a[1]) < MIN_SEG_YD:
            why = "new segment %.2f yd < %.1f" % (math.hypot(b[0] - a[0], b[1] - a[1]), MIN_SEG_YD)
        if why is None:
            sub = P[i:j + 1]
            ok, bb = certify(lambda S: [poly_dist(sub, x, y) for (x, y) in S], a, b, BAND_YD)
            if not ok:
                why = "band: %.2f yd off the original line (limit %.1f)" % (bb, BAND_YD)
            elif ctx.ground is None:
                why = "ground: no recorded tracks"
            else:
                ok, gb = certify(ctx.ground.dists, a, b, GROUND_YD)
                if not ok:
                    why = "ground: %.2f yd from any recorded track (limit %.1f)" % (gb, GROUND_YD)
        if why is None and ctx.floors and (floor_near(ctx.floors, a, b) or floor_near(ctx.floors, a) or
                                           floor_near(ctx.floors, b)):
            why = "within %.1f yd of a levels / nostep shape" % FLOOR_YD
        if why is None and against_step(ctx.steps, a, b):
            why = "step-down crossed against its direction"
        if why is None:
            for k in range(i, j):
                if against_step(ctx.steps, P[k], P[k + 1]):
                    why = "the removed part crosses a step-down against its direction"
                    break
        cache[key] = why
        return why

    def turn(a, b, c):
        return abs(corner_s(P[a], P[b], P[c]))

    best = {(None, L): ((0, 0, 0.0), None)}
    for cur in range(L, R):
        for st in [s for s in list(best.keys()) if s[1] == cur]:
            pv = st[0]
            cost = best[st][0]
            for nx in range(cur + 1, R + 1):
                if edge_ok(cur, nx) is not None:
                    continue
                sharp = 0
                prev_ = Lprev if cur == L else pv
                t = turn(prev_, cur, nx) if prev_ is not None else 0.0
                if t >= STOP_TURN:
                    if not (prev_ == cur - 1 and nx == cur + 1):
                        continue
                    sharp += 1
                c2 = [cost[0] + sharp, cost[1] + (1 if nx != R else 0), cost[2] + t]
                if nx == R and R < n - 1:
                    tr = turn(cur, R, R + 1)
                    if tr >= STOP_TURN:
                        if cur != R - 1:
                            continue
                        c2[0] += 1
                    c2[2] += tr
                c2 = tuple(c2)
                ns = (cur, nx)
                if ns not in best or c2 < best[ns][0]:
                    best[ns] = (c2, st)
    ends = sorted((v[0], s) for s, v in best.items() if s[1] == R and s[0] is not None)
    if not ends or ends[0][0][1] == R - L - 1:
        reasons = []
        w = edge_ok(L, R)
        if w:
            reasons.append("direct join %d-%d: %s" % (L, R, w))
        else:
            if Lprev is not None and turn(Lprev, L, R) >= STOP_TURN:
                reasons.append("corner at %d would be %.0f deg (>= %.0f)" % (L, turn(Lprev, L, R), STOP_TURN))
            if R < n - 1 and turn(L, R, R + 1) >= STOP_TURN:
                reasons.append("corner at %d would be %.0f deg (>= %.0f)" % (R, turn(L, R, R + 1), STOP_TURN))
        return None, reasons or ["no join passes"]
    kept = []
    st = ends[0][1]
    while st is not None:
        kept.append(st[1])
        st = best[st][1]
    return sorted(kept), None


def stretches(P, hops):
    if not hops:
        return []
    cum = cumlen(P)
    out = [[hops[0][0], hops[0][1]]]
    for (i, j) in hops[1:]:
        if cum[i] - cum[out[-1][1]] <= CHAIN_YD or i - 1 <= out[-1][1] + 1:
            out[-1][1] = max(out[-1][1], j)
        else:
            out.append([i, j])
    return [tuple(s) for s in out]


def window_turns(E, Q):
    m_ = len(Q)
    C = corners(Q)
    H = set(hard_vertices(E, Q))
    cum = cumlen(Q)
    W = [0.0] * m_
    for k in range(1, m_ - 1):
        if k in H:
            continue
        best = 0.0
        a = k
        while a - 1 >= 1 and (a - 1) not in H and cum[k] - cum[a - 1] <= WINDOW_YD:
            a -= 1
        for i in range(a, k + 1):
            t = 0.0
            for j in range(i, m_ - 1):
                if j in H or cum[j] - cum[i] > WINDOW_YD:
                    break
                t += C[j]
                if j >= k:
                    best = max(best, abs(t))
        W[k] = best
    return W


def _eff(pts, P, keepset, dropset):
    idx = sorted(keepset)
    E = [dict(pts[k], words=[w for w in pts[k]["words"] if not (k in dropset and w == "stop")]) for k in idx]
    return idx, E, [P[k] for k in idx]


def window_check(pts, P, keep0, drop0, keep1, drop1, L, R, cum):
    i0, E0, Q0 = _eff(pts, P, keep0, drop0)
    i1, E1, Q1 = _eff(pts, P, keep1, drop1)
    W0, W1 = window_turns(E0, Q0), window_turns(E1, Q1)
    H0 = set(i0[m] for m in hard_vertices(E0, Q0))
    w0 = dict((i0[m], W0[m]) for m in range(len(i0)))
    lo, hi = cum[L] - WINDOW_YD - 0.01, cum[R] + WINDOW_YD + 0.01
    H1 = set(i1[m] for m in hard_vertices(E1, Q1))
    for m, k in enumerate(i1):
        if k in H1 or not (lo <= cum[k] <= hi) or W1[m] < STOP_TURN:
            continue
        if k not in H0 and W1[m] <= w0.get(k, 0.0) + 0.5:
            continue
        return "combined turn %.0f deg within %.1f yd at point %d without a stop" % (W1[m], WINDOW_YD, k)
    return None


def steer_check(pts, P, keep0, drop0, keep1, drop1, L, R, cum):
    """P8 (round 2): None, or the reason the stretch makes a NEW slalom the executor runs through: a vertex of the
    stretch (original numbering L..R) not hard after the change, with a corner of at least REV_SOFT_LO deg, inside a run
    of at least REV_RUN_N consecutive corners of at least REV_PAIR_LO deg that alternate in sign, each within REV_S_YD yd
    of the next along the route, with no hard vertex in the run after the change but one inside its span before (the
    halt broke the slalom). Found in the simulation: route_170855_0002 point 27 (+20 / -15 / +17 deg over 8.7 yd after
    the stop at 27 was dropped): turn-key reversals 269 -> 286 and 272 -> 274 per 30 walks at 9.27 / 7.0 yd/s."""
    if not REV_ON:
        return None
    i0, E0, Q0 = _eff(pts, P, keep0, drop0)
    i1, E1, Q1 = _eff(pts, P, keep1, drop1)
    H0 = set(i0[m] for m in hard_vertices(E0, Q0))
    H1 = set(hard_vertices(E1, Q1))
    C1 = corners(Q1)
    c1 = cumlen(Q1)
    n1 = len(i1)
    for m, k in enumerate(i1):
        if not (L <= k <= R) or m in (0, n1 - 1) or m in H1 or abs(C1[m]) < REV_SOFT_LO:
            continue
        run = [m]
        for d in (-1, 1):
            last = m
            j = m + d
            while 0 < j < n1 - 1 and j not in H1 and abs(c1[j] - c1[last]) <= REV_S_YD:
                if abs(C1[j]) >= REV_PAIR_LO:
                    if C1[j] * C1[last] >= 0:
                        break
                    run.append(j)
                    last = j
                j += d
        if len(run) < REV_RUN_N:
            continue
        lo, hi = i1[min(run)], i1[max(run)]
        if any(lo <= h <= hi for h in H0):
            return "new slalom: %s (point: deg) within %.1f yd, no halt in it any more" % (
                ", ".join("%d: %.0f" % (i1[q], C1[q]) for q in sorted(run)), abs(c1[max(run)] - c1[min(run)]))
    return None


def smooth_points(pts, sx, sy, ground=None, steps=None, floors=None, ctx=None):
    """pts: [dict(x, y, words[, zone, portal, conn_pt])]. Returns (kept indices, set of kept indices whose stop is
    dropped, report). Either ctx, or ground / steps / floors."""
    if ctx is None:
        ctx = Ctx(ground, steps or [], floors or [])
    P = [(p["x"] * sx, p["y"] * sy) for p in pts]
    n = len(P)
    C = corners(P)
    cum = cumlen(P)
    hops = find_hops(P)
    rep = dict(hops_before=len(hops), stretches=[], smoothed=0, kept_hops=0)
    keep = set(range(n))
    drop_stop = set()
    base_r2 = rule2_pairs(pts, P)
    for (a, b) in stretches(P, hops):
        L, R = a - 1, b + 1
        entry = dict(first=a, last=b, L=L, R=R, at="%.4f,%.4f" % (pts[a]["x"], pts[a]["y"]),
                     hops=sum(1 for h in hops if a <= h[0] and h[1] <= b))
        lp = max([k for k in keep if k < L], default=None)
        kept, why = solve_stretch(pts, P, C, L, R, ctx, {}, Lprev=lp)
        if kept is None:
            entry.update(result="kept", why=why)
            rep["stretches"].append(entry)
            continue
        trial = set(keep)
        for k in range(L + 1, R):
            if k not in kept:
                trial.discard(k)
        idx = sorted(trial)
        tp = [pts[k] for k in idx]
        TP = [P[k] for k in idx]
        r2 = rule2_pairs(tp, TP)
        nh_now = len(find_hops([P[k] for k in sorted(keep)]))
        nh_new = len(find_hops(TP))
        if nh_new >= nh_now:
            entry.update(result="kept", why=["no hop removed (%d -> %d)" % (nh_now, nh_new)])
            rep["stretches"].append(entry)
            continue
        entry["hops_left"] = entry["hops"] - (nh_now - nh_new)
        if r2[0] > base_r2[0] or r2[1] > base_r2[1]:
            entry.update(result="kept", why=["rule 2 pairs would grow %s -> %s" % (base_r2, r2)])
            rep["stretches"].append(entry)
            continue
        # stops on the anchors / kept interior points that were turn stops and are no longer
        pos = dict((k, m) for m, k in enumerate(idx))
        cand = set()
        step_kept = []
        for k in kept:
            if not has(pts[k], "stop") or k in (0, n - 1):
                continue
            if abs(C[k]) <= STOP_TURN:
                continue        # not a turn stop: stays
            m = pos[k]
            t = abs(corner_s(P[idx[m - 1]], P[k], P[idx[m + 1]]))
            if t >= STOP_TURN:
                continue
            # round 2 (review F1): navmap puts "narrow stop" on the END point of a segment that climbs a step-down
            # against its direction; such a stop stays whatever the corner: the arriving segment before the change
            # (k-1 -> k) and after it (previous kept point -> k) are tested
            if against_step(ctx.steps, P[k - 1], P[k]) or against_step(ctx.steps, P[idx[m - 1]], P[k]):
                step_kept.append(k)
                continue
            cand.add(k)
        wwhy = window_check(pts, P, keep, drop_stop, trial, drop_stop | cand, L, R, cum)
        kept_stops = []
        if wwhy is not None and cand:
            for k in sorted(cand):
                c2 = cand - set([k])
                if window_check(pts, P, keep, drop_stop, trial, drop_stop | c2, L, R, cum) is None:
                    kept_stops = [k]
                    cand = c2
                    wwhy = None
                    break
            if wwhy is not None:
                kept_stops = sorted(cand)
                cand = set()
                wwhy = window_check(pts, P, keep, drop_stop, trial, drop_stop, L, R, cum)
        if wwhy is not None:
            entry.update(result="kept", why=[wwhy])
            rep["stretches"].append(entry)
            continue
        swhy = steer_check(pts, P, keep, drop_stop, trial, drop_stop | cand, L, R, cum)
        if swhy is not None:
            entry.update(result="kept", why=["steer: " + swhy])
            rep["stretches"].append(entry)
            continue
        keep = trial
        base_r2 = r2
        drop_stop |= cand
        entry.update(result="smoothed", removed=[k for k in range(L + 1, R) if k not in kept],
                     kept_inside=[k for k in kept if L < k < R], stop_kept_for_window=kept_stops,
                     stop_kept_for_step=step_kept)
        rep["stretches"].append(entry)
    rep["smoothed"] = sum(1 for e in rep["stretches"] if e["result"] == "smoothed")
    rep["kept_hops"] = sum(e["hops"] if e["result"] == "kept" else max(0, e.get("hops_left", 0)) for e in rep["stretches"])
    return sorted(keep), drop_stop, rep


def summary(pts, P):
    C = corners(P)
    return dict(points=len(pts), stops=sum(1 for p in pts[:-1] if has(p, "stop")),
                hops=len(find_hops(P)), corners25=sum(1 for c in C if abs(c) >= 25.0),
                corners35=sum(1 for c in C if abs(c) > STOP_TURN), hard=len(hard_vertices(pts, P)),
                rule2=list(rule2_pairs(pts, P)),
                yd=round(sum(math.hypot(P[k][0] - P[k - 1][0], P[k][1] - P[k - 1][1]) for k in range(1, len(P))), 1))


def self_check(pts, P, keep, drop_stop):
    """None or the reason the result may not be used (both entry points)"""
    n = len(pts)
    if not keep or keep[0] != 0 or keep[-1] != n - 1:
        return "an end point moved"
    if any(keep[m] <= keep[m - 1] for m in range(1, len(keep))):
        return "not a subsequence"
    ks = set(keep)
    for k in range(n):
        if k not in ks and (any(w not in MOVABLE for w in pts[k]["words"]) or
                            any(pts[k].get(k_) for k_ in LEG_PROTECT_KEYS)):
            return "a point with a protected word was removed"
    for k in drop_stop:
        if k not in ks or k in (0, n - 1):
            return "a stop dropped on a removed or end point"
    KP = [P[k] for k in keep]
    for m in range(1, len(keep)):
        if keep[m] != keep[m - 1] + 1 and math.hypot(KP[m][0] - KP[m - 1][0], KP[m][1] - KP[m - 1][1]) < MIN_SEG_YD:
            return "a joined segment under %.1f yd" % MIN_SEG_YD
    after = [dict(pts[k], words=[w for w in pts[k]["words"] if not (k in drop_stop and w == "stop")]) for k in keep]
    H0 = set(hard_vertices(pts, P))
    H1 = set(keep[m] for m in hard_vertices(after, KP))
    if len(H1) > len(H0):
        return "more hard vertices (%d -> %d)" % (len(H0), len(H1))
    if H1 - H0:
        return "a vertex hard that was not (%s)" % sorted(H1 - H0)[:5]
    r0, r1 = rule2_pairs(pts, P), rule2_pairs(after, KP)
    if r1[0] > r0[0] or r1[1] > r0[1]:
        return "rule 2 pairs grew %s -> %s" % (list(r0), list(r1))
    return None


def _boxes(P, hops):
    out = []
    for (a, b) in stretches(P, hops):
        L, R = max(0, a - 2), min(len(P) - 1, b + 2)
        xs = [P[k][0] for k in range(L, R + 1)]
        ys = [P[k][1] for k in range(L, R + 1)]
        out.append((min(xs), min(ys), max(xs), max(ys)))
    return out


def _run(pts, sx, sy, mapid, data_dir, cache_dir, tracks, rep, map_dir=None):
    """shared by smooth_file and smooth_leg: (keep, drop_stop) or None (refused, rep['refused'] set)"""
    P = [(p["x"] * sx, p["y"] * sy) for p in pts]
    hops = find_hops(P)
    if not hops:
        rep["stretches"] = []
        return list(range(len(pts))), set()
    st = {}
    tr = tracks if tracks is not None else load_tracks(mapid, data_dir, cache_dir, stats=st, map_dir=map_dir)
    rep["tracks"] = dict((k, v) for k, v in st.items() if not k.startswith("_"))
    if tr is None:
        rep["refused"] = "no walked.tsv / seed.tsv for map %d" % mapid
        return None
    ctx = Ctx(Ground(tr, sx, sy, _boxes(P, hops)), load_steps(mapid, sx, sy, data_dir, map_dir),
              load_floors(mapid, sx, sy, data_dir, map_dir))
    keep, drop_stop, r = smooth_points(pts, sx, sy, ctx=ctx)
    rep.update(r)
    why = self_check(pts, P, keep, drop_stop)
    if why:
        rep["refused"] = "self-check: " + why
        return None
    return keep, drop_stop


def point_line(p, line, drop_stop):
    if not drop_stop:
        return line
    body, _, cmt = line.partition("#")
    a = body.split()
    out = " ".join([a[0], a[1], a[2]] + [w for w in a[3:] if w.lower() != "stop"])
    return out + ((" #" + cmt) if cmt else "")


def smooth_file(in_path, out_path, mapid, data_dir=None, cache_dir=CACHE_DIR, comment=True, tracks=None):
    rep = dict(input=os.path.abspath(in_path), map=mapid)

    def refuse(why):
        rep["refused"] = why
        if os.path.abspath(in_path) != os.path.abspath(out_path):
            shutil.copyfile(in_path, out_path)
        return 2, rep

    def copy_same():
        if os.path.abspath(in_path) != os.path.abspath(out_path):
            shutil.copyfile(in_path, out_path)
    try:
        rt = parse_route(in_path)
    except (ValueError, IOError, OSError) as e:
        return refuse("parse: %s" % e)
    if rt.map is not None and rt.map != mapid:
        return refuse("map %s in the file, %s given" % (rt.map, mapid))
    sx, sy = rt.scale or SCALES.get(mapid, (None, None))
    if sx is None:
        return refuse("no scale")
    pts = rt.pts
    if any(has(p, "curve") for p in pts):
        return refuse("curve points (walk2 round 27 arcs: not a planned route)")
    P = [(p["x"] * sx, p["y"] * sy) for p in pts]
    rep["before"] = summary(pts, P)
    try:
        res = _run(pts, sx, sy, mapid, data_dir, cache_dir, tracks, rep)
    except (IOError, OSError, ValueError) as e:
        return refuse("map data: %s" % e)
    if res is None:
        return refuse(rep.get("refused", "refused"))
    keep, drop_stop = res
    kept_pts = [pts[k] for k in keep]
    KP = [P[k] for k in keep]
    removed = [k for k in range(len(pts)) if k not in set(keep)]
    after_pts = []
    for k in keep:
        p = dict(pts[k])
        if k in drop_stop:
            p["words"] = [w for w in p["words"] if w != "stop"]
        after_pts.append(p)
    rep["after"] = summary(after_pts, KP)
    rep["changed"] = len(removed) + len(drop_stop)
    rep["removed"] = removed
    rep["stop_dropped"] = sorted(drop_stop)
    rep["index_map"] = keep
    if not rep["changed"]:
        copy_same()
        return 0, rep
    rset = set(removed)
    point_lines = dict((p["line"], k) for k, p in enumerate(pts))
    out = []
    first_p = min(point_lines)
    for no, line in enumerate(rt.lines):
        if comment and no == first_p:
            out.append("# hopsmooth: %d hop stretch(es) smoothed, %d kept; %d point(s) removed, %d turn stop(s) dropped "
                       "on joined points; hops %d -> %d, stops %d -> %d" % (
                           rep["smoothed"], len(rep["stretches"]) - rep["smoothed"], len(removed), len(drop_stop),
                           rep["before"]["hops"], rep["after"]["hops"], rep["before"]["stops"], rep["after"]["stops"]))
        if no in point_lines:
            k = point_lines[no]
            if k in rset:
                continue
            out.append(point_line(pts[k], line, k in drop_stop))
        else:
            out.append(line)
    tmp = "%s.%d.tmp" % (out_path, os.getpid())
    with io.open(tmp, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(out))
    try:
        chk = parse_route(tmp)
    except ValueError as e:
        os.remove(tmp)
        return refuse("self-check: written file unreadable: %s" % e)
    if [(round(p["x"], 4), round(p["y"], 4)) for p in chk.pts] != [(round(p["x"], 4), round(p["y"], 4)) for p in after_pts] or \
            [p["words"] for p in chk.pts] != [p["words"] for p in after_pts]:
        os.remove(tmp)
        return refuse("self-check: written points differ")
    os.replace(tmp, out_path)
    return 0, rep


def leg_words(p):
    """navdrive / navmap.write_route point dict -> the words write_route puts on its p line (mode, flags, tol=)"""
    w = [str(p.get("mode", "walk")).lower()] + [str(f).lower() for f in (p.get("flags") or [])]
    if p.get("tol") is not None:
        w.append("tol=%.2f" % float(p["tol"]))
    return w


def smooth_leg(points, mapid, sx, sy, data_dir=None, cache_dir=CACHE_DIR, tracks=None, map_dir=None):
    """For the walking program (navdrive.py, the leg it is about to write with navmap.write_route): points = list of
    dicts {x, y, mode, flags, tol, node, zone, portal, conn_pt, ...} in map units. Returns (new list, report). The new
    list holds the SAME dict objects for untouched points, a copy without "stop" in its flags for a point whose turn stop
    was dropped, and leaves removed points out; report["index_map"][j] = index in `points` of new point j. On any error,
    a refusal, or when nothing changes, it returns the input list itself (index_map None). Points with zone / portal /
    conn_pt are never removed; a leg with a curve point is refused."""
    rep = dict(map=mapid, changed=0, index_map=None)
    try:
        pts = []
        for p in points:
            pts.append(dict(x=float(p["x"]), y=float(p["y"]), words=leg_words(p),
                            zone=bool(p.get("zone")), portal=p.get("portal") is not None,
                            conn_pt=bool(p.get("conn_pt"))))
        if len(pts) < 4:
            return points, rep
        if any(has(q, "curve") for q in pts):
            rep["refused"] = "curve points"
            return points, rep
        P = [(q["x"] * sx, q["y"] * sy) for q in pts]
        rep["before"] = dict(hops=len(find_hops(P)), stops=sum(1 for q in pts[:-1] if has(q, "stop")))
        if not rep["before"]["hops"]:
            rep["after"] = rep["before"]
            return points, rep
        res = _run(pts, sx, sy, mapid, data_dir, cache_dir, tracks, rep, map_dir)
        if res is None:
            return points, rep
        keep, drop_stop = res
        rset = set(range(len(pts))) - set(keep)
        out = []
        for k in keep:
            if k in drop_stop:
                q = dict(points[k])
                q["flags"] = [f for f in (q.get("flags") or []) if str(f).lower() != "stop"]
                out.append(q)
            else:
                out.append(points[k])
        KP = [P[k] for k in keep]
        rep["after"] = dict(hops=len(find_hops(KP)),
                            stops=sum(1 for m, k in enumerate(keep[:-1]) if has(pts[k], "stop") and k not in drop_stop))
        rep["changed"] = len(rset) + len(drop_stop)
        rep["removed"] = sorted(rset)
        rep["stop_dropped"] = sorted(drop_stop)
        if not rep["changed"]:
            return points, rep
        rep["index_map"] = list(keep)
        return out, rep
    except Exception as e:      # never break a walk: the planned leg goes out unchanged
        rep["refused"] = "error: %s: %s" % (type(e).__name__, e)
        rep["changed"] = 0
        rep["index_map"] = None
        return points, rep


def first_refusal(rep):
    """the first proof that failed in a report (for one log line), or ''"""
    if rep.get("refused"):
        return str(rep["refused"])
    for e in rep.get("stretches", []):
        if e.get("result") == "kept":
            return "at %s: %s" % (e.get("at"), "; ".join(e.get("why") or []))
    return ""


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    opts = dict((a.split("=", 1)[0], a.split("=", 1)[1] if "=" in a else True) for a in argv if a.startswith("--"))
    ws = list(argv)
    for key in ("--report", "--data-dir", "--cache-dir"):
        if key in ws:
            i = ws.index(key)
            if i + 1 < len(ws):
                opts[key] = ws[i + 1]
                if ws[i + 1] in args:
                    args.remove(ws[i + 1])
    if len(args) != 3:
        sys.stderr.write("usage: hopsmooth.py <in route> <out route> <map id> [--data-dir D] [--report R.json] "
                         "[--cache-dir C] [--no-comment]\n")
        return 1
    try:
        mapid = int(args[2])
    except ValueError:
        sys.stderr.write("map id must be a number\n")
        return 1
    code, rep = smooth_file(args[0], args[1], mapid, data_dir=opts.get("--data-dir"),
                            cache_dir=opts.get("--cache-dir", CACHE_DIR), comment="--no-comment" not in opts)
    if opts.get("--report"):
        with io.open(opts["--report"], "w", encoding="ascii", newline="\n") as f:
            f.write(json.dumps(rep, indent=1, sort_keys=True) + "\n")
    b, a = rep.get("before") or {}, rep.get("after") or {}
    if code == 2:
        print("hopsmooth result=refused why=%s out=copy" % str(rep.get("refused")).replace(" ", "_"))
    else:
        print("hopsmooth result=ok hops=%s->%s stops=%s->%s points=%s->%s smoothed=%s kept=%s" % (
            b.get("hops"), a.get("hops"), b.get("stops"), a.get("stops"), b.get("points"), a.get("points"),
            rep.get("smoothed", 0), len(rep.get("stretches", [])) - rep.get("smoothed", 0)))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
