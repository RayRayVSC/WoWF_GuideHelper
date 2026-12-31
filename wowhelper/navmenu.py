#!/usr/bin/env python3
# -*- coding: ascii -*-
"""navmenu.py - a menu on top of the walk-to-NPC programs (2026-11-25).

The user picks city -> district -> NPC, or city -> category -> NPC, or searches
by part of a name, and the character walks there through the existing launcher
navgo_wait.sh.

Safety rules (see the brief of 2026-11-25):
  * Without --live everything is a dry run: the exact command is printed, one
    row goes to data/npcmenu/menu_runs_dry.tsv, and NO process is started.
  * With --live a walk starts only after the confirmation screen, only through
    navgo_wait.sh, one at a time. The menu itself never sends input to the game
    and never starts, stops or kills a helper.
  * It never passes --explore, never retries by itself, refuses targets in
    state skip / avoid_area / event, and never deletes or creates safety files
    except logs/nav2/nav_stop.flag for a stop requested by the user.
  * The reachability state is read from data/nav/<map>/targets.tsv (read-only)
    when the menu starts and after every run.

  * (menu int3) A live walk starts only on its confirmation screen, with
    Enter or y, and only after the keyboard was quiet for one quiet window
    (Menu.wait_keys_quiet: a typed-ahead or held Enter never starts a walk;
    the right arrow never starts one). Keys typed during a walk are
    discarded, an abort keeps nav_stop.flag in place until the launcher has
    ended (navgo.sh removes it at its start), and the menu never leaves a
    walk that can still send a step (menu ui6e: after the walking program's
    final result line it sends none; its map build may go on in the
    background, and the next start waits for its end).
  * --live needs a real Windows console (Ctrl+C must reach the menu, not end
    the launcher); --live-without-console overrides that for an unattended
    caller, where no abort is possible.

Every text the menu shows lives in data/npcmenu/ui_text.tsv (UTF-8); this
source file is ASCII only.

Data files read (data/npcmenu/), beyond the fixed format of 2026-11-25:
  * districts_1453.tsv: shape may also be 'outline' (the canal: inside the
    city outline, in no polygon) or 'none' (unassigned, nopos), both with
    empty points. A 'group' is for browsing only, never a map shape.
  * district_overrides_<map>.tsv: if_src limits a location hint to rows
    still using that source. It never changes coordinates or permissions.
  * npcs.tsv: title_src may be 'hand' (names_hand.tsv); title_zh holds the
    English title when no zh exists (title_src 'en'); src is questie, ft,
    ft_fit or ft_unverified (the last two: a converted Forever Track
    position never checked in the game, shown with a warning);
    district_note tokens: free text (neighbour hint of a canal entry),
    'border', 'multi', 'override' (district set by hand), 'unverified'.
  * maps.tsv: kind may also be 'continent'.
  * menu_config.json: extra keys warn_npcs {npc id: ui_text key} (a warning)
    and hold_npcs {npc id: ui_text key} (refused like a blocked state until
    the account owner rules).
  * names_hand.tsv, change_report.txt, npcs_prev.tsv: builder files, not
    read by the menu.
  * (menu b3, 2026-11-26) hand_routes.tsv: npc_id, script (relative to
    wowhelper/), start_x, start_y, note; one row per NPC, several NPCs may
    share a script. Such an NPC gets action C on its detail page: go to the
    start point through navgo_wait.sh, then bash <script> (its output in
    logs/nav2/menu_hand_<id>_<stamp>.txt); one 'hand' row per NPC of the
    script found in the output ("npc <id>: interact2 result=<word>").
    menu_config.json keys district_labels {map: {district key: label}},
    canal_own_district (true = old behaviour) and default_action
    (visit | go | hand).
  * (menu b5, 2026-11-26) an NPC with a row in hand_routes.tsv that the
    walking program has not reached itself (targets.tsv class not reached)
    starts on the hand route: it is the first entry of its detail page, so
    Enter or 1 runs it (the letters a / b / c still pick A / B / C). A replay
    from the menu writes one 'hand_route' row per NPC of the script (also
    for a failure: exit code, ROUTE_TALK_END word, last output line), apart
    from the 'hand' rows of --hand-record. --report counts the program, the
    verified replays (a reached hand_route row), the routes not yet verified
    and the rest. --hand-round replays the routes one launcher group after
    the other (unattended; plan only without --live).
  * (menu b6, 2026-11-26) the 3D map (wowhelper_dev/mesh3d, folder set by
    menu_config.json key mesh3d_dir, default MESH3D_DIR_DEFAULT; its python
    by mesh3d_python, default <dir>/venv/Scripts/python.exe). Every NPC of
    map 1453 gets action M on its detail page while the planner
    (<dir>/code/meshnav.py) and a walk grid (<dir>/out/walkgrid_dd.npz or
    walkgrid.npz) are
    there (else one line says what is missing and M is not offered). M runs
    "meshnav.py plan --npc <id> --out <file>" (no game input), shows start
    point, length, climbs and doors; live: the go to the plan's start point
    (navgo_wait.sh, as action C), then bash hand_1126/meshgo.sh <id>, then
    one 'mesh_route' row (verdict from the MESHGO_END line). --report counts
    the NPCs reached on the 3D map apart, and the goal line counts program,
    hand route and 3D map once per NPC. --mesh-round plans (and with --live
    runs) several NPCs nearest-first with the stop rules of --hand-round.
  * (menu b7, 2026-11-26) action S on the detail page of NPCs that walk
    (way points in data/cmangos_classicdb/patrol_points.tsv, or an area
    walker named by "seekplan.py walkers"): "seekplan.py loop --npc <id>
    --outdir <dir>" (no game input) shows mode, loop length, chunks, worst
    meeting time and time limit; live: the go to the plan's start point
    when it is a known point, then SEEK_PLAN_DIR=<dir> SEEK_RECORD=0 bash
    hand_1126/seek.sh <id>; one 'seek' row (verdict from the SEEK_END
    line), counted with the 3D map routes. --seek-round runs several.
    data/npcmenu/npc_notes.tsv (npc_id, state, date, note): states the
    owner reads at a glance (absent: checked by picture, not on this
    server; nointeract: present, cannot be interacted with), shown on the
    lists and the detail page; --report adds a line that leaves the absent
    ones out, next to the unchanged strict goal line. A note row never
    changes how an NPC is recorded as reached. Action M passes
    MESHGO_RECORD=0 (the menu writes its one mesh_route row) and --report
    counts a hand route that meshgo.sh registered (note "meshgo ...") as a
    3D map result when a 3D map row reached that NPC.
  * (menu b8, 2026-11-26) npc_notes.tsv state 'timed' (appears only at
    certain times, not there now). absent and timed (NOTRUN_STATES) cannot
    be run: the lists draw the row grey (SGR 90, only when the menu draws
    with escape sequences) and always add a text tag; the detail page lists
    every action refused with the reason and starts on "back"; --hand-round,
    --mesh-round and --seek-round leave them out with one line, also when
    named in --ids (refused). No override flag: edit or delete the notes
    row. nointeract stays runnable. --report's second goal line leaves out
    every not-runnable NPC, listed by state (all absent: the b7 line).
  * (menu b9, 2026-11-27) --hand-round --fast (FAST_PARTS): the launcher
    starts at the go's final result line (needs the b9 navgo.sh), transfers
    between groups on the 3D map (mesh_transfer.py; action 'transfer' rows
    in menu_runs.tsv, counted by nothing in --report), a stalled way in is
    walked back and the round goes on. Without --fast nothing changed.
  * (travel, 2026-12-02; the account owner's order "routes out of
    Stormwind: the tram to Ironforge, Goldshire", and the way back from
    Goldshire) data/npcmenu/travel_<map>.tsv: key, need_map, end_map, script
    (relative to wowhelper/). Its routes are the group TRAVEL_GROUP_KEY,
    shown FIRST in the city's district list (texts travel_group,
    travel_item_<key>, travel_line_<key> of ui_text.tsv). They are not
    NPCs: no talk, no stand, no npc id lookups. A route's page has one plain
    line and one entry (start); its start runs the gate of every start
    (Menu._confirm_once: the strip read with the route's need_map, the stay
    and place checks, the stop note; Menu._live_gate: the latch, the
    pre-flight, the busy wait, the lock), then bash <script> with
    MENU_LIVE_PID=<this menu's pid> (the scripts accept menu_live.lock only
    when its first word is that pid), its output in
    logs/nav2/menu_travel_<key>_<MMDD_HHMMSS>.txt between a 'start ...' and
    an 'exit=<rc> HH:MM:SS' line; one 'travel' row in menu_runs.tsv (npc id
    travel_<key>, counted by nothing in --report). The end line
    (TRAVEL_END code= why= pos= map=, or the scripts' END / REFUSED lines)
    gives the plain result: arrived, refused (the character did not move) or
    stopped. A position read on a route's need_map outside every city
    (Elwynn Forest) offers that city with one plain note.

Usage:
  python -B navmenu.py                 dry run menu
  python -B navmenu.py --live          real walks (asks before each one)
  python -B navmenu.py --report        last results per NPC, two-clean-rounds rule
  python -B navmenu.py --replay LOG    judge an existing driver log
  python -B navmenu.py --batch-record LOG --ids 1285,1432 [--batch-command TEXT]
                       [--navgo-exit N]
                                       record each NPC of a campaign log
                                       ('navgo_wait.sh LOG campaign --ids ...
                                       --revisit') as one visit row each
  python -B navmenu.py --hand-record --npc 5498 --result window [--note TEXT]
                                       record one hand visit made outside
                                       the menu (action hand)
  python -B navmenu.py --hand-round [--ids 1323,5386 | --unverified]
                       [--from X,Y] [--label NAME] [--live]
                                       (menu b5) replay the hand routes
                                       group by group, nearest start next;
                                       without --live only the plan
  python -B navmenu.py --hand-round --fast [--fast-parts early,transfer,recover] ...
  * (menu b10, 2026-11-27) --hand-round, every live round: the hand-play monitor held down for the whole round
    (BARWATCH_STOP made once, every go with NAVGO_KEEP_BWSTOP=1, barwatch.exe checked gone before every group);
    before every group two hud reads 2 s apart, and the round STOPS (never waits) when the character moved, an
    edit box is open, or the hud cannot be read; groups held in data/npcmenu/round_hold_1453.tsv are left out
    unless named in --ids, and portal routes (the mage tower tour) are always left out; one retry after a launcher
    code 8 only when its output proves that nothing was walked; never a go from inside a "levels" zone of nogo.tsv
    or off known ground (a 3D-map move-out with the part home, else the round stops with one line); quest-only NPCs
    of data/npcmenu/questonly_1453_hunter_1126.tsv ("nothing") are tagged and count as reached only with a selection
    proof (window, or silent how=hardkey / click / target). --fast-parts gains "home" (the 3D way home after a
    launcher code 5, a failed walk back, or a code 8 that walked). --water-src / --water-ignore name the water
    cells of the transfer checks.
                                       (menu b9) the same round with less
                                       standing: the script starts at the
                                       go's final result line, 3D map
                                       transfers between groups, walk back
                                       after a stalled way in
  python -B navmenu.py --mesh-round [--ids 1323,5386 | --missing]
                       [--from X,Y] [--label NAME] [--live]
                                       (menu b6) 3D map routes, nearest
                                       start next; without --live only the
                                       plan lines (start, length, doors)
  python -B navmenu.py --seek-round [--ids 3520,8666 | --walkers]
                       [--from X,Y] [--label NAME] [--live]
                                       (menu b7) meet walking NPCs (seek.sh),
                                       nearest plan start next; without
                                       --live only the plan lines
  python -B navmenu.py --selftest      quick internal checks
"""

import argparse
import csv
import datetime
import json
import math
import os
import navbw_owner as bw_file
import re
import shutil
import subprocess
import sys
import time
import traceback
import types
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import ironforge_preview  # noqa: E402
import navhome  # noqa: E402
import navlock  # noqa: E402
import navrisk  # noqa: E402
from navwalkout import WalkOutput
import npcmenu_store  # noqa: E402
import safety_latch  # noqa: E402

# navgo.sh / navgo_wait.sh carry map 1453 as a literal: a walk can only be started on these maps.
LAUNCHER_MAPS = (1453,)

RUN_COLUMNS = ["t_start", "t_end", "map_id", "npc_id", "action", "command",
               "log_name", "navgo_exit", "driver_exit", "verdict", "hard_stop",
               "reason", "seconds", "walked_yd"]

# targets.tsv state -> menu class
STATE_CLASS = {
    "visited": "reached", "silent": "reached", "no_dialogue": "reached",
    "todo": "never",
    "unreached": "unreach", "failed": "unreach", "not_found": "unreach",
    "needs_demo": "unreach", "wrong_npc_answers": "unreach",
    "no_label": "unreach", "wrong_floor_suspected": "unreach",
    "skip": "blocked", "avoid_area": "blocked", "event": "blocked",
}
BLOCKED_STATES = ("skip", "avoid_area", "event")
# a start is allowed only for these classes (a whitelist: an unknown or empty
# state is refused, since visit would force it)
STARTABLE_CLASSES = ("reached", "never", "unreach")
CLASS_ORDER = {"reached": 0, "never": 1, "unreach": 2, "blocked": 3,
               "notlisted": 4, "nodata": 5, "unknown": 6,
               "unreadable": 7}     # (menu int8, F18) targets.tsv there but not readable

# verdict words that mean "the NPC was reached" (action visit only)
REACHED_VERDICTS = ("visited", "silent", "no_dialogue", "editbox")
# verdict words of a start that never walked: left out of the two-clean rule
NO_WALK_VERDICTS = ("refused", "gave_up", "usage", "nolog", "dryrun",
                    "closed")       # (menu int6, M19) a walk cut by closing the menu window: not counted as a try

# executors and scripts that control the character (besides the one named in
# data/nav/config.json and every nav_*.exe except the read-only recorder)
BUSY_EXES = ("wowhelper.exe", "wowhelper_new.exe", "hunt.exe", "guard.exe")
# (menu b5 review) menu_round_batch.sh too: between two batches no navgo runs, but the round does
BUSY_SCRIPTS = ("navgo.sh", "navgo_wait.sh", "menu_round_batch.sh")
# (menu b3, 2026-11-26) hand_1126/: the hand route scripts of hand_routes.tsv control the character too
BUSY_SCRIPT_DIRS = ("/tram_hand/", "/elwynn_hand/", "/hand_1126/")


def state_class(state):
    """targets.tsv state word -> menu class. Unknown words give 'unknown'
    (refused); the three blocked words match in any case."""
    s = (state or "").strip()
    if s in STATE_CLASS:
        return STATE_CLASS[s]
    if s.lower() in BLOCKED_STATES:
        return "blocked"
    return "unknown"

STAMP_PLACEHOLDER = "MMDD_HHMMSS"

DEFAULT_CONFIG = {"enabled_maps": [1453], "side": "A",
                  "default_action": "visit", "page_size": 20,
                  # (menu b3, 2026-11-26) the open decisions of the district table, as settings:
                  # district_labels overrides label_zh of districts_<map>.tsv; canal_own_district
                  # false lists a canal NPC under the district of its near:<key> hint
                  "district_labels": {}, "canal_own_district": True,
                  # (menu int4, 2026-11-27) the dead screen offers the corpse run (navgo_wait.sh ... corpserun); false in
                  # data/npcmenu/menu_config.json ("corpse_run": false) leaves it out (the dead screen stays)
                  "corpse_run": True}

# (travel, 2026-12-02) the routes out of a city (data/npcmenu/travel_<map>.tsv): the group TRAVEL_GROUP_KEY, shown first
# in the city's district list; one script per route, started with bash through TRAVEL_WRAP, which writes the 'start ...'
# first line and the 'exit=<rc> HH:MM:SS' last line of its log (the two lines navgo.sh writes in the walking program's
# logs, so that the log watchers see a route the same way)
TRAVEL_FILE = "travel_%d.tsv"
TRAVEL_ACTION = "travel"            # the menu_runs.tsv action (counted by nothing in --report); log menu_travel_<key>_<stamp>
TRAVEL_GROUP_KEY = "_travel"        # the group's key in the district list (no row of districts_<map>.tsv has it)
TRAVEL_ID_PREFIX = "travel_"        # the npc id column of a route's rows: travel_<key> (no NPC has such an id)
TRAVEL_PID_ENV = "MENU_LIVE_PID"    # this menu's pid, for the scripts' menu_live.lock handshake (its own starts only)
RX_TRAVEL_KEY = re.compile(r"^[a-z][a-z0-9]{0,23}$")
TRAVEL_WRAP = ("echo \"start $(date '+%Y-%m-%d %H:%M:%S') travel $2 $1 (menu)\"; bash \"$1\"; rc=$?; "
               "echo \"exit=$rc $(date +%H:%M:%S)\"; exit $rc")

# (menu b3, 2026-11-26) hand routes: scripts the walking program cannot plan yet
# (wowhelper/hand_1126/mage_tower_tour.sh reached 5498, 331, 5497, 2485, 5694 at 02:59-03:04)
HAND_ROUTE_COLUMNS = ["npc_id", "script", "start_x", "start_y", "note"]
# one line per NPC of a hand script: "<time> npc <id>: interact2 result=<word> ..."
RX_HAND_NPC = re.compile(r"\bnpc (\d+):([^\n]*)")
RX_HAND_RESULT = re.compile(r"interact2 result=([A-Za-z_]+)")
HAND_REACHED_RESULTS = ("window", "silent")
HAND_VERDICT_REACHED = "reached"
HAND_VERDICT_FAILED = "failed"


def parse_hand_output(text, ids=None):
    """The per-NPC lines of a hand script's output. Returns [(npc_id, result
    word, line)] in output order, the last line of each NPC only; with ids,
    only those NPCs. A line without 'interact2 result=' gives 'noresult'."""
    found = {}
    order = []
    for m in RX_HAND_NPC.finditer(text or ""):
        nid = m.group(1)
        if ids is not None and nid not in ids:
            continue
        mr = RX_HAND_RESULT.search(m.group(2))
        word = mr.group(1) if mr else "noresult"
        line = text[text.rfind("\n", 0, m.start()) + 1:m.end()].strip()
        if nid not in found:
            order.append(nid)
        found[nid] = (word, line)
    return [(nid, found[nid][0], found[nid][1]) for nid in order]


def hand_script_path(wowhelper, script):
    """(menu b3 review, 2026-11-26) The absolute path of a hand_routes.tsv
    script, or None when it is not a plain relative path inside wowhelper/
    (absolute, a drive letter, a '..' part or a link out of the folder are
    refused, so the menu never starts a file from elsewhere)."""
    s = (script or "").strip()
    if not s or ":" in s or s.startswith("/") or s.startswith("\\") or os.path.isabs(s):
        return None
    if ".." in s.replace("\\", "/").split("/"):
        return None
    root = os.path.realpath(wowhelper)
    full = os.path.realpath(os.path.join(root, s))
    try:
        if os.path.commonpath([root, full]) != root or full == root:
            return None
    except ValueError:
        return None
    return full


def hand_verdict(word):
    """(verdict, reason) of one hand result word."""
    if word in HAND_REACHED_RESULTS:
        return HAND_VERDICT_REACHED, "result=" + word
    return HAND_VERDICT_FAILED, word


# (menu b5, 2026-11-26) a hand route replayed from the menu (detail page or --hand-round) is recorded as its own
# action, apart from the 'hand' rows of --hand-record (a walk made outside the menu, once)
HAND_ROUTE_ACTION = "hand_route"
HAND_ACTIONS = ("hand", HAND_ROUTE_ACTION)
# the last line of hand_1126/route_talk.sh v2 and of the launchers written for it
RX_RT_END = re.compile(r"ROUTE_TALK_END code=(\d+) why=([A-Za-z_]+) pos=(\S*)")
# route_talk.sh v2 exit codes (documentation; menu b5 review: a script without a ROUTE_TALK_END line gets the
# word 'exit' and only its rc 0 lets a round go on, since other scripts use other codes)
RT_CODES = {0: "done", 1: "missed", 2: "noroute", 3: "stop", 4: "flags", 5: "notback", 6: "notstart",
            7: "nopos", 9: "usage"}
RT_NOROUTE = 2
# --hand-round goes on only after these codes (and only when the script ended within ROUND_END_YD of the group's
# start point); every other code, route not arrived (2) included, ends the round at once (menu b5 review)
ROUND_GO_ON = (0, 1)
ROUND_END_YD = 6.0
ROUND_MARK = "ROUND_RUNNING"        # data/npcmenu/ROUND_RUNNING, the convention of menu_round_batch.sh
ROUND_STOP_NAME = "ROUND_STOP"      # data/npcmenu/ROUND_STOP
# a token in a hand_routes.tsv note: [round:last] = run in the last part of a --hand-round (routes with drops that
# may be one-way: a 'not back' there costs only the groups after it); [round:skip] = never in a --hand-round unless
# named in --ids (e.g. a patrol path that passes a no-go circle)
RX_ROUND_TAG = re.compile(r"\[round:(last|skip)\]")
RX_LAST_POS = re.compile(r"(?:pos=| at )(-?\d+\.\d+),(-?\d+\.\d+)")

# (menu b9, 2026-11-27) --hand-round --fast: three parts, each can be chosen with --fast-parts (default all three)
#   early    the group's launcher starts as soon as the go's driver log shows "go: arrived" followed by the round 42
#            marker line (navdrive.py go_command: no executor step follows; only the map build and the cache save are
#            left); the go's exit code is collected and its row written after the launcher. Needs the b9 navgo.sh
#            (NAVGO_KEEP_BWSTOP: BARWATCH_STOP is not removed while the launcher walks).
#   transfer between groups a route on the 3D map (mesh_transfer.py, planned in the background at idle priority) is
#            walked with hand_1126/h.sh route instead of the walking program's go, when the character stands within
#            TRANSFER_FROM_YD of the route's first point; the go is skipped when it then stands within
#            TRANSFER_ARRIVE_YD of the launcher's start point; every other case falls back to the go
#   recover  a way in that stalled (launcher code 2, "route in: result=stall|timeout") is walked back along the
#            points passed (the rule of hand_1126/verify_loop.sh v2), the group counts as failed, the round goes on
FAST_PARTS = ("early", "transfer", "recover", "home")      # (menu b10) + home
REPORT_FIRST_TEXT = "report first: the result line above is final; no executor step follows"
NAVGO_KEEP_TOKEN = "NAVGO_KEEP_BWSTOP"
WATCH_EARLY = "early"                   # Menu.watch's rc when its 'until' test ended the watch (process still alive)
TRANSFER_ACTION = "transfer"            # menu_runs.tsv action of a b9 transfer (counted by nothing in --report)
TRANSFER_SCRIPT = "mesh_transfer.py"    # relative to wowhelper/
TRANSFER_HSH = ("hand_1126", "h.sh")
TRANSFER_FROM_YD = 2.0                  # walk2 refuses a route whose first segments are more than 3 yd away (toofar)
TRANSFER_ARRIVE_YD = 2.5                # route_talk.sh refuses beyond RT_START_YD (default 3 yd): 0.5 yd margin
TRANSFER_PLAN_TIMEOUT = 900             # seconds for the planner without --live (it loads the grid once)
BACK_START_YD = 3.0                     # verify_loop.sh: the walk back starts only this close to where the walk stopped
BACK_END_YD = 2.0                       # ... and counts only when it ends this close to the route's first point
BACK_TIMEOUT = 60
TRANSFER_FAILS_STOP = 2                 # failed transfers in a row that end the round
GROUP_FAILS_STOP = 4                    # failed groups in a row that end the round (verify_loop.sh)
HUD_FLAGS_BAD = 0x3a0                   # flags1 bits falling / swimming / dead (verify_loop.sh, pick_lib.sh)
HUD_FALLING_BIT = 0x200                 # (b9 fix) navmap.py F1_FALLING = 9: ignored while the character stands still
# (menu int4, 2026-11-27) dead / ghost as the walking program reads them (navdrive.py cr_hud: flags1 & (1 << navmap.F1_DEAD),
# flags1 & (1 << navmap.F1_GHOST)); navmap.py: F1_DEAD = 5, F1_GHOST = 6. Copied here so that the menu does not import
# the walking program's modules; navmenu_test.py test_menu_int4_flag_bits_match_navmap reads navmap.py's line and fails
# when the values there change. A released ghost carries both bits (0x20067 at 19:36 today), a body only the dead bit
# (0x00427 at 19:33:50).
F1_DEAD_BIT = 1 << 5
F1_GHOST_BIT = 1 << 6
CORPSE_ACTION = "corpserun"             # (menu int4) menu_runs.tsv action of a corpse run started from the dead screen
CORPSE_REC_MAX_AGE = 3 * 3600           # (menu int4) seconds: records (demo_*_after.csv, walk2_*.csv) older than this are not read
CORPSE_REC_MAX_FILES = 16               # (menu int4) at most this many of the newest records are read
CORPSE_GAP_MS = 3000                    # (menu int4) an alive row and the dead row after it: at most this far apart in one record
CORPSE_OVERLAP_S = 2.0                  # (menu int4) slack between the row times of two records (estimated from the file times)
CORPSE_JSON_SLACK = 5.0                 # (menu int4) last_death.json: an alive row more than this after its time = stale
REZ_ACCEPT_YD = 40.0                    # (menu int4) navdrive.py corpserun --accept refuses beyond 40 yd from the corpse
RETRY_MOVED_YD = 3.0                    # (menu int4) the retry of a place-bound stop: the character moved at least this far
RX_CR_RESULT = re.compile(r"^(?:\d{4}-\d\d-\d\d \d\d:\d\d:\d\d )?corpserun result=([a-z_]+) ?(.*)$", re.M)
RX_CR_FLED = re.compile(r"^(?:\d{4}-\d\d-\d\d \d\d:\d\d:\d\d )?corpserun: combat after the resurrection; fled", re.M)
RX_REZ_LOOK = re.compile(r"the ghost stands (\d+(?:\.\d+)?) yd from the corpse at (-?\d+\.\d+),(-?\d+\.\d+)")
RX_NOTE_POS = re.compile(r"^position \((-?\d+(?:\.\d+)?), (-?\d+(?:\.\d+)?)", re.M)
RX_NOTE_AT = re.compile(r"\b(?:at|start) (-?\d+\.\d+),(-?\d+\.\d+)")
RX_FLAGS1 = re.compile(r"\bflags1=(0x[0-9A-Fa-f]+)")
REC_STOP_WAIT = 8                       # (b9 fix) seconds to wait for an old recorder to end (navgo.sh step 1)
RX_HS_RESULT = re.compile(r"\bresult=([a-z_]+)")
RX_HS_IDX = re.compile(r"\bidx=(\d+)/(\d+)")
RX_HS_POS = re.compile(r"\bpos=(-?\d+\.\d+),(-?\d+\.\d+)")
RX_RT_ROUTE = re.compile(r"route_talk v\d+ npc=\d+ route=(\S+)")
RX_RT_IN = re.compile(r"route in: ([^\n]*)")
RX_LAUNCH_RT = re.compile(r"^[^#\n]*\broute_talk\.sh\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)", re.M)
RX_NAVGO_FPS = re.compile(r'\[ "\$R" -lt (\d+) \]')
RX_CAPTURES = re.compile(r"captures=\d+ \(([\d.]+)/s\)")
# (menu b10, 2026-11-27) one round logic out of menu b9 and hand_1126/verify_loop.sh (see wowhelper_dev/menu_b10)
BW_DOWN_READS = 25                      # verify_loop.sh bw_down: the process list read once a second, 25 times at most
MOVE_GUARD_GAP = 2                      # seconds between the two hud reads of the guard before every group / walk
HOLD_FILE = "round_hold_1453.tsv"       # data/npcmenu: kind (hold | refuse), key (npc id or script), reason
EXIT_FILE = "exit_points_1453.tsv"      # data/npcmenu: kind (exit | proven), zone, x, y, z, evidence
QUESTONLY_FILE = "questonly_1453_hunter_1126.tsv"   # data/npcmenu (chase, 2026-11-26): npc_id, name_zh, class
QO_NOTHING = "nothing"
QO_PROOF_HOWS = ("hardkey", "click", "target", "look")   # interact2 silent how=... that prove a hard selection
# (walkers4, 2026-11-27) + "look": hand_1126/seek.sh prints "SEEK select npc=<id> result=silent how=look seen=.."
# only for the ids of data/npcmenu/select_reach_1453.tsv (the account owner's decision 4.b: walking NPCs with no
# window count as reached when selected), when a label click of its look made that NPC the hud target
QO_TAG_DEFAULT = u"\u3014\u53ea\u6709\u4efb\u52d9\u3015"
QO_REPORT_DEFAULT = (u"\u53ea\u6709\u4efb\u52d9\u3001\u9019\u500b\u89d2\u8272\u6c92\u4e8b\uff1a{n} \u4f4d\uff0c"
                     u"\u9078\u5f97\u4e2d\uff08\u6709\u8b49\u64da\uff09{a}\uff0c\u8d70\u5230\u4f46\u6c92\u8b49"
                     u"\u64da {b}\uff0c\u6c92\u8d70\u5230 {c}")
QO_MISSING_DEFAULT = (u"\uff08\u53ea\u6709\u4efb\u52d9\u7684\u8868 {f} {st}\uff1a\u6c92\u6709\u6a19\u8a18\uff0c"
                      u"\u7167\u4e00\u822c\u898f\u5247\u7b97\uff09")
RT_NOTBACK = 5
RT_BARWATCH = 8
RECOVER_WORDS = ("stall", "timeout", "waterahead")  # (b10) waterahead: verify_loop.sh v4 (01:12, 1308, walked back)
OFFROUTE_YD = 3.0                       # (b10) offroute walk back: at most this far from the nearest passed segment
CSV_TAIL_ROWS = 10                      # (b10) offroute walk back: no falling / swimming / dead bit in these rows
HOME_ARRIVE_YD = 1.5                    # verify_loop.sh mesh_back: arrived this close to the start point
HOME_LAST_MAX_YD = 8.0                  # ... a straight last walk only for 1.5 - 8 yd
STALL_BLOCK_R = 1.0                     # (b10) the stall spot closed for the 3D way home (in the planner only)
STALL_BLOCK_AHEAD = 1.0                 # ... this far ahead of the stall position toward the point walked to
KNOWN_START_YD = 2.5                    # (b10) a go may start without a probe this near a known start point
PROVEN_YD = 1.0                         # (b10) a move-out may start inside a levels zone only this near a proven point
RECHECK_SAME_YD = 0.3                   # (b10 fix C1) the guard after a probe / move-out must see this same spot
SINGLE_PLAN_TIMEOUT = 300               # (b10) seconds for one home / moveout / probe job (grid load 3 s, walked.tsv)
SINGLE_WAIT_S = 120                     # (b10) wait at most this long for the background transfer planner to end
PORTAL_MARK = "mage_tower_tour"         # (b10) launchers that walk through portals: never in a round (critique M4)
RX_HOW = re.compile(r"\bhow=([A-Za-z_]*)")
RX_RT_BACK = re.compile(r"route back: ([^\n]*)")
RX_RT_WAYBACK = re.compile(r"way back: (\S+\.txt)")
RX_LOGCSV = re.compile(r"\blog=(\S+\.csv)")
# (callers_x25, 2026-11-27) executor round 25 (wowhelper_dev/x25): a sending step that ran without fresh frames ends
# "blindgap" and writes the latch file <repo>/logs/nav2/nav_blind.flag; every later round-25 sending step then
# refuses ("<step> result=blindgap reason=latch (nothing sent; ...)") until the main session has looked at the
# character and deleted the file. After a blindgap nothing may be walked: the rounds stop, no walk back, no way home.
BLIND_WORD = "blindgap"
BLIND_FLAG_REASON = "blindflag"         # the reason word of a round / action refused because the latch file exists
BLIND_FLAG_NAME = "nav_blind.flag"
TRANSFER_STOP_WORDS = ("blindgap", "water", "fall")     # the b9 transfer: the round stops, no walk back
RX_BLIND_ANY = re.compile(r"\b(?:result|why)=[A-Za-z_]*blindgap")


def blind_flag_paths(paths):
    """(callers_x25) Where the round-25 latch file can be: <repo>/logs/nav2/nav_blind.flag resolved from the menu's
    own wowhelper folder (the executor writes <exe folder>/../logs/nav2/nav_blind.flag), and the menu's logs folder
    (--logs-dir) when that differs. Never resolved from the current directory."""
    out = [os.path.join(os.path.dirname(os.path.abspath(paths.wowhelper)), "logs", "nav2", BLIND_FLAG_NAME)]
    p2 = os.path.join(os.path.abspath(paths.logs), BLIND_FLAG_NAME)
    if os.path.normcase(os.path.normpath(p2)) != os.path.normcase(os.path.normpath(out[0])):
        out.append(p2)
    return out


def blind_flag(paths):
    """(callers_x25) (path, first line) of the first latch file that exists, else None. Never raises."""
    for p in blind_flag_paths(paths):
        try:
            if not os.path.exists(p):
                continue
        except (OSError, ValueError):
            continue
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                first = (f.readline() or "").strip()
        except (OSError, IOError):
            first = "(unreadable)"
        return p, _ascii(first)[:240]
    return None


def blind_flag_text(bf):
    """(callers_x25) The one line of a refusal / stop because the latch file exists."""
    return ("%s: %s exists (%s): a step of the executor ran without fresh frames; nothing is sent while it exists; "
            "look at the character, then delete that file" % (BLIND_FLAG_REASON, bf[0], bf[1] or "empty"))


def blind_gap_text(paths):
    """(callers_x25) The one line after a step that ended blindgap (or was refused by the latch)."""
    return "blindgap: look at the character, then delete %s" % blind_flag_paths(paths)[0]


def blind_seen(text):
    """(callers_x25) True when a launcher's / walk's output shows a blindgap anywhere: a verdict line 'npc <id>:
    interact2 result=..blindgap', an end line (ROUTE_TALK_END / MESHGO_END / SEEK_END / CHASE_END) whose why is or
    contains blindgap, or any walk / refusal line with result=blindgap. Only round 25 prints that word."""
    return bool(RX_BLIND_ANY.search(text or ""))


def first_how(line):
    """(menu b10) The first how= word of an interact2 line ('' when there is none). The launcher lines carry two
    (critique N2: '... how=hardkey ... sight_state=key how= '): the first one is interact2's own."""
    m = RX_HOW.search(line or "")
    return m.group(1) if m else ""


RX_WRONG_NPC = re.compile(r"\bwrong_npc=([^\s]+)")
RX_RT_REACHED = re.compile(r"ROUTE_TALK reached:\s*([^\r\n]+)")


def wrong_npc_val(line):
    """(round 7 item 1) Non-empty wrong_npc= token on an interact2 verdict line (ignoring '-'), else ''."""
    m = RX_WRONG_NPC.search(line or "")
    if not m:
        return ""
    v = m.group(1).strip()
    return "" if v in ("", "-") else v


def rt_reached_ids(text):
    """(round 7 item 1) Set of NPC ids listed on the last 'ROUTE_TALK reached: ... of N' line, or None if absent."""
    hits = RX_RT_REACHED.findall(text or "")
    if not hits:
        return None
    body = hits[-1].split(" of ", 1)[0].strip()
    if not body or body.lower() == "none":
        return set()
    return set(tok for tok in body.split() if tok.isdigit())


def qo_proof(word, line):
    """(menu b10) (proven, how) of one hand result for a quest-only NPC: a window, or silent with the first how= in
    QO_PROOF_HOWS (the NPC was the hard target in reach: WowHelperNav.cs NavHardKeyGate) and no wrong_npc=.
    silent how=soft, a wrong_npc= hit, or a silent line without how= is no proof."""
    if word == "window":
        return True, "window"
    if wrong_npc_val(line):
        return False, "wrong_npc"
    how = first_how(line)
    if word == "silent" and how in QO_PROOF_HOWS:
        return True, how
    return False, how or "-"


def load_questonly(data_dir):
    """(menu b10) ({npc id: (class, detail)}, state): state 'ok', 'missing' or 'unreadable'. Lines starting with '#'
    are comments; the header has npc_id and class. A missing or unreadable table gives no tags and changes no
    verdict (the general rule counts), and the menu says so: it can never skip or grey an NPC."""
    p = os.path.join(data_dir, QUESTONLY_FILE)
    if not os.path.exists(p):
        return {}, "missing"
    out = {}
    try:
        with open(p, "r", encoding="utf-8") as f:
            lines = [ln.rstrip("\n").rstrip("\r") for ln in f if not ln.startswith("#")]
    except (OSError, IOError, UnicodeDecodeError):
        return {}, "unreadable"
    if not lines:
        return {}, "unreadable"
    head = lines[0].split("\t")
    if "npc_id" not in head or "class" not in head:
        return {}, "unreadable"
    ii, ic = head.index("npc_id"), head.index("class")
    idt = head.index("detail") if "detail" in head else None
    for ln in lines[1:]:
        a = ln.split("\t")
        if len(a) <= max(ii, ic) or not a[ii].strip().isdigit():
            continue
        out[a[ii].strip()] = (a[ic].strip(), a[idt].strip() if idt is not None and idt < len(a) else "")
    return out, "ok"


def read_hold(path):
    """(menu b10) data/npcmenu/round_hold_1453.tsv -> ({key: (kind, reason)}, error). key = an npc id or a script
    path as in hand_routes.tsv; kind hold (left out of a round unless named in --ids) or refuse (always left out).
    A missing or unreadable file gives (None, why): a live round refuses then (a lost hold file must not let 1308's
    misread water or a portal route into the round)."""
    if not os.path.exists(path):
        return None, "%s is missing (install it with menu b10)" % path
    try:
        rows = read_tsv(path)
    except (OSError, IOError, UnicodeDecodeError) as e:
        return None, "%s cannot be read: %s" % (path, e)
    out = {}
    for r in rows:
        kind, key = (r.get("kind") or "").strip(), (r.get("key") or "").strip()
        if kind not in ("hold", "refuse") or not key:
            return None, "%s: a row without kind hold / refuse or without a key" % path
        out[key] = (kind, (r.get("reason") or "").strip())
    return out, ""


def group_hold(wowhelper, script, ids, hold, named):
    """(menu b10) (why, warn) for one group: why = the reason it is left out of the round ('' = it runs), warn = a
    line to print when a held group runs because it was named in --ids."""
    sp = hand_script_path(wowhelper, script)
    txt = Menu._read(sp) if sp else ""
    if PORTAL_MARK in script or PORTAL_MARK in txt:
        return ("refused: a portal route (%s): walk2 does not end its walk on the portal jump and kept steering for "
                "15 s after the exit portal at 01:22 (walk2_2959.csv); not in a round until the executor ends a walk "
                "on a jump; run it by hand" % PORTAL_MARK), ""
    for key in [script] + list(ids):
        if hold and key in hold:
            kind, reason = hold[key]
            if kind == "refuse":
                return "refused by %s: %s" % (HOLD_FILE, reason), ""
            if set(ids) & set(named):
                return "", "held group run because it was named in --ids: %s" % reason
            return "held by %s (name it in --ids to run it): %s" % (HOLD_FILE, reason), ""
    return "", ""


def read_levels(nogo_path):
    """(menu b10) [(cx, cy, r)] of the 'levels' rows of nogo.tsv (multi-floor places where navdrive refuses to start
    without floor continuity: HARD STOP level_unknown)."""
    out = []
    if not os.path.exists(nogo_path):
        return out          # navdrive reads the same file: without it there is no levels zone for it either
    try:
        for r in read_tsv(nogo_path):
            if (r.get("kind") or "").strip() == "levels":
                a = [fnum(t) for t in (r.get("coords") or "").split()]
                if len(a) == 3 and None not in a:
                    out.append((a[0], a[1], a[2]))
    except (OSError, IOError, UnicodeDecodeError):
        return None
    return out


def in_levels(levels, xy):
    for cx, cy, r in levels or []:
        if yd_between(xy, (cx, cy)) <= r:
            return (cx, cy, r)
    return None


def read_exit_points(path):
    """(menu b10) data/npcmenu/exit_points_1453.tsv -> ([exit dicts], [proven (x, y)]) or (None, None). An exit row
    names its zone as 'levels <cx> <cy> <r> ...'."""
    try:
        rows = read_tsv(path)
    except (OSError, IOError, UnicodeDecodeError):
        return None, None
    exits, proven = [], []
    for r in rows:
        x, y = fnum(r.get("x")), fnum(r.get("y"))
        if x is None or y is None:
            continue
        if r.get("kind") == "proven":
            proven.append((x, y))
        elif r.get("kind") == "exit":
            z = (r.get("zone") or "").split()
            if len(z) >= 4 and z[0] == "levels" and None not in [fnum(t) for t in z[1:4]]:
                exits.append({"zone": (fnum(z[1]), fnum(z[2]), fnum(z[3])), "xy": (x, y)})
    return exits, proven


def read_start_nogo(nogo_path):
    """(menu int6, M01) The nogo.tsv shapes the walking program refuses to start inside (navdrive.py
    check_start_inside: navmap.in_hazard_shape = the hazard circles / polygons and the obstacle fields), as
    [{'kind': 'circle', 'x', 'y', 'r', 'cat', 'reason'} | {'kind': 'poly', 'pts', 'cat', 'reason'}]. A field is
    included although navdrive lets a start on the executor's own clean line inside it go (the menu cannot see those
    lines). [] when the file is missing; None when it cannot be read."""
    if not os.path.exists(nogo_path):
        return []
    out = []
    try:
        rows = read_tsv(nogo_path)
    except (OSError, IOError, UnicodeDecodeError):
        return None
    for r in rows:
        kind = (r.get("kind") or "").strip()
        nums = [fnum(t) for t in (r.get("coords") or "").split()]
        if not nums or None in nums:
            continue
        if kind.startswith("noexplore") or kind in ("nostep", "levels", "avoid", "wcircle", "wpoly"):
            continue
        cat = "field" if kind == "field" else "hazard"
        if (kind == "field" or kind == "circle") and len(nums) >= 3:
            out.append({"kind": "circle", "x": nums[0], "y": nums[1], "r": nums[2], "cat": cat,
                        "reason": r.get("reason", "") or ""})
        elif kind == "poly" and len(nums) >= 6 and len(nums) % 2 == 0:
            out.append({"kind": "poly", "pts": list(zip(nums[0::2], nums[1::2])), "cat": cat,
                        "reason": r.get("reason", "") or ""})
    return out


def _point_in_poly(x, y, pts):
    inside = False
    j = len(pts) - 1
    for i in range(len(pts)):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def start_nogo_hit(shapes, xy):
    """(menu int6, M01) The first shape of read_start_nogo that holds the map point xy, else None."""
    for sh in shapes or []:
        if sh["kind"] == "circle":
            if yd_between(xy, (sh["x"], sh["y"])) <= sh["r"]:
                return sh
        elif _point_in_poly(xy[0], xy[1], sh["pts"]):
            return sh
    return None


def read_avoid_nogo(nogo_path):
    """(avoid_named, 2026-11-28) The keep-away areas of a nogo.tsv (kind avoid, NAV2_SPEC section 12.3), as
    [{'kind': 'circle', 'x', 'y', 'r', 'coords', 'reason'} | {'kind': 'poly', 'pts', 'coords', 'reason'}] ('coords' =
    the row's coordinate words, the key of the area's words in ui_text.tsv). [] when the file is missing or
    unreadable."""
    out = []
    try:
        if not os.path.exists(nogo_path):
            return out
        rows = read_tsv(nogo_path)
    except (OSError, IOError, UnicodeDecodeError):
        return out
    for r in rows:
        if (r.get("kind") or "").strip() != "avoid":
            continue
        words = (r.get("coords") or "").split()
        nums = [fnum(t) for t in words]
        if not nums or None in nums:
            continue
        if len(nums) == 3:
            out.append({"kind": "circle", "x": nums[0], "y": nums[1], "r": nums[2], "coords": " ".join(words),
                        "reason": r.get("reason", "") or ""})
        elif len(nums) >= 6 and len(nums) % 2 == 0:
            out.append({"kind": "poly", "pts": list(zip(nums[0::2], nums[1::2])), "coords": " ".join(words),
                        "reason": r.get("reason", "") or ""})
    return out


def avoid_area_key(map_id, sh):
    """(avoid_named) The ui_text.tsv key of a keep-away area's own words: avoidarea_<map>_<x>_<y> of its
    centre (a circle) or of its first point (a polygon), two decimals, so that a change of the radius keeps the
    words."""
    if sh.get("kind") == "circle":
        x, y = sh["x"], sh["y"]
    else:
        x, y = sh["pts"][0]
    return "avoidarea_%s_%.2f_%.2f" % (map_id, x, y)


# (avoid_named) the actions the account owner may start for an NPC inside a keep-away area, by name, with a typed y
NAMED_ACTIONS = ("visit", "go", "mesh")
# the walking program's option word, the 3D map planner's option and meshgo.sh's setting of one start
NAMED_OPT = "--named-entry"
NAMED_ENV = "MESHGO_NAMED_ENTRY"
# the marks that show a component of the named entry is installed (navmenu reads the files; nothing is run)
NAMED_MARK_DRIVER = 'NAMED_ENTRY_OPT = "--named-entry"'
NAMED_MARK_MESHNAV = "def named_entry_refusal("
NAMED_MARK_MESHGO = "MESHGO_NAMED_ENTRY"
# (avoid_named fix round 1, F1) the walking program is started by name only when its own records hold a stand of his
# where a window opened (targets.tsv: a stand point, last result window) within this many yards of his point (the
# walking program's interact-key limit, navdrive.py TALK_SOFT_FAR_YD 5.3)
NAMED_STAND_YD = 5.3


def nogo_shape_place(sh):
    """(menu int6, M01) The place key of a nogo shape (NOGO_PLACES words in its reason; a field is 'field'), or ''."""
    if sh is None:
        return ""
    if sh.get("cat") == "field":
        return "field"
    low = (sh.get("reason") or "").lower()
    for word, place in NOGO_PLACES:
        if word in low:
            return place
    return ""


RX_NOTE_PATHPAREN = re.compile("[" + chr(0xff08) + "(][^" + chr(0xff09) + ")]*(?:logs/|how=|[.]png)[^" + chr(0xff09) + ")]*[" + chr(0xff09) + ")]")
RX_NOTE_WORDS = re.compile(r"\s*(?:logs/\S+|how=\S*)")


def clean_note(text):
    """(menu int6, M26) An npc_notes.tsv note for the owner's screen: the brackets that hold a file path or a program
    word (logs/..., how=..., *.png) are left out, and so are such words outside brackets."""
    t = RX_NOTE_PATHPAREN.sub("", text or "")
    t = RX_NOTE_WORDS.sub("", t)
    return re.sub(r"[ \t]{2,}", " ", t).strip()


def code8_nothing_walked(text, start, pos):
    """(menu b10, critique M3) True only when a launcher's code 8 provably walked nothing: every per-NPC line says
    result=barwatch with 'nothing walked' and the end position lies within TRANSFER_ARRIVE_YD of the group's start.
    route_talk.sh and the mage tour also end 8 AFTER walks (during the pick, before the way back)."""
    found = parse_hand_output(text)
    if not found or any(w != "barwatch" or "nothing walked" not in ln for nid, w, ln in found):
        return False
    pp = split_list(pos or "", ", ")
    if len(pp) != 2 or fnum(pp[0]) is None or fnum(pp[1]) is None or start is None:
        return False
    return yd_between((fnum(pp[0]), fnum(pp[1])), start) <= TRANSFER_ARRIVE_YD


def csv_tail_bad(path, n=CSV_TAIL_ROWS):
    """(menu b10, critique S1) True when one of the last n rows of a walk2 csv has a falling / swimming / dead bit,
    False when none has, None when the file cannot be read."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = [ln for ln in f.read().splitlines() if ln.strip()]
    except (OSError, IOError):
        return None
    if len(lines) < 2:
        return None
    head = lines[0].split(",")
    if "flags1" not in head:
        return None
    i = head.index("flags1")
    rows = lines[1:][-n:]
    for ln in rows:
        a = ln.split(",")
        if len(a) <= i:
            return None
        fb = flags_bad(a[i])
        if fb is None or fb:
            return True
    return False


def seg_yd(p, a, b):
    """(menu b10) distance in yd from p to the segment a-b (map 1453 scale)."""
    px, py = p[0] * 17.7, p[1] * 11.8
    ax, ay, bx, by = a[0] * 17.7, a[1] * 11.8, b[0] * 17.7, b[1] * 11.8
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0.0 if L <= 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def route_len_yd(pts):
    return sum(yd_between((float(pts[i - 1][0]), float(pts[i - 1][1])), (float(pts[i][0]), float(pts[i][1])))
               for i in range(1, len(pts)))


def go_final_arrived(text):
    """(menu b9) True when a driver log shows that the go's result is final and arrived: the last 'go:' line says
    arrived, the round 42 marker (REPORT_FIRST_TEXT) follows it, no HARD STOP line and no 'exec:' line (an executor
    step) after the go line. A go that ends without the marker (no walk was needed, or a leg that did not end
    cleanly) does not qualify: there walkmode:run is sent after the result line."""
    text = text or ""
    ms = list(RX_GO.finditer(text))
    if not ms or ms[-1].group(1) != "arrived" or RX_HARD.search(text):
        return False
    after = text[ms[-1].end():]
    return REPORT_FIRST_TEXT in after and "exec: " not in after


DRIVER_PRIO_DONE = ("report first: own priority lowered:", "report first: own priority left:")


def driver_prio_line(pending):
    """(r47, C2) The words after 'report first: own priority ' of the pending go's log when they say the driver
    lowered (or had no need to lower) its own priority after its last 'go:' line; '' otherwise (no such line, a
    'not lowered' line, no log, any read error)."""
    try:
        lp = (pending or {}).get("logpath")
        if not lp or not os.path.isfile(lp):
            return ""
        with open(lp, encoding="utf-8", errors="replace") as f:
            text = f.read()
        ms = list(RX_GO.finditer(text))
        if not ms:
            return ""
        for ln in text[ms[-1].end():].splitlines():
            s = ln.strip()
            s = re.sub(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ", "", s)
            if s.startswith(DRIVER_PRIO_DONE):
                return s[len("report first: own priority "):]
        return ""
    except Exception:       # noqa - the old path is the fallback
        return ""


# (menu ui6e, 2026-11-27) The interactive menu (the account owner at the keyboard, --live) gives control back at the
# walking program's final result instead of at the end of its process (today 2-3 minutes of map build and cache save
# after the result). Only for the detail page's actions A (visit), B (go), C (hand route: the go in front of the
# script) and M (3D-map route: the same). The rounds never set Menu._ui6e_live: their code paths are unchanged.
#   visit: the line 'campaign summary map <id> <stamp>' (navdrive.py Driver.summary) comes after the campaign's last
#          possible executor step (the closing walkmode:run of Driver._campaign) and after every result line; after
#          it navdrive.py runs only the held map build (defer_force), save_sim_state and the build cache save.
#   go:    the round 42 marker (REPORT_FIRST_TEXT, navdrive.py go_command) after a 'go: arrived' line with no 'exec:'
#          line after the go line (go_final_arrived); a go that fails or needs no walk prints no marker: the menu waits
#          for the end as before.
# Both: never when the log already has the 'exit=' line (the process is ending: the old path, byte for byte).
RX_SUMMARY = re.compile(r"^(?:\d{4}-\d\d-\d\d \d\d:\d\d:\d\d )?campaign summary map \d+", re.M)
EARLY_OFF_ENV = "NAVMENU_EARLY_RESULT"  # =0: the interactive actions wait for the walking program's end as before
BG_LEAVE_WAIT_S = 240                   # leaving the menu: wait at most this long for a finishing walking program
#                                         (today's housekeeping after the result: 184 s visit 5482, 145 s go 267118)
BG_CANCEL_KEYS = ("ESC", "q", "Q", "CTRL_C", "LEFT", "BACK")
# (menu int5, 2026-11-27) while the live menu waits for a key and a walk of it finishes in the background, the keyboard
# is polled this often (Menu._get_key) and the walk is collected as soon as it has ended, without a key (its row, the
# menu lock and menu_bg_walk.json released; found live: 19:51:05 -> 20:00:28 the lock stayed until the owner's key)
BG_KEY_POLL_S = 0.25
# (menu int7b, item 5b) navgo refused a start for a low capture rate (2026-11-28 and 02:34: the graphics card, the
# game rendered 8-11 pictures a second and recovered by itself): after the owner's key the menu tries the same start
# again every CAPWAIT_EVERY_S seconds (each try a whole fresh start) for at most CAPWAIT_MAX_S seconds. Only the actions
# whose refusal comes from navgo and that plan nothing before their start (a seek plans with a planner process first).
CAPWAIT_ACTIONS = ("visit", "go", "hand")
CAPWAIT_EVERY_S = 15
CAPWAIT_MAX_S = 360
# (r10, 2026-12-07 safety fix) A queued start (waiting for the previous walk's background map build, waiting for
# another program, or a confirmation screen left idle) expires after QUEUE_WAIT_MAX_S (5 min) or as soon as the game
# closes / strip becomes unreadable, so an old confirmation can never fire hours later when the game reopens.
QUEUE_WAIT_MAX_S = 300
QUEUE_GAME_POLL_S = 5.0
WOW_PROC_NAMES = ("wow.exe", "wowclassic.exe")


def _wow_running(procs):
    """(r10) True when a process list snapshot includes a running WoW client."""
    if not procs:
        return False
    return any((nm or "").lower() in WOW_PROC_NAMES for nm, _cl in procs)
# (menu int7b fix 1, review should-fix) a measured rate below this many pictures a second also names a minimised window
# or a sleeping display in the advice (a stated threshold, not a measurement: 2026-11-14 the capture fell to 2 a second
# with the display asleep)
CAPLOW_VERY_RATE = 5.0
# (menu ui6e fix, review note 7) a visit's early result waits for the summary's walked-distance line at most this
# many watch polls (the watch sleeps 0.5 s between two polls: 2 s), so that the result screen has the walked yards
EARLY_TAIL_POLLS = 4
# (menu ui6e fix, review should-fix 1 / note 4) data/npcmenu/<this>: the walk that finishes in the background, written
# when it goes there, removed when its row is written; a walk the owner left (a second q) is collected from it at the
# next start of the menu
BG_STATE_NAME = "menu_bg_walk.json"
ORPHAN_STALE_S = 1800       # a left walk whose log has no exit= line and was not written for this long: row anyway
PRIO_ENV = "NAVDRIVE_REPORT_FIRST_PRIO"     # (menu ui6e fix, review should-fix 1) navdrive.py round 47
# (startchecks, 2026-11-27) navgo_wait.sh's still reads for a start the owner has just confirmed in the menu's
# console (Menu.fast_wait_env): 2 still reads after the first = 3 reads, 0.5 s apart (navgo_wait.sh never takes
# fewer than 2 or a gap under 0.5 s); only when that answer is at most FAST_WAIT_KEY_AGE s old; NAVMENU_FAST_WAIT=0
# turns it off (navgo_wait.sh then reads 6 times 1 s apart as before)
FAST_WAIT_READS = "2"
FAST_WAIT_GAP = "0.5"
FAST_WAIT_KEY_AGE = 10.0
FAST_WAIT_OFF_ENV = "NAVMENU_FAST_WAIT"
# ----------------------------------------------------------------- (menu int6, 2026-11-27) the sweep's fix list
# flags1 bits of NavHud (navmap.py F1_COMBAT = 4, F1_SWIM = 7, F1_SUBMERGED = 8; NavHud.lua sets bit 11 when
# IsMounted()); the menu refuses a start on them (M04 / M23)
F1_COMBAT_BIT = 1 << 4
F1_SWIM_BIT = 1 << 7
F1_SUBMERGED_BIT = 1 << 8
F1_MOUNTED_BIT = 1 << 11
NOGO_FILE = "nogo.tsv"                  # data/nav/<map>/nogo.tsv (M01)
# the plain keys of a stop that is bound to the place the character stood (M01 / M02): the result / stop-note screen
# offers the 3D map from where the character stands (key m)
PLACE_KEYS = ("offgraph", "levels", "levelunknown", "nogo", "nogo_fishing_dock", "nogo_bank_ropes",
              "nogo_canal_water", "nogo_field")
# (menu int7c, item 5) the keys whose result screen offers m (the 3D map from where the character stands, with its own
# confirmation screen): PLACE_KEYS and the walking program's wrong_floor_suspected. Not used on the stop-note screen
# (its m also clears the note: only PLACE_KEYS there, as before).
M_OFFER_KEYS = PLACE_KEYS + ("wrongfloor",
                             # (menu int9, I1) the walking program's stand for him is a pocket of known ground (no way
                             # from it back to where the character stands): it did not go there; the 3D map is the way
                             "standpocket")
# (menu int9, I1) the plain keys of a default-way failure that the F07 rule (mesh_preferred) counts like a wrong floor
MESH_PREF_KEYS = ("wrongfloor", "standpocket")
SELECT_REACH_FILE = "select_reach_1453.tsv"     # (M13) walking NPCs that count as reached when selected
WALKER_RECENT_S = 24 * 3600             # (M13) a walker reached this recently is 'walkable'
STALE_REACH_S = 3 * 24 * 3600           # (M15) a reach older than this is said with its date
SEEKER_SCRIPTS = ("seek_", "chase_", "seek_launch")     # (M13) hand_routes.tsv scripts that seek a walking NPC
BUSY_POLL_S = 5.0                       # (M18) waiting for another program: the process list read this often
BLIND_ARCHIVE = "nav_blind_%s_cleared_by_owner.flag"    # (M05) logs/nav2/<this> (stamp %m%d_%H%M%S)
STOPFLAG_ARCHIVE = "nav_stop_%s_cleared_by_owner.flag"  # (M06)
WALK_NOW_NAME = "menu_walk_now.json"    # (M19) data/npcmenu/<this>: the walk this menu runs now (removed at its row)
CUT_VERDICT = "closed"                  # (M19) the row of a walk whose menu window was closed during it
CRASH_EXIT = 75                         # (M07) main's exit code after the crash screen (navmenu.bat: no second pause)
INTERACTIVE_STAY_DEFAULT = True         # (M21) menu_config.json interactive_stay_at_npc; (int6c, review should-fix
                                        #   d) off until the way out has run live and the owner has agreed: the int5
                                        #   ending (the scripts walk back to the route's start); (stay_window,
                                        #   2026-11-28) on: the owner asked that "go" stops with the window open
# (stay_window, 2026-11-28; the account owner 16:01: "why walk back? it should stop in the state with the dialogue
# window
# open") menu_config.json interactive_keep_window (default on; it works only while interactive_stay_at_npc is on): the
# owner's own start that ends in a talk leaves the NPC's window open and the character next to him; the scripts get
# KEEP_ENV=<npc id> (route_talk.sh / meshgo.sh / seek.sh that know it: KEEP_MARK in their text), the walking program
# "visit <id> --keep-window" (KEEP_DRIVER_WORD in navdrive.py). A script or walking program that does not know the word
# is never asked: today's ending (window closed, walk back). The rounds never set it.
INTERACTIVE_KEEP_DEFAULT = True
KEEP_ENV = "HAND_KEEP_WINDOW"
KEEP_MARK = "${HAND_KEEP_WINDOW:-}"
KEEP_DRIVER_WORD = "--keep-window"
KEEP_HSH_VERB = "\n keeptalk)"          # h.sh: the stand talk with the window left open (standtalk close 0)
KEEP_HSH_TALK = "H_IA_MODE"             # h.sh: talk with interact2 keep
RX_KEEP_EXE = re.compile(r"^KEEP_EXE=(\S+)\s*$", re.M)
CLOSE_LEFT_EXE = "nav_r34close.exe"     # closes the window that was left open (else the "exe" of the settings)
WINDOW_LEFT_NAME = "menu_window_left.json"  # data/npcmenu/<this>: the NPC whose window the menu left open
RX_RESULT_WINDOW = re.compile(r"\bresult=window\b")
# (stay_window, A1) the runs actions whose rows prove a way of entry 1, and that way
PROOF_WAYS = {"visit": "visit", "hand_route": "hand", "mesh_route": "mesh", "seek": "seek"}
# (walker_first, 2026-12-23) the verdicts of a visit that did not meet him: not_found (a first visit), revisit_failed (a
# revisit; the word also covers a revisit that failed on the road). Menu.take_turns: the search has its turn then
SEEK_FIRST_VERDICTS = ("revisit_failed", "not_found")
# (M21; int6b, review should-fix 1 / 2) the environment that keeps the character at the NPC, only for the scripts that
# read it: route_talk.sh launchers (ROUTE_TALK_BACK=0: no walk back out) and meshgo.sh (MESHGO_BACK=0). seek.sh is no
# longer asked to stay (SEEK_BACK): a walking NPC walks off anyway, and seek.sh's way back puts the character on the
# start point the menu's go reached (seek.sh head: 04:52 npc 11827 left on the park lawn, the next start refused).
# The mage tower tour (PORTAL_MARK) ignores ROUTE_TALK_BACK and always walks back out: it gets nothing.
STAY_ENV = {"hand": {"ROUTE_TALK_BACK": "0"}, "mesh_route": {"MESHGO_BACK": "0"}}
STAY_STATE_NAME = "menu_stay.json"      # (int6b) data/npcmenu/<this>: where and how the menu left the character
# (U99, 2026-12-07) proven Sanctum exit scripts for NPCs visited via navdrive inside a levels zone
JENNEA_SCRIPT = "hand_1126/jennea_5497.sh"


def jennea(n):
    return str(getattr(n, "map_id", "")) == "1453" and str(getattr(n, "npc_id", "")) == "5497"


def jennea_inside(n, lf):
    """The launcher rechecks the HUD and requires prior portal evidence at the old bend."""
    if not jennea(n) or not lf or lf.get("state") != "ok" or str(lf.get("map")) != "1453":
        return False
    if lf.get("life") != "alive" or _flags_indoors(lf.get("flags1")) is not True:
        return False
    xy = lf["x"], lf["y"]
    return (yd_between(xy, (48.9832, 86.4920)) <= 1.0 or yd_between(xy, (49.5240, 86.1248)) <= 0.8
            or yd_between(xy, (48.7568, 86.6880)) <= 0.15)


MAGE_EXIT_NPCS = {
    "5497": {
        "script": ("hand_1126", "jennea_exit.sh"),
        "stand": (49.5240, 86.1248),
        "start": (51.3464, 86.8108),
        "secs": 50,
        "start_yd": 1.0,
    },
    "211033": {
        "script": ("hand_1126", "mage_tower_exit.sh"),
        "stand": (48.9792, 86.4952),
        "start": (51.3464, 86.8108),
        "secs": 45,
        "start_yd": 3.0,
    },
}
RX_MAGE_EXIT_END = re.compile(r"MAGE_EXIT_END\s+code=(\d+)\s+why=(\S+)\s+pos=(\S+)")
LEVELS_FLOOR_PROBE_SRC = (
    "import os, sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "import walkmesh as w\n"
    "import meshnav as mn\n"
    "gr = w.Grid.load(os.path.join(w.OUT, 'walkgrid_dd.npz'))\n"
    "comp = mn.main_component(gr)\n"
    "mx, my = float(sys.argv[2]), float(sys.argv[3])\n"
    "ind = int(sys.argv[4])\n"
    "wx, wy = w.map_to_world(mx, my)\n"
    "if ind == 0:\n"
    "    pts = [(wx, wy), (wx + 1.0, wy), (wx - 1.0, wy), (wx, wy + 1.0), (wx, wy - 1.0)]\n"
    "    zs = []\n"
    "    for x, y in pts:\n"
    "        i, j = gr.cell_of(x, y)\n"
    "        st = [(float(gr.fz[k]), bool(gr.indoor(k))) for k in gr.floors(i, j) if int(gr.ff[k]) & 1]\n"
    "        if len(st) != 1 or st[0][1]:\n"
    "            print('LEVELS_FLOOR other')\n"
    "            raise SystemExit(0)\n"
    "        zs.append(st[0][0])\n"
    "    if max(zs) - min(zs) <= 0.8:\n"
    "        print('LEVELS_FLOOR single_outdoor')\n"
    "    else:\n"
    "        print('LEVELS_FLOOR other')\n"
    "else:\n"
    "    k, how = mn.pick_floor(gr, wx, wy, 'roofed', None, comp=comp, strict_roofed=True)\n"
    "    if k is None and str(how).startswith('ambiguous_roofed_floors_'):\n"
    "        print('LEVELS_FLOOR ambig_indoor')\n"
    "    else:\n"
    "        print('LEVELS_FLOOR other')\n"
)
STAY_NEAR_YD = 3.0                      # (int6b) the character still counts as standing at the remembered stand
STAY_NEAR_NPC_YD = 5.0                  # (int6b) the same, around the NPC's point when the end position was unknown
STAY_OUT_ARRIVE_YD = 3.0                # (int6b) the way out counts when it ends this near the route's first point
                                        #   (route_talk.sh RT_START_YD default 3)
STAY_OUT_RUN_YD_S = 9.1                 # (int6b) running speed for the 'about N seconds' of the way out (the route
                                        #   files' rework headers: run 9.1 yd/s); an estimate, said as 'about'
# (wayout_join, 2026-12-23) the recorded way out joined off its first point (way_join, Menu.stay_join): the owner moved
# the character inside the shop after the menu had left it at the NPC
STAY_JOIN_PART_YD = 12.0                # a part of the way more than this along it from the nearest point ...
STAY_JOIN_APART_YD = 4.0                #   ... that comes this near to him (another floor, a passage): no join
STAY_JOIN_JUMP_YD = 10.0                # no join this near along the way to a jump point (its run-up, its flight)
STAY_JOIN_DZ_YD = 1.5                   # his place and the join point: one floor up to this difference in height ...
STAY_JOIN_STEP_YD = 0.9                 #   ... and no higher step on the line between them (walkmesh.py P_STEP): a
                                        #   counter, a stair's side
STAY_JOIN_KEEP_YD = 0.65                # (join_check, 2026-12-23) a join point within 1 yd is sent only from this
                                        #   distance on: within 0.6 yd the executor takes it as reached at once
                                        #   (WowHelperNav.cs TnTolRun) and cuts the corner all the same
SKIP_GO_YD = 2.5                        # (int6b) a recorded route starts without the walking program's go when the
                                        #   character stands this near its first point (route_talk.sh allows 3)
MESH_HERE_MAX_DEFAULT = 200             # (int6b) menu_config.json mesh_here_max_yd: action M from where the character
                                        #   stands is refused beyond this straight distance (yards) to the NPC
MENU_STOP_RX = re.compile(r"^navmenu (?:abort|stop) (\d+) ")    # (int6b) the STOP file this menu writes at Ctrl+C
MENU_STOP_ARCHIVE = "nav_STOP_%s_cleared_by_owner.txt"          # (int6b) logs/nav2/<this> (stamp %m%d_%H%M%S)
RX_BACKFILE = re.compile(r"^[^#\n]*\bROUTE_TALK_BACKFILE=(\S+)[^\n]*\broute_talk\.sh\b", re.M)
# (M26) event codes of npcs.tsv -> ui_text key event_<code>; an unknown code: event_other
EVENT_CODE_RX = re.compile(r"^[a-z]+(?:_[a-z]+)+$")


def early_on():
    """(menu ui6e) False only when NAVMENU_EARLY_RESULT=0 (the interactive actions then wait as before)."""
    return os.environ.get(EARLY_OFF_ENV, "") != "0"


def visit_final(text):
    """(menu ui6e) True when a single visit's driver log has its campaign summary line and no 'exec:' line (an
    executor step) after it: navdrive.py sends nothing more (see the comment above)."""
    text = text or ""
    ms = list(RX_SUMMARY.finditer(text))
    return bool(ms) and "exec: " not in text[ms[-1].end():]


def summary_tail_done(text):
    """(menu ui6e fix, review note 7) True when the last campaign summary of the log already has its walked-distance
    line ('distance walked ... yd', navdrive.py Driver.summary; the lines after it are the time account)."""
    text = text or ""
    ms = list(RX_SUMMARY.finditer(text))
    return bool(ms) and RX_WALKED.search(text, ms[-1].end()) is not None


def ui6e_prio_env():
    """(menu ui6e fix, review should-fix 1) The env entry for a walking program that builds its map while the menu
    goes on (the interactive early go of C / M, the background housekeeping of A / B): below_normal, so that the
    script's screen capture is not slowed (the menu start file sets 'off'); a value 'idle' set by hand is kept."""
    if os.environ.get(PRIO_ENV, "").strip().lower() == "idle":
        return {PRIO_ENV: "idle"}
    return {PRIO_ENV: "below_normal"}


def early_result(text, action, npc_id):
    """(menu ui6e) The judge_log dict of a walk whose result is final while its process still runs (visit:
    visit_final, go: go_final_arrived), else None. None when the log already has its 'exit=' line, and when the
    verdict is not a final one (incomplete / unknown / nolog)."""
    text = text or ""
    if not text.strip() or RX_EXIT.search(text):
        return None
    if action in ("visit", "go"):
        br = blind_early(text, action, npc_id)
        if br is not None:
            return br           # (menu int7, E)
    if action == "visit":
        ok = visit_final(text)
    elif action == "go":
        ok = go_final_arrived(text)
    else:
        ok = False
    if not ok:
        return None
    res = judge_log(text, action=action, npc_id=npc_id if action == "visit" else None)
    if res["verdict"] in ("incomplete", "unknown", "nolog"):
        return None
    return res


def blind_early(text, action, npc_id):
    """(menu int7, E) The result of an A / B walk at navdrive.py's line 'x25: blindgap from the executor: <the executor's
    result line>', before its HARD STOP (on 2026-11-28 01:46:06 the HARD STOP came 89 s later, after a map build): a
    judge_log dict with verdict hard_stop, hard_stop blindgap, the reason from the HARD STOP line when it is there
    already, else a one-sentence reason (the executor's line stays in the log); the walked yards from
    its dist_yd= (01:46:06: dist_yd=542.24, the HARD STOP's leg line 'walked 542.2 yd'). None without that line. Why
    nothing more is walked after it in this run: NOTES_menu_int7.md, item E."""
    text = text or ""
    mb = RX_BLIND_EXEC.search(text)
    if mb is None:
        return None
    res = judge_log(text, action=action, npc_id=npc_id if action == "visit" else None)
    if res["hard_stop"] != BLIND_WORD:
        res["verdict"], res["hard_stop"] = "hard_stop", BLIND_WORD
        res["reason"] = "the executor let go of every key after a capture gap; nothing more is walked in this run."
    if not res["walked_yd"]:
        md = re.search(r"\bdist_yd=([\d.]+)", mb.group(1))
        if md:
            res["walked_yd"] = str(int(round(float(md.group(1)))))
    res["complete"] = True
    return res


def exit_time_text(t_start_text, text, now_text):
    """(menu ui6e) 'YYYY-mm-dd HH:MM:SS' of the driver's end from the log's 'exit=<rc> HH:MM:SS' line (navgo.sh
    writes it when the driver process ends), so that a row collected later carries the real end; now_text when the
    line is missing or does not lie between the start and now."""
    try:
        me = RX_EXIT.search(text or "")
        t0 = datetime.datetime.strptime(t_start_text, "%Y-%m-%d %H:%M:%S")
        now = datetime.datetime.strptime(now_text, "%Y-%m-%d %H:%M:%S")
        t1 = clock_after(t0, me.group(2)) if me else None
        if t1 is None or t1 > now + datetime.timedelta(seconds=5):
            return now_text
        return t1.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:       # noqa - the collection time is the fallback
        return now_text


def wait_poll_key(keys):
    """(menu int6) poll_key for the open-ended waits (another program, leaving the menu): the test keys
    (ScriptedKeys) also give their next scripted key when nothing is typed ahead, and 'END' when none is left, so that
    a test never waits forever; a console and line mode as poll_key."""
    if isinstance(keys, ScriptedKeys) and not keys.line_mode and not keys.pending:
        if not keys.tokens:
            return "END"
        t = keys.tokens.pop(0)
        return t[1] if isinstance(t, tuple) else t
    if isinstance(keys, ScriptedKeys) and keys.line_mode and not keys.tokens:
        return "END"
    return poll_key(keys)


def poll_key(keys):
    """(menu ui6e) One key typed while the menu waits on its own (never blocks), or None: a console (msvcrt
    kbhit), the type-ahead buffer of the test keys (ScriptedKeys.pending). Line mode has no single keys: None
    (Ctrl+C still cancels there)."""
    try:
        if getattr(keys, "line_mode", False):
            return None
        if isinstance(keys, ScriptedKeys):
            return keys.pending.pop(0) if keys.pending else None
        m = getattr(keys, "m", None)
        if m is not None and m.kbhit():
            return keys.get()
    except Exception:       # noqa - no key
        return None
    return None


class _OrphanNpc(object):
    """(menu ui6e fix) The two fields _walk_row reads of an NPC, for a walk collected from menu_bg_walk.json."""

    def __init__(self, map_id, npc_id):
        self.map_id = int(map_id) if str(map_id).isdigit() else map_id
        self.npc_id = str(npc_id)


def hs_result(text):
    """(menu b9) The walk2 words of the last h.sh route / walk output line in text: dict word, idx, n, pos
    (pos (x, y) or None; idx / n ints or None). word '' when no line has result=."""
    res = {"word": "", "idx": None, "n": None, "pos": None, "line": ""}
    for ln in reversed((text or "").splitlines()):
        m = RX_HS_RESULT.search(ln)
        if not m:
            continue
        res["word"], res["line"] = m.group(1), ln.strip()
        mi = RX_HS_IDX.search(ln)
        if mi:
            res["idx"], res["n"] = int(mi.group(1)), int(mi.group(2))
        mp = RX_HS_POS.search(ln)
        if mp:
            res["pos"] = (float(mp.group(1)), float(mp.group(2)))
        break
    return res


def route_points(path):
    """(menu b9) (header lines, [(x, y, [flags])]) of a walk2 route file: header = every line that is neither a point
    nor a comment, in order. ([], []) when it cannot be read."""
    head, pts = [], []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for ln in f:
                s = ln.strip()
                if s.startswith("p "):
                    a = s.split()
                    if len(a) >= 3 and fnum(a[1]) is not None and fnum(a[2]) is not None:
                        pts.append((a[1], a[2], a[3:]))
                elif s and not s.startswith("#"):
                    head.append(s)
    except (OSError, IOError):
        return [], []
    return head, pts


def back_route_text(head, pts, idx, cur):
    """(menu b9) The walk back of hand_1126/verify_loop.sh v2 (back_file): the header, the current position (run
    narrow noedge), then the route points idx-1 .. 0 (walk2's idx is the point it was walking to, so 0 .. idx-1 were
    passed) with their own flags except stop / jump, and 'stop' on the last one (the route's first point)."""
    idx = max(0, min(int(idx), len(pts)))
    lines = list(head)
    lines.append("p %.4f %.4f run narrow noedge" % (cur[0], cur[1]))
    for k in range(idx - 1, -1, -1):
        x, y, fl = pts[k]
        fl = [f for f in fl if f not in ("stop", "jump")]
        lines.append("p %s %s%s%s" % (x, y, "".join(" " + f for f in fl), " stop" if k == 0 else ""))
    return "\n".join(lines) + "\n"


def flags_bad(flags1):
    """(menu b9) flags1 of the hud ('0x20007'): True when falling / swimming / dead (HUD_FLAGS_BAD), False when
    clear, None when it is not a full five-digit hex value (unknown: nothing is walked on it)."""
    s = (flags1 or "").strip()
    if s[:2].lower() == "0x":
        s = s[2:]
    if len(s) != 5 or not re.match(r"^[0-9A-Fa-f]{5}$", s):
        return None
    return (int(s, 16) & HUD_FLAGS_BAD) != 0


def flags_only_falling(flags1):
    """(menu b9 fix) True when the only bad bit of flags1 is FALLING (0x200). The hud keeps that bit for a while
    after a landing (flags1 0x20207 / 0x24207 seen in the logs of 2026-11-26 while the character stood still);
    navmap.py ignores FALLING while standing still, so the menu does too once two reads show the character
    standing. False for a clear, unreadable or other bad value."""
    if not flags_bad(flags1):
        return False
    s = flags1.strip()
    s = s[2:] if s[:2].lower() == "0x" else s
    return (int(s, 16) & HUD_FLAGS_BAD) == HUD_FALLING_BIT


def parse_hud(text):
    """(menu b9) The fields of the 'hud result=ok' line of nav_rec.exe ('hud' step) as a dict, or None."""
    for ln in (text or "").splitlines():
        if "hud result=ok" in ln:
            d = {}
            for tok in ln[ln.find("hud result=ok"):].split():
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    d[k] = v
            return d
    return None


def hud_xy(h):
    """(x, y) of a parsed hud dict, or None."""
    a = split_list((h or {}).get("pos", ""), ",")
    if len(a) != 2 or fnum(a[0]) is None or fnum(a[1]) is None:
        return None
    return fnum(a[0]), fnum(a[1])


def launcher_route(wowhelper, script):
    """(menu b9) (route file path, (x, y) of its first point, '') for a route_talk.sh launcher (talk_<id>.sh: the
    point route_talk.sh measures its RT_START_YD from), else (None, None, why)."""
    sp = hand_script_path(wowhelper, script)
    if sp is None or not os.path.isfile(sp):
        return None, None, "launcher %s not found" % script
    txt = Menu._read(sp)
    m = RX_LAUNCH_RT.search(txt)
    if not m:
        return None, None, "launcher %s is not a route_talk.sh launcher (its own start rule)" % script
    if re.search(r"\bRT_START_YD=", txt):
        return None, None, "launcher %s sets its own RT_START_YD" % script
    rf = m.group(4)
    rp = rf if (os.path.isabs(rf) or ":" in rf) else os.path.join(wowhelper, rf)
    head, pts = route_points(rp)
    if not pts:
        return None, None, "route file %s of %s has no point" % (rf, script)
    return os.path.abspath(rp), (float(pts[0][0]), float(pts[0][1])), ""


RX_RUNNER_WALK = re.compile(r"^[ \t]*walk[ \t]+([A-Za-z0-9_.-]+\.txt)\b", re.M)
RX_RUNNER_RDIR = re.compile(r"^[ \t]*R=[^\n]*?/(hand_1126(?:/[A-Za-z0-9_.-]+)+)[ \t]*$", re.M)


def runner_route_files(wowhelper, script):
    """(int8 fix round 1, review should-fix 2) The route files a runner shared by many routes walks (read only, the
    script is never run): its 'walk <file>.txt ...' lines, in the folder of its 'R=.../hand_1126/<dir>' line (else the
    script's own folder). Only files that exist and stay inside wowhelper/ (hand_script_path). [] when none."""
    sp = hand_script_path(wowhelper, script)
    if sp is None or not os.path.isfile(sp):
        return []
    txt = Menu._read(sp)
    md = RX_RUNNER_RDIR.search(txt)
    if md:
        base = md.group(1)
    else:
        base = os.path.dirname((script or "").replace("\\", "/"))
    out = []
    for f in RX_RUNNER_WALK.findall(txt):
        p = hand_script_path(wowhelper, (base + "/" + f) if base else f)
        if p and os.path.isfile(p) and p not in out:
            out.append(p)
    return out


def navgo_text(wowhelper):
    return Menu._read(os.path.join(wowhelper, "navgo.sh"))


def char_hash(wowhelper):
    """The character's number of data/nav/config.json, as every program that sends keys takes it (navhome.py); None when
    it is not set."""
    try:
        return navhome.char_number(wowhelper)
    except navhome.NotSet:
        return None


def nav_rec_run(paths, steps, timeout=30):
    """(menu b9) Run the read-only recorder nav_rec.exe with one step list; its output ('' on any failure). It sends
    nothing to the game and takes no driver lock (no anychar)."""
    try:
        r = subprocess.run([os.path.join(paths.wowhelper, "nav_rec.exe"), paths.logs, steps], cwd=paths.wowhelper,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                           timeout=timeout)
        return r.stdout.decode("utf-8", "replace")
    except Exception:
        return ""


class TransferPlanner(object):
    """(menu b9) The planner of the transfers: one process of mesh_transfer.py (python of the 3D map) for every
    transfer of the round, at idle priority, without a window; its rows are read while it runs. Replaceable in
    tests (start, run, result, state, stop, missing)."""

    def __init__(self, paths, data, jobs, label):
        self.paths = paths
        self.jobs = list(jobs)
        self.dir = os.path.join(paths.logs, "transfer_%s" % label)
        py, planner, grid = data.mesh_files()
        code = os.path.join(data.mesh_dir(), "code")
        script = os.path.join(paths.wowhelper, TRANSFER_SCRIPT)
        self.missing = [p for p in (py, grid, os.path.join(code, "walkmesh.py"), script) if not os.path.isfile(p)]
        self.jobs_file = os.path.join(self.dir, "jobs.tsv")
        self.out_file = os.path.join(self.dir, "transfers.tsv")
        self.log_file = os.path.join(self.dir, "planner_out.txt")
        self.cmd = [py, "-B", script, "--code", code, "--grid", grid, "--wowhelper", paths.wowhelper,
                    "--jobs", self.jobs_file, "--out", self.out_file, "--routes", self.dir,
                    "--navdir", os.path.join(paths.nav, str(LAUNCHER_MAPS[0]))]
        self.proc = None
        self.rc = None

    def _prepare(self):
        os.makedirs(self.dir, exist_ok=True)
        with open(self.jobs_file, "w", encoding="utf-8", newline="\n") as f:
            f.write("k\tfrom_x\tfrom_y\tto_x\tto_y\n")
            for k, a, b in self.jobs:
                f.write("%s\t%.4f\t%.4f\t%.4f\t%.4f\n" % (k, a[0], a[1], b[0], b[1]))
        if os.path.exists(self.out_file):
            os.remove(self.out_file)

    @staticmethod
    def _flags():
        # IDLE_PRIORITY_CLASS | CREATE_NO_WINDOW (Windows); the planner never competes with the game for the CPU
        return 0x40 | 0x08000000 if os.name == "nt" else 0

    def start(self):
        """Live: start the planner in the background. False when files are missing or nothing is to be planned."""
        if self.missing or not self.jobs:
            return False
        self._prepare()
        fo = open(self.log_file, "w", encoding="utf-8", errors="replace")
        try:
            self.proc = subprocess.Popen(self.cmd, stdout=fo, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                         cwd=self.paths.wowhelper, creationflags=self._flags())
        except OSError:
            self.proc = None
            return False
        finally:
            fo.close()
        return True

    def run(self, timeout=TRANSFER_PLAN_TIMEOUT):
        """Without --live: plan every transfer now (one process, idle priority) and wait for it."""
        if self.missing or not self.jobs:
            return False
        self._prepare()
        try:
            with open(self.log_file, "w", encoding="utf-8", errors="replace") as fo:
                r = subprocess.run(self.cmd, stdout=fo, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                   cwd=self.paths.wowhelper, creationflags=self._flags(), timeout=timeout)
            self.rc = r.returncode
        except (OSError, subprocess.TimeoutExpired):
            self.rc = -1
        return True

    def _rows(self):
        text = Menu._read(self.out_file)
        rows, done = {}, False
        lines = text.split("\n")
        if lines and lines[-1] != "":
            lines = lines[:-1]                      # a row being written (no LF yet) is not read
        head = lines[0].split("\t") if lines else []
        for ln in lines[1:]:
            if ln.startswith("#done"):
                done = True
            if not ln or ln.startswith("#"):
                continue
            r = dict(zip(head, ln.split("\t")))
            rows[r.get("k", "")] = r
        return rows, done

    def result(self, k):
        """The planner's row of transfer k (dict, ok '1' or '0' with why), or None (not planned yet)."""
        return self._rows()[0].get(str(k))

    def state(self):
        if self.missing:
            return "absent"
        rows, done = self._rows()
        if done:
            return "done"
        if self.proc is not None and self.proc.poll() is None:
            return "running"
        return "failed" if (self.proc is not None or self.rc is not None) else "not started"

    def stop(self):
        """The round has ended: an unfinished planner (offline, our own child) is ended."""
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.terminate()
            except OSError:
                pass

    def add_args(self, extra):
        """(menu b10) --water-src / --water-ignore / --proven for mesh_transfer.py."""
        self.cmd = self.cmd + list(extra)


class SinglePlanner(object):
    """(menu b10) One job of mesh_transfer.py run now, in the foreground, at idle priority: kind home (the 3D way
    home, with the stall spot closed in the planner only), moveout (out of a levels zone from a proven point) or
    probe (floors / known ground / levels at one point). Called as planner(kind, (x, y), to (x, y) or None, block
    (x, y, r) or None) -> the planner's row dict or None. Replaceable in tests (Menu.single_planner)."""

    def __init__(self, paths, data, label, extra):
        py, planner, grid = data.mesh_files()
        code = os.path.join(data.mesh_dir(), "code")
        script = os.path.join(paths.wowhelper, TRANSFER_SCRIPT)
        self.missing = [q for q in (py, grid, os.path.join(code, "walkmesh.py"), script) if not os.path.isfile(q)]
        self.base = os.path.join(paths.logs, "transfer_%s" % label)
        self.paths = paths
        self.n = 0
        self.cmd0 = [py, "-B", script, "--code", code, "--grid", grid, "--wowhelper", paths.wowhelper,
                     "--navdir", os.path.join(paths.nav, str(LAUNCHER_MAPS[0]))] + list(extra)

    def __call__(self, kind, frm, to=None, block=None):
        if self.missing:
            return None
        self.n += 1
        d = os.path.join(self.base, "single_%d_%s" % (self.n, kind))
        os.makedirs(d, exist_ok=True)
        jobs, out, log = os.path.join(d, "jobs.tsv"), os.path.join(d, "result.tsv"), os.path.join(d, "planner_out.txt")
        to = to or frm
        with open(jobs, "w", encoding="utf-8", newline="\n") as f:
            f.write("k\tfrom_x\tfrom_y\tto_x\tto_y\tkind\tbx\tby\tbr\n")
            f.write("1\t%.4f\t%.4f\t%.4f\t%.4f\t%s\t%s\t%s\t%s\n" % (
                frm[0], frm[1], to[0], to[1], kind, "%.4f" % block[0] if block else "",
                "%.4f" % block[1] if block else "", "%.1f" % block[2] if block else ""))
        cmd = self.cmd0 + ["--jobs", jobs, "--out", out, "--routes", d]
        try:
            with open(log, "w", encoding="utf-8", errors="replace") as fo:
                subprocess.run(cmd, stdout=fo, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                               cwd=self.paths.wowhelper, creationflags=TransferPlanner._flags(),
                               timeout=SINGLE_PLAN_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired):
            return None
        text = Menu._read(out)
        lines = [ln for ln in text.split("\n") if ln and not ln.startswith("#")]
        if len(lines) < 2:
            return None
        head = lines[0].split("\t")
        for ln in lines[1:]:
            r = dict(zip(head, ln.split("\t")))
            if r.get("k") == "1":
                return r
        return None


class FastOpts(object):
    """(menu b9) The parts of --fast in use and the facts they need (from navgo.sh: the character hash and the
    capture-rate limit)."""

    def __init__(self, parts):
        self.parts = set(parts)
        self.early = "early" in self.parts
        self.transfer = "transfer" in self.parts
        self.recover = "recover" in self.parts
        self.home = "home" in self.parts            # (menu b10) the 3D way home and the move-out
        self.char_hash = None
        self.fps_limit = 15

    def go_env(self):
        return {NAVGO_KEEP_TOKEN: "1"} if self.early else None

    def words(self):
        return ",".join(p for p in FAST_PARTS if p in self.parts) or "none"


def parse_fast_parts(text):
    """'early,transfer' -> list, or None on an unknown word; '' / None -> all parts."""
    if not text:
        return list(FAST_PARTS)
    out = []
    for w in split_list(text, ", "):
        if w not in FAST_PARTS:
            return None
        if w not in out:
            out.append(w)
    return out


def parse_rt_end(text):
    """(code, why, pos) of the last ROUTE_TALK_END line of a script's output, or None."""
    ms = list(RX_RT_END.finditer(text or ""))
    if not ms:
        return None
    m = ms[-1]
    return int(m.group(1)), m.group(2), m.group(3)


def last_line(text):
    """The last non-empty line of a text ('' when there is none)."""
    for ln in reversed((text or "").splitlines()):
        if ln.strip():
            return ln.strip()
    return ""


def last_pos(text):
    """The last position written in a driver log or script output ('pos=x,y' or ' at x,y'), or ''."""
    ms = list(RX_LAST_POS.finditer(text or ""))
    return "%s,%s" % ms[-1].groups() if ms else ""


def walked_nothing(res, text, npc_id=None):
    """(menu int9, I2) True when a walk of the walking program is known to have walked nothing: no leg's end line ('leg N ->
    <word> at X,Y', 'walked N yd') in its log, and either the judged yards say 0 ('distance walked 0 yd') or the time
    account of the NPC says '0 leg(s), 0 yd'. False when anything was walked or nothing tells (an empty log: a refused
    start keeps its own lines). Pure."""
    text = text or ""
    if not text.strip():
        return False
    wy = str((res or {}).get("walked_yd", "") or "").strip()
    try:
        if wy and float(wy) > 0:
            return False
    except ValueError:
        return False
    if RX_LEGWALK.search(text) or RX_LEG_END.search(text):
        return False
    if wy:
        return True     # 'distance walked 0 yd' (judge_log rounds it)
    for ma in RX_ACCOUNT.finditer(text):
        if npc_id in (None, "") or ma.group(1) == str(npc_id):
            if int(ma.group(4)) == 0 and float(ma.group(5)) == 0.0:
                return True
    return False


def yd_between(a, b):
    """Distance in yd between two (x, y) map points of uiMap 1453."""
    dx = (a[0] - b[0]) * 17.7
    dy = (a[1] - b[1]) * 11.8
    return (dx * dx + dy * dy) ** 0.5

# (menu b6, 2026-11-26) the 3D map: where it lives (menu_config.json mesh3d_dir wins), the files action M needs, the
# runner it starts and the action name of its rows in menu_runs.tsv
MESH3D_DIR_DEFAULT = PROJECT.replace("\\", "/") + "/wowhelper_dev/mesh3d"
MESH_PLANNER = ("code", "meshnav.py")        # relative to the mesh3d folder
MESH_GRID = ("out", "walkgrid.npz")
MESH_GRID_DD = ("out", "walkgrid_dd.npz")    # the grid with the furniture (doodads); meshnav.py prefers it
MESH_PYTHON = ("venv", "Scripts", "python.exe")
MESHGO_SCRIPT = "hand_1126/meshgo.sh"        # relative to wowhelper/
MESH_ROUTE_ACTION = "mesh_route"
MESH_PLAN_TIMEOUT = 600                      # seconds for one "meshnav.py plan" (loads the grid each time)
RX_MESHPLAN = re.compile(r"^MESHPLAN (.*)$", re.M)
RX_MESHGO_END = re.compile(r"^.*?MESHGO_END (.*)$", re.M)


def _kv(text):
    """'a=1 b=x,y' -> {'a': '1', 'b': 'x,y'} (tokens without '=' are skipped)."""
    d = {}
    for tok in (text or "").split():
        k, eq, v = tok.partition("=")
        if eq and k:
            d[k] = v
    return d


def _xy(s):
    """'x,y' -> (x, y) finite floats, or None."""
    p = (s or "").split(",")
    if len(p) != 2 or fnum(p[0]) is None or fnum(p[1]) is None:
        return None
    x, y = fnum(p[0]), fnum(p[1])
    if not (abs(x) < 1e6 and abs(y) < 1e6):      # also refuses nan and inf
        return None
    return x, y


def _stay_point(v):
    """(int6c) A point of menu_stay.json: None stays None; a list / tuple of exactly two finite numbers (not bool) ->
    (x, y) floats; anything else -> the marker _STAY_BAD."""
    if v is None:
        return None
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        return _STAY_BAD
    out = []
    for c in v:
        if isinstance(c, bool) or not isinstance(c, (int, float)):
            return _STAY_BAD
        c = float(c)
        if not abs(c) < 1e6:        # also refuses nan and inf
            return _STAY_BAD
        out.append(c)
    return (out[0], out[1])


_STAY_BAD = object()


def _stay_id(v):
    """(int6c) An NPC / map id of menu_stay.json: a non-empty str of digits or an int (not bool) -> str; else None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str) and v.strip().isdigit():
        return v.strip()
    return None


def _flags_indoors(flags1):
    """Return True if flags1 hex string has INDOORS bit (0x400), False if clear, None if unreadable."""
    s = str(flags1 or "").strip().lower()
    if s.startswith("0x"):
        s = s[2:]
    if not s:
        return None
    try:
        return bool(int(s, 16) & 0x400)
    except ValueError:
        return None


def way_join(pts, cur, keep=False):
    """(wayout_join, 2026-12-23) Pure: where a character that stands off the first point of a way out can join it. pts:
    the way as Menu.stay_out_points builds it, cur: his (x, y). (points, q, ''): his position, q (the point of the line
    nearest to him, also between two points of the file; left out when he stands within 1 yd of it), then the rest of
    the way unchanged. q has the words of the point its segment ends at, without those that mean that point alone.
    (join_check, 2026-12-23) keep: q is left out only within STAY_JOIN_KEEP_YD (the cut past it is not open). Else
    ([], q, why):
      'far'    q is more than STAY_NEAR_YD away (q None: the way has no segment);
      'end'    he stands within 1 yd of the last point: nothing is left to walk;
      'twice'  a part of the line more than STAY_JOIN_PART_YD along it from q comes within STAY_JOIN_APART_YD of him
               (another floor of a stair, a passage beside this one): nothing tells which of the two is his;
      'jump'   q's segment starts at a jump point, or one is within STAY_JOIN_JUMP_YD along the line: a jump needs its
               run-up and its take-off point."""
    xy = [(float(p[0]), float(p[1])) for p in pts]
    at = [0.0]                          # yards along the line at every point
    for a, b in zip(xy, xy[1:]):
        at.append(at[-1] + yd_between(a, b))

    def near(i, lo, hi):
        """(distance, point, yards along the line) of the point of segment i nearest to cur, kept between lo and hi."""
        a, b, w = xy[i], xy[i + 1], at[i + 1] - at[i]
        t = (yd_between(cur, a) ** 2 + w * w - yd_between(cur, b) ** 2) / (2.0 * w) if w > 0 else 0.0
        t = min(max(at[i] + t, lo), hi)
        f = (t - at[i]) / w if w > 0 else 0.0
        p = (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
        return yd_between(cur, p), p, t

    best = None
    for i in range(len(xy) - 1):
        d, q, t = near(i, at[i], at[i + 1])
        if best is None or d <= best[0] + 1e-9:         # a point of the file belongs to the segment after it
            best = (d, q, t, i)
    if best is None or best[0] > STAY_NEAR_YD:
        return [], best[1] if best else None, "far"
    d, q, t, k = best
    if yd_between(cur, xy[-1]) <= 1.0:
        return [], q, "end"
    for i in range(len(xy) - 1):
        for lo, hi in ((at[i], min(at[i + 1], t - STAY_JOIN_PART_YD)), (max(at[i], t + STAY_JOIN_PART_YD), at[i + 1])):
            if lo <= hi and near(i, lo, hi)[0] <= STAY_JOIN_APART_YD:
                return [], q, "twice"
    if any("jump" in p[2] and (i == k or abs(at[i] - t) <= STAY_JOIN_JUMP_YD) for i, p in enumerate(pts)):
        return [], q, "jump"
    out = [("%.4f" % cur[0], "%.4f" % cur[1], ["run", "narrow", "noedge"])]
    if d > (STAY_JOIN_KEEP_YD if keep else 1.0) and yd_between(q, xy[k + 1]) > 0.01:
        fl = [w for w in pts[k + 1][2] if w not in ("stop", "jump", "slow", "curve", "strafe") and w[:4] != "tol="]
        out.append(("%.4f" % q[0], "%.4f" % q[1], fl or ["run"]))
    return out + list(pts[k + 1:]), q, ""


def stay_clean(raw):
    """(int6c, review should-fix b; U99: adds way 'visit' and back_kind 'script' for proven levels-zone exits)
    The checked form of a menu_stay.json value, or None when anything is unexpected."""
    if not isinstance(raw, dict):
        return None
    mid, nid = _stay_id(raw.get("map_id")), _stay_id(raw.get("npc_id"))
    if mid is None or nid is None or raw.get("way") not in ("hand", "mesh", "visit"):
        return None
    ids = raw.get("ids")
    if not isinstance(ids, list) or not ids:
        return None
    cids = [_stay_id(i) for i in ids]
    if any(c is None for c in cids):
        return None
    pts = {}
    for k in ("pos", "stand", "start"):
        p = _stay_point(raw.get(k))
        if p is _STAY_BAD:
            return None
        pts[k] = p
    strs = {}
    for k in ("back", "route", "back_kind"):
        v = raw.get(k)
        if v is None:
            v = ""
        if not isinstance(v, str):
            return None
        strs[k] = v
    if strs["back_kind"] not in ("", "file", "reverse", "script", "one_way"):
        return None
    lid = raw.get("last_id")
    if lid is not None:
        lid = _stay_id(lid)
        if lid is None:
            return None
    t = raw.get("t")
    out = {"pid": raw.get("pid") if isinstance(raw.get("pid"), int) and not isinstance(raw.get("pid"), bool) else 0,
           "map_id": mid, "npc_id": nid, "way": raw["way"], "ids": cids,
           "t": t if isinstance(t, str) else "", "pos": pts["pos"], "stand": pts["stand"], "start": pts["start"],
           "back": strs["back"], "back_kind": strs["back_kind"], "route": strs["route"], "last_id": lid or nid,
           "named": raw.get("named") is True}
    if "z" in raw and raw["z"] is not None:
        zv = raw["z"]
        if isinstance(zv, bool) or not isinstance(zv, (int, float)) or not abs(float(zv)) < 1e6:
            return None
        out["z"] = round(float(zv), 2)
    return out


def parse_meshplan(text, npc=None):
    """(menu b6) The last MESHPLAN line of meshnav.py's output (for npc, when
    given) as a dict: ok (bool), why, npc, start (x, y) / start_text, the other
    fields as text. No line: ok False, why 'noplanline'. ok=1 with a start that
    is not 'x,y': ok False, why 'badstart'."""
    ms = [m for m in RX_MESHPLAN.finditer(text or "")
          if npc is None or _kv(m.group(1)).get("npc") == str(npc)]
    if not ms:
        return {"ok": False, "why": "noplanline", "npc": str(npc or "")}
    d = _kv(ms[-1].group(1))
    res = dict(d)
    res["ok"] = d.get("ok") == "1"
    res["why"] = d.get("why", "") if not res["ok"] else ""
    res["npc"] = d.get("npc", str(npc or ""))
    res["start_text"] = d.get("start", "")
    res["start"] = _xy(d.get("start", ""))
    if res["ok"] and res["start"] is None:
        res["ok"] = False
        res["why"] = "badstart"
    if not res["ok"] and not res["why"]:
        res["why"] = "unknown"
    return res


def parse_meshgo_end(text):
    """(menu b6) The last MESHGO_END line of meshgo.sh's output as a dict
    (code int, why, npc, result, pos, replans), or None."""
    ms = list(RX_MESHGO_END.finditer(text or ""))
    if not ms:
        return None
    d = _kv(ms[-1].group(1))
    try:
        code = int(d.get("code", ""))
    except ValueError:
        return None
    return {"code": code, "why": d.get("why", "") or "none", "npc": d.get("npc", ""),
            "result": d.get("result", "") or "none", "pos": d.get("pos", ""), "replans": d.get("replans", "")}


# (menu b7, 2026-11-26) action S: meet a walking NPC. The plan comes from <mesh3d>/code/seekplan.py (loop, no game
# input), the walk and the looks from hand_1126/seek.sh; its rows (action 'seek') are counted with the 3D map routes
SEEK_PLANNER = ("code", "seekplan.py")       # relative to the mesh3d folder
SEEK_SCRIPT = "hand_1126/seek.sh"            # relative to wowhelper/
SEEK_ACTION = "seek"
MESH_ACTIONS = (MESH_ROUTE_ACTION, SEEK_ACTION)
SEEK_PLAN_TIMEOUT = 600
SEEK_WALKERS_TIMEOUT = 120
SEEK_MISSED = 6                              # seek.sh code 6: not met (loop walked / line watched / time limit)
SEEK_GO_ON = (0, SEEK_MISSED)                # --seek-round goes on after these codes only
# (chase round 2, 2026-11-27) seek.sh walks back to its start after codes 0 / 6 and after code 4 with one of these
# whys; with back=ok the round goes on after such a code 4 too (counted as not met); code 5 = the way back did
# not arrive: the round stops (the character may stand off known ground)
SEEK_BACK_WHYS = ("stall", "walk_offroute", "walk_toofar", "walk_timeout")
SEEK_NOTBACK = 5


def seek_go_on(code, why, back):
    """(chase round 2) True when --seek-round goes on to the next NPC after this SEEK_END: code 0 / 6 (as
    before), or code 4 with a why of SEEK_BACK_WHYS when seek.sh walked back (back=ok). Pure."""
    if code in SEEK_GO_ON:
        return True
    return code == 4 and why in SEEK_BACK_WHYS and back == "ok"
PATROL_FILE = ("cmangos_classicdb", "patrol_points.tsv")    # relative to wowhelper/data
RX_SEEKPLAN = re.compile(r"^SEEKPLAN (.*)$", re.M)
RX_SEEK_END = re.compile(r"^.*?\bSEEK_END (.*)$", re.M)
RX_SEEKWALKERS = re.compile(r"^SEEKWALKERS (.*)$", re.M)
# the runners record a reached NPC themselves (navmenu.py --hand-record) unless told not to; the menu writes its
# own one row for its runs (reviewer's note on b6: a reached M run was recorded three times)
MESHGO_MENU_ENV = {"MESHGO_RECORD": "0"}
# a hand route that meshgo.sh registered (hand_1126/add_route.py) carries this at the start of its note; a 'hand'
# row that meshgo.sh wrote (navmenu.py --hand-record --note "meshgo ...") carries the second in its reason
MESHGO_ROUTE_NOTE = "meshgo "
MESHGO_HAND_NOTE = "| meshgo "
# (menu b7) data/npcmenu/npc_notes.tsv: states the account owner reads at a glance; never part of the reach rules
NOTES_FILE = "npc_notes.tsv"
NOTE_COLUMNS = ["npc_id", "state", "date", "note"]
NOTE_ABSENT = "absent"
NOTE_NOINTERACT = "nointeract"
# (menu b8, 2026-11-26) timed: appears only at certain times and is not there now (Lil Timmy 8666). The states of
# NOTRUN_STATES cannot be run: the lists show the row grey with a tag, every action of the detail page is refused,
# every round leaves the NPC out (also when named in --ids). There is no override flag: to run one, edit or delete
# his row in npc_notes.tsv. nointeract stays runnable (those NPCs were reached; they only have nothing to say).
NOTE_TIMED = "timed"
NOTRUN_STATES = (NOTE_ABSENT, NOTE_TIMED)
NOTE_UNREADABLE = "unreadable"      # (menu int8, F17) MenuData.not_runnable while npc_notes.tsv cannot be read
# SGR 90 (bright black = grey) and reset; only when the menu draws with escape sequences (Menu.color)
GREY_ON = "\x1b[90m"
GREY_OFF = "\x1b[0m"


class RawText(str):
    """(menu b8) A text the rounds print as it is (the note of npc_notes.tsv is zh-TW) instead of through _ascii."""
    pass


def notrun_why(data, n, refused=False):
    """(menu b8) The line of a round that leaves out a not-runnable NPC: state, date, note, how to run it again."""
    r = data.not_runnable(n) or {}
    note = (r.get("note", "") or "-").replace("\t", " ").replace("\r", " ").replace("\n", " ")
    return RawText("%scannot be run now: npc_notes.tsv says %s (%s): %s; to run it, edit or delete its row in "
                   "data/npcmenu/npc_notes.tsv (there is no override flag)" % (
                       "refused: " if refused else "", r.get("state", "?"), r.get("date", "") or "-", note))


def _say_text(s):
    """(menu b8) say() of the rounds: RawText keeps its characters (tabs and line ends become spaces), the rest
    goes through _ascii as before."""
    if isinstance(s, RawText):
        return str(s).replace("\t", " ").replace("\r", " ").replace("\n", " ")
    return _ascii(s)


def parse_seekplan(text, npc=None):
    """(menu b7) The last SEEKPLAN line of seekplan.py's output (for npc when
    given) as a dict: ok (bool), why, npc, start (x, y) / start_text, the
    other fields as text (mode, start_kind, join, approach_yd, loop_yd,
    period_s, chunks, traverse_s, worst_meet_s, limit_s, plan). No line: ok
    False, why 'noplanline'; ok=1 with a bad start: why 'badstart'; ok=1
    without plan=: why 'noplandir'."""
    ms = [m for m in RX_SEEKPLAN.finditer(text or "")
          if npc is None or _kv(m.group(1)).get("npc") == str(npc)]
    if not ms:
        return {"ok": False, "why": "noplanline", "npc": str(npc or "")}
    d = _kv(ms[-1].group(1))
    res = dict(d)
    res["ok"] = d.get("ok") == "1"
    res["why"] = d.get("why", "") if not res["ok"] else ""
    res["npc"] = d.get("npc", str(npc or ""))
    res["start_text"] = d.get("start", "")
    res["start"] = _xy(d.get("start", ""))
    if res["ok"] and res["start"] is None:
        res["ok"] = False
        res["why"] = "badstart"
    if res["ok"] and not d.get("plan"):
        res["ok"] = False
        res["why"] = "noplandir"
    if not res["ok"] and not res["why"]:
        res["why"] = "unknown"
    return res


def _seek_reply_error(text, npc, rc, outdir):
    """Only the current planning command can authorize a trip to the start."""
    if rc != 0:
        return "planner_exit"
    lines = RX_SEEKPLAN.findall(text or "")
    if len(lines) != 1:
        return "planner_reply"
    line = lines[0].strip()
    if not line.startswith("npc=%s ok=1 mode=" % npc):
        return "planner_reply"
    prefix, sep, rest = line.partition(" plan=")
    expected = os.path.abspath(outdir).replace("\\", "/")
    if not sep or not (rest == expected or rest.startswith(expected + " ")):
        return "planner_directory"
    fields = {}
    for token in (prefix + " " + rest[len(expected):]).split():
        key, eq, value = token.partition("=")
        if not eq or key in fields:
            return "planner_reply"
        fields[key] = value
    if fields.get("mode") not in ("area", "line", "loop") or "why" in fields:
        return "planner_reply"
    if fields.get("gate") != "pass":
        return "planner_gate"
    return ""


def parse_seek_end(text):
    """(menu b7) The last SEEK_END line of seek.sh's output as a dict (code
    int, why, npc, result, pos, chunks, secs, back), or None. (chase round 2)
    back: ok | failed | no | skipped, "" from a seek.sh without it."""
    ms = list(RX_SEEK_END.finditer(text or ""))
    if not ms:
        return None
    d = _kv(ms[-1].group(1))
    try:
        code = int(d.get("code", ""))
    except ValueError:
        return None
    return {"code": code, "why": d.get("why", "") or "none", "npc": d.get("npc", ""),
            "result": d.get("result", "") or "none", "pos": d.get("pos", ""), "chunks": d.get("chunks", ""),
            "secs": d.get("secs", ""), "back": d.get("back", "")}


def parse_seekwalkers(text):
    """(menu b7) The SEEKWALKERS line of "seekplan.py walkers": (area ids,
    patrol ids) as sets of id strings, or None when there is no such line."""
    ms = list(RX_SEEKWALKERS.finditer(text or ""))
    if not ms:
        return None
    d = _kv(ms[-1].group(1))

    def ids(v):
        return set(x for x in split_list(v or "", ",") if x.isdigit())
    return ids(d.get("area")), ids(d.get("patrol"))


def run_mesh_plan(cmd, cwd, timeout=MESH_PLAN_TIMEOUT):
    """(menu b6) Run one "meshnav.py plan" (no game input) at below-normal
    priority; returns (rc or None, output text, error word: '' | 'timeout' |
    'nostart'). Never raises for a failed start or a timeout."""
    flags = 0x4000 if os.name == "nt" else 0      # BELOW_NORMAL_PRIORITY_CLASS
    try:
        p = subprocess.run(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=timeout, creationflags=flags)
    except subprocess.TimeoutExpired:
        return None, "", "timeout"
    except OSError as e:
        return None, str(e), "nostart"
    return p.returncode, (p.stdout or b"").decode("utf-8", "replace"), ""


MIDDLE_DOTS = u"\u00b7\u2027\u30fb\u2022\u0387 \u3000"


class QuitMenu(Exception):
    pass


class InputEnded(Exception):
    pass


class GotoCity(Exception):
    """(travel, 2026-12-02) A route ended in another city of the menu (the tram: Ironforge): the home screen opens that
    city's page next (Menu.main_menu catches it; nothing else does)."""

    def __init__(self, map_id):
        Exception.__init__(self, map_id)
        self.map_id = map_id


# ----------------------------------------------------------------- files

class DataUnreadable(UnicodeDecodeError):
    """(menu int8, F17 / F18) A data file that is not UTF-8: a UnicodeDecodeError (every handler of one still catches it)
    that also names the file (path), so that main() can say which file in one plain line."""

    def __init__(self, path, e):
        UnicodeDecodeError.__init__(self, e.encoding, e.object, e.start, e.end, e.reason)
        self.path = path


def read_tsv(path):
    """Read a UTF-8 TSV with a header row into a list of dicts ('' for missing). (menu int8) A file that is not UTF-8
    raises DataUnreadable (a UnicodeDecodeError with the path)."""
    rows = []
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            lines = f.read().split("\n")
    except UnicodeDecodeError as e:
        raise DataUnreadable(path, e)
    if not lines or not lines[0].strip():
        return rows
    head = [h.strip() for h in lines[0].rstrip("\r").split("\t")]
    for ln in lines[1:]:
        ln = ln.rstrip("\r")
        if not ln.strip() or ln.startswith("#"):
            continue
        cells = ln.split("\t")
        if len(cells) < len(head):
            cells += [""] * (len(head) - len(cells))
        rows.append(dict(zip(head, cells)))
    return rows


def append_tsv(path, columns, row):
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    clean = []
    for c in columns:
        v = row.get(c, "")
        v = "" if v is None else str(v)
        clean.append(v.replace("\t", " ").replace("\r", " ").replace("\n", " "))
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        if new:
            f.write("\t".join(columns) + "\n")
        f.write("\t".join(clean) + "\n")


def split_list(s, seps=";,"):
    out = []
    cur = ""
    for ch in s or "":
        if ch in seps:
            if cur.strip():
                out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def to_posix(path):
    """E:\\a\\b -> /e/a/b (Git Bash form)."""
    p = os.path.abspath(path).replace("\\", "/")
    if len(p) > 1 and p[1] == ":":
        p = "/" + p[0].lower() + p[2:]
    return p


def fnum(s, default=None):
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


# ----------------------------------------------------------------- text

class UiText(object):
    def __init__(self, path):
        self.text = {}
        self.missing = set()
        if os.path.exists(path):
            for r in read_tsv(path):
                k = r.get("key", "").strip()
                if k:
                    self.text[k] = r.get("text", "").replace("\\n", "\n").replace("\\t", "    ")

    def __call__(self, key, **kw):
        t = self.text.get(key)
        if t is None:
            self.missing.add(key)
            t = "[" + key + "]"
            if kw:
                t += " " + " ".join("%s=%s" % (k, v) for k, v in sorted(kw.items()))
            return t
        if kw:
            try:
                return t.format_map(_SafeDict(kw))
            except (ValueError, IndexError):
                return t
        return t

    def has(self, key):
        return key in self.text


class _SafeDict(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def cell_width(s, amb_wide=False):
    w = 0
    for ch in s:
        if unicodedata.combining(ch):
            continue
        o = ord(ch)
        if o < 32 or 0x7f <= o < 0xa0:
            continue
        ea = unicodedata.east_asian_width(ch)
        if ea in ("W", "F") or (amb_wide and ea == "A"):
            w += 2
        else:
            w += 1
    return w


def fit(s, width, amb_wide=False):
    """Cut or pad s to exactly `width` display cells."""
    if cell_width(s, amb_wide) <= width:
        return s + " " * (width - cell_width(s, amb_wide))
    out = ""
    for ch in s:
        if cell_width(out + ch, amb_wide) > width - 2:
            break
        out += ch
    out += ".."
    return out + " " * (width - cell_width(out, amb_wide))


def norm_name(s):
    s = (s or "").casefold()
    for ch in MIDDLE_DOTS:
        s = s.replace(ch, "")
    return s.replace(".", "").replace("-", "").replace("'", "")


# ----------------------------------------------------------------- keys

class KeySource(object):
    """Base: get() returns a token: 'UP','DOWN','LEFT','RIGHT','PGUP','PGDN',
    'HOME','END','ENTER','ESC','BACK','CTRL_C' or a single character.
    read_line(prompt) returns a typed line. line_mode tells the menu whether
    single keys are available."""
    line_mode = False

    def get(self):
        raise NotImplementedError

    def read_line(self, prompt, out):
        raise NotImplementedError

    def drain(self):
        """Discard keys typed ahead (e.g. during a walk). Returns how many."""
        return 0

    def repeat_delay(self):
        """(menu int1) Seconds a held key waits before it auto-repeats on this console; None when unknown (fakes,
        no console)."""
        return None


def _console_repeat_delay():
    """(menu int1) The Windows keyboard repeat delay in seconds (setting 0..3 = about 0.25..1.0 s, read with
    SystemParametersInfo SPI_GETKEYBOARDDELAY, read only); None when it cannot be read."""
    try:
        import ctypes
        v = ctypes.c_uint(0)
        if ctypes.windll.user32.SystemParametersInfoW(0x0016, 0, ctypes.byref(v), 0) and v.value <= 3:
            return 0.25 * (v.value + 1)
    except Exception:
        pass
    return None


def _drain_console(m):
    n = 0
    if m is None:
        return 0
    try:
        while m.kbhit() and n < 100000:
            m.getwch()
            n += 1
    except Exception:
        pass
    return n


class MsvcrtKeys(KeySource):
    line_mode = False
    ARROWS = {"H": "UP", "P": "DOWN", "K": "LEFT", "M": "RIGHT", "I": "PGUP",
              "Q": "PGDN", "G": "HOME", "O": "END", "S": "DEL"}

    def __init__(self):
        import msvcrt
        self.m = msvcrt

    def drain(self):
        return _drain_console(self.m)

    def repeat_delay(self):
        return _console_repeat_delay()

    def get(self):
        ch = self.m.getwch()
        if ch in ("\x00", "\xe0"):
            return self.ARROWS.get(self.m.getwch(), "")
        if ch in ("\r", "\n"):
            return "ENTER"
        if ch == "\x1b":
            return "ESC"
        if ch == "\x08":
            return "BACK"
        if ch == "\x03":
            return "CTRL_C"
        return ch

    def read_line(self, prompt, out):
        out(prompt)
        if read_line_leftover() is not None:
            return read_line_polling(input, None)       # (int6b) the helper left inside input() takes this line
        try:
            return input()
        except EOFError:
            raise InputEnded()

    def read_line_poll(self, prompt, out, idle):
        """(menu int6, M28) read_line, calling idle() about every half second until the line is typed."""
        out(prompt)
        return read_line_polling(input, idle)


_LINE_LEFTOVER = {}     # (int6b) the helper thread of read_line_polling that the menu left inside input()


def read_line_leftover():
    """(int6b, review note) The helper thread a read_line_polling left behind (Ctrl+C, or another exception, in the
    menu's thread while the helper waited inside input()), as (thread, box), or None. A helper that has already
    returned holds a line typed before the current prompt: thrown away (None)."""
    t = _LINE_LEFTOVER.get("t")
    if t is None:
        return None
    if t.is_alive():
        return t, _LINE_LEFTOVER["box"]
    _LINE_LEFTOVER.clear()
    return None


def read_line_polling(input_fn, idle, step=0.5, finished=None):
    """(menu int6, M28) input_fn() in a helper thread; while it waits, idle() is called about every `step` s (never
    raises out of idle; idle None: no call). EOF -> InputEnded; Ctrl+C in the menu's own thread leaves as before (the
    helper thread is a daemon and ends with the menu). (int6b, review note) A helper left inside input() by an earlier
    read (Ctrl+C) is waited on instead of starting a second one: the next line the owner types answers this prompt
    (before, the leftover helper swallowed it)."""
    import threading
    left = read_line_leftover()
    if left is not None:
        t, box = left
    else:
        box = {}

        def run():
            try:
                box["v"] = input_fn()
            except BaseException as e:      # noqa - handed to the menu's thread
                box["e"] = e
        t = threading.Thread(target=run)
        t.daemon = True
        t.start()
    _LINE_LEFTOVER["t"], _LINE_LEFTOVER["box"] = t, box
    while True:
        t.join(step)
        if not t.is_alive():
            break
        if finished is not None and finished():
            # The launcher ended before an abort was confirmed. Leave the
            # sole pending input reader for the next prompt, just as on Ctrl+C.
            raise InputEnded()
        if idle is None:
            continue
        try:
            idle()
        except Exception:       # noqa - the poll never ends the line read
            pass
    _LINE_LEFTOVER.clear()
    if "e" in box:
        if isinstance(box["e"], EOFError):
            raise InputEnded()
        raise box["e"]
    return box["v"]


class LineKeys(KeySource):
    """Fallback without single keys: every answer is a typed line."""
    line_mode = True

    def __init__(self, input_fn=None):
        self.input_fn = input_fn or input
        self.m = None
        if input_fn is None:
            # on a real console the typed-ahead text sits in the console
            # input buffer and can be discarded the same way as single keys
            try:
                if sys.stdin.isatty():
                    import msvcrt
                    self.m = msvcrt
            except Exception:
                self.m = None

    def get(self):
        raise RuntimeError("line mode has no single keys")

    def read_line(self, prompt, out):
        out(prompt)
        if read_line_leftover() is not None:
            return read_line_polling(self.input_fn, None)   # (int6b) the helper left inside input() takes this line
        try:
            return self.input_fn()
        except EOFError:
            raise InputEnded()

    def read_line_poll(self, prompt, out, idle):
        """(menu int6, M28) read_line, calling idle() about every half second until the line is typed."""
        out(prompt)
        return read_line_polling(self.input_fn, idle)

    def drain(self):
        return _drain_console(self.m)

    def repeat_delay(self):
        return _console_repeat_delay() if self.m is not None else None


class ScriptedKeys(KeySource):
    """For tests: a list of key tokens; ('LINE', text) answers read_line.
    push() puts tokens into a type-ahead buffer (keys pressed while a walk
    runs); they are read before the script and discarded by drain()."""

    def __init__(self, tokens, line_mode=False):
        self.tokens = list(tokens)
        self.line_mode = line_mode
        self.pending = []
        self.drained = 0

    def push(self, tokens):
        self.pending.extend(tokens)

    def drain(self):
        n = len(self.pending)
        self.drained += n
        self.pending = []
        return n

    def _next(self):
        if self.pending:
            return self.pending.pop(0)
        if not self.tokens:
            raise InputEnded()
        return self.tokens.pop(0)

    def get(self):
        t = self._next()
        if isinstance(t, tuple):
            t = t[1]
        return t

    def read_line(self, prompt, out):
        out(prompt)
        t = self._next()
        if isinstance(t, tuple):
            t = t[1]
        out(t + "\n")
        return t

    # (menu int6, M28) tests: read_line_poll calls idle() this many times before the scripted line is read
    idle_calls = 0

    def read_line_poll(self, prompt, out, idle):
        for _ in range(self.idle_calls):
            idle()
        return self.read_line(prompt, out)


class _CapwaitKeys(object):
    """(menu int7b, item 5b) The key source of the menu while a capture-wait try runs with its screen output held back:
    every attribute is the real key source's; reading a key (get, read_line, read_line_poll) or looking at the console
    (m, for kbhit) first shows the held-back output (Menu._capwait_flush, which also puts the real key source back),
    so that the owner never answers a question he cannot see. drain, line_mode, auto_abort, repeat_delay: no flush.
    (menu int7b fix 1, review must-fix) The owner's cancel key typed during the try is never thrown away: drain and
    every key read first look at the keys typed so far (Menu._capwait_peek); a cancel key there ends the try as a
    cancel (_CapwaitCancelled) instead of showing a question, outside the watch of a running launcher."""
    FLUSH = ("get", "read_line", "read_line_poll", "m")

    def __init__(self, inner, menu):
        self.__dict__["_inner"] = inner
        self.__dict__["_menu"] = menu

    def __getattr__(self, name):
        menu = self._menu
        if name == "drain":
            menu._capwait_peek()        # (fix 1) a cancel key is noted, not drained away
        elif name in _CapwaitKeys.FLUSH:
            if not getattr(menu, "_in_watch", False) and menu._capwait_peek():
                raise _CapwaitCancelled()   # (fix 1) nothing of this try runs yet: the try ends as a cancel
            menu._capwait_flush()
        return getattr(self._inner, name)


class _CapwaitCancelled(BaseException):
    """(menu int7b fix 1, review must-fix) The owner pressed a cancel key (Esc, q, the left arrow, Backspace, Ctrl+C)
    while a capture-wait try was still held back (before its walking program started): raised only where no launcher
    of the try runs (before a start, or after the watch of a launcher that was told to stop); _capwait_run ends the
    wait as cancelled. A BaseException so that no 'except Exception' of the start path swallows it."""


def make_keys(force_lines=False):
    if force_lines:
        return LineKeys()
    try:
        if not sys.stdin.isatty():
            return LineKeys()
        return MsvcrtKeys()
    except Exception:
        return LineKeys()


def live_console_ok():
    """True when the menu runs on a real Windows console: stdin is a console
    handle and msvcrt works. Only there does Ctrl+C reach the menu as
    KeyboardInterrupt; in a Git Bash (mintty) window the MSYS runtime ends
    the menu and the launcher instead, and the driver walks on unwatched."""
    if os.name != "nt":
        return False
    try:
        if not sys.stdin.isatty():
            return False
        import msvcrt  # noqa: F401
        import ctypes
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-10)
        mode = ctypes.c_ulong()
        return bool(k.GetConsoleMode(h, ctypes.byref(mode)))
    except Exception:
        return False


def split_cmdline(cl):
    """Split a Windows command line into words (double quotes group, no
    escapes). Never raises."""
    out, cur, quoted, has = [], "", False, False
    for ch in cl or "":
        if ch == '"':
            quoted = not quoted
            has = True
            continue
        if ch in " \t" and not quoted:
            if cur or has:
                out.append(cur)
            cur, has = "", False
            continue
        cur += ch
    if cur or has:
        out.append(cur)
    return out


def _is_offline_python_cmd(words, bases):
    """True when a python command line is clearly an offline / test invocation
    that cannot drive the game (e.g., --sim, --dry-run, pytest, or tests/)."""
    low_words = [w.lower() for w in words[1:]]
    if any(w in ("--sim", "--dry-run", "tests", "-m") and (w != "-m" or "pytest" in low_words)
           for w in low_words):
        return True
    if any("pytest" in b for b in bases[1:]):
        return True
    if any(w.startswith("tests/") or "/tests/" in w for w in low_words):
        return True
    return False


def busy_names(procs, exe_name=""):
    """Names of running programs that control the character, from a list of
    (image name, command line). A script counts only when it is a word of
    the command line (not text inside a 'bash -c' command string). Offline
    test / simulator Python invocations are ignored."""
    exe_name = (exe_name or "").lower()
    busy = []
    for name, cl in procs:
        name = (name or "").lower()
        words = [w.replace("\\", "/") for w in split_cmdline(cl)]
        bases = [w.rsplit("/", 1)[-1].lower() for w in words]
        if (name in BUSY_EXES or (exe_name and name == exe_name)
                or (name.startswith("nav_") and name.endswith(".exe") and name != "nav_rec.exe")):
            busy.append(name)
        elif name.startswith("python"):
            if _is_offline_python_cmd(words, bases):
                continue
            for b in bases[1:]:
                if b in ("navdrive.py", "navmap.py", "ironforge_walk.py", "nav_supervisor.py"):
                    busy.append(b)
                    break
        elif name in ("bash.exe", "sh.exe"):
            for w, b in zip(words[1:], bases[1:]):
                wl = w.lower()
                if b in BUSY_SCRIPTS or (b.endswith(".sh") and any(d in wl for d in BUSY_SCRIPT_DIRS)):
                    busy.append(b)
                    break
    return sorted(set(busy))


def _is_driver_launcher_cmd(cmd):
    """True when cmd launches navgo_wait.sh (bash) or nav_supervisor.py (Python)."""
    if not cmd or len(cmd) < 2:
        return False
    for idx in (1, 2):
        if idx < len(cmd):
            base = os.path.basename(str(cmd[idx]).replace("\\", "/")).lower()
            if base in ("navgo_wait.sh", "nav_supervisor.py"):
                return True
    return False


# ----------------------------------------------------------------- verdicts

RX_START = re.compile(r"^start (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (?:navdrive )?(.*?)(?: \((?:navgo|user|quest)[^)]*\).*)?$", re.M)
RX_EXIT = re.compile(r"^exit=(-?\d+)\b[^\n]*?(\d\d:\d\d:\d\d)", re.M)
STOP_PENDING_EXIT = 131
RX_STOP_PENDING = re.compile(r"^navgo:\s+STOP_PENDING\b[^\r\n]*", re.M)


def is_stop_pending(rc=None, text=""):
    """True when supervisor returned STOP_PENDING_EXIT (131) or log contains navgo: STOP_PENDING."""
    if rc is not None and str(rc) == str(STOP_PENDING_EXIT):
        return True
    return bool(text and RX_STOP_PENDING.search(text))
RX_HARD = re.compile(r"HARD STOP \(([A-Za-z0-9_]+)\): ?(.*)$", re.M)
RX_STOPPED = re.compile(r"^(?:\d{4}-\d\d-\d\d \d\d:\d\d:\d\d )?(campaign stopped|stopped): (.*)$", re.M)
RX_EDITBOX = re.compile(r"campaign ends: editbox_in_window:? ?(.*)$", re.M)
RX_TARGET = re.compile(r"(?:^|\s)target (\d+) -> ([a-z_]+)[ \t]*(.*)$", re.M)
# (menu int8, F01) 'was silent before' too (navdrive writes it for an NPC kept silent): the pass's own state and reason
RX_NOTICE = re.compile(r"NOTICE: target (\d+) was (?:visited|silent) before; this pass ended ([a-z_]+) ?(.*)$", re.M)
RX_NOLEFT = re.compile(r"campaign: no target left", re.M)
RX_GO = re.compile(r"^(?:\d{4}-\d\d-\d\d \d\d:\d\d:\d\d )?go: ([a-z_]+)(?: \((.*)\))?\s*$", re.M)
RX_WALKED = re.compile(r"distance walked ([\d.]+) yd")
RX_LEGWALK = re.compile(r"leg \d+ -> [a-z_]+ at [\d.,]+ walked ([\d.]+) yd")
RX_REFUSED = re.compile(r"(navgo: REFUSED: .*)$", re.M)
RX_GAVEUP = re.compile(r"(GAVE UP: .*)$", re.M)
RX_LEGN = re.compile(r"leg (\d+) \(([^)]*)\) ([\d.]+) of ([\d.]+) yd")
RX_INTERACT = re.compile(r"interact2 -> (\w+)")

UNREACH_STATES = ("unreached", "failed", "needs_demo", "wrong_npc_answers",
                  "wrong_floor_suspected", "skip")

# campaign lines (navdrive.py Driver.campaign / record_target / _acct_end)
RX_KEPT = re.compile(r"(?:^|\s)target (\d+) keeps its state ([a-z_]+): (.*)$", re.M)
RX_NEXT = re.compile(r"(?:^|\s)next target (?:from the room chain: )?(\d+)\b", re.M)
RX_PUTBACK = re.compile(r"(?:^|\s)target (\d+) put back after a fight", re.M)
RX_ACCOUNT = re.compile(r"(?:^|\s)time account (\d+): ([a-z_]+), total ([\d.]+) s = [^\n]*?; "
                        r"(\d+) leg\(s\), ([\d.]+) yd", re.M)
RX_CAMPMAP = re.compile(r"campaign start on map (\d+)")
RX_NPCLEG = re.compile(r"(?:^|\s)npc (\d+) [^\n]*?: leg \d+ \(", re.M)
# the executor's interact2 result as the driver logs it; target= is the hard
# target after the try (clicked_target= and soft= are other fields)
RX_IA_RESULT = re.compile(r"interact2 result=([a-z_]+) npc=(\d+)\b([^\n]*)")
RX_IA_HARD = re.compile(r"(?:^|\s)target=(\d+)\b")
REVISIT_SILENT_NOTE = ("revisit: in reach on the hard target, nothing to say for this character "
                       "(the driver noted revisit_failed)")
RX_LINE_TIME = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) ")      # .match(text, line start)
RX_LINE_TIMES = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) ", re.M)


def target_verdict(state):
    """The state word of a 'target <id> -> <state>' line -> the verdict word
    of action visit."""
    if state in ("visited", "silent", "no_dialogue", "not_found", "no_label"):
        return state
    return state if state in UNREACH_STATES else "failed"


def revisit_silent_ok(text, nid, pos):
    """True when the pass of target nid that ends at pos (a NOTICE ... ended
    silent) has as its last interact2 result 'result=silent npc=<nid>' with
    the hard target 'target=<nid>': the character stood in reach of this very
    NPC. The pass starts after the last result / put-back line of nid before
    pos, so an interact2 of an earlier pass cannot count."""
    start = 0
    for rx in (RX_TARGET, RX_NOTICE, RX_KEPT, RX_PUTBACK):
        for m in rx.finditer(text, 0, pos):
            if m.group(1) == nid and m.end() <= pos:
                start = max(start, m.end())
    last = None
    for m in RX_IA_RESULT.finditer(text, start, pos):
        if m.group(2) == nid:
            last = m
    if last is None or last.group(1) != "silent":
        return False
    mt = RX_IA_HARD.search(last.group(3))
    return mt is not None and mt.group(1) == nid


_GAP_REASON = "target is off the road graph; no safe final 3D connection"
_DUP_GAP = re.compile(r"(?P<first>alt \d+ stand \d+: unreached: " + re.escape(_GAP_REASON) +
                      r")(?:; alt \d+ stand \d+: unreached: " + re.escape(_GAP_REASON) +
                      r")+(?=; alt \d+ stand \d+: |\)|$)")


def _target_reason(raw):
    # Preserve the original first 80 characters so full_reason can still find
    # the log. A repeated gap can otherwise hide a later, different failure.
    if len(raw) > 200 and _GAP_REASON in raw:
        raw = _DUP_GAP.sub(r"\g<first>", raw)
    return raw[:200]


def find_target_result(text, npc=None):
    """The result of one target in a driver log, counted as for a single visit
    (judge_log and --batch-record both use this, so they cannot drift apart):
      1. the LAST 'target <id> -> <state>' line of that id wins, wherever a
         NOTICE stands: record_target writes that line each time it sets the
         state, so the last one is the state the driver kept (a room chain
         retry or a seen-label visit later in the same campaign: unreached,
         then visited). A NOTICE never replaces it (the driver writes one
         only for a target already visited, and keeps visited). A single
         visit has one such line, so its verdict is the same as before;
      2. without such a line, the first 'NOTICE: target <id> was visited
         before; this pass ended <state>' -> revisit_failed, except a pass
         that ended silent on the hard target (revisit_silent_ok: the last
         interact2 result of that pass is silent with target=<id>): the
         character stood in reach of this very NPC and it had nothing to say
         for this character -> silent (reached, sub_state revisit_silent).
         A NOTICE silent without that proof (an older executor without the
         target field, a soft target) stays revisit_failed;
      3. without either, the first 'target <id> keeps its state <s>: ...'
         (failed only on a minimap stop on a trusted stretch; the driver does
         not count the attempt, but the walk did not reach) -> failed with
         sub_state kept_state.
    Without npc the first target line of any id counts (as before). Returns
    None or a dict with verdict, sub_state, reason, npc_id and pos (where its
    id stands)."""
    mt = None
    for m in RX_TARGET.finditer(text):
        if npc and m.group(1) != npc:
            continue
        mt = m
        if not npc:
            break
    if mt is not None:
        st = mt.group(2)
        return {"verdict": target_verdict(st), "sub_state": st, "npc_id": mt.group(1),
                "reason": _target_reason(mt.group(3).strip()), "pos": mt.start(1)}
    for mn in RX_NOTICE.finditer(text):
        if npc and mn.group(1) != npc:
            continue
        if mn.group(2) == "silent" and revisit_silent_ok(text, mn.group(1), mn.start()):
            return {"verdict": "silent", "sub_state": "revisit_silent", "npc_id": mn.group(1),
                    "reason": (REVISIT_SILENT_NOTE + "; driver: " + mn.group(3).strip())[:200],
                    "pos": mn.start(1)}
        return {"verdict": "revisit_failed", "sub_state": mn.group(2), "npc_id": mn.group(1),
                "reason": _target_reason(mn.group(3).strip()), "pos": mn.start(1)}
    for mk in RX_KEPT.finditer(text):
        if npc and mk.group(1) != npc:
            continue
        return {"verdict": "failed", "sub_state": "kept_state", "npc_id": mk.group(1),
                "reason": _target_reason("keeps its state %s: %s" % (mk.group(2), mk.group(3).strip())),
                "pos": mk.start(1)}
    return None


def clock_after(t0, hms):
    """The first HH:MM:SS at or after the datetime t0 (a log's start), or None."""
    if t0 is None:
        return None
    try:
        hh, mm, ss = [int(x) for x in hms.split(":")]
        t1 = t0.replace(hour=hh, minute=mm, second=ss)
    except ValueError:
        return None
    if t1 < t0:
        t1 += datetime.timedelta(days=1)
    return t1


def judge_log(text, action=None, npc_id=None, navgo_exit=None, stdout_text=""):
    """Read the verdict of one walk from the driver log text (and navgo's
    stdout when no log exists). Returns a dict with the keys verdict,
    hard_stop, reason, driver_exit, walked_yd, seconds, action, npc_id,
    sub_state, complete."""
    res = {"verdict": "unknown", "hard_stop": "", "reason": "",
           "driver_exit": "", "walked_yd": "", "seconds": "",
           "action": action or "", "npc_id": str(npc_id or ""),
           "sub_state": "", "complete": False, "args": ""}
    text = text or ""
    m = RX_START.search(text)
    t0 = None
    if m:
        res["args"] = m.group(2).strip()
        try:
            t0 = datetime.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            t0 = None
        parts = res["args"].split()
        if parts and not action:
            if parts[0] in ("visit", "go", "campaign", "corpserun"):
                res["action"] = parts[0]
        if parts and parts[0] == "visit" and len(parts) > 1 and not npc_id:
            res["npc_id"] = parts[1]
    action = res["action"]
    npc = res["npc_id"]
    me = RX_EXIT.search(text)
    if me:
        res["driver_exit"] = me.group(1)
        res["complete"] = True
        t1 = clock_after(t0, me.group(2))
        if t1 is not None:
            res["seconds"] = str(int((t1 - t0).total_seconds()))
    mw = RX_WALKED.search(text)
    if mw:
        res["walked_yd"] = str(int(round(float(mw.group(1)))))
    else:
        legs = [float(x) for x in RX_LEGWALK.findall(text)]
        if legs:
            res["walked_yd"] = str(int(round(sum(legs))))

    mp = RX_STOP_PENDING.search(text)
    if mp or (navgo_exit is not None and str(navgo_exit) == str(STOP_PENDING_EXIT)):
        res["verdict"] = "stopped"
        res["reason"] = (mp.group(0) if mp else "stop_pending: child exit unverified (exit %s)" % navgo_exit)[:200]
        res["complete"] = (navgo_exit is not None) or bool(mp)
        return res

    if not text.strip():
        # no log: the launcher refused or gave up before the driver started
        so = stdout_text or ""
        mg = RX_GAVEUP.search(so)
        mr = RX_REFUSED.search(so)
        if mg:
            res["verdict"], res["reason"] = "gave_up", mg.group(1)
        elif mr:
            res["verdict"], res["reason"] = "refused", mr.group(1)
        elif navgo_exit is not None and str(navgo_exit) == "9":
            res["verdict"], res["reason"] = "usage", so.strip()[-200:]
        elif navgo_exit is not None:
            res["verdict"] = "refused"
            res["reason"] = (so.strip().splitlines() or ["exit %s" % navgo_exit])[-1]
        else:
            res["verdict"] = "nolog"
        res["complete"] = navgo_exit is not None
        res["reason"] = res["reason"][:200]
        return res

    mh = RX_HARD.search(text)
    if mh:
        word = mh.group(1)
        res["hard_stop"] = word
        res["verdict"] = "dead" if word == "dead" else "hard_stop"
        res["reason"] = mh.group(2)[:200]
        return res
    ms = RX_STOPPED.search(text)
    if ms:
        res["verdict"] = "stopped"
        res["reason"] = ms.group(2)[:200]
        return res
    mb = RX_EDITBOX.search(text)
    if mb:
        res["verdict"] = "editbox"
        res["reason"] = mb.group(1)[:200]
        return res
    if action == CORPSE_ACTION:
        # (menu int4) navdrive.py corpserun: its hard stops are read above (rez_needs_a_look, no_corpse, ...); the end
        # line 'corpserun result=<word> ...' (ok, alive, refused, combat, dryrun) gives the verdict cr_<word>
        found = RX_CR_RESULT.findall(text)
        if found:
            res["verdict"] = "cr_" + found[-1][0]
            res["reason"] = found[-1][1].strip()[:200]
        elif RX_CR_FLED.search(text):
            res["verdict"] = "combat"
            res["reason"] = "corpserun: combat after the resurrection; fled"
        else:
            res["verdict"] = "incomplete" if not res["complete"] else "unknown"
        return res
    if action != "go":
        tr = find_target_result(text, npc)
        if tr is not None:
            for k in ("verdict", "sub_state", "reason"):
                res[k] = tr[k]
            return res
        if RX_NOLEFT.search(text):
            res["verdict"] = "nothing"
            return res
    mg = RX_GO.search(text)
    if mg:
        word = mg.group(1)
        res["reason"] = (mg.group(2) or "")[:200]
        res["verdict"] = {"arrived": "arrived", "failed": "go_failed",
                          "combat": "combat"}.get(word, "go_" + word)
        return res
    # A verified supervisor cancellation can interrupt a driver between
    # legs. Keep explicit results and safety stops above, never infer the
    # final distance or location from the last complete leg or a jump.
    if action in ("visit", "go") and str(navgo_exit) == "130" and res["driver_exit"] == "1":
        res.update(verdict="stopped", walked_yd="", cancelled_partial=True,
                   reason="cancelled (exit 130), driver exit 1, final distance and position unconfirmed")
        return res
    res["verdict"] = "incomplete" if not res["complete"] else "unknown"
    return res


# (menu int6, M11) phases that get the 'slower than usual' mark after SLOW_PHASE_S seconds
SLOW_PHASES = ("phase_loading", "phase_stand", "phase_planning")
SLOW_PHASE_S = 60
RX_NEXT_TARGET = re.compile(r"^(?:\d{4}-\d\d-\d\d \d\d:\d\d:\d\d )?next target \d+", re.M)
RX_ALTERNATIVE = re.compile(r": alternative \d+/\d+ at ")
# (menu int7, D) what navdrive.py prints after a leg's walk (read from its print sites, never run): the observation line
# of the leg's ingest (Driver ingest: 'leg N: observation rows written ...', the walk step has ended), the leg's end
# line ('<label>: leg N -> <word> at X,Y walked ...': arrived, stall, offroute, timeout, ...); a stall is followed by
# 'contact at', 'going round the blocked place', 'stall N at ... backing off ... and replanning' and the next leg's plan
# line, kind 'detour' for the way round. The phase follows the last of them after the last leg plan line.
RX_LEG_END = re.compile(r"\bleg (\d+) -> ([a-z_]+) at ")
RX_PORTAL_PASSED = re.compile(r"[\d.]+,[\d.]+: portal passed \(")
RX_LEG_OBS = re.compile(r"^(?:\d{4}-\d\d-\d\d \d\d:\d\d:\d\d )?leg \d+: observation rows written", re.M)
# (menu int7, E) navdrive.py LiveExecutor.blind_scan: logged right after self.blind is set; from then on every executor
# step of that process raises HardStop('blindgap') in blind_guard before its launch (NOTES_menu_int7.md, item E)
RX_BLIND_EXEC = re.compile(r"^(?:\d{4}-\d\d-\d\d \d\d:\d\d:\d\d )?x25: blindgap from the executor: ?(.*)$", re.M)
# (menu int7, D) the phases in which the character stands while the walking program works; their '{wait}' counts from
# the first of them in a row
STOP_PHASES = ("phase_leg_check", "phase_stalled", "phase_next_leg", "phase_leg_retry")
QUIET_STOP_S = 60           # (menu int7, D) a stop phase: the log not grown this long -> the 'no new message' line
QUIET_WALK_MIN_S = 45       # a walking phase: at least this long, else the leg's yards / QUIET_WALK_YD_S + 30 s
QUIET_WALK_YD_S = 5.0       # (slower than the walking pace of 7 yd/s: a normal leg never reaches the limit)
# (menu int7b, item 1: review note) the yards of a leg planned at walking pace (the leg line's 'leg walk_yd=W run_yd=R')
# count at this pace (an assumption below the walking pace, not a measurement), so that a long leg walked slowly does
# not get the 'no new message' line while it really walks
QUIET_WALK_PACE_S = 2.0
RX_LEG_WALKYD = re.compile(r"\bleg walk_yd=([\d.]+) run_yd=([\d.]+)")
RX_PATROL_WAIT = re.compile(
    r": patrol soft-wait: at watch point (\d+) [\d.]+,[\d.]+, waiting up to (\d+) s[ \t]*\r?$", re.M)
RX_PATROL_EVENT = re.compile(
    r": patrol soft-wait: (?:"
    r"(?P<end>visited|silent|unreached|not_found) \("
    r"|(?P<polls>\d+ s at watch point \d+, \d+ poll\(s\))"
    r"|(?P<press>\d+ consecutive frames confirmed id=\d+[^\n]*? -> interact try \d+)"
    r"|(?P<retry>try \d+ ended )"
    r"|(?P<check>frame 1/\d+ matched id=\d+))")


def _patrol_phase(text, start):
    # Only an actual arrival starts a vigil. Planned watch points and the leg
    # leading up to them also contain "patrol soft-wait" in their labels.
    pos = text.rfind(": patrol soft-wait: at watch point ", start)
    if pos < 0:
        return None
    wait = RX_PATROL_WAIT.match(text, pos)
    if not wait:
        return None
    phase = "phase_patrol_wait"
    for event in RX_PATROL_EVENT.finditer(text, wait.end()):
        if event.lastgroup == "end":
            return "phase_finishing", {}
        if event.lastgroup == "polls":
            phase = None
        elif event.lastgroup == "press":
            phase = "phase_interact"
        elif event.lastgroup == "check":
            phase = "phase_patrol_check"
        else:
            phase = "phase_patrol_wait"
    if phase == "phase_patrol_wait":
        return phase, dict(point=wait.group(1), limit=wait.group(2))
    return (phase, {}) if phase else None


def run_phase(text):
    """Return (phase key, kwargs) describing how far a running walk is. (menu int6, M11) A hard stop / a stop / a go
    that failed before the end: phase_stopping (no 'finishing' estimate); the planning split into the map load
    (phase_loading: before 'next target'), the choice of the stand (phase_stand: before the 'alternative ... stand'
    line) and the route (phase_planning)."""
    if not text:
        return "phase_checks", {}
    exit_line = RX_EXIT.search(text)
    if exit_line:
        code = int(exit_line.group(1))
        return ("phase_driver_error", {"code": code}) if code else ("phase_done", {})
    if RX_BLIND_EXEC.search(text):
        return "phase_blindgap", {}         # (menu int7, E) nothing more is walked in this run
    mg = RX_GO.search(text)
    if RX_HARD.search(text) or RX_STOPPED.search(text) or (mg and mg.group(1) != "arrived"):
        return "phase_stopping", {}
    if RX_TARGET.search(text) or mg or "campaign summary" in text or RX_CR_RESULT.search(text):
        return "phase_finishing", {}
    last_ia = None
    for mi in re.finditer(r"exec: [^\n]*interact2:\d+", text):
        last_ia = mi
    if last_ia is not None and RX_INTERACT.search(text, last_ia.end()) is None:
        return "phase_interact", {}
    legs = list(RX_LEGN.finditer(text))
    patrol = _patrol_phase(text, legs[-1].end() if legs else 0)
    if patrol:
        return patrol
    if legs:
        n, kind, part, whole = legs[-1].groups()
        # (menu int7, D) after the last leg plan line: its end line, else its observation line, else walking
        tail = text[legs[-1].end():]
        ends = list(RX_LEG_END.finditer(tail))
        if ends:
            word = ends[-1].group(2)
            # A confirmed portal transition completed this leg even when the old
            # executor reported offroute. A raw jump without our verdict is not enough.
            if word == "arrived" or RX_PORTAL_PASSED.match(tail, ends[-1].end()):
                return "phase_next_leg", {}
            return ("phase_stalled" if word == "stall" else "phase_leg_retry"), {}
        if RX_LEG_OBS.search(tail):
            return "phase_leg_check", {}
        # (menu int7b, item 1) the walk-pace yards of this leg (the quiet limit of _show_status)
        le = text.find("\n", legs[-1].end())
        mw = RX_LEG_WALKYD.search(text, legs[-1].end(), le if le >= 0 else len(text))
        wk = {"walk_yd": mw.group(1)} if mw else {}
        if "detour" in kind:
            return "phase_detour", dict({"leg": n, "yd": part, "total": whole}, **wk)
        return "phase_walking", dict({"leg": n, "yd": part, "total": whole}, **wk)
    if RX_ALTERNATIVE.search(text):
        return "phase_planning", {}
    if RX_NEXT_TARGET.search(text):
        return "phase_stand", {}
    if "campaign start on map" in text or RX_START.search(text):
        return "phase_loading", {}
    return "phase_planning", {}


RX_SCRIPT_RESULT = re.compile(r"\bnpc (\d+): interact2 result=")
RX_SEEK_CHUNK = re.compile(r"^\S* ?chunk (\d+) \(", re.M)
# (menu int7, F) meshgo.sh's plan line: 'MESHPLAN npc=<id> ok=1 ... len_yd=<yards> ...' (the planned route's length)
RX_MESHPLAN_LEN = re.compile(r"\bMESHPLAN npc=\d+ ok=1 [^\n]*?\blen_yd=([\d.]+)")


def script_phase(text, names, kind=""):
    """(menu int6, M11) (phase key, kwargs) of a running route / 3D-map / seek script from its own output: before its
    first line sphase_prep (preparing); walking to the i-th NPC of n sphase_walk; at the stand sphase_talk; seeking (seek
    chunks) sphase_seek; the way back sphase_back; the END line sphase_end. (menu int7, F / G) kind 'mesh' (meshgo.sh):
    before its MESHPLAN line sphase_plan_mesh, after it sphase_walk_mesh with the planned yards, the way back
    sphase_back_mesh (to where the character started); every NPC talked to, no way back line yet: sphase_talked.
    (travel, 2026-12-02) kind 'travel' (a route out of the city, names = [the route's name]): tphase_run while it runs,
    tphase_end once its end line (or the 'exit=' line) is there."""
    names = list(names or []) or ["-"]
    total = len(names)
    t = text or ""
    if kind == "darkshore":
        if RX_TRAVEL_END.fullmatch(t.rstrip().split("\n")[-1]):
            return "tphase_end", {"name": names[0]}
        stages = RX_BOAT_STAGE.findall(t)
        if stages:
            return "tphase_boat_" + stages[-1], {}
        return "tphase_run", {"name": names[0]}
    if kind == "travel":
        done = RX_EXIT.search(t) or RX_TRAVEL_END.search(t) or RX_TRAVEL_STEP_END.search(t) or \
            RX_TRAVEL_REFUSED.search(t)
        return ("tphase_end" if done else "tphase_run"), {"name": names[0]}
    if not t.strip():
        return "sphase_prep", {}
    if RX_SCRIPT_END.search(t):
        return "sphase_end", {}
    if re.search(r"^\S* ?(?:way back:|route back)", t, re.M):
        return ("sphase_back_mesh" if kind == "mesh" else "sphase_back"), {}
    done = []
    for mm in RX_SCRIPT_RESULT.finditer(t):
        if mm.group(1) not in done:
            done.append(mm.group(1))
    k = len(done)
    chunks = RX_SEEK_CHUNK.findall(t)
    if chunks and not k:
        return "sphase_seek", {"name": names[0], "i": chunks[-1]}
    arrived = re.search(r"route in: result=arrived|walk 1 \(.*result=arrived|stand talk id=|look:", t)
    if k == 0:
        if arrived:
            return "sphase_talk", {"name": names[0]}
        if kind == "mesh":
            plans = RX_MESHPLAN_LEN.findall(t)
            if not plans:
                return "sphase_plan_mesh", {"name": names[0]}
            return "sphase_walk_mesh", {"name": names[0], "yd": "%.0f" % float(plans[-1])}
        return "sphase_walk", {"name": names[0], "i": 1, "n": total}
    if k < total:
        return "sphase_walk", {"name": names[k], "i": k + 1, "n": total}
    return "sphase_talked", {}


# ----------------------------------------------------------------- batch record

def _line_time(text, pos):
    """The time stamp at the start of the line that holds pos, or ''."""
    m = RX_LINE_TIME.match(text, text.rfind("\n", 0, pos) + 1)
    return m.group(1) if m else ""


def _secs_between(a, b):
    try:
        t0 = datetime.datetime.strptime(a, "%Y-%m-%d %H:%M:%S")
        t1 = datetime.datetime.strptime(b, "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return ""
    return str(int((t1 - t0).total_seconds())) if t1 >= t0 else ""


def batch_results(text, ids):
    """Split the log of one campaign over several NPCs ('navdrive.py campaign
    --ids a,b,c --revisit') into one result per id of ids, each as if it had
    been a single visit. Returns (results, log) where results is a list (in
    the order of ids) of dicts npc_id, verdict, sub_state, hard_stop, reason,
    seconds, walked_yd, t_end, and log is a dict t_start, t_exit, map_id,
    driver_exit, stop ("-" or hard_stop, dead, stopped, editbox, incomplete,
    crashed), stop_reason, in_work.

    Per id:
      * the target in work when the log ends with a HARD STOP (dead), a
        'stopped:' line, an edit box end, without an exit line, or with an
        exit line but no 'campaign summary' (crashed) gets that verdict (as
        judge_log ranks them for a single visit, the stop wins over an
        earlier result line of the same id); seconds from its 'next target'
        line to the stop line, walked_yd from its legs. An edit box end on
        the window of ANOTHER npc (the target before) leaves the target in
        work as the driver leaves it: not counted (its earlier result, else
        not_run);
      * else its result line (find_target_result: the rule judge_log uses;
        of several target lines the last), seconds / walked_yd from the
        first 'time account <id>:' line after it, i.e. of that pass only
        (none for a soft-target visit, which has no account);
      * a target in work without any result in a log that ended normally
        (e.g. a batch time limit inside it): 'unknown';
      * else 'not_run' (never chosen, the campaign ended before it, or put
        back after a fight and not taken again: the driver does not count
        those attempts either)."""
    lg = judge_log(text)
    ms = RX_START.search(text)
    t_start = ms.group(1) if ms else ""
    t0 = None
    try:
        t0 = datetime.datetime.strptime(t_start, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        t0 = None
    me = RX_EXIT.search(text)
    t_exit = ""
    if me:
        t1 = clock_after(t0, me.group(2))
        t_exit = t1.strftime("%Y-%m-%d %H:%M:%S") if t1 is not None else ""
    else:
        stamps = RX_LINE_TIMES.findall(text)
        t_exit = stamps[-1] if stamps else t_start
    mm = RX_CAMPMAP.search(text) or re.search(r"--map (\d+)", lg["args"])
    map_id = mm.group(1) if mm else str(LAUNCHER_MAPS[0])

    stop, stop_pos, stop_reason = "-", None, ""
    if lg["verdict"] in ("hard_stop", "dead", "stopped", "editbox"):
        stop, stop_reason = lg["verdict"], lg["reason"]
        rx = {"hard_stop": RX_HARD, "dead": RX_HARD, "stopped": RX_STOPPED,
              "editbox": RX_EDITBOX}[stop]
        stop_pos = rx.search(text).start(1)
    elif not lg["complete"]:
        stop = "incomplete"
        stop_reason = "the log ends without an exit line"
    elif "campaign summary" not in text:
        # Driver._campaign writes its summary at every end it handles (also
        # after a hard stop or a 'stopped'); an exit line without it is an
        # exception the campaign did not catch (a traceback, exit=1)
        stop = "crashed"
        stop_pos = me.start()
        last = [ln.strip() for ln in text[:me.start()].splitlines() if ln.strip()]
        tb = "Traceback (most recent call last)" in text and last
        stop_reason = "exit=%s without a campaign summary%s" % (
            lg["driver_exit"], (": " + last[-1]) if tb else "")

    # the target in work: the id of the last 'next target' / leg start line,
    # unless a result or put-back line of that id follows it
    starts = [(m.start(1), m.group(1)) for rx in (RX_NEXT, RX_NPCLEG) for m in rx.finditer(text)]
    in_work, work_pos = None, None
    if starts:
        work_pos, in_work = max(starts)
        for rx in (RX_TARGET, RX_NOTICE, RX_KEPT, RX_PUTBACK):
            if any(m.group(1) == in_work and m.start(1) > work_pos for m in rx.finditer(text)):
                in_work, work_pos = None, None
                break
    if in_work is not None:
        # the start of this pass: its first start line after its last result /
        # put-back line (a target taken again after a fight, a room chain retry)
        ends = [m.start(1) for rx in (RX_TARGET, RX_NOTICE, RX_KEPT, RX_PUTBACK) for m in rx.finditer(text)
                if m.group(1) == in_work and m.start(1) < work_pos]
        last_end = max(ends) if ends else -1
        work_pos = min(p for p, nid in starts if nid == in_work and p > last_end)
    not_counted = None
    if stop == "editbox" and in_work is not None:
        mw = re.match(r"the window of npc (\d+)", stop_reason)
        if mw and mw.group(1) != in_work:
            # the window of the target before is still open (navdrive: 'target
            # T keeps its state S (attempt not counted)'): T was not walked to,
            # so it is not in work; its earlier result in this log, else not_run
            not_counted = (in_work, "not counted: the window of npc %s was still open (edit box end)"
                           % mw.group(1))
            in_work, work_pos = None, None
    accounts = list(RX_ACCOUNT.finditer(text))

    out = []
    for nid in ids:
        r = {"npc_id": nid, "verdict": "not_run", "sub_state": "", "hard_stop": "",
             "reason": "not started in this log", "seconds": "", "walked_yd": "", "t_end": ""}
        if not_counted and nid == not_counted[0]:
            r["reason"] = not_counted[1]
        tr = find_target_result(text, nid)
        if nid == in_work and (stop != "-" or tr is None):
            end = stop_pos if stop_pos is not None else len(text)
            r["verdict"] = stop if stop != "-" else "unknown"
            r["hard_stop"] = lg["hard_stop"] if stop in ("hard_stop", "dead") else ""
            r["reason"] = stop_reason if stop != "-" else "no result line for this target"
            r["t_end"] = (_line_time(text, stop_pos) if stop_pos is not None else "") or t_exit
            r["seconds"] = _secs_between(_line_time(text, work_pos), r["t_end"])
            legs = [float(x) for x in RX_LEGWALK.findall(text, work_pos, end)]
            r["walked_yd"] = str(int(round(sum(legs)))) if legs else ""
        elif tr is not None:
            r["verdict"], r["sub_state"], r["reason"] = tr["verdict"], tr["sub_state"], tr["reason"]
            r["t_end"] = _line_time(text, tr["pos"]) or t_exit
            for ma in accounts:
                if ma.group(1) == nid and ma.start(1) > tr["pos"]:
                    r["seconds"] = str(int(round(float(ma.group(3)))))
                    r["walked_yd"] = str(int(round(float(ma.group(5)))))
                    break
        out.append(r)
    return out, {"t_start": t_start, "t_exit": t_exit, "map_id": map_id,
                 "driver_exit": lg["driver_exit"], "stop": stop, "stop_reason": stop_reason,
                 "in_work": in_work or ""}


def _ascii(s):
    s = "" if s is None else str(s)
    s = s.replace("\t", " ").replace("\r", " ").replace("\n", " ")
    return s.encode("ascii", "replace").decode("ascii")


def batch_record(log, ids_text, paths, command=None, navgo_exit=None, out=None):
    """--batch-record: one menu_runs row per NPC of a campaign log (none for
    not_run). Prints plain ASCII lines for a shell script. Returns the exit
    code: 0, 3 when the log ended with a stop, 2 on a usage error, an
    unreadable log, a navgo exit other than 0 or while a menu walk holds the
    lock (nothing written then). A row this log already has in the runs file
    (same log_name, t_start, npc_id) is not written again."""
    out = out or (lambda s: print(s))

    def err(msg):
        out("batch-record error: " + _ascii(msg))
        return 2

    if ids_text is None:
        return err("--ids is required with --batch-record")
    ids = []
    for x in split_list(ids_text, ", \t;"):
        if not re.match(r"^[0-9]+$", x):
            return err("not an npc id: %s" % x)
        if x not in ids:
            ids.append(x)        # a repeated id would record the same result twice
    if not ids:
        return err("--ids is empty")
    if navgo_exit is not None and str(navgo_exit) != "0":
        # navgo.sh exits 0 whenever it started the driver; every other code is
        # a refused start (or navgo_wait.sh's GAVE UP), which leaves an older
        # log of the same name untouched: it is not the log of this run
        return err("navgo exit %s: the driver was not started, the log is not of this run "
                   "(leave out --navgo-exit to record it anyway)" % navgo_exit)
    lock = paths.lock_file()
    if os.path.exists(lock):
        # a menu walk is running: menu_round.sh reads the LAST line of the runs
        # file as the row of that walk, so no other row may land in between
        try:
            with open(lock, "r", encoding="utf-8") as f:
                lpid = int((f.read().split() or ["0"])[0])
        except (OSError, ValueError):
            lpid = 0
        try:
            young = time.time() - os.path.getmtime(lock) <= 10
        except OSError:
            young = False
        if (lpid and lpid != os.getpid() and pid_alive(lpid)) or (not lpid and young):
            return err("a menu walk is running (lock %s, pid %s): run --batch-record after it" % (
                lock, lpid or "?"))
    p = log
    if not os.path.exists(p) and os.path.exists(os.path.join(paths.logs, p)):
        p = os.path.join(paths.logs, p)
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except (OSError, IOError) as e:
        return err("cannot read the log %s: %s" % (p, e))
    if not RX_START.search(text):
        return err("not a driver log (no start line): %s" % p)
    results, lg = batch_results(text, ids)
    log_name = os.path.basename(p)
    rf = paths.runs_file(False)
    try:
        # rows of this log written by an earlier call (a retry, a manifest read
        # twice) are not written again: one walk must not count twice
        have = set((r.get("log_name", ""), r.get("t_start", ""), r.get("npc_id", ""))
                   for r in (read_tsv(rf) if os.path.exists(rf) else []))
    except (OSError, IOError) as e:
        return err("cannot read %s: %s" % (rf, e))
    try:
        for r in results:
            if r["verdict"] == "not_run":
                continue
            if (log_name, lg["t_start"], r["npc_id"]) in have:
                r["reason"] = "already recorded, no row written; " + r["reason"]
                continue
            append_tsv(rf, RUN_COLUMNS, {
                "t_start": lg["t_start"], "t_end": r["t_end"], "map_id": lg["map_id"],
                "npc_id": r["npc_id"], "action": "visit", "command": command or "batch",
                "log_name": log_name, "navgo_exit": "" if navgo_exit is None else navgo_exit,
                "driver_exit": lg["driver_exit"], "verdict": r["verdict"],
                "hard_stop": r["hard_stop"], "reason": r["reason"][:200],
                "seconds": r["seconds"], "walked_yd": r["walked_yd"]})
    except (OSError, IOError) as e:
        return err("cannot write %s: %s" % (paths.runs_file(False), e))
    n_reach = n_other = n_not = 0
    for r in results:
        if r["verdict"] == "not_run":
            n_not += 1
        elif r["verdict"] in REACHED_VERDICTS:
            n_reach += 1
        else:
            n_other += 1
        out(_ascii("batch-record %s %s %s s %s yd %s" % (
            r["npc_id"], r["verdict"], r["seconds"] or "-", r["walked_yd"] or "-",
            r["reason"] or "-")).rstrip())
    out("batch-record summary: ids %d, reached %d, other %d, not_run %d, stop %s" % (
        len(results), n_reach, n_other, n_not, lg["stop"]))
    return 3 if lg["stop"] != "-" else 0


# ----------------------------------------------------------------- data

# (menu ui6, 2026-11-27) browse-only cities and the owner's two order files (wowhelper/data/npcmenu/)
BROWSE_MAPS_DEFAULT = [1455]                    # Ironforge: lists only (menu_config.json browse_maps overrides it)
DISTRICT_ORDER_FILE = "district_order_%d.txt"   # one district per line (label or key), the first is shown first
NPC_CLASSES_FILE = "npc_classes.tsv"            # class, label, match: one class per line, the first is shown first
SERVICE_CATEGORIES = {"flight": "flight", "auction": "auctioneer", "bank": "banker", "inn": "innkeeper"}
STORMWIND_GROUPS = ("quest", "supply", "repair", "vendor", "hunter", "profession", "classtrainer", "service")
POS_READ_TIMEOUT = 1.5                          # seconds the menu waits for the one position read when it opens


def read_name_lines(path):
    """The non-empty lines of a small text file, '#' lines left out ([] when the file is missing or unreadable)."""
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return [ln.strip() for ln in f.read().split("\n") if ln.strip() and not ln.strip().startswith("#")]
    except (IOError, OSError, UnicodeDecodeError):
        return []


def read_npc_classes(path):
    """npc_classes.tsv -> [{key, label, rule}] in file order ([] when missing or unreadable: the old order)."""
    try:
        rows = read_tsv(path) if os.path.exists(path) else []
    except (IOError, OSError, UnicodeDecodeError):
        return []
    out = []
    for r in rows:
        key = r.get("class", "").strip()
        rule = r.get("match", "").strip()
        if key and rule:
            out.append({"key": key, "label": r.get("label", "").strip() or key, "rule": rule})
    return out


def npc_class_fits(rule, n):
    """True when an NPC fits a class rule of npc_classes.tsv: alternatives separated by ';', each one of
    'role' (the NPC has this role), 'role:word,word' (the role and a title holding one of the words),
    ':word,word' (a title holding one of the words) or '*' (every NPC). Words match the English or the
    Chinese title, any case. (menu ui6b) An English word (ASCII) matches whole words only ('Ale' no longer hits
    'Shady Dealer'); one ending in '*' matches the start of a word ('Alchem*' hits 'Alchemist'); a Chinese word
    matches anywhere in the title, as before (class_word_in)."""
    titles = (n.title_en + "\n" + n.title).casefold()
    for alt in split_list(rule, ";"):
        if alt == "*":
            return True
        role, _, words = alt.partition(":")
        role = role.strip()
        if role and role not in n.roles:
            continue
        ws = [w.strip().casefold() for w in words.split(",") if w.strip()]
        if not ws:
            if role:
                return True
            continue
        if any(class_word_in(w, titles) for w in ws):
            return True
    return False


def class_word_in(w, text):
    """(menu ui6b) True when a rule word of npc_classes.tsv (casefolded) is in a casefolded title text: an ASCII
    word as a whole word (no letter or digit right before or after it), with a trailing '*' as the start of a word;
    any other word (Chinese) anywhere."""
    if not all(ord(c) < 128 for c in w):
        return w in text
    pre = w.endswith("*")
    w = w.rstrip("*").strip()
    if not w:
        return False
    return re.search(r"(?<![0-9a-z])" + re.escape(w) + ("" if pre else r"(?![0-9a-z])"), text) is not None


def in_shape(shape, points, x, y):
    """True when map point (x, y) lies in a districts_<map>.tsv shape: polygon ('x,y x,y ...') or box
    ('x1,y1 x2,y2'); any other shape is never hit."""
    pts = []
    for tok in (points or "").split():
        a = tok.split(",")
        if len(a) == 2 and fnum(a[0]) is not None and fnum(a[1]) is not None:
            pts.append((fnum(a[0]), fnum(a[1])))
    shape = (shape or "").strip()
    if shape == "box" and len(pts) == 2:
        return (min(pts[0][0], pts[1][0]) <= x <= max(pts[0][0], pts[1][0])
                and min(pts[0][1], pts[1][1]) <= y <= max(pts[0][1], pts[1][1]))
    if shape != "polygon" or len(pts) < 3:
        return False
    inside = False
    j = len(pts) - 1
    for i in range(len(pts)):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > y) != (yj > y):
            if x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                inside = not inside
        j = i
    return inside


def menu_pos_reader(paths):
    """(menu ui6) The one position read of the menu when it opens: the read-only recorder's 'hud' step
    (nav_rec.exe navchar:<number>;hud, the read the round's guards use; it sends nothing to the game), with a
    POS_READ_TIMEOUT time limit. None (no read) when nav_rec.exe or the character's number is missing, or when the
    environment sets NAVMENU_NO_POS_READ=1 (navmenu_test.py sets it: no test starts the real reader)."""
    if paths is None or os.environ.get("NAVMENU_NO_POS_READ", "") == "1":
        return None
    who = char_hash(paths.wowhelper)
    if not who or not os.path.isfile(os.path.join(paths.wowhelper, "nav_rec.exe")):
        return None
    steps = "navchar:%s;hud" % who

    def read():
        return parse_hud(nav_rec_run(paths, steps, timeout=POS_READ_TIMEOUT))

    def departure():
        # Reuse the strip process. A previous window can be closed by the
        # menu before the supervisor even starts. No key is sent by hudcal.
        from nav_supervisor import frame_refusal
        out = nav_rec_run(paths, steps + ";hudcal", timeout=POS_READ_TIMEOUT)
        hud = parse_hud(out)
        why = frame_refusal(out)
        if hud and why:
            hud["frame_issue"] = "aspect" if why.startswith("frame aspect ") else "framesize"
        return hud

    read.departure = departure
    return read


FRESH_POS_AGE = 20.0        # (menu ui6b) seconds: a walk record younger than this gives the position while a walk runs
FRESH_POS_TAIL = 8192       # (menu ui6b) bytes read from the end of that record


def walk_under_way(paths):
    """(menu ui6b) The marker file of a live walk under way, '' when none: data/npcmenu/ROUND_RUNNING (a
    --hand-round / --fast round or menu_round_batch.sh) or data/npcmenu/menu_live.lock (a live walk started from a
    menu: the lock is taken before its launcher starts and removed only after the launcher has ended). The files
    are only looked at (no process list, no pid test): a left-over file also counts, so the menu never starts the
    recorder beside a walk. Never raises."""
    if paths is None:
        return ""
    try:
        for p in (os.path.join(paths.data, ROUND_MARK), paths.lock_file()):
            if os.path.exists(p):
                return p
    except Exception:
        return ""
    return ""


def csv_last_pos(path):
    """(menu ui6b) The position in the last complete row of a walk record csv with columns x and y (the
    executor's walk2_<n>.csv: ms,x,y,...; the read-only recorder's hudlog csv: ms,ok,...,x,y,...,mapid,...), as a
    hud-like dict {'map', 'pos', 'src'}, or None. The map is the mapid column when the csv has one, else the
    launcher map (a live walk of the menu runs only there); a row with ok other than 1, or x / y outside 0..100,
    gives None. Never raises."""
    try:
        with open(path, "rb") as f:
            head = f.readline().decode("ascii", "replace").strip().split(",")
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - FRESH_POS_TAIL))
            tail = f.read().decode("ascii", "replace")
        cols = [c.strip().lower() for c in head]
        if "x" not in cols or "y" not in cols:
            return None
        rows = [ln.split(",") for ln in tail.split("\n")[:-1]]     # the last piece may be a row being written
        rows = [r for r in rows if len(r) == len(cols)]
        if not rows:
            return None
        r = rows[-1]
        x, y = fnum(r[cols.index("x")]), fnum(r[cols.index("y")])
        if x is None or y is None or not (0 <= x <= 100 and 0 <= y <= 100):
            return None
        if "ok" in cols and r[cols.index("ok")].strip() != "1":
            return None
        m = LAUNCHER_MAPS[0]
        if "mapid" in cols:
            m = int(fnum(r[cols.index("mapid")]))
        return {"map": str(m), "pos": "%.4f,%.4f" % (x, y), "src": path}
    except Exception:
        return None


def fresh_walk_pos(logs_dir, max_age=FRESH_POS_AGE, now=None):
    """(menu ui6b) The character's position from the freshest record a running walk writes: the newest *.csv of
    logs/nav2 (by modification time, younger than max_age seconds) that csv_last_pos can read. Both writers append
    one row per captured frame while the walk or the recording runs, so a csv changed within the last seconds holds
    the position of that moment. None when there is none. Never raises; reads only."""
    try:
        now = time.time() if now is None else now
        fresh = []
        with os.scandir(logs_dir) as it:
            for e in it:
                if not e.name.lower().endswith(".csv"):
                    continue
                try:
                    mt = e.stat().st_mtime
                except OSError:
                    continue
                if -5 <= now - mt <= max_age:
                    fresh.append((mt, e.path))
        for mt, p in sorted(fresh, reverse=True):
            h = csv_last_pos(p)
            if h is not None:
                return h
    except Exception:
        return None
    return None


# ----------------------------------------------------------------- (menu int4) dead or alive, where the corpse lies
def flags1_int(v):
    """(menu int4) flags1 of the strip ('0x20067', an int, or a csv cell) as an int; None when it is not a hex value of
    1-8 digits."""
    if isinstance(v, int):
        return v
    s = (v or "").strip()
    if s[:2].lower() == "0x":
        s = s[2:]
    if not s or len(s) > 8 or not re.match(r"^[0-9A-Fa-f]+$", s):
        return None
    return int(s, 16)


def life_of(flags1):
    """(menu int4) 'alive', 'body' (dead, the spirit not released: the dead bit without the ghost bit) or 'ghost' (the
    ghost bit; a released ghost carries both); None when flags1 cannot be read. The bits are the walking program's
    (F1_DEAD_BIT / F1_GHOST_BIT = navmap.F1_DEAD / F1_GHOST). Pure."""
    f = flags1_int(flags1)
    if f is None:
        return None
    if f & F1_GHOST_BIT:
        return "ghost"
    if f & F1_DEAD_BIT:
        return "body"
    return "alive"


def rec_rows(path):
    """(menu int4) The usable rows of one record csv, in file order, as dicts {t, ms, x, y, map, life, idx}: the
    read-only recorder's demo_*_after.csv (ms,ok,counter,x,y,heading,speed,flags1,flags2,mapid,...) or the executor's
    walk2_*.csv (ms,x,y,facing,speed,flags1,...; no map column: map None, menu int5). t = the row's time, estimated from
    the file's modification time (= its last row) minus the ms between that row and the last one. A row with ok other
    than 1, x / y outside 0..100 or an unreadable flags1 is left out. [] when the file cannot be read. Never raises."""
    try:
        mt = os.path.getmtime(path)
        with open(path, "rb") as f:
            text = f.read().decode("ascii", "replace")
    except Exception:
        return []
    lines = text.split("\n")
    if not lines:
        return []
    cols = [c.strip().lower() for c in lines[0].split(",")]
    try:
        ims, ix, iy, ifl = cols.index("ms"), cols.index("x"), cols.index("y"), cols.index("flags1")
    except ValueError:
        return []
    iok = cols.index("ok") if "ok" in cols else None
    imap = cols.index("mapid") if "mapid" in cols else None
    out = []
    last_ms = None
    for k, ln in enumerate(lines[1:]):
        r = ln.strip().split(",")
        if len(r) != len(cols):
            continue
        ms = fnum(r[ims])
        if ms is None:
            continue
        last_ms = ms
        if iok is not None and r[iok].strip() != "1":
            continue
        x, y = fnum(r[ix]), fnum(r[iy])
        life = life_of(r[ifl])
        if x is None or y is None or life is None or not (0 <= x <= 100 and 0 <= y <= 100):
            continue
        m = None        # (menu int5, B2) walk2_*.csv has no map column: the map is not known (was the launcher map)
        if imap is not None:
            mv = fnum(r[imap])
            if mv is None:
                continue
            m = int(mv)
        out.append({"ms": ms, "x": x, "y": y, "map": m, "life": life, "idx": k})
    for row in out:
        row["t"] = mt - (last_ms - row["ms"]) / 1000.0
    return out


def death_json_corpse(path, now=None):
    """(menu int4) The corpse from the walking program's last_death.json, or (None, why). Trusted only when the strip
    line it recorded shows the dead bit WITHOUT the ghost bit (a death seen during a walk: that position is the body's);
    a row written from a ghost (flags1 0x20067, today 19:37) is where the ghost stood, not the corpse. Also not when it
    is older than CORPSE_REC_MAX_AGE. Returns ({x, y, map, t, src: 'json'}, '')."""
    now = time.time() if now is None else now
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        return None, "nofile"
    mf = RX_FLAGS1.search(str(d.get("line") or ""))
    life = life_of(mf.group(1)) if mf else None
    if life != "body":
        return None, "ghostrow" if life == "ghost" else "noflags"
    try:
        t = time.mktime(time.strptime(str(d.get("t", "")).strip(), "%Y-%m-%d %H:%M:%S"))
        x, y, m = float(d["x"]), float(d["y"]), int(d["map"])
    except Exception:
        return None, "unreadable"
    if now - t > CORPSE_REC_MAX_AGE:
        return None, "old"
    return {"x": x, "y": y, "map": m, "t": t, "src": "json"}, ""


def rec_files(logs_dir, now=None):
    """(menu int4) The newest record csvs of logs/nav2 (demo_*_after.csv, walk2_*.csv) modified within
    CORPSE_REC_MAX_AGE, newest first, at most CORPSE_REC_MAX_FILES. Never raises."""
    now = time.time() if now is None else now
    found = []
    try:
        with os.scandir(logs_dir) as it:
            for e in it:
                nm = e.name.lower()
                if not nm.endswith(".csv") or not (nm.startswith("walk2_") or
                                                   (nm.startswith("demo_") and nm.endswith("_after.csv"))):
                    continue
                try:
                    mt = e.stat().st_mtime
                except OSError:
                    continue
                if now - mt <= CORPSE_REC_MAX_AGE:
                    found.append((mt, e.path))
    except Exception:
        return []
    return [p for mt, p in sorted(found, reverse=True)[:CORPSE_REC_MAX_FILES]]


def find_corpse(paths, now=None, files=None):
    """(menu int4) Where the corpse of the CURRENT death lies, for a ghost (a body stands on its corpse: the strip gives
    it). Returns {x, y, map, src ('json' | 'rec'), file, t} or {'why': ...} when it is not known.
    (1) data/nav/<map>/last_death.json when death_json_corpse trusts it and no record has an alive row more than
        CORPSE_JSON_SLACK seconds after its time;
    (2) else the records (rec_files; menu int5: only those with a map column, i.e. demo_*_after.csv, can name the
        corpse; walk2_*.csv rows count only for "alive later"): in one record an alive row followed by a dead row (body or ghost) at most
        CORPSE_GAP_MS later; the corpse = the dead row's position when it is a body, else the alive row's; that death is
        the current one only when no row of ANY record is alive later than it (CORPSE_OVERLAP_S slack for the times
        estimated from the file times); the latest such death counts;
    (3) else {'why': 'unknown'} (no record shows the moment of the death, e.g. it happened while nothing recorded).
    Reads only."""
    now = time.time() if now is None else now
    files = rec_files(paths.logs, now) if files is None else files
    rows = {}
    alive_t = None
    for p in files:
        rr = rec_rows(p)
        rows[p] = rr
        for r in rr:
            if r["life"] == "alive" and (alive_t is None or r["t"] > alive_t):
                alive_t = r["t"]
    why = "unknown"
    for m in LAUNCHER_MAPS:
        c, w = death_json_corpse(os.path.join(paths.nav, str(m), "last_death.json"), now)
        if c is not None:
            if alive_t is not None and alive_t > c["t"] + CORPSE_JSON_SLACK:
                why = "json_stale"
            else:
                c["file"] = "last_death.json"
                return c
    best = None
    for p, rr in rows.items():
        for a, d in zip(rr, rr[1:]):
            if a["life"] != "alive" or d["life"] == "alive":
                continue
            if a["map"] is None or d["map"] is None:
                continue        # (menu int5, B2) a record without a map (walk2_*.csv): only for "alive later", never the corpse
            if d["ms"] - a["ms"] > CORPSE_GAP_MS:
                continue
            if alive_t is not None and alive_t > d["t"] + CORPSE_OVERLAP_S:
                continue        # alive again later (in this record or another one): an older death
            if best is None or d["t"] > best[1]["t"]:
                best = (a, d, p)
    if best is None:
        return {"why": why}
    a, d, p = best
    src = d if d["life"] == "body" else a
    return {"x": src["x"], "y": src["y"], "map": src["map"], "src": "rec", "file": os.path.basename(p), "t": d["t"]}


def ghost_route_maps(nav_dir, corpse_map):
    """(menu int4) The ghost maps that data/nav/ghost_routes.tsv has a route for (to corpse_map, route file present):
    navdrive.py load_ghost_route reads the same rows. [] when none. Never raises."""
    out = []
    p = os.path.join(nav_dir, "ghost_routes.tsv")
    try:
        for r in read_tsv(p):
            try:
                if int(r.get("corpse_map")) != int(corpse_map):
                    continue
                gm = int(r.get("ghost_map"))
            except (TypeError, ValueError):
                continue
            if os.path.isfile(os.path.join(nav_dir, (r.get("route_file") or "").strip())):
                out.append(gm)
    except Exception:
        return []
    return out


def note_stop_pos(txt):
    """(menu int4) The position a stop note names: its 'position (x, y, heading)' line (navdrive.py writes it), else
    the first 'at x,y' / 'start x,y' of its words; None."""
    m = RX_NOTE_POS.search(txt or "") or RX_NOTE_AT.search(txt or "")
    if not m:
        return None
    return float(m.group(1)), float(m.group(2))


class Npc(object):
    __slots__ = ("map_id", "npc_id", "row", "name", "title", "roles", "cats",
                 "district", "subplace", "note", "x", "y", "starts", "ends",
                 "event", "patrol", "n_pos", "name_en", "title_en", "search",
                 "src", "friendly")

    def __init__(self, row):
        self.row = row
        self.map_id = int(fnum(row.get("map_id"), 0) or 0)
        self.npc_id = row.get("npc_id", "").strip()
        self.name_en = row.get("name_en", "").strip()
        self.name = row.get("name_zh", "").strip() or self.name_en or self.npc_id
        self.title_en = row.get("title_en", "").strip()
        self.title = row.get("title_zh", "").strip()
        if not self.title and row.get("title_src") != "game":
            self.title = self.title_en
        self.roles = split_list(row.get("roles", ""), ",;")
        self.cats = split_list(row.get("cats", ""), ",;")
        self.district = row.get("district", "").strip()
        self.subplace = row.get("subplace", "").strip()
        self.note = row.get("district_note", "").strip()
        self.x = fnum(row.get("x"))
        self.y = fnum(row.get("y"))
        self.starts = split_list(row.get("quest_starts", ""), ";,")
        self.ends = split_list(row.get("quest_ends", ""), ";,")
        self.event = row.get("event", "").strip()
        self.patrol = row.get("patrol", "").strip() not in ("", "0")
        self.n_pos = int(fnum(row.get("n_pos"), 0) or 0)
        self.src = row.get("src", "").strip()
        self.friendly = row.get("friendly", "").strip()
        # the search matches the name and the title, in Chinese and English
        self.search = "\n".join(norm_name(s) for s in (self.name, self.name_en,
                                                         self.title, self.title_en))

    @property
    def quest_count(self):
        return len(set(self.starts).union(self.ends))


class TravelEntry(object):
    """(travel, 2026-12-02) One route of the group TRAVEL_GROUP_KEY (a row of data/npcmenu/travel_<map>.tsv). Not an
    NPC: it carries the fields the menu's start path reads of an NPC (map_id, npc_id, name, ...) with values no NPC has,
    so that the gate of every start runs on it unchanged. map_id: the city page it is listed on (the gate's files: the
    stop note, nogo.tsv, STOP of that map); need_map: the map the character must be on at its start (Elwynn Forest for
    the way back from Goldshire); end_map: where it ends when it arrives; script: relative to wowhelper/."""
    travel = True

    def __init__(self, map_id, row, name="", line=""):
        self.row = row
        self.map_id = int(map_id)
        self.key = (row.get("key", "") or "").strip()
        self.need_map = int(fnum(row.get("need_map"), map_id))
        self.end_map = int(fnum(row.get("end_map"), map_id))
        self.script = (row.get("script", "") or "").strip()
        self.npc_id = TRAVEL_ID_PREFIX + self.key
        self.name = name or self.key
        self.line = line
        self.title = ""
        self.name_en = ""
        self.title_en = ""
        self.district = TRAVEL_GROUP_KEY
        self.subplace = ""
        self.note = ""
        self.x = None
        self.y = None
        self.roles = []
        self.cats = []
        self.starts = []
        self.ends = []
        self.event = ""
        self.patrol = False
        self.n_pos = 0
        self.src = ""
        self.friendly = "A"
        self.search = ""

    def ironforge_tram(self):
        return (self.map_id, self.key, self.need_map, self.end_map, self.script) == (
            1455, "tramstormwind", 1455, 1453, "ironforge_tram.py")

    def darkshore_boat(self):
        return (self.map_id, self.key, self.need_map, self.end_map, self.script) == (
            1453, "darkshore", 1453, 1439, "darkshore_trip.py")


def read_travel(path, map_id, ui=None):
    """(travel) The routes of one travel_<map>.tsv in file order ([] when the file is missing). A row is used only with
    a key of RX_TRAVEL_KEY (lower-case letters and digits: it names the route's log file), integer need_map / end_map, a
    script and a key not used before; others are left out. The shown name and line come from ui_text.tsv
    (travel_item_<key>, travel_line_<key>; the key when the name is missing). A file that cannot be read gives []."""
    if not os.path.exists(path):
        return []
    try:
        rows = read_tsv(path)
    except (IOError, OSError, UnicodeDecodeError):
        return []
    out, seen = [], set()
    for r in rows:
        key = (r.get("key", "") or "").strip()
        nm, em = (r.get("need_map", "") or "").strip(), (r.get("end_map", "") or "").strip()
        if not RX_TRAVEL_KEY.match(key) or key in seen or not nm.isdigit() or not em.isdigit() \
                or not (r.get("script", "") or "").strip():
            continue
        seen.add(key)
        name = ui("travel_item_" + key) if ui is not None and ui.has("travel_item_" + key) else key
        line = ui("travel_line_" + key) if ui is not None and ui.has("travel_line_" + key) else ""
        out.append(TravelEntry(map_id, r, name, line))
    return out


def _load_generated_tables(folder):
    return (read_tsv(str(folder / "npcs.tsv")),
            read_tsv(str(folder / "maps.tsv")) if (folder / "maps.tsv").exists() else [],
            read_tsv(str(folder / "quests.tsv")) if (folder / "quests.tsv").exists() else [])


class MenuData(object):
    def __init__(self, data_dir, nav_dir, ui):
        self.data_dir = data_dir
        self.nav_dir = nav_dir
        self.ui = ui
        self.config = dict(DEFAULT_CONFIG)
        p = os.path.join(data_dir, "menu_config.json")
        # (menu int6, M07) a menu_config.json that cannot be read as JSON (a missing comma): the defaults, and the line
        # and the parser's words kept for one plain line when the menu opens (config_error); never a traceback
        self.config_error = None
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8-sig") as f:
                    got = json.load(f)
                if not isinstance(got, dict):
                    raise ValueError("not an object {...}")
                self.config.update(got)
            except ValueError as e:
                self.config = dict(DEFAULT_CONFIG)
                self.config_error = (getattr(e, "lineno", "?"), getattr(e, "msg", None) or str(e))
            except (OSError, UnicodeDecodeError) as e:
                self.config = dict(DEFAULT_CONFIG)
                self.config_error = ("?", str(e))
        # (menu int6, M13) the walking NPCs that count as reached when selected (read by seek.sh; the menu says it)
        self.select_reach = set()
        try:
            sp = os.path.join(data_dir, SELECT_REACH_FILE)
            if os.path.exists(sp):
                with open(sp, "r", encoding="utf-8-sig") as f:
                    # the file starts with a comment line above its header: the first cell of every other line
                    self.select_reach = set(ln.split("\t", 1)[0].strip() for ln in f.read().split("\n")
                                            if ln.strip() and not ln.startswith("#")
                                            and ln.split("\t", 1)[0].strip().isdigit())
        except (OSError, IOError, UnicodeDecodeError):
            self.select_reach = set()
        self.enabled = [int(m) for m in self.config.get("enabled_maps", [1453])]
        self.side = str(self.config.get("side", "A"))
        self.maps = {}
        npc_rows, map_rows, quest_rows = npcmenu_store.read_set(data_dir, _load_generated_tables)
        for r in map_rows:
            try:
                self.maps[int(r.get("map_id", "0"))] = r
            except ValueError:
                pass
        self.quests = {}
        for r in quest_rows:
            self.quests[r.get("quest_id", "").strip()] = r
        self.categories = []
        cp = os.path.join(data_dir, "categories.tsv")
        if os.path.exists(cp):
            self.categories = read_tsv(cp)
        self.npcs = {}  # map -> list
        # (menu ui6, 2026-11-27) browse-only cities (menu_config.json browse_maps, default [1455] = Ironforge): their
        # NPCs are listed, searched and shown, never started. They live in browse_npcs, apart from npcs, so that the
        # report, the counts and every round (which read npcs of the enabled maps) stay exactly as they were.
        try:
            self.browse = [int(m) for m in self.config.get("browse_maps", BROWSE_MAPS_DEFAULT)
                           if int(m) not in self.enabled]
        except (TypeError, ValueError):
            self.browse = []
        self.ironforge_catalog = os.path.join(data_dir, "launch_1455.tsv")
        try:
            self.ironforge_routes = ironforge_preview.read_catalog(self.ironforge_catalog)
        except (OSError, ValueError, TypeError, csv.Error):
            self.ironforge_routes = {}
        self.ironforge_walk_ids = set()
        if self.ironforge_routes:
            try:
                from ironforge_paths import available_npcs
                self.ironforge_walk_ids = available_npcs(self.ironforge_catalog)
            except (ImportError, OSError, ValueError, TypeError, csv.Error):
                pass
        self.browse_npcs = {}
        for r in npc_rows:
            n = Npc(r)
            if n.map_id not in self.enabled:
                if n.map_id in self.browse:
                    fr = r.get("friendly", "").strip()
                    if not (fr and self.side not in fr):
                        self.browse_npcs.setdefault(n.map_id, []).append(n)
                continue
            fr = r.get("friendly", "").strip()
            if fr and self.side not in fr:
                continue
            self.npcs.setdefault(n.map_id, []).append(n)
        self.districts = {}
        self.subplaces = {}
        self.district_rows = {}     # (menu ui6) map -> every row of districts_<map>.tsv (the position mapping)
        for m in self.enabled + self.browse:
            self._load_districts(m)
        # (menu ui6) the owner's order files: district_order_<map>.txt, npc_classes.tsv
        self.district_order = {}
        for m in self.enabled + self.browse:
            self.district_order[m] = read_name_lines(os.path.join(data_dir, DISTRICT_ORDER_FILE % m))
        self.npc_classes = read_npc_classes(os.path.join(data_dir, NPC_CLASSES_FILE))
        self.travel = {}
        travel_maps = self.enabled + [m for m in self.browse if m == 1455 and m not in self.enabled]
        for m in travel_maps:
            got = read_travel(os.path.join(data_dir, TRAVEL_FILE % m), m, ui)
            if m == 1455:
                got = [route for route in got if route.ironforge_tram()]
            if got:
                self.travel[m] = got
        # (menu b3, 2026-11-26) hand routes: npc id -> row of hand_routes.tsv
        self.hand_routes = {}
        hp = os.path.join(data_dir, "hand_routes.tsv")
        if os.path.exists(hp):
            for r in read_tsv(hp):
                nid = r.get("npc_id", "").strip()
                if nid and r.get("script", "").strip():
                    self.hand_routes[nid] = dict((k, (v or "").strip()) for k, v in r.items())
        self.hand_reached = set()
        self.ironforge_walk_rows = {}
        # (menu b5) npc id -> t_end of the last reached hand_route row (a replay from the menu)
        self.hand_verified_at = {}
        self.prog_reached = set()
        # (menu b6) npc id -> t_end of the last reached mesh_route row (action M / --mesh-round)
        self.mesh_verified_at = {}
        # (menu b7) npc id -> t_end of the last reached 'seek' row (action S / --seek-round; also in mesh_verified_at)
        self.seek_verified_at = {}
        self.mesh_route_at = {}     # (menu b7) the mesh_route rows alone (the detail line of action M)
        # (menu b7) npc id -> {state, date, note} of npc_notes.tsv
        self.notes = {}
        self.notes_bad = False      # (menu int8, F17) npc_notes.tsv could not be read
        self.targets_bad = set()    # (menu int8, F18) maps whose targets.tsv could not be read
        # (menu b10) the quest-only table (chase, 2026-11-26): npc id -> (class, detail), and its state
        self.qo, self.qo_state = load_questonly(data_dir)
        self.targets = {}
        self.reload_targets()

    # --- (menu b6) the 3D map
    def mesh_dir(self):
        """The mesh3d folder: menu_config.json mesh3d_dir, else MESH3D_DIR_DEFAULT."""
        d = str(self.config.get("mesh3d_dir") or "").strip()
        return os.path.normpath(d or MESH3D_DIR_DEFAULT)

    def mesh_files(self):
        """(python, planner, grid) of the 3D map; python from mesh3d_python when set; the grid is
        walkgrid_dd.npz when it is there (meshnav.py's own default), else walkgrid.npz."""
        d = self.mesh_dir()
        py = str(self.config.get("mesh3d_python") or "").strip() or os.path.join(d, *MESH_PYTHON)
        grid = os.path.join(d, *MESH_GRID_DD)
        if not os.path.isfile(grid):
            grid = os.path.join(d, *MESH_GRID)
        return os.path.normpath(py), os.path.join(d, *MESH_PLANNER), grid

    def mesh_missing(self):
        """The 3D map files that are not there (empty: action M may be offered)."""
        return [p for p in self.mesh_files() if not os.path.isfile(p)]

    # --- (menu b7) action S and the note file
    def seek_files(self):
        """(python, seekplan.py, grid) of action S: the python and grid of the 3D map, the planner
        <mesh3d>/code/seekplan.py."""
        py, planner, grid = self.mesh_files()
        return py, os.path.join(self.mesh_dir(), *SEEK_PLANNER), grid

    def seek_missing(self):
        """The files of action S that are not there (empty: S may be offered to walkers)."""
        return [p for p in self.seek_files() if not os.path.isfile(p)]

    def patrol_ids(self):
        """npc ids with way points in wowhelper/data/cmangos_classicdb/patrol_points.tsv (read each call;
        an unreadable file gives an empty set)."""
        p = os.path.join(os.path.dirname(self.data_dir), *PATROL_FILE)
        try:
            return set(r.get("npc_id", "").strip() for r in read_tsv(p)
                       if r.get("npc_id", "").strip().isdigit()) if os.path.exists(p) else set()
        except (IOError, OSError, UnicodeDecodeError):
            return set()

    def _load_notes(self):
        """npc_notes.tsv -> notes {npc id: {state, date, note}}; the last row of an id wins; rows without an id
        or a state are skipped. Never part of the reach rules."""
        p = os.path.join(self.data_dir, NOTES_FILE)
        notes = {}
        if os.path.exists(p):
            try:
                # (int8 fix round 1, review note 1) a file with no header (0 bytes, or a first line without the npc_id
                # and state columns: a cut save) counts as unreadable too; a header without rows stays 'no notes' (the
                # owner may empty the list on purpose)
                with open(p, "rb") as fh:
                    first = [c.strip() for c in fh.readline().decode("utf-8-sig").rstrip("\r\n").split("\t")]
                if "npc_id" not in first or "state" not in first:
                    raise ValueError("npc_notes.tsv has no header")
                for r in read_tsv(p):
                    nid = r.get("npc_id", "").strip()
                    st = r.get("state", "").strip()
                    if nid and st:
                        notes[nid] = {"state": st, "date": r.get("date", "").strip(),
                                      "note": r.get("note", "").strip()}
            except (IOError, OSError, UnicodeDecodeError, ValueError):
                # (menu int8, F17) unreadable: nothing may start while the notes are unknown (not_runnable says so for
                # every NPC), and the first page says it; a later good read clears it
                self.notes_bad = True
                return
        self.notes = notes
        self.notes_bad = False

    def own(self, n):
        """(menu ui6b) False for an NPC of a browse-only city (Ironforge). The files read by npc id (npc_notes.tsv,
        hand_routes.tsv, the quest-only table, menu_config.json warn_npcs / hold_npcs, the runs file's results,
        round_hold_1453.tsv) are Stormwind's: some ids are in both cities (15351, 14991, ...), so none of them may
        describe a browse-only city's NPC. A plain id (not an Npc) counts as the enabled maps' one."""
        m = getattr(n, "map_id", None)
        return m is None or not self.is_browse(m)

    def own_row(self, r):
        """(menu ui6b) True for a menu_runs.tsv row of an enabled map (or one without a map_id): the id sets read
        from the runs file (hand_reached, hand_verified_at, prog_reached, mesh / seek verified) are keyed by npc id
        alone, so a row of another map must not colour a row of this one (and the other way round)."""
        m = (r.get("map_id", "") or "").strip()
        if not m:
            return True
        try:
            return int(m) in self.enabled
        except ValueError:
            return False

    def note(self, n):
        """(menu b7) The npc_notes.tsv row of this NPC ({state, date, note}) or None."""
        return self.notes.get(n.npc_id) if self.own(n) else None

    def note_state(self, n):
        r = self.note(n)
        return r["state"] if r else ""

    def qo_nothing(self, nid):
        """(menu b10) True when the quest-only table says this NPC has nothing for the character now (it stays in
        the list and in rounds; it counts as reached only with a selection proof, qo_proof)."""
        if not self.own(nid):
            return False            # (menu ui6b) a browse-only city's NPC: the table is Stormwind's
        nid = getattr(nid, "npc_id", nid)
        return self.qo.get(str(nid), ("", ""))[0] == QO_NOTHING

    def not_runnable(self, n):
        """(menu b8) The npc_notes.tsv row when its state is in NOTRUN_STATES (absent, timed), else None. (menu int8, F17)
        While npc_notes.tsv cannot be read: a row of state NOTE_UNREADABLE for every NPC of the enabled maps (an absent
        or timed NPC must not become startable because its note was not read)."""
        if getattr(self, "notes_bad", False) and self.own(n):
            return {"state": NOTE_UNREADABLE, "date": "", "note": ""}
        r = self.note(n)
        return r if r and r["state"] in NOTRUN_STATES else None

    def mesh_verified(self, n):
        """(menu b6) True when a 3D map route from the menu reached this NPC."""
        return self.own(n) and n.npc_id in self.mesh_verified_at

    def program_reached(self, n):
        """(menu b6) The program's own reach as --report counts it: a reached
        visit row in menu_runs.tsv, and with a hand route also class reached
        in targets.tsv (MenuData.route_first)."""
        if not self.own(n) or n.npc_id not in self.prog_reached:
            return False
        return not (self.hand_route(n) and self.reach(n)[0] != "reached")

    def _load_mesh_reached(self):
        """(menu b6) mesh_verified_at from the reached mesh_route rows of menu_runs.tsv; (menu b7) the reached
        seek rows count with them and also go to seek_verified_at."""
        p = os.path.join(self.data_dir, "menu_runs.tsv")
        ver = {}
        sver = {}
        mver = {}
        if os.path.exists(p):
            try:
                for r in read_tsv(p):
                    if not self.own_row(r):
                        continue
                    a = r.get("action", "")
                    if a in MESH_ACTIONS and r.get("verdict", "") == HAND_VERDICT_REACHED:
                        nid = r.get("npc_id", "").strip()
                        t = r.get("t_end", "") or r.get("t_start", "")
                        if t >= ver.get(nid, ""):
                            ver[nid] = t
                        if a == SEEK_ACTION and t >= sver.get(nid, ""):
                            sver[nid] = t
                        if a == MESH_ROUTE_ACTION and t >= mver.get(nid, ""):
                            mver[nid] = t
            except (IOError, OSError, UnicodeDecodeError):
                return
        self.mesh_verified_at = ver
        self.seek_verified_at = sver
        self.mesh_route_at = mver

    def hand_route(self, n):
        return self.hand_routes.get(n.npc_id) if self.own(n) else None

    def hand_verified(self, n):
        """(menu b5) True when a replay of its hand route from the menu reached this NPC."""
        return self.own(n) and n.npc_id in self.hand_verified_at

    def route_first(self, n):
        """(menu b5) True when the detail page starts on the hand route: a row in
        hand_routes.tsv, and the walking program has not reached this NPC
        itself. (menu b5 review) "reached itself" = targets.tsv class reached
        AND a reached visit row in menu_runs.tsv; the same rule picks the
        NPCs of --hand-round and the hand groups of --report."""
        return bool(self.hand_route(n)) and not (self.reach(n)[0] == "reached"
                                                 and n.npc_id in self.prog_reached)

    def hand_route_ids(self, script):
        """The npc ids that share this hand script, in file order."""
        return [k for k, r in self.hand_routes.items() if r.get("script") == script]

    def _load_hand_reached(self):
        """npc ids with a reached 'hand' or 'hand_route' row in menu_runs.tsv
        (live runs only); (menu b5) the hand_route ones also go to
        hand_verified_at with the time of the last one."""
        p = os.path.join(self.data_dir, "menu_runs.tsv")
        got = set()
        ver = {}
        prog = set()
        ironforge = {}
        if os.path.exists(p):
            try:
                for r in read_tsv(p):
                    nid = r.get("npc_id", "")
                    if r.get("map_id") == str(ironforge_preview.MAP_ID) and r.get("action") == "ironforge_walk":
                        ironforge.setdefault(nid, []).append(r)
                    if not self.own_row(r):
                        continue
                    a = r.get("action", "")
                    if a == "visit" and r.get("verdict", "") in REACHED_VERDICTS:
                        # (menu b5 review) the program's own visits that reached him (route_first)
                        prog.add(r.get("npc_id", "").strip())
                    if a in HAND_ACTIONS and r.get("verdict", "") == HAND_VERDICT_REACHED:
                        nid = r.get("npc_id", "").strip()
                        got.add(nid)
                        if a == HAND_ROUTE_ACTION:
                            t = r.get("t_end", "") or r.get("t_start", "")
                            if t >= ver.get(nid, ""):
                                ver[nid] = t
            except (IOError, OSError, UnicodeDecodeError):
                return
        self.hand_reached = got
        self.hand_verified_at = ver
        self.prog_reached = prog
        self.ironforge_walk_rows = ironforge

    def hand_only(self, n):
        """True when a hand route reached this NPC and the program has not
        (class reached comes from targets.tsv, the program's own record)."""
        return self.own(n) and n.npc_id in self.hand_reached and self.reach(n)[0] != "reached"

    def list_district(self, n):
        """The district a list puts this NPC in: its own, or with
        canal_own_district false a canal NPC's near:<key> neighbour."""
        if self.config.get("canal_own_district", True) is not False or n.district != "canal":
            return n.district
        known = set(r.get("key", "").strip() for r in self.districts.get(n.map_id, []))
        for tok in (n.note or "").split(";"):
            tok = tok.strip()
            if tok.startswith("near:") and "=" in tok:
                key = tok[5:].split("=", 1)[0].strip()
                if key in known and key != "canal":
                    return key
        return n.district

    def _load_districts(self, m):
        dl, sp = [], {}
        p = os.path.join(self.data_dir, "districts_%d.tsv" % m)
        if os.path.exists(p):
            rows = read_tsv(p)
            self.district_rows[m] = rows
            for r in rows:
                kind = r.get("kind", "").strip()
                if kind in ("district", "group"):
                    dl.append(r)
                elif kind == "subplace":
                    sp[r.get("key", "").strip()] = r
        dl.sort(key=lambda r: (fnum(r.get("order"), 999), r.get("key", "")))
        self.districts[m] = dl
        self.subplaces[m] = sp
        op = os.path.join(self.data_dir, "district_overrides_%d.tsv" % m)
        ov = {}
        if os.path.exists(op):
            for r in read_tsv(op):
                if r.get("npc_id", "").strip() and r.get("district", "").strip():
                    ov[r["npc_id"].strip()] = r
        for n in self.city_npcs(m):
            n.district = n.row.get("district", "").strip()
            n.note = n.row.get("district_note", "").strip()
            override = ov.get(n.npc_id)
            if override and (not override.get("if_src") or override["if_src"] == n.src):
                n.district = override["district"].strip()
                if override.get("location_note"):
                    if n.note == "unverified":
                        # The source warning still applies to the raw coordinates.
                        n.note = ""
                    n.note = ";".join(filter(None, [n.note, override["location_note"]]))
            if m == 1455 and dl and n.district in ("", "multidistrict"):
                n.district, distribution = self.ironforge_spawn_district(n)
                if distribution:
                    n.note = ";".join(filter(None, [n.note, distribution]))

    def ironforge_spawn_district(self, n):
        """Use all listed spawns for new NPCs. A single incomplete or unmapped point leaves the district open."""
        positions = n.row.get("positions", "").strip()
        if not positions and n.x is None and n.y is None:
            return "nopos", ""
        pairs = [item.split(",") for item in positions.split(";")] if positions else [(n.x, n.y)]
        counts = {}
        for pair in pairs:
            if len(pair) != 2:
                return "", ""
            x, y = (fnum(v) for v in pair)
            if x is None or y is None or not (0 <= x <= 100 and 0 <= y <= 100):
                return "", ""
            key = self.district_at(1455, x, y)
            if not key:
                return "", ""
            counts[key] = counts.get(key, 0) + 1
        if len(counts) == 1:
            return next(iter(counts)), ""
        return "multidistrict", "multi:" + ",".join("%s=%d" % item for item in sorted(counts.items()))

    # --- (menu ui6) browse-only cities, the character's district, the order files
    def city_npcs(self, m):
        """The NPCs of a city the menu shows: an enabled map's (npcs) or a browse-only map's (browse_npcs)."""
        return self.npcs.get(m) or self.browse_npcs.get(m) or []

    def is_browse(self, m):
        """True for a browse-only city (lists only; nothing can be started there)."""
        return m in self.browse and m not in self.enabled

    def travel_entries(self, m):
        """(travel) The routes of city m's group TRAVEL_GROUP_KEY in file order ([] none)."""
        return list(getattr(self, "travel", {}).get(m) or [])

    def travel_from(self, m):
        """(travel) [(city map, route)] of every route that starts on map m (its need_map) when m is no city of the menu
        (Elwynn Forest: the way back from Goldshire); [] for a city of the menu or no such route."""
        try:
            m = int(m)
        except (TypeError, ValueError):
            return []
        if m in self.enabled or m in self.browse:
            return []
        return [(c, e) for c in self.enabled for e in self.travel_entries(c) if e.need_map == m]

    def district_at(self, m, x, y):
        """The district key of a map position, from the shapes of districts_<map>.tsv in their 'order': the first
        district row (shape polygon or box) that holds the point; kind unknown_area (a part of the city no
        district can be named for) gives ''; inside the city outline (kind outline, shape polygon) but in no
        district: the district row with shape outline (Stormwind: the canal); otherwise '' (not known). The same
        rule as npcmenu_build.py's Districts.district_of for one point."""
        rows = sorted(self.district_rows.get(m, []), key=lambda r: fnum(r.get("order"), 999))
        for r in rows:
            kind = r.get("kind", "").strip()
            if kind not in ("district", "unknown_area"):
                continue
            if in_shape(r.get("shape", ""), r.get("points", ""), x, y):
                return r.get("key", "").strip() if kind == "district" else ""
        for r in rows:
            if (r.get("kind", "").strip() == "outline" and r.get("shape", "").strip() == "polygon"
                    and in_shape("polygon", r.get("points", ""), x, y)):
                for d in rows:
                    if d.get("kind", "").strip() == "district" and d.get("shape", "").strip() == "outline":
                        return d.get("key", "").strip()
        return ""

    def ordered_groups(self, m, groups):
        """(label, key, members) groups in the order of district_order_<map>.txt: a line names a district by its
        shown label, its label_zh or its key; named ones first in the file's order, the others after them in
        their old order. No file (or an empty one): the old order."""
        names = self.district_order.get(m) or []
        if not names:
            return list(groups)

        def rank(g):
            label, key = g[0], g[1]
            lab_zh = ""
            for r in self.districts.get(m, []):
                if r.get("key", "").strip() == key:
                    lab_zh = r.get("label_zh", "").strip()
            for i, nm in enumerate(names):
                if nm and nm in (label, key, lab_zh):
                    return i
            return len(names)
        return [g for i, g in sorted(enumerate(groups), key=lambda ig: (rank(ig[1]), ig[0]))]

    def list_classes(self, map_id):
        """Keep the configured service order and put Stormwind quests before shops and trainers."""
        if map_id != 1453:
            return self.npc_classes
        first = [c["key"] for c in self.npc_classes if c["key"] in SERVICE_CATEGORIES]
        rank = {key: i for i, key in enumerate((*first, *STORMWIND_GROUPS))}
        return sorted(self.npc_classes, key=lambda c: rank.get(c["key"], len(rank)))

    def npc_class(self, n, classes=None):
        """Return the first matching index and label in the base rules or the supplied display order."""
        stormwind_list = n.map_id == 1453 and classes is not None
        if classes is None:
            classes = self.npc_classes
        for i, c in enumerate(classes):
            if stormwind_list and c["key"] == "quest":
                # A questgiver flag alone also occurs on merchants with no recorded quests.
                if n.starts or n.ends:
                    return i, c["label"]
                continue
            if npc_class_fits(c["rule"], n):
                return i, c["label"]
        return len(classes), ""

    def reload_targets(self):
        for m in self.enabled:
            p = os.path.join(self.nav_dir, str(m), "targets.tsv")
            if os.path.exists(p):
                try:
                    self.targets[m] = {r.get("npc_id", "").strip(): r for r in read_tsv(p)}
                    self.targets_bad.discard(m)
                except (IOError, OSError, UnicodeDecodeError, ValueError):
                    self.targets[m] = self.targets.get(m)
                    self.targets_bad.add(m)     # (menu int8, F18) said in words, not as 'no data'
            else:
                self.targets[m] = None
                self.targets_bad.discard(m)
        self._load_hand_reached()
        self._load_mesh_reached()
        self._load_notes()

    # --- labels
    def map_name(self, m):
        r = self.maps.get(m)
        if r and r.get("name_zh", "").strip():
            return r["name_zh"].strip()
        if r and r.get("name_en", "").strip():
            return r["name_en"].strip()
        return self.ui("map_unnamed", map=m)

    def district_label(self, m, key):
        # (menu b3, 2026-11-26) menu_config.json district_labels wins over label_zh
        ov = self.config.get("district_labels") or {}
        if isinstance(ov, dict) and isinstance(ov.get(str(m)), dict):
            lab = str(ov[str(m)].get(key) or "").strip()
            if lab:
                return lab
        for r in self.districts.get(m, []):
            if r.get("key", "").strip() == key:
                return r.get("label_zh", "").strip() or key
        if not key:
            return self.ui("district_none")
        if key == TRAVEL_GROUP_KEY and self.ui is not None and self.ui.has("travel_group"):
            return self.ui("travel_group")      # (travel) the routes' group: the top line of their screens
        return key

    def subplace_label(self, m, key):
        r = self.subplaces.get(m, {}).get(key)
        if r:
            return r.get("label_zh", "").strip() or key
        return key

    def note_text(self, note, m=1453, near_only=False):
        """district_note tokens, ';' separated: 'near:<key>=<dir>' (neighbour
        hint for canal entries), 'border:<key>=<yd>', 'multi:<key>=<n>,...',
        or the bare words 'multi' / 'border'; anything else is shown as is.
        npcmenu_build.py writes the neighbour hint of a canal entry as
        ready-made text (e.g. a district label plus a side word) followed by
        the bare words; such a free-text token counts as a neighbour hint, so
        it is shown in lists too (near_only)."""
        out = []
        for tok in split_list(note, ";"):
            kind, _, rest = tok.partition(":")
            if kind == "near" and rest:
                key, _, dr = rest.partition("=")
                dtxt = self.ui("dir_" + dr) if self.ui.has("dir_" + dr) else dr
                out.append(self.ui("note_near", district=self.district_label(m, key), dir=dtxt))
                continue
            if tok in ("override", "unverified"):
                # bare words: district set by hand / position never checked
                if not near_only:
                    out.append(self.ui("note_" + tok))
                continue
            if kind not in ("multi", "border"):
                out.append(tok)
                continue
            if near_only:
                continue
            if kind == "multi":
                parts = []
                for p in split_list(rest, ","):
                    key, _, cnt = p.partition("=")
                    parts.append(self.ui("note_multi_part", district=self.district_label(m, key), n=cnt))
                out.append(self.ui("note_multi") + ((self.ui("note_colon")
                                                     + self.ui("list_sep").join(parts)) if parts else ""))
            elif kind == "border":
                if rest:
                    key, _, yd = rest.partition("=")
                    out.append(self.ui("note_border_to", district=self.district_label(m, key), yd=yd))
                else:
                    out.append(self.ui("note_border"))
        return self.ui("list_sep").join(out)

    def district_full(self, n):
        lab = self.district_label(n.map_id, n.district)
        extra = []
        if n.subplace:
            extra.append(self.subplace_label(n.map_id, n.subplace))
        nt = self.note_text(n.note, n.map_id)
        if nt:
            extra.append(nt)
        if extra:
            return self.ui("district_with_note", district=lab, note=", ".join(extra))
        return lab

    def quest_name(self, qid):
        r = self.quests.get(qid)
        if not r:
            return qid
        zh, en = r.get("name_zh", "").strip(), r.get("name_en", "").strip()
        if not zh and en and self.ui is not None and self.ui.has("quest_no_zh"):
            return self.ui("quest_no_zh", en=en)      # (menu int6, M26) an English name says so
        return zh or en or qid

    # --- reachability
    def reach(self, n):
        """Return (class, targets row or None)."""
        tg = self.targets.get(n.map_id)
        if tg is None:
            if n.map_id in getattr(self, "targets_bad", ()):
                return "unreadable", None   # (menu int8, F18) the file is there but cannot be read
            return "nodata", None
        row = tg.get(n.npc_id)
        if row is None:
            return "notlisted", None
        return state_class(row.get("state", "")), row

    def held(self, n):
        """ui_text key of the hold reason when menu_config.json holds this
        NPC back (refused until the account owner rules), else ''."""
        hold = self.config.get("hold_npcs") or {}
        if not isinstance(hold, dict) or not self.own(n):
            return ""
        return str(hold.get(n.npc_id) or "")

    def stand(self, n):
        cls, row = self.reach(n)
        if not row:
            return None
        s = row.get("stand", "").strip()
        parts = s.split(",")
        if len(parts) == 2 and fnum(parts[0]) is not None and fnum(parts[1]) is not None:
            return parts[0].strip(), parts[1].strip()
        return None

    # --- categories
    def cat_children(self, parent, map_id=None):
        rows = [r for r in self.categories if r.get("parent", "").strip() == parent]
        rows.sort(key=lambda r: (fnum(r.get("order"), 999), r.get("key", "")))
        if map_id in (1453, 1455) and not parent and self.npc_classes:
            # The owner's NPC class order supplies the order of the four common services.
            first = [SERVICE_CATEGORIES[c["key"]] for c in self.npc_classes if c["key"] in SERVICE_CATEGORIES]
            first.append("quest")
            if map_id == 1453:
                first.extend(("vendor", "repair", "trainer"))
            rank = {category: index for index, category in enumerate(first)}
            rows.sort(key=lambda r: rank.get(r.get("key"), len(rank)))
        return rows

    @staticmethod
    def _rule(r):
        rule = r.get("rule", "").strip()
        role, kws = "", []
        if ":" in rule:
            role, rest = rule.split(":", 1)
            kws = [k.strip() for k in rest.split("|") if k.strip()]
        elif r.get("parent", "").strip():
            kws = [k.strip() for k in rule.split("|") if k.strip()]
        else:
            role = rule
        return role.strip(), kws

    def in_cat(self, n, r):
        key = r.get("key", "").strip()
        if key and key in n.cats:
            return True
        if n.cats:
            # the builder already classified this NPC; trust its list
            return False
        role, kws = self._rule(r)
        parent = r.get("parent", "").strip()
        if not parent:
            if role == "*":
                return True
            return any(x.strip() in n.roles for x in role.split("|") if x.strip())
        prow = None
        for c in self.categories:
            if c.get("key", "").strip() == parent:
                prow = c
                break
        if prow is not None and not self.in_cat(n, prow):
            return False
        if role and role not in n.roles:
            return False
        if kws == ["*"]:
            return True
        te = n.title_en.casefold()
        return any(k.casefold() in te for k in kws) if kws else False


# ----------------------------------------------------------------- launcher

class Launcher(object):
    """Starts navgo_wait.sh (live only). Replaceable in tests."""

    def start(self, cmd, stdout_path, cwd, env):
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        fo = open(stdout_path, "w", encoding="utf-8", errors="replace")
        try:
            p = subprocess.Popen(cmd, stdout=fo, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL, cwd=cwd, env=env,
                                 creationflags=flags)
        finally:
            fo.close()
        # The shell is already running. An optional preparation failure must never
        # make the caller release its live lock or start the launcher twice.
        if env.get("NAVGO_MENU_CANCEL_FILE"):
            try:
                import navstage
                p._map_prepare = navstage.start(p, cmd, cwd, env)
            except Exception:
                pass
        return p


_RAWCL_API = []


def _rawcl_api():
    """(startchecks) Private kernel32 / ntdll objects with their own argument types (the shared ctypes.windll
    objects that pid_alive uses are not changed), and the UNICODE_STRING structure. Built once."""
    if not _RAWCL_API:
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32")
        nt = ctypes.WinDLL("ntdll")
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k.CloseHandle.restype = wintypes.BOOL
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        nt.NtQueryInformationProcess.restype = ctypes.c_long
        nt.NtQueryInformationProcess.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG,
                                                 ctypes.POINTER(wintypes.ULONG))

        class UStr(ctypes.Structure):
            _fields_ = [("Length", ctypes.c_ushort), ("MaximumLength", ctypes.c_ushort),
                        ("Buffer", ctypes.c_void_p)]
        _RAWCL_API.append((k, nt, UStr))
    return _RAWCL_API[0]


def raw_cmdline(pid):
    """(startchecks, 2026-11-27) A process's command line as one string, read the way Windows keeps it
    (NtQueryInformationProcess, ProcessCommandLineInformation = 60: the command line of the process environment
    block, the text Win32_Process.CommandLine shows), or None when it cannot be read (no such process, no access,
    not Windows). Read-only, never raises."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        k, nt, UStr = _rawcl_api()
        h = k.OpenProcess(0x1000, False, int(pid))      # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            size = 1024
            for _ in range(4):
                buf = ctypes.create_string_buffer(size)
                need = wintypes.ULONG(0)
                st = nt.NtQueryInformationProcess(h, 60, buf, size, ctypes.byref(need))
                if st == 0:
                    us = UStr.from_buffer(buf)
                    if not us.Buffer or not us.Length:
                        return ""
                    return ctypes.wstring_at(us.Buffer, us.Length // 2)
                if (st & 0xFFFFFFFF) in (0xC0000004, 0x80000005, 0xC0000023) and need.value > size:
                    size = int(need.value)
                    continue
                return None
            return None
        finally:
            k.CloseHandle(h)
    except Exception:
        return None


def psutil_proc_lister(for_busy_gate=False):
    """(startchecks, 2026-11-27) The process list of default_proc_lister without PowerShell: the processes and their
    image names from psutil (the main session measured 0.37-0.57 s for 436 processes with psutil; the PowerShell
    listing below takes seconds), each command line as the one string Windows keeps for it (raw_cmdline: the same
    text Win32_Process.CommandLine gives the PowerShell path). Each entry is (image name lowercased and stripped,
    command line stripped), as the PowerShell path builds it, so busy_names sees the same words. When raw_cmdline
    cannot read a process: psutil's argument list, every argument in double quotes (split_cmdline gives back exactly
    those arguments); none either (access denied, the system processes): '' as PowerShell gives it for a null
    CommandLine. A process that ended during the listing is left out (it is gone). Returns None, and the caller uses
    PowerShell, when psutil cannot be imported, when the listing itself fails, when a process's name cannot be read
    (PowerShell always has it), or when only psutil's argument list is there and an argument holds a double quote
    (the quoting would not give back the same words). Read-only, never raises."""
    try:
        import psutil
    except Exception:
        return None
    try:
        res = []
        if for_busy_gate:
            # busy_names only inspects command words for Python and shell launchers.
            # Keep every image name for executor and barwatch checks.
            images = safety_latch._enum_process_pids()
            if images is None:
                return None
            entries = ((None, pid, name) for pid, name in images)
        else:
            entries = ((p, p.pid, None) for p in psutil.process_iter())
        for p, pid, name in entries:
            if for_busy_gate and not (name.startswith("python") or name in ("bash.exe", "sh.exe")):
                res.append((name, ""))
                continue
            try:
                if name is None:
                    name = p.name()
            except psutil.NoSuchProcess:
                continue
            except Exception:
                return None
            cl = raw_cmdline(pid)
            if cl is None:
                try:
                    if p is None:
                        p = psutil.Process(pid)
                    args = p.cmdline()
                except psutil.NoSuchProcess:
                    continue
                except Exception:
                    args = []
                args = [str(a) for a in (args or [])]
                if any('"' in a for a in args):
                    return None
                cl = " ".join('"%s"' % a for a in args)
            res.append(((name or "").strip().lower(), cl.strip()))
        return res
    except Exception:
        return None


def default_proc_lister():
    """Return a list of (image name, command line) of running processes, or
    None when it cannot be read. Read-only.
    (startchecks) psutil first (psutil_proc_lister); PowerShell when that gives None."""
    res = psutil_proc_lister()
    if res is not None:
        return res
    return powershell_proc_lister()


def powershell_proc_lister():
    """The PowerShell listing (default_proc_lister before startchecks, unchanged). Read-only."""
    try:
        ps = ("Get-CimInstance Win32_Process | ForEach-Object { $_.Name + '|' + $_.CommandLine }")
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                             capture_output=True, timeout=30)
        if out.returncode != 0:
            return None
        text = out.stdout.decode("utf-8", "replace")
        res = []
        for ln in text.splitlines():
            if "|" in ln:
                a, b = ln.split("|", 1)
                res.append((a.strip().lower(), b.strip()))
        return res
    except Exception:
        return None


PRIO_PS = (r"Get-CimInstance Win32_Process | "
           r"Where-Object { $_.Name -eq 'python.exe' -and $_.CommandLine -match 'navdrive\.py' } | "
           r"ForEach-Object { try { (Get-Process -Id $_.ProcessId).PriorityClass = 'BelowNormal' } catch {} }")


def default_prio_lowerer():
    """(b9 fix) Start (not wait for) one powershell process that sets every python navdrive.py process to
    BelowNormal priority. Returns the Popen object. Only used after an early start, when the driver's result is
    final and no executor step follows."""
    flags = 0x08000000 if os.name == "nt" else 0    # CREATE_NO_WINDOW
    return subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", PRIO_PS],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=flags)


def pid_alive(pid):
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return code.value == 259  # STILL_ACTIVE
    except Exception:
        return True


# (menu int7b, item 1) the helper left by a forced leave (Menu._bw_after_leave)
BW_AFTER_POLL_S = 2.0       # how often it looks whether the launcher has ended (one OpenProcess call; no process list)
BW_AFTER_MAX_S = 1800       # it gives up after this long (the file then stays until the next menu, as before)


def _bw_identity(paths):
    try:
        st = os.stat(os.path.join(paths.wowhelper, "BARWATCH_STOP"), follow_symlinks=False)
        return bw_file.as_text(bw_file.identity(st))
    except OSError:
        return ""


def start_bw_after(paths, pid, owner="", logpath=""):
    """(menu int7b, item 1) Start 'python -B navmenu.py --bw-after <pid> --data-dir ... --nav-dir ... --logs-dir ...
    --bw-dir <the folder of BARWATCH_STOP>' detached from the console (DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP: it
    has no window and closing the menu's window does not end it), its input and output to the null device. It sends no
    key and starts nothing else."""
    flags = 0x00000008 | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    cmd = [sys.executable, "-B", os.path.abspath(__file__), "--bw-after", str(int(pid)), "--data-dir", paths.data,
           "--nav-dir", paths.nav, "--logs-dir", paths.logs, "--bw-dir", paths.wowhelper]
    env = dict(os.environ, NAVMENU_BW_OWNER=owner, NAVMENU_BW_LOG=logpath)
    return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            cwd=paths.wowhelper, creationflags=flags, close_fds=True, env=env)


def bw_after(paths, pid, alive=None, lister=None, sleep=None, clock=None, max_s=BW_AFTER_MAX_S, now_text=None,
             owner="", logpath=""):
    """(menu int7b, item 1) The helper's work: wait (one look every BW_AFTER_POLL_S, at most max_s) until the launcher
    pid has ended; then remove wowhelper/BARWATCH_STOP only when no menu lock and no round mark exist and the process
    list is readable and shows no walking program (the rule of Menu._orphan_barwatch); else the file stays (the next
    menu's _bg_orphan decides, as before). One log file logs/nav2/menu_bw_after_<mmdd_hhmmss>.txt says what it did.
    Returns 0 removed / absent, 1 kept (a reason), 3 the launcher did not end within max_s. Never sends a key."""
    alive = alive or pid_alive
    lister = lister or psutil_proc_lister
    sleep = sleep or time.sleep
    clock = clock or time.time
    now_text = now_text or (lambda: time.strftime("%Y-%m-%d %H:%M:%S"))
    lines = ["%s bw-after: waiting for the launcher pid %s to end" % (now_text(), pid)]

    def done(rc, msg):
        lines.append("%s bw-after: %s" % (now_text(), msg))
        try:
            fn = os.path.join(paths.logs, "menu_bw_after_%s.txt" % time.strftime("%m%d_%H%M%S"))
            with open(fn, "a", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(lines) + "\n")
        except OSError:
            pass
        return rc
    t0 = clock()
    while alive(pid):
        if clock() - t0 > max_s:
            return done(3, "the launcher still runs after %d s: BARWATCH_STOP left in place" % int(clock() - t0))
        sleep(BW_AFTER_POLL_S)
    why = []
    if os.path.exists(paths.lock_file()):
        why.append("a menu lock exists")
    if os.path.exists(os.path.join(paths.data, ROUND_MARK)):
        why.append("a round mark exists")
    try:
        procs = lister()
    except Exception:       # noqa - unreadable: kept
        procs = None
    if procs is None:
        why.append("the process list cannot be read")
    else:
        exe = ""
        try:
            with open(os.path.join(paths.nav, "config.json"), "r", encoding="utf-8-sig") as f:
                exe = os.path.basename(str(json.load(f).get("exe") or "")).lower()
        except Exception:       # noqa - no executor name: the fixed names only
            exe = ""
        busy = busy_names(procs, exe)
        if busy:
            why.append("a walking program runs (%s)" % ", ".join(busy))
    bw = os.path.join(paths.wowhelper, "BARWATCH_STOP")
    if why:
        return done(1, "the launcher has ended; BARWATCH_STOP left in place: " + "; ".join(why))
    if not owner or _bw_identity(paths) != owner:
        return done(1, "BARWATCH_STOP kept (pre-existing)")
    if logpath and is_stop_pending(None, Menu._read(logpath)):
        return done(1, "BARWATCH_STOP kept (STOP_PENDING)")
    try:
        if os.path.exists(bw):
            bw_file.remove_owned(bw, owner)
            return done(0, "the launcher has ended; BARWATCH_STOP removed (%s)" % bw)
        return done(0, "the launcher has ended; BARWATCH_STOP was not there")
    except OSError as e:
        return done(1, "BARWATCH_STOP could not be removed: %s" % e)


# ----------------------------------------------------------------- the menu

class Menu(object):
    def __init__(self, data, ui, keys, out=None, live=False, paths=None,
                 launcher=None, proc_lister=None, clock=None, sleep=None,
                 clear=False, amb_wide=False, cols=None, color=None):
        self.d = data
        self.T = ui
        self.keys = keys
        self._out = out or (lambda s: (sys.stdout.write(s), sys.stdout.flush()))
        self.live = live
        self.paths = paths
        self.launcher = launcher or Launcher()
        self._bw_preexisting = False
        self._bw_managed = False
        self._bw_owned_id = ""
        if live and paths is not None:
            self._bw_before_start()
        self.proc_lister = proc_lister or default_proc_lister
        self.clock = clock or time.time
        self.sleep = sleep or time.sleep
        self.clear = clear
        self.amb = amb_wide
        self.cols = cols  # console width; None = do not cut list lines
        # (menu b8) grey rows (SGR 90) only when the menu draws with escape sequences: the same switch as the screen
        # clearing (main: clear = a console that took virtual-terminal mode and not --lines); plain mode stays free of
        # escapes
        self.color = bool(clear) if color is None else bool(color)
        try:
            ps = int(float(data.config.get("page_size", 20) or 20))
        except (TypeError, ValueError):
            ps = 20
        self.page_size = max(5, ps)
        self.flash = ""
        # (menu b6) the last 3D map plan per npc id in this menu session; the plan runner (replaceable in tests)
        self.mesh_plans = {}
        self.mesh_runner = run_mesh_plan
        # (menu b7) action S: the last seek plan per npc id, the runner of seekplan.py (replaceable in tests), the
        # walker ids (asked once per menu session)
        self.seek_plans = {}
        self.seek_runner = run_mesh_plan
        self._walkers = None
        # (menu ui6) the one position read when the menu opens (main() sets the reader; tests set a fake one)
        self.pos_reader = None
        self.here = None
        # (navlock) OS named mutex for live sessions; disabled automatically when tests inject a fake proc_lister
        self._live_mutex = None
        self._use_os_mutex = self.live and proc_lister is None

    def out(self, s):
        self._out(s)

    def line(self, s=""):
        self._out(self.wrap_screen(s) + "\n")

    def wrap_screen(self, s):
        """(menu int8, F23) With a known console width (self.cols): every line of s longer than the width minus one is
        wrapped (a continuation line is indented two cells more than the line it continues), so that no page is wider
        than the console. Lines with escape sequences, and everything without a known width, stay as they are. Only when
        self.wrap is set (main() sets it for the owner's console; the tests set it where they check this)."""
        if not getattr(self, "wrap", False) or not self.cols or not s or "\x1b" in s:
            return s
        width = max(20, int(self.cols) - 1)
        out = []
        for ln in s.split("\n"):
            if cell_width(ln, self.amb) <= width:
                out.append(ln)
                continue
            lead = len(ln) - len(ln.lstrip(" "))
            cont = " " * (lead + 2)
            first = wrap_cells(ln, width, self.amb)[0]
            out.append(first)
            # the rest is wrapped again at its own width (it is indented); wrap_cells keeps every visible character
            out += [cont + p for p in wrap_cells(ln[len(first):].lstrip(" "), width - len(cont), self.amb)]
        return "\n".join(out)

    def w(self, s):
        return cell_width(s, self.amb)

    def fit(self, s, n):
        return fit(s, n, self.amb)

    # ------------------------------------------------------------ chooser
    def choose(self, header, items, allow_search=False, hotkeys=None, initial=0, grey=None, colhead=None,
               top=False, heads=None):
        """Show a numbered, paged list. Returns ('pick', index), ('back',) or
        ('search',). Raises QuitMenu on q / Ctrl+C. (menu b8) grey: indexes
        of items drawn grey (with escape sequences only). (menu ui5) header[0]
        is the one top line (where we are), the other header lines open the
        middle part; colhead: a column header line over the items; top: the
        first screen (its key line names no "back"). (menu ui6) heads: indexes
        of heading lines (a class of NPCs starts): drawn without a number, never
        selected; the numbers count the other items only (a typed number k is
        the k-th selectable item, the returned index is the item's own); a page
        never ends with a heading. Without heads every step is the old one."""
        hotkeys = hotkeys or {}
        n = len(items)
        heads = set(i for i in (heads or ()) if 0 <= i < n)
        sel = [i for i in range(n) if i not in heads]   # the selectable items, in order
        ns = len(sel)
        cur = min(max(0, initial), max(0, n - 1))
        if cur in heads:
            cur = self._snap(cur, heads, n, 1)
        buf = ""
        ps = self.page_size
        starts = self.page_starts(n, heads, ps) if heads else None
        letters = [k for k, v in sorted(hotkeys.items(), key=lambda kv: kv[1])]
        while True:
            if getattr(self, "_bg_walk", None) is not None:
                self._bg_poll()     # (menu ui6e) a finished walking program: its row now (a mismatch -> self.flash)
            if starts:
                page = max(i for i, s in enumerate(starts) if s <= cur) if n else 0
                pages = len(starts)
            else:
                page = cur // ps if n else 0
                pages = max(1, (n + ps - 1) // ps)
            self._render(header, items, cur, page, pages, buf, letters=letters, grey=grey, colhead=colhead,
                         top=top, search=allow_search, heads=heads, starts=starts)
            if self.keys.line_mode:
                ans = self._read_line(self.T("prompt_line")).strip()      # (menu int6, M28) polls a finishing walk
                low = ans.lower()
                if low == "q":
                    raise QuitMenu()
                # on a screen with letter choices (A / B) the letters pick
                # the choice; 0 or esc goes back there
                if low in hotkeys:
                    return ("pick", hotkeys[low])
                if low in ("b", "0", "esc"):
                    return ("back", low)        # (menu int6, M22) the key, for the home screen
                if low == "n":
                    if starts:
                        cur = self._snap(starts[min(page + 1, pages - 1)], heads, n, 1)
                    else:
                        cur = min(n - 1, (page + 1) * ps) if n else 0
                    continue
                if low == "p":
                    if starts:
                        cur = self._snap(starts[max(page - 1, 0)], heads, n, 1)
                    else:
                        cur = max(0, (page - 1) * ps)
                    continue
                if allow_search and low.startswith("/"):
                    return ("search", ans[1:].strip())
                if ans == "":
                    if pages > 1:
                        if starts:
                            cur = self._snap(starts[(page + 1) % pages], heads, n, 1)
                        else:
                            cur = ((page + 1) % pages) * ps
                    continue
                if ans.isdigit():
                    k = int(ans)
                    if 1 <= k <= ns:
                        return ("pick", sel[k - 1])
                self.flash = self.T("msg_bad_number", text=ans, n=ns) if n else self.T("list_empty")
                continue
            k = self._get_key()      # (menu int5, C)
            if k == "CTRL_C" or (k in ("q", "Q") and not buf):
                raise QuitMenu()
            if k in ("UP", "DOWN", "PGUP", "PGDN", "HOME", "END"):
                # moving the highlight drops a typed number, so that Enter
                # takes the highlighted line
                buf = ""
            if k == "UP":
                cur = self._snap(max(0, cur - 1), heads, n, -1, cur)
            elif k == "DOWN":
                cur = self._snap(min(max(0, n - 1), cur + 1), heads, n, 1, cur)
            elif k == "PGUP" or (k == "p" and not buf):
                cur = self._snap(max(0, cur - ps), heads, n, -1)
            elif k == "PGDN" or (k == "n" and not buf):
                cur = self._snap(min(max(0, n - 1), cur + ps), heads, n, 1)
            elif k == "HOME":
                cur = sel[0] if sel else 0
            elif k == "END":
                cur = sel[-1] if sel else max(0, n - 1)
            elif isinstance(k, str) and len(k) == 1 and k.isdigit():
                buf += k
                v = int(buf)
                if 1 <= v <= ns:
                    cur = sel[v - 1]
            elif k in ("ENTER", "RIGHT"):
                # (menu ui3, 2026-11-27) the right arrow goes in, the same as Enter
                if buf:
                    v = int(buf)
                    buf = ""
                    if 1 <= v <= ns:
                        return ("pick", sel[v - 1])
                    self.flash = self.T("msg_bad_number", text=str(v), n=ns) if n else self.T("list_empty")
                elif ns:
                    return ("pick", cur)
            elif k == "BACK":
                if buf:
                    buf = buf[:-1]
                    if buf and 1 <= int(buf) <= ns:
                        cur = sel[int(buf) - 1]
                else:
                    return ("back", "BACK")
            elif k in ("ESC", "LEFT"):
                # (menu ui1, 2026-11-27) the left arrow goes back one level, the same as Esc
                if buf:
                    buf = ""
                else:
                    return ("back", k)          # (menu int6, M22) the key, for the home screen
            elif k == "/" and allow_search:
                return ("search", None)
            elif isinstance(k, str) and k.lower() in hotkeys and not buf:
                return ("pick", hotkeys[k.lower()])

    @staticmethod
    def _snap(i, heads, n, step, stay=None):
        """(menu ui6) The selectable item nearest to i in direction step (+1 / -1), skipping heading lines; none
        that way: stay when given, else the nearest the other way. Without headings: i itself."""
        if not heads or n <= 0:
            return i
        j = i
        while 0 <= j < n:
            if j not in heads:
                return j
            j += step
        if stay is not None:
            return stay
        j = i
        while 0 <= j < n:
            if j not in heads:
                return j
            j -= step
        return i

    @staticmethod
    def page_starts(n, heads, ps):
        """(menu ui6) The first item of each page: pages of at most ps lines; a page that would end with a
        heading line ends just before it (the heading goes to the next page, above its first row)."""
        starts = [0]
        while True:
            s = starts[-1]
            e = min(n, s + ps)
            if e >= n:
                return starts
            while e - 1 > s and (e - 1) in heads:
                e -= 1
            starts.append(e)

    def top_line(self, where):
        """(menu ui5) The one top line of a screen: where we are, then the short mode mark (dry run / live)."""
        mark = self.T("banner_live") if self.live else self.T("banner_dry")
        return (where + "  " + mark) if where else mark

    def key_line(self, top=False, search=False, letters=None, page=0, pages=1):
        """(menu ui5) The one key line at the bottom of a list screen: only the keys that work there; the page
        indicator joins it when the list has pages. Line mode: the typed answers (the real letters of a
        screen with letter choices)."""
        T = self.T
        if self.keys.line_mode:
            if letters:
                parts = [T("lkey_letters", letters=T("list_sep").join(letters)), T("lkey_back")]   # (menu int6, M27)
            else:
                parts = [T("lkey_num")] + ([] if top else [T("lkey_back")])
            if pages > 1:
                parts.append(T("lpage_info", page=page + 1, pages=pages))
            if search:
                parts.append(T("lkey_search"))
        else:
            parts = [T("key_move"), T("key_enter")] + ([] if top else [T("key_back")])
            if search:
                parts.append(T("key_search"))
            if pages > 1:
                parts.append(T("page_info", page=page + 1, pages=pages))
        parts.append(T("lkey_quit") if self.keys.line_mode else T("key_quit"))
        return T("key_sep").join(parts)

    def list_room(self, n):
        """(menu ui5) The cells an item of a list of n items may take on this console (0: no limit); the same
        number _render cuts at."""
        numw = len(str(max(1, n)))
        return (self.cols - numw - 5) if self.cols else 0

    def _render(self, header, items, cur, page, pages, buf, letters=None, grey=None, colhead=None, top=False,
                search=False, heads=None, starts=None):
        if self.clear:
            self.out("\x1b[2J\x1b[H")
        else:
            self.line("")
            self.line("-" * 60)
        # (menu ui5) three parts: one top line (where we are + the mode mark), the middle, one key line
        self.line(self.top_line(header[0] if header else ""))
        for h in header[1:]:
            self.line(h)
        self.line("")
        n = len(items)
        if not n:
            self.line(self.T("list_empty"))
        ps = self.page_size
        # (menu ui6) heading lines take no number: the numbers count the other items
        heads = heads or set()
        ns = n - len(heads)
        numw = len(str(max(1, ns)))
        room = self.list_room(ns)
        if colhead and n:
            self.line(" " * (numw + 4) + colhead)
        if starts:
            lo, hi = starts[page], (starts[page + 1] if page + 1 < len(starts) else n)
        else:
            lo, hi = page * ps, min(n, (page + 1) * ps)
        num = sum(1 for i in range(lo) if i not in heads)
        for i in range(lo, hi):
            if i in heads:
                self.line(" " * (numw + 4) + items[i])
                continue
            num += 1
            mark = ">" if (i == cur and not self.keys.line_mode) else " "
            item = items[i]
            if room > 20 and self.w(item) > room:
                # a narrow console: cut the line (the tags at its end go first)
                item = self.fit(item, room).rstrip()
            row = "%s %s. %s" % (mark, str(num).rjust(numw), item)
            if grey and i in grey and self.color:
                # (menu b8) a not-runnable NPC: the whole row grey; added after every width step (cut / pad), so the
                # escape codes are never counted as cells
                row = GREY_ON + row + GREY_OFF
            self.line(row)
        self.line("")
        if self.flash:
            self.line(self.flash)
            self.flash = ""
        if buf and not self.keys.line_mode:
            self.line(self.T("typed_number", num=buf))
        self.line(self.key_line(top=top, search=search, letters=letters, page=page, pages=pages))

    def wait_key(self, prompt_key="prompt_continue"):
        if self.keys.line_mode:
            ans = self._read_line(self.T(prompt_key) + " ").strip().lower()      # (menu int6, M28)
            if ans == "q":
                raise QuitMenu()
            return ans
        self.line(self.T(prompt_key))
        k = self._get_key()      # (menu int5, C)
        if k == "CTRL_C":
            raise QuitMenu()
        return k

    # ------------------------------------------------------------ helpers
    def mark(self, n):
        cls, row = self.d.reach(n)
        key = "mark_" + cls
        if self.d.held(n) and cls in STARTABLE_CLASSES:
            return self.T("mark_held")
        if self.d.hand_verified(n) and cls != "reached":
            # (menu b5) a replay from the menu reached him: the menu can walk there
            return self.T("mark_hand_verified")
        if self.d.hand_only(n):
            return self.T("mark_hand")
        if self.d.mesh_verified(n) and cls != "reached":
            # (menu b6) a 3D map route from the menu reached him
            return self.T("mark_mesh")
        if cls == "reached" and row is not None:
            if row.get("reason", "").startswith("revisit_failed"):
                key = "mark_reached_lastfail"
            elif row.get("state", "") in ("silent", "no_dialogue"):
                key = "mark_reached_silent"
        return self.T(key)

    def roles_text(self, n, short=True):
        out = []
        for r in n.roles:
            if short and r in ("gossip", "roaming"):
                continue
            k = "role_" + r
            word = self.T(k) if self.T.has(k) else r
            if word not in out:
                out.append(word)
        if short and len(out) > 3:
            out = out[:3] + [".."]
        return self.T("roles_sep").join(out) if out else ""

    # (menu ui5) the status words of the list rows and the detail page, in one column at the end of a row
    STATUS_KEYS = ("status_ok", "status_new", "status_fail", "status_shut", "status_held", "status_notrun",
                   "status_unknown", "status_browse", "status_if_ready",
                   # (menu int6, M13 / M15) the last try of the default way failed; the route changed after the last
                   # reach; a walking NPC not met the last time
                   "status_lastfail", "status_changed", "status_walker_miss",
                   "status_named")      # (avoid_named) inside a keep-away area, walked only when picked by name
    # (menu ui6) these rows come after all the others in an NPC list (in the same class order)
    STATUS_LAST = ("status_shut", "status_held", "status_notrun", "status_named")
    COL_GAP = "  "

    def status(self, n, ws=None):
        """(menu ui5) (ui text key of the status word, short reason ('' for status_ok)). ws: Menu._walk_ids().
        status_notrun: npc_notes.tsv absent / timed (MenuData.not_runnable; checked first). Not open
        (open_class): status_held = held back in menu_config.json hold_npcs, status_shut = any other not-open
        class of targets.tsv (blocked words, not listed, no data, unknown). Open: status_ok = in the walkable
        set of menu_walk_state (the district counts' "the menu walks there"), status_fail = not walkable and
        menu_runs.tsv has a try that walked and did not reach him (menu_walk_state 'fail'), status_new = not
        walkable and no such try; status_unknown when the runs could not be read (the counts show "?")."""
        d = self.d
        T = self.T
        if d.is_browse(n.map_id):
            if self.live and self.ironforge_walk_available(n):
                return "status_if_ready", T("if_walk_ready")
            if self.live and n.map_id == ironforge_preview.MAP_ID and self.d.ironforge_routes:
                return "status_shut", T("if_walk_unavailable")
            if self.ironforge_preview_available(n):
                return "status_browse", T("if_preview_unwalked")
            return "status_browse", T("reason_browse", city=d.map_name(n.map_id))
        if ws is None:
            ws = self._walk_ids()
        nr = d.not_runnable(n)
        if nr:
            return "status_notrun", T("reason_notrun", state=self.notrun_short(nr["state"]),
                                      note=nr.get("note", "") or "-")
        cls, row = d.reach(n)
        oc = open_class(d, n, cls)
        if oc == "held":
            return "status_held", T("reason_held")
        if oc != "open" and cls == "blocked" and self.named_avoid(n) is not None:
            # (avoid_named) inside a keep-away area: out of every round and count as before, walked only when the owner
            # picks him here (the interactive menu only; elsewhere today's status_shut)
            return "status_named", T("reason_named")
        if oc != "open":
            if cls == "blocked":
                st = (row.get("state", "") if row else "").strip()
                k = "reason_shut_" + st.lower()
                return "status_shut", T(k) if T.has(k) else T("reason_shut_state", state=st or T("state_empty"))
            k = "class_" + cls
            return "status_shut", T(k) if T.has(k) else T("class_unknown")
        v = ws.get(n.map_id)
        if not v or v[1] is None:
            return "status_unknown", T("reason_unknown")
        inf = (v[2] if len(v) > 2 else {}).get(n.npc_id) or {}
        # (menu int6, M13 / M15) a walking NPC by its last three tries of any way; any other NPC by the last try of
        # its default way, the route file and the age of its last reach (the district counts use this same function)
        lst = self._status_int6(n, v, inf)
        if lst is not None:
            return lst
        if n.npc_id in v[1]:
            return "status_ok", ""
        f = inf.get("fail")
        if f:
            vw = f.get("verdict", "")
            # a revisit that failed is a try that did not reach him, said the same way as 'failed'
            k = "verdict_" + ("failed" if vw == "revisit_failed" else vw)
            vt = T(k, state="-", word=f.get("hard_stop", "") or "-", reason="-") if T.has(k) else vw
            if self.nothing_to_say(n) and self.row_short(f) == T("short_nothingtosay"):
                vt = T("short_nothingtosay")    # (int6b, should-fix 3) a try that did not even select him
            return "status_fail", T("reason_fail", n=inf.get("nfail", 1), t=(f.get("t_end", "") or
                                                                           f.get("t_start", ""))[:16], verdict=vt)
        k = "reason_new_" + (inf.get("bucket", "") or "never")
        return "status_new", T(k) if T.has(k) else T("reason_new_never")

    def last_reached(self, n, ws=None):
        """(menu ui5) When he was last reached ('' never): the last try in menu_runs.tsv that reached him
        (menu_walk_state 'reached_t'), or targets.tsv t_last when its class is reached and the last revisit did
        not fail, whichever is later; cut to the minute. (menu int6, M32; int8, F08) A walk shown at its early result
        counts through the pending rows of _walk_ids."""
        return self.last_reached_way(n, ws)[0]

    # (menu int8, F07) the way of the last reach, for the detail line 'last reached: <time> (<way>)'
    LAST_WAY_KEYS = {"visit": "lastway_visit", "hand": "lastway_hand", HAND_ROUTE_ACTION: "lastway_hand_route",
                     MESH_ROUTE_ACTION: "lastway_mesh_route", SEEK_ACTION: "lastway_seek", "ironforge_walk": "if_walk_way"}

    def last_reached_way(self, n, ws=None):
        """(menu int8, F07) (time of the last reach cut to the minute, its runs action) as last_reached; the action of
        targets.tsv's t_last is the walking program's (visit); '' when not known."""
        if n.map_id == ironforge_preview.MAP_ID:
            reached = max((r.get("t_end", "") for r in self.d.ironforge_walk_rows.get(n.npc_id, [])
                           if self._row_ok(r)), default="")
            return reached[:16], "ironforge_walk" if reached else ""
        if ws is None:
            ws = self._walk_ids()
        v = ws.get(n.map_id)
        inf = (v[2] if v and len(v) > 2 else {}).get(n.npc_id) or {}
        t = inf.get("reached_t", "")
        way = ""
        for r in inf.get("tries") or []:
            if try_reached(r) and (r.get("t_end", "") or r.get("t_start", "")) == t:
                way = r.get("action", "")
        cls, row = self.d.reach(n)
        if cls == "reached" and row is not None and not row.get("reason", "").startswith("revisit_failed"):
            tl = (row.get("t_last", "") or "").strip()
            if tl > t:
                t, way = tl, "visit"
        return t[:16], way

    # ------------------------------------------------------------ (menu int6) status helpers (M12 / M13 / M15 / M32)
    def _age_s(self, t):
        """Seconds from the time text t ('YYYY-MM-DD HH:MM[:SS]') to now (self.clock()), or None."""
        try:
            s = (t or "").strip()
            fmt = "%Y-%m-%d %H:%M:%S" if len(s) >= 19 else "%Y-%m-%d %H:%M"
            then = time.mktime(datetime.datetime.strptime(s[:19] if len(s) >= 19 else s[:16], fmt).timetuple())
            now = getattr(self, "age_now", None)        # tests: a fixed 'now' for the day rules
            return (now() if now else self.clock()) - then
        except (TypeError, ValueError, OverflowError):
            return None

    def seeker_route(self, n):
        """(M13) True when the NPC's hand_routes.tsv row starts a seek (routes/seek_<id>.sh, chase_<id>.sh,
        seek_launch.sh): that row is the way 'seek' (seek him), not a recorded route."""
        r = self.d.hand_route(n)
        if not r:
            return False
        b = os.path.basename((r.get("script") or "").replace("\\", "/"))
        return any(b.startswith(p) for p in SEEKER_SCRIPTS)

    def walker_npc(self, n):
        """(M13) A walking NPC for the status words (cheap: no planner is asked): a seek row in hand_routes.tsv, an NPC
        of select_reach_1453.tsv, or the patrol mark of npcs.tsv."""
        return self.d.own(n) and (self.seeker_route(n) or n.npc_id in self.d.select_reach or bool(n.patrol))

    def visit_is_default(self, n, inf):
        """(menu int8, F16) True when the default way is the walking program's visit for an NPC that walks: the program
        reached him itself (bucket reached), or he has a hand route the program reached him without (route_first false);
        never for a seek row of hand_routes.tsv. Such an NPC is judged by his visit rows like any other NPC (the walker
        words stay for the NPCs that are sought)."""
        if self.seeker_route(n):
            return False
        hr = self.d.hand_route(n)
        return (inf or {}).get("bucket", "") == "reached" or bool(hr and not self.d.route_first(n))

    def nothing_to_say(self, n):
        """(M10 / M14) '' or the reason this character has nothing to say to him: npc_notes.tsv nointeract, or the
        quest-only table's 'nothing'."""
        nt = self.d.note(n)
        if nt and nt.get("state") == NOTE_NOINTERACT:
            return self.T("nts_nointeract")
        if self.d.qo_nothing(n):
            return self.T("nts_questonly")
        return ""

    def way_actions(self, n, inf=None):
        """(M12 / M15) The menu_runs.tsv actions of the NPC's default way, without asking a planner: the hand route
        (when the walking program has not reached him itself), the walking program (it reached him), the 3D map (only
        it reached him), the hand route, else the walking program. (menu int8, F07) The 3D map when mesh_preferred."""
        if jennea(n) and self.d.hand_route(n):
            return (HAND_ROUTE_ACTION, "hand")
        base = self._way_actions_base(n, inf)
        if self.mesh_preferred(n, inf, base):
            return (MESH_ROUTE_ACTION,)
        return base

    def mesh_preferred(self, n, inf, base=None):
        """(menu int8, F07) True when the last try of the default way (base: _way_actions_base) failed on another floor,
        or its last two tries failed, and a 3D-map route (mesh_route) reached him after that failure: the 3D map is then
        the default way (way_actions, way_candidates). Data only (the runs rows of menu_walk_state)."""
        if base is None:
            base = self._way_actions_base(n, inf)
        if MESH_ROUTE_ACTION in base:
            return False
        tries = list((inf or {}).get("tries") or [])
        bw = [r for r in tries if r.get("action", "") in base]
        if not bw or try_reached(bw[-1]):
            return False
        # (menu int9, I1) a stand the walking program would not walk to (a pocket) counts like another floor
        if not (self.row_key(bw[-1]) in MESH_PREF_KEYS or (len(bw) >= 2 and not try_reached(bw[-2]))):
            return False
        lt = bw[-1].get("t_end", "") or bw[-1].get("t_start", "")
        return any(r.get("action", "") == MESH_ROUTE_ACTION and try_reached(r)
                   and (r.get("t_end", "") or r.get("t_start", "")) > lt for r in tries)

    def _way_actions_base(self, n, inf=None):
        """(menu int8) way_actions before the F07 rule (the M12 / M15 rule, unchanged)."""
        hr = self.d.hand_route(n)
        first = self.d.route_first(n)
        bucket = (inf or {}).get("bucket", "")
        if hr and first:
            return (HAND_ROUTE_ACTION, "hand")
        if bucket == "reached" or (hr and not first):
            return ("visit",)
        if bucket == "mesh":
            return (MESH_ROUTE_ACTION,)
        if hr:
            return (HAND_ROUTE_ACTION, "hand")
        return ("visit",)

    def row_key(self, r):
        """(menu int8, F01 / F12) The plain key of a runs row that did not reach him ('' unknown): a walk of the walking
        program by its verdict, sub_state and reason (plain_reason); a script row by its first word, else by the end word
        of its 'code=<n> <why>' (run_mesh / run_seek) or 'rc=<n> <why>' (run_hand) part; 'questonly: no selection proof'
        = nothing to say."""
        a = r.get("action", "")
        if a in ("visit", "go", CORPSE_ACTION):
            return plain_reason(r.get("verdict", ""), r.get("hard_stop", ""), r.get("reason", ""))
        parts = [p.strip() for p in (r.get("reason", "") or "").split("|")]
        if any(p.startswith("questonly:") and "no selection proof" in p for p in parts):
            return "nothingtosay"
        words = [p.split()[0] for p in parts if p and not p.startswith("round=") and p.split()]
        key = plain_reason("script", "", "", words[:1])
        if key:
            return key
        why = ""
        for p in parts:
            mc = re.match(r"(?:code|rc)=\d+ ([A-Za-z_]+)", p)
            if mc:
                why = mc.group(1)
                break
        if not why:
            return ""
        end = {MESH_ROUTE_ACTION: "MESHGO_END", SEEK_ACTION: "SEEK_END"}.get(a, "ROUTE_TALK_END")
        return plain_reason("script", why, "%s code=? why=%s" % (end, why), [])

    def row_short(self, r):
        """(M15) A few plain words for why a runs row did not reach him ('' unknown). (menu int8) The key of row_key."""
        key = self.row_key(r)
        nid = r.get("npc_id", "")
        if key in ("notseen", "noanswer", "notmet") and nid:
            x = self._npc_by_id(nid)
            if x is not None and self.nothing_to_say(x):
                key = "nothingtosay"
        k = "short_" + (key or "")
        return self.T(k) if key and self.T.has(k) else self.T("short_other")

    def _npc_by_id(self, nid):
        for m in self.d.enabled:
            for x in self.d.npcs.get(m, []):
                if x.npc_id == str(nid):
                    return x
        return None

    def route_changed_after(self, n, t):
        """(M15) True when the hand route's launcher or its route file was written after the time text t. (menu int8,
        F15) One rule for every launcher: the files of this route count (its launcher in hand_1126/routes/ and the route
        file it names); a runner script shared by many routes (a script directly in hand_1126/, such as route_talk.sh or
        mage_tower_tour_b5.sh) does not: a code edit there changes no route."""
        r = self.d.hand_route(n)
        if not r or not t or self.paths is None:
            return False
        sp = hand_script_path(self.paths.wowhelper, r.get("script", ""))
        own = "/routes/" in (r.get("script", "") or "").replace("\\", "/")
        files = [sp] if sp and own else []
        cache = getattr(self, "_lr_cache", None)
        if cache is None:
            cache = self._lr_cache = {}
        key = r.get("script", "")
        if key not in cache:
            try:
                cache[key] = launcher_route(self.paths.wowhelper, key)[0]
            except Exception:       # noqa - no route file known: the launcher alone
                cache[key] = None
        if cache[key]:
            files.append(cache[key])
        if not own:
            # (int8 fix round 1, review should-fix 2) a shared runner: the route files it walks count (its own code
            # edits still do not)
            rc = getattr(self, "_rr_cache", None)
            if rc is None:
                rc = self._rr_cache = {}
            if key not in rc:
                try:
                    rc[key] = runner_route_files(self.paths.wowhelper, key)
                except Exception:   # noqa - no route file known
                    rc[key] = []
            files += rc[key]
        age = self._age_s(t)
        if age is None:
            return False
        now = getattr(self, "age_now", None)
        then = (now() if now else self.clock()) - age
        for p in files:
            try:
                if p and os.path.isfile(p) and os.path.getmtime(p) > then + 1:
                    return True
            except OSError:
                pass
        return False

    def _status_int6(self, n, v, inf):
        """(menu int6, M13 / M15) The status of an open NPC when the new rules decide it, else None (the ui5 rules).
        Walking NPC: a reach (a window, or the selection that counts for select_reach_1453.tsv NPCs: the menu's
        reached rows) among the last three tries of any way within WALKER_RECENT_S -> status_ok with the walker reason;
        tries but none recent -> status_walker_miss. Any other NPC that the counts call walkable: the last try of its
        default way failed -> status_lastfail; the hand route changed after the last reach -> status_changed; the last
        reach older than STALE_REACH_S -> status_ok with its date. A walk just shown at an early result (the pending
        rows of _walk_ids: M32, int8 F08) counts as a try now. (menu int8) F03: the last try of the default way failed
        and nothing reached him after it -> status_lastfail, also for an NPC with nothing to say; F07: a reach by any way
        after that failure is a reach; F16: a walking NPC whose default way is the walking program's visit is judged by
        these rules (visit_is_default)."""
        T = self.T
        tries = list(inf.get("tries") or [])
        # (menu int6, M32; int8, F08) a walk shown at its early result is among the tries (the pending rows of _walk_ids)
        if self.walker_npc(n) and not self.visit_is_default(n, inf):
            ts = [(r.get("t_end", "") or r.get("t_start", "")) for r in tries[-3:] if try_reached(r)]
            if any((self._age_s(t) or 1e12) <= WALKER_RECENT_S for t in ts):
                return "status_ok", T("reason_walker_ok")
            if tries:
                lt = tries[-1].get("t_end", "") or tries[-1].get("t_start", "")
                if try_reached(tries[-1]):
                    return "status_ok", T("reason_ok_old", date=lt[5:10])     # met the last time, but long ago
                return "status_walker_miss", T("reason_walker_miss", t=lt[5:16])
            return None
        if n.npc_id not in v[1]:
            return None
        acts = self.way_actions(n, inf)
        way = [r for r in tries if r.get("action", "") in acts]
        if way and not try_reached(way[-1]):
            lt = way[-1].get("t_end", "") or way[-1].get("t_start", "")
            later = [r for r in tries if try_reached(r) and (r.get("t_end", "") or r.get("t_start", "")) > lt]
            if not later:
                # (menu int8, F03) the last try of the default way did not reach (or, for an NPC with nothing to say to
                # this character, did not even select) him: not walkable, whatever reached him before; an NPC noted
                # 'nointeract' keeps its note's words
                nt = self.d.note(n)
                why = (self.note_label(NOTE_NOINTERACT) if nt and nt.get("state") == NOTE_NOINTERACT
                       else self.row_short(way[-1]))
                return "status_lastfail", T("reason_lastfail", t=lt[5:16], why=why)
            # (menu int8, F07) a reach by another way after that failure: a reach word (the rules below)
        got = [(r.get("t_end", "") or r.get("t_start", "")) for r in way if try_reached(r)]
        if HAND_ROUTE_ACTION in acts and got and self.route_changed_after(n, max(got)):
            return "status_changed", T("reason_changed")
        t = self.last_reached(n, {n.map_id: v})
        age = self._age_s(t) if t else None
        if age is not None and age > STALE_REACH_S:
            return "status_ok", T("reason_ok_old", date=t[5:10])
        return None

    def tag_text(self, n):
        """(menu ui5) The trailing tags of a list row: sub-place, near ..., the npc_notes.tsv / quest-only tag."""
        tags = []
        if n.subplace:
            tags.append(self.T("subplace_tag", place=self.d.subplace_label(n.map_id, n.subplace)))
        near = self.d.note_text(n.note, n.map_id, near_only=True)
        if near:
            tags.append(self.T("near_paren", near=near))
        nt = self.note_tag(n)
        if nt:
            # (menu b7) the state of npc_notes.tsv with its note (cut)
            tags.append(nt)
        return " ".join(tags)

    # (menu ui6) the widest a column of an NPC list gets on a wide console (display cells)
    COL_MAX_NAME = 24
    COL_MAX_TITLE = 22
    COL_MAX_ROLES = 24
    COL_MAX_TAGS = 64
    # (menu ui6c, 2026-11-27) True: a row is name, title, roles, status, then the tags trailing (no column of
    # their own, so one long tag no longer pushes every status to the right edge); False: the ui6 order (the
    # tags in a column before the status). One line to turn it back.
    COL_STATUS_BEFORE_TAGS = True

    def col_widths(self, npcs, room=0):
        """(menu ui6) Column widths (display cells) of an NPC list: (name, title, roles, tags, status). The
        columns name / title / roles / status are aligned under each other (the title in its own column, no
        brackets; empty when an NPC has none); the tags (sub-place, near ..., the note tag), when a list has any,
        stand in their own column before the status, which stays last (menu ui5). Each column is as wide as its
        widest entry, capped (COL_MAX_*). With room (> 20 cells: the console's width for an item,
        Menu.list_room) the columns give way in this order: the tags, then the roles (down to 6 cells, else left
        out), then the title (cut with '..', down to 6 cells, else left out), then a long name (cut with '..',
        down to 4 cells); the status column is never cut (the 'not runnable' word can never be cut away)."""
        nw = max(min(max([self.w(n.name) for n in npcs] or [8]), self.COL_MAX_NAME), 4)
        tw = min(max([self.w(n.title) for n in npcs] or [0]), self.COL_MAX_TITLE)
        rw = min(max([self.w(self.roles_text(n)) for n in npcs] or [0]), self.COL_MAX_ROLES)
        gw = min(max([self.w(self.tag_text(n)) for n in npcs] or [0]), self.COL_MAX_TAGS)
        sw = max(self.w(self.T(k)) for k in self.STATUS_KEYS)
        gap = len(self.COL_GAP)
        if room > 20:
            def total():
                return nw + (gap + tw if tw else 0) + (gap + rw if rw else 0) + (gap + gw if gw else 0) + gap + sw
            over = total() - room
            if over > 0 and gw:
                gw = gw - over if gw - over >= 6 else 0
                over = total() - room
            if over > 0 and rw:
                rw = rw - over if rw - over >= 6 else 0
                over = total() - room
            if over > 0 and tw:
                tw = tw - over if tw - over >= 6 else 0
                over = total() - room
            if over > 0:
                nw = max(4, nw - over)
        return (nw, tw, rw, gw, sw)

    def col_head(self, widths):
        """(menu ui6) The column header over an NPC list: name / title / roles / status over their columns (the
        tags column, when there is one, has no header word)."""
        nw, tw, rw, gw, sw = widths
        parts = [self.fit(self.T("col_name"), nw)]
        if tw:
            parts.append(self.fit(self.T("col_title"), tw))
        if rw:
            parts.append(self.fit(self.T("col_roles"), rw))
        if gw and not self.COL_STATUS_BEFORE_TAGS:
            parts.append(" " * gw)
        parts.append(self.T("col_status"))
        return self.COL_GAP.join(parts).rstrip()

    def npc_label(self, n, widths=None, ws=None):
        """(menu ui6) A list row: name, title, what he is for, the tags, the status word last, each in its own
        aligned column (col_widths)."""
        nw, tw, rw, gw, sw = widths or self.col_widths([n])
        parts = [self.fit(n.name, nw)]
        if tw:
            parts.append(self.fit(n.title, tw))
        if rw:
            parts.append(self.fit(self.roles_text(n), rw))
        word = self.T(self.status(n, ws)[0])
        if self.COL_STATUS_BEFORE_TAGS:
            # (menu ui6c) the status column (never cut), then the tags trailing, cut to what is left (gw)
            parts.append(self.fit(word, sw) if gw else word)
            if gw:
                parts.append(self.fit(self.tag_text(n), gw))
            return self.COL_GAP.join(parts).rstrip()
        if gw:
            parts.append(self.fit(self.tag_text(n), gw))
        parts.append(word)
        return self.COL_GAP.join(parts).rstrip()

    def list_rows(self, npcs, ws=None, by_quests=False):
        """(menu ui6) An NPC list in its shown order, as [('head', text) | ('npc', n)]. With npc_classes.tsv: by
        class, title, name and ID, with STATUS_LAST in a separate section. Rank distinct quests within
        the Stormwind quest group, within every Ironforge class, and across roles on the Quests page."""
        if not self.d.npc_classes and not by_quests:
            return [("npc", n) for n in self.sort_npcs(npcs)]
        if ws is None:
            ws = self._walk_ids()

        classes = self.d.list_classes(npcs[0].map_id) if npcs else []
        ranked = []
        for n in npcs:
            last = self.status(n, ws)[0] in self.STATUS_LAST
            ci, label = (0, "") if by_quests else self.d.npc_class(n, classes)
            quest_group = n.map_id == 1453 and ci < len(classes) and classes[ci]["key"] == "quest"
            quests = -n.quest_count if by_quests or n.map_id == 1455 or quest_group else 0
            key = (last, ci, quests, 0 if n.title else 1, n.title, n.name, n.npc_id)
            group = "last" if last else ci
            ranked.append((key, group, label, n))
        out = []
        prev = None
        for _, group, label, n in sorted(ranked, key=lambda row: row[0]):
            if group != prev:
                if group == "last":
                    out.append(("head", self.T("class_head_last")))
                elif not by_quests:
                    out.append(("head", self.T("class_head", label=label or self.T("class_none"))))
                prev = group
            out.append(("npc", n))
        return out

    def crumb(self, *parts):
        return self.T("crumb_sep").join(p for p in parts if p)

    # (menu b7) npc_notes.tsv
    NOTE_TAG_CELLS = 28

    def note_label(self, state):
        k = "note_state_" + state
        return self.T(k) if self.T.has(k) else state

    def note_tag(self, n):
        """The list tag of an npc_notes.tsv row ('' without one): the state and the start of its note. (menu b10)
        A quest-only NPC with nothing for the character gets the quest-only tag in front."""
        qo = ""
        if self.d.qo_nothing(n):
            qo = QO_TAG_DEFAULT         # (menu b10) no ui_text.tsv key: the data files are not changed by b10
        r = self.d.note(n)
        if not r:
            return qo
        note = r.get("note", "")
        if self.w(note) > self.NOTE_TAG_CELLS:
            note = self.fit(note, self.NOTE_TAG_CELLS - 2).rstrip() + ".."
        t = self.T("note_tag", state=self.note_label(r["state"]), note=note or "-")
        return (qo + " " + t) if qo else t

    def notrun_refusal(self, n):
        """(menu b8) The refusal of every action for a not-runnable NPC (npc_notes.tsv state absent / timed), else
        ''."""
        r = self.d.not_runnable(n)
        if not r:
            return ""
        return self.T("refuse_notrun", state=self.notrun_short(r["state"]), note=r.get("note", "") or "-")

    def notrun_short(self, state):
        """(menu int6, M26) The short words of a not-runnable state for the list / page / refusal (notrun_short_<state>),
        else the note's state label (the --report keeps note_state_<state>)."""
        k = "notrun_short_" + (state or "")
        return self.T(k) if self.T.has(k) else self.note_label(state)

    def sort_npcs(self, npcs):
        return sorted(npcs, key=lambda n: (n.subplace, n.name, n.npc_id))

    # ------------------------------------------------------------ screens
    def read_here(self):
        """(menu ui6) The one position read when the menu opens (pos_reader: a callable giving the parsed hud,
        main() sets menu_pos_reader; None in tests unless a fake is set). Returns {'state': 'none' (no reader) |
        'fail' (no answer, no position, any error) | 'elsewhere' (a map the menu has no city for) | 'city',
        'map': map id, 'district': district key ('' = not known)}. Never raises, never prints."""
        f = self.pos_reader
        if f is None:
            return {"state": "none", "map": None, "district": ""}
        try:
            # (menu ui6b) a live walk under way (ROUND_RUNNING / menu_live.lock): the recorder is NOT started (the
            # round's own checks would take it for an old recorder, and it would capture beside the executor); the
            # position comes from the freshest walk record (fresh_walk_pos), else state 'busy' (no mark, one line)
            if walk_under_way(self.paths):
                rec = fresh_walk_pos(self.paths.logs)
                if rec is None:
                    return {"state": "busy", "map": None, "district": ""}
                f = (lambda: rec)
        except Exception:
            return {"state": "busy", "map": None, "district": ""}
        try:
            h = f()
            xy = hud_xy(h) if h else None
            m = int(str((h or {}).get("map", "")).strip()) if h else None
        except Exception:
            return {"state": "fail", "map": None, "district": ""}
        if not h or xy is None or m is None:
            return {"state": "fail", "map": None, "district": ""}
        if m not in self.d.enabled + self.d.browse or not self.d.city_npcs(m):
            return {"state": "elsewhere", "map": m, "district": ""}
        try:
            dk = self.d.district_at(m, xy[0], xy[1])
        except Exception:
            dk = ""
        return {"state": "city", "map": m, "district": dk}

    def here_in(self, m):
        """(menu ui6) True when the position read put the character in city m."""
        h = self.here or {}
        return h.get("state") == "city" and h.get("map") == m

    def _here_moved(self):
        """(menu int7c, item 4) A walk of this menu starts: the position read at the menu's start no longer says where
        the character is. state 'moved' = nothing is said (no header line, no mark) until a result gives the end
        position (_here_after). Reads nothing, starts nothing, never raises."""
        self.here = {"state": "moved", "map": None, "district": ""}

    def _here_after(self, map_id, xy):
        """(menu int7c, item 4) The end position of a walk of this menu that its result screen knows (xy, map units of
        map_id): the header and the marks use it (the same rule as the read at the menu's start: the district of that
        point, '' = no named district). xy None: nothing known (state 'moved', nothing said). No new read is made
        (the rule of read_here while a walk, a lock or a round mark exists). Never raises."""
        self._last_end_xy = (map_id, xy) if xy is not None else None     # (avoid_named) named_after reads it
        try:
            if xy is None:
                self._here_moved()
                return
            m = int(map_id)
            if m not in self.d.enabled + self.d.browse or not self.d.city_npcs(m):
                self._here_moved()
                return
            try:
                dk = self.d.district_at(m, float(xy[0]), float(xy[1]))
            except Exception:       # noqa - no district known
                dk = ""
            self.here = {"state": "city", "map": m, "district": dk or ""}
        except Exception:           # noqa - never in the way of a result screen
            self._here_moved()

    def run(self):
        # (avoid_named) only the interactive menu lets the owner pick an NPC inside a keep-away area by name;
        # the rounds, --report and the counts never call run(), so they keep today's words and refusals
        self.named_pick_ok = True
        if self.here is None:
            self.here = self.read_here()
        try:
            self._bg_orphan()       # (menu ui6e fix) a walk the last menu left finishing: its row now (never blocks)
        except (Exception, KeyboardInterrupt):
            pass
        try:
            if self._orphan_cut():
                self.flash = self.T("pre_cut_walk")     # (menu int6, M19) said on the first screen
        except (Exception, KeyboardInterrupt):
            pass
        try:
            try:
                self.main_menu()
            except (QuitMenu, InputEnded, KeyboardInterrupt):
                # Ctrl+C at a prompt (outside a walk) means quit, not a traceback
                pass
        finally:
            # (menu ui6e fix, review note 8) also after an unexpected exception (it is raised again afterwards)
            try:
                self._bg_leave()    # (menu ui6e) a walking program of this menu still finishing its map
            except (Exception, KeyboardInterrupt):
                pass
            try:
                self._bw_release_carry()    # (menu int7, H) never left behind by this menu
            except (Exception, KeyboardInterrupt):
                pass
            try:
                self.line(self.T("bye"))
            except Exception:
                pass

    def main_menu(self):
        # (menu ui6) the enabled cities, then the browse-only ones (Ironforge); the city the position read put the
        # character in gets the mark and the cursor
        cities = [m for m in self.d.enabled if self.d.npcs.get(m)] + \
            [m for m in self.d.browse if self.d.browse_npcs.get(m)]
        cur = 0
        for i, m in enumerate(cities):
            if self.here_in(m):
                cur = i
        th = self.travel_here()
        if th and th[0][0] in cities:
            cur = cities.index(th[0][0])    # (travel) outside the city, on a route's start map: that city first
        while True:
            items = []
            for m in cities:
                k = "item_city_browse" if self.d.is_browse(m) else "item_city"
                if self.has_ironforge_previews(m):
                    k = "if_preview_city"
                elif self.live and m == ironforge_preview.MAP_ID and self.d.ironforge_routes:
                    k = "if_walk_city"
                ready = self.ironforge_ready_count(m) if k == "if_walk_city" else 0
                s = self.T(k, city=self.d.map_name(m), n=len(self.d.city_npcs(m)), ready=ready)
                items.append(s + self.T("here_mark") if self.here_in(m) else s)
            extra = [("report", self.T("item_report")), ("help", self.T("item_help"))]
            items += [e[1] for e in extra]
            head = [self.T("title_main")]
            st = (self.here or {}).get("state")
            th = self.travel_here()
            if st == "fail":
                head.append(self.T("pos_fail"))
            elif st == "elsewhere" and th:
                # (travel) on the start map of a route back (Elwynn Forest): one plain note where to pick it
                head.append(self.T("travel_here_note", map=self.map_text(self.here.get("map")),
                                   city=self.d.map_name(th[0][0]), group=self.T("travel_group"), route=th[0][1].name))
            elif st == "elsewhere":
                head.append(self.T("pos_elsewhere", map=(self.here or {}).get("map")))
            elif st == "busy":
                head.append(self.T("pos_busy"))     # (menu ui6b) a walk is under way: no read
            ce = getattr(self.d, "config_error", None)
            if ce:
                # (menu int6, M07) menu_config.json could not be read: the defaults are used
                head.append(self.T("config_bad", line=ce[0], msg=ce[1]))
            if getattr(self.d, "notes_bad", False):
                head.append(self.T("notes_bad", file=NOTES_FILE))     # (menu int8, F17) nothing starts meanwhile
            if getattr(self.d, "targets_bad", None):
                head.append(self.T("targets_bad", file="targets.tsv"))   # (menu int8, F18)
            r = self.choose(head, items, top=True, initial=cur, allow_search=True)
            if r[0] == "back":
                # (menu int6, M22) the left arrow / Backspace do nothing on the home screen; Esc (or b / 0 in line
                # mode) asks before leaving; q leaves as before (choose raises QuitMenu)
                if (r[1] if len(r) > 1 else "ESC") in ("ESC", "b", "0", "esc"):
                    if self.ask_leave():
                        raise QuitMenu()
                continue
            if r[0] == "search":
                # (menu int6, M27) a search from the home screen looks in the first open city (Stormwind)
                m0 = next((m for m in self.d.enabled if self.d.npcs.get(m)), None)
                if m0 is not None:
                    self.search(m0, [self.d.map_name(m0)], r[1])
                continue
            if r[0] != "pick":
                continue
            i = r[1]
            cur = i
            if i < len(cities):
                target = cities[i]
                while target is not None:
                    try:
                        self.city_menu(target)
                        target = None
                    except GotoCity as g:
                        # (travel) a route ended in another city of the menu (the tram: Ironforge): its page next
                        target = g.map_id if g.map_id in cities else None
                        if target is not None:
                            cur = cities.index(target)
            elif extra[i - len(cities)][0] == "report":
                self.report_menu()      # (menu int6, M16) a summary, then pages with the list's words
            else:
                # (menu int8, F20) the bullet about the end of a recorded route follows interactive_stay_at_npc
                self.line(self.T("help_text", stay=self.T("help_stay_on" if self.stay_on() else "help_stay_off")))
                self.wait_key()

    def ask_leave(self):
        """(menu int6, M22) 'Leave the menu? (y/n)': True only on y (a typed y in line mode)."""
        self.keys.drain()
        if self.keys.line_mode:
            ans = self.keys.read_line(self.T("leave_question_line") + " ", self.out).strip().lower()
            return ans in ("y", "yes", "q")
        self.line(self.T("leave_question"))
        k = self._get_key()
        if k == "CTRL_C":
            return True
        return k in ("y", "Y", "q", "Q")

    # (menu int6, M16) the summary's buckets of the list's status words
    SUMMARY_BUCKET = {"status_ok": "ok", "status_fail": "fail", "status_lastfail": "fail",
                      "status_walker_miss": "fail", "status_new": "new", "status_changed": "new",
                      "status_notrun": "notrun"}

    def report_summary(self, m, ws=None):
        """(menu int6, M16) {bucket: [npc]} of the open NPCs of map m by their list status word (Menu.status, the same
        function as the district counts) and N = their number; buckets ok / fail / new / notrun / unknown."""
        if ws is None:
            ws = self._walk_ids()
        op = ws.get(m, (set(), set()))[0]
        out = {"ok": [], "fail": [], "new": [], "notrun": [], "unknown": []}
        for n in self.d.npcs.get(m, []):
            if n.npc_id not in op:
                continue
            out[self.SUMMARY_BUCKET.get(self.status(n, ws)[0], "unknown")].append(n)
        return out, sum(len(v) for v in out.values())

    # (int6b, review should-fix 4) the groups of 'recent walk results', in this order: one per status word of the list,
    # the walking NPCs their own group ('walk'); the header word of each group
    # (menu int8, F05) the walking NPCs are in the group of their own status word (their rows carry the 'walks' mark):
    # the page's 'walkable' and 'not runnable' are then the district counts' and report_summary's numbers
    REP_GROUPS = ("status_lastfail", "status_fail", "status_changed", "status_walker_miss", "status_new", "status_ok",
                  "status_notrun", "unknown")
    REP_GROUP_WORD = {"status_lastfail": "status_lastfail", "status_fail": "status_fail",
                      "status_changed": "status_changed", "status_walker_miss": "status_walker_miss",
                      "status_new": "status_new", "status_ok": "status_ok",
                      "status_notrun": "status_notrun", "unknown": "rep_word_unknown"}

    def report_groups(self, m, ws=None):
        """(int6b, review should-fix 4) [(group, [npc])] of the open NPCs of map m in REP_GROUPS order, and their number:
        a walking NPC (walker_npc) is in 'walk' whatever his word (his row shows his own status word); every other NPC
        is in the group of his list status word (Menu.status, the function of the list and the district counts);
        another word: 'unknown'. Every open NPC is in exactly one group."""
        if ws is None:
            ws = self._walk_ids()
        op = ws.get(m, (set(), set()))[0]
        out = dict((g, []) for g in self.REP_GROUPS)
        for n in self.d.npcs.get(m, []):
            if n.npc_id not in op:
                continue
            sk = self.status(n, ws)[0]
            out[sk if sk in out else "unknown"].append(n)
        return [(g, out[g]) for g in self.REP_GROUPS], sum(len(v) for v in out.values())

    def report_menu(self):
        """(menu int6, M16) the entry 'recent walk results': per open city one summary line (walkable M, last try failed a, not walked b, not runnable
        c; M + a + b + c = N), then the open NPCs in pages of page_size with the list's status words, grouped (the
        walking NPCs apart under 'walks'); picking a row opens his page. No path, no program words (--report keeps its long
        form)."""
        while True:
            ws = self._walk_ids()
            head = [self.crumb(self.T("item_report"))]
            items, heads, npcs = [], set(), []
            for m in self.d.enabled:
                # (int6b, review should-fix 4) one group per status word of the list (the walking NPCs their own
                # group): the summary's numbers are the groups' sizes, so they add up to the open NPCs
                groups, total = self.report_groups(m, ws)
                parts = [self.T("rep_part", word=self.T(self.REP_GROUP_WORD[g]), n=len(xs))
                         for g, xs in groups if xs]
                head.append(self.T("rep_summary2", city=self.d.map_name(m), n=total,
                                   parts=self.T("list_sep").join(parts) if parts else self.T("rep_none")))
                for g, group in groups:
                    if not group:
                        continue
                    heads.add(len(items))
                    items.append(self.T("class_head", label=self.T("rep_group_head", word=self.T(self.REP_GROUP_WORD[g]),
                                                                   n=len(group))))
                    npcs.append(None)
                    for x in sorted(group, key=lambda x: (x.name, x.npc_id)):
                        sk, why = self.status(x, ws)
                        word = self.T(sk) + (self.T("title_paren", title=why) if why else "")
                        # (menu int8, F05) a walking NPC: the mark after his name (he is counted in his word's group)
                        name = x.name + (self.T("rep_walker_mark") if self.walker_npc(x) else "")
                        items.append(self.T("rep_row", name=name, district=self.d.district_label(m, x.district),
                                            status=word))
                        npcs.append(x)
            r = self.choose(head, items, heads=heads)
            if r[0] == "back":
                return
            if r[0] == "pick" and npcs[r[1]] is not None:
                x = npcs[r[1]]
                self.npc_detail(x, [self.d.map_name(x.map_id), self.T("item_report")])

    def city_menu(self, m):
        city = self.d.map_name(m)
        while True:
            items = [self.T("item_by_district"), self.T("item_by_category"),
                     self.T("item_search"), self.T("item_all")]
            head = [self.crumb(city)]
            if self.d.is_browse(m):
                key = "if_preview_city_note" if self.has_ironforge_previews(m) else "browse_note"
                if self.live and m == ironforge_preview.MAP_ID and self.d.ironforge_routes:
                    key = "if_walk_city_note"
                head.append(self.T(key, city=city, ready=self.ironforge_ready_count(m) if key == "if_walk_city_note" else 0))
            r = self.choose(head, items, allow_search=True)
            if r[0] == "back":
                return
            if r[0] == "search":
                self.search(m, [city], r[1])
                continue
            i = r[1]
            if i == 0:
                self.district_menu(m)
            elif i == 1:
                self.category_menu(m, "", [city, self.T("item_by_category")])
            elif i == 2:
                self.search(m, [city], None)
            else:
                self.npc_list(m, [city, self.T("item_all")], self.d.city_npcs(m))

    def _walk_ids(self):
        """(menu ui2) menu_walk_ids on the runs file the main menu's report reads (the live one), read again
        each time a list of groups is drawn (a walk in between changes it). (menu ui5) menu_walk_state: the
        same two sets plus the per-NPC info of the list rows' status words, read again each time a list or a
        detail page is drawn."""
        # (menu int8, F08) the rows of a walk shown at its early result and not written yet count now
        extra = list((getattr(self, "_pending_rows", None) or {}).values())
        try:
            if self.paths is None:
                return menu_walk_state(self.d, os.path.join(self.d.data_dir, "menu_runs.tsv"), extra=extra)
            return menu_walk_state(self.d, self.paths.runs_file(False), self.paths.logs, extra=extra)
        except (OSError, UnicodeDecodeError, ValueError):
            # (menu ui2b) the runs file or a log cannot be read: the list still draws, open / not open from the
            # NPC data alone (no runs needed) and walkable None, shown as "?"
            return {m: (set(n.npc_id for n in self.d.npcs.get(m, [])
                             if open_class(self.d, n, self.d.reach(n)[0]) == "open"), None, {})
                    for m in self.d.enabled}

    def count_width(self, labels):
        """(menu ui5) The label column of a list of groups: the widest label, at most 26 cells."""
        return min(max([self.w(x) for x in labels] or [8]), 26)

    def count_head(self, lw):
        """(menu ui5) The column header written once over the group rows: "walkable / open" over the numbers."""
        return (" " * (lw + len(self.COL_GAP)) + self.T("count_head_walk") + self.T("count_slash")
                + self.T("count_head_open"))

    def _count_line(self, label, npcs, ws, lw=26):
        if npcs and self.d.is_browse(npcs[0].map_id):
            # (menu ui6) a browse-only city: how many NPCs, nothing open
            return (self.fit(label, lw) + self.COL_GAP + self.T("count_browse", n=len(npcs))).rstrip()
        # (menu ui2) open NPCs of the group and how many of them the menu walks to today (the --report line
        # report_tally_menu_goal); the not-open ones apart
        op = [n for n in npcs if n.npc_id in ws.get(n.map_id, (set(), set()))[0]]
        # (menu ui2b) "?" when the runs could not be read (_walk_ids gave walkable None)
        # (menu int6, M15) walkable = the list's own status word 'walkable' (Menu.status: one function for both)
        walk = ("?" if any(ws[n.map_id][1] is None for n in op)
                else sum(1 for n in op if self.status(n, ws)[0] == "status_ok"))
        shut = len(npcs) - len(op)
        # (menu ui5) one short row: label, walkable / open under the header, the not-open ones in brackets
        cell = (str(walk).rjust(self.w(self.T("count_head_walk"))) + self.T("count_slash")
                + str(len(op)).ljust(self.w(self.T("count_head_open"))))
        s = self.fit(label, lw) + self.COL_GAP + cell
        if shut:
            s += self.COL_GAP + self.T("count_shut", shut=shut)
        return s.rstrip()

    def district_menu(self, m):
        city = self.d.map_name(m)
        groups = []
        known = set()
        pool = self.d.city_npcs(m)
        for r in self.d.districts.get(m, []):
            key = r.get("key", "").strip()
            known.add(key)
            members = [n for n in pool if self.d.list_district(n) == key]
            if members:
                label = self.d.district_label(m, key)
                groups.append((label, key, members))
        rest = [n for n in pool if self.d.list_district(n) not in known]
        if rest:
            groups.append((self.T("district_none"), "", rest))
        # (menu ui6) the order of district_order_<map>.txt; the character's district (position read) is marked and
        # the cursor starts on it
        groups = self.d.ordered_groups(m, groups)
        travel = self.d.travel_entries(m)
        if travel:
            # (travel, 2026-12-02) the routes out of the city: one group, always first (not NPCs; no counts)
            groups = [(self.T("travel_group"), TRAVEL_GROUP_KEY, travel)] + groups

        def where():
            # (menu int7c, item 4) looked at again every time the page is drawn: a walk of this menu in between moved
            # the character (self.here then holds the walk's end, or nothing known)
            here_ = self.here_in(m)
            hk_ = (self.here or {}).get("district", "") if here_ else ""
            # (menu ui6b) in the city but in no named district (the header says "position not known"): the row of
            # that name (key nopos), else the row of NPCs with no known district (key ''), is the one marked
            mk_ = hk_ if hk_ else (None if not here_ else next((k for k in ("nopos", "") if any(g[1] == k
                                                                                             for g in groups)), None))
            return here_, hk_, mk_

        def outside():
            # (travel) the position read puts the character on the start map of one of this city's routes (outside it)
            return [e for c, e in self.travel_here() if c == m] if travel else []
        here, hk, mk = where()
        cur = 0
        for i, g in enumerate(groups):
            if mk is not None and g[1] == mk:
                cur = i
        if outside():
            cur = 0                 # (travel) the group of the route back
        browse = self.d.is_browse(m)
        while True:
            here, hk, mk = where()
            out_ = outside()
            ws = self._walk_ids()
            lw = self.count_width([g[0] for g in groups])
            items = []
            for g in groups:
                if g[1] == TRAVEL_GROUP_KEY:
                    s = (self.fit(g[0], lw) + self.COL_GAP + self.T("travel_count", n=len(g[2]))).rstrip()
                    items.append(s + self.T("travel_here_mark") if out_ else s)
                    continue
                s = self._count_line(g[0], g[2], ws, lw)
                items.append(s + self.T("here_mark") if (mk is not None and g[1] == mk) else s)
            head = [self.crumb(city, self.T("item_by_district"))]
            if here:
                head.append(self.T("pos_district", district=self.d.district_label(m, hk) if hk
                                   else self.T("pos_district_unknown")))
            elif out_:
                head.append(self.T("travel_here_line", map=self.map_text(self.here.get("map")), route=out_[0].name,
                                   city=city))
            if m in getattr(self.d, "targets_bad", ()):
                head.append(self.T("targets_bad", file="targets.tsv"))   # (menu int8, F18) the not-open count's reason
            r = self.choose(head, items, allow_search=True, initial=cur,
                            colhead=None if browse else self.count_head(lw))
            if r[0] == "back":
                return
            if r[0] == "search":
                self.search(m, [city], r[1])
                continue
            cur = r[1]
            label, key, members = groups[r[1]]
            if key == TRAVEL_GROUP_KEY:
                self.travel_list(m, [city, label], members)
                continue
            self.npc_list(m, [city, label], members)

    def category_menu(self, m, parent, crumbs):
        city = self.d.map_name(m)
        pool = self.d.city_npcs(m)
        if parent:
            prow = [c for c in self.d.categories if c.get("key", "").strip() == parent]
            if prow:
                pool = [n for n in pool if self.d.in_cat(n, prow[0])]
        rows = self.d.cat_children(parent, m)
        groups = []
        covered = set()
        for c in rows:
            members = [n for n in pool if self.d.in_cat(n, c)]
            if members:
                groups.append((c, members))
                covered.update(id(n) for n in members)
        if parent:
            rest = [n for n in pool if id(n) not in covered]
            if rest and groups:
                groups.append((None, rest))
        cur = 0
        while True:
            items = []
            ws = self._walk_ids()
            labels = [((c.get("label_zh", "").strip() or c.get("key", "")) if c else self.T("cat_other"))
                      for c, members in groups]
            lw = self.count_width(labels)
            for label, (c, members) in zip(labels, groups):
                items.append(self._count_line(label, members, ws, lw))
            r = self.choose([self.crumb(*crumbs)], items, allow_search=True, initial=cur,
                            colhead=None if self.d.is_browse(m) else self.count_head(lw))
            if r[0] == "back":
                return
            if r[0] == "search":
                self.search(m, [city], r[1])
                continue
            cur = r[1]
            c, members = groups[r[1]]
            label = (c.get("label_zh", "").strip() or c.get("key", "")) if c else self.T("cat_other")
            if c is not None and self.d.cat_children(c.get("key", "").strip()):
                self.category_menu(m, c.get("key", "").strip(), crumbs + [label])
            elif m in (1453, 1455) and c is not None and c.get("key") == "quest":
                self.npc_list(m, crumbs + [label], members, by_quests=True)
            else:
                self.npc_list(m, crumbs + [label], members)

    def search(self, m, crumbs, text):
        """A search page on top of the page it was started from. (menu int7c, item 3) A new search typed on the search
        page REPLACES that page (at most one search page in the back stack): back from it returns to the page the
        first search was started from. A new search with no hit keeps the search page shown (with the message)."""
        found = self._search_hits(m, text)
        if found is None:
            return
        while True:
            label, hits = found
            r = self.npc_list(m, crumbs + [self.T("search_crumb", text=label)], hits, search_page=True)
            if r is None:
                return
            nxt = self._search_hits(m, r[1])
            if nxt is not None:
                found = nxt

    def _search_hits(self, m, text):
        """(text, hits) of one search of city m, or None (nothing typed, only punctuation, no hit: self.flash says so).
        (menu int7c, item 3: split out of search, the rules unchanged)"""
        if not text:
            # (menu int6, M28) a walk finishing in the background is collected while the prompt waits
            text = self._read_line(self.T("prompt_search") + " ").strip()
        if not text:
            return None
        q = norm_name(text)
        if not q:
            # only punctuation: it would match every NPC
            self.flash = self.T("msg_search_empty", text=text)
            return None
        hits =[n for n in self.d.city_npcs(m) if q in n.search or q == n.npc_id]
        if not hits:
            self.flash = self.T("msg_search_none", text=text)      # (menu int6, M27) no empty list page
            return None
        return text, hits

    def _read_line(self, prompt):
        """(menu int6, M28) keys.read_line, polling a walk of this menu that finishes in the background about every
        half second while the line is typed (its row, the lock and menu_bg_walk.json released without waiting for the
        Enter). Key sources without read_line_poll: the plain read."""
        f = getattr(self.keys, "read_line_poll", None)
        if f is not None and getattr(self, "_bg_walk", None) is not None and getattr(self, "_row_sink", None) is None:
            return f(prompt, self.out, self._bg_poll)
        return self.keys.read_line(prompt, self.out)

    def npc_list(self, m, crumbs, npcs, search_page=False, by_quests=False):
        """An NPC list; back returns None. (menu int7c, item 3) search_page: this list is a search result: a new search
        typed here is returned to search() as ('search', text) (it replaces this page) instead of opening a page on
        top of it."""
        cur = 0
        room = self.list_room(len(npcs))
        count_label = self.T("col_quest_count") if by_quests else ""
        count_width = self.w(count_label)
        show_count = by_quests and (not room or room > 20 + count_width + len(self.COL_GAP))
        if show_count and room:
            room -= count_width + len(self.COL_GAP)
        widths = self.col_widths(npcs, room)
        colhead = self.col_head(widths) if npcs else None
        if show_count and colhead:
            colhead = count_label + self.COL_GAP + colhead
        rows = None
        while True:
            # (menu ui6) rows by class with a heading line per class (list_rows), columns name / title / roles /
            # status (+ tags) under a column header; the walk state is read again each time the list is drawn.
            # The order is fixed when the list opens (a walk in between changes a row's word, not its place).
            ws = self._walk_ids()
            if rows is None:
                rows = self.list_rows(npcs, ws, by_quests=by_quests)
            items = [(r[1] if r[0] == "head" else self.npc_label(r[1], widths, ws)) for r in rows]
            if show_count:
                for i, (kind, n) in enumerate(rows):
                    if kind == "npc":
                        items[i] = str(n.quest_count).rjust(count_width) + self.COL_GAP + items[i]
            heads = set(i for i, r in enumerate(rows) if r[0] == "head")
            head = [self.crumb(*crumbs)]
            # (menu b8) not-runnable NPCs: grey rows and one more legend line (only on a list that has one)
            grey = set(i for i, r in enumerate(rows) if r[0] == "npc" and self.d.not_runnable(r[1]))
            kw = {}
            if grey and getattr(self.d, "notes_bad", False):
                # (int8 fix round 1, review note 2) the rows are grey because the notes cannot be read: say that
                head.append(self.T("notes_bad", file=NOTES_FILE))
                kw["grey"] = grey
            elif grey:
                head.append(self.T("list_legend_notrun"))
                kw["grey"] = grey
            if heads:
                kw["heads"] = heads
            r = self.choose(head, items, allow_search=True, initial=cur, colhead=colhead, **kw)
            if r[0] == "back":
                return None
            if r[0] == "search":
                if search_page:
                    return r
                self.search(m, crumbs[:1], r[1])
                continue
            cur = r[1]
            # (int8 fix round 2, S1) the keyword only on a search page (the call of every other list is unchanged)
            if search_page:
                rd = self.npc_detail(rows[r[1]][1], crumbs, search_page=True)
            else:
                rd = self.npc_detail(rows[r[1]][1], crumbs)
            if rd is not None and rd[0] == "search":
                # (int8 fix round 2, S1) a search typed on the page of an NPC of this search result: it replaces this
                # search page (search() shows the new result; back returns to where the first search was typed)
                return rd

    # ------------------------------------------------------------ (travel, 2026-12-02) the routes out of the city
    def travel_here(self):
        """(travel) [(city map, route)] of the routes that start on the map the position read put the character on, when
        that map is no city of the menu (Elwynn Forest: the way back from Goldshire); [] otherwise. Reads nothing."""
        h = self.here or {}
        if h.get("state") != "elsewhere":
            return []
        return self.d.travel_from(h.get("map"))

    def travel_list(self, m, crumbs, entries):
        """(travel) The routes of the group in the order of travel_<map>.tsv; a pick opens the route's page. On a route's
        start map outside the city (the position read): that route is marked and the cursor starts on it."""
        out0 = [e for c, e in self.travel_here() if c == m]
        cur = entries.index(out0[0]) if out0 and out0[0] in entries else 0
        while True:
            out_ = [e for c, e in self.travel_here() if c == m]
            items = [e.name + (self.T("travel_here_mark") if e in out_ else "") for e in entries]
            head = [self.crumb(*crumbs)]
            if out_:
                head.append(self.T("travel_here_line", map=self.map_text(self.here.get("map")), route=out_[0].name,
                                   city=self.d.map_name(m)))
            r = self.choose(head, items, initial=cur)
            if r[0] == "back":
                return
            if r[0] != "pick":
                continue
            cur = r[1]
            self.travel_detail(entries[r[1]], crumbs)

    def travel_detail(self, t, crumbs):
        """(travel) The page of one route: the top line, its plain line (what it does, where it ends, about how long) and
        one entry, start: Enter opens its confirmation screen (confirm_and_run: the gate of every start; there Enter after
        the quiet window starts it), as entry 1 of an NPC's page. A refused route says why and starts nothing; the back
        keys go back. After a route that ended in another city of the menu (the tram: Ironforge): GotoCity (the home
        screen opens that city's page next)."""
        while True:
            head = [self.crumb(*(list(crumbs) + [t.name]))]
            if t.line:
                head.append(t.line)
            bt = self.busy_page_text()
            if bt:
                head.append(self.T("warn_prefix") + self.T("busy_page", who=bt))
            ref = self.refusal(t, TRAVEL_ACTION)
            label = self.T("action_refused", action=self.T("travel_go"), why=ref) if ref else self.T("travel_go")
            r = self.choose(head, [label], initial=0)
            if r[0] == "back":
                return
            if r[0] != "pick":
                continue
            if ref:
                self.flash = self.T("msg_refused", why=ref)
                continue
            self._travel_now = t
            self._travel_goto = None
            try:
                self.confirm_and_run(t, TRAVEL_ACTION)
            finally:
                self._travel_now = None
            goto, self._travel_goto = getattr(self, "_travel_goto", None), None
            if goto is not None:
                raise GotoCity(goto)

    def travel_refusal(self, t):
        """(travel) Why this route cannot start ('' when it can): its script must be a plain relative path inside
        wowhelper/ (hand_script_path, the rule of the recorded routes) and exist. Reads no NPC data."""
        if self.paths is None:
            return ""
        sp = hand_script_path(self.paths.wowhelper, t.script)
        if sp is None or (t.key == "darkshore" and not t.darkshore_boat()):
            return self.T("travel_refuse_badscript", file=t.script)
        if not os.path.isfile(sp):
            return self.T("travel_refuse_noscript", file=t.script)
        return ""

    def build_travel_command(self, t, stamp):
        """(travel) (launch command, shown command, log name): bash -c TRAVEL_WRAP navmenu-travel <script> <key> (the
        script's output between the 'start' and 'exit=' lines of logs/nav2/menu_travel_<key>_<stamp>.txt); the shown
        command (the dry run, the runs row) is bash <script>."""
        log = "menu_%s_%s_%s.txt" % (TRAVEL_ACTION, t.key, stamp)
        sp = hand_script_path(self.paths.wowhelper, t.script) or os.path.join(self.paths.wowhelper, "-invalid-")
        if t.darkshore_boat():
            cmd = [sys.executable, "-B", sp, "--bash", self.paths.bash]
            return cmd, list(cmd), log
        if t.ironforge_tram():
            # Start as the menu's direct child so the driver can verify the mutex owner's PID.
            cmd = [sys.executable, "-B", sp, "--catalog", self.d.ironforge_catalog, "--bash", self.paths.bash]
            return cmd, list(cmd), log
        show = [self.paths.bash, to_posix(sp)]
        cmd = [self.paths.bash, "-c", TRAVEL_WRAP, "navmenu-travel", to_posix(sp), t.key]
        return cmd, show, log

    def travel_head(self, t, confirmed=False, extra=()):
        """(travel) The top of a route's confirmation screen (confirm_head's place for a route): the top line, the route's
        plain line, the retry lead, the way out of the last stand, the place warning, extra lines, the tram's abort note."""
        if extra:
            self._confirm_extra = list(extra)
        if self.clear:
            self.out("\x1b[2J\x1b[H")
        else:
            self.line("")
            self.line("=" * 60)
        self.line(self.crumb(self.d.map_name(t.map_id), self.T("travel_group"), t.name, self.T("confirm_crumb"))
                  + "  " + (self.T("confirm_title_live") if self.live else self.T("confirm_title_dry")))
        if t.line:
            self.line(t.line)
        self.map_load_notice(t, TRAVEL_ACTION)
        if confirmed:
            self.line(self.T("retry_lead"))
        sp = getattr(self, "_stay_plan", None)
        if sp:
            self.line(self.T("stay_out_line_joined" if sp.get("joined") else "stay_out_line", name=sp["name"],
                             secs=sp["secs"]))
        pw = getattr(self, "_place_warn", "")
        if pw:
            self.line(self.T("warn_prefix") + pw)
        for ln in extra:
            self.line(ln)
        ak = "travel_abort_" + t.key
        if self.live and self.T.has(ak):
            self.line(self.T("warn_prefix") + self.T(ak))

    def confirm_travel(self, t, confirmed=False):
        """(travel) The confirmation of a route (reached from _confirm_once after the strip read, the stay and place
        checks and the stop note): its screen, then the confirmation key (read_confirm: keys typed before are discarded,
        Enter / y after the quiet window starts it); dry: the command shown and one dry row; live: run_travel."""
        stamp = datetime.datetime.fromtimestamp(self.clock()).strftime("%m%d_%H%M%S")
        cmd, show, log = self.build_travel_command(t, stamp)
        self.travel_head(t, confirmed)
        for wv in self.warnings(t, TRAVEL_ACTION):
            self.line(self.T("warn_prefix") + wv)
        if self.live:
            self.line(self.reminder_text())
        go = True if confirmed else self.read_confirm()
        if not go:
            return None
        if not self.live:
            return self.run_dry(t, TRAVEL_ACTION, show, log)
        return self.run_travel(t, cmd, show, log)

    def _announce_order(self, proc, verbose_log=None):
        # The child already exists. The first display error cannot abandon it.
        # Pass a real interrupt on to the regular cancellable watch and its
        # normal confirmation gate, scoped to this exact launcher.
        try:
            self.line(self.T("live_started_plain") if verbose_log is None
                      else self.T("live_started", log=verbose_log))
        except KeyboardInterrupt:
            self._start_interrupt = proc
        except Exception:
            pass

    def _begin_route_output(self):
        # Only after a launcher exists. The owner retains all polling, reads,
        # prompts, flags, result parsing, file writes and mutex releases.
        if self.live and getattr(self, "_walk_output", None) is None:
            try:
                self._walk_output = WalkOutput(self)
                return self._walk_output
            except RuntimeError:
                pass
        return None

    def _end_route_output(self, screen):
        # A rejected or failed start never created an output worker.
        if screen is not None and getattr(self, "_walk_output", None) is screen:
            self._walk_output = None
            screen.finish(self)

    def run_travel(self, t, cmd, show, log):
        """(travel) The live start of a route: the gate of every start (_live_gate: the latch, a stop note, nav_stop.flag,
        the STOP files, the pre-flight with its busy wait, the lock), then _travel_core under the lock. BARWATCH_STOP
        (the scripts hold it while they walk) is released, and the lock and the marks go, before the result screen
        waits for its key (run_hand's rule). Returns the row, or None when nothing ran."""
        lock = self._live_gate(t)
        if lock is None:
            return None
        res = {"keep": False}
        released = []

        def release():
            if not released:
                released.append(1)
                if self._bw_keep_for_start(res):
                    return
                self.release_barwatch(self._quiet_say(), keep=bool(res.get("keep")))
        try:
            row = self._travel_core(t, cmd, show, log, lock, res)
            if row is None:
                return None
            release()
            self._action_ended(lock, res)
            self._end_route_output(res.pop("screen", None))
            self.keys.drain()
            self._end_of_action(t, None)    # the latch question when a capture gap left it; no retry line, no m
            return row
        finally:
            release()
            if not res.get("keep"):
                self._walk_now_done()
                self._stop_file_done()
            if not res.get("keep") and self._lock_pid(lock) == os.getpid():
                self._unlock_file(lock)
            self._end_route_output(res.pop("screen", None))

    def _travel_core(self, t, cmd, show, log, lock, res):
        """(travel) Under the menu lock: start the route's script (MENU_LIVE_PID = this menu's pid: the lock is this menu's;
        the walking program of a script's go lowers its own priority after its final result, as the menu's early go),
        watch it (Ctrl+C immediately sets nav_stop.flag and data/nav/STOP), judge its end line
        (parse_travel_end), write one 'travel' row and show the result screen. Returns the row, or None when the script
        could not be started (the lock, the marks and a carried BARWATCH_STOP released, the key waited for)."""
        logpath = os.path.join(self.paths.logs, log)
        t_start = self._now_text()
        t0 = self.clock()
        env = self._env(dict(ui6e_prio_env(), NAVDRIVE_MENU_HANDOFF="1",
                             **{TRAVEL_PID_ENV: str(os.getpid())}))
        if (t.ironforge_tram() or t.darkshore_boat()) and not self._bw_down(self._quiet_say()):
            self.flash = self.T("winclose_bw_what")
            return None
        try:
            self._walk_now(t, TRAVEL_ACTION, log, bw=True)
            proc = self.launcher.start(cmd, logpath, self.paths.wowhelper, env)
        except OSError as e:
            self.line(self.T("live_start_failed", err=e))
            self._release(lock, None)
            self._walk_now_done()
            self._bw_release_carry()
            self.keys.drain()
            self.wait_key(self.back_prompt())
            return None
        res["keep"] = True
        res["screen"] = self._begin_route_output()
        self._announce_order(proc)
        kind = "darkshore" if t.darkshore_boat() else TRAVEL_ACTION
        rc, aborted = self.watch(proc, logpath, t0, script={"names": [t.name], "kind": kind})
        res["keep"] = proc.poll() is None
        output = self._read(logpath)
        end = parse_travel_end(output, rc)
        if t.darkshore_boat():
            verify_boat_end(end, output, rc, aborted)
        if t.ironforge_tram():
            import ironforge_tram
            lines = output.splitlines()
            if "IRONFORGE_TRAM_STAGED" in lines:
                self.window_left_drop()
            if end["kind"] == "stopped":
                # A HUD read before the portal cannot locate a character after boarding.
                end.update(map=None, pos="")
                if end["key"] == "trnocar":
                    end["key"] = "trifnocar"
            marker = next((ln for ln in reversed(lines) if ln.startswith("TRAVEL_END ")), "")
            if end["kind"] == "arrived" and (rc != 0 or aborted or
                    marker != "TRAVEL_END code=0 why=arrived pos=%s map=1453" % end["pos"]
                    or not ironforge_tram.at_exit(end.get("map"), end["pos"])):
                end.update(kind="stopped", key="trswexit", why="unverified_exit", map=None, pos="")
        reason = "%s | %s" % (end["key"] or end["why"], end["raw"])
        if getattr(self, "_owner_stopped", False):
            reason = "owner stopped (Ctrl+C) | " + reason
        row = {"t_start": t_start, "t_end": self._now_text(), "map_id": t.map_id, "npc_id": t.npc_id,
               "action": TRAVEL_ACTION, "command": subprocess.list2cmdline(show), "log_name": log,
               "navgo_exit": "" if rc is None else rc, "driver_exit": "", "verdict": end["kind"], "hard_stop": "",
               "reason": reason[:200], "seconds": int(self.clock() - t0), "walked_yd": ""}
        append_tsv(self.paths.runs_file(False), RUN_COLUMNS, row)
        self.line("")
        self.travel_result(t, end, rc, logpath)
        self.d.reload_targets()
        return row

    def travel_result(self, t, end, rc, logpath):
        """(travel) The result screen of a route in plain words: arrived (where, the seconds from the confirming key),
        refused (the character did not move: what happened, what to do) or stopped (what happened, what to do), the
        owner's Ctrl+C, where the character is now (travel_place), then the program's own words (the line that says why,
        the end line, the position, the exit code and the log). An arrival in another city of the menu (the tram:
        Ironforge) makes that city's page the next screen (self._travel_goto)."""
        secs = self.action_secs()
        kind, key = end["kind"], end["key"]
        em = end.get("map") if end.get("map") is not None else (t.end_map if kind == "arrived" else None)
        if kind == "arrived":
            self.line(self.T("travel_res_arrived", name=t.name, where=self.map_text(em), secs=secs))
        elif kind == "refused":
            self.line(self.T("travel_res_refused", name=t.name))
        else:
            self.line(self.T("travel_res_stopped", name=t.name, secs=secs))
        self._plain_last = key or None
        if kind != "arrived":
            kw = {"name": t.name, "need": self.map_text(t.need_map)}
            lines = self.travel_need_lines(t) if key == "trneed" else \
                (self.plain_head(key or "unknown", end.get("raw") or "", **kw) or
                 self.plain_head("unknown", end.get("raw") or "", **kw))
            for ln in lines:
                self.line(ln)
        if getattr(self, "_owner_stopped", False):
            self.line(self.T("travel_owner_stopped"))
        pl = self.travel_place(t, end, em)
        if pl:
            self.line(pl)
        rest = list(end.get("before") or [])
        if end.get("pos"):
            rest.append(self.T("raw_pos", pos=end["pos"]))
        rest.append(self.T("raw_script_end", rc="" if rc is None else rc, log=logpath))
        for ln in self.raw_short_lines(end.get("raw") or "", rest):
            self.line(ln)
        cities = [m for m in self.d.enabled if self.d.npcs.get(m)] + \
            [m for m in self.d.browse if self.d.browse_npcs.get(m)]
        if kind == "arrived" and em is not None and em != t.map_id and em in cities:
            self._travel_goto = em

    def travel_place(self, t, end, em):
        """(travel) One line, where the character is after the route (em: the map of the script's last position, an
        arrived route's end map without one), and the position the pages show next: on the route's own city its
        district (place_words_line: the NPC next to it, else the district); another city of the menu (Ironforge) that
        city; a route's start map outside the cities (Elwynn Forest) the note of that route; the tram's own map (0) or
        nothing known: nothing marked. A refused route did not move the character: the position before it, no line."""
        if end["kind"] == "refused":
            hb = getattr(self, "_here_before", None)
            if hb is not None:
                self.here = hb
            return ""
        xy = _xy(end.get("pos") or "")
        if em is None:
            self._here_moved()
            return self.T("place_unknown")
        if em == 0:
            self._here_moved()
            return self.T("travel_place_tram")
        if em == t.map_id and xy is not None:
            self._here_after(em, xy)
            return self.place_words_line(t, end["pos"])
        if em in self.d.enabled + self.d.browse and self.d.city_npcs(em):
            if xy is not None:
                self._here_after(em, xy)
            else:
                self.here = {"state": "city", "map": em, "district": ""}
            return self.T("place_now", where=self.map_text(em))
        self.here = {"state": "elsewhere", "map": em, "district": ""}
        return self.T("place_now", where=self.map_text(em))

    # ------------------------------------------------------------ detail
    def _use_python_supervisor(self):
        """(Phase 2 dual-track) Use pure-Python nav_supervisor.py instead of bash navgo_wait.sh."""
        ev = os.environ.get("NAVMENU_SUPERVISOR", "").strip().lower()
        if ev in ("python", "py", "1", "true", "on"):
            return True
        if ev in ("bash", "legacy", "0", "false", "off"):
            return False
        cfg = getattr(self.d, "config", {}) if getattr(self, "d", None) is not None else {}
        return bool(isinstance(cfg, dict) and cfg.get("python_supervisor", False))

    def _driver_launcher_cmd(self, log, args):
        """Build either nav_supervisor.py (Python) or bash navgo_wait.sh (legacy) driver command."""
        if self._use_python_supervisor():
            sup = os.path.join(self.paths.wowhelper, "nav_supervisor.py")
            if os.path.isfile(sup):
                return [sys.executable, "-B", sup, log] + list(args)
        return [self.paths.bash, to_posix(os.path.join(self.paths.wowhelper, "navgo_wait.sh")), log] + list(args)

    def build_command(self, n, action, stamp):
        if action == "ironforge_walk":
            return self.ironforge_command("--npc", n.npc_id), "menu_if_%s_%s.txt" % (n.npc_id, stamp)
        stand = self.d.stand(n)
        self._keep_cmd = False
        if action == "visit":
            log = "menu_visit_%s_%s.txt" % (n.npc_id, stamp)
            args = ["visit", n.npc_id, "--shot"]
            if getattr(self, "_plain_on", False) and self.keep_env("visit", n):
                args.append(KEEP_DRIVER_WORD)       # (stay_window, B3) the owner's start: his window stays open
                self._keep_cmd = True
        else:
            log = "menu_go_%s_%s.txt" % (n.npc_id, stamp)
            args = ["go", stand[0], stand[1], "--shot"]
        if getattr(self, "_named_start", None) is not None and action in ("visit", "go"):
            args += [NAMED_OPT, n.npc_id]       # (avoid_named) his keep-away area is open for this one walk
        cmd = self._driver_launcher_cmd(log, args)
        return cmd, log

    def build_hand_commands(self, n, stamp):
        """(menu b3) A hand route: (go command, go log, script command, script
        log). The go is the same navgo_wait.sh 'go' as action B, to the
        route's start point; the script's output goes to the script log."""
        r = self.d.hand_route(n)
        go_log = "menu_handgo_%s_%s.txt" % (n.npc_id, stamp)
        go_cmd = self._driver_launcher_cmd(go_log, ["go", r["start_x"], r["start_y"], "--shot"])
        hand_log = "menu_hand_%s_%s.txt" % (n.npc_id, stamp)
        # (review) only a path inside wowhelper/; refusal() refuses the action before this is run
        sp = hand_script_path(self.paths.wowhelper, r["script"]) or os.path.join(self.paths.wowhelper, "-invalid-")
        hand_cmd = [self.paths.bash, to_posix(sp)]
        # Keep the five-person catalogue and the round's exclusion unchanged.
        if jennea(n) and (not self.live or getattr(self, "_plain_on", False)):
            sp = hand_script_path(self.paths.wowhelper, JENNEA_SCRIPT)
            origin = "inside" if jennea_inside(n, getattr(self, "_life", None)) else "street"
            hand_cmd = [self.paths.bash, to_posix(sp), origin]
        return go_cmd, go_log, hand_cmd, hand_log

    # ------------------------------------------------------------ (avoid_named, 2026-11-28) entry by name
    def _avoid_shapes(self, map_id):
        """The keep-away areas of nogo.tsv of map_id (read_avoid_nogo), kept until the file changes."""
        p = os.path.join(self.paths.nav, str(map_id), "nogo.tsv")
        try:
            mt = os.path.getmtime(p)
        except OSError:
            mt = None
        c = self.__dict__.setdefault("_avoid_cache", {})
        hit = c.get(map_id)
        if hit is not None and hit[0] == mt:
            return hit[1]
        sh = read_avoid_nogo(p) if mt is not None else []
        c[map_id] = (mt, sh)
        return sh

    def named_avoid(self, n):
        """(avoid_named; the account owner's decision of 2026-11-28 15:05, "2") The keep-away area (nogo.tsv
        avoid) whose shape holds this NPC's point, when the NPC is one the owner may pick by name: the
        interactive menu only (Menu.run sets named_pick_ok; the rounds, --report and the counts never do), map of
        the launcher, not browse-only, not held back, not not-runnable, targets.tsv state avoid_area or (any
        other state) his point inside such an area.
        None otherwise (the NPC then keeps today's words and refusals). Never raises."""
        try:
            if not getattr(self, "named_pick_ok", False) or self.paths is None:
                return None
            if n.map_id not in LAUNCHER_MAPS or self.d.is_browse(n.map_id) or n.x is None or n.y is None:
                return None
            if self.d.held(n) or self.d.not_runnable(n):
                return None
            cls = self.d.reach(n)[0]
            if cls not in ("blocked",) + STARTABLE_CLASSES:
                return None
            row = self.d.reach(n)[1]
            st = (row.get("state", "") if row else "").strip()
            if cls == "blocked" and st != "avoid_area":
                return None             # skip / event: today's refusal
            return start_nogo_hit(self._avoid_shapes(n.map_id), (n.x, n.y))
        except Exception:       # noqa - no entry by name on an error
            return None

    def _file_has(self, path, mark):
        """True when the file at path holds the text mark (read once per file version). Never raises."""
        try:
            mt = os.path.getmtime(path)
        except OSError:
            return False
        c = self.__dict__.setdefault("_mark_cache", {})
        key = (path, mark)
        hit = c.get(key)
        if hit is not None and hit[0] == mt:
            return hit[1]
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                got = mark in f.read()
        except OSError:
            got = False
        c[key] = (mt, got)
        return got

    def named_ready(self, action):
        """(avoid_named) True when the other half of an entry by name is installed: for visit / go the walking program
        (navdrive.py knows --named-entry), for mesh the 3D map planner and hand_1126/meshgo.sh. The menu never offers a
        start whose other half is missing."""
        w = self.paths.wowhelper
        if action in ("visit", "go"):
            return self._file_has(os.path.join(w, "navdrive.py"), NAMED_MARK_DRIVER)
        if action == "mesh":
            try:
                planner = self.d.mesh_files()[1]
            except Exception:       # noqa
                return False
            return self._file_has(planner, NAMED_MARK_MESHNAV) and \
                self._file_has(os.path.join(w, *MESHGO_SCRIPT.split("/")), NAMED_MARK_MESHGO)
        return False

    def named_start_ok(self, n, action):
        """(avoid_named) The keep-away area when this action of this NPC may be started by name now, else None."""
        if action not in NAMED_ACTIONS:
            return None
        sh = self.named_avoid(n)
        if sh is None or not self.named_ready(action):
            return None
        return sh

    def named_driver_stand(self, n):
        """(avoid_named fix round 1, F1) The walking program's own proven stand of this NPC: (x, y) of targets.tsv's
        stand point when his last result there is a window and the point lies within NAMED_STAND_YD of his point, else
        None. Data only (targets.tsv as the menu has read it). Never raises."""
        try:
            if n.x is None or n.y is None:
                return None
            row = self.d.reach(n)[1]
            if not row or (row.get("last_result", "") or "").strip() != "window":
                return None
            st = self.d.stand(n)
            if not st:
                return None
            xy = (float(st[0]), float(st[1]))
            if yd_between(xy, (n.x, n.y)) > NAMED_STAND_YD:
                return None
            return xy
        except Exception:       # noqa - no proven stand on an error
            return None

    def named_near_words(self, n):
        """(avoid_named fix round 1, F1) The words {near} of the named_noreach_* refusals: the NPC of pocket_near_npc
        (same district, walkable, not a walker, not a pocket) that lies outside every keep-away area, by name and
        yards, else 'another NPC of the same district outside the area'."""
        got = self.pocket_near_npc(n, outside_avoid=True)
        if got:
            return self.T("named_near_named", other=got[1].name, d2="%d" % int(round(got[0])))
        try:
            dist = self.d.district_label(n.map_id, n.district)
        except Exception:       # noqa
            dist = ""
        return self.T("named_near_any", district=dist or "-")

    def named_noreach_text(self, n, unknown=False):
        """(avoid_named fix round 1, F1) Why the walking program is not started by name for this NPC (it has no proven
        stand of his: named_driver_stand) and what the owner can do: unknown (the fresh strip read gave no position):
        named_noreach_unknown; the latest strip read puts him beyond mesh_here_max: named_noreach_far; else (within
        the limit, or no read yet): named_noreach_mesh (entry 1 uses the 3D map from within the limit)."""
        lim = int(self.mesh_here_max())
        near = self.named_near_words(n)
        if unknown:
            return self.T("named_noreach_unknown", max=lim, near=near)
        try:
            yd = self.mesh_here_yd(n)
        except Exception:       # noqa
            yd = None
        if yd is not None and yd > lim:
            return self.T("named_noreach_far", yd=int(round(yd)), max=lim, near=near)
        return self.T("named_noreach_mesh", max=lim, near=near)

    def named_area_words(self, n, sh):
        """(avoid_named) (the area in words, why it exists): the area's own words of ui_text.tsv (avoid_area_key), else
        the default words."""
        k = avoid_area_key(n.map_id, sh)
        r = int(round(sh["r"])) if sh.get("kind") == "circle" else 0
        area = self.T(k + "_name", name=n.name, r=r) if self.T.has(k + "_name") else \
            self.T("avoidarea_default_name", name=n.name, r=r)
        why = self.T(k + "_why") if self.T.has(k + "_why") else self.T("avoidarea_default_why")
        return area, why

    def named_lines(self, n):
        """(avoid_named) The lines of the confirmation screen of an entry by name (self._named_start)."""
        sh = getattr(self, "_named_start", None)
        if not sh:
            return []
        area, why = self.named_area_words(n, sh)
        out = [self.T("warn_prefix") + self.T("named_lead", name=n.name, area=area),
               self.T("named_why", why=why), self.T("named_enters")]
        nf = getattr(self, "_named_far", None)
        if nf:
            if nf.get("yd") is None:
                out.append(self.T("named_far_unknown", max=nf["max"]))     # (fix round 1, F1) the strip unread
            else:
                out.append(self.T("named_far", yd=nf["yd"], max=nf["max"]))
        return out

    def named_after(self, n):
        """(avoid_named) After a walk started by name: one line, whether the character now stands inside the keep-away
        area (the next start walks out of it first, by the shortest way) or outside, by the end position the result
        screen knew (else the menu's read before the start); unknown: the cautious line."""
        sh = getattr(self, "_named_start", None)
        if not sh:
            return
        xy = None
        le = getattr(self, "_last_end_xy", None)
        if le and str(le[0]) == str(n.map_id):
            xy = le[1]
        if xy is None:
            xy = _xy(self.start_pos_text(n))
        area, _why = self.named_area_words(n, sh)
        if xy is None:
            self.line(self.T("named_after_unknown", area=area))
        elif start_nogo_hit([sh], xy) is not None:
            # (stay_window, B7) after a 3D-map walk that stayed: the next start walks out along the way it came in
            self.line(self.T("named_after_inside_out" if getattr(self, "_named_out", False) else "named_after_inside",
                             area=area))
        else:
            self.line(self.T("named_after_outside", area=area))

    def refusal(self, n, action):
        """Return a text when this action may not be started, else ''."""
        if action == "ironforge_preview":
            return "" if self.ironforge_preview_available(n) else self.T("if_preview_unavailable")
        if action == "ironforge_walk":
            return "" if self.ironforge_walk_available(n) else self.T("if_walk_unavailable")
        if getattr(n, "travel", False):
            return self.travel_refusal(n)       # (travel) a route out of the city: no NPC rule applies
        if self.d.is_browse(n.map_id):
            # (menu ui6) a browse-only city (Ironforge): every action, in every mode, before anything else
            return self.T("refuse_browse", city=self.d.map_name(n.map_id))
        nr = self.notrun_refusal(n)
        if nr:
            # (menu b8) npc_notes.tsv absent / timed: every action (A, B, C, M, S) is refused first
            return nr
        if action == "mesh":
            return self._mesh_refusal(n)
        if action == "seek":
            return self._seek_refusal(n)
        cls, row = self.d.reach(n)
        if n.map_id not in LAUNCHER_MAPS:
            return self.T("refuse_map", city=self.d.map_name(n.map_id))
        if cls == "nodata":
            return self.T("refuse_nodata")
        if cls == "notlisted":
            return self.T("refuse_notlisted")
        named = action in ("visit", "go") and self.named_avoid(n) is not None    # (avoid_named) entry by name
        if named and not self.named_ready(action):
            return self.T("refuse_named_notready")
        if cls not in STARTABLE_CLASSES and not named:
            # blocked words, and any state the menu does not know (whitelist)
            st = (row.get("state", "") if row else "").strip()
            k = "refuse_state_" + st.lower()
            if cls == "blocked" and self.T.has(k):
                return self.T(k)
            return self.T("refuse_blocked", state=st or self.T("state_empty"))
        hk = self.d.held(n)
        if hk:
            return self.T(hk) if self.T.has(hk) else self.T("refuse_held")
        if named and self.named_driver_stand(n) is None:
            # (avoid_named fix round 1, F1) the walking program by name only when its own records hold a stand of his
            # where a window opened: otherwise it would walk into the area, not reach him and leave the character there
            return self.named_noreach_text(n)
        if action == "go" and not self.d.stand(n):
            return self.T("refuse_nostand")
        if action == "hand":
            r = self.d.hand_route(n)
            if not r:
                return self.T("refuse_hand_noroute")
            if fnum(r.get("start_x")) is None or fnum(r.get("start_y")) is None:
                return self.T("refuse_hand_nostart")
            sp = hand_script_path(self.paths.wowhelper, r["script"])
            if sp is None:
                return self.T("refuse_hand_badscript", file=r["script"])
            if not os.path.isfile(sp):
                return self.T("refuse_hand_noscript", file=r["script"])
            # (menu b5) the script talks to every NPC of its group: none of them may be held back
            if jennea(n):
                single = hand_script_path(self.paths.wowhelper, JENNEA_SCRIPT)
                if not single or not os.path.isfile(single):
                    return self.T("refuse_hand_noscript", file=JENNEA_SCRIPT)
                if self.live and not self.keep_on():
                    return self.T("jennea_keep_required")
                return ""
            hold = self.d.config.get("hold_npcs") or {}
            mates = [i for i in self.d.hand_route_ids(r["script"]) if isinstance(hold, dict) and hold.get(i)]
            if mates:
                return self.T("refuse_hand_held_mate", ids=", ".join(mates))
        return ""

    def warnings(self, n, action=None):
        """The warning texts of the confirmation screen (warn_items)."""
        return [t for k, t in self.warn_items(n, action)]

    def event_text(self, code):
        """(menu int6, M26) The Chinese name of an event code of npcs.tsv (event_<code> of ui_text.tsv); a code without
        a row: event_other (never the bare code)."""
        c = (code or "").strip()
        k = "event_" + c
        if c and self.T.has(k):
            return self.T(k)
        return self.T("event_other") if EVENT_CODE_RX.match(c) or not c else c

    def warn_items(self, n, action=None):
        """(menu int6) The warnings as (key, text). M12: the walking program's own record (warn_never / warn_unreach
        / warn_lastfail) only when the way that will run is the walking program (action visit / go; action None = the
        detail page, which skips them anyway) and, for warn_lastfail, only when the menu's own runs do not count him
        reached (--report's rejudging); the reason is said in the line. M05: the latch file in plain words. M26: the
        event name in Chinese. (travel) A route out of the city: the latch file only (no NPC record is read)."""
        if getattr(n, "travel", False):
            return [("warn_blindflag", self.T("warn_blindflag"))] if blind_flag(self.paths) else []
        cls, row = self.d.reach(n)
        out = []
        prog = action in (None, "visit", "go")
        if prog and cls == "never":
            out.append(("warn_never", self.T("warn_never")))
        elif prog and cls == "unreach":
            raw = ((row or {}).get("reason", "") or "") + " " + ((row or {}).get("last_result", "") or "")
            key = plain_reason("unreached", "", raw)
            why = self.T("short_" + key) if key and self.T.has("short_" + key) else ""
            out.append(("warn_unreach", self.T("warn_unreach", why=self.T("title_paren", title=why) if why else "")))
        elif prog and cls == "reached" and row is not None and row.get("reason", "").startswith("revisit_failed"):
            ws = self._walk_ids()
            v = ws.get(n.map_id)
            bucket = ((v[2] if v and len(v) > 2 else {}).get(n.npc_id) or {}).get("bucket", "")
            if bucket != "reached":
                out.append(("warn_lastfail", self.T("warn_lastfail")))
        wk = (self.d.config.get("warn_npcs") or {}).get(n.npc_id) if self.d.own(n) else None
        if navrisk.throne(n):
            wk = "warn_throne_room"
        if wk:
            out.append((wk, self.T(wk)))
        if n.patrol:
            out.append(("warn_patrol", self.T("warn_patrol")))
        if n.event:
            out.append(("warn_event", self.T("warn_event", event=self.event_text(n.event))))
        if n.src in ("ft_fit", "ft_unverified"):
            out.append(("warn_unverified_pos", self.T("warn_unverified_pos")))
        if not n.friendly:
            out.append(("warn_side_unknown", self.T("warn_side_unknown")))
        bf = blind_flag(self.paths)
        if bf:
            # (callers_x25) the round-25 latch file: a live start asks first (_blind_gate, M05); plain words here
            out.append(("warn_blindflag", self.T("warn_blindflag")))
        return out

    # (menu ui5) warnings the status line already says (the reach of the program); the confirmation screen
    # still prints every warning
    DETAIL_SKIP_WARNS = ("warn_never", "warn_unreach", "warn_lastfail")

    def detail_lines(self, n, crumbs):
        """(menu ui5) The trimmed detail page: name and title (the top line, with the way there), district and
        sub-place, roles, quests, the status word (with a short reason unless walkable), an npc_notes.tsv note,
        when he was last reached, warnings, and last the small line with id and English name. No coordinates,
        stand point, list words or counters."""
        d = self.d
        lines = []
        title = self.T("title_paren", title=n.title) if n.title else ""
        lines.append(self.crumb(d.map_name(n.map_id), d.district_label(n.map_id, n.district),
                                n.name + title))
        lines.append(self.T("detail_district", district=d.district_full(n)))
        rt = self.roles_text(n, short=False)
        if rt:
            lines.append(self.T("detail_roles", roles=rt))
        for key, ids in (("detail_starts", n.starts), ("detail_ends", n.ends)):
            if ids:
                # two quest ids can carry the same name (variants): show it once
                allnames = []
                for q in ids:
                    nm = d.quest_name(q)
                    if nm not in allnames:
                        allnames.append(nm)
                names = allnames[:8]
                more = self.T("more_n", n=len(allnames) - 8) if len(allnames) > 8 else ""
                lines.append(self.T(key, quests=self.T("list_sep").join(names) + more))
        ws = self._walk_ids()
        sk, why = self.status(n, ws)
        lines.append(self.T("detail_status_why", word=self.T(sk), why=why) if why
                     else self.T("detail_status", word=self.T(sk)))
        nr = d.note(n)
        if nr:
            # (menu b7) the account owner's note (npc_notes.tsv); (menu int6, M26) a not-runnable one too: the status
            # reason is only the short state now
            # (menu int6, M26) no file paths or program words in the note
            lines.append(self.T("detail_note", state=self.note_label(nr["state"]), date=nr.get("date", "") or "-",
                                note=clean_note(nr.get("note", "")) or "-"))
        nts = self.nothing_to_say(n)
        if nts:
            lines.append(self.T("detail_nothingtosay", why=nts))     # (menu int6, M14)
        if self.mesh_only(n):
            lines.append(self.T("detail_mesh_only"))                  # (menu int6, M17)
        t, lw = self.last_reached_way(n, ws)
        wk = self.LAST_WAY_KEYS.get(lw, "")
        # (menu int8, F07) the way of that reach in words
        lines.append((self.T("detail_last_reached_way", t=t, way=self.T(wk)) if wk else
                      self.T("detail_last_reached", t=t)) if t else self.T("detail_never_reached"))
        for k, wv in self.warn_items(n):
            if k not in self.DETAIL_SKIP_WARNS:
                lines.append(self.T("warn_prefix") + wv)
        bt = getattr(self, "_busy_page", "")
        if bt:
            lines.append(self.T("warn_prefix") + self.T("busy_page", who=bt))     # (menu int6, M18)
        en = n.name_en + ((" (" + n.title_en + ")") if n.title_en else "")
        lines.append(self.T("detail_idline", id=n.npc_id, en=en))
        return lines

    # (menu ui6c, 2026-11-27) the account owner: the detail page shows two entries only, "go (walk there and
    # talk)" and "other"; the ways of walking (today's A / B / C / M / S) moved to the "other" page
    WAY_TEXT = {"hand": "way_hand", "visit": "way_visit", "mesh": "way_mesh", "seek": "way_seek", "go": "way_go",
                "ironforge_preview": "if_preview_action", "ironforge_walk": "if_walk_way"}

    def mesh_only(self, n):
        """(menu int6, M17) True for an NPC the walking program does not list (not listed / no data) whose position is
        verified (not converted from Forever Track) and who belongs to no event: action M may take him (the detail page
        says it is the only way)."""
        if not self.d.own(n) or n.map_id not in LAUNCHER_MAPS or self.d.mesh_missing():
            return False
        cls = self.d.reach(n)[0]
        return cls in ("notlisted", "nodata") and not n.event and n.src not in ("ft_fit", "ft_unverified")             and not self.d.not_runnable(n)

    def mesh_offered(self, n):
        """(menu ui6c) True when today's detail page lists M for this NPC (the launcher map and the 3D map files).
        (travel) Never for a route out of the city (so no screen of its start offers the key m)."""
        if getattr(n, "travel", False):
            return False
        return n.map_id in LAUNCHER_MAPS and not self.d.mesh_missing()

    def seek_offered(self, n):
        """(menu ui6c) True when today's detail page lists S for this NPC (a walker of the launcher map and the
        files of action S)."""
        return n.map_id in LAUNCHER_MAPS and self.is_walker(n) and not self.d.seek_missing()

    def way_candidates(self, n, ws=None, mesh_unknown_ok=True):
        """(menu ui6c) The actions entry 1 (go) tries, in order (data only; each one an entry today's page lists
        for this NPC):
        b. hand: a row in hand_routes.tsv (today's C) and MenuData.route_first (the program has not reached him
           itself: the rule of today's first entry, of --hand-round and of --report);
        c. visit: the program reached him (menu_walk_state bucket 'reached'), or a hand-route NPC the program
           reached itself (route_first false);
        d. mesh: only the 3D map route reached him (bucket 'mesh') and M is offered;
        f. seek: a walker and S is offered (before e: the account owner's rule of 2026-11-26, walkers are sought);
        e. then the hand route (any row), visit (today's A), mesh (when offered).
        Then proof_order (the ways that reached him), and last (walker_first, 2026-12-23) take_turns: after a try that
        did not meet a walking NPC the visit and the search take turns.
        ws: Menu._walk_ids() (read here when None; unreadable runs give no bucket).
        mesh_unknown_ok: (int8 fix round 2, N1) passed to mesh_pref_in_reach (False: the F07 rule needs a known distance)."""
        if ws is None:
            ws = self._walk_ids()
        v = ws.get(n.map_id)
        bucket = ((v[2] if v and len(v) > 2 else {}).get(n.npc_id) or {}).get("bucket", "")
        hr = bool(self.d.hand_route(n))
        first = self.d.route_first(n)
        out = []
        inf = ((v[2] if v and len(v) > 2 else {}).get(n.npc_id) or {})
        f07 = False
        if self.mesh_offered(n) and self.mesh_preferred(n, inf) and self.mesh_pref_in_reach(n, mesh_unknown_ok):
            # (menu int8, F07) the default way failed on another floor (or twice) and the 3D map reached him after it;
            # (int8 fix round 1, review must-fix) only while a start from here passes mesh_here_max
            out.append("mesh")
            f07 = True
        if hr and first:
            out.append("hand")
        if bucket == "reached" or (hr and not first):
            out.append("visit")
        if bucket == "mesh" and self.mesh_offered(n):
            out.append("mesh")
        if self.seek_offered(n):
            out.append("seek")
        if hr:
            out.append("hand")
        out.append("visit")
        if self.mesh_offered(n):
            out.append("mesh")
        seen = []
        for a in out:
            if a not in seen:
                seen.append(a)
        # (stay_window, A1) among the ways that reached him, the best proof first (proof_order); the F07 3D map stays
        # first;
        # the 3D map moves only while a start of it from here may pass mesh_here_max (the F07 rule's own condition)
        frozen = () if ("mesh" in seen and self.mesh_pref_in_reach(n, mesh_unknown_ok)) else ("mesh",)
        # (walker_first, 2026-12-23) after the proof: the visit and the search of a walking NPC take turns
        return self.take_turns(n, inf, self.proof_order(seen, inf, 1 if f07 else 0, frozen))

    def way_proof(self, inf):
        """(stay_window, A1) {way: {'ok_t', 'win', 'fail_after'}} of the ways whose runs rows reached this NPC (walked
        rows
        of menu_walk_state's info 'rows', rejudged, in time order): ok_t = the time of the last row that reached him,
        win
        = that row opened his window (row_window), fail_after = a walked row of the same way after it did not reach him.
        Ways: PROOF_WAYS (visit, hand = hand_route, mesh = mesh_route, seek). Data only."""
        out = {}
        for r in walked_rows((inf or {}).get("rows") or []):
            a = PROOF_WAYS.get(r.get("action", ""))
            if a is None:
                continue
            p = out.setdefault(a, {"ok_t": "", "win": False, "fail_after": False})
            if try_reached(r):
                p.update(ok_t=r.get("t_end", "") or r.get("t_start", "") or "?", win=row_window(r), fail_after=False)
            elif p["ok_t"]:
                p["fail_after"] = True
        return dict((a, p) for a, p in out.items() if p["ok_t"])

    def proof_order(self, seen, inf, fixed=0, frozen=()):
        """(stay_window, A1) way_candidates' list with the ways that reached him (way_proof) reordered in their own
        places
        (the other ways keep theirs; the first `fixed` entries stay): a way whose last try still stands before one whose
        last try failed after its last success; then a way whose last success opened his window before one without; two
        with a window: the more recent first (fix1, F3: among the walking program and a recorded route only; the 3D map
        comes after them in that group); else the list's own order. Last: a walking-program record without a window
        (no_dialogue, silent, selected) never stands before a recorded route or a 3D-map walk that opened his window (it
        moves right behind the last of them). Fewer than two such ways in the list, or no proof: the list unchanged.
        frozen: ways that keep their place (the 3D map when a start of it from here is beyond mesh_here_max)."""
        try:
            proof = self.way_proof(inf)
        except Exception:       # noqa - no proof on an error: today's order
            return seen
        slots = [i for i, a in enumerate(seen) if i >= fixed and a in proof and a not in frozen]
        if len(slots) < 2:
            return seen
        groups = {}
        for i in slots:
            a = seen[i]
            groups.setdefault((1 if proof[a]["fail_after"] else 0, 0 if proof[a]["win"] else 1), []).append(a)
        ordered = []
        for k in sorted(groups):
            g = groups[k]
            if k[1] == 0:
                g = sorted(g, key=lambda a: proof[a]["ok_t"], reverse=True)     # stable: equal times keep the order
                # (stay_window fix1, F3) recency decides only between the ways that walk a fixed proven path (the
                # walking program, a recorded route); a 3D-map walk from here never goes before them because it is more
                # recent (it goes first only when their record does not stand: another group, or the F07 slot)
                g = sorted(g, key=lambda a: 1 if a == "mesh" else 0)
            ordered += g
        if "visit" in ordered and not proof["visit"]["win"]:
            wins = [i for i, a in enumerate(ordered) if a in ("hand", "mesh") and proof[a]["win"]]
            if wins and ordered.index("visit") < wins[-1]:
                ordered.remove("visit")
                ordered.insert(wins[-1], "visit")
        out = list(seen)
        for i, a in zip(slots, ordered):
            out[i] = a
        return out

    def take_turns(self, n, inf, ways):
        """(walker_first, 2026-12-23) way_candidates' list with the walking program's visit and the search of a walking NPC
        (S) taking turns: only the order of these two changes, every other way keeps its place. His last telling row
        decides: a walked visit, search or go, without the ones the owner stopped (verdict stopped; a search: seek.sh's
        code 3) and without a go that arrived (the walk after it has its own row).
        - a visit that did not meet him (SEEK_FIRST_VERDICTS): the search goes before the visit. The same visit would
          wait at his place again (5484: three failed revisits in a row up to 2026-12-22, the last one with 114 s of
          standing); the owner's rules: walkers are sought, not waited for (2026-11-26), and Enter takes a usable way
          by itself (2026-12-22);
        - a search that did not meet him, or a go that did not arrive (the first half of a search: then no search row is
          written): the visit goes before the search;
        - anything else (met, a hard stop, unreached), no such row, S not offered, or an error: the list unchanged.
        n: the NPC; inf: his info of menu_walk_state ('rows' holds his go rows too)."""
        try:
            if "visit" not in ways or "seek" not in ways:
                return ways
            last = {}
            for r in walked_rows((inf or {}).get("rows") or []):
                a, v = r.get("action", ""), r.get("verdict", "")
                if a not in ("visit", SEEK_ACTION, "go") or v == "stopped" or (a == "go" and v == "arrived"):
                    continue
                if a == SEEK_ACTION and "code=3 stop" in (r.get("reason", "") or ""):
                    continue
                last = r
            a = last.get("action", "")
            if a == "visit" and last.get("verdict", "") in SEEK_FIRST_VERDICTS:
                turn, other = "seek", "visit"
            elif a == "go" or (a == SEEK_ACTION and not try_reached(last)):
                turn, other = "visit", "seek"
            else:
                return ways
            if ways.index(turn) < ways.index(other):
                return ways
            out = [w for w in ways if w != turn]
            out.insert(out.index(other), turn)
            return out
        except Exception:       # noqa - today's order on an error
            return ways

    def proven_alt(self, n):
        """(stay_window, A3) (way, time) of the recorded route ('hand') or the 3D-map walk ('mesh') whose last success
        opened his window (the more recent of the two), offered after a failed walk of the walking program: the hand way
        only when it is not refused, the 3D map only when the key m may be offered (mesh_here_ok). None otherwise."""
        try:
            proof = self.way_proof(self._npc_info(n))
            best = None
            for a in ("hand", "mesh"):
                q = proof.get(a)
                if not q or not q["win"]:
                    continue
                if a == "hand" and self.refusal(n, "hand"):
                    continue
                if a == "mesh" and not self.mesh_here_ok(n):
                    continue
                if best is None or q["ok_t"] > proof[best]["ok_t"]:
                    best = a
            return (best, proof[best]["ok_t"]) if best else None
        except Exception:       # noqa - nothing offered on an error
            return None

    def mesh_pref_in_reach(self, n, unknown_ok=True):
        """(int8 fix round 1, review must-fix) True when a start of action M from where the character stands may pass
        mesh_here_max (the limit confirm_mesh applies): the straight distance from the latest strip read is unknown (no
        read yet, another map, or a walk since: the read before the confirmation decides again, _mesh_far_fallback) or
        within the limit. False on an error. (int8 fix round 2, N1) unknown_ok=False: an unknown distance is not in
        reach (the read before the confirmation gave none: _mesh_far_fallback)."""
        try:
            yd = self.mesh_here_yd(n)
            if yd is None:
                return bool(unknown_ok)
            return yd <= self.mesh_here_max()
        except Exception:       # noqa - not preferred on an error (the base way stays)
            return False

    def _mesh_far_fallback(self, n):
        """(int8 fix round 1, review must-fix) Entry 1 (go) chose the 3D map only because of the F07 rule
        (mesh_preferred), and the fresh strip read (life_gate) puts the NPC beyond mesh_here_max: the action of the way
        entry 1 gives now (default_way: way_candidates leaves the 3D map out, the base way follows) when it is another
        action and not refused, else None (the 3D map's own far refusal follows, as before). Sets self._mesh_fallback
        (the confirmation's line) and the way line. (int8 fix round 2, N1) The same when the fresh read gives no
        distance (the strip could not be read, no point): the installed menu's entry 1 (no F07 rule) is the base way;
        the confirmation's line then says the distance is unknown. The m key never comes here (_from_go)."""
        try:
            yd = self.mesh_here_yd(n)
            lim = self.mesh_here_max()
            if yd is not None and yd <= lim:
                return None
            ws = self._walk_ids()
            v = ws.get(n.map_id)
            inf = ((v[2] if v and len(v) > 2 else {}).get(n.npc_id) or {})
            if not self.mesh_preferred(n, inf):
                return None
            act, ref = self.default_way(n, ws, mesh_unknown_ok=False)
        except Exception:       # noqa - no fallback on an error: the 3D map's own refusal
            return None
        if ref or act in (None, "mesh"):
            return None
        self._mesh_fallback = {"yd": (int(round(yd)) if yd is not None else None), "max": int(lim)}
        self.way_note = self.T(self.way_key(n, act))
        return act

    def _named_far_fallback(self, n):
        """(avoid_named, R4) Entry 1 chose the 3D map for an NPC picked by name inside a keep-away area, and the fresh
        strip read (life_gate) puts him beyond mesh_here_max: the walking program's visit instead when it is not refused
        (it opens his area too, with --named-entry), with one line on the confirmation screen (self._named_far). None
        when within the limit (the 3D map stays), when he is not such an NPC, or on an error.
        (fix round 1, F1) Beyond the limit or with no distance (the strip could not be read): the walking program only
        when it has a proven stand of his (refusal(n, 'visit') empty: named_driver_stand); otherwise nothing starts:
        self._named_refuse gets the plain words (named_noreach_far / named_noreach_unknown) and None is returned
        (_confirm_once shows them and returns)."""
        try:
            if getattr(self, "_named_start", None) is None:
                return None
            yd = self.mesh_here_yd(n)
            lim = self.mesh_here_max()
            if yd is not None and yd <= lim:
                return None
            if self.refusal(n, "visit"):
                self._named_refuse = self.named_noreach_text(n, unknown=(yd is None))
                return None
        except Exception:       # noqa - nothing starts on an error (the safe side for a keep-away area)
            try:
                self._named_refuse = self.named_noreach_text(n, unknown=True)
            except Exception:       # noqa
                self._named_refuse = "-"
            return None
        self._named_far = {"yd": (int(round(yd)) if yd is not None else None), "max": int(lim)}
        self.way_note = self.T(self.way_key(n, "visit"))
        return "visit"

    def _seek_noplan_fallback(self, n, plan):
        """(walker_first, 2026-12-23) Entry 1 (go) chose the search of a walking NPC (action S) and the planner gave no
        plan: True when the walking program's visit takes this start instead (it is not refused). Nothing was walked and
        no row is written, so the next Enter would end at the same screen. Sets the confirmation's line
        (self._seek_noplan), the way line and the action of this start (a retry line repeats the visit); the caller goes
        through _confirm_once again, so every check is the visit's own, as if the owner had chosen it. False (the visit
        refused, or an error): the search's own screen, as before. Key S and a retry never come here (_from_go)."""
        try:
            if self.refusal(n, "visit"):
                return False
            why = self.seek_failure_reason(plan)
            note = self.T(self.way_key(n, "visit"))
        except Exception:       # noqa - no fallback on an error: the search's own screen
            return False
        self._seek_noplan = why
        self.way_note = note
        self._gate_action = self._action_now = "visit"
        return True

    def default_way(self, n, ws=None, mesh_unknown_ok=True):
        """(menu ui6c) The way of entry 1 (go): (action, '') with action hand / visit / mesh / seek (today's
        C / A / M / S, started through its own confirmation screen and launch path), or (None, refusal text).
        a. a not-runnable NPC (npc_notes.tsv absent / timed) or a browse-only city: today's refusal, first;
        then the first of way_candidates whose own refusal (refusal(), the same check as today's entry) is empty;
        a candidate refused for its own reason is passed over (today's default entry does the same); none left:
        the refusal they all give (a blocked / held NPC: today's text), else refuse_noway ("no way known") with
        the first candidate's refusal (also when the walking program has no data for him and M is not offered).
        The action is checked again by confirm_and_run. mesh_unknown_ok: (int8 fix round 2, N1) to way_candidates."""
        if self.d.is_browse(n.map_id):
            if self.live and n.map_id == ironforge_preview.MAP_ID and self.d.ironforge_routes:
                ref = self.refusal(n, "ironforge_walk")
                return (None, ref) if ref else ("ironforge_walk", "")
            if self.ironforge_preview_available(n):
                return "ironforge_preview", ""
            return None, self.refusal(n, "visit")
        nr = self.notrun_refusal(n)
        if nr:
            return None, nr
        if ws is None:
            ws = self._walk_ids()
        refs = []
        if jennea(n) and self.d.hand_route(n):
            ref = self.refusal(n, "hand")
            return (None, ref) if ref else ("hand", "")
        cands = self.way_candidates(n, ws, mesh_unknown_ok)
        if self.named_avoid(n) is not None:
            # (avoid_named, R4) inside a keep-away area, picked by name: the 3D map from where the character stands when
            # it is offered and he is within its start limit (no known ground of the walking program comes within 13 yd
            # of Dashel Stonefist; the 3D map plans to a stand 2.5 yd from him), else the walking program
            cands = (["mesh"] if self.mesh_offered(n) and self.mesh_pref_in_reach(n, mesh_unknown_ok) else [])
            cands.append("visit")
        for a in cands:
            ref = self.refusal(n, a)
            if not ref:
                # (menu int3, ui6c review) an NPC whose list word is 'not open' (status_shut: not among the walking
                # program's targets, or blocked there) gets no working entry 1: refused with the list's own reason
                # (today 8118, 233335, 270112, which M alone would take); the other page still lists its entries
                # (M among them) as before. An NPC refused anyway keeps today's refusal text.
                sk, sr = self.status(n, ws)
                if sk == "status_shut":
                    return None, sr or self.T(sk)
                return a, ""
            if ref not in refs:
                refs.append(ref)
        if self.d.reach(n)[0] in ("notlisted", "nodata") and self.mesh_offered(n):
            # (menu int6, M17) M is refused too now for an event NPC or an unchecked position: the list's own reason, as
            # when M alone would have taken him (int3)
            sk, sr = self.status(n, ws)
            if sk == "status_shut":
                return None, sr or self.T(sk)
        nodata = (self.T("refuse_notlisted"), self.T("refuse_nodata"))
        if len(refs) == 1 and refs[0] not in nodata:
            return None, refs[0]
        return None, self.T("refuse_noway", why=refs[0] if refs else "-")

    def detail_missing_lines(self, n, head):
        """(menu b6 / b7) the 'files missing' lines of M and S, above the last line (id and English name)."""
        if n.map_id not in LAUNCHER_MAPS:
            return
        miss = self.d.mesh_missing()
        if miss:
            head.insert(len(head) - 1, self.T("detail_mesh_missing", files=", ".join(miss)))
        if self.is_walker(n):
            smiss = self.d.seek_missing()
            if smiss:
                head.insert(len(head) - 1, self.T("detail_seek_missing", files=", ".join(smiss)))

    def npc_detail(self, n, crumbs, search_page=False):
        """(menu ui6c) The detail page: the header lines, then two entries: 1 go (walk there and talk; the way
        chosen by default_way, then that action's own confirmation screen) and 2 other (npc_other: today's
        entries). No letters on this page; 0 / b / Esc / the left arrow go back. A refused way is listed with its
        reason and starts nothing (the old leading 'back' entry of a not-runnable NPC is gone: entry 1 is refused
        there, and the back keys work on every page).
        (int8 fix round 2, S1) / (or a typed /name, /number) searches from here too, as on the list pages: the search
        page opens on top of this page (back returns here); search_page (this NPC was opened from a search result):
        ('search', text) is returned to that result's npc_list, so the new search replaces the old search page (the
        back stack rule of menu int7c). Else None. No start path changes (a search starts nothing)."""
        # (menu ui4) the detail page shows no command lines; (menu int6, M25) nor does the confirmation screen
        self._busy_page = self.busy_page_text()     # (menu int6, M18) read once when the page opens (cheap checks)
        try:
            while True:
                head = self.detail_lines(n, crumbs)
                self.detail_missing_lines(n, head)
                act, ref = self.default_way(n)
                label = self.T("if_preview_action" if act == "ironforge_preview" else "detail_go")
                if ref:
                    label = self.T("action_refused", action=label, why=ref)
                items = [label, self.T("detail_other")]
                r = self.choose(head, items, initial=0, allow_search=True)
                if r[0] == "back":
                    return None
                if r[0] == "search":
                    # (int8 fix round 2, S1) the search of the list pages, from the NPC's page
                    if search_page:
                        return r
                    self.search(n.map_id, crumbs[:1] or [self.d.map_name(n.map_id)], r[1])
                    self._busy_page = self.busy_page_text()
                    continue
                if r[0] != "pick":
                    continue
                if r[1] == 1:
                    ro = self.npc_other(n, crumbs, search_page=True) if search_page else self.npc_other(n, crumbs)
                    self._busy_page = self.busy_page_text()
                    if ro is not None and ro[0] == "search":
                        return ro       # (int8 fix round 2, S1) only with search_page: it replaces the search page
                    continue
                if ref or act is None:
                    self.flash = self.T("msg_refused", why=ref)
                    continue
                # the confirmation screen of the chosen action starts with one line that says the way
                self.way_note = self.T(self.way_key(n, act))
                self._from_go = True        # (int8 fix round 1) entry 1: _confirm_once may leave a far 3D map
                try:
                    self.confirm_and_run(n, act)
                finally:
                    self.way_note = ""
                    self._from_go = False
                self.d.reload_targets()
                self._busy_page = self.busy_page_text()
        finally:
            self._busy_page = ""

    def way_key(self, n, act):
        """(menu int6) The ui_text key of the 'way' line: a seek row of hand_routes.tsv is 'seek him' (M13); action M walks
        from where the character stands (M01)."""
        if act == "hand" and self.seeker_route(n):
            return "way_seek"
        return self.WAY_TEXT[act]

    def busy_page_text(self):
        """(menu int6, M18) Who else controls the character, read with cheap checks only (no process list: that is read
        at the start): '' or 'the main session's round' (a live ROUND_RUNNING of another process) / 'another menu window' (another live menu's
        lock). Live menu only."""
        if not self.live or self.paths is None:
            return ""
        try:
            rm = os.path.join(self.paths.data, ROUND_MARK)
            if os.path.exists(rm):
                tok, what = _read_mark(rm)
                if tok and tok != getattr(self, "own_round_mark", None):
                    if not (tok.startswith("win:") and tok[4:].isdigit() and not pid_alive(int(tok[4:]))):
                        return self.T("busy_who_round")
            lock = self.paths.lock_file()
            if os.path.exists(lock) and self._lock_pid(lock) != os.getpid() and not self._lock_stale(lock):
                return self.T("busy_who_menu")
            if self.page_walker():
                return self.T("busy_who_walker")
        except Exception:       # noqa - the page never fails on this
            return ""
        return ""

    PAGE_PROCS_MAX_S = 0.6      # (int6b) one process listing for the page may take this long, else no more on pages
    PAGE_PROCS_TTL_S = 10.0     # (int6b) the page's listing is used again for this long (the page redraws per key)

    def page_walker(self):
        """(int6b, review note) True when the process list shows a walking program (busy_names) while this menu has no
        walk of its own under way. The list is read at most once per PAGE_PROCS_TTL_S; a read slower than
        PAGE_PROCS_MAX_S (measured here) switches the page's reading off for this session (the start still reads it).
        Never raises."""
        if getattr(self, "_page_procs_off", False):
            return False
        try:
            if walk_under_way(self.paths) or getattr(self, "_bg_walk", None) is not None:
                return False
            now = self.clock()
            c = getattr(self, "_page_procs", None)
            if c is not None and 0 <= now - c[0] <= self.PAGE_PROCS_TTL_S:
                return c[1]
            t0 = time.time()
            procs = self.proc_lister()
            if time.time() - t0 > self.PAGE_PROCS_MAX_S:
                self._page_procs_off = True
            got = bool(procs) and bool(busy_names(procs, self._executor_name()))
            self._page_procs = (now, got)
            return got
        except Exception:       # noqa
            return False

    def way_lead(self):
        """(menu ui6c) The first line of a confirmation screen reached through entry 1 (go): which way was chosen."""
        wn = getattr(self, "way_note", "")
        if wn:
            self.line(wn)

    def npc_other(self, n, crumbs, search_page=False):
        """(menu ui6c) The 'other' page: today's detail-page entries of this NPC (A / B / C / M / S, the same ones
        and in the same order, the same refusals, the same default entry), in plain words with the old letter at
        the end; the letters work as keys here. Back returns to the detail page, and so does a walk or a dry run
        that was started from here (a cancelled confirmation stays on this page).
        (int8 fix round 2, S1) / searches from here too (npc_detail's rule): the search page opens on top of this page
        (back returns here); search_page: ('search', text) is returned (npc_detail returns it to the search result's
        list, which is replaced). Else None."""
        while True:
            head = self.detail_lines(n, crumbs)
            head[0] = self.crumb(head[0], self.T("other_crumb"))
            self.detail_missing_lines(n, head)
            actions = []
            items = []
            hot = {}
            # (menu b5) an NPC the program has not reached itself but that has a hand route starts on C:
            # it is the first entry (Enter or 1); the letters keep their actions
            first = self.d.route_first(n)
            # (menu b8) a not-runnable NPC: every action stays listed, refused with the reason (refusal() puts the
            # npc_notes.tsv state first); (menu ui6c) no 'back' entry: the back keys go back
            notrun = bool(self.d.not_runnable(n)) or self.d.is_browse(n.map_id)   # (menu ui6) browse-only too
            # (menu int6, M27) B is the letter t (take him there): b goes back on every page
            order = (("visit", "a"), ("go", "t"), ("hand", "c"))
            if first:
                order = (("hand", "c"), ("visit", "a"), ("go", "t"))
            if n.map_id == ironforge_preview.MAP_ID and self.d.ironforge_routes:
                order = (("ironforge_walk" if self.live else "ironforge_preview", "a"),)
            seeker = self.seeker_route(n)     # (menu int6, M13) a seek row of hand_routes.tsv is the one 'seek him'
            for act, letter in order:
                if act == "go" and not self.d.stand(n):
                    # B is offered only when a stand point exists
                    continue
                if act == "hand" and not self.d.hand_route(n):
                    # (menu b3) C only for an NPC with a row in hand_routes.tsv
                    continue
                ref = self.refusal(n, act)
                if act == "hand" and seeker:
                    label, letter = self.T("action_seek"), "s"
                elif act == "hand":
                    label = self.T("action_hand", n=len(self.d.hand_route_ids(self.d.hand_route(n)["script"])))
                elif act in ("ironforge_walk", "ironforge_preview"):
                    label = self.T(self.WAY_TEXT[act])
                else:
                    label = self.T("action_" + act)
                if ref:
                    label = self.T("action_refused", action=label, why=ref)
                hot[letter] = len(items)
                actions.append((act, ref))
                items.append(label)
            # (menu b6) M: a route on the 3D map, for every NPC of the map, while its files are there; (menu b7)
            # S: walkers only, after M (never the default entry)
            if self.mesh_offered(n):
                ref = self.refusal(n, "mesh")
                label = self.T("action_mesh")
                if ref:
                    label = self.T("action_refused", action=label, why=ref)
                hot["m"] = len(items)
                actions.append(("mesh", ref))
                items.append(label)
            if self.seek_offered(n) and not seeker:
                ref = self.refusal(n, "seek")
                label = self.T("action_seek")
                if ref:
                    label = self.T("action_refused", action=label, why=ref)
                hot["s"] = len(items)
                actions.append(("seek", ref))
                items.append(label)
            # (menu b3) default_action of menu_config.json: visit (A), go (B) or hand (C);
            # an action not offered or refused falls back to the first entry
            default = 0
            want = "hand" if first else self.d.config.get("default_action")
            for i, a in enumerate(actions):
                if a[0] == want and not a[1]:
                    default = i
                    break
            else:
                if first:
                    # (menu b5) the hand route is refused: start on the first entry that is not
                    default = next((i for i, a in enumerate(actions) if not a[1]), 0)
            if notrun:
                default = 0
            r = self.choose(head, items, hotkeys=hot, initial=default, allow_search=True)
            if r[0] == "back":
                return None
            if r[0] == "search":
                # (int8 fix round 2, S1) the search of the list pages, from the 'other' page
                if search_page:
                    return r
                self.search(n.map_id, crumbs[:1] or [self.d.map_name(n.map_id)], r[1])
                continue
            if r[0] != "pick":
                continue
            act, ref = actions[r[1]]
            if ref:
                self.flash = self.T("msg_refused", why=ref)
                continue
            res = self.confirm_and_run(n, act)
            self.d.reload_targets()
            if res is not None:
                # a walk (or a dry run) was done: back on the detail page; a cancelled confirmation stays here
                return

    # ------------------------------------------------------------ confirm / run
    def has_ironforge_previews(self, map_id):
        return (not self.live and map_id == ironforge_preview.MAP_ID and self.d.is_browse(map_id)
                and bool(self.d.ironforge_routes))

    def ironforge_preview_available(self, n):
        return (self.has_ironforge_previews(n.map_id) and str(n.npc_id).isdecimal()
                and (n.map_id, int(n.npc_id)) in self.d.ironforge_routes)

    def ironforge_walk_available(self, n):
        return (self.live and n.map_id == ironforge_preview.MAP_ID and self.d.is_browse(n.map_id)
                and str(n.npc_id).isdecimal() and int(n.npc_id) in self.d.ironforge_walk_ids
                and (n.map_id, int(n.npc_id)) in self.d.ironforge_routes
                and self.paths is not None and os.path.isfile(os.path.join(self.paths.wowhelper, "ironforge_walk.py")))

    def ironforge_command(self, option, npc_id):
        return [sys.executable, "-B", os.path.join(self.paths.wowhelper, "ironforge_walk.py"),
                "--catalog", self.d.ironforge_catalog, option, str(npc_id)]

    def ironforge_ready_count(self, map_id):
        return len({n.npc_id for n in self.d.city_npcs(map_id) if self.ironforge_walk_available(n)})

    def ironforge_failure(self, reason, end):
        code = end.get("detail", reason) if reason == "route_or_hud_error" else reason
        if code == "no_dialogue":
            code = "returned" if end.get("returned") is True else "no_dialogue"
            if code == "returned" and end.get("return_id") == 0:
                code = "returned_tram"
        groups = {
            "if_error_unknown_start": ("unknown_start", "ambiguous_start", "unknown_ironforge_stand",
                                       "position_changed", "start_changed"),
            "if_error_route_changed": ("route_changed", "invalid_target_route", "no_approved_route", "wrong_route_map_or_scale",
                              "unconnected_route", "route_endpoint_mismatch", "no_checked_ironforge_connection",
                              "no_verified_return"),
            "if_error_no_hud": ("no_hud", "uncalibrated_hud", "missing_hud_result"),
            "if_error_unknown_window": ("unknown_window", "window_open", "window_still_open", "foreign_window", "unexpected_window",
                               "window_unconfirmed", "close_unconfirmed", "unconfirmed_window"),
            "if_error_nosoft": ("nosoft", "talk_nosoft"),
            "if_error_uncalibrated_minimap": ("uncalibrated_minimap",),
            "if_error_wrong_floor": ("wrong_floor",),
            "if_error_wrong_map": ("wrong_map",),
            "if_error_safety_latch": ("safety_latch",),
            "if_error_stop_flag": ("stop_flag",),
            "if_error_driver_busy": ("driver_busy", "round_busy"),
            "if_error_menu_busy": ("menu_busy", "menu_owner_lost"),
            "if_error_wrong_character": ("wrong_character",),
            "if_error_editbox": ("editbox",),
            "if_error_moving": ("moving",),
            "if_error_unsafe_character_state": ("unsafe_character_state",),
            "if_error_returned": ("returned",),
            "if_error_returned_tram": ("returned_tram",),
            "if_error_no_dialogue": ("no_dialogue",),
            "if_error_walk_stalled": ("walk_stall", "walk_stalled", "walk_timeout"),
            "if_error_aborted": ("aborted",),
        }
        key = next((key for key, codes in groups.items() if code in codes), "if_error_other")
        return self.T(key, code=reason)

    def ironforge_end(self, logpath, npc_id):
        lines = self._read(logpath).rstrip().splitlines()
        tag = "IRONFORGE_END "
        if lines and lines[-1].startswith(tag):
            try:
                end = json.loads(lines[-1][len(tag):])
                if (isinstance(end, dict) and isinstance(end.get("reason"), str)
                        and end.get("map_id") == ironforge_preview.MAP_ID
                        and end.get("npc_id") == int(npc_id)):
                    return end
            except (ValueError, TypeError):
                pass
        return {"ok": False, "reason": "unconfirmed_result"}

    def run_ironforge(self, n, cmd, log):
        lock = self._live_gate(n)
        if lock is None:
            return None
        logpath = os.path.join(self.paths.logs, log)
        t0, started = self.clock(), self._now_text()
        proc = screen = None
        try:
            if not self._bw_down(self._quiet_say()):
                self.flash = self.T("winclose_bw_what")
                return None
            self._record_departure(n, "ironforge_walk", log)
            self._walk_now(n, "ironforge_walk", log, bw=True)
            try:
                proc = self.launcher.start(cmd, logpath, self.paths.wowhelper,
                                           self._env({TRAVEL_PID_ENV: str(os.getpid())}))
            except OSError as exc:
                self.flash = self.T("live_start_failed", err=exc)
                return None
            screen = self._begin_route_output()
            self._announce_order(proc)
            rc, aborted = self.watch(proc, logpath, t0, script={"names": [n.name]})
            end = self.ironforge_end(logpath, n.npc_id)
            opened = (rc == 0 and not aborted and end.get("ok") is True and end.get("kept") is True
                      and end.get("window_npc") == int(n.npc_id) and end.get("reason") == "window")
            if opened:
                self.window_left_write(n, "ironforge_walk")
                verdict, reason = "visited", "window:%s" % n.npc_id
            elif aborted:
                verdict, reason = "stopped", "aborted"
            else:
                reason = "unconfirmed_window" if end.get("ok") else end.get("reason", "unconfirmed_result")
                trip_started = (end.get("started") or reason in ("no_dialogue", "window_unconfirmed", "unexpected_window",
                                "unexpected_talk_target") or reason.startswith(("walk_", "talk_")))
                if trip_started and reason in ("stop_flag", "safety_latch", "walk_stopped", "menu_owner_lost"):
                    verdict = "stopped"
                else:
                    verdict = "refused" if rc == 2 and not trip_started else "failed"
            ledger_reason = reason
            if reason == "no_dialogue" and isinstance(end.get("returned"), bool):
                ledger_reason += ";returned=" + str(int(end["returned"]))
                if end["returned"] and end.get("return_id") is not None:
                    ledger_reason += ";return_id=" + str(end["return_id"])
                if end.get("window_npc") == 0:
                    self.window_left_drop()
            self._here_after(n.map_id, end.get("pos"))
            row = {"t_start": started, "t_end": self._now_text(), "map_id": n.map_id, "npc_id": n.npc_id,
                   "action": "ironforge_walk", "command": subprocess.list2cmdline(cmd), "log_name": log,
                   "navgo_exit": rc, "verdict": verdict, "reason": ledger_reason, "seconds": int(self.clock() - t0)}
            append_tsv(self.paths.runs_file(False), RUN_COLUMNS, row)
        finally:
            keep = proc is not None and proc.poll() is None
            try:
                self._action_ended(lock, {"keep": keep})
                self.release_barwatch(self._quiet_say(), keep=keep)
            finally:
                self._end_route_output(screen)
        if opened:
            self.line(self.T("if_walk_opened", name=n.name, id=n.npc_id))
        else:
            self.line(self.T("if_walk_failed", name=n.name, reason=self.ironforge_failure(reason, end)))
        self.line(self.T("raw_script_end", rc=rc, log=logpath))
        self.keys.drain()
        self._end_of_action(n)
        return row

    def confirm_ironforge_preview(self, n):
        if not self.ironforge_preview_available(n):
            self.flash = self.T("msg_refused", why=self.T("if_preview_unavailable"))
            return None
        self.line(self.T("if_preview_confirm", name=n.name, id=n.npc_id))
        if not self.read_confirm():
            return None
        catalog = self.d.ironforge_catalog
        result = ironforge_preview.preview(catalog, n.map_id, int(n.npc_id))
        now = self._now_text()
        command = [sys.executable, "-B", ironforge_preview.__file__, "--catalog", catalog,
                   "--map", str(n.map_id), "--npc", str(n.npc_id), "--dry-run"]
        row = {"t_start": now, "t_end": now, "map_id": n.map_id, "npc_id": n.npc_id,
               "action": "ironforge_preview", "command": subprocess.list2cmdline(command),
               "verdict": "dryrun" if result["ok"] else "refused", "reason": result["reason"]}
        append_tsv(self.paths.runs_file(True), RUN_COLUMNS, row)
        if result["ok"]:
            self.line(self.T("if_preview_result", points=result["points"], yards=result["length_yd"], id=n.npc_id))
        else:
            self.line(self.T("if_preview_failed", reason=result["reason"]))
        self.wait_key(self.back_prompt())
        return row

    def confirm_and_run(self, n, action):
        """The confirmation and the start of one action (_confirm_once). (menu int4, R1) When the owner asked at the
        end for the same action again (the retry line after a cleared stop note, or after the resurrection: Enter;
        self._retry_wanted), it starts again through the same path without a second confirmation screen, as often as
        the owner asks. Returns the last row (None when nothing ran)."""
        if action == "ironforge_preview":
            return self.confirm_ironforge_preview(n)
        self._bw_before_start()
        self._retry_wanted = False
        self._owner_key_t = None    # (menu int5) no key mark of an earlier action: only this action's keys set it
        self._gate_key_t = None
        self._want_mesh = False     # (menu int6, M01 / M02) key m: the 3D map from where the character stands
        self._owner_stopped = False     # (menu int6, M08) the owner's Ctrl+C of this action
        self._t_confirm = None          # (menu int6, M09) set by the confirming key
        self._raw_full = None           # (menu int7, C) the full words of this action's result screen
        self._capwait = None            # (menu int7b, item 5b) the capture wait the owner asked for
        self._mesh_fallback = None      # (int8 fix round 1) entry 1's far 3D map left for the base way
        self._seek_noplan = ""          # (walker_first, 2026-12-23) entry 1's search without a plan left for the visit
        self._action_now = None
        self._want_way = None           # (stay_window, A3) the proven way chosen on a result page
        try:
            res = self._confirm_once(n, action)
            # (int8 fix round 1) the retry line and the capture wait repeat the action that was actually confirmed
            action = getattr(self, "_action_now", None) or action
            while self.live and (getattr(self, "_retry_wanted", False) or getattr(self, "_want_mesh", False)
                                 or getattr(self, "_capwait", None) is not None or getattr(self, "_want_way", None)):
                if getattr(self, "_want_way", None) and not getattr(self, "_want_mesh", False):
                    # (stay_window, A3) the owner chose the way that opened his window before: its own confirmation
                    way, self._want_way = self._want_way, None
                    self._retry_wanted = False
                    self.way_note = self.T(self.way_key(n, way))
                    action = way
                    r2 = self._confirm_once(n, way)
                elif getattr(self, "_capwait", None) is not None and not getattr(self, "_want_mesh", False) \
                        and not getattr(self, "_retry_wanted", False):
                    r2 = self._capwait_run(n, action)       # (menu int7b, item 5b)
                elif getattr(self, "_want_mesh", False):
                    # (menu int6, M01) the owner chose m on a refusal / result / stop-note screen: action M, with its
                    # own confirmation screen (its Enter starts it)
                    self._want_mesh = False
                    self._want_way = None
                    self._retry_wanted = False
                    self.way_note = self.T("way_mesh")
                    r2 = self._confirm_once(n, "mesh")
                else:
                    self._retry_wanted = False
                    r2 = self._confirm_once(n, action, confirmed=True)
                if r2 is not None:
                    res = r2
            return res
        finally:
            self._named_start = None    # (avoid_named) an entry by name holds for its own start only
            self._named_far = None
            self._named_refuse = None
            self._capwait_end()         # (menu int7b, item 5b) every way out: the wait's output and hold restored
            self._bw_release_carry()    # (menu int7, H) every way out: a BARWATCH_STOP the menu still holds goes

    # ------------------------------------------------------------ (menu int7b, item 5b) wait until the picture recovers
    def offer_capture_wait(self, n):
        """(menu int7b, item 5b) The last line of the result screen after navgo refused the start for a low capture rate:
        Enter (or y) = the owner asks the menu to try the same start again every CAPWAIT_EVERY_S s for at most
        CAPWAIT_MAX_S s (self._capwait; confirm_and_run runs _capwait_run); Esc, the left arrow and every other key go
        back to the NPC's page; o prints the program's words in full (when they were cut); the right arrow never
        starts; q / Ctrl+C leave the menu. The protection of the retry line (offer_retry): keys typed before are
        discarded, the keyboard must be quiet for one quiet window, never quiet within CONFIRM_QUIET_MAX -> back with one
        line (a held Enter never starts the wait). Returns True when the wait was asked for."""
        self._capwait = None
        full = getattr(self, "_raw_full", None)
        self._raw_full = None
        self.keys.drain()
        if not self.wait_keys_quiet():
            self.line(self.T("retry_not_quiet", secs="%g" % self.CONFIRM_QUIET_MAX))
            return False
        yes = False
        if self.keys.line_mode:
            while True:
                ans = self.keys.read_line(self.T("capwait_offer_lines_o" if full else "capwait_offer_lines") + " ",
                                          self.out).strip().lower()
                if ans == "q":
                    raise QuitMenu()
                if ans == "o" and full:
                    for ln in self.raw_lines(full, "why_raw_label_full"):
                        self.line(ln)
                    continue
                yes = ans in ("", "y", "yes")
                break
        else:
            said_right = False
            self.line(self.T("capwait_offer_o" if full else "capwait_offer"))
            while True:
                k = self._get_key()
                if k == "CTRL_C" or k in ("q", "Q"):
                    raise QuitMenu()
                if k in ("o", "O") and full:
                    for ln in self.raw_lines(full, "why_raw_label_full"):
                        self.line(ln)
                    self.line(self.T("capwait_offer"))
                    continue
                if k in ("ENTER", "y", "Y"):
                    yes = True
                    break
                if k == "RIGHT":
                    if not said_right:
                        self.line(self.T("confirm_right_ignored", start="Enter"))
                        said_right = True
                    continue
                break
        if yes:
            now = self.clock()
            self._capwait = {"t0": now, "next": now + CAPWAIT_EVERY_S, "rate": getattr(self, "_cap_refused", None),
                             "tries": 0, "buffer": None, "busy": False}
        return yes

    def _capwait_line(self, cw, busy=False):
        secs = int(max(0.0, self.clock() - cw["t0"]))
        lm = self.keys.line_mode
        if busy:
            return self.T("capwait_busy_lines" if lm else "capwait_busy", secs=secs)
        return self.T("capwait_line_lines" if lm else "capwait_line", secs=secs, rate=rate_text(cw.get("rate")))

    def _capwait_sleep(self, cw):
        """(menu int7b, item 5b) Wait until the next try is due: one refreshed line (Esc / q / the left arrow /
        Backspace / Ctrl+C cancel; every other key is ignored: a key never starts a try). Returns 'try', 'cancel' or
        'gaveup' (no try may begin after CAPWAIT_MAX_S s)."""
        last = cw.get("last_print")
        last_game = cw.get("last_game", cw["t0"])
        try:
            while True:
                if cw.get("cancel"):
                    return "cancel"     # (menu int7c, item 1) a cancel key noted after the last try (its drain)
                now = self.clock()
                if cw.get("had_wow") and now - last_game >= QUEUE_GAME_POLL_S:
                    last_game = cw["last_game"] = now
                    if self.game_alive() is False:
                        return "game_gone"
                if now >= cw["next"]:
                    if now - cw["t0"] > CAPWAIT_MAX_S:
                        return "gaveup"
                    return "try"
                txt = self._capwait_line(cw, busy=cw.get("busy"))
                secs = int(now - cw["t0"])
                state = (bool(cw.get("busy")), cw.get("rate"))
                if self.clear:
                    self.out("\r" + self.fit(txt, 78))
                elif last is None or secs - last >= 15 or state != cw.get("last_state"):
                    self.line(txt)      # no screen control: on a change and every 15 s
                    last = cw["last_print"] = secs
                    cw["last_state"] = state
                k = poll_key(self.keys)
                if k in BG_CANCEL_KEYS:
                    return "cancel"
                self.sleep(0.5)
        except KeyboardInterrupt:
            return "cancel"

    def _capwait_run(self, n, action):
        """(menu int7b, item 5b) The capture wait the owner asked for (offer_capture_wait). Every CAPWAIT_EVERY_S s, while
        no other program controls the character (busy_now), one try: the whole start as after the retry line
        (_confirm_once(confirmed=True): the refusal check, the strip read, the place, the stop note, the gate with every
        check and the lock, navgo.sh with every check). The try's screen output is held back (self._out to a buffer)
        and the keys go through _CapwaitKeys: it is shown at once when the walking program starts (its log is
        written: navgo.sh's checks passed, _show_status), when the try asks the owner anything (a key read), or when
        the try ends with anything else than this same refusal; then the wait ends and the flow goes on as for any
        start. The same refusal again: its output is dropped, the line shows the new rate, the next try in
        CAPWAIT_EVERY_S s. BARWATCH_STOP is held for the start while the menu waits (self._bw_hold; the file of a refused
        try stays: self._bw_carry). Returns the row of the try that was shown, or None (cancelled / given up)."""
        cw = self._capwait
        cw["hold"] = getattr(self, "_bw_hold", False)
        cw["had_wow"] = self.game_alive() is True
        cw["last_game"] = cw["t0"]
        self._bw_hold = True
        self.keys.drain()
        self.line("")
        while True:
            w = self._capwait_sleep(cw)
            if w != "try":
                if self.clear:
                    self.out("\n")
                self._capwait = None
                self._bw_hold = cw["hold"]
                self._bw_release_carry()    # (item 5a) no start is asked for any more: the file goes before the key
                if w == "cancel":
                    self.line(self.T("capwait_cancelled"))
                elif w == "game_gone":
                    self._queue_void("queue_wait_game_gone")
                else:
                    self.line(self.T("capwait_gaveup", secs=int(self.clock() - cw["t0"]),
                                     rate=rate_text(cw.get("rate"))))
                self.keys.drain()
                self.wait_key(self.back_prompt())
                return None
            if self.busy_now():
                cw["busy"] = True       # no try while another program controls the character
                cw["next"] = self.clock() + CAPWAIT_EVERY_S
                continue
            if self.pos_reader is not None and self.check_life(n).get("state") == "fail":
                if self.clear:
                    self.out("\n")
                self._capwait = None
                self._bw_hold = cw["hold"]
                self._bw_release_carry()
                self._queue_void("queue_wait_game_gone")
                self.keys.drain()
                self.wait_key(self.back_prompt())
                return None
            cw["busy"] = False
            cw["tries"] += 1
            cw["proc"] = None           # (menu int7c, item 2) the launcher of THIS try, set when it is started
            self._cap_refused = None
            self._t_confirm = self.clock()      # the result's seconds count from this try
            buf = []
            cw["real"], cw["keys"], cw["buffer"] = self._out, self.keys, buf
            self._out = buf.append
            self.keys = _CapwaitKeys(cw["keys"], self)
            try:
                r = self._confirm_once(n, action, confirmed=True)
            except _CapwaitCancelled:
                self._capwait_cancel_end(cw)    # (fix 1) a cancel key during the try: nothing started, wait ends
                return None
            except KeyboardInterrupt:
                if cw.get("buffer") is None:
                    raise                       # the try is shown already: Ctrl+C as everywhere else
                self._capwait_cancel_end(cw)    # (fix 1) Ctrl+C before the walk started (the --lines cancel key)
                return None
            except BaseException:
                self._capwait_flush()       # what the try printed is shown, then the error (or q) goes on
                raise
            shown = cw.get("buffer") is None
            if not shown:
                self._out, self.keys = cw["real"], cw["keys"]
                cw["buffer"] = None
            if (not shown and self._cap_refused is not None and not getattr(self, "_retry_wanted", False)
                    and not getattr(self, "_want_mesh", False)):
                if self._cap_refused >= 0:
                    cw["rate"] = self._cap_refused
                cw["next"] = self.clock() + CAPWAIT_EVERY_S
                # (menu int7c, item 1; int7b review should-fix 1) a cancel key typed while this refused try ended
                # (noted by its drain, _capwait_peek, as cw['cancel']) ends the wait at once: _capwait_sleep looks at
                # it first
                continue
            if not shown:
                if self.clear:
                    self.out("\n")
                self._out("".join(buf))     # the try ended on something else without asking: its screen now
                self._bw_hold = cw["hold"]
                self._bw_release_carry()    # (item 5a)
            if self._capwait is cw:
                self._capwait = None        # (a wait asked for again inside a shown try stays for the next round)
            return r

    def _capwait_flush(self, passed=False):
        """(menu int7b, item 5b) Show the held-back output of a capture-wait try now and end the wait (the owner sees
        what the try does from here on). passed: the walking program has started (navgo.sh's checks passed): the
        BARWATCH_STOP that the wait held now belongs to that start (its own end removes it), and one line says that the
        picture recovered. No-op outside a try."""
        cw = getattr(self, "_capwait", None)
        if cw is None or cw.get("buffer") is None:
            return
        buf = cw["buffer"]
        cw["buffer"] = None
        self._out, self.keys = cw["real"], cw["keys"]
        self._bw_hold = cw.get("hold", False)
        if passed or getattr(self, "_in_watch", False):
            self._bw_carry = False      # a launcher of this try runs: the file is its own now (its end removes it)
        else:
            self._bw_release_carry()    # nothing of the menu runs: the file of the refused try goes now (item 5a)
        if self.clear:
            self._out("\n")         # the end of the refreshed wait line
        self._out("".join(buf))
        if passed:
            self.line(self.T("capwait_go"))

    def _capwait_end(self):
        """(menu int7b, item 5b) confirm_and_run's finally: a try that is still held back (an exception, q) is shown, the
        hold restored, the wait forgotten."""
        cw = getattr(self, "_capwait", None)
        if cw is None:
            return
        try:
            if cw.get("buffer") is not None:
                self._capwait_flush()
            elif "hold" in cw:
                self._bw_hold = cw["hold"]
        finally:
            self._capwait = None

    def _capwait_peek(self):
        """(menu int7b fix 1, review must-fix) While a capture-wait try is held back: read the keys typed so far from the
        real key source without showing anything (poll_key: never blocks; line mode has no single keys); a cancel key
        (BG_CANCEL_KEYS) marks the try as cancelled (cw['cancel']); the other keys are dropped, as the try's drain would
        (a key never starts anything). Returns True when the try is cancelled. Outside a held try: False."""
        cw = getattr(self, "_capwait", None)
        if cw is None or cw.get("buffer") is None:
            return False
        if not cw.get("cancel"):
            inner = cw.get("keys")
            for _ in range(256):
                k = poll_key(inner)
                if k is None:
                    break
                if k in BG_CANCEL_KEYS:
                    cw["cancel"] = True
                    break
        return bool(cw.get("cancel"))

    def _capwait_watch_poll(self, proc, logpath, flag, st, text, ctrl_c=False):
        """(menu int7b fix 1) In the watch of a capture-wait try whose log is still empty (navgo_wait.sh / navgo.sh still
        in their checks, nothing walks yet): a cancel key (or Ctrl+C: ctrl_c) stops that launcher the way a confirmed
        Ctrl+C does (nav_stop.flag, and data/nav/STOP for a script), without the question; the watch then waits for the
        launcher's end as always and _capwait_after_watch ends the try. When the flag cannot be written the try is shown
        (the owner sees the failure and the walk) and the cancel is dropped. Returns True when it handled the key."""
        cw = getattr(self, "_capwait", None)
        if cw is None or cw.get("buffer") is None or st.get("abort"):
            return False
        if (text or "").strip():
            return False
        if not ctrl_c and not self._capwait_peek():
            return False
        # _read also returns "" on I/O failure. Check immediately before a
        # question-free cancellation in case the driver has since started.
        try:
            started = os.path.getsize(logpath) > 0
        except FileNotFoundError:
            started = False
        except OSError:
            started = True
        if started:
            # _capwait_peek also records the key. A started order must
            # remain visible and cannot be reported as a cancelled launch.
            cw["cancel"] = False
            return False
        cw["cancel"] = True
        self._on_ctrl_c(proc, logpath, flag, st, confirmed=True)
        if not st.get("abort"):
            cw["cancel"] = False
            self._capwait_flush()
        return True

    def _capwait_check_start(self):
        """(menu int7b fix 1) Right before the menu starts a launcher: a cancel key typed during this held capture-wait
        try means no start (_CapwaitCancelled; the caller has started nothing yet)."""
        if self._capwait_peek():
            raise _CapwaitCancelled()

    def _capwait_after_watch(self, logpath):
        """(menu int7b fix 1) After the watch of a launcher of a capture-wait try that the owner cancelled: its log still
        empty (it was stopped in its checks; nothing was walked): _CapwaitCancelled, no row. Its log has text (the
        walking program had started before it saw the stop): the try is shown with one line, the owner's stop is
        recorded as for a Ctrl+C, and the normal result follows."""
        cw = getattr(self, "_capwait", None)
        if cw is None or cw.get("buffer") is None or not cw.get("cancel"):
            return
        if not self._read(logpath).strip():
            raise _CapwaitCancelled()
        cw["cancel"] = False
        self._owner_stopped = True
        self._capwait_flush()
        self.line(self.T("capwait_cancel_late"))

    def _capwait_cancel_end(self, cw):
        """(menu int7b fix 1) A capture-wait try ended by the owner's cancel key before its walk started: the held output
        is dropped (it ends with words like 'started' that are not true now), the wait ends, the menu lock (this menu's
        own, when no walk of this menu runs or finishes) and the menu's marks go, a carried BARWATCH_STOP goes, one line,
        then the key back to the NPC's page (as a cancel between two tries)."""
        if cw.get("buffer") is not None:
            self._out, self.keys = cw["real"], cw["keys"]
            cw["buffer"] = None
        if self.clear:
            self.out("\n")
        self._capwait = None
        self._bw_hold = cw.get("hold", False)
        p = cw.get("proc")
        alive = p is not None and p.poll() is None
        try:
            lock = self.paths.lock_file()
            if (not alive and getattr(self, "_bg_walk", None) is None and getattr(self, "_pending_go", None) is None
                    and self._lock_pid(lock) == os.getpid()):
                self._unlock_file(lock)
        except (OSError, AttributeError):
            pass
        if not alive:
            self._walk_now_done()
            self._stop_file_done()
            self._bw_release_carry()
        # (menu int7c, item 2; int7b review should-fix 2) the words say what is true: no launcher of this try was
        # started (the cancel was seen before any start), or one was started and its log stayed empty (nothing walked)
        self.line(self.T("capwait_cancelled_try_ran" if p is not None else "capwait_cancelled_try"))
        self.keys.drain()
        self.wait_key(self.back_prompt())

    def _confirm_once(self, n, action, confirmed=False):
        """(split out of confirm_and_run in menu int4) confirmed: the owner has confirmed already (the retry line):
        the screen says so (retry_lead) and nothing is asked."""
        from_go = getattr(self, "_from_go", False)
        self._from_go = False       # (int8 fix round 1) only the first start of entry 1 (not the m key, not a retry)
        # second guard: re-read targets.tsv and check the refusal again right
        # before the confirmation screen (another session may have changed it)
        self.d.reload_targets()
        ref = self.refusal(n, action)
        if ref:
            self.flash = self.T("msg_refused", why=ref)
            return None
        self._named_start = None        # (avoid_named) set after the strip read below
        # (menu ui6d) the interactive menu (only it calls this): outcomes in plain words; a stop note left by the
        # walking program is offered for clearing (a typed y) before the confirmation, instead of a bare refusal
        self._plain_on = bool(self.live)
        self._plain_last = None
        # (menu int4, R2) one read-only strip read before anything else: dead / a ghost -> the dead screen, another map
        # -> refused at once; unreadable -> the old path (the launcher's own checks decide)
        self._gate_action = action
        self._stay_plan = None      # (int6b) the way out of the last stand, set by stay_and_place
        self._stay_unconfirmed = False  # (int6c) a way out found only after the confirmation (must-fix 2)
        self._confirm_extra = None      # (menu int7b, item 4) the plan lines of this confirmation (confirm_head)
        self._cap_refused = None        # (menu int7b, item 5b) set by walk_result on navgo's capture-rate refusal
        self._place_warn = ""       # (int6b) one warning line of place_gate (an obstacle field)
        self._keep_now = False      # (stay_window) this start's script was given the keep word
        self._named_out = False     # (stay_window, B7) a 3D-map walk by name stayed and left its way out
        self._keep_lookclosed = False   # (stay_window) seek: his window opened in a look step (the look closed it)
        self._keep_cmd = False      # (stay_window) this start's walking program was given the keep word
        self._visit_fail = False    # (stay_window, A3) the walking program's walk did not reach him
        self._close_left = None     # (stay_window, B5) the window the menu left open, to close under the lock
        if self.live and not self.life_gate(n):
            return None
        # (avoid_named) an NPC inside a keep-away area picked by name: the area's lines on the confirmation
        # screen, a typed y only (read_confirm), the option passed to the start; never without a confirmation
        # screen (a retry or a capture-wait try shows it again)
        self._named_start = self.named_start_ok(n, action)
        self._named_far = None
        self._named_refuse = None       # (fix round 1, F1) set by _named_far_fallback: nothing starts
        self._last_end_xy = None
        if confirmed and (self._named_start is not None or navrisk.throne(n)):
            confirmed = False
        if self.live and from_go and action == "mesh":
            # (int8 fix round 1, review must-fix) entry 1 chose the 3D map by the F07 rule, but the NPC is beyond the
            # limit of a 3D-map start from here: the base way instead (its own refusal was checked by default_way), and
            # the confirmation says that the 3D map reached him last time; (int8 fix round 2, N1) also when the fresh
            # read gives no distance (the strip could not be read): the installed menu's entry 1 (the base way)
            alt = self._mesh_far_fallback(n) or self._named_far_fallback(n)
            if alt:
                action = alt
                # (int8 fix round 2, M1: second review must-fix) every later check of this start is the base way's, as
                # if the owner had chosen it on the installed menu: the gate's pass after a wait for another program
                # (stay_recheck -> stay_and_place -> place_gate), the reconfirmation (_stay_reconfirm) and the gate
                # after a way out (_gate_after_wayout / _place_silent) read self._gate_action
                self._gate_action = action
                if self._named_start is not None:
                    self._named_start = self.named_start_ok(n, action)     # (avoid_named) the base way's own check
            if getattr(self, "_named_refuse", None):
                # (avoid_named fix round 1, F1) beyond the 3D map's start limit (or the position unread) and the walking
                # program has no proven stand of his: nothing starts; the words say how to come nearer first
                self.flash = self.T("msg_refused", why=self._named_refuse)
                self._named_refuse = None
                return None
        self._action_now = action
        # (menu int6, M01) a no-go area / the mage tower: refused before the confirmation; (int6b, should-fix 1) the
        # character still at the stand where the menu left it: walk out first, or refused with m
        if self.live and not self.stay_and_place(n, action):
            return None
        if confirmed and getattr(self, "_stay_plan", None):
            # (menu int7b, item 4: int6c review note) a way out of the last stand was found on a start without a screen
            # (the retry line, a capture-wait try): the confirmation screen with its line and a fresh key first
            confirmed = False
        if self.live and not self.note_ok_to_start(n):
            return None
        if action == "mesh":
            # (menu b6) action M has its own screen (the plan first)
            return self.confirm_mesh(n, confirmed=confirmed)
        if action == "seek":
            # (menu b7) action S too
            return self.confirm_seek(n, confirmed=confirmed, from_go=from_go)
        if action == TRAVEL_ACTION:
            # (travel, 2026-12-02) a route out of the city: its own screen, after the same checks as every start
            return self.confirm_travel(n, confirmed=confirmed)
        stamp = datetime.datetime.fromtimestamp(self.clock()).strftime("%m%d_%H%M%S")
        hand = None
        if action == "hand":
            hand = self.build_hand_commands(n, stamp)
            cmd, log = hand[0], hand[1]
        else:
            cmd, log = self.build_command(n, action, stamp)
        # (menu int6, M25) who, the way, about how long, what happens at the end, the warnings: no commands, no letters
        self.confirm_head(n, action, confirmed)
        for wv in self.warnings(n, action):
            self.line(self.T("warn_prefix") + wv)
        if self.live:
            self.line(self.reminder_text())
        t_shown = self.clock()
        had_wow_c = (self.game_alive() is True) if (self.live and not confirmed) else False
        go = self._confirm_destination(n, confirmed)
        if not go:
            return None
        if self.live and not confirmed:
            if self.clock() - t_shown >= QUEUE_WAIT_MAX_S:
                self._queue_void("queue_confirm_expired")
                self.keys.drain()
                self.wait_key(self.back_prompt())
                return None
            if had_wow_c and self.game_alive() is False:
                self._queue_void("queue_wait_game_gone")
                self.keys.drain()
                self.wait_key(self.back_prompt())
                return None
            stamp_now = datetime.datetime.fromtimestamp(self.clock()).strftime("%m%d_%H%M%S")
            if stamp_now != stamp:
                if hand:
                    hand = self.build_hand_commands(n, stamp_now)
                    cmd, log = hand[0], hand[1]
                else:
                    cmd, log = self.build_command(n, action, stamp_now)
        if hand:
            if not self.live:
                return self.run_dry(n, action, cmd, log, extra_cmd=hand[2])
            return self.run_hand(n, hand)
        if not self.live:
            return self.run_dry(n, action, cmd, log)
        if action == "ironforge_walk":
            return self.run_ironforge(n, cmd, log)
        return self.run_live(n, action, cmd, log)

    def map_load_notice(self, n, action):
        if not self.live or n.map_id != 1453:
            return
        import menu_map_wait
        if action == TRAVEL_ACTION:
            if n.need_map != 1453 or n.script not in menu_map_wait.TRAVEL_GO:
                return
        elif action not in ("go", "visit"):
            return
        try:
            if action in ("go", "visit"):
                # Match the driver's engine selection without creating a config
                # or opening a map. The legacy snapshot ETA is irrelevant here.
                import nav_planner_v2
                try:
                    with open(os.path.join(self.paths.nav, "config.json"), encoding="utf-8-sig") as f:
                        cfg = json.load(f)
                except (OSError, ValueError):
                    cfg = {}
                if nav_planner_v2.corridor_wanted(cfg):
                    return
            city = menu_map_wait.full_map_for_notice(self.paths.nav, self._env())
            if city is None:
                return
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return
        try:
            secs = menu_map_wait.recent_seconds(self.paths, datetime.datetime.fromtimestamp(self.clock()))
        except (OSError, ValueError, TypeError, KeyError):
            secs = None
        self.line(self.T("confirm_load_city_secs", secs=secs) if secs is not None else self.T("confirm_load_city"))
        try:
            memory = menu_map_wait.memory_estimate(city)
        except Exception:       # An unavailable memory counter cannot change confirmation or dispatch.
            memory = None
        if memory is not None:
            self.line(self.T("confirm_load_city_memory", **memory))

    def confirm_head(self, n, action, confirmed=False, extra=()):
        """(menu int6, M12 / M14 / M21 / M24 / M25) The top of every confirmation screen: the top line, the way, the
        retry lead, the state of this way, the NPCs walked together (names), about how long, what happens at the end,
        the 'nothing to say' line, the mage tower lines; extra: more lines of the action (a plan). (travel) A route out of
        the city: travel_head (also when the gate shows the confirmation again: _stay_reconfirm)."""
        if getattr(n, "travel", False):
            return self.travel_head(n, confirmed, extra)
        title = self.T("title_paren", title=n.title) if n.title else ""
        if extra:
            self._confirm_extra = list(extra)   # (menu int7b, item 4) shown again on a second confirmation
        if self.clear:
            self.out("\x1b[2J\x1b[H")
        else:
            self.line("")
            self.line("=" * 60)
        self.line(self.crumb(self.d.map_name(n.map_id), self.d.district_label(n.map_id, n.district),
                             n.name + title, self.T("confirm_crumb"))
                  + "  " + self.T("confirm_id", id=n.npc_id) + "  "
                  + (self.T("risk_title") if self.live and self._event_risk(n) else
                     self.T("confirm_title_live") if self.live else self.T("confirm_title_dry")))
        wn = getattr(self, "way_note", "")
        self.line(wn or self.T(self.way_key(n, action)))
        self.map_load_notice(n, action)
        mf = getattr(self, "_mesh_fallback", None)
        if mf and action != "mesh":
            # (int8 fix round 1, review must-fix) entry 1 would have used the 3D map (it reached him last time), but he
            # is beyond the limit of a 3D-map start from here; (int8 fix round 2, N1) or the distance is unknown
            if mf.get("yd") is None:
                self.line(self.T("mesh_unknown_fallback", max=mf["max"]))
            else:
                self.line(self.T("mesh_far_fallback", yd=mf["yd"], max=mf["max"]))
        if getattr(self, "_seek_noplan", "") and action == "visit":
            # (walker_first, 2026-12-23) entry 1 would have sought him, but the planner gave no plan
            self.line(self.T("seek_noplan_visit", why=self._seek_noplan))
        for ln in self.named_lines(n):
            self.line(ln)       # (avoid_named) the keep-away area, why it exists, this walk enters it
        if confirmed:
            # (menu int4) the retry: the owner's Enter was the confirmation; (menu int7b, 5b) a try of the capture wait
            self.line(self.T("capwait_lead" if getattr(self, "_capwait", None) is not None else "retry_lead"))
        sp = getattr(self, "_stay_plan", None)
        if sp:
            # (int6b, should-fix 1a) the character stands where the last start left it: it walks out first
            self.line(self.T("stay_out_line_joined" if sp.get("joined") else "stay_out_line", name=sp["name"],
                             secs=sp["secs"]))
        pw = getattr(self, "_place_warn", "")
        if pw:
            self.line(self.T("warn_prefix") + pw)     # (int6b) an obstacle field: a warning, no refusal
        self.line(self.way_state_line(n, action))
        if action == "hand":
            r = self.d.hand_route(n)
            ids = self.d.hand_route_ids(r["script"]) if r else []
            names = [(self._npc_by_id(i).name if self._npc_by_id(i) is not None else i) for i in ids]
            portal = PORTAL_MARK in (r or {}).get("script", "")
            if jennea(n):
                local = jennea_inside(n, getattr(self, "_life", None))
                self.line(self.T("jennea_local" if local else "jennea_entry"))
                if not local and self.portal_watch(r):
                    self.line(self.T("warn_prefix") + self.T("confirm_portal_watch"))
            elif portal:
                ws_ = self.way_secs(n, action)
                self.line(self.T("confirm_portal" if ws_ else "confirm_portal_nosecs", n=len(ids),
                                 names=self.T("list_sep").join(names), secs=ws_))
                if self.portal_watch(r):
                    self.line(self.T("warn_prefix") + self.T("confirm_portal_watch"))
            elif len(ids) > 1:
                self.line(self.T("confirm_group", names=self.T("list_sep").join(names)))
        for ln in extra:
            self.line(ln)
        secs = self.way_secs(n, action)
        if secs and not (action == "hand" and PORTAL_MARK in (self.d.hand_route(n) or {}).get("script", "")):
            self.line(self.T("confirm_secs", secs=secs))
        end = self.end_text(n, action)
        if end:
            self.line(end)
        nts = self.nothing_to_say(n)
        if nts:
            self.line(self.T("confirm_nothingtosay", why=nts))

    def runs_actions(self, n, action):
        """(menu int6, M12) The menu_runs.tsv actions of one menu action: visit; go; hand (a recorded route: its
        hand_route rows); mesh; seek."""
        if action in ("hand", "seek") and self.walker_npc(n):
            return (HAND_ROUTE_ACTION, SEEK_ACTION)     # (M13) a walking NPC: every seek of him counts for the way
        return {"visit": ("visit",), "go": ("go",), "hand": (HAND_ROUTE_ACTION,),
                "mesh": (MESH_ROUTE_ACTION,), "seek": (SEEK_ACTION,)}.get(action, (action,))

    def _npc_info(self, n):
        ws = self._walk_ids()
        v = ws.get(n.map_id)
        return ((v[2] if v and len(v) > 2 else {}).get(n.npc_id) or {})

    def way_rows(self, n, action):
        """(menu int6, M12) This NPC's walked rows of this way, in time order."""
        if action == "ironforge_walk" and n.map_id == ironforge_preview.MAP_ID:
            return walked_rows(self.d.ironforge_walk_rows.get(n.npc_id, []))
        acts = self.runs_actions(n, action)
        return [r for r in walked_rows(self._npc_info(n).get("rows") or []) if r.get("action", "") in acts]

    def _row_ok(self, r):
        if r.get("action") == "ironforge_walk":
            return r.get("verdict") == "visited" and r.get("reason") == "window:" + r.get("npc_id", "")
        return r.get("verdict", "") == "arrived" if r.get("action", "") == "go" else try_reached(r)

    def way_state_line(self, n, action):
        """(menu int6, M12) 'this way last time: {time} {result}; windows opened this way: {k}' (from menu_runs.tsv, this NPC and this
        way only), or 'this way was never walked'."""
        rows = self.way_rows(n, action)
        if not rows:
            return self.T("if_walk_no_history" if action == "ironforge_walk" else "confirm_way_new")
        last = rows[-1]
        t = (last.get("t_end", "") or last.get("t_start", ""))[5:16]
        nts = action != "go" and bool(self.nothing_to_say(n))
        if self._row_ok(last):
            # (int6b, should-fix 3) nothing to say to this character: a reach is a window or a selection
            res = self.T("confirm_way_ok_go") if action == "go" else \
                self.T("confirm_way_ok_nts" if nts else "confirm_way_ok")
        else:
            res = self.T("confirm_way_fail", why=self.row_short(last))
        k = sum(1 for r in rows if self._row_ok(r))
        key = "confirm_way_state_go" if action == "go" else ("confirm_way_state_nts" if nts else "confirm_way_state")
        return self.T(key, t=t, result=res, k=k)

    def way_secs(self, n, action):
        """(menu int6, M25) About how many seconds this way took the last time it reached him ('' none): the row's
        seconds; for a recorded route the go to its start just before is added."""
        # (menu int8, F14) only a single walk of the menu counts (a batch row holds the leg from the NPC before, a round
        # row its own timing), timed to the result the owner saw: the seconds the walking program went on after its
        # early result are taken off
        rows = [r for r in self.way_rows(n, action) if self._row_ok(r) and self._single_walk_row(r)]
        if not rows:
            return ""
        r = rows[-1]
        secs = self._secs_to_result(r)
        if secs is None:
            return ""
        if action == "hand":
            t0 = r.get("t_start", "")
            for g in reversed(self._npc_info(n).get("rows") or []):
                if g.get("action", "") == "go" and g.get("t_end", "") <= t0 and \
                        (self._age_s(g.get("t_start", "")) or 0) - (self._age_s(t0) or 0) <= 600:
                    gs = self._secs_to_result(g)
                    if gs is not None:
                        secs += gs
                    break
        return str(secs) if secs > 0 else ""

    RX_AHEAD_S = re.compile(r"(?:early result \(shown|early start \(launcher started) ([\d.]+) s before the driver ended")

    @staticmethod
    def _single_walk_row(r):
        """(menu int8, F14) True for a row of one walk the menu started (not a batch of the walking program, not a
        round's row)."""
        cmd = r.get("command", "") or ""
        return not ((" campaign " in " %s " % cmd) or (r.get("log_name", "") or "").startswith("menu_batch")
                    or "round=" in (r.get("reason", "") or ""))

    def _secs_to_result(self, r):
        """(menu int8, F14) A row's seconds to the result line: its seconds minus the 'shown N s before the driver
        ended' of an early result (or the 'launcher started N s before' of an early go); None when unreadable."""
        try:
            secs = int(float(r.get("seconds", "") or 0))
        except ValueError:
            return None
        m = self.RX_AHEAD_S.search(r.get("reason", "") or "")
        if m:
            secs -= int(float(m.group(1)))
        return max(0, secs)

    def stay_on(self):
        """(menu int6, M21) menu_config.json interactive_stay_at_npc (default INTERACTIVE_STAY_DEFAULT): the owner's
        start (entry 1) stays at the NPC (no walk back); the rounds never read it."""
        v = self.d.config.get("interactive_stay_at_npc", INTERACTIVE_STAY_DEFAULT)
        return v is not False and str(v).lower() not in ("false", "0", "no")

    def end_text(self, n, action):
        """(menu int6, M21) What happens at the end of this way (one line), live only. (int6b, should-fix 2) 'stays at
        the NPC' only for a way whose script can stay (stay_supported); the mage tower tour walks back to its start."""
        if not self.live:
            return ""
        if action == "ironforge_walk":
            return self.T("if_walk_end")
        if action == "go":
            return self.T("end_go")
        if self.keep_on():
            # (stay_window) the window stays open and the character stays when the script / the walking program knows
            # the keep word; otherwise today's ending below (no stay with a closed window)
            if self.keep_env(action, n):
                return self.T("end_keep_mesh" if action == "mesh" else "end_keep")
        elif self.stay_on() and self.stay_supported(n, action):
            return self.T("end_stay_mesh" if action == "mesh" else "end_stay")
        if action == "hand" and self.portal_route(n):
            return self.T("end_back_tour")
        if action == "mesh":
            return self.T("end_back_mesh")      # (menu int7, J) meshgo.sh walks back to where the character started
        if action in ("hand", "mesh") and not (action == "hand" and self.seeker_route(n)):
            return self.T("end_back")
        if action == "seek" or (action == "hand" and self.seeker_route(n)):
            return self.T("end_back_seek")
        return self.T("end_close")

    def portal_route(self, n):
        """(int6b) True when the NPC's recorded route is the mage tower tour (PORTAL_MARK)."""
        r = self.d.hand_route(n) or {}
        return PORTAL_MARK in (r.get("script") or "")

    def stay_supported(self, n, action):
        """(int6b, review should-fix 2) True when the script of this way reads the stay variable: a route_talk.sh
        launcher (ROUTE_TALK_BACK) for a recorded route, meshgo.sh (MESHGO_BACK) for the 3D map. Not the mage tower
        tour (it ignores ROUTE_TALK_BACK), not a seek (seek.sh walks back to its start; see STAY_ENV)."""
        if action in ("mesh", MESH_ROUTE_ACTION):
            return True
        if action != "hand" or n is None or self.paths is None:
            return False
        if self.portal_route(n) or self.seeker_route(n):
            return False
        r = self.d.hand_route(n) or {}
        sp = hand_script_path(self.paths.wowhelper, r.get("script", ""))
        if sp is None or not os.path.isfile(sp):
            return False
        return bool(RX_LAUNCH_RT.search(self._read(sp)))

    def keep_on(self):
        """(stay_window) menu_config.json interactive_keep_window (default INTERACTIVE_KEEP_DEFAULT) while the stay is
        on
        (stay_on): the owner's start leaves the window open. The rounds never read it."""
        if not self.stay_on():
            return False
        v = self.d.config.get("interactive_keep_window", INTERACTIVE_KEEP_DEFAULT)
        return v is not False and str(v).lower() not in ("false", "0", "no")

    def _keep_text(self, path):
        """(stay_window) The text of a file, cached by its modification time ('' when missing)."""
        c = self.__dict__.setdefault("_keep_files", {})
        try:
            mt = os.path.getmtime(path)
        except OSError:
            return ""
        got = c.get(path)
        if got is None or got[0] != mt:
            got = (mt, self._read(path))
            c[path] = got
        return got[1]

    def keep_hsh_ok(self, need_keeptalk=True):
        """(stay_window) h.sh knows the keep words: H_IA_MODE (talk) and, with need_keeptalk, the verb keeptalk whose
        executor KEEP_EXE exists in the wowhelper folder (or the one h.sh takes in its place: navhome.py)."""
        wh = self.paths.wowhelper
        t = self._keep_text(os.path.join(wh, *TRANSFER_HSH))
        if KEEP_HSH_TALK not in t:
            return False
        if not need_keeptalk:
            return True
        m = RX_KEEP_EXE.search(t)
        try:
            return KEEP_HSH_VERB in t and bool(m) and bool(navhome.program(m.group(1), wh))
        except navhome.NotSet:
            return False

    def keep_supported(self, action, n):
        """(stay_window) True when the program of this way knows the keep word: visit = navdrive.py with
        KEEP_DRIVER_WORD; hand = a route_talk.sh launcher (not the mage tower tour) with route_talk.sh, or a walking
        NPC's
        seek_launch.sh launcher with seek.sh, carrying KEEP_MARK, and h.sh with the keep words; mesh = meshgo.sh; seek =
        seek.sh. Never raises (False on an error)."""
        try:
            if self.paths is None or n is None:
                return False
            a = {"mesh": MESH_ROUTE_ACTION}.get(action, action)
            wh = self.paths.wowhelper
            if a == "visit":
                return KEEP_DRIVER_WORD in self._keep_text(os.path.join(wh, "navdrive.py"))
            if a == MESH_ROUTE_ACTION:
                return KEEP_MARK in self._keep_text(os.path.join(wh, "hand_1126", "meshgo.sh")) and self.keep_hsh_ok()
            if a == SEEK_ACTION:
                return KEEP_MARK in self._keep_text(os.path.join(wh, "hand_1126", "seek.sh")) and \
                    self.keep_hsh_ok(False)
            if a == "hand" and jennea(n):
                return os.path.isfile(hand_script_path(wh, JENNEA_SCRIPT))
            if a != "hand" or self.portal_route(n):
                return False
            r = self.d.hand_route(n) or {}
            sp = hand_script_path(wh, r.get("script", ""))
            if sp is None or not os.path.isfile(sp):
                return False
            lt = self._keep_text(sp)
            if self.seeker_route(n):
                return re.search(r"^[^#\n]*\bseek_launch\.sh\b", lt, re.M) is not None and \
                    KEEP_MARK in self._keep_text(os.path.join(wh, "hand_1126", "seek.sh")) and self.keep_hsh_ok(False)
            return bool(RX_LAUNCH_RT.search(lt)) and \
                KEEP_MARK in self._keep_text(os.path.join(wh, "hand_1126", "route_talk.sh")) and self.keep_hsh_ok()
        except Exception:       # noqa - not supported on an error: today's ending
            return False

    def keep_env(self, action, n=None):
        """(stay_window) {KEEP_ENV: npc id} for an interactive live start whose program knows the word (keep_on and
        keep_supported), else {}. The callers pass it only for the owner's start (_plain_on)."""
        if not self.live or n is None or not self.keep_on() or not self.keep_supported(action, n):
            return {}
        return {KEEP_ENV: str(n.npc_id)}

    def stay_env(self, action, n=None):
        """(menu int6, M21) The environment that keeps the character at the NPC (the scripts understand it today),
        for an interactive start only; {} when the setting is off. (int6b) {} for a script that does not read it
        (stay_supported; the hand action needs n). (stay_window) With interactive_keep_window on: the keep word only
        (keep_env: the script stays only after the NPC answered and walks back as today otherwise); a script without
        it gets nothing (today's ending), never the old stay with a closed window."""
        if self.keep_on():
            return self.keep_env(action, n)
        if not self.stay_on():
            return {}
        if action == "hand" and not self.stay_supported(n, "hand"):
            return {}
        return dict(STAY_ENV.get(action, {}))

    # ------------------------------------------------------------ (stay_window, B5) the window the menu left open
    def _win_path(self):
        return os.path.join(self.paths.data, WINDOW_LEFT_NAME) if self.paths is not None else None

    def window_left_write(self, n, way):
        """(stay_window) Remember that this interactive start left n's window open (the NPC, his listed point for the
        close, the way, the time). Never raises."""
        if not getattr(self, "_plain_on", False) or self.paths is None:
            return
        st = {"pid": os.getpid(), "map_id": str(n.map_id), "npc_id": str(n.npc_id), "way": way, "t": self._now_text(),
              "x": n.x, "y": n.y}
        p = self._win_path()
        try:
            with open(p + ".tmp", "w", encoding="utf-8", newline="\n") as f:
                json.dump(st, f, ensure_ascii=True)
            os.replace(p + ".tmp", p)
        except (OSError, TypeError, ValueError):
            pass

    def window_left_read(self):
        """(stay_window) The record of window_left_write, checked ({'map_id', 'npc_id', 'x', 'y', ...}), or None (none,
        unreadable, or a value of the wrong shape: then the file goes). Never raises."""
        p = self._win_path()
        if not p or not os.path.exists(p):
            return None
        try:
            with open(p, "r", encoding="utf-8") as f:
                st = json.load(f)
            ok = isinstance(st, dict) and str(st.get("npc_id", "")).isdigit() and str(st.get("map_id", "")).isdigit() \
                and all(isinstance(st.get(k), (int, float)) and not isinstance(st.get(k), bool) for k in ("x", "y"))
        except (OSError, ValueError, TypeError, UnicodeDecodeError):
            ok = False
        if not ok:
            self.window_left_drop()
            return None
        return st

    def window_left_drop(self):
        """(stay_window) The record goes. Never raises."""
        p = self._win_path()
        try:
            if p and os.path.exists(p):
                os.remove(p)
        except OSError:
            pass

    def window_left_match(self, n, lf):
        """(stay_window, B5) The record when the strip read lf shows an open window of exactly the NPC the menu left
        open
        (same map, NPC_ID = the record's id) and the keep setting is on; else None."""
        if not getattr(self, "_plain_on", False) or not self.live:
            return None
        if ((getattr(self, "_gate_action", None) == "ironforge_walk" or
             (getattr(n, "travel", False) and n.ironforge_tram())) and lf.get("map") == ironforge_preview.MAP_ID
                and str(lf.get("npc", "")).isdecimal()):
            old_id = int(lf["npc"])
            row = self.d.ironforge_routes.get((ironforge_preview.MAP_ID, old_id))
            if row:
                try:
                    sx, sy = ironforge_preview.coordinate(row, "stand")
                    if math.hypot((lf["x"] - sx) * 7.906, (lf["y"] - sy) * 5.276) <= 4.5:
                        return {"map_id": str(ironforge_preview.MAP_ID), "npc_id": str(old_id)}
                except (TypeError, KeyError, ValueError):
                    pass
            return None
        if not self.keep_on():
            return None
        st = self.window_left_read()
        if st is None:
            return None
        if str(lf.get("map")) != st["map_id"] or str(lf.get("npc", "")).strip() != st["npc_id"]:
            return None
        return st

    @staticmethod
    def _left_safe(frame):
        flags = frame.get("flags1")
        return (frame.get("state") == "ok" and frame.get("life") == "alive" and
                frame.get("focus") in ("-", "") and flags_bad(flags) is False and
                not (int(flags, 16) & (F1_COMBAT_BIT | (1 << 14))))

    def _close_left_command(self, st):
        try:
            path = os.path.join(self.paths.wowhelper, navhome.program(CLOSE_LEFT_EXE, self.paths.wowhelper))
            who = navhome.char_number(self.paths.wowhelper)
        except navhome.NotSet:
            return None
        ids = (str(st.get("map_id", "")), str(st.get("npc_id", "")))
        if not all(re.fullmatch("[1-9][0-9]{0,8}", t) for t in ids):
            return None
        # Match the driver's prefix. Skip the legacy portrait template only.
        # StepCloseLeft still verifies the HUD hash, map and exact open NPC before ESC.
        return [path, self.paths.logs, "anychar;navchar:%s;closeleft:%s:%s" % ((who,) + ids)]

    def close_left_window(self, n, st, lock):
        """Under the departure lock, fresh reads on both sides of one guarded close."""
        ts = time.monotonic()
        def clock_line(phase):
            return "%s_ms=%d" % (phase, round(1000*(time.monotonic()-ts)))
        name = self.npc_name(st["npc_id"])
        self.line(self.T("winclose_start", name=name))
        why = ""
        if self._stop_file():
            why = "winclose_stopfile_what"
        elif blind_flag(self.paths):
            why = "winclose_blind_what"
        elif not self._bw_down(self._quiet_say()):
            why = "winclose_bw_what"
        pre = None
        if not why:
            # (stay_window fix1, F1) the decision comes from a strip read taken right before the close, not from the
            # read at the confirmation: no window -> the record goes, nothing is sent; the window the menu left (same
            # map, same NPC id) -> closed; another window or no read -> nothing is started
            times = [clock_line("guards")]
            ts = time.monotonic()
            pre = self.check_life(n)
            times.append(clock_line("pre"))
            self._life = pre
            self._life_stale = False
            if pre.get("frame_issue"):
                why = "why_" + pre["frame_issue"] + "_what"
            elif (not self._left_safe(pre) or str(pre.get("map")) != st["map_id"] or
                    self._stop_file() or blind_flag(self.paths)):
                why = "winclose_prenoread_what"
            elif pre.get("itype", "0") in ("0", "", "-") and pre.get("npc", "0") in ("0", "", "-"):
                self.window_left_drop()
                self.line(self.T("winclose_gone", name=name))
                return True
            elif str(pre.get("map")) != st["map_id"] or pre.get("npc", "0") != st["npc_id"]:
                why = "winclose_other_what"
        if not why:
            stamp = datetime.datetime.fromtimestamp(self.clock()).strftime("%m%d_%H%M%S")
            logpath = os.path.join(self.paths.logs, "menu_winclose_%s_%s.txt" % (st["npc_id"], stamp))
            # This step can only close the previously recorded window. It cannot
            # press interact on a window that disappeared between the two reads.
            cmd = self._close_left_command(st)
            ts = time.monotonic()
            try:
                self._bw_prepare()
            except OSError:
                cmd = None
            self._life_stale = True
            t0 = self.clock()
            proc = None
            try:
                if cmd is None or self._stop_file() or blind_flag(self.paths):
                    raise OSError("close-only guard")
                proc = self.launcher.start(cmd, logpath, self.paths.wowhelper, self._env())
            except OSError:
                why = "winclose_nostart_what"
            if proc is not None:
                self.watch(proc, logpath, t0)
                rc = proc.poll()
                if rc is None:
                    self.line(self.T("winclose_alive"))
                    return False            # a launcher still runs: the lock stays (as every walk that lives on)
                times.append(clock_line("process"))
                if os.path.basename(cmd[0]) != CLOSE_LEFT_EXE:
                    times.append("exe=" + os.path.basename(cmd[0]))
                ts = time.monotonic()
                lf = self.check_life(n)
                times.append(clock_line("post"))
                text = self._read(logpath) or ""
                results = re.findall(r"^closeleft result=(closed|clean) npc=(\d+) .*sent=([01])\s*$", text, re.M)
                ok = results[0] if len(results) == 1 else None
                # Exit 3 with the preflight REFUSED line is before step dispatch.
                # An unchanged post-read in this case is not a failed ESC.
                if (rc == 3 and re.search(r"^REFUSED:", text, re.M)
                        and "closeleft result=" not in text and "sent=1" not in text):
                    why = "winclose_refused_what"
                elif (not ok or rc != 0 or ok[1] != str(st["npc_id"]) or
                        (ok[0] == "closed") != (ok[2] == "1") or self._stop_file() or
                        blind_flag(self.paths) or str(lf.get("map")) != str(st["map_id"])):
                    why = "winclose_unconfirmed_what"
                try:
                    with open(logpath, "a", encoding="utf-8", newline="\n") as out:
                        out.write("\ncloseleft_timing " + " ".join(times) + "\n")
                except OSError:
                    pass
                self._life = lf
                self._life_stale = False
                if not why and not self._left_safe(lf):
                    why = "winclose_noread_what"
                elif not why and (lf.get("itype", "0") not in ("0", "", "-")
                                  or lf.get("npc", "0") not in ("0", "", "-")):
                    why = "winclose_still_what"
        if not why:
            self.window_left_drop()
            self.line(self.T("winclose_done", name=name))
            return True
        self.line(self.T("verdict_head", text=self.T("winclose_head", name=name)))
        self.line(self.T("why_what_label", text=self.T(why, name=name)))
        action = why[:-5] + "_do" if why in ("why_aspect_what", "why_framesize_what") else "winclose_do"
        if why == "winclose_refused_what":
            action = "winclose_refused_do"
        self.line(self.T("why_do_label", text=self.T(action, name=name)))
        self.line(self.T("map_nothing_started"))
        self._unlock_file(lock)
        self.release_barwatch(self._quiet_say(), keep=bool(self.busy_now()))
        self.keys.drain()
        self.wait_key(self.back_prompt())
        return False

    # ------------------------------------------------------------ (int6b, review should-fix 1) the stay state
    def _stay_path(self):
        return os.path.join(self.paths.data, STAY_STATE_NAME) if self.paths is not None else None

    def stay_read(self):
        """(int6b) The state the menu left at the end of an interactive start that stayed at the NPC, or None. Never
        raises. (int6c, review should-fix b) Every value is checked (stay_clean): a file that is not JSON, or any value
        of an unexpected type or shape (an older format, an edit by hand) -> the state goes (stay_drop) and None, so
        the start carries on with the normal place check. (int6c, should-fix d) The setting off: the file is never
        read (None)."""
        if not self.stay_on():
            return None
        p = self._stay_path()
        if not p or not os.path.exists(p):
            return None
        try:
            with open(p, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except (OSError, ValueError, TypeError, UnicodeDecodeError):
            raw = None
        st = stay_clean(raw)
        if st is None:
            self.stay_drop()
        return st

    def stay_off_cleanup(self):
        """(int6c, review should-fix d) The setting off: a menu_stay.json left by an earlier run (the setting was on)
        is removed without being read, so that it can never act later. Never raises."""
        if self.stay_on():
            return
        self.stay_drop()

    def stay_drop(self):
        """(int6b) The stay state goes (the character has moved or will move now). Never raises."""
        p = self._stay_path()
        try:
            if p and os.path.exists(p):
                os.remove(p)
        except OSError:
            pass

    def stay_write(self, n, way, ids, pos, stand=None, back=None, back_kind="", route=None, start=None, last_id=None,
                   named=False, z=None):
        """(int6b) Remember where and how the menu left the character: the NPC, the way (hand / mesh), the NPCs of that
        stand, the end position (pos, (x, y) or None), the stand (the route's last point), the way-back file (back:
        the launcher's ROUTE_TALK_BACKFILE, or the route file read backwards: back_kind 'file' / 'reverse'), the
        route's first point (start) and the time. Interactive menu only; never raises. (int6c) Never while the setting
        is off; last_id: the NPC the result screen named as the one the character stands at (the last one reached of
        a group route; the screens after it name him). (Phase 2) Optional 3D elevation z persisted when available."""
        if not getattr(self, "_plain_on", False) or self.paths is None or not self.stay_on():
            return
        st = {"pid": os.getpid(), "map_id": str(n.map_id), "npc_id": str(n.npc_id), "way": way,
              "ids": [str(i) for i in (ids or [n.npc_id])], "t": self._now_text(),
              "pos": list(pos) if pos else None, "stand": list(stand) if stand else None,
              "back": back or "", "back_kind": back_kind or "", "route": route or "",
              "start": list(start) if start else None, "last_id": str(last_id or n.npc_id)}
        if named:
            st["named"] = True      # (stay_window, B7) the stand is inside a keep-away area entered by name
        if z is None and str(n.map_id) == "1453":
            ref_pt = pos or stand
            if ref_pt is not None:
                try:
                    import nav_planner_v2
                    q3 = nav_planner_v2.query_3d_point(ref_pt[0], ref_pt[1], mapid=1453)
                    if q3.get("ok") and q3.get("z") is not None:
                        z = q3["z"]
                except Exception:
                    pass
        if z is not None and not isinstance(z, bool) and isinstance(z, (int, float)) and abs(float(z)) < 1e6:
            st["z"] = round(float(z), 2)
        p = self._stay_path()
        try:
            with open(p + ".tmp", "w", encoding="utf-8", newline="\n") as f:
                json.dump(st, f, ensure_ascii=True)
            os.replace(p + ".tmp", p)
        except (OSError, TypeError, ValueError):
            pass

    RX_MESH_WALKED = re.compile(r"walked route: (.+) \((\d+) points, stand")

    def _mesh_walked(self, text):
        """(stay_window, B7) (absolute walked-route file, its first point, its last point) of meshgo.sh's line
        'walked route: <file> (<n> points, stand x,y)' (the last one), when the file is inside the project's logs
        folder and has at least two points; else None. Never raises."""
        try:
            ms = list(self.RX_MESH_WALKED.finditer(text or ""))
            if not ms:
                return None
            f = ms[-1].group(1)
            fp = f if (os.path.isabs(f) or ":" in f) else os.path.join(self.paths.wowhelper, f)
            fp = os.path.abspath(fp)
            logs = os.path.abspath(self.paths.logs)
            if not os.path.normcase(fp).startswith(os.path.normcase(logs) + os.sep) or not os.path.isfile(fp):
                return None
            head, pts = route_points(fp)
            if len(pts) < 2:
                return None
            return (fp, (float(pts[0][0]), float(pts[0][1])), (float(pts[-1][0]), float(pts[-1][1])))
        except Exception:       # noqa - no way out on an error: the start is refused with m as before
            return None

    def stay_route_parts(self, n):
        """(int6b) (route file, way-back file or '', first point, last point) of the NPC's route_talk.sh launcher, or
        None. The way-back file is the launcher's ROUTE_TALK_BACKFILE (route_talk.sh v5)."""
        r = self.d.hand_route(n) or {}
        sp = hand_script_path(self.paths.wowhelper, r.get("script", "")) if self.paths is not None else None
        if sp is None or not os.path.isfile(sp):
            return None
        txt = self._read(sp)
        m = RX_LAUNCH_RT.search(txt)
        if not m:
            return None
        rf = m.group(4)
        rp = rf if (os.path.isabs(rf) or ":" in rf) else os.path.join(self.paths.wowhelper, rf)
        head, pts = route_points(rp)
        if not pts:
            return None
        bf = ""
        mb = RX_BACKFILE.search(txt)
        if mb:
            b = mb.group(1)
            bf = b if (os.path.isabs(b) or ":" in b) else os.path.join(self.paths.wowhelper, b)
            bf = os.path.abspath(bf)
        return (os.path.abspath(rp), bf, (float(pts[0][0]), float(pts[0][1])),
                (float(pts[-1][0]), float(pts[-1][1])))

    def stay_after_visit(self, n, verdict, text):
        """(U99) After an interactive navdrive visit that stayed inside a levels zone (e.g. 211033 Garion Wendell in
        Mage Tower Sanctum), remember its proven exit script so the next start automatically walks out first. Even
        when the visit did not open a window (e.g. revisit_failed / failed / not_found), still remember the exit
        script whenever the log explicitly shows the character ended within start_yd of the stand."""
        if not getattr(self, "_plain_on", False) or self.paths is None or not self.stay_on():
            return
        if str(n.map_id) != "1453":
            return
        spec = MAGE_EXIT_NPCS.get(str(n.npc_id))
        if not spec:
            return
        sp = os.path.abspath(os.path.join(self.paths.wowhelper, *spec["script"]))
        if not os.path.isfile(sp):
            return
        pos_found = _xy(last_pos(text or "") or "")
        if verdict in PLAIN_REACHED_VERDICTS:
            pos = pos_found or spec["stand"]
        else:
            if pos_found is None:
                return
            pos = pos_found
        if yd_between(pos, spec["stand"]) > spec["start_yd"]:
            return
        self.stay_write(n, "visit", [n.npc_id], pos, stand=spec["stand"], back=sp, back_kind="script",
                        start=spec["start"], last_id=n.npc_id)

    def stay_after_hand(self, n, ids, pos_text, last_id=None):
        """(int6b) After an interactive recorded route that stayed at the stand: the state with the route's parts.
        (int6c) last_id: the NPC the result's place line named."""
        if jennea(n):
            spec = MAGE_EXIT_NPCS["5497"]
            pos = _xy(pos_text or "")
            if pos and yd_between(pos, spec["stand"]) <= spec["start_yd"]:
                self.stay_write(n, "visit", ["5497"], pos, stand=spec["stand"],
                                back=os.path.join(self.paths.wowhelper, *spec["script"]),
                                back_kind="script", start=spec["start"], last_id="5497")
            return
        parts = self.stay_route_parts(n)
        pos = _xy(pos_text or "")
        if parts is None:
            self.stay_write(n, "hand", ids, pos, last_id=last_id)
            return
        rf, bf, first, last = parts
        self.stay_write(n, "hand", ids, pos, stand=last, back=bf or rf, back_kind="file" if bf else "reverse",
                        route=rf, start=first, last_id=last_id)

    def stay_near(self, st, xy):
        """(int6b) True when xy is within STAY_NEAR_YD of the remembered end position or stand (STAY_NEAR_NPC_YD of the
        NPC's point when neither is known)."""
        pts = [tuple(p) for p in (st.get("pos"), st.get("stand")) if p]
        if pts:
            return min(yd_between(xy, p) for p in pts) <= STAY_NEAR_YD
        x = self._npc_by_id(st.get("npc_id"))
        if x is None or x.x is None or x.y is None:
            return False
        return yd_between(xy, (x.x, x.y)) <= STAY_NEAR_NPC_YD

    def _mage_exit_stay_from_hud(self, lf):
        """(U99) Live HUD fallback when menu_stay.json is absent or stale, yet the strip shows the character standing
        indoors at a proven Mage Tower Sanctum exit spot (map 1453, INDOORS=1, within start_yd of spec['stand'], and
        the exit script exists on disk). Never fires outdoors (INDOORS=0)."""
        if self.paths is None or lf.get("state") != "ok" or str(lf.get("map")) != "1453":
            return None
        if _flags_indoors(lf.get("flags1")) is not True:
            return None
        xy = (lf["x"], lf["y"])
        for nid, spec in MAGE_EXIT_NPCS.items():
            if yd_between(xy, spec["stand"]) > float(spec.get("start_yd", STAY_NEAR_YD)):
                continue
            try:
                npc = self._npc_by_id(nid)
                if npc is None or not self.last_reached(npc, self._walk_ids()):
                    continue
            except (AttributeError, OSError, ValueError, TypeError):
                continue
            sp = os.path.abspath(os.path.join(self.paths.wowhelper, *spec["script"]))
            if not os.path.isfile(sp):
                continue
            return {"map_id": "1453", "npc_id": str(nid), "way": "visit", "ids": [str(nid)],
                    "pos": [lf["x"], lf["y"]], "stand": list(spec["stand"]),
                    "back": sp, "back_kind": "script", "start": list(spec["start"]),
                    "last_id": str(nid)}
        return None

    def stay_info(self, n, action):
        """(int6b) What the remembered stay means for this start, from the fresh strip read (self._life): None (no
        state; the strip unreadable; the character is no longer near it: the state goes), or {'kind': 'same' (this NPC
        is one of that stand's: he is right there) | 'out' (a recorded route with a way back: walk out first, then
        this start) | 'refuse' (no way back the menu can walk: refused with m), 'st', 'secs', 'name'}. Action M
        (from where the character stands) needs no way out: None (the state goes when M starts). (wayout_join,
        2026-12-23) No longer near it but still inside, where the recorded way out can be joined (stay_join_info): 'out'
        with 'joined', for every NPC (he of that stand too: the character is not beside him any more)."""
        st = self.stay_read()
        lf = getattr(self, "_life", None) or {}
        if st is None:
            if action == "mesh":
                return None
            st = self._mage_exit_stay_from_hud(lf)
            if st is None:
                return None
        if lf.get("state") != "ok":
            return None
        if str(lf.get("map")) != str(st.get("map_id")) or not self.stay_near(st, (lf["x"], lf["y"])):
            inside_ = st.get("named") and str(lf.get("map")) == str(st.get("map_id")) and \
                start_nogo_hit(self._avoid_shapes(st.get("map_id")), (lf["x"], lf["y"])) is not None
            if inside_:
                # (stay_window, B7) not where the menu left it, but still inside a keep-away area: start nothing
                lid = st.get("last_id") or st.get("npc_id")
                x = self._npc_by_id(lid)
                return {"kind": "refuse", "st": st, "name": x.name if x is not None else lid, "way": "named_moved"}
            joined = self.stay_join_info(st, lf) if action != "mesh" else None
            if joined is not None:
                return joined
            self.stay_drop()
            st = None if action == "mesh" else self._mage_exit_stay_from_hud(lf)
            if st is None:
                return None
        # (int6c, review note) the NPC the result screen named (the last one reached of a group route)
        lid = st.get("last_id") or st.get("npc_id")
        x = self._npc_by_id(lid)
        name = x.name if x is not None else lid
        if str(n.npc_id) in [str(i) for i in st.get("ids") or []]:
            return {"kind": "same", "st": st, "name": name}
        if action == "mesh":
            return None
        # (U99) proven levels-zone exit script (e.g. Garion Wendell 211033 in Mage Tower Sanctum): only when
        # INDOORS bit is set and the character is still within start_yd of his stand.
        if (st.get("way") == "visit" and st.get("back_kind") == "script"
                and st.get("back") and os.path.isfile(st.get("back"))
                and st.get("stand") and st.get("start")):
            spec = MAGE_EXIT_NPCS.get(str(st.get("npc_id"))) or {}
            lim = float(spec.get("start_yd", STAY_NEAR_YD))
            if (_flags_indoors(lf.get("flags1")) is True
                    and yd_between((lf["x"], lf["y"]), tuple(st["stand"])) <= lim):
                return {"kind": "out", "st": st, "name": name, "secs": int(spec.get("secs", 45)),
                        "script": st["back"]}
            return None
        # (stay_window, B5 / B7) a 3D-map walk that stayed walks out along its walked route reversed, as meshgo.sh's
        # own way back does (written by _mesh_core_run only when the keep word was given)
        if st.get("way") == "mesh" and st.get("back_kind") == "one_way":
            return {"kind": "refuse", "st": st, "name": name, "way": "one_way"}
        if st.get("way") in ("hand", "mesh") and st.get("back") and os.path.isfile(st.get("back")) and st.get("start"):
            pts = self.stay_out_points(st, (lf["x"], lf["y"]))
            if pts:
                return {"kind": "out", "st": st, "name": name, "secs": self.stay_out_secs(pts)}
        if st.get("named"):
            return {"kind": "refuse", "st": st, "name": name, "way": "named"}
        # (int6c, review note) a recorded route whose way back is gone or whose talk moved the character: its own text
        return {"kind": "refuse", "st": st, "name": name, "way": st.get("way") or ""}

    def stay_out_points(self, st, cur, join=False):
        """(int6b) The points of the way out: the launcher's way-back file as it is (route_talk.sh walks it the same
        way), or the route file backwards as hand_1126/rev_route.py writes it (stop moves to the new last point, the
        first point keeps only its first word, walk becomes run: the owner's rule 1); the character's position first
        when it stands more than 1 yd from the first point (route_talk.sh first walks to the stand from more than
        RT_BACK_YD 2 yd: a straight line). [(x text, y text, [words])], or [] (no point, or more than STAY_NEAR_YD
        from the way's first point). (wayout_join, 2026-12-23) join: the way from where he stands now with its new parts
        checked, or [] (stay_join); within STAY_NEAR_YD too, where the rule above goes back to the first point unchecked."""
        head, pts = route_points(st.get("back", ""))
        if not pts:
            return []
        if st.get("back_kind") == "reverse":
            rev = [(x, y, [w for w in fl if w != "stop"]) for (x, y, fl) in reversed(pts)]
            rev = [(x, y, ["run" if w == "walk" else w for w in fl]) for (x, y, fl) in rev]
            out = []
            for k, (x, y, fl) in enumerate(rev):
                if k == 0:
                    fl = [fl[0]] if fl else ["run"]
                if k == len(rev) - 1 and "stop" not in fl:
                    fl = fl + ["stop"]
                out.append((x, y, fl))
            pts = out
        if join:
            return self.stay_join(pts, cur)
        p0 = (float(pts[0][0]), float(pts[0][1]))
        d = yd_between(cur, p0)
        if d > STAY_NEAR_YD:
            return []
        if d > 1.0:
            pts = [("%.4f" % cur[0], "%.4f" % cur[1], ["run", "narrow", "noedge"])] + list(pts)
        return pts

    def stay_join_ok(self, st, lf):
        """(wayout_join, 2026-12-23) True when the recorded way out may be joined off its first point at all: a recorded
        route (way 'hand', not a stand entered by name) with its way back and its first point, the city map, and the
        strip says INDOORS (outside the walking program finds its own way)."""
        return (st.get("way") == "hand" and not st.get("named") and bool(st.get("start")) and bool(st.get("back"))
                and os.path.isfile(st["back"]) and str(st.get("map_id")) == "1453" and str(lf.get("map")) == "1453"
                and _flags_indoors(lf.get("flags1")) is True)

    def stay_join_info(self, st, lf):
        """(wayout_join, 2026-12-23) The plan of stay_info for a character the owner has moved inside the shop since the
        menu left it at the NPC: kind 'out' with 'joined', or None (the state goes and the start is an ordinary one, as
        before). The walking program refuses to start inside most shops, so the owner had to walk him out by hand."""
        pts = self.stay_out_points(st, (lf["x"], lf["y"]), join=True) if self.stay_join_ok(st, lf) else []
        if not pts:
            return None
        lid = st.get("last_id") or st.get("npc_id")
        x = self._npc_by_id(lid)
        return {"kind": "out", "st": st, "name": x.name if x is not None else lid, "secs": self.stay_out_secs(pts),
                "joined": True}

    def stay_join(self, pts, cur):
        """(wayout_join, 2026-12-23) The way out pts joined where the character stands (way_join), or []: not where its
        geometry leaves a doubt, not inside a levels zone of nogo.tsv (the 3D grid lacks the mage tower's sanctum, so
        its floors prove nothing there), and only over open floor of one level (_join_floor) with nothing in the way
        (_join_rules). Without the floor check a character upstairs would be sent along the ground floor's line into the
        railing (the cheese shop, 2026-11-30). (join_check, 2026-12-23) What is checked is what is sent: every segment
        up to the first point of the file, as the route file has it (four decimals). Within 1 yd of the line he cuts
        straight to the next point of the file; where that is not open he goes over the point of the line nearest to
        him. Never raises: [] on an error."""
        try:
            zones = read_levels(os.path.join(self.paths.nav, "1453", NOGO_FILE))
            clear = None
            for keep in (False, True):
                out, _q, why = way_join(pts, cur, keep)
                if why or zones is None:
                    return []
                new = [(float(p[0]), float(p[1])) for p in out[:2 if any(out[1] is p for p in pts) else 3]]
                if any(in_levels(zones, p) for p in new):
                    return []
                segs = list(zip(new, new[1:]))
                if all(self._join_floor(a, b) for a, b in segs):
                    clear = clear or self._join_rules()
                    if all(clear(a, b) for a, b in segs):
                        return out
            return []
        except Exception:       # noqa - no 3D grid, no numpy, an odd file: the start goes on as before
            return []

    def _join_rules(self):
        """(join_check, 2026-12-23) The walking program's own test of a short straight link (navgap.LocalGrid.clear:
        closed places in their direction, no-go shapes, keep-away areas, water and hazard cells, recorded steps walked
        up, places where a walk got stuck) as a function of two map points. The map's files are read as they are now,
        about 0.2 s; the road map, which takes far longer, is not needed for it. Nothing is written."""
        import corridor_map
        import nav_planner_v2
        import navgap
        import navmap
        nav = os.path.join(self.paths.nav, "1453")
        m = navmap.NavMap(1453, mapdir=nav, scale=corridor_map.map_spec(1453).walk, create=False)
        # the cells of a built map (cls, wdist, noexplore) are the ones connector_ok_yd tests: not asked twice
        m.closed, m.cls, m.wdist, m.noexplore = m._read_closed(), {}, {}, set()
        engine = nav_planner_v2.CorridorNavEngine(m)
        engine.cmap = corridor_map.CorridorMap(1453, nav)
        engine.cmap.reload_observations_and_reweight()
        engine._sync_steps()
        stuck = navgap._blocks(os.path.join(self.paths.wowhelper, "data", "mesh3d", "learned_blocks.tsv"))
        grid = types.SimpleNamespace(m=m, engine=engine, blocks=stuck)
        return lambda a, b: navgap.LocalGrid.clear(grid, a, b)

    def _join_floor(self, a, b):
        """(wayout_join, 2026-12-23) True when the 3D grid knows the level (query_3d_point for a character indoors: ok,
        no reason, a height; two roofed floors or no floor give a reason) in every cell that the straight line a - b
        touches, no step from one to the next is over STAY_JOIN_STEP_YD and a and b differ by at most STAY_JOIN_DZ_YD in
        height. (join_check, 2026-12-23) Each cell needs its one ROOFED floor: where the grid has nothing but open sky
        it lacks the building the character is in. And the grid itself must allow the step into the next cell (its
        direction bits): no wall's edge or corner between them."""
        import corridor_map
        import nav_planner_v2 as planner
        g = planner._load_grid3d_arrays(planner.default_walkgrid_path(1453), 1453)
        p, q = corridor_map.map_to_world(1453, *a), corridor_map.map_to_world(1453, *b)
        cuts = {0.0, 1.0}               # the parts of the line at which it passes into another cell
        for i, lo in enumerate((g["x0"], g["y0"])):
            u, w = (p[i] - lo) / g["c"], (q[i] - lo) / g["c"]
            cuts.update((k - u) / (w - u) for k in range(math.floor(min(u, w)) + 1, math.floor(max(u, w)) + 1))
        cuts = sorted(cuts)
        first = last = cell = bits = None
        for s, t in zip(cuts, cuts[1:]):
            x, y = a[0] + (b[0] - a[0]) * (s + t) / 2.0, a[1] + (b[1] - a[1]) * (s + t) / 2.0
            r = planner.query_3d_point(x, y, indoors=True, mapid=1453)
            z = r.get("z")
            if (r.get("ok") is not True or r.get("reason") or r.get("roofed") != 1 or isinstance(z, bool)
                    or not isinstance(z, (int, float))):
                return False
            here = planner._cell(g, *corridor_map.map_to_world(1453, x, y))
            if cell is None:
                first = z
            elif here != cell:
                (i0, j0), (i1, j1) = divmod(cell, g["ncj"]), divmod(here, g["ncj"])
                if not abs(z - last) <= STAY_JOIN_STEP_YD or not bits & planner._DIR_BITS.get((i1 - i0, j1 - j0), 0):
                    return False
            bits = [int(g["mask"][k]) for k in planner._floors(g, here) if not int(g["ff"][k]) & 2][0]
            last, cell = z, here
        return abs(last - first) <= STAY_JOIN_DZ_YD

    def stay_out_secs(self, pts):
        """(int6b) About how many seconds the way out runs: its length / STAY_OUT_RUN_YD_S, at least 1."""
        yd = 0.0
        for a, b in zip(pts, pts[1:]):
            yd += yd_between((float(a[0]), float(a[1])), (float(b[0]), float(b[1])))
        return max(1, int(round(yd / STAY_OUT_RUN_YD_S)))

    def stay_screen(self, n, plan):
        """(int6b) The character stands where the menu left it and this start cannot go from there: 'same' (he is
        right there) or 'refuse' (no way back: the place pair and m). Nothing is launched. Returns False."""
        self.screen_head(n)
        if plan["kind"] == "same":
            self.line(self.T("why_what_label", text=self.T("stay_same_what", name=n.name)))
            self.line(self.T("why_do_label", text=self.T("stay_same_do")))
            self.line(self.T("map_nothing_started"))
            self.keys.drain()
            self.wait_key(self.back_prompt())
            return False
        mk = self.mesh_here_ok(n)
        wk = {"hand": "stay_refuse_hand_what", "named": "stay_refuse_named_what",
              "named_moved": "stay_refuse_named_moved_what"}.get(plan.get("way"), "stay_refuse_what")
        self.line(self.T("why_what_label", text=self.T(wk, name=plan["name"])))
        self.line(self.T("why_do_label", text=self.T("stay_refuse_do_m" if mk else "stay_refuse_do")))
        self.line(self.T("map_nothing_started"))
        self.offer_m_or_back(n, "offgraph")
        return False

    def stay_and_place(self, n, action, again=False):
        """(int6b) The stay check (stay_info) and the place check (place_gate) of one start, on the fresh strip read.
        'same' / 'refuse': their screen, False. 'out': self._stay_plan (the confirmation says it, the gate walks out
        after the lock); the place check is not applied (the way out leaves that place). again (the gate's pass after a
        wait): a way out that is new says so in one line, one confirmed as joined stays joined. True when the start may
        go on."""
        if not (self.live and getattr(self, "_plain_on", False)):
            if action != "mesh" and not self.place_gate(n, action):
                return False
            return True
        if not self.stay_on():
            # (int6c, review should-fix d) the setting off: no stay state is read; one left by an earlier run goes
            self.stay_off_cleanup()
            self._stay_plan = None
            if action != "mesh" and not self.place_gate(n, action):
                return False
            return True
        if action == "hand" and jennea_inside(n, getattr(self, "_life", None)):
            self._stay_plan = None
            return True
        plan = self.stay_info(n, action)
        if plan is not None and plan["kind"] in ("same", "refuse"):
            return self.stay_screen(n, plan)
        old = getattr(self, "_stay_plan", None)
        self._stay_plan = plan
        if plan is not None:
            if again and old is None:
                # (int6c, review must-fix 2) the way out was not on the confirmation the owner answered (the strip was
                # read only after it, e.g. behind this menu's own walk finishing): the gate shows the confirmation
                # again with its line and needs a fresh key after a quiet window (_stay_reconfirm) before any start
                self._stay_unconfirmed = True
            elif again and old.get("joined") and old["st"].get("back") == plan["st"].get("back"):
                # (join_near, 2026-12-23) the way out that was confirmed from where he stands: nearer to the stand after
                # the wait it is still that one, with its checks (stay_walk_out)
                plan["joined"] = True
            return True
        if action != "mesh" and not self.place_gate(n, action):
            return False
        return True

    def stay_recheck(self, n):
        """(int6b) The gate's pass after a wait: the stay and the place again. (int6c, review should-fix a) The only
        place check of that pass: place_gate runs inside stay_and_place, once, with the action (so the exemption of a
        recorded route started at its own first point holds after a wait too)."""
        return self.stay_and_place(n, getattr(self, "_gate_action", None), again=True)

    def _stay_reconfirm(self, n):
        """(int6c, review must-fix 2) The way out was found only after the owner's confirmation: the confirmation
        screen again, now with the 'walks out first' line (confirm_head shows it), one lead line saying why, and a fresh
        key after the quiet window (read_confirm: typed-ahead and held keys never count; --lines needs a typed answer).
        True when the owner confirmed (the way out then counts as confirmed), False (nothing starts)."""
        self._stay_unconfirmed = False
        action = getattr(self, "_gate_action", None) or "visit"
        # (menu int7b, item 4: int6c review note) the action's own plan lines of the first screen (a seek's plan)
        self.confirm_head(n, action, extra=getattr(self, "_confirm_extra", None) or ())
        self.line(self.T("stay_reconfirm_lead"))
        for wv in self.warnings(n, action):
            self.line(self.T("warn_prefix") + wv)
        self.line(self.reminder_text())
        if not self._confirm_destination(n):
            self._stay_plan = None
            return False
        return True

    def stay_walk_out(self, n, plan, lock):
        """(int6b, review should-fix 1a) Under the menu lock, before the chosen start: walk the character back out of
        the stand the way it came (h.sh route on the way-out file, the rounds' _route_walk: the same guarded walk), after
        one more fresh strip read (alive, this map, no water / combat / mount / edit box / window, still within
        STAY_NEAR_YD of the way's first point); it counts when the walk says arrived and a fresh read shows the character
        within STAY_OUT_ARRIVE_YD of the route's first point. True: the state goes and the chosen start follows. False:
        the plain result and m (the lock is released here unless a launcher still runs). (wayout_join, 2026-12-23) A
        joined way: indoors, the join and its floors are asked again on the fresh read, near the way's first point too;
        one that walked and did not get out is not tried again (the state goes: the next start is an ordinary one)."""
        st = plan["st"]
        joined = bool(plan.get("joined"))
        self.line(self.T("stay_out_start_joined" if joined else "stay_out_start", name=plan["name"], secs=plan["secs"]))
        lf = self.check_life(n)
        why = ""
        pts = []
        script_out = plan.get("script") or ""
        if lf.get("state") != "ok":
            why = "stay_out_noread"
        elif lf["life"] != "alive" or str(lf["map"]) != str(n.map_id) or not self._strip_clear(lf):
            why = "stay_out_notclear"
        elif script_out:
            spec = MAGE_EXIT_NPCS.get(str(st.get("npc_id"))) or {}
            lim = float(spec.get("start_yd", STAY_NEAR_YD))
            if (not os.path.isfile(script_out) or _flags_indoors(lf.get("flags1")) is not True
                    or not st.get("stand") or yd_between((lf["x"], lf["y"]), tuple(st["stand"])) > lim):
                why = "stay_out_moved"
        elif joined and not self.stay_join_ok(st, lf):
            why = "stay_out_moved"
        else:
            pts = self.stay_out_points(st, (lf["x"], lf["y"]), join=joined)
            if not pts:
                why = "stay_out_moved"
        if not why and self._stop_file():
            why = "stay_out_stopfile"
        if not why and blind_flag(self.paths):
            why = "stay_out_blind"
        if not why and not self._bw_down(self._quiet_say()):
            # (int6c, review should-fix c) barwatch.exe down first, as the rounds' walk_home does (h.sh waits only
            # 10 s for it and then walks anyway)
            why = "stay_out_bw"
        r = {}
        if not why:
            stamp = datetime.datetime.fromtimestamp(self.clock()).strftime("%m%d_%H%M%S")
            if script_out:
                logpath = os.path.join(self.paths.logs, "menu_wayout_%s_%s_exit.txt" % (st.get("npc_id"), stamp))
                self._departure_wayout = os.path.basename(logpath)
                try:
                    self._bw_prepare()
                except OSError:
                    pass
                cmd = [self.paths.bash, to_posix(script_out)]
                self._life_stale = True
                self._wayout_on = True
                self._here_moved()
                try:
                    t0 = self.clock()
                    proc = self.launcher.start(cmd, logpath, self.paths.wowhelper, self._env())
                    rc, aborted = self.watch(proc, logpath, t0)
                    alive = proc.poll() is None
                except OSError as e:
                    rc, aborted, alive = 9, False, False
                    r = {"word": "", "line": "could not start: %s" % e, "pos": None}
                finally:
                    self._wayout_on = False
                if alive:
                    self.walk_alive = False
                    self.line(self.T("stay_out_alive"))
                    return False
                txt_out = self._read(logpath)
                me = RX_MAGE_EXIT_END.search(txt_out)
                if not r:
                    mpos = _xy(me.group(3)) if me else None
                    r = {"word": me.group(2) if me else "", "line": me.group(0) if me else txt_out.strip()[-200:],
                         "pos": mpos}
                if aborted or self._stop_file() or (me and me.group(2) in ("stop", BLIND_WORD)):
                    why = "stay_out_stopped"
                elif rc != 0 or not me or me.group(1) != "0":
                    why = "stay_out_failed"
                else:
                    lf2 = self.check_life(n)
                    sx = tuple(st.get("start") or ())
                    if lf2.get("state") != "ok" or len(sx) != 2 or \
                            yd_between((lf2["x"], lf2["y"]), sx) > STAY_OUT_ARRIVE_YD:
                        why = "stay_out_notthere"
            else:
                fn = os.path.join(self.paths.logs, "menu_wayout_%s_%s.txt" % (st.get("npc_id"), stamp))
                head, _p = route_points(st.get("back", ""))
                try:
                    with open(fn, "w", encoding="utf-8", newline="\n") as f:
                        f.write("\n".join(list(head) + ["p %s %s %s" % (x, y, " ".join(fl)) for (x, y, fl) in pts]) + "\n")
                except OSError:
                    why = "stay_out_nofile"
                if not why:
                    timeout = max(120, int(plan["secs"] * 3) + 30)
                    self._life_stale = True
                    self._wayout_on = True
                    try:
                        self._departure_wayout = "menu_wayout_%s_%s_walk.txt" % (st.get("npc_id"), stamp)
                        state, r = self._route_walk(fn, timeout, self._departure_wayout,
                                                    plain=True)
                    finally:
                        self._wayout_on = False
                    if getattr(self, "walk_alive", False):
                        self.walk_alive = False
                        self.line(self.T("stay_out_alive"))
                        return False            # a launcher still runs: the lock stays (as every walk that lives on)
                    if state != "arrived":
                        why = "stay_out_stopped" if state == "stop" else "stay_out_failed"
                    else:
                        lf2 = self.check_life(n)
                        sx = tuple(st.get("start") or ())
                        if lf2.get("state") != "ok" or len(sx) != 2 or \
                                yd_between((lf2["x"], lf2["y"]), sx) > STAY_OUT_ARRIVE_YD:
                            why = "stay_out_notthere"
        if not why:
            self.stay_drop()
            self.line(self.T("stay_out_done"))
            return True
        if joined and why in ("stay_out_failed", "stay_out_notthere"):
            self.stay_drop()        # tried once: from the same place it would get stuck again on every start
        self.line(self.T("verdict_head", text=self.T("stay_out_head")))
        self.line(self.T("why_what_label", text=self.T(why)))
        if why == "stay_out_bw":
            self.line(self.T("why_do_label", text=self.T("stay_out_bw_do")))     # (int6c) nothing walked
        else:
            self.line(self.T("why_do_label", text=self.T("stay_out_do_m" if self.mesh_here_ok(n) else "stay_out_do")))
        pos = (r or {}).get("pos")
        if pos:
            self.line(self.T("place_stopped", pos="%.2f,%.2f" % pos))
        if r and r.get("line"):
            for ln in self.raw_lines(r["line"], "why_raw_label"):
                self.line(ln)
        self._unlock_file(lock)
        # (int6c, review should-fix c) barwatch is released on every failure path, as the other actions do (nothing of
        # this menu runs any more: the alive case returned above with the lock and the file kept)
        # (menu int7b, item 4: int6c review note) not while another program runs (it may hold the file for its walk)
        self.release_barwatch(self._quiet_say(), keep=bool(self.busy_now()))
        self.offer_m_or_back(n, "offgraph")
        return False

    def _levels_floor_check(self, m, lf):
        """(U99) Classify a start inside a levels zone via the 3D walkgrid (read-only, cached per spot):
        'single_outdoor' (unique outdoor floor at spot + 1 yd ring -> navdrive levels_single_floor handles it),
        'ambig_indoor' (2+ stacked roofed main-component floors -> meshnav cannot pick floor safely, do not offer m),
        or 'other'. Returns 'other' immediately in synthetic fixtures without walkgrid_dd.npz."""
        ind = _flags_indoors((lf or {}).get("flags1"))
        if ind is None or "x" not in (lf or {}) or "y" not in (lf or {}):
            return "other"
        xy = (float(lf["x"]), float(lf["y"]))
        checker = getattr(self, "levels_floor_checker", None)
        if checker is not None:
            try:
                return str(checker(m, xy, ind) or "other")
            except Exception:       # noqa
                return "other"
        if str(m) != "1453" or self.paths is None:
            return "other"
        root = os.path.dirname(os.path.abspath(self.paths.wowhelper))
        m3d = os.path.join(root, "wowhelper_dev", "mesh3d")
        py = os.path.join(m3d, "venv", "Scripts", "python.exe")
        code = os.path.join(m3d, "code")
        grid = os.path.join(m3d, "out", "walkgrid_dd.npz")
        if not (os.path.isfile(py) and os.path.isdir(code) and os.path.isfile(grid)):
            return "other"
        cache = getattr(self, "_levels_fc_cache", None)
        if cache is None:
            cache = self._levels_fc_cache = {}
        key = (round(xy[0], 3), round(xy[1], 3), int(ind))
        if key in cache:
            return cache[key]
        res = "other"
        try:
            cp = subprocess.run(
                [py, "-B", "-c", LEVELS_FLOOR_PROBE_SRC, code, "%.4f" % xy[0], "%.4f" % xy[1], "1" if ind else "0"],
                capture_output=True, text=True, timeout=10,
            )
            for ln in (cp.stdout or "").splitlines():
                if ln.startswith("LEVELS_FLOOR "):
                    tok = ln.split(None, 1)[1].strip()
                    if tok in ("single_outdoor", "ambig_indoor", "other"):
                        res = tok
                    break
        except Exception:           # noqa
            res = "other"
        cache[key] = res
        return res

    def _place_silent(self, n, action, lf):
        """(int6c, review must-fix 1) place_gate's decision without its screen: None (the start may go on), 'field' (an
        obstacle field: place_gate would only warn) or 'block' (place_gate would refuse)."""
        if self.paths is None or action == "mesh":
            return None
        xy = (lf["x"], lf["y"])
        if action == "hand" and (jennea_inside(n, lf) or self.hand_at_start(n, xy)):
            return None
        hit = self.place_hit(n, xy)
        if hit is None:
            return None
        if hit[0] == "levels" and self._levels_floor_check(n.map_id, lf) == "single_outdoor":
            return None
        if hit[0] == "nogo" and hit[1].get("cat") == "field":
            return "field"
        return "block"

    def _gate_after_wayout(self, n, lock):
        """(int6c, review must-fix 1) After the way out arrived, under the menu lock, before the chosen start: the whole
        gate on the same terms as after a wait, with no question and no wait (the owner's one confirmation covered the
        way out and the start only if nothing new is found): a fresh strip read (unreadable -> refused), strip_ok (life,
        map, water, combat, mount, edit box, window), place_gate with the action at the new place (an obstacle field
        counts too: its warning was not on the confirmation), the latch file, a stop note, nav_stop.flag, the stop
        files, the round mark and the process list (preflight; this menu's own lock does not count). True: the chosen
        start follows. False: the lock is released, barwatch is released (kept while another program runs), the plain
        screen is shown (strip_ok's / place_gate's own, else one list of what was found) and nothing starts."""
        action = getattr(self, "_gate_action", None)
        lf = self.check_life(n)
        self._life = lf
        self._life_stale = False
        reasons = []
        screen = None
        if lf.get("state") != "ok":
            reasons.append(self.T("wayout_gate_noread"))
        elif lf["life"] != "alive" or lf["map"] != n.map_id or not self._strip_clear(lf):
            screen = "strip"
        else:
            pk = self._place_silent(n, action, lf)
            if pk == "block":
                screen = "place"
            elif pk == "field":
                reasons.append(self.T("place_warn_field"))
        keep_bw = False
        if screen is None:
            if blind_flag(self.paths):
                reasons.append(self.T("why_blindgap_what"))
            if os.path.exists(os.path.join(self.paths.logs, "nav_stop.flag")):
                reasons.append(self.T("wayout_gate_stopflag"))
            self._gate_own_lock = lock
            try:
                errs, warns = self.preflight(n.map_id, plain=True)
            finally:
                self._gate_own_lock = None
            keep_bw = bool(self._busy_kind)     # another program may hold BARWATCH_STOP for its own walk
            for e in list(errs) + list(warns):
                if e not in reasons:
                    reasons.append(e)
        if screen is None and not reasons:
            return True
        self._unlock_file(lock)
        if screen is not None:
            # (menu int7b, item 4: int6c review note) the strip / place branch skipped the pre-flight: another program
            # may have started since; it may hold BARWATCH_STOP for its own walk
            keep_bw = bool(self.busy_now())
        self.release_barwatch(self._quiet_say(), keep=keep_bw)
        head = self.T("verdict_head", text=self.T("wayout_gate_head"))
        if screen is not None:
            # strip_ok's / place_gate's own plain screen (the dead screen for a ghost; the key m), with this line under
            # its top line (screen_head)
            self._screen_note = head
            self._after_wayout = True       # (menu int7b, item 4) their 'nothing started' line says the chosen start
            try:
                if screen == "strip":
                    self.strip_ok(n, lf)
                else:
                    self.place_gate(n, action)
            finally:
                self._screen_note = ""
                self._after_wayout = False
            return False
        self.line(head)
        for rs in reasons:
            self.line("  - " + rs)
        if self.T("pre_human_needed_plain") in reasons:
            self._human_needed_guidance(n.map_id)
        self.line(self.T("why_do_label", text=self.T("wayout_gate_do")))
        self.line(self.T("wayout_gate_nothing"))
        self.keys.drain()
        self.wait_key(self.back_prompt())
        return False

    def _strip_clear(self, lf):
        """(int6b) No water, combat, mount, edit box or window in a strip read (the checks of strip_ok, silent)."""
        f1 = flags1_int(lf.get("flags1"))
        if f1 is None:
            return False
        if f1 & (F1_SWIM_BIT | F1_SUBMERGED_BIT | F1_COMBAT_BIT | F1_MOUNTED_BIT):
            return False
        return lf.get("focus", "-") in ("-", "") and lf.get("itype", "0") in ("0", "", "-")

    def portal_watch(self, route):
        """(menu int6, M24) True when round_hold_1453.tsv holds this portal route back (it must be watched)."""
        if not route or self.paths is None:
            return False
        hold, err = read_hold(os.path.join(self.paths.data, HOLD_FILE))
        return bool(hold) and route.get("script", "") in hold

    # (menu int1, 2026-11-27) a live walk starts on Enter after the keyboard was quiet this long; keys
    # that arrive before are discarded and the wait starts again; never quiet within CONFIRM_QUIET_MAX:
    # back without starting (a held Enter auto-repeats and never starts a walk). On a real console the
    # window is at least the keyboard's repeat delay + CONFIRM_REPEAT_MARGIN, so that the first repeat of
    # the Enter that opened the screen (still held) lands inside the first window.
    CONFIRM_QUIET = 0.5
    CONFIRM_QUIET_MAX = 5.0
    CONFIRM_REPEAT_MARGIN = 0.25

    def quiet_window(self):
        """(menu int1) Seconds of one quiet window: CONFIRM_QUIET, longer when the console's repeat delay
        needs it (Windows default delay 0.5 s -> 0.75 s)."""
        try:
            d = getattr(self.keys, "repeat_delay", lambda: None)()
        except Exception:
            d = None
        if d is None:
            return self.CONFIRM_QUIET
        return max(self.CONFIRM_QUIET, float(d) + self.CONFIRM_REPEAT_MARGIN)

    def wait_keys_quiet(self):
        """(menu int1) Wait until no key arrived for one quiet window,
        discarding every key that did. One sleep per window (keys that
        arrive while it sleeps are counted by the next drain). Returns
        False when the keyboard was never quiet within CONFIRM_QUIET_MAX."""
        win = self.quiet_window()
        waited = 0.0
        while True:
            try:
                self.sleep(win)
            except KeyboardInterrupt:
                raise QuitMenu()
            waited += win
            if not self.keys.drain():
                return True
            if waited >= self.CONFIRM_QUIET_MAX - 1e-9:
                return False

    def reminder_text(self):
        """(menu int8, F24) The reminder line of a live confirmation; without a real console (--live-without-console:
        self.no_console) the sentence about Ctrl+C is left out (it cannot stop a walk there)."""
        return self.T("confirm_reminder_nocc" if getattr(self, "no_console", False) else "confirm_reminder")

    def _event_risk(self, n):
        # The Old Town quest is a separate named-only exception. This
        # changes consent, never the geometry or conditions for that entry.
        return navrisk.throne(n) or (getattr(n, "map_id", None) == 1453 and
                                    getattr(n, "npc_id", None) == "4961" and
                                    getattr(self, "_named_start", None) is not None)

    def _confirm_destination(self, n, confirmed=False):
        """Never carry consent across retries or a change of destination."""
        if not self._event_risk(n):
            return confirmed or self.read_confirm()
        if getattr(self.keys, "auto_abort", False):
            self.flash = self.T("hold_throne_room" if navrisk.throne(n) else "risk_cancelled")
            return False
        # Two distinct gestures. Repeated Enter, queued input or a held y
        # cannot answer both prompts. Count elapsed time from the last key.
        for key, expected in (("risk_first", "ENTER"), ("risk_second", "y")):
            self.keys.drain()
            if self.live and not self.wait_keys_quiet():
                self.flash = self.T("confirm_not_quiet", secs="%g" % self.CONFIRM_QUIET_MAX)
                return False
            prompt = self.T(key, name=n.name)
            if self.keys.line_mode:
                k = self.keys.read_line(prompt + " ", self.out).strip().lower()
                ok = k == ("" if expected == "ENTER" else "y")
            else:
                self.line(prompt)
                k = self._get_key()
                ok = k == expected or (expected == "y" and k == "Y")
            if k in ("CTRL_C", "q", "Q"):
                raise QuitMenu()
            if not ok:
                self.flash = self.T("risk_cancelled")
                return False
        self._owner_key_t = self._t_confirm = self.clock()
        return True

    def read_confirm(self):
        """The confirmation answer: Enter or y starts (a dry run and, since
        menu int1, a live walk); the right arrow never starts. Keys typed
        before the screen are discarded; in a live run the keyboard must
        then be quiet for one quiet window (quiet_window(): CONFIRM_QUIET
        seconds or more) before a key counts (a typed-ahead or held Enter
        never starts a walk)."""
        self.keys.drain()
        if self.live and not self.wait_keys_quiet():
            self.flash = self.T("confirm_not_quiet", secs="%g" % self.CONFIRM_QUIET_MAX)
            return False
        if getattr(self, "_named_start", None) is not None:
            return self._read_confirm_named()
        if not self.keys.line_mode:
            # (menu int8, F24) the key words only where keys are read one by one; --lines has its typed prompt below
            self.line(self.T("confirm_keys_live") if self.live else self.T("confirm_keys"))
        if self.keys.line_mode:
            ans = self.keys.read_line(self.T("prompt_confirm_live" if self.live else "prompt_confirm")
                                      + " ", self.out).strip().lower()
            if ans == "q":
                raise QuitMenu()
            if self.live:
                if ans in ("", "y", "yes"):
                    self._owner_key_t = self.clock()        # (startchecks) the owner's answer in this console
                    self._t_confirm = self.clock()          # (menu int6, M09) the result's seconds count from here
                    return True
                if ans not in ("n", "b"):
                    self.flash = self.T("confirm_line_back", text=ans)
                return False
            return ans in ("", "y", "yes")
        said_right = False
        while True:
            k = self._get_key()      # (menu int5, C)
            if k == "CTRL_C" or k in ("q", "Q"):
                raise QuitMenu()
            if k in ("y", "Y", "ENTER"):
                self._owner_key_t = self.clock()            # (startchecks) the owner's key in this console
                self._t_confirm = self.clock()              # (menu int6, M09)
                return True
            if k == "RIGHT":
                # (menu ui3, 2026-11-27) the right arrow goes in on the lists, but never starts a walk here
                if not said_right:
                    self.line(self.T("confirm_right_ignored", start="Enter"))
                    said_right = True
                continue
            if k in ("ESC", "BACK", "LEFT", "n", "N"):
                return False

    def _read_confirm_named(self):
        """(avoid_named) The confirmation of a walk into a keep-away area (self._named_start; read_confirm has
        drained the keys and waited for the quiet window): only a typed y starts it. One by one: y / Y starts; Enter
        and the right arrow do not (one line says to type y); Esc, Backspace, the left arrow, n and b go back; q and
        Ctrl+C leave the menu. --lines: only the answer y (or yes) starts; an empty line (Enter alone) and every other
        answer go back with one line."""
        if self.keys.line_mode:
            ans = self.keys.read_line(self.T("named_prompt_lines") + " ", self.out).strip().lower()
            if ans == "q":
                raise QuitMenu()
            if ans in ("y", "yes"):
                self._owner_key_t = self.clock()
                self._t_confirm = self.clock()
                return True
            if ans not in ("n", "b"):
                self.flash = self.T("named_line_back", text=ans)
            return False
        self.line(self.T("named_confirm_keys"))
        said = False
        while True:
            k = self._get_key()
            if k == "CTRL_C" or k in ("q", "Q"):
                raise QuitMenu()
            if k in ("y", "Y"):
                self._owner_key_t = self.clock()
                self._t_confirm = self.clock()
                return True
            if k in ("ENTER", "RIGHT"):
                if not said:
                    self.line(self.T("named_enter_ignored"))
                    said = True
                continue
            if k in ("ESC", "BACK", "LEFT", "n", "N", "b", "B"):
                return False

    def _now_text(self):
        return datetime.datetime.fromtimestamp(self.clock()).strftime("%Y-%m-%d %H:%M:%S")

    def run_dry(self, n, action, cmd, log, extra_cmd=None):
        t = self._now_text()
        text = subprocess.list2cmdline(cmd)
        if extra_cmd:
            # (menu b3) a hand route: the go, then the script (shown only)
            text += " && " + subprocess.list2cmdline(extra_cmd)
        row = {"t_start": t, "t_end": t, "map_id": n.map_id, "npc_id": n.npc_id,
               "action": action, "command": text,
               "log_name": log, "verdict": "dryrun"}
        append_tsv(self.paths.runs_file(True), RUN_COLUMNS, row)
        self.line(self.T("dry_done"))
        self.line("  " + subprocess.list2cmdline(cmd))
        if extra_cmd:
            self.line("  " + subprocess.list2cmdline(extra_cmd))
        self.line(self.T("dry_logged", file=self.paths.runs_file(True)))
        self.wait_key(self.back_prompt())       # (menu int6, M09) back to this NPC's page
        return row

    # --- live
    @staticmethod
    def _lock_pid(lock):
        try:
            with open(lock, "r", encoding="utf-8") as f:
                return int((f.read().split() or ["0"])[0])
        except (OSError, ValueError):
            return 0

    def _lock_stale(self, lock):
        """True when the lock file is proven left over: its menu has ended,
        or it cannot be read and is older than 10 s (a lock being written
        right now is not stale)."""
        pid = self._lock_pid(lock)
        if pid:
            if pid == os.getpid():
                return True
            return not pid_alive(pid)
        try:
            return time.time() - os.path.getmtime(lock) > 10
        except OSError:
            return False

    def _release_mutex(self):
        mx = getattr(self, "_live_mutex", None)
        if mx is not None:
            self._live_mutex = None
            mx.release()

    def _unlock_file(self, lock):
        """Retry a sharing violation only for the marker created by this menu."""
        marker = getattr(self, "_walk_marker", None)
        if marker and marker[0] != lock:
            return
        try:
            if not lock or not marker:
                return
            # Readers may briefly hold the file on Windows. Keep the menu
            # mutex for the entire retry, rechecking identity after each wait.
            for delay in (0., .025, .05, .1):
                if delay:
                    self.sleep(delay)
                try:
                    with open(lock, "rb") as f:
                        st = os.fstat(f.fileno())
                        if (st.st_dev, st.st_ino) != marker[1] or f.read(128).rstrip(b"\r\n") != marker[2]:
                            return
                    os.remove(lock)
                    return
                except FileNotFoundError:
                    return
                except OSError:
                    continue
        finally:
            self._walk_marker = None
            self._release_mutex()

    def _take_lock(self):
        """Create the menu lock atomically (backed by Windows Named Mutex when live).
        Returns its path, or None when another menu holds it (a lock proven stale is replaced once)."""
        use_mx = getattr(self, "_use_os_mutex", False) and not navlock.env_skip_flag()
        mx = None
        if use_mx:
            mx = navlock.NamedMutex(navlock.MENU_MUTEX)
            if not mx.try_acquire(0):
                return None
        lock = self.paths.lock_file()
        for attempt in (1, 2):
            try:
                fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                if attempt == 1 and (self._lock_stale(lock) or (mx is not None and mx.was_abandoned)):
                    try:
                        os.remove(lock)
                    except OSError:
                        if mx is not None:
                            mx.release()
                        return None
                    continue
                if mx is not None:
                    mx.release()
                return None
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    owner = "%d %s" % (os.getpid(), self._now_text())
                    f.write(owner + "\n")
                    st = os.fstat(f.fileno())
            except BaseException:
                if mx is not None:
                    mx.release()
                raise
            self._walk_marker = (lock, (st.st_dev, st.st_ino), owner.encode("utf-8"))
            self._live_mutex = mx
            return lock
        if mx is not None:
            mx.release()
        return None

    def _executor_name(self):
        p = os.path.join(self.paths.nav, "config.json")
        try:
            with open(p, "r", encoding="utf-8-sig") as f:
                return os.path.basename(str(json.load(f).get("exe") or "")).lower()
        except Exception:
            return ""

    def _latch_pos_hint(self, m):
        """Best-effort already-read (x, y) on map m for position_latch auto-clear (zero extra HUD reads)."""
        lf = getattr(self, "_life", None)
        if isinstance(lf, dict) and lf.get("state") == "ok" and str(lf.get("map")) == str(m):
            if "x" in lf and "y" in lf:
                return (lf["x"], lf["y"])
        h = getattr(self, "here", None)
        if isinstance(h, dict) and str(h.get("map")) == str(m) and "x" in h and "y" in h:
            return (h["x"], h["y"])
        return None

    def _has_active_safety_latch(self):
        act = safety_latch.read_active(logs_dir=self.paths.logs)
        return bool(act and not act.get("legacy_blind_flag"))

    def preflight(self, m, plain=False):
        """The checks before a start: (errors, warnings). (menu int6) plain (the interactive menu's gate, the dead /
        rez screens): the owner's words, no file names; another walking program / a round / another menu's walk sets
        self._busy_kind (round / menu / walker / tidy) so that the gate can wait for it (M18); BARWATCH_STOP is no
        warning there (M29); nav_stop.flag is the gate's own question (M06); a lock left by a closed menu is one plain
        warning (M19). plain False (the rounds): the old texts, byte for byte."""
        errs, warns = [], []
        self._busy_kind = ""
        self._busy_errs = []
        nav = self.paths.nav
        if not os.path.exists(self.paths.bash):
            errs.append(self.T("pre_no_bash", file=self.paths.bash))
        has_hn_err = False
        ev_sl = safety_latch.evaluate(
            mode="interactive" if plain else "batch",
            map_id=m,
            pos=self._latch_pos_hint(m),
            logs_dir=self.paths.logs,
            now=self.clock(),
            auto_clear=False,
        )
        if ev_sl["blocked"] and ev_sl["reason"] != "legacy_blind_flag":
            errs.append(self.T("pre_human_needed_plain") if plain else ev_sl["message"])
            has_hn_err = True
        hn = os.path.join(nav, str(m), "HUMAN_NEEDED.txt")
        if os.path.exists(hn):
            try:
                with open(hn, "r", encoding="utf-8", errors="replace") as f:
                    txt = f.read().strip()
            except OSError:
                txt = ""
            if not (plain and has_hn_err):
                errs.append(self.T("pre_human_needed_plain") if plain else self.T("pre_human_needed", file=hn, text=txt[:600]))
        for p in (os.path.join(nav, "STOP"), os.path.join(nav, str(m), "STOP")):
            if os.path.exists(p):
                errs.append(self.T("pre_stop_file_plain") if plain else self.T("pre_stop_file", file=p))
        flag = os.path.join(self.paths.logs, "nav_stop.flag")
        if os.path.exists(flag) and not plain:
            errs.append(self.T("pre_stop_flag", file=flag))
        bw = os.path.join(self.paths.wowhelper, "BARWATCH_STOP")
        if os.path.exists(bw) and not plain:
            warns.append(self.T("pre_barwatch_stop", file=bw))
        # (menu b5 review) a batch round (menu_round_batch.sh) or a --hand-round of another process: between two
        # of its walks no navgo runs, so the process list alone does not show it
        rm = os.path.join(self.paths.data, ROUND_MARK)
        if os.path.exists(rm):
            tok, what = _read_mark(rm)
            if tok and tok != getattr(self, "own_round_mark", None):
                alive = getattr(self, "mark_alive", None) or (lambda t: round_mark_alive(t, self.paths.bash))
                if alive(tok):
                    if plain:
                        self._busy_kind = self._busy_kind or "round"
                        errs.append(self.T("busy_what", who=self.T("busy_who_round")))
                        self._busy_errs.append(errs[-1])
                    else:
                        errs.append(self.T("pre_round_running", file=rm, mark=tok, what=what))
        lock = self.paths.lock_file()
        own = getattr(self, "_gate_own_lock", None)
        if plain and own and own == lock and os.path.exists(lock) and self._lock_pid(lock) == os.getpid():
            pass    # (int6c) the check after the way out: this menu's own lock, held for the start that follows
        elif os.path.exists(lock):
            if self._lock_stale(lock):
                warns.append(self.T("pre_cut_walk") if plain else self.T("pre_stale_lock", file=lock))
            elif plain:
                tidy = self.other_menu_tidy(lock)
                self._busy_kind = self._busy_kind or ("tidy" if tidy is not None else "menu")
                errs.append(self.T("busy_tidy", secs=tidy) if tidy is not None
                            else self.T("busy_what", who=self.T("busy_who_menu")))
                self._busy_errs.append(errs[-1])
            else:
                errs.append(self.T("pre_menu_lock", pid=self._lock_pid(lock) or "?"))
        procs = None
        if self.proc_lister is default_proc_lister:
            procs = psutil_proc_lister(for_busy_gate=True)
        if procs is None:
            procs = self.proc_lister()
        if procs is None:
            # without the process list nobody can tell whether another walk
            # runs: refuse (it used to be a warning that one y passed)
            errs.append(self.T("pre_proc_unknown"))
        else:
            busy = busy_names(procs, self._executor_name())
            if getattr(self, "_use_os_mutex", False) and not navlock.env_skip_flag():
                excl = []
                if plain and own and own == lock:
                    excl.append(navlock.MENU_MUTEX)
                # barwatch.exe continuously holds EXEC_MUTEX (Local\WowHelperDriver) during normal
                # play and is stopped AFTER preflight via BARWATCH_STOP; exclude EXEC_MUTEX while
                # barwatch.exe is in procs so normal walks/rounds are never blocked by barwatch.
                if any((n or "").lower() == "barwatch.exe" for n, _cl in procs):
                    excl.append(navlock.EXEC_MUTEX)
                mbusy = navlock.busy_mutexes(exclude=excl)
                if mbusy:
                    busy = sorted(set(busy + mbusy))
            if busy:
                if plain:
                    if not self._busy_kind:
                        self._busy_kind = "walker"
                        errs.append(self.T("busy_what", who=self.T("busy_who_walker")))
                        self._busy_errs.append(errs[-1])
                else:
                    errs.append(self.T("pre_busy", names=", ".join(busy)))
        return errs, warns

    def other_menu_tidy(self, lock):
        """(menu int6, M18) Seconds another live menu's walk has been tidying up (its menu_bg_walk.json names that
        menu's pid), or None (that menu is walking, or no such file)."""
        try:
            with open(self._bg_state_path(), "r", encoding="utf-8") as f:
                st = json.load(f)
            if int(st.get("pid", 0)) != self._lock_pid(lock):
                return None
            age = self._age_s(st.get("t_early", "") or st.get("written", ""))
            return int(age) if age is not None and age >= 0 else 0
        except (OSError, ValueError, TypeError, AttributeError):
            return None

    def busy_now(self):
        """(menu int6, M18) The kind of program that controls the character now ('' none): the plain pre-flight's
        busy checks only (a round, another menu, a walking program)."""
        errs, warns = self.preflight(LAUNCHER_MAPS[0], plain=True)
        return self._busy_kind

    def run_live(self, n, action, cmd, log):
        lock = self._live_gate(n)
        if lock is None:
            return None
        self._record_departure(n, action, log)
        self._ui6e_live = early_on()        # (menu ui6e) the result screen at the final result line
        self._protect_output = self.live and getattr(self, "_plain_on", False) and action in ("visit", "go")
        try:
            try:
                row, alive = self._live_walk(n, action, cmd, log, lock)
            finally:
                self._protect_output = False
                self._ui6e_live = False
                self._walk_now_done()
            if row is None:
                return None
            self._bw_release_carry()
            screen = getattr(self, "_walk_output", None)
            if screen is not None:
                if getattr(self, "_bg_walk", None) is not None:
                    screen.before_input()
                else:
                    self._walk_output = None
                    screen.finish(self)
            # Keys pressed during the walk must not answer the result screen.
            self.keys.drain()
            self._end_of_action(n, action)
            self._bw_release_carry()
            return row
        finally:
            screen, self._walk_output = getattr(self, "_walk_output", None), None
            if screen is not None:
                self._bw_release_carry()
                screen.finish(self)

    def _release(self, lock, proc):
        # the lock stays while the launcher lives (only an error that
        # escaped the watch loop can get here with it still running)
        if proc is None or proc.poll() is not None:
            self._unlock_file(lock)
            return False
        return True

    def _live_gate(self, n):
        """(split out in menu b3) Preflight, warnings and the menu lock.
        Returns the lock path, or None (refused; the screen was shown).
        (menu ui6e) Before everything: a walking program of this menu still finishing (an early result) is waited
        for (one refreshed line; Esc / q cancels: None, back to the page), its row written; then the checks below
        run as always (its processes have ended, so the process list sees only foreign programs).
        (menu int6) M05: the round-25 latch file asks the owner (y moves it to logs/nav2, then the start goes on);
        M02: a stop note asks (y clears it and the start goes on unless the character still stands where it stopped);
        M06: nav_stop.flag asks (y moves it away); M18: another program in control: the plain pair, then the menu
        looks every BUSY_POLL_S and says when it has ended (Enter starts). A y / Enter here is the owner's key in this
        console (the short still-read timing)."""
        self._gate_key_t = None     # (startchecks) set below only when this gate lets the action start
        # (menu int5) the mark of the owner's key is used by this gate only (a refused gate uses it up too): a later
        # gate never sees the key of an earlier screen; the warning page below may set a fresh one
        kt, self._owner_key_t = getattr(self, "_owner_key_t", None), None
        self._departure_key_t = kt
        self._departure_wayout = ""
        self._in_note_wait = True   # (menu int5, D) no int3_note_later here: this gate's note screen / pre-flight follows
        hold, self._bw_hold = getattr(self, "_bw_hold", False), True    # (menu int7, H) this start is asked for
        self._bg_waited = False
        try:
            waited = self._bg_wait(queue_guard=True)
        finally:
            self._in_note_wait = False
            self._bw_hold = hold
        if not waited:
            return None
        # A pending order may finish while the owner reads the confirmation,
        # or on _bg_wait's first poll. A deferred HUD read still belongs to
        # that queued start and must void it when the refresh fails.
        bg_waited = bool(getattr(self, "_bg_waited", False) or getattr(self, "_life_after_wait", False))
        self._bg_orphan()       # (menu ui6e fix) a walk an earlier menu left, ended since: its row (never blocks)
        self._orphan_cut()      # (menu int6, M19) a walk whose menu window was closed: its row (never blocks)
        auto = getattr(self.keys, "auto_abort", False)
        if (getattr(self, "_plain_on", False) and not auto and self.stay_on() and self.stay_read() is not None
                and (getattr(self, "_life", None) or {}).get("state") != "ok"):
            # (menu int7b, item 4: int6c review note; the setting interactive_stay_at_npc on only) the strip could not be
            # read at the confirmation, so the stay check never ran: the first pass reads it now
            self._life_after_wait = True
        # (menu int6b, review must-fix) one pass = the whole gate from its top. After a wait for another program
        # (waited) the next pass reads the strip again (check_life, strip_ok, place_gate), asks again about the latch
        # file, a stop note, nav_stop.flag and the STOP file the menu left, and looks at the process list again: the
        # other program may have moved, drowned or killed the character or left a flag. When a pass after a wait
        # finds nothing in the way, the owner is asked again (busy_gone + read_confirm: a fresh deliberate key after
        # a quiet window), and one more full pass runs after that key; only a pass after that key lets the start go.
        waited = False          # a wait for another program happened since the last fresh key
        after_key = False       # the owner's fresh key after that wait was given (the pass that follows decides)
        while True:
            if (getattr(self, "_life_after_wait", False) or waited or bg_waited) and not auto:
                # (menu int6, M03) the strip was not read before the confirmation because this menu's own last walk
                # was still finishing; (int6b) or another program ran while the menu waited: read it now (a ghost ->
                # the dead screen; another map, water, combat, mounted, an edit box, a window -> refused; a no-go area
                # / the mage tower -> refused with the key m)
                self._life_after_wait = False
                had_qwait = waited or bg_waited
                bg_waited = False
                lf = self.check_life(n)
                self._life = lf
                self._life_stale = False
                if had_qwait and lf.get("state") == "fail":
                    # (r10) Game closed or strip unreadable after a queued wait: void so it never fires later.
                    self._queue_void("queue_wait_game_gone")
                    self.keys.drain()
                    self.wait_key(self.back_prompt())
                    return None
                if lf.get("state") == "ok":
                    if not self.strip_ok(n, lf):
                        return None
                    # (int6c, review should-fix a) the place check runs once, inside stay_recheck, with the action
                    if not self.stay_recheck(n):
                        return None
                    if getattr(self, "_stay_unconfirmed", False):
                        # (int6c, review must-fix 2) the way out was not on the confirmation the owner answered: the
                        # confirmation again with its line, a fresh key after the quiet window, then the whole gate
                        # once more from its top (the strip read after that key)
                        if not self._stay_reconfirm(n):
                            return None
                        t = getattr(self, "_owner_key_t", None)
                        self._departure_key_t = t
                        self._owner_key_t = None
                        kt = t if t is not None else self.clock()
                        waited, after_key = True, True
                        continue
            bf = blind_flag(self.paths)
            if bf:
                t = None if auto else self._blind_gate(n, bf)
                if t is None:
                    if auto:
                        self.line(self.T("pre_refused"))
                        self.line("  - " + self.T("warn_blindflag"))
                        self.keys.drain()
                        self.wait_key()
                    return None
                kt = t
            if os.path.exists(self.stop_note_path(n.map_id)) and not auto:
                # (2026-12-02 owner ruling, item #8): stop-note Q&A removed; auto-archive the stop note when no
                # other walking program / round runs, then continue without prompting.
                t = self._note_gate(n)
                if t is None:
                    return None
                kt = t
            flag = os.path.join(self.paths.logs, "nav_stop.flag")
            if os.path.exists(flag) and not auto:
                t = self._stopflag_gate(flag)
                if t is None:
                    return None
                kt = t
            if not auto:
                t = self._menu_stop_gate()
                if t is False:
                    return None
                if t is not None:
                    kt = t
            errs, warns = self.preflight(n.map_id, plain=True)
            busy = self._busy_kind
            for wv in warns:
                self.line(self.T("warn_prefix") + wv)
            if errs:
                self.line(self.T("pre_refused"))
                for e in errs:
                    self.line("  - " + e)
                if self.T("pre_human_needed_plain") in errs:
                    self._human_needed_guidance(n.map_id)
                if busy and errs == self._busy_errs and not auto:
                    self.line(self.T("why_do_label", text=self.T("busy_do")))
                    if not self._busy_wait():
                        return None
                    waited, after_key = True, False
                    continue        # (int6b) the whole gate again, from its top
                self.keys.drain()
                self.wait_key()
                return None
            if waited and not after_key:
                # (int6b) nothing in the way after the wait: the owner's fresh key (quiet window first), then one
                # more full pass (the strip, the flags and the process list read after that key)
                self.line(self.T("busy_gone"))
                if not self.read_confirm():
                    return None
                t = getattr(self, "_owner_key_t", None)
                self._departure_key_t = t
                self._owner_key_t = None
                kt = t if t is not None else self.clock()
                after_key = True
                continue
            break
        if warns and not self.read_warn_confirm():
            return None
        if warns:
            self._departure_key_t = getattr(self, "_owner_key_t", None)
        lock = self._take_lock()
        if lock is None:
            self.line(self.T("pre_refused"))
            self.line("  - " + self.T("busy_what", who=self.T("busy_who_menu")))
            self.keys.drain()
            self.wait_key()
            return None
        # (startchecks) the time of the owner's last answer in this console (the confirmation, or the warning page):
        # the first navgo_wait.sh start of this action may use the short still-read timing (fast_wait_env)
        # (menu int5) a key of the warning page (read_warn_confirm) is newer than the one that reached the gate
        okt = getattr(self, "_owner_key_t", None)
        self._gate_key_t = okt if okt is not None else kt
        self._owner_key_t = None
        if getattr(self, "_plain_on", False) and not auto:
            # (stay_window, B5) the window this menu left open (strip_ok let the start go on because it is that window):
            # closed first, one fresh read; no window in a good read: the record goes
            cl = getattr(self, "_close_left", None)
            self._close_left = None
            if cl:
                if not self.close_left_window(n, cl, lock):
                    self._gate_key_t = None
                    return None
            elif (getattr(self, "_life", None) or {}).get("state") == "ok" and \
                    (self._life.get("itype", "0") or "0") in ("0", "-"):
                self.window_left_drop()
        if getattr(self, "_plain_on", False) and not auto:
            sp = getattr(self, "_stay_plan", None)
            self._stay_plan = None
            if sp:
                # (int6b, should-fix 1a) the way out of the last stand first; the chosen start only after it arrived
                if not self.stay_walk_out(n, sp, lock):
                    self._gate_key_t = None
                    return None
                # (int6c, review must-fix 1) the way out was a program of its own: the whole gate runs again at the new
                # place before the chosen start (the strip, the place with the action, the latch, the stop note,
                # nav_stop.flag, the stop files, the round mark, the process list). The owner confirmed both steps on
                # one screen, so the chosen start follows without a second key only when every check passed; any
                # finding releases the lock and barwatch, shows its plain screen and starts nothing.
                self._gate_key_t = None     # the owner's key is older than the way out: the normal still-read timing
                if not self._gate_after_wayout(n, lock):
                    return None
            else:
                self.stay_drop()        # (int6b) this start moves the character: the remembered stand goes
        return lock

    def _yes_screen(self, question, prompt, enter, right, allow_o=None):
        """(menu int6) One y screen of the gate: read_note_answer's protection (keys typed before and in the first half
        second discarded); True on y. allow_o: a callable printed on 'o' (the program's own words), then the question again."""
        answer = self.read_note_answer(question=question, prompt=prompt, enter=enter, right=right, raw=allow_o)
        if answer is True:
            self._departure_key_t = self.clock()
        return answer

    def _round_target(self, n, ids=()):
        """Passive per-order hook. A round owns one lock across multiple orders."""
        pass

    def _record_departure(self, n, action, log, approach=""):
        """Associate the last accepted menu input and this lock's way out with this single-target trip."""
        if not getattr(self, "_plain_on", False):
            return
        try:
            key = getattr(self, "_departure_key_t", None)
            confirmed = datetime.datetime.fromtimestamp(key).isoformat(timespec="microseconds") if key is not None else ""
            row = dict(map_id=n.map_id, npc_id=n.npc_id, action=action, log_name=log, approach_log=approach or "",
                       confirmed_at=confirmed, wayout_log=getattr(self, "_departure_wayout", ""))
            os.makedirs(self.paths.logs, exist_ok=True)
            append_tsv(os.path.join(self.paths.logs, "menu_departures.tsv"),
                       ("map_id","npc_id","action","log_name","approach_log","confirmed_at","wayout_log"),row)
        except (OSError, ValueError, OverflowError, TypeError):
            pass  # Telemetry does not handle or block the walk.

    def _then_quiet(self):
        """(menu int6, M02 / M05 / M06) After the owner's y on a gate screen the start goes on: one quiet window (a held
        key never starts it), then the owner's key time. None (with one line) when the keyboard was never quiet."""
        self.keys.drain()
        if not self.wait_keys_quiet():
            self.line(self.T("retry_not_quiet", secs="%g" % self.CONFIRM_QUIET_MAX))
            self.keys.drain()
            self.wait_key(self.back_prompt())
            return None
        return self.clock()

    def _blind_gate(self, n, bf):
        """(menu int6, M05) The round-25 latch file (nav_blind.flag) at a live start: the plain pair; y (interactive live
        only, and only while no walking program runs) moves it to logs/nav2/nav_blind_<stamp>_cleared_by_owner.flag
        (copy, compare, delete) and the start goes on; n / Esc: back, the flag stays. Returns the key time or None.
        (menu int7, A) The flag and a stop note of the same capture gap (its key blindgap) are one question and one y
        (_blind_ask): both are moved, then the start goes on after one quiet window."""
        if not self._blind_ask(n, bf):
            self.keys.drain()
            self.wait_key(self.back_prompt())
            return None
        return self._then_quiet()

    def _human_needed_guidance(self, m):
        """Print plain reason and concrete next-step guidance whenever pre_human_needed_plain blocks a start."""
        nkey, ntxt = self._note_key_txt(m)
        if nkey:
            for ln in self.plain_head(nkey, ntxt):
                self.line(ln)
        key = "pre_human_needed_offgraph_do" if nkey == "offgraph" else "pre_human_needed_other_do"
        if self.T.has(key):
            self.line(self.T(key))

    def _note_key_txt(self, m):
        """(menu int7, A) (plain key, text) of the stop note of map m as offer_clear_note derives them; ('', '') when
        there is none."""
        hn = self.stop_note_path(m)
        if not os.path.exists(hn):
            return "", ""
        txt = self._read(hn)
        mh = RX_HARD.search(txt)
        return (plain_reason("hard_stop", mh.group(1), mh.group(2)) if mh else "") or "unknown", txt

    def _blind_ask(self, n, bf):
        """(menu int7, A / B) One question for one capture gap: the flag bf (path, first line) and, when the stop note of
        the NPC's map is about the same stop (key blindgap), that note too. The plain pair is printed unless the screen
        above has just printed it (self._plain_last == blindgap). y (only while no walking program runs): the flag is
        moved (copy, compare, delete), the note is read again and moved the same way when it is still a blindgap note;
        one line says what was moved. Returns True when both are gone (the caller goes on), False otherwise (the lines
        said why; nothing was started)."""
        nkey, ntxt = self._note_key_txt(n.map_id)
        both = nkey == BLIND_WORD
        self.line("")
        if getattr(self, "_plain_last", None) != BLIND_WORD:
            self.line(self.T("why_what_label", text=self.T("why_blindgap_what")))
            self.line(self.T("why_do_label", text=self.T("blind_do_both" if both else "blind_do_menu")))
        raw = (lambda: [self.line(x) for x in self.raw_lines(ntxt, "note_text_label")]) if both else None
        if not self._yes_screen("blind_question_both" if both else "blind_question",
                                "blind_prompt_line_both" if both else "blind_prompt_line",
                                "blind_enter_ignored", "blind_right_ignored", allow_o=raw):
            self.line(self.T("blind_kept_both" if both else "blind_kept"))
            return False
        if self.busy_now():
            self.line(self.T("pre_refused"))
            self.line("  - " + self.T("busy_what", who=self.T("busy_who_" + self._busy_who(self._busy_kind))))
            self.line(self.T("blind_kept_both" if both else "blind_kept"))
            return False
        ok, dest, err = self._archive(bf[0], BLIND_ARCHIVE)     # blind_flag: (path, first line)
        if not ok:
            self.line(self.T("blind_move_failed", err=err))
            return False
        if both and self._note_key_txt(n.map_id)[0] == BLIND_WORD:
            stamp = datetime.datetime.fromtimestamp(self.clock()).strftime("%m%d_%H%M%S")
            ok, dest, err = move_stop_note(self.stop_note_path(n.map_id), self.paths.logs, stamp)
            if not ok:
                self.line(self.T("blind_moved"))
                self.line(self.T("note_clear_failed_plain", err=err))
                return False
            self.line(self.T("blind_both_moved"))
            self._drop_note_flash()
            self._note_key, self._note_txt = BLIND_WORD, ntxt
            return True
        self.line(self.T("blind_moved"))
        return not os.path.exists(self.stop_note_path(n.map_id)) or self._note_key_txt(n.map_id)[0] != BLIND_WORD

    def _blind_note_ask(self, n):
        """(menu int7b, item 2: the main session's decision) A stop note about a capture gap (key blindgap) whose flag file
        is not there: never cleared without the owner. ONE question in true words (the menu knows only that the flag file
        is not there; it never says that somebody looked): the plain pair (unless the screen above has just said what
        happened), o = the note's words; y (interactive live only, and only while no walking program runs) moves the
        note (copy, compare, delete) with one line; n / Esc: the note stays. Returns None (not this case: no note, not a
        blindgap note, the flag is there, or another program may run now: the normal note screen says why), True (moved)
        or False (kept or refused; the lines said why; nothing was started)."""
        nkey, ntxt = self._note_key_txt(n.map_id)
        self._blind_note_busy = False
        if nkey != BLIND_WORD or blind_flag(self.paths) or not self.live or getattr(self.keys, "auto_abort", False):
            return None
        if self.note_others_running(n.map_id):
            return None     # another program may run (the note may be its own): the normal note screen says why
        self.line("")
        if getattr(self, "_plain_last", None) != BLIND_WORD:
            self.line(self.T("why_what_label", text=self.T("blind_note_what")))
        self.line(self.T("why_do_label", text=self.T("blind_note_do")))
        raw = lambda: [self.line(x) for x in self.raw_lines(ntxt, "note_text_label")]     # noqa: E731
        if not self._yes_screen("blind_note_question", "blind_note_prompt_line", "blind_note_enter_ignored",
                                "blind_note_right_ignored", allow_o=raw):
            self.line(self.T("note_kept_plain"))
            return False
        if self.busy_now():
            self._blind_note_busy = True
            self.line(self.T("pre_refused"))
            self.line("  - " + self.T("busy_what", who=self.T("busy_who_" + self._busy_who(self._busy_kind))))
            self.line(self.T("note_kept_plain"))
            return False
        if self._note_key_txt(n.map_id)[0] != BLIND_WORD:
            self.line(self.T("note_kept_plain"))        # changed while the question was open: not this note any more
            return False
        stamp = datetime.datetime.fromtimestamp(self.clock()).strftime("%m%d_%H%M%S")
        ok, dest, err = move_stop_note(self.stop_note_path(n.map_id), self.paths.logs, stamp)
        if not ok:
            self.line(self.T("note_clear_failed_plain", err=err))
            return False
        self.line(self.T("blind_note_moved"))
        self._drop_note_flash()
        self._note_key, self._note_txt = BLIND_WORD, ntxt
        return True

    def _busy_who(self, kind):
        return {"round": "round", "menu": "menu", "tidy": "menu"}.get(kind, "walker")

    def _archive(self, src, pattern):
        """(menu int6, M05 / M06) Move a flag file to logs/nav2/<pattern % stamp>: copy, compare, then delete (as
        move_stop_note). (ok, dest, err)."""
        stamp = datetime.datetime.fromtimestamp(self.clock()).strftime("%m%d_%H%M%S")
        dest = os.path.join(self.paths.logs, pattern % stamp)
        try:
            with open(src, "rb") as f:
                data = f.read()
            if os.path.exists(dest):
                return False, dest, "exists"
            with open(dest, "wb") as f:
                f.write(data)
            with open(dest, "rb") as f:
                if f.read() != data:
                    return False, dest, "compare"
            os.remove(src)
            return True, dest, ""
        except OSError as e:
            return False, dest, str(e)

    def _stopflag_gate(self, flag):
        """(menu int6, M06) nav_stop.flag at a live start: a walking program runs -> it is that program's (refused with
        the M18 pair); else the question; y moves the flag away (logs/nav2/nav_stop_<stamp>_cleared_by_owner.flag) and
        the start goes on. Returns the key time or None."""
        self.line("")
        if self.busy_now():
            self.line(self.T("stopflag_busy"))
            self.line(self.T("why_do_label", text=self.T("busy_do_short")))
            self.keys.drain()
            self.wait_key(self.back_prompt())
            return None
        # (menu int8, F27) the same pair as the STOP and capture-gap screens, then the question
        self.line(self.T("why_what_label", text=self.T("stopflag_what")))
        self.line(self.T("why_do_label", text=self.T("stopflag_do")))
        if not self._yes_screen("stopflag_question", "stopflag_prompt_line", "stopflag_enter_ignored",
                                "stopflag_right_ignored"):
            self.line(self.T("stopflag_kept"))
            self.keys.drain()
            self.wait_key(self.back_prompt())
            return None
        ok, dest, err = self._archive(flag, STOPFLAG_ARCHIVE)
        if not ok:
            self.line(self.T("stopflag_move_failed", err=err))
            self.keys.drain()
            self.wait_key(self.back_prompt())
            return None
        self.line(self.T("stopflag_moved"))
        return self._then_quiet()

    def _menu_stop_gate(self):
        """(int6b, review note) data/nav/STOP written by a menu at Ctrl+C + y (its first line 'navmenu stop <pid> ...')
        whose menu has ended (a crash, the window closed): the plain pair and a y question (as nav_stop.flag, M06); y,
        while no walking program runs, moves it to logs/nav2/nav_STOP_<stamp>_cleared_by_owner.txt (copy, compare,
        delete) and the start goes on after one quiet window. A STOP of a menu that still runs, of this menu, or
        without that line: None (the pre-flight refuses as before). Returns None (nothing asked), False (refused; the
        screen said why) or the key time."""
        sp = os.path.join(self.paths.nav, "STOP")
        if not os.path.exists(sp):
            return None
        m = MENU_STOP_RX.search(self._read(sp))
        if not m:
            return None
        pid = int(m.group(1))
        if pid == os.getpid() or pid_alive(pid):
            return None
        self.line("")
        self.line(self.T("why_what_label", text=self.T("menustop_what")))
        self.line(self.T("why_do_label", text=self.T("menustop_do")))
        if not self._yes_screen("menustop_question", "menustop_prompt_line", "menustop_enter_ignored",
                                "menustop_right_ignored"):
            self.line(self.T("menustop_kept"))
            self.keys.drain()
            self.wait_key(self.back_prompt())
            return False
        if self.busy_now():
            self.line(self.T("pre_refused"))
            self.line("  - " + self.T("busy_what", who=self.T("busy_who_" + self._busy_who(self._busy_kind))))
            self.line(self.T("menustop_kept"))
            self.keys.drain()
            self.wait_key(self.back_prompt())
            return False
        ok, dest, err = self._archive(sp, MENU_STOP_ARCHIVE)
        if not ok:
            self.line(self.T("menustop_move_failed", err=err))
            self.keys.drain()
            self.wait_key(self.back_prompt())
            return False
        self.line(self.T("menustop_moved"))
        t = self._then_quiet()
        return t if t is not None else False

    def _note_gate(self, n):
        """(2026-12-02 owner ruling, item #8) A stop note at the gate: auto-archive it without Q&A when no other
        walking program / round runs, and continue starting immediately. Keeps the note and refuses if busy."""
        if not self.offer_clear_note(n.map_id, allow_m=False):
            self.keys.drain()
            self.wait_key(self.back_prompt())
            return None
        return self.clock()

    def game_alive(self):
        """(r10) True when WoW is running, False when not running, None when unknown (mocked unit tests without
        game_checker). Never invokes a mocked proc_lister so existing preflight/housekeeping call counts stay exact."""
        gc = getattr(self, "game_checker", None)
        if gc is not None:
            try:
                return bool(gc())
            except Exception:
                return None
        if self.proc_lister is default_proc_lister:
            running = safety_latch.process_image_running(WOW_PROC_NAMES)
            if running is not None:
                return running
            p = default_proc_lister()
            return None if p is None else _wow_running(p)
        return None

    def _queue_void(self, key, **kw):
        """(r10) Void a queued start: set flash and print a plain notice."""
        msg = self.T(key, **kw)
        self.flash = msg
        self.line(msg)
        return None

    def _busy_wait(self, max_s=QUEUE_WAIT_MAX_S):
        """(menu int6, M18) Another program controls the character: look every BUSY_POLL_S (one refreshed line; Esc /
        q / the left arrow cancel) until it has ended. (r10) Expires after max_s or when WoW closes.
        (menu int6b, review must-fix) Returns True when it has ended (the gate then runs again from its top and asks
        the owner for a fresh key itself), None when the owner cancelled or the wait voided."""
        self._capwait_flush()       # (menu int7b, item 5b) a capture-wait try waits here: the owner sees it
        self.keys.drain()
        t0 = self.clock()
        last = None
        last_game = t0
        had_wow = self.game_alive() is True
        polls = int(BUSY_POLL_S / 0.5)
        i = 0
        try:
            while True:
                k = wait_poll_key(self.keys)
                if k in BG_CANCEL_KEYS or k == "END":
                    self.flash = self.T("busy_wait_cancelled")
                    return None
                now = self.clock()
                if max_s is not None and now - t0 >= max_s:
                    if self.clear:
                        self.out("\n")
                    self._queue_void("queue_wait_expired", mins=max(1, int(round(max_s / 60.0))))
                    return None
                if had_wow and now - last_game >= QUEUE_GAME_POLL_S:
                    last_game = now
                    if self.game_alive() is False:
                        if self.clear:
                            self.out("\n")
                        self._queue_void("queue_wait_game_gone")
                        return None
                i += 1
                if i % polls == 0 and not self.busy_now():
                    if max_s is not None and self.clock() - t0 >= max_s:
                        if self.clear:
                            self.out("\n")
                        self._queue_void("queue_wait_expired", mins=max(1, int(round(max_s / 60.0))))
                        return None
                    if had_wow and self.game_alive() is False:
                        if self.clear:
                            self.out("\n")
                        self._queue_void("queue_wait_game_gone")
                        return None
                    break
                secs = int(now - t0)
                txt = self.T("busy_wait_line", secs=secs)
                if self.clear:
                    self.out("\r" + self.fit(txt, 78))
                elif last is None or secs - last >= 15:
                    self.line(txt)
                    last = secs
                self.sleep(0.5)
        except KeyboardInterrupt:
            self.flash = self.T("busy_wait_cancelled")
            return None
        if self.clear:
            self.out("\n")
        return True

    def fast_wait_env(self, cmd):
        """(startchecks, 2026-11-27) The environment for navgo_wait.sh's short still-read timing
        (NAVGO_WAIT_READS=FAST_WAIT_READS, NAVGO_WAIT_GAP=FAST_WAIT_GAP), or {}. Only for the first navgo_wait.sh
        start after _live_gate let an interactive action start, and only when the owner's answer that started it (the
        confirmation or the warning page, a key in the menu's console window) is at most FAST_WAIT_KEY_AGE s old: then
        the keyboard is in the console, not in the game, and what navgo_wait.sh must still prove is that no edit box of
        the game has the focus and that the character stands (it proves both on 3 reads 0.5 s apart; navgo.sh reads the
        strip once more at least 0.5 s later). A longer wait (a walk still finishing before the gate) or the rounds (they
        never pass _live_gate): {} (today's 6 reads 1 s apart). NAVMENU_FAST_WAIT=0 in the menu's environment: {}.
        The gate's mark is used once."""
        kt = getattr(self, "_gate_key_t", None)
        self._gate_key_t = None
        self._wait_key_note = "no confirmation timestamp"
        if os.environ.get(FAST_WAIT_OFF_ENV, "") == "0":
            self._wait_key_note = "disabled"
            return {}
        if kt is None:
            return {}
        if not _is_driver_launcher_cmd(cmd):
            return {}
        try:
            age = self.clock() - kt
            self._wait_key_note = "confirmation age %.3f s" % age
        except Exception:
            return {}
        if age < 0 or age > FAST_WAIT_KEY_AGE:
            return {}
        return {"NAVGO_WAIT_READS": FAST_WAIT_READS, "NAVGO_WAIT_GAP": FAST_WAIT_GAP}

    def read_warn_confirm(self):
        """(menu int2, 2026-11-27, the owner's order: Enter starts the walk) The answer on the pre-flight's warning
        page: Enter or y goes on, any other key goes back (n, Esc, the left arrow; the right arrow never goes on).
        The same protection as the confirmation screen (read_confirm): keys typed before the page are discarded and
        the keyboard must then be quiet for one quiet window (wait_keys_quiet) before a key counts; never quiet
        within CONFIRM_QUIET_MAX -> back with the flash line pre_warn_not_quiet (a held Enter never goes on).
        --lines: an empty line, y or yes goes on; n or b goes back; anything else goes back with one line.
        (menu int3, int2 review) q and Ctrl+C leave the menu (QuitMenu), as on the confirmation screen (--lines: q);
        a key source with auto_abort (no person at the keyboard) never goes on past warnings: False."""
        if getattr(self.keys, "auto_abort", False):
            return False
        self.keys.drain()
        if not self.wait_keys_quiet():
            self.flash = self.T("pre_warn_not_quiet", secs="%g" % self.CONFIRM_QUIET_MAX)
            return False
        if self.keys.line_mode:
            ans = self.keys.read_line(self.T("pre_warn_confirm_lines") + " ", self.out).strip().lower()
            if ans == "q":
                raise QuitMenu()
            if ans in ("", "y", "yes"):
                self._owner_key_t = self.clock()            # (startchecks) the owner's answer in this console
                return True
            if ans not in ("n", "b"):
                self.flash = self.T("pre_warn_line_back", text=ans)
            return False
        self.line(self.T("pre_warn_confirm"))
        k = self._get_key()      # (menu int5, C)
        if k == "CTRL_C" or k in ("q", "Q"):
            raise QuitMenu()
        if k in ("ENTER", "y", "Y"):
            self._owner_key_t = self.clock()                # (startchecks) the owner's key in this console
            return True
        return False

    def _env(self, extra=None):
        env = os.environ.copy()
        # Menu preferences live outside the map's input signature.
        config = getattr(self.d, "config", {})
        compact = config.get("compact_map")
        if self.live and isinstance(compact, bool):
            env.setdefault("NAVDRIVE_COMPACT_MAP", "on" if compact else "off")
        incremental = config.get("compact_incremental_snapshot")
        if self.live and isinstance(incremental, bool):
            env.setdefault("NAVDRIVE_INCREMENTAL_SNAPSHOT", "1" if incremental else "0")
        # (avoid_named fix round 1, F3) a MESHGO_NAMED_ENTRY of the menu's own environment never reaches a start: only
        # the named start puts it in (extra, _mesh_core_run)
        env.pop(NAMED_ENV, None)
        env.pop("NAVDRIVE_MENU_HANDOFF", None)
        env.pop("HAND_QUEST_NOTHING", None)
        env.pop(KEEP_ENV, None)     # (stay_window) only an interactive start's own extra carries the keep word
        env.pop("MESHGO_BACK", None)    # (r11) only this menu's stay setting may request a one-way plan
        env.pop("ROUTE_TALK_BACK", None)
        env.pop(TRAVEL_PID_ENV, None)   # (travel) only a route's start (_travel_core) carries the lock handshake
        env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env.get("PATH", "")
        if extra:
            # (menu b7) settings for one runner (MESHGO_RECORD=0, SEEK_PLAN_DIR, SEEK_RECORD=0)
            env.update(extra)
        return env

    def _walk_now_path(self):
        return os.path.join(self.paths.data, WALK_NOW_NAME)

    def _walk_now(self, n, action, log, bw=False):
        """(menu int6, M19) The interactive menu writes data/npcmenu/menu_walk_now.json before every start (its pid, the
        NPC, the action, the log); it goes when the action ends (_walk_now_done). Left behind by a menu window that was
        closed during the walk: the next menu writes that walk's row (_orphan_cut). Never raises. (menu int7, H) bw: the
        program keeps BARWATCH_STOP (NAVGO_KEEP_BWSTOP=1, or a script's bw_guard.sh): an orphan's file is released by the
        next menu under _orphan_barwatch's rule."""
        # (menu int9, I2) the position of the fresh strip read before this launch (map, x, y), for a result that walked
        # nothing; None when the read is not fresh (a second launch of the action, no read, another map)
        lf_ = getattr(self, "_life", None) or {}
        self._xy_before = ((lf_.get("map"), lf_.get("x"), lf_.get("y"))
                           if (lf_.get("state") == "ok" and not getattr(self, "_life_stale", False)
                               and str(lf_.get("map")) == str(n.map_id)) else None)
        self._life_stale = True     # (int6b) the strip read before this launch no longer says where the character is
        # (menu int8, F28) given back when the start walked nothing; an unknown position is never replaced by an older one
        self._here_before = self.here if (self.here or {}).get("state") != "moved" else None
        self._here_moved()          # (menu int7c, item 4) nor the position read at the menu's start
        if not getattr(self, "_plain_on", False) or self.paths is None:
            return
        st = {"pid": os.getpid(), "map_id": str(n.map_id), "npc_id": str(n.npc_id), "action": action,
              "log": log, "t_start": self._now_text()}
        if bw and not self._bw_preexisting:
            st["bw"] = True
        try:
            with open(self._walk_now_path() + ".tmp", "w", encoding="utf-8", newline="\n") as f:
                json.dump(st, f, ensure_ascii=True)
            os.replace(self._walk_now_path() + ".tmp", self._walk_now_path())
        except (OSError, TypeError, ValueError):
            pass

    def _walk_now_done(self):
        """(menu int6, M19) The action has ended in this menu: menu_walk_now.json goes (only this menu's own)."""
        if self.paths is None:
            return
        p = self._walk_now_path()
        try:
            with open(p, "r", encoding="utf-8") as f:
                st = json.load(f)
            if int(st.get("pid", 0)) == os.getpid():
                os.remove(p)
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def _orphan_cut(self):
        """(menu int6, M19) A walk whose menu window was closed during it (menu_walk_now.json of a menu that has ended,
        not the walk a later menu collects from menu_bg_walk.json): one row with verdict CUT_VERDICT ('closed', not
        counted as a try) and the file goes. Returns True when such a walk was found. Live menu only; never raises."""
        try:
            if not self.live or self.paths is None:
                return False
            p = self._walk_now_path()
            if not os.path.exists(p):
                return False
            with open(p, "r", encoding="utf-8") as f:
                st = json.load(f)
            pid = int(st.get("pid", 0) or 0)
            if pid == os.getpid() or (pid and pid_alive(pid)):
                return False
            bg = self._bg_state_path()
            if os.path.exists(bg):
                try:
                    with open(bg, "r", encoding="utf-8") as f:
                        if os.path.basename(str(json.load(f).get("log", ""))) == os.path.basename(str(st.get("log"))):
                            os.remove(p)
                            return False        # that walk's row comes from menu_bg_walk.json (_bg_orphan)
                except (OSError, ValueError, AttributeError):
                    pass
            row = {"t_start": st.get("t_start", ""), "t_end": self._now_text(), "map_id": st.get("map_id", ""),
                   "npc_id": st.get("npc_id", ""), "action": st.get("action", ""), "command": "",
                   "log_name": st.get("log", ""), "navgo_exit": "", "driver_exit": "", "verdict": CUT_VERDICT,
                   "hard_stop": "", "reason": "the menu window was closed during the walk; the walk did not end "
                                             "normally (written by the next menu)", "seconds": "", "walked_yd": ""}
            append_tsv(self.paths.runs_file(False), RUN_COLUMNS, row)
            os.remove(p)
            if st.get("bw"):
                self._orphan_barwatch(self.paths.lock_file(), st.get("bw_id"))
            return True
        except Exception:       # noqa - the start never fails on this
            return False

    def _live_walk(self, n, action, cmd, log, lock, release=True, env_extra=None, early=False):
        """(split out in menu b3) Start one navgo_wait.sh walk, watch it,
        judge and record it. Returns (row or None, launcher still alive).
        release=False keeps the lock for a following step (a hand route)
        unless the start failed.
        (menu b9) env_extra: more environment (NAVGO_KEEP_BWSTOP=1); early
        (a go of --hand-round --fast): the watch ends as soon as the driver
        log shows a final arrived result (go_final_arrived); then the
        process is kept in self._pending_go, (pseudo row, False) is
        returned and the real row is written by _reap_go, which waits for
        the process. A second go is never started while one is pending
        (it is collected first)."""
        if getattr(self, "_pending_go", None) is not None:
            self._reap_go()                 # (menu b9) never two drivers: the earlier go must have ended
        if getattr(self, "_bg_walk", None) is not None:
            hold, self._bw_hold = getattr(self, "_bw_hold", False), True    # (menu int7, H) this start follows
            try:
                self._bg_finish()           # (menu ui6e) never two drivers (_live_gate has waited already)
            finally:
                self._bw_hold = hold
        # (menu ui6e) the interactive actions: A / B (release=True, run_live) end their watch at the final result
        # (early_result) and leave the process to _bg_walk; the go of C / M (early) ends at go_final_arrived but
        # never once the exit= line is there, and lowers no priority with powershell
        ui6e = bool(getattr(self, "_ui6e_live", False))
        bg = ui6e and not early and release and action in ("visit", "go")
        if early:
            until = (lambda t: RX_EXIT.search(t or "") is None and go_final_arrived(t)) if ui6e else go_final_arrived
        elif bg:
            tail = {"n": 0}

            def until(t):
                # (menu ui6e fix, review note 7) a visit: also the summary's walked-distance line, at most
                # EARLY_TAIL_POLLS more polls
                if early_result(t, action, n.npc_id) is None:
                    return False
                if action != "visit" or summary_tail_done(t) or not RX_SUMMARY.search(t or ""):
                    return True     # (menu int7, E) a capture gap: its early result has no summary to wait for
                tail["n"] += 1
                return tail["n"] > EARLY_TAIL_POLLS
        else:
            until = None
        t_start = self._now_text()
        t0 = self.clock()
        logpath = os.path.join(self.paths.logs, log)
        stdout_path = os.path.join(self.paths.logs, "menu_%s_navgo_stdout.txt" % log[:-4])
        if getattr(self, "_plain_on", False) and action in ("visit", "go"):
            env_extra = dict(env_extra or {}, NAVDRIVE_MENU_HANDOFF="1")
        if ui6e and (early or bg):
            # (menu ui6e fix, review should-fix 1) the walking program builds its map while the menu goes on
            env_extra = dict(env_extra or {}, **ui6e_prio_env())
        if bg:
            # (menu int7, H) navgo.sh keeps BARWATCH_STOP at its end: the menu removes it once, when no start of it
            # follows (_bg_collect, _bw_release_carry), so that barwatch_auto.sh cannot start barwatch.exe between two
            # programs of the menu (2026-11-28)
            env_extra = dict(env_extra or {}, NAVGO_KEEP_BWSTOP="1")
        fw = self.fast_wait_env(cmd)        # (startchecks) {} unless the owner has just started this action here
        env_extra = dict(env_extra or {}, NAVGO_MENU_WAIT=self._wait_key_note)
        holds_stop = env_extra.get("NAVGO_KEEP_BWSTOP") == "1"
        if fw:
            env_extra = dict(env_extra or {}, **fw)
        env = self._env(env_extra)
        cancel_file = None
        bw_token = ""
        env.pop("NAVGO_MENU_BW_TOKEN", None)
        if _is_driver_launcher_cmd(cmd):
            # The recorder and the owner both use nav_stop.flag. This path belongs only
            # to a confirmed stop for this specific launcher and is created on demand.
            cancel_file = os.path.join(self.paths.logs, "menu_cancel_" + os.urandom(16).hex() + ".flag")
            env["NAVGO_MENU_CANCEL_FILE"] = os.path.abspath(cancel_file).replace("\\", "/")
        proc = None
        alive = False
        rc = None
        try:
            self._capwait_check_start()     # (menu int7b fix 1) a cancel key typed during this capture-wait try
            try:
                self._bw_before_start()
                self._walk_now(n, action, log,      # (menu int6, M19)
                               bw=(env_extra or {}).get("NAVGO_KEEP_BWSTOP") == "1")    # (menu int7, H)
                had_own_bw = self._bw_managed or getattr(self, "_bw_carry", False)
                if (holds_stop and not had_own_bw and not self._bw_preexisting and
                        any(os.path.basename(str(arg).replace("\\", "/")).lower() == "nav_supervisor.py"
                            for arg in cmd[1:3])):
                    bw_token = os.urandom(16).hex()
                    env["NAVGO_MENU_BW_TOKEN"] = bw_token
                proc = self.launcher.start(cmd, stdout_path, self.paths.wowhelper, env)
                if holds_stop and not self._bw_preexisting and not bw_token:
                    self._bw_claim()
                if cancel_file:
                    proc._navmenu_cancel_file = cancel_file
                if getattr(self, "_capwait", None) is not None:
                    self._capwait["proc"] = proc    # (fix 1) a cancel never drops the lock of a running launcher
            except OSError as e:
                self.line(self.T("live_start_failed", err=e))
                if release or getattr(self, "_plain_on", False):
                    # (menu int7b, item 5a) nothing was started: the lock and the menu's own marks go before the key.
                    # (fix round 1, review note) The finally below would release the lock too (proc is None); this
                    # only moves the release before the key. The marks and a carried file are the interactive menu's.
                    self._release(lock, None)
                    self._walk_now_done()
                    self._bw_release_carry()
                self.keys.drain()
                self.wait_key()
                return None, False
            if getattr(self, "_protect_output", False):
                try:
                    self._walk_output = WalkOutput(self)
                except RuntimeError:
                    pass  # Thread resources exhausted: retain the synchronous display.
            self._announce_order(proc, None if getattr(self, "_plain_on", False) else logpath)
            rc, aborted = self.watch(proc, logpath, t0, until=until)
        finally:
            pending_end = (
                rc != WATCH_EARLY
                and proc is not None
                and is_stop_pending(rc, self._read(logpath))
            )
            if proc is not None and bw_token:
                self._bw_from_supervisor(bw_token)
            elif (proc is not None and holds_stop and not had_own_bw
                    and "BARWATCH_STOP kept (pre-existing)" in self._read(stdout_path)):
                self._bw_preexisting = True
                self._bw_managed = False
                self._bw_owned_id = ""
                self._bw_carry = False
            if pending_end:
                self._bw_carry = False
                self._bw_managed = False
                self._bw_owned_id = ""
            elif bg and not self._bw_preexisting and proc is not None and rc != WATCH_EARLY and proc.poll() is not None:
                self._bw_claim(carry=True)
            elif holds_stop and proc is not None and not self._bw_preexisting:
                self._bw_claim()
            if rc == WATCH_EARLY:
                alive = False               # (menu b9) left running on purpose: _reap_go collects it
            elif release or proc is None:
                alive = self._release(lock, proc)
            else:
                alive = proc.poll() is None
        if rc != WATCH_EARLY:
            self._capwait_after_watch(logpath)  # (menu int7b fix 1) a try the owner cancelled in navgo's checks
        if rc == WATCH_EARLY and bg:
            # (menu ui6e) the result screen now; the lock stays until _bg_collect (the process has ended)
            return self._bg_start(n, action, cmd, log, proc, t_start, t0, logpath, stdout_path, lock), False
        if rc == WATCH_EARLY:
            self._pending_go = {"n": n, "action": action, "cmd": cmd, "log": log, "proc": proc,
                                "t_start": t_start, "t0": t0, "logpath": logpath, "stdout_path": stdout_path,
                                "t_early": self.clock()}
            self.line("")
            if ui6e:
                # (menu ui6e) no powershell: the walking program keeps or lowers its own priority
                # (NAVDRIVE_REPORT_FIRST_PRIO, round 47)
                self._pending_go["t_early_text"] = self._now_text()     # (menu ui6e fix) for _bg_take_go
                leg = getattr(self, "_leg", None)
                if getattr(self, "_plain_on", False) and leg:
                    # (menu int6, M09) a progress line, not a result
                    self._pending_go["reported_leg"] = leg
                    self.line(self.T("leg_arrived_" + leg, secs=max(0, int(self.clock() - t0))))
                else:
                    self.line(self.T("ui6e_go_early"))
                return {"verdict": "arrived", "early": True, "npc_id": n.npc_id, "action": action}, False
            self.line("early start: the go's result is final (go: arrived + report first); the driver ends in the "
                      "background, its row follows when it has ended")
            self._lower_driver()
            return {"verdict": "arrived", "early": True, "npc_id": n.npc_id, "action": action}, False
        return self._walk_row(n, action, cmd, log, t_start, t0, rc, stdout_path), alive

    def _lower_driver(self):
        """(b9 fix, review A1) After an early start: the driver (python navdrive.py, about 10 GB, normal priority)
        still builds its map (up to 25 s of CPU) and writes its build cache while the launcher walks. Its CPU
        priority is set to BelowNormal so that the screen capture of the launcher's walk2 is not slowed. Started
        without waiting (one powershell process, collected in _reap_go); NAVMENU_NO_LOWPRIO=1 turns it off. Only
        the CPU priority changes: the disk write of the cache is not slowed by it. Never raises.
        (r47, C2) A driver of round 47 lowers its own priority before the marker line and logs it ('report first:
        own priority lowered:' / 'left:'); when the pending go's log shows that line after its last 'go:' line, the
        menu makes no priority call of its own. A 'not lowered' line or an older driver: the code as before."""
        dl = driver_prio_line(getattr(self, "_pending_go", None))
        if dl:
            self.line("early start: the driver lowered its own priority (%s); no priority call from the menu" % dl)
            return
        if os.environ.get("NAVMENU_NO_LOWPRIO", "") == "1":
            self.line("early start: driver priority left as it is (NAVMENU_NO_LOWPRIO=1)")
            return
        f = getattr(self, "prio_lowerer", None) or default_prio_lowerer
        try:
            self._prio_proc = f()
            self.line("early start: the driver's CPU priority is set to BelowNormal for its map build")
        except Exception as e:
            self._prio_proc = None
            self.line("early start: the driver's priority could not be lowered (%s); the walk goes on" % e)

    def _reap_go(self):
        """(menu b9) Wait for the go left running by an early start (a normal watch: Ctrl+C works as always), then
        judge its log and write its row (the reason ends with ' | b9 early start'). Returns the row (None when no
        go was pending). A final verdict other than arrived is kept in self._early_mismatch (the round stops)."""
        p = getattr(self, "_pending_go", None)
        if p is None:
            return None
        rc, aborted = self.watch(p["proc"], p["logpath"], p["t0"])
        self._pending_go = None
        lp = getattr(self, "_prio_proc", None)
        if lp is not None:
            # (b9 fix) the priority change started at the early start: collected (never waited on for long)
            self._prio_proc = None
            try:
                if lp.poll() is None:
                    lp.wait(timeout=5)
            except Exception:
                pass
        row = self._walk_row(p["n"], p["action"], p["cmd"], p["log"], p["t_start"], p["t0"], rc,
                             p["stdout_path"], note=" | b9 early start (launcher started %.0f s before the driver "
                                                    "ended)" % max(0.0, self.clock() - p["t_early"]),
                             reported_leg=p.get("reported_leg"))
        if row.get("verdict") != "arrived":
            self._early_mismatch = row.get("verdict")
        return row

    def _walk_row(self, n, action, cmd, log, t_start, t0, rc, stdout_path, note="", show=True, t_end=None, secs=None,
                  reported_leg=None):
        """(split out of _live_walk in menu b9, unchanged) Judge the log of an ended walk, write and show its row.
        (menu ui6e) show=False: written, nothing printed (the result was shown at the early result); t_end / secs:
        the driver's real end (exit_time_text) instead of the time of this call."""
        logpath = os.path.join(self.paths.logs, log)
        if show:
            self.line("")
        text = self._read(logpath)
        so = self._read(stdout_path)
        res = judge_log(text, action=action, npc_id=n.npc_id if action == "visit" else None,
                        navgo_exit=rc, stdout_text=so)
        row = {"t_start": t_start, "t_end": t_end or self._now_text(), "map_id": n.map_id,
               "npc_id": n.npc_id, "action": action,
               "command": subprocess.list2cmdline(cmd), "log_name": log,
               "navgo_exit": "" if rc is None else rc,
               "driver_exit": res["driver_exit"], "verdict": res["verdict"],
               "hard_stop": res["hard_stop"],
               "reason": (res["reason"][:max(0, 200 - len(note))] + note)[:200] if note else res["reason"][:200],
               "seconds": int(self.clock() - t0) if secs in (None, "") else secs, "walked_yd": res["walked_yd"]}
        append_tsv(self.paths.runs_file(False), RUN_COLUMNS, row)
        # The seek/hand script has already started. A completed approach is
        # not evidence of NPC proximity. Keep the row and any late errors.
        if not show or (reported_leg and action == "go" and res["verdict"] == "arrived"):
            self.d.reload_targets()
            return row
        plain = getattr(self, "_plain_on", False)
        leg = reported_leg or getattr(self, "_leg", None)
        if plain and (leg or action in ("visit", "go")):
            # (menu int6, M09) one plain verdict with the menu's own seconds; the go to a route's start is a
            # progress line
            vl = self.walk_result(n, res, action, text, so,
                                  str(max(0, int(self.clock() - t0))) if leg else self.action_secs(t0), leg=leg,
                                  logpath=logpath)
        else:
            vl = verdict_lines(res, self.T)
            if plain and res["verdict"] not in PLAIN_REACHED_VERDICTS:
                vl = self._plain_walk_lines(res, vl, text, so)      # (menu ui6d) the interactive menu only
        for ln in vl:
            self.line(ln)
        if res["hard_stop"] and not plain:
            # (menu ui6d) the interactive menu shows the note on its stop-note screen at the end of the action
            sl_txt = safety_latch.format_status(logs_dir=self.paths.logs, now=self.clock())
            if sl_txt:
                self.line(sl_txt)
            hn = os.path.join(self.paths.nav, str(n.map_id), "HUMAN_NEEDED.txt")
            txt = self._read(hn)
            if txt:
                self.line(self.T("live_human_needed", file=hn))
                self.line(txt.strip())
        if plain and action == "visit":
            self.stay_after_visit(n, res["verdict"], text)
        self.d.reload_targets()
        return row

    # ------------------------------------------------------------ (menu ui6e) the walk that finishes in the background
    def _bg_start(self, n, action, cmd, log, proc, t_start, t0, logpath, stdout_path, lock):
        """(menu ui6e) The watch of an A / B walk ended at its final result (early_result): show the result screen
        with the same texts as at the end (verdict_lines; no 'incomplete' note, the seconds so far), keep the
        process, its log and the menu lock in self._bg_walk. The row is written by _bg_collect when the process has
        ended. Returns the pseudo row."""
        text = self._read(logpath)
        res = early_result(text, action, n.npc_id) or judge_log(
            text, action=action, npc_id=n.npc_id if action == "visit" else None)
        self._bg_walk = {"n": n, "action": action, "cmd": cmd, "log": log, "proc": proc, "t_start": t_start,
                         "t0": t0, "logpath": logpath, "stdout_path": stdout_path, "lock": lock,
                         "early_verdict": res["verdict"], "t_early": self._now_text(),
                         "note_early": os.path.exists(self.stop_note_path(n.map_id)),     # (menu int3)
                         "bw": not self._bw_preexisting}
        self._bg_save()                     # (menu ui6e fix) the state file for a collection at the next start
        shown = dict(res)
        shown["complete"] = True
        if not shown.get("seconds"):
            shown["seconds"] = str(int(self.clock() - t0))
        self.line("")
        # (menu int3) the result is SHOWN here, so the plain words of menu ui6d come here (once; the row written
        # later by _bg_collect prints nothing), exactly as _walk_row shows them at the end of a walk
        plain = getattr(self, "_plain_on", False)
        if plain and action in ("visit", "go"):
            vl = self.walk_result(n, shown, action, text, self._read(stdout_path), self.action_secs(t0),   # (M09)
                                  logpath=logpath)
        else:
            vl = verdict_lines(shown, self.T)
            if plain and shown["verdict"] not in PLAIN_REACHED_VERDICTS:
                vl = self._plain_walk_lines(shown, vl, text, self._read(stdout_path))
        for ln in vl:
            self.line(ln)
        if action == "visit":
            # (menu int6, M32) the detail page counts this reach until the row is written (_bg_collect); (menu int8,
            # F08) a failure too: the status, the last reach, the short reason and the counts use this walk's result
            self._pend_row(n, {"t_start": t_start, "t_end": self._now_text(), "map_id": n.map_id, "npc_id": n.npc_id,
                               "action": action, "verdict": res["verdict"], "hard_stop": res.get("hard_stop", ""),
                               "reason": (res.get("reason", "") or "")[:200], "walked_yd": res.get("walked_yd", "")})
        if res["hard_stop"] and not plain:
            # (menu ui6d) the interactive menu shows the note on its stop-note screen at the end of the action
            sl_txt = safety_latch.format_status(logs_dir=self.paths.logs, now=self.clock())
            if sl_txt:
                self.line(sl_txt)
            hn = os.path.join(self.paths.nav, str(n.map_id), "HUMAN_NEEDED.txt")
            txt = self._read(hn)
            if txt:
                self.line(self.T("live_human_needed", file=hn))
                self.line(txt.strip())
        if (self.live and not getattr(self.keys, "auto_abort", False) and self._bg_walk["note_early"]
                and blind_flag(self.paths) and self._note_key_txt(n.map_id)[0] == BLIND_WORD):
            # (2026-12-02 owner ruling, item #8) only wait at _end_of_action when the round-25 capture-gap latch
            # (nav_blind.flag) requires _blind_ask; plain stop notes do not wait or prompt here and are auto-archived
            # at the next interactive start.
            self.line(self.T("sc_result_early_note", log=logpath))
        else:
            self.line(self.T("ui6e_result_early", log=logpath))
        if plain and action == "visit":
            self.stay_after_visit(n, res["verdict"], text)
        self.d.reload_targets()
        return {"verdict": res["verdict"], "early": True, "npc_id": n.npc_id, "action": action}

    def _bg_take_go(self):
        """(menu ui6e fix, review should-fix 2) The script of an interactive C / M action has ended while its early go
        (self._pending_go: its result final, its walking program sends no further step) still builds its map: the go
        goes to the background collection of A / B (self._bg_walk, kind hand_go) instead of a full wait, so that the
        script's results are shown at once. It keeps the menu lock (self._ui6e_lock) and BARWATCH_STOP (navgo.sh keeps
        it: NAVGO_KEEP_BWSTOP=1; released by _bg_collect); the next start waits for it (_bg_wait). The script rows are
        collected into the returned list (self._row_sink) and written after the go row by _bg_collect, as before.
        Returns that list, or None (no interactive pending go, or it has ended already: the caller collects it now)."""
        p = getattr(self, "_pending_go", None)
        lock = getattr(self, "_ui6e_lock", None)
        if p is None or lock is None or getattr(self, "_bg_walk", None) is not None:
            return None
        try:
            if p["proc"].poll() is not None:
                return None
        except Exception:       # noqa - unknown: the full wait as before
            return None
        self._pending_go = None
        rows = []
        self._bg_walk = {"n": p["n"], "action": p["action"], "cmd": p["cmd"], "log": p["log"], "proc": p["proc"],
                         "t_start": p["t_start"], "t0": p["t0"], "logpath": p["logpath"],
                         "stdout_path": p["stdout_path"], "lock": lock, "early_verdict": "arrived",
                         "t_early": p.get("t_early_text") or self._now_text(), "kind": "hand_go", "bw": not self._bw_preexisting,
                         "rows": rows, "note_early": os.path.exists(self.stop_note_path(p["n"].map_id))}
        self._row_sink = rows
        return rows

    def _bg_take_done(self, rows):
        """(menu ui6e fix) The script rows are complete: stop collecting them, write the state file, and say on the
        result screen that the go's row follows when its walking program has ended."""
        self._row_sink = None
        for r in rows:
            x = self._npc_by_id(r.get("npc_id", ""))
            if x is not None:
                self._pend_row(x, r)    # (menu int8, F08) the script's results count before _bg_collect writes them
        self._bg_save()
        self.line(self.T("ui6e_go_bg", n=len(rows)))

    def _pend_row(self, n, row):
        """(menu int8, F08) Keep a row that is not written yet (its walk shown, its walking program still finishing) for
        the NPC: _walk_ids counts it until _bg_collect writes the real row and drops it."""
        if getattr(self, "_pending_rows", None) is None:
            self._pending_rows = {}
        self._pending_rows[str(n.npc_id)] = dict(row)

    def _bg_poll(self):
        """(menu ui6e) Never blocks. True when no walk of this menu is finishing any more (an ended one is
        collected here: its row written, the lock removed); False while it still runs."""
        p = getattr(self, "_bg_walk", None)
        if p is None:
            return True
        try:
            rc = p["proc"].poll()
        except Exception:       # noqa - unknown: still running (the process list check stays the guard)
            rc = None
        if rc is None:
            return False
        self._bg_collect(rc)
        return True

    def _get_key(self):
        """(menu int5, C) self.keys.get() for the screens of the live interactive menu. While a walk of this menu
        finishes in the background (self._bg_walk; no script rows being gathered) and the key source can be polled (a
        console: keys.m.kbhit, single keys), the keyboard is polled every BG_KEY_POLL_S and _bg_poll collects the walk
        as soon as it has ended (its row written, the menu lock and menu_bg_walk.json removed; a mismatch goes to
        self.flash as before; nothing is printed in the middle of the screen); then the key is read as before. Ctrl+C
        during the poll's sleep = the CTRL_C key. --lines, a console without msvcrt and the test key sources without
        kbhit: the blocking read as before."""
        while getattr(self, "_bg_walk", None) is not None and getattr(self, "_row_sink", None) is None:
            m = getattr(self.keys, "m", None)
            if getattr(self.keys, "line_mode", False) or m is None or not hasattr(m, "kbhit"):
                break
            if self._bg_poll():
                break
            try:
                if m.kbhit():
                    break
            except Exception:       # noqa - not pollable: the blocking read
                break
            try:
                self.sleep(BG_KEY_POLL_S)
            except KeyboardInterrupt:
                return "CTRL_C"
        return self.keys.get()

    def _bg_collect(self, rc):
        """(menu ui6e) The finishing walk has ended: its row as _walk_row writes it (exit codes, the log's last
        lines), its end time from the log's exit= line, a note in the reason; the menu lock removed. A final
        verdict that differs from the one shown early goes to self.flash (the next screen) and is returned."""
        p = self._bg_walk
        self._bg_walk = None
        # (menu int6, M32; int8, F08) the rows are written now: the pending ones go
        pr = getattr(self, "_pending_rows", None) or {}
        pr.pop(str(p["n"].npc_id), None)
        for r in p.get("rows") or []:
            pr.pop(str(r.get("npc_id", "")), None)
        pending = is_stop_pending(rc, "")
        try:
            pending = is_stop_pending(rc, self._read(p["logpath"]))
            row = self._bg_rows(p, rc)
        finally:
            self._release(p["lock"], p["proc"])
            self._bg_state_remove()
            if pending:
                # Fail closed: never release BARWATCH_STOP or schedule _bw_carry release on STOP_PENDING
                self._bw_carry = False
                self._bw_managed = False
                self._bw_owned_id = ""
            elif p.get("bw_id") and p["bw_id"] != _bw_identity(self.paths):
                self._bw_carry = self._bw_managed = False
                self._bw_owned_id = ""
                self._bw_before_start()
            elif p.get("bw"):
                # (menu ui6e fix) the go of C / M kept BARWATCH_STOP (NAVGO_KEEP_BWSTOP=1): released now that the
                # walking program has ended (run_hand's / run_mesh's release() left it in place)
                # quiet (a list screen may be on the console); a file that stays is warned by the next pre-flight
                # (menu int7, H) not while a start of this menu is asked for (self._bw_hold): the file stays for it and
                # is removed once at the end (_bw_release_carry)
                self._bw_claim(carry=getattr(self, "_bw_hold", False), owner=p.get("bw_id"))
                if not getattr(self, "_bw_hold", False):
                    self.release_barwatch(lambda msg: None)
        msg = ""
        if row.get("verdict") != p["early_verdict"]:
            if p.get("kind") == "hand_go":
                msg = self.T("ui6e_mismatch_go", final=row.get("verdict", ""))
            else:
                msg = self.T("ui6e_mismatch", early=p["early_verdict"], final=row.get("verdict", ""),
                             log=p["logpath"])
        hn = self.stop_note_path(p["n"].map_id)
        # (startchecks, int3 review L2) not when this collection runs inside _note_wait_bg: its note screen follows
        if ("note_early" in p and not p["note_early"] and os.path.exists(hn)
                and not getattr(self, "_in_note_wait", False)):
            # (menu int3) a stop note that appeared while the walk finished (after its result screen): it is offered
            # at the next start (the note screen before the confirmation, or the gate's after the wait); say so now
            self._note_later_text = self.T("int3_note_later", file=hn)     # (menu int6, M28)
            msg = (msg + " " if msg else "") + self._note_later_text
        if msg:
            self.flash = msg
        return msg

    def _bg_rows(self, p, rc, orphan=False):
        """(menu ui6e; split out in the fix) Write the rows of an ended background walk: its own row (_walk_row, end
        time from the log's exit= line), then (menu ui6e fix) the script rows that waited for it (a C / M action whose
        script ended first: same rows as before, written now so that the go row stays in front of them and their end
        time is not before the go's, as when the menu waited for the go). Returns the walk's row."""
        text = self._read(p["logpath"])
        now = self._now_text()
        t_end = exit_time_text(p["t_start"], text, now)
        secs = _secs_between(p["t_start"], t_end)
        ahead = _secs_between(p["t_early"], t_end) or "0"
        if p.get("kind") == "hand_go":
            note = " | b9 early start (launcher started %s s before the driver ended)" % ahead
        else:
            note = " | ui6e early result (shown %s s before the driver ended)" % ahead
        if orphan:
            note += " | ui6e collected at the next menu start"
        row = self._walk_row(p["n"], p["action"], p["cmd"], p["log"], p["t_start"], p["t0"], rc,
                             p["stdout_path"], note=note, show=False, t_end=t_end, secs=secs)
        for r in p.get("rows") or []:
            r = dict(r)
            r["t_end"] = max(r.get("t_end", ""), row["t_end"])
            r["seconds"] = _secs_between(r.get("t_start", ""), r["t_end"]) or r.get("seconds", "")
            append_tsv(self.paths.runs_file(False), RUN_COLUMNS, r)
        if p.get("rows"):
            self.d.reload_targets()
        return row

    # ------------------------------------------------------------ (menu ui6e fix) the state file of that walk
    def _bg_state_path(self):
        return os.path.join(self.paths.data, BG_STATE_NAME)

    def _bg_save(self):
        """(menu ui6e fix) Write data/npcmenu/menu_bg_walk.json for self._bg_walk (what a later menu needs to write
        its rows when this menu is left before it ended). Never raises."""
        p = getattr(self, "_bg_walk", None)
        if p is None:
            return
        st = {"pid": os.getpid(), "written": self._now_text(), "kind": p.get("kind", "walk"),
              "map_id": str(p["n"].map_id), "npc_id": str(p["n"].npc_id), "action": p["action"],
              "cmd": list(p["cmd"]), "log": p["log"], "stdout_path": p["stdout_path"], "t_start": p["t_start"],
              "t_early": p["t_early"], "early_verdict": p["early_verdict"], "bw": bool(p.get("bw")),
              "rows": [dict((k, "" if v is None else str(v)) for k, v in r.items()) for r in (p.get("rows") or [])]}
        path = self._bg_state_path()
        if st["bw"]:
            self._bw_claim()
            st["bw_id"] = p.setdefault("bw_id", self._bw_owned_id)
        try:
            with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
                json.dump(st, f, ensure_ascii=True, indent=1)
            os.replace(path + ".tmp", path)
        except (OSError, TypeError, ValueError):
            pass

    def _bg_state_remove(self):
        try:
            os.remove(self._bg_state_path())
        except OSError:
            pass

    def _bg_orphan(self):
        """(menu ui6e fix, review note 4) Live menu only, never blocks, never raises. A walk an earlier menu left
        finishing (menu_bg_walk.json; that menu was left with a second q or its 240 s ran out): when its log has the
        exit= line (or was not written for ORPHAN_STALE_S), its row and the script rows that waited for it are written
        now, one line says so, the file goes. Skipped while this menu has its own walk finishing, while the menu lock
        is held by a live menu, or while the walk has not ended (the file stays; the pre-flight refuses a start while
        its programs run). BARWATCH_STOP kept by such a go (C / M) is removed only when no lock, no round mark and no
        walking program is seen; else it stays and the pre-flight warns as always."""
        try:
            if not self.live or getattr(self, "_bg_walk", None) is not None:
                return
            path = self._bg_state_path()
            if not os.path.exists(path):
                return
            lock = self.paths.lock_file()
            if os.path.exists(lock) and not self._lock_stale(lock):
                return
            try:
                with open(path, "r", encoding="utf-8") as f:
                    st = json.load(f)
                logpath = os.path.join(self.paths.logs, os.path.basename(st["log"]))
                for k_ in ("map_id", "npc_id", "action", "cmd", "stdout_path", "t_start", "t_early"):
                    st[k_]
            except (ValueError, KeyError, TypeError, AttributeError, UnicodeDecodeError):
                # (menu int3, ui6e re-review note 4) a state file that cannot be read as one: removed, one line
                os.remove(path)
                self.line(self.T("int3_orphan_bad", file=path))
                return
            if not os.path.exists(logpath):
                # (menu int3, ui6e re-review finding 1) its log is gone: no row can be judged; the file goes, no row
                os.remove(path)
                self.line(self.T("int3_orphan_nolog", log=logpath, file=path))
                if st.get("bw"):
                    # (startchecks, int3 review L3) BARWATCH_STOP kept by that go: the same rule as below
                    self._orphan_barwatch(lock, st.get("bw_id"))
                return
            text = self._read(logpath)
            pending = is_stop_pending(None, text)
            if not RX_EXIT.search(text) and not pending:
                # the stale rule only for a log that exists: not written for ORPHAN_STALE_S (a launcher killed with
                # the window)
                if time.time() - os.path.getmtime(logpath) <= ORPHAN_STALE_S:
                    return
            p = {"n": _OrphanNpc(st["map_id"], st["npc_id"]), "action": st["action"], "cmd": st["cmd"], "log": os.path.basename(st["log"]),
                 "logpath": logpath, "stdout_path": st["stdout_path"], "t_start": st["t_start"],
                 "t0": self.clock(), "t_early": st["t_early"], "kind": st.get("kind", "walk"),
                 "early_verdict": st.get("early_verdict", ""), "rows": st.get("rows") or []}
            os.remove(path)         # first: a failure below never writes the rows twice
            row = self._bg_rows(p, None, orphan=True)
            self.line(self.T("ui6e_orphan_done", log=logpath, verdict=row.get("verdict", "")))
            if pending:
                self._bw_carry = False
                self.line(self.T("ui6e_orphan_bw_kept", file=os.path.join(self.paths.wowhelper, "BARWATCH_STOP")))
            elif st.get("bw"):
                self._orphan_barwatch(lock, st.get("bw_id"))
        except Exception:       # noqa - the start of the menu never fails on this
            pass

    def _orphan_barwatch(self, lock, owner=None):
        """(menu ui6e fix; split out in startchecks for int3 review L3, the rule unchanged) BARWATCH_STOP kept by a
        left go (C / M) of an earlier menu: removed only when the process list is readable and shows no walking
        program, no menu lock and no round mark exist; else one line says it stays."""
        procs = self.proc_lister()
        if (procs is not None and not busy_names(procs, self._executor_name())
                and not os.path.exists(lock) and not os.path.exists(os.path.join(self.paths.data, ROUND_MARK))):
            if not owner or owner != _bw_identity(self.paths):
                self.line("BARWATCH_STOP kept (pre-existing)")
                return
            self._bw_preexisting = False
            self._bw_claim(carry=getattr(self, "_bw_hold", False), owner=owner)
            if not getattr(self, "_bw_hold", False):
                self.release_barwatch(self.line)
        else:
            self.line(self.T("ui6e_orphan_bw_kept", file=os.path.join(self.paths.wowhelper, "BARWATCH_STOP")))

    def _bg_finish(self):
        """(menu ui6e) Wait for the finishing walk without a key (a normal watch: Ctrl+C asks as always), then
        collect it. Only a defensive path: _live_gate has waited already."""
        p = getattr(self, "_bg_walk", None)
        if p is None:
            return
        rc, aborted = self.watch(p["proc"], p["logpath"], p["t0"])
        self._bg_collect(rc)

    def _bg_wait(self, texts=("ui6e_wait_line", "ui6e_wait_line_lines", "ui6e_wait_done", "ui6e_wait_cancelled"),
                 queue_guard=False):
        """(menu ui6e) Called by _live_gate after the owner confirmed the next action. Nothing finishing: True at
        once. Else one refreshed line ('... still building its map, the walk starts when it has ended (N s); Esc
        cancels') until the process has ended (True: its row written, the lock removed; the caller runs the
        normal pre-flight and start, no second key) or the owner cancels with Esc / q / the left arrow /
        Backspace / Ctrl+C (False, self.flash says so; nothing started). (r10) For a queued start (default texts),
        expires after QUEUE_WAIT_MAX_S or when WoW closes and returns False so stale queued starts never fire later.
        (menu int3 / r11) texts select the screen copy only. queue_guard explicitly enables the queue expiry and game
        checks for both a confirmed start and a stop-note wait; text content never controls safety behavior."""
        if self._bg_poll():
            return True
        max_s = QUEUE_WAIT_MAX_S if queue_guard else None
        if queue_guard:
            self._bg_waited = True
        self._capwait_flush()       # (menu int7b, item 5b) a capture-wait try waits here: the owner sees it
        t0 = self.clock()
        last = None
        last_game = t0
        had_wow = (self.game_alive() is True) if queue_guard else False
        key = texts[1] if self.keys.line_mode else texts[0]
        self.keys.drain()
        self.line("")
        cancelled = False
        void_key = None
        try:
            while True:
                now = self.clock()
                if queue_guard and max_s is not None and now - t0 >= max_s:
                    void_key = "queue_wait_expired"
                    break
                if queue_guard and had_wow and now - last_game >= QUEUE_GAME_POLL_S:
                    last_game = now
                    if self.game_alive() is False:
                        void_key = "queue_wait_game_gone"
                        break
                if self._bg_poll():
                    if queue_guard and max_s is not None and self.clock() - t0 >= max_s:
                        void_key = "queue_wait_expired"
                    elif queue_guard and had_wow and self.game_alive() is False:
                        void_key = "queue_wait_game_gone"
                    break
                secs = int(now - t0)
                txt = self.T(key, secs=secs)
                if self.clear:
                    self.out("\r" + self.fit(txt, 78))
                elif last is None or secs - last >= 15:
                    self.line(txt)
                    last = secs
                k = poll_key(self.keys)
                if k in BG_CANCEL_KEYS:
                    cancelled = True
                    break
                self.sleep(0.5)
        except KeyboardInterrupt:
            cancelled = True
        if self.clear:
            self.out("\n")
        if void_key is not None:
            if void_key == "queue_wait_expired":
                self._queue_void(void_key, mins=max(1, int(round(max_s / 60.0))))
            else:
                self._queue_void(void_key)
            return False
        if cancelled:
            self.flash = self.T(texts[3])
            return False
        self.line(self.T(texts[2]))
        if self.flash:
            self.line(self.flash)       # a mismatch of the walk just collected
            self.flash = ""
        return True

    NOTE_WAIT_TEXTS = ("int3_note_wait_line", "int3_note_wait_line_lines", "int3_note_wait_done",
                       "int3_note_wait_skipped")

    def _note_wait_bg(self, confirmed_start=False):
        """(menu int3) Before the stop-note screen while a walk of this menu still finishes in the background (its
        result shown early; it sends no further step): the note may be cleared only while no walking program runs
        (offer_clear_note -> note_others_running reads the process list by names, and this menu's own walk would be
        counted as another program). So: one refreshed line until that walk has ended and its row is written, then
        the note screen. Esc / q / the left arrow / Backspace / Ctrl+C skip the wait: False, the note stays, it is
        offered again at the next start (self.flash says so). True at once when nothing of this menu finishes."""
        if getattr(self, "_bg_walk", None) is None:
            return True
        self._in_note_wait = True       # (startchecks, int3 review L2) read by _bg_collect
        try:
            ok = self._bg_wait(self.NOTE_WAIT_TEXTS, queue_guard=True)
            if ok and confirmed_start:
                self._queue_void("queue_confirm_expired")
                return False
            return ok
        finally:
            self._in_note_wait = False

    def _bg_leave(self):
        """(menu ui6e) Leaving the menu while a walk of it is finishing. (menu int6, M07) The menu waits until that walk
        has ended (its row written, the lock removed), so that a window opened by a double click never closes before
        it; one refreshed line with the seconds so far; Ctrl+C twice leaves at once (then, as before, the lock is
        removed, menu_bg_walk.json stays for the next menu, which writes the row). Never raises."""
        if getattr(self, "_bg_walk", None) is None:
            return
        try:
            if not self._bg_poll():
                t0 = self.clock()
                last = None
                self.keys.drain()
                self.line("")
                self.line(self.T("leave_wait_head"))
                ctrl_c = 0
                loops = 0
                while not self._bg_poll():
                    loops += 1
                    if loops > 400000:      # a safety stop only (0.5 s sleeps: more than two days)
                        break
                    try:
                        secs = int(self.clock() - t0)
                        txt = self.T("leave_wait_line", secs=secs)
                        if self.clear:
                            self.out("\r" + self.fit(txt, 78))
                        elif last is None or secs - last >= 15:
                            self.line(txt)
                            last = secs
                        k = wait_poll_key(self.keys)
                        if k == "CTRL_C":
                            raise KeyboardInterrupt()
                        self.sleep(0.5)
                    except KeyboardInterrupt:
                        ctrl_c += 1
                        if ctrl_c >= 2:
                            break
                        self.line("")
                        self.line(self.T("leave_ctrl_c_once"))
                if self.clear:
                    self.out("\n")
            p = getattr(self, "_bg_walk", None)
            if p is None or self._bg_poll():
                self.line(self.T("ui6e_leave_done"))
                if self.flash:
                    self.line(self.flash)
                    self.flash = ""
                return
            self._bg_walk = None
            self._unlock_file(p["lock"])
            self.line(self.T("leave_forced"))
            if p.get("bw"):
                self._bw_carry = False      # (menu int7b, item 1) the file is that walk's: never removed while it runs
                self._bw_after_leave(p)     # (menu int7b, item 1) its BARWATCH_STOP when that walk has ended
        except Exception:       # noqa - leaving never fails
            pass

    def _bw_after_leave(self, p):
        """(menu int7b, item 1: review should-fix 'forced leave') The owner left with Ctrl+C twice while a walk of this
        menu that keeps BARWATCH_STOP (NAVGO_KEEP_BWSTOP=1, or a go of C / M) still finishes: its navgo.sh will not remove
        the file at its end and this menu is gone. A small helper process of the menu itself (navmenu.py --bw-after
        <launcher pid>, detached from this console so that closing the window does not end it) waits for that launcher
        to end and then removes the file under _orphan_barwatch's rule (bw_after). One line says which. Never raises."""
        try:
            pid = int(getattr(p.get("proc"), "pid", 0) or 0)
            if pid <= 0:
                raise OSError("no process id")
            starter = getattr(self, "bw_after_starter", None)
            if starter is None:
                start_bw_after(self.paths, pid, p.get("bw_id") or "", p.get("logpath") or "")
            else:
                starter(self.paths, pid)
            self.line(self.T("leave_forced_bw"))
        except Exception as e:      # noqa - the file then stays until the next menu (its _bg_orphan)
            try:
                self.line(self.T("leave_forced_bw_failed", err=e))
            except Exception:       # noqa
                pass

    def _ui6e_mismatch_go(self):
        """(menu ui6e) After a C / M action whose go started its script early: the line when the go's final
        verdict (written by _reap_go) is not arrived. Cleared after use."""
        mm = getattr(self, "_early_mismatch", None)
        self._early_mismatch = None
        if mm:
            self.line(self.T("ui6e_mismatch_go", final=mm))

    def run_hand(self, n, hand):
        """(menu b3, 2026-11-26) A hand route: the go to the start point
        (navgo_wait.sh, recorded as action go like B), and when it arrived
        bash <script> with its output in logs/nav2/<script log>. (menu b5)
        Then one 'hand_route' row per NPC of that script (_hand_core)."""
        lock = self._live_gate(n)
        if lock is None:
            return None
        res = None
        released = []

        def release():
            # (menu b5b) the hand action has ended: BARWATCH_STOP goes (once; kept while a launcher still runs)
            # (menu ui6e fix) a go finishing in the background keeps it: _bg_collect removes it after its end
            if not released:
                released.append(1)
                if self._bg_holds(lock):
                    return
                if self._bw_keep_for_start(res):
                    return          # (menu int7b, 5a) a start is asked for (the capture wait): removed when it ends
                # (menu int6, M09) the interactive menu says nothing about barwatch on the result screen
                self.release_barwatch(self._quiet_say(), keep=bool(res and res.get("keep")))
        try:
            # (menu ui6e) the go in front of the script: the round's early path (FastOpts part early: the script
            # starts at 'go: arrived' + the report-first marker, NAVGO_KEEP_BWSTOP=1 so that BARWATCH_STOP stays
            # until release() below; the go is collected by _hand_core before the hand_route rows)
            # (menu ui6e fix) or, when the script ends first, handed to the background with the lock (_bg_take_go)
            self._ui6e_live = early_on()
            self._early_mismatch = None
            self._ui6e_lock = lock
            # (int6b, review note) the character already stands at the route's first point (a fresh read): the script
            # starts there without the walking program's go (no map load; also where the walking program cannot start)
            skip = None
            if getattr(self, "_plain_on", False):
                lf = self.check_life(n)
                if jennea(n) and hand[2][-1] == "inside":
                    # Never fall through to a street go after an indoor confirmation.
                    # The script revalidates the stand under the lock before any key.
                    skip = "confirmed Sanctum start"
                    self.line(self.T("leg_skipped"))
                elif lf.get("state") == "ok" and str(lf.get("map")) == str(n.map_id) and \
                        self.hand_at_start(n, (lf["x"], lf["y"])):
                    skip = "at the route start %.4f,%.4f" % (lf["x"], lf["y"])
                    self.line(self.T("leg_skipped"))
            try:
                self._record_departure(n, HAND_ROUTE_ACTION, hand[3], None if skip else hand[1])
                res = self._hand_core(n, hand, lock, fast=FastOpts(["early"]) if self._ui6e_live else None,
                                      skip_go=skip)
            finally:
                self._ui6e_live = False
                self._ui6e_lock = None
                self._row_sink = None
            self._ui6e_mismatch_go()
            st = res["state"]
            if st in ("alive", "start_failed"):
                # _live_walk has shown the screen (a start failure waited for a key)
                release()
                return res["go_row"]
            if st == "go_not_arrived" and not getattr(self, "_plain_on", False):
                self.line(self.T("hand_go_not_arrived", verdict=res["go_row"].get("verdict", "")))
            elif st == "script_start_failed":
                pass
            release()               # (menu int7b, 5a) at once, also when a stop note is left (a retry starts fresh)
            self._action_ended(lock, res)       # (menu int7b, 5a) the lock and the marks before the result key
            self.keys.drain()
            self._end_of_action(n, "hand")      # (menu ui6d; int4: the action for the retry line)
            return res["go_row"]
        finally:
            release()
            self._walk_now_done()               # (menu int6, M19)
            self._stop_file_done()              # (menu int6, M08)
            # (menu int7b, item 5a) only this menu's own lock (_action_ended has released it on the normal path; another
            # menu may hold the lock file by now)
            if not (res and res.get("keep")) and not self._bg_holds(lock) and self._lock_pid(lock) == os.getpid():
                self._unlock_file(lock)

    def _bg_holds(self, lock):
        """(menu ui6e fix) True when a walk finishing in the background holds this menu lock (its go after a script)."""
        p = getattr(self, "_bg_walk", None)
        return p is not None and p.get("lock") == lock

    def _hand_core(self, n, hand, lock, tag="", fast=None, skip_go=None):
        """(menu b5, 2026-11-26; the body of the b3 run_hand) Under the menu
        lock: the go to the route's start point; when its verdict is arrived,
        the script; then one 'hand_route' row per NPC of the script: the
        NPCs found in the output with their result word, the others as
        failed with the exit code, the ROUTE_TALK_END word and the last
        output line. Never waits for a key. Returns a dict: state (alive |
        start_failed | go_not_arrived | script_start_failed | done), keep
        (a launcher still runs: keep the lock), go_row, rc, code, why, pos,
        found [(id, word, line)], rows (the hand_route rows written).
        (menu b9) fast (FastOpts of --hand-round --fast, else None): the go
        gets fast.go_env() and, with the part early, ends at its final
        arrived result line; the script then starts while the driver
        finishes, and the go is collected (_reap_go, its row written) right
        after the script, before the hand_route rows, and on every other way
        out of this method. skip_go (a text): the character already stands
        on the start point (a transfer arrived): no go, go_row is a pseudo
        row (not written). New keys: log (the script log path), go_skipped,
        t_go, t_script (seconds)."""
        go_cmd, go_log, hand_cmd, hand_log = hand
        res = {"state": "", "keep": False, "go_row": None, "rc": None, "code": None, "why": "",
               "pos": "", "found": [], "rows": [], "last": "", "ids": [],
               "log": os.path.join(self.paths.logs, hand_log), "go_skipped": "", "t_go": 0.0, "t_script": 0.0}
        t_go = self.clock()
        if skip_go:
            row, alive = {"verdict": "arrived", "skipped": True}, False
            res["go_skipped"] = skip_go
        else:
            self._leg = "seek" if self.seeker_route(n) else "hand"     # (menu int6, M09) the go to the start
            try:
                row, alive = self._live_walk(n, "go", go_cmd, go_log, lock, release=False,
                                             env_extra=self._go_env(fast),
                                             early=bool(fast and fast.early))
            finally:
                self._leg = None
        res["t_go"] = self.clock() - t_go
        try:
            return self._hand_after_go(n, hand, row, alive, res, tag)
        finally:
            if getattr(self, "_pending_go", None) is not None:
                self._reap_go()             # (menu b9) every way out: the early go is collected and recorded

    def _go_env(self, fast):
        """(menu b10) The env of a round's go: NAVGO_KEEP_BWSTOP=1 on EVERY go of a --hand-round (round_go_env, set
        by hand_round), so that navgo.sh never removes BARWATCH_STOP between two groups (00:36: code 8, barwatch
        restarted by barwatch_auto.sh between two groups); plus the b9 early env."""
        env = dict(getattr(self, "round_go_env", None) or {})
        env.update((fast.go_env() if fast else None) or {})
        return env or None

    def _hand_after_go(self, n, hand, row, alive, res, tag):
        """(menu b9: the rest of the b5 _hand_core, unchanged apart from the collection of an early go)"""
        go_cmd, go_log, hand_cmd, hand_log = hand
        res["go_row"] = row
        if alive:
            res.update(state="alive", keep=True)
            return res
        if row is None:
            res["state"] = "start_failed"
            return res
        if row.get("verdict") != "arrived":
            res["state"] = "go_not_arrived"
            res["pos"] = last_pos(self._read(os.path.join(self.paths.logs, go_log)))
            return res
        route = self.d.hand_route(n)
        ids = self.d.hand_route_ids(route["script"])
        # (stay_window, B2) the owner's keep start talks to the picked NPC only (route_talk.sh HAND_KEEP_WINDOW): his
        # row
        kenv = self.keep_env("hand", n) if getattr(self, "_plain_on", False) else {}
        if kenv:
            ids = [n.npc_id]
        res["ids"] = ids
        rs = getattr(self, "round_stop_path", None)
        if rs and os.path.exists(rs):
            # (menu b5 review) Ctrl+C (or ROUND_STOP) during the go of a --hand-round: the script is not started
            res["state"] = "round_stop"
            res["pos"] = last_pos(self._read(os.path.join(self.paths.logs, go_log)))
            return res
        logpath = os.path.join(self.paths.logs, hand_log)
        t_start = self._now_text()
        t0 = self.clock()
        try:
            # (menu int6, M21) the interactive start stays at the NPC (route_talk.sh ROUTE_TALK_BACK=0, seek.sh
            # SEEK_BACK=0); the rounds never set it
            senv = self.stay_env("hand", n) if getattr(self, "_plain_on", False) else {}
            if int(n.map_id) == 1453:
                quiet_ids = [str(nid) for nid in ids if self.d.qo_nothing(nid)]
                if quiet_ids:
                    senv["HAND_QUEST_NOTHING"] = ",".join(quiet_ids)
            self._capwait_check_start()     # (menu int7b fix 1) a capture-wait try whose go was skipped
            # A skipped go has no supervisor to establish the marker identity.
            self._bw_prepare()
            self._walk_now(n, HAND_ROUTE_ACTION, hand_log, bw=True)    # (menu int7, H) bw_guard.sh keeps it
            proc = self.launcher.start(hand_cmd, logpath, self.paths.wowhelper, self._env(senv or None))
            if getattr(self, "_capwait", None) is not None:
                self._capwait["proc"] = proc    # (fix 1)
        except OSError as e:
            self.line(self.T("live_start_failed", err=e))
            res["state"] = "script_start_failed"
            return res
        if not getattr(self, "_plain_on", False):
            self.line(self.T("hand_started", log=logpath))
        rc, aborted = self.watch(proc, logpath, t0, script=self._script_info(n, ids) if getattr(
            self, "_plain_on", False) else None)
        self._capwait_after_watch(logpath)      # (menu int7b fix 1)
        res["keep"] = proc.poll() is None
        res["t_script"] = self.clock() - t0
        # (menu ui6e fix) the interactive action C: a go still building its map goes to the background (no wait)
        deferred = None if res["keep"] else self._bg_take_go()
        if deferred is not None:
            res["bg_go"] = True
        elif getattr(self, "_pending_go", None) is not None:
            # (menu b9) the go of an early start: collected now, so that its row comes before the hand_route rows
            gr = self._reap_go()
            if gr is not None:
                res["go_row"] = gr
        text = self._read(logpath)
        found = parse_hand_output(text, set(ids))
        end = parse_rt_end(text)
        if end is not None:
            code, why, pos = end
        else:
            # (menu b5 review) no ROUTE_TALK_END line: the script has its own exit codes; route_talk's words are
            # not borrowed (--hand-round goes on only after rc 0)
            code = rc
            why = "exit" if rc is not None else "noexit"
            pos = last_pos(text)
        last = last_line(text)
        # (callers_x25) a blindgap anywhere in the output: the failed rows carry the reason, the caller stops
        blind = blind_seen(text)
        res.update(state="done", rc=rc, code=code, why=why, pos=pos, found=found, last=last,
                   endline=end is not None, blind=blind)
        t_end = self._now_text()
        pre = ("round=" + tag + " | ") if tag else ""
        fpre = pre + (BLIND_WORD + " | " if blind else "")      # (callers_x25) the failed rows of a blind run
        self.line("")
        plain = getattr(self, "_plain_on", False)
        verdicts = {}
        seen = set()
        rt_rch = rt_reached_ids(text)
        for nid, word, line in found:
            seen.add(nid)
            verdict, reason = hand_verdict(word)
            wn_ = wrong_npc_val(line)
            sfd_ = self.stand_far_d(nid, text)
            if verdict == HAND_VERDICT_REACHED and word != "window":
                if wn_:
                    verdict, reason = HAND_VERDICT_FAILED, "wrong_npc=%s | %s" % (wn_, reason)
                elif sfd_ is not None:
                    verdict, reason = HAND_VERDICT_FAILED, "stand_far=%s | %s" % (sfd_, reason)
                elif end is not None and code not in (0, 5) and (rt_rch is None or str(nid) not in rt_rch):
                    verdict, reason = HAND_VERDICT_FAILED, "route_talk %s (code=%s) | %s" % (why, code, reason)
            if verdict == HAND_VERDICT_REACHED and self.d.qo_nothing(nid):
                # (menu b10) quest-only, nothing for this character: reached only with a selection proof
                ok_, how_ = qo_proof(word, line)
                if ok_:
                    reason = "questonly proof how=%s | %s" % (how_, reason)
                else:
                    verdict, reason = HAND_VERDICT_FAILED, "questonly: no selection proof (how=%s) | %s" % (how_, reason)
            detail = line if verdict == HAND_VERDICT_REACHED else "last: " + last
            res["rows"].append(self._hand_row(n, nid, hand_cmd, hand_log, rc, t_start, t_end, t0, verdict,
                                              "%s%s | rc=%s %s | %s" % (
                                                  pre if verdict == HAND_VERDICT_REACHED else fpre, reason, rc, why,
                                                  detail)))
            verdicts[nid] = (verdict, word, line)
            if not plain:
                self.line(self.T("hand_result_line", id=nid, verdict=verdict, word=word))
        missing = [i for i in ids if i not in seen]
        for nid in missing:
            # (menu b5) a failed replay is recorded too
            res["rows"].append(self._hand_row(n, nid, hand_cmd, hand_log, rc, t_start, t_end, t0,
                                              HAND_VERDICT_FAILED,
                                              "%snoresult | rc=%s %s | last: %s" % (fpre, rc, why, last)))
        if plain:
            # (menu int6, M09) one plain verdict per NPC, the place, the program's words below
            route = self.d.hand_route(n) or {}
            sxy = (fnum(route.get("start_x")), fnum(route.get("start_y")))
            back_ok = bool(re.search(r"ROUTE_TALK back at|back=ok", text))
            if self.portal_route(n) and not jennea(n) and code in (0, 1):
                back_ok = True      # (int6b, should-fix 2) the tour's codes 0 / 1: back on its start (its head)
            stay = bool(self.stay_env("hand", n)) and code in (0, 1, None) and not back_ok
            self._keep_now = bool(kenv)
            vk = verdicts.get(n.npc_id) or ("", "", "")
            if kenv and vk[0] == HAND_VERDICT_REACHED and vk[1] == "window" and not back_ok:
                self.window_left_write(n, "hand")       # (stay_window, B5) closed by the next start
            if stay and end is not None and not self.seeker_route(n):
                # (int6b, should-fix 1) where and how the menu left it; (int6c, review note) named after the NPC the
                # place line names (script_result: the last one reached, in the route's order)
                reached_ids = [i for i in ids if (verdicts.get(i) or ("",))[0] == HAND_VERDICT_REACHED]
                self.stay_after_hand(n, ids, pos, last_id=reached_ids[-1] if reached_ids else None)
            self.script_result(n, ids, verdicts, code, why, pos, text,
                               [self.T("raw_script_end", rc="" if rc is None else rc, log=logpath)],
                               back_ok, sxy if None not in sxy else None, stay=stay)
        else:
            if missing:
                self.line(self.T("hand_missing", ids=", ".join(missing)))
            self.line(self.T("hand_done", rc="" if rc is None else rc, n=len(found), log=logpath))
            self.line(self.T("hand_end_line", code="" if code is None else code, why=why, pos=pos or "-"))
            if blind:
                self.line(blind_gap_text(self.paths))
        if deferred is not None:
            self._bg_take_done(deferred)    # (menu ui6e fix) the rows follow the go's row
        self.d.reload_targets()
        return res

    def _bw_from_supervisor(self, token):
        """A delayed launcher may see a new external hold. Never infer authorship from its absence at start."""
        owner = ""
        path = os.path.join(self.paths.logs, "menu_bw_" + token + ".owner")
        try:
            with open(path, "rb") as f:
                receipt = bw_file.as_text(bw_file.opened_id(f))
                raw = f.read(256)
            if receipt and re.fullmatch(token.encode("ascii") + rb" [0-9]+-[0-9]+-[0-9]+-0\n", raw):
                owner = raw[33:-1].decode("ascii")
                try:
                    bw_file.remove_owned(path, receipt)
                except OSError:
                    pass
        except OSError:
            pass
        if owner and owner == _bw_identity(self.paths):
            self._bw_claim(owner=owner)
            return
        # Even if the path is absent, a later _bg_save/_bg_collect must
        # not adopt a hold that appears after this observation.
        self._bw_preexisting = True
        self._bw_managed = self._bw_carry = False
        self._bw_owned_id = ""
        if os.path.lexists(os.path.join(self.paths.wowhelper, "BARWATCH_STOP")):
            self._bw_kept_log("BARWATCH_STOP kept (no matching creator receipt)")

    def _bw_claim(self, carry=False, owner=None):
        """Remember the first identity through a hold, never adopt a later replacement."""
        if self._bw_preexisting:
            return
        self._bw_managed = True
        if not self._bw_owned_id:
            # A just-launched supervisor may not have created the marker yet.
            self._bw_owned_id = owner or _bw_identity(self.paths)
        if carry:
            self._bw_carry = True

    def _bw_kept_log(self, msg):
        try:
            with open(os.path.join(self.paths.logs, "barwatch_ownership.log"), "a",
                      encoding="ascii", newline="\n") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S") + " " + msg + "\n")
        except OSError:
            pass

    def _bw_before_start(self):
        """Observe external holds before any creator runs, including between menu actions."""
        if not self.live or self.paths is None or self._bw_managed or getattr(self, "_bw_carry", False):
            return
        prior = os.path.lexists(os.path.join(self.paths.wowhelper, "BARWATCH_STOP"))
        if prior and not self._bw_preexisting:
            self._bw_kept_log("BARWATCH_STOP kept (pre-existing)")
        self._bw_preexisting = prior

    def release_barwatch(self, say, keep=False, plain=False):
        """(menu b5b, 2026-11-26) The end of hand work (a hand action of the
        detail page, or a whole --hand-round): remove wowhelper/BARWATCH_STOP,
        which the launchers create and never remove (hand_1126/bw_guard.sh),
        so that barwatch_auto.sh may start the account owner's monitor again;
        navgo.sh removes it the same way after every program walk. Not
        between the groups of a round. keep (a launcher still runs): the file
        stays. Prints one line (plain: in English, for the ASCII log of
        --hand-round); never raises. Returns the line."""
        bw = os.path.join(self.paths.wowhelper, "BARWATCH_STOP")
        err = ""
        owner = self._bw_owned_id
        managed = self._bw_managed
        if not keep:
            self._bw_carry = False      # (menu int7, H) removed here: nothing left for _bw_release_carry
        self._bw_managed = False
        self._bw_owned_id = ""
        present = os.path.lexists(bw)
        replaced = (not self._bw_preexisting and present and
                    (not managed or not owner or owner != _bw_identity(self.paths)))
        if self._bw_preexisting or replaced:
            self._bw_carry = False
            self._bw_preexisting = True
            msg = "BARWATCH_STOP kept (replaced)" if replaced else "BARWATCH_STOP kept (pre-existing)"
            if replaced:
                self._bw_kept_log(msg)
            try:
                say(msg)
            except Exception:
                pass
            return msg
        try:
            if keep:
                st = "kept"
            elif present:
                bw_file.remove_owned(bw, owner)
                st = "removed"
            else:
                st = "absent"
        except OSError as e:
            st, err = "failed", e
        if plain:
            msg = {"kept": "BARWATCH_STOP left in place: a launcher still runs (%s)",
                   "removed": "BARWATCH_STOP removed: the hand work has ended, barwatch_auto may start barwatch "
                              "again (%s)",
                   "absent": "BARWATCH_STOP was not there at the end of the hand work (%s)",
                   "failed": "BARWATCH_STOP could not be removed (%s): " + str(err)}[st] % bw
        else:
            msg = self.T("hand_bw_" + st, file=bw, err=err)
        try:
            say(msg)
        except Exception:
            pass
        return msg

    def _bw_keep_for_start(self, res):
        """(menu int7b, item 5a; replaces int7's keep-for-retry) The release of a hand / 3D-map / seek action while a start
        of the menu is asked for (self._bw_hold: the capture wait of item 5b): the file stays for that start
        (self._bw_carry; removed once when the wait ends). True = do not release now."""
        if not self._bw_preexisting and getattr(self, "_bw_hold", False) and not (res and res.get("keep")):
            self._bw_claim(carry=True)
            return True
        return False

    def _action_ended(self, lock, res):
        """(menu int7b, item 5a) The programs of a hand / 3D-map / seek action have ended (no launcher alive, no go of it
        finishing in the background with this lock): the menu lock, menu_walk_now.json and data/nav/STOP of the
        owner's Ctrl+C go now, before the result screen waits for its key (BARWATCH_STOP: the action's release(),
        called just before). A start asked later takes the lock again as every start does. Never raises."""
        if res and res.get("keep"):
            return
        self._walk_now_done()
        self._stop_file_done()
        if lock and not self._bg_holds(lock) and self._lock_pid(lock) == os.getpid():
            self._unlock_file(lock)

    def _bw_release_carry(self):
        """(menu int7, H) BARWATCH_STOP that this menu holds for a start that may follow (self._bw_carry: kept by an A / B
        walk's navgo.sh with NAVGO_KEEP_BWSTOP=1, by a walk collected while a start was asked for) is removed here, once.
        A walk of this menu still finishing with that file (self._bg_walk with bw) keeps it: _bg_collect removes it.
        (menu int7b, item 5a) While a start of the menu is still asked for (self._bw_hold: the gate's wait, the capture
        wait) the carry stays. Never raises; prints nothing."""
        if not getattr(self, "_bw_carry", False) or getattr(self, "_bw_hold", False):
            return
        self._bw_carry = False
        p = getattr(self, "_bg_walk", None)
        if p is not None and p.get("bw"):
            return
        try:
            self.release_barwatch(lambda msg: None)
        except Exception:       # noqa - release_barwatch never raises; defensive
            pass

    def _hand_row(self, n, nid, hand_cmd, hand_log, rc, t_start, t_end, t0, verdict, reason):
        row = {"t_start": t_start, "t_end": t_end, "map_id": n.map_id, "npc_id": nid,
               "action": HAND_ROUTE_ACTION, "command": subprocess.list2cmdline(hand_cmd),
               "log_name": hand_log, "navgo_exit": "" if rc is None else rc,
               "driver_exit": "", "verdict": verdict, "hard_stop": "",
               "reason": reason[:200], "seconds": int(self.clock() - t0), "walked_yd": ""}
        sink = getattr(self, "_row_sink", None)
        if sink is not None:
            sink.append(row)        # (menu ui6e fix) written after the go's row by _bg_collect
            return row
        append_tsv(self.paths.runs_file(False), RUN_COLUMNS, row)
        return row

    # ------------------------------------------------------------ (menu b9) transfers and walks back
    def _transfer_row(self, n, cmd, log, rc, t_start, t0, verdict, reason, walked=""):
        """One menu_runs.tsv row of action 'transfer' (TRANSFER_ACTION): verdict 'arrived' or 'transfer_<walk2 word>'.
        --report counts no row of this action (its counts read visit, hand, hand_route, mesh_route and seek rows);
        it shows up only among the last three results of the group's first NPC, as a go row does."""
        row = {"t_start": t_start, "t_end": self._now_text(), "map_id": n.map_id, "npc_id": n.npc_id,
               "action": TRANSFER_ACTION, "command": subprocess.list2cmdline(cmd) if cmd else "",
               "log_name": log, "navgo_exit": "" if rc is None else rc, "driver_exit": "", "verdict": verdict,
               "hard_stop": "", "reason": reason[:200], "seconds": int(self.clock() - t0), "walked_yd": walked}
        append_tsv(self.paths.runs_file(False), RUN_COLUMNS, row)
        return row

    def _hud(self):
        f = getattr(self, "hud_read", None)
        try:
            return f() if f else None
        except Exception:
            return None

    def _standing_checks(self, say, want=None, want_yd=None):
        """(menu b9) The checks before a transfer or a skipped go (what navgo.sh / navgo_wait.sh check before a go):
        returns ('ok', (x, y)), ('go', why) for a case the go handles itself, or ('stop', why) for a hard reason.
        Order: the process list (barwatch.exe running -> go), two hud reads 1 s apart (unreadable -> go; map not 1453,
        flags falling / swimming / dead or unknown -> stop; an edit box with the focus -> go; the position changed
        or speed not 0 -> one more read after 4 s, a change again -> stop: someone else moves the character), the
        capture rate (below navgo.sh's limit -> go), and with want the distance to that point (more than want_yd ->
        go)."""
        procs = self.proc_lister()
        if procs is None:
            return "go", "the process list cannot be read"
        if any((nm or "").lower() == "barwatch.exe" for nm, cl in procs):
            return "go", "barwatch.exe runs (the go waits for it)"
        h1 = self._hud()
        if h1 is None:
            return "go", "the hud cannot be read"
        if h1.get("map") != str(LAUNCHER_MAPS[0]):
            return "stop", "the character is on map %s, not %s" % (h1.get("map"), LAUNCHER_MAPS[0])
        fb = flags_bad(h1.get("flags1"))
        if fb is None:
            return "stop", "flags1=%s cannot be read (falling / swimming / dead unknown)" % h1.get("flags1")
        if fb and not flags_only_falling(h1.get("flags1")):
            return "stop", "flags1=%s: falling / swimming / dead" % h1.get("flags1")
        # (b9 fix, review) FALLING alone: decided below, once the reads show whether the character stands still
        if h1.get("focus", "") != "-":
            return "go", "an edit box has the focus (focus=%s): navgo_wait.sh waits for it" % h1.get("focus")
        self.sleep(1)
        h2 = self._hud()
        if h2 is None:
            return "go", "the hud cannot be read"
        if h2.get("pos") != h1.get("pos") or h2.get("speed") != "0.000":
            self.sleep(4)
            h3 = self._hud()
            if h3 is None or h3.get("pos") != h2.get("pos") or h3.get("speed") != "0.000":
                return "stop", "the character is moving (%s -> %s -> %s): someone else has it" % (
                    h1.get("pos"), h2.get("pos"), (h3 or {}).get("pos"))
            h2 = h3
        fb = flags_bad(h2.get("flags1"))
        if fb is None or (fb and not flags_only_falling(h2.get("flags1"))):
            return "stop", "flags1=%s: falling / swimming / dead (or unreadable)" % h2.get("flags1")
        # here the character stands still (same position in the last two reads, speed 0.000): a FALLING bit alone
        # is the stale bit navmap.py ignores while standing (0x20207 / 0x24207 in the logs of 2026-11-26)
        if h2.get("focus", "") != "-":
            return "go", "an edit box has the focus (focus=%s)" % h2.get("focus")
        xy = hud_xy(h2)
        if xy is None:
            return "go", "the hud gave no position"
        ch = getattr(self, "char_hash", None)
        if ch and h2.get("hash") and h2.get("hash") != ch:
            # (b9 fix, review note) another character: the go refuses it with its own message
            return "go", "the hud shows character hash %s, not %s" % (h2.get("hash"), ch)
        # (b9 fix, review) an old read-only recorder (navgo.sh step 7, hudlog 900 s) still captures the screen and
        # halves the measured rate: it is ended first, the way navgo.sh step 1 does (nav_stop.flag, wait, remove)
        flag = os.path.join(self.paths.logs, "nav_stop.flag")
        if os.path.lexists(flag) or self._stop_file():
            return "stop", "stop before recorder check"
        rec = self._stop_recorder(procs)
        if rec == "blocked" or os.path.lexists(flag) or self._stop_file():
            return "stop", "stop during recorder check"
        if rec == "running":
            return "go", "an old recorder (nav_rec.exe) did not end within %d s; the go ends it itself" % (
                REC_STOP_WAIT)
        cap = getattr(self, "capture_rate", None)
        lim = getattr(self, "fps_limit", 15)
        try:
            rate = cap() if cap else None
        except Exception:
            rate = None
        if os.path.lexists(flag) or self._stop_file():
            return "stop", "stop during capture check"
        if rate is None or rate < lim:
            return "go", "capture rate %s below %s a second (navgo.sh's check refuses that too; recorder: %s)" % (
                rate, lim, rec)
        if want is not None and yd_between(xy, want) > want_yd:
            return "go", "the character stands %.1f yd from %.4f,%.4f (limit %.1f yd)" % (
                yd_between(xy, want), want[0], want[1], want_yd)
        return "ok", xy

    def _stop_recorder(self, procs):
        """(b9 fix) procs: the process list read at the start of the checks (before any hud read, so a nav_rec.exe
        in it is a recorder, not one of our own short reads). None in it: 'none'. Else nav_stop.flag is created
        (nothing walks at this point: the go is collected and no walk of ours runs), the list is read again once a
        second up to REC_STOP_WAIT times. A stop we cannot account for is 'blocked'."""
        if not any((nm or "").lower() == "nav_rec.exe" for nm, cl in procs):
            return "none"
        flag = os.path.join(self.paths.logs, "nav_stop.flag")
        owner = {}
        if not self._set_flag(flag, owner=owner) or not owner.get("cleanup_identity"):
            return "blocked"
        st = "running"
        try:
            for i in range(REC_STOP_WAIT):
                self.sleep(1)
                p2 = self.proc_lister()
                if p2 is not None and not any((nm or "").lower() == "nav_rec.exe" for nm, cl in p2):
                    st = "stopped"
                    break
        finally:
            released = self._remove_watch_flag(flag, owner)
        if not released or os.path.lexists(flag):
            return "blocked"
        self.line("checks: an old recorder (nav_rec.exe) %s before the capture test" % (
            "was ended" if st == "stopped" else "did not end"))
        return st

    def _stop_file(self):
        """(b9 fix, review must-fix) The first stop file of the round that exists (data/nav/STOP,
        data/nav/<map>/STOP, data/npcmenu/ROUND_STOP; Ctrl+C writes the last one), else ''."""
        cands = [os.path.join(self.paths.nav, "STOP"), os.path.join(self.paths.nav, str(LAUNCHER_MAPS[0]), "STOP"),
                 getattr(self, "round_stop_path", None) or os.path.join(self.paths.data, ROUND_STOP_NAME)]
        for p in cands:
            if os.path.exists(p):
                return p
        return ""

    def _hsh_walk(self, route_file, timeout, logname, plain=False):
        """(menu b9) bash hand_1126/h.sh route <file> <timeout> through the launcher (the executor of h.sh, round
        23), watched like every walk. BARWATCH_STOP is created first (bw_guard.sh does the same). Returns (rc,
        hs_result dict, command, alive, aborted) - (b9 fix) aborted: Ctrl+C was confirmed during the walk."""
        self._bw_prepare()
        cmd = [self.paths.bash, to_posix(os.path.join(self.paths.wowhelper, *TRANSFER_HSH)), "route",
               os.path.abspath(route_file).replace("\\", "/"), str(int(timeout))]
        logpath = os.path.join(self.paths.logs, logname)
        t0 = self.clock()
        self._here_moved()      # (menu int7c, item 4) the character walks: the menu's start read is old now
        env = self._env()
        if not _bw_identity(self.paths):
            raise OSError("monitor hold missing or invalid before transfer")
        if self._stop_file() or os.path.lexists(os.path.join(self.paths.logs, "nav_stop.flag")):
            raise OSError("stop before transfer")
        proc = self.launcher.start(cmd, logpath, self.paths.wowhelper, env)
        if not plain:
            self.line("walk started: %s (output %s)" % (subprocess.list2cmdline(cmd[1:]), logpath))
        rc, aborted = self.watch(proc, logpath, t0)
        return rc, hs_result(self._read(logpath)), cmd, proc.poll() is None, bool(aborted)

    def walk_back(self, route_file, idx, stall_pos, label, say):
        """(menu b9) The walk back of hand_1126/verify_loop.sh v2 after a walk that stopped: the character is walked
        from where it stands back along the points 0 .. idx-1 of route_file to the route's first point. Only when
        the hud shows map 1453, no edit box, flags clear and the character within BACK_START_YD of stall_pos; it
        counts when walk2 says arrived and the hud then shows the character within BACK_END_YD of the first point.
        Returns (True, (x, y)) or (False, why). idx < 1: nothing passed, the character is at the start already
        (True, the first point; nothing walked)."""
        head, pts = route_points(route_file)
        if not pts:
            return False, "route file %s has no point" % route_file
        p0 = (float(pts[0][0]), float(pts[0][1]))
        if idx is None or stall_pos is None:
            return False, "the walk's idx / position is unknown"
        sf = self._stop_file()
        if sf:
            # (b9 fix, review must-fix) Ctrl+C or a stop file: nothing more is walked
            return False, "the stop file %s exists: not walking back" % sf
        bf = blind_flag(self.paths)
        if bf:
            return False, "not walking back: " + blind_flag_text(bf)      # (callers_x25)
        h = self._hud()
        cur = hud_xy(h)
        if idx < 1:
            # (b9 fix, review note) nothing passed: the position is read, not assumed (the first point when the hud
            # cannot be read, as before)
            return True, (cur if cur is not None else p0)
        if h is None or cur is None or h.get("map") != str(LAUNCHER_MAPS[0]) or h.get("focus", "") != "-":
            return False, "hud %s: not walking back" % ("unreadable" if h is None else "map %s focus %s pos %s" % (
                h.get("map"), h.get("focus"), h.get("pos")))
        fb = flags_bad(h.get("flags1"))
        if fb and flags_only_falling(h.get("flags1")) and h.get("speed") == "0.000":
            # (b9 fix, review) FALLING alone: one more read; standing still there means the stale bit
            self.sleep(1)
            h2 = self._hud()
            if h2 is not None and h2.get("pos") == h.get("pos") and h2.get("speed") == "0.000" and \
                    flags_bad(h2.get("flags1")) is not None and \
                    (not flags_bad(h2.get("flags1")) or flags_only_falling(h2.get("flags1"))):
                fb = False
        if fb is not False:
            return False, "flags1=%s: not walking back" % h.get("flags1")
        d = yd_between(cur, stall_pos)
        if d > BACK_START_YD:
            return False, "the character is %.1f yd from where the walk stopped (%.4f,%.4f): not walking back" % (
                d, stall_pos[0], stall_pos[1])
        stamp = datetime.datetime.fromtimestamp(self.clock()).strftime("%H%M%S")
        bf = os.path.join(self.paths.logs, "menu_back_%s_%s.txt" % (label, stamp))
        try:
            with open(bf, "w", encoding="utf-8", newline="\n") as f:
                f.write(back_route_text(head, pts, idx, cur))
        except (OSError, ValueError) as e:
            return False, "the walk back file could not be written: %s" % e
        # (menu b10) verify_loop.sh v7 (02:10): the time limit follows the length (the harbour route's 700 yd ran into
        # the fixed 60 s)
        blen = yd_between(cur, (float(pts[min(idx, len(pts)) - 1][0]), float(pts[min(idx, len(pts)) - 1][1]))) + \
            route_len_yd(pts[:min(idx, len(pts))])
        try:
            rc, r, cmd, alive, aborted = self._hsh_walk(bf, max(BACK_TIMEOUT, int(blen / 5.0 + 30)),
                                                        "menu_back_%s_%s_out.txt" % (label, stamp))
        except OSError as e:
            return False, "the walk back could not be started: %s" % e
        if alive:
            self.walk_alive = True
            return False, "the walk back still runs after its watch ended"
        if aborted or r["word"] == "stopped" or self._stop_file():
            return False, "the walk back was stopped (%s)" % (
                "Ctrl+C" if aborted else (self._stop_file() or "result=stopped"))
        say("walk back from %.4f,%.4f (stopped at idx %s, %d points): %s" % (
            cur[0], cur[1], idx, min(idx, len(pts)) + 1, r["line"] or "no result"))
        if r["word"] == BLIND_WORD:
            return False, "the walk back ended blindgap; " + blind_gap_text(self.paths)      # (callers_x25)
        if r["word"] != "arrived":
            return False, "the walk back did not arrive (%s)" % (r["line"] or "no result word")
        h2 = self._hud()
        p2 = hud_xy(h2)
        if p2 is None:
            return False, "no position after the walk back"
        if yd_between(p2, p0) > BACK_END_YD:
            return False, "the walk back ended %.1f yd from the route's first point %.4f,%.4f" % (
                yd_between(p2, p0), p0[0], p0[1])
        return True, p2

    def transfer(self, k, n, info, planner, cur, label, say):
        """(menu b9) Before group k: walk to its start point on the 3D map instead of the go, when possible.
        info: dict goal (x, y) of the launcher's route start or None, why. cur: where the character stands (the
        previous group's end position, or --from). Returns dict state ('skip': the go is skipped, the character
        stands within TRANSFER_ARRIVE_YD of the goal; 'go': the go as today, the character on known ground; 'stop':
        a hard reason), why, pos, walked (True when a transfer walk was made and failed: counts for
        TRANSFER_FAILS_STOP), row."""
        out = {"state": "go", "why": "", "pos": cur, "walked": False, "row": None}
        goal = info.get("goal")
        if goal is None:
            out["why"] = info.get("why") or "no transfer"
            return out
        if cur is None:
            out["why"] = "the character's position is unknown"
            return out
        t_start = self._now_text()
        t0 = self.clock()
        d0 = yd_between(cur, goal)
        if d0 <= TRANSFER_ARRIVE_YD:
            st, val = self._standing_checks(say, want=goal, want_yd=TRANSFER_ARRIVE_YD)
            if st != "ok":
                out.update(state=st, why=val)
                return out
            dd = yd_between(val, goal)
            out["row"] = self._transfer_row(n, None, "", None, t_start, t0, "arrived",
                                            "b9 transfer %d: already %.1f yd from the start point %.4f,%.4f; nothing "
                                            "walked, go skipped" % (k, dd, goal[0], goal[1]), "0")
            out.update(state="skip", why="already %.1f yd from the start point" % dd, pos=val)
            return out
        row = planner.result(k) if planner is not None else None
        if row is None:
            out["why"] = "transfer not planned (planner %s)" % (planner.state() if planner is not None else "off")
            return out
        if row.get("ok") != "1":
            out["why"] = "transfer not planned: %s" % row.get("why", "?")
            return out
        pf = (fnum(row.get("from_x")), fnum(row.get("from_y")))
        rf = row.get("route", "")
        if None in pf or not rf or not os.path.isfile(rf):
            out["why"] = "transfer route file missing (%s)" % rf
            return out
        if yd_between(cur, pf) > TRANSFER_FROM_YD:
            out["why"] = "the character stands %.1f yd from the transfer's first point (limit %.1f yd)" % (
                yd_between(cur, pf), TRANSFER_FROM_YD)
            return out
        st, val = self._standing_checks(say, want=pf, want_yd=TRANSFER_FROM_YD)
        if st != "ok":
            out.update(state=st, why=val)
            return out
        sf = self._stop_file()
        if sf:
            # (b9 fix, review must-fix) a stop file appeared during the checks: nothing is walked
            out.update(state="stop", why="the stop file %s exists" % sf)
            return out
        length = fnum(row.get("len_yd"), 0.0)
        timeout = int(max(40, min(300, length / 3.0 + 30)))
        stamp = datetime.datetime.fromtimestamp(self.clock()).strftime("%m%d_%H%M%S")
        log = "menu_transfer_%s_%s.txt" % (n.npc_id, stamp)
        say("transfer %d: %.1f yd on the 3D map from %.4f,%.4f to %.4f,%.4f (timeout %d s)" % (
            k, length, pf[0], pf[1], goal[0], goal[1], timeout))
        try:
            rc, r, cmd, alive, aborted = self._hsh_walk(rf, timeout, log)
        except OSError as e:
            out.update(state="stop", why="the transfer walk could not be started: %s" % e)
            return out
        if alive:
            self.walk_alive = True
            out.update(state="stop", why="the transfer walk still runs after its watch ended")
            return out
        base = "b9 transfer %d: %s; plan %.1f yd from %.4f,%.4f to %.4f,%.4f" % (
            k, r["line"] or "no result word", length, pf[0], pf[1], goal[0], goal[1])
        sf = self._stop_file()
        if aborted or r["word"] == "stopped" or sf:
            # (b9 fix, review must-fix) Ctrl+C (ROUND_STOP written, walk2 result=stopped) or a stop file made by
            # hand during the walk: no walk back, no go; the round stops where the character stands
            why = "Ctrl+C" if aborted else (("the stop file %s" % sf) if sf else "walk2 result=stopped")
            out["row"] = self._transfer_row(n, cmd, log, rc, t_start, t0, "transfer_stopped",
                                            base + "; stopped (%s): nothing more walked" % why)
            out.update(state="stop", why="the transfer walk was stopped (%s); nothing more is walked" % why,
                       pos=r["pos"] or cur)
            return out
        if r["word"] in TRANSFER_STOP_WORDS:
            # (callers_x25) blindgap (a step without fresh frames, or the latch refused it: the character may stand
            # tens of yards from its last known place), water, fall: no walk back from an unknown place, no go;
            # the round stops where the character stands and a person looks first
            if r["word"] == BLIND_WORD:
                why = blind_gap_text(self.paths)
            else:
                why = ("%s: the transfer walk ended with result=%s (the character may be in water or below a drop); "
                       "look at the character" % (r["word"], r["word"]))
            out["row"] = self._transfer_row(n, cmd, log, rc, t_start, t0, "transfer_" + r["word"],
                                            base + "; %s: no walk back, nothing more walked" % r["word"])
            out.update(state="stop", why="the transfer walk ended %s; nothing more is walked; %s" % (r["word"], why),
                       pos=r["pos"] or cur, walked=True)
            return out
        if r["word"] == "arrived" and r["pos"] is not None and yd_between(r["pos"], goal) <= TRANSFER_ARRIVE_YD:
            out["row"] = self._transfer_row(n, cmd, log, rc, t_start, t0, "arrived",
                                            base + "; go skipped", "%.0f" % length)
            out.update(state="skip", why="transfer arrived %.1f yd from the start point" % yd_between(r["pos"], goal),
                       pos=r["pos"])
            return out
        word = r["word"] or "noresult"
        if r["word"] == "":
            # (b9 fix, review note) no result word can also mean the executor walked and then crashed or its output
            # was cut: the hud tells. Within 3 yd of the transfer's first point: nothing walked (below). Farther:
            # walked back from the nearest route point when the character stands within BACK_START_YD of it,
            # else the round stops (never a go from an unknown place)
            hc = hud_xy(self._hud())
            if hc is None:
                out["row"] = self._transfer_row(n, cmd, log, rc, t_start, t0, "transfer_noresult",
                                                base + "; no result word and no hud position: stopped")
                out.update(state="stop", why="transfer: no result word and the hud cannot be read")
                return out
            if yd_between(hc, pf) > BACK_START_YD:
                pts_ = route_points(rf)[1]
                near = min(range(len(pts_)), key=lambda i: yd_between(hc, (float(pts_[i][0]), float(pts_[i][1]))))
                dn = yd_between(hc, (float(pts_[near][0]), float(pts_[near][1])))
                out["walked"] = True
                if dn > BACK_START_YD:
                    out["row"] = self._transfer_row(n, cmd, log, rc, t_start, t0, "transfer_noresult",
                                                    base + "; no result word, the character is off the route")
                    out.update(state="stop", why="transfer: no result word and the character stands %.1f yd from "
                               "the nearest point of the transfer route: not walked back" % dn, pos=hc)
                    return out
                ok, val = self.walk_back(rf, near + 1, hc, label, say)
                if not ok:
                    out["row"] = self._transfer_row(n, cmd, log, rc, t_start, t0, "transfer_noresult",
                                                    base + "; walk back FAILED: " + val)
                    out.update(state="stop", why="the transfer gave no result word, the character stands %.1f yd "
                               "from its first point, and the walk back failed: %s" % (yd_between(hc, pf), val),
                               pos=hc)
                    return out
                out["row"] = self._transfer_row(n, cmd, log, rc, t_start, t0, "transfer_noresult",
                                                base + "; walked back to its first point, the go follows")
                out.update(state="go", why="transfer noresult, walked back", pos=val)
                return out
        if r["word"] in ("", "toofar"):
            # nothing was walked (the executor did not run, or walk2 refused the first segment): the go from here
            out["row"] = self._transfer_row(n, cmd, log, rc, t_start, t0, "transfer_" + word,
                                            base + "; nothing walked, the go follows")
            out["why"] = "transfer %s: nothing walked" % word
            return out
        out["walked"] = True
        idx = r["idx"] if r["word"] != "arrived" else len(route_points(rf)[1])
        ok, val = self.walk_back(rf, idx, r["pos"], label, say)
        if not ok:
            out["row"] = self._transfer_row(n, cmd, log, rc, t_start, t0, "transfer_" + word,
                                            base + "; walk back FAILED: " + val)
            out.update(state="stop", why="the transfer ended with %s and the walk back failed: %s" % (word, val))
            return out
        out["row"] = self._transfer_row(n, cmd, log, rc, t_start, t0, "transfer_" + word,
                                        base + "; walked back to its first point, the go follows")
        out.update(state="go", why="transfer %s, walked back" % word, pos=val)
        return out

    def recover_stall(self, res, label, say):
        """(menu b9, part recover) After a launcher that ended with code 2 noroute: when its way in stalled or timed
        out ("route in: result=stall|timeout"), walk back along the passed points of its route (walk_back). Returns
        (True, (x, y)) when the character stands on the route's first point again, else (False, why)."""
        text = self._read(res.get("log", ""))
        mr = RX_RT_ROUTE.search(text)
        mi = list(RX_RT_IN.finditer(text))
        if not mr or not mi:
            return False, "no route_talk header / 'route in:' line in the launcher log"
        r = hs_result(mi[-1].group(1))
        if r["word"] not in ("stall", "timeout"):
            return False, "the way in ended with '%s': not walked back" % (r["word"] or "?")
        return self.walk_back(mr.group(1), r["idx"], r["pos"], label, say)

    # ------------------------------------------------------------ (menu b10) guards, way home, move-out
    def _bw_prepare(self):
        """Claim only a marker created by the menu. Leave a pre-existing hold untouched."""
        self._bw_before_start()
        try:
            with open(os.path.join(self.paths.wowhelper, "BARWATCH_STOP"), "xb") as f:
                created = bw_file.as_text(bw_file.opened_id(f))
            if not created or created != _bw_identity(self.paths):
                self._bw_preexisting = True
                self._bw_managed = self._bw_carry = False
                self._bw_owned_id = ""
                raise OSError("monitor hold changed during creation")
            if not self._bw_preexisting:
                self._bw_claim(owner=created)
        except FileExistsError:
            if not os.path.isfile(os.path.join(self.paths.wowhelper, "BARWATCH_STOP")):
                raise
            self._bw_before_start()

    def _bw_down(self, say):
        """(menu b10) verify_loop.sh bw_down: BARWATCH_STOP in place and barwatch.exe gone (the process list read
        once a second, BW_DOWN_READS times at most). True = gone. An unreadable list counts as not gone."""
        try:
            self._bw_prepare()
        except OSError:
            return False
        for i in range(BW_DOWN_READS):
            procs = self.proc_lister()
            if procs is not None and not any((nm or "").lower() == "barwatch.exe" for nm, cl in procs):
                return bool(_bw_identity(self.paths))
            self.sleep(1)
        say("monitor: barwatch.exe still runs (or the process list cannot be read) %d s after BARWATCH_STOP" %
            BW_DOWN_READS)
        return False

    def _moving_guard(self, say, what):
        """(menu b10, critique M2) Before every group, walk back, 3D way home and move-out: two hud reads
        MOVE_GUARD_GAP s apart. Returns ('ok', (x, y)) or ('stop', why). STOPS (never waits) when the hud cannot be
        read, the map is not 1453, flags1 says swimming / dead (or falling while moving), an edit box has the
        focus, the character hash differs, or the position / speed changed: the account owner may have the
        character (navgo_wait.sh would wait for five still reads and then send keys under his hand)."""
        h1 = self._hud()
        if h1 is None:
            return "stop", "%s: the hud cannot be read, so whether someone else moves the character is unknown" % what
        if h1.get("map") != str(LAUNCHER_MAPS[0]):
            return "stop", "%s: the character is on map %s, not %s" % (what, h1.get("map"), LAUNCHER_MAPS[0])
        if h1.get("focus", "") != "-":
            return "stop", "%s: an edit box has the focus (focus=%s): the account owner may be typing" % (
                what, h1.get("focus"))
        ch = getattr(self, "char_hash", None)
        if ch and h1.get("hash") and h1.get("hash") != ch:
            return "stop", "%s: the hud shows character hash %s, not %s" % (what, h1.get("hash"), ch)
        self.sleep(MOVE_GUARD_GAP)
        h2 = self._hud()
        if h2 is None:
            return "stop", "%s: the hud cannot be read (second read)" % what
        if h2.get("pos") != h1.get("pos") or h1.get("speed") != "0.000" or h2.get("speed") != "0.000":
            return "stop", "%s: the character is moving (%s -> %s, speed %s / %s): someone else has it" % (
                what, h1.get("pos"), h2.get("pos"), h1.get("speed"), h2.get("speed"))
        for h in (h1, h2):
            fb = flags_bad(h.get("flags1"))
            if fb is None:
                return "stop", "%s: flags1=%s cannot be read (falling / swimming / dead unknown)" % (
                    what, h.get("flags1"))
            if fb and not flags_only_falling(h.get("flags1")):
                return "stop", "%s: flags1=%s: falling / swimming / dead" % (what, h.get("flags1"))
        if h2.get("focus", "") != "-":
            return "stop", "%s: an edit box has the focus (focus=%s)" % (what, h2.get("focus"))
        xy = hud_xy(h2)
        if xy is None:
            return "stop", "%s: the hud gave no position" % what
        return "ok", xy

    def single_plan(self, kind, frm, to=None, block=None):
        """(menu b10) One planner job now (SinglePlanner), after the background transfer planner has ended (one
        planner process at a time). Returns (row, '') or (None, why)."""
        pl = getattr(self, "bg_planner", None)
        if pl is not None:
            for i in range(SINGLE_WAIT_S + 1):
                if pl.state() != "running":
                    break
                if i == SINGLE_WAIT_S:
                    return None, "the transfer planner still runs after %d s" % SINGLE_WAIT_S
                self.sleep(1)
        sp = getattr(self, "single_planner", None)
        if sp is None:
            return None, "no 3D-map planner"
        if getattr(sp, "missing", None):
            return None, "the 3D-map files are missing: %s" % ", ".join(sp.missing)
        try:
            row = sp(kind, frm, to, block)
        except Exception as e:
            return None, "the planner failed: %r" % (e,)
        if row is None:
            return None, "the planner gave no row"
        return row, ""

    def _route_walk(self, route_file, timeout, logname, plain=False):
        """(menu b10) One h.sh route walk with the b9 stop rules: (state, r) with state 'arrived', 'stop' (Ctrl+C,
        result=stopped, a stop file, still alive) or 'failed'; r = hs_result."""
        try:
            rc, r, cmd, alive, aborted = self._hsh_walk(route_file, timeout, logname, plain=plain)
        except OSError as e:
            return "stop", {"word": "", "line": "could not start: %s" % e, "pos": None, "idx": None}
        if alive:
            self.walk_alive = True
            return "stop", r
        if aborted or r["word"] in ("stopped", BLIND_WORD) or self._stop_file():
            return "stop", r                # (callers_x25) blindgap: stopped, never a second walk after it
        return ("arrived" if r["word"] == "arrived" else "failed"), r

    def walk_home(self, goal, label, say, kind="home", block=None, what="3D way home"):
        """(menu b10) The 3D way home of verify_loop.sh mesh_back (code 5, a failed walk back, a code 8 that walked)
        and the move-out of a levels zone (kind moveout): guard, plan one job (the planner refuses a start or goal
        with more than one floor, inside a levels zone unless at a proven point, near water, near keep-away rows,
        off known ground), the position unchanged while planning, walk, the last 1.5 - 8 yd straight, arrived
        within HOME_ARRIVE_YD. One attempt. Returns (True, (x, y)) or (False, why)."""
        sf = self._stop_file()
        if sf:
            return False, "%s: the stop file %s exists" % (what, sf)
        bf = blind_flag(self.paths)
        if bf:
            return False, "%s: %s" % (what, blind_flag_text(bf))       # (callers_x25) nothing is walked
        # (b10 fix, review should-fix C2) after a launcher code 8 barwatch.exe probably still runs: the monitor
        # down before any walk (h.sh waits only 10 s and then walks anyway)
        if not self._bw_down(say):
            return False, "%s: barwatch.exe still runs with BARWATCH_STOP in place" % what
        gs, cur = self._moving_guard(say, what)
        if gs != "ok":
            return False, cur
        lv = in_levels(getattr(self, "levels", None), cur)
        if lv is not None and not any(yd_between(cur, p) <= PROVEN_YD for p in getattr(self, "proven", []) or []):
            return False, ("%s: the character stands at %.4f,%.4f inside the levels zone %.2f,%.2f r %.0f, not within "
                           "%.0f yd of a proven point: its floor is unknown (the grid has no sanctum floor), no 3D "
                           "route is planned" % (what, cur[0], cur[1], lv[0], lv[1], lv[2], PROVEN_YD))
        row, why = self.single_plan(kind, cur, goal, block)
        if row is None:
            return False, "%s: %s" % (what, why)
        if row.get("ok") != "1" or not row.get("route") or not os.path.isfile(row.get("route")):
            return False, "%s: not planned (%s)" % (what, row.get("why", "?"))
        h = self._hud()
        if hud_xy(h) != cur:
            return False, "%s: the character moved while the route was planned (%s -> %s)" % (
                what, "%.4f,%.4f" % cur, (h or {}).get("pos"))
        length = fnum(row.get("len_yd"), 300.0)
        stamp = datetime.datetime.fromtimestamp(self.clock()).strftime("%H%M%S")
        st, r = self._route_walk(row["route"], int(max(40, min(400, length / 5.0 + 30))),
                                 "menu_%s_%s_%s_out.txt" % (kind, label, stamp))
        say("%s (%s yd planned, %s points): %s" % (what, row.get("len_yd"), row.get("points"), r["line"] or "no result"))
        if r["word"] == BLIND_WORD:
            return False, "%s ended blindgap; %s" % (what, blind_gap_text(self.paths))      # (callers_x25)
        if st != "arrived":
            return False, "%s %s (%s)" % (what, "was stopped" if st == "stop" else "did not arrive",
                                          r["line"] or "no result word")
        p2 = hud_xy(self._hud())
        if p2 is None:
            return False, "%s: no position after the walk" % what
        d = yd_between(p2, goal)
        if HOME_ARRIVE_YD < d <= HOME_LAST_MAX_YD:
            lf = os.path.join(self.paths.logs, "menu_%s_last_%s_%s.txt" % (kind, label, stamp))
            try:
                with open(lf, "w", encoding="utf-8", newline="\n") as f:
                    f.write("map 1453\nscale 17.7 11.8\nmmscale 21.3\nmmscale_in 23.7\np %.4f %.4f run\n"
                            "p %.4f %.4f run narrow stop\n" % (p2[0], p2[1], goal[0], goal[1]))
            except OSError as e:
                return False, "%s: the last-yards file could not be written: %s" % (what, e)
            st, r = self._route_walk(lf, 20, "menu_%s_last_%s_%s_out.txt" % (kind, label, stamp))
            say("%s, last %.1f yd: %s" % (what, d, r["line"] or "no result"))
            if r["word"] == BLIND_WORD:
                # (callers_x25 review) named like the first walk: the round's stop line carries the word
                return False, "%s, last %.1f yd, ended blindgap; %s" % (what, d, blind_gap_text(self.paths))
            if st != "arrived":
                return False, "%s: the last %.1f yd did not arrive" % (what, d)
            p2 = hud_xy(self._hud())
            d = yd_between(p2, goal) if p2 else 99.0
        if d > HOME_ARRIVE_YD:
            return False, "%s ended %.1f yd from %.4f,%.4f" % (what, d, goal[0], goal[1])
        return True, p2

    def start_guard(self, cur, say, label):
        """(menu b10) Before every go of a round: never call the walking program from where it refuses (HARD STOP
        level_unknown at 00:24 and 01:13 from the tower foot; off_graph_no_seen_way at 00:45 on the quay).
        Returns ('ok', cur) near a known start, ('probed', cur) after the known-ground probe said yes, ('moved',
        (x, y)) after a move-out, or ('stop', why). After 'probed' / 'moved' the caller guards again before the go."""
        lv = in_levels(getattr(self, "levels", None), cur)
        if lv is not None:
            exits = [e for e in (getattr(self, "exits", None) or []) if e["zone"] == lv]
            proven = [p for p in (getattr(self, "proven", None) or []) if yd_between(cur, p) <= PROVEN_YD]
            if not getattr(self, "home_on", False):
                return "stop", ("the character stands at %.4f,%.4f inside the levels zone %.2f,%.2f r %.0f: the walking "
                                "program refuses to start there (level_unknown); the part 'home' (move-out) is off" % (
                                    cur[0], cur[1], lv[0], lv[1], lv[2]))
            if not exits or not proven:
                return "stop", ("the character stands at %.4f,%.4f inside the levels zone %.2f,%.2f r %.0f: the walking "
                                "program refuses to start there and no move-out is possible (%s)" % (
                                    cur[0], cur[1], lv[0], lv[1], lv[2],
                                    "no exit point for this zone in %s" % EXIT_FILE if not exits else
                                    "not within %.0f yd of a proven point of %s" % (PROVEN_YD, EXIT_FILE)))
            ok, val = self.walk_home(exits[0]["xy"], label, say, kind="moveout", what="move-out of the levels zone")
            if not ok:
                return "stop", val
            return "moved", val
        if any(yd_between(cur, p) <= KNOWN_START_YD for p in getattr(self, "known_starts", None) or []):
            return "ok", cur
        row, why = self.single_plan("probe", cur)
        if row is None:
            return "stop", ("the character stands at %.4f,%.4f, not at a known start point, and the known-ground probe "
                            "failed (%s): the go is not called from an unknown place" % (cur[0], cur[1], why))
        if row.get("known") != "1":
            return "stop", ("the character stands at %.4f,%.4f, more than 3 yd from ground the walking program has "
                            "walked (walked.tsv): it would refuse (off_graph_no_seen_way)" % (cur[0], cur[1]))
        # (b10 fix, review must-fix C1) the probe can take minutes (the wait for the background planner, then the
        # planner): the caller repeats the still-character guard before the go
        return "probed", cur

    def recover_way_in(self, res, label, say):
        """(menu b10) After a launcher code 2 noroute: the way in ended with stall / timeout / waterahead -> the b9
        walk back; offroute -> walked back only when (critique S1) the last CSV_TAIL_ROWS rows of its csv carry no
        falling / swimming / dead bit, two hud reads are equal (the character stands), it stands within OFFROUTE_YD
        of the nearest passed route segment, and the probe shows one floor there. Returns (True, (x, y)) or
        (False, why)."""
        text = self._read(res.get("log", ""))
        mr = RX_RT_ROUTE.search(text)
        mi = list(RX_RT_IN.finditer(text))
        if not mr or not mi:
            return False, "no route_talk header / 'route in:' line in the launcher log"
        r = hs_result(mi[-1].group(1))
        if r["word"] in RECOVER_WORDS or r["word"] == "offroute":
            # (b10 fix, review should-fix C2) the monitor down before the walk back
            if not self._bw_down(say):
                return False, "walk back: barwatch.exe still runs with BARWATCH_STOP in place"
        if r["word"] in RECOVER_WORDS:
            gs, cur = self._moving_guard(say, "walk back")
            if gs != "ok":
                return False, cur
            return self.walk_back(mr.group(1), r["idx"], r["pos"], label, say)
        if r["word"] != "offroute":
            return False, "the way in ended with '%s': not walked back" % (r["word"] or "?")
        mc = RX_LOGCSV.search(mi[-1].group(1))
        if not mc:
            return False, "offroute: the walk's csv is not named in the 'route in:' line"
        cp = mc.group(1).replace("\\", "/")
        if not os.path.isabs(cp):
            cp = os.path.normpath(os.path.join(self.paths.wowhelper, cp))
        bad = csv_tail_bad(cp)
        if bad is None:
            return False, "offroute: the csv %s cannot be read" % cp
        if bad:
            return False, "offroute: the last rows of %s carry a falling / swimming / dead bit (1141 at 01:27)" % cp
        gs, cur = self._moving_guard(say, "offroute walk back")
        if gs != "ok":
            return False, cur
        head, pts = route_points(mr.group(1))
        idx = r["idx"] or 0
        if not pts or idx < 1:
            return False, "offroute at idx %s: nothing passed or no route points" % idx
        segs = [((float(pts[i][0]), float(pts[i][1])), (float(pts[i + 1][0]), float(pts[i + 1][1])))
                for i in range(0, min(idx, len(pts) - 1))]
        dn = min(seg_yd(cur, a, b) for a, b in segs) if segs else yd_between(cur, (float(pts[0][0]),
                                                                                    float(pts[0][1])))
        if dn > OFFROUTE_YD:
            return False, "offroute: the character stands %.1f yd from the nearest passed segment (limit %.1f)" % (
                dn, OFFROUTE_YD)
        row, why = self.single_plan("probe", cur)
        if row is None:
            return False, "offroute: the floor probe failed (%s)" % why
        if row.get("floors") != "1":
            return False, "offroute: %s floors under the character (%s): a drop to another floor cannot be ruled out" % (
                row.get("floors"), row.get("from_z"))
        return self.walk_back(mr.group(1), idx, cur, label, say)

    def home_block(self, res):
        """(menu b10) (x, y, r) of the spot where the way back stalled, STALL_BLOCK_AHEAD yd ahead of its stop
        position toward the point it was walking to (route_talk's 'way back: <file>' and 'route back: ... idx=i
        pos=x,y'), or None when that is not in the log. Closed for the 3D way home in the planner only (01:00: the
        3D way back from 340's stall took the straight 2.7 yd through the same obstacle)."""
        text = self._read(res.get("log", ""))
        mb = list(RX_RT_BACK.finditer(text))
        mf = RX_RT_WAYBACK.search(text)
        if not mb or not mf:
            return None
        r = hs_result(mb[-1].group(1))
        head, pts = route_points(mf.group(1))
        if r["pos"] is None or r["idx"] is None or not pts or r["idx"] >= len(pts):
            return None
        nx, ny = float(pts[r["idx"]][0]), float(pts[r["idx"]][1])
        d = yd_between(r["pos"], (nx, ny))
        if d < 0.1:
            return None
        t = min(1.0, STALL_BLOCK_AHEAD / d)
        return (r["pos"][0] + (nx - r["pos"][0]) * t, r["pos"][1] + (ny - r["pos"][1]) * t, STALL_BLOCK_R)

    def write_round_stop(self):
        """(menu b10) Ctrl+C outside a watch: data/npcmenu/ROUND_STOP, so that nothing more is walked."""
        p = getattr(self, "round_stop_path", None)
        if p and not self._ensure_round_stop(p) and not self._ensure_round_stop(p):
            self._say(self.T("abort_flag_failed", err=self._abort_write_error))

    def _ensure_round_stop(self, path):
        """A round marker may be the owner's. Never rewrite or release it."""
        if os.path.isfile(path):
            return True
        try:
            with open(path, "x", encoding="utf-8", newline="\n") as f:
                f.write("navmenu --hand-round Ctrl+C %s\n" % self._now_text())
            return True
        except OSError as e:
            self._abort_write_error = str(e)
            return os.path.isfile(path)

    # ------------------------------------------------------------ (menu b6) action M: the 3D map
    def _mesh_refusal(self, n, need_runner=True):
        """Refusal text of action M, else ''. The same safety refusals as the
        other actions (map, blocked or unknown state, held back); an NPC the
        walking program does not list (or a map without targets.tsv) may go,
        since the route comes from the 3D map. Then the 3D map files and the
        runner hand_1126/meshgo.sh must be there."""
        nr = self.notrun_refusal(n)
        if nr:
            return nr                       # (menu b8) also for a caller that skips refusal() (the rounds)
        cls, row = self.d.reach(n)
        if n.map_id not in LAUNCHER_MAPS:
            return self.T("refuse_map", city=self.d.map_name(n.map_id))
        named = self.named_avoid(n) is not None     # (avoid_named) the interactive menu only (named_pick_ok)
        if named and not self.named_ready("mesh"):
            miss = self.d.mesh_missing()
            return self.T("refuse_mesh_missing", files=", ".join(miss)) if miss else \
                self.T("refuse_named_notready_mesh")
        if cls in ("blocked", "unknown") and not named:
            st = (row.get("state", "") if row else "").strip()
            k = "refuse_state_" + st.lower()
            if cls == "blocked" and self.T.has(k):
                return self.T(k)
            return self.T("refuse_blocked", state=st or self.T("state_empty"))
        hk = self.d.held(n)
        if hk:
            return self.T(hk) if self.T.has(hk) else self.T("refuse_held")
        if cls in ("notlisted", "nodata") and (n.event or n.src in ("ft_fit", "ft_unverified")):
            # (menu int6, M17) not open, and an event NPC or a position nobody checked: refused like entry 1
            if n.event:
                return self.T("refuse_mesh_event", event=self.event_text(n.event))
            return self.T("refuse_mesh_unverified")
        miss = self.d.mesh_missing()
        if miss:
            return self.T("refuse_mesh_missing", files=", ".join(miss))
        if need_runner and not os.path.isfile(os.path.join(self.paths.wowhelper, *MESHGO_SCRIPT.split("/"))):
            return self.T("refuse_mesh_noscript", file=MESHGO_SCRIPT)
        return ""

    def mesh_plan_cmd(self, n):
        """The planner command of action M (its route file in logs/nav2)."""
        py, planner, grid = self.d.mesh_files()
        out = os.path.join(self.paths.logs, "menu_meshplan_%s.txt" % n.npc_id)
        return [py, "-B", planner, "plan", "--npc", n.npc_id, "--out", out]

    def mesh_plan(self, n):
        """Run the planner for this NPC (no game input); the parsed MESHPLAN
        line (parse_meshplan) plus rc, tail (last output line) and
        route_file. Kept in mesh_plans for the detail page."""
        cmd = self.mesh_plan_cmd(n)
        try:
            os.makedirs(self.paths.logs, exist_ok=True)
        except OSError:
            pass
        rc, text, err = self.mesh_runner(cmd, os.path.dirname(cmd[2]))
        if err:
            plan = {"ok": False, "why": err, "npc": n.npc_id}
        else:
            plan = parse_meshplan(text, n.npc_id)
        plan["rc"] = rc
        tail = last_line(text)[:200]
        # the last output line, kept only when it is not the MESHPLAN line itself (a crash, a warning)
        plan["tail"] = "" if tail.startswith("MESHPLAN ") else tail
        plan["route_file"] = plan.get("route") or cmd[-1]
        self.mesh_plans[n.npc_id] = plan
        return plan

    def mesh_plan_text(self, plan):
        """One line for a plan: start, kind, length, climbs, doors (or why it failed)."""
        if not plan.get("ok"):
            return self.T("mesh_plan_failed_short", why=plan.get("why", "") or "-")
        kind = plan.get("start_kind", "")
        ktxt = self.T("mesh_kind_" + kind) if kind and self.T.has("mesh_kind_" + kind) else (kind or "-")
        txt = self.T("mesh_plan_line", start=plan.get("start_text", ""), kind=ktxt,
                     len=plan.get("len_yd", "") or "?", up=plan.get("up", "") or "0",
                     down=plan.get("down", "") or "0", floors=plan.get("floors", "") or "0",
                     doors=plan.get("doors", "") or "0",
                     npc=plan.get("npc_xy", "") or "-", stand=plan.get("stand", "") or "-")
        if plan.get("warn", "-") not in ("", "-"):
            txt += self.T("mesh_plan_warn", warn=plan["warn"])
        return txt

    def build_mesh_commands(self, n, plan, stamp):
        """(go command, go log, runner command, runner log) of action M: the
        go is navgo_wait.sh 'go' to the plan's start point (as action C), the
        runner bash hand_1126/meshgo.sh <id>."""
        sx, sy = plan["start"]
        go_log = "menu_meshgo_%s_%s.txt" % (n.npc_id, stamp)
        go_cmd = self._driver_launcher_cmd(go_log, ["go", "%.4f" % sx, "%.4f" % sy, "--shot"])
        mesh_log = "menu_mesh_%s_%s.txt" % (n.npc_id, stamp)
        mesh_cmd = [self.paths.bash, to_posix(os.path.join(self.paths.wowhelper, *MESHGO_SCRIPT.split("/"))),
                    n.npc_id]
        return go_cmd, go_log, mesh_cmd, mesh_log

    def build_mesh_here_commands(self, n, stamp):
        """(menu int6, M01) (None, None, runner command, runner log) of the interactive action M: bash
        hand_1126/meshgo.sh <id> --from-here (meshgo.sh plans from the hud position itself); no walking-program go in
        front, so it also starts where the walking program cannot (a dock, upstairs, a shop)."""
        mesh_log = "menu_mesh_%s_%s.txt" % (n.npc_id, stamp)
        mesh_cmd = [self.paths.bash, to_posix(os.path.join(self.paths.wowhelper, *MESHGO_SCRIPT.split("/"))),
                    n.npc_id, "--from-here"]
        return None, None, mesh_cmd, mesh_log

    def mesh_here_max(self):
        """(int6b) menu_config.json mesh_here_max_yd (default MESH_HERE_MAX_DEFAULT): the farthest straight distance a
        start of action M from where the character stands may have. Reason for the default 200 yd: action M from here
        has never run live from the menu; it is meant to bring the character out of a place the walking program
        cannot start from (a dock, upstairs, a shop) to an NPC nearby (200 yd = about 22 s of running at 9.1 yd/s,
        about one district of Stormwind); a farther NPC is better reached from the street by the walking program,
        on ground it knows."""
        try:
            v = float(self.d.config.get("mesh_here_max_yd", MESH_HERE_MAX_DEFAULT))
            return v if v > 0 else float(MESH_HERE_MAX_DEFAULT)
        except (TypeError, ValueError):
            return float(MESH_HERE_MAX_DEFAULT)

    def mesh_here_yd(self, n):
        """(int6b) The straight distance (yards) from the fresh strip read (self._life) to the NPC's point, or None
        (no read, another map, no point)."""
        lf = getattr(self, "_life", None) or {}
        if getattr(self, "_life_stale", False):
            return None             # a walk was launched since that read: the character has moved
        if lf.get("state") != "ok" or str(lf.get("map")) != str(n.map_id) or n.x is None or n.y is None:
            return None
        return yd_between((lf["x"], lf["y"]), (n.x, n.y))

    def confirm_mesh(self, n, confirmed=False):
        """Action M after the refusal check. (menu int6, M01) From where the character stands: meshgo.sh
        <id> --from-here (it plans from the hud position, no planner run by the menu, no walking-program go first); the
        confirmation says so; then the dry row or the live run (run_mesh)."""
        stamp = datetime.datetime.fromtimestamp(self.clock()).strftime("%m%d_%H%M%S")
        cmds = self.build_mesh_here_commands(n, stamp)
        # (int6b, review note) the planner is not asked here (it loads the 3D grid; not within 2 s, not read-only for the
        # menu to prove): the straight distance from the fresh strip read to the NPC's point is shown, and a start
        # farther than mesh_here_max_yd is refused before anything is launched
        yd = self.mesh_here_yd(n)
        lim = self.mesh_here_max()
        extra = []
        if self.live and yd is not None:
            if yd > lim:
                self.screen_head(n)
                self.line(self.T("why_what_label", text=self.T("mesh_far_what", yd=int(round(yd)), max=int(lim))))
                self.line(self.T("why_do_label", text=self.T("mesh_far_do")))
                self.line(self.T("map_nothing_started"))
                self.keys.drain()
                self.wait_key(self.back_prompt())
                return None
            extra = [self.T("mesh_here_yd", yd=int(round(yd)))]
        self.confirm_head(n, "mesh", confirmed, extra=extra)
        for wv in self.warnings(n, "mesh"):
            self.line(self.T("warn_prefix") + wv)
        if self.live:
            self.line(self.reminder_text())
        if not self._confirm_destination(n, confirmed):
            return None
        if not self.live:
            return self.run_dry(n, MESH_ROUTE_ACTION, cmds[2], cmds[3])
        return self.run_mesh(n, {"start_text": "here", "len_yd": "", "doors": "", "here": True}, cmds)

    def run_mesh(self, n, plan, cmds):
        """Live action M under the menu lock (as run_hand): the go to the
        plan's start point, the runner, one mesh_route row; BARWATCH_STOP is
        removed at the end (the runner's bw_guard creates it)."""
        lock = self._live_gate(n)
        if lock is None:
            return None
        self._record_departure(n, MESH_ROUTE_ACTION, cmds[3], cmds[1])
        res = None
        released = []

        def release():
            if not released:
                released.append(1)
                if self._bg_holds(lock):
                    return          # (menu ui6e fix) the go finishing in the background: _bg_collect releases
                if self._bw_keep_for_start(res):
                    return          # (menu int7b, 5a)
                self.release_barwatch(self._quiet_say(), keep=bool(res and res.get("keep")))
        try:
            # (menu ui6e) the go in front of meshgo.sh: the round's early path, as action C (run_hand)
            self._ui6e_live = early_on()
            self._early_mismatch = None
            self._ui6e_lock = lock
            try:
                res = self._mesh_core(n, plan, cmds, lock, early=self._ui6e_live)
            finally:
                self._ui6e_live = False
                self._ui6e_lock = None
                self._row_sink = None
            self._ui6e_mismatch_go()
            st = res["state"]
            if st in ("alive", "start_failed"):
                release()
                return res["go_row"]
            if st == "go_not_arrived" and not getattr(self, "_plain_on", False):
                self.line(self.T("mesh_go_not_arrived", verdict=res["go_row"].get("verdict", "")))
            release()               # (menu int7b, 5a) at once, also when a stop note is left
            self._action_ended(lock, res)       # (menu int7b, 5a)
            self.keys.drain()
            self._end_of_action(n, "mesh")      # (menu ui6d; int4: the action for the retry line)
            return res.get("row") or res["go_row"]
        finally:
            release()
            self._walk_now_done()               # (menu int6, M19)
            self._stop_file_done()              # (menu int6, M08)
            # (menu int7b, item 5a) only this menu's own lock (_action_ended has released it on the normal path; another
            # menu may hold the lock file by now)
            if not (res and res.get("keep")) and not self._bg_holds(lock) and self._lock_pid(lock) == os.getpid():
                self._unlock_file(lock)

    def _mesh_core(self, n, plan, cmds, lock, tag="", early=False):
        """(menu ui6e) _mesh_core_run; early (the interactive action M only): its go ends at its final arrived
        line, meshgo.sh starts then, and the go is collected (_reap_go) before the mesh_route row and on every way
        out. The --mesh-round calls this with early False: the old path."""
        try:
            return self._mesh_core_run(n, plan, cmds, lock, tag, early)
        finally:
            if early and getattr(self, "_pending_go", None) is not None:
                self._reap_go()

    def _mesh_core_run(self, n, plan, cmds, lock, tag="", early=False):
        """Under the menu lock: the go (navgo_wait.sh, recorded as action go);
        when it arrived, bash hand_1126/meshgo.sh <id> (output in logs/nav2);
        then one mesh_route row: verdict reached for result window / silent of
        the MESHGO_END line, else failed (also without that line: code = rc,
        why 'exit'). Never waits for a key. Returns a dict as _hand_core:
        state (alive | start_failed | go_not_arrived | round_stop |
        script_start_failed | done), keep, go_row, rc, code, why, pos, result,
        replans, endline, row, last."""
        go_cmd, go_log, mesh_cmd, mesh_log = cmds
        res = {"state": "", "keep": False, "go_row": None, "rc": None, "code": None, "why": "", "pos": "",
               "result": "", "replans": "", "endline": False, "row": None, "last": ""}
        if go_cmd is None:
            # (menu int6, M01) meshgo.sh --from-here: no go in front
            row, alive = {"verdict": "arrived", "skipped": True}, False
            early = False
            if getattr(self, "_plain_on", False):
                self.line(self.T("live_started_plain"))     # (menu int7, J) as every other start says it
        elif early:
            # (menu ui6e) NAVGO_KEEP_BWSTOP=1: BARWATCH_STOP stays until run_mesh's release()
            row, alive = self._live_walk(n, "go", go_cmd, go_log, lock, release=False,
                                         env_extra=FastOpts(["early"]).go_env(), early=True)
        else:
            row, alive = self._live_walk(n, "go", go_cmd, go_log, lock, release=False)
        res["go_row"] = row
        if alive:
            res.update(state="alive", keep=True)
            return res
        if row is None:
            res["state"] = "start_failed"
            return res
        if row.get("verdict") != "arrived":
            res["state"] = "go_not_arrived"
            res["pos"] = last_pos(self._read(os.path.join(self.paths.logs, go_log)))
            return res
        rs = getattr(self, "round_stop_path", None)
        if rs and os.path.exists(rs):
            res["state"] = "round_stop"
            res["pos"] = last_pos(self._read(os.path.join(self.paths.logs, go_log)))
            return res
        logpath = os.path.join(self.paths.logs, mesh_log)
        t_start = self._now_text()
        t0 = self.clock()
        try:
            # (menu b7) MESHGO_RECORD=0: the menu writes the one mesh_route row below (meshgo.sh's own
            # --hand-record would add a 'hand' row for the same walk)
            env = dict(MESHGO_MENU_ENV, **(self.stay_env(MESH_ROUTE_ACTION, n) if getattr(self, "_plain_on", False)
                                           else {}))      # (menu int6, M21) the interactive start only
            if getattr(self, "_named_start", None) is not None:
                env[NAMED_ENV] = n.npc_id       # (avoid_named) his keep-away area is open for this one start
            self._bw_prepare()
            self._walk_now(n, MESH_ROUTE_ACTION, mesh_log, bw=True)    # (menu int7, H)
            proc = self.launcher.start(mesh_cmd, logpath, self.paths.wowhelper, self._env(env))
        except OSError as e:
            self.line(self.T("live_start_failed", err=e))
            res["state"] = "script_start_failed"
            return res
        if not getattr(self, "_plain_on", False):
            self.line(self.T("mesh_started", log=logpath))
        rc, aborted = self.watch(proc, logpath, t0, script=self._script_info(n, [n.npc_id], kind="mesh") if getattr(
            self, "_plain_on", False) else None)
        res["keep"] = proc.poll() is None
        # (menu ui6e fix) a go still building its map goes to the background (no wait); its row first, as before
        deferred = None if (res["keep"] or not early) else self._bg_take_go()
        if deferred is not None:
            res["bg_go"] = True
        elif early and getattr(self, "_pending_go", None) is not None:
            # (menu ui6e) the early go: collected now, so that its row comes before the mesh_route row
            gr = self._reap_go()
            if gr is not None:
                res["go_row"] = gr
        text = self._read(logpath)
        end = parse_meshgo_end(text)
        if end is not None and end["npc"] not in ("", n.npc_id):
            end = None              # the end line of another NPC: not this run's verdict
        last = last_line(text)
        if end is not None:
            code, why, pos, word, replans = end["code"], end["why"], end["pos"], end["result"], end["replans"]
        else:
            code = rc
            why = "exit" if rc is not None else "noexit"
            pos, word, replans = last_pos(text), "noresult", ""
        verdict, reason = hand_verdict(word)
        pre = ("round=" + tag + " | ") if tag else ""
        blind = blind_seen(text)                # (callers_x25) the caller stops; a failed row carries the reason
        if blind and verdict != HAND_VERDICT_REACHED:
            pre += BLIND_WORD + " | "
        reason = "%s%s | code=%s %s | rc=%s | replans=%s | plan start=%s len=%s doors=%s%s" % (
            pre, reason, code, why, rc, replans or "-", plan.get("start_text", ""), plan.get("len_yd", ""),
            plan.get("doors", ""), "" if end is not None else " | last: " + last)
        r = {"t_start": t_start, "t_end": self._now_text(), "map_id": n.map_id, "npc_id": n.npc_id,
             "action": MESH_ROUTE_ACTION, "command": subprocess.list2cmdline(mesh_cmd),
             "log_name": mesh_log, "navgo_exit": "" if rc is None else rc,
             "driver_exit": "", "verdict": verdict, "hard_stop": "",
             "reason": reason[:200], "seconds": int(self.clock() - t0), "walked_yd": ""}
        if deferred is not None:
            deferred.append(r)      # (menu ui6e fix) written after the go's row by _bg_collect
        else:
            append_tsv(self.paths.runs_file(False), RUN_COLUMNS, r)
        res.update(state="done", rc=rc, code=code, why=why, pos=pos, result=word, replans=replans,
                   endline=end is not None, row=r, last=last, blind=blind)
        self.line("")
        if getattr(self, "_plain_on", False):
            # (menu int6, M09) one plain verdict, the place, the program's words below
            back_ok = bool(re.search(r"MESHGO back at", text))
            stay = bool(self.stay_env(MESH_ROUTE_ACTION, n)) and not back_ok
            self._keep_now = bool(env.get(KEEP_ENV))
            if self._keep_now and verdict == HAND_VERDICT_REACHED and word == "window" and not back_ok:
                self.window_left_write(n, "mesh")       # (stay_window, B5) closed by the next start
            wk_ = self._mesh_walked(text) if (self._keep_now and verdict == HAND_VERDICT_REACHED) else None
            self._named_out = False     # (stay_window fix1, F5) only when the walked route is really recorded below
            if stay and end is not None and code in (0, 1) and wk_:
                self._named_out = getattr(self, "_named_start", None) is not None
                # (stay_window, B5 / B7) the keep word: the character stays at the stand; the next start walks out
                # along the walked route reversed (meshgo.sh's own way back), also out of a keep-away area entered
                # by name (no named confirmation, no plan of the walking program from there)
                back_kind = "one_way" if env.get("MESHGO_BACK") == "0" else "reverse"
                self.stay_write(n, "mesh", [n.npc_id], _xy(pos or ""), stand=wk_[2], back=wk_[0], back_kind=back_kind,
                                route=wk_[0], start=wk_[1], named=getattr(self, "_named_start", None) is not None)
            elif stay and end is not None and code in (0, 1):
                # (int6b, should-fix 1) the character stays at the 3D route's stand: no way back the menu can walk
                self.stay_write(n, "mesh", [n.npc_id], _xy(pos or ""),
                                named=getattr(self, "_named_start", None) is not None)
            self.script_result(n, [n.npc_id], {n.npc_id: (verdict, word, last)}, code, why, pos, text,
                               [self.T("raw_script_end", rc="" if rc is None else rc, log=logpath)], back_ok,
                               None, stay=stay)
        else:
            self.line(self.T("mesh_result_line", id=n.npc_id, verdict=verdict, word=word))
            if end is not None:
                self.line(self.T("mesh_end_line", code=code, why=why, pos=pos or "-", replans=replans or "-"))
            else:
                self.line(self.T("mesh_noend", rc="" if rc is None else rc, last=last or "-"))
            if blind:
                self.line(blind_gap_text(self.paths))
        if deferred is not None:
            self._bg_take_done(deferred)    # (menu ui6e fix) the row follows the go's row
        self.d.reload_targets()
        return res

    # ------------------------------------------------------------ (menu b7) action S: meet a walking NPC
    def walkers(self):
        """(area ids, patrol ids) as sets of id strings. Patrol: npc ids with
        way points in data/cmangos_classicdb/patrol_points.tsv; area (and the
        planner's own patrol list): asked from "seekplan.py walkers" (no grid,
        no game input), once per menu session and only while the files of
        action S are there; a planner without that command, a timeout or a
        crash gives no area walkers (the menu keeps no copy of the list)."""
        if self._walkers is None:
            area, pat = set(), set(self.d.patrol_ids())
            if not self.d.seek_missing():
                py, planner, grid = self.d.seek_files()
                rc, text, err = self.seek_runner([py, "-B", planner, "walkers"], os.path.dirname(planner),
                                                 timeout=SEEK_WALKERS_TIMEOUT)
                got = None if err else parse_seekwalkers(text)
                if got is not None:
                    area = got[0]
                    pat |= got[1]
            self._walkers = (area, pat)
        return self._walkers

    def is_walker(self, n):
        """(menu b7) True for an NPC of the launcher map that walks (way points or an area walker)."""
        if n.map_id not in LAUNCHER_MAPS:
            return False
        area, pat = self.walkers()
        return n.npc_id in area or n.npc_id in pat

    def _seek_refusal(self, n, need_runner=True):
        """Refusal text of action S, else ''. The safety refusals of action M
        (map, blocked or unknown state, held back; an NPC the walking program
        does not list may go), then the files of action S, an NPC that does
        not walk, the runner hand_1126/seek.sh (live only, need_runner)."""
        nr = self.notrun_refusal(n)
        if nr:
            return nr                       # (menu b8) also for a caller that skips refusal() (the rounds)
        cls, row = self.d.reach(n)
        if n.map_id not in LAUNCHER_MAPS:
            return self.T("refuse_map", city=self.d.map_name(n.map_id))
        if cls in ("blocked", "unknown"):
            st = (row.get("state", "") if row else "").strip()
            k = "refuse_state_" + st.lower()
            if cls == "blocked" and self.T.has(k):
                return self.T(k)
            return self.T("refuse_blocked", state=st or self.T("state_empty"))
        hk = self.d.held(n)
        if hk:
            return self.T(hk) if self.T.has(hk) else self.T("refuse_held")
        miss = self.d.seek_missing()
        if miss:
            return self.T("refuse_seek_missing", files=", ".join(miss))
        if not self.is_walker(n):
            return self.T("refuse_seek_notwalker")
        if need_runner and not os.path.isfile(os.path.join(self.paths.wowhelper, *SEEK_SCRIPT.split("/"))):
            return self.T("refuse_seek_noscript", file=SEEK_SCRIPT)
        return ""

    def seek_plan_dir(self, n, stamp):
        """The folder of one seek plan (logs/nav2/menu_seekplan_<id>_<stamp>; seekplan.py creates it)."""
        return os.path.join(self.paths.logs, "menu_seekplan_%s_%s" % (n.npc_id, stamp))

    def seek_plan_cmd(self, n, outdir):
        """The planner command of action S: seekplan.py loop without --from-map (a known start point)."""
        py, planner, grid = self.d.seek_files()
        return [py, "-B", planner, "loop", "--npc", n.npc_id, "--outdir", outdir]

    def seek_plan(self, n, stamp):
        """Run seekplan.py loop for this NPC (no game input); the parsed
        SEEKPLAN line plus rc, tail and dir (the plan folder, forward
        slashes). Kept in seek_plans for the detail page."""
        outdir = self.seek_plan_dir(n, stamp)
        cmd = self.seek_plan_cmd(n, outdir)
        try:
            os.makedirs(self.paths.logs, exist_ok=True)
        except OSError:
            pass
        rc, text, err = self.seek_runner(cmd, os.path.dirname(cmd[2]), timeout=SEEK_PLAN_TIMEOUT)
        if err:
            plan = {"ok": False, "why": err, "npc": n.npc_id}
        else:
            plan = parse_seekplan(text, n.npc_id)
            if plan.get("ok"):
                bad = _seek_reply_error(text, n.npc_id, rc, outdir)
                if bad:
                    plan.update(ok=False, why=bad)
        plan["rc"] = rc
        tail = last_line(text)[:200]
        plan["tail"] = "" if tail.startswith("SEEKPLAN ") else tail
        plan["dir"] = os.path.abspath(outdir).replace("\\", "/")
        self.seek_plans[n.npc_id] = plan
        return plan

    def seek_failure_reason(self, plan):
        why = plan.get("why", "") or "-"
        key = {
            "planner_reply": "seek_failure_planner_reply",
            "planner_directory": "seek_failure_planner_directory",
            "planner_gate": "seek_failure_planner_gate",
            "planner_exit": "seek_failure_planner_exit",
        }.get(why)
        return self.T(key) if key and self.T.has(key) else why

    def seek_plan_text(self, plan):
        """One line for a seek plan: mode, start, approach, loop length, chunks, worst meeting time, limit."""
        if not plan.get("ok"):
            return self.T("seek_plan_failed_short", why=self.seek_failure_reason(plan))
        mode = plan.get("mode", "")
        mtxt = self.T("seek_mode_" + mode) if mode and self.T.has("seek_mode_" + mode) else (mode or "-")
        kind = plan.get("start_kind", "")
        ktxt = self.T("mesh_kind_" + kind) if kind and self.T.has("mesh_kind_" + kind) else (kind or "-")
        return self.T("seek_plan_line", mode=mtxt, start=plan.get("start_text", ""), kind=ktxt,
                      approach=plan.get("approach_yd", "") or "0", loop=plan.get("loop_yd", "") or "?",
                      chunks=plan.get("chunks", "") or "?", worst=plan.get("worst_meet_s", "") or "-",
                      limit=plan.get("limit_s", "") or "?")

    def build_seek_commands(self, n, plan, stamp):
        """(go command or None, go log or None, runner command, runner log,
        runner env) of action S: the go (navgo_wait.sh go, as action M) only
        when the plan's start is a known point; the runner bash
        hand_1126/seek.sh <id> with SEEK_PLAN_DIR = the plan folder and
        SEEK_RECORD=0 (the menu writes its one seek row)."""
        go_cmd = go_log = None
        if plan.get("start_kind") == "known_point":
            sx, sy = plan["start"]
            go_log = "menu_seekgo_%s_%s.txt" % (n.npc_id, stamp)
            go_cmd = self._driver_launcher_cmd(go_log, ["go", "%.4f" % sx, "%.4f" % sy, "--shot"])
        seek_log = "menu_seek_%s_%s.txt" % (n.npc_id, stamp)
        seek_cmd = [self.paths.bash, to_posix(os.path.join(self.paths.wowhelper, *SEEK_SCRIPT.split("/"))),
                    n.npc_id]
        env = {"SEEK_PLAN_DIR": plan["dir"], "SEEK_RECORD": "0"}
        return go_cmd, go_log, seek_cmd, seek_log, env

    @staticmethod
    def seek_cmd_text(cmd, env):
        """The runner command as shown and recorded, its settings in front."""
        return " ".join("%s=%s" % (k, env[k]) for k in sorted(env)) + " " + subprocess.list2cmdline(cmd)

    def confirm_seek(self, n, confirmed=False, from_go=False):
        """Action S after the refusal check: plan, show the plan, confirm,
        then the dry row or the live run (run_seek). A failed plan shows why
        and starts nothing. (menu int6, M25) The screen: who, the way, the plan in one plain line, the end, the
        warnings (no commands). (walker_first, 2026-12-23) from_go: entry 1 chose the search; without a plan the visit
        takes this start (_seek_noplan_fallback), with its own checks and confirmation."""
        stamp = datetime.datetime.fromtimestamp(self.clock()).strftime("%m%d_%H%M%S")
        self.line("")
        self.line(self.T("seek_planning_plain"))
        plan = self.seek_plan(n, stamp)
        if not plan.get("ok") and from_go and self._seek_noplan_fallback(n, plan):
            return self._confirm_once(n, "visit")
        if not plan.get("ok"):
            self.confirm_head(n, "seek", confirmed)
            self.line(self.T("seek_plan_failed", why=self.seek_failure_reason(plan)))
            if plan.get("tail"):
                self.line("  " + plan["tail"])
            self.keys.drain()
            self.wait_key()
            return None
        cmds = self.build_seek_commands(n, plan, stamp)
        self.confirm_head(n, "seek", confirmed, extra=[self.seek_plan_text(plan), self.T("seek_no_wait")])
        nr = self.d.note(n)
        if nr:
            self.line(self.T("warn_prefix") + self.T("detail_note", state=self.note_label(nr["state"]),
                                                     date=nr.get("date", "") or "-",
                                                     note=clean_note(nr.get("note", "")) or "-"))
        if round_tag(self.d.hand_route(n)) == "skip":
            self.line(self.T("warn_prefix") + self.T("seek_warn_round_skip_plain"))
        for wv in self.warnings(n, "seek"):
            self.line(self.T("warn_prefix") + wv)
        if self.live:
            self.line(self.reminder_text())
        if not self._confirm_destination(n, confirmed):
            return None
        if not self.live:
            return self._seek_dry(n, cmds)
        return self.run_seek(n, plan, cmds)

    def _seek_dry(self, n, cmds):
        """The dry row of action S (menu_runs_dry.tsv): the commands joined with &&; nothing started."""
        go_cmd, go_log, seek_cmd, seek_log, env = cmds
        parts = ([subprocess.list2cmdline(go_cmd)] if go_cmd is not None else []) + [self.seek_cmd_text(seek_cmd, env)]
        t = self._now_text()
        row = {"t_start": t, "t_end": t, "map_id": n.map_id, "npc_id": n.npc_id,
               "action": SEEK_ACTION, "command": " && ".join(parts),
               "log_name": go_log or seek_log, "verdict": "dryrun"}
        append_tsv(self.paths.runs_file(True), RUN_COLUMNS, row)
        self.line(self.T("dry_done"))
        for p in parts:
            self.line("  " + p)
        self.line(self.T("dry_logged", file=self.paths.runs_file(True)))
        self.wait_key()
        return row

    def run_seek(self, n, plan, cmds):
        """Live action S under the menu lock (as run_mesh): the go to the
        plan's start point (when it is a known point), seek.sh, one seek row;
        BARWATCH_STOP is removed at the end (seek.sh's bw_guard creates it)."""
        lock = self._live_gate(n)
        if lock is None:
            return None
        self._record_departure(n, SEEK_ACTION, cmds[3], cmds[1])
        res = None
        released = []

        def release():
            if not released:
                released.append(1)
                if self._bw_keep_for_start(res):
                    return          # (menu int7b, 5a)
                self.release_barwatch(self._quiet_say(), keep=bool(res and res.get("keep")))
        try:
            res = self._seek_core(n, plan, cmds, lock)
            st = res["state"]
            if st in ("alive", "start_failed"):
                release()
                return res["go_row"]
            if st == "go_not_arrived" and not getattr(self, "_plain_on", False):
                self.line(self.T("seek_go_not_arrived", verdict=res["go_row"].get("verdict", "")))
            release()               # (menu int7b, 5a) at once, also when a stop note is left
            self._action_ended(lock, res)       # (menu int7b, 5a)
            self.keys.drain()
            self._end_of_action(n, "seek")      # (menu ui6d; int4: the action for the retry line)
            return res.get("row") or res["go_row"]
        finally:
            release()
            self._walk_now_done()               # (menu int6, M19)
            self._stop_file_done()              # (menu int6, M08)
            # (menu int7b, item 5a) only this menu's own lock
            if not (res and res.get("keep")) and self._lock_pid(lock) == os.getpid():
                self._unlock_file(lock)

    def _seek_core(self, n, plan, cmds, lock, tag=""):
        """Under the menu lock: the go (navgo_wait.sh, recorded as action go)
        when the plan names a known start point; when it arrived (or without
        a go), seek.sh with SEEK_PLAN_DIR / SEEK_RECORD=0 (output in
        logs/nav2); then one 'seek' row: verdict reached only for a SEEK_END
        line of this NPC with code 0 and result window / silent (seek.sh says
        silent only for the hard target), else failed (no SEEK_END line:
        code = rc, why 'exit'). Never waits for a key. Returns a dict as
        _mesh_core: state (alive | start_failed | go_not_arrived | round_stop
        | script_start_failed | done), keep, go_row, rc, code, why, pos,
        result, chunks, secs, endline, row, last."""
        go_cmd, go_log, seek_cmd, seek_log, env = cmds
        res = {"state": "", "keep": False, "go_row": None, "rc": None, "code": None, "why": "", "pos": "",
               "result": "", "chunks": "", "secs": "", "endline": False, "row": None, "last": ""}
        if go_cmd is not None:
            self._leg = "seek"          # (menu int6, M09) the go to the start: a progress line
            # (menu int8, F29) as the go of C / M: navgo.sh keeps BARWATCH_STOP (NAVGO_KEEP_BWSTOP=1), so that barwatch
            # cannot take the executor's lock between the go and seek.sh; run_seek's release() removes it after the row
            keep = {NAVGO_KEEP_TOKEN: "1"} if getattr(self, "_plain_on", False) else None
            try:
                row, alive = self._live_walk(n, "go", go_cmd, go_log, lock, release=False, env_extra=keep)
            finally:
                self._leg = None
            res["go_row"] = row
            if alive:
                res.update(state="alive", keep=True)
                return res
            if row is None:
                res["state"] = "start_failed"
                return res
            if row.get("verdict") != "arrived":
                res["state"] = "go_not_arrived"
                res["pos"] = last_pos(self._read(os.path.join(self.paths.logs, go_log)))
                return res
        rs = getattr(self, "round_stop_path", None)
        if rs and os.path.exists(rs):
            res["state"] = "round_stop"
            if go_log:
                res["pos"] = last_pos(self._read(os.path.join(self.paths.logs, go_log)))
            return res
        logpath = os.path.join(self.paths.logs, seek_log)
        t_start = self._now_text()
        t0 = self.clock()
        try:
            if getattr(self, "_plain_on", False):
                env = dict(env, **self.stay_env(SEEK_ACTION, n))     # (menu int6, M21) the interactive start only
            self._bw_prepare()
            self._walk_now(n, SEEK_ACTION, seek_log, bw=True)      # (menu int7, H)
            proc = self.launcher.start(seek_cmd, logpath, self.paths.wowhelper, self._env(env))
        except OSError as e:
            self.line(self.T("live_start_failed", err=e))
            res["state"] = "script_start_failed"
            return res
        if not getattr(self, "_plain_on", False):
            self.line(self.T("seek_started", log=logpath))
        rc, aborted = self.watch(proc, logpath, t0, script=self._script_info(n, [n.npc_id]) if getattr(
            self, "_plain_on", False) else None)
        res["keep"] = proc.poll() is None
        text = self._read(logpath)
        end = parse_seek_end(text)
        if end is not None and end["npc"] not in ("", n.npc_id):
            end = None              # the end line of another NPC: not this run's verdict
        last = last_line(text)
        back = ""
        if end is not None:
            code, why, pos, word = end["code"], end["why"], end["pos"], end["result"]
            chunks, secs, back = end["chunks"], end["secs"], end.get("back", "")
        else:
            code = rc
            why = "exit" if rc is not None else "noexit"
            pos, word, chunks, secs = last_pos(text), "noresult", "", ""
        verdict, reason = hand_verdict(word)
        if verdict == HAND_VERDICT_REACHED and (end is None or code not in (0, SEEK_NOTBACK)):
            # a result word without seek.sh's own "reached" (code 0) is not a record; (chase round 2) code 5 =
            # reached, then the way back did not arrive: the NPC was reached (as chase's code 5)
            verdict, reason = HAND_VERDICT_FAILED, "unconfirmed_" + word
        pre = ("round=" + tag + " | ") if tag else ""
        blind = blind_seen(text)                # (callers_x25) the caller stops; a failed row carries the reason
        if blind and verdict != HAND_VERDICT_REACHED:
            pre += BLIND_WORD + " | "
        reason = "%s%s | code=%s %s%s | rc=%s | chunks=%s secs=%s | plan mode=%s loop=%s chunks=%s worst=%s limit=%s%s" % (
            pre, reason, code, why, (" back=" + back) if back else "", rc, chunks or "-", secs or "-",
            plan.get("mode", ""), plan.get("loop_yd", ""),
            plan.get("chunks", ""), plan.get("worst_meet_s", ""), plan.get("limit_s", ""),
            "" if end is not None else " | last: " + last)
        r = {"t_start": t_start, "t_end": self._now_text(), "map_id": n.map_id, "npc_id": n.npc_id,
             "action": SEEK_ACTION, "command": self.seek_cmd_text(seek_cmd, env),
             "log_name": seek_log, "navgo_exit": "" if rc is None else rc,
             "driver_exit": "", "verdict": verdict, "hard_stop": "",
             "reason": reason[:200], "seconds": int(self.clock() - t0), "walked_yd": ""}
        append_tsv(self.paths.runs_file(False), RUN_COLUMNS, r)
        res.update(state="done", rc=rc, code=code, why=why, pos=pos, result=word, chunks=chunks, secs=secs,
                   endline=end is not None, row=r, last=last, back=back, blind=blind)
        self.line("")
        if getattr(self, "_plain_on", False):
            # (menu int6, M09) one plain verdict, the place, the program's words below
            self._keep_now = bool((env or {}).get(KEEP_ENV))
            # (stay_window) a window opened by a look step was closed by the look itself (seek.sh SEEK_KEEP_LOOKCLOSED)
            self._keep_lookclosed = self._keep_now and "SEEK_KEEP_LOOKCLOSED" in text
            if self._keep_now and verdict == HAND_VERDICT_REACHED and word == "window" and back != "ok" and \
                    not self._keep_lookclosed:
                self.window_left_write(n, "seek")       # (stay_window, B5) closed by the next start
            self.script_result(n, [n.npc_id], {n.npc_id: (verdict, word, last)}, code, why, pos, text,
                               [self.T("raw_script_end", rc="" if rc is None else rc, log=logpath)],
                               back == "ok", None, stay=verdict == HAND_VERDICT_REACHED)
        else:
            self.line(self.T("seek_result_line", id=n.npc_id, verdict=verdict, word=word))
            if end is not None:
                self.line(self.T("seek_end_line", code=code, why=why, pos=pos or "-", chunks=chunks or "-",
                                 secs=secs or "-"))
            else:
                self.line(self.T("seek_noend", rc="" if rc is None else rc, last=last or "-"))
            if blind:
                self.line(blind_gap_text(self.paths))
        self.d.reload_targets()
        return res

    # ------------------------------------------------------------ (menu ui6d) plain words, the stop note
    def stop_note_path(self, m):
        """The walking program's stop note of map m (navgo.sh refuses every start while it exists)."""
        return os.path.join(self.paths.nav, str(m), "HUMAN_NEEDED.txt")

    def plain_head(self, key, raw="", **kw):
        """The two plain lines of a known reason (what happened, what to do), else []. (menu int2) raw: the program's
        own words; for mmzoom the level to set is taken from them (mmzoom_target) and named in the do line.
        (menu int6) kw: words of the texts ({name}, {d}, {reason}, ...)."""
        if not key or not self.T.has("why_%s_what" % key):
            return []
        if key == BLIND_WORD and self.paths is not None and not blind_flag(self.paths) and \
                self.T.has("why_blindgap_gone_what"):
            key = "blindgap_gone"       # (menu int7, A) the flag was looked at now: it is gone
        lv = mmzoom_target(raw) if key == "mmzoom" else ()
        if len(lv) == 2:
            level = self.T("mmzoom_level_two", out=lv[0], inn=lv[1])
        elif len(lv) == 1:
            level = self.T("mmzoom_level_one", level=lv[0])
        else:
            level = self.T("mmzoom_level_unknown")
        kw.setdefault("name", self.T("npc_this"))
        kw.setdefault("d", "?")
        kw.setdefault("reason", "")
        return [self.T("why_what_label", text=self.T("why_%s_what" % key, **kw)),
                self.T("why_do_label", text=self.T("why_%s_do" % key, file=blind_flag_paths(self.paths)[0],
                                                   level=level, **kw))]

    def raw_lines(self, raw, label_key):
        """A label line, then the program's words in full, wrapped to the console width (indented), then a blank line
        (ui6d fix: the indented line that follows is not read as part of the program's words)."""
        if not (raw or "").strip():
            return []
        width = max(30, (self.cols or 100) - 4)
        return [self.T(label_key)] + ["  " + s for s in wrap_cells(raw.strip(), width, self.amb)] + [""]

    def raw_short_lines(self, first, rest=(), label_key="why_raw_label"):
        """(menu int7, C) Under 'the program's own words' at most RAW_SHORT_MAX screen lines: the first sentence of the
        stop text (its '| result line: ...' tail cut, at most RAW_FIRST_MAX lines, a cut line ends with an ellipsis), then
        the short lines of rest (the walked yards, the position, the exit code, the log file), each on one line. The full
        words are kept in self._raw_full for the key o of the last screen line (_wait_back) when anything was cut."""
        self._raw_full = None       # (menu int7b, item 1: review note) never the words of an earlier screen
        width = max(30, (self.cols or 100) - 4)
        full = "\n".join(x for x in [(first or "").strip()] + [r for r in rest if r] if x)
        sent = raw_first_sentence(first)
        cut = sent != (first or "").strip()
        body = wrap_cells(sent, width, self.amb) if sent else []
        if len(body) > RAW_FIRST_MAX:
            body = body[:RAW_FIRST_MAX]
            body[-1] = body[-1][:max(0, len(body[-1]) - 1)] + self.T("raw_more_mark")
            cut = True
        tail = []
        for r in rest:
            if r:
                w = wrap_cells(r, width, self.amb)
                if len(w) > 1:
                    cut = True
                tail.append(w[0] if len(w) == 1 else w[0][:max(0, len(w[0]) - 1)] + self.T("raw_more_mark"))
        lines = (body + tail)[:RAW_SHORT_MAX]
        if len(body + tail) > RAW_SHORT_MAX:
            cut = True
        if not lines:
            return []
        self._raw_full = full if cut else None
        return [self.T(label_key)] + ["  " + x for x in lines] + [""]

    def place_short(self, n, pos, failed=False):
        """(menu int7, G) Where a position is, in words: 'next to <NPC>' for the nearest NPC of the menu within PLACE_NPC_YD of
        it (its own position in npcs.tsv), else the district's name; None when the position is unknown or in no
        district the menu knows. (menu int8, F13) failed: the walk did not reach n; within PLACE_NPC_YD of n the words say
        how many yards from him (and the district), never 'next to' him."""
        xy = _xy(pos or "")
        if xy is None:
            return None
        if failed and n.x is not None and n.y is not None:
            dn = yd_between(xy, (n.x, n.y))
            if dn <= PLACE_NPC_YD:
                # (menu int8, F13) the walk did not reach him: never 'next to' him; the yards to him and the district
                try:
                    dk = self.d.district_at(n.map_id, xy[0], xy[1])
                except Exception:       # noqa - no district known
                    dk = ""
                yd = "%.0f" % max(1.0, dn)
                if dk:
                    return self.T("place_short_yd", name=n.name, d=yd, district=self.d.district_label(n.map_id, dk))
                return self.T("place_short_yd_nodist", name=n.name, d=yd)
        best = None
        try:
            for x in self.d.city_npcs(n.map_id):
                if x.x is None or x.y is None:
                    continue
                d = yd_between(xy, (x.x, x.y))
                if d <= PLACE_NPC_YD and (best is None or d < best[0]):
                    best = (d, x.name)
        except Exception:       # noqa - no NPC list: the district
            best = None
        if best is not None:
            return self.T("place_short_npc", name=best[1])
        try:
            dk = self.d.district_at(n.map_id, xy[0], xy[1])
        except Exception:       # noqa - no district known
            dk = ""
        return self.d.district_label(n.map_id, dk) if dk else None

    def owner_stopped_line(self, n, pos):
        """(menu int7b, item 1: review note) 'You stopped this walk; the character is at <place>.', or without the place
        when it cannot be said in words (res_owner_stopped_unknown)."""
        w = self.place_short(n, pos)
        return self.T("res_owner_stopped", pos=w) if w else self.T("res_owner_stopped_unknown")

    def place_words_line(self, n, pos, failed=False):
        """(menu int7, G) One line: where the character is now, in words (place_short); 'not known' when it cannot be
        said in words (the coordinates are in the program's own words below). (menu int8, F13) failed: as place_short."""
        w = self.place_short(n, pos, failed)
        return self.T("place_now", where=w) if w else self.T("place_unknown")

    def _wait_back(self):
        """(menu int7, C) The last line of the result screen: Enter goes back to the NPC's page; when the program's own
        words were cut (self._raw_full), o prints them in full first (then the line again)."""
        full = getattr(self, "_raw_full", None)
        self._raw_full = None
        if not full:
            return self.wait_key(self.back_prompt())
        while True:
            # (travel) a route's result goes back to the route's page
            k = self.wait_key("prompt_back_travel_o" if getattr(self, "_travel_now", None) is not None
                              else "prompt_back_npc_o")
            if k not in ("o", "O"):
                return k
            for ln in self.raw_lines(full, "why_raw_label_full"):
                self.line(ln)

    def _plain_walk_lines(self, res, vl, text, so):
        """The verdict lines of a walk that did not arrive: the plain pair first, and the reason in full and wrapped
        where the old one-line (cut) reason stood. (menu int6, M10) An unknown reason gets the 'unknown' pair (never
        only the program's words)."""
        raw = full_reason(res, text, so)
        key = plain_reason(res["verdict"], res["hard_stop"], raw) or "unknown"
        self._plain_last = key
        old = self.T("verdict_reason", reason=res["reason"]) if res["reason"] else None
        out = self.plain_head(key, raw)
        for ln in vl:
            if old is not None and ln == old:
                out += self.raw_lines(raw, "why_raw_label")
            else:
                out.append(ln)
        return out

    def _plain_script(self, why, words, text):
        """The plain pair and the script's own end words, for a script run that did not reach (the rounds never call
        this). (menu int6, M10) An unknown reason gets the 'unknown' pair."""
        raw = script_raw(text)
        key = plain_reason("script", why, raw, words) or "unknown"
        self._plain_last = key
        for ln in self.plain_head(key, raw) + self.raw_lines(raw, "why_raw_label"):
            self.line(ln)

    # ------------------------------------------------------------ (menu int6, M09) the result screen in plain words
    def action_secs(self, t0=None):
        """Seconds from the owner's confirming key (self._t_confirm) to now, on the menu's own clock; t0 when no key
        time is known."""
        tc = getattr(self, "_t_confirm", None)
        base = tc if tc is not None else t0
        if base is None:
            return "?"
        return str(max(0, int(self.clock() - base)))

    def npc_name(self, nid):
        x = self._npc_by_id(nid)
        return x.name if x is not None else self.T("npc_id_name", id=nid)

    def stand_far_d(self, nid, text):
        """(M10) The distance of route_talk / meshgo's 'stand_far npc=<id> d=<D>' line for this NPC, or None; the END
        line's stand_far=<ids> without a distance gives '?'."""
        found = re.findall(r"stand_far npc=%s d=([\d.]+)" % re.escape(str(nid)), text or "")
        if found:
            return found[-1]
        m_ = re.search(r"\bstand_far=([0-9,]+)", text or "")
        if m_ and str(nid) in m_.group(1).split(","):
            return "?"
        return None

    def npc_fail_key(self, nid, word, line, text, why):
        """(M10) The plain key of one NPC a script did not reach: the picture frame in the way (notpicked
        why=ui_frame), a modifier key held (standtalk_notsent), nothing to say for this character (nointeract /
        quest-only: nowindow / notarget / notseen / silent / noanswer), the stand too far (the stand_far line or
        field, interact2 toofar), else the word / why tables; 'unknown' when nothing fits."""
        w = (word or "").strip()
        x = self._npc_by_id(nid)
        if _plain_word_key(w) == "blindgap" or BLIND_WORD in (why or ""):
            return "blindgap"
        if w == "notpicked" and "why=ui_frame" in (line or ""):
            return "uiframe"
        if w.startswith("standtalk_"):
            return _plain_word_key(w)
        mesh_end = "MESHGO_END" in (text or "") or "SEEK_END" in (text or "")
        if self.stand_far_d(nid, text) is not None or (w == "toofar" and not (mesh_end and why in ("toofar", "offroute"))):
            return "stand_far"
        if wrong_npc_val(line):
            return "wrongwindow"
        if x is not None and self.nothing_to_say(x) and w in ("nowindow", "notarget", "notseen", "silent",
                                                               "noanswer", "notalk", "lostsight", "talk_lostsight"):
            return "nothingtosay"
        k = plain_reason("script", why, script_raw(text), [w] if w else [])
        return k or "unknown"

    def fail_pair(self, nid, key, text):
        """(M10) The plain pair of one NPC's failure, with his name, the stand distance, the 'nothing to say' reason."""
        x = self._npc_by_id(nid)
        d = self.stand_far_d(nid, text)
        return self.plain_head(key, script_raw(text), name=self.npc_name(nid), d=d or "?",
                               reason=(self.nothing_to_say(x) if x is not None else "") or self.T("nts_questonly"))

    def place_line(self, n, reached, stay, back_ok, pos, start_xy=None, name=None):
        """(M09) One line: where the character is now (name: the NPC it stays at, default n's). (menu int7c, item 6) One
        rule in every action: next to the NPC it talked to and stays at; else the end position in words
        (place_short: the nearest NPC of the menu within PLACE_NPC_YD, else the district); without an end position the
        route's start point the script came back to, in the same words. Also sets the position the district page
        shows (_here_after)."""
        if reached and stay:
            xy = _xy(pos or "")
            if xy is None and n.x is not None and n.y is not None:
                xy = (n.x, n.y)
            self._here_after(n.map_id, xy)
            return self.T("place_at_npc", name=name or n.name)
        if pos and pos not in ("-", "unknown") and _xy(pos) is not None:
            self._here_after(n.map_id, _xy(pos))
            # (menu int7, G) words; the numbers are in the raw part; (menu int8, F13) not reached: never 'next to' him
            return self.place_words_line(n, pos, failed=not reached)
        if back_ok and start_xy is not None:
            self._here_after(n.map_id, start_xy)
            return self.place_words_line(n, "%s,%s" % (start_xy[0], start_xy[1]), failed=not reached)
        self._here_after(n.map_id, None)
        return ""

    def script_result(self, n, ids, verdicts, code, why, pos, text, raw_extra, back_ok, start_xy=None, stay=False):
        """(M09) The result block of a script action in the interactive menu: one verdict per NPC, the plain pair of each
        failure, one place line, then the program's words (end lines, exit code, output file) under the label 'the program's own words'.
        verdicts {npc id: (verdict, word, line)}."""
        secs = self.action_secs()
        first_key = None
        any_reached = False
        last_name = None
        for nid in ids:
            v = verdicts.get(nid)
            name = self.npc_name(nid)
            if v is not None and v[0] == HAND_VERDICT_REACHED:
                any_reached = True
                last_name = name
                x = self._npc_by_id(nid)
                if v[1] == "window":
                    self.line(self.T("res_window", name=name, secs=secs))
                else:
                    nts = self.nothing_to_say(x) if x is not None else ""
                    self.line(self.T("res_selected", name=name, why=nts or self.T("nts_silent")))
                if getattr(self, "_keep_now", False) and stay and str(nid) == str(n.npc_id):
                    # (stay_window, B1) nothing was sent after his window / the selection
                    self.line(self.T("res_keep_lookclosed" if getattr(self, "_keep_lookclosed", False) else
                                     "res_keep_window" if v[1] == "window" else "res_keep_selected", name=name))
                continue
            self.line(self.T("res_nowindow", name=name))
            key = self.npc_fail_key(nid, v[1] if v else "", v[2] if v else "", text, why)
            if first_key is None:
                first_key = key
            for ln in self.fail_pair(nid, key, text):
                self.line(ln)
        if first_key is None and code not in (0, None) and (why or "") not in ("done", "missed", "exit", "noexit"):
            # every NPC was reached, but the script ended on a word of its own (the way back, ...): its pair
            key = plain_reason("script", why, script_raw(text), [])
            if key and not (stay and key == "notback"):
                first_key = key
                for ln in self.plain_head(key, script_raw(text)):
                    self.line(ln)
        self._plain_last = first_key
        if getattr(self, "_owner_stopped", False):
            self.line(self.owner_stopped_line(n, pos))     # (menu int7b, item 1)
        pl = self.place_line(n, any_reached, stay, back_ok, pos, start_xy, name=last_name)
        if pl:
            self.line(pl)
        raw = script_raw(text)
        # (menu int7, C / G) at most four short lines; the position in numbers only here
        rest = [x for x in raw.splitlines()[1:]] + ([self.T("raw_pos", pos=pos)] if _xy(pos or "") else []) + \
            list(raw_extra)
        for ln in self.raw_short_lines(raw.splitlines()[0] if raw else "", rest):
            self.line(ln)

    def walk_result(self, n, res, action, text, so, secs, leg=None, logpath=None):
        """(M09) The result lines of a walking-program walk (A visit, B go) in the interactive menu, or of the go to a
        route's start (leg: hand / seek): the verdict with the menu's own seconds, the plain pair of a failure, one place
        line, the program's numbers under the label 'the program's own words'. Returns the lines."""
        v = res["verdict"]
        out = []
        raw_nums = []
        if res["driver_exit"] != "":
            raw_nums.append(self.T("verdict_exit", rc=res["driver_exit"]))
        if res["walked_yd"]:
            raw_nums.append(self.T("verdict_yd", yd=res["walked_yd"]))
        ok = v in PLAIN_REACHED_VERDICTS
        if leg:
            if v == "arrived":
                self._here_after(n.map_id, _xy(last_pos(text)))     # (menu int7c, item 4) the script follows
                return [self.T("leg_arrived_" + leg, secs=secs)]
            out.append(self.T("leg_failed"))
        elif action == "go":
            out.append(self.T("res_go_arrived", name=n.name, secs=secs) if v == "arrived" else
                       self.T("res_go_failed", name=n.name))
        elif v == "visited":
            out.append(self.T("res_window", name=n.name, secs=secs))
        elif v in ("silent", "no_dialogue"):
            # (menu int7c fix1) no_dialogue does not prove a selection: its own line without 'selected'
            nts = self.nothing_to_say(n)
            out.append(self.T("res_no_dialogue" if v == "no_dialogue" else "res_selected",
                              name=n.name, why=nts or self.T("nts_silent")))
        elif v == "editbox":
            out.append(self.T("verdict_head", text=self.T("verdict_editbox")))
        else:
            out.append(self.T("res_nowindow", name=n.name))
        raw = full_reason(res, text, so)
        if not ok and not leg and action == "visit":
            self._visit_fail = True     # (stay_window, A3) a proven other way may be offered (_end_of_action)
        if not ok or (leg and v != "arrived"):
            key = plain_reason(v, res["hard_stop"], raw) or "unknown"
            if action == "visit" and key in ("notseen", "noanswer") and self.nothing_to_say(n):
                key = "nothingtosay"
            if key == "wrongfloor" and not self.mesh_here_ok(n):
                key = "wrongfloor_nom"      # (menu int7c, item 5) no m to offer here: the words say so
            kwr = {}
            if key == "standpocket":
                key, kwr = self.pocket_key(n, res, text)    # (menu int9, I1) m, too far for m, or no 3D map for him
            if key == "capture" and v == "refused":
                # (menu int7b, item 5b) navgo's start check 'capture rate': the measured rate in plain words; the end of
                # the action offers the capture wait (_end_of_action)
                rate = capture_refused_rate(raw)
                self._cap_refused = rate if rate is not None else -1.0
                key = "capturelow" if rate is not None else "capturelow_norate"
                if rate is not None and rate < CAPLOW_VERY_RATE:
                    key = "capturelow_vlow"     # (fix 1, review should-fix) the window / display hint too
                kwr = {"rate": rate_text(rate)}
            self._plain_last = key
            if key == "stand_far":
                kwr["d"] = stand_far_yd(raw) or "?"    # (menu int8, F01 / F10) the stand's yards in the program's words
            out += self.plain_head(key, raw, name=n.name, reason=self.nothing_to_say(n) or self.T("nts_questonly"),
                                   **kwr)
        p_ = last_pos(text)
        nowalk = not ok and walked_nothing(res, text, n.npc_id if action == "visit" else None)
        if res.get("cancelled_partial"):
            p_, nowalk = "", False
        elif nowalk:
            # (menu int9, I2) nothing was walked: the character stands where the walk started. The last coordinates in
            # the program's words are no position of the character (5513 at 12:43: 'alternative 1/1 at 59.25,37.83' is
            # the NPC's listed point); the menu's own strip read before this launch, else nothing
            p_ = self.start_pos_text(n)
        if getattr(self, "_owner_stopped", False):
            out.append(self.owner_stopped_line(n, p_))     # (menu int7b, item 1)
        if ok and not leg:
            if action == "visit" and getattr(self, "_keep_cmd", False) and v in ("visited", "silent"):
                # (stay_window, B1 / B3) the walking program sent nothing after his window / the selection
                out.append(self.T("res_keep_window" if v == "visited" else "res_keep_selected", name=n.name))
                if v == "visited":
                    self.window_left_write(n, "visit")      # (B5) closed by the next start
            out.append(self.T("place_at_npc", name=n.name))
            # (menu int7c, item 4) the end position for the district page: the log's, else the NPC's own
            self._here_after(n.map_id, _xy(p_) or ((n.x, n.y) if n.x is not None and n.y is not None else None))
        elif p_:
            # (menu int7, G) words; the numbers are in the raw part; (menu int8, F13) a failure never says 'next to' him
            out.append(self.place_words_line(n, p_, failed=not ok))
            self._here_after(n.map_id, _xy(p_))
        elif (v in NO_WALK_VERDICTS or nowalk) and getattr(self, "_here_before", None) is not None:
            # (menu int8, F28) nothing walked (a refused start): the earlier position; (menu int9, I2) also a walk that
            # walked nothing and whose start position is not known in numbers
            self.here = self._here_before
        else:
            self._here_after(n.map_id, None)
        # (menu int7, C) at most four short lines: the first sentence of the stop words, the numbers, the log file
        if p_ and not (ok and not leg):
            raw_nums.append(self.T("raw_pos", pos=p_))
        rest = [self.T("list_sep").join(raw_nums)]
        if logpath and not ok and os.path.exists(logpath):     # (menu int7b, 5b) a refused start wrote no log
            rest.append(self.T("raw_log", log=logpath))
        out += self.raw_short_lines(raw if (raw and not ok) else "", rest)
        if not res["complete"]:
            out.append(self.T("verdict_incomplete_note"))
        return out

    def back_prompt(self):
        """(M09) The last line of an action's screens: back to this NPC's page. (travel) During a route's start: back to
        the route's page."""
        if getattr(self, "_travel_now", None) is not None:
            return "prompt_back_travel"
        return "prompt_back_npc"

    def mesh_here_ok(self, n):
        """(M01) True when action M (the 3D map from where the character stands) may be offered for this NPC."""
        try:
            if not (self.live and self.mesh_offered(n) and not self.refusal(n, "mesh")):
                return False
            yd = self.mesh_here_yd(n)      # (int6b) not offered when the NPC is beyond mesh_here_max_yd
            return yd is None or yd <= self.mesh_here_max()
        except Exception:       # noqa - never offered on an error
            return False

    def start_pos_text(self, n):
        """(menu int9, I2) 'x,y' of the menu's own strip read before the last launch of this action (self._xy_before,
        set by _walk_now from the fresh read of life_gate on n's map), or '' when no such read is known. Reads nothing."""
        xy = getattr(self, "_xy_before", None)
        if not xy or str(xy[0]) != str(n.map_id):
            return ""
        return "%.4f,%.4f" % (xy[1], xy[2])

    def pocket_key(self, n, res, text):
        """(menu int9, I1) The plain key of a pass that left every stand out as a pocket: 'standpocket' (its do line
        offers m: _end_of_action then offers the 3D map from here through offer_m_or_back, whose m goes to action M's
        own confirmation screen and checks) when mesh_here_ok(n) and the start position is not known to be beyond
        mesh_here_max; 'standpocket_far' when nothing was walked and the start position (the menu's read before the
        launch) is farther from him than mesh_here_max (no m: walk nearer first); else 'standpocket_nom' (no 3D-map walk
        for him from here: tell the main session). Returns (key, words for the texts). Never raises."""
        try:
            lim = self.mesh_here_max()
            if not (self.live and self.mesh_offered(n) and not self.refusal(n, "mesh")):
                return "standpocket_nom", {}
            xy = _xy(self.start_pos_text(n)) if walked_nothing(res, text, n.npc_id) else None
            if xy is not None and n.x is not None and n.y is not None:
                yd = yd_between(xy, (n.x, n.y))
                if yd > lim:
                    # (menu int9 fix 1, S1) the do line names another NPC near him to walk to first, never an action of
                    # this NPC that walks to his stand (the pocket)
                    return "standpocket_far", {"d": "%d" % int(round(yd)), "max": "%d" % int(lim),
                                               "near": self.pocket_near_words(n)}
            if self.mesh_here_ok(n):
                return "standpocket", {}
        except Exception:       # noqa - no m on an error
            pass
        return "standpocket_nom", {}

    def pocket_near_npc(self, n, outside_avoid=False):
        """(menu int9 fix 1, S1) The other NPC to walk to first when n's stand is a pocket and the character is too far
        for the 3D-map walk: the nearest (to n) other NPC of n's map and list district whose list status is walkable
        (status_ok), who is not a walking NPC, and whose own last try and targets.tsv reason are not a pocket. Returns
        (yards, npc) or None. Reads the runs (as a list page does); starts nothing. Never raises.
        (avoid_named fix round 1, F1) outside_avoid: also leave out every NPC whose point lies inside a keep-away area
        of nogo.tsv (kind avoid)."""
        try:
            if n.x is None or n.y is None:
                return None
            ws = self._walk_ids()
            v = ws.get(n.map_id)
            infos = (v[2] if v and len(v) > 2 else {}) or {}
            dk = self.d.list_district(n)
            best = None
            avs = self._avoid_shapes(n.map_id) if outside_avoid else []
            for o in self.d.city_npcs(n.map_id):
                if o.npc_id == n.npc_id or o.map_id != n.map_id or o.x is None or o.y is None:
                    continue
                if avs and start_nogo_hit(avs, (o.x, o.y)) is not None:
                    continue
                if self.d.list_district(o) != dk or self.walker_npc(o):
                    continue
                if self.status(o, ws)[0] != "status_ok" or self.pocket_last(o, infos.get(o.npc_id) or {}):
                    continue
                k = (yd_between((o.x, o.y), (n.x, n.y)), str(o.npc_id))
                if best is None or k < best[0]:
                    best = (k, o)
            return (best[0][0], best[1]) if best else None
        except Exception:       # noqa - no name on an error: the words say 'an NPC near him'
            return None

    def pocket_last(self, o, inf):
        """(menu int9 fix 1, S1) True when NPC o's own last result was a pocket stand: his last runs row did not reach
        him and its plain key is standpocket, or his targets.tsv reason holds the pocket words. Data only."""
        tries = list((inf or {}).get("tries") or [])
        if tries and not try_reached(tries[-1]) and self.row_key(tries[-1]) == "standpocket":
            return True
        row = self.d.reach(o)[1]
        return bool(row) and POCKET_PHRASE in (row.get("reason", "") or "").lower()

    def pocket_near_words(self, n):
        """(menu int9 fix 1, S1) The words {near} of why_standpocket_far_do: the NPC of pocket_near_npc by name and
        yards, else 'an NPC near him'."""
        got = self.pocket_near_npc(n)
        if got:
            return self.T("pocket_near_named", other=got[1].name, d2="%d" % int(round(got[0])))
        return self.T("pocket_near_any")

    def offer_m_or_back(self, n, key):
        """(M01 / M02) After a refusal bound to the place the character stands: the key m (the 3D map from here; its own
        confirmation screen follows) when it may be offered, else the key back to the page. Returns None (nothing of
        the refused start goes on)."""
        if key in M_OFFER_KEYS and self.mesh_here_ok(n):
            self.keys.drain()
            if not self.wait_keys_quiet():
                self.line(self.T("retry_not_quiet", secs="%g" % self.CONFIRM_QUIET_MAX))
                self.keys.drain()
                self.wait_key(self.back_prompt())
                return None
            if self.keys.line_mode:
                ans = self.keys.read_line(self.T("offer_m_line_lines") + " ", self.out).strip().lower()
                if ans == "q":
                    raise QuitMenu()
                if ans == "m":
                    self._want_mesh = True
                return None
            self.line(self.T("offer_m_line"))
            k = self._get_key()
            if k == "CTRL_C" or k in ("q", "Q"):
                raise QuitMenu()
            if k in ("m", "M"):
                self._want_mesh = True
            return None
        self.keys.drain()
        self.wait_key(self.back_prompt())
        return None

    def _end_of_action(self, n, action=None):
        """The end of a live action of the interactive menu: the stop-note screen when the walking program left its
        note, then the key that goes back to the NPC's page. (ui6d fix) With the round-25 latch file present the note is
        not offered (the next start asks about the latch first). (menu int4, R1a) action: when the owner cleared the
        note with y, the same action is offered again at once (offer_retry) - unless retry_decision says that a start
        right now cannot work. (menu int6) M01: a stop bound to the place (off known ground, a no-go area, the mage tower)
        offers m = the 3D map from where the character stands (also on the stop-note screen: m clears the note and
        goes there); M09: the last line goes back to this NPC's page. action None (the corpse run): no retry, no m."""
        try:
            self.named_after(n)     # (avoid_named) inside the keep-away area now (the next start walks out
            #                         first) or not
        except Exception:       # noqa - never in the way of the end of an action
            pass
        hn = self.stop_note_path(n.map_id)
        cleared = False
        self._note_m = False
        if self.live and not getattr(self.keys, "auto_abort", False) and os.path.exists(hn):
            bf = blind_flag(self.paths)
            if bf and self._note_key_txt(n.map_id)[0] == BLIND_WORD:
                # Capture-gap latch file (nav_blind.flag) is present: ask once for the latch (and its note).
                if not self._note_wait_bg():
                    self.line(self.flash or self.T("int3_note_wait_skipped"))
                    self.flash = ""
                else:
                    bf = blind_flag(self.paths)
                    if bf:
                        cleared = self._blind_ask(n, bf)
            elif bf:
                self.line("")
                if getattr(self, "_plain_last", None) != BLIND_WORD:
                    self.line(self.T("why_what_label", text=self.T("why_blindgap_what")))
                    self.line(self.T("why_do_label", text=self.T("why_blindgap_do")))
                self.line(self.T("note_kept_plain"))
            # (2026-12-02 owner ruling, item #8): no stop-note Q&A at the end of an action; the next interactive
            # start auto-archives HUMAN_NEEDED.txt cleanly when no other walking program runs.
        if cleared and action:
            ok, why = self.retry_decision(n, getattr(self, "_note_key", ""), getattr(self, "_note_txt", ""))
            if ok:
                self.offer_retry(n)
                return
            for ln in why:
                self.line(ln)
            self.offer_m_or_back(n, getattr(self, "_note_key", ""))
            return
        if (not cleared and action in CAPWAIT_ACTIONS and getattr(self, "_cap_refused", None) is not None
                and self.live and not getattr(self.keys, "auto_abort", False)):
            # (menu int7b, item 5b) navgo refused the start: the capture rate was too low
            if getattr(self, "_capwait", None) is not None and self._capwait.get("buffer") is not None:
                return      # a try of the capture wait: the wait goes on (_capwait_run), no key
            self.offer_capture_wait(n)
            return
        if (not cleared and action == "visit" and getattr(self, "_visit_fail", False) and not blind_flag(self.paths)
                and self.live and not getattr(self.keys, "auto_abort", False)):
            alt = self.proven_alt(n)
            if alt is not None:
                # (stay_window, A3) a recorded route / a 3D-map walk opened his window before: offered directly
                self.offer_way(n, alt, getattr(self, "_plain_last", None))
                return
        if (not cleared and action is not None and not blind_flag(self.paths)
                and getattr(self, "_plain_last", None) in M_OFFER_KEYS and self.mesh_here_ok(n)):
            self.offer_m_or_back(n, self._plain_last)
            return
        self._wait_back()       # (menu int7, C) o: the program's words in full

    def offer_way(self, n, alt, key):
        """(stay_window, A3) After a failed walk of the walking program, when a recorded route (or a 3D-map walk) opened
        his window before (proven_alt): one line in plain words (that way opened his window on <date>) and the bottom
        line
        with its key: c = the recorded route (its own confirmation screen and every check follow: self._want_way), m =
        the
        3D map from here (when the proven way is the 3D map, or as today after a place-bound stop; self._want_mesh).
        Every
        other key goes back to the NPC's page; q / Ctrl+C leave. The protection of offer_m_or_back (quiet window, keys
        typed before discarded). Returns None."""
        way, t = alt
        date = (t or "")[5:16] or "?"
        wname = self.T("offer_way_name_hand") if way == "hand" else self.T("offer_way_name_mesh")
        self.line(self.T("offer_way_what", way=wname, date=date, name=n.name))
        mk = way == "hand" and key in M_OFFER_KEYS and self.mesh_here_ok(n)
        suf = "hand_m" if mk else way
        kline = {"hand": ("offer_way_line_hand", "offer_way_lines_hand"),
                 "hand_m": ("offer_way_line_hand_m", "offer_way_lines_hand_m"),
                 "mesh": ("offer_way_line_mesh", "offer_way_lines_mesh")}[suf]
        self.keys.drain()
        if not self.wait_keys_quiet():
            self.line(self.T("retry_not_quiet", secs="%g" % self.CONFIRM_QUIET_MAX))
            self.keys.drain()
            self.wait_key(self.back_prompt())
            return None
        if self.keys.line_mode:
            ans = self.keys.read_line(self.T(kline[1]) + " ", self.out).strip().lower()
            if ans == "q":
                raise QuitMenu()
            k = ans
        else:
            self.line(self.T(kline[0]))
            k = self._get_key()
            if k == "CTRL_C" or k in ("q", "Q"):
                raise QuitMenu()
            k = (k or "").lower() if len(k or "") == 1 else ""
        if way == "hand" and k == "c":
            self._want_way = "hand"
        elif k == "m" and (way == "mesh" or mk):
            self.way_note = self.T("way_mesh")
            self._want_mesh = True
        return None

    def note_ok_to_start(self, n):
        """(2026-12-02 owner ruling, item #8; updated for safety_latch) Before the confirmation of a live action:
        no stop-note Q&A and never block just because a stop latch exists. First evaluates structured safety_latch.json
        (auto-clearing on movement >= 5 yd / map change / TTL / WoW restart), waits for own background walk if
        finishing, then clears any remaining non-blind latch (or archives legacy HUMAN_NEEDED.txt) when no other
        walking program / round runs (note_others_running). The round-25 capture-gap latch (nav_blind.flag) is still
        handled separately by the gate."""
        hn = self.stop_note_path(n.map_id)
        self._note_m = False
        if blind_flag(self.paths) or getattr(self.keys, "auto_abort", False):
            return True
        ev_sl = safety_latch.evaluate(
            mode="interactive",
            map_id=n.map_id,
            pos=self._latch_pos_hint(n.map_id),
            logs_dir=self.paths.logs,
            now=self.clock(),
            auto_clear=True,
        )
        has_sl = bool(ev_sl["blocked"] and ev_sl["reason"] != "legacy_blind_flag")
        if not has_sl and not os.path.exists(hn):
            return True
        if not self._note_wait_bg(confirmed_start=True):
            return False
        if not self.offer_clear_note(n.map_id, allow_m=False):
            if getattr(self, "_note_busy", False):
                self.keys.drain()
                self.wait_key(self.back_prompt())
            self.flash = self.T("note_kept_flash")
            return False
        return True

    # ------------------------------------------------------------ (menu int4) retry, dead or alive, the corpse run
    def retry_decision(self, n, key, txt):
        """(menu int4, R1c) May the same action start again right after the owner cleared a stop note with y?
        Returns (True, []) or (False, [lines that say why]). RETRY_RULES[key] (default yes); a fresh strip read
        (check_life) that shows the character dead or a ghost, or on another map than the NPC's, refuses for every key;
        'life' also refuses when the strip cannot be read; 'moved' refuses unless the read shows the character at least
        RETRY_MOVED_YD from the position the note names (menu int6, M02: and outside every no-go shape and the mage
        tower); 'strip' refuses when the read fails; 'no' always refuses."""
        rule = RETRY_RULES.get(key or "", "yes")
        if rule == "no":
            return False, [self.T("retry_no_" + (key if self.T.has("retry_no_" + key) else "fixed"))]
        lf = self.check_life(n)
        st = lf.get("state")
        if st == "ok":
            if lf["life"] != "alive":
                return False, [self.T("retry_no_dead")]
            if lf["map"] != n.map_id:
                return False, [self.T("retry_no_map", map=self.map_text(lf["map"]))]
        if rule == "life" and st != "ok":
            return False, [self.T("retry_no_life_unknown")]
        if rule == "strip" and st == "fail":
            return False, [self.T("retry_no_strip")]
        if rule == "moved":
            p = note_stop_pos(txt)
            if st != "ok" or p is None:
                return False, [self.T("retry_no_moved_unknown")]
            still = self._still_there_lines(n)
            yd = yd_between(p, (lf["x"], lf["y"]))
            if yd < RETRY_MOVED_YD or self.place_hit(n, (lf["x"], lf["y"])) is not None:
                return False, still
        return True, []

    def _still_there_lines(self, n):
        """(M02) 'the character still stands near where it stopped' and what the owner can do (with m when it may be offered)."""
        return [self.T("why_what_label", text=self.T("retry_still_there")),
                self.T("why_do_label", text=self.T("retry_still_there_do_m" if self.mesh_here_ok(n)
                                                   else "retry_still_there_do"))]

    def place_hit(self, n, xy):
        """(M01) ('nogo', shape) when xy lies in a nogo.tsv shape the walking program refuses to start inside,
        ('levels', zone) inside the mage tower's levels zone, else None."""
        nogo = os.path.join(self.paths.nav, str(n.map_id), NOGO_FILE)
        sh = start_nogo_hit(read_start_nogo(nogo), xy)
        if sh is not None:
            return "nogo", sh
        lv = in_levels(read_levels(nogo), xy)
        if lv is not None:
            return "levels", lv
        return None

    def hand_at_start(self, n, xy):
        """(int6b) True when xy is within SKIP_GO_YD of the first point of the NPC's route_talk.sh route (launcher_route:
        a launcher with its own RT_START_YD does not count): the recorded route can start there without the walking
        program's go (route_talk.sh itself checks the same point, limit 3 yd)."""
        r = self.d.hand_route(n)
        if not r or self.paths is None or xy is None:
            return False
        try:
            rf, first, why = launcher_route(self.paths.wowhelper, r.get("script", ""))
        except Exception:       # noqa
            return False
        return first is not None and yd_between(xy, first) <= SKIP_GO_YD

    def place_gate(self, n, action=None):
        """(menu int6, M01) Before the confirmation of an action that calls the walking program first (A, B, C, S): the
        fresh strip read of life_gate (self._life) inside a no-go shape of nogo.tsv or the mage tower's levels zone ->
        nothing is launched and no stop note can be written: the plain pair (where; what to do: m = the 3D map from
        here, or walk out to the exit hint) and the key m. Returns True when the start may go on.
        (int6b, review note) A recorded route (action C) whose first point the character stands at starts without the
        walking program (run_hand skips the go): no place check (1308's start 48.1604,84.5640 lies in the tower's
        levels zone, a proven point). An obstacle field (the walking program starts inside one on its own clean
        lines): one warning on the confirmation (self._place_warn), no refusal. (travel) A read on another map than the
        one of nogo.tsv (the way back from Elwynn Forest: no walking program starts there first): no place check."""
        lf = getattr(self, "_life", None) or {}
        if lf.get("state") != "ok" or self.paths is None:
            return True
        if str(lf.get("map")) != str(n.map_id):
            return True
        if action == "hand" and (jennea_inside(n, lf) or self.hand_at_start(n, (lf["x"], lf["y"]))):
            return True
        hit = self.place_hit(n, (lf["x"], lf["y"]))
        if hit is None:
            return True
        if hit[0] == "nogo" and hit[1].get("cat") == "field":
            self._place_warn = self.T("place_warn_field")
            return True
        if hit[0] == "levels":
            fc = self._levels_floor_check(n.map_id, lf)
            if fc == "single_outdoor":
                return True
        else:
            fc = "other"
        self.screen_head(n)
        mk = self.mesh_here_ok(n) and fc != "ambig_indoor"
        if hit[0] == "nogo":
            pk = nogo_shape_place(hit[1])
            place = self.T("nogo_place_" + pk) if pk and self.T.has("nogo_place_" + pk) else self.T("nogo_place")
            ex = self.T("nogo_exit_" + pk) if pk and self.T.has("nogo_exit_" + pk) else self.T("nogo_exit")
            key = ("nogo_" + pk) if pk else "nogo"
        else:
            place, ex, key = self.T("nogo_place_levels"), self.T("nogo_exit_levels"), "levels"
        self.line(self.T("why_what_label", text=self.T("place_what", place=place)))
        self.line(self.T("why_do_label", text=self.T("place_do_m" if mk else "place_do", exit=ex)))
        self.line(self.T(self.nothing_key()))       # (menu int7b, item 4)
        if mk:
            self.offer_m_or_back(n, key)
        else:
            self.keys.drain()
            self.wait_key(self.back_prompt())
        return False

    def offer_retry(self, n, after_rez=False):
        """(menu int4, R1a) One line: Enter (or y) starts the same action again (confirm_and_run sees
        self._retry_wanted and starts it through the normal path: refusal, the strip read, the pre-flight and the lock,
        without a second confirmation screen); Esc, the left arrow and every other key go back; the right arrow never
        starts (one line says so); q / Ctrl+C leave the menu. The confirmation screen's protection (read_confirm): keys
        typed before are discarded, the keyboard must be quiet for one quiet window, never quiet within
        CONFIRM_QUIET_MAX -> back with one line (a held Enter never starts). after_rez: the line names the NPC (after
        the resurrection). Returns True when the retry was asked for."""
        self._retry_wanted = False
        if not self.live or getattr(self.keys, "auto_abort", False):
            return False
        self.keys.drain()
        if not self.wait_keys_quiet():
            self.line(self.T("retry_not_quiet", secs="%g" % self.CONFIRM_QUIET_MAX))
            return False
        line = self.T("retry_line_rez", name=n.name) if after_rez else self.T("retry_line")
        if after_rez and getattr(n, "travel", False):
            line = self.T("retry_line_rez_travel", name=n.name)     # (travel) the route, not an NPC to find
        if self.keys.line_mode:
            ans = self.keys.read_line(self.T("retry_prompt_line") + " ", self.out).strip().lower()
            if ans == "q":
                raise QuitMenu()
            self._retry_wanted = ans in ("", "y", "yes")
            if self._retry_wanted:
                self._owner_key_t = self.clock()    # (menu int5) the owner's answer in this console starts it
                self._t_confirm = self.clock()      # (menu int6, M09) the seconds of the result count from here
            return self._retry_wanted
        self.line(line)
        said_right = False
        while True:
            k = self._get_key()      # (menu int5, C)
            if k == "CTRL_C" or k in ("q", "Q"):
                raise QuitMenu()
            if k in ("ENTER", "y", "Y"):
                self._retry_wanted = True
                self._owner_key_t = self.clock()    # (menu int5) the owner's key in this console starts it
                self._t_confirm = self.clock()      # (menu int6, M09)
                return True
            if k == "RIGHT":
                if not said_right:
                    self.line(self.T("confirm_right_ignored", start="Enter"))
                    said_right = True
                continue
            return False

    def map_text(self, m):
        """(menu int4) 'Stormwind' for a map the menu knows, else 'map <id>'. (menu int6, M30) no map number."""
        try:
            m = int(m)
        except (TypeError, ValueError):
            return str(m)
        nm = self.d.maps.get(m, {}).get("name_zh", "") if hasattr(self.d, "maps") else ""
        return self.T("map_named", name=nm, id=m) if nm else self.T("map_unnamed", map=m)

    def check_life(self, n):
        """(menu int4, R2) One read-only read of the game's status strip (pos_reader: the read-only recorder's hud step,
        the read of menu_pos_reader; it sends nothing). Returns {'state': 'none' (no reader) | 'busy' (a walk under
        way: walk_under_way or this menu's own walk finishing; the recorder is not started beside it) | 'fail' (no
        answer, no position, no flags1) | 'ok', 'map', 'x', 'y', 'life' ('alive' | 'body' | 'ghost'), 'flags1',
        (menu int6) 'focus', 'itype', 'npc' (the edit box, the window type, the window's NPC)}.
        Never raises, never prints."""
        f = self.pos_reader
        if f is None:
            return {"state": "none"}
        try:
            wu = walk_under_way(self.paths)
            # this menu's own lock at the end of a C / M / S action (run_hand / run_mesh / run_seek hold it until they
            # return; their launchers have ended by then) does not count; a walk finishing in the background does
            own = bool(wu) and wu == self.paths.lock_file() and self._lock_pid(wu) == os.getpid() and \
                getattr(self, "_pending_go", None) is None
            if (wu and not own) or getattr(self, "_bg_walk", None) is not None:
                return {"state": "busy"}
        except Exception:
            return {"state": "busy"}
        try:
            h = getattr(f, "departure", f)()
            xy = hud_xy(h) if h else None
            m = int(str((h or {}).get("map", "")).strip()) if h else None
            life = life_of((h or {}).get("flags1"))
        except Exception:
            return {"state": "fail"}
        if not h or xy is None or m is None or life is None:
            return {"state": "fail"}
        return {"state": "ok", "map": m, "x": xy[0], "y": xy[1], "life": life, "flags1": h.get("flags1", ""),
                "frame_issue": h.get("frame_issue"),
                "focus": (h.get("focus", "-") or "-").strip(), "itype": (h.get("itype", "0") or "0").strip(),
                "npc": (h.get("npc", "0") or "0").strip()}

    def life_gate(self, n):
        """(menu int4, R2) Before the confirmation of a live action: the strip read (check_life, kept in self._life for
        note_ok_to_start). Unreadable / no reader / a walk under way: True (the old path: the launcher's own checks
        decide; (menu int6, M03) when the walk under way is this menu's own walk finishing, the gate reads the strip again
        after waiting for it). Dead or a ghost: the dead screen (dead_flow; nothing of the action starts, so no stop note
        is written): False. Alive on another map than the NPC's: refused at once with the plain words of why_map:
        False. (menu int6, M04 / M23) Swimming, in combat, mounted, an edit box with the focus, a window open: refused
        at once with the plain pair: False. Else True."""
        self._life = lf = self.check_life(n)
        self._life_stale = False    # (int6b) fresh; _walk_now marks it stale at the next launch
        self._life_after_wait = lf.get("state") == "busy" and getattr(self, "_bg_walk", None) is not None
        if lf.get("state") != "ok":
            return True
        return self.strip_ok(n, lf)

    def strip_ok(self, n, lf):
        """(menu int4 / int6) The checks of one fresh strip read (state ok): dead -> the dead screen; another map; (M04)
        swimming; (M23) combat, mounted, an edit box, a window. False when a screen said why (nothing started)."""
        if lf.get("frame_issue"):
            self.screen_head(n)
            for ln in self.plain_head(lf["frame_issue"]):
                self.line(ln)
            self.line(self.T(self.nothing_key()))
            self.keys.drain()
            self.wait_key(self.back_prompt())
            return False
        if lf["life"] in ("body", "ghost"):
            self.dead_flow(n, lf)
            return False
        travel = getattr(n, "travel", False)
        if lf["map"] != (n.need_map if travel else n.map_id):
            # (travel) a route starts on its need_map (the way back from Goldshire: Elwynn Forest), with its own words
            self.screen_head(n)
            for ln in (self.travel_need_lines(n) if travel else self.plain_head("map")):
                self.line(ln)
            self.line(self.T("map_now", map=self.map_text(lf["map"]), pos="%.2f,%.2f" % (lf["x"], lf["y"])))
            self.line(self.T(self.nothing_key()))       # (menu int7b, item 4)
            self.keys.drain()
            self.wait_key(self.back_prompt())
            return False
        f1 = flags1_int(lf.get("flags1"))
        key = None
        if f1 is not None and f1 & (F1_SWIM_BIT | F1_SUBMERGED_BIT):
            key = "start_swim"
        elif f1 is not None and f1 & F1_COMBAT_BIT:
            key = "start_combat"
        elif f1 is not None and f1 & F1_MOUNTED_BIT:
            key = "start_mounted"
        elif lf.get("focus", "-") not in ("-", ""):
            key = "start_editbox"
        elif lf.get("itype", "0") not in ("0", "", "-"):
            key = "start_window"
            wl = self.window_left_match(n, lf)
            if wl is not None:
                # (stay_window, B5) the window this menu left open at the owner's last start: closed under the lock
                # (_live_gate) before anything else of this start; any other window is refused as before
                # Ironforge identifies its origin from this window and fresh HUD, plans the route and then
                # closes it in one locked trip. Closing it here would lose the identity at shared stands.
                if getattr(self, "_gate_action", None) != "ironforge_walk" and not (travel and n.ironforge_tram()):
                    self._close_left = wl
                return True
        if key is None:
            return True
        self.screen_head(n)
        wn = lf.get("npc", "0")
        who = self.npc_name(wn) if wn not in ("0", "", "-") and self._npc_by_id(wn) is not None else self.T("npc_other")
        name = self.T("travel_name_start", name=n.name) if travel else n.name     # (travel) the route's start
        self.line(self.T("why_what_label", text=self.T(key + "_what", name=name, who=who)))
        self.line(self.T("why_do_label", text=self.T(key + "_do")))
        self.line(self.T(self.nothing_key()))       # (menu int7b, item 4)
        self.keys.drain()
        self.wait_key(self.back_prompt())
        return False

    def travel_need_lines(self, t):
        """(travel) The plain pair of a route refused at once because the character is not on its start map: the what
        line names the route and the map; the do line is the route's own (travel_need_do_<key>) when ui_text.tsv has it,
        else the general one."""
        need = self.map_text(t.need_map)
        dk = "travel_need_do_" + t.key
        do = self.T(dk, need=need) if self.T.has(dk) else self.T("why_trneed_do", need=need, name=t.name)
        return [self.T("why_what_label", text=self.T("why_trneed_what", need=need, name=t.name)),
                self.T("why_do_label", text=do)]

    def nothing_key(self):
        """(menu int7b, item 4: int6c review should-fix) The 'nothing was started' line of a refusal screen; after the
        way out of the last stand actually ran (_gate_after_wayout) only the chosen start did not start
        (wayout_gate_nothing)."""
        return "wayout_gate_nothing" if getattr(self, "_after_wayout", False) else "map_nothing_started"

    def screen_head(self, n, extra=""):
        """(menu int4) A new screen with the NPC's top line (as the stop-note screen before a start)."""
        if self.clear:
            self.out("\x1b[2J\x1b[H")
        else:
            self.line("")
            self.line("=" * 60)
        title = self.T("title_paren", title=n.title) if n.title else ""
        # (travel) a route out of the city has no NPC id to show
        ids = "" if getattr(n, "travel", False) else "  " + self.T("confirm_id", id=n.npc_id)
        self.line(self.crumb(self.d.map_name(n.map_id), self.d.district_label(n.map_id, n.district),
                             n.name + title) + ids + (("  " + extra) if extra else ""))
        note = getattr(self, "_screen_note", "")
        if note:
            # (int6c) one line the caller wants under the top line (the check after the way out found something)
            self._screen_note = ""
            self.line(note)

    def note_reason(self, m):
        """(menu int4) (plain key, HARD STOP word, text) of the stop note of map m; (None, '', '') when there is none."""
        hn = self.stop_note_path(m)
        if not os.path.exists(hn):
            return None, "", ""
        txt = self._read(hn)
        mh = RX_HARD.search(txt)
        key = plain_reason("hard_stop", mh.group(1), mh.group(2)) if mh else ""
        return key, (mh.group(1) if mh else ""), txt

    def corpse_run_offer(self, n, lf, corpse):
        """(menu int4, R3) Whether the dead screen offers the corpse run: '' = offered, else the ui_text key that says
        why not. Offered only when the switch is on (menu_config.json corpse_run), the corpse is known and lies on a map
        the walking program walks (LAUNCHER_MAPS), and the character is on that map (navgo.sh starts only there: its
        map check refuses every other map): a body there (corpserun releases the spirit and walks the ghost back over
        a ghost route of ghost_routes.tsv: needed), or a ghost there (it walks to a revive point near the corpse)."""
        if not self.d.config.get("corpse_run", True):
            return "dead_norun_off"
        if corpse is None:
            return "dead_norun_nocorpse"
        if corpse["map"] not in LAUNCHER_MAPS or corpse["map"] != n.map_id:
            return "dead_norun_corpse_away"
        if lf["map"] != corpse["map"]:
            return "dead_norun_ghost_away"
        if lf["life"] == "body" and not ghost_route_maps(self.paths.nav, corpse["map"]):
            return "dead_norun_noroute"
        return ""

    def dead_flow(self, n, lf):
        """(menu int4, R2 / R3) The dead screen instead of the confirmation: what happened (a body, a ghost on this map,
        a ghost on another map), what the owner can do, where the corpse lies (a body: where it stands; a ghost: the
        corpse-run note, else find_corpse), and when corpse_run_offer allows it: y = the corpse run. A stop note that
        is there from before: about this death (DEAD_NOTE_KEYS) it stays and the corpse run's y clears it; the corpse
        run's 'a human looks' note with the ghost within REZ_ACCEPT_YD of its corpse: the rez look screen at once; any
        other note: the stop-note screen first (its y clears it, then this screen again). Nothing else starts here.
        (menu int5, B1) The latch file first: the blind-gap words, no note offered, no corpse run. What the start's gate
        would refuse on (corpse_blockers) is checked before the y is offered, and again after the y, before a note
        moves (the ui6d rule: no note is cleared while the latch exists or another program runs)."""
        m = n.map_id
        bf = blind_flag(self.paths)
        if bf:
            self.screen_head(n, self.T("dead_title"))
            self._dead_state(n, lf)
            self.line(self.T("dead_norun_latch"))
            for ln in self.plain_head("blindgap"):
                self.line(ln)
            if os.path.exists(self.stop_note_path(m)):
                self.line(self.T("note_kept_plain"))
            self.keys.drain()
            self.wait_key(self.back_prompt())
            return
        while True:
            key, word, txt = self.note_reason(m)
            if key is not None and key not in DEAD_NOTE_KEYS:
                self.screen_head(n, self.T("dead_title"))
                self.line(self.T("dead_note_other"))
                if not self.offer_clear_note(m):
                    self.keys.drain()
                    self.wait_key(self.back_prompt())
                    return
                continue
            break
        corpse = None
        if key == "rezlook":
            mz = RX_REZ_LOOK.search(txt)
            if mz:
                corpse = {"x": float(mz.group(2)), "y": float(mz.group(3)), "map": m, "src": "note"}
                if lf["life"] == "ghost" and lf["map"] == m and \
                        yd_between((lf["x"], lf["y"]), (corpse["x"], corpse["y"])) <= REZ_ACCEPT_YD:
                    self.rez_look(n, corpse, yd_between((lf["x"], lf["y"]), (corpse["x"], corpse["y"])))
                    return
        if corpse is None and lf["life"] == "body":
            corpse = {"x": lf["x"], "y": lf["y"], "map": lf["map"], "src": "strip"}
        if corpse is None:
            c = find_corpse(self.paths)
            corpse = c if "x" in c else None
        self.screen_head(n, self.T("dead_title"))
        self._dead_state(n, lf)
        if corpse is not None and lf["life"] != "body":
            yd = (self.T("dead_corpse_yd", yd="%.0f" % yd_between((lf["x"], lf["y"]), (corpse["x"], corpse["y"]))))\
                if corpse["map"] == lf["map"] else ""
            self.line(self.T("dead_corpse_known", pos="%.2f,%.2f" % (corpse["x"], corpse["y"]),
                             map=self.map_text(corpse["map"]), src=self.T("dead_src_" + corpse["src"])) + yd)
        elif corpse is None:
            self.line(self.T("dead_corpse_unknown"))
        self.line(self.T("why_do_label", text=self.T("dead_do_by_hand")))
        why_not = self.corpse_run_offer(n, lf, corpse)
        if why_not:
            self.line(self.T(why_not))
            self.keys.drain()
            self.wait_key(self.back_prompt())
            return
        if self._corpse_blocked(m, key in DEAD_NOTE_KEYS, "dead_norun_busy"):
            return          # (menu int5, B1) the gate would refuse: no y offered, the note stays
        if lf["life"] == "body":
            self.line(self.T("dead_run_body"))
        if key in DEAD_NOTE_KEYS:
            self.line(self.T("dead_note_dead_clears", file=self.stop_note_path(m)))
        if not self.read_dead_answer():
            self.flash = self.T("dead_back_flash")
            return
        if self._corpse_blocked(m, key in DEAD_NOTE_KEYS, "dead_norun_busy"):
            return          # (menu int5, B1) the same checks once more after the y, before the note moves
        if key in DEAD_NOTE_KEYS and os.path.exists(self.stop_note_path(m)):
            if not self._move_note(m):
                self.keys.drain()
                self.wait_key(self.back_prompt())
                return
        self.run_corpse(n, corpse)

    def _dead_state(self, n, lf):
        """(menu int4; split out in menu int5) The dead screen's first two lines: dead_head and the state (a body, a
        ghost on the NPC's map, a ghost on another map) with the map and the position."""
        self.line(self.T("dead_head"))
        pos = "%.2f,%.2f" % (lf["x"], lf["y"])
        if lf["life"] == "body":
            self.line(self.T("dead_state_body", map=self.map_text(lf["map"]), pos=pos))
        elif lf["map"] == n.map_id:
            self.line(self.T("dead_state_ghost_here", map=self.map_text(lf["map"]), pos=pos))
        else:
            self.line(self.T("dead_state_ghost_away", map=self.map_text(lf["map"]), pos=pos,
                             city=self.d.map_name(n.map_id)))

    def corpse_blockers(self, m, note_moves):
        """(menu int5, B1) What the start's gate (_live_gate) would refuse a corpse run on, read now, before the dead /
        rez screen offers its y (and once more after it): the latch file of round 25 (the blind-gap words), else the
        pre-flight's errors (another walking program or round, the process list unreadable, another menu's lock, STOP,
        nav_stop.flag, ...) without the one about the stop note that this y moves (note_moves: the death's note or the
        corpse run's rez-look note; preflight builds that line from the note's text). The warnings are not refusals
        (the gate asks about them). Returns [] when nothing would refuse, else the lines. Prints nothing."""
        head, items = self._corpse_block_parts(m, note_moves)
        return head + items

    def _corpse_block_parts(self, m, note_moves):
        """(menu int5, B1) corpse_blockers as (plain lines, refusal lines): the latch file -> (the blind-gap pair, [its
        line]); else ([], the pre-flight's errors without the moving note's)."""
        bf = blind_flag(self.paths)
        if bf:
            return self.plain_head("blindgap"), [self.T("warn_blindflag")]     # (menu int6, M05) plain words
        errs, warns = self.preflight(m, plain=True)
        hn = self.stop_note_path(m)
        if note_moves and (os.path.exists(hn) or self._has_active_safety_latch()):
            mine = self.T("pre_human_needed_plain")
            errs = [e for e in errs if e != mine]
        return [], errs

    def _corpse_blocked(self, m, note_moves, lead):
        """(menu int5, B1) corpse_blockers; when it names anything: the lead line, the blind-gap pair (latch), the
        refusal lines, 'the note stays' when a note is there, the key; True. Else False."""
        head, items = self._corpse_block_parts(m, note_moves)
        if not head and not items:
            return False
        self.line(self.T(lead))
        for ln in head:
            self.line(ln)
        for e in items:
            self.line("  - " + e)
        if os.path.exists(self.stop_note_path(m)) or self._has_active_safety_latch():
            self.line(self.T("note_kept_plain"))
        self.keys.drain()
        self.wait_key(self.back_prompt())
        return True

    def read_dead_answer(self):
        """(menu int4) The answer of the dead screen: True only on y (a typed y), after the confirmation screen's
        protection (keys typed before discarded, one quiet window, never quiet within CONFIRM_QUIET_MAX -> False with
        one line). Enter, Esc, the arrows and every other key go back; q / Ctrl+C leave the menu."""
        self.keys.drain()
        if not self.wait_keys_quiet():
            self.line(self.T("confirm_not_quiet", secs="%g" % self.CONFIRM_QUIET_MAX))
            return False
        if self.keys.line_mode:
            ans = self.keys.read_line(self.T("dead_prompt_line") + " ", self.out).strip().lower()
            if ans == "q":
                raise QuitMenu()
            if ans in ("y", "yes"):
                self._owner_key_t = self.clock()    # (menu int5) the owner's answer starts the corpse run
                return True
            return False
        self.line(self.T("dead_keys"))
        k = self._get_key()      # (menu int5, C)
        if k == "CTRL_C" or k in ("q", "Q"):
            raise QuitMenu()
        if k in ("y", "Y"):
            self._owner_key_t = self.clock()        # (menu int5) the owner's key starts the corpse run
            return True
        return False

    def _move_note(self, m):
        """(menu int4; updated for safety_latch) The owner's y on the dead / rez screen is the look the stop latch asks
        for: clears safety_latch.json (and archives any legacy HUMAN_NEEDED.txt to logs/nav2)."""
        hn = self.stop_note_path(m)
        if self._has_active_safety_latch():
            safety_latch.clear(logs_dir=self.paths.logs)
        if os.path.exists(hn):
            stamp = datetime.datetime.fromtimestamp(self.clock()).strftime("%m%d_%H%M%S")
            ok, dest, err = move_stop_note(hn, self.paths.logs, stamp)
            if not ok:
                self.line(self.T("note_clear_failed_plain", err=err))
                return False
        self.line(self.T("note_cleared_plain"))
        self._drop_note_flash()
        return True

    def corpse_command(self, n, corpse, accept=False):
        """(menu int4) (cmd, log) of a corpse run: bash navgo_wait.sh <log> corpserun --corpse X Y [--accept]."""
        stamp = datetime.datetime.fromtimestamp(self.clock()).strftime("%m%d_%H%M%S")
        log = "menu_%s_%s_%s.txt" % ("corpseaccept" if accept else "corpserun", n.npc_id, stamp)
        args = [CORPSE_ACTION, "--corpse", "%.4f" % corpse["x"], "%.4f" % corpse["y"]] + (["--accept"] if accept else [])
        cmd = self._driver_launcher_cmd(log, args)
        return cmd, log

    def _corpse_walk(self, n, corpse, accept=False):
        """(menu int4) Start one corpse run exactly as a walk starts (_live_gate: the latch, a stop note, the pre-flight,
        warnings, the menu lock; _live_walk: the watch with Ctrl+C abort, the row in menu_runs.tsv with action
        corpserun, the result screen in plain words). Returns (row, log text) or None when nothing ran."""
        cmd, log = self.corpse_command(n, corpse, accept)
        lock = self._live_gate(n)
        if lock is None:
            return None
        try:
            row, alive = self._live_walk(n, CORPSE_ACTION, cmd, log, lock)
        finally:
            self._walk_now_done()       # (menu int7b, item 5a) the run has ended: its mark goes before any key
        if row is None:
            return None
        self.keys.drain()
        return row, self._read(os.path.join(self.paths.logs, log))

    def run_corpse(self, n, corpse):
        """(menu int4, R3) The corpse run from the dead screen: navgo_wait.sh <log> corpserun --corpse X Y (the walking
        program's config corpserun_accept 'look': it stops next to the corpse with the hard stop rez_needs_a_look, a
        screenshot and its stop note, and never accepts by itself). At rez_needs_a_look: the rez look screen; alive
        (corpserun result=alive) or revived: the retry line toward the NPC; any other end: its plain words (shown by
        the result screen) and the stop-note screen as at the end of every action, without a retry line."""
        r = self._corpse_walk(n, corpse)
        if r is None:
            return
        row, text = r
        if row.get("hard_stop") == "rez_needs_a_look":
            sl_msg = (safety_latch.read_active(logs_dir=self.paths.logs) or {}).get("message", "")
            mz = (RX_REZ_LOOK.search(text)
                  or RX_REZ_LOOK.search(sl_msg)
                  or RX_REZ_LOOK.search(self._read(self.stop_note_path(n.map_id))))
            if mz:
                self.rez_look(n, {"x": float(mz.group(2)), "y": float(mz.group(3)), "map": n.map_id, "src": "note"},
                              float(mz.group(1)))
                return
        if row.get("verdict") in ("cr_ok", "cr_alive"):
            self.line(self.T("rez_ok" if row["verdict"] == "cr_ok" else "dead_alive_already"))
            self.offer_retry(n, after_rez=True)
            return
        self._end_of_action(n, None)

    def rez_look(self, n, corpse, yd):
        """(menu int4, R3) The ghost stands next to the corpse and the resurrection is offered: the owner looks at the
        game. A typed y (read_note_answer: keys typed before and in the first half second discarded; Enter and the right
        arrow only say how) is the human look the stop note asks for: the note moves to logs/nav2 and
        navgo_wait.sh <log> corpserun --accept --corpse X Y presses accept; its result in plain words; revived: the
        retry line toward the NPC. n / Esc / the left arrow: nothing is pressed, the note stays (the next start comes
        back here while the ghost stands within REZ_ACCEPT_YD of the corpse).
        (menu int5, B1) What the gate would refuse on (the latch file, another walking program, ...: corpse_blockers)
        is checked before the question and again after the y, before the note moves: then nothing is pressed and the
        note stays."""
        self.line("")
        self.line(self.T("rez_head", yd="%.0f" % yd, pos="%.2f,%.2f" % (corpse["x"], corpse["y"])))
        if self._corpse_blocked(n.map_id, True, "rez_busy"):
            return
        if not self.read_note_answer(question="rez_question", prompt="rez_prompt_line", enter="rez_enter_ignored",
                                     right="rez_right_ignored"):
            self.line(self.T("rez_kept"))
            self.keys.drain()
            self.wait_key()
            return
        self._owner_key_t = self.clock()    # (menu int5) the owner's y starts the accept run
        if self._corpse_blocked(n.map_id, True, "rez_busy"):
            return
        if (os.path.exists(self.stop_note_path(n.map_id)) or self._has_active_safety_latch()) and not self._move_note(n.map_id):
            self.keys.drain()
            self.wait_key()
            return
        r = self._corpse_walk(n, corpse, accept=True)
        if r is None:
            return
        row, text = r
        if row.get("verdict") in ("cr_ok", "cr_alive"):
            self.line(self.T("rez_ok" if row["verdict"] == "cr_ok" else "dead_alive_already"))
            self.offer_retry(n, after_rez=True)
            return
        self._end_of_action(n, None)

    def offer_clear_note(self, m, alive_again=False, allow_m=False):
        """(2026-12-02 owner ruling, item #8; updated for safety_latch) Clear active safety_latch.json (and archive any
        legacy HUMAN_NEEDED.txt to logs/nav2) without prompting the owner. Keeps the safety invariant: never clears
        while another walking program or round is running (note_others_running). Returns True when no latch/note is left."""
        self._note_busy = False
        self._note_m = False
        self._note_key, self._note_txt = "", ""
        hn = self.stop_note_path(m)
        has_hn = os.path.exists(hn)
        sl_act = safety_latch.read_active(logs_dir=self.paths.logs)
        has_sl = bool(sl_act and not sl_act.get("legacy_blind_flag"))
        if not has_hn and not has_sl:
            return True
        if not self.live or getattr(self.keys, "auto_abort", False):
            return False
        if has_hn:
            txt = self._read(hn)
            mh = RX_HARD.search(txt)
            key = (plain_reason("hard_stop", mh.group(1), mh.group(2)) if mh else "") or "unknown"
            self._note_key, self._note_txt = key, txt
        else:
            self._note_key = str(sl_act.get("code") or "unknown")
            self._note_txt = str(sl_act.get("message") or "")
        others = self.note_others_running(m)
        if others:
            self._note_busy = True
            self.line(self.T("note_busy_head"))
            for e in others:
                self.line("  - " + e)
            self.line(self.T("note_kept_plain"))
            return False
        if has_sl:
            safety_latch.clear(logs_dir=self.paths.logs)
        if has_hn:
            stamp = datetime.datetime.fromtimestamp(self.clock()).strftime("%m%d_%H%M%S")
            ok, dest, err = move_stop_note(hn, self.paths.logs, stamp)
            if not ok:
                self.line(self.T("note_clear_failed_plain", err=err))
                return False
        self.line(self.T("note_cleared_plain"))
        self._drop_note_flash()
        return True

    def _drop_note_flash(self):
        """(menu int6, M28) The note was cleared: a flash line that says 'the note will be offered at the next start'
        (int3_note_later) is no longer true."""
        nl = getattr(self, "_note_later_text", "")
        if nl and nl in (self.flash or ""):
            self.flash = self.flash.replace(nl, "").strip()
        self._note_later_text = ""

    def note_others_running(self, m):
        """(ui6d fix) The lines that say another walking program may run now (a live ROUND_RUNNING mark of another
        process, the process list unreadable, a walking program; (menu int6) in the owner's words, the same checks as
        the plain pre-flight); [] when none. This menu's own lock (held at the end of an action) does not count."""
        errs, warns = self.preflight(m, plain=True)
        return [e for e in errs if e in (getattr(self, "_busy_errs", None) or []) or e == self.T("pre_proc_unknown")]

    def read_note_answer(self, question="note_question", prompt="note_prompt_line", enter="note_enter_ignored",
                         right="note_right_ignored", raw=None, allow_m=False):
        """The answer of the stop-note screen: True only on a typed y. Keys typed before the question, and keys that
        arrive in its first half second, are discarded (as read_confirm does for a live start). (menu int4) The texts
        are parameters (the rez look screen asks its own question the same way). (menu int6) raw: o prints the
        program's own words (then the question again); allow_m: m returns 'm'."""
        self.keys.drain()
        try:
            self.sleep(0.5)
        except KeyboardInterrupt:
            raise QuitMenu()
        self.keys.drain()
        while True:
            self.line(self.T(question))
            if self.keys.line_mode:
                ans = self.keys.read_line(self.T(prompt) + " ", self.out).strip().lower()
                if ans == "q":
                    raise QuitMenu()
                if ans == "o" and raw is not None:
                    raw()
                    continue
                if ans == "m" and allow_m:
                    return "m"
                return ans in ("y", "yes")
            said = set()
            while True:
                k = self._get_key()      # (menu int5, C)
                if k == "CTRL_C" or k in ("q", "Q"):
                    raise QuitMenu()
                if k in ("y", "Y"):
                    return True
                if k in ("m", "M") and allow_m:
                    return "m"
                if k in ("o", "O") and raw is not None:
                    raw()
                    break
                if k in ("ENTER", "RIGHT"):
                    if k not in said:
                        said.add(k)
                        self.line(self.T(enter if k == "ENTER" else right))
                    continue
                if k in ("ESC", "BACK", "LEFT", "n", "N"):
                    return False

    def _quiet_say(self):
        """(menu int6, M09) The interactive menu prints no barwatch line on the result screen; the rounds do."""
        if getattr(self, "_plain_on", False):
            return lambda msg: None
        return self._say

    def _stop_file_done(self):
        """(menu int6, M08) data/nav/STOP that this menu created at a Ctrl+C during a script: removed once the script has
        ended (only the one it created)."""
        p = getattr(self, "_stop_made", None)
        self._stop_made = None
        proof = getattr(self, "_stop_made_proof", None)
        self._stop_made_proof = None
        self._owner_stopped = False
        if p and proof:
            try:
                bw_file.remove_stop(p, *proof)
            except OSError:
                pass

    def _say(self, s):
        """Print, never raising (used inside the watch loop)."""
        try:
            self.line(s)
        except Exception:
            pass

    def _set_stop_file(self, path, *, defer_error=False):
        """(int6b, review note) data/nav/STOP of a Ctrl+C during a script: its first line names this menu's pid
        ('navmenu stop <pid> <time>'), so that a later menu can tell one left by a menu that has ended (_menu_stop_gate).
        The scripts only test that the file exists."""
        try:
            text = "navmenu stop %d %s\n" % (os.getpid(), self._now_text())
            with open(path, "x", encoding="utf-8", newline="\n") as f:
                f.write(text)
                f.flush()
                self._stop_made_proof = os.fstat(f.fileno()), text.encode("utf-8")
            return True
        except FileExistsError:
            return False
        except OSError as e:
            if defer_error:
                self._abort_write_error = str(e)
            else:
                self._say(self.T("abort_flag_failed", err=e))
            return False

    def _set_flag(self, flag, *, owner=None, defer_error=False):
        try:
            text = "navmenu abort %s" % self._now_text()
            if owner is not None:
                # Other programs and the owner may also use nav_stop.flag.
                # Keep one unique token across retries for this watch.
                text = owner.setdefault("shared_mark", text + " " + os.urandom(16).hex())
            mode, newline = ("x", "\n") if owner is not None else ("w", None)
            with open(flag, mode, encoding="utf-8", newline=newline) as f:
                try:
                    f.write(text + "\n")
                except KeyboardInterrupt:
                    # An empty file is already a stop. Finish signing it on
                    # this same handle so cleanup can identify it later.
                    if owner is None or f.tell() or os.fstat(f.fileno()).st_size:
                        raise
                    f.write(text + "\n")
                if owner is not None:
                    f.flush()
                    owner["cleanup_identity"] = os.fstat(f.fileno())
            return True
        except OSError as e:
            if owner is not None and isinstance(e, FileExistsError) and os.path.isfile(flag):
                return True
            if defer_error:
                self._abort_write_error = str(e)
            else:
                self._say(self.T("abort_flag_failed", err=e))
            return False

    def _remove_watch_flag(self, flag, st, *, final=True):
        """A private path belongs to one launcher. Authenticate the shared path on every try."""
        if st is not None and not st.get("shared_mark"):
            return False
        # The launcher can still hold a handle after the driver's exit line.
        # Do not delay the next poll. Retry only once the launcher has exited.
        for attempt in range(3 if final else 1):
            try:
                if st is not None:
                    expected = (st["shared_mark"] + "\n").encode("utf-8")
                    return bw_file.remove_stop(flag, st.get("cleanup_identity"), expected)
                os.remove(flag)
                return True
            except FileNotFoundError:
                return False
            except (OSError, KeyboardInterrupt):
                if not final:
                    st["retry_removal"] = True
                    return False
                if attempt < 2:
                    try:
                        self.sleep(.025)
                    except KeyboardInterrupt:
                        pass
        self._say(self.T("abort_cleanup_failed", file=flag))
        return False

    def watch(self, proc, logpath, t0, until=None, script=None):
        """Show the progress of a running walk until the launcher process has
        ended; never returns earlier. Ctrl+C requests a stop immediately.
        On cancellation nav_stop.flag is kept in place (created again when
        navgo.sh removes it at its start) until the driver's exit= line or
        the end of the launcher; then it is removed. For a launcher with a
        private cancel path, wait for its process to actually exit. Returns (rc, aborted).
        (menu b9) until: a test on the log text; when it is true while the
        process still runs and no abort was asked, the watch returns
        (WATCH_EARLY, False) and the process is left running (the caller
        collects it later with a second watch)."""
        prev_watch, self._in_watch = getattr(self, "_in_watch", False), True     # (menu int7b, item 5b)
        try:
            return self._watch_loop(proc, logpath, t0, until, script)
        finally:
            self._in_watch = prev_watch

    def _watch_interrupt(self, proc, logpath, flag, st):
        try:
            if not self._capwait_watch_poll(proc, logpath, flag, st, None, ctrl_c=True):
                self._on_ctrl_c(proc, logpath, flag, st)
        except (KeyboardInterrupt, Exception):
            # A second Ctrl+C or a failed message must not abandon the order.
            pass

    def _watch_loop(self, proc, logpath, t0, until, script):
        """Watch the order to completion, including while cancellation is pending."""
        flag = os.path.join(self.paths.logs, "nav_stop.flag")
        rc = None
        st = {"abort": False, "abort_t": None, "flag_done": False, "timeout_said": False,
              "reassert_said": False, "err_said": False, "last_phase": None,
              "last_print": None, "last_status": "", "script": script, "phase_key": None, "phase_t0": None}
        try:
            while True:
                try:
                    if proc is not None and getattr(self, "_start_interrupt", None) is proc:
                        self._start_interrupt = None
                        if proc.poll() is None:
                            self._watch_interrupt(proc, logpath, flag, st)
                    rc = proc.poll()
                    # Never depend on a successful progress read to deliver a
                    # confirmed stop. Retry short sharing failures before output.
                    if rc is None and st["abort"] and not st["flag_done"]:
                        self._deliver_abort(flag, st)
                        if 0 < st.get("send_misses", 0) < 4:
                            self.sleep(.05)
                            continue
                    elif rc is not None and st.get("round_retry"):
                        # The current leg may have stopped during the first
                        # failed round write. Block the next leg independently.
                        if self._ensure_round_stop(st["abort_round"]) and st.get("only_round_missing"):
                            st["send_misses"] = 0
                            if os.path.isfile(flag):
                                self._say(self.T("round_ctrl_c_abort", flag=flag, stop=st["abort_round"]))
                    text = self._read(logpath)
                    if st.pop("notice_pending", False) and not text.strip():
                        self._say(self.T("abort_not_started"))
                    if st["abort"] and not st["flag_done"]:
                        stop_pending = (rc == STOP_PENDING_EXIT) or bool(RX_STOP_PENDING.search(text or ""))
                        if stop_pending:
                            st["flag_done"] = True
                            st["keep_shared_flag"] = True
                        elif rc is not None or (not st.get("abort_private") and not st.get("send_misses")
                                                and RX_EXIT.search(text)):
                            st["flag_done"] = True
                            if self._remove_watch_flag(flag, st, final=rc is not None):
                                self._say(self.T("abort_flag_removed"))
                            self._say(self.T("abort_recorder_note"))
                        elif not st["timeout_said"] and self.clock() - st["abort_t"] >= 60:
                            st["timeout_said"] = True
                            if os.path.exists(flag):
                                self._say(self.T("abort_timeout", file=flag))
                    self._capwait_watch_poll(proc, logpath, flag, st, text)     # (menu int7b fix 1) a cancel key
                    self._show_status(text, t0, st, rc)
                    if rc is not None:
                        return rc, st["abort"]
                    if until is not None and not st["abort"] and until(text):
                        return WATCH_EARLY, False
                    interval = .1 if st.get("send_misses") else .5
                    if type(proc) is subprocess.Popen and (st["abort"] or os.path.basename(logpath).startswith("menu_winclose_")):
                        # Wake on exit but still run the normal final poll, log read
                        # and flag cleanup. Keep periodic checks for a slow launcher.
                        try:
                            proc.wait(timeout=interval)
                        except subprocess.TimeoutExpired:
                            pass
                    else:
                        self.sleep(interval)
                except KeyboardInterrupt:
                    if rc is not None:
                        return rc, st["abort"]
                    self._watch_interrupt(proc, logpath, flag, st)
                except Exception as e:
                    # e.g. a failed console write: keep waiting on the process,
                    # the lock stays and the row is written when it ends
                    if not st["err_said"]:
                        st["err_said"] = True
                        self._say(self.T("live_watch_error", err=e))
                    # A confirmed launcher exit is authoritative even if the
                    # final log read, status display or progress callback fails.
                    # An exit= line by itself never grants a release.
                    if rc is not None:
                        return rc, st["abort"]
                    try:
                        self.sleep(.1 if st.get("send_misses") else .5)
                    except KeyboardInterrupt:
                        self._watch_interrupt(proc, logpath, flag, st)
                    except Exception:
                        pass
        finally:
            private = getattr(proc, "_navmenu_cancel_file", None)
            if st["abort"]:
                final_rc = rc if rc is not None else proc.poll()
                if final_rc is not None:
                    try:
                        final_pending = (
                            st.get("keep_shared_flag")
                            or is_stop_pending(final_rc, "")
                            or is_stop_pending(None, self._read(logpath))
                        )
                    except (OSError, KeyboardInterrupt):
                        final_pending = True
                    # A surviving driver may still need this order's private cancel
                    # signal if the shared stop could not be created or was removed.
                    if final_pending and not os.path.isfile(flag):
                        self._mark_abort(flag, st)
                    if st.get("send_misses") and not st.get("write_error_said"):
                        self._say(self.T("abort_flag_failed", err=self._abort_write_error))
                    if private and (not final_pending or os.path.isfile(flag)):
                        self._remove_watch_flag(private, None)
                    if (not final_pending) and (not st["flag_done"] or st.get("retry_removal")):
                        if self._remove_watch_flag(flag, st):
                            self._say(self.T("abort_flag_removed"))

    def _script_info(self, n, ids, kind=""):
        """(menu int6, M11) What the script phase reader needs: the names of the NPCs in order; (menu int7, F / G) the
        kind of script ('mesh': meshgo.sh)."""
        return {"names": [self.npc_name(i) for i in ids] or [n.name], "kind": kind}

    def _show_status(self, text, t0, st, rc=None):
        if text and getattr(self, "_capwait", None) is not None and not self._capwait.get("cancel"):
            # (menu int7b, item 5b) the log of a capture-wait try is written: the walking program (or the script) has
            # started, so navgo.sh's checks passed: the held-back screen now, the wait ends. (fix 1) Not after the
            # owner's cancel: the launcher is being stopped; _capwait_after_watch shows the try after its end
            self._capwait_flush(passed=True)
        if st.get("abort"):
            if not st.get("stop_reported") and RX_STOPPED.search(text):
                st["stop_reported"] = True
            if rc is not None:
                phase = "phase_abort_ended" if st.get("stop_reported") else "phase_abort_no_reply"
                kw = {"code": rc}
            elif st.get("stop_reported"):
                phase, kw = "phase_abort_reported", {}
            elif st["flag_done"]:
                phase, kw = "phase_abort_wrapper", {}
            elif st.get("send_misses"):
                phase, kw = "abort_flag_failed", {"err": self._abort_write_error}
            else:
                phase, kw = "phase_abort_requested", {}
        elif rc not in (None, 0):
            phase, kw = "phase_launcher_error", {"code": rc}
        elif getattr(self, "_wayout_on", False):
            phase, kw = "phase_wayout", {}      # (int6b) the way out of the last stand (h.sh route)
        elif st.get("script"):
            phase, kw = script_phase(text, st["script"].get("names") or [], st["script"].get("kind", ""))
        else:
            phase, kw = run_phase(text)
            if getattr(self, "_plain_on", False) and getattr(self, "_leg", None):
                kw = dict(kw, lead=self.T("phase_leg_lead"))
        secs = int(self.clock() - t0)
        if phase != st.get("phase_key"):
            st["phase_key"], st["phase_t0"] = phase, self.clock()
        # (menu int7, D) the character stands while the walking program works: the seconds since the first stop phase
        # in a row; the log not grown for longer than the phase's limit: the 'no new message' line instead
        now = self.clock()
        if st.get("grow_len") != len(text or ""):
            st["grow_len"], st["grow_t"] = len(text or ""), now
        if phase in STOP_PHASES:
            if st.get("stop_t0") is None:
                st["stop_t0"] = now
            kw = dict(kw, wait=int(now - st["stop_t0"]))
        else:
            st["stop_t0"] = None
        ptxt = self.T(phase, **kw)
        quiet = None
        if phase in STOP_PHASES or phase == "phase_blindgap":
            quiet = QUIET_STOP_S
        elif phase in ("phase_walking", "phase_detour"):
            # (menu int7b, item 1) the leg's walk-pace yards at QUIET_WALK_PACE_S, the rest at QUIET_WALK_YD_S
            yd_all = fnum(kw.get("yd"), 0.0) or 0.0
            yd_walk = min(yd_all, fnum(kw.get("walk_yd"), 0.0) or 0.0)
            quiet = max(QUIET_WALK_MIN_S, (yd_all - yd_walk) / QUIET_WALK_YD_S + yd_walk / QUIET_WALK_PACE_S + 30)
        quiet_on = quiet is not None and now - st["grow_t"] >= quiet
        if quiet_on:
            ptxt = self.T("phase_quiet", n=int(now - st["grow_t"]), what=ptxt)
        if kw.get("lead"):
            ptxt = kw["lead"] + ptxt
        slow_on = phase in SLOW_PHASES and self.clock() - (st.get("phase_t0") or self.clock()) >= SLOW_PHASE_S
        if slow_on:
            ptxt += self.T("phase_slow")
        status = self.T("live_status", secs=secs, phase=ptxt)
        if self.clear:
            if status != st["last_status"]:
                self.out("\r" + self.fit(status, 78))
                st["last_status"] = status
            return
        # no screen control: print on a phase change and every 15 s; (menu int7, D) a change of the seconds inside a
        # line ('waited N s', 'N s without a new message') is no phase change
        shown = (ptxt if not (phase in STOP_PHASES or quiet_on) else
                 (phase, tuple(sorted((k, str(v)) for k, v in kw.items() if k != "wait")), quiet_on, slow_on))
        if shown != st["last_phase"] or st["last_print"] is None or secs - st["last_print"] >= 15:
            self.out(status + "\n")
            st["last_phase"] = shown
            st["last_print"] = secs

    def _mark_abort(self, path, owner=None):
        # The owner requested a stop. A second interrupt can arrive
        # after open but before close, so repeat this idempotent write.
        for _ in range(2):
            try:
                return self._set_flag(path, owner=owner, defer_error=True)
            except KeyboardInterrupt:
                pass
        return os.path.isfile(path)

    def _deliver_abort(self, flag, st):
        """Preserve confirmation even if no signal can be written on this pass."""
        private = st.get("abort_private")
        script = st.get("abort_script")
        self._abort_write_error = "stop file unavailable"
        # The supervisor and the executor must get their respective requests
        # before reporting a write failure to a potentially blocked console.
        private_ok = not private or os.path.isfile(private) or self._mark_abort(private)
        missing = not os.path.isfile(flag)
        shared_ok = not missing or self._mark_abort(flag, st)
        if missing and shared_ok and st.get("sent_once"):
            st["replaced_stop"] = True
        script_ok = not script or os.path.isfile(script)
        if not script_ok:
            if self._set_stop_file(script, defer_error=True):
                self._stop_made = script
                script_ok = True
            else:
                script_ok = os.path.isfile(script)
        round_path = st.get("abort_round")
        st["round_retry"] = bool(round_path and not self._ensure_round_stop(round_path))
        ready = private_ok and shared_ok and script_ok
        if not ready or st["round_retry"]:
            st["only_round_missing"] = ready
            st["send_misses"] = st.get("send_misses", 0) + 1
            if st["send_misses"] == 4 and not st.get("write_error_said"):
                st["write_error_said"] = True
                self._say(self.T("abort_flag_failed", err=self._abort_write_error))
            return
        st["send_misses"] = 0
        if not st.get("sent_once"):
            st["sent_once"] = True
            if round_path:
                self._say(self.T("round_ctrl_c_abort", flag=flag, stop=round_path))
            if script:
                self._say(self.T("abort_script_set"))
            else:
                st["notice_pending"] = True
                self._say(self.T("abort_flag_set_plain") if getattr(self, "_plain_on", False)
                          else self.T("abort_flag_set", file=flag))
        elif st.get("replaced_stop") and not st.get("reassert_said"):
            st["reassert_said"] = True
            self._say(self.T("abort_flag_reasserted", file=flag))

    def _on_ctrl_c(self, proc, logpath, flag, st, confirmed=False):
        # (menu int7b fix 1) confirmed: the owner's cancel key of a held capture-wait try (no question)
        if st["abort"]:
            self._say("")
            self._say(self.T("abort_already"))
            return
        automatic = getattr(self.keys, "auto_abort", False)
        script = st.get("script") and not automatic
        round_path = None
        if automatic and not confirmed:
            round_path = getattr(self, "round_stop_path", None) or os.path.join(self.paths.data, ROUND_STOP_NAME)
        st.update(abort=True, abort_t=self.clock(),
                  abort_round=round_path,
                  abort_private=getattr(proc, "_navmenu_cancel_file", None),
                  abort_script=os.path.join(self.paths.nav, "STOP") if script else None)
        self._owner_stopped = bool(script or getattr(self, "_plain_on", False))
        self._deliver_abort(flag, st)

    @staticmethod
    def _read(path):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return f.read()
        except (OSError, IOError):
            return ""


# ----------------------------------------------------------------- report / verdict text

def verdict_lines(res, T):
    v = res["verdict"]
    key = "verdict_" + v
    head = T(key, word=res["hard_stop"], state=res["sub_state"], reason=res["reason"]) \
        if T.has(key) else T("verdict_other", verdict=v)
    lines = [T("verdict_head", text=head)]
    if res["reason"] and v not in ("visited", "arrived", "cr_ok", "cr_alive"):     # (menu int4) cr_: program words
        lines.append(T("verdict_reason", reason=res["reason"]))
    if v == "dead":
        lines.append(T("verdict_dead_note"))
    det = []
    if res["driver_exit"] != "":
        det.append(T("verdict_exit", rc=res["driver_exit"]))
    if res["seconds"]:
        det.append(T("verdict_secs", secs=res["seconds"]))
    if res["walked_yd"]:
        det.append(T("verdict_yd", yd=res["walked_yd"]))
    if det:
        lines.append("  " + T("list_sep").join(det))
    if not res["complete"]:
        lines.append(T("verdict_incomplete_note"))
    return lines


# ----------------------------------------------------------------- (menu ui6d) plain words for an outcome
# One pair of ui_text.tsv keys per known reason: why_<key>_what (what happened) and why_<key>_do (what the owner can
# do). plain_reason() picks the key from the program's own words; '' = no known reason (the old lines only).
PLAIN_REACHED_VERDICTS = ("arrived", "visited", "silent", "no_dialogue", "editbox", "dryrun", "reached",
                          "cr_ok", "cr_alive", "cr_dryrun")     # (menu int4) the corpse run's good ends
# the walking program's HARD STOP words (navdrive.py HardStop(...)); obstacle_field is decided by plain_reason
PLAIN_HARD_KEYS = {
    "mmcovered": "mmcovered", "walk_mmcovered": "mmcovered", "leg_mmcovered": "mmcovered",
    "off_graph_no_seen_way": "offgraph", "off_graph_start": "offgraph", "pocket": "offgraph",
    "levels_noway": "levels", "levels_stall": "levels", "level_unknown": "levelunknown",
    "wedged": "noroute", "too_many_contacts": "noroute", "overshoot_stuck": "noroute",
    "combat": "combat", "slowcapture": "capture", "hudlost": "hud", "wrongchar": "hud", "charchange": "hud",
    "minimized": "hud", "mmzoom": "mmzoom", "mapchange": "map", "driverlock": "busy",
    # (ui6d fix) exectimeout: the executor was killed after its time limit, keys may still be held (navdrive
    # _run_once); noresult: it returned without its result line: not "nothing was done"
    "water_on_known_ground": "water", "chatfocus": "editbox", "exectimeout": "exechung", "noresult": "exechung",
    # (menu int4) the corpse run's hard stops (navdrive.py Driver.corpserun / ghost_part / cr_accept / cr_hud)
    "rez_needs_a_look": "rezlook", "no_corpse": "crnocorpse", "no_revive_point": "crnoway",
    "corpserun_walk_failed": "crnoway", "noscale": "crnoway", "corpserun_timeout": "crtimeout",
    "no_ghost_route": "crghost", "ghost_far_from_route": "crghost", "ghost_no_mapchange": "crghost",
    "ghost_mapchange_other": "map", "no_rez_offer": "crnorez", "rez_still_dead": "crrez",
    # (menu int6, M10) the walking program's other stop words of today's logs
    "keylost": "keylost", "fallinconsistent": "fallinconsistent", "noportal": "portal", "portal_lost": "portal",
    "edgeahead": "edge", "otherfloor": "otherfloor",
    # (menu int8, F09) the other words of navdrive's hard() / HARD_RESULTS: the character touched water or fell; the hud
    # shows another character; the executor did not do what it was asked (any other executor word comes as 'unexpected
    # result', see plain_reason). None of these keys is in RETRY_RULES or M_OFFER_KEYS: the retry and the m offer stay as
    # they were for these notes (an unlisted key)
    "water": "touchwater", "fall": "fell", "notexpected": "hud", "badroute": "execrefused", "notsent": "execrefused",
    "noprobe": "execrefused", "rule9_skipped": "execrefused", "stall": "execrefused"}
# (menu int8, F02) navtalk_fix7 (probe_result): every reason of a refused label probe starts with this prefix and one of
# these phrases (navdrive.py PROBE_WHY); the three groups of plain words. An unknown phrase after the prefix: probe_other
PROBE_PREFIX = "label probe could not tell: "
PROBE_PHRASE_KEYS = (
    ("a neighbour's label beside his", "probe_neighbour"),
    ("the label on this bearing at this stand is another npc's", "probe_neighbour"),
    ("the click answered another npc", "probe_neighbour"),
    ("his label not in view on his bearing", "probe_unsure"),
    ("no label reading from the executor", "probe_unsure"),
    ("the click made nobody the target", "probe_unsure"),
    ("no answer from the executor", "probe_unsure"),
    ("too far from him for the probe", "probe_stand"),
    ("not at a stand where his label made him the target before", "probe_stand"),
    # (menu int9, I3) the program has not learned his label (or the bearing to it) yet: nothing wrong with the stand
    ("his label never made him the target near here", "probe_unlearned"),
    ("no bearing to him", "probe_unlearned"))
# (menu int9, I1) navdrive.py talk_pocket (navtalk_fix5, talk_no_look): 'stand X,Y not walked to: a pocket of known ground
# (no way from it back to X,Y; N s)', one per stand it left out, each after 'alt <k> stand <j>: ' in the pass's reason (a
# first visit 'target <id> -> unreached <reasons>', a revisit 'NOTICE: ... this pass ended unreached (<reasons>) ...').
# The pass is judged a pocket only when every stand of its reason was left out so (no stand was walked to)
POCKET_PHRASE = "not walked to: a pocket of known ground"
RX_STAND_SEG = re.compile(r"\balt \d+ stand \d+: ")
# (menu int8, F01 / F10) the yards of a stand that was too far: 'nearest known ground N yd away', 'stepsout off at N yd',
# 'interact2 toofar at N yd' (the last one in the text counts)
RX_STOOD_LISTED = re.compile(r"\bstood [\d.]+ yd from the listed position")
RX_STAND_YD = re.compile(r"\b(?:nearest known ground|stepsout off at|interact2 toofar at) ([\d.]+) yd")
# (menu int8, F01) the words of a real route problem: only these give noroute for a pass that did not reach him
RX_ROUTE_WORDS = re.compile(r"noroute|no path|no route|search exhausted|needs exploring|obstacle|wedged|stall|"
                            r"too_many_contacts|overshoot|did not arrive|walk:")
# (menu int8, F11) the why= words of meshgo.sh / seek.sh (3D-map walks) that have their own pair there; checked for a
# MESHGO_END / SEEK_END only (route_talk.sh keeps PLAIN_WHY_KEYS)
PLAIN_MESH_WHY_KEYS = {
    "fall": "flags", "mapchange": "flags", "timeout": "noreport", "noresult": "noreport", "voidahead": "edge",
    "nojump": "noroute", "dropped": "noroute", "underwater": "meshgate", "nofloor": "meshgate", "lowfloor": "meshgate",
    "toofar": "offmesh", "offroute": "offmesh", "missed": "noanswer"}
PLAIN_MESH_WHY_PREFIXES = (("gate_", "meshgate"),)
# (menu int4) HARD STOP words built from a word of the executor (release_<word>, rez_<word>, dialogs_<word>)
PLAIN_HARD_PREFIXES = (("release_", "crrelease"), ("rez_", "crrez"), ("dialogs_", "crrez"))
# (menu int4) the corpse run's end words (judge_log verdict cr_<word>); cr_ok / cr_alive are no failure
PLAIN_CR_VERDICTS = {"cr_refused": "crrefused", "cr_combat": "crcombat"}
# (menu int4) the plain keys of a stop note that a corpse run (its y) clears: the death itself and the corpse run's own
# "a human looks before the resurrection"
DEAD_NOTE_KEYS = ("dead", "rezlook")
# (menu int4, R1c) after the owner cleared a stop note with y at the end of an action: is the same action offered again
# at once? yes = the y says the owner has dealt with it; life = only when a fresh strip read shows the character alive
# (and on the NPC's map); moved = only when a fresh read shows the character at least RETRY_MOVED_YD from where it
# stopped (the stop is bound to that place); strip = only when the strip can be read again (no reader: offered);
# no = a retry at once cannot work. Every key not listed: yes. A fresh read that shows the character dead or on another
# map refuses the retry for every key. NOTES_menu_int4.md has the table with the reasons.
RETRY_RULES = {
    "dead": "life", "map": "life", "rezlook": "life", "crnocorpse": "life", "crnoway": "life", "crtimeout": "life",
    "crghost": "life", "crrelease": "life", "crnorez": "life", "crrez": "life", "crrefused": "life",
    "offgraph": "moved", "levels": "moved", "levelunknown": "moved", "nogo": "moved",
    "nogo_fishing_dock": "moved", "nogo_bank_ropes": "moved", "nogo_canal_water": "moved", "nogo_field": "moved",
    "hud": "strip", "water": "no", "usage": "no",
    # (menu int7, A) blindgap: the owner's y moved the flag and the note after looking at the character; the retry
    # still reads the strip (dead / another map refuse) and runs every check of a start
    "blindgap": "yes"}
# navgo.sh / navgo_wait.sh 'navgo: REFUSED: ...' lines, first match wins
PLAIN_REFUSED_RULES = (
    (re.compile(r"frame aspect "), "aspect"),
    (re.compile(r"frame size unavailable"), "framesize"),
    (re.compile(r"nav_stop\.flag"), "stopfile"),
    (re.compile(r"HUMAN_NEEDED"), "stopnote"),
    (re.compile(r"is moving|REFUSED: speed "), "moving"),
    (re.compile(r"edit box"), "editbox"),
    (re.compile(r"barwatch"), "barwatch"),
    (re.compile(r"capture rate"), "capture"),
    (re.compile(r"REFUSED: map \d+"), "map"),
    (re.compile(r"strip is not readable|character hash"), "hud"),
    (re.compile(r"old recorder"), "busy"))
PLAIN_REFUSED_OTHER = "refusedother"     # (menu int8, F21) a refusal no rule above knows: nothing walked
# the why= word of ROUTE_TALK_END / MESHGO_END / SEEK_END (missed, done, exit: the per-NPC words decide)
PLAIN_WHY_KEYS = {
    "mmcovered": "mmcovered", "walk_mmcovered": "mmcovered", "leg_mmcovered": "mmcovered",
    "plan_gate_water": "plan_gate_water",
    "noroute": "noroute", "noplan": "noroute", "stalled": "noroute", "stall": "noroute",
    "internal_loop": "noroute", "noblock": "noroute", "offroute": "takenover", "notstart": "takenover",
    "toofar": "takenover", "stop": "stopfile", "flags": "flags", "window_open": "window", "barwatch": "barwatch",
    "noexec": "noexec", "nopos": "hud", "timelimit": "timelimit", "notback": "notback", "usage": "usage",
    "stand_far": "stand_far", "combat": "combat", "moving": "moving", "editbox": "editbox",
    # (ui6d fix) end words of today's logs: meshgo notalk / waterahead, chase (through chase_launch.sh)
    # press_nowindow / press_wrongwindow / steps / laps_walked, seek (through seek_launch.sh) loop_walked / line_waited
    "notalk": "noanswer", "press_nowindow": "noanswer", "press_wrongwindow": "wrongwindow", "waterahead": "water",
    "steps": "steps", "laps_walked": "notmet", "loop_walked": "notmet", "line_waited": "notmet", "not_met": "notmet",
    # (menu int4) route_talk.sh v9 (wowhelper_dev/talk6): a leg ended on a word the script does not go on after
    "legstop": "legstop", "jennea_stall": "jennea_stall", "jennea_origin": "jennea_origin",
    "plan_unverified": "plan_unverified",
    # (menu int6, M10) more end words
    "edgeahead": "edge", "keylost": "keylost", "noportal": "portal", "portal_lost": "portal", "otherfloor": "otherfloor",
    "fallinconsistent": "fallinconsistent", "noscale": "noscale"}
# (menu int2) end words that only say "no window came" (meshgo / clickpick notalk, chase press_nowindow): a failed
# per-NPC word that maps (notseen, wrongwindow, blocked, ...) decides first; the noanswer pair only without one
PLAIN_WHY_GENERIC = ("notalk", "press_nowindow")
PLAIN_WHY_PREFIXES = (("stalled_", "noroute"), ("noreplan_", "noroute"), ("leadin_", "noroute"),
                      ("notback_", "notback"), ("plan_", "usage"), ("cleartarget_", "cleartarget"),
                      ("clickpick_", "flags"))
# the per-NPC result words of the scripts ('npc <id>: interact2 result=<word>')
PLAIN_WORD_KEYS = {
    "mmcovered": "mmcovered", "walk_mmcovered": "mmcovered", "leg_mmcovered": "mmcovered",
    "stand_far": "stand_far", "notseen": "notseen", "lostsight": "notseen", "talk_lostsight": "notseen",
    "notpicked": "notseen", "nowindow": "noanswer", "notarget": "notseen", "notmet": "notmet",
    # (ui6d fix) per-NPC words of today's logs (executor interact2, chase, patrol, clickpick)
    "wrongwindow": "wrongwindow", "blocked": "blocked", "noanswer": "noanswer", "notalk": "noanswer",
    "not_met": "notmet", "chatfocus": "editbox", "waterahead": "water", "steps": "steps",
    "combat": "combat", "clickpick_combat": "combat", "walk_water": "water", "water": "water",
    "stopfile": "stopfile", "barwatch": "barwatch", "blindgap": "blindgap", "window_open": "window",
    "clickpick_window_open": "window", "noroute": "noroute", "notstart": "takenover",
    # (menu int6, M10) interact2 toofar = the stand is more than 12 yd from the NPC (the executor's TnIaMaxYd): the
    # stand is too far, nobody took the character over
    "toofar": "stand_far",
    "flags": "flags", "nopos": "hud", "noexec": "noexec",
    # (menu int6, M10) the words that had no pair
    "otherfloor": "otherfloor", "stepsout": "stepsout", "leftover": "leftover", "notsent": "modkeys",
    "noscale": "noscale", "stall": "noroute", "offroute": "takenover", "edgeahead": "edge", "keylost": "keylost",
    "fallinconsistent": "fallinconsistent", "noportal": "portal", "portal_lost": "portal",
    "uiframe": "uiframe", "nothingtosay": "nothingtosay",
    # (menu int4) route_talk.sh v9: after a failed leg the stand talk did not open the window (leg_notarrived); any
    # other leg_<word> is a leg that ended on a word the script stops on (legstop, _plain_word_key)
    "leg_notarrived": "leg_notarrived"}
PLAIN_WORD_ORDER = ("blindgap", "stand_far", "combat", "water", "window", "notseen")
# a no-go area the character stands in at the start: words of the nogo.tsv note -> the place key (why_nogo_<place>)
NOGO_PLACES = (("fishing dock", "fishing_dock"), ("queue rope", "bank_ropes"), ("bank hall", "bank_ropes"),
               ("canal water", "canal_water"), ("obstacle field", "field"))
RX_NOGO_INSIDE = re.compile(r"stands inside the \w+ shape of nogo\.tsv|is inside the obstacle field it just found")
RX_SCRIPT_END = re.compile(r"^.*\b(?:ROUTE_TALK_END|MESHGO_END|SEEK_END) code=", re.M)


def nogo_place(raw):
    """(menu ui6d) None when the obstacle_field words do not say the character stands inside a no-go area; else the
    place key of NOGO_PLACES found in the nogo.tsv note ('' = a place without its own words)."""
    m = RX_NOGO_INSIDE.search(raw or "")
    if not m:
        return None
    low = (raw or "")[m.start():].lower()
    for word, place in NOGO_PLACES:
        if word in low:
            return place
    return ""


# (menu int2) the TARGET level in the walking program's mmzoom words (navdrive.py mmzoom_problem): "Set the minimap
# zoom to level 5 in the game", "... to level 5 or 3 in the game" (5 = outside memory, 3 = inside), the stop case
# "A human sets the minimap zoom to level 5 (outside memory) or level 3 (inside memory)". The words also hold the
# CURRENT level ("the minimap zoom is level 3"), which must not be taken.
RX_MMZOOM_TARGET = re.compile(r"\b[Ss]ets? the minimap zoom to level (\d+)(?: \(outside memory\))?"
                              r"(?: or (?:level )?(\d+))?")


def mmzoom_target(raw):
    """(menu int2) The target levels named in the program's mmzoom words: () when none is found, (n,) for one level,
    (outside, inside) for two; the last such phrase counts."""
    found = RX_MMZOOM_TARGET.findall(raw or "")
    if not found:
        return ()
    a, b = found[-1]
    return (a, b) if b and b != a else (a,)


def _plain_word_key(w):
    w = (w or "").strip()
    if w in PLAIN_WORD_KEYS:
        return PLAIN_WORD_KEYS[w]
    if w.startswith("leg_"):
        return "legstop"            # (menu int4) route_talk.sh v9 result=leg_<word>
    # (menu int6, M10) the stand talk (talk5b): standtalk_notsent = a modifier key was held (nothing pressed); the other
    # standtalk_<word> / approach_<word> / clickpick_<word> as their word, else a generic pair
    if w.startswith("standtalk_"):
        rest = w[len("standtalk_"):]
        return "modkeys" if rest == "notsent" else (_plain_word_key(rest) or "noanswer")
    if w.startswith("approach_"):
        return _plain_word_key(w[len("approach_"):]) or "noanswer"
    if w.startswith("clickpick_"):
        return _plain_word_key(w[len("clickpick_"):]) or "clickpick"
    if w.startswith("walk_"):
        return "water" if "water" in w else "noroute"
    return ""


def _plain_why_key(w):
    w = (w or "").strip()
    if w in PLAIN_WHY_KEYS:
        return PLAIN_WHY_KEYS[w]
    for pre, key in PLAIN_WHY_PREFIXES:
        if w.startswith(pre):
            return key
    if w.startswith("walk_"):
        return "water" if "water" in w else "noroute"
    if w.startswith("talk_") or w.startswith("look_"):
        return _plain_word_key(w.split("_", 1)[1]) or "notseen"
    return ""


def stand_far_yd(raw):
    """(menu int8, F01 / F10) The yards of the last 'nearest known ground N yd' / 'stepsout off at N yd' / 'interact2
    toofar at N yd' in the program's words, as text, or None."""
    found = RX_STAND_YD.findall(raw or "")
    return found[-1] if found else None


def probe_key(low):
    """(menu int8, F02) The plain key of a refused label probe (navtalk_fix7: 'label probe could not tell: <phrase>'), or
    '' when the words hold no such prefix. low: the program's words in lower case."""
    i = low.find(PROBE_PREFIX)
    if i < 0:
        return ""
    rest = low[i + len(PROBE_PREFIX):]
    for phrase, key in PROBE_PHRASE_KEYS:
        if rest.startswith(phrase):
            return key
    return "probe_other"


def stand_pocket_only(low):
    """(menu int9, I1) True when the pass's words (lower case) name a stand left out as a pocket (POCKET_PHRASE) and every
    'alt <k> stand <j>: ' part of them is such a stand (no stand of the pass was walked to or tried otherwise); words
    without any 'alt <k> stand <j>: ' part count when they hold the phrase. Pure."""
    if POCKET_PHRASE not in (low or ""):
        return False
    segs = RX_STAND_SEG.split(low)[1:]
    if not segs:
        return True
    if all(POCKET_PHRASE in s for s in segs[:-1]) and POCKET_PHRASE not in segs[-1] and len(low) >= POCKET_CUT_LEN:
        # (menu int9 fix 1, S2) a runs row / judge_log reason is cut to 200 characters: the last part, cut inside the
        # pocket words (or followed by the row's ' | <note>'), counts as a pocket part when every complete part before
        # it is one
        return pocket_cut_part(segs[-1].split(" | ", 1)[0])
    return all(POCKET_PHRASE in s for s in segs)


# (menu int9 fix 1, S2) a reason this long may be cut (judge_log and the runs row keep 200 characters; a little slack for
# a row read back without its trailing blank)
POCKET_CUT_LEN = 190
RX_POCKET_XY = re.compile(r"-?[0-9.]*(?:,-?[0-9.]*)?")
RX_POCKET_XY_FULL = re.compile(r"-?[0-9.]+,-?[0-9.]+$")


def pocket_cut_part(seg):
    """(menu int9 fix 1, S2) True when seg (lower case) is the start of one pocket part 'stand X,Y not walked to: a
    pocket of known ground' that ends before its end (the cut of a 200-character reason): a start of 'stand ', 'stand '
    and the start of the coordinates, or 'stand X,Y' followed by the start of ' not walked to: a pocket of known ground'.
    Pure."""
    head = "stand "
    if len(seg) <= len(head):
        return head.startswith(seg)
    if not seg.startswith(head):
        return False
    rest = seg[len(head):]
    m = RX_POCKET_XY.match(rest)
    xy, tail = m.group(0), rest[m.end():]
    if not tail:
        return True
    if not RX_POCKET_XY_FULL.match(xy):
        return False
    return (" " + POCKET_PHRASE).startswith(tail)


def _pass_key(v, low):
    """(menu int8, F01 / F10) The plain key of a pass of the walking program that did not reach him: a first visit
    (verdict unreached / failed / needs_demo / wrong_npc_answers / skip, go_failed) or a revisit (verdict revisit_failed,
    or an older row of a silent NPC's pass: failed with 'keeps its state <s>: this pass ended <state>'). Only the words
    and the verdict count (a runs row has no sub_state, and its reason is cut to 200 characters: the rules give the same
    key for the row and for the result screen's full line). '' = no rule fits."""
    pk = probe_key(low)
    if pk:
        return pk           # (F02) the probe's own answer, before the water / not identified / noroute rules
    if "stands on another floor" in low or "ended wrong_floor_suspected" in low:
        # (menu int7c2) a revisit of a visited NPC: the NOTICE 'this pass ended wrong_floor_suspected (he stands on
        # another floor ...)' gives verdict revisit_failed with that reason (live 5513, 2026-11-28)
        return "wrongfloor"
    if stand_pocket_only(low):
        # (menu int9, I1) every stand of the pass was left out as a pocket (live 5513, 2026-11-28): nothing walked
        return "standpocket"
    # A missing connector is decided by the planner, before a connector walk.
    # Include existing history rows. Other failures on the same pass keep their own verdict.
    if "patrol soft-wait: no reachable watch point" in low:
        return "noroute"
    gap = _GAP_REASON.lower()
    if "off_graph:" in low or gap in low:
        reasons = RX_STAND_SEG.split(low)[1:] or [low]
        if all(gap in s or "off_graph: no safe connection" in s or "off_graph: connector legs failed (0 tried)" in s
               for s in reasons):
            return "no_link"
    if "stepsout off at" in low:
        return "stand_far"  # he was the hard target, in view: the stand is too far (14722, 5.7 yd)
    if v == "wrong_npc_answers" or "wrong npc answers" in low:
        return "wrongwindow"
    if v == "skip":
        return "skipped"
    if v == "needs_demo" or "needs_demo" in low:
        return "needsdemo"
    if "level_unknown_goal" in low:
        return "levelsgoal"
    if re.search(r"requested npc window not confirmed at stand [0-9]+ "
                 r"\(selectlabel none \(target [0-9]+, no_match\)\)", low):
        return "label_nomatch"
    if "absent or on another floor" in low or "ended not_found" in low or RX_STOOD_LISTED.search(low):
        return "notseen"    # he was not there where a stand near his position looked (also in a cut row reason)
    if "promise a window" in low or "no window" in low or "nowindow" in low or "ended silent" in low or "ended failed" in low:
        return "noanswer"   # a silent pass without the proof of the hard target, or 'ended failed'
    if "nearest known ground" in low or "interact2 toofar at" in low:
        return "stand_far"
    # the order of the old rules (menu int7c2): toofar, water, not identified
    if "toofar" in low:
        return "takenover"
    if "water" in low:
        return "water"
    if "not seen" in low or "not identified" in low:
        return "notseen"
    if "keeps its state" in low and not RX_ROUTE_WORDS.search(low):
        return "notseen"    # an older row of a silent NPC's pass with no words: he was not found / selected
    if RX_ROUTE_WORDS.search(low):
        return "noroute"
    return ""


def plain_reason(verdict="", word="", raw="", words=()):
    """(menu ui6d) The key of the plain-words pair for one outcome that did not arrive, or '' (no known reason).
    verdict: the walking program's verdict (judge_log), or 'script' for the end of route_talk.sh / meshgo.sh /
    seek.sh; word: the HARD STOP word, or the script's why= word; raw: the program's own words; words: the failed
    per-NPC result words of a script. Pure: reads nothing, writes nothing."""
    v = verdict or ""
    w = (word or "").strip()
    raw = raw or ""
    low = raw.lower()
    if v in PLAIN_REACHED_VERDICTS:
        return ""
    if BLIND_WORD in w or BLIND_WORD in low or BLIND_FLAG_NAME in low:
        return "blindgap"
    if v in ("hard_stop", "dead"):
        if v == "dead" or w == "dead":
            return "dead"
        if w == "obstacle_field":
            pl = nogo_place(raw)
            if pl is None:
                return "noroute"
            return ("nogo_" + pl) if pl else "nogo"
        if w in PLAIN_HARD_KEYS:
            return PLAIN_HARD_KEYS[w]
        for pre, key in PLAIN_HARD_PREFIXES:
            if w.startswith(pre):
                return key          # (menu int4) release_<word>, rez_<word>, dialogs_<word>
        if "unexpected result" in low:
            return "execrefused"    # (menu int8, F09) an executor word navdrive did not know
        return ""
    if v in PLAIN_CR_VERDICTS:
        return PLAIN_CR_VERDICTS[v]     # (menu int4) the corpse run's end words
    if v == "gave_up":
        if "strip unreadable" in low:
            return "hud"
        return "waitgaveup"
    if v == "refused":
        if BLIND_FLAG_NAME in low or "HARD STOP (" in raw:
            return "stopnote"
        for rx, key in PLAIN_REFUSED_RULES:
            if rx.search(raw):
                return key
        return PLAIN_REFUSED_OTHER      # (menu int8, F21)
    if v == "usage":
        return "usage"                  # (menu int8, F10) the start command was wrong
    if v == "nothing":
        return "skipped"                # (menu int8, F10) 'campaign: no target left'
    if v == "stopped":
        if low.startswith("map memory guard:"):
            return "mapmemory"
        if low.startswith(("character moved during planning", "character moved before menu departure")) or (
                low.startswith("minimap scan at ") and "scan and route discarded" in low):
            return "newposition"
        if low.startswith("departure hud expired during the read"):
            return "agedposition"
        return "stopfile"
    if v == "combat":
        return "combat"
    if v in ("not_found", "no_label"):
        if "stepsout off at" in low:
            return "stand_far"          # (menu int8, F01) he was in view: the same key as the revisit form
        return probe_key(low) or "notseen"
    if v == "go_near":
        return "near"               # (menu int6, M09) the go ended near the point, not on it
    if v in ("wrong_floor_suspected", "revisit_wrong_floor_suspected"):
        # (menu int7c, item 5) navtalk_fix5: every stand the program knows is on another floor than the NPC (or the
        # proven spot was reached without its recorded approach): the 3D-map walk is the way (navdrive's own advice)
        return "wrongfloor"
    if v == "revisit_failed":
        # (menu int8, F01) a revisit (NOTICE 'was visited / silent before; this pass ended <state> (<words>)'): judged by
        # its words; noroute only for real route words, no fallback
        return _pass_key(v, low)
    if v in ("go_failed", "unreached", "failed", "needs_demo", "wrong_npc_answers", "skip"):
        k = _pass_key(v, low)
        if k or "keeps its state" in low:
            return k            # (F01) an older row of a silent NPC's pass: no route fallback
        return "noroute"
    if v == "script":
        mw = (PLAIN_MESH_WHY_KEYS.get(w) or next((k for p, k in PLAIN_MESH_WHY_PREFIXES if w.startswith(p)), "")
              if ("MESHGO_END" in raw or "SEEK_END" in raw) else "")
        ks = [_plain_word_key(x) for x in words]
        kw = ""
        for k in PLAIN_WORD_ORDER:
            if k in ks:
                kw = k
                break
        if not kw:
            for k in ks:
                if k:
                    kw = k
                    break
        if "leg_notarrived" in ks and w in ("notback", "missed", "exit", "noexit", ""):
            # (menu int7, I) route_talk.sh v9 (talk6c): a leg that did not arrive ends 'code=5 why=notback' with nothing
            # more pressed or walked; the NPC's own word says it (the way back was never tried)
            return "leg_notarrived"
        if mw and (not kw or ((w in ("toofar", "offroute") or mw == "meshgate")
                              and kw in ("stand_far", "takenover", "noroute"))):
            # (menu int8, F11) a 3D-map / seek end word with its own pair: run_mesh passes result=none as the NPC's word,
            # so the end word decides; 'toofar' / 'offroute' there mean the walk left the 3D route (one answer whatever
            # the NPC's word)
            return mw
        if w in PLAIN_WHY_GENERIC:
            # (menu int2) a generic end word: the failed per-NPC word says more (11827 notseen, 1733 wrongwindow)
            return kw or PLAIN_WHY_KEYS[w]
        k = _plain_why_key(w)
        if k:
            return k
        return kw
    return ""


def full_reason(res, text, stdout_text=""):
    """(menu ui6d) The reason of a judged walk in full: judge_log keeps 200 characters for the row; the screen shows
    the whole line of the log (or of navgo's output) that holds it."""
    r = (res.get("reason") or "").strip()
    if not r:
        return ""
    probe = r[:80]
    for src in (text or "", stdout_text or ""):
        i = src.find(probe)
        if i >= 0:
            j = src.find("\n", i)
            got = src[i:j if j >= 0 else len(src)].rstrip()
            # (menu int8, F22) the reason inside '(...)' of a go line: the line's own closing bracket is not part of it
            while got.endswith(")") and got.count(")") > got.count("("):
                got = got[:-1].rstrip()
            return got
    return r


# (travel, 2026-12-02) the end of a route's script. The tram wrapper (tram_hand/menu_tram_to_ironforge.sh) prints its
# reason line, then 'TRAVEL_END code=<n> why=<word> pos=<x,y> map=<id>' (code 0 arrived, 1 the tram part or a stop file,
# 2 the walk to the tram entrance, 3 refused before anything was sent); the elwynn scripts end with a 'REFUSED: ...' line
# (nothing sent), 'END ARRIVED ...', 'END STOPPED: <step>: <reason>' or 'END the Elwynn walk2 did not arrive'.
RX_TRAVEL_END = re.compile(r"\bTRAVEL_END code=(\d+) why=([A-Za-z_]+) pos=(\S*) map=(\S*)")
RX_TRAVEL_STEP_END = re.compile(r"^(?:\d\d:\d\d:\d\d(?:\.\d+)? )?END (.*)$", re.M)
RX_TRAVEL_REFUSED = re.compile(r"^(?:\d\d:\d\d:\d\d(?:\.\d+)? )?REFUSED: (.*)$", re.M)
RX_TRAVEL_STRIP = re.compile(r"\bmap (\d+) pos (-?\d+\.\d+),(-?\d+\.\d+)")
RX_TRAVEL_XY = re.compile(r"(-?\d+\.\d+),(-?\d+\.\d+)")
RX_BOAT_STAGE = re.compile(r"^BOAT_STAGE stage=(approach|wait|board|ride|disembark|ashore)\r?$", re.M)
BOAT_STOP_KEYS = ("boat_start", "boat_wait", "boat_board", "boat_ride", "boat_exit", "boat_unsafe")
# a step that moved the character before the end line (an executor walk, the driver's go, the tram's boarding / ride)
RX_TRAVEL_MOVED = re.compile(r"walk2 result=|: the driver arrived|\bBOARD sent|\bRIDE moving")
# TRAVEL_END words with a fixed plain key (go_refused / go_failed / tram_stopped are read from the reason line)
TRAVEL_END_KEYS = {"blindflag": "blindgap", "round": "trround", "menulock": "trlock", "badrule": "trrule",
                   "noscript": "trnoscript", "go_far": "trfar", "go_noread": "hud", "stopfile": "stopfile",
                   "tram_noend": "trnoend", "if_start": "trifstart"}
TRAVEL_END_KEYS.update((key, key) for key in BOAT_STOP_KEYS)
# the scripts' 'REFUSED: ...' lines (elwynn_hand/to_goldshire_r28.sh, to_stormwind_r28.sh, the tram wrapper)
TRAVEL_REFUSED_RULES = ((re.compile(r"nav_blind\.flag"), "blindgap"), (re.compile(r"menu round"), "trround"),
                        (re.compile(r"menu_live\.lock|menu walk"), "trlock"))
# the reasons of 'END STOPPED: ...' (the two elwynn scripts, the tram scripts), first match wins
TRAVEL_STOP_RULES = (
    (re.compile(r"blindgap|nav_blind\.flag"), "blindgap"),
    (re.compile(r"barwatch"), "barwatch"),
    (re.compile(r"strip not readable|no world position"), "hud"),
    (re.compile(r"(?:^|\s)hash\b"), "trhash"),
    (re.compile(r"edit box"), "editbox"),
    (re.compile(r"is moving"), "moving"),
    (re.compile(r"NPC window is open"), "window"),
    (re.compile(r"expected 14\d\d\b"), "trneed"),
    (re.compile(r"not on Elwynn Forest"), "tredgeout"),
    (re.compile(r"not on Stormwind|still on 1429"), "tredgein"),
    (re.compile(r"start connector|explore points"), "troffroad"),
    (re.compile(r"no route written|route length|mmscale lines|point count changed"), "trroute"),
    (re.compile(r"driver did not arrive"), "trgo"),
    (re.compile(r"bridge (?:node|head)"), "trbridge"),
    (re.compile(r"minimap|zoom"), "trzoom"),
    (re.compile(r"tram entrance"), "trfar"),
    (re.compile(r"E: car image size unsupported"), "trsize"),
    (re.compile(r"E: (?:car image|cannot classify (?:car|floor) image|capture failed)"), "trimage"),
    (re.compile(r"no new car"), "trnocar"),
    (re.compile(r"Ironforge not reached"), "trnoif"),
    (re.compile(r"Stormwind not reached|different Stormwind endpoint|no Stormwind position|unverified_exit"), "trswexit"),
    (re.compile(r"walk2 did not arrive|unexpected walk2 result"), "trwalk"),
    (re.compile(r"tram station|platform edge|car floor|car did not leave|ride watch|hall side|heading|boarding|"
                r"the target|world Y|nearer|expected 0\b"), "trtram"))
# every plain key a route's result can give that is no key of the walking program (ui_text.tsv why_<key>_what / _do)
TRAVEL_KEYS = ("trneed", "trround", "trlock", "trrule", "trnoscript", "trgo", "trfar", "tredgeout", "tredgein",
               "troffroad", "trroute", "trbridge", "trzoom", "trsize", "trimage", "trnocar", "trnoif", "trtram", "trwalk", "trhash", "trnoend",
               "trifstart", "trifnocar", "trswexit") + BOAT_STOP_KEYS


def verify_boat_end(end, text, rc, aborted):
    """A map change happens at sea. Accept only the ferry's explicit onshore receipt."""
    last = (text or "").rstrip().split("\n")[-1]
    marker = RX_TRAVEL_END.fullmatch(last)
    if marker and rc == int(marker[1]):
        if end["kind"] != "arrived":
            # Fields in the final receipt supersede earlier HUD reads during a crossing.
            end["map"] = int(marker[4]) if marker[4].isdigit() else None
            end["pos"] = marker[3] if _xy(marker[3]) else ""
            return
        from darkshore_trip import at_exit
        stages = RX_BOAT_STAGE.findall(text)
        if (not aborted and stages and stages[-1] == "ashore" and marker[4] == "1439"
                and at_exit(1439, marker[3])):
            return
    end.update(kind="stopped", key="boat_exit", why="unverified_exit", map=None, pos="")


def travel_stop_key(reason):
    """(travel) The plain key of the reason words of an 'END STOPPED: ...' line (TRAVEL_STOP_RULES), '' when none fits."""
    for rx, key in TRAVEL_STOP_RULES:
        if rx.search(reason or ""):
            return key
    return ""


def parse_travel_end(text, rc=None):
    """(travel) The end of a route's script, from the menu's log of it (its output between the 'start' and 'exit=' lines
    of TRAVEL_WRAP). Returns {'kind': 'arrived' | 'refused' (the character did not move) | 'stopped', 'key': the plain
    key of a refusal or stop ('' when arrived), 'why': the end word, 'code': TRAVEL_END's code (None without one), 'pos':
    'x,y' of the last position the script saw ('' unknown), 'map': its map (None unknown), 'raw': the line that says why
    (the end line, or the wrapper's reason line before TRAVEL_END), 'before': lines for the raw part after it}. rc: the
    script's exit code (9 without an end line: its files are missing, nothing was sent). Pure."""
    text = text or ""
    body = [ln.rstrip() for ln in text.split("\n") if ln.strip() and not RX_EXIT.match(ln)
            and not ln.startswith("start ")]
    res = {"kind": "stopped", "key": "unknown", "why": "", "code": None, "pos": "", "map": None, "raw": "",
           "before": []}
    ms = list(RX_TRAVEL_STRIP.finditer(text))
    if ms:
        res["map"], res["pos"] = int(ms[-1].group(1)), "%s,%s" % (ms[-1].group(2), ms[-1].group(3))
    idx = [i for i, ln in enumerate(body) if RX_TRAVEL_END.search(ln)]
    if idx:
        i = idx[-1]
        m = RX_TRAVEL_END.search(body[i])
        code, why = int(m.group(1)), m.group(2)
        detail = body[i - 1] if i > 0 else ""
        res.update(code=code, why=why, raw=detail or body[i], before=[body[i]] if detail else [])
        if _xy(m.group(3)) is not None:
            res["pos"] = m.group(3)
        if m.group(4).isdigit():
            res["map"] = int(m.group(4))
        # A map-zero platform has no zone coordinate. Never show a city
        # position or a (0,0) placeholder when the final world read failed.
        if why == "tram_stopped" and (m.group(4) == "0" or m.group(4) in ("-", "unknown")):
            if _xy(m.group(3)) in (None, (0.0, 0.0)):
                res["pos"] = ""
            if m.group(4) != "0":
                res.update(map=None, pos="")
        if code == 0 and why == "arrived":
            res.update(kind="arrived", key="")
            return res
        res["kind"] = "refused" if (code == 3 or why == "go_refused") else "stopped"
        if why in TRAVEL_END_KEYS:
            res["key"] = TRAVEL_END_KEYS[why]
        elif why == "go_refused":
            res["key"] = plain_reason("refused", "", detail) or PLAIN_REFUSED_OTHER
        elif why == "go_failed":
            mh = RX_HARD.search(detail)
            res["key"] = (plain_reason("hard_stop", mh.group(1), detail) if mh else
                          plain_reason("go_failed", "", detail)) or "trgo"
        elif why == "tram_stopped":
            res["key"] = travel_stop_key(detail) or "trtram"
        return res
    me = list(RX_TRAVEL_STEP_END.finditer(text))
    if me:
        mm = me[-1]
        b = mm.group(1).strip()
        res["raw"] = mm.group(0).strip()
        if b.startswith("ARRIVED"):
            res.update(kind="arrived", key="", why="arrived")
            mx = RX_TRAVEL_XY.search(b)
            if mx:
                res["pos"] = "%s,%s" % (mx.group(1), mx.group(2))
            return res
        if b.startswith("STOPPED:"):
            key = travel_stop_key(b[len("STOPPED:"):]) or "unknown"
            moved = RX_TRAVEL_MOVED.search(text, 0, mm.start()) is not None
            res.update(why="stopped", key=key, kind="stopped" if (moved or key == "trgo") else "refused")
            return res
        res.update(why="notarrived" if "did not arrive" in b else "end",
                   key="trwalk" if "did not arrive" in b else "unknown", kind="stopped")
        return res
    mr = list(RX_TRAVEL_REFUSED.finditer(text))
    if mr:
        line = mr[-1].group(0).strip()
        res.update(kind="refused", why="refused", raw=line,
                   key=next((k for rx, k in TRAVEL_REFUSED_RULES if rx.search(line)), PLAIN_REFUSED_OTHER))
        return res
    res["raw"] = body[-1] if body else ""
    if rc == 9:
        res.update(kind="refused", why="noscript", key="trnoscript")     # cd failed / an executor missing: exit 9
    else:
        res.update(kind="stopped", why="noend", key="trnoend")
    return res


RAW_SHORT_MAX = 4          # (menu int7, C) screen lines under 'the program's own words' on a result screen
RAW_FIRST_MAX = 2          # of them, the first sentence of the stop words at most
PLACE_NPC_YD = 5.0         # (menu int7, G) 'next to <NPC>' within this many yards of the NPC's position
RX_RESULT_TAIL = re.compile(r"\s*\|\s*result line:.*$", re.S)


def capture_refused_rate(raw):
    """(menu int7b, item 5b) The pictures a second of navgo's refusal 'capture rate captures=12 (11.7/s)' (11.7), or None
    when the words hold no number."""
    m = RX_CAPTURES.search(raw or "")
    return fnum(m.group(1)) if m else None


def rate_text(rate):
    """(menu int7b, item 5b) 11.7 -> '11.7', 12.0 -> '12'; None or a negative value -> '?'."""
    if rate is None or rate < 0:
        return "?"
    return ("%.1f" % rate).rstrip("0").rstrip(".")


def raw_first_sentence(raw):
    """(menu int7, C) The first sentence of a stop text: the first line, its ' | result line: ...' tail cut, up to the
    first '.' that ends a word (followed by a space or the end)."""
    s = ((raw or "").strip().splitlines() or [""])[0]
    s = RX_RESULT_TAIL.sub("", s).strip()
    m = re.search(r"\.(?=\s|$)", s)
    return s[:m.end()] if m else s


def script_raw(text):
    """(menu ui6d) The words of a script's end: the line before its END line and the END line (else its last
    line)."""
    lines = [ln.rstrip() for ln in (text or "").splitlines() if ln.strip()]
    for k in range(len(lines) - 1, -1, -1):
        if RX_SCRIPT_END.match(lines[k]):
            return "\n".join(lines[max(0, k - 1):k + 1])
    return lines[-1] if lines else ""


def wrap_cells(s, width, amb_wide=False):
    """(menu ui6d) s as lines of at most `width` display cells (a long line is broken at a space when one stands in
    its last two thirds, else between two characters); no visible character is dropped."""
    width = max(10, int(width))
    out = []
    for para in (s or "").splitlines() or [""]:
        cur = ""
        for ch in para:
            if cell_width(cur + ch, amb_wide) <= width:
                cur += ch
                continue
            cut = cur.rfind(" ")
            if cut >= len(cur) // 3 and cut > 0:
                out.append(cur[:cut])
                cur = cur[cut + 1:] + ch
            else:
                out.append(cur)
                cur = ch
        out.append(cur)
    return out


def move_stop_note(src, logs_dir, stamp):
    """(menu ui6d) Move the walking program's stop note to <logs>/HUMAN_NEEDED_<stamp>_cleared_by_owner.txt: read
    it, write the copy (a new file, never over another), read the copy back and compare byte for byte, read the
    original again (unchanged), and only then remove the original. Returns (True, dest, '') or (False, dest or '',
    why); on any failure the original stays."""
    try:
        with open(src, "rb") as f:
            data = f.read()
    except OSError as e:
        return False, "", "the note cannot be read: %s" % e
    base = os.path.join(logs_dir, "HUMAN_NEEDED_%s_cleared_by_owner" % stamp)
    dest = base + ".txt"
    k = 2
    while os.path.exists(dest):
        dest = "%s_%d.txt" % (base, k)
        k += 1
    try:
        os.makedirs(logs_dir, exist_ok=True)
        with open(dest, "xb") as f:
            f.write(data)
        with open(dest, "rb") as f:
            back = f.read()
    except OSError as e:
        return False, dest, "the copy could not be written: %s" % e
    if back != data:
        return False, dest, "the copy is not the same as the note"
    try:
        with open(src, "rb") as f:
            now = f.read()
    except OSError as e:
        return False, dest, "the note cannot be read again: %s" % e
    if now != data:
        return False, dest, "the note changed while it was copied"
    try:
        os.remove(src)
    except OSError as e:
        return False, dest, "the copy is made, but the note could not be removed: %s" % e
    return True, dest, ""


def by_time(rows):
    """Rows in the order their walks ended: a stable sort on t_end (else
    t_start). Rows written at the end of each walk are already in this
    order, so only rows appended later (--batch-record) move."""
    return sorted(rows, key=lambda r: r.get("t_end") or r.get("t_start") or "")


def _parse_time(s):
    try:
        return datetime.datetime.strptime((s or "").strip(), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def rejudge_candidate(r):
    """A runs row written before the menu judged a silent revisit as reached:
    verdict revisit_failed with the NOTICE's reason (it starts with '(')."""
    return (r.get("verdict", "") == "revisit_failed" and r.get("reason", "").startswith("(")
            and (r.get("action", "") or "visit") == "visit" and bool(r.get("log_name", "").strip()))


def rejudge_rows(rows, logs_dir, cache=None):
    """Rows of a runs file with every rejudge_candidate re-read from its log
    (log_name in logs_dir): when the log still exists, is the log of that row
    (its start line lies between the row's t_start minus 2 minutes and its
    t_end plus 1 minute; a batch row's t_start is the log's start) and
    find_target_result now gives that NPC 'silent' (a NOTICE ... ended silent
    on the hard target), the row comes back as a copy with verdict silent,
    'rejudged' set to 'log' and the new reason; a candidate whose log is gone
    comes back unchanged with 'rejudged' set to 'nolog'. Other rows come back
    as they are. The runs file is not rewritten. cache: a dict path -> log
    text (None when unreadable), shared between calls."""
    if not logs_dir:
        return list(rows)
    cache = {} if cache is None else cache
    out = []
    for r in rows:
        if not rejudge_candidate(r):
            out.append(r)
            continue
        p = os.path.join(logs_dir, os.path.basename(r["log_name"].strip()))
        if p not in cache:
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as f:
                    cache[p] = f.read()
            except (OSError, IOError):
                cache[p] = None
        text = cache[p]
        if text is None:
            out.append(dict(r, rejudged="nolog"))
            continue
        ms = RX_START.search(text)
        t_log = _parse_time(ms.group(1)) if ms else None
        t0 = _parse_time(r.get("t_start", ""))
        t1 = _parse_time(r.get("t_end", "")) or t0
        td = datetime.timedelta
        if (t_log is None or t0 is None
                or not (t0 - td(seconds=120) <= t_log <= t1 + td(seconds=60))):
            out.append(r)       # another log of the same name: not this row's walk
            continue
        tr = find_target_result(text, r.get("npc_id", "").strip())
        if tr is not None and tr["verdict"] == "silent" and tr["sub_state"] == "revisit_silent":
            out.append(dict(r, verdict="silent", rejudged="log", reason=tr["reason"]))
        else:
            out.append(r)
    return out


def walked_rows(rows):
    """The rows of walks that walked, in time order: starts that never walked
    (refused, gave up, no log, usage, an incomplete run that walked 0 yd) are
    left out."""
    walked = []
    for r in by_time(rows):
        v = r.get("verdict", "")
        if v in NO_WALK_VERDICTS or not v.strip():
            continue        # (menu int8, F18) a row without a verdict (half written) is no walk
        if v == "incomplete" and not r.get("hard_stop") and r.get("walked_yd", "") in ("", "0"):
            continue
        walked.append(r)
    return walked


def two_clean(rows, logs_dir=None, cache=None):
    """rows: menu_runs rows of one NPC, put in time order here (by_time: a
    --batch-record row may be appended after rows of later walks). The rule: the last two
    visit runs both reached the NPC, and no run of any action for that NPC
    from the first of those two on had a hard stop. Starts that never walked
    (refused, gave up, no log, usage, an incomplete run that walked 0 yd) are
    left out. 'editbox' counts as reached (to be ruled by the account owner).
    With logs_dir, a revisit_failed row of a silent revisit is re-read from
    its log first (rejudge_rows) and counts as reached."""
    if logs_dir:
        rows = rejudge_rows(rows, logs_dir, cache)
    walked = walked_rows(rows)
    idx = [i for i, r in enumerate(walked) if r.get("action") == "visit"]
    if len(idx) < 2:
        return False
    for i in idx[-2:]:
        if walked[i].get("verdict") not in REACHED_VERDICTS:
            return False
    for r in walked[idx[-2]:]:
        if r.get("hard_stop"):
            return False
    return True


# (menu ui2) the open_bucket groups that report_lines' line report_tally_menu_goal (the menu walks there today)
# counts: the program's own reach and the verified replays (walk = reached + ver there)
MENU_WALK_BUCKETS = ("reached", "ver")


def report_runs(runs_path, logs_dir=None):
    """(menu ui2) The runs rows as report_lines reads them (rejudged with logs_dir, moved here unchanged) and
    the same rows by (map id, npc id) in file order: (runs, by)."""
    runs = read_tsv(runs_path) if os.path.exists(runs_path) else []
    runs = rejudge_rows(runs, logs_dir, {})
    by = {}
    for r in runs:
        by.setdefault((r.get("map_id", ""), r.get("npc_id", "")), []).append(r)
    return runs, by


def open_class(data, n, cls):
    """(menu ui2) report_lines' notion of open, moved here unchanged: 'open', or the tally key of a not-open NPC
    ('blocked', 'other' = not listed / no data / unknown, 'held')."""
    if cls not in STARTABLE_CLASSES:
        return "blocked" if cls == "blocked" else "other"
    if data.held(n):
        return "held"
    return "open"


def open_bucket(data, n, cls, rr):
    """(menu ui2) report_lines' group of one open NPC, moved here unchanged: (bucket, mesh_ok, seek_ok).
    bucket: 'reached' (the program's own), 'ver' / 'unv' / 'hnr' (the three hand groups), 'mesh' (3D map only),
    'tried' or 'never'; each NPC in one group, in this order. rr: its runs rows in time order (by_time)."""
    visits = [r for r in walked_rows(rr) if r.get("action", "") == "visit"]
    hands = [r for r in rr if r.get("action", "") == "hand"]
    replays = [r for r in rr if r.get("action", "") == HAND_ROUTE_ACTION]
    # (menu b7) the 3D map results: mesh_route rows and seek rows (action S / --seek-round)
    mesh_ok = any(r.get("action", "") in MESH_ACTIONS and r.get("verdict", "") == HAND_VERDICT_REACHED
                  for r in rr)
    seek_ok = any(r.get("action", "") == SEEK_ACTION and r.get("verdict", "") == HAND_VERDICT_REACHED
                  for r in rr)
    # (menu b7) a hand route that meshgo.sh registered itself after a 3D map route reached him is that
    # route's result, not a hand result (the reviewer's note on b6)
    mesh_route_only = mesh_ok and (data.hand_route(n) or {}).get("note", "").startswith(MESHGO_ROUTE_NOTE)
    if any(r.get("verdict", "") in REACHED_VERDICTS for r in visits) and not (
            data.hand_route(n) and cls != "reached"):
        # (menu b5 review) with a hand route, the program counts only when targets.tsv says reached
        # too (MenuData.route_first: the detail page and --hand-round use the same rule)
        b = "reached"
    elif any(r.get("verdict", "") == HAND_VERDICT_REACHED for r in replays):
        # (menu b5) a replay of its route from the menu reached him: the menu walks there
        b = "ver"
    elif data.hand_route(n) and not mesh_route_only:
        # (menu b5) a route file exists (reached once by hand), the replay is not verified yet
        b = "unv"
    elif any(r.get("verdict", "") == HAND_VERDICT_REACHED
             and not (mesh_ok and MESHGO_HAND_NOTE in r.get("reason", "")) for r in hands):
        # (menu b3) reached by hand only, no route in hand_routes.tsv; (menu b7) a 'hand' row that
        # meshgo.sh wrote itself (--hand-record, note "meshgo ...") is the 3D map route's result
        b = "hnr"
    elif mesh_ok:
        # (menu b6) reached on the 3D map only (once per NPC: after the program and the hand groups)
        b = "mesh"
    elif visits:
        b = "tried"
    else:
        b = "never"
    return b, mesh_ok, seek_ok


def menu_walk_ids(data, runs_path, logs_dir=None):
    """(menu ui2) {map id: (open ids, walkable ids)} for the menu's list counts, by report_lines' own rules:
    open = open_class 'open'; walkable = open and open_bucket in MENU_WALK_BUCKETS (the line
    report_tally_menu_goal). Same runs file and rejudging as report_lines (report_runs). (menu ui5) The loop
    is menu_walk_state's: the list rows' status words and these counts come from one place."""
    return dict((m, (v[0], v[1])) for m, v in menu_walk_state(data, runs_path, logs_dir).items())


# (menu ui5) the runs actions whose rows are tries to reach the NPC himself ('go' and 'transfer' walk to a point)
MENU_TRY_ACTIONS = ("visit", "hand", HAND_ROUTE_ACTION, MESH_ROUTE_ACTION, SEEK_ACTION)


def try_reached(r):
    """(menu ui5) True when a runs row reached the NPC: a visit by REACHED_VERDICTS, the other actions of
    MENU_TRY_ACTIONS by HAND_VERDICT_REACHED."""
    v = r.get("verdict", "")
    return v in REACHED_VERDICTS if r.get("action", "") == "visit" else v == HAND_VERDICT_REACHED


def row_window(r):
    """(stay_window, A1) True when a runs row that reached the NPC opened his window: a visit with verdict visited; a
    hand_route / mesh_route / seek row whose reason holds result=window (the scripts' per-NPC word)."""
    if r.get("action", "") == "visit":
        return r.get("verdict", "") == "visited"
    return bool(RX_RESULT_WINDOW.search(r.get("reason", "") or ""))


def menu_walk_state(data, runs_path, logs_dir=None, extra=None):
    """(menu ui5) {map id: (open ids, walkable ids, info)}. open / walkable: menu_walk_ids' sets (this is its
    loop). info {npc id: {...}} for every NPC of the map: 'bucket' = open_bucket's group ('' when not open),
    'fail' = the last runs row of a try (MENU_TRY_ACTIONS, a walk that walked: walked_rows) that did not reach
    him, or None; 'nfail' = how many such rows; 'reached_t' = t_end of the last try that reached him, or ''.
    (menu int8, F08) extra: rows not written yet (a walk whose result was shown while its walking program finishes),
    counted as if they were in the runs file."""
    runs, by = report_runs(runs_path, logs_dir)
    for r in extra or ():
        by.setdefault((str(r.get("map_id", "")), str(r.get("npc_id", ""))), []).append(r)
    out = {}
    for m in data.enabled:
        op, wk, info = set(), set(), {}
        for n in data.npcs.get(m, []):
            rr = by_time(by.get((str(m), n.npc_id), []))
            tries = [r for r in walked_rows(rr) if r.get("action", "") in MENU_TRY_ACTIONS]
            fails = [r for r in tries if not try_reached(r)]
            got = [(r.get("t_end", "") or r.get("t_start", "")) for r in tries if try_reached(r)]
            cls = data.reach(n)[0]
            b = ""
            if open_class(data, n, cls) == "open":
                op.add(n.npc_id)
                b = open_bucket(data, n, cls, rr)[0]
                if b in MENU_WALK_BUCKETS:
                    wk.add(n.npc_id)
            info[n.npc_id] = {"bucket": b, "fail": fails[-1] if fails else None, "nfail": len(fails),
                              "reached_t": max(got) if got else "",
                              # (menu int6, M12 / M13 / M15) the tries in time order and every row of this NPC (the
                              # sets above and every round's choice are unchanged)
                              "tries": tries, "rows": rr}
        out[m] = (op, wk, info)
    return out


def menu_status_walk(data, T, runs_path, logs_dir=None, menu=None, paths=None):
    """(menu int8, F04) {map id: set of the open NPC ids whose list status word is 'walkable'} (Menu.status: the
    function of the list rows, the district counts and the report page), for --report's line report_tally_menu_goal.
    menu: a Menu to use (its clock and paths), else one without keys or launcher is made here (nothing is started:
    Menu.status reads files only)."""
    if menu is None:
        if paths is None:
            # the wowhelper folder of the data folder (<wowhelper>/data/npcmenu): the route files' times of the list
            wh = os.path.dirname(os.path.dirname(os.path.abspath(data.data_dir)))
            paths = Paths(wowhelper=wh, data=data.data_dir, nav=data.nav_dir, logs=logs_dir)
        menu = Menu(data, T, NullKeys(), out=lambda s: None, paths=paths)
    ws = menu_walk_state(data, runs_path, logs_dir)
    out = {}
    for m in data.enabled:
        op = ws.get(m, (set(), set()))[0]
        out[m] = set(n.npc_id for n in data.npcs.get(m, [])
                     if n.npc_id in op and menu.status(n, ws)[0] == "status_ok")
    return out


def report_lines(data, T, runs_path, amb=False, logs_dir=None, menu=None, paths=None):
    """The --report lines: per NPC the last results and the two-clean rule,
    the summary, and a tally over all open NPCs of each city (open: a class
    a walk may start from and not held back). With logs_dir, rows written as
    revisit_failed for a silent revisit are re-read from their logs
    (rejudge_rows) and counted as reached; a line says so (the runs file is
    not rewritten). (menu int8, F04) The menu-goal line counts the list's own word
    'walkable' (menu_status_walk; menu / paths: as there); the old count (reached
    at least once, or a verified replay) has its own line."""
    lines = [T("report_title", file=runs_path)]
    if getattr(data, "targets_bad", None):
        lines.append(T("targets_bad", file="targets.tsv"))     # (menu int8, F18) not 'no walking data'
    runs, by = report_runs(runs_path, logs_dir)
    status_walk = menu_status_walk(data, T, runs_path, logs_dir, menu=menu, paths=paths)
    rejudged = [r for r in runs if r.get("rejudged") == "log"]
    nolog = [r for r in runs if r.get("rejudged") == "nolog"]
    total_reach, total_ok = 0, 0
    tallies = []
    for m in data.enabled:
        npcs = data.npcs.get(m, [])
        lines.append(T("report_map", city=data.map_name(m)))
        rows_out = []
        tl = {"open": 0, "reached": 0, "tried": 0, "never": 0, "blocked": 0, "held": 0,
              "other": 0, "tried_ids": [], "hand": 0, "hand_ids": [],
              # (menu b5) hand: verified replays (ver), routes not yet verified (unv), reached by hand
              # without a route in hand_routes.tsv (hnr)
              "ver_ids": [], "unv_ids": [], "hnr_ids": [],
              # (menu b6) every open NPC a 3D map route reached (mesh_ids), those counted for the goal by it alone
              "mesh": 0, "mesh_ids": [], "mesh_only_ids": [],
              # (menu b7) the NPCs not reached yet (tried or never), those a seek reached, the absent ones (notes)
              "left_ids": [], "seek_ids": [], "absent_ids": [], "absent_open": [],
              # (menu b8) the not-runnable NPCs (npc_notes.tsv absent / timed): (id, state), all and the open ones
              "notrun": [], "notrun_open": []}
        for n in npcs:
            cls, trow = data.reach(n)
            rr = by_time(by.get((str(m), n.npc_id), []))
            if cls == "reached":
                total_reach += 1
            ok = two_clean(rr)
            if cls == "reached" and ok:
                total_ok += 1
            absent = data.note_state(n) == NOTE_ABSENT
            if absent:
                tl["absent_ids"].append(n.npc_id)
            nrr = data.not_runnable(n)
            if nrr:
                tl["notrun"].append((n.npc_id, nrr["state"]))
            oc = open_class(data, n, cls)
            if oc != "open":
                tl[oc] += 1
            else:
                tl["open"] += 1
                if absent:
                    tl["absent_open"].append(n.npc_id)
                if nrr:
                    tl["notrun_open"].append(n.npc_id)
                # (menu ui2) the group rule moved to open_bucket (unchanged), so the menu's lists count with it too
                b, mesh_ok, seek_ok = open_bucket(data, n, cls, rr)
                if mesh_ok:
                    tl["mesh_ids"].append(n.npc_id)
                if seek_ok:
                    tl["seek_ids"].append(n.npc_id)
                if b == "reached":
                    tl["reached"] += 1
                elif b in ("ver", "unv", "hnr"):
                    tl["hand"] += 1
                    tl[b + "_ids"].append(n.npc_id)
                elif b == "mesh":
                    tl["mesh"] += 1
                    tl["mesh_only_ids"].append(n.npc_id)
                elif b == "tried":
                    tl["tried"] += 1
                    tl["tried_ids"].append(n.npc_id)
                    tl["left_ids"].append(n.npc_id)
                else:
                    tl["never"] += 1
                    tl["left_ids"].append(n.npc_id)
            if not rr and cls != "reached":
                continue
            last = [r.get("verdict", "") + ("*" if r.get("rejudged") == "log" else "")
                    + ("(" + r["hard_stop"] + ")" if r.get("hard_stop") else "")
                    for r in reversed(rr[-3:])]
            rows_out.append((n, cls, last, ok))
        tallies.append((m, tl))
        rows_out.sort(key=lambda t: (CLASS_ORDER.get(t[1], 9), t[0].name))
        for n, cls, last, ok in rows_out:
            # (b8 fix, review should-fix) a not-runnable NPC (npc_notes.tsv absent / timed) gets the list's text tag
            # at the END of its row; every other row stays byte for byte as before
            lines.append(("  %s %s %s %s %s" + ("  " + T("notrun_tag") if data.not_runnable(n) else "")) % (
                n.npc_id.rjust(6), fit(n.name, 18, amb),
                fit(T("mark_hand_verified") if data.hand_verified(n) and cls != "reached"
                    else T("mark_hand") if data.hand_only(n)
                    else T("mark_mesh") if data.mesh_verified(n) and cls != "reached"
                    else T("mark_" + cls), 12, amb),
                fit(", ".join(last) if last else T("report_norun"), 34, amb),
                T("report_ok") if ok else T("report_notyet")))
    if rejudged:
        ids = sorted(set(r.get("npc_id", "") for r in rejudged), key=lambda x: (len(x), x))
        lines.append(T("report_rejudged", rows=len(rejudged), ids=", ".join(ids)))
    if nolog:
        ids = sorted(set(r.get("npc_id", "") for r in nolog), key=lambda x: (len(x), x))
        lines.append(T("report_rejudge_nolog", rows=len(nolog), ids=", ".join(ids)))
    lines.append(T("report_summary", reach=total_reach, ok=total_ok))
    lines.append(T("report_stable") if total_reach and total_ok == total_reach
                 else T("report_not_stable"))
    lines.append(T("report_note"))
    for m, tl in tallies:
        lines.append(T("report_tally_title", city=data.map_name(m), open=tl["open"]))
        lines.append(T("report_tally_counts", reached=tl["reached"], tried=tl["tried"],
                       never=tl["never"]))
        # (menu b5) the three hand groups
        # (b8 fix, review should-fix) the ids of not-runnable NPCs carry the text tag (id + notrun_tag) in every id
        # line of the tally; counts are unchanged
        nr_ids = set(i for i, st in tl["notrun"])

        def nrl(ids):
            return [i + T("notrun_tag") if i in nr_ids else i for i in ids]
        for key, k in (("ver_ids", "report_tally_hand_verified"), ("unv_ids", "report_tally_hand_unverified"),
                       ("hnr_ids", "report_tally_hand_noroute")):
            if tl[key]:
                lines.append(T(k, n=len(tl[key]), ids=", ".join(nrl(tl[key]))))
        if tl["tried_ids"]:
            ids = nrl(tl["tried_ids"])
            more = len(ids) - REPORT_TALLY_IDS
            lines.append(T("report_tally_tried_ids", ids=", ".join(ids[:REPORT_TALLY_IDS])
                           + (T("report_tally_more", n=more) if more > 0 else "")))
        lines.append(T("report_tally_notopen", blocked=tl["blocked"], held=tl["held"],
                       other=tl["other"]))
        if tl["mesh_ids"]:
            # (menu b6) the NPCs reached on the 3D map, apart; 'only' = counted for the goal by the 3D map alone
            lines.append(T("report_tally_mesh", n=len(tl["mesh_ids"]), only=tl["mesh"], ids=", ".join(nrl(tl["mesh_ids"]))))
        if tl["seek_ids"]:
            # (menu b7) of those, the ones a seek (action S) met; already counted in the line above
            lines.append(T("report_tally_seek", n=len(tl["seek_ids"]), ids=", ".join(nrl(tl["seek_ids"]))))
        left = tl["open"] - tl["reached"] - tl["hand"] - tl["mesh"]
        if not tl["mesh_ids"]:
            # no 3D map row yet: the b5 line, word for word
            lines.append(T("report_tally_goal_done", prog=tl["reached"], hand=tl["hand"]) if tl["open"] and left == 0
                         else T("report_tally_goal_left", left=left, prog=tl["reached"], hand=tl["hand"]))
        else:
            # (menu b6) program + hand route + 3D map, each NPC once
            lines.append(T("report_tally_goal_done_mesh", prog=tl["reached"], hand=tl["hand"], mesh=tl["mesh"])
                         if tl["open"] and left == 0 else
                         T("report_tally_goal_left_mesh", left=left, prog=tl["reached"], hand=tl["hand"],
                           mesh=tl["mesh"]))
        if tl["notrun"]:
            # (menu b7) next to the strict line above (unchanged, it counts them): the same count without the NPCs
            # npc_notes.tsv marks absent (checked by picture, not on this server); the owner decides which is the goal
            # (menu b8) generalised: without every not-runnable NPC (absent, timed), listed by state; when all of them
            # are absent the line is the b7 line word for word
            nr_left = [i for i in tl["notrun_open"] if i in tl["left_ids"]]
            nr_open = tl["open"] - len(tl["notrun_open"])
            if all(st == NOTE_ABSENT for i, st in tl["notrun"]):
                lines.append(T("report_tally_goal_absent", n=len(tl["notrun"]),
                               ids=", ".join(i for i, st in tl["notrun"]), open=nr_open, left=left - len(nr_left)))
            else:
                parts = []
                for st in list(NOTRUN_STATES) + sorted(set(s2 for i, s2 in tl["notrun"]) - set(NOTRUN_STATES)):
                    ids = [i for i, s2 in tl["notrun"] if s2 == st]
                    if ids:
                        k = "note_state_" + st
                        parts.append(T("report_notrun_part", state=T(k) if T.has(k) else st, n=len(ids),
                                       ids=", ".join(ids)))
                lines.append(T("report_tally_goal_notrun", n=len(tl["notrun"]), parts=T("report_notrun_sep").join(parts),
                               open=nr_open, left=left - len(nr_left)))
        # (menu b5) what the menu can walk to today: the program's own plus the verified replays
        nv = len(tl["ver_ids"])
        # (menu int8, F04) the list's own 'walkable' count (one function for the lists, the report page and this line);
        # the old count (the program's own reach and the verified replays, any time) on its own line, with its own name
        lines.append(T("report_tally_menu_goal", walk=len(status_walk.get(m, ())), open=tl["open"], prog=tl["reached"],
                       ver=nv, unv=len(tl["unv_ids"])))
        lines.append(T("report_tally_ever", ever=tl["reached"] + nv, prog=tl["reached"], ver=nv, unv=len(tl["unv_ids"])))
        # (menu b10) the quest-only NPCs with nothing for this character: proven by a selection, reached without a
        # proof, not reached (the tallies above are unchanged; this line lists the difference)
        if data.qo_state != "ok":
            lines.append(RawText(QO_MISSING_DEFAULT.format(f=QUESTONLY_FILE, st=data.qo_state)))
        else:
            qa, qb, qc = qo_tally(data, m, runs, logs_dir)
            n_ = len(qa) + len(qb) + len(qc)
            if n_:
                # (callers_x25) the not-reached ones that are not open (blocked, held, not listed: no round or
                # action may start them) are named apart, with their class; the counts are unchanged
                by_nid = dict((x.npc_id, x) for x in data.npcs.get(m, []))
                shut = []
                for i in qc:
                    x = by_nid.get(i)
                    cls_ = data.reach(x)[0] if x is not None else "unknown"
                    # (menu int8, F06) the class in the list's own words (mark_<class>), not the program's word
                    if cls_ not in STARTABLE_CLASSES:
                        k = "mark_" + cls_
                        shut.append("%s%s" % (i, T(k) if T.has(k) else T("mark_unknown")))
                    elif x is not None and data.held(x):
                        shut.append("%s%s" % (i, T("mark_held")))
                lines.append(RawText(QO_REPORT_DEFAULT.format(n=n_, a=len(qa), b=len(qb), c=len(qc)) +
                                     ("  " + T("report_qo_noproof", ids=", ".join(qb)) if qb else "") +
                                     ("  " + T("report_qo_shut", ids=", ".join(shut)) if shut else "")))
    return lines


def qo_tally(data, m, runs, logs_dir=None):
    """(menu b10) (proven ids, reached-without-proof ids, not-reached ids) of the quest-only 'nothing' NPCs of map
    m. Proof: a row of this NPC (visit / hand / hand_route; (callers_x25) mesh_route / seek too) whose reason or log
    line shows a window or silent with
    the first how= in QO_PROOF_HOWS; a row without how= is judged from its log file (the line 'npc <id>: interact2
    ...' or 'interact2 result=... npc=<id>'); no log -> no proof."""
    qa, qb, qc = [], [], []
    for n in data.npcs.get(m, []):
        if not data.qo_nothing(n):
            continue
        # (callers_x25) every action that can carry a selection proof: also the 3D-map routes (mesh_route) and the
        # seeks (seek), with the same rule (their logs belong to one NPC each)
        rows = [r for r in runs if r.get("npc_id", "") == n.npc_id and r.get("action", "") in
                ("visit", "hand", HAND_ROUTE_ACTION) + MESH_ACTIONS]
        proven = reached = False
        for r in rows:
            v = r.get("verdict", "")
            rs = r.get("reason", "")
            if v in REACHED_VERDICTS or v == HAND_VERDICT_REACHED:
                reached = True
            if "result=window" in rs or v == "visited" or "questonly proof how=" in rs:
                proven = proven or v in REACHED_VERDICTS or v == HAND_VERDICT_REACHED
                continue
            how = first_how(rs)
            if not how and logs_dir and r.get("log_name"):
                txt = Menu._read(os.path.join(logs_dir, r["log_name"]))
                one = r.get("action", "") in MESH_ACTIONS
                for ln in txt.splitlines():
                    if ("npc %s:" % n.npc_id in ln or "npc=%s " % n.npc_id in ln) and "interact2" in ln:
                        how = first_how(ln) or how
                    elif one and "result=silent" in ln and "how=" in ln:
                        # (callers_x25) seek.sh echoes its talk lines without the npc id ("approach toward
                        # bearing ...: result=silent ... how=hardkey", "talk_hard id=<id>: result=silent how=...")
                        how = first_how(ln) or how
            if how in QO_PROOF_HOWS and (v in REACHED_VERDICTS or v == HAND_VERDICT_REACHED):
                proven = True
        (qa if proven else qb if reached else qc).append(n.npc_id)
    return qa, qb, qc


# ids listed at most in the tally line of NPCs tried and not reached
REPORT_TALLY_IDS = 40


def hand_record(paths, npc, result, note="", out=print, now=None):
    """(menu b3, 2026-11-26) --hand-record: one 'hand' row in menu_runs.tsv
    for a hand visit made outside the menu (verdict reached for result
    window / silent, else failed with the word). The same npc, result and
    non-empty note recorded before writes no second row. Returns the exit
    code (0 written or already there, 2 usage error)."""
    npc = (npc or "").strip()
    result = (result or "").strip()
    note = (note or "").replace("\t", " ").strip()
    if not re.match(r"^\d+$", npc):
        out("hand-record error: --npc needs a number")
        return 2
    if not re.match(r"^[A-Za-z_]+$", result):
        out("hand-record error: --result needs a word such as window or silent")
        return 2
    verdict, reason = hand_verdict(result)
    if note:
        reason += " | " + note
    script = ""
    hp = os.path.join(paths.data, "hand_routes.tsv")
    if os.path.exists(hp):
        for r in read_tsv(hp):
            if r.get("npc_id", "").strip() == npc:
                script = r.get("script", "").strip()
    rf = paths.runs_file(False)
    if note and os.path.exists(rf):
        for r in read_tsv(rf):
            if (r.get("action", "") == "hand" and r.get("npc_id", "") == npc
                    and r.get("command", "").startswith("hand-record")
                    and r.get("reason", "") == reason[:200]):
                out("hand-record %s: already recorded at %s, no row written" % (npc, r.get("t_end", "")))
                return 0
    t = now or datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    append_tsv(rf, RUN_COLUMNS, {
        "t_start": t, "t_end": t, "map_id": LAUNCHER_MAPS[0], "npc_id": npc, "action": "hand",
        "command": ("hand-record " + script).strip(), "log_name": "", "navgo_exit": "",
        "driver_exit": "", "verdict": verdict, "hard_stop": "", "reason": reason[:200],
        "seconds": "", "walked_yd": ""})
    out(_ascii("hand-record %s %s %s%s" % (npc, verdict, result,
                                           "" if script else " (no row in hand_routes.tsv)")))
    return 0


# ----------------------------------------------------------------- hand round (menu b5)

class NullKeys(KeySource):
    """An unattended round. Ctrl+C stops both this launcher and the round."""
    line_mode = False
    auto_abort = True

    def get(self):
        return "ENTER"

    def read_line(self, prompt, out):
        return ""


def round_tag(route):
    """(menu b5 review) 'last', 'skip' or '' from a [round:...] token in the note of a hand_routes.tsv row."""
    m = RX_ROUND_TAG.search((route or {}).get("note", "") or "")
    return m.group(1) if m else ""


def batch_script_ok(wowhelper):
    """(menu b5 review) True unless wowhelper/menu_round_batch.sh exists without the b5 'win:' handling of the
    ROUND_RUNNING mark (an older copy would take a --hand-round's mark for a dead one and start a second round)."""
    p = os.path.join(wowhelper, "menu_round_batch.sh")
    if not os.path.exists(p):
        return True
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            return "win:" in f.read()
    except (OSError, IOError):
        return False


def round_mark_alive(token, bash, run=None):
    """(menu b5) Whether the process named by the first token of
    data/npcmenu/ROUND_RUNNING lives. 'win:<pid>' is a Windows pid (written
    by navmenu.py --hand-round); a plain number is a Git Bash pid ($$ of
    menu_round_batch.sh), which only bash can test ('kill -0'). An empty
    token is no process; anything else, or a test that fails, counts as
    alive (refuse rather than run two rounds)."""
    token = (token or "").strip()
    if not token:
        return False
    if token.startswith("win:") and token[4:].isdigit():
        return pid_alive(int(token[4:]))
    if token.isdigit():
        run = run or subprocess.run
        try:
            r = run([bash, "-c", "kill -0 %s" % token], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    timeout=30)
            return r.returncode == 0
        except Exception:
            return True
    return True


def _read_mark(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().split("\n")
    except (OSError, IOError):
        return "", ""
    tok = (lines[0].split() or [""])[0] if lines else ""
    return tok, (lines[1].strip() if len(lines) > 1 else "")


def hand_round(paths, data, T, ids_text=None, unverified=False, live=False, label=None, start_from=None,
               launcher=None, proc_lister=None, clock=None, sleep=None, out=None, mark_alive=None,
               fast=None, planner_factory=None, hud=None, capture=None, prio=None, single=None, water_src=None,
               water_ignore=None, menu_class=None):
    """(menu b5, 2026-11-26) --hand-round: replay the hand routes one
    launcher group after the other, the nearest start point next, each the
    way the detail page's action C does it (navgo_wait.sh go to the start
    point, then the script; one hand_route row per NPC). Without live only
    the plan is printed (nothing started, nothing written).
    NPCs: --ids (each must have a hand route), else every NPC with a hand
    route except those the walking program reaches itself (class reached in
    targets.tsv AND a reached visit row in menu_runs.tsv, so the selection
    matches the --report groups); with unverified, only those without a
    reached hand_route row. Refused
    NPCs (held back, blocked, missing script, a held NPC on the same script)
    are left out with a line.
    Live: refuses while data/npcmenu/ROUND_RUNNING names a live process or
    the menu's preflight refuses; writes that mark (win:<pid>) and the menu
    lock for the whole round. Stops the round (no further NPC) on: a STOP
    file (data/nav/STOP, data/nav/1453/STOP, data/npcmenu/ROUND_STOP),
    data/nav/1453/HUMAN_NEEDED.txt, a preflight refusal between groups,
    a go to the start point that did not arrive, a ROUTE_TALK_END code
    other than 0 / 1 (2 route not arrived included), a script without that
    line whose rc is not 0, an end position that is unknown or more than
    ROUND_END_YD from the group's start point, Ctrl+C (taken as a confirmed
    abort: nav_stop.flag and data/npcmenu/ROUND_STOP). Each stop prints one
    line with the reason and the character's last known position.
    (menu b5 review) Groups with [round:last] in their note run last;
    [round:skip] groups only when named in --ids. Refuses when
    menu_round_batch.sh is an older copy without the win: mark handling.
    Returns 0 (plan printed / round ended), 2 (usage or refused), 3 (stopped
    by a rule), 8 (another round runs).
    (menu b9, 2026-11-27) fast: None (the b8 round, unchanged) or the list of
    parts of --fast (FAST_PARTS: early, transfer, recover). Plan output: one
    'transfer:' line per group (planned with its length, none needed, or go
    with the reason; without --live the planner runs once now). Live: see
    FAST_PARTS; extra stop rules: a hard reason of the checks before a
    transfer (map, flags, the character moving), a transfer walk that
    failed and could not be walked back, TRANSFER_FAILS_STOP failed
    transfers in a row, GROUP_FAILS_STOP failed groups in a row, a go whose
    final verdict differs from its early result line. Every b8 stop rule
    stays. One more line at the end: the groups ok / partly / failed.
    planner_factory, hud, capture: replaceable in tests (TransferPlanner,
    the hud read, the capture rate).
    (menu b10, 2026-11-27) every live round: refuses without
    data/npcmenu/round_hold_1453.tsv, without NAVGO_KEEP_BWSTOP in
    navgo.sh, or without a hud (nav_rec.exe and the character's number);
    BARWATCH_STOP made once and barwatch.exe gone before every group; two
    hud reads before every group (moved / edit box / unreadable -> STOP);
    held groups and portal routes left out; the start guard before every
    go (levels zone / known ground); a code 8 retried once only when
    nothing was walked; quest-only verdicts. Part home: the 3D way home
    after code 5, a failed walk back, a code 8 that walked; the move-out
    of a levels zone. single: SinglePlanner replacement in tests;
    water_src / water_ignore: passed to mesh_transfer.py."""
    out = out or (lambda s: print(s))
    clock = clock or time.time
    stamp = datetime.datetime.fromtimestamp(clock()).strftime("%m%d_%H%M%S")
    label = label or ("hr_" + stamp)
    if not re.match(r"^[A-Za-z0-9_-]{1,40}$", label):
        out("hand-round error: --label: letters, digits, _ and - only")
        return 2
    if ids_text and unverified:
        out("hand-round error: --ids and --unverified together")
        return 2
    cur = None
    if start_from:
        a = split_list(start_from, ", ")
        if len(a) != 2 or fnum(a[0]) is None or fnum(a[1]) is None:
            out("hand-round error: --from needs X,Y")
            return 2
        cur = (fnum(a[0]), fnum(a[1]))
    logf = os.path.join(paths.logs, "menu_handround_%s.txt" % label)

    def say(s):
        s = _say_text(s)                    # (menu b8) _ascii, except the RawText lines of notrun_why
        out(s)
        if live:
            try:
                with open(logf, "a", encoding="utf-8", newline="\n") as f:
                    f.write(datetime.datetime.fromtimestamp(clock()).strftime("%H:%M:%S ") + s + "\n")
            except (OSError, IOError):
                pass

    keys = NullKeys()
    create = menu_class or Menu
    menu = create(data, T, keys, out=lambda s: out(s.rstrip("\n")) if s.strip() else None, live=live,
                  paths=paths, launcher=launcher, proc_lister=proc_lister, clock=clock, sleep=sleep)
    by_id = {}
    for m in data.enabled:
        for n in data.npcs.get(m, []):
            by_id[n.npc_id] = n
    sel, skipped = [], []
    if ids_text:
        for x in split_list(ids_text, ", \t;"):
            if not re.match(r"^[0-9]+$", x):
                out("hand-round error: not an npc id: %s" % x)
                return 2
            n = by_id.get(x)
            if n is None:
                skipped.append((x, "not in the menu"))
            elif data.not_runnable(n):
                skipped.append((x, notrun_why(data, n, refused=True)))          # (menu b8)
            elif not data.hand_route(n):
                skipped.append((x, "no row in hand_routes.tsv"))
            elif n not in sel:
                sel.append(n)
    else:
        for nid in data.hand_routes:
            n = by_id.get(nid)
            if n is None:
                skipped.append((nid, "not in the menu"))
                continue
            if not data.route_first(n):
                # the program reaches him itself (targets.tsv class reached and a reached visit in
                # menu_runs.tsv; MenuData.route_first, the rule of the detail page and --report): action A
                continue
            if unverified and data.hand_verified(n):
                continue
            if data.not_runnable(n):
                skipped.append((nid, notrun_why(data, n)))                      # (menu b8)
                continue
            if round_tag(data.hand_route(n)) == "skip":
                skipped.append((nid, "[round:skip] in its hand_routes.tsv note (name it in --ids to run it)"))
                continue
            sel.append(n)
    groups = []                             # [script, [Npc of the selection], start (x, y), all ids]
    for n in sel:
        if navrisk.throne(n):
            skipped.append((n.npc_id, "Stormwind Keep event: two interactive confirmations required"))
            continue
        r = data.hand_route(n)
        ref = menu.refusal(n, "hand")
        if ref:
            skipped.append((n.npc_id, "refused: " + ref))
            continue
        g = [g for g in groups if g[0] == r["script"]]
        if g:
            g[0][1].append(n)
        else:
            groups.append([r["script"], [n], (fnum(r["start_x"]), fnum(r["start_y"])),
                           data.hand_route_ids(r["script"])])
    # (menu b10) held groups (round_hold_1453.tsv) and portal routes are left out
    hold, hold_err = read_hold(os.path.join(paths.data, HOLD_FILE))
    named = set(split_list(ids_text, ", \t;")) if ids_text else set()
    kept, hold_warns = [], []
    for g in groups:
        why, warn = group_hold(paths.wowhelper, g[0], g[3], hold, named)
        if why:
            for n_ in g[1]:
                skipped.append((n_.npc_id, why))
            continue
        if warn:
            hold_warns.append("%s: %s" % (g[0], warn))
        kept.append(g)
    groups = kept
    # (menu b5 review) groups whose note says [round:last] (routes with drops that may be one-way) run after all
    # the others, nearest next among themselves too: a 'not back' there ends the round with less left undone
    order = []
    for part in ([g for g in groups if round_tag(data.hand_route(g[1][0])) != "last"],
                 [g for g in groups if round_tag(data.hand_route(g[1][0])) == "last"]):
        pending = list(part)
        if cur is None and pending:
            order.append(pending.pop(0))
            cur = order[-1][2]
        while pending:
            nxt = min(pending, key=lambda g: yd_between(cur, g[2]))
            pending.remove(nxt)
            order.append(nxt)
            cur = nxt[2]
    n_npc = sum(len(g[3]) for g in order)
    say("hand-round %s: %d group(s), %d NPC(s) on their scripts, %s" % (
        label, len(order), n_npc, "LIVE" if live else "plan only (add --live to run it)"))
    for nid, why in skipped:
        ln = "  left out %s: %s" % (nid, why)
        say(RawText(ln) if isinstance(why, RawText) else ln)
    # (menu b9) --fast: the parts, the transfer of each group and (without --live) its plan
    for w_ in hold_warns:
        say("  warning: " + w_)
    if hold_err:
        say("  %s %s" % ("REFUSED for --live:" if not live else "error:", hold_err))
    if data.qo_state != "ok":
        say(RawText("  " + QO_MISSING_DEFAULT.format(f=QUESTONLY_FILE, st=data.qo_state)))
    elif any(data.qo_nothing(i) for g in order for i in g[3]):
        say("  quest-only NPCs (nothing for this character) in this round, reached only with a selection proof: %s" % (
            ", ".join(i for g in order for i in g[3] if data.qo_nothing(i))))
    # (menu b10) the planner arguments of the water source, the ignore cells and the proven points
    b10_args = ["--proven", os.path.join(paths.data, EXIT_FILE)]
    if water_src:
        b10_args += ["--water-src", water_src]
    if water_ignore:
        b10_args += ["--water-ignore", water_ignore]
    fo, tinfo, planner = None, [], None
    if fast is not None:
        fo = FastOpts(fast)
        nt = navgo_text(paths.wowhelper)
        fo.char_hash = char_hash(paths.wowhelper)
        mf = RX_NAVGO_FPS.search(nt)
        fo.fps_limit = int(mf.group(1)) if mf else 15
        if fo.early and NAVGO_KEEP_TOKEN not in nt:
            say("fast: early start OFF: %s has no %s handling (install the menu b9 navgo.sh)" % (
                os.path.join(paths.wowhelper, "navgo.sh"), NAVGO_KEEP_TOKEN))
            fo.early = False
        if fo.transfer:
            miss = []
            if not os.path.isfile(os.path.join(paths.wowhelper, *TRANSFER_HSH)):
                miss.append("/".join(TRANSFER_HSH))
            if live and hud is None and (not fo.char_hash or
                                         not os.path.isfile(os.path.join(paths.wowhelper, "nav_rec.exe"))):
                miss.append("nav_rec.exe / the character's number in data/nav/config.json")
            if miss:
                say("fast: transfers OFF: missing %s" % ", ".join(miss))
                fo.transfer = False
        startp = None
        if start_from:
            a = split_list(start_from, ", ")
            startp = (fnum(a[0]), fnum(a[1]))
        prev_end = startp
        jobs = []
        for k, g in enumerate(order):
            rpath, goal, why = launcher_route(paths.wowhelper, g[0])
            if goal is not None and yd_between(goal, g[2]) > TRANSFER_FROM_YD:
                why = "the route's first point %.4f,%.4f is %.1f yd from the start point in hand_routes.tsv" % (
                    goal[0], goal[1], yd_between(goal, g[2]))
                goal = None
            info = {"goal": goal, "why": why, "from": prev_end}
            if goal is not None and prev_end is None:
                info["why"] = "no --from: the first group starts with the go"
            elif goal is not None and yd_between(prev_end, goal) > TRANSFER_ARRIVE_YD:
                jobs.append((k, prev_end, goal))
            tinfo.append(info)
            # where this group's launcher leaves the character: route_talk.sh walks back to its route's first point
            prev_end = goal if goal is not None else g[2]
        if fo.transfer:
            planner = (planner_factory or TransferPlanner)(paths, data, jobs, label)
            if hasattr(planner, "add_args"):
                planner.add_args(b10_args)
            if planner.missing:
                say("fast: transfers OFF: the 3D map files are missing: %s" % ", ".join(planner.missing))
                fo.transfer = False
                planner = None
            elif not live and jobs:
                say("fast: planning %d transfer(s) on the 3D map (one process, idle priority) ..." % len(jobs))
                planner.run()
        say("fast: parts %s (early start %s, transfers %s, walk back after a stalled way in %s, 3D way home and "
            "move-out %s)" % (fo.words(), "on" if fo.early else "off", "on" if fo.transfer else "off",
                              "on" if fo.recover else "off", "on" if fo.home else "off"))

    def transfer_text(k):
        info = tinfo[k]
        if not fo.transfer:
            return "transfer: off"
        if info["goal"] is None or info["from"] is None:
            return "transfer: go (%s)" % info["why"]
        d = yd_between(info["from"], info["goal"])
        if d <= TRANSFER_ARRIVE_YD:
            return "transfer: none needed (%.1f yd from the previous end); the go is skipped after the checks" % d
        if live:
            return "transfer: %.0f yd in a straight line; planned on the 3D map in the background (go if not)" % d
        r = planner.result(k) if planner is not None else None
        if r is None:
            return "transfer: go (not planned: planner %s)" % (planner.state() if planner is not None else "off")
        if r.get("ok") != "1":
            return "transfer: go (%s)" % r.get("why", "?")
        return "transfer: planned %s yd, z %s -> %s, up %s down %s, run %s walk %s yd, %s points: %s" % (
            r.get("len_yd"), r.get("from_z"), r.get("to_z"), r.get("up"), r.get("down"), r.get("run_yd"),
            r.get("walk_yd"), r.get("points"), r.get("route"))
    prevp = None
    if start_from:
        a = split_list(start_from, ", ")
        prevp = (fnum(a[0]), fnum(a[1]))
    for k, g in enumerate(order):
        d = ("%.0f yd from the previous start" % yd_between(prevp, g[2])) if prevp else "first"
        prevp = g[2]
        hc = menu.build_hand_commands(g[1][0], STAMP_PLACEHOLDER)
        say("  %d. %s  start %s,%s (%s)  npcs %s" % (k + 1, g[0], data.hand_route(g[1][0])["start_x"],
                                                    data.hand_route(g[1][0])["start_y"], d, ", ".join(g[3])))
        say("     go:     " + subprocess.list2cmdline(hc[0]))
        say("     script: " + subprocess.list2cmdline(hc[2]))
        tag = round_tag(data.hand_route(g[1][0]))
        if tag:
            # (menu b5 review) the warning of the note, so that the operator can pick --ids
            say("     warn:   [round:%s] %s" % (
                tag, RX_ROUND_TAG.sub("", data.hand_route(g[1][0]).get("note", "")).strip()[:160]))
        if fo is not None:
            say("     " + transfer_text(k))
    rm = os.path.join(paths.data, ROUND_MARK)
    bf = blind_flag(paths)
    if not live:
        if os.path.exists(rm):
            tok, what = _read_mark(rm)
            say("note: %s exists (%s %s)" % (rm, tok, what))
        if bf:
            say("warning: " + blind_flag_text(bf) + " (a --live round would refuse)")      # (callers_x25)
        return 0
    if bf:
        # (callers_x25) the round-25 latch file: the round does not start, nothing is sent, no launcher started
        say("REFUSED: " + blind_flag_text(bf))
        return 2
    if not order:
        say("hand-round %s: nothing to run" % label)
        return 0
    # (menu b10) a live round needs the hold file, the navgo.sh that keeps BARWATCH_STOP, and a hud for the guards
    if hold_err:
        say("REFUSED: %s" % hold_err)
        return 2
    nt10 = navgo_text(paths.wowhelper)
    if NAVGO_KEEP_TOKEN not in nt10:
        say("REFUSED: %s has no %s handling: the monitor would come back between groups (00:36); install the menu "
            "b9 / b10 navgo.sh" % (os.path.join(paths.wowhelper, "navgo.sh"), NAVGO_KEEP_TOKEN))
        return 2
    hash10 = char_hash(paths.wowhelper)
    if hud is None and (not hash10 or not os.path.isfile(os.path.join(paths.wowhelper, "nav_rec.exe"))):
        say("REFUSED: no hud for the guards before every group (nav_rec.exe or the character's number in "
            "data/nav/config.json is missing)")
        return 2
    levels10 = read_levels(os.path.join(paths.nav, str(LAUNCHER_MAPS[0]), "nogo.tsv"))
    exits10, proven10 = read_exit_points(os.path.join(paths.data, EXIT_FILE))
    if levels10 is None:
        say("REFUSED: nogo.tsv cannot be read (the levels zones of the start guard)")
        return 2
    if levels10 and exits10 is None:
        say("REFUSED: %s cannot be read (the exit points of the levels zones)" % os.path.join(paths.data, EXIT_FILE))
        return 2
    if not batch_script_ok(paths.wowhelper):
        say("REFUSED: %s has no 'win:' handling of the %s mark (an older copy): install the menu b5 "
            "menu_round_batch.sh together with navmenu.py" % (os.path.join(paths.wowhelper, "menu_round_batch.sh"),
                                                             ROUND_MARK))
        return 2
    mark_alive = mark_alive or (lambda tok: round_mark_alive(tok, paths.bash))
    menu.mark_alive = mark_alive
    menu.round_stop_path = os.path.join(paths.data, ROUND_STOP_NAME)
    if os.path.exists(rm):
        tok, what = _read_mark(rm)
        if mark_alive(tok):
            say("REFUSED: another round is running (%s: %s %s); stop it with data/npcmenu/ROUND_STOP and wait "
                "until the mark is gone" % (rm, tok, what))
            return 8
    errs, warns = menu.preflight(LAUNCHER_MAPS[0])
    for w in warns:
        say("warning: " + w)
    if errs:
        say("REFUSED by the preflight:")
        for e in errs:
            say("  - " + e)
        return 2
    lock = menu._take_lock()
    if lock is None:
        say("REFUSED: the menu lock %s is held (pid %s)" % (paths.lock_file(),
                                                             menu._lock_pid(paths.lock_file()) or "?"))
        return 2
    mytok = "win:%d" % os.getpid()
    with open(rm, "w", encoding="utf-8", newline="\n") as f:
        f.write("%s\nhandround %s started %s\n" % (mytok, label, menu._now_text()))
    menu.own_round_mark = mytok
    # (menu b10) the guards of every live round
    menu.hud_read = hud or (lambda: parse_hud(nav_rec_run(paths, "navchar:%s;hud" % hash10)))
    menu.char_hash = hash10
    menu.round_go_env = {NAVGO_KEEP_TOKEN: "1"}
    menu.levels, menu.exits, menu.proven = levels10, exits10 or [], proven10 or []
    menu.known_starts = [(fnum(r.get("start_x")), fnum(r.get("start_y"))) for r in data.hand_routes.values()
                         if fnum(r.get("start_x")) is not None and fnum(r.get("start_y")) is not None] + \
        [e["xy"] for e in menu.exits]
    menu.single_planner = single if single is not None else SinglePlanner(paths, data, label, b10_args)
    menu.home_on = bool(fo is not None and fo.home)
    menu.bg_planner = None
    say("monitor: BARWATCH_STOP is kept for the whole round and removed at its end; if this process is killed, "
        "remove %s by hand once nothing walks (barwatch_auto.sh then starts barwatch again)" % (
            os.path.join(paths.wowhelper, "BARWATCH_STOP")))
    keep = False
    stopped = ""
    lastp = ""
    done_groups = 0
    reached = []
    blind_ids = []                          # (callers_x25) the NPCs of a launcher that ended in a blindgap
    tried = 0
    stop_files = (os.path.join(paths.nav, "STOP"), os.path.join(paths.nav, str(LAUNCHER_MAPS[0]), "STOP"),
                  os.path.join(paths.data, "ROUND_STOP"))
    hn = os.path.join(paths.nav, str(LAUNCHER_MAPS[0]), "HUMAN_NEEDED.txt")
    # (menu b9) --fast state: where the character stands, failures in a row, the result of each group
    pos_now = None
    if start_from:
        a = split_list(start_from, ", ")
        pos_now = (fnum(a[0]), fnum(a[1]))
    tfails = gfails = 0
    g_ok, g_part, g_fail, g_stop = [], [], [], []
    run_gid = ""
    if fo is not None:

        def _rate():
            m_ = RX_CAPTURES.search(nav_rec_run(paths, "navchar:%s;fpstest:1" % fo.char_hash))
            return float(m_.group(1)) if m_ else None
        menu.capture_rate = capture or _rate
        menu.fps_limit = fo.fps_limit
        menu.char_hash = fo.char_hash
        if prio is not None:
            menu.prio_lowerer = prio        # (b9 fix) tests: a fake for the driver's priority change
        menu.walk_alive = False
        if planner is not None and fo.transfer:
            menu.bg_planner = planner
            if planner.start():
                say("fast: the transfer planner runs in the background (idle priority): %d transfer(s), rows in %s"
                    % (len(planner.jobs), planner.out_file))
            elif planner.jobs:
                say("fast: the transfer planner could not be started: every group starts with the go")
    try:
        for k, g in enumerate(order):
            menu._round_target(g[1][0], g[3])
            sf = [p for p in stop_files if os.path.exists(p)]
            if sf:
                stopped = "the STOP file %s exists" % sf[0]
                break
            ev_sl = safety_latch.evaluate(mode="batch", map_id=LAUNCHER_MAPS[0], logs_dir=paths.logs, now=clock(), auto_clear=True)
            if ev_sl["blocked"] and ev_sl["reason"] != "legacy_blind_flag":
                stopped = ev_sl["message"]
                break
            if os.path.exists(hn):
                stopped = "%s exists: %s" % (hn, Menu._read(hn).strip().replace("\n", " ")[:200])
                break
            if k > 0:
                errs, warns = menu.preflight(LAUNCHER_MAPS[0])
                if errs:
                    stopped = "the preflight refused: " + " / ".join(errs)
                    break
            n = g[1][0]
            st = datetime.datetime.fromtimestamp(clock()).strftime("%m%d_%H%M%S")
            hand = menu.build_hand_commands(n, st)
            say("group %d/%d: %s (npcs %s)" % (k + 1, len(order), g[0], ", ".join(g[3])))
            gid = ",".join(g[3])
            bf = blind_flag(paths)
            if bf:
                # (callers_x25) next to the b10 guard: the latch file stops the round before anything of this group
                stopped = "before group %d (%s): %s" % (k + 1, gid, blind_flag_text(bf))
                break
            # (menu b10) the monitor gone and the character standing still, before anything of this group
            try:
                if not menu._bw_down(say):
                    stopped = "barwatch.exe still runs with BARWATCH_STOP in place (before group %d)" % (k + 1)
                    break
                gst, gval = menu._moving_guard(say, "before group %d (%s)" % (k + 1, gid))
            except KeyboardInterrupt:
                menu.write_round_stop()
                stopped = "Ctrl+C before group %d: %s written, nothing more is walked" % (k + 1, menu.round_stop_path)
                break
            if gst != "ok":
                stopped = gval
                break
            pos_now = gval
            lastp = "%.4f,%.4f" % gval
            skip = None
            t_tr = clock()
            if fo is not None and fo.transfer:
                tr = menu.transfer(k, n, tinfo[k], planner, pos_now, label, say)
                if getattr(menu, "walk_alive", False):
                    keep = True
                if tr["walked"]:
                    tfails += 1
                elif tr["state"] == "skip":
                    tfails = 0
                if tr.get("pos"):
                    pos_now = tr["pos"]
                if tr["state"] == "stop":
                    stopped = "before group %d (%s): %s" % (k + 1, gid, tr["why"])
                    if not tr["walked"]:
                        # A stop caught inside the recorder/capture checks precedes
                        # the usual group check below. Still identify its file.
                        sf = menu._stop_file()
                        if sf:
                            stopped += " (the STOP file %s exists, seen before the go of group %d)" % (sf, k + 1)
                    lastp = "%.4f,%.4f" % pos_now if pos_now else lastp
                    break
                if tfails >= TRANSFER_FAILS_STOP:
                    stopped = "%d failed transfers in a row (last: %s)" % (tfails, tr["why"])
                    lastp = "%.4f,%.4f" % pos_now if pos_now else lastp
                    break
                if tr["state"] == "skip":
                    skip = tr["why"]
                    say("group %d/%d: go skipped: %s" % (k + 1, len(order), tr["why"]))
                else:
                    say("group %d/%d: the go to the start point: %s" % (k + 1, len(order), tr["why"]))
            t_tr = clock() - t_tr
            if fo is not None:
                # (b9 fix, review must-fix) the checks and the transfer take seconds to minutes: a stop file made
                # meanwhile (Ctrl+C writes ROUND_STOP) or a hard stop left behind ends the round before the go
                sf = [p for p in stop_files if os.path.exists(p)]
                if sf:
                    stopped = "the STOP file %s exists (seen before the go of group %d)" % (sf[0], k + 1)
                    lastp = "%.4f,%.4f" % pos_now if pos_now else lastp
                    break
                if os.path.exists(hn):
                    stopped = "%s exists: %s" % (hn, Menu._read(hn).strip().replace("\n", " ")[:200])
                    break
            if skip is None:
                # (menu b10) never call the walking program from where it refuses (levels zone, unknown ground)
                sg, sval = menu.start_guard(pos_now, say, label)
                if sg == "stop":
                    stopped = "before the go of group %d (%s): %s" % (k + 1, gid, sval)
                    break
                if sg == "moved":
                    pos_now = sval
                    lastp = "%.4f,%.4f" % sval
                    say("group %d/%d: moved out of the levels zone to %.4f,%.4f; the go starts there" % (
                        k + 1, len(order), sval[0], sval[1]))
                if sg in ("moved", "probed"):
                    # (b10 fix, review must-fix C1) the probe / move-out took seconds to minutes since the group's
                    # guard: the account owner may have taken the character meanwhile (navgo_wait.sh would wait for
                    # five still reads and then send keys under his hand). Guard again; the position must be the
                    # one the probe / move-out ended on.
                    try:
                        gst, gval = menu._moving_guard(say, "before the go of group %d (%s), after the %s" % (
                            k + 1, gid, "move-out" if sg == "moved" else "known-ground probe"))
                    except KeyboardInterrupt:
                        menu.write_round_stop()
                        stopped = "Ctrl+C before the go of group %d: %s written, nothing more is walked" % (
                            k + 1, menu.round_stop_path)
                        break
                    if gst != "ok":
                        stopped = gval
                        break
                    if yd_between(gval, pos_now) > RECHECK_SAME_YD:
                        stopped = ("before the go of group %d (%s): the character moved from %.4f,%.4f to %.4f,%.4f "
                                   "during the %s: someone else has it" % (
                                       k + 1, gid, pos_now[0], pos_now[1], gval[0], gval[1],
                                       "move-out" if sg == "moved" else "known-ground probe"))
                        lastp = "%.4f,%.4f" % gval
                        break
                    pos_now = gval
                    lastp = "%.4f,%.4f" % gval
            res = menu._hand_core(n, hand, lock, tag=label, fast=fo, skip_go=skip)
            if res.get("state") == "done" and res.get("code") == RT_BARWATCH and res.get("endline") and \
                    not res.get("blind"):
                # (menu b10, critique M3) code 8: one retry only when the output proves nothing was walked
                if code8_nothing_walked(Menu._read(res.get("log", "")), g[2], res.get("pos")):
                    say("group %d/%d: code 8 (barwatch) and nothing walked: one more try after the monitor is down" % (
                        k + 1, len(order)))
                    if not menu._bw_down(say):
                        stopped = "code 8 and barwatch.exe still runs with BARWATCH_STOP in place"
                        break
                    gst, gval = menu._moving_guard(say, "before the retry of group %d" % (k + 1))
                    if gst != "ok":
                        stopped = gval
                        break
                    st = datetime.datetime.fromtimestamp(clock()).strftime("%m%d_%H%M%S")
                    hand = menu.build_hand_commands(n, st)
                    res = menu._hand_core(n, hand, lock, tag=label, fast=fo,
                                          skip_go="retry after code 8: nothing was walked, the character stands on "
                                                  "the start point")
                    if res.get("code") == RT_BARWATCH:
                        res["b10_code8_walked"] = not code8_nothing_walked(Menu._read(res.get("log", "")), g[2],
                                                                           res.get("pos"))
                else:
                    res["b10_code8_walked"] = True
            done_groups += 1
            tried += len(g[3])
            if res.get("pos"):
                lastp = res["pos"]
            elif res["state"] == "go_not_arrived":
                lastp = "unknown (no position in logs/nav2/%s)" % hand[1]
            got = []
            for r in res.get("rows", []):
                if r["verdict"] == HAND_VERDICT_REACHED:
                    reached.append(r["npc_id"])
                    got.append(r["npc_id"])
            run_gid = gid
            st = res["state"]
            if st == "alive":
                keep = True
                stopped = "a launcher still runs after the watch ended"
                break
            if st in ("start_failed", "script_start_failed"):
                stopped = "a process could not be started (%s)" % st
                break
            if st == "round_stop":
                stopped = "%s appeared during the go (Ctrl+C or by hand); the script was not started" % (
                    menu.round_stop_path)
                break
            if st == "go_not_arrived":
                stopped = "the walk to the start point %s,%s did not arrive (verdict %s)" % (
                    data.hand_route(n)["start_x"], data.hand_route(n)["start_y"],
                    res["go_row"].get("verdict", ""))
                break
            code, why = res["code"], res["why"]
            res_words = ", ".join("%s:%s" % (a, b) for a, b, c in res["found"]) or "none"
            say("group %d/%d ended: code %s %s, position %s, results %s" % (
                k + 1, len(order), code, why, res["pos"] or "-", res_words))
            if res.get("blind"):
                # (callers_x25) a blindgap in the launcher's output: never 'missed, go on', no walk back, no way
                # home; its NPCs without a reached row are recorded failed (reason blindgap) by _hand_after_go
                blind_ids += [r["npc_id"] for r in res.get("rows", []) if r["verdict"] != HAND_VERDICT_REACHED]
                stopped = "group %d/%d (%s) ended with code %s %s: %s" % (
                    k + 1, len(order), gid, code, why, blind_gap_text(paths))
                break
            if fo is not None:
                # (menu b9) where the time went (the owner's "standing time")
                say("group %d/%d timing: checks and transfer %.0f s, go %s, script %.0f s" % (
                    k + 1, len(order), t_tr, "skipped" if res.get("go_skipped") else "%.0f s" % res.get("t_go", 0),
                    res.get("t_script", 0)))
                if getattr(menu, "_early_mismatch", None):
                    stopped = "the go's final verdict %s differs from its result line 'go: arrived' (early start)" % (
                        menu._early_mismatch)
                    break
                if fo.recover and code == RT_NOROUTE and why == "noroute" and res.get("endline"):
                    sf = [p for p in stop_files if os.path.exists(p)]
                    if sf:
                        # (b9 fix, review must-fix) no walk back after Ctrl+C / a stop file
                        stopped = "the script ended with code 2 (noroute); the STOP file %s exists: not walked " \
                                  "back" % sf[0]
                        break
                    okb, val = menu.recover_way_in(res, label, say)
                    if getattr(menu, "walk_alive", False):
                        keep = True
                    if not okb and menu.home_on and not menu._stop_file() and not getattr(menu, "walk_alive", False):
                        # (menu b10) a walk back that failed (01:30, 9584): one 3D way home
                        say("group %d/%d: walk back not done (%s); one 3D way home" % (k + 1, len(order), val))
                        okb, val = menu.walk_home(g[2], label, say)
                    if not okb:
                        stopped = "the script ended with code 2 (noroute) and was not walked back: %s" % val
                        break
                    pos_now = val
                    lastp = "%.4f,%.4f" % val
                    if got:
                        g_part.append(gid)
                        gfails = 0
                    else:
                        g_fail.append(gid)
                        gfails += 1
                    say("group %d/%d: the way in did not arrive; walked back to the start point %.4f,%.4f; the group "
                        "counts as failed, the round goes on" % (k + 1, len(order), val[0], val[1]))
                    if gfails >= GROUP_FAILS_STOP:
                        stopped = "%d groups failed in a row" % gfails
                        break
                    continue
            if res.get("endline") and menu.home_on and (code == RT_NOTBACK or (
                    code == RT_BARWATCH and res.get("b10_code8_walked"))) and not menu._stop_file():
                # (menu b10) the way back did not arrive (00:13 / 00:17 / 01:00), or a code 8 after walks: one 3D way
                # home to the group's start point, the stall spot closed in the planner; else the round stops
                blk = menu.home_block(res)
                say("group %d/%d: code %s; one 3D way home to %.4f,%.4f%s" % (
                    k + 1, len(order), code, g[2][0], g[2][1],
                    (", stall spot %.4f,%.4f closed (r %.1f yd)" % blk) if blk else ", no stall spot known"))
                okh, valh = menu.walk_home(g[2], label, say, block=blk)
                if getattr(menu, "walk_alive", False):
                    keep = True
                if not okh:
                    stopped = "the script ended with code %s (%s) and the 3D way home failed: %s" % (code, why, valh)
                    break
                pos_now = valh
                lastp = "%.4f,%.4f" % valh
                if got and len(set(got)) >= len(g[3]):
                    g_ok.append(gid + "(home-by-3d)")
                    gfails = 0
                elif got:
                    g_part.append(gid + "(home-by-3d)")
                    gfails = 0
                else:
                    g_fail.append(gid)
                    gfails += 1
                    if gfails >= GROUP_FAILS_STOP:
                        stopped = "%d groups failed in a row" % gfails
                        break
                continue
            # (menu b5 review) go on only after code 0 / 1 of a script that printed ROUTE_TALK_END (or rc 0 of one
            # that did not), and only when it ended near the group's start point (ground the walking program
            # knows); anything else - route not arrived (2) included - ends the round: the character may stand in
            # a cellar, on a stair or on a tower floor that the planner cannot start from
            if code not in ROUND_GO_ON or (not res.get("endline") and code != 0):
                stopped = "the script ended with code %s (%s)%s" % (
                    code, why, "" if res.get("endline") else " without a ROUTE_TALK_END line")
                break
            sx, sy = fnum(data.hand_route(n)["start_x"]), fnum(data.hand_route(n)["start_y"])
            pp = split_list(res.get("pos") or "", ", ")
            if len(pp) != 2 or fnum(pp[0]) is None or fnum(pp[1]) is None:
                stopped = "the script ended with code %s but its end position is unknown" % code
                break
            dd = yd_between((fnum(pp[0]), fnum(pp[1])), (sx, sy))
            if dd > ROUND_END_YD:
                stopped = "the script ended %.1f yd from the start point %s,%s (limit %.0f yd)" % (
                    dd, data.hand_route(n)["start_x"], data.hand_route(n)["start_y"], ROUND_END_YD)
                break
            pos_now = (fnum(pp[0]), fnum(pp[1]))
            if True:                # (menu b10) counted in every round (the 'groups:' line is printed with --fast)
                if got and len(set(got)) >= len(g[3]):
                    g_ok.append(gid)
                    gfails = 0
                elif got:
                    g_part.append(gid)
                    gfails = 0
                else:
                    g_fail.append(gid)
                    gfails += 1
                    if gfails >= GROUP_FAILS_STOP:
                        stopped = "%d groups failed in a row" % gfails
                        break
    finally:
        # (menu b9) an early go still pending (an error between the go and the script): collected before the lock
        # goes; the planner (offline, our own child) is ended; a walk that still runs keeps the lock
        if getattr(menu, "_pending_go", None) is not None:
            try:
                menu._reap_go()
            except Exception:
                pass
        if planner is not None:
            planner.stop()
        if getattr(menu, "walk_alive", False):
            keep = True
        tok, what = _read_mark(rm)
        if tok == mytok:
            try:
                os.remove(rm)
            except OSError:
                pass
        if not keep:
            try:
                os.remove(lock)
            except OSError:
                pass
            menu._release_mutex()
        # (menu b5b) the round has ended (every path after the lock was taken): BARWATCH_STOP goes, never between
        # groups (the launchers create it and leave it; navgo.sh removes it after each go, the next launcher makes it
        # again before its first walk)
        menu.release_barwatch(say, keep=keep, plain=True)
    if stopped:
        say("HAND-ROUND STOPPED: %s; last known position of the character: %s" % (stopped, lastp or "unknown"))
    if fo is not None:
        # (menu b9) before the b5 summary line, which hand_1126/verify_loop.sh reads as the last 'summary:' line
        if stopped and run_gid and run_gid not in g_ok + g_part + g_fail:
            g_stop.append(run_gid)
        say("hand-round %s groups: ok %d: %s | partly %d: %s | failed %d: %s | stopped the round: %s" % (
            label, len(g_ok), " ".join(g_ok) or "none", len(g_part), " ".join(g_part) or "none", len(g_fail),
            " ".join(g_fail) or "none", " ".join(g_stop) or "none"))
    if blind_ids:
        # (callers_x25) before the summary line (kept word for word: hand_1126/verify_loop.sh reads it)
        say("hand-round %s blindgap: failed with the reason blindgap: %s; %s" % (
            label, ", ".join(blind_ids), blind_gap_text(paths)))
    say("hand-round %s summary: %d of %d group(s) run, %d NPC(s) on their scripts, reached %d: %s" % (
        label, done_groups, len(order), tried, len(reached), ", ".join(reached) or "none"))
    return 3 if stopped else 0


# ----------------------------------------------------------------- mesh round (menu b6)

def mesh_round(paths, data, T, ids_text=None, missing=False, live=False, label=None, start_from=None,
               launcher=None, proc_lister=None, clock=None, sleep=None, out=None, mark_alive=None, runner=None,
               menu_class=None):
    """(menu b6, 2026-11-26) --mesh-round: routes on the 3D map for several
    NPCs. NPCs: --ids, or with missing every open NPC (class reached / never /
    unreach in targets.tsv and not held back) that the program has not
    reached (MenuData.program_reached, the --report rule) and no replay of a
    hand route has reached (MenuData.hand_verified). Refused NPCs (action M's
    refusal) are left out with a line. Each NPC is planned (meshnav.py plan,
    no game input); a failed plan leaves it out with a line. Order: nearest
    plan start next (from --from, else the first one).
    Without live: the plan lines only (start, length, climbs, doors); nothing
    is started and no row is written (the planner writes its route files).
    Live: the rules of --hand-round: refused while another round's
    ROUND_RUNNING mark lives or the preflight refuses; the mark (win:<pid>)
    and the menu lock for the whole round; before each NPC the STOP files
    (data/nav/STOP, data/nav/1453/STOP, data/npcmenu/ROUND_STOP),
    HUMAN_NEEDED.txt and (after the first) the preflight; each NPC is planned
    again (learned blocks), then the go to the start point and meshgo.sh as
    action M does it. The round stops on anything but a clean result: a go
    that did not arrive, a MESHGO_END code other than 0 / 1, no MESHGO_END
    line, an end position unknown or more than ROUND_END_YD from the plan's
    start point, a launcher still running, Ctrl+C (ROUND_STOP). BARWATCH_STOP
    is removed at the end of the round. Returns 0, 2 (usage / refused), 3
    (stopped by a rule), 8 (another round runs)."""
    out = out or (lambda s: print(s))
    clock = clock or time.time
    stamp = datetime.datetime.fromtimestamp(clock()).strftime("%m%d_%H%M%S")
    label = label or ("mr_" + stamp)
    if not re.match(r"^[A-Za-z0-9_-]{1,40}$", label):
        out("mesh-round error: --label: letters, digits, _ and - only")
        return 2
    if bool(ids_text) == bool(missing):
        out("mesh-round error: give --ids or --missing (one of them)")
        return 2
    cur = None
    if start_from:
        a = split_list(start_from, ", ")
        if len(a) != 2 or fnum(a[0]) is None or fnum(a[1]) is None:
            out("mesh-round error: --from needs X,Y")
            return 2
        cur = (fnum(a[0]), fnum(a[1]))
    logf = os.path.join(paths.logs, "menu_meshround_%s.txt" % label)

    def say(s):
        s = _say_text(s)                    # (menu b8) _ascii, except the RawText lines of notrun_why
        out(s)
        if live:
            try:
                with open(logf, "a", encoding="utf-8", newline="\n") as f:
                    f.write(datetime.datetime.fromtimestamp(clock()).strftime("%H:%M:%S ") + s + "\n")
            except (OSError, IOError):
                pass

    create = menu_class or Menu
    menu = create(data, T, NullKeys(), out=lambda s: out(s.rstrip("\n")) if s.strip() else None, live=live,
                  paths=paths, launcher=launcher, proc_lister=proc_lister, clock=clock, sleep=sleep)
    if runner is not None:
        menu.mesh_runner = runner
    miss = data.mesh_missing()
    if miss:
        say("mesh-round %s: the 3D map is not there (%s): nothing planned, nothing run" % (label, ", ".join(miss)))
        return 2
    by_id = {}
    for m in data.enabled:
        for n in data.npcs.get(m, []):
            by_id[n.npc_id] = n
    sel, skipped = [], []
    if ids_text:
        for x in split_list(ids_text, ", \t;"):
            if not re.match(r"^[0-9]+$", x):
                out("mesh-round error: not an npc id: %s" % x)
                return 2
            n = by_id.get(x)
            if n is None:
                skipped.append((x, "not in the menu"))
            elif data.not_runnable(n):
                skipped.append((x, notrun_why(data, n, refused=True)))          # (menu b8)
            elif n not in sel:
                sel.append(n)
    else:
        for m in data.enabled:
            for n in data.npcs.get(m, []):
                cls = data.reach(n)[0]
                if cls not in STARTABLE_CLASSES or data.held(n):
                    continue                # not open (the --report tally)
                if data.program_reached(n) or data.hand_verified(n):
                    continue
                if data.not_runnable(n):
                    skipped.append((n.npc_id, notrun_why(data, n)))             # (menu b8)
                    continue
                sel.append(n)
    cand = []
    for n in sel:
        if navrisk.throne(n):
            skipped.append((n.npc_id, "Stormwind Keep event: two interactive confirmations required"))
            continue
        # a plan only needs the 3D map; the runner hand_1126/meshgo.sh is required for --live only
        ref = menu._mesh_refusal(n, need_runner=live)
        if ref:
            skipped.append((n.npc_id, "refused: " + ref))
            continue
        cand.append(n)
    say("mesh-round %s: %d NPC(s) to plan, %s" % (label, len(cand),
                                                  "LIVE" if live else "plan only (add --live to run it)"))
    if not live and not os.path.isfile(os.path.join(paths.wowhelper, *MESHGO_SCRIPT.split("/"))):
        say("note: %s is not installed yet; --live would refuse every NPC" % MESHGO_SCRIPT)
    plans = {}
    for n in cand:
        p = menu.mesh_plan(n)
        if not p.get("ok"):
            skipped.append((n.npc_id, "no plan (%s)%s" % (p.get("why", ""),
                                                          (": " + p["tail"]) if p.get("tail") else "")))
            continue
        plans[n.npc_id] = p
    pending = [n for n in cand if n.npc_id in plans]
    order = []
    if cur is None and pending:
        order.append(pending.pop(0))
        cur = plans[order[-1].npc_id]["start"]
    while pending:
        nxt = min(pending, key=lambda n: yd_between(cur, plans[n.npc_id]["start"]))
        pending.remove(nxt)
        order.append(nxt)
        cur = plans[nxt.npc_id]["start"]
    for nid, why in skipped:
        ln = "  left out %s: %s" % (nid, why)
        say(RawText(ln) if isinstance(why, RawText) else ln)
    prevp = None
    if start_from:
        a = split_list(start_from, ", ")
        prevp = (fnum(a[0]), fnum(a[1]))
    for k, n in enumerate(order):
        p = plans[n.npc_id]
        d = ("%.0f yd from the previous start" % yd_between(prevp, p["start"])) if prevp else "first"
        prevp = p["start"]
        say("  %d. npc %s %s  start %s (%s, %s)  len %s yd  up %s down %s yd  floors %s  doors %s  stand %s  "
            "warn %s  route %s" % (
                k + 1, n.npc_id, n.name_en or "-", p.get("start_text", ""), p.get("start_kind", "") or "-", d,
                p.get("len_yd", "") or "?", p.get("up", "") or "0", p.get("down", "") or "0",
                p.get("floors", "") or "-", p.get("doors", "") or "0", p.get("stand", "") or "-",
                p.get("warn", "") or "-", p.get("route_file", "")))
    say("mesh-round %s: %d NPC(s) in the plan, %d left out" % (label, len(order), len(skipped)))
    rm = os.path.join(paths.data, ROUND_MARK)
    bf = blind_flag(paths)
    if not live:
        if os.path.exists(rm):
            tok, what = _read_mark(rm)
            say("note: %s exists (%s %s)" % (rm, tok, what))
        if bf:
            say("warning: " + blind_flag_text(bf) + " (a --live round would refuse)")      # (callers_x25)
        return 0
    if bf:
        # (callers_x25) the round-25 latch file: the round does not start, nothing is sent, no launcher started
        say("REFUSED: " + blind_flag_text(bf))
        return 2
    if not order:
        say("mesh-round %s: nothing to run" % label)
        return 0
    if not batch_script_ok(paths.wowhelper):
        say("REFUSED: %s has no 'win:' handling of the %s mark (an older copy): install the menu b5 "
            "menu_round_batch.sh together with navmenu.py" % (os.path.join(paths.wowhelper, "menu_round_batch.sh"),
                                                             ROUND_MARK))
        return 2
    mark_alive = mark_alive or (lambda tok: round_mark_alive(tok, paths.bash))
    menu.mark_alive = mark_alive
    menu.round_stop_path = os.path.join(paths.data, ROUND_STOP_NAME)
    if os.path.exists(rm):
        tok, what = _read_mark(rm)
        if mark_alive(tok):
            say("REFUSED: another round is running (%s: %s %s); stop it with data/npcmenu/ROUND_STOP and wait "
                "until the mark is gone" % (rm, tok, what))
            return 8
    errs, warns = menu.preflight(LAUNCHER_MAPS[0])
    for w in warns:
        say("warning: " + w)
    if errs:
        say("REFUSED by the preflight:")
        for e in errs:
            say("  - " + e)
        return 2
    lock = menu._take_lock()
    if lock is None:
        say("REFUSED: the menu lock %s is held (pid %s)" % (paths.lock_file(),
                                                             menu._lock_pid(paths.lock_file()) or "?"))
        return 2
    mytok = "win:%d" % os.getpid()
    with open(rm, "w", encoding="utf-8", newline="\n") as f:
        f.write("%s\nmeshround %s started %s\n" % (mytok, label, menu._now_text()))
    menu.own_round_mark = mytok
    keep = False
    stopped = ""
    lastp = ""
    done = 0
    reached = []
    blind_ids = []                          # (callers_x25)
    stop_files = (os.path.join(paths.nav, "STOP"), os.path.join(paths.nav, str(LAUNCHER_MAPS[0]), "STOP"),
                  os.path.join(paths.data, ROUND_STOP_NAME))
    hn = os.path.join(paths.nav, str(LAUNCHER_MAPS[0]), "HUMAN_NEEDED.txt")
    try:
        for k, n in enumerate(order):
            menu._round_target(n)
            sf = [p for p in stop_files if os.path.exists(p)]
            if sf:
                stopped = "the STOP file %s exists" % sf[0]
                break
            ev_sl = safety_latch.evaluate(mode="batch", map_id=LAUNCHER_MAPS[0], logs_dir=paths.logs, now=clock(), auto_clear=True)
            if ev_sl["blocked"] and ev_sl["reason"] != "legacy_blind_flag":
                stopped = ev_sl["message"]
                break
            if os.path.exists(hn):
                stopped = "%s exists: %s" % (hn, Menu._read(hn).strip().replace("\n", " ")[:200])
                break
            bf = blind_flag(paths)
            if bf:
                stopped = "before npc %d/%d (%s): %s" % (k + 1, len(order), n.npc_id, blind_flag_text(bf))
                break                       # (callers_x25) the latch file: nothing more is started
            if k > 0:
                errs, warns = menu.preflight(LAUNCHER_MAPS[0])
                if errs:
                    stopped = "the preflight refused: " + " / ".join(errs)
                    break
            # planned again right before the walk: blocks learned by the NPCs before count
            p = menu.mesh_plan(n)
            if not p.get("ok"):
                say("npc %d/%d %s: no plan now (%s), left out; the character has not moved" % (
                    k + 1, len(order), n.npc_id, p.get("why", "")))
                continue
            st = datetime.datetime.fromtimestamp(clock()).strftime("%m%d_%H%M%S")
            cmds = menu.build_mesh_commands(n, p, st)
            say("npc %d/%d: %s  start %s  len %s yd  doors %s" % (k + 1, len(order), n.npc_id, p.get("start_text", ""),
                                                               p.get("len_yd", "") or "?", p.get("doors", "") or "0"))
            res = menu._mesh_core(n, p, cmds, lock, tag=label)
            done += 1
            if res.get("pos"):
                lastp = res["pos"]
            elif res["state"] == "go_not_arrived":
                lastp = "unknown (no position in logs/nav2/%s)" % cmds[1]
            if res.get("row") and res["row"]["verdict"] == HAND_VERDICT_REACHED:
                reached.append(n.npc_id)
            state = res["state"]
            if state == "alive":
                keep = True
                stopped = "a launcher still runs after the watch ended"
                break
            if state in ("start_failed", "script_start_failed"):
                stopped = "a process could not be started (%s)" % state
                break
            if state == "round_stop":
                stopped = "%s appeared during the go (Ctrl+C or by hand); meshgo.sh was not started" % (
                    menu.round_stop_path)
                break
            if state == "go_not_arrived":
                stopped = "the walk to the start point %s did not arrive (verdict %s)" % (
                    p.get("start_text", ""), res["go_row"].get("verdict", ""))
                break
            code, why = res["code"], res["why"]
            say("npc %d/%d ended: code %s %s, result %s, position %s, replans %s" % (
                k + 1, len(order), code, why, res.get("result", "") or "-", res["pos"] or "-",
                res.get("replans", "") or "-"))
            if res.get("blind"):
                # (callers_x25) blindgap: never "go on"; the row is failed with the reason blindgap
                if not (res.get("row") and res["row"]["verdict"] == HAND_VERDICT_REACHED):
                    blind_ids.append(n.npc_id)
                stopped = "npc %d/%d (%s): meshgo.sh ended with code %s %s: %s" % (
                    k + 1, len(order), n.npc_id, code, why, blind_gap_text(paths))
                break
            if not res.get("endline"):
                stopped = "meshgo.sh ended with rc %s without a MESHGO_END line" % code
                break
            if code not in ROUND_GO_ON:
                stopped = "meshgo.sh ended with code %s (%s)" % (code, why)
                break
            pp = _xy(res.get("pos") or "")
            if pp is None:
                stopped = "meshgo.sh ended with code %s but its end position is unknown" % code
                break
            dd = yd_between(pp, p["start"])
            if dd > ROUND_END_YD:
                stopped = "meshgo.sh ended %.1f yd from the start point %s (limit %.0f yd)" % (
                    dd, p.get("start_text", ""), ROUND_END_YD)
                break
    finally:
        tok, what = _read_mark(rm)
        if tok == mytok:
            try:
                os.remove(rm)
            except OSError:
                pass
        if not keep:
            try:
                os.remove(lock)
            except OSError:
                pass
            menu._release_mutex()
        menu.release_barwatch(say, keep=keep, plain=True)
    if stopped:
        say("MESH-ROUND STOPPED: %s; last known position of the character: %s" % (stopped, lastp or "unknown"))
    if blind_ids:
        say("mesh-round %s blindgap: failed with the reason blindgap: %s; %s" % (
            label, ", ".join(blind_ids), blind_gap_text(paths)))
    say("mesh-round %s summary: %d of %d NPC(s) run, reached %d: %s" % (
        label, done, len(order), len(reached), ", ".join(reached) or "none"))
    return 3 if stopped else 0


# ----------------------------------------------------------------- seek round (menu b7)

def seek_reached_by(data, n):
    """(menu b7) Why --seek-round --walkers leaves this NPC out as already reached ('' when it does not): the
    program (class reached in targets.tsv), a replay of its hand route, a hand visit, a 3D map route or a seek."""
    if data.reach(n)[0] == "reached":
        return "the walking program, targets.tsv"
    if data.hand_verified(n):
        return "a replay of its hand route"
    if n.npc_id in data.hand_reached:
        return "by hand"
    if data.mesh_verified(n):
        return "a 3D map route or a seek"
    return ""


def seek_round(paths, data, T, ids_text=None, walkers=False, live=False, label=None, start_from=None,
               launcher=None, proc_lister=None, clock=None, sleep=None, out=None, mark_alive=None, runner=None,
               menu_class=None):
    """(menu b7, 2026-11-26) --seek-round: meet several walking NPCs (action
    S one after the other). NPCs: --ids, or with walkers every open NPC
    (class reached / never / unreach in targets.tsv, not held back) of the
    launcher map that walks (Menu.is_walker: way points in
    patrol_points.tsv or an area walker of "seekplan.py walkers"), except
    those npc_notes.tsv marks absent or nointeract, those already reached
    (seek_reached_by: the program per targets.tsv, a hand route replay, a
    hand visit, a 3D map route or a seek) and those whose hand route note
    says [round:skip] (2198: its path passes a no-go circle by the canal);
    each left out with a line (name them in --ids to run them). Refused NPCs
    (action S's refusal) are
    left out with a line. Each NPC is planned once (seekplan.py loop, no game
    input; the plan of the list is the plan walked: seekplan.py does not use
    learned blocks); a failed plan leaves it out. Order: nearest plan start
    next (from --from, else the first one).
    Without live: the plan lines only; nothing is started and no row is
    written (the planner writes its plan folders into logs/nav2).
    Live: the rules of --mesh-round (another round's live mark, preflight,
    the mark and the menu lock for the whole round, before each NPC the STOP
    files data/nav/STOP, data/nav/1453/STOP, data/npcmenu/ROUND_STOP,
    HUMAN_NEEDED.txt and, after the first, the preflight; Ctrl+C =
    ROUND_STOP). Per NPC the go to the plan's start point when it is a known
    point, then seek.sh with SEEK_PLAN_DIR and SEEK_RECORD=0, one 'seek' row.
    Goes on after SEEK_END code 0 (reached) and code 6 (not met: a clean
    "missed"); stops on every other code, no SEEK_END line, an end position
    that is unknown, a go that did not arrive, a launcher still running, a
    start failure. seek.sh does not walk back: the next go starts where the
    last seek ended. BARWATCH_STOP is removed at the end of the round.
    Returns 0, 2 (usage / refused), 3 (stopped by a rule), 8 (another round
    runs)."""
    out = out or (lambda s: print(s))
    clock = clock or time.time
    stamp = datetime.datetime.fromtimestamp(clock()).strftime("%m%d_%H%M%S")
    label = label or ("sr_" + stamp)
    if not re.match(r"^[A-Za-z0-9_-]{1,40}$", label):
        out("seek-round error: --label: letters, digits, _ and - only")
        return 2
    if bool(ids_text) == bool(walkers):
        out("seek-round error: give --ids or --walkers (one of them)")
        return 2
    cur = None
    if start_from:
        a = split_list(start_from, ", ")
        if len(a) != 2 or fnum(a[0]) is None or fnum(a[1]) is None:
            out("seek-round error: --from needs X,Y")
            return 2
        cur = (fnum(a[0]), fnum(a[1]))
    logf = os.path.join(paths.logs, "menu_seekround_%s.txt" % label)

    def say(s):
        s = _say_text(s)                    # (menu b8) _ascii, except the RawText lines of notrun_why
        out(s)
        if live:
            try:
                with open(logf, "a", encoding="utf-8", newline="\n") as f:
                    f.write(datetime.datetime.fromtimestamp(clock()).strftime("%H:%M:%S ") + s + "\n")
            except (OSError, IOError):
                pass

    create = menu_class or Menu
    menu = create(data, T, NullKeys(), out=lambda s: out(s.rstrip("\n")) if s.strip() else None, live=live,
                  paths=paths, launcher=launcher, proc_lister=proc_lister, clock=clock, sleep=sleep)
    if runner is not None:
        menu.seek_runner = runner
    miss = data.seek_missing()
    if miss:
        say("seek-round %s: the seek planner is not there (%s): nothing planned, nothing run" % (label, ", ".join(miss)))
        return 2
    by_id = {}
    for m in data.enabled:
        for n in data.npcs.get(m, []):
            by_id[n.npc_id] = n
    sel, skipped = [], []
    if ids_text:
        for x in split_list(ids_text, ", \t;"):
            if not re.match(r"^[0-9]+$", x):
                out("seek-round error: not an npc id: %s" % x)
                return 2
            n = by_id.get(x)
            if n is None:
                skipped.append((x, "not in the menu"))
            elif data.not_runnable(n):
                skipped.append((x, notrun_why(data, n, refused=True)))          # (menu b8)
            elif n not in sel:
                sel.append(n)
    else:
        for m in data.enabled:
            for n in data.npcs.get(m, []):
                if not menu.is_walker(n):
                    continue
                cls = data.reach(n)[0]
                if cls not in STARTABLE_CLASSES or data.held(n):
                    continue                # not open (the --report tally)
                if data.not_runnable(n):
                    skipped.append((n.npc_id, notrun_why(data, n)))             # (menu b8) absent / timed
                    continue
                st = data.note_state(n)
                if st == NOTE_NOINTERACT:
                    skipped.append((n.npc_id, "npc_notes.tsv says %s (name it in --ids to run it)" % st))
                    continue
                got = seek_reached_by(data, n)
                if got:
                    skipped.append((n.npc_id, "already reached (%s; name it in --ids to run it)" % got))
                    continue
                if round_tag(data.hand_route(n)) == "skip":
                    skipped.append((n.npc_id, "[round:skip] in its hand_routes.tsv note: %s (name it in --ids to "
                                              "run it)" % RX_ROUND_TAG.sub("", data.hand_route(n).get("note", ""))
                                    .strip()[:120]))
                    continue
                sel.append(n)
    cand = []
    for n in sel:
        if navrisk.throne(n):
            skipped.append((n.npc_id, "Stormwind Keep event: two interactive confirmations required"))
            continue
        # a plan needs the planner only; the runner hand_1126/seek.sh is required for --live
        ref = menu._seek_refusal(n, need_runner=live)
        if ref:
            skipped.append((n.npc_id, "refused: " + ref))
            continue
        cand.append(n)
    say("seek-round %s: %d NPC(s) to plan, %s" % (label, len(cand),
                                                  "LIVE" if live else "plan only (add --live to run it)"))
    if not live and not os.path.isfile(os.path.join(paths.wowhelper, *SEEK_SCRIPT.split("/"))):
        say("note: %s is not installed; --live would refuse every NPC" % SEEK_SCRIPT)
    plans = {}
    for n in cand:
        p = menu.seek_plan(n, label)
        if not p.get("ok"):
            skipped.append((n.npc_id, "no plan (%s)%s" % (p.get("why", ""),
                                                          (": " + p["tail"]) if p.get("tail") else "")))
            continue
        plans[n.npc_id] = p
    pending = [n for n in cand if n.npc_id in plans]
    order = []
    if cur is None and pending:
        order.append(pending.pop(0))
        cur = plans[order[-1].npc_id]["start"]
    while pending:
        nxt = min(pending, key=lambda n: yd_between(cur, plans[n.npc_id]["start"]))
        pending.remove(nxt)
        order.append(nxt)
        cur = plans[nxt.npc_id]["start"]
    for nid, why in skipped:
        ln = "  left out %s: %s" % (nid, why)
        say(RawText(ln) if isinstance(why, RawText) else ln)
    prevp = None
    if start_from:
        a = split_list(start_from, ", ")
        prevp = (fnum(a[0]), fnum(a[1]))
    for k, n in enumerate(order):
        p = plans[n.npc_id]
        d = ("%.0f yd from the previous start" % yd_between(prevp, p["start"])) if prevp else "first"
        prevp = p["start"]
        say("  %d. npc %s %s  start %s (%s, %s)  mode %s  approach %s yd  loop %s yd  chunks %s  worst meet %s s  "
            "limit %s s  plan %s" % (
                k + 1, n.npc_id, n.name_en or "-", p.get("start_text", ""), p.get("start_kind", "") or "-", d,
                p.get("mode", "") or "-", p.get("approach_yd", "") or "0", p.get("loop_yd", "") or "?",
                p.get("chunks", "") or "?", p.get("worst_meet_s", "") or "-", p.get("limit_s", "") or "?",
                p.get("dir", "")))
        if p.get("start_kind") != "known_point":
            say("     warn: the start is not a known point: no go before seek.sh (it refuses when the character "
                "stands more than 4 yd from it)")
        if data.note_state(n):
            say("     note: npc_notes.tsv says %s" % data.note_state(n))
        if round_tag(data.hand_route(n)) == "skip":
            say("     warn:   [round:skip] %s" % RX_ROUND_TAG.sub("", data.hand_route(n).get("note", "")).strip()[:160])
    say("seek-round %s: %d NPC(s) in the plan, %d left out" % (label, len(order), len(skipped)))
    rm = os.path.join(paths.data, ROUND_MARK)
    bf = blind_flag(paths)
    if not live:
        if os.path.exists(rm):
            tok, what = _read_mark(rm)
            say("note: %s exists (%s %s)" % (rm, tok, what))
        if bf:
            say("warning: " + blind_flag_text(bf) + " (a --live round would refuse)")      # (callers_x25)
        return 0
    if bf:
        # (callers_x25) the round-25 latch file: the round does not start, nothing is sent, no launcher started
        say("REFUSED: " + blind_flag_text(bf))
        return 2
    if not order:
        say("seek-round %s: nothing to run" % label)
        return 0
    if not batch_script_ok(paths.wowhelper):
        say("REFUSED: %s has no 'win:' handling of the %s mark (an older copy): install the menu b5 "
            "menu_round_batch.sh together with navmenu.py" % (os.path.join(paths.wowhelper, "menu_round_batch.sh"),
                                                             ROUND_MARK))
        return 2
    mark_alive = mark_alive or (lambda tok: round_mark_alive(tok, paths.bash))
    menu.mark_alive = mark_alive
    menu.round_stop_path = os.path.join(paths.data, ROUND_STOP_NAME)
    if os.path.exists(rm):
        tok, what = _read_mark(rm)
        if mark_alive(tok):
            say("REFUSED: another round is running (%s: %s %s); stop it with data/npcmenu/ROUND_STOP and wait "
                "until the mark is gone" % (rm, tok, what))
            return 8
    errs, warns = menu.preflight(LAUNCHER_MAPS[0])
    for w in warns:
        say("warning: " + w)
    if errs:
        say("REFUSED by the preflight:")
        for e in errs:
            say("  - " + e)
        return 2
    lock = menu._take_lock()
    if lock is None:
        say("REFUSED: the menu lock %s is held (pid %s)" % (paths.lock_file(),
                                                             menu._lock_pid(paths.lock_file()) or "?"))
        return 2
    mytok = "win:%d" % os.getpid()
    with open(rm, "w", encoding="utf-8", newline="\n") as f:
        f.write("%s\nseekround %s started %s\n" % (mytok, label, menu._now_text()))
    menu.own_round_mark = mytok
    keep = False
    stopped = ""
    lastp = ""
    done = 0
    reached = []
    blind_ids = []                          # (callers_x25)
    missed = []
    stop_files = (os.path.join(paths.nav, "STOP"), os.path.join(paths.nav, str(LAUNCHER_MAPS[0]), "STOP"),
                  os.path.join(paths.data, ROUND_STOP_NAME))
    hn = os.path.join(paths.nav, str(LAUNCHER_MAPS[0]), "HUMAN_NEEDED.txt")
    try:
        for k, n in enumerate(order):
            menu._round_target(n)
            sf = [p for p in stop_files if os.path.exists(p)]
            if sf:
                stopped = "the STOP file %s exists" % sf[0]
                break
            ev_sl = safety_latch.evaluate(mode="batch", map_id=LAUNCHER_MAPS[0], logs_dir=paths.logs, now=clock(), auto_clear=True)
            if ev_sl["blocked"] and ev_sl["reason"] != "legacy_blind_flag":
                stopped = ev_sl["message"]
                break
            if os.path.exists(hn):
                stopped = "%s exists: %s" % (hn, Menu._read(hn).strip().replace("\n", " ")[:200])
                break
            bf = blind_flag(paths)
            if bf:
                stopped = "before npc %d/%d (%s): %s" % (k + 1, len(order), n.npc_id, blind_flag_text(bf))
                break                       # (callers_x25) the latch file: nothing more is started
            if k > 0:
                errs, warns = menu.preflight(LAUNCHER_MAPS[0])
                if errs:
                    stopped = "the preflight refused: " + " / ".join(errs)
                    break
            p = plans[n.npc_id]
            st = datetime.datetime.fromtimestamp(clock()).strftime("%m%d_%H%M%S")
            cmds = menu.build_seek_commands(n, p, st)
            say("npc %d/%d: %s  start %s (%s)  mode %s  loop %s yd  limit %s s" % (
                k + 1, len(order), n.npc_id, p.get("start_text", ""), p.get("start_kind", "") or "-",
                p.get("mode", "") or "-", p.get("loop_yd", "") or "?", p.get("limit_s", "") or "?"))
            res = menu._seek_core(n, p, cmds, lock, tag=label)
            done += 1
            if res.get("pos"):
                lastp = res["pos"]
            elif res["state"] == "go_not_arrived":
                lastp = "unknown (no position in logs/nav2/%s)" % cmds[1]
            if res.get("row") and res["row"]["verdict"] == HAND_VERDICT_REACHED:
                reached.append(n.npc_id)
            state = res["state"]
            if state == "alive":
                keep = True
                stopped = "a launcher still runs after the watch ended"
                break
            if state in ("start_failed", "script_start_failed"):
                stopped = "a process could not be started (%s)" % state
                break
            if state == "round_stop":
                stopped = "%s appeared during the go (Ctrl+C or by hand); seek.sh was not started" % (
                    menu.round_stop_path)
                break
            if state == "go_not_arrived":
                stopped = "the walk to the start point %s did not arrive (verdict %s)" % (
                    p.get("start_text", ""), res["go_row"].get("verdict", ""))
                break
            code, why = res["code"], res["why"]
            say("npc %d/%d ended: code %s %s, result %s, position %s, chunks %s, %s s%s" % (
                k + 1, len(order), code, why, res.get("result", "") or "-", res["pos"] or "-",
                res.get("chunks", "") or "-", res.get("secs", "") or "-",
                (", back " + res["back"]) if res.get("back") else ""))
            if res.get("blind"):
                # (callers_x25) blindgap: never "not met, go on"; the row is failed with the reason blindgap
                if not (res.get("row") and res["row"]["verdict"] == HAND_VERDICT_REACHED):
                    blind_ids.append(n.npc_id)
                stopped = "npc %d/%d (%s): seek.sh ended with code %s %s: %s" % (
                    k + 1, len(order), n.npc_id, code, why, blind_gap_text(paths))
                break
            if not res.get("endline"):
                stopped = "seek.sh ended with rc %s without a SEEK_END line" % code
                break
            if not seek_go_on(code, why, res.get("back", "")):
                stopped = "seek.sh ended with code %s (%s)%s" % (code, why,
                                                                 (" back=" + res["back"]) if res.get("back") else "")
                break
            if code == SEEK_MISSED:
                missed.append(n.npc_id)
            elif code == 4:
                # (chase round 2) walked back after a stall / offroute / toofar / timeout: counted as not met
                missed.append("%s(%s)" % (n.npc_id, why))
            if _xy(res.get("pos") or "") is None:
                stopped = "seek.sh ended with code %s but its end position is unknown" % code
                break
    finally:
        tok, what = _read_mark(rm)
        if tok == mytok:
            try:
                os.remove(rm)
            except OSError:
                pass
        if not keep:
            try:
                os.remove(lock)
            except OSError:
                pass
            menu._release_mutex()
        menu.release_barwatch(say, keep=keep, plain=True)
    if stopped:
        say("SEEK-ROUND STOPPED: %s; last known position of the character: %s" % (stopped, lastp or "unknown"))
    if blind_ids:
        say("seek-round %s blindgap: failed with the reason blindgap: %s; %s" % (
            label, ", ".join(blind_ids), blind_gap_text(paths)))
    say("seek-round %s summary: %d of %d NPC(s) run, reached %d: %s; not met %d: %s" % (
        label, done, len(order), len(reached), ", ".join(reached) or "none", len(missed),
        ", ".join(missed) or "none"))
    return 3 if stopped else 0


# ----------------------------------------------------------------- paths

class Paths(object):
    def __init__(self, wowhelper=HERE, data=None, nav=None, logs=None, bash=None):
        self.wowhelper = wowhelper
        self.data = data or os.path.join(wowhelper, "data", "npcmenu")
        self.nav = nav or os.path.join(wowhelper, "data", "nav")
        self.logs = logs or os.path.join(os.path.dirname(wowhelper), "logs", "nav2")
        if bash is None:
            pf = os.environ.get("ProgramFiles", r"C:\Program Files")
            bash = os.path.join(pf, "Git", "bin", "bash.exe")
        self.bash = bash

    def runs_file(self, dry):
        return os.path.join(self.data, "menu_runs_dry.tsv" if dry else "menu_runs.tsv")

    def lock_file(self):
        return os.path.join(self.data, "menu_live.lock")


# ----------------------------------------------------------------- console

def setup_console():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    # A real console gives typed text through the wide-character API; a pipe
    # or the Git Bash window (mintty, not a console) sends UTF-8, which the
    # locale code page (cp950) would turn into garbage in a name search.
    try:
        if not sys.stdin.isatty():
            sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    vt = False
    amb = False
    if os.name == "nt" and sys.stdout.isatty():
        try:
            import ctypes
            k = ctypes.windll.kernel32
            h = k.GetStdHandle(-11)
            mode = ctypes.c_ulong()
            if k.GetConsoleMode(h, ctypes.byref(mode)):
                if k.SetConsoleMode(h, mode.value | 0x0004):
                    vt = True
            cp = k.GetConsoleOutputCP()
            # legacy console with a CJK code page draws ambiguous characters wide
            amb = cp in (932, 936, 949, 950) and not os.environ.get("WT_SESSION")
        except Exception:
            pass
    return vt, amb


# ----------------------------------------------------------------- selftest

def selftest(T):
    fails = []

    def check(name, cond):
        print("%s %s" % ("ok  " if cond else "FAIL", name))
        if not cond:
            fails.append(name)

    check("width ascii", cell_width("abc") == 3)
    check("width cjk", cell_width(u"\u66b4\u98a8\u57ce") == 6)
    check("width fullwidth paren", cell_width(u"\uff08a\uff09") == 5)
    check("width middle dot narrow", cell_width(u"\u00b7") == 1)
    check("width middle dot wide in legacy", cell_width(u"\u00b7", True) == 2)
    check("fit pads", cell_width(fit(u"\u66b4a", 8)) == 8)
    check("fit cuts", cell_width(fit(u"\u66b4\u98a8\u57ce\u66b4\u98a8\u57ce", 7)) == 7)
    check("norm dots", norm_name(u"A\u00b7B") == norm_name(u"a\u2027b"))
    log = ("start 2026-11-25 17:34:08 navdrive visit 4078 --shot (navgo: checks took 6 s)\n"
           "2026-11-25 17:37:35 target 4078 -> visited \n"
           "2026-11-25 17:37:36 distance walked 1142 yd, executor time 208 s\nexit=0 17:37:56\n")
    r = judge_log(log)
    check("judge visited", r["verdict"] == "visited" and r["npc_id"] == "4078"
          and r["walked_yd"] == "1142" and r["seconds"] == "228" and r["driver_exit"] == "0")
    r = judge_log("start 2026-11-24 13:29:35 navdrive visit 4982 --shot\n"
                  "2026-11-24 13:29:55 HARD STOP (level_unknown): inside\nexit=3 13:30:15\n")
    check("judge hard stop", r["verdict"] == "hard_stop" and r["hard_stop"] == "level_unknown")
    r = judge_log("start 2026-11-25 15:22:43 navdrive go 23.9 55.0 --shot\n"
                  "go: failed (noroute: no path)\nexit=1 15:23:52\n")
    check("judge go failed", r["verdict"] == "go_failed" and r["action"] == "go")
    r = judge_log("", navgo_exit=2, stdout_text="navgo: REFUSED: map 1455, not 1453\n")
    check("judge refused", r["verdict"] == "refused" and "1455" in r["reason"])
    r = judge_log("", navgo_exit=3, stdout_text="12:00:00 GAVE UP: the focus was not clear\n")
    check("judge gave up", r["verdict"] == "gave_up")
    check("two clean yes", two_clean([{"action": "visit", "verdict": "visited"},
                                      {"action": "visit", "verdict": "silent"}]))
    check("two clean no", not two_clean([{"action": "visit", "verdict": "visited"},
                                         {"action": "visit", "verdict": "hard_stop", "hard_stop": "x"}]))
    check("posix path", to_posix(r"E:\my.dir\x.sh") == "/e/my.dir/x.sh")
    check("state whitelist", state_class("todo") == "never" and state_class("Skip") == "blocked"
          and state_class("") == "unknown" and state_class("avoid") == "unknown")
    check("busy rule ignores bash -c text",
          busy_names([("bash.exe", 'bash.exe -c "tail navgo.sh"')]) == [])
    check("busy rule sees navgo_wait.sh",
          busy_names([("bash.exe", "bash.exe /e/x/navgo_wait.sh a.txt visit 1")]) == ["navgo_wait.sh"])
    check("two clean skips a refused start",
          two_clean([{"action": "visit", "verdict": "visited"}, {"action": "visit", "verdict": "refused"},
                     {"action": "visit", "verdict": "visited"}]))
    res, lg = batch_results(
        "start 2026-11-25 10:00:00 navdrive campaign --ids 1,2,3 --revisit (navgo: x)\n"
        "2026-11-25 10:00:05 next target 1 A (tier 0)\n"
        "2026-11-25 10:00:30 target 1 -> visited \n"
        "2026-11-25 10:00:30 time account 1: visited, total 25.0 s = walking 20.0 + other executor "
        "steps 1.0 + standing 4.0; 1 leg(s), 80 yd\n"
        "2026-11-25 10:00:40 next target 2 B (tier 0)\n"
        "2026-11-25 10:00:50 HARD STOP (wedged): stuck\nexit=3 10:01:00\n", ["1", "2", "3"])
    check("batch results", [r["verdict"] for r in res] == ["visited", "hard_stop", "not_run"]
          and res[0]["seconds"] == "25" and res[0]["walked_yd"] == "80" and lg["stop"] == "hard_stop"
          and res[1]["hard_stop"] == "wedged" and res[1]["seconds"] == "10")
    ia = ("2026-11-25 23:35:36 npc 4078 C: interact2 -> silent (interact2 result=silent npc=4078 "
          "win=0x0000 how=click clicked_target=1 dist_yd=3.02 soft_seen=0 target=%s soft=0)\n"
          "2026-11-25 23:35:36 NOTICE: target 4078 was visited before; this pass ended %s (): "
          "the state stays visited (revisit_failed noted)\n")
    r = find_target_result(ia % ("4078", "silent"), "4078")
    check("revisit silent on the hard target reached", r["verdict"] == "silent"
          and r["sub_state"] == "revisit_silent")
    r = find_target_result(ia % ("0", "silent"), "4078")
    check("revisit silent without the hard target failed", r["verdict"] == "revisit_failed")
    r = find_target_result(ia % ("4078", "unreached"), "4078")
    check("revisit unreached failed", r["verdict"] == "revisit_failed" and r["sub_state"] == "unreached")
    check("ui text loaded", T.has("title_main"))
    # (menu b3) hand script output: one line per NPC, the last one wins
    ho = ("03:00:01 route_A.txt: walk2 result=arrived\n03:00:10 npc 5498: interact2 result=window x\n"
          "03:00:20 npc 331: \n03:00:30 npc 5498: interact2 result=silent y\n03:00:40 npc 9: interact2 result=window\n")
    hp = parse_hand_output(ho, set(["5498", "331"]))
    check("hand output parsed", [(a, b) for a, b, c in hp] == [("5498", "silent"), ("331", "noresult")])
    check("hand verdicts", hand_verdict("window")[0] == "reached" and hand_verdict("silent")[0] == "reached"
          and hand_verdict("unreached") == ("failed", "unreached"))
    check("hand ui texts", T.has("action_hand") and T.has("mark_hand") and T.has("class_hand"))
    # (review) hand script paths: only plain relative paths inside wowhelper/
    wh = os.path.dirname(os.path.abspath(__file__))
    check("hand script path inside", hand_script_path(wh, "hand_1126/x.sh") == os.path.realpath(os.path.join(wh, "hand_1126", "x.sh")))
    check("hand script path refused", all(hand_script_path(wh, v) is None for v in (
        "", "../x.sh", "hand_1126/../../x.sh", "/e/x.sh", "E:/x.sh", "C:\\x.sh", "\\\\srv\\x.sh", "a\\..\\..\\x.sh")))
    # (menu b5) the end line of route_talk.sh v2, positions, distances, the round mark
    rt = "x\nnpc 1: interact2 result=window\nROUTE_TALK_END code=5 why=notback pos=51.2,44.3\n"
    check("route_talk end line", parse_rt_end(rt) == (5, "notback", "51.2,44.3") and parse_rt_end("x") is None)
    check("last line", last_line(rt) == "ROUTE_TALK_END code=5 why=notback pos=51.2,44.3" and last_line("") == "")
    check("last position", last_pos("a pos=1.5,2.5 b at 3.25,4.75\n") == "3.25,4.75" and last_pos("none") == "")
    check("yd between", abs(yd_between((50.0, 40.0), (51.0, 41.0)) - (17.7 ** 2 + 11.8 ** 2) ** 0.5) < 1e-9)
    check("round mark tokens", round_mark_alive("", "x") is False and round_mark_alive("junk", "x") is True
          and round_mark_alive("123", "x", run=lambda *a, **k: subprocess.CompletedProcess(a, 1)) is False)
    check("hand ui texts b5", all(T.has(k) for k in ("mark_hand_verified", "detail_hand_route", "detail_hand_first",
                                                     "report_tally_menu_goal", "hand_end_line")))
    # (menu b6) the planner's MESHPLAN line and the runner's MESHGO_END line
    pl = parse_meshplan("x\nMESHPLAN npc=7 ok=1 start=51.2,44.3 start_kind=known_point len_yd=128 up=1 down=0 doors=1 "
                        "route=r.txt npc_xy=52.0,45.0 npc_z=99.5 stand=51.9,45.1\n", "7")
    check("mesh plan line", pl["ok"] and pl["start"] == (51.2, 44.3) and pl["doors"] == "1" and pl["route"] == "r.txt")
    check("mesh plan bad numbers", parse_meshplan("MESHPLAN npc=7 ok=1 start=nan,1\n", "7")["why"] == "badstart")
    check("mesh plan refused", parse_meshplan("MESHPLAN npc=7 ok=0 why=nofloor\n", "7")["why"] == "nofloor"
          and parse_meshplan("MESHPLAN npc=8 ok=1 start=1,2\n", "7")["why"] == "noplanline"
          and parse_meshplan("MESHPLAN npc=7 ok=1 start=x\n", "7")["why"] == "badstart")
    ge = parse_meshgo_end("a\n12:00 MESHGO_END code=1 why=notalk npc=7 result=none pos=51.2,44.3 replans=2\n")
    check("meshgo end line", ge == {"code": 1, "why": "notalk", "npc": "7", "result": "none", "pos": "51.2,44.3",
                                    "replans": "2"} and parse_meshgo_end("MESHGO_END code=x") is None)
    check("mesh ui texts b6", all(T.has(k) for k in ("action_mesh", "mark_mesh", "class_mesh", "detail_mesh_missing",
                                                     "mesh_plan_line", "report_tally_mesh",
                                                     "report_tally_goal_left_mesh")))
    # (menu b7) the planner's SEEKPLAN / SEEKWALKERS lines, the runner's SEEK_END line, the texts
    sp = parse_seekplan("loading\nSEEKPLAN npc=3520 ok=1 mode=loop start=60.1,57.2 start_kind=known_point join=60.2,57.3 "
                        "approach_yd=12.0 loop_yd=799.7 period_s=646 chunks=40 traverse_s=501 worst_meet_s=220 "
                        "limit_s=602 plan=E:/x/p\n", "3520")
    check("seek plan line", sp["ok"] and sp["start"] == (60.1, 57.2) and sp["mode"] == "loop" and sp["plan"] == "E:/x/p"
          and sp["worst_meet_s"] == "220" and sp["limit_s"] == "602")
    check("seek plan refused", parse_seekplan("SEEKPLAN npc=7 ok=0 why=no_waypoints\n", "7")["why"] == "no_waypoints"
          and parse_seekplan("SEEKPLAN npc=8 ok=1 start=1,2 plan=p\n", "7")["why"] == "noplanline"
          and parse_seekplan("SEEKPLAN npc=7 ok=1 start=1,2\n", "7")["why"] == "noplandir"
          and parse_seekplan("SEEKPLAN npc=7 ok=1 start=nan,2 plan=p\n", "7")["why"] == "badstart")
    se = parse_seek_end("x\nSEEK_END code=6 why=loop_walked npc=8666 result=none pos=55.1,60.2 chunks=53 secs=640\n")
    check("seek end line", se == {"code": 6, "why": "loop_walked", "npc": "8666", "result": "none", "pos": "55.1,60.2",
                                  "chunks": "53", "secs": "640", "back": ""} and parse_seek_end("SEEK_END code=x") is None
          and parse_seek_end("MESHGO_END code=0 why=done npc=1 result=window") is None)
    se2 = parse_seek_end("SEEK_END code=4 why=walk_offroute npc=11827 result=none pos=38.7,62.2 chunks=6 secs=90 "
                         "back=ok\n")
    check("seek end line with back (chase round 2)", se2 is not None and se2["back"] == "ok"
          and seek_go_on(4, "walk_offroute", "ok") and not seek_go_on(4, "walk_offroute", "failed")
          and not seek_go_on(4, "walk_offroute", "") and not seek_go_on(4, "look_dead", "ok")
          and not seek_go_on(5, "notback_stall", "failed") and seek_go_on(6, "loop_walked", "")
          and seek_go_on(0, "reached", "failed"))
    check("seek walkers line", parse_seekwalkers("SEEKWALKERS area=11827,11828 patrol=-\n") == (
        set(["11827", "11828"]), set()) and parse_seekwalkers("x") is None)
    check("seek ui texts b7", all(T.has(k) for k in ("action_seek", "seek_plan_line", "seek_end_line", "note_tag",
                                                     "detail_note", "note_state_absent", "note_state_nointeract",
                                                     "report_tally_goal_absent", "confirm_mesh_norecord")))
    # (menu b8) not-runnable NPCs (npc_notes.tsv absent / timed)
    check("notrun states", NOTRUN_STATES == ("absent", "timed") and NOTE_NOINTERACT not in NOTRUN_STATES)
    check("notrun ui texts b8", all(T.has(k) for k in ("note_state_timed", "notrun_tag", "list_legend_notrun",
                                                       "refuse_notrun", "detail_notrun", "detail_back",
                                                       "report_tally_goal_notrun", "report_notrun_part",
                                                       "report_notrun_sep")))
    check("grey codes", GREY_ON == "\x1b[90m" and GREY_OFF == "\x1b[0m")
    # (travel, 2026-12-02) the end lines of the routes' scripts and their texts
    te = parse_travel_end("start 2026-12-02 22:00:00 travel tram x (menu)\n22:03:00 C: 22:03:00.1 END ARRIVED Ironforge\n"
                          "TRAVEL_END code=0 why=arrived pos=76.3000,51.2000 map=1455\nexit=0 22:03:01\n", 0)
    check("travel end arrived", te["kind"] == "arrived" and te["map"] == 1455 and te["pos"] == "76.3000,51.2000")
    te = parse_travel_end("REFUSED: ../logs/nav2/nav_blind.flag exists; nothing sent\nexit=3 22:00:01\n", 3)
    check("travel end refused", te["kind"] == "refused" and te["key"] == "blindgap")
    te = parse_travel_end("22:01:00 D: start connector 5.20 yd to the recorded line\n"
                          "22:01:00 END STOPPED: D: start connector 5.20 yd on unknown ground (limit 3.0)\n", 1)
    check("travel end stopped before a walk", te["kind"] == "refused" and te["key"] == "troffroad")
    te = parse_travel_end("22:01:00 C: walk2 result=arrived\n22:02:00 END STOPPED: E: route length 900 yd\n", 1)
    check("travel end stopped after a walk", te["kind"] == "stopped" and te["key"] == "trroute")
    check("travel ui texts", all(T.has(k) for k in ("travel_group", "travel_go", "travel_count", "travel_here_note",
                                                     "travel_res_arrived", "travel_res_refused", "travel_res_stopped",
                                                     "prompt_back_travel", "prompt_back_travel_o", "tphase_run",
                                                     "tphase_end", "retry_line_rez_travel"))
          and all(T.has("why_%s_what" % k) and T.has("why_%s_do" % k) for k in TRAVEL_KEYS))
    print("selftest: %d failed" % len(fails))
    return 1 if fails else 0


# ----------------------------------------------------------------- main

def _cli_menu_class(live):
    """Use the passive monitor for both CLI entry points, exactly once."""
    if not live or getattr(Menu, "reports_pauses", False):
        return Menu
    # Direct script launch: let the adapter inherit this exact module's Menu.
    if __name__ == "__main__":
        sys.modules.setdefault("navmenu", sys.modules[__name__])
    from navmenu_report import ReportingMenu
    return ReportingMenu


def main(argv=None):
    ap = argparse.ArgumentParser(description="NPC walking menu (dry run unless --live)")
    ap.add_argument("--live", action="store_true", help="really start walks through navgo_wait.sh "
                    "(needs a real Windows console)")
    ap.add_argument("--live-without-console", action="store_true",
                    help="with --live, for an unattended caller: allow it without a real console; "
                    "Ctrl+C cannot abort a walk there")
    ap.add_argument("--lines", action="store_true", help="typed numbers only (no arrow keys)")
    ap.add_argument("--report", action="store_true", help="last results per NPC")
    ap.add_argument("--dry", action="store_true", help="with --report: read menu_runs_dry.tsv")
    ap.add_argument("--replay", metavar="LOG", help="judge an existing driver log")
    ap.add_argument("--action", choices=["visit", "go"], help="with --replay")
    ap.add_argument("--npc", help="with --replay: the npc id")
    ap.add_argument("--navgo-exit", type=int, help="with --replay or --batch-record")
    ap.add_argument("--stdout", help="with --replay: navgo's stdout file")
    ap.add_argument("--batch-record", metavar="LOG",
                    help="record each NPC of a campaign log as one visit row (no row for not_run)")
    ap.add_argument("--ids", help="with --batch-record: the npc ids of the campaign, in order")
    ap.add_argument("--batch-command", help="with --batch-record: the command column (default batch)")
    ap.add_argument("--hand-record", action="store_true",
                    help="with --npc and --result [--note]: record one hand visit made outside the menu")
    ap.add_argument("--result", help="with --hand-record: the interact2 result word (window, silent, ...)")
    ap.add_argument("--note", default="", help="with --hand-record: free text kept in the reason")
    ap.add_argument("--hand-round", action="store_true",
                    help="(menu b5) replay the hand routes group by group, nearest start next; "
                    "plan only unless --live; with --ids or --unverified")
    ap.add_argument("--unverified", action="store_true",
                    help="with --hand-round: only NPCs whose route no replay from the menu has reached yet")
    ap.add_argument("--label", help="with --hand-round: a name for its log logs/nav2/menu_handround_<label>.txt")
    ap.add_argument("--from", dest="start_from", metavar="X,Y",
                    help="with --hand-round: where the character stands (the first group is the nearest)")
    ap.add_argument("--fast", action="store_true",
                    help="(menu b9) with --hand-round: early launcher start, 3D map transfers between groups, walk "
                    "back after a stalled way in (see --fast-parts); without it the round is the b8 round")
    ap.add_argument("--fast-parts", metavar="LIST",
                    help="with --fast: some of early,transfer,recover,home (default all four)")
    ap.add_argument("--water-src", metavar="FILE",
                    help="(menu b10) --hand-round: water cells for the transfer checks (default data/nav/1453/mmwater.tsv)")
    ap.add_argument("--water-ignore", metavar="FILE",
                    help="(menu b10) --hand-round: water cells to drop (columns x y reason; cell lists only)")
    ap.add_argument("--mesh-round", action="store_true",
                    help="(menu b6) routes on the 3D map, nearest start next; plan lines only unless --live; "
                    "with --ids or --missing")
    ap.add_argument("--missing", action="store_true",
                    help="with --mesh-round: every open NPC neither the program nor a verified hand route reached")
    ap.add_argument("--seek-round", action="store_true",
                    help="(menu b7) meet walking NPCs (seek.sh), nearest plan start next; plan lines only unless "
                    "--live; with --ids or --walkers")
    ap.add_argument("--walkers", action="store_true",
                    help="with --seek-round: every open NPC that walks (way points or an area walker), except those "
                    "npc_notes.tsv marks absent, timed or nointeract, those already reached and [round:skip] ones")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--data-dir")
    ap.add_argument("--nav-dir")
    ap.add_argument("--logs-dir")
    ap.add_argument("--bw-after", type=int, metavar="PID", help=argparse.SUPPRESS)     # (menu int7b, item 1)
    ap.add_argument("--bw-dir", help=argparse.SUPPRESS)                                # (menu int7b, item 1)
    a = ap.parse_args(argv)
    # (avoid_named fix round 1, F3) the setting of one named start is never inherited by any program the menu starts
    # (every Popen without its own env inherits os.environ); the named start sets it again for itself (_env extra)
    os.environ.pop(NAMED_ENV, None)

    if a.bw_after is not None:
        # (menu int7b, item 1) the helper of a forced leave (Menu._bw_after_leave): no console, no menu, no key
        return bw_after(Paths(wowhelper=a.bw_dir or HERE, data=a.data_dir, nav=a.nav_dir, logs=a.logs_dir), a.bw_after,
                        owner=os.environ.get("NAVMENU_BW_OWNER", ""), logpath=os.environ.get("NAVMENU_BW_LOG", ""))

    vt, amb = setup_console()
    paths = Paths(data=a.data_dir, nav=a.nav_dir, logs=a.logs_dir)
    T = UiText(os.path.join(paths.data, "ui_text.tsv"))

    if a.selftest:
        return selftest(T)

    if a.hand_record:
        try:
            sys.stdout.reconfigure(newline="\n")
        except Exception:
            pass
        return hand_record(paths, a.npc, a.result, a.note)

    if a.batch_record is not None:
        if a.replay:
            print("batch-record error: --batch-record and --replay together")
            return 2
        try:
            # a shell script parses these lines: LF only (Windows writes CR LF)
            sys.stdout.reconfigure(newline="\n")
        except Exception:
            pass
        return batch_record(a.batch_record, a.ids, paths, command=a.batch_command,
                            navgo_exit=a.navgo_exit)

    if a.replay:
        p = a.replay
        if not os.path.exists(p) and os.path.exists(os.path.join(paths.logs, p)):
            p = os.path.join(paths.logs, p)
        text = Menu._read(p)
        so = Menu._read(a.stdout) if a.stdout else ""
        res = judge_log(text, action=a.action, npc_id=a.npc,
                        navgo_exit=a.navgo_exit, stdout_text=so)
        print("replay %s" % p)
        for k in ("action", "npc_id", "verdict", "sub_state", "hard_stop", "driver_exit",
                  "seconds", "walked_yd", "complete", "reason"):
            print("  %-11s %s" % (k, res[k]))
        for ln in verdict_lines(res, T):
            print(ln)
        return 0

    try:
        data = MenuData(paths.data, paths.nav, T)
    except IOError as e:
        print(T("err_no_data", file=str(e)))
        return 2
    except DataUnreadable as e:
        print(T("err_data_unreadable", file=e.path))    # (menu int8, F17) one plain line, no traceback
        return 2

    if a.hand_round:
        try:
            sys.stdout.reconfigure(newline="\n")
        except Exception:
            pass
        fast = None
        if a.fast:
            fast = parse_fast_parts(a.fast_parts)
            if fast is None:
                print("hand-round error: --fast-parts: some of %s, separated by commas" % ",".join(FAST_PARTS))
                return 2
        elif a.fast_parts:
            print("hand-round error: --fast-parts needs --fast")
            return 2
        for wf in (a.water_src, a.water_ignore):
            if wf and not os.path.isfile(wf):
                print("hand-round error: no such file: %s" % wf)
                return 2
        return hand_round(paths, data, T, ids_text=a.ids, unverified=a.unverified, live=a.live,
                          label=a.label, start_from=a.start_from, fast=fast, water_src=a.water_src,
                          water_ignore=a.water_ignore, menu_class=_cli_menu_class(a.live))

    if a.mesh_round:
        try:
            sys.stdout.reconfigure(newline="\n")
        except Exception:
            pass
        return mesh_round(paths, data, T, ids_text=a.ids, missing=a.missing, live=a.live, label=a.label,
                          start_from=a.start_from, menu_class=_cli_menu_class(a.live))

    if a.seek_round:
        try:
            sys.stdout.reconfigure(newline="\n")
        except Exception:
            pass
        return seek_round(paths, data, T, ids_text=a.ids, walkers=a.walkers, live=a.live, label=a.label,
                          start_from=a.start_from, menu_class=_cli_menu_class(a.live))

    if a.report:
        try:
            # (menu int8, F04) paths: the list's own status words (the route files' times) for the menu-goal line
            lines = report_lines(data, T, paths.runs_file(a.dry), amb, logs_dir=paths.logs, paths=paths)
        except DataUnreadable as e:
            print(T("report_runs_unreadable", file=e.path))     # (menu int8, F18) one plain line, no traceback
            return 2
        for ln in lines:
            print(ln)
        return 0

    if a.live and not live_console_ok():
        if not a.live_without_console:
            print(T("err_live_no_console"))
            return 2
        print(T("warn_live_no_console"))
    keys = make_keys(a.lines)
    cols = None
    try:
        if sys.stdout.isatty():
            cols = shutil.get_terminal_size((120, 25)).columns
    except Exception:
        cols = None
    create = _cli_menu_class(a.live)
    menu = create(data, T, keys, live=a.live, paths=paths,
                  clear=vt and not keys.line_mode, amb_wide=amb, cols=cols)
    menu.no_console = bool(a.live and not live_console_ok())    # (menu int8, F24) Ctrl+C cannot stop a walk here
    menu.wrap = True        # (menu int8, F23) no line wider than the console (Menu.wrap_screen)
    menu.pos_reader = menu_pos_reader(paths)    # (menu ui6) one read-only position read when the menu opens
    try:
        menu.run()
    except Exception:       # noqa - (menu int6, M07) any crash: the screen stays for the main session
        crash_screen(T, paths.logs, traceback.format_exc())
        return CRASH_EXIT
    if T.missing:
        print("missing ui_text keys: " + ", ".join(sorted(T.missing)))
    return 0


def crash_screen(T, logs_dir, tb, read=None, out=None, now=None):
    """(menu int6, M07) The menu crashed: one plain line, the traceback, the file it was saved to
    (logs/nav2/menu_crash_<MMDD_HHMMSS>.txt), then it waits for Enter so that the window does not vanish. Never
    raises. Returns the file path ('' when it could not be written)."""
    out = out or (lambda s_: (sys.stdout.write(s_ + "\n"), sys.stdout.flush()))
    stamp = datetime.datetime.fromtimestamp(now if now is not None else time.time()).strftime("%m%d_%H%M%S")
    path = os.path.join(logs_dir, "menu_crash_%s.txt" % stamp)
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(tb)
    except (OSError, TypeError):
        path = ""
    try:
        out("")
        out(T("crash_head"))
        out(tb.rstrip())
        if path:
            out(T("crash_saved", file=path))
        out(T("crash_enter"))
        (read or input)()
    except BaseException:       # noqa - EOF, Ctrl+C: the screen was shown
        pass
    return path


if __name__ == "__main__":
    sys.exit(main())
