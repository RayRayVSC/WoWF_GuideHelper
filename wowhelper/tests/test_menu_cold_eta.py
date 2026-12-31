"""Offline confirmation pages using a small genuine snapshot and archived driver timing."""
import datetime as dt
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import navmenu
import navdrive
import navmap
import navmenu_test as harness
import navsnap
import menu_map_wait


@pytest.fixture
def menu(monkeypatch, request):
    root, paths = harness.make_fixture()
    try:
        shutil.copyfile(HERE / "data/npcmenu/ui_text.tsv", Path(paths.data) / "ui_text.tsv")
        m, screen, _ = harness.make_menu(paths, [], live=True)
        m.clock = lambda: dt.datetime(2026, 12, 11, 19, 42).timestamp()
        m.d.config["compact_map"] = True
        monkeypatch.delenv("NAVDRIVE_COMPACT_MAP", raising=False)
        monkeypatch.delenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", raising=False)
        if getattr(request, "param", False):
            monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "1")
        monkeypatch.setattr(navmap, "NAVROOT", paths.nav)
        city = navmap.NavMap(1453, scale=(17.7, 11.8))
        city.build_cache_autosave = False
        keys, attrs = set(vars(city)), navsnap.pre_attrs(city)
        city.log_walked("exec:eta", [(1, 50, 50, "0x20007"), (2, 50.1, 50.1, "0x20007")])
        city.build()
        city.save_build_cache()
        navsnap.write_snapshot(city, keys, attrs, navsnap.cache_stat(city), say=lambda line: None)
        logs = Path(paths.logs)
        (Path(paths.data) / "menu_runs.tsv").write_text(
            "t_start\tt_end\tmap_id\tnpc_id\taction\tlog_name\n"
            "2026-12-11 19:13:35\t2026-12-11 19:24:11\t1453\ttravel_tram\ttravel\tmenu_travel_tram_1211_191322.txt\n",
            encoding="ascii")
        (logs / "menu_travel_tram_1211_191322.txt").write_text("19:13:35 start: tram to Ironforge\n")
        (logs / "tramtrip_go_1211_191335.txt").write_text(
            "2026-12-11 19:13:45 compact map: not used (the build cache file changed since the snapshot was made)\n"
            "2026-12-11 19:21:14 builds before the result line: 2, 306.5 s wall; first: cache load 24.8 s "
            "(loaded yes, inputs unchanged no), graph incremental, build 170.9 s, other 1.2 s "
            "(gc, signature, obs prime); later: 1 build(s), 109.7 s\n")
        monkeypatch.setattr(navmap.NavMap, "build", lambda *a, **k: pytest.fail("menu built a map"))
        monkeypatch.setattr(navmap.NavMap, "load_build_cache", lambda *a, **k: pytest.fail("menu read graph"))
        yield m, screen, city
    finally:
        shutil.rmtree(root)


def draw(menu, way):
    m, screen, _ = menu
    if way == "travel":
        travel = navmenu.TravelEntry(1453, dict(key="tram", need_map=1453, end_map=1455,
                                               script="tram_hand/menu_tram_to_ironforge.sh"), "tram")
        m.confirm_head(travel, navmenu.TRAVEL_ACTION)
    else:
        npc = m._npc_by_id("1001")
        m.confirm_head(npc, way)
    return screen.getvalue()


@pytest.mark.parametrize("way", ["travel", "visit", "go"])
def test_stale_confirm_shows_only_first_build(menu, way):
    menu[2].log_water([(51, 51, 2)], "swim", "late")
    assert "197" in draw(menu, way)


def test_matching_snapshot_has_no_warning(menu):
    assert "197" not in draw(menu, "travel")


def test_other_city_and_nonplanner_skip_before_reading_map(menu, monkeypatch):
    m, _, city = menu
    city.log_water([(51, 51, 2)], "swim", "late")
    monkeypatch.setattr(navsnap, "current", lambda m: pytest.fail("not a city planner order"))
    for action in ("mesh", "seek", "ironforge_walk"):
        m.map_load_notice(SimpleNamespace(map_id=1453), action)
    m.map_load_notice(SimpleNamespace(map_id=1455), "go")
    m.map_load_notice(SimpleNamespace(map_id=1453, need_map=1429, script="elwynn_hand/to_stormwind_r28.sh"), "travel")


@pytest.mark.parametrize("menu", [True], indirect=True)
def test_builder_capable_incremental_snapshot_suppresses_cold_warning(menu):
    m, _, city = menu
    city.log_water([(51, 51, 2)], "swim", "late")
    assert "builder.pkl" in navsnap.current(city)[1]["files"]
    assert "197" not in draw(menu, "travel")


@pytest.mark.parametrize("menu", [True], indirect=True)
def test_builder_cannot_replay_static_input_change(menu):
    (Path(menu[2].dir) / "nogo.tsv").write_bytes(b"kind\tcoords\treason\n")
    assert "197" in draw(menu, "travel")


def test_current_coverage_only_change_has_no_notice(menu):
    city = menu[2]
    with (Path(city.dir) / "mmcover.tsv").open("ab") as f:
        f.write(b"t\tx\ty\tsrc\n0\t51\t51\ta\n")
    assert "197" not in draw(menu, "travel")


def test_absent_recent_time_does_not_manufacture_eta(menu):
    m, _, city = menu
    city.log_water([(51, 51, 2)], "swim", "late")
    m.clock = lambda: dt.datetime(2027, 1, 1).timestamp()
    assert m.T("confirm_load_city") in draw(menu, "go")


def test_missing_latest_log_keeps_last_usable_sample(menu):
    m, _, city = menu
    city.log_water([(51, 51, 2)], "swim", "late")
    with Path(m.paths.runs_file(False)).open("a", encoding="ascii") as f:
        f.write("2026-12-11 19:30:00\t2026-12-11 19:31:00\t1453\ttravel_tram\ttravel\tmenu_travel_tram_1211_193000.txt\n")
        f.write("2026-12-11 19:40:00\t\t1453\t270581\tvisit\tmenu_visit_270581_1211_194000.txt\n")
    assert "197" in draw(menu, "go")


def test_first_target_marks_startup_in_multi_leg_visit(tmp_path):
    log = tmp_path / "visit.txt"
    log.write_bytes(b"2026-12-11 18:50:49 compact map: not used (cache changed)\n"
                    b"2026-12-11 18:54:01 next target 270581 Fyrenz\n"
                    b"2026-12-11 18:58:32 time account: campaign build wait 309.4 s\n")
    assert menu_map_wait.driver_sample(log) == 192


def test_matching_or_midtrip_only_sample_is_not_a_cold_departure(tmp_path):
    log = tmp_path / "visit.txt"
    log.write_bytes(b"exec: app ;walk2:route:99\n"
                    b"2026-12-11 18:50:49 compact map: not used (cache changed)\n"
                    b"2026-12-11 18:54:01 next target 270581 Fyrenz\n")
    assert menu_map_wait.driver_sample(log) is None
