#!/bin/bash
# mage_tower_exit.sh - (U99, 2026-12-07, written offline, NEVER RUN LIVE without authorization)
# Walk safely out of Wizard's Sanctum from Garion Wendell (211033)'s proven stand (48.9792,86.4952,
# INDOORS=1) to the street outside the Mage Tower levels zone (51.3464,86.8108), reusing only the
# proven routes of hand_1126/mage_tower/ (route_F -> exit portal -> mt_portal.py judge+settle ->
# the recorded continuous ramp to the street).
#
# Pre-checks before sending any key:
#   - bw_guard (barwatch.exe stopped)
#   - no STOP / ROUND_STOP / nav_blind.flag
#   - HUD readable, not falling / swimming / dead, INDOORS bit (0x400) set
#   - within MT_START_YD (default 3.0 yd) of 48.9792,86.4952
#
# Exit line: MAGE_EXIT_END code=<n> why=<word> pos=<x,y|unknown>
#   0 done       arrived within 4 yd of 51.3464,86.8108 outside levels zone
#   3 stop       STOP or ROUND_STOP present
#   4 flags      bad flags1 or blindgap / nav_blind.flag
#   5 notback    walk or portal check failed mid-exit (nothing more sent)
#   6 notstart   not indoors or not within MT_START_YD of 48.9792,86.4952 (nothing sent)
#   7 nopos      HUD gave no position
#   8 barwatch   barwatch.exe did not stop
#   9 usage      missing files or folder
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
ROOT=${MT_ROOT:-$AT}
CDPATH= cd "$ROOT" && . ./navhome.sh && nh_hash || { echo "MAGE_EXIT_END code=9 why=usage pos=unknown"; exit 9; }
R=$(pwd -W 2>/dev/null || pwd)/hand_1126/mage_tower
EXE=${MT_EXE:-$(python -B -c "import json;print(json.load(open('data/nav/config.json',encoding='utf-8-sig'))['exe'])")}
LG=${MT_LOGDIR:-$NH_MIXED/logs/nav2}
B="anychar;navchar:$NH_HASH"
P="$(python -B -c "import json;print(';'.join(json.load(open('data/nav/config.json',encoding='utf-8-sig'))['prefix_steps']))");navset:combatrun:1;navset:fallms:1000"
GARION_X=48.9792; GARION_Y=86.4952
EXIT_X=51.3464; EXIT_Y=86.8108
START_YD=${MT_START_YD:-3.0}
if [ -n "$MT_GUARD" ]; then . "$MT_GUARD" || exit 9; else . hand_1126/bw_guard.sh || exit 9; fi

end() { echo "MAGE_EXIT_END code=$1 why=$2 pos=${3:-unknown}"; exit $1; }
hudl() { ./$EXE "$LG" "$B;hud" 2>&1; }
pos_of() { echo "$1" | grep -a -o "pos=[0-9.,]*" | head -1 | cut -c5- | cut -d, -f1,2; }
pos() { pos_of "$(hudl)"; }
flags_of() { echo "$1" | grep -a -o "flags1=0x[0-9a-fA-F]*" | head -1 | cut -c8-; }
near_xy() {
  python -B -c "import sys,math;x,y=[float(v) for v in sys.argv[1].split(',')];print(1 if math.hypot((x-float(sys.argv[2]))*17.374999,(y-float(sys.argv[3]))*11.583333)<=float(sys.argv[4]) else 0)" "$1" "$2" "$3" "$4" 2>/dev/null
}
stopf() { for S in data/nav/STOP data/npcmenu/ROUND_STOP; do [ -f "$S" ] && { echo "$S"; return 0; }; done; return 1; }
blindf() { [ -f "$LG/nav_blind.flag" ] || [ -f "../logs/nav2/nav_blind.flag" ]; }
check() {
  if SF=$(stopf); then echo "$(date +%T) mage_exit: stop file $SF present"; end 3 stop "$(pos)"; fi
  if blindf; then echo "$(date +%T) mage_exit: nav_blind.flag present"; end 4 blindgap "$(pos)"; fi
  H=$(hudl)
  F=$(flags_of "$H")
  if [ -n "$F" ] && [ $(( F & 0x3a0 )) -ne 0 ]; then
    echo "$(date +%T) mage_exit: flags say falling/swimming/dead ($F)"; end 4 flags "$(pos_of "$H")"
  fi
}

portal() {
  local CSV J S
  CSV=$(echo "$1" | grep -a -o "log=[^ ]*\.csv" | head -1 | cut -c5- | tr '\\' '/')
  [ -n "$CSV" ] || { echo "$(date +%T) mage_exit: portal: no csv in walk2 line"; return 2; }
  J=$(python -B hand_1126/mt_portal.py judge --csv "$CSV" --dest "$2,$3")
  echo "$(date +%T) mage_exit: portal judge: $J"
  case "$J" in
    *verdict=nojump*) return 1;;
    *verdict=jumped*) ;;
    *) return 2;;
  esac
  if [ "${MT_SKIP_SETTLE:-0}" = "1" ]; then return 0; fi
  S=$(python -B hand_1126/mt_portal.py settle --exe "./$EXE" --logs "$LG" --steps "$B;hud" --dest "$2,$3")
  echo "$(date +%T) mage_exit: portal settle: $S"
  case "$S" in *verdict=settled*) return 0;; *) return 2;; esac
}

walk() {
  local RF=$1 TO=${2:-60} PX=${3:-} PY=${4:-} W PR WALK_EXE=$EXE
  if [ -n "$PX" ]; then WALK_EXE=$PORTAL_EXE; fi
  check
  W=$(./"$WALK_EXE" "$LG" "$P;walk2:$R/$RF:$TO" 2>&1 | grep -a "walk2 result=" | tail -1)
  if [ -z "$W" ]; then
    if [ -n "$PX" ]; then end 5 portal_unconfirmed "$(pos)"; fi
    echo "$(date +%T) mage_exit: $RF: no walk2 result line; retry in ${BW_RETRY_S:-3}s"
    sleep ${BW_RETRY_S:-3}
    bw_guard || { echo "$(date +%T) mage_exit: barwatch.exe did not end"; end 8 barwatch "$(pos)"; }
    check
    W=$(./"$WALK_EXE" "$LG" "$P;walk2:$R/$RF:$TO" 2>&1 | grep -a "walk2 result=" | tail -1)
    [ -n "$W" ] || { echo "$(date +%T) mage_exit: $RF: no walk2 result twice"; end 5 noexec "$(pos)"; }
  fi
  echo "$(date +%T) mage_exit: $RF: $W"
  case "$W" in *result=blindgap*) echo "$(date +%T) mage_exit: blindgap"; end 4 blindgap "$(pos)";; esac
  if [ -n "$PX" ]; then
    case "$W" in *"walk2 result=portal_landed "*) ;; *) end 5 portal_unconfirmed "$(pos)";; esac
    portal "$W" "$PX" "$PY"; PR=$?
    case $PR in
      0) echo "$(date +%T) mage_exit: $RF: through exit portal (settled near $PX,$PY)"; return 0;;
      1) echo "$(date +%T) mage_exit: $RF: exit portal did not fire"; end 5 notback "$(pos)";;
      *) echo "$(date +%T) mage_exit: $RF: portal check failed ($PR)"; end 5 portal_back "$(pos)";;
    esac
  fi
  case "$W" in
    *result=arrived*) return 0;;
    *) echo "$(date +%T) mage_exit: $RF did not arrive"; end 5 notback "$(pos)";;
  esac
}

for F in route_F_garion_to_exit_portal.txt route_G_ramp_to_street.txt; do
  [ -f "$R/$F" ] || { echo "mage_exit: missing route $R/$F"; end 9 usage; }
done
PORTAL_EXE=${MT_PORTAL_EXE:-$MT_EXE}
[ -n "$PORTAL_EXE" ] || { nh_exe nav_portal_1211.exe && PORTAL_EXE=$NH_EXE; } || end 9 usage
bw_guard || { echo "$(date +%T) mage_exit: barwatch.exe did not end"; end 8 barwatch; }
if SF=$(stopf); then echo "$(date +%T) mage_exit: stop file $SF present"; end 3 stop; fi
if blindf; then echo "$(date +%T) mage_exit: nav_blind.flag present"; end 4 blindgap; fi

H0=$(hudl)
P0=$(pos_of "$H0")
[ -n "$P0" ] || { echo "$(date +%T) mage_exit: hud gave no position"; end 7 nopos; }
F0=$(flags_of "$H0")
if [ -n "$F0" ] && [ $(( F0 & 0x3a0 )) -ne 0 ]; then
  echo "$(date +%T) mage_exit: flags say falling/swimming/dead ($F0)"; end 4 flags "$P0"
fi
if [ -z "$F0" ] || [ $(( F0 & 0x400 )) -eq 0 ]; then
  echo "$(date +%T) mage_exit: character is not indoors (flags1=${F0:-missing}) at $P0; nothing sent"
  end 6 notstart "$P0"
fi
if [ "$(near_xy "$P0" "$GARION_X" "$GARION_Y" "$START_YD")" != "1" ]; then
  echo "$(date +%T) mage_exit: character at $P0 is more than $START_YD yd from Garion stand $GARION_X,$GARION_Y; nothing sent"
  end 6 notstart "$P0"
fi

echo "$(date +%T) mage_exit: starting proven Sanctum exit from $P0 -> $EXIT_X,$EXIT_Y"
walk route_F_garion_to_exit_portal.txt 25 48.95 87.90
walk route_G_ramp_to_street.txt 60

PE=$(pos)
[ -n "$PE" ] || end 7 nopos
if [ "$(near_xy "$PE" "$EXIT_X" "$EXIT_Y" 4.0)" != "1" ]; then
  echo "$(date +%T) mage_exit: ended at $PE, not within 4 yd of $EXIT_X,$EXIT_Y"
  end 5 notback "$PE"
fi
echo "$(date +%T) mage_exit: arrived outside Mage Tower at $PE"
end 0 done "$PE"
