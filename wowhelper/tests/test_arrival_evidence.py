"""Replay parsed executor output through the arrival and already-soft-target branches."""
from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navdrive
import navmap

ONE = ("interact2 result=window npc=270581 win=0x0020 itype=3 stand=48.1076,84.7176,218.2 steps=0 "
       "how=key presses=1 clicks=0 wrong=0 closed=- target=270581 pos=48.1076,84.7176 src=soft_softwait")
TWO = ("interact2 result=window npc=9984 win=0x2000 itype=22 stand=69.2400,84.0288,278.4 steps=0 "
       "how=key presses=2 clicks=0 wrong=0 closed=- target=9984 pos=69.2400,84.0288 src=soft_softwait")
ZERO = ("interact2 result=window npc=1246 win=0x0020 itype=3 stand=66.6164,55.4484,149.0 steps=0 "
        "how=open presses=0 clicks=0 wrong=0 closed=1 target=1246 pos=66.6164,55.4484")
LABEL = ("selectlabel result=window npc=270581 target=270581 mo=0 x=1018 y=694 hovers=1 "
         "clicks=1 cands=2 ms=1002 why=verified_window score=0.697 window_npc=270581")


def drive(tmp_path, line, branch, selection=None, batch=False):
    npc = navmap.parse_result_line(line)["npc"]
    records, events = [], []
    sim = navdrive.LiveExecutor({"exe":"offline.exe","outdir":str(tmp_path)}, records.append, dry_run=True, mapid=1453)
    sim.keep_npc = None if batch else npc
    outputs = iter(["softwait result=timeout npc=- waited_ms=1000 soft_ids=- ialog_n=0"] if selection else [line])
    def run(steps, timeout):
        events.append("softtalk")
        return next(outputs)
    sim._run = run
    sim.keep_seen = lambda res: None
    sim.labelprobe = lambda *a: pytest.fail("unexpected fallback")
    def select(nid):
        events.append("selectlabel")
        return navmap.parse_result_line(selection)
    def close(*a, **kw):
        events.append("close")
        return navmap.parse_result_line(line)
    sim.selectlabel, sim.interact = select, close
    m = navmap.NavMap(1453, mapdir=str(tmp_path / "map"), scale=(17.7,11.8))
    d = navdrive.Driver(m, sim, records.append, {})
    x, y, facing = map(float, navmap.parse_result_line(line)["stand"].split(","))
    d.pos = x, y, facing
    d.refresh_pos = lambda why: d.pos
    d.talk_trust = lambda *args: (x, y, "classic-db test")
    d.last_hud = {"soft":npc}
    target = {"npc_id":npc}
    result = (d.stand_talk(target, (x,y), "visit", named_label=bool(selection)) if branch == "stand" else
              d.talk_probe(target, (x,y), "visit", "arrival"))
    rows = navmap.read_tsv(m.path("visits.tsv"))
    return result, events, rows, records, d.learned_bearing(npc, (x,y))


@pytest.mark.parametrize("branch", ["stand", "soft"])
@pytest.mark.parametrize("line,expected,count,method", [
    (ONE, "1 interact key press in this step", 1, "key"),
    (TWO, "2 interact key presses in this step", 2, "key"),
    (ZERO,"already open (0 interact key presses in this step", 0, "open"),
    (ONE.replace("presses=1 ", ""), "interact key count unavailable", None, "key"),
    (ONE.replace("presses=1", "presses=-"), "interact key count unavailable", None, "key"),
    (ONE.replace("how=key presses=1 clicks=0", "how=click presses=1 clicks=1"),
     "1 interact key press, 1 click", 1, "click"),
])
def test_interaction_summary(tmp_path, branch, line, expected, count, method):
    result, events, rows, logs, bearing = drive(tmp_path, line, branch)
    assert result[:2] == ("visited","window") and expected in result[2]
    assert events == ["softtalk"] and rows[0]["line"] == line
    assert bearing["method"] == method and bearing["result"] == "window"
    if branch == "stand":
        assert any(s.startswith("softwait_press ") for s in logs) == bool(count)


@pytest.mark.parametrize("batch", [False, True])
def test_direct_label_open_keeps_its_own_evidence(tmp_path, batch):
    # Even if the separate batch close reports an existing window / a facing, it did not cause the original opening.
    closing = ONE.replace("how=key presses=1", "how=open presses=0").replace("closed=-", "closed=1")
    result, events, rows, logs, bearing = drive(tmp_path, closing, "stand", selection=LABEL, batch=batch)
    assert result[:2] == ("visited","window") and "1 click, 0 interact key presses to open" in result[2]
    assert events == ["softtalk","selectlabel"] + (["close"] if batch else [])
    assert rows[0]["line"] == LABEL and bearing is None
    assert not any(s.startswith("softwait_press ") for s in logs)
