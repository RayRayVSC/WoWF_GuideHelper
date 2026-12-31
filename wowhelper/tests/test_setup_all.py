"""setup.bat, setup_all.py and prepare_plans.py on a small project folder of their own: no network, no game, no executor.
What would reach one of them is replaced here (World), or is a window or a git folder of this test's own."""
import ctypes
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import types
import venv

import pytest

import build_nav
import check_env
import navhome
import prepare_plans
import setup_all
from test_check_env import Project

WOWHELPER = Path(check_env.__file__).resolve().parent
ROOT = WOWHELPER.parent
NOBODY = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON") and k != "WOW_DIR"}
HUD = "hud result=ok ok=1 map=1453 pos=66.3500,76.9600 hash=%s target=0\n"


class World:
    """What the steps would do to this computer: it is written down, and the answers are the ones that a test puts here."""

    def __init__(self, project, monkeypatch, capsys):
        self.p, self.patch, self.capsys = project, monkeypatch, capsys
        self.children, self.built, self.answers, self.asked = [], [], None, []
        self.codes, self.lines = {}, {}         # by a word of the command line: exit code, what is printed
        self.windows, self.hud, self.games = [], "", []
        self.fits = False
        for name, new in (("child", self.child), ("installed_games", lambda: self.games), ("read_hud", lambda: self.hud),
                          ("is_screen", lambda f: self.answers is not None)):
            monkeypatch.setattr(setup_all, name, new)
        monkeypatch.setattr(venv, "create", self.own_python)
        monkeypatch.setattr(build_nav, "main", self.build)
        monkeypatch.setattr(check_env, "game_windows", lambda: self.windows)
        monkeypatch.setattr("builtins.input", self.input)

    def input(self):
        self.asked.append(1)
        assert self.answers, "a question that nobody answers"
        return self.answers.pop(0)

    def child(self, cmd, each=None):
        self.children.append([str(c) for c in cmd])
        line = " ".join(self.children[-1])
        word = next((w for w in self.codes if w in line), "")
        for ln in self.lines.get(word, []) if each else []:
            each(ln)
        if "pip install" in line and not self.codes.get(word):
            self.p.requirements()
        return self.codes.get(word, 0), (self.lines.get(word) or [""])[-1]

    def build(self, argv):
        self.built.append(argv)
        if argv == ["--check"]:
            return 0 if self.fits else 1
        for name in ("nav_own.exe", "nav_rec.exe"):
            self.p.big("wowhelper/" + name, 200000)
        self.fits = True
        return 0

    def own_python(self, folder, version="3.10.11", **more):
        folder = Path(folder)
        (folder / "Lib/site-packages").mkdir(parents=True, exist_ok=True)
        (folder / "Scripts").mkdir(exist_ok=True)
        (folder / "Scripts/python.exe").write_bytes(b"")
        (folder / "pyvenv.cfg").write_text("home = %s\nversion = %s\n" % (Path(sys.executable).parent, version), "ascii")

    def go(self, *args, answers=None):
        """(exit code, {step: its line of the answer}, the whole answer, everything that was printed) of one call."""
        self.answers, self.asked = answers, []
        code = setup_all.main(list(args) + ([] if answers is not None else ["--json"]))
        out, err = self.capsys.readouterr()
        got = json.loads(out) if answers is None else {"steps": []}
        assert answers is None or not self.answers, "not everything was asked"
        assert not [t for t in ("4711", "Somebody", "A Realm", "1#1") if t in out + err], "a private name"
        return code, {q["name"]: q for q in got["steps"]}, got, out + err

    def files(self):
        return {q: (q.stat().st_size, q.stat().st_mtime_ns) for q in self.p.root.parent.rglob("*") if q.is_file()}


class Copy(Project):
    def __init__(self, folder):
        super().__init__(folder)
        shutil.copyfile(WOWHELPER / "data/setup.tsv", self.wh / "data/setup.tsv")
        (self.root / "requirements.txt").write_text("no-such-package-at-all==1.0\n", "ascii")
        (self.game / "Wow.exe").parent.mkdir(parents=True)
        (self.game / "Wow.exe").write_bytes(b"")
        self.settings = self.wh / "data/nav/config.json"

    def requirements(self):
        """pip has been there."""
        info = self.root / ".venv/Lib/site-packages/no_such_package_at_all-1.0.dist-info"
        info.mkdir(parents=True)
        (info / "METADATA").write_text("Metadata-Version: 2.1\nName: no-such-package-at-all\nVersion: 1.0\n", "ascii")


@pytest.fixture
def w(tmp_path, monkeypatch, capsys):
    p = Copy(tmp_path)
    monkeypatch.setattr(check_env, "HERE", str(p.wh))
    monkeypatch.setattr(check_env, "ROOT", str(p.root))
    monkeypatch.setattr(navhome, "running_client", lambda: "")
    monkeypatch.delenv("WOW_DIR", raising=False)
    try:
        import navexe_compat
        monkeypatch.setattr(navexe_compat, "release_error", lambda *a, **k: None, raising=False)
    except ImportError:
        pass
    return World(p, monkeypatch, capsys)


def word(key):
    return dict(check_env.words(), **check_env.words("setup.tsv"))[key][0]


# ---------------------------------------------------------------- the whole
def test_a_fresh_download_without_a_game_and_without_anybody_to_answer(w):
    w.codes = {"--check": 1, "pip install": 0}
    w.lines["pip install"] = ["Collecting numpy==1", "Installing collected packages: numpy"]
    code, by, got, text = w.go()
    assert code == 1 and got["ready"] == {"dry": True, "walk": False} and w.asked == []
    assert {n: q["state"] for n, q in by.items()} == {
        "python": "there", "game": "missing", "addon": "missing", "window": "missing", "executor": "done",
        "character": "missing", "packages": "done", "map3d": "missing", "prepare": "missing", "private": "skipped",
        "settings": "missing", "check": "missing"}
    assert list(by) == list(setup_all.STEPS) and by["game"]["argument"] == "--game DIR"
    assert [q["id"] for q in got["next"] if q["id"] not in ("bash", "compiler")] == [
        "map_data", "game_dir", "planner", "prepare", "game", "window", "character"]
    assert all(q["text"] and q["name"] for q in got["next"]) and "numpy==1" in text
    assert w.built == [["--check"], []] and (w.p.root / ".venv/pyvenv.cfg").is_file()
    code, by, _, _ = w.go()                                     # the second time
    assert code == 1 and by["executor"]["state"] == by["packages"]["state"] == "there" and len(w.built) == 3


def test_when_all_is_there_nothing_is_done_and_nothing_changes(w, monkeypatch):
    w.p.complete()
    w.p.config("navchar:4711", game_dir=str(w.p.game.parent))
    w.own_python(w.p.root / ".venv")
    w.p.requirements()
    (w.p.root / ".venv/Lib/site-packages/pip").mkdir()
    w.fits, w.windows, w.hud = True, [(1, check_env.WINDOW)], HUD % 4711
    before = w.files()
    for path in (check_env.BASH, check_env.CSC):
        if not os.path.isfile(path):
            pytest.skip("no Git Bash or no compiler here")
    code, by, got, _ = w.go()
    assert code == 0 and got["ready"]["walk"] and got["next"] == [], got
    assert {q["state"] for n, q in by.items() if n != "private"} == {"there"} and by["check"]["text"] == word("end_go")
    assert w.files() == before and w.built == [["--check"]]
    assert all("--check" in c or "-c" in c for c in w.children)


def test_the_run_on_a_screen_asks_and_waits_at_the_end(w):
    w.p.config("navchar:12", game_dir=str(w.p.game.parent))
    w.windows, w.hud = [(1, (800, 600))], HUD % 4711
    w.fits = True
    w.p.big("wowhelper/nav_rec.exe", 200000)
    code, _, _, text = w.go(answers=["n", "n", "", ""])         # NavHud, window, another character, close the window
    assert code == 1 and len(w.asked) == 4
    for key in ("addon_no", "char_kept", "list_head", "next_head", "end_again", "press_enter"):
        assert word(key) in text
    assert not (w.p.game / "Interface").exists() and navhome.char_number(str(w.p.wh)) == "12"


@pytest.mark.parametrize("name", ["windows", "python", "folder"])
def test_without_the_right_python_or_folder_nothing_else_is_tried(w, monkeypatch, name):
    look = check_env.look
    monkeypatch.setattr(check_env, "look", lambda *a: [(n, v, ok and n != name, f) for n, v, ok, f in look(*a)])
    code, by, got, _ = w.go()
    assert code == 1 and list(by) == ["python", "check"] and by["python"]["state"] == "missing"
    assert w.children == [] and w.built == [] and name in [q["id"] for q in got["next"]]


def test_only_some_steps_and_wrong_calls(w):
    code, by, got, _ = w.go("--only", "executor,python")
    assert code == 0 and list(by) == got["asked"] == ["python", "executor"] and not got["ready"]["walk"]
    assert list(w.go("--only", "window", "--only", "python")[1]) == ["python", "window"]
    code, by, _, _ = w.go("--only", "settings", "--game", str(w.p.game.parent))
    assert code == 1 and list(by) == ["game", "settings"] and by["game"]["state"] == "done"
    for args in (["--only", "fly"], ["--what"], ["--addon=1"]):
        with pytest.raises(SystemExit) as e:
            setup_all.main(args)
        assert e.value.code == 2


def throws(error):
    def call(*args, **more):
        raise error
    return call


def test_ctrl_c_and_a_broken_disk_are_one_sentence(w, monkeypatch):
    monkeypatch.setattr(setup_all, "compile_executor", throws(OSError("disk is full")))
    code, by, _, _ = w.go("--only", "executor,settings")
    assert code == 1 and by["executor"] == dict(name="executor", state="failed", text="disk is full", argument="")
    assert "settings" in by                                     # the others go on
    monkeypatch.setattr(setup_all, "compile_executor", throws(KeyboardInterrupt()))
    assert setup_all.main(["--only", "executor"]) == 1 and word("stopped") in w.capsys.readouterr().out


# ---------------------------------------------------------------- the game's folder and the settings file
def test_the_games_folder(w):
    folder, there = str(w.p.game.parent), str(w.p.game.parent).replace("\\", "/")

    def said():
        return navhome.settings(str(w.p.wh)).get("game_dir")
    code, by, _, _ = w.go("--only", "game", "--game", folder + "x")
    assert code == 1 and by["game"]["state"] == "missing" and folder + "x" in by["game"]["text"] and said() is None
    (w.p.game.parent / "_retail_").mkdir()
    for given in (folder, folder + '"', str(w.p.game), str(w.p.game.parent / "_retail_")):
        w.p.config("navchar:4711")
        code, by, _, _ = w.go("--only", "game", "--game", given)
        assert code == 0 and by["game"]["state"] == "done" and said() == there
    code, by, _, _ = w.go("--only", "game")
    assert code == 0 and by["game"]["state"] == "there" and by["game"]["text"] == there
    for place in ("the variable", "the running game"):          # the folder in the settings has gone
        w.p.config(game_dir="C:/nowhere")
        if place == "the variable":
            w.patch.setenv("WOW_DIR", folder)
        else:
            w.patch.delenv("WOW_DIR")
            w.patch.setattr(navhome, "running_client", lambda: str(w.p.game))
        assert w.go("--only", "game")[1]["game"]["state"] == "done" and said() == there


def test_one_game_is_taken_and_several_are_a_question(w):
    other = w.p.game.parent.parent / "other/_forever_"
    other.mkdir(parents=True)
    (other / "Wow.exe").write_bytes(b"")
    two, folders = [str(w.p.game), str(other)], [str(q.parent).replace("\\", "/") for q in (w.p.game, other)]

    def said():
        return navhome.settings(str(w.p.wh)).get("game_dir")
    w.games = two[:1]
    assert w.go("--only", "game")[0] == 0 and said() == folders[0]
    w.games = two
    w.p.config()
    code, by, _, _ = w.go("--only", "game")
    assert code == 1 and by["game"]["state"] == "needs_yes" and all(q in by["game"]["text"] for q in two) and said() is None
    assert w.go("--only", "game", answers=[""])[0] == 1 and said() is None
    assert w.go("--only", "game", answers=["7", "nowhere", "2"])[0] == 0 and said() == folders[1]
    w.p.config()
    assert w.go("--only", "game", answers=[folders[0]])[0] == 0 and said() == folders[0]
    w.games = []
    w.p.config()
    assert w.go("--only", "game")[1]["game"]["text"] == word("game_none")
    assert w.go("--only", "game", answers=['"%s"' % two[1]])[0] == 0 and said() == folders[1]


def test_where_a_game_can_be(tmp_path, monkeypatch):
    game = tmp_path / "somewhere" / "World of Warcraft"
    (game / "_forever_").mkdir(parents=True)
    (game / "_forever_/Wow.exe").write_bytes(b"")
    agent = tmp_path / "data/Battle.net/Agent"
    agent.mkdir(parents=True)
    paths = [str(tmp_path / "another game").replace("\\", "/").encode(), str(game).replace("\\", "/").encode()]
    (agent / "product.db").write_bytes(b"\n\x04wowf\x12" + b"\x1a".join(bytes([len(p)]) + p for p in paths) + b"\x1a\x02tw")
    monkeypatch.setenv("ProgramData", str(tmp_path / "data"))
    monkeypatch.setattr(setup_all, "registry_folders", lambda: [str(game) + "\\", str(game / "_retail_")])
    monkeypatch.setattr(setup_all, "usual_folders", lambda: [str(game), str(tmp_path)])
    assert setup_all.launcher_folders() == [p.decode() for p in paths]
    assert [os.path.normcase(q) for q in setup_all.installed_games()] == [os.path.normcase(str(game / "_forever_"))]
    monkeypatch.setenv("ProgramData", str(tmp_path / "nothing"))
    assert setup_all.launcher_folders() == []


@pytest.mark.skipif(os.name != "nt", reason="asks Windows")
def test_windows_is_asked_for_programs_and_drives():
    assert all(isinstance(q, str) for q in setup_all.registry_folders())
    folders = setup_all.usual_folders()
    assert folders and all(re.match(r"[A-Z]:\\.*World of Warcraft\Z", q) for q in folders)


TEXTS = ['{\n  "exe": "a.exe",\n  "maps": {"1453": {"game_dir_x": 1.50}},\n  "prefix_steps": [\n    "anychar",\n'
         '    "navchar:%s",\n    "navset:turnrate:0.18"\n  ],\n  "last": 10.0\n}\n',
         '{"exe":"a.exe","prefix_steps":["anychar","navchar:%s"],"x":[1,2]}',
         '\ufeff{ "game_dir" : null , "prefix_steps" : [ "anychar" , "navchar:%s" ] }',
         '{\r\n\t"prefix_steps": ["navchar:%s"],\r\n\t"game_dir": "D:\\\\a \\"b\\"\\\\\\u4e2d"\r\n}']


@pytest.mark.parametrize("text", TEXTS)
def test_the_settings_file_keeps_everything_else(w, text):
    def rest(raw):
        raw = re.sub(r'"game_dir"\s*:\s*(?:null|"(?:[^"\\]|\\.)*")\s*,?\s*', "", raw)
        return raw.replace("PLAYER_HASH_HERE", "77")
    before = text % "PLAYER_HASH_HERE"
    w.p.settings.write_bytes(before.encode("utf-8"))
    setup_all.write_game_dir("E:/\u904a\u6232/World of Warcraft")
    setup_all.write_character("77")
    after = w.p.settings.read_bytes().decode("utf-8")
    cfg, old = navhome.settings(str(w.p.wh)), json.loads(before.lstrip("\ufeff"))
    assert cfg.pop("game_dir") == "E:/\u904a\u6232/World of Warcraft" and navhome.char_number(str(w.p.wh)) == "77"
    old.pop("game_dir", None)
    assert cfg == json.loads(json.dumps(old).replace("PLAYER_HASH_HERE", "77")) and rest(after) == rest(before)
    assert after.count("\r\n") == before.count("\r\n") + ('"game_dir"' not in before) * before.count("{\r\n")
    setup_all.write_game_dir("E:/other")
    assert w.p.settings.read_bytes().decode("utf-8") == after.replace(
        json.dumps("E:/\u904a\u6232/World of Warcraft"), '"E:/other"')
    assert not list(w.p.settings.parent.glob("*.new"))


def test_a_character_in_settings_without_one_comes_behind_the_first_step(w):
    w.p.config("navset:turnrate:0.18")
    setup_all.write_character("77")
    assert navhome.settings(str(w.p.wh))["prefix_steps"] == ["anychar", "navchar:77", "navset:turnrate:0.18"]


@pytest.mark.parametrize("text", ['{"prefix_steps": ["navchar:1", "navchar:2"]}', '{"prefix_steps": []}',
                                  '{"a": "navchar:1"}', "{", ""])
def test_settings_of_another_kind_stay_as_they_are(w, text):
    w.p.settings.write_text(text, "ascii")
    w.p.big("wowhelper/nav_rec.exe", 200000)
    w.windows, w.hud = [(1, (800, 600))], HUD % 4711
    code, by, _, _ = w.go("--only", "character")
    assert code == 1 and by["character"]["state"] == "failed" and w.p.settings.read_text("ascii") == text


# ---------------------------------------------------------------- packages, executor, map, caches
def test_packages_come_into_the_projects_own_python(w):
    w.codes["pip install"] = 0
    w.lines["pip install"] = ["Collecting numpy==2.2.6", "Installing collected packages: numpy", "Successfully installed"]
    code, by, _, text = w.go("--only", "packages")
    own = str(w.p.root / ".venv/Scripts/python.exe")
    assert code == 0 and by["packages"]["state"] == "done" and word("pip_get").replace("%s", "numpy==2.2.6") in text
    assert [c[0] for c in w.children] == [own] * 3 and w.children[0][2] == "ensurepip"
    assert w.children[1][-2:] == ["-r", str(w.p.root / "requirements.txt")] and w.children[2][-1] == setup_all.MODULES
    (w.p.root / ".venv/Lib/site-packages/pip").mkdir()
    w.children.clear()
    code, by, _, _ = w.go("--only", "packages")
    assert code == 0 and by["packages"]["state"] == "there" and len(w.children) == 1


@pytest.mark.parametrize("line,key", [("WARNING: Retrying: NewConnectionError(...)", "pip_no_net"),
                                      ("ERROR: No matching distribution found (from versions: none)", "pip_no_net"),
                                      ("ERROR: [Errno 28] No space left on device", "pip_failed")])
def test_packages_that_do_not_come(w, line, key):
    w.codes["pip install"], w.lines["pip install"] = 1, [line]
    code, by, _, _ = w.go("--only", "packages")
    assert code == 1 and by["packages"]["state"] == "failed" and by["packages"]["text"] == word(key).replace("%s", line)


def test_packages_that_cannot_be_loaded_and_a_python_of_another_version(w):
    w.codes[setup_all.MODULES], w.lines[setup_all.MODULES] = 1, ["ImportError: DLL load failed"]
    code, by, _, _ = w.go("--only", "packages")
    assert code == 1 and "DLL load failed" in by["packages"]["text"] and "VCRedist" in by["packages"]["text"]
    w.children.clear()
    w.own_python(w.p.root / ".venv", "3.12.4")
    code, by, _, _ = w.go("--only", "packages")
    assert code == 1 and by["packages"]["text"] == word("venv_other").replace("%s", "3.12.4") and w.children == []
    assert w.go("--only", "python")[1]["python"]["state"] == "missing"


def test_the_executor_is_compiled_when_it_does_not_fit(w, monkeypatch):
    assert w.go("--only", "executor")[1]["executor"]["state"] == "done" and w.built == [["--check"], []]
    assert w.go("--only", "executor")[1]["executor"]["state"] == "there" and w.built[2:] == [["--check"]]

    def refuses(argv):
        print("one\nthe reason")
        return 1

    for build, there, state, text in ((refuses, False, "failed", "the reason"), (refuses, True, "failed", "the reason"),
                                      (lambda argv: len(argv), False, "failed", "what is wrong\nthe way out"),
                                      (lambda argv: len(argv), True, "done", "nav_own.exe")):
        monkeypatch.setattr(build_nav, "main", build)
        item = dict(ok=there, found="what is wrong", fix="the way out")
        monkeypatch.setattr(setup_all.Setup, "item", lambda s, name: item)
        code, by, _, _ = w.go("--only", "executor")
        assert (code, by["executor"]["state"], by["executor"]["text"]) == (int(state == "failed"), state, text)


def test_the_map_and_the_caches(w):
    def states(codes):
        w.codes, w.children = codes, []
        return [q["state"] for q in w.go("--only", "map3d,prepare")[1].values()]
    text = {n: q["text"] for n, q in w.go("--only", "map3d,prepare")[1].items()}
    assert text == {"map3d": "", "prepare": ""}                                 # --check says that all is there
    w.codes = {"--check": 1}
    by = w.go("--only", "map3d,prepare")[1]
    assert by["map3d"]["text"] == word("needs_game") and by["prepare"]["text"] == word("needs_map3d")
    w.p.config("navchar:4711", game_dir=str(w.p.game.parent))
    assert w.go("--only", "map3d")[1]["map3d"]["text"].startswith(str(w.p.game.parent))      # no game files there
    (w.p.game.parent / ".build.info").write_text("x")
    assert w.go("--only", "map3d")[1]["map3d"]["text"] == word("needs_packages")
    w.own_python(w.p.root / ".venv")
    w.p.requirements()
    for name in check_env.MAP3D:
        w.p.big("wowhelper_dev/mesh3d/" + name, 1)
    assert states({"--check": 1}) == ["done", "done"] and len(w.children) == 4
    assert states({"--check": 1, "build_mesh3d.py": 1}) == ["failed", "done"]
    w.codes, w.lines = {"--check": 1, "prepare_plans.py": 1}, {"prepare_plans.py": ["one", "what went wrong"]}
    code, by, _, text = w.go("--only", "prepare")
    assert code == 1 and by["prepare"]["text"] == "what went wrong" and "    one\n" in text


# ---------------------------------------------------------------- what is in the game
def test_the_addon(w):
    w.p.config(game_dir=str(w.p.game.parent))
    target, source = w.p.game / "Interface/AddOns/NavHud", w.p.wh / "addon/NavHud"
    mine = w.p.game / "Interface/AddOns/Mine/Mine.lua"
    mine.parent.mkdir(parents=True)
    mine.write_text("-- mine")
    code, by, got, _ = w.go("--only", "addon,check")
    assert code == 1 and by["addon"]["state"] == "needs_yes" and by["addon"]["argument"] == "--addon" and not target.exists()
    assert "--addon" in [q for q in got["next"] if q["id"] == "addon"][0]["text"]
    assert w.go("--only", "addon", "--no-addon")[1]["addon"]["state"] == "skipped" and not target.exists()
    assert w.go("--only", "addon", answers=["n"])[0] == 0 and not target.exists()
    w.windows = [(1, check_env.WINDOW)]
    code, by, got, _ = w.go("--only", "addon,check", "--addon")
    assert by["addon"]["state"] == "done" and check_env.addon_state(str(w.p.game)) == "same"
    assert [q["id"] for q in got["next"] if q["id"] in ("restart", "game_settings")] == ["restart", "game_settings"]
    assert w.go("--only", "addon")[1]["addon"]["state"] == "there"
    (target / "NavHud.lua").write_text("-- an old one")
    (target / "notes.txt").write_text("the user's own")
    assert w.go("--only", "addon")[1]["addon"]["state"] == "needs_yes"
    code, _, got, _ = w.go("--only", "addon,check", "--addon")
    assert (target / "NavHud.lua").read_bytes() == (source / "NavHud.lua").read_bytes()
    assert (target / "notes.txt").read_text() == "the user's own" and mine.read_text() == "-- mine"
    assert "restart" not in [q["id"] for q in got["next"]]                      # /reload is enough
    shutil.rmtree(target)
    assert w.go("--only", "addon", answers=[""])[0] == 0 and check_env.addon_state(str(w.p.game)) == "same"


def test_an_addon_folder_that_cannot_be_written(w, monkeypatch):
    w.p.config(game_dir=str(w.p.game.parent))
    monkeypatch.setattr(shutil, "copytree", throws(PermissionError(13, "no")))
    code, by, _, _ = w.go("--only", "addon", "--addon")
    assert code == 1 and by["addon"]["state"] == "failed" and "NavHud" in by["addon"]["text"]


ACCOUNT, PLAYER = "WTF/Account/1#1/", "WTF/Account/1#1/A Realm/Somebody/"


@pytest.mark.parametrize("files,wrong", [
    ({}, []),
    ({ACCOUNT + "bindings-cache.wtf": ""}, ["key_F"]),
    ({ACCOUNT + "bindings-cache.wtf": "bind F MACRO Somebody\r\nbind W NONE\r\nbind NUMPADDIVIDE TOGGLERUN\r\n"},
     ["key_F", "key_W"]),
    ({PLAYER + "bindings-cache.wtf": "bind F TOGGLEBAG\r\n"}, ["key_F"]),                       # the character's file wins
    ({PLAYER + "bindings-cache.wtf": "bind F INTERACTTARGET\r\n",
      ACCOUNT + "bindings-cache.wtf": "bind LEFT STRAFELEFT\r\n"}, []),
    ({PLAYER + "bindings-cache.wtf": "bind F INTERACTTARGET\nbind LEFT STRAFELEFT\nbind NUMPADDIVIDE NONE\nbind SPACE X\n"},
     ["key_NUMPADDIVIDE", "key_SPACE", "key_LEFT"]),
    ({ACCOUNT + "config-cache.wtf": 'SET softTargetInteract "1"\r\n'}, ["set_interact"]),
    ({PLAYER + "config-cache.wtf": 'SET SoftTargetInteract "1"\r\n'}, ["set_interact"]),
    ({"WTF/Config.wtf": 'SET textLocale "enUS"\nSET GxMaximize "1"\n'}, ["set_windowed", "set_language"]),
    ({"WTF/Config.wtf": ""}, ["set_windowed", "set_language"])])
def test_the_games_settings(w, files, wrong):
    w.p.config(game_dir=str(w.p.game.parent))
    w.p.played(**files)
    assert [name for name, right, _ in check_env.game_settings(str(w.p.game)) if not right] == wrong
    code, by, got, text = w.go("--only", "settings")
    assert code == bool(wrong) and by["settings"]["state"] == ("missing" if wrong else "there")
    for name, (title, way) in check_env.words().items():
        if name.startswith(("key_", "set_")):
            assert (title in by["settings"]["text"]) == (name in wrong), name
            assert name not in wrong or way in by["settings"]["text"]
    if "key_F" in wrong:
        assert '/run SetBinding("F","INTERACTTARGET") SaveBindings(GetCurrentBindingSet())' in by["settings"]["text"]
    items = {q["id"]: q["ok"] for q in got["items"]}
    assert items["game_settings"] == (not set(wrong) - {"set_language"})
    assert items["locale"] == ("set_language" not in wrong)


def test_the_settings_of_the_account_that_was_used_last(w):
    w.p.config(game_dir=str(w.p.game.parent))
    code, by, got, _ = w.go("--only", "settings")
    assert code == 1 and by["settings"]["text"] == word("settings_none")
    assert not {q["id"]: q for q in got["items"]}["locale"]["ok"]
    w.p.played()
    old = w.p.game / "WTF/Account/2#1/R/T/bindings-cache.wtf"
    old.parent.mkdir(parents=True)
    old.write_text("bind F TOGGLEBAG\n")
    os.utime(old, (1000, 1000))
    assert w.go("--only", "settings")[0] == 0
    os.utime(old, (4000000000, 4000000000))
    assert w.go("--only", "settings")[0] == 1


# ---------------------------------------------------------------- the running game
def test_the_window_step(w, monkeypatch):
    fitted = []

    def fit(hwnd, want):
        fitted.append((hwnd, want))
        return "window_done", "%d x %d" % want
    monkeypatch.setattr(setup_all, "fit_window", fit)
    assert w.go("--only", "window")[1]["window"]["text"] == word("window_no_game")
    w.windows = [(3, (100, 50)), (7, (1920, 1080))]
    code, by, _, _ = w.go("--only", "window")
    assert code == 1 and by["window"]["state"] == "needs_yes" and by["window"]["argument"] == "--window" and fitted == []
    assert "1920 x 1080" in by["window"]["text"] and "2370 x 1333" in by["window"]["text"]
    assert w.go("--only", "window", answers=["n"])[0] == 0 and fitted == []
    assert w.go("--only", "window", answers=[""])[0] == 0 and fitted == [(7, (2370, 1333))]
    assert w.go("--only", "window", "--window")[1]["window"]["state"] == "done" and len(fitted) == 2
    monkeypatch.setattr(setup_all, "fit_window", lambda h, want: ("window_screen", "1920 x 1080", "2370 x 1333"))
    code, by, _, _ = w.go("--only", "window", "--window")
    assert code == 1 and by["window"]["state"] == "missing" and by["window"]["text"].count("x 1") == 2
    w.windows = [(7, check_env.WINDOW)]
    assert w.go("--only", "window")[1]["window"]["state"] == "there"


@pytest.fixture
def window():
    """Makes windows that nobody sees."""
    if os.name != "nt":
        pytest.skip("windows of Windows")
    user, made = ctypes.WinDLL("user32"), []
    user.CreateWindowExW.restype = user.DefWindowProcW.restype = ctypes.c_void_p
    user.CreateWindowExW.argtypes = [ctypes.c_ulong, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong] + (
        [ctypes.c_int] * 4 + [ctypes.c_void_p] * 4)
    user.DestroyWindow.argtypes = (ctypes.c_void_p,)
    if user.GetSystemMetrics(0) < 800 or user.GetSystemMetrics(1) < 600:
        pytest.skip("no screen here")

    def make(style, *place):
        made.append(user.CreateWindowExW(0, "STATIC", "test_setup_all", style, *place, None, None, None, None))
        if not made[-1]:
            pytest.skip("no desktop here")
        return made[-1]
    yield make
    for hwnd in made:
        user.DestroyWindow(hwnd)


def test_a_window_gets_the_size_inside_and_stays_on_the_screen(window):
    from ctypes import wintypes
    user = ctypes.WinDLL("user32")
    user.GetClientRect.argtypes = user.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    r = wintypes.RECT()
    framed = window(0x00CF0000, 60, 60, 400, 300)                               # WS_OVERLAPPEDWINDOW, not visible
    for want in ((640, 360), (501, 333)):
        assert setup_all.fit_window(framed, want) == ("window_done", "%d x %d" % want)
        user.GetClientRect(framed, ctypes.byref(r))
        assert (r.right, r.bottom) == want
    said = setup_all.fit_window(framed, (99999, 300))
    assert said[0] == "window_screen" and said[2] == "99999 x 300"
    user.GetClientRect(framed, ctypes.byref(r))
    assert (r.right, r.bottom) == (501, 333)
    bare = window(0x80000000, 0, 0, 640, 480)                                   # without a title bar
    assert setup_all.fit_window(bare, (500, 400)) == ("window_full",)
    wide, high = user.GetSystemMetrics(0), user.GetSystemMetrics(1)
    edge = window(0x00CF0000, wide - 50, high - 50, 400, 300)
    assert setup_all.fit_window(edge, (400, 300))[0] == "window_done"
    user.GetWindowRect(edge, ctypes.byref(r))
    assert r.right <= max(wide, r.right - r.left) and r.left < wide - 50 and r.top < high - 50


def test_the_character(w):
    def number():
        try:
            return navhome.char_number(str(w.p.wh))
        except navhome.NotSet:
            return None
    assert w.go("--only", "character")[1]["character"]["text"] == word("needs_executor")
    w.p.big("wowhelper/nav_rec.exe", 200000)
    assert w.go("--only", "character")[1]["character"]["text"] == word("char_no_game")
    w.windows, w.hud = [(1, (800, 600))], "hud result=fail ok=0 reason=nomarker calib=x\n"
    code, by, _, _ = w.go("--only", "character")
    assert code == 1 and by["character"]["text"] == word("char_unread").replace("%s", "nomarker") and number() is None
    w.hud = "some other line hash=99\n" + HUD % 4711
    code, by, _, _ = w.go("--only", "character")
    assert code == 0 and by["character"]["state"] == "done" and number() == "4711"
    assert w.go("--only", "character")[1]["character"]["state"] == "there"
    w.p.config("navchar:12")
    code, by, _, _ = w.go("--only", "character")
    assert code == 1 and by["character"]["state"] == "needs_yes" and by["character"]["argument"] == "--character"
    assert w.go("--only", "character", answers=[""])[0] == 0 and number() == "12"          # Enter keeps the one that is set
    assert w.go("--only", "character", answers=["y"])[0] == 0 and number() == "4711"
    w.p.config("navchar:12")
    assert w.go("--only", "character", "--character")[0] == 0 and number() == "4711"


def test_git_leaves_out_the_users_own_walks(w):
    if not shutil.which("git"):
        pytest.skip("no git here")
    assert w.go("--only", "private")[1]["private"]["state"] == "skipped"

    def git(*args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@invalid", "-C", str(w.p.root)] + list(args),
                              check=True, capture_output=True, text=True).stdout
    git("init", "-q")
    git("add", "wowhelper")
    git("commit", "-q", "-m", "x")
    code, by, _, _ = w.go("--only", "private")
    assert code == 0 and by["private"]["state"] == "done" and " 1 " in by["private"]["text"]
    w.p.config("navchar:4711")
    (w.p.wh / "data/nav/drive.log").write_text("a walk")
    (w.p.wh / "data/mesh3d").mkdir()
    (w.p.wh / "data/mesh3d/learned_blocks.tsv").write_text("a wall that was met")
    (w.p.wh / "new.py").write_text("work on the project")
    assert "new.py" in git("status", "--short") and not re.search("nav/|mesh3d", git("status", "--short", "-uall"))
    assert w.go("--only", "private")[1]["private"]["state"] == "there"
    inside = w.p.root / "wowhelper"                                             # the project as a part of another git folder
    w.patch.setattr(check_env, "ROOT", str(inside))
    assert w.go("--only", "private")[1]["private"]["state"] == "skipped"


# ---------------------------------------------------------------- the way into the menu
def test_before_the_menu(w, monkeypatch):
    started = []

    def run(cmd, **more):
        started.append(cmd)
        return types.SimpleNamespace(returncode=1)
    monkeypatch.setattr(setup_all.subprocess, "run", run)

    def go(*answers):
        w.answers, w.asked = list(answers) or None, []
        code = setup_all.main(["--before-menu"])
        return code, w.capsys.readouterr().out
    code, text = go()
    assert code == 1 and len(text.splitlines()) == 2 and "--only packages,executor,character" in text and started == []
    assert all(word(n) in text for n in ("packages", "executor", "character"))
    code, text = go("n")
    assert code == 1 and started == [] and "--only packages,executor,character" in text
    w.own_python(w.p.root / ".venv")
    w.p.requirements()
    w.fits = True
    code, text = go("", "")                     # yes, and Enter to go on to the menu after what could not be done
    assert started == [[str(w.p.root / "setup.bat"), "--only", "character"]] and len(w.asked) == 2
    assert word("character") in text and word("packages") not in text
    w.p.config("navchar:4711")
    assert go() == (0, "")


@pytest.mark.parametrize("fault", [None, "no_executor", "no_recorder", "short", "same_name", "bad_record", "changed"])
def test_menu_with_an_executor_from_before_build_records(w, fault):
    w.own_python(w.p.root / ".venv")
    w.p.requirements()
    w.p.config("navchar:4711", exe="nav_rec.exe" if fault == "same_name" else "nav_own.exe")
    if fault != "no_executor":
        w.p.big("wowhelper/nav_own.exe", 1 if fault == "short" else 200000)
    if fault != "no_recorder":
        w.p.big("wowhelper/nav_rec.exe", 200000)
    if fault in ("bad_record", "changed"):
        (w.p.wh / build_nav.RECORD).write_text("{" if fault == "bad_record" else '{"nav_own.exe":"old"}', "ascii")
    before = w.files()
    code = setup_all.main(["--before-menu"])
    text = w.capsys.readouterr().out
    if fault is None:
        assert (code, text) == (0, "")
    else:
        assert code == 1 and "--only executor" in text
    assert w.files() == before and not w.asked and not w.children
    assert all(args == ["--check"] for args in w.built)


def test_the_start_files_use_the_projects_own_python(tmp_path):
    if os.name != "nt":
        pytest.skip("batch files")
    wh = tmp_path / "p/wowhelper"
    wh.mkdir(parents=True)
    show = "import os,sys\nprint(%r, os.path.normcase(sys.prefix), sys.argv[1:], flush=True)\n"
    for name in ("setup_all.py", "navmenu.py", "navmenu_report.py"):
        (wh / name).write_text(show % name + ("sys.exit(75)\n" if name == "navmenu_report.py" else ""), "ascii")
    for name in ("navmenu.bat", "navmenu_dry.bat"):
        shutil.copyfile(WOWHELPER / name, wh / name)
    own = tmp_path / "p/.venv"

    shim = tmp_path / "shims"                               # a python that is a batch file itself
    shim.mkdir()
    (shim / "python.bat").write_text('@"%s" %%*\n' % sys.executable, "mbcs")

    def run(name, first=os.path.dirname(sys.executable)):
        env = dict(NOBODY, PATH=str(first) + os.pathsep + NOBODY["PATH"])
        return subprocess.run([str(wh / name), "--x", "a b"], env=env, stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=60).stdout.decode("mbcs").splitlines()
    for make, prefix in ((False, sys.prefix), (True, own)):
        if make:
            venv.create(own)
        prefix = os.path.normcase(str(prefix))
        assert run("navmenu.bat") == ["setup_all.py %s ['--before-menu']" % prefix,         # and no pause after code 75
                                      "navmenu_report.py %s ['--live', '--x', 'a b']" % prefix]
        assert run("navmenu.bat", shim) == run("navmenu.bat")
        assert run("navmenu_dry.bat") == ["navmenu.py %s ['--x', 'a b']" % prefix]


def test_setup_bat_finds_python_or_tells_how_to_get_it(tmp_path):
    if os.name != "nt":
        pytest.skip("batch files")

    def run(*args, **more):
        r = subprocess.run([str(ROOT / "setup.bat")] + list(args), env=dict(NOBODY, **more), stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=60)
        return r.returncode, r.stdout.decode("utf-8", "replace")
    none = dict(PATH=os.path.join(os.environ["SystemRoot"], "System32"), LOCALAPPDATA="C:\\nowhere",
                ProgramFiles="C:\\nowhere")
    here = os.path.dirname(sys.executable) + os.pathsep + NOBODY["PATH"]
    code, text = run("--only", "python", PATH=here)
    assert code == 0 and word("state_there") in text
    assert run("--only", "fly", PATH=here)[0] == 2
    (tmp_path / "python.bat").write_text('@"%s" %%*\n' % sys.executable, "mbcs")
    if not (ROOT / ".venv").exists():
        assert run("--only", "python", **dict(none, PATH=str(tmp_path) + os.pathsep + none["PATH"])) == (code, text)
    if not (ROOT / ".venv").exists():
        code, text = run("--only", "python", **none)
        lines = [r[1] for r in check_env.table("data", "setup.tsv") if r[0] == "bat_python"]
        assert code == 1 and text.splitlines() == lines and len(lines) == 4 and "winget" in text
        code, text = run("--json", **none)
        assert code == 1 and json.loads(text)["ready"]["walk"] is False


# ---------------------------------------------------------------- the caches of the planners
def test_the_plans_are_made_once_and_again_when_a_file_is_another_one(w, monkeypatch, tmp_path):
    cache, calls = w.p.wh / "data/nav/1453/cache", []
    places = [cache / "roads.npz", cache / "walls", cache / "tracks"]
    for name, new in (("HERE", w.p.wh), ("ROOT", w.p.root), ("MESH", w.p.root / "wowhelper_dev/mesh3d"),
                      ("CODE", w.p.root / "wowhelper_dev/mesh3d/code"), ("OUT", tmp_path / "out")):
        monkeypatch.setattr(prepare_plans, name, str(new))
    monkeypatch.setattr(prepare_plans, "planners", lambda: ("hop", "v2", "map", "gate"))
    monkeypatch.setattr(prepare_plans, "places", lambda *found: ([str(q) for q in places], "gate"))
    good = [True]

    def make():
        calls.append(1)
        for q in places:
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_text("x") if q.suffix else (q.mkdir(exist_ok=True), (q / "1").write_text("x"))
        return good[0]
    monkeypatch.setattr(prepare_plans, "work", lambda gate, hop, log: [("prep_roads", make), ("prep_walls", lambda: True)])

    def go(*args):
        code = prepare_plans.main(list(args))
        return code, w.capsys.readouterr().out.splitlines()
    assert go() == (1, [word("needs_map3d")])
    for name in check_env.MAP3D:
        w.p.big("wowhelper_dev/mesh3d/" + name, 1)
    assert go("--check") == (1, [word("prep_not_there")]) and calls == []
    code, text = go()
    assert code == 0 and calls == [1] and text[0] == word("prep_roads").replace("%s", "1/2")
    assert go("--check") == (0, [word("prep_there")]) and go()[0] == 0 and calls == [1]
    assert go("--force")[0] == 0 and calls == [1, 1]
    (w.p.wh / "navhome.py").write_bytes((w.p.wh / "navhome.py").read_bytes() + b"# another one\n")
    assert go("--check")[0] == 1
    good[0] = False
    code, text = go()
    assert code == 1 and text[-1].startswith(word("prep_failed").split("%s")[0]) and go("--check")[0] == 1
    good[0] = True
    assert go()[0] == 0 and go("--check")[0] == 0
    shutil.rmtree(places[1])
    assert go("--check")[0] == 1


def test_the_plans_ask_the_planners_for_their_places():
    pytest.importorskip("numba")
    where, gate = prepare_plans.places(*prepare_plans.planners())
    assert len(where) >= 5 and all(os.path.isabs(q) for q in where) and callable(gate.check_points)
    jobs = [key for key, _ in prepare_plans.work(gate, None, None)]
    assert jobs == ["prep_roads", "prep_tracks", "prep_walker", "prep_shop", "prep_walls"]


# ---------------------------------------------------------------- the texts
def test_words_and_files_keep_the_forms_of_the_project():
    raw = (WOWHELPER / "data/setup.tsv").read_bytes()
    rows, own = check_env.table("data", "setup.tsv"), check_env.words("setup.tsv")
    assert raw.startswith(b"id\tname\tfix\n") and b"\r" not in raw and raw.endswith(b"\n") and all(r[1] for r in rows)
    assert not set(own) & set(check_env.words()) and [r[0] for r in rows if r[0] != "bat_python"] == list(own)[:-1]
    code = {}
    for name in ("setup_all.py", "prepare_plans.py", "../setup.bat", "navmenu.bat", "navmenu_dry.bat"):
        raw = (WOWHELPER / name).read_bytes()
        code[name] = raw.decode("ascii")
        assert b"\t" not in raw and raw.endswith(b"\n")
        assert raw.count(b"\r\n") == (raw.count(b"\n") if name.endswith(".bat") else 0)
    named = set(re.findall(r'"([a-z][a-z0-9_]+)"', "".join(code.values()))) | {"bat_python"}
    named |= {"state_" + s for s in ("there", "done", "skipped", "needs_yes", "missing", "failed")}
    named |= {"title_" + s for s in ("game", "prepare", "private")} | {"addon_ask_none", "addon_ask_other"}
    assert set(own) == {k for k in named if k in own} and "bat_python" in code["../setup.bat"]
    said = set(re.findall(r'(?:say|ask|answer)\("(\w+)"', "".join(code.values())))
    assert {k for k in said if not k.endswith("_")} <= set(own) | set(check_env.words())
    assert {s for _, s in setup_all.ORDER if s} <= set(setup_all.STEPS)
    assert set(setup_all.TITLE.values()) <= set(check_env.words())
