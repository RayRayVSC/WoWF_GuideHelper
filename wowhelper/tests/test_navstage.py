"""All maps and menu markers are private fixtures. No live process is started."""
import io
from pathlib import Path
from types import SimpleNamespace
import time

import pytest

from test_refresh_budget import configured, no_full, route_status, trip
import navhud_samples
import navmap
import navmenu
import navsnap
import navsnap_delta
import navstage


def block_native(monkeypatch):
    monkeypatch.setattr(navmap.NavMap, "load_build_cache", no_full)
    monkeypatch.setattr(navmap.NavMap, "save_build_cache", no_full)


def advance():
    return navstage.refresh(configured(), {}, lambda: True, lambda line: None)


def test_advance_never_opens_native_and_honors_new_water(trip, monkeypatch):
    block_native(monkeypatch)
    assert advance() == "current"
    trip.log_water([(60, 50, 2.5)], "swim", "prior order")
    assert advance() == "published"
    folder, meta, error = navsnap.current(trip)
    assert error is None and navsnap.verify_all(folder, meta) is None
    assert advance() == "current"
    m = configured()
    navsnap.enable(m, lambda _: None, m.dir)
    m.ensure()
    assert navsnap.attached(m) and route_status(m) == [False, True]
    assert not Path(navsnap._lock_path(m)).exists()


@pytest.mark.parametrize("when", ["cancel", "road", "pointer", "memory", "checkpoint"])
def test_last_minute_change_keeps_previous_publication(trip, monkeypatch, when):
    block_native(monkeypatch)
    trip.log_water([(60, 50, 2.5)], "swim", "prior order")
    before = navsnap._pointer_contents(trip)
    write = navsnap.write_snapshot
    allowed = [True]
    writes = []
    def change(*args, **kwargs):
        new = write(*args, **kwargs)
        writes.append(new["_name"])
        if when == "cancel":
            allowed[0] = False
        elif when == "road":
            trip.log_water([(60, 65, 2.5)], "swim", "fresh observation")
        elif when == "pointer":
            monkeypatch.setattr(navsnap, "_pointer_contents", lambda m: b"other publication")
        elif when == "memory":
            monkeypatch.setattr(navsnap, "_free_gb", lambda: 2.8)
        elif when == "checkpoint":
            monkeypatch.setattr(navsnap, "cache_stat", lambda m: None)
        return new
    monkeypatch.setattr(navsnap, "write_snapshot", change)
    assert navstage.refresh(configured(), {}, lambda: allowed[0], lambda line: None) == "changed before publish"
    folder = Path(navsnap.cache_dir(trip))
    assert (folder/navsnap.POINTER).read_bytes() == before
    assert len(writes) == 1 and not (folder/writes[0]).exists()
    assert not (folder/(writes[0]+".publish")).exists()
    assert not Path(navsnap._lock_path(trip)).exists()


@pytest.mark.parametrize("case", ["low", "unknown", "threshold", "old_format", "missing_builder",
                                  "full", "disabled", "rival", "busy", "missing", "wrong_map", "stop"])
def test_ineligible_preflight_does_not_deserialize(trip, monkeypatch, case):
    block_native(monkeypatch)
    trip.log_water([(60, 50, 2.5)], "swim", "prior order")
    before = navsnap._pointer_contents(trip)
    monkeypatch.setattr(navsnap_delta, "read_base", no_full)
    options = {}
    m = configured()
    if case in ("low", "unknown"):
        monkeypatch.setattr(navsnap, "_free_gb", lambda: 2.8 if case == "low" else None)
    if case == "threshold":
        options["compact_learn_min_free_gb"] = 45.
    if case == "old_format":
        monkeypatch.setattr(navsnap, "_snapshot_for_order", lambda *a: ("test", {"format": 3}, "old"))
    if case == "missing_builder":
        (Path(navsnap.current(m)[0])/navsnap_delta.FILENAME).unlink()
    if case == "missing":
        monkeypatch.setattr(navsnap, "_snapshot_for_order", lambda *a: (None, None, "missing"))
    if case == "full":
        monkeypatch.setenv("NAVMAP_FULL_BUILD", "1")
    if case == "disabled":
        monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "0")
    if case == "rival":
        monkeypatch.setattr(navsnap, "rivals", lambda *a, **kw: [(99, 1, "fixture")])
    if case == "busy":
        monkeypatch.setattr(navsnap, "take_lock", lambda *a: False)
        monkeypatch.setattr(navsnap, "release_lock", no_full)
    if case == "wrong_map":
        m.mapid = 1455
    assert navstage.refresh(m, options, lambda: case != "stop", lambda _: None) in (
        "not available", "no mapped base", "memory", "busy")
    assert navsnap._pointer_contents(trip) == before


@pytest.mark.parametrize("change", ["none", "two", "gap", "off", "not_menu", "dead", "foreign"])
def test_menu_only_stages_a_long_confirmed_order(tmp_path, monkeypatch, change):
    logs = tmp_path/"logs"
    logs.mkdir()
    monkeypatch.setattr(navstage, "APP", tmp_path)
    monkeypatch.setattr(navstage, "LOGS", logs)
    cmd = ["bash", "/test/navgo_wait.sh", "visit_2879.txt", "visit", "2879"]
    env = dict(NAVDRIVE_MENU_HANDOFF="1", NAVDRIVE_COMPACT_MAP="on", NAVDRIVE_INCREMENTAL_SNAPSHOT="1",
               NAVGO_MENU_CANCEL_FILE=str(logs/("menu_cancel_"+"a"*32+".flag")))
    if change == "two":
        env["NAVGO_WAIT_READS"] = "2"
    if change == "gap":
        env["NAVGO_WAIT_GAP"] = "0.5"
    if change == "off":
        env["NAVDRIVE_INCREMENTAL_SNAPSHOT"] = "0"
    if change == "not_menu":
        cmd[1] = "route.sh"
    if change == "foreign":
        env["NAVGO_MENU_CANCEL_FILE"] = str(tmp_path/"foreign")
    calls = []
    def spawn(*a, **kw):
        calls.append(a[0])
        return SimpleNamespace(pid=111, poll=lambda: 1 if change == "dead" else None)
    monkeypatch.setattr(navstage.subprocess, "Popen", spawn)
    proc = navmenu.Launcher().start(cmd, tmp_path/"stdout", str(tmp_path), env)
    assert proc.pid == 111 and calls[0] == cmd
    assert len(calls) == (2 if change == "none" else 1)
    if len(calls) == 2:
        assert Path(calls[1][2]).name == "navstage.py" and calls[1][4] == "111"


def test_worker_failure_cannot_lose_the_started_shell(tmp_path, monkeypatch):
    shell = SimpleNamespace(pid=177)
    monkeypatch.setattr(navmenu.subprocess, "Popen", lambda *a, **kw: shell)
    def fail(*args):
        raise OSError("optional preparation unavailable")
    monkeypatch.setattr(navstage, "start", fail)
    assert navmenu.Launcher().start([], tmp_path/"out", str(tmp_path), {"NAVGO_MENU_CANCEL_FILE":"x"}) is shell


def test_bound_to_this_order_only(tmp_path, monkeypatch):
    menu = tmp_path/"data/npcmenu"
    menu.mkdir(parents=True)
    monkeypatch.setattr(navstage, "APP", tmp_path)
    monkeypatch.setattr(navstage, "LOGS", tmp_path)
    owner = menu/"menu_live.lock"
    owner.write_bytes(b"101 active")
    log, stop = tmp_path/"order.txt", tmp_path/"cancel"
    shell = SimpleNamespace(is_running=lambda: True)
    def active():
        return navstage.active(101, shell, log, stop, time.monotonic()+1)
    assert active()
    for flag in (stop, log, tmp_path/"nav_blind.flag", tmp_path/"nav_stop.flag", menu/"ROUND_RUNNING"):
        flag.touch()
        assert not active()
        flag.unlink()
    assert not navstage.active(101, shell, log, stop, time.monotonic()-1)
    assert not navstage.active(102, shell, log, stop, time.monotonic()+1)
    shell.is_running = lambda: False
    assert not active()


def test_acquisition_timestamp_comes_before_slow_capture():
    now = [1797039434000]
    buf = io.BytesIO()
    def capture():
        now[0] += 6700
        return b"hud result=ok focus=-\n"
    assert navhud_samples.serve([b"read\n"], buf, 1., capture, stamp=lambda: now[0]) == 0
    assert buf.getvalue() == b"1797039434000 hud result=ok focus=-\n"
