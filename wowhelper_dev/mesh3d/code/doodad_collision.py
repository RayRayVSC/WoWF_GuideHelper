#!/usr/bin/env python3
"""doodad_collision.py - model objects (M2 doodads) of Stormwind as collision geometry.

Reads every M2 model placed in the city (WMO doodad sets via MODD, terrain
placements via MDDF of the *_obj0.adt files), takes each model's own
collision mesh (MD20 header: collision indices / positions / normals),
moves it to world coordinates and builds a second walk grid that includes
these triangles (walkable where they face up, blocking where they stand
in the way).

Commands
  fetch    read the distinct M2 files through casc_read.py (cache raw/m2/<fdid>.m2),
           parse their collision data -> out/dd/m2_models.tsv
  build    placements -> world triangles -> out/doodad_collision.npz (+ out/dd/placements.tsv)
           honours out/dd/exclude.tsv (placements / models left out, with a reason)
  grid     merged mesh (WMO + terrain + doodads) -> out/walkgrid_dd.npz
  checks   transform checks on known places (tavern counter, gun shop ramp, lamp posts)
  verify   evidence from the game: positions where the character stood today
           (logs/nav2/walk2_*.csv of a given date + hand-walked route files) and the
           three tavern stall points; old grid vs new grid -> out/dd/verify_*.tsv,
           out/dd/verify.md, out/dd/cover_candidates.tsv
  integ    NPC floor test + hand-route chain test of integrate_check.py on the old and the
           new grid -> out/dd/integrate_dd.md

World coordinates: x north, y west, z up, yards.  Map 1453 percent:
  mapX = (1722.9166 - y) / 17.374999 ; mapY = (-7995.8333 - x) / 11.583333
ASCII, Python 3.10, numpy + numba (+ scipy for 'integ' / 'verify').  Read-only on the game folder.
"""
import argparse
import ctypes
import glob
import json
import math
import os
import struct
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
M3 = os.path.dirname(HERE)
OUT = os.path.join(M3, "out")
DD = os.path.join(OUT, "dd")
RAW = os.path.join(M3, "raw")
RAWM2 = os.path.join(RAW, "m2")
PROJ = os.path.dirname(os.path.dirname(M3))
WH = os.path.join(PROJ, "wowhelper")
HAND = os.path.join(WH, "hand_1126")
LOGS = os.path.join(PROJ, "logs", "nav2")
sys.path.insert(0, HERE)

import wmo_geom as wg  # noqa: E402

CITY = (-9160.0, -7990.0, -20.0, 1725.0)   # x0 x1 y0 y1 (walkmesh CITY_BBOX)
SX, SY = 17.374999, 11.583333
BODY_LO, BODY_HI = 0.3, 1.9                # head zone of walkmesh (above the feet)
SMALL_H, SMALL_W = 0.45, 3.0               # doodads at least this tall and at most this wide: no walkable top
LOGF = os.path.join(DD, "doodad_collision.log")


def log(msg):
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    try:
        os.makedirs(DD, exist_ok=True)
        with open(LOGF, "a", encoding="ascii", errors="replace") as f:
            f.write(line + "\n")
    except OSError:
        pass


def low_priority():
    try:
        k = ctypes.windll.kernel32
        k.SetPriorityClass(k.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


def map_to_world(mx, my):
    return -7995.8333 - my * SY, 1722.9166 - mx * SX


def world_to_map(x, y):
    return (1722.9166 - y) / SX, (-7995.8333 - x) / SY


def write_tsv(path, hdr, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="ascii", errors="replace", newline="\n") as f:
        f.write("\t".join(hdr) + "\n")
        for r in rows:
            f.write("\t".join(str(v) for v in r) + "\n")


def read_tsv(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        hdr = f.readline().rstrip("\n").split("\t")
        for line in f:
            if not line.strip() or line.startswith("#"):
                continue
            p = line.rstrip("\n").split("\t")
            rows.append(dict(zip(hdr, p)))
    return rows


# ---------------------------------------------------------------- M2

def m2_md20(buf):
    """offset of the MD20 header (chunked MD21 files or plain MD20)."""
    if buf[:4] == b"MD20":
        return 0
    p = 0
    while p + 8 <= len(buf):
        m = buf[p:p + 4]
        s = struct.unpack_from("<I", buf, p + 4)[0]
        if m == b"MD21":
            return p + 8
        p += 8 + s
    return None


def parse_m2(buf):
    """-> dict(name, version, bbox, cbox, crad, verts (n,3) f64, tris (m,3) i64,
    normals (m,3) f64, status). Collision arrays are relative to MD20."""
    o = m2_md20(buf)
    if o is None:
        return {"status": "no_md20", "verts": np.zeros((0, 3)), "tris": np.zeros((0, 3), np.int64),
                "normals": np.zeros((0, 3)), "name": "", "version": 0,
                "bbox": (0,) * 6, "cbox": (0,) * 6, "crad": 0.0}
    b = buf[o:]
    if b[:4] != b"MD20" or len(b) < 240:
        return {"status": "bad_md20", "verts": np.zeros((0, 3)), "tris": np.zeros((0, 3), np.int64),
                "normals": np.zeros((0, 3)), "name": "", "version": 0,
                "bbox": (0,) * 6, "cbox": (0,) * 6, "crad": 0.0}
    ver = struct.unpack_from("<I", b, 4)[0]
    nn, no = struct.unpack_from("<II", b, 8)
    name = ""
    if 0 < nn < 256 and no + nn <= len(b):
        name = b[no:no + nn].split(b"\0")[0].decode("latin1", "replace")
    name = "".join(ch if 32 <= ord(ch) < 127 and ch not in "\t" else "_" for ch in name)
    if ver < 264:
        # older layout (BC): two extra arrays before the vertices; not expected here
        return {"status": "old_version_%d" % ver, "verts": np.zeros((0, 3)),
                "tris": np.zeros((0, 3), np.int64), "normals": np.zeros((0, 3)),
                "name": name, "version": ver, "bbox": (0,) * 6, "cbox": (0,) * 6, "crad": 0.0}
    bbox = struct.unpack_from("<6f", b, 160)
    cbox = struct.unpack_from("<6f", b, 188)
    crad = struct.unpack_from("<f", b, 212)[0]
    ni, oi = struct.unpack_from("<II", b, 216)
    nv, ov = struct.unpack_from("<II", b, 224)
    nn_, on = struct.unpack_from("<II", b, 232)
    st = "ok"
    verts = np.zeros((0, 3))
    tris = np.zeros((0, 3), np.int64)
    nrm = np.zeros((0, 3))
    if ni == 0 or nv == 0:
        st = "no_collision"
    elif oi + 2 * ni > len(b) or ov + 12 * nv > len(b) or ni % 3:
        st = "bad_collision_arrays"
    else:
        idx = np.frombuffer(b, np.uint16, ni, oi).astype(np.int64)
        verts = np.frombuffer(b, np.float32, nv * 3, ov).reshape(-1, 3).astype(np.float64)
        tris = idx.reshape(-1, 3)
        if tris.max() >= nv:
            st = "bad_collision_index"
            tris = np.zeros((0, 3), np.int64)
        elif nn_ == len(tris) and on + 12 * nn_ <= len(b):
            nrm = np.frombuffer(b, np.float32, nn_ * 3, on).reshape(-1, 3).astype(np.float64)
    return {"status": st, "name": name, "version": ver, "bbox": bbox, "cbox": cbox,
            "crad": crad, "verts": verts, "tris": tris, "normals": nrm}


def fix_winding(m):
    """make each triangle's winding agree with the stored face normal; returns flips."""
    V, T, N = m["verts"], m["tris"], m["normals"]
    if len(T) == 0 or len(N) != len(T):
        return 0
    c = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    d = (c * N).sum(1)
    bad = d < 0
    if bad.any():
        T2 = T.copy()
        T2[bad, 1], T2[bad, 2] = T[bad, 2], T[bad, 1]
        m["tris"] = T2
    return int(bad.sum())


def quat_matrix(q):
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n < 1e-9:
        return np.eye(3)
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


# ---------------------------------------------------------------- placements

def convention():
    z = np.load(os.path.join(OUT, "stormwind_collision.npz"))
    return json.loads(str(z["convention"]))


def wmo_doodad_placements(conv, quat_conj=False):
    """[(key, fdid, A(3x3) world, T(3), set, active, model_basename, wmo_uid, index)]
    same placement scan as wmo_geom.cmd_build."""
    idx = wg.scan_raw(RAW, manifest=os.path.join(OUT, "extract_manifest.json"))
    pls = {}
    for p, k in sorted(idx["kind"].items()):
        if k in ("adt_obj", "adt_root"):
            with open(p, "rb") as f:
                buf = f.read()
            for e in wg.parse_adt_obj(buf):
                if e["uid"] not in pls and wg.in_city_ext(e["ext"]):
                    pls[e["uid"]] = e
    out = []
    roots = {}
    for uid, pl in sorted(pls.items()):
        rp = wg.find_root(idx, pl)
        if rp is None:
            continue
        if rp not in roots:
            roots[rp] = wg.WmoRoot(rp)
        root = roots[rp]
        A, T = wg.placement_matrix(pl, conv)
        active = {0, pl["doodad_set"]}
        for d in root.doodads:
            si = root.doodad_set_of(d["index"])
            fd = d["fdid"]
            Rq = quat_matrix(d["quat"])
            if quat_conj:
                Rq = Rq.T
            Ad = A @ (Rq * d["scale"])
            Td = A @ np.array(d["pos"], np.float64) + T
            out.append(("w:%d:%d" % (uid, d["index"]), int(fd), Ad, Td, si, int(si in active),
                        os.path.basename(rp), uid, d["index"], d["name"]))
    return out


def adt_doodad_placements(conv, pad=20.0):
    out = []
    seen = set()
    for p in sorted(glob.glob(os.path.join(RAW, "*_obj0.adt"))):
        with open(p, "rb") as f:
            b = f.read()
        cm = wg.chunk_map(b)
        mmdx = wg.first(cm, "MMDX")
        names = wg.read_strings(b, *mmdx) if mmdx else {}
        mmid = []
        c = wg.first(cm, "MMID")
        if c:
            mmid = list(struct.unpack_from("<%dI" % (c[1] // 4), b, c[0]))
        for o, s in cm.get("MDDF", []):
            for i in range(s // 36):
                q = o + 36 * i
                nid, uid = struct.unpack_from("<II", b, q)
                pos = struct.unpack_from("<3f", b, q + 8)
                rot = struct.unpack_from("<3f", b, q + 20)
                sc, fl = struct.unpack_from("<HH", b, q + 32)
                if uid in seen:
                    continue
                seen.add(uid)
                fd = nid if (fl & 0x40) else 0
                nm = ""
                if not fd:
                    nm = names.get(mmid[nid], "") if nid < len(mmid) else ""
                pl = {"pos": pos, "rot": rot, "scale": sc / 1024.0}
                A, T = wg.placement_matrix(pl, conv)
                if not (CITY[0] - pad <= T[0] <= CITY[1] + pad and CITY[2] - pad <= T[1] <= CITY[3] + pad):
                    continue
                out.append(("a:%d" % uid, int(fd), A, T, -1, 1, os.path.basename(p), uid, i, nm))
    return out


def read_excludes():
    p = os.path.join(DD, "exclude.tsv")
    keys, fdids = {}, {}
    if not os.path.exists(p):
        return keys, fdids
    for r in read_tsv(p):
        what = r.get("what", "")
        if what.startswith("fdid:"):
            fdids[int(what[5:])] = r.get("reason", "")
        elif what:
            keys[what] = r.get("reason", "")
    return keys, fdids


# ---------------------------------------------------------------- fetch

def all_fdids():
    conv = convention()
    w = wmo_doodad_placements(conv)
    a = adt_doodad_placements(conv)
    return sorted(set(p[1] for p in w + a if p[1])), w, a


def cmd_fetch(a):
    low_priority()
    os.makedirs(RAWM2, exist_ok=True)
    fds, w, ad = all_fdids()
    log("fetch: %d distinct model fdids (%d WMO doodads, %d terrain doodads near the city)"
        % (len(fds), len(w), len(ad)))
    cs = None
    rows = []
    nfetch = 0
    for fd in fds:
        p = os.path.join(RAWM2, "%d.m2" % fd)
        if not os.path.exists(p):
            if cs is None:
                import casc_read
                cs = casc_read.Casc(log=log)
            try:
                data = cs.get(fd)
            except Exception as e:  # noqa
                rows.append([fd, "", 0, 0, 0, "casc_error:%s" % str(e)[:60].replace("\t", " "),
                             "", "", "0"])
                continue
            enc = cs.last_blte.encrypted_chunks if cs.last_blte else 0
            with open(p, "wb") as f:
                f.write(data)
            nfetch += 1
            if enc:
                log("fdid %d: %d encrypted chunks zero-filled" % (fd, enc))
        with open(p, "rb") as f:
            m = parse_m2(f.read())
        flips = fix_winding(m)
        rows.append([fd, m["name"], m["version"], len(m["verts"]), len(m["tris"]), m["status"],
                     " ".join("%.2f" % v for v in m["cbox"]), "%.2f" % m["crad"], flips])
    write_tsv(os.path.join(DD, "m2_models.tsv"),
              ["fdid", "name", "version", "coll_verts", "coll_tris", "status", "coll_box",
               "coll_radius", "winding_flips"], rows)
    st = {}
    for r in rows:
        st[r[5]] = st.get(r[5], 0) + 1
    log("fetch: %d files read from storage, %d cached; status %s"
        % (nfetch, len(fds) - nfetch, json.dumps(st, sort_keys=True)))
    return 0


# ---------------------------------------------------------------- build

def load_models():
    mods = {}
    for p in glob.glob(os.path.join(RAWM2, "*.m2")):
        fd = int(os.path.basename(p).split(".")[0])
        with open(p, "rb") as f:
            m = parse_m2(f.read())
        fix_winding(m)
        mods[fd] = m
    return mods


def build_mesh(quat_conj=False, use_excludes=True, verbose=True):
    conv = convention()
    mods = load_models()
    w = wmo_doodad_placements(conv, quat_conj)
    ad = adt_doodad_placements(conv)
    exk, exf = read_excludes() if use_excludes else ({}, {})
    wtk = {}
    pw = os.path.join(DD, "walktop.tsv")
    if os.path.exists(pw):
        wtk = {r["key"]: r.get("reason", "") for r in read_tsv(pw)}
    Vs, Ts, Ds = [], [], []
    table = []
    vb = 0
    for di, pl in enumerate(w + ad):
        key, fd, A, T, si, act, src, puid, pidx, nm = pl
        m = mods.get(fd)
        mname = (m["name"] if m else "") or nm
        ntri = 0
        bb = [T[0], T[1], T[2], T[0], T[1], T[2]]
        why = ""
        if not act:
            why = "inactive_set"
        elif m is None:
            why = "model_missing"
        elif len(m["tris"]) == 0:
            why = "no_collision"
        elif key in exk:
            why = "excluded:" + exk[key]
        elif fd in exf:
            why = "excluded_model:" + exf[fd]
        if not why:
            V = m["verts"] @ A.T + T
            Vs.append(V)
            Ts.append(m["tris"] + vb)
            Ds.append(np.full(len(m["tris"]), di, np.int32))
            vb += len(V)
            ntri = len(m["tris"])
            bb = list(V.min(0)) + list(V.max(0))
        mx, my = world_to_map(T[0], T[1])
        sc = float(np.cbrt(abs(np.linalg.det(A))))
        if m is not None and len(m["verts"]):
            ext = (m["verts"].max(0) - m["verts"].min(0)) * sc
            zext, hext = float(ext[2]), float(max(ext[0], ext[1]))
        else:
            zext, hext = 0.0, 0.0
        # small solid objects (crates, kegs, tables, chairs, racks): their tops are not places to
        # walk to; only low (< SMALL_H) or large (> SMALL_W) objects keep walkable tops
        walktop = int(zext < SMALL_H or hext > SMALL_W or key in wtk)
        table.append((key, fd, mname, src, si, act, T[0], T[1], T[2], mx, my,
                      sc, ntri, bb, why or "used", zext, hext, walktop))
    if Vs:
        V = np.vstack(Vs)
        TR = np.vstack(Ts)
        D = np.concatenate(Ds)
    else:
        V = np.zeros((0, 3))
        TR = np.zeros((0, 3), np.int64)
        D = np.zeros(0, np.int32)
    if verbose:
        st = {}
        for t in table:
            k = t[14].split(":")[0]
            st[k] = st.get(k, 0) + 1
        log("build: %d placements (%d in WMO doodad sets, %d terrain), %d triangles; %s"
            % (len(table), len(w), len(ad), len(TR), json.dumps(st, sort_keys=True)))
    return V, TR, D, table


def save_mesh(V, TR, D, table, path):
    nd = len(table)
    ind = np.ones(nd, np.uint8)
    names = ["dd:%s:%d" % (t[0], t[1]) for t in table]
    np.savez_compressed(
        path, vertices=V.astype(np.float32), triangles=TR.astype(np.int32),
        tri_group=D.astype(np.int32), tri_doodad=D.astype(np.int32),
        group_indoor=ind, group_names=np.array(names),
        dd_key=np.array([t[0] for t in table]), dd_fdid=np.array([t[1] for t in table], np.int64),
        dd_name=np.array([t[2] for t in table]), dd_src=np.array([t[3] for t in table]),
        dd_set=np.array([t[4] for t in table], np.int32),
        dd_active=np.array([t[5] for t in table], np.uint8),
        dd_pos=np.array([[t[6], t[7], t[8]] for t in table], np.float64),
        dd_map=np.array([[t[9], t[10]] for t in table], np.float64),
        dd_scale=np.array([t[11] for t in table], np.float64),
        dd_ntri=np.array([t[12] for t in table], np.int32),
        dd_bbox=np.array([t[13] for t in table], np.float64),
        dd_status=np.array([t[14] for t in table]),
        dd_height=np.array([t[15] for t in table], np.float64),
        dd_width=np.array([t[16] for t in table], np.float64),
        dd_walktop=np.array([t[17] for t in table], np.uint8))


def cmd_build(a):
    low_priority()
    V, TR, D, table = build_mesh(quat_conj=a.quat_conj)
    # cross-check with doodads.tsv (positions from wmo_geom.py)
    ref = {}
    p = os.path.join(OUT, "doodads.tsv")
    if os.path.exists(p):
        for r in read_tsv(p):
            ref["w:%s:%s" % (r["placement_uid"], r["index"])] = (float(r["wx"]), float(r["wy"]), float(r["wz"]))
    dmax = 0.0
    nchk = 0
    for t in table:
        if t[0] in ref:
            q = ref[t[0]]
            dmax = max(dmax, abs(q[0] - t[6]), abs(q[1] - t[7]), abs(q[2] - t[8]))
            nchk += 1
    log("build: positions vs doodads.tsv: %d compared, max difference %.3f yd" % (nchk, dmax))
    out = a.out or os.path.join(OUT, "doodad_collision.npz")
    save_mesh(V, TR, D, table, out)
    if a.out:
        log("build: wrote %s (test output; placements.tsv not touched)" % out)
        return 0
    rows = []
    for t in table:
        rows.append([t[0], t[1], t[2], t[3], t[4], t[5], "%.2f" % t[6], "%.2f" % t[7], "%.2f" % t[8],
                     "%.4f" % t[9], "%.4f" % t[10], "%.3f" % t[11], t[12],
                     " ".join("%.2f" % v for v in t[13]), t[14], "%.2f" % t[15], "%.2f" % t[16], t[17]])
    write_tsv(os.path.join(DD, "placements.tsv"),
              ["key", "fdid", "name", "source", "set", "active", "wx", "wy", "wz", "mapx", "mapy",
               "scale", "coll_tris", "bbox", "status", "height", "width", "walkable_top"], rows)
    log("build: wrote %s (%d vertices, %d triangles) and out/dd/placements.tsv" % (out, len(V), len(TR)))
    return 0


# ---------------------------------------------------------------- grid

def cmd_grid(a):
    low_priority()
    import walkmesh as wm
    wm._LOG_TO_FILE = False
    dd = a.dd or os.path.join(OUT, "doodad_collision.npz")
    V, T, G, gin, gnames = wm.load_meshes([
        (os.path.join(OUT, "stormwind_collision.npz"), "wmo", True),
        (os.path.join(OUT, "terrain.npz"), "terrain", False),
        (dd, "dd", True)])
    grid = wm.build_grid(V, T, G, gin, gnames)
    del V, T, G
    if not a.walk_all_tops:
        # floors on top of small solid doodads: not standable (they still block the floor below);
        # then links and wall clearance are recomputed with walkmesh's own kernels
        z = np.load(dd, allow_pickle=False)
        wt = z["dd_walktop"].astype(bool)
        g0 = len(gnames) - len(wt)
        fg = np.asarray(grid["fg"], np.int64)
        ff = np.asarray(grid["ff"], np.uint8).copy()
        di = fg - g0
        small = (di >= 0) & (di < len(wt))
        small[small] = ~wt[di[small]]
        nclr = int(((ff & 1) > 0)[small].sum())
        ff[small] &= np.uint8(0xFE)
        grid["ff"] = ff
        cs = grid["cs"]
        fz64 = np.asarray(grid["fz"], np.float64)
        mask = np.zeros(len(fz64), np.uint8)
        wm._links(int(grid["nci"]), int(grid["ncj"]), cs, fz64, ff, wm.P_STEP, mask)
        fcell = wm._fcell(cs, len(fz64))
        grid["mask"] = mask
        grid["clr"] = wm._clearance(cs, fz64, ff, mask, fcell, int(grid["ncj"]), wm.P_STEP, 3)
        log("grid: %d floors on top of small doodads (height >= %.2f, width <= %.1f) made not standable"
            % (nclr, SMALL_H, SMALL_W))
    out = a.grid or os.path.join(OUT, "walkgrid_dd.npz")
    wm.save_grid(grid, out)
    log("grid: saved %s (%d floors, %d standable)" % (out, len(grid["fz"]), int((grid["ff"] & 1).sum())))
    return 0


# ---------------------------------------------------------------- spatial index of a triangle soup

class TriIndex(object):
    def __init__(self, V, T, cell=1.0):
        self.V = np.asarray(V, np.float64)
        self.T = np.asarray(T, np.int64)
        self.cell = cell
        a, b, c = self.V[self.T[:, 0]], self.V[self.T[:, 1]], self.V[self.T[:, 2]]
        lo = np.minimum(np.minimum(a, b), c)
        hi = np.maximum(np.maximum(a, b), c)
        self.lo, self.hi = lo, hi
        self.x0, self.y0 = lo[:, 0].min() - 1, lo[:, 1].min() - 1
        i0 = np.floor((lo[:, 0] - self.x0) / cell).astype(np.int64)
        i1 = np.floor((hi[:, 0] - self.x0) / cell).astype(np.int64)
        j0 = np.floor((lo[:, 1] - self.y0) / cell).astype(np.int64)
        j1 = np.floor((hi[:, 1] - self.y0) / cell).astype(np.int64)
        self.nj = int(j1.max()) + 2 if len(j1) else 1
        n = (i1 - i0 + 1) * (j1 - j0 + 1)
        tot = int(n.sum())
        keys = np.empty(tot, np.int64)
        tris = np.empty(tot, np.int64)
        _fill_keys(i0, i1, j0, j1, self.nj, keys, tris)
        o = np.argsort(keys, kind="stable")
        self.keys = keys[o]
        self.tris = tris[o]
        n3 = np.cross(b - a, c - a)
        ln = np.linalg.norm(n3, axis=1)
        self.nz = np.where(ln > 1e-12, n3[:, 2] / np.maximum(ln, 1e-12), 0.0)

    def near(self, x, y, r):
        i0 = int(math.floor((x - r - self.x0) / self.cell))
        i1 = int(math.floor((x + r - self.x0) / self.cell))
        j0 = int(math.floor((y - r - self.y0) / self.cell))
        j1 = int(math.floor((y + r - self.y0) / self.cell))
        out = []
        for i in range(i0, i1 + 1):
            s = np.searchsorted(self.keys, i * self.nj + j0, "left")
            e = np.searchsorted(self.keys, i * self.nj + j1, "right")
            if e > s:
                out.append(self.tris[s:e])
        if not out:
            return np.zeros(0, np.int64)
        t = np.unique(np.concatenate(out))
        m = ((self.lo[t, 0] <= x + r) & (self.hi[t, 0] >= x - r) &
             (self.lo[t, 1] <= y + r) & (self.hi[t, 1] >= y - r))
        return t[m]

    def heights(self, x, y, tris=None, walk_cos=math.cos(math.radians(50.0))):
        """(z, tri) of surfaces exactly over (x, y), any slope; with walkable flag."""
        t = self.near(x, y, 0.0) if tris is None else tris
        res = []
        for k in t:
            a = self.V[self.T[k, 0]]
            b = self.V[self.T[k, 1]]
            c = self.V[self.T[k, 2]]
            d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(d) < 1e-12:
                continue
            l1 = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / d
            l2 = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / d
            l3 = 1.0 - l1 - l2
            if l1 >= -1e-6 and l2 >= -1e-6 and l3 >= -1e-6:
                res.append((l1 * a[2] + l2 * b[2] + l3 * c[2], int(k), bool(self.nz[k] >= walk_cos)))
        return sorted(res)


try:
    from numba import njit
except ImportError:  # pragma: no cover
    def njit(*a, **k):
        def d(f):
            return f
        return d


@njit(cache=True)
def _fill_keys(i0, i1, j0, j1, nj, keys, tris):
    m = 0
    for t in range(i0.shape[0]):
        for i in range(i0[t], i1[t] + 1):
            for j in range(j0[t], j1[t] + 1):
                keys[m] = i * nj + j
                tris[m] = t
                m += 1


@njit(cache=True)
def _pt_tri_2d(px, py, ax, ay, bx, by, cx, cy):
    """2D distance from a point to a triangle (0 inside)."""
    d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
    if abs(d) > 1e-12:
        l1 = ((by - cy) * (px - cx) + (cx - bx) * (py - cy)) / d
        l2 = ((cy - ay) * (px - cx) + (ax - cx) * (py - cy)) / d
        l3 = 1.0 - l1 - l2
        if l1 >= 0 and l2 >= 0 and l3 >= 0:
            return 0.0
    best = 1e30
    for e in range(3):
        if e == 0:
            x1, y1, x2, y2 = ax, ay, bx, by
        elif e == 1:
            x1, y1, x2, y2 = bx, by, cx, cy
        else:
            x1, y1, x2, y2 = cx, cy, ax, ay
        dx = x2 - x1
        dy = y2 - y1
        L = dx * dx + dy * dy
        t = 0.0
        if L > 1e-12:
            t = ((px - x1) * dx + (py - y1) * dy) / L
            if t < 0:
                t = 0.0
            if t > 1:
                t = 1.0
        qx = x1 + t * dx - px
        qy = y1 + t * dy - py
        dd = math.sqrt(qx * qx + qy * qy)
        if dd < best:
            best = dd
    return best


@njit(cache=True)
def _cover(V, T, keys, tris, nj, x0, y0, cell, SXa, SYa, SZa, rad, zlo, zhi, hit_tri, hit_n):
    """for each sample: the first triangle (lowest index found) whose 2D projection is
    within rad of the sample and whose height near the sample overlaps [z+zlo, z+zhi].
    hit_tri[s] = triangle or -1; hit_n[s] = number of such triangles."""
    for s in range(SXa.shape[0]):
        px = SXa[s]
        py = SYa[s]
        pz = SZa[s]
        hit_tri[s] = -1
        hit_n[s] = 0
        if pz != pz:
            continue
        i0 = int(math.floor((px - rad - x0) / cell))
        i1 = int(math.floor((px + rad - x0) / cell))
        j0 = int(math.floor((py - rad - y0) / cell))
        j1 = int(math.floor((py + rad - y0) / cell))
        for i in range(i0, i1 + 1):
            for j in range(j0, j1 + 1):
                k = i * nj + j
                # binary search
                lo = 0
                hi = keys.shape[0]
                while lo < hi:
                    md = (lo + hi) // 2
                    if keys[md] < k:
                        lo = md + 1
                    else:
                        hi = md
                q = lo
                while q < keys.shape[0] and keys[q] == k:
                    t = tris[q]
                    q += 1
                    a = T[t, 0]
                    b = T[t, 1]
                    c = T[t, 2]
                    dd = _pt_tri_2d(px, py, V[a, 0], V[a, 1], V[b, 0], V[b, 1], V[c, 0], V[c, 1])
                    if dd > rad:
                        continue
                    ux = V[b, 0] - V[a, 0]
                    uy = V[b, 1] - V[a, 1]
                    uz = V[b, 2] - V[a, 2]
                    vx = V[c, 0] - V[a, 0]
                    vy = V[c, 1] - V[a, 1]
                    vz = V[c, 2] - V[a, 2]
                    nx = uy * vz - uz * vy
                    ny = uz * vx - ux * vz
                    nz = ux * vy - uy * vx
                    ln = math.sqrt(nx * nx + ny * ny + nz * nz)
                    if ln < 1e-12:
                        continue
                    zmin = min(V[a, 2], min(V[b, 2], V[c, 2]))
                    zmax = max(V[a, 2], max(V[b, 2], V[c, 2]))
                    if abs(nz) / ln > 0.2:
                        zp = V[a, 2] - (nx * (px - V[a, 0]) + ny * (py - V[a, 1])) / nz
                        if zp < zmin:
                            zp = zmin
                        if zp > zmax:
                            zp = zmax
                        za = zp
                        zb = zp
                    else:
                        za = zmin
                        zb = zmax
                    if zb > pz + zlo and za < pz + zhi:
                        if hit_tri[s] < 0:
                            hit_tri[s] = t
                        hit_n[s] += 1


# ---------------------------------------------------------------- grid helpers for the evidence test

@njit(cache=True)
def _cands(cs, fz, ok, nci, ncj, I, J, r, out, cnt):
    K = out.shape[1]
    for s in range(I.shape[0]):
        n = 0
        for di in range(-r, r + 1):
            for dj in range(-r, r + 1):
                i = I[s] + di
                j = J[s] + dj
                if i < 0 or j < 0 or i >= nci or j >= ncj:
                    continue
                cc = i * ncj + j
                for k in range(cs[cc], cs[cc + 1]):
                    if ok[k] and n < K:
                        out[s, n] = fz[k]
                        n += 1
        cnt[s] = n


def main_component(gr):
    import walkmesh as wm
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    import integrate_check as ic
    a, b = ic._edges(gr.cs, gr.fz, gr.ff, gr.mask, gr.fcell, gr.ncj, wm.P_STEP)
    n = len(gr.fz)
    g = coo_matrix((np.ones(len(a), np.int8), (a, b)), shape=(n, n))
    nc, lab = connected_components(g, directed=False)
    del g, a, b
    st = (gr.ff & 1) > 0
    cnt = np.bincount(lab[st], minlength=nc)
    return (lab == int(np.argmax(cnt))) & st, int(nc)


def grid_candidates(gr, ok, X, Y, r, K=48):
    I = np.floor((X - gr.x0) / gr.c).astype(np.int64)
    J = np.floor((Y - gr.y0) / gr.c).astype(np.int64)
    out = np.full((len(X), K), np.nan)
    cnt = np.zeros(len(X), np.int64)
    _cands(gr.cs, gr.fz, ok.astype(np.uint8), gr.nci, gr.ncj, I, J, r, out, cnt)
    return out, cnt


def chain_z(C, track, maxjump=1.2):
    """C: candidates (n, K) nan-padded; track: track id per sample (sorted runs).
    -> z per sample (nan where no candidate); chain within each track, restart on breaks."""
    n = len(C)
    z = np.full(n, np.nan)
    s = 0
    while s < n:
        e = s
        while e < n and track[e] == track[s]:
            e += 1
        # forward: sets of reachable heights; break -> restart with all candidates
        sets = []
        last = None
        for i in range(s, e):
            h = C[i][~np.isnan(C[i])]
            if len(h) == 0:
                sets.append(h)
                continue
            if last is not None and len(last):
                r = h[np.min(np.abs(h[:, None] - last[None, :]), axis=1) <= maxjump]
                if len(r) == 0:
                    r = h
            else:
                r = h
            sets.append(r)
            last = r
        cur = None
        for i in range(e - 1, s - 1, -1):
            r = sets[i - s]
            if len(r) == 0:
                continue
            if cur is None:
                cur = float(np.min(r))
            else:
                cur = float(r[np.argmin(np.abs(r - cur))])
            z[i] = cur
        s = e
    return z


def read_tracks(date):
    """[(name, kind, [(mx, my)...])] of walk2 logs written on date (YYYY-MM-DD) and all
    route files of hand_1126."""
    tracks = []
    for p in sorted(glob.glob(os.path.join(LOGS, "walk2_*.csv"))):
        if time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(p))) != date:
            continue
        pts = []
        try:
            with open(p, encoding="ascii", errors="replace") as f:
                hdr = f.readline().strip().split(",")
                ix, iy = hdr.index("x"), hdr.index("y")
                for line in f:
                    q = line.split(",")
                    if len(q) <= max(ix, iy):
                        continue
                    try:
                        mx, my = float(q[ix]), float(q[iy])
                    except ValueError:
                        continue
                    if mx == 0 and my == 0:
                        continue
                    if pts and abs(pts[-1][0] - mx) < 1e-4 and abs(pts[-1][1] - my) < 1e-4:
                        continue
                    pts.append((mx, my))
        except (OSError, ValueError):
            continue
        if pts:
            tracks.append((os.path.basename(p), "log", pts))
    for p in sorted(glob.glob(os.path.join(HAND, "**", "*.txt"), recursive=True)):
        pts = []
        ok = False
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                for line in f:
                    q = line.split()
                    if len(q) >= 2 and q[0] == "map" and q[1] == "1453":
                        ok = True
                    if len(q) >= 3 and q[0] == "p":
                        try:
                            pts.append((float(q[1]), float(q[2])))
                        except ValueError:
                            pass
        except OSError:
            continue
        if ok and pts:
            tracks.append((os.path.relpath(p, HAND).replace(os.sep, "/"), "route", pts))
    return tracks


STALLS = [(37.3656, 74.0904, 27.0), (37.5248, 74.0176, 107.0), (37.4840, 74.0364, 137.0)]


def load_obstacles(paths):
    """merge obstacle npz files (doodad_collision.npz layout) -> V, T, tri_owner, keys, fdids, names"""
    Vs, Ts, Os, K, F, N = [], [], [], [], [], []
    vb = 0
    ob = 0
    for p in paths:
        z = np.load(p, allow_pickle=False)
        V = z["vertices"].astype(np.float64)
        Vs.append(V)
        Ts.append(z["triangles"].astype(np.int64) + vb)
        Os.append(z["tri_doodad"].astype(np.int64) + ob)
        K += [str(s) for s in z["dd_key"]]
        F += [int(s) for s in z["dd_fdid"]]
        N += [str(s) for s in z["dd_name"]]
        vb += len(V)
        ob += len(z["dd_key"])
    return (np.vstack(Vs), np.vstack(Ts), np.concatenate(Os), K, F, N)


def _attr(idx, TO, X, Y, Z, sel, rad, zlo, zhi):
    """owner of the first obstacle triangle near each selected sample (-1 none)"""
    SZ = np.where(sel, Z, np.nan)
    ht = np.full(len(X), -1, np.int64)
    hn = np.zeros(len(X), np.int64)
    _cover(idx.V, idx.T, idx.keys, idx.tris, idx.nj, idx.x0, idx.y0, idx.cell, X, Y, SZ,
           rad, zlo, zhi, ht, hn)
    own = np.where(ht >= 0, TO[np.maximum(ht, 0)], -1)
    own[~sel] = -1
    return own


def cmd_verify(a):
    low_priority()
    import walkmesh as wm
    wm._LOG_TO_FILE = False
    tag_out = a.tag
    tracks = read_tracks(a.date)
    X, Y, TK, KIND = [], [], [], []
    names = []
    for ti, (nm, kind, pts) in enumerate(tracks):
        names.append(nm)
        for mx, my in pts:
            x, y = map_to_world(mx, my)
            if not (CITY[0] <= x <= CITY[1] and CITY[2] <= y <= CITY[3]):
                continue
            X.append(x)
            Y.append(y)
            TK.append(ti)
            KIND.append(0 if kind == "log" else 1)
    X = np.array(X)
    Y = np.array(Y)
    TK = np.array(TK, np.int64)
    KIND = np.array(KIND, np.int8)
    nlog = sum(1 for t in tracks if t[1] == "log")
    log("verify[%s]: %d tracks (%d walk logs of %s, %d route files), %d samples in the city box"
        % (tag_out, len(tracks), nlog, a.date, len(tracks) - nlog, len(X)))
    stall_xy = [map_to_world(mx, my) for mx, my, h in STALLS]
    sx = np.array([p[0] for p in stall_xy])
    sy = np.array([p[1] for p in stall_xy])
    res = {}
    for tag, path in (("old", a.old_grid or os.path.join(OUT, "walkgrid.npz")),
                      ("new", a.grid or os.path.join(OUT, "walkgrid_dd.npz"))):
        gr = wm.Grid.load(path)
        ok, nc = main_component(gr)
        st = (gr.ff & 1) > 0
        C3, _ = grid_candidates(gr, ok, X, Y, 1)
        C1, _ = grid_candidates(gr, ok, X, Y, 0)
        S3, _ = grid_candidates(gr, st, X, Y, 1)
        SC, _ = grid_candidates(gr, ok, sx, sy, 1)
        # stall rays on this grid: first distance (0.2 .. 2.0 yd) where no main floor near the stall floor
        ray = []
        for si, (mx, my, hd) in enumerate(STALLS):
            c = SC[si][~np.isnan(SC[si])]
            zf = float(c[np.argmin(np.abs(c - 95.3))]) if len(c) else 95.3
            dx, dy = -math.sin(math.radians(hd)), -math.cos(math.radians(hd))
            fb = None
            for k in range(2, 21):
                px, py = stall_xy[si][0] + dx * 0.1 * k, stall_xy[si][1] + dy * 0.1 * k
                i, j = gr.cell_of(px, py)
                if not [q for q in gr.floors(i, j) if abs(gr.fz[q] - zf) <= 0.6 and ok[q]]:
                    fb = 0.1 * k
                    break
            ray.append((zf, fb))
        res[tag] = (C3, C1, S3, ray)
        log("verify[%s]: %s grid %s: %d components, main %d floors"
            % (tag_out, tag, os.path.basename(path), nc, int(ok.sum())))
        del gr, ok, st
    C3o, C1o, S3o, rayo = res["old"]
    C3n, C1n, S3n, rayn = res["new"]
    z = chain_z(C3o, TK)
    good_track = np.ones(len(tracks), bool)
    for ti in range(len(tracks)):
        m = TK == ti
        if m.sum() == 0:
            good_track[ti] = False
            continue
        if tracks[ti][1] == "log" and np.mean(~np.isnan(z[m])) < 0.5:
            good_track[ti] = False
    use = good_track[TK]

    def within(C, zz, tol=0.6):
        d = np.abs(C - zz[:, None])
        d[np.isnan(d)] = 99
        return (d <= tol).any(1)

    before3 = ~np.isnan(z) & use
    before1 = before3 & within(C1o, z)
    after3 = before3 & within(C3n, z)
    after1 = before3 & within(C1n, z)
    stand_any = before3 & within(S3n, z)
    blocked = before3 & ~stand_any               # no standable floor at all near the stood height
    discon = before3 & stand_any & ~after3       # standable but cut off from the street network
    cell_loss = before1 & ~after1 & after3       # only the exact cell lost
    obs_paths = a.dd or [os.path.join(OUT, "doodad_collision.npz")]
    DV, DT, TO, keys, fds, dnames = load_obstacles(obs_paths)
    idx = TriIndex(DV, DT, 1.0)
    # (1) inside: obstacle surface within 0.15 yd, higher than a step (0.95 .. 1.9 above the feet)
    inside_o = _attr(idx, TO, X, Y, z, before3, 0.15, 0.95, BODY_HI)
    inside_strict = _attr(idx, TO, X, Y, z, before3, 0.15, BODY_LO, BODY_HI)
    # (2) blocked / cell loss: obstacle within 0.6 yd in -0.2 .. 1.9
    blk_o = _attr(idx, TO, X, Y, z, blocked | cell_loss, 0.6, -0.2, BODY_HI)
    # (3) disconnection: walk back along the track to the last sample still on the main network;
    #     obstacles within 0.8 yd of the samples in between (incl. one before)
    dis_o = np.full(len(X), -1, np.int64)
    trans = np.zeros(len(X), bool)
    for s in np.nonzero(discon)[0]:
        if s > 0 and TK[s - 1] == TK[s] and not discon[s - 1]:
            trans[max(0, s - 3):s + 2] = True
    trans &= before3
    tr_o = _attr(idx, TO, X, Y, z, trans, 0.8, -0.2, BODY_HI)
    per = {}

    def add(kind, own, mask):
        for s in np.nonzero(mask & (own >= 0))[0]:
            d = int(own[s])
            v = per.setdefault(d, {"inside": 0, "blocked": 0, "cell": 0, "discon": 0, "strict": 0,
                                   "tracks": set(), "ex": []})
            v[kind] += 1
            v["tracks"].add(names[TK[s]])
            if len(v["ex"]) < 3:
                mx, my = world_to_map(X[s], Y[s])
                v["ex"].append("%s:%.4f,%.4f@%.2f" % (kind, mx, my, z[s]))
    add("inside", inside_o, before3)
    add("strict", inside_strict, before3)
    add("blocked", blk_o, blocked)
    add("cell", blk_o, cell_loss)
    add("discon", tr_o, trans)
    rows = []
    for d, v in sorted(per.items(), key=lambda kv: -(kv[1]["inside"] + kv[1]["blocked"] + kv[1]["cell"]
                                                       + kv[1]["discon"])):
        rows.append([keys[d], fds[d], dnames[d], v["inside"], v["blocked"], v["cell"], v["discon"],
                     v["strict"], len(v["tracks"]), " ".join(v["ex"]), ";".join(sorted(v["tracks"]))[:300]])
    write_tsv(os.path.join(DD, "verify_attr_%s.tsv" % tag_out),
              ["key", "fdid", "name", "inside_above_step", "blocked", "cell_loss", "cut_off_passage",
               "inside_any_height(info)", "tracks", "examples", "track_names"], rows)
    # unexplained losses
    unexpl = (blocked & (blk_o < 0)) | (discon & ~trans)
    # stall points: obstacle contact along the ray (character radius 0.35)
    stall_rows = []
    # WMO collision triangles near the stall points (for comparison: is the obstacle already there?)
    cz = np.load(os.path.join(OUT, "stormwind_collision.npz"))
    CV = cz["vertices"].astype(np.float64)
    CT = cz["triangles"].astype(np.int64)
    CF = cz["tri_flags"]
    cen = CV[CT].mean(1)
    nearm = np.zeros(len(CT), bool)
    for (px, py) in stall_xy:
        nearm |= (np.abs(cen[:, 0] - px) < 8) & (np.abs(cen[:, 1] - py) < 8)
    wsel = np.nonzero(nearm)[0]
    widx = TriIndex(CV, CT[wsel], 1.0) if len(wsel) else None
    for si, (mx, my, hd) in enumerate(STALLS):
        x0, y0 = stall_xy[si]
        zf = rayo[si][0]
        dx, dy = -math.sin(math.radians(hd)), -math.cos(math.radians(hd))
        first_dd, first_name = None, ""
        first_w, first_wname = None, ""
        for k in range(0, 21):
            dist = 0.1 * k
            pxa, pya = np.array([x0 + dx * dist]), np.array([y0 + dy * dist])
            if first_dd is None:
                own = _attr(idx, TO, pxa, pya, np.array([zf]), np.array([True]), 0.35, BODY_LO, BODY_HI)
                if own[0] >= 0:
                    first_dd = dist
                    d = int(own[0])
                    first_name = "%s fdid %d %s" % (keys[d], fds[d], dnames[d])
            if first_w is None and widx is not None:
                own = _attr(widx, np.arange(len(wsel)), pxa, pya, np.array([zf]), np.array([True]),
                            0.35, BODY_LO, BODY_HI)
                if own[0] >= 0:
                    first_w = dist
                    t = int(wsel[own[0]])
                    tv = CV[CT[t]]
                    first_wname = "WMO tri %d flags 0x%02x z %.2f..%.2f" % (t, int(CF[t]), tv[:, 2].min(),
                                                                          tv[:, 2].max())
        stall_rows.append([mx, my, hd, "%.2f" % zf, "-" if first_dd is None else "%.1f" % first_dd, first_name,
                           "-" if first_w is None else "%.1f" % first_w, first_wname,
                           "-" if rayo[si][1] is None else "%.1f" % rayo[si][1],
                           "-" if rayn[si][1] is None else "%.1f" % rayn[si][1],
                           "hit" if (first_dd is not None and first_dd <= 1.0) else "miss",
                           "hit" if (first_w is not None and first_w <= 1.0) else "miss"])
    write_tsv(os.path.join(DD, "verify_stalls_%s.tsv" % tag_out),
              ["mapx", "mapy", "heading", "floor_z", "obstacle_contact_yd(r=0.35)", "obstacle",
               "wmo_collision_contact_yd(r=0.35)", "wmo_triangle",
               "old_grid_blocked_from_yd", "new_grid_blocked_from_yd", "obstacle_hit_within_1yd",
               "wmo_hit_within_1yd"], stall_rows)
    trows = []
    for ti, (nm, kind, pts) in enumerate(tracks):
        m = TK == ti
        trows.append([nm, kind, int(m.sum()), int(good_track[ti]), int(before3[m].sum()),
                      int(after3[m].sum()), int(before1[m].sum()), int(after1[m].sum()),
                      int(blocked[m].sum()), int(discon[m].sum()), int((inside_o[m] >= 0).sum())])
    write_tsv(os.path.join(DD, "verify_tracks_%s.tsv" % tag_out),
              ["track", "kind", "samples", "used", "standable_old_3x3", "standable_new_3x3",
               "standable_old_cell", "standable_new_cell", "blocked_new", "cut_off_new", "inside_obstacle"], trows)
    ux = []
    for s in np.nonzero(unexpl)[0][:4000:40]:
        mx, my = world_to_map(X[s], Y[s])
        ux.append([names[TK[s]], "%.4f" % mx, "%.4f" % my, "%.2f" % z[s], "blocked" if blocked[s] else "cut_off"])
    write_tsv(os.path.join(DD, "verify_unexplained_%s.tsv" % tag_out), ["track", "mapx", "mapy", "z", "state"], ux)
    L = ["# verify %s (%s)" % (tag_out, time.strftime("%Y-%m-%d %H:%M")), "",
         "obstacle files: %s" % ", ".join(os.path.basename(p) for p in obs_paths),
         "grids: old %s, new %s" % (os.path.basename(a.old_grid or "walkgrid.npz"),
                                    os.path.basename(a.grid or "walkgrid_dd.npz")), ""]
    for kname, kv in (("walk logs", 0), ("route files", 1), ("all", None)):
        m = use.copy() if kv is None else (use & (KIND == kv))
        L.append("- %s: samples %d; standable old 3x3 %d, new 3x3 %d (blocked %d, cut off %d); "
                 "old exact cell %d, new exact cell %d; inside an obstacle above step height %d"
                 % (kname, int(m.sum()), int((before3 & m).sum()), int((after3 & m).sum()),
                    int((blocked & m).sum()), int((discon & m).sum()),
                    int((before1 & m).sum()), int((after1 & m).sum()), int(((inside_o >= 0) & m).sum())))
    L.append("- walk logs dropped as probably another map (< 50 %% of samples on the old grid): %d of %d"
             % (int(sum(1 for ti in range(len(tracks)) if tracks[ti][1] == "log" and not good_track[ti])), nlog))
    L.append("- obstacle owners implicated: %d; unexplained lost samples: %d" % (len(per), int(unexpl.sum())))
    L.append("")
    L.append("stalls (contact = obstacle within 0.35 yd of the ray, 0.3..1.9 above the floor):")
    for r in stall_rows:
        L.append("- " + " ".join(str(v) for v in r))
    txt = "\n".join(L) + "\n"
    with open(os.path.join(DD, "verify_%s.md" % tag_out), "w", encoding="ascii", errors="replace",
              newline="\n") as f:
        f.write(txt)
    print(txt)
    return 0


def cmd_autoexclude(a):
    """append placements implicated by verify_attr_<tag>.tsv to exclude.tsv"""
    p = os.path.join(DD, "verify_attr_%s.tsv" % a.tag)
    exk, exf = read_excludes()
    ex = os.path.join(DD, "exclude.tsv")
    new = []
    for r in read_tsv(p):
        if not r["key"].startswith(a.prefix):
            continue
        # strong evidence only: the character stood inside it above step height, or every cell
        # around a stood point is blocked, or it closes a passage the character walked through.
        # A lost exact cell alone is not used (0.4 yd cells: a face 0.3 yd away blocks the cell).
        n = int(r["inside_above_step"]) + int(r["blocked"]) + int(r["cut_off_passage"])
        if n < a.min:
            continue
        if r["key"] in exk:
            continue
        new.append([r["key"], "stood_%s:inside%s_blocked%s_cell%s_cutoff%s_tracks%s" % (
            a.tag, r["inside_above_step"], r["blocked"], r["cell_loss"], r["cut_off_passage"], r["tracks"]),
            r["fdid"], r["name"], r["examples"].split(" ")[0] if r["examples"] else ""])
    exists = os.path.exists(ex)
    with open(ex, "a", encoding="ascii", errors="replace", newline="\n") as f:
        if not exists:
            f.write("what\treason\tfdid\tname\texample\n")
        for r in new:
            f.write("\t".join(str(v) for v in r) + "\n")
    log("autoexclude: %d placements added from %s" % (len(new), os.path.basename(p)))
    return 0


# ---------------------------------------------------------------- checks on known places

def cmd_checks(a):
    low_priority()
    ddz = np.load(os.path.join(OUT, "doodad_collision.npz"), allow_pickle=False)
    DV = ddz["vertices"].astype(np.float64)
    DT = ddz["triangles"].astype(np.int64)
    TD = ddz["tri_doodad"].astype(np.int64)
    keys, fds, dn = ddz["dd_key"], ddz["dd_fdid"], ddz["dd_name"]
    pos, mp, ntri = ddz["dd_pos"], ddz["dd_map"], ddz["dd_ntri"]
    st = ddz["dd_status"]
    idx = TriIndex(DV, DT, 1.0)
    c = np.load(os.path.join(OUT, "stormwind_collision.npz"))
    widx = TriIndex(c["vertices"], c["triangles"], 4.0)
    L = ["# doodad checks (%s)" % time.strftime("%Y-%m-%d %H:%M"), ""]
    # 0. small items without collision (plates, mugs, bottles ...) resting on a doodad's collision top
    L.append("## 0. Items without collision resting on another doodad's collision top")
    L.append("")
    L.append("For every active placement without collision triangles: is there a walkable doodad collision "
             "surface 0.15 yd below .. 0.05 yd above its origin? (WMO collision surfaces counted separately.)")
    L.append("")
    nit = nd = nw = 0
    seen_res = []
    for i in range(len(keys)):
        if ntri[i] != 0 or st[i] != "no_collision":
            continue
        x, y, zz = pos[i]
        nit += 1
        hd = [(h, int(TD[t])) for (h, t, wk) in idx.heights(x, y) if wk and zz - 0.15 <= h <= zz + 0.05]
        if hd:
            nd += 1
            if len(seen_res) < 8:
                d = hd[0][1]
                seen_res.append("%s %s z %.2f on %s %s top %.2f" % (keys[i], dn[i], zz, keys[d], dn[d], hd[0][0]))
        elif any(wk and zz - 0.15 <= h <= zz + 0.05 for (h, t, wk) in widx.heights(x, y)):
            nw += 1
    L.append("Items: %d; on a doodad top: %d; on a WMO collision surface instead: %d; on neither: %d."
             % (nit, nd, nw, nit - nd - nw))
    L.append("")
    for s in seen_res:
        L.append("- " + s)
    L.append("")
    # 1. tavern counter: items on the counter
    L.append("## 1. Tavern bar counter (items at map 37.05-37.74, 74.41-74.75, z 96.0-96.8)")
    L.append("")
    sel = [i for i in range(len(keys)) if 37.0 <= mp[i, 0] <= 37.8 and 74.35 <= mp[i, 1] <= 74.8
           and 96.0 <= pos[i, 2] <= 96.8]
    L.append("| item key | fdid | name | coll tris | z | surfaces below the item (z, source) |")
    L.append("|---|---|---|---|---|---|")
    nok = 0
    for i in sel:
        x, y, zz = pos[i]
        hs = []
        for (h, t, wk) in idx.heights(x, y):
            if zz - 0.8 <= h <= zz + 0.15 and int(TD[t]) != i:
                d = int(TD[t])
                hs.append("%.2f dd %s fdid %d %s%s" % (h, keys[d], int(fds[d]), dn[d], "" if wk else " (steep)"))
        for (h, t, wk) in widx.heights(x, y):
            if zz - 0.8 <= h <= zz + 0.15:
                hs.append("%.2f WMO%s" % (h, "" if wk else " (steep)"))
        if hs:
            nok += 1
        L.append("| %s | %d | %s | %d | %.2f | %s |" % (keys[i], int(fds[i]), dn[i], int(ntri[i]), zz,
                                                     "; ".join(hs) or "none"))
    L.append("")
    L.append("Items with a surface 0..0.8 yd under them: %d of %d." % (nok, len(sel)))
    L.append("")
    # 2. gun shop ramp
    L.append("## 2. Stone ramp north of the gun shop (61.5120,35.3820 -> 61.9140,36.4536)")
    L.append("")
    p0 = map_to_world(61.5120, 35.3820)
    p1 = map_to_world(61.9140, 36.4536)
    L.append("| t | map x,y | doodad surfaces (z, walkable) | WMO surfaces 94-99 |")
    L.append("|---|---|---|---|")
    users = {}
    for k in range(0, 21):
        t = k / 20.0
        x = p0[0] + (p1[0] - p0[0]) * t
        y = p0[1] + (p1[1] - p0[1]) * t
        hs = []
        for (h, tt, wk) in idx.heights(x, y):
            if 94.0 <= h <= 99.5:
                d = int(TD[tt])
                users[d] = users.get(d, 0) + 1
                hs.append("%.2f%s" % (h, "" if wk else "s"))
        ws = ["%.2f%s" % (h, "" if wk else "s") for (h, tt, wk) in widx.heights(x, y) if 94.0 <= h <= 99.5]
        mx, my = world_to_map(x, y)
        L.append("| %.2f | %.4f,%.4f | %s | %s |" % (t, mx, my, " ".join(hs) or "-", " ".join(ws) or "-"))
    L.append("")
    for d, n in sorted(users.items(), key=lambda kv: -kv[1]):
        L.append("- doodad %s fdid %d %s: %d of 21 samples (map %.4f,%.4f z %.2f)"
                 % (keys[d], int(fds[d]), dn[d], n, mp[d, 0], mp[d, 1], pos[d, 2]))
    L.append("")
    # 3. lamp posts
    L.append("## 3. Lamp posts / lanterns (by model name)")
    L.append("")
    lamp = [i for i in range(len(keys)) if any(w in str(dn[i]).lower() for w in ("lamp", "lantern", "streetlight"))]
    used = [i for i in lamp if st[i] == "used"]
    L.append("Placements whose model name says lamp/lantern/streetlight: %d; with collision used: %d."
             % (len(lamp), len(used)))
    byname = {}
    for i in lamp:
        byname.setdefault(str(dn[i]), [0, 0, int(ntri[i])])
        byname[str(dn[i])][0] += 1
        if st[i] == "used":
            byname[str(dn[i])][1] += 1
    for k, v in sorted(byname.items()):
        L.append("- %s: %d placements, %d with collision (%d tris each)" % (k, v[0], v[1], v[2]))
    L.append("")
    # lamp posts vs the points where the character stood today (2D distance to the lamp's collision)
    tr = read_tracks(a.date)
    P = np.array([map_to_world(mx, my) for nm, kind, pts in tr for mx, my in pts]) if tr else np.zeros((0, 2))
    buck = {}
    for k, (x, y) in enumerate(P):
        buck.setdefault((int(x // 4), int(y // 4)), []).append(k)
    dists = []
    for i in used:
        tt = np.nonzero(TD == i)[0]
        if len(tt) == 0:
            continue
        bb = DV[DT[tt].ravel()]
        x0, y0 = bb[:, 0].min() - 3, bb[:, 1].min() - 3
        x1, y1 = bb[:, 0].max() + 3, bb[:, 1].max() + 3
        cand = []
        for gi in range(int(x0 // 4), int(x1 // 4) + 1):
            for gj in range(int(y0 // 4), int(y1 // 4) + 1):
                cand += buck.get((gi, gj), [])
        best = None
        for k in cand:
            px, py = P[k]
            if not (x0 <= px <= x1 and y0 <= py <= y1):
                continue
            for t in tt:
                A_, B_, C_ = DV[DT[t, 0]], DV[DT[t, 1]], DV[DT[t, 2]]
                d = _pt_tri_2d(px, py, A_[0], A_[1], B_[0], B_[1], C_[0], C_[1])
                if best is None or d < best:
                    best = d
        if best is not None:
            dists.append((best, i))
    dists.sort()
    L.append("Lamp placements with collision that have a stood point (walk logs of %s + route files) within 3 yd: %d."
             % (a.date, len(dists)))
    L.append("Nearest stood point to the lamp's collision triangles (2D, yd), smallest first: %s"
             % ", ".join("%.2f (%s)" % (d, keys[i]) for d, i in dists[:12]))
    L.append("Stood points inside a lamp's collision footprint (distance 0): %d." % sum(1 for d, i in dists if d == 0.0))
    L.append("")
    txt = "\n".join(L) + "\n"
    with open(os.path.join(DD, "checks.md"), "w", encoding="ascii", errors="replace", newline="\n") as f:
        f.write(txt)
    print(txt)
    return 0


# ---------------------------------------------------------------- integrate_check on both grids

def cmd_integ(a):
    low_priority()
    import integrate_check as ic
    import walkmesh as wm
    wm._LOG_TO_FILE = False
    ic.log = lambda msg: log("integ: " + msg)
    c = np.load(os.path.join(OUT, "stormwind_collision.npz"))
    t = np.load(os.path.join(OUT, "terrain.npz"))
    d = np.load(os.path.join(OUT, "doodad_collision.npz"))
    L = ["# integrate_check on the grid with doodads (%s)" % time.strftime("%Y-%m-%d %H:%M"), ""]
    summary = []
    for tag, parts, gpath in (
            ("old", [(c["vertices"], c["triangles"]), (t["vertices"], t["triangles"])],
             os.path.join(OUT, "walkgrid.npz")),
            ("new", [(c["vertices"], c["triangles"]), (t["vertices"], t["triangles"]),
                     (d["vertices"], d["triangles"])], a.grid or os.path.join(OUT, "walkgrid_dd.npz"))):
        L.append("# %s: raw mesh %s, grid %s" % (tag, "WMO+terrain" + ("+doodads" if tag == "new" else ""),
                                                  os.path.basename(gpath)))
        L.append("")
        mesh = ic.Mesh(parts)
        hn, nn = ic.check_npcs(mesh, L)
        del mesh
        gf = ic.GridFloors(gpath)
        # grid NPC test: standable main-component floor within 1.5 below .. 0.3 above the feet, 3x3 cells
        cr = [r for r in ic.read_creatures() if r["movetype"] == 0]
        gf.radius = 1
        gh = 0
        gfail = []
        for r in cr:
            hz = gf.heights(r["x"], r["y"])
            if np.any((hz >= r["z"] - 1.5) & (hz <= r["z"] + 0.3)):
                gh += 1
            else:
                gfail.append("%d %s (%.2f,%.2f z %.2f)" % (r["entry"], r["name"], r["mx"], r["my"], r["z"]))
        gf.radius = 0
        L.append("## grid NPC test (%s): standable main-component floor 1.5 below .. 0.3 above the feet "
                 "in the 3 x 3 cells: %d of %d" % (tag, gh, len(cr)))
        L.append("")
        for s in gfail:
            L.append("- " + s)
        L.append("")
        # reach test: a standable main-component floor within 2.8 yd (7 cells, square) and 1.5 yd height
        # of the feet = a place the walker can be routed to and talk from (the route goal is 3 yd)
        gf.radius = 7
        rh = 0
        rfail = []
        for r in cr:
            hz = gf.heights(r["x"], r["y"])
            if np.any(np.abs(hz - r["z"]) <= 1.5):
                rh += 1
            else:
                rfail.append("%d %s (%.2f,%.2f z %.2f)" % (r["entry"], r["name"], r["mx"], r["my"], r["z"]))
        gf.radius = 0
        L.append("## grid reach test (%s): standable main-component floor within 2.8 yd and 1.5 yd height "
                 "of the feet: %d of %d" % (tag, rh, len(cr)))
        L.append("")
        for s in rfail:
            L.append("- " + s)
        L.append("")
        res = ic.check_routes(mesh if False else ic.Mesh(parts), gf, L)
        summary.append((tag, hn, nn, gh, len(cr), res, rh))
        del gf
    L.insert(2, "## Summary")
    ins = 3
    for tag, hn, nn, gh, ng, res, rh in summary:
        per = {}
        for lab, name, okk, dz in res:
            per.setdefault(lab[:3], [0, 0])
            per[lab[:3]][1] += 1
            if okk:
                per[lab[:3]][0] += 1
        L.insert(ins, "- %s: raw-mesh NPC test %d/%d; grid NPC test %d/%d; grid reach test %d/%d; route chains %s"
                 % (tag, hn, nn, gh, ng, rh, ng, ", ".join("%s %d/%d" % (k, v[0], v[1]) for k, v in sorted(per.items()))))
        ins += 1
    for tag, hn, nn, gh, ng, res, rh in summary:
        for lab, name, okk, dz in res:
            if name == "route_5510_in.txt":
                L.insert(ins, "- %s %s route_5510_in.txt chain: %s" % (tag, lab[:3], "yes" if okk else "NO"))
                ins += 1
    L.insert(ins, "")
    txt = "\n".join(L) + "\n"
    with open(os.path.join(DD, "integrate_dd.md"), "w", encoding="ascii", errors="replace", newline="\n") as f:
        f.write(txt)
    print("\n".join(L[:ins + 1]))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("fetch")
    b = sub.add_parser("build")
    b.add_argument("--out")
    b.add_argument("--quat-conj", action="store_true", help="use the conjugate doodad rotation (test)")
    g = sub.add_parser("grid")
    g.add_argument("--dd")
    g.add_argument("--grid")
    g.add_argument("--walk-all-tops", action="store_true",
                   help="keep the tops of small doodads standable (test)")
    ck = sub.add_parser("checks")
    ck.add_argument("--date", default=time.strftime("%Y-%m-%d"))
    v = sub.add_parser("verify")
    v.add_argument("--date", default=time.strftime("%Y-%m-%d"))
    v.add_argument("--grid", help="new grid (default out/walkgrid_dd.npz)")
    v.add_argument("--old-grid", help="reference grid (default out/walkgrid.npz)")
    v.add_argument("--dd", nargs="+", help="obstacle npz files for attribution (default out/doodad_collision.npz)")
    v.add_argument("--tag", default="r1", help="suffix of the output files")
    x = sub.add_parser("autoexclude")
    x.add_argument("--tag", default="r1")
    x.add_argument("--min", type=int, default=1, help="minimum implicated samples")
    x.add_argument("--prefix", default="", help="only keys starting with this")
    i = sub.add_parser("integ")
    i.add_argument("--grid")
    a = ap.parse_args(argv)
    f = {"fetch": cmd_fetch, "build": cmd_build, "grid": cmd_grid, "checks": cmd_checks,
         "verify": cmd_verify, "integ": cmd_integ,
         "autoexclude": cmd_autoexclude}.get(a.cmd)
    if f is None:
        ap.print_help()
        return 1
    return f(a)


if __name__ == "__main__":
    sys.exit(main())
