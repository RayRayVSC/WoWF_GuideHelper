"""Offline regression tests for Item #8 (2026-12-02 19:10 owner ruling):
remove stop-note Q&A ('offer_clear_note') and never block interactive start just
because HUMAN_NEEDED.txt exists, while preserving note_others_running safety,
nav_blind.flag latch safety, m 3D-map shortcut, and non-interactive round blocks.

Pure ASCII, LF, no tabs. Strictly offline.
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WH = os.path.dirname(HERE)
if WH not in sys.path:
    sys.path.insert(0, WH)

import navmenu  # noqa: E402
import navmenu_test as nt  # noqa: E402


def test_item8_interactive_start_auto_archives_note_without_qa():
    """Starting interactively while HUMAN_NEEDED.txt exists auto-archives it to logs/nav2 without Q&A."""
    root, paths = nt.make_fixture()
    try:
        hn = nt._ui6d_note(paths, nt.UI6D_OFF_NOTE)
        hl = nt.UI6DLauncher(paths, logs=[nt.UI6D_VISIT_OK])
        m, buf, T = nt._ui6d_menu(paths, ["y", "ENTER"], launcher=hl)
        m.confirm_and_run(nt._npc_of(m, 1002), "visit")
        out = buf.getvalue()
        assert len(hl.calls) == 1, (hl.calls, out[-1200:])
        assert not os.path.exists(hn)
        cleared = nt._ui6d_cleared(paths)
        assert len(cleared) == 1
        with open(os.path.join(paths.logs, cleared[0]), "rb") as f:
            assert f.read() == nt.UI6D_OFF_NOTE.encode("utf-8")
        assert T("note_cleared_plain") in out
        assert T("note_question") not in out
        assert T("note_head_plain") not in out
        assert T("note_start_head") not in out
        assert T("note_blocks") not in out
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_item8_busy_walker_and_live_round_preserve_note():
    """Safety invariant: note_others_running must keep HUMAN_NEEDED.txt untouched and refuse start."""
    root, paths = nt.make_fixture()
    try:
        hn = nt._ui6d_note(paths, nt.UI6D_FISH_NOTE)
        hl = nt.UI6DLauncher(paths, logs=[nt.UI6D_VISIT_OK])
        # Running walker process
        m, buf, T = nt._ui6d_menu(paths, ["ENTER"], launcher=hl)
        m.proc_lister = lambda: [("python.exe", "python -B navdrive.py --map 1453 visit 5")]
        m.confirm_and_run(nt._npc_of(m, 1002), "visit")
        out = buf.getvalue()
        assert hl.calls == [] and os.path.exists(hn) and nt._ui6d_cleared(paths) == []
        assert T("note_busy_head") in out and T("note_question") not in out

        # Live ROUND_RUNNING mark
        with open(os.path.join(paths.data, "ROUND_RUNNING"), "w", encoding="utf-8", newline="\n") as f:
            f.write("win:4242\n--hand-round test\n")
        m2, buf2, T2 = nt._ui6d_menu(paths, ["ENTER"], launcher=hl)
        m2.mark_alive = lambda tok: True
        m2.confirm_and_run(nt._npc_of(m2, 1002), "visit")
        out2 = buf2.getvalue()
        assert hl.calls == [] and os.path.exists(hn) and nt._ui6d_cleared(paths) == []
        assert T2("note_busy_head") in out2 and T2("note_question") not in out2
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_item8_end_of_action_no_qa_and_offgraph_m_shortcut():
    """Hard stop at end of action prints no Q&A; offgraph directly offers m and auto-archives note on m."""
    root, paths = nt._b6_fixture()
    try:
        hl = nt.UI6DLauncher(
            paths,
            logs=[nt.UI6D_OFF_LOG],
            notes=[nt.UI6D_OFF_NOTE],
            outs=[nt._mg_out("1002", 0, "done", "window", "62.1,32.2", 0)],
        )
        m, buf, T = nt._ui6d_menu(paths, ["y", "m", "ENTER", "ENTER"], launcher=hl)
        m.confirm_and_run(nt._npc_of(m, 1002), "visit")
        out = buf.getvalue()
        assert T("note_question") not in out and T("note_question_m") not in out
        assert T("offer_m_line") in out
        assert [c[1].rsplit("/", 1)[-1] for c in hl.calls] == ["navgo_wait.sh", "meshgo.sh"]
        assert not os.path.exists(nt._ui6d_note(paths)) and len(nt._ui6d_cleared(paths)) == 1
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_item8_blind_flag_still_asks_and_rounds_still_block():
    """Round-25 capture-gap latch (nav_blind.flag) still asks, and non-interactive rounds still block on note."""
    # Capture-gap latch present -> asks blind_question, n keeps both flag and note
    root, paths = nt.make_fixture()
    try:
        hn = nt._ui6d_note(paths, nt.I7_BLIND_NOTE)
        bf = os.path.join(paths.logs, navmenu.BLIND_FLAG_NAME)
        with open(bf, "w", encoding="utf-8", newline="\n") as f:
            f.write("blindgap test\n")
        hl = nt.UI6DLauncher(paths, logs=[nt.UI6D_VISIT_OK])
        m, buf, T = nt._ui6d_menu(paths, ["y", "n", "ENTER"], launcher=hl)
        m.confirm_and_run(nt._npc_of(m, 1002), "visit")
        out = buf.getvalue()
        assert hl.calls == [] and os.path.exists(bf) and os.path.exists(hn)
        assert T("blind_question_both") in out or T("blind_question") in out
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # Non-interactive round (--hand-round --live) still refuses when HUMAN_NEEDED.txt exists
    root, paths = nt._b5_fixture(routes=nt._round_routes())
    try:
        hn = nt._ui6d_note(paths, nt.UI6D_FISH_NOTE)
        hl = nt.B5Launcher(paths)
        rc, said = nt._round(paths, True, launcher=hl, label="i8", ids_text="1001")
        assert rc != 0 and hl.calls == [] and os.path.exists(hn)
        assert "HUMAN_NEEDED" in "\n".join(said)
    finally:
        shutil.rmtree(root, ignore_errors=True)
