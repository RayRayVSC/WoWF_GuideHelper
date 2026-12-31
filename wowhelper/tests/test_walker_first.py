"""(walker_first, 2026-12-23) Entry 1 (Enter) of a walking NPC: the walking program's visit and the search (action seek)
take turns after a try that did not meet him; a search without a plan leaves the start to the visit.

Offline: the fixtures of navmenu_test.py in a temporary folder, fake launchers and strip reads. Nothing walks; only the
dry test of his page starts a process, the fixture's fake planner."""
import os
import shutil
import sys
from pathlib import Path

import pytest

WH = Path(__file__).resolve().parents[1]
if str(WH) not in sys.path:
    sys.path.insert(0, str(WH))

import navmenu  # noqa: E402
import navmenu_test as nt  # noqa: E402

WALKER, STANDING = 1002, 1003       # both reached by the walking program ('visited' in the fixture's targets.tsv)
NEVER = 1009                        # a walker the walking program has not reached ('todo')
MET = ("visit", "visited")
MISSED = ("visit", "revisit_failed")
SEEK_MET = ("seek", "reached", "result=window | code=0 reached | rc=0")
SEEK_MISSED = ("seek", "failed", "none | code=6 loop_walked | rc=6")
SEEK_STOPPED = ("seek", "failed", "none | code=3 stop | rc=3")
HAND_MET = ("hand_route", "reached", "result=window | rc=0 done")
STREET = {"map": "1453", "pos": "70.0000,60.0000", "flags1": "0x20007"}
COMBAT = dict(STREET, flags1=hex(0x20007 | navmenu.F1_COMBAT_BIT))


@pytest.fixture
def paths():
    """The menu fixture with the files of the 3D map and of action S; 1002 and 1009 walk."""
    root, paths = nt._b7_fixture(seekplans={str(WALKER): nt._sp(WALKER, "62.0", "32.0")},
                                 patrol=[[WALKER, "x", 1, "x", 1, 62.0, 32.0, 90, 0],
                                         [NEVER, "x", 2, "x", 1, 70.5, 60.1, 90, 0]])
    nt._i8_patrol(paths, [WALKER, NEVER])
    yield paths
    shutil.rmtree(root, ignore_errors=True)


def no_plan(cmd, *_a, **_k):
    """The planner's two answers without a process: nobody walks in an area; no plan for him."""
    return 0, ("SEEKWALKERS area=- patrol=-" if cmd[-1] == "walkers" else
               "SEEKPLAN npc=%d ok=0 why=no_waypoints" % WALKER), ""


def add(paths, nid, *tries):
    """His tries, one an hour: (action, verdict[, reason])."""
    for i, (action, verdict, *reason) in enumerate(tries):
        nt._i8_add(paths, nid, action, verdict, "2026-11-27 %02d:00:00" % (8 + i), reason="".join(reason))


def menu(paths, nid, *tries, **kw):
    """(menu, NPC) after these tries of his."""
    add(paths, nid, *tries)
    m, _buf, _T = nt.make_menu(paths, kw.get("keys", []))
    if not kw.get("planner"):
        m.seek_runner = no_plan
    return m, nt._npc_of(m, nid)


def live(paths, keys, reads=(STREET,), launcher=None, reached=(MET, MISSED)):
    """(menu, output, texts, NPC): a live menu whose strip reads, launcher and planner (no plan) are fakes."""
    add(paths, WALKER, *reached)
    m, buf, T = nt._int4_menu(paths, keys, launcher=launcher, reader=nt._int4_reader(list(reads)))
    m.seek_runner = no_plan
    return m, buf, T, nt._npc_of(m, WALKER)


def hand_route(paths, nid):
    folder = Path(paths.wowhelper) / "hand_x"
    folder.mkdir(exist_ok=True)
    (folder / ("t%d.sh" % nid)).write_bytes(b"#!/bin/bash\n")
    nt._w(os.path.join(paths.data, "hand_routes.tsv"), ["npc_id", "script", "start_x", "start_y", "note"],
          [[nid, "hand_x/t%d.sh" % nid, "80.4000", "60.0000", "trainer"]])


# ------------------------------------------------------------------------------------------------ the turns

@pytest.mark.parametrize("tries,first,second", [
    ((MET,), "visit", "seek"),
    ((MET, MISSED), "seek", "visit"),
    ((MET, ("visit", "not_found")), "seek", "visit"),
    ((MET, MISSED, SEEK_MISSED), "visit", "seek"),
    ((MET, MISSED, SEEK_MISSED, MISSED), "seek", "visit"),
    ((MET, MISSED, SEEK_MISSED, MISSED, SEEK_MISSED), "visit", "seek"),
    # a search that met him once does not decide for ever (version 1: the search again and again / the visit again)
    ((MET, MISSED, SEEK_MET, SEEK_MISSED), "visit", "seek"),
    ((MET, MISSED, SEEK_MET, SEEK_MISSED, MISSED), "seek", "visit"),
    ((SEEK_MET, MET, SEEK_MISSED, MISSED), "seek", "visit")])
def test_visit_and_search_take_turns(paths, tries, first, second):
    m, n = menu(paths, WALKER, *tries)
    assert m.way_candidates(n) == [first, second, "mesh"]
    assert m.default_way(n) == (first, "")


@pytest.mark.parametrize("tries,first", [((MET, MISSED, SEEK_MET), "seek"), ((SEEK_MET, MET), "visit"),
                                         ((MET, SEEK_MET), "seek")])
def test_after_a_meeting_the_proof_decides(paths, tries, first):
    m, n = menu(paths, WALKER, *tries)
    ways = m.way_candidates(n)
    m.take_turns = lambda _n, _inf, w: w
    assert m.way_candidates(n) == ways and ways[0] == first


@pytest.mark.parametrize("verdict", ["hard_stop", "go_failed", "go_near", "dead"])
def test_go_that_did_not_arrive_gives_the_turn_to_the_visit(paths, verdict):
    """The walk to the start of the search failed: there is no search row, and the visit has its turn."""
    m, n = menu(paths, WALKER, MET, MISSED, ("go", verdict))
    assert m.default_way(n) == ("visit", "")
    add(paths, WALKER, *[MET] * 3 + [MISSED])       # the next visit misses him too (11 o'clock)
    assert m.default_way(n) == ("seek", "")


def test_go_that_failed_after_a_search_that_met_him(paths):
    """The search stands first by its proof, but its last start did not even get there: the visit has its turn."""
    m, n = menu(paths, WALKER, MET, SEEK_MET, ("go", "hard_stop"))
    assert m.way_candidates(n) == ["visit", "seek", "mesh"]


@pytest.mark.parametrize("row", [("visit", "stopped"), ("go", "stopped"), SEEK_STOPPED, ("go", "arrived"),
                                 ("hand_route", "failed", "notseen | rc=1 missed"), ("mesh_route", "failed", "none | code=4 stall")])
def test_rows_that_tell_nothing(paths, row):
    """The owner's own stop, a go that arrived (its second half has a row of its own) and the other ways."""
    m, n = menu(paths, WALKER, MET, MISSED, row)
    assert m.default_way(n) == ("seek", "")
    nt._i8_add(paths, WALKER, "seek", "failed", "2026-11-27 12:00:00", reason=SEEK_MISSED[2])
    nt._i8_add(paths, WALKER, row[0], row[1], "2026-11-27 13:00:00", reason="".join(row[2:]))
    assert m.default_way(n) == ("visit", "")


@pytest.mark.parametrize("verdict", ["visited", "no_dialogue", "silent", "hard_stop", "unreached", "failed"])
def test_every_other_last_visit_changes_nothing(paths, verdict):
    """A meeting or a road problem is no reason to search."""
    m, n = menu(paths, WALKER, MET, MISSED, ("visit", verdict))
    assert m.way_candidates(n) == ["visit", "seek", "mesh"]
    assert m.default_way(n) == ("visit", "")


@pytest.mark.parametrize("walked,first", [("120", "visit"), ("0", "seek")])
def test_incomplete_visit_counts_when_it_walked(paths, walked, first):
    """A start that walked 0 yd is no try (walked_rows): the miss before it is still his last one."""
    navmenu.append_tsv(paths.runs_file(False), navmenu.RUN_COLUMNS, {
        "map_id": 1453, "npc_id": str(WALKER), "action": "visit", "verdict": "incomplete", "walked_yd": walked,
        "t_start": "2026-11-27 20:00:00", "t_end": "2026-11-27 20:00:00"})
    m, n = menu(paths, WALKER, MET, MISSED)
    assert m.default_way(n) == (first, "")


def test_files_of_the_search_missing(paths):
    os.remove(os.path.join(paths.wowhelper, "mesh3d", "code", "seekplan.py"))
    m, n = menu(paths, WALKER, MET, MISSED)
    assert m.d.seek_missing()
    assert m.way_candidates(n) == ["visit", "mesh"]
    assert m.default_way(n) == ("visit", "")


def test_npc_that_does_not_walk(paths):
    m, n = menu(paths, STANDING, MET, MISSED)
    assert m.way_candidates(n) == ["visit", "mesh"]
    assert m.default_way(n) == ("visit", "")


def test_recorded_route_the_program_never_did_itself_stays_first(paths):
    hand_route(paths, NEVER)
    m, n = menu(paths, NEVER, ("visit", "not_found"))
    assert m.d.route_first(n)
    assert m.way_candidates(n) == ["hand", "seek", "visit", "mesh"]
    nt._i8_add(paths, NEVER, "seek", "failed", "2026-11-27 12:00:00", reason=SEEK_MISSED[2])
    assert m.way_candidates(n) == ["hand", "visit", "seek", "mesh"]
    assert m.default_way(n) == ("hand", "")


def test_recorded_route_that_opened_his_window_stays_first(paths):
    """4982's case: the walking program met him too and missed him later; his recorded route has the better proof."""
    hand_route(paths, WALKER)
    m, n = menu(paths, WALKER, MET, HAND_MET, MISSED)
    assert not m.d.route_first(n)
    assert m.way_candidates(n) == ["hand", "seek", "visit", "mesh"]
    nt._i8_add(paths, WALKER, "seek", "failed", "2026-11-27 12:00:00", reason=SEEK_MISSED[2])
    assert m.way_candidates(n) == ["hand", "visit", "seek", "mesh"]
    assert m.default_way(n) == ("hand", "")


def test_f07_3d_map_stays_first(paths):
    """Two failed revisits, then the 3D map reached him: the 3D map first. Too far for a start of it
    (_mesh_far_fallback), the way behind it is the search."""
    m, n = menu(paths, WALKER, MET, MISSED, MISSED, ("mesh_route", "reached", "result=window | code=0 done"))
    assert m.way_candidates(n) == ["mesh", "seek", "visit"]
    assert m.default_way(n) == ("mesh", "")
    m.mesh_here_yd = lambda _n: m.mesh_here_max() + 1
    assert m._mesh_far_fallback(n) == "seek"


@pytest.mark.parametrize("rows", [None, [], 5, [None], ["x"], [{}], [{"action": "visit", "verdict": None}],
                                  [{"action": "seek", "verdict": "failed", "reason": 7}]])
def test_unreadable_rows_keep_the_order(paths, rows):
    m, n = menu(paths, WALKER)
    info = {"bucket": "reached", "rows": rows}
    assert m.way_candidates(n, {1453: (set(), set(), {n.npc_id: info})}) == ["visit", "seek", "mesh"]
    ways = ["mesh", "visit", "seek"]
    assert m.take_turns(n, info, ways) is ways and m.take_turns(n, None, ways) is ways


def test_refused_search_is_passed_over(paths):
    """The runner of the search is missing: S is still offered, but refused."""
    os.remove(os.path.join(paths.wowhelper, "hand_1126", "seek.sh"))
    m, n = menu(paths, WALKER, MET, MISSED)
    assert m.way_candidates(n)[0] == "seek" and m.refusal(n, "seek")
    assert m.default_way(n) == ("visit", "")


def test_enter_on_his_page_takes_the_search(paths):
    """Dry run from the detail page: Enter, then Enter on the confirmation, gives one seek row and no visit."""
    m, n = menu(paths, WALKER, MET, MISSED, keys=["ENTER", "ENTER", "ENTER", "ESC"], planner=True)
    m.npc_detail(n, [])
    rows = nt.read_rows(paths.runs_file(True))
    assert [(r["npc_id"], r["action"], r["verdict"]) for r in rows] == [(str(WALKER), "seek", "dryrun")]


# ------------------------------------------------------------------------------------- a search without a plan

def test_no_plan_takes_the_visit_at_once(paths):
    """Enter on his page, no plan: the visit's own confirmation with one line why; y starts the same command as the
    visit chosen by the owner; the next Enter does not end at the 'no plan' screen again."""
    hl = nt.UI6DLauncher(paths, logs=[nt.UI6D_VISIT_OK])
    m, buf, T, n = live(paths, ["ENTER", "y", "ENTER", "ESC"], launcher=hl)
    assert m.default_way(n) == ("seek", "")
    m.npc_detail(n, [])
    out = buf.getvalue()
    line = T("seek_noplan_visit", why="no_waypoints")
    assert out.count(line) == 1 and out.index(T("way_visit")) < out.index(line), out[-2500:]
    assert T("seek_plan_failed", why="no_waypoints") not in out and T("seek_no_wait") not in out
    assert m._action_now == "visit" and m._gate_action == "visit" and m.way_note == ""
    assert [(r["action"], r["verdict"]) for r in nt.read_rows(paths.runs_file(False))][2:] == [("visit", "visited")]
    # the same start, chosen by the owner on the other page: the same command, no such line
    hl2 = nt.UI6DLauncher(paths, logs=[nt.UI6D_VISIT_OK])
    m2, buf2, T, n2 = live(paths, ["y", "ENTER"], launcher=hl2)
    m2.confirm_and_run(n2, "visit")
    assert len(hl.calls) == 1 and nt._fix2_norm(hl.calls) == nt._fix2_norm(hl2.calls), (hl.calls, hl2.calls)
    assert line not in buf2.getvalue()


def test_no_plan_dry_run_takes_the_visit_too(paths):
    m, n = menu(paths, WALKER, MET, MISSED, keys=["ENTER", "ENTER", "ENTER", "ESC"])
    m.npc_detail(n, [])
    rows = nt.read_rows(paths.runs_file(True))
    assert [(r["npc_id"], r["action"], r["verdict"]) for r in rows] == [(str(WALKER), "visit", "dryrun")]


def test_no_plan_the_strip_is_read_again_for_the_visit(paths):
    """The plan may take a minute: the visit's own checks run on a fresh strip read (here: a fight has begun)."""
    m, buf, T, n = live(paths, ["ENTER", "ENTER", "ESC"], reads=(STREET, COMBAT))
    m.npc_detail(n, [])
    out = buf.getvalue()
    assert T("start_combat_what", name=n.name) in out and T("way_visit") not in out, out[-2500:]
    assert T("seek_noplan_visit", why="no_waypoints") not in out and T("seek_plan_failed", why="no_waypoints") not in out


def test_no_plan_and_the_visit_refused_keeps_the_screen(paths):
    m, buf, T, n = live(paths, ["ENTER", "ENTER", "ESC"])
    real = m.refusal
    m.refusal = lambda x, a: "not now" if a == "visit" else real(x, a)
    m.npc_detail(n, [])
    out = buf.getvalue()
    assert T("seek_plan_failed", why="no_waypoints") in out and T("seek_noplan_visit", why="no_waypoints") not in out
    assert T("way_visit") not in out and m._action_now == "seek"


@pytest.mark.parametrize("confirmed", [False, True])
def test_no_plan_by_key_s_or_a_retry_keeps_the_screen(paths, confirmed):
    """Only entry 1 changes over: the owner who chose the search himself reads why there is none."""
    m, buf, T, n = live(paths, ["ENTER"])
    assert (m._confirm_once(n, "seek", confirmed=True) if confirmed else m.confirm_and_run(n, "seek")) is None
    out = buf.getvalue()
    assert T("seek_plan_failed", why="no_waypoints") in out and T("seek_noplan_visit", why="no_waypoints") not in out
    assert m._action_now == "seek"


def test_no_plan_the_retry_line_repeats_the_visit(paths):
    """The visit that took over left a stop note; the owner clears it (y) and presses Enter on the retry line."""
    hl = nt.I7BlindLauncher(paths, logs=[nt.I7_BLIND_LOG, nt.UI6D_VISIT_OK], notes=[nt.I7_BLIND_NOTE])
    m, buf, T, n = live(paths, ["ENTER", "y", "y", "ENTER", "ENTER", "ESC"], launcher=hl)
    m.npc_detail(n, [])
    out = buf.getvalue()
    assert [c[3] for c in hl.calls] == ["visit", "visit"], (hl.calls, out[-2500:])
    assert T("retry_line") in out and T("seek_plan_failed", why="no_waypoints") not in out


def test_the_line_belongs_to_its_own_start(paths):
    """The next start of the same menu does not show it again."""
    m, buf, T, n = live(paths, ["ENTER", "ESC", "ESC"])
    m.npc_detail(n, [])
    line = T("seek_noplan_visit", why="no_waypoints")
    assert buf.getvalue().count(line) == 1
    m.keys.tokens.append("ESC")
    m.confirm_and_run(n, "visit")
    assert buf.getvalue().count(line) == 1 and T("way_visit") in buf.getvalue()
