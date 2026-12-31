#!/usr/bin/env python3
"""approach.py - (approach r1.1, talk3, 2026-11-27, written offline, NEVER RUN LIVE; r1 = wowhelper_dev/approach) the
Python side of hand_1126/approach_lib.sh. Sends nothing to the game: it reads files, decides, and writes a route file.

  approach.py step --id ID --x X --y Y --st STATE (--hud FILE | --out FILE) [--prev X,Y,Z] [--ctx CTX]
                   [--face DEG] [--faceonly] [--lastpos X,Y] [--lasthead DEG] [--trail PTS]
                   [--wowhelper DIR] [--logdir DIR] [--data DIR]
      --hud FILE   raw output of the executor's "hud" (the first call for this NPC)
      --out FILE   raw output of the executor call the previous step asked for
      --ctx        z:<height> (a declared floor, e.g. the mage tower sanctum) | route:<route file> (its .z.tsv gives
                   the height of the last point when the character stands within 1.5 yd of it) | - (none)
      prints (one line each; the lib reads them):
        APPROACH act=<exec|done|fallback|stop|soft|still> why=<word> st=<state>
        APSTEPS <executor steps after the h.sh prefix>          (act exec / still; a route file is written first)
        APLINE <result=... line for the caller>                  (act done)
        APNOTE <text>                                            (zero or more; never "npc <n>:", never "pos=")
        APEND <x,y,z>|-        the last position read by the executor with its floor height when known
        APLAST <x,y>|- <heading>|-
        APTRAIL <x,y@id;x,y@id;...>|-   the walked trail of this segment (critique S7; r1.1: with the NPC id, A9)
  approach.py still --id ID --out FILE
        APSTILL reached=<0|1> line=<filtered interact2 line>   (act still: critique M1 of talk3, verify_still)
  approach.py way --to X,Y [--now X,Y] [--trail PTS] [--wowhelper DIR] [--data DIR]
        APWAY <x,y x,y ...>   points for "h.sh walk <points> <to>" (empty when no trail); PTS may hold break marks |
        APWAYINFO segs_used=<n> break_unproven=<0|1> thinned=<n> rule=<problems|->
  approach.py check [--wowhelper DIR]
        APCHECK ok=<0|1> why=<word> patches=<n>
Exit code 0 unless the arguments are bad (2).
"""
import argparse
import os
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import approach_core as ac  # noqa: E402

DEF_WOWHELPER = os.path.dirname(HERE)


def paths(w, data=None):
    return dict(data=data or os.path.join(w, "data", "approach"),
                nogo=os.path.join(w, "data", "nav", "1453", "nogo.tsv"),
                learned=os.path.join(w, "data", "mesh3d", "learned_blocks.tsv"),
                nothing=os.path.join(w, "data", "npcmenu", "questonly_1453_hunter_1126.tsv"),
                npcs=os.path.join(w, "data", "npcmenu", "npcs.tsv"))


def ctx_z(ctx, s_xy):
    """the declared floor height of --ctx, or None"""
    if not ctx or ctx == "-":
        return None, "-"
    if ctx.startswith("z:"):
        z = ac.fnum(ctx[2:])
        return z, ("ctx_z" if z is not None else "ctx_bad")
    if ctx.startswith("route:"):
        f = ctx[6:] + ".z.tsv"
        rows = ac.read_tsv(f)
        if not rows:
            return None, "ctx_route_no_z"
        r = rows[-1]
        x, y, z = ac.fnum(r.get("mapx")), ac.fnum(r.get("mapy")), ac.fnum(r.get("wz"))
        if None in (x, y, z) or s_xy is None:
            return None, "ctx_route_bad"
        if ac.yd((x, y), s_xy) > ac.PREV_YD:
            return None, "ctx_route_far"
        return z, "ctx_route"
    return None, "ctx_unknown"


def _tpt(t):
    """one trail token: x,y or x,y@id"""
    xy, _, nid = t.partition("@")
    p = ac.parse_xy(xy)
    if not p:
        return None
    try:
        n = int(nid) if nid else 0
    except ValueError:
        n = 0
    return [p[0], p[1], n]


def trail_parse(s):
    """the LAST segment of a trail string (after the last break mark |)"""
    out = []
    for t in (s or "").split("|")[-1].split(";"):
        p = _tpt(t)
        if p:
            out.append(p)
    return out


def trail_segments(s):
    """every segment of a trail string, split at the break marks (A9)"""
    segs = []
    for part in (s or "").split("|"):
        seg = []
        for t in part.split(";"):
            p = _tpt(t)
            if p:
                seg.append(p)
        segs.append(seg)
    return segs


def trail_fmt(tr):
    if not tr:
        return "-"
    return ";".join(("%.4f,%.4f@%d" % (p[0], p[1], p[2])) if len(p) > 2 and p[2] else ("%.4f,%.4f" % (p[0], p[1]))
                    for p in tr)


def emit(act, st):
    print("APPROACH act=%s why=%s st=%s" % (act.act, ac.word(act.why), ac.st_dump(st)))
    if act.act in ("exec", "still"):
        print("APSTEPS %s" % act.steps)
    if act.act == "done":
        print("APLINE %s" % act.line)
    for n in act.notes:
        print("APNOTE %s" % ac.safe_note(n))
    last = st.get("last")
    z = ac.end_z(st)
    if last and z is not None:
        print("APEND %.4f,%.4f,%.2f" % (last[0], last[1], z))
    else:
        print("APEND -")
    lh = st.get("lasthead")
    print("APLAST %s %s" % ("%.4f,%.4f" % tuple(last[:2]) if last else "-", "%.1f" % lh if lh is not None else "-"))
    print("APTRAIL %s" % trail_fmt(st.get("trail")))


def cmd_step(a):
    P = paths(a.wowhelper, a.data)
    nid = int(a.id)
    g = (float(a.x), float(a.y))
    st = ac.st_load(a.st)
    pt = ac.load_patch(P["data"], nid)
    env = ac.Env(ac.read_nogo(P["nogo"]), ac.read_blocks(P["learned"]), ac.read_nothing(P["nothing"]),
                 ac.menu_xy(P["npcs"], nid))
    stamp = time.strftime("%m%d_%H%M%S")
    logdir = a.logdir or ""
    if a.hud:
        with open(a.hud, "r", encoding="utf-8", errors="replace") as f:
            hud = ac.parse_hud(f.read())
        st = ac.st_new()
        st["trail"] = trail_parse(a.trail)
        prev = ac.parse_xyz(a.prev) if a.prev and a.prev != "-" else None
        cz, csrc = ctx_z(a.ctx, hud["pos"] if hud else None)
        lastpos = ac.parse_xy(a.lastpos) if a.lastpos and a.lastpos != "-" else None
        lasthead = ac.fnum(a.lasthead) if a.lasthead and a.lasthead != "-" else None
        face = ac.fnum(a.face) if a.face not in (None, "", "-") else None
        act = ac.step_start(nid, g, hud, st, pt, env, prev=prev, ctx_z=cz, face_hint=face, face_only=a.faceonly,
                            lastpos=lastpos, lasthead=lasthead, logdir=logdir, stamp=stamp)
        if csrc not in ("-",):
            act.notes.insert(0, "context %s z=%s" % (csrc, "-" if cz is None else "%.2f" % cz))
    elif a.out:
        with open(a.out, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
        act = ac.step_after(nid, text, st, pt, env, logdir=logdir, stamp=stamp)
    else:
        print("APPROACH act=stop why=usage st=-")
        return 2
    if act.act == "exec" and act.route_text is not None:
        rp = os.path.join(logdir, act.route_name) if logdir else act.route_name
        with open(rp, "w", encoding="ascii", newline="\n") as f:
            f.write(act.route_text)
    emit(act, st)
    return 0


def cmd_way(a):
    to = ac.parse_xy(a.to)
    now = ac.parse_xy(a.now) if a.now and a.now not in ("-", "unknown") else None
    P = paths(a.wowhelper, a.data)
    env = ac.Env(ac.read_nogo(P["nogo"]), ac.read_blocks(P["learned"]), (), None)
    cache = {}

    def patches(nid):
        if nid not in cache:
            cache[nid] = ac.load_patch(P["data"], nid)
        return cache[nid]
    if to:
        pts, info = ac.way_plan(trail_segments(a.trail), now, to, patches, env)
    else:
        pts, info = [], dict(segs_used=0, break_unproven=0, thinned=0, rule=[])
    print("APWAY %s" % " ".join("%.4f,%.4f" % p for p in pts))
    print("APWAYINFO segs_used=%d break_unproven=%d thinned=%d rule=%s" % (
        info["segs_used"], info["break_unproven"], info["thinned"], ",".join(info["rule"]) or "-"))
    return 0


def cmd_still(a):
    try:
        with open(a.out, "r", encoding="utf-8", errors="replace") as f:
            raw = ac.find_line(f.read(), "interact2 result=")
    except OSError:
        raw = None
    if raw is None:
        print("APSTILL reached=0 line=result=noresult")
        return 0
    ok, line = ac.verify_still(raw, int(a.id))
    print("APSTILL reached=%d line=%s" % (1 if ok else 0, line))
    return 0


def cmd_check(a):
    P = paths(a.wowhelper, a.data)
    idx = os.path.join(P["data"], "index.tsv")
    if not os.path.exists(idx):
        print("APCHECK ok=0 why=no_data patches=0")
        return 0
    n = len([r for r in ac.read_tsv(idx) if (r.get("file") or "-") != "-"])
    print("APCHECK ok=%d why=%s patches=%d" % (1 if n else 0, "ok" if n else "no_patches", n))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("step")
    s.add_argument("--id", required=True)
    s.add_argument("--x", required=True)
    s.add_argument("--y", required=True)
    s.add_argument("--st", default="-")
    s.add_argument("--hud")
    s.add_argument("--out")
    s.add_argument("--prev")
    s.add_argument("--ctx")
    s.add_argument("--face")
    s.add_argument("--faceonly", action="store_true")
    s.add_argument("--lastpos")
    s.add_argument("--lasthead")
    s.add_argument("--trail", default="")
    s.add_argument("--wowhelper", default=DEF_WOWHELPER)
    s.add_argument("--logdir", default="")
    s.add_argument("--data", help="patch folder (default <wowhelper>/data/approach; tests use the delivery copy)")
    w = sub.add_parser("way")
    w.add_argument("--to", required=True)
    w.add_argument("--now")
    w.add_argument("--trail", default="")
    w.add_argument("--wowhelper", default=DEF_WOWHELPER)
    w.add_argument("--data")
    v = sub.add_parser("still")
    v.add_argument("--id", required=True)
    v.add_argument("--out", required=True)
    c = sub.add_parser("check")
    c.add_argument("--wowhelper", default=DEF_WOWHELPER)
    c.add_argument("--data")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "step":
            int(a.id)
            float(a.x)
            float(a.y)
            return cmd_step(a)
        if a.cmd == "way":
            return cmd_way(a)
        if a.cmd == "still":
            int(a.id)
            return cmd_still(a)
        if a.cmd == "check":
            return cmd_check(a)
    except ValueError as ex:
        print("APPROACH act=stop why=usage st=-")
        print("APNOTE bad argument: %s" % ac.safe_note(str(ex))[:120])
        return 2
    ap.print_usage()
    return 2


if __name__ == "__main__":
    sys.exit(main())
