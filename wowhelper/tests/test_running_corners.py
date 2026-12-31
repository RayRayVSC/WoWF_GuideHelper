"""Replay short changes of heading without steering a live character."""
import copy
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import navdrive

SECTIONS = [
    ([(25.8036,53.44),(26.7944,52.6664),(27.0724,52.4512),(27.184,52.3244),
      (27.6128,52.0452),(28.5896,51.29),(30.0516,50.1744)], [(27.1052,52.4139),(27.2747,52.2653)]),
    ([(37.1048,50.6148),(38.512,49.5732),(39.1796,48.9544),(39.7212,48.0668),
      (39.9276,47.934),(40.0712,47.458),(40.1656,46.8468),(40.3872,45.938)],
     [(39.6354,48.2075),(39.8121,48.0083)]),
    ([(57.7964,54.0568),(58.2612,53.1808),(58.2484,52.8708),(58.0448,52.132),
      (58.0944,51.7404),(58.2168,51.49),(58.542,51.0976),(58.8824,50.756),(60.1504,49.0928)],
     [(58.0988,52.3278),(58.0649,52.1289),(58.0712,51.9239)]),
]


def make(section=0):
    nothing=lambda *a,**kw:None
    d=object.__new__(navdrive.Driver)
    d.log=d.named_shape=nothing
    d.stats,d.leg_no={},1
    d.cfg=dict(rule1_run_all=True,exe="nav_r33sel2.exe")
    d.ex=SimpleNamespace(prefix=["navset:turnrate:0.18","navset:framems:-1","navset:looknarrowsec:0.22"])
    d.m=SimpleNamespace(mapid=1453,to_yd=lambda x,y:(17.7*x,11.8*y),to_pct=lambda x,y:(x/17.7,y/11.8),
        _against_stepdown=nothing,in_field=nothing,in_nostep=nothing,line_blocked=nothing,stepdowns=[],
        known_stalls=[],own_covers_segment=lambda *a:True,_seg_stats=lambda *a:dict(unk=0,seed=0,suspect=0,noexp=0))
    leg=[dict(node=i,mode="run",flags=["narrow"],x=x,y=y,edges=["fx"])
         for i,(x,y) in enumerate(SECTIONS[section][0])]
    if section==1:
        leg[4]["flags"].append("stop")
    d._hs_map=[k*2 for k in range(len(leg))]
    d.calls=[]
    def ground(paths,**kw):
        assert kw["min_clr_yd"]>=1.15
        d.calls.append(paths)
        return [dict(ok=True,min_clr_yd=1.2,z0=22.,z1=22.1,max_step_up_yd=.15,total_rise_yd=.2) for _ in paths]
    d._mesh3d_check_walkable_segs=ground
    return d,leg


def run(d,leg,continuous=True):
    frozen=copy.deepcopy(leg)
    out=d._drv48_relax_open_street(leg,"private",continuous)
    assert frozen==leg
    assert d._hs_map==[p["node"]*2 for p in out]
    return [p for p in out if p.get("running_bend")]


@pytest.mark.parametrize("section",[0,1,2])
def test_same_turns_single_batch_and_recovery_indices(section):
    d,leg=make(section)
    changed=run(d,leg)
    assert [(p["x"],p["y"]) for p in changed]==SECTIONS[section][1]
    assert all(p["node"]==3 and p["mode"]=="run" and p["flags"]==["narrow"] for p in changed)
    assert len(d.calls)==1
    assert d.calls[0][-2][1]==SECTIONS[section][0][3]
    assert d.calls[0][-1][1:-1]==SECTIONS[section][1]


@pytest.mark.parametrize("section",[0,1,2])
@pytest.mark.parametrize("side",[-1,-2])
@pytest.mark.parametrize("bad",[{"ok":False},{"min_clr_yd":1.14},{"z0":None},{"total_rise_yd":.46},
                            {"max_step_up_yd":.36},{"z1":22.2}])
def test_neither_trace_can_fail(section,side,bad):
    d,leg=make(section)
    old=d._mesh3d_check_walkable_segs
    def change(*args,**kw):
        values=old(*args,**kw)
        values[side].update(bad)
        return values
    d._mesh3d_check_walkable_segs=change
    assert not run(d,leg)


@pytest.mark.parametrize("section",[0,1,2])
@pytest.mark.parametrize("fault",["fall","rise","no_history","not_visit","map","near_end","near_start",
    "changed_profile","water","block","stall","no_own","unknown","seed","jump","forced_seed","explore",
    "multi","approach","no_step","retained_stop","near_stop","short_reply","window"])
def test_protected_route_unchanged(section,fault):
    d,leg=make(section)
    m=d.m
    x,y=m.to_yd(leg[3]["x"],leg[3]["y"])
    if fault in ("fall","rise"):
        ends=[(x-6.,y),(x+6.,y)]
        if fault=="rise":
            ends.reverse()
        m.stepdowns=[(*ends,0.,None,"step")]
    if fault=="no_history":
        del m.stepdowns
    if fault=="map":
        m.mapid=1455
    if fault=="near_end":
        d.cfg["open_street_end_guard_yd"]=500
    if fault=="near_start":
        for q in leg[:2]:
            q.update(x=leg[2]["x"],y=leg[2]["y"])
    if fault=="changed_profile":
        d.ex.prefix.append("navset:revholdms:600")
    if fault=="water":
        d._seg_water_hazard_clear=lambda *a: False
    if fault=="block":
        m.line_blocked=lambda *a,**kw:"closed"
    if fault=="stall":
        m.known_stalls=[(x,y,0.)]
    if fault=="no_own":
        m.own_covers_segment=lambda *a:False
    if fault in ("unknown","seed"):
        m._seg_stats=lambda *a:dict(unk=.1 if fault=="unknown" else 0.,seed=.1 if fault=="seed" else 0.,
                                    suspect=0,noexp=0)
    if fault in ("jump","explore"):
        leg[3]["flags"].append(fault)
    if fault=="forced_seed":
        leg[3]["fwd_seed"]=True
    if fault=="multi":
        leg[3]["zone"]=True
    if fault=="approach":
        leg[3]["why"]="npc"
    if fault=="no_step":
        m.in_nostep=lambda *a:1
    if fault=="retained_stop":
        leg[3]["flags"].append("stop")
    if fault=="near_stop":
        leg[2]["flags"].append("stop")
    if fault=="short_reply":
        d._mesh3d_check_walkable_segs=lambda *a,**kw:[]
    if fault=="window":
        d.cfg["open_street_window_same_deg"]=20
    assert not run(d,leg,fault!="not_visit")


def test_adjacent_stop_kept_by_normal_floor_gate_cannot_be_rounded():
    d,leg=make(1)
    old=d._mesh3d_check_walkable_segs
    def alter(*a,**kw):
        values=old(*a,**kw)
        values[3]["ok"]=False
        return values
    d._mesh3d_check_walkable_segs=alter
    assert not run(d,leg)


@pytest.mark.parametrize("section",[0,1,2])
def test_bend_at_the_old_distance_cut_preserved(section):
    d,leg=make(section)
    # Move only the first point; the change of heading at the bend is identical.
    import math
    x,y=SECTIONS[section][0][1]
    remaining=sum(math.dist(d.m.to_yd(*a),d.m.to_yd(*b)) for a,b in
                  zip(SECTIONS[section][0][1:3],SECTIONS[section][0][2:4]))
    leg[0].update(x=x-(800.-remaining)/17.7,y=y)
    assert not run(d,leg)
