"""Offline exact water boundaries for the final route passed to walk2."""
from pathlib import Path
from types import SimpleNamespace
import pytest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navmap
import navwatergate


CIRCLE = dict(cat="water", kind="circle", x=50., y=50., r=1.5)
POLY = dict(cat="water", kind="poly",
            pts=[(49.5,49.5),(50.5,49.5),(50.5,50.5),(49.5,50.5)])


def check(shape, points, start=None, scale=(1.,1.)):
    m = SimpleNamespace(shapes=[shape], to_yd=lambda x,y:(scale[0]*x,scale[1]*y))
    leg = [dict(x=x,y=y,flags=["narrow","noedge"]) for x,y in points]
    return navwatergate.refusal(m, leg, start or points[0])


@pytest.mark.parametrize("shape", [CIRCLE, POLY])
@pytest.mark.parametrize("points", [
    [(48.,50.),(52.,50.)], [(50.,50.),(50.,50.)],
    [(49.9,50.),(50.2,50.)], [(50.,52.),(50.,48.)],
    [(48.,48.),(52.,52.)], [(48.,49.),(48.,50.),(52.,50.)],
])
def test_inside_or_crossing(shape, points):
    assert check(shape,points)


@pytest.mark.parametrize("shape", [CIRCLE, POLY])
def test_include_real_start_to_first_point(shape):
    assert check(shape,[(52.,50.),(54.,50.)],start=(48.,50.,0.))


@pytest.mark.parametrize("shape,y", [(CIRCLE,51.5), (POLY,50.5)])
def test_tangent_and_route_precision(shape,y):
    assert check(shape,[(48.,y),(52.,y)])
    assert check(shape,[(48.,y+.00004),(52.,y+.00004)])
    assert check(shape,[(48.,y+.00006),(52.,y+.00006)]) is None


def test_radius_is_in_yards():
    route = [(49.,50.1),(51.,50.1)]
    assert check(CIRCLE,route,scale=(17.7,11.8))
    assert check(CIRCLE,route,scale=(11.8,17.7)) is None


def test_shortcut_through_thin_polygon():
    strip = dict(POLY,pts=[(50.,49.),(50.0001,49.),(50.0001,51.),(50.,51.)])
    assert check(strip,[(44.847,50.),(51.5,50.)])


@pytest.mark.parametrize("cat", ["levels","nostep","noexplore","field","avoid","hazard"])
def test_other_shapes_keep_their_existing_policy(cat):
    assert check(dict(CIRCLE,cat=cat),[(48.,50.),(52.,50.)]) is None


@pytest.mark.parametrize("shape", [dict(CIRCLE,r=-1),dict(CIRCLE,r=float("nan")),dict(POLY,pts=[])])
def test_bad_geometry_does_not_approve_a_crossing(shape):
    assert check(shape,[(48.,50.),(52.,50.)])


def test_current_file_wins_over_a_held_graph(tmp_path):
    m = navmap.NavMap(1453,mapdir=str(tmp_path),scale=(17.7,11.8))
    m.build_cache_autosave = False
    def no_build(*args, **kwargs):
        raise AssertionError("checking the route must not build the map")
    m.ensure = m.build = no_build
    m.shapes = []
    leg = [dict(x=51.,y=50.)]
    assert navwatergate.refusal(m,leg,(49.,50.)) is None
    navmap.append_tsv(m.path("nogo.tsv"),["kind","coords","reason"],
                      [["wcircle","50 50 0.1","test"]])
    assert "water circle" in navwatergate.refusal(m,leg,(49.,50.))


def test_current_file_failure():
    def read():
        raise OSError("unreadable")
    assert "cannot check" in navwatergate.refusal(SimpleNamespace(read_nogo=read),[{}],(1.,2.))
