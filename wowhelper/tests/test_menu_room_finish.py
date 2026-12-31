"""Exercise the real room-queue method offline. No navigation drive or game input."""
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace
import sys
import pytest

here = Path(__file__).resolve()
app = here.parents[1]
sys.path.insert(0,str(app))
candidate = here.parents[1]/"navdrive.py"
source=candidate
spec = importlib.util.spec_from_file_location("room_finish_driver",source)
nav=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=nav
spec.loader.exec_module(nav)

@pytest.mark.parametrize("allowed",[{"17804"},set()])
def test_last_order_no_room_build(allowed):
    calls=[]
    m=SimpleNamespace(ensure=lambda:calls.append("unneeded"))
    d=SimpleNamespace(m=m)
    t={"npc_id":"17804","state":"visited","positions":""}
    nav.Driver.queue_room(d,t,[t],{"17804"},allowed)
    assert not calls

@pytest.mark.parametrize("allowed",[None,{"17804","17805"},{"17805"}])
def test_real_next_candidate_still_queries_map(allowed):
    class RealPlanning(Exception):
        pass
    def check():
        raise RealPlanning()
    d=SimpleNamespace(m=SimpleNamespace(ensure=check))
    t={"npc_id":"17804","state":"visited"}
    u={"npc_id":"17805","state":"todo"}
    with pytest.raises(RealPlanning):
        nav.Driver.queue_room(d,t,[t,u],{"17804"},allowed)


def test_campaign_after_success_does_not_rebuild(tmp_path,monkeypatch):
    legacy=app/"tests"/"navdrive_legacy_tests.py"
    monkeypatch.setitem(sys.modules,"navdrive",nav)
    ns=dict(vars(nav))
    exec(compile(legacy.read_bytes(),str(legacy),"exec"),ns)
    dd=str(tmp_path/"world")
    m=ns["_t30_map"](dd,None,[("17804","Squire",101.,44.),("17805","Neighbour",101.,45.)])
    ex=ns["_Fake30"](str(tmp_path/"world/exec"),9918,(50.,50.),[],
                     ia=[("window",{"stand":"101.0000,44.0000,0.0","win":"0x1"})])
    cfg=nav.default_config()
    cfg.update(explore_enabled=False)
    log=tmp_path/"drive.log"
    d=nav.Driver(m,ex,nav.Log(str(log),echo=False),cfg,dd)
    d.menu_handoff=True
    d.pos=(50.,50.,0.)
    before=d._acct_end
    calls=[]
    original=m.build
    def build(*args,**kw):
        calls.append("rebuild")
        return original(*args,**kw)
    def observed(*args,**kw):
        value=before(*args,**kw)
        # Emulate the last interaction step invalidating a previously held map.
        m.built=False
        m.build=build
        return value
    d._acct_end=observed
    d.campaign(limit=1,ids=["17804"],force=True)
    assert "target 17804 -> visited" in log.read_text("utf-8")
    assert m.build is build
    assert calls==[]
    assert not d._room_queue
