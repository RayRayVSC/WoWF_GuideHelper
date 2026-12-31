"""Portal tie and floor guards. No executor or full map is needed."""
import copy
import math
from types import SimpleNamespace

import pytest

import navstandtail as tail


ALT = (48.94, 86.54)
TRUSTED = (48.9814, 86.4954)
GOAL = (48.9816, 86.4936)
STOP = (48.9780, 86.7164)


def yard(x, y):
    return x * 17.7, y * 11.8


@pytest.fixture
def example(tmp_path, monkeypatch):
    # The last part of the window demo in walking order, and the two
    # reversals at the end of the earlier recording.
    coords = [(48.9570, 87.1006), (48.9764, 87.0316), (48.9768, 86.9530), (48.9772, 86.8744),
              (48.9776, 86.7954), STOP, (48.9784, 86.6380), (48.9788, 86.5596)]
    old = [(49.1698, 86.5346), (49.1396, 86.4948), (49.1138, 86.4518), (49.0880, 86.4088),
           (49.0444, 86.4808), (49.0072, 86.5640), (48.9582, 86.4564), (48.9392, 86.4148),
           (48.9952, 86.5380), (48.9796, 86.4944)]
    orig = SimpleNamespace(length=37.7, points=[dict(x=x, y=y, flags=["stop"]) for x, y in old])
    def dist(x, y, u, v):
        return math.dist(yard(x, y), yard(u, v))
    portal = dict(x0=48.7, y0=88.0, x1=coords[0][0], y1=coords[0][1], head=8, src="demo:early")
    m = SimpleNamespace(mapid=1453, yd_dist=dist, to_yd=yard, path=lambda name: str(tmp_path/name),
                        gpoly=[33]*8 + [98], galive=[True]*9, garc=list(range(8))+[0],
                        seed_line_src=lambda i: "seed:demo_win:3" if i < 8 else "seed:demo_early:1",
                        nodes_near=lambda *a: [(0, 8), (0, 0)], cont_of=lambda i: {"node": i},
                        gportals=[portal, dict(portal, src="demo:win")],
                        in_avoid=lambda *a: None, in_hazard_shape=lambda *a: None,
                        gadj=[[(k+1, 1)] for k in range(7)] + [[], []])
    (tmp_path/"demo_stands.tsv").write_bytes(b"npc_id\tx\ty\twindow\tsrc\n211033\t48.9792\t86.4952\t1\tdemo:win\n")
    d = SimpleNamespace(m=m, pos=coords[0], ex=SimpleNamespace(keep_npc="211033"),
                        talk_trust=lambda *a: TRUSTED, _seg_water_hazard_clear=lambda *a: True,
                        cfg={"leg_explore_yd": 8, "leg_seed_yd": 150})
    pts = [dict(x=d.pos[0], y=d.pos[1])]
    for i, (x, y) in enumerate(coords[1:], 1):
        length = dist(x, y, *coords[i-1])
        pts.append(dict(x=x, y=y, node=i, edges=["f"], zone=True, fwd_seed=True,
                        flags=["narrow"], mode="run",
                        seg=dict(graph=True, seed=0, unk=0, len=length, ver=length)))
    demo = SimpleNamespace(points=pts, ok=True, length=25.7, approach="followed")
    def plan_from(cont):
        assert cont == {"node": 0}
        return demo
    monkeypatch.setattr(tail.navmap, "cut_leg", lambda *a: (pts, True))
    return (d, orig, portal, GOAL, ALT, plan_from, 800), demo


def test_uses_one_demo_from_the_same_portal_without_splicing(example):
    args, demo = example
    before = copy.deepcopy(demo)
    assert tail.select(*args) == (demo, STOP)
    assert demo == before


@pytest.mark.parametrize("field,value", [
    ("edges", ["jn"]), ("edges", ["tp"]), ("fwd_seed", False), ("zone", False), ("node", None),
    ("portal", {"src": "other"}), ("tol", 0.4), ("flags", ["jump"]), ("flags", ["explore"]),
    ("flags", ["narrow", "stop"]),
])
def test_never_skip_guard_or_leave_recording(example, field, value):
    args, demo = example
    demo.points[6][field] = value
    assert tail.select(*args) is None


@pytest.mark.parametrize("field,value", [("seed", 2), ("unk", .1), ("suspect", 1),
                                         ("ver", 0), ("noexp", 1), ("graph", False)])
def test_reject_unverified_segment(example, field, value):
    args, demo = example
    demo.points[2]["seg"][field] = value
    assert tail.select(*args) is None


@pytest.mark.parametrize("issue", ["other", "batch", "map", "entry", "source", "floor", "closed", "removed",
                                  "avoid", "hazard", "window", "shift", "wrong_head", "water", "no_fold", "goal",
                                  "other_end", "planner", "cut", "ambiguous", "extra_portal", "seed_stop"])
def test_unproven_context_keeps_original_plan(example, issue, tmp_path, monkeypatch):
    args, demo = example
    d, orig, portal, goal, alt, plan_from, limit = args
    if issue == "other":
        d.ex.keep_npc = "270581"
    elif issue == "batch":
        d.ex.keep_npc = None
    elif issue == "map":
        d.m.mapid = 1455
    elif issue == "entry":
        d.m.gportals[1]["x0"] += .2
    elif issue == "source":
        d.m.gportals[1]["src"] = "demo:other"
    elif issue == "floor":
        d.m.gpoly[4] = 98
    elif issue == "closed":
        d.m.gadj[2] = []
    elif issue == "removed":
        d.m.galive[5] = False
    elif issue == "avoid":
        d.m.in_avoid = lambda *a: {}
    elif issue == "hazard":
        d.m.in_hazard_shape = lambda *a: {}
    elif issue == "window":
        (tmp_path/"demo_stands.tsv").write_bytes(b"npc_id\tx\ty\twindow\n211033\t48.9792\t86.4952\t0\n")
    elif issue == "shift":
        d.talk_trust = lambda *a: ALT
    elif issue == "wrong_head":
        d.m.gportals[1]["head"] = 7
    elif issue == "water":
        d._seg_water_hazard_clear = lambda *a: False
    elif issue == "no_fold":
        for q in orig.points:
            q["flags"] = ["narrow"]
    elif issue == "goal":
        goal = STOP
    elif issue == "other_end":
        d.m.gportals[1]["x1"] += .0001
    elif issue == "planner":
        demo.ok = False
    elif issue == "cut":
        monkeypatch.setattr(tail.navmap, "cut_leg", lambda *a: (demo.points[:4], False))
    elif issue == "ambiguous":
        d.m.nodes_near = lambda *a: [(0, 0), (0, 1)]
        d.m.garc[1] = 0
    elif issue == "extra_portal":
        demo.portals = [portal]
    elif issue == "seed_stop":
        demo.points[5]["seg"]["seed"] = .1
    assert tail.select(d, orig, portal, goal, alt, plan_from, limit) is None


@pytest.mark.parametrize("pos,ok", [(STOP, True), ((48.9786, 86.7220), True), (GOAL, False),
                                    ((49.1127, 86.3972), False), ((math.nan, 86.4), False)])
def test_arrival_inside_both_distance_bands_and_exit_guard(example, pos, ok):
    assert tail.at_checkpoint(example[0][0].m, pos, STOP, TRUSTED, ALT) == ok


def test_steering_is_for_a_single_dispatch():
    ex = SimpleNamespace(walk_before_once=["prior"])
    tail.steer(ex)
    assert ex.walk_before_once == ["prior", "navset:calmtolnarrowyd:0.40", "navset:steermsknarrow:0.60",
                                   "navset:revholddeg:20"]


@pytest.mark.parametrize("speed,extend", [
    (None, False), (7.0, False), (9.0, False), (9.05, True), (9.1, True),
    (9.15, True), (9.2, False), (14.0, False), (float("nan"), False)])
def test_aim_at_recorded_aspect_speed_only(speed, extend):
    ex = SimpleNamespace(walk_before_once=["prior"])
    tail.steer(ex, speed)
    assert ex.walk_before_once == ["prior", "navset:calmtolnarrowyd:0.40", "navset:steermsknarrow:0.60",
                                   "navset:revholddeg:20"] + (["navset:calmmaxyd:16"] if extend else [])
