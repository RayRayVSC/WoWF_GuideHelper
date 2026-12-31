"""The 3D connector (2026-12-23) does not lead through a closed place in its closed direction: what cut the character
off is often that place, and the 3D grid does not know it. It is asked again round that place, at most twice. Both
places of the search by sight that ask it: the early end (known ground in sight, none of it leads to the goal) and the
older one (no known ground in sight). Then the leg as it is sent. Fakes of test_departures.py, but the closed places are
read and judged by the map's own code; the last tests walk whole legs over a tiny map with the fake executor of
test_obs_prefold.py. No 3D grid, no game, no process."""
import os
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_obs_prefold as legs  # noqa: E402
from test_departures import CROWD, GOAL, POCKET, YD, SightMap, at, driver, ends, nd, navmap  # noqa: E402

quiet = legs.quiet                                      # the tiny map's scale and folders, for every test here
ROAD = (0, 60)                                          # the road that leads to the goal, 60 yd south of the start
ROADS = [ROAD, (0, 64), (0, 68), (0, 72)]               # the 3D planner's candidates, the nearest first
SOUTH, NORTH, EAST = 90, 270, 0


def table(rows):
    """closed_places.tsv; rows: (place in map percent, closed heading)."""
    text = "".join("1.0\t%.4f\t%.4f\t%.1f\tstall\ttest\t-\n" % (tuple(p) + (h,)) for p, h in rows)
    return ("t\tx\ty\theading\tkind\tsrc\tnote\n" + text).encode()


class ClosedMap(SightMap):
    """rows: closed_places.tsv as (yards east, yards south, closed heading). seen False: no known ground in sight."""
    crosses_closed = navmap.NavMap.crosses_closed

    def __init__(self, top, rows, seen=True, roads=(ROAD,), nodes=None, leads=(), **kw):
        SightMap.__init__(self, nodes or POCKET + list(roads), leads=leads or range(4, 4 + len(roads)),
                          seen=range(4) if seen else (), **kw)
        self.top = top
        (top / "closed_places.tsv").write_bytes(table((at(x, y), h) for x, y, h in rows))
        self.closed = navmap.NavMap._read_closed(self)
        assert len(self.closed) == len(rows)

    def path(self, name):
        return str(self.top / name)


class Planner(object):
    """The 3D planner. ways: its answers one after the other, the last one stays: the places of a way to its first
    candidate (yards), None for straight there, or the words of a refusal. It notes the candidates (numbers in ROADS)
    and the learned blocks of each question."""

    def __init__(self, ways):
        self.ways, self.nodes, self.blocks, self.files = list(ways), [], [], []

    def __call__(self, payload):
        self.nodes.append([c["node"] - 4 for c in payload["candidates"]])
        self.files.append(Path(payload["learned"]))
        text = self.files[-1].read_text() if self.files[-1].is_file() else ""
        head, *rows = text.splitlines() or [HEAD[:-1]]
        assert head == HEAD[:-1]                        # the real one reads no row of a file without it
        self.blocks.append([ln.split("\t")[1:] for ln in rows])
        way = self.ways.pop(0) if len(self.ways) > 1 else self.ways[0]
        if isinstance(way, str):
            return {"ok": False, "why": way}
        c = payload["candidates"][0]
        pts = [payload["start"], [c["x"], c["y"]]] if way is None else [list(at(*p)) for p in way]
        return {"ok": True, "gate": "pass", "node": c["node"], "goal_xy": [c["x"], c["y"]], "length_yd": 1.0,
                "pts": pts}


def search(top, rows, seen=True, ways=(None,), before=None, tried=(), **kw):
    """One search of the connector: (leg or the name of the stop, everything that it leaves behind, the planner)."""
    d, budget, planner = driver(ClosedMap(top, rows, seen, **kw)), {"connector_tried": list(tried)}, Planner(ways)
    d._conn_noreach, d._mesh3d_runner, d._mesh3d_learned_override = before, planner, str(top / "learned_blocks.tsv")
    try:
        leg = d.connector_leg(budget, "t", GOAL)
    except nd.HardStop as err:
        leg = err.result
    return leg, dict(noreach=d._conn_noreach, budget=budget, stats=d.stats, logs=d.logs), planner


REJECTED = "t: connector mesh3d: rejected (goes through the closed place %.4f,%.4f in its closed direction), "
AGAIN, GIVEN_UP = REJECTED + "asked again", REJECTED + "given up"
NO_WAY = {True: None, False: "off_graph_no_seen_way"}   # known ground in sight or not: how a search without a way ends
both_places = pytest.mark.parametrize("seen", [True, False], ids=["early end", "older place"])


@pytest.mark.parametrize("seen, before, after", [(True, None, 4), (True, 2, 2), (True, 9, 4), (False, None, None),
                                                 (False, 3, 3)])
def test_only_ways_through_a_closed_place_end_as_no_way_at_all(tmp_path, seen, before, after):
    leg, left, planner = search(tmp_path, [(0, 30, SOUTH)], seen, before=before, roads=ROADS)
    none, same, _ = search(tmp_path, [], seen, ["no_safe_mesh_route"], before, roads=ROADS)
    assert leg == none == NO_WAY[seen] and left["noreach"] == after
    assert planner.nodes == [[0, 1, 2, 3], [1, 2, 3], [2, 3]]                   # asked again, at most twice
    place = at(0, 30)
    assert left["logs"][-3:] == [AGAIN % place, AGAIN % place, GIVEN_UP % place]
    assert "no safe route" in same["logs"].pop()
    del left["logs"][-3:]
    assert left == same                                 # the words, the state, the counters, nothing used up


ROUND_IT = [(0, 0), (6, 10), (6, 50), ROAD]             # past a place at 0, 30 (its barrier ends 1.5 yd aside)


@both_places
def test_a_way_round_the_closed_place_is_taken(tmp_path, seen):
    leg, left, planner = search(tmp_path, [(0, 30, SOUTH)], seen, [None, ROUND_IT], roads=ROADS)
    assert ends(leg) == [at(*p) for p in ROUND_IT] and all(q["mesh3d_conn"] for q in leg)
    assert left["stats"] == {"connector_mesh3d": 1} and left["budget"]["connector_tried"] == ["mesh3d"]
    assert left["noreach"] is None and [s for s in left["logs"] if "rejected" in s] == [AGAIN % at(0, 30)]
    # without the node behind it, and with the place as closed ground: the middle of its barrier, half its length
    assert planner.nodes == [[0, 1, 2, 3], [1, 2, 3]]
    x, y = at(0, 30.3)
    assert planner.blocks == [[], [["%.4f" % x, "%.4f" % y, "", "1.50", "closed_place"]]]


def test_the_third_question_knows_both_places(tmp_path):
    rows, far = [(0, 30, SOUTH), (6, 40, SOUTH)], [(0, 0), (-6, 10), (-6, 50), ROAD]
    leg, left, planner = search(tmp_path, rows, True, [None, ROUND_IT, far], roads=ROADS)
    assert ends(leg) == [at(*p) for p in far] and planner.nodes[2] == [2, 3]
    assert [s for s in left["logs"] if "rejected" in s] == [AGAIN % at(0, 30), AGAIN % at(6, 40)]
    assert [q[:2] for q in planner.blocks[2]] == [["%.4f" % c for c in at(x, y + .3)] for x, y, _ in rows]


@both_places
def test_a_road_that_was_tried_before_is_not_offered_again(tmp_path, seen):
    leg, left, planner = search(tmp_path, [(0, 30, SOUTH)], seen, tried=[4], roads=ROADS)
    assert leg == NO_WAY[seen] and planner.nodes == [[1, 2, 3], [2, 3], [3]]
    assert left["budget"]["connector_tried"] == [4]


HEAD = "t\tmapx\tmapy\tz\tradius_yd\twhy\n"
ROW, KNOWN = "1\t40.0000\t41.0000\t\t0.80\tstall", [["40.0000", "41.0000", "", "0.80", "stall"]]
PLACES = [(0, 30, SOUTH), (6, 40, SOUTH)]


def disc(x, y, radius="1.50", why="closed_place"):
    """The learned block of a place that is closed to the south: the middle of its barrier."""
    return ["%.4f" % c for c in at(x, y + .3)] + ["", radius, why]


def search_with(text, top, monkeypatch, *args, **kw):
    """search() with this learned_blocks.tsv (None: there is none): the file keeps its bytes and no copy of it is left."""
    file, raw = top / "learned_blocks.tsv", None if text is None else text.encode("ascii")
    if raw is not None:
        file.write_bytes(raw)
    (top / "tmp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(top / "tmp"))
    found = search(top, *args, **kw)
    assert (file.read_bytes() if file.exists() else None) == raw and os.listdir(top / "tmp") == []
    return found


@pytest.mark.parametrize("text, old", [(None, []), (HEAD + ROW + "\n", KNOWN), (HEAD + ROW, KNOWN), (HEAD + ROW + "\r\n", KNOWN),
                                       (HEAD[:-1], []), ("", [])],
                         ids=["no learned blocks", "learned blocks", "no newline at the end", "a Windows line end",
                              "the head without a newline", "an empty file"])
def test_the_learned_blocks_stay_as_they_are(tmp_path, monkeypatch, text, old):
    _leg, _left, planner = search_with(text, tmp_path, monkeypatch, PLACES, True, [None, ROUND_IT, None], roads=ROADS)
    new = [disc(x, y) for x, y, _ in PLACES]
    assert planner.blocks == [old, old + new[:1], old + new]                    # every question knows them, every place has its row
    file = tmp_path / "learned_blocks.tsv"
    assert planner.files[0] == file and file not in planner.files[1:]


@pytest.mark.parametrize("fails, asked", [(1, 1), (2, 2), (3, 2)], ids=["for the second question", "the first place for the third",
                                                                     "the second place for the third"])
@both_places
def test_a_place_that_cannot_be_written_ends_the_questions(tmp_path, monkeypatch, seen, fails, asked):
    """Without it the planner would not know what it is asked to go round."""
    real, calls = nd.mesh_connector.append_learned_block, []

    def append(*a, **k):
        calls.append(k["learned_path"])
        return (False, k["learned_path"], False) if len(calls) == fails else real(*a, **k)
    monkeypatch.setattr(nd.mesh_connector, "append_learned_block", append)
    leg, left, planner = search_with(HEAD + ROW + "\n", tmp_path, monkeypatch, PLACES, seen,
                                     [None, ROUND_IT, [(0, 0), (-6, 10), (-6, 50), ROAD]], roads=ROADS)
    assert leg == NO_WAY[seen] and len(planner.nodes) == asked and len(calls) == fails
    assert left["logs"][-1] == "t: connector mesh3d: no safe route (mesh3d_blocks_append)"
    assert left["stats"] == {} and left["budget"]["connector_tried"] == []


@pytest.mark.parametrize("radius, enough", [("1.50", True), ("3.00", True), ("1.20", False)], ids=["as wide", "wider", "smaller"])
@both_places
def test_a_place_that_is_a_learned_block_already(tmp_path, monkeypatch, seen, radius, enough):
    """The questions go on with the block that is there; a smaller one does not take the place's row."""
    row = disc(0, 30, radius, "stall")
    leg, _left, planner = search_with(HEAD + "\t".join(["1"] + row) + "\n", tmp_path, monkeypatch, PLACES[:1], seen,
                                      [None, ROUND_IT], roads=ROADS)
    assert ends(leg) == [at(*p) for p in ROUND_IT]
    assert planner.blocks == [[row], [row] if enough else [row, disc(0, 30)]]


@pytest.mark.parametrize("why", ["no way", "water", "keep-away", "a multi-floor place", "no other road"])
@both_places
def test_the_other_refusals_end_the_questions(tmp_path, seen, why):
    ways, kw = [None, "no_safe_mesh_route" if why == "no way" else ROUND_IT, None], {}
    if why == "water":
        kw = dict(water=[(6, 30)])
    elif why == "keep-away":
        kw = dict(avoid=[(6, 50, 3)])
    elif why == "a multi-floor place":
        ways[1], kw = [(0, 0), (6, 10), (26, 50)], dict(zones=[(30, 50, 8)])
    more = why != "no other road"
    leg, left, planner = search(tmp_path, [(0, 30, SOUTH)], seen, ways, roads=ROADS if more else ROADS[:1], **kw)
    assert leg == NO_WAY[seen] and len(planner.nodes) == 1 + more
    assert left["stats"] == {} and left["budget"]["connector_tried"] == []


def test_no_room_for_the_copy_is_no_way(tmp_path, monkeypatch):
    def full(*_a, **_k):
        raise PermissionError("no")
    monkeypatch.setattr(tempfile, "mkstemp", full)
    leg, _left, planner = search(tmp_path, [(0, 30, SOUTH)], roads=ROADS)
    assert leg is None and len(planner.nodes) == 1


@pytest.mark.parametrize("row", [(0, 30, NORTH), (2, 30, SOUTH), (0, 30, EAST), (0, 62, SOUTH), (0, -2, SOUTH)],
                         ids=["against its direction", "beside it", "across it", "behind the road", "behind the start"])
@both_places
def test_other_ways_near_a_closed_place_are_taken(tmp_path, seen, row):
    leg, left, planner = search(tmp_path, [row], seen)
    free, same, _ = search(tmp_path, [], seen)
    assert ends(leg) == [at(0), at(*ROAD)] and leg == free and left == same and len(planner.nodes) == 1
    assert left["stats"] == {"connector_mesh3d": 1} and left["budget"]["connector_tried"] == ["mesh3d"]


@pytest.mark.parametrize("row, hit", [((0, .3, SOUTH), True), ((0, 10, SOUTH), True), ((5, 20, EAST), True),
                                      ((10, 59, SOUTH), True), ((0, 30, SOUTH), False)],
                         ids=["0.3 yd ahead", "first chord", "second chord", "last chord", "where the way does not go"])
@both_places
def test_every_chord_of_the_way_counts(tmp_path, seen, row, hit):
    # the worker's points within 0.5 yd of the character are left out: the first chord is the one that is walked
    way = [(0, 0), (0, .4), (0, 20), (10, 20), (10, 58), ROAD] if row[0] < 10 else [(0, 0), (10, 20), (10, 60), ROAD]
    leg, left, _planner = search(tmp_path, [row], seen, [way])
    assert (leg == NO_WAY[seen]) is hit and (AGAIN % at(*row[:2]) in left["logs"]) is hit
    assert hit or ends(leg) == [at(0)] + [at(*p) for p in way if p not in ((0, 0), (0, .4))]


@pytest.mark.parametrize("row, hit", [((0, 59.4, SOUTH), True), ((0, 59.4, NORTH), False), ((0, 60, SOUTH), False)],
                         ids=["before the road", "against its direction", "behind the road"])
@both_places
def test_the_step_from_the_way_to_the_road_counts(tmp_path, seen, row, hit):
    """The planner's way ends up to half a yard before the node that it leads to."""
    leg, _left, _planner = search(tmp_path, [row], seen, [[(0, 0), (0, 59.5)]])
    assert leg == NO_WAY[seen] if hit else ends(leg) == [at(0), at(0, 59.5)]


@both_places
def test_the_log_names_the_place_that_is_in_the_way(tmp_path, seen):
    rows = [(0, 30, NORTH), (3, 30, SOUTH), (0, 40, SOUTH), (0, 50, SOUTH)]
    leg, left, _planner = search(tmp_path, rows, seen)
    assert leg == NO_WAY[seen] and [s for s in left["logs"] if "rejected" in s] == [AGAIN % at(0, 40)]


@pytest.mark.parametrize("row, hit", [((0, 12, SOUTH), True), ((0, 12, NORTH), False), ((2, 12, SOUTH), False)],
                         ids=["through it", "against its direction", "beside it"])
def test_a_closed_place_before_the_road_behind_a_crowd_of_zone_nodes(tmp_path, row, hit):
    """The reviewer's case: 200 nodes of a multi-floor place used up the checks, the older place had no way at all. Now
    that they are passed over it finds the road 26.7 yd away, and the closed place before it counts."""
    road = (0, 26.7)
    leg, _left, planner = search(tmp_path, [row], False, nodes=CROWD + [road], leads=range(201), zones=[(30, 0, 26)])
    assert len(planner.nodes) == 1
    assert leg == "off_graph_no_seen_way" if hit else ends(leg) == [at(0), at(*road)]


def test_the_fake_map_is_10_yd_a_percent(tmp_path):
    cp, = ClosedMap(tmp_path, [(0, 30, SOUTH)]).closed
    assert (cp["wx"], cp["wy"]) == (50 * YD, 50 * YD + 30) and abs(cp["ux"]) < 1e-9 and cp["uy"] == 1.0


# ---------------------------------------------------------------- the leg as it is sent
def spot(x, y):
    """Yards from the start of the tiny map's street (it runs 24 yd east) in map percent."""
    return round(50 + x / legs.YD, 4), round(50 + y / legs.YD, 4)


# ways to the street round the end of a barrier that lies in the straight way there; the closed place: 0.3 yd before the
# middle of its barrier of 3 yd, both closed to the north
ROUND = {"a leg of its own": ([(12, 9), (16, 9), (16, 0)], (13, 4.8)),
         "joined with the first leg": ([(12.6, 1.2), (13.7, .6), (12.96, 0)], (11.7, .8))}


@pytest.fixture
def walk(tmp_path, monkeypatch):
    """A whole leg to the end of the street behind the given connector. smooth(driver, leg): what the last smoothing
    step makes of the leg. Returns the driver, its budget, how the order ended, the points of the route file."""
    def run(way, place, smooth=None):
        (legs.world(tmp_path) / "closed_places.tsv").write_bytes(table([(spot(*place), NORTH)]))
        d = legs.order(tmp_path)
        d.pos = spot(*way[0]) + (0.0,)
        conn = [{"x": spot(*p)[0], "y": spot(*p)[1], "mode": "run", "tol": None, "mesh3d_conn": True,
                 "flags": ["narrow", "explore", "noedge"] if k else []} for k, p in enumerate(way)]
        assert d._closed_on_way([spot(*p) for p in way]) is None
        assert d._closed_on_way([spot(*way[-1])]) is d.m.closed[0]
        monkeypatch.setattr(nd.Driver, "connector_leg", lambda self, *a, **k: [dict(q) for q in conn])
        if smooth:
            monkeypatch.setattr(nd.Driver, "hopsmooth_leg", lambda self, leg, label: smooth(self, leg))
        d.ex.xs, budget = (d.pos[0], 52.0), d.new_budget()
        status = d.go_to((52.0, 50.0), budget, "test", final_walk=False)
        route = [q.split()[1:3] for f in tmp_path.glob("route_*.txt") for q in f.read_text().splitlines()
                 if q[:2] == "p "]
        return d, budget, status, route
    return run


@pytest.mark.parametrize("which", list(ROUND))
def test_a_3d_way_is_sent_as_it_was_judged(walk, which):
    d, _budget, status, route = walk(*ROUND[which])
    assert status[0] == "arrived" and d.ex.walks == 1 and not d.stats.get("hopsmooth_points_removed")
    assert route[:3] == [["%.4f" % c for c in spot(*p)] for p in ROUND[which][0]]
    assert (len(route) > 3) is ("joined" in which)      # the rest is the street


@pytest.mark.parametrize("which", list(ROUND))
def test_a_3d_way_cut_short_through_the_closed_place_is_not_sent(walk, which):
    way, place = ROUND[which]
    d, budget, status, route = walk(way, place, lambda d, leg: [leg[0]] + leg[2:])
    assert status == ("failed", "unreached: unsafe final 3D connection") and d.ex.walks == 0 and route == []
    assert d.logs[-1] == "test: connector mesh3d: the final leg goes through the closed place %.4f,%.4f in its " \
                         "closed direction" % spot(*place)
    assert d.leg_no == d.stats["legs"] == budget["legs"] == 0               # as if the leg had never been made


def test_the_road_behind_the_connector_is_the_planner_s_own_matter(walk):
    def closed_road(d, leg):
        """A closed place on the street, beyond the connector: the ordinary rules of the road hold there."""
        x, y = d.m.to_yd(*spot(18, 0))
        d.m.closed.append(dict(d.m.closed[0], wx=x, wy=y, h=0.0, ux=1.0, uy=0.0, b1=(x, y + 1.5), b2=(x, y - 1.5)))
        assert d._closed_on_way([(q["x"], q["y"]) for q in leg]) is d.m.closed[1]
        return leg
    d, _budget, status, _route = walk(*ROUND["joined with the first leg"], closed_road)
    assert status[0] == "arrived" and d.ex.walks == 1
