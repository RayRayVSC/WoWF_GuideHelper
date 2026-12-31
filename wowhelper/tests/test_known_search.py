"""Exact comparison with the normal A* loop, including the avoid edges and reach callback."""
import array
from pathlib import Path
import random
import sys
from types import SimpleNamespace as Obj

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navmap
import navroute_rows


@pytest.mark.parametrize("avoid", [False, True])
@pytest.mark.parametrize("limit", [3, 100])
@pytest.mark.parametrize("refuse", [False,True])
def test_same_search(avoid, limit, refuse, monkeypatch):
    monkeypatch.setattr(navmap, "REACH_TEST_AFTER", 6)
    rng = random.Random(77)
    for count in range(4,125,3):
        m = Obj(gx=[rng.random() for i in range(count)], gy=[rng.random() for i in range(count)],
                gcov=None, gpoly=None, avoid_nodes={0,3}, avoid_near={0,1,3,count-2},
                edge_in_avoid=lambda k,j: (k+j)%3 == 1)
        m.gadj = [[(rng.randrange(count),rng.choice((0.,-0.,1.,1.,rng.random()))) for _ in range(7)]
                  for i in range(count)]
        def run(fast):
            plan = Obj(nodes=1)
            g, came, goals = {0:0.,1:0.,2:0.}, {}, {count-1}
            calls = []
            def stop():
                calls.append((plan.nodes, list(g.items())))
                return refuse
            if fast:
                found = navroute_rows._known_search(m, m.gadj, plan, g, came, goals, avoid, limit, 1, stop, .3, .7)
            else:
                found = navmap.NavMap._fp_search(m,plan,g,came,goals,False,False,None,None,avoid,None,
                                                 limit,1,stop,.3,.7,None,None,None,None,None)
            return found, plan.nodes, list(g.items()), list(came.items()), calls
        assert run(False) == run(True)


def test_filter_keeps_original_order_duplicates_and_replacement():
    adj = Obj(_rows=[None,None], _ip=[0,5,5], _nb=array.array("i",[4,3,5,4,0]))
    class Kinds:
        _noff = 2
        _rows = [None,{}]
        def __len__(self):
            return 3
        def _row(self,i):
            return {3:"fx", 4:"fx", 5:"other"}
    m = Obj(gx=[1.,2.], gekind=Kinds())
    assert navroute_rows._forward(m,0,adj) == [4,3,4]
    assert navroute_rows._forward(m,1,adj) == []
    adj._rows[0] = [(3,0.),(5,0.)]
    m.gekind = Kinds()
    assert navroute_rows._forward(m,0,adj) == [3]
