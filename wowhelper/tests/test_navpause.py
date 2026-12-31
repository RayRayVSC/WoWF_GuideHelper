"""Offline only: fake menu, local trace files and simulated phases. No game lock or command."""
from pathlib import Path
import os
import sys
import time
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import navmenu
import navmenu_report as adapter
import navpause as p


def make(tmp_path):
    return p.Pauses(tmp_path/p.LIST_NAME, 1797337686.273799, "Dungar 352", 1453, "dungar")


def lines(path):
    return [s for s in path.read_text("utf-8").splitlines() if s.startswith("- [ ]")]


@pytest.mark.parametrize("at", [0., 19.999, 20.])
def test_strict_limit(tmp_path, at):
    state = make(tmp_path)
    state.check(at)
    state.finish(at)
    assert not state.output.exists()


@pytest.mark.parametrize("phase", ["precheck", "loading", "planning", "transfer", "interact",
                                  "aborting", "leg gap", "after result", "tram", "waiting for lock"])
def test_report_before_end_and_once(tmp_path, phase):
    state = make(tmp_path)
    state.phase = phase
    state.position(.2, 63.058, 33.2528)
    state.log = "menu_visit_352_1215_202806.txt"
    state.check(20.001)
    first, = lines(state.output)
    assert all(value in first for value in ("352", "1453", "63.0580,33.2528", phase, "20.001", state.log))
    for sec in (21, 32, 41, 52, 110):
        state.phase = "another step"
        state.position(sec, 63.058, 33.2528)
        state.check(sec)
    active, = lines(state.output)
    assert "S1" in active and phase in active and "110.000" in active
    state.finish(120)
    state.finish(211)
    last, = lines(state.output)
    assert "120.000" in last and "S1" in last and phase in last and "another step" in last


def test_continuous_gap_through_phases(tmp_path):
    state = make(tmp_path)
    state.position(0, 60, 11)
    for t in range(19):
        state.phase = str(t)
        state.check(t)
    state.position(21.2, 60.01, 11)
    state.position(30, 60.01, 11)
    state.position(41.2, 60.02, 11)
    state.finish(63)
    a, b = lines(state.output)
    assert "21.200" in a and "21.800" in b
    assert "dungar-01" in a and "dungar-02" in b


def test_repeated_trips_and_manual_edits(tmp_path):
    one = make(tmp_path)
    one.check(29)
    original = one.output.read_bytes().replace(b"[ ]", b"[x]") + b"\nkeep this comment\n"
    one.output.write_bytes(original)
    one.finish(31)
    assert one.output.read_bytes() == original
    second = p.Pauses(one.output, one.start+65, "Bank", 1455)
    second.finish(44)
    assert one.output.read_bytes().startswith(original)
    assert "1455" in lines(one.output)[0]


def test_map_change_same_coordinates(tmp_path):
    state = make(tmp_path)
    state.position(0, 61., 52., 1453)
    state.position(15, 61., 52., 1455)
    state.finish(35)
    assert not state.output.exists()


def test_running_longer_than_threshold(tmp_path):
    state = make(tmp_path)
    for i in range(241):
        state.position(i, 62+.001*i, 50.)
        state.check(i)
    state.finish(246)
    assert not state.output.exists()


def test_trace_reader_new_files_only_and_partial_rows(tmp_path):
    trace = tmp_path/"walk2_99.csv"
    trace.write_bytes(b"ms,x,y,speed\n0,51.2,38.5,0\n200,51.2,38.6")
    born = getattr(trace.stat(), "st_birthtime", trace.stat().st_ctime)
    monitor = p.Traces(tmp_path, born+.001)
    assert not monitor.frames(22)
    monitor = p.Traces(tmp_path, born)
    first, = monitor.frames(1)
    assert first[2:4] == (51.2,38.5)
    with trace.open("ab") as out:
        out.write(b",8\n260,51.2,38.5,0\n270,,,0\n310,nan,44,7\n")
    new = monitor.frames(2)
    assert [x[2:4] for x in new] == [(51.2,38.6),(51.2,38.5)]
    assert not monitor.frames(3)


def test_one_trace_frozen_then_resumes_then_another(tmp_path):
    f = tmp_path/"walk2_11.csv"
    f.write_bytes(b"ms,x,y,facing,speed\n0,51,38,0,0\n21000,51,38,90,7\n24000,51.1,38,90,7\n")
    born = getattr(f.stat(), "st_birthtime", f.stat().st_ctime)
    worker = p.Monitor(tmp_path, tmp_path/p.LIST_NAME, born, "Tram", 1453)
    worker.traces.start = born
    worker.note(phase="tram", log="a.txt")
    worker.tick(24)
    worker.note(phase="platform", log="b.txt")
    worker.tick(46, final=True)
    a,b = lines(worker.state.output)
    assert "24.000" in a and f.name in a and "22.000" in b and "platform" in b


def test_hudlog_invalid_data_and_route_change(tmp_path):
    f = tmp_path/"hudlog_1.csv"
    f.write_bytes(b"ms,ok,x,y,mapid\n1,1,60,50,1453\n100,0,61,50,1453\n200,1,60,50,1455\n")
    t = p.Traces(tmp_path,time.time()-1)
    assert [r[-1] for r in t.frames(3)] == [1453,1455]


def test_background_thread_retries_and_does_not_touch_game(tmp_path, monkeypatch):
    path = tmp_path/p.LIST_NAME
    worker = p.Monitor(tmp_path, path, time.time()-21, "D", 1453)
    original = p.update_list
    failures = []
    def sometimes(*args):
        if not failures:
            failures.append(1)
            raise PermissionError("locked")
        return original(*args)
    monkeypatch.setattr(p, "update_list", sometimes)
    worker.start()
    try:
        deadline = time.monotonic()+5
        while not path.exists() and time.monotonic()<deadline:
            time.sleep(.05)
        assert len(lines(path)) == 1
        assert (tmp_path/"menu_pause_errors.log").is_file()
    finally:
        worker.stop()
    assert not worker.worker.is_alive() and len(lines(path)) == 1


@pytest.mark.skipif(not os.environ.get("PAUSE_REALTIME"), reason="real clock test")
def test_unscaled_wait(tmp_path):
    path = tmp_path/p.LIST_NAME
    worker = p.Monitor(tmp_path, path, time.time(), "Live clock stub", 1455)
    worker.note(phase="travelling", xy=(63.0580,33.2528))
    started = time.monotonic()
    worker.start()
    try:
        while time.monotonic()-started < 24 and not path.exists():
            time.sleep(.03)
        sec = time.monotonic()-started
        assert 20 < sec < 24 and len(lines(path)) == 1
        print("first report", round(sec,3), "seconds")
        worker.note(phase="finishing")
        time.sleep(1.)
    finally:
        worker.stop()
    assert "finishing" in lines(path)[0] and len(lines(path)) == 1


@pytest.fixture
def menu(tmp_path, monkeypatch):
    mock_wh = tmp_path/"wowhelper"
    logs = tmp_path/"logs"/"nav2"
    logs.mkdir(parents=True)
    paths = navmenu.Paths(wowhelper=str(mock_wh), logs=str(logs))
    ui = navmenu.UiText(str(HERE/"data/npcmenu/ui_text.tsv"))
    m = adapter.ReportingMenu(SimpleNamespace(config={}), ui, None, out=lambda s:None,
                              live=True, paths=paths, proc_lister=lambda:[])
    monkeypatch.setattr(navmenu.Menu, "_take_lock", lambda self:"mock lock")
    monkeypatch.setattr(navmenu.Menu, "_release_mutex", lambda self:None)
    monkeypatch.setattr(navmenu.Menu, "_record_departure", lambda *a:None)
    monkeypatch.setattr(navmenu.Menu, "_live_gate", lambda self,n:self._take_lock())
    monkeypatch.setattr(p.Monitor, "start", lambda self:self)
    monkeypatch.setattr(p.Monitor, "stop", lambda self:self.tick(77., final=True))
    return m


def test_menu_trace_precheck_live_status_and_background_cleanup(menu, monkeypatch):
    npc = SimpleNamespace(name="Dungar", npc_id="352", map_id="1453")
    menu._owner_key_t = time.time()
    assert menu._live_gate(npc) == "mock lock"
    monitor = menu._pauses
    log = "menu_visit_352_1215_202806.txt"
    menu._record_departure(npc, "visit", log)
    text = ("2026-12-15 20:28:09 campaign start on map 1453: 238 targets\n"
            "2026-12-15 20:28:09 position from hud (campaign start): 63.0580,33.2528 facing 267\n"
            "2026-12-15 20:28:21 compact map: rebuilding changed observations from the mapped graph\n")
    def loop(proc, path, t0, until, script):
        st = dict(abort=False, script=None, last_phase=None, last_print=None, last_status="")
        menu._show_status(text, t0, st)
        assert st["phase_key"]=="phase_loading"
        monitor.tick(20.)
        assert not monitor.state.output.exists()
        monitor.tick(20.001)
        line, = lines(monitor.state.output)
        assert "\u91cd\u7b97\u8def\u7db2" in line and "Dungar 352" in line and "63.0580,33.2528" in line and log in line
        return navmenu.WATCH_EARLY, False
    monkeypatch.setattr(menu, "_watch_loop", loop)
    assert menu.watch(None, log, time.time()) == (navmenu.WATCH_EARLY, False)
    assert menu._pauses is monitor
    menu._release_mutex()
    assert menu._pauses is None
    final, = lines(monitor.state.output)
    assert "\u6536\u5c3e" in final and "77.000" in final


def test_dry_menu_never_monitors(menu):
    menu.live = False
    menu._live_gate(SimpleNamespace(map_id=1453))
    assert not menu._pauses


def test_gate_that_returns_without_lock_never_leaks(menu, monkeypatch):
    menu._owner_key_t = time.time()-22
    monkeypatch.setattr(navmenu.Menu, "_live_gate", lambda self,n:None)
    assert not menu._live_gate(SimpleNamespace(map_id=1455))
    assert menu._pauses is None


def test_interleaved_script_watch_and_abort_keep_one_timer(menu):
    n = SimpleNamespace(name="Bank", npc_id=2461, map_id=1455)
    menu._live_gate(n)
    worker = menu._pauses
    st = dict(abort=False, script={"names":["Bank"],"kind":"travel"},
              last_phase=None, last_print=None, last_status="")
    menu._show_status("start: tram to Ironforge map 1453 pos 68.2000,31.8912", time.time(), st)
    worker.tick(20.1)
    first, = lines(worker.state.output)
    assert "Bank" in first and "68.2000" in first
    st.update(abort=True, flag_done=False)
    menu._show_status("waiting", time.time(), st)
    menu._release_mutex()
    final, = lines(worker.state.output)
    assert "77.000" in final and "Bank" in final


def test_cli_delegates_and_preserves_return_code(monkeypatch):
    saved = navmenu.Menu
    def check():
        assert navmenu.Menu is adapter.ReportingMenu
        return 75
    monkeypatch.setattr(navmenu,"main",check)
    assert adapter.main()==75 and navmenu.Menu is saved


def test_standard_menu_entry_and_dry_launch():
    assert 'navmenu_report.py" --live %*' in (HERE/"navmenu.bat").read_text("ascii")
    assert "navmenu_report" not in (HERE/"navmenu_dry.bat").read_text("ascii")


def test_notice_once_and_live_abort(menu):
    printed = []
    menu._out = printed.append
    menu._live_gate(SimpleNamespace(name="A", map_id=1453))
    mon = menu._pauses
    mon.tick(21.)
    st = dict(abort=True, flag_done=False, script=None, last_phase=None, last_print=None, last_status="")
    for _ in range(3):
        menu._show_status("", time.time(), st)
    assert "".join(printed).count(p.LIST_NAME)==1
    menu._release_mutex()


def test_empty_log_directory_is_still_a_long_preflight(tmp_path):
    path = tmp_path/p.LIST_NAME
    mon = p.Monitor(tmp_path/"absent", path, time.time(), "Preflight", None)
    mon.tick(45.)
    mon.tick(83.)
    mon.tick(88., final=True)
    msg, = lines(path)
    assert "88.000" in msg and "\u672a\u53d6\u5f97\u5ea7\u6a19" in msg


@pytest.mark.parametrize("arrival", [19.7, 20., 20.001])
def test_buffered_motion_late_to_disk(tmp_path, arrival):
    state = make(tmp_path)
    state.position(0, 22, 44)
    state.check(20.3)
    assert len(lines(state.output))==1
    state.position(arrival, 22.1, 44)
    state.finish(22.)
    assert len(lines(state.output))==int(arrival>20.)


def test_late_motion_keeps_manual_changes(tmp_path):
    state = make(tmp_path)
    state.position(0,22,44)
    state.check(21.)
    old = state.output.read_bytes().replace(b"[ ]", b"[x]")
    state.output.write_bytes(old)
    state.position(19.9, 22.1, 44)
    assert state.output.read_bytes()==old
