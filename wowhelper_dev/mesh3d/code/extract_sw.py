#!/usr/bin/env python3
"""extract_sw.py - extract the Stormwind ADT tiles and WMOs from the local CASC.

  python extract_sw.py --help
  python extract_sw.py [--wdt 775971] [--raw DIR] [--out DIR]

Writes raw/azeroth.wdt, raw/azeroth_<x>_<y>[_obj0|_obj1].adt, raw/stormwind.wmo,
raw/stormwind_<nnn>.wmo, raw/wmo_<fdid>/ for other WMOs placed in the city,
and out/extract_manifest.json + out/extract.log. Read-only on the game.
"""
import argparse
import ctypes
import json
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import casc_read  # noqa: E402

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIGIN = 17066.666666
# city bounds in world coords (x north, y west)
CITY_X = (-9160.0, -7990.0)
CITY_Y = (-20.0, 1730.0)


def low_priority():
    try:
        k = ctypes.windll.kernel32
        k.SetPriorityClass(k.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


def chunks(d, start=0):
    """yield (id_as_read_forward, offset_of_data, size)"""
    p = start
    n = len(d)
    while p + 8 <= n:
        cid = d[p:p + 4][::-1].decode("latin-1")
        sz = struct.unpack("<I", d[p + 4:p + 8])[0]
        yield cid, p + 8, sz
        p += 8 + sz


def chunk_list(d, start=0):
    out = []
    p = start
    ok = True
    for cid, off, sz in chunks(d, start):
        if off + sz > len(d) or not cid.isalnum():
            ok = False
            break
        out.append((cid, off, sz))
        p = off + sz
    if p != len(d):
        ok = False
    return out, ok


def get_chunk(d, name, start=0):
    for cid, off, sz in chunks(d, start):
        if cid == name:
            return d[off:off + sz]
    return None


def parse_modf(d):
    """obj0 ADT -> list of placements (world coords)."""
    names = {}
    mwmo = get_chunk(d, "MWMO")
    mwid = get_chunk(d, "MWID")
    if mwmo and mwid:
        offs = struct.unpack("<%dI" % (len(mwid) // 4), mwid)
        for i, o in enumerate(offs):
            e = mwmo.find(b"\x00", o)
            names[i] = mwmo[o:e].decode("latin-1")
    modf = get_chunk(d, "MODF")
    out = []
    if not modf:
        return out
    for i in range(len(modf) // 64):
        r = modf[i * 64:(i + 1) * 64]
        nameid, uid = struct.unpack("<II", r[0:8])
        pos = struct.unpack("<3f", r[8:20])
        rot = struct.unpack("<3f", r[20:32])
        ext = struct.unpack("<6f", r[32:56])
        flags, dset, nset, scale = struct.unpack("<HHHH", r[56:64])
        is_fdid = bool(flags & 0x8)
        # placement space: pos[0] -> world y, pos[1] -> z, pos[2] -> world x
        wx = ORIGIN - pos[2]
        wy = ORIGIN - pos[0]
        wz = pos[1]
        xs = sorted([ORIGIN - ext[2], ORIGIN - ext[5]])
        ys = sorted([ORIGIN - ext[0], ORIGIN - ext[3]])
        zs = sorted([ext[1], ext[4]])
        out.append({
            "nameId": nameid, "fdid": nameid if is_fdid else None,
            "name": None if is_fdid else names.get(nameid),
            "uniqueId": uid, "pos_raw": pos, "rot": rot, "flags": flags,
            "doodadSet": dset, "nameSet": nset, "scale": scale,
            "world": [wx, wy, wz],
            "ext_world": {"x": xs, "y": ys, "z": zs},
        })
    return out


def overlaps(e, xr, yr):
    return e["x"][1] >= xr[0] and e["x"][0] <= xr[1] and e["y"][1] >= yr[0] and e["y"][0] <= yr[1]


class Extractor(object):
    def __init__(self, raw, out, logf):
        self.raw = raw
        self.out = out
        self.logf = logf
        self.cs = casc_read.Casc(log=self.log)
        self.files = []
        self.failures = []

    def log(self, s):
        line = time.strftime("%H:%M:%S ") + s
        print(line)
        self.logf.write(line + "\n")
        self.logf.flush()

    def fetch(self, fdid, relpath, expect=None):
        path = os.path.join(self.raw, relpath)
        try:
            data = self.cs.get(fdid)
        except Exception as ex:
            self.failures.append({"fdid": fdid, "path": relpath, "error": str(ex)})
            self.log("FAIL %s fdid %d: %s" % (relpath, fdid, ex))
            return None
        enc = self.cs.last_blte.encrypted_chunks if self.cs.last_blte else 0
        cl, ok = chunk_list(data)
        ids = [c[0] for c in cl]
        first_ok = (not expect) or (ids[:len(expect)] == list(expect))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        rec = {"fdid": fdid, "path": relpath, "size": len(data), "chunks_ok": ok,
               "first_chunks": ids[:6], "n_chunks": len(ids), "expect_ok": first_ok,
               "encrypted_chunks": enc}
        self.files.append(rec)
        flag = "" if (ok and first_ok and not enc) else "  <-- CHECK"
        self.log("ok %s fdid %d %d bytes chunks %s%s" % (relpath, fdid, len(data), ",".join(ids[:5]), flag))
        if not (ok and first_ok) or enc:
            self.failures.append({"fdid": fdid, "path": relpath,
                                  "error": "chunk check ok=%s expect_ok=%s encrypted=%d" % (ok, first_ok, enc)})
        return data

    def fetch_wmo(self, fdid, prefix, subdir=""):
        root = self.fetch(fdid, os.path.join(subdir, prefix + ".wmo"), ("MVER", "MOHD"))
        if root is None:
            return None
        mohd = get_chunk(root, "MOHD")
        ntex, ngroups, nportals = struct.unpack("<III", mohd[0:12])
        wmoid = struct.unpack("<I", mohd[0x20:0x24])[0] if len(mohd) >= 0x24 else None
        gfid = get_chunk(root, "GFID")
        gids = list(struct.unpack("<%dI" % (len(gfid) // 4), gfid)) if gfid else []
        info = {"fdid": fdid, "prefix": prefix, "subdir": subdir, "nGroups": ngroups,
                "nPortals": nportals, "wmoID": wmoid, "gfid_count": len(gids),
                "groups": [], "group_fail": 0}
        self.log("wmo %d: nGroups %d nPortals %d GFID entries %d" % (fdid, ngroups, nportals, len(gids)))
        for i in range(len(gids)):
            g = gids[i]
            if g == 0:
                continue
            if i < ngroups:
                name = "%s_%03d.wmo" % (prefix, i)
            else:
                name = "%s_lod%d_%03d.wmo" % (prefix, i // ngroups, i % ngroups)
            d = self.fetch(g, os.path.join(subdir, name), ("MVER", "MOGP"))
            if d is None:
                info["group_fail"] += 1
            info["groups"].append({"index": i, "fdid": g, "file": name, "ok": d is not None})
        return info


def main(argv=None):
    ap = argparse.ArgumentParser(description="Extract Stormwind ADTs and WMOs from local CASC (read-only).")
    ap.add_argument("--wdt", type=int, default=775971, help="fileDataID of azeroth.wdt")
    ap.add_argument("--raw", default=os.path.join(BASE, "raw"))
    ap.add_argument("--out", default=os.path.join(BASE, "out"))
    ap.add_argument("--tx", default="28-32", help="tile x range")
    ap.add_argument("--ty", default="46-49", help="tile y range")
    a = ap.parse_args(argv)
    low_priority()
    os.makedirs(a.raw, exist_ok=True)
    os.makedirs(a.out, exist_ok=True)
    logf = open(os.path.join(a.out, "extract.log"), "a", encoding="utf-8")
    ex = Extractor(a.raw, a.out, logf)
    man = {"wdt_fdid": a.wdt, "tiles": {}, "placements": [], "wmos": []}

    wdt = ex.fetch(a.wdt, "azeroth.wdt", ("MVER", "MPHD", "MAIN"))
    if wdt is None:
        return 2
    ids = [c[0] for c in chunk_list(wdt)[0]]
    man["wdt_chunks"] = ids
    maid = get_chunk(wdt, "MAID")
    if not maid:
        ex.log("no MAID chunk in WDT")
        return 2
    n = len(maid) // 4
    per = n // 4096
    vals = struct.unpack("<%dI" % n, maid)
    ex.log("MAID: %d uint32 = %d per tile" % (n, per))
    x0, x1 = [int(v) for v in a.tx.split("-")]
    y0, y1 = [int(v) for v in a.ty.split("-")]
    placements = {}
    for ty in range(y0, y1 + 1):
        for tx in range(x0, x1 + 1):
            base = (ty * 64 + tx) * per
            rec = vals[base:base + per]
            man["tiles"]["%d_%d" % (tx, ty)] = list(rec)
            nm = "azeroth_%d_%d" % (tx, ty)
            if rec[0] == 0:
                ex.log("tile %s has no root ADT" % nm)
                continue
            ex.fetch(rec[0], nm + ".adt", ("MVER", "MHDR"))
            o0 = ex.fetch(rec[1], nm + "_obj0.adt", ("MVER",)) if rec[1] else None
            if rec[2]:
                ex.fetch(rec[2], nm + "_obj1.adt", ("MVER",))
            if o0:
                for p in parse_modf(o0):
                    key = p["uniqueId"]
                    p["tile"] = nm
                    if key not in placements:
                        placements[key] = p
    plist = sorted(placements.values(), key=lambda p: p["uniqueId"])
    city = [p for p in plist if overlaps(p["ext_world"], CITY_X, CITY_Y)]
    ex.log("unique WMO placements in tiles: %d, overlapping city bounds: %d" % (len(plist), len(city)))
    # group count per wmo fdid
    seen = {}
    for p in city:
        f = p["fdid"]
        if f is None:
            ex.log("placement %d uses name %s (no fdid)" % (p["uniqueId"], p["name"]))
            continue
        if f in seen:
            continue
        try:
            root = ex.cs.get(f)
            mohd = get_chunk(root, "MOHD")
            seen[f] = struct.unpack("<I", mohd[4:8])[0]
        except Exception as e:
            seen[f] = -1
            ex.log("cannot read wmo %d: %s" % (f, e))
    for p in city:
        p["nGroups"] = seen.get(p["fdid"])
    target = [p for p in city if overlaps(p["ext_world"], (-8900, -8700), (500, 800))]
    target.sort(key=lambda p: -(p["nGroups"] or 0))
    if not target:
        ex.log("no WMO placement covers the core city box")
        sw = None
    else:
        sw = target[0]
        ex.log("Stormwind WMO: fdid %s uid %d groups %s world %s" % (
            sw["fdid"], sw["uniqueId"], sw["nGroups"], sw["world"]))
    man["placements"] = city
    man["stormwind_placement_uid"] = sw["uniqueId"] if sw else None
    done = set()
    if sw:
        info = ex.fetch_wmo(sw["fdid"], "stormwind")
        info["role"] = "stormwind"
        man["wmos"].append(info)
        done.add(sw["fdid"])
    for p in city:
        f = p["fdid"]
        if f is None or f in done or seen.get(f, -1) < 0:
            continue
        done.add(f)
        info = ex.fetch_wmo(f, "wmo_%d" % f, "wmo_%d" % f)
        if info:
            info["role"] = "other"
            man["wmos"].append(info)
    man["files"] = ex.files
    man["failures"] = ex.failures
    with open(os.path.join(a.out, "extract_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, indent=1)
    ex.log("done: %d files, %d failures" % (len(ex.files), len(ex.failures)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
