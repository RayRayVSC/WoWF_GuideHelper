"""Calculates once what the first departures would have to calculate before the character moves: the driver's road map, the
compiled parts of the planners and the walls of the 3D map. The project works without it; then the first departure takes
about 10 seconds longer, and so does the first one from a place beside the roads.

    python -B wowhelper/prepare_plans.py             half a minute; run it with the project's own Python (setup.bat does)
    python -B wowhelper/prepare_plans.py --check     calculates nothing; exit code 0: all is there and fits the files as they
                                                     are now, 1: not
    python -B wowhelper/prepare_plans.py --force     calculates it again

It starts the planners of the menu and of the driver for two people of the city, and they put their results where they look
for them later. The game is not needed: nothing is read from its window, no key is sent.
Exit code 0: done; 1: something is missing or failed (logs/nav2/prepare/log.txt); 2: wrong call. The words are in
data/setup.tsv."""
import argparse
import contextlib
import glob
import hashlib
import json
import os
import subprocess
import sys
import time

import check_env

HERE, ROOT = check_env.HERE, check_env.ROOT
MESH = os.path.join(ROOT, "wowhelper_dev", "mesh3d")
MESH_PY, CODE = os.path.join(MESH, *check_env.MAP3D[0].split("/")), os.path.join(MESH, "code")
OUT = os.path.join(ROOT, "logs", "nav2", "prepare")
MAP = 1453
SHOP, WALKER = "1285", "3518"                       # Thurman Mullby behind his counter, Thomas Miller on his round
STREET = [(66.35, 76.96), (65.785, 75.98)]          # a few steps of a street near them


def planners():
    """The modules that name the places of what they have calculated."""
    sys.path.append(CODE)
    import hopsmooth
    import nav_planner_v2
    import navmap
    import plangate
    return hopsmooth, nav_planner_v2, navmap, plangate


def places(hopsmooth, nav_planner_v2, navmap, plangate):
    """(where the planners keep their results, the driver's 3D gate). The road map comes first."""
    engine = nav_planner_v2.CorridorNavEngine(navmap.NavMap(MAP, create=False))
    gate = nav_planner_v2.PlangateAuditor(mapid=MAP, walkgrid_path=engine.walkgrid_path)
    return list(engine._cache_paths()) + [gate._cache_dir, hopsmooth.CACHE_DIR, plangate.CACHE, plangate.OBST_CACHE], gate


def stamp():
    """Another text whenever a file is another one that the results depend on: a program, the 3D map, the recorded ways."""
    rules = [(HERE, "*.py"), (HERE, "data", "nav", str(MAP), "*.tsv"), (CODE, "*.py"), (MESH, "out", "*.npz"),
             (MESH, "out", "harbour", "*.npz"), (ROOT, "wowhelper_dev", "water_margin", "*.py"), (ROOT, "requirements.txt")]
    files = [p for rule in rules for p in sorted(glob.glob(os.path.join(*rule)))]
    seen = [(os.path.relpath(p, ROOT), os.path.getsize(p), os.path.getmtime(p)) for p in files]
    return hashlib.sha256(json.dumps(seen).encode("ascii")).hexdigest()


def work(gate, hopsmooth, log):
    """[(id of its words, what to do)]; what to do gives True when it went well."""
    def start(folder, *cmd):
        return lambda: subprocess.run(cmd, cwd=folder, stdin=subprocess.DEVNULL, stdout=log,
                                      stderr=subprocess.STDOUT).returncode == 0

    def here(job):
        def inside():
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                return job()
        return inside
    x, y = (str(v) for v in STREET[0])
    return [("prep_roads", start(HERE, sys.executable, "-B", "navdrive.py", "--map", str(MAP), "--dry-run", "--from", x, y,
                                 "plan", SHOP)),
            ("prep_tracks", here(lambda: hopsmooth.load_tracks(MAP) is not None)),
            ("prep_walker", start(CODE, MESH_PY, "-B", "seekplan.py", "loop", "--npc", WALKER, "--outdir",
                                  os.path.join(OUT, "walker"))),
            ("prep_shop", start(CODE, MESH_PY, "-B", "meshnav.py", "plan", "--npc", SHOP, "--from-map", x, y, "--indoors",
                                "0", "--out", os.path.join(OUT, "shop.txt"))),
            ("prep_walls", here(lambda: gate.check_points(STREET).get("state") == "pass"))]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Calculates once what the first departures would have to calculate.")
    ap.add_argument("--check", action="store_true", help="only tell whether everything is there")
    ap.add_argument("--force", action="store_true", help="calculate it again")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure") and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    word = check_env.words("setup.tsv")

    def say(key, *put):
        text = word.get(key, (key,))[0]
        for p in put:
            text = text.replace("%s", str(p), 1)
        print(text, flush=True)
    if [n for n in check_env.MAP3D if check_env.size(os.path.join(MESH, *n.split("/"))) < 1]:
        say("needs_map3d")
        return 1
    try:
        found = planners()
    except ImportError as e:
        say("prep_no_packages", e)
        return 1
    where, gate = places(*found)
    mark = os.path.join(os.path.dirname(where[0]), "prepared.txt")
    try:
        with open(mark) as f:
            fits = f.read().strip() == stamp() and all(os.path.isfile(p) or os.listdir(p) for p in where)
    except OSError:
        fits = False
    if a.check or fits and not a.force:
        say("prep_there" if fits else "prep_not_there")
        return 0 if fits else 1
    os.makedirs(OUT, exist_ok=True)
    t0, name = time.time(), os.path.join(OUT, "log.txt")
    with open(name, "w", encoding="utf-8", errors="replace") as log:
        jobs = work(gate, found[0], log)
        for n, (key, job) in enumerate(jobs, 1):
            say(key, "%d/%d" % (n, len(jobs)))
            t = time.time()
            good = job()
            log.write("\n== %s: %s, %.1f s\n" % (key, "done" if good else "failed", time.time() - t))
            log.flush()
            if not good:
                say("prep_failed", name)
                return 1
    with open(mark, "w") as f:
        f.write(stamp() + "\n")
    say("prep_done", int(round(time.time() - t0)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
