"""Run only the two read-only parsing blocks, with synthetic output and no live tools."""
import io
import os
from pathlib import Path
import subprocess
import sys

import pytest

import navhud_samples as samples

from .ownplace import NUMBER, settle


APP = Path(samples.__file__).resolve().parent
HUD = "hud result=ok ok=1 map=1453 pos=22.8008,55.8940 speed=0.000 hash=12345 target=0 focus=-"
RATE = "fpstest 1.0 s: captures=16 (15.2/s) changes whole=12 (11.1/s)"


def gate(tmp_path, first=HUD, second=HUD, fps=RATE, hud_exit=0, fps_exit=0):
    script = (APP/"navgo.sh").read_text("ascii")
    fields = script[script.index("field() {"):script.index("# 0. (x25")]
    hud = script[script.index("hud() {"):script.index("# 3. structured")]
    rate = script[script.index("# 4. capture rate"):script.index("# 6. the target list")]
    body = """
HASH=12345 MAP=1453 NAME=example OUT=none NAVGO_KEEP_BWSTOP=1
navgo_menu_stop() { :; }
sleep() { :; }
fake_sample() {
  case "$2" in
    *fpstest*) printf '%s\\r\\n' "$FPS"; return "$FPS_EXIT";;
    *hud) printf 'fixture\\r\\n%s\\r\\n' "$H2_RAW"; return "$HUD_EXIT";;
    *) exit 7;;
  esac
}
NAVGO_CAPTURE=(fake_sample)
""" + fields + """
nowms
NAVGO_LASTHUD_BEGIN=$NOW
NAVGO_LASTHUD="$NOW $H1_RAW"
""" + hud + rate + '\nprintf "accepted %s\\n" "$F"\n'
    assert ".exe " not in body.replace("barwatch.exe ","") and "/e/" not in body and "navdrive" not in body
    (tmp_path/"sample.sh").write_bytes(body.encode("ascii"))
    bash = str(Path(os.environ["ProgramFiles"])/"Git/bin/bash.exe") if os.name=="nt" else "bash"
    return subprocess.run([bash,"--noprofile","--norc","sample.sh"],cwd=tmp_path,capture_output=True,text=True,
        env=dict(os.environ,H1_RAW=first,H2_RAW=second,FPS=fps,HUD_EXIT=str(hud_exit),FPS_EXIT=str(fps_exit)),
        timeout=10)


def test_windows_focus_last_and_decimal_rate(tmp_path):
    proc=gate(tmp_path)
    assert proc.returncode==0 and "accepted captures=16 (15.2/s)" in proc.stdout,(proc.stdout,proc.stderr)


def test_exact_threshold_without_inherited_frame(tmp_path):
    p=gate(tmp_path,first="",second=HUD+" ext=2 np=1/1/1 nps=2879@0.1,0.1",fps=RATE.replace("15.2","12.0"))
    assert p.returncode==0 and "two reads" in p.stdout and "accepted captures=16 (12.0/s)" in p.stdout


@pytest.mark.parametrize("fault",["exit","duplicate"])
def test_wait_reader_fallback_discards_failed_sample(tmp_path,fault):
    source=(APP/"navgo_wait.sh").read_text("ascii")
    here='CDPATH= cd "$AT" || exit 9\n'
    assert source.count(here)==1
    text=source.replace(here,here+"sleep() { :; }\n")
    settle(tmp_path)
    text=text.replace("./nav_rec.exe","bash ./frame").replace("./navgo.sh","bash ./record")
    assert "/e/" not in text and "./nav_rec.exe" not in text and "./navgo.sh" not in text
    (tmp_path/"wait.sh").write_bytes(text.encode("ascii"))
    (tmp_path/"record").write_bytes(b"cat count >accepted\n")
    (tmp_path/"frame").write_bytes(b"""
n=0
if [ -f count ]; then read -r n <count; fi
n=$((n+1)); echo "$n" >count
printf '%s\\r\\n' "$SAMPLE"
if [ "$n" = 2 ]; then
  if [ "$FAULT" = exit ]; then exit 3; fi
  echo 'hud result=fail'
fi
""")
    bash=str(Path(os.environ["ProgramFiles"])/"Git/bin/bash.exe") if os.name=="nt" else "bash"
    env=dict(os.environ,NAVGO_WAIT_READS="2",NAVGO_WAIT_GAP="0.5",SAMPLE=HUD,FAULT=fault)
    env.pop("NAVGO_MENU_CANCEL_FILE",None)
    p=subprocess.run([bash,"--noprofile","--norc","wait.sh"],cwd=tmp_path,capture_output=True,text=True,
                     env=env,timeout=10)
    assert p.returncode==0 and (tmp_path/"accepted").read_text().strip()=="4",(p.stdout,p.stderr)


@pytest.mark.parametrize("kwargs,code", [
    (dict(hud_exit=3),2),
    (dict(fps_exit=4),5),
    (dict(first=HUD.replace(NUMBER,"111")),2),
    (dict(first=HUD.replace("1453","1455")),2),
    (dict(first=HUD.replace("focus=-","focus=chat")),2),
    (dict(second=HUD.replace("ok ok","okay ok")),2),
    (dict(second=HUD+"\nhud result=fail"),2),
    (dict(second=HUD+" focus=chat"),2),
    (dict(first=HUD.replace("22.8008,55.8940","-"),second=HUD.replace("22.8008,55.8940","-")),2),
    (dict(second=HUD.replace("0.000","7.000")),2),
    (dict(second=HUD.replace("22.8008","22.9008")),2),
    (dict(fps=RATE.replace("15.2","11.9")),5),
    (dict(fps=RATE.replace("15.2","15..2")),5),
    (dict(fps=RATE+"\ncaptures=2 (2.0/s)"),5),
])
def test_no_start_on_inconsistent_reads(tmp_path,kwargs,code):
    p=gate(tmp_path,**kwargs)
    assert p.returncode==code and "accepted " not in p.stdout,(p.stdout,p.stderr)


def test_invalid_stationary_capture_is_not_reused(monkeypatch):
    class Fake:
        returncode=3
        def __init__(self,*a,**k):
            pass
        def __enter__(self):
            return self
        def __exit__(self,*a):
            pass
        def communicate(self,timeout):
            return (HUD.encode()+b"\r\n",b"")
    inp,out=io.TextIOWrapper(io.BytesIO(b"read\n")),io.TextIOWrapper(io.BytesIO())
    monkeypatch.setattr(sys,"stdin",inp)
    monkeypatch.setattr(sys,"stdout",out)
    monkeypatch.setattr(sys,"argv",["fixture","500","none"])
    monkeypatch.delenv("NAVGO_MENU_CANCEL_FILE",raising=False)
    monkeypatch.setattr(subprocess,"Popen",Fake)
    monkeypatch.setattr(samples.navhome,"char_number",lambda: NUMBER)
    assert samples.main()==0 and out.buffer.getvalue()==b"\n"


def test_ambiguous_stationary_capture_is_not_reused():
    out=io.BytesIO()
    assert samples.serve([b"read\n"],out,.5,lambda:(HUD+"\nhud result=fail\n").encode())==0
    assert out.getvalue()==b"\n"
