#!/usr/bin/env python3
"""navhud_ref.py - reference encoder / decoder / reader for the NavHud strip.

The NavHud addon (wowhelper/addon/NavHud) is DISPLAY ONLY: it draws the
player's state as 45 colour cells at the top left of the game window. This
file is an independent Python implementation of the same format, used to
make test pictures and to cross-check the C# reader. The format is the
contract in wowhelper/NAV2_SPEC.md, section 3 (HUD strip format, version 1).

Python 3, stdlib + Pillow.

  python navhud_ref.py render --out <png> [--on <screenshot.png>] [--json <fields.json>]
                              [--scale <cell px, default 6>] [--preset a|b|c]
  python navhud_ref.py read <png>
  python navhud_ref.py selftest

Field dictionary (encode input, decode output). Missing keys encode as 0.
  counter, map_id, map_x / map_y (percent 0..100), heading_deg (project
  convention: 0 east, 90 south) or facing_rad (game: 0 north, ccw) or
  facing_raw, speed, run_speed (yd/s), health_permille, breath_permille,
  target_id, npc_id, soft_id, interact_type, err_type (the raw messageType;
  None = no error since login), err_count, player_hash, world_a, world_b,
  world_z (yards, raw UnitPosition returns 1..3), instance_id (raw 4th return,
  None = nil), range_target / range_soft (list of 5 bools or None = not
  valid), time_ms, fps, latency_ms, level, class_id (0..15), mm_zoom (minimap
  zoom 0..7, None = not valid), mm_set (cell 41 bits 15..17, addon 1.2: 0 not
  reported, 1 out, 2 in, 3 equal, 4 none, 5 err; 0 when mm_zoom is None,
  6 / 7 read as 0), flags (list of flag
  names, see FLAGS1 / FLAGS2) or flags1 / flags2 (ints).
decode() adds: ok, error, version, checksum, cells (the 45 values),
flags1, flags2 and the converted values (heading_deg, map_x, ...).
"""

import argparse
import json
import math
import os
import random
import sys

M18 = 1 << 18
M36 = 1 << 36
NCELLS = 45
NEXTCELLS = 24

ANCHORS = {0: (255, 0, 255), 1: (0, 255, 0), 43: (0, 255, 255), 44: (255, 255, 0)}
VERSION_V = (1 << 12) + (21 << 6) + 42
CAL_LEVELS = [0, 9, 18, 27, 36, 45, 54, 63]

EXT_ANCHORS = {
    0: (255, 0, 0),
    1: (0, 0, 255),
    21: (255, 255, 255),
    22: (255, 255, 0),
    23: (255, 0, 255),
}
EXT_VERSION_V = (2 << 12) + (19 << 6) + 37   # 9445

FLAGS1 = ["POS_VALID", "FACING_VALID", "WORLD_VALID", "HEALTH_VALID", "IN_COMBAT",
          "DEAD_OR_GHOST", "GHOST", "SWIMMING", "SUBMERGED", "FALLING", "INDOORS",
          "MOUNTED", "ON_TAXI", "FLYING", "MOVING", "BREATH_ACTIVE", "IN_INSTANCE",
          "FULL_CONTROL"]
FLAGS2 = ["TARGET_EXISTS", "TARGET_HOSTILE", "TARGET_DEAD", "NPC_EXISTS", "SOFT_EXISTS",
          "WIN_GOSSIP", "WIN_MERCHANT", "WIN_QUEST", "WIN_TRAINER", "WIN_TAXI", "WIN_BANK",
          "WIN_MAIL", "WIN_AUCTION", "WIN_OTHER", "RESTING", "STEALTHED", "KEYBOARD_FOCUS",
          "CHAT_EDIT"]
F1BIT = {n: i for i, n in enumerate(FLAGS1)}
F2BIT = {n: i for i, n in enumerate(FLAGS2)}


def rnd(x):
    """round half up (Lua floor(x + 0.5))"""
    return int(math.floor(x + 0.5))


def c18(x):
    return max(0, min(M18 - 1, int(x)))


# ---------------------------------------------------------------- cell <-> colour

def value_to_rgb(v):
    v = int(v)
    if not 0 <= v < M18:
        raise ValueError("cell value out of range: %r" % v)
    return (2 + 4 * ((v >> 12) & 63), 2 + 4 * ((v >> 6) & 63), 2 + 4 * (v & 63))


def _chan(b):
    return max(0, min(63, rnd((b - 2) / 4.0)))


def rgb_to_value(rgb):
    r, g, b = rgb[:3]
    return (_chan(r) << 12) | (_chan(g) << 6) | _chan(b)


def calibration(colors):
    """Per channel linear fit expected = a * measured + c from the CAL cells.
    Returns a list of 3 (a, c) or None when the fit is unusable."""
    fits = []
    for ch in range(3):
        xs = [colors[3 + k][ch] for k in range(8)]
        ys = [2 + 4 * CAL_LEVELS[k] for k in range(8)]
        n = 8.0
        mx, my = sum(xs) / n, sum(ys) / n
        sxx = sum((x - mx) ** 2 for x in xs)
        if sxx < 1e-9:
            return None
        a = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
        c = my - a * mx
        if not 0.5 < a < 2.0:
            return None
        fits.append((a, c))
    return fits


def cal_error(colors):
    """largest distance (in bytes) of a CAL cell from its nominal byte"""
    worst = 0.0
    for k in range(8):
        for ch in range(3):
            worst = max(worst, abs(colors[3 + k][ch] - (2 + 4 * CAL_LEVELS[k])))
    return worst


# ---------------------------------------------------------------- cells

def checksum(cells):
    return sum(cells[i] * (i + 1) for i in range(11, 42)) % M18


def ext_checksum(ecells):
    return sum(ecells[i] * (i + 1) for i in range(3, 20)) % M18


def pack_xy(u, v_top):
    nx = max(0, min(511, rnd(float(u) * 511.0)))
    ny = max(0, min(511, rnd(float(v_top) * 511.0)))
    return (nx << 9) | ny


def unpack_xy(v):
    nx = (int(v) >> 9) & 511
    ny = int(v) & 511
    return (nx / 511.0, ny / 511.0)


def encode_ext_cells(ext, counter=0):
    """Row 2 ext dict -> list of 24 cell values (anchor cells hold 0).

    ext keys: mouseover_exists, mouseover_hostile, mouseover_dead, mouseover_secret,
      mouseover_is_player, mouseover_range (list of 5 bools or None), mouseover_id,
      np_api_ok, np_any_secret, np_rect_ok, nameplates (list of up to 4 dicts with
      id, u, v), total_plates, total_npc_plates.
    """
    ec = [0] * NEXTCELLS
    ec[2] = EXT_VERSION_V
    ec[3] = int(counter) % M18
    ef = 0
    if ext.get("mouseover_exists"):
        ef |= 1 << 0
    if ext.get("mouseover_hostile"):
        ef |= 1 << 1
    if ext.get("mouseover_dead"):
        ef |= 1 << 2
    if ext.get("mouseover_secret"):
        ef |= 1 << 3
    ef |= (_range_bits(ext.get("mouseover_range")) & 63) << 4
    if ext.get("np_api_ok"):
        ef |= 1 << 10
    if ext.get("np_any_secret"):
        ef |= 1 << 11
    if ext.get("np_rect_ok"):
        ef |= 1 << 12
    nps = list(ext.get("nameplates") or [])[:4]
    ef |= (len(nps) & 7) << 13
    if ext.get("mouseover_is_player"):
        ef |= 1 << 16
    ec[4] = c18(ef)
    _put36(ec, 5, ext.get("mouseover_id", 0) or 0)
    for idx, np_item in enumerate(nps):
        base = 7 + idx * 3
        _put36(ec, base, np_item.get("id", 0) or 0)
        ec[base + 2] = pack_xy(np_item.get("u", 0.0), np_item.get("v", 0.0))
    tp = max(0, min(511, int(ext.get("total_plates", len(nps)))))
    tn = max(0, min(511, int(ext.get("total_npc_plates", len(nps)))))
    ec[19] = tp | (tn << 9)
    ec[20] = ext_checksum(ec)
    return ec


def ext_cells_to_colors(ecells):
    return [EXT_ANCHORS[i] if i in EXT_ANCHORS else value_to_rgb(ecells[i]) for i in range(NEXTCELLS)]


def encode_ext(ext, counter=0):
    return ext_cells_to_colors(encode_ext_cells(ext, counter=counter))


def decode_ext(colors, expected_counter=None, cal_fits=None):
    """list of 24 (r, g, b) -> ext dict (key ok True/False)."""
    if len(colors) != NEXTCELLS:
        return {"ok": False, "error": "need 24 ext cells"}
    for i, ref in EXT_ANCHORS.items():
        if not _anchor_ok(colors[i], ref):
            return {"ok": False, "error": "ext anchor %d is %r" % (i, tuple(colors[i][:3]))}
    cols = [tuple(c[:3]) for c in colors]
    if cal_fits is not None:
        cols = [tuple(cal_fits[ch][0] * c[ch] + cal_fits[ch][1] for ch in range(3)) for c in cols]
    ec = [0 if i in EXT_ANCHORS else rgb_to_value(c) for i, c in enumerate(cols)]
    if ec[2] != EXT_VERSION_V:
        return {"ok": False, "error": "ext version cell %d" % ec[2], "cells": ec}
    if ext_checksum(ec) != ec[20]:
        return {"ok": False, "error": "ext checksum %d != %d" % (ext_checksum(ec), ec[20]), "cells": ec}
    if expected_counter is not None and ec[3] != int(expected_counter) % M18:
        return {"ok": False, "error": "ext counter mismatch %d != %d" % (ec[3], expected_counter), "cells": ec}
    ef = ec[4]
    mr = (ef >> 4) & 63
    np_count = min(4, (ef >> 13) & 7)
    nps = []
    for idx in range(np_count):
        base = 7 + idx * 3
        cid = ec[base] + ec[base + 1] * M18
        u, v_top = unpack_xy(ec[base + 2])
        nps.append({"id": cid, "u": u, "v": v_top})
    return {
        "ok": True,
        "error": None,
        "counter": ec[3],
        "ext_flags": ef,
        "mouseover_exists": bool(ef & (1 << 0)),
        "mouseover_hostile": bool(ef & (1 << 1)),
        "mouseover_dead": bool(ef & (1 << 2)),
        "mouseover_secret": bool(ef & (1 << 3)),
        "mouseover_range": [bool(mr >> i & 1) for i in range(5)] if (mr >> 5 & 1) else None,
        "mouseover_is_player": bool(ef & (1 << 16)),
        "mouseover_id": ec[5] + ec[6] * M18,
        "np_api_ok": bool(ef & (1 << 10)),
        "np_any_secret": bool(ef & (1 << 11)),
        "np_rect_ok": bool(ef & (1 << 12)),
        "nameplates": nps,
        "total_plates": ec[19] & 511,
        "total_npc_plates": (ec[19] >> 9) & 511,
        "checksum": ec[20],
        "cells": ec,
    }


def _put36(cells, i, v):
    v = int(v)
    if not 0 <= v < M36:
        v = 0
    cells[i] = v % M18
    cells[i + 1] = v // M18


def heading_to_facing_raw(h):
    return rnd(((270.0 - h) % 360.0) / 360.0 * M18) % M18


def facing_raw_to_heading(raw):
    return (270.0 - raw * 360.0 / M18) % 360.0


def _range_bits(lst):
    if lst is None:
        return 0
    r = 0
    for i, b in enumerate(lst[:5]):
        if b:
            r |= 1 << i
    return r | (1 << 5)


def encode_cells(f):
    """fields dict -> list of 45 cell values (anchor cells hold 0)."""
    cells = [0] * NCELLS
    cells[2] = VERSION_V
    for k, l in enumerate(CAL_LEVELS):
        cells[3 + k] = (l << 12) | (l << 6) | l
    cells[11] = int(f.get("counter", 0)) % M18

    f1 = int(f.get("flags1", 0))
    f2 = int(f.get("flags2", 0))
    for name in f.get("flags", []) or []:
        if name in F1BIT:
            f1 |= 1 << F1BIT[name]
        elif name in F2BIT:
            f2 |= 1 << F2BIT[name]
        else:
            raise ValueError("unknown flag " + name)
    cells[12] = f1 & (M18 - 1)
    cells[13] = f2 & (M18 - 1)

    cells[14] = c18(f.get("map_id", 0) or 0)
    if f.get("map_x") is not None:
        cells[15] = c18(rnd(f["map_x"] * 2500))
    if f.get("map_y") is not None:
        cells[16] = c18(rnd(f["map_y"] * 2500))

    if f.get("facing_raw") is not None:
        cells[17] = int(f["facing_raw"]) % M18
    elif f.get("facing_rad") is not None:
        cells[17] = rnd(f["facing_rad"] / (2 * math.pi) * M18) % M18
    elif f.get("heading_deg") is not None:
        cells[17] = heading_to_facing_raw(f["heading_deg"])

    cells[18] = c18(rnd(f.get("speed", 0) * 1000))
    cells[19] = c18(rnd(f.get("run_speed", 0) * 1000))
    cells[20] = max(0, min(1000, int(f.get("health_permille", 0))))
    cells[21] = max(0, min(1000, int(f.get("breath_permille", 0))))
    _put36(cells, 22, f.get("target_id", 0) or 0)
    _put36(cells, 24, f.get("npc_id", 0) or 0)
    _put36(cells, 26, f.get("soft_id", 0) or 0)
    cells[28] = c18(f.get("interact_type", 0) or 0)
    et = f.get("err_type")
    cells[29] = 0 if et is None else c18(et + 1)
    cells[30] = int(f.get("err_count", 0)) % M18
    cells[31] = int(f.get("player_hash", 0)) % M18
    if f.get("world_a") is not None:
        _put36(cells, 32, rnd((f["world_a"] + 32768) * 1000))
    if f.get("world_b") is not None:
        _put36(cells, 34, rnd((f["world_b"] + 32768) * 1000))
    if f.get("world_z") is not None:
        cells[36] = c18(rnd((f["world_z"] + 5000) * 10))
    inst = f.get("instance_id")
    cells[37] = 0 if inst is None else c18(inst + 1)
    cells[38] = _range_bits(f.get("range_target")) | (_range_bits(f.get("range_soft")) << 6)
    cells[39] = int(f.get("time_ms", 0)) % M18
    fps = max(0, min(1023, int(f.get("fps", 0))))
    lat = max(0, min(255, rnd(f.get("latency_ms", 0) / 4.0)))
    cells[40] = fps | (lat << 10)
    cid = int(f.get("class_id", 0))
    if not 0 <= cid <= 15:
        cid = 0                      # as the addon: does not fit bits 7..10
    z = f.get("mm_zoom")
    zbits = 0 if z is None or not 0 <= int(z) <= 7 else (int(z) << 11) | (1 << 14)
    ms = int(f.get("mm_set", 0) or 0)
    if zbits == 0 or not 1 <= ms <= 5:
        ms = 0                       # as the addon: MMSET only with a valid zoom
    cells[41] = (int(f.get("level", 0)) & 127) | (cid << 7) | zbits | (ms << 15)
    cells[41] = c18(cells[41])
    cells[42] = checksum(cells)
    return cells


def cells_to_colors(cells):
    out = []
    for i in range(NCELLS):
        out.append(ANCHORS[i] if i in ANCHORS else value_to_rgb(cells[i]))
    return out


def encode(fields):
    """fields dict -> list of 45 (r, g, b)"""
    return cells_to_colors(encode_cells(fields))


def _anchor_ok(rgb, ref, tol=40):
    return all(abs(a - b) <= tol for a, b in zip(rgb[:3], ref))


def decode(colors, use_cal=True):
    """list of 45 (r, g, b) -> fields dict (key ok False plus error on failure)"""
    if len(colors) != NCELLS:
        return {"ok": False, "error": "need 45 cells"}
    for i, ref in ANCHORS.items():
        if not _anchor_ok(colors[i], ref):
            return {"ok": False, "error": "anchor %d is %r" % (i, tuple(colors[i][:3]))}
    cols = [tuple(c[:3]) for c in colors]
    calerr = cal_error(cols)
    if use_cal and calerr > 1.0:
        fits = calibration(cols)
        if fits is None:
            return {"ok": False, "error": "calibration unusable"}
        cols = [tuple(fits[ch][0] * c[ch] + fits[ch][1] for ch in range(3)) for c in cols]
    cells = [0 if i in ANCHORS else rgb_to_value(c) for i, c in enumerate(cols)]
    for k, l in enumerate(CAL_LEVELS):
        if cells[3 + k] != (l << 12) | (l << 6) | l:
            return {"ok": False, "error": "CAL%d decodes as %d" % (k, cells[3 + k]), "cells": cells}
    if cells[2] != VERSION_V:
        return {"ok": False, "error": "version cell %d" % cells[2], "cells": cells}
    if checksum(cells) != cells[42]:
        return {"ok": False, "error": "checksum %d != %d" % (checksum(cells), cells[42]), "cells": cells}

    d = {"ok": True, "error": None, "version": cells[2] >> 12, "cal_error": calerr, "cells": cells}
    d["counter"] = cells[11]
    d["flags1"] = cells[12]
    d["flags2"] = cells[13]
    d["flags"] = [n for n, b in F1BIT.items() if cells[12] >> b & 1] + \
                 [n for n, b in F2BIT.items() if cells[13] >> b & 1]
    d["map_id"] = cells[14]
    d["map_x"] = cells[15] / 2500.0
    d["map_y"] = cells[16] / 2500.0
    d["facing_raw"] = cells[17]
    d["facing_rad"] = cells[17] / M18 * 2 * math.pi
    d["heading_deg"] = facing_raw_to_heading(cells[17])
    d["speed"] = cells[18] / 1000.0
    d["run_speed"] = cells[19] / 1000.0
    d["health_permille"] = cells[20]
    d["breath_permille"] = cells[21]
    d["target_id"] = cells[22] + cells[23] * M18
    d["npc_id"] = cells[24] + cells[25] * M18
    d["soft_id"] = cells[26] + cells[27] * M18
    d["interact_type"] = cells[28]
    d["err_type"] = None if cells[29] == 0 else cells[29] - 1
    d["err_count"] = cells[30]
    d["player_hash"] = cells[31]
    wa = cells[32] + cells[33] * M18
    wb = cells[34] + cells[35] * M18
    d["world_a"] = wa / 1000.0 - 32768
    d["world_b"] = wb / 1000.0 - 32768
    d["world_z"] = cells[36] / 10.0 - 5000
    d["instance_id"] = None if cells[37] == 0 else cells[37] - 1
    rb = cells[38]
    d["range_bits"] = rb
    d["range_target"] = [bool(rb >> i & 1) for i in range(5)] if rb >> 5 & 1 else None
    d["range_soft"] = [bool(rb >> (6 + i) & 1) for i in range(5)] if rb >> 11 & 1 else None
    d["time_ms"] = cells[39]
    d["fps"] = cells[40] & 1023
    d["latency_ms"] = (cells[40] >> 10 & 255) * 4
    d["level"] = cells[41] & 127
    d["class_id"] = cells[41] >> 7 & 15
    d["mm_zoom"] = (cells[41] >> 11 & 7) if cells[41] >> 14 & 1 else None
    ms = cells[41] >> 15 & 7
    d["mm_set"] = ms if (cells[41] >> 14 & 1) and ms <= 5 else 0
    d["checksum"] = cells[42]
    return d


# ---------------------------------------------------------------- pictures

CANVAS = (2370, 1333)


def draw_strip(img, colors, scale=6, x0=2, y0=2):
    from PIL import ImageDraw
    dr = ImageDraw.Draw(img)
    for i, c in enumerate(colors):
        x = x0 + i * scale
        dr.rectangle([x, y0, x + scale - 1, y0 + scale - 1], fill=tuple(c))
    return img


def draw_ext_strip(img, ext_colors, scale=6, x0=2, y0=2):
    """Draw Row 2 (24 cells) at 4 * scale below Row 1 top (y 26..31, cleanly below BarWatchHud at y 12..17)."""
    return draw_strip(img, ext_colors, scale=scale, x0=x0, y0=y0 + 4 * scale)


def _is(rgb, kind):
    r, g, b = rgb[:3]
    if kind == "magenta":
        return r >= 200 and g <= 60 and b >= 200
    if kind == "green":
        return r <= 60 and g >= 200 and b <= 60
    if kind == "cyan":
        return r <= 60 and g >= 200 and b >= 200
    if kind == "yellow":
        return r >= 200 and g >= 200 and b <= 60
    return False


def locate_candidates(img, search_w=700, search_h=120):
    """Yield possible strip positions (x0, y0, pitch, size) of cell 0 found by
    the four anchors, top-left corner first, then the whole picture."""
    img = img.convert("RGB")
    W, H = img.size
    px = img.load()
    regions = [(min(W, search_w), min(H, search_h)), (W, H)]
    tried = set()
    for (sw, sh) in regions:
        for y in range(sh):
            for x in range(sw):
                if (x, y) in tried or not _is(px[x, y], "magenta"):
                    continue
                # only the top-left pixel of a magenta block starts a candidate
                if x > 0 and _is(px[x - 1, y], "magenta"):
                    continue
                if y > 0 and _is(px[x, y - 1], "magenta"):
                    continue
                tried.add((x, y))
                w = 0
                while x + w < W and _is(px[x + w, y], "magenta"):
                    w += 1
                h = 0
                while y + h < H and _is(px[x, y + h], "magenta"):
                    h += 1
                if w < 2 or h < 2 or abs(w - h) > max(2, w // 3):
                    continue
                cy = y + h // 2
                # cell 43 (cyan) must start where a pitch close to the magenta
                # width puts it; data cells may also look cyan, so every
                # cyan run start in that window is tried and verified
                xs = int(x + 43 * (0.6 * w))
                xe = min(W - 1, int(x + 43 * (1.6 * w + 1)))
                for xc in range(max(x + w, xs), xe + 1):
                    if not _is(px[xc, cy], "cyan") or _is(px[xc - 1, cy], "cyan"):
                        continue
                    pitch = (xc - x) / 43.0
                    g = px[int(x + 1.5 * pitch), cy]
                    yl = px[min(W - 1, int(x + 44.5 * pitch)), cy]
                    if not (_is(g, "green") and _is(yl, "yellow")):
                        continue
                    yield (x, y, pitch, h)


def locate(img):
    """first anchor match or None (read_image also checks the decode)"""
    for loc in locate_candidates(img):
        return loc
    return None


def sample_cells(img, loc, ncells=NCELLS):
    img = img.convert("RGB")
    px = img.load()
    W, H = img.size
    x0, y0, pitch, size = loc
    out = []
    inset = max(0, int(pitch * 0.25))
    for i in range(ncells):
        xa = int(round(x0 + i * pitch)) + inset
        xb = int(round(x0 + (i + 1) * pitch)) - 1 - inset
        ya = int(round(y0)) + inset
        yb = int(round(y0)) + int(round(size)) - 1 - inset
        if xb < xa:
            xa = xb = int(x0 + (i + 0.5) * pitch)
        if yb < ya:
            ya = yb = int(y0 + size / 2)
        s = [0, 0, 0]
        n = 0
        for yy in range(max(0, ya), min(H - 1, yb) + 1):
            for xx in range(max(0, xa), min(W - 1, xb) + 1):
                p = px[xx, yy]
                s[0] += p[0]; s[1] += p[1]; s[2] += p[2]
                n += 1
        out.append(tuple(v / float(n) for v in s) if n else (0.0, 0.0, 0.0))
    return out


def read_image(img):
    first = None
    for loc in locate_candidates(img):
        cols = sample_cells(img, loc, NCELLS)
        d = decode(cols)
        d["strip_at"] = [loc[0], loc[1]]
        d["pitch"] = loc[2]
        if d["ok"]:
            # Try optional Row 2 at y0 + 4 * pitch (below BarWatchHud) using Row 1's calibration when needed
            fits = calibration(cols) if d.get("cal_error", 0.0) > 1.0 else None
            ext_loc = (loc[0], loc[1] + 4.0 * loc[2], loc[2], loc[3])
            ecols = sample_cells(img, ext_loc, NEXTCELLS)
            ed = decode_ext(ecols, expected_counter=d["counter"], cal_fits=fits)
            if ed.get("ok"):
                d["ext"] = ed
            return d
        if first is None:
            first = d
    return first or {"ok": False, "error": "strip not found"}


# ---------------------------------------------------------------- presets

def _hash(guid):
    h = 0
    for b in guid.encode("ascii"):
        h = (h * 33 + b) % M18
    return h


PRESETS = {
    # standing in Stormwind, soft target on an NPC, no window open, but the
    # chat edit box is open and has the keyboard focus (a stray click)
    "a": {"counter": 12345, "flags": ["POS_VALID", "FACING_VALID", "WORLD_VALID", "HEALTH_VALID",
                                      "SOFT_EXISTS", "FULL_CONTROL", "RESTING",
                                      "KEYBOARD_FOCUS", "CHAT_EDIT"],
          "map_id": 1453, "map_x": 51.5012, "map_y": 69.2034, "heading_deg": 142.3,
          "speed": 0.0, "run_speed": 7.0, "health_permille": 1000, "breath_permille": 0,
          "soft_id": 1719, "err_count": 0, "player_hash": _hash("Player-1234-0ABCDEF0"),
          "world_a": -8651.25, "world_b": 512.75, "world_z": 92.5, "instance_id": 0,
          "range_target": None, "range_soft": [True, True, True, True, True],
          "time_ms": 81234, "fps": 60, "latency_ms": 48, "level": 7, "class_id": 2, "mm_zoom": 0},
    # walking with a merchant window open (NPC id above 18 bits)
    "b": {"counter": 262143, "flags": ["POS_VALID", "FACING_VALID", "WORLD_VALID", "HEALTH_VALID",
                                       "MOVING", "INDOORS", "NPC_EXISTS", "SOFT_EXISTS",
                                       "TARGET_EXISTS", "WIN_MERCHANT", "FULL_CONTROL"],
          "map_id": 1453, "map_x": 61.0987, "map_y": 71.5530, "heading_deg": 270.0,
          "speed": 7.0, "run_speed": 7.0, "health_permille": 873,
          "target_id": 257036, "npc_id": 257036, "soft_id": 257036, "interact_type": 5,
          "err_type": 50, "err_count": 3, "player_hash": _hash("Player-1234-0ABCDEF0"),
          "world_a": -8796.5, "world_b": 820.125, "world_z": 96.3, "instance_id": 0,
          "range_target": [True, True, True, True, True], "range_soft": [True, True, True, True, True],
          "time_ms": 140001, "fps": 58, "latency_ms": 52, "level": 12, "class_id": 3, "mm_zoom": 2},
    # in the canal: swimming, submerged, breath running out, a hostile target,
    # in combat (so the range bits are not valid and health is secret)
    "c": {"counter": 99001, "flags": ["POS_VALID", "FACING_VALID", "WORLD_VALID", "IN_COMBAT",
                                      "SWIMMING", "SUBMERGED", "MOVING", "BREATH_ACTIVE",
                                      "TARGET_EXISTS", "TARGET_HOSTILE", "FULL_CONTROL"],
          "map_id": 1453, "map_x": 55.9600, "map_y": 69.3000, "heading_deg": 3.75,
          "speed": 4.722, "run_speed": 7.0, "health_permille": 0, "breath_permille": 412,
          "target_id": 1158, "err_type": 0, "err_count": 17, "player_hash": _hash("Player-1234-0ABCDEF0"),
          "world_a": -8760.4, "world_b": 640.2, "world_z": 88.1, "instance_id": 0,
          "range_target": None, "range_soft": None,
          "time_ms": 262000, "fps": 45, "latency_ms": 60, "level": 12, "class_id": 3, "mm_zoom": None},
}


def _jsonable(d):
    return {k: v for k, v in d.items() if k not in ("cells",)}


def cmd_render(a):
    from PIL import Image
    if a.json:
        with open(a.json, "r") as fh:
            fields = json.load(fh)
    else:
        fields = PRESETS[a.preset]
    colors = encode(fields)
    if a.on:
        img = Image.open(a.on).convert("RGB").copy()
    else:
        img = Image.new("RGB", CANVAS, (0, 0, 0))
    draw_strip(img, colors, a.scale)
    if fields.get("ext"):
        draw_ext_strip(img, encode_ext(fields["ext"], counter=fields.get("counter", 0)), a.scale)
    img.save(a.out)
    dec = decode(colors)
    out_json = os.path.splitext(a.out)[0] + ".json"
    with open(out_json, "w", newline="\n") as fh:
        json.dump({"input": fields, "decoded": _jsonable(dec), "cells": dec.get("cells"),
                   "scale": a.scale, "strip_at": [2, 2], "on": a.on}, fh, indent=1)
        fh.write("\n")
    print("wrote %s and %s (ok=%s)" % (a.out, out_json, dec["ok"]))
    return 0


def _fmt(d):
    lines = []
    for k in ["ok", "error", "strip_at", "pitch", "cal_error", "version", "counter", "flags1", "flags2",
              "flags", "map_id", "map_x", "map_y", "facing_raw", "heading_deg", "speed", "run_speed",
              "health_permille", "breath_permille", "target_id", "npc_id", "soft_id", "interact_type",
              "err_type", "err_count", "player_hash", "world_a", "world_b", "world_z", "instance_id",
              "range_bits", "range_target", "range_soft", "time_ms", "fps", "latency_ms", "level",
              "class_id", "mm_zoom", "mm_set", "checksum"]:
        if k in d:
            v = d[k]
            if k in ("map_x", "map_y"):
                v = "%.4f" % v
            elif k in ("flags1", "flags2"):
                v = "0x%05X" % v
            elif k == "heading_deg":
                v = "%.3f" % v
            elif isinstance(v, float):
                v = "%.4f" % v if k != "pitch" else "%.3f" % v
            lines.append("%s=%s" % (k, v))
    if d.get("ext") and d["ext"].get("ok"):
        ex = d["ext"]
        lines.append("ext=2 mouseover_id=%d ext_flags=0x%05X np=%d/%d/%d" % (
            ex["mouseover_id"], ex["ext_flags"], len(ex["nameplates"]),
            ex["total_npc_plates"], ex["total_plates"]))
        if ex["nameplates"]:
            lines.append("ext_plates=" + ",".join(
                "%d@%.3f,%.3f" % (p["id"], p["u"], p["v"]) for p in ex["nameplates"]))
    return "\n".join(lines)


def cmd_read(a):
    from PIL import Image
    d = read_image(Image.open(a.png))
    print(_fmt(d))
    return 0 if d.get("ok") else 1


# ---------------------------------------------------------------- selftest

def _random_cells(rng):
    cells = [rng.randrange(M18) for _ in range(NCELLS)]
    for i in ANCHORS:
        cells[i] = 0
    cells[2] = VERSION_V
    for k, l in enumerate(CAL_LEVELS):
        cells[3 + k] = (l << 12) | (l << 6) | l
    cells[42] = checksum(cells)
    return cells


def selftest():
    from PIL import Image
    rng = random.Random(20261114)
    fails = []
    n = 0

    def check(cond, what):
        nonlocal n
        n += 1
        if not cond:
            fails.append(what)

    # 1. raw random round trips through colours
    for t in range(3000):
        cells = _random_cells(rng)
        d = decode(cells_to_colors(cells))
        check(d["ok"] and d["cells"] == cells, "raw roundtrip %d" % t)

    # 2. field round trips (decode -> encode gives the same cells)
    for t in range(2000):
        f = {"counter": rng.randrange(M18), "flags1": rng.randrange(M18), "flags2": rng.randrange(1 << 18),
             "map_id": rng.randrange(M18), "map_x": rng.uniform(0, 100), "map_y": rng.uniform(0, 100),
             "heading_deg": rng.uniform(0, 360), "speed": rng.uniform(0, 60), "run_speed": rng.uniform(0, 60),
             "health_permille": rng.randrange(1001), "breath_permille": rng.randrange(1001),
             "target_id": rng.randrange(M36), "npc_id": rng.randrange(M36), "soft_id": rng.randrange(M36),
             "interact_type": rng.randrange(100), "err_type": rng.choice([None, rng.randrange(1000)]),
             "err_count": rng.randrange(M18), "player_hash": rng.randrange(M18),
             "world_a": rng.uniform(-32768, 32000), "world_b": rng.uniform(-32768, 32000),
             "world_z": rng.uniform(-5000, 20000), "instance_id": rng.choice([None, rng.randrange(3000)]),
             "range_target": rng.choice([None, [rng.random() < .5 for _ in range(5)]]),
             "range_soft": rng.choice([None, [rng.random() < .5 for _ in range(5)]]),
             "time_ms": rng.randrange(M18), "fps": rng.randrange(1024), "latency_ms": rng.randrange(1021),
             "level": rng.randrange(128), "class_id": rng.randrange(16),
             "mm_zoom": rng.choice([None, rng.randrange(8)]), "mm_set": rng.randrange(6)}
        c1 = encode_cells(f)
        d = decode(encode(f))
        ok = d["ok"] and encode_cells(d) == c1
        ok = ok and abs(d["map_x"] - f["map_x"]) <= 0.0002 and abs(d["map_y"] - f["map_y"]) <= 0.0002
        hd = abs((d["heading_deg"] - f["heading_deg"] + 180) % 360 - 180)
        ok = ok and hd <= 360.0 / M18
        ok = ok and d["target_id"] == f["target_id"] and d["npc_id"] == f["npc_id"]
        ok = ok and abs(d["world_a"] - f["world_a"]) <= 0.0005 and d["err_type"] == f["err_type"]
        ok = ok and d["instance_id"] == f["instance_id"] and d["range_target"] == f["range_target"]
        ok = ok and d["mm_zoom"] == f["mm_zoom"] and d["class_id"] == f["class_id"] and d["level"] == f["level"]
        ok = ok and d["mm_set"] == (f["mm_set"] if f["mm_zoom"] is not None else 0)
        check(ok, "field roundtrip %d" % t)

    # 3. edge values
    edges = [
        {},
        {"counter": M18 - 1, "flags1": M18 - 1, "flags2": (1 << 18) - 1, "map_id": M18 - 1,
         "map_x": 100.0, "map_y": 100.0, "facing_raw": M18 - 1, "speed": 262.143, "run_speed": 262.143,
         "health_permille": 1000, "breath_permille": 1000, "target_id": M36 - 1, "npc_id": M36 - 1,
         "soft_id": M36 - 1, "interact_type": M18 - 1, "err_type": M18 - 2, "err_count": M18 - 1,
         "player_hash": M18 - 1, "world_a": (M36 - 1) / 1000.0 - 32768, "world_b": -32768.0,
         "world_z": (M18 - 1) / 10.0 - 5000, "instance_id": M18 - 2,
         "range_target": [True] * 5, "range_soft": [True] * 5, "time_ms": M18 - 1, "fps": 1023,
         "latency_ms": 1020, "level": 127, "class_id": 15, "mm_zoom": 7},
        {"target_id": M18, "npc_id": M18 - 1, "soft_id": 257036},
        {"target_id": 1 << 35, "npc_id": (1 << 35) + 1},
        {"range_target": [False] * 5, "range_soft": None},
    ]
    for t, f in enumerate(edges):
        d = decode(encode(f))
        check(d["ok"] and encode_cells(d) == encode_cells(f), "edge %d" % t)
    d = decode(encode(edges[1]))
    check(d["target_id"] == M36 - 1 and d["world_a"] == (M36 - 1) / 1000.0 - 32768, "36-bit max")
    d = decode(encode(edges[2]))
    check(d["target_id"] == M18 and d["cells"][22] == 0 and d["cells"][23] == 1, "36-bit split")
    check(decode(encode({"soft_id": 257036}))["cells"][27] == 0, "257036 hi cell")
    check(decode(encode({"npc_id": 257036}))["npc_id"] == 257036, "257036 decode")
    # LEVEL_CLASS packing: level 0..6, class 7..10, zoom 11..13, zoom valid 14
    check(encode_cells({"level": 127, "class_id": 15, "mm_zoom": 7})[41] == M18 - 1 - (1 << 15) - (1 << 16) - (1 << 17),
          "level_class all ones")
    check(encode_cells({"level": 60, "class_id": 13, "mm_zoom": 5})[41] == 60 | 13 << 7 | 5 << 11 | 1 << 14,
          "level_class layout")
    d = decode(encode({"level": 5, "class_id": 3, "mm_zoom": 0}))
    check(d["mm_zoom"] == 0 and d["class_id"] == 3 and d["level"] == 5, "zoom 0 valid")
    d = decode(encode({"level": 5, "class_id": 3}))
    check(d["mm_zoom"] is None and d["cells"][41] == 5 | 3 << 7, "zoom not valid")
    check(decode(encode({"class_id": 16, "mm_zoom": 2}))["class_id"] == 0, "class id above 15 -> 0")
    # MMSET (addon 1.2): bits 15..17, only with a valid zoom, 6 / 7 read as 0
    for ms in range(6):
        d = decode(encode({"mm_zoom": 3, "mm_set": ms}))
        check(d["ok"] and d["mm_set"] == ms and d["cells"][41] == 3 << 11 | 1 << 14 | ms << 15, "mm_set %d" % ms)
    check(decode(encode({"mm_set": 2}))["mm_set"] == 0, "mm_set without zoom -> 0")
    check(decode(encode({"mm_zoom": 5, "mm_set": 7}))["cells"][41] == 5 << 11 | 1 << 14, "mm_set 7 not encoded")
    raw = encode_cells({"mm_zoom": 5})
    for ms in (6, 7):
        raw[41] = 5 << 11 | 1 << 14 | ms << 15
        raw[42] = checksum(raw)
        d = decode(cells_to_colors(raw))
        check(d["ok"] and d["mm_set"] == 0 and d["mm_zoom"] == 5, "mm_set %d -> 0" % ms)
    d = decode(encode({"flags": ["KEYBOARD_FOCUS", "CHAT_EDIT"]}))
    check(d["flags2"] == (1 << 16) | (1 << 17), "focus bits 16 and 17")
    for name in FLAGS1 + FLAGS2:
        d = decode(encode({"flags": [name]}))
        check(d["ok"] and d["flags"] == [name], "flag " + name)
    # heading conversions of the spec
    for h in [0.0, 90.0, 142.3, 180.0, 270.0, 359.99]:
        raw = heading_to_facing_raw(h)
        check(abs((facing_raw_to_heading(raw) - h + 180) % 360 - 180) < 0.002, "heading %s" % h)
    check(heading_to_facing_raw(270.0) == 0, "north is facing 0")
    check(heading_to_facing_raw(180.0) == M18 // 4, "west is facing pi/2 (ccw)")

    # 4. checksum failure detection: any single cell 11..42 changed by one step
    base = encode_cells(PRESETS["b"])
    for i in range(11, 43):
        for delta in (1, 64, 4096, -1):
            cells = list(base)
            cells[i] = (cells[i] + delta) % M18
            d = decode(cells_to_colors(cells))
            check(not d["ok"] and "checksum" in (d["error"] or ""), "checksum detect cell %d %+d" % (i, delta))
    bad = cells_to_colors(base)
    bad[0] = (0, 0, 0)
    check(not decode(bad)["ok"], "anchor missing detected")

    # 5. +-1 byte noise on every single channel, and on all channels at once
    for preset in PRESETS.values():
        cols = encode(preset)
        ref = decode(cols)
        for i in range(NCELLS):
            for ch in range(3):
                for dlt in (1, -1):
                    c = [list(x) for x in cols]
                    c[i][ch] = max(0, min(255, c[i][ch] + dlt))
                    d = decode([tuple(x) for x in c])
                    check(d["ok"] and d["cells"] == ref["cells"], "noise cell %d ch %d %+d" % (i, ch, dlt))
        for t in range(200):
            c = [tuple(max(0, min(255, v + rng.choice((-1, 0, 1)))) for v in x) for x in cols]
            d = decode(c)
            check(d["ok"] and d["cells"] == ref["cells"], "all-channel noise %d" % t)
    # a global gain/offset error is fixed by the CAL cells
    cols = encode(PRESETS["a"])
    dist = [x if i in ANCHORS else tuple(max(0, min(255, int(round(v * 0.93 + 5)))) for v in x)
            for i, x in enumerate(cols)]
    d = decode(dist)
    check(d["ok"] and d["cells"] == decode(cols)["cells"], "CAL gain/offset correction")

    # 6. render + read on pictures (black canvas, scales 6 and 4, offset strip)
    for scale in (6, 4, 9):
        img = Image.new("RGB", CANVAS, (0, 0, 0))
        draw_strip(img, encode(PRESETS["b"]), scale)
        d = read_image(img)
        check(d["ok"] and d["cells"] == encode_cells(PRESETS["b"]) and d["strip_at"] == [2, 2],
              "picture read scale %d" % scale)
    img = Image.new("RGB", (800, 300), (40, 90, 200))
    draw_strip(img, encode(PRESETS["c"]), 6, 120, 77)
    d = read_image(img)
    check(d["ok"] and d["strip_at"] == [120, 77], "picture read offset strip")

    # 7. NavHud 2.0 Row 2 (mouseover + up to 4 NPC nameplates) round trips, checksum, picture read
    sample_ext = {
        "mouseover_exists": True,
        "mouseover_hostile": False,
        "mouseover_dead": False,
        "mouseover_secret": False,
        "mouseover_range": [True, True, True, True, False],
        "mouseover_id": 257036,
        "np_api_ok": True,
        "np_any_secret": False,
        "np_rect_ok": True,
        "nameplates": [
            {"id": 7917, "u": 0.502, "v": 0.440},
            {"id": 6171, "u": 0.610, "v": 0.485},
            {"id": 1212, "u": 0.390, "v": 0.515},
            {"id": 270581, "u": 0.250, "v": 0.300},
        ],
        "total_plates": 9,
        "total_npc_plates": 6,
    }
    ec_raw = encode_ext_cells(sample_ext, counter=PRESETS["b"]["counter"])
    ed = decode_ext(ext_cells_to_colors(ec_raw), expected_counter=PRESETS["b"]["counter"])
    check(ed["ok"] and ed["mouseover_id"] == 257036 and len(ed["nameplates"]) == 4
          and ed["nameplates"][0]["id"] == 7917 and abs(ed["nameplates"][0]["u"] - 0.502) < 0.003
          and ed["nameplates"][3]["id"] == 270581 and ed["total_plates"] == 9 and ed["total_npc_plates"] == 6,
          "row2 direct roundtrip")
    # Counter mismatch must be rejected
    ed_bad_c = decode_ext(ext_cells_to_colors(ec_raw), expected_counter=1)
    check(not ed_bad_c["ok"] and "counter" in (ed_bad_c["error"] or ""), "row2 counter mismatch rejected")
    # Checksum tampering must be rejected
    ec_tamper = list(ec_raw)
    ec_tamper[5] = (ec_tamper[5] + 1) % M18
    ed_tamper = decode_ext(ext_cells_to_colors(ec_tamper), expected_counter=PRESETS["b"]["counter"])
    check(not ed_tamper["ok"] and "checksum" in (ed_tamper["error"] or ""), "row2 checksum detect")
    # Picture read with Row 1 + Row 2 at multiple scales
    for scale in (6, 4, 9):
        img2 = Image.new("RGB", CANVAS, (20, 30, 40))
        draw_strip(img2, encode(PRESETS["b"]), scale)
        draw_ext_strip(img2, encode_ext(sample_ext, counter=PRESETS["b"]["counter"]), scale)
        d2 = read_image(img2)
        check(d2["ok"] and "ext" in d2 and d2["ext"]["ok"] and d2["ext"]["mouseover_id"] == 257036
              and [p["id"] for p in d2["ext"]["nameplates"]] == [7917, 6171, 1212, 270581],
              "picture read row1+row2 scale %d" % scale)

    print("selftest: %d checks, %d failed" % (n, len(fails)))
    for f in fails[:20]:
        print("  FAIL", f)
    return 0 if not fails else 1


def main(argv=None):
    p = argparse.ArgumentParser(description="NavHud strip reference (NAV2_SPEC.md section 3)")
    sub = p.add_subparsers(dest="cmd")
    r = sub.add_parser("render")
    r.add_argument("--out", required=True)
    r.add_argument("--on")
    r.add_argument("--json")
    r.add_argument("--scale", type=int, default=6)
    r.add_argument("--preset", choices=sorted(PRESETS), default="a")
    rd = sub.add_parser("read")
    rd.add_argument("png")
    sub.add_parser("selftest")
    a = p.parse_args(argv)
    if a.cmd == "render":
        return cmd_render(a)
    if a.cmd == "read":
        return cmd_read(a)
    if a.cmd == "selftest":
        return selftest()
    p.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
