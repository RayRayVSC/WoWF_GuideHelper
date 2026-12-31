#!/bin/bash
# patrol.sh - (2026-11-26, main session) meet a patrolling NPC by walking its own waypoint path AGAINST its
# direction (waypoints from data/cmangos_classicdb/patrol_points.tsv: straight segments an NPC walks are free of
# obstacles). After every chunk: look; any NPC of data/npcmenu/wanted_1126.txt that is seen gets talked to (mmgo.sh).
# usage: bash hand_1126/patrol.sh <npc id> "<x,y> <x,y> ..." ["<x,y> ..." ...]     one quoted string per chunk
# stops: the wanted NPC was reached (exit 0) | a chunk did not arrive (exit 2: look at once, never chain on) |
#        all chunks walked without meeting it (exit 1)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
CDPATH= cd "$AT" || exit 9
. ./navhome.sh && nh_hand || exit 9
N=$1; shift
K=0
for C in "$@"; do
  K=$((K+1))
  R=$(bash hand_1126/h.sh walk $C)
  echo "$(date +%T) chunk $K: $(echo "$R" | cut -c1-90)"
  case "$R" in *result=arrived*) ;; *) echo "PATROL npc=$N result=walk_stopped chunk=$K"; exit 2;; esac
  L=${C##* }
  M=$(NOWALK=1 bash hand_1126/mmgo.sh $N:${L%,*}:${L#*,} 2>&1)
  echo "$M" | grep -a "look:\|result=\|hand-record\|MMGO" | cut -c1-230
  if echo "$M" | grep -a "MMGO reached:" | grep -q -w "$N"; then echo "PATROL npc=$N result=reached chunk=$K"; exit 0; fi
done
echo "PATROL npc=$N result=not_met chunks=$K"
exit 1
