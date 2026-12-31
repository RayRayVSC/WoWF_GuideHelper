import math
import random
from types import SimpleNamespace

import pytest

import navmap
from navdense import HeadingRows, proven_bins


def polar(degrees, radius=1.0):
    angle = math.radians(degrees)
    return radius * math.cos(angle), radius * math.sin(angle)


def fixture(origins, edges, records=(), blocked=False, jump=None):
    pts = list(origins)
    rows = [[] for _ in origins]
    for i, point in edges:
        j = len(pts)
        pts.append(point)
        rows[i].append((j, 1.0))
        rows.append([])
    near = [(abs(y) + abs(x), i) for i, (x, y) in enumerate(origins)]
    return SimpleNamespace(
        gx=[x for x, _ in pts], gy=[y for _, y in pts], gadj=rows,
        _gr={}, against_cost_yd=0, nodes_near=lambda *a: near,
        _own_stall_blocked=lambda *a: blocked, _eps_near=lambda *a: (0,),
        _own_crossings=lambda *a: records, jump_near=lambda *a: jump,
    )


def compare(m, heading=0, segment=((-0.8, 0.0), (0.8, 0.0)), cap=1000):
    a, b = segment
    m.stepdowns = [(a, b, heading, 1.0, "drop")]
    navmap.NavMap._against_costs(m, {})
    reference = m._gr["against"]["marks"][0]
    near = m.nodes_near()
    actual = HeadingRows(m, cap).marks(near, a, b, heading,
                                       (a[0]+b[0])/2, (a[1]+b[1])/2,
                                       navmap.OWN_CROSS_TOL_YD)
    assert actual == reference
    return actual


@pytest.mark.parametrize("angles,expected", [([180.1,194.9], 2), ([194.9,180.1], 0)])
def test_first_eligible_edge_decides_bucket(angles, expected):
    # The 239 degree crossing proves only the 194.9 degree direction.
    edges = [(0, polar(h)) for h in angles]
    m = fixture([(0.,0.)], edges, [(239.,1,1,(0.,1.),True)])
    assert len(compare(m)) == expected


@pytest.mark.parametrize("blocked,jump,count", [
    (True,None,1), (False,None,0), (True,{"state":"ok"},0),
    (False,{"state":"failed"},0), (True,{"state":"failed"},1),
])
def test_stall_and_nearest_jump(blocked, jump, count):
    records = [(180.,0,0,(0.,.3),False), (180.,0,0,(.3,.51),False)]
    m = fixture([(0.,0.)], [(0,(-1.,0.))], records, blocked, jump)
    assert len(compare(m)) == count


def test_abutting_geometry_and_zero_length_do_not_create_extra_marks():
    m = fixture([(0.,0.), (-.8,0.), (0.,.301)], [
        (0,(-1.,0.)), (0,(0.,0.)), (1,(-1.8,0.)), (2,(-.9,.301))])
    assert len(compare(m)) == 1
    compare(m, segment=((0.,0.),(0.,0.)))


def test_wrapped_heading_can_round_to_360_in_the_original_bucket():
    m = fixture([(0.,0.)], [(0,(1.,-1.e-18)), (0,(1.,1.e-18))])
    assert math.degrees(math.atan2(-1.e-18, 1.)) % 360. == 360.
    assert len(compare(m, heading=180.)) == 2


def test_each_certified_bin_proves_both_limits_under_the_native_verdict():
    for heading in (0.,3.,30.,37.5,44.99,180.,315.,359.99,360.):
        cr = [(heading,1,1,(.25,.75),False)]
        for k in proven_bins(cr,set(range(25))):
            for angle in ((360.,) if k == 24 else (k*15.,k*15.+14.999999999999)):
                assert navmap._own_from_crossings(cr, angle) is not None
    for iv in (None, (.1,.2), (.2,.6999)):
        assert not proven_bins([(0.,1,1,iv,True)], set(range(25)))


def test_interleaved_rows_match_native_order_with_and_without_cache():
    rng = random.Random(2879)
    for heading in (0.,90.,119.99999999,120.,179.,225.,359.99999999,360.):
        origins = [(rng.uniform(-.3,.3),rng.uniform(-.3,.3)) for _ in range(8)]
        edges = [(i, polar(rng.randrange(360))) for i in range(len(origins)) for _ in range(55)]
        records = [(rng.randrange(360),rng.randrange(2),rng.randrange(3),(.1,.4),bool(i%2))
                   for i in range(13)] + [(201.,1,2,(.4,.9),True)]
        m = fixture(origins, edges, records)
        cached = compare(m, heading)
        assert compare(m, heading, cap=7) == cached


@pytest.mark.parametrize("tolerance", [1.0, navmap.JOIN_YD])
def test_build_distance_shortcut_at_both_thresholds(tolerance):
    rng = random.Random(404)
    pairs = [tuple(rng.uniform(-4.,4.) for _ in range(8)) for _ in range(400)]
    for delta in (0., 1.e-11, -1.e-11):
        height = tolerance + delta
        pairs.extend([(0.,0.,0.,0.,0.,height,0.,height),
                      (0.,0.,2.,0.,1.,height,3.,height),
                      (0.,0.,2.,0.,2.+height,0.,3.+height,0.)])
    for args in pairs:
        assert navmap.seg_seg_le(*args,tolerance) == (navmap.seg_seg_dist(*args) <= tolerance)


@pytest.mark.parametrize("size,city,fast,incremental,blocked,jump,crossed,accelerated,penalty", [
    (96, 1453, True, True, False, None, False, True, True),
    (96, 1453, True, True, False, None, True, True, False),
    (96, 1453, True, True, True, None, True, True, True),
    (96, 1453, True, True, True, "ok", False, True, False),
    (96, 1453, True, True, True, "failed", False, True, True),
    (95, 1453, True, True, False, None, False, False, True),
    (96, 1455, True, True, False, None, False, False, True),
    (96, 1453, False, True, False, None, False, False, True),
    (96, 1453, True, False, False, None, False, False, True),
])
def test_incremental_drop_without_manual_hazard(monkeypatch, size, city, fast, incremental,
                                                blocked, jump, crossed, accelerated, penalty):
    def build(enable):
        m = object.__new__(navmap.NavMap)
        origins = [(0., 0.)] * size
        edges = [(i, direction) for i in range(size) for direction in ((-1., 0.), (1., 0.))]
        samples = [(180., 0, 0, (0., .8), True)] if crossed else []
        data = fixture(origins, edges, samples, blocked, {"state": jump} if jump else None)
        vars(m).update(vars(data))
        m.stepdowns = [((-.8, 0.), (.8, 0.), 0., 1., "drop")]
        m.mapid = city
        m.fast_plan = enable
        m.against_cost_yd = 20.
        if incremental:
            m._gr["redo"] = set(range(len(m.gx)))
        info = {}
        m._against_costs(info)
        assert "manual_hazard_cells" not in info
        return m.against_unproven_edges, m._gr["against"], m.gadj, info

    reference = build(False)
    assert len(reference[0]) == (size if penalty else 0)
    assert reference[2][0][0][1] == (21. if penalty else 1.)
    assert reference[2][0][1][1] == 1.
    calls = []
    grade = HeadingRows.marks
    def record(self, *args):
        calls.append(len(args[0]))
        return grade(self, *args)
    monkeypatch.setattr(HeadingRows, "marks", record)
    assert build(fast) == reference
    assert calls == ([size] if accelerated else [])
