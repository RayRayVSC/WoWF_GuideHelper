"""check_env.py on a small project folder of its own: what it asks for, what it says, and that it only looks."""
import ast
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys

import pytest

import check_env
import navhome

WOWHELPER = Path(check_env.__file__).resolve().parent
WALK = ("executor", "map_data", "addon", "game_settings", "locale", "game", "window", "character", "planner")


class Project:
    """<tmp>/p with the files of the check, as somebody has it who has just downloaded the project."""

    def __init__(self, folder):
        self.root, self.wh, self.game = folder / "p", folder / "p" / "wowhelper", folder / "game" / "_forever_"
        for name in ("check_env.py", "navhome.py", "data/env_check.tsv", "data/data_files.tsv", "addon/NavHud/NavHud.toc",
                     "addon/NavHud/NavHud.lua"):
            (self.wh / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(WOWHELPER / name, self.wh / name)
        (self.root / "requirements.txt").write_text("# as it is here\npytest==%s\n" % pytest.__version__, "ascii")
        self.config("navchar:PLAYER_HASH_HERE")

    def config(self, *steps, **more):
        p = self.wh / "data/nav/config.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(dict({"exe": "nav_own.exe", "prefix_steps": ["anychar"] + list(steps)}, **more)), "ascii")

    def big(self, name, size):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("wb") as f:
            f.truncate(size)

    def complete(self):
        self.config("navchar:4711")
        for name in ("nav_own.exe", "nav_rec.exe"):
            self.big("wowhelper/" + name, 200000)
        for row in check_env.table("data", "data_files.tsv"):
            self.big(row[0], int(row[1]))
        shutil.copytree(self.wh / "addon/NavHud", self.game / "Interface/AddOns/NavHud")
        self.played()
        for name in ("wowhelper_dev/mesh3d/" + n for n in check_env.MAP3D):
            if not (self.root / name).exists():
                self.big(name, 1)

    def played(self, **files):
        """What the game has written down at the last logout: only what differs from the way the game brings it."""
        text = {"WTF/Config.wtf": 'SET textLocale "zhTW"\nSET GxMaximize "0"\n',
                "WTF/Account/1#1/bindings-cache.wtf": "bind F INTERACTTARGET\r\nbind BUTTON3 TOGGLEAUTORUN\r\n",
                "WTF/Account/1#1/config-cache.wtf": 'SET SoftTargetInteract "3"\r\n',
                "WTF/Account/1#1/A Realm/Somebody/config-cache.wtf": 'SET cameraView "2"\r\n'}
        for name, content in dict(text, **files).items():
            (self.game / name).parent.mkdir(parents=True, exist_ok=True)
            (self.game / name).write_bytes(content.encode("utf-8"))


@pytest.fixture
def project(tmp_path, monkeypatch):
    p = Project(tmp_path)
    monkeypatch.setattr(check_env, "HERE", str(p.wh))
    monkeypatch.setattr(check_env, "ROOT", str(p.root))
    monkeypatch.setattr(check_env, "game_window", lambda: None)
    monkeypatch.setattr(navhome, "running_client", lambda: "")
    monkeypatch.delenv("WOW_DIR", raising=False)
    return p


def run(capsys, *args):
    code = check_env.main(list(args))
    out = capsys.readouterr()
    assert out.err == ""
    return code, out.out


def items(capsys, *args):
    code, text = run(capsys, "--json", *args)
    got = json.loads(text)
    return code, got, {q["id"]: q for q in got["items"]}


def test_fresh_download_can_do_the_first_stage_only(project, capsys):
    code, got, by = items(capsys)
    assert code == 0 and got["ready"] == {"dry": True, "walk": False} and got["asked"] == "dry"
    assert [n for n in WALK if by[n]["ok"]] == [] and all(by[n]["fix"] for n in WALK)
    assert items(capsys, "--for", "walk")[0] == 1
    code, text = run(capsys, "--for", "walk")
    word = check_env.words()
    assert code == 1 and text.rstrip().endswith(word["end_dry"][0])


def test_complete_project_can_walk(project, capsys, monkeypatch):
    project.complete()
    monkeypatch.setattr(check_env, "game_window", lambda: (2370, 1333))
    code, got, by = items(capsys, "--for", "walk", "--game", str(project.game.parent))
    assert code == 0 and got["ready"] == {"dry": True, "walk": True}, [q for q in got["items"] if not q["ok"]]
    assert all(q["ok"] for q in by.values())
    code, text = run(capsys, "--for", "walk", "--game", str(project.game))
    assert code == 0 and text.rstrip().endswith(check_env.words()["end_walk"][0])


def test_text_and_json_tell_the_same(project, capsys):
    _, text = run(capsys)
    _, got, _ = items(capsys)
    word = check_env.words()
    lines = text.splitlines()
    for q in got["items"]:
        mark = word["yes" if q["ok"] else "no"][0]
        i = lines.index("  [%s] %s%s" % (mark, q["name"], "  " + q["found"] if q["found"] else ""))
        assert not q["fix"] or lines[i + 1] == "        -> " + q["fix"]
        assert q["name"] != q["id"] and (q["ok"] or q["fix"])


@pytest.mark.parametrize("steps,there", [
    (["navchar:4711"], True), (["navchar:PLAYER_HASH_HERE"], False), ([], False), (["navchar:4711", "navchar:4712"], False),
    (["navchar:"], False), (["navchar:0"], False), (["navchar:47x"], False), (["xnavchar:4711"], False)])
def test_character_counts_only_as_one_number_and_is_never_shown(project, capsys, steps, there):
    project.config(*steps)
    _, _, by = items(capsys)
    assert by["character"]["ok"] is there
    for args in ((), ("--json",)):
        text = run(capsys, *args)[1]
        assert "4711" not in text and "4712" not in text and "PLAYER_HASH" not in text


def test_needed_and_optional_map_files(project, capsys):
    project.complete()
    rows = check_env.table("data", "data_files.tsv")
    assert {r[2] for r in rows} == {"yes", "no"} and all(len(r) == 4 and int(r[1]) > 0 and r[3] for r in rows)
    needed, more = [[r for r in rows if r[2] == w] for w in ("yes", "no")]
    os.remove(project.root / more[0][0])
    q = items(capsys)[2]["map_data"]
    assert q["ok"] and more[0][0] in q["found"] and more[1][0] not in q["found"]
    project.big(needed[0][0], int(needed[0][1]) - 1)            # a half downloaded file
    q = items(capsys)[2]["map_data"]
    assert not q["ok"] and needed[0][0] in q["found"] and needed[1][0] not in q["found"] and more[0][0] not in q["found"]


@pytest.mark.parametrize("name,item", [("data/data_files.tsv", "map_data"), ("data/nav/config.json", "executor"),
                                       ("data/env_check.tsv", "character"), ("../requirements.txt", "packages")])
def test_a_missing_file_of_the_project_is_said_not_a_crash(project, capsys, name, item):
    project.complete()
    os.remove(project.wh / name)
    code, _, by = items(capsys)
    if item != "character":
        assert not by[item]["ok"] and name.split("/")[-1] in by[item]["found"]
    assert code == (1 if item == "packages" else 0)
    assert run(capsys)[0] == code


def test_config_that_cannot_be_read(project, capsys):
    (project.wh / "data/nav/config.json").write_bytes(b"{ \xff")
    code, _, by = items(capsys, "--for", "walk")
    assert code == 1 and not by["executor"]["ok"] and not by["character"]["ok"]


def test_executor_needs_both_names(project, capsys):
    project.complete()
    os.remove(project.wh / "nav_rec.exe")
    q = items(capsys)[2]["executor"]
    assert not q["ok"] and "nav_rec.exe" in q["found"] and "nav_own.exe" not in q["found"]


def test_packages_are_compared_with_the_wanted_versions(project, capsys):
    (project.root / "requirements.txt").write_text("pytest==0.0.1  # old\nno-such-package-at-all==1.0\n", "ascii")
    code, got, by = items(capsys)
    assert code == 1 and got["ready"] == {"dry": False, "walk": False} and not by["packages"]["ok"]
    assert "pytest %s -> 0.0.1" % pytest.__version__ in by["packages"]["found"] and "no-such-package" in by["packages"]["found"]


@pytest.mark.parametrize("window,ok,shown", [(None, False, ""), ((0, 0), False, ""), ((1920, 1080), False, "1920 x 1080"),
                                             ((2370, 1333), True, "2370 x 1333")])
def test_window_size(project, capsys, monkeypatch, window, ok, shown):
    monkeypatch.setattr(check_env, "game_window", lambda: window)
    by = items(capsys)[2]
    assert by["window"]["ok"] is ok and shown in by["window"]["found"] and by["game"]["ok"] is (window is not None)


def test_the_game_folder_comes_from_the_caller_then_the_settings_then_the_variable_then_the_game(project, capsys, monkeypatch):
    def addon():
        return items(capsys)[2]["addon"]
    assert not addon()["ok"] and addon()["found"] == check_env.words()["addon_unknown"][0]
    monkeypatch.setattr(navhome, "running_client", lambda: str(project.game.parent / "running" / "_forever_"))
    assert "running" in addon()["found"]
    monkeypatch.setenv("WOW_DIR", str(project.game.parent / "variable"))
    assert "variable" in addon()["found"]
    project.config(game_dir=str(project.game.parent / "settings"))
    assert "settings" in addon()["found"]
    shutil.copytree(project.wh / "addon/NavHud", project.game / "Interface/AddOns/NavHud")
    assert items(capsys, "--game", str(project.game))[2]["addon"]["ok"]
    lua = project.game / "Interface/AddOns/NavHud/NavHud.lua"
    lua.write_bytes(lua.read_bytes().replace(b"\n", b"\r\n"))       # line ends do not matter, another text does
    assert items(capsys, "--game", str(project.game))[2]["addon"]["ok"]
    lua.write_bytes(lua.read_bytes() + b"-- another version\n")
    q = items(capsys, "--game", str(project.game))[2]["addon"]
    assert not q["ok"] and q["found"].startswith(check_env.words()["addon_other"][0].split("%s")[0])


def test_the_wrong_python_is_said(project, capsys, monkeypatch):
    monkeypatch.setattr(sys, "version_info", (3, 13, 0, "final", 0))
    code, got, by = items(capsys)
    assert code == 1 and not by["python"]["ok"] and by["python"]["fix"] and not got["ready"]["dry"]


def test_a_python_too_old_to_run_it_gets_one_plain_sentence(monkeypatch):
    source = (WOWHELPER / "check_env.py").read_text("ascii")
    tree = ast.parse(source, feature_version=(3, 4))
    assert not [n for n in ast.walk(tree) if isinstance(n, (ast.JoinedStr, ast.NamedExpr))]    # it must compile there
    monkeypatch.setattr(sys, "version_info", (3, 6, 9, "final", 0))
    with pytest.raises(SystemExit) as e:
        runpy.run_path(str(WOWHELPER / "check_env.py"))
    assert "3.8" in str(e.value) and "3.10" in str(e.value)


def test_wrong_call():
    for args in (["--for", "fly"], ["--what"]):
        with pytest.raises(SystemExit) as e:
            check_env.main(args)
        assert e.value.code == 2


def test_as_a_program_from_elsewhere_and_nothing_is_written(tmp_path):
    p = Project(tmp_path / "with a blank")
    game = tmp_path / "no game"
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON") and k != "WOW_DIR"}

    def files():
        return {q: (q.stat().st_size, q.stat().st_mtime_ns) for q in tmp_path.rglob("*")}
    before = files()
    r = subprocess.run([sys.executable, "-B", str(p.wh / "check_env.py"), "--json", "--game", str(game)], cwd=tmp_path, env=env,
                       capture_output=True, timeout=60)
    got = json.loads(r.stdout.decode("utf-8"))
    by = {q["id"]: q for q in got["items"]}
    assert r.returncode == 1 and r.stderr == b"" and got["root"] == str(p.root)
    assert not by["folder"]["ok"] and by["packages"]["ok"]          # the blank in the path is what is wrong here
    r = subprocess.run([sys.executable, "-B", str(p.wh / "check_env.py"), "--game", str(game)], cwd=tmp_path, env=env,
                       capture_output=True, timeout=60)
    assert r.returncode == 1 and r.stderr == b"" and check_env.words()["end_none"][0] in r.stdout.decode("utf-8")
    assert files() == before


def test_every_word_is_in_the_table_and_the_monitor_is_not_named():
    word = check_env.words()
    raw = (WOWHELPER / "data/env_check.tsv").read_bytes()
    assert raw.startswith(b"id\tname\tfix\n") and b"\r" not in raw and raw.endswith(b"\n")
    tree = ast.parse((WOWHELPER / "check_env.py").read_text("ascii"))
    named = {n.elts[0].value for n in ast.walk(tree) if isinstance(n, ast.Tuple) and n.elts and
             isinstance(n.elts[0], ast.Constant) and isinstance(n.elts[0].value, str) and "_" in n.elts[0].value}
    assert named - set(word) <= {"addon_"} and {"packages_bad", "not_running", "lacks_extra"} <= named
    assert {"addon_other", "addon_none", "addon_unknown"} <= set(word)
    for name in ("check_env.py", "data/env_check.tsv", "data/data_files.tsv"):
        assert "barwatch" not in (WOWHELPER / name).read_text("utf-8").lower()
