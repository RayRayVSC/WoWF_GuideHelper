#!/bin/bash
# clickpick.sh - (talk3, 2026-11-27; run live 05:39 on 4959; clickpick2 codes 5 / 6 added) the click pick as a tool: with the character
# standing within 4.5 yd of the NPC, make it the hard target by left clicks on its body and talk to it on the hard
# target (hand_1126/clickpick_lib.sh; the method and every guard are described there). It never moves the character.
# SENDS INPUT TO THE GAME (turns, left clicks, the interact key inside interact2).
# usage (from anywhere): bash hand_1126/clickpick.sh <npc_id> <npc_x> <npc_y> [--end] [--start <x,y>:<yd>]
#   --end            print the end line "ROUTE_TALK_END code=<n> why=<word> pos=<x,y|unknown>" (menu launchers)
#   --start x,y:yd   refuse (code 6, nothing sent) when the character stands more than yd from x,y
# The switch of the lib is not asked: calling this tool is the explicit choice (CLICKPICK=0 is ignored here).
# Prints ONE verdict line "npc <id>: interact2 result=<word> ..." (parse_hand_output of navmenu.py): the filtered
# interact2 line with " src=clickpick clicks=<n>" when interact2 ran, else result=notpicked / stopfile / barwatch /
# notstart / nopos / clickpick_<why> with the reason in brackets.
# exit codes: 0 reached (window, or silent how=hardkey with target=<id> and soft=0) | 1 missed | 3 stop file |
#             4 safety stop (the owner or the game acted: moved, turned, edit box, flags) or a window left open
#             (why=window_open: the pick's code 5 = reached, its window did not close; code 6 = another window)
#             or (callers_x25) why=blindgap (executor round 25: a step without fresh frames, or its latch file) | 6 notstart |
#             7 nopos | 8 barwatch.exe did not end | 9 usage
# env: see hand_1126/clickpick_lib.sh; CLICKPICK_HOME (the wowhelper folder; tests use a fake tree)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
CDPATH= cd "${CLICKPICK_HOME:-$AT}" || exit 9
. ./navhome.sh && nh_hash || exit 9
. hand_1126/bw_guard.sh || exit 9
. hand_1126/clickpick_lib.sh || { echo "clickpick: hand_1126/clickpick_lib.sh missing"; exit 9; }
END=0; START=""
ID=$1; X=$2; Y=$3
endl() { [ $END = 1 ] && echo "ROUTE_TALK_END code=$1 why=$2 pos=${3:-unknown}"; exit $1; }
if [ $# -lt 3 ]; then echo "usage: clickpick.sh <npc_id> <npc_x> <npc_y> [--end] [--start x,y:yd]"; exit 9; fi
shift 3
while [ $# -gt 0 ]; do
  case "$1" in
    --end) END=1; shift;;
    --start) START=$2; shift 2;;
    *) echo "clickpick: unknown argument $1"; exit 9;;
  esac
done
case "$ID" in ''|*[!0-9]*) echo "clickpick: npc id must be a number: $ID"; endl 9 usage;; esac
case "$X,$Y" in *[!0-9.,]*|,*|*,) echo "clickpick: bad position $X,$Y"; endl 9 usage;; esac
nl() { echo "npc $ID: interact2 result=$1 ($2)"; }
CP_ID=$ID
cp_init || { nl clickpick_off "the click pick is not usable here (see the line above)"; endl 9 usage; }
rpos() { "$CP_X" $CP_LOGD "navchar:$NH_HASH;hud" 2>&1 | grep -a -m 1 "hud result=ok" | grep -a -o " pos=[0-9.]*,[0-9.]*" | head -n 1 | cut -d= -f2; }
echo "$(date +%T) clickpick.sh npc=$ID at $X,$Y${START:+ start=$START}"
if SF=$(cp_stopf); then nl stopfile "$SF present, nothing sent"; endl 3 stop "$(rpos)"; fi
P=$(rpos)
if [ -z "$P" ]; then nl nopos "the hud gave no position, nothing sent"; endl 7 nopos; fi
if [ -n "$START" ]; then
  SXY=${START%%:*}; SYD=${START##*:}
  D=$(awk -v a="$P" -v b="$SXY" 'BEGIN{split(a,p,",");split(b,q,",");dx=(p[1]-q[1])*17.7;dy=(p[2]-q[2])*11.8;printf "%.1f", sqrt(dx*dx+dy*dy)}')
  if awk -v d="$D" -v m="$SYD" 'BEGIN{exit !(d>m)}'; then nl notstart "$D yd from $SXY (limit $SYD yd), nothing sent"; endl 6 notstart "$P"; fi
fi
if ! bw_guard; then nl barwatch "barwatch.exe did not end within ${BW_WAIT_S:-15} s, nothing sent"; endl 8 barwatch "$P"; fi
clickpick_talk "$ID" "$X" "$Y"; RC=$?
case $RC in
  0) echo "npc $ID: interact2 $CP_LINE"; endl 0 done "$(rpos)";;
  1) if [ -n "$CP_LINE" ]; then echo "npc $ID: interact2 $CP_LINE"; else nl notpicked "why=${CP_WHY:-none} clicks=$CP_CLICKS"; fi
     endl 1 missed "$(rpos)";;
  3) nl stopfile "a stop file during the pick, clicks=$CP_CLICKS"; endl 3 stop "$(rpos)";;
  8) nl barwatch "barwatch.exe did not end during the pick"; endl 8 barwatch "$(rpos)";;
  5) echo "npc $ID: interact2 $CP_LINE"
     echo "$(date +%T) clickpick.sh: reached, but a window is still open (the NPC numbered ${CP_WIN%% *}, itype ${CP_WIN##* }; ${CP_WHY:-stuck}); nothing more sent"
     endl 4 window_open "$(rpos)";;
  6) nl clickpick_window_open "a window is still open: itype ${CP_WIN##* }, the NPC numbered ${CP_WIN%% *}; ${CP_WHY:-stuck}; nothing more sent, clicks=$CP_CLICKS"
     endl 4 window_open "$(rpos)";;
  *) if [ "$CP_WHY" = blindgap ]; then
       # (callers_x25, 2026-11-27) executor round 25: a step without fresh frames (or its latch file): own word
       nl blindgap "the click pick stopped: blindgap; nothing more sent; look at the character, then delete logs/nav2/nav_blind.flag, clicks=$CP_CLICKS"
       endl 4 blindgap "$(rpos)"
     fi
     nl "clickpick_${CP_WHY:-stop}" "safety stop, nothing more sent, clicks=$CP_CLICKS"; endl 4 flags "$(rpos)";;
esac
