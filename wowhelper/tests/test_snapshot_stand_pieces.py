"""Stand grouping must have a path within the original level-distance cutoff."""
from array import array
import math
import random

import navmap
import navsnap
from navsnap_delta import ChangedRows


def fixture(points, links, tmp_path):
    m = navmap.NavMap(1453, mapdir=str(tmp_path))
    m.gx, m.gy = map(list, zip(*points))
    m.gpoly = list(range(len(points)))
    m.gzone = [False] * len(points)
    m.gportals = []
    m.ghash = {}
    for i, (x, y) in enumerate(points):
        m.ghash.setdefault((math.floor(x), math.floor(y)), []).append(i)
    m.gkind = [navmap.SEED] * len(points)
    m.cls = {}
    rows = [[] for _ in points]
    for i, j in links:
        rows[i].append(j)
    off, dst = array('q', [0]), array('i')
    for row in rows:
        dst.extend(row)
        off.append(len(dst))
    m.gadj = m.gadj_all = navsnap.AdjView(memoryview(off), memoryview(dst), memoryview(array('d', [1.] * len(dst))))
    navsnap.enable(m, lambda text: None, str(tmp_path))
    return m


def chain(tmp_path, gap=False):
    points = [(i / 8., 0.) for i in range(65)]
    links = [(i,j) for i in range(len(points)) for j in (i-1,i+1)
             if 0 <= j < len(points) and (not gap or {i,j} != {31,32})]
    return fixture(points, links, tmp_path)


def test_connected_candidates_skip_expensive_level_rows(tmp_path, monkeypatch):
    m = chain(tmp_path)
    nodes = list(range(65)) + [2]
    assert type(m).level_pieces(m, nodes) == [nodes]
    def unexpected(*args):
        raise AssertionError('known paths already prove every distance bound')
    monkeypatch.setattr(m, 'graph_dist_from', unexpected)
    assert m.level_pieces(iter(nodes)) == [nodes]


def test_floor_evidence_includes_nostep_and_source_offset(tmp_path, monkeypatch):
    m = chain(tmp_path)
    pos = m.to_pct(0., .5)
    monkeypatch.setattr(m, 'in_nostep', lambda x,y: {'reason': 'closed cellar'})
    ref = type(m)._level_check(m, *pos, 10)
    assert ref['checked'] == 65 and ref['src_yd'] == .5 and ref['ambiguous'] and ref['nostep'] == 'closed cellar'
    monkeypatch.setattr(m, 'graph_dist_from', lambda *args: 1/0)
    assert m._level_check(*pos, 10) == ref


def test_missing_bridge_preserves_multifloor_evidence(tmp_path):
    m = chain(tmp_path, gap=True)
    nodes = list(range(65))
    pos = m.to_pct(0.,0.)
    assert len(m.level_pieces(nodes)) == 2
    expected = type(m)._level_check(m, *pos, 10)
    assert expected['ambiguous'] and expected['far_groups']
    assert m._level_check(*pos, 10) == expected
    assert m.level_pieces(nodes) == type(m).level_pieces(m, nodes)
    assert m._level_check(*m.to_pct(50.,50.), 10) == type(m)._level_check(m, *m.to_pct(50.,50.), 10)


def test_changed_rows_never_reuse_a_removed_connection(tmp_path):
    m = chain(tmp_path)
    nodes = list(range(65))
    pos = m.to_pct(0.,0.)
    assert not m._level_check(*pos, 10)['ambiguous']
    assert 'local_ground' in m._snap
    rows = ChangedRows(m.gadj_all)
    m.gadj = m.gadj_all = rows
    assert m.level_pieces(nodes) == [nodes]
    rows[31], rows[32] = [(30,1.)], [(33,1.)]
    m.__dict__.pop('_lad_memo', None)
    expected = type(m)._level_check(m, *pos, 10)
    assert expected['ambiguous']
    assert m._level_check(*pos, 10) == expected
    assert m.level_pieces(nodes) == type(m).level_pieces(m,nodes)
    rows[31].append((32,1.))
    m.__dict__.pop('_lad_memo', None)
    assert m.level_pieces(nodes) == [nodes]
    assert not m._level_check(*pos, 10)['ambiguous']


def test_fallback_without_scipy(tmp_path, monkeypatch):
    import sys
    m = chain(tmp_path)
    monkeypatch.setitem(sys.modules, 'scipy.sparse.csgraph', None)
    nodes = list(range(65))
    assert m.level_pieces(nodes) == type(m).level_pieces(m,nodes)
    assert 'local_ground' not in m._snap


def test_missing_detour_portal_and_distance_limit(tmp_path):
    m = fixture([(0.,0.), (30.,0.), (0.,1.), (52.,0.), (0.,1.)], [(0,1),(1,2),(0,3)], tmp_path)
    m.gportals = [{'tail':0, 'head':3}]
    for nodes in ([0,2,1,3,4], [3,0], [4,2], [0], [], [2,2,0]):
        assert m.level_pieces(iter(nodes)) == type(m).level_pieces(m, nodes)


def test_sparse_graphs_preserve_all_representatives_and_order(tmp_path):
    rng = random.Random(271)
    for _ in range(7):
        points = [(rng.uniform(-12,12), rng.uniform(-12,12)) for i in range(67)]
        links = [(i,j) for i in range(67) for j in range(67) if i != j and rng.random() < .045]
        m = fixture(points, links, tmp_path)
        for _ in range(4):
            wanted = rng.sample(range(len(points)), k=64)
            assert m.level_pieces(wanted) == type(m).level_pieces(m, wanted)
