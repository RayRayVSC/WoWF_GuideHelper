"""Replay consecutive departures with private roads and the recorded Stormwind memory readings."""
import os
import json
from pathlib import Path
import subprocess
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navsnap
import navsnap_delta
import navsnap_jobs
import navmap
import navdrive


def road():
    m = navmap.NavMap(1453, scale=(2., 2.))
    m.build_cache_autosave = False
    return m


def configured():
    m = road()
    navdrive.Driver(m, None, lambda line: None, {}, m.dir)
    return m


def route_status(m):
    return [m.plan((52., y), (69., y), explore=False).ok for y in (50., 65.)]


def local_settings(tmp_path, monkeypatch):
    assert Path(navsnap.__file__).resolve().parent == Path(__file__).resolve().parents[1]
    monkeypatch.setattr(navmap, "NAVROOT", str(tmp_path))
    monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "1")
    monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF", "1")
    monkeypatch.delenv("NAVMAP_FULL_BUILD", raising=False)
    monkeypatch.setattr(navsnap, "rivals", lambda *a, **kw: [])
    monkeypatch.setattr(navsnap, "_lower_priority", lambda: None)
    monkeypatch.setattr(navsnap, "walk_in_progress", lambda: False)
    monkeypatch.setattr(navsnap.MemWatch, "start", lambda self: self)
    monkeypatch.setattr(navsnap, "_free_gb", lambda: 33.9)
    native_stat = navsnap.cache_stat
    def city_stat(m):
        stat = native_stat(m)
        return [navsnap.STORMWIND_CACHE_BYTES, stat[1]] if stat else None
    monkeypatch.setattr(navsnap, "cache_stat", city_stat)
    def context(*args, **kwargs):
        m = road()
        return m, None, lambda line: None, {}, m.dir, None
    monkeypatch.setattr(navdrive, "make_context", context)


@pytest.fixture
def trip(tmp_path, monkeypatch):
    local_settings(tmp_path, monkeypatch)
    m = configured()
    for y in (50., 65.):
        m.log_walked("exec:road%d" % y, [(10+i, 50+i*.5, y, "0x20007") for i in range(44)])
    keys, attrs = set(vars(m)), navsnap.pre_attrs(m)
    m.build()
    m.save_build_cache()
    navsnap.write_snapshot(m, keys, attrs, navsnap.cache_stat(m), say=lambda line: None)
    return m


def ended_parent():
    with subprocess.Popen([sys.executable, "-B", "-c", "pass"]) as parent:
        assert parent.wait(10) == 0
        return parent.pid


def refresh(parent, log, **kwargs):
    cfg = dict(compact_learn_mem_wait_s=0, _rival_fn=lambda excluded: [])
    cfg.update(kwargs)
    return navsnap.learn(1453, after_pid=parent, cfg_over=cfg, say=log.append)


def no_full(*args, **kwargs):
    pytest.fail("opened a full checkpoint at less than its startup budget")


def test_refresh_between_two_departures_at_recorded_headroom(trip, monkeypatch):
    parent = ended_parent()
    first = configured()
    navsnap.enable(first, lambda line: None, first.dir)
    first.ensure()
    assert navsnap.attached(first) and route_status(first) == [True, True]
    first.log_water([(60, 50, 2.5)], "swim", "first trip")
    queued = []
    def schedule(m, directory):
        queued.append(directory)
        return parent
    monkeypatch.setattr(navsnap, "spawn_learner", schedule)
    monkeypatch.setattr(navmap.NavMap, "save_build_cache", no_full)
    monkeypatch.setattr(navmap.NavMap, "load_build_cache", no_full)
    assert "background learner started" in navsnap.after_order(first, checkpoint_full=False)
    assert queued == [first.dir]
    log = []
    assert refresh(parent, log) == 0, log
    folder, meta, error = navsnap.current(first)
    assert error is None and meta["learner"]["mapped_builder"] and navsnap.verify_all(folder, meta) is None
    assert not Path(navsnap._lock_path(first)).exists()
    second = configured()
    navsnap.enable(second, lambda line: None, second.dir)
    second.ensure()
    assert navsnap.attached(second) and route_status(second) == [False, True]


@pytest.mark.parametrize("mode", ["low", "unknown", "owner_minimum", "forced", "feature_off", "missing", "damaged"])
def test_cannot_fall_back_to_a_full_build_below_budget(trip, monkeypatch, mode):
    trip.log_water([(60, 50, 2.5)], "swim", "first trip")
    folder = navsnap.current(trip)[0]
    options = {}
    if mode in ("low", "unknown"):
        monkeypatch.setattr(navsnap, "_free_gb", lambda: 2.8 if mode == "low" else None)
    if mode == "owner_minimum":
        options["compact_learn_min_free_gb"] = 45
    if mode == "feature_off":
        monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "0")
    if mode == "forced":
        monkeypatch.setenv("NAVMAP_FULL_BUILD", "1")
    if mode == "missing":
        (Path(folder)/navsnap_delta.FILENAME).unlink()
    if mode == "damaged":
        with (Path(folder)/navsnap_delta.FILENAME).open("r+b") as file:
            file.seek(-2, os.SEEK_END)
            file.write(b"xx")
    if mode != "damaged":
        monkeypatch.setattr(navsnap_delta, "read_base", no_full)
    monkeypatch.setattr(navmap.NavMap, "load_build_cache", no_full)
    assert refresh(ended_parent(), [], **options) == 3
    assert navsnap.current(trip)[0] == folder and not Path(navsnap._lock_path(trip)).exists()


def test_graph_without_common_prefix_cannot_expand_all_edges(trip, monkeypatch):
    trip.log_water([(60, 50, 2.5)], "swim", "observation")
    folder = navsnap.current(trip)[0]
    checked = []
    def incompatible(self, nodes):
        checked.append(len(nodes["gx"]))
        return None
    monkeypatch.setattr(navmap.NavMap, "_graph_prefix", incompatible)
    monkeypatch.setattr(navsnap_delta, "open_side_clearance", no_full)
    monkeypatch.setattr(navmap.NavMap, "load_build_cache", no_full)
    assert refresh(ended_parent(), []) == 3
    assert checked and navsnap.current(trip)[0] == folder


def test_size_estimate_and_legacy_snapshot(trip):
    folder, meta, error = navsnap.current(trip)
    assert error is None
    budget = navsnap._mapped_refresh_budget
    assert budget(trip, folder, meta, 26., 8.) == 26.
    assert budget(trip, folder, meta, 45., 8.) == 45.
    assert budget(trip, folder, dict(meta, format=3), 26., 8.) == float("inf")
    for name in (navsnap_delta.FILENAME, "small.pkl"):
        large = dict(meta, files=dict(meta["files"]))
        large["files"][name] = 16 * 2**30
        assert budget(trip, folder, large, 26., 8.) > 33.9


def test_rival_after_memory_check_defers_refresh(trip, monkeypatch):
    trip.log_water([(60, 50, 2.5)], "swim", "observation")
    monkeypatch.setattr(navsnap_delta, "read_base", no_full)
    monkeypatch.setattr(navmap.NavMap, "load_build_cache", no_full)
    assert refresh(ended_parent(), [], _rival_fn=lambda excluded: [123]) == 3


def test_memory_drops_during_file_checks(trip, monkeypatch):
    trip.log_water([(60, 50, 2.5)], "swim", "observation")
    verify = navsnap._verify_files
    def drop(*args):
        error = verify(*args)
        monkeypatch.setattr(navsnap, "_free_gb", lambda: 2.8)
        return error
    monkeypatch.setattr(navsnap, "_verify_files", drop)
    monkeypatch.setattr(navsnap_delta, "read_base", no_full)
    monkeypatch.setattr(navmap.NavMap, "load_build_cache", no_full)
    assert refresh(ended_parent(), []) == 3


def test_wait_then_full_when_sufficient_memory_returns(trip, monkeypatch):
    trip.log_water([(60, 50, 2.5)], "swim", "observation")
    member = Path(navsnap.current(trip)[0]) / navsnap_delta.FILENAME
    with member.open("r+b") as file:
        file.seek(-2, os.SEEK_END)
        file.write(b"xx")
    waits, loads = [], []
    class Clock:
        def __getattr__(self, name):
            return getattr(time, name)
        def sleep(self, seconds):
            assert not Path(navsnap._lock_path(trip)).exists()
            waits.append(seconds)
            monkeypatch.setattr(navsnap, "_free_gb", lambda: 43.)
    monkeypatch.setattr(navsnap, "time", Clock())
    normal = navmap.NavMap.load_build_cache
    def full(self, *args, **kwargs):
        assert navsnap._free_gb() == 43.
        loads.append(True)
        return normal(self, *args, **kwargs)
    monkeypatch.setattr(navmap.NavMap, "load_build_cache", full)
    assert refresh(ended_parent(), [], compact_learn_mem_wait_s=900) == 0
    assert waits == [30.] and loads == [True]
    assert not navsnap.current(trip)[1]["learner"]["mapped_builder"]


def departed_process(root, action, owner):
    run = subprocess.run([sys.executable, "-B", __file__, str(root), action, str(owner)],
                         check=True, capture_output=True, text=True, timeout=30)
    return json.loads(run.stdout.splitlines()[-1])


def test_job_queue_between_fresh_departure_processes(trip, tmp_path, monkeypatch):
    one = departed_process(tmp_path, "first", os.getpid())
    assert one["routes"] == [True, True]
    started = time.perf_counter()
    def process(parent, born, incremental, full):
        assert parent == one["pid"] and born > 0 and incremental == 1 and full == 0
        return refresh(parent, [], parent_born=born)
    monkeypatch.setattr(navmap.NavMap, "load_build_cache", no_full)
    assert navsnap_jobs.run(navsnap.cache_dir(trip), one["token"], process, lambda: None) == 0
    elapsed = time.perf_counter() - started
    two = departed_process(tmp_path, "second", os.getpid())
    assert two["routes"] == [False, True] and two["pid"] != one["pid"]
    print("private refresh %.4f s; second process map and route %.4f s" % (elapsed, two["elapsed"]))


if __name__ == "__main__":
    with pytest.MonkeyPatch.context() as patch:
        local_settings(Path(sys.argv[1]), patch)
        patch.setattr(navmap.NavMap, "load_build_cache", no_full)
        m = configured()
        started = time.perf_counter()
        navsnap.enable(m, lambda line: None, m.dir)
        m.ensure()
        assert navsnap.attached(m)
        result = {"pid": os.getpid(), "routes": route_status(m)}
        result["elapsed"] = time.perf_counter() - started
        if sys.argv[2] == "first":
            def use_coordinator(m, directory, token):
                result["token"] = token
                return int(sys.argv[3])
            patch.setattr(navsnap, "_launch_learner", use_coordinator)
            m.log_water([(60, 50, 2.5)], "swim", "first trip")
            assert "background learner started" in navsnap.after_order(m, checkpoint_full=False)
        print(json.dumps(result))
