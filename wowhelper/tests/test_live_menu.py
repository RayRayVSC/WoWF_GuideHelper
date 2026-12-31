"""Offline regression for Phase 2 menu output. No game or real map required."""
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

import menu_map_wait
import navmenu


def log_for(stamp):
    # The review runner provides two anonymised live logs, including partial legs.
    # Standalone checkouts use the relevant lines from those cases.
    if os.environ.get("PHASE2_REPLAY_1221") == "1":
        return Path(__file__).with_name(stamp + ".txt").read_text(encoding="utf-8")
    line = ("leg 1 -> waterahead at 56.4348,74.2236 walked 79.5 yd" if stamp == "145343" else
            "leg 1 -> waterahead at 56.4348,74.2236 walked 42 yd\n"
            "npc 2879 Karrina Mekenda: jump at 59.9987,70.5244 -> ok")
    return "start 2026-12-21 14:53:45 navdrive visit 2879\n" + line + "\nexit=1 14:56:39\n"


def menu():
    m = navmenu.Menu.__new__(navmenu.Menu)
    m.T = lambda key, **kw: key
    m.live = True
    m.d = SimpleNamespace(config={})
    return m


@pytest.mark.parametrize("stamp,rc", [("145343", "130"), ("145546", 130)])
def test_cancel_ledger(stamp, rc):
    result = navmenu.judge_log(log_for(stamp), navgo_exit=rc)
    assert result["verdict"] == "stopped"
    assert result["complete"] and result["driver_exit"] == "1"
    assert result["walked_yd"] == ""
    assert "130" in result["reason"]


def test_cancel_no_jump_as_position():
    text = log_for("145546")
    n = SimpleNamespace(name="Karrina", map_id=1453, npc_id="2879")
    m = menu()
    m._owner_stopped = True
    m.plain_head = lambda *args, **kw: []
    m.raw_short_lines = lambda raw, rest: rest
    m.nothing_to_say = lambda n: ""
    m.place_short = lambda n, pos, *a: pos
    m.start_pos_text = lambda n: "56.4592,74.2072"
    seen = []
    m._here_after = lambda mid, xy: seen.append(xy)
    lines = m.walk_result(n, navmenu.judge_log(text, navgo_exit=130), "visit", text, "", 53)
    assert "res_owner_stopped_unknown" in lines
    assert not any("raw_pos" in s or "verdict_yd" in s for s in lines)
    assert seen == [None]


@pytest.mark.parametrize("rc,extra,expected", [
    (0, "", "unknown"), (1, "", "unknown"), (131, "", "stopped"),
    (130, "HARD STOP (dead): dead", "dead"),
    (130, "HARD STOP (level_unknown): multi", "hard_stop"),
    (130, "go: arrived", "arrived"),
    (130, "stopped: map memory guard: low", "stopped"),
    (130, "", "stopped"),
])
def test_existing_outcomes(rc, extra, expected):
    r = navmenu.judge_log(extra + "\nexit=1 14:56:39\n", action="go", navgo_exit=rc)
    assert r["verdict"] == expected
    if rc == 131:
        assert "stop_pending" in r["reason"]
    if extra.startswith("stopped"):
        assert "memory guard" in r["reason"]


@pytest.mark.parametrize("mode,config,action,legacy", [
    ("corridor_v1", "legacy", "visit", False),
    ("v2", "legacy", "go", False),
    ("", "corridor_v1", "visit", False),
    ("legacy", "corridor_v1", "visit", True),
    ("", "legacy", "go", True),
    ("corridor_v1", "legacy", navmenu.TRAVEL_ACTION, True),
])
def test_notice_follows_driver(monkeypatch, tmp_path, mode, config, action, legacy):
    (tmp_path / "config.json").write_text(json.dumps({"map_engine": config}), encoding="ascii")
    m = menu()
    m.paths = SimpleNamespace(nav=str(tmp_path))
    m._env = os.environ.copy
    m.clock = lambda: 0
    lines = []
    m.line = lines.append
    hits = []
    monkeypatch.setenv("NAVDRIVE_MAP_ENGINE", mode)
    monkeypatch.setattr(menu_map_wait, "full_map_for_notice", lambda *_: hits.append(1) or object())
    monkeypatch.setattr(menu_map_wait, "recent_seconds", lambda *_: 245)
    monkeypatch.setattr(menu_map_wait, "memory_estimate", lambda *_: {"memory": 39.9})
    n = SimpleNamespace(map_id=1453, need_map=1453, script=next(iter(menu_map_wait.TRAVEL_GO)))
    m.map_load_notice(n, action)
    assert hits == ([1] if legacy else [])
    assert lines == (["confirm_load_city_secs", "confirm_load_city_memory"] if legacy else [])
