#!/usr/bin/env python3
"""meshnav_loop.py - 'meshnav.py loop --npc <id> --outdir <dir>' of the shared contract.

meshnav.py (runner part) imports this module and calls main(argv) with the arguments after 'loop'.
It forwards to seekplan.py loop (seek part): the patroller's way point loop on the walk grid, the traversal
against the NPC's direction in route-file chunks, and the worst-case meeting time. Extra seekplan options
(--from-map X Y, --z, --indoors, --grid, --look-r, --chunk-max, --verbose) pass through.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def main(argv=None):
    import seekplan
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--outdir" not in argv:
        npc = "x"
        if "--npc" in argv and argv.index("--npc") + 1 < len(argv):
            npc = argv[argv.index("--npc") + 1]
        argv += ["--outdir", os.path.join(os.path.dirname(HERE), "out", "seek", str(npc))]
    return seekplan.main(["loop"] + argv)


if __name__ == "__main__":
    sys.exit(main())
