#!/usr/bin/env python3
# -*- coding: ascii -*-
"""navmap.py - NAV2 map: observation logs, grid cache, A* planner, route files, render.

Contract: NAV2_SPEC.md sections 2, 4 and 6.

Storage (all under data/nav/<mapId>/, plain TSV with a header line):
  walked.tsv      append-only  executor samples      seg t x y src flags
  stalls.tsv      append-only  stalls                t x y heading src note
  water.tsv       append-only  water observations    t x y r_yd kind src  (swim; old minimap rows)
  mmwater.tsv     append-only  minimap water cells   t x y seen_yd src  (src ends :in / :out)
  mmcover.tsv     append-only  minimap checked here  t x y src  (track of legs run with a known scale)
  retract.tsv     append-only  discarded cell srcs   t src reason  (cells placed with a wrong scale)
  void.tsv        append-only  minimap void cells    t x y r_yd src
  falls.tsv       append-only  falls                 t x0 y0 x1 y1 src note  (walk2 / backoff / interact2
                               result=fall; HAZARD at x0,y0 unless note or src says nohazard: an interact2 fall
                               above a floor that must stay usable, covered by its nostep circle instead)
  stepdown.tsv    append-only  step-downs            t x0 y0 x1 y1 ms heading src kind longest_ms
                               (displacing FALLING rows without result=fall; kind step | stairs)
  contacts.tsv    append-only  wall contacts         t x y src  (inferred where the character slid along a wall)
  spots.tsv       append-only  NPC standing spots    t npc_id x y facing src event
  learned_spots.tsv append-only spots learned from windows of other NPCs (interact2 wrong_npc=, and
                               `navdrive.py learnspots` from drive.log)   npc_id x y source t
  open.tsv        append-only  minimap ground seen   t x y cls clear_yd seen_yd src  (section 11: cls G = ground
                               region connected to the character, from walk2_<n>_ground.txt and mmscan looks;
                               W / V / X / E rows of a newer look or an edgeahead remove OPEN there)
  nogo.tsv        hand edited  no-go shapes          kind coords reason
                               circle: "x y r_yd"    poly: "x1 y1 x2 y2 ..." (map percent) -> HAZARD
                               wcircle / wpoly: same shapes, known water -> WATER (5 yd buffer)
                               noexplore: "x y r_yd" (circle) or "x1 y1 x2 y2 x3 y3 ..." (polygon):
                               UNKNOWN cells inside are never planned over; SEED / VERIFIED stay usable
                               field: "x y r_yd": an obstacle field (section 11.2, added by the driver after two
                               touches close together): HAZARD like circle, never entered or crossed
                               nostep: "x y r_yd": interact2 gets max steps 0 and no sidestep / other-line hop
                               is tried inside (two floors; same treatment as a level-ambiguous place)
                               levels: "x y r_yd" or polygon (round 16): several floors over the same map
                               position; inside, only consecutive nodes of one recorded line are connected (no
                               junction / crossing / bridge / side hop), routes replay the recorded nodes as they
                               are (narrow, never explore), the start floor comes from continuity and a stand point
                               only from proof; everything nostep implies applies too
  portals.tsv     append-only  portals (round 16)    t x0 y0 x1 y1 heading src note  (a teleport inside one map:
                               directed graph edge 'tp' from the line ending at x0,y0 to the line starting at x1,y1)
  demo_stands.tsv append-only  demonstrated stand points (round 16)  npc_id x y heading window src  (round 17:
                               window=1 = where an NPC window first showed that id; window=0 = a stop >= 2 s with
                               a non-hostile, living target and no window (weak); per npc+src the last window=1 row
                               wins, else the last window=0 row within 5 yd of a listed position; none beyond 12 yd)
  joins.tsv       hand edited  same-floor joins (round 17)  x0 y0 x1 y1 note  (both ends snap to the nearest line
                               node within 1.5 yd; the two nodes are joined both ways, also inside a levels zone)
  stepdown_hops.tsv derived    step-downs proven to be hops on level ground (round 17, rewritten by `seed`)
                               x0 y0 x1 y1 src evidence air_ms lat_yd dir pass_src pass_t note  (x0..src = the
                               stepdown.tsv row, demo rows only; walkable both ways)
  seed.tsv        derived      seed samples from the user's recorded walks (rewritten by `seed`; optional column
                               `in` = INDOORS bit 1/0 from trails that carry flags, empty otherwise)
  seed_spots.tsv  derived      standing spots proven by the recorded walks (rewritten by `seed`)
  water_mask.tsv  derived      water cells from a world-map picture (rewritten by `watermask`)
The grid (1 yd cells) is a cache rebuilt from these files (NavMap.build()).

Commands:
  python navmap.py extract                       sessions -> data/nav/trace (sanitized)
  python navmap.py seed      [--map 1453]
  python navmap.py stats     [--map 1453]
  python navmap.py plan      x0 y0 x1 y1 [--explore] [--verified] [--out route.txt] [--map 1453]
  python navmap.py render    [--box x0 y0 x1 y1] [--ppy 2] [--route f] --out f.png [--map 1453]
  python navmap.py watermask --image f.png --cal PX PY MX MY --cal PX PY MX MY
                             [--test "b >= r + 8 and b < 90"] [--preview f.png] [--map 1453]
  python navmap.py ingest    <walk2 csv> [--result "<result line>"] [--map 1453]
  python navmap.py cells     <file> --kind water|void [--map 1453]
  python navmap.py ambiguous [--map 1453]       stand points of every target and the level test (sends nothing)
  python navmap.py demo      <hudlog.csv> [--tag name] [--dry-run] [--force]   a hand-walked hudlog demo -> trail,
                             step-downs, portals, demonstrated stand points, scale fit (round 16; all maps in it)
  python navmap.py extract   [--list] [--since "YYYY-mm-dd[ HH:MM]"] [--only <tag part>]   (round 16 E.1)
Map coordinates are map percent (x east, y south); headings 0 = east, 90 = south.
Section 9: level_check / level_pieces / stand_options (level-ambiguous places, one stand point per piece).
Section 11: cells seen as connected ground in at least OPEN_MIN_SRC observations (each walk2 ground file and
each mmscan look is one) from within OPEN_SEE_YD are OPEN (m.open, not a cell class: known ground stays what it
is); plan(explore=True) uses known + OPEN ground only, never UNKNOWN cells (exploring by touch is gone).
Section 10 (the user's ruling): every segment is run, except the last LAST_WALK yd of a plan to an NPC's
stand point (final_walk) and connector / unknown-ground (explore) segments; every planned point carries "why"
(npc | connector) and plan lines end with walk_yd=<n> run_yd=<m> (npc <a>, connector <b>).
Round 18: a first-pass seed segment near water that a recorded pass the other way covers (seed_two_way) is flagged
explore + noedge (the executor's edge test off, everything else of explore on; route point flag noedge needs the
executor of C# round 17 or later) and is cut like seed ground (two_way). Round 33: the segment may lie on either of
the two passes (the nearer within SEED_ON_LINE_YD, the other within seed_two_way_yd), not only on the one walked in
its direction; a segment the executor's own clean track covers (own_covers_segment) is no first pass over seed ground.
Standard library + Pillow only.
"""
from __future__ import print_function

import argparse
import bisect
import csv
import gc
import glob
import heapq
import json
import math
import os
import sys
import threading
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
if not (os.path.isabs(HERE) and os.path.isfile(os.path.join(HERE, "navmap.py"))):
    # every data path hangs off HERE: a relative or drive-relative HERE (e.g. "E:folder...") would create
    # data folders somewhere else on the drive
    raise SystemExit("navmap: HERE=%r is not the absolute folder of navmap.py; refusing to run" % HERE)
NAVROOT = os.path.join(HERE, "data", "nav")
TRACEDIR = os.path.join(NAVROOT, "trace")

# ---------------------------------------------------------------------------
# constants
# ---------------------------------------------------------------------------

# yards per map unit; corrected values go into data/nav/scales.tsv (map sx sy note)
DEFAULT_SCALES = {1453: (17.7, 11.8), 1429: (34.7, 23.1), 2521: (55.625, 37.083)}

UNKNOWN, SEED, VERIFIED, BLOCKED, WATER, HAZARD = 0, 1, 2, 3, 4, 5
CLASS_NAMES = {UNKNOWN: "UNKNOWN", SEED: "SEED", VERIFIED: "VERIFIED", BLOCKED: "BLOCKED",
               WATER: "WATER", HAZARD: "HAZARD"}
OPEN_COLOR = (52, 58, 70)
CLASS_COLORS = {UNKNOWN: (28, 28, 28), SEED: (190, 160, 60), VERIFIED: (70, 200, 90),
                BLOCKED: (220, 40, 40), WATER: (40, 90, 230), HAZARD: (200, 60, 200)}

BRUSH_SEED = 1.0          # yd: cells within this distance of a walked segment become known
BRUSH_EXEC = 0.75        # smaller than the seed brush: must not reach through a wall the character touched
STALL_AHEAD = 1.0         # spec: BLOCKED disc of 0.7 yd centred 1 yd ahead of a stall
STALL_R = 0.7
STALL_SOFT_R = 2.5        # extra cost around a stall disc (explore only, unknown cells)
STALL_SOFT_COST = 4.0
WALL_HALF = 4.0          # yd: assumed wall half-length across a stall heading (soft cost only)
WALL_JOIN = 3.0          # yd: two stalls closer than this are joined by an assumed wall
WALL_SOFT = 150.0        # extra cost per cell on an assumed wall, at the stall (falls off along the wall)
WALL_JOIN_COST = 100.0   # extra cost per cell on the line joining two stalls
FALL_R = 1.2
WATER_BUF = 5.0           # yd; unknown cells inside it are never planned over
OBST_RANGE = 2.0          # yd; cost penalty near BLOCKED / WATER / HAZARD
KCLEAR_CAP = 4.0

COST_VERIFIED = 1.0
COST_SEED = 1.25
COST_UNKNOWN = 3.0
EDGE_UNKNOWN_COST = 3.0   # unknown cell touching known ground (leave known ground at its ends)
BRUSH_ONLY_K = 1.0        # known cell the character's centre never crossed (only inside the brush)
CONTACT_CLEAR = 0.8       # yd: anchors are pushed this far from wall contacts
MID_K = 0.4               # per yd of missing clearance below 2 yd
WATER_K = 2.0             # at the water edge, falls to 0 at WATER_BUF
OBST_K = 0.7

SEG_MAX = 30.0            # longest polyline segment (yd)
MAX_DEV = 0.9             # simplified segment stays this close to the cell path (yd)
RUN_CLEAR = 1.0           # min clearance (yd) on a segment for run
RUN_WATER = 5.0           # no run within this distance of water
NARROW_WATER = 3.0
NARROW_OBST = 1.0
NARROW_KCLEAR = 0.5       # known-ground segment touching the edge of the known corridor
WALK_OBST = 1.5
LAST_WALK = 4.0           # last yards to the goal are walked
STOP_TURN = 35.0          # degrees: turn in place at sharper corners (the recorded line turns there)
# trajectory graph for known ground
NODE_STEP = 1.0           # yd between graph nodes along a walked line
JOIN_YD = 0.7             # two lines are joined only where their points are closer than this
LOOP_GAP_YD = 3.0         # parts of the same line join only if this far apart along the line
JOIN_COST = 0.2           # extra cost for changing line at a junction
CORNER_DEV = 0.25         # route points stay this close to the recorded line
FAIL_YD = 0.7             # a stall on known ground fails the edges this close with a similar direction
FAIL_DEG = 45.0
SIDE_OK_YD = 2.5          # side clearance at which a recorded line costs nothing extra
SIDE_K_MAX = 1.8          # cost factor at 0 yd side clearance
WATER_SIDE_K_MAX = 2.5    # extra factor with water 0.5 yd to the side (1.0 at 3 yd)
XFER_MAX_YD = 4.0         # bridge deck: sideways transfer between recorded lines
XFER_K = 2.0
JUMP_RUNUP_YD = 1.5       # at least this much run segment before a jump point (the executor jumps only running)
RUN_PACE_YDS = 5.5        # yd/s: the executor's own track at this speed or faster counts as "passed at run pace"
EXPLORE_MIN_CLEAR_YD = 1.5  # section 11.4: OPEN cells narrower than this are never walked or a goal
JUMP_WATER_YD = 6.0       # round 9: no planned jump with known water this near (the executor's JumpWaterYd)
AGAINST_COST_YD = 80.0    # round 14b: extra route cost of an UNPROVEN crossing against a step-down's direction
OWN_CROSS_TOL_YD = 0.3
OWN_CROSS_COVER = 0.5     # round 14b: ... and when the edges of one executor segment cover half the episode's length    # round 14: an executor edge proves a step-down only when it passes within this of it
SPARSE_CYCLE_MS = 150.0   # a FALLING episode with a control cycle above this (sparse frames) is never a drop
FIELD_TOUCH_YD = 0.7      # section 11.4: a line passing within this of a field's touch is "a line the touch happened on"
OPEN_SEE_YD = 35.0        # section 11: ground seen from within this distance counts towards OPEN
OPEN_MIN_SRC = 2          # ... in at least this many observations (frames / files)
OPEN_NEAR_MIN_YD = 7.0    # a cell once seen as not ground (W / V / X / E) is re-opened only by observations from at
                          # least this far: the ring just outside the player arrow (about 6 yd) is the region's seed
                          # and showed ground over a shop wall live (2026-11-15, 63.37,75.19)
OPEN_COST = 2.0           # OPEN cells cost twice known ground ...
OPEN_CLEAR_MID = 3.0      # ... plus OPEN_CLEAR_K per yd of clearance below this (keep to the middle)
OPEN_CLEAR_K = 1.5
OPEN_RUN_CLEAR = 2.0      # explore segments run where every OPEN cell has at least this clearance, else walk
LEVEL_R_MIN = 8.0         # level test (section 9): radius in the plane at least this (yd) ...
LEVEL_K = 2.0             # ... a node within it is "far" when the path along known ground is longer than
LEVEL_ADD = 10.0          # LEVEL_K x plane distance + LEVEL_ADD yd (or there is no path)
LEVEL_SRC_YD = 3.0        # the tested point must be this near a node of known ground
LEVEL_MIN_NODES = 1       # far groups of fewer nodes are ignored (scraps of line)
LEVEL_SIDE_YD = 2.0       # level test only: side-by-side passes this close (over known cells) are connected
LEVEL_SIDE_DEG = 30.0     # ... when the two lines run within this angle of each other
CLOSED_HALF_YD = 1.5      # a closed place is a barrier this far to each side across the travel heading
SEED_JOIN_S = 0.3         # recorded-walk samples are joined only when at most this far apart in time ...
EXEC_JOIN_S = 1.0         # (executor rows: control cycles up to about 0.75 s)
JOIN_STEP_YD = 3.2        # ... and in space; a longer step is a gap in the trace (the path is unknown)
REVERSE_OWN_K = 1.5       # back along the executor's own clean track (proven one way)
REVERSE_K = 3.0           # seed edge against its recorded direction, nothing recorded the other way
WALK_REASONS = ("npc", "leave", "connector")   # 11.7 / round 9: also the first yards leaving an NPC   # section 10: the only reasons to walk (last yards to an NPC; off the lines)
DROP_MS = 300.0           # a single displacing FALLING run this long is a drop
DROP_UP_JUMP_MS = 380.0   # going back up a drop this short is a jump candidate; longer drops are one-way
GAP_JOIN_S = 0.6          # a gap this short joins when the motion before and after it is consistent
GAP_FIT_YD = 0.5
PAUSE_STEP_YD = 2.2       # one sample step after standing still (0.2 s at up to 11 yd/s) is joined
DENSE_STEP_YD = 1.6       # an edge from samples at most this far apart is a "dense" recorded line
JUMP_BEFORE_YD = 0.3      # jump point: this far before the stall position, on the recorded line
JUMP_PLACE_YD = 1.0       # a stall within this distance of a jump place belongs to it
JUMP_PAST_YD = 1.5        # a jump succeeded when the track got this far past the stall position
JUMP_DEG = 45.0           # a route uses a jump place when its direction is within this of the jump heading
JUMP_AFTER_YD = 3.0       # a leg with a jump point continues at least this far past it
LEAVE_YD = 2.5            # explore: known ground is left / entered between a graph node and an unknown cell this near
FAIL_BARRIER_YD = 1.5     # half-width of the barrier in front of a known-ground stall (edges crossing it fail)
REACH_TEST_AFTER = 40000  # round 22: a known-ground search that has expanded this many nodes asks the reach test
REACH_KEEP = 8            # round 22: goal reach sets kept per build state

# seed filters
FLIGHT_SPEED = 12.5       # yd/s
FLIGHT_MIN_S = 1.5         # s: shorter fast stretches are timestamp jitter, not flights
FLIGHT_MARGIN = 3.0       # s dropped around fast stretches
GAP_DT = 2.0              # s
GAP_DIST = 2.0            # yd: a longer move after a pause breaks the segment
PREDEATH_S = 90.0         # s dropped before a death (drowning swim, falls)
APPROACH_YD = 15.0
SWIM_V0, SWIM_V1 = 4.0, 5.4   # yd/s: swim (about 4.7) and backpedal (about 4.5) speed
SWIM_MIN_S = 1.5

# round 16 (2026-11-16): hand-walked hudlog demonstrations, multi-floor places, portals
DEMO_STEP_S = 0.2         # demo trail cadence (the trace stream writes about one row per 0.2 s while moving)
DEMO_STILL_YD = 0.05      # a row this close to the last kept one is "not moving" (not written, except at edges)
DEMO_CARRY_YD = 3.0       # carried (ship, lift, tram): speed 0, MOVING clear, and the position moves this far ...
DEMO_CARRY_S = 1.0        # ... over at least this long
DEMO_STAND_S = 2.0        # a stop this long with an NPC targeted is a demonstrated stand point
DEMO_STAND_MOVE_YD = 0.3  # ... "stop" = the position stays within this of where it began
DEMO_WIN_GAP_S = 1.5      # round 17: an NPC id back in the npc column within this is the same window (no new row)
DEMO_WEAK_YD = 5.0        # round 17: a window=0 stand row counts only this near a listed position of its NPC
DEMO_FAR_YD = 12.0        # round 17: a stand row farther than this from every listed position is never chosen
DEMO_FIT_MIN_ROWS = 20    # scale fit only with at least this many rows on a map
PORTAL_MAX_DT_S = 0.3     # portal: consecutive good samples at most this far apart in time ...
PORTAL_MIN_YD = 5.0       # ... and at least this far apart in the plane (same map id)
PORTAL_HEAD_YD = 2.0      # heading of the portal = travel direction over this many yards before the jump
PORTAL_TAXI_S = 1.0       # round 17: no portal when a good row this close before / after the step is ON_TAXI / FLYING
PORTAL_SNAP_YD = 1.5      # the tp edge joins the nodes within this of x0,y0 / x1,y1 ...
PORTAL_DEG = 60.0         # ... the line at x0,y0 must run within this of the portal heading
PORTAL_PUSH_YD = 2.5      # the last point of a portal leg: x0,y0 pushed this far along the heading (into it)
PORTAL_ARRIVE_YD = 4.0    # after a portal leg: within this of x1,y1 = passed; of x0,y0 / the push point = noportal
PORTAL_COST = 1.0         # route cost of the tp edge (the jump itself takes no walking)
TRACE_PORTAL_YD = 5.0     # E.2: a trace step this long ...
TRACE_PORTAL_DT_S = 0.5   # ... within this time (same map, no loading screen, no flight / taxi / ghost) = candidate
APPROACH_SKIP_K = 2.5     # round 24: plan_approach(skip_yd): the direct route on known ground is taken when shorter
APPROACH_SKIP_ADD = 2.0   # ... than K x straight distance + ADD yd
PROVEN_R_YD = 1.0         # round 25: a clean pass crossed the line square to the travel heading within this of a point
PROVEN_DEG = 45.0         # ... running within this of the heading ...
PROVEN_PAST_YD = 1.5      # ... and went on at least this far beyond it (a pass that stalled there is no proof)
PROVEN_SAME_LEG_S = 5.0   # crossings closer in time than this are one leg (one walk split into polylines)
CENTRE_MIN = 3            # round 25: a route node with this many clean executor passes across it (same direction,
CENTRE_R_YD = 1.0         # within this of the node, gone on PROVEN_PAST_YD beyond) moves to their median ...
CENTRE_DEV = 0.08         # ... and the simplified route stays this close to it where the band is narrow
CENTRE_JUMP_YD = 1.5      # no centring this near a jump place (the route keeps to the recorded line there)
CENTRE_KEEP_YD = 3.0      # a moved point is never nearer than this to water / an obstacle than its recorded point
CENTRE_SLOPE = 0.3        # the move changes by at most this per yd along the path (no kinks, no extra stops)
CENTRE_NARROW_YD = 0.8    # passes within this of each other (max - min) are a narrow band: CENTRE_DEV there
CENTRE_TURN_DEG = 20.0    # a path point where the path turns more than this (2 points either side) is not moved
RELIEF_SESSIONS = 3       # round 37 (CR1): a contact is dense with contacts of this many sessions ...
RELIEF_CLUSTER_YD = 0.5   # ... within this of it (itself included)
RELIEF_NEAR_YD = 1.0      # a path point looks at the dense contacts within this ...
RELIEF_ALONG_YD = 0.6     # ... at most this far along the travel direction either way
RELIEF_CLEAR_YD = 0.8     # one side: moved square to the direction until the nearest is this far laterally
RELIEF_MAX_YD = 0.5       # never moved more than this from the recorded point ...
RELIEF_BAND_PAD_YD = 0.1  # ... nor beyond the outermost own clean pass (either direction) on that side plus this
RELIEF_SLOPE = 0.4        # neighbours move with a relieved point: its move less this per yd of path between them
RELIEF_CONTACT_YD = 1.5   # a move never brings the point nearer to another contact within this
LEVEL_START_YD = 3.0      # levels zone: start candidates within this of the character (any floor)
LEVEL_GOAL_YD = 1.5       # levels zone: a proven stand point must lie this near a node of its line
LEVEL_CLEAR_YD = 1.0      # one stretch is "clearly nearer" when it is this much nearer than every other
LEVEL_STRETCH_GAP_YD = 7.0  # candidate nodes of one line farther apart than this along it are separate stretches
LEVEL_PROOF_MATCH_YD = 0.15  # round 46 review: a recorded point of the demo line this near a demo_stands row is
                             # where the person stood with the window open (its time picks the pass)
LEVEL_PROOF_ROW_YD = 0.3  # round 46: a proof row (demo_stands / seed_spots / spots / learned_spots) within this of
                          # the goal point names the line the person stood on with the window open
JOINS_SNAP_YD = 1.5       # round 17: an end of a joins.tsv row snaps to the nearest line node within this
SEED_TWO_WAY_YD = 2.5     # round 18: a recorded line counts as walked both ways where a recorded pass the other way
                          # lies within this (driver: config seed_two_way_yd)
SEED_ON_LINE_YD = 0.7     # round 18: a point / segment lies on a recorded line within this of its edges
BRIDGE_SIDE_YD = 12.0     # round 20: a recorded line with known water within this on BOTH sides is a bridge stretch
                          # (driver: config bridge_side_yd; 12.0 = the value gbridge of _side_clearance is built with)
BRIDGE_MARGIN_YD = 4.0    # round 20: a bridge stretch reaches this far along its line past its last node with water
                          # on both sides (driver: config bridge_margin_yd)
DEMO_SEED_PREFIX = "seed:demo_"  # round 20: seed segments of a dense demonstration recording (`navmap.py demo`)
HOP_TRACK_YD = 0.5        # round 17b: a clean pass / opposite hop lies over the same strip: within this of the chord
HOP_SEARCH_YD = 2.0       # round 17b: tracks up to this far are measured (reported only, never evidence)
HOP_DEG = 30.0            # ... running within this of the chord direction (or of its reverse)
HOP_MIN_MS = 775.0        # ... level-hop airtime band (one FALLING run): jump time on level ground is about
HOP_MAX_MS = 875.0        # 0.825 s; 16 or 17 rows of the 20 Hz hudlog; 50 ms is about 0.4 yd of height

WINDOW_EVENTS = ("MERCHANT_SHOW", "GOSSIP_SHOW", "TRAINER_SHOW", "TAXIMAP_OPENED", "BANKFRAME_OPENED",
                 "QUEST_DETAIL", "QUEST_PROGRESS", "QUEST_COMPLETE", "QUEST_GREETING")
KEEP_EVENTS = set(WINDOW_EVENTS) | {
    "PLAYER_ALIVE", "PLAYER_ENTERING_WORLD", "PLAYER_LEAVING_WORLD", "LOADING_SCREEN_ENABLED",
    "LOADING_SCREEN_DISABLED", "PLAYER_MAP_CHANGED", "TAXIMAP_CLOSED", "PLAYER_REGEN_DISABLED",
    "PLAYER_REGEN_ENABLED", "ZONE_CHANGED", "ZONE_CHANGED_NEW_AREA", "ZONE_CHANGED_INDOORS",
    "PLAYER_LOGIN", "PLAYER_LOGOUT", "MAIL_SHOW", "AUCTION_HOUSE_SHOW"}

# FLAGS1 bits (spec section 3)
F1_POS_VALID, F1_COMBAT, F1_DEAD, F1_GHOST, F1_SWIM, F1_SUBMERGED, F1_FALLING = 0, 4, 5, 6, 7, 8, 9
F1_TAXI, F1_FLYING = 12, 13
F1_INDOORS = 10
F1_DIRTY = (1 << F1_COMBAT) | (1 << F1_DEAD) | (1 << F1_GHOST) | (1 << F1_SWIM) | \
    (1 << F1_SUBMERGED) | (1 << F1_FALLING) | (1 << F1_TAXI) | (1 << F1_FLYING)

MM_NEAR_YD = 25.0         # minimap water seen from farther away is drawn only (no buffer, no cost)
COVER_YD = 40.0           # an explore leg needs a minimap observation within this distance of every point
STEPDOWN_HDR = ["t", "x0", "y0", "x1", "y1", "ms", "heading", "src", "kind", "longest_ms"]
FALL_MOVE_YD = 0.05       # a FALLING row counts only if the position moved this much in about FALL_MOVE_MS
FALL_MOVE_MS = 150.0
STEP_MIN_YD = 0.15        # an episode must move at least this far from start to end
JUMP_FALL_MS = 400.0      # a FALLING run starting this soon after a row with J in keys is the commanded jump
STAIRS_GAP_ROWS = 5       # FALLING runs separated by at most this many rows are one "stairs" episode
SLIDE_DEG = 30.0          # motion this far off the facing while W is held = sliding along a wall
CSV_COLUMNS = ["ms", "x", "y", "facing", "speed", "flags1", "flags2", "idx", "cross_yd", "keys", "cycle_ms"]


def setup_stdout():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa
            pass


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def load_scales(navroot=None):
    sc = dict(DEFAULT_SCALES)
    path = os.path.join(navroot or NAVROOT, "scales.tsv")
    if os.path.exists(path):
        for r in read_tsv(path):
            try:
                sc[int(r["map"])] = (float(r["sx"]), float(r["sy"]))
            except (KeyError, ValueError, TypeError):
                continue
    return sc


def write_default_scales():
    path = os.path.join(NAVROOT, "scales.tsv")
    if os.path.exists(path):
        return path
    os.makedirs(NAVROOT, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("map\tsx\tsy\tnote\n")
        for m, (sx, sy) in sorted(DEFAULT_SCALES.items()):
            f.write("%d\t%g\t%g\t%s\n" % (m, sx, sy, "NAV2_SPEC section 2 (assumed, re-measure with HUD world coords)"))
    return path


def _read_limited(stream, limit):
    text = stream.read(limit + 1)
    if len(text) > limit:
        raise ValueError("input exceeds preview limit")
    return text


def read_tsv(path, limit=None):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        lines = [ln for ln in (f.read() if limit is None else _read_limited(f, limit)).split("\n")
                 if ln.strip() and not ln.startswith("#")]
    if not lines:
        return []
    hdr = lines[0].rstrip("\r").split("\t")
    out = []
    for ln in lines[1:]:
        p = ln.rstrip("\r").split("\t")
        out.append(dict(zip(hdr, p + [""] * (len(hdr) - len(p)))))
    return out


def tsv_has_rows(path):
    """Round 15c: bool(read_tsv(path)) without parsing the whole file: a header line and one data line."""
    if not os.path.exists(path):
        return False
    n = 0
    with open(path, encoding="utf-8") as f:
        for ln in f:
            if ln.strip() and not ln.startswith("#"):
                n += 1
                if n >= 2:
                    return True
    return False


FOLD_GUARD_BYTES = 4096
COMPACT_OPEN_KEEP_SRC = 3     # round 41: compact keeps up to this many sources of an open.tsv cell (OPEN_MIN_SRC 2)
COMPACT_QUIET_S = 120.0       # round 41: compact refuses when a log of the map folder was written this recently
COMPACT_STABLE_S = 3.0        # ... or a log changes size within this many seconds
OBS_LOCK_S = 2.0              # round 41 (stage B): a writer waits this long for the dedup lock, then writes every row
OBS_DEDUP_MAX_BYTES = 200 << 20   # ... and an observation log larger than this is written to without the dedup
COMPACT_WATCH = ("void.tsv", "mmwater.tsv", "open.tsv", "walked.tsv", "legs.tsv", "retract.tsv", "mmcover.tsv")


_GC_BASE = [None]


def gc_after_build():
    """Round 19: the build products (millions of small objects, kept until the next build) are moved out of the
    collector's sight (gc.freeze): its passes over them after a build took 0.5-1 s each during the driver's own work.
    Frozen objects are never collected as cycles, so when the frozen count has grown by half (plus a million) since the
    last collection (cyclic garbage frozen with them, e.g. maps of finished tests), one full collection runs first
    (0.3-0.6 s with one map of 1453 alive). A driver with one map stays near its count and does not collect."""
    gc.freeze()
    cnt = gc.get_freeze_count()
    base = _GC_BASE[0]
    if base is not None and cnt > base * 1.5 + 1000000:
        gc.unfreeze()
        gc.collect()
        gc.freeze()
        cnt = gc.get_freeze_count()
        base = None
    if base is None or cnt < base:
        _GC_BASE[0] = cnt


def _save_at_exit(ref):
    """Round 19: at process end, the build cache of a NavMap of data/nav/<map> that is still alive (navdrive saves it
    itself at the end of its commands)."""
    m = ref()
    if m is not None:
        m.save_build_cache_quietly()


def nav_config_flag(key, default):
    """Round 19: one value of data/nav/config.json (the driver's settings) for navmap itself, or default."""
    try:
        with open(os.path.join(NAVROOT, "config.json"), encoding="utf-8") as f:
            return json.load(f).get(key, default)
    except (OSError, ValueError):
        return default


# fast_plan (2026-11-27): exact faster planning paths (the old code stays and runs with the switch off). The value of
# data/nav/config.json "fast_plan" (absent = on) is read once per process; a NavMap attribute fast_plan (True / False)
# overrides it for that map (tests compare both paths in one process).
_FAST_PLAN_CFG = []
_FP_LAZY = object()     # a goal reach set kept by key only (fast_plan): materialized when goal_reach_set is asked


def _make_room_for_reach_goal(cache):
    answers = cache["of"]
    if len(answers) >= REACH_KEEP:
        oldest = next(iter(answers))
        del answers[oldest]
        if "fp_dead" in cache:
            cache["fp_dead"].pop(oldest, None)


def fast_plan_on(m=None):
    if m is not None:
        v = m.__dict__.get("fast_plan")
        if v is not None:
            return bool(v)
    if not _FAST_PLAN_CFG:
        _FAST_PLAN_CFG.append(bool(nav_config_flag("fast_plan", True)))
    return _FAST_PLAN_CFG[0]
# round 19: version of the build code for the kept build products and the build cache on disk (the cache file also
# carries a hash of this source file: any change of the code means a full build)
BUILD_CACHE_VERSION = 1


def _source_md5():
    import hashlib
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


_SOURCE_MD5 = _source_md5()


def append_tsv(path, header, rows):
    """Append rows (dicts or lists) to a TSV log, writing the header for a new file."""
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        if new:
            f.write("\t".join(header) + "\n")
        for r in rows:
            if isinstance(r, dict):
                r = [r.get(h, "") for h in header]
            f.write("\t".join(fmt_cell(v) for v in r) + "\n")


def write_tsv(path, header, rows):
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(header) + "\n")
        for r in rows:
            if isinstance(r, dict):
                r = [r.get(h, "") for h in header]
            f.write("\t".join(fmt_cell(v) for v in r) + "\n")
    os.replace(tmp, path)


def fmt_cell(v):
    if v is None:
        return ""
    if isinstance(v, float):
        return "%.4f" % v
    return str(v).replace("\t", " ").replace("\n", " ")


def ffloat(s, default=None):
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


def parse_int_flags(s):
    """Flags from CSV / result lines: '0x1A3' hex, plain digits decimal, other text hex."""
    if s is None:
        return None
    s = str(s).strip()
    if not s:
        return None
    try:
        if s.lower().startswith("0x"):
            return int(s, 16)
        if s.isdigit():
            return int(s)
        return int(s, 16)
    except ValueError:
        return None


def dist_pt_seg(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 <= 1e-12:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / L2
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def _pt_seg_le(px, py, ax, ay, bx, by, tol):
    """dist_pt_seg(...) <= tol, the same arithmetic."""
    ex, ey = bx - ax, by - ay
    L2 = ex * ex + ey * ey
    if L2 <= 1e-12:
        return math.hypot(px - ax, py - ay) <= tol
    t = ((px - ax) * ex + (py - ay) * ey) / L2
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return math.hypot(px - ax - t * ex, py - ay - t * ey) <= tol


def seg_seg_le(ax, ay, bx, by, cx, cy, dx, dy, tol):
    """Round 15c: seg_seg_dist(...) <= tol with the same arithmetic, stopping at the first answer (hot loops)."""
    o1 = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
    o2 = (bx - ax) * (dy - ay) - (by - ay) * (dx - ax)
    o3 = (dx - cx) * (ay - cy) - (dy - cy) * (ax - cx)
    o4 = (dx - cx) * (by - cy) - (dy - cy) * (bx - cx)
    if ((o1 > 0) != (o2 > 0)) and ((o3 > 0) != (o4 > 0)) and o1 != 0 and o2 != 0 and o3 != 0 and o4 != 0:
        return True
    return (_pt_seg_le(ax, ay, cx, cy, dx, dy, tol) or _pt_seg_le(bx, by, cx, cy, dx, dy, tol) or
            _pt_seg_le(cx, cy, ax, ay, bx, by, tol) or _pt_seg_le(dx, dy, ax, ay, bx, by, tol))


def seg_seg_dist(ax, ay, bx, by, cx, cy, dx, dy):
    """Distance between segments a-b and c-d (0 when they intersect)."""
    def orient(px, py, qx, qy, rx, ry):
        return (qx - px) * (ry - py) - (qy - py) * (rx - px)
    o1 = orient(ax, ay, bx, by, cx, cy)
    o2 = orient(ax, ay, bx, by, dx, dy)
    o3 = orient(cx, cy, dx, dy, ax, ay)
    o4 = orient(cx, cy, dx, dy, bx, by)
    if ((o1 > 0) != (o2 > 0)) and ((o3 > 0) != (o4 > 0)) and o1 != 0 and o2 != 0 and o3 != 0 and o4 != 0:
        return 0.0
    return min(dist_pt_seg(ax, ay, cx, cy, dx, dy), dist_pt_seg(bx, by, cx, cy, dx, dy),
               dist_pt_seg(cx, cy, ax, ay, bx, by), dist_pt_seg(dx, dy, ax, ay, bx, by))


def point_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def disc_offsets(r):
    out = []
    k = int(math.ceil(r)) + 1
    for di in range(-k, k + 1):
        for dj in range(-k, k + 1):
            d = math.hypot(di, dj)
            if d <= r:
                out.append((di, dj, d))
    out.sort(key=lambda t: t[2])
    return out


def now_s():
    return time.time()


def stamp(t=None):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now_s() if t is None else t))


# ---------------------------------------------------------------------------
# route files and executor output (shared by navdrive / navsim)
# ---------------------------------------------------------------------------

def write_route(path, mapid, sx, sy, points, comment=None, mmscale=None, mmscale_in=None):
    """points: list of dicts {x, y, mode, flags(list), tol(optional)} in map percent."""
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="ascii", newline="\n") as f:
        if comment:
            for ln in str(comment).split("\n"):
                f.write("# %s\n" % ln.encode("ascii", "replace").decode("ascii"))
        f.write("map %d\n" % mapid)
        f.write("scale %g %g            # SX SY, yards per map unit\n" % (sx, sy))
        if mmscale:
            f.write("mmscale %g               # outdoor minimap pixels per y map unit\n" % mmscale)
        if mmscale_in:
            f.write("mmscale_in %g            # indoor minimap scale\n" % mmscale_in)
        for p in points:
            parts = ["p", "%.4f" % p["x"], "%.4f" % p["y"], p.get("mode", "walk")]
            parts += list(p.get("flags", []))
            if p.get("tol") is not None:
                parts.append("tol=%.2f" % p["tol"])
            f.write(" ".join(parts) + "\n")
    return path


def parse_route(path):
    out = {"map": None, "scale": None, "mmscale": None, "mmscale_in": None, "points": []}
    with open(path, encoding="ascii", errors="replace") as f:
        for ln in f:
            ln = ln.split("#", 1)[0].strip()
            if not ln:
                continue
            p = ln.split()
            if p[0] == "map":
                out["map"] = int(p[1])
            elif p[0] == "scale":
                out["scale"] = (float(p[1]), float(p[2]))
            elif p[0] == "mmscale":
                out["mmscale"] = float(p[1])
            elif p[0] == "mmscale_in":
                out["mmscale_in"] = float(p[1])
            elif p[0] == "p":
                pt = {"x": float(p[1]), "y": float(p[2]), "mode": p[3] if len(p) > 3 else "run",
                      "flags": [], "tol": None}
                for tok in p[4:]:
                    if tok.startswith("tol="):
                        pt["tol"] = float(tok[4:])
                    else:
                        pt["flags"].append(tok)
                out["points"].append(pt)
    return out


def parse_result_line(line):
    """'walk2 result=stall idx=3/7 pos=1.0,2.0 ...' -> dict. Values keep their text; helpers below
    split the composite ones. Returns None when the line is not a result line."""
    line = line.strip()
    p = line.split()
    if len(p) < 2 or not p[1].startswith("result="):
        return None
    d = {"step": p[0], "raw": line}
    for tok in p[1:]:
        if "=" in tok:
            k, v = tok.split("=", 1)
            d[k] = v
    return d


def split_nums(s, n=None):
    if s is None:
        return None
    try:
        v = [float(t) for t in str(s).split(",") if t != ""]
    except ValueError:
        return None
    if n is not None and len(v) < n:
        return None
    return v


def read_exec_csv(path):
    rows = []
    if not path or not os.path.exists(path):
        return rows
    with open(path, encoding="utf-8", errors="replace") as f:
        rd = csv.reader(f)
        hdr = None
        for r in rd:
            if not r:
                continue
            if hdr is None:
                if r[0].strip().lower() == "ms":
                    hdr = [h.strip().lower() for h in r]
                    continue
                hdr = CSV_COLUMNS
            d = dict(zip(hdr, [c.strip() for c in r]))
            x, y = ffloat(d.get("x")), ffloat(d.get("y"))
            if x is None or y is None:
                continue
            rows.append({"ms": ffloat(d.get("ms"), 0.0), "x": x, "y": y,
                         "facing": ffloat(d.get("facing")), "speed": ffloat(d.get("speed")),
                         "flags1": parse_int_flags(d.get("flags1")),
                         "flags2": parse_int_flags(d.get("flags2")),
                         "idx": d.get("idx"), "cross_yd": ffloat(d.get("cross_yd")),
                         "keys": d.get("keys"), "cycle_ms": ffloat(d.get("cycle_ms"))})
    return rows


def read_cell_file(path):
    """Executor water / void cell files: one point per line 'x y [seen_yd]' (map percent on a 1-yard grid;
    seen_yd = smallest distance in yards from which the cell was seen), tabs or commas also accepted,
    '#' comments, an optional header line. Returns (x, y, seen_yd or None)."""
    pts = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for ln in f:
            ln = ln.split("#", 1)[0].replace(",", " ").replace("\t", " ").strip()
            if not ln:
                continue
            p = ln.split()
            v = [ffloat(t) for t in p[:3]]
            if len(v) < 2 or v[0] is None or v[1] is None:
                continue
            pts.append((v[0], v[1], v[2] if len(v) > 2 else None))
    return pts


# ---------------------------------------------------------------------------
# the map
# ---------------------------------------------------------------------------

class Plan(object):
    def __init__(self):
        self.ok = False
        self.reason = ""
        self.points = []
        self.length = 0.0
        self.share = {"VERIFIED": 0.0, "SEED": 0.0, "UNKNOWN": 0.0}
        self.min_clear = None
        self.min_obst = None
        self.min_water = None
        self.start_snap = 0.0
        self.goal_snap = 0.0
        self.nodes = 0
        self.notes = []
        self.reverse_unverified = 0
        self.approach = "none"
        self.explore = False
        self.ms = 0

    def summary(self):
        if not self.ok:
            return "no route (%s) nodes=%d" % (self.reason, self.nodes)
        return ("len=%.1fyd pts=%d verified=%.0f%% seed=%.0f%% unknown=%.0f%% clear_min=%s obst_min=%s "
                "water_min=%s snap=%.1f/%.1f explore=%d nodes=%d %dms" % (
                    self.length, len(self.points), 100 * self.share["VERIFIED"], 100 * self.share["SEED"],
                    100 * self.share["UNKNOWN"], fmtd(self.min_clear), fmtd(self.min_obst),
                    fmtd(self.min_water), self.start_snap, self.goal_snap, int(self.explore),
                    self.nodes, self.ms)) + " against_unproven=%d" % getattr(self, "against_unproven", 0) + \
            (" jumps_planned=%d" % self.jumps_planned if getattr(
                        self, "jumps_planned", 0) else "") + (" relieved=%d" % self.relieved if getattr(
                        self, "relieved", 0) else "") + (" side_min=%s clear<1yd=%.0fyd near_water=%.0fyd" % (
                        fmtd(self.side["side_min"]), self.side["yd_clear_lt1"], self.side["yd_near_water"])
                        if getattr(self, "side", None) else "") + " " + walk_text(self.points) + \
            "".join("; NOTE: " + t for t in self.notes)


def walk_breakdown(m, points):
    """(walk yd, run yd, {reason: walk yd}) of route points; a walk segment without a planner reason (forced
    connector / detour / jump retry legs) counts as 'connector'."""
    walk = run = 0.0
    reasons = dict((k, 0.0) for k in WALK_REASONS)
    for a, b in zip(points, points[1:]):
        L = m.yd_dist(a["x"], a["y"], b["x"], b["y"])
        if b.get("mode") == "run":
            run += L
        else:
            walk += L
            why = b.get("why") or "connector"
            reasons[why] = reasons.get(why, 0.0) + L
    return walk, run, reasons


def walk_text(points, m=None):
    """'walk_yd=<n> run_yd=<m> (npc <a>, connector <b>)' for the plan / leg lines (section 10)."""
    if not points:
        return "walk_yd=0 run_yd=0 (npc 0, connector 0)"
    if m is None:
        # planner points carry their segment length in "seg"
        walk = run = 0.0
        reasons = dict((k, 0.0) for k in WALK_REASONS)
        for b in points[1:]:
            L = (b.get("seg") or {}).get("len", 0.0)
            if b.get("mode") == "run":
                run += L
            else:
                walk += L
                why = b.get("why") or "connector"
                reasons[why] = reasons.get(why, 0.0) + L
    else:
        walk, run, reasons = walk_breakdown(m, points)
    return "walk_yd=%.0f run_yd=%.0f (%s)" % (walk, run, ", ".join(
        "%s %.0f" % (k, reasons.get(k, 0.0)) for k in WALK_REASONS))


def add_means(means, ax, ay, bx, by, step=0.4):
    """Accumulate points every `step` yd along a-b (yards) into means[cell] = [sum x, sum y, n]."""
    L = math.hypot(bx - ax, by - ay)
    n = max(1, int(L / step))
    for k in range(n + 1 if L > 0 else 1):
        t = k / float(n)
        x, y = ax + (bx - ax) * t, ay + (by - ay) * t
        c = (int(math.floor(x)), int(math.floor(y)))
        m = means.get(c)
        if m is None:
            means[c] = [x, y, 1]
        else:
            m[0] += x
            m[1] += y
            m[2] += 1


def fmtd(v):
    return "-" if v is None else "%.1f" % v


class NavMap(object):
    def __init__(self, mapid, mapdir=None, scale=None, create=True):
        self.mapid = int(mapid)
        self.dir = mapdir or os.path.join(NAVROOT, str(self.mapid))
        if create:      # round 16: `demo --dry-run` creates no map folder
            os.makedirs(self.dir, exist_ok=True)
        if scale is None:
            sc = load_scales()
            if self.mapid not in sc:
                raise SystemExit("no scale for map %d (add it to %s)" % (self.mapid,
                                                                       os.path.join(NAVROOT, "scales.tsv")))
            scale = sc[self.mapid]
        self.sx, self.sy = float(scale[0]), float(scale[1])
        self.W = int(math.ceil(100 * self.sx))
        self.H = int(math.ceil(100 * self.sy))
        self.built = False
        self.build_info = {}
        # round 19: kept build products / build cache (config build_cache_enabled, default on); the cache on disk is
        # written by default only for the map folders under data/nav (not for test or simulator copies)
        self.build_cache_enabled = nav_config_flag("build_cache_enabled", True)
        # round 42 (B4): the cache is written again only when the inputs of the build that made it changed
        self.build_cache_skip_unchanged = bool(nav_config_flag("build_cache_skip_unchanged", True))
        self.build_cache_autosave = os.path.normcase(os.path.dirname(os.path.abspath(self.dir))) == \
            os.path.normcase(os.path.abspath(NAVROOT))      # data/nav/<map> only (not data/nav/sim/<world>)
        if self.build_cache_autosave:
            import atexit
            import weakref
            atexit.register(_save_at_exit, weakref.ref(self))     # a weak reference: the map is freed as before

    # round 26: `built` is a property. Writing False while a build is held (hold_build) ends the hold: whatever made
    # the map out of date besides the held leg needs the build at the next ensure(), as before round 26
    @property
    def built(self):
        return self.__dict__.get("_built", False)

    @built.setter
    def built(self, v):
        self.__dict__["_built"] = bool(v)
        if not v:
            self.__dict__["_held"] = False

    def hold_build(self):
        """Round 26 (deferred ingest): the rows of a clean leg are in the files and the map is out of date (built
        False); the driver decides its next step on the products of the last build (the map as it was before that
        leg) and has the build done by a worker thread while the executor runs its next long step. While held,
        ensure() does not build; any later `built = False` (another write that needs a build) and every build() end
        the hold. Held only when the products are those of a build of this process. Returns True when held."""
        if self.built or not self.__dict__.get("_built_here", False) or not getattr(self, "built_once", False):
            return False
        self.__dict__["_held"] = True
        return True

    def build_held(self):
        """Round 26: True while a build is held (hold_build) and nothing else has asked for a build since."""
        return bool(self.__dict__.get("_held", False)) and not self.built

    def release_hold(self):
        """Round 26: ends a hold (the next ensure() builds). Returns True when there was one."""
        if not self.build_held():
            return False
        self.built = False
        return True

    def save_build_cache_quietly(self):
        """Round 19: save_build_cache() for the end of a driver command / the process (only for map folders under
        data/nav); a failure here only means a slower first build next time."""
        try:
            if getattr(self, "build_cache_autosave", False):
                return self.save_build_cache()
        except Exception as e:      # noqa: never let the cache stop a command
            sys.stderr.write("navmap: build cache not written: %s\n" % e)
        return None

    # -- paths ---------------------------------------------------------------
    def path(self, name):
        return os.path.join(self.dir, name)

    # -- coordinates ---------------------------------------------------------
    def to_yd(self, x, y):
        return x * self.sx, y * self.sy

    def to_pct(self, wx, wy):
        return wx / self.sx, wy / self.sy

    def cell_of_yd(self, wx, wy):
        return (int(math.floor(wx)), int(math.floor(wy)))

    def grid_cell(self, x, y):
        """Cell of a point from an executor cell file. The executor rounds yards to integers: a point is the
        centre of a 1-yard square, which is a cell corner here. This picks one of the four cells (the one whose
        lower corner it is: no gaps, no stripes, half a yard offset); close-up water uses grid_cells4."""
        return (int(math.floor(x * self.sx + 0.01)), int(math.floor(y * self.sy + 0.01)))

    def grid_cells4(self, x, y):
        """The four cells overlapped by the 1-yard square centred on an executor cell-file point (used for
        close-up water: conservative by half a yard on each side)."""
        i = int(round(x * self.sx))
        j = int(round(y * self.sy))
        return ((i - 1, j - 1), (i, j - 1), (i - 1, j), (i, j))

    def cell_of(self, x, y):
        return self.cell_of_yd(x * self.sx, y * self.sy)

    def yd_dist(self, x0, y0, x1, y1):
        return math.hypot((x1 - x0) * self.sx, (y1 - y0) * self.sy)

    def in_bounds(self, c):
        return 0 <= c[0] < self.W and 0 <= c[1] < self.H

    # -- logging observations --------------------------------------------------
    def log_walked(self, seg, rows):
        """rows: (t, x, y, flags)"""
        append_tsv(self.path("walked.tsv"), ["seg", "t", "x", "y", "src", "flags"],
                   [[seg, "%.3f" % t, "%.4f" % x, "%.4f" % y, "exec", fl] for (t, x, y, fl) in rows])

    def log_stall(self, x, y, heading, src, note=""):
        append_tsv(self.path("stalls.tsv"), ["t", "x", "y", "heading", "src", "note"],
                   [["%.3f" % now_s(), "%.4f" % x, "%.4f" % y, "%.1f" % heading, src, note]])

    def log_water(self, pts, kind, src):
        append_tsv(self.path("water.tsv"), ["t", "x", "y", "r_yd", "kind", "src"],
                   [["%.3f" % now_s(), "%.4f" % x, "%.4f" % y, "%.2f" % (0.6 if r is None else r), kind, src]
                    for (x, y, r) in pts])

    def log_mmwater(self, pts, src):
        """Minimap water cells: (x, y, seen_yd or None). Round 41: through _obs_append."""
        self._obs_append("mmwater.tsv", ["t", "x", "y", "seen_yd", "src"],
                         [["%.3f" % now_s(), "%.4f" % x, "%.4f" % y, "" if sn is None else "%.1f" % sn, src]
                          for (x, y, sn) in pts])

    def log_open(self, rows, src):
        """Minimap ground observations (section 11): rows (x, y, cls, clear_yd, seen_yd). Round 41: through
        _obs_append."""
        self._obs_append("open.tsv", ["t", "x", "y", "cls", "clear_yd", "seen_yd", "src"],
                         [["%.3f" % now_s(), "%.4f" % x, "%.4f" % y, c, "" if cl is None else "%.1f" % cl,
                           "" if sn is None else "%.1f" % sn, src] for (x, y, c, cl, sn) in rows])

    # -- round 41 (stage B): the observation logs skip rows that cannot change the folded state -----------------------
    def _obs_fold_args(self, name):
        if name == "open.tsv":
            return (lambda: ({}, set())), self._fold_open
        return dict, (self._fold_void if name == "void.tsv" else self._fold_mmwater)

    def _obs_lock(self):
        lk = self.__dict__.get("_obs_lock_")
        if lk is None:
            lk = self.__dict__.setdefault("_obs_lock_", threading.Lock())
        return lk

    def _obs_append(self, name, header, rows):
        """Round 41 (stage B): appends rows (lists of the texts the log gets) to the observation log name, leaving out
        the rows that cannot change what a build or a later fold reads (_obs_filter) when obs_dedup_enabled (default
        True). Fails open: any doubt (the lock not obtained within OBS_LOCK_S, an exception, a log larger than
        OBS_DEDUP_MAX_BYTES, another header) writes every row as before and drops the dedup state (built again by the
        next build, _obs_prime). Counts offered / written rows in obs_counts {name: [written, offered]}."""
        cnt = self.__dict__.setdefault("obs_counts", {}).setdefault(name, [0, 0])
        cnt[1] += len(rows)
        if not rows:
            return
        if not getattr(self, "obs_dedup_enabled", True):
            append_tsv(self.path(name), header, rows)
            cnt[0] += len(rows)
            return
        lk = self._obs_lock()
        if not lk.acquire(True, OBS_LOCK_S):
            append_tsv(self.path(name), header, rows)
            cnt[0] += len(rows)
            return
        try:
            try:
                keep = self._obs_filter(name, header, rows)
            except Exception:       # noqa: any doubt writes every row
                self._obs_drop(name)
                keep = rows
            if keep:
                append_tsv(self.path(name), header, keep)
            cnt[0] += len(keep)
            try:
                st_d = self.__dict__.get("_obs_dedup") or {}
                if name in st_d:
                    # the dedup state advanced over the bytes just written (and any other writer's before them),
                    # each byte folded once
                    init, fold = self._obs_fold_args(name)
                    self._tsv_fold(name, init, fold, cache=st_d)
            except Exception:       # noqa
                self._obs_drop(name)
        finally:
            lk.release()

    def _obs_drop(self, name=None):
        st_d = self.__dict__.get("_obs_dedup")
        if st_d is not None:
            if name is None:
                st_d.clear()
            else:
                st_d.pop(name, None)

    def _obs_filter(self, name, header, rows):
        """Round 41 (stage B): the rows of one write call that change what a build or a later fold reads, decided on
        their text (the fold of the file as it is now, caught up by offset, plus the rows of this call kept before):
        void / mmwater: a row of source S is left out when each cell it adds (mmwater: the cell, the 4 cells of a
        close-up row, the far cell) is already held by S itself or by a compact: source that retract.tsv does not
        name (both live at least as long as the row); a far cell also when such a source holds it close up (the build
        removes far cells seen close up). open: a row is left out when folding it changes neither the veto of its cell
        nor the cell's entry (sources exactly below COMPACT_OPEN_KEEP_SRC, else only that there are as many,
        clearance, distance). Raises on doubt (another header, a log too large)."""
        path = self.path(name)
        if not os.path.exists(path) or os.path.getsize(path) > OBS_DEDUP_MAX_BYTES:
            return rows
        st_d = self.__dict__.setdefault("_obs_dedup", {})
        init, fold = self._obs_fold_args(name)
        st = self._tsv_fold(name, init, fold, cache=st_d)
        ent = st_d.get(name)
        if ent is None or ent.get("hdr") is None:
            return rows
        if list(ent["hdr"]) != list(header):
            raise ValueError("%s: header %s, writer %s" % (name, ent["hdr"], header))
        keep = []
        if name == "open.tsv":
            obs, vetoed = st
            over = {}

            def view(vf, e):
                if e is None:
                    return (vf, None)
                return (vf, frozenset(e[0]) if len(e[0]) < COMPACT_OPEN_KEEP_SRC else COMPACT_OPEN_KEEP_SRC, e[1], e[2])
            for row in rows:
                r = dict(zip(header, row))
                x, y = ffloat(r.get("x")), ffloat(r.get("y"))
                if x is None or y is None:
                    keep.append(row)
                    continue
                c = self.grid_cell(x, y)
                if c in over:
                    vf, e = over[c]
                else:
                    o = obs.get(c)
                    vf, e = c in vetoed, (None if o is None else [set(o[0]), o[1], o[2]])
                mini = ({} if e is None else {c: [set(e[0]), e[1], e[2]]}, {c} if vf else set())
                self._fold_open(mini, r)
                vf2, e2 = c in mini[1], mini[0].get(c)
                if view(vf2, e2) != view(vf, e):
                    keep.append(row)
                    over[c] = (vf2, e2)
            return keep
        retracted = set(r_.get("src", "") for r_ in read_tsv(self.path("retract.tsv")))
        perm = [v for s, v in st.items() if s.startswith("compact:") and s not in retracted]
        pend = {}
        for row in rows:
            r = dict(zip(header, row))
            tmp = {}
            fold(tmp, r)
            if not tmp:
                keep.append(row)
                continue
            s = r.get("src", "")
            have = perm + [v for v in (st.get(s), pend.get(s)) if v is not None]
            add = tmp[s]
            if name == "void.tsv":
                red = all(any(c in v for v in have) for c in add)
            else:
                red = all(any(c in v[0] for v in have) for c in add[0]) and \
                    all(any(c in v[1] for v in have) for c in add[1]) and \
                    all(any(c in v[2] or c in v[1] for v in have) for c in add[2])
            if not red:
                keep.append(row)
                fold(pend, r)
        return keep

    def _obs_prime(self):
        """Round 41 (stage B): after a build, the dedup state of each observation log not yet held is a copy of the
        build's fold state (the same offset, guard bytes and header): no write call has to fold a whole log. Only
        when the lock is free at once; nothing on any error."""
        if not getattr(self, "obs_dedup_enabled", True):
            return
        try:
            st_d = self.__dict__.setdefault("_obs_dedup", {})
            fc = self.__dict__.get("_fold_cache") or {}
            todo = [n for n in ("void.tsv", "mmwater.tsv", "open.tsv") if n not in st_d and n in fc and
                    fc[n].get("hdr") is not None and fc[n]["off"] <= OBS_DEDUP_MAX_BYTES]
            if not todo:
                return
            lk = self._obs_lock()
            if not lk.acquire(False):
                return
            try:
                for n in todo:
                    c = fc[n]
                    if n == "open.tsv":
                        obs, vetoed = c["state"]
                        st = (dict((k, [set(o[0]), o[1], o[2]]) for k, o in obs.items()), set(vetoed))
                    elif n == "void.tsv":
                        st = dict((k, set(v)) for k, v in c["state"].items())
                    else:
                        st = dict((k, [set(v[0]), set(v[1]), set(v[2])]) for k, v in c["state"].items())
                    st_d[n] = {"off": c["off"], "hdr": list(c["hdr"]), "state": st, "head": c["head"],
                               "tail": c["tail"], "crc": c.get("crc", 0)}
            finally:
                lk.release()
        except Exception:       # noqa: the first write builds it from the file instead
            self._obs_drop()

    def log_cover(self, pts, src):
        """Places the minimap was looked at with a known scale (water seen or not): (x, y)."""
        append_tsv(self.path("mmcover.tsv"), ["t", "x", "y", "src"],
                   [["%.3f" % now_s(), "%.4f" % x, "%.4f" % y, src] for (x, y) in pts])

    def retract(self, srcs, reason):
        """Water / void cells from these sources were placed with a wrong minimap scale: ignore them."""
        append_tsv(self.path("retract.tsv"), ["t", "src", "reason"],
                   [["%.3f" % now_s(), sr, reason] for sr in srcs])

    def cell_sources(self):
        """Distinct src values of minimap water and void rows."""
        out = set()
        for name in ("mmwater.tsv", "void.tsv"):
            for r in read_tsv(self.path(name)):
                out.add(r.get("src", ""))
        return out

    def uncovered(self, pts, r=None):
        """First point (x, y) of pts with no minimap observation within r yd, or None."""
        self.ensure()
        r = COVER_YD if r is None else r
        for (x, y) in pts:
            wx, wy = self.to_yd(x, y)
            bi, bj = int(wx // COVER_YD), int(wy // COVER_YD)
            ok = False
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    for (px, py) in self.cover.get((bi + di, bj + dj), ()):
                        if math.hypot(px - wx, py - wy) <= r:
                            ok = True
                            break
                    if ok:
                        break
                if ok:
                    break
            if not ok:
                return (x, y)
        return None

    def log_void(self, pts, src):
        """Round 41: through _obs_append."""
        self._obs_append("void.tsv", ["t", "x", "y", "r_yd", "src"],
                         [["%.3f" % now_s(), "%.4f" % x, "%.4f" % y, "%.2f" % (0.6 if r is None else r), src]
                          for (x, y, r) in pts])

    def log_jump(self, x, y, heading, state, src, note=""):
        """Jump places (jump point = JUMP_BEFORE_YD before the stall on the recorded line). state: untested
        (to be tried), ok (learned), failed (the edge stays failed). The latest row of a place wins."""
        append_tsv(self.path("jumps.tsv"), ["t", "x", "y", "heading", "state", "src", "note"],
                   [["%.3f" % now_s(), "%.4f" % x, "%.4f" % y, "%.1f" % heading, state, src, note]])
        self.built = False
        # round 15c: the same merge build() makes, applied to the jump places in memory, so jump_near sees this
        # record before the next build (the records of one leg are written first and built once after)
        if hasattr(self, "jumps"):
            wx, wy = self.to_yd(x, y)
            same = [jp for jp in self.jumps if math.hypot(jp["wx"] - wx, jp["wy"] - wy) <= 0.7]
            if same:
                same[0].update({"state": state or "untested", "src": src})
            else:
                self.jumps.append({"x": x, "y": y, "wx": wx, "wy": wy, "h": float(heading),
                                   "state": state or "untested", "src": src})

    def log_closed(self, x, y, heading, kind, src, note="", refresh=False):
        append_tsv(self.path("closed_places.tsv"), ["t", "x", "y", "heading", "kind", "src", "note"],
                   [["%.3f" % now_s(), "%.4f" % x, "%.4f" % y, "%.1f" % heading, kind, src, note]])
        # round 19: refresh=True applies it to a built map at once (refresh_late) instead of marking it for a build
        if not (refresh and self.refresh_late(closed=True)):
            self.built = False

    def closed_near(self, wx, wy, heading, r=1.0, deg=60.0):
        for cp in getattr(self, "closed", []):
            if math.hypot(cp["wx"] - wx, cp["wy"] - wy) <= r and abs((cp["h"] - heading + 180.0) % 360.0 - 180.0) <= deg:
                return cp
        return None

    def crosses_closed(self, ax, ay, bx, by, only=None):
        """Segment a-b (yards) crosses a closed-place barrier in its closed direction (only: that place)."""
        L = math.hypot(bx - ax, by - ay)
        if L < 1e-6:
            return False
        for cp in ([only] if only is not None else getattr(self, "closed", [])):
            if math.hypot(cp["wx"] - ax, cp["wy"] - ay) > L + 3.0:
                continue
            if ((bx - ax) * cp["ux"] + (by - ay) * cp["uy"]) / L < math.cos(math.radians(60.0)):
                continue
            if seg_seg_dist(ax, ay, bx, by, cp["b1"][0], cp["b1"][1], cp["b2"][0], cp["b2"][1]) == 0.0:
                return True
        return False

    def line_blocked(self, ax, ay, bx, by, r=1.0, near_side_ok=False):
        """Round 19 (the straight connector beside a recorded line): why the segment a-b (yards) may not be walked
        straight, or None: a known water cell of any source (water_src, WATER), a BLOCKED / HAZARD cell, a closed place
        or an avoid / levels shape within r yd of it. Round 25 (near_side_ok): a closed place blocks one travel
        direction only: a segment to b on its near side (b projected on the closed direction not beyond the closed
        point) that does not cross its barrier in that direction is not refused for it (the places allowed so are in
        self.near_side_skipped)."""
        self.ensure()
        L = math.hypot(bx - ax, by - ay)
        n = max(1, int(L / 0.25))
        k = int(math.ceil(r)) + 1
        wsrc = getattr(self, "water_src", {})
        mmfar = getattr(self, "mm_far", set())        # minimap water seen only from far away: drawn, not planned
        susp = getattr(self, "seed_suspect", set())   # close-up minimap water on recorded ground
        for q in range(n + 1):
            px, py = ax + (bx - ax) * q / n, ay + (by - ay) * q / n
            ci, cj = int(math.floor(px)), int(math.floor(py))
            for di in range(-k, k + 1):
                for dj in range(-k, k + 1):
                    c = (ci + di, cj + dj)
                    v = self.cls.get(c)
                    if v not in (WATER, BLOCKED, HAZARD) and c not in susp and (c not in wsrc or c in mmfar):
                        continue
                    # the cell's nearest point to the sample
                    nx_ = min(max(px, c[0]), c[0] + 1.0)
                    ny_ = min(max(py, c[1]), c[1] + 1.0)
                    if math.hypot(nx_ - px, ny_ - py) <= r:
                        what = CLASS_NAMES.get(v) if v in (BLOCKED, HAZARD) else "water (%s)" % (
                            wsrc.get(c) or ("close-up minimap water on recorded ground" if c in susp else "WATER cell"))
                        return "%s cell at %.4f,%.4f within %.1f yd" % (what, (c[0] + 0.5) / self.sx,
                                                                         (c[1] + 0.5) / self.sy, r)
        self.near_side_skipped = []
        for cp in getattr(self, "closed", []):
            if seg_seg_dist(ax, ay, bx, by, cp["b1"][0], cp["b1"][1], cp["b2"][0], cp["b2"][1]) <= r:
                if near_side_ok and (bx - cp["wx"]) * cp["ux"] + (by - cp["wy"]) * cp["uy"] <= 0.0 and \
                        not self.crosses_closed(ax, ay, bx, by, only=cp):
                    self.near_side_skipped.append(cp)
                    continue
                return "closed place %.4f,%.4f within %.1f yd" % (cp["x"], cp["y"], r)
        shapes = self.shapes if hasattr(self, "shapes") else self.read_nogo()
        for sh in shapes:
            if sh.get("cat") not in ("avoid", "levels"):
                continue
            if sh["kind"] == "circle":
                cx, cy = self.to_yd(sh["x"], sh["y"])
                if dist_pt_seg(cx, cy, ax, ay, bx, by) <= sh["r"] + r:
                    return "%s shape %.4f,%.4f within %.1f yd" % (sh["cat"], sh["x"], sh["y"], r)
            else:
                ypts = [self.to_yd(px_, py_) for (px_, py_) in sh["pts"]]
                inside = any(point_in_poly(ax + (bx - ax) * q / n, ay + (by - ay) * q / n, ypts) for q in range(n + 1))
                near = any(seg_seg_dist(ax, ay, bx, by, ypts[e][0], ypts[e][1], ypts[e - 1][0], ypts[e - 1][1]) <= r
                           for e in range(len(ypts)))
                if inside or near:
                    return "%s shape (%s) within %.1f yd" % (sh["cat"], (sh.get("reason") or "polygon")[:40], r)
        return None

    def detour_line_ok(self, pts):
        """Detour points (yards): no BLOCKED or WATER cell along, no closed barrier crossed."""
        for a, b in zip(pts, pts[1:]):
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            n = max(1, int(L / 0.25))
            for k in range(n + 1):
                t = k / float(n)
                c = self.cell_of_yd(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                if self.cls.get(c) in (BLOCKED, WATER, HAZARD):
                    return False
            if self.crosses_closed(a[0], a[1], b[0], b[1]):
                return False
        return True

    def jump_near(self, wx, wy, r=JUMP_PLACE_YD):
        """The jump place (dict) within r yd of (wx, wy) yards, or None."""
        best = None
        for jp in getattr(self, "jumps", []):
            d = math.hypot(jp["wx"] - wx, jp["wy"] - wy)
            if d <= r and (best is None or d < best[0]):
                best = (d, jp)
        return best[1] if best else None

    def log_stepdown(self, x0, y0, x1, y1, ms, heading, src, kind="step", longest_ms=None):
        append_tsv(self.path("stepdown.tsv"), STEPDOWN_HDR,
                   [["%.3f" % now_s(), "%.4f" % x0, "%.4f" % y0, "%.4f" % x1, "%.4f" % y1, "%d" % ms,
                     "%.1f" % heading, src, kind, "%d" % (ms if longest_ms is None else longest_ms)]])

    def log_fall(self, x0, y0, x1, y1, src, note="", t=None):
        append_tsv(self.path("falls.tsv"), ["t", "x0", "y0", "x1", "y1", "src", "note"],
                   [["%.3f" % (now_s() if t is None else t), "%.4f" % x0, "%.4f" % y0, "%.4f" % x1, "%.4f" % y1, src,
                     note]])

    def add_nostep(self, x, y, r, reason):
        """Appends a nostep circle to nogo.tsv (no duplicate: one within 1 yd with a radius at least r)."""
        for sh in self.read_nogo():
            if sh.get("cat") == "nostep" and sh["kind"] == "circle" and \
                    self.yd_dist(sh["x"], sh["y"], x, y) <= 1.0 and sh["r"] >= r:
                return False
        append_tsv(self.path("nogo.tsv"), ["kind", "coords", "reason"], [["nostep", "%.4f %.4f %g" % (x, y, r),
                                                                          reason]])
        self.built = False
        return True

    def in_hazard_shape(self, x, y):
        """The HAZARD shape of nogo.tsv (circle, polygon or obstacle field) containing (x, y) map percent, or
        None."""
        for sh in self.read_nogo():
            if sh.get("cat") not in ("hazard", "field"):
                continue
            if sh["kind"] == "circle":
                if self.yd_dist(x, y, sh["x"], sh["y"]) <= sh["r"]:
                    return sh
            elif point_in_poly(x, y, sh["pts"]):
                return sh
        return None

    def add_field(self, x, y, r, reason):
        """Appends an obstacle field (section 11.2) to nogo.tsv."""
        append_tsv(self.path("nogo.tsv"), ["kind", "coords", "reason"], [["field", "%.4f %.4f %.1f" % (x, y, r),
                                                                          reason]])
        self.built = False

    def avoid_shapes(self):
        shapes = self.shapes if getattr(self, "built", False) and hasattr(self, "shapes") else self.read_nogo()
        return [sh for sh in shapes if sh.get("cat") == "avoid"]

    def in_avoid(self, x, y, margin=0.0):
        """The avoid shape (section 12.3) containing (x, y) map percent (circles grown by margin yd), or None."""
        for sh in self.avoid_shapes():
            if sh["kind"] == "circle":
                if self.yd_dist(x, y, sh["x"], sh["y"]) <= sh["r"] + margin:
                    return sh
            elif point_in_poly(x, y, sh["pts"]):
                return sh
        return None

    def field_shapes(self):
        shapes = self.shapes if getattr(self, "built", False) and hasattr(self, "shapes") else self.read_nogo()
        return [sh for sh in shapes if sh.get("cat") == "field"]

    def in_field(self, x, y):
        for sh in self.field_shapes():
            if self.yd_dist(x, y, sh["x"], sh["y"]) <= sh["r"]:
                return sh
        return None

    def field_ok_at(self, x, y, r=0.7):
        """Section 11.4: (x, y) map percent inside a field lies on the executor's own clean line that stays usable
        there (a VERIFIED node within r yd with a surviving outgoing edge). Outside every field: True."""
        self.ensure()
        if self.in_field(x, y) is None:
            return True
        wx, wy = self.to_yd(x, y)
        for d, i in self.nodes_near(wx, wy, r):
            if self.gkind[i] == VERIFIED and self.gadj[i]:
                return True
        return False

    def _field_touch_points(self, sh):
        """Touches of a field (yards): the positions named in its reason, plus logged stalls, contacts and jumps
        inside the circle (+1 yd)."""
        import re
        out = []
        for mm in re.finditer(r"at (\d+\.\d+),(\d+\.\d+)", sh.get("reason") or ""):
            out.append(self.to_yd(float(mm.group(1)), float(mm.group(2))))
        cx, cy = self.to_yd(sh["x"], sh["y"])
        lim = sh["r"] + 1.0
        for (x, y, _h) in getattr(self, "stalls", []):
            q = self.to_yd(x, y)
            if math.hypot(q[0] - cx, q[1] - cy) <= lim:
                out.append(q)
        for q in getattr(self, "contacts", []):
            if math.hypot(q[0] - cx, q[1] - cy) <= lim:
                out.append(q)
        for jp in getattr(self, "jumps", []):
            if math.hypot(jp["wx"] - cx, jp["wy"] - cy) <= lim:
                out.append((jp["wx"], jp["wy"]))
        return out

    def _avoid_index(self):
        """avoid_nodes: graph nodes inside an avoid shape; avoid_near: nodes whose edges may cross one (within
        r + 5 yd); avoid_cells: grid cells inside (never OPEN ground for a plan)."""
        self.avoid_nodes = set()
        self.avoid_near = set()
        av = self.avoid_shapes()
        self.avoid_cells = self.nogo_cells(av, cat="avoid") if av else set()
        if not av:
            return
        for sh in av:
            if sh["kind"] == "circle":
                cx, cy = self.to_yd(sh["x"], sh["y"])
                for d, i in self.nodes_near(cx, cy, sh["r"] + 5.0):
                    self.avoid_near.add(i)
                    if d <= sh["r"]:
                        self.avoid_nodes.add(i)
            else:
                ypts = [self.to_yd(px, py) for (px, py) in sh["pts"]]
                x0 = min(p[0] for p in ypts) - 5.0
                x1 = max(p[0] for p in ypts) + 5.0
                y0 = min(p[1] for p in ypts) - 5.0
                y1 = max(p[1] for p in ypts) + 5.0
                for i in range(len(self.gx)):
                    if x0 <= self.gx[i] <= x1 and y0 <= self.gy[i] <= y1:
                        self.avoid_near.add(i)
                        if point_in_poly(self.gx[i], self.gy[i], ypts):
                            self.avoid_nodes.add(i)

    def edge_in_avoid(self, i, j):
        """True when the graph edge i-j enters an avoid shape (endpoints or the segment between)."""
        if i in self.avoid_nodes or j in self.avoid_nodes:
            return True
        if i not in self.avoid_near and j not in self.avoid_near:
            return False
        for sh in self.avoid_shapes():
            if sh["kind"] == "circle":
                cx, cy = self.to_yd(sh["x"], sh["y"])
                if dist_pt_seg(cx, cy, self.gx[i], self.gy[i], self.gx[j], self.gy[j]) <= sh["r"]:
                    return True
            else:
                ypts = [self.to_yd(px, py) for (px, py) in sh["pts"]]
                L = math.hypot(self.gx[j] - self.gx[i], self.gy[j] - self.gy[i])
                n = max(1, int(L / 0.25))
                for q in range(n + 1):
                    t = q / float(n)
                    if point_in_poly(self.gx[i] + (self.gx[j] - self.gx[i]) * t,
                                     self.gy[i] + (self.gy[j] - self.gy[i]) * t, ypts):
                        return True
        return False

    def route_in_avoid(self, points):
        """First (x, y) map percent of a route (list of {x, y} or (x, y)) inside an avoid shape, sampled every
        0.5 yd, or None."""
        pts = [(q["x"], q["y"]) if isinstance(q, dict) else (q[0], q[1]) for q in points]
        for a, b in zip(pts, pts[1:]):
            L = self.yd_dist(a[0], a[1], b[0], b[1])
            n = max(1, int(L / 0.5))
            for k in range(n + 1):
                t = k / float(n)
                x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                if self.in_avoid(x, y) is not None:
                    return (x, y)
        return None

    def plan_leave_avoid(self, start, start_snap=3.0):
        """Section 12.3: a start inside an avoid shape. The shortest known way out: Dijkstra in yards from the
        node(s) at start over the graph (avoid nodes allowed) to the first node outside every avoid shape (1 yd
        margin); then a plan there with avoid allowed. Every point run, no walked end. Returns Plan (not ok when
        no known way leads out)."""
        self.ensure()
        sx, sy = self.to_yd(*start)
        near = self.nodes_near(sx, sy, start_snap)
        P = Plan()
        if not near:
            P.reason = "start not within %.1f yd of known ground" % start_snap
            return P
        dist = {}
        heap = []
        d0 = near[0][0]
        for d, i in near:
            if d <= d0 + 0.3:
                dist[i] = d
                heapq.heappush(heap, (d, i))
        exit_node = None
        while heap:
            d, k = heapq.heappop(heap)
            if d > dist.get(k, 1e18):
                continue
            if self.gadj[k] and self.in_avoid(*self.to_pct(self.gx[k], self.gy[k]), margin=1.0) is None:
                exit_node = k
                break
            for (j, _w) in self.gadj[k]:
                nd = d + math.hypot(self.gx[j] - self.gx[k], self.gy[j] - self.gy[k])
                if nd < dist.get(j, 1e18):
                    dist[j] = nd
                    heapq.heappush(heap, (nd, j))
        if exit_node is None:
            P.reason = "no known way out of the avoid area"
            return P
        goal = self.to_pct(self.gx[exit_node], self.gy[exit_node])
        P = self.plan(start, goal, goal_snap=0.6, start_snap=start_snap, final_walk=False, allow_avoid=True)
        if P.ok:
            for q in P.points:
                q["mode"] = "run"
            P.notes.append("leaves the avoid area by the shortest known way (%.1f yd along the graph)" %
                           dist[exit_node])
            P.exit = goal
        return P

    def log_closed_edge(self, ax, ay, bx, by, reason, refresh=False):
        """Round 9: a transfer / junction edge closed for later plans (an `edgeahead` on it): closed_edges.tsv
        (x0 y0 x1 y1 map percent, reason). Both directions. Round 19: refresh=True applies it to a built map at once
        (refresh_late) instead of marking the map for a new build."""
        append_tsv(self.path("closed_edges.tsv"), ["t", "x0", "y0", "x1", "y1", "reason"],
                   [[stamp(), "%.4f" % ax, "%.4f" % ay, "%.4f" % bx, "%.4f" % by, reason]])
        if not (refresh and self.refresh_late(graph=True)):
            self.built = False

    def _against_costs(self, info):
        """Round 14b: every graph edge that crosses a logged step / drop episode against its direction (more than 120
        deg off the direction it was walked down, within OWN_CROSS_TOL_YD of the episode) and is not proven (no real
        executor crossing in that direction under own_passed, no ok jump there) costs against_cost_yd more in the
        route search. against_unproven_edges = those edges (counted per plan).

        Round 19: the marks of each episode (which edge of which node list) are kept; after an incremental graph build
        only the episodes near a rebuilt node list or near a changed stall / jump / episode are judged again, and only
        the node lists whose marks changed are rebuilt (the weights of a list are its scratch weights plus one
        against_cost_yd per mark, added in episode order)."""
        cost = float(getattr(self, "against_cost_yd", AGAINST_COST_YD))
        self.against_unproven_edges = {}        # (i, j) -> episode index (one physical crossing = one episode)
        gx, gy, adj = self.gx, self.gy, self.gadj
        tol = OWN_CROSS_TOL_YD
        gr = self._gr
        sd_now = getattr(self, "stepdowns", [])
        eps_now = [(k_, q[0], q[1], q[2]) for k_, q in enumerate(sd_now) if q[4] in ("step", "drop")]
        snap = {"stepdowns": [(q[0], q[1], q[2], q[4]) for q in sd_now],
                "stalls": list(getattr(self, "known_stalls", [])),
                "jumps": [(jp["wx"], jp["wy"], jp["state"]) for jp in getattr(self, "jumps", [])]}
        inc = gr.get("redo") is not None       # the graph build before was incremental: lists not rebuilt keep marks
        old_a = gr.get("against_prev") if inc else None
        prev = old_a
        if prev is not None and (prev["cost"] != cost or
                                 prev["snap"]["stepdowns"] != snap["stepdowns"][:len(prev["snap"]["stepdowns"])]):
            prev = None
        dirty = None
        if prev is not None:
            # changed points: rebuilt node lists (new positions; removed nodes at their old positions), stalls and
            # jumps that differ, episodes added since
            redo = gr["redo"]
            pts_n = [(gx[k], gy[k]) for k in redo]
            ogx, ogy = gr["ogx"], gr["ogy"]
            pts_n += [(ogx[k], ogy[k]) for k in range(len(gx), gr["n_old"])]
            pts_p = [(q[0], q[1]) for q in set(prev["snap"]["stalls"]) ^ set(snap["stalls"])]
            pts_p += [(q[0], q[1]) for q in set(prev["snap"]["jumps"]) ^ set(snap["jumps"])]
            n_prev = len(prev["snap"]["stepdowns"])
            new_eps = [q for q in sd_now[n_prev:]]

            def grid(pts, T=4.0):
                g = {}
                for (x, y) in pts:
                    g.setdefault((int(x // T), int(y // T)), []).append((x, y))
                return g
            gn, gp = grid(pts_n), grid(pts_p)

            def near(g, x, y, r, T=4.0):
                for ci in range(int((x - r) // T), int((x + r) // T) + 1):
                    for cj in range(int((y - r) // T), int((y + r) // T) + 1):
                        for (px, py) in g.get((ci, cj), ()):
                            if math.hypot(px - x, py - y) <= r:
                                return True
                return False
            dirty = set()
            for (k_, p0, p1, hd) in eps_now:
                if k_ >= n_prev:
                    dirty.add(k_)
                    continue
                mx, my = (p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0
                rr = math.hypot(p1[0] - p0[0], p1[1] - p0[1]) / 2.0 + 2.0
                if near(gn, mx, my, max(rr, 3.5) + 0.5) or near(gp, mx, my, 5.0) or \
                        any(dist_pt_seg(mx, my, q[0][0], q[0][1], q[1][0], q[1][1]) <= 3.0 for q in new_eps):
                    dirty.add(k_)
            info["against_episodes_judged"] = len(dirty)
        # A dense street needs the same drop evidence after an ordinary route update.
        dense_update = (inc and type(self) is NavMap and self.mapid == 1453 and fast_plan_on(self))
        dense_rows = None
        marks = {}
        for (k_, p0, p1, hd) in eps_now:
            if dirty is not None and k_ not in dirty:
                marks[k_] = prev["marks"].get(k_, [])
                continue
            mk = []
            mx, my = (p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0
            rr = math.hypot(p1[0] - p0[0], p1[1] - p0[1]) / 2.0 + 2.0
            bx0, bx1 = min(p0[0], p1[0]) - tol, max(p0[0], p1[0]) + tol
            by0, by1 = min(p0[1], p1[1]) - tol, max(p0[1], p1[1]) + tol
            if info.get("manual_hazard_cells"):
                # The nearest successful jump is accepted for every heading by the test below.
                jump = self.jump_near(mx, my, 1.5)
                if jump is not None and jump["state"] == "ok":
                    marks[k_] = mk
                    continue
            proof = None        # lazily: (stall-blocked, crossings, ok jump near)
            memo = {}
            ux, uy = math.cos(math.radians(hd)), math.sin(math.radians(hd))
            # round 15c: everything own_passed(mid, heading, r=1.5) needs is gathered once per episode (the stall
            # test, the episodes near the middle, the executor's crossing edges there); the verdict per 15 deg heading
            # bucket (the bucket's first edge decides, as in round 14b) then only filters those crossings
            near = self.nodes_near(mx, my, rr)
            if (dense_update or info.get("manual_hazard_cells")) and len(near) >= 96 and 0.0 <= hd <= 360.0:
                if dense_rows is None:
                    # Dense grader source SHA-256: 47c92c5af791076b5086b02d93549d278ecd3aa84c3e837ed7ee708b1dd34c1a
                    from navdense import HeadingRows
                    dense_rows = HeadingRows(self)
                marks[k_] = dense_rows.marks(near, p0, p1, hd, mx, my, tol)
                continue
            for d, i in near:
                xi, yi = gx[i], gy[i]
                for idx, (j, w) in enumerate(adj[i]):
                    xj, yj = gx[j], gy[j]
                    if (xj - xi) * ux + (yj - yi) * uy >= 0.0:
                        continue    # within 90 deg of the way down: certainly not against it (cheap pre-test)
                    if max(xi, xj) < bx0 or min(xi, xj) > bx1 or max(yi, yj) < by0 or min(yi, yj) > by1:
                        continue    # its bounding box is farther than tol from the episode's
                    eh = math.degrees(math.atan2(yj - yi, xj - xi)) % 360.0
                    if abs((eh - hd + 180.0) % 360.0 - 180.0) <= 120.0:
                        continue    # not against the direction it was walked down
                    if not seg_seg_le(xi, yi, xj, yj, p0[0], p0[1], p1[0], p1[1], tol):
                        continue
                    if not _overlaps_episode(xi, yi, xj, yj, p0, p1):
                        continue    # ends next to the episode without passing over it (the line before / after it)
                    if proof is None:
                        blocked = self._own_stall_blocked(mx, my)
                        eps = self._eps_near(mx, my, 1.5 + 1.0)
                        crs = self._own_crossings(mx, my, 1.5, eps, tol) if (eps and not blocked) else []
                        jp = self.jump_near(mx, my, 1.5)
                        proof = (blocked, crs, jp is not None and jp["state"] == "ok")
                    hk = int(eh // 15)      # per 15 deg bucket, decided by its first edge (as in round 14b)
                    pr = memo.get(hk)
                    if pr is None:
                        pr = (not proof[0] and _own_from_crossings(proof[1], eh) is not None) or proof[2]
                        memo[hk] = pr
                    if pr:
                        continue
                    mk.append((i, idx, j))
            marks[k_] = mk
        # apply: every list rebuilt by the graph build, and every list whose marks changed, gets its marks
        bynode = {}
        for (k_, _p0, _p1, _hd) in eps_now:
            for (i, idx, j) in marks[k_]:
                self.against_unproven_edges[(i, j)] = k_
                bynode.setdefault(i, []).append((idx, j))
        if not inc:
            apply_to = set(bynode)
        else:
            apply_to = set(gr["redo"])
            if old_a is None:
                ob = dict((i, ("?",)) for i in range(len(gx)))   # unknown old marks: every list from scratch
            else:
                ob = old_a["bynode"]
            for i in set(ob) | set(bynode):
                if i < len(gx) and ob.get(i) != bynode.get(i) and i not in apply_to:
                    # a list with the old marks on it: back to its scratch weights first
                    U_ = gr["U"][i]
                    fl = gr["failed"]
                    lst = [(j, w) for (j, w) in U_ if (i, j) not in fl]
                    for (a_, b_) in gr["tp"]:
                        if a_ == i:
                            lst.append((b_, PORTAL_COST))
                    adj[i] = lst
                    apply_to.add(i)
                    gr["redo"].add(i)
        if cost > 0:
            added = getattr(self, "_against_added", set())
            for i in apply_to:
                for (idx, j) in bynode.get(i, ()):
                    if (i, j) not in added:
                        jj, w = adj[i][idx]
                        adj[i][idx] = (jj, w + cost)
        gr["against"] = {"cost": cost, "snap": snap, "marks": marks, "bynode": bynode}
        gr["against_prev"] = gr["ogx"] = gr["ogy"] = None       # nothing of the build before is needed any more
        info["against_unproven_edges"] = len(self.against_unproven_edges)
        info["against_cost_yd"] = cost

    def leg_against_unproven(self, leg):
        """Round 14b: places (x, y map percent) where the leg's segments cross a step / drop episode against its
        direction and the crossing is not proven (own_passed None, no ok jump)."""
        if fast_plan_on(self):
            return self._fp_leg_against_unproven(leg)
        out = []
        for a, b in zip(leg, leg[1:]):
            ax, ay = self.to_yd(a["x"], a["y"])
            bx, by = self.to_yd(b["x"], b["y"])
            if math.hypot(bx - ax, by - ay) < 0.1:
                continue
            h = math.degrees(math.atan2(by - ay, bx - ax)) % 360.0
            for (p0, p1, hd, _v, kind) in getattr(self, "stepdowns", []):
                if kind not in ("step", "drop") or abs((h - hd + 180.0) % 360.0 - 180.0) <= 120.0:
                    continue
                if seg_seg_dist(ax, ay, bx, by, p0[0], p0[1], p1[0], p1[1]) > OWN_CROSS_TOL_YD + 0.7 or \
                        not _overlaps_episode(ax, ay, bx, by, p0, p1):
                    continue
                mx, my = (p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0
                if self.own_passed(mx, my, h, r=1.5) is not None:
                    continue
                jp = self.jump_near(mx, my, 1.5)
                if jp is not None and jp["state"] == "ok":
                    continue
                out.append(self.to_pct(mx, my))
        return out

    def _fp_sd_cands(self, ax, ay, bx, by, tol):
        """fast_plan: indices (ascending) of the step-down episodes whose bounding box lies within tol + 0.05 yd of the
        bounding box of segment a-b (yards), from the 4 yd grid of _eps_near. Every episode farther than tol from the
        segment in either axis is left out, so a loop over these indices meets every episode a loop over the whole
        list could accept, in the same order."""
        sd = getattr(self, "stepdowns", [])
        g = getattr(self, "_ep_grid", None)
        if g is None or g[0] is not sd:
            self._eps_near(ax, ay, 0.0)     # makes the grid of this list (same code)
            g = self._ep_grid
        t = tol + 0.05
        x0, x1 = min(ax, bx) - t, max(ax, bx) + t
        y0, y1 = min(ay, by) - t, max(ay, by) + t
        cells = g[1]
        found = set()
        for ci in range(int(x0 // 4.0), int(x1 // 4.0) + 1):
            for cj in range(int(y0 // 4.0), int(y1 // 4.0) + 1):
                c = cells.get((ci, cj))
                if c:
                    found.update(c)
        out = []
        for k_ in sorted(found):
            p0, p1 = sd[k_][0], sd[k_][1]
            if max(p0[0], p1[0]) < x0 or min(p0[0], p1[0]) > x1 or max(p0[1], p1[1]) < y0 or \
                    min(p0[1], p1[1]) > y1:
                continue
            out.append(k_)
        return out

    def _fp_leg_against_unproven(self, leg):
        """fast_plan: leg_against_unproven with the episodes of each segment taken from _fp_sd_cands (the same tests
        in the same order on the episodes that can pass the distance test)."""
        out = []
        sd = getattr(self, "stepdowns", [])
        tol_ = OWN_CROSS_TOL_YD + 0.7
        for a, b in zip(leg, leg[1:]):
            ax, ay = self.to_yd(a["x"], a["y"])
            bx, by = self.to_yd(b["x"], b["y"])
            if math.hypot(bx - ax, by - ay) < 0.1:
                continue
            h = math.degrees(math.atan2(by - ay, bx - ax)) % 360.0
            for k_ in self._fp_sd_cands(ax, ay, bx, by, tol_):
                (p0, p1, hd, _v, kind) = sd[k_]
                if kind not in ("step", "drop") or abs((h - hd + 180.0) % 360.0 - 180.0) <= 120.0:
                    continue
                if seg_seg_dist(ax, ay, bx, by, p0[0], p0[1], p1[0], p1[1]) > OWN_CROSS_TOL_YD + 0.7 or \
                        not _overlaps_episode(ax, ay, bx, by, p0, p1):
                    continue
                mx, my = (p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0
                if self.own_passed(mx, my, h, r=1.5) is not None:
                    continue
                jp = self.jump_near(mx, my, 1.5)
                if jp is not None and jp["state"] == "ok":
                    continue
                out.append(self.to_pct(mx, my))
        return out

    def own_covers_segment(self, ax, ay, bx, by, tol=0.7, heading=None):
        """Round 11: the executor's own clean track covers the segment a-b (yards): every point every 0.5 yd has an
        executor (VERIFIED) node within tol yd, either direction, and no logged stall within 1.5 yd of it. Round 33b:
        with heading (degrees, the direction of travel along a->b) a stall counts only when its own heading lies within
        90 deg of it (a stall walking the other way is no proof against this direction); None = any stall counts."""
        self.ensure()
        L = math.hypot(bx - ax, by - ay)
        n = max(1, int(L / 0.5))
        for k in range(n + 1):
            px, py = ax + (bx - ax) * k / n, ay + (by - ay) * k / n
            if not any(self.gkind[i] == VERIFIED for _d, i in self.nodes_near(px, py, tol)):
                return False
            for (sx_, sy_, h_) in getattr(self, "known_stalls", []):
                if heading is not None and abs((h_ - heading + 180.0) % 360.0 - 180.0) > 90.0:
                    continue    # round 33b: a stall in the other direction
                if math.hypot(sx_ - px, sy_ - py) <= 1.5:
                    return False
        return True

    def _seed_edges_near(self, px, py, r):
        """Round 18: recorded (SEED) line edges near (px, py) yards: [(dist, heading, poly, arc)] of consecutive alive
        nodes of one seed polyline whose segment lies within r yd."""
        out = []
        seen = set()
        n = len(self.gx)
        for _d, i in self.nodes_near(px, py, r + NODE_STEP + 0.5):
            if self.gkind[i] != SEED:
                continue
            for j in (i - 1, i + 1):
                if j < 0 or j >= n or self.gkind[j] != SEED or self.gpoly[j] != self.gpoly[i]:
                    continue
                a, b = (j, i) if j < i else (i, j)
                if (a, b) in seen or not (self.galive[a] and self.galive[b]):
                    continue
                seen.add((a, b))
                d = dist_pt_seg(px, py, self.gx[a], self.gy[a], self.gx[b], self.gy[b])
                if d <= r:
                    h = math.degrees(math.atan2(self.gy[b] - self.gy[a], self.gx[b] - self.gx[a])) % 360.0
                    out.append((d, h, self.gpoly[a], self.garc[a]))
        return out

    def seed_two_way(self, ax, ay, bx, by, on_yd=None, opp_yd=None):
        """Round 18: the segment a-b (yards) lies on a recorded line walked in its direction (a SEED edge within on_yd,
        heading within 45 deg) and a recorded pass the other way lies beside it (a SEED edge within opp_yd heading more
        than 135 deg off) at every point every 0.5 yd; the two passes are different polylines or parts of one polyline
        more than LOOP_GAP_YD apart along it. Inside a levels zone: never. Round 33: either pass may carry the segment:
        the nearer of the two edges (one in the segment's direction, one against it) lies within on_yd and the other
        within opp_yd."""
        self.ensure()
        on_yd = SEED_ON_LINE_YD if on_yd is None else on_yd
        opp_yd = float(getattr(self, "seed_two_way_yd", SEED_TWO_WAY_YD)) if opp_yd is None else opp_yd
        L = math.hypot(bx - ax, by - ay)
        if L < 1e-6:
            return False
        hs = math.degrees(math.atan2(by - ay, bx - ax)) % 360.0
        n = max(1, int(L / 0.5))
        for k in range(n + 1):
            px, py = ax + (bx - ax) * k / n, ay + (by - ay) * k / n
            if self.in_levels(*self.to_pct(px, py)) is not None:
                return False
            near = self._seed_edges_near(px, py, max(on_yd, opp_yd))
            fwd = [(d, p, a) for (d, h, p, a) in near if abs((h - hs + 180.0) % 360.0 - 180.0) <= 45.0]
            rev = [(d, p, a) for (d, h, p, a) in near if abs((h - hs + 180.0) % 360.0 - 180.0) >= 135.0]
            if not any((pf != pr or abs(af - ar) > LOOP_GAP_YD) and min(df, dr) <= on_yd and max(df, dr) <= opp_yd
                       for (df, pf, af) in fwd for (dr, pr, ar) in rev):
                return False
        return True

    def seed_polys_on(self, ax, ay, bx, by, tol=None):
        """Round 18: the recorded polylines that cover the segment a-b (yards): every point every 0.5 yd has a SEED edge
        of that polyline within tol (either direction). Returns (all points covered by some recorded line, set of the
        polylines near both ends)."""
        self.ensure()
        tol = SEED_ON_LINE_YD if tol is None else tol
        L = math.hypot(bx - ax, by - ay)
        n = max(1, int(L / 0.5))
        ends = []
        for k in range(n + 1):
            px, py = ax + (bx - ax) * k / n, ay + (by - ay) * k / n
            polys = set(p for (_d, _h, p, _a) in self._seed_edges_near(px, py, tol))
            if not polys:
                return False, set()
            if k in (0, n):
                ends.append(polys)
        return True, (ends[0] & ends[-1]) if ends else set()

    # -- round 20: trusted stretches of recorded lines (bridges, demonstrations) --------------------------------------
    def _trust_memo(self):
        """Round 20: the per-build memo of the trusted-stretch queries (derived lazily from the build products, never
        written into them): reset whenever a build replaced the node arrays, the bridge flags or the cell classes."""
        self.ensure()
        side = float(getattr(self, "bridge_side_yd", BRIDGE_SIDE_YD))
        margin = float(getattr(self, "bridge_margin_yd", BRIDGE_MARGIN_YD))
        key = (id(self.gx), id(self.gbridge), id(self.cls), len(self.gx), side, margin)
        mm = self.__dict__.get("_trust_cache")
        if mm is None or mm["key"] != key:
            mm = {"key": key, "side": side, "margin": margin, "pid_src": None, "pid_range": None, "bridge": {}}
            self._trust_cache = mm
        return mm

    def seed_line_src(self, i):
        """Round 20: the seed segment name ('seed:<tag>:<n>') of the recorded polyline graph node i lies on, or None
        (an executor track, or no name known)."""
        if self.gkind[i] != SEED:
            return None
        mm = self._trust_memo()
        if mm["pid_src"] is None:
            # the line ids of _graph_nodes: one per chunk of every seed polyline with chunks, in seed.tsv order
            out = {}
            nc = self.__dict__.get("_node_cache") or {}
            srcs = getattr(self, "seed_poly_src", []) or []
            pid = 0
            for k, chunks in enumerate(nc.get("seed") or []):
                if not chunks:
                    continue
                for _ch in chunks:
                    out[pid] = srcs[k] if k < len(srcs) else None
                    pid += 1
            mm["pid_src"] = out
        return mm["pid_src"].get(self.gpoly[i])

    def is_demo_node(self, i):
        """Round 20: node i lies on a line of a dense demonstration recording (seed segment 'seed:demo_...', written by
        `navmap.py demo`), not on a coarse trace seed ('seed:char1_...', 'seed:cut_...') or an executor track."""
        src = self.seed_line_src(i)
        return bool(src) and src.startswith(DEMO_SEED_PREFIX)

    def _water_both_sides(self, i, side):
        """Round 20: known water (WATER cells: minimap water seen from close up, swim / water.tsv / shapes; retracted
        sources and far-only observations are not WATER) within side yd on the left AND on the right of node i, looking
        across the line's local direction every 0.25 yd (the search of _side_clearance)."""
        n = len(self.gx)
        ux, uy = self._node_dir(i, self.gx, self.gy, self.gpoly, n)
        nx_, ny_ = -uy, ux
        for sd in (1.0, -1.0):
            hit = False
            for st_ in range(1, int(side / 0.25) + 1):
                lat = st_ * 0.25
                c = (int(math.floor(self.gx[i] + nx_ * sd * lat)), int(math.floor(self.gy[i] + ny_ * sd * lat)))
                if self.cls.get(c) == WATER:
                    hit = True
                    break
            if not hit:
                return False
        return True

    def line_nodes(self, pid):
        """Round 20: the node indices of line pid in order (the nodes of one line id are consecutive)."""
        mm = self._trust_memo()
        rng = mm["pid_range"]
        if rng is None:
            rng = {}
            for i, p_ in enumerate(self.gpoly):
                r_ = rng.get(p_)
                if r_ is None:
                    rng[p_] = [i, i]
                else:
                    r_[1] = i
            mm["pid_range"] = rng
        r_ = rng.get(pid)
        return range(r_[0], r_[1] + 1) if r_ else range(0)

    def _bridge_line(self, pid):
        """Round 20: {node: True} for the nodes of recorded line pid on a bridge stretch: within bridge_margin_yd along
        the line of a live node with known water on both sides within bridge_side_yd. With bridge_side_yd 12 the build's
        own per-node flag gbridge (_side_clearance, the same test with 12 yd) is used as it is."""
        mm = self._trust_memo()
        got = mm["bridge"].get(pid)
        if got is not None:
            return got
        idx = list(self.line_nodes(pid))
        side, margin = mm["side"], mm["margin"]
        arcs = []
        for i in idx:
            if not self.galive[i]:
                continue
            if (bool(self.gbridge[i]) if abs(side - 12.0) < 1e-9 else self._water_both_sides(i, side)):
                arcs.append(self.garc[i])
        res = {}
        if arcs:
            arcs.sort()
            for i in idx:
                a = self.garc[i]
                k = bisect.bisect_left(arcs, a)
                best = min(abs(arcs[q] - a) for q in (k - 1, k) if 0 <= q < len(arcs))
                if best <= margin + 1e-9:
                    res[i] = True
        mm["bridge"][pid] = res
        return res

    def node_on_bridge(self, i):
        """Round 20: recorded-line node i (kind SEED) lies on a bridge stretch (margin included)."""
        if self.gkind[i] != SEED:
            return False
        return bool(self._bridge_line(self.gpoly[i]).get(i))

    def trust_at(self, wx, wy, r=None):
        """Round 20: what makes the recorded ground at (wx, wy) yards trusted against the minimap tests: 'demo' (a live
        node of a demonstration line within r), 'bridge' (a live recorded-line node on a bridge stretch within r), or
        None. r defaults to SEED_ON_LINE_YD + 0.3 (graph nodes lie 1 yd apart along a line)."""
        self.ensure()
        r = SEED_ON_LINE_YD + 0.3 if r is None else r
        kind = None
        for _d, i in self.nodes_near(wx, wy, r):
            if self.gkind[i] != SEED or not self.galive[i]:
                continue
            if self.is_demo_node(i):
                return "demo"
            if kind is None and self.node_on_bridge(i):
                kind = "bridge"
        return kind

    def bridge_near(self, wx, wy, r=None):
        """Round 21: a live recorded-line node on a bridge stretch lies within r of (wx, wy) yards, whatever else lies
        near (trust_at answers 'demo' first when a demonstration node is near too, which hid the bridge of a trace seed
        running beside a demonstration line). r as in trust_at."""
        self.ensure()
        r = SEED_ON_LINE_YD + 0.3 if r is None else r
        for _d, i in self.nodes_near(wx, wy, r):
            if self.gkind[i] == SEED and self.galive[i] and self.node_on_bridge(i):
                return True
        return False

    def _demo_edge_near(self, px, py):
        for _d, i in self.nodes_near(px, py, SEED_ON_LINE_YD + NODE_STEP):
            if self.gkind[i] != SEED or not self.galive[i] or not self.is_demo_node(i):
                continue
            for j in (i - 1, i + 1):
                if 0 <= j < len(self.gx) and self.gpoly[j] == self.gpoly[i] and self.galive[j]:
                    a, b = min(i, j), max(i, j)
                    if dist_pt_seg(px, py, self.gx[a], self.gy[a], self.gx[b], self.gy[b]) <= SEED_ON_LINE_YD:
                        return True
        return False

    def segment_trust_parts(self, ax, ay, bx, by):
        """Round 20: the trusted parts of the segment a-b (yards) as [(t0, t1, kind)] covering 0..1 in order: the whole
        segment 'demo' when every point every 0.5 yd has a demonstration line edge within SEED_ON_LINE_YD (either
        direction); otherwise runs of points within 1 yd of a recorded-line node on a bridge stretch ('bridge', round
        21: also where a demonstration node is near as well) and runs of other points (None), split half way between
        two points. Inside a levels zone: [(0, 1, None)]."""
        self.ensure()
        L = math.hypot(bx - ax, by - ay)
        n = max(1, int(L / 0.5))
        demo = True
        flags = []
        for k in range(n + 1):
            px, py = ax + (bx - ax) * k / n, ay + (by - ay) * k / n
            if self.in_levels(*self.to_pct(px, py)) is not None:
                return [(0.0, 1.0, None)]
            if demo:
                demo = self._demo_edge_near(px, py)
            # round 21: a bridge node within reach counts even when a demonstration node is near too (trust_at
            # would answer 'demo' there, and a segment not wholly on the demonstration line lost the bridge)
            flags.append(self.bridge_near(px, py))
        if demo:
            return [(0.0, 1.0, "demo")]
        parts = []
        k0 = 0
        for k in range(1, n + 2):
            if k == n + 1 or flags[k] != flags[k0]:
                t0 = 0.0 if k0 == 0 else (k0 - 0.5) / n
                t1 = 1.0 if k == n + 1 else (k - 0.5) / n
                parts.append([t0, t1, "bridge" if flags[k0] else None])
                k0 = k
        # a part shorter than 0.75 yd is not worth a route point: it joins the part before (or after)
        merged = []
        for pt in parts:
            if merged and (pt[1] - pt[0]) * L < 0.75:
                merged[-1][1] = pt[1]
            elif merged and (merged[-1][1] - merged[-1][0]) * L < 0.75:
                merged[-1][1] = pt[1]
                merged[-1][2] = pt[2]
            else:
                merged.append(pt)
        out = []
        for pt in merged:
            if out and out[-1][2] == pt[2]:
                out[-1] = (out[-1][0], pt[1], pt[2])
            else:
                out.append(tuple(pt))
        return out

    def segment_trust(self, ax, ay, bx, by):
        """Round 20: 'demo' (the whole segment a-b lies on a demonstration line), 'bridge' (some of it lies on a bridge
        stretch), or None (segment_trust_parts)."""
        kinds = [k for (_t0, _t1, k) in self.segment_trust_parts(ax, ay, bx, by)]
        return "demo" if "demo" in kinds else ("bridge" if "bridge" in kinds else None)

    def mark_trusted(self, points):
        """Round 20: route points (map percent) of a plan or of a leg built elsewhere (detour, connector, bridge
        transfer legs): an explore segment on a trusted stretch of recorded ground gets 'noedge' (the executor's edge
        test off there; the executor round being built also switches its void test off) and the key 'trusted' ('demo'
        | 'bridge'). A segment only partly on a bridge stretch is split there (route points inserted) so that only that
        part carries noedge. Everything else of explore stays (water test, strict stall test, narrow). Points inside a
        levels zone (zone True) and door points are left alone. Returns (points, segments marked); the list is a new
        one when points were inserted."""
        nmark = 0
        out = [points[0]] if points else []
        for k in range(1, len(points)):
            q = points[k]
            fl = q.get("flags") or []
            if "explore" not in fl or q.get("zone") or "door" in fl:
                out.append(q)
                continue
            if q.get("trusted"):
                if "noedge" not in fl:
                    q["flags"] = list(fl) + ["noedge"]
                out.append(q)
                continue
            a = points[k - 1]
            ax, ay = self.to_yd(a["x"], a["y"])
            bx, by = self.to_yd(q["x"], q["y"])
            parts = self.segment_trust_parts(ax, ay, bx, by)
            for (t0, t1, kind) in parts:
                if t1 >= 1.0 - 1e-9:
                    p_ = q
                else:
                    p_ = dict(q)
                    p_["x"] = a["x"] + (q["x"] - a["x"]) * t1
                    p_["y"] = a["y"] + (q["y"] - a["y"]) * t1
                    p_["flags"] = [f for f in fl if f not in ("stop", "jump")]
                    p_["node"] = None
                    p_["tol"] = None
                if kind is not None:
                    p_["trusted"] = kind
                    if "noedge" not in p_["flags"]:
                        p_["flags"] = list(p_["flags"]) + ["noedge"]
                    nmark += 1
                out.append(p_)
        return out, nmark

    def leave_walk(self, points, max_yd=None):
        """Round 9 (the user's ruling: walk only near the NPC; leaving it is still near it): the first LAST_WALK yd
        of a leg that starts at an NPC's stand point are walk (why 'leave') where that piece of line has not been
        passed by the executor at running pace in that direction without a contact. Returns (points, walk yd)."""
        max_yd = LAST_WALK if max_yd is None else max_yd
        self.ensure()
        if len(points) < 2:
            return points, 0.0
        out = [dict(points[0])]
        acc = 0.0
        walked = 0.0
        for k in range(1, len(points)):
            a, b = out[-1], dict(points[k])
            if acc >= max_yd:
                out.append(b)
                continue
            L = self.yd_dist(a["x"], a["y"], b["x"], b["y"])
            if L < 1e-6:
                out.append(b)
                continue
            if acc + L > max_yd + 0.3:
                t = (max_yd - acc) / L
                c = dict(b)
                c["x"] = a["x"] + (b["x"] - a["x"]) * t
                c["y"] = a["y"] + (b["y"] - a["y"]) * t
                c["flags"] = [f for f in b.get("flags", []) if f in ("narrow", "explore", "noedge")]
                c["tol"] = None
                piece = [c, b]
            else:
                piece = [b]
            # round 34 (C2): the segment ending at a jump point and the one after it keep their mode (_annotate makes
            # them run; the executor refuses a jump in walk mode)
            jseg = "jump" in (b.get("flags") or []) or "jump" in (a.get("flags") or [])
            for q in piece:
                p0 = out[-1]
                Lq = self.yd_dist(p0["x"], p0["y"], q["x"], q["y"])
                if acc < max_yd - 1e-6 and q.get("mode") == "run" and not jseg:
                    ax_, ay_ = self.to_yd(p0["x"], p0["y"])
                    bx_, by_ = self.to_yd(q["x"], q["y"])
                    hd = math.degrees(math.atan2(by_ - ay_, bx_ - ax_)) % 360.0
                    n = max(1, int(Lq / 0.5))
                    passed = all(self._own_run_passed(ax_ + (bx_ - ax_) * j / n, ay_ + (by_ - ay_) * j / n, hd)
                                 for j in range(n + 1))
                    if not passed:
                        q["mode"] = "walk"
                        q["why"] = "leave"
                        walked += Lq
                acc += Lq
                out.append(q)
        return out, walked

    def in_nostep(self, x, y):
        """The nostep shape (dict with reason) containing (x, y) map percent, or None."""
        shapes = self.shapes if getattr(self, "built", False) and hasattr(self, "shapes") else self.read_nogo()
        for sh in shapes:
            if sh.get("cat") not in ("nostep", "levels"):
                continue    # round 16: a levels zone implies everything nostep does
            if sh["kind"] == "circle":
                if self.yd_dist(x, y, sh["x"], sh["y"]) <= sh["r"]:
                    return sh
            elif point_in_poly(x, y, sh["pts"]):
                return sh
        return None

    def in_levels(self, x, y):
        """Round 16: the levels shape (dict with reason) containing (x, y) map percent, or None."""
        shapes = self.shapes if getattr(self, "built", False) and hasattr(self, "shapes") else self.read_nogo()
        for sh in shapes:
            if sh.get("cat") != "levels":
                continue
            if sh["kind"] == "circle":
                if self.yd_dist(x, y, sh["x"], sh["y"]) <= sh["r"]:
                    return sh
            elif point_in_poly(x, y, sh["pts"]):
                return sh
        return None

    # -- round 16: levels zones and portals --------------------------------------------------------------------
    def _zone_flags(self, gx, gy, n):
        """Per node: inside a levels shape of nogo.tsv."""
        lvl = [sh for sh in getattr(self, "shapes", []) if sh.get("cat") == "levels"]
        out = [False] * n
        if not lvl:
            return out
        for i in range(n):
            px_, py_ = gx[i] / self.sx, gy[i] / self.sy
            for sh in lvl:
                if (sh["kind"] == "circle" and self.yd_dist(px_, py_, sh["x"], sh["y"]) <= sh["r"]) or \
                        (sh["kind"] == "poly" and point_in_poly(px_, py_, sh["pts"])):
                    out[i] = True
                    break
        return out

    def _match_portal(self, r, gx, gy, gpoly, garc, alive, h, n):
        """One portals.tsv row -> {tail, head, x0, y0, x1, y1, heading, src, t} (tail = the node at x0,y0 within
        PORTAL_SNAP_YD whose line runs within PORTAL_DEG of the heading, the end node of its line preferred; head =
        the node at x1,y1 within PORTAL_SNAP_YD, the start node of its line preferred), or a text saying why the
        row matched no nodes (build stats: never guessed)."""
        v = [ffloat(r.get(k)) for k in ("x0", "y0", "x1", "y1", "heading")]
        src = r.get("src") or ""
        if None in v:
            return "%s: incomplete row" % src
        ax, ay = self.to_yd(v[0], v[1])
        bx, by = self.to_yd(v[2], v[3])
        hd = v[4]

        def near(wx, wy):
            out = []
            k = int(math.ceil(PORTAL_SNAP_YD))
            for di in range(-k, k + 1):
                for dj in range(-k, k + 1):
                    for i in h.get((int(math.floor(wx)) + di, int(math.floor(wy)) + dj), ()):
                        d = math.hypot(gx[i] - wx, gy[i] - wy)
                        if d <= PORTAL_SNAP_YD:
                            out.append((d, i))
            return out

        def line_dir(i):
            if i + 1 < n and gpoly[i + 1] == gpoly[i]:
                return math.degrees(math.atan2(gy[i + 1] - gy[i], gx[i + 1] - gx[i])) % 360.0
            if i > 0 and gpoly[i - 1] == gpoly[i]:
                return math.degrees(math.atan2(gy[i] - gy[i - 1], gx[i] - gx[i - 1])) % 360.0
            return None
        tails = []
        for d, i in near(ax, ay):
            ld = line_dir(i)
            if ld is None or abs((ld - hd + 180.0) % 360.0 - 180.0) > PORTAL_DEG:
                continue
            is_end = not (i + 1 < n and gpoly[i + 1] == gpoly[i])
            tails.append((0 if is_end else 1, d, i))
        heads = []
        for d, i in near(bx, by):
            is_start = not (i > 0 and gpoly[i - 1] == gpoly[i])
            heads.append((0 if is_start else 1, d, i))
        if not tails:
            return "%s %.4f,%.4f -> %.4f,%.4f: no node within %.1f yd of the start running within %.0f deg of %.0f" % (
                src, v[0], v[1], v[2], v[3], PORTAL_SNAP_YD, PORTAL_DEG, hd)
        if not heads:
            return "%s %.4f,%.4f -> %.4f,%.4f: no node within %.1f yd of the end" % (
                src, v[0], v[1], v[2], v[3], PORTAL_SNAP_YD)
        tail = min(tails)[2]
        head = min(heads)[2]
        if tail == head:
            return "%s: start and end match the same node" % src
        return {"tail": tail, "head": head, "x0": v[0], "y0": v[1], "x1": v[2], "y1": v[3], "heading": hd,
                "src": src, "t": r.get("t", ""), "head_poly": gpoly[head], "head_arc": garc[head]}

    def zone_node(self, i):
        gz = getattr(self, "gzone", None)
        return bool(gz and gz[i])

    def cont_of(self, i):
        """Continuity record of node i: {node, gpoly, garc, x, y} (x, y map percent); survives a rebuild that keeps
        the line (resolve_cont)."""
        x, y = self.to_pct(self.gx[i], self.gy[i])
        return {"node": i, "gpoly": self.gpoly[i], "garc": self.garc[i], "x": x, "y": y}

    def resolve_cont(self, cont, wx, wy, r=None):
        """Node for a continuity record (node id or cont_of dict) near (wx, wy) yards, or None: the same line within
        3 yd of the recorded arc position, else the recorded node itself when it lies within r of (wx, wy)."""
        if cont is None:
            return None
        r = LEVEL_START_YD + 1.0 if r is None else r
        if isinstance(cont, int):
            if 0 <= cont < len(self.gx) and self.galive[cont] and \
                    math.hypot(self.gx[cont] - wx, self.gy[cont] - wy) <= r:
                return cont
            return None
        best = None
        for d, i in self.nodes_near(wx, wy, r):
            if self.gpoly[i] != cont.get("gpoly"):
                continue
            da = abs(self.garc[i] - cont.get("garc", 0.0))
            if da > 3.0:
                continue
            cx, cy = self.to_yd(cont.get("x", 0.0), cont.get("y", 0.0))
            if math.hypot(self.gx[i] - cx, self.gy[i] - cy) > 3.0:
                continue    # same poly id but another line (the graph was rebuilt from other data)
            if best is None or (da, d) < best[0]:
                best = ((da, d), i)
        return best[1] if best else None

    def _stretches(self, cands):
        """Candidate nodes [(d, i)] grouped into stretches: one line, arc positions within LEVEL_STRETCH_GAP_YD of
        each other. Returns [{nodes, d, poly, ind}] nearest first (ind: majority INDOORS bit or None)."""
        out = []
        for d, i in sorted(cands, key=lambda q: (self.gpoly[q[1]], self.garc[q[1]])):
            if out and out[-1]["poly"] == self.gpoly[i] and \
                    self.garc[i] - out[-1]["arc"] <= LEVEL_STRETCH_GAP_YD:
                out[-1]["nodes"].append((d, i))
                out[-1]["arc"] = self.garc[i]
                out[-1]["d"] = min(out[-1]["d"], d)
            else:
                out.append({"nodes": [(d, i)], "poly": self.gpoly[i], "arc": self.garc[i], "d": d})
        # round 17: two stretches holding the two ends of a joins.tsv join are one floor: merged into one stretch (the
        # nearer one's line names it), so start / goal continuity carries across the join
        jn = getattr(self, "gjoins", None) or []
        if jn and len(out) > 1:
            def holds(st, i):
                arcs = [self.garc[q] for _d, q in st["nodes"] if self.gpoly[q] == self.gpoly[i]]
                return bool(arcs) and \
                    min(arcs) - LEVEL_STRETCH_GAP_YD <= self.garc[i] <= max(arcs) + LEVEL_STRETCH_GAP_YD
            again = True
            while again and len(out) > 1:
                again = False
                for q in jn:
                    ia = [k for k, st in enumerate(out) if holds(st, q["a"])]
                    ib = [k for k, st in enumerate(out) if holds(st, q["b"])]
                    pair = next(((p, r) for p in ia for r in ib if p != r), None)
                    if pair is None:
                        continue
                    p, r = sorted(pair, key=lambda k: out[k]["d"])
                    out[p]["nodes"].extend(out[r]["nodes"])
                    out[p]["d"] = min(out[p]["d"], out[r]["d"])
                    out[p]["joined"] = out[p].get("joined", []) + [out[r]["poly"]] + out[r].get("joined", [])
                    del out[r]
                    again = True
                    break
        gind = getattr(self, "gind", None) or []
        for st in out:
            vals = [gind[i] for _d, i in st["nodes"] if i < len(gind) and gind[i] is not None]
            st["ind"] = None if not vals else (sum(1 for q in vals if q) * 2 >= len(vals))
            st["nodes"].sort()
        out.sort(key=lambda q: q["d"])
        return out

    def _stretch_text(self, sts, k=4):
        return "; ".join("line %d at %.4f,%.4f %.1f yd%s" % (
            st["poly"], self.to_pct(self.gx[st["nodes"][0][1]], self.gy[st["nodes"][0][1]])[0],
            self.to_pct(self.gx[st["nodes"][0][1]], self.gy[st["nodes"][0][1]])[1], st["d"],
            "" if st["ind"] is None else (" indoors" if st["ind"] else " outdoors")) for st in sts[:k])

    def level_start(self, wx, wy, cont=None, indoors=None):
        """Section B.3: start nodes for a character inside a levels zone at (wx, wy) yards. Candidates are the nodes
        within LEVEL_START_YD (any floor). Continuity (the node where the previous leg ended or a portal put it)
        decides; without it only an unambiguous choice: all candidates on one stretch of one line, or one stretch
        LEVEL_CLEAR_YD nearer than every other AND matching the INDOORS state when its nodes carry it.
        Returns ([(d, node)], why) or (None, reason)."""
        c = self.resolve_cont(cont, wx, wy)
        if c is not None:
            return [(math.hypot(self.gx[c] - wx, self.gy[c] - wy), c)], "continuity (line %d)" % self.gpoly[c]
        cands = [(d, i) for d, i in self.nodes_near(wx, wy, LEVEL_START_YD) if self.gadj[i]]
        if not cands:
            return None, "no known ground within %.0f yd%s" % (
                LEVEL_START_YD, "" if cont is None else " (and the continuity record matched no node here)")
        sts = self._stretches(cands)
        if len(sts) == 1:
            return sts[0]["nodes"], "one stretch of line %d within %.0f yd" % (sts[0]["poly"], LEVEL_START_YD)
        dropped = ""
        if indoors is not None:
            # round 19 (README to-do 25): a stretch whose nodes carry the other INDOORS state cannot be the floor the
            # character stands on: left out before the distances are compared (stretches without the information stay;
            # when every stretch contradicts, the rule below sees them all as before)
            keep = [st for st in sts if st["ind"] is None or st["ind"] == bool(indoors)]
            if keep and len(keep) < len(sts):
                dropped = "; left out (other INDOORS state): %s" % self._stretch_text(
                    [st for st in sts if st not in keep])
                sts = keep
                if len(sts) == 1:
                    return sts[0]["nodes"], "one stretch of line %d within %.0f yd matches INDOORS=%d%s" % (
                        sts[0]["poly"], LEVEL_START_YD, int(bool(indoors)), dropped)
        best, second = sts[0], sts[1]
        if best["d"] + LEVEL_CLEAR_YD <= second["d"]:
            if indoors is None or best["ind"] is None or best["ind"] == bool(indoors):
                return best["nodes"], "stretch of line %d is %.1f yd nearer than any other%s%s" % (
                    best["poly"], second["d"] - best["d"], "" if best["ind"] is None or indoors is None else
                    " and matches INDOORS=%d" % int(bool(indoors)), dropped)
            return None, ("the nearest stretch (%s) does not match the character's INDOORS=%d; %d stretches within "
                          "%.0f yd: %s" % (self._stretch_text([best], 1), int(bool(indoors)), len(sts),
                                           LEVEL_START_YD, self._stretch_text(sts)))
        return None, "%d stretches of known ground within %.0f yd (other floors or passes): %s%s" % (
            len(sts), LEVEL_START_YD, self._stretch_text(sts), dropped)

    def zone_way_out(self, start, cont=None, indoors=None, max_nodes=300000):
        """Round 16: from a start inside a levels zone (start node by level_start), does any recorded line lead to
        a node outside every levels zone? None when the start node cannot be told, else True / False (a portal
        that was walked only one way, e.g. into a room whose way back was never recorded, leaves False)."""
        self.ensure()
        sx, sy = self.to_yd(*start)
        sel, _why = self.level_start(sx, sy, cont=cont, indoors=indoors)
        if sel is None:
            return None
        seen = set(i for _d, i in sel)
        st = list(seen)
        while st and len(seen) < max_nodes:
            i = st.pop()
            if not self.gzone[i]:
                return True
            for (j, _w) in self.gadj[i]:
                if j not in seen:
                    seen.add(j)
                    st.append(j)
        return False

    def level_proof_lines(self, x, y):
        """Round 46 (2026-11-26, logs/nav2/menu_batch_tower5_1126_01.txt 03:22:01: "target 5498 -> unreached ...
        level_unknown_goal ... and 9 stretches within 1.5 yd of the stand point" although the account owner had opened
        the window of 5498 there at 02:59 with demo:hand_mage_1126 recording): the recorded lines named by the proof
        rows within LEVEL_PROOF_ROW_YD of the stand point (x, y map percent). demo_stands.tsv window=1 rows
        (src demo:<tag> -> seed segments 'seed:demo_<tag>:'; the rows keep no time), seed_spots.tsv rows (session
        <tag> -> 'seed:<tag>:', with the trace time t of the window), spots.tsv / learned_spots.tsv rows only when their
        src names a demo or seed line (an executor track cannot be named). Returns [{"prefix", "t", "what"}]."""
        out = []
        seen = set()

        def add(prefix, t, what, pt=None):
            if prefix not in seen:
                seen.add(prefix)
                out.append({"prefix": prefix, "t": t, "what": what, "pt": pt})

        def near(r_):
            px, py = ffloat(r_.get("x")), ffloat(r_.get("y"))
            return px is not None and py is not None and self.yd_dist(px, py, x, y) <= LEVEL_PROOF_ROW_YD

        def by_src(src, t, what, pt=None):
            src = (src or "").strip()
            if src.startswith("demo:") and len(src) > 5:
                add("seed:demo_%s:" % src[5:], t, what, pt)
            elif src.startswith("seed:") and len(src) > 5:
                add("seed:%s:" % src[5:].split(":")[0], t, what, pt)
        for r_ in read_tsv(self.path("demo_stands.tsv")):
            if (r_.get("window") or "0").strip() == "1" and near(r_):
                # round 46 review: the row's own point (yards): the demo recorded the person standing there, so the
                # pass of its line that holds a recorded point on it is the pass of the window (_proof_stretch)
                by_src(r_.get("src"), None, "demo_stands.tsv %s" % (r_.get("src") or ""),
                       self.to_yd(ffloat(r_.get("x")), ffloat(r_.get("y"))))
        for r_ in read_tsv(self.path("seed_spots.tsv")):
            ses = (r_.get("session") or "").strip()
            if ses and near(r_):
                add("seed:%s:" % ses, ffloat(r_.get("t")), "seed_spots.tsv %s t=%s" % (ses, r_.get("t") or "-"))
        for fn in ("spots.tsv", "learned_spots.tsv"):
            for r_ in read_tsv(self.path(fn)):
                # round 46 review: a spots.tsv row is proof only as a window (event window; rows without the column
                # are taken as before)
                if (r_.get("event") or "window").strip() != "window":
                    continue
                if near(r_):
                    by_src(r_.get("src") or r_.get("source"), None, "%s %s" % (fn, r_.get("src") or ""))
        return out

    def _seed_pids_of_poly(self):
        """Round 46: seed polyline index k (seed_polys order) -> the graph line ids of its chunks (the numbering
        seed_line_src uses)."""
        mm = self._trust_memo()
        if mm.get("pid_of_poly") is None:
            out = {}
            nc = self.__dict__.get("_node_cache") or {}
            pid = 0
            for k, chunks in enumerate(nc.get("seed") or []):
                if not chunks:
                    continue
                for _ch in chunks:
                    out.setdefault(k, []).append(pid)
                    pid += 1
            mm["pid_of_poly"] = out
        return mm["pid_of_poly"]

    def _proof_stretch(self, sts, proof, wx, wy, r):
        """Round 46: the stretches of sts that lie on the proof lines (level_proof_lines): [(stretch, why)], one per
        proof line that has one (each proof row is a window opened there, so each is a proven floor), or ([], why).
        Per line the nearest stretch; when that line passes the stand point more than once and the proof row keeps the
        time of the window, the pass whose recorded point nearest in time to it (within r of the stand point) lies on.
        (5694 at 03:22: proof rows of demo:r1124_154639, demo:hand_mage_1126 and a trace session within 0.3 yd.)"""
        def srcs(st):
            ps = [st["poly"]] + list(st.get("joined") or [])
            out = set()
            for _d, i in st["nodes"]:
                if self.gpoly[i] in ps:
                    s_ = self.seed_line_src(i)
                    if s_:
                        out.add(s_ + ":")
            return out
        tried = []
        got = []
        for pr in proof:
            on = [st for st in sts if any(q.startswith(pr["prefix"]) for q in srcs(st))]
            tried.append("%s (%d stretch(es))" % (pr["what"], len(on)))
            if not on:
                continue
            polys = getattr(self, "seed_polys", []) or []
            psrc = getattr(self, "seed_poly_src", []) or []
            t_win = pr.get("t")
            if len(on) > 1 and t_win is None and pr.get("pt") is not None:
                # round 46 review (2026-11-26): a demo_stands row keeps no time; the recorded point of its line within
                # LEVEL_PROOF_MATCH_YD of the row's own point gives the window time (the person stood on it)
                px_, py_ = pr["pt"]
                bm = None
                for k, pl in enumerate(polys):
                    if k >= len(psrc) or not (psrc[k] + ":").startswith(pr["prefix"]):
                        continue
                    for q in pl:
                        d_ = math.hypot(q[0] - px_, q[1] - py_)
                        if d_ <= LEVEL_PROOF_MATCH_YD and (bm is None or d_ < bm[0]):
                            bm = (d_, q[3])
                if bm is not None:
                    t_win = bm[1]
            if len(on) > 1 and t_win is not None:
                # the pass nearest in time to the window: the seed polyline holding the recorded point nearest in time
                best = None
                for k, pl in enumerate(polys):
                    if k >= len(psrc) or not (psrc[k] + ":").startswith(pr["prefix"]):
                        continue
                    for q in pl:
                        if math.hypot(q[0] - wx, q[1] - wy) <= r:
                            dt_ = abs(q[3] - t_win)
                            if best is None or dt_ < best[0]:
                                best = (dt_, k, q[0], q[1])
                if best is not None:
                    # one polyline can pass twice (a turn back within a step keeps it one line: two stretches of one
                    # line id, apart along it): the stretch with a node nearest that recorded point, when clearly so
                    pids = set(self._seed_pids_of_poly().get(best[1], []))
                    hit = [st for st in on if st["poly"] in pids or pids & set(st.get("joined") or [])]
                    hd = sorted((min(math.hypot(self.gx[i] - best[2], self.gy[i] - best[3]) for _d, i in st["nodes"]),
                                 k_) for k_, st in enumerate(hit))
                    if hd and (len(hd) == 1 or hd[0][0] + 0.1 <= hd[1][0]):
                        got.append((hit[hd[0][1]], "%s, the pass %.1f s from the window" % (pr["what"], best[0])))
                        continue
            if len(on) > 1 and on[0]["d"] + 0.5 > on[1]["d"]:
                # round 46 review (2026-11-26): one session can pass the stand point on two floors (the mage tower
                # demo hand_mage_1126 walks all of them); demo_stands rows keep no time, so "the nearest pass" was a
                # guess: taken only when it is clearly nearer (the round 16 rule's 0.5 yd), else this proof says nothing
                tried[-1] += " none clearly nearest of %d passes and no window time to pick one" % len(on)
                continue
            got.append((on[0], pr["what"] + ("" if len(on) == 1 else ", nearest of %d passes" % len(on))))
        return got, "; ".join(tried)

    def level_goal(self, wx, wy, r=LEVEL_GOAL_YD, proof=None):
        """Section B.4: goal nodes for a proven stand point inside a levels zone: the stretch the point lies on
        (within r; the nearest stretch must be 0.5 yd nearer than any other). Returns ([(d, node)], why) or
        (None, reason). Round 46: proof = level_proof_lines of the stand point: when the plane rule cannot tell, the
        stretch of the proof line decides (the person stood there with the window open, so the floor is known); no
        proof line within r leaves the rule as before."""
        cands = [(d, i) for d, i in self.nodes_near(wx, wy, r)]
        if not cands:
            return None, "no node of known ground within %.1f yd of the stand point" % r
        sts = self._stretches(cands)
        if len(sts) == 1 or sts[0]["d"] + 0.5 <= sts[1]["d"]:
            d0 = sts[0]["nodes"][0][0]
            return [(d, i) for d, i in sts[0]["nodes"] if d <= d0 + 0.3], "stand point on line %d" % sts[0]["poly"]
        extra = ""
        if proof:
            got, pwhy = self._proof_stretch(sts, proof, wx, wy, r)
            if got:
                sel, seen = [], set()
                for st, _w in got:
                    d0 = st["nodes"][0][0]
                    for d, i in st["nodes"]:
                        if d <= d0 + 0.3 and i not in seen:
                            seen.add(i)
                            sel.append((d, i))
                sel.sort()
                return sel, "stand point on line %s (proof line: %s; %d stretches within %.1f yd)" % (
                    "/".join(str(st["poly"]) for st, _w in got), "; ".join(w for _s, w in got), len(sts), r)
            extra = " (no stretch of a proof line: %s)" % pwhy
        return None, "%d stretches within %.1f yd of the stand point: %s%s" % (len(sts), r, self._stretch_text(sts),
                                                                              extra)

    def log_spot(self, npc_id, x, y, facing, src, event):
        append_tsv(self.path("spots.tsv"), ["t", "npc_id", "x", "y", "facing", "src", "event"],
                   [["%.3f" % now_s(), str(npc_id), "%.4f" % x, "%.4f" % y,
                     "" if facing is None else "%.1f" % facing, src, event]])

    # -- no-go shapes ----------------------------------------------------------
    def read_nogo(self, limit=None):
        shapes = []
        path = self.path("nogo.tsv")
        rows = read_tsv(path) if limit is None else read_tsv(path, limit)
        for r in rows:
            kind = (r.get("kind") or "").strip()
            nums = [ffloat(t) for t in (r.get("coords") or "").split()]
            if any(v is None for v in nums):
                continue
            if kind.startswith("noexplore"):
                cat, base = "noexplore", ("circle" if len(nums) == 3 else "poly")
            elif kind == "nostep":
                cat, base = "nostep", ("circle" if len(nums) == 3 else "poly")
            elif kind == "levels":
                # round 16: several floors over the same map position (not a hazard: the recorded lines stay)
                cat, base = "levels", ("circle" if len(nums) == 3 else "poly")
            elif kind == "field":
                # section 11.4: a field closes unknown / seen ground inside it, SEED-only edges and every edge of a
                # line a touch happened on; the executor's own clean lines stay usable in their walked direction
                cat, base = "field", "circle"
            elif kind == "avoid":
                # section 12.3: a keep-away area (attacks), not an obstacle and not a hazard of the ground
                cat, base = "avoid", ("circle" if len(nums) == 3 else "poly")
            elif kind in ("wcircle", "wpoly"):
                cat, base = "water", kind[1:]
            else:
                cat, base = "hazard", kind
            if base == "circle" and len(nums) >= 3:
                shapes.append({"kind": "circle", "x": nums[0], "y": nums[1], "r": nums[2],
                               "water": cat == "water", "cat": cat, "reason": r.get("reason", ""),
                               "field": kind == "field", "nogo_kind": kind})
            elif base == "poly" and len(nums) >= 6 and len(nums) % 2 == 0:
                shapes.append({"kind": "poly", "pts": list(zip(nums[0::2], nums[1::2])),
                               "water": cat == "water", "cat": cat, "reason": r.get("reason", "")})
        return shapes

    def nogo_cells(self, shapes=None, water=False, cat=None):
        """Cells of the hazard shapes (default), the water shapes (water=True) or of category cat
        ('hazard', 'water', 'noexplore')."""
        if cat is None:
            cat = "water" if water else "hazard"
        cells = set()
        for s in (self.read_nogo() if shapes is None else shapes):
            if s.get("cat", "hazard") != cat:
                continue
            if s["kind"] == "circle":
                wx, wy = self.to_yd(s["x"], s["y"])
                r = s["r"]
                for i in range(int(math.floor(wx - r)), int(math.floor(wx + r)) + 1):
                    for j in range(int(math.floor(wy - r)), int(math.floor(wy + r)) + 1):
                        if math.hypot(i + 0.5 - wx, j + 0.5 - wy) <= r:
                            cells.add((i, j))
            else:
                ypts = [self.to_yd(px, py) for (px, py) in s["pts"]]
                xs = [p[0] for p in ypts]
                ys = [p[1] for p in ypts]
                for i in range(int(math.floor(min(xs))), int(math.floor(max(xs))) + 1):
                    for j in range(int(math.floor(min(ys))), int(math.floor(max(ys))) + 1):
                        if point_in_poly(i + 0.5, j + 0.5, ypts):
                            cells.add((i, j))
        return cells

    def in_nogo(self, x, y, shapes):
        """Hazard or water shape containing (x, y); noexplore / nostep / avoid shapes do not count (seed stays
        usable)."""
        for s in shapes:
            if s.get("cat") in ("noexplore", "nostep", "avoid", "levels"):
                continue
            if s["kind"] == "circle":
                if self.yd_dist(x, y, s["x"], s["y"]) <= s["r"]:
                    return s
            elif point_in_poly(x, y, s["pts"]):
                return s
        return None

    # -- grid build ----------------------------------------------------------
    def _capsule(self, out, ax, ay, bx, by, r, val=None):
        """Mark cells whose centre is within r yd of segment a-b (yards). out: dict or set."""
        i0 = int(math.floor(min(ax, bx) - r))
        i1 = int(math.floor(max(ax, bx) + r))
        j0 = int(math.floor(min(ay, by) - r))
        j1 = int(math.floor(max(ay, by) + r))
        isdict = isinstance(out, dict)
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        for i in range(i0, i1 + 1):
            cx = i + 0.5
            for j in range(j0, j1 + 1):
                cy = j + 0.5
                if L2 <= 1e-12:
                    d2 = (cx - ax) ** 2 + (cy - ay) ** 2
                else:
                    t = ((cx - ax) * dx + (cy - ay) * dy) / L2
                    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
                    d2 = (cx - ax - t * dx) ** 2 + (cy - ay - t * dy) ** 2
                if d2 <= r * r:
                    if isdict:
                        c = (i, j)
                        if val is None or out.get(c, -1e18) < val:
                            out[c] = val if val is not None else 1
                    else:
                        out.add((i, j))

    def _disc(self, out, wx, wy, r, val=None):
        self._capsule(out, wx, wy, wx, wy, r, val)

    def _segments_from_rows(self, rows):
        """rows: dicts with seg, x, y (percent) -> list of polylines in yards"""
        segs = []
        cur_id = None
        cur = []
        for r in rows:
            x, y = ffloat(r.get("x")), ffloat(r.get("y"))
            if x is None or y is None:
                continue
            sid = r.get("seg")
            if sid != cur_id:
                if cur:
                    segs.append((cur_id, cur))
                cur = []
                cur_id = sid
            cur.append((x * self.sx, y * self.sy, ffloat(r.get("t"), 0.0), r))
        if cur:
            segs.append((cur_id, cur))
        return segs

    def build(self, quiet=True, full=False):
        """Round 19: full=True (or env NAVMAP_FULL_BUILD=1, or config build_cache_enabled false) builds the graph from
        scratch; otherwise only what changed since the last build of this NavMap (or the build cache on disk, read by
        the first build of a NavMap) is computed again (same result). The garbage collector is off during a build: its
        full passes over the large node and edge lists took 0.2-0.3 s at random places of a build."""
        self.__dict__["_held"] = False      # round 26: a build ends a hold
        t0w = time.time()
        gc_on = gc.isenabled()
        gc.disable()
        loaded = False
        # round 42 (B4): the stat signature of the build's input files, taken before they are read (the products of
        # this build cover at least these states); round 42: a build that did not finish leaves no cache behind
        sig = self._input_sig()
        self.__dict__["_build_incomplete"] = True
        try:
            if not full and getattr(self, "build_cache_enabled", True) and not getattr(self, "built_once", False) \
                    and os.environ.get("NAVMAP_FULL_BUILD", "") != "1":
                loaded = self.load_build_cache(sig=sig)
            self._build_gen = getattr(self, "_build_gen", 0) + 1
            info = self._build(quiet, full)
            self.__dict__["_build_incomplete"] = False
            self.__dict__["_inputs_sig_built"] = sig
            self.__dict__["_built_here"] = True
            self._obs_prime()       # round 41 (stage B): the writers' dedup state from the fold just made
        finally:
            gc_after_build()
            if gc_on:
                gc.enable()
            # round 26: wall seconds of builds by thread (the driver's time account: build_wait_s)
            key = "build_wall_main" if threading.current_thread() is threading.main_thread() else "build_wall_bg"
            self.__dict__[key] = self.__dict__.get(key, 0.0) + (time.time() - t0w)
        info["cache_loaded"] = loaded
        if loaded and info.get("graph_build") == "full" and getattr(self, "_cache_saved_gen", None) == self._build_gen:
            self._cache_saved_gen = None    # round 42 (review): a full graph build is never left unsaved
        # round 42 (B4): this build left the products the cache file holds (nothing to write)
        info["cache_inputs_unchanged"] = bool(loaded and getattr(self, "_cache_saved_gen", None) ==
                                              self._build_gen)
        if info.get("graph_build") == "full" and getattr(self, "build_cache_enabled", True) and \
                getattr(self, "build_cache_autosave", False):
            self.save_build_cache()
        return info

    # round 19: the files the cell layers of a build read (refresh_late applies later rows only while these are
    # unchanged since the build)
    CELL_INPUTS = ("nogo.tsv", "falls.tsv", "walked.tsv", "water.tsv", "mmwater.tsv", "retract.tsv", "water_mask.tsv",
                   "water_known.tsv", "void.tsv", "stall_ignore.tsv", "stalls.tsv", "seed.tsv", "stepdown.tsv",
                   "stepdown_hops.tsv", "mmcover.tsv", "contacts.tsv", "jumps.tsv")

    def _cell_sig(self):
        out = []
        for name in self.CELL_INPUTS:
            try:
                st = os.stat(self.path(name))
                out.append((name, st.st_size, st.st_mtime_ns))
            except OSError:
                out.append((name, None, None))
        return out

    def _build(self, quiet=True, full=False):
        t0 = time.time()
        self._sig_cells = self._cell_sig()
        # round 19: the graph build patches the kept products in place; until this build ends they are not a base for
        # another one (an interrupted build is followed by a build from scratch). The products kept are read below.
        if getattr(self, "built_once", False):
            self._prev_ok = True
            self.built_once = False
        else:
            self._prev_ok = False
        self._force_full = bool(full) or os.environ.get("NAVMAP_FULL_BUILD", "") == "1" or \
            not getattr(self, "build_cache_enabled", True)
        info = {}
        shapes = self.read_nogo()
        hazard = self.nogo_cells(shapes)
        shape_haz = set(hazard)
        self.noexplore = self.nogo_cells(shapes, cat="noexplore")
        self.field_cells = self.nogo_cells(shapes, cat="field")
        info["nogo_cells"] = len(hazard)
        # falls
        for r in read_tsv(self.path("falls.tsv")):
            x0, y0, x1, y1 = [ffloat(r.get(k)) for k in ("x0", "y0", "x1", "y1")]
            if None in (x0, y0):
                continue
            if "nohazard" in (r.get("note") or "") or "nohazard" in (r.get("src") or ""):
                continue    # covered by a nostep circle; a disc here would cut the floor below
            ax, ay = self.to_yd(x0, y0)
            if x1 is not None and y1 is not None:
                bx, by = self.to_yd(x1, y1)
                d = math.hypot(bx - ax, by - ay)
                if d > 0.1:
                    ex, ey = ax + (bx - ax) / d * 0.8, ay + (by - ay) / d * 0.8
                    self._capsule(hazard, ax, ay, ex, ey, FALL_R)
                    continue
            self._disc(hazard, ax, ay, FALL_R)
        # verified (executor) ground, cell -> last time walked clean
        verified, vcentre = self._walked_layers()
        # water: strong = swimming seen; weak = masks (overridden by later clean executor walks)
        water_strong = set()
        water_weak = set()
        mm_near = set()     # minimap water seen from within MM_NEAR_YD (or distance unknown)
        mm_far = set()      # seen only from farther away: drawn, not planned around
        retracted = set(r.get("src", "") for r in read_tsv(self.path("retract.tsv")))
        for r in read_tsv(self.path("water.tsv")):
            x, y, rr = ffloat(r.get("x")), ffloat(r.get("y")), ffloat(r.get("r_yd"), 0.6)
            if x is None or y is None:
                continue
            kind = r.get("kind") or ""
            if kind == "minimap":
                # rows written before the seen distance existed: treated as seen from close up
                if r.get("src", "") not in retracted:
                    mm_near.update(self.grid_cells4(x, y))
                continue
            wx, wy = self.to_yd(x, y)
            tgt = water_strong if kind == "swim" else water_weak
            self._disc(tgt, wx, wy, max(rr, 0.5))
        mm_all = set()
        # round 15c: mmwater.tsv folded incrementally per src (_tsv_fold); retracted sources left out here
        for src_, (c_all, c_near, c_far) in self._tsv_fold("mmwater.tsv", dict, self._fold_mmwater).items():
            if src_ in retracted:
                continue
            mm_all |= c_all
            mm_near |= c_near
            mm_far |= c_far
        mm_far -= mm_near
        for r in read_tsv(self.path("water_mask.tsv")):
            x, y = ffloat(r.get("x")), ffloat(r.get("y"))
            if x is not None and y is not None:
                water_weak.add(self.cell_of(x, y))
        water_weak = set(c for c in water_weak if c not in vcentre)
        # minimap water: a cell the character's centre crossed with clean flags is never water; on SEED
        # ground close-up water keeps the cell SEED but marks it suspect (walk narrow through it)
        seed_now, _sa = self._seed_layers()
        mm_near_kept = set(c for c in mm_near if c not in vcentre)
        self.seed_suspect = set(c for c in mm_near_kept if c in seed_now)
        water_weak |= set(c for c in mm_near_kept if c not in seed_now)
        self.mm_far = mm_far
        # round 11 (the canal dock, 14:40): every known water, without the exceptions the walking classes make, for
        # the approach corridor test of interact2 (water_src: cell -> what it is)
        wsrc = {}
        for c in self.nogo_cells(shapes, water=True):
            wsrc.setdefault(c, "wcircle/wpoly shape")
        for c in mm_all:
            wsrc.setdefault(c, "minimap water (mmwater.tsv)")
        for r in read_tsv(self.path("water.tsv")):
            x, y, rr = ffloat(r.get("x")), ffloat(r.get("y")), ffloat(r.get("r_yd"), 0.6)
            if x is None or y is None:
                continue
            wx_, wy_ = self.to_yd(x, y)
            tmp_ = set()
            self._disc(tmp_, wx_, wy_, max(rr, 0.5))
            for c in tmp_:
                wsrc.setdefault(c, "water.tsv (%s)" % (r.get("kind") or "?"))
        for r in read_tsv(self.path("water_known.tsv")):
            if (r.get("verdict") or "").strip().upper().startswith("FALSE"):
                continue
            x, y = ffloat(r.get("x")), ffloat(r.get("y"))
            if x is not None and y is not None:
                wsrc.setdefault(self.grid_cell(x, y), "water ahead on known ground (water_known.tsv)")
        self.water_src = wsrc
        info["minimap_water_near"] = len(mm_near)
        info["minimap_water_far_only"] = len(mm_far)
        info["seed_suspect_water"] = len(self.seed_suspect)
        # manual water shapes: a cell holding a real walked sample (seed samples already passed the exact
        # shape test, executor samples were taken without swimming) is not water, so a walkway passing
        # just outside a wcircle stays connected at 1 yd cell resolution
        _seed_tmp = self._seed_layers()
        walked_pts = set(self.seed_sample_cells) | set(vcentre)
        swim_water = set(water_strong)
        shape_wat = set(c for c in self.nogo_cells(shapes, water=True) if c not in walked_pts)
        water_strong |= shape_wat
        water = water_strong | water_weak
        info["water_cells"] = len(water)
        # void (minimap mode "in": pure black outside the current building / block): from inside, everything
        # outdoors is void, which says nothing about the ground. Stored and drawn on request only; no effect
        # on planning (main session 2026-11-14).
        void = set()
        for src_, cells_ in self._tsv_fold("void.tsv", dict, self._fold_void).items():
            if src_ not in retracted:
                void |= cells_      # round 15c: folded incrementally per src
        self.void = void
        info["void_cells"] = len(void)
        blocked = {}
        # stalls
        soft = {}
        stalls = []
        stall_c = []
        known_stalls = []
        ignore = [(ffloat(r.get("x")), ffloat(r.get("y"))) for r in read_tsv(self.path("stall_ignore.tsv"))]
        for r in read_tsv(self.path("stalls.tsv")):
            x, y, h = ffloat(r.get("x")), ffloat(r.get("y")), ffloat(r.get("heading"))
            if x is None or y is None or h is None:
                continue
            wx, wy = self.to_yd(x, y)
            stalls.append((x, y, h))
            note = r.get("note") or ""
            if any(ix is not None and abs(ix - x) < 1e-4 and abs(iy - y) < 1e-4 for (ix, iy) in ignore):
                continue  # kept as history only (stall_ignore.tsv): fails nothing
            if "ground=LEVELS" in note or "ground=COMBAT" in note:
                continue  # round 16: a stall inside a levels zone (one back-off and retry, then a human): no edge
                #           fails, no disc (the only way on is that same recorded line); round 18: a stall in a
                #           fight (combat=1) proves no obstacle
            if "ground=SEED" in note or "ground=VERIFIED" in note:
                # stall while following a walked line: that edge fails (see _build_graph); no disc, no walls
                known_stalls.append((wx, wy, h))
                continue
            cx = wx + STALL_AHEAD * math.cos(math.radians(h))
            cy = wy + STALL_AHEAD * math.sin(math.radians(h))
            st = ffloat(r.get("t"), 0.0)
            self._disc(blocked, cx, cy, STALL_R, st)
            stall_c.append((cx, cy, h))
            for (di, dj, d) in disc_offsets(STALL_SOFT_R):
                c = (int(math.floor(cx)) + di, int(math.floor(cy)) + dj)
                soft[c] = soft.get(c, 0.0) + STALL_SOFT_COST * (1.0 - d / (STALL_SOFT_R + 0.5))
        self._wall_hypotheses(stall_c, soft)
        # a cell walked clean AFTER the stall / void observation is free again
        blocked = set(c for c, t in blocked.items() if not (c in vcentre and vcentre[c] > t))
        seed, seed_approach = self._seed_layers()
        # assemble, precedence HAZARD > WATER > BLOCKED > VERIFIED > SEED
        cls = {}
        for c in seed:
            cls[c] = SEED
        for c in verified:
            cls[c] = VERIFIED
        dropped_seed = 0
        for c in blocked:
            cls[c] = BLOCKED
        for c in water:
            if cls.get(c) == SEED:
                dropped_seed += 1
            cls[c] = WATER
            self.water_src.setdefault(c, "WATER cell")
        for c in hazard:
            if cls.get(c) == SEED:
                dropped_seed += 1
            cls[c] = HAZARD
        info["seed_cells_dropped_water_hazard"] = dropped_seed
        # cells that are WATER / HAZARD only because of a no-go shape: graph nodes and edges there are tested
        # against the exact shape (a walkway can pass a wcircle closer than one cell)
        fall_haz = hazard - shape_haz
        self.exact_cells = (shape_haz | shape_wat) - fall_haz - swim_water - water_weak
        self.cls = cls
        self.soft = soft
        self.seed_approach = seed_approach
        self.stalls = stalls
        self.shapes = shapes
        self.stepdowns = []
        self.stepdown_air = {}
        # round 17: rows proven to be hops on level ground (stepdown_hops.tsv, written by `seed`): like a commanded
        # jump they leave no step-down note, no against-cost and no one-way edge
        hop_keys = set(stepdown_hop_key(r) for r in read_tsv(self.path("stepdown_hops.tsv")))
        self.stepdown_hops = 0
        for r in read_tsv(self.path("stepdown.tsv")):
            v = [ffloat(r.get(k)) for k in ("x0", "y0", "x1", "y1")]
            if None in v:
                continue
            if hop_keys and stepdown_hop_key(r) in hop_keys:
                self.stepdown_hops += 1
                continue
            hd = ffloat(r.get("heading"))
            a, b = self.to_yd(v[0], v[1]), self.to_yd(v[2], v[3])
            if math.hypot(b[0] - a[0], b[1] - a[1]) >= 0.2:
                hd = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 360.0
            kd = (r.get("kind") or "step").strip()
            if kd == "jump":
                continue    # commanded jump airtime: no step-down notes, no one-way edges
            self.stepdowns.append((a, b, hd if hd is not None else 0.0, v, kd))
            self.stepdown_air[tuple(v)] = ffloat(r.get("longest_ms"), ffloat(r.get("ms"), 0.0))
        self.cover = {}
        for r in read_tsv(self.path("mmcover.tsv")):
            x, y = ffloat(r.get("x")), ffloat(r.get("y"))
            if x is not None and y is not None:
                wx, wy = self.to_yd(x, y)
                self.cover.setdefault((int(wx // COVER_YD), int(wy // COVER_YD)), []).append((wx, wy))
        self.contacts = []
        csrc = []
        for r in read_tsv(self.path("contacts.tsv")):
            x, y = ffloat(r.get("x")), ffloat(r.get("y"))
            if x is not None and y is not None:
                self.contacts.append(self.to_yd(x, y))
                csrc.append((r.get("src") or "").strip())
        self._dense_contacts(csrc)
        self._derive()
        self.known_stalls = known_stalls
        self.closed = closed = self._read_closed()
        info["closed_places"] = len(closed)
        jumps = []
        # round 11: a hand retraction (stall_ignore.tsv: x, y, src) also retracts the jump rows the same run wrote
        # within 2 yd of it - a failed jump there would otherwise revive an older stall that the jump had excused
        ign_src = [(ffloat(r.get("x")), ffloat(r.get("y")), (r.get("src") or "").strip())
                   for r in read_tsv(self.path("stall_ignore.tsv"))]
        ign_src = [q for q in ign_src if q[0] is not None and q[1] is not None and q[2]]
        self.jumps_retracted = 0
        for r in read_tsv(self.path("jumps.tsv")):
            x, y, hd = ffloat(r.get("x")), ffloat(r.get("y")), ffloat(r.get("heading"))
            if x is None or y is None or hd is None:
                continue
            src_ = (r.get("src") or "").strip()
            if any(src_ == q[2] and self.yd_dist(x, y, q[0], q[1]) <= 2.0 for q in ign_src):
                self.jumps_retracted += 1
                continue
            wx, wy = self.to_yd(x, y)
            same = [jp for jp in jumps if math.hypot(jp["wx"] - wx, jp["wy"] - wy) <= 0.7]
            if same:
                same[0].update({"state": r.get("state") or "untested", "src": r.get("src", "")})
            else:
                jumps.append({"x": x, "y": y, "wx": wx, "wy": wy, "h": hd, "state": r.get("state") or "untested",
                              "src": r.get("src", "")})
        self.jumps = jumps
        info["jumps"] = dict((st, sum(1 for jp in jumps if jp["state"] == st)) for st in ("ok", "untested", "failed"))
        self._build_graph(info)
        t_ag = time.time()
        self._against_costs(info)
        info["against_ms"] = int((time.time() - t_ag) * 1000)
        self._avoid_index()
        self._build_open(info)
        cnt = {}
        for v in cls.values():
            cnt[CLASS_NAMES[v]] = cnt.get(CLASS_NAMES[v], 0) + 1
        info["classes"] = cnt
        info["build_ms"] = int((time.time() - t0) * 1000)
        self.build_info = info
        self.built = True
        self.built_once = True
        self._force_full = False
        if not quiet:
            print("build: %s" % json.dumps(info, sort_keys=True))
        return info

    def _read_closed(self):
        """closed_places.tsv -> closed places (rows of one place within 1 yd and 60 deg merged, counted in n).
        Round 22: a row whose note starts with 'deadend=1' marks its place deadend; a place within 1 yd and 60 deg of
        an entry of closed_skip (set by the driver for the rest of one command: a dead-end place while the character
        stands in the part it cuts off) is left out."""
        closed = []
        for r in read_tsv(self.path("closed_places.tsv")):
            x, y, hd = ffloat(r.get("x")), ffloat(r.get("y")), ffloat(r.get("heading"))
            if x is None or y is None or hd is None:
                continue
            wx, wy = self.to_yd(x, y)
            de_ = (r.get("note") or "").startswith("deadend=1")
            same = [cp for cp in closed if math.hypot(cp["wx"] - wx, cp["wy"] - wy) <= 1.0 and
                    abs((cp["h"] - hd + 180.0) % 360.0 - 180.0) <= 60.0]
            if same:
                same[0]["n"] += 1
                same[0]["deadend"] = same[0]["deadend"] or de_
                continue
            ux, uy = math.cos(math.radians(hd)), math.sin(math.radians(hd))
            bx, by = wx + 0.3 * ux, wy + 0.3 * uy
            closed.append({"x": x, "y": y, "wx": wx, "wy": wy, "h": hd, "ux": ux, "uy": uy, "n": 1,
                           "b1": (bx - CLOSED_HALF_YD * uy, by + CLOSED_HALF_YD * ux),
                           "b2": (bx + CLOSED_HALF_YD * uy, by - CLOSED_HALF_YD * ux), "deadend": de_})
        skip = getattr(self, "closed_skip", None) or []
        if skip:
            closed = [cp for cp in closed if not any(
                math.hypot(cp["wx"] - s["wx"], cp["wy"] - s["wy"]) <= 1.0 and
                abs((cp["h"] - s["h"] + 180.0) % 360.0 - 180.0) <= 60.0 for s in skip)]
        return closed

    @staticmethod
    def closed_place(x, y, heading, sx, sy):
        """Round 22: the closed-place record _read_closed makes of one row (x, y map percent; sx, sy the map scale)."""
        wx, wy = x * sx, y * sy
        ux, uy = math.cos(math.radians(heading)), math.sin(math.radians(heading))
        bx, by = wx + 0.3 * ux, wy + 0.3 * uy
        return {"x": x, "y": y, "wx": wx, "wy": wy, "h": float(heading), "ux": ux, "uy": uy, "n": 1,
                "b1": (bx - CLOSED_HALF_YD * uy, by + CLOSED_HALF_YD * ux),
                "b2": (bx + CLOSED_HALF_YD * uy, by - CLOSED_HALF_YD * ux), "deadend": False}

    def refresh_late(self, closed=False, graph=False):
        """Round 19: rows written after a build that the cell layers do not depend on, applied to the built map without
        a whole build: E rows of open.tsv (only the OPEN cells change: always redone here), a closed place
        (closed=True: closed_places.tsv read again, then the graph) or a closed graph edge (graph=True). The graph
        stages run as in an incremental build (same result as a build). A map that is not built is left alone: its
        next build reads everything."""
        if not self.built or not getattr(self, "build_cache_enabled", True) or \
                getattr(self, "_sig_cells", None) != self._cell_sig():
            return False
        gc_on = gc.isenabled()
        gc.disable()
        try:
            info = dict(self.build_info)
            if closed:
                self.closed = self._read_closed()
                info["closed_places"] = len(self.closed)
            if closed or graph:
                self._build_graph(info)
                self._against_costs(info)
                self._avoid_index()
            self._build_open(info)
            self.build_info = info
            self.refreshes = getattr(self, "refreshes", 0) + 1
            self._build_gen = getattr(self, "_build_gen", 0) + 1     # the build cache is out of date now
        except BaseException:
            # the kept products may be half patched: the next build starts from scratch
            self.built = False
            self.built_once = False
            raise
        finally:
            gc_after_build()
            if gc_on:
                gc.enable()
        return True

    def _build_open(self, info):
        """m.open = {cell: clear_yd} of OPEN cells: ground (G) seen from within OPEN_SEE_YD in at least
        OPEN_MIN_SRC observations since the last W / V / X / E row of that cell; UNKNOWN cells only (known ground
        stays what it is), never inside a nostep shape. m.open_seen: cells with any G observation."""
        self.nostep_cells = self.nogo_cells(self.shapes, cat="nostep") | self.nogo_cells(self.shapes, cat="levels")
        # round 15c: open.tsv folded incrementally, in file order (_fold_open); obs is read, never changed, here
        obs, _vetoed = self._tsv_fold("open.tsv", lambda: ({}, set()), self._fold_open)
        self.open_seen = set(obs)
        self.open = {}
        for c, (srcs, cl, _sn) in obs.items():
            if len(srcs) < OPEN_MIN_SRC or self.cls.get(c, UNKNOWN) != UNKNOWN or c in self.nostep_cells:
                continue
            self.open[c] = 0.0 if cl is None else cl      # unknown clearance counts as narrow (11.4)
        info["open_cells"] = len(self.open)

    def _tsv_fold(self, name, init, fold, cache=None):
        """Round 15c: state folded over the rows of an append-only log (mmwater.tsv, void.tsv, open.tsv), in file
        order; a later call parses only the complete lines appended since (as _walked_layers does for walked.tsv).
        Parsed from scratch when the file is shorter than before, or its first FOLD_GUARD_BYTES or the
        FOLD_GUARD_BYTES ending where the last parse stopped are not the same bytes as then (rewritten / edited).
        A last line without its newline is left for the next call. The state lives as long as this NavMap. Round 41:
        cache = another dict of such states (the writers' dedup state, _obs_filter), default the build's."""
        path = self.path(name)
        if cache is None:
            cache = self.__dict__.setdefault("_fold_cache", {})
        try:
            size = os.path.getsize(path)
        except OSError:
            cache.pop(name, None)
            return init()
        c = cache.get(name)
        if c is not None:
            if size < c["off"]:
                c = None
            else:
                with open(path, "rb") as f:
                    head = f.read(FOLD_GUARD_BYTES)
                    f.seek(max(0, c["off"] - FOLD_GUARD_BYTES))
                    tail = f.read(c["off"] - max(0, c["off"] - FOLD_GUARD_BYTES))
                if head[:len(c["head"])] != c["head"] or tail != c["tail"]:
                    c = None
        if c is None:
            c = {"off": 0, "hdr": None, "state": init(), "head": b"", "tail": b""}
            cache[name] = c
        if size == c["off"]:
            return c["state"]
        with open(path, "rb") as f:
            f.seek(c["off"])
            data = f.read()
        k = data.rfind(b"\n")
        if k < 0:
            return c["state"]
        hdr, st = c["hdr"], c["state"]
        c["crc"] = zlib.crc32(data[:k + 1], c.get("crc", 0))     # round 19: the build cache checks the folded bytes
        for ln in data[:k + 1].decode("utf-8").split("\n"):
            if not ln.strip() or ln.startswith("#"):
                continue
            p = ln.rstrip("\r").split("\t")
            if hdr is None:
                hdr = p
                continue
            fold(st, dict(zip(hdr, p + [""] * (len(hdr) - len(p)))))
        c["hdr"] = hdr
        c["off"] += k + 1
        with open(path, "rb") as f:
            c["head"] = f.read(min(FOLD_GUARD_BYTES, c["off"]))
            f.seek(max(0, c["off"] - FOLD_GUARD_BYTES))
            c["tail"] = f.read(c["off"] - max(0, c["off"] - FOLD_GUARD_BYTES))
        return st

    def _fold_mmwater(self, st, r):
        """mmwater.tsv row -> per src: [cells, close-up cells (4 around), far-only cells] (build applies retract)."""
        x, y = ffloat(r.get("x")), ffloat(r.get("y"))
        if x is None or y is None:
            return
        v = st.get(r.get("src", ""))
        if v is None:
            v = st[r.get("src", "")] = [set(), set(), set()]
        v[0].add(self.grid_cell(x, y))
        sn = ffloat(r.get("seen_yd"))
        if sn is None or sn <= MM_NEAR_YD:
            v[1].update(self.grid_cells4(x, y))
        else:
            v[2].add(self.grid_cell(x, y))

    def _fold_void(self, st, r):
        x, y = ffloat(r.get("x")), ffloat(r.get("y"))
        if x is None or y is None:
            return
        v = st.get(r.get("src", ""))
        if v is None:
            v = st[r.get("src", "")] = set()
        v.add(self.grid_cell(x, y))

    def _fold_open(self, st, r):
        """open.tsv row, in order (section 11.4 rules, as _build_open read them before round 15c)."""
        obs, vetoed = st
        x, y = ffloat(r.get("x")), ffloat(r.get("y"))
        if x is None or y is None:
            return
        c = self.grid_cell(x, y)
        k = (r.get("cls") or "G").strip()
        if k != "G":
            obs.pop(c, None)
            vetoed.add(c)
            return
        sn = ffloat(r.get("seen_yd"))
        if sn is not None and sn > OPEN_SEE_YD:
            return
        if c in vetoed and sn is not None and sn < OPEN_NEAR_MIN_YD:
            return      # a cell a look saw as not ground is not re-opened from the ring next to the arrow
        o = obs.get(c)
        if o is None:
            o = obs[c] = [set(), None, 1e9]
        o[0].add(r.get("src") or "")
        cl = ffloat(r.get("clear_yd"))
        snv = sn if sn is not None else 0.0
        # section 11.4: the clearance seen from nearest by wins (it resolves a doorway better than a far look);
        # observations from about the same distance (within 1 yd): the smaller clearance
        if cl is not None and (o[1] is None or snv < o[2] - 1.0 or (abs(snv - o[2]) <= 1.0 and cl < o[1])):
            o[1], o[2] = cl, min(snv, o[2])

    # -- round 41: compaction of the observation logs (void.tsv / mmwater.tsv / open.tsv) -----------------------------
    def _fold_stream(self, path, init, fold, rowcb=None):
        """Round 41: the state _tsv_fold folds over a whole log, read line by line (the 1.3 GB logs are not read into
        memory at once): the same parse (blank and '#' lines skipped, the first other line is the header, a last line
        without its newline is left out). rowcb(row dict, raw line) is called for every data row after fold. Returns
        (state, header line text, data rows)."""
        st = init()
        hdr, hdr_txt, n = None, None, 0
        with open(path, "rb") as f:
            for raw in f:
                if not raw.endswith(b"\n"):
                    break
                ln = raw.decode("utf-8")[:-1]
                if not ln.strip() or ln.startswith("#"):
                    continue
                p = ln.rstrip("\r").split("\t")
                if hdr is None:
                    hdr, hdr_txt = p, ln.rstrip("\r")
                    continue
                r = dict(zip(hdr, p + [""] * (len(hdr) - len(p))))
                fold(st, r)
                n += 1
                if rowcb is not None:
                    rowcb(r, ln)
        return st, hdr_txt, n

    def _compact_inputs(self, name, st, retracted, kept):
        """Round 41: what a build (and a later fold on top) reads of a folded log state, in a comparable form.
        void: (union of the non-retracted, non-kept sources, {kept src: cells}); mmwater: (mm_all, mm_near, mm_far
        after `mm_far -= mm_near`, of the non-retracted, non-kept sources, {kept src: [3 sets]}); open: (vetoed,
        {cell: (srcs exact below COMPACT_OPEN_KEEP_SRC else their count capped, clearance, nearest distance)})."""
        if name == "void.tsv":
            u, k = set(), {}
            for s, cells in st.items():
                if s in retracted:
                    continue
                if kept(s):
                    k[s] = cells
                else:
                    u |= cells
            return u, k
        if name == "mmwater.tsv":
            a, b, c, k = set(), set(), set(), {}
            for s, v in st.items():
                if s in retracted:
                    continue
                if kept(s):
                    k[s] = v
                else:
                    a |= v[0]
                    b |= v[1]
                    c |= v[2]
            return a, b, c - b, k
        obs, vetoed = st
        out = {}
        for cell, (srcs, cl, sn) in obs.items():
            out[cell] = (frozenset(srcs) if len(srcs) < COMPACT_OPEN_KEEP_SRC else COMPACT_OPEN_KEEP_SRC, cl, sn)
        return vetoed, out

    def _compact_inputs_equal(self, name, a, b):
        """Round 41: '' when two _compact_inputs are equal, else what differs."""
        msgs = []
        if name == "mmwater.tsv":
            for i, nm_ in enumerate(("mm_all", "mm_near", "mm_far")):
                if a[i] != b[i]:
                    msgs.append("%s: %d cells only in the old log, %d only in the new" % (
                        nm_, len(a[i] - b[i]), len(b[i] - a[i])))
            if a[3] != b[3]:
                msgs.append("kept sources differ (%d / %d)" % (len(a[3]), len(b[3])))
        elif name == "void.tsv":
            if a[0] != b[0]:
                msgs.append("void: %d cells only in the old log, %d only in the new" % (len(a[0] - b[0]),
                                                                                        len(b[0] - a[0])))
            if a[1] != b[1]:
                msgs.append("kept sources differ (%d / %d)" % (len(a[1]), len(b[1])))
        else:
            if a[0] != b[0]:
                msgs.append("vetoed: %d cells only in the old log, %d only in the new" % (len(a[0] - b[0]),
                                                                                         len(b[0] - a[0])))
            if a[1] != b[1]:
                ka, kb = set(a[1]), set(b[1])
                msgs.append("open cells: %d only old, %d only new, %d with other sources / clearance / distance" % (
                    len(ka - kb), len(kb - ka), sum(1 for c in ka & kb if a[1][c] != b[1][c])))
        return "; ".join(msgs)

    def _compact_one(self, name, retracted, kept, tag):
        """Round 41: writes <name>.tmp, the smallest log that folds to the same build inputs as <name> (see
        compact_logs). Returns (old fold state, data rows old, data rows new)."""
        path = self.path(name)
        agg = {}            # void / mmwater: key -> [t, t text, x text, y text, 4th column text (, close-up)]
        verb = []           # raw lines of the sources kept separate, in file order
        rep = {}            # open: cell -> (t, x, y) texts of its last row
        vcls = {}           # open: cell -> cls of its last non-G row

        def tf(r):
            v = ffloat(r.get("t"))
            return 1e18 if v is None else v

        def cb_cells(r, ln):
            s = r.get("src", "")
            x, y = ffloat(r.get("x")), ffloat(r.get("y"))
            if x is None or y is None or s in retracted:
                return
            if kept(s):
                verb.append(ln)
                return
            t = tf(r)
            if name == "void.tsv":
                k, col, near = self.grid_cell(x, y), r.get("r_yd", ""), True
            else:
                sn = ffloat(r.get("seen_yd"))
                k, col, near = (self.grid_cell(x, y), self.grid_cells4(x, y)), r.get("seen_yd", ""), \
                    sn is None or sn <= MM_NEAR_YD
            a = agg.get(k)
            if a is None:
                agg[k] = [t, r.get("t", ""), r.get("x", ""), r.get("y", ""), col, near]
                return
            if t < a[0]:
                a[0], a[1] = t, r.get("t", "")
            if near and not a[5]:
                a[4], a[5] = col, True      # a close-up row wins: its 4 cells hold the cell of every far row
        if name == "open.tsv":
            def cb(r, ln):
                x, y = ffloat(r.get("x")), ffloat(r.get("y"))
                if x is None or y is None:
                    return
                c = self.grid_cell(x, y)
                rep[c] = (r.get("t", ""), r.get("x", ""), r.get("y", ""))
                if (r.get("cls") or "G").strip() != "G":
                    vcls[c] = r.get("cls", "")
            st, hdr_txt, n_old = self._fold_stream(path, lambda: ({}, set()), self._fold_open, cb)
        else:
            st, hdr_txt, n_old = self._fold_stream(path, dict, self._fold_void if name == "void.tsv" else
                                                   self._fold_mmwater, cb_cells)
        hdr = hdr_txt.split("\t") if hdr_txt else []
        lines = []

        def row(d):
            return "\t".join(d.get(h, "") for h in hdr)
        if name != "open.tsv":
            col = "r_yd" if name == "void.tsv" else "seen_yd"
            for _k, a in sorted(agg.items(), key=lambda kv: (kv[1][0], kv[0])):
                lines.append(row({"t": a[1], "x": a[2], "y": a[3], col: a[4], "src": tag}))
        else:
            obs, vetoed = st
            # every veto first (a veto drops what was seen of the cell before it), then the ground rows of the cells
            for c in sorted(vetoed):
                t_, x_, y_ = rep[c]
                lines.append(row({"t": t_, "x": x_, "y": y_, "cls": vcls.get(c) or "X", "src": tag}))
            for c in sorted(obs):
                srcs, cl, sn = obs[c]
                t_, x_, y_ = rep[c]
                for i, s in enumerate(sorted(srcs)[:COMPACT_OPEN_KEEP_SRC]):
                    # the first row carries the clearance and the distance it counts from (no distance = 0.0, what
                    # the fold makes of a row without one); the others only add their source
                    d = {"t": t_, "x": x_, "y": y_, "cls": "G", "src": s}
                    if i == 0 and cl is not None:
                        d["clear_yd"] = repr(cl)
                        d["seen_yd"] = "" if sn == 0.0 else repr(sn)
                    lines.append(row(d))
        lines.extend(verb)
        with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
            f.write((hdr_txt or "") + "\n")
            for ln in lines:
                f.write(ln + "\n")
        return st, n_old, len(lines)

    def compact_logs(self, dry_run=False, keep_since=None, quiet_s=None, out=print):
        """Round 41: rewrites void.tsv, mmwater.tsv and open.tsv of this map folder into the smallest logs that fold
        to the same build inputs (_compact_inputs), also for any rows appended later and any source retracted later
        that is newer than the compaction. void / mmwater: one row per cell (mmwater: per cell and 4-cell square, a
        close-up row if there is one) of the sources not in retract.tsv, src compact:<stamp>; rows of retracted
        sources are dropped; the sources of sessions from keep_since (yyyymmddHHMMSS) on are kept as they are (a
        later hand retraction of them still works). open: the fold replayed, then the vetoes and, per seen cell, at
        most COMPACT_OPEN_KEEP_SRC rows with original sources (the clearance and its distance on the first).
        Refuses while the executor's driver mutex exists, when a log was written within quiet_s seconds or changes
        size during COMPACT_STABLE_S seconds. Each new file is folded with the real fold functions and compared with
        the old one; only when all three are equal are the old files moved to compact_backup_<stamp> and the new ones
        put in place, then the map is built once and the build cache written. Returns the exit code (0 done, dry run
        or nothing to do; 1 mismatch or refused)."""
        names = ("void.tsv", "mmwater.tsv", "open.tsv")
        t0 = time.time()
        why = compact_busy(self, COMPACT_QUIET_S if quiet_s is None else quiet_s)
        if why:
            out("compact: refused: %s" % why)
            return 1
        tag = "compact:%s" % time.strftime("%Y%m%d%H%M%S", time.localtime(now_s()))
        retracted = set(r.get("src", "") for r in read_tsv(self.path("retract.tsv")))

        def kept(s):
            if not keep_since or not s.startswith("exec:"):
                return False
            p = s.split(":")
            return len(p) > 1 and len(p[1]) == len(keep_since) and p[1] >= keep_since

        def size(n_):
            return os.path.getsize(self.path(n_)) if os.path.exists(self.path(n_)) else None

        def drop_tmp():
            for n_ in names:
                if os.path.exists(self.path(n_) + ".tmp"):
                    os.remove(self.path(n_) + ".tmp")
        sizes0 = dict((n_, size(n_)) for n_ in names)
        res, bad = {}, []
        for n_ in names:
            if sizes0[n_] is None:
                out("compact: %s: no file" % n_)
                continue
            fold = {"void.tsv": self._fold_void, "mmwater.tsv": self._fold_mmwater, "open.tsv": self._fold_open}[n_]
            init = (lambda: ({}, set())) if n_ == "open.tsv" else dict
            st_old, n_old, n_new = self._compact_one(n_, retracted, kept, tag)
            a = self._compact_inputs(n_, st_old, retracted, kept)
            del st_old
            st_new = self._fold_stream(self.path(n_) + ".tmp", init, fold)[0]
            b = self._compact_inputs(n_, st_new, retracted, kept)
            del st_new
            diff = self._compact_inputs_equal(n_, a, b)
            del a, b
            res[n_] = (n_old, n_new, sizes0[n_], os.path.getsize(self.path(n_) + ".tmp"))
            out("compact: %-12s rows %d -> %d, bytes %d -> %d%s" % ((n_,) + res[n_] + (
                "" if not diff else "; MISMATCH: " + diff,)))
            if diff:
                bad.append(n_)
            gc.collect()
        todo = [n_ for n_ in res if res[n_][1] < res[n_][0]]
        if bad or dry_run or not todo:
            drop_tmp()
            if bad:
                out("compact: the new logs do not fold to the same state (%s): nothing replaced" % ", ".join(bad))
                return 1
            out("compact: %s (%.0f s)" % ("dry run: nothing replaced" if dry_run else
                                          "nothing to do: no row of these logs can be dropped", time.time() - t0))
            return 0
        if any(size(n_) != sizes0[n_] for n_ in names):
            drop_tmp()
            out("compact: refused: a log changed size while it was compacted: nothing replaced")
            return 1
        bdir = self.path("compact_backup_%s" % tag.split(":", 1)[1])
        os.makedirs(bdir, exist_ok=True)
        for n_ in names:
            if n_ in todo:
                os.replace(self.path(n_), os.path.join(bdir, n_))
                os.replace(self.path(n_) + ".tmp", self.path(n_))
        drop_tmp()
        out("compact: replaced %s; the old files are in %s (%.0f s)" % (", ".join(todo), bdir, time.time() - t0))
        # the build cache holds the fold states of the old logs (load_build_cache drops them by their crc guard): one
        # build, and the cache written again
        t1 = time.time()
        self.built = False
        self.ensure()
        cp = self.save_build_cache()
        out("compact: map built in %.1f s, build cache %s; %s; %.0f s in all" % (
            time.time() - t1, cp or "not written", working_set_text(), time.time() - t0))
        return 0

    def _walked_layers(self):
        """Executor ground from walked.tsv, rasterized incrementally: walked.tsv is append-only, so only the
        bytes added since the last build are read (the cache lives as long as this NavMap object)."""
        path = self.path("walked.tsv")
        c = getattr(self, "_wcache", None)
        try:
            size = os.path.getsize(path)
        except OSError:
            self._wcache = None
            self.vmean = {}
            self.exec_polys = []
            return {}, {}
        if c is None or size < c["offset"]:
            c = {"offset": 0, "hdr": None, "verified": {}, "vcentre": {}, "vmean": {}, "last": None,
                 "polys": [], "crc": 0}
            self._wcache = c
        self.vmean = c["vmean"]
        self.exec_polys = c["polys"]
        if size == c["offset"]:
            return c["verified"], c["vcentre"]
        with open(path, "rb") as f:
            f.seek(c["offset"])
            data = f.read()
        k = data.rfind(b"\n")
        if k < 0:
            return c["verified"], c["vcentre"]
        c["offset"] += k + 1
        c["crc"] = zlib.crc32(data[:k + 1], c.get("crc", 0))     # round 19: the build cache checks the parsed bytes
        lines = data[:k + 1].decode("utf-8", "replace").split("\n")
        verified, vcentre = c["verified"], c["vcentre"]
        for ln in lines:
            ln = ln.rstrip("\r")
            if not ln or ln.startswith("#"):
                continue
            p = ln.split("\t")
            if c["hdr"] is None:
                c["hdr"] = dict((h, i) for i, h in enumerate(p))
                continue
            hd = c["hdr"]
            try:
                seg = p[hd["seg"]]
                wx, wy = float(p[hd["x"]]) * self.sx, float(p[hd["y"]]) * self.sy
                t = float(p[hd["t"]]) if p[hd["t"]] else 0.0
            except (KeyError, IndexError, ValueError):
                continue
            # round 16: INDOORS bit of the executor's flags (levels zones: start choice by indoors state)
            fi_ = parse_int_flags(p[hd["flags"]]) if "flags" in hd and len(p) > hd["flags"] else None
            ind_ = None if fi_ is None else bool(fi_ & (1 << F1_INDOORS))
            last = c["last"]
            if last is not None and last[0] == seg and math.hypot(wx - last[1], wy - last[2]) <= JOIN_STEP_YD and \
                    (len(last) < 4 or t - last[3] <= EXEC_JOIN_S):
                c["polys"][-1].append((wx, wy, False, t, ind_))
            else:
                c["polys"].append([(wx, wy, False, t, ind_)])
            if last is not None and last[0] == seg and math.hypot(wx - last[1], wy - last[2]) <= 4.0:
                self._capsule(verified, last[1], last[2], wx, wy, BRUSH_EXEC, t)
                # cells the character's centre went through (used to clear BLOCKED / mask water)
                self._capsule(vcentre, last[1], last[2], wx, wy, 0.25, t)
                add_means(c["vmean"], last[1], last[2], wx, wy)
            else:
                self._disc(verified, wx, wy, BRUSH_EXEC, t)
                self._disc(vcentre, wx, wy, 0.25, t)
                add_means(c["vmean"], wx, wy, wx, wy)
            c["last"] = (seg, wx, wy, t)
        return verified, vcentre

    def _seed_layers(self):
        """Seed ground from seed.tsv (rewritten by `seed`, cached by size and mtime)."""
        path = self.path("seed.tsv")
        try:
            st = os.stat(path)
            key = (st.st_size, st.st_mtime)
        except OSError:
            self.smean = {}
            self.seed_sample_cells = set()
            self.seed_polys = []
            self.seed_poly_src = []
            return set(), set()
        c = getattr(self, "_scache", None)
        if c is not None and c[0] == key:
            self.smean = c[3]
            self.seed_sample_cells = c[4]
            self.seed_polys = c[5]
            self.seed_poly_src = c[6] if len(c) > 6 else []
            return c[1], c[2]
        seed = set()
        seed_approach = set()
        smean = {}
        sample_cells = set()
        rows = read_tsv(path)
        polys = []
        psrc = []           # round 20: the seed segment name (without ':a') of every polyline
        cur_base = None
        raw = []
        for r in rows:
            sid = r.get("seg") or ""
            x, y = ffloat(r.get("x")), ffloat(r.get("y"))
            if x is None or y is None:
                continue
            raw.append((sid[:-2] if sid.endswith(":a") else sid, x * self.sx, y * self.sy, ffloat(r.get("t"), 0.0)))

        def gap_ok(k):
            """raw[k-1] -> raw[k] is a short gap on a straight run (a missed sample): both extrapolations fit."""
            if k < 2 or k + 1 >= len(raw):
                return False
            p1, p2, n1, n2 = raw[k - 2], raw[k - 1], raw[k], raw[k + 1]
            if not (p1[0] == p2[0] == n1[0] == n2[0]):
                return False
            dt = n1[3] - p2[3]
            if dt <= 0 or dt > GAP_JOIN_S or p2[3] - p1[3] <= 0 or n2[3] - n1[3] <= 0:
                return False
            vx, vy = (p2[1] - p1[1]) / (p2[3] - p1[3]), (p2[2] - p1[2]) / (p2[3] - p1[3])
            fx, fy = p2[1] + vx * dt, p2[2] + vy * dt
            wx_, wy_ = (n2[1] - n1[1]) / (n2[3] - n1[3]), (n2[2] - n1[2]) / (n2[3] - n1[3])
            bx, by = n1[1] - wx_ * dt, n1[2] - wy_ * dt
            return math.hypot(fx - n1[1], fy - n1[2]) <= GAP_FIT_YD and math.hypot(bx - p2[1], by - p2[2]) <= GAP_FIT_YD
        self.seed_gap_joins = 0
        ri = 0
        for r in rows:
            sid = r.get("seg") or ""
            x, y = ffloat(r.get("x")), ffloat(r.get("y"))
            if x is None or y is None:
                continue
            appr = sid.endswith(":a")
            base = sid[:-2] if appr else sid
            t = ffloat(r.get("t"), 0.0)
            wx, wy = x * self.sx, y * self.sy
            iv_ = (r.get("in") or "").strip()     # round 16: INDOORS bit from trails with flags, else unknown
            ind_ = True if iv_ == "1" else (False if iv_ == "0" else None)
            if base != cur_base or not polys or not polys[-1]:
                polys.append([])
                psrc.append(base)
                cur_base = base
            else:
                lx, ly, _la, lt = polys[-1][-1][:4]
                dd_ = math.hypot(wx - lx, wy - ly)
                # joined: a normal step (<= 0.3 s, <= 3.2 yd), or a short move after standing still (the stream
                # records nothing while the character stands: a long dt with one ordinary step is no gap)
                if not (dd_ <= PAUSE_STEP_YD or (t - lt <= SEED_JOIN_S and dd_ <= JOIN_STEP_YD)):
                    if gap_ok(ri):
                        self.seed_gap_joins += 1
                    else:
                        polys.append([])   # gap in the trace: never draw a chord across it
                        psrc.append(base)
            polys[-1].append((wx, wy, appr, t, ind_))
            ri += 1
        for sid, pl in self._segments_from_rows(rows):
            for q in pl:
                sample_cells.add((int(math.floor(q[0])), int(math.floor(q[1]))))
            appr = sid is not None and sid.endswith(":a")
            tgt = seed_approach if appr else seed
            if len(pl) == 1:
                self._disc(tgt, pl[0][0], pl[0][1], BRUSH_SEED)
                add_means(smean, pl[0][0], pl[0][1], pl[0][0], pl[0][1])
            for k in range(1, len(pl)):
                a, b = pl[k - 1], pl[k]
                dd_ = math.hypot(b[0] - a[0], b[1] - a[1])
                if not (dd_ <= PAUSE_STEP_YD or (b[2] - a[2] <= SEED_JOIN_S and dd_ <= JOIN_STEP_YD)):
                    continue
                self._capsule(tgt, a[0], a[1], b[0], b[1], BRUSH_SEED)
                add_means(smean, a[0], a[1], b[0], b[1])
        seed |= seed_approach
        self.smean = smean
        self.seed_sample_cells = sample_cells
        self.seed_polys = polys
        self.seed_poly_src = psrc
        self._scache = (key, seed, seed_approach, smean, sample_cells, polys, psrc)
        return seed, seed_approach

    def _wall_hypotheses(self, stall_c, soft):
        """A stall usually means a wall across the heading. Unknown cells on a short line across the
        heading through the BLOCKED disc get an extra cost that falls off with the distance from the stall,
        and the line joining two nearby stalls with similar headings gets WALL_JOIN_COST (explore only;
        never BLOCKED: the spec keeps BLOCKED to the disc, and a door may lie between two stalls)."""
        def put(c, v):
            if soft.get(c, 0.0) < v:
                soft[c] = v
        for (cx, cy, h) in stall_c:
            tx, ty = -math.sin(math.radians(h)), math.cos(math.radians(h))
            cells = {}
            self._capsule(cells, cx - WALL_HALF * tx, cy - WALL_HALF * ty, cx + WALL_HALF * tx,
                          cy + WALL_HALF * ty, 0.8, 1)
            for c in cells:
                d = math.hypot(c[0] + 0.5 - cx, c[1] + 0.5 - cy)
                put(c, WALL_SOFT * max(0.1, 1.0 - d / (WALL_HALF + 1.0)))
        for a in range(len(stall_c)):
            for b in range(a + 1, len(stall_c)):
                ax, ay, ha = stall_c[a]
                bx, by, hb = stall_c[b]
                d = math.hypot(bx - ax, by - ay)
                dh = abs((ha - hb + 180.0) % 360.0 - 180.0)
                if 0.5 < d <= WALL_JOIN and dh <= 45.0:
                    cells = {}
                    self._capsule(cells, ax, ay, bx, by, 0.8, 1)
                    for c in cells:
                        put(c, WALL_JOIN_COST)

    def _derive(self):
        cls = self.cls
        # distance to water (cells within WATER_BUF)
        wdist = {}
        offs = disc_offsets(WATER_BUF)
        for c, v in cls.items():
            if v != WATER:
                continue
            wdist[c] = 0.0
            i, j = c
            if all(cls.get(n) == WATER for n in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1))):
                continue
            for di, dj, d in offs:
                n = (i + di, j + dj)
                if wdist.get(n, 99.0) > d:
                    wdist[n] = d
        self.wdist = wdist
        # distance to obstacles (BLOCKED / WATER / HAZARD) within OBST_RANGE
        odist = {}
        offs = disc_offsets(OBST_RANGE)
        for c, v in cls.items():
            if v < BLOCKED:
                continue
            i, j = c
            for di, dj, d in offs:
                n = (i + di, j + dj)
                if odist.get(n, 99.0) > d:
                    odist[n] = d
        # wall contacts seen while sliding (exact points, not cells)
        cidx = {}
        for (px, py) in self.contacts:
            ci, cj = int(math.floor(px)), int(math.floor(py))
            cidx.setdefault((ci, cj), []).append((px, py))
            for di, dj, _ in offs:
                n = (ci + di, cj + dj)
                d = math.hypot(n[0] + 0.5 - px, n[1] + 0.5 - py)
                if d <= OBST_RANGE and odist.get(n, 99.0) > d:
                    odist[n] = d
        self.contact_idx = cidx
        self.odist = odist
        # clearance of known cells to the edge of known ground (chamfer distance, capped)
        known = set(c for c, v in cls.items() if v in (SEED, VERIFIED))
        self.known = known
        kclear = {}
        heap = []
        nb8 = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
               (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (-1, -1, 1.414)]
        for c in known:
            i, j = c
            for di, dj, _ in nb8:
                if (i + di, j + dj) not in known:
                    kclear[c] = 0.5
                    heap.append((0.5, c))
                    break
        heapq.heapify(heap)
        while heap:
            d, c = heapq.heappop(heap)
            if d > kclear.get(c, 99.0) or d >= KCLEAR_CAP:
                continue
            i, j = c
            for di, dj, w in nb8:
                n = (i + di, j + dj)
                if n in known:
                    nd = d + w
                    if nd < kclear.get(n, 99.0):
                        kclear[n] = nd
                        heapq.heappush(heap, (nd, n))
        for c in known:
            if c not in kclear:
                kclear[c] = KCLEAR_CAP
        self.kclear = kclear
        # unknown cells right beside known ground: a walked corridor through a door has its walls there
        edge = set()
        for c, d in kclear.items():
            if d > 0.6:
                continue
            i, j = c
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    n = (i + di, j + dj)
                    if n not in cls:
                        edge.add(n)
        self.unknown_edge = edge

    def ensure(self):
        if not self.built and not self.__dict__.get("_held", False) and not self.build_postponed():
            self.build()

    def postpone_build(self, on=True):
        """Round 42 (B1, report first): while postponed, ensure() does not build (explicit build() calls still do).
        The driver sets it only after the clean arrived last leg of a `go`, between the walk and the result line, when
        no walking decision follows; it clears it before anything else is decided and builds after the result line.
        Set only when the products are those of a build of this process (as hold_build). Returns the state set."""
        if on and (not self.__dict__.get("_built_here", False) or not getattr(self, "built_once", False)):
            on = False
        self.__dict__["_postponed"] = bool(on)
        return bool(on)

    def build_postponed(self):
        """Round 42 (B1): True while postpone_build is on."""
        return bool(self.__dict__.get("_postponed", False))

    # -- round 19: build cache on disk ------------------------------------------------------------------------------
    # what a build leaves behind and the next build starts from (the products of build() and _build_graph(), the
    # folded logs, the parsed walked / seed tracks); everything else a build reads again from the files
    CACHE_ATTRS = ("_fold_cache", "_scache", "_wcache", "_node_cache", "_gr", "against_unproven_edges",
                   "avoid_cells", "avoid_near", "avoid_nodes", "closed", "cls", "contact_idx", "contacts", "cover",
                   "exact_cells", "exec_polys", "field_cells", "field_touched_polys", "gadj", "gadj_all", "galive",
                   "gappr", "garc", "gbridge", "gclr", "gcov", "gekind", "gfail_cause", "gfailed", "ghash", "gind",
                   "gjoins", "gkind", "gpoly", "gportal_edge", "gportal_unmatched", "gportals", "gspd", "gstep",
                   "gwside", "gx", "gy", "gzone", "jumps", "jumps_retracted", "kclear", "known", "known_stalls",
                   "mm_far", "noexplore", "nostep_cells", "odist", "open", "open_seen", "seed_approach",
                   "seed_gap_joins", "seed_polys", "seed_sample_cells", "seed_suspect", "shapes", "smean", "soft",
                   "stalls", "stepdown_air", "stepdown_hops", "stepdowns", "unknown_edge", "vmean", "void",
                   "water_src", "wdist", "build_info")

    def cache_path(self):
        return os.path.join(self.dir, "cache", "build_v%d.pkl" % BUILD_CACHE_VERSION)

    # round 42 (B4): files of the map folder that no build reads (logs of the driver's own bookkeeping); every other
    # .tsv / .json there counts as a build input (one counted too many only means a cache write as before). Round 42
    # (review): also the driver's target and stand bookkeeping (targets.tsv is rewritten at the start of every visit /
    # campaign); none of them is read by _build or by anything it calls (listed_positions, load_spots and
    # load_demo_stands are read by the driver's commands only)
    CACHE_SIG_SKIP = ("legs.tsv", "visits.tsv", "visit_times.tsv", "sightings.tsv", "combat.tsv", "mmscale_log.tsv",
                      "last_track.json", "last_death.json", "targets.tsv", "spots.tsv", "learned_spots.tsv",
                      "seed_spots.tsv", "demo_stands.tsv", "patrols.tsv", "surveyed.tsv", "detours.tsv",
                      "water_passes.tsv", "slow_jump_off.tsv")

    def _input_sig(self):
        """Round 42 (B4): (name, size, mtime_ns) of every .tsv / .json file of the map folder except CACHE_SIG_SKIP,
        and of data/nav/config.json and scales.tsv; None when the folder cannot be listed."""
        out = []
        try:
            names = sorted(os.listdir(self.dir))
        except OSError:
            return None
        for fn in names:
            if not (fn.endswith(".tsv") or fn.endswith(".json")) or fn in self.CACHE_SIG_SKIP:
                continue
            try:
                st = os.stat(os.path.join(self.dir, fn))
            except OSError:
                continue
            if os.path.isdir(os.path.join(self.dir, fn)):
                continue
            out.append((fn, st.st_size, st.st_mtime_ns))
        for tag in ("config.json", "scales.tsv"):
            try:
                st = os.stat(os.path.join(NAVROOT, tag))
                out.append(("navroot:" + tag, st.st_size, st.st_mtime_ns))
            except OSError:
                out.append(("navroot:" + tag, None, None))
        return tuple(out)

    @staticmethod
    def _code_hash():
        """md5 of this source file as it was when the module was imported (the code that is running, even when the
        file is edited while a process runs)."""
        return _SOURCE_MD5

    def _cache_key(self):
        return {"version": BUILD_CACHE_VERSION, "code": self._code_hash(), "map": self.mapid,
                "scale": (self.sx, self.sy), "dir": os.path.normcase(os.path.abspath(self.dir))}

    @staticmethod
    def _prefix_crc(path, off):
        """crc32 of the first off bytes of a file, or None when the file is shorter."""
        import zlib
        try:
            if os.path.getsize(path) < off:
                return None
            crc = 0
            left = off
            with open(path, "rb") as f:
                while left > 0:
                    b = f.read(min(left, 1 << 22))
                    if not b:
                        return None
                    crc = zlib.crc32(b, crc)
                    left -= len(b)
            return crc
        except OSError:
            return None

    def save_build_cache(self):
        """Writes what the last build left behind to cache_path() (atomically). Returns the path or None (nothing
        built, or the cache switched off)."""
        import pickle
        if not getattr(self, "built_once", False) or not getattr(self, "build_cache_enabled", True):
            return None
        if self.__dict__.get("_build_incomplete", False):
            return None     # round 42: the last build did not finish (exception, interrupt): the products are not whole
        gen = getattr(self, "_build_gen", 0)
        if getattr(self, "_cache_saved_gen", None) == gen:
            return self.cache_path()
        st = dict((k, self.__dict__[k]) for k in self.CACHE_ATTRS if k in self.__dict__)
        st["built_once"] = True
        guards = {}
        for name, c in (self.__dict__.get("_fold_cache") or {}).items():
            guards[name] = (c["off"], c.get("crc"))
        wc = self.__dict__.get("_wcache")
        if wc is not None:
            guards["walked.tsv"] = (wc["offset"], wc.get("crc"))
        path = self.cache_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp%d" % os.getpid()
        gc_on = gc.isenabled()
        gc.disable()
        try:
            with open(tmp, "wb") as f:
                # round 42 (B4): the input signature of the build that made these products (None: never skipped)
                pickle.dump({"key": self._cache_key(), "guards": guards,
                             "inputs": self.__dict__.get("_inputs_sig_built")
                             if getattr(self, "build_cache_skip_unchanged", True) else None},
                            f, protocol=pickle.HIGHEST_PROTOCOL)
                pickle.dump(st, f, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(tmp, path)
        finally:
            if gc_on:
                gc.enable()
            if os.path.exists(tmp):
                os.remove(tmp)
        self._cache_saved_gen = gen
        return path

    def load_build_cache(self, sig=None):
        """Takes over what the build of an earlier process left behind (save_build_cache), when it was written by this
        code for this map folder and scale. The folded logs whose first bytes are no longer the bytes they were folded
        from (crc32) are dropped (parsed again from the start). The build that follows is an ordinary incremental
        build: it re-reads every input and computes again what changed, so a cache never stands for the files.
        Round 42 (B4): sig = the input signature taken before this build (_input_sig); when the cache was saved from a
        build of exactly these inputs, the build that follows is marked as already saved (_cache_saved_gen), so a run
        that changes nothing does not write the cache again (any later build or refresh does). A wrong "unchanged" only
        means a slower next start: the next process still builds incrementally from the files.
        Returns True when taken over."""
        import pickle
        path = self.cache_path()
        if not os.path.isfile(path):
            return False
        gc_on = gc.isenabled()
        gc.disable()
        try:
            with open(path, "rb") as f:
                head = pickle.load(f)
                if head.get("key") != self._cache_key():
                    return False
                st = pickle.load(f)
        except Exception:       # a damaged / foreign file: a full build
            return False
        finally:
            if gc_on:
                gc.enable()
        guards = head.get("guards") or {}
        for name, (off, crc) in guards.items():
            ok = crc is not None and self._prefix_crc(self.path(name), off) == crc
            if ok:
                continue
            if name == "walked.tsv":
                st.pop("_wcache", None)
            else:
                (st.get("_fold_cache") or {}).pop(name, None)
        self.__dict__.update(st)
        self.built = False
        self.build_info = dict(self.build_info or {})
        self.build_info["cache_loaded"] = True
        if sig is not None and getattr(self, "build_cache_skip_unchanged", True) and head.get("inputs") == sig and \
                all(name in (st.get("_fold_cache") or {}) or name == "walked.tsv" for name in guards) and \
                ("walked.tsv" not in guards or "_wcache" in st):
            # round 42 (B4): every guard held and the inputs are those of the saved build: the first build of this
            # process (the next generation) leaves the products the file already holds
            self._cache_saved_gen = getattr(self, "_build_gen", 0) + 1
        return True

    # -- queries -------------------------------------------------------------
    def cls_at(self, x, y):
        self.ensure()
        return self.cls.get(self.cell_of(x, y), UNKNOWN)

    def nearest_known(self, x, y, rmax=25.0, classes=(SEED, VERIFIED)):
        """Distance (yd) and cell of the nearest known cell, or (None, None)."""
        self.ensure()
        c0 = self.cell_of(x, y)
        wx, wy = self.to_yd(x, y)
        best = (None, None)
        r = int(math.ceil(rmax))
        for d in range(0, r + 1):
            # scan the ring at Chebyshev distance d
            found = None
            for i in range(c0[0] - d, c0[0] + d + 1):
                for j in (c0[1] - d, c0[1] + d) if d > 0 else (c0[1],):
                    found = self._nk_test(i, j, wx, wy, classes, found)
            for j in range(c0[1] - d + 1, c0[1] + d):
                for i in (c0[0] - d, c0[0] + d):
                    found = self._nk_test(i, j, wx, wy, classes, found)
            if found is not None and (best[0] is None or found[0] < best[0]):
                best = found
            if best[0] is not None and best[0] <= d - 0.5:
                break
        if best[0] is not None and best[0] > rmax:
            return (None, None)
        return best

    def _nk_test(self, i, j, wx, wy, classes, found):
        if self.cls.get((i, j)) in classes:
            d = math.hypot(i + 0.5 - wx, j + 0.5 - wy)
            if found is None or d < found[0]:
                return (d, (i, j))
        return found

    def cell_center_pct(self, c):
        return self.to_pct(c[0] + 0.5, c[1] + 0.5)

    # -- trajectory graph (known ground) ----------------------------------------
    def _poly_chunks(self, pts):
        """Round 19 (split out of _build_graph): the nodes along one polyline of joined samples, as one list of node
        tuples (x, y, approach, step, speed, indoors, arc) per line id (the polyline is split at gaps longer than
        JOIN_STEP_YD x 2.5). Same nodes as before round 19."""
        def ind_of(p_):
            return p_[4] if len(p_) > 4 else None

        chunks = []

        def flush(out):
            arc = 0.0
            prev = None
            ch = []
            for q in out:
                if prev is not None:
                    arc += math.hypot(q[0] - prev[0], q[1] - prev[1])
                ch.append((q[0], q[1], bool(q[2]), q[3] if len(q) > 3 else 0.0, q[4] if len(q) > 4 else -1.0,
                           q[5] if len(q) > 5 else None, arc))
                prev = q
            chunks.append(ch)
        if not pts:
            return chunks
        # nodes along a line of joined samples (the polylines are already split at gaps); a joined step longer than
        # NODE_STEP gets interpolated nodes; every node keeps the raw step it lies on
        out = [(pts[0][0], pts[0][1], pts[0][2], 0.0, -1.0, ind_of(pts[0]))]
        acc = 0.0
        maxstep = 0.0
        acc_d = acc_t = 0.0
        for k in range(1, len(pts)):
            a, b = pts[k - 1], pts[k]
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L > JOIN_STEP_YD * 2.5:
                flush(out)
                out = [(b[0], b[1], b[2], 0.0, -1.0, ind_of(b))]
                acc = acc_d = acc_t = 0.0
                continue
            dt = (b[3] - a[3]) if len(a) > 3 and len(b) > 3 else 0.0
            acc_d += L
            acc_t += max(0.0, dt)
            maxstep = max(maxstep, L)
            if L > NODE_STEP:
                spd = L / dt if dt > 0 else -1.0
                m_ = int(math.ceil(L / NODE_STEP))
                for q in range(1, m_):
                    t_ = q / float(m_)
                    out.append((a[0] + (b[0] - a[0]) * t_, a[1] + (b[1] - a[1]) * t_, a[2] and b[2], L, spd,
                                ind_of(a) if t_ < 0.5 else ind_of(b)))
                out.append((b[0], b[1], b[2], max(L, maxstep), spd, ind_of(b)))
                maxstep = 0.0
                acc = acc_d = acc_t = 0.0
                continue
            acc += L
            if acc >= NODE_STEP:
                out.append((b[0], b[1], b[2], maxstep, acc_d / acc_t if acc_t > 0 else -1.0, ind_of(b)))
                maxstep = 0.0
                acc = acc_d = acc_t = 0.0
        if math.hypot(pts[-1][0] - out[-1][0], pts[-1][1] - out[-1][1]) > 0.3:
            out.append((pts[-1][0], pts[-1][1], pts[-1][2], maxstep, acc_d / acc_t if acc_t > 0 else -1.0,
                        ind_of(pts[-1])))
        flush(out)
        return chunks

    def _graph_nodes(self):
        """Round 19: the node arrays of the graph: the seed polylines first (kind SEED), then the executor's
        polylines (VERIFIED), consecutive line ids. The nodes of a polyline are kept with it between builds: the seed
        polylines while seed.tsv is unchanged (the same list object, _seed_layers), an executor polyline while it has
        the same length (walked.tsv is append-only; only the last polyline can grow; a re-read starts a new list)."""
        nc = self.__dict__.get("_node_cache")
        sp = getattr(self, "seed_polys", [])
        ep = getattr(self, "exec_polys", [])
        if nc is None or nc["seed_obj"] is not sp:
            nc = {"seed_obj": sp, "seed": [self._poly_chunks(pl) for pl in sp], "exec_obj": None, "exec": []}
            self._node_cache = nc
        if nc["exec_obj"] is not ep:
            nc["exec_obj"] = ep
            nc["exec"] = []
        ex = nc["exec"]
        del ex[len(ep):]
        for k, pl in enumerate(ep):
            if k < len(ex) and ex[k][0] == len(pl):
                continue
            ch = (len(pl), self._poly_chunks(pl))
            if k < len(ex):
                ex[k] = ch
            else:
                ex.append(ch)
        gx, gy, gkind, gappr, gpoly, garc, gstep, gspd, gind = [], [], [], [], [], [], [], [], []
        pid = 0
        nseed = 0
        for kind, lists in ((SEED, nc["seed"]), (VERIFIED, [c[1] for c in ex])):
            for chunks in lists:
                if not chunks:
                    continue
                for ch in chunks:
                    for q in ch:
                        gx.append(q[0])
                        gy.append(q[1])
                        gappr.append(q[2])
                        gstep.append(q[3])
                        gspd.append(q[4])
                        gind.append(q[5])
                        garc.append(q[6])
                        gkind.append(kind)
                        gpoly.append(pid)
                    pid += 1
            if kind == SEED:
                nseed = len(gx)
        return {"gx": gx, "gy": gy, "gkind": gkind, "gappr": gappr, "gpoly": gpoly, "garc": garc, "gstep": gstep,
                "gspd": gspd, "gind": gind, "nseed": nseed}

    def _graph_prefix(self, nd):
        """Round 19: length of the common prefix of the new node arrays and those of the last build (every array
        equal there), or None when the last build left nothing to start from (or the seed part differs)."""
        gr = self.__dict__.get("_gr")
        if gr is None or not (getattr(self, "built_once", False) or getattr(self, "_prev_ok", False)) or \
                not hasattr(self, "gx"):
            return None
        if gr.get("version") != BUILD_CACHE_VERSION or gr.get("nseed") != nd["nseed"]:
            return None
        names = ("gx", "gy", "gkind", "gappr", "gpoly", "garc", "gstep", "gspd", "gind")
        olds = [getattr(self, nm_) for nm_ in names]
        news = [nd[nm_] for nm_ in names]
        n0 = len(olds[0])
        if any(len(o) != n0 for o in olds):
            return None
        lim = min(n0, len(news[0]))

        def same(k):
            return all(o[:k] == nw[:k] for o, nw in zip(olds, news))
        if same(lim):
            p = lim
        else:
            lo, hi = 0, lim     # same(lo) holds, same(hi) does not
            while hi - lo > 1:
                mid = (lo + hi) // 2
                if same(mid):
                    lo = mid
                else:
                    hi = mid
            p = lo
        if p < nd["nseed"]:
            return None
        return p

    def _build_graph(self, info):
        """Nodes every NODE_STEP yd along the recorded walks (seed) and the executor's clean walks, edges
        between consecutive nodes of a line, and junction edges only where two lines (or far-apart parts of
        one) come closer than JOIN_YD. Cell adjacency never connects anything (two tracks on opposite sides of
        a wall are about 1 yd apart).

        Round 19: the same graph, built in stages whose intermediate products are kept (self._gr). After the last
        build of this NavMap (or the one loaded from the build cache) only what the new data can change is computed
        again: every per-node / per-edge product depends only on cells and nodes within a fixed distance, so the
        products of nodes away from the changed cells / nodes are taken over; the order-dependent passes (crossings,
        bridges, joins, failed edges, portals) run over the whole graph from kept candidate lists; adjacency lists are
        rebuilt only for nodes whose edges changed, in the order a build from scratch gives them."""
        t0 = time.time()
        cls = self.cls
        nd = self._graph_nodes()
        gx, gy, gkind, gappr, gpoly, garc = nd["gx"], nd["gy"], nd["gkind"], nd["gappr"], nd["gpoly"], nd["garc"]
        gstep, gspd, gind, nseed = nd["gstep"], nd["gspd"], nd["gind"], nd["nseed"]
        n = len(gx)
        exact = self.exact_cells
        shapes_x = [sh for sh in self.shapes if sh.get("cat") not in ("noexplore", "nostep", "levels")]
        closed_cells = set()
        for cp in getattr(self, "closed", []):
            self._capsule(closed_cells, cp["b1"][0], cp["b1"][1], cp["b2"][0], cp["b2"][1], 0.6)
        obst = dict((c, v) for c, v in cls.items() if v in (WATER, BLOCKED, HAZARD))
        P = None
        old = None
        geometry_cells = set()
        if getattr(self, "build_cache_enabled", True) and not getattr(self, "_force_full", False):
            P = self._graph_prefix(nd)
            if P is not None:
                old = self._gr
                if old.get("shapes") != self.shapes:
                    changed = vars(self).get("_changed_hazard_cells")
                    geometry_cells = changed(old.get("shapes"), self.shapes) if changed else None
                if geometry_cells is None or old.get("against_cost") != float(
                        getattr(self, "against_cost_yd", AGAINST_COST_YD)) or \
                        old.get("jump_try_untested") != bool(getattr(self, "jump_try_untested", False)):
                    P, old = None, None
        full = old is None
        info["graph_build"] = "full" if full else "incremental"
        n_old = len(self.gx) if not full else 0
        ogx, ogy = (self.gx, self.gy) if not full else ([], [])

        def bad_pt(x, y):
            c = (int(math.floor(x)), int(math.floor(y)))
            v = cls.get(c, UNKNOWN)
            if v not in (WATER, HAZARD):
                return False
            if c in exact:
                return self.in_nogo(x / self.sx, y / self.sy, shapes_x) is not None
            return True

        def bad_edge(i, j):
            L = math.hypot(gx[j] - gx[i], gy[j] - gy[i])
            k_ = max(1, int(L / 0.25))
            for q in range(1, k_):
                t_ = q / float(k_)
                if bad_pt(gx[i] + (gx[j] - gx[i]) * t_, gy[i] + (gy[j] - gy[i]) * t_):
                    return True
            return False

        def cell_of(i):
            return (int(math.floor(gx[i])), int(math.floor(gy[i])))
        # nodes in water / hazard cells are dropped
        alive = [not bad_pt(gx[i], gy[i]) for i in range(n)]
        # round 16: nodes inside a levels zone (several floors over one map position): only consecutive nodes of
        # one recorded line are connected there (no junction, crossing join, bridge transfer, opposite-line grant)
        gzone = self._zone_flags(gx, gy, n)
        # spatial hash (1 yd)
        h = {}
        for i in range(n):
            if alive[i]:
                h.setdefault((int(math.floor(gx[i])), int(math.floor(gy[i]))), []).append(i)
        if not full:
            oh = old["h"]
            dh = set(c for c in set(oh) | set(h) if oh.get(c) != h.get(c))
            oobst = old["obst"]
            dc = set(c for c in set(oobst) | set(obst) if oobst.get(c) != obst.get(c))
            dc |= exact ^ old["exact"]
            dc |= closed_cells ^ old["closed_cells"]
            edge_cells = dc
            if geometry_cells:
                # Clearance reads cell classifications; only the collision probes
                # read exact geometry inside cells that remained exact.
                edge_cells = dc | geometry_cells.intersection(exact, old["exact"])
                info["manual_hazard_cells"] = len(geometry_cells)
            info["graph_changed_cells"] = {"nodes_kept": P, "nodes_old": n_old, "nodes_new": n,
                                           "hash_cells": len(dh), "obstacle_cells": len(dc)}

        def cells_near(cells, k):
            out = set()
            for (ci, cj) in cells:
                for di in range(-k, k + 1):
                    for dj in range(-k, k + 1):
                        out.add((ci + di, cj + dj))
            return out

        def nodes_in(cells):
            out = set()
            for c in cells:
                out.update(h.get(c, ()))
            return out
        # seed nodes the executor has walked over (an exec node within 0.5 yd)
        if full:
            covered = [gkind[i] == VERIFIED for i in range(n)]
            todo_cov = range(nseed)
        else:
            covered = old["covered"][:P] + [gkind[i] == VERIFIED for i in range(P, n)]
            todo_cov = sorted(i for i in nodes_in(cells_near(dh, 1)) if i < nseed)
            for c in dh:
                for i in oh.get(c, ()):
                    if i < nseed and not alive[i]:
                        covered[i] = False
        for i in todo_cov:
            if not alive[i]:
                continue
            covered[i] = False
            ci, cj = int(math.floor(gx[i])), int(math.floor(gy[i]))
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    for j in h.get((ci + di, cj + dj), ()):
                        if j >= nseed and (gx[j] - gx[i]) ** 2 + (gy[j] - gy[i]) ** 2 <= 0.25:
                            covered[i] = True
                            break
                    if covered[i]:
                        break
                if covered[i]:
                    break
        # node penalties from the cell (water proximity, obstacles, suspect seed)
        pen = [0.0] * n
        wdist, odist, susp = self.wdist, self.odist, self.seed_suspect
        for i in range(n):
            c = (int(math.floor(gx[i])), int(math.floor(gy[i])))
            k = 0.0
            wd = wdist.get(c)
            if wd is not None:
                k += WATER_K * max(0.0, (WATER_BUF - wd) / WATER_BUF)
            od = odist.get(c)
            if od is not None:
                k += OBST_K * max(0.0, OBST_RANGE - od)
            if c in susp:
                k += 1.0
            pen[i] = k
        # side clearance per node (walk in the middle of the road; keep away from water): it looks 12 yd to the side
        # over the cells and 6 yd over the nodes, so a node whose cell is more than 13 cells (7 for the nodes) from
        # every changed cell keeps its value
        if full:
            clr, wside, bridge = self._side_clearance(gx, gy, gpoly, alive, h, n, closed_cells)
        else:
            todo_side = set(range(max(0, P - 1), n))
            todo_side.update(nodes_in(cells_near(dc, 13) | cells_near(dh, 7)))
            clr = old["clr"][:P] + [SIDE_OK_YD] * (n - P)
            wside = old["wside"][:P] + [99.0] * (n - P)
            bridge = old["bridge"][:P] + [False] * (n - P)
            for c in dh:
                for i in oh.get(c, ()):
                    if i < P and not alive[i]:      # dead now: the values of a dead node
                        clr[i], wside[i], bridge[i] = SIDE_OK_YD, 99.0, False
            self._side_clearance(gx, gy, gpoly, alive, h, n, closed_cells, idx=sorted(todo_side),
                                 out=(clr, wside, bridge))
            info["graph_changed_cells"]["side_nodes"] = len(todo_side)

        def side_k(i, j):
            c = min(clr[i], clr[j])
            k = 1.0 + (SIDE_K_MAX - 1.0) * max(0.0, (SIDE_OK_YD - c) / SIDE_OK_YD)
            w = min(wside[i], wside[j])
            if w < 3.0:
                k *= 1.0 + (WATER_SIDE_K_MAX - 1.0) * min(1.0, (3.0 - w) / 2.5)
            return k

        def edge_w(i, j, L, join):
            if join:
                base = L + JOIN_COST
            elif covered[i] and covered[j]:
                base = L * COST_VERIFIED
            elif gappr[i] and gappr[j]:
                base = L * 1.1
            else:
                base = L * COST_SEED
            return (base + L * 0.5 * (pen[i] + pen[j])) * side_k(i, j)
        # nodes whose edge weights can differ from the last build
        if full:
            n0 = None
        else:
            oal, ocv, opn, ocl, ows = old["alive"], old["covered"], old["pen"], old["clr"], old["wside"]
            n0 = set(i for i in range(P) if alive[i] != oal[i] or covered[i] != ocv[i] or pen[i] != opn[i] or
                     clr[i] != ocl[i] or wside[i] != ows[i])
            n0.update(range(P, n))
        # line edges keep their recorded direction: forward x1; backward x1 only where a recorded line runs the
        # other way within JOIN_YD (seed or executor), else REVERSE_K and kind 'ru' (reverse_unverified).
        # le_ok[i]: the line edge (i - 1, i) exists; lea[i]: i - 1 and i are alive nodes of one line (the crossing
        # test runs over these, also where the edge itself crosses water)
        lea = [False] * n
        for i in range(1, n):
            lea[i] = gpoly[i] == gpoly[i - 1] and alive[i] and alive[i - 1]
        if full:
            le_ok = [False] * n
            todo_le = range(1, n)
        else:
            ole = old["le_ok"]
            le_ok = ole[:P] + [False] * (n - P)
            todo_le = set(range(max(1, P), n))
            for i in range(1, P):
                if alive[i] != oal[i] or alive[i - 1] != oal[i - 1]:
                    todo_le.add(i)
            for i in nodes_in(cells_near(edge_cells, 3)):
                todo_le.add(i)
                if i + 1 < n:
                    todo_le.add(i + 1)
            todo_le = sorted(i for i in todo_le if 1 <= i < n)
        for i in todo_le:
            le_ok[i] = lea[i] and not bad_edge(i - 1, i)
        leh = {}
        for i in range(1, n):
            if le_ok[i]:
                leh.setdefault((int(math.floor(gx[i])), int(math.floor(gy[i]))), []).append(i)

        def le_head(i):
            return math.degrees(math.atan2(gy[i] - gy[i - 1], gx[i] - gx[i - 1])) % 360.0
        if full:
            has_opp = [False] * n
            todo_opp = [i for i in range(1, n) if le_ok[i]]
            ce = None
        else:
            ce = set(range(max(1, P), n))
            for i in range(1, P):
                if le_ok[i] != ole[i]:
                    ce.add(i)
            has_opp = old["has_opp"][:P] + [False] * (n - P)
            near_ce = set()
            ce_cells = set()
            for i in ce:
                if i < n:
                    ce_cells.add(cell_of(i))
                if i < n_old:
                    ce_cells.add((int(math.floor(ogx[i])), int(math.floor(ogy[i]))))
            for c in cells_near(ce_cells, 1):
                near_ce.update(leh.get(c, ()))
            near_ce.update(i for i in ce if i < n)
            for i in near_ce:
                has_opp[i] = False
            todo_opp = sorted(i for i in near_ce if le_ok[i])
        for e in todo_opp:
            a1, a2 = e - 1, e
            if gzone[a1] or gzone[a2]:
                continue    # round 16: inside a levels zone the line under / over this one proves nothing
            ha = le_head(e)
            ci, cj = int(math.floor(gx[a2])), int(math.floor(gy[a2]))
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    for f in leh.get((ci + di, cj + dj), ()):
                        if f == e:
                            continue
                        b1, b2 = f - 1, f
                        hb = le_head(f)
                        if abs((ha - hb + 180.0) % 360.0 - 180.0) < 135.0:
                            continue
                        if seg_seg_le(gx[a1], gy[a1], gx[a2], gy[a2], gx[b1], gy[b1], gx[b2], gy[b2], JOIN_YD):
                            has_opp[e] = True
                            break
                    if has_opp[e]:
                        break
                if has_opp[e]:
                    break
        # junctions: per node i (alive, outside every levels zone) the nearest node of every other line (or far part
        # of its own line) with a higher index within JOIN_YD whose hop crosses no water: jl[i] = [(j, d2)]
        if full:
            jl = [None] * n
            todo_j = [i for i in range(n) if alive[i]]
        else:
            jl = old["jl"][:P] + [None] * (n - P)
            todo_j = set(range(P, n))
            todo_j.update(nodes_in(cells_near(dh | edge_cells, 1)))
            for c in dh:
                for i in oh.get(c, ()):
                    if i < P:
                        todo_j.add(i)
            todo_j = sorted(todo_j)
        jl2 = JOIN_YD * JOIN_YD
        for i in todo_j:
            jl[i] = None
            if not alive[i] or gzone[i]:
                continue    # round 16: no junction with an end inside a levels zone
            ci, cj = int(math.floor(gx[i])), int(math.floor(gy[i]))
            # one junction per other line: the nearest of its nodes (repeated walks along one street would
            # otherwise make junction counts grow with the square of the passes)
            bestj = {}
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    for j in h.get((ci + di, cj + dj), ()):
                        if j <= i or gzone[j]:
                            continue
                        if gpoly[i] == gpoly[j] and abs(garc[i] - garc[j]) <= LOOP_GAP_YD:
                            continue
                        d2 = (gx[j] - gx[i]) ** 2 + (gy[j] - gy[i]) ** 2
                        if d2 <= jl2:
                            key = gpoly[j] if gpoly[j] != gpoly[i] else (gpoly[j], int(garc[j] // LOOP_GAP_YD))
                            b = bestj.get(key)
                            if b is None or d2 < b[0]:
                                bestj[key] = (d2, j)
            lst = [(j, d2) for d2, j in bestj.values() if not bad_edge(i, j)]
            jl[i] = lst or None

        # Dense edited streets query the same source junction list for many destinations.
        # A row is fixed for this pass. Cap the temporary lookup in units of indexed edges.
        indexed_junctions = {}
        junction_budget = 350000

        def jparts(k):
            """Junction edges of node k in the order a build from scratch appends them: [(partner, d2, i, j)]
            (i < j: the node whose turn added it). The scratch build walks the cells of h in insertion order (= by
            the first node of the cell) and their nodes in index order."""
            nonlocal junction_budget
            if not alive[k]:
                return []
            ent = []
            ck = cell_of(k)
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    ids = h.get((ck[0] + di, ck[1] + dj))
                    if not ids:
                        continue
                    hi_ = ids[0]
                    for i in ids:
                        if i > k:
                            break
                        lst = jl[i]
                        if not lst:
                            continue
                        if i == k:
                            for p_, (j, d2) in enumerate(lst):
                                ent.append(((hi_, i, p_), j, d2, i, j))
                        elif i < k:
                            if geometry_cells and len(lst) >= 8:
                                lookup = indexed_junctions.get(i)
                                if lookup is None and len(lst) <= junction_budget:
                                    lookup = {j: (pos, d2) for pos, (j, d2) in enumerate(lst)}
                                    # Each target normally occurs only once. Preserve duplicate rows too.
                                    if len(lookup) != len(lst):
                                        lookup = False
                                    indexed_junctions[i] = lookup
                                    junction_budget -= len(lst)
                                if lookup:
                                    match = lookup.get(k)
                                    if match is not None:
                                        pos, d2 = match
                                        ent.append(((hi_, i, pos), i, d2, i, k))
                                    continue
                            for p_, (j, d2) in enumerate(lst):
                                if j == k:
                                    ent.append(((hi_, i, p_), i, d2, i, j))
            ent.sort(key=lambda q: q[0])
            return [q[1:] for q in ent]
        jcache = {}
        if full:
            for cell, ids in h.items():
                for i in ids:
                    for (j, d2) in jl[i] or ():
                        jcache.setdefault(i, []).append((j, d2, i, j))
                        jcache.setdefault(j, []).append((i, d2, i, j))

        def jpart(k):
            v = jcache.get(k)
            if v is None:
                v = [] if full else jparts(k)
                jcache[k] = v
            return v

        plj = {}        # node -> nodes joined to it by line edges and junctions (kept for the next build)
        jp_init = {}    # node -> their line ids

        def partners_lj(k):
            """Nodes joined to k by line edges and junctions (before the crossings)."""
            v = plj.get(k)
            if v is None:
                s_ = set()
                if le_ok[k]:
                    s_.add(k - 1)
                if k + 1 < n and le_ok[k + 1]:
                    s_.add(k + 1)
                for q in jpart(k):
                    s_.add(q[0])
                v = plj[k] = frozenset(s_)
            return v

        def jpoly_init(k):
            v = jp_init.get(k)
            if v is None:
                v = jp_init[k] = frozenset(gpoly[q] for q in partners_lj(k))
            return v
        # nodes whose line / junction edges (and so the crossing filter) can have changed
        if full:
            lj_changed = None
        else:
            lj_changed = set(range(P, n))
            lj_hard = set()         # partners changed by line edges, or a partner lost
            lj_gain = {}            # node -> junction partners gained
            for i in ce:
                if i < n:
                    lj_changed.add(i)
                    lj_changed.add(i - 1)
                    lj_hard.add(i)
                    lj_hard.add(i - 1)
            ojl = old["jl"]
            for i in todo_j:
                if i >= P:
                    continue
                if jl[i] != ojl[i]:
                    nset = set(j for (j, _d2) in (jl[i] or ()))
                    oset = set(j for (j, _d2) in (ojl[i] or ()))
                    lj_changed.add(i)
                    lj_changed.update(nset)
                    lj_changed.update(oset)
                    if oset - nset:
                        lj_hard.add(i)
                        lj_hard.update(oset - nset)
                    for j in nset - oset:
                        lj_gain.setdefault(i, set()).add(j)
                        lj_gain.setdefault(j, set()).add(i)
            lj_changed = set(k for k in lj_changed if 0 <= k < n)
            drop_ = lj_changed | set(range(P, n_old))
            plj.update((k, v) for k, v in old["plj"].items() if k not in drop_)
            jp_init.update((k, v) for k, v in old["jpi"].items() if k not in drop_)
        # crossings: two line edges (of different lines, or far apart on one line) whose segments come within
        # JOIN_YD (or intersect) are joined at their closest endpoint pair. cand[a2] = the pairs with the line edge
        # ending at a2 that pass every test except the ones on edges added during the pass, in the order of the scratch
        # loop; a pair whose other line already meets a1 or a2 by a line edge or junction can never be added
        ehash = {}
        for i in range(1, n):
            if lea[i]:
                ehash.setdefault((int(math.floor(gx[i])), int(math.floor(gy[i]))), []).append(i)
        if full:
            cand = [None] * n
            todo_c = [i for i in range(1, n) if lea[i]]
        else:
            ocand = old["cand"]
            cand = ocand[:P] + [None] * (n - P)
            ch_lea = set(range(max(1, P), n))
            olea = old["lea"]
            for i in range(1, P):
                if lea[i] != olea[i]:
                    ch_lea.add(i)
            ch_cells = set()
            for i in ch_lea:
                if i < n:
                    ch_cells.add(cell_of(i))
                if i < n_old:
                    ch_cells.add((int(math.floor(ogx[i])), int(math.floor(ogy[i]))))
            todo_c = set(i for i in ch_lea if i < n)
            for c in cells_near(ch_cells, 1):
                todo_c.update(ehash.get(c, ()))
            # the filter of a pair reads the line ids met at a1 / a2; ids only gained from lines that consist of new
            # nodes concern pairs with new edges only (recomputed above)
            pnew = gpoly[P - 1] if 0 < P < n else (gpoly[-1] + 1 if n else 0)
            for k in lj_changed:
                if k < P and k not in lj_hard and all(gpoly[q] > pnew for q in lj_gain.get(k, ())):
                    continue
                todo_c.add(k)
                todo_c.add(k + 1)
            todo_c = sorted(i for i in todo_c if 1 <= i < n)
        for e in todo_c:
            cand[e] = None
            if not lea[e]:
                continue
            a1, a2 = e - 1, e
            if gzone[a1] or gzone[a2]:
                continue
            ci, cj = int(math.floor(gx[a2])), int(math.floor(gy[a2]))
            lst = []
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    for f in ehash.get((ci + di, cj + dj), ()):
                        if f <= e:
                            continue
                        b1, b2 = f - 1, f
                        if gzone[b1] or gzone[b2]:
                            continue    # round 16: no crossing join inside a levels zone
                        if gpoly[a1] == gpoly[b1] and abs(garc[a1] - garc[b1]) <= LOOP_GAP_YD:
                            continue
                        if gpoly[b1] != gpoly[a1] and (gpoly[b1] in jpoly_init(a1) or gpoly[b1] in jpoly_init(a2)):
                            continue  # these two lines are already joined right here
                        if not seg_seg_le(gx[a1], gy[a1], gx[a2], gy[a2], gx[b1], gy[b1], gx[b2], gy[b2], JOIN_YD):
                            continue
                        best = None
                        for u in (a1, a2):
                            for v in (b1, b2):
                                d2 = (gx[u] - gx[v]) ** 2 + (gy[u] - gy[v]) ** 2
                                if best is None or d2 < best[0]:
                                    best = (d2, u, v)
                        lst.append((f, best[1], best[2], best[0]))
            cand[e] = lst or None
        # the crossing pass over every candidate, in order (jpoly / joined grow with the edges it adds)
        jp_dyn = {}
        xjoined = set()
        xc = []
        for e in range(1, n):
            lst = cand[e]
            if not lst:
                continue
            a1, a2 = e - 1, e
            for (f, u, v, d2) in lst:
                pb = gpoly[f - 1]
                if pb != gpoly[a1]:
                    s1 = jp_dyn.get(a1)
                    if s1 is None:
                        s1 = jp_dyn[a1] = set(jpoly_init(a1))
                    s2 = jp_dyn.get(a2)
                    if s2 is None:
                        s2 = jp_dyn[a2] = set(jpoly_init(a2))
                    if pb in s1 or pb in s2:
                        continue  # these two lines are already joined right here
                if u == v or (u, v) in xjoined or v in partners_lj(u) or bad_edge(u, v):
                    continue
                L = math.sqrt(d2)
                w = edge_w(u, v, L, True)
                xc.append((u, v, w))
                xjoined.add((u, v))
                xjoined.add((v, u))
                for (p_, q_) in ((u, v), (v, u)):
                    s_ = jp_dyn.get(p_)
                    if s_ is None:
                        s_ = jp_dyn[p_] = set(jpoly_init(p_))
                    s_.add(gpoly[q_])
        xpart = {}
        for (u, v, w) in xc:
            xpart.setdefault(u, []).append((v, w))
            xpart.setdefault(v, []).append((u, w))
        # bridges: sideways transfers between recorded lines that both lie on the deck
        xb = []
        xbset = set()
        for i in range(n):
            if not (alive[i] and bridge[i]) or gzone[i]:
                continue
            if not (le_ok[i] or (i + 1 < n and le_ok[i + 1]) or jpart(i) or i in xpart):
                continue
            ux, uy = self._node_dir(i, gx, gy, gpoly, n)
            nx_, ny_ = -uy, ux
            for sd in (1.0, -1.0):
                best = None
                for st_ in range(2, 17):
                    lat = st_ * 0.25
                    px, py = gx[i] + nx_ * sd * lat, gy[i] + ny_ * sd * lat
                    for j in h.get((int(math.floor(px)), int(math.floor(py))), ()):
                        if j == i or gpoly[j] == gpoly[i] or not bridge[j] or gzone[j]:
                            continue
                        dx, dy = gx[j] - gx[i], gy[j] - gy[i]
                        la = dx * nx_ * sd + dy * ny_ * sd
                        al = dx * ux + dy * uy
                        if 1.0 <= la <= XFER_MAX_YD and abs(al) <= 0.7:
                            if best is None or la < best[0]:
                                best = (la, j)
                    if best is not None:
                        break
                if best is None:
                    continue
                la, j = best
                if (i, j) in xbset or (i, j) in xjoined or j in partners_lj(i) or \
                        not self.detour_line_ok([(gx[i], gy[i]), (gx[j], gy[j])]):
                    continue
                L = math.hypot(gx[j] - gx[i], gy[j] - gy[i])
                w = edge_w(i, j, L, False) * XFER_K
                xb.append((i, j, w))
                xbset.add((i, j))
                xbset.add((j, i))
        bpart = {}
        for (i, j, w) in xb:
            bpart.setdefault(i, []).append((j, w))
            bpart.setdefault(j, []).append((i, w))
        # round 17 (README to-do 14): hand-written same-floor joins (joins.tsv: x0 y0 x1 y1 note). Each end snaps to the
        # nearest line node within JOINS_SNAP_YD; the two nodes are connected both ways as ordinary walked ground
        # (kind 'jn'), also inside a levels zone, where nothing else joins two lines. A row that matches no node at
        # an end (or both ends on one node) is listed in joins_unmatched: nothing is guessed.
        gjoins = []
        jn_unmatched = []
        ks_ = int(math.ceil(JOINS_SNAP_YD))
        for r_ in read_tsv(self.path("joins.tsv")):
            v_ = [ffloat(r_.get(k_)) for k_ in ("x0", "y0", "x1", "y1")]
            note_ = (r_.get("note") or "")[:60]
            if None in v_:
                jn_unmatched.append("incomplete row (%s)" % note_)
                continue
            ends = []
            for (px_, py_) in ((v_[0], v_[1]), (v_[2], v_[3])):
                wx_, wy_ = self.to_yd(px_, py_)
                best_ = None
                for di in range(-ks_, ks_ + 1):
                    for dj in range(-ks_, ks_ + 1):
                        for i in h.get((int(math.floor(wx_)) + di, int(math.floor(wy_)) + dj), ()):
                            d_ = math.hypot(gx[i] - wx_, gy[i] - wy_)
                            if d_ <= JOINS_SNAP_YD and (best_ is None or d_ < best_[0]):
                                best_ = (d_, i)
                ends.append(best_)
            txt_ = "%.4f,%.4f -> %.4f,%.4f (%s)" % (v_[0], v_[1], v_[2], v_[3], note_)
            if ends[0] is None or ends[1] is None:
                jn_unmatched.append("%s: no line node within %.1f yd of the %s" % (
                    txt_, JOINS_SNAP_YD, "first end" if ends[0] is None else "second end"))
                continue
            a_, b_ = ends[0][1], ends[1][1]
            if a_ == b_:
                jn_unmatched.append("%s: both ends match the same node" % txt_)
                continue
            L = math.hypot(gx[b_] - gx[a_], gy[b_] - gy[a_])
            gjoins.append({"a": a_, "b": b_, "x0": v_[0], "y0": v_[1], "x1": v_[2], "y1": v_[3],
                           "snap": (round(ends[0][0], 2), round(ends[1][0], 2)), "note": note_,
                           "w": edge_w(a_, b_, L, False)})
        jnpart = {}
        for q in gjoins:
            jnpart.setdefault(q["a"], []).append(q)
            if q["b"] != q["a"]:
                jnpart.setdefault(q["b"], []).append(q)

        def assemble(k):
            """[(partner, weight, kind)] of node k before failed edges and portals, in scratch-build order."""
            out = []
            if le_ok[k]:
                a1 = k - 1
                L = math.hypot(gx[k] - gx[a1], gy[k] - gy[a1])
                w = edge_w(a1, k, L, False)
                if has_opp[k]:
                    out.append((a1, w, "r"))
                elif gkind[a1] == VERIFIED:
                    out.append((a1, w * REVERSE_OWN_K, "rx"))      # reverse over the executor's own track
                else:
                    out.append((a1, w * REVERSE_K, "ru"))
            if k + 1 < n and le_ok[k + 1]:
                L = math.hypot(gx[k + 1] - gx[k], gy[k + 1] - gy[k])
                out.append((k + 1, edge_w(k, k + 1, L, False), "fx" if gkind[k] == VERIFIED else "f"))
            for (j, d2, i_, j_) in jpart(k):
                out.append((j, edge_w(i_, j_, math.sqrt(d2), True), "j"))
            for (j, w) in xpart.get(k, ()):
                out.append((j, w, "j"))
            for (j, w) in bpart.get(k, ()):
                out.append((j, w, "xb"))
            for q in jnpart.get(k, ()):
                o_ = q["b"] if q["a"] == k else q["a"]
                out = [e_ for e_ in out if e_[0] != o_] + [(o_, q["w"], "jn")]
            return out
        # nodes whose list changes
        if full:
            U = [None] * n
            todo_u = range(n)
            ekind = {}
        else:
            U = old["U"]
            ekind = self.gekind
            for (a_, b_) in old["tp"]:
                kd_ = old["tp_restore"].get((a_, b_))
                if kd_ is None:
                    ekind.pop((a_, b_), None)
                else:
                    ekind[(a_, b_)] = kd_
            A = set(range(P, n))
            for k in n0:
                if k < len(U) and U[k]:
                    A.update(q[0] for q in U[k])
            A |= n0
            for i in ce:
                A.add(i)
                A.add(i - 1)
            for i in range(1, min(P, n)):
                if has_opp[i] != old["has_opp"][i]:
                    A.add(i)
                    A.add(i - 1)
            A |= lj_changed
            A.update(nodes_in(cells_near(dh, 2)))
            for c in cells_near(dh, 2):
                for i in oh.get(c, ()):
                    if i < P:
                        A.add(i)
            for k in range(P, n_old):
                if U[k]:
                    A.update(q[0] for q in U[k])
            oxp, obp = old["xpart"], old["bpart"]
            for k in set(oxp) | set(xpart):
                if oxp.get(k) != xpart.get(k):
                    A.add(k)
            for k in set(obp) | set(bpart):
                if obp.get(k) != bpart.get(k):
                    A.add(k)
            for q in list(old["gjoins"]) + gjoins:
                A.add(q["a"])
                A.add(q["b"])
            for k in range(n, n_old):
                for q in U[k] or ():
                    ekind.pop((k, q[0]), None)
            del U[n:]
            U.extend([None] * (n - len(U)))
            todo_u = sorted(k for k in A if 0 <= k < n)
            info["graph_changed_cells"]["lists_rebuilt"] = len(todo_u)
        for k in todo_u:
            if not full and U[k]:
                for q in U[k]:
                    ekind.pop((k, q[0]), None)
            lst = assemble(k)
            U[k] = [(q[0], q[1]) for q in lst]
            for q in lst:
                ekind[(k, q[0])] = q[2]
        adj = U         # the failure tests below read the lists before anything is removed
        nline = sum(1 for i in range(1, n) if le_ok[i])
        nseed_edges = sum(1 for i in range(1, n) if le_ok[i] and gkind[i - 1] == SEED)
        nopp = sum(1 for i in range(1, n) if le_ok[i] and has_opp[i] and gkind[i - 1] == SEED)
        njoin = sum(len(q) for q in jl if q) + len(xc)
        nxfer = len(xb)
        # stalls while following a walked line: fail the edges near the stall with a similar direction
        failed = set()
        fcause = {}     # round 11: (i, j) -> the record that failed the edge (the `why` command)

        def fail(e, cause):
            failed.add(e)
            fcause.setdefault(e, cause)
        # round 19: what one stall / drop / closed place fails depends only on the lists of the nodes in the cells it
        # looks at; a record whose cells hold no rebuilt list gives what it gave in the build before
        fcache = {"stall": {}, "drop": {}, "closed": {}}
        ofc = old["fcache"] if not full else None
        if full:
            uc = None
        else:
            uc = set(cell_of(k) for k in todo_u)
            uc.update((int(math.floor(ogx[k])), int(math.floor(ogy[k]))) for k in todo_u if k < n_old)
            uc.update((int(math.floor(ogx[k])), int(math.floor(ogy[k]))) for k in range(n, n_old))

        def reuse(kind, key, ci, cj, r):
            if ofc is None or key not in ofc[kind]:
                return None
            for di in range(-r, r + 1):
                for dj in range(-r, r + 1):
                    if (ci + di, cj + dj) in uc:
                        return None
            return ofc[kind][key]
        for (sx_, sy_, hd) in getattr(self, "known_stalls", []):
            cz_ = "stall %.4f,%.4f heading %.0f (stalls.tsv, ground=SEED/VERIFIED)" % (
                sx_ / self.sx, sy_ / self.sy, hd)
            jp = self.jump_near(sx_ - JUMP_BEFORE_YD * math.cos(math.radians(hd)),
                                sy_ - JUMP_BEFORE_YD * math.sin(math.radians(hd)))
            if jp is not None and (jp["state"] == "ok" or
                                   (jp["state"] == "untested" and getattr(self, "jump_try_untested", False))):
                continue  # passable with a jump (or to be tried); fails only when the jump failed
            ax_, ay_ = sx_ + 0.5 * math.cos(math.radians(hd)), sy_ + 0.5 * math.sin(math.radians(hd))
            ci, cj = int(math.floor(sx_)), int(math.floor(sy_))
            fkey = (sx_, sy_, hd)
            got = reuse("stall", fkey, ci, cj, 2)
            if got is None:
                got = []
                self._stall_fails(sx_, sy_, hd, ax_, ay_, ci, cj, cz_, h, adj, gx, gy, got)
            fcache["stall"][fkey] = got
            for (e_, c_) in got:
                fail(e_, c_)
        # long drops are one-way: edges crossing them upward (against the drop direction) are removed
        oneway = set()
        for (p0, p1, hd, v, kind) in getattr(self, "stepdowns", []):
            if kind != "drop" or self.stepdown_air.get(tuple(v), 0.0) <= DROP_UP_JUMP_MS:
                continue
            ci, cj = int(math.floor(p0[0])), int(math.floor(p0[1]))
            fkey = (p0, p1, hd, tuple(v), self.stepdown_air.get(tuple(v), 0.0))
            got = reuse("drop", fkey, ci, cj, 3)
            if got is not None:
                fcache["drop"][fkey] = got
                up, proven_up = got
                if not proven_up:
                    oneway |= up
                    for e_ in up:
                        fcause.setdefault(e_, "one-way drop %.4f,%.4f (stepdown.tsv kind drop)" % (
                            p0[0] / self.sx, p0[1] / self.sy))
                continue
            up = set()
            proven_up = False
            pad = 1.000001
            left, right = min(p0[0], p1[0]) - pad, max(p0[0], p1[0]) + pad
            bottom, top = min(p0[1], p1[1]) - pad, max(p0[1], p1[1]) + pad
            for di in (-3, -2, -1, 0, 1, 2, 3):
                for dj in (-3, -2, -1, 0, 1, 2, 3):
                    for i in h.get((ci + di, cj + dj), ()):
                        x, y = gx[i], gy[i]
                        for (j, w) in adj[i]:
                            xx, yy = gx[j], gy[j]
                            if ((x < left and xx < left) or (x > right and xx > right) or
                                    (y < bottom and yy < bottom) or (y > top and yy > top)):
                                continue
                            eh = math.degrees(math.atan2(yy - y, xx - x)) % 360.0
                            if abs((eh - hd + 180.0) % 360.0 - 180.0) <= 90.0:
                                continue
                            if seg_seg_le(x, y, xx, yy, p0[0], p0[1], p1[0], p1[1], 1.0):
                                up.add((i, j))
                                if ekind.get((i, j)) in ("f", "fx"):
                                    proven_up = True   # someone recorded walking up here: stairs, not a ledge
            fcache["drop"][fkey] = (up, proven_up)
            if not proven_up:
                oneway |= up
                for e_ in up:
                    fcause.setdefault(e_, "one-way drop %.4f,%.4f (stepdown.tsv kind drop)" % (
                        p0[0] / self.sx, p0[1] / self.sy))
        failed |= oneway
        # round 9: transfer / junction edges closed after an edgeahead on them (closed_edges.tsv)
        for r_ in read_tsv(self.path("closed_edges.tsv")):
            v_ = [ffloat(r_.get(k_)) for k_ in ("x0", "y0", "x1", "y1")]
            if None in v_:
                continue
            ax_, ay_ = self.to_yd(v_[0], v_[1])
            bx_, by_ = self.to_yd(v_[2], v_[3])
            mx_, my_ = (ax_ + bx_) / 2.0, (ay_ + by_) / 2.0
            k_ = int(math.ceil(math.hypot(bx_ - ax_, by_ - ay_) / 2.0 + 2.0))
            for di in range(-k_, k_ + 1):
                for dj in range(-k_, k_ + 1):
                    for i in h.get((int(math.floor(mx_)) + di, int(math.floor(my_)) + dj), ()):
                        for (j, w) in adj[i]:
                            if ekind.get((i, j)) not in ("xb", "j"):
                                continue
                            if dist_pt_seg(gx[i], gy[i], ax_, ay_, bx_, by_) <= 0.6 and \
                                    dist_pt_seg(gx[j], gy[j], ax_, ay_, bx_, by_) <= 0.6:
                                fail((i, j), "closed edge %s (closed_edges.tsv: %s)" % (
                                    r_.get("t", ""), (r_.get("reason") or "")[:80]))
        # section 11.4 fields: inside the circle only the executor's own forward edges (and junctions between its
        # lines) of lines no touch happened on stay usable; SEED-only edges, reverse edges and bridge hops close
        nfield = 0
        self.field_touched_polys = set()
        for sh in [q for q in getattr(self, "shapes", []) if q.get("cat") == "field"]:
            cx, cy = self.to_yd(sh["x"], sh["y"])
            r = sh["r"]
            touches = self._field_touch_points(sh)
            k = int(math.ceil(r + 2.0))
            ci, cj = int(math.floor(cx)), int(math.floor(cy))
            near = []
            for di in range(-k, k + 1):
                for dj in range(-k, k + 1):
                    near.extend(h.get((ci + di, cj + dj), ()))
            touched = set()
            for i in near:
                for (tx, ty) in touches:
                    if (gx[i] - tx) ** 2 + (gy[i] - ty) ** 2 <= FIELD_TOUCH_YD ** 2:
                        touched.add(gpoly[i])
                        break
            self.field_touched_polys |= touched
            for i in near:
                for (j, w) in adj[i]:
                    if dist_pt_seg(cx, cy, gx[i], gy[i], gx[j], gy[j]) > r:
                        continue
                    kd = ekind.get((i, j), "j")
                    keep = (kd == "fx" or (kd == "j" and gkind[i] == VERIFIED and gkind[j] == VERIFIED)) and \
                        gpoly[i] not in touched and gpoly[j] not in touched
                    if not keep and (i, j) not in failed:
                        fail((i, j), "field %.4f,%.4f r %.1f (nogo.tsv)" % (sh["x"], sh["y"], r))
                        nfield += 1
        # closed places: no edge may cross the barrier in the closed direction
        for cp in getattr(self, "closed", []):
            ci, cj = int(math.floor(cp["wx"])), int(math.floor(cp["wy"]))
            fkey = (cp["x"], cp["y"], cp["h"], cp["n"])
            got = reuse("closed", fkey, ci, cj, 3)
            if got is None:
                got = []
                for di in range(-3, 4):
                    for dj in range(-3, 4):
                        for i in h.get((ci + di, cj + dj), ()):
                            for (j, w) in adj[i]:
                                if self.crosses_closed(gx[i], gy[i], gx[j], gy[j], only=cp):
                                    got.append(((i, j), "closed place %.4f,%.4f heading %.0f (closed_places.tsv, %d "
                                                        "row(s))" % (cp["x"], cp["y"], cp["h"], cp["n"])))
            fcache["closed"][fkey] = got
            for (e_, c_) in got:
                fail(e_, c_)
        # round 16: portals (portals.tsv): one directed 'tp' edge per row, never used backwards
        gportals = []
        gportal_unmatched = []
        prs = []
        for r_ in read_tsv(self.path("portals.tsv")):
            pr_ = self._match_portal(r_, gx, gy, gpoly, garc, alive, h, n)
            if isinstance(pr_, str):
                gportal_unmatched.append(pr_)
                continue
            prs.append(pr_)
        # the level test (level_check) asks "is this ground connected at all", so it keeps the edges that only
        # failed for travel (stalls, closed places, one-way drops): gadj_all = the lists before anything is removed
        if full:
            gadj_all = [list(a) for a in U]
            gadj = [[(j, w) for (j, w) in a if (i, j) not in failed] if failed else list(a) for i, a in enumerate(U)]
            redo = set()
        else:
            gadj_all = self.gadj_all
            gadj = self.gadj
            del gadj_all[n:]
            del gadj[n:]
            gadj_all.extend([None] * (n - len(gadj_all)))
            gadj.extend([None] * (n - len(gadj)))
            redo = set(todo_u)
            for e_ in failed ^ old["failed"]:
                redo.add(e_[0])
            for (a_, b_) in old["tp"]:
                redo.add(a_)
            for pr_ in prs:
                redo.add(pr_["tail"])
            redo = set(k for k in redo if 0 <= k < n)
            for k in redo:
                gadj_all[k] = list(U[k])
                gadj[k] = [(j, w) for (j, w) in U[k] if (k, j) not in failed]
        tp_restore = {}
        tps = []
        for pr_ in prs:
            a_, b_ = pr_["tail"], pr_["head"]
            if any(j == b_ for (j, _w) in gadj[a_]):
                continue    # the same portal twice (e.g. a demo row and a trace row)
            gadj[a_].append((b_, PORTAL_COST))
            gadj_all[a_].append((b_, PORTAL_COST))
            tp_restore[(a_, b_)] = ekind.get((a_, b_))
            ekind[(a_, b_)] = "tp"
            tps.append((a_, b_))
            gportals.append(pr_)
        if not full and geometry_cells:
            from navshape_delta import RowOrderedKinds
            ekind = RowOrderedKinds(ekind, U, [pr for pr in tps if tp_restore[pr] is None])
        self.gportals = gportals
        self.gportal_unmatched = gportal_unmatched
        self.gjoins = [dict((k_, v_) for k_, v_ in q.items() if k_ != "w") for q in gjoins]
        old_memo = self.__dict__.get("_lad_memo")
        old_cls = self.__dict__.get("_lad_cls")
        self._ladj = None
        self._lad_memo = None
        self._lad_cls = cls
        self.lad_carried = None
        self.gzone = gzone
        self.gind = gind
        self.garc = garc
        self.gportal_edge = dict(((q["tail"], q["head"]), q) for q in self.gportals)
        self.gx, self.gy, self.gkind, self.gappr, self.gcov = gx, gy, gkind, gappr, covered
        self.gstep, self.gpoly, self.gspd, self.gekind = gstep, gpoly, gspd, ekind
        self.gclr, self.gwside, self.gbridge = clr, wside, bridge
        self.galive, self.gadj, self.ghash = alive, gadj, h
        self.gadj_all = gadj_all
        self.gfailed = failed
        self.gfail_cause = fcause
        # the products kept for the next build (and the build cache)
        self._gr = {"version": BUILD_CACHE_VERSION, "nseed": nseed, "h": h, "obst": obst, "exact": set(exact),
                    "closed_cells": closed_cells, "alive": alive, "covered": covered, "pen": pen, "clr": clr,
                    "wside": wside, "bridge": bridge, "le_ok": le_ok, "lea": lea, "has_opp": has_opp, "jl": jl,
                    "cand": cand, "xpart": xpart, "bpart": bpart, "gjoins": gjoins, "U": U, "failed": set(failed),
                    "plj": plj, "jpi": jp_init, "fcache": fcache,
                    "tp": tps, "tp_restore": tp_restore, "shapes": self.shapes,
                    "against_cost": float(getattr(self, "against_cost_yd", AGAINST_COST_YD)),
                    "jump_try_untested": bool(getattr(self, "jump_try_untested", False)),
                    "redo": None if full else redo, "n_old": n_old, "P": P, "ogx": ogx, "ogy": ogy,
                    "against_prev": None if full else old.get("against")}
        if not full and old_memo is not None and old_memo[0] is ogx and old_cls is not None and \
                getattr(self, "lad_carry_enabled", True):
            dn_ = set(redo)
            dn_.update(range(max(0, P - 1), max(n, n_old)))
            for (a_, b_) in list(old["tp"]) + tps:
                dn_.add(a_)
                dn_.add(b_)
            self._lad_carry(old_memo, old_cls, dn_, dh, ogx, ogy, n_old)
        info["graph"] = {"nodes": sum(1 for a in alive if a), "line_edges": nline, "junctions": njoin,
                         "failed_directed_edges": len(failed), "bridge_nodes": sum(1 for b in bridge if b),
                         "bridge_transfers": nxfer,
                         "longest_step_yd": round(max(gstep) if gstep else 0.0, 2),
                         "seed_edges": nseed_edges, "seed_edges_with_opposite": nopp,
                         "seed_gap_joins": getattr(self, "seed_gap_joins", 0), "oneway_edges": len(oneway),
                         "stepdown_hops": getattr(self, "stepdown_hops", 0),
                         "field_closed_edges": nfield,
                         "levels_zone_nodes": sum(1 for q in gzone if q),
                         "portals": len(self.gportals), "portals_unmatched": list(self.gportal_unmatched),
                         "joins": len(self.gjoins), "joins_unmatched": jn_unmatched,
                         "ms": int((time.time() - t0) * 1000)}

    def _stall_fails(self, sx_, sy_, hd, ax_, ay_, ci, cj, cz_, h, adj, gx, gy, out):
        """Round 19 (split out of _build_graph): the edges one stall on known ground fails, appended to out as
        ((i, j), cause) in the order the build before round 19 failed them."""
        def fail(e, cause):
            out.append((e, cause))
        for di in (-2, -1, 0, 1, 2):
            for dj in (-2, -1, 0, 1, 2):
                for i in h.get((ci + di, cj + dj), ()):
                    for (j, w) in adj[i]:
                        ex, ey = gx[j] - gx[i], gy[j] - gy[i]
                        if ex * ex + ey * ey < 1e-6:
                            continue
                        eh = math.degrees(math.atan2(ey, ex)) % 360.0
                        dd = abs((eh - hd + 180.0) % 360.0 - 180.0)
                        if dd > FAIL_DEG:   # only the direction the character was going
                            continue
                        # only an edge that leads past the stall point fails: one that ends there (e.g. the
                        # character's own detour track back to where it stalled) stays usable
                        if (gx[j] - sx_) * math.cos(math.radians(hd)) + \
                                (gy[j] - sy_) * math.sin(math.radians(hd)) <= 0.2:
                            continue
                        if dist_pt_seg(sx_, sy_, gx[i], gy[i], gx[j], gy[j]) <= FAIL_YD or \
                                dist_pt_seg(ax_, ay_, gx[i], gy[i], gx[j], gy[j]) <= FAIL_YD:
                            fail((i, j), cz_)
        # and every edge, in any direction, that crosses the short barrier just in front of the stall
        # (perpendicular to the heading, 0.6 yd ahead, +-FAIL_BARRIER_YD): junction hops and crossing lines through
        # the same spot fail too; edges elsewhere are not touched
        hx_, hy_ = math.cos(math.radians(hd)), math.sin(math.radians(hd))
        bx_, by_ = sx_ + 0.6 * hx_, sy_ + 0.6 * hy_
        p1x, p1y = bx_ - FAIL_BARRIER_YD * hy_, by_ + FAIL_BARRIER_YD * hx_
        p2x, p2y = bx_ + FAIL_BARRIER_YD * hy_, by_ - FAIL_BARRIER_YD * hx_
        for di in (-2, -1, 0, 1, 2):
            for dj in (-2, -1, 0, 1, 2):
                for i in h.get((ci + di, cj + dj), ()):
                    for (j, w) in adj[i]:
                        ehx, ehy = gx[j] - gx[i], gy[j] - gy[i]
                        if ehx * hx_ + ehy * hy_ <= 0:
                            continue    # crossing the barrier the other way: not failed
                        if seg_seg_dist(gx[i], gy[i], gx[j], gy[j], p1x, p1y, p2x, p2y) == 0.0:
                            fail((i, j), cz_ + " barrier")

    def jump_candidate(self, sx, sy, heading):
        """Jump retry geometry for a stall at (sx, sy) yards heading `heading`, or None. Returns dict with the
        stall point, the direction u from the samples round the stall, the 0.4 yd jump point and the recorded
        points ahead (map percent) for JUMP_AFTER_YD+."""
        self.ensure()
        best = None
        for d, i in self.nodes_near(sx, sy, 2.2):
            for (j, w) in self.gadj[i]:
                ek = self.gekind.get((i, j))
                if ek not in ("f", "fx"):
                    continue
                eh = math.degrees(math.atan2(self.gy[j] - self.gy[i], self.gx[j] - self.gx[i])) % 360.0
                if abs((eh - heading + 180.0) % 360.0 - 180.0) > 45.0:
                    continue
                dseg = dist_pt_seg(sx, sy, self.gx[i], self.gy[i], self.gx[j], self.gy[j])
                if dseg <= 1.2 and (best is None or dseg < best[0]):
                    best = (dseg, i, j)
        if best is not None and self.gstep[best[2]] <= DENSE_STEP_YD:
            _, i, j = best
            # dense line ahead for 3+ yd in the recorded direction (node order j, j+1, ...)
            ahead = []
            acc = 0.0
            k = j
            ok = True
            while acc < JUMP_AFTER_YD + 0.5:
                if k + 1 >= len(self.gx) or self.gpoly[k + 1] != self.gpoly[k]:
                    ok = False
                    break
                if self.gstep[k + 1] > DENSE_STEP_YD:
                    ok = False
                    break
                acc += math.hypot(self.gx[k + 1] - self.gx[k], self.gy[k + 1] - self.gy[k])
                ahead.append(self.to_pct(self.gx[k + 1], self.gy[k + 1]))
                k += 1
            if ok:
                a0 = i - 1 if i - 1 >= 0 and self.gpoly[i - 1] == self.gpoly[i] else i
                b0 = min(j + 1, k)
                ux, uy = self.gx[b0] - self.gx[a0], self.gy[b0] - self.gy[a0]
                L = math.hypot(ux, uy) or 1.0
                ux, uy = ux / L, uy / L
                # the stall projected on the recorded line
                ex, ey = self.gx[j] - self.gx[i], self.gy[j] - self.gy[i]
                L2 = ex * ex + ey * ey or 1.0
                t = max(0.0, min(1.0, ((sx - self.gx[i]) * ex + (sy - self.gy[i]) * ey) / L2))
                px, py = self.gx[i] + ex * t, self.gy[i] + ey * t
                return {"swx": px, "swy": py, "ux": ux, "uy": uy, "jwx": px - 0.4 * ux, "jwy": py - 0.4 * uy,
                        "h": math.degrees(math.atan2(uy, ux)) % 360.0, "ahead": [self.to_pct(px, py)] + ahead,
                        "why": "dense recorded edge, step %.1f yd" % self.gstep[j]}
        # going back up a short drop
        for (p0, p1, hd, v, kind) in self.stepdowns:
            if kind != "drop" or self.stepdown_air.get(tuple(v), 0.0) > DROP_UP_JUMP_MS:
                continue
            if abs((heading - hd + 180.0) % 360.0 - 180.0) < 120.0:
                continue
            if math.hypot(sx - p1[0], sy - p1[1]) > 1.8:
                continue
            ux, uy = p0[0] - p1[0], p0[1] - p1[1]
            L = math.hypot(ux, uy) or 1.0
            ux, uy = ux / L, uy / L
            ahead = [self.to_pct(p0[0], p0[1]), self.to_pct(p0[0] + 2.5 * ux, p0[1] + 2.5 * uy)]
            return {"swx": p1[0], "swy": p1[1], "ux": ux, "uy": uy, "jwx": p1[0] - 0.4 * ux,
                    "jwy": p1[1] - 0.4 * uy, "h": math.degrees(math.atan2(uy, ux)) % 360.0, "ahead": ahead,
                    "why": "back up a short drop"}
        return None

    def detour_other_line(self, px, py, heading, back_pt):
        """Another recorded / verified line within 4 yd sideways of P (yards), running within 60 deg of the
        heading and continuing 4+ yd past P. Returns yard points: back point, cross onto that line, along it to
        4 yd past P; or None."""
        self.ensure()
        ux, uy = math.cos(math.radians(heading)), math.sin(math.radians(heading))
        nx, ny = -uy, ux
        best = None
        for d, i in self.nodes_near(px, py, 5.0):
            lat = (self.gx[i] - px) * nx + (self.gy[i] - py) * ny
            al = (self.gx[i] - px) * ux + (self.gy[i] - py) * uy
            if not (1.0 <= abs(lat) <= 4.0 and -4.0 <= al <= -1.0):
                continue
            # follow edges within 60 deg of the heading until 4 yd past P
            chain = [i]
            k = i
            seen = set([i])
            while True:
                if (self.gx[k] - px) * ux + (self.gy[k] - py) * uy >= 4.0:
                    break
                nxt = None
                for (q, w) in self.gadj[k]:
                    if q in seen or self.gekind.get((k, q), "j") == "j":
                        continue
                    eh = math.degrees(math.atan2(self.gy[q] - self.gy[k], self.gx[q] - self.gx[k])) % 360.0
                    if abs((eh - heading + 180.0) % 360.0 - 180.0) <= 60.0:
                        nxt = q
                        break
                if nxt is None:
                    chain = None
                    break
                chain.append(nxt)
                seen.add(nxt)
                k = nxt
                if len(chain) > 40:
                    chain = None
                    break
            if not chain:
                continue
            cross = math.hypot(self.gx[i] - back_pt[0], self.gy[i] - back_pt[1])
            if cross > 4.0:
                continue
            pts = [back_pt] + [(self.gx[q], self.gy[q]) for q in chain]
            # rejoin the blocked line past the place (its node nearest to 4.5 yd past P)
            end = (px + 4.5 * ux, py + 4.5 * uy)
            nn = [(d2, q) for d2, q in self.nodes_near(end[0], end[1], 1.5) if self.gadj[q] and q not in seen]
            if nn:
                pts.append((self.gx[nn[0][1]], self.gy[nn[0][1]]))
            if not self.detour_line_ok(pts):
                continue
            if best is None or cross < best[0]:
                best = (cross, pts)
        return best[1] if best else None

    def detour_sidestep(self, px, py, heading, side, back_pt, offset=2.0, avoid_void=False):
        """Back point, then a path offset `offset` yd to `side` (+1 left of travel / -1 right), parallel to
        the line until 4 yd past P, then back onto the line. Returns (yard points, known cell count) or (None, why)."""
        self.ensure()
        ux, uy = math.cos(math.radians(heading)), math.sin(math.radians(heading))
        nx, ny = -uy * side, ux * side
        o = offset
        pts = [back_pt,
               (back_pt[0] + nx * o, back_pt[1] + ny * o),
               (px + nx * o, py + ny * o),
               (px + 4.0 * ux + nx * o, py + 4.0 * uy + ny * o)]
        end = (px + 4.5 * ux, py + 4.5 * uy)
        nn = [(d, i) for d, i in self.nodes_near(end[0], end[1], 1.5) if self.gadj[i]]
        pts.append((self.gx[nn[0][1]], self.gy[nn[0][1]]) if nn else end)
        if not self.detour_line_ok(pts):
            return None, "BLOCKED / water / closed place on the detour"
        known = 0
        for a, b in zip(pts[1:], pts[2:]):
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            for k in range(int(L / 0.5) + 1):
                t = k * 0.5 / L if L > 0 else 0
                x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                for di, dj, d in disc_offsets(3.0):
                    c = (int(math.floor(x)) + di, int(math.floor(y)) + dj)
                    v = self.cls.get(c)
                    if v == WATER:
                        return None, "water within 3 yd of the detour"
                    if avoid_void and c in getattr(self, "void", ()) and v not in (SEED, VERIFIED):
                        return None, "minimap void within 3 yd of the detour (mode in)"
                for di, dj, d in disc_offsets(5.0):
                    if self.cls.get((int(math.floor(x)) + di, int(math.floor(y)) + dj)) in (SEED, VERIFIED):
                        known += 1
        return pts, known

    def jump_candidate_relaxed(self, sx, sy, heading, before=1.0):
        """After a failed on-the-spot (reflex) jump: any known line edge at the stall in the travel direction
        (seed either way, or the executor's), with 3+ yd of known line beyond (following edges within 60 deg of
        the heading). Jump point `before` yd before the stall."""
        self.ensure()
        best = None
        for d, i in self.nodes_near(sx, sy, 2.2):
            for (j, w) in self.gadj[i]:
                if self.gekind.get((i, j), "j") == "j":
                    continue
                eh = math.degrees(math.atan2(self.gy[j] - self.gy[i], self.gx[j] - self.gx[i])) % 360.0
                if abs((eh - heading + 180.0) % 360.0 - 180.0) > 45.0:
                    continue
                dseg = dist_pt_seg(sx, sy, self.gx[i], self.gy[i], self.gx[j], self.gy[j])
                if dseg <= 1.2 and (best is None or dseg < best[0]):
                    best = (dseg, i, j)
        if best is None:
            return None
        _, i, j = best
        ahead = []
        acc = 0.0
        k = j
        prev = i
        seen = set([i, j])
        while acc < JUMP_AFTER_YD + 0.5:
            nxt = None
            for (q, w) in self.gadj[k]:
                if q in seen:
                    continue
                eh = math.degrees(math.atan2(self.gy[q] - self.gy[k], self.gx[q] - self.gx[k])) % 360.0
                if abs((eh - heading + 180.0) % 360.0 - 180.0) <= 60.0:
                    nxt = q
                    break
            if nxt is None:
                return None
            acc += math.hypot(self.gx[nxt] - self.gx[k], self.gy[nxt] - self.gy[k])
            ahead.append(self.to_pct(self.gx[nxt], self.gy[nxt]))
            seen.add(nxt)
            prev, k = k, nxt
        ux, uy = self.gx[j] - self.gx[i], self.gy[j] - self.gy[i]
        L = math.hypot(ux, uy) or 1.0
        ux, uy = ux / L, uy / L
        ex, ey = self.gx[j] - self.gx[i], self.gy[j] - self.gy[i]
        L2 = ex * ex + ey * ey or 1.0
        t = max(0.0, min(1.0, ((sx - self.gx[i]) * ex + (sy - self.gy[i]) * ey) / L2))
        px, py = self.gx[i] + ex * t, self.gy[i] + ey * t
        return {"swx": px, "swy": py, "ux": ux, "uy": uy, "jwx": px - before * ux, "jwy": py - before * uy,
                "h": math.degrees(math.atan2(uy, ux)) % 360.0, "ahead": [self.to_pct(px, py)] + ahead,
                "why": "known line (%s), after a failed reflex jump" % self.gekind.get((i, j))}

    def _node_dir(self, i, gx, gy, gpoly, n):
        a = i - 1 if i - 1 >= 0 and gpoly[i - 1] == gpoly[i] else i
        b = i + 1 if i + 1 < n and gpoly[i + 1] == gpoly[i] else i
        dx, dy = gx[b] - gx[a], gy[b] - gy[a]
        L = math.hypot(dx, dy)
        if L < 1e-6:
            return 1.0, 0.0
        return dx / L, dy / L

    def _side_clearance(self, gx, gy, gpoly, alive, h, n, closed_cells=None, idx=None, out=None):
        """Per node: smallest side clearance (yd) to water / BLOCKED / HAZARD / closed places / the edge of the
        walked band (farthest known line within 6 yd on that side + 0.5, else 0.5), the nearest water to either
        side, and whether water lies within 12 yd on BOTH sides (a bridge). Round 19: idx = only these nodes, into
        the lists out = (clr, wside, bridge)."""
        cls = self.cls
        if closed_cells is None:
            closed_cells = set()
            for cp in getattr(self, "closed", []):
                self._capsule(closed_cells, cp["b1"][0], cp["b1"][1], cp["b2"][0], cp["b2"][1], 0.6)
        if out is None:
            clr = [SIDE_OK_YD] * n
            wside = [99.0] * n
            bridge = [False] * n
        else:
            clr, wside, bridge = out
        for i in (range(n) if idx is None else idx):
            if not alive[i]:
                continue
            ux, uy = self._node_dir(i, gx, gy, gpoly, n)
            nx_, ny_ = -uy, ux
            sides = []
            water_both = 0
            ws_ = 99.0
            for sd in (1.0, -1.0):
                lim = None
                wat = None
                band = 0.0
                for st_ in range(1, 49):
                    lat = st_ * 0.25
                    px, py = gx[i] + nx_ * sd * lat, gy[i] + ny_ * sd * lat
                    c = (int(math.floor(px)), int(math.floor(py)))
                    v = cls.get(c)
                    if v == WATER and wat is None:
                        wat = lat
                    if lim is None and (v in (WATER, BLOCKED, HAZARD) or c in closed_cells) and lat <= 8.0:
                        lim = lat
                    if lat <= 6.0 and st_ % 2 == 0:
                        for j in h.get(c, ()):
                            if j != i and gpoly[j] != gpoly[i]:
                                la = (gx[j] - gx[i]) * nx_ * sd + (gy[j] - gy[i]) * ny_ * sd
                                if 0.3 < la <= 6.0:
                                    band = max(band, la)
                    if wat is not None and (lim is not None or lat > 8.0):
                        break
                edge = band + 0.5
                sides.append(min(edge, lim if lim is not None else 99.0))
                if wat is not None:
                    ws_ = min(ws_, wat)
                    if wat <= 12.0:
                        water_both += 1
            wside[i] = ws_
            clr[i] = min(sides)
            bridge[i] = water_both == 2
        return clr, wside, bridge

    def route_side_stats(self, points):
        """For a route (map-percent points): side_min (yd), yards with clearance below 1 yd, yards within 3 yd of
        water, yards with no minimap observation within COVER_YD (water unknown), using the nearest graph node."""
        self.ensure()
        smin = None
        lt1 = near_w = unk = 0.0
        for a, b in zip(points, points[1:]):
            ax, ay = self.to_yd(a["x"], a["y"])
            bx, by = self.to_yd(b["x"], b["y"])
            L = math.hypot(bx - ax, by - ay)
            k = max(1, int(L / 0.5))
            for q in range(k):
                t = (q + 0.5) / k
                x, y = ax + (bx - ax) * t, ay + (by - ay) * t
                nn = self.nodes_near(x, y, 1.0)
                if nn:
                    i = nn[0][1]
                    c = self.gclr[i]
                    smin = c if smin is None else min(smin, c)
                    if c < 1.0:
                        lt1 += L / k
                    if self.gwside[i] <= 3.0:
                        near_w += L / k
                if self.uncovered([self.to_pct(x, y)]) is not None:
                    unk += L / k
        return {"side_min": smin, "yd_clear_lt1": lt1, "yd_near_water": near_w, "yd_water_unknown": unk}

    def edge_step_near(self, wx, wy, heading=None, r=1.2):
        """Raw sample step (yd) of the recorded line edge nearest to (wx, wy) yards (direction within 45 deg of
        heading when given), or None."""
        self.ensure()
        best = None
        for d, i in self.nodes_near(wx, wy, r + 1.0):
            for (j, w) in self.gadj[i]:
                if self.gpoly[j] != self.gpoly[i] or abs(j - i) != 1:
                    continue
                if heading is not None:
                    eh = math.degrees(math.atan2(self.gy[j] - self.gy[i], self.gx[j] - self.gx[i])) % 360.0
                    dd = abs((eh - heading + 180.0) % 360.0 - 180.0)
                    if min(dd, 180.0 - dd) > 45.0:
                        continue
                dseg = dist_pt_seg(wx, wy, self.gx[i], self.gy[i], self.gx[j], self.gy[j])
                if dseg <= r and (best is None or dseg < best[0]):
                    best = (dseg, self.gstep[max(i, j)])
        return None if best is None else best[1]

    # -- last on-graph position (for retracing after leaving the graph) ---------------------------------------
    ON_GRAPH_YD = 0.5

    def usable_node_near(self, x, y, r=3.0):
        """(distance yd, node) of the nearest graph node with edges within r yd of (x, y) map percent, or
        (None, None)."""
        self.ensure()
        wx, wy = self.to_yd(x, y)
        for d, i in self.nodes_near(wx, wy, r):
            if self.gadj[i]:
                return d, i
        return None, None

    def nearest_ground(self, x, y, verified_only=False, rmax=60.0):
        """Round 42 (T29(1) P3): (distance yd, (x, y) map percent) of the nearest graph node with edges (verified ground
        only with verified_only) within rmax yd of (x, y) map percent, or (None, None)."""
        self.ensure()
        wx, wy = self.to_yd(x, y)
        for r in (10.0, 30.0, float(rmax)):
            if r > rmax:
                continue
            for d, i in self.nodes_near(wx, wy, r, verified_only):
                if self.gadj[i]:
                    return d, self.to_pct(self.gx[i], self.gy[i])
        return None, None

    def last_track(self):
        try:
            with open(self.path("last_track.json"), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def update_last_track(self, pts, src, append=False, use_graph=True):
        """pts: positions (map percent) the character went through, in order (clean CSV rows, or the end of a
        backoff). Keeps the last position within ON_GRAPH_YD of a usable graph node and the track after it,
        so a later run can go back the way the character came. Uses the graph as it was before these points
        were ingested. Round 35: use_graph False (with append) only appends the points to the track (no graph
        query, so no map build)."""
        st = self.last_track() if append else {}
        on = st.get("on_graph")
        after = list(st.get("after", [])) if append else []
        for (x, y) in pts:
            d, _i = self.usable_node_near(x, y, 1.0) if use_graph else (None, None)
            if d is not None and d <= self.ON_GRAPH_YD:
                on = [x, y]
                after = []
            elif not after or self.yd_dist(after[-1][0], after[-1][1], x, y) >= 0.4:
                after.append([x, y])
        st = {"t": stamp(), "src": src, "on_graph": on, "after": after}
        with open(self.path("last_track.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(st, f)
        return st

    def on_edge_before_stall(self, rows, stall, back_yd=1.5, tol=ON_GRAPH_YD):
        """True when the character was on one recorded line for the last back_yd before the stall: every CSV
        position in that stretch within tol yd of the line (the polyline of graph nodes round the edge nearest
        to the stall)."""
        self.ensure()
        if not rows:
            return False
        sx, sy = self.to_yd(stall[0], stall[1])
        near = [i for d, i in self.nodes_near(sx, sy, 2.0) if self.gadj[i]]
        if not near:
            return False
        # candidate polylines: the lines of the nodes near the stall, a few nodes either side
        segs = []
        for i in near:
            pid = self.gpoly[i]
            for k in range(max(0, i - 4), min(len(self.gx) - 1, i + 3)):
                if self.gpoly[k] == pid and self.gpoly[k + 1] == pid:
                    segs.append((self.gx[k], self.gy[k], self.gx[k + 1], self.gy[k + 1], pid))
        stretch = []
        acc = 0.0
        prev = None
        for r in reversed(rows):
            wx, wy = self.to_yd(r["x"], r["y"])
            if prev is not None:
                acc += math.hypot(wx - prev[0], wy - prev[1])
            stretch.append((wx, wy))
            prev = (wx, wy)
            if acc >= back_yd:
                break
        if acc < back_yd * 0.5:
            return False
        for pid in set(sg[4] for sg in segs):
            mine = [sg for sg in segs if sg[4] == pid]
            if all(min(dist_pt_seg(px, py, a, b, c, d) for (a, b, c, d, _p) in mine) <= tol for (px, py) in stretch):
                return True
        return False

    def bearing_to(self, a, b):
        """Heading (0 east, 90 south) from a to b, map percent, in yards."""
        ax, ay = self.to_yd(*a)
        bx, by = self.to_yd(*b)
        return math.degrees(math.atan2(by - ay, bx - ax)) % 360.0

    def nodes_near(self, wx, wy, r, verified_only=False):
        """[(d, node)] within r yd of (wx, wy) (yards), nearest first."""
        out = []
        ci, cj = int(math.floor(wx)), int(math.floor(wy))
        k = int(math.ceil(r))
        for di in range(-k, k + 1):
            for dj in range(-k, k + 1):
                for i in self.ghash.get((ci + di, cj + dj), ()):
                    if verified_only and not self.gcov[i]:
                        continue
                    d = math.hypot(self.gx[i] - wx, self.gy[i] - wy)
                    if d <= r:
                        out.append((d, i))
        out.sort()
        return out

    def _pp_bboxes(self, ep):
        """Round 25: bounding boxes (yards) of the executor polylines ep (exec_polys), kept per list object; the last
        polyline may have grown since (walked.tsv is append-only), so its box is computed again."""
        c = self.__dict__.get("_ppbb")
        if c is None or c[0] is not ep:
            c = (ep, [])
            self._ppbb = c
        bb = c[1]
        if bb:
            del bb[-1]
        for k in range(len(bb), len(ep)):
            pl = ep[k]
            if not pl:
                bb.append(None)
                continue
            xs = [q[0] for q in pl]
            ys = [q[1] for q in pl]
            bb.append((min(xs), min(ys), max(xs), max(ys)))
        return bb

    def proven_passes(self, wx, wy, heading, r=PROVEN_R_YD, deg=PROVEN_DEG, past=PROVEN_PAST_YD, before_t=None):
        """Round 25: the executor's clean passes (walked.tsv polylines as the planner reads them) that crossed the line
        through (wx, wy) (yards) square to `heading` within r yd of the point, running within deg of the heading, and
        went on at least `past` yd beyond it (before_t: crossings earlier than this epoch only). One entry per leg
        (crossings within PROVEN_SAME_LEG_S of each other are one walk): {lat: yd, + = right of the travel direction;
        t: time of the crossing; k: polyline index; j: index of the polyline point after the crossing; x, y: the
        crossing (yards)}, sorted by lat."""
        self.ensure()
        ep = getattr(self, "exec_polys", None) or []
        bb = self._pp_bboxes(ep)
        dx, dy = math.cos(math.radians(heading)), math.sin(math.radians(heading))
        rx, ry = -dy, dx
        cosd = math.cos(math.radians(deg))
        found = []
        for k, pl in enumerate(ep):
            b = bb[k]
            if b is None or wx < b[0] - r or wx > b[2] + r or wy < b[1] - r or wy > b[3] + r:
                continue
            for j in range(1, len(pl)):
                ax, ay = pl[j - 1][0], pl[j - 1][1]
                bx, by = pl[j][0], pl[j][1]
                sa = (ax - wx) * dx + (ay - wy) * dy
                sb = (bx - wx) * dx + (by - wy) * dy
                if sa > 0.0 or sb <= 0.0:
                    continue
                L = math.hypot(bx - ax, by - ay)
                if L < 1e-6 or ((bx - ax) * dx + (by - ay) * dy) / L < cosd:
                    continue
                f = sa / (sa - sb)
                cx, cy = ax + (bx - ax) * f, ay + (by - ay) * f
                lat = (cx - wx) * rx + (cy - wy) * ry
                if abs(lat) > r:
                    continue
                if max((q[0] - wx) * dx + (q[1] - wy) * dy for q in pl[j:]) < past:
                    continue
                tc = pl[j - 1][3] + (pl[j][3] - pl[j - 1][3]) * f
                if before_t is not None and tc >= before_t:
                    continue
                found.append({"lat": lat, "t": tc, "k": k, "j": j, "x": cx, "y": cy})
        found.sort(key=lambda e: e["t"])
        out = []
        for e in found:
            if out and e["t"] - out[-1]["t"] <= PROVEN_SAME_LEG_S:
                continue
            out.append(e)
        out.sort(key=lambda e: e["lat"])
        return out

    @staticmethod
    def proven_median(passes):
        """Round 25: (median lateral offset, the pass nearest to it) of proven_passes entries, or (None, None)."""
        if not passes:
            return None, None
        lats = sorted(e["lat"] for e in passes)
        n = len(lats)
        med = lats[n // 2] if n % 2 else 0.5 * (lats[n // 2 - 1] + lats[n // 2])
        mid = min(passes, key=lambda e: (abs(e["lat"] - med), e["t"]))
        return med, mid

    def proven_track(self, e, before=6.0, after=6.0):
        """Round 25: the stored track of the pass e (proven_passes entry) from `before` yd before its crossing to
        `after` yd after it, measured along the track: ([(wx, wy), ...], the pace while moving in yd/s or None)."""
        pl = self.exec_polys[e["k"]]
        j = e["j"]
        back = [(e["x"], e["y"], None)]
        acc = 0.0
        prev = (e["x"], e["y"])
        for q in range(j - 1, -1, -1):
            d = math.hypot(pl[q][0] - prev[0], pl[q][1] - prev[1])
            if acc + d > before:
                f = (before - acc) / d if d > 1e-9 else 0.0
                back.append((prev[0] + (pl[q][0] - prev[0]) * f, prev[1] + (pl[q][1] - prev[1]) * f, None))
                break
            acc += d
            back.append((pl[q][0], pl[q][1], pl[q][3]))
            prev = (pl[q][0], pl[q][1])
        fwd = []
        acc = 0.0
        prev = (e["x"], e["y"])
        for q in range(j, len(pl)):
            d = math.hypot(pl[q][0] - prev[0], pl[q][1] - prev[1])
            if acc + d > after:
                f = (after - acc) / d if d > 1e-9 else 0.0
                fwd.append((prev[0] + (pl[q][0] - prev[0]) * f, prev[1] + (pl[q][1] - prev[1]) * f, None))
                break
            acc += d
            fwd.append((pl[q][0], pl[q][1], pl[q][3]))
            prev = (pl[q][0], pl[q][1])
        pts = list(reversed(back)) + fwd
        # the pace while moving: the median speed of the sample steps that moved (stops do not make a run a walk)
        timed = [p for p in pts if p[2] is not None]
        sp = []
        for a, b in zip(timed, timed[1:]):
            d = math.hypot(b[0] - a[0], b[1] - a[1])
            if b[2] - a[2] > 1e-3 and d > 0.02:
                sp.append(d / (b[2] - a[2]))
        sp.sort()
        pace = sp[len(sp) // 2] if sp else None
        return [(p[0], p[1]) for p in pts], pace

    def reachable_nodes(self, start, r=3.0):
        """Graph nodes reachable on known ground from start (x, y map percent)."""
        self.ensure()
        sx, sy = self.to_yd(*start)
        near = self.nodes_near(sx, sy, r)
        if not near:
            return set()
        # round 24: kept per start node until the next graph build (a frozenset: callers only test membership)
        rm = self.__dict__.get("_reach_memo")
        if rm is None or rm[0] is not self.gx:
            rm = self._reach_memo = (self.gx, {})
        hit = rm[1].get(near[0][1])
        if hit is not None:
            return hit
        seen = set([near[0][1]])
        st = [near[0][1]]
        while st:
            i = st.pop()
            for (j, w) in self.gadj[i]:
                if j not in seen:
                    seen.add(j)
                    st.append(j)
        seen = frozenset(seen)
        rm[1][near[0][1]] = seen
        return seen

    def _fp_reach_subset(self, start, nodes):
        """fast_plan: the nodes of `nodes` that lie in reachable_nodes(start) (default r), without walking the whole
        piece of graph when every one of them is met earlier: the same start node, the same edges (gadj, no filter),
        a walk nearest-to-the-nodes first that stops when all are met. A walk that ends without meeting all of them
        has seen the whole set reachable_nodes builds: it is kept in reachable_nodes' memo as reachable_nodes would
        keep it."""
        self.ensure()
        sx, sy = self.to_yd(*start)
        near = self.nodes_near(sx, sy, 3.0)
        if not near:
            return set()
        want = set(nodes)
        if not want:
            return set()
        rm = self.__dict__.get("_reach_memo")
        if rm is None or rm[0] is not self.gx:
            rm = self._reach_memo = (self.gx, {})
        s0 = near[0][1]
        hit = rm[1].get(s0)
        if hit is not None:
            return set(q for q in want if q in hit)
        gx, gy, adj = self.gx, self.gy, self.gadj
        cx = sum(gx[q] for q in want) / float(len(want))
        cy = sum(gy[q] for q in want) / float(len(want))
        got = set()
        seen = set([s0])
        if s0 in want:
            got.add(s0)
        heap = [(math.hypot(gx[s0] - cx, gy[s0] - cy), s0)]
        pop, push, hyp = heapq.heappop, heapq.heappush, math.hypot
        while heap and len(got) < len(want):
            _h, i = pop(heap)
            for (j, _w) in adj[i]:
                if j not in seen:
                    seen.add(j)
                    if j in want:
                        got.add(j)
                    push(heap, (hyp(gx[j] - cx, gy[j] - cy), j))
        if not heap and len(got) < len(want):
            rm[1][s0] = frozenset(seen)
        return got

    # -- level-ambiguous places (NAV2_SPEC section 9) ----------------------------------------------------------
    def _level_adj(self):
        """Undirected adjacency with plane lengths: line edges, junctions and the planner's bridge transfers
        (<= XFER_MAX_YD), including edges that failed only for travel."""
        if getattr(self, "_ladj", None) is not None:
            return self._ladj
        base = getattr(self, "gadj_all", None) or self.gadj
        n = len(self.gx)
        lad = [dict() for _ in range(n)]
        gx, gy = self.gx, self.gy
        for i in range(n):
            for (j, _w) in base[i]:
                L = math.hypot(gx[j] - gx[i], gy[j] - gy[i])
                lad[i][j] = L
                lad[j][i] = L
        # side-by-side passes over one surface (tuned 2026-11-15 on map 1453: the road to the city gate has
        # the user's line and the executor's track 1.2-1.5 yd apart, never within JOIN_YD): a sideways hop of at
        # most LEVEL_SIDE_YD between two lines running within LEVEL_SIDE_DEG of each other, over known cells
        # only, counts as a connection for this test (never for the planner)
        cls = self.cls
        h = self.ghash
        nside = 0
        gz = getattr(self, "gzone", None) or [False] * n
        for i in range(n):
            if not lad[i] or gz[i]:
                continue    # round 16: no side hop with an end inside a levels zone
            ui, vi = self._node_dir(i, gx, gy, self.gpoly, n)
            ci, cj = int(math.floor(gx[i])), int(math.floor(gy[i]))
            best = {}
            for di in (-2, -1, 0, 1, 2):
                for dj in (-2, -1, 0, 1, 2):
                    for j in h.get((ci + di, cj + dj), ()):
                        if j <= i or self.gpoly[j] == self.gpoly[i] or not lad[j] or j in lad[i] or gz[j]:
                            continue
                        L = math.hypot(gx[j] - gx[i], gy[j] - gy[i])
                        if L > LEVEL_SIDE_YD:
                            continue
                        b = best.get(self.gpoly[j])
                        if b is None or L < b[0]:
                            best[self.gpoly[j]] = (L, j)
            for L, j in best.values():
                uj, vj = self._node_dir(j, gx, gy, self.gpoly, n)
                if abs(ui * uj + vi * vj) < math.cos(math.radians(LEVEL_SIDE_DEG)):
                    continue
                ok = True
                k_ = max(1, int(L / 0.25))
                for q in range(k_ + 1):
                    c = (int(math.floor(gx[i] + (gx[j] - gx[i]) * q / k_)),
                         int(math.floor(gy[i] + (gy[j] - gy[i]) * q / k_)))
                    if cls.get(c, UNKNOWN) not in (SEED, VERIFIED):
                        ok = False
                        break
                if ok:
                    lad[i][j] = L
                    lad[j][i] = L
                    nside += 1
        self.level_side_hops = nside
        self._ladj = [list(d.items()) for d in lad]
        return self._ladj

    def _lad_row(self, i):
        """Round 19: row i of _level_adj() (the same neighbours and lengths, in another order), computed for this node
        only and kept until the next build. The level test reads a few thousand rows round one place; building all
        rows took 2.7 s after every build (twice in the stall search of 2026-11-17 14:58). Exact because a side hop
        joins only nodes that have edges of their own (a node without edges is skipped as the hop's start and refused
        as its end in _level_adj), so every hop is decided by the nodes and cells within 2 yd of its start."""
        memo = self.__dict__.get("_lad_memo")
        if memo is None or memo[0] is not self.gx:
            base_ = getattr(self, "gadj_all", None) or self.gadj
            into = {}
            for (a_, b_) in [(q["tail"], q["head"]) for q in getattr(self, "gportals", [])]:
                into.setdefault(b_, set()).add(a_)     # portal edges are the only one-way lists of gadj_all
            memo = self._lad_memo = (self.gx, {}, {}, base_, into)
        rows, hops = memo[1], memo[2]
        r = rows.get(i)
        if r is not None:
            return r
        gx, gy, h, gpoly = self.gx, self.gy, self.ghash, self.gpoly
        base_, into = memo[3], memo[4]

        def base(k):
            s_ = set(j for (j, _w) in base_[k])
            s_.update(into.get(k, ()))
            return s_

        def has(k):
            # round 24: base(k) is not empty (without building the set)
            return bool(base_[k]) or k in into
        d = {}
        for j in base(i):
            d[j] = math.hypot(gx[j] - gx[i], gy[j] - gy[i])
        ci, cj = int(math.floor(gx[i])), int(math.floor(gy[i]))
        for di in (-2, -1, 0, 1, 2):
            for dj in (-2, -1, 0, 1, 2):
                for k in h.get((ci + di, cj + dj), ()):
                    if k > i:
                        continue
                    hk = hops.get(k)
                    if hk is None:
                        hk = hops[k] = self._lad_hops(k, base, has)
                    for (j, L) in hk:
                        if k == i:
                            d[j] = L
                        elif j == i:
                            d[k] = L
        r = rows[i] = list(d.items())
        return r

    def _lad_carry(self, old_memo, old_cls, dn, dh, ogx, ogy, n_old):
        """Round 24: after an incremental graph build, the level-test rows (_lad_row) and side hops (_lad_hops) of the
        build before are kept for the nodes whose inputs did not change (before: all rows were computed again for the
        next target, 2-3 s of standing after every leg). What a row / hop list reads:
          hops[k]: base(k) (gadj_all[k] and the portal tails into k), gzone / gpoly / position of k and of k-1, k+1
            (the direction), and of every node in the 5 x 5 cells round k (the candidates j: their base(j), gzone,
            gpoly, position, direction), and the SEED / VERIFIED test of the cells on the hop (inside those cells);
          rows[i]: base(i) with the positions of its neighbours, and hops[k] of the nodes k in the 5 x 5 cells round i.
        Changed: dn = the nodes whose list was rebuilt (redo), every node from the last unchanged index - 1 on (the
        node arrays differ from there; the -1 for the direction of the last kept node), the ends of old and new portal
        edges; dirty cells X = the hash cells whose node lists changed (dh), the cells whose SEED / VERIFIED test
        changed (old_cls -> self.cls), the old and new cells of every node in dn. A hop list is kept when k is not in
        dn and no dirty cell lies within 2 cells of k; a row when i is not in dn, no dirty cell lies within 4 cells
        (its hop lists' cells), and no node it names is in dn. Kept entries are the lists computed before (the same
        lists a new computation gives); the test compares against rows computed afresh (tests group 24)."""
        t0_ = time.time()
        gx, gy, cls = self.gx, self.gy, self.cls
        n = len(gx)
        sv = (SEED, VERIFIED)
        X = set(dh)
        if old_cls is not cls:
            for c, v in cls.items():
                if (v in sv) != (old_cls.get(c) in sv):
                    X.add(c)
            for c, v in old_cls.items():
                if v in sv and c not in cls:
                    X.add(c)
        for k in dn:
            if k < n_old:
                X.add((int(math.floor(ogx[k])), int(math.floor(ogy[k]))))
            if k < n:
                X.add((int(math.floor(gx[k])), int(math.floor(gy[k]))))
        x2 = set()
        for (ci, cj) in X:
            for di in (-2, -1, 0, 1, 2):
                for dj in (-2, -1, 0, 1, 2):
                    x2.add((ci + di, cj + dj))
        x4 = set()
        for (ci, cj) in x2:
            for di in (-2, -1, 0, 1, 2):
                for dj in (-2, -1, 0, 1, 2):
                    x4.add((ci + di, cj + dj))
        orows, ohops = old_memo[1], old_memo[2]
        rows, hops = {}, {}
        for k, hk in ohops.items():
            if k in dn or k >= n or (int(math.floor(gx[k])), int(math.floor(gy[k]))) in x2:
                continue
            if any(j in dn for (j, _L) in hk):
                continue
            hops[k] = hk
        for i, r in orows.items():
            if i in dn or i >= n or (int(math.floor(gx[i])), int(math.floor(gy[i]))) in x4:
                continue
            if any(j in dn for (j, _L) in r):
                continue
            rows[i] = r
        base_ = getattr(self, "gadj_all", None) or self.gadj
        into = {}
        for (a_, b_) in [(q["tail"], q["head"]) for q in getattr(self, "gportals", [])]:
            into.setdefault(b_, set()).add(a_)
        self._lad_memo = (gx, rows, hops, base_, into)
        self.lad_carried = {"rows": len(rows), "rows_before": len(orows), "hops": len(hops),
                            "hops_before": len(ohops), "dirty_cells": len(X), "changed_nodes": len(dn),
                            "ms": int((time.time() - t0_) * 1000)}
        return self.lad_carried

    def _lad_hops(self, i, base, has=None):
        """Round 19: the side hops _level_adj() adds while it stands at node i (to nodes j > i): [(j, L)]. Round 24:
        has(j) = base(j) is not empty (the same test without building the set)."""
        n = len(self.gx)
        gx, gy, h, gpoly = self.gx, self.gy, self.ghash, self.gpoly
        gz = getattr(self, "gzone", None) or [False] * n
        if has is None:
            def has(k):
                return bool(base(k))
        bi = base(i)
        if not bi or gz[i]:
            return []
        ui, vi = self._node_dir(i, gx, gy, gpoly, n)
        ci, cj = int(math.floor(gx[i])), int(math.floor(gy[i]))
        best = {}
        for di in (-2, -1, 0, 1, 2):
            for dj in (-2, -1, 0, 1, 2):
                for j in h.get((ci + di, cj + dj), ()):
                    if j <= i or gpoly[j] == gpoly[i] or j in bi or gz[j] or not has(j):
                        continue
                    L = math.hypot(gx[j] - gx[i], gy[j] - gy[i])
                    if L > LEVEL_SIDE_YD:
                        continue
                    b = best.get(gpoly[j])
                    if b is None or L < b[0]:
                        best[gpoly[j]] = (L, j)
        out = []
        cls = self.cls
        for L, j in best.values():
            uj, vj = self._node_dir(j, gx, gy, gpoly, n)
            if abs(ui * uj + vi * vj) < math.cos(math.radians(LEVEL_SIDE_DEG)):
                continue
            ok = True
            k_ = max(1, int(L / 0.25))
            for q in range(k_ + 1):
                c = (int(math.floor(gx[i] + (gx[j] - gx[i]) * q / k_)),
                     int(math.floor(gy[i] + (gy[j] - gy[i]) * q / k_)))
                if cls.get(c, UNKNOWN) not in (SEED, VERIFIED):
                    ok = False
                    break
            if ok:
                out.append((j, L))
        return out

    def graph_dist_from(self, sources, limit):
        """Shortest path lengths (yd, along known ground in either direction) from sources {node: start yd},
        up to `limit`. Returns {node: yd}. Round 19: rows of the level adjacency only as the search reaches them
        (_lad_row; the distances do not depend on the order of a row)."""
        lad_row = self._lad_row
        dist = dict(sources)
        heap = [(d, i) for i, d in sources.items()]
        heapq.heapify(heap)
        done = set()
        for i in sources:
            lad_row(i)      # round 24: the row memo of this graph exists from here on: its rows are read directly
            break
        rows = self._lad_memo[1] if sources else {}
        pop, push, dget = heapq.heappop, heapq.heappush, dist.get
        while heap:
            d, i = pop(heap)
            if i in done or d > dget(i, 1e18):
                continue
            done.add(i)
            r = rows.get(i)
            if r is None:
                r = lad_row(i)
            for (j, L) in r:
                nd = d + L
                if nd <= limit and nd < dget(j, 1e18):
                    dist[j] = nd
                    push(heap, (nd, j))
        return dist

    def graph_dist_to(self, source, targets, limit):
        """Round 20: {target: yd} for the targets whose shortest path from node source over the level adjacency (the
        graph graph_dist_from searches) is at most limit; the others are left out. The same values graph_dist_from
        ({source: 0}, limit) gives for those nodes: one A* search per target with the plane distance to the target as
        the estimate (every row length is the plane distance between its two nodes, so the estimate never exceeds the
        rest of a path and never drops by more than a row's length: a node's length is final when it is taken from the
        heap). It reads only the rows near the way to each target instead of every row within limit (README: 8 s of
        standing before every target)."""
        if fast_plan_on(self):
            return self._fp_graph_dist_to(source, targets, limit)
        lad_row = self._lad_row
        gx, gy = self.gx, self.gy
        out = {}
        for tg in targets:
            if tg in out:
                continue
            if tg == source:
                out[tg] = 0.0
                continue
            tx, ty = gx[tg], gy[tg]
            dist = {source: 0.0}
            heap = [(math.hypot(gx[source] - tx, gy[source] - ty), 0.0, source)]
            done = set()
            while heap:
                f, d, i = heapq.heappop(heap)
                if i in done or d > dist.get(i, 1e18):
                    continue
                if f > limit + 1e-9:
                    break
                if i == tg:
                    out[tg] = d
                    break
                done.add(i)
                for (j, L) in lad_row(i):
                    nd = d + L
                    if nd <= limit and nd < dist.get(j, 1e18):
                        dist[j] = nd
                        heapq.heappush(heap, (nd + math.hypot(gx[j] - tx, gy[j] - ty), nd, j))
        return out

    def _fp_graph_dist_to(self, source, targets, limit):
        """fast_plan: graph_dist_to with the rows read from the row memo directly (as graph_dist_from does: _lad_row
        is called for a node whose row is not there yet) and the heap functions bound locally; the same searches, the
        same heap entries in the same order, the same values."""
        lad_row = self._lad_row
        gx, gy = self.gx, self.gy
        out = {}
        if not targets:
            return out
        lad_row(source)     # the row memo of this graph exists from here on
        rows = self._lad_memo[1]
        pop, push, hyp = heapq.heappop, heapq.heappush, math.hypot
        lim_f = limit + 1e-9
        for tg in targets:
            if tg in out:
                continue
            if tg == source:
                out[tg] = 0.0
                continue
            tx, ty = gx[tg], gy[tg]
            dist = {source: 0.0}
            dget = dist.get
            heap = [(hyp(gx[source] - tx, gy[source] - ty), 0.0, source)]
            done = set()
            while heap:
                f, d, i = pop(heap)
                if i in done or d > dget(i, 1e18):
                    continue
                if f > lim_f:
                    break
                if i == tg:
                    out[tg] = d
                    break
                done.add(i)
                r = rows.get(i)
                if r is None:
                    r = lad_row(i)
                for (j, L) in r:
                    nd = d + L
                    if nd <= limit and nd < dget(j, 1e18):
                        dist[j] = nd
                        push(heap, (nd + hyp(gx[j] - tx, gy[j] - ty), nd, j))
        return out

    def level_radius(self, x, y, listed=None):
        """Default radius of the level test: max(LEVEL_R_MIN, plane distance to the listed position + 3)."""
        r = LEVEL_R_MIN
        if listed is not None:
            r = max(r, self.yd_dist(x, y, listed[0], listed[1]) + 3.0)
        return r

    def level_check(self, x, y, r=None, listed=None):
        """Is the known ground at (x, y) map percent level-ambiguous? Within r yd in the plane (default
        level_radius) look for nodes of known ground whose shortest path along the graph from the node at
        (x, y) is longer than LEVEL_K x plane distance + LEVEL_ADD yd, or that are not connected at all: there
        may be another floor (the strip has no height) or a wall between. Groups of fewer than
        LEVEL_MIN_NODES such nodes (a scrap of line) are ignored.
        A point inside a nostep shape of nogo.tsv is always ambiguous (nostep = its reason).
        Returns {ambiguous: True | False | None (no known ground within LEVEL_SRC_YD), r, src_yd, far: n,
        far_groups: [(x, y, plane yd, graph yd or None, nodes)], checked: n, nostep: reason or None}."""
        self.ensure()
        if r is None:
            r = self.level_radius(x, y, listed)
        # round 24: the answer is a function of (x, y, r) and the built map (graph, nostep shapes): kept until the next
        # graph build (the driver asks the same question two or three times per stand point)
        lmemo = self.__dict__.get("_lvc_memo")
        if lmemo is None or lmemo[0] is not self.gx:
            lmemo = self._lvc_memo = (self.gx, {})
        lkey = (x, y, r)
        hit = lmemo[1].get(lkey)
        if hit is not None:
            return dict(hit, far_groups=list(hit["far_groups"]))
        out = self._level_check(x, y, r)
        lmemo[1][lkey] = dict(out, far_groups=list(out["far_groups"]))
        return out

    def _level_check(self, x, y, r):
        wx, wy = self.to_yd(x, y)
        out = {"ambiguous": None, "r": r, "src_yd": None, "far": 0, "far_groups": [], "checked": 0, "nostep": None}
        ns = self.in_nostep(x, y)
        if ns is not None:
            out["nostep"] = ns.get("reason") or "nostep shape"
        src = None
        # plain geometry of the user's recorded lines: the source is the nearest node of a recorded line when
        # one lies within LEVEL_SRC_YD + 2 (the character's own detour scraps nearby are not joined to the
        # street and would make it look far along the graph); else the nearest node of any line
        for d, i in self.nodes_near(wx, wy, LEVEL_SRC_YD + 2.0):
            if self.gkind[i] == SEED and (self.gadj[i] or (getattr(self, "gadj_all", None) and self.gadj_all[i])):
                src = (d, i)
                break
        if src is None:
            for d, i in self.nodes_near(wx, wy, LEVEL_SRC_YD):
                if self.gadj[i] or (getattr(self, "gadj_all", None) and self.gadj_all[i]):
                    src = (d, i)
                    break
        if src is None:
            if out["nostep"] is not None:
                out["ambiguous"] = True
            return out
        out["src_yd"] = src[0]
        limit = LEVEL_K * (r + src[0]) + LEVEL_ADD + src[0]
        dist = self.graph_dist_from({src[1]: src[0]}, limit)
        lad_row = self._lad_row
        far = []
        for d, j in self.nodes_near(wx, wy, r):
            if not lad_row(j) or self.gkind[j] != SEED:
                continue    # plain geometry of the user's recorded lines; the executor's own tracks only connect
            out["checked"] += 1
            g = dist.get(j)
            if g is None or g > LEVEL_K * d + LEVEL_ADD:
                far.append((d, j, g))
        # far nodes grouped into connected pieces (each its own possible floor); scraps ignored
        groups = []
        left = set(j for _d, j, _g in far)
        info = dict((j, (d, g)) for d, j, g in far)
        while left:
            j0 = min(left, key=lambda q: info[q][0])
            st = [j0]
            comp = set([j0])
            left.discard(j0)
            while st:
                q = st.pop()
                for (k, _L) in lad_row(q):
                    if k in left:
                        left.discard(k)
                        comp.add(k)
                        st.append(k)
            if len(comp) < LEVEL_MIN_NODES:
                continue
            d0, g0 = info[j0]
            groups.append((self.to_pct(self.gx[j0], self.gy[j0]), d0, g0, len(comp)))
        out["far"] = sum(g[3] for g in groups)
        out["far_groups"] = [(p[0], p[1], d, g, k) for (p, d, g, k) in groups]
        out["ambiguous"] = bool(groups) or out["nostep"] is not None
        return out

    def level_connected(self, ax, ay, bx, by):
        """True when the known ground nearest to the two points (yards) is connected by a path of at most
        LEVEL_K x plane distance + LEVEL_ADD (the level criterion), i.e. a hop between them stays on one piece."""
        self.ensure()
        na = self.nodes_near(ax, ay, LEVEL_SRC_YD)
        nb = self.nodes_near(bx, by, LEVEL_SRC_YD)
        if not na or not nb:
            return False
        d = math.hypot(bx - ax, by - ay)
        lim = LEVEL_K * d + LEVEL_ADD
        dist = self.graph_dist_from({na[0][1]: 0.0}, lim + 1.0)
        g = dist.get(nb[0][1])
        return g is not None and g <= lim

    def level_pieces(self, nodes):
        """Groups nodes (graph node ids) into pieces: two nodes belong to one piece when the path along known
        ground between them is at most LEVEL_K x their plane distance + LEVEL_ADD. Greedy in the given order
        (the first node of each piece is its representative). Returns [[node, ...], ...]."""
        pieces = []
        reps = []      # (node, dist map)
        nodes = list(nodes)
        gx, gy = self.gx, self.gy
        for q, i in enumerate(nodes):
            hit = None
            for k, (rep, dist) in enumerate(reps):
                d = math.hypot(self.gx[i] - self.gx[rep], self.gy[i] - self.gy[rep])
                g = dist.get(i)
                if g is not None and g <= LEVEL_K * d + LEVEL_ADD:
                    hit = k
                    break
            if hit is None:
                # round 24: a representative's lengths are only compared for the nodes after it in the list
                # (g <= LEVEL_K x plane distance + LEVEL_ADD): the search goes as far as the farthest of them needs,
                # at most the old fixed limit (a shortest length within the limit is exact; a longer one fails the
                # test either way)
                need = max([math.hypot(gx[k] - gx[i], gy[k] - gy[i]) for k in nodes[q + 1:]] or [0.0])
                lim = min(LEVEL_K * 20.0 + LEVEL_ADD, LEVEL_K * need + LEVEL_ADD + 1e-6)
                dist = self.graph_dist_from({i: 0.0}, lim)
                reps.append((i, dist))
                pieces.append([i])
            else:
                pieces[hit].append(i)
        return pieces

    # -- planner ---------------------------------------------------------------
    def _passable_fn(self, explore, verified_only):
        cls = self.cls
        wdist = self.wdist
        W, H = self.W, self.H
        allowed = (VERIFIED,) if verified_only else (VERIFIED, SEED)
        noexp = self.noexplore
        closed_cells = set()
        for cp in getattr(self, "closed", []):
            self._capsule(closed_cells, cp["b1"][0], cp["b1"][1], cp["b2"][0], cp["b2"][1], 0.6)

        opn = getattr(self, "open", {})
        nst = getattr(self, "nostep_cells", set())
        avc = getattr(self, "avoid_cells", set())
        fic = getattr(self, "field_cells", set())
        mc = float(getattr(self, "explore_min_clear", EXPLORE_MIN_CLEAR_YD))

        def passable(c):
            v = cls.get(c, UNKNOWN)
            if v in allowed:
                return True
            if v == UNKNOWN and explore:
                # section 11: only ground the minimap showed as connected (OPEN), never UNKNOWN cells; never
                # inside an avoid shape (section 12.3); section 11.4: only WIDE seen ground (seen clearance of at
                # least explore_min_clear_yd), never inside a field
                return opn.get(c, -1.0) >= mc and c not in wdist and c not in noexp and c not in closed_cells and \
                    c not in nst and c not in avc and c not in fic
            return False
        return passable

    def _cost_fn(self, explore):
        cls, kclear, wdist, odist, soft = self.cls, self.kclear, self.wdist, self.odist, self.soft
        appr = self.seed_approach
        opn = getattr(self, "open", {})
        vmean, smean = self.vmean, self.smean

        def cost(c):
            v = cls.get(c, UNKNOWN)
            if v == VERIFIED:
                k = COST_VERIFIED
                if c not in vmean:
                    k += BRUSH_ONLY_K
            elif v == SEED:
                k = COST_SEED if c not in appr else 1.1
                if c not in smean:
                    k += BRUSH_ONLY_K
            else:
                # OPEN ground (section 11): twice known ground plus a clearance cost (keep to the middle)
                cl = opn.get(c, 0.0)
                k = OPEN_COST * COST_VERIFIED + OPEN_CLEAR_K * max(0.0, OPEN_CLEAR_MID - cl) + soft.get(c, 0.0)
            kc = kclear.get(c)
            if kc is not None and kc < 2.0:
                k += MID_K * (2.0 - kc)
            wd = wdist.get(c)
            if wd is not None:
                k += WATER_K * max(0.0, (WATER_BUF - wd) / WATER_BUF)
            od = odist.get(c)
            if od is not None:
                k += OBST_K * max(0.0, OBST_RANGE - od)
            return k
        return cost

    def _snap(self, wx, wy, passable, rmax, line_check=True):
        c0 = self.cell_of_yd(wx, wy)
        if passable(c0):
            return c0, 0.0
        best = None
        for di, dj, _ in disc_offsets(rmax + 1):
            c = (c0[0] + di, c0[1] + dj)
            if not passable(c):
                continue
            d = math.hypot(c[0] + 0.5 - wx, c[1] + 0.5 - wy)
            if d > rmax:
                continue
            if best is not None and d >= best[1]:
                continue
            if line_check and not self._line_free(wx, wy, c[0] + 0.5, c[1] + 0.5):
                continue
            best = (c, d)
        return best if best else (None, None)

    def anchor(self, c):
        m = self.vmean.get(c) or self.smean.get(c)
        if m and m[2] > 0:
            ax, ay = m[0] / m[2], m[1] / m[2]
        else:
            ax, ay = c[0] + 0.5, c[1] + 0.5
        # keep CONTACT_CLEAR yd from wall contacts seen while sliding (the walked line hugged that wall)
        for _ in range(2):
            moved = False
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    for (px, py) in self.contact_idx.get((c[0] + di, c[1] + dj), ()):
                        d = math.hypot(ax - px, ay - py)
                        if 1e-6 < d < CONTACT_CLEAR:
                            nx, ny = px + (ax - px) / d * CONTACT_CLEAR, py + (ay - py) / d * CONTACT_CLEAR
                            if self.cls.get(self.cell_of_yd(nx, ny)) in (SEED, VERIFIED):
                                ax, ay = nx, ny
                                moved = True
            if not moved:
                break
        return (ax, ay)

    def _line_seen(self, ax, ay, bx, by, passable):
        """A hop between known ground and OPEN cells (explore plans): every cell on it known or OPEN (passable)
        and nothing blocked."""
        if not self._line_free(ax, ay, bx, by):
            return False
        L = math.hypot(bx - ax, by - ay)
        n = max(1, int(L / 0.2))
        for k in range(n + 1):
            c = self.cell_of_yd(ax + (bx - ax) * k / float(n), ay + (by - ay) * k / float(n))
            if not passable(c) and self.cls.get(c, UNKNOWN) not in (SEED, VERIFIED):
                return False
        return True

    def _line_free(self, ax, ay, bx, by):
        """No BLOCKED / WATER / HAZARD cell and no water buffer on the segment (yards). The cell of the
        start point is not tested (the character stands there)."""
        L = math.hypot(bx - ax, by - ay)
        n = max(1, int(L / 0.2))
        c0 = self.cell_of_yd(ax, ay)
        for k in range(n + 1):
            t = k / float(n)
            c = self.cell_of_yd(ax + (bx - ax) * t, ay + (by - ay) * t)
            if c == c0:
                continue
            v = self.cls.get(c, UNKNOWN)
            if v >= BLOCKED:
                return False
            if v == UNKNOWN and (c in self.wdist or c in self.noexplore):
                return False
        return True

    def approach_chain(self, x, y, length=20.0):
        """The recorded polyline that ends at a proven standing spot (x, y map percent): nodes of that line
        before the spot, back `length` yd along it (or to its start). Returns (poly id, [node ...]) or None."""
        self.ensure()
        wx, wy = self.to_yd(x, y)
        best = None
        for d, i in self.nodes_near(wx, wy, 1.0):
            pid = self.gpoly[i]
            chain = [i]
            acc = 0.0
            k = i
            while k - 1 >= 0 and self.gpoly[k - 1] == pid and acc < length:
                acc += math.hypot(self.gx[k] - self.gx[k - 1], self.gy[k] - self.gy[k - 1])
                k -= 1
                chain.insert(0, k)
            score = (acc, -d)
            if best is None or score > best[0]:
                best = (score, pid, chain)
        if best is None or len(best[2]) < 2:
            return None
        return best[1], best[2]

    def plan_approach(self, start, spot, length=20.0, **kw):
        """Plan to a proven standing spot so that the route arrives along the spot's own recorded approach for
        the last `length` yd (no junction hop there). P.approach: 'followed', 'not_followed', 'none' or (round 24)
        'skipped': skip_yd given, the start within skip_yd of the spot (plane) and a route on known ground from the
        start to the spot shorter than APPROACH_SKIP_K x the straight distance + APPROACH_SKIP_ADD yd exists: that
        route is taken (2026-11-18 05:22, leg 28: two stand spots 2.6 yd apart in one shop, the spot's recorded
        approach led out of the shop and down the porch stairs, 40 yd)."""
        skip_yd = kw.pop("skip_yd", None)
        self.ensure()
        if self.in_levels(spot[0], spot[1]) is not None:
            # round 16: inside a levels zone the goal snaps to the stretch the proven spot lies on (level_goal) and
            # the route replays the recorded nodes into it: that is the spot's own approach (no chain search by
            # plane distance, which could pick a line on another floor)
            P = self.plan(start, spot, **kw)
            P.approach = "followed" if P.ok else "none"
            return P
        ac = self.approach_chain(spot[0], spot[1], length)
        if ac is None:
            P = self.plan(start, spot, **kw)
            P.approach = "none"
            return P
        pid, chain = ac
        sx, sy = self.to_yd(*start)
        if skip_yd:
            tx_, ty_ = self.to_yd(*spot)
            dd_ = math.hypot(tx_ - sx, ty_ - sy)
            if dd_ <= float(skip_yd):
                kw0 = dict(kw)
                kw0["explore"] = False
                P0 = self.plan(start, spot, **kw0)
                if P0.ok and P0.length < APPROACH_SKIP_K * dd_ + APPROACH_SKIP_ADD:
                    P0.approach = "skipped"
                    P0.notes.append("recorded approach not forced: the spot is %.1f yd away and the route on known "
                                    "ground is %.1f yd (under %.1f x + %.0f yd)" % (
                                        dd_, P0.length, APPROACH_SKIP_K, APPROACH_SKIP_ADD))
                    return P0
        # already on the approach: follow it from there
        on = [k for k, i in enumerate(chain) if math.hypot(self.gx[i] - sx, self.gy[i] - sy) <= 1.0]
        if on:
            P = self.plan(start, spot, only_nodes=set(chain[on[0]:]), **kw)
            if P.ok:
                P.approach = "followed"
                return P
        entry = self.to_pct(self.gx[chain[0]], self.gy[chain[0]])
        kw1 = dict(kw)
        kw1.pop("final_walk", None)
        kw1["goal_snap"] = 0.6
        P1 = self.plan(start, entry, final_walk=False, **kw1)
        P2 = self.plan(entry, spot, only_nodes=set(chain), start_snap=0.6, **kw)
        if P1.ok and P2.ok:
            P = P1
            P.points = P1.points + P2.points[1:]
            P.length = P1.length + P2.length
            P.notes += P2.notes + ["arrives along the spot's recorded approach for %.0f yd" % P2.length]
            P.approach = "followed"
            P.goal_snap = P2.goal_snap
            return P
        P = self.plan(start, spot, **kw)
        P.approach = "not_followed"
        if P.ok:
            P.notes.append("approach_not_followed (entry of the recorded approach not reachable: %s / %s)" % (
                P1.reason or "ok", P2.reason or "ok"))
        return P

    def _reach_key(self, verified_only, av_on):
        return (getattr(self, "_build_gen", 0), id(self.gadj), len(self.gadj), id(self.gcov), bool(verified_only),
                bool(av_on))

    def goal_reach_set(self, goals, verified_only=False, av_on=False):
        """Round 22: the graph nodes from which a node of `goals` can be reached with the known-ground moves of plan
        (explore off): gadj edges, only to covered nodes with verified_only, no edge into an avoid shape with av_on.
        A known-ground search from start nodes S finds a path exactly when S meets this set. A frozenset (a search
        backwards over the reversed edges), kept per build state (_build_gen, the graph lists) and per (verified_only,
        av_on, goal set) for the last REACH_KEEP goal sets; the reversed edges are made once per build state."""
        key = self._reach_key(verified_only, av_on)
        rc = self.__dict__.get("_reach_cache")
        if rc is None or rc["key"][:4] != key[:4]:
            rc = self._reach_cache = {"key": key, "radj": None, "of": {}}
            self.reach_builds = getattr(self, "reach_builds", 0) + 1
        gk = (bool(verified_only), bool(av_on), frozenset(goals))
        hit = rc["of"].get(gk)
        if hit is not None and hit is not _FP_LAZY:
            return hit
        adj, gcov = self.gadj, self.gcov
        if rc["radj"] is None:
            radj = [[] for _ in range(len(adj))]
            for i, a in enumerate(adj):
                for (j, _w) in a:
                    radj[j].append(i)
            rc["radj"] = radj
        radj = rc["radj"]
        avn = getattr(self, "avoid_nodes", set()) if av_on else set()
        avr = getattr(self, "avoid_near", set()) if av_on else set()
        seen = set(q for q in goals if isinstance(q, int))
        st = list(seen)
        while st:
            j = st.pop()
            if verified_only and not gcov[j]:
                continue    # the search never steps onto an uncovered node: nothing reaches the goal through it
            for i in radj[j]:
                if i in seen:
                    continue
                if av_on and (i in avn or j in avn or i in avr or j in avr) and self.edge_in_avoid(i, j):
                    continue
                seen.add(i)
                st.append(i)
        out = frozenset(seen)
        if hit is _FP_LAZY:
            rc["of"][gk] = out      # fast_plan: the key was kept already (same place in the order of the kept sets)
            if "fp_dead" in rc:
                rc["fp_dead"].pop(gk, None)
            return out
        _make_room_for_reach_goal(rc)
        rc["of"][gk] = out
        return out

    def _fp_reach_any(self, goals, starts, verified_only=False, av_on=False, hint=None):
        """fast_plan: any(k in goal_reach_set(goals, verified_only, av_on) for k in starts), without the set. The
        reach set is the closure R = goals (int) + {i: an edge i->j of gadj with j in R, j covered when
        verified_only, and the edge not refused by the avoid test}; a start lies in R exactly when a forward walk from
        it over such edges (each node entered covered when verified_only, through an edge the avoid test passes)
        meets a goal. The walk goes nearest-to-hint first (any order gives the same answer) and stops at the first
        goal. The bookkeeping of the kept sets is the one goal_reach_set does (the same reset of the cache, the same
        reach_builds count, the same key kept in the same place, with _FP_LAZY in place of the set), so every later
        `kept` decision of plan() is the same. A walk that meets no goal leaves the nodes it saw as dead nodes of
        that key (none of them reaches a goal); a later walk does not enter them."""
        key = self._reach_key(verified_only, av_on)
        rc = self.__dict__.get("_reach_cache")
        if rc is None or rc["key"][:4] != key[:4]:
            rc = self._reach_cache = {"key": key, "radj": None, "of": {}}
            self.reach_builds = getattr(self, "reach_builds", 0) + 1
        gk = (bool(verified_only), bool(av_on), frozenset(goals))
        hit = rc["of"].get(gk)
        if hit is not None and hit is not _FP_LAZY:
            return any(k in hit for k in starts)
        if hit is None:
            _make_room_for_reach_goal(rc)
            rc["of"][gk] = _FP_LAZY
        dead = rc.get("fp_dead", {}).get(gk, ())
        gset = set(q for q in goals if isinstance(q, int))
        adj, gcov, gx, gy = self.gadj, self.gcov, self.gx, self.gy
        avn = getattr(self, "avoid_nodes", set()) if av_on else set()
        avr = getattr(self, "avoid_near", set()) if av_on else set()
        hx, hy = hint if hint is not None else (0.0, 0.0)
        seen = set()
        heap = []
        for s in starts:
            if s in gset:
                return True
            if s in seen or s in dead:
                continue
            seen.add(s)
            heap.append((math.hypot(gx[s] - hx, gy[s] - hy), s))
        heapq.heapify(heap)
        pop, push = heapq.heappop, heapq.heappush
        while heap:
            _h, i = pop(heap)
            if i in gset:
                return True
            for (j, _w) in adj[i]:
                if j in seen or j in dead:
                    continue
                if verified_only and not gcov[j]:
                    continue
                if av_on and (i in avn or j in avn or i in avr or j in avr) and self.edge_in_avoid(i, j):
                    continue
                if j in gset:
                    return True
                seen.add(j)
                push(heap, (math.hypot(gx[j] - hx, gy[j] - hy), j))
        if seen:
            if dead:
                dead.update(seen)
            else:
                rc.setdefault("fp_dead", {})[gk] = seen
        return False

    def plan(self, start, goal, explore=False, verified_only=False, goal_snap=3.0, start_snap=3.0,
             max_nodes=600000, final_walk=True, only_poly=None, only_nodes=None, allow_avoid=False, cont=None,
             indoors=None, reach_only=False):
        """start, goal: (x, y) map percent. Known ground is the trajectory graph (routes replay walked lines and
        change line only at junctions); with explore=True, UNKNOWN grid cells are added, entered and left at
        graph nodes. Avoid shapes (section 12.3) are never entered unless allow_avoid (a start inside one is
        refused: plan_leave_avoid first). Round 16: a start inside a levels zone takes its node from `cont` (the
        driver's continuity record: where the previous leg ended or a portal put it) or from an unambiguous
        choice (level_start, `indoors` = the character's INDOORS bit), else the plan fails with reason
        'level_unknown'; a goal inside a zone snaps only to the stretch its stand point lies on (level_goal).
        Inside a zone the route keeps every recorded node (no smoothing); a portal edge ('tp') is kept as its own
        segment and listed in P.portals. Returns Plan.
        Round 22: a known-ground search (explore off, no only_poly / only_nodes, a graph of at most max_nodes nodes)
        asks the reach test (goal_reach_set: the nodes from which the goal can be reached) at once when that set is kept
        for this build state, else after REACH_TEST_AFTER expanded nodes: no start node in it ends the search with the
        reason the exhausted search gives ('no path (search exhausted)'), without searching the rest. reach_only=True:
        the same start and goal selection, then only the reach test (no route: P.ok as a full search would say;
        P.reach_only set)."""
        self.ensure()
        t0 = time.time()
        P = Plan()
        P.explore = explore
        passable = self._passable_fn(explore, verified_only)
        cost = self._cost_fn(explore)
        cls = self.cls
        gx, gy, adj = self.gx, self.gy, self.gadj
        gcov = self.gcov

        def upas(c):
            return explore and cls.get(c, UNKNOWN) == UNKNOWN and passable(c)
        sx, sy = self.to_yd(*start)
        gxx, gyy = self.to_yd(*goal)
        av_on = not allow_avoid and bool(getattr(self, "avoid_near", None))
        avn = getattr(self, "avoid_nodes", set()) if av_on else set()
        if av_on and self.in_avoid(*start) is not None:
            P.reason = "start inside an avoid area (leave it first)"
            return P
        # sources: nearest graph node(s) (only those about as near as the nearest: no snapping through a wall)
        g = {}
        came = {}
        near = self.nodes_near(sx, sy, start_snap, verified_only)
        if only_poly is not None:
            near = [(d, i) for d, i in near if self.gpoly[i] == only_poly]
        if only_nodes is not None:
            near = [(d, i) for d, i in near if i in only_nodes]
        if av_on:
            near = [(d, i) for d, i in near if i not in avn]
        P.portals = []
        gz = getattr(self, "gzone", None) or [False] * len(gx)
        zstart = self.in_levels(*start) if any(gz) else None
        if zstart is not None:
            # round 16 (B.3): inside a levels zone the plane distance says nothing about the floor
            sel, why = self.level_start(sx, sy, cont=cont, indoors=indoors)
            if sel is None:
                P.reason = ("level_unknown: the character is inside the multi-floor place '%s' and the floor it is "
                            "on cannot be told (%s)" % ((zstart.get("reason") or "levels zone")[:60], why))
                P.level_unknown = True
                P.ms = int((time.time() - t0) * 1000)
                return P
            if only_poly is not None:
                sel = [(d, i) for d, i in sel if self.gpoly[i] == only_poly]
            if only_nodes is not None:
                sel = [(d, i) for d, i in sel if i in only_nodes]
            near = sel
            P.notes.append("levels zone: start node from %s" % why)
        if near:
            d0 = near[0][0]
            for d, i in near:
                if d <= d0 + 0.3 and self._line_free(sx, sy, gx[i], gy[i]):
                    g[i] = d * 2.0
                    came[i] = None
        sc = self.cell_of_yd(sx, sy)
        if upas(sc):
            g[sc] = 0.0
            came[sc] = None
        elif explore:
            # the character's own cell can be partly covered by an obstacle (not ground on the minimap): start
            # from a seen-ground cell it touches (centre within 1.2 yd)
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    c = (sc[0] + di, sc[1] + dj)
                    d = math.hypot(c[0] + 0.5 - sx, c[1] + 0.5 - sy)
                    if (di or dj) and d <= 1.2 and upas(c):
                        g[c] = d * 2.0
                        came[c] = None
        if not g:
            P.reason = "start not within %.1f yd of allowed ground" % start_snap
            return P
        P.start_snap = near[0][0] if near else 0.0
        goals = set()
        gnear = self.nodes_near(gxx, gyy, goal_snap, verified_only)
        if only_poly is not None:
            gnear = [(d, i) for d, i in gnear if self.gpoly[i] == only_poly]
        if only_nodes is not None:
            gnear = [(d, i) for d, i in gnear if i in only_nodes]
        gnear_all = gnear
        if av_on:
            gnear = [(d, i) for d, i in gnear if i not in avn]
        zgoal = self.in_levels(*goal) if any(gz) else None
        if zgoal is not None:
            # round 16 (B.4): a stand point inside a levels zone snaps only to the stretch of line it lies on
            # round 46: the proof row's own line decides an ambiguous stand point (level_goal_proof_line, driver config;
            # False = round 16 rule)
            proof_ = self.level_proof_lines(goal[0], goal[1]) if getattr(self, "level_goal_proof_line", True) else None
            gsel, gwhy = self.level_goal(gxx, gyy, min(goal_snap, LEVEL_GOAL_YD), proof=proof_)
            if gsel is None:
                P.reason = "level_unknown_goal: the goal lies inside the multi-floor place '%s' and %s" % (
                    (zgoal.get("reason") or "levels zone")[:60], gwhy)
                P.level_unknown = True
                P.ms = int((time.time() - t0) * 1000)
                return P
            if only_poly is not None:
                gsel = [(d, i) for d, i in gsel if self.gpoly[i] == only_poly]
            if only_nodes is not None:
                gsel = [(d, i) for d, i in gsel if i in only_nodes]
            gnear = gnear_all = gsel
            if "proof line" in gwhy:
                P.notes.append("levels zone: goal %s" % gwhy)
        if gnear:
            d0 = gnear[0][0]
            for d, i in gnear:
                # round 46: the proof stretches were picked per proof line (each within 0.3 yd of its own nearest node)
                if d <= d0 + 0.3 or (zgoal is not None and "proof line" in gwhy):
                    goals.add(i)
        gc = self.cell_of_yd(gxx, gyy)
        if upas(gc):
            goals.add(gc)
        elif explore:
            # the goal cell itself need not be seen ground: any allowed seen cell within goal_snap is a goal (the
            # reachable-nearest test measures to cell centres; 11:28 it found a cell 0.9 yd from the goal and the
            # plan then refused "goal not within 1.5 yd of allowed ground")
            for di, dj, _d in disc_offsets(goal_snap + 1.0):
                c = (gc[0] + di, gc[1] + dj)
                if math.hypot(c[0] + 0.5 - gxx, c[1] + 0.5 - gyy) <= goal_snap and upas(c):
                    goals.add(c)
        if not goals:
            if gnear_all and av_on:
                P.reason = "goal inside an avoid area (avoid_area)"
            else:
                P.reason = "goal not within %.1f yd of allowed ground" % goal_snap
            return P
        # round 22: the reach test; a graph with more nodes than max_nodes could end its search on the node limit
        # first, so it is searched as before
        reach_ok = not explore and only_poly is None and only_nodes is None and len(gx) <= max_nodes
        rkey = None
        if reach_only and not reach_ok:
            raise ValueError("reach_only needs a known-ground plan (explore off, no only_poly / only_nodes)")

        def reach_fails():
            # round 22: True when no start node lies in the goal's reach set (P.reason set as the exhausted search sets
            # it; P.nodes stays the number of nodes searched so far)
            rs_ = self.goal_reach_set(goals, verified_only, av_on)
            P.reach_tested = True
            if any(k in rs_ for k in rkey):
                return False
            P.reason = "no path (search exhausted)"
            P.ms = int((time.time() - t0) * 1000)
            return True
        fp_ = fast_plan_on(self)
        if fp_:
            def reach_fails():
                # fast_plan: the same answer and the same P fields, from _fp_reach_any (no reach set is built)
                ok_ = self._fp_reach_any(goals, rkey, verified_only, av_on, hint=(gxx, gyy))
                P.reach_tested = True
                if ok_:
                    return False
                P.reason = "no path (search exhausted)"
                P.ms = int((time.time() - t0) * 1000)
                return True
        if reach_ok:
            rkey = [k for k in g if isinstance(k, int)]
            rc_ = self.__dict__.get("_reach_cache")
            kept_ = rc_ is not None and rc_["key"][:4] == self._reach_key(verified_only, av_on)[:4] and \
                (bool(verified_only), bool(av_on), frozenset(goals)) in rc_["of"]
            if reach_only or kept_:
                if reach_fails():
                    return P
                if reach_only:
                    P.ok = True
                    P.reach_only = True
                    P.ms = int((time.time() - t0) * 1000)
                    return P
                rkey = None     # tested: the search below needs no second test
        if explore:
            dd = math.hypot(gxx - sx, gyy - sy)
            m_ = max(40.0, 0.6 * dd)
            box = (min(sx, gxx) - m_, min(sy, gyy) - m_, max(sx, gxx) + m_, max(sy, gyy) + m_)
        else:
            box = None

        def pos(k):
            if isinstance(k, int):
                return gx[k], gy[k]
            return k[0] + 0.5, k[1] + 0.5

        def hfun(k):
            x, y = pos(k)
            return math.hypot(x - gxx, y - gyy) * COST_VERIFIED
        pcache = {}

        def pas(c):
            v = pcache.get(c)
            if v is None:
                v = upas(c) and (box is None or (box[0] <= c[0] <= box[2] and box[1] <= c[1] <= box[3]))
                pcache[c] = v
            return v
        nb = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
              (1, 1, 1.41421356), (1, -1, 1.41421356), (-1, 1, 1.41421356), (-1, -1, 1.41421356)]
        leave_offs = disc_offsets(LEAVE_YD + 1.0)
        heap = []
        cnt = 0
        for k, v in g.items():
            cnt += 1
            heapq.heappush(heap, (v + hfun(k), cnt, k))
        closed = set()
        found = None
        if fp_:
            heap = []       # fast_plan: the search is _fp_search (the loop below has nothing to do)
            found = self._fp_search(P, g, came, goals, explore, verified_only, only_poly, only_nodes, av_on, gz,
                                    max_nodes, rkey, reach_fails, gxx, gyy, pas, passable, cost, leave_offs, nb)
            if found is _FP_LAZY:
                return P    # the reach test ended the search (P.reason, P.ms set by reach_fails)
        while heap:
            f, _, k = heapq.heappop(heap)
            if k in closed:
                continue
            if k in goals:
                found = k
                break
            closed.add(k)
            P.nodes += 1
            if P.nodes > max_nodes:
                break
            if rkey is not None and P.nodes >= REACH_TEST_AFTER:
                if reach_fails():
                    return P
                rkey = None
            gk = g[k]
            nxt = []
            if isinstance(k, int):
                for (j, w) in adj[k]:
                    if verified_only and not gcov[j]:
                        continue
                    if only_poly is not None and (self.gpoly[j] != only_poly or abs(j - k) != 1):
                        continue
                    if only_nodes is not None and (j not in only_nodes or abs(j - k) != 1):
                        continue
                    if av_on and self.edge_in_avoid(k, j):
                        continue
                    nxt.append((j, w))
                if explore and not gz[k]:
                    # leave known ground: OPEN cells up to LEAVE_YD away; the hop itself only over known or OPEN
                    # cells (round 6: a hop over unseen cells ran into a wall at 63.3684,75.1876); round 16: never
                    # from a node inside a levels zone
                    ci, cj = int(math.floor(gx[k])), int(math.floor(gy[k]))
                    for di, dj, _d in leave_offs:
                        c = (ci + di, cj + dj)
                        if pas(c):
                            d = math.hypot(c[0] + 0.5 - gx[k], c[1] + 0.5 - gy[k])
                            if d <= LEAVE_YD and self._line_seen(gx[k], gy[k], c[0] + 0.5, c[1] + 0.5, passable):
                                nxt.append((c, d * cost(c)))
            else:
                i, j0 = k
                cc = cost(k)
                for di, dj, w in nb:
                    c = (i + di, j0 + dj)
                    if not pas(c):
                        continue
                    if di and dj and not (pas((i + di, j0)) and pas((i, j0 + dj))):
                        continue
                    nxt.append((c, w * 0.5 * (cc + cost(c))))
                for di, dj, _d in leave_offs:
                    for nd in self.ghash.get((i + di, j0 + dj), ()):
                        if verified_only and not gcov[nd]:
                            continue
                        if nd in avn or gz[nd]:
                            continue
                        d = math.hypot(gx[nd] - (i + 0.5), gy[nd] - (j0 + 0.5))
                        if d <= LEAVE_YD and self._line_seen(i + 0.5, j0 + 0.5, gx[nd], gy[nd], passable):
                            nxt.append((nd, d * cc))
            for (j, w) in nxt:
                if j in closed:
                    continue
                ng = gk + w
                if ng < g.get(j, 1e18):
                    g[j] = ng
                    came[j] = k
                    cnt += 1
                    heapq.heappush(heap, (ng + hfun(j), cnt, j))
        if found is None:
            P.reason = "no path (%s)" % ("node limit" if P.nodes > max_nodes else "search exhausted")
            P.ms = int((time.time() - t0) * 1000)
            return P
        seq = []
        k = found
        while k is not None:
            seq.append(k)
            k = came[k]
        seq.reverse()
        pts = [(sx, sy)]
        kinds = ["s"]
        ekinds = [set()]     # edge kinds walked since the previous kept point
        prevk = None
        acc_k = set()
        ru_n, ru_yd = 0, 0.0
        rx_yd = 0.0
        keep = set()         # round 16: path points never merged away (levels zone nodes, both ends of a portal)
        pts_seen = set(pts)
        meta = {}            # round 16: point -> {node, zone}
        for k in seq:
            tp_here = False
            if prevk is not None:
                if isinstance(k, int) and isinstance(prevk, int):
                    ek = self.gekind.get((prevk, k), "j")
                    acc_k.add(ek)
                    if ek == "tp":
                        tp_here = True
                        pr_ = self.gportal_edge.get((prevk, k))
                        if pr_ is not None:
                            P.portals.append(dict(pr_))
                            P.notes.append("portal %.4f,%.4f -> %.4f,%.4f (%s)" % (
                                pr_["x0"], pr_["y0"], pr_["x1"], pr_["y1"], pr_.get("src", "")))
                    if ek == "ru":
                        ru_n += 1
                        ru_yd += math.hypot(gx[k] - gx[prevk], gy[k] - gy[prevk])
                    if ek == "xb":
                        P.notes.append("bridge transfer at %.4f,%.4f" % self.to_pct(gx[k], gy[k]))
                    if ek == "rx":
                        rx_yd += math.hypot(gx[k] - gx[prevk], gy[k] - gy[prevk])
                else:
                    acc_k.add("c")
            prevk = k
            x, y = pos(k)
            if math.hypot(x - pts[-1][0], y - pts[-1][1]) < 0.05:
                continue
            if tp_here:
                keep.add(len(pts) - 1)      # the portal's start point stays a route point
            if (x, y) in pts_seen:
                # round 16: points are keys (seginfo, meta): a node exactly on top of an earlier one (a portal's far
                # end on the ramp below) gets a nudge of a micro-yard
                x += 1e-6 * (1 + len(pts))
            pts_seen.add((x, y))
            pts.append((x, y))
            kinds.append("n" if isinstance(k, int) else "c")
            ekinds.append(acc_k)
            acc_k = set()
            if isinstance(k, int):
                meta[(x, y)] = {"node": k, "zone": bool(gz[k])}
                if gz[k] or tp_here:
                    keep.add(len(pts) - 1)
        P.reverse_unverified = ru_n
        aue = getattr(self, "against_unproven_edges", {})
        P.against_unproven = len(set(aue[(a_, b_)] for a_, b_ in zip(seq, seq[1:]) if isinstance(a_, int) and
                                     isinstance(b_, int) and (a_, b_) in aue))     # distinct step-downs crossed
        if ru_n:
            P.notes.append("reverse_unverified: %d edge(s), %.1f yd against the recorded direction" % (ru_n, ru_yd))
        if rx_yd > 0:
            P.notes.append("reverse over the executor's own track: %.1f yd (unverified this way)" % rx_yd)
        P.reverse_own_yd = rx_yd
        last = seq[-1]
        if isinstance(last, int):
            dg = math.hypot(gx[last] - gxx, gy[last] - gyy)
            if dg <= 0.6:
                if dg >= 0.05 or not keep:
                    pts.append((gxx, gyy))
                    kinds.append("g")
                # round 16: (with kept nodes) the goal on the last node itself adds no zero-length segment
                P.goal_snap = 0.0
            else:
                P.goal_snap = dg
        else:
            pts.append((gxx, gyy))
            kinds.append("g")
        while len(ekinds) < len(pts):
            ekinds.append(set())
        # round 25: where several clean passes of one corridor lie side by side, the route runs along their middle
        cdev = {}
        pts0 = pts
        if getattr(self, "centre_enabled", True):
            pts, cdev, meta = self._centre_on_passes(pts, kinds, keep, meta)
            if cdev:
                P.centred = len(cdev)
        # round 37 (CR1): route points keep clear of dense slide contacts, inside the band of own clean passes
        if getattr(self, "contact_relief_enabled", True):
            base_ = (pts, cdev, meta)
            pts, cdev, meta, rnotes = self._relieve_contacts(pts0, pts, kinds, keep, meta, cdev)
            pts, cdev, meta, back_ = self._relief_keep_stops(base_, (pts, cdev, meta), kinds, passable, keep)
            P.relieved = sum(1 for q_, r_ in zip(base_[0], pts) if q_ != r_)
            P.notes.extend(t_ for _k, t_, ix_ in rnotes if not ix_ & back_)
            if back_:
                P.notes.append("contact relief withdrawn at %.4f,%.4f: it added a stop turn" %
                               self.to_pct(*base_[0][min(back_)]))
        simp = self._simplify_graph(pts, kinds, passable, keep=keep, devs=cdev)
        # per simplified segment: edge kinds of the path steps it covers
        seginfo = {}
        idx = self._simp_idx
        for a_, b_ in zip(idx, idx[1:]):
            ks = set()
            for q in range(a_ + 1, b_ + 1):
                ks |= ekinds[q]
            seginfo[pts[b_]] = {"edges": ks}
        simp, jset = self._insert_jumps(simp)
        simp, jset2 = self._insert_stepup_jumps(simp)
        jset |= jset2
        P.jumps_planned = len(jset2)
        self._annotate(P, simp, passable, final_walk, jset, seginfo, meta=meta)
        tpk_ = [q for q in P.points if "tp" in (q.get("edges") or [])]
        for q, pr_ in zip(tpk_, P.portals):
            q["portal"] = pr_       # round 16: cut_leg ends the leg at this portal
        ss = self.route_side_stats(P.points)
        P.side = ss
        if ss["yd_water_unknown"] > 0.5:
            P.notes.append("water_unknown_here: %.0f yd with no minimap water observation within %.0f yd" % (
                ss["yd_water_unknown"], COVER_YD))
        P.ok = True
        P.ms = int((time.time() - t0) * 1000)
        return P

    def _fp_search(self, P, g, came, goals, explore, verified_only, only_poly, only_nodes, av_on, gz, max_nodes, rkey,
                   reach_fails, gxx, gyy, pas, passable, cost, leave_offs, nb):
        """fast_plan: the search loop of plan() with the same heap entries (f, cnt, k) pushed in the same order, the
        same floating-point operations for every g and f, the same node count, node limit and reach test moment:
          - the neighbours of a graph node are relaxed while its edge list is read (the old loop first collected
            them in a list; the filters read nothing the relaxation changes, so the pushes come in the same order);
          - the estimate is the same expression hfun(k) evaluates (math.hypot(x - gxx, y - gyy) * COST_VERIFIED),
            written out instead of two nested calls;
          - the avoid test calls edge_in_avoid only when an end of the edge is in avoid_near or avoid_nodes (its own
            first two tests answer every other edge: True for an end in avoid_nodes, False when neither end is in
            avoid_near);
          - P.nodes is counted in a local and written back before the reach test and at the end.
        Returns the goal key found, None (no path: P.nodes tells node limit / exhausted as before), or _FP_LAZY when
        the reach test ended the search (reach_fails set P.reason and P.ms)."""
        gx, gy, adj, gcov, gpoly = self.gx, self.gy, self.gadj, self.gcov, self.gpoly
        hyp = math.hypot
        CV = COST_VERIFIED
        pop, push = heapq.heappop, heapq.heappush
        AN = getattr(self, "avoid_nodes", None) if av_on else None
        AR = getattr(self, "avoid_near", None) if av_on else None
        av_pre = av_on and AN is not None and AR is not None
        eia = self.edge_in_avoid
        heap = []
        cnt = 0
        for k, v in g.items():
            cnt += 1
            if isinstance(k, int):
                h_ = hyp(gx[k] - gxx, gy[k] - gyy) * CV
            else:
                h_ = hyp(k[0] + 0.5 - gxx, k[1] + 0.5 - gyy) * CV
            push(heap, (v + h_, cnt, k))
        closed = set()
        cadd = closed.add
        gget = g.get
        nodes = P.nodes
        found = None
        while heap:
            f, _, k = pop(heap)
            if k in closed:
                continue
            if k in goals:
                found = k
                break
            cadd(k)
            nodes += 1
            if nodes > max_nodes:
                break
            if rkey is not None and nodes >= REACH_TEST_AFTER:
                P.nodes = nodes
                if reach_fails():
                    return _FP_LAZY
                rkey = None
            gk = g[k]
            if isinstance(k, int):
                for (j, w) in adj[k]:
                    if verified_only and not gcov[j]:
                        continue
                    if only_poly is not None and (gpoly[j] != only_poly or abs(j - k) != 1):
                        continue
                    if only_nodes is not None and (j not in only_nodes or abs(j - k) != 1):
                        continue
                    if av_on:
                        if av_pre:
                            if k in AN or j in AN:
                                continue
                            if (k in AR or j in AR) and eia(k, j):
                                continue
                        elif eia(k, j):
                            continue
                    if j in closed:
                        continue
                    ng = gk + w
                    if ng < gget(j, 1e18):
                        g[j] = ng
                        came[j] = k
                        cnt += 1
                        push(heap, (ng + hyp(gx[j] - gxx, gy[j] - gyy) * CV, cnt, j))
                if not (explore and not gz[k]):
                    continue
                nxt = []
                ci, cj = int(math.floor(gx[k])), int(math.floor(gy[k]))
                for di, dj, _d in leave_offs:
                    c = (ci + di, cj + dj)
                    if pas(c):
                        d = math.hypot(c[0] + 0.5 - gx[k], c[1] + 0.5 - gy[k])
                        if d <= LEAVE_YD and self._line_seen(gx[k], gy[k], c[0] + 0.5, c[1] + 0.5, passable):
                            nxt.append((c, d * cost(c)))
            else:
                nxt = []
                i, j0 = k
                cc = cost(k)
                for di, dj, w in nb:
                    c = (i + di, j0 + dj)
                    if not pas(c):
                        continue
                    if di and dj and not (pas((i + di, j0)) and pas((i, j0 + dj))):
                        continue
                    nxt.append((c, w * 0.5 * (cc + cost(c))))
                avn = AN if AN is not None else set()
                for di, dj, _d in leave_offs:
                    for nd in self.ghash.get((i + di, j0 + dj), ()):
                        if verified_only and not gcov[nd]:
                            continue
                        if (av_on and nd in avn) or gz[nd]:
                            continue
                        d = math.hypot(gx[nd] - (i + 0.5), gy[nd] - (j0 + 0.5))
                        if d <= LEAVE_YD and self._line_seen(i + 0.5, j0 + 0.5, gx[nd], gy[nd], passable):
                            nxt.append((nd, d * cc))
            for (j, w) in nxt:
                if j in closed:
                    continue
                ng = gk + w
                if ng < gget(j, 1e18):
                    g[j] = ng
                    came[j] = k
                    cnt += 1
                    if isinstance(j, int):
                        h_ = hyp(gx[j] - gxx, gy[j] - gyy) * CV
                    else:
                        h_ = hyp(j[0] + 0.5 - gxx, j[1] + 0.5 - gyy) * CV
                    push(heap, (ng + h_, cnt, j))
        P.nodes = nodes
        return found

    def reachable(self, start, start_snap=3.0, max_items=250000, allow_avoid=False):
        """Section 11: everything reachable from start (x, y map percent) over known + OPEN ground with the
        planner's moves (graph edges, leaving / entering known ground within LEAVE_YD, 8-neighbour OPEN cells).
        Returns a list of positions in yards (nodes and cell centres)."""
        self.ensure()
        passable = self._passable_fn(True, False)
        cls = self.cls
        gx, gy, adj = self.gx, self.gy, self.gadj
        sx, sy = self.to_yd(*start)

        def upas(c):
            return cls.get(c, UNKNOWN) == UNKNOWN and passable(c)
        seen = set()
        st = []
        near = self.nodes_near(sx, sy, start_snap)
        if near:
            d0 = near[0][0]
            for d, i in near:
                if d <= d0 + 0.3 and self._line_free(sx, sy, gx[i], gy[i]):
                    seen.add(i)
                    st.append(i)
        sc = self.cell_of_yd(sx, sy)
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                c = (sc[0] + di, sc[1] + dj)
                if (not (di or dj) or math.hypot(c[0] + 0.5 - sx, c[1] + 0.5 - sy) <= 1.2) and upas(c):
                    seen.add(c)
                    st.append(c)
        leave_offs = disc_offsets(LEAVE_YD + 1.0)
        nb = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]
        av_on = not allow_avoid and bool(getattr(self, "avoid_near", None))
        avn = getattr(self, "avoid_nodes", set()) if av_on else set()
        while st and len(seen) < max_items:
            k = st.pop()
            nxt = []
            if isinstance(k, int):
                nxt.extend(j for (j, _w) in adj[k] if not (av_on and self.edge_in_avoid(k, j)))
                ci, cj = int(math.floor(gx[k])), int(math.floor(gy[k]))
                for di, dj, _d in leave_offs:
                    c = (ci + di, cj + dj)
                    if c not in seen and upas(c) and math.hypot(c[0] + 0.5 - gx[k], c[1] + 0.5 - gy[k]) <= LEAVE_YD \
                            and self._line_seen(gx[k], gy[k], c[0] + 0.5, c[1] + 0.5, passable):
                        nxt.append(c)
            else:
                i, j0 = k
                for di, dj in nb:
                    c = (i + di, j0 + dj)
                    if c in seen or not upas(c):
                        continue
                    if di and dj and not (upas((i + di, j0)) and upas((i, j0 + dj))):
                        continue
                    nxt.append(c)
                for di, dj, _d in leave_offs:
                    for nd in self.ghash.get((i + di, j0 + dj), ()):
                        if nd in avn:
                            continue
                        if nd not in seen and math.hypot(gx[nd] - (i + 0.5), gy[nd] - (j0 + 0.5)) <= LEAVE_YD and \
                                self._line_seen(i + 0.5, j0 + 0.5, gx[nd], gy[nd], passable):
                            nxt.append(nd)
            for q in nxt:
                if q not in seen:
                    seen.add(q)
                    st.append(q)
        out = []
        for q in seen:
            if isinstance(q, int):
                out.append((gx[q], gy[q], "n"))
            else:
                out.append((q[0] + 0.5, q[1] + 0.5, "c"))
        return out

    def reachable_nearest(self, start, goal, start_snap=3.0):
        """(x, y map percent, plane yd to goal) of the reachable position nearest to goal, or (None, None)."""
        gxx, gyy = self.to_yd(*goal)
        best = None
        for (x, y, _k) in self.reachable(start, start_snap):
            d = math.hypot(x - gxx, y - gyy)
            if best is None or d < best[0]:
                best = (d, x, y)
        if best is None:
            return None, None
        return self.to_pct(best[1], best[2]), best[0]

    def _simplify_graph(self, pts, kinds, passable, keep=None, devs=None):
        """Greedy: a straight segment replaces a run of path points while every recorded-line point in between
        stays within CORNER_DEV (0.25 yd); stretches with unknown cells use the grid line-of-sight test. Round 16:
        indices in `keep` are never merged away (levels zone nodes, portal ends). Round 25: devs {index: yd} (the
        points moved to the middle of their passes) override CORNER_DEV."""
        keep = keep or set()
        devs = devs or {}
        n = len(pts)
        if n <= 2:
            self._simp_idx = list(range(n))
            return list(pts)
        unk = [kd == "c" for kd in kinds]

        def known_pass(c):
            return passable(c) or self.cls.get(c, UNKNOWN) in (SEED, VERIFIED)
        out = [pts[0]]
        self._simp_idx = [0]
        i = 0
        while i < n - 1:
            best = i + 1
            j = i + 2 if best not in keep else n
            while j < n:
                ax, ay = pts[i]
                bx, by = pts[j]
                L = math.hypot(bx - ax, by - ay)
                ok = L <= SEG_MAX
                if ok:
                    for k in range(i + 1, j):
                        dev = devs.get(k, CORNER_DEV) if kinds[k] == "n" else MAX_DEV
                        if dist_pt_seg(pts[k][0], pts[k][1], ax, ay, bx, by) > dev:
                            ok = False
                            break
                if ok and any(unk[i:j + 1]):
                    ok = self._seg_ok(pts, unk, i, j, known_pass)
                if ok and devs and any(k in devs for k in range(i, j + 1)) and not self._centred_chord_ok(ax, ay,
                                                                                                         bx, by):
                    ok = False
                if not ok:
                    break
                best = j
                if j in keep:
                    break
                j += 1
            out.append(pts[best])
            self._simp_idx.append(best)
            i = best
        return out

    def _pass_median_at(self, wx, wy, h, r=CENTRE_R_YD):
        """Round 25: (median lateral offset in yd, + = right of h, or None; count) of the clean executor passes across
        the line through (wx, wy) (yards) square to heading h: VERIFIED graph lines (one value per line id, the
        crossing nearest the point) whose node-to-node step crosses that line within r yd of the point, running within
        PROVEN_DEG of h, and that go on PROVEN_PAST_YD beyond it; None with fewer than CENTRE_MIN lines."""
        best = self._pass_lats(wx, wy, h, r)
        if len(best) < CENTRE_MIN:
            return None, len(best)
        lats = sorted(best.values())
        k = len(lats)
        self._pm_spread = lats[-1] - lats[0]
        return (lats[k // 2] if k % 2 else 0.5 * (lats[k // 2 - 1] + lats[k // 2])), k

    def _pass_lats(self, wx, wy, h, r=CENTRE_R_YD):
        """{line id: lateral offset in yd (+ = right of h)} of the clean executor passes across the line through
        (wx, wy) square to heading h, as _pass_median_at counts them (round 37: shared with contact relief)."""
        gx, gy, gp, gk = self.gx, self.gy, self.gpoly, self.gkind
        n = len(gx)
        dx, dy = math.cos(math.radians(h)), math.sin(math.radians(h))
        rx, ry = -dy, dx
        cosd = math.cos(math.radians(PROVEN_DEG))
        ci, cj = int(math.floor(wx)), int(math.floor(wy))
        best = {}
        for di in range(-2, 3):
            for dj in range(-2, 3):
                for i in self.ghash.get((ci + di, cj + dj), ()):
                    if i == 0 or gk[i] != VERIFIED or gp[i - 1] != gp[i]:
                        continue
                    ax, ay, bx, by = gx[i - 1], gy[i - 1], gx[i], gy[i]
                    sa = (ax - wx) * dx + (ay - wy) * dy
                    sb = (bx - wx) * dx + (by - wy) * dy
                    if sa > 0.0 or sb <= 0.0:
                        continue
                    L = math.hypot(bx - ax, by - ay)
                    if L < 1e-6 or ((bx - ax) * dx + (by - ay) * dy) / L < cosd:
                        continue
                    f = sa / (sa - sb)
                    lat = (ax + (bx - ax) * f - wx) * rx + (ay + (by - ay) * f - wy) * ry
                    if abs(lat) > r:
                        continue
                    far, q = sb, i
                    while far < PROVEN_PAST_YD and q + 1 < n and gp[q + 1] == gp[i] and q - i < 6:
                        q += 1
                        far = max(far, (gx[q] - wx) * dx + (gy[q] - wy) * dy)
                    if far < PROVEN_PAST_YD:
                        continue
                    pid = gp[i]
                    if pid not in best or abs(lat) < abs(best[pid]):
                        best[pid] = lat
        return best

    def _centred_chord_ok(self, ax, ay, bx, by):
        """Round 25: a simplified segment over moved points stays on known ground (SEED / VERIFIED cells, sampled every
        0.25 yd): moving points to the middle of their passes never lets a chord cut a water / obstacle cell."""
        L = math.hypot(bx - ax, by - ay)
        n = max(1, int(L / 0.25))
        for k in range(n + 1):
            if self.cls.get(self.cell_of_yd(ax + (bx - ax) * k / n, ay + (by - ay) * k / n), UNKNOWN) not in (
                    SEED, VERIFIED):
                return False
        return True

    def _centre_on_passes(self, pts, kinds, keep, meta):
        """Round 25 (the doorway at 78.02,66.45, 2026-11-18: every pass of the night added its own line; the shortest
        path took whichever line was straightest and the simplified route cut 0.2 yd further, onto the jamb): each
        graph node of the path (kind n, not a kept / levels zone point, not within CENTRE_JUMP_YD of an ok jump place,
        not in a corner: the path turning more than CENTRE_TURN_DEG over 2 points either side) with at least
        CENTRE_MIN clean executor passes across it (_pass_median_at, along the direction from the path point before
        to the one after) moves square to that direction onto their median, unless that brings it off
        known ground or nearer to water / an obstacle (within CENTRE_KEEP_YD) than its recorded point; the moves are
        then evened out along the path (CENTRE_SLOPE yd per yd, only shrunk). Ground with fewer passes (first walks)
        keeps its points. Returns (points, {index: chord tolerance} of the moved points (CENTRE_DEV in a narrow band
        of passes, CORNER_DEV in a wide one), meta re-keyed, moved points marked centred)."""
        n = len(pts)
        if n < 3 or not hasattr(self, "gx") or not hasattr(self, "ghash"):
            return pts, {}, meta
        jps = [jp for jp in getattr(self, "jumps", []) if jp.get("state") == "ok"]
        shift = [0.0] * n
        dirs = [None] * n
        devs = {}
        for i in range(1, n - 1):
            if kinds[i] != "n" or i in keep:
                continue
            md = meta.get(pts[i])
            if md is None or md.get("zone"):
                continue
            x, y = pts[i]
            if any(math.hypot(jp["wx"] - x, jp["wy"] - y) <= CENTRE_JUMP_YD for jp in jps):
                continue
            (ax, ay), (bx, by) = pts[i - 1], pts[i + 1]
            L = math.hypot(bx - ax, by - ay)
            if L < 0.5:
                continue
            # corners keep the recorded line (their turn stays one turn: no extra stops)
            pa, pb = pts[max(0, i - 2)], pts[min(n - 1, i + 2)]
            h1 = math.degrees(math.atan2(y - pa[1], x - pa[0]))
            h2 = math.degrees(math.atan2(pb[1] - y, pb[0] - x))
            if abs((h2 - h1 + 180.0) % 360.0 - 180.0) > CENTRE_TURN_DEG:
                continue
            med, _cnt = self._pass_median_at(x, y, math.degrees(math.atan2(by - ay, bx - ax)) % 360.0)
            if med is None:
                continue
            ux, uy = (bx - ax) / L, (by - ay) / L
            # never nearer to water or an obstacle than the recorded point, never off known ground
            c0, c1 = self.cell_of_yd(x, y), self.cell_of_yd(x - uy * med, y + ux * med)
            if c1 != c0:
                if self.cls.get(c1, UNKNOWN) not in (SEED, VERIFIED):
                    continue
                bad = False
                for dm in (self.wdist, self.odist):
                    d0, d1 = dm.get(c0), dm.get(c1)
                    if d1 is not None and d1 < CENTRE_KEEP_YD and (d0 is None or d1 < d0):
                        bad = True
                if bad:
                    continue
            shift[i] = med
            dirs[i] = (ux, uy)
            # a narrow band of passes (a doorway, an aisle): the route keeps close to its middle; a wide one (a
            # street walked in many lines): the usual corner tolerance
            devs[i] = CENTRE_DEV if self._pm_spread <= CENTRE_NARROW_YD else CORNER_DEV
        if not devs:
            return pts, devs, meta
        # no kinks: the shift changes by at most CENTRE_SLOPE per yd along the path (only ever shrunk towards 0)
        for _it in range(30):
            changed = False
            for i in range(1, n):
                d = math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
                lim = CENTRE_SLOPE * d
                a_, b_ = shift[i - 1], shift[i]
                if abs(b_ - a_) <= lim + 1e-9:
                    continue
                k = i if abs(b_) >= abs(a_) else i - 1
                o = a_ if k == i else b_
                v = shift[k]
                nv = min(max(v, o - lim), o + lim)
                if v * nv < 0.0:
                    nv = 0.0
                if abs(nv) > abs(v):
                    nv = v
                if nv != v:
                    shift[k] = nv
                    changed = True
            if not changed:
                break
        out = list(pts)
        for i in devs:
            ux, uy = dirs[i]
            out[i] = (pts[i][0] - uy * shift[i], pts[i][1] + ux * shift[i])
        nm = {}
        for i, q in enumerate(pts):
            if q in meta:
                nm[out[i]] = dict(meta[q], centred=True) if i in devs else meta[q]
        return out, devs, nm

    def _dense_contacts(self, csrc):
        """Round 37 (CR1): self.contact_dense_idx {cell: [(x, y) yd]} of the contacts (self.contacts, sources csrc)
        with contacts of at least RELIEF_SESSIONS sessions (src without its leg number) within RELIEF_CLUSTER_YD,
        itself included. Left out: the legs of retract.tsv (exec:<session>:<leg>:<kind>) and the rows a stall_ignore.tsv
        row of the same src retracts (within 2 yd, as for jumps.tsv); self.contacts itself honours neither file."""
        retr = set(":".join((r.get("src") or "").strip().split(":")[:3]) for r in read_tsv(self.path("retract.tsv")))
        ign = []
        for r in read_tsv(self.path("stall_ignore.tsv")):
            x, y, s = ffloat(r.get("x")), ffloat(r.get("y")), (r.get("src") or "").strip()
            if x is not None and y is not None and s:
                ign.append(self.to_yd(x, y) + (s,))
        pts = []
        for (wx, wy), s in zip(self.contacts, csrc):
            if ":".join(s.split(":")[:3]) in retr or any(
                    s == q[2] and math.hypot(wx - q[0], wy - q[1]) <= 2.0 for q in ign):
                continue
            pts.append((wx, wy, s.rsplit(":", 1)[0] if s.count(":") >= 2 else s))
        idx = {}
        for q in pts:
            idx.setdefault((int(math.floor(q[0])), int(math.floor(q[1]))), []).append(q)
        dense = {}
        for (wx, wy, _s) in pts:
            ci, cj = int(math.floor(wx)), int(math.floor(wy))
            ses = set(q[2] for di in (-1, 0, 1) for dj in (-1, 0, 1) for q in idx.get((ci + di, cj + dj), ())
                      if math.hypot(q[0] - wx, q[1] - wy) <= RELIEF_CLUSTER_YD)
            if len(ses) >= RELIEF_SESSIONS:
                dense.setdefault((ci, cj), []).append((wx, wy))
        self.contact_dense_idx = dense

    def _relieve_contacts(self, pts0, pts1, kinds, keep, meta, devs):
        """Round 37 (CR1, the canal bend at 57.33,73.28: 8 of 10 northbound passes slid along the corner the route
        hugged): path points (pts0 recorded, pts1 after centring; graph nodes, not kept / levels zone / within
        CENTRE_JUMP_YD of an ok jump place; corners included) with dense contacts within RELIEF_NEAR_YD and at most
        RELIEF_ALONG_YD along the travel direction move square to it: away from one side until the nearest is
        RELIEF_CLEAR_YD off laterally, to the middle between both sides (a doorway: its dense contacts within
        RELIEF_CONTACT_YD count as one, the nearest of them gets no nearer). Never more than RELIEF_MAX_YD from the
        recorded point, never beyond the outermost own clean pass (either direction) on that side + RELIEF_BAND_PAD_YD
        (no pass there: no move), not off known ground, not nearer to water / an obstacle within CENTRE_KEEP_YD, not
        nearer to another contact within RELIEF_CONTACT_YD. Neighbours move with it (RELIEF_SLOPE yd per yd less)
        under the same guards; a turn above stop_turn - 5 deg made within 3 yd shrinks the move (x 0.7 a step).
        Returns (points, devs with CENTRE_DEV at moved points and at path nodes within RELIEF_NEAR_YD of a dense
        contact, meta re-keyed with moved points marked relieved, [(count, note, indices)] per relieved stretch)."""
        n = len(pts1)
        didx = getattr(self, "contact_dense_idx", None)
        if n < 3 or not didx or not hasattr(self, "gx") or not hasattr(self, "ghash"):
            return pts1, devs, meta, []
        jps = [jp for jp in getattr(self, "jumps", []) if jp.get("state") == "ok"]
        cidx = getattr(self, "contact_idx", {}) or {}

        def near(idx, x, y, r):
            ci, cj, k = int(math.floor(x)), int(math.floor(y)), int(math.ceil(r))
            return [q for di in range(-k, k + 1) for dj in range(-k, k + 1) for q in idx.get((ci + di, cj + dj), ())
                    if math.hypot(q[0] - x, q[1] - y) <= r]
        arc = [0.0]
        for i in range(1, n):
            arc.append(arc[-1] + math.hypot(pts0[i][0] - pts0[i - 1][0], pts0[i][1] - pts0[i - 1][1]))
        frame, cur = [None] * n, [0.0] * n
        for i in range(1, n - 1):
            md = meta.get(pts1[i])
            if kinds[i] != "n" or i in keep or md is None or md.get("zone"):
                continue
            if any(math.hypot(jp["wx"] - pts0[i][0], jp["wy"] - pts0[i][1]) <= CENTRE_JUMP_YD for jp in jps):
                continue
            (ax, ay), (bx, by) = pts0[i - 1], pts0[i + 1]
            L = math.hypot(bx - ax, by - ay)
            if L >= 0.5:
                frame[i] = ((bx - ax) / L, (by - ay) / L)
                cur[i] = (pts1[i][0] - pts0[i][0]) * -frame[i][1] + (pts1[i][1] - pts0[i][1]) * frame[i][0]

        def clamp_band(i, t):
            # the strip the own clean passes (either direction) cover on the side of the move
            u = frame[i]
            h = math.degrees(math.atan2(u[1], u[0])) % 360.0
            lats = list(self._pass_lats(pts0[i][0], pts0[i][1], h).values()) + \
                [-v for v in self._pass_lats(pts0[i][0], pts0[i][1], (h + 180.0) % 360.0).values()]
            t = max(-RELIEF_MAX_YD, min(RELIEF_MAX_YD, t))
            side = [v for v in lats if (v > 0.0 if t > 0.0 else v < 0.0)]
            if not side:
                return None
            return min(t, max(side) + RELIEF_BAND_PAD_YD) if t > 0.0 else max(t, min(side) - RELIEF_BAND_PAD_YD)

        def obst_d(x, y):
            # exact distance to the nearest water / obstacle cell within CENTRE_KEEP_YD (odist also holds the contacts,
            # at cell centres: it would forbid the very move away from them; contacts have their own test below)
            ci, cj, k, best = int(math.floor(x)), int(math.floor(y)), int(math.ceil(CENTRE_KEEP_YD)), None
            for di in range(-k, k + 1):
                for dj in range(-k, k + 1):
                    if self.cls.get((ci + di, cj + dj), UNKNOWN) >= BLOCKED:
                        d = math.hypot(max(ci + di - x, 0.0, x - ci - di - 1), max(cj + dj - y, 0.0, y - cj - dj - 1))
                        best = d if best is None or d < best else best
            return best

        def guard(i, s, skip=()):
            (x0, y0), u = pts0[i], frame[i]
            nx, ny = x0 - u[1] * s, y0 + u[0] * s
            c0, c1 = self.cell_of_yd(x0, y0), self.cell_of_yd(nx, ny)
            if self.cls.get(c1, UNKNOWN) not in (SEED, VERIFIED):
                return False
            if c1 != c0:
                d0, d1 = self.wdist.get(c0), self.wdist.get(c1)
                if d1 is not None and d1 < CENTRE_KEEP_YD and (d0 is None or d1 < d0):
                    return False
            d0, d1 = obst_d(x0, y0), obst_d(nx, ny)
            if d1 is not None and d1 < CENTRE_KEEP_YD and (d0 is None or d1 < d0 - 1e-6):
                return False
            for q in near(cidx, nx, ny, RELIEF_CONTACT_YD):
                if q not in skip and math.hypot(nx - q[0], ny - q[1]) < math.hypot(x0 - q[0], y0 - q[1]) - 1e-6:
                    return False
            # a doorway (skip = its dense contacts): the nearest of them gets no nearer
            return not skip or min(math.hypot(nx - q[0], ny - q[1]) for q in skip) >= \
                min(math.hypot(x0 - q[0], y0 - q[1]) for q in skip) - 1e-6
        want = {}
        for i in range(1, n - 1):
            u = frame[i]
            if u is None:
                continue
            x, y = pts0[i]
            win = []
            for q in near(didx, x, y, RELIEF_NEAR_YD):
                if abs((q[0] - x) * u[0] + (q[1] - y) * u[1]) <= RELIEF_ALONG_YD:
                    win.append(((q[0] - x) * -u[1] + (q[1] - y) * u[0], q))
            if not win:
                continue
            left = [l_ for l_, _q in win if l_ < 0.0]
            right = [l_ for l_, _q in win if l_ >= 0.0]
            sc = cur[i]
            if left and right:
                t = 0.5 * (max(left) + min(right))
            elif left:
                t = max(left) + RELIEF_CLEAR_YD
            else:
                t = min(right) - RELIEF_CLEAR_YD
            t = clamp_band(i, t) if abs(t) > 1e-9 else 0.0
            if t is None or abs(t - sc) < 0.01 or (left and not right and t <= sc) or (right and not left and t >= sc):
                continue
            sk = set(near(didx, x, y, RELIEF_CONTACT_YD)) if left and right else ()
            if guard(i, t, sk):
                want[i] = [t, sk]
        stop_lim = float(getattr(self, "stop_turn_deg", STOP_TURN)) - 5.0

        def turns(P_):
            tt = [0.0] * n
            for k in range(1, n - 1):
                a, b, c = P_[k - 1], P_[k], P_[k + 1]
                h1 = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
                h2 = math.degrees(math.atan2(c[1] - b[1], c[0] - b[0]))
                tt[k] = abs((h2 - h1 + 180.0) % 360.0 - 180.0)
            return tt
        t_old = turns(pts1) if want else None
        out, off = list(pts1), {}
        for _it in range(13):
            off = dict((i, w[0]) for i, w in want.items() if guard(i, w[0], w[1]))
            if not off:
                out = list(pts1)
                break
            # neighbours move with a relieved point (its move less RELIEF_SLOPE per yd of path), under the same guards
            grow = {}
            for i, t in list(off.items()):
                dx, dy = -frame[i][1] * t, frame[i][0] * t
                for j in range(1, n - 1):
                    mag = abs(t) - RELIEF_SLOPE * abs(arc[j] - arc[i])
                    if j in off or frame[j] is None or mag < 0.01:
                        continue
                    pr = dx * -frame[j][1] + dy * frame[j][0]
                    if abs(pr) < 1e-6:
                        continue
                    s = math.copysign(mag, pr)
                    if j not in grow or abs(s) > abs(grow[j]):
                        grow[j] = s
            for j, s in grow.items():
                for f in (1.0, 0.5):
                    sj = clamp_band(j, s * f)
                    if sj is None or (sj > 0.0) != (s > 0.0) or abs(sj) <= abs(cur[j]) and sj * cur[j] >= 0.0:
                        continue
                    if guard(j, sj):
                        off[j] = sj
                        break
            out = list(pts1)
            for i, s in off.items():
                out[i] = (pts0[i][0] - frame[i][1] * s, pts0[i][1] + frame[i][0] * s)
            # no new stop: a turn above stop_turn - 5 deg made within 3 yd of a relieved point shrinks its move
            t_new = turns(out)
            bad = [k for k in range(1, n - 1) if t_new[k] > stop_lim and t_new[k] > t_old[k] + 0.5 and
                   any(abs(arc[k] - arc[i]) <= 3.0 for i in want)]
            if not bad:
                break
            for i in list(want):
                if any(abs(arc[k] - arc[i]) <= 3.0 for k in bad):
                    want[i][0] = cur[i] + 0.7 * (want[i][0] - cur[i])
                    if abs(want[i][0] - cur[i]) < 0.02 or _it == 12:
                        del want[i]
        else:
            out, off = list(pts1), {}
        devs = dict(devs)
        moved = sorted(i for i in off if math.hypot(out[i][0] - pts1[i][0], out[i][1] - pts1[i][1]) > 1e-9)
        for i in range(1, n - 1):
            if i in moved or (kinds[i] == "n" and near(didx, out[i][0], out[i][1], RELIEF_NEAR_YD)):
                devs[i] = CENTRE_DEV
        nm = {}
        for i, q in enumerate(pts1):
            if q in meta:
                nm[out[i]] = dict(meta[q], relieved=True) if i in moved else meta[q]
        notes, grp = [], []
        for i in moved + [None]:
            if grp and (i is None or i - grp[-1] > 2):
                mv = [(math.hypot(out[k][0] - pts1[k][0], out[k][1] - pts1[k][1]), k) for k in grp]
                dm, km = max(mv)
                cq = min(near(didx, pts0[km][0], pts0[km][1], 3.0) or [pts0[km]],
                         key=lambda q: math.hypot(q[0] - pts0[km][0], q[1] - pts0[km][1]))
                notes.append((len(grp), "contact relief: %d point(s) moved up to %.2f yd off dense contacts at %.4f,"
                              "%.4f" % ((len(grp), dm) + tuple(self.to_pct(cq[0], cq[1]))), set(grp)))
                grp = []
            if i is not None:
                grp.append(i)
        return out, devs, nm, notes

    def _relief_keep_stops(self, base, new, kinds, passable, keep):
        """Round 37 (CR1): no new stop by relief. base / new = (points, devs, meta) before / after _relieve_contacts.
        The changed path indices (moved, or another chord tolerance) form groups (index gap at most 3); a group whose
        simplified route has more vertices turning more than stop_turn or segments crossing a step-down against its
        direction (within 6 path points) than the route without relief is taken back, one group at a time.
        Returns (points, devs, meta, set of the indices taken back)."""
        p1, d1, m1 = base
        p2, d2 = list(new[0]), dict(new[1])
        n, lim = len(p1), float(getattr(self, "stop_turn_deg", STOP_TURN))
        ch = [i for i in range(n) if p1[i] != p2[i] or d1.get(i) != d2.get(i)]
        if not ch:
            return new[0], new[1], new[2], set()
        groups = [[ch[0]]]
        for i in ch[1:]:
            if i - groups[-1][-1] <= 3:
                groups[-1].append(i)
            else:
                groups.append([i])

        def stop_at(p, d):
            simp = self._simplify_graph(p, kinds, passable, keep=keep, devs=d)
            idx, out = self._simp_idx, []
            for k in range(1, len(simp) - 1):
                a, b, c = simp[k - 1], simp[k], simp[k + 1]
                h1 = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
                h2 = math.degrees(math.atan2(c[1] - b[1], c[0] - b[0]))
                if abs((h2 - h1 + 180.0) % 360.0 - 180.0) > lim:
                    out.append(idx[k])
            # a step-down crossed against its direction is a stop too (_annotate); only where a group counts them
            out.extend(idx[k] for k in range(1, len(simp)) if any(g[0] - 6 <= idx[k] <= g[-1] + 6 for g in groups) and
                       self._against_stepdown(simp[k - 1], simp[k]) is not None)
            return out
        s1, back = stop_at(p1, d1), set()
        for _it in range(len(groups)):
            s2 = stop_at(p2, d2)
            bad = [g for g in groups if not back & set(g) and
                   sum(1 for k in s2 if g[0] - 6 <= k <= g[-1] + 6) > sum(1 for k in s1 if g[0] - 6 <= k <= g[-1] + 6)]
            if not bad:
                break
            for i in bad[0]:
                p2[i] = p1[i]
                if i in d1:
                    d2[i] = d1[i]
                else:
                    d2.pop(i, None)
                back.add(i)
        if not back:
            return new[0], new[1], new[2], back
        nm = {}
        for i in range(n):
            v = m1.get(p1[i]) if i in back else new[2].get(new[0][i])
            if v is not None:
                nm[p2[i]] = v
        return p2, d2, nm, back

    def _simplify(self, pts, cells, passable):
        n = len(pts)
        if n <= 2:
            return list(pts)
        unk = [self.cls.get(c, UNKNOWN) == UNKNOWN for c in cells]
        out = [pts[0]]
        i = 0
        while i < n - 1:
            best = i + 1
            j = i + 2
            fails = 0
            while j < n:
                if self._seg_ok(pts, unk, i, j, passable):
                    best = j
                    fails = 0
                else:
                    fails += 1
                    if fails > 3:
                        break
                j += 1
            out.append(pts[best])
            i = best
        return out

    def _seg_ok(self, pts, unk, i, j, passable):
        ax, ay = pts[i]
        bx, by = pts[j]
        L = math.hypot(bx - ax, by - ay)
        if L > SEG_MAX:
            return False
        for k in range(i + 1, j):
            # allowed deviation from the cell path shrinks where the known ground is narrow (doors)
            kc = self.kclear.get(self.cell_of_yd(pts[k][0], pts[k][1]))
            lim = MAX_DEV if kc is None else min(MAX_DEV, max(0.25, kc - 0.25))
            if dist_pt_seg(pts[k][0], pts[k][1], ax, ay, bx, by) > lim:
                return False
        allow_unknown = any(unk[i:j + 1])
        if L < 1e-6:
            return True
        nx, ny = -(by - ay) / L, (bx - ax) / L
        n = max(1, int(L / 0.2))
        endskip = 0.6
        for k in range(n + 1):
            t = k / float(n)
            px, py = ax + (bx - ax) * t, ay + (by - ay) * t
            c = self.cell_of_yd(px, py)
            if k not in (0, n):
                if not passable(c):
                    return False
                if not allow_unknown and self.cls.get(c, UNKNOWN) == UNKNOWN:
                    return False
            dl = t * L
            if dl < endskip or L - dl < endskip:
                continue
            for off in (0.35, -0.35):
                c2 = self.cell_of_yd(px + nx * off, py + ny * off)
                v = self.cls.get(c2, UNKNOWN)
                if v >= BLOCKED:
                    return False
                if v == UNKNOWN and (c2 in self.wdist or c2 in self.noexplore or not allow_unknown):
                    return False
        return True

    def _seg_stats(self, a, b):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(1, int(L / 0.25))
        st = {"len": L, "unk": 0.0, "seed": 0.0, "ver": 0.0, "kclear": None, "wdist": None, "odist": None,
              "suspect": 0, "noexp": 0, "open_clear": None}
        opn = getattr(self, "open", {})
        for k in range(n + 1):
            t = k / float(n)
            c = self.cell_of_yd(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            v = self.cls.get(c, UNKNOWN)
            w = L / (n + 1)
            if v == VERIFIED:
                st["ver"] += w
            elif v == SEED:
                st["seed"] += w
            else:
                st["unk"] += w
                oc = opn.get(c, 0.0)
                if st["open_clear"] is None or oc < st["open_clear"]:
                    st["open_clear"] = oc
            kc = self.kclear.get(c)
            if kc is not None and (st["kclear"] is None or kc < st["kclear"]):
                st["kclear"] = kc
            wd = self.wdist.get(c)
            if wd is not None and (st["wdist"] is None or wd < st["wdist"]):
                st["wdist"] = wd
            od = self.odist.get(c)
            if od is not None and (st["odist"] is None or od < st["odist"]):
                st["odist"] = od
            if c in self.seed_suspect:
                st["suspect"] += 1
            if c in self.noexplore:
                st["noexp"] += 1
        return st

    def _annotate(self, P, pts, passable, final_walk, jset=None, seginfo=None, meta=None):
        meta = meta or {}
        # split off the last LAST_WALK yards
        if final_walk and len(pts) >= 2:
            a, b = pts[-2], pts[-1]
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L > LAST_WALK + 1.0:
                t = (L - LAST_WALK) / L
                pts = pts[:-1] + [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t), b]
        total = 0.0
        sums = {"ver": 0.0, "seed": 0.0, "unk": 0.0}
        segst = []
        seginfo = seginfo or {}

        def info_for(k):
            for q in pts[k:]:
                if q in seginfo:
                    return seginfo[q]
            return None
        last_against = None     # round 25: (index, step) of the last stop put for a step-down crossed against it
        for k in range(1, len(pts)):
            st = self._seg_stats(pts[k - 1], pts[k])
            si_ = info_for(k)
            if si_ is not None and si_["edges"] and "c" not in si_["edges"]:
                # graph edges: the cells (brush, BLOCKED discs, junction hops) do not make it unknown ground
                known = "ver" if (si_["edges"] & set(("fx", "rx"))) else "seed"
                st[known] += st["unk"]
                st["unk"] = 0.0
                st["graph"] = True
            segst.append(st)
            total += st["len"]
            for key in sums:
                sums[key] += st[key]
            for key, attr in (("kclear", "min_clear"), ("wdist", "min_water"), ("odist", "min_obst")):
                v = st[key]
                if v is not None and (getattr(P, attr) is None or v < getattr(P, attr)):
                    setattr(P, attr, v)
        P.length = total
        if total > 0:
            P.share = {"VERIFIED": sums["ver"] / total, "SEED": sums["seed"] / total,
                       "UNKNOWN": sums["unk"] / total}
        out = []
        x0, y0 = self.to_pct(*pts[0])
        out.append({"x": x0, "y": y0, "mode": "walk", "flags": [], "tol": None, "node": None, "zone": False})
        # round 16: yards left to the end from each point (levels zones: the last LAST_WALK yd walk)
        rem = [0.0] * len(pts)
        for k in range(len(pts) - 2, -1, -1):
            rem[k] = rem[k + 1] + segst[k]["len"]
        for k in range(1, len(pts)):
            st = segst[k - 1]
            flags = []
            unk = st["unk"] > 0.01
            seed_part = st["seed"] > 0.01
            near_water = st["wdist"] is not None and st["wdist"] < RUN_WATER
            last_yards = final_walk and k == len(pts) - 1 and st["len"] <= LAST_WALK + 1.01
            si = info_for(k)
            # section 10 (the user's ruling): run everywhere; walk only the last yards to an NPC's stand point
            # (final_walk) and off the walked lines (unknown ground, a sideways bridge transfer)
            if si is not None and "xb" in si["edges"] and \
                    not self.own_covers_segment(pts[k - 1][0], pts[k - 1][1], pts[k][0], pts[k][1]):
                walk, why = True, "connector"
                flags += ["narrow", "explore"]
            elif si is not None and "xb" in si["edges"]:
                # round 11: the executor has walked this transfer itself: known ground (edgeahead has no say here)
                walk, why = last_yards, "npc"
                flags.append("narrow")
            elif si is not None and not unk and si["edges"] and "c" not in si["edges"]:
                walk, why = last_yards, "npc"
                flags.append("narrow")    # a recorded line: keep to it
            else:
                # explore segments over OPEN ground (section 11): run narrow explore where the seen ground is at
                # least OPEN_RUN_CLEAR wide on each side of every cell, walk narrow explore where it is less
                narrow_open = unk and (st["open_clear"] is None or st["open_clear"] < OPEN_RUN_CLEAR)
                walk = narrow_open or last_yards
                why = "connector" if narrow_open else "npc"
                if unk:
                    flags.append("narrow")
                if (st["wdist"] is not None and st["wdist"] < NARROW_WATER) or \
                        (st["odist"] is not None and st["odist"] < NARROW_OBST) or \
                        (not unk and st["kclear"] is not None and st["kclear"] <= NARROW_KCLEAR) or \
                        st["suspect"] > 0:
                    flags.append("narrow")
            # unknown ground, and (extra care) the first pass over seed ground near water: the executor's strict
            # stall test and water check (the segment is still run on known ground)
            two_way = False
            if (unk or (seed_part and near_water and not self.own_covers_segment(
                    pts[k - 1][0], pts[k - 1][1], pts[k][0], pts[k][1]))) and not (
                    ((meta.get(pts[k]) or {}).get("zone") or (meta.get(pts[k - 1]) or {}).get("zone"))):
                # round 33: ground the executor's own clean track covers is no first pass (unknown ground stays)
                if not unk and "explore" not in flags and \
                        self.seed_two_way(pts[k - 1][0], pts[k - 1][1], pts[k][0], pts[k][1]):
                    # round 18: a recorded line the user walked both ways: everything explore switches on stays (water
                    # test, strict stall test, no reflex jump, void and level tests) except the edge test ("noedge",
                    # executor round 17)
                    flags += ["explore", "noedge"]
                    two_way = True
                else:
                    flags.append("explore")
            if k < len(pts) - 1:
                a, b, c = pts[k - 1], pts[k], pts[k + 1]
                h1 = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
                h2 = math.degrees(math.atan2(c[1] - b[1], c[0] - b[0]))
                turn = abs((h2 - h1 + 180.0) % 360.0 - 180.0)
                if turn > float(getattr(self, "stop_turn_deg", STOP_TURN)):    # round 34 (K1): config stop_turn_deg
                    flags.append("stop")
            if "stop" in flags and self._near_stairs(pts[k]):
                flags.remove("stop")   # the executor cannot settle on a step
            mk_ = meta.get(pts[k]) or {}
            zk_ = bool(mk_.get("zone") or (meta.get(pts[k - 1]) or {}).get("zone"))
            if si is not None and "tp" in si["edges"]:
                # round 16: the portal jump itself (cut_leg ends the leg before it with a push point)
                flags, walk, why = ["narrow"], False, None
                x, y = self.to_pct(*pts[k])
                out.append({"x": x, "y": y, "mode": "run", "flags": flags, "tol": None, "seg": st, "fwd_seed": False,
                            "edges": sorted(si["edges"]), "why": None, "node": mk_.get("node"), "zone": zk_})
                continue
            if zk_:
                # round 16 (B.2): inside a levels zone the recorded nodes as they are: narrow, never explore; run,
                # except the last LAST_WALK yd before an NPC's stand point
                flags = [f for f in flags if f not in ("explore", "door", "noedge")]
                two_way = False
                if "narrow" not in flags:
                    flags.append("narrow")
                walk = bool(final_walk and rem[k - 1] <= LAST_WALK + 0.01)
                why = "npc"
                unk = False
                seed_part = False
            against = self._against_stepdown(pts[k - 1], pts[k])
            if against is not None and pts[k - 1] in jset:
                P.notes.append("climbs a step-down against its direction at %.4f,%.4f with a jump 0.5 yd before it" %
                               against)
            elif against is not None:
                # round 25: on a route moved to the middle of its passes, the second of two points in a row put for the
                # same step-down gets no second stop (the moved points are closer together than the recorded ones)
                again_ = last_against is not None and last_against == (k - 1, against) and \
                    ((meta.get(pts[k]) or {}).get("centred") or (meta.get(pts[k]) or {}).get("relieved"))
                awx, awy = self.to_yd(against[0], against[1])
                sh_ = math.degrees(math.atan2(pts[k][1] - pts[k - 1][1], pts[k][0] - pts[k - 1][0])) % 360.0
                pr_ = self.own_passed(awx, awy, sh_, r=1.5)
                # round 34 (S1): the executor's own clean track crossed this episode in this direction at run pace
                # (no stall within 1.5 yd): narrow, no stop (the stop cost about 0.7 s on every lap). Not beside water
                # (no_jump_at: walked as before)
                proven_ = pr_ == "run" and getattr(self, "against_proven_no_stop", True) and \
                    not self.no_jump_at(awx, awy)
                for f in (("narrow",) if again_ or proven_ else ("narrow", "stop")):
                    if f not in flags:
                        flags.append(f)
                last_against = (k, against)
                if pr_ == "walk":
                    # round 10: the executor passed this ledge in this direction only at walking pace: walk it again
                    walk, why = True, "connector"
                    P.notes.append("crosses step-down against its direction at %.4f,%.4f: walked as proven (walk "
                                   "narrow stop, no jump)" % against)
                elif self.no_jump_at(awx, awy):
                    # round 9: beside water no jump is planned: crossed as before 11.3, at walking pace
                    walk, why = True, "connector"
                    P.notes.append("crosses step-down against its direction at %.4f,%.4f beside water (within %.0f yd, "
                                   "or a jump was refused there): no jump, walk narrow stop" % (
                                       against[0], against[1], JUMP_WATER_YD))
                elif proven_:
                    P.notes.append("crosses step-down against its direction at %.4f,%.4f: crossed at run pace before "
                                   "(proven): narrow, no stop" % against)
                else:
                    P.notes.append("crosses step-down against its direction at %.4f,%.4f (narrow stop; the stall rule "
                                   "catches a ledge that cannot be climbed)" % against)
            x, y = self.to_pct(*pts[k])
            out.append({"x": x, "y": y, "mode": "walk" if walk else "run", "flags": flags, "tol": None,
                        "seg": st, "fwd_seed": bool(si is not None and "f" in si["edges"]),
                        "edges": sorted(si["edges"]) if si is not None else [],
                        "why": why if walk else None, "node": mk_.get("node"), "zone": zk_, "two_way": two_way})
        jset = jset or set()
        if jset:
            # jump points: run on the segment ending there and the one after, no narrow / stop around it
            for k in range(1, len(out)):
                if pts[k] in jset:
                    out[k]["flags"] = [f for f in out[k]["flags"] if f not in ("stop", "narrow")] + ["jump"]
                    out[k]["mode"] = "run"
                    out[k]["why"] = None
                    if k + 1 < len(out):
                        out[k + 1]["mode"] = "run"
                        out[k + 1]["why"] = None
                        out[k + 1]["flags"] = [f for f in out[k + 1]["flags"] if f != "narrow"]
                    out[k - 1]["flags"] = [f for f in out[k - 1]["flags"] if f != "stop"]
                    P.notes.append("jump at %.4f,%.4f" % (out[k]["x"], out[k]["y"]))
        # round 20: explore segments on a trusted stretch (a demonstration line, a bridge stretch) carry noedge
        out, ntr = self.mark_trusted(out)
        if ntr:
            P.trusted_segments = ntr
        P.points = out

    def _insert_jumps(self, pts):
        """Put a vertex at every jump place (ok or untested) that the route passes within 0.8 yd of while heading
        within JUMP_DEG of the jump direction. Returns (points, set of jump vertices)."""
        states = ("ok", "untested") if getattr(self, "jump_try_untested", False) else ("ok",)
        js = [jp for jp in getattr(self, "jumps", []) if jp["state"] in states and
              self.cls.get(self.cell_of_yd(jp["wx"], jp["wy"]), UNKNOWN) != HAZARD]
        if not js or len(pts) < 2:
            return pts, set()
        out = [pts[0]]
        jset = set()
        for k in range(1, len(pts)):
            a, b = pts[k - 1], pts[k]
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L > 0.05:
                h = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 360.0
                ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
                hits = []
                for jp in js:
                    if abs((h - jp["h"] + 180.0) % 360.0 - 180.0) > JUMP_DEG:
                        continue
                    t = (jp["wx"] - a[0]) * ux + (jp["wy"] - a[1]) * uy
                    if t < 0.2 or t > L - 0.05:
                        continue
                    if dist_pt_seg(jp["wx"], jp["wy"], a[0], a[1], b[0], b[1]) <= 0.8 and \
                            not self.no_jump_at(jp["wx"], jp["wy"]) and \
                            self.own_passed(jp["wx"], jp["wy"], h, r=1.5) != "walk":
                        hits.append(t)      # round 11: proven at walking pace -> walked as proven, no replayed jump
                for t in sorted(hits):
                    q = (a[0] + ux * t, a[1] + uy * t)
                    out.append(q)
                    jset.add(q)
            out.append(b)
        return out, jset

    def no_jump_at(self, wx, wy):
        """Round 9: no jump is planned at (wx, wy) yards: known water (WATER cells) within JUMP_WATER_YD, or the
        executor refused a jump within 1 yd of it in this run (nojump_extra, set by the driver)."""
        for (nx_, ny_) in getattr(self, "nojump_extra", []):
            if math.hypot(nx_ - wx, ny_ - wy) <= 1.0:
                return True
        r = JUMP_WATER_YD
        ci, cj = int(math.floor(wx)), int(math.floor(wy))
        k = int(math.ceil(r))
        for di in range(-k, k + 1):
            for dj in range(-k, k + 1):
                c = (ci + di, cj + dj)
                if self.cls.get(c) == WATER and math.hypot(c[0] + 0.5 - wx, c[1] + 0.5 - wy) <= r:
                    return True
        return False

    def _near_stairs(self, q, r=1.5):
        for (p0, p1, hd, v, kind) in self.stepdowns:
            if kind == "stairs" and dist_pt_seg(q[0], q[1], p0[0], p0[1], p1[0], p1[1]) <= r:
                return True
        return False

    def own_passed(self, wx, wy, heading, r=1.0, tol=None):
        """Round 10: how the executor's own track passed (wx, wy) yards in this direction without a stall within
        1.5 yd: 'run' (run pace), 'walk' (only slower or unknown pace), or None (never passed that way).
        Round 11: a stall that an ok jump of that place excused (the executor's reflex hop got it over at that pace)
        does not count against the pass.
        Round 14: only a real crossing counts. An executor forward edge (heading within 45 deg of the planned one)
        must cross the segment of a logged step-down episode near (wx, wy) (within r + 1 yd), i.e. pass within
        OWN_CROSS_TOL_YD (0.3) of it; the pace is that of the crossing edge itself (the speed of the edge ending at
        its far node). Forward edges nearby that never cross the episode (wiggles at the foot of a step) count for
        nothing; no episode near (wx, wy): None."""
        tol = OWN_CROSS_TOL_YD if tol is None else tol
        if self._own_stall_blocked(wx, wy):
            return None
        eps = self._eps_near(wx, wy, r + 1.0)
        if not eps:
            return None
        # round 14b: per episode and executor segment (polyline), the crossing edges together must cover at least
        # half of the episode's length (projected on the episode segment); an edge that starts at the episode's end
        # and barely enters the step is not a crossing (round 15c: split into _own_crossings / _own_from_crossings,
        # same answer)
        return _own_from_crossings(self._own_crossings(wx, wy, r, eps, tol), heading)

    def _own_stall_blocked(self, wx, wy):
        """own_passed: a logged stall within 1.5 yd that no ok jump excused."""
        for (sx_, sy_, hd_) in getattr(self, "known_stalls", []):
            if abs(sx_ - wx) <= 1.5 and abs(sy_ - wy) <= 1.5 and math.hypot(sx_ - wx, sy_ - wy) <= 1.5:
                jp_ = self.jump_near(sx_ - JUMP_BEFORE_YD * math.cos(math.radians(hd_)),
                                     sy_ - JUMP_BEFORE_YD * math.sin(math.radians(hd_)))
                if jp_ is None or jp_["state"] != "ok":
                    return True
        return False

    def _eps_near(self, wx, wy, rad):
        """Indices (ascending) of the step-down episodes (every kind loaded) within rad yd of (wx, wy) yards; via
        a 4 yd grid of the episodes, made once per list of episodes."""
        sd = getattr(self, "stepdowns", [])
        g = getattr(self, "_ep_grid", None)
        if g is None or g[0] is not sd:
            cells = {}
            for k_, (p0, p1, _hd, _v, _kind) in enumerate(sd):
                for ci in range(int(min(p0[0], p1[0]) // 4.0), int(max(p0[0], p1[0]) // 4.0) + 1):
                    for cj in range(int(min(p0[1], p1[1]) // 4.0), int(max(p0[1], p1[1]) // 4.0) + 1):
                        cells.setdefault((ci, cj), []).append(k_)
            g = self._ep_grid = (sd, cells)
        found = set()
        for ci in range(int((wx - rad) // 4.0), int((wx + rad) // 4.0) + 1):
            for cj in range(int((wy - rad) // 4.0), int((wy + rad) // 4.0) + 1):
                found.update(g[1].get((ci, cj), ()))
        return [k_ for k_ in sorted(found)
                if dist_pt_seg(wx, wy, sd[k_][0][0], sd[k_][0][1], sd[k_][1][0], sd[k_][1][1]) <= rad]

    def _own_crossings(self, wx, wy, r, eps, tol):
        """own_passed: the executor (VERIFIED) forward edges from nodes within r + 2 yd that pass within tol of one
        of the episodes eps: [(heading, episode, poly, interval or None, run pace)]."""
        if fast_plan_on(self):
            return self._fp_own_crossings(wx, wy, r, eps, tol)
        sd = self.stepdowns
        out = []
        gx, gy = self.gx, self.gy
        for d, i in self.nodes_near(wx, wy, r + 2.0):
            if self.gkind[i] != VERIFIED:
                continue
            for (j, _w) in self.gadj[i]:
                if self.gekind.get((i, j)) != "fx":
                    continue
                eh = math.degrees(math.atan2(gy[j] - gy[i], gx[j] - gx[i])) % 360.0
                for k_ in eps:
                    p0, p1 = sd[k_][0], sd[k_][1]
                    if max(gx[i], gx[j]) < min(p0[0], p1[0]) - tol or min(gx[i], gx[j]) > max(p0[0], p1[0]) + tol or                             max(gy[i], gy[j]) < min(p0[1], p1[1]) - tol or min(gy[i], gy[j]) > max(p0[1], p1[1]) + tol:
                        continue    # bounding boxes farther apart than tol
                    if not seg_seg_le(gx[i], gy[i], gx[j], gy[j], p0[0], p0[1], p1[0], p1[1], tol):
                        continue    # round 14: near, but not over the step-down: proves nothing
                    ex, ey = p1[0] - p0[0], p1[1] - p0[1]
                    L2 = ex * ex + ey * ey
                    if L2 < 1e-9:
                        iv = (0.0, 1.0)
                    else:
                        ta = ((gx[i] - p0[0]) * ex + (gy[i] - p0[1]) * ey) / L2
                        tb = ((gx[j] - p0[0]) * ex + (gy[j] - p0[1]) * ey) / L2
                        lo_, hi_ = max(0.0, min(ta, tb)), min(1.0, max(ta, tb))
                        iv = (lo_, hi_) if hi_ > lo_ else None
                    out.append((eh, k_, self.gpoly[i], iv, self.gspd[j] >= RUN_PACE_YDS))
        return out

    def _fp_fx_row(self, i):
        """fast_plan: the heads j of node i's gadj edges whose kind is 'fx' (the executor's forward edges), in the order
        of gadj[i] (repeats kept). Kept per graph (the objects gx, gadj, gekind and the number of edge kinds): a build
        makes new lists, so a row is never read across builds."""
        memo = self.__dict__.get("_fp_fx_memo")
        if memo is None or memo[0] is not self.gx or memo[1] is not self.gadj or memo[2] is not self.gekind or \
                memo[3] != len(self.gekind):
            memo = self._fp_fx_memo = (self.gx, self.gadj, self.gekind, len(self.gekind), {})
        rows = memo[4]
        r = rows.get(i)
        if r is None:
            ek = self.gekind
            r = rows[i] = [j for (j, _w) in self.gadj[i] if ek.get((i, j)) == "fx"]
        return r

    def _fp_own_crossings(self, wx, wy, r, eps, tol):
        """fast_plan: _own_crossings reading each node's 'fx' heads from _fp_fx_row (the same edges in the same order,
        the same arithmetic per edge and episode)."""
        return list(self._fp_iter_own_crossings(wx, wy, r, eps, tol))

    def _fp_iter_own_crossings(self, wx, wy, r, eps, tol):
        sd = self.stepdowns
        gx, gy = self.gx, self.gy
        gkind, gpoly, gspd = self.gkind, self.gpoly, self.gspd
        boxes = []
        for k_ in eps:
            p0, p1 = sd[k_][0], sd[k_][1]
            boxes.append((k_, p0, p1, min(p0[0], p1[0]) - tol, max(p0[0], p1[0]) + tol,
                          min(p0[1], p1[1]) - tol, max(p0[1], p1[1]) + tol))
        for d, i in self.nodes_near(wx, wy, r + 2.0):
            if gkind[i] != VERIFIED:
                continue
            fx = self._fp_fx_row(i)
            if not fx:
                continue
            xi, yi = gx[i], gy[i]
            for j in fx:
                xj, yj = gx[j], gy[j]
                eh = math.degrees(math.atan2(yj - yi, xj - xi)) % 360.0
                left, right = (xi, xj) if xi <= xj else (xj, xi)
                bottom, top = (yi, yj) if yi <= yj else (yj, yi)
                for (k_, p0, p1, bx0, bx1, by0, by1) in boxes:
                    if right < bx0 or left > bx1 or top < by0 or bottom > by1:
                        continue
                    if not seg_seg_le(xi, yi, xj, yj, p0[0], p0[1], p1[0], p1[1], tol):
                        continue
                    ex, ey = p1[0] - p0[0], p1[1] - p0[1]
                    L2 = ex * ex + ey * ey
                    if L2 < 1e-9:
                        iv = (0.0, 1.0)
                    else:
                        ta = ((xi - p0[0]) * ex + (yi - p0[1]) * ey) / L2
                        tb = ((xj - p0[0]) * ex + (yj - p0[1]) * ey) / L2
                        lo_, hi_ = max(0.0, min(ta, tb)), min(1.0, max(ta, tb))
                        iv = (lo_, hi_) if hi_ > lo_ else None
                    yield (eh, k_, gpoly[i], iv, gspd[j] >= RUN_PACE_YDS)

    def _own_run_passed(self, wx, wy, heading, r=1.0):
        """The executor's own track passed (wx, wy) yards in this direction at run pace and no stall was logged
        within 1.5 yd: then a step-up there needs no jump."""
        for (sx_, sy_, _hd) in getattr(self, "known_stalls", []):
            if math.hypot(sx_ - wx, sy_ - wy) <= 1.5:
                return False
        for d, i in self.nodes_near(wx, wy, r):
            if self.gkind[i] != VERIFIED or self.gspd[i] < RUN_PACE_YDS:
                continue
            for (j, _w) in self.gadj[i]:
                if self.gekind.get((i, j)) != "fx":
                    continue
                eh = math.degrees(math.atan2(self.gy[j] - self.gy[i], self.gx[j] - self.gx[i])) % 360.0
                if abs((eh - heading + 180.0) % 360.0 - 180.0) <= 45.0:
                    return True
        return False

    def _insert_stepup_jumps(self, pts):
        """Section 11.2 / C: where a segment crosses a logged step / drop against its direction (a ledge to climb),
        a vertex 0.5 yd before it carries the jump flag (the route stays run), unless the executor's own track
        passed there in that direction at run pace without a contact. Returns (points, set of jump vertices)."""
        if not self.stepdowns or len(pts) < 2:
            return pts, set()
        if fast_plan_on(self):
            return self._fp_insert_stepup_jumps(pts)
        out = [pts[0]]
        jset = set()
        for k in range(1, len(pts)):
            a, b = pts[k - 1], pts[k]
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L > 0.6:
                h = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 360.0
                ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
                hits = []
                for (p0, p1, hd, v, kind) in self.stepdowns:
                    if kind not in ("step", "drop"):
                        continue
                    if abs((h - hd + 180.0) % 360.0 - 180.0) <= 120.0:
                        continue
                    if seg_seg_dist(a[0], a[1], b[0], b[1], p0[0], p0[1], p1[0], p1[1]) > 1.0:
                        continue
                    t = min((p0[0] - a[0]) * ux + (p0[1] - a[1]) * uy, (p1[0] - a[0]) * ux + (p1[1] - a[1]) * uy)
                    tj = t - 0.5
                    if tj < JUMP_RUNUP_YD or tj > L - 0.05:
                        continue    # no 1.5 yd run-up on this segment: the old narrow stop stays
                    jx, jy = a[0] + ux * tj, a[1] + uy * tj
                    if self.own_passed(jx, jy, h) is not None:
                        continue    # round 10: crossed the way it has been proven (run: as now; walk: walk narrow)
                    if self.no_jump_at(jx, jy):
                        continue    # round 9: water within 6 yd (or refused): crossed at walking pace instead
                    if not any(abs(tj - q) < JUMP_RUNUP_YD for q in hits):
                        hits.append(tj)
                for tj in sorted(hits):
                    q = (a[0] + ux * tj, a[1] + uy * tj)
                    out.append(q)
                    jset.add(q)
            out.append(b)
        return out, jset

    def _against_stepdown(self, a, b):
        """(x, y) map percent of a logged step-down that segment a-b (yards) passes within 1 yd of while
        heading roughly opposite (more than 120 degrees off) to the direction it was walked down, else None."""
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if L < 0.1 or not self.stepdowns:
            return None
        if fast_plan_on(self):
            return self._fp_against_stepdown(a, b, L)
        h = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 360.0
        n = max(1, int(L / 0.25))
        for (p0, p1, hd, v, kind) in self.stepdowns:
            if kind != "step":
                continue  # stairs are walkable both ways
            if abs((h - hd + 180.0) % 360.0 - 180.0) <= 120.0:
                continue
            for k in range(n + 1):
                t = k / float(n)
                x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                if dist_pt_seg(x, y, p0[0], p0[1], p1[0], p1[1]) <= 1.0:
                    return ((v[0] + v[2]) / 2.0, (v[1] + v[3]) / 2.0)
        return None

    def _fp_against_stepdown(self, a, b, L):
        """fast_plan: _against_stepdown over the episodes of _fp_sd_cands(segment, 1.0) (every sample point lies on the
        segment, so an episode within 1 yd of one lies within 1 yd of the segment's box); the first hit in list order,
        as before."""
        h = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 360.0
        n = max(1, int(L / 0.25))
        sd = self.stepdowns
        for k_ in self._fp_sd_cands(a[0], a[1], b[0], b[1], 1.0):
            (p0, p1, hd, v, kind) = sd[k_]
            if kind != "step":
                continue
            if abs((h - hd + 180.0) % 360.0 - 180.0) <= 120.0:
                continue
            for k in range(n + 1):
                t = k / float(n)
                x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                if dist_pt_seg(x, y, p0[0], p0[1], p1[0], p1[1]) <= 1.0:
                    return ((v[0] + v[2]) / 2.0, (v[1] + v[3]) / 2.0)
        return None

    def _fp_insert_stepup_jumps(self, pts):
        """fast_plan: _insert_stepup_jumps with the episodes of each segment from _fp_sd_cands(segment, 1.0) (the
        distance test refuses every other episode; the same tests in the same order on the rest)."""
        out = [pts[0]]
        jset = set()
        sd = self.stepdowns
        for k in range(1, len(pts)):
            a, b = pts[k - 1], pts[k]
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L > 0.6:
                h = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 360.0
                ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
                hits = []
                for k_ in self._fp_sd_cands(a[0], a[1], b[0], b[1], 1.0):
                    (p0, p1, hd, v, kind) = sd[k_]
                    if kind not in ("step", "drop"):
                        continue
                    if abs((h - hd + 180.0) % 360.0 - 180.0) <= 120.0:
                        continue
                    if seg_seg_dist(a[0], a[1], b[0], b[1], p0[0], p0[1], p1[0], p1[1]) > 1.0:
                        continue
                    t = min((p0[0] - a[0]) * ux + (p0[1] - a[1]) * uy, (p1[0] - a[0]) * ux + (p1[1] - a[1]) * uy)
                    tj = t - 0.5
                    if tj < JUMP_RUNUP_YD or tj > L - 0.05:
                        continue
                    jx, jy = a[0] + ux * tj, a[1] + uy * tj
                    if self.own_passed(jx, jy, h) is not None:
                        continue
                    if self.no_jump_at(jx, jy):
                        continue
                    if not any(abs(tj - q) < JUMP_RUNUP_YD for q in hits):
                        hits.append(tj)
                for tj in sorted(hits):
                    q = (a[0] + ux * tj, a[1] + uy * tj)
                    out.append(q)
                    jset.add(q)
            out.append(b)
        return out, jset


def cut_leg(m, points, max_explore=8.0, max_seed=30.0, max_total=150.0):
    """Prefix of a planned route for one executor leg (see _cut_leg); a leg never ends within JUMP_AFTER_YD
    after a jump point. Round 16: a route through a portal ('tp' edge) is cut there: when the leg reaches the
    portal's start point, its last point is that point pushed PORTAL_PUSH_YD further along the portal heading
    (run narrow, may lie off known ground) and carries "portal" (the tp edge's record); full is then False.
    Returns (points, full)."""
    kp = None
    for k in range(1, len(points)):
        if "tp" in (points[k].get("edges") or []):
            kp = k
            break
    if kp is None:
        return _cut_leg_jumps(m, points, max_explore, max_seed, max_total)
    pre = points[:kp]
    out, full = _cut_leg_jumps(m, pre, max_explore, max_seed, max_total)
    if not full or len(out) < 1:
        return out, False
    pr = points[kp].get("portal") or {}
    tail = dict(out[-1])
    tail["flags"] = [f for f in tail.get("flags", []) if f != "stop"]     # run straight on into the portal
    out[-1] = tail
    hd = pr.get("heading")
    if hd is None:
        a = pre[-2] if len(pre) >= 2 else pre[-1]
        ax, ay = m.to_yd(a["x"], a["y"])
        bx, by = m.to_yd(tail["x"], tail["y"])
        hd = math.degrees(math.atan2(by - ay, bx - ax)) % 360.0
    tx, ty = m.to_yd(tail["x"], tail["y"])
    px, py = m.to_pct(tx + PORTAL_PUSH_YD * math.cos(math.radians(hd)),
                      ty + PORTAL_PUSH_YD * math.sin(math.radians(hd)))
    rec = dict(pr)
    rec.setdefault("x0", tail["x"])
    rec.setdefault("y0", tail["y"])
    rec.setdefault("x1", points[kp]["x"])
    rec.setdefault("y1", points[kp]["y"])
    rec["heading"] = hd
    rec["push_x"], rec["push_y"] = px, py
    out.append({"x": px, "y": py, "mode": "run", "flags": ["narrow"], "tol": None, "edges": ["tp_push"],
                "why": None, "node": None, "zone": bool(tail.get("zone")), "portal": rec,
                "seg": {"len": PORTAL_PUSH_YD, "unk": PORTAL_PUSH_YD, "seed": 0.0, "ver": 0.0}})
    return out, False


def rest_after_leg(m, points, leg):
    """Round 18: the part of a planned route (points) after a leg cut from it (cut_leg, leave_walk): the leg's last point
    as the start point, then the following route points; None when the leg's end does not lie on the route at the
    leg's length along it (0.05 yd)."""
    if len(leg) < 2 or len(points) < 2:
        return None
    lleg = sum(m.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(leg, leg[1:]))
    e = leg[-1]
    ex, ey = m.to_yd(e["x"], e["y"])
    cum = 0.0
    for k in range(1, len(points)):
        a, b = points[k - 1], points[k]
        L = m.yd_dist(a["x"], a["y"], b["x"], b["y"])
        if cum - 0.05 <= lleg <= cum + L + 0.05:
            ax, ay = m.to_yd(a["x"], a["y"])
            bx, by = m.to_yd(b["x"], b["y"])
            if dist_pt_seg(ex, ey, ax, ay, bx, by) <= 0.05:
                start = {"x": e["x"], "y": e["y"], "mode": "walk", "flags": [], "tol": None, "node": None,
                         "zone": bool(e.get("zone"))}
                if math.hypot(bx - ex, by - ey) <= 0.05:
                    return [start] + [dict(q) for q in points[k + 1:]] if k + 1 < len(points) else [start]
                return [start] + [dict(q) for q in points[k:]]
        cum += L
    return None


def _cut_leg_jumps(m, points, max_explore=8.0, max_seed=30.0, max_total=150.0):
    """cut_leg before round 16: _cut_leg, extended so that a leg never ends within JUMP_AFTER_YD after a jump."""
    out, full = _cut_leg(m, points, max_explore, max_seed, max_total)
    if full:
        return out, full
    jk = None
    for k, p in enumerate(out):
        if "jump" in p.get("flags", []):
            jk = k
    if jk is None:
        return out, full
    past = 0.0
    for a, b in zip(out[jk:], out[jk + 1:]):
        past += m.yd_dist(a["x"], a["y"], b["x"], b["y"])
    if past >= JUMP_AFTER_YD:
        return out, full
    n = len(out)
    rest = [dict(p) for p in points[n - 1:]]   # the cut point lies on the segment ending at points[n - 1]
    ext = out[:]
    prev = ext[-1]
    for p in rest:
        L = m.yd_dist(prev["x"], prev["y"], p["x"], p["y"])
        if L < 1e-6:
            continue
        if past + L >= JUMP_AFTER_YD:
            t = (JUMP_AFTER_YD - past) / L
            q = dict(p)
            q["x"] = prev["x"] + (p["x"] - prev["x"]) * t
            q["y"] = prev["y"] + (p["y"] - prev["y"]) * t
            q["flags"] = [f for f in p.get("flags", []) if f not in ("stop", "jump")]
            ext[-1] = dict(ext[-1])
            ext.append(q)
            return ext, False
        ext.append(p)
        past += L
        prev = p
    return ext, True


def _cut_leg(m, points, max_explore=8.0, max_seed=30.0, max_total=150.0):
    """Prefix of a planned route for one executor leg: known ground up to max_seed yards of seed ground
    or max_total yards, then at most max_explore yards of explore segments. Returns (points, full)."""
    if len(points) < 2:
        return list(points), True
    out = [dict(points[0])]
    used_total = used_exp = used_seed = 0.0
    for k in range(1, len(points)):
        p = points[k]
        a = out[-1]
        L = m.yd_dist(a["x"], a["y"], p["x"], p["y"])
        st = p.get("seg") or {}
        # round 18: a recorded line walked both ways (explore + noedge) is cut like seed ground, not like unknown ground
        # round 20: so is a segment of a demonstration line (trusted 'demo'), recorded one way or both ways
        is_exp = "explore" in p.get("flags", []) and not p.get("two_way") and p.get("trusted") != "demo"
        seedfrac = (st.get("seed", 0.0) / st["len"]) if st.get("len") else 0.0
        lim = max_total - used_total
        if is_exp:
            lim = min(lim, max_explore - used_exp)
        if seedfrac > 0.3:
            lim = min(lim, max_seed - used_seed)
        if lim <= 0.5:
            return out, False
        if L <= lim + 1e-6:
            out.append(dict(p))
            used_total += L
            if is_exp:
                used_exp += L
            used_seed += L * seedfrac
            continue
        t = lim / L
        q = dict(p)
        q["x"] = a["x"] + (p["x"] - a["x"]) * t
        q["y"] = a["y"] + (p["y"] - a["y"]) * t
        q["flags"] = [f for f in p.get("flags", []) if f != "stop"]
        out.append(q)
        return out, False
    return out, True


# ---------------------------------------------------------------------------
# trace extraction and seed import
# ---------------------------------------------------------------------------

def cmd_extract(args):
    """Extract every QuestieTrace session into data/nav/trace: trail_<char>_<name>.tsv (positions) and
    events_<char>_<name>.tsv (whitelisted events only, no arguments: nothing personal is stored).
    Round 16 (E.1): --list prints the sessions and writes nothing; --since / --only pick sessions; sessions whose
    tag matches data/nav/trace/exclude.tsv are never written (the program's own driven sessions)."""
    sys.path.insert(0, HERE)
    import questtrace as qt
    wtf = args.wtf or qt.DEFAULT_WTF
    since = parse_since(args.since) if getattr(args, "since", None) else None
    only = getattr(args, "only", None)
    listing = bool(getattr(args, "list", False))
    excl = load_trace_excludes()
    if not listing:
        os.makedirs(TRACEDIR, exist_ok=True)
    sessions = qt.load_sessions(wtf)
    n = 0
    skipped = 0
    for s in sessions:
        key = "%s:%s" % (s["file"], s["name"])
        tag = "%s_%s" % (s["file"], s["name"])
        tag = "".join(ch if (ch.isalnum() or ch in "-_") else "_" for ch in tag)
        why_not = extract_pick(tag, str(s.get("name") or ""), since, only, excl)
        if why_not is not None and not listing:
            skipped += 1
            print("%-40s skipped: %s" % (tag, why_not))
            continue
        info, sess = qt.get_session(wtf, key)
        ctx = qt.Context(sess)
        if listing:
            ts_ = [e["t"] for e in ctx.pos.entries if e.get("t") is not None]
            mids = []
            for e in ctx.pos.entries[::50]:
                m_, _ = ctx.map.at(e["t"])
                if m_ not in mids:
                    mids.append(m_)
            st_ = session_start(str(s.get("name") or "")) or session_start(tag)
            print("%-40s start %s duration %7.0f s rows %6d maps %s%s" % (
                tag, "%04d-%02d-%02d %02d:%02d" % st_ if st_ else "?", (ts_[-1] - ts_[0]) if ts_ else 0.0,
                len(ctx.pos.entries), ",".join(str(q) for q in mids), "  [%s]" % why_not if why_not else ""))
            n += 1
            continue
        rows = []
        for e in ctx.pos.entries:
            v = e.get("v")
            m, _ = ctx.map.at(e["t"])
            z, _ = ctx.zone.at(e["t"])
            sz, _ = ctx.subzone.at(e["t"])
            r = {"t": round(e["t"], 3), "mapId": m, "zone": z, "subzone": sz}
            if isinstance(v, dict):
                r["x"] = round(v["x"] * 100, 2)
                r["y"] = round(v["y"] * 100, 2)
            rows.append(r)
        write_tsv(os.path.join(TRACEDIR, "trail_%s.tsv" % tag), ["t", "mapId", "x", "y", "zone", "subzone"], rows)
        evs = [r for r in qt.event_rows(sess) if r["event"] in KEEP_EVENTS]
        write_tsv(os.path.join(TRACEDIR, "events_%s.tsv" % tag),
                  ["t", "event", "mapId", "x", "y", "subzone", "npc_id", "quest_id"], evs)
        print("%-40s trail %6d  events %5d" % (tag, len(rows), len(evs)))
        n += 1
    if listing:
        print("listed %d sessions (nothing written)" % n)
    else:
        print("extracted %d sessions into %s (%d skipped)" % (n, TRACEDIR, skipped))
    return 0


def _session_events(tag, tracedir=None):
    return read_tsv(os.path.join(tracedir or TRACEDIR, "events_%s.tsv" % tag))


def swim_stretches(m, samples):
    """Time windows of sustained movement at swim / backpedal speed (SWIM_V0..SWIM_V1 yd/s for at least
    SWIM_MIN_S, median of the moving pairs): the trace has no swimming flag, and the paladin's canal swim on
    2026-11-13 moved at 4.5-5.0 yd/s while running is about 7. Backpedalling is dropped too (harmless)."""
    pairs = []
    prev = None
    for (t, x, y, onmap, _m) in samples:
        if t is None or x is None or not onmap:
            prev = None
            continue
        if prev is not None and 0 < t - prev[0] <= 0.5:
            v = m.yd_dist(prev[1], prev[2], x, y) / (t - prev[0])
            pairs.append((prev[0], t, v))
        prev = (t, x, y)
    out = []
    i = 0
    n = len(pairs)
    while i < n:
        if not (SWIM_V0 <= pairs[i][2] <= SWIM_V1):
            i += 1
            continue
        j = i
        while j + 1 < n and pairs[j + 1][0] - pairs[j][1] <= 0.5 and \
                (SWIM_V0 - 0.8 <= pairs[j + 1][2] <= SWIM_V1 + 0.8):
            j += 1
        vs = sorted(p[2] for p in pairs[i:j + 1])
        if pairs[j][1] - pairs[i][0] >= SWIM_MIN_S and SWIM_V0 <= vs[len(vs) // 2] <= SWIM_V1:
            out.append((pairs[i][0] - 0.5, pairs[j][1] + 0.5))
        i = j + 1
    return out


def ghost_end(t0, t1, samples):
    """End of a ghost run that started at t0 (release) and ends at t1 at the latest."""
    sc = load_scales()
    buckets = {}
    prev = None
    for (t, x, y, onmap, mp) in samples:
        if t is None or t < t0 or t > t1 or x is None:
            prev = None
            continue
        try:
            sxy = sc.get(int(mp))
        except ValueError:
            sxy = None
        if prev is not None and sxy and prev[3] == mp and 0 < t - prev[0] <= 0.5:
            v = math.hypot((x - prev[1]) * sxy[0], (y - prev[2]) * sxy[1]) / (t - prev[0])
            if v > 3.0:
                buckets.setdefault(int(t // 10), []).append(v)
        prev = (t, x, y, mp)
    for k in sorted(buckets):
        vs = sorted(buckets[k])
        if len(vs) >= 8 and 6.0 <= vs[len(vs) // 2] <= 7.8:
            return k * 10.0
    return t1


# ---------------------------------------------------------------------------
# round 16: trace exclusions (E.1) and hudlog demonstrations (A)
# ---------------------------------------------------------------------------

PORTAL_HDR = ["t", "x0", "y0", "x1", "y1", "heading", "src", "note"]
DEMO_STAND_HDR = ["npc_id", "x", "y", "heading", "window", "src"]
TRAIL_HDR = ["t", "mapId", "x", "y", "zone", "subzone"]
DEMO_TRAIL_HDR = TRAIL_HDR + ["fl"]


def load_trace_excludes(path=None):
    """data/nav/trace/exclude.tsv (hand edited): `tag_or_prefix<TAB>reason` per line, '#' comments, an optional
    header line (first field tag_or_prefix / tag). Returns [(prefix, reason)]."""
    path = path or os.path.join(TRACEDIR, "exclude.tsv")
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for ln in f:
            ln = ln.rstrip("\r\n")
            if not ln.strip() or ln.lstrip().startswith("#"):
                continue
            p = ln.split("\t")
            key = p[0].strip()
            if not key or key.lower() in ("tag_or_prefix", "tag"):
                continue
            out.append((key, p[1].strip() if len(p) > 1 else ""))
    return out


def trace_excluded(tag, excl):
    """The reason when tag (a trail / session tag like char1_2026-11-14_19-30-00) is excluded, else None."""
    for (pre, why) in excl:
        if tag == pre or tag.startswith(pre):
            return why or "exclude.tsv"
    return None


def session_start(name):
    """(YYYY, mm, dd, HH, MM) from a QuestieTrace session name / trail tag (e.g. 2026-11-14_19-30-00), or None."""
    import re
    mt = re.search(r"(\d{4})-(\d{2})-(\d{2})(?:[_ T](\d{2})[-:](\d{2}))?", name or "")
    if not mt:
        return None
    return tuple(int(v) if v is not None else 0 for v in mt.groups())


def parse_since(text):
    """'YYYY-mm-dd[ HH:MM]' -> tuple comparable with session_start, or raises ValueError."""
    import re
    mt = re.match(r"^\s*(\d{4})-(\d{2})-(\d{2})(?:[ T_](\d{1,2}):(\d{2}))?\s*$", text or "")
    if not mt:
        raise ValueError("--since wants 'YYYY-mm-dd' or 'YYYY-mm-dd HH:MM', got %r" % text)
    return tuple(int(v) if v is not None else 0 for v in mt.groups())


def extract_pick(tag, name, since=None, only=None, excl=None):
    """E.1: why a session is NOT extracted (text) or None when it is. since: parse_since tuple; only: substring
    of the sanitized tag; excl: load_trace_excludes() list."""
    ex_ = trace_excluded(tag, excl or [])
    if ex_ is not None:
        return "excluded: %s" % ex_
    if only and only not in tag:
        return "not --only %s" % only
    if since is not None:
        st = session_start(name) or session_start(tag)
        if st is None:
            return "no date in the session name"
        if st < since:
            return "before --since"
    return None


def fit_scale(rows):
    """Least squares of world yards against map percent: worldb (east-west) on x, worlda (north-south) on y.
    rows: [(x, y, worlda, worldb)]. Returns {sx, sy, res_x, res_y, n} (residuals = max abs, yards) or None."""
    n = len(rows)
    if n < 2:
        return None

    def lsq(us, vs):
        mu = sum(us) / n
        mv = sum(vs) / n
        suu = sum((u - mu) ** 2 for u in us)
        if suu <= 1e-12:
            return None
        b = sum((u - mu) * (v - mv) for u, v in zip(us, vs)) / suu
        a = mv - b * mu
        res = max(abs(v - (a + b * u)) for u, v in zip(us, vs))
        return b, a, res
    fx = lsq([r[0] for r in rows], [r[3] for r in rows])
    fy = lsq([r[1] for r in rows], [r[2] for r in rows])
    if fx is None or fy is None:
        return None
    return {"sx": abs(fx[0]), "sy": abs(fy[0]), "res_x": fx[2], "res_y": fy[2], "n": n,
            "sign_x": 1 if fx[0] > 0 else -1, "sign_y": 1 if fy[0] > 0 else -1}


def read_hudlog(path):
    """hudlog CSV -> list of dicts (failed rows keep ok=0 and no position). Columns: ms ok counter x y heading speed
    flags1 flags2 mapid health target npc soft itype errtype errcount worlda worldb worldz fps cap_ms."""
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        rd = csv.DictReader(f)
        for r in rd:
            ms = ffloat(r.get("ms"))
            if ms is None:
                continue
            ok = (r.get("ok") or "").strip() == "1"
            x, y = ffloat(r.get("x")), ffloat(r.get("y"))
            mp = (r.get("mapid") or "").strip()
            f1 = parse_int_flags(r.get("flags1"))
            if not ok or x is None or y is None or not mp.isdigit() or f1 is None:
                out.append({"ms": ms, "ok": False})
                continue
            # round 17: f2 = FLAGS2 (target exists / hostile / dead, windows); None when the column is missing
            out.append({"ms": ms, "ok": True, "t": ms / 1000.0, "x": x, "y": y, "map": int(mp), "f1": f1,
                        "f2": parse_int_flags(r.get("flags2")),
                        "speed": ffloat(r.get("speed"), 0.0), "heading": ffloat(r.get("heading")),
                        "target": (r.get("target") or "0").strip() or "0", "npc": (r.get("npc") or "0").strip() or "0",
                        "wa": ffloat(r.get("worlda")), "wb": ffloat(r.get("worldb"))})
    return out


def _strip_src_rows(path, src):
    """Round 16b (demo --force): rewrite a TSV without the data rows whose src column equals src; every other line
    stays byte-for-byte. Returns the number of rows removed."""
    if not os.path.exists(path):
        return 0
    with open(path, "rb") as f:
        data = f.read()
    lines = data.split(b"\n")
    if not lines or not lines[0]:
        return 0
    hdr = lines[0].rstrip(b"\r").split(b"\t")
    if b"src" not in hdr:
        return 0
    k = hdr.index(b"src")
    keep = [lines[0]]
    gone = 0
    sb = src.encode("utf-8")
    for ln in lines[1:]:
        p = ln.rstrip(b"\r").split(b"\t")
        if not ln.startswith(b"#") and len(p) > k and p[k] == sb:
            gone += 1
            continue
        keep.append(ln)
    if gone:
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(b"\n".join(keep))
        os.replace(tmp, path)
    return gone


def demo_import(path, tag=None, dry_run=False, out=print, navroot=None, force=False):
    """Round 16 (A): a hand-walked hudlog demonstration -> trail_demo_<tag>.tsv (trace folder), step-downs
    (stepdown.tsv, src demo:<tag>), portals (portals.tsv), demonstrated stand points (demo_stands.tsv), the
    scale fit per map. Idempotent: the trail file is rewritten, the append-only files get rows of src demo:<tag>
    only when they hold none yet. Returns the summary dict (one entry per map)."""
    tag = tag or os.path.splitext(os.path.basename(path))[0]
    tag = "".join(ch if (ch.isalnum() or ch in "-_") else "_" for ch in tag)
    src = "demo:%s" % tag
    rows = read_hudlog(path)
    good = [r for r in rows if r["ok"]]
    summary = {"file": os.path.basename(path), "tag": tag, "rows": len(rows),
               "failed_rows": sum(1 for r in rows if not r["ok"]), "maps": {}, "dry_run": bool(dry_run)}
    if not good:
        out(json.dumps(summary, indent=1, sort_keys=True))
        return summary
    root = navroot or NAVROOT                   # tests pass their own folder
    tracedir = os.path.join(root, "trace")
    scales = load_scales(root)
    file_scales = set()
    for r_ in read_tsv(os.path.join(root, "scales.tsv")):
        try:
            file_scales.add(int(r_.get("map")))
        except (TypeError, ValueError):
            pass
    maps = []
    for r in good:
        if r["map"] not in maps:
            maps.append(r["map"])
    # scale fit per map (world yards against map percent)
    fits = {}
    for mp in maps:
        pts = [(r["x"], r["y"], r["wa"], r["wb"]) for r in good if r["map"] == mp and r["wa"] is not None and
               r["wb"] is not None]
        fits[mp] = fit_scale(pts) if len(pts) >= DEMO_FIT_MIN_ROWS else None
    navs = {}
    for mp in maps:
        if mp in scales:
            navs[mp] = NavMap(mp, mapdir=os.path.join(root, str(mp)), scale=scales[mp], create=not dry_run)
        elif fits[mp] is not None:
            navs[mp] = NavMap(mp, mapdir=os.path.join(root, str(mp)), scale=(fits[mp]["sx"], fits[mp]["sy"]),
                              create=not dry_run)
        else:
            navs[mp] = None
    for mp in maps:
        ms_ = {"rows_in": sum(1 for r in good if r["map"] == mp), "kept": 0,
               "dropped": {"dead_ghost": 0, "swim": 0, "carried": 0}, "thinned": 0, "carried_stretches": [],
               "teleports": [], "stepdowns": {}, "stand_points": [], "breaks": {}}
        f = fits[mp]
        if f is not None:
            cfg = scales.get(mp)
            ms_["scale_fit"] = {"sx": round(f["sx"], 3), "sy": round(f["sy"], 3), "res_x_yd": round(f["res_x"], 3),
                                "res_y_yd": round(f["res_y"], 3), "rows": f["n"],
                                "configured": list(cfg) if cfg else None,
                                "diff_pct": [round(100.0 * (f["sx"] - cfg[0]) / cfg[0], 2),
                                             round(100.0 * (f["sy"] - cfg[1]) / cfg[1], 2)] if cfg else None,
                                "in_scales_tsv": mp in file_scales}
        else:
            ms_["scale_fit"] = None
        summary["maps"][str(mp)] = ms_
    # per row: drop reason (dead / ghost, swimming, carried)
    n = len(rows)
    drop = [None] * n
    for k, r in enumerate(rows):
        if not r["ok"]:
            drop[k] = "failed"
        elif r["f1"] & ((1 << F1_DEAD) | (1 << F1_GHOST)):
            drop[k] = "dead_ghost"
        elif r["f1"] & ((1 << F1_SWIM) | (1 << F1_SUBMERGED)):
            drop[k] = "swim"

    def yd(mp, a, b):
        m_ = navs.get(mp)
        if m_ is None:
            return math.hypot(a["x"] - b["x"], a["y"] - b["y"])
        return m_.yd_dist(a["x"], a["y"], b["x"], b["y"])
    moving_bit = 0x4000
    combat_bit = 1 << F1_COMBAT
    combat_rows = 0

    def moving_at(k_):
        """Round 16b (2026-11-16, demo_1116_paxton.csv): while IN_COMBAT the client gives the addon no speed (it
        writes 0, MOVING clear) although the character runs on: then the position change to the previous good row
        of the same map decides; otherwise speed > 0 or MOVING."""
        r_ = rows[k_]
        if r_["f1"] & combat_bit:
            if k_ > 0 and rows[k_ - 1]["ok"] and rows[k_ - 1]["map"] == r_["map"]:
                return yd(r_["map"], r_, rows[k_ - 1]) >= DEMO_STILL_YD
            return False
        return r_["speed"] > 0.0 or bool(r_["f1"] & moving_bit)

    def carry_row(k_):
        # a carried row: speed 0, MOVING clear and IN_COMBAT clear (in combat speed / MOVING say nothing)
        r_ = rows[k_]
        return r_["ok"] and drop[k_] is None and not (r_["f1"] & combat_bit) and r_["speed"] <= 0.0 and \
            not (r_["f1"] & moving_bit)
    for k_ in range(n):
        if rows[k_]["ok"] and rows[k_]["f1"] & combat_bit:
            combat_rows += 1
    k = 0
    while k < n:
        r = rows[k]
        if not carry_row(k):
            k += 1
            continue
        j = k
        while j + 1 < n and carry_row(j + 1) and rows[j + 1]["map"] == r["map"]:
            j += 1
        dur = rows[j]["t"] - r["t"]
        disp = max(yd(r["map"], r, rows[q]) for q in range(k, j + 1))
        if dur >= DEMO_CARRY_S and disp >= DEMO_CARRY_YD:
            for q in range(k, j + 1):
                drop[q] = "carried"
            summary["maps"][str(r["map"])]["carried_stretches"].append(
                "t=%.2f..%.2f s %.4f,%.4f -> %.4f,%.4f (%.1f yd, %d rows)" % (
                    r["t"], rows[j]["t"], r["x"], r["y"], rows[j]["x"], rows[j]["y"],
                    yd(r["map"], r, rows[j]), j - k + 1))
        k = j + 1
    summary["combat_rows"] = combat_rows       # round 16b: rows with IN_COMBAT (speed unreadable there)
    # portals: consecutive good samples (no failed row between), same map, <= PORTAL_MAX_DT_S apart, >= PORTAL_MIN_YD
    teleport_after = set()      # index of the first row after a teleport
    portals = {}
    taxi_bits = (1 << F1_TAXI) | (1 << F1_FLYING)

    def taxi_near(k_):
        """Round 17: ON_TAXI or FLYING on any good row within PORTAL_TAXI_S before the step (row k_-1) or after it
        (row k_): a gryphon landing (Lakeshire, demo_1116_d.csv t=9559.90: 7.8 yd in 0.05 s, the row before still
        ON_TAXI) is a trail break, not a portal."""
        lo = rows[k_ - 1]["ms"] - PORTAL_TAXI_S * 1000.0
        hi = rows[k_]["ms"] + PORTAL_TAXI_S * 1000.0
        q = k_ - 1
        while q >= 0 and rows[q]["ms"] >= lo:
            if rows[q]["ok"] and rows[q]["f1"] & taxi_bits:
                return True
            q -= 1
        q = k_
        while q < n and rows[q]["ms"] <= hi:
            if rows[q]["ok"] and rows[q]["f1"] & taxi_bits:
                return True
            q += 1
        return False
    for k in range(1, n):
        a, b = rows[k - 1], rows[k]
        if not (a["ok"] and b["ok"]) or a["map"] != b["map"]:
            continue
        if b["t"] - a["t"] > PORTAL_MAX_DT_S or b["t"] - a["t"] < 0:
            continue
        d = yd(a["map"], a, b)
        if d < PORTAL_MIN_YD:
            continue
        bad = (1 << F1_FALLING) | (1 << F1_DEAD) | (1 << F1_GHOST)
        tx_ = taxi_near(k)
        if not moving_at(k - 1) or (a["f1"] & bad) or (b["f1"] & bad) or tx_:
            summary["maps"][str(a["map"])].setdefault("jumps_not_portals", []).append(
                "t=%.2f %.1f yd (moving=%d falling/dead before=%d after=%d taxi/flying within %.0f s=%d)" % (
                    a["t"], d, int(moving_at(k - 1)), int(bool(a["f1"] & bad)), int(bool(b["f1"] & bad)),
                    PORTAL_TAXI_S, int(tx_)))
            teleport_after.add(k)       # still a break in the trail: never a chord across the jump
            continue
        # heading: travel direction over the last PORTAL_HEAD_YD before the jump
        hd = None
        q = k - 1
        while q - 1 >= 0 and rows[q - 1]["ok"] and rows[q - 1]["map"] == a["map"]:
            q -= 1
            if yd(a["map"], rows[q], a) >= PORTAL_HEAD_YD:
                break
        m_ = navs.get(a["map"])
        if q < k - 1 and m_ is not None:
            hd = m_.bearing_to((rows[q]["x"], rows[q]["y"]), (a["x"], a["y"]))
        teleport_after.add(k)
        portals.setdefault(a["map"], []).append((a, b, d, hd))
        summary["maps"][str(a["map"])]["teleports"].append(
            "t=%.2f %.4f,%.4f -> %.4f,%.4f %.1f yd in %.2f s heading %s" % (
                a["t"], a["x"], a["y"], b["x"], b["y"], d, b["t"] - a["t"], "-" if hd is None else "%.0f" % hd))
    # kept stretches: runs of kept rows; a break before row k when anything between (failed / dropped rows, map
    # change, teleport)
    segs = []
    cur = []
    brk_why = []
    prev_k = None
    for k in range(n):
        if drop[k] is not None:
            if rows[k]["ok"]:
                summary["maps"][str(rows[k]["map"])]["dropped"][drop[k]] += 1
            continue
        why = None
        if prev_k is not None:
            if prev_k != k - 1:
                kinds = sorted(set(drop[q] for q in range(prev_k + 1, k)))
                why = "+".join(kinds)
            elif rows[k]["map"] != rows[prev_k]["map"]:
                why = "mapchange"
            elif k in teleport_after:
                why = "portal"
            elif rows[k]["t"] - rows[prev_k]["t"] > 1.0:
                why = "gap"
        if why is not None and cur:
            segs.append(cur)
            brk_why.append(why)
            cur = []
        cur.append(k)
        prev_k = k
    if cur:
        segs.append(cur)
    # thinning: about one row per DEMO_STEP_S while the position changes; the first and last row of every kept
    # stretch, and the first / last row of every stop, always stay
    trail = []
    for si, seg in enumerate(segs):
        if si > 0:
            a, b = rows[segs[si - 1][-1]], rows[seg[0]]
            trail.append({"t": "%.3f" % ((a["t"] + b["t"]) / 2.0), "mapId": b["map"], "x": "", "y": "", "zone": "",
                          "subzone": "", "fl": "brk:%s" % brk_why[si - 1]})
            ms_b = summary["maps"][str(b["map"])]["breaks"]
            ms_b[brk_why[si - 1]] = ms_b.get(brk_why[si - 1], 0) + 1
        last = None
        for qi, k in enumerate(seg):
            r = rows[k]
            keep = qi == 0 or qi == len(seg) - 1
            if not keep and last is not None:
                mv = yd(r["map"], r, rows[last])
                still_next = yd(r["map"], r, rows[seg[qi + 1]]) < DEMO_STILL_YD
                still_here = yd(r["map"], r, rows[seg[qi - 1]]) < DEMO_STILL_YD
                if r["t"] - rows[last]["t"] >= DEMO_STEP_S - 0.011 and mv >= DEMO_STILL_YD:
                    keep = True
                elif still_next and not still_here and mv >= DEMO_STILL_YD:
                    keep = True         # a stop begins here
                elif still_here and not still_next and r["t"] - rows[last]["t"] >= DEMO_STEP_S - 0.011:
                    keep = True         # a stop ends here
            if keep:
                trail.append({"t": "%.3f" % r["t"], "mapId": r["map"], "x": "%.4f" % r["x"], "y": "%.4f" % r["y"],
                              "zone": "", "subzone": "", "fl": "0x%X" % r["f1"]})
                summary["maps"][str(r["map"])]["kept"] += 1
                last = k
            else:
                summary["maps"][str(r["map"])]["thinned"] += 1
    # step-downs from the full-rate kept stretches (the classification ingest_walk uses)
    sd_rows = {}
    for seg in segs:
        mp = rows[seg[0]]["map"]
        m_ = navs.get(mp)
        if m_ is None:
            continue
        ers = []
        for qi, k in enumerate(seg):
            r = rows[k]
            # round 16b: in combat the speed is unreadable (0): None lets falling_rows judge by displacement
            ers.append({"ms": r["ms"], "x": r["x"], "y": r["y"], "flags1": r["f1"],
                        "speed": None if r["f1"] & combat_bit else r["speed"], "keys": "",
                        "cycle_ms": (r["ms"] - rows[seg[qi - 1]]["ms"]) if qi > 0 else 50.0})
        eps, _places = detect_stepdowns(m_, ers)
        for e in eps:
            sd_rows.setdefault(mp, []).append(e)
            st_ = summary["maps"][str(mp)]["stepdowns"]
            st_[e["kind"]] = st_.get(e["kind"], 0) + 1
    # demonstrated stand points (round 17, README to-do 10): an NPC window (column npc) seen in a kept stretch is a
    # row window=1 with the position and heading of the row where that window FIRST shows that NPC id (the same id
    # seen again within DEMO_WIN_GAP_S is the same window); a stop of DEMO_STAND_S or more without any window is a
    # row window=0 for its target only when FLAGS2 says on every row of the stop with that target: not hostile, not
    # dead (bits 1 / 2; fights left rows of hostile creatures; unknown flags = no row); its position is the
    # last row of the stop (as in round 16, so the stand points already in use do not move), its heading that of
    # the first row of the stop with that target (facing the NPC on arrival, not the moment of leaving)
    stands = {}
    nskip = {"hostile_or_dead": 0, "flags_unknown": 0}

    def add_stand(mp_, npc_, r_, win_, why_):
        stands.setdefault(mp_, []).append([npc_, "%.4f" % r_["x"], "%.4f" % r_["y"],
                                           "" if r_["heading"] is None else "%.1f" % r_["heading"], win_, src])
        summary["maps"][str(mp_)]["stand_points"].append("npc %s at %.4f,%.4f t=%.2f s window=%s (%s)" % (
            npc_, r_["x"], r_["y"], r_["t"], win_, why_))
    for seg in segs:
        mp = rows[seg[0]]["map"]
        seen_win = {}       # npc id -> time it was last seen in the npc column
        for k in seg:
            r = rows[k]
            npc = r["npc"]
            if npc in ("0", ""):
                continue
            if npc not in seen_win or r["t"] - seen_win[npc] > DEMO_WIN_GAP_S:
                add_stand(mp, npc, r, "1", "window first shows it")
            seen_win[npc] = r["t"]
        qi = 0
        while qi < len(seg):
            r0 = rows[seg[qi]]
            qj = qi
            while qj + 1 < len(seg) and yd(mp, rows[seg[qj + 1]], r0) <= DEMO_STAND_MOVE_YD:
                qj += 1
            r1 = rows[seg[qj]]
            stop = [rows[seg[q]] for q in range(qi, qj + 1)]
            tgt = r1["target"]
            if r1["t"] - r0["t"] >= DEMO_STAND_S and tgt not in ("0", "") and \
                    not any(q["npc"] not in ("0", "") for q in stop):
                withq = [q for q in stop if q["target"] == tgt]
                if any(q.get("f2") is None for q in withq):
                    nskip["flags_unknown"] += 1
                elif all(not (q["f2"] & 6) for q in withq):
                    rs_ = dict(r1)
                    rs_["heading"] = withq[0]["heading"]
                    add_stand(mp, tgt, rs_, "0", "stop %.1f s, target not hostile, not dead" % (
                        r1["t"] - r0["t"]))
                else:
                    nskip["hostile_or_dead"] += 1
            qi = qj + 1
    summary["stops_skipped"] = nskip
    # write
    written = {"trail": None, "stepdowns": {}, "portals": {}, "stands": {}, "scales": [], "removed": {}}
    if not dry_run and force:
        # round 16b: --force: this tag's rows leave stepdown.tsv / portals.tsv / demo_stands.tsv of its maps first
        for mp in maps:
            m_ = navs.get(mp)
            if m_ is None:
                continue
            for fn in ("stepdown.tsv", "portals.tsv", "demo_stands.tsv"):
                g_ = _strip_src_rows(m_.path(fn), src)
                if g_:
                    written["removed"]["%d/%s" % (mp, fn)] = g_
    if not dry_run:
        os.makedirs(tracedir, exist_ok=True)
        tp = os.path.join(tracedir, "trail_demo_%s.tsv" % tag)
        write_tsv(tp, DEMO_TRAIL_HDR, trail)
        written["trail"] = tp
        for mp in maps:
            if mp not in file_scales and fits[mp] is not None:
                append_tsv(os.path.join(root, "scales.tsv"), ["map", "sx", "sy", "note"],
                           [[str(mp), "%.3f" % fits[mp]["sx"], "%.3f" % fits[mp]["sy"],
                             "fitted from HUD world coords, %s" % os.path.basename(path)]])
                file_scales.add(mp)
                written["scales"].append(mp)
            m_ = navs.get(mp)
            if m_ is None:
                continue
            if sd_rows.get(mp) and not any(r_.get("src") == src for r_ in read_tsv(m_.path("stepdown.tsv"))):
                for e in sd_rows[mp]:
                    m_.log_stepdown(e["x0"], e["y0"], e["x1"], e["y1"], e["ms"], e["heading"], src, e["kind"],
                                    e["longest_ms"])
                written["stepdowns"][str(mp)] = len(sd_rows[mp])
            if portals.get(mp):
                have = set((r_.get("src"), r_.get("x0"), r_.get("y0")) for r_ in read_tsv(m_.path("portals.tsv")))
                new = []
                for (a, b, d, hd) in portals[mp]:
                    if hd is None:
                        continue
                    key = (src, "%.4f" % a["x"], "%.4f" % a["y"])
                    if key in have:
                        continue
                    new.append(["%.3f" % now_s(), "%.4f" % a["x"], "%.4f" % a["y"], "%.4f" % b["x"], "%.4f" % b["y"],
                                "%.1f" % hd, src,
                                "hudlog %s t=%.2f s: %.1f yd in %.2f s, same map; checked: moving before, not "
                                "falling / dead / ghost before or after, no ON_TAXI / FLYING within %.0f s" % (
                                    os.path.basename(path), a["t"], d, b["t"] - a["t"], PORTAL_TAXI_S)])
                if new:
                    append_tsv(m_.path("portals.tsv"), PORTAL_HDR, new)
                written["portals"][str(mp)] = len(new)
            if stands.get(mp) and not any(r_.get("src") == src for r_ in read_tsv(m_.path("demo_stands.tsv"))):
                append_tsv(m_.path("demo_stands.tsv"), DEMO_STAND_HDR, stands[mp])
                written["stands"][str(mp)] = len(stands[mp])
    summary["written"] = written
    out(json.dumps(summary, indent=1, sort_keys=True))
    return summary


def listed_positions(m):
    """npc_id -> [(x, y)] from the positions column of the map's targets.tsv ({} when the map has no NPC table)."""
    out = {}
    for r in read_tsv(m.path("targets.tsv")):
        nid = str(r.get("npc_id") or "").strip()
        for part in (r.get("positions") or "").split(";"):
            v = [ffloat(q) for q in part.split(",")]
            if nid and len(v) == 2 and None not in v:
                out.setdefault(nid, []).append((v[0], v[1]))
    return out


def pick_demo_rows(m, rows, listed):
    """Round 17 (README to-do 10): the stand rows of ONE NPC and ONE demonstration (file order) -> the rows that may
    be used, best first. listed = the NPC's listed positions (may be empty: unknown). A row farther than
    DEMO_FAR_YD from every listed position is never chosen and hides nothing. The last window=1 row wins; without
    one, the last window=0 row within DEMO_WEAK_YD of a listed position (weak: no window was opened there). With no
    listed position known, every window=0 row is returned, newest first (stand_options checks it against the
    position it plans for)."""
    if listed:
        def dmin(s):
            return min(m.yd_dist(s["x"], s["y"], a, b) for (a, b) in listed)
        rows = [s for s in rows if dmin(s) <= DEMO_FAR_YD]
    w1 = [s for s in rows if s["window"]]
    if w1:
        return [w1[-1]]
    w0 = list(reversed(rows))
    if listed:
        w0 = [s for s in w0 if dmin(s) <= DEMO_WEAK_YD]
        return w0[:1]
    return w0


def load_demo_stands(m, listed=None):
    """npc_id -> [{x, y, facing, src 'demo', window, weak, demo}] from demo_stands.tsv. Round 17: per NPC and
    demonstration (src) the rows pick_demo_rows keeps (listed positions from targets.tsv unless given); window=1
    demonstrations first, then window=0 (weak) ones, newest file rows first within each. Old rows (heading = the
    heading when leaving) load as before; the heading is not used by the driver."""
    if listed is None:
        listed = listed_positions(m)
    groups = {}
    order = []
    for k, r in enumerate(read_tsv(m.path("demo_stands.tsv"))):
        x, y = ffloat(r.get("x")), ffloat(r.get("y"))
        nid = str(r.get("npc_id") or "").strip()
        if x is None or y is None or not nid:
            continue
        key = (nid, r.get("src") or "")
        if key not in groups:
            order.append(key)
            groups[key] = []
        w = (r.get("window") or "0").strip() == "1"
        groups[key].append({"x": x, "y": y, "facing": ffloat(r.get("heading")), "src": "demo", "t": 0.0,
                            "window": w, "weak": not w, "demo": r.get("src") or "", "row": k})
    picked = {}
    for key in order:
        for s in pick_demo_rows(m, groups[key], listed.get(key[0], [])):
            picked.setdefault(key[0], []).append(s)
    out = {}
    for nid, lst in picked.items():
        lst.sort(key=lambda s: (0 if s["window"] else 1, -s["row"]))
        out[nid] = lst
    return out


def demo_stand_lines(m, listed=None):
    """Round 17: status lines about the demonstrated stand points of map m: NPCs with a window=1 stand, NPCs whose
    only stand is weak (window=0), and the weak ones inside a levels zone (the first live walk there finds out)."""
    if listed is None:
        listed = listed_positions(m)
    ds = load_demo_stands(m, listed)
    w1 = sorted(k for k, v in ds.items() if v and v[0]["window"])
    wk = sorted(k for k, v in ds.items() if v and not v[0]["window"])
    out = ["demonstrated stand points (demo_stands.tsv): %d NPC(s) with a window (window=1), %d only weak "
           "(window=0: stood there with the NPC targeted, no window opened)" % (len(w1), len(wk))]
    m.ensure()
    for nid in wk:
        s = ds[nid][0]
        z = m.in_levels(s["x"], s["y"])
        if nid in listed or z is not None:
            out.append("  weak stand npc %s at %.4f,%.4f (%s)%s" % (
                nid, s["x"], s["y"], s["demo"], "; inside levels zone '%s': proof for the planner, but no window was "
                "ever opened there" % ((z.get("reason") or "levels")[:40]) if z is not None else ""))
    return out


HOP_HDR = ["x0", "y0", "x1", "y1", "src", "evidence", "air_ms", "lat_yd", "dir", "pass_src", "pass_t", "note"]


def stepdown_hop_key(r):
    """Key of a stepdown.tsv row in stepdown_hops.tsv: the coordinate strings as written, and src."""
    return tuple((r.get(k) or "").strip() for k in ("x0", "y0", "x1", "y1", "src"))


def hop_air_ok(r):
    """Round 17: a step-down row with level-hop airtime: one FALLING run (ms = longest_ms) of HOP_MIN_MS..HOP_MAX_MS."""
    ms, lo = ffloat(r.get("ms")), ffloat(r.get("longest_ms"))
    if ms is None:
        return False
    if lo is not None and abs(ms - lo) > 1.0:
        return False
    return HOP_MIN_MS <= ms <= HOP_MAX_MS


def _proj_on_poly(ps, k, px, py):
    """Point (px, py) projected on segment k..k+1 of the pass ps: (distance, parameter k + f, projected point)."""
    ax, ay, bx, by = ps[k][0], ps[k][1], ps[k + 1][0], ps[k + 1][1]
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    f = 0.0 if L2 < 1e-12 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    qx, qy = ax + f * dx, ay + f * dy
    return math.hypot(px - qx, py - qy), k + f, (qx, qy)


def hop_pass_track(ps, ax, ay, bx, by, h, search=None):
    """Round 17b: the best clean track of the pass ps over the chord a-b (yards, heading h), or None. A track: the
    take-off point a and the landing point b both projected onto the polyline of the pass (within `search`,
    default HOP_SEARCH_YD), the pass running between the two projections along the chord or against it (within
    HOP_DEG), no row of the segments from the one projection to the other FALLING. Its lat = the largest of: the
    distances of a and b from the polyline and the distances of every pass row strictly between the two
    projections from the chord. The track with the smallest lat is returned as {lat, dir ('down' = along the
    chord, 'up' = against it), t0, k0, k1, tag}; evidence needs lat <= HOP_TRACK_YD (find_hops)."""
    search = HOP_SEARCH_YD if search is None else search
    n = len(ps)
    if n < 2:
        return None
    pa, pb = [], []
    x0_, x1_, y0_, y1_ = min(ax, bx) - search, max(ax, bx) + search, min(ay, by) - search, max(ay, by) + search
    for k in range(n - 1):
        if max(ps[k][0], ps[k + 1][0]) < x0_ or min(ps[k][0], ps[k + 1][0]) > x1_ or \
                max(ps[k][1], ps[k + 1][1]) < y0_ or min(ps[k][1], ps[k + 1][1]) > y1_:
            continue
        da = _proj_on_poly(ps, k, ax, ay)
        if da[0] <= search:
            pa.append(da)
        db = _proj_on_poly(ps, k, bx, by)
        if db[0] <= search:
            pb.append(db)
    best = None
    for (dA, sA, qA) in pa:
        for (dB, sB, qB) in pb:
            if abs(sB - sA) < 1e-9:
                continue
            down = sB > sA
            vx, vy = (qB[0] - qA[0], qB[1] - qA[1]) if down else (qA[0] - qB[0], qA[1] - qB[1])
            if math.hypot(vx, vy) < 0.1:
                continue
            hp = math.degrees(math.atan2(vy, vx)) % 360.0
            if abs((hp - h + 180.0) % 360.0 - 180.0) > HOP_DEG:
                continue
            lo, hi = min(sA, sB), max(sA, sB)
            k0, k1 = int(math.floor(lo)), min(n - 1, int(math.floor(hi)) + 1)
            if any(ps[k][2] for k in range(k0, k1 + 1)):
                continue
            lat = max(dA, dB)
            for k in range(k0 + 1, k1 + 1):
                if lo < k < hi:
                    lat = max(lat, dist_pt_seg(ps[k][0], ps[k][1], ax, ay, bx, by))
            if best is None or lat < best["lat"]:
                best = {"lat": lat, "dir": "down" if down else "up", "t0": ps[k0][4], "k0": k0, "k1": k1,
                        "tag": ps[k0][3]}
    return best


def find_hops(m, passes, sd_rows=None):
    """Round 17 / 17b (README to-do 13): which `drop` rows of stepdown.tsv recorded from a demonstration (src
    demo:...) are hops on level ground, from positive evidence only (never from airtime alone: walking off a ledge
    has the same airtime). Executor rows (exec:...) are never reclassified: the program crossed those itself.
    (i) 'pass': another flagged pass (a demo trail of this map; passes = [[(wx, wy, falling, tag, t)]]) went over
        the same strip of ground without FALLING: hop_pass_track with lat <= HOP_TRACK_YD (both chord ends within
        0.5 yd of the polyline of the pass, every pass row between their projections within 0.5 yd of the chord,
        direction within HOP_DEG either way). A real ledge can neither be walked down without falling nor walked
        up. FALLING is judged on the rows of the 0.2 s demo trail (the full-rate hudlog rows are not at hand in
        seed_import); the pass that made the row is never clean (a drop is a FALLING run of 300 ms or more and the
        trail keeps a row inside every such run).
    (ii) 'both_ways': the row has level-hop airtime (hop_air_ok) and another demo row lies over the same place in
        the opposite direction (within HOP_DEG; each chord's middle within HOP_TRACK_YD of the other chord) also
        with it: hopping up a ledge lands earlier, hopping down it later.
    Rows with an end inside a levels zone are not judged. Returns (rows for stepdown_hops.tsv, stats); the stats
    hold `rejected_lat_bins`: per 0.25 yd, the best lat of clean tracks found within HOP_SEARCH_YD that missed
    HOP_TRACK_YD (reported only)."""
    if sd_rows is None:
        sd_rows = read_tsv(m.path("stepdown.tsv"))
    lvl = any(sh.get("cat") == "levels" for sh in m.read_nogo())
    cell = 2.0
    hsh = {}
    for pi, ps in enumerate(passes):
        for q in ps:
            hsh.setdefault((int(q[0] // cell), int(q[1] // cell)), set()).add(pi)
    drops = []
    nexec = 0
    for r in sd_rows:
        if (r.get("kind") or "step").strip() != "drop":
            continue
        if not (r.get("src") or "").startswith("demo:"):
            nexec += 1
            continue
        v = [ffloat(r.get(k)) for k in ("x0", "y0", "x1", "y1")]
        if None in v:
            continue
        if lvl and (m.in_levels(v[0], v[1]) is not None or m.in_levels(v[2], v[3]) is not None):
            continue
        a, b = m.to_yd(v[0], v[1]), m.to_yd(v[2], v[3])
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if L < 0.2:
            continue
        drops.append({"r": r, "a": a, "b": b, "L": L,
                      "h": math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 360.0})

    def adiff(p, q):
        return abs((p - q + 180.0) % 360.0 - 180.0)
    out = {}
    rej = {}
    for d in drops:
        (ax, ay), (bx, by), h = d["a"], d["b"], d["h"]
        cand = set()
        for i in range(int((min(ax, bx) - HOP_SEARCH_YD) // cell), int((max(ax, bx) + HOP_SEARCH_YD) // cell) + 1):
            for j in range(int((min(ay, by) - HOP_SEARCH_YD) // cell),
                           int((max(ay, by) + HOP_SEARCH_YD) // cell) + 1):
                cand |= hsh.get((i, j), set())
        best = None
        for pi in sorted(cand):
            tr = hop_pass_track(passes[pi], ax, ay, bx, by, h)
            if tr is not None and (best is None or tr["lat"] < best["lat"]):
                best = tr
        if best is None:
            continue
        if best["lat"] <= HOP_TRACK_YD:
            tag = best["tag"]
            out[stepdown_hop_key(d["r"])] = [
                "pass", d["r"].get("longest_ms") or d["r"].get("ms") or "", "%.2f" % best["lat"], best["dir"],
                "demo:%s" % tag[5:] if tag.startswith("demo_") else tag, "%.3f" % best["t0"],
                "clean pass %s the chord, rows %d..%d of the 0.2 s trail, no FALLING" % (
                    best["dir"], best["k0"], best["k1"])]
        else:
            b_ = "%.2f" % (math.floor(best["lat"] / 0.25) * 0.25)
            rej[b_] = rej.get(b_, 0) + 1
    band = [d for d in drops if hop_air_ok(d["r"])]
    for d in band:
        if stepdown_hop_key(d["r"]) in out:
            continue
        for e in band:
            if e is d or adiff(d["h"], e["h"] + 180.0) > HOP_DEG:
                continue
            mdx, mdy = (d["a"][0] + d["b"][0]) / 2.0, (d["a"][1] + d["b"][1]) / 2.0
            mex, mey = (e["a"][0] + e["b"][0]) / 2.0, (e["a"][1] + e["b"][1]) / 2.0
            l1 = dist_pt_seg(mdx, mdy, e["a"][0], e["a"][1], e["b"][0], e["b"][1])
            l2 = dist_pt_seg(mex, mey, d["a"][0], d["a"][1], d["b"][0], d["b"][1])
            if l1 <= HOP_TRACK_YD and l2 <= HOP_TRACK_YD:
                out[stepdown_hop_key(d["r"])] = [
                    "both_ways", d["r"].get("longest_ms") or d["r"].get("ms") or "", "%.2f" % max(l1, l2), "both",
                    e["r"].get("src") or "", "",
                    "opposite hop %s,%s -> %s,%s, airtimes %s / %s ms" % (
                        e["r"].get("x0"), e["r"].get("y0"), e["r"].get("x1"), e["r"].get("y1"),
                        d["r"].get("ms"), e["r"].get("ms"))]
                break
    rows = []
    for d in drops:
        k = stepdown_hop_key(d["r"])
        if k in out:
            rows.append(list(k) + out[k])
    st = {"drops_judged": len(drops), "drops_not_demo": nexec, "hops": len(rows),
          "by_evidence": dict((ev, sum(1 for q in rows if q[5] == ev)) for ev in ("pass", "both_ways")),
          "drops_in_hop_band": len(band),
          "drops_in_hop_band_without_evidence": sum(1 for d in band if stepdown_hop_key(d["r"]) not in out),
          "rejected_lat_bins": dict(sorted(rej.items(), key=lambda kv: float(kv[0])))}
    return rows, st


def seed_import(m, quiet=False, tracedir=None):
    """Build seed.tsv and seed_spots.tsv for map m from data/nav/trace (tracedir: tests). Returns a stats dict."""
    tracedir = tracedir or TRACEDIR
    shapes = m.read_nogo()
    # water shapes of nogo.tsv are tested exactly (in_nogo), observations and masks by cell
    water_known = set()
    for r in read_tsv(m.path("water.tsv")):
        x, y, rr = ffloat(r.get("x")), ffloat(r.get("y")), ffloat(r.get("r_yd"), 0.6)
        if x is not None and y is not None:
            wx, wy = m.to_yd(x, y)
            m._disc(water_known, wx, wy, max(rr, 0.5))
    for r in read_tsv(m.path("water_mask.tsv")):
        x, y = ffloat(r.get("x")), ffloat(r.get("y"))
        if x is not None and y is not None:
            water_known.add(m.cell_of(x, y))
    stats = {"sessions_used": [], "samples_on_map": 0, "kept": 0,
             "drop": {"nopos": 0, "ghost": 0, "predeath": 0, "flight": 0, "taxi": 0, "jump": 0, "swim": 0,
                      "water": 0, "nogo": 0},
             "segment_breaks": {"gap": 0, "jump": 0, "loading": 0, "filter": 0, "demo": 0}, "spots": 0,
             "sessions_excluded": [], "trace_portals": [], "demo_samples_kept": 0}
    out_rows = []
    spot_rows = []
    files = sorted(glob.glob(os.path.join(tracedir, "trail_*.tsv")))
    excl = load_trace_excludes(os.path.join(tracedir, "exclude.tsv"))
    portal_rows = []
    fl_passes = []
    for fn in files:
        tag = os.path.basename(fn)[6:-4]
        ex_ = trace_excluded(tag, excl)
        if ex_ is not None:
            # round 16 (E.1): sessions the program drove itself are not the user's recorded walks
            stats["sessions_excluded"].append("%s (%s)" % (tag, ex_))
            continue
        trail = read_tsv(fn)
        on = [r for r in trail if str(r.get("mapId")) == str(m.mapid)]
        if not on:
            continue
        stats["sessions_used"].append(tag)
        # round 16: a hudlog demonstration trail (`demo`) carries FLAGS1 in column fl: swimming, death and carried
        # stretches are already left out there (rows with an empty position and fl=brk:<why> mark the breaks), the
        # INDOORS bit goes into seed.tsv, and the speed-based swim guess is not used (it would take steep ramps
        # and stairs, where the speed in the plane drops, for swimming)
        has_fl = bool(trail) and "fl" in trail[0]
        evs = _session_events(tag, tracedir)
        # death / ghost windows: a PLAYER_ALIVE together with a loading screen and no
        # PLAYER_ENTERING_WORLD at the same moment = spirit released (teleport to a graveyard);
        # ghost until the next PLAYER_ALIVE without a loading screen.
        times_by = {}
        for e in evs:
            t = ffloat(e.get("t"))
            if t is None:
                continue
            times_by.setdefault(e["event"], []).append(t)

        def near(evname, t, tol=1.0):
            return any(abs(t2 - t) <= tol for t2 in times_by.get(evname, []))
        alive = sorted(times_by.get("PLAYER_ALIVE", []))
        ghost_windows = []
        deaths = []
        i = 0
        while i < len(alive):
            t = alive[i]
            if near("LOADING_SCREEN_ENABLED", t) and not near("PLAYER_ENTERING_WORLD", t, 0.2):
                deaths.append(t)
                end = None
                for t2 in alive[i + 1:]:
                    if not near("LOADING_SCREEN_ENABLED", t2) and not near("PLAYER_ENTERING_WORLD", t2, 0.2):
                        end = t2
                        break
                ghost_windows.append((t, end if end is not None else 1e18))
            i += 1
        # samples
        samples = []
        fls = []
        for r in trail:
            t = ffloat(r.get("t"))
            x, y = ffloat(r.get("x")), ffloat(r.get("y"))
            onmap = str(r.get("mapId")) == str(m.mapid)
            samples.append((t, x, y, onmap, str(r.get("mapId"))))
            fls.append((r.get("fl") or "").strip() if has_fl else "")
        if has_fl:
            # round 17: flagged passes for the hop evidence (find_hops): runs of rows on this map between breaks
            cur_p = []
            prev_p = None
            for (t, x, y, onmap, _m), fl_ in zip(samples, fls):
                f_ = parse_int_flags(fl_) if not fl_.startswith("brk") else None
                if f_ is None or not onmap or x is None or t is None:
                    if len(cur_p) >= 2:
                        fl_passes.append(cur_p)
                    cur_p, prev_p = [], None
                    continue
                wx, wy = m.to_yd(x, y)
                if prev_p is not None and math.hypot(wx - prev_p[0], wy - prev_p[1]) > JOIN_STEP_YD * 2.5:
                    if len(cur_p) >= 2:
                        fl_passes.append(cur_p)
                    cur_p = []
                prev_p = (wx, wy)
                cur_p.append((wx, wy, bool(f_ & (1 << F1_FALLING)), tag, t))
            if len(cur_p) >= 2:
                fl_passes.append(cur_p)
        # PLAYER_UNGHOST is not in the trace: a ghost window also ends where the moving speed drops
        # from ghost speed (about 9 yd/s) to run speed (about 7) - first 10 s bucket with median 6.0..7.8
        ghost_windows = [(a, ghost_end(a, b, samples)) for (a, b) in ghost_windows]
        # pre-death: drowning leaves no samples while submerged, so the window is counted back from
        # the last sample before the death
        predeath = []
        for d in deaths:
            before = [s[0] for s in samples if s[0] is not None and s[0] <= d and s[1] is not None]
            tl = before[-1] if before else d
            predeath.append((tl - PREDEATH_S, d))
        stats.setdefault("deaths", []).append(len(deaths))
        loads = sorted(times_by.get("LOADING_SCREEN_ENABLED", []) + times_by.get("LOADING_SCREEN_DISABLED", []))
        taxi_closed = sorted(times_by.get("TAXIMAP_CLOSED", []))
        # fast stretches (flights)
        fast = []
        prev = None
        for (t, x, y, onmap, _m) in samples:
            if x is None or not onmap or t is None:
                prev = None
                continue
            if prev is not None:
                dt = t - prev[0]
                d = m.yd_dist(prev[1], prev[2], x, y)
                # pairs closer than 0.1 s are timestamp jitter of the change-only stream (one sample pair at
                # "12.9 yd/s" inside a normal walk used to drop 6 s of walking around it)
                if 0.1 <= dt <= GAP_DT and d / dt > FLIGHT_SPEED:
                    fast.append((prev[0], t))
            prev = (t, x, y)
        # a flight is sustained: fast pairs merged over gaps <= 1 s, kept when the stretch lasts >= 1.5 s
        merged = []
        for (a, b) in fast:
            if merged and a - merged[-1][1] <= 1.0:
                merged[-1][1] = b
            else:
                merged.append([a, b])
        fast = [(a, b) for (a, b) in merged if b - a >= FLIGHT_MIN_S]
        fast_windows = [(a - FLIGHT_MARGIN, b + FLIGHT_MARGIN) for (a, b) in fast]
        swim_windows = [] if has_fl else swim_stretches(m, samples)
        # taxi: from TAXIMAP_CLOSED to the first fast stretch that starts within 15 s
        taxi_windows = []
        for tc in taxi_closed:
            for (a, b) in fast:
                if tc <= a <= tc + 15.0:
                    taxi_windows.append((tc, a))
                    break

        def in_windows(t, wins):
            for a, b in wins:
                if a <= t <= b:
                    return True
            return False
        if not has_fl:
            # round 16 (E.2): portal candidates in the trace stream (the jump break below still drops the sample)
            prev_ = None
            hist_ = []
            for (t, x, y, onmap, _m) in samples:
                if not onmap or x is None or t is None:
                    prev_ = None
                    hist_ = []
                    continue
                if prev_ is not None:
                    dt_ = t - prev_[0]
                    d_ = m.yd_dist(prev_[1], prev_[2], x, y)
                    if 0.0 <= dt_ <= TRACE_PORTAL_DT_S and d_ >= TRACE_PORTAL_YD and \
                            not any(prev_[0] <= tl <= t for tl in loads) and \
                            not in_windows(t, fast_windows) and not in_windows(t, taxi_windows) and \
                            not in_windows(t, ghost_windows) and not in_windows(prev_[0], ghost_windows):
                        hd_ = None
                        for q in reversed(hist_[:-1]):
                            if m.yd_dist(q[1], q[2], prev_[1], prev_[2]) >= PORTAL_HEAD_YD:
                                hd_ = m.bearing_to((q[1], q[2]), (prev_[1], prev_[2]))
                                break
                        stats["trace_portals"].append("%.4f,%.4f -> %.4f,%.4f %s t=%.2f (%.1f yd in %.2f s)" % (
                            prev_[1], prev_[2], x, y, tag, prev_[0], d_, dt_))
                        if hd_ is not None:
                            portal_rows.append(["%.3f" % now_s(), "%.4f" % prev_[1], "%.4f" % prev_[2], "%.4f" % x,
                                                "%.4f" % y, "%.1f" % hd_, "seed:%s" % tag,
                                                "from the trace stream (QuestieTrace, 0.01 map units, no flags): "
                                                "%.1f yd in %.2f s at t=%.2f" % (d_, dt_, prev_[0])])
                prev_ = (t, x, y)
                hist_.append(prev_)
                if len(hist_) > 40:
                    hist_.pop(0)
        seg_no = 0
        cur = []
        last = None

        def flush():
            if len(cur) >= 1:
                sid = "seed:%s:%d" % (tag, seg_no)
                for (t, x, y, ind) in cur:
                    out_rows.append([sid, "%.3f" % t, "%.4f" % x, "%.4f" % y, tag,
                                     "" if ind is None else ("1" if ind else "0")])
        for si_, (t, x, y, onmap, _m) in enumerate(samples):
            if has_fl and fls[si_].startswith("brk"):
                # round 16: a break row of a demo trail (dropped stretch, portal, map change)
                if cur:
                    flush()
                    seg_no += 1
                    cur = []
                stats["segment_breaks"]["demo"] += 1
                last = None
                continue
            if not onmap:
                if cur:
                    flush()
                    seg_no += 1
                    cur = []
                last = None
                continue
            stats["samples_on_map"] += 1
            reason = None
            if x is None or t is None:
                reason = "nopos"
            elif in_windows(t, ghost_windows):
                reason = "ghost"
            elif in_windows(t, predeath):
                reason = "predeath"
            elif in_windows(t, taxi_windows):
                reason = "taxi"
            elif in_windows(t, fast_windows):
                reason = "flight"
            elif in_windows(t, swim_windows):
                reason = "swim"
            elif m.cell_of(x, y) in water_known:
                reason = "water"
            elif m.in_nogo(x, y, shapes):
                reason = "water" if m.in_nogo(x, y, shapes).get("cat") == "water" else "nogo"
            brk = None
            if reason is None and last is not None:
                dt = t - last[0]
                d = m.yd_dist(last[1], last[2], x, y)
                if any(last[0] <= tl <= t for tl in loads):
                    brk = "loading"
                elif dt > 0 and d > FLIGHT_SPEED * dt + 1.0:
                    reason = "jump"
                    brk = "jump"
                elif dt <= 0 and d > 1.0:
                    reason = "jump"
                    brk = "jump"
                elif dt > GAP_DT and d > GAP_DIST:
                    brk = "gap"
            if reason is not None:
                stats["drop"][reason] += 1
                if cur:
                    flush()
                    seg_no += 1
                    cur = []
                    stats["segment_breaks"]["filter" if brk is None else brk] += 1
                last = None
                continue
            if brk is not None:
                stats["segment_breaks"][brk] += 1
                if cur:
                    flush()
                    seg_no += 1
                    cur = []
            ind = None
            if has_fl:
                f_ = parse_int_flags(fls[si_])
                ind = None if f_ is None else bool(f_ & (1 << F1_INDOORS))
                stats["demo_samples_kept"] += 1
            cur.append((t, x, y, ind))
            stats["kept"] += 1
            last = (t, x, y)
        if cur:
            flush()
            seg_no += 1
        # standing spots: window events on this map
        for e in evs:
            if e.get("event") not in WINDOW_EVENTS or str(e.get("mapId")) != str(m.mapid):
                continue
            npc = (e.get("npc_id") or "").strip()
            x, y, t = ffloat(e.get("x")), ffloat(e.get("y")), ffloat(e.get("t"))
            if not npc or x is None or t is None:
                continue
            if any(a <= t <= b for a, b in ghost_windows):
                continue
            spot_rows.append([npc, "%.4f" % x, "%.4f" % y, e["event"], tag, "%.3f" % t])
    # approach trails: seed samples within APPROACH_YD (path length) before a spot get segment suffix ':a'
    spot_keys = {}
    for r in spot_rows:
        spot_keys.setdefault(r[4], []).append((float(r[5]), float(r[1]), float(r[2])))
    by_seg = {}
    for i, r in enumerate(out_rows):
        by_seg.setdefault(r[0], []).append(i)
    approach_mark = set()
    for sid, idxs in by_seg.items():
        tag = out_rows[idxs[0]][4]
        for (ts, xs, ys) in spot_keys.get(tag, []):
            # walk backwards from the spot time
            k = None
            for ii in idxs:
                if float(out_rows[ii][1]) <= ts + 0.5:
                    k = ii
            if k is None:
                continue
            pos = idxs.index(k)
            acc = 0.0
            px, py = xs, ys
            for ii in reversed(idxs[:pos + 1]):
                x, y = float(out_rows[ii][2]), float(out_rows[ii][3])
                acc += m.yd_dist(px, py, x, y)
                if acc > APPROACH_YD:
                    break
                approach_mark.add(ii)
                px, py = x, y
    final = []
    for i, r in enumerate(out_rows):
        sid = r[0] + (":a" if i in approach_mark else "")
        final.append([sid] + r[1:])
    write_tsv(m.path("seed.tsv"), ["seg", "t", "x", "y", "session", "in"], final)
    # round 16 (E.2): trace portal candidates -> portals.tsv (idempotent by src and coordinates)
    if portal_rows:
        have = set((r.get("src"), r.get("x0"), r.get("y0"), r.get("x1"), r.get("y1"))
                   for r in read_tsv(m.path("portals.tsv")))
        new = [r for r in portal_rows if (r[6], r[1], r[2], r[3], r[4]) not in have]
        if new:
            append_tsv(m.path("portals.tsv"), PORTAL_HDR, new)
        stats["trace_portals_written"] = len(new)
    write_tsv(m.path("seed_spots.tsv"), ["npc_id", "x", "y", "event", "session", "t"], spot_rows)
    # round 17 (README to-do 13): drops proven to be hops on level ground -> stepdown_hops.tsv (derived: rewritten by
    # every seed from stepdown.tsv and the flagged demo trails, so a later import adds evidence and --force stays
    # idempotent); the graph build then treats those rows as walkable both ways
    hop_rows, hop_st = find_hops(m, fl_passes)
    if hop_rows or os.path.exists(m.path("stepdown_hops.tsv")):
        write_tsv(m.path("stepdown_hops.tsv"), HOP_HDR, hop_rows)
    hop_st["flagged_passes"] = len(fl_passes)
    stats["hops"] = hop_st
    stats["spots"] = len(spot_rows)
    stats["spot_npcs"] = len(set(r[0] for r in spot_rows))
    stats["approach_samples"] = len(approach_mark)
    if not quiet:
        print(json.dumps(stats, indent=1, sort_keys=True))
    return stats


LEARNED_COLS = ["npc_id", "x", "y", "source", "t"]
LEARNED_DUP_YD = 1.0


def add_learned_spot(m, npc_id, x, y, source, t=None):
    """Stores a proven standing spot learned from a window that opened (also a "wrong" one) in
    learned_spots.tsv, unless one of that id lies within LEARNED_DUP_YD. Returns True when added."""
    nid = str(npc_id).strip()
    if not nid or nid in ("0", "-"):
        return False
    for r in read_tsv(m.path("learned_spots.tsv")):
        if str(r.get("npc_id")) != nid:
            continue
        rx, ry = ffloat(r.get("x")), ffloat(r.get("y"))
        if rx is not None and ry is not None and m.yd_dist(rx, ry, x, y) <= LEARNED_DUP_YD:
            return False
    append_tsv(m.path("learned_spots.tsv"), LEARNED_COLS,
               [[nid, "%.4f" % x, "%.4f" % y, source, "%.3f" % (now_s() if t is None else t)]])
    return True


SIGHT_HDR = ["t", "npc_id", "x", "y", "bearing", "w", "h", "src"]
SURVEY_HDR = ["t", "x", "y", "labels", "seen"]


def _own_from_crossings(crs, heading):
    """own_passed's verdict from _own_crossings: the crossings within 45 deg of heading, per (episode, poly), must
    cover OWN_CROSS_COVER of the episode; 'run' when such a group was crossed at run pace, else 'walk'; None."""
    cover = {}
    for (eh, k_, pid, iv, ran) in crs:
        if abs((eh - heading + 180.0) % 360.0 - 180.0) > 45.0:
            continue
        c = cover.setdefault((k_, pid), [[], False])
        if iv is not None:
            c[0].append(iv)
        if ran:
            c[1] = True
    best = None
    for (ivs, ran) in cover.values():
        ivs.sort()
        tot, cur = 0.0, None
        for (a_, b_) in ivs:
            if cur is None or a_ > cur[1]:
                if cur is not None:
                    tot += cur[1] - cur[0]
                cur = [a_, b_]
            else:
                cur[1] = max(cur[1], b_)
        if cur is not None:
            tot += cur[1] - cur[0]
        if tot < OWN_CROSS_COVER - 1e-9:
            continue
        if ran:
            return "run"
        best = "walk"      # slower, or the pace is unknown: treated as walking pace
    return best


def _overlaps_episode(ax, ay, bx, by, p0, p1):
    """Round 14b: the segment a-b (yards) passes over the step-down episode p0-p1: its projection on the episode
    segment overlaps it (an edge that only ends next to the episode does not)."""
    ex, ey = p1[0] - p0[0], p1[1] - p0[1]
    L2 = ex * ex + ey * ey
    if L2 < 1e-9:
        return True
    ta = ((ax - p0[0]) * ex + (ay - p0[1]) * ey) / L2
    tb = ((bx - p0[0]) * ex + (by - p0[1]) * ey) / L2
    return min(1.0, max(ta, tb)) > max(0.0, min(ta, tb))


def parse_seen(v):
    """look result field seen=<id>:<bearing>:<w>x<h>[|...] (or -) -> [(id, bearing, w, h)]."""
    out = []
    if not v or v == "-":
        return out
    for part in str(v).split("|"):
        p = part.split(":")
        if len(p) < 2 or not p[0].strip():
            continue
        b = ffloat(p[1])
        w = h = None
        if len(p) > 2 and "x" in p[2]:
            w, h = ffloat(p[2].split("x")[0]), ffloat(p[2].split("x")[1])
        out.append((p[0].strip(), b, w, h))
    return out


def log_sighting(m, npc_id, x, y, bearing, w, h, src, t=None):
    """sightings.tsv (11.9): a stand place with a view of that NPC."""
    append_tsv(m.path("sightings.tsv"), SIGHT_HDR,
               [["%.3f" % (now_s() if t is None else t), str(npc_id), "%.4f" % x, "%.4f" % y,
                 "" if bearing is None else "%.1f" % bearing, "" if w is None else "%g" % w,
                 "" if h is None else "%g" % h, src]])


SIGHT_MARKS = ("refused:", "zeroyd:", "unusable:")


def load_sighting_marks(m):
    """Round 15: {npc_id: [{t, x, y, src}, ...]} newest first: the marks written on sightings (refused by the
    corridor gate, an approach that walked 0 yd, unusable)."""
    out = {}
    for r in read_tsv(m.path("sightings.tsv")):
        src = r.get("src") or ""
        x, y = ffloat(r.get("x")), ffloat(r.get("y"))
        if not src.startswith(SIGHT_MARKS) or x is None or y is None:
            continue
        out.setdefault(str(r.get("npc_id")).strip(), []).append({"t": ffloat(r.get("t"), 0.0), "x": x, "y": y,
                                                                "src": src})
    for v in out.values():
        v.sort(key=lambda q: -q["t"])
    return out


def mark_sighting_stale(m, npc_id, x, y, why):
    """The sighting of npc_id at stand (x, y) no longer holds: a newer row with src stale."""
    log_sighting(m, npc_id, x, y, None, None, None, "stale: %s" % why)


def load_sightings(m):
    """{npc_id: [{t, x, y, bearing, w, h, src}, ...]} newest first; per NPC and stand place (within 1 yd) only the
    newest row counts, and a newest row marked stale removes that stand place."""
    rows = []
    for r in read_tsv(m.path("sightings.tsv")):
        x, y = ffloat(r.get("x")), ffloat(r.get("y"))
        if x is None or y is None or not r.get("npc_id"):
            continue
        rows.append({"t": ffloat(r.get("t"), 0.0), "npc_id": str(r["npc_id"]).strip(), "x": x, "y": y,
                     "bearing": ffloat(r.get("bearing")), "w": ffloat(r.get("w")), "h": ffloat(r.get("h")),
                     "src": r.get("src") or ""})
    rows.sort(key=lambda q: -q["t"])
    out = {}
    taken = {}
    for q in rows:
        if q["src"].startswith(SIGHT_MARKS):
            continue        # round 15: marks on a sighting (load_sighting_marks), not sightings themselves
        lst = taken.setdefault(q["npc_id"], [])
        if any(m.yd_dist(q["x"], q["y"], a["x"], a["y"]) <= 1.0 for a in lst):
            continue
        if q["src"].startswith("moving"):
            continue        # 11.11: an NPC seen where the data does not put it: never used later
        lst.append(q)
        if not q["src"].startswith("stale"):
            out.setdefault(q["npc_id"], []).append(q)
    return out


def parse_wrong_npc(v):
    """wrong_npc=<id>@<x>,<y>[|<id>@<x>,<y>...] or '-' -> [(id, x, y)]."""
    out = []
    if not v or v == "-":
        return out
    for part in v.split("|"):
        if "@" not in part:
            continue
        nid, xy = part.split("@", 1)
        p = split_nums(xy, 2)
        if nid.strip() and p:
            out.append((nid.strip(), p[0], p[1]))
    return out


def load_spots(m):
    """npc_id -> list of dicts {x, y, facing, src, t}; executor spots first (newest first), then demonstrated
    stand points (demo_stands.tsv, src 'demo', round 16), then the spots learned from other NPCs' windows
    (learned_spots.tsv, src 'learned', newest first), then seed."""
    out = {}
    for r in read_tsv(m.path("spots.tsv")):
        x, y = ffloat(r.get("x")), ffloat(r.get("y"))
        if x is None or y is None:
            continue
        out.setdefault(str(r.get("npc_id")), []).append(
            {"x": x, "y": y, "facing": ffloat(r.get("facing")), "src": r.get("src") or "exec",
             "t": ffloat(r.get("t"), 0.0)})
    for k in out:
        out[k].sort(key=lambda s: -s["t"])
    # round 16: demonstrated stand points (the user stood there with the NPC targeted), after the executor's own
    for k, lst in load_demo_stands(m).items():
        out.setdefault(k, []).extend(lst)
    learned = {}
    for r in read_tsv(m.path("learned_spots.tsv")):
        x, y = ffloat(r.get("x")), ffloat(r.get("y"))
        if x is None or y is None:
            continue
        learned.setdefault(str(r.get("npc_id")), []).append(
            {"x": x, "y": y, "facing": None, "src": "learned", "t": ffloat(r.get("t"), 0.0),
             "source": r.get("source") or ""})
    for k, lst in learned.items():
        lst.sort(key=lambda s: -s["t"])
        out.setdefault(k, []).extend(lst)
    for r in read_tsv(m.path("seed_spots.tsv")):
        x, y = ffloat(r.get("x")), ffloat(r.get("y"))
        if x is None or y is None:
            continue
        out.setdefault(str(r.get("npc_id")), []).append(
            {"x": x, "y": y, "facing": None, "src": "seed", "t": ffloat(r.get("t"), 0.0)})
    return out


def demo_for_alt(m, spots, alt):
    """Round 17: the demonstrated stand points (src 'demo') checked against the listed position alt it is planned
    for: none farther than DEMO_FAR_YD, a window=0 one only within DEMO_WEAK_YD, one per demonstration (the first
    left: load_demo_stands orders them best first). Other spots pass unchanged, order kept."""
    out = []
    seen = set()
    for s in spots:
        if s.get("src") == "demo":
            d = m.yd_dist(s["x"], s["y"], alt[0], alt[1])
            if d > DEMO_FAR_YD or (not s.get("window") and d > DEMO_WEAK_YD) or s.get("demo") in seen:
                continue
            seen.add(s.get("demo"))
        out.append(s)
    return out


def demo_kind_text(s):
    """'demonstrated: <src>' plus, for a window=0 row, the round 17 weak note."""
    if s.get("window"):
        return "demonstrated: %s" % s.get("demo", "")
    return "demonstrated: %s, weak: window=0, no window was ever opened there" % s.get("demo", "")


def stand_options(m, alt, spots, pos=None, max_n=3):
    """Standing points for an NPC estimated at alt (x, y map percent), best first. A proven standing spot of
    this NPC within 12 yd comes first (executor window / silent, then learned from another NPC's window, then
    the recorded walks). Then the nodes of known ground 1.5-8 yd from alt, grouped into pieces by the level
    criterion (level_pieces): every piece is its own alternative (the piece holding the spot is not
    repeated), pieces reachable from where the character stands first, nearest first (path along known
    ground from the character); within a piece the node nearest to 3 yd from alt (4.5 yd or less preferred).
    Without such nodes: one point 3 yd short of alt on
    the side of the nearest known ground. Each option: {goal, why, snap, spot (bool), ambiguous, level}.
    Round 16 (B.4): when alt lies inside a levels zone only proof counts (an executor / learned / recorded-walk
    spot or a demonstrated stand point): every proven spot within 12 yd is an option (distinct places), nothing
    else; without proof the list is empty and m.last_needs_demo names the zone. A walked-line option whose goal
    lies inside a levels zone is never offered (the nearest known ground may be another floor)."""
    m.ensure()
    out = []
    m.last_needs_demo = None
    zalt = m.in_levels(alt[0], alt[1])
    spots = demo_for_alt(m, spots, alt)
    near = [s for s in spots if m.yd_dist(s["x"], s["y"], alt[0], alt[1]) <= 12.0]
    ex = [s for s in near if s["src"] not in ("seed", "learned")]
    le = [s for s in near if s["src"] == "learned"]
    spot = None
    if zalt is not None:
        seen_ = []
        for s_ in ex + le + [q for q in near if q["src"] == "seed"]:
            if any(m.yd_dist(s_["x"], s_["y"], q[0], q[1]) <= 1.0 for q in seen_):
                continue
            seen_.append((s_["x"], s_["y"]))
            kind_ = {"demo": demo_kind_text(s_), "learned": "learned: %s" % (
                s_.get("source") or "window seen"), "seed": "recorded walk"}.get(s_["src"], "executor, %s" % stamp(
                    s_["t"]))
            out.append({"goal": (s_["x"], s_["y"]), "why": "proven standing spot (%s; inside levels zone)" % kind_,
                        "snap": LEVEL_GOAL_YD, "spot": True, "zone": True,
                        "weak": s_["src"] == "demo" and not s_.get("window")})
        if not out:
            m.last_needs_demo = "the NPC is listed inside the multi-floor place '%s' and has no proven or " \
                                "demonstrated stand point there (needs_demo)" % ((zalt.get("reason") or
                                                                                  "levels zone")[:70])
        out = out[:max_n]
        for o in out:
            lv = m.level_check(o["goal"][0], o["goal"][1], listed=alt)
            o["level"] = lv
            o["ambiguous"] = bool(lv["ambiguous"])
        return out
    if ex:
        spot = ex[0]
        why = "proven standing spot (executor, %s)" % stamp(spot["t"]) if spot["src"] != "demo" else \
            "proven standing spot (%s)" % demo_kind_text(spot)
    elif le:
        spot = le[0]
        why = "proven standing spot (learned: %s, %s)" % (spot.get("source") or "window seen", stamp(spot["t"]))
    elif near:
        spot = min(near, key=lambda s: m.yd_dist(s["x"], s["y"], pos[0], pos[1])) if pos else near[0]
        why = "proven standing spot (recorded walk)"
    if spot is not None:
        out.append({"goal": (spot["x"], spot["y"]), "why": why, "snap": 3.0, "spot": True})
    wx, wy = m.to_yd(*alt)
    if pos and fast_plan_on(m):
        # fast_plan: `reach` is only asked about the nodes within 8 yd of alt (the candidates below)
        reach = m._fp_reach_subset(pos[:2], [nd for _d, nd in m.nodes_near(wx, wy, 8.0)])
    else:
        reach = m.reachable_nodes(pos[:2]) if pos else set()
    # path length along known ground from where the character stands (orders the pieces); round 20: asked for the
    # pieces' best nodes only (graph_dist_to: the same lengths as the whole search to 600 yd, without reading every row)
    pn = []
    if pos:
        px, py = m.to_yd(pos[0], pos[1])
        pn = [nd for d, nd in m.nodes_near(px, py, LEVEL_SRC_YD) if m.gadj[nd]]
    # nodes of the walked-line graph (points someone actually walked) 1.5-8 yd from the NPC, best about 3 yd
    # away (within 4.5 yd preferred); nodes connected to where the character stands first
    cand = []
    for d, nd in m.nodes_near(wx, wy, 8.0):
        if d < 1.5 or not m.gadj[nd]:
            continue
        score = abs(d - 3.0) - (0.3 if m.gcov[nd] else 0.0) + (0.0 if nd in reach or not pos else 100.0)
        cand.append((score, nd, d))
    if cand:
        cand.sort()
        order = [nd for _s, nd, _d in cand]
        spot_node = None
        if spot is not None:
            sx, sy = m.to_yd(spot["x"], spot["y"])
            sn = [nd for d, nd in m.nodes_near(sx, sy, LEVEL_SRC_YD) if m.gadj[nd]]
            if sn:
                spot_node = sn[0]
                order = [spot_node] + [nd for nd in order if nd != spot_node]
        info = dict((nd, (sc, d)) for sc, nd, d in cand)
        pieces = m.level_pieces(order)
        cdist = {}
        # fast_plan: the path lengths only order the pieces offered (the sort below sorts (reachable flag, path key,
        # ...)): a piece whose flag no other offered piece shares is placed by the flag alone, so its length is never
        # compared; the search (up to 600 yd of path, minutes on a far target) is made only for the pieces that share
        # their flag with another one (none: no search)
        fp_on = fast_plan_on(m)
        bests_all = [min(pc, key=lambda q: info[q][0]) for pc in pieces
                     if not (spot_node is not None and spot_node in pc)]
        n_order = len(bests_all)
        if fp_on and pn:
            flag_ = dict((b_, 0 if b_ in reach else 1) for b_ in bests_all)
            n_flag = [sum(1 for b_ in bests_all if flag_[b_] == v_) for v_ in (0, 1)]
            need = [b_ for b_ in bests_all if n_flag[flag_[b_]] >= 2]
        else:
            need = bests_all
        fp_skip = fp_on and not need
        t_sd = time.time()
        if pn and not fp_skip:
            bests = [min(pc, key=lambda q: info[q][0]) for pc in pieces
                     if not (spot_node is not None and spot_node in pc)]
            cdist = m.graph_dist_to(pn[0], need if fp_on else bests, 600.0)
        m.stand_search_info = {"pieces": n_order, "searched_pieces": len(need) if pn and not fp_skip else 0,
                               "skipped": bool(pn and fp_skip), "searched": bool(pn and not fp_skip),
                               "s": round(time.time() - t_sd, 3)}
        opts = []
        for pc in pieces:
            if spot_node is not None and spot_node in pc:
                continue
            best = min(pc, key=lambda q: info[q][0])
            sc, d = info[best]
            # nearest first: by the path from the character when known, else by the plane distance to it
            if pos:
                g = cdist.get(best)
                near_key = (0, g) if g is not None else (1, math.hypot(m.gx[best] - px, m.gy[best] - py))
            else:
                near_key = (0, d)
            opts.append((0 if (best in reach or not pos) else 1, near_key, d, best))
        opts.sort()
        for k, (_u, _nk, d, nd) in enumerate(opts):
            x, y = m.to_pct(m.gx[nd], m.gy[nd])
            why = "walked line %.1f yd from the estimated NPC position" % d
            if len(opts) > 1:
                why += " (piece %d of %d)" % (k + 1, len(opts))
            out.append({"goal": (x, y), "why": why, "snap": 0.5, "spot": False})
    # round 16: a walked-line option inside a levels zone is no proof of the floor: never offered
    out = [o for o in out if o.get("spot") or m.in_levels(o["goal"][0], o["goal"][1]) is None]
    if not out:
        d, c = m.nearest_known(alt[0], alt[1], rmax=80.0)
        if c is not None:
            kx, ky = c[0] + 0.5, c[1] + 0.5
            why = "nearest known ground %.0f yd away" % d
        elif pos:
            kx, ky = m.to_yd(pos[0], pos[1])
            why = "no known ground near; side facing the character"
        else:
            kx, ky = wx + 1.0, wy
            why = "no known ground near"
        L = math.hypot(kx - wx, ky - wy) or 1.0
        gx, gy = wx + (kx - wx) / L * 3.0, wy + (ky - wy) / L * 3.0
        out.append({"goal": m.to_pct(gx, gy), "snap": 1.5, "spot": False,
                    "why": "3 yd short of the estimated NPC position on the reachable side (%s)" % why})
    out = out[:max_n]
    for o in out:
        lv = m.level_check(o["goal"][0], o["goal"][1], listed=alt)
        o["level"] = lv
        o["ambiguous"] = bool(lv["ambiguous"])
    return out


def cmd_ambiguous(m, verbose=False):
    """Diagnostic (sends nothing): for every target with a position, the stand point(s) the driver would
    choose, their plane distance to the listed position and whether the level test calls them ambiguous."""
    import navdrive
    m.ensure()
    spots = load_spots(m)
    rows = navdrive.read_targets(m)
    tot = {"targets": 0, "stand_points": 0, "ambiguous": 0, "targets_ambiguous_first": 0, "no_ground": 0,
           "in_nostep": 0}
    for t in rows:
        pos = navdrive.target_positions(t)
        if not pos:
            continue
        tot["targets"] += 1
        alt = pos[0]
        opts = stand_options(m, alt, spots.get(t["npc_id"], []))
        print("%-7s %-28s listed %.2f,%.2f%s" % (t["npc_id"], (t.get("name_en") or "")[:28], alt[0], alt[1],
                                                 " (+%d more listed)" % (len(pos) - 1) if len(pos) > 1 else ""))
        for k, o in enumerate(opts):
            lv = o["level"]
            tot["stand_points"] += 1
            if lv["ambiguous"] is None:
                tot["no_ground"] += 1
            if lv.get("nostep"):
                tot["in_nostep"] += 1
            if o["ambiguous"]:
                tot["ambiguous"] += 1
                if k == 0:
                    tot["targets_ambiguous_first"] += 1
            fg = lv["far_groups"][:3]
            print("    %d. %.4f,%.4f  %4.1f yd from listed  %-9s r=%.1f checked=%d far=%d %s  [%s]" % (
                k + 1, o["goal"][0], o["goal"][1], m.yd_dist(o["goal"][0], o["goal"][1], alt[0], alt[1]),
                ("NOSTEP" if lv.get("nostep") else "AMBIG-IN") if o["ambiguous"] else (
                    "no-ground" if lv["ambiguous"] is None else "clear"),
                lv["r"], lv["checked"], lv["far"],
                " ".join("far@%.4f,%.4f plane=%.1f graph=%s n=%d" % (g[0], g[1], g[2],
                                                                     "-" if g[3] is None else "%.0f" % g[3], g[4])
                         for g in fg),
                o["why"]))
    print("AMBIG-IN = the level test (plane near, far along the graph) says ambiguous: it restricts the driver only "
          "when the character is indoors there (FLAGS1 INDOORS); NOSTEP always restricts")
    print("totals: %s" % json.dumps(tot, sort_keys=True))
    return tot


# ---------------------------------------------------------------------------
# executor output ingest
# ---------------------------------------------------------------------------

def falling_rows(m, rows):
    """Per row: True when FALLING is set AND the character is displacing (position differs from the row about
    FALL_MOVE_MS earlier by at least FALL_MOVE_YD). The client also reports FALLING for a character standing
    still on a stair edge (live 2026-11-14 21:11). Returns (eff, standing) where standing lists the rows with
    FALLING but no displacement."""
    n = len(rows)
    eff = [False] * n
    standing = []
    j = 0
    for k in range(n):
        f1 = rows[k]["flags1"]
        if not (f1 is not None and f1 & (1 << F1_FALLING)):
            continue
        while j < k and rows[k]["ms"] - rows[j + 1]["ms"] >= FALL_MOVE_MS:
            j += 1
        ref = rows[j] if j < k else (rows[k - 1] if k > 0 else rows[k])
        moving = rows[k].get("speed") is None or rows[k]["speed"] >= 0.1   # speed 0 = standing (jitter only)
        if moving and m.yd_dist(ref["x"], ref["y"], rows[k]["x"], rows[k]["y"]) >= FALL_MOVE_YD:
            eff[k] = True
        else:
            standing.append(k)
    return eff, standing


def detect_stepdowns(m, rows):
    """Step-down episodes from displacing FALLING rows: runs separated by at most STAIRS_GAP_ROWS rows form one
    episode; kind 'step' (one run) or 'stairs' (flickering). Returns (episodes, standing_places)."""
    eff, standing = falling_rows(m, rows)
    n = len(rows)
    runs = []
    k = 0
    while k < n:
        if not eff[k]:
            k += 1
            continue
        j = k
        while j + 1 < n and eff[j + 1]:
            j += 1
        runs.append((k, j))
        k = j + 1
    episodes = []
    for (k, j) in runs:
        if episodes and k - episodes[-1][-1][1] - 1 <= STAIRS_GAP_ROWS:
            episodes[-1].append((k, j))
        else:
            episodes.append([(k, j)])
    jms = [r["ms"] for r in rows if "J" in (r.get("keys") or "") and r.get("ms") is not None]
    out = []
    for ep in episodes:
        k0, j1 = ep[0][0], ep[-1][1]
        t0 = rows[k0]["ms"]
        commanded = any(0.0 <= t0 - t <= JUMP_FALL_MS for t in jms)
        a = rows[k0 - 1] if k0 > 0 else rows[k0]
        b = rows[j1 + 1] if j1 + 1 < n else rows[j1]
        total = b["ms"] - rows[k0]["ms"]
        longest = 0.0
        for (k, j) in ep:
            nb = rows[j + 1] if j + 1 < n else rows[j]
            longest = max(longest, nb["ms"] - rows[k]["ms"])
        if m.yd_dist(a["x"], a["y"], b["x"], b["y"]) < STEP_MIN_YD:
            continue  # flag flicker while pushing against something (stalls): no real step
        hd = math.degrees(math.atan2((b["y"] - a["y"]) * m.sy, (b["x"] - a["x"]) * m.sx)) % 360.0
        # sparse frames (2026-11-15, 6-8 fps): a control cycle above SPARSE_CYCLE_MS inside the episode makes
        # every FALLING run look long; such an episode is never a `drop` (no one-way edge, no planned jump): it is
        # written as `stairs` (walkable both ways) and kept out of the fall-consistency test
        sparse = any((rows[q].get("cycle_ms") or 0.0) > SPARSE_CYCLE_MS
                     for q in range(max(0, k0 - 1), min(n, j1 + 2)))
        kind = "jump" if commanded else ("drop" if longest >= DROP_MS else ("stairs" if len(ep) > 1 else "step"))
        if sparse and kind == "drop":     # a sparse `step` stays a step (real door steps, addendum 3)
            kind = "stairs"
        out.append({"x0": a["x"], "y0": a["y"], "x1": b["x"], "y1": b["y"], "ms": total, "longest_ms": longest,
                    "heading": hd, "kind": kind, "sparse": sparse,
                    "runs": len(ep),
                    "end_row": j1})
    places = []
    for k in standing:
        x, y = rows[k]["x"], rows[k]["y"]
        if all(m.yd_dist(x, y, px, py) > 2.0 for (px, py) in places):
            places.append((x, y))
    return out, places


def ingest_walk(m, res, csv_path, run_id, log=None, stall_note="", stepdown_max_ms=600.0, minimap=True,
                record_stall=True, record_contacts=True):
    """Feed one walk2 / backoff run into the logs. res: parsed result dict (or None).
    Round 20: record_stall False = no stalls.tsv row for a stall result, record_contacts False = no inferred slide
    contacts (contacts.tsv): a leg in which the game dropped held keys proves no obstacle.
    Returns a dict with counts."""
    rows = read_exec_csv(csv_path)
    out = {"rows": len(rows), "clean": 0, "swim": 0, "fall": 0, "stall": 0, "water_cells": 0}
    if rows:
        try:
            m.update_last_track([(r["x"], r["y"]) for r in rows
                                 if r["flags1"] is not None and (r["flags1"] & (1 << F1_POS_VALID)) and
                                 not (r["flags1"] & ((1 << F1_SWIM) | (1 << F1_DEAD) | (1 << F1_GHOST)))],
                                run_id)
        except Exception as e:  # noqa - bookkeeping only
            out["last_track_error"] = str(e)
    seg_rows = []
    seg_no = 0
    prev = None
    # sample times end now (the run is over), so a stall logged now is later than its own samples
    base_t = now_s() - (rows[-1]["ms"] / 1000.0 if rows else 0.0) - 0.001
    swim_pts = []
    falling = []
    eff_fall, _standing = falling_rows(m, rows)
    for ri, r in enumerate(rows):
        f1 = r["flags1"]
        f1c = f1
        if f1 is not None and (f1 & (1 << F1_FALLING)) and not eff_fall[ri]:
            f1c = f1 & ~(1 << F1_FALLING)   # FALLING while standing still: ignored
        clean = f1c is not None and (f1c & (1 << F1_POS_VALID)) and not (f1c & F1_DIRTY)
        if f1 is not None and (f1 & ((1 << F1_SWIM) | (1 << F1_SUBMERGED))):
            swim_pts.append((r["x"], r["y"], 1.0))
        if eff_fall[ri]:
            falling.append(r)
        if clean and prev is not None and m.yd_dist(prev["x"], prev["y"], r["x"], r["y"]) > 3.0:
            clean_break = True
        else:
            clean_break = False
        if not clean or clean_break:
            if seg_rows:
                m.log_walked("%s:%d" % (run_id, seg_no), seg_rows)
                seg_no += 1
                seg_rows = []
            if not clean:
                prev = None
                continue
        seg_rows.append((base_t + r["ms"] / 1000.0, r["x"], r["y"], "0x%X" % f1))
        out["clean"] += 1
        prev = r
    if seg_rows:
        m.log_walked("%s:%d" % (run_id, seg_no), seg_rows)
    contacts = []
    prev = None
    for r in rows:
        f1 = r["flags1"]
        ok = f1 is not None and (f1 & (1 << F1_POS_VALID)) and not (f1 & F1_DIRTY) and r["facing"] is not None
        if ok and prev is not None and "W" in (r.get("keys") or ""):
            mx = (r["x"] - prev["x"]) * m.sx
            my = (r["y"] - prev["y"]) * m.sy
            mv = math.hypot(mx, my)
            hx, hy = math.cos(math.radians(r["facing"])), math.sin(math.radians(r["facing"]))
            if 0.04 < mv < 3.0:
                ux, uy = mx / mv, my / mv
                cosang = ux * hx + uy * hy
                if cosang < math.cos(math.radians(SLIDE_DEG)):
                    # sliding: the wall is on the heading side, across the motion
                    wx, wy = hx - cosang * ux, hy - cosang * uy
                    wl = math.hypot(wx, wy)
                    if wl > 1e-6:
                        cx = r["x"] * m.sx + wx / wl * 0.5
                        cy = r["y"] * m.sy + wy / wl * 0.5
                        contacts.append(m.to_pct(cx, cy))
        prev = r if ok else None
    if contacts and not record_contacts:
        out["contacts_not_recorded"] = len(contacts)
        contacts = []
    if contacts:
        append_tsv(m.path("contacts.tsv"), ["t", "x", "y", "src"],
                   [["%.3f" % now_s(), "%.4f" % x, "%.4f" % y, run_id] for (x, y) in contacts])
        out["contacts"] = len(contacts)
        out["contact_pts"] = contacts      # round 18: the driver checks them against the rest of the route
    if swim_pts:
        m.log_water(swim_pts, "swim", run_id)
        out["swim"] = len(swim_pts)
    result = (res or {}).get("result")
    out["stepdowns"] = 0
    out["stepdown_max_ms"] = 0.0
    out["standing_falling"] = []
    out["episodes"] = []
    if result != "fall":
        # displacing FALLING rows in a leg that did not end in `fall`: step-downs / stairs, not a hazard
        eps, places = detect_stepdowns(m, rows)
        for e in eps:
            m.log_stepdown(e["x0"], e["y0"], e["x1"], e["y1"], e["ms"], e["heading"], run_id, e["kind"],
                           e["longest_ms"])
            if e["kind"] == "jump":
                # the commanded jump (flagged or reflex): its airtime is logged, never a drop / hazard / fall
                out["jumps_airborne"] = out.get("jumps_airborne", 0) + 1
                out["jump_air_max_ms"] = max(out.get("jump_air_max_ms", 0.0), e["longest_ms"])
                continue
            out["stepdowns"] += 1
            if e.get("sparse"):
                out["stepdowns_sparse"] = out.get("stepdowns_sparse", 0) + 1
                continue        # sparse frames: the airborne run lengths mean nothing
            out["stepdown_max_ms"] = max(out["stepdown_max_ms"], e["longest_ms"])
        out["episodes"] = eps
        out["standing_falling"] = places
        out["stepdown_too_long"] = out["stepdown_max_ms"] > stepdown_max_ms
    if result == "fall":
        # positions before and after the fall
        x0 = y0 = x1 = y1 = None
        fr = split_nums((res or {}).get("from"), 2)
        to = split_nums((res or {}).get("to"), 2)
        if fr:
            x0, y0 = fr[0], fr[1]
        if to:
            x1, y1 = to[0], to[1]
        if x0 is None and falling:
            k = rows.index(falling[0])
            src = rows[k - 1] if k > 0 else falling[0]
            x0, y0 = src["x"], src["y"]
            kk = rows.index(falling[-1])
            dst = rows[kk + 1] if kk + 1 < len(rows) else falling[-1]
            x1, y1 = dst["x"], dst["y"]
        if x0 is not None:
            m.log_fall(x0, y0, x1 if x1 is not None else x0, y1 if y1 is not None else y0, run_id)
            out["fall"] = 1
    if result == "stall":
        st = split_nums((res or {}).get("stall"), 3)
        if st is None:
            p = split_nums((res or {}).get("pos"), 2)
            fc = ffloat((res or {}).get("facing"))
            if p and fc is not None:
                st = [p[0], p[1], fc]
        if st and record_stall:
            m.log_stall(st[0], st[1], st[2], run_id, stall_note)
            out["stall"] = 1
    # executor water cell file next to the CSV (or named in the result line)
    # minimap display mode of this leg as the executor reports it (mm_mode=out|in|mixed; the mode does not
    # follow the INDOORS flag). Old executors without the field: majority of INDOORS samples.
    state = ((res or {}).get("mm_mode") or "").strip()
    if state not in ("out", "in", "mixed"):
        nin = sum(1 for r in rows if r["flags1"] is not None and r["flags1"] & (1 << F1_INDOORS))
        state = "in" if rows and nin * 2 > len(rows) else "out"
    out["state"] = state
    csrc = "%s:%s" % (run_id, state)
    if not minimap:
        # round 19: the minimap zoom of this leg was not the one its scale is valid at: no water / void / open ground /
        # coverage from it (the walked track and the hud rows above are kept)
        out["void_cells"] = out["ground_cells"] = 0
        out["minimap_skipped"] = True
        m.built = False
        return out
    for wf in water_files_for(res, csv_path):
        pts = read_cell_file(wf)
        if pts:
            m.log_mmwater(pts, csrc)
            out["water_cells"] += len(pts)
    out["void_cells"] = 0
    for vf in water_files_for(res, csv_path, "void"):
        pts = read_cell_file(vf)
        if pts:
            m.log_void([(x, y, None) for (x, y, _sn) in pts], csrc)
            out["void_cells"] += len(pts)
    out["ground_cells"] = 0
    for gf in water_files_for(res, csv_path, "ground"):
        out["ground_cells"] += ingest_ground(m, gf, run_id)
    # coverage: the minimap was checked along this track with a known scale (water seen or not)
    scale_known = res is not None and (ffloat(res.get("mm_out")) is not None or ffloat(res.get("mm_in")) is not None)
    if scale_known and not (res.get("note") or "").startswith("rule9_skipped"):
        cov = []
        last = None
        for r in rows:
            if last is None or m.yd_dist(last[0], last[1], r["x"], r["y"]) >= 5.0:
                cov.append((r["x"], r["y"]))
                last = (r["x"], r["y"])
        if rows:
            cov.append((rows[-1]["x"], rows[-1]["y"]))
        if cov:
            m.log_cover(cov, csrc)
            out["cover_points"] = len(cov)
    m.built = False
    return out


def ingest_look(m, res, run_id):
    """A read-only minimap look (no walking): water / void cell files and one coverage point at pos.
    Used by the simulator's look(); a live equivalent needs an executor step that writes cell files."""
    p = split_nums(res.get("pos"), 2)
    state = res.get("state") or "out"
    src = "%s:%s" % (run_id, state)
    n = 0
    for wf in water_files_for(res, None):
        pts = read_cell_file(wf)
        if pts:
            m.log_mmwater(pts, src)
            n += len(pts)
    for vf in water_files_for(res, None, "void"):
        pts = read_cell_file(vf)
        if pts:
            m.log_void([(x, y, None) for (x, y, _sn) in pts], src)
    if p and (ffloat(res.get("mm_out")) is not None or ffloat(res.get("mm_in")) is not None):
        m.log_cover([(p[0], p[1])], src)
    m.built = False
    return n


def read_ground_file(path):
    """walk2_<n>_ground.txt: 'x y clear_yd seen_yd' (map percent, 1-yard grid). Returns (x, y, clear, seen)."""
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for ln in f:
            ln = ln.split("#", 1)[0].replace(",", " ").replace("\t", " ").strip()
            if not ln:
                continue
            v = [ffloat(t) for t in ln.split()[:4]]
            if len(v) < 2 or v[0] is None or v[1] is None:
                continue
            v += [None] * (4 - len(v))
            out.append((v[0], v[1], v[2], v[3]))
    return out


def read_mmscan_file(path):
    """mmscan_<n>.txt: 'x y class clear_yd' (class G / W / V / X). Returns (x, y, cls, clear)."""
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for ln in f:
            ln = ln.split("#", 1)[0].replace(",", " ").replace("\t", " ").strip()
            p = ln.split()
            if len(p) < 3:
                continue
            x, y = ffloat(p[0]), ffloat(p[1])
            if x is None or y is None or p[2] not in ("G", "W", "V", "X"):
                continue
            out.append((x, y, p[2], ffloat(p[3]) if len(p) > 3 else None))
    return out


def ingest_ground(m, path, src):
    """A walk2 ground file into open.tsv (G rows seen from within OPEN_SEE_YD). Returns the number of rows."""
    rows = [(x, y, "G", cl, sn) for (x, y, cl, sn) in read_ground_file(path)
            if sn is None or sn <= OPEN_SEE_YD]
    if rows:
        m.log_open(rows, src)
        m.built = False
    return len(rows)


def ingest_mmscan(m, res, pos, src, path=None):
    """One mmscan look (section 11) into the logs: G cells within OPEN_SEE_YD of pos as OPEN observations, W / V /
    X cells that were seen as ground before as removals, W cells as minimap water, a coverage point at pos.
    Returns {ground, water, removed}."""
    m.ensure()
    path = path or res.get("file")
    out = {"ground": 0, "water": 0, "removed": 0}
    if not path or not os.path.exists(path):
        return out
    wx, wy = m.to_yd(pos[0], pos[1])
    g, rm, wat = [], [], []
    seen_before = getattr(m, "open_seen", set())
    cells = read_mmscan_file(path)
    # round 29 (E): a look that classified no cell at all as ground (2026-11-19: picture mode out while the
    # inside zoom memory was in use, "ground 0, removed 3844") cannot tell ground from not-ground: its X / V cells are
    # no removals (each one vetoed a cell of seen ground; the junction where the next start lay lost its OPEN ground
    # and the start off the graph had no seen way back, hard stop off_graph_no_seen_way). Water (W) still counts
    blind = not any(c == "G" for (_x, _y, c, _cl) in cells)
    out["blind"] = blind
    for (x, y, c, cl) in cells:
        cx, cy = m.to_yd(x, y)
        sn = math.hypot(cx + 0.5 - wx, cy + 0.5 - wy)
        if c == "G":
            if sn <= OPEN_SEE_YD:
                g.append((x, y, "G", cl, sn))
        else:
            if m.grid_cell(x, y) in seen_before and (c == "W" or not blind):
                rm.append((x, y, c, None, sn))
            if c == "W":
                wat.append((x, y, sn))
    if g or rm:
        m.log_open(g + rm, src)
    if wat:
        m.log_mmwater(wat, src)
    m.log_cover([(pos[0], pos[1])], src)
    m.built = False
    out.update({"ground": len(g), "water": len(wat), "removed": len(rm)})
    return out


def water_files_for(res, csv_path, kind="water"):
    """Executor cell files: named in the result line (waterfile= / voidfile= / groundfile=, '-' = none) or
    walk2_<n>_<kind>.txt next to the CSV (also .tsv)."""
    cands = []
    keys = {"water": ("waterfile", "water_file", "watercells"), "void": ("voidfile", "void_file"),
            "ground": ("groundfile", "ground_file")}[kind]
    if res:
        for k in keys:
            v = res.get(k)
            if v and v != "-":
                cands.append(v)
    if csv_path:
        base = os.path.splitext(csv_path)[0]
        cands.append(base + "_%s.txt" % kind)
        cands.append(base + "_%s.tsv" % kind)
    out = []
    for c in cands:
        if csv_path and not os.path.isabs(c):
            c2 = os.path.join(os.path.dirname(csv_path), c)
            if os.path.exists(c2):
                c = c2
        if os.path.exists(c) and c not in out:
            out.append(c)
    return out


# ---------------------------------------------------------------------------
# world map water mask
# ---------------------------------------------------------------------------

def compile_color_test(expr):
    code = compile(expr, "<colour test>", "eval")
    for name in code.co_names:
        if name not in ("r", "g", "b", "abs", "min", "max"):
            raise SystemExit("colour test may only use r, g, b, abs, min, max (found %r)" % name)

    def test(r, g, b):
        return bool(eval(code, {"__builtins__": {}, "abs": abs, "min": min, "max": max},
                         {"r": r, "g": g, "b": b}))
    return test


def cmd_watermask(m, args):
    from PIL import Image
    if len(args.cal) != 2:
        raise SystemExit("need two --cal PX PY MX MY pairs")
    (p1x, p1y, m1x, m1y), (p2x, p2y, m2x, m2y) = [[float(v) for v in c] for c in args.cal]
    if abs(m2x - m1x) < 1e-6 or abs(m2y - m1y) < 1e-6:
        raise SystemExit("the calibration points must differ in x and in y")
    ax = (p2x - p1x) / (m2x - m1x)
    bx = p1x - ax * m1x
    ay = (p2y - p1y) / (m2y - m1y)
    by = p1y - ay * m1y
    test = compile_color_test(args.test)
    img = Image.open(args.image).convert("RGB")
    W, H = img.size
    px = img.load()
    # map extent covered by the picture
    mx0, mx1 = sorted(((0 - bx) / ax, (W - 1 - bx) / ax))
    my0, my1 = sorted(((0 - by) / ay, (H - 1 - by) / ay))
    mx0, my0 = max(0.0, mx0), max(0.0, my0)
    mx1, my1 = min(100.0, mx1), min(100.0, my1)
    rows = []
    i0, i1 = int(mx0 * m.sx), int(mx1 * m.sx)
    j0, j1 = int(my0 * m.sy), int(my1 * m.sy)
    for i in range(i0, i1 + 1):
        for j in range(j0, j1 + 1):
            x, y = (i + 0.5) / m.sx, (j + 0.5) / m.sy
            u, v = int(round(ax * x + bx)), int(round(ay * y + by))
            if 0 <= u < W and 0 <= v < H:
                r, g, b = px[u, v]
                if test(r, g, b):
                    rows.append(["%.4f" % x, "%.4f" % y])
    write_tsv(m.path("water_mask.tsv"), ["x", "y"], rows)
    print("water mask: %d water cells of %d tested, map box %.2f,%.2f - %.2f,%.2f -> %s" % (
        len(rows), (i1 - i0 + 1) * (j1 - j0 + 1), mx0, my0, mx1, my1, m.path("water_mask.tsv")))
    if args.preview:
        prev = img.copy()
        pp = prev.load()
        for x, y in rows:
            u, v = int(round(ax * float(x) + bx)), int(round(ay * float(y) + by))
            if 0 <= u < W and 0 <= v < H:
                pp[u, v] = (255, 0, 255)
        prev.save(args.preview)
        print("preview: %s" % args.preview)
    return 0


# ---------------------------------------------------------------------------
# render
# ---------------------------------------------------------------------------

def render(m, out, box=None, ppy=2.0, routes=None, targets=None, label=True, spots=None, show_void=False,
           show_clearance=False):
    """PNG of an area. box: (x0, y0, x1, y1) map percent. routes: list of point lists.
    targets: list of dicts {x, y, label, state}."""
    from PIL import Image, ImageDraw
    m.ensure()
    if box is None:
        cells = list(m.cls.keys())
        if not cells:
            box = (0, 0, 100, 100)
        else:
            i0 = min(c[0] for c in cells) - 10
            i1 = max(c[0] for c in cells) + 10
            j0 = min(c[1] for c in cells) - 10
            j1 = max(c[1] for c in cells) + 10
            box = (i0 / m.sx, j0 / m.sy, i1 / m.sx, j1 / m.sy)
    x0, y0, x1, y1 = box
    wx0, wy0 = m.to_yd(x0, y0)
    wx1, wy1 = m.to_yd(x1, y1)
    Wp = max(1, int((wx1 - wx0) * ppy))
    Hp = max(1, int((wy1 - wy0) * ppy))
    if Wp * Hp > 60e6:
        raise SystemExit("picture too large (%dx%d); use a smaller --ppy or --box" % (Wp, Hp))
    img = Image.new("RGB", (Wp, Hp), CLASS_COLORS[UNKNOWN])
    dr = ImageDraw.Draw(img)
    for c, v in m.cls.items():
        if v == UNKNOWN:
            continue
        u0 = (c[0] - wx0) * ppy
        v0 = (c[1] - wy0) * ppy
        if u0 + ppy < 0 or v0 + ppy < 0 or u0 > Wp or v0 > Hp:
            continue
        col = CLASS_COLORS[v]
        if v == SEED and c in m.seed_approach:
            col = (230, 200, 90)
        dr.rectangle([u0, v0, u0 + ppy - 1, v0 + ppy - 1], fill=col)
    if show_void:
        for c in getattr(m, "void", ()):
            u0 = (c[0] - wx0) * ppy
            v0 = (c[1] - wy0) * ppy
            if 0 <= u0 <= Wp and 0 <= v0 <= Hp and m.cls.get(c, UNKNOWN) == UNKNOWN:
                dr.rectangle([u0, v0, u0 + ppy - 1, v0 + ppy - 1], fill=(55, 30, 30))
    for c in getattr(m, "open", {}):
        u0 = (c[0] - wx0) * ppy
        v0 = (c[1] - wy0) * ppy
        if 0 <= u0 <= Wp and 0 <= v0 <= Hp:
            dr.rectangle([u0, v0, u0 + ppy - 1, v0 + ppy - 1], fill=OPEN_COLOR)
    for c in getattr(m, "mm_far", ()):
        u0 = (c[0] - wx0) * ppy
        v0 = (c[1] - wy0) * ppy
        if 0 <= u0 <= Wp and 0 <= v0 <= Hp:
            dr.rectangle([u0, v0, u0 + ppy - 1, v0 + ppy - 1], outline=(40, 70, 140))

    def P(x, y):
        a, b = m.to_yd(x, y)
        return ((a - wx0) * ppy, (b - wy0) * ppy)
    # nogo outlines
    for s in m.shapes:
        col = {"noexplore": (255, 160, 0), "water": (80, 160, 255), "levels": (0, 255, 190)}.get(
            s.get("cat"), (255, 120, 255))
        if s["kind"] == "circle":
            u, v = P(s["x"], s["y"])
            r = s["r"] * ppy
            dr.ellipse([u - r, v - r, u + r, v + r], outline=col)
        else:
            dr.polygon([P(px, py) for px, py in s["pts"]], outline=col)
    if show_clearance and hasattr(m, "gclr"):
        for i in range(len(m.gx)):
            if not m.galive[i]:
                continue
            u, v = (m.gx[i] - wx0) * ppy, (m.gy[i] - wy0) * ppy
            if 0 <= u <= Wp and 0 <= v <= Hp:
                c = m.gclr[i]
                col = (230, 40, 40) if c < 1.0 else ((240, 200, 40) if c < SIDE_OK_YD else (60, 220, 60))
                dr.rectangle([u - 1, v - 1, u + 1, v + 1], fill=col)
    for (p0, p1, hd, v, kind) in getattr(m, "stepdowns", []):
        u0, v0 = P(v[0], v[1])
        u1, v1 = P(v[2], v[3])
        dr.line([u0, v0, u1, v1], fill=(255, 150, 0) if kind == "step" else (255, 220, 120), width=2)
        dr.ellipse([u1 - 2, v1 - 2, u1 + 2, v1 + 2], fill=(255, 150, 0))
    for pr in getattr(m, "gportals", []):
        # round 16: portals (tp edges) in magenta, a dot at the far end
        u0, v0 = P(pr["x0"], pr["y0"])
        u1, v1 = P(pr["x1"], pr["y1"])
        dr.line([u0, v0, u1, v1], fill=(255, 0, 255), width=max(1, int(ppy / 3)))
        dr.ellipse([u1 - 3, v1 - 3, u1 + 3, v1 + 3], outline=(255, 0, 255))
    for (x, y, h) in m.stalls:
        u, v = P(x, y)
        k = max(2, ppy * 1.0)
        dr.line([u - k, v - k, u + k, v + k], fill=(255, 255, 255))
        dr.line([u - k, v + k, u + k, v - k], fill=(255, 255, 255))
    for pts in (routes or []):
        if len(pts) >= 2:
            xy = [P(p["x"], p["y"]) for p in pts]
            dr.line(xy, fill=(0, 255, 255), width=max(1, int(ppy / 2)))
            for p, q in zip(pts, xy):
                col = (255, 255, 255) if p.get("mode") == "run" else (0, 200, 255)
                dr.ellipse([q[0] - 2, q[1] - 2, q[0] + 2, q[1] + 2], fill=col)
    for s in (spots or []):
        u, v = P(s["x"], s["y"])
        dr.rectangle([u - 2, v - 2, u + 2, v + 2], outline=(255, 255, 0))
    state_col = {"visited": (60, 255, 60), "silent": (160, 255, 160), "failed": (255, 60, 60),
                 "todo": (255, 255, 255), "skip": (120, 120, 120)}
    for t in (targets or []):
        u, v = P(t["x"], t["y"])
        col = state_col.get(t.get("state"), (255, 255, 255))
        r = max(3, ppy * 1.2)
        dr.ellipse([u - r, v - r, u + r, v + r], outline=col)
        if label and t.get("label"):
            dr.text((u + r + 1, v - r), str(t["label"]), fill=col)
    d = os.path.dirname(os.path.abspath(out))
    os.makedirs(d, exist_ok=True)
    img.save(out)
    return out, (Wp, Hp)


# ---------------------------------------------------------------------------
# command line
# ---------------------------------------------------------------------------

def working_set_text():
    """Round 41: 'working set X GB (peak Y GB)' of this process (Windows; '' elsewhere or on failure)."""
    try:
        import ctypes
        import ctypes.wintypes as wt

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]
        k32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
        k32.GetCurrentProcess.restype = wt.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.POINTER(PMC), wt.DWORD]
        c = PMC()
        c.cb = ctypes.sizeof(PMC)
        if not psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
            return ""
        g = 1024.0 ** 3
        return "working set %.2f GB (peak %.2f GB)" % (c.WorkingSetSize / g, c.PeakWorkingSetSize / g)
    except Exception:       # not Windows: no number
        return ""


def driver_mutex_exists(name="Local\\WowHelperDriver"):
    """Round 41: True when the executor's single-driver mutex (WowHelper.cs DriverMutex) exists, i.e. an executor
    process is running a step now; None when it cannot be told (not Windows)."""
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
    except Exception:
        return None
    k32.OpenMutexW.restype = ctypes.c_void_p
    h = k32.OpenMutexW(0x00100000, False, name)      # SYNCHRONIZE
    if h:
        k32.CloseHandle(ctypes.c_void_p(h))
        return True
    return False


def compact_busy(m, quiet_s, stable_s=None):
    """Round 41: why compact must not run now ('' = it may): the executor's driver mutex exists; a log of the map
    folder (COMPACT_WATCH) was written within quiet_s seconds; or one changes size within stable_s seconds. The driver
    itself holds no lock between executor steps: these are the signs of a running campaign that the folder shows."""
    if driver_mutex_exists():
        return "the executor's driver mutex (Local\\WowHelperDriver) exists: a helper process is driving"
    now = time.time()
    sizes = {}
    for n in COMPACT_WATCH:
        p = m.path(n)
        if os.path.exists(p):
            st = os.stat(p)
            sizes[n] = st.st_size
            if quiet_s and now - st.st_mtime < quiet_s:
                return "%s was written %.0f s ago (less than %.0f s): a driver may be running" % (
                    n, now - st.st_mtime, quiet_s)
    time.sleep(COMPACT_STABLE_S if stable_s is None else stable_s)
    for n, sz in sizes.items():
        if os.path.getsize(m.path(n)) != sz:
            return "%s changed size while it was watched: a driver is writing" % n
    return ""


def cmd_compact(m, args):
    """Round 41: navmap.py --map <id> compact [--dry-run] [--keep-since yyyymmddHHMMSS] [--quiet-s S]."""
    if args.keep_since and not (args.keep_since.isdigit() and len(args.keep_since) == 14):
        print("compact: --keep-since wants yyyymmddHHMMSS (14 digits), not %r" % args.keep_since)
        return 1
    return m.compact_logs(dry_run=args.dry_run, keep_since=args.keep_since, quiet_s=args.quiet_s)


def write_default_nogo(m):
    path = m.path("nogo.tsv")
    if os.path.exists(path):
        return path
    rows = []
    if m.mapid == 1453:
        rows = [
            ["noexplore", "51.2 68.8 35", "Stockade hall, instance portal inside at unknown position; only proven "
                                          "ground here"],
            ["wcircle", "56.9 73.7 1.5", "canal water where the paladin drowned 2026-11-13 (1.5 yd: a run-speed "
                                          "walk passed 1.7 yd from here after the resurrection)"],
            ["wcircle", "55.4 69.3 3", "canal water, death position 2026-11-13 (release at 55.40 69.28)"],
        ]
    write_tsv(path, ["kind", "coords", "reason"], rows)
    return path


def plan_refusal_lines(m, P, start, goal, verified_only=False):
    """Round 42 (T29(1) P3, 2026-11-25 17:29: 'no route (start not within 3.0 yd of allowed ground)' with the start 5.75
    yd off a line): for a plan refused at its start or its goal, the distance from that end to the nearest known ground
    (a graph node with edges), so a goal failure is not read as a start failure. [] for any other plan."""
    out = []
    if P.ok:
        return out
    rs_ = P.reason or ""
    for what, (x, y), pre in (("start", start, "start not within"), ("goal", goal, "goal not within")):
        if not rs_.startswith(pre):
            continue
        d, at = m.nearest_ground(x, y, verified_only)
        if d is None:
            out.append("%s %.4f,%.4f: no known ground (a graph node with edges%s) within 60 yd" % (
                what, x, y, ", verified" if verified_only else ""))
        else:
            out.append("%s %.4f,%.4f: the nearest known ground (a graph node with edges%s) is %.1f yd away at "
                       "%.4f,%.4f" % (what, x, y, ", verified" if verified_only else "", d, at[0], at[1]))
    return out


# round 42 (review): bounds of plan --start-snap. Above 6.0 (the driver's own first plan) the start is not near known
# ground at all; with --out the route file's first hop is a straight line from the start to the node, over ground
# nobody walked and without a line_blocked test, so a route file is written only for the old snap of 3.0 or less
PLAN_START_SNAP_MAX = 6.0
PLAN_START_SNAP_OUT_MAX = 3.0


def plan_start_snap_error(snap, out=None):
    """Round 42 (review): '' when plan may use start snap snap (yd) with route file out, else the refusal."""
    if snap is None or not (0.0 <= snap <= PLAN_START_SNAP_MAX):
        return "--start-snap %s refused: allowed 0 to %.1f yd" % (snap, PLAN_START_SNAP_MAX)
    if out and snap > PLAN_START_SNAP_OUT_MAX:
        return "--start-snap %.1f with --out refused: a route file is written only with a start snap of %.1f yd or "                "less (its first hop would be a straight line of up to %.1f yd over ground nobody walked)" % (
                   snap, PLAN_START_SNAP_OUT_MAX, snap)
    return ""


def main(argv=None):
    setup_stdout()
    ap = argparse.ArgumentParser(description="NAV2 map tools")
    ap.add_argument("--map", type=int, default=1453)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("extract")
    p.add_argument("--wtf")
    p.add_argument("--list", action="store_true", help="list the sessions (tag, start, duration, rows, maps); "
                   "writes nothing")
    p.add_argument("--since", help="only sessions whose name starts at or after 'YYYY-mm-dd[ HH:MM]'")
    p.add_argument("--only", help="only sessions whose sanitized tag contains this text")
    p = sub.add_parser("demo")
    p.add_argument("csv")
    p.add_argument("--tag")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--force", action="store_true", help="remove this tag's rows from stepdown / portals / "
                   "demo_stands first and write them again")
    sub.add_parser("seed")
    p = sub.add_parser("stats")
    p.add_argument("--full", action="store_true", help="round 19: build from scratch (not from the kept products / "
                   "build cache); the cache is written again")
    p = sub.add_parser("plan")
    p.add_argument("coords", nargs=4, type=float)
    p.add_argument("--explore", action="store_true")
    p.add_argument("--verified", action="store_true")
    p.add_argument("--out")
    p.add_argument("--start-snap", type=float, default=3.0, help="round 42: how far the start may lie from known "
                   "ground (yd; default 3.0 as before: no snapping through a wall; at most %.1f, and with --out at most "
                   "%.1f: the first hop of a route file is a straight line nobody walked)" % (
                       PLAN_START_SNAP_MAX, PLAN_START_SNAP_OUT_MAX))
    p = sub.add_parser("render")
    p.add_argument("--box", nargs=4, type=float)
    p.add_argument("--ppy", type=float, default=2.0)
    p.add_argument("--route", action="append")
    p.add_argument("--void", action="store_true", help="draw minimap void cells (faint)")
    p.add_argument("--clearance", action="store_true", help="colour graph nodes by side clearance")
    p.add_argument("--out", required=True)
    p = sub.add_parser("watermask")
    p.add_argument("--image", required=True)
    p.add_argument("--cal", nargs=4, action="append", required=True, metavar=("PX", "PY", "MX", "MY"))
    p.add_argument("--test", default="b >= r + 8 and b >= g and r < 60 and b < 110")
    p.add_argument("--preview")
    p = sub.add_parser("ingest")
    p.add_argument("csv")
    p.add_argument("--result")
    p = sub.add_parser("cells")
    p.add_argument("file")
    p.add_argument("--kind", choices=("water", "void"), required=True)
    sub.add_parser("ambiguous")
    p = sub.add_parser("compact", help="round 41: rewrite void.tsv / mmwater.tsv / open.tsv into the smallest logs "
                       "that fold to the same state (verified before anything is replaced)")
    p.add_argument("--dry-run", action="store_true", help="everything except the replacing")
    p.add_argument("--keep-since", help="keep the void / mmwater rows of sessions from this stamp (yyyymmddHHMMSS) on "
                   "as they are (a later hand retraction of them still works)")
    p.add_argument("--quiet-s", type=float, default=COMPACT_QUIET_S, help="refuse when a log was written within "
                   "this many seconds (default %(default)s)")
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 2
    if args.cmd == "extract":
        return cmd_extract(args)
    write_default_scales()
    if args.cmd == "demo":
        demo_import(args.csv, args.tag, dry_run=args.dry_run, force=args.force)
        return 0
    m = NavMap(args.map)
    write_default_nogo(m)
    if args.cmd == "seed":
        seed_import(m)
        m.build(quiet=False)
    elif args.cmd == "stats":
        m.build(quiet=False, full=args.full)
    elif args.cmd == "plan":
        x0, y0, x1, y1 = args.coords
        err_ = plan_start_snap_error(args.start_snap, args.out)
        if err_:
            print("plan: %s" % err_)
            return 2
        P = m.plan((x0, y0), (x1, y1), explore=args.explore, verified_only=args.verified,
                   start_snap=args.start_snap)
        print(P.summary())
        for ln_ in plan_refusal_lines(m, P, (x0, y0), (x1, y1), args.verified):
            print(ln_)
        if P.ok:
            for q in P.points:
                print("  p %.4f %.4f %s %s" % (q["x"], q["y"], q["mode"], " ".join(q["flags"])))
            if args.out:
                write_route(args.out, m.mapid, m.sx, m.sy, P.points, "navmap.py plan %s" % stamp())
                print("wrote %s" % args.out)
    elif args.cmd == "render":
        routes = [parse_route(f)["points"] for f in (args.route or [])]
        out, size = render(m, args.out, tuple(args.box) if args.box else None, args.ppy, routes,
                           show_void=args.void, show_clearance=args.clearance)
        print("wrote %s (%dx%d)" % (out, size[0], size[1]))
    elif args.cmd == "watermask":
        return cmd_watermask(m, args)
    elif args.cmd == "ingest":
        res = parse_result_line(args.result) if args.result else None
        print(json.dumps(ingest_walk(m, res, args.csv, "manual:%d" % int(now_s()))))
    elif args.cmd == "ambiguous":
        cmd_ambiguous(m)
    elif args.cmd == "compact":
        return cmd_compact(m, args)
    elif args.cmd == "cells":
        pts = read_cell_file(args.file)
        if args.kind == "water":
            m.log_mmwater(pts, "file:%s" % os.path.basename(args.file))
        else:
            m.log_void(pts, "file:%s" % os.path.basename(args.file))
        print("logged %d %s points" % (len(pts), args.kind))
    return 0


if __name__ == "__main__":
    sys.exit(main())
