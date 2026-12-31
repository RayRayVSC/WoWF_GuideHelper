# pick_lib.sh - (2026-11-26 evening, talk round 2, written offline, NEVER RUN LIVE) shared pieces of the talk
# scripts route_talk.sh, meshgo.sh, seek.sh (and the id / flags helpers for mmgo.sh). SOURCED from the wowhelper
# folder (or a test tree) AFTER hand_1126/bw_guard.sh. Sourcing it sends nothing and prints nothing.
#
# Pure helpers (no keys):
#   openedid <id> <look line>   0 when the look's opened= list holds exactly this id (opened=1482@.. is NOT 482)
#   seenface <id> <look line>   the bearing (integer part) of exactly this id in the look's seen= list, or empty
#   hexflags <hud line>         the five hex digits of flags1 (upper or lower case), empty when missing or cut
#   flagsbad <hud line>         0 when a full flags1 value has a falling / swimming / dead bit (0x3a0)
#   pick_on                     0 when data/npcmenu/keys.cfg names a usable TARGET_FRIEND_KEY (F1..F12) and the
#                               executor line of hand_1126/h.sh was found; otherwise 1 WITHOUT any output (no key
#                               configured = the scripts behave exactly as before this round)
#   pick_follow_key             prints the FOLLOW_KEY of keys.cfg when it is F1..F12 (and not the target key)
#
# Key steps (each goes through bw_guard and the stop-file check before anything is sent):
#   pick_by_key <id>            clear the target, then up to PICK_PRESSES taps of TARGET_FRIEND_KEY, the hud read
#                               after each, stop when target=<id>. 0 = picked (the target is set) | 1 = not picked
#                               (target cleared again) | 3 = a stop file (nothing more sent) | 8 = barwatch.exe would
#                               not end (nothing more sent). Prints ONE line "pick: key=.. id=.. presses=.. seen=..
#                               result=picked|notpicked [why=..]" (plus a line when it could not start).
#   talk_hard <id>              with <id> as the hud's target: interact2:<id>:<own x>:<own y>:close:0:0 through the
#                               executor (prefix of h.sh). Sets TH_WORD = window | silent | far | handed | none and
#                               TH_LINE (result= first; a window that is not verified reads result=window_unverified,
#                               so the callers' "*result=window*" never takes it). Returns 0, or 8 (barwatch).
#   talk_recover <id> <npc x|-> <npc y|-> <look line>
#                               talk_hard, then at most once each: after "far" face the NPC (bearing from the look,
#                               else from the listed position) and pick again, then talk_hard; after "handed" turn
#                               100 deg away from the wrong NPC's bearing in the look (else 120 deg right), then
#                               talk_hard (the hard target stays through a turn). 0 = reached (PT_LINE = TH_LINE of
#                               the verdict) | 1 = not reached | 3 | 8 as above.
#   pick_talk <id> <npc x|-> <npc y|-> <look line>   pick_by_key + talk_recover (same codes).
#
# Why F1..F12 only: the executor posts plain key messages (no modifiers, see the comment above Down() in
# WowHelper.cs) and the tap step has no chat-box guard. A letter or a digit pressed while the chat box is open is
# typed into it (digits are also action-bar keys); F1..F12 type nothing into the chat box. Here the hud's focus=
# is read before the first press and after every press, and pressing stops when it is not "-".
# Note: on the hunter F6 / F7 / F8 are action page 1 / 2 / 3 (barwatch); do not configure those.
# "far": key_err=<code> where <code> is in PICK_FAR_ERRS (default 292: the game's "you are too far away" seen live
# on 2026-11-26; the executor's own constant TnIaErrTooFar is 858).
# The 1.2 yd step toward the NPC after "far" is NOT made: hand_1126/step.sh is not a single bounded step (with one
# heading it makes up to five walk2 tries, the heading +30 / -30 / +60 / -60 when a try moved less than 1 yd, and
# it checks only data/nav/STOP, not ROUND_STOP). Its line says "step skipped".
# env: PICK_PRESSES (14) PICK_WAIT_MS (300, hud read after each tap) PICK_TIME_S (45, all presses of one pick)
#      PICK_FAR_ERRS ("292", space separated) PICK_EXE (executor, default ./<EXE of h.sh>) PICK_LOGD (../logs/nav2)
#      PICK_KEYS_CFG (data/npcmenu/keys.cfg)
# Never prints "npc <digits>:" (navmenu.py's parse_hand_output takes every such line as a per-NPC verdict).

openedid() { echo "$2" | grep -a -o "opened=[^ ]*" | cut -c8- | tr '|' '\n' | cut -d@ -f1 | grep -a -q -x "$1"; }
seenface() { echo "$2" | grep -a -o "seen=[^ ]*" | cut -c6- | tr '|' '\n' | grep -a "^$1:" | head -n 1 | cut -d: -f2 | cut -d. -f1; }
hexflags() { local F; F=$(echo "$1" | grep -a -o "flags1=0x[0-9a-fA-F]*" | head -n 1 | cut -c10-); [ ${#F} -eq 5 ] && echo "$F"; }
flagsbad() { local F; F=$(hexflags "$1"); [ -n "$F" ] && [ $(( 0x$F & 0x3a0 )) -ne 0 ]; }

PL_INIT=""; PL_KEY=""; PL_FKEY=""; PL_X=""; PL_B=""; PL_P=""; PL_LOGD=""
PL_HTG=""; PL_HFOC=""; PL_HPOS=""; PL_HHEAD=""
TH_WORD=none; TH_LINE=""; PT_LINE=""

pl_now() { date +%T; }
pl_stopf() { local S; for S in data/nav/STOP data/npcmenu/ROUND_STOP; do [ -f "$S" ] && { echo "$S"; return 0; }; done; return 1; }
# pl_cfg <NAME>: the value of NAME= in keys.cfg (spaces, CR and a "# comment" removed), upper case
pl_cfg() {
  local C=${PICK_KEYS_CFG:-data/npcmenu/keys.cfg}
  [ -f "$C" ] || return 0
  grep -a -m 1 "^[[:space:]]*$1[[:space:]]*=" "$C" | cut -d= -f2- | sed 's/#.*//' | tr -d '\r \t' | tr 'a-z' 'A-Z'
}
pl_fkey() { case "$1" in F[1-9]|F1[0-2]) return 0;; esac; return 1; }
pick_init() {
  PL_INIT=off
  local K FK
  K=$(pl_cfg TARGET_FRIEND_KEY)
  [ -z "$K" ] && return 1
  if ! pl_fkey "$K"; then echo "$(pl_now) pick: TARGET_FRIEND_KEY=$K refused (only F1..F12: the tap step has no chat-box guard): pick off"; return 1; fi
  declare -F nh_hand >/dev/null || . ./navhome.sh || { echo "$(pl_now) pick: navhome.sh missing: pick off"; return 1; }
  nh_hand "$PICK_EXE" || { echo "$(pl_now) pick: $NH_WHY: pick off"; return 1; }
  if ! type bw_guard >/dev/null 2>&1; then echo "$(pl_now) pick: bw_guard not loaded (source hand_1126/bw_guard.sh first): pick off"; return 1; fi
  PL_B=$NH_B; PL_P=$NH_P; PL_X=$NH_X; PL_LOGD=${PICK_LOGD:-../logs/nav2}
  PL_KEY=$K
  FK=$(pl_cfg FOLLOW_KEY)
  if [ -n "$FK" ] && pl_fkey "$FK" && [ "$FK" != "$K" ]; then PL_FKEY=$FK; fi
  PL_INIT=ok
  return 0
}
pick_on() { [ -z "$PL_INIT" ] && pick_init; [ "$PL_INIT" = ok ]; }
pick_follow_key() {
  local FK K; FK=$(pl_cfg FOLLOW_KEY); K=$(pl_cfg TARGET_FRIEND_KEY)
  [ -z "$FK" ] && return 0
  if pl_fkey "$FK" && [ "$FK" != "$K" ]; then echo "$FK"; else echo "$(pl_now) pick: FOLLOW_KEY=$FK refused (only F1..F12, not the target key)" >&2; fi
}

# pl_parsehud <executor output>: PL_HTG target id, PL_HFOC focus ("-" = no chat focus), PL_HPOS x,y, PL_HHEAD heading.
# 1 when there is no "hud result=ok" line (the values are then empty)
pl_parsehud() {
  local L; L=$(echo "$1" | grep -a -m 1 "hud result=ok")
  PL_HTG=""; PL_HFOC=""; PL_HPOS=""; PL_HHEAD=""
  [ -z "$L" ] && return 1
  PL_HTG=$(echo "$L" | grep -a -o " target=[0-9]*" | head -n 1 | cut -d= -f2)
  PL_HFOC=$(echo "$L" | grep -a -o " focus=[^ ]*" | head -n 1 | cut -d= -f2)
  PL_HPOS=$(echo "$L" | grep -a -o " pos=[0-9.]*,[0-9.]*" | head -n 1 | cut -d= -f2)
  PL_HHEAD=$(echo "$L" | grep -a -o " heading=[0-9.]*" | head -n 1 | cut -d= -f2)
  [ -n "$PL_HTG" ] && [ -n "$PL_HFOC" ]
}
pl_hud() { pl_parsehud "$("$PL_X" $PL_LOGD "$PL_B;hud" 2>&1)"; }
# pl_tapread <key> <wait ms>: one executor call: tap, wait, hud
pl_tapread() { pl_parsehud "$("$PL_X" $PL_LOGD "$PL_B;tap:$1;wait:$2;hud" 2>&1)"; }
# pl_clear: ESC only while the hud says a target is set and the chat box is not focused (ESC with nothing
# selected opens the game menu); at most two ESC (the first may close a window). 0 = no target | 1 | 8
pl_clear() {
  local j=0
  while :; do
    [ "$PL_HTG" = "0" ] && return 0
    [ -z "$PL_HTG" ] && return 1
    [ "$PL_HFOC" != "-" ] && return 1
    [ $j -ge 2 ] && return 1
    j=$((j+1))
    bw_guard || return 8
    pl_tapread ESC 700 || return 1
  done
}
pl_elapsed() { echo $(( $(date +%s) - $1 )); }

pick_by_key() {
  local ID=$1 i=0 nr=0 seq="" why="" t1 SF rc
  pick_on || return 1
  t1=$(date +%s)
  if SF=$(pl_stopf); then echo "$(pl_now) pick: stop file $SF present: no key pressed"; return 3; fi
  bw_guard || return 8
  if ! pl_hud; then echo "$(pl_now) pick: key=$PL_KEY id=$ID presses=0 seen=- result=notpicked why=nohud"; return 1; fi
  if [ "$PL_HTG" = "$ID" ]; then echo "$(pl_now) pick: key=$PL_KEY id=$ID presses=0 seen=$ID result=picked why=already_target"; return 0; fi
  if [ "$PL_HFOC" != "-" ]; then echo "$(pl_now) pick: key=$PL_KEY id=$ID presses=0 seen=- result=notpicked why=chatfocus"; return 1; fi
  pl_clear; rc=$?
  [ $rc -eq 8 ] && return 8
  if [ $rc -ne 0 ]; then echo "$(pl_now) pick: key=$PL_KEY id=$ID presses=0 seen=- result=notpicked why=target_not_cleared(${PL_HTG:-?})"; return 1; fi
  while [ $i -lt ${PICK_PRESSES:-14} ]; do
    if [ $(pl_elapsed $t1) -ge ${PICK_TIME_S:-45} ]; then why=time; break; fi
    if SF=$(pl_stopf); then echo "$(pl_now) pick: key=$PL_KEY id=$ID presses=$i seen=${seq:--} result=notpicked why=stopfile($SF)"; return 3; fi
    if ! bw_guard; then echo "$(pl_now) pick: key=$PL_KEY id=$ID presses=$i seen=${seq:--} result=notpicked why=barwatch"; return 8; fi
    i=$((i+1))
    if ! pl_tapread "$PL_KEY" ${PICK_WAIT_MS:-300}; then
      seq="$seq${seq:+,}?"; nr=$((nr+1))
      [ $nr -ge 2 ] && { why=nohud; break; }
      continue
    fi
    nr=0
    seq="$seq${seq:+,}$PL_HTG"
    if [ "$PL_HTG" = "$ID" ]; then echo "$(pl_now) pick: key=$PL_KEY id=$ID presses=$i seen=$seq result=picked"; return 0; fi
    if [ "$PL_HFOC" != "-" ]; then why=chatfocus; break; fi
  done
  echo "$(pl_now) pick: key=$PL_KEY id=$ID presses=$i seen=${seq:--} result=notpicked${why:+ why=$why}"
  if SF=$(pl_stopf); then return 3; fi
  [ "$why" = nohud ] && return 1
  bw_guard || return 8
  pl_hud || return 1
  pl_clear; rc=$?
  [ $rc -eq 8 ] && return 8
  return 1
}

pl_f() { echo "$2" | grep -a -o " $1=[^ ]*" | head -n 1 | cut -d= -f2-; }
talk_hard() {
  local ID=$1 out r how ke wn t0 nn pp r2 e
  TH_WORD=none; TH_LINE=""
  pick_on || return 0
  # (stay_window, 2026-11-28, NEVER RUN LIVE) PL_IAMODE=keep (set by the caller for the NPC the owner picked in the
  # menu): interact2 keep = his window stays open; anything else = close, as before
  local PL_IAM=close; [ "${PL_IAMODE:-}" = keep ] && PL_IAM=keep
  if ! pl_hud; then TH_LINE="result=nohud (talk_hard none: the hud gave no answer, nothing sent)"; echo "$(pl_now) talk_hard id=$ID: $TH_LINE"; return 0; fi
  if [ "$PL_HTG" != "$ID" ]; then TH_LINE="result=notarget target=${PL_HTG:-?} (talk_hard none: the hud's target is not this id, nothing sent)"; echo "$(pl_now) talk_hard id=$ID: $TH_LINE"; return 0; fi
  out=$("$PL_X" $PL_LOGD "$PL_P;interact2:$ID:${PL_HPOS%,*}:${PL_HPOS#*,}:$PL_IAM:0:0" 2>&1 | grep -a -m 1 "interact2 result=")
  if [ -z "$out" ]; then
    echo "$(pl_now) talk_hard id=$ID: no interact2 result line (the executor did not run); one retry in ${BW_RETRY_S:-3} s"
    sleep ${BW_RETRY_S:-3}
    # (review 2026-11-26) the stop files are checked again before the retry press
    if SF=$(pl_stopf); then TH_WORD=stop; TH_LINE="result=stopfile ($SF present before the retry, nothing sent) (talk_hard stop)"; echo "$(pl_now) talk_hard id=$ID: $TH_LINE"; return 0; fi
    bw_guard || return 8
    out=$("$PL_X" $PL_LOGD "$PL_P;interact2:$ID:${PL_HPOS%,*}:${PL_HPOS#*,}:$PL_IAM:0:0" 2>&1 | grep -a -m 1 "interact2 result=")
  fi
  if [ -z "$out" ]; then TH_LINE="result=noexec (talk_hard none: no interact2 result line twice)"; echo "$(pl_now) talk_hard id=$ID: $TH_LINE"; return 0; fi
  r=$(pl_f result "$out"); how=$(pl_f how "$out"); ke=$(pl_f key_err "$out"); wn=$(pl_f wrong_npc "$out")
  t0=$(pl_f target0 "$out"); nn=$(pl_f npc "$out"); pp=$(pl_f pos "$out")
  r2=$r
  if [ "$r" = window ] && [ "$t0" = "$ID" ] && [ "$nn" = "$ID" ] && [ "${wn:--}" = "-" ]; then TH_WORD=window
  elif [ "$r" = window ]; then r2=window_unverified
  elif [ "$r" = silent ] && [ "$how" = hardkey ] && [ "$nn" = "$ID" ]; then TH_WORD=silent
  fi
  if [ "$TH_WORD" = none ]; then
    for e in ${PICK_FAR_ERRS:-292}; do [ "$ke" = "$e" ] && TH_WORD=far; done
    [ "$TH_WORD" = none ] && [ "$r" = wrongwindow ] && TH_WORD=handed
  fi
  TH_LINE="result=${r2:-none} how=${how:--} pos=${pp:--} target0=${t0:--} key_err=${ke:--} wrong_npc=${wn:--} (talk_hard $TH_WORD)"
  echo "$(pl_now) talk_hard id=$ID: $TH_LINE"
  return 0
}

# pl_bearing <from x,y> <to x,y>: heading in degrees (0 = east, 90 = south), empty when nearer than 1 yd
pl_bearing() {
  awk -v a="$1" -v b="$2" 'BEGIN{split(a,p,",");split(b,q,",");dx=(q[1]-p[1])*17.7;dy=(q[2]-p[2])*11.8;
    if (sqrt(dx*dx+dy*dy)<1) exit; h=atan2(dy,dx)*180/3.14159265; if(h<0)h+=360; printf "%.0f", h}'
}
# pl_away <wrong bearing> <want bearing|-> <facing>: wrong +-100, the side nearer the wanted NPC, else nearer the facing
pl_away() {
  awk -v w="$1" -v n="$2" -v f="$3" 'function d(a,b){x=a-b; while(x>180)x-=360; while(x<-180)x+=360; return x<0?-x:x}
    BEGIN{a=(w+100)%360; b=(w+260)%360; r=(n!="-"&&n!="")?n:f; printf "%.0f", (d(a,r)<=d(b,r))?a:b}'
}
pl_face() {
  local SF o H
  if SF=$(pl_stopf); then return 3; fi
  bw_guard || return 8
  # (review 2026-11-26) no turn without a fresh hud, or while flags1 says falling / swimming / dead
  H=$("$PL_X" $PL_LOGD "$PL_B;hud" 2>&1 | grep -a -m 1 "hud result=ok")
  if [ -z "$H" ]; then echo "$(pl_now) talk_recover: face $1 refused: no hud answer"; return 1; fi
  if flagsbad "$H"; then echo "$(pl_now) talk_recover: face $1 refused: flags1=0x$(hexflags "$H") says falling / swimming / dead"; return 1; fi
  o=$("$PL_X" $PL_LOGD "$PL_B;face2:$1" 2>&1 | grep -a -m 1 "face2 result=")
  echo "$(pl_now) talk_recover: face $1 ($2): ${o:0:80}"
  return 0
}

talk_recover() {
  local ID=$1 NX=$2 NY=$3 LK=$4 far=0 hand=0 n=0 rc BR WB WID HD SF
  PT_LINE=""
  pick_on || return 1
  while [ $n -lt 3 ]; do
    n=$((n+1))
    if SF=$(pl_stopf); then echo "$(pl_now) talk_recover: stop file $SF present"; return 3; fi
    bw_guard || return 8
    talk_hard "$ID" || return 8
    PT_LINE=$TH_LINE
    case "$TH_WORD" in
      window|silent) return 0;;
      stop) return 3;;
      far)
        [ $far -eq 1 ] && return 1
        far=1
        BR=$(seenface "$ID" "$LK"); WB="the look"
        if [ -z "$BR" ] && [ "$NX" != "-" ] && [ -n "$NX" ] && [ -n "$PL_HPOS" ]; then BR=$(pl_bearing "$PL_HPOS" "$NX,$NY"); WB="the listed position"; fi
        if [ -n "$BR" ]; then pl_face "$BR" "toward id=$ID from $WB"; rc=$?; [ $rc -ne 0 ] && return $rc
        else echo "$(pl_now) talk_recover: far: no bearing of id=$ID known, no face"; fi
        echo "$(pl_now) talk_recover: far: step skipped (hand_1126/step.sh is not a single bounded step)"
        pick_by_key "$ID"; rc=$?
        [ $rc -ne 0 ] && return $rc;;
      handed)
        [ $hand -eq 1 ] && return 1
        hand=1
        WID=$(echo "$TH_LINE" | grep -a -o "wrong_npc=[0-9]*" | head -n 1 | cut -d= -f2)
        WB=""; [ -n "$WID" ] && WB=$(echo "$LK" | grep -a -o "seen=[^ ]*" | cut -c6- | tr '|' '\n' | grep -a "^$WID:" | head -n 1 | cut -d: -f2)
        pl_hud
        if [ -n "$WB" ]; then
          BR="-"; [ "$NX" != "-" ] && [ -n "$NX" ] && [ -n "$PL_HPOS" ] && BR=$(pl_bearing "$PL_HPOS" "$NX,$NY")
          HD=$(pl_away "$WB" "${BR:--}" "${PL_HHEAD:-0}")
          pl_face "$HD" "100 deg away from id=${WID:-?} at bearing $WB"; rc=$?
        elif [ -n "$PL_HHEAD" ]; then
          HD=$(awk -v f="$PL_HHEAD" 'BEGIN{printf "%.0f", (f+120)%360}')
          pl_face "$HD" "120 deg right of facing $PL_HHEAD, the bearing of id=${WID:-?} not in the look"; rc=$?
        else
          echo "$(pl_now) talk_recover: handed: no facing in the hud, no turn"; return 1
        fi
        [ $rc -ne 0 ] && return $rc;;
      *) return 1;;
    esac
  done
  return 1
}

pick_talk() {
  local rc
  PT_LINE=""
  pick_by_key "$1"; rc=$?
  [ $rc -ne 0 ] && return $rc
  talk_recover "$@"
}
