"""An unchanged route needs the published planner graph. Rebuilding still needs its builder."""
import json
from pathlib import Path

import pytest

import menu_map_wait
import test_refresh_budget as roads

ns = roads.navsnap
trip = roads.trip
BUILDER = roads.navsnap_delta.FILENAME


def damage_builder(city, defect):
    folder = Path(ns.current(city)[0])
    path = folder / BUILDER
    if defect == "missing":
        path.unlink()
    elif defect == "truncated":
        with path.open("r+b") as f:
            f.truncate(path.stat().st_size - 1)
    elif defect == "missing_crc":
        meta_file = folder / "meta.json"
        meta = json.loads(meta_file.read_bytes())
        del meta["crc"][BUILDER]
        meta_file.write_text(json.dumps(meta), encoding="ascii")
    return folder


def order():
    m = roads.configured()
    ns.enable(m, lambda _: None, m.dir)
    return m


def full_notice():
    env = dict(NAVDRIVE_COMPACT_MAP="on", NAVDRIVE_INCREMENTAL_SNAPSHOT="1")
    return menu_map_wait.full_map_expected(roads.navmap.NAVROOT, env)


@pytest.mark.parametrize("defect", ["missing", "truncated", "missing_crc"])
def test_unchanged_road_uses_graph_but_requests_builder_repair(trip, monkeypatch, defect):
    damage_builder(trip, defect)
    monkeypatch.setitem(roads.navmap.DEFAULT_SCALES, 1453, (2., 2.))
    assert ns.main(["status", "--map", "1453", "--verify"]) == 1
    queued = []
    monkeypatch.setattr(ns, "spawn_learner", lambda m, output: queued.append(m.dir) or 42)
    monkeypatch.setattr(ns, "_free_gb", lambda: 2.8)
    monkeypatch.setattr(roads.navmap.NavMap, "load_build_cache", roads.no_full)
    monkeypatch.setattr(roads.navsnap_delta, "read_base", roads.no_full)
    for _ in range(2):
        m = order()
        m.ensure()
        assert ns.attached(m) and roads.route_status(m) == [True, True]
        assert not Path(ns._lock_path(m)).exists()
        assert "background learner started" in ns.after_order(m, checkpoint_full=False)
    assert queued == [trip.dir, trip.dir]
    assert full_notice() is False


def test_minimap_coverage_can_be_read_with_missing_builder(trip, monkeypatch):
    damage_builder(trip, "missing")
    trip.log_cover([(63., 61.)], "late")
    monkeypatch.setattr(ns, "_free_gb", lambda: 2.8)
    monkeypatch.setattr(roads.navmap.NavMap, "load_build_cache", roads.no_full)
    m = order()
    m.ensure()
    assert ns.attached(m) and roads.route_status(m) == [True, True]
    assert m.to_yd(63., 61.) in [point for row in m.cover.values() for point in row]


@pytest.mark.parametrize("change", ["water", "native_stamp", "graph_missing", "graph_corrupt", "rejected"])
def test_missing_builder_never_authorizes_stale_or_unreadable_roads(trip, monkeypatch, change):
    folder = damage_builder(trip, "missing")
    if change == "water":
        trip.log_water([(60, 50, 2.5)], "swim", "late")
    elif change == "native_stamp":
        stat = ns.cache_stat(trip)
        monkeypatch.setattr(ns, "cache_stat", lambda m: [stat[0], stat[1] + 1])
    elif change == "graph_missing":
        (folder / "adj_nbr.npy").unlink()
    elif change == "graph_corrupt":
        with (folder / "small.pkl").open("r+b") as f:
            f.write(b"!!")
    else:
        (folder / ns.BAD_GRAPH).touch()
    monkeypatch.setitem(roads.navmap.DEFAULT_SCALES, 1453, (2., 2.))
    monkeypatch.setattr(ns, "_free_gb", lambda: 2.8)
    monkeypatch.setattr(roads.navmap.NavMap, "load_build_cache", roads.no_full)
    m = order()
    with pytest.raises(RuntimeError, match="available memory"):
        m.ensure()
    assert not ns.attached(m) and not Path(ns._lock_path(m)).exists()
    assert full_notice() is True


def test_background_rebuild_replaces_only_at_sufficient_memory(trip, monkeypatch):
    old = damage_builder(trip, "truncated")
    monkeypatch.setitem(roads.navmap.DEFAULT_SCALES, 1453, (2., 2.))
    monkeypatch.setattr(ns, "_free_gb", lambda: 2.8)
    with monkeypatch.context() as patch:
        patch.setattr(roads.navmap.NavMap, "load_build_cache", roads.no_full)
        assert roads.refresh(roads.ended_parent(), []) == 3
    assert Path(ns.current(trip)[0]) == old and not Path(ns._lock_path(trip)).exists()
    monkeypatch.setattr(ns, "_free_gb", lambda: 80.)
    log = []
    assert roads.refresh(roads.ended_parent(), log) == 0, log
    folder, meta, why = ns.current(trip)
    assert not why and Path(folder) != old and ns.verify_all(folder, meta) is None
    assert ns.main(["status", "--map", "1453", "--verify"]) == 0
