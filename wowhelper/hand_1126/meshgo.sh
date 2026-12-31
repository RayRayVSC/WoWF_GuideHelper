#!/bin/bash
# (talk5, 2026-11-27, written offline, NEVER RUN LIVE) the talk at the stand WITHOUT THE LOOK ROUND, as route_talk.sh v8
# (hand_1126/standtalk_lib.sh): after the target clear, D / B to the planned npc_xy; D <= 4.5 yd: ONE "h.sh softtalk"
# (face B + the key only while the soft target is this NPC); no window, or D > 4.5 yd ("stand_far npc=<id> d=<D>",
# MESHGO_END gets stand_far=<id|->): the stepping talk "h.sh talk <id> <x> <y> 10 28" with NO facing argument (talk5b:
# as before when the look saw nothing; a facing switches interact2 into a mode that does not trust the listed point);
# its second try "h.sh talk <id> <x> <y> 0 28", no facing. No "h.sh look" any more. See
# wowhelper_dev/talk5b/NOTES_talk5b.md.
# meshgo.sh v1 - (2026-11-26, mesh3d runner, written offline, NEVER RUN LIVE) walk to an NPC on a route planned on the
# 3D walk grid (wowhelper_dev/mesh3d/code/meshnav.py), look round, talk by sight, register the walked route for the
# menu, walk back to the start. SENDS KEYS TO THE GAME (through hand_1126/h.sh).
# A stall on the way in is how the map learns furniture (tables, chairs, crates: model doodads are not in the mesh):
# a learned obstacle (radius 0.8 yd) goes 1.0 yd ahead of the stall position toward the route point the walk was
# heading to (meshnav.py block -> data/mesh3d/learned_blocks.tsv), the route is planned again from the stall
# position on the height of that route point, and walked again; at most MESHGO_REPLANS (3) times.
# usage (from anywhere): bash hand_1126/meshgo.sh <npc_id> [--from-here]
#   without --from-here: the start is chosen by the planner (a point the walking program reaches: a hand route start
#     or the stand of an NPC the program reached); the character must stand within MESHGO_START_YD (4) yd of it
#     (the menu sends the walking program there first; "meshnav.py plan --npc <id> --out <f>" prints the start)
#   --from-here: planned from the hud position (floor: indoors flag 0x400 of the hud -> the lowest roofed floor,
#     else the open-sky floor); the walked route is NOT registered for the menu (its start is not a known point)
# env: MESHGO_TIME_S      total time limit in seconds (default 420); the way in stops when less than
#                         MESHGO_BACK_RESERVE_S (default 120) would be left for the way back; the way back gets what is
#                         left, at least 30 s
#      MESHGO_REPLANS     replans after stalls (default 3)
#      MESHGO_WALK_S      walk2 timeout per walk (default 150, cut to the time left)
#      MESHGO_START_YD    allowed distance from the planned start (default 4)
#      MESHGO_NEAR_YD     a stall this near the stand (default 3) learns nothing and goes on to the look and talk
#                         (review 2026-11-26; also: a replan that fails withdraws the obstacle of that stall with
#                         "meshnav.py unblock", the look's opened= is matched by exact npc id, the stop files are
#                         checked before each talk / second look and before the route back)
#      MESHGO_BACK=0      stay at the stand (no way back)
#      MESHGO_RECORD=0    no "navmenu.py --hand-record"
#      MESHGO_REGISTER=0  no "hand_1126/add_route.py" (the route is registered only when the NPC has no row in
#                         data/npcmenu/hand_routes.tsv, the talk reached him and the start was a known point)
#      MESHGO_NAMED_ENTRY=<npc_id>  (avoid_named, 2026-11-28) set by the menu for one start only, when the account
#                         owner picked this NPC by name although he stands inside a keep-away area (nogo.tsv avoid;
#                         Dashel Stonefist 4961): every plan of this run (the first one and the replans) gets
#                         "--named-entry <npc_id>" (meshnav.py leaves that one area open; without it a goal inside a
#                         keep-away area is refused: MESHPLAN ok=0 why=goal_in_keepaway_avoid -> code 2 noroute);
#                         the walked route is never registered (add_route.py) on such a run. A value that is not
#                         this run's npc id: code 9 usage, nothing walked. Unset or empty: exactly as before.
#      MESHNAV_PY, MESHNAV, MESHGO_LOGDIR, MESHGO_HOME: python of the mesh3d venv, meshnav.py, the folder for the
#                         route files (default logs/nav2), the wowhelper folder (tests use a fake tree)
#      BW_WAIT_S, BW_RETRY_S: see hand_1126/bw_guard.sh
# Rules: bw_guard before every sending step; the stop files data/nav/STOP and data/npcmenu/ROUND_STOP end the run
# between steps; a walk that ends with offroute / any other word / no word is never followed by another walk;
# every loop is bounded (replans, time).
# exit codes (the last line is always "MESHGO_END code=<n> why=<word> npc=<id> result=<window|silent|none>
# pos=<x,y|unknown> replans=<n>"):
#   0 reached     the NPC answered (window, or silent on the hard target); back at the start (or MESHGO_BACK=0)
#   1 notalk      arrived at the stand, the NPC did not answer; back at the start (or MESHGO_BACK=0)
#   2 noroute     no plan (why = the planner's word: no_known_start, noroute, npc_unknown, ...), the character is not
#                 at the planned start (why=notstart), or the first walk did not run twice (why=noexec); nothing
#                 walked
#   3 stop        a stop file exists (checked before each walk, the talk and the way back)
#   4 stalled     stalled after the allowed replans (why=stalled), the replan failed (why=noreplan_<word>), the walk
#                 ended with another word (why=offroute / toofar / fall / ... / noresult), the time limit
#                 (why=timelimit), the flags say falling / swimming / dead (why=flags): the character stands
#                 somewhere on the way in: look at it; (callers_x25) why=blindgap: a walk, the talk, the
#                 approach or the click pick ended result=blindgap (executor round 25), or the latch file
#                 logs/nav2/nav_blind.flag exists: nothing more sent, no way back
#   5 notback     the way back did not arrive (the character stands somewhere on the walked route)
#   7 nopos       the hud gave no position (nothing walked)
#   8 barwatch    barwatch.exe was still running after BARWATCH_STOP (nothing sent after that point)
#   9 usage       bad arguments, folder / python / planner missing
# Per NPC line "npc <id>: interact2 result=<word> ..." as in route_talk.sh (the menu's parse_hand_output reads it).
# The look + talk block below is copied from hand_1126/route_talk.sh v3 (one NPC, the second try after blocked /
# lostsight / notseen / nowindow / wrongwindow included); route_talk.sh itself is not called because it walks the
# route itself and would walk it a second time.
# (talk round 2, 2026-11-26 evening, NEVER RUN LIVE) openedid / seenface / hexflags / flagsbad now come from
# hand_1126/pick_lib.sh (sourced; must be installed next to this file). When data/npcmenu/keys.cfg sets
# TARGET_FRIEND_KEY (F1..F12) and the look neither opened nor saw the NPC: pick_talk of pick_lib.sh (the key
# pressed until the hud's target is the NPC, the interact key on the hard target, the "far" / "handed" recoveries)
# before the talk by sight; not reached that way -> the talk by sight and the second try as before. A stop file
# during the pick: code 3; barwatch.exe that would not end: code 8. Without the key: exactly as before.
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
HOMEW=${MESHGO_HOME:-$AT}
ID=""; RES=none; REPL=0; POS=unknown
SFAR=""
end() { echo "MESHGO_END code=$1 why=$2 npc=${ID:-0} result=$RES pos=${3:-$POS} replans=$REPL stand_far=${SFAR:--}"; exit $1; }
CDPATH= cd "$HOMEW" 2>/dev/null || { echo "meshgo: folder not found: $HOMEW"; end 9 usage; }
. ./navhome.sh && nh_hand || end 9 usage
. hand_1126/bw_guard.sh 2>/dev/null || { echo "meshgo: hand_1126/bw_guard.sh missing"; end 9 usage; }
. hand_1126/pick_lib.sh 2>/dev/null || { echo "meshgo: hand_1126/pick_lib.sh missing"; end 9 usage; }
. hand_1126/standtalk_lib.sh 2>/dev/null || { echo "meshgo: hand_1126/standtalk_lib.sh missing"; end 9 usage; }
# >>> talk3 (2026-11-27, written offline, NEVER RUN LIVE): approach r1.1 (hand_1126/approach_lib.sh) and the click
# pick (hand_1126/clickpick_lib.sh), both off unless switched on; missing = the old lines. Approach codes: 0 reached,
# 1 old lines, 3 / 4 / 8 end, 5 missed softly (way back follows), 6 no rule-shaped route (no stepping talk).
# CLICKPICK_FIRST=<id>: the pick first; the pick is also the last resort after notseen / wrongwindow / nowindow /
# stepsout / nolabel / code 6. See wowhelper_dev/talk3/NOTES_talk3.md. (clickpick2, 2026-11-27: pick codes 5 / 6 below.)
. hand_1126/approach_lib.sh 2>/dev/null || { approach_on() { return 1; }; approach_way() { AP_WAY=""; }; approach_reset() { :; }; approach_ctx() { :; }; }
. hand_1126/clickpick_lib.sh 2>/dev/null || { clickpick_on() { return 1; }; }
# mcpick <first word>: 0 = reached (T set); 1 = not (T = interact2's line when it ran); ends on 3 / 4 / 8
mcpick() {
  local rc
  clickpick_talk "$ID" "$NX" "$NY"; rc=$?
  # the pick turned the character (face2, +-25, turn-away): forget the approach's owner reference (AP_LASTHEAD /
  # AP_LASTPOS) so the next approach precheck does not read the pick's own turn as owner_turned (code 4); the
  # floor hint AP_PREV and the trail stay (the pick never moves the character). Harmless without approach_lib.sh.
  AP_LASTPOS=-; AP_LASTHEAD=-
  # (clickpick2) codes 5 / 6: a window stays open (5 = the wanted NPC's own: reached, recorded first, critique S4;
  # 6 = another NPC's or one without an NPC): no way back, MESHGO_END code 4 why=window_open. Code 1 = a clean miss.
  case $rc in
    0) T=$CP_LINE; echo "$(date +%T) npc $ID: interact2 ${T:0:190} (click pick, first was $1)"; return 0;;
    3) SF=$(stopf); npcline stopfile "${SF:-a stop file} present during the click pick"; end 3 stop;;
    4) if blindt "$CP_WHY"; then blindend "the click pick ended blindgap"; fi
       npcline "clickpick_${CP_WHY:-stop}" "the click pick stopped: the owner or the game acted; nothing more sent, no way back"; end 4 flags;;
    5) T=$CP_LINE; RES=window; TALKED=1
       echo "npc $ID: interact2 ${T:0:190} (click pick, first was $1; its window did not close: ${CP_WHY:-stuck})"
       if [ "${MESHGO_RECORD:-1}" != "0" ]; then
         R=$(python -B navmenu.py --hand-record --npc $ID --result window --note "meshgo $(date +%m-%d\ %H:%M): click pick, window not closed" 2>&1 | tail -n 1)
         echo "$(date +%T) record: ${R:0:120}"
       fi
       echo "$(date +%T) MESHGO stopped: a window is still open (the NPC numbered ${CP_WIN%% *}, itype ${CP_WIN##* }); nothing more sent, no way back"
       end 4 window_open "$(lastpos)";;
    6) npcline clickpick_window_open "a window is still open: itype ${CP_WIN##* }, the NPC numbered ${CP_WIN%% *}; ${CP_WHY:-stuck}; nothing more sent, no way back"
       end 4 window_open "$(lastpos)";;
    8) npcline barwatch "barwatch.exe did not end during the click pick"; end 8 barwatch;;
  esac
  [ -n "$CP_FOREIGN" ] && echo "$(date +%T) the click pick left the NPC numbered $CP_FOREIGN as the hard target (logged; critique S7)"
  if [ -n "$CP_LINE" ]; then T=$CP_LINE; echo "$(date +%T) npc $ID: interact2 ${T:0:190} (click pick, first was $1)"; fi
  return 1
}
# <<< talk3
FROMHERE=0
ID=$1
case "$ID" in ''|*[!0-9]*) echo "usage: meshgo.sh <npc_id> [--from-here]"; ID=0; end 9 usage;; esac
if [ $# -gt 2 ]; then echo "usage: meshgo.sh <npc_id> [--from-here]"; end 9 usage; fi
if [ $# -eq 2 ]; then
  if [ "$2" = "--from-here" ]; then FROMHERE=1; else echo "usage: meshgo.sh <npc_id> [--from-here]"; end 9 usage; fi
fi
# (avoid_named) the named entry of this one start (the menu sets MESHGO_NAMED_ENTRY=<id>); NAMED is empty without it
NAMED=${MESHGO_NAMED_ENTRY:-}
if [ -n "$NAMED" ] && [ "$NAMED" != "$ID" ]; then
  echo "meshgo: MESHGO_NAMED_ENTRY=$NAMED is not this run's npc $ID: nothing walked"; end 9 usage
fi
WIN=$(pwd -W 2>/dev/null || pwd)
MPY=${MESHNAV_PY:-$NH_MIXED/wowhelper_dev/mesh3d/venv/Scripts/python.exe}
MNAV=${MESHNAV:-$NH_MIXED/wowhelper_dev/mesh3d/code/meshnav.py}
LOGD=${MESHGO_LOGDIR:-$NH_MIXED/logs/nav2}
LEARNED=$WIN/data/mesh3d/learned_blocks.tsv
LIMIT=${MESHGO_TIME_S:-420}; MAXRE=${MESHGO_REPLANS:-3}; WALK_S=${MESHGO_WALK_S:-150}
START_YD=${MESHGO_START_YD:-4}; BACK=${MESHGO_BACK:-1}
# >>> stay_window (2026-11-28, written offline, NEVER RUN LIVE): HAND_KEEP_WINDOW=<npc id> (navmenu.py, the account
# owner's own start only; it must be this run's NPC): his window is LEFT OPEN (the stand talk through "h.sh keeptalk",
# the stepping talks with H_IA_MODE=keep, the pick by key with PL_IAMODE=keep; another NPC's window is still closed by
# the executor) and when he answered nothing more is sent: no way back (as MESHGO_BACK=0, decided after the talk; the
# end line follows "MESHGO_KEEP npc=<id> ..."). Not answered: the way back as without the word. The approach and the
# click pick are off for this run. Without the word: unchanged.
KEEPID=${HAND_KEEP_WINDOW:-}; KM=close
# stay_window: h.sh talk with interact2 keep for the picked NPC (KM=keep); otherwise exactly the call of before
htalk() { if [ "$KM" = keep ]; then H_IA_MODE=keep bash hand_1126/h.sh talk "$@"; else bash hand_1126/h.sh talk "$@"; fi; }
if [ -n "$KEEPID" ]; then
  if [ "$KEEPID" != "$ID" ]; then echo "meshgo: HAND_KEEP_WINDOW=$KEEPID is not this run's npc $ID"; end 9 usage; fi
  grep -a -q '^ keeptalk)' hand_1126/h.sh || { echo "meshgo: hand_1126/h.sh has no keeptalk (the stay_window hand scripts are installed together)"; end 9 usage; }
  KM=keep; APPROACH=0; CLICKPICK=0; CLICKPICK_FIRST=""
fi
# <<< stay_window
if [ "$BACK" = "0" ]; then BRES=0; else BRES=${MESHGO_BACK_RESERVE_S:-120}; fi
if [ ! -f "$MNAV" ]; then echo "meshgo: planner not found: $MNAV"; end 9 usage; fi
if [ ! -x "$MPY" ] && [ ! -f "$MPY" ]; then echo "meshgo: python not found: $MPY"; end 9 usage; fi
mkdir -p "$LOGD" 2>/dev/null
SECONDS=0
STAMP=$(date +%m%d_%H%M%S)
BASE=$LOGD/mesh_${ID}_${STAMP}
WALKED=${BASE}_walked.pts
: > "$WALKED" || { echo "meshgo: cannot write $WALKED"; end 9 usage; }

hudpos() { echo "$1" | grep -a -o "pos=[0-9.,]*" | head -1 | cut -c5- | cut -d, -f1,2; }
yd() { awk -v a="$1" -v b="$2" 'BEGIN{split(a,p,",");split(b,q,",");dx=(p[1]-q[1])*17.374999;dy=(p[2]-q[2])*11.583333;printf "%.1f", sqrt(dx*dx+dy*dy)}'; }
# hexflags / flagsbad: from pick_lib.sh (the five hex digits of flags1, upper or lower case; a cut value is
# treated as unknown, never shifted)
lastpos() { local P2; P2=$(hudpos "$(bash hand_1126/h.sh hud)"); echo "${P2:-unknown}"; }
stopf() { for S in data/nav/STOP data/npcmenu/ROUND_STOP; do [ -f "$S" ] && { echo "$S"; return 0; }; done; return 1; }
# (callers_x25, 2026-11-27) executor round 25: a step without fresh frames ends "result=blindgap" and writes the
# latch file ../logs/nav2/nav_blind.flag; while it exists every round-25 sending step refuses ("result=blindgap
# reason=latch (nothing sent; ...)"). After a blindgap nothing more is sent (no talk, no way back, no record):
# MESHGO_END code=4 why=blindgap.
BLINDF=../logs/nav2/nav_blind.flag
blindt() { case "$1" in *blindgap*) return 0;; esac; return 1; }
blindf() { [ -f "$BLINDF" ]; }
blindsay() { echo "$(date +%T) MESHGO stopped: blindgap ($1); nothing more sent, no way back; look at the character, then delete logs/nav2/nav_blind.flag$(blindf && echo " (it says: $(head -n 1 "$BLINDF" 2>/dev/null | cut -c1-160))")"; }
# blindend <what>: the verdict line (before the talk only), the end
blindend() { blindsay "$1"; [ $TALKED = 0 ] && npcline blindgap "$1"; end 4 blindgap "$(lastpos)"; }
field() { echo "$2" | tr ' ' '\n' | grep -a "^$1=" | head -1 | cut -d= -f2-; }
# seenface / openedid: from pick_lib.sh ((review 2026-11-26) the look opened THIS npc's window: exact id match;
# the glob *"opened="*"$ID@"* of route_talk.sh v3 also matched opened=1482@.. for npc 482)
npcline() { echo "npc $ID: interact2 result=$1 ($2)"; }
# after the talk the per-NPC line is the verdict and must stay the last one: no npc line then (TALKED=1)
TALKED=0
guard() { bw_guard || { [ $TALKED = 0 ] && npcline barwatch "$1"; end 8 barwatch "$POS"; }; }
# plan <out> [extra args]: runs the planner, prints its lines, leaves the MESHPLAN line in PL
plan() {
  local out=$1; shift
  local O OW=""
  [ "$BACK" = "0" ] && OW="--one-way"
  O=$("$MPY" -B "$MNAV" plan --npc "$ID" --wowhelper "$WIN" --learned "$LEARNED" --out "$out" "$@" $OW ${NAMED:+--named-entry "$NAMED"} 2>&1)
  echo "$O" | grep -a -v "^MESHPLAN" | sed "s/^/$(date +%T) plan: /"
  PL=$(echo "$O" | grep -a "^MESHPLAN" | tail -n 1)
  echo "$(date +%T) ${PL:-MESHPLAN (no line)}"
  case "$PL" in *" ok=1 "*) return 0;; esac
  return 1
}
# addpts <route file> <skip first 0|1>: append its points to the walked list as "x y flags"
addpts() { grep -a '^p ' "$1" | awk -v s="$2" 'NR>s{f="";for(i=4;i<=NF;i++) if($i!="stop") f=f (f==""?"":" ") $i; print $2" "$3" "f}' >> "$WALKED"; }

echo "$(date +%T) meshgo v1 npc=$ID from_here=$FROMHERE limit=${LIMIT}s replans<=$MAXRE back=$BACK${KEEPID:+ keep=$KEEPID} planner=$MNAV${NAMED:+ named_entry=$NAMED (the owner picked him by name: his keep-away area is open for this run)}"
if SF=$(stopf); then npcline stopfile "$SF present, nothing walked"; end 3 stop; fi
if blindf; then blindsay "the latch file is there before the way in"; npcline blindgap "nav_blind.flag present, nothing walked"; end 4 blindgap; fi
guard "barwatch.exe did not end within ${BW_WAIT_S:-15} s, nothing walked"
H=$(bash hand_1126/h.sh hud); echo "$(date +%T) hud: $H"
POS=$(hudpos "$H"); [ -n "$POS" ] || POS=unknown
if [ "$POS" = unknown ]; then npcline nopos "the hud gave no position, nothing walked"; end 7 nopos; fi
if flagsbad "$H"; then echo "$(date +%T) flags say falling / swimming / dead: stopping"; npcline flags "before the way in"; end 4 flags; fi

RF=${BASE}_0.txt
if [ $FROMHERE = 1 ]; then
  F=$(hexflags "$H")
  if [ -n "$F" ]; then IND=$(( (0x$F & 0x400) ? 1 : 0 ))
  else IND=0; echo "$(date +%T) WARN the hud flags are missing or cut ('$F'): planned as outdoors (open-sky floor)"; fi
  plan "$RF" --from-map ${POS%,*} ${POS#*,} --indoors $IND
else
  plan "$RF"
fi
if [ $? -ne 0 ]; then
  W=$(field why "$PL"); npcline noroute "no plan: ${W:-noplan}"; end 2 "${W:-noplan}"
fi
START=$(field start "$PL"); NPCXY=$(field npc_xy "$PL"); STAND=$(field stand "$PL")
NX=${NPCXY%,*}; NY=${NPCXY#*,}
if [ $FROMHERE = 0 ]; then
  D=$(yd "$POS" "$START")
  if awk -v d="$D" -v m="$START_YD" 'BEGIN{exit !(d>m)}'; then
    echo "$(date +%T) MESHGO not at the start: the character stands at $POS, $D yd from the planned start $START (limit $START_YD yd); nothing walked"
    npcline notstart "$D yd from $START"
    end 2 notstart
  fi
fi

# ---- way in
CUR=$RF; SKIP=0; NW=0
while :; do
  NW=$((NW+1))
  if [ $NW -gt $((MAXRE+2)) ]; then end 4 internal_loop; fi
  if SF=$(stopf); then npcline stopfile "$SF present before walk $NW"; end 3 stop; fi
  LEFT=$((LIMIT - SECONDS - BRES))
  if [ $LEFT -lt 20 ]; then npcline timelimit "${SECONDS}s used before walk $NW"; end 4 timelimit; fi
  TO=$WALK_S; [ $LEFT -lt $TO ] && TO=$LEFT
  guard "barwatch.exe did not end before walk $NW"
  hstep route "$CUR" $TO; HR=$?
  W=$HOUT
  echo "$(date +%T) walk $NW ($(basename "$CUR"), timeout ${TO}s): ${W:0:200}"
  case $HR in
    8) npcline barwatch "barwatch.exe did not end before the retry of walk $NW"; end 8 barwatch "$(lastpos)";;
    2) npcline noexec "walk $NW did not run twice"
       if [ $NW -eq 1 ]; then end 2 noexec "$(lastpos)"; else end 4 noexec "$(lastpos)"; fi;;
  esac
  RW=$(echo "$W" | grep -a -o "result=[a-z_]*" | head -1 | cut -c8-)
  WP=$(hudpos "$W"); [ -n "$WP" ] && POS=$WP
  case "$RW" in
    arrived)
      addpts "$CUR" $SKIP
      break;;
    stall)
      if [ $REPL -ge $MAXRE ]; then npcline stalled "stalled after $REPL replans"; end 4 stalled; fi
      if [ -z "$WP" ]; then npcline stalled "stall without a position"; end 4 stalled_nopos "$(lastpos)"; fi
      IDXS=$(echo "$W" | grep -a -o "idx=[0-9]*/[0-9]*" | head -1 | cut -c5-)
      K=${IDXS%/*}; NPTS=$(grep -a -c '^p ' "$CUR")
      case "$K" in ''|*[!0-9]*) K=1;; esac
      [ "$K" -lt 1 ] && K=1
      [ "$K" -gt $((NPTS-1)) ] && K=$((NPTS-1))
      # (review 2026-11-26) a stall within MESHGO_NEAR_YD of the stand: no learned obstacle there (it would sit
      # on the floor the NPC is talked from) and no replan; the look and the talk by sight follow from here
      DS=$(yd "$WP" "$STAND")
      if [ -n "$STAND" ] && awk -v d="$DS" -v m="${MESHGO_NEAR_YD:-3}" 'BEGIN{exit !(d<=m)}'; then
        grep -a '^p ' "$CUR" | awk -v s="$SKIP" -v k="$K" 'NR>s && NR<=k{f="";for(i=4;i<=NF;i++) if($i!="stop") f=f (f==""?"":" ") $i; print $2" "$3" "f}' >> "$WALKED"
        echo "${WP%,*} ${WP#*,} walk narrow noedge" >> "$WALKED"
        echo "$(date +%T) stall at $WP, $DS yd from the stand $STAND: no obstacle, no replan; look and talk from here"
        break
      fi
      TP=$(grep -a '^p ' "$CUR" | sed -n "$((K+1))p")
      PP=$(grep -a '^p ' "$CUR" | sed -n "${K}p")
      TXY="$(echo "$TP" | awk '{print $2","$3}')"; PXY="$(echo "$PP" | awk '{print $2","$3}')"
      TFL=$(echo "$TP" | awk '{f="";for(i=4;i<=NF;i++) if($i!="stop") f=f (f==""?"":" ") $i; print f}')
      Z=$(sed -n "$((K+2))p" "$CUR.z.tsv" 2>/dev/null | cut -f6)
      case "$Z" in ''|*[!0-9.-]*) Z="";; esac
      BXY=$(awk -v w="$WP" -v t="$TXY" -v p="$PXY" 'BEGIN{split(w,a,",");split(t,b,",");split(p,c,",");
        sx=17.374999; sy=11.583333; dx=(b[1]-a[1])*sx; dy=(b[2]-a[2])*sy; d=sqrt(dx*dx+dy*dy);
        if (d<0.05) { dx=(b[1]-c[1])*sx; dy=(b[2]-c[2])*sy; d=sqrt(dx*dx+dy*dy) }
        if (d<0.05) { print ""; exit }
        printf "%.4f %.4f", a[1]+dx/d/sx, a[2]+dy/d/sy}')
      if [ -z "$BXY" ]; then npcline stalled "no direction for the obstacle"; end 4 stalled_nodir; fi
      # walked so far: the points before the one it was heading to, then the stall position
      grep -a '^p ' "$CUR" | awk -v s="$SKIP" -v k="$K" 'NR>s && NR<=k{f="";for(i=4;i<=NF;i++) if($i!="stop") f=f (f==""?"":" ") $i; print $2" "$3" "f}' >> "$WALKED"
      echo "${WP%,*} ${WP#*,} ${TFL:-walk narrow noedge}" >> "$WALKED"
      REPL=$((REPL+1))
      B=$("$MPY" -B "$MNAV" block --at $BXY ${Z:+--z $Z} --radius 0.8 --why "stall_npc${ID}_${STAMP}_r$REPL" --wowhelper "$WIN" --learned "$LEARNED" 2>&1 | grep -a "^MESHBLOCK" | tail -n 1)
      echo "$(date +%T) stall at $WP heading to point $K ($TXY, z ${Z:-?}): ${B:-no MESHBLOCK line}"
      case "$B" in *" ok=1 "*) ;; *) npcline stalled "the obstacle could not be recorded"; end 4 noblock;; esac
      if SF=$(stopf); then npcline stopfile "$SF present before replan $REPL"; end 3 stop; fi
      CUR=${BASE}_$REPL.txt
      if [ -n "$Z" ]; then plan "$CUR" --from-map ${WP%,*} ${WP#*,} --z $Z
      else plan "$CUR" --from-map ${WP%,*} ${WP#*,} --indoors 1; fi
      if [ $? -ne 0 ]; then
        W2=$(field why "$PL")
        # (review 2026-11-26) the block just written may be what closed the only way (a narrow door): withdraw it,
        # so that it does not make every later plan through here say noroute
        U=$("$MPY" -B "$MNAV" unblock --why "stall_npc${ID}_${STAMP}_r$REPL" --wowhelper "$WIN" --learned "$LEARNED" 2>&1 | grep -a "^MESHUNBLOCK" | tail -n 1)
        echo "$(date +%T) replan $REPL failed (${W2:-noplan}): the obstacle of this stall withdrawn: ${U:-no MESHUNBLOCK line}"
        npcline stalled "replan $REPL failed: ${W2:-noplan}"; end 4 "noreplan_${W2:-noplan}"
      fi
      STAND=$(field stand "$PL")
      SKIP=1;;
    *)
      echo "$(date +%T) MESHGO stopped: walk $NW ended with '${RW:-no result word}': no further walk"
      npcline "${RW:-noresult}" "walk $NW did not arrive"
      end 4 "${RW:-noresult}";;
  esac
done

# ---- look and talk (copied from route_talk.sh v3, one NPC)
if SF=$(stopf); then npcline stopfile "$SF present after the way in"; end 3 stop; fi
if blindf; then blindend "the latch file is there before the talk"; fi
H=$(bash hand_1126/h.sh hud); echo "$(date +%T) hud: $H"
P2=$(hudpos "$H"); [ -n "$P2" ] && POS=$P2
if flagsbad "$H"; then echo "$(date +%T) flags say falling / swimming / dead: stopping"; npcline flags "after the way in"; end 4 flags; fi
guard "barwatch.exe did not end before the look"
# >>> cleartarget (2026-11-27, wowhelper_dev/cleartarget/, NEVER RUN LIVE): before the look / talk / approach / click
# pick, one Escape clears a hard target that is another unit (h.sh cleartarget <npc id>); stop (code 4) on menu / flags
# / nohud / blindgap; env RT_CLEAR_TARGET=0 = as before
if [ "${RT_CLEAR_TARGET:-1}" != 0 ]; then
  if blindf; then blindend "the latch file is there before the target clear"; fi
  CT=$(bash hand_1126/h.sh cleartarget $ID); echo "$(date +%T) ${CT:0:200}"
  CW=$(echo "$CT" | grep -a -o "cleartarget result=[a-z]*" | head -1 | cut -c20-)
  case "$CW" in
    none|cleared|still|window|editbox|moving) ;;
    blindgap) blindend "the target clear ended blindgap";;
    *) echo "$(date +%T) MESHGO stopped: the target clear said ${CW:-nothing}; nothing more sent, no way back"
       npcline "cleartarget_${CW:-noanswer}" "the target clear stopped the stand"; end 4 "cleartarget_${CW:-noanswer}";;
  esac
fi
# <<< cleartarget
# >>> talk3: the pick first (CLICKPICK_FIRST), then the approach (the planned route's .z.tsv gives the floor); the
# look round runs only when neither reached; APRC 0 reached, 1 old lines, 5 soft miss, 6 no rule-shaped route
approach_reset; approach_ctx "route:$CUR"
APRC=1; CPF=""; T=""; L=""
case ",${CLICKPICK_FIRST:-}," in
  *",$ID,"*) if clickpick_on "$ID"; then CPF=1; mcpick first && APRC=0; fi;;
esac
# (clickpick2 review F3) the pick gave up because of combat (or its last read was still in combat): no look, no
# approach, no talk by sight (h.sh's P has navset:combatrun:1); APRC 7 = the miss, then the way back
if [ $APRC -ne 0 ] && [ -n "$CPF" ] && { [ "$CP_WHY" = combat ] || [ "${CP_INCOMBAT:-0}" = 1 ]; }; then
  APRC=7; T="result=clickpick_combat (the click pick ended in combat; no old lines in combat, the way back follows)"
fi
# (talk5) no look round here any more (it ran when neither the pick nor the approach was on)
if [ $APRC -ne 0 ] && [ $APRC -ne 7 ] && approach_on; then
  approach_talk "$ID" "$NX" "$NY"; APRC=$?
  case $APRC in
    0) T=$AP_LINE;;
    3) SF=$(stopf); npcline stopfile "${SF:-a stop file} present during the approach"; end 3 stop;;
    8) npcline barwatch "barwatch.exe did not end during the approach"; end 8 barwatch;;
    4) if blindt "$AP_WHY"; then blindend "the approach ended $AP_WHY"; fi
       npcline "${AP_WHY:-flags}" "the approach stopped, nothing more sent"; end 4 flags;;
    5) T="result=approach_${AP_WHY:-soft} (the approach ended softly, nothing more sent; the way back follows)";;
    6) T=$AP_LINE;;
    *) APRC=1;;
  esac
fi
if [ $APRC -eq 1 ]; then
# <<< talk3
# >>> talk5: (a) the stand talk (one call: face B + the key on the soft target) when D <= 4.5 yd; no look round
T=""; NOSOFT=""
STH=$(bash hand_1126/h.sh hud); STP=$(hudpos "$STH")
[ -n "$STP" ] && st_geom "$STP" "$NX,$NY" || { ST_D=""; ST_B=""; }
if [ -z "$ST_D" ]; then
  NOSOFT=1; echo "$(date +%T) stand talk for id=$ID: no position in the hud (${STH:0:80}): no key press, the stepping talk follows"
elif ! st_near; then
  NOSOFT=1; SFAR=$ID
  echo "$(date +%T) stand_far npc=$ID d=$ST_D (more than ${ST_FAR_YD:-4.5} yd from the listed point $NX,$NY: the stand is too far for the key, fix the route)"
else
  if SF=$(stopf); then npcline stopfile "$SF present before the stand talk"; end 3 stop; fi
  guard "barwatch.exe did not end before the stand talk"
  STF=$(st_face "$ID" "$(st_soft "$STH")")
  if [ "$KM" = keep ]; then SO=$(bash hand_1126/h.sh keeptalk $ID $NX $NY ${ST_FAR_YD:-4.5}); st_judge_keep "$SO" "$ID"
  else SO=$(bash hand_1126/h.sh softtalk $ID $STF); st_judge "$SO" "$ID"; fi
  echo "$(date +%T) stand talk id=$ID d=$ST_D bearing=${ST_B:--} face=$STF${ST_F2:+ face2=$ST_F2}: $ST_WORD (softwait=$ST_SW press=$ST_IA)"
  case $ST_WORD in
    window|silent|other) T=$ST_LINE;;
    blindgap) blindend "the stand talk ended blindgap";;
    nosoft) NOSOFT=1;;
  esac
fi
if [ -z "$T" ]; then
    # (b) as before, without the look: the pick by key only when the soft target never came (before: not seen)
    if [ -n "$NOSOFT" ] && pick_on; then
# <<< talk5
      if [ "$KM" = keep ]; then PL_IAMODE=keep pick_talk "$ID" "$NX" "$NY" "$L"; else pick_talk "$ID" "$NX" "$NY" "$L"; fi; PRC=$?
      case $PRC in
        0) T=$PT_LINE; echo "$(date +%T) npc $ID: interact2 ${T:0:190} (picked by the target key)";;
        3) SF=$(stopf); npcline stopfile "${SF:-a stop file} present during the pick"; end 3 stop;;
        8) npcline barwatch "barwatch.exe did not end during the pick"; end 8 barwatch;;
        *) if blindt "$PT_LINE"; then blindend "the pick's talk ended blindgap"; fi
           echo "$(date +%T) pick for id=$ID did not reach it: the talk by sight follows";;
      esac
    fi
  if [ -z "$T" ]; then
    if SF=$(stopf); then npcline stopfile "$SF present before the talk"; end 3 stop; fi
    guard "barwatch.exe did not end before the talk"
    # (talk5b) no facing argument (a facing switches interact2 into a mode that does not trust the listed point)
    T=$(htalk $ID $NX $NY 10 28)
    echo "$(date +%T) npc $ID: interact2 ${T:0:190}"
    case "$T" in
      *result=window*|*result=silent*how=hardkey*) ;;
      *result=blocked*|*result=lostsight*|*result=notseen*|*result=nowindow*|*result=wrongwindow*)
        W1=$(echo "$T" | grep -a -o "result=[a-z]*" | head -1 | cut -c8-)
        # (talk5) no second look; (talk5b) the talk without walking and without a facing (as before when the look saw nothing)
        echo "$(date +%T) second try for id=$ID after $W1: no look"
        if SF=$(stopf); then npcline stopfile "$SF present before the second talk"; end 3 stop; fi
        guard "barwatch.exe did not end before the second talk"
        T=$(htalk $ID $NX $NY 0 28)
        echo "$(date +%T) npc $ID: interact2 ${T:0:190} (second try, first was $W1)";;
    esac
  fi
fi
# >>> talk3
fi
if blindt "$T"; then echo "npc $ID: interact2 ${T:0:190}"; blindend "the talk ended blindgap"; fi
# the click pick as the last resort (never moves the character): after the words the label reader leaves
case "$T" in
  *result=window*|*result=silent*how=hardkey*) ;;
  *) W1=$(echo "$T" | grep -a -o "result=[a-z_]*" | head -1 | cut -c8-)
     case "$W1:$T" in
       notseen:*|wrongwindow:*|nowindow:*|stepsout:*|nolabel:*|*sight_state=nolabel*|*rule=no_rule_route*|silent:*src=soft_softwait*)
         if [ -z "$CPF" ] && clickpick_on "$ID"; then
           if SF=$(stopf); then npcline stopfile "$SF present before the click pick"; end 3 stop; fi
           guard "barwatch.exe did not end before the click pick"
           mcpick "${W1:-none}"
         fi;;
     esac;;
esac
# <<< talk3
if blindt "$T"; then echo "npc $ID: interact2 ${T:0:190}"; blindend "the click pick ended blindgap"; fi
case "$T" in
  *result=window*) RES=window;;
  *result=silent*how=hardkey*) RES=silent;;
  *) RES=none;;
esac
echo "npc $ID: interact2 ${T:0:190}"
TALKED=1
if [ $RES = none ]; then CODE=1; WHY=notalk; else CODE=0; WHY=done; fi

# ---- the walked route as a route file (registration and the way back)
WF=${BASE}_walked.txt
{ printf '# npc %s: walked by meshgo.sh %s (replans %s); first point = %s\n' "$ID" "$STAMP" "$REPL" "$([ $FROMHERE = 1 ] && echo 'the hud position' || echo 'the planned known start')"
  printf 'map 1453\nscale 17.7 11.8\nmmscale 21.3\nmmscale_in 23.7\n'
  awk 'BEGIN{n=0} {x[++n]=$1; y[n]=$2; f=""; for(i=3;i<=NF;i++) f=f (f==""?"":" ") $i; fl[n]=(f==""?"run":f)}
       END{for(i=1;i<=n;i++){ if(i>1 && x[i]==x[i-1] && y[i]==y[i-1]) continue; g=fl[i]; if(i==1) g="run"; if(i==n) g=g" stop"; print "p "x[i]" "y[i]" "g}}' "$WALKED"
} > "$WF"
NWP=$(grep -a -c '^p ' "$WF")
LP=$(grep -a '^p ' "$WF" | tail -n 1 | awk '{print $2","$3}')
echo "$(date +%T) walked route: $WF ($NWP points, stand $LP)"
if [ $RES != none ]; then
  if [ -n "$NAMED" ]; then
    echo "$(date +%T) register: a named entry into a keep-away area is never registered as a route"
  elif [ $FROMHERE = 0 ] && [ "${MESHGO_REGISTER:-1}" != "0" ] && [ $NWP -ge 2 ]; then
    if awk -F'\t' -v id="$ID" '$1==id{f=1} END{exit !f}' data/npcmenu/hand_routes.tsv 2>/dev/null; then
      echo "$(date +%T) register: npc $ID has a row in hand_routes.tsv already, not registered"
    else
      PTS=$(grep -a '^p ' "$WF" | awk '{fl=($0 ~ / walk /)?"i":"o"; printf "%s,%s,%s ", $2, $3, fl}')
      R=$(python -B hand_1126/add_route.py $ID $NX $NY "meshgo $(date +%m-%d\ %H:%M): 3D mesh route, replans $REPL" $PTS 2>&1 | tail -n 1)
      echo "$(date +%T) register: ${R:0:160}"
    fi
  fi
  if [ "${MESHGO_RECORD:-1}" != "0" ]; then
    R=$(python -B navmenu.py --hand-record --npc $ID --result $RES --note "meshgo $(date +%m-%d\ %H:%M): replans $REPL, $(basename "$WF")" 2>&1 | tail -n 1)
    echo "$(date +%T) record: ${R:0:120}"
  fi
fi
# stay_window: the picked NPC answered: nothing more is sent (his window stays open, the character stays)
if [ -n "$KEEPID" ] && [ $RES != none ]; then
  echo "$(date +%T) MESHGO_KEEP npc=$KEEPID: his window is left open (or he is the hard target), the character stays at the stand; no way back, nothing more sent"
  end $CODE $WHY "$(lastpos)"
fi
if [ "$BACK" = "0" ]; then echo "$(date +%T) MESHGO_BACK=0: staying at the stand"; end $CODE $WHY "$(lastpos)"; fi

# ---- way back: the walked route reversed
if SF=$(stopf); then echo "$(date +%T) STOP file $SF present: no way back"; end 3 stop "$(lastpos)"; fi
if blindf; then blindend "the latch file is there before the way back"; fi
BF=${BASE}_back.txt
R=$(python -B hand_1126/rev_route.py "$WF" "$BF" 2>&1)
if [ $? -ne 0 ] || [ ! -s "$BF" ]; then echo "meshgo: rev_route.py failed: ${R:0:200}"; end 9 usage "$(lastpos)"; fi
P=$(lastpos); [ "$P" != unknown ] && POS=$P
if [ "$P" = unknown ]; then echo "$(date +%T) MESHGO no position before the way back: no walk"; end 7 nopos; fi
DB=$(yd "$P" "$LP")
echo "$(date +%T) way back: $R; the character stands at $P, $DB yd from the stand $LP"
BT=$((LIMIT - SECONDS)); [ $BT -lt 30 ] && BT=30
if awk -v d="$DB" 'BEGIN{exit !(d>3)}'; then
  guard "barwatch.exe did not end before the walk to the stand"
  # >>> talk3: back along the approach trail first (AP_WAY is empty when the approach did not move)
  approach_way "$LP" "$P"
  hstep walk $AP_WAY "$LP"; HR=$?
  # <<< talk3
  W=$HOUT
  echo "$(date +%T) to the stand first ($DB yd): ${W:0:160}"
  case $HR in
    8) end 8 barwatch "$(lastpos)";;
    2) echo "$(date +%T) MESHGO not back: the walk to the stand printed no result word twice"; end 5 noexec "$(lastpos)";;
  esac
  if blindt "$W"; then blindend "the walk to the stand ended blindgap"; fi
  case "$W" in
    *result=arrived*) ;;
    *) echo "$(date +%T) MESHGO not back: the walk to the stand $LP did not arrive; no way back"; end 5 notback "$(lastpos)";;
  esac
  BT=$((LIMIT - SECONDS)); [ $BT -lt 30 ] && BT=30
  if SF=$(stopf); then echo "$(date +%T) STOP file $SF present: no route back"; end 3 stop "$(lastpos)"; fi
fi
guard "barwatch.exe did not end before the way back"
hstep route "$BF" $BT; HR=$?
W=$HOUT
echo "$(date +%T) route back (timeout ${BT}s): ${W:0:200}"
case $HR in
  8) end 8 barwatch "$(lastpos)";;
  2) echo "$(date +%T) MESHGO not back: the way back printed no result word twice"; end 5 noexec "$(lastpos)";;
esac
if blindt "$W"; then blindend "the way back ended blindgap"; fi
WP=$(hudpos "$W"); [ -n "$WP" ] && POS=$WP
case "$W" in
  *result=arrived*) ;;
  *) echo "$(date +%T) MESHGO not back: the way back did not arrive; no further walk"; end 5 notback;;
esac
FP=$(grep -a -m 1 '^p ' "$WF" | awk '{print $2","$3}')
echo "$(date +%T) MESHGO back at $POS ($(yd "$POS" "$FP") yd from the start $FP)"
end $CODE $WHY
