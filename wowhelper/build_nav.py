"""Makes the executor, the program that reads the game's screen and presses the keys, out of WowHelper.cs and
WowHelperNav.cs with the C# compiler that is part of Windows. It only compiles: the result is not started.

    python -B wowhelper/build_nav.py             makes the file that "exe" of data/nav/config.json names, and its copy
                                                 nav_rec.exe, which the scripts read the screen with
    python -B wowhelper/build_nav.py --check     only looks: are both there, made here out of the sources as they are now?
    python -B wowhelper/build_nav.py --force     compiles in any case, also over files that were not made here
    python -B wowhelper/build_nav.py --out DIR   both files in the folder DIR instead of this one

The compiler never makes the same bytes twice: every computer has an executor with a fingerprint (SHA-256) of its own. So
a build writes down in nav_build.json what it made out of what. While all that still fits, nothing is compiled; when the
sources are newer, both files are made again. Exit code 0: they were made, or they fit; 1: no file was changed, and the
reason is printed; 2: wrong call. The words are in data/env_check.tsv."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys

import check_env
import navhome

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCES = ("WowHelper.cs", "WowHelperNav.cs")
RECORD = "nav_build.json"               # {file: SHA-256} of the last build in this folder: the executor and its sources


def digest(name):
    """The SHA-256 of a file of this folder, None when it cannot be read."""
    try:
        with open(os.path.join(HERE, name), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def last_build():
    """What RECORD says, {} when nothing was built here."""
    try:
        with open(os.path.join(HERE, RECORD), encoding="utf-8") as f:
            made = json.load(f)
    except (OSError, ValueError):
        return {}
    return made if isinstance(made, dict) else {}


def unfit(name, made):
    """Which files are not as the last build left them: the executor of this name and its sources."""
    return [n for n in (name,) + SOURCES if not made.get(n) or made[n] != digest(n)]


def executor_sha256():
    """The fingerprint of this computer's own executor. None unless "exe" of config.json names the file that was made
    here, and that file and both sources are still the same."""
    made = last_build()
    try:
        name = str(navhome.settings(HERE).get("exe"))
    except navhome.NotSet:
        return None
    return None if unfit(name, made) else made[name]


def in_use(path):
    """True when the file is there and Windows does not let it be replaced now (a running program)."""
    if not os.path.exists(path):
        return False
    try:
        with open(path, "r+b"):
            return False
    except OSError:
        return True


def main(argv=None):
    ap = argparse.ArgumentParser(description="Compiles the executor; starts nothing.")
    ap.add_argument("--check", action="store_true", help="only look whether the executor fits the files here")
    ap.add_argument("--force", action="store_true", help="compile in any case and overwrite the files that are there")
    ap.add_argument("--out", default="", metavar="DIR", help="make the files in this folder")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure") and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    word = check_env.words()

    def say(key, put=""):
        print(word.get(key, (key + " %s",))[0].replace("%s", put))
    try:
        name = navhome.settings(HERE).get("exe")
    except navhome.NotSet as e:
        say("build_name", str(e))
        return 1
    if not check_env.valid_executor_name(name):
        say("build_name", str(name))
        return 1
    last = last_build()
    if a.check or not (a.force or a.out):
        wrong = unfit(name, last)
        if digest(check_env.RECORDER) not in last.values():
            wrong.append(check_env.RECORDER)
        if a.check or not wrong:
            say("build_fits" if not wrong else "build_changed" if last else "build_none", ", ".join(wrong) or name)
            return 1 if wrong else 0
    lacking = [p for p in [check_env.CSC] + [os.path.join(HERE, s) for s in SOURCES] if not os.path.isfile(p)]
    if lacking:
        say("build_lacks", ", ".join(lacking))
        return 1
    out = os.path.abspath(a.out or HERE)
    os.makedirs(out, exist_ok=True)
    here = os.path.samefile(out, HERE)
    made, copy = os.path.join(out, name), os.path.join(out, check_env.RECORDER)
    there = [p for p in (made, copy) if os.path.exists(p)]
    if there and not a.force and not (here and all(digest(p) in last.values() for p in there)):     # not made here
        say("build_there", ", ".join(there))
        return 1
    busy = [p for p in there if in_use(p)]
    if busy:
        say("build_in_use", ", ".join(busy))
        return 1
    fresh, second = made + ".new", copy + ".new"
    sources = {s: digest(s) for s in SOURCES}
    try:
        r = subprocess.run([check_env.CSC, "-nologo", "-optimize+", "-platform:x64", "-r:System.Drawing.dll",
                            "-out:" + fresh] + [os.path.join(HERE, s) for s in SOURCES],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if r.returncode or not os.path.isfile(fresh):
            say("build_failed")
            print(r.stdout.decode("mbcs" if os.name == "nt" else "utf-8", "replace").strip()[-4000:])
            return 1
        shutil.copyfile(fresh, second)
        os.replace(fresh, made)
        os.replace(second, copy)
    finally:
        for p in (fresh, second):
            if os.path.exists(p):
                os.remove(p)
    if here:
        with open(os.path.join(HERE, RECORD), "w", encoding="ascii", newline="\n") as f:
            json.dump({name: digest(made), **sources}, f, indent=2)
    say("build_made", "%s (%d bytes)" % (made, os.path.getsize(made)))
    say("build_copied", copy)
    say("build_not_started")
    return 0


if __name__ == "__main__":
    sys.exit(main())
