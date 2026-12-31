"""Small-map tests through the driver's context builder, without an executor."""
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navdrive
import navmap
import navsnap


def tiny_context(root, monkeypatch, driver=navdrive):
    monkeypatch.setattr(navmap, "NAVROOT", str(root))
    root.mkdir()
    (root / "scales.tsv").write_bytes(b"map\tsx\tsy\tnote\n9922\t2\t2\tsynthetic\n")
    folder = root / "9922"
    folder.mkdir()
    rows = []
    for segment, xs in enumerate((range(100, 151), range(150, 99, -1))):
        for i, x in enumerate(xs):
            rows.append(["seed:test:%d" % segment, 1000 + segment * 20 + i * .15, x / 2, 50, "test", 0])
    navmap.write_tsv(str(folder / "seed.tsv"), ["seg", "t", "x", "y", "session", "in"], rows)
    monkeypatch.setattr(driver, "load_config", lambda: {})
    return SimpleNamespace(cmd="visit", map=9922, sim=None, dry_run=True, from_=None)


def route_bytes(m, path):
    start, end = (53, 50), (72, 50)
    plan = m.plan(start, end, explore=False)
    assert plan.ok and plan.points, plan.reason
    navmap.write_route(str(path), m.mapid, m.sx, m.sy, plan.points)
    return path.read_bytes()


def test_real_context_snapshot_route(tmp_path, monkeypatch):
    args = tiny_context(tmp_path / "nav", monkeypatch)
    monkeypatch.delenv("NAVDRIVE_COMPACT_MAP", raising=False)
    full = navdrive.make_context(args, need_exec=False)[0]
    assert "_snap" not in vars(full) and "_snaplock" not in vars(full)
    full.build_cache_autosave = False
    keys, attrs, stat = set(vars(full)), navsnap.pre_attrs(full), navsnap.cache_stat(full)
    full.ensure()
    navsnap.write_snapshot(full, keys, attrs, stat, say=lambda s: None)
    expected = route_bytes(full, tmp_path / "full.txt")
    monkeypatch.setenv("NAVDRIVE_COMPACT_MAP", "on")
    compact = navdrive.make_context(args, need_exec=False)[0]
    compact.build_cache_autosave = False
    assert route_bytes(compact, tmp_path / "compact.txt") == expected
    assert navsnap.attached(compact)


def test_learner_yields_to_versioned_executors_without_menu_marker(monkeypatch):
    import psutil
    monkeypatch.setattr("safety_latch.complete_process_snapshot", lambda: None)

    names = ["nav_r32b.exe", "NAV_R33SEL2.EXE", "nav_r33_ext.exe", "nav_rec.exe", "nav_readme.exe"]
    processes = [SimpleNamespace(pid=4000 + i, info={"name": name}) for i, name in enumerate(names)]
    monkeypatch.setattr(navsnap.os, "getpid", lambda: 3999)
    monkeypatch.setattr(psutil, "process_iter", lambda attrs: processes)
    assert [r[2] for r in navsnap.rivals(include_walkers=True)] == [name.lower() for name in names[:3]]
    assert navsnap.rivals(include_walkers=False) == []


@pytest.mark.parametrize("marker", ["menu_live.lock", "ROUND_RUNNING"])
def test_new_walk_defers_learner_before_load(tmp_path, monkeypatch, marker):
    root = tmp_path / "nav"
    args = tiny_context(root, monkeypatch)
    menu = tmp_path / "data" / "npcmenu"
    menu.mkdir(parents=True)
    (menu / marker).touch()
    monkeypatch.setattr(navsnap, "HERE", str(tmp_path))
    monkeypatch.setattr(navsnap, "_lower_priority", lambda: None)
    monkeypatch.setattr(navmap.NavMap, "build", Mock(side_effect=AssertionError("loaded a map during a walk")))
    assert navsnap.learn(args.map, say=lambda s: None) == 6
    assert not (root / str(args.map) / "cache" / navsnap.LOCK).exists()


def test_new_walk_interrupts_running_learner():
    class EndWatch(Exception):
        pass

    def exit_test(code):
        assert code == 6
        raise EndWatch

    watch = navsnap.MemWatch(lambda s: None, 0, period=0, walk_check=lambda: True, exit_fn=exit_test)
    with pytest.raises(EndWatch):
        watch._run()


def test_direct_recorded_route_without_menu_marker(monkeypatch):
    import psutil
    monkeypatch.setattr("safety_latch.complete_process_snapshot", lambda: None)
    proc = SimpleNamespace(pid=939393, info={"name": "nav_r32b.exe"})
    monkeypatch.setattr(psutil, "process_iter", lambda fields: [proc])
    assert navsnap.rivals(include_walkers=True) == [(proc.pid, 0.0, "nav_r32b.exe")]
    assert navsnap.rivals(exclude=(proc.pid,), include_walkers=True) == []
    assert navsnap.rivals() == []


def test_campaign_releases_talk_holds_before_deferred_refresh():
    driver = object.__new__(navdrive.Driver)
    driver.m = Mock()
    driver.m._snap = {"attached": {"folder": "test"}}
    driver.m.build_held.return_value = True
    driver.log = Mock()
    driver._defer_rec = {}
    driver._visit_talk_hold = driver._portal_hold = 1
    assert driver.defer_force("the end of the campaign") is False
    driver.m.release_hold.assert_called_once_with()
    driver.m.ensure.assert_not_called()
    assert "_visit_talk_hold" not in vars(driver) and "_portal_hold" not in vars(driver)


@pytest.mark.parametrize("menu_handoff,expected_saves", [(True, 0), (False, 1)])
def test_full_fallback_checkpoint_at_command_exit(tmp_path, monkeypatch, menu_handoff, expected_saves):
    # A stale snapshot forced a full load on this small map. Normal orders may
    # checkpoint; after a menu visit even the compact hook must yield immediately.
    m = navmap.NavMap(9922, mapdir=str(tmp_path), scale=(2.0, 2.0))
    m._snap = {"heavy": True, "autosave0": True, "attached": False}
    m._built_here = True
    m.build_cache_autosave = False  # compact mode owns the final save
    ex = SimpleNamespace(kind="fixture", clock=time.monotonic)
    monkeypatch.setattr(navdrive, "make_context", lambda *a, **kw: (m, ex, lambda _: None, {}, m.dir, None))
    monkeypatch.setattr(navdrive.Driver, "campaign", lambda *a, **kw: {})
    monkeypatch.setattr(navsnap, "current", lambda m: (None, None, "fixture snapshot is stale"))
    monkeypatch.setattr(navsnap, "lock_holder", lambda m: None)
    saves = []
    monkeypatch.setattr(navmap.NavMap, "save_build_cache", lambda m: saves.append("save"))
    monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF", "1" if menu_handoff else "0")
    assert navdrive.main(["--dry-run", "visit", "1285"]) == 0
    assert len(saves) == expected_saves


def test_handoff_still_schedules_learning_of_a_changed_map(monkeypatch):
    messages = []
    m = SimpleNamespace(_snap={"outdir": "fixture", "log": messages.append})
    monkeypatch.setattr(navsnap, "save_after_full_load", lambda m: pytest.fail("foreground checkpoint"))
    monkeypatch.setattr(navsnap, "current", lambda m: (None, None, "observations changed"))
    learner = Mock(return_value=123)
    monkeypatch.setattr(navsnap, "spawn_learner", learner)
    assert "background learner started" in navsnap.after_order(m, checkpoint_full=False)
    learner.assert_called_once_with(m, "fixture")
