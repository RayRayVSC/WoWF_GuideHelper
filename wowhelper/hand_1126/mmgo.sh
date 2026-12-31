#!/bin/bash
# mmgo.sh - (2026-11-26, main session) one building with the minimap route planner: walk toward the first NPC
# with doorprobe\mmpath.py (it reads the minimap picture; no known ground needed), then a look round and a talk by
# sight for every NPC given; each window / hard-target silent is recorded in the menu (navmenu.py --hand-record).
# usage: bash hand_1126/mmgo.sh <id:x:y> [<id:x:y> ...]      (the first one is the walking target; sends keys)
# env: MMWALKS (default 8), MMSECONDS (default 150), NOWALK=1 = no mmpath (only look and talk from here)
# (talk round 2, 2026-11-26 evening, NEVER RUN LIVE) only two fixes, both through hand_1126/pick_lib.sh (sourced;
# no picks here): the look's opened= is matched by EXACT npc id (opened=1482@.. no longer counts for 482) and
# flags1 is read as a full five-digit hex value (upper or lower case; a cut value is unknown).
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
CDPATH= cd "$AT" || exit 9
. ./navhome.sh && nh_hand || exit 9
. hand_1126/pick_lib.sh || { echo "mmgo: hand_1126/pick_lib.sh missing"; exit 9; }
# >>> talk3 (2026-11-27, written offline, NEVER RUN LIVE): approach r1.1 (hand_1126/approach_lib.sh); missing or off
# = the old lines. ap_mm <id> <x> <y> <bearing|empty>: 0 = T set (reached, missed softly (code 5: result=approach_<why>)
# or no rule-shaped route (code 6: turned and pressed where it stands, no stepping talk)) | 1 = run the old talk |
# exits 3 / 4 / 8 on a stop. With NOWALK (patrol_b5.sh: the x,y given is the character's own spot, the NPC walks) only
# a turn toward the bearing the look saw and a wait for the soft target, never a move; without a bearing nothing.
. hand_1126/approach_lib.sh 2>/dev/null || { approach_on() { return 1; }; approach_reset() { :; }; }
ap_mm() {
  local rc
  approach_on || return 1
  if [ -n "$NOWALK" ]; then
    [ -n "$4" ] || return 1
    approach_talk "$1" "$2" "$3" face "$4" faceonly; rc=$?
  else
    approach_talk "$1" "$2" "$3" ${4:+face "$4"}; rc=$?
  fi
  case $rc in
    0|6) T=$AP_LINE; return 0;;
    5) T="result=approach_${AP_WHY:-soft} (the approach ended softly, nothing more sent)"; return 0;;
    3|4|8) echo "$(date +%T) MMGO stopped by the approach (code $rc ${AP_WHY:-}): nothing more sent"; exit $rc;;
  esac
  return 1
}
# <<< talk3
[ -f data/nav/STOP ] && { echo "STOP file present"; exit 3; }
# (callers_x25, 2026-11-27) executor round 25 latch file: after a blindgap nothing is sent until a person has looked;
# mmpath.py walks with the walking program's executor (data/nav/config.json "exe"), which does not read this file
[ -f ../logs/nav2/nav_blind.flag ] && { echo "$(date +%T) MMGO refused: blindgap: logs/nav2/nav_blind.flag exists ($(head -n 1 ../logs/nav2/nav_blind.flag 2>/dev/null | cut -c1-160)); look at the character, then delete it; nothing sent"; exit 4; }
# mmblind <text>: a talk that ended blindgap ends the script (no next NPC)
mmblind() { case "$1" in *blindgap*) echo "$(date +%T) MMGO stopped: blindgap; nothing more sent; look at the character, then delete logs/nav2/nav_blind.flag"; exit 4;; esac; }
touch BARWATCH_STOP; for i in $(seq 1 15); do tasklist | grep -qi "barwatch.exe" || break; sleep 1; done
IFS=: read -r ID X Y <<< "$1"
rec() { python -B navmenu.py --hand-record --npc $1 --result $2 --note "mmgo $(date +%m-%d\ %H:%M): $3" 2>&1 | tail -n 1 | cut -c1-50; }
if [ -z "$NOWALK" ]; then
  M=$(cd doorprobe && python -B mmpath.py --npc $ID --max-walks ${MMWALKS:-8} --max-seconds ${MMSECONDS:-150} 2>&1 | grep -a "MMPATH result=" | tail -n 1)
  echo "$(date +%T) ${M:0:200}"
  case "$M" in *result=refused*|*result=stopped*) echo "$(date +%T) mmpath did not run: no look"; exit 2;; esac
fi
H=$(bash hand_1126/h.sh hud); echo "$(date +%T) hud: $H"
if flagsbad "$H"; then echo "$(date +%T) flags say falling / swimming / dead: stopping"; exit 4; fi
# >>> talk3
approach_reset
# <<< talk3
L=$(bash hand_1126/h.sh look); echo "$(date +%T) look: ${L:0:260}"
DONE=""
# 11:58: every other NPC still wanted (data/npcmenu/wanted_1126.txt: id x y name) that the look round opened or saw
# is taken along (a patrolling NPC walking by, a neighbour in the same room)
WF=data/npcmenu/wanted_1126.txt
if [ -f "$WF" ]; then
  ARGIDS=" $(for A in "$@"; do echo -n "${A%%:*} "; done)"
  for I in $(echo "$L" | grep -o "opened=[^ ]*" | cut -c8- | tr '|' '
' | cut -d@ -f1 | sort -u); do
    case "$ARGIDS" in *" $I "*) continue;; esac
    grep -q "^$I " "$WF" && { echo "$(date +%T) $I (wanted): window opened during the look"; rec $I window "window opened during the look round (not the stop's own target)"; DONE="$DONE $I"; sed -i "/^$I /d" "$WF"; }
  done
  for E in $(echo "$L" | grep -o "seen=[^ ]*" | cut -c6- | tr '|' '
'); do
    I=${E%%:*}; BRG=$(echo "$E" | cut -d: -f2 | cut -d. -f1)
    case "$ARGIDS" in *" $I "*) continue;; esac
    W=$(grep "^$I " "$WF" | head -1); [ -z "$W" ] && continue
    read -r _wi WX WY _wn <<< "$W"
    # >>> talk3
    if ap_mm "$I" "$WX" "$WY" "$BRG"; then echo "$(date +%T) $I (wanted, seen at bearing $BRG): ${T:0:170}"; else
    T=$(bash hand_1126/h.sh talk $I $WX $WY 14 45 $BRG); echo "$(date +%T) $I (wanted, seen at bearing $BRG): ${T:0:170}"
    fi
    # <<< talk3
    mmblind "$T"
    case "$T" in
      *result=window*) rec $I window "seen by a look round at bearing $BRG, interact2 by sight"; DONE="$DONE $I"; sed -i "/^$I /d" "$WF";;
      *result=silent*how=hardkey*) rec $I silent "seen by a look round, hard target silent"; DONE="$DONE $I"; sed -i "/^$I /d" "$WF";;
    esac
  done
fi
for A in "$@"; do
  IFS=: read -r I AX AY <<< "$A"
  if openedid "$I" "$L"; then echo "$(date +%T) $I: window opened during the look"; rec $I window "window opened during the look round"; DONE="$DONE $I"; continue; fi
  FACE=$(echo "$L" | grep -o "seen=[^ ]*" | tr '|=' '\n\n' | grep "^$I:" | head -1 | cut -d: -f2 | cut -d. -f1)
  # >>> talk3
  if ap_mm "$I" "$AX" "$AY" "$FACE"; then echo "$(date +%T) $I: ${T:0:190}"; else
  T=$(bash hand_1126/h.sh talk $I $AX $AY 10 28 $FACE); echo "$(date +%T) $I: ${T:0:190}"
  fi
  # <<< talk3
  mmblind "$T"
  case "$T" in
    *result=window*) rec $I window "interact2 by sight; ${T:0:60}"; DONE="$DONE $I";;
    *result=silent*how=hardkey*) rec $I silent "hard target silent; ${T:0:60}"; DONE="$DONE $I";;
  esac
done
echo "$(date +%T) MMGO reached:${DONE:- none} of $# ; $(bash hand_1126/h.sh hud)"
