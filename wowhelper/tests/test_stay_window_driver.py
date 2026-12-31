"""Offline tests for stay_window integration in navdrive.py, hand_1126 scripts, and navmenu.py."""
import os
import sys
import pytest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
WOWHELPER_DIR = os.path.dirname(TESTS_DIR)
if WOWHELPER_DIR not in sys.path:
    sys.path.insert(0, WOWHELPER_DIR)

import navdrive as nd  # noqa: E402
import navmenu as nm  # noqa: E402


class _MiniExec(nd.LiveExecutor):
    """LiveExecutor subclass that captures step lists and replays canned outputs without subprocesses."""

    def __init__(self, tmpdir, replies=None):
        cfg = {
            "exe": "stub_nav_test.exe",
            "prefix_steps": ["navset:map:1453"],
            "outdir": str(tmpdir),
        }
        super().__init__(cfg, dry_run=False, log=self._rec_log)
        self.logs = []
        self.seen_steps = []
        self._replies = list(replies or [])

    def _rec_log(self, msg):
        self.logs.append(msg)

    def _run_once(self, cmd, shown, timeout):
        self.seen_steps.append(cmd[2])
        return self._replies.pop(0) if self._replies else ""


def test_keep_guard_blocks_send_after_kept_allows_readonly(tmp_path):
    ex = _MiniExec(tmp_path, replies=[
        "interact2 result=window npc=12336 closed=- pos=50.0,50.0",
        "hud x=50.0 y=50.0 facing=0 map=1453",
    ])
    ex.keep_npc = "12336"
    res = ex.interact("12336", 50.0, 50.0, mode="close")
    assert res["result"] == "window"
    assert "interact2:12336:50.0000:50.0000:keep" in ex.seen_steps[0]
    assert ex.kept is not None

    # Read-only steps still run after window is kept
    ex.hud()
    assert len(ex.seen_steps) == 2

    # Any sending step in KEEP_SEND_STEPS is refused with Stopped before running
    for step in ("walkmode:run", "face2:90:5", "standtalk:12336:50:50:4.5:2:off:0", "walk2:r.txt:30", "key:esc"):
        with pytest.raises(nd.Stopped):
            ex._run([step], 10)
    assert len(ex.seen_steps) == 2


def test_keep_interact_only_changes_mode_for_keep_npc(tmp_path):
    ex = _MiniExec(tmp_path, replies=[
        "interact2 result=wrongwindow npc=9999 closed=1 pos=50.0,50.0",
        "interact2 result=window npc=9999 closed=- pos=50.0,50.0",
    ])
    ex.keep_npc = "12336"
    ex.interact("9999", 50.0, 50.0, mode="close")
    assert "interact2:9999:50.0000:50.0000:close" in ex.seen_steps[0]
    assert ex.kept is None

    # Even if another NPC reports closed=-, keep_seen ignores it
    ex.interact("9999", 50.0, 50.0, mode="keep")
    assert ex.kept is None


def test_keep_softtalk_uses_standtalk_close_0_and_latches(tmp_path):
    ex = _MiniExec(tmp_path, replies=[
        "face2 result=ok\ninteract2 result=window npc=12336 closed=0 pos=50.0,50.0",
    ])
    ex.keep_npc = "12336"
    d = ex.softtalk("12336", bearing=180.0, keep_xy=(50.1, 50.2), keep_maxyd=4.5)
    assert d["result"] == "window"
    assert "face2:180:5;standtalk:12336:50.1000:50.2000:4.5:2:off:0" in ex.seen_steps[0]
    assert ex.kept is not None


def test_keep_softtalk_parses_standtalk_early_abort(tmp_path):
    ex = _MiniExec(tmp_path, replies=[
        "face2 result=ok\nstandtalk result=stand_far d=9.2",
    ])
    ex.keep_npc = "12336"
    d = ex.softtalk("12336", bearing=45.0, keep_xy=(50.1, 50.2), keep_maxyd=4.5)
    assert d["result"] == "stand_far"
    assert ex.kept is None


def test_keep_labelprobe_mode_per_npc(tmp_path):
    ex = _MiniExec(tmp_path, replies=[
        "interact2 result=silent how=click npc=12336 closed=-",
        "interact2 result=silent how=click npc=7777 closed=-",
    ])
    ex.keep_npc = "12336"
    ex.labelprobe("12336", 50.0, 50.0, clicks=1)
    assert "interact2:12336:50.0000:50.0000:keep:0:" in ex.seen_steps[0]
    ex.labelprobe("7777", 50.0, 50.0, clicks=1)
    assert "interact2:7777:50.0000:50.0000:close:0:" in ex.seen_steps[1]


def test_campaign_end_skips_walkmode_when_kept():
    with open(os.path.join(WOWHELPER_DIR, "navdrive.py"), encoding="ascii") as f:
        src = f.read()
    i = src.find('kept_ = getattr(self.ex, "kept", None)')
    j = src.find('self.restore_run("end of the campaign"', i)
    assert i > 0 and j > i
    snippet = src[i:j]
    assert "sent_ok = True" in snippet
    assert "_run(" not in snippet


def test_navmenu_keep_supported_on_installed_files(monkeypatch):
    # the scripts are asked, not whether somebody has compiled the executor yet
    monkeypatch.setattr(nm.navhome, "program", lambda name, folder=None, say=None: name)
    paths = nm.Paths(WOWHELPER_DIR)
    rt_script = "hand_1126/routes/talk_14394.sh"
    assert os.path.isfile(os.path.join(WOWHELPER_DIR, rt_script))

    class _StubData:
        config = {}

        def hand_route(self, n):
            return {"script": rt_script}

    menu = nm.Menu(_StubData(), None, None, live=True, paths=paths)
    dummy = type("Npc", (), {"npc_id": "14394", "name": "Mattingly", "state": "visited"})()
    assert menu.keep_supported("visit", dummy) is True
    assert menu.keep_supported(nm.MESH_ROUTE_ACTION, dummy) is True
    assert menu.keep_supported(nm.SEEK_ACTION, dummy) is True
    assert menu.keep_hsh_ok(need_keeptalk=True) is True
    assert menu.keep_supported("hand", dummy) is True
