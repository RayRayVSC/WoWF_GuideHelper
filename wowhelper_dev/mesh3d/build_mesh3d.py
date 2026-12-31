"""Makes the 3D map of Stormwind out of your own game files. The menu needs it to look for people who walk about, to plan
a route on the 3D map and to tell the floors of a tower apart.

    python -B wowhelper_dev/mesh3d/build_mesh3d.py            about 2 minutes, about 700 MB in this folder. A map that is
                                                              there is kept, unless the game has been updated since
    python -B wowhelper_dev/mesh3d/build_mesh3d.py --check    makes nothing; exit code 0: there and made from the game as it
                                                              is now, 1: not
    python -B wowhelper_dev/mesh3d/build_mesh3d.py --force    makes the map again in any case

The game's files are only read, and the game may be open or closed. Nothing is downloaded and no key is sent. What is made
here comes out of the game: keep it on your own computer (.gitignore leaves it out).
Exit code 0: the map is there; 1: it is not, and the reason is printed; 2: wrong call. The words are in build_mesh3d.tsv."""
import argparse
import glob
import importlib.util
import os
import shutil
import subprocess
import sys
import time
import venv

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "wowhelper"))
import navhome  # noqa: E402

CODE, OUT, VENV = (os.path.join(HERE, n) for n in ("code", "out", "venv"))
sys.path.append(CODE)
import casc_read  # noqa: E402

PY = os.path.join(VENV, "Scripts", "python.exe")
GRIDS = [os.path.join(OUT, "walkgrid_dd.npz"), os.path.join(OUT, "harbour", "walkgrid_dd_h.npz")]
READY = os.path.join(OUT, "ready.txt")                  # written last: a map that was cut short is not taken for a whole one.
                                                        # It names the version of the game that the map was made from
LOG = os.path.join(OUT, "build_mesh3d.log")
PACKAGES = ("numpy", "numba", "scipy")
ROOM_GB = 1.5
TRY_NPC = "5513"                                        # one floor up in the Dwarven District: his route needs map, floors and water
STEPS = (("read", "extract_sw.py"),
         ("walls", "wmo_geom.py", "build"),
         ("things_read", "doodad_collision.py", "fetch"),
         ("things", "doodad_collision.py", "build"),
         ("floors", "doodad_collision.py", "grid"),
         ("harbour_ground", "harbour_check.py", "terrain"),
         ("harbour", "harbour_check.py", "grid"),
         ("route", "meshnav.py", "plan", "--npc", TRY_NPC, "--out", os.path.join(OUT, "try_route.txt")))


def words():
    with open(os.path.join(HERE, "build_mesh3d.tsv"), encoding="utf-8") as f:
        return dict(line.rstrip("\n").split("\t", 1) for line in f if "\t" in line)


def game_build():
    """The version of the game's files as text, "" when it cannot be read."""
    try:
        info = casc_read.build_info(navhome.install_dir())
        return "%s %s" % (info["Build Key"], info.get("Version", ""))
    except (OSError, ValueError, LookupError):
        return ""


def read(path):
    try:
        with open(path) as f:
            return f.read()
    except (OSError, ValueError):
        return ""


def own_python():
    """The Python that the programs start for the 3D map: one of its own that uses the packages of this one."""
    if not os.path.isfile(PY):
        venv.create(VENV, with_pip=False)
    packages = os.path.dirname(os.path.dirname(importlib.util.find_spec("numpy").origin))
    with open(link(), "w") as f:
        f.write(packages + "\n")
    return subprocess.run([PY, "-c", "import " + ", ".join(PACKAGES)], stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def link():
    """The file that tells that Python where the packages are."""
    return os.path.join(VENV, "Lib", "site-packages", "project_packages.pth")


def forget(paths):
    for p in paths:
        if os.path.exists(p):
            os.remove(p)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Makes the 3D map of Stormwind out of your own game files.")
    ap.add_argument("--force", action="store_true", help="make the map again when it is there already")
    ap.add_argument("--check", action="store_true", help="only tell whether it is there and fits the game")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure") and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    word = words()

    def say(key, put=""):
        print(word.get(key, key + " %s").replace("%s", str(put)), flush=True)
    build, there = game_build(), all(os.path.isfile(p) for p in GRIDS + [READY, PY])
    old = there and build not in read(READY)
    fits = there and not old and not a.force
    linked = os.path.isdir(read(link()).strip() or "?")     # not after the project was moved to another folder
    if a.check:
        if old:
            say("old")
        elif not there:
            say("not_there")
        return 0 if fits and linked else 1
    if fits and linked:
        say("there")
        return 0
    if not fits and not navhome.install_dir():
        say("no_game")
        return 1
    lacking = [n for n in PACKAGES if importlib.util.find_spec(n) is None]
    if lacking:
        say("no_packages", ", ".join(lacking))
        return 1
    free = shutil.disk_usage(HERE).free / 2 ** 30
    if free < ROOM_GB:
        say("no_space", "%.1f" % free)
        return 1
    if not own_python():
        say("no_python", VENV)
        return 1
    if fits:
        say("there")
        return 0
    os.makedirs(OUT, exist_ok=True)
    forget([READY] + GRIDS + glob.glob(os.path.join(os.path.dirname(CODE), "raw", "m2", "*.m2")))   # read again, not kept
    if old:
        say("old")
    say("start")
    t0, whole = time.time(), False
    try:
        with open(LOG, "wb") as log:
            for step in STEPS:
                say("do_" + step[0])
                r = subprocess.run([PY, "-B", step[1]] + list(step[2:]), cwd=CODE, stdin=subprocess.DEVNULL, stdout=log,
                                   stderr=subprocess.STDOUT)
                if r.returncode:
                    log.flush()
                    with open(LOG, "rb") as f:
                        last = f.read()[-3000:].decode("utf-8", "replace").strip().splitlines()[-12:]
                    say("failed", LOG)
                    print("\n".join(last))
                    return 1
        with open(READY, "w") as f:
            f.write("made by build_mesh3d.py\n%s\n" % build)
        whole = True
        forget(p for n in ("encoding_*.bin", "root_map_*.pkl")      # only the steps above need them, 170 MB
               for p in glob.glob(os.path.join(os.path.dirname(CODE), "cache", n)))
    finally:                                            # stopped half way, by an error or by Ctrl+C
        if not whole:
            forget(GRIDS)
    say("done", int(round(time.time() - t0)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
