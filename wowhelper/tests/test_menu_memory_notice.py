"""A confirmation-page estimate must never become a departure or resurrection gate."""
from types import SimpleNamespace

import pytest

from test_menu_cold_eta import draw, menu, navmap, navsnap
import menu_map_wait
import navmenu


def recorded_sizes(monkeypatch):
    # These are metadata from the 12/11 foreground investigation. No large file is created.
    monkeypatch.setattr(navsnap, "cache_stat", lambda m: [3074509269, 100])
    monkeypatch.setattr(navmap.NavMap, "_input_sig", lambda m: (("walked.tsv", 257461211, 101),))


@pytest.mark.parametrize("free", [32., 36., 64.])
def test_stale_confirmation_displays_estimate_and_keeps_original_eta(menu, monkeypatch, free):
    m, _, _ = menu
    recorded_sizes(monkeypatch)
    monkeypatch.setattr(navsnap, "_free_gb", lambda: free)
    text = draw(menu, "visit")
    assert m.T("confirm_load_city_secs", secs=197) in text
    assert m.T("confirm_load_city_memory", peak=37.49, available=free, reserve=8, total=45.49) in text
    assert menu_map_wait.full_map_expected(m.paths.nav, m._env()) is True


@pytest.mark.parametrize("menu,changed", [(False, False), (True, True)], indirect=["menu"])
def test_ready_and_incrementally_reusable_never_read_ram(menu, monkeypatch, changed):
    m, _, city = menu
    if changed:
        city.log_water([(51, 51, 2)], "swim", "append")
    monkeypatch.setattr(navsnap, "_free_gb", lambda: pytest.fail("asked for free RAM on a usable snapshot"))
    assert "GiB" not in draw(menu, "travel")
    assert menu_map_wait.full_map_expected(m.paths.nav, m._env()) is False


@pytest.mark.parametrize("capacity", [None, float("nan"), float("inf"), -1, OSError("unavailable")])
def test_missing_capacity_keeps_eta_and_original_confirmation(menu, monkeypatch, capacity):
    m, _, _ = menu
    recorded_sizes(monkeypatch)
    def available():
        if isinstance(capacity, Exception):
            raise capacity
        return capacity
    monkeypatch.setattr(navsnap, "_free_gb", available)
    text = draw(menu, "go")
    assert m.T("confirm_load_city_secs", secs=197) in text and "GiB" not in text


def test_unreadable_input_sizes_do_not_invent_a_peak(menu, monkeypatch):
    m, _, _ = menu
    monkeypatch.setattr(navsnap, "cache_stat", lambda m: [3074509269, 100])
    monkeypatch.setattr(navmap.NavMap, "_input_sig", lambda m: None)
    monkeypatch.setattr(navsnap, "_free_gb", lambda: pytest.fail("no map size available"))
    text = draw(menu, "visit")
    assert m.T("confirm_load_city_secs", secs=197) in text and "GiB" not in text


@pytest.mark.parametrize("key,starts", [("ENTER", True), ("n", False)])
def test_owner_can_start_or_go_back_even_with_low_ram(menu, monkeypatch, key, starts):
    m, screen, _ = menu
    recorded_sizes(monkeypatch)
    monkeypatch.setattr(navsnap, "_free_gb", lambda: 32.)
    # The position is safe in the fixture. Never connect a game or a launcher.
    for name in ("life_gate", "stay_and_place", "note_ok_to_start"):
        monkeypatch.setattr(m, name, lambda *args: True)
    monkeypatch.setattr(m, "game_alive", lambda: False)
    m.keys = navmenu.ScriptedKeys([key])
    calls = []
    monkeypatch.setattr(m, "run_live", lambda n, action, cmd, log: calls.append(action))
    m.confirm_and_run(m._npc_by_id("1002"), "visit")
    assert "45.5 GiB" in screen.getvalue()
    assert calls == (["visit"] if starts else [])


def test_other_map_and_corpse_route_are_independent(menu, monkeypatch):
    m, screen, _ = menu
    monkeypatch.setattr(menu_map_wait, "full_map_for_notice", lambda *a: pytest.fail("checked Stormwind map"))
    m.map_load_notice(SimpleNamespace(map_id=1455), "visit")
    n = m._npc_by_id("1002")
    m.map_load_notice(n, navmenu.CORPSE_ACTION)
    corpse = dict(map=1453, x=50., y=50.)
    assert m.corpse_run_offer(n, {"map":1453, "life":"ghost"}, corpse) == ""
    assert m.corpse_run_offer(n, {"map":1453, "life":"ghost"}, None) == "dead_norun_nocorpse"
    calls = []
    monkeypatch.setattr(m, "_live_gate", lambda n: object())
    monkeypatch.setattr(m, "_live_walk", lambda n, action, cmd, log, lock: (calls.append((action, cmd)), False))
    m._corpse_walk(n, corpse)
    assert calls[0][0] == "corpserun" and "--corpse" in calls[0][1]
    assert "GiB" not in screen.getvalue()
