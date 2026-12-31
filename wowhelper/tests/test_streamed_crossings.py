import pytest

import navdense
import navmap
from test_dense_drop_grading import fixture


def grade(records, monkeypatch, expected, consumed):
    m = fixture([(0., 0.)], [(0, (-1., 0.))], records)
    a, b = (-.8, 0.), (.8, 0.)
    m.stepdowns = [(a, b, 0., 1., "drop")]
    navmap.NavMap._against_costs(m, {})
    reference = m._gr["against"]["marks"][0]
    queried = []

    def batches(*args):
        for row in records:
            queried.append(row)
            yield [row]

    monkeypatch.setattr(navdense, "evidence_batches", batches)
    actual = navdense.HeadingRows(m).marks(m.nodes_near(), a, b, 0., 0., 0., navmap.OWN_CROSS_TOL_YD)
    assert actual == reference and len(actual) == expected
    assert len(queried) == consumed


def test_first_proven_crossing_skips_the_tail(monkeypatch):
    grade([(180., 2, 3, (0., .6), False), (10., 2, 4, None, True)], monkeypatch, 0, 1)


def test_coverage_on_rounding_boundary_uses_complete_list(monkeypatch):
    grade([(180.,2,3,(0.,.5-5e-10),False), (10.,2,4,None,True)], monkeypatch, 0, 2)


@pytest.mark.parametrize("episode,poly,expected", [(1,2,0), (2,2,1), (1,3,1)])
def test_partial_coverage_spanning_batches(monkeypatch, episode, poly, expected):
    grade([(178.,1,2,(.0,.25),True), (181.,episode,poly,(.25,.51),False)], monkeypatch, expected, 2)


@pytest.mark.parametrize("heading,expected", [(135.,0), (134.999999,1)])
def test_angle_boundary_uses_original_predicate(monkeypatch, heading, expected):
    grade([(heading,1,1,(0.,1.),True)], monkeypatch, expected, 1)


def test_native_api_retains_list_and_iterator_order():
    m = navmap.NavMap.__new__(navmap.NavMap)
    m.gx, m.gy = [0., 1., 2.], [0., 0., 0.]
    m.gkind, m.gpoly, m.gspd = [navmap.VERIFIED]*3, [4,4,5], [0.,1.,9.]
    m.stepdowns = [((.5,0.),(1.,0.)), ((1.,0.),(1.,0.))]
    m.nodes_near = lambda *args: [(0.,0), (1.,1)]
    m._fp_fx_row = lambda i: [[2,1,2], [2]][i]
    m.gadj = [[(2,1.),(1,1.),(2,1.)],[(2,1.)],[]]
    m.gekind = {(0,2):"fx", (0,1):"fx", (1,2):"fx"}
    m.fast_plan = False
    args = (0.,0.,1.5,[1,0],navmap.OWN_CROSS_TOL_YD)
    native = m._own_crossings(*args)
    assert isinstance(m._fp_own_crossings(*args),list)
    assert len(native) == 8 and m._fp_own_crossings(*args) == list(m._fp_iter_own_crossings(*args)) == native


def test_custom_crossing_source_is_preserved():
    data = [(180.,0,0,(0.,1.),False)]
    m = fixture([], [], data)
    m.fast_plan = True
    assert list(navdense.evidence_batches(m, 0., 0., 1.)) == [data]
    m._own_stall_blocked = lambda *args: True
    assert list(navdense.evidence_batches(m, 0., 0., 1.)) == []
