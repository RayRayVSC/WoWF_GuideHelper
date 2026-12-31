# approach_lib.sh - (approach r1.1, talk3, 2026-11-27, written offline, NEVER RUN LIVE; r1 = wowhelper_dev/approach)
# the continuous approach to an NPC for the talk scripts (route_talk.sh, meshgo.sh, mmgo.sh, routes/wait_4982.sh,
# mage_tower_tour_b5.sh). SOURCED from the wowhelper folder AFTER hand_1126/bw_guard.sh (it sources bw_guard.sh itself
# when bw_guard is not defined). Sourcing it sends nothing and prints nothing.
#
# Why (the account owner, 2026-11-27, watching the verification round: do not walk step by step when getting
# close to an NPC): interact2 with steps > 0 walks toward the name label in 1.5 yd steps and stops after each to look
# again, and the look round before it turns the character in six steps. Here: ONE executor call walks one short
# route planned on the 3D walk grid (hand_1126/approach.py + approach_core.py, data/approach/p_<id>.json.gz) with
# navset:softwatch:<id> + navset:softkey:1 (executor round 23): walk2 stops the moment the NPC is the soft target on
# two frames and presses the interact key itself. The old lines are NOT removed: they run whenever the approach fell
# back (return 1).
# r1.1 (talk3): the owner's three walking rules of 2026-11-27 (run only, walk only within 3 yd of the NPC; no turn
# reversal within 0.5 s; no pause on the way) shape every planned route (approach_core.py A3 / A4); no rule-shaped
# route = a turn, a wait for the soft target and one press where the character stands, never a move (return 6);
# combat / driver lock busy = return 5 (this NPC missed, the caller walks its way back); the trail carries break
# marks after a fallback (A9) and the way back is not cut (A2); navset names checked once (A10); the helper's raw
# output is sanitised before it is echoed (A6).
#
# Switch: on only when APPROACH=1 in the environment, or data/npcmenu/approach.cfg has a line "on=1" (APPROACH=0
# wins). Also needed: hand_1126/h.sh EXE= names nav_r23.exe or later (softwatch / softwait), python, the data.
#
# API
#   approach_on                0 = on and usable. Says once why it is off when switched on but not usable.
#   approach_reset             forget trail, floor, last position, context (call at the stand after the way in)
#   approach_ctx <ctx>         floor context of the next talks: z:<height> | route:<route file> (its .z.tsv) | -
#   approach_prev <x,y,z>      a known floor under a known point (meshgo: the planned route's last point)
#   approach_talk <id> <x> <y> [face <deg>] [faceonly]
#       0  reached: the NPC's window opened (and was closed by the executor), or (act still) silent how=hardkey with
#          target=<id> and soft=0 in interact2's own line. AP_LINE = "result=.. stand=.. how=.. ... src=.. ..." for the
#          caller's own "npc <id>: interact2 $AP_LINE" line
#       1  not reached by the approach (no patch, no safe route, no soft target, silent, wrong window, a walk that
#          stalled ...): a line "approach id=<id> fallback=interact2_sight why=<word>" was printed; the caller runs
#          its OLD lines (look round, pick, talk by sight, second try); a break mark was added to the trail
#       3  a stop file (data/nav/STOP, data/npcmenu/ROUND_STOP): nothing more sent
#       4  safety stop (AP_WHY: flags_dead / flags_falling / flags_moving / no_control / editbox / owner_moved /
#          owner_turned / walk_<word> / chatfocus / ...): nothing more sent; the caller ends
#       5  soft stop (A5; AP_WHY: flags_combat / walk_combat / ... / nohud / noexec): nothing more sent for THIS NPC;
#          the caller records it missed ("npc <id>: interact2 result=approach_<why>") and goes to its way back
#       6  no rule-shaped route (S6): the approach turned, waited for the soft target and made one press where it
#          stands (no move); not reached. AP_LINE = that press's filtered line plus "rule=no_rule_route"; the caller
#          prints it as the verdict and does NOT run its stepping talk (the click pick, which never moves, may follow)
#       8  barwatch.exe did not end (bw_guard)
#       "face <deg>": the bearing at which a look round saw the NPC (used for the turn; a bearing more than 45 deg
#       from the listed position means the position is doubtful: no move). "faceonly": turn and wait, never move
#       (a walking NPC: routes/wait_4982.sh, critique S10).
#   approach_way <to x,y> [<now x,y>]
#                              AP_WAY = points for "hstep walk $AP_WAY <x,y>": the approach trail reversed (all
#                              approaches since approach_reset; after a break mark only where the grid proves the join);
#                              empty when the approach did not move. Prints one line with the rule check of that walk
#                              (way_rule=...).
# Output: lines "HH:MM:SS approach id=<id> ..." only; never "npc <digits>:" (navmenu.py parse_hand_output takes such
# lines as verdicts), never a planned point as "pos=" or " at <x,y>" (navmenu.py last_pos, critique M4). The raw
# executor output goes to <logdir>/approach_<id>_<stamp>.hud / .<n>.out, the route files to approach_<id>_*.txt.
# env: APPROACH (1 / 0), APPROACH_LOGDIR (default <project>/logs/nav2), APPROACH_PY (python),
#      APPROACH_EXE (default ./<EXE of h.sh>), APPROACH_EXE_LOGD (../logs/nav2), BW_RETRY_S (3)

AP_INIT=""; AP_X=""; AP_B=""; AP_P=""; AP_LOGD=""; AP_PY=""; AP_LOGDIR=""; AP_ID=""
AP_CTX="-"; AP_PREV="-"; AP_LASTPOS="-"; AP_LASTHEAD="-"; AP_TRAIL=""
AP_LINE=""; AP_WHY=""; AP_WAY=""
AP_ACT=""; AP_AWHY=""; AP_ST="-"; AP_STEPS=""; AP_ALINE=""; AP_END="-"

ap_now() { date +%T; }
ap_say() { echo "$(ap_now) approach $*"; }
# ap_safe: the shell copy of approach_core.safe_note (A6): no "npc <digit>", "pos=", "interact2 result=", " at <digit>"
ap_safe() { sed -e 's/npc \([0-9]\)/npc_\1/g' -e 's/pos=/xy=/g' -e 's/interact2 result=/press=/g' -e 's/ at \(-\{0,1\}[0-9]\)/ near \1/g'; }
ap_stopf() { local S; for S in data/nav/STOP data/npcmenu/ROUND_STOP; do [ -f "$S" ] && { echo "$S"; return 0; }; done; return 1; }
ap_switch() {
  case "${APPROACH:-}" in 1) return 0;; 0) return 1;; esac
  [ -f data/npcmenu/approach.cfg ] && grep -a -q '^[[:space:]]*on[[:space:]]*=[[:space:]]*1' data/npcmenu/approach.cfg
}
ap_init() {
  AP_INIT=off
  local C NS
  declare -F nh_hand >/dev/null || . ./navhome.sh || { ap_say "off: navhome.sh missing"; return 1; }
  nh_hand "$APPROACH_EXE" || { ap_say "off: $NH_WHY"; return 1; }
  case "$NH_HEXE" in
    nav_r2[3-9].exe|nav_r[3-9][0-9].exe) ;;
    *) ap_say "off: hand_1126/h.sh EXE=$NH_HEXE has no softwatch / softwait (round 23 or later needed)"; return 1;;
  esac
  if ! type bw_guard >/dev/null 2>&1; then
    . hand_1126/bw_guard.sh 2>/dev/null || { ap_say "off: hand_1126/bw_guard.sh missing"; return 1; }
  fi
  AP_PY=${APPROACH_PY:-python}
  AP_LOGDIR=${APPROACH_LOGDIR:-$NH_MIXED/logs/nav2}
  AP_X=$NH_X; AP_LOGD=${APPROACH_EXE_LOGD:-../logs/nav2}
  AP_B=$NH_B; AP_P=$NH_P
  C=$("$AP_PY" -B hand_1126/approach.py check 2>&1 | grep -a -m 1 '^APCHECK')
  case "$C" in *" ok=1 "*) ;; *) ap_say "off: data/approach not usable (${C:-no answer from hand_1126/approach.py})"; return 1;; esac
  # A10 (review note): the four settings the moves use, once per script, before any key (navset is a read-only,
  # process-local step: this call takes no driver lock and sends nothing)
  NS=$("$AP_X" $AP_LOGD "$AP_B;navset:stalljump:1;navset:verifyrunend:1;navset:softwatch:0;navset:softkey:0" 2>&1 | grep -a -c "navset result=ok")
  if [ "$NS" != 4 ]; then ap_say "off: the executor accepted ${NS:-0} of the 4 settings stalljump / verifyrunend / softwatch / softkey"; return 1; fi
  AP_INIT=ok
  return 0
}
approach_on() { ap_switch || return 1; [ -z "$AP_INIT" ] && ap_init; [ "$AP_INIT" = ok ]; }
approach_reset() { AP_TRAIL=""; AP_PREV="-"; AP_LASTPOS="-"; AP_LASTHEAD="-"; AP_CTX="-"; AP_WAY=""; }
approach_ctx() { AP_CTX=${1:--}; }
approach_prev() { AP_PREV=${1:--}; }
# ap_thead: the trail up to and including its last break mark (the helper sees only the segment after it)
ap_thead() { case "$AP_TRAIL" in *"|"*) echo "${AP_TRAIL%|*}|";; *) echo "";; esac; }
ap_tlast() { echo "${AP_TRAIL##*|}"; }

# ap_read <helper output>: the APPROACH / APSTEPS / APLINE / APEND / APLAST / APTRAIL lines; the notes are echoed
ap_read() {
  local H L T HEAD
  H=$(printf '%s\n' "$1" | grep -a -m 1 '^APPROACH ')
  AP_ACT=$(echo "$H" | grep -a -o ' act=[a-z]*' | head -n 1 | cut -d= -f2)
  AP_AWHY=$(echo "$H" | grep -a -o ' why=[A-Za-z0-9_]*' | head -n 1 | cut -d= -f2)
  AP_ST=$(echo "$H" | grep -a -o ' st=[A-Za-z0-9_=-]*' | head -n 1 | cut -d= -f2-)
  AP_STEPS=$(printf '%s\n' "$1" | grep -a -m 1 '^APSTEPS ' | cut -c9-)
  AP_ALINE=$(printf '%s\n' "$1" | grep -a -m 1 '^APLINE ' | cut -c8-)
  T=$(printf '%s\n' "$1" | grep -a -m 1 '^APEND ' | cut -c7-); AP_END=${T:--}
  T=$(printf '%s\n' "$1" | grep -a -m 1 '^APTRAIL ' | cut -c9-)
  if [ -n "$T" ] && [ "$T" != "-" ]; then HEAD=$(ap_thead); AP_TRAIL="$HEAD$T"; fi
  T=$(printf '%s\n' "$1" | grep -a -m 1 '^APLAST '); T=${T#APLAST }
  if [ -n "$T" ]; then AP_LASTPOS=${T%% *}; AP_LASTHEAD=${T##* }; fi
  printf '%s\n' "$1" | grep -a '^APNOTE ' | cut -c8- | while IFS= read -r L; do ap_say "id=$AP_ID $L"; done
  if [ -z "$H" ]; then
    # A6: the raw tail (a traceback, a message) is sanitised before it is echoed
    L=$(printf '%s\n' "$1" | grep -a -v '^AP' | tail -n 2 | tr '\n' ' ' | ap_safe | cut -c1-160)
    ap_say "id=$AP_ID helper gave no APPROACH line: $L"
  fi
}
# ap_lost: after a fallback or a stop the old lines may move the character: forget the floor and the last position
# (the trail of the approach moves stays for approach_way). With "break" (a fallback: the old lines will step) a
# break mark ends the trail segment (A9): the way back joins across it only where the grid proves the chord free
ap_lost() {
  AP_PREV="-"; AP_LASTPOS="-"; AP_LASTHEAD="-"
  if [ "$1" = break ] && [ -n "$AP_TRAIL" ]; then case "$AP_TRAIL" in *"|") ;; *) AP_TRAIL="$AP_TRAIL|";; esac; fi
}

# ap_exec <steps> <raw file> <result head>: one executor call with h.sh's prefix; one retry after BW_RETRY_S s when
# the result line is missing (the executor did not run: the single-driver lock, as hstep in bw_guard.sh)
# 0 = ran | 3 = stop file | 8 = barwatch | 5 = no result line twice (AP_WHY=noexec; A5: soft, the caller's way back
# has its own retry and its own noexec end)
ap_exec() {
  local SF out
  if SF=$(ap_stopf); then ap_say "id=$AP_ID: stop file $SF present, nothing sent"; return 3; fi
  bw_guard || return 8
  out=$("$AP_X" $AP_LOGD "$AP_P;$1" 2>&1)
  if ! printf '%s\n' "$out" | grep -a -q "$3"; then
    ap_say "id=$AP_ID: no '$3' line (the executor did not run); one retry in ${BW_RETRY_S:-3} s"
    sleep ${BW_RETRY_S:-3}
    if SF=$(ap_stopf); then ap_say "id=$AP_ID: stop file $SF present before the retry, nothing sent"; return 3; fi
    bw_guard || return 8
    out=$("$AP_X" $AP_LOGD "$AP_P;$1" 2>&1)
    if ! printf '%s\n' "$out" | grep -a -q "$3"; then
      printf '%s\n' "$out" > "$2"
      AP_WHY=noexec; ap_say "id=$AP_ID: no '$3' line again (noexec)"; return 5
    fi
  fi
  printf '%s\n' "$out" > "$2"
  return 0
}

# ap_still <id> <x> <y> <raw file>: act still (S6): one interact2 with 0 steps and 0 sight; 0 reached | 6 not | 3 | 5 | 8
ap_still() {
  local rc V
  ap_exec "$AP_STEPS" "$4" "interact2 result="; rc=$?
  case $rc in 0) ;; 3) AP_WHY=stopfile; return 3;; 8) AP_WHY=barwatch; return 8;; *) AP_WHY=${AP_WHY:-noexec}; return 5;; esac
  # (callers_x25, 2026-11-27) the press ended blindgap (executor round 25: no fresh frames, or its latch refused the
  # step): a safety stop (code 4), never "no rule-shaped route" (code 6), after which a caller would click or talk on
  if grep -a -q "interact2 result=blindgap" "$4"; then AP_WHY=press_blindgap; ap_say "id=$1 stop why=press_blindgap (nothing more sent)"; return 4; fi
  V=$("$AP_PY" -B hand_1126/approach.py still --id "$1" --out "$4" 2>&1 | grep -a -m 1 '^APSTILL ')
  AP_LINE=$(echo "$V" | sed -n 's/^APSTILL reached=[01] line=//p')
  case "$V" in
    "APSTILL reached=1 "*) AP_LINE="$AP_LINE src=approach_still rule=no_rule_route"; ap_say "id=$1: reached by the press where it stands (${AP_LINE%% *})"; return 0;;
  esac
  AP_LINE="${AP_LINE:-result=noresult} rule=no_rule_route"; AP_WHY=no_rule_route
  ap_say "id=$1 no rule-shaped route: turned and pressed where it stands, not reached (${AP_LINE%% *}); no stepping talk"
  return 6
}

approach_talk() {
  local ID=$1 X=$2 Y=$3 FACE="" FONLY="" RAW OUT n=0 rc HEAD SF
  shift 3
  while [ $# -gt 0 ]; do
    case "$1" in face) FACE=$2; shift 2;; faceonly) FONLY=--faceonly; shift;; *) shift;; esac
  done
  AP_LINE=""; AP_WHY=""; AP_ID=$ID
  case "$ID" in ''|*[!0-9]*) AP_WHY=usage; return 1;; esac
  case "$FACE" in ''|*[!0-9.]*) FACE="";; esac
  approach_on || { AP_WHY=off; return 1; }
  RAW=$AP_LOGDIR/approach_${ID}_$(date +%m%d_%H%M%S)
  ap_exec "hud" "$RAW.hud" "hud result="; rc=$?
  case $rc in
    0) ;;
    3) AP_WHY=stopfile; return 3;;
    8) AP_WHY=barwatch; return 8;;
    *) AP_WHY=nohud; ap_say "id=$ID soft stop why=nohud (nothing sent)"; return 5;;
  esac
  OUT=$("$AP_PY" -B hand_1126/approach.py step --id "$ID" --x "$X" --y "$Y" --hud "$RAW.hud" --prev "$AP_PREV" \
        --ctx "$AP_CTX" ${FACE:+--face "$FACE"} $FONLY --lastpos "$AP_LASTPOS" --lasthead "$AP_LASTHEAD" \
        --trail "$(ap_tlast)" --logdir "$AP_LOGDIR" 2>&1)
  # MOVING in the first hud may be the coast of the walk that just ended: one more hud after 0.6 s, then it counts
  # (and is a hard stop, code 4: our own walk released the keys before its result line, so movement now is the
  # owner or a game event; critique S2)
  case "$OUT" in
    *"APPROACH act=stop why=flags_moving "*)
      ap_say "id=$ID: the hud says moving; one more look in 0.6 s"
      sleep 0.6
      ap_exec "hud" "$RAW.hud2" "hud result="; rc=$?
      case $rc in 0) ;; 3) AP_WHY=stopfile; return 3;; 8) AP_WHY=barwatch; return 8;; *) AP_WHY=nohud; return 5;; esac
      OUT=$("$AP_PY" -B hand_1126/approach.py step --id "$ID" --x "$X" --y "$Y" --hud "$RAW.hud2" --prev "$AP_PREV" \
            --ctx "$AP_CTX" ${FACE:+--face "$FACE"} $FONLY --lastpos "$AP_LASTPOS" --lasthead "$AP_LASTHEAD" \
            --trail "$(ap_tlast)" --logdir "$AP_LOGDIR" 2>&1);;
  esac
  while :; do
    n=$((n+1))
    ap_read "$OUT"
    case "$AP_ACT" in
      done) AP_LINE=$AP_ALINE; AP_PREV=$AP_END; ap_say "id=$ID: reached by the approach (${AP_LINE%% *})"; return 0;;
      fallback) ap_lost break; AP_WHY=$AP_AWHY; ap_say "id=$ID fallback=interact2_sight why=${AP_AWHY:-none}"; return 1;;
      stop) ap_lost; AP_WHY=${AP_AWHY:-stop}; ap_say "id=$ID stop why=$AP_WHY (nothing more sent)"; return 4;;
      soft) ap_lost; AP_WHY=${AP_AWHY:-soft}; ap_say "id=$ID soft stop why=$AP_WHY (this NPC missed; nothing more sent for it)"; return 5;;
      still) ap_still "$ID" "$X" "$Y" "$RAW.$n.out"; rc=$?; ap_lost; return $rc;;
      exec) ;;
      *) ap_lost break; AP_WHY=helper_error; ap_say "id=$ID fallback=interact2_sight why=helper_error"; return 1;;
    esac
    if [ $n -gt 5 ]; then ap_lost; AP_WHY=internal_loop; ap_say "id=$ID stop why=internal_loop"; return 4; fi
    case "$AP_STEPS" in
      *walk2:*) HEAD="walk2 result=";;
      *softwait:*) HEAD="softwait result=";;
      *) ap_lost break; AP_WHY=helper_error; ap_say "id=$ID fallback=interact2_sight why=helper_error (steps)"; return 1;;
    esac
    ap_exec "$AP_STEPS" "$RAW.$n.out" "$HEAD"; rc=$?
    case $rc in
      0) ;;
      3) ap_lost; AP_WHY=stopfile; return 3;;
      8) ap_lost; AP_WHY=barwatch; return 8;;
      *) ap_lost; AP_WHY=${AP_WHY:-noexec}; return 5;;
    esac
    OUT=$("$AP_PY" -B hand_1126/approach.py step --id "$ID" --x "$X" --y "$Y" --out "$RAW.$n.out" --st "$AP_ST" \
          --logdir "$AP_LOGDIR" 2>&1)
  done
}

approach_way() {
  local O I
  AP_WAY=""
  { [ -z "$AP_TRAIL" ] || [ "$AP_TRAIL" = "-" ]; } && return 0
  [ "$AP_INIT" = ok ] || return 0
  O=$("$AP_PY" -B hand_1126/approach.py way --to "$1" ${2:+--now "$2"} --trail "$AP_TRAIL" 2>&1)
  AP_WAY=$(printf '%s\n' "$O" | grep -a -m 1 '^APWAY ' | cut -c7-)
  I=$(printf '%s\n' "$O" | grep -a -m 1 '^APWAYINFO ' | cut -c11- | ap_safe)
  [ -n "$AP_WAY" ] && ap_say "way back along the approach trail: $(echo $AP_WAY | wc -w) point(s), then the stand; ${I:-no info} (way_rule = owner rules 2 / 3 on this walk, reported, not fixed)"
  return 0
}
