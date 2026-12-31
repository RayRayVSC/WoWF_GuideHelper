"""Use a private Stormwind-sized cache identity and tiny, independently buildable roads."""
from pathlib import Path
import json
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navsnap
import navmap
import navdrive


def fresh():
    m = navmap.NavMap(1453, scale=(2.,2.))
    m.build_cache_autosave = False
    navdrive.Driver(m, None, lambda line: None, {}, m.dir)
    return m


def seed(root, mp, builder):
    mp.setattr(navmap, "NAVROOT", str(root))
    mp.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "1" if builder else "0")
    mp.setenv("NAVDRIVE_MENU_HANDOFF", "1")
    mp.setattr(navsnap, "cache_stat", lambda m: [3062581130, 100])
    mp.setattr(navsnap, "_free_gb", lambda: 33.9)
    mp.setattr(navsnap, "rivals", lambda *a, **kw: [])
    mp.setattr(navsnap, "walk_in_progress", lambda: False)
    m = fresh()
    for y in (50,77):
        m.log_walked("exec:lane%d" % y, [(i,50+i*.5,y,"0x20007") for i in range(44)])
    m.log_cover([(52,50)], "old")
    keys, attrs = set(vars(m)), navsnap.pre_attrs(m)
    m.build()
    navsnap.write_snapshot(m, keys, attrs, navsnap.cache_stat(m), say=lambda line: None)
    return m


def route(m):
    p = m.plan((52,77),(69,77), explore=False)
    assert p.ok
    return p.points, m.route_side_stats(p.points)


@pytest.mark.parametrize("builder", [False, True])
@pytest.mark.parametrize("operation", ["append", "rewrite", "delete"])
def test_only_coverage_changed_uses_snapshot_and_current_observations(tmp_path, monkeypatch, builder, operation):
    source = seed(tmp_path, monkeypatch, builder)
    if operation != "append":
        Path(source.path("mmcover.tsv")).unlink()
    if operation != "delete":
        source.log_cover([(69,77),(69,77)], "new")
    reference = fresh()
    reference.build(full=True)
    expected = route(reference)
    reader = fresh()
    navsnap.enable(reader, lambda line: None, reader.dir)
    monkeypatch.setattr(navsnap, "_free_gb", lambda: 2.8)
    def unexpected(*a, **kw):
        pytest.fail("requested the full-map lock for a coverage-only update")
    monkeypatch.setattr(navsnap, "take_lock", unexpected)
    reader.ensure()
    assert navsnap.attached(reader) and reader.cover == reference.cover
    assert reader.uncovered([(69,77)], r=1.) == reference.uncovered([(69,77)], r=1.)
    assert reader.uncovered([(52,50)], r=1.) == reference.uncovered([(52,50)], r=1.)
    assert route(reader) == expected


@pytest.mark.parametrize("builder", [False, True])
def test_coverage_only_finish_and_automatic_worker_need_no_heavy_refresh(tmp_path, monkeypatch, builder):
    source = seed(tmp_path, monkeypatch, builder)
    original = navsnap.current(source)[0]
    source.log_cover([(69,77)], "new")
    m = fresh()
    navsnap.enable(m, lambda line: None, m.dir)
    def unexpected(*a, **kw):
        pytest.fail("scheduled a background rebuild")
    monkeypatch.setattr(navsnap, "spawn_learner", unexpected)
    assert "no learner needed" in navsnap.after_order(m, checkpoint_full=False)
    # Exercise the real learner decision if the order was already scheduled.
    def context(args, **kwargs):
        child = fresh()
        return child, None, print, {"_rival_fn":lambda excluded: []}, child.dir, None
    monkeypatch.setattr(navdrive, "make_context", context)
    with subprocess.Popen([sys.executable, "-B", "-c", "pass"]) as exited:
        assert exited.wait(8) == 0
    monkeypatch.setattr(navsnap, "_free_gb", unexpected)
    assert navsnap.learn(1453, after_pid=exited.pid, cfg_over={"compact_learn_mem_wait_s":0}) == 0
    assert navsnap.current(source)[0] == original


@pytest.mark.parametrize("edit", ["coverage", "water"])
def test_edit_during_coverage_read_is_observed_before_planning(tmp_path, monkeypatch, edit):
    source = seed(tmp_path, monkeypatch, True)
    source.log_cover([(69,77)], "new")
    read = navsnap._read_coverage
    def change(nav, *args):
        monkeypatch.setattr(navsnap, "_read_coverage", read)
        cover = read(nav, *args)
        if edit == "water":
            source.log_water([(60,50,2.5)], "swim", "during read")
        else:
            source.log_cover([(56,54)], "during read")
        return cover
    monkeypatch.setattr(navsnap, "_read_coverage", change)
    expected_meta = (Path(navsnap.current(source)[0])/"meta.json").read_bytes()
    reader = fresh()
    navsnap.enable(reader, lambda line: None, reader.dir)
    reader.ensure()
    expected = fresh()
    expected.build(full=True)
    assert reader.cover == expected.cover and route(reader) == route(expected)
    assert reader.plan((52,50),(69,50), explore=False).ok == (edit != "water")
    assert navsnap.attached(reader) == (edit == "coverage")
    assert (Path(navsnap.current(source)[0])/"meta.json").read_bytes() == expected_meta


@pytest.mark.parametrize("other", ["water", "setting", "checkpoint", "graph_file"])
def test_mixed_or_unusable_inputs_keep_background_work(tmp_path, monkeypatch, other):
    source = seed(tmp_path, monkeypatch, True)
    source.log_cover([(69,77)], "new")
    if other == "water":
        source.log_water([(60,50,2.5)], "swim", "last order")
    elif other == "setting":
        (Path(source.dir)/"fixture_setting.json").write_text("{}")
    elif other == "checkpoint":
        monkeypatch.setattr(navsnap, "cache_stat", lambda m: [3062581150,101])
    else:
        (Path(navsnap.current(source)[0])/"adj_w.npy").unlink()
    reader = fresh()
    navsnap.enable(reader, lambda line: None, reader.dir)
    assert "dry run: no learner started" in navsnap.after_order(reader, dry_run=True, checkpoint_full=False)
    assert navsnap._snapshot_for_order(reader, navsnap.pre_attrs(reader))[2] is not None


def test_manual_learner_still_obeys_full_budget(tmp_path, monkeypatch):
    source = seed(tmp_path, monkeypatch, True)
    source.log_cover([(69,77)], "new")
    monkeypatch.setattr(navdrive, "make_context", lambda *args, **kw: (fresh(), None, print, {}, source.dir, None))
    monkeypatch.setattr(navmap.NavMap, "load_build_cache", lambda *args: pytest.fail("cold load under budget"))
    assert navsnap.learn(1453, cfg_over={"compact_learn_mem_wait_s":0,"_rival_fn":lambda excluded: []}) == 3


def test_rejected_snapshot_schedules_repair_and_replacement_is_usable(tmp_path, monkeypatch):
    source = seed(tmp_path, monkeypatch, True)
    source.log_cover([(65,77)], "before read")
    original = Path(navsnap.current(source)[0])
    index = original/"adj_indptr.npy"
    with index.open("r+b") as f:
        f.seek(-1, 2)
        value = f.read(1)[0]
        f.seek(-1, 2)
        f.write(bytes([value ^ 1]))
    reader = fresh()
    navsnap.enable(reader, lambda line: None, reader.dir)
    monkeypatch.setattr(navsnap, "_free_gb", lambda: 2.8)
    with pytest.raises(RuntimeError, match="memory"):
        reader.ensure()
    assert "dry run: no learner started" in navsnap.after_order(reader, dry_run=True, checkpoint_full=False)
    assert (original/navsnap.BAD_GRAPH).is_file()
    monkeypatch.setattr(navdrive, "make_context", lambda *args, **kw: (fresh(), None, print, {}, source.dir, None))
    monkeypatch.setattr(navsnap, "_free_gb", lambda: 64.)
    monkeypatch.setattr(navsnap.MemWatch, "start", lambda self: self)
    with subprocess.Popen([sys.executable, "-B", "-c", "pass"]) as exited:
        assert exited.wait(8) == 0
    assert navsnap.learn(1453, after_pid=exited.pid, no_save=True, cfg_over={"_rival_fn":lambda excluded: []}) == 0
    new = fresh()
    navsnap.enable(new, lambda line: None, new.dir)
    new.ensure()
    assert navsnap.attached(new) and Path(navsnap.current(new)[0]) != original
    assert new.uncovered([(65,77)],r=1) is None


@pytest.mark.parametrize("growing", [False, True])
def test_full_budget_uses_checkpoint_size_after_lock_handoff(tmp_path, monkeypatch, growing):
    seed(tmp_path, monkeypatch, False)
    m = fresh()
    state = [100 if growing else 3062581130]
    monkeypatch.setattr(navsnap, "cache_stat", lambda nav: [state[0], 101])
    monkeypatch.setattr(navdrive, "make_context", lambda *a, **kw:(m,None,print,{},m.dir,None))
    monkeypatch.setattr(navsnap.MemWatch, "start", lambda self: self)
    take = navsnap.take_lock
    def claim(nav, role):
        state[0] = 3062581130 if growing else 100
        return take(nav, role)
    monkeypatch.setattr(navsnap, "take_lock", claim)
    calls = []
    build = m.build
    def ordinary(*args, **kw):
        calls.append(state[0])
        return build(*args, **kw)
    monkeypatch.setattr(m, "build", ordinary)
    rc = navsnap.learn(1453, no_save=True, cfg_over={"compact_learn_mem_wait_s":0,"_rival_fn":lambda excluded: []})
    assert rc == (3 if growing else 0)
    assert calls == ([] if growing else [100])


def test_coverage_reader_matches_normal_tsv_parsing(tmp_path, monkeypatch):
    m = seed(tmp_path, monkeypatch, True)
    (Path(m.dir)/"mmcover.tsv").write_bytes(
        b"# recorded with optional columns\r\n\r\nsrc\tx\ty\tx\r\n"
        b"ok\t99\t3.25\t2.5\r\n# ignore this\nshort\t7.5\t8\n"
        b"other\t1\tbad\t4\nnegative\t3\t-4\t-1.5")
    full = fresh()
    full.build(full=True)
    assert len(full.cover) == 2 and navsnap._read_coverage(m) == full.cover


@pytest.mark.parametrize("damage", ["wrong_dtype", "missing_descriptor"])
def test_optional_header_damage_preserves_planning_weights(tmp_path, monkeypatch, damage):
    import navsnap_delta
    source = seed(tmp_path, monkeypatch, True)
    folder = Path(navsnap.current(source)[0])
    path = folder/"meta.json"
    meta = json.loads(path.read_text())
    if damage == "wrong_dtype":
        desc = meta["builder_vectors"]["adj_w"]
        assert desc[0] == "<f8"
        desc[0] = "<i8"
        with pytest.raises(ValueError, match="descriptor"):
            navsnap_delta.map_vector(str(folder/"adj_w.npy"), desc, meta["adj_entries"])
    else:
        del meta["builder_vectors"]["adj_w"]
    path.write_text(json.dumps(meta))
    source.log_cover([(69,77)], "new")
    reader = fresh()
    navsnap.enable(reader, lambda line: None, reader.dir)
    reader.ensure()
    assert navsnap.attached(reader)
    assert list(reader.gadj) == source.gadj
    assert route(reader)[0] == route(source)[0]
