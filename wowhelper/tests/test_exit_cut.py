"""No game transport. Exercise normal cuts, a private walk, and late invalidation."""
import copy
import threading
from pathlib import Path
import sys

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_navthrough import street, Collected
import navdrive
import navmap
import navexitcut
import navleg_read
import navsnap


@pytest.fixture
def departure(street,monkeypatch,request):
    d,p=street
    m=d.m
    navmap.write_tsv(m.path("nogo.tsv"),["kind","coords","reason"],[["levels","8 50 20","first floor"]])
    m.built=False
    m.log_walked("exec:road",[(1000+i*.1,8+i/20,50.,"0x20007") for i in range(1201)])
    m.log_stepdown(47.,50.,47.06,50.,178.,0.,"exec:prior","step",178.)
    compact=getattr(request,"param","normal")=="compact"
    if compact:
        monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT","1")
        monkeypatch.setattr(navsnap,"rivals",lambda *a,**kw:[])
        monkeypatch.setattr(navsnap,"_free_gb",lambda:40.)
        monkeypatch.setattr(navleg_read,"START_DELAY",0.)
        def new():
            fresh=navmap.NavMap(1453,mapdir=str(m.dir),scale=(20.,10.))
            fresh.build_cache_autosave=False
            driver=navdrive.Driver(fresh,d.ex,lambda t:None,d.cfg,fresh.dir)
            driver.pos=d.pos
            driver.menu_handoff=driver._in_visit=True
            driver._cur_target=d._cur_target
            return driver,fresh
        _,source=new()
        keys,attrs=set(vars(source)),navsnap.pre_attrs(source)
        source.build()
        source.save_build_cache()
        navsnap.write_snapshot(source,keys,attrs,navsnap.cache_stat(source),say=lambda t:None)
        d,m=new()
        navsnap.enable(m,lambda t:None,m.dir)
    m.ensure()
    if compact:
        assert navsnap.attached(m)
    for q in p.points:
        q["zone"]=q["x"]<=10
    p.length=1200.
    try:
        yield d,p
    finally:
        if compact:
            navsnap.after_order(m,dry_run=True,checkpoint_full=False)
            if m._snap.get("heavy"):
                navsnap._release_unused_claim(m)
            assert not any(t.name=="nav-leg-read" for t in threading.enumerate())


def select(d,p):
    leg,full=navmap.cut_leg(d.m,p.points,8.,150.,800.)
    assert not full
    return navexitcut.prefix(d,p,leg,800.,d.new_budget())


def test_split_never_rewrites_or_skips_points(departure):
    d,p=departure
    frozen=copy.deepcopy(p.points)
    leg,length=select(d,p)
    assert 400<=length<=480
    rest=navmap.rest_after_leg(d.m,p.points,leg)
    assert leg+rest[1:]==frozen==p.points
    assert navmap.cut_leg(d.m,rest,8.,150.,800.)[1]
    assert all(a is not b for a,b in zip(leg,p.points))


@pytest.mark.parametrize("case",[
    "not_menu","not_visit","foreign","old_input","other_cut","short","no_step","no_zone",
    "portal","extra_floor","cross_floor","unknown","edge","explore","budget","avoid",
    "uncertain","downhill","water","narrow","stop","jump","recheck","control","walk",
    "seed","sharp","obstacle","wrong_env","third_leg","ghost","partial","nan"])
def test_reject_unproven(departure,case,monkeypatch):
    d,p=departure
    m=d.m
    leg,_=navmap.cut_leg(m,p.points,8.,150.,800.)
    limit=800.
    budget=d.new_budget()
    if case=="not_menu": d.menu_handoff=False
    if case=="not_visit": d._in_visit=False
    if case=="foreign": m.mapid=1455
    if case=="old_input": m.log_water([(45.,50.,2.)],"swim","new")
    if case=="other_cut": limit=725.
    if case=="short": p.length=780.
    if case=="no_step": m.stepdowns=[]
    if case=="no_zone":
        for q in leg: q["zone"]=False
    if case=="portal": p.points[-2]["portal"]={}
    if case=="extra_floor": p.points[-1]["zone"]=True
    if case=="cross_floor":
        navmap.append_tsv(m.path("nogo.tsv"),["kind","coords","reason"],[["levels","45.5 50 3","second floor"]])
        m._inputs_sig_built=m._input_sig()
    if case=="unknown": p.points[-1]["seg"]["unk"]=.1
    if case=="edge": p.points[-2]["flags"]=["noedge"]
    if case=="explore": p.explore=True
    if case=="budget": budget["legs"]=1
    if case=="avoid": p.points[-2]["seg"]["suspect"]=1
    if case=="uncertain": p.against_unproven=1
    if case=="downhill":
        m.stepdowns=list(m.stepdowns)+[((550.,500.),(660.,500.),0.,[],"step")]
    if case in ("water","obstacle","seed","narrow","stop","jump","walk","sharp"):
        for i,q in enumerate(p.points[19:27]):
            if case=="water": q["seg"]["wdist"]=1.
            if case=="obstacle": q["seg"]["odist"]=1.
            if case=="seed": q["seg"]["seed"]=.1
            if case in ("narrow","stop","jump"): q["flags"]=[case]
            if case=="walk": q["mode"]="walk"
            if case=="sharp": q["y"]+=2*(i%2)
    if case=="recheck":
        calls=iter([m._input_sig(),()])
        monkeypatch.setattr(m,"_input_sig",lambda:next(calls))
    if case=="control": d.cfg["kept_plan_enabled"]=False
    if case=="wrong_env": monkeypatch.delenv("NAVDRIVE_MENU_HANDOFF")
    if case=="third_leg": p.points[-1]["x"]+=8.
    if case=="ghost": d.ex.ghost=True
    if case=="partial": p.explore_partial=True
    if case=="nan": p.points[-1]["y"]=float("nan")
    assert navexitcut.prefix(d,p,leg,limit,budget) is None


def test_normal_dispatch_shortens_the_first_leg(departure,monkeypatch):
    d,p=departure
    monkeypatch.setattr(d.m,"plan",lambda *a,**kw:p)
    with pytest.raises(Collected):
        d.go_to((68.,50.),d.new_budget(),"npc 2879 first",allow_explore=False,final_walk=True)
    assert 28<=float(d.ex.sent[-1][1])<=32
    assert not d.ex.guarded


class FreshPlan(Exception):
    pass


@pytest.mark.parametrize("case",["clear","water","contact","changed","combat","adjusted","far","dirty"])
def test_normal_two_leg_walk_or_replan(departure,monkeypatch,tmp_path,case):
    two_legs(departure,monkeypatch,tmp_path,case)


@pytest.mark.parametrize("departure",["compact"],indirect=True)
def test_snapshot_two_leg_dispatch(departure,monkeypatch,tmp_path):
    two_legs(departure,monkeypatch,tmp_path,"clear",True)


def two_legs(departure,monkeypatch,tmp_path,case,compact=False):
    d,p=departure
    m=d.m
    lines=[]
    d.log=lines.append
    raw=d.ex
    dispatched=[]
    started=threading.Event()
    sent=threading.Event()
    preloaded=threading.Event()
    if compact:
        stage=navleg_read._stage
        def stage_done(*args):
            stage(*args)
            preloaded.set()
        monkeypatch.setattr(navleg_read,"_stage",stage_done)
    original=m.build
    def build(*a,**kw):
        if threading.current_thread() is threading.main_thread():
            raise FreshPlan()
        if compact:
            assert navleg_read.KEY in m._snap
        started.set()
        assert sent.wait(4)
        return original(*a,**kw)
    def run(path,*args,**kwargs):
        points=navmap.parse_route(path)["points"]
        last=points[-1]
        dispatched.append(last["x"])
        if len(dispatched)>1:
            sent.set()
            assert started.wait(4)
            raise Collected()
        assert 28<=last["x"]<=32
        if compact:
            assert preloaded.wait(4)
        route=tmp_path/"run.csv"
        water=tmp_path/"run_water.txt"
        rows=["ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms"]
        for i in range(int((last["x"]-8)*20)+1):
            flag="0x20207" if case=="dirty" and 15<=i<=17 else "0x20007"
            rows.append("%d,%.4f,50.,0.,9.,%s,0x4000,1,0.,W,110"%(110*i,8.+i/20,flag))
        route.write_bytes(("\n".join(rows)+"\n").encode("ascii"))
        water.write_bytes(b"34 50 1\n" if case=="water" else b"34 65 9\n")
        return dict(step="walk2",result="arrived",pos="%.4f,50.0"%last["x"],facing="0.0",
                    flags1="0x20007",flags2="0x4000",csv=str(route),mmset="out",mmzoom="5",
                    waterfile=str(water),water="cells=1/0",arr_err_yd=".7" if case=="far" else "0.",
                    combat_ms="250" if case=="combat" else "0",idx="20/20",dist_yd="400.",
                    line="walk2 result=arrived")
    if case=="contact":
        ingest=d.ingest
        def slide(*a,**kw):
            result=ingest(*a,**kw)
            result["contact_pts"]=[(31.,50.)]
            return result
        monkeypatch.setattr(d,"ingest",slide)
    if case in ("adjusted","changed"):
        smooth=d.hopsmooth_leg
        def adjust(leg,label):
            result=smooth(leg,label)
            if dispatched:
                if case=="changed":
                    m.log_water([(45.,50.,1.)],"swim","new")
                else:
                    return [result[0],dict(result[1],x=34.,y=65.),*result[1:]]
            return result
        monkeypatch.setattr(d,"hopsmooth_leg",adjust)
    monkeypatch.setattr(m,"plan",lambda *a,**kw:p)
    monkeypatch.setattr(m,"build",build)
    monkeypatch.setattr(raw,"walk",run)
    d._defer_active=True
    d.cfg.update(deferred_ingest_enabled=True,deferred_ingest_steps=["walk"])
    d.ex=navdrive._TimedExec(raw,lambda *a:None,d)
    with pytest.raises(Collected if case=="clear" else FreshPlan):
        d.go_to((68.,50.),d.new_budget(),"npc 2879 journey",allow_explore=False,final_walk=True)
    assert dispatched==([29.,68.] if case=="clear" else [29.]),lines[-10:]
    assert started.is_set()==(case=="clear")
    assert not getattr(d,"_defer_thread",None)
    assert not getattr(d,"_defer_exc",None)
    if compact:
        assert m._snap.get("incremental") and navleg_read.KEY not in m._snap
