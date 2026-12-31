"""Replay the actual run-to-portal transition at 10:31 without launching a game executor."""
from pathlib import Path
import os
import subprocess
import hashlib
from types import SimpleNamespace
import pytest

import navtowerentry as entry

TAIL = """ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms
31487,48.7704,88.1340,164.8,9.10,0x24407,0x04000,312,0.25,W,26
31526,48.7532,88.1400,169.4,9.10,0x24407,0x04000,312,0.28,W,39
31553,48.7368,88.1440,171.4,9.10,0x24407,0x04000,313,0.28,W,27
31593,48.7192,88.1480,171.4,9.10,0x24407,0x04000,313,0.26,W,40
31621,48.1736,88.1976,315.0,2.50,0x24607,0x04000,313,0.24,W,28
"""
PATH = """map 1453
scale 17.7 11.8
p 48.8062 88.1014 run narrow
p 48.7664 88.1112 run narrow
p 48.7272 88.1252 run narrow
p 48.5884 88.1645 run narrow
"""


@pytest.fixture
def case(tmp_path, monkeypatch):
    dummy = tmp_path / "verified"
    dummy.write_bytes(b"offline")
    monkeypatch.setattr(entry.navstandtail, "ARRIVAL_EXE", str(dummy))
    monkeypatch.setattr(entry.navstandtail, "ARRIVAL_SHA",hashlib.sha256(dummy.read_bytes()).hexdigest())
    path = tmp_path / "route.txt"
    path.write_bytes(PATH.encode("ascii"))
    ex = SimpleNamespace(mapid=1453, ghost=False, keep_npc="211033", kind="live", exe="nav_r33sel2.exe")
    edge = dict(src="demo:garion_1116",head_poly=36,x0=48.7272,y0=88.1252,x1=48.174,y1=88.1972)
    pts = [{},dict(x=48.7272,y=88.1252),dict(x=48.58841288184413,y=88.16453614732747,edges=["tp_push"],
                                                portal=edge,flags=["narrow"],mode="run")]
    return ex,pts,[dict(q) for q in pts],path


def test_release_precedes_mode_change(case,tmp_path):
    ex,leg,written,path = case
    root = Path(__file__).resolve().parents[1]
    csc = Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    exe = tmp_path/"ArrivalReplay.exe"
    subprocess.run([str(csc),"/nologo","/platform:x64","/optimize+","/r:System.Drawing.dll",
                    "/main:ArrivalReplay","/out:"+str(exe),str(root/"WowHelper.cs"),
                    str(root/"WowHelperNav.cs"),str(root/"tests/ArrivalReplay.cs")],check=True,timeout=30)
    csv = tmp_path/"landing.csv"
    def run(text=TAIL):
        csv.write_bytes(text.encode("ascii"))
        return subprocess.check_output([str(exe),str(path),str(csv),"normal"],timeout=10,text=True)
    assert "presses=1 keys=4/NUMDIV" in run()
    with entry.dispatch(*case) as on:
        assert on and ex.exe == entry.navstandtail.ARRIVAL_EXE
        assert run().startswith("portal_landed row=4 ms=31621 presses=0")
        assert run(TAIL.replace("48.1736","51.1000")).startswith("portal_unexpected row=4 ms=31621 presses=0")
        assert "presses=1 keys=4/NUMDIV" in run(TAIL.replace("48.1736,88.1976","48.7000,88.1532"))
    assert ex.exe == "nav_r33sel2.exe"


@pytest.mark.parametrize("which", ["other","map","exe","ghost","floor","src","edge","changed","mode","landing","hash"])
def test_no_other_route(case,which):
    ex,leg,written,path = case
    if which=="other": ex.keep_npc="270581"
    if which=="map": ex.mapid=1455
    if which=="exe": ex.exe="custom"
    if which=="ghost": ex.ghost=True
    if which=="floor": leg[-1]["portal"]["head_poly"]=None
    if which=="src": leg[-1]["portal"]["src"]="other"
    if which=="edge": leg[-1]["edges"]=[]
    if which=="changed": written[-2]["x"]+=.1
    if which=="mode": written[-1]["mode"]="walk"
    if which=="landing": leg[-1]["portal"]["x1"]+=.1
    if which=="hash": Path(entry.navstandtail.ARRIVAL_EXE).write_bytes(b"mismatch")
    previous = ex.exe
    with entry.dispatch(*case) as on:
        assert not on and ex.exe == previous
    assert path.read_bytes()==PATH.encode("ascii")


def test_restore_exe_even_on_interruption(case):
    with pytest.raises(RuntimeError):
        with entry.dispatch(*case) as armed:
            assert armed
            raise RuntimeError()
    assert case[0].exe=="nav_r33sel2.exe"


def test_bad_results():
    import navmap
    m=navmap.NavMap(1453,scale=(17.7,11.8),create=False)
    d=dict(pos="48.1736,88.1976",result="portal_landed")
    assert entry.valid_result(m,d,True)
    assert not entry.valid_result(m,d,False)
    assert not entry.valid_result(m,dict(d,result="portal_unexpected"),True)
    for pos in ("","48","nan,88","48.70,88.1252","inf,88"):
        assert not entry.valid_result(m,dict(d,pos=pos),True)
