from pathlib import Path
import subprocess

import pytest

import navgo_capture


HUD = "navchar:12345;hud"
FPS = "navchar:12345;fpstest:1"


@pytest.fixture(autouse=True)
def settings_name_a_character(monkeypatch):
    monkeypatch.setattr(navgo_capture.navhome, "char_number", lambda: "12345")


@pytest.mark.parametrize("args", [[], ["out"], ["out", HUD, "extra"],
                                  ["out", HUD + ";walk2"], ["out", "navchar:1;hud"],
                                  ["out", "navchar:12345;fpstest:2"], ["out", " hud"]])
def test_only_uses_the_two_owned_read_commands(monkeypatch, tmp_path, args):
    monkeypatch.setenv("NAVGO_MENU_CANCEL_FILE", str(tmp_path / "this_order"))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("unexpected launch"))
    assert navgo_capture.main(args) == 9


def test_settings_without_a_character_never_launch(monkeypatch, tmp_path, capsys):
    def nobody():
        raise navgo_capture.navhome.NotSet("prefix_steps names no character")
    monkeypatch.setenv("NAVGO_MENU_CANCEL_FILE", str(tmp_path / "this_order"))
    monkeypatch.setattr(navgo_capture.navhome, "char_number", nobody)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("unexpected launch"))
    assert navgo_capture.main(["out", HUD]) == 9
    assert capsys.readouterr().out == "navgo: REFUSED: prefix_steps names no character; nothing was sent\n"


def test_missing_or_already_cancelled_order_never_launches(monkeypatch, tmp_path):
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("unexpected launch"))
    monkeypatch.delenv("NAVGO_MENU_CANCEL_FILE", raising=False)
    assert navgo_capture.main(["out", HUD]) == 9
    marker = tmp_path / "this_order"
    marker.touch()
    monkeypatch.setenv("NAVGO_MENU_CANCEL_FILE", str(marker))
    assert navgo_capture.main(["out", HUD]) == 130


@pytest.mark.parametrize("operation", [HUD, FPS])
@pytest.mark.parametrize("cancel", [False, True])
def test_preserves_argv_and_waits_for_owned_handle(monkeypatch, tmp_path, operation, cancel):
    marker = tmp_path / "this_order"
    monkeypatch.setenv("NAVGO_MENU_CANCEL_FILE", str(marker))
    (tmp_path / "other_order").touch()
    events = []

    class Probe:
        def __init__(self, argv, **pipes):
            assert argv == [str(Path(navgo_capture.__file__).with_name("nav_rec.exe")), "out dir", operation]
            assert pipes == dict(stdin=subprocess.DEVNULL, stderr=subprocess.STDOUT)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            events.append("closed")

        def kill(self):
            events.append("kill")

        def wait(self, timeout=None):
            if timeout is None:
                assert events[-1] == "kill"
                events.append("reaped")
                return 1
            if not events:
                events.append("waiting")
                if cancel:
                    marker.touch()
                raise subprocess.TimeoutExpired("fake", timeout)
            return 17

    monkeypatch.setattr(subprocess, "Popen", Probe)
    assert navgo_capture.main(["out dir", operation]) == (130 if cancel else 17)
    assert events == (["waiting", "kill", "reaped", "closed"] if cancel else ["waiting", "closed"])
