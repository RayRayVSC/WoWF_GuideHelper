#!/usr/bin/env python3
"""casc_read.py - small pure-Python reader for a local CASC (WoW) storage.

Read-only. Library + CLI.

  python casc_read.py --help
  python casc_read.py info
  python casc_read.py get <fileDataID> [-o out.bin]
  python casc_read.py ckey <contentKeyHex> [-o out.bin]

Steps: .build.info -> build config -> local *.idx (ekey -> archive/offset)
-> data.NNN (30-byte header + BLTE) -> encoding (ckey -> ekey)
-> root MFST (fileDataID -> ckey).
"""
import argparse
import bisect
import glob
import hashlib
import os
import pickle
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(HERE, "..", "..", "..", "wowhelper"))
import navhome  # noqa: E402

DEFAULT_GAME = navhome.install_dir().replace("\\", "/")      # "" when nobody knows the game's folder
DEFAULT_CACHE = os.path.join(os.path.dirname(HERE), "cache")

LOCALE_ENUS = 0x2
LOCALE_ZHTW = 0x100
LOCALE_ENGB = 0x200


class CascError(Exception):
    pass


# ---------------------------------------------------------------- BLTE
class BlteResult(object):
    def __init__(self):
        self.data = b""
        self.encrypted_chunks = 0
        self.total_chunks = 0
        self.notes = []


def blte_decode(blob, result=None):
    """Decode a BLTE stream. Encrypted chunks become zeros (reported)."""
    if result is None:
        result = BlteResult()
    if blob[:4] != b"BLTE":
        raise CascError("not a BLTE stream (magic %r)" % blob[:4])
    hsize = struct.unpack(">I", blob[4:8])[0]
    out = []
    if hsize == 0:
        chunks = [(len(blob) - 8, None, None)]
        pos = 8
    else:
        flags = blob[8]
        count = struct.unpack(">I", b"\x00" + blob[9:12])[0]
        if flags != 0x0F:
            result.notes.append("BLTE table flags 0x%02x" % flags)
        chunks = []
        p = 12
        for _ in range(count):
            csize, dsize = struct.unpack(">II", blob[p:p + 8])
            md5 = blob[p + 8:p + 24]
            chunks.append((csize, dsize, md5))
            p += 24
        pos = hsize
    for csize, dsize, md5 in chunks:
        chunk = blob[pos:pos + csize]
        pos += csize
        result.total_chunks += 1
        if len(chunk) < csize:
            raise CascError("BLTE chunk truncated")
        mode = chunk[:1]
        body = chunk[1:]
        if mode == b"N":
            out.append(body)
        elif mode == b"Z":
            out.append(zlib.decompress(body))
        elif mode == b"F":
            sub = blte_decode(body, BlteResult())
            result.encrypted_chunks += sub.encrypted_chunks
            out.append(sub.data)
        elif mode == b"E":
            result.encrypted_chunks += 1
            n = dsize if dsize is not None else 0
            try:
                klen = body[0]
                kname = body[1:1 + klen][::-1].hex()
            except Exception:
                kname = "?"
            result.notes.append("encrypted chunk key %s -> %d zero bytes" % (kname, n))
            out.append(b"\x00" * n)
        else:
            raise CascError("unknown BLTE chunk mode %r" % mode)
    result.data = b"".join(out)
    return result


# ---------------------------------------------------------------- storage
def build_info(game):
    """The line of .build.info for the edition in the folder navhome.CLIENT. Several editions of the game can share one
    folder and that file, each with a line of its own; the edition's folder says in .flavor.info which one it is."""
    def rows(*parts):
        with open(os.path.join(game, *parts), "r", encoding="utf-8") as f:
            lines = [l.rstrip("\r\n") for l in f if l.strip()]
        heads = [h.split("!")[0] for h in lines[0].split("|")]
        return [dict(zip(heads, l.split("|"))) for l in lines[1:]]
    found = rows(".build.info")
    act = [r for r in found if r.get("Active") == "1"] or found
    try:
        own = rows(navhome.CLIENT, ".flavor.info")[0].get("Product Flavor")
    except (OSError, IndexError):
        own = None
    return ([r for r in act if r.get("Product") == own] or act)[0]


class Casc(object):
    def __init__(self, game=DEFAULT_GAME, cache=DEFAULT_CACHE, log=None):
        if not game:
            raise SystemExit("casc_read: where is the game? Give --game <folder>, or " + navhome.NO_GAME)
        self.game = game
        self.cache = cache
        self.log = log or (lambda s: None)
        self.data_dir = os.path.join(game, "Data", "data")
        self._files = {}
        self.build_info = self._read_build_info()
        self.build_key = self.build_info["Build Key"]
        self.build_config = self._read_config(self.build_key)
        self.index = {}
        self.idx_files = []
        self._load_indices()
        self._enc_pages = None
        self._root = None
        self.last_blte = None

    # ---- config
    def _read_build_info(self):
        return build_info(self.game)

    def _read_config(self, key):
        path = os.path.join(self.game, "Data", "config", key[0:2], key[2:4], key)
        cfg = {}
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip().split()
        return cfg

    # ---- local indices
    def _load_indices(self):
        best = {}
        for p in glob.glob(os.path.join(self.data_dir, "*.idx")):
            name = os.path.basename(p)
            if len(name) != 14:
                continue
            bucket = int(name[0:2], 16)
            ver = int(name[2:10], 16)
            if bucket not in best or ver > best[bucket][0]:
                best[bucket] = (ver, p)
        for bucket in sorted(best):
            self._parse_idx(best[bucket][1])
            self.idx_files.append(best[bucket][1])
        self.log("index: %d files, %d entries" % (len(self.idx_files), len(self.index)))

    def _parse_idx(self, path):
        with open(path, "rb") as f:
            d = f.read()
        hhs, _hh = struct.unpack("<II", d[0:8])
        (ver, bucket, extra, spanSize, spanOffs, keySize, offBits) = struct.unpack(
            "<HBBBBBB", d[8:16])
        if (ver, spanSize, spanOffs, keySize, offBits) != (7, 4, 5, 9, 30):
            raise CascError("unexpected idx header in %s: %r" % (
                path, (ver, spanSize, spanOffs, keySize, offBits)))
        p = 8 + hhs
        p = (p + 15) & ~15
        esize, _eh = struct.unpack("<II", d[p:p + 8])
        p += 8
        ent = keySize + spanOffs + spanSize
        idx = self.index
        end = p + esize
        mask = (1 << offBits) - 1
        while p + ent <= end:
            k = d[p:p + 9]
            v = int.from_bytes(d[p + 9:p + 14], "big")
            sz = struct.unpack("<I", d[p + 14:p + 18])[0]
            if k not in idx:
                idx[k] = (v >> offBits, v & mask, sz)
            p += ent

    # ---- raw read
    def _fh(self, archive):
        f = self._files.get(archive)
        if f is None:
            f = open(os.path.join(self.data_dir, "data.%03d" % archive), "rb")
            self._files[archive] = f
        return f

    def read_ekey(self, ekey):
        """ekey: bytes (>=9). Returns decoded bytes (BlteResult in self.last_blte)."""
        loc = self.index.get(ekey[:9])
        if loc is None:
            raise CascError("ekey %s not in local indices" % ekey.hex())
        arc, off, size = loc
        f = self._fh(arc)
        f.seek(off)
        blob = f.read(size)
        if len(blob) < size:
            raise CascError("short read in data.%03d" % arc)
        hdr = blob[:30]
        hsz = struct.unpack("<I", hdr[16:20])[0]
        if hdr[0:16][::-1][:9] != ekey[:9]:
            # header holds the reversed ekey; keep going but note it
            pass
        if hsz != size:
            pass
        res = blte_decode(blob[30:])
        self.last_blte = res
        return res.data

    # ---- encoding
    def _load_encoding(self):
        if self._enc_pages is not None:
            return
        ckey, ekey = self.build_config["encoding"][:2]
        cpath = os.path.join(self.cache, "encoding_%s.bin" % ckey)
        if os.path.exists(cpath):
            with open(cpath, "rb") as f:
                d = f.read()
        else:
            self.log("decoding encoding file %s" % ekey)
            d = self.read_ekey(bytes.fromhex(ekey))
            if hashlib.md5(d).hexdigest() != ckey:
                self.log("WARNING encoding md5 mismatch")
            os.makedirs(self.cache, exist_ok=True)
            with open(cpath, "wb") as f:
                f.write(d)
        if d[:2] != b"EN":
            raise CascError("encoding magic %r" % d[:2])
        (ver, cks, eks, cpkb, epkb, cpc, epc, _u, espec) = struct.unpack(">BBBHHIIBI", d[2:22])
        p = 22 + espec
        firsts = []
        for i in range(cpc):
            firsts.append(d[p:p + cks])
            p += cks + 16
        pstart = p
        self._enc = (d, cks, eks, cpkb * 1024, pstart, firsts)
        self._enc_pages = True
        self.log("encoding: %d ckey pages" % cpc)

    def ckey_to_ekey(self, ckey):
        self._load_encoding()
        d, cks, eks, psz, pstart, firsts = self._enc
        i = bisect.bisect_right(firsts, ckey) - 1
        if i < 0:
            return None
        p = pstart + i * psz
        end = p + psz
        while p < end:
            n = d[p]
            if n == 0:
                break
            k = d[p + 6:p + 6 + cks]
            if k == ckey:
                return d[p + 6 + cks:p + 6 + cks + eks]
            p += 6 + cks + n * eks
        return None

    def read_ckey(self, ckey):
        ek = self.ckey_to_ekey(ckey)
        if ek is None:
            raise CascError("ckey %s not in encoding" % ckey.hex())
        return self.read_ekey(ek)

    # ---- root
    def _load_root(self):
        if self._root is not None:
            return
        rck = self.build_config["root"][0]
        cpath = os.path.join(self.cache, "root_map_%s.pkl" % rck)
        if os.path.exists(cpath):
            with open(cpath, "rb") as f:
                self._root, self.root_info = pickle.load(f)
            return
        d = self.read_ckey(bytes.fromhex(rck))
        self._root, self.root_info = parse_root(d)
        os.makedirs(self.cache, exist_ok=True)
        with open(cpath, "wb") as f:
            pickle.dump((self._root, self.root_info), f, protocol=4)
        self.log("root: %r" % (self.root_info,))

    def fdid_to_ckey(self, fdid):
        self._load_root()
        return self._root.get(fdid)

    def get(self, fdid):
        ck = self.fdid_to_ckey(fdid)
        if ck is None:
            raise CascError("fileDataID %d not in root (for enUS/zhTW/all)" % fdid)
        return self.read_ckey(ck)


def parse_root(d):
    """Modern MFST root -> ({fdid: ckey}, info). Picks blocks whose locale
    includes enUS or zhTW (or all); within a matching block the first
    block wins, low-violence blocks are used only to fill gaps."""
    magic = d[:4]
    if magic != b"TSFM":
        raise CascError("root magic %r (legacy root not supported)" % magic)
    a, b = struct.unpack("<II", d[4:12])
    if a < 100 and b in (1, 2):
        hsize, version = a, b
        total, named = struct.unpack("<II", d[12:20])
        p = hsize
    else:
        version = 0
        total, named = a, b
        p = 12
    allow_unnamed = total != named
    m = {}
    gap = {}
    blocks = 0
    used = 0
    n_d = len(d)
    want = LOCALE_ENUS | LOCALE_ZHTW
    while p < n_d:
        if version == 2:
            n, loc, f1, f2 = struct.unpack("<IIII", d[p:p + 16])
            f3 = d[p + 16]
            cflags = f1 | f2 | (f3 << 17)
            p += 17
        else:
            n, cflags, loc = struct.unpack("<III", d[p:p + 12])
            p += 12
        blocks += 1
        deltas = struct.unpack("<%di" % n, d[p:p + 4 * n])
        p += 4 * n
        ck0 = p
        p += 16 * n
        if not (allow_unnamed and (cflags & 0x10000000)):
            p += 8 * n
        if not (loc & want) and loc != 0xFFFFFFFF:
            continue
        used += 1
        target = gap if (cflags & 0x80) else m  # 0x80 = low violence
        fid = -1
        for i in range(n):
            fid = fid + 1 + deltas[i]
            if fid not in target:
                target[fid] = d[ck0 + 16 * i:ck0 + 16 * i + 16]
    for k, v in gap.items():
        if k not in m:
            m[k] = v
    info = {"version": version, "total": total, "named": named,
            "blocks": blocks, "blocks_used": used, "fdids": len(m)}
    return m, info


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read files from a local CASC storage (read-only).")
    ap.add_argument("--game", default=DEFAULT_GAME)
    ap.add_argument("--cache", default=DEFAULT_CACHE)
    sp = ap.add_subparsers(dest="cmd")
    sp.add_parser("info", help="print build info and table sizes")
    g = sp.add_parser("get", help="extract by fileDataID")
    g.add_argument("fdid", type=int)
    g.add_argument("-o", "--out")
    c = sp.add_parser("ckey", help="extract by content key (hex)")
    c.add_argument("key")
    c.add_argument("-o", "--out")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    cs = Casc(a.game, a.cache, log=lambda s: sys.stderr.write(s + "\n"))
    if a.cmd == "info":
        print("build key", cs.build_key, "version", cs.build_info.get("Version"))
        print("idx files", len(cs.idx_files), "entries", len(cs.index))
        cs._load_root()
        print("root", cs.root_info)
        return 0
    data = cs.get(a.fdid) if a.cmd == "get" else cs.read_ckey(bytes.fromhex(a.key))
    if cs.last_blte and cs.last_blte.encrypted_chunks:
        sys.stderr.write("WARNING %d encrypted chunks zero-filled\n" % cs.last_blte.encrypted_chunks)
    if a.out:
        with open(a.out, "wb") as f:
            f.write(data)
        print("wrote %d bytes to %s" % (len(data), a.out))
    else:
        print("%d bytes, head %s" % (len(data), data[:16].hex()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
