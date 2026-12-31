from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navdrive
import navmap


@pytest.mark.parametrize("map_id,npc,keep,learned,new", [
    (1453, 270581, True, True, True),
    (1453, 270581, True, False, False),
    (1453, 270581, False, True, False),
    (1453, 211033, True, True, False),
    (1455, 270581, True, True, False),
])
def test_actual_command_preserves_range_and_orientation(tmp_path, map_id, npc, keep, learned, new):
    ex = navdrive.LiveExecutor({"exe": "ordinary.exe", "outdir": str(tmp_path)}, lambda msg: None,
                               dry_run=True, mapid=map_id)
    ex.keep_npc = str(npc) if keep else None
    result = ex.softtalk(npc, bearing=197.4, keep_xy=(48.1460, 84.5888), keep_maxyd=4.5,
                         learned_window_face=learned)
    cmd = ex.commands[-1]
    if new:
        assert Path(cmd[0]).name == "fyrenz_heading_1211.exe"
        assert result["steps"] == "standtalk:270581:48.1460:84.5888:4.5:2:off:0:197"
    else:
        assert Path(cmd[0]).name == "ordinary.exe"
        assert result["steps"].startswith("face2:197:5;")


@pytest.mark.parametrize("offset,method,result,expected", [
    (0.0, "key", "window", True),
    (0.0, "click", "window", False),
    (0.0, "key", "silent", False),
    (2.0, "key", "window", False),
])
def test_driver_uses_only_a_proven_key_bearing_at_this_stand(tmp_path, offset, method, result, expected):
    calls = []
    def softtalk(npc, bearing, **kwargs):
        calls.append(kwargs)
        return {"result": "timeout"}
    m = navmap.NavMap(1453, mapdir=str(tmp_path), scale=(17.7, 11.8))
    ex = SimpleNamespace(supports_stand_bearing=True, keep_npc="270581", softtalk=softtalk)
    drv = navdrive.Driver(m, ex, lambda msg: None, {})
    drv.pos = 48.1128, 84.7244, 231.0
    drv.last_hud = {"soft": "0"}
    drv.refresh_pos = lambda *a: drv.pos
    drv.talk_trust = lambda *a: (48.1460, 84.5888, "classic-db test")
    lb = dict(x=48.1096+offset, y=84.7192, bearing=197.4, why="fixture", method=method, result=result)
    drv.stand_talk({"npc_id": "270581"}, (48.1460, 84.5888), "test", lb=lb)
    assert len(calls) == 1 and bool(calls[0].get("learned_window_face")) == expected
