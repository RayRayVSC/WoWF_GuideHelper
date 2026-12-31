"""A clean repeat reuses proven roads. Any doubt about traversal must fall back."""
from pathlib import Path
import shutil
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import navmap
import navsnap as ns
import navsnap_delta as delta
import navstreetview as roads


@pytest.fixture
def city(tmp_path, monkeypatch):
    monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "1")
    monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF", "1")
    monkeypatch.setattr(ns, "_free_gb", lambda: 41.)
    monkeypatch.setattr(ns, "rivals", lambda *a, **kw: [])
    assert all(Path(k.__file__).parent == ROOT for k in (ns, navmap, roads, delta))
    def new(path=tmp_path):
        m = navmap.NavMap(1453, mapdir=str(path), scale=(20., 10.))
        m.build_cache_autosave = False
        return m
    initial = new()
    initial.log_walked("exec:original", [(1000+i*.1, 31+i/20, 50., "0x20007") for i in range(601)])
    initial.log_mmwater([(10., 10., 7.)], "compact:old")
    initial.log_void([(25., 25., .6)], "old")
    initial.log_open([(15., 50., "G", 2., 3.)], "old")
    initial.log_jump(36., 50., 0., "ok", "old")
    initial.log_stepdown(34., 50., 34.1, 50., 205, 0., "old")
    initial.log_cover([(25., 50.)], "old")
    navmap.write_tsv(initial.path("nogo.tsv"), ["kind","coords","reason"],
                     [["levels","48 50 5","tower"], ["circle","77 64 4","danger"]])
    initial = new()
    attrs, keys = ns.pre_attrs(initial), set(vars(initial))
    initial.build()
    initial.save_build_cache()
    ns.write_snapshot(initial, keys, attrs, ns.cache_stat(initial))
    assert (tmp_path/"cache"/roads.MARKER).exists()
    m = new()
    m.log_walked("exec:repeat", [(8000+i*.1, 31+i/20, 50., "0x20007") for i in range(601)])
    m.log_stepdown(43., 50., 43.13, 50., 209, 0., "new")
    m.log_mmwater([(11., 10., 3.)], "new")
    m.log_void([(27., 25., .6)], "new")
    m.log_cover([(42., 50.)], "new")
    m.log_open([(15., 50., "G", 2., 3.)], "new")
    m.log_jump(41., 50., 1., "ok", "new")
    m = new()
    ns.enable(m, print, str(tmp_path))
    m._snap["street_order"] = "visit"
    try:
        yield m, initial, new, tmp_path
    finally:
        if m._snap.get("heavy"):
            ns._release_unused_claim(m)


def reference(city):
    # Ordinary new terrain build on the identical, frozen set of recorded roads.
    m, initial, new, root = city
    folder = root / "oracle"
    folder.mkdir()
    for src in root.glob("*.tsv"):
        shutil.copyfile(src, folder/src.name)
    with (folder/"walked.tsv").open("r+b") as f:
        f.truncate(initial._wcache["offset"])
    expected = new(folder)
    expected.build(full=True)
    return expected


@pytest.mark.parametrize("kind", ["visit", "go"])
def test_first_plan_all_layers(city, monkeypatch, kind):
    m, original, new, root = city
    m._snap["street_order"] = kind
    oracle = reference(city)
    base_sig = ns.current(m)[1]["inputs"]
    f, meta, reason = ns.current(m)
    assert not ns.why_stale(m,f,meta,ns.pre_attrs(m),check_inputs=False)
    assert roads.changes(meta,m._input_sig(),m._cell_sig())
    assert roads._marker(m)["origin"] == roads.fingerprint(f,meta)
    def reject(*a, **k):
        pytest.fail("loaded a builder")
    monkeypatch.setattr(ns, "_try_incremental_build", reject)
    monkeypatch.setattr(navmap.NavMap, "load_build_cache", reject)
    monkeypatch.setattr(navmap.NavMap, "_build_graph", reject)
    m.ensure()
    assert m._snap["attached"]["street"]
    assert ns._norm(m._inputs_sig_built) == base_sig != ns._norm(m._input_sig())
    assert len(m.gx) == len(original.gx)
    m.gadj._cap = 1
    assert m.build_info["street_rows"] > 0
    assert m.gadj.reach(1) == original.reachable_nodes((31.05, 50.))
    for attr in ("gx","gy","gzone","cls","cover","wdist","odist","water_src","seed_suspect","exact_cells",
                 "open","void","stepdown_air","stepdowns","jumps","gfailed","against_unproven_edges",
                 "gclr","gwside","ghash","shapes","closed","contacts"):
        assert getattr(m,attr) == getattr(oracle,attr), attr
    for i in range(len(m.gx)):
        assert m.gadj[i] == oracle.gadj[i]
        assert m.gadj_all[i] == oracle.gadj_all[i]
    for a, b in [((32.,50.), (59.,50.)), ((59.,50.), (32.,50.)), ((39.,50.), (77.,64.))]:
        p, q = m.plan(a,b), oracle.plan(a,b)
        assert (p.ok,p.points,p.reason,p.length) == (q.ok,q.points,q.reason,q.length)
        assert p.ok == (b != (77.,64.))
    assert m.save_build_cache() is None
    assert list(m.gadj) == oracle.gadj
    with pytest.raises(ValueError, match="temporary"):
        ns.write_snapshot(m, (), {}, None)
    assert ns.current(m)[1]["inputs"] == base_sig
    assert "dry run" in ns.after_order(m, dry_run=True, checkpoint_full=False)


@pytest.mark.parametrize("case", ["hazard", "level", "closed", "swim", "water_near", "drop", "jump",
                                   "stall", "truncated", "rewrite", "partial", "crc", "marker", "no_menu",
                                   "batch", "forced", "low_memory", "memory_unknown", "race", "disabled"])
def test_decline_without_changing_map(city, monkeypatch, case):
    m, original, new, d = city
    if case in ("hazard","level"):
        with (d/"nogo.tsv").open("a") as f:
            f.write(("levels" if case == "level" else "circle")+"\t39 50 5\tchanged\n")
    elif case == "closed":
        (d/"closed_edges.tsv").write_bytes(b"x0\ty0\tx1\ty1\n")
    elif case == "swim":
        m.log_water([(39.,50.,1.)], "swim", "new")
    elif case == "water_near":
        new().log_mmwater([(39.,50.6,3.)], "new")
    elif case == "drop":
        m.log_stepdown(39.,50.,39.2,50.,650,0.,"new","drop")
    elif case == "jump":
        m.log_jump(36.,50.,0.,"failed","new")
    elif case == "stall":
        m.log_stall(36.,50.,0.,"new","ground=VERIFIED")
    elif case == "truncated":
        (d/"walked.tsv").write_bytes(b"seg\n")
    elif case == "rewrite":
        with (d/"walked.tsv").open("r+b") as f:
            f.seek(52)
            f.write(b"x")
    elif case == "partial":
        with (d/"stepdown.tsv").open("ab") as f:
            f.write(b"partial")
    elif case == "crc":
        with (d/"cache"/roads.FILENAME).open("r+b") as f:
            f.seek(15)
            f.write(b"bad")
    elif case == "marker":
        (d/"cache"/roads.MARKER).write_text("{}")
    elif case == "race":
        read = roads.refresh
        def update(*args):
            view = read(*args)
            m.log_stall(39.,50.,0.,"race")
            return view
        monkeypatch.setattr(roads, "refresh", update)
    elif case in ("low_memory","memory_unknown"):
        monkeypatch.setattr(ns,"_free_gb", lambda: None if case=="memory_unknown" else 2.)
    elif case == "forced":
        monkeypatch.setenv("NAVMAP_FULL_BUILD", "1")
    elif case == "no_menu":
        monkeypatch.delenv("NAVDRIVE_MENU_HANDOFF")
    elif case == "disabled":
        monkeypatch.delenv("NAVDRIVE_INCREMENTAL_SNAPSHOT")
    elif case == "batch":
        m._snap.pop("street_order")
    assert roads.try_attach(m) is None
    assert not ns.attached(m) and not hasattr(m, "gx") and not m.built


def test_ordinary_builder_receives_declined_changes(city):
    m, original, new, root = city
    m.log_water([(40.,50.,2.)],"swim","new")
    expected = new()
    expected.build(full=True)
    m.ensure()
    assert not ns.attached(m)
    assert m.cls == expected.cls and m.gx == expected.gx
    assert m.cls_at(40.,50.) == navmap.WATER
    assert not m.plan((32.,50.),(59.,50.)).ok


def test_context_stop_propagates(city):
    m, original, new, root = city
    class Stopped(Exception):
        pass
    class Stop:
        def read(self,*a):
            raise Stopped("halt")
    m._snap["menu_stop"] = Stop()
    with pytest.raises(Stopped):
        roads.try_attach(m)
    assert not m.built and not ns.attached(m)


def test_preparation_is_not_permission_to_use_stale_graph(city, monkeypatch):
    import navprime
    m, _, _, _ = city
    monkeypatch.setattr(navprime, "_pending", None)
    navprime.prepare(m)
    assert navprime._pending and not ns.attached(m) and not m.built
    m.log_stall(39., 50., 0., "after_preparation", "ground=VERIFIED")
    assert roads.try_attach(m) is None
    assert not m.built and not ns.attached(m)


def test_prepared_view_is_consumed_once(city, monkeypatch):
    import navprime
    m, _, _, _ = city
    monkeypatch.setattr(navprime, "_pending", None)
    navprime.prepare(m)
    assert navprime._pending
    m.ensure()
    assert navprime._pending is None and m._snap["attached"]["street"]


def test_ordinary_refresh_after_hazard_on_route(city):
    m, _, new, _ = city
    m.ensure()
    assert m._snap["attached"]["street"]
    m.log_water([(40., 50., 2.)], "swim", "new")
    m.built = False
    expected = new()
    expected.build(full=True)
    m.ensure()
    assert not ns.attached(m)
    assert m.cls == expected.cls and m.gx == expected.gx
    assert not m.plan((32.,50.), (59.,50.)).ok


def test_disallowed_commands_cannot_request_view(city):
    m, _, _, _ = city
    for cmd in ("campaign", "learn", "anything", True):
        m._snap["street_order"] = cmd
        assert roads.try_attach(m) is None
        assert not m.built and not ns.attached(m)


@pytest.mark.parametrize("basis", ["published", "street"])
def test_second_scan_sees_updates_without_build(city, monkeypatch, basis):
    from types import SimpleNamespace
    import navdrive
    m, original, new, root = city
    if basis == "published":
        for name, size, ts in original._inputs_sig_built:
            if name not in roads.ALLOWED:
                continue
            with (root/name).open("r+b") as file:
                file.truncate(size)
            import os
            os.utime(root/name, ns=(ts, ts))
    m.ensure()
    assert ns.attached(m) and bool(m._snap["attached"].get("street")) == (basis == "street")
    original_graph = m.gadj
    old_track = m._wcache["offset"]
    first, second = root/"first.txt", root/"second.txt"
    first.write_text("24.0 24.0 G 2.0\n24.1 24.0 G 2.0\n")
    second.write_text("24.0 24.0 G 2.0\n24.1 24.0 X 0.0\n")
    scans = iter([first, second])
    log = []
    d = SimpleNamespace(m=m, cfg={}, stats={}, session="test", leg_no=1, log=log.append,
                        mm_parked_reading=lambda *a: False, pos=(24.,24.,0.),
                        ex=SimpleNamespace(wait=lambda t: None,
                            mmscan=lambda: dict(file=str(next(scans)),result="ok",mode="in")))
    monkeypatch.setattr(m,"build",lambda *a,**kw: pytest.fail("unnecessary graph refresh"))
    assert navdrive.Driver.look(d, "connector: start off the graph") == 2
    assert "removed 1" in log[-1]
    assert m.built and m.gadj is original_graph and roads.before_look(m)
    oracle = new() if basis=="published" else reference(city)
    oracle.ensure()
    assert m.open == oracle.open and m.open_seen == oracle.open_seen and m.cover == oracle.cover
    assert m._wcache["offset"] == old_track and old_track == oracle._wcache["offset"]
    assert m.grid_cell(24.,24.) in m.open
    assert m.grid_cell(24.1,24.) not in m.open_seen


@pytest.mark.parametrize("case", ["water", "fall", "tampered", "race", "missing"])
def test_scan_does_not_discard_restrictions(city, monkeypatch, case):
    m, _, new, root = city
    m.ensure()
    path = root/"sample.txt"
    path.write_text("24.0 24.0 G 2.0\n"+("24.1 24.0 W 0.0\n" if case=="water" else ""))
    old = roads.before_look(m)
    assert old
    result = navmap.ingest_mmscan(m, {"file":str(path)}, (24.,24.,0.), "look:test:1")
    if case=="fall":
        m.log_fall(39.,50.,39.2,50., "fall")
    elif case=="tampered":
        with (root/"open.tsv").open("r+b") as f:
            f.seek(13)
            f.write(b"bad")
    elif case=="missing":
        del m._obs_dedup["open.tsv"]
    elif case=="race":
        original = ns._read_coverage
        def changed(*a,**kw):
            data = original(*a,**kw)
            m.log_stall(39.,50.,0.,"new")
            return data
        monkeypatch.setattr(ns, "_read_coverage", changed)
    assert not roads.after_look(m, old, result)
    assert not m.built


def test_known_water_on_scan_changes_coverage_only(city):
    m, _, _, root = city
    m.ensure()
    path = root/"sample.txt"
    path.write_text("10.0 10.0 W 0.0\n")
    old = roads.before_look(m)
    size = (root/"mmwater.tsv").stat().st_size
    result = navmap.ingest_mmscan(m, {"file":str(path)}, (10., 10., 0.), "look:test:1")
    assert result["water"] == 1 and result["blind"]
    assert size == (root/"mmwater.tsv").stat().st_size
    assert roads.after_look(m, old, result) and m.built
    assert m.cls_at(10.,10.) == navmap.WATER
