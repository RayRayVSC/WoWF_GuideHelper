#!/bin/bash
# seek.sh - (2026-11-26, mesh3d seek part, written offline, NEVER RUN LIVE) meet a WALKING NPC actively instead of
# waiting on its listed spot (the account owner: "walking NPCs: go and find them, do not wait blindly").
# SENDS KEYS TO THE GAME (through hand_1126/h.sh and the executor's look / tap steps).
# Plan: wowhelper_dev/mesh3d/code/seekplan.py loop --npc <id> --from-map <where the character stands>
#   - patrollers with way points (data/cmangos_classicdb/patrol_points.tsv): the loop on the 3D walk grid, walked
#     AGAINST the NPC's direction in chunks of <= 30 yd (both meet within one traversal); out-and-back paths
#     ("line"): one sweep of the part on the grid, then looks at its end until the NPC must have come by;
#   - walkers without way points listed in seekplan.AREA_WALKERS (11827, 11828 Park lawn): a ring of <= 20 yd
#     chunks round their area, repeated until the time limit.
# After every chunk a look: the fast form look:1:3 (no turn: the +-33 deg ahead, up to 3 label clicks; a face2
# first when the path ahead turns away) and every third chunk the full form look:6:4 (6 headings 60 deg apart,
# up to 4 clicks). A look identifies an NPC only by clicking its label: opened=<id>@.. = its window opened (counts
# as reached), seen=<id>:<bearing>:.. = it became the target at that bearing.
#   wanted id opened  -> reached (result=window)
#   wanted id seen    -> optional follow key (SEEK_FOLLOW_KEY), then approach by sight like mmgo.sh NOWALK=1
#                        (h.sh talk <id> <x> <y> 14 45 <bearing>), at most two tries (the second after a full look);
#                        when it is still not reached and the bearing is behind the direction of travel (passed),
#                        the traversal turns round once (loop / area mode).
# usage (from anywhere): bash hand_1126/seek.sh <npc_id>
# env: SEEK_LIMIT_S       time limit in s (default: the plan's = 1.2 x (traversal + approach) [+ end wait], at most
#                         720; area mode 360); never more than 720 / 360
#      SEEK_PLAN_DIR      use a plan made before (seekplan.py loop ... --outdir DIR) instead of planning from here;
#                         the character must then stand within SEEK_START_YD (4) of its start point
#      SEEK_LOOK_FAST     look form after most chunks (default 1:3)   SEEK_LOOK_FULL  full form (default 6:4)
#      SEEK_REPLANS       reroutes after a stalled walk (default 2 for the whole run)
#      SEEK_REJOIN_YD     after an approach the character walks back to the plan when farther than this (default 4)
#      SEEK_REV_CHUNKS    chunks walked after the one turn-round (default 6)
#      SEEK_FOLLOW_KEY    F1..F12: the key the account owner bound to the game's "follow target"; pressed once
#                         (executor step tap:<key>) when a look has made the wanted NPC the target (checked with the
#                         hud's target=), then the interact step without walking (h.sh talk <id> <pos> 0 28) every
#                         second for at most SEEK_FOLLOW_S (40) s. Other key names are refused (the tap step has no
#                         chat-box guard: a letter would be typed into an open chat box).
#      SEEK_RECORD=0      do not record through navmenu.py --hand-record
#      SEEK_ROOT          the wowhelper folder (default the one this file is in; tests use a
#                         scratch tree with a fake h.sh), SEEK_EXE (executor; default ./<EXE of h.sh>),
#                         SEEK_PY (default the mesh3d venv python), SEEK_PLANNER (default mesh3d/code/seekplan.py)
#      BW_WAIT_S, BW_RETRY_S: see hand_1126/bw_guard.sh
# Stops between steps: data/nav/STOP or data/npcmenu/ROUND_STOP (code 3). Every loop has a count and a time limit.
# The last line is always:
#   SEEK_END code=<n> why=<word> npc=<id> result=<window|silent|none> pos=<x,y> chunks=<n> secs=<n> back=<w>
# codes: 0 reached (window, or silent on the hard target) | 2 no plan / no route (why=plan_<word>, notstart) |
#        3 stop file | 4 a walk stalled after the allowed reroutes (why=stall), a step printed no result twice
#        (noexec), the flags say falling / swimming / dead (flags), a look ended on a safety word (look_<word>),
#        a walk ended with a word other than arrived / stall (walk_<word>; review 2026-11-26: only a stall is
#        rerouted) |
#        5 (round 2) the way back to the start did not arrive / was not walked (why=notback_<word>; result= keeps
#        what the seek got) |
#        6 not met: the whole loop walked (loop_walked), the line swept and its end watched (line_waited), the time
#        limit (timelimit) | 7 no position | 8 barwatch.exe would not stop | 9 usage
# (1 of the shared contract does not occur here.)
# (chase round 2, 2026-11-27, wowhelper_dev/chase2, written offline, NEVER RUN LIVE) THE WAY BACK: after code 0,
#   code 6 and code 4 with why stall / walk_offroute / walk_toofar / walk_timeout (not after a safety word, a stop
#   file, barwatch, noexec, flags or a look safety word) the character walks back to where seek.sh started (the
#   start point the menu's go put it on, so the next walk starts on known ground; 04:52 npc 11827 stood on the
#   park lawn and the next round refused to start). Every route walk is recorded (hand_1126/chase_lib.py segadd,
#   in logs/nav2/seek_<id>_<stamp>_run/walked.tsv); the way back = the recorded walks reversed (chase_lib.py
#   backplan; nothing is cut out: review fix 2026-11-27, a cut between near points could go through a wall);
#   when that line has a straight leg of more than
#   4.5 yd (an approach by sight or a follow moved the character off it), is too long for one walk (170 s) or
#   nothing was recorded: one walk-grid route instead (hand_1126/chase_reroute.py: exact end, learned blocks and
#   nogo closed; started at the height of the nearest recorded point within 6 yd when one is known, backplan's
#   here_z=). Before it one hud read: map / edit box / flags, and the character must stand within 1.5 yd of
#   where the last step left it (else someone else moved it: no walk back, code 5 notback_moved). One reroute
#   after a stall of the way back; any other end of it: code 5 why=notback_<word>. A stop file / barwatch during
#   the way back: code 3 / 8 with back=failed. The way back never starts another way back (BACKING flag).
#   SEEK_BACK=0: no way back (back=skipped). back= in SEEK_END: ok | failed | no (none wanted / not walked) |
#   skipped.
#   LEAD-IN: a route walk whose first point is 1 .. 4.5 yd from the character gets a lead-in file from where it
#   stands (chase_lib.py leadin); SEEK_REJOIN_YD default 4 -> 4.5 (one threshold with chase). (review fix
#   2026-11-27) Before a lead-in walk one fresh hud read judged by chase_lib.py gate --maxyd 1.5 against the
#   lead-in's first point (map / edit box / flags; moved by someone else): a failed gate ends code 4
#   why=leadin_<gate why>, nothing walked, no way back (as chase's gate=1.5).
#   UNKNOWN WORDS (2026-11-27, after the 05:59 capture freeze; the executor round 25 adds a safety word): a walk
#   word other than arrived / stall, a look word other than ok / notexact / stall / offroute and an interact2 word
#   (approach by sight, follow polls, picked-target polls) other than the known not-reached words nowindow /
#   notseen / stepsout / toofar / otherfloor / silent / wrongwindow (and stall for the approach) end the run there
#   (code 4 walk_<w> / look_<w> / talk_<w>): no further walk, no way back.
#   env: SEEK_BACK (1), SEEK_LPY (python for chase_lib.py, default python), SEEK_LIB (hand_1126/chase_lib.py),
#        SEEK_REROUTE (hand_1126/chase_reroute.py, run with SEEK_PY)
# (talk round 2, 2026-11-26 evening, NEVER RUN LIVE) hand_1126/pick_lib.sh is sourced (must be installed next to
# this file; hexflags / flagsbad / the exact-id opened= match come from it). data/npcmenu/keys.cfg:
#   FOLLOW_KEY=F1..F12        used as SEEK_FOLLOW_KEY when that variable is not set (the variable wins)
#   TARGET_FRIEND_KEY=F1..F12 before the first look, before the look after every chunk (after the face toward the
#                             path ahead) and before each look at a line's end: pick_by_key <npc> (no turn; at most
#                             SEEK_PICK_PRESSES (5) presses there, so that a miss costs about 5 s); when it
#                             makes the walker the target: with a follow key that key once, then talk_hard every
#                             second for at most SEEK_FOLLOW_S (40) s / 40 polls (window or silent how=hardkey =
#                             reached); without a follow key talk_recover (talk_hard with the "far" / "handed"
#                             recoveries). Not reached: the look and everything after it as before. A stop file
#                             during the pick: code 3; barwatch.exe that would not end: code 8.
# Without TARGET_FRIEND_KEY and FOLLOW_KEY in keys.cfg the script behaves exactly as before.
# (walkers4, 2026-11-27, wowhelper_dev/walkers4, written offline, NEVER RUN LIVE) SELECTED = REACHED for the ids of
#   data/npcmenu/select_reach_1453.tsv (the account owner's decision 4.b of 11:35: walking NPCs that open no window
#   for this character count as reached when they can be selected): when a look lists the wanted NPC in seen= (a
#   label click of that look made him the hud target) and the look did not START with him as the target
#   (start_target=, no stale target), the script prints
#   "<time> SEEK select npc=<id> result=silent how=look seen=<id>:<bearing>:<label> start_target=<t> pos=<x,y> ..."
#   and ends as reached (code 0, result=silent; the reached line says how=look too), then the usual way back. No key
#   is added. Otherwise the approach and everything after it as before. Ids not in the table (and a missing table):
#   exactly as before. SEEK_SELECT=0 switches it off for one run.
# Known gap (as before this round): after a follow key that did not lead to a talk the game's follow may still be
# running until the next walk presses a movement key; when the run ends right then (time limit) it keeps following.
T0=$(date +%s)
NPC=${1:-0}
CH=0
POS=unknown
RES=none
BK=no
BACKING=0
START=""
# stay_window (2026-11-28, written offline, NEVER RUN LIVE): HAND_KEEP_WINDOW=<npc id> (navmenu.py, the account owner's
# own start only; it must be this run's NPC): the talks by sight / follow polls use interact2 keep (H_IA_MODE=keep) and
# the picks PL_IAMODE=keep, so his window stays open; when he is reached (code 0) the way back is skipped (back=skipped,
# as SEEK_BACK=0) and nothing more is sent. A window opened by a LOOK step is closed by the executor's look itself (the
# look has no keep mode): seek then ends reached with that window closed. Not reached: unchanged.
KEEPID=${HAND_KEEP_WINDOW:-}; KM=close
# stay_window: h.sh talk with interact2 keep for the picked NPC (KM=keep); otherwise exactly the call of before
htalk() { if [ "$KM" = keep ]; then H_IA_MODE=keep bash hand_1126/h.sh talk "$@"; else bash hand_1126/h.sh talk "$@"; fi; }
final() { echo "SEEK_END code=$1 why=$2 npc=$NPC result=${3:-none} pos=${POS:-unknown} chunks=$CH secs=$(( $(date +%s) - T0 )) back=$BK"; exit $1; }
# (round 2) the codes after which the character walks back to START
backwanted() {
  [ -n "$START" ] || return 1
  case "$1" in
    0|6) return 0;;
    4) case "$2" in stall|walk_offroute|walk_toofar|walk_timeout) return 0;; esac;;
  esac
  return 1
}
# (round 2) end: during the way back (BACKING=1) never walks again (review M4): code 3 / 8 keep their code, every
# other end is code 5 notback_<why>; otherwise the way back first when wanted
end() {
  if [ "$BACKING" = "1" ]; then
    BK=failed
    case "$1" in 3|8) final "$1" "$2" "${3:-$RES}";; esac
    final 5 "notback_$2" "${3:-$RES}"
  fi
  if backwanted "$1" "$2"; then
    if [ "${SEEK_BACK:-1}" = "0" ] || { [ -n "$KEEPID" ] && [ "$1" = 0 ]; }; then BK=skipped
    else BACKING=1; seek_back "$1" "$2" "${3:-none}"; fi
  fi
  final "$1" "$2" "${3:-none}"
}
case "$NPC" in ''|*[!0-9]*) echo "usage: seek.sh <npc_id>"; NPC=0; end 9 usage;; esac
[ $# -eq 1 ] || { echo "usage: seek.sh <npc_id>"; end 9 usage; }
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
CDPATH= cd "${SEEK_ROOT:-$AT}" || end 9 usage
if [ ! -f hand_1126/bw_guard.sh ] || [ ! -f hand_1126/h.sh ]; then echo "seek: hand_1126/bw_guard.sh or h.sh missing"; end 9 usage; fi
. ./navhome.sh && nh_hand "$SEEK_EXE" || end 9 usage
. hand_1126/bw_guard.sh || end 9 usage
. hand_1126/planner_reply.sh || end 9 usage
[ -f hand_1126/pick_lib.sh ] || { echo "seek: hand_1126/pick_lib.sh missing"; end 9 usage; }
. hand_1126/pick_lib.sh || end 9 usage
if [ -n "$KEEPID" ]; then
  if [ "$KEEPID" != "$NPC" ]; then echo "seek: HAND_KEEP_WINDOW=$KEEPID is not this run's npc $NPC"; KEEPID=""; end 9 usage; fi
  KM=keep; PL_IAMODE=keep
fi

# ---------------------------------------------------------------- settings
LOGD=../logs/nav2
PYX=${SEEK_PY:-$NH_POSIX/wowhelper_dev/mesh3d/venv/Scripts/python.exe}
PLANNER=${SEEK_PLANNER:-$NH_MIXED/wowhelper_dev/mesh3d/code/seekplan.py}
LFAST=${SEEK_LOOK_FAST:-1:3}
LFULL=${SEEK_LOOK_FULL:-6:4}
MAXREPL=${SEEK_REPLANS:-2}
REJOIN=${SEEK_REJOIN_YD:-4.5}
# (round 2) the walked segments, the lead-ins and the way back
LPY=${SEEK_LPY:-python}
LIB=${SEEK_LIB:-hand_1126/chase_lib.py}
REROUTE=${SEEK_REROUTE:-hand_1126/chase_reroute.py}
for F in "$LIB" "$REROUTE"; do [ -f "$F" ] || { echo "seek: $F missing"; end 9 usage; }; done
RUN=$LOGD/seek_${NPC}_$(date +%m%d_%H%M%S)_run
mkdir -p "$RUN" || end 9 usage
RUNW=$(cd "$RUN" && pwd -W 2>/dev/null || pwd)
WLOG=$RUNW/walked.tsv
LIN=0
REVCH=${SEEK_REV_CHUNKS:-6}
# the executor and its prefixes are taken from h.sh, so that the character hash and the navset keys stay the same
B=$NH_B; P=$NH_P; X=$NH_X
# (talk round 2) the picks of pick_lib.sh use the same executor
PICK_EXE=${PICK_EXE:-$X}
FK=""
if [ -n "$SEEK_FOLLOW_KEY" ]; then
  case "$SEEK_FOLLOW_KEY" in
    F[1-9]|F1[0-2]) FK=$SEEK_FOLLOW_KEY;;
    *) echo "$(date +%T) SEEK_FOLLOW_KEY=$SEEK_FOLLOW_KEY refused (only F1..F12; the tap step has no chat-box guard): follow off";;
  esac
else
  FK=$(pick_follow_key)
fi
# (walkers4) selected = reached for the ids of this table (column 1, after the header; '#' lines are comments)
SELF=data/npcmenu/select_reach_1453.tsv
SELR=0
if [ "${SEEK_SELECT:-1}" != "0" ] && [ -f "$SELF" ] && awk -F'\t' -v k="$NPC" '!/^#/ && !h { h=1; next } !/^#/ && $1==k { f=1 } END { exit !f }' "$SELF"; then SELR=1; fi

# ---------------------------------------------------------------- helpers
stopf() { for S in data/nav/STOP data/npcmenu/ROUND_STOP; do [ -f "$S" ] && { echo "$S"; return 0; }; done; return 1; }
stopcheck() { local SF; if SF=$(stopf); then echo "$(date +%T) SEEK stop file $SF present: $1"; end 3 stop "$RES"; fi; }
hudpos() { echo "$1" | grep -a -o "pos=[0-9.,]*" | head -1 | cut -c5- | cut -d, -f1,2; }
setpos() { local p; p=$(hudpos "$1"); [ -n "$p" ] && POS=$p; }
yd() { awk -v a="$1" -v b="$2" 'BEGIN{split(a,p,",");split(b,q,",");dx=(p[1]-q[1])*17.7;dy=(p[2]-q[2])*11.8;printf "%.1f", sqrt(dx*dx+dy*dy)}'; }
gt() { awk -v a="$1" -v b="$2" 'BEGIN{exit !(a+0>b+0)}'; }
# (review 2026-11-26) the executor prints flags1 as five UPPER-case hex digits (X5) and h.sh hud greps lower case
# only, so a digit A-F cuts the value; only a full five-digit value is used (a cut one is unknown, never shifted):
# hexflags / flagsbad of pick_lib.sh
# (review 2026-11-26) every step that sends keys goes through bw_guard (the direct executor calls included)
guard() { bw_guard || end 8 barwatch "$RES"; }
elapsed() { echo $(( $(date +%s) - T0 )); }
behind() { awk -v b="$1" -v h="$2" 'BEGIN{d=b-h; while(d>180)d-=360; while(d<-180)d+=360; if(d<0)d=-d; exit !(d>100)}'; }
rec() {
  [ "${SEEK_RECORD:-1}" = "0" ] && return 0
  python -B navmenu.py --hand-record --npc "$NPC" --result "$1" --note "seek $(date +%m-%d\ %H:%M): $2" 2>&1 | tail -n 1 | cut -c1-60
}
reached() { RES=$1; echo "$(date +%T) SEEK reached npc $NPC: $1 ($2)"; rec "$1" "$2"
  # stay_window: with HAND_KEEP_WINDOW a window opened by a LOOK step was closed by that look (no keep mode there)
  case "$KEEPID:$2" in ?*:"window opened during"*) echo "$(date +%T) SEEK_KEEP_LOOKCLOSED npc=$NPC: his window opened in a look step and the look closed it itself";; esac
  end 0 reached "$1"; }
hud_check() {
  local H; H=$(bash hand_1126/h.sh hud); echo "$(date +%T) hud: $H"
  setpos "$H"
  if flagsbad "$H"; then echo "$(date +%T) flags say falling / swimming / dead: stopping"; end 4 flags "$RES"; fi
}
envget() { grep -a -m 1 "^$1=" "$PD/plan.env" | cut -d= -f2-; }
row() { awk -F'\t' -v k="$1" 'NR>1 && $1==k' "$PD/plan.tsv"; }
nearz() { awk -F'\t' -v p="$POS" 'BEGIN{split(p,q,",")} NR>1{d=(($2-q[1])*17.7)^2+(($3-q[2])*11.8)^2; if(!s||d<b){b=d;z=$6;s=1}} END{print z}' "$1.z.tsv" 2>/dev/null; }

REPL=0
RRN=0
# (round 2) segrec <file> <h.sh route output>: record a walked route file for the way back (no key; one python call)
segrec() {
  local S; S=$("$LPY" -B "$LIB" segadd --log "$WLOG" --file "$1" --hout "$2" 2>&1 | grep -a "^SEG " | tail -n 1)
  case "$S" in *ok=1*) ;; *) echo "$(date +%T) walked segment not recorded: ${S:-no SEG line}";; esac
}
# (round 2) leadin_of <file>: WF = a lead-in file from POS onto the file when POS is 1 .. 4.5 yd from its first
# point, else the file itself
WF=""
leadin_of() {
  WF=$1
  case "$POS" in ''|unknown) return 0;; esac
  LIN=$((LIN+1))
  local G="$RUNW/leadin_$LIN.txt" L
  L=$("$LPY" -B "$LIB" leadin --file "$1" --pos "$POS" --out "$G" 2>&1 | grep -a "^LEADIN" | tail -n 1)
  case "$L" in *ok=1*) ;; *) return 0;; esac
  # (review fix 2026-11-27) the lead-in starts at POS of the last step's output: one fresh hud read first; the
  # character must stand within 1.5 yd of the lead-in's first point (= POS), on map 1453, no edit box, no bad flags
  local H GT GW
  H=$("$X" $LOGD "$B;hud" 2>&1)
  GT=$(echo "$H" | "$LPY" -B "$LIB" gate --first "$POS" --maxyd 1.5 2>&1 | grep -a "^GATE " | tail -n 1)
  case "$GT" in
    *ok=1*) WF=$G; echo "$(date +%T) lead-in onto $(basename "$1"): $L (hud gate: ${GT:0:80})";;
    *) GW=$(echo "$GT" | grep -a -o "why=[a-z_]*" | cut -c5-)
       echo "$(date +%T) SEEK stopped: hud before the lead-in onto $(basename "$1"): ${GT:-no GATE line}: nothing walked"
       end 4 "leadin_${GW:-nogate}" "$RES";;
  esac
}
# reroute_walk <x> <y> <z> <z of here> <tag>: a fresh walk-grid route from POS to the point, walked once.
# 0 = arrived | 1 = no route / not arrived
reroute_walk() {
  RRN=$((RRN+1))
  local F="$PDW/reroute_${RRN}_$5.txt" RR ZA=""
  [ -n "$4" ] && ZA="--z $4"
  if ! planner_reply REROUTE - "$PYX" -B "$PLANNER" reroute --from-map ${POS/,/ } $ZA --to "$1" "$2" "$3" --out "$F"; then
    echo "$(date +%T) reroute $5 to $1,$2: ${PLAN_LINE:0:160}"
    return 1
  fi
  RR=$PLAN_LINE
  echo "$(date +%T) reroute $5 to $1,$2: ${RR:0:160}"
  stopcheck "before the rerouted walk"
  guard
  hstep route "$F" 60; local rc=$?
  case $rc in 8) end 8 barwatch "$RES";; 2) end 4 noexec "$RES";; esac
  setpos "$HOUT"
  segrec "$F" "$HOUT"
  echo "$(date +%T) rerouted walk: ${HOUT:0:160}"
  case "$HOUT" in *result=arrived*) return 0;; esac
  walkword "$HOUT"
  return 1
}
# (review 2026-11-26) only a stall may be followed by another walk from where the character stands; offroute and
# every other word (fall, water, combat, chatfocus, dead, ...) end the run there
walkword() {
  local w; w=$(echo "$1" | grep -a -o "result=[a-z_]*" | head -n 1 | cut -c8-)
  case "$w" in stall) return 0;; esac
  echo "$(date +%T) SEEK stopped: the walk ended with '${w:-no result word}': no further walk"
  end 4 "walk_${w:-noresult}" "$RES"
}
# (2026-11-27, unknown words) talkword <interact2 output> <what> [stall]: returns 0 when the interact2 result word
# is a known not-reached word (the caller may go on); any other word (chatfocus, leftover, water, fall, combat,
# dead, keylost, offroute, a new safety word such as the round-25 capture-freeze word, ...) or no result line ends
# the run there: code 4 talk_<w> (noexec without a line), no further walk, no way back. 'stall' is accepted only
# with the third argument (the approach walks; a stall may be followed by another walk, as walkword).
talkword() {
  local w; w=$(echo "$1" | grep -a -o "result=[a-z_]*" | head -n 1 | cut -c8-)
  case "$w" in
    nowindow|notseen|stepsout|toofar|otherfloor|silent|wrongwindow) return 0;;
    stall) [ -n "$3" ] && return 0;;
    '') echo "$(date +%T) SEEK stopped: $2 printed no interact2 result: no further step"; end 4 noexec "$RES";;
  esac
  echo "$(date +%T) SEEK stopped: $2 ended with '$w': no further walk"
  end 4 "talk_$w" "$RES"
}
# walk_file <file> <timeout> <goal x> <goal y> <goal z>: walk a route file; a stall gets reroutes while the run's
# budget SEEK_REPLANS lasts. 0 = arrived | 1 = stalled for good
walk_file() {
  stopcheck "before a walk"
  guard
  leadin_of "$1"
  hstep route "$WF" "$2"; local rc=$?
  case $rc in 8) end 8 barwatch "$RES";; 2) end 4 noexec "$RES";; esac
  setpos "$HOUT"
  segrec "$WF" "$HOUT"
  echo "$(date +%T) walk $(basename "$WF"): ${HOUT:0:160}"
  case "$HOUT" in *result=arrived*) return 0;; esac
  walkword "$HOUT"
  while [ $REPL -lt $MAXREPL ]; do
    REPL=$((REPL+1))
    stopcheck "before reroute $REPL"
    reroute_walk "$3" "$4" "$5" "$(nearz "$1")" "stall$REPL" && return 0
  done
  return 1
}
LOUT=""
# look_do <fast|full>: one look; LOUT = its result line
look_do() {
  stopcheck "before a look"
  local L=$LFAST
  [ "$1" = "full" ] && L=$LFULL
  guard
  LOUT=$("$X" $LOGD "$P;look:$L" 2>&1 | grep -a "look result=" | head -n 1)
  if [ -z "$LOUT" ]; then
    echo "$(date +%T) look:$L printed no result (the executor did not run); one retry in ${BW_RETRY_S:-3} s"
    sleep ${BW_RETRY_S:-3}
    bw_guard || end 8 barwatch "$RES"
    LOUT=$("$X" $LOGD "$P;look:$L" 2>&1 | grep -a "look result=" | head -n 1)
    [ -z "$LOUT" ] && end 4 noexec "$RES"
  fi
  echo "$(date +%T) look:$L ${LOUT:0:240}"
  local LR; LR=$(echo "$LOUT" | grep -a -o "look result=[a-z_]*" | head -n 1 | cut -c13-)
  case "$LR" in ok|notexact|stall|offroute) ;; *) echo "$(date +%T) look ended with '$LR': stopping"; end 4 "look_${LR:-none}" "$RES";; esac
  setpos "$LOUT"
}
seen_bearing() { echo "$1" | grep -a -o "seen=[^ ]*" | cut -c6- | tr '|' '\n' | grep -a "^$NPC:" | head -n 1 | cut -d: -f2; }
opened_it() { openedid "$NPC" "$1"; }
# approach_try <bearing>: interact2 by sight toward the bearing (the listed position is unknown for a walker: a
# point 10 yd along the bearing, the facing given so the executor does not trust it). 0 = reached
approach_try() {
  stopcheck "before an approach"
  local E T
  E=$(awk -v p="$POS" -v b="$1" 'BEGIN{split(p,q,",");r=b*3.14159265/180;printf "%.4f %.4f", q[1]+cos(r)*10/17.7, q[2]+sin(r)*10/11.8}')
  guard
  T=$(htalk "$NPC" $E 14 45 "${1%.*}")
  echo "$(date +%T) approach toward bearing $1: ${T:0:200}"
  setpos "$T"
  case "$T" in
    *result=window*) reached window "interact2 by sight at bearing $1";;
    *result=silent*how=hardkey*) reached silent "hard target silent at bearing $1";;
  esac
  talkword "$T" "the approach toward bearing $1" stall
  return 1
}
# follow_try: only with SEEK_FOLLOW_KEY and the wanted NPC as the hud's target. 0 = reached (does not return)
follow_try() {
  [ -z "$FK" ] && return 1
  local H TG T PP i=0 t1
  H=$(bash hand_1126/h.sh hud)
  TG=$(echo "$H" | grep -a -o "target=[0-9]*" | head -n 1 | cut -c8-)
  if [ "$TG" != "$NPC" ]; then echo "$(date +%T) follow: target is '${TG:-none}', not $NPC: key not pressed"; return 1; fi
  stopcheck "before the follow key"
  guard
  "$X" $LOGD "$B;tap:$FK" >/dev/null 2>&1
  echo "$(date +%T) follow: $FK pressed (target $NPC); interact without walking every second for up to ${SEEK_FOLLOW_S:-40} s"
  t1=$(date +%s)
  while [ $i -lt 40 ] && [ $(( $(date +%s) - t1 )) -lt ${SEEK_FOLLOW_S:-40} ]; do
    i=$((i+1))
    stopcheck "during the follow"
    PP=$(hudpos "$(bash hand_1126/h.sh hud)")
    [ -n "$PP" ] && POS=$PP
    guard
    T=$(htalk "$NPC" ${POS/,/ } 0 28)
    case "$T" in
      *result=window*) reached window "follow key $FK, interact after $i polls";;
      *result=silent*how=hardkey*) reached silent "follow key $FK, hard target silent after $i polls";;
    esac
    talkword "$T" "follow poll $i"
    sleep 1
  done
  echo "$(date +%T) follow: not reached after $i polls"
  return 1
}
# (2026-11-27, unknown words) pickword <what>: the result word of pick_lib's last talk_hard (TH_LINE); a known
# not-reached word or one of pick_lib's own nothing-sent words goes on, anything else ends the run (code 4
# talk_<w>; noexec ends code 4 noexec), as talkword
pickword() {
  local w; w=$(echo "$TH_LINE" | grep -a -o "result=[a-z_]*" | head -n 1 | cut -c8-)
  case "$w" in
    nowindow|notseen|stepsout|toofar|otherfloor|silent|wrongwindow|window_unverified|notarget|nohud|stopfile|'') return 0;;
    noexec) echo "$(date +%T) SEEK stopped: $1 printed no interact2 result twice"; end 4 noexec "$RES";;
  esac
  echo "$(date +%T) SEEK stopped: $1 ended with '$w': no further walk"
  end 4 "talk_$w" "$RES"
}
# (talk round 2) seek_pick: only with TARGET_FRIEND_KEY in keys.cfg; before a top-level look. Returns 0 when not
# reached (the look follows); reached ends the script
seek_pick() {
  pick_on || return 0
  local rc T i=0 t1
  stopcheck "before a pick"
  PICK_PRESSES=${SEEK_PICK_PRESSES:-5} pick_by_key "$NPC"; rc=$?
  case $rc in 3) stopcheck "during the pick"; end 3 stop "$RES";; 8) end 8 barwatch "$RES";; 0) ;; *) return 0;; esac
  if [ -n "$FK" ]; then
    stopcheck "before the follow key"
    guard
    "$X" $LOGD "$B;tap:$FK" >/dev/null 2>&1
    echo "$(date +%T) follow: $FK pressed (picked by the target key); talk_hard every second for up to ${SEEK_FOLLOW_S:-40} s"
    t1=$(date +%s)
    while [ $i -lt 40 ] && [ $(( $(date +%s) - t1 )) -lt ${SEEK_FOLLOW_S:-40} ]; do
      i=$((i+1))
      stopcheck "during the follow"
      guard
      talk_hard "$NPC" || end 8 barwatch "$RES"
      [ -n "$PL_HPOS" ] && POS=$PL_HPOS
      case "$TH_WORD" in
        window) reached window "target key, follow key $FK, talk_hard after $i polls";;
        silent) reached silent "target key, follow key $FK, hard target silent after $i polls";;
      esac
      pickword "picked-target poll $i"
      sleep 1
    done
    echo "$(date +%T) follow: not reached after $i polls"
    return 0
  fi
  talk_recover "$NPC" - - ""; rc=$?
  [ -n "$PL_HPOS" ] && POS=$PL_HPOS
  case $rc in
    0) case "$TH_WORD" in
         window) reached window "target key, talk_hard";;
         silent) reached silent "target key, hard target silent";;
       esac;;
    3) stopcheck "during the hard-target talk"; end 3 stop "$RES";;
    8) end 8 barwatch "$RES";;
  esac
  pickword "the picked-target talk"
  echo "$(date +%T) pick: the walker was picked but did not answer: the look follows"
  return 0
}
# (walkers4) select_try <bearing>: only for an id of select_reach_1453.tsv (SELR=1) and only right after a look that
# listed him in seen=. The executor lists an id in seen= only when, after one of its label clicks, the hud's
# TARGET_ID was that id (WowHelperNav.cs NavLookClickAt / NavLookClassify: changed to the id, or unchanged with an
# error); with start_target= (the hud target when the look began) not this id, the first listing can only come
# from a click that CHANGED the target to him: he was selected. No hud read is added (a later click of the same look
# may already have selected his walking companion, e.g. 11828 next to 11827). Reached (does not return) then; a look
# that began with him as the target (stale: start_target=<id>) is not counted and returns 1 (approach etc. as before).
select_try() {
  [ "$SELR" = "1" ] || return 1
  local ST SN
  ST=$(echo "$LOUT" | grep -a -o "start_target=[0-9-]*" | head -n 1 | cut -c14-)
  SN=$(echo "$LOUT" | grep -a -o "seen=[^ ]*" | cut -c6- | tr '|' '\n' | grep -a "^$NPC:" | head -n 1)
  case "$ST" in ''|*[!0-9]*) ST="";; esac
  if [ -z "$ST" ] || [ "$ST" = "$NPC" ]; then
    echo "$(date +%T) select: the look's start_target is '${ST:-missing}' (npc $NPC already the target, or unknown): not counted"
    return 1
  fi
  echo "$(date +%T) SEEK select npc=$NPC result=silent how=look seen=$SN start_target=$ST pos=$POS (a label click of this look made npc $NPC the hud target; $SELF)"
  reached silent "how=look: selected by the look at bearing $1"
}
LASTB=""
# handle_look: 0 = not seen | 2 = seen but not reached (LASTB = its last bearing); reached ends the script
handle_look() {
  LASTB=""
  if opened_it "$LOUT"; then reached window "window opened during the look"; fi
  local BR; BR=$(seen_bearing "$LOUT")
  [ -z "$BR" ] && return 0
  LASTB=$BR
  echo "$(date +%T) npc $NPC seen at bearing $BR"
  select_try "$BR"
  follow_try
  approach_try "$BR"
  look_do full
  if opened_it "$LOUT"; then reached window "window opened during the second look"; fi
  BR=$(seen_bearing "$LOUT")
  if [ -n "$BR" ]; then LASTB=$BR; approach_try "$BR"; fi
  return 2
}

# (round 2) seek_back <code> <why> <result>: the way back to START; never returns (ends through final; a helper
# that calls end meanwhile sees BACKING=1 and ends with code 3 / 8 / 5, never a second way back). Own minimal calls:
# no walk_file / reroute_walk / walkword here.
# backword <h.sh route output>: the result word
backword() { echo "$1" | grep -a -o "result=[a-z_]*" | head -n 1 | cut -c8-; }
# back_grid <from x,y> <start z> <tag> [<z of here>]: chase_reroute.py to START into $RUNW/back_<tag>.txt; BF / BTO
# set; 0 = ok. (review fix 2026-11-27) with a z of here (backplan's here_z=) the route starts on that floor
back_grid() {
  local RR LEN ZA=""
  BF="$RUNW/back_$3.txt"
  case "${4:-}" in ''|-) ;; *) ZA="--z $4";; esac
  if ! planner_reply REROUTE - "$PYX" -B "$REROUTE" --from-map ${1/,/ } $ZA --to ${START/,/ } "$2" --out "$BF"; then
    echo "$(date +%T) way back, grid route ($3): ${PLAN_LINE:0:200}"
    return 1
  fi
  RR=$PLAN_LINE
  echo "$(date +%T) way back, grid route ($3): ${RR:0:200}"
  LEN=$(echo "$RR" | grep -a -o "len_yd=[0-9.]*" | cut -c8-)
  BTO=$(awk -v l="${LEN:-60}" 'BEGIN{t=int(l/7*1.6+20); if(t>170)t=170; if(t<30)t=30; print t}')
  return 0
}
seek_back() {
  local OC=$1 OW=$2 OR=$3 H HP G BP SZ HZ W rc
  echo "$(date +%T) SEEK the way back to the start $START (after code $OC $OW, result $OR)"
  stopcheck "before the way back"
  guard
  H=$("$X" $LOGD "$B;hud" 2>&1)
  G=$(echo "$H" | "$LPY" -B "$LIB" gate --first - 2>&1 | grep -a "^GATE " | tail -n 1)
  HP=$(echo "$G" | grep -a -o "pos=[0-9.,]*" | head -n 1 | cut -c5-)
  case "$G" in
    *ok=1*) ;;
    *) W=$(echo "$G" | grep -a -o "why=[a-z_]*" | cut -c5-); echo "$(date +%T) hud before the way back: ${G:-no GATE line}: not walked"
       BK=no; [ -n "$HP" ] && POS=$HP; final 5 "notback_${W:-nopos}" "$OR";;
  esac
  if [ -n "$POS" ] && [ "$POS" != unknown ] && gt "$(yd "$HP" "$POS")" 1.5; then
    echo "$(date +%T) the character stands $(yd "$HP" "$POS") yd from where the last step left it ($POS): moved by someone else, not walked"
    BK=no; POS=$HP; final 5 notback_moved "$OR"
  fi
  POS=$HP
  BP=$("$LPY" -B "$LIB" backplan --log "$WLOG" --pos "$POS" --start "$START" --out "$RUNW/back_walked.txt" 2>&1 | grep -a "^BACK " | tail -n 1)
  echo "$(date +%T) way back plan: ${BP:-no BACK line}"
  SZ=$(echo "$BP" | grep -a -o "start_z=[0-9.-]*" | cut -c9-)
  HZ=$(echo "$BP" | grep -a -o "here_z=[0-9.-]*" | cut -c8-)
  case "$BP" in
    *none=1*) BK=ok; final "$OC" "$OW" "$OR";;
    *ok=1*) BF=$(echo "$BP" | grep -a -o "file=[^ ]*" | cut -c6-); BTO=$(echo "$BP" | grep -a -o "timeout=[0-9]*" | cut -c9-);;
    *)
      if [ -z "$SZ" ] || [ "$SZ" = "-" ]; then BK=failed; final 5 notback_noz "$OR"; fi
      back_grid "$POS" "$SZ" grid "$HZ" || { BK=failed; final 5 notback_noroute "$OR"; };;
  esac
  stopcheck "before the walk back"
  guard
  hstep route "$BF" "${BTO:-60}"; rc=$?
  case $rc in 8) BK=failed; final 8 barwatch "$OR";; 2) BK=failed; final 5 notback_noexec "$OR";; esac
  setpos "$HOUT"
  echo "$(date +%T) walk back $(basename "$BF"): ${HOUT:0:160}"
  W=$(backword "$HOUT")
  [ "$W" = arrived ] && { BK=ok; final "$OC" "$OW" "$OR"; }
  if [ "$W" = stall ] && [ -n "$SZ" ] && [ "$SZ" != "-" ]; then
    stopcheck "before the reroute of the way back"
    if back_grid "$POS" "$SZ" stall "$(nearz "$BF")"; then
      guard
      hstep route "$BF" "${BTO:-60}"; rc=$?
      case $rc in 8) BK=failed; final 8 barwatch "$OR";; 2) BK=failed; final 5 notback_noexec "$OR";; esac
      setpos "$HOUT"
      echo "$(date +%T) walk back $(basename "$BF"): ${HOUT:0:160}"
      W=$(backword "$HOUT")
      [ "$W" = arrived ] && { BK=ok; final "$OC" "$OW" "$OR"; }
    fi
  fi
  BK=failed
  final 5 "notback_${W:-noresult}" "$OR"
}

# ---------------------------------------------------------------- start
echo "$(date +%T) seek npc=$NPC root=$(pwd) look fast=$LFAST full=$LFULL follow=${FK:-off} select=$([ "$SELR" = 1 ] && echo look || echo off)"
stopcheck "nothing walked"
H=$(bash hand_1126/h.sh hud); echo "$(date +%T) hud: $H"
POS=$(hudpos "$H")
if [ -z "$POS" ]; then POS=unknown; echo "$(date +%T) the hud gave no position: nothing walked"; end 7 nopos; fi
if flagsbad "$H"; then echo "$(date +%T) flags say falling / swimming / dead: nothing walked"; end 4 flags; fi
START=$POS
echo "$(date +%T) start point for the way back: $START (run folder $RUN)"
IND=0
F1=$(hexflags "$H")
if [ -n "$F1" ]; then [ $(( 0x$F1 & 0x400 )) -ne 0 ] && IND=1
else echo "$(date +%T) WARN the hud flags are missing or cut: planned as outdoors"; fi
if ! bw_guard; then end 8 barwatch; fi

if [ -n "$SEEK_PLAN_DIR" ]; then
  PD=$SEEK_PLAN_DIR
  [ -f "$PD/plan.env" ] && [ -f "$PD/plan.tsv" ] || { echo "seek: no plan.env / plan.tsv in $PD"; end 2 plan_missing; }
  if ! "$PYX" -B "${PLANNER%/*}/seek_ready.py" "$PD" "$NPC"; then
    echo "seek: supplied plan is stale, rejected or belongs to another NPC; replan"
    end 2 plan_unverified
  fi
  echo "$(date +%T) plan given: $PD"
else
  PD=$LOGD/seek_${NPC}_$(date +%m%d_%H%M%S)
  mkdir -p "$PD" || end 9 usage
  PDW0=$(cd "$PD" && pwd -W 2>/dev/null || pwd)
  if planner_reply SEEKPLAN "$NPC" "$PYX" -B "$PLANNER" loop --npc "$NPC" --from-map ${POS/,/ } --indoors $IND --outdir "$PDW0"; then
    echo "$(date +%T) plan: ${PLAN_LINE:0:300}"
  else
    echo "$(date +%T) plan: ${PLAN_LINE:0:300}"
    end 2 "plan_$PLAN_WHY"
  fi
fi
PDW=$(cd "$PD" && pwd -W 2>/dev/null || pwd)
MODE=$(envget MODE); N=$(envget NCHUNK); LIMIT=$(envget LIMIT_S); APPR=$(envget APPROACH)
case "$N" in ''|*[!0-9]*) echo "seek: plan.env without NCHUNK"; end 2 plan_bad;; esac
[ "$N" -ge 1 ] || end 2 plan_bad
case "$MODE" in loop|line) CAP=720;; area) CAP=360;; *) echo "seek: unknown MODE '$MODE'"; end 2 plan_bad;; esac
case "$LIMIT" in ''|*[!0-9]*) LIMIT=$CAP;; esac
[ -n "$SEEK_LIMIT_S" ] && case "$SEEK_LIMIT_S" in *[!0-9]*) ;; *) LIMIT=$SEEK_LIMIT_S;; esac
[ "$LIMIT" -gt $CAP ] && LIMIT=$CAP
overtime() { [ $(elapsed) -ge $LIMIT ]; }
echo "$(date +%T) mode=$MODE chunks=$N limit=${LIMIT}s approach=$APPR join=$(envget JOIN_X),$(envget JOIN_Y) period=$(envget PERIOD_S)s worst_meet=$(envget WORST_MEET_S)s"
if [ "$APPR" != "-" ]; then FIRSTP="$(envget START_X),$(envget START_Y)"; else FIRSTP="$(envget JOIN_X),$(envget JOIN_Y)"; fi
D=$(yd "$POS" "$FIRSTP")
if gt "$D" "${SEEK_START_YD:-4}"; then echo "$(date +%T) the character stands $D yd from the plan's start $FIRSTP: nothing walked"; end 2 notstart; fi

if [ "$APPR" != "-" ]; then
  R1=$(row 1)
  JZ=$(echo "$R1" | cut -f10)
  if ! walk_file "$PDW/$APPR" "$(envget APPROACH_TIMEOUT_S)" "$(envget JOIN_X)" "$(envget JOIN_Y)" "$JZ"; then
    echo "$(date +%T) the approach to the loop did not arrive"; end 4 stall
  fi
fi
seek_pick
look_do full
handle_look

# ---------------------------------------------------------------- traversal
CUR=1; DIR=1; TOT=0; REV=0; ROUND=1
MAXCH=$N
[ "$MODE" = area ] && MAXCH=$((N * 10))
while :; do
  if [ $TOT -ge $MAXCH ]; then break; fi
  if overtime; then echo "$(date +%T) time limit ${LIMIT}s reached"; end 6 timelimit; fi
  stopcheck "before chunk $CUR"
  RW=$(row $CUR)
  [ -z "$RW" ] && { echo "seek: chunk $CUR missing in plan.tsv"; end 2 plan_bad; }
  IFS=$'\t' read -r k f fr npts ln ws to sx sy sz ex ey ez look face eh rface reh wt ind ddn unk <<< "$RW"
  if [ $DIR -eq 1 ]; then CF=$f; FX=$sx; FY=$sy; FZ=$sz; GX=$ex; GY=$ey; GZ=$ez; FC=$face; HD=$eh; LK=$look
  else CF=$fr; FX=$ex; FY=$ey; FZ=$ez; GX=$sx; GY=$sy; GZ=$sz; FC=$rface; HD=$reh; LK=fast; [ $((TOT % 3)) -eq 2 ] && LK=full; fi
  # back onto the plan first when an approach moved the character away from this chunk's first point
  D=$(yd "$POS" "$FX,$FY")
  if gt "$D" "$REJOIN"; then
    echo "$(date +%T) $D yd from chunk $CUR's first point: back onto the plan"
    reroute_walk "$FX" "$FY" "$FZ" "" "rejoin$CUR" || { echo "$(date +%T) could not get back onto the plan"; end 4 stall; }
  fi
  echo "$(date +%T) chunk $CUR$([ $DIR -eq -1 ] && echo ' reversed') ($ln yd, npc waits here ${wt}s) round $ROUND"
  if ! walk_file "$PDW/$CF" "$to" "$GX" "$GY" "$GZ"; then echo "$(date +%T) chunk $CUR stalled after $REPL reroutes"; end 4 stall; fi
  CH=$((CH+1)); TOT=$((TOT+1))
  [ $((CH % 3)) -eq 0 ] && hud_check
  if [ "$LK" = fast ] && [ "$FC" != "-" ] && [ -n "$FC" ]; then
    stopcheck "before a face"
    guard
    echo "$(date +%T) face $FC (the path ahead): $(bash hand_1126/h.sh face "$FC")"
  fi
  seek_pick
  look_do "$LK"
  handle_look; HL=$?
  if [ $HL -eq 2 ] && [ $REV -eq 0 ] && [ "$MODE" != line ] && [ -n "$LASTB" ] && [ -n "$HD" ] && [ "$HD" != "-" ] && behind "$LASTB" "$HD"; then
    REV=1; DIR=$(( -DIR )); MAXCH=$((TOT + REVCH))
    echo "$(date +%T) npc $NPC was passed (bearing $LASTB, travel $HD): the traversal turns round (at most $REVCH chunks)"
    continue
  fi
  if [ $DIR -eq 1 ]; then
    CUR=$((CUR+1))
    if [ $CUR -gt $N ]; then
      if [ "$MODE" = area ]; then CUR=1; ROUND=$((ROUND+1));
      elif [ "$MODE" = loop ] && [ $REV -eq 1 ]; then CUR=1;
      else break; fi
    fi
  else
    CUR=$((CUR-1))
    if [ $CUR -lt 1 ]; then CUR=$N; fi
  fi
done

if [ "$MODE" = line ]; then
  EW=$(envget END_WAIT_S); case "$EW" in ''|*[!0-9]*) EW=0;; esac
  echo "$(date +%T) line swept: looks at its end for up to ${EW}s (the NPC comes by within that)"
  t1=$(date +%s); i=0
  while [ $i -lt 30 ] && [ $(( $(date +%s) - t1 )) -lt $EW ]; do
    i=$((i+1))
    if overtime; then echo "$(date +%T) time limit ${LIMIT}s reached"; end 6 timelimit; fi
    seek_pick
    look_do full
    handle_look
  done
  end 6 line_waited
fi
[ "$MODE" = area ] && end 6 timelimit
end 6 loop_walked
