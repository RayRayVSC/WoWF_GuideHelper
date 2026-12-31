"""Gets this project ready on this computer. setup.bat in the project's folder finds Python 3.10 and starts this file.

    setup.bat                        everything. What is there already is skipped, so it can be run again at any time
    setup.bat --only NAME[,NAME]     only these steps: python game addon window executor character packages map3d prepare
                                     private settings check
    setup.bat --game DIR             the game's folder, for when it is not found or there are several
    setup.bat --addon                yes: put NavHud into the game's AddOns folder, or update it there (--no-addon: no)
    setup.bat --window               yes: give the game's window the size that the program reads (check_env.WINDOW)
    setup.bat --character            yes: the character that is logged in now takes the place of the one in the settings
    setup.bat --json                 one JSON object at the end, for programs and agents; the progress goes to stderr

On a terminal it asks. Where nobody can answer it does not wait: the step is reported as "needs_yes", with the argument
that says yes. The questions come before the long calculations.

What it changes: .venv, the executor, the 3D map and the caches of the planners in this folder; "game_dir" and the number of
the character in wowhelper/data/nav/config.json; marks in .git of this copy; with a yes NavHud in the game's folder and the
size of the game's window. It downloads the packages of requirements.txt. It sends no key to the game.

Exit code 0: everything for a real walk is there (with --only: these steps are in order); 1: something is missing, the end
says what to do in which order; 2: wrong call. The words are in data/setup.tsv and data/env_check.tsv."""
import argparse
import contextlib
import ctypes
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import venv

import build_nav
import check_env
import navhome

STEPS = ("python", "game", "addon", "window", "executor", "character", "packages", "map3d", "prepare", "private", "settings",
         "check")
GOOD = ("there", "done", "skipped")
TITLE = {"map3d": "planner", "settings": "game_settings"}       # a step is called as the thing that it brings
# What check_env.py looks at, in the order in which somebody can do it, and the step that brings it.
ORDER = (("windows", ""), ("python", ""), ("folder", ""), ("packages", "packages"), ("bash", ""), ("compiler", ""),
         ("executor", "executor"), ("map_data", ""), ("game_dir", "game"), ("planner", "map3d"), ("prepare", "prepare"),
         ("addon", "addon"),
         ("game", ""), ("game_settings", "settings"), ("locale", "settings"), ("window", "window"),
         ("character", "character"))
MODULES = "import numpy, numba, scipy.ndimage, PIL.Image, psutil"
NO_NET = re.compile("NewConnectionError|getaddrinfo|ConnectTimeout|ReadTimeout|Max retries|ProxyError|SSLError|"
                    "from versions: none")


def is_screen(f):
    try:
        return f.isatty()
    except (AttributeError, ValueError):                        # none at all, or closed
        return False


# ---------------------------------------------------------------- other programs
def project_python():
    """The Python that the project's programs run with."""
    own = os.path.join(check_env.ROOT, check_env.VENV, "Scripts", "python.exe")
    return own if check_env.own_python() else sys.executable


def child(cmd, each=None):
    """(exit code, last line) of a program that gets no input; every line that it prints goes to each()."""
    last, env = "", dict(os.environ, PYTHONIOENCODING="utf-8")
    with subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as p:
        for raw in p.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            last = line or last
            if each and line:
                each(line)
    return p.returncode, last


def compile_executor(*args):
    """(exit code, last line) of build_nav.py; 2 when it does not know the argument."""
    text = io.StringIO()
    with contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
        try:
            code = build_nav.main(list(args))
        except SystemExit as e:
            code = e.code
    return code, (text.getvalue().strip().splitlines() or [""])[-1]


def read_hud():
    """What the executor reads once from the strip that NavHud draws, as it prints it. It sends nothing to the game."""
    out = os.path.join(check_env.ROOT, "logs", "nav2")
    os.makedirs(out, exist_ok=True)
    try:
        return subprocess.run([os.path.join(check_env.HERE, check_env.RECORDER), out, "hud"], cwd=check_env.HERE,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=30).stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return "reason=timeout"


# ---------------------------------------------------------------- the settings
def change_settings(places, want):
    """Changes data/nav/config.json at the first of these places, (rule, what to put there), that is in its text. All other
    text stays as it is. ValueError when the settings would then be others than want(settings)."""
    path = os.path.join(check_env.HERE, *navhome.CONFIG.split("/"))
    with open(path, encoding="utf-8", newline="") as f:
        text = f.read()
    new = next((new for new, n in (re.subn(rule, put, text) for rule, put in places) if n), text)
    if json.loads(new.lstrip("\ufeff")) != want(json.loads(text.lstrip("\ufeff"))):
        raise ValueError(navhome.CONFIG)
    with open(path + ".new", "w", encoding="utf-8", newline="") as f:
        f.write(new)
    os.replace(path + ".new", path)


def write_game_dir(folder):
    value = json.dumps(folder)
    change_settings([(r'("game_dir"\s*:\s*)(?:null|"(?:[^"\\]|\\.)*")', lambda m: m.group(1) + value),
                     (r"\A(\ufeff?\s*{)(\s*)", lambda m: '%s"game_dir": %s,%s' % (m.group(0), value, m.group(2) or " "))],
                    lambda cfg: dict(cfg, game_dir=folder))


def write_character(number):
    """In prefix_steps: in the place of the one that is there, else as the second, because the first has a meaning."""
    value = '"navchar:%s"' % number

    def want(cfg):
        steps = cfg["prefix_steps"]
        at = [i for i, step in enumerate(steps) if str(step).startswith("navchar:")]
        steps[at[0] if at else 1:at[0] + 1 if at else 1] = [json.loads(value)]
        return cfg
    change_settings([(r'"navchar:[^"]*"', value),
                     (r'"prefix_steps"\s*:\s*\[\s*"[^"]*"', lambda m: "%s, %s" % (m.group(0), value))], want)


# ---------------------------------------------------------------- the game's folder
def client_in(path):
    """The game's own folder (navhome.CLIENT) for that folder, the one above it or the one of another edition next to it;
    "" when the game is not there."""
    path = str(path or "").strip().strip('"').strip()
    if path:
        path = os.path.abspath(path)
        for p in (path, os.path.join(path, navhome.CLIENT), os.path.join(os.path.dirname(path), navhome.CLIENT)):
            if os.path.basename(p).lower() == navhome.CLIENT and any(
                    os.path.isfile(os.path.join(p, n)) for n in ("Wow.exe", "WowClassic.exe")):
                return p
    return ""


def launcher_folders():
    """The folders that the game's launcher has installed something in."""
    try:
        with open(os.path.join(os.environ.get("ProgramData", ""), "Battle.net", "Agent", "product.db"), "rb") as f:
            data = f.read()
    except OSError:
        return []
    return [data[m.start():m.start() + data[m.start() - 1]].decode("utf-8", "replace")     # its length stands before a text
            for m in re.finditer(rb"[A-Za-z]:[/\\]", data) if m.start()]


def registry_folders():
    """The folders of the installed programs of Windows that are called after the game."""
    import winreg
    out = []
    for root, view in ((winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
                       (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY), (winreg.HKEY_CURRENT_USER, 0)):
        try:
            with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", 0,
                                winreg.KEY_READ | view) as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    with contextlib.suppress(OSError), winreg.OpenKey(key, winreg.EnumKey(key, i)) as k:
                        if "World of Warcraft" in str(winreg.QueryValueEx(k, "DisplayName")[0]):
                            out.append(str(winreg.QueryValueEx(k, "InstallLocation")[0]))
        except OSError:
            pass
    return out


def usual_folders():
    """The places where the game is mostly put, on every fixed drive."""
    kernel = ctypes.WinDLL("kernel32")
    bits = kernel.GetLogicalDrives()
    drives = [chr(65 + i) + ":\\" for i in range(26) if bits >> i & 1]
    return [os.path.join(d, p, "World of Warcraft") for d in drives if kernel.GetDriveTypeW(ctypes.c_wchar_p(d)) == 3
            for p in ("", "Program Files (x86)", "Program Files", "Games", "Blizzard", "Battle.net")]


def installed_games():
    """The game's own folders on this computer, each once."""
    found = {}
    for path in launcher_folders() + registry_folders() + usual_folders():
        client = client_in(path)
        if client:
            found.setdefault(os.path.normcase(client), client)
    return list(found.values())


# ---------------------------------------------------------------- the game's window
def fit_window(hwnd, want):
    """Gives a window this inner size in real pixels. (id of the sentence that tells what came of it, what goes into it)"""
    from ctypes import wintypes as w
    user = ctypes.WinDLL("user32")

    class Monitor(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("all", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]
    user.MonitorFromWindow.restype = w.HANDLE
    user.MonitorFromWindow.argtypes = (w.HWND, w.DWORD)
    user.GetMonitorInfoW.argtypes = (w.HANDLE, ctypes.POINTER(Monitor))
    user.GetWindowRect.argtypes = user.GetClientRect.argtypes = (w.HWND, ctypes.POINTER(w.RECT))
    user.GetWindowLongW.argtypes = user.ShowWindowAsync.argtypes = (w.HWND, ctypes.c_int)
    user.IsIconic.argtypes = user.IsZoomed.argtypes = (w.HWND,)
    user.SetWindowPos.argtypes = (w.HWND, w.HWND) + (ctypes.c_int,) * 4 + (w.UINT,)
    user.SetProcessDPIAware()
    outer, inner, screen = w.RECT(), w.RECT(), Monitor(size=ctypes.sizeof(Monitor))

    def wait_for(good):
        for _ in range(20):
            if good():
                return True
            time.sleep(0.1)
        return False

    def size():
        user.GetClientRect(hwnd, ctypes.byref(inner))
        return inner.right, inner.bottom
    if user.IsIconic(hwnd) or user.IsZoomed(hwnd):
        user.ShowWindowAsync(hwnd, 9)                               # SW_RESTORE
        wait_for(lambda: not user.IsIconic(hwnd) and not user.IsZoomed(hwnd))
    if user.GetWindowLongW(hwnd, -16) & 0xC00000 != 0xC00000:       # no title bar: the game fills the screen
        return "window_full",
    user.GetMonitorInfoW(user.MonitorFromWindow(hwnd, 2), ctypes.byref(screen))
    room = screen.all.right - screen.all.left, screen.all.bottom - screen.all.top
    if room[0] < want[0] or room[1] < want[1]:
        return "window_screen", "%d x %d" % room, "%d x %d" % want
    for _ in range(3):                                              # again: the frame can change with the size
        have = size()
        user.GetWindowRect(hwnd, ctypes.byref(outer))
        wide, high = want[0] + outer.right - outer.left - have[0], want[1] + outer.bottom - outer.top - have[1]
        left = max(screen.work.left, min(outer.left, screen.work.right - wide))
        top = max(screen.work.top, min(outer.top, screen.work.bottom - high))
        user.SetWindowPos(hwnd, None, left, top, wide, high, 0x4014)    # not to the front, and without waiting for the game
        if wait_for(lambda: size() == want):
            return "window_done", "%d x %d" % want
    return "window_refused", "%d x %d" % size()


# ---------------------------------------------------------------- the steps
class Setup:
    """One run. Every do_ method is a step and gives its state, a sentence about it and maybe the argument that says yes."""

    def __init__(self, a):
        self.a, self.steps, self.restart = a, [], False
        self.word = dict(check_env.words(), **check_env.words("setup.tsv"))
        self.out = sys.stderr if a.json else sys.stdout
        self.people = not a.json and is_screen(sys.stdin) and is_screen(sys.stdout)

    def say(self, key, *put):
        text = self.word.get(key, (key, ""))[0]
        for p in put:
            text = text.replace("%s", str(p), 1)
        return text

    def tell(self, text, indent=2, end="\n"):
        print("\n".join(" " * indent + ln if ln else "" for ln in text.split("\n")), end=end, file=self.out, flush=True)

    def answer(self, text):
        """What somebody types, None when nobody can."""
        if not self.people:
            return None
        self.tell(text, end="")
        try:
            return input().strip()
        except EOFError:
            return None

    def ask(self, key, *put, usual=True):
        """True or False, None when nobody can answer. Enter alone means the usual answer."""
        got = self.answer(self.say(key, *put) + self.say("answer_yes" if usual else "answer_no"))
        return got if got is None else got.lower().startswith("y") if got else usual

    def client(self):
        return client_in(navhome.client_dir("", check_env.HERE))

    def checked(self):
        """What check_env.py says about a real walk, as it prints it."""
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            check_env.main(["--for", "walk", "--json"])
        return json.loads(text.getvalue())

    def item(self, name):
        return next(q for q in self.checked()["items"] if q["id"] == name)

    def do_python(self):
        items = {q["id"]: q for q in self.checked()["items"]}
        for name in ("windows", "folder", "python"):
            if not items[name]["ok"]:
                return "missing", "%s\n%s" % (items[name]["found"], items[name]["fix"])
        return "there", items["python"]["found"]

    def do_packages(self):
        def bad():
            return [n for n, wanted, have in check_env.packages() if have != wanted]
        folder, cfg, state = os.path.join(check_env.ROOT, check_env.VENV), check_env.venv_config(), "there"
        version = check_env.venv_version(cfg)
        if cfg and not version.startswith("3.10."):
            return "failed", self.say("venv_other", version)
        if not check_env.own_python():
            if sys.version_info[:2] != (3, 10):
                return "missing", self.word["python"][1]
            self.tell(self.say("venv_make"), 4)
            venv.create(folder)
        if not os.path.isdir(os.path.join(folder, "Lib", "site-packages", "pip")):      # it is new, or was cut short
            child([project_python(), "-m", "ensurepip", "--default-pip"])
        if bad():
            offline, state = [], "done"

            def each(line):
                if NO_NET.search(line):
                    offline.append(line)
                elif line.startswith("Collecting "):
                    self.tell(self.say("pip_get", line.split()[1]), 4)
                elif line.startswith("Installing collected"):
                    self.tell(self.say("pip_put"), 4)
            self.tell(self.say("pip_start", len(check_env.packages())), 4)
            code, last = child([project_python(), "-m", "pip", "install", "--no-input", "--disable-pip-version-check", "-r",
                                os.path.join(check_env.ROOT, "requirements.txt")], each)
            if code or bad():
                return "failed", self.say("pip_no_net") if offline else self.say("pip_failed", last)
        code, last = child([project_python(), "-B", "-c", MODULES])
        if code:
            return "failed", self.say("pip_no_load", last)
        return state, self.say("packages_ok", len(check_env.packages()))

    def do_executor(self):
        name = navhome.settings(check_env.HERE).get("exe")
        if compile_executor("--check")[0] == 0:
            return "there", name
        code, last = compile_executor()
        q = self.item("executor")
        if code or not q["ok"]:
            return "failed", last if code else "%s\n%s" % (q["found"], q["fix"])
        return "done", name

    def do_game(self):
        known = [self.a.game] if self.a.game else [navhome.client_dir("", check_env.HERE), os.environ.get("WOW_DIR"),
                                                   navhome.running_client()]       # the first one is not there any more?
        client = next(filter(None, map(client_in, known)), "")
        if not client and self.a.game:
            return "missing", self.say("game_not_there", self.a.game), "--game DIR"
        found = [] if client else installed_games()
        client = client or (found[0] if len(found) == 1 else "")
        while not client:
            if self.people and found:
                self.tell("\n".join([self.say("game_list")] + ["  %d. %s" % q for q in enumerate(found, 1)]))
            got = self.answer(self.say("game_pick" if found else "game_type"))
            if not got:
                text = self.say("game_many", len(found), self.say("and").join(found)) if found else self.say("game_none")
                return "needs_yes" if found and got is None else "missing", text, "--game DIR"
            client = found[int(got) - 1] if got.isdigit() and 0 < int(got) <= len(found) else client_in(got)
            if not client:
                self.tell(self.say("game_not_there", got))
        folder = os.path.dirname(client).replace("\\", "/")
        if client_in(navhome.settings(check_env.HERE).get("game_dir")) == client:
            return "there", folder
        write_game_dir(folder)
        return "done", self.say("game_saved", folder)

    def do_map3d(self):
        folder, lacking = os.path.dirname(self.client()), ""
        if not folder:
            lacking = self.say("needs_game")
        elif not os.path.isfile(os.path.join(folder, ".build.info")):
            lacking = self.say("map3d_no_files", folder)
        return self.tool(os.path.join(check_env.ROOT, "wowhelper_dev", "mesh3d", "build_mesh3d.py"), lacking)

    def do_prepare(self):
        return self.tool(os.path.join(check_env.HERE, "prepare_plans.py"),
                         "" if self.item("planner")["ok"] else self.say("needs_map3d"))

    def tool(self, path, lacking):
        """A program that tells with --check whether it has something to do. lacking: what it needs and does not have."""
        cmd = [project_python(), "-B", path]
        if child(cmd + ["--check"])[0] == 0:
            return "there", ""
        if lacking or not self.item("packages")["ok"]:
            return "missing", lacking or self.say("needs_packages")
        code, last = child(cmd, lambda line: self.tell(line, 4))
        return ("failed", last) if code else ("done", "")

    def do_addon(self):
        client = self.client()
        if not client:
            return "missing", self.say("needs_game")
        state, target = check_env.addon_state(client), os.path.join(client, "Interface", "AddOns", "NavHud")
        if state == "same":
            return "there", target
        yes = self.a.addon if self.a.addon is not None else self.ask("addon_ask_" + state, target)
        if yes is None:
            return "needs_yes", self.say("addon_yes", target), "--addon"
        if not yes:
            return "skipped", self.say("addon_no")
        try:                                    # files of the user's own in that folder stay
            shutil.copytree(os.path.join(check_env.HERE, "addon", "NavHud"), target, dirs_exist_ok=True)
        except OSError:
            return "failed", self.say("addon_no_write", target)
        self.restart = state == "none" and bool(check_env.game_windows())
        return "done", self.say("addon_updated" if state == "other" else "addon_new", target)

    def do_settings(self):
        client = self.client()
        if not client:
            return "missing", self.say("needs_game")
        got = check_env.game_settings(client)
        if got is None:
            return "missing", self.say("settings_none")
        wrong = [(name, have) for name, right, have in got if not right]
        if not wrong:
            return "there", self.say("settings_ok")
        lines, commands = [self.say("settings_wrong", len(wrong))], {key: command for key, command, _ in check_env.KEYS}
        for name, have in wrong:
            title, way = self.word[name]
            if name.startswith("key_"):
                way = self.say("settings_key", title, way, name[4:], commands[name[4:]])
            lines += [self.say("settings_now" if have else "settings_unset", title, have), "  " + way]
        if any(name.startswith("key_") for name, _ in wrong):
            lines.append(self.say("settings_run"))
        return "missing", "\n".join(lines + [self.say("settings_late")])

    def do_window(self):
        windows = check_env.game_windows()
        if not windows:
            return "missing", self.say("window_no_game")
        hwnd, size = max(windows, key=lambda q: q[1][0] * q[1][1])
        now, want = self.say("minimised") if size == (0, 0) else "%d x %d" % size, "%d x %d" % check_env.WINDOW
        if size == check_env.WINDOW:
            return "there", now
        yes = self.a.window or self.ask("window_ask", now, want)
        if yes is None:
            return "needs_yes", self.say("window_yes", now, want), "--window"
        if not yes:
            return "skipped", self.say("window_no", now)
        said = fit_window(hwnd, check_env.WINDOW)
        return "done" if said[0] == "window_done" else "missing", self.say(*said)

    def do_character(self):
        if check_env.size(os.path.join(check_env.HERE, check_env.RECORDER)) < 1:
            return "missing", self.say("needs_executor")
        if not check_env.game_windows():
            return "missing", self.say("char_no_game")
        text = read_hud()
        read = re.search(r"^hud result=ok .*\bhash=([1-9][0-9]{0,9})\b", text, re.M)
        if not read:
            why = re.search(r"\breason=([a-z_]+)", text)
            return "missing", self.say("char_unread", why.group(1) if why else "-")
        try:
            old = navhome.char_number(check_env.HERE)
        except navhome.NotSet:
            old = ""
        if old == read.group(1):
            return "there", ""
        yes = not old or self.a.character or self.ask("char_ask", usual=False)
        if yes is None:
            return "needs_yes", self.say("char_yes"), "--character"
        if not yes:
            return "skipped", self.say("char_kept")
        write_character(read.group(1))
        return "done", self.say("char_done")

    def do_private(self):
        def git(*args, **more):
            r = subprocess.run(["git", "-C", check_env.ROOT] + list(args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               **(more or {"stdin": subprocess.DEVNULL}))
            return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""
        top = git("rev-parse", "--show-toplevel").strip() if shutil.which("git") else ""
        if not top or not os.path.samefile(top, check_env.ROOT):
            return "skipped", self.say("private_none")
        files = [f for f in git("ls-files", "-z", "-v", "--", "wowhelper/data/nav").split("\0") if f]
        seen = [f[2:] for f in files if f[0] != "S"]
        local = os.path.join(check_env.ROOT, git("rev-parse", "--git-path", "info/exclude").strip())
        have = ""
        if os.path.isfile(local):
            with open(local, encoding="utf-8", errors="replace") as f:
                have = f.read()
        more = ["/wowhelper/data/%s/" % n for n in ("nav", "mesh3d", "approach")]       # new files that a walk makes there
        more = [n for n in more if n not in have.split("\n")]
        if seen:
            git("update-index", "--skip-worktree", "-z", "--stdin", input="\0".join(seen).encode("utf-8"))
        if more:
            os.makedirs(os.path.dirname(local), exist_ok=True)
            with open(local, "a", encoding="utf-8", newline="\n") as f:
                f.write(("" if have.endswith("\n") or not have else "\n") + "\n".join(more) + "\n")
        return "done" if seen or more else "there", self.say("private_done", len(files))

    def do_check(self):
        """The list of what is there, and what to do next in the order in which it can be done."""
        got = self.checked()
        items, done = {q["id"]: q for q in got["items"]}, {q["name"]: q for q in self.steps}
        self.tell("")
        self.tell(self.say("list_head"), 0)
        self.next = []
        for name, step in ORDER:
            q, s = items.get(name), done.get(step)
            if name == "game" and self.restart:
                self.next.append(dict(id="restart", name=self.say("next_restart"), text=self.word["next_restart"][1]))
            if not q:                           # check_env.py does not ask for it: a walk works without it
                if not s:
                    continue
                q = dict(ok=s["state"] in GOOD, name=self.title(step), found="", fix=s["text"])
            mark = self.say("yes" if q["ok"] else "no")
            self.tell("[%s] %s%s" % (mark, q["name"], "  " + q["found"] if q["found"] else ""))
            text = s["text"] if s and s["state"] not in GOOD else q["fix"]
            if not q["ok"] and text not in [n["text"] for n in self.next]:
                self.next.append(dict(id=name, name=q["name"], text=text))
        self.got = got
        if self.next:
            self.tell("")
            self.tell(self.say("next_head"), 0)
            for i, q in enumerate(self.next, 1):
                self.tell("%d. %s" % (i, q["name"]))
                self.tell(q["text"], 5)
        self.tell("")
        return ("there", self.say("end_go")) if got["ready"]["walk"] else ("missing", self.say("end_again"))

    def title(self, name):
        return self.say("title_" + name if "title_" + name in self.word else TITLE.get(name, name))

    def run(self):
        names = [n for n in STEPS if not self.a.only or n in self.a.only]
        long = [n for n in names if n != "check"]
        for i, name in enumerate(long, 1):
            self.tell(self.say("setup_step", "%d/%d" % (i, len(long)), self.title(name)), 0)
            try:
                state, text, *more = getattr(self, "do_" + name)()
            except (ValueError, LookupError) as e:
                state, text, more = "failed", self.say("config_bad", e), []
            except (OSError, subprocess.SubprocessError) as e:
                state, text, more = "failed", str(e), []
            self.steps.append(dict(name=name, state=state, text=text, argument=more[0] if more else ""))
            self.tell(self.say("state_" + state) + (self.say("state_text", text) if text else ""))
            if name == "python" and state != "there":           # nothing else can be right then
                names = names[:1] + ["check"]
                break
        good = all(q["state"] in GOOD for q in self.steps)
        if "check" in names or self.a.json:
            state, text = self.do_check()
            self.tell(text, 0)
            if "check" in names:
                self.steps.append(dict(name="check", state=state, text=text, argument=""))
                good = good and state == "there" if self.a.only else state == "there"
        if self.a.json:
            print(json.dumps(dict(root=check_env.ROOT, asked=names, ready=self.got["ready"], steps=self.steps,
                                  items=self.got["items"], next=self.next), ensure_ascii=False, indent=1))
        return 0 if good else 1

    def before_menu(self):
        """For navmenu.bat. Silent when the three things are there that every start needs, else it offers to get them."""
        lacking = ["packages"] if [n for n, wanted, have in check_env.packages() if have != wanted] else []
        # Older installations have both programs but no build record. Only the menu
        # accepts that case. A present record must still match, even if unreadable.
        if compile_executor("--check")[0]:
            if os.path.lexists(os.path.join(check_env.HERE, build_nav.RECORD)) or not check_env.executor_status()[0]:
                lacking.append("executor")
        try:
            navhome.char_number(check_env.HERE)
        except navhome.NotSet:
            lacking.append("character")
        if not lacking:
            return 0
        self.tell(self.say("menu_lacks", self.say("and").join(self.title(n) for n in lacking)), 0)
        if self.ask("menu_ask"):
            if subprocess.run([os.path.join(check_env.ROOT, "setup.bat"), "--only", ",".join(lacking)]).returncode == 0:
                return 0
            self.answer(self.say("menu_go"))
        else:
            self.tell(self.say("menu_later", ",".join(lacking)), 0)
        return 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    ap = argparse.ArgumentParser(prog="setup.bat", description="Gets this project ready on this computer.")
    ap.add_argument("--only", action="append", default=[], metavar="NAME[,NAME]", help="only these: " + " ".join(STEPS))
    ap.add_argument("--game", default="", metavar="DIR", help="the game's folder")
    ap.add_argument("--addon", action="store_true", default=None, help="yes: put NavHud into the game's folder or update it")
    ap.add_argument("--no-addon", dest="addon", action="store_false", help="no to the same")
    ap.add_argument("--window", action="store_true", help="yes: give the game's window the size that the program reads")
    ap.add_argument("--character", action="store_true", help="yes: use the character that is logged in now from now on")
    ap.add_argument("--json", action="store_true", help="one JSON object at the end, for programs and agents")
    ap.add_argument("--before-menu", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    a.only = [n for n in ",".join(a.only).split(",") if n]
    if set(a.only) - set(STEPS):
        ap.error("--only knows these steps: " + " ".join(STEPS))
    if a.only and a.game and "game" not in a.only:
        a.only.append("game")
    for f in (sys.stdout, sys.stderr):
        if hasattr(f, "reconfigure") and not f.isatty():
            f.reconfigure(encoding="utf-8")
    s = Setup(a)
    try:
        if a.before_menu:
            return s.before_menu()
        s.tell(s.say("setup_head"), 0)
        code = s.run()
        if not argv:
            s.answer(s.say("press_enter"))
        return code
    except KeyboardInterrupt:
        s.tell("\n" + s.say("stopped"), 0)
        return 1


if __name__ == "__main__":
    sys.exit(main())
