"""Overlapping map edits at the public departure and mid-order planning entry points."""
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_refresh_budget as roads

snap = roads.navsnap
trip = roads.trip


class StopOrder(Exception):
    pass


def add_street(source):
    source.log_walked("exec:new_street", [(100+i, 50+i*.5, 80., "0x20007") for i in range(44)])


def add_seed(source):
    path = Path(source.path("seed.tsv"))
    path.write_bytes(b"seg\tt\tx\ty\nnew\t0\t50\t40\nnew\t0.1\t50.5\t40\nnew\t0.2\t51\t40\n")


def order(source, request, mid):
    m = roads.configured()
    snap.enable(m, lambda line: None, m.dir, stopped=StopOrder)
    request.addfinalizer(lambda: snap.release_lock(snap._lock_path(m)))
    if mid:
        m.ensure()
        assert snap.attached(m)
        m.built = False
    add_street(source)
    return m


def verify_routes(m):
    assert roads.route_status(m) == [False, True]
    assert m.plan((52,80), (69,80), explore=False).ok
    assert m._inputs_sig_built == m._input_sig()


@pytest.mark.parametrize("mid", [False, True])
@pytest.mark.parametrize("phase", ["open_builder", "finish_build"])
def test_late_water_is_seen_without_a_cold_build(trip, tmp_path, monkeypatch, request, mid, phase):
    m = order(trip, request, mid)
    monkeypatch.setattr(snap, "_free_gb", lambda: 2.8)
    monkeypatch.setattr(roads.navmap.NavMap, "load_build_cache", roads.no_full)
    calls = []
    target, member = ((roads.navsnap_delta, "read_base") if phase == "open_builder" else
                      (roads.navmap.NavMap, "build"))
    original = getattr(target, member)
    def finish(*args, **kw):
        result = original(*args, **kw)
        calls.append(1)
        if len(calls) == 1:
            subprocess.run([sys.executable, "-B", __file__, "append-water", str(tmp_path)], check=True, timeout=20)
        return result
    monkeypatch.setattr(target, member, finish)
    m.ensure()
    verify_routes(m)
    assert calls == [1, 1]


def test_continuous_updates_decline_stale_route_and_release_for_retry(trip, monkeypatch, request):
    m = order(trip, request, False)
    calls = []
    original = roads.navmap.NavMap.build
    def updating(*args, **kw):
        result = original(*args, **kw)
        calls.append(1)
        trip.log_water([(60., 50., 2.5)], "swim", "another observation")
        return result
    with monkeypatch.context() as mp:
        mp.setattr(snap, "_free_gb", lambda: 2.8)
        mp.setattr(roads.navmap.NavMap, "build", updating)
        mp.setattr(roads.navmap.NavMap, "load_build_cache", roads.no_full)
        with pytest.raises(StopOrder, match="memory"):
            m.ensure()
    assert len(calls) == 2 and not m.built
    assert not Path(snap._lock_path(m)).exists()
    m.ensure()
    verify_routes(m)


@pytest.mark.parametrize("existing_incremental", [False, True])
def test_late_water_during_ordinary_build_is_folded_before_departure(trip, monkeypatch, request, existing_incremental):
    m = order(trip, request, False)
    if existing_incremental:
        m.ensure()
        assert m._snap.get("incremental")
        trip.log_cover([(69.,80.)], "trip end")
        m.built = False
    else:
        monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "0")
    builds = []
    reads = []
    original = roads.navmap.NavMap.build
    load = roads.navmap.NavMap.load_build_cache
    def late_water(nav, *args, **kw):
        info = original(nav, *args, **kw)
        builds.append(info["graph_build"])
        if len(builds) == 1:
            trip.log_water([(60.,50.,2.5)], "swim", "previous trip")
        return info
    def count(nav, *args, **kw):
        reads.append(1)
        return load(nav, *args, **kw)
    monkeypatch.setattr(roads.navmap.NavMap, "build", late_water)
    monkeypatch.setattr(roads.navmap.NavMap, "load_build_cache", count)
    m.ensure()
    verify_routes(m)
    assert len(builds) == 2 and builds[-1] == "incremental"
    assert len(reads) == (0 if existing_incremental else 1)


def test_continuous_native_updates_do_not_return_an_outdated_route(trip, monkeypatch, request):
    m = order(trip, request, False)
    monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "0")
    original = roads.navmap.NavMap.build
    builds = []
    def updating(nav, *args, **kw):
        info = original(nav, *args, **kw)
        trip.log_water([(60., 50., 2.5)], "swim", "still writing")
        builds.append(info["graph_build"])
        return info
    with monkeypatch.context() as patch:
        patch.setattr(roads.navmap.NavMap, "build", updating)
        with pytest.raises(StopOrder, match="changing"):
            m.ensure()
    assert len(builds) == 2 and not m.built
    m.ensure()
    verify_routes(m)


@pytest.mark.parametrize("free", [2.8, 64.])
@pytest.mark.parametrize("during_restore", [False, True])
def test_new_seed_cannot_expand_mapped_graph_below_full_budget(trip, monkeypatch, request, free, during_restore):
    m = order(trip, request, False)
    if during_restore:
        # A new seed arrives after input validation but before NavMap reads seed.tsv.
        original = roads.navmap.NavMap._seed_layers
        def new_seed(nav):
            monkeypatch.setattr(roads.navmap.NavMap, "_seed_layers", original)
            add_seed(trip)
            return original(nav)
        monkeypatch.setattr(roads.navmap.NavMap, "_seed_layers", new_seed)
    else:
        m.ensure()
        assert m._snap.get("incremental")
        add_seed(trip)
        m.built = False
    monkeypatch.setattr(snap, "_free_gb", lambda: free)
    expanded = []
    native = roads.navmap.NavMap._side_clearance
    def clearance(nav, gx, gy, gpoly, alive, h, n, closed_cells=None, idx=None, out=None):
        if idx is None:
            expanded.append(n)
        return native(nav, gx, gy, gpoly, alive, h, n, closed_cells, idx, out)
    monkeypatch.setattr(roads.navmap.NavMap, "_side_clearance", clearance)
    if free < 27:
        with pytest.raises(StopOrder, match="memory"):
            m.ensure()
        assert not expanded and not m.built
        if during_restore:
            assert not Path(snap._lock_path(m)).exists()
        monkeypatch.setattr(snap, "_free_gb", lambda: 64.)
    m.ensure()
    assert expanded and m._inputs_sig_built == m._input_sig() and m._gr["nseed"] > 0
    assert m.plan((52,80), (69,80), explore=False).ok


if __name__ == "__main__" and sys.argv[1:2] == ["append-water"]:
    root = Path(sys.argv[2])
    assert (root / "1453" / "walked.tsv").is_file()
    roads.navmap.NAVROOT = str(root)
    roads.road().log_water([(60.,50.,2.5)], "swim", "previous order")
