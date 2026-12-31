import math
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tower_corner


def route():
    points = [(51.3324, 86.7836), (51.3519, 86.7237), (51.4344, 86.3708),
              (51.3106, 86.2301), (51.0220, 86.0673), (50.9561, 86.0370)]
    flags = [[], [], ["narrow", "stop"], ["narrow"], [], []]
    return [dict(x=x, y=y, mode="run", flags=f) for (x,y),f in zip(points,flags)]


def driver():
    def yards(x, y):
        return (x * 17.7, y * 11.8)

    def clear(*args, **kwargs):
        return None

    m = SimpleNamespace(mapid=1453, built=True, cls={1: 1}, known_stalls=[],
                        to_yd=yards, yd_dist=lambda x,y,a,b: math.dist(yards(x,y),yards(a,b)),
                        in_nostep=clear, in_field=clear, _against_stepdown=clear, line_blocked=clear)
    return SimpleNamespace(m=m, log=lambda line: None, _hs_map=None,
                           _mesh3d_check_walkable_segs=lambda paths,min_clr_yd: [
                               {"ok": True, "min_clr_yd": 1.2} for path in paths])


def test_recorded_bend_and_original_source_indices():
    drv = driver()
    leg = route()
    drv._hs_map = [0,1,4,5,8,10]
    result = tower_corner.smooth_exit(drv, leg, "test")
    assert result[0] is leg[0] and result[3:] == leg[4:]
    assert [(p["x"],p["y"],p["flags"]) for p in result[1:3]] == [
        (51.2846, 86.3597, ["narrow"]), (51.1230, 86.1243, ["narrow"])]
    assert drv._hs_map == [0,4,5,8,10]
    assert leg == route()


@pytest.mark.parametrize("update", [
    {"flags": ["jump", "stop"]}, {"zone": True}, {"portal": 0},
    {"flags": ["door"]}, {"water_step": True}, {"conn_pt": True},
    {"tol": 0.4}, {"mode": "walk"}, {"edges": ["tp"]}, {"x": 51.50}
])
def test_different_or_protected_route_kept(update):
    drv, leg = driver(), route()
    leg[2].update(update)
    assert tower_corner.smooth_exit(drv, leg, "test") is leg
    assert drv._hs_map is None


@pytest.mark.parametrize("guard", ["line_blocked", "_against_stepdown", "in_field", "in_nostep"])
def test_changed_ground_keeps_original(guard):
    drv, leg = driver(), route()
    setattr(drv.m, guard, lambda *a, **k: "new hazard")
    assert tower_corner.smooth_exit(drv, leg, "test") is leg


@pytest.mark.parametrize("proof", [None, [], [{"ok": True, "min_clr_yd": 1.2}],
                                  [{"ok": True, "min_clr_yd": 1.2}, {"ok": False}],
                                  [{"ok": True, "min_clr_yd": 1.1}]*2])
def test_both_floor_proofs_required(proof):
    drv, leg = driver(), route()
    drv._mesh3d_check_walkable_segs = lambda *a, **k: proof
    assert tower_corner.smooth_exit(drv, leg, "test") is leg


def morning_route():
    leg = route()
    xy = [(51.3524, 86.7996), (51.3466, 86.7270), (51.4205, 86.4253),
          (51.4456, 86.3380), (51.3116, 86.2275), (51.0225, 86.0650), (50.9557, 86.0382)]
    flags = [[], [], [], ["narrow", "stop"], ["narrow"], [], []]
    return [dict(leg[0], x=x, y=y, flags=f) for (x, y), f in zip(xy, flags)]


def test_morning_exit_uses_the_actual_stop_index():
    drv, leg = driver(), morning_route()
    drv._hs_map = [0,1,3,6,8,11,13]
    result = tower_corner.smooth_exit(drv, leg, "test")
    assert [(p["x"],p["y"]) for p in result[:3]] == [
        (51.3524,86.7996), (51.2846,86.3597), (51.1230,86.1215)]
    assert result[3:] == leg[5:] and drv._hs_map == [0,6,8,11,13]


@pytest.mark.parametrize("edit", ["protected", "reverse", "leaves_strip", "different_exit", "extra_stop"])
def test_other_or_protected_approaches_remain_intact(edit):
    drv, leg = driver(), morning_route()
    if edit == "protected":
        leg[2]["portal"] = 0
    elif edit == "reverse":
        leg[1], leg[2] = leg[2], leg[1]
    elif edit == "leaves_strip":
        leg[2]["x"] += .12
    elif edit == "different_exit":
        leg[0]["x"] += .12
    else:
        leg[1]["flags"] = ["stop"]
    assert tower_corner.smooth_exit(drv, leg, "test") is leg
    assert drv._hs_map is None


def retest_route():
    xy = [(51.3412,86.8136), (51.3477,86.7274), (51.3694,86.6076), (51.4292,86.4048),
          (51.3567,86.2495), (50.9485,86.0216), (50.8804,85.9964)]
    flags = [[],[],[],["narrow","stop"],["narrow"],["narrow"],["narrow"]]
    return [dict(x=x,y=y,mode="run",flags=f) for (x,y),f in zip(xy,flags)]


@pytest.mark.parametrize("split", [False, True])
def test_differently_sampled_outgoing_street(split):
    drv, leg = driver(), retest_route()
    if split:
        leg.insert(5, dict(leg[4],x=51.2000,y=86.1620))
    result = tower_corner.smooth_exit(drv, leg, "test")
    assert result is not leg
    assert result[0] is leg[0] and result[-2:] == leg[-2:]
    assert [(p["x"],p["y"]) for p in result[1:3]] == [
        (51.2846,86.3597), (51.1230,86.1190)]


@pytest.mark.parametrize("change", ["other_street", "turns_back", "protected", "near_boundary"])
def test_changed_outgoing_street_refused(change):
    drv, leg = driver(), retest_route()
    if change == "other_street":
        leg[5]["y"] += .24
    elif change == "turns_back":
        leg.insert(5,dict(leg[4],x=leg[4]["x"]+.01))
    elif change == "protected":
        leg.insert(5,dict(leg[4],x=51.2,y=86.1620,zone=True))
    else:
        leg[5].update(x=51.1200,y=86.1170)
    assert tower_corner.smooth_exit(drv, leg, "test") is leg


def west_route():
    xy = [(51.3456, 86.8260), (51.3208, 86.7004), (51.2540, 86.6432),
          (51.2200, 86.5300), (51.1556, 86.5448), (50.9964, 86.1768),
          (50.9436, 86.1164), (50.9460, 86.0320), (50.8804, 85.9964),
          (50.7984, 85.9512)]
    return [dict(x=x, y=y, mode="run", flags=["narrow", "stop"] if i in (3, 4, 6, 7) else [])
            for i, (x, y) in enumerate(xy)]


def test_four_stop_outdoor_variant():
    drv, leg = driver(), west_route()
    drv.m.shapes = [dict(cat="levels", kind="circle", x=48.8, y=86.7, r=38.0)]
    checks = []
    def floor_check(paths, min_clr_yd):
        checks.append((paths[0][-1], min_clr_yd))
        return [dict(ok=True, min_clr_yd=min_clr_yd)]
    drv._mesh3d_check_walkable_segs = floor_check
    result = tower_corner.smooth_exit(drv, leg, "west")
    assert result[4:] == leg[8:] and drv._hs_map == [0, 3, 6, 7, 8, 9]
    assert not any("stop" in p["flags"] for p in result[:4])
    assert checks == [((50.9460, 86.0320), .8), ((50.9460, 86.0320), 1.15)]


@pytest.mark.parametrize("cause", ["closed", "water", "door", "unknown_floor", "narrow",
                                   "zone", "wrong_target_line", "new_circle", "bad_indices"])
def test_four_stop_failures_keep_original(cause):
    drv, leg = driver(), west_route()
    drv.m.shapes = [dict(cat="levels", kind="circle", x=48.8, y=86.7, r=38.0)]
    if cause in ("closed", "water"):
        drv.m.line_blocked = lambda *a, **kw: cause
    elif cause == "door":
        leg[2]["flags"] = ["door"]
    elif cause in ("unknown_floor", "narrow"):
        drv._mesh3d_check_walkable_segs = lambda *a, **kw: [
            dict(ok=cause != "unknown_floor", min_clr_yd=.79)]
    elif cause == "zone":
        leg[5]["zone"] = True
    elif cause == "wrong_target_line":
        leg[8]["x"] += .15
    elif cause == "new_circle":
        drv.m.shapes[0]["r"] += 1
    elif cause == "bad_indices":
        drv._hs_map = [0]
    assert tower_corner.smooth_exit(drv, leg, "west") is leg


def test_level_border_keeps_other_shapes_and_hazards():
    import navmap
    circle = dict(cat="levels", kind="circle", x=0., y=0., r=38.)
    other = dict(circle, cat="avoid")
    class Probe(SimpleNamespace):
        line_blocked = navmap.NavMap.line_blocked
    m = Probe(ensure=lambda: None, to_yd=lambda x,y: (x,y), cls={}, closed=[], sx=1., sy=1., shapes=[circle])
    def blocked(start=38.7):
        view = tower_corner._west_barriers(m, circle)
        assert view.cls is m.cls and view.shapes is not m.shapes
        return view.line_blocked(start, 0., 39., 0., r=2.5)
    assert m.line_blocked(38.7, 0., 39., 0., r=2.5)
    assert not blocked()
    assert blocked(38.4) and m.shapes == [circle] and circle["r"] == 38.
    m.shapes.append(other)
    assert "avoid" in blocked()
    m.shapes.pop()
    m.cls[(38,0)] = navmap.HAZARD
    assert blocked()
