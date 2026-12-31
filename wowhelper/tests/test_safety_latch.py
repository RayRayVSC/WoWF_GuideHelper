"""Unit tests for wowhelper/safety_latch.py (live_only, position_latch, hard_latch, CLI)."""
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
WOWHELPER = HERE.parent
if str(WOWHELPER) not in sys.path:
    sys.path.insert(0, str(WOWHELPER))

import safety_latch as sl


def test_live_only_stops_never_write_latch_but_record_audit(tmp_path):
    for code in ("dead", "combat", "on_taxi", "chatfocus", "hudlost", "mapchange", "wrongchar"):
        res = sl.record_hard_stop(code, "live state " + code, map_id=1453, pos=(60.0, 70.0),
                                  logs_dir=tmp_path, now=1000.0, detect_wow_pid=False)
        assert res["policy"] == sl.POLICY_LIVE_ONLY
        assert res["latched"] is False
    assert not (tmp_path / sl.LATCH_FILE).exists()
    ev = sl.evaluate(mode="batch", map_id=1453, pos=(60.0, 70.0), logs_dir=tmp_path, now=1001.0)
    assert ev["blocked"] is False
    audit_lines = (tmp_path / sl.AUDIT_FILE).read_text(encoding="utf-8").splitlines()
    assert len(audit_lines) == 8  # header + 7 events


def test_position_latch_blocks_at_same_spot_and_auto_clears_on_move_map_ttl(tmp_path):
    rec = sl.record_hard_stop("level_unknown", "mage tower multi-floor", map_id=1453,
                              pos=(49.1236, 84.4300), logs_dir=tmp_path, now=1000.0,
                              detect_wow_pid=False)
    assert rec["policy"] == sl.POLICY_POSITION and rec["latched"] is True

    # Same spot -> blocked
    ev1 = sl.evaluate(mode="interactive", map_id=1453, pos=(49.1300, 84.4300),
                      logs_dir=tmp_path, now=1030.0)
    assert ev1["blocked"] is True and ev1["reason"] == sl.POLICY_POSITION

    # Moved >= 5 yd away -> auto-cleared!
    ev2 = sl.evaluate(mode="interactive", map_id=1453, pos=(49.5000, 84.4300),
                      logs_dir=tmp_path, now=1040.0)
    assert ev2["blocked"] is False and ev2["auto_cleared"].startswith("moved_")
    assert not (tmp_path / sl.LATCH_FILE).exists()

    # Map changed -> auto-cleared!
    sl.record_hard_stop("off_graph", "boxed in", map_id=1453, pos=(50.0, 50.0),
                        logs_dir=tmp_path, now=2000.0, detect_wow_pid=False)
    ev3 = sl.evaluate(mode="interactive", map_id=1455, pos=(50.0, 50.0),
                      logs_dir=tmp_path, now=2010.0)
    assert ev3["blocked"] is False and "map_changed" in ev3["auto_cleared"]

    # TTL expired (> 900s) -> auto-cleared!
    sl.record_hard_stop("off_graph", "boxed in", map_id=1453, pos=(50.0, 50.0),
                        logs_dir=tmp_path, now=3000.0, detect_wow_pid=False)
    ev4 = sl.evaluate(mode="batch", map_id=1453, pos=(50.0, 50.0),
                      logs_dir=tmp_path, now=3950.0)
    assert ev4["blocked"] is False and "ttl_expired" in ev4["auto_cleared"]


def test_hard_latch_blindgap_and_legacy_blind_flag(tmp_path):
    # Legacy executor nav_blind.flag always blocks until explicitly cleared
    bf = tmp_path / sl.BLIND_FLAG_FILE
    bf.write_text("blindgap walk2 capture dropped\n", encoding="ascii")
    ev = sl.evaluate(mode="interactive", map_id=1453, pos=(80.0, 80.0),
                     logs_dir=tmp_path, now=999999.0)
    assert ev["blocked"] is True and ev["reason"] == "legacy_blind_flag"
    sl.clear(logs_dir=tmp_path, include_blind_flag=True)
    assert not bf.exists()

    # Recorded blindgap hard_latch does NOT auto-expire by TTL or movement
    sl.record_hard_stop("blindgap", "capture dropped", map_id=1453, pos=(50.0, 50.0),
                        logs_dir=tmp_path, now=1000.0, wow_pid=999999, detect_wow_pid=False)
    ev2 = sl.evaluate(mode="interactive", map_id=1455, pos=(80.0, 80.0),
                      logs_dir=tmp_path, now=100000.0, proc_alive_fn=lambda pid: False)
    assert ev2["blocked"] is True and ev2["reason"] == sl.POLICY_HARD
    sl.clear(logs_dir=tmp_path)
    assert sl.evaluate(logs_dir=tmp_path)["blocked"] is False


def test_wow_restart_auto_clears_non_blindgap_latch(tmp_path):
    sl.record_hard_stop("level_unknown", "stuck", map_id=1453, pos=(49.1, 84.4),
                        logs_dir=tmp_path, now=1000.0, wow_pid=4242, detect_wow_pid=False)
    ev_alive = sl.evaluate(logs_dir=tmp_path, map_id=1453, pos=(49.1, 84.4),
                           now=1020.0, proc_alive_fn=lambda pid: pid == 4242)
    assert ev_alive["blocked"] is True
    ev_dead = sl.evaluate(logs_dir=tmp_path, map_id=1453, pos=(49.1, 84.4),
                          now=1025.0, proc_alive_fn=lambda pid: False)
    assert ev_dead["blocked"] is False and ev_dead["auto_cleared"] == "wow_restarted"


def test_append_note_and_migrate_legacy_human_needed(tmp_path):
    sl.record_hard_stop("off_graph", "stuck", map_id=1453, pos=(60.0, 60.0),
                        logs_dir=tmp_path, now=1000.0, detect_wow_pid=False)
    assert sl.append_note("may be left in WALK mode", logs_dir=tmp_path, now=1001.0) is True
    active = sl.read_active(logs_dir=tmp_path)
    assert active["notes"] == ["may be left in WALK mode"]

    nav_dir = tmp_path / "1453"
    nav_dir.mkdir()
    hn = nav_dir / "HUMAN_NEEDED.txt"
    hn.write_text("2026-12-07 18:11:32\nHARD STOP (level_unknown): test\n", encoding="utf-8")
    assert sl.migrate_legacy_human_needed(nav_dir, logs_dir=tmp_path) is True
    assert not hn.exists()
    assert "legacy_human_needed" in (tmp_path / sl.AUDIT_FILE).read_text(encoding="utf-8")


def test_cli_check_status_and_clear(tmp_path):
    sl.record_hard_stop("level_unknown", "mage tower", map_id=1453, pos=(49.12, 84.43),
                        logs_dir=tmp_path, now=time_now(), detect_wow_pid=False)
    cli = [sys.executable, "-B", str(WOWHELPER / "safety_latch.py")]
    # Same position -> exit 3
    cp1 = subprocess.run(cli + ["check", "--mode", "batch", "--map", "1453", "--pos", "49.12,84.43",
                                "--logs-dir", str(tmp_path)], capture_output=True, text=True)
    assert cp1.returncode == 3 and "level_unknown" in cp1.stdout
    # Moved > 5 yd -> auto-clear & exit 0
    cp2 = subprocess.run(cli + ["check", "--mode", "interactive", "--map", "1453", "--pos", "50.00,84.43",
                                "--logs-dir", str(tmp_path)], capture_output=True, text=True)
    assert cp2.returncode == 0 and "auto-cleared" in cp2.stdout
    # Status is clear
    cp3 = subprocess.run(cli + ["status", "--logs-dir", str(tmp_path), "--json"], capture_output=True, text=True)
    assert cp3.returncode == 0 and json.loads(cp3.stdout)["active"] is False


def time_now():
    import time
    return time.time()


def test_navmenu_safety_latch_interactive_auto_clear_and_busy_guard(tmp_path):
    """Integration with navmenu.Menu: position_latch auto-clears on movement, clears cleanly on idle
    interactive start without creating cleared_by_owner files, blocks when another walker is busy,
    and blocks unattended batch rounds."""
    import os
    import shutil
    import navmenu_test as nt

    root, paths = nt.make_fixture()
    try:
        # 1. position_latch auto-clears when Menu already knows character moved >= 5 yd
        sl.record_hard_stop("level_unknown", "mage tower", map_id=1453, pos=(49.12, 84.43),
                            logs_dir=paths.logs, now=time_now(), detect_wow_pid=False)
        hl = nt.UI6DLauncher(paths, logs=[nt.UI6D_VISIT_OK])
        m, buf, T = nt._ui6d_menu(paths, ["y", "ENTER"], launcher=hl)
        m._life = {"state": "ok", "map": 1453, "x": 50.20, "y": 84.43, "life": "alive"}
        errs, _ = m.preflight(1453, plain=True)
        assert T("pre_human_needed_plain") not in errs
        m.confirm_and_run(nt._npc_of(m, 1002), "visit")
        assert len(hl.calls) == 1
        assert not (Path(paths.logs) / sl.LATCH_FILE).exists()
        assert nt._ui6d_cleared(paths) == []

        # 2. Same spot + idle -> interactive start clears safety_latch.json cleanly (no cleared_by_owner junk)
        sl.record_hard_stop("level_unknown", "mage tower", map_id=1453, pos=(49.12, 84.43),
                            logs_dir=paths.logs, now=time_now(), detect_wow_pid=False)
        hl2 = nt.UI6DLauncher(paths, logs=[nt.UI6D_VISIT_OK])
        m2, buf2, T2 = nt._ui6d_menu(paths, ["y", "ENTER"], launcher=hl2)
        m2._life = {"state": "ok", "map": 1453, "x": 49.12, "y": 84.43, "life": "alive"}
        errs2, _ = m2.preflight(1453, plain=True)
        assert T2("pre_human_needed_plain") in errs2
        m2.confirm_and_run(nt._npc_of(m2, 1002), "visit")
        assert len(hl2.calls) == 1
        assert not (Path(paths.logs) / sl.LATCH_FILE).exists()
        assert nt._ui6d_cleared(paths) == []

        # 3. Same spot + another walker running -> keeps safety_latch.json and refuses start
        sl.record_hard_stop("off_graph", "boxed in", map_id=1453, pos=(49.12, 84.43),
                            logs_dir=paths.logs, now=time_now(), detect_wow_pid=False)
        hl3 = nt.UI6DLauncher(paths, logs=[nt.UI6D_VISIT_OK])
        m3, buf3, T3 = nt._ui6d_menu(paths, ["ENTER"], launcher=hl3)
        m3._life = {"state": "ok", "map": 1453, "x": 49.12, "y": 84.43, "life": "alive"}
        m3.proc_lister = lambda: [("python.exe", "python -B navdrive.py --map 1453 visit 5")]
        m3.confirm_and_run(nt._npc_of(m3, 1002), "visit")
        assert hl3.calls == []
        assert (Path(paths.logs) / sl.LATCH_FILE).exists()
        assert T3("note_busy_head") in buf3.getvalue()
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # 4. Unattended batch round (--hand-round --live) stops when safety_latch.json is active
    root2, paths2 = nt._b5_fixture(routes=nt._round_routes())
    try:
        sl.record_hard_stop("off_graph", "boxed in", map_id=1453, pos=(49.12, 84.43),
                            logs_dir=paths2.logs, now=time_now(), detect_wow_pid=False)
        hl_b = nt.B5Launcher(paths2)
        rc, said = nt._round(paths2, True, launcher=hl_b, label="sl1", ids_text="1001")
        assert rc != 0 and hl_b.calls == []
        assert "off_graph" in "\n".join(said)
        assert (Path(paths2.logs) / sl.LATCH_FILE).exists()
    finally:
        shutil.rmtree(root2, ignore_errors=True)
