"""Exercise the next menu order and an interrupted prefetch on a temporary city."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navmap
import navleg_read
import navleg_road
import navlastwalk
import navsnap
import navdrive
from test_leg_read import route, _new, _inside


def test_exercises_the_selected_sources():
    for module in (navleg_read, navleg_road, navlastwalk, navsnap):
        assert Path(module.__file__).resolve().parent == Path(__file__).resolve().parents[1]


def append_trip(m, y=50.):
    src = "exec:again"
    m.log_walked(src, [(110000+i*.1, 8+i/20, y, "0x20007") for i in range(1201)])
    m.log_mmwater([(23., 52., 2.)], src)
    m.log_cover([(20., 50.), (21., 50.)], src)
    m.log_void([(18., 51., 1.)], src)
    m.log_open([(11., 50., "G", 2., 3.)], src)
    m.log_stepdown(12., 50., 12.2, 50., 205, 0., src)
    m.log_jump(38., 50., 0., "ok", src)
    m.built = False


@pytest.mark.parametrize("case", ["seven", "swim", "different", "avoid", "batch", "disabled", "changed_again"])
def test_repeated_street_on_next_confirm(route, case, monkeypatch):
    original, _, _ = route
    folder = original.dir
    n = len(original.gx)
    cfg = navdrive.default_config()
    m = navmap.NavMap(1453, mapdir=folder, scale=(20., 10.))
    m.build_cache_autosave = False
    d = navdrive.Driver(m, None, lambda msg: None, cfg, folder)
    d.cfg.update(deferred_ingest_enabled=True, lazy_build_enabled=(case != "disabled"))
    d.pos, d._defer_active, d.menu_handoff = (68., 50., 180.), True, True
    navsnap.enable(m, lambda msg: None, folder, cfg)
    if case != "batch":
        m._snap["repeat_visit"] = d
    append_trip(original, 50.1 if case == "different" else 50.)
    if case == "swim":
        original.log_water([(26., 50., 2.)], "swim", "new")
    if case == "avoid":
        navmap.append_tsv(m.path("nogo.tsv"), ["kind","coords","reason"], [["avoid","27 50 4","new"]])
    if case == "changed_again":
        build = navmap.NavMap.build
        def race(self, *args, **kwargs):
            result = build(self, *args, **kwargs)
            if self is m and not getattr(race, "hit", False):
                race.hit = True
                original.log_water([(26., 50., 2.)], "swim", "racing")
            return result
        monkeypatch.setattr(navmap.NavMap, "build", race)
    try:
        m.ensure()
        assert not m.build_held() and not navsnap.attached(m)
        assert m._inputs_sig_built == m._input_sig()
        assert "repeat_visit" not in m._snap and "_graph_nodes" not in vars(m)
        expected = _new(folder)
        expected.build(full=True)
        assert m.cls == expected.cls and m.cover == expected.cover and m.jumps == expected.jumps
        if case in ("swim", "changed_again"):
            assert m.cls_at(26.,50.) == navmap.WATER
        if case == "avoid":
            assert m.in_avoid(27.,50.)
        if case in ("seven", "swim", "changed_again"):
            assert m._snap.get("pending_lines") == len(expected.gx)-n > 0
            assert len(m.gx) == n and m._snap.get("incremental")
            assert m.save_build_cache() is None
            with pytest.raises(ValueError, match="pending"):
                navsnap.write_snapshot(m, set(), {}, None)
            if case == "seven":
                plan = m.plan((68.,50.), (43.,50.), explore=False)
                normal = expected.plan((68.,50.), (43.,50.), explore=False)
                assert plan.ok and plan.points == normal.points
            m.built = False
            m.ensure()
        assert not m._snap.get("pending_lines")
        assert m.gx == expected.gx and list(m.gadj) == expected.gadj
    finally:
        navsnap.after_order(m, dry_run=True, checkpoint_full=False)
        if m._snap.get("heavy"):
            navsnap._release_unused_claim(m)


@pytest.mark.parametrize("early", ["evicted", "no_budget", "exception"])
def test_preload_unavailable_does_not_duplicate_road(route, monkeypatch, early):
    m, path, leg = route
    n = len(m.gx)
    if early == "exception":
        with pytest.raises(RuntimeError, match="early executor"):
            _inside(route, monkeypatch, fail_walk=True)
    else:
        if early == "no_budget":
            with monkeypatch.context() as low:
                low.setattr(navsnap, "_free_gb", lambda: 0.)
                _inside(route, low)
        else:
            _inside(route, monkeypatch)
            assert navleg_read.KEY in m._snap
            navleg_read.discard(m)
    assert navleg_read.KEY not in m._snap
    append_trip(m)
    m.ensure()
    assert m._inputs_sig_built == m._input_sig()
    assert "street_leg" not in m._snap
    if early == "exception":
        assert not m._snap.get("pending_lines") and len(m.gx) > n
    else:
        assert m._snap.get("pending_lines") and len(m.gx) == n
        m.built = False
        m.ensure()
        assert len(m.gx) > n and not m._snap.get("pending_lines")


def test_original_street_must_also_clear_floor_buffer(route, monkeypatch):
    m, _, _ = route
    _inside(route, monkeypatch)
    n = len(m.gx)
    # Old line exactly touches the three-yard margin, new trace clears it by .1 yd.
    shape = dict(kind="circle", cat="levels", x=30., y=48.7, r=10.)
    saved = navmap.NavMap.read_nogo
    def near_tower(self):
        return saved(self) + [shape.copy()]
    monkeypatch.setattr(navmap.NavMap, "read_nogo", near_tower)
    import street_continuation
    assert not street_continuation.outside_levels(m, [(160,500),(1360,500)])
    assert street_continuation.outside_levels(m, [(160,500.1),(1360,500.1)])
    old = [(160+i,500.,False,i*.1,False) for i in range(1201)]
    new = [(160+i,500.1,False,i*.1,False) for i in range(1201)]
    from types import SimpleNamespace
    polys = [old,new]
    view = SimpleNamespace(exec_polys=polys, _wcache={"polys":polys}, shapes=[shape], _gr={"shapes":[shape]},
                           gx=[1.]*n, _graph_prefix=lambda nodes:n, read_nogo=m.read_nogo, to_yd=m.to_yd)
    assert not navleg_road.redundant(view,1,len(old),dict(gx=[1.]*(n+1),gkind=[navmap.VERIFIED]*(n+1)))
