#!/bin/bash
# chase_launch.sh - (2026-11-27, chase round 2, wowhelper_dev/chase2, written offline, NEVER RUN LIVE) the menu entry
# point for ANY walking NPC: hand_1126/chase.sh <id> from where the menu's go left the character (the hand_routes.tsv
# row's start point), then the ROUTE_TALK_END line the menu's --hand-round reads. Replaces the per-NPC copies of
# routes/chase_4982.sh (routes/chase_<id>.sh become two-line stubs that exec this file with their id, because the
# menu runs a row's script without arguments). SENDS KEYS (through hand_1126/chase.sh).
# usage: bash hand_1126/chase_launch.sh <npc_id>      (digits only)
# Output: chase.sh's lines (its 'npc <id>: interact2 result=<word>' line is the verdict the menu records), then
#   ROUTE_TALK_END code=<n> why=<word> pos=<x,y>      (the contract of hand_1126/route_talk.sh)
# chase.sh code -> ROUTE_TALK_END code (the menu's --hand-round goes on after 0 / 1 when the end is within 6 yd of
# the start):
#   0 reached -> 0 | 1 met, not answered -> 1 | 6 not met -> 1 | 7 questonly -> 1 (nothing sent, still at the start)
#   | 4 with why stall / walk_offroute / walk_toofar / walk_timeout / offplan and back=ok -> 1 (the chase ended
#   early but the character is back on the start point; round 2 adds the walk words and offplan) |
#   2 why=notstart -> 6 | 2 other -> 2 | 3 -> 3 | 4 other -> 4 | 5 -> 5 | 7 nopos -> 7 | 8 -> 8 | other -> 9
# ROUTE_TALK_END why stays one word of [A-Za-z_] (navmenu RX_RT_END); code 0 maps to 'done'.
# The menu records the NPC itself (action hand_route): CHASE_RECORD=0.
# CHASE_ROOT (as hand_1126/chase.sh): the wowhelper folder; only the offline tests set it (a scratch tree).
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
CDPATH= cd "${CHASE_ROOT:-$AT}" || exit 9
end() { echo "ROUTE_TALK_END code=$1 why=$2 pos=${3:-unknown}"; exit $1; }
ID=${1:-}
case "$ID" in ''|*[!0-9]*) echo "usage: chase_launch.sh <npc_id>"; end 9 usage;; esac
[ $# -eq 1 ] || { echo "usage: chase_launch.sh <npc_id>"; end 9 usage; }
[ -f hand_1126/chase.sh ] || { echo "npc $ID: interact2 result=noscript (hand_1126/chase.sh missing)"; end 9 usage; }
TMP=../logs/nav2/chase_launch_${ID}_$(date +%m%d_%H%M%S).out
CHASE_RECORD=0 bash hand_1126/chase.sh "$ID" 2>&1 | tee "$TMP"
RC=${PIPESTATUS[0]}
L=$(grep -a "^CHASE_END " "$TMP" | tail -n 1)
f() { echo "$L" | tr ' ' '\n' | grep -a -m 1 "^$1=" | cut -d= -f2-; }
C=$(f code); W=$(f why); P=$(f pos); BK=$(f back)
[ -z "$L" ] && { echo "npc $ID: interact2 result=noend (chase.sh exit $RC without a CHASE_END line)"; end 9 noend; }
case "$C" in
  0) end 0 done "$P";;
  1|6) end 1 "${W:-missed}" "$P";;
  7) if [ "$W" = questonly ]; then end 1 questonly "$P"; else end 7 nopos "$P"; fi;;
  4) case "$W" in
       stall|walk_offroute|walk_toofar|walk_timeout|offplan) if [ "$BK" = ok ]; then end 1 "$W" "$P"; fi;;
     esac
     end 4 "${W:-error}" "$P";;
  2) if [ "$W" = notstart ]; then end 6 notstart "$P"; else end 2 "${W:-noplan}" "$P"; fi;;
  3) end 3 stop "$P";;
  5) end 5 "${W:-notback}" "$P";;
  8) end 8 barwatch "$P";;
  *) end 9 "${W:-error}" "$P";;
esac
