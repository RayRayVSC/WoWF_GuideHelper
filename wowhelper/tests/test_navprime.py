"""File-only menu preflight tests. No real launcher, process list, HUD or game input."""
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import pytest
import navprime as p
import navsnap as ns
import navmenu as menu

APP = Path(p.__file__).resolve().parent
NAME = "menu_visit_211033_1213_104635.txt"
ARGS = [NAME,"--map","1453","visit","211033","--shot","--keep-window"]
MESSAGE = ("start "+NAME+"\n").encode()


@pytest.mark.parametrize("answer,ok",[(MESSAGE,True),(b"",False),(b"start\n",False),
                                     (MESSAGE.rstrip(),False),(MESSAGE.replace(b"211033",b"211034"),False)])
def test_private_pipe(tmp_path,monkeypatch,answer,ok):
    if ok:
        answer=MESSAGE[:-1]+b" "+str(int(time.time()*1000)).encode()+b"\n"
    monkeypatch.setenv("NAVGO_MENU_CANCEL_FILE",str(tmp_path/"cancel"))
    monkeypatch.setattr(p,"prepare",lambda m, **kw: None)
    assert p.wait_for_release(ARGS,io.BytesIO(answer))==ok


@pytest.mark.parametrize("at_start",[True,False])
def test_cancel(tmp_path,monkeypatch,at_start):
    stop=tmp_path/"cancel"
    monkeypatch.setenv("NAVGO_MENU_CANCEL_FILE",str(stop))
    if at_start: stop.touch()
    monkeypatch.setattr(p,"prepare",lambda m, **kw: stop.touch())
    answer=MESSAGE[:-1]+b" "+str(int(time.time()*1000)).encode()+b"\n"
    assert not p.wait_for_release(ARGS,io.BytesIO(answer))


def test_expired(tmp_path,monkeypatch):
    monkeypatch.setenv("NAVGO_MENU_CANCEL_FILE",str(tmp_path/"cancel"))
    monkeypatch.setattr(p,"prepare",lambda m, **kw: None)
    ticks=iter([4.,5.,35.])
    from types import SimpleNamespace
    monkeypatch.setattr(p,"time",SimpleNamespace(monotonic=lambda: next(ticks),time=time.time))
    answer=MESSAGE[:-1]+b" "+str(int(time.time()*1000)).encode()+b"\n"
    assert not p.wait_for_release(ARGS,io.BytesIO(answer))


@pytest.mark.parametrize("offset",[-5000,5000])
def test_delayed_or_future_release(tmp_path,monkeypatch,offset):
    monkeypatch.setenv("NAVGO_MENU_CANCEL_FILE",str(tmp_path/"cancel"))
    monkeypatch.setattr(p,"prepare",lambda m, **kw: None)
    message=MESSAGE[:-1]+b" "+str(int(time.time()*1000)+offset).encode()+b"\n"
    assert not p.wait_for_release(ARGS,io.BytesIO(message))


@pytest.mark.parametrize("case",["valid","changed","corrupt","expired","elsewhere","low","stale","older"])
def test_preserve_current_checks(tmp_path,monkeypatch,case):
    import navmap,navready
    m=navmap.NavMap(1453,mapdir=str(tmp_path))
    file=tmp_path/"small.pkl"
    crc=ns.write_checked_pickle(file,{"data":"original"})
    size=file.stat().st_size
    meta=dict(format=ns.SHARED_GROUND_FORMAT,files={"small.pkl":size},crc={"small.pkl":crc})
    monkeypatch.setattr(ns,"current",lambda m:(str(tmp_path),meta,None))
    monkeypatch.setattr(ns,"_free_gb",lambda: 7.9 if case=="low" else 25)
    monkeypatch.setattr(ns,"why_stale",lambda *a,**kw: "stale" if case=="stale" else None)
    monkeypatch.setattr(navready,"read_marker",lambda m, **kw: None)
    monkeypatch.setattr(navready,"validate",lambda *a: False)
    monkeypatch.setattr(p,"_pending",None)
    p.prepare(m)
    if case in ("stale","low"):
        assert p._pending is None
        return
    k,prepared,when=p._pending
    if case=="changed":
        crc=ns.write_checked_pickle(file,{"data":"modified"})
        size=file.stat().st_size
    if case=="corrupt":
        raw=file.read_bytes()
        file.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
        with pytest.raises(ValueError):
            ns.read_checked_pickle(file,size,crc)
        return
    if case=="elsewhere":
        (tmp_path/"new").mkdir()
        alt=tmp_path/"new/small.pkl"
        alt.write_bytes(file.read_bytes())
        file=alt
    if case in ("expired","older"):
        p._pending=k,prepared,when+(-50 if case=="expired" else 50)
    result=ns.read_checked_pickle(file,size,crc)
    assert result=={"data":"modified" if case=="changed" else "original"}
    assert (result is prepared)==(case=="valid")
    assert p._pending is None
    assert ns.read_checked_pickle(file,size,crc) is not prepared


@pytest.mark.parametrize("word,proof,next_leg",[
    ("portal_landed",True,True),("offroute",True,True),("portal_landed",False,False),
    ("portal_unexpected",False,False),("stall",False,False),("arrived",False,True)])
def test_portal_phase(word,proof,next_leg):
    header="npc 211033 Garion: leg 1 (known ground) 251.3 of 296.4 yd\n"
    end="npc 211033 Garion: leg 1 -> "+word+" at 48.1740,88.1972"
    text=header+end+(": portal passed (48.7272,88.1252 -> 48.1740,88.1972)" if proof else "")
    retry="phase_stalled" if word=="stall" else "phase_leg_retry"
    assert menu.run_phase(text)[0]==("phase_next_leg" if next_leg else retry)
    assert menu.run_phase(text+"\nleg 2 -> stall at 49.1,44.2")[0]=="phase_stalled"


@pytest.mark.parametrize("case,rc",[("safe",0),("chat",2),("capture",5),("probe",9),("stop",130),
                                    ("disabled",0),("driver_error",0)])
def test_pipe_and_probe_lifetime(tmp_path,case,rc):
    # Execute a renamed fixture, without any original paths or reconnection to the real driver.
    shell=(APP/"navgo.sh").read_text("ascii")
    shell=shell[shell.index('NAME="$1"'):shell.index('# 8. the monitor')]
    shell=shell[:shell.index('OUTD=')]+'OUTD="."\nOUT="."\nLOG="$NAME"\n'+shell[shell.index('navgo_menu_stop()'):]
    start=shell.index("(\n  while kill -0")
    shell=shell[:start]+shell[shell.index("\nwait $DRV",start):]
    shell=shell.replace("navdrive.py","fixture.py").replace("nav_rec.exe","test_rec.exe")
    shell=shell.replace("barwatch.exe","test_watch.exe").replace("safety_latch.py","mock_images.py")
    assert not re.search(r"/e/|[Ee]:[\\/]|navdrive\.py|nav_rec\.exe|barwatch\.exe|nohup",shell)
    (tmp_path/"offline.sh").write_bytes(shell.encode("ascii"))
    (tmp_path/"navprime.py").write_bytes((APP/"navprime.py").read_bytes())
    (tmp_path/"data/nav/1453").mkdir(parents=True)
    (tmp_path/"data/nav/1453/targets.tsv").touch()
    hook=(APP/"navgo_menu_stop.sh").read_text("ascii")
    hook=hook.replace("navgo_capture.py","mock_hud.py").replace("../logs/nav2/","./")
    (tmp_path/"navgo_menu_stop.sh").write_bytes(hook.encode("ascii"))
    (tmp_path/"mock_images.py").write_bytes(b"""import sys,os
for request in sys.stdin:
    print(request.strip(),'absent',flush=True)
if os.environ['TEST_MODE']=='probe': sys.exit(1)
""")
    (tmp_path/"mock_hud.py").write_bytes(b"""import os,sys
case=os.environ['TEST_MODE']
if 'fpstest' in sys.argv[-1]:
    if case=='stop': open('cancel','w').close()
    print('captures=5 (5.0/s)' if case=='capture' else 'captures=30 (29.8/s)')
    open('fps','w').close()
else:
    print('hud result=ok hash=12345 map=1453 pos=1,2 speed=0.000 focus='+('chat' if case=='chat' else '-'))
""")
    (tmp_path/"fixture.py").write_bytes(b"""import sys,os
from pathlib import Path
if '--menu-preload' in sys.argv:
    Path('reader').touch()
    import types,navprime
    sys.modules['navmap']=types.SimpleNamespace(NavMap=lambda *a,**k: None)
    navprime.prepare=lambda m, **kw: None
    if not navprime.wait_for_release(sys.argv[2:],sys.stdin.buffer): sys.exit(130)
assert Path('fps').exists()
Path('ran').touch()
print('driver fixture',flush=True)
if os.environ['TEST_MODE']=='driver_error': sys.exit(17)
""")
    bash="C:/Program Files/Git/bin/bash.exe" if os.name=="nt" else "bash"
    env=dict(os.environ,NAVDRIVE_MENU_HANDOFF="1",NAVDRIVE_INCREMENTAL_SNAPSHOT="1",NAVDRIVE_COMPACT_MAP="on",
             NAVMAP_FULL_BUILD="",NAVGO_MENU_CANCEL_FILE="cancel",NAVGO_MENU_PRELOAD="0" if case=="disabled" else "1",
             NH_HASH="12345",TEST_MODE=case,NAVGO_LASTHUD="",NAVGO_LASTHUD_BEGIN="")
    r=subprocess.run([bash,"--noprofile","--norc","offline.sh",NAME,*ARGS[3:]],env=env,cwd=tmp_path,
                     capture_output=True,timeout=15,text=True)
    assert r.returncode==rc,(r.stdout,r.stderr)
    assert (tmp_path/"ran").exists()==(rc==0)
    assert (tmp_path/"reader").exists()==(case!="disabled")
    if rc==0:
        log=(tmp_path/NAME).read_text()
        assert log.startswith("start ") and "navgo: checks took" in log
        assert "driver fixture" in log and ("exit=17 " if case=="driver_error" else "exit=0 ") in log

@pytest.mark.parametrize("first,second,passed",[
    (-1,19,True),(-2,20,True),(-20,1,True),(-2,-1,False),(-1,2100,False),
    (-21,None,False),(0,None,True),(2000,None,True),(2001,None,False)])
def test_windows_clock_tick(monkeypatch,first,second,passed):
    from types import SimpleNamespace
    base = 1797130200000
    samples = iter([first,second])
    sleeps = []
    fake = SimpleNamespace(time=lambda:(base+next(samples))/1000.,sleep=sleeps.append)
    monkeypatch.setattr(p,"time",fake)
    assert p.fresh(base)==passed
    assert sleeps==([] if second is None else [0.021])
