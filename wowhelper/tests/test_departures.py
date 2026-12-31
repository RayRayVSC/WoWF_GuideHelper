"""The first yards of a trip (2026-12-23): starts that were refused without a reason, and the refusals that stay.

Driver.connector_leg / _connector_mesh3d (parts Z, B, M) and navgap (parts P, Q, R, D, E). Fakes only: no map build, no
3D grid, no process, no game. Places are given in yards from the start.
"""
import math
import os
import sys
from types import SimpleNamespace

import pytest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
WOWHELPER_DIR = os.path.dirname(TESTS_DIR)
if WOWHELPER_DIR not in sys.path:
    sys.path.insert(0, WOWHELPER_DIR)

import corridor_map  # noqa: E402
import navdrive as nd  # noqa: E402
import navgap  # noqa: E402
import navmap  # noqa: E402

YD = 10.0       # yards per map percent of the fake map


def at(dx, dy=0.0):
    """The place dx, dy yards from the start (50, 50) in map percent, rounded like a route point."""
    return round(50.0 + dx / YD, 4), round(50.0 + dy / YD, 4)


GOAL = at(300)


class Plan(object):
    def __init__(self, ok, points=(), length=1.0):
        self.ok, self.length, self.reason = ok, length, "ok" if ok else "no path"
        self.points = [{"x": x, "y": y, "mode": "run", "flags": []} for x, y in points]
        self.portals, self.notes = [], []


class Map(object):
    """Road nodes, dead nodes (no edge), levels zones and keep-away areas (circles), water cells near given places."""
    mapid = 1453
    ON_GRAPH_YD = navmap.NavMap.ON_GRAPH_YD
    dir = None

    def __init__(self, nodes=(), dead=(), zones=(), avoid=(), water=()):
        spots = [at(*p) for p in list(nodes) + list(dead)]
        self.gx, self.gy = [x * YD for x, _ in spots], [y * YD for _, y in spots]
        self.gadj = [[(0, 1.0)]] * len(nodes) + [[]] * len(dead)
        self.zones, self.avoid = list(zones), list(avoid)
        self.cls = {(int(500 + x), int(500 + y)): navmap.WATER for x, y in water}

    def to_yd(self, x, y):
        return x * YD, y * YD

    def to_pct(self, wx, wy):
        return wx / YD, wy / YD

    def yd_dist(self, ax, ay, bx, by):
        return math.hypot(bx - ax, by - ay) * YD

    def nodes_near(self, wx, wy, r):
        near = [(math.hypot(x - wx, y - wy), i) for i, (x, y) in enumerate(zip(self.gx, self.gy))]
        return sorted(q for q in near if q[0] <= r)

    def _circle(self, circles, x, y):
        return next((c for c in circles if self.yd_dist(x, y, *at(c[0], c[1])) <= c[2]), None)

    def in_levels(self, x, y):
        return self._circle(self.zones, x, y)

    def in_avoid(self, x, y):
        return self._circle(self.avoid, x, y)

    def route_in_avoid(self, pts):
        return next((p for p in pts if self.in_avoid(*p) is not None), None)


# ---------------------------------------------------------------- connector_leg, _connector_mesh3d
class SightMap(Map):
    """leads: nodes from which the goal is reached; seen: nodes the character reaches over seen ground."""
    def __init__(self, nodes=(), leads=(), seen=(), **kw):
        Map.__init__(self, nodes, **kw)
        self.leads, self.seen, self.asked = set(leads), set(seen), []

    def plan(self, a, b, explore=False, **_kw):
        spot = self.to_yd(*(b if explore else a))
        node = self.nodes_near(spot[0], spot[1], 0.01)[0][1]
        if not explore:
            self.asked.append(node)
        return Plan(node in (self.seen if explore else self.leads), [a, b])

    def usable_node_near(self, *_a):
        return None, None

    def last_track(self):
        return {}

    def reachable(self, _pos, **_kw):
        return [(0, 0, "n")] if self.seen else []


def driver(m, mesh=True, **cfg):
    """A driver at the start; mesh: the 3D worker's answer (True: straight to its first candidate)."""
    d = object.__new__(nd.Driver)
    d.m, d.pos = m, at(0) + (0.0,)
    d.cfg = dict({"connector_near_yd": 0.0, "connector_by_sight": True, "connector_mesh3d": True}, **cfg)
    d.ex = type("Ex", (), {"mmscan": None})()
    d.stats, d.logs, d.payloads = {}, [], []
    d.log = d.logs.append
    d.look = lambda _why: True
    d.user_track = d.direct_connector = lambda *a, **k: None
    d.explore_allowed = lambda: False
    d.named_shape = lambda: None
    d._last_look_ground = nd.SMALL_ROOM_CELLS

    def worker(payload):
        d.payloads.append(payload)
        c = payload["candidates"][0]
        if not mesh:
            return {"ok": False, "why": "no_connected_route"}
        return {"ok": True, "gate": "pass", "node": c["node"], "goal_xy": [c["x"], c["y"]], "length_yd": c["dist_yd"],
                "pts": [payload["start"], [c["x"], c["y"]]]}
    d._mesh3d_runner = worker
    return d


def ends(leg):
    return [(round(p["x"], 4), round(p["y"], 4)) for p in leg]


ZONE = (10, 0, 8)                                       # 2 to 18 yd east of the start
IN_ZONE = [(3 + 0.25 * k, 0) for k in range(40)]
OUTSIDE = [(-3 - 0.4 * k, 0) for k in range(40)]


def test_sight_passes_over_zone_nodes_before_they_count():
    # 40 zone nodes nearest, then 29 nodes that do not lead on: the good one is the 30th that counts
    m = SightMap(IN_ZONE + OUTSIDE[:29] + [(0, 20)], leads=[69], seen=[69], zones=[ZONE])
    leg = driver(m).connector_leg({}, "t", GOAL)
    assert ends(leg) == [at(0), at(0, 20)] and leg[1]["mode"] == "walk"
    assert m.asked == list(range(40, 70))


def test_sight_still_stops_after_30_nodes():
    m = SightMap(IN_ZONE + OUTSIDE[:30] + [(0, 20)], leads=[70], seen=[70], zones=[ZONE])
    d = driver(m, connector_mesh3d=False)
    assert d.connector_leg({}, "t", GOAL) is None
    assert m.asked == list(range(40, 70)) and d._conn_noreach == 31


@pytest.mark.parametrize("zone, goal", [((4, 0, 9), GOAL), (ZONE, at(10))], ids=["start", "goal"])
def test_sight_asks_zone_nodes_when_an_end_lies_in_the_zone(zone, goal):
    m = SightMap(IN_ZONE + [(0, 20)], leads=[5], seen=[5], zones=[zone])
    leg = driver(m).connector_leg({}, "t", goal)
    assert ends(leg)[-1] == at(*IN_ZONE[5]) and m.asked == list(range(6))
    # and they count: the 41st node is not reached
    m = SightMap(IN_ZONE + [(0, 20)], leads=[40], seen=[40], zones=[zone])
    assert driver(m, connector_mesh3d=False).connector_leg({}, "t", goal) is None
    assert m.asked == list(range(30))


# known ground in sight, none of it leads to the goal; a road that does lies 60 yd away
POCKET = [(5 + k, 0) for k in range(4)]


def pocket(mesh=True, **cfg):
    return driver(SightMap(POCKET + [(0, 60)], leads=[4], seen=range(4)), mesh, **cfg)


@pytest.mark.parametrize("before", [None, 7])
def test_pocket_is_left_by_the_3d_connector(before):
    d, budget = pocket(), {}
    d._conn_noreach = before
    leg = d.connector_leg(budget, "t", GOAL)
    assert ends(leg) == [at(0), at(0, 60)]
    assert all(p["mode"] == "run" and p["mesh3d_conn"] for p in leg)
    assert budget["connector_tried"] == ["mesh3d"] and d.stats == {"connector_mesh3d": 1}
    assert d._conn_noreach == before                    # it names the reason of a failed target
    # asked once per target: the next search of the same target ends as before
    assert d.connector_leg(budget, "t", GOAL) is None
    assert len(d.payloads) == 1 and d.stats == {"connector_mesh3d": 1} and d._conn_noreach == 4


@pytest.mark.parametrize("before, after", [(None, 4), (2, 2), (9, 4)])
def test_pocket_without_a_3d_way_is_refused_as_before(before, after):
    d, budget = pocket(mesh=False), {}
    d._conn_noreach = before
    assert d.connector_leg(budget, "t", GOAL) is None
    assert d._conn_noreach == after and len(d.payloads) == 1
    assert budget["connector_tried"] == [] and d.stats == {}


@pytest.mark.parametrize("why", ["config", "switched off", "tried"])
def test_pocket_does_not_ask_a_3d_connector_that_is_off(why):
    d = pocket(connector_mesh3d=why != "config")
    d._mesh3d_connector_off = why == "switched off"
    budget = {"connector_tried": ["mesh3d"] if why == "tried" else []}
    assert d.connector_leg(budget, "t", GOAL) is None
    assert d.payloads == [] and d._conn_noreach == 4 and d.stats == {}


@pytest.mark.parametrize("mesh", [True, False])
def test_no_seen_ground_asks_the_3d_connector_once_as_before(mesh):
    d = driver(SightMap(POCKET + [(0, 60)], leads=[4]), mesh)
    if mesh:
        assert ends(d.connector_leg({}, "t", GOAL)) == [at(0), at(0, 60)] and d.stats == {"connector_mesh3d": 1}
    else:
        with pytest.raises(nd.HardStop) as stop:
            d.connector_leg({}, "t", GOAL)
        assert stop.value.result == "off_graph_no_seen_way" and d.stats == {}
    assert len(d.payloads) == 1 and not hasattr(d, "_conn_noreach")


CROWD = [(5 + 0.1 * k, 0) for k in range(200)]


def connector_nodes(m):
    d = driver(m)
    d._connector_mesh3d(GOAL, False, 3.0, [], "t")
    return [c["node"] for p in d.payloads for c in p["candidates"]]


@pytest.mark.parametrize("zone", [(30, 0, 26), (10, 0, 26)], ids=["start outside", "start inside"])
def test_3d_connector_finds_the_road_behind_200_zone_nodes(zone):
    m = SightMap(CROWD + [(0, 26.7)], leads=range(201), zones=[zone])
    assert connector_nodes(m) == [200] and m.asked == [200]


def test_3d_connector_does_not_count_nodes_without_an_edge():
    assert connector_nodes(SightMap([(0, 26.7)], leads=[0], dead=CROWD)) == [0]


def test_3d_connector_on_a_map_without_zones():
    class Flat(SightMap):
        @property
        def in_levels(self):
            raise AttributeError("in_levels")
    m = Flat([(8, 0), (0, 26.7)], leads=[0, 1])
    assert not hasattr(m, "in_levels") and connector_nodes(m) == [0, 1]


@pytest.mark.parametrize("n, found", [(119, [119]), (120, [])])
def test_3d_connector_still_stops_after_120_nodes(n, found):
    assert connector_nodes(SightMap(CROWD[:n] + [(0, 26.7)], leads=[n])) == found


# ---------------------------------------------------------------- navgap
class Roads(object):
    """HUD flag (1 indoors, 0 outdoors, -1 none) and height of the road nodes; the search by flag is the real one."""
    snap_nodes = corridor_map.CorridorMap.snap_nodes

    def __init__(self, m, flag, z):
        n = len(m.gx)
        self.m, self.to_yd = m, m.to_yd
        self.n_ind, self.floor_z, self.n_flags, self.n_zone = [flag] * n, [z] * n, [0] * n, [0] * n

    def _nodes_within(self, wx, wy, r):
        return [(q * q, i) for q, i in self.m.nodes_near(wx, wy, r)]


class GapMap(Map):
    """The planner's answer is the given road. joined: pairs of node numbers, an edge from the first to the second."""
    road = ()

    def __init__(self, nodes=(), flag=0, z=100.0, joined=(), **kw):
        Map.__init__(self, nodes, **kw)
        self._corridor_engine = SimpleNamespace(cmap=Roads(self, flag, z))
        self.gadj = [list(edges) for edges in self.gadj]
        for i, j in joined:
            self.gadj[i].append((j, 1.0))

    def plan(self, _a, _b, **_kw):
        return Plan(True, [at(*p) for p in self.road])

    plan_approach = plan


class GapDriver(object):
    _in_visit, _pts_near_water_hazard = True, nd.Driver._pts_near_water_hazard

    def __init__(self, m, indoors=False, target=None, **cfg):
        self.m, self.pos, self._indoors, self._cur_target, self.logs = m, at(0), indoors, target, []
        self.cfg = dict({"connector_mesh3d": True, "levels_single_floor": True}, **cfg)
        self.log = self.logs.append

    def check_stop(self):
        pass


ROOF, SKY = 1, 3                                        # floor of the grid: standable; standable under the open sky


class Grid(object):
    """navgap.LocalGrid with fixed answers; it writes down what was asked. floors: height, kind in the start's cell."""
    m = None

    def __init__(self, check=True, clear=True, recorded=False, link=True, floors=((100.0, SKY),)):
        self.answer, self.asked, self.checked = dict(check=check, clear=clear, recorded=recorded, link=link), [], []
        self.g = dict(cs=[0, len(floors)], fz=[z for z, _ in floors], ff=[kind for _, kind in floors])

    def cell(self, _pt):
        return 0

    def say(self, what):
        self.asked.append(what)
        return self.answer[what]

    def check(self, pts):
        self.checked.append(list(pts))
        return self.answer["check"]

    def clear(self, _a, _b):
        return self.say("clear")

    def recorded_start(self, _a, _b, _indoors):
        return self.say("recorded")

    def link(self, a, b, _end=False, _npc=None):
        return [a, b] if self.say("link") else []

    def height(self, _pt):
        return 100.0

    def anchors(self, _pt, origin=False):
        return [at(*self.anchor)]


FAR = (300, 0)                                          # the goal, with a road node at it
AROUND = (0, 0, 8)                                      # a multi-floor place round the start
NPC = {"npc_id": "9001"}


@pytest.fixture
def begins(monkeypatch):
    """Does candidate() begin to build a plan? True / None (not for this module) / False (target given up)."""
    monkeypatch.setattr(navgap, "_local", lambda d: Grid())
    monkeypatch.setattr(navgap, "_assemble", lambda *a, **k: True)
    monkeypatch.setattr(nd, "talk_floor_rows", lambda *a: (None, {"9001": [at(301) + (100.0,)]}))
    monkeypatch.setattr(nd, "target_positions", lambda t: [at(301)])

    def ask(m, approach=True, cont=None, final_walk=True, in_visit=True, **kw):
        d = GapDriver(m, target=NPC, **kw)
        d._in_visit = in_visit
        return navgap.candidate(d, at(*FAR), 2.0, {}, cont, final_walk, approach)
    return ask


@pytest.mark.parametrize("approach", [True, False])
def test_only_zone_roads_within_20_yd_do_not_refuse_the_start(begins, approach):
    zone = (15, 0, 8)
    assert begins(GapMap([FAR, (10, 0)], zones=[zone]), approach) is True
    # an ordinary road there, alone or beside the zone's, belongs to the driver's own connector
    assert begins(GapMap([FAR, (0, 12)], zones=[zone]), approach) is None
    assert begins(GapMap([FAR, (10, 0), (0, 12)], zones=[zone]), approach) is None
    # a node without an edge is no road
    assert begins(GapMap([FAR], dead=[(0, 12)], zones=[zone]), approach) is True


@pytest.mark.parametrize("approach", [True, False])
def test_outdoor_start_in_a_zone_without_a_road_begins(begins, approach):
    m = GapMap([FAR], zones=[AROUND])
    assert begins(m, approach) is True
    assert begins(m, approach, indoors=True) is None
    assert begins(m, approach, indoors=None) is None
    assert begins(m, approach, cont={"node": 0}) is None
    assert begins(GapMap([FAR, (4, 0)], zones=[AROUND]), approach) is None      # the zone's own way out


def test_zone_start_keeps_the_other_conditions_of_an_approach(begins):
    m = GapMap([FAR], zones=[AROUND])
    assert begins(m, final_walk=False) is None and begins(m, in_visit=False) is None
    assert begins(GapMap([(0.3, 0)], zones=[AROUND])) is None                   # on a road, the goal off it
    assert begins(GapMap([], zones=[AROUND])) is None                           # both off the roads


@pytest.mark.parametrize("approach", [True, False])
def test_goal_on_a_road_in_a_zone_begins(begins, approach):
    zone = (300, 0, 8)
    assert begins(GapMap([FAR], zones=[zone]), approach) is True
    # off the roads nobody can tell its floor: not for this module, with or without a road at the start
    assert begins(GapMap([], zones=[zone]), approach) is None
    assert begins(GapMap([(0.3, 0)], zones=[zone]), approach) is None
    # both on a road: the ordinary planner's own job
    assert begins(GapMap([FAR, (0.3, 0)], zones=[zone]), approach) is None


@pytest.mark.parametrize("nodes", [[FAR], [(0.3, 0)], []], ids=["start off", "goal off", "both off"])
@pytest.mark.parametrize("zones", [[], [(300, 0, 8)]], ids=["plain", "zone"])
def test_goal_in_a_keep_away_area_never_begins(begins, nodes, zones):
    for approach in (True, False):
        assert begins(GapMap(nodes, zones=zones, avoid=[(300, 0, 5)]), approach) is None


def test_goal_off_the_roads_outside_a_zone_begins_as_before(begins):
    assert begins(GapMap([(0.3, 0)]), approach=False) is True
    assert begins(GapMap([(0.3, 0)]), approach=True) is None


WET = [(0, 0)]                                          # a water cell, its middle 0.7 yd from the start


def leg_of(*spots, **marks):
    return [dict({"x": at(*s)[0], "y": at(*s)[1]}, mesh3d_sc=k in marks.get("mesh", ())) for k, s in enumerate(spots)]


def dispatch(monkeypatch, m, grid, leg, hud=False):
    monkeypatch.setattr(navgap, "_local", lambda d: grid)
    return navgap.dispatch_ok(GapDriver(m, hud), leg)


@pytest.mark.parametrize("nodes, dead, on_road", [
    ([(0.3, 0)], [], True), ([(0.6, 0)], [], False), ([], [(0.3, 0)], False)], ids=["on", "beside", "no edge"])
def test_water_beside_the_start_only_refuses_off_the_road(monkeypatch, nodes, dead, on_road):
    m, leg = GapMap(nodes, dead=dead, water=WET), leg_of((0.3, 0), (9, 0), (20, 0))
    path = [at(0), at(0.3), at(9), at(20)]
    assert navgap._verified(Grid(), path, GapDriver(m)) is on_road
    grid = Grid()
    assert dispatch(monkeypatch, m, grid, leg) is on_road
    assert grid.asked == ([] if on_road else ["clear"])     # a start on the road brings no new link
    # the 3D check holds for everybody, water or not
    for water in (WET, []):
        m = GapMap(nodes, dead=dead, water=water)
        assert navgap._verified(Grid(check=False), path, GapDriver(m)) is False
        assert dispatch(monkeypatch, m, Grid(check=False), leg) is False
    # dry ground: both go, the start off the road only with a free first link
    dry = GapMap(nodes, dead=dead)
    assert dispatch(monkeypatch, dry, Grid(), leg) is True
    assert dispatch(monkeypatch, dry, Grid(clear=False), leg) is on_road


STREET = [(0.3 + 1.5 * k, 0) for k in range(7)]         # the start's own road, 9 yd of it
AHEAD = [(k, k + 1) for k in range(6)]


def street(change=(), nodes=STREET, joined=AHEAD, **kw):
    """A map with that road; change: {number of a node: (flag, height)}."""
    m = GapMap(nodes, joined=joined, water=WET, **kw)
    c = m._corridor_engine.cmap
    for k, (flag, z) in dict(change).items():
        c.n_ind[k], c.floor_z[k] = flag, z
    return m


def moved(k, dx, dy):
    return STREET[:k] + [(STREET[k][0] + dx, STREET[k][1] + dy)] + STREET[k + 1:]


FIRST = [
    # name, map, first point of the leg -> does the first segment run along the start's own road?
    ("the next node", street, (0.3, 0), True),
    ("one node on", street, (1.8, 0), True),
    ("the whole road", street, (9.3, 0), True),
    ("the road sways by half a yard", lambda: street(nodes=moved(3, 0, .45)), (9.3, 0), True),
    ("the road bends round something", lambda: street(nodes=moved(3, 0, .6)), (9.3, 0), False),
    ("the road only leads here", lambda: street(joined=[(b, a) for a, b in AHEAD]), (9.3, 0), False),
    ("a gap in the road", lambda: street(joined=AHEAD[:3] + AHEAD[4:]), (9.3, 0), False),
    ("before the gap", lambda: street(joined=AHEAD[:3] + AHEAD[4:]), (4.8, 0), True),
    ("a portal", lambda: street(joined=[(0, 6)]), (9.3, 0), False),
    ("stairs", lambda: street({k: (0, 100 + 1.5 * k) for k in range(7)}), (9.3, 0), True),
    ("another floor from the third node on", lambda: street({k: (0, 104.) for k in range(2, 7)}), (9.3, 0), False),
    ("a node without a height", lambda: street({2: (0, float("nan"))}), (9.3, 0), False),
    ("a node without a flag", lambda: street({2: (-1, 100.)}), (9.3, 0), False),
    ("in at a door", lambda: street({k: (1, 100.) for k in range(4, 7)}), (9.3, 0), False),
    ("up to that door", lambda: street({k: (1, 100.) for k in range(4, 7)}), (4.8, 0), True),
    ("the start's node has no flag", lambda: street({0: (-1, 100.)}), (9.3, 0), False),
    ("a point 0.4 yd beside a node", street, (9.3, .4), True),
    ("a point 0.6 yd beside a node", street, (9.3, .6), False),
    ("another road's node at the point", lambda: street(nodes=STREET + [(9.3, .4)]), (9.3, .35), False),
    ("a node without an edge at the point", lambda: street(dead=[(9.3, .4)]), (9.3, .35), True),
    ("two nodes at one place", lambda: street(nodes=STREET + [(9.3, .03)]), (9.3, .02), True),
    ("a parallel road", lambda: street(nodes=STREET + [(0.3, 2), (9.3, 2)], joined=AHEAD + [(7, 8)]), (9.3, 2), False),
    # the reviewer's case: a road near the start, the first point 8 yd away on another line, 5 yd higher
    ("another road", lambda: street({1: (0, 105.), 2: (0, 105.)}, nodes=[(.2, 0), (0, 8), (0, 15)], joined=[(1, 2)]),
     (0, 8), False),
    ("no road", lambda: street(nodes=[(40, 0)], joined=()), (9.3, 0), False),
]


@pytest.mark.parametrize("make, first, own", [c[1:] for c in FIRST], ids=[c[0] for c in FIRST])
def test_the_first_segment_must_run_along_the_start_s_own_road(monkeypatch, make, first, own):
    m = make()
    d, rest = GapDriver(m), [(first[0] + 9, first[1]), (first[0] + 20, first[1])]
    assert navgap._own_road(d, Grid(), at(0), at(*first)) is own
    # water at the start: the whole path as it is verified, the leg as it is sent from the character's position
    grid = Grid()
    assert navgap._verified(grid, [at(0), at(*first)] + [at(*p) for p in rest], d) is own
    assert dispatch(monkeypatch, m, grid, leg_of(first, *rest)) is own
    assert grid.asked == ([] if own else ["clear"])
    # dry ground: another first segment goes when it is free, and nobody goes against the 3D check
    m.cls = {}
    assert dispatch(monkeypatch, m, Grid(), leg_of(first, *rest)) is True
    assert dispatch(monkeypatch, m, Grid(clear=False), leg_of(first, *rest)) is own
    assert dispatch(monkeypatch, m, Grid(check=False), leg_of(first, *rest)) is False


def test_the_leg_that_begins_at_the_start_itself(monkeypatch):
    """Its first segment is held to the water as before, unless it runs along the road."""
    rest = [(9.3, 0), (20, 0)]
    for m, own in ((street(), True), (street(joined=()), False)):
        assert dispatch(monkeypatch, m, Grid(), leg_of((0, 0), *rest)) is own


def test_a_3d_link_from_the_road_keeps_its_distance_to_water(monkeypatch):
    m = GapMap([(0.3, 0)], water=WET)
    assert dispatch(monkeypatch, m, Grid(), leg_of((0.3, 0), (9, 0), mesh=[0])) is False
    assert dispatch(monkeypatch, m, Grid(), leg_of((0.3, 0), (9, 0), mesh=[1])) is False
    far = GapMap([(0.3, 0)], water=[(9, 0)])
    assert dispatch(monkeypatch, far, Grid(), leg_of((0.3, 0), (9, 0), (20, 0), mesh=[1])) is False
    assert dispatch(monkeypatch, far, Grid(), leg_of((0.3, 0), (9, 0), (20, 0))) is True


def assemble(first, grid, missing_start=False, water=(), flag=0, z=100.0, hud=False, **cfg):
    """The plan from the start to FAR over a road whose first node lies `first` yards away."""
    m = GapMap([(first, 0), (50, 0), FAR], flag, z, water=water)
    m.road = [(first, 0), (50, 0), FAR]
    grid.anchor = (first, 0)
    d = GapDriver(m, hud, **cfg)
    return navgap._assemble(d, grid, at(0), at(*FAR), 2.0, missing_start, False, hud, None, None)


def road_from(first):
    return [at(first), at(50), at(*FAR)]


def test_a_start_on_its_road_needs_no_3d_link():
    grid = Grid(recorded=False, link=False, clear=False)
    p = assemble(0.3, grid, water=WET)
    assert ends(p.points) == road_from(0.3) and not any(q.get("mesh3d_sc") for q in p.points)
    assert grid.asked == [] and grid.checked == [[at(0)] + road_from(0.3)]      # the hop is in the 3D check
    assert p.mesh_gap and p.length == 1.0


def test_a_start_a_step_beside_its_road_goes_straight_to_it():
    grid = Grid(link=False)
    p = assemble(1.0, grid)
    assert ends(p.points) == [at(0)] + road_from(1.0) and p.points[0]["mesh3d_sc"]
    assert grid.asked == ["clear"] and grid.checked == [[at(0)] + road_from(1.0)]
    assert p.length == pytest.approx(2.0)


@pytest.mark.parametrize("why", ["blocked", "water", "far", "near connector off"])
def test_other_starts_beside_the_road_ask_for_the_link_as_before(why):
    first, cfg = (2.0 if why == "far" else 1.0), ({"connector_near_yd": 0.0} if why == "near connector off" else {})
    asked = (["clear"] if why in ("blocked", "water") else []) + ["recorded", "link"]
    water = WET if why == "water" else ()
    grid = Grid(clear=why != "blocked", link=False)
    assert assemble(first, grid, water=water, **cfg) is None and grid.asked == asked
    # the link itself: taken as before, and never beside water
    grid = Grid(clear=why != "blocked")
    p = assemble(first, grid, water=water, **cfg)
    assert grid.asked == asked and (p is None) == (why == "water")
    # the recorded start comes before the link
    grid = Grid(clear=why != "blocked", recorded=True)
    p = assemble(first, grid, water=water, **cfg)
    assert grid.asked == asked[:-1] and (p is None) == (why == "water")


LEVELS = [
    # name, HUD indoors, flag and height of the road, floors in the start's cell -> is that road the start's own?
    ("inside", True, 1, 100.0, [(100.0, ROOF)], True),
    ("outside", False, 0, 100.0, [(100.0, SKY)], True),
    ("under an awning", False, 0, 100.0, [(100.0, ROOF)], False),
    ("HUD indoors, no roof in the grid", True, 1, 100.0, [(100.0, SKY)], False),
    ("the same, road without a flag", True, -1, 100.0, [(100.0, SKY)], False),          # the reviewer's case
    ("inside, the roof above", True, 1, 100.0, [(100.0, ROOF), (124.0, SKY)], True),
    ("on the bridge", False, 0, 100.0, [(90.0, ROOF), (100.0, SKY)], True),
    ("a step lower", True, 1, 100.5, [(100.0, ROOF)], True),
    ("road without a flag", True, -1, 100.0, [(100.0, ROOF)], False),
    ("outside, road without a flag", False, -1, 100.0, [(100.0, SKY)], False),
    ("HUD outdoors, road indoors", False, 1, 100.0, [(100.0, ROOF)], False),
    ("HUD indoors, road outdoors", True, 0, 100.0, [(100.0, SKY)], False),
    ("two roofed floors", True, 1, 100.0, [(100.0, ROOF), (104.25, ROOF)], False),       # the tram hall, 68.2,31.9
    ("two floors, none fits the HUD", False, 0, 100.0, [(100.0, ROOF), (104.25, ROOF)], False),
    ("under the bridge", False, 0, 90.0, [(90.0, ROOF), (100.0, SKY)], False),
    ("road on another height", True, 1, 104.0, [(100.0, ROOF)], False),
    ("road without a height", True, 1, float("nan"), [(100.0, ROOF)], False),
    ("no floor in the cell", True, 1, 100.0, [], False),
    ("two floors, HUD not read", None, 1, 100.0, [(100.0, ROOF), (124.0, SKY)], False),
    ("one floor, HUD not read", None, 1, 100.0, [(100.0, ROOF)], False),
]


@pytest.mark.parametrize("hud, flag, z, floors, own", [c[1:] for c in LEVELS], ids=[c[0] for c in LEVELS])
def test_a_start_is_on_its_road_only_with_its_level_known(monkeypatch, hud, flag, z, floors, own):
    for first, short in ((0.3, []), (1.0, ["clear"])):
        grid = Grid(link=False, floors=floors)
        p = assemble(first, grid, flag=flag, z=z, hud=hud)
        assert (p is not None) is own and grid.asked == (short if own else ["recorded", "link"])
        # not known: a recorded start or the link carries it, as before
        for proof in ("recorded", "link"):
            grid = Grid(recorded=proof == "recorded", floors=floors)
            assert assemble(first, grid, flag=flag, z=z, hud=hud) is not None
            assert grid.asked == (short if own else ["recorded", "link"][:1 + (proof == "link")])
    # water beside the start: the first chord is held to 2 yd, at the plan and at dispatch
    m, leg = GapMap([(0.3, 0)], flag, z, water=WET), leg_of((0.3, 0), (9, 0), (20, 0))
    assert navgap._verified(Grid(floors=floors), [at(0), at(0.3), at(9), at(20)], GapDriver(m, hud)) is own
    grid = Grid(floors=floors)
    assert dispatch(monkeypatch, m, grid, leg, hud) is own and grid.asked == ([] if own else ["clear"])
    # dry ground: only a free first link when the level is not known
    m = GapMap([(0.3, 0)], flag, z)
    assert dispatch(monkeypatch, m, Grid(floors=floors), leg, hud) is True
    assert dispatch(monkeypatch, m, Grid(clear=False, floors=floors), leg, hud) is own


@pytest.mark.parametrize("nodes, own", [([(0.3, 0)], True), ([], False)], ids=["edge", "no edge"])
def test_a_node_without_an_edge_is_no_own_road(nodes, own):
    m = GapMap(nodes, dead=[(0.1, 0)])
    assert navgap._own_road(GapDriver(m), Grid(), at(0), at(0)) is own


@pytest.mark.parametrize("first", [0.3, 1.0, 10.0])
def test_a_start_without_a_road_asks_for_the_link_as_before(first):
    grid = Grid()
    p = assemble(first, grid, missing_start=True)
    assert grid.asked == ["link"] and ends(p.points) == [at(0)] + road_from(first)
    grid = Grid(link=False)
    assert assemble(first, grid, missing_start=True) is None and grid.asked == ["link"]


@pytest.mark.parametrize("first", [0.3, 1.0, 2.0])
def test_no_start_passes_a_failing_3d_check(first):
    grid = Grid(check=False)
    assert assemble(first, grid) is None and grid.checked == [[at(0)] + road_from(first)]


def test_from_a_stand_beside_false_water_to_a_goal_off_the_roads(monkeypatch):
    """The stand of 277 -> 1439: plan and dispatch, everything but the 3D grid's own answers is real."""
    grid = Grid()
    grid.anchor = (290, 0)
    monkeypatch.setattr(navgap, "_local", lambda d: grid)
    monkeypatch.setattr(nd, "talk_floor_rows", lambda *a: (None, {"9001": [at(301) + (100.0,)]}))
    monkeypatch.setattr(nd, "target_positions", lambda t: [at(301)])
    m = GapMap([(0.4, 0), (50, 0), (290, 0)], water=WET)
    m.road = [(0.4, 0), (50, 0), (290, 0)]
    d = GapDriver(m, target=NPC)
    p = navgap.candidate(d, at(*FAR), 2.0, {}, None, True)
    assert p and ends(p.points) == [at(0.4), at(50), at(290), at(*FAR)]
    assert grid.asked == ["link"]                       # the last piece, to the goal
    assert navgap.dispatch_ok(d, p.points) is True
    m.gadj[0] = []                                      # no road at the start: the water keeps it back
    assert navgap.dispatch_ok(d, p.points) is False
