#!/usr/bin/env python3
# -*- coding: ascii -*-
"""navhud_probe_r2.py - Strictly read-only NavHud 2.0 Row 2 nameplate probe.

Phase 3 Track P3-B (B02 / B01 / U85):
  Evaluates whether NavHud 2.0 Row 2 (mouseover + up to 4 visible NPC nameplates
  with creatureId and normalized screen coords) is live and untainted by Midnight
  secret values (NpAnySecret == False) so Phase 3 can decide whether to replace
  brittle PNG nameplate templates (data/npc_labels/<id>.png).

Modes (ALL strictly read-only: NEVER sends keys, clicks, or mutates WoW files):
  1. Offline PNG probe:
       python navhud_probe_r2.py --png <file_or_dir> [--json] [--out report.json]
  2. Offline executor HUD log probe:
       python navhud_probe_r2.py --log <logfile> [--json]
  3. Live read-only HUD capture probe (ONLY for owner-approved borrow windows):
       python navhud_probe_r2.py --live-hud-exe nav_r33_ext.exe --samples 5 --gap 0.5

Pure ASCII, LF line endings, no tabs.
"""
from __future__ import print_function

import argparse
import glob
import io
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON_DIR = os.path.join(HERE, "addon")
def _image_decoder():
    # Import the PNG decoder only for PNG mode. navdrive uses the text parser.
    if ADDON_DIR not in sys.path:
        sys.path.append(ADDON_DIR)
    import navhud_ref
    return navhud_ref


VERDICT_USABLE = "USABLE"
VERDICT_BLOCKED_SECRET = "BLOCKED_SECRET"
VERDICT_NO_API = "NO_API"
VERDICT_NO_RECT = "NO_RECT"
VERDICT_NO_PLATES_VISIBLE = "NO_PLATES_VISIBLE"
VERDICT_ROW2_ABSENT = "ROW2_ABSENT"
VERDICT_NO_HUD = "NO_HUD"


def _probe_ext_from_image(img, r1):
    """Inspect Row 2 pixels even when counter/checksum fails so errors are explicit."""
    if r1.get("ext") and r1["ext"].get("ok"):
        return r1["ext"]
    loc = r1.get("strip_at")
    pitch = r1.get("pitch")
    if not loc or not pitch:
        return {"ok": False, "error": "no_strip_geometry"}
    ext_loc = (loc[0], loc[1] + 4.0 * pitch, pitch, pitch)
    navhud_ref = _image_decoder()
    ecols = navhud_ref.sample_cells(img, ext_loc, navhud_ref.NEXTCELLS)
    # Try without counter check first to distinguish absent anchors vs counter skew
    ed = navhud_ref.decode_ext(ecols, expected_counter=r1.get("counter"))
    return ed


def probe_png_image(img, source="<image>"):
    """Decode one PIL Image and return a normalized per-frame Row 1 + Row 2 record."""
    r1 = _image_decoder().read_image(img)
    rec = {
        "source": str(source),
        "kind": "png",
        "row1_ok": bool(r1.get("ok")),
        "row1_error": r1.get("error"),
        "counter": r1.get("counter"),
        "map_id": r1.get("map_id"),
        "row2_ok": False,
        "row2_error": None,
        "np_api_ok": False,
        "np_any_secret": False,
        "np_rect_ok": False,
        "mouseover_exists": False,
        "mouseover_secret": False,
        "mouseover_id": 0,
        "total_plates": 0,
        "total_npc_plates": 0,
        "nameplates": [],
    }
    if not rec["row1_ok"]:
        return rec

    ext = _probe_ext_from_image(img, r1)
    if ext and ext.get("ok"):
        rec["row2_ok"] = True
        rec["np_api_ok"] = bool(ext.get("np_api_ok"))
        rec["np_any_secret"] = bool(ext.get("np_any_secret"))
        rec["np_rect_ok"] = bool(ext.get("np_rect_ok"))
        rec["mouseover_exists"] = bool(ext.get("mouseover_exists"))
        rec["mouseover_secret"] = bool(ext.get("mouseover_secret"))
        rec["mouseover_id"] = int(ext.get("mouseover_id") or 0)
        rec["total_plates"] = int(ext.get("total_plates") or 0)
        rec["total_npc_plates"] = int(ext.get("total_npc_plates") or 0)
        rec["nameplates"] = [
            {
                "id": int(np_item.get("id") or 0),
                "u": round(float(np_item.get("u") or 0.0), 4),
                "v": round(float(np_item.get("v") or 0.0), 4),
            }
            for np_item in (ext.get("nameplates") or [])
        ]
    else:
        rec["row2_error"] = (ext or {}).get("error") or "row2_not_decoded"
    return rec


def probe_png_file(path):
    """Open and decode one PNG screenshot strictly read-only."""
    from PIL import Image
    with Image.open(path) as img:
        return probe_png_image(img.convert("RGB"), source=os.path.basename(path))


def parse_hud_line_r2(line, source="<hud>"):
    """Parse one executor 'hud result=ok ...' output line into a normalized frame record.

    Handles nav_r33_ext.exe Row 2 format:
      hud result=ok ... ext=2 mo=257036 ... np=3/5/7 ... 7917@0.501,0.440 ...
    plus optional diagnostic flags (np_api=1/0, np_secret=1/0, np_rect=1/0, mo_secret=1/0).
    """
    toks = str(line or "").strip().split()
    if not toks or toks[0] != "hud":
        return None
    kv = {}
    bare = []
    for tok in toks[1:]:
        if "=" in tok:
            k, v = tok.split("=", 1)
            kv[k.lower()] = v
        elif "@" in tok:
            bare.append(tok)

    # StepHud's machine line is nps=id@u,v,id@u,v, not the indented
    # human-readable plates=id@u,v(px,py). Keep legacy bare tokens too.
    nps = []
    packed = "nps" in kv
    parts = kv["nps"].split(",") if packed else []
    entries = [",".join(parts[i:i + 2]) for i in range(0, len(parts), 2)] if packed else bare
    for item in entries:
        try:
            cid, uv = item.split("@", 1)
            u, v = map(float, uv.split(","))
            if not cid.isascii() or not cid.isdigit() or not 0 < int(cid) < 2**36:
                raise ValueError
            if not (0 <= u <= 1 and 0 <= v <= 1):
                raise ValueError
            nps.append({"id": int(cid), "u": round(u, 4), "v": round(v, 4)})
        except ValueError:
            nps = []
            break

    row1_ok = kv.get("result") != "fail" and kv.get("ok", "1") not in ("0", "false")
    has_ext = kv.get("ext") == "2"
    shown = npc_tot = all_tot = 0
    if kv.get("np") and "/" in kv["np"]:
        parts = kv["np"].split("/")
        if len(parts) == 3:
            try:
                shown, npc_tot, all_tot = int(parts[0]), int(parts[1]), int(parts[2])
            except ValueError:
                pass

    def _flag_bool(key, default):
        if key not in kv:
            return default
        return kv[key].lower() not in ("0", "false", "no", "-")

    # Compact header mo_f is ExtFlags. An explicit secret bit always wins.
    flags = []
    valid = row1_ok and has_ext and len(nps) == shown and 0 <= shown <= 4
    for key in ("mo_f", "flags_ext", "mo_flags"):
        if key in kv:
            try:
                f = int(kv[key], 0)
                if not 0 <= f < 2**18:
                    raise ValueError
                flags.append(f)
            except ValueError:
                valid = False
    if packed and not flags and not ("np_sec" in kv or "np_secret" in kv):
        valid = False
    np_api_ok = (_flag_bool("np_api", bool(flags) or "np" in kv)
                 and all(f & (1 << 10) for f in flags))
    np_any_secret = (_flag_bool("np_secret", False) or _flag_bool("np_sec", False)
                     or any(f & (1 << 11) for f in flags))
    np_rect_ok = (_flag_bool("np_rect", bool(flags) or shown > 0)
                  and all(f & (1 << 12) for f in flags))
    if not valid:
        np_rect_ok = False
        nps = []

    raw_mo = kv.get("mo", kv.get("mouseover", ""))
    mo_id = int(raw_mo) if raw_mo.isdigit() else 0
    counter = kv.get("counter", kv.get("ctr", ""))
    return {
        "source": str(source),
        "kind": "hud_line",
        "row1_ok": bool(row1_ok),
        "row1_error": None if row1_ok else (kv.get("reason") or "hud_fail"),
        "counter": int(counter) if counter.isdigit() else None,
        "map_id": int(kv["map"]) if (kv.get("map") or "").isdigit() else None,
        "row2_ok": bool(has_ext),
        "row2_error": None if has_ext else "ext_absent",
        "np_api_ok": bool(np_api_ok),
        "np_any_secret": bool(np_any_secret),
        "np_rect_ok": bool(np_rect_ok),
        "mouseover_exists": mo_id > 0 or _flag_bool("mo_exists", False) or any(f & 1 for f in flags),
        "mouseover_secret": _flag_bool("mo_secret", False) or any(f & 8 for f in flags),
        "mouseover_id": mo_id,
        "total_plates": all_tot,
        "total_npc_plates": npc_tot,
        "nameplates": nps,
    }


def probe_log_file(path):
    """Extract and parse every 'hud ...' line from a log file."""
    frames = []
    with io.open(path, "r", encoding="utf-8", errors="replace") as f:
        for idx, line in enumerate(f, 1):
            s = line.strip()
            if s.startswith("hud ") or " hud result=" in s:
                pos = s.find("hud ")
                rec = parse_hud_line_r2(s[pos:], source="%s:%d" % (os.path.basename(path), idx))
                if rec is not None:
                    frames.append(rec)
    return frames


def summarize_probe(frames):
    """Aggregate frame records and produce the Phase 3 Go/No-Go nameplate verdict."""
    frames = list(frames or [])
    row1_ok = sum(1 for f in frames if f.get("row1_ok"))
    row2_ok = sum(1 for f in frames if f.get("row2_ok"))
    np_api_ok = sum(1 for f in frames if f.get("row2_ok") and f.get("np_api_ok"))
    np_secret = sum(1 for f in frames if f.get("row2_ok") and f.get("np_any_secret"))
    np_rect_ok = sum(1 for f in frames if f.get("row2_ok") and f.get("np_rect_ok"))
    mo_secret = sum(1 for f in frames if f.get("row2_ok") and f.get("mouseover_secret"))
    np_vis = sum(1 for f in frames if f.get("row2_ok") and len(f.get("nameplates") or []) > 0)
    max_plates = max([int(f.get("total_plates") or 0) for f in frames] or [0])
    max_npc_plates = max([int(f.get("total_npc_plates") or 0) for f in frames] or [0])
    err_counts = {}
    unique_ids = set()
    for f in frames:
        if f.get("row1_ok") and not f.get("row2_ok"):
            err = str(f.get("row2_error") or "unknown")
            err_counts[err] = err_counts.get(err, 0) + 1
        for np_item in (f.get("nameplates") or []):
            cid = int(np_item.get("id") or 0)
            if cid > 0:
                unique_ids.add(cid)

    if row1_ok == 0:
        verdict = VERDICT_NO_HUD
        rec_text = "No valid NavHud Row 1 strip decoded; confirm game screenshot / HUD visibility."
    elif row2_ok == 0:
        verdict = VERDICT_ROW2_ABSENT
        rec_text = (
            "Row 1 OK but Row 2 absent: client AddOns still runs NavHud v1.2. "
            "After owner updates Interface/AddOns/NavHud to v2.0.0 and /reload, re-run probe or /run NavHud_Probe()."
        )
    elif np_secret > 0:
        verdict = VERDICT_BLOCKED_SECRET
        rec_text = (
            "NpAnySecret=True observed: Midnight secret-value taint blocks nameplate GUID/rect reading. "
            "Keep PNG templates / soft-interact fallback; do NOT retire PNG nameplate templates."
        )
    elif np_api_ok == 0:
        verdict = VERDICT_NO_API
        rec_text = (
            "Row 2 decoded but C_NamePlate.GetNamePlates() returned unavailable/inaccessible table. "
            "Keep PNG templates / soft-interact."
        )
    elif any(f.get("row1_ok") and f.get("row2_ok") and f.get("np_api_ok")
             and f.get("np_rect_ok") and f.get("nameplates") for f in frames):
        verdict = VERDICT_USABLE
        rec_text = (
            "Row 2 nameplates USABLE (np_api_ok=True, np_any_secret=False, np_rect_ok=True): "
            "safe to replace brittle PNG nameplate templates with Row 2 creatureId + (u, v) in Phase 3."
        )
    elif max_npc_plates > 0:
        verdict = VERDICT_NO_RECT
        rec_text = (
            "NPC nameplates detected (total_npc_plates=%d) without usable GetCenter()/GetEffectiveScale() rects. "
            "Cannot click by Row 2 coordinates; keep PNG templates." % max_npc_plates
        )
    else:
        verdict = VERDICT_NO_PLATES_VISIBLE
        rec_text = (
            "Row 2 active and untainted (np_any_secret=False), but 0 NPC nameplates were visible in sampled frames. "
            "Enable friendly nameplates (Shift+V) near Stormwind NPCs and re-sample."
        )

    return {
        "verdict": verdict,
        "png_template_replacement_ready": verdict == VERDICT_USABLE,
        "frames_total": len(frames),
        "row1_ok": row1_ok,
        "row2_ok": row2_ok,
        "np_api_ok_frames": np_api_ok,
        "np_any_secret_frames": np_secret,
        "np_rect_ok_frames": np_rect_ok,
        "mouseover_secret_frames": mo_secret,
        "np_visible_frames": np_vis,
        "max_total_plates": max_plates,
        "max_total_npc_plates": max_npc_plates,
        "unique_np_ids": sorted(unique_ids),
        "row2_error_counts": err_counts,
        "recommendation": rec_text,
        "frames": frames,
    }


def run_live_readonly_probe(exe_path, outdir, samples=5, gap_s=0.5, stop_flag=None, runner=None):
    """Read-only live HUD sampler (runs ONLY 'hud' step; zero keys/clicks sent).

    Intended exclusively for owner-approved live verification windows.
    """
    samples = max(1, int(samples))
    gap_s = max(0.2, float(gap_s))
    frames = []
    for i in range(samples):
        if stop_flag and os.path.isfile(stop_flag):
            break
        if runner is not None:
            out = runner(exe_path, outdir, i)
        else:
            proc = subprocess.run(
                [exe_path, outdir, "hud"],
                capture_output=True,
                text=True,
                timeout=20,
            )
            out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        matched = None
        for ln in str(out or "").splitlines():
            s = ln.strip()
            if s.startswith("hud "):
                matched = parse_hud_line_r2(s, source="live_sample_%d" % (i + 1))
                if matched is not None:
                    break
        if matched is None:
            matched = {
                "source": "live_sample_%d" % (i + 1),
                "kind": "hud_line",
                "row1_ok": False,
                "row1_error": "no_hud_line",
                "row2_ok": False,
                "row2_error": "no_hud_line",
                "np_api_ok": False,
                "np_any_secret": False,
                "np_rect_ok": False,
                "mouseover_exists": False,
                "mouseover_secret": False,
                "mouseover_id": 0,
                "total_plates": 0,
                "total_npc_plates": 0,
                "nameplates": [],
            }
        frames.append(matched)
        if i + 1 < samples and runner is None:
            time.sleep(gap_s)
    return summarize_probe(frames)


def _expand_png_args(paths):
    out = []
    for p in paths or []:
        if os.path.isdir(p):
            out.extend(sorted(glob.glob(os.path.join(p, "*.png"))))
        elif any(ch in p for ch in "*?[]"):
            out.extend(sorted(glob.glob(p)))
        elif os.path.isfile(p):
            out.append(p)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Strictly read-only NavHud 2.0 Row 2 nameplate probe")
    ap.add_argument("--png", action="append", default=[], help="PNG file, glob, or directory to decode")
    ap.add_argument("--log", action="append", default=[], help="Executor log file containing 'hud ...' lines")
    ap.add_argument("--live-hud-exe", default="", help="Read-only live HUD executor (owner-approved window only)")
    ap.add_argument("--outdir", default=os.path.join(os.path.dirname(HERE), "logs", "nav2"))
    ap.add_argument("--samples", type=int, default=5, help="Live HUD samples (default 5)")
    ap.add_argument("--gap", type=float, default=0.5, help="Seconds between live HUD samples (default 0.5)")
    ap.add_argument("--json", action="store_true", help="Print JSON summary")
    ap.add_argument("--out", default="", help="Write JSON report to this path")
    args = ap.parse_args(argv)

    if args.live_hud_exe:
        stop_flag = os.path.join(args.outdir, "nav_stop.flag")
        report = run_live_readonly_probe(
            args.live_hud_exe, args.outdir, samples=args.samples, gap_s=args.gap, stop_flag=stop_flag
        )
    else:
        frames = []
        for png in _expand_png_args(args.png):
            frames.append(probe_png_file(png))
        for lg in args.log:
            if os.path.isfile(lg):
                frames.extend(probe_log_file(lg))
        report = summarize_probe(frames)

    if args.out:
        parent = os.path.dirname(os.path.abspath(args.out))
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        with io.open(args.out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, indent=2, sort_keys=True)
            f.write("\n")

    if args.json:
        compact = {k: v for k, v in report.items() if k != "frames"}
        print(json.dumps(compact, indent=2, sort_keys=True))
    else:
        print(
            "navhud_probe_r2 verdict=%s ready=%s frames=%d r1=%d r2=%d api=%d secret=%d rect=%d vis=%d ids=%s"
            % (
                report["verdict"],
                report["png_template_replacement_ready"],
                report["frames_total"],
                report["row1_ok"],
                report["row2_ok"],
                report["np_api_ok_frames"],
                report["np_any_secret_frames"],
                report["np_rect_ok_frames"],
                report["np_visible_frames"],
                report["unique_np_ids"],
            )
        )
        print("recommendation: %s" % report["recommendation"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
