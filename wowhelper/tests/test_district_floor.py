"""Check sparse floor evidence against the full reference, including closures."""
import random
import pytest
import navmap
from test_snapshot_stand_pieces import fixture


@pytest.mark.parametrize("n",[0,1,2,24,32,47,48])
@pytest.mark.parametrize("closed",[True,False])
def test_sparse_proof_in_dense_tracks(tmp_path,monkeypatch,n,closed):
    points = [(i*.1,0.) for i in range(80)]
    links = [(i,j) for i in range(80) for j in (i-1,i+1) if 0<=j<80]
    m = fixture(points,links,tmp_path)
    m.gkind = [navmap.SEED]*n+[navmap.VERIFIED]*(80-n)
    if closed:
        monkeypatch.setattr(m,"in_nostep",lambda *_:{"reason":"closed"})
    xy = m.to_pct(0.,.25)
    expected = type(m)._level_check(m,*xy,8.)
    assert expected["checked"] == n and expected["ambiguous"] == closed
    def fail(*a):
        pytest.fail("no exhaustive search needed for this proven case")
    monkeypatch.setattr(m,"graph_dist_from",fail)
    assert m._level_check(*xy,8.) == expected


@pytest.mark.parametrize("reason",["missing","reverse","portal","detour","no_source"])
def test_fallback_exact_groups(tmp_path,reason):
    points = [(0.,0.),(1.,0.),(1.,1.),(1.,2.)]
    edges = [(0,1),(1,0),(2,3),(3,2)]
    if reason=="detour":
        points.append((20.,0.))
        edges.extend([(1,4),(4,2)])
    if reason=="reverse":
        edges.append((2,1))
    if reason=="portal":
        edges = [(0,1),(1,0),(3,2)]
    m=fixture(points,edges,tmp_path)
    if reason=="portal":
        m.gportals=[dict(head=2,tail=3)]
    xy=m.to_pct(12.,0.) if reason=="no_source" else m.to_pct(0.,0.)
    expected=type(m)._level_check(m,*xy,8.)
    assert expected["ambiguous"] is (None if reason=="no_source" else True)
    assert m._level_check(*xy,8.) == expected


@pytest.mark.parametrize("seed",range(20))
def test_sparse_random_levels(tmp_path,seed):
    rng=random.Random(seed)
    points=[(rng.uniform(-7.,7.),rng.uniform(-7.,7.)) for _ in range(30)]
    edges=[(i,j) for i in range(30) for j in range(30) if i!=j and rng.random()<.08]
    m=fixture(points,edges,tmp_path)
    m.gkind=[rng.choice((navmap.SEED,navmap.VERIFIED)) for p in points]
    for x in (0.,3.,-3.):
        xy=m.to_pct(x,0.)
        assert m._level_check(*xy,8.) == type(m)._level_check(m,*xy,8.)
