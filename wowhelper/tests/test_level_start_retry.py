"""Exercise the floor decision through Driver.go_to with an isolated map and no executor input."""
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navdrive
import navmap


START = (50.0, 50.0)
GOAL = (58.0, 50.0)


def setup_driver(tmp_path, monkeypatch, inside=False, mesh_ok=True, normal=False):
    m = navmap.NavMap(1453, mapdir=str(tmp_path), scale=(2, 2))
    navmap.write_tsv(m.path("nogo.tsv"), ["kind", "coords", "reason"], [["levels", "50 50 15", "test levels"]])
    m.build_cache_autosave = False
    m.ensure()
    cfg = navdrive.default_config()
    cfg["levels_single_floor"] = True
    ex = SimpleNamespace(kind="sim", clock=lambda: 0)
    dv = navdrive.Driver(m, ex, lambda text: None, cfg, str(tmp_path))
    dv.pos, dv._indoors = START, inside
    p0 = dict(gpoly=10, x=50.05, y=50.)
    p1 = dict(gpoly=20, x=50.65, y=50.)
    def floors(label, reason, outdoor_choices):
        if inside is False:
            outdoor_choices.extend([p0, p1])
        return p0 if inside is not None else None
    monkeypatch.setattr(dv, "levels_single_floor", floors)
    monkeypatch.setattr(dv, "_mesh3d_check_walkable_segs",
                        lambda paths, min_clr_yd: [{"ok": mesh_ok, "min_clr_yd": 1.2} for path in paths])
    monkeypatch.setattr(m, "zone_way_out", lambda *args: False)
    calls = []
    def plan(name, start, end, **opts):
        cont = opts.get("cont")
        calls.append((name, cont))
        p = navmap.Plan()
        p.ok = normal or cont == p1
        p.level_unknown = not cont and not normal
        p.reason = "level_unknown: multiple lines" if p.level_unknown else "no route"
        if p.ok:
            p.length = 16.
            p.points = [dict(x=x, y=y) for x, y in (START, GOAL)]
        return p
    monkeypatch.setattr(m, "plan", lambda *a, **kw: plan("go", *a, **kw))
    monkeypatch.setattr(m, "plan_approach", lambda *a, **kw: plan("approach", *a, **kw))
    return dv, calls


class GotRoute(Exception):
    """The driver submitted its plan for splitting into movement legs."""


@pytest.mark.parametrize("approach", [False, True])
def test_valid_outdoor_alternative_reaches_leg_selection(tmp_path, monkeypatch, approach):
    dv, calls = setup_driver(tmp_path, monkeypatch)
    def cut(m, points, *args):
        assert (points[-1]["x"], points[-1]["y"]) == GOAL
        raise GotRoute()
    monkeypatch.setattr(navmap, "cut_leg", cut)
    with pytest.raises(GotRoute):
        dv.go_to(GOAL, dv.new_budget(), "test", allow_explore=False, approach=approach)
    assert dv._cont["gpoly"] == 20
    assert all(name == ("approach" if approach else "go") for name, _ in calls)


@pytest.mark.parametrize("problem", ["mesh", "blocked", "stepdown", "invalid_clearance"])
def test_unsafe_outdoor_link_returns_unreached(tmp_path, monkeypatch, problem):
    dv, calls = setup_driver(tmp_path, monkeypatch, mesh_ok=problem != "mesh")
    if problem == "blocked":
        dv.m.shapes.append(dict(kind="circle", cat="avoid", x=51.4, y=50., r=.3))
    if problem == "stepdown":
        monkeypatch.setattr(dv.m, "_against_stepdown", lambda a, b: (a, b))
    if problem == "invalid_clearance":
        monkeypatch.setattr(dv, "_mesh3d_check_walkable_segs", lambda paths, min_clr_yd:
                            [{"ok": True, "min_clr_yd": float("nan")} for _ in paths])
    before = list(dv.m.shapes)
    status, why = dv.go_to(GOAL, dv.new_budget(), "test", allow_explore=False)
    assert status == "failed" and why.startswith("unreached:")
    assert not any(c and c["gpoly"] == 20 for _, c in calls)
    assert dv.m.shapes == before


@pytest.mark.parametrize("inside,reason", [(True, "levels_noway"), (None, "level_unknown")])
def test_unverified_floor_keeps_the_hard_stop(tmp_path, monkeypatch, inside, reason):
    dv, _ = setup_driver(tmp_path, monkeypatch, inside=inside)
    with pytest.raises(navdrive.HardStop) as stopped:
        dv.go_to(GOAL, dv.new_budget(), "test", allow_explore=False)
    assert stopped.value.result == reason


def test_successful_approach_keeps_its_first_plan(tmp_path, monkeypatch):
    dv, calls = setup_driver(tmp_path, monkeypatch, normal=True)
    def cut(*args):
        raise GotRoute()
    monkeypatch.setattr(navmap, "cut_leg", cut)
    with pytest.raises(GotRoute):
        dv.go_to(GOAL, dv.new_budget(), "visit", allow_explore=False, approach=True)
    assert calls == [("approach", None)]
