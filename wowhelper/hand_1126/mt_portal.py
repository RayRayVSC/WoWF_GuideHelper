#!/usr/bin/env python3
# -*- coding: ascii -*-
"""mt_portal.py - (menu b10, 2026-11-27) the portal checks of hand_1126/mage_tower_tour_b5.sh v6. Reads a walk2 csv
and hud lines; sends nothing to the game except the read-only hud steps of 'settle' (the executor's "hud" step, run
by this process, never a key).

Why (logs of 2026-11-27): routes A and B of the tour end IN a portal. walk2 then reports offroute (or, in 2959,
kept steering for 15 s after the jump). The 01:20 rule "within 6 yd of where the portal puts it" judged tonight's four
passages right, but the tower's rooms overlap in the map plane (331's stand in the sanctum is 2.27 yd from route B's
landing 48.95,87.90), so the position alone cannot tell the rooms apart.

  judge  --csv <walk2 csv> --dest X,Y [--step 6] [--land 2.5] [--second 5]
         prints "MTPORTAL verdict=<w> jump=<0|1> row=<i> step_yd=<s> land_yd=<d> keys_before=<k> second_yd=<s2>
         rows_after=<n> moving_after=<0|1>"
         verdict: jumped      one step >= --step yd from the row before, the row before holding W (the key toward
                              the portal: critique S5, the jump row itself may show '-'), landing within --land yd of
                              the destination, and NO later step >= --second yd (critique M5: any second jump means
                              not through, whatever the end position)
                  second_jump a jump and then another step >= --second yd (01:22, walk2_2959.csv)
                  landfar     a jump that landed more than --land yd from the destination
                  nojump      no step >= --step yd (the portal did not fire)
                  nocsv       the csv cannot be read
  settle --exe <executor> --logs <dir> --steps "<prefix>;hud" --dest X,Y [--reads 8] [--gap 1.0] [--land 2.5]
         reads the hud --reads times, --gap s apart (one executor process per read, started by this process; at most
         --reads + 0 processes, no retries). Prints "MTSETTLE verdict=<w> reads=<n> pos=<x,y> dest_yd=<d>
         counter_ok=<0|1> span_s=<s>".
         verdict: settled  every read gave a position, all positions within 0.5 yd of each other, speed 0, the hud's
                           frame counter advanced at every read (a live game, not a freeze: in 2959 the position held
                           4.8 s and then jumped again), the reads span more than 5 s, and the last position lies
                           within --land yd of the destination
                  moved    a read 0.5 yd or more from the first one (a second jump: not through)
                  frozen   the counter did not advance between two reads
                  far      settled, but more than --land yd from the destination
                  nohud    a read without a position
Exit code 0 always (the verdict is the answer); 9 on bad arguments.
"""
import argparse
import math
import subprocess
import sys
import time

YD_X, YD_Y = 17.7, 11.8          # map 1453 yd per map unit
SETTLE_SPAN_MIN = 5.0            # the longest still stretch inside a freeze seen tonight: 4.8 s (walk2_2959.csv)
SETTLE_SAME_YD = 0.5


def yd(a, b):
    return math.hypot((a[0] - b[0]) * YD_X, (a[1] - b[1]) * YD_Y)


def read_csv(path):
    """[(ms, x, y, keys, speed, flags1)] of a walk2 csv, or None."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = [ln.strip() for ln in f if ln.strip()]
    except (OSError, IOError):
        return None
    if len(lines) < 2:
        return None
    head = lines[0].split(",")
    try:
        im, ix, iy, ik, isp, ifl = [head.index(c) for c in ("ms", "x", "y", "keys", "speed", "flags1")]
    except ValueError:
        return None
    rows = []
    for ln in lines[1:]:
        a = ln.split(",")
        try:
            rows.append((int(a[im]), float(a[ix]), float(a[iy]), a[ik], float(a[isp]), a[ifl]))
        except (ValueError, IndexError):
            return None
    return rows


def judge(rows, dest, step=6.0, land=2.5, second=5.0):
    """The portal verdict of one walk (see the module text). rows: read_csv()."""
    out = {"verdict": "nocsv", "jump": 0, "row": -1, "step_yd": 0.0, "land_yd": -1.0, "keys_before": "-",
           "second_yd": 0.0, "rows_after": 0, "moving_after": 0}
    if not rows:
        return out
    j = None
    for i in range(1, len(rows)):
        s = yd(rows[i - 1][1:3], rows[i][1:3])
        if s >= step and "W" in rows[i - 1][3]:
            j = i
            out.update(jump=1, row=i, step_yd=round(s, 2), keys_before=rows[i - 1][3],
                       land_yd=round(yd(rows[i][1:3], dest), 2))
            break
    if j is None:
        out["verdict"] = "nojump"
        return out
    out["rows_after"] = len(rows) - 1 - j
    s2 = 0.0
    for i in range(j + 1, len(rows)):
        s2 = max(s2, yd(rows[i - 1][1:3], rows[i][1:3]), yd(rows[j][1:3], rows[i][1:3]))
        if rows[i][3] != "-" or rows[i][4] > 0.0:
            out["moving_after"] = 1
    out["second_yd"] = round(s2, 2)
    if s2 >= second:
        out["verdict"] = "second_jump"
    elif out["land_yd"] > land:
        out["verdict"] = "landfar"
    else:
        out["verdict"] = "jumped"
    return out


def parse_hud(text):
    """dict of the 'hud result=ok' line, or None."""
    for ln in (text or "").splitlines():
        if "hud result=ok" in ln:
            d = {}
            for tok in ln[ln.find("hud result=ok"):].split():
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    d[k] = v
            return d
    return None


def settle(reads, dest, land=2.5):
    """reads: [(t_seconds, hud dict or None)] in time order. The settle verdict (see the module text)."""
    out = {"verdict": "nohud", "reads": len(reads), "pos": "-", "dest_yd": -1.0, "counter_ok": 0, "span_s": 0.0}
    pts, ctr = [], []
    for t, h in reads:
        if not h or "pos" not in h:
            return out
        try:
            x, y = [float(v) for v in h["pos"].split(",")[:2]]
        except ValueError:
            return out
        pts.append((t, (x, y), h.get("speed", ""), h.get("counter", "")))
    if not pts:
        return out
    out["pos"] = "%.4f,%.4f" % pts[-1][1]
    out["dest_yd"] = round(yd(pts[-1][1], dest), 2)
    out["span_s"] = round(pts[-1][0] - pts[0][0], 1)
    for t, p, sp, c in pts:
        if yd(p, pts[0][1]) >= SETTLE_SAME_YD:
            out["verdict"] = "moved"
            return out
    ok = True
    for i in range(1, len(pts)):
        try:
            if int(pts[i][3]) == int(pts[i - 1][3]):
                ok = False
        except ValueError:
            ok = False
    out["counter_ok"] = 1 if ok else 0
    if not ok:
        out["verdict"] = "frozen"
        return out
    if any(sp != "0.000" for t, p, sp, c in pts):
        out["verdict"] = "moved"
        return out
    if out["span_s"] <= SETTLE_SPAN_MIN:
        out["verdict"] = "frozen"          # not enough time to tell a still character from a short freeze
        return out
    out["verdict"] = "settled" if out["dest_yd"] <= land else "far"
    return out


def fmt(tag, d, keys):
    return tag + " " + " ".join("%s=%s" % (k, d[k]) for k in keys)


JUDGE_KEYS = ("verdict", "jump", "row", "step_yd", "land_yd", "keys_before", "second_yd", "rows_after", "moving_after")
SETTLE_KEYS = ("verdict", "reads", "pos", "dest_yd", "counter_ok", "span_s")


def xy(text):
    a = text.split(",")
    if len(a) != 2:
        raise ValueError(text)
    return float(a[0]), float(a[1])


def main(argv=None, run=None, clock=None, sleep=None):
    ap = argparse.ArgumentParser(description="portal checks of the mage tower tour")
    sub = ap.add_subparsers(dest="cmd")
    j = sub.add_parser("judge")
    j.add_argument("--csv", required=True)
    j.add_argument("--dest", required=True)
    j.add_argument("--step", type=float, default=6.0)
    j.add_argument("--land", type=float, default=2.5)
    j.add_argument("--second", type=float, default=5.0)
    s = sub.add_parser("settle")
    s.add_argument("--exe", required=True)
    s.add_argument("--logs", required=True)
    s.add_argument("--steps", required=True)
    s.add_argument("--dest", required=True)
    s.add_argument("--reads", type=int, default=8)
    s.add_argument("--gap", type=float, default=1.0)
    s.add_argument("--land", type=float, default=2.5)
    try:
        a = ap.parse_args(argv)
        dest = xy(a.dest)
    except (SystemExit, ValueError):
        print("MTPORTAL verdict=usage")
        return 9
    if a.cmd == "judge":
        print(fmt("MTPORTAL", judge(read_csv(a.csv), dest, a.step, a.land, a.second), JUDGE_KEYS))
        return 0
    if a.cmd == "settle":
        if not (2 <= a.reads <= 20) or not (0.2 <= a.gap <= 3.0) or not a.steps.endswith("hud"):
            print("MTSETTLE verdict=usage")
            return 9
        run = run or (lambda cmd: subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                                 stdin=subprocess.DEVNULL, timeout=30).stdout.decode("utf-8", "replace"))
        clock = clock or time.time
        sleep = sleep or time.sleep
        reads = []
        for i in range(a.reads):
            if i:
                sleep(a.gap)
            try:
                txt = run([a.exe, a.logs, a.steps])
            except Exception:
                txt = ""
            reads.append((clock(), parse_hud(txt)))
            h = reads[-1][1]
            if not h:
                break
            try:
                if yd(xy(h.get("pos", "")), xy(reads[0][1].get("pos", ""))) >= SETTLE_SAME_YD:
                    break          # a second jump: no more reads needed
            except ValueError:
                break
        print(fmt("MTSETTLE", settle(reads, dest, a.land), SETTLE_KEYS))
        return 0
    print("MTPORTAL verdict=usage")
    return 9


if __name__ == "__main__":
    sys.exit(main())
