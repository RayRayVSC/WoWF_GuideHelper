#!/usr/bin/env python3
"""wmo_geom.py - WMO / ADT geometry reader for the Stormwind 3D map.

Library + CLI.  Reads extracted game files (WMO root + group files, ADT
root + _obj0 files) and writes world-space collision geometry.

Commands
  build     scan a raw folder, build out/stormwind_collision.npz,
            out/terrain.npz, out/portals.tsv, out/doodads.tsv,
            out/geom_report.md
  inspect   print the chunk list of one file
  --selftest  unit tests on synthetic chunk data

Coordinates
  World: x north, y west, z up (yards).
  Map percent of Stormwind (uiMap 1453):
    mapX = (1722.9166 - wy) / 1737.4999 * 100
    mapY = (-7995.8333 - wx) / 1158.3333 * 100
  WMO files: local frame, z up.
  MODF placement frame: world x = K - pos.z, world y = K - pos.x,
  world z = pos.y with K = 17066.666 (documented); the rotation
  convention is chosen by an NPC floor test (see search_convention).

ASCII source, Python 3.10, numpy only.
"""
import argparse
import ctypes
import itertools
import json
import math
import os
import struct
import sys
import time

import numpy as np

K_ORIGIN = 17066.666666
TILE = 533.3333333
CHUNK = TILE / 16.0
UNIT = CHUNK / 8.0

MOPY_DETAIL = 0x04
MOPY_COLLISION = 0x08
MOPY_RENDER = 0x20

GRP_OUTDOOR = 0x8
GRP_LIQUID = 0x1000
GRP_INDOOR = 0x2000

LOG_FH = None


def log(msg):
    line = time.strftime('%H:%M:%S ') + msg
    print(line, flush=True)
    if LOG_FH is not None:
        LOG_FH.write(line + '\n')
        LOG_FH.flush()


def low_priority():
    try:
        k = ctypes.windll.kernel32
        k.SetPriorityClass(k.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


def world_to_map(wx, wy):
    mx = (1722.9166 - np.asarray(wy)) / 1737.4999 * 100.0
    my = (-7995.8333 - np.asarray(wx)) / 1158.3333 * 100.0
    return mx, my


# ---------------------------------------------------------------- chunks

def iter_chunks(buf, start=0, end=None):
    """Yield (magic, data_offset, size).  Magic is returned in reading
    order (files store it reversed: 'REVM' -> 'MVER')."""
    if end is None:
        end = len(buf)
    pos = start
    while pos + 8 <= end:
        raw = bytes(buf[pos:pos + 4])
        size = struct.unpack_from('<I', buf, pos + 4)[0]
        magic = raw[::-1].decode('latin1')
        if pos + 8 + size > end:
            size = end - pos - 8
        yield magic, pos + 8, size
        pos += 8 + size


def chunk_map(buf, start=0, end=None):
    out = {}
    for m, o, s in iter_chunks(buf, start, end):
        out.setdefault(m, []).append((o, s))
    return out


def first(cm, name):
    v = cm.get(name)
    return v[0] if v else None


def read_strings(buf, off, size):
    """Zero-terminated string block -> {offset: string}."""
    out = {}
    blk = bytes(buf[off:off + size])
    i = 0
    while i < len(blk):
        j = blk.find(b'\0', i)
        if j < 0:
            j = len(blk)
        if j > i:
            out[i] = blk[i:j].decode('latin1')
        i = j + 1
    return out


def sniff(path):
    """Classify a file by its leading chunks."""
    try:
        with open(path, 'rb') as f:
            head = f.read(64)
    except OSError:
        return None
    if len(head) < 16:
        return None
    m1 = head[0:4][::-1]
    if m1 != b'MVER':
        return None
    s1 = struct.unpack_from('<I', head, 4)[0]
    p = 8 + s1
    if p + 4 > len(head):
        return None
    m2 = head[p:p + 4][::-1].decode('latin1')
    if m2 == 'MOHD' or m2 == 'MOMO':
        return 'wmo_root'
    if m2 == 'MOGP':
        return 'wmo_group'
    if m2 == 'MHDR':
        return 'adt_root'
    if m2 in ('MMDX', 'MMID', 'MWMO', 'MWID', 'MDDF', 'MODF'):
        return 'adt_obj'
    if m2 in ('MLDD', 'MLDX', 'MLMD', 'MLMX', 'MLFD'):
        return 'adt_obj1'
    if m2 in ('MAMP', 'MTEX', 'MDID', 'MHID', 'MCNK'):
        return 'adt_tex'
    if m2 == 'MPHD':
        return 'wdt'
    return 'other:' + m2


# ---------------------------------------------------------------- WMO root

class WmoRoot(object):
    def __init__(self, path=None, buf=None):
        self.path = path
        if buf is None:
            with open(path, 'rb') as f:
                buf = f.read()
        self.buf = buf
        self.parse()

    def parse(self):
        b = self.buf
        cm = chunk_map(b)
        if 'MOMO' in cm:   # alpha style container, unlikely
            o, s = cm['MOMO'][0]
            cm = chunk_map(b, o, o + s)
        self.chunks = sorted(cm.keys())
        o, s = first(cm, 'MOHD')
        (self.n_textures, self.n_groups, self.n_portals, self.n_lights,
         self.n_doodad_names, self.n_doodad_defs, self.n_doodad_sets,
         _amb, self.wmo_id) = struct.unpack_from('<9I', b, o)
        self.bbox = struct.unpack_from('<6f', b, o + 36)
        self.mohd_flags, self.num_lod = (0, 0)
        if s >= 64:
            self.mohd_flags, self.num_lod = struct.unpack_from('<HH', b, o + 60)
        # group names
        self.group_names_blk = {}
        c = first(cm, 'MOGN')
        if c:
            self.group_names_blk = read_strings(b, c[0], c[1])
        # group infos
        self.groups = []
        c = first(cm, 'MOGI')
        if c:
            n = c[1] // 32
            for i in range(n):
                fl, x0, y0, z0, x1, y1, z1, no = struct.unpack_from(
                    '<I6fi', b, c[0] + 32 * i)
                self.groups.append({
                    'flags': fl, 'bbox': (x0, y0, z0, x1, y1, z1),
                    'name_ofs': no,
                    'name': self.group_names_blk.get(no, '') if no >= 0 else ''})
        # portals
        self.portal_verts = np.zeros((0, 3), np.float32)
        c = first(cm, 'MOPV')
        if c:
            self.portal_verts = np.frombuffer(
                b, np.float32, c[1] // 4, c[0]).reshape(-1, 3).copy()
        self.portals = []
        c = first(cm, 'MOPT')
        if c:
            for i in range(c[1] // 20):
                sv, cnt, a, bb, cc, d = struct.unpack_from(
                    '<HH4f', b, c[0] + 20 * i)
                self.portals.append({'start': sv, 'count': cnt,
                                     'normal': (a, bb, cc), 'dist': d})
        self.portal_refs = []
        c = first(cm, 'MOPR')
        if c:
            for i in range(c[1] // 8):
                pi, gi, side, _f = struct.unpack_from('<HHhH', b, c[0] + 8 * i)
                self.portal_refs.append({'portal': pi, 'group': gi,
                                         'side': side})
        # doodads
        self.doodad_sets = []
        c = first(cm, 'MODS')
        if c:
            for i in range(c[1] // 32):
                nm = bytes(b[c[0] + 32 * i:c[0] + 32 * i + 20]).split(
                    b'\0')[0].decode('latin1')
                st, cnt = struct.unpack_from('<II', b, c[0] + 32 * i + 20)
                self.doodad_sets.append({'name': nm, 'start': st,
                                         'count': cnt})
        self.doodad_names = {}
        c = first(cm, 'MODN')
        if c:
            self.doodad_names = read_strings(b, c[0], c[1])
        self.doodad_ids = []
        c = first(cm, 'MODI')
        if c:
            self.doodad_ids = list(struct.unpack_from(
                '<%dI' % (c[1] // 4), b, c[0]))
        self.doodads = []
        c = first(cm, 'MODD')
        if c:
            for i in range(c[1] // 40):
                (ni, px, py, pz, qx, qy, qz, qw, sc,
                 col) = struct.unpack_from('<I3f4ffI', b, c[0] + 40 * i)
                ofs = ni & 0xFFFFFF
                name = self.doodad_names.get(ofs, '')
                fdid = 0
                if not name and self.doodad_ids:
                    if ofs < len(self.doodad_ids):
                        fdid = self.doodad_ids[ofs]
                self.doodads.append({
                    'index': i, 'name_ofs': ofs, 'flags': ni >> 24,
                    'name': name, 'fdid': fdid, 'pos': (px, py, pz),
                    'quat': (qx, qy, qz, qw), 'scale': sc})
        self.gfid = []
        c = first(cm, 'GFID')
        if c:
            self.gfid = list(struct.unpack_from('<%dI' % (c[1] // 4),
                                                b, c[0]))

    def group_name(self, gi):
        if 0 <= gi < len(self.groups):
            return self.groups[gi]['name']
        return ''

    def doodad_set_of(self, di):
        for si, s in enumerate(self.doodad_sets):
            if s['start'] <= di < s['start'] + s['count']:
                return si
        return -1


# ---------------------------------------------------------------- WMO group

class WmoGroup(object):
    def __init__(self, path=None, buf=None):
        self.path = path
        if buf is None:
            with open(path, 'rb') as f:
                buf = f.read()
        self.buf = buf
        self.parse()

    def parse(self):
        b = self.buf
        cm = chunk_map(b)
        o, s = first(cm, 'MOGP')
        (self.name_ofs, self.desc_ofs, self.flags) = struct.unpack_from(
            '<III', b, o)
        self.bbox = struct.unpack_from('<6f', b, o + 12)
        (self.portal_start, self.portal_count, _tb, _ib, _eb,
         _pd) = struct.unpack_from('<6H', b, o + 36)
        self.group_liquid, self.unique_id = struct.unpack_from(
            '<II', b, o + 52)
        sub = chunk_map(b, o + 68, o + s)
        self.subchunks = sorted(sub.keys())
        # triangle flags / materials
        self.tri_flags = None
        self.tri_mat = None
        c = first(sub, 'MOPY')
        if c:
            a = np.frombuffer(b, np.uint8, c[1], c[0]).reshape(-1, 2)
            self.tri_flags = a[:, 0].astype(np.uint16)
            self.tri_mat = a[:, 1].astype(np.uint16)
        else:
            c = first(sub, 'MPY2')
            if c:
                a = np.frombuffer(b, np.uint16, c[1] // 2, c[0]).reshape(-1, 2)
                self.tri_flags = a[:, 0].astype(np.uint16)
                self.tri_mat = a[:, 1].astype(np.uint16)
        c = first(sub, 'MOVI')
        if c:
            idx = np.frombuffer(b, np.uint16, c[1] // 2, c[0]).astype(np.int32)
        else:
            c = first(sub, 'MOVX')
            idx = (np.frombuffer(b, np.uint32, c[1] // 4, c[0]).astype(np.int32)
                   if c else np.zeros(0, np.int32))
        self.tris = idx[:len(idx) // 3 * 3].reshape(-1, 3)
        c = first(sub, 'MOVT')
        self.verts = (np.frombuffer(b, np.float32, c[1] // 4, c[0])
                      .reshape(-1, 3).copy() if c
                      else np.zeros((0, 3), np.float32))
        n = len(self.tris)
        if self.tri_flags is None or len(self.tri_flags) != n:
            # no MOPY: treat everything as collidable render geometry
            tf = np.full(n, MOPY_RENDER, np.uint16)
            tm = np.zeros(n, np.uint16)
            if self.tri_flags is not None:
                m = min(n, len(self.tri_flags))
                tf[:m] = self.tri_flags[:m]
                tm[:m] = self.tri_mat[:m]
            self.tri_flags, self.tri_mat = tf, tm
        self.has_mliq = 'MLIQ' in sub
        self.liq_verts = np.zeros((0, 3), np.float32)
        self.liq_tris = np.zeros((0, 3), np.int32)
        if self.has_mliq:
            self.parse_mliq(b, *first(sub, 'MLIQ'))

    def parse_mliq(self, b, o, s):
        if s < 30:
            return
        xv, yv, xt, yt = struct.unpack_from('<4i', b, o)
        bx, by, bz = struct.unpack_from('<3f', b, o + 16)
        nv = xv * yv
        if xv <= 0 or yv <= 0 or 30 + nv * 8 > s:
            return
        h = np.frombuffer(b, np.float32, nv * 2, o + 30).reshape(-1, 2)[:, 1]
        ii, jj = np.meshgrid(np.arange(xv), np.arange(yv))
        v = np.stack([bx + ii.ravel() * UNIT, by + jj.ravel() * UNIT,
                      h.astype(np.float64)], 1).astype(np.float32)
        to = o + 30 + nv * 8
        nt = xt * yt
        fl = (np.frombuffer(b, np.uint8, nt, to) if to + nt <= o + s
              else np.zeros(nt, np.uint8))
        tris = []
        for j in range(yt):
            for i in range(xt):
                if (fl[j * xt + i] & 0x0F) == 0x0F:
                    continue
                a = j * xv + i
                tris.append((a, a + 1, a + xv + 1))
                tris.append((a, a + xv + 1, a + xv))
        self.liq_verts = v
        self.liq_tris = (np.array(tris, np.int32).reshape(-1, 3))

    def collide_mask(self):
        return collide_mask(self.tri_flags)


def collide_mask(flags):
    f = np.asarray(flags)
    return ((f & MOPY_COLLISION) != 0) | (((f & MOPY_RENDER) != 0) &
                                          ((f & MOPY_DETAIL) == 0))


# ---------------------------------------------------------------- ADT

def parse_adt_obj(buf):
    """MODF placements (+ MWMO/MWID names) of an _obj0 or root ADT."""
    cm = chunk_map(buf)
    names = {}
    c = first(cm, 'MWMO')
    if c:
        names = read_strings(buf, c[0], c[1])
    mwid = []
    c = first(cm, 'MWID')
    if c:
        mwid = list(struct.unpack_from('<%dI' % (c[1] // 4), buf, c[0]))
    out = []
    for o, s in cm.get('MODF', []):
        for i in range(s // 64):
            p = o + 64 * i
            nid, uid = struct.unpack_from('<II', buf, p)
            pos = struct.unpack_from('<3f', buf, p + 8)
            rot = struct.unpack_from('<3f', buf, p + 20)
            ext = struct.unpack_from('<6f', buf, p + 32)
            fl, dset, nset, sc = struct.unpack_from('<4H', buf, p + 56)
            ent = {'name_id': nid, 'uid': uid, 'pos': pos, 'rot': rot,
                   'ext': ext, 'flags': fl, 'doodad_set': dset,
                   'name_set': nset,
                   'scale': (sc / 1024.0) if (sc and (fl & 0x4)) else 1.0,
                   'scale_raw': sc, 'fdid': 0, 'path': ''}
            if fl & 0x8:
                ent['fdid'] = nid
            else:
                if nid < len(mwid):
                    ent['path'] = names.get(mwid[nid], '')
                else:
                    ent['path'] = names.get(nid, '')
            out.append(ent)
    return out


def parse_adt_root(buf):
    """Terrain triangles (world coords) of an ADT root file.
    Returns (verts float64 Nx3, tris int32 Mx3, chunk info list)."""
    vs, ts, info = [], [], []
    base = 0
    for m, o, s in iter_chunks(buf):
        if m != 'MCNK' or s < 128:
            continue
        flags, ix, iy = struct.unpack_from('<3I', buf, o)
        holes_lo = struct.unpack_from('<H', buf, o + 0x3C)[0]
        holes_hi = struct.unpack_from('<Q', buf, o + 0x14)[0]
        px, py, pz = struct.unpack_from('<3f', buf, o + 0x68)
        area = struct.unpack_from('<I', buf, o + 0x34)[0]
        sub = chunk_map(buf, o + 128, o + s)
        c = first(sub, 'MCVT')
        if not c or c[1] < 145 * 4:
            continue
        h = np.frombuffer(buf, np.float32, 145, c[0]).astype(np.float64)
        v, t = mcnk_triangles(px, py, pz, h, flags, holes_lo, holes_hi)
        vs.append(v)
        ts.append(t + base)
        base += len(v)
        info.append({'ix': ix, 'iy': iy, 'pos': (px, py, pz),
                     'area': area, 'flags': flags,
                     'n_tris': len(t)})
    if not vs:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int32), info
    return np.vstack(vs), np.vstack(ts).astype(np.int32), info


def mcnk_hole(r, c, flags, lo, hi):
    if flags & 0x10000:
        return bool((hi >> (r * 8 + c)) & 1)
    return bool(lo & (1 << ((r // 2) * 4 + (c // 2))))


def mcnk_triangles(px, py, pz, h, flags=0, holes_lo=0, holes_hi=0):
    """145 heights -> world vertices and 4 triangles per open quad.
    Layout (wow.export ADTExporter): row r of 17, outer rows 9 values,
    inner rows 8; world x = px - row*UNIT/2, world y = py - col*UNIT
    (inner rows shifted by UNIT/2), z = pz + h."""
    v = np.zeros((145, 3))
    idx = 0
    for row in range(17):
        inner = row % 2 == 1
        for col in range(8 if inner else 9):
            wy = py - col * UNIT - (UNIT / 2 if inner else 0.0)
            wx = px - row * UNIT / 2
            v[idx] = (wx, wy, pz + h[idx])
            idx += 1
    t = []
    for r in range(8):
        for c in range(8):
            if mcnk_hole(r, c, flags, holes_lo, holes_hi):
                continue
            tl = r * 17 + c
            tr = tl + 1
            bl = tl + 17
            br = bl + 1
            ce = tl + 9
            t += [(ce, tl, tr), (ce, tr, br), (ce, br, bl), (ce, bl, tl)]
    return v, np.array(t, np.int32).reshape(-1, 3)


# ---------------------------------------------------------------- transforms

def rx(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def ry(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


DOC_CONVENTION = {'pos': 'doc', 'yaw_sign': 1, 'yaw_ofs': 180,
                  'tilt_map': 0, 'sx': 1, 'sy': 1, 'order': 'XYZ',
                  'mirror': 0}


def conv_name(c):
    return ('pos=%s yaw=%s%s rot1%+d tilt=%s sx%+d sy%+d order=%s mirror=%d'
            % (c['pos'], '' if c['yaw_sign'] > 0 else '-',
               '', c['yaw_ofs'],
               'x<-rot2,y<-rot0' if c['tilt_map'] == 0 else 'x<-rot0,y<-rot2',
               c['sx'], c['sy'], c['order'], c['mirror']))


def all_conventions():
    out = []
    for pos, ys, yo, tm, sx, sy, order, mir in itertools.product(
            ('doc', 'swap'), (1, -1), (0, 90, 180, 270), (0, 1),
            (1, -1), (1, -1), ('XYZ', 'ZYX'), (0, 1)):
        out.append({'pos': pos, 'yaw_sign': ys, 'yaw_ofs': yo,
                    'tilt_map': tm, 'sx': sx, 'sy': sy, 'order': order,
                    'mirror': mir})
    return out


def placement_matrix(pl, conv):
    """Return (A 3x3, T 3) so that world = A @ local + T."""
    px, py, pz = pl['pos']
    r0, r1, r2 = [math.radians(a) for a in pl['rot']]
    if conv['pos'] == 'doc':
        T = np.array([K_ORIGIN - pz, K_ORIGIN - px, py])
    else:
        T = np.array([K_ORIGIN - px, K_ORIGIN - pz, py])
    yaw = conv['yaw_sign'] * r1 + math.radians(conv['yaw_ofs'])
    if conv['tilt_map'] == 0:
        ax, ay = conv['sx'] * r2, conv['sy'] * r0
    else:
        ax, ay = conv['sx'] * r0, conv['sy'] * r2
    if conv['order'] == 'XYZ':
        R = rx(ax) @ ry(ay) @ rz(yaw)
    else:
        R = rz(yaw) @ ry(ay) @ rx(ax)
    if conv['mirror']:
        R = R @ np.array([[0, 1, 0], [1, 0, 0], [0, 0, 1]])
    return R * pl['scale'], T


def apply(A, T, v):
    return (np.asarray(v, np.float64) @ A.T) + T


# ---------------------------------------------------------------- spatial

class TriGrid(object):
    """xy grid over a triangle mesh; segment queries."""

    def __init__(self, verts, tris, cell=8.0):
        self.v = np.asarray(verts, np.float64)
        self.t = np.asarray(tris, np.int64)
        self.cell = cell
        n = len(self.t)
        if n == 0:
            self.keys = np.zeros(0, np.int64)
            self.order = np.zeros(0, np.int64)
            return
        p = self.v[self.t]  # n x 3 x 3
        mn = np.floor(p[:, :, :2].min(1) / cell).astype(np.int64)
        mx = np.floor(p[:, :, :2].max(1) / cell).astype(np.int64)
        nx = mx[:, 0] - mn[:, 0] + 1
        ny = mx[:, 1] - mn[:, 1] + 1
        cnt = nx * ny
        tot = int(cnt.sum())
        tid = np.repeat(np.arange(n), cnt)
        st = np.repeat(np.cumsum(cnt) - cnt, cnt)
        k = np.arange(tot) - st
        nxr = nx[tid]
        cx = mn[tid, 0] + k % nxr
        cy = mn[tid, 1] + k // nxr
        keys = cx * 1000003 + cy
        o = np.argsort(keys, kind='stable')
        self.keys = keys[o]
        self.order = tid[o]
        self.p = p

    def cand(self, xmin, ymin, xmax, ymax):
        c = self.cell
        res = []
        for cx in range(int(math.floor(xmin / c)), int(math.floor(xmax / c)) + 1):
            for cy in range(int(math.floor(ymin / c)),
                            int(math.floor(ymax / c)) + 1):
                key = cx * 1000003 + cy
                a = np.searchsorted(self.keys, key, 'left')
                b = np.searchsorted(self.keys, key, 'right')
                if b > a:
                    res.append(self.order[a:b])
        if not res:
            return np.zeros(0, np.int64)
        return np.unique(np.concatenate(res))

    def segment(self, A, B):
        """Intersections of segment A->B with triangles.
        Returns (t array in [0,1], tri ids)."""
        if len(self.t) == 0:
            return np.zeros(0), np.zeros(0, np.int64)
        ids = self.cand(min(A[0], B[0]), min(A[1], B[1]),
                        max(A[0], B[0]), max(A[1], B[1]))
        if len(ids) == 0:
            return np.zeros(0), ids
        p = self.p[ids]
        d = B - A
        e1 = p[:, 1] - p[:, 0]
        e2 = p[:, 2] - p[:, 0]
        h = np.cross(d, e2)
        a = np.einsum('ij,ij->i', e1, h)
        ok = np.abs(a) > 1e-12
        f = np.zeros_like(a)
        f[ok] = 1.0 / a[ok]
        s = A - p[:, 0]
        u = f * np.einsum('ij,ij->i', s, h)
        q = np.cross(s, e1)
        vv = f * (q @ d)
        t = f * np.einsum('ij,ij->i', e2, q)
        eps = 1e-6
        m = ok & (u >= -eps) & (vv >= -eps) & (u + vv <= 1 + eps) & \
            (t >= -eps) & (t <= 1 + eps)
        return t[m], ids[m]


def floor_query(grid, A_mat, T_vec, feet, below=1.5, above=0.3):
    """For world points feet (N x 3): world z of the surface hit by the
    vertical segment [z+above, z-below] closest to z, or nan.
    The grid holds the mesh in its local frame; world = A @ local + T."""
    Ainv = np.linalg.inv(A_mat)
    out = np.full(len(feet), np.nan)
    tri = np.full(len(feet), -1, np.int64)
    for i, f in enumerate(feet):
        top = np.array([f[0], f[1], f[2] + above])
        bot = np.array([f[0], f[1], f[2] - below])
        la = Ainv @ (top - T_vec)
        lb = Ainv @ (bot - T_vec)
        t, ids = grid.segment(la, lb)
        if len(t) == 0:
            continue
        z = top[2] - t * (above + below)
        j = int(np.argmin(np.abs(z - f[2])))
        out[i] = z[j]
        tri[i] = ids[j]
    return out, tri


# ---------------------------------------------------------------- NPCs

def load_npcs(path, movetype0=True):
    rows = []
    with open(path, encoding='utf-8') as f:
        hdr = f.readline().rstrip('\n').split('\t')
        for line in f:
            p = line.rstrip('\n').split('\t')
            if len(p) < len(hdr):
                continue
            r = dict(zip(hdr, p))
            try:
                r['x'] = float(r['x'])
                r['y'] = float(r['y'])
                r['z'] = float(r['z'])
                r['movetype'] = int(r.get('movetype', '0') or 0)
            except ValueError:
                continue
            if movetype0 and r['movetype'] != 0:
                continue
            rows.append(r)
    return rows


def search_convention(models, feet, convs=None):
    """models: list of (grid_local, placement).  Score each convention by
    the number of NPCs with a floor in the window on any placement."""
    if convs is None:
        convs = all_conventions()
    seen = {}
    results = []
    for c in convs:
        mats = [placement_matrix(pl, c) for _g, pl in models]
        key = tuple(np.round(np.concatenate(
            [np.concatenate([A.ravel(), T]) for A, T in mats]), 4))
        if key in seen:
            results.append((c, seen[key][0], seen[key][1]))
            continue
        hit = np.zeros(len(feet), bool)
        for (g, pl), (A, T) in zip(models, mats):
            z, _t = floor_query(g, A, T, feet)
            hit |= ~np.isnan(z)
        sc = int(hit.sum())
        seen[key] = (sc, key)
        results.append((c, sc, key))
    return results


# ---------------------------------------------------------------- raw scan

def scan_raw(root, max_mb=400, manifest=None):
    idx = {'by_base': {}, 'by_id': {}, 'kind': {}}
    # extraction manifest: {"files": [{"fdid": n, "path": rel}, ...]}
    if manifest and os.path.isfile(manifest):
        try:
            with open(manifest, encoding='utf-8') as f:
                man = json.load(f)
            for e in man.get('files', []):
                p = os.path.join(root, e['path'].replace('\\', os.sep))
                if os.path.isfile(p):
                    idx['by_id'][int(e['fdid'])] = os.path.normpath(p)
        except (ValueError, KeyError, OSError):
            pass
    for dp, dn, fn in os.walk(root):
        for f in fn:
            p = os.path.normpath(os.path.join(dp, f))
            try:
                if os.path.getsize(p) > max_mb * 1024 * 1024:
                    continue
            except OSError:
                continue
            k = sniff(p)
            if k is None:
                continue
            idx['kind'][p] = k
            base = f.lower()
            idx['by_base'].setdefault(base, []).append(p)
            stem = base.split('.')[0]
            if stem.isdigit():
                idx['by_id'][int(stem)] = p
            # names like 123456_xxx or xxx_123456 also count
            # (only for roots: group files carry the root id in their name)
            if k == 'wmo_root':
                for part in stem.replace('-', '_').split('_'):
                    if part.isdigit() and len(part) >= 5:
                        idx['by_id'].setdefault(int(part), p)
    return idx


def find_root(idx, pl):
    if pl['fdid'] and pl['fdid'] in idx['by_id']:
        p = idx['by_id'][pl['fdid']]
        if idx['kind'].get(p) == 'wmo_root':
            return p
    if pl['path']:
        base = pl['path'].replace('\\', '/').split('/')[-1].lower()
        for p in idx['by_base'].get(base, []):
            if idx['kind'].get(p) == 'wmo_root':
                return p
    return None


def find_groups(idx, root_path, root):
    out = []
    stem = os.path.basename(root_path).lower().rsplit('.', 1)[0]
    for gi in range(root.n_groups):
        p = None
        if gi < len(root.gfid) and root.gfid[gi] in idx['by_id']:
            q = idx['by_id'][root.gfid[gi]]
            if idx['kind'].get(q) == 'wmo_group':
                p = q
        if p is None:
            cands = idx['by_base'].get('%s_%03d.wmo' % (stem, gi), [])
            cands = [q for q in cands if idx['kind'].get(q) == 'wmo_group']
            if cands:
                same = [q for q in cands if os.path.dirname(q) ==
                        os.path.dirname(root_path)]
                p = (same or cands)[0]
        out.append(p)
    return out


# ---------------------------------------------------------------- build

CITY_BOX = (-9200.0, -60.0, -7950.0, 1770.0)  # wx0, wy0, wx1, wy1


def in_city_ext(ext, pad=50.0):
    # ext in placement frame: min(x,y,z), max(x,y,z) -> world box
    wx = [K_ORIGIN - ext[2], K_ORIGIN - ext[5]]
    wy = [K_ORIGIN - ext[0], K_ORIGIN - ext[3]]
    return not (max(wx) < CITY_BOX[0] - pad or min(wx) > CITY_BOX[2] + pad
                or max(wy) < CITY_BOX[1] - pad or min(wy) > CITY_BOX[3] + pad)


def cmd_build(a):
    global LOG_FH
    low_priority()
    os.makedirs(a.out, exist_ok=True)
    LOG_FH = open(os.path.join(a.out, 'geom_build.log'), 'a')
    log('build start raw=%s' % a.raw)
    idx = scan_raw(a.raw, manifest=getattr(a, 'manifest', None))
    kinds = {}
    for p, k in idx['kind'].items():
        kinds[k] = kinds.get(k, 0) + 1
    log('raw files by kind: %s' % json.dumps(kinds, sort_keys=True))
    report = ['# geom report', '', 'Built %s from `%s`.' % (
        time.strftime('%Y-%m-%d %H:%M'), a.raw), '',
        'Raw files by kind: `%s`' % json.dumps(kinds, sort_keys=True), '']
    # placements
    pls = {}
    for p, k in sorted(idx['kind'].items()):
        if k in ('adt_obj', 'adt_root'):
            with open(p, 'rb') as f:
                buf = f.read()
            for e in parse_adt_obj(buf):
                e['src'] = os.path.basename(p)
                if e['uid'] not in pls and in_city_ext(e['ext']):
                    pls[e['uid']] = e
    log('MODF placements near the city: %d' % len(pls))
    # models
    models = []          # dicts
    missing = []
    root_cache = {}
    for uid, pl in sorted(pls.items()):
        rp = find_root(idx, pl)
        if rp is None:
            missing.append(pl)
            continue
        if rp not in root_cache:
            root = WmoRoot(rp)
            gps = find_groups(idx, rp, root)
            groups = []
            for gi, gp in enumerate(gps):
                groups.append(WmoGroup(gp) if gp else None)
            ng = sum(1 for g in groups if g is not None)
            log('model %s: %d groups listed, %d group files found, %d portals'
                % (os.path.basename(rp), root.n_groups, ng, len(root.portals)))
            root_cache[rp] = (root, groups)
        root, groups = root_cache[rp]
        models.append({'path': rp, 'pl': pl, 'root': root, 'groups': groups})
    if a.wmo:
        for rp in a.wmo:  # explicit model with identity placement? no:
            log('explicit --wmo given: %s (needs a MODF placement; skipped '
                'unless found above)' % rp)
    # local meshes per root
    local = {}
    for rp, (root, groups) in root_cache.items():
        vs, ts, gid, fl, mt = [], [], [], [], []
        base = 0
        for gi, g in enumerate(groups):
            if g is None or len(g.tris) == 0:
                continue
            vs.append(g.verts)
            ts.append(g.tris + base)
            gid.append(np.full(len(g.tris), gi, np.int32))
            fl.append(g.tri_flags)
            mt.append(g.tri_mat)
            base += len(g.verts)
        if not vs:
            local[rp] = None
            continue
        v = np.vstack(vs)
        t = np.vstack(ts)
        gid = np.concatenate(gid)
        fl = np.concatenate(fl)
        mt = np.concatenate(mt)
        cm = collide_mask(fl)
        local[rp] = {'v': v, 't': t, 'gid': gid, 'flags': fl, 'mat': mt,
                     'cm': cm, 'grid': TriGrid(v, t[cm])}
        log('local mesh %s: %d verts, %d tris, %d collide'
            % (os.path.basename(rp), len(v), len(t), int(cm.sum())))
    # NPCs
    npcs = load_npcs(a.npcs)
    feet = np.array([[r['x'], r['y'], r['z']] for r in npcs])
    log('standing NPCs: %d' % len(npcs))
    # terrain
    tv, tt, tinfo = [], [], []
    base = 0
    for p, k in sorted(idx['kind'].items()):
        if k != 'adt_root':
            continue
        with open(p, 'rb') as f:
            buf = f.read()
        v, t, info = parse_adt_root(buf)
        if len(v) == 0:
            continue
        tv.append(v)
        tt.append(t + base)
        base += len(v)
        tinfo.append((os.path.basename(p), len(info), len(t)))
    if tv:
        TV = np.vstack(tv)
        TT = np.vstack(tt)
    else:
        TV = np.zeros((0, 3))
        TT = np.zeros((0, 3), np.int32)
    log('terrain: %d files, %d tris' % (len(tinfo), len(TT)))
    np.savez_compressed(os.path.join(a.out, 'terrain.npz'),
                        vertices=TV.astype(np.float32),
                        triangles=TT.astype(np.int32),
                        files=np.array([x[0] for x in tinfo]))
    tgrid = TriGrid(TV, TT)
    tz, _ = floor_query(tgrid, np.eye(3), np.zeros(3), feet)
    t_hit = ~np.isnan(tz)
    # convention search
    mlist = [(local[m['path']]['grid'], m['pl']) for m in models
             if local.get(m['path'])]
    report += ['## Inputs', '',
               '- MODF placements overlapping the city: %d' % len(pls),
               '- placements whose WMO root file was found: %d' % len(models),
               '- placements without a root file: %d' % len(missing), '']
    for m in missing[:40]:
        report.append('  - missing uid %d fdid %d path `%s` (from %s)'
                      % (m['uid'], m['fdid'], m['path'], m['src']))
    for rp, (root, groups) in root_cache.items():
        ng = sum(1 for g in groups if g is not None)
        lm = local.get(rp)
        report.append('- model `%s`: MOHD groups %d, group files found %d, '
                      'portals %d, portal refs %d, doodad defs %d, sets %d, '
                      'triangles %d (collide %d)'
                      % (os.path.basename(rp), root.n_groups, ng,
                         len(root.portals), len(root.portal_refs),
                         len(root.doodads), len(root.doodad_sets),
                         len(lm['t']) if lm else 0,
                         int(lm['cm'].sum()) if lm else 0))
    report += ['', '- terrain ADT root files: %d, terrain triangles %d'
               % (len(tinfo), len(TT)), '']
    best = DOC_CONVENTION
    if mlist:
        log('convention search over %d placements' % len(mlist))
        res = search_convention(mlist, feet)
        res_sorted = sorted(res, key=lambda r: -r[1])
        doc_score = [r[1] for r in res if r[0] == DOC_CONVENTION][0]
        best_score = res_sorted[0][1]
        # prefer: documented if tied, then no mirror, fewer changes
        tied = [r[0] for r in res_sorted if r[1] == best_score]
        def pen(c):
            return (c['mirror'], c != DOC_CONVENTION,
                    sum(1 for k in c if c[k] != DOC_CONVENTION[k]))
        best = sorted(tied, key=pen)[0]
        log('documented convention score %d, best %d (%s)'
            % (doc_score, best_score, conv_name(best)))
        nt = int((~t_hit).sum())
        report += ['## Placement convention (NPC test)', '',
                   'Test: standing NPCs (movetype 0) of `%s`: %d. A hit = a '
                   'collision triangle whose surface lies between 1.5 yd below '
                   'and 0.3 yd above the feet.' % (os.path.basename(a.npcs),
                                                   len(npcs)), '',
                   '- documented convention (%s): %d hits = %.1f %% of all '
                   'standing NPCs' % (conv_name(DOC_CONVENTION), doc_score,
                                      100.0 * doc_score / max(1, len(npcs))),
                   '- winner: **%s**: %d hits = %.1f %% of all standing NPCs'
                   % (conv_name(best), best_score,
                      100.0 * best_score / max(1, len(npcs))),
                   '- conventions tied with the winner: %d (they give the same '
                   'matrices for these placements or the same score)'
                   % len(tied), '',
                   'Best score per position / yaw / mirror family (the tilt '
                   'variants inside a family differ only for tilted '
                   'placements):', '',
                   '| score | pos | yaw | mirror |', '|---|---|---|---|']
        fam = {}
        for c, sc, key in res:
            fk = (c['pos'], c['yaw_sign'], c['yaw_ofs'], c['mirror'])
            fam[fk] = max(fam.get(fk, -1), sc)
        for fk, sc in sorted(fam.items(), key=lambda x: -x[1]):
            report.append('| %d | %s | %srot1%+d | %d |' % (
                sc, fk[0], '' if fk[1] > 0 else '-', fk[2], fk[3]))
        tilted = [m for m in models if abs(m['pl']['rot'][0]) > 1e-3 or
                  abs(m['pl']['rot'][2]) > 1e-3]
        report += ['', 'Placements with a non-zero tilt (rot0 or rot2): %d.'
                   % len(tilted)]
        for m in tilted:
            report.append('- uid %d `%s` rot %s' % (
                m['pl']['uid'], os.path.basename(m['path']),
                tuple(round(x, 2) for x in m['pl']['rot'])))
        if tilted:
            report.append('The NPC test cannot tell the tilt conventions '
                          'apart unless NPCs stand on these models; the '
                          'documented one (namigator style: roll about x = '
                          'rot2, pitch about y = rot0, R = Rx Ry Rz) is used. '
                          'Not confirmed.')
        report.append('')
    # world mesh with best convention
    WV, WT, WG, WF, WM = [], [], [], [], []
    g_names, g_flags, g_model, g_local, g_liq, g_uid = [], [], [], [], [], []
    LV, LT, LG = [], [], []
    portal_rows = []
    doodad_rows = []
    vbase = 0
    lbase = 0
    gbase = 0
    for mi, m in enumerate(models):
        root, groups = m['root'], m['groups']
        A, T = placement_matrix(m['pl'], best)
        lm = local.get(m['path'])
        for gi in range(root.n_groups):
            g = groups[gi] if gi < len(groups) else None
            nm = root.group_name(gi)
            if g is not None and not nm:
                nm = root.group_names_blk.get(g.name_ofs, '')
            fl = (root.groups[gi]['flags'] if gi < len(root.groups)
                  else (g.flags if g else 0))
            g_names.append(nm)
            g_flags.append(fl)
            g_model.append(mi)
            g_local.append(gi)
            g_liq.append(bool(g.has_mliq) if g else False)
            g_uid.append(g.unique_id if g else 0)
            if g is not None and len(g.liq_tris):
                LV.append(apply(A, T, g.liq_verts))
                LT.append(g.liq_tris + lbase)
                LG.append(np.full(len(g.liq_tris), gbase + gi, np.int32))
                lbase += len(g.liq_verts)
        if lm is not None:
            cm = lm['cm']
            WV.append(apply(A, T, lm['v']))
            WT.append(lm['t'][cm] + vbase)
            WG.append(lm['gid'][cm] + gbase)
            WF.append(lm['flags'][cm])
            WM.append(lm['mat'][cm])
            vbase += len(lm['v'])
        # portals
        pr_groups = {}
        for ri, r in enumerate(root.portal_refs):
            pr_groups.setdefault(r['portal'], set()).add(r['group'])
        for gi, g in enumerate(groups):
            if g is None:
                continue
            for ri in range(g.portal_start, g.portal_start + g.portal_count):
                if ri < len(root.portal_refs):
                    pr_groups.setdefault(root.portal_refs[ri]['portal'],
                                         set()).add(gi)
        for pi, p in enumerate(root.portals):
            pv = root.portal_verts[p['start']:p['start'] + p['count']]
            if len(pv) == 0:
                continue
            w = apply(A, T, pv)
            cen = w.mean(0)
            hd = 0.0
            for i in range(len(w)):
                for j in range(i + 1, len(w)):
                    hd = max(hd, math.hypot(w[i, 0] - w[j, 0],
                                            w[i, 1] - w[j, 1]))
            hgt = float(w[:, 2].max() - w[:, 2].min())
            nrm = (A / m['pl']['scale']) @ np.array(p['normal'])
            gs = sorted(pr_groups.get(pi, set()))
            ga = gs[0] if len(gs) > 0 else -1
            gb = gs[1] if len(gs) > 1 else -1
            mx, my = world_to_map(cen[0], cen[1])

            def gdesc(gx):
                if gx < 0 or gx >= root.n_groups:
                    return (-1, '', 0, 0)
                fl = root.groups[gx]['flags'] if gx < len(root.groups) else 0
                return (gbase + gx, root.group_name(gx),
                        int(bool(fl & GRP_INDOOR)), int(bool(fl & GRP_OUTDOOR)))
            da, db = gdesc(ga), gdesc(gb)
            portal_rows.append([os.path.basename(m['path']), m['pl']['uid'],
                                pi, ga, da[0], da[1], da[2], da[3],
                                gb, db[0], db[1], db[2], db[3],
                                len(gs), '%.2f' % cen[0], '%.2f' % cen[1],
                                '%.2f' % cen[2], '%.2f' % mx, '%.2f' % my,
                                '%.2f' % hd, '%.2f' % hgt,
                                '%.3f' % nrm[0], '%.3f' % nrm[1],
                                '%.3f' % nrm[2], len(pv)])
        # doodads
        active = {0, m['pl']['doodad_set']}
        for d in root.doodads:
            si = root.doodad_set_of(d['index'])
            w = apply(A, T, np.array([d['pos']]))[0]
            mx, my = world_to_map(w[0], w[1])
            doodad_rows.append([os.path.basename(m['path']), m['pl']['uid'],
                                d['index'], si, int(si in active),
                                d['name'] or '', d['fdid'],
                                '%.2f' % w[0], '%.2f' % w[1], '%.2f' % w[2],
                                '%.2f' % mx, '%.2f' % my,
                                '%.3f' % (d['scale'] * m['pl']['scale']),
                                '%.4f %.4f %.4f %.4f' % d['quat']])
        gbase += root.n_groups
    if WV:
        V = np.vstack(WV)
        TR = np.vstack(WT)
        G = np.concatenate(WG)
        F = np.concatenate(WF)
        M = np.concatenate(WM)
    else:
        V = np.zeros((0, 3))
        TR = np.zeros((0, 3), np.int32)
        G = np.zeros(0, np.int32)
        F = np.zeros(0, np.uint16)
        M = np.zeros(0, np.uint16)
    gf = np.array(g_flags, np.uint32)
    np.savez_compressed(
        os.path.join(a.out, 'stormwind_collision.npz'),
        vertices=V.astype(np.float32), triangles=TR.astype(np.int32),
        tri_group=G.astype(np.int32), tri_flags=F.astype(np.uint16),
        tri_material=M.astype(np.uint16),
        group_names=np.array(g_names), group_flags=gf,
        group_indoor=(gf & GRP_INDOOR) != 0,
        group_outdoor=(gf & GRP_OUTDOOR) != 0,
        group_has_liquid=np.array(g_liq, bool),
        group_model=np.array(g_model, np.int32),
        group_local_index=np.array(g_local, np.int32),
        group_unique_id=np.array(g_uid, np.uint32),
        model_paths=np.array([m['path'] for m in models]),
        model_uid=np.array([m['pl']['uid'] for m in models], np.int64),
        liquid_vertices=(np.vstack(LV) if LV else np.zeros((0, 3)))
        .astype(np.float32),
        liquid_triangles=(np.vstack(LT) if LT else
                          np.zeros((0, 3), np.int32)).astype(np.int32),
        liquid_group=(np.concatenate(LG) if LG else np.zeros(0, np.int32)),
        convention=np.array(json.dumps(best)))
    log('collision mesh: %d verts, %d tris, %d groups'
        % (len(V), len(TR), len(g_names)))
    with open(os.path.join(a.out, 'portals.tsv'), 'w', newline='\n') as f:
        f.write('\t'.join(['model', 'placement_uid', 'portal', 'local_a',
                           'group_a', 'name_a', 'indoor_a', 'outdoor_a',
                           'local_b', 'group_b', 'name_b', 'indoor_b',
                           'outdoor_b', 'n_groups', 'wx', 'wy', 'wz', 'mapx',
                           'mapy', 'width', 'height', 'nx', 'ny', 'nz',
                           'nverts']) + '\n')
        for r in portal_rows:
            f.write('\t'.join(str(x) for x in r) + '\n')
    with open(os.path.join(a.out, 'doodads.tsv'), 'w', newline='\n') as f:
        f.write('\t'.join(['model', 'placement_uid', 'index', 'set',
                           'active', 'name', 'fdid', 'wx', 'wy', 'wz',
                           'mapx', 'mapy', 'scale', 'quat_xyzw']) + '\n')
        for r in doodad_rows:
            f.write('\t'.join(str(x) for x in r) + '\n')
    # final NPC test in world
    wgrid = TriGrid(V, TR)
    wz, wtri = floor_query(wgrid, np.eye(3), np.zeros(3), feet)
    w_hit = ~np.isnan(wz)
    any_hit = w_hit | t_hit
    n = len(npcs)
    report += ['## NPC test with the chosen convention', '',
               '| | NPCs | share |', '|---|---|---|',
               '| standing NPCs | %d | 100 %% |' % n,
               '| floor on WMO collision mesh | %d | %.1f %% |'
               % (w_hit.sum(), 100.0 * w_hit.sum() / max(1, n)),
               '| floor on terrain | %d | %.1f %% |'
               % (t_hit.sum(), 100.0 * t_hit.sum() / max(1, n)),
               '| floor on either | %d | %.1f %% |'
               % (any_hit.sum(), 100.0 * any_hit.sum() / max(1, n)),
               '| WMO floor among NPCs without terrain floor | %d of %d | '
               '%.1f %% |' % ((w_hit & ~t_hit).sum(), (~t_hit).sum(),
                              100.0 * (w_hit & ~t_hit).sum() /
                              max(1, (~t_hit).sum())), '']
    # group / portal counts
    gi_arr = np.array(g_flags, np.uint32) if g_flags else np.zeros(0, np.uint32)
    report += ['## Counts', '',
               '- groups: %d (indoor %d, outdoor %d, with liquid %d)'
               % (len(g_names), int(((gi_arr & GRP_INDOOR) != 0).sum()),
                  int(((gi_arr & GRP_OUTDOOR) != 0).sum()), sum(g_liq)),
               '- collision triangles: %d' % len(TR),
               '- portals: %d (rows with two groups: %d)'
               % (len(portal_rows), sum(1 for r in portal_rows if r[13] >= 2)),
               '- doodad placements: %d' % len(doodad_rows),
               '- liquid triangles: %d' % sum(len(x) for x in LT), '']
    # NPCs without floor
    lng = TriGrid(V, TR) if len(TR) else None
    report += ['## Standing NPCs without a floor (WMO or terrain)', '',
               'nearest surface below / above within 30 yd on WMO+terrain:',
               '', '| entry | name | x | y | z | below | above |',
               '|---|---|---|---|---|---|---|']
    for i in np.where(~any_hit)[0]:
        f0 = feet[i]
        res = []
        for gr in (lng, tgrid):
            if gr is None:
                continue
            for up in (False, True):
                A0 = np.array([f0[0], f0[1], f0[2]])
                B0 = A0 + np.array([0, 0, 30.0 if up else -30.0])
                t, _ = gr.segment(A0, B0)
                if len(t):
                    res.append((up, float(t.min() * 30.0)))
        bel = min([d for u, d in res if not u], default=None)
        abo = min([d for u, d in res if u], default=None)
        r = npcs[i]
        report.append('| %s | %s | %.1f | %.1f | %.1f | %s | %s |' % (
            r.get('entry', ''), r.get('name', ''), f0[0], f0[1], f0[2],
            '-' if bel is None else '%.1f' % bel,
            '-' if abo is None else '%.1f' % abo))
    report += ['', '## Not done / not confirmed', '',
               '- M2 doodads (crates, carts, lamp posts) are listed in '
               'doodads.tsv with positions only; their collision is not in '
               'the mesh.',
               '- ADT MH2O water is not read; WMO MLIQ liquid surfaces are in '
               'stormwind_collision.npz (liquid_*).',
               '- The MOPR side sign is copied as group pairs only.', '']
    with open(os.path.join(a.out, 'geom_report.md'), 'w', newline='\n',
              encoding='utf-8') as f:
        f.write('\n'.join(report) + '\n')
    log('build done')
    return 0


def cmd_inspect(a):
    with open(a.file, 'rb') as f:
        buf = f.read()
    print('kind:', sniff(a.file))
    for m, o, s in iter_chunks(buf):
        print('%s %d @%d' % (m, s, o))
        if m == 'MOGP':
            for m2, o2, s2 in iter_chunks(buf, o + 68, o + s):
                print('   %s %d' % (m2, s2))
    return 0


# ---------------------------------------------------------------- selftest

def mk_chunk(magic, data):
    return magic[::-1].encode('latin1') + struct.pack('<I', len(data)) + data


def synth_root(n_groups, gfid, portals, refs, doodads):
    mohd = struct.pack('<9I', 0, n_groups, len(portals), 0, 1,
                       len(doodads), 1, 0, 7) + struct.pack(
        '<6f', -50, -50, -10, 50, 50, 30) + struct.pack('<HH', 0, 0)
    names = b'\0outside\0hall\0'
    gname_ofs = [1, 9]
    mogi = b''
    for i in range(n_groups):
        fl = GRP_OUTDOOR if i == 0 else GRP_INDOOR
        mogi += struct.pack('<I6fi', fl, -50, -50, -10, 50, 50, 30,
                            gname_ofs[i % 2])
    mopv = b''
    mopt = b''
    for i, pv in enumerate(portals):
        st = len(mopv) // 12
        for v in pv:
            mopv += struct.pack('<3f', *v)
        mopt += struct.pack('<HH4f', st, len(pv), 1, 0, 0, 0)
    mopr = b''.join(struct.pack('<HHhH', p, g, s, 0) for p, g, s in refs)
    mods = b'Set_$DefaultGlobal\0\0'[:20] + struct.pack('<III', 0,
                                                        len(doodads), 0)
    modn = b'world/x/crate.m2\0'
    modd = b''
    for pos in doodads:
        modd += struct.pack('<I3f4ffI', 0, pos[0], pos[1], pos[2],
                            0, 0, 0, 1, 1.0, 0)
    gf = struct.pack('<%dI' % len(gfid), *gfid)
    return (mk_chunk('MVER', struct.pack('<I', 17)) + mk_chunk('MOHD', mohd)
            + mk_chunk('MOGN', names) + mk_chunk('MOGI', mogi)
            + mk_chunk('MOPV', mopv) + mk_chunk('MOPT', mopt)
            + mk_chunk('MOPR', mopr) + mk_chunk('MODS', mods)
            + mk_chunk('MODN', modn) + mk_chunk('MODD', modd)
            + mk_chunk('GFID', gf))


def synth_group(flags, verts, tris, tflags, pstart=0, pcount=0, mpy2=False,
                movx=False, liquid=None):
    hdr = struct.pack('<III', 1, 0, flags) + struct.pack(
        '<6f', -50, -50, -10, 50, 50, 30) + struct.pack(
        '<6H', pstart, pcount, 0, 0, 0, 0) + bytes(4) + struct.pack(
        '<III', 0, 99, 0) + struct.pack('<hh', -1, -1)
    assert len(hdr) == 68
    if mpy2:
        sub = mk_chunk('MPY2', b''.join(struct.pack('<HH', f, 0)
                                        for f in tflags))
    else:
        sub = mk_chunk('MOPY', b''.join(struct.pack('<BB', f, 0)
                                        for f in tflags))
    flat = [i for t in tris for i in t]
    if movx:
        sub += mk_chunk('MOVX', struct.pack('<%dI' % len(flat), *flat))
    else:
        sub += mk_chunk('MOVI', struct.pack('<%dH' % len(flat), *flat))
    sub += mk_chunk('MOVT', b''.join(struct.pack('<3f', *v) for v in verts))
    if liquid is not None:
        xv, yv, h = liquid
        d = struct.pack('<4i', xv, yv, xv - 1, yv - 1) + struct.pack(
            '<3f', 0, 0, 0) + struct.pack('<H', 0)
        d += b''.join(struct.pack('<4Bf', 0, 0, 0, 0, h)
                      for _ in range(xv * yv))
        fl = [0] * ((xv - 1) * (yv - 1))
        fl[0] = 0x0F
        d += bytes(fl)
        sub += mk_chunk('MLIQ', d)
    return mk_chunk('MVER', struct.pack('<I', 17)) + mk_chunk('MOGP', hdr + sub)


def synth_obj0(pos, rot, scale=1024, fdid=0):
    mwmo = b'world/wmo/test/test.wmo\0'
    mwid = struct.pack('<I', 0)
    fl = 0x4 | (0x8 if fdid else 0)
    modf = struct.pack('<II', fdid if fdid else 0, 4242) + struct.pack(
        '<3f', *pos) + struct.pack('<3f', *rot) + struct.pack(
        '<6f', pos[0] - 60, pos[1] - 20, pos[2] - 60, pos[0] + 60,
        pos[1] + 40, pos[2] + 60) + struct.pack('<4H', fl, 0, 0, scale)
    return (mk_chunk('MVER', struct.pack('<I', 18)) +
            mk_chunk('MWMO', mwmo) + mk_chunk('MWID', mwid) +
            mk_chunk('MODF', modf))


def synth_adt_root(px, py, pz, heights=None, holes_lo=0):
    mcnks = b''
    hdr = bytearray(128)
    struct.pack_into('<3I', hdr, 0, 0, 0, 0)
    struct.pack_into('<H', hdr, 0x3C, holes_lo)
    struct.pack_into('<3f', hdr, 0x68, px, py, pz)
    h = heights if heights is not None else [0.0] * 145
    mcvt = mk_chunk('MCVT', struct.pack('<145f', *h))
    mcnks += mk_chunk('MCNK', bytes(hdr) + mcvt)
    return (mk_chunk('MVER', struct.pack('<I', 18)) +
            mk_chunk('MHDR', bytes(64)) + mcnks)


def selftest():
    import tempfile
    fails = []

    def check(cond, msg):
        print(('ok   ' if cond else 'FAIL ') + msg)
        if not cond:
            fails.append(msg)

    # collision rule
    fl = np.array([0x08, 0x20, 0x24, 0x04, 0x00, 0x2C, 0x01], np.uint16)
    check(list(collide_mask(fl)) == [True, True, False, False, False, True,
                                     False], 'collision rule')
    # root
    portals = [[(0, -2, 0), (0, 2, 0), (0, 2, 4), (0, -2, 4)]]
    refs = [(0, 1, 1), (0, 0, -1)]
    rb = synth_root(2, [1001, 1002], portals, refs, [(1, 2, 3)])
    r = WmoRoot(buf=rb)
    check(r.n_groups == 2 and r.n_portals == 1, 'MOHD counts')
    check(r.groups[0]['name'] == 'outside' and r.groups[1]['name'] == 'hall',
          'MOGI names via MOGN')
    check(r.groups[1]['flags'] == GRP_INDOOR, 'MOGI flags')
    check(len(r.portal_verts) == 4 and r.portals[0]['count'] == 4,
          'MOPV/MOPT')
    check(r.portal_refs[0]['group'] == 1 and r.portal_refs[1]['side'] == -1,
          'MOPR')
    check(r.gfid == [1001, 1002], 'GFID')
    check(r.doodads[0]['name'] == 'world/x/crate.m2' and
          r.doodads[0]['pos'] == (1.0, 2.0, 3.0), 'MODD/MODN')
    check(r.doodad_sets[0]['count'] == 1 and r.doodad_set_of(0) == 0, 'MODS')
    # group
    verts = [(-10, -10, 0), (10, -10, 0), (10, 10, 0), (-10, 10, 0)]
    tris = [(0, 1, 2), (0, 2, 3)]
    gb = synth_group(GRP_INDOOR | GRP_LIQUID, verts, tris, [0x20, 0x24],
                     pstart=1, pcount=1, liquid=(3, 3, 5.0))
    g = WmoGroup(buf=gb)
    check(g.flags & GRP_INDOOR and g.portal_start == 1 and
          g.portal_count == 1, 'MOGP header')
    check(len(g.tris) == 2 and len(g.verts) == 4, 'MOVI/MOVT')
    check(list(g.collide_mask()) == [True, False], 'group collide mask')
    check(g.has_mliq and len(g.liq_tris) == 6 and
          abs(float(g.liq_verts[:, 2].max()) - 5.0) < 1e-6, 'MLIQ')
    g2 = WmoGroup(buf=synth_group(0, verts, tris, [0x08, 0x08], mpy2=True,
                                  movx=True))
    check(len(g2.tris) == 2 and list(g2.tri_flags) == [8, 8], 'MPY2/MOVX')
    check(sniff_buf(rb) == 'wmo_root' and sniff_buf(gb) == 'wmo_group',
          'sniff')
    # MODF
    ob = synth_obj0((17066.666 - 300.0, 100.0, 17066.666 + 8500.0),
                    (0, 37.0, 0), 2048)
    pl = parse_adt_obj(ob)
    check(len(pl) == 1 and pl[0]['uid'] == 4242 and
          pl[0]['path'] == 'world/wmo/test/test.wmo' and
          abs(pl[0]['scale'] - 2.0) < 1e-9, 'MODF parse')
    A, T = placement_matrix(pl[0], DOC_CONVENTION)
    check(np.allclose(T, [-8500.0, 300.0, 100.0], atol=1e-2),
          'MODF position -> world (doc)')
    check(abs(np.linalg.det(A) - 8.0) < 1e-6, 'scale in matrix')
    ob2 = synth_obj0((0, 0, 0), (0, 0, 0), 1024, fdid=555)
    check(parse_adt_obj(ob2)[0]['fdid'] == 555, 'MODF fdid flag 0x8')
    # terrain
    hts = [float(i % 7) for i in range(145)]
    ab = synth_adt_root(-8000.0, 500.0, 50.0, hts, holes_lo=1)
    v, t, info = parse_adt_root(ab)
    check(len(v) == 145 and len(t) == 4 * (64 - 4), 'MCNK triangles + hole')
    check(np.allclose(v[0], [-8000.0, 500.0, 50.0]) and
          np.allclose(v[8], [-8000.0, 500.0 - 8 * UNIT, 50.0 + hts[8]]),
          'MCNK corner')
    check(np.allclose(v[9, :2], [-8000.0 - UNIT / 2, 500.0 - UNIT / 2]),
          'MCNK inner vertex')
    check(np.allclose(v[144, :2], [-8000.0 - CHUNK, 500.0 - CHUNK]),
          'MCNK far corner')
    # grid / segment
    gv = np.array([[0, 0, 5], [10, 0, 5], [0, 10, 5]], float)
    gr = TriGrid(gv, np.array([[0, 1, 2]]))
    t, ids = gr.segment(np.array([1, 1, 6.0]), np.array([1, 1, 4.0]))
    check(len(t) == 1 and abs(t[0] - 0.5) < 1e-9, 'segment hit')
    z, _ = floor_query(gr, np.eye(3), np.zeros(3),
                       np.array([[1, 1, 5.5], [1, 1, 7.5], [20, 20, 5]]))
    check(abs(z[0] - 5) < 1e-9 and np.isnan(z[1]) and np.isnan(z[2]),
          'floor window')
    # convention search recovers a known transform
    rng = np.random.default_rng(1)
    plx = {'pos': (17066.666 - 200.0, 80.0, 17066.666 + 8600.0),
           'rot': (0.0, 63.0, 0.0), 'scale': 1.0}
    true = dict(DOC_CONVENTION)
    true['yaw_ofs'] = 90
    true['yaw_sign'] = -1
    # an L-shaped set of floors at different heights in local frame
    fv, ft = [], []
    for k in range(40):
        cx, cy = rng.uniform(-80, 80, 2)
        zz = rng.uniform(0, 30)
        b0 = len(fv)
        fv += [(cx - 2, cy - 2, zz), (cx + 2, cy - 2, zz),
               (cx + 2, cy + 2, zz), (cx - 2, cy + 2, zz)]
        ft += [(b0, b0 + 1, b0 + 2), (b0, b0 + 2, b0 + 3)]
    fv = np.array(fv, float)
    ft = np.array(ft)
    A, T = placement_matrix(plx, true)
    cent = np.array([fv[i * 4:i * 4 + 4].mean(0) for i in range(40)])
    feet = apply(A, T, cent) + np.array([0, 0, 0.5])
    res = search_convention([(TriGrid(fv, ft), plx)], feet)
    best = max(r[1] for r in res)
    winners = [r[0] for r in res if r[1] == best]
    Aw, Tw = placement_matrix(plx, winners[0])
    check(best == 40 and np.allclose(Aw, A) and np.allclose(Tw, T),
          'convention search finds the true transform (%d/40)' % best)
    doc_sc = [r[1] for r in res if r[0] == DOC_CONVENTION][0]
    check(doc_sc < 10, 'wrong convention scores low (%d)' % doc_sc)
    # end-to-end build on synthetic raw folder
    with tempfile.TemporaryDirectory() as td:
        raw = os.path.join(td, 'raw')
        os.makedirs(os.path.join(raw, 'w'))
        out = os.path.join(td, 'out')
        # root with GFID ids 9001, 9002
        rb2 = synth_root(2, [9001, 9002], portals, refs, [(1, 2, 3)])
        rb2 = rb2.replace(b'\0\0\0\0' * 0, b'')
        open(os.path.join(raw, 'w', 'test.wmo'), 'wb').write(rb2)
        floor_v = [(-40, -40, 0), (40, -40, 0), (40, 40, 0), (-40, 40, 0)]
        open(os.path.join(raw, 'w', '9001.wmo'), 'wb').write(
            synth_group(GRP_OUTDOOR, floor_v, tris, [0x20, 0x20]))
        up_v = [(x, y, 10) for x, y, _ in floor_v]
        open(os.path.join(raw, 'w', '9002.wmo'), 'wb').write(
            synth_group(GRP_INDOOR, up_v, tris, [0x08, 0x08], 0, 1))
        open(os.path.join(raw, 'w', 'azeroth_31_48_obj0.adt'), 'wb').write(
            synth_obj0((17066.666 - 300.0, 100.0, 17066.666 + 8500.0),
                       (0, 0, 0), 1024))
        open(os.path.join(raw, 'w', 'azeroth_31_48.adt'), 'wb').write(
            synth_adt_root(-8490.0, 310.0, 80.0))
        npc = os.path.join(td, 'npc.tsv')
        with open(npc, 'w') as f:
            f.write('entry\tname\tx\ty\tz\tmovetype\n')
            f.write('1\ta\t-8505\t305\t100.2\t0\n')
            f.write('2\tb\t-8495\t295\t110.0\t0\n')
            f.write('3\tc\t-8495\t305\t80.0\t0\n')
            f.write('4\td\t-8000\t1000\t30.0\t0\n')
        ns = argparse.Namespace(raw=raw, out=out, npcs=npc, wmo=None)
        cmd_build(ns)
        with np.load(os.path.join(out, 'stormwind_collision.npz')) as d:
            check(len(d['triangles']) == 4 and len(d['group_names']) == 2,
                  'build: collision mesh written')
        rep = open(os.path.join(out, 'geom_report.md')).read()
        check('floor on WMO collision mesh | 2 |' in rep,
              'build: NPC test counts 2 WMO floors')
        check('floor on terrain | 1 |' in rep, 'build: terrain floor 1')
        pt = open(os.path.join(out, 'portals.tsv')).read().splitlines()
        check(len(pt) == 2 and '\toutside\t' in pt[1] and '\thall\t' in pt[1],
              'build: portals.tsv row with both groups')
        dd = open(os.path.join(out, 'doodads.tsv')).read().splitlines()
        check(len(dd) == 2, 'build: doodads.tsv')
        global LOG_FH
        if LOG_FH:
            LOG_FH.close()
            LOG_FH = None
    print('selftest: %d failures' % len(fails))
    return 1 if fails else 0


def sniff_buf(buf):
    import tempfile
    fd, p = tempfile.mkstemp()
    os.write(fd, buf)
    os.close(fd)
    try:
        return sniff(p)
    finally:
        os.remove(p)


def main(argv=None):
    here = os.path.dirname(os.path.abspath(__file__))
    base = os.path.dirname(here)
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument('--selftest', action='store_true',
                    help='run unit tests on synthetic chunk data')
    sp = ap.add_subparsers(dest='cmd')
    b = sp.add_parser('build', help='build all outputs from a raw folder')
    b.add_argument('--raw', default=os.path.join(base, 'raw'))
    b.add_argument('--out', default=os.path.join(base, 'out'))
    b.add_argument('--npcs', default=os.path.join(
        os.path.dirname(os.path.dirname(base)), 'wowhelper', 'data',
        'cmangos_classicdb', 'sw_creatures.tsv'))
    b.add_argument('--wmo', nargs='*', help='(informational) extra roots')
    b.add_argument('--manifest', default=os.path.join(
        base, 'out', 'extract_manifest.json'),
        help='extraction manifest mapping file data ids to raw files')
    i = sp.add_parser('inspect', help='list the chunks of one file')
    i.add_argument('file')
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.cmd == 'build':
        return cmd_build(a)
    if a.cmd == 'inspect':
        return cmd_inspect(a)
    ap.print_help()
    return 0


if __name__ == '__main__':
    sys.exit(main())
