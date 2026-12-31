"""Only a clean addition on a known street may cross the single-visit handoff."""
import os
from pathlib import Path
import sys
import threading
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navdrive
import navmap
import navsnap
import navsnap_delta
import navlastwalk


def trace(m, name, y, flags="0x20007"):
    m.log_walked(name, [(1000+i*.1, 35.+i/20, y, flags) for i in range(81)])


@pytest.fixture
def street(tmp_path, monkeypatch):
    monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "1")
    monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF", "1")
    monkeypatch.setattr(navsnap, "rivals", lambda *args, **kw: [])
    monkeypatch.setattr(navsnap, "_free_gb", lambda: 42.)
    cfg = navdrive.default_config()
    cfg.update(deferred_ingest_enabled=True, lazy_build_enabled=True)
    def make():
        m = navmap.NavMap(1453, mapdir=str(tmp_path), scale=(20., 10.))
        m.build_cache_autosave = False
        return navdrive.Driver(m, None, print, cfg.copy(), str(tmp_path))
    original = make().m
    original.log_walked("exec:original", [(i*.1+1, 30+i/20, 50., "0x20007") for i in range(701)])
    navmap.write_tsv(original.path("nogo.tsv"), ["kind", "coords", "reason"], [["levels","48 50 5","tower"]])
    attrs, keys = navsnap.pre_attrs(original), set(vars(original))
    original.build()
    original.save_build_cache()
    navsnap.write_snapshot(original, keys, attrs, navsnap.cache_stat(original), say=lambda s: None)
    driver = make()
    m = driver.m
    navsnap.enable(m, print, str(tmp_path), cfg)
    driver.pos = (31.,50.,0.)
    driver.menu_handoff = True
    driver._defer_active = True
    m._snap["repeat_visit"] = driver
    try:
        yield driver, make
    finally:
        navsnap.after_order(m, dry_run=True, checkpoint_full=False)
        if m._snap.get("heavy"):
            navsnap._release_unused_claim(m)


@pytest.mark.parametrize("coverage", [False, True])
def test_real_worker_after_first_route(street, monkeypatch, coverage):
    d, make = street
    m = d.m
    trace(m, "exec:previous", 50.)
    if coverage:
        m.log_cover([(35.,50.),(37.,50.)], "sample")
    reference = make().m
    reference.build(full=True)
    entered, walking = threading.Event(), threading.Event()
    read = navsnap_delta.read_base
    def background(*args, **kw):
        assert threading.current_thread() is not threading.main_thread()
        entered.set()
        assert walking.wait(3)
        return read(*args, **kw)
    def no_native(*args, **kwargs):
        pytest.fail("read the full cache")
    monkeypatch.setattr(navsnap_delta, "read_base", background)
    monkeypatch.setattr(navmap.NavMap, "load_build_cache", no_native)
    m.ensure()
    assert m.build_held() and navsnap.attached(m)
    assert m._inputs_sig_built != m._input_sig()
    assert m.cover == reference.cover
    assert d.defer_end_waits()
    assert navmap.stand_options(m, (44.,50.), [], d.pos)
    assert "last_needs_demo" in vars(m) and "stand_search_info" in vars(m)
    p = m.plan((31.,50.), (44.,50.), explore=False)
    expected = reference.plan((31.,50.), (44.,50.), explore=False)
    assert p.ok and p.points == expected.points
    assert not entered.is_set()
    class Ex:
        clock = staticmethod(time.monotonic)
        def walk(self):
            walking.set()
            assert entered.wait(3)
            return "arrival"
    d._cur_leg_yd = 260.
    assert navdrive._TimedExec(Ex(), lambda *args: None, d).walk() == "arrival"
    assert m.built and m._snap.get("incremental")
    assert m._inputs_sig_built == m._input_sig()
    assert list(m.gadj) == reference.gadj and m.cls == reference.cls


@pytest.mark.parametrize("case", ["off_road", "new_water", "mixed", "jump", "no_flags", "dirty", "changed_prefix",
                                  "indoor", "start_in_tower", "off_graph", "current_segment", "bad_line", "cut",
                                  "truncated", "disabled", "not_menu", "new_levels", "other_command", "level_track"])
def test_uncertain_inputs_still_require_a_fresh_map(street, case, monkeypatch):
    d, make = street
    m = d.m
    walked = Path(m.path("walked.tsv"))
    trace(m, "exec:original" if case == "current_segment" else "exec:previous",
          55. if case == "off_road" else 50.,
          dict(no_flags="0x0", dirty="0x20087", indoor="0x20407").get(case,"0x20007"))
    if case == "new_water":
        m.log_water([(38.,50.,2.)],"swim","current")
    elif case == "mixed":
        trace(m,"other",50.)
    elif case == "changed_prefix":
        walked.write_bytes(walked.read_bytes().replace(b"exec:original",b"exec:replaced"))
    elif case == "jump":
        (Path(m.dir)/"jumps.tsv").write_bytes(b"src\nchanged\n")
    elif case == "bad_line":
        with walked.open("ab") as f:
            f.write(b"unexpected\n")
    elif case == "cut":
        walked.write_bytes(walked.read_bytes()[:-1])
    elif case == "truncated":
        walked.write_bytes(walked.read_bytes()[:80])
    elif case == "disabled":
        monkeypatch.delenv("NAVDRIVE_INCREMENTAL_SNAPSHOT")
    elif case == "not_menu":
        d.menu_handoff = False
    elif case == "other_command":
        m._snap.pop("repeat_visit")
    elif case == "start_in_tower":
        d.pos = (48.,50.,0.)
    elif case == "off_graph":
        d.pos = (31.,55.,0.)
    elif case == "new_levels":
        navmap.append_tsv(m.path("nogo.tsv"), ["kind","coords","reason"], [["levels","35 50 10","new"]])
    elif case == "level_track":
        walked.write_bytes(walked.read_bytes().replace(b"exec:previous",b"exec:tower"))
        head = walked.read_bytes().split(b"exec:tower")[0]
        walked.write_bytes(head)
        m.log_walked("exec:tower", [(1000+i*.1, 47+i/20,50.,"0x20007") for i in range(41)])
    m.ensure()
    assert not m.build_held() and m.built and not m._snap.get("last_walk_hold")
    if case == "new_water":
        assert m.cls_at(38.,50.) == navmap.WATER
    if case == "off_road":
        assert m.plan((36.,55.), (38.,55.), explore=False).ok


def test_late_barrier_prevents_executor_call(street):
    d, _ = street
    m = d.m
    trace(m, "exec:previous", 50.)
    m.ensure()
    assert m.build_held()
    navmap.append_tsv(m.path("nogo.tsv"), ["kind","coords","reason"], [["avoid","36 50 5","new"]])
    class Ex:
        clock = staticmethod(time.monotonic)
        def walk(self):
            pytest.fail("sent an old route after a new restriction")
    with pytest.raises(navdrive.Stopped, match="map evidence"):
        navdrive._TimedExec(Ex(), lambda *args: None, d).walk()
    d.defer_force("new restriction")
    assert m.in_avoid(36.,50.)


def test_publication_between_confirm_and_walk(street, monkeypatch):
    d, make = street
    m = d.m
    trace(m, "exec:previous", 50.)
    m.ensure()
    assert m.build_held()
    assert navmap.stand_options(m, (44.,50.), [], d.pos)
    first = m._snap["attached"]["folder"]
    newer = make().m
    attrs, keys = navsnap.pre_attrs(newer), set(vars(newer))
    newer.build()
    navsnap.write_snapshot(newer, keys, attrs, navsnap.cache_stat(newer), say=lambda s: None)
    def refuse(*args, **kw):
        pytest.fail("repeated a finished update")
    monkeypatch.setattr(navmap.NavMap, "load_build_cache", refuse)
    monkeypatch.setattr(navsnap_delta, "read_base", refuse)
    d._cur_leg_yd = 500.
    assert d._defer_start("walk")
    d._defer_join("walk")
    assert navsnap.attached(m) and m.built and not m.build_held()
    assert m._snap["attached"]["folder"] != first and not m._snap.get("heavy")
    assert m._inputs_sig_built == m._input_sig() and list(m.gadj) == newer.gadj


@pytest.mark.parametrize("case", ["line", "minimap", "stand", "combined"])
def test_visit_products_preserve_incremental_replan(street, monkeypatch, case):
    d, make = street
    m = d.m
    m._snap.pop("repeat_visit")
    m.ensure()
    assert navsnap.attached(m)
    if case in ("line", "combined"):
        m.line_blocked(620.,500.,640.,500.)
        assert "near_side_skipped" in vars(m)
    if case in ("stand", "combined"):
        assert navmap.stand_options(m, (44.,50.), [], d.pos)
        assert "last_needs_demo" in vars(m) and "stand_search_info" in vars(m)
    if case in ("minimap", "combined"):
        m.log_mmwater([(38.,50.,1.)], "exec:new")
        assert m.obs_counts["mmwater.tsv"][0] == 1
    m.log_water([(38.,50.,2.)],"swim","current")
    m.built = False
    cold = make().m
    cold.build(full=True)
    def forbidden(*args, **kw):
        pytest.fail("visit metadata caused a native map reload")
    monkeypatch.setattr(navmap.NavMap, "load_build_cache", forbidden)
    m.ensure()
    assert m._snap.get("incremental") and list(m.gadj) == cold.gadj
    assert m.cls_at(38.,50.) == navmap.WATER and m.cls == cold.cls
