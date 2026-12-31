"""Two consecutive interactive trips on a miniature map, without a game executor."""
import sys
import time
import uuid
import weakref
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navdrive
import navmap
import navmenu
import navmenu_test as menu_fixture


@pytest.fixture
def trip(tmp_path, monkeypatch):
    m = navmap.NavMap(9952, mapdir=str(tmp_path), scale=(2.0, 2.0))
    m.log_walked("exec:first", [(i, 50 + i / 2, 50, "0x20007") for i in range(30)])
    m.build()
    m.build_cache_autosave = True
    m.save_build_cache()
    cached = Path(m.cache_path()).read_bytes()
    m.log_water([(60, 56, 2.0)], "swim", "exec:last")
    m.log_walked("exec:last", [(i + 100, 50 + i / 2, 64, "0x20007") for i in range(30)])
    m.built = False
    messages = []
    ex = SimpleNamespace(clock=time.monotonic, kind="fixture")
    monkeypatch.setattr(navdrive, "make_context",
                        lambda *a, **kw: (m, ex, messages.append, {}, m.dir, None))
    monkeypatch.setattr(navdrive.navlock, "DRIVER_MUTEX", "Local\\WoWF_TEST_" + uuid.uuid4().hex)
    monkeypatch.setenv(navdrive.safety_latch.ENV_LATCH_DIR, str(tmp_path))
    monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF", "1")
    return m, cached, messages


def test_visit_releases_hold_and_next_map_replays_the_last_leg(trip, monkeypatch):
    m, cached, messages = trip
    assert m.hold_build()
    monkeypatch.setattr(navdrive.Driver, "_campaign", lambda *a: {})
    before = m._build_gen
    assert navdrive.main(["visit", "123"]) == 0
    assert not m.build_held() and m._build_gen == before
    navmap._save_at_exit(weakref.ref(m))
    assert Path(m.cache_path()).read_bytes() == cached
    fresh = navmap.NavMap(m.mapid, mapdir=m.dir, scale=(m.sx, m.sy))
    assert fresh.build()["cache_loaded"]
    assert fresh.cls_at(60, 56) == navmap.WATER
    assert fresh.cls_at(55, 64) == navmap.VERIFIED
    full = navmap.NavMap(m.mapid, mapdir=m.dir, scale=(m.sx, m.sy))
    full.build(full=True)
    assert (fresh.cls, fresh.gx, fresh.gy, fresh.gadj) == (full.cls, full.gx, full.gy, full.gadj)


@pytest.mark.parametrize("interactive", [True, False])
def test_go_keeps_result_contract_and_only_skips_the_interactive_tail(trip, monkeypatch, interactive):
    m, cached, messages = trip
    if not interactive:
        monkeypatch.delenv("NAVDRIVE_MENU_HANDOFF")
    before = m._build_gen
    monkeypatch.setattr(navdrive.Driver, "check_start_inside", lambda *a: None)
    monkeypatch.setattr(navdrive.Driver, "refresh_pos", lambda self, why: setattr(self, "pos", (50, 50, 0)))

    def arrive(drv, *a, **kw):
        assert m.postpone_build(True)
        return "arrived", "fixture"

    monkeypatch.setattr(navdrive.Driver, "go_to", arrive)
    monkeypatch.setattr(navdrive.Driver, "restore_run", lambda *a: {"result": "ok", "state": "run"})
    monkeypatch.setattr(navdrive.Driver, "lower_own_priority", lambda self: None)
    assert navdrive.main(["go", "50", "50"]) == 0
    assert navmenu.go_final_arrived("go: arrived (fixture)\n" + "\n".join(messages))
    assert not m.build_postponed() and (m._build_gen == before) == interactive
    navmap._save_at_exit(weakref.ref(m))
    assert (Path(m.cache_path()).read_bytes() == cached) == interactive


def test_finished_visit_without_hold_skips_dirty_cache_on_exit(trip, monkeypatch):
    m, cached, _ = trip
    m.ensure()  # a map read needed DURING the walk, leaving new products in memory
    assert m._cache_saved_gen != m._build_gen
    monkeypatch.setattr(navdrive.Driver, "_campaign", lambda *a: {})
    assert navdrive.main(["visit", "123"]) == 0
    navmap._save_at_exit(weakref.ref(m))
    assert Path(m.cache_path()).read_bytes() == cached


def test_stop_is_latched_before_the_next_order(trip, monkeypatch):
    m, cached, _ = trip
    before = m._build_gen
    monkeypatch.setattr(navdrive.Driver, "refresh_pos", lambda self, why: setattr(self, "pos", (50, 50, 0)))
    monkeypatch.setattr(navdrive.Driver, "check_start_inside", lambda *a: None)

    def stop(drv, *a, **kw):
        assert m.postpone_build(True)
        drv._drv48_pp = (1, "blindgap")
        raise navdrive.HardStop("blindgap", "fixture")

    monkeypatch.setattr(navdrive.Driver, "go_to", stop)
    assert navdrive.main(["go", "50", "50"]) == 3
    assert navdrive.safety_latch.read_active(mapdir=m.dir)["code"] == "blindgap"
    assert not m.build_postponed() and m._build_gen == before
    assert Path(m.cache_path()).read_bytes() == cached
    monkeypatch.setattr(navdrive.Driver, "go_to", lambda *a, **kw: pytest.fail("walk after hard stop"))
    assert navdrive.main(["go", "60", "60"]) == 3


def test_flee_plans_on_new_observations(trip, monkeypatch):
    m, _, _ = trip
    monkeypatch.setattr(navdrive.Driver, "refresh_pos", lambda self, why: setattr(self, "pos", (50, 50, 0)))
    monkeypatch.setattr(navdrive.Driver, "check_start_inside", lambda *a: None)
    monkeypatch.setattr(navdrive.Driver, "restore_run", lambda *a: {"result": "ok", "state": "run"})

    def combat(drv, *a, **kw):
        assert m.postpone_build(True)
        raise navdrive.CombatSeen({}, "fixture")

    def flee(drv, *a):
        assert m.built and m.cls_at(60, 56) == navmap.WATER
        return {"yd": 0, "legs": 0}

    monkeypatch.setattr(navdrive.Driver, "go_to", combat)
    monkeypatch.setattr(navdrive.Driver, "flee", flee)
    assert navdrive.main(["go", "50", "50"]) == 1


def test_batch_with_inherited_flag_still_checkpoints(trip, monkeypatch):
    m, cached, _ = trip
    assert m.hold_build()
    monkeypatch.setattr(navdrive.Driver, "_campaign", lambda *a: {})
    assert navdrive.main(["campaign", "--limit", "1"]) == 0
    assert m.built and Path(m.cache_path()).read_bytes() != cached


def test_menu_sets_handoff_on_both_starts_and_collects_first_result(monkeypatch):
    root, paths = menu_fixture.make_fixture()
    try:
        launcher = menu_fixture.U6eLauncher(paths, [menu_fixture._u6e_visit_spec("1002"),
                                                     menu_fixture._u6e_go_full("62.1", "32.2")])
        menu, _, _ = menu_fixture.make_menu(paths, ["y", "ENTER", "y", "ENTER"], live=True,
                                             launcher=launcher, proc_lister=lambda: [])
        monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF", "inherited")
        assert "NAVDRIVE_MENU_HANDOFF" not in menu._env()
        npc = menu_fixture._npc_of(menu, 1002)
        menu.confirm_and_run(npc, "visit")
        menu.confirm_and_run(npc, "go")
        assert [e.get("NAVDRIVE_MENU_HANDOFF") for e in launcher.envs] == ["1", "1"]
        assert launcher.snaps[1]["before"][0][0] and launcher.snaps[1]["rows"] == 1
    finally:
        menu_fixture.shutil.rmtree(root)
