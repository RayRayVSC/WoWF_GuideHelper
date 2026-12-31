"""A complete planning state must survive interruption of the slow builder serialization."""
import gc
import os
from pathlib import Path
import json
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navsnap as ns
import navready as ready
import navmap
import navdrive
import navsnap_delta as delta


class Interrupt(Exception):
    pass


@pytest.fixture
def city(tmp_path, monkeypatch):
    monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "1")
    monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF", "1")
    monkeypatch.delenv("NAVMAP_FULL_BUILD", raising=False)
    monkeypatch.setattr(ns, "_free_gb", lambda: 12.)
    cfg = navdrive.default_config()
    cfg.update(deferred_ingest_enabled=True, lazy_build_enabled=True)
    log = []

    def make(attach=False):
        m = navmap.NavMap(1453, mapdir=str(tmp_path), scale=(20.,10.))
        m.build_cache_autosave = False
        d = navdrive.Driver(m, None, log.append, cfg.copy(), str(tmp_path))
        if attach:
            ns.enable(m, log.append, str(tmp_path), cfg)
            d.pos = (31.,50.,0.)
            d.menu_handoff = d._defer_active = True
            m._snap["repeat_visit"] = d
        return m

    m = make()
    m.log_walked("exec:original", [(i*.1+1,30+i/20,50.,"0x20007") for i in range(701)])
    navmap.write_tsv(m.path("nogo.tsv"), ["kind","coords","reason"], [["levels","48 50 5","tower"]])
    attrs, keys = ns.pre_attrs(m), set(vars(m))
    m.build()
    m.save_build_cache()
    ns.write_snapshot(m, keys, attrs, ns.cache_stat(m), say=log.append)
    folder, meta, why = ns.current(m)
    assert why is None
    m.log_walked("exec:added", [(i*.1+101,30+i/20,50.05,"0x20007") for i in range(51)])
    navmap.append_tsv(m.path("open.tsv"), ["t","x","y","cls","clear_yd","seen_yd","src"],
                      [[109,31.,50.,"G",1.7,5.0,"exec:added"]])
    writer = make()
    attrs, keys = ns.pre_attrs(writer), set(vars(writer))
    assert ns._try_incremental_build(writer, type(writer), True, learner=True)
    def publish():
        return ns.write_snapshot(writer, keys, attrs, ns.cache_stat(writer), say=log.append,
                                 extra={"learner":{"mapped_builder":True}}, point=False, publish_later=True)
    def cut(*args):
        raise Interrupt()
    with monkeypatch.context() as mp:
        mp.setattr(delta, "write_base", cut)
        with pytest.raises(Interrupt):
            publish()
    assert ns.current(writer)[0] == folder
    cd = Path(ns.cache_dir(writer))
    assert (cd/ready.STAMP).is_file(), log
    yield SimpleNamespace(read=lambda:make(True), base=Path(folder), ref=writer, cache=cd, log=log, publish=publish)
    gc.unfreeze()
    gc.collect()


def fail(*a, **kw):
    pytest.fail("unexpected builder load or full map")


def test_official_menu_reuses_the_entire_result(city, monkeypatch):
    m, ref = city.read(), city.ref
    monkeypatch.setattr(delta,"read_base",fail)
    monkeypatch.setattr(navmap.NavMap,"load_build_cache",fail)
    monkeypatch.setattr(ns,"_full_build",fail)
    monkeypatch.setattr(ns,"_lock_for_full_load",fail)
    m.ensure()
    assert m._snap["attached"]["ready"] and not m.build_held()
    assert m._input_sig() == m._inputs_sig_built == ref._input_sig()
    assert list(m.gadj) == list(ref.gadj)
    assert list(m.gadj_all) == list(ref.gadj_all)
    assert list(m.gekind.items()) == list(ref.gekind.items())
    assert m.cls == ref.cls and m.cover == ref.cover
    assert m.reachable_nodes((31.,50.)) == ref.reachable_nodes((31.,50.))
    for restricted in (False, True):
        assert m.goal_reach_set([330],restricted) == ref.goal_reach_set([330],restricted)
    for dest in ((44.,50.), (48.,50.), (62.,50.)):
        p, q = [a.plan((31.,50.),dest,explore=False) for a in (m,ref)]
        assert (p.ok,p.reason,p.points) == (q.ok,q.reason,q.points)
    assert m.save_build_cache() is None
    ns._detach(m)
    assert not ns.attached(m) and "gadj" not in vars(m)


@pytest.mark.parametrize("which", ["new","obstacle","changed_cache","settings","map","corrupt_index",
                                   "small","missing","short","bad_marker","bad_graph","wrong_base","newer",
                                   "low","nan","full","disabled","race","race_marker","cancel","bad_inputs"])
def test_declines_unverified_state(city, which, monkeypatch):
    m = city.read()
    marker = city.cache/ready.STAMP
    if which == "new":
        city.ref.log_walked("exec:new", [(139+i,40+i/20,50.,"0x20007") for i in range(7)])
    if which == "obstacle":
        navmap.append_tsv(m.path("nogo.tsv"),["kind","coords","reason"],[["avoid","31 50 2","closed"]])
    if which == "changed_cache":
        with open(m.cache_path(),"ab") as f: f.write(b"x")
    if which == "settings": m.custom_test = 1
    if which == "map": m.mapid = 1455
    if which == "corrupt_index":
        # Release the writer's mapped views first on Windows.
        state = vars(city.ref)
        for key in ("gadj","gadj_all","gekind","_gr","_reach_cache"):
            state.pop(key, None)
        gc.unfreeze()
        gc.collect()
        (city.base/"adj_indptr.npy").write_bytes(b"x")
    if which == "small":
        path = city.cache/ready.SMALL
        data = path.read_bytes()
        path.write_bytes(data[:-1]+bytes([data[-1]^1]))
    if which == "missing": (city.cache/ready.ROWS).unlink()
    if which == "short": (city.cache/ready.ROWS).write_bytes(b"x")
    if which == "bad_marker": marker.write_bytes(b"{")
    if which == "bad_graph": (city.base/ns.BAD_GRAPH).write_bytes(b"")
    if which == "wrong_base":
        info = ready.read_marker(m)
        info["origin"][0] = "compact_other"
        marker.write_bytes(json.dumps(info).encode("ascii"))
    if which == "newer":
        info = ready.read_marker(m)
        info["version"] += 1
        marker.write_bytes(json.dumps(info).encode("ascii"))
    if which == "low": monkeypatch.setattr(ns,"_free_gb",lambda:2.8)
    if which == "nan": monkeypatch.setattr(ns,"_free_gb",lambda:float("nan"))
    if which == "full": monkeypatch.setenv("NAVMAP_FULL_BUILD","1")
    if which == "disabled": monkeypatch.delenv("NAVDRIVE_MENU_HANDOFF")
    if which == "bad_inputs": monkeypatch.setattr(navmap.NavMap,"_input_sig",lambda x:None)
    read = ready.load
    def late(*args):
        layers = read(*args)
        if which == "race_marker": marker.write_bytes(b"{}")
        if which == "race":
            navmap.append_tsv(m.path("nogo.tsv"),["kind","coords","reason"],[["avoid","31 50 2","closed"]])
        if which == "cancel": raise navdrive.Stopped("stop")
        return layers
    monkeypatch.setattr(ready,"load",late)
    if which == "cancel":
        with pytest.raises(navdrive.Stopped):
            ready.try_attach(m)
    else:
        assert ready.try_attach(m) is None
    assert not ns.attached(m) and not m.built and "gadj" not in vars(m)


def test_publication_failure_still_allows_complete_snapshot(city, monkeypatch):
    def denied(*a):
        raise OSError("requested failure")
    monkeypatch.setattr(ready.shutil,"copyfile",denied)
    written = city.publish()
    assert written["n"] == len(city.ref.gx)
    assert any("skipping planning checkpoint" in s for s in city.log)
    assert ns.current(city.ref)[0] == str(city.base)


def test_next_publication_supersedes_the_planning_checkpoint(city, monkeypatch):
    updated = city.publish()
    ns._publish_snapshot(city.ref, updated, city.log.append)
    m = city.read()
    assert ready.try_attach(m) is None
    monkeypatch.setattr(delta, "read_base", fail)
    m.ensure()
    assert ns.attached(m) and not m._snap["attached"].get("ready")
    assert list(m.gadj) == list(city.ref.gadj)


def test_torn_pair_is_rejected_and_next_request_rebuilds(city, monkeypatch):
    (city.cache/ready.ROWS).write_bytes(b"interrupted")
    monkeypatch.setattr(ns, "rivals", lambda *a, **kw: [])
    monkeypatch.setattr(navmap.NavMap, "load_build_cache", fail)
    monkeypatch.setattr(ns, "_full_build", fail)
    m = city.read()
    try:
        m.ensure()
        assert m._snap.get("incremental") and not ns.attached(m)
        assert list(m.gadj) == list(city.ref.gadj)
    finally:
        if m._snap.get("heavy"):
            ns._release_unused_claim(m)


def test_after_more_observations_replay_from_original_builder(city, monkeypatch):
    m = city.read()
    monkeypatch.setattr(ns, "rivals", lambda *a, **kw: [])
    monkeypatch.setattr(ns, "_full_build", fail)
    try:
        m.ensure()
        assert m._snap["attached"]["ready"]
        m.log_walked("exec:more", [(160+i,41+i/20,50.05,"0x20007") for i in range(18)])
        m.built = False
        m.ensure()
        assert not ns.attached(m) and m._snap["incremental"]
        assert m._inputs_sig_built == m._input_sig()
        assert len(m.gx) > len(city.ref.gx)
    finally:
        if m._snap.get("heavy"):
            ns._release_unused_claim(m)
