"""Check that a previous builder's time never belongs to a new trip."""
import threading
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor

import pytest

import navmap
import navsnap as ns


def fixture(monkeypatch):
    m=SimpleNamespace(_snap={"events":[]},build_wall_main=4.,build_wall_bg=8.)
    m._reach_key=lambda *_:(1,2,3,4,False,False)
    state={"build_wall_main":283.3,"build_wall_bg":733.1,"build_info":{"test":True},"_built":True}
    monkeypatch.setattr(ns,"_say",lambda *a:None)
    monkeypatch.setattr(ns,"_snapshot_for_order",lambda *a:("snap",{},None))
    monkeypatch.setattr(ns,"_menu_read",lambda *a:(state,None,0.))
    monkeypatch.setattr(ns,"why_stale",lambda *a,**kw:None)
    monkeypatch.setattr(navmap,"gc_after_build",lambda:None)
    times=iter([300.,301.25,320.,321.75])
    monkeypatch.setattr(ns,"time",SimpleNamespace(monotonic=lambda:next(times)))
    return m,state


@pytest.mark.parametrize("background",[False,True])
def test_attach_reuse_and_detach(monkeypatch,background):
    m,state=fixture(monkeypatch)
    assert not set(ns.WALL_COUNTERS).intersection(ns.pre_attrs(m))
    def check():
        assert (threading.current_thread() is not threading.main_thread())==background
        return ns._try_attach(m)
    for elapsed in (1.25,3.0):
        if background:
            with ThreadPoolExecutor(1) as pool:
                assert pool.submit(check).result()=={"test":True}
        else:
            assert check()=={"test":True}
        assert ns.attached(m)
        assert (m.build_wall_main,m.build_wall_bg)==(4.+elapsed*(not background),8.+elapsed*background)
        assert state["build_wall_main"]==283.3
        ns._detach(m)
        assert not ns.attached(m)
        assert (m.build_wall_main,m.build_wall_bg)==(4.+elapsed*(not background),8.+elapsed*background)


def test_stale_load_does_not_charge_success(monkeypatch):
    m,state=fixture(monkeypatch)
    monkeypatch.setattr(ns,"why_stale",lambda *a,**kw:"changed")
    assert ns._try_attach(m) is ns._SNAPSHOT_CHANGED
    assert not ns.attached(m)
    assert (m.build_wall_main,m.build_wall_bg)==(4.,8.)
    assert state["build_wall_bg"]==733.1
