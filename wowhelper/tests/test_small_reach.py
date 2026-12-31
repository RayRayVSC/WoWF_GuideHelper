"""Closed ground, directed reachability, portal and side-hop regressions."""
import math
import random

import navmap
import navsnap
import navsmallreach as sr
import numpy as np
import pytest


def view(rows, reverse=False):
    ptr=[0]
    edges=[]
    for row in rows:
        edges.extend(row)
        ptr.append(len(edges))
    args=(np.asarray(ptr,dtype=np.int64),np.asarray(edges,dtype=np.int32))
    if reverse:
        return navsnap.RevView(*args)
    return navsnap.AdjView(*args,np.ones(len(edges)))


def make(rows, coords=None, side=(), large=False):
    m=navmap.NavMap.__new__(navmap.NavMap)
    graph=rows+[[]]*(100000-len(rows)) if large else rows
    n=len(graph)
    m.gx=(coords or [50.*k for k in range(len(rows))])+[0.]*(n-len(rows))
    m.gy=[0.]*n
    m.gadj_all=m.gadj=view(graph)
    m._snap={"attached":True}
    m.gcov=[True]*n
    m.avoid_near=set()
    m.avoid_nodes=set()
    rev=[[] for _ in range(n)]
    for i,row in enumerate(graph):
        for j in row:rev[j].append(i)
    m._reach_cache=dict(key=m._reach_key(False,False),radj=view(rev,True),of={})
    m._lad_memo=(m.gx,{}, {}, m.gadj_all,{})
    def row(i):
        data=m._lad_memo[1]
        if i not in data:
            heads=set(graph[i])
            for a,b in side:
                if i==a:heads.add(b)
                if i==b:heads.add(a)
            data[i]=[(j,math.hypot(m.gx[i]-m.gx[j],m.gy[i]-m.gy[j])) for j in sorted(heads)]
        return data[i]
    m._lad_row=row
    return m


@pytest.mark.parametrize("side", [(), ((1,2),), ((2,1),), ((3,0),)])
def test_hops_or_portals_are_bidirectional_for_level_test_only(side):
    m=make([[1],[0],[3],[2]],side=side)
    assert sr._closed_ground(m,m.gadj_all,0,[2,3])==(set() if side else {2,3})
    assert sr._short_reverse(m._reach_cache["radj"],{3},{0})


def test_one_way_incoming_even_if_dest_has_no_return():
    m=make([[1],[2],[3],[2]])
    assert not sr._closed_ground(m,m.gadj_all,0,[2,3])
    assert not sr._short_reverse(m._reach_cache["radj"],{3},{0})
    assert sr._short_reverse(m._reach_cache["radj"],{0},{3})


@pytest.mark.parametrize("direct,replacement,extra,isolated",[
    (False,1,[0],True), (True,1,[0],True), (True,0,[1],False),
    (False,1,[0,2],False), (False,0,[3],False), (False,2,[3],True),
])
def test_shared_csr_overrides_and_incoming(direct,replacement,extra,isolated):
    rows=[[1],([0,2] if direct else [0]),[3],[2]]
    m=make(rows)
    rows[replacement]=extra
    graph=navsnap.SharedGroundView(np.cumsum([0]+list(map(len,rows))),m.gadj,[replacement],view([extra]))
    m.gadj_all=graph
    m._lad_memo=(m.gx,{}, {},graph,{})
    assert bool(sr._closed_ground(m,graph,0,[2]))==isolated
    m._build_gen=2
    assert not sr._closed_ground(m,graph,0,[2])


def test_budget_is_never_a_negative_result():
    m=make([[1],[0],[3],[2]])
    assert not sr._closed_ground(m,m.gadj_all,0,[2],cap=1)
    assert not sr._short_reverse(m._reach_cache["radj"],{3},{0},cap=1)


def test_existing_ambiguous_goal_and_multiple_origins():
    m=make([[1],[0],[3],[2]])
    assert not sr._short_reverse(m._reach_cache["radj"],{1,2},{0})
    assert not sr._short_reverse(m._reach_cache["radj"],{2},{0,3})
    assert not sr._short_reverse(m._reach_cache["radj"],{2},{0,2})


def test_mixed_batch_identical_distances_and_cache():
    m=make([[1],[0],[3],[2]],large=True)
    sr.install(m,navsnap.AdjView,navsnap.RevView)
    assert m._fp_graph_dist_to(0,[0,1,2,3],600.)=={0:0.,1:50.}
    assert not m._fp_reach_any({2},[0])
    assert m.goal_reach_set({2})==frozenset({2,3})
    assert m._fp_reach_any({2},[3])
    m.gcov[2]=False
    assert not m._fp_reach_any({2},[3],True)
    assert m.goal_reach_set({2},True)==frozenset({2})
    assert m._fp_reach_any({2},[3])
    assert m._fp_reach_any({2},[2],True)


@pytest.mark.parametrize("mutation",["new_table","new_generation","detached","old_memo"])
def test_expired_proofs(mutation):
    m=make([[1],[0],[3],[2]],large=True)
    sr.install(m,navsnap.AdjView,navsnap.RevView)
    if mutation=="old_memo":
        m._lad_memo=([],{}, {}, m.gadj_all,{})
        assert not sr._closed_ground(m,m.gadj_all,0,[2])
        return
    if mutation=="detached":m._snap={}
    if mutation=="new_table":m.gadj=view([[1],[0,2],[3],[2]]+[[]]*99996)
    if mutation=="new_generation":m._build_gen=9
    assert m._fp_reach_any({2},[0])==(mutation=="new_table")


@pytest.mark.parametrize("seed",range(24))
def test_directed_graph_property(seed):
    rng=random.Random(seed)
    graph=[[j for j in range(15) if rng.random()<.09] for _ in range(15)]
    m=make(graph)
    for start in range(15):
        reachable={start}
        todo=[start]
        while todo:
            for j in graph[todo.pop()]:
                if j not in reachable:
                    reachable.add(j)
                    todo.append(j)
        for target in range(15):
            assert sr._short_reverse(m._reach_cache["radj"],{target},{start})==(target not in reachable)
            assert sr._closed_ground(m,m.gadj_all,start,[target]).isdisjoint(reachable)
