"""Offline tests for 3D walkmesh off-graph connector (Item #2) and navmenu stop-note guidance."""
import math
import os
import sys
import pytest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
WOWHELPER_DIR = os.path.dirname(TESTS_DIR)
if WOWHELPER_DIR not in sys.path:
    sys.path.insert(0, WOWHELPER_DIR)

import mesh_connector as mc  # noqa: E402
import navdrive as nd  # noqa: E402
import navmap  # noqa: E402
import navmenu as nm  # noqa: E402


def test_select_candidates_spatial_separation_and_filter():
    nodes = [(5.0, 1), (5.5, 2), (10.0, 3), (15.0, 4)]
    yd_pos = {1: (0.0, 0.0), 2: (1.0, 0.0), 3: (5.0, 0.0), 4: (10.0, 0.0)}
    cands = mc.select_candidates(
        nodes,
        is_reachable_fn=lambda nd_, _pct: nd_ != 3,
        to_pct_fn=lambda nd_: (50.0 + nd_ * 0.1, 50.0),
        yd_xy_fn=lambda nd_: yd_pos[nd_],
        tried=[99],
        max_cands=5,
        min_sep_yd=3.0,
    )
    assert [c["node"] for c in cands] == [1, 4]


def test_plan_mesh_connector_enforces_gate_and_mapid():
    r_map = mc.plan_mesh_connector((36.6, 63.6), [{"node": 1, "x": 36.8, "y": 62.2}], mapid=1454)
    assert not r_map["ok"] and "unsupported_map" in r_map["why"]

    r_empty = mc.plan_mesh_connector((36.6, 63.6), [], mapid=1453)
    assert not r_empty["ok"] and r_empty["why"] == "no_candidates"

    def bad_gate_runner(_payload):
        return {"ok": True, "gate": "fail", "pts": [[36.6, 63.6], [36.8, 62.2]]}

    r_gate = mc.plan_mesh_connector(
        (36.6, 63.6),
        [{"node": 1, "x": 36.8, "y": 62.2}],
        mapid=1453,
        runner=bad_gate_runner,
    )
    assert not r_gate["ok"] and r_gate["why"] == "fail" or r_gate["why"] == "gate_not_pass"


def _make_stub_driver(tmp_path, avoid_hit=None, water_cells=None):
    class _Plan:
        def __init__(self, ok):
            self.ok = ok

    class _StubMap:
        mapid = 1453
        CELL = 1.0
        ON_GRAPH_YD = 2.0
        gx = {10: 500.0}
        gy = {10: 500.0}
        gadj = {10: [(11, 1.0)]}

        def __init__(self):
            self.cls = {c: navmap.WATER for c in (water_cells or ())}

        def to_yd(self, x, y):
            return x * 17.374999, y * 11.583333

        def to_pct(self, ux, uy):
            return ux / 17.374999, uy / 11.583333

        def yd_dist(self, ax, ay, bx, by):
            return math.hypot((bx - ax) * 17.374999, (by - ay) * 11.583333)

        def usable_node_near(self, _x, _y, _lim):
            return None, None

        def last_track(self):
            return {}

        def nodes_near(self, _wx, _wy, rad):
            if rad >= 20.0:
                return [(16.0, 10)]
            return []

        def plan(self, _a, _b, explore=False, **_kw):
            return _Plan(ok=not explore)

        def reachable(self, _pos, **_kw):
            return []

        def route_in_avoid(self, _pts):
            return avoid_hit

    class _StubExec:
        dry_run = False

        def mmscan(self):
            return {"result": "ok"}

    m = _StubMap()
    # Set node 10 at (36.8440, 62.2520)
    m.gx[10], m.gy[10] = m.to_yd(36.8440, 62.2520)
    drv = object.__new__(nd.Driver)
    drv.m = m
    drv.ex = _StubExec()
    drv.cfg = {"connector_near_yd": 0.0, "connector_by_sight": True, "connector_mesh3d": True}
    drv.pos = (36.6272, 63.6116, 0.0)
    drv.stats = {}
    drv._logs = []
    drv.log = drv._logs.append
    drv.look = lambda _why: True
    drv.user_track = lambda *a, **k: None
    drv.direct_connector = lambda *a, **k: None
    drv.explore_allowed = lambda: False
    drv.named_shape = lambda: None
    drv._last_look_ground = 26
    return drv


def test_connector_leg_uses_mesh3d_fallback_when_2d_fails(tmp_path):
    drv = _make_stub_driver(tmp_path)
    drv._mesh3d_runner = lambda payload: {
        "ok": True,
        "why": "ok",
        "node": 10,
        "goal_xy": [36.8440, 62.2520],
        "pts": [[36.6272, 63.6116], [36.75, 62.90], [36.8440, 62.2520]],
        "length_yd": 19.5,
        "gate": "pass",
        "gate_tries": 0,
        "summary": "stub",
    }
    budget = {}
    leg = drv.connector_leg(budget, "test", (52.15, 45.62))
    assert leg is not None and len(leg) == 3
    assert leg[0]["mode"] == "run" and leg[1]["mode"] == "run"
    assert "noedge" in leg[1]["flags"]
    assert drv.stats.get("connector_mesh3d") == 1
    assert "mesh3d" in budget["connector_tried"]


def test_connector_leg_rejects_mesh3d_entering_avoid_and_hardstops(tmp_path):
    drv = _make_stub_driver(tmp_path, avoid_hit=(36.75, 62.90))
    drv._mesh3d_runner = lambda payload: {
        "ok": True,
        "why": "ok",
        "node": 10,
        "goal_xy": [36.8440, 62.2520],
        "pts": [[36.6272, 63.6116], [36.75, 62.90], [36.8440, 62.2520]],
        "length_yd": 19.5,
        "gate": "pass",
    }
    with pytest.raises(nd.HardStop) as exc:
        drv.connector_leg({}, "test", (52.15, 45.62))
    assert exc.value.result == "off_graph_no_seen_way"


def test_real_mesh3d_connector_stormwind_36_63():
    if not mc.available(WOWHELPER_DIR):
        pytest.skip("mesh3d grid or venv not available")
    res = mc.plan_mesh_connector(
        (36.6272, 63.6116),
        [{"node": 1, "x": 36.8440, "y": 62.2520, "dist_yd": 16.2}],
        mapid=1453,
        wowhelper_dir=WOWHELPER_DIR,
    )
    assert res["ok"] is True
    assert res["gate"] == "pass"
    assert len(res["pts"]) >= 2
    end = res["pts"][-1]
    d_end = math.hypot((end[0] - 36.8440) * 17.374999, (end[1] - 62.2520) * 11.583333)
    assert d_end <= 1.2


def test_navmenu_human_needed_offgraph_prints_plain_next_step(tmp_path):
    nav1453 = tmp_path / "data" / "nav" / "1453"
    nav1453.mkdir(parents=True)
    hn = nav1453 / "HUMAN_NEEDED.txt"
    hn.write_text(
        "2026-12-02 18:43:41\n"
        "HARD STOP (off_graph_no_seen_way): start 36.6272,63.6116 is off known ground\n"
        "position (36.6272, 63.6116, 0.0)\n",
        encoding="utf-8",
    )
    ui = nm.UiText(os.path.join(WOWHELPER_DIR, "data", "npcmenu", "ui_text.tsv"))
    paths = nm.Paths(str(tmp_path))

    class _StubData:
        config = {}

    lines = []
    menu = nm.Menu(_StubData(), ui, None, out=lines.append, live=True, paths=paths)
    menu._human_needed_guidance(1453)
    joined = "".join(lines)
    assert ui("why_offgraph_what") in joined
    assert ui("why_offgraph_do") in joined
    assert ui("pre_human_needed_offgraph_do") in joined
