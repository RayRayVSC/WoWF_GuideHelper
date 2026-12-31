"""The final stand distance must still be checked when F would be pressed."""
from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navdrive as nd

OFF = "navset:iakeymaxyd:0"


def executor(tmp_path, npc="2879", prefix=(OFF,)):
    cfg = {"exe": "fake.exe", "outdir": str(tmp_path), "prefix_steps": list(prefix)}
    ex = nd.LiveExecutor(cfg, lambda text: None, dry_run=True, mapid=1453)
    ex.keep_npc = npc
    ex.combatrun = True
    return ex


def last_limit(steps):
    return [float(s.split(":")[-1]) for s in steps if s.lower().startswith("navset:iakeymaxyd:")][-1]


@pytest.mark.parametrize("npc,bearing,learned", [
    ("2879", None, False), ("2879", 130., False), ("270581", 197., True), ("270581", None, False)])
@pytest.mark.parametrize("reach", [2.6, 4.5, 4.51, 5.8, 40.])
@pytest.mark.parametrize("prefix,cap", [((OFF,), 4.5), ((), 4.5),
    (("navset:iakeymaxyd:3.25",), 3.25), (("navset:iakeymaxyd:5",), 4.5)])
def test_final_gate_on_both_stand_executors(tmp_path, npc, bearing, learned, reach, prefix, cap):
    ex = executor(tmp_path, npc, prefix)
    ex.softtalk(npc, bearing, (67.32, 36.81), reach, learned)
    exe, _, text = ex.commands[-1]
    assert Path(exe).name == ("fyrenz_heading_1211.exe" if learned else "fake.exe")
    steps = text.split(";")
    stand = steps[-1].split(":")
    assert stand[:4] == ["standtalk", npc, "67.3200", "36.8100"]
    assert stand[6:] == (["off", "0", "197"] if learned else ["off", "0"])
    assert float(stand[4]) == min(4.5, reach)
    assert last_limit(steps) == min(cap, reach)
    assert ex.prefix == list(prefix)
    assert ex.step_list(["hud"]) == list(prefix) + ["navset:combatrun:1", "hud"]


@pytest.mark.parametrize("smaller", [False, True])
@pytest.mark.parametrize("limit", [2.5, 4.5, 5.3])
def test_stepping_fallback_cannot_raise_limit(tmp_path, smaller, limit):
    prefix = ("navset:iakeymaxyd:3.25",) if smaller else (OFF,)
    ex = executor(tmp_path, prefix=prefix)
    ex.interact("2879", 67.32, 36.81, sight=0, noclick=True, keymax_yd=limit)
    steps = ex.commands[-1][-1].split(";")
    assert last_limit(steps) == min(3.25 if smaller else 4.5, limit)
    assert "navset:iaclickyd:-1" in steps
    assert steps[-1].startswith("interact2:2879:67.3200:36.8100:keep:")


@pytest.mark.parametrize("keep", [None,"270581"])
def test_other_npc_and_batch_unchanged(tmp_path, keep):
    ex = executor(tmp_path, keep)
    ex.softtalk("2879", None, (67.32, 36.81), 5.8)
    assert ex.commands[-1][-1].split(";") == [OFF,"navset:combatrun:1","softwait:2879:1"]
    ex.interact("2879", 67.32, 36.81, keymax_yd=5.3)
    assert last_limit(ex.commands[-1][-1].split(";")) == 5.3


def test_kept_window_still_blocks_all_following_presses(tmp_path):
    ex = executor(tmp_path)
    ex.keep_seen(dict(result="window",npc="2879",closed="-"))
    with pytest.raises(nd.Stopped):
        ex.softtalk("2879", None, (67.32,36.81), 4.5)
    assert not ex.commands


def test_blind_marker_and_stop_priority(tmp_path):
    ex = executor(tmp_path)
    ex.blind_here = str(tmp_path)
    (tmp_path/nd.BLIND_FLAG_NAME).write_bytes(b"offline\n")
    with pytest.raises(nd.HardStop, match="blindgap"):
        ex.blind_guard(ex.step_list(["standtalk:2879:67.3200:36.8100:4.5:1:off:0"]))
    def cancel(*args):
        raise nd.Stopped("cancelled by test")
    ex.menu_stop = type("Stop", (), {"check": cancel})()
    with pytest.raises(nd.Stopped, match="cancelled"):
        ex.softtalk("2879", None, (67.32,36.81), 4.5)
    assert not ex.commands
