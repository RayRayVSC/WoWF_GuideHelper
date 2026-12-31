"""Offline stand tests. The command recorder has no real transport."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navdrive
import navmap

NPC = "270581"
A = (48.1096,84.7192,197.4)
B = (48.1460,84.5888,108.6)
POINT = (47.96,84.60)
HEADER = ["t","session","npc_id","result","x","y","est","line"]


def visit(position, replace=None):
    x,y,b = position
    line = ("interact2 result=window npc=270581 win=0x0020 itype=3 stand=%.4f,%.4f,%.1f "
            "how=key presses=1 clicks=0 wrong=0 closed=- target=270581 soft_err=0" % (x,y,b))
    if replace:
        line = line.replace(*replace)
    return ["2026-12-11 12:41:31","replay",NPC,"window",x,y,"47.96,84.60",line]


def replay(tmp_path, rows, start, after, soft="0"):
    m = navmap.NavMap(1453, mapdir=str(tmp_path), scale=(17.7,11.8))
    navmap.write_tsv(m.path("visits.tsv"),HEADER,rows)
    ex = navdrive.LiveExecutor({"exe":"sim.exe","outdir":str(tmp_path)}, lambda msg:None,dry_run=True,mapid=1453)
    ex.keep_npc = NPC
    d = navdrive.Driver(m,ex,lambda msg:None,{})
    d.pos = start
    d.last_hud = {"soft":"0"}
    d.talk_trust = lambda *args: (*POINT,"classic-db test")
    def refresh(*args):
        d.pos = after
        d.last_hud = {"soft":soft}
    d.refresh_pos = refresh
    lb = d.learned_bearing(NPC,start[:2])
    d.stand_talk({"npc_id":NPC},POINT,"visit",lb=lb,named_label=True)
    assert len(ex.commands) == 1
    return Path(ex.commands[0][0]).name, ex.commands[0][-1].split(";")[-1]


def test_arrival_moves_to_another_proven_stand(tmp_path):
    name,step = replay(tmp_path,[visit(B),visit(A)],A,B)
    assert name == "fyrenz_heading_1211.exe" and step.endswith(":off:0:109")


def test_old_stand_no_longer_in_range(tmp_path):
    name,step = replay(tmp_path,[visit(A)],A,B)
    assert name == "sim.exe" and step.endswith(":off:0")


def test_refresh_moves_into_previously_distant_stand(tmp_path):
    name,step = replay(tmp_path,[visit(A)],B,A)
    assert name == "fyrenz_heading_1211.exe" and step.endswith(":off:0:197")


def test_stand_only_visible_in_final_frame(tmp_path):
    name,step = replay(tmp_path,[visit(A)],(47.8540,84.60,33.0),A)
    assert name == "fyrenz_heading_1211.exe" and step.endswith(":off:0:197")


@pytest.mark.parametrize("change",[
    ("presses=1","presses=2"),("presses=1","presses=0"),("presses=1",""),
    ("npc=270581","npc=123"),("wrong=0","wrong=1"),("clicks=0","clicks=1"),
    ("wrong=0","wrong=0 wrong_npc=123"),("target=270581","target=999"),
    ("soft_err=0","soft_err=0 err858=1"),("soft_err=0","soft_err=0 win0=1"),
    ("301.0","361.0"),("301.0","301.0,302.0"),("301.0",",301.0"),
    ("how=key","how=click"),("soft_err=0","soft_err=858"),("301.0","nan")
])
def test_failed_or_ambiguous_history_does_not_mask_a_clean_key(tmp_path,change):
    recent = (A[0],A[1],301.)
    name,step = replay(tmp_path,[visit(A),visit(recent,change)],A,A)
    assert name == "fyrenz_heading_1211.exe" and step.endswith(":off:0:197")


def test_success_with_two_keys_is_not_a_one_key_direction(tmp_path):
    name,step = replay(tmp_path,[visit(A,("presses=1","presses=2"))],A,A)
    assert name == "sim.exe" and step.endswith(":off:0")


def test_soft_target_on_fresh_frame_needs_no_turn(tmp_path):
    name,step = replay(tmp_path,[visit(A)],A,B,NPC)
    assert name == "sim.exe" and step.endswith(":1:off:0")


@pytest.mark.parametrize("step",["standtalk:270581:47.96:84.60:4.5:1:off:0",
                                  "standtalk:270581:47.96:84.60:4.5:2:off:0:197"])
def test_standtalk_alone_obeys_the_same_stop_marker(tmp_path,step):
    ex = navdrive.LiveExecutor({"exe":"sim.exe","outdir":str(tmp_path)}, lambda msg:None,dry_run=True,mapid=1453)
    ex.blind_here = str(tmp_path)
    (tmp_path/navdrive.BLIND_FLAG_NAME).write_bytes(b"offline test\n")
    ex.blind_guard(["hud"])
    with pytest.raises(navdrive.HardStop,match="blindgap"):
        ex.blind_guard([step])
