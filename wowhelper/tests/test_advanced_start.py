"""Measured transfer at 09:49. Reject unproven projection, independent stops and new hazards."""
import copy
from types import SimpleNamespace

import pytest

import navmap
import navportalstep as steps

PORTAL = dict(src="demo:garion_1116", x0=48.7272, y0=88.1252, x1=48.174, y1=88.1972)


def verified(length):
    return dict(graph=True, len=length, ver=length, unk=0, seed=0, suspect=0, noexp=0)


@pytest.fixture
def entry(tmp_path, monkeypatch):
    m = navmap.NavMap(1453, mapdir=str(tmp_path), scale=(17.7, 11.8))
    m.built = True
    m.shapes = [dict(cat="levels", kind="circle", x=48.8, y=86.7, r=38.)]
    m.cls = {}
    m.stepdowns = [(None, None, None, [48.714, 88.1456, 48.1736, 88.1976], "step")]
    m.stepdown_air = {tuple(m.stepdowns[0][3]): 0}
    center = ((48.714+48.1736)/2, (88.1456+88.1976)/2)
    monkeypatch.setattr(m, "_against_stepdown", lambda a, b: center)
    monkeypatch.setattr(m, "_seg_stats", lambda a, b: verified(.763))
    monkeypatch.setattr(m, "own_covers_segment", lambda *a: True)
    monkeypatch.setattr(steps, "recorded_portals", lambda *a: True)
    d = SimpleNamespace(m=m, pos=(48.1808, 88.1872, 315.), _run_speed=9.1, _seg_water_hazard_clear=lambda *a: True)
    pts = [dict(x=d.pos[0], y=d.pos[1], mode="walk", node=None, flags=[])]
    pts.append(dict(x=48.174, y=88.1972, node=4601, mode="run", flags=["stop","narrow"],
                    zone=True, edges=[], seg=verified(.169)))
    for i, (x, y) in enumerate([(48.2112,88.1414), (48.2484,88.0856), (48.285,88.0306), (48.322,87.975)]):
        pts.append(dict(x=x, y=y, node=4602+i, mode="run", flags=["narrow","stop"], zone=True,
                        edges=["f"], fwd_seed=True, seg=verified(.931)))
    return d, SimpleNamespace(points=pts, notes=[]), dict(PORTAL), 4601


def test_advance_preserves_measured_position_and_proven_graph(entry):
    d, plan, portal, head = entry
    before = copy.deepcopy(plan.points)
    revised = steps.advanced_start(*entry)
    assert revised is not None
    pts = revised.points
    assert (pts[0]["x"], pts[0]["y"]) == d.pos[:2]
    assert pts[1]["node"] == 4602 and pts[2:] == before[3:]
    assert pts[1]["seg"]["len"] == .763 and revised.start_snap == 0
    assert plan.points == before and not plan.notes
    assert steps.redundant_pair(d.m, pts, portal)
    del pts[0]["_window_first_edge"]
    assert not steps.redundant_pair(d.m, pts, portal)


@pytest.mark.parametrize("case", [
    "other_map", "wrong_demo", "heading", "side", "behind", "too_far", "other_head",
    "not_verified", "forced", "jump", "water", "missing", "levels", "avoid", "nostep",
    "blocked", "step", "stale", "changed", "cover", "fork", "edge", "zone", "unknown", "speed",
])
def test_refuse_unproven_entry(entry, case, monkeypatch):
    d, plan, portal, head = entry
    m = d.m
    p, mark, q = plan.points[:3]
    if case == "other_map": m.mapid = 1455
    if case == "wrong_demo": portal["src"] = "demo:other"
    if case == "heading": d.pos = d.pos[:2] + (318.,)
    if case == "speed": d._run_speed = None
    if case in ("side", "behind", "too_far"):
        p["x"], p["y"] = dict(side=(48.1819, 88.1872), behind=(48.1672, 88.2072),
                                too_far=(48.19, 88.1732))[case]
        d.pos = (p["x"], p["y"], 315.)
    if case == "other_head": mark["node"] = head-1
    if case == "not_verified": mark["seg"]["ver"] = .15
    if case == "forced": mark["forced"] = True
    if case == "jump": q["jump_from"] = (0.,0.)
    if case == "water": d._seg_water_hazard_clear = lambda *a: False
    if case == "missing": m.shapes.clear()
    if case in ("levels", "avoid", "nostep"):
        m.shapes.append(dict(cat=case, kind="circle", x=48.20, y=88.163, r=.1))
    if case == "blocked":
        m.cls[tuple(int(v) for v in m.to_yd(*d.pos[:2]))] = navmap.BLOCKED
    if case == "step": m.stepdown_air[tuple(m.stepdowns[0][3])] = 5
    if case == "stale": d.pos = (48.1818, 88.1872, 315.)
    if case == "changed": monkeypatch.setattr(steps, "recorded_portals", lambda *a: False)
    if case == "cover": m.own_covers_segment = lambda *a: False
    if case == "fork": q["edges"] = ["f","s"]
    if case == "edge": q["x"] = 48.2111
    if case == "zone": m.shapes[0]["r"] = 38.2
    if case == "unknown": m._seg_stats = lambda *a: dict(verified(.763), unk=.05)
    assert steps.advanced_start(*entry) is None
