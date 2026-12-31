"""Retire only the writer's own mappings and admit fresh, verified orders during cleanup."""
from pathlib import Path

import pytest

from test_departure_publication import Clock
from test_refresh_budget import configured, ended_parent, refresh, route_status, trip
from test_navstage import advance, block_native
import navsnap as ns


def preflight(monkeypatch, claim):
    clock = Clock()
    monkeypatch.setattr(ns, "time", clock)
    monkeypatch.setattr(ns, "lock_holder", lambda m: {"pid": 12, "role": "preflight", "phase": "write"})
    monkeypatch.setattr(ns, "take_lock", claim)
    monkeypatch.setattr(ns, "end_learner", lambda *a, **kw: pytest.fail("killed a publisher"))
    return clock


def reader(wait=2.):
    m = configured()
    ns.enable(m, lambda _: None, m.dir, {"compact_learner_wait_s":wait})
    return m


@pytest.mark.parametrize("job", ["preflight", "learner"])
def test_retire_own_mappings(trip, monkeypatch, job):
    block_native(monkeypatch)
    folder = Path(ns.current(trip)[0])
    trip.log_water([(60,50,2.5)], "swim", "prior order")
    if job == "learner":
        notes = []
        assert refresh(ended_parent(), notes) == 0, notes
    else:
        assert advance() == "published"
    assert not folder.exists(), list(folder.glob("*"))
    m = reader()
    m.ensure()
    assert ns.attached(m) and route_status(m) == [False,True]


def test_holder_releases_early(trip, monkeypatch):
    block_native(monkeypatch)
    m = reader()
    clock = preflight(monkeypatch, lambda *a: clock.now >= .08)
    assert ns._lock_for_full_load(m)
    assert .08 <= clock.now <= .15


def test_stuck_preflight_bounded(trip, monkeypatch):
    m = reader(.32)
    clock = preflight(monkeypatch, lambda *a: False)
    with pytest.raises(RuntimeError, match="preflight"):
        ns._lock_for_full_load(m)
    assert .32 <= clock.now < .33
    assert not m._snap.get("heavy")


@pytest.mark.parametrize("changed", [False,True])
def test_published_while_preflight_still_has_lock(trip, monkeypatch, changed):
    block_native(monkeypatch)
    trip.log_water([(60,50,2.5)], "swim", "previous order")
    ptr = Path(ns.cache_dir(trip))/ns.POINTER
    old = ptr.read_bytes()
    # Preserve the former base until after the publication, like a concurrent writer.
    monkeypatch.setattr(ns, "cleanup", lambda *a, **kw: None)
    assert advance() == "published"
    pending = ptr.with_suffix(".next")
    ptr.replace(pending)
    ptr.write_bytes(old)
    m = reader(.32)
    def claim(*a):
        if clock.now >= .08 and pending.exists():
            pending.replace(ptr)
            if changed:
                trip.log_water([(60,65,2.5)], "swim", "just changed")
        return False
    clock = preflight(monkeypatch, claim)
    if changed:
        with pytest.raises(RuntimeError, match="preflight"):
            m.ensure()
        assert not ns.attached(m)
    else:
        m.ensure()
        assert .08 <= clock.now <= .15
        assert ns.attached(m) and route_status(m) == [False,True]
    assert not pending.exists() and not m._snap.get("heavy")


def test_external_reader_survives_next_publication(trip, monkeypatch):
    block_native(monkeypatch)
    first = reader()
    first.ensure()
    assert ns.attached(first)
    trip.log_water([(60,50,2.5)], "swim", "prior order")
    assert advance() == "published"
    assert route_status(first) == [True,True]
    second = reader()
    second.ensure()
    assert ns.attached(second) and route_status(second) == [False,True]


def test_keep_unrelated_directories_and_pending_write(trip):
    active = Path(ns.current(trip)[0])
    backup = active.parent/"compact_backup"
    pending = active.parent/"compact_20261210_012345_123_321"
    for d in (backup, pending):
        d.mkdir()
        (d/"keep").write_bytes(b"keep")
    pending.with_suffix(".publish").touch()
    ns.cleanup(trip, keep=active.name)
    assert active.is_dir() and (backup/"keep").read_bytes() == (pending/"keep").read_bytes() == b"keep"
