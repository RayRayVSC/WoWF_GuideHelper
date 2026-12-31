import io
from pathlib import Path
from types import SimpleNamespace

import pytest

import navhud_samples
import navmenu
from navmenustop import MenuStop
from test_menu_worker_stop import launch, trip


@pytest.mark.parametrize("reads", [2, 5])
def test_stop_during_gap_does_not_take_another_capture(reads):
    now, captured = [100.], []
    def capture():
        captured.append(now[0])
        return b"hud result=ok"
    def sleep(delay):
        now[0] += delay
    output = io.BytesIO()
    rc = navhud_samples.serve([b"read\n"]*reads, output, 1.0, capture, lambda: now[0], sleep,
                              lambda: now[0] > 100.05)
    assert rc == 130 and captured == [100.] and now[0] <= 100.21
    assert output.getvalue() == b"hud result=ok\n"


@pytest.mark.parametrize("answer", [True, False])
def test_ctrl_c_creates_order_marker_without_consuming_an_answer(tmp_path, answer):
    ui = navmenu.UiText(str(Path(navmenu.__file__).parent/"data/npcmenu/ui_text.tsv"))
    m = navmenu.Menu(SimpleNamespace(config={}), ui, navmenu.ScriptedKeys(["y" if answer else "n"]),
                     out=lambda _: None, paths=SimpleNamespace(logs=str(tmp_path),wowhelper=str(tmp_path)), live=True)
    flag, marker = tmp_path/"nav_stop.flag", tmp_path/"this_order"
    st = {"abort":False}
    proc = SimpleNamespace(_navmenu_cancel_file=str(marker))
    m._on_ctrl_c(proc, str(tmp_path/"order.log"), str(flag), st)
    assert st["abort"] and marker.exists() and flag.exists()
    assert m.keys.tokens == ["y" if answer else "n"]


def test_driver_handoff_checks_only_current_order_marker_and_latches_it(tmp_path, monkeypatch):
    private = tmp_path/"order_this.flag"
    monkeypatch.setenv("NAVGO_MENU_CANCEL_FILE", str(private))
    stop = MenuStop(str(tmp_path/"nav_stop.flag"), RuntimeError)
    (tmp_path/"order_older.flag").touch()
    assert not stop.requested()
    private.touch()
    with pytest.raises(RuntimeError, match="order_this"):
        stop.check()
    private.unlink()
    assert stop.requested()


@pytest.mark.parametrize("command", ["visit", "go"])
def test_private_request_between_guard_and_native_dispatch(trip, monkeypatch, command):
    _, executor, shared, _, sent, jobs = trip
    private = shared.with_name("this_order.flag")
    monkeypatch.setenv("NAVGO_MENU_CANCEL_FILE", str(private))
    dispatch = executor._run
    def at_boundary(*args, **kwargs):
        private.touch()
        return dispatch(*args, **kwargs)
    monkeypatch.setattr(executor, "_run", at_boundary)
    assert launch(command, trip, monkeypatch, "ready") == 130
    assert private.exists() and not shared.exists()
    assert not sent and not jobs
