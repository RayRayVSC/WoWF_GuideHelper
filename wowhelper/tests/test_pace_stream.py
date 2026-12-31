"""Compare compact-map pace decisions with the native interval union."""
import random

import navmap
import navroute_rows
import pytest


def fixture(rows):
    m = navmap.NavMap.__new__(navmap.NavMap)
    m.fast_plan = True
    m.gadj = ()
    m._own_stall_blocked = lambda wx, wy: False
    m._eps_near = lambda x, y, radius: [0, 1]
    m._fp_iter_own_crossings = lambda *args: iter(rows)
    return m


def test_stops_only_when_run_proven():
    def source():
        yield (359., 0, 1, (.1, .8), False)
        yield (90., 1, 1, (.0, .9), True)
        yield (45., 1, 1, (.0, .5), True)
        raise AssertionError("unneeded tail")
    m = fixture(source())
    navroute_rows._install_pace(m, tuple, list)
    assert m.own_passed(2., 3., 0.) == "run"


@pytest.mark.parametrize("bearing", [315., 314.999999, 0., 45., 45.000001])
@pytest.mark.parametrize("interval", [None, (0., .5), (0., .4999999995), (0., .49999999)])
def test_boundaries(bearing, interval):
    m = fixture([(bearing, 0, 1, interval, True)])
    native = m.own_passed(2., 3., 0.)
    navroute_rows._install_pace(m, tuple, list)
    assert m.own_passed(2., 3., 0.) == native


def test_stall_and_missing_episodes_skip_evidence():
    m = fixture(None)
    navroute_rows._install_pace(m, tuple, list)
    m._own_stall_blocked = lambda *a: True
    assert m.own_passed(0., 0., 90.) is None
    m._own_stall_blocked = lambda *a: False
    m._eps_near = lambda *a: []
    assert m.own_passed(0., 0., 90.) is None


def test_threshold_uses_all_partial_intervals():
    rng = random.Random(230913)
    m = fixture([])
    navroute_rows._install_pace(m, tuple, list)
    for i in range(1200):
        heading = rng.uniform(-360., 360.)
        data = []
        for j in range(rng.randrange(80)):
            iv = tuple(sorted((rng.random(),rng.random()))) if j%4 else None
            data.append((heading+rng.choice([-45., 45., 360., 90., rng.uniform(-359.,359.)]),
                         j%2, rng.randrange(5), iv, bool(rng.randrange(2))))
        m._fp_iter_own_crossings = lambda *a: iter(data)
        assert m.own_passed(0.,0.,heading) == navmap._own_from_crossings(data,heading)


def test_custom_sources_preserved():
    m = fixture([])
    navroute_rows._install_pace(m, tuple, list)
    m._own_crossings = lambda *a: [(0., 0, 1, (.1, .8), False)]
    assert m.own_passed(0.,0.,0.) == "walk"
    del m._own_crossings
    m._fp_own_crossings = lambda *a: [(0., 0, 1, (.1, .8), True)]
    assert m.own_passed(0.,0.,0.) == "run"


def test_custom_radius_and_tolerance():
    m = fixture([])
    events = []
    m._eps_near = lambda x,y,r: events.append((x,y,r)) or [7]
    m._fp_iter_own_crossings = lambda *args: events.append(args) or iter([])
    navroute_rows._install_pace(m, tuple, list)
    assert m.own_passed(1.,2.,90.,r=1.5,tol=.05) is None
    assert events == [(1.,2.,2.5),(1.,2.,1.5,[7],.05)]
