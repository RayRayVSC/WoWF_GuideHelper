"""navhome.sh and navhome.py: a program finds its own folder, the character's number, the executor and the game's folder.
Bash runs here only on small scripts in the test's own folder; the scripts of the project are read, never started."""
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest

import navhome
import navmenu

from .ownplace import settle
from .test_own_place import FILES, ROOT

WOWHELPER = ROOT / "wowhelper"
START = re.compile(r'^AT=\$\{BASH_SOURCE\[0\].*\n(?:.*\n)*?CDPATH= cd "[^\n]*\n', re.M)


def bash(folder, text, *args, **more):
    """Runs a few lines of bash in folder and gives (exit code, output lines, error lines)."""
    exe = navmenu.Paths().bash
    if not os.path.isfile(exe):
        pytest.skip("no Git Bash here")
    env = {k: v for k, v in os.environ.items() if not k.startswith("NH_") and k != "CDPATH"}
    env.update(more)
    r = subprocess.run([exe, "--noprofile", "--norc", "-c", text, "test"] + [str(a) for a in args], cwd=str(folder), env=env,
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    return r.returncode, r.stdout.decode("utf-8").splitlines(), r.stderr.decode("utf-8").splitlines()


@pytest.fixture
def home(tmp_path):
    """A project with blanks in its path; its wowhelper folder."""
    wh = tmp_path / "my games" / "the guide" / "wowhelper"
    settle(wh)
    return wh


# ---------------------------------------------------------------- its own place
def test_every_script_begins_in_the_same_way():
    """The two lines that lead a script to the wowhelper folder: one text for every folder it can lie in, before anything
    is done, and an exit when they fail."""
    seen = {}
    for name in FILES:
        text = (ROOT / name).read_text("utf-8") if name.endswith(".sh") else ""
        if "BASH_SOURCE" not in text or name == "wowhelper/navhome.sh":
            continue
        up = "/.." * (name.count("/") - 1)
        head = 'AT=${BASH_SOURCE[0]//\\\\//}; AT=${AT%"${AT##*/}"}.' + up + "\n"
        assert text.count(head) == 1 and text.count("BASH_SOURCE") == 1, name
        go = re.search(r'^CDPATH= cd "(\$AT|\$\{[A-Z_]+:-\$AT\}|\$ROOT|\$HOMEW)" .*\|\| .*(?:exit|end) 9\b.*$', text[text.index(head):], re.M)
        assert go, name
        if go.group(1) in ("$ROOT", "$HOMEW"):
            assert re.search(r"^%s=\$\{[A-Z_]+:-\$AT\}$" % go.group(1)[1:], text, re.M), name
        seen[up] = seen.get(up, 0) + 1
    assert seen[""] >= 3 and seen["/.."] >= 12, seen


def test_no_script_goes_on_without_an_answer():
    """nh_hash, nh_exe and nh_hand return 1 when something is not set: the line that asks also looks at the answer."""
    asked = 0
    for name in FILES:
        if not name.endswith(".sh") or name in ("wowhelper/navhome.sh", "wowhelper/tram_hand/menu_tram_to_ironforge.sh"):
            continue                            # (the second one looks at NH_HASH a few lines further down)
        for line in (ROOT / name).read_text("utf-8").split("\n"):
            for m in re.finditer(r"^[^#]*?\bnh_(?:hash|exe|hand)\b[^|&;}]*", line):
                assert line[m.end():].startswith(("||", "&&")), (name, line)
                asked += 1
    assert asked >= 15


@pytest.mark.parametrize("folder", ["", "hand_1126", "hand_1126/routes"])
def test_a_script_finds_its_project_from_anywhere(home, folder, tmp_path):
    up = "/.." * (folder.count("/") + 1 if folder else 0)
    script = home / folder / "where it is.sh"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_bytes(('AT=${BASH_SOURCE[0]//\\\\//}; AT=${AT%"${AT##*/}"}.' + up + '\nCDPATH= cd "$AT" || exit 9\n'
                        '. ./navhome.sh || exit 9\npwd -W; echo "$NH_MIXED"; echo "$NH_WIN"\n'
                        'cd "$NH_POSIX" && pwd -W\n').encode("ascii"))
    root = home.parent
    want = [str(home).replace("\\", "/"), str(root).replace("\\", "/"), str(root), str(root).replace("\\", "/")]
    posix, near = navmenu.to_posix(str(script)), script.relative_to(home).as_posix()
    decoy = tmp_path / "other"          # CDPATH must not lead a relative start to another folder of that name
    (decoy / "hand_1126" / "routes").mkdir(parents=True)
    for cwd, how in [(tmp_path, posix), (tmp_path, str(script)), (tmp_path, str(script).replace("\\", "/")), (home, near),
                     (home, "./" + near), (home, near.replace("/", "\\")), (script.parent, script.name),
                     (root, "wowhelper/" + near), (script.parent, "./" + script.name)]:
        code, out, err = bash(cwd, 'exec bash "$1"', how, CDPATH=navmenu.to_posix(str(decoy)))
        assert (code, out, err) == (0, want, []), (cwd, how)


# ---------------------------------------------------------------- the character's number
def config(steps, before='"exe": "nav_x.exe", ', after=""):
    return '{%s"prefix_steps": %s%s}' % (before, steps, after)


@pytest.mark.parametrize("text,number", [
    (config('["navchar:4711"]'), "4711"),
    (config('[\n  "anychar",\n  "navchar:2147483647",\n  "navset:fallms:600"\n ]', after=', "characters": {"4712": "x"}'), "2147483647"),
    (config('["navchar:7"]', before='"_note": "navchar:99 was here", '), "7"),
    (config('["navchar:4711"]').replace("{", "{\r\n ").replace(",", ",\r\n "), "4711"),
    (config('["navchar:PLAYER_HASH_HERE"]'), None),
    (config('[]'), None),
    (config('["anychar"]'), None),
    (config('["navchar:4711", "navchar:4711"]'), None),
    (config('["navchar:4711", "navchar:PLAYER_HASH_HERE"]'), None),
    (config('["navchar:0"]'), None),
    (config('["navchar:04711"]'), None),
    (config('["navchar:4711 "]'), None),
    (config('["navchar:-4711"]'), None),
    (config('["navchar:2147483648"]'), None),
    (config('["navchar:99999999999"]'), None),
    (config('["navchar:4711;walkmode:run"]'), None),
    (config('["xnavchar:4711"]'), None),
    ('{"exe": "nav_x.exe"}', None),
    ("{}", None),
    ("", None),
    (None, None),
])
def test_both_helpers_read_the_same_number(home, text, number):
    path = home / "data/nav/config.json"
    if text is None:
        os.remove(path)
    else:
        path.write_bytes(text.encode("ascii"))
    code, out, err = bash(home, '. ./navhome.sh; nh_hash; echo "$? $NH_HASH"; echo "$NH_WHY"')
    try:
        assert navhome.char_number(str(home)) == number
        assert out == ["0 " + number, ""] and err == []
    except navhome.NotSet as e:
        assert number is None and str(e)
        assert out[0] == "1 " and out[1] and err == ["navhome: " + out[1]], (out, err)


@pytest.mark.parametrize("tool,args,wrong", [
    ("navgo_capture", ["out", "navchar:4711;hud"], 9), ("navgo_capture", ["out", "navchar:4711;fpstest:1"], 9), ("navhud_samples", ["1000"], 2)])
def test_the_screen_readers_take_the_number_of_the_settings(home, monkeypatch, capsys, tool, args, wrong):
    module = importlib.import_module(tool)
    ran = []

    class Program:
        returncode = 0

        def __init__(self, cmd, **pipes):
            ran.append(cmd[1:])

        def __enter__(self):
            return self

        def __exit__(self, *e):
            pass

        def communicate(self, timeout=None):
            return b"hud result=ok\n", None

        def wait(self, timeout=None):
            return 0
    path = home / "data/nav/config.json"
    monkeypatch.setattr(module.navhome, "HERE", str(home))
    monkeypatch.setattr(module.subprocess, "Popen", Program)
    monkeypatch.setattr(module.sys, "argv", [tool] + args)
    monkeypatch.setattr(module.sys, "stdin", io.TextIOWrapper(io.BytesIO(b"read\n")))
    monkeypatch.setenv("NAVGO_MENU_CANCEL_FILE", str(home / "stop"))
    path.write_text(config('["navchar:4711"]'), "ascii")
    assert (module.main(args) if tool == "navgo_capture" else module.main()) == 0
    assert len(ran) == 1 and ran[0][1] == (args + ["navchar:4711;hud"])[1]
    del ran[:]
    capsys.readouterr()
    for steps in ('["navchar:PLAYER_HASH_HERE"]', '[]'):
        path.write_text(config(steps), "ascii")
        assert (module.main(args) if tool == "navgo_capture" else module.main()) == wrong and not ran
        assert "config.json" in "".join(capsys.readouterr())
    path.write_text(config('["navchar:4712"]'), "ascii")
    if tool == "navgo_capture":             # an order for another character than the one of the settings
        assert module.main(args) == wrong and not ran


# ---------------------------------------------------------------- the executor
def test_a_build_that_is_there_is_taken_and_nothing_is_said(home):
    (home / "nav_old.exe").touch()
    (home / "nav_fixture.exe").touch()
    said = []
    assert navhome.program("nav_old.exe", str(home), said.append) == "nav_old.exe" and not said
    assert bash(home, '. ./navhome.sh; nh_exe nav_old.exe; echo "$? $NH_EXE"') == (0, ["0 nav_old.exe"], [])


def test_the_settings_name_the_other_one_and_one_line_says_so(home):
    (home / "nav_fixture.exe").touch()
    said = []
    assert navhome.program("nav_old.exe", str(home), said.append) == "nav_fixture.exe"
    line = 'navhome: nav_old.exe is not here, nav_fixture.exe ("exe" of data/nav/config.json) is used'
    assert said == [line]
    # once a run, also when the script asks again or starts another script of the project
    text = '. ./navhome.sh; nh_exe nav_old.exe; nh_exe nav_old.exe; echo "$NH_EXE"; bash -c \'. ./navhome.sh; nh_exe nav_old.exe; echo "$NH_EXE"\''
    assert bash(home, text) == (0, ["nav_fixture.exe"] * 2, [line])


@pytest.mark.parametrize("exe", ["nav_fixture.exe", "", "bin/nav_fixture.exe", "..\\nav_fixture.exe", None])
def test_no_program_at_all_is_refused(home, exe):
    cfg = {"prefix_steps": ["navchar:4711"]}
    if exe is not None:
        cfg["exe"] = exe
    (home / "data/nav/config.json").write_text(json.dumps(cfg), "ascii")
    with pytest.raises(navhome.NotSet):
        navhome.program("nav_old.exe", str(home))
    code, out, err = bash(home, '. ./navhome.sh; nh_exe nav_old.exe; echo "$? $NH_EXE"')
    assert out == ["1 "] and len(err) == 1 and "nav_old.exe" in err[0]


def test_the_lines_shared_with_the_hand_script(home):
    """nh_hand gives what hand_1126/h.sh itself makes of its lines EXE=, B= and P=."""
    source = (WOWHELPER / "hand_1126/h.sh").read_text("ascii")
    (home / "hand_1126").mkdir()
    (home / "hand_1126/h.sh").write_text(source, "ascii", newline="\n")
    exe = re.search(r"^EXE=(\S+)", source, re.M).group(1)
    (home / exe).touch()
    lines = "\n".join(ln for ln in source.split("\n") if re.match(r"(EXE|B|P|HASH)=", ln))
    code, own, err = bash(home, 'NH_HASH=12345\n' + lines + '\nprintf "%s\\n" "$EXE" "$B" "$P"')
    assert code == 0 and len(own) == 3 and "navchar:12345" in own[1] and own[2].startswith(own[1] + ";"), (own, err)
    assert bash(home, '. ./navhome.sh; nh_hand; printf "%s\\n" "$NH_HEXE" "$NH_B" "$NH_P" "$NH_X"') == (0, own + ["./" + exe], [])
    assert bash(home, '. ./navhome.sh; nh_hand /my/exe; echo "$NH_X"') == (0, ["/my/exe"], [])
    os.remove(home / exe)
    code, out, err = bash(home, '. ./navhome.sh; nh_hand; echo "$? $NH_X"')
    assert out == ["1 "] and len(err) == 1
    (home / "hand_1126/h.sh").write_text("EXE=x.exe\n", "ascii")
    code, out, err = bash(home, '. ./navhome.sh; nh_hand; echo "$?"')
    assert out == ["1"] and "h.sh" in err[0]


# ---------------------------------------------------------------- the game's folder
def test_game_folder(home, monkeypatch, tmp_path):
    monkeypatch.delenv("WOW_DIR", raising=False)
    monkeypatch.setattr(navhome, "running_client", lambda: "")
    folder = str(home)
    assert navhome.client_dir(folder=folder) == navhome.install_dir(folder=folder) == ""
    game = str(tmp_path / "Game")
    running = os.path.join(game, "running", "_forever_")
    monkeypatch.setattr(navhome, "running_client", lambda: running)
    assert navhome.client_dir(folder=folder) == running and navhome.install_dir(folder=folder) == os.path.dirname(running)
    monkeypatch.setenv("WOW_DIR", os.path.join(game, "variable"))
    assert navhome.client_dir(folder=folder) == os.path.join(game, "variable", "_forever_")
    (home / "data/nav/config.json").write_text(json.dumps({"game_dir": os.path.join(game, "setting", "_forever_")}), "ascii")
    assert navhome.client_dir(folder=folder) == os.path.join(game, "setting", "_forever_")
    assert navhome.install_dir(folder=folder) == os.path.join(game, "setting")
    for given in (game, game + os.sep, os.path.join(game, "_forever_"), os.path.join(game, "_forever_") + "/"):
        assert navhome.client_dir(given, folder) == os.path.join(game, "_forever_") and navhome.install_dir(given, folder) == game


def test_offline_tools_ask_for_the_option_they_need(monkeypatch):
    """No folder known: no guess, no search, one sentence that names the option."""
    import questdb
    import questtrace
    with pytest.raises(SystemExit) as e:
        questdb.load_db("")
    assert "--toc" in str(e.value) and "game_dir" in str(e.value)
    with pytest.raises(SystemExit) as e:
        questtrace.load_sessions("")
    assert "game_dir" in str(e.value)


# ---------------------------------------------------------------- a launcher written on this computer
def test_a_new_launcher_works_where_it_is_written(home):
    """hand_1126/add_route.py writes launchers: they go to their own project too, whatever its name."""
    (home / "hand_1126/routes").mkdir(parents=True)
    (home / "data/npcmenu").mkdir(parents=True)
    (home / "data/npcmenu/hand_routes.tsv").write_text("npc_id\tscript\tstart_x\tstart_y\tnote\n", "ascii", newline="\n")
    spec = importlib.util.spec_from_file_location("add_route_under_test", str(WOWHELPER / "hand_1126/add_route.py"))
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    old = os.getcwd()
    os.chdir(home)
    try:
        assert tool.main(["add_route.py", "99", "50.0", "60.0", "a note", "51.0,60.0,o", "50.1,60.0,i"]) == 0
    finally:
        os.chdir(old)
    text = (home / "hand_1126/routes/talk_99.sh").read_text("ascii")
    (home / "hand_1126/route_talk.sh").write_bytes(b'pwd -W; printf "%s\\n" "$ROUTE_TALK_RECORD" "$@"\n')
    code, out, err = bash(home.parent, 'exec bash "$1"', home / "hand_1126/routes/talk_99.sh")
    assert (code, out, err) == (0, [str(home).replace("\\", "/"), "0", "99", "50.0000", "60.0000", "hand_1126/routes/route_99_in.txt"], [])
    assert navmenu.RX_LAUNCH_RT.search(text)
    # and it is the text of the launchers that are there
    theirs = [n for n in FILES if re.fullmatch(r"wowhelper/hand_1126/routes/talk_\d+\.sh", n)]
    for name in theirs[:5]:
        assert START.search((ROOT / name).read_text("ascii")).group(0) == START.search(text).group(0), name
