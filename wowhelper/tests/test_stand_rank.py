"""Stand order must match the 600 yd distance sort, even with asymmetric rows."""
import math
import random
import pytest

from test_small_reach import make
import navstandrank as rank


def line(rows,coords):
    m=make(rows,coords=coords)
    m.to_yd=lambda x,y:(x,y)
    m.nodes_near=lambda x,y,r:[(abs(x-z),i) for i,z in enumerate(m.gx) if abs(x-z)<=r]
    return m


def test_shared_entrance_dominates_and_leaves_distance_api_intact():
    m=line([[1],[0,2],[1,3],[2]], [0.,103.,105.,108.])
    view=rank.StandView(m,(0.,0.))
    assert view.graph_dist_to(0,[3,2],600.)=={} and view.proved
    assert m.graph_dist_to(0,[2,3],600.)=={2:105.,3:108.}
    assert view.graph_dist_to(0,[2,3],106.)=={2:105.}
    view.stand_search_info={"proved":1}
    assert m.stand_search_info["proved"]==1
    assert view.__dict__ is vars(m)


@pytest.mark.parametrize("rows",[
    [[1,3],[0,2],[1,3],[2,0]],
    [[1,3],[0,2],[1,3],[2]],
    [[1],[0,3],[3],[2,1]],
    [[1],[0,2],[1],[]],
])
def test_another_entry_or_unknown_proof(rows):
    m=line(rows,[0.,103.,105.,108.])
    if not rows[3]:
        m.gportals=[dict(tail=3,head=0)]
    view=rank.StandView(m,(0.,0.))
    assert view.graph_dist_to(0,[2,3],600.)==m.graph_dist_to(0,[2,3],600.)
    assert not view.proved


def test_nearby_and_tied_positions_still_use_ground():
    m=line([[1],[0,2],[1,3],[2]], [0.,103.,105.,108.])
    assert not rank.ordered(m,(100.,0.),0,[2,3])
    assert not rank.ordered(m,(106.5,100.),0,[3,2])
    assert not rank.dominates(m,m.gadj_all,1,2,3,{1,2,3})


@pytest.mark.parametrize("seed",range(50))
def test_entry_order_property(seed):
    rng=random.Random(seed)
    proved=0
    for i in range(24):
        n=10
        x=rng.choice((30.,105.,589.,598.,610.))
        coords=[0.,x]+[x+rng.uniform(0.,9.) for k in range(8)]
        rows=[[i+1] if i<n-1 else [] for i in range(n)]
        for j in range(1,n):
            rows[j].append(j-1)
            for k in range(n):
                if rng.random()<.10:rows[j].append(k)
        if i%4==0:rows[0].append(9)
        m=line(rows,coords)
        goals=rng.sample(range(2,n),2)
        view=rank.StandView(m,(0.,0.))
        actual=view.graph_dist_to(0,goals,600.)
        ref=m.graph_dist_to(0,goals,600.)
        def order(d):
            return sorted(goals,key=lambda i:(0,d[i]) if i in d else (1,abs(coords[i])))
        proved+=view.proved
        assert order(actual)==order(ref)
    assert proved>0
