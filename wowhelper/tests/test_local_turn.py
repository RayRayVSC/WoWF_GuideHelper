"""Offline regressions for an opening S turn on recorded Stormwind streets."""
import copy
import math
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import navbends
import navdrive
import navlocalturn

XY = [(69.7204,82.5160),(69.5972,82.5680),(69.5312,82.6528),(69.5008,82.7424),
      (69.5404,82.9692),(69.4920,83.0300),(69.2840,83.0304),(68.4799,83.3967),
      (68.3791,83.5840),(68.2520,83.7244),(68.0295,83.7672),(67.4557,83.8571)]
GOOD = dict(ok=True,min_clr_yd=1.2,z0=96.36,z1=96.36,max_step_up_yd=.0,total_rise_yd=.0)


def none(*args,**kw):
    return None


@pytest.fixture
def road(monkeypatch):
    driver = object.__new__(navdrive.Driver)
    driver.leg_no = 1
    driver.log = driver.named_shape = none
    driver.cfg = dict(exe="nav_r33sel2.exe",rule1_run_all=True,hopsmooth=True)
    driver.stats = {"hopsmooth_legs":1}
    driver.ex = SimpleNamespace(prefix=["navset:turnrate:0.18","navset:looknarrowsec:0.22","navset:framems:-1"])
    driver.m = SimpleNamespace(mapid=1453,built=True,to_yd=lambda x,y:(17.7*x,11.8*y),
                               to_pct=lambda x,y:(x/17.7,y/11.8),stepdowns=[],known_stalls=[],
                               cls={(0,0):"CLEAR"},line_blocked=none,_against_stepdown=none,in_field=none,
                               in_nostep=none,in_levels=none,route_in_avoid=none,
                               own_covers_segment=lambda *a:True,
                               _seg_stats=lambda *a:dict(unk=0,seed=0,suspect=0,noexp=0))
    driver.calls = []
    driver.bad = {}
    def batch(paths,min_clr_yd):
        driver.calls.append(paths)
        return [dict(GOOD,**driver.bad) if len(path)==6 else dict(GOOD) for path in paths]
    driver._mesh3d_check_walkable_segs = batch
    monkeypatch.setattr(navlocalturn,"_tracks",lambda *a:True)
    leg = [dict(x=x,y=y,mode="run",edges=["fx"],node=i,flags=["narrow","stop"] if i in (3,4,5) else ["narrow"])
           for i,(x,y) in enumerate(XY)]
    leg[0].update(flags=[],edges=[])
    leg[1].update(edges=["fx","j"])
    return driver,leg


def evaluate(road,enabled=True):
    d,leg = road
    frozen = copy.deepcopy(leg)
    out = d._drv48_relax_open_street(leg,"go offline",local_go=enabled)
    assert frozen == leg
    return out


def test_same_batch_index_and_stop(road):
    d,leg = road
    d._hs_map = list(range(0,2*len(leg),2))
    out = evaluate(road)
    assert len(d.calls)==1 and [len(p) for p in d.calls[0][-2:]] == [6,6]
    assert [q["node"] for q in out]==list(range(len(leg)))
    assert d._hs_map == list(range(0,2*len(leg),2))
    assert [q["flags"] for q in out[1:6]] == [[],[],["narrow"],["narrow","stop"],[]]
    assert [i for i,q in enumerate(out) if q.get("running_bend")] == [3]
    for i,q in enumerate(out):
        delta = math.dist(d.m.to_yd(q["x"],q["y"]),d.m.to_yd(*XY[i]))
        assert (0 < delta <= .5) if 2 <= i <= 5 else (delta == 0)
    navbends.steer_once(d.ex,out)
    assert d.ex.walk_before_once == ["navset:revholddeg:14"]


@pytest.mark.parametrize("field,value",[("ok",False),("min_clr_yd",1.14),("z0",float("nan")),
                                       ("z1",96.9),("total_rise_yd",.46),("max_step_up_yd",.36)])
def test_weak_floor_never_removes_stop(road,field,value):
    d,_ = road
    d.bad[field] = value
    assert evaluate(road) == evaluate(road,False)


@pytest.mark.parametrize("reason",["steps","stalls","known","tracks","levels","avoid","water","wall",
                                  "portal","slow_jump","target","override","mapping","limit","cumulative",
                                  "no_cells","hopsmooth","index","custom","seed","missing","unavailable"])
def test_preserve_original_checks(road,monkeypatch,reason):
    d,leg = road
    m = d.m
    a,b = [m.to_yd(*p) for p in XY[3:5]]
    if reason=="steps":
        m.stepdowns=[(a,b,"with movement")]
    elif reason=="stalls":
        m.known_stalls=[(*b,0)]
    elif reason=="known":
        m.own_covers_segment=lambda *p:False
    elif reason=="tracks":
        monkeypatch.setattr(navlocalturn,"_tracks",lambda *args:False)
    elif reason=="levels":
        m.in_levels=lambda *p:"floor"
    elif reason=="avoid":
        m.route_in_avoid=lambda points:(0,0)
    elif reason=="water":
        d._seg_water_hazard_clear=lambda *p:False
    elif reason=="wall":
        m.line_blocked=lambda *a,**k:True
    elif reason in ("portal","slow_jump"):
        leg[4][reason]=True
    elif reason=="target":
        d.named_shape=lambda:True
    elif reason=="override":
        d.ex.prefix.append("navset:revholddeg:8")
    elif reason=="mapping":
        d._hs_map=[0,1]
    elif reason=="limit":
        d.cfg["open_street_stop_max_deg"]=42
    elif reason=="cumulative":
        d.cfg["open_street_window_same_deg"]=60
    elif reason=="no_cells":
        m.cls={}
    elif reason=="hopsmooth":
        d.cfg["hopsmooth"]=False
    elif reason=="index":
        leg[3]["tol"]=.15
    elif reason=="custom":
        d.ex.prefix.append("navset:steermsknarrow:0.9")
    elif reason=="seed":
        leg[5]["fwd_seed"]=True
    elif reason=="missing":
        m.stepdowns=None
    elif reason=="unavailable":
        def fail(*args):
            raise OSError("no track cache")
        monkeypatch.setattr(navlocalturn,"_tracks",fail)
    assert evaluate(road)==evaluate(road,False)
    assert all(len(path)!=6 for batch in d.calls for path in batch)


def test_default_command_keeps_ordinary_bends(road):
    d,_ = road
    out = evaluate(road,False)
    navbends.steer_once(d.ex,out)
    assert not getattr(d.ex,"walk_before_once",None)
    assert [q["node"] for q in out if "stop" in q["flags"]] == [3,4]
