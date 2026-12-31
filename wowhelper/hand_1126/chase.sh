#!/bin/bash
# chase.sh - (2026-11-27, chase part C1, written offline, NEVER RUN LIVE) meet a WALKING NPC by running his way
# point loop AGAINST his direction, and talk to him the moment he is in front of the character. SENDS KEYS TO THE
# GAME (walk2 steps of the executor named in hand_1126/h.sh, which must be round 23 or later: nav_r23.exe).
# The account owner (2026-11-26): "do not spin there; when you see the target go after it" and "walking NPCs: go
# and find them, do not wait blindly".
# How (unlike seek.sh: no look rounds at all):
#   - the plan: wowhelper_dev/mesh3d/code/seekplan.py loop --npc <id> --from-map <where the character stands>
#     (or a plan made before: CHASE_PLAN_DIR); its chunks (<= 30 yd) go round the loop against the NPC
#   - every walk (the way to the loop, every chunk, every rerouted walk) runs with
#     navset:softwatch:<id>;navset:softkey:1: walk2 stops 'softseen' the moment the NPC is the hud's soft target
#     (in front, a few yards, can be interacted with) and the executor presses the interact key itself; its
#     interact2 line (src=soft_walk2) is the result: window / silent = reached, nowindow / wrongwindow = met but
#     not answered (code 1). The NPC is never looked for: if he is not met, nothing is pressed.
#   - before EVERY walk a fresh hud read: map 1453, no edit box focused (focus=-), flags1 without falling /
#     swimming / dead, the character within 3 yd of the walk's first point; otherwise the run ends, nothing sent
#   - a walk that ends 'stall': meshnav.py block 1 yd ahead of the stall (CHASE_BLOCK=0: no block), then a route
#     from the spot to that walk's end with the learned blocks closed (chase_reroute.py); at most CHASE_REPLANS (2)
#     for the whole run; the block is withdrawn when the new route fails. Any other word ends the run.
#   - a second lap only when the first met nobody (CHASE_LAPS, default 2, counts the laps in all)
#   - afterwards (reached, met, not met, stall) the walk back to the start point along the walked segments in
#     reverse (one route file, written by chase_lib.py), with softwatch still on while nobody was met;
#     CHASE_BACK=0 stays where the run ended. No walk back after a safety word (dead, chatfocus, fall, ...).
#   - quest-only NPCs with nothing for this character (class 'nothing' in CHASE_QO_TABLE, default
#     data/npcmenu/questonly_1453_hunter_1126.tsv, made by questonly_build.py): ends at once with code 7
#     why=questonly and the table's detail; no key is sent (one hud read for the position). CHASE_QUESTONLY=0 skips
#     this check (e.g. after the quest log changed and before the table is rebuilt).
#     (menu b10, 2026-11-27) a missing or unreadable table ends at once with code 2 why=qotable_missing, nothing
#     sent (a lost table must not let chase walk and press for a quest-only NPC); a table older than the game's
#     Questie save file prints a "stale" warning line and the check goes on.
# (chase round 2, 2026-11-27, wowhelper_dev/chase2, written offline, NEVER RUN LIVE)
#   - press retry: when the soft press said nowindow with a key error while the NPC is still the soft / hard target
#     (3518 at 05:11: both presses gave the game's error), the character STANDS and tries again: per try a pause of
#     gap s, one hud read (no key; err_type / range bits / combat / hard target logged and judged by chase_lib.py),
#     then the executor's softwait:<id>:<wait> step (holds no key, presses when he is the soft target on two
#     frames, at most 2 presses). At most CHASE_PRESS_TRIES (3) tries, none that cannot end within
#     CHASE_PRESS_SPAN (15) s of the softseen; CHASE_PRESS_TRIES=0 = round 1 behaviour. No movement or turn key.
#   - lead-in: a chunk whose first point is 1 .. 4.5 yd from the last position is walked through a lead-in file
#     that starts at that position (gate=1.5: the fresh hud position must be within 1.5 yd of it, so a character
#     moved by someone else is never walked); farther: the end (offplan) with the walk back
#   - walk words offroute / toofar / timeout: the walk back (as after a stall); a gap of more than 4.5 yd in the
#     reversed walked line: one grid route to the start (act=replan n=b1, no block)
#   - CHASE_END gets presses= retries= press_s= (standing seconds of the retries) appended
# (walkers3, 2026-11-27, wowhelper_dev/walkers3, written offline, NEVER RUN LIVE)
#   - the step cap comes from the plan (chase_lib.py steps_cap, printed as "step cap <n>" at the start) instead of
#     the fixed 120 that cut the town crier's 111-chunk loop in its second lap (07:58, 2198); CHASE_STEPS=<n> sets
#     it by hand. More steps than the cap: chase_lib.py ends 'steps' (code 4) and walks back like a 'not met' end;
#     8 more steps for the way back, then the end at once
#   - every end path prints the true position (one hud read at the end, no key, when anything was walked; not
#     after code 8 or a blindgap) and chunks / laps from chase_lib.py's state (07:58: chunks=0 laps=0, pos= 16 yd
#     off); POS also follows the pos= of every walk2 result line
#   chase stays the second choice for walking NPCs: the menu's table rows of 1721 / 2198 / 3518 go to seek.sh
#   through hand_1126/seek_launch.sh (walkers3 W1/W2)
# All decisions (which walk next, laps, replans, the way back, parsing the executor lines, the questonly lookup)
# are in hand_1126/chase_lib.py (tests: chase_lib_test.py); this file only runs the steps.
# usage (from anywhere): bash hand_1126/chase.sh <npc_id>
# env: CHASE_PLAN_DIR    a plan made before (seekplan.py loop ... --outdir DIR); else planned from where it stands
#      CHASE_LAPS (2) CHASE_REPLANS (2) CHASE_LIMIT_S (0 = the plan's LIMIT_S x laps, at most 720) CHASE_BACK (1)
#      CHASE_BLOCK (1) CHASE_AVOID_PAD (7: yd added to the radius of nogo 'avoid' circles; a plan with a point
#      inside any closed nogo shape is refused, code 2 why=keepaway)
#      CHASE_QUESTONLY (1) CHASE_QO_TABLE (data/npcmenu/questonly_1453_hunter_1126.tsv)
#      CHASE_PRESS_TRIES (3; 0 = off) CHASE_PRESS_SPAN (15 s) CHASE_PRESS_WAIT (2 s)   (round 2)
#      CHASE_STEPS (walkers3; unset = the cap from the plan, see chase_lib.py steps_cap)
#      CHASE_RECORD=0    do not record through navmenu.py --hand-record (the menu's launcher sets it: the menu
#                        records the 'npc <id>: interact2 result=' line itself)
#      CHASE_ROOT (the wowhelper folder), CHASE_EXE (executor; default ./<EXE of h.sh>), CHASE_PY (python for
#      chase_lib.py, default python), CHASE_MPY (mesh3d venv python), CHASE_LIB, CHASE_REROUTE, CHASE_PLANNER,
#      CHASE_MESHNAV; BW_WAIT_S, BW_RETRY_S: see hand_1126/bw_guard.sh
# Stops between steps: data/nav/STOP or data/npcmenu/ROUND_STOP (code 3).
# Output: one 'npc <id>: interact2 result=<word> (...)' line (the verdict; the menu reads it), then always last
#   CHASE_END code=<n> why=<word> npc=<id> result=<window|silent|none> pos=<x,y> chunks=<n> secs=<n> back=<w> laps=<n>
#             presses=<n> retries=<n> press_s=<n>      (the last three: round 2)
# codes: 0 reached | 1 met, not answered | 2 no plan / plan refused / not at the start | 3 stop file |
#        4 walk / press ended on another word, stall after the replans, noexec, flags, chatfocus, map, offplan,
#          nosoftwatch | 5 the way back did not arrive | 6 not met (laps_walked, timelimit, loop_open) |
#        7 questonly (nothing sent) or nopos | 8 barwatch.exe would not stop | 9 usage
T0=$(date +%s)
NPC=${1:-0}
POS=unknown; RES=none; CH=0; BK=no; LAPS=0; VERDICT=""; PRS=0; RTR=0; PRSS=0
WALKED=0; LIBEND=0; ENDHUD=0; RD=""; RDW=""
end() {
  # (walkers3) every end path: chunks / laps (and the last walked position) from chase_lib.py's state when the end
  # did not come from its end action; then one hud read (no key) when anything was walked, so that pos= is where
  # the character stands now (07:58: pos= was 16 yd off, chunks=0 laps=0). No hud read after code 8 (barwatch
  # holds the driver) or a blindgap (word or latch file: the executor refuses, the position is not trusted).
  if [ "$LIBEND" != 1 ] && [ -n "$RD" ] && [ -f "$RD/chase_state.json" ]; then
    local S SP
    S=$("$PYL" -B "$LIB" state --run "$RDW" 2>&1 | grep -a "^CHASE_STATE " | tail -n 1)
    case "$S" in
      *" ok=1 "*) CH=$(fld chunks "$S"); LAPS=$(fld laps "$S"); SP=$(fld pos "$S")
                  [ -n "$SP" ] && [ "$SP" != "-" ] && POS=$SP;;
    esac
  fi
  if [ "$WALKED" = 1 ] && [ "$ENDHUD" != 1 ] && [ "$1" != 8 ]; then
    ENDHUD=1
    case "$2 $VERDICT" in
      *blindgap*) echo "$(date +%T) no hud read at the end (blindgap): pos= is the last known one";;
      *) if [ -f "$LOGD/nav_blind.flag" ]; then echo "$(date +%T) no hud read at the end (latch file $LOGD/nav_blind.flag): pos= is the last known one"
         elif hudgate - >/dev/null; then echo "$(date +%T) position at the end (hud): $POS"
         else echo "$(date +%T) hud at the end: ${G:-no GATE line} (pos= is the last known one)"; fi;;
    esac
  fi
  [ -n "$VERDICT" ] && echo "npc $NPC: interact2 result=$VERDICT"
  echo "CHASE_END code=$1 why=$2 npc=$NPC result=${3:-$RES} pos=${POS:-unknown} chunks=$CH secs=$(( $(date +%s) - T0 )) back=$BK laps=$LAPS presses=$PRS retries=$RTR press_s=$PRSS"
  exit $1
}
case "$NPC" in ''|*[!0-9]*) echo "usage: chase.sh <npc_id>"; NPC=0; end 9 usage;; esac
[ $# -eq 1 ] || { echo "usage: chase.sh <npc_id>"; end 9 usage; }
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
CDPATH= cd "${CHASE_ROOT:-$AT}" || end 9 usage
for F in hand_1126/bw_guard.sh hand_1126/h.sh; do [ -f "$F" ] || { echo "chase: $F missing"; end 9 usage; }; done
. ./navhome.sh && nh_hand "$CHASE_EXE" || end 9 usage
. hand_1126/bw_guard.sh || end 9 usage
. hand_1126/planner_reply.sh || end 9 usage

# ---------------------------------------------------------------- settings
WIN=$(pwd -W 2>/dev/null || pwd)
LOGD=../logs/nav2
PYL=${CHASE_PY:-python}
LIB=${CHASE_LIB:-$WIN/hand_1126/chase_lib.py}
MPY=${CHASE_MPY:-$NH_MIXED/wowhelper_dev/mesh3d/venv/Scripts/python.exe}
REROUTE=${CHASE_REROUTE:-$WIN/hand_1126/chase_reroute.py}
PLANNER=${CHASE_PLANNER:-$NH_MIXED/wowhelper_dev/mesh3d/code/seekplan.py}
MNAV=${CHASE_MESHNAV:-$NH_MIXED/wowhelper_dev/mesh3d/code/meshnav.py}
LEARNED=$WIN/data/mesh3d/learned_blocks.tsv
QOT=${CHASE_QO_TABLE:-data/npcmenu/questonly_1453_hunter_1126.tsv}
for F in "$LIB" "$REROUTE" "$PLANNER" "$MNAV"; do [ -f "$F" ] || { echo "chase: $F missing"; end 9 usage; }; done
B=$NH_B; P=$NH_P; X=$NH_X
STAMP=$(date +%m%d_%H%M%S)
RD=$LOGD/chase_${NPC}_$STAMP
mkdir -p "$RD" || end 9 usage
RDW=$(cd "$RD" && pwd -W 2>/dev/null || pwd)

# ---------------------------------------------------------------- helpers
stopf() { for S in data/nav/STOP data/npcmenu/ROUND_STOP; do [ -f "$S" ] && { echo "$S"; return 0; }; done; return 1; }
stopcheck() { local SF; if SF=$(stopf); then echo "$(date +%T) CHASE stop file $SF present: $1"; VERDICT=stopfile; end 3 stop; fi; }
guard() { bw_guard || { VERDICT=barwatch; end 8 barwatch; }; }
# fld <key> <line>: the value of ' key=' (detail= takes the rest of the line)
fld() { if [ "$1" = detail ]; then echo "$2" | sed -n 's/.* detail=//p'; else echo "$2" | tr ' ' '\n' | grep -a -m 1 "^$1=" | cut -d= -f2-; fi; }
# ffld <key> <line>: the same for a file name, which may hold spaces: up to the next ' word='
ffld() { echo "$2" | sed -n "s/.* $1=//p" | sed 's/ [a-z_]*=.*//'; }
lib() { "$PYL" -B "$LIB" "$@" 2>&1 | tee -a "$RD/lib.log" | grep -a -E "^(CHASE_ACT|GATE|QO|WALK) " | tail -n 1; }
rec() {
  [ "${CHASE_RECORD:-1}" = "0" ] && return 0
  python -B navmenu.py --hand-record --npc "$NPC" --result "$1" --note "chase $(date +%m-%d\ %H:%M): $2" 2>&1 | tail -n 1 | cut -c1-60
}
# hudgate <first point|-> [max yd]: one hud read (no key), judged by chase_lib.py gate; G = the GATE line
hudgate() {
  local H
  H=$("$X" $LOGD "$B;hud" 2>&1)
  G=$(echo "$H" | lib gate --first "$1" --maxyd "${2:-3}")
  local GP; GP=$(fld pos "$G"); [ -n "$GP" ] && [ "$GP" != unknown ] && POS=$GP
  case "$G" in *"ok=1"*) return 0;; esac
  return 1
}

# ---------------------------------------------------------------- start
echo "$(date +%T) chase npc=$NPC root=$(pwd) exe=$X run=$RD"
stopcheck "nothing walked"
if [ "${CHASE_QUESTONLY:-1}" != "0" ]; then
  QO=$("$PYL" -B "$LIB" questonly --table "$QOT" --npc "$NPC" 2>&1 | grep -a "^QO " | tail -n 1)
  echo "$(date +%T) questonly table: ${QO:-no answer}"
  case "$(fld class "$QO")" in
    missing|unreadable|"")
      echo "$(date +%T) CHASE the questonly table $QOT is $(fld class "$QO"): nothing sent. Rebuild it with questonly_build.py, or set CHASE_QUESTONLY=0 to skip this check"
      VERDICT="qotable_missing"
      end 2 qotable_missing none;;
  esac
  [ "$(fld stale "$QO")" = 1 ] && echo "$(date +%T) WARNING: the questonly table is older than the game's Questie save file (quest log may have changed); rebuild it with questonly_build.py"
  if [ "$(fld class "$QO")" = "nothing" ]; then
    echo "$(date +%T) CHASE npc $NPC is quest-only and has nothing for this character: $(fld detail "$QO"); no key sent"
    if bw_guard; then hudgate - >/dev/null; fi
    VERDICT="questonly ($(fld detail "$QO"))"
    end 7 questonly none
  fi
fi
guard
if ! hudgate -; then
  W=$(fld why "$G"); C=$(fld code "$G")
  echo "$(date +%T) hud before anything: $G: nothing walked"
  VERDICT=${W:-nopos}; end "${C:-7}" "${W:-nopos}"
fi
IND=$(fld indoors "$G"); case "$IND" in 0|1) ;; *) echo "$(date +%T) WARN the hud flags are missing or cut: planned as outdoors"; IND=0;; esac
echo "$(date +%T) hud ok at $POS (indoors=$IND)"
if [ -n "$CHASE_PLAN_DIR" ]; then
  PD=$CHASE_PLAN_DIR
  echo "$(date +%T) plan given: $PD"
else
  PD=$RD/plan
  mkdir -p "$PD" || end 9 usage
  PDW0=$(cd "$PD" && pwd -W 2>/dev/null || pwd)
  if planner_reply SEEKPLAN "$NPC" "$MPY" -B "$PLANNER" loop --npc "$NPC" --from-map ${POS/,/ } --indoors "$IND" --outdir "$PDW0"; then
    echo "$(date +%T) plan: ${PLAN_LINE:0:300}"
  else
    echo "$(date +%T) plan: ${PLAN_LINE:0:300}"
    VERDICT="plan_$PLAN_WHY"; end 2 "$VERDICT"
  fi
fi
PDW=$(cd "$PD" && pwd -W 2>/dev/null || pwd)
ACT=$(lib init --plan "$PDW" --run "$RDW" --npc "$NPC" --now "$(date +%s)" --laps "${CHASE_LAPS:-2}" \
  --replans "${CHASE_REPLANS:-2}" --limit "${CHASE_LIMIT_S:-0}" --back "${CHASE_BACK:-1}" \
  --nogo "$WIN/data/nav/1453/nogo.tsv" --avoid-pad "${CHASE_AVOID_PAD:-7}" --pos "$POS" \
  --press-tries "${CHASE_PRESS_TRIES:-3}" --press-span "${CHASE_PRESS_SPAN:-15}" --press-wait "${CHASE_PRESS_WAIT:-2}")

# ---------------------------------------------------------------- the steps chase_lib.py decides
# (walkers3) the step cap from the plan (chase_lib.py steps_cap: chunks x laps + replans + press tries + the way
# back + a margin), instead of the fixed 120; CHASE_STEPS=<n> sets it by hand (tests). STEPHARD: a last bound in
# this file in case chase_lib.py never ends after its 'steps' end
STEPMAX=$("$PYL" -B "$LIB" state --run "$RDW" 2>&1 | grep -a "^CHASE_STATE " | tail -n 1 | tr ' ' '\n' | grep -a -m 1 "^steps_max=" | cut -d= -f2)
case "${CHASE_STEPS:-}" in ''|*[!0-9]*) ;; *) [ "$CHASE_STEPS" -gt 0 ] && STEPMAX=$CHASE_STEPS;; esac
case "$STEPMAX" in ''|*[!0-9]*|0) STEPMAX=120;; esac
STEPHARD=$((STEPMAX + 20))
echo "$(date +%T) step cap $STEPMAX (from the plan$([ -n "${CHASE_STEPS:-}" ] && echo ", CHASE_STEPS=$CHASE_STEPS"))"
N=0
while :; do
  N=$((N+1))
  [ -z "$ACT" ] && { echo "$(date +%T) chase_lib.py gave no action"; VERDICT=noaction; end 9 usage; }
  echo "$(date +%T) ${ACT:0:340}"
  A=$(fld act "$ACT")
  if [ $N -gt $STEPHARD ] && [ "$A" != end ]; then echo "$(date +%T) CHASE more than $STEPHARD steps: stopping at once"; VERDICT=steps; end 4 steps; fi
  if [ $N -gt $STEPMAX ] && [ "$A" != end ]; then
    # first time: chase_lib.py ends 'steps' and walks back like a 'not met' end; the way back gets 8 more steps,
    # after which the next 'steps' event ends at once
    echo "$(date +%T) CHASE more than $STEPMAX steps (the cap): the end 'steps'"
    ACT=$(lib next --run "$RDW" --now "$(date +%s)" --ev steps --cap "$STEPMAX")
    STEPMAX=$((N + 8))
    [ $STEPHARD -lt $((STEPMAX + 2)) ] && STEPHARD=$((STEPMAX + 2))
    continue
  fi
  case "$A" in
    walk)
      KIND=$(fld kind "$ACT"); F=$(ffld file "$ACT"); TO=$(fld timeout "$ACT"); FP=$(fld first "$ACT"); SOFT=$(fld soft "$ACT")
      GY=$(fld gate "$ACT"); case "$GY" in ''|*[!0-9.]*) GY=3;; esac
      stopcheck "before the $KIND walk"
      guard
      if ! hudgate "$FP" "$GY"; then
        W=$(fld why "$G"); C=$(fld code "$G")
        echo "$(date +%T) CHASE hud before the $KIND walk: $G: nothing sent"
        ENDHUD=1      # (walkers3) the hud was just read: pos= is fresh
        VERDICT=${W:-nopos}; end "${C:-7}" "${W:-nopos}"
      fi
      if [ "$SOFT" = "1" ]; then SP2="$P;navset:softwatch:$NPC;navset:softkey:1"; else SP2="$P"; fi
      O=$RD/walk_$(printf %02d $N).out
      "$X" $LOGD "$SP2;walk2:$F:$TO" > "$O" 2>&1
      if ! grep -a -q "walk2 result=" "$O"; then
        echo "$(date +%T) STEP walk2: no result word (the executor did not run: $(tail -n 1 "$O" | cut -c1-120)); one retry in ${BW_RETRY_S:-3} s"
        sleep ${BW_RETRY_S:-3}
        guard
        "$X" $LOGD "$SP2;walk2:$F:$TO" > "$O" 2>&1
        if ! grep -a -q "walk2 result=" "$O"; then
          ACT=$(lib next --run "$RDW" --now "$(date +%s)" --ev noexec); continue
        fi
      fi
      # (walkers3) a walk ran: the end paths read the hud once; POS = where this walk ended
      WALKED=1
      WP=$(grep -a -m 1 -o "walk2 result=[^ ]* idx=[^ ]* pos=[0-9.]*,[0-9.]*" "$O" | sed 's/.* pos=//')
      [ -n "$WP" ] && POS=$WP
      echo "$(date +%T) $KIND $(basename "$F"): $(grep -a -m 1 -o "walk2 result=[^ ]* idx=[^ ]* pos=[^ ]*" "$O") $(grep -a -m 1 -o " soft=[0-9]*" "$O" | head -n 1)"
      grep -a -m 1 "src=soft_walk2" "$O" | cut -c1-240 | sed "s/^/$(date +%T) press: /"
      ACT=$(lib next --run "$RDW" --now "$(date +%s)" --ev walk --out "$RDW/$(basename "$O")")
      ;;
    replan)
      RN=$(fld n "$ACT"); AT=$(fld at "$ACT"); ZH=$(fld zhere "$ACT"); BL=$(fld block "$ACT"); TOP=$(fld to "$ACT"); OUT=$(ffld out "$ACT")
      stopcheck "before replan $RN"
      WHY="chase_npc${NPC}_${STAMP}_r$RN"; BLOCKED=0
      ZA=""; [ -n "$ZH" ] && [ "$ZH" != "-" ] && ZA="--z $ZH"
      if [ "${CHASE_BLOCK:-1}" != "0" ] && [ -n "$BL" ] && [ "$BL" != "-" ]; then
        BO=$("$MPY" -B "$MNAV" block --at ${BL/,/ } $ZA --radius 0.8 --why "$WHY" --wowhelper "$WIN" --learned "$LEARNED" 2>&1 | grep -a "^MESHBLOCK" | tail -n 1)
        echo "$(date +%T) block: ${BO:-no MESHBLOCK line}"
        case "$BO" in *" ok=1 "*) BLOCKED=1;; esac
      fi
      if planner_reply REROUTE - "$MPY" -B "$REROUTE" --from-map ${AT/,/ } $ZA --to $(echo "$TOP" | tr ',' ' ') --out "$OUT" --wowhelper "$WIN" --learned "$LEARNED"; then
        echo "$(date +%T) reroute $RN: $PLAN_LINE"
        ACT=$(lib next --run "$RDW" --now "$(date +%s)" --ev replan --ok 1 --file "$OUT")
      else
        echo "$(date +%T) reroute $RN: ${PLAN_LINE:-no REROUTE line}"
        if [ $BLOCKED = 1 ]; then
          U=$("$MPY" -B "$MNAV" unblock --why "$WHY" --wowhelper "$WIN" --learned "$LEARNED" 2>&1 | grep -a "^MESHUNBLOCK" | tail -n 1)
          echo "$(date +%T) the block of this stall withdrawn: ${U:-no MESHUNBLOCK line}"
        fi
        ACT=$(lib next --run "$RDW" --now "$(date +%s)" --ev replan --ok 0 --why "$PLAN_WHY")
      fi
      ;;
    press)
      # (round 2) one press try, part 1: a pause on purpose, then one hud read (no key); chase_lib.py decides
      PN=$(fld n "$ACT"); GAP=$(fld gap "$ACT"); case "$GAP" in ''|*[!0-9.]*) GAP=1;; esac
      sleep "$GAP"
      stopcheck "before press try $PN"
      guard
      O=$RD/presshud_$(printf %02d $N).out
      "$X" $LOGD "$B;hud" > "$O" 2>&1
      echo "$(date +%T) press try $PN hud: $(grep -a -m 1 -o "pos=[^ ]*" "$O") $(grep -a -m 1 -o "flags1=[^ ]*" "$O") $(grep -a -m 1 -o " target=[0-9]*" "$O") $(grep -a -m 1 -o " soft=[0-9]*" "$O") $(grep -a -m 1 -o "err_type=[0-9]*" "$O") $(grep -a -m 1 -o "range=0x[0-9A-Fa-f]*" "$O")$(fld skip "$ACT" | sed 's/^./ (previous try skipped: &/;s/$/)/')"
      ACT=$(lib next --run "$RDW" --now "$(date +%s)" --ev presshud --out "$RDW/$(basename "$O")")
      ;;
    softwait)
      # (round 2) one press try, part 2: the executor stands (no key held) and presses when he is the soft target
      PN=$(fld n "$ACT"); WS=$(fld wait "$ACT"); case "$WS" in ''|*[!0-9]*) WS=2;; esac
      stopcheck "before softwait $PN"
      guard
      O=$RD/press_$(printf %02d $N).out
      "$X" $LOGD "$P;softwait:$NPC:$WS" > "$O" 2>&1
      if ! grep -a -q "softwait result=" "$O"; then
        echo "$(date +%T) STEP softwait: no result word (the executor did not run: $(tail -n 1 "$O" | cut -c1-120)); one retry in ${BW_RETRY_S:-3} s"
        sleep ${BW_RETRY_S:-3}
        guard
        "$X" $LOGD "$P;softwait:$NPC:$WS" > "$O" 2>&1
      fi
      echo "$(date +%T) press retry $PN: $(grep -a -m 1 -o "softwait result=.*" "$O" | cut -c1-160)"
      grep -a -m 1 "src=soft_softwait" "$O" | cut -c1-240 | sed "s/^/$(date +%T) press: /"
      ACT=$(lib next --run "$RDW" --now "$(date +%s)" --ev press --out "$RDW/$(basename "$O")")
      ;;
    end)
      C=$(fld code "$ACT"); W=$(fld why "$ACT"); RES=$(fld result "$ACT"); BK=$(fld back "$ACT")
      CH=$(fld chunks "$ACT"); LAPS=$(fld laps "$ACT"); EP=$(fld pos "$ACT"); D=$(fld detail "$ACT")
      PRS=$(fld presses "$ACT"); RTR=$(fld retries "$ACT"); PRSS=$(fld press_s "$ACT")
      PRS=${PRS:-0}; RTR=${RTR:-0}; PRSS=${PRSS:-0}
      [ -n "$EP" ] && [ "$EP" != "-" ] && POS=$EP
      # the position at the end: (walkers3) end() reads the hud once when anything was walked (no key), after
      # every end, not only after a way back; chunks / laps come from this action
      LIBEND=1
      echo "$(date +%T) CHASE end: code $C $W ($D)"
      case "$C" in
        0) VERDICT="$RES ($D)"; rec "$RES" "$D";;
        1) VERDICT="noanswer ($W: $D)";;
        5) case "$RES" in window|silent) VERDICT="$RES ($D; not back)"; rec "$RES" "$D";; *) VERDICT="notback ($D)";; esac;;
        6) VERDICT="notmet ($W: $D)";;
        *) VERDICT="${W:-error} ($D)";;
      esac
      case "$C" in ''|*[!0-9]*) C=9;; esac
      end "$C" "${W:-error}" "$RES"
      ;;
    *) echo "$(date +%T) chase_lib.py: unknown action '$A'"; VERDICT=badaction; end 9 usage;;
  esac
done
