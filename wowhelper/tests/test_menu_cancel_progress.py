"""Replay the 2879 visit at the actual log offsets on the menu's half-second watch clock."""
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import navmenu

START = "start 2026-12-11 22:43:35 navdrive visit 2879 --shot --keep-window\n"
TARGET = "2026-12-11 22:48:44 next target 2879 Karrina Mekenda (tier 0)\n"
STAND = "2026-12-11 22:48:51 npc 2879 Karrina Mekenda: alternative 1/1 at 67.32,36.81\n"
LEG = "2026-12-11 22:48:55 npc 2879 Karrina Mekenda: leg 1 (known ground) 800.0 of 1284.2 yd\n"
STOP = "2026-12-11 22:49:10 campaign stopped: executor stop file (nav_stop.flag)\n"
T = navmenu.UiText(str(ROOT / "data/npcmenu/ui_text.tsv"))


def watch(tmp_path, *, answer="y", ack=349, driver_exit=351, wrapper_exit=351, code=0,
          driver_code=0, until=None, clear=False, missing_after_ack=False):
    log = tmp_path / "visit.txt"
    flag = tmp_path / "nav_stop.flag"
    lines, flags = [], []
    clock = [273.5]
    def sleep(seconds):
        clock[0] += seconds
        assert clock[0] <= wrapper_exit
        if clock[0] == 274 and answer is not None:
            raise KeyboardInterrupt()
    def poll():
        t = clock[0]
        text = START
        for at, line in [(323, TARGET), (330, STAND), (334, LEG), (ack, STOP),
                         (driver_exit, "exit=%d 22:49:12\n" % driver_code)]:
            if at is not None and t >= at:
                text += line
        log.write_text("" if missing_after_ack and ack is not None and t > ack else text, encoding="ascii")
        flags.append((t, flag.exists()))
        return None if t < wrapper_exit else code
    m = navmenu.Menu(SimpleNamespace(config={}), T, navmenu.ScriptedKeys([answer] if answer else []),
                     out=lambda s: lines.append((clock[0], s)), paths=SimpleNamespace(logs=str(tmp_path),wowhelper=str(tmp_path)),
                     live=True, clock=lambda: clock[0], sleep=sleep, clear=clear)
    m._plain_on = True
    result = m.watch(SimpleNamespace(poll=poll), str(log), 0, until=until)
    return result, lines, flags, clock[0], flag.exists()


def phases(lines, *args, **kw):
    text = T(*args, **kw)
    return [t for t, line in lines if line.lstrip("\r").startswith(T("live_status", secs="", phase="")[:3])
            and text in line]


@pytest.mark.parametrize("clear", [False, True])
def test_confirmed_stop_replaces_loading_and_waits_for_real_exit(tmp_path, clear):
    result, lines, flags, ended, flag = watch(tmp_path, clear=clear, until=lambda text: TARGET in text)
    pending = phases(lines, "phase_abort_requested")
    wrong = [t for t in phases(lines, "phase_loading") if t >= 274]
    reported = phases(lines, "phase_abort_reported")
    finished = phases(lines, "phase_abort_ended", code=0)
    print("clear", clear, "request", 274, "first_pending", pending[:1], "loading_after_request", wrong,
          "first_ack", reported[:1], "first_terminal", finished[:1], "watch_return", ended)
    assert pending and pending[0] == 274 and not wrong
    assert reported and reported[0] == 349
    assert finished == [351] and result == (0, True) and ended == 351 and not flag
    assert all(present for t, present in flags if 274 < t <= 351)


@pytest.mark.parametrize("ack,code", [(None, 0), (None, 8), (276, 8)])
def test_cancelled_program_with_and_without_stop_reply(tmp_path, ack, code):
    result, lines, flags, ended, flag = watch(tmp_path, ack=ack, driver_exit=None, wrapper_exit=280,
                                               code=code, missing_after_ack=True)
    assert result == (code, True) and ended == 280 and not flag
    key = "phase_abort_no_reply" if ack is None else "phase_abort_ended"
    assert phases(lines, key, code=code) == [280]
    assert bool(phases(lines, "phase_abort_reported")) is (ack is not None)
    assert all(present for t, present in flags if t > 274)


def test_driver_exit_without_reply_does_not_end_launcher_watch(tmp_path):
    result, lines, flags, ended, flag = watch(tmp_path, ack=None, driver_exit=278, driver_code=8,
                                              wrapper_exit=282)
    assert phases(lines, "phase_abort_wrapper") == [278]
    assert phases(lines, "phase_abort_no_reply", code=0) == [282]
    assert result == (0, True) and ended == 282 and not flag
    assert any(not present for t, present in flags if t > 278)


def test_ctrl_c_does_not_read_a_queued_n(tmp_path):
    result, lines, flags, ended, flag = watch(tmp_path, answer="n", ack=None, driver_exit=None,
                                              wrapper_exit=282, code=8)
    assert result == (8, True) and ended == 282 and not flag
    assert phases(lines, "phase_abort_requested")[0] == 274
    assert any(present for _, present in flags)


def test_unrequested_abort_preserves_loading_then_shows_failure(tmp_path):
    answer = None
    result, lines, flags, ended, flag = watch(tmp_path, answer=answer, ack=None, driver_exit=None,
                                              wrapper_exit=282, code=8)
    assert phases(lines, "phase_loading") and not phases(lines, "phase_abort_requested")
    assert not any(present for _, present in flags)
    assert result == (8, False) and ended == 282 and not flag
    assert phases(lines, "phase_launcher_error", code=8) == [282]


def test_driver_nonzero_is_distinct_from_launcher_exit(tmp_path):
    result, lines, _, ended, _ = watch(tmp_path, answer=None, ack=None, driver_exit=278,
                                       driver_code=8, wrapper_exit=282, code=0)
    assert phases(lines, "phase_driver_error", code=8)[0] == 278
    assert result == (0, False) and ended == 282
