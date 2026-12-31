#!/bin/bash
# wait_4982.sh - (2026-11-26, menu b5, written offline, NEVER RUN YET) menu entry point for npc 4982 Thomas, an altar
# boy who walks a loop of about 80 s through the Cathedral square. As done by hand at 15:45 today: the character waits at
# 51.0408,47.3660 (a point the walking program reaches; the menu's go brings it there) and repeats a look round until
# his label is seen, then talks by sight (he answered silent on the hard target). No route is walked. SENDS KEYS.
# env: WAIT_LOOKS (default 12) look rounds at most; RT_START_YD (default 3); WAIT_DRIFT_YD (default 4: before each
#      look round after the first, a character further than this from the wait point walks back to it first);
#      ROUTE_TALK_BACK=0 stays where the talk ended (else a short walk back to the wait point when the talk's approach
#      moved the character more than 1.5 yd)
# exit codes and the last line "ROUTE_TALK_END code=<n> why=<word> pos=<x,y>" as hand_1126/route_talk.sh:
#   0 done (he answered) | 1 missed (not seen / not answered in WAIT_LOOKS rounds) | 3 STOP file (data/nav/STOP or
#   data/npcmenu/ROUND_STOP) | 4 flags say falling / swimming / dead | 5 notback (a walk back to the wait point did not
#   arrive) | 6 notstart | 7 nopos (also when the position at the end is unknown)
# menu b5 review: flags and drift checked before every look round after the first; never ends 0 / 1 without a position
# the menu records the result itself (action hand_route) from the 'npc 4982: interact2 result=' line
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
. ./navhome.sh && nh_hand || { echo "ROUTE_TALK_END code=9 why=usage pos=unknown"; exit 9; }
# (menu b5b) BARWATCH_STOP + wait for barwatch.exe before the first look round (end 8 barwatch, nothing sent; the
# file stays in place), and one retry of a walk that printed no result word (twice empty: end 5 noexec, the
# character stands near the wait point); see hand_1126/bw_guard.sh
. hand_1126/bw_guard.sh || exit 9
# >>> talk3 (2026-11-27, written offline, NEVER RUN LIVE): approach r1.1 (hand_1126/approach_lib.sh); missing or off
# = the old lines; he walks, so only a turn toward the bearing the look saw and a wait for the soft target (faceonly)
. hand_1126/approach_lib.sh 2>/dev/null || { approach_on() { return 1; }; approach_reset() { :; }; }
# <<< talk3
ID=4982; WAITP=51.0408,47.3660; WX=51.0408; WY=47.3660
end() { echo "ROUTE_TALK_END code=$1 why=$2 pos=${3:-unknown}"; exit $1; }
hudpos() { echo "$1" | grep -a -o "pos=[0-9.,]*" | head -1 | cut -c5- | cut -d, -f1,2; }
yd() { awk -v a="$1" -v b="$2" 'BEGIN{split(a,p,",");split(b,q,",");dx=(p[1]-q[1])*17.7;dy=(p[2]-q[2])*11.8;printf "%.1f", sqrt(dx*dx+dy*dy)}'; }
flagsbad() { case "$1" in *flags1=0x*) F=$(echo "$1" | grep -a -o "flags1=0x[0-9a-f]*" | head -1 | cut -c8-); [ $(( F & 0x3a0 )) -ne 0 ];; *) return 1;; esac; }
lastpos() { P2=$(hudpos "$(bash hand_1126/h.sh hud)"); echo "${P2:-unknown}"; }
stopf() { for S in data/nav/STOP data/npcmenu/ROUND_STOP; do [ -f "$S" ] && { echo "$S"; return 0; }; done; return 1; }
echo "$(date +%T) wait_4982 at $WAITP, up to ${WAIT_LOOKS:-12} look rounds"
if SF=$(stopf); then echo "npc $ID: interact2 result=stopfile ($SF present)"; end 3 stop; fi
H=$(bash hand_1126/h.sh hud); echo "$(date +%T) hud: $H"; P=$(hudpos "$H")
if [ -z "$P" ]; then echo "npc $ID: interact2 result=nopos (the hud gave no position)"; end 7 nopos; fi
if flagsbad "$H"; then echo "npc $ID: interact2 result=flags (falling / swimming / dead)"; end 4 flags "$P"; fi
D=$(yd "$P" "$WAITP")
if awk -v d="$D" -v m="${RT_START_YD:-3}" 'BEGIN{exit !(d>m)}'; then
  echo "$(date +%T) WAIT not at the start: the character stands at $P, $D yd from the wait point $WAITP (limit ${RT_START_YD:-3} yd)"
  echo "npc $ID: interact2 result=notstart ($D yd from $WAITP)"; end 6 notstart "$P"; fi
if ! bw_guard; then echo "npc $ID: interact2 result=barwatch (barwatch.exe did not end within ${BW_WAIT_S:-15} s, nothing sent)"; end 8 barwatch "$P"; fi
GOT=""; LAST=""
K=0
while [ $K -lt ${WAIT_LOOKS:-12} ]; do
  K=$((K+1))
  if SF=$(stopf); then echo "npc $ID: interact2 result=stopfile ($SF appeared during the wait)"; end 3 stop "$(lastpos)"; fi
  if [ $K -gt 1 ]; then
    # (menu b5 review) a talk that did not get an answer may have walked the character toward him: flags and drift
    H=$(bash hand_1126/h.sh hud); P=$(hudpos "$H")
    if [ -z "$P" ]; then echo "npc $ID: interact2 result=nopos (the hud gave no position in round $K)"; end 7 nopos; fi
    if flagsbad "$H"; then echo "npc $ID: interact2 result=flags (falling / swimming / dead in round $K)"; end 4 flags "$P"; fi
    D=$(yd "$P" "$WAITP")
    if awk -v d="$D" -v m="${WAIT_DRIFT_YD:-4}" 'BEGIN{exit !(d>m)}'; then
      hstep walk $WAITP; HR=$?; R=$HOUT; echo "$(date +%T) drifted $D yd: back to the wait point: $(echo "$R" | cut -c1-120)"
      case $HR in
        8) echo "npc $ID: interact2 result=barwatch (barwatch.exe did not end before the retry in round $K)"; end 8 barwatch "$(lastpos)";;
        2) echo "npc $ID: interact2 result=noexec (the walk back to $WAITP printed no result word twice in round $K)"; end 5 noexec "$(lastpos)";;
      esac
      case "$R" in *result=arrived*) ;; *) echo "npc $ID: interact2 result=notback (the walk back to $WAITP did not arrive in round $K)"; end 5 notback "$(lastpos)";; esac
    fi
  fi
  L=$(bash hand_1126/h.sh look); echo "$(date +%T) look $K: ${L:0:260}"
  case "$L" in *"opened="*"$ID@"*) GOT=window; echo "$(date +%T) npc $ID: interact2 result=window (window opened during look round $K)"; break;; esac
  FACE=$(echo "$L" | grep -o "seen=[^ ]*" | tr '|=' '\n\n' | grep "^$ID:" | head -1 | cut -d: -f2 | cut -d. -f1)
  [ -z "$FACE" ] && continue
  # >>> talk3: turn toward the bearing the look saw and wait for the soft target, never a move (r1 critique S10);
  # approach_reset: this script walks back to the wait point between rounds (no owner check against the last round)
  APRC=1
  if approach_on; then approach_reset; approach_talk $ID $WX $WY face "$FACE" faceonly; APRC=$?; fi
  case $APRC in
    0|6) T=$AP_LINE;;
    5) T="result=approach_${AP_WHY:-soft} (the approach ended softly, nothing more sent)"; K=${WAIT_LOOKS:-12};;
    3) echo "npc $ID: interact2 result=stopfile (a stop file during the approach)"; end 3 stop "$(lastpos)";;
    8) echo "npc $ID: interact2 result=barwatch (barwatch.exe did not end during the approach)"; end 8 barwatch "$(lastpos)";;
    4) echo "npc $ID: interact2 result=${AP_WHY:-flags} (the approach stopped, nothing more sent)"; end 4 flags "$(lastpos)";;
  esac
  if [ $APRC -eq 1 ]; then
  T=$(bash hand_1126/h.sh talk $ID $WX $WY 10 28 $FACE)
  fi
  # <<< talk3
  LAST="$T"
  echo "$(date +%T) npc $ID: interact2 ${T:0:190} (seen at bearing $FACE in look round $K)"
  case "$T" in
    *result=window*) GOT=window; break;;
    *result=silent*how=hardkey*) GOT=silent; break;;
  esac
done
if [ -z "$GOT" ]; then
  if [ -n "$LAST" ]; then echo "npc $ID: interact2 result=noanswer (seen, no answer in $K look rounds; last: ${LAST:0:80})"
  else echo "npc $ID: interact2 result=notseen (not seen in $K look rounds)"; fi
  CODE=1; WHY=missed
else
  CODE=0; WHY=done
fi
P=$(lastpos)
if [ "$P" = unknown ]; then echo "$(date +%T) WAIT no position at the end"; end 7 nopos; fi
D=$(yd "$P" "$WAITP")
if [ "${ROUTE_TALK_BACK:-1}" != "0" ] && awk -v d="$D" 'BEGIN{exit !(d>1.5)}'; then
  if SF=$(stopf); then end 3 stop "$P"; fi
  hstep walk $WAITP; HR=$?; R=$HOUT; echo "$(date +%T) back to the wait point ($D yd): $(echo "$R" | cut -c1-120)"
  case $HR in 8) end 8 barwatch "$(lastpos)";; 2) echo "$(date +%T) WAIT not back: the walk printed no result word twice"; end 5 noexec "$(lastpos)";; esac
  case "$R" in *result=arrived*) ;; *) echo "$(date +%T) WAIT not back: the walk back to $WAITP did not arrive"; end 5 notback "$(lastpos)";; esac
  P=$(lastpos)
  if [ "$P" = unknown ]; then echo "$(date +%T) WAIT no position after the walk back"; end 7 nopos; fi
fi
end $CODE $WHY "$P"
