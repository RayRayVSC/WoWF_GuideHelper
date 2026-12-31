"""Tells what this computer still lacks to use the project. Read only: no key, no walk, no download, nothing is written.

    python -B wowhelper/check_env.py                 the environment test: do the menu and the checks have what they need?
    python -B wowhelper/check_env.py --for walk      is everything there for a real walk in the game?
    ... --json                                       the same facts as one JSON object (for programs and agents)
    ... --game <folder>                              the game's folder, when neither data/nav/config.json ("game_dir")
                                                     nor the variable WOW_DIR names it and the game is not running

Exit code 0: everything for the asked level is there; 1: something is missing (each line says what to do); 2: wrong call.
The words are in data/env_check.tsv, the map files in data/data_files.tsv. Any Python from 3.8 on can run this file, with
nothing installed; the project itself needs the version that the check asks for. When the project has a Python of its own
(.venv, made by setup.bat, used by navmenu.bat), that one is judged and not the one that runs this file."""
import sys

if sys.version_info < (3, 8):
    sys.exit("This check needs Python 3.8 or newer, the project Python 3.10 (64 bit). This one is " + sys.version.split()[0])

import argparse  # noqa: E402
import ctypes  # noqa: E402
import glob  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import platform  # noqa: E402
import re  # noqa: E402
import struct  # noqa: E402

import navhome  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LEVELS = ("dry", "walk")                # what --for can ask
MAP3D = ("venv/Scripts/python.exe", "out/walkgrid_dd.npz", "out/harbour/walkgrid_dd_h.npz")   # made by build_mesh3d.py
WINDOW = (2370, 1333)                   # the inner size of the game window in which the picture reading was measured
CSC = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Microsoft.NET", "Framework64", "v4.0.30319", "csc.exe")
BASH = os.path.join(os.environ.get("ProgramFiles", "C:\\Program Files"), "Git", "bin", "bash.exe")   # as navmenu.Paths
RECORDER = "nav_rec.exe"                # the second name of the executor: the scripts read the screen with it
ADDON = ("NavHud.toc", "NavHud.lua")
VENV = ".venv"                          # the project's own Python: made by setup_all.py, used by navmenu.bat
# The keys the executor presses, what the game must do with each, and whether it does so unless a file says otherwise.
KEYS = (("F", "INTERACTTARGET", False), ("NUMPADDIVIDE", "TOGGLERUN", True), ("W", "MOVEFORWARD", True),
        ("S", "MOVEBACKWARD", True), ("SPACE", "JUMP", True), ("LEFT", "TURNLEFT", True), ("RIGHT", "TURNRIGHT", True),
        ("NUMPADPLUS", "MINIMAPZOOMIN", True), ("NUMPADMINUS", "MINIMAPZOOMOUT", True))
SETTINGS = (("set_interact", "SoftTargetInteract", "3"), ("set_windowed", "GxMaximize", "0"),
            ("set_language", "textLocale", "zhTW"))


def table(*parts):
    """The rows of a table of this folder without its head line, [] when it is not there."""
    try:
        with open(os.path.join(HERE, *parts), encoding="utf-8-sig") as f:
            return [ln.split("\t") for ln in f.read().split("\n")[1:] if ln.strip()]
    except OSError:
        return []


def words(name="env_check.tsv"):
    """{id: (text, what to do)} of data/env_check.tsv, or of another table like it."""
    return {r[0]: (r[1], r[2] if len(r) > 2 else "") for r in table("data", name) if len(r) > 1}


def size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return -1


def valid_executor_name(name):
    return (isinstance(name, str) and name.lower() != RECORDER
            and re.fullmatch(r"[\w.-]+\.exe", name, re.ASCII) is not None)


def executor_status():
    """Check both installed programs without claiming they match a particular build."""
    try:
        exe = navhome.settings(HERE).get("exe")
    except navhome.NotSet:
        return False, ("is_missing", navhome.CONFIG)
    if not valid_executor_name(exe):
        return False, ("is_missing", '"exe"')
    missing = [n for n in (exe, RECORDER) if size(os.path.join(HERE, n)) < 100000]
    if missing:
        return False, ("is_missing", ", ".join(missing))
    return True, "%s, %s" % (exe, RECORDER)


def venv_config():
    """What pyvenv.cfg says about the project's own Python, {} when there is none."""
    try:
        with open(os.path.join(ROOT, VENV, "pyvenv.cfg"), encoding="utf-8-sig") as f:
            parts = [ln.partition("=") for ln in f]
        return {key.strip().lower(): value.strip() for key, _, value in parts}
    except (OSError, ValueError):
        return {}


def own_python():
    """The same, but {} when that Python cannot start: it needs the one that it was made with."""
    cfg = venv_config()
    needs = (os.path.join(ROOT, VENV, "Scripts", "python.exe"), os.path.join(cfg.get("home", ""), "python.exe"))
    return cfg if all(os.path.isfile(p) for p in needs) else {}


def venv_version(cfg):
    """The version in such a text: "3.10.11" or "3.10.11.final.0"."""
    return cfg.get("version_info") or cfg.get("version", "")


def packages():
    """[(name, wanted version, found version or None)] of requirements.txt, looked up in the project's own Python when there
    is one, else in this one."""
    from importlib import metadata
    out, where = [], {}
    if own_python():
        where["path"] = [os.path.join(ROOT, VENV, "Lib", "site-packages")]
    try:
        with open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8-sig") as f:
            lines = f.readlines()
    except OSError:
        return out
    for ln in lines:
        m = re.match(r"([A-Za-z0-9_.-]+)\s*==\s*([0-9][^\s;#]*)", ln)
        if m:
            try:
                have = next(iter(metadata.distributions(name=m.group(1), **where))).version
            except Exception:           # noqa - not installed, or its files are damaged
                have = None
            out.append((m.group(1), m.group(2), have))
    return out


def game_windows():
    """[(handle, (width, height))] of the running game's windows as the executor sees them, (0, 0) for one that is
    minimised. Only asks Windows for names and sizes; no picture is taken."""
    if os.name != "nt":
        return []
    from ctypes import wintypes
    user, kernel, found = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32"), []
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                  ctypes.POINTER(wintypes.DWORD))
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    each_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = (each_type, wintypes.LPARAM)
    user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user.GetClientRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    user.IsWindowVisible.argtypes = user.IsIconic.argtypes = (wintypes.HWND,)
    user.SetProcessDPIAware()           # real pixels, as WowHelper.cs reads them, also on a scaled screen

    @each_type
    def each(hwnd, _):
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h = kernel.OpenProcess(0x1000, False, pid.value) if user.IsWindowVisible(hwnd) else None
        if h:
            text, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            ok = kernel.QueryFullProcessImageNameW(h, 0, text, ctypes.byref(n))
            kernel.CloseHandle(h)
            if ok and os.path.basename(text.value).lower() == "wow.exe":
                r = wintypes.RECT()
                user.GetClientRect(hwnd, ctypes.byref(r))
                found.append((hwnd, (0, 0) if user.IsIconic(hwnd) else (r.right, r.bottom)))
        return True
    user.EnumWindows(each, 0)
    return found


def game_window():
    """(width, height) of the game's biggest window, None when there is none."""
    return max((size for _, size in game_windows()), key=lambda wh: wh[0] * wh[1], default=None)


def map_files():
    """(names that a walk needs and lacks, names that only make it better and are not there) of data/data_files.tsv;
    None when that list is missing."""
    rows = [r for r in table("data", "data_files.tsv") if len(r) > 2 and r[1].isdigit()]
    if not rows:
        return None
    lacking = [r for r in rows if size(os.path.join(ROOT, *r[0].split("/"))) < int(r[1])]
    return [r[0] for r in lacking if r[2] == "yes"], [r[0] for r in lacking if r[2] != "yes"]


def addon_state(client):
    """'same' / 'other' / 'none': NavHud in the game's folder next to the one of this project."""
    try:
        for name in ADDON:
            with open(os.path.join(HERE, "addon", "NavHud", name), "rb") as f, \
                    open(os.path.join(client, "Interface", "AddOns", "NavHud", name), "rb") as g:
                if f.read().replace(b"\r\n", b"\n") != g.read().replace(b"\r\n", b"\n"):
                    return "other"
    except OSError:
        return "none"
    return "same"


def written_settings(client):
    """({key: command}, {setting in small letters: value}) as the game has written them down for the account and character
    that were used last; None when it has not done so yet. It writes them at logout and at /reload. A character with keys
    of its own has a file with all of them; what stands in no file is as the game brings it."""
    def lines(rule, *files):
        out = {}
        for p in files:
            try:
                with open(p, encoding="utf-8", errors="replace") as f:
                    out.update(m.groups() for m in map(rule.match, f) if m)
            except OSError:
                pass
        return out

    def newest(*folder):
        got = [p for name in ("bindings-cache.wtf", "config-cache.wtf")
               for p in glob.glob(os.path.join(accounts, *(folder + (name,))))]
        return os.path.dirname(max(got, key=os.path.getmtime)) if got else ""
    accounts = os.path.join(glob.escape(client), "WTF", "Account")
    player = newest("*", "*", "*")
    account = os.path.dirname(os.path.dirname(player)) if player else newest("*")
    if not account:
        return None
    keys = os.path.join(player, "bindings-cache.wtf") if player else ""
    binds = lines(re.compile(r"\s*bind\s+(\S+)\s+(\S+)", re.I), keys if os.path.isfile(keys) else
                  os.path.join(account, "bindings-cache.wtf"))
    values = lines(re.compile(r'\s*SET\s+(\S+)\s+"(.*)"', re.I), os.path.join(client, "WTF", "Config.wtf"),
                   os.path.join(account, "config-cache.wtf"), os.path.join(player, "config-cache.wtf"))
    return binds, {k.lower(): v for k, v in values.items()}


def game_settings(client):
    """[(id, right, what was found)] of the keys and settings that a walk needs; None when the game has written none yet."""
    got = written_settings(client)
    if got is None:
        return None
    out = []
    for key, command, preset in KEYS:
        have = got[0].get(key, command if preset else "")
        out.append(("key_" + key, have == command, "" if have == "NONE" else have))
    for name, setting, value in SETTINGS:
        have = got[1].get(setting.lower(), "")
        out.append((name, have == value, have))
    return out


def look(given=""):
    """[(id, level, there, what was found)] - the one place that knows what is needed. What was found is a text, or a
    tuple: the id of a sentence in data/env_check.tsv and what goes into it."""
    out = []

    def add(name, level, there, found):
        out.append((name, level, bool(there), found))
    system = sys.getwindowsversion() if os.name == "nt" else None
    add("windows", "dry", system and system.major >= 10, platform.platform())
    bits, own = struct.calcsize("P") * 8, own_python()
    if own:
        add("python", "dry", venv_version(own).startswith("3.10."), "%s, %s" % (venv_version(own), VENV))
    else:
        add("python", "dry", sys.version_info[:2] == (3, 10) and bits == 64, "%s, %d bit" % (platform.python_version(), bits))
    wanted = packages()
    bad = [n + ("" if have is None else " %s -> %s" % (have, w)) for n, w, have in wanted if have != w]
    add("packages", "dry", wanted and not bad, ("packages_bad", ", ".join(bad)) if bad else
        ("packages_ok", len(wanted)) if wanted else ("is_missing", "requirements.txt"))
    add("folder", "dry", " " not in ROOT and all(ord(c) < 128 for c in ROOT), ROOT)
    for name, path in (("bash", BASH), ("compiler", CSC)):
        add(name, "walk", os.path.isfile(path), path if os.path.isfile(path) else ("is_missing", path))
    add("executor", "walk", *executor_status())
    ground = map_files()
    if ground is None:
        ground = ["wowhelper/data/data_files.tsv"], []
    add("map_data", "walk", not ground[0], ("is_missing", ", ".join(ground[0])) if ground[0] else
        ("lacks_extra", ", ".join(ground[1])) if ground[1] else "")
    client = navhome.client_dir(given, HERE)
    state = addon_state(client) if client else "unknown"
    add("addon", "walk", state == "same", client if state == "same" else ("addon_" + state, client))
    written, word = game_settings(client) if client else None, words()
    lost = None if written else ("settings_none",) if client else ("addon_unknown",)
    wrong = {name: have for name, right, have in written or () if not right}
    tongue = wrong.pop("set_language", "zhTW")
    names = ", ".join(word.get(name, (name,))[0] for name in wrong)
    add("game_settings", "walk", written and not names, lost or (("settings_off", names) if names else ""))
    add("locale", "walk", written and tongue == "zhTW", lost or tongue or ("not_set",))
    window = game_window()
    add("game", "walk", window, "" if window else ("not_running",))
    add("window", "walk", window == WINDOW,
        ("not_running",) if window is None else ("minimised",) if window == (0, 0) else "%d x %d" % window)
    try:
        there = bool(navhome.char_number(HERE))
    except navhome.NotSet:
        there = False
    add("character", "walk", there, ("is_set",) if there else ("not_set",))     # the number itself is never shown
    planner = [n for n in MAP3D
               if size(os.path.join(ROOT, "wowhelper_dev", "mesh3d", *n.split("/"))) < 1]
    add("planner", "walk", not planner,
        ("is_missing", ", ".join("wowhelper_dev/mesh3d/" + n for n in planner)) if planner else "")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="What this computer still lacks to use the project (read only).")
    ap.add_argument("--for", dest="level", choices=LEVELS, default="dry",
                    help="dry: the menu and the checks, without the game; walk: a real walk")
    ap.add_argument("--json", action="store_true", help="one JSON object instead of text")
    ap.add_argument("--game", default="", metavar="FOLDER", help="the game's folder, when it is not running")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure") and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    word = words()

    def say(key, *put):
        text = word.get(key, (key, ""))[0]
        return text.replace("%s", " ".join(str(p) for p in put)) if put else text
    items = [dict(id=name, level=level, ok=there, name=say(name),
                  found=say(*found) if isinstance(found, tuple) else found,
                  fix="" if there else word.get(name, ("", ""))[1]) for name, level, there, found in look(a.game)]
    ready = {}
    for level in LEVELS:
        ready[level] = all(q["ok"] for q in items if q["level"] == level) and all(ready.values())
    if a.json:
        print(json.dumps({"root": ROOT, "asked": a.level, "ready": ready, "items": items}, ensure_ascii=False, indent=1))
        return 0 if ready[a.level] else 1
    for level in LEVELS:
        print(say("level_" + level))
        for q in items:
            if q["level"] == level:
                mark = say("yes" if q["ok"] else "no")
                print("  [%s] %s%s" % (mark, q["name"], "  " + q["found"] if q["found"] else ""))
                if q["fix"]:
                    print("        -> " + q["fix"])
    print(say("end_walk" if ready["walk"] else "end_dry" if ready["dry"] else "end_none"))
    return 0 if ready[a.level] else 1


if __name__ == "__main__":
    sys.exit(main())
