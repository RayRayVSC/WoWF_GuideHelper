"""Use the generation the previous order published before this order exclusively acquired the map."""
import json
from pathlib import Path

import pytest

import test_refresh_budget as roads


ns = roads.navsnap
trip = roads.trip


@pytest.mark.parametrize("when", ["before_departure", "before_claim", "after_claim", "still_writing"])
def test_use_ready_publication_without_restoring_old_builder(trip, monkeypatch, request, when):
    trip.log_water([(60, 50, 2.5)], "swim", "previous trip")
    writer = roads.configured()
    attrs, keys = ns.pre_attrs(writer), set(vars(writer))
    writer.build()
    new = ns.write_snapshot(writer, keys, attrs, ns.cache_stat(writer), point=False, say=lambda _:None)
    cache = Path(ns.cache_dir(writer))
    pointer = cache/ns.POINTER
    pending = cache/"private.ready"
    pending.write_text(json.dumps({"folder":new["_name"]}), encoding="ascii")
    if when == "before_departure":
        pending.replace(pointer)
    take = ns.take_lock
    def handoff(m, role):
        if when == "before_claim" and pending.exists():
            pending.replace(pointer)
        claimed = take(m,role)
        if when == "after_claim" and claimed and pending.exists():
            # The old worker finished before the foreground code resumes from its lock call.
            pending.replace(pointer)
        return claimed
    monkeypatch.setattr(ns, "take_lock", handoff)
    order = roads.configured()
    ns.enable(order, lambda _:None, order.dir)
    request.addfinalizer(lambda:ns.release_lock(ns._lock_path(order)))
    monkeypatch.setattr(roads.navmap.NavMap, "load_build_cache", roads.no_full)
    monkeypatch.setattr(ns, "_free_gb", lambda:2.8)
    reads = []
    original = roads.navsnap_delta.read_base
    def counted(m, folder, *args):
        reads.append(Path(folder).name)
        return original(m, folder, *args)
    monkeypatch.setattr(roads.navsnap_delta, "read_base", counted)
    order.ensure()
    assert roads.route_status(order) == [False,True]
    if when == "still_writing":
        assert len(reads) == 1 and reads[0] != new["_name"] and order._snap["incremental"]
    else:
        assert reads == []
        assert ns.attached(order) and not order._snap.get("heavy") and not Path(ns._lock_path(order)).exists()


@pytest.mark.parametrize("new_state", ["another_road_changed", "unreadable", "damaged", "bad_metadata", "same_generation"])
def test_recheck_keeps_current_observations_and_ordinary_memory_limits(trip, monkeypatch, request, new_state):
    trip.log_water([(60,50,2.5)], "swim", "previous trip")
    writer = roads.configured()
    keys, attrs = set(vars(writer)), ns.pre_attrs(writer)
    writer.build()
    new = ns.write_snapshot(writer, keys, attrs, ns.cache_stat(writer), point=False, say=lambda _:None)
    cache = Path(ns.cache_dir(writer))
    pointer = cache/ns.POINTER
    prev = json.loads(pointer.read_bytes())["folder"]
    folder = {"another_road_changed": new["_name"], "unreadable":"missing",
              "damaged":new["_name"], "bad_metadata":new["_name"], "same_generation":prev}[new_state]
    if new_state == "damaged":
        with (cache/folder/"small.pkl").open("r+b") as file:
            file.write(b"!!")
    if new_state == "bad_metadata":
        (cache/folder/"meta.json").write_bytes(b"[]")
    pending = cache/"private.ready"
    pending.write_text(json.dumps({"folder":folder}), encoding="ascii")
    take = ns.take_lock
    def publish(m,role):
        if pending.exists():
            pending.replace(pointer)
            if new_state == "another_road_changed":
                trip.log_water([(60,65,2.5)], "swim", "later update")
        return take(m,role)
    monkeypatch.setattr(ns, "take_lock", publish)
    order = roads.configured()
    ns.enable(order, lambda _:None, order.dir)
    request.addfinalizer(lambda:ns.release_lock(ns._lock_path(order)))
    monkeypatch.setattr(roads.navmap.NavMap, "load_build_cache", roads.no_full)
    monkeypatch.setattr(ns, "_free_gb", lambda:2.8)
    reads = []
    original = roads.navsnap_delta.read_base
    def counted(m, path, *args):
        reads.append(Path(path).name)
        return original(m,path,*args)
    monkeypatch.setattr(roads.navsnap_delta, "read_base", counted)
    order.ensure()
    assert reads == [folder if new_state == "another_road_changed" else prev]
    assert roads.route_status(order) == [False,new_state != "another_road_changed"]
