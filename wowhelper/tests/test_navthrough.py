"""Private maps and an executor that only records the first route. No game I/O."""
import os
from pathlib import Path
import sys
import threading
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navdrive
import navmap
import navthrough
from navmenustop import MenuStop


class Collected(Exception):
    pass


class Recorder(navdrive.LiveExecutor):
    def _run(self, *args):
        pytest.fail("unexpected transport request")

    def walk(self, path, max_s, shot=None, fall_ms=None):
        self.sent = [row.split() for row in Path(path).read_text().splitlines() if row.startswith("p ")]
        self.guarded = any(t.name == "nav-street-check" for t in threading.enumerate())
        self.limit = fall_ms
        raise Collected()


@pytest.fixture
def street(tmp_path,monkeypatch):
    monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF","1")
    monkeypatch.delenv("NAVGO_MENU_CANCEL_FILE",raising=False)
    monkeypatch.setattr(navmap,"NAVROOT",str(tmp_path))
    cfg = navdrive.default_config()
    cfg.update(explore_enabled=False,leg_max_yd=800.,leg_seed_yd=150.,rule1_run_all=True,
               exe="not-an-executable",outdir=str(tmp_path))
    m = navmap.NavMap(1453,mapdir=str(tmp_path/"1453"),scale=(20.,10.))
    m.build_cache_autosave = False
    ex = Recorder(cfg,lambda msg:None,dry_run=True,mapid=1453)
    ex.menu_stop = MenuStop(str(tmp_path/"nav_stop.flag"),navdrive.Stopped)
    ex.keep_npc = "2879"
    d = navdrive.Driver(m,ex,lambda msg:None,cfg,m.dir)
    d.pos = 8.,50.,0.
    d.menu_handoff = d._in_visit = True
    d._cur_target = {"npc_id":"2879"}
    p = navmap.Plan()
    p.ok,p.length = True,1200.
    p.share = dict(VERIFIED=1.,UNKNOWN=0.,SEED=0.)
    p.points = [dict(x=x,y=50.,mode="run",flags=[],seg=dict(unk=0.,ver=20.,seed=0.,len=20.))
                for x in range(8,69)]
    m.shapes = []
    m.built = True
    m._inputs_sig_built = m._input_sig()
    yield d,p
    assert not any(t.name == "nav-street-check" for t in threading.enumerate())


def check(d,p):
    leg,_ = navmap.cut_leg(d.m,p.points,8.,150.,800.)
    return navthrough.try_join(d,p,leg,800.,d.new_budget())


@pytest.mark.parametrize("case", ["ok","other_city","max","manual","not_visit","zone","portal","unknown","no_meta",
    "seed","explore","jump","stop","bad_mode","disabled","water","turnback","allowance","long_drop",
    "strict","late_change","stale","bad_flag","ghost","level_cross","over_limit","shortcut","uncertain"])
def test_continuous_conditions(street,case):
    d,p = street
    m = d.m
    if case=="other_city":
        m.mapid=1455
    elif case=="max":
        d.cfg["leg_max_yd"]=400.
    elif case=="manual":
        d.menu_handoff=False
    elif case=="not_visit":
        d._in_visit=False
    elif case=="zone":
        p.points[-2]["zone"]=True
    elif case=="level_cross":
        navmap.write_tsv(m.path("nogo.tsv"),["kind","coords","reason"],[["levels","55 50 3","tower"]])
        m.shapes=m.read_nogo()
        m._inputs_sig_built=m._input_sig()
    elif case=="portal":
        p.points[47]["portal"]={"x":55.}
    elif case=="unknown":
        p.points[-1]["seg"]["unk"]=.01
    elif case=="no_meta":
        del p.points[-1]["seg"]
    elif case=="seed":
        for q in p.points[42:]:
            q["seg"]["seed"]=20.
    elif case=="explore":
        p.points[46]["flags"]=["explore"]
    elif case in ("jump","stop"):
        p.points[40]["flags"]=[case]
    elif case=="bad_mode":
        p.points[40]["mode"]="walk"
    elif case=="disabled":
        d.cfg["kept_plan_enabled"]=False
    elif case=="water":
        d.ex.prefix=["navset:waterallsegs:0"]
    elif case=="turnback":
        p.points[45]["x"]=47.
    elif case=="allowance":
        p.share["VERIFIED"]=.81
    elif case in ("long_drop","strict"):
        d.cfg.update(fallms_default=1000,fallms_seed_forward=1100,stepdown_max_ms=3500)
        p.points[1]["fwd_seed"]=True
        d.fall_limit_records=lambda line: ((3000 if case=="long_drop" else 1431) if line[-1]["x"]==68 else 1000, "")
    elif case=="late_change":
        m.log_water([(55.,50.,3.)],"new","test")
    elif case=="stale":
        m._inputs_sig_built=None
    elif case=="bad_flag":
        d.ex.menu_stop.flag="nonlocal"
    elif case=="ghost":
        d.ex.ghost=True
    elif case=="over_limit":
        p.length=1601.
    elif case=="shortcut":
        p.points[41]["conn_pt"]=True
    elif case=="uncertain":
        p.against_unproven=1
    trial=check(d,p)
    if case in ("ok","strict"):
        assert trial is not None and trial[0][-1]["x"]==68 and trial[2]==m._input_sig()
        if case=="strict":
            assert trial[1]==1100
    else:
        assert trial is None


@pytest.mark.parametrize("change",["clean","before","during","after","stop","owner","exception"])
def test_guard(street,change,monkeypatch):
    d,p=street
    monkeypatch.setattr(navthrough,"CHECK_INTERVAL",.01 if change!="after" else 10.)
    sig=d.m._input_sig()
    flag=Path(d.ex.menu_stop.flag)
    def close():
        navmap.append_tsv(d.m.path("nogo.tsv"),["kind","coords","reason"],[["avoid","54 50 2","new"]])
    if change in ("before","stop"):
        if change=="before":
            close()
        else:
            flag.write_bytes(b"owner")
        with pytest.raises(navdrive.Stopped):
            with navthrough.monitor(d,sig,navdrive.Stopped):
                pytest.fail("used a stale route")
        return
    if change=="exception":
        with pytest.raises(Collected):
            with navthrough.monitor(d,sig,navdrive.Stopped):
                raise Collected()
        return
    with navthrough.monitor(d,sig,navdrive.Stopped) as changed:
        if change=="owner":
            flag.write_bytes(b"owner")
        if change!="clean":
            close()
        if change in ("during","owner"):
            assert changed.wait(2.)
    assert changed.is_set()==(change!="clean")
    assert flag.exists()==(change in ("during","owner"))
    if change=="owner":
        assert flag.read_bytes()==b"owner"
    if change=="during":
        assert d.ex.menu_stop.requested()


@pytest.mark.parametrize("signal",["menu","map","global"])
def test_order_cancel_signals_the_executor(street,signal,monkeypatch,tmp_path):
    d,p=street
    monkeypatch.setattr(navthrough,"CHECK_INTERVAL",.01)
    stop=d.ex.menu_stop
    stop.order_flag=str(tmp_path/"menu_request")
    path={"menu":Path(stop.order_flag),"map":Path(d.m.dir)/"STOP","global":tmp_path/"STOP"}[signal]
    with navthrough.monitor(d,d.m._input_sig(),navdrive.Stopped) as changed:
        path.write_bytes(b"owner")
        assert changed.wait(2.)
    assert path.read_bytes()==b"owner"
    assert Path(stop.flag).read_bytes()==b"Stop requested.\n"
    with pytest.raises(navdrive.Stopped):
        d.check_stop()


@pytest.mark.parametrize("case",["continuous","zone","below_limit","forced_cut","adjusted","not_menu","unsafe"])
def test_real_driver_dispatch(street,case,monkeypatch):
    d,p=street
    m=d.m
    m.built=False
    m.log_walked("exec:road",[(1000+i*.1,8+i/20,50.,"0x20007") for i in range(1201)])
    if case=="zone":
        navmap.write_tsv(m.path("nogo.tsv"),["kind","coords","reason"],[["levels","60 50 12","tower"]])
    if case=="not_menu":
        d.menu_handoff=False
    m.ensure()
    budget=d.new_budget()
    if case=="forced_cut":
        budget["water_pass_cut"]=250.
    if case=="unsafe":
        def check_jump(leg,label):
            d._leg_unsafe_jump = {"reason":"test"} if leg[-1]["x"]>50. else None
            return leg,[]
        monkeypatch.setattr(d,"jump_bend_fix",check_jump)
    if case=="adjusted":
        def adjust(leg,label):
            if leg[-1]["x"]>50.:
                leg=[dict(q) for q in leg]
                leg[-1]["zone"]=True
            return leg
        monkeypatch.setattr(d,"hopsmooth_leg",adjust)
    goal = (38.,50.) if case=="below_limit" else (68.,50.)
    with pytest.raises(Collected):
        d.go_to(goal,budget,"npc 2879 test",allow_explore=False,final_walk=True)
    expected=dict(continuous=68.,zone=48.,below_limit=38.,forced_cut=20.5,adjusted=48.,not_menu=48.,unsafe=48.)
    assert float(d.ex.sent[-1][1])==expected[case]
    assert d.ex.guarded==(case=="continuous")
    assert budget["legs"]==1 and d.leg_no==1


def test_new_observation_on_last_frame_discards_route_after_ingest(street,monkeypatch):
    d,_=street
    m=d.m
    m.built=False
    m.log_walked("exec:road",[(1000+i*.1,8+i/20,50.,"0x20007") for i in range(1201)])
    m.ensure()
    calls=[]
    def answer(path, max_s, **kwargs):
        calls.append("walk")
        assert any(t.name=="nav-street-check" for t in threading.enumerate())
        navmap.append_tsv(m.path("nogo.tsv"),["kind","coords","reason"],[["avoid","54 50 2","closed"]])
        return dict(step="walk2",result="arrived",pos="68.0,50.0",facing="0.0",flags1="0x20007",
                    csv=None,mmset="out",mmzoom="5",arr_err_yd=".01",line="walk2 result=arrived")
    def ingest(*args,**kwargs):
        calls.append("ingest")
        return {}
    monkeypatch.setattr(d.ex,"walk",answer)
    monkeypatch.setattr(d,"ingest",ingest)
    monkeypatch.setattr(navthrough,"CHECK_INTERVAL",5.)
    with pytest.raises(navdrive.Stopped,match="map evidence"):
        d.go_to((68.,50.),d.new_budget(),"npc 2879 test",allow_explore=False,final_walk=True)
    assert calls==["walk","ingest"]
