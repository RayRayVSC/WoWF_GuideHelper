"""Exercise long-walk prefetch in a private map. No executor process, shared logs or game files."""
from pathlib import Path
import gc
import os
import runpy
import sys
import threading

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navdrive
import navleg_read as reader
import navsnap
import navmap


def _new(root):
    m = navmap.NavMap(1453, mapdir=str(root), scale=(20., 10.))
    m.build_cache_autosave = False
    navdrive.Driver(m, None, lambda text: None, navdrive.default_config(), str(root))
    return m


def _track(m, y):
    m.log_walked("exec:" + str(y), [(1000+y*1000+i, 8+i/20, y, "0x20007") for i in range(1201)])


@pytest.fixture
def route(tmp_path, monkeypatch, request):
    monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "1")
    monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF", "1")
    monkeypatch.setattr(navsnap, "rivals", lambda *a, **kw: [])
    monkeypatch.setattr(navsnap, "_free_gb", lambda: 40.)
    monkeypatch.setattr(reader, "START_DELAY", 0.)
    m = _new(tmp_path)
    _track(m, 50)
    if getattr(request, "param", None) == "repeat":
        m.log_walked("exec:prior", [(65000+i*.14, 8+i/20, 50., "0x20007") for i in range(801)])
    if getattr(request, "param", None) in ("levels","repeat"):
        navmap.write_tsv(m.path("nogo.tsv"), ["kind","coords","reason"], [["levels","60 50 12","tower"]])
    attrs, keys = navsnap.pre_attrs(m), set(vars(m))
    m.build()
    m.save_build_cache()
    navsnap.write_snapshot(m, keys, attrs, navsnap.cache_stat(m), say=lambda line: None)
    out = _new(tmp_path)
    navsnap.enable(out, lambda line: None, out.dir)
    out.ensure()
    assert navsnap.attached(out)
    path = [dict(x=x, y=50., mode="run", flags=[], zone=x >= 60.) for x in (8., 48., 60., 68.)]
    leg, full = navmap.cut_leg(out, path, 8., 150., 800.)
    assert not full and reader.eligible(out, path, leg, 800.)
    try:
        yield out, path, leg
    finally:
        navsnap.after_order(out, dry_run=True, checkpoint_full=False)
        if out._snap.get("heavy"):
            navsnap._release_unused_claim(out)
        assert not any(t.name == "nav-leg-read" for t in threading.enumerate())


def _inside(route, monkeypatch, fail_walk=False):
    m, path, leg = route
    stage = reader._stage
    finished = threading.Event()

    def watch(*args):
        try:
            assert threading.current_thread() is not threading.main_thread()
            return stage(*args)
        finally:
            finished.set()

    monkeypatch.setattr(reader, "_stage", watch)
    adj = m.gadj
    with reader.during_walk(m, path, leg, 800.):
        assert finished.wait(4)
        assert m.built and m.gadj is adj and navsnap.attached(m)
        if fail_walk:
            raise RuntimeError("early executor error")


@pytest.mark.parametrize("cancel", [False,True])
def test_builder_collection_while_walking(route, monkeypatch, cancel):
    m, _, _ = route
    seen = []
    flag = threading.Event()
    m._snap["menu_stop"] = type("Stop", (), {"requested": lambda self: flag.is_set()})()
    def collect():
        seen.append((threading.current_thread().name, gc.isenabled(), m.built))
        if cancel:
            flag.set()
    before = gc.isenabled()
    monkeypatch.setattr(navmap, "gc_after_build", collect)
    _inside(route, monkeypatch)
    assert seen == [("nav-leg-read",False,True)]
    assert (reader.KEY in m._snap) != cancel
    assert gc.isenabled() == before
    if cancel:
        assert not os.path.exists(navsnap._lock_path(m))
    m._snap.pop("menu_stop")


@pytest.mark.parametrize("fail", [False,True])
def test_collect_only_new_products_after_prefetch(route, monkeypatch, fail):
    m, _, _ = route
    _inside(route, monkeypatch)
    _track(m, 64)
    m.built = False
    calls = []
    marker = []
    def prime():
        marker.append("prime")
        if fail:
            raise RuntimeError("failed observation writer")
    monkeypatch.setattr(m, "_obs_prime", prime)
    collect = gc.collect
    def count(generation=2):
        calls.append((generation,tuple(marker)))
        return collect(generation)
    monkeypatch.setattr(gc,"collect",count)
    if fail:
        with pytest.raises(RuntimeError,match="failed observation writer"):
            m.ensure()
    else:
        m.ensure()
    assert marker == ["prime"] and vars(m)["_obs_prime"] is prime
    assert [call for call in calls if call[0]==0] == ([] if fail else [(0,("prime",))])


@pytest.mark.parametrize("edit", ["clean", "new_water", "file_replaced", "prefix"])
def test_arrival_revalidates(route, monkeypatch, edit):
    m, _, _ = route
    _inside(route, monkeypatch)
    assert reader.KEY in m._snap, m._snap["events"]
    if edit == "file_replaced":
        builder = Path(m._snap[reader.KEY][0][0])
        st = builder.stat()
        os.utime(builder, ns=(st.st_atime_ns, st.st_mtime_ns+1000000000))
    if edit == "prefix":
        old = Path(m.path("walked.tsv"))
        b = old.read_bytes()
        assert b"exec:50" in b
        old.write_bytes(b.replace(b"exec:50", b"exec:51"))
    _track(m, 64)
    if edit == "new_water":
        m.log_water([(60, 64, 2)], "swim", "new")
    m.built = False
    full = _new(m.dir)
    full.build(full=True)
    read = navsnap.read_checked_pickle
    reads = []
    def checked(p, *args):
        if str(p).endswith("builder.pkl"):
            reads.append(p)
        return read(p, *args)
    monkeypatch.setattr(navsnap, "read_checked_pickle", checked)
    m.ensure()
    assert reader.KEY not in m._snap
    assert (len(reads) == 1) == (edit == "file_replaced")
    assert bool(m._snap.get("incremental")) == (edit != "prefix"), m._snap["events"]
    assert m.cls == full.cls and list(m.gadj) == full.gadj
    if edit == "new_water":
        assert m.cls_at(60, 64) == navmap.WATER
    if edit != "prefix":
        assert not any("checking the full build" in s for s in m._snap["events"])


@pytest.mark.parametrize("cause", ["low", "lost_memory", "locked", "rival", "bad_crc", "walk_error", "stop"])
def test_skips_and_errors_leave_no_extra_claim(route, monkeypatch, cause):
    m, path, leg = route
    if cause == "low":
        monkeypatch.setattr(navsnap, "_free_gb", lambda: 2.8)
    if cause == "lost_memory":
        samples = iter([40., 40.])
        monkeypatch.setattr(navsnap, "_free_gb", lambda: next(samples, 2.8))
    if cause == "locked":
        monkeypatch.setattr(navsnap, "take_lock", lambda *args: False)
    if cause == "rival":
        monkeypatch.setattr(navsnap, "rivals", lambda *args, **kw: [(1, 13., "learner")])
    if cause == "stop":
        m._snap["menu_stop"] = type("Stop", (), {"requested": lambda self: True})()
    if cause == "bad_crc":
        f = Path(m._snap["attached"]["folder"]) / "builder.pkl"
        with f.open("r+b") as stream:
            stream.write(b"damaged")
    before = gc.isenabled()
    if cause == "walk_error":
        with pytest.raises(RuntimeError, match="early executor error"):
            _inside(route, monkeypatch, True)
    else:
        _inside(route, monkeypatch)
    assert gc.isenabled() == before
    assert reader.KEY not in m._snap
    assert not os.path.exists(navsnap._lock_path(m))
    assert m.built and navsnap.attached(m)


def test_short_leg_no_levels_and_unused_work(route, monkeypatch):
    m, path, leg = route
    assert not reader.eligible(m, path, leg, 51.)
    assert not reader.eligible(m, [dict(p, zone=False) for p in path], leg, 800.)
    _inside(route, monkeypatch)
    assert reader.KEY in m._snap
    assert navsnap.after_order(m, dry_run=True, checkpoint_full=False)
    assert not os.path.exists(navsnap._lock_path(m))
    assert reader.KEY not in m._snap


def test_early_arrival_during_read(route, monkeypatch):
    m, path, leg = route
    entered = threading.Event()
    decode = reader._decode
    def slow(p, size, crc, ending, stop):
        entered.set()
        assert ending.wait(3)
        return decode(p, size, crc, ending, stop)
    monkeypatch.setattr(reader, "_decode", slow)
    with reader.during_walk(m, path, leg, 800.):
        assert entered.wait(3)
    assert reader.KEY not in m._snap and not os.path.exists(navsnap._lock_path(m))


def test_release_optional_buffer_before_memory_check(route, monkeypatch):
    m, _, _ = route
    _inside(route, monkeypatch)
    assert reader.KEY in m._snap
    def enough(required):
        return reader.KEY not in m._snap
    monkeypatch.setattr(navsnap, "_builder_fits_memory", enough)
    _track(m, 64)
    m.built = False
    m.ensure()
    assert m._snap.get("incremental") and reader.KEY not in m._snap
    assert not any("using builder decoded" in s for s in m._snap["events"])


@pytest.mark.parametrize("route", ["levels","repeat"], indirect=True)
@pytest.mark.parametrize("block", [False, True])
def test_actual_driver_replans_before_entering_levels(route, monkeypatch, tmp_path, block, request):
    m, _, _ = route
    lib = runpy.run_path(str(Path(navmap.__file__).resolve().parent / "tests/navdrive_legacy_tests.py"),
                         init_globals=vars(navdrive).copy())
    log = []
    m._snap["log"] = log.append
    stage = reader._stage
    finished = threading.Event()
    def watch(*args):
        try:
            stage(*args)
        finally:
            finished.set()
    monkeypatch.setattr(reader, "_stage", watch)

    class Walker(lib["_Fake16"]):
        def walk(self, route_path, max_s=60., shot=None, fall_ms=600):
            start = self.x
            res = super().walk(route_path, max_s, shot, fall_ms)
            if len(self.walks) == 1:
                assert finished.wait(3), log
                if block:
                    navmap.append_tsv(m.path("nogo.tsv"), ["kind","coords","reason"],
                                      [["avoid","55 50 5","street closed during walk"]])
            trail = Path(self.outdir) / ("leg_%d.csv" % len(self.walks))
            with trail.open("w", newline="\n") as stream:
                stream.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n")
                for i in range(round(20*(self.x-start))+1):
                    stream.write("%d,%.5f,50,0,7.0,0x20007,0x0,1,0.00,W,40\n" % (i*140, start+i/20))
            res.update(csv=str(trail), flags1="0x20007", mmzoom="5", mmset="out", arr_err_yd="0.01")
            return res

    ex = Walker(str(tmp_path / "out"), 1453, (8.,50.), [])
    cfg = navdrive.default_config()
    cfg.update(leg_seed_yd=800., leg_max_yd=800., explore_enabled=False, rule1_run_all=True)
    monkeypatch.setattr(navdrive, "make_context", lambda *a, **kw: (m, ex, log.append, cfg, m.dir, None))
    rc = navdrive.main(["--dry-run", "--from", "8", "50", "go", "68", "50"])
    print("\n".join(log))
    assert any("decoded builder while walking" in line for line in log)
    assert any("levels zone ahead" in line for line in log)
    assert ex.walks[0][-1]["x"] == 48.
    if block:
        assert rc != 0 and len(ex.walks) == 1
    else:
        assert rc == 0 and len(ex.walks) == 2 and ex.walks[1][-1]["x"] == 68.
        assert any("using builder decoded during walk" in line for line in log)
        repeat = request.node.callspec.params["route"] == "repeat"
        assert any("repeated street nodes" in line for line in log) == repeat


@pytest.mark.parametrize("condition", ["clear", "water", "low_memory", "error"])
def test_long_departure_leaving_levels(route, monkeypatch, condition):
    m, path, leg = route
    # Only the already dispatched 800 yards have a levels-zone point.
    for q in path + leg:
        q["zone"] = q["x"] == 8.
    assert not any(q.get("zone") for q in navmap.rest_after_leg(m, path, leg))
    assert reader.eligible(m, path, leg, 800.)
    assert not reader.eligible(m, path, leg, 200.)
    assert not reader.eligible(m, path, path, 1200.)
    if condition == "low_memory":
        monkeypatch.setattr(navsnap, "_free_gb", lambda: 2.8)
    if condition == "error":
        with pytest.raises(RuntimeError, match="early executor error"):
            _inside(route, monkeypatch, fail_walk=True)
    else:
        _inside(route, monkeypatch)
    assert not m._snap.get("street_leg")
    assert (reader.KEY in m._snap) == (condition in ("clear", "water"))
    if condition in ("low_memory", "error"):
        return
    _track(m, 64)
    if condition == "water":
        m.log_water([(60, 64, 2)], "swim", "new")
    m.built = False
    full = _new(m.dir)
    full.build(full=True)
    m.ensure()
    assert reader.KEY not in m._snap
    assert any("using builder decoded during walk" in s for s in m._snap["events"])
    assert m.cls == full.cls and list(m.gadj) == full.gadj
    if condition == "water":
        assert m.cls_at(60, 64) == navmap.WATER
