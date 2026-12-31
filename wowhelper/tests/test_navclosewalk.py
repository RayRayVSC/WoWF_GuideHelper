from types import SimpleNamespace
import random
import pytest
from navclosewalk import Reach
import navfloor
from test_navfloor import order, ALTS


def travel(graph):
    visited={0}
    queue=[0]
    while queue:
        for n,w in graph[queue.pop()]:
            if n not in visited:
                queue.append(n)
                visited.add(n)
    return visited


@pytest.mark.parametrize("seed",range(20))
def test_directed_graph_results_equal(seed):
    rng=random.Random(seed)
    n=119
    graph=[[(rng.randrange(n),rng.random()) for _ in range(rng.randrange(7))] for _ in range(n)]
    graph[0].append((1,1.))
    model=SimpleNamespace(gadj=graph,gx=[rng.random() for _ in graph],gy=[rng.random() for _ in graph],
                          reachable_nodes=lambda p: travel(graph))
    ordered=list(range(n))
    rng.shuffle(ordered)
    actual=travel(graph)
    for cap in [1,8,300]:
        seen=Reach(model,(1.,2.),0,lambda:None,budget=cap)
        assert [i in seen for i in ordered]==[i in actual for i in ordered]


def test_no_false_positive_for_reversed_edge():
    log=[]
    graph=[[(1,1.)],[(3,1.)],[(1,1.)],[]]
    def fallback(start):
        log.append(start)
        return travel(graph)
    model=SimpleNamespace(gadj=graph,gx=[0,1,2,3],gy=[0]*4,reachable_nodes=fallback)
    seen=Reach(model,(0.,2.),0,lambda:None)
    assert 3 in seen and not log
    assert 2 not in seen and 1 in seen and log==[(0.,2.)]


def test_new_graph_uses_full_result():
    graph=[[(1,1.)],[]]
    model=SimpleNamespace(gadj=graph,gx=[0,1],gy=[0,0],reachable_nodes=lambda p: travel(model.gadj))
    seen=Reach(model,(0.,2.),0,lambda:None)
    assert 1 in seen
    model.gadj=[[],[]]
    assert 1 not in seen


def test_stop_propagates():
    model=SimpleNamespace(gadj=[[],[]],gx=[0,1],gy=[0,0])
    def stop():
        raise RuntimeError("cancel")
    with pytest.raises(RuntimeError,match="cancel"):
        1 in Reach(model,(0.,2.),0,stop,budget=32)


def test_take_or_discard_grid(order):
    navfloor.prepare_grid()
    first=navfloor._spare
    try:
        order._first_floor=navfloor.start(order,ALTS)
        assert order._first_floor is first and navfloor._spare is None
        assert first.check_stop==order.check_stop and first.log==order.log
        navfloor.prepare_grid()
        assert len(order.procs)==2
    finally:
        navfloor.discard()
    assert navfloor._spare is None and order.procs[1].poll() is not None

def test_reach_all_close_candidates_before_fallback():
    # 1,443 expansions on the 537,217-node snapshot. A short cap used
    # to discard the proven results of the first two stands.
    def fallback(*a):
        raise AssertionError("unexpected full search")
    graph=[[(i+1,1.)] for i in range(1600)]+[[]]
    m=SimpleNamespace(gadj=graph,gx=list(range(len(graph))),gy=[0]*len(graph),reachable_nodes=fallback)
    near=Reach(m,(0.,0.),0,lambda:None)
    for point in (61,988,1263,1443):
        assert point in near


@pytest.mark.parametrize("npc", ["1321","2879","2327","211033","270581"])
@pytest.mark.parametrize("scope", ["visit","batch","foreign","other_map","hold","unattached"])
def test_menu_reach_same_directed_edges(npc, scope, monkeypatch):
    import navclosewalk
    import navsnap
    graph = [[(1,1.)],[(3,1.)],[(1,1.)],[]]
    monkeypatch.setattr(navsnap,"AdjView",list)
    m = SimpleNamespace(gadj=graph, gx=[0,1,2,3], gy=[0]*4,
                        _snap={"attached": scope!="unattached"},
                        build_held=lambda: scope=="hold", mapid=1455 if scope=="other_map" else 1453,
                        ensure=lambda:None, to_yd=lambda x,y:(x,y),
                        nodes_near=lambda x,y,r:[(0.,0),(0.,2)],
                        reachable_nodes=lambda p: travel(graph))
    driver = SimpleNamespace(pos=(5.,6.,90.),m=m,menu_handoff=scope!="batch",check_stop=lambda:None,
                             ex=SimpleNamespace(keep_npc="5" if scope=="foreign" else npc))
    result = navclosewalk.membership(driver,npc)
    assert isinstance(result,Reach) == (scope=="visit")
    assert 3 in result and 2 not in result and 0 in result
