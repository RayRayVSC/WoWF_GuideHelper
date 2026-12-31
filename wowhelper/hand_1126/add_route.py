# add_route.py - (2026-11-26, main session; a small data helper, no game input) register a route that was just
# walked by hand so that the menu can replay it: writes hand_1126/routes/route_<id>_in.txt, the launcher
# hand_1126/routes/talk_<id>.sh (same form as the menu b5 launchers) and one row in data/npcmenu/hand_routes.tsv.
# usage (from the wowhelper folder):
#   python -B hand_1126/add_route.py <npc id> <npc x> <npc y> "<note for the table>" <x,y,o|i> [<x,y,o|i> ...]
#     o = outdoor point (run), i = indoor / stairs point ("run narrow noedge"; "walk narrow noedge" only within
#     3 yd of the NPC: the owner's rule 1, 2026-11-27, switch RULE1_RUN=0); the first point must be a point the
#     walking program reaches (the "go" target); the last point is the stand and gets "stop".
#   Nothing is overwritten: an existing route file, launcher or table row for that id stops the script.
import io
import os
import sys


def main(a):
    if len(a) < 6:
        print(__doc__ or "usage: add_route.py <id> <x> <y> <note> <x,y,o|i> ...")
        return 9
    nid, nx, ny, note = a[1], float(a[2]), float(a[3]), a[4]
    if not nid.isdigit():
        print("npc id must be a number")
        return 9
    pts = []
    for t in a[5:]:
        x, y, f = t.split(",")
        if f not in ("o", "i"):
            print("point flag must be o or i: " + t)
            return 9
        pts.append((float(x), float(y), f))
    if len(pts) < 2:
        print("at least two points")
        return 9
    RULE1 = os.environ.get("RULE1_RUN", "1") != "0"

    def near(x, y):
        return ((x - nx) * 17.7) ** 2 + ((y - ny) * 11.8) ** 2 <= 9.0
    rdir = os.path.join("hand_1126", "routes")
    rf = os.path.join(rdir, "route_%s_in.txt" % nid)
    sh = os.path.join(rdir, "talk_%s.sh" % nid)
    tsv = os.path.join("data", "npcmenu", "hand_routes.tsv")
    s = io.open(tsv, encoding="utf-8", newline="").read()
    if ("\n%s\t" % nid) in s:
        print("row exists already for " + nid)
        return 2
    for p in (rf, sh):
        if os.path.exists(p):
            print("exists already: " + p)
            return 2
    for ch in ("\t", "\n", "\r"):
        if ch in note:
            print("note must not hold tabs or line breaks")
            return 9
    with io.open(rf, "w", encoding="ascii", newline="\n") as f:
        f.write("# npc %s: %s\n" % (nid, note.encode("ascii", "replace").decode("ascii")))
        f.write("# written by hand_1126/add_route.py from a hand walk; first point = the program's go point\n")
        f.write("map 1453\nscale 17.7 11.8\nmmscale 21.3\nmmscale_in 23.7\n")
        for k, (x, y, fl) in enumerate(pts):
            w = "run" if fl == "o" else "walk narrow noedge"
            # (rule1_run 2026-11-27) the owner's rule 1: walking pace only where this point AND the point before it
            # lie within 3 yd of the NPC (the segment that ends here is walked at this point's pace); every other
            # indoor / stairs point is "run narrow noedge". Switch: environment RULE1_RUN=0 (the former flags).
            if fl == "i" and RULE1 and not (k > 0 and near(x, y) and near(pts[k - 1][0], pts[k - 1][1])):
                w = "run narrow noedge"
            if k == 0:
                w = "run"
            if k == len(pts) - 1:
                w += " stop"
            f.write("p %.4f %.4f %s\n" % (x, y, w))
    fx, fy = "%.4f" % pts[0][0], "%.4f" % pts[0][1]
    with io.open(sh, "w", encoding="ascii", newline="\n") as f:
        f.write("#!/bin/bash\n")
        f.write("# talk_%s.sh - menu entry point for npc %s (written by hand_1126/add_route.py like the menu b5 launchers):\n" % (nid, nid))
        f.write("# route_talk.sh walks hand_1126/routes/route_%s_in.txt (start %s,%s), looks, talks by sight and walks back out.\n" % (nid, fx, fy))
        f.write("# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)\n")
        f.write('AT=${BASH_SOURCE[0]//\\\\//}; AT=${AT%"${AT##*/}"}./../..\n')
        f.write('CDPATH= cd "$AT" || exit 9\n')
        f.write("ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh %s %.4f %.4f hand_1126/routes/route_%s_in.txt\n" % (nid, nx, ny, nid))
    if not s.endswith("\n"):
        s += "\n"
    s += "%s\thand_1126/routes/talk_%s.sh\t%s\t%s\t%s\n" % (nid, nid, fx, fy, note)
    io.open(tsv + ".new", "w", encoding="utf-8", newline="").write(s)
    os.replace(tsv + ".new", tsv)
    print("added %s: %d points, start %s,%s" % (nid, len(pts), fx, fy))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
