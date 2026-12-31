"""Offline regression tests for Round 10 (queued-start expiration, game-closed void, nav_stop.flag).

Reproduces the 2026-12-04 06:30 -> 2026-12-07 15:25 (57-hour delayed auto-start) safety bug with a
fake clock and verifies all queued-wait paths void cleanly without launching a walk.

Pure ASCII, LF, no tabs. Strictly offline.
"""
import os
from pathlib import Path
import shutil
import sys

TESTS_DIR = Path(__file__).resolve().parent
WOWHELPER_DIR = TESTS_DIR.parent
if str(WOWHELPER_DIR) not in sys.path:
    sys.path.insert(0, str(WOWHELPER_DIR))

import navmenu as nm  # noqa: E402
import navmenu_test as nt  # noqa: E402


WOW_PROCS = [("WowClassic.exe", "WowClassic.exe")]


def test_r10_bg_wait_expires_after_5_min_fake_clock():
    """Queued start waiting for previous walk's background map build expires after QUEUE_WAIT_MAX_S."""
    root, paths = nt.make_fixture()
    try:
        clk = {"t": 1700000000.0}
        L = nt.U6eLauncher(paths, [nt._u6e_visit_spec("1002", idle=200), nt._u6e_go_full("62.1", "32.2")])
        m, buf, T = nt.make_menu(paths, ["y", "ENTER", "y"], live=True, launcher=L, proc_lister=lambda: list(WOW_PROCS))
        m.clock = lambda: clk["t"]
        m.sleep = lambda s: clk.__setitem__("t", clk["t"] + 30.0)
        n = nt._npc_of(m, 1002)
        m.confirm_and_run(n, "visit")
        assert len(L.calls) == 1 and getattr(m, "_bg_walk", None) is not None

        res = m.confirm_and_run(n, "go")
        out = buf.getvalue()
        assert res is None
        assert len(L.calls) == 1, "expired queued walk must NOT start"
        assert T("queue_wait_expired", mins=5) in out
        assert m.flash == T("queue_wait_expired", mins=5)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_r10_bg_wait_voids_when_game_closes_and_reopens_57h_later():
    """Exact 57-hour replay: queue -> WoW closes -> 57h later WoW returns -> never auto-starts."""
    root, paths = nt.make_fixture()
    try:
        clk = {"t": 1700000000.0}
        game = {"open": True}
        L = nt.U6eLauncher(paths, [nt._u6e_visit_spec("1002", idle=200), nt._u6e_go_full("62.1", "32.2")])

        m, buf, T = nt.make_menu(paths, ["y", "ENTER", "y"], live=True, launcher=L, proc_lister=lambda: [])
        m.game_checker = lambda: game["open"]
        m.clock = lambda: clk["t"]

        def fake_sleep(s):
            clk["t"] += 6.0
            if getattr(m, "_bg_waited", False) and game["open"]:
                game["open"] = False  # owner closes WoW while queued walk waits in _bg_wait

        m.sleep = fake_sleep
        n = nt._npc_of(m, 1002)
        m.confirm_and_run(n, "visit")
        assert len(L.calls) == 1 and getattr(m, "_bg_walk", None) is not None

        res = m.confirm_and_run(n, "go")
        out = buf.getvalue()
        assert res is None
        assert len(L.calls) == 1, "queued walk must void as soon as WoW closes"
        assert T("queue_wait_game_gone") in out
        assert m.flash == T("queue_wait_game_gone")

        # 57 hours later WoW reopens: nothing automatically fires
        clk["t"] += 57 * 3600.0
        game["open"] = True
        assert len(L.calls) == 1
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_r10_bg_wait_post_unreadable_strip_voids_start():
    """If the previous walk finishes while the game strip is unreadable, _live_gate voids the queued start."""
    root, paths = nt.make_fixture()
    try:
        L = nt.U6eLauncher(paths, [nt._u6e_visit_spec("1002", idle=4), nt._u6e_go_full("62.1", "32.2")])
        # First call during confirmation returns busy (handled by check_life); after _bg_wait returns unreadable ({})
        m, buf, T = nt.make_menu(paths, ["y", "ENTER", "y", "ENTER"], live=True, launcher=L, proc_lister=lambda: [])
        m.pos_reader = lambda: {}
        n = nt._npc_of(m, 1002)
        m.confirm_and_run(n, "visit")
        assert len(L.calls) == 1 and getattr(m, "_bg_walk", None) is not None

        res = m.confirm_and_run(n, "go")
        out = buf.getvalue()
        assert res is None
        assert len(L.calls) == 1, "unreadable strip after queued wait must void start"
        assert T("queue_wait_game_gone") in out
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_r10_busy_wait_expires_and_voids_on_game_close():
    """_busy_wait voids on both 5-min expiry and WoW exit."""
    root, paths = nt.make_fixture()
    try:
        walker = [("bash.exe", "bash /e/x/wowhelper/navgo.sh a.txt go 1 2")]

        # 1. Timeout after 5 minutes
        clk1 = {"t": 1700000000.0}
        m1, buf1, T1 = nt.make_menu(paths, ["x"] * 20, live=True, proc_lister=lambda: list(walker))
        m1.clock = lambda: clk1["t"]
        m1.sleep = lambda s: clk1.__setitem__("t", clk1["t"] + 60.0)
        assert m1._busy_wait() is None
        assert m1.flash == T1("queue_wait_expired", mins=5)

        # 2. WoW closes while waiting for another program
        clk2 = {"t": 1700000000.0}
        game2 = {"open": True}

        m2, buf2, T2 = nt.make_menu(paths, ["x"] * 20, live=True, proc_lister=lambda: list(walker))
        m2.game_checker = lambda: game2["open"]
        m2.clock = lambda: clk2["t"]

        def sleep2(s):
            clk2["t"] += 6.0
            game2["open"] = False

        m2.sleep = sleep2
        assert m2._busy_wait() is None
        assert m2.flash == T2("queue_wait_game_gone")
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_r10_idle_confirmation_screen_expires_after_57h_or_game_close():
    """A confirmation screen left open for > 5 min (or across game close) voids on Enter."""
    root, paths = nt.make_fixture()
    try:
        # 1. Idle 57 hours on confirmation screen before Enter
        clk = {"t": 1700000000.0}
        hl = nt.UI6DLauncher(paths, logs=[nt.UI6D_VISIT_OK])
        m, buf, T = nt._int4_menu(paths, ["ENTER", "ENTER"], launcher=hl, reader=nt._int4_reader([nt.I6B_STREET]))
        m.clock = lambda: clk["t"]
        orig_rc = m.read_confirm

        def slow_confirm():
            ok = orig_rc()
            clk["t"] += 57 * 3600.0
            return ok

        m.read_confirm = slow_confirm
        assert m.confirm_and_run(nt._npc_of(m, 1002), "visit") is None
        assert hl.calls == []
        assert T("queue_confirm_expired") in buf.getvalue()

        # 2. WoW closes while confirmation screen sits open
        game = {"open": True}
        hl2 = nt.UI6DLauncher(paths, logs=[nt.UI6D_VISIT_OK])
        m2, buf2, T2 = nt._int4_menu(
            paths, ["ENTER", "ENTER"], launcher=hl2, reader=nt._int4_reader([nt.I6B_STREET]),
            procs=lambda: [],
        )
        m2.game_checker = lambda: game["open"]
        orig_rc2 = m2.read_confirm

        def close_game_confirm():
            ok = orig_rc2()
            game["open"] = False
            return ok

        m2.read_confirm = close_game_confirm
        assert m2.confirm_and_run(nt._npc_of(m2, 1002), "visit") is None
        assert hl2.calls == []
        assert T2("queue_wait_game_gone") in buf2.getvalue()
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_r10_capwait_voids_when_game_closes():
    """Capture-rate wait voids immediately when WoW closes instead of retrying later."""
    root, paths = nt.make_fixture()
    try:
        clock = nt._I7bClock()
        game = {"open": True}
        L = nt.I7bCapLauncher(paths, [("refuse", "11.7"), ("log", nt.UI6D_VISIT_OK)], clock)
        m, buf, T, clock = nt._i7b_menu(
            paths, ["y", "ENTER", "ENTER"], L, clock=clock,
            procs=lambda: [],
        )
        m.game_checker = lambda: game["open"]

        def hook(c):
            if c.sleeps == 12:
                game["open"] = False

        clock.hook = hook
        m.confirm_and_run(nt._npc_of(m, 1002), "visit")
        out = buf.getvalue()
        assert len(L.calls) == 1, L.calls
        assert T("queue_wait_game_gone") in out, out[-1200:]
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_r10_short_bg_wait_still_starts_normally():
    """Normal quick queued start (< 5 min, WoW open, strip readable) still proceeds automatically."""
    root, paths = nt.make_fixture()
    try:
        clk = {"t": 1700000000.0}
        L = nt.U6eLauncher(paths, [nt._u6e_visit_spec("1002", idle=4), nt._u6e_go_full("62.1", "32.2")])
        m, buf, T = nt.make_menu(paths, ["y", "ENTER", "y", "ENTER"], live=True, launcher=L, proc_lister=lambda: list(WOW_PROCS))
        m.pos_reader = nt._int4_reader([nt.I6B_STREET])
        m.clock = lambda: clk["t"]
        m.sleep = lambda s: clk.__setitem__("t", clk["t"] + 1.0)
        n = nt._npc_of(m, 1002)
        m.confirm_and_run(n, "visit")
        row = m.confirm_and_run(n, "go")
        assert row is not None and len(L.calls) == 2
        assert T("ui6e_wait_done") in buf.getvalue()
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_r10_navgo_and_navgo_wait_guard_clauses():
    """Verify navgo.sh and navgo_wait.sh contain the Round 10 nav_stop.flag and no-hud guards."""
    navgo = (WOWHELPER_DIR / "navgo.sh").read_text(encoding="ascii")
    assert "REC_FLAG_MADE=0" in navgo
    assert "trap '_cleanup_rec_flag; close_probe; finish_prepare' EXIT" in navgo
    assert "trap '_cleanup_rec_flag; exit 130' INT" in navgo
    assert "trap '_cleanup_rec_flag; exit 143' TERM" in navgo
    assert 'if [ -f "$STOPF" ]; then' in navgo
    assert 'campaign stopped:' in navgo

    wait_sh = (WOWHELPER_DIR / "navgo_wait.sh").read_text(encoding="ascii")
    assert "nohud=0" in wait_sh
    assert "nohud -ge 3" in wait_sh
