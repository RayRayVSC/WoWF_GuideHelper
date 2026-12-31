"""Portal arrival steering and one-shot dispatch. No game input or city data."""
from pathlib import Path
import os
import subprocess

import pytest

import navdrive
import navstandtail as tail


def fake_driver():
    ex = navdrive.LiveExecutor({"exe":"nav_r33sel2.exe", "outdir":"logs"}, None, dry_run=True, mapid=1453)
    ex.keep_npc = "211033"
    return ex


def steps(ex, speed=9.1):
    tail.steer(ex, speed)
    return ex.walk_before_once + ["walk2:offline:20", "fullshot:test"]


@pytest.mark.parametrize("speed", [7.,9.1])
def test_valid(executor_tmp, speed):
    ex = fake_driver()
    base = ex.exe
    seq = steps(ex, speed)
    cmd = ex.command(seq)
    assert cmd[0] == tail.ARRIVAL_EXE and cmd[-1].count(tail.ARRIVAL_STEP) == 1
    assert ("navset:calmmaxyd:16" in cmd[-1]) == (speed == 9.1)
    assert cmd[-1].endswith("walk2:offline:20;fullshot:test")
    assert ex.exe == base and ex.command(["walk2:offline:20"])[0] == base
    assert ex.command(["hud"])[0] == base


@pytest.fixture
def executor_tmp(tmp_path,monkeypatch):
    p=tmp_path/"assembly.bin"
    p.write_bytes(b"simulator")
    monkeypatch.setattr(tail,"ARRIVAL_EXE",str(p))
    monkeypatch.setattr(tail,"ARRIVAL_SHA",tail.hashlib.sha256(p.read_bytes()).hexdigest())
    return p


@pytest.mark.parametrize("case", [
    "missing","different","wrong_map","other_npc","ghost","configured","no_walk","duplicate",
    "before","after","another","alone","no_marker","only_hud",
])
def test_fallback(executor_tmp, case):
    ex = fake_driver()
    seq = steps(ex)
    if case == "missing":
        executor_tmp.rename(executor_tmp.with_suffix(".other"))
    if case == "different":
        executor_tmp.write_bytes(b"mismatch")
    if case == "wrong_map":
        ex.mapid = 1455
    if case == "other_npc":
        ex.keep_npc = "270581"
    if case == "ghost":
        ex.ghost = True
    if case == "configured":
        ex.exe = "custom.exe"
    if case == "no_walk":
        seq[-2] = "face2:0"
    if case == "duplicate":
        seq.insert(0,tail.ARRIVAL_STEP)
    if case == "before":
        seq.insert(0,"hud")
    if case == "after":
        seq[-1] = "interact2"
    if case == "another":
        seq.append("walk2:second:10")
    if case == "alone":
        seq = [tail.ARRIVAL_STEP]
    if case == "no_marker":
        seq.remove(tail.ARRIVAL_STEP)
    if case == "only_hud":
        seq = ["hud"]
    saved = list(seq)
    cmd = ex.command(seq)
    assert seq == saved and cmd[0] == ex.exe and tail.ARRIVAL_STEP not in cmd[-1]


@pytest.mark.parametrize("speed", [None,4.,6.7,8.,9.2,12.,float("nan")])
def test_unsupported_speed(speed):
    ex=fake_driver()
    assert tail.ARRIVAL_STEP not in steps(ex,speed)


def test_next_walk_consumes_once(executor_tmp,monkeypatch):
    ex=fake_driver()
    sent=[]
    monkeypatch.setattr(ex,"_run",lambda seq,timeout:sent.append(ex.command(seq)) or "walk2 result=arrived\n")
    tail.steer(ex,9.1)
    ex.walk(str(executor_tmp),2)
    ex.walk(str(executor_tmp),2)
    assert sent[0][0]==tail.ARRIVAL_EXE and sent[1][0]==ex.exe
    assert tail.ARRIVAL_STEP in sent[0][-1] and tail.ARRIVAL_STEP not in sent[1][-1]


# Compile the math with a dedicated file-only Main. Never execute the
# shipping binary or create a live controller, input provider or HWND.
HARNESS = """
using System;
static partial class WowHelper
{
    static void Require(bool check,int n) { if(!check) throw new Exception(n.ToString()); }
    public static void ArrivalTests()
    {
        string[] text={"map 1453","scale 10 10","p 10 10 run","p 10.1 10 run narrow",
            "p 10.2 10 run narrow","p 10.3 10 run narrow","p 10.4 10 run narrow",
            "p 10.5 10 run narrow","p 10.6 10 run narrow stop tol=0.2"};
        NavRoute r=NavRoute.LoadLines(text,"offline");
        r.Prepare();
        Require(!NavAlignedArrival(r,0,100.7,100,0),1);
        TnCorridorAim=1; TnCalmTolNarrowYd=0.4;
        Require(NavAlignedArrival(r,0,100.7,100,0),2);
        Require(!NavAlignedArrival(r,0,100,100,0),3);
        Require(!NavAlignedArrival(r,0,100.7,100.2,0),4);
        Require(!NavAlignedArrival(r,0,100.7,100,2),5);
        Require(!NavAlignedArrival(r,0,100.7,100,180),6);
        Require(!NavAlignedArrival(r,0,100.7,100,double.NaN),7);
        Require(!NavAlignedArrival(r,1,100.7,100,0),8);
        Require(!NavAlignedArrival(r,0,101.1,100,0),9);
        r.Map=1455;
        Require(!NavAlignedArrival(r,0,100.7,100,0),10);
        r.Map=1453;
        double lo,hi;
        Require(NavBearingWindow(r,0,6,100,100,0,out lo,out hi),11);
        Require(Math.Abs(hi+lo)<0.000001 && Math.Abs(6*Math.Sin(hi*Math.PI/180)-0.35)<0.000001,12);
        Require(NavBearingWindow(r,0,6,100,100,359,out lo,out hi) && lo<0 && hi>0,13);
        Require(NavBearingWindow(r,0,6,100,100,10,out lo,out hi) && hi<0,14);
        Require(!NavBearingWindow(r,0,2,100,100,0,out lo,out hi),15);
        foreach(string flag in new string[]{"jump","door","explore","stop","curve","strafe","walk"})
        {
            text[4]="p 10.2 10 run narrow "+flag;
            r=NavRoute.LoadLines(text,"offline");
            r.Prepare();
            Require(!NavAlignedArrival(r,0,100.7,100,0),16);
            Require(!NavBearingWindow(r,0,6,100,100,0,out lo,out hi),17);
        }
        Console.WriteLine("arrival checks passed");
    }
}
class ArrivalCheck
{
    static void Main()
    {
        try { WowHelper.ArrivalTests(); }
        catch (Exception error) { Console.Error.WriteLine(error.Message); Environment.ExitCode=1; }
    }
}
"""


def test_heading_intersection_and_eligibility(tmp_path):
    root=Path(__file__).resolve().parents[1]
    src=tmp_path/"ArrivalCheck.cs"
    src.write_bytes(HARNESS.encode("ascii"))
    csc=Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    cmd=[str(csc),"/nologo","/optimize+","/platform:x64","/r:System.Drawing.dll","/main:ArrivalCheck",
         "/out:ArrivalCheck.exe",str(root/"WowHelper.cs"),str(root/"WowHelperNav.cs"),str(src)]
    subprocess.run(cmd,cwd=tmp_path,check=True,timeout=30)
    result=subprocess.run([str(tmp_path/"ArrivalCheck.exe")],cwd=tmp_path,timeout=15,capture_output=True)
    assert result.returncode==0, result.stderr
    assert result.stdout.strip()==b"arrival checks passed"
