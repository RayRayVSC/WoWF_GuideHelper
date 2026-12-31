"""The preceding order publishes or still owns the map as a new menu order starts."""
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_refresh_budget as roads

navsnap = roads.navsnap


class Clock:
    def __init__(self):
        self.now = 0.

    def __getattr__(self, name):
        return getattr(time, name)

    def time(self):
        return self.now

    monotonic = time

    def sleep(self, seconds):
        assert seconds > 0
        self.now += seconds


@pytest.mark.parametrize("published", [0., .21])
def test_publication_in_same_write_phase_wakes_menu(monkeypatch, published):
    clock = Clock()
    m = SimpleNamespace(_snap={"wait_left": 12., "log": lambda line: None})
    monkeypatch.setattr(navsnap, "time", clock)
    monkeypatch.setattr(navsnap, "lock_holder", lambda nav: {"pid": 7, "role": "learner", "phase": "write"})
    monkeypatch.setattr(navsnap, "_publication_stamp", lambda nav: 2 if clock.now >= published else 1, raising=False)
    checks = []
    def fits():
        checks.append(clock.now)
        return clock.now >= published
    assert navsnap._wait_learner_done(m, "observations changed", fits)
    assert clock.now - published <= .15
    assert len(checks) <= 2
    assert m._snap["wait_left"] == pytest.approx(12. - clock.now)


def test_unusable_publication_retains_wait_budget(monkeypatch):
    clock = Clock()
    m = SimpleNamespace(_snap={"wait_left": 1.35, "log": lambda line: None})
    monkeypatch.setattr(navsnap, "time", clock)
    monkeypatch.setattr(navsnap, "lock_holder", lambda nav: {"pid": 9, "role": "learner", "phase": "load"})
    monkeypatch.setattr(navsnap, "_publication_stamp", lambda nav: 1 if clock.now < .2 else 2, raising=False)
    checks = []
    assert not navsnap._wait_learner_done(m, "stale", lambda: checks.append(clock.now))
    assert 1.35 <= clock.now <= 1.36
    assert len(checks) <= 2 and m._snap["wait_left"] == 0.


@pytest.mark.parametrize("available", [None, 0.0])
def test_departure_retains_publisher_when_it_cannot_build(tmp_path, monkeypatch, available):
    first = roads.trip.__wrapped__(tmp_path, monkeypatch)
    first.log_water([(60, 50, 2.5)], "swim", "previous trip")
    writer = roads.configured()
    attrs, keys = navsnap.pre_attrs(writer), set(vars(writer))
    writer.build()
    new = navsnap.write_snapshot(writer, keys, attrs, navsnap.cache_stat(writer), point=False, say=lambda line: None)
    ptr = Path(navsnap.cache_dir(writer)) / navsnap.POINTER
    order = roads.configured()
    def log(message):
        if "waiting for it" in message:
            temp = ptr.with_suffix(".new")
            temp.write_text(json.dumps({"folder": new["_name"]}), encoding="utf8")
            temp.replace(ptr)
    navsnap.enable(order, log, order.dir, {"compact_learner_wait_s": 1})
    monkeypatch.setattr(navsnap, "_free_gb", lambda: available)
    monkeypatch.setattr(navsnap, "take_lock", lambda *args: False)
    monkeypatch.setattr(navsnap, "lock_holder", lambda m: {"pid": 17, "role": "learner", "phase": "write"})
    monkeypatch.setattr(navsnap, "end_learner", lambda *a, **kw: pytest.fail("interrupted the only usable source"))
    monkeypatch.setattr(roads.navmap.NavMap, "load_build_cache", roads.no_full)
    order.ensure()
    assert navsnap.attached(order) and roads.route_status(order) == [False, True]


@pytest.mark.parametrize("recovers", [True, False])
def test_unpublished_worker_and_changing_departure_memory(tmp_path, monkeypatch, recovers):
    first = roads.trip.__wrapped__(tmp_path, monkeypatch)
    first.log_water([(60, 50, 2.5)], "swim", "previous trip")
    clock = Clock()
    start = clock.now
    order = roads.configured()
    navsnap.enable(order, lambda line: None, order.dir, {"compact_learner_wait_s": 3})
    monkeypatch.setattr(navsnap, "time", clock)
    monkeypatch.setattr(navsnap, "LATE_EXTRA_S", 0)
    def available_gib():
        return 33.9 if recovers and clock.now - start >= .3 else None
    monkeypatch.setattr(navsnap, "_free_gb", available_gib)
    ended = []
    def finish(m, log, info, late_too=False):
        assert late_too and available_gib() is not None
        ended.append(clock.now - start)
        return True
    take = navsnap.take_lock
    monkeypatch.setattr(navsnap, "take_lock", lambda m, role: bool(ended) and take(m, role))
    monkeypatch.setattr(navsnap, "lock_holder", lambda nav: None if ended else
                        {"pid": 71, "role": "learner", "phase": "write"})
    monkeypatch.setattr(navsnap, "end_learner", finish)
    monkeypatch.setattr(roads.navmap.NavMap, "load_build_cache", roads.no_full)
    if recovers:
        order.ensure()
        assert len(ended) == 1 and ended[0] <= 1.3
        assert roads.route_status(order) == [False, True]
    else:
        with pytest.raises(RuntimeError, match="learner pid 71"):
            order.ensure()
        assert not ended and not order._snap["heavy"] and not order._snap["tried"]
