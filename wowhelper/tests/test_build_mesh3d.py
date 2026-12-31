"""build_mesh3d.py in a folder of its own, with small stub steps: what it says, and that a map cut short is not left behind."""
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

FILE = Path(__file__).resolve().parents[2] / "wowhelper_dev" / "mesh3d" / "build_mesh3d.py"
STUB = """import pathlib, sys
out = pathlib.Path(sys.argv[1]); (out / "harbour").mkdir(parents=True, exist_ok=True)
with open(out / "steps.txt", "a") as f:
    f.write(sys.argv[2] + "\\n")
for name in ("walkgrid_dd.npz", "harbour/walkgrid_dd_h.npz"):
    (out / name).write_text("map")
print("the last line of step", sys.argv[2])
sys.exit(int(sys.argv[3]))
"""


@pytest.fixture
def b(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("build_mesh3d_test", FILE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    out = tmp_path / "out"
    (tmp_path / "code").mkdir()
    (tmp_path / "code" / "stub.py").write_text(STUB, "ascii")
    m.real = dict(CODE=m.CODE, STEPS=m.STEPS)
    for name, value in dict(CODE=tmp_path / "code", OUT=out, VENV=tmp_path / "venv", LOG=out / "build.log", READY=out / "ready.txt",
                            PY=sys.executable).items():
        monkeypatch.setattr(m, name, str(value))
    monkeypatch.setattr(m, "GRIDS", [str(out / "walkgrid_dd.npz"), str(out / "harbour" / "walkgrid_dd_h.npz")])
    monkeypatch.setattr(m, "own_python", lambda: True)
    monkeypatch.setattr(m.navhome, "install_dir", lambda *a: "C:/Game")
    m.steps = lambda *codes: monkeypatch.setattr(
        m, "STEPS", [("read", "stub.py", str(out), str(n), str(code)) for n, code in enumerate(codes)])
    m.out = out
    return m


def word(m, key, put=""):
    return m.words()[key].replace("%s", str(put))


def test_nothing_is_made_when_nobody_knows_the_games_folder(b, monkeypatch, capsys):
    monkeypatch.setattr(b.navhome, "install_dir", lambda *a: "")
    b.steps(0)
    assert b.main([]) == 1 and capsys.readouterr().out.strip() == word(b, "no_game") and not b.out.exists()


def test_every_step_runs_once_and_the_map_is_not_made_twice(b, capsys):
    b.steps(0, 0, 0)
    assert b.main([]) == 0 and (b.out / "steps.txt").read_text().split() == ["0", "1", "2"]
    assert capsys.readouterr().out.splitlines()[0] == word(b, "start")
    assert b.main([]) == 0 and capsys.readouterr().out.strip() == word(b, "there")
    assert (b.out / "steps.txt").read_text().split() == ["0", "1", "2"]
    assert b.main(["--force"]) == 0 and len((b.out / "steps.txt").read_text().split()) == 6


def test_a_failed_step_tells_why_and_leaves_no_map(b, capsys):
    b.steps(0, 3, 0)
    assert b.main([]) == 1
    said = capsys.readouterr().out
    assert word(b, "failed", b.LOG) in said and "the last line of step 1" in said
    assert (b.out / "steps.txt").read_text().split() == ["0", "1"]
    assert not [p for p in b.GRIDS + [b.READY] if Path(p).exists()]


def test_ctrl_c_leaves_no_map(b, monkeypatch):
    b.steps(0, 0)
    run = subprocess.run

    def stopped(cmd, **kw):
        if cmd[4] == "1":
            raise KeyboardInterrupt
        return run(cmd, **kw)
    monkeypatch.setattr(b.subprocess, "run", stopped)
    with pytest.raises(KeyboardInterrupt):
        b.main([])
    assert not [p for p in b.GRIDS + [b.READY] if Path(p).exists()]


def test_a_map_without_its_mark_is_made_again(b):
    b.steps(0)
    assert b.main([]) == 0
    Path(b.READY).unlink()
    assert b.main([]) == 0 and len((b.out / "steps.txt").read_text().split()) == 2


def test_the_steps_and_the_words_are_there(b):
    text = FILE.read_text("ascii")
    said = set(re.findall(r'say\("(\w+)"', text)) - {"do_"} | {"do_" + s[0] for s in b.real["STEPS"]}
    assert said == set(b.words()) - {"key"}
    assert all((Path(b.real["CODE"]) / s[1]).is_file() for s in b.real["STEPS"])


def test_its_own_python_finds_the_packages(b, tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("build_mesh3d_python", FILE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "VENV", str(tmp_path / "v"))
    monkeypatch.setattr(m, "PY", str(tmp_path / "v" / "Scripts" / "python.exe"))
    assert m.own_python() and Path(m.PY).is_file()


def edition(folder, *lines, own="wowf"):
    """A game folder with these editions in .build.info: (active, build key, version, product)."""
    (folder / "_forever_").mkdir(parents=True, exist_ok=True)
    (folder / "_forever_/.flavor.info").write_text("Product Flavor!STRING:0\n%s\n" % own, "ascii")
    head = "Branch!STRING:0|Active!DEC:1|Build Key!HEX:16|Version!STRING:0|Product!STRING:0"
    (folder / ".build.info").write_text("\n".join([head] + ["eu|" + "|".join(q) for q in lines]) + "\n", "ascii")


def test_the_map_is_made_again_after_a_game_update_only(b, tmp_path, monkeypatch, capsys):
    game, again = tmp_path / "game", tmp_path / "raw" / "m2" / "1.m2"
    monkeypatch.setattr(b.navhome, "install_dir", lambda *a: str(game))
    edition(game, ("1", "aa11", "1.60.1.1", "wowf"))
    b.steps(0)
    assert b.main(["--check"]) == 1 and capsys.readouterr().out.strip() == word(b, "not_there")
    assert b.main([]) == 0 and "aa11 1.60.1.1" in Path(b.READY).read_text()
    assert b.main([]) == 0 and len((b.out / "steps.txt").read_text().split()) == 1
    capsys.readouterr()
    edition(game, ("1", "bb22", "1.60.1.2", "wowf"))
    again.parent.mkdir(parents=True)
    again.write_text("a file of the old game")
    assert b.main(["--check"]) == 1 and capsys.readouterr().out.strip() == word(b, "old")
    assert b.main([]) == 0 and capsys.readouterr().out.splitlines()[0] == word(b, "old") and not again.exists()
    assert len((b.out / "steps.txt").read_text().split()) == 2 and "bb22" in Path(b.READY).read_text()
    (game / ".build.info").unlink()                                     # nobody can tell: the map that is there is kept
    assert b.main([]) == 0 and len((b.out / "steps.txt").read_text().split()) == 2


def test_the_version_is_the_one_of_this_edition(b, tmp_path, monkeypatch):
    monkeypatch.setattr(b.navhome, "install_dir", lambda *a: str(tmp_path / "game"))
    rows = ("1", "aa11", "12.0.1", "wow"), ("0", "cc33", "1.60.0", "wowf"), ("1", "bb22", "1.60.1", "wowf")
    edition(tmp_path / "game", *rows)
    assert b.game_build() == "bb22 1.60.1"
    edition(tmp_path / "game", *rows, own="something new")
    assert b.game_build() == "aa11 12.0.1"
    (tmp_path / "game" / ".build.info").write_text("", "ascii")
    assert b.game_build() == ""


def test_after_a_move_its_python_is_told_where_the_packages_are(b, monkeypatch, capsys):
    b.steps(0)
    told = []
    monkeypatch.setattr(b, "own_python", lambda: told.append(1) or True)
    assert b.main([]) == 0 and told == [1]
    Path(b.link()).parent.mkdir(parents=True)
    Path(b.link()).write_text(str(b.out) + "\n")
    assert b.main(["--check"]) == 0 and b.main([]) == 0 and told == [1]
    Path(b.link()).write_text(str(b.out / "moved away") + "\n")
    assert b.main(["--check"]) == 1 and told == [1]
    capsys.readouterr()
    assert b.main([]) == 0 and told == [1, 1] and capsys.readouterr().out.strip() == word(b, "there")
    assert (b.out / "steps.txt").read_text().split() == ["0"]
