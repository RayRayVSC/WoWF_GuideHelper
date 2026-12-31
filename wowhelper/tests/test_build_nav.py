"""build_nav.py: what it makes, what it leaves alone. The real compiler runs once, into a folder of the test."""
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

import build_nav
import check_env

WOWHELPER = Path(build_nav.__file__).resolve().parent


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A wowhelper folder with two sources and a compiler that writes down how it was called."""
    calls = []

    def compiler(cmd, **pipes):
        calls.append(cmd)
        if compiler.code == 0:
            Path(cmd[5].split(":", 1)[1]).write_bytes(b"program %d" % len(calls))
        return SimpleNamespace(returncode=compiler.code, stdout=b"WowHelper.cs(1,1): error CS1002")
    compiler.code = 0
    (tmp_path / "data/nav").mkdir(parents=True)
    (tmp_path / "data/nav/config.json").write_text(json.dumps({"exe": "nav_own.exe"}), "ascii")
    for name in build_nav.SOURCES + ("csc.exe",):
        (tmp_path / name).touch()
    monkeypatch.setattr(build_nav, "HERE", str(tmp_path))
    monkeypatch.setattr(check_env, "CSC", str(tmp_path / "csc.exe"))
    monkeypatch.setattr(build_nav.subprocess, "run", compiler)
    return SimpleNamespace(path=tmp_path, calls=calls, compiler=compiler, exe=tmp_path / "nav_own.exe", rec=tmp_path / "nav_rec.exe",
                           names=lambda: sorted(p.name for p in tmp_path.iterdir()))


def test_makes_the_named_program_and_its_copy(folder, capsys):
    assert build_nav.main([]) == 0
    assert folder.exe.read_bytes() == folder.rec.read_bytes() == b"program 1"
    cmd, = folder.calls
    assert cmd[0] == str(folder.path / "csc.exe") and "-platform:x64" in cmd and "-r:System.Drawing.dll" in cmd
    assert [os.path.basename(p) for p in cmd[-2:]] == ["WowHelper.cs", "WowHelperNav.cs"]
    text = capsys.readouterr().out
    assert str(folder.exe) in text and str(folder.rec) in text and check_env.words()["build_not_started"][0] in text
    assert [n for n in folder.names() if n.endswith(".new")] == []


@pytest.mark.parametrize("there", ["exe", "rec"])
def test_leaves_what_exists_unless_forced(folder, capsys, there):
    old = getattr(folder, there)
    old.write_bytes(b"old")
    names = folder.names()
    assert build_nav.main([]) == 1 and old.read_bytes() == b"old" and not folder.calls and folder.names() == names
    assert str(old) in capsys.readouterr().out
    assert build_nav.main(["--force"]) == 0
    assert folder.exe.read_bytes() == folder.rec.read_bytes() == b"program 1"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_writes_down_what_it_made_and_compiles_once(folder, capsys):
    assert build_nav.main(["--check"]) == 1 and build_nav.executor_sha256() is None and not folder.calls
    assert check_env.words()["build_none"][0] in capsys.readouterr().out
    assert build_nav.main([]) == 0
    made = json.loads((folder.path / build_nav.RECORD).read_text("ascii"))
    assert made == {p.name: sha(p) for p in (folder.exe, *(folder.path / s for s in build_nav.SOURCES))}
    assert build_nav.executor_sha256() == sha(folder.exe)
    names = folder.names()
    for argv in (["--check"], []):
        capsys.readouterr()
        assert build_nav.main(argv) == 0 and len(folder.calls) == 1 and folder.names() == names
        assert check_env.words()["build_fits"][0].replace("%s", "nav_own.exe") in capsys.readouterr().out


OTHER = {                                                       # what can happen to the files after a build
    "exe": lambda p: (p / "nav_own.exe").write_bytes(b"program 2"),
    "no_exe": lambda p: os.remove(p / "nav_own.exe"),
    "WowHelper.cs": lambda p: (p / "WowHelper.cs").write_bytes(b"//"),
    "WowHelperNav.cs": lambda p: (p / "WowHelperNav.cs").write_bytes(b"//"),
    "no_source": lambda p: os.remove(p / "WowHelperNav.cs"),
    "no_record": lambda p: os.remove(p / "nav_build.json"),
    "half_a_record": lambda p: (p / "nav_build.json").write_text('{"nav_own.exe": "'),
    "no_dict": lambda p: (p / "nav_build.json").write_text("[]"),
    "other_name": lambda p: (p / "data/nav/config.json").write_text('{"exe": "nav_other.exe"}'),
    "no_name": lambda p: (p / "data/nav/config.json").write_text("{}"),
    "no_config": lambda p: os.remove(p / "data/nav/config.json"),
}


@pytest.mark.parametrize("what", OTHER)
def test_a_file_that_is_not_as_the_build_left_it_is_seen(folder, capsys, what):
    assert build_nav.main([]) == 0
    OTHER[what](folder.path)
    before = {p: p.read_bytes() for p in folder.path.iterdir() if p.is_file()}
    capsys.readouterr()
    assert build_nav.executor_sha256() is None and build_nav.main(["--check"]) == 1 and len(folder.calls) == 1
    assert before == {p: p.read_bytes() for p in folder.path.iterdir() if p.is_file()}
    said = {"exe": "nav_own.exe", "no_exe": "nav_own.exe", "no_source": "WowHelperNav.cs", "other_name": "nav_other.exe"}
    text = capsys.readouterr().out
    assert said.get(what, what if what.endswith(".cs") else "") in text and "nav_rec.exe" not in text


def test_the_second_name_counts_for_the_check(folder, capsys):
    assert build_nav.main([]) == 0
    folder.rec.write_bytes(b"program 0")
    assert build_nav.main(["--check"]) == 1 and "nav_rec.exe" in capsys.readouterr().out
    assert build_nav.executor_sha256() == sha(folder.exe)       # it is not the program that walks


@pytest.mark.parametrize("what", ["WowHelper.cs", "WowHelperNav.cs", "no_exe", "other_name"])
def test_its_own_files_are_made_again_without_force(folder, what):
    assert build_nav.main([]) == 0
    OTHER[what](folder.path)
    exe = folder.path / "nav_other.exe" if what == "other_name" else folder.exe
    assert build_nav.main([]) == 0 and exe.read_bytes() == folder.rec.read_bytes() == b"program 2"
    assert build_nav.main(["--check"]) == 0 and build_nav.executor_sha256() == sha(exe)


@pytest.mark.parametrize("what", ["exe", "no_record"])
def test_files_that_it_did_not_make_need_force(folder, capsys, what):
    assert build_nav.main([]) == 0
    OTHER[what](folder.path)
    old = folder.exe.read_bytes()
    capsys.readouterr()
    assert build_nav.main([]) == 1 and folder.exe.read_bytes() == old and len(folder.calls) == 1
    assert "--force" in capsys.readouterr().out
    assert build_nav.main(["--force"]) == 0 and build_nav.main(["--check"]) == 0


def test_another_folder_leaves_the_record_alone(folder, tmp_path):
    assert build_nav.main([]) == 0
    old = (folder.path / build_nav.RECORD).read_bytes()
    out = tmp_path / "out"
    assert build_nav.main(["--out", str(out)]) == 0 and sorted(p.name for p in out.iterdir()) == ["nav_own.exe", "nav_rec.exe"]
    assert (folder.path / build_nav.RECORD).read_bytes() == old and build_nav.main(["--check"]) == 0


def test_a_failed_compilation_changes_nothing(folder, capsys):
    for p in (folder.exe, folder.rec):
        p.write_bytes(b"old")
    names = folder.names()
    folder.compiler.code = 1
    assert build_nav.main(["--force"]) == 1
    assert folder.exe.read_bytes() == folder.rec.read_bytes() == b"old" and folder.names() == names
    assert "error CS1002" in capsys.readouterr().out


@pytest.mark.skipif(os.name != "nt", reason="Windows locks the file of a running program")
def test_a_program_in_use_is_left_alone(folder, capsys):
    for p in (folder.exe, folder.rec):
        p.write_bytes(b"old")
    os.chmod(folder.rec, 0o444)             # Windows answers the same way for a running program
    try:
        assert build_nav.main(["--force"]) == 1 and not folder.calls
        assert str(folder.rec) in capsys.readouterr().out and folder.exe.read_bytes() == b"old"
    finally:
        os.chmod(folder.rec, 0o666)


@pytest.mark.parametrize("exe", [None, "", "nav_rec.exe", "../nav_own.exe", "nav own.exe", "nav_own", 5])
def test_refuses_a_name_that_is_not_one_program_name(folder, capsys, exe):
    (folder.path / "data/nav/config.json").write_text(json.dumps({"exe": exe}), "ascii")
    names = folder.names()
    assert build_nav.main([]) == 1 and not folder.calls and folder.names() == names
    assert "config.json" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["csc.exe", "WowHelperNav.cs"])
def test_says_what_is_missing(folder, capsys, name):
    os.remove(folder.path / name)
    assert build_nav.main([]) == 1 and not folder.calls
    assert name in capsys.readouterr().out


def test_wrong_call():
    with pytest.raises(SystemExit) as e:
        build_nav.main(["--run"])
    assert e.value.code == 2


@pytest.mark.skipif(not os.path.isfile(check_env.CSC), reason="no C# compiler here")
def test_the_real_sources_compile(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(build_nav.navhome, "settings", lambda folder=None: {"exe": "nav_compile_test.exe"})
    assert build_nav.main(["--out", str(tmp_path / "with a blank")]) == 0, capsys.readouterr().out
    made = [(tmp_path / "with a blank" / n).read_bytes() for n in ("nav_compile_test.exe", "nav_rec.exe")]
    assert made[0] == made[1] and made[0][:2] == b"MZ" and len(made[0]) > 100000
    assert sorted(p.name for p in (tmp_path / "with a blank").iterdir()) == ["nav_compile_test.exe", "nav_rec.exe"]
