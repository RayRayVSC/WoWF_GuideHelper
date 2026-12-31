"""Checks for a single mesh read during a long NPC plan. No game calls or external files."""
from pathlib import Path
import sys
import json
import subprocess
from types import SimpleNamespace
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import navdrive
import navfloor
import navsnap
import mesh_connector as mesh


PATH = [(70.6208,57.7155),(70.6350,57.8481)]
ALTS = [(0,800.,(70.,58.))]


class Child:
    def __init__(self):
        self.sent=[]
        self.returncode=None
        self.message = b'{"ok":true,"results":[{"ok":true}]}'
        self.delays=0
        self.when=None
        self.killed=False

    def communicate(self, data=None, timeout=None):
        assert timeout is not None
        if data is not None:
            self.sent.append(json.loads(data))
        if self.delays:
            self.delays-=1
            raise subprocess.TimeoutExpired("fixture",timeout)
        if self.when:
            self.when()
        self.returncode=0
        return self.message,b""

    def poll(self):
        return self.returncode

    def kill(self):
        self.killed=True
        self.returncode=-1


@pytest.fixture
def order(tmp_path,monkeypatch):
    paths={k:str(tmp_path/k) for k in ("py","nogo","learned","grid","code","plangate")}
    Path(paths["code"]).mkdir()
    Path(paths["grid"]).write_bytes(b"fixture")
    d=object.__new__(navdrive.Driver)
    d.pos=22.,54.,45.
    d.menu_handoff=True
    d.ex=SimpleNamespace(kind="live")
    d.cfg=dict(jump_bend_check=True)
    d.m=SimpleNamespace(mapid=1453,built=True,build_held=lambda:False,yd_dist=lambda *args:880.,
                        _snap={"attached":{"folder":"fixture"}})
    d.events=[]
    d.log=d.events.append
    d.check_stop=lambda:None
    d.paths=paths
    d.procs=[]
    def open_test(cmd,**kw):
        assert cmd[0]==paths["py"] and cmd[3:5]==["--worker","--prepare-grid"]
        assert kw["env"]["OPENBLAS_NUM_THREADS"]=="1"
        proc=Child()
        d.procs.append(proc)
        return proc
    monkeypatch.setattr(mesh,"mesh3d_paths",lambda *a:paths)
    monkeypatch.setattr(mesh,"available",lambda *a:True)
    monkeypatch.setattr(navfloor.subprocess,"Popen",open_test)
    monkeypatch.setattr(navsnap,"_free_gb",lambda:64.)
    monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF","1")
    monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT","1")
    monkeypatch.delenv("NAVMAP_FULL_BUILD",raising=False)
    yield d
    navfloor.finish(d)
    assert all(p.poll() is not None for p in d.procs)


def begin(d):
    d._first_floor=navfloor.start(d,ALTS)
    assert d._first_floor is not None
    return d._first_floor


@pytest.mark.parametrize("why",["other","manual","env","incremental","full","missing","heavy","not_built",
    "held","near","no_position","sim","custom","ghost","off","no_relax","unknown","low","no_mesh","no_alt"])
def test_ineligible_orders_do_not_read_a_grid(order,why,monkeypatch):
    d=order
    if why=="other":
        d.m.mapid=1455
    elif why=="manual":
        d.menu_handoff=False
    elif why=="env":
        monkeypatch.delenv("NAVDRIVE_MENU_HANDOFF")
    elif why=="incremental":
        monkeypatch.delenv("NAVDRIVE_INCREMENTAL_SNAPSHOT")
    elif why=="full":
        monkeypatch.setenv("NAVMAP_FULL_BUILD","1")
    elif why=="missing":
        d.m._snap={}
    elif why=="heavy":
        d.m._snap["heavy"]=True
    elif why=="not_built":
        d.m.built=False
    elif why=="held":
        d.m.build_held=lambda:True
    elif why=="near":
        d.m.yd_dist=lambda *a:99.
    elif why=="no_position":
        d.pos=None
    elif why=="sim":
        d.ex.kind="sim"
    elif why=="custom":
        d._mesh3d_walkable_runner=lambda p:None
    elif why=="ghost":
        d.ex.ghost=True
    elif why=="off":
        d.cfg["jump_bend_check"]=False
    elif why=="no_relax":
        d.cfg["open_street_relax_enabled"]=False
    elif why=="unknown":
        monkeypatch.setattr(navsnap,"_free_gb",lambda:None)
    elif why=="low":
        monkeypatch.setattr(navsnap,"_free_gb",lambda:9.9)
    elif why=="no_mesh":
        monkeypatch.setattr(mesh,"available",lambda *a:False)
    assert navfloor.start(d,[] if why=="no_alt" else ALTS) is None
    assert not d.procs


@pytest.mark.parametrize("batch",[True,False])
def test_hit_and_one_shot(order,batch,monkeypatch):
    d=order
    first=begin(d)
    proc=first.proc
    proc.delays=2
    if batch:
        assert d._mesh3d_check_walkable_segs([PATH])==[{"ok":True}]
        assert d._mesh3d_check_walkable_segs([PATH])==[{"ok":True}]
    else:
        proc.message=b'{"ok":false,"why":"pt_multifloor_2"}'
        assert d._mesh3d_check_walkable_seg(PATH)=={"ok":False,"why":"pt_multifloor_2"}
    assert first.proc is None and len(proc.sent)==1 and d.events[0].startswith("floor:")
    assert first.query(proc.sent[0],30) is None
    navfloor.finish(d)
    navfloor.finish(d)


@pytest.mark.parametrize("why",["grid","code","before","during","bad","partial","not_bool","crash","empty"])
def test_never_use_invalid_warm_result(order,why,monkeypatch):
    d=order
    first=begin(d)
    proc=first.proc
    if why=="grid":
        Path(d.paths["grid"]).write_bytes(b"replacement")
    if why=="code":
        (Path(d.paths["code"])/"walkmesh.py").write_bytes(b"changed")
    if why=="before":
        proc.returncode=1
    if why=="during":
        proc.when=lambda:Path(d.paths["learned"]).write_bytes(b"new block")
    if why=="bad":
        proc.message=b"bad"
    if why=="empty":
        proc.message=b""
    if why=="partial":
        proc.message=b'{"results":[]}'
    if why=="not_bool":
        proc.message=b'{"results":[{"ok":"yes"}]}'
    if why=="crash":
        proc.message=b'{"ok":false,"why":"worker_exception"}'
    cold=[]
    def ordinary(cmd,**kw):
        cold.append(json.loads(kw["input"]))
        return subprocess.CompletedProcess(cmd,0,b'{"results":[{"ok":false,"why":"closed"}]}')
    monkeypatch.setattr(mesh.subprocess,"run",ordinary)
    q=d._mesh3d_check_walkable_segs([PATH])[0]
    assert q=={"ok":False,"why":"floor_inputs_changed" if why=="during" else "closed"}
    assert len(cold)==1 and not d.events
    if why in ("grid","code","before"):
        assert not proc.sent


@pytest.mark.parametrize("cause",["new_block","remove","nogo","grid","override","limit","point","precision"])
@pytest.mark.parametrize("batch",[True,False])
def test_cached_floor_tracks_live_evidence(order,cause,batch):
    d=order
    calls=[]
    def runner(payload):
        calls.append(payload)
        v={"ok":len(calls)==1}
        return [v] if batch else v
    d._mesh3d_walkable_runner=runner
    def ask(points=PATH,minimum=.8):
        if batch:
            return d._mesh3d_check_walkable_segs([points],min_clr_yd=minimum)[0]
        d.cfg["jump_bend_3d_min_clr_yd"]=minimum
        return d._mesh3d_check_walkable_seg(points)
    blocks=Path(d.paths["learned"])
    if cause=="remove":
        blocks.write_bytes(b"old")
    assert ask()["ok"] and ask()["ok"] and len(calls)==1
    pt,min_clr=PATH,.8
    if cause=="new_block":
        blocks.write_bytes(b"new")
    elif cause=="remove":
        blocks.unlink()
    elif cause in ("nogo","grid"):
        Path(d.paths[cause]).write_bytes(b"updated data")
    elif cause=="override":
        d._mesh3d_learned_override=str(blocks.with_suffix(".other"))
    elif cause=="limit":
        d.cfg["jump_bend_3d_max_step_up_yd"]=.15
    elif cause=="precision":
        min_clr=.801
    elif cause=="point":
        pt=[(PATH[0][0]+.000001,PATH[0][1]),PATH[1]]
    assert not ask(pt,min_clr)["ok"] and len(calls)==2


@pytest.mark.parametrize("batch",[False,True])
def test_new_closure_while_checking_cannot_be_used(order,batch):
    d=order
    def changed(payload):
        Path(d.paths["nogo"]).write_bytes(b"closed")
        return [{"ok":True}] if batch else {"ok":True}
    d._mesh3d_walkable_runner=changed
    q=d._mesh3d_check_walkable_segs([PATH])[0] if batch else d._mesh3d_check_walkable_seg(PATH)
    assert q=={"ok":False,"why":"floor_inputs_changed"}


def test_start_failure(order,monkeypatch):
    def fail(*a,**kw):
        raise OSError("unavailable")
    monkeypatch.setattr(navfloor.subprocess,"Popen",fail)
    assert navfloor.start(order,ALTS) is None


def test_cancel_while_waiting(order):
    d=order
    checks=[]
    def stop():
        checks.append(True)
        if len(checks)>=3:
            raise navdrive.Stopped("cancelled")
    d.check_stop=stop
    proc=begin(d).proc
    proc.delays=1
    with pytest.raises(navdrive.Stopped):
        d._mesh3d_check_walkable_segs([PATH])
    assert proc.poll()==0 and len(proc.sent)==1


def test_unused_worker_expires(order):
    d=order
    worker=begin(d)
    proc=worker.proc
    worker._timer.function()
    assert worker.proc is None and proc.poll()==0 and not proc.sent


def test_visit_always_releases_worker(order):
    d=order
    def failed(t):
        begin(d)
        raise navdrive.Stopped("abort during planning")
    d._visit=failed
    with pytest.raises(navdrive.Stopped):
        d.visit({"npc_id":"2879"})
    assert "_first_floor" not in vars(d) and d.procs[0].poll()==0


def test_jump_check_propagates_cancellation(order):
    d=order
    def stop(*args):
        raise navdrive.Stopped("abort the jump check")
    d._drv48_jump_check=stop
    with pytest.raises(navdrive.Stopped):
        d.drv48_jump_check([{},{}],"fixture")


def test_timeout_does_not_launch_another_worker(order,monkeypatch):
    worker=begin(order)
    proc=worker.proc
    monkeypatch.setattr(mesh.subprocess,"run",lambda *a,**k:pytest.fail("second timeout"))
    got=mesh.check_segments_walkable_3d([PATH],timeout_s=0,prepared=worker)
    assert got==[{"ok":False,"why":"mesh3d_timeout"}]
    assert proc.poll()==0 and not proc.sent


def test_cancel_before_preload(order):
    def stop():
        raise navdrive.Stopped("owner cancelled")
    order.check_stop=stop
    with pytest.raises(navdrive.Stopped):
        navfloor.start(order,ALTS)
    assert not order.procs

@pytest.mark.parametrize("nid,distance,enabled",[
    ("211033",26.,True),("270581",65.,True),("211033",2.,False),("5518",65.,False),
    ("",26.,False),("5518",100.,True)])
def test_tower_floor_overlap(order,nid,distance,enabled):
    order.ex.keep_npc=nid
    order.m.yd_dist=lambda *args:distance
    order._first_floor=navfloor.start(order,ALTS)
    assert (order._first_floor is not None)==enabled
