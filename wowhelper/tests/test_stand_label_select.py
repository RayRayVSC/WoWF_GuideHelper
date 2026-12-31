"""Regressions for the two visits with no automatic soft target on 2026-12-11."""
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navdrive
import navmap


def stand(tmp_path, nid, selection, second=None, first=None):
    events = []
    lines = []
    m = navmap.NavMap(9952, mapdir=str(tmp_path), scale=(2., 2.))
    first = first or {"result": "timeout", "sw": {"soft_ids": "-"}, "steps": "softwait"}
    second = second or {"result": "window", "npc": nid, "closed": "0", "ia": {"raw": "window"}}
    answers = iter([first, second])

    def softtalk(npc_id, bearing, **kw):
        events.append(("wait", npc_id, bearing, kw))
        return next(answers)

    def selectlabel(npc_id):
        events.append(("select", npc_id))
        return dict(selection, npc=nid)

    ex = SimpleNamespace(softtalk=softtalk, selectlabel=selectlabel, keep_npc=nid)
    drv = navdrive.Driver(m, ex, lines.append, {})
    drv.pos = (50., 50., 90.)
    drv.last_hud = {"soft": "0"}
    drv.refresh_pos = lambda *a: drv.pos
    drv.talk_trust = lambda *a: (50., 50., "median of window stands")
    return drv, events


@pytest.mark.parametrize("nid,status", [("211033", "selected"), ("270581", "already")])
def test_timeout_at_learned_stand_selects_verified_id_before_second_wait(tmp_path, nid, status):
    drv, events = stand(tmp_path, nid, {"result": status, "target": nid})
    result = drv.stand_talk({"npc_id": nid}, (50., 50.), "visit", named_label=True)
    assert result[:2] == ("visited", "window")
    assert [e[0] for e in events] == ["wait", "select", "wait"]
    assert events[-1][2] is None and events[-1][3]["keep_xy"] == (50., 50.)
    assert navmap.read_tsv(drv.m.path("visits.tsv"))[0]["npc_id"] == nid


@pytest.mark.parametrize("status,target", [("none", "0"), ("ambiguous", "0"), ("wrong", "111"),
                                           ("selected", "111")])
def test_missing_or_foreign_id_never_sends_a_second_interaction(tmp_path, status, target):
    drv, events = stand(tmp_path, "211033", {"result": status, "target": target})
    assert not isinstance(drv.stand_talk({"npc_id": "211033"}, (50., 50.), "visit", named_label=True), tuple)
    assert [e[0] for e in events] == ["wait", "select"]
    assert not Path(drv.m.path("visits.tsv")).exists()


def test_selection_alone_and_wrong_window_are_not_visits(tmp_path):
    drv, events = stand(tmp_path, "211033", {"result": "selected", "target": "211033"},
                        second={"result": "window", "npc": "111"})
    assert not isinstance(drv.stand_talk({"npc_id": "211033"}, (50., 50.), "visit", named_label=True), tuple)
    assert not Path(drv.m.path("visits.tsv")).exists()


def test_existing_soft_window_sends_no_selection(tmp_path):
    drv, events = stand(tmp_path, "270581", {}, first={"result": "window", "npc": "270581", "closed": "0"})
    assert drv.stand_talk({"npc_id": "270581"}, (50., 50.), "visit", named_label=True)[0] == "visited"
    assert [e[0] for e in events] == ["wait"]


@pytest.mark.parametrize("owner,clicks,last", [("211033", "1", "window"), ("111", "1", "leftover"),
                                               ("0", "1", "leftover"), ("211033", "0", "leftover")])
def test_direct_open_uses_window_owner_and_sends_no_second_key(tmp_path, owner, clicks, last):
    d = dict(result="window", target="111", window_npc=owner, clicks=clicks, line="direct-open")
    drv, events = stand(tmp_path, "211033", d)
    r = drv.stand_talk({"npc_id": "211033"}, (50., 50.), "visit", named_label=True)
    assert drv._st_last["result"] == last
    assert (isinstance(r, tuple) and r[0] == "visited") == (last == "window")
    assert [e[0] for e in events] == ["wait", "select"]


def test_direct_open_batch_closes_own_window(tmp_path):
    d = dict(result="window", window_npc="270581", clicks="1")
    drv, events = stand(tmp_path, "270581", d)
    drv.ex.keep_npc = None
    def close(nid, x, y, **kw):
        events.append(("close", kw["mode"], kw["max_steps"], kw["noclick"]))
        return dict(result="window", npc=nid, closed="1", line="verified close")
    drv.ex.interact = close
    assert drv.stand_talk({"npc_id": "270581"}, (50., 50.), "visit", named_label=True)[0] == "visited"
    assert events[-1] == ("close", "close", 0, True)


@pytest.mark.parametrize("owner,kept", [("270581", True), ("111", False), ("0", False)])
def test_direct_open_live_wrapper_sets_keep_guard_only_for_own_window(owner, kept):
    ex = object.__new__(navdrive.LiveExecutor)
    ex.cfg, ex.keep_npc, ex.kept, ex.log = {}, "270581", None, lambda msg: None
    ex._step = lambda *a: dict(result="window", npc="270581", window_npc=owner, clicks="1", target="111")
    result = ex.selectlabel("270581")
    assert (result["result"] == "window") == kept
    assert bool(ex.kept) == kept
    if kept:
        with pytest.raises(navdrive.Stopped):
            ex.keep_guard(["selectlabel:270581"])


def test_stop_while_selecting_is_propagated(tmp_path):
    drv, events = stand(tmp_path, "270581", {"result": "stopped", "target": "0"})
    with pytest.raises(navdrive.Stopped):
        drv.stand_talk({"npc_id": "270581"}, (50., 50.), "visit", named_label=True)
    assert [e[0] for e in events] == ["wait", "select"]


def test_two_stands_retry_only_after_ambiguous_identification(tmp_path):
    nid = "270581"
    drv, events = stand(tmp_path, nid, {})
    drv.cfg.update(stand_label_select=True, talk_no_look=True, max_alternatives=2)
    t = {"npc_id": nid, "name_en": "Fyrenz", "roles": "gossip"}
    opts = [dict(goal=(50., 50.), why="proven standing spot", snap=.5),
            dict(goal=(50., 51.), why="proven standing spot", snap=.5)]
    drv.order_alternatives = lambda *a: [(0, 0, (50., 50.))]
    drv.ex.clock = lambda: 0
    drv.needs_demo = drv.patrol_lines = drv.sighting_of = lambda *a: None
    drv.stand_choices = lambda *a, **kw: opts
    drv.talk_floor_filter = lambda *a: (opts, None)
    drv.explore_allowed = lambda: False
    drv.talk_pocket = drv.learned_bearing = lambda *a: None
    drv.budget_left = lambda b: False
    drv.go_to = lambda goal, *a, **kw: (events.append(("walk", goal)) or ("arrived", "fixture"))
    selections = iter(["ambiguous", "selected"])

    def select(n):
        word = next(selections)
        events.append(("select", word))
        return dict(result=word, npc=n, target=n if word == "selected" else "0")

    answers = iter(["timeout", "timeout", "window"])
    drv.ex.selectlabel = select
    drv.ex.softtalk = lambda n, *a, **kw: {"result": next(answers), "npc": n}
    drv.do_interact = lambda *a, **kw: pytest.fail("blind interaction")
    assert drv._visit(t)[:2] == ("visited", "window")
    assert events == [("walk", opts[0]["goal"]), ("select", "ambiguous"),
                      ("walk", opts[1]["goal"]), ("select", "selected")]
