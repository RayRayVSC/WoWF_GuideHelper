"""Exercise the real open-street batch with the two bends in the clipped street. No game I/O."""
import copy
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navbends
import navdrive


POINTS = [(58.542,51.0976), (58.8824,50.756), (60.1504,49.0928), (60.2428,48.9532),
          (60.2512,48.644), (59.8096,47.5776), (59.6908,47.2596), (59.6116,46.8648),
          (59.8288,46.3284), (60.5736,45.3816), (61.166,44.6668)]
SETTINGS = ["navset:turnrate:0.18", "navset:looknarrowsec:0.22", "navset:framems:-1"]
GOOD = dict(ok=True, min_clr_yd=1.2, z0=97., z1=97., max_step_up_yd=.04, total_rise_yd=.1)


def nothing(*args,**kwargs):
    return None


@pytest.fixture
def road():
    leg = [dict(x=x, y=y, mode="run", flags=["narrow","stop"] if i in (3,7) else ["narrow"],
                edges=["fx"], node=i) for i,(x,y) in enumerate(POINTS)]
    d = object.__new__(navdrive.Driver)
    d.ex = SimpleNamespace(prefix=list(SETTINGS))
    d.cfg = dict(rule1_run_all=True,exe="nav_r33sel2.exe")
    d.log = d.named_shape = nothing
    d.stats, d.leg_no = {},1
    d.m = SimpleNamespace(mapid=1453, to_yd=lambda x,y:(x*17.7,y*11.8), to_pct=lambda x,y:(x/17.7,y/11.8),
                          line_blocked=nothing, _against_stepdown=nothing, in_field=nothing, in_nostep=nothing,
                          known_stalls=[], own_covers_segment=lambda *args:True,
                          _seg_stats=lambda *args:dict(unk=0,seed=0,suspect=0,noexp=0))
    d.calls=[]
    def check(paths,min_clr_yd):
        d.calls.append(paths)
        assert min_clr_yd >= 1.15
        return [dict(GOOD) for path in paths]
    d._mesh3d_check_walkable_segs=check
    return d,leg


def apply(road,enabled=True):
    d,leg=road
    frozen=copy.deepcopy(leg)
    out=d._drv48_relax_open_street(leg,"offline",continuous=enabled)
    assert frozen == leg
    return out


def marks(out):
    return [q["node"] for q in out if q.get("running_bend")]


def test_compound_and_single_with_one_floor_query(road):
    d,leg=road
    d._hs_map=[2*k for k in range(len(leg))]
    out=apply(road)
    assert len(d.calls)==1 and [len(p) for p in d.calls[0][-4:]]==[4,6,3,4]
    assert marks(out)==[3,3,4,4,7,7]
    assert all(p["flags"]==["narrow"] and p["mode"]=="run" for p in out if p.get("running_bend"))
    assert all("stop" not in p["flags"] for p in out)
    assert [(p["x"],p["y"]) for p in out if p.get("running_bend")]==[
        (60.193,49.0284),(60.2457,48.8474),(60.2483,48.7498),(60.2139,48.554),
        (59.6279,46.946),(59.6409,46.7924)]
    assert [q["node"] for q in out if not q.get("running_bend")]==[0,1,2,5,6,8,9,10]
    assert d._hs_map==[2*p["node"] for p in out]
    assert d.hs_res({"idx":"5/13"})["idx"]=="8/20"
    assert d.hs_res({"idx":"13/13"})["idx"]=="20/20"


@pytest.mark.parametrize("case",["standard","map","off","avoid","indices","rate","revhold","duplicate","frame",
                                 "executor","limit","end","window"])
def test_scope(road,case):
    d,leg=road
    if case=="map":
        d.m.mapid=1455
    if case=="off":
        d.cfg["rule1_run_all"]=False
    if case=="avoid":
        d.named_shape=lambda:"named"
    if case=="indices":
        d._hs_map=[0,1]
    if case=="rate":
        d.ex.prefix[0]="navset:turnrate:0.3"
    if case=="executor":
        d.cfg["exe"]="offline-only"
    if case=="limit":
        d.cfg["open_street_stop_max_deg"]=40.
    if case=="end":
        d.cfg["open_street_end_guard_yd"]=120.
    if case=="window":
        d.cfg["open_street_window_same_deg"]=42.
    if case=="revhold":
        d.ex.prefix.append("navset:revholdms:0")
    if case=="duplicate":
        d.ex.prefix.append("navset:turnrate:0.19")
    if case=="frame":
        d.ex.prefix.pop()
    out=apply(road,case!="standard")
    assert not marks(out)
    assert [q["node"] for q in out if "stop" in q["flags"]]==[3,7]
    assert len(d.calls)==(0 if case=="end" else 1)


@pytest.mark.parametrize("failure",["block","stall","step","field","nostep","track","unk","seed","suspect","noexp"])
def test_live_evidence_keeps_turn_stops(road,failure):
    d,leg=road
    m=d.m
    if failure=="block":
        m.line_blocked=lambda *a,**kw:"new water or closure"
    elif failure=="stall":
        m.known_stalls=[(*m.to_yd(*POINTS[k]),0.) for k in (3,7)]
    elif failure=="step":
        m._against_stepdown=lambda *a:(1.,2.)
    elif failure=="field":
        m.in_field=lambda *a:1
    elif failure=="nostep":
        m.in_nostep=lambda *a:1
    elif failure=="track":
        m.own_covers_segment=lambda *a:False
    else:
        old=m._seg_stats
        m._seg_stats=lambda *a:dict(old(*a),**{failure:1})
    out=apply(road)
    assert not marks(out)
    assert all("stop" in out[k]["flags"] for k in (3,7))


@pytest.mark.parametrize("change",[dict(ok=False),dict(min_clr_yd=1.1),dict(total_rise_yd=.46),
    dict(max_step_up_yd=.36),dict(z0=96.),dict(z0=96.8,z1=96.8),dict(min_clr_yd=None),
    dict(z1=float("nan")),dict(max_step_up_yd=float("inf")),dict(z0=97.04,z1=96.96,total_rise_yd=.42)])
@pytest.mark.parametrize("which",[-4,-3])
def test_floor_refusal_is_local(road,change,which):
    d,leg=road
    original=d._mesh3d_check_walkable_segs
    def altered(*args,**kw):
        answer=original(*args,**kw)
        answer[which].update(change)
        return answer
    d._mesh3d_check_walkable_segs=altered
    out=apply(road)
    assert marks(out)==[7,7] and "stop" in out[3]["flags"]
    assert d._hs_map==[p["node"] for p in out]


@pytest.mark.parametrize("key,val",[("flags",["jump"]),("flags",["narrow","slow"]),("mode","walk"),
    ("edges",["tp"]),("portal",0),("zone",True),("water_step",True),("conn_pt",True),("tol",.2),
    ("fwd_seed",True),("edges",["rx"]),("edges",None)])
def test_special_segment_preserved(road,key,val):
    d,leg=road
    leg[4][key]=val
    assert 3 not in marks(apply(road))


def test_immediate_turn_near_target_is_untouched(road):
    d,leg=road
    leg[9].update(x=60.1,y=46.)
    leg[10].update(x=60.2,y=45.9)
    assert 7 not in marks(apply(road))


def test_steering_is_for_one_dispatch_only(road,tmp_path,monkeypatch):
    d,leg=road
    out=apply(road)
    cfg=dict(exe="offline-only",outdir=str(tmp_path),prefix_steps=list(SETTINGS),route_ref="abs")
    ex=navdrive.LiveExecutor(cfg,nothing,dry_run=True,mapid=1453)
    calls=[]
    def collect(steps,timeout):
        calls.append(ex.step_list(steps))
    monkeypatch.setattr(ex,"_run",collect)
    ex.walk_before_once=["navset:stalljump:0"]
    path=tmp_path/"private.txt"
    path.write_text("# dummy")
    for route in (out,leg):
        navbends.steer_once(ex,route)
        ex.walk(str(path),fall_ms=1100)
        assert ex.walk_before_once is None
    assert calls[0][:-1]==SETTINGS+["navset:fallms:1100","navset:stalljump:0","navset:revholddeg:14"]
    assert calls[1][:-1]==SETTINGS+["navset:fallms:1100"]
    assert ex.prefix==SETTINGS
