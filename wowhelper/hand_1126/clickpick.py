#!/usr/bin/env python3
"""clickpick.py - (clickpick2, 2026-11-27, written offline) the Python side of hand_1126/clickpick_lib.sh.
Sends nothing to the game: it reads executor output files and screenshots, decides, and prints one line per answer.
Every line it prints starts with CP... and never holds "npc <digits>:", "pos=" or "interact2 result=" outside the
filtered interact2 line of CPIV / CPCLOSE (which the lib hands to the caller only for the wanted NPC's own line).

  clickpick.py check [--wowhelper DIR]
      CPCHECK ok=<0|1> why=<word> allow=<n> deny=<n> body_class=<n>
  clickpick.py judge --hud FILE --id ID --x X --y Y [--ref X,Y,H] [--max-yd 4.5]
      CPJUDGE code=<0|1|4> why=<word> xy=<x,y|-> heading=<h|-> target=<t> soft=<s> bearing=<b|-> dist=<d|->
              win_npc=<n> itype=<n> age_ms=-
  clickpick.py fresh --hud FILE [--ref X,Y,H]
      CPFRESH state=<clean|window|combat|stop|nohud> why=<word> combat=<0|1> win_npc=<n> itype=<n> target=<t> soft=<s>
              xy=<x,y|-> heading=<h|->       (the LAST hud of FILE; critique S1)
  clickpick.py plan --hud FILE --id ID --x X --y Y [--wowhelper DIR]
      CPPLAN cls=<default|small> sides=<auto|A|C> faces=<K:deg,K:deg,K:deg> neighbour=<id|-> d=<deg|-> others=<n>
             service=<ids|-> bearing=<b>
  clickpick.py phase --shot PNG --hud FILE --id ID --x X --y Y --phase K [--kind A|B|C] [--budget N]
                     [--marked K;K] [--used K=N;..] [--learned ID;ID] [--wowhelper DIR]
      CPPHASE ok=<0|1> why=<word> kind=<K> offset=<deg> cls=<c> labels=<n> frames=<n> points=<n> self_dropped=<n>
              skipped_other=<n> skipped_side=<n> ladder=<0|1> others=<ids|-> ui_cut=<row|-> ui_dropped=<n>
              (clickpick4: why=ui_frame only for an interface edge above the bottom interface; the bottom interface
              ends the click band at ui_cut, its points are dropped and counted in ui_dropped)
              (clickpick4b: under a cut no blind ladder point is made; a phase with no label point left prints
              ok=0 why=ui_cut_nolabel ... ladder_cut=<n> and no CPPT line)
      CPPT <x> <y> <fx> <fy> <src> <label key|->        (zero or more, best first; also written to <PNG>.pts)
  clickpick.py after --out FILE --id ID --ref X,Y,H [--more FILE]
      CPAFTER verdict=<...> why=<word> win_npc=<n|-> itype=<n> target=<t> soft=<s> heading=<h> xy=<x,y>
  clickpick.py closev --out FILE --id ID --kind own|foreign
      CPCLOSE word=<word> result=<r> closed=<c> close_tries=<n> close_how=<h> close_esc=<e> win0=<w> win0_npc=<n>
              win0_closed=<c> win0_close_how=<h> itype=<n> line=<filtered interact2 line>
  clickpick.py iplan --hud FILE --id ID --x X --y Y [--turns N] [--wowhelper DIR]
      CPIPLAN act=<interact|turn|giveup> face=<deg|-> why=<word>
  clickpick.py iverdict --out FILE --id ID
      CPIV verdict=<reached|wrongwindow|unproven|combat|foreign|none> wrong=<ids|-> line=<filtered interact2 line>
  clickpick.py tclear --hud FILE --id ID --x X --y Y [--ref X,Y,H] [--max-yd 4.5] [--shot PNG]
      CPTCLEAR act=<esc|none> why=<word> target=<t> npc=<n> menu=<0|1|-> xy=.. heading=..
              (round 3: may ONE Escape clear another unit as hard target on the LAST hud of FILE; with --shot, menu=1
              when the picture shows the game menu, menu=- when it cannot be read)
Exit code 0 unless the arguments are bad (2).
"""
import argparse
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import clickpick_core as cc  # noqa: E402

DEF_WOWHELPER = os.path.dirname(HERE)


def regions_path(w):
    return os.path.join(w, "data", "clickpick", "ui_regions_2364x1330.tsv")


def body_class_path(w):
    return os.path.join(w, "data", "clickpick", "body_class.tsv")


def read(path):
    if not path:
        return ""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def ref_of(s):
    if not s or s == "-":
        return None
    try:
        t = [float(v) for v in s.split(",")]
        return (t[0], t[1]), t[2]
    except (ValueError, IndexError):
        return None


def fmt_h(h):
    if h is None:
        return "xy=- heading=- target=- soft=-"
    p = h.get("pos")
    return "xy=%s heading=%s target=%s soft=%s" % (
        ("%.4f,%.4f" % p) if p else "-", ("%.1f" % h["heading"]) if h.get("heading") is not None else "-",
        h.get("target"), h.get("soft"))


def last_hud(path):
    hs = cc.parse_huds(read(path))
    return hs[-1] if hs else None


def tables(w):
    floors = cc.read_tsv(os.path.join(w, "data", "cmangos_classicdb", "floors_1453.tsv"))
    npcs = cc.read_tsv(os.path.join(w, "data", "npcmenu", "npcs.tsv"))
    return cc.npc_table(floors, npcs)


def cmd_check(a):
    try:
        import numpy  # noqa: F401
        from PIL import Image  # noqa: F401
    except ImportError as ex:
        print("CPCHECK ok=0 why=no_%s" % cc.re.sub(r"[^A-Za-z0-9]", "_", str(ex).split()[-1]))
        return 0
    rp = regions_path(a.wowhelper)
    if not os.path.exists(rp):
        print("CPCHECK ok=0 why=no_regions")
        return 0
    allow, deny = cc.load_regions(rp)
    if not allow:
        print("CPCHECK ok=0 why=regions_without_allow")
        return 0
    nb = len(cc.read_tsv(body_class_path(a.wowhelper)))
    print("CPCHECK ok=1 why=ok allow=%d deny=%d body_class=%d" % (len(allow), len(deny), nb))
    return 0


def cmd_judge(a):
    h = last_hud(a.hud)
    g = (float(a.x), float(a.y))
    j = cc.judge(h, g, ref_of(a.ref), float(a.max_yd))
    code, why = (0, "ok") if j is None else j
    b = cc.bearing(h["pos"], g) if h and h.get("pos") else None
    d = cc.yd_r(h["pos"], g) if h and h.get("pos") else None
    print("CPJUDGE code=%d why=%s %s bearing=%s dist=%s win_npc=%s itype=%s" % (
        code, cc.safe(why), fmt_h(h), ("%.1f" % b) if b is not None else "-", ("%.2f" % d) if d is not None else "-",
        (h.get("npc") or 0) if h else "-", (h.get("itype") or 0) if h else "-"))
    return 0


def cmd_fresh(a):
    h = last_hud(a.hud)
    st, why = cc.fresh_state(h, ref_of(a.ref))
    print("CPFRESH state=%s why=%s combat=%d win_npc=%s itype=%s %s" % (
        st, cc.safe(why), 1 if cc.combat(h) else 0, (h.get("npc") or 0) if h else "-",
        (h.get("itype") or 0) if h else "-", fmt_h(h)))
    return 0


def cmd_plan(a):
    h = last_hud(a.hud)
    g = (float(a.x), float(a.y))
    if h is None or h.get("pos") is None:
        print("CPPLAN cls=default sides=auto faces=- neighbour=- d=- others=0 service=- bearing=-")
        return 0
    cls, sides = cc.body_class(cc.read_tsv(body_class_path(a.wowhelper)), a.id)
    tab = tables(a.wowhelper)
    oth = cc.others_near(tab, h["pos"], a.id)
    b = cc.bearing(h["pos"], g)
    seq, neigh = cc.phase_plan(b, h.get("heading"), oth, sides)
    serv = [str(o["id"]) for o in oth if o["service"]]
    print("CPPLAN cls=%s sides=%s faces=%s neighbour=%s d=%s others=%d service=%s bearing=%.1f" % (
        cls, sides, ",".join("%s:%.1f" % (k, f) for k, f in seq), neigh["id"] if neigh else "-",
        ("%.1f" % neigh["d"]) if neigh else "-", len(oth), ";".join(serv) or "-", b))
    return 0


def parse_keys(s):
    out = set()
    for t in (s or "").split(";"):
        try:
            a, b = t.split(",")
            out.add((int(a), int(b)))
        except ValueError:
            pass
    return out


def parse_used(s):
    out = {}
    for t in (s or "").split(";"):
        try:
            k, n = t.split("=")
            a, b = k.split(",")
            out[(int(a), int(b))] = int(n)
        except ValueError:
            pass
    return out


def parse_ids(s):
    out = []
    for t in (s or "").replace(",", ";").split(";"):
        t = t.strip()
        if t.isdigit():
            out.append(int(t))
    return out


def phase_points(arr, h, nid, g, regions, tab, cls, budget, marked, used, learned, cut=None):
    """(offset, labels, points, info, others) of one phase picture - the whole decision, pure apart from tab.
    cut (clickpick4): the row where the click band ends above the bottom interface, or None"""
    off = cc.signed(cc.bearing(h["pos"], g) - h["heading"])
    dist = cc.yd_r(h["pos"], g)
    labels = cc.find_labels(arr)
    for lb in labels:
        cc.split_lines(arr, lb)
    oth = cc.others_near(tab, h["pos"], nid, extra=learned)
    others_off = [(o["id"], cc.signed(o["bearing"] - h["heading"]), o["dist"]) for o in oth]
    pts, info = cc.candidates(labels, off, dist, regions, others_off, marked, budget, used, cls, cut)
    return off, labels, pts, info, oth


def cmd_phase(a):
    import numpy as np
    from PIL import Image
    h = last_hud(a.hud)
    g = (float(a.x), float(a.y))
    kind = a.kind or "-"
    if h is None or h.get("pos") is None or h.get("heading") is None:
        print("CPPHASE ok=0 why=nohud kind=%s offset=- cls=- labels=0 frames=0 points=0" % kind)
        return 0
    try:
        im = Image.open(a.shot).convert("RGB")
    except (OSError, ValueError):
        print("CPPHASE ok=0 why=noshot kind=%s offset=- cls=- labels=0 frames=0 points=0" % kind)
        return 0
    if not cc.size_ok(im.size[0], im.size[1]):
        print("CPPHASE ok=0 why=size_%dx%d kind=%s offset=- cls=- labels=0 frames=0 points=0" % (
            im.size[0], im.size[1], kind))
        return 0
    if im.size != (cc.W0, cc.H0):
        im = im.resize((cc.W0, cc.H0))
    arr = np.asarray(im)
    reg = cc.load_regions(regions_path(a.wowhelper))
    cls, _ = cc.body_class(cc.read_tsv(body_class_path(a.wowhelper)), a.id)
    frames = cc.ui_frames(arr, reg)
    off = cc.signed(cc.bearing(h["pos"], g) - h["heading"])
    # clickpick4: only an edge ABOVE the bottom interface refuses the phase; the bottom interface ends the band
    bottom, mid = cc.ui_split(frames)
    if mid:
        f = mid[0]
        print("CPPHASE ok=0 why=ui_frame kind=%s offset=%.1f cls=%s labels=0 frames=%d points=0 first=%s_%d_%d_%d" % (
            kind, off, cls, len(frames), f[0], f[1], f[2], f[3]))
        return 0
    cut = cc.ui_cut(bottom)
    off, labels, pts, info, oth = phase_points(arr, h, int(a.id), g, reg, tables(a.wowhelper), cls,
                                               cc.clamp_budget(a.budget), parse_keys(a.marked), parse_used(a.used),
                                               parse_ids(a.learned), cut)
    # clickpick4b: a cut is active and no label point is left (the blind ladder is not used under a cut): no click in
    # this phase, its own word; the lib keeps the shot and goes to the next phase
    nolabel = cut is not None and not pts and info.get("ladder_cut", 0) > 0
    print("CPPHASE ok=%d why=%s kind=%s offset=%.1f cls=%s labels=%d frames=%d points=%d self_dropped=%d "
          "skipped_other=%d skipped_side=%d ladder=%d others=%s ui_cut=%s ui_dropped=%d%s" % (
              0 if nolabel else 1, "ui_cut_nolabel" if nolabel else "ok",
              kind, off, cls, len(labels), len(frames), len(pts), info["self_dropped"], info["skipped_other"],
              info["skipped_side"], info["ladder"], ";".join(str(o["id"]) for o in oth) or "-",
              "-" if cut is None else str(cut), info["ui_dropped"],
              (" ladder_cut=%d" % info["ladder_cut"]) if nolabel else ""))
    lines = []
    for p in pts:
        fx, fy = cc.click_frac(p["x"], p["y"])
        key = "%d,%d" % p["label"] if p["label"] else "-"
        lines.append("CPPT %.1f %.1f %.4f %.4f %s %s" % (p["x"], p["y"], fx, fy, p["src"], key))
    for ln in lines:
        print(ln)
    try:
        with open(a.shot + ".pts", "w", encoding="ascii", newline="\n") as f:
            f.write("# clickpick2 phase %s kind %s offset %.1f cls %s labels %d\n" % (a.phase, kind, off, cls,
                                                                                    len(labels)))
            if frames:
                f.write("# clickpick4 ui_cut %s ui_dropped %d\n" % ("-" if cut is None else str(cut),
                                                                    info["ui_dropped"]))
                for fr in frames:
                    f.write("frame %s %d %d %d\n" % fr)
            for lb in labels:
                f.write("label %d %d %d %d n=%d lines=%d ncx=%.1f\n" % (lb["x0"], lb["y0"], lb["x1"], lb["y1"],
                                                                       lb["n"], len(lb["lines"]), lb["ncx"]))
            for ln in lines:
                f.write(ln + "\n")
    except OSError:
        pass
    return 0


def cmd_after(a):
    v, why, h, wn, it = cc.after_click(read(a.out), int(a.id), ref_of(a.ref), read(a.more))
    print("CPAFTER verdict=%s why=%s win_npc=%s itype=%s %s" % (v, cc.safe(why), "-" if wn is None else wn, it,
                                                               fmt_h(h)))
    return 0


def cmd_closev(a):
    raw = cc.ia_line(read(a.out))
    w, info = cc.close_verdict(raw, int(a.id), a.kind)
    keys = ("result", "closed", "close_tries", "close_how", "close_esc", "win0", "win0_npc", "win0_closed",
            "win0_close_how", "itype")
    print("CPCLOSE word=%s %s line=%s" % (w, " ".join("%s=%s" % (k, info.get(k, "-")) for k in keys),
                                         info.get("line", "result=noresult")))
    return 0


def cmd_iplan(a):
    h = last_hud(a.hud)
    g = (float(a.x), float(a.y))
    rows = cc.read_tsv(os.path.join(a.wowhelper, "data", "npcmenu", "npcs.tsv"))
    others = cc.npcs_near(rows, h["pos"]) if h and h.get("pos") else []
    act, val = cc.iplan(h, int(a.id), g, others, int(a.turns))
    if act == "giveup":
        print("CPIPLAN act=giveup face=- why=%s" % cc.safe(str(val)))
    else:
        print("CPIPLAN act=%s face=%.1f why=%s" % (act, val, "soft_%s" % (h.get("soft") or 0)))
    return 0


def cmd_iverdict(a):
    raw = cc.ia_line(read(a.out))
    v, line = cc.iverdict(raw, int(a.id))
    w = cc.wrong_ids(raw)
    print("CPIV verdict=%s wrong=%s line=%s" % (v, ",".join(str(x) for x in w) or "-", line))
    return 0


def shot_menu(path):
    """'1' the game menu is shown, '0' not, '-' the picture cannot be read (missing, wrong size)"""
    if not path:
        return "-"
    try:
        import numpy as np
        from PIL import Image
        im = Image.open(path).convert("RGB")
    except (ImportError, OSError, ValueError):
        return "-"
    if not cc.size_ok(im.size[0], im.size[1]):
        return "-"
    return "1" if cc.game_menu_shown(np.asarray(im)) else "0"


def cmd_tclear(a):
    h = last_hud(a.hud)
    act, why = cc.clear_decision(h, int(a.id), (float(a.x), float(a.y)), ref_of(a.ref), float(a.max_yd))
    menu = shot_menu(a.shot) if a.shot else "-"
    print("CPTCLEAR act=%s why=%s target=%s npc=%s menu=%s %s" % (
        act, cc.safe(why), h.get("target") if h else "-", (h.get("npc") or 0) if h else "-", menu,
        fmt_h(h).split(" target=")[0]))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check")
    c.add_argument("--wowhelper", default=DEF_WOWHELPER)
    j = sub.add_parser("judge")
    j.add_argument("--hud", required=True)
    j.add_argument("--id", required=True)
    j.add_argument("--x", required=True)
    j.add_argument("--y", required=True)
    j.add_argument("--ref", default="-")
    j.add_argument("--max-yd", dest="max_yd", default=str(cc.MAX_YD))
    fr = sub.add_parser("fresh")
    fr.add_argument("--hud", required=True)
    fr.add_argument("--ref", default="-")
    pl = sub.add_parser("plan")
    pl.add_argument("--hud", required=True)
    pl.add_argument("--id", required=True)
    pl.add_argument("--x", required=True)
    pl.add_argument("--y", required=True)
    pl.add_argument("--wowhelper", default=DEF_WOWHELPER)
    p = sub.add_parser("phase")
    p.add_argument("--shot", required=True)
    p.add_argument("--hud", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--x", required=True)
    p.add_argument("--y", required=True)
    p.add_argument("--phase", required=True)
    p.add_argument("--kind", default="")
    p.add_argument("--budget", default=str(cc.PER_PHASE))
    p.add_argument("--marked", default="")
    p.add_argument("--used", default="")
    p.add_argument("--learned", default="")
    p.add_argument("--wowhelper", default=DEF_WOWHELPER)
    f = sub.add_parser("after")
    f.add_argument("--out", required=True)
    f.add_argument("--id", required=True)
    f.add_argument("--ref", required=True)
    f.add_argument("--more", default="")
    f.add_argument("--x", default="0")
    f.add_argument("--y", default="0")
    cv = sub.add_parser("closev")
    cv.add_argument("--out", required=True)
    cv.add_argument("--id", required=True)
    cv.add_argument("--kind", required=True, choices=("own", "foreign"))
    i = sub.add_parser("iplan")
    i.add_argument("--hud", required=True)
    i.add_argument("--id", required=True)
    i.add_argument("--x", required=True)
    i.add_argument("--y", required=True)
    i.add_argument("--turns", default="0")
    i.add_argument("--wowhelper", default=DEF_WOWHELPER)
    v = sub.add_parser("iverdict")
    v.add_argument("--out", required=True)
    v.add_argument("--id", required=True)
    tc = sub.add_parser("tclear")
    tc.add_argument("--hud", required=True)
    tc.add_argument("--id", required=True)
    tc.add_argument("--x", required=True)
    tc.add_argument("--y", required=True)
    tc.add_argument("--ref", default="-")
    tc.add_argument("--max-yd", dest="max_yd", default=str(cc.MAX_YD))
    tc.add_argument("--shot", default="")
    a = ap.parse_args(argv)
    try:
        if a.cmd in ("judge", "plan", "phase", "after", "closev", "iplan", "iverdict", "tclear"):
            int(a.id)
        if a.cmd in ("judge", "plan", "phase", "iplan", "tclear"):
            float(a.x)
            float(a.y)
        if a.cmd == "check":
            return cmd_check(a)
        if a.cmd == "judge":
            return cmd_judge(a)
        if a.cmd == "fresh":
            return cmd_fresh(a)
        if a.cmd == "plan":
            return cmd_plan(a)
        if a.cmd == "phase":
            int(a.phase)
            return cmd_phase(a)
        if a.cmd == "after":
            return cmd_after(a)
        if a.cmd == "closev":
            return cmd_closev(a)
        if a.cmd == "iplan":
            return cmd_iplan(a)
        if a.cmd == "iverdict":
            return cmd_iverdict(a)
        if a.cmd == "tclear":
            return cmd_tclear(a)
    except ValueError as ex:
        print("CPERR usage %s" % cc.safe(str(ex))[:100])
        return 2
    ap.print_usage()
    return 2


if __name__ == "__main__":
    sys.exit(main())
