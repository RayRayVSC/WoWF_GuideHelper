#!/bin/bash
# patrol_1721.sh - (2026-11-26, menu b5) menu entry point for npc 1721 (patrol); the b4 pm launcher regenerated:
# start = program go point 73.0561,62.1476 = cmangos waypoint 5 (1.51 yd from seed.tsv), 0.2 yd from where it was met on 2026-11-26
# the whole loop (24 waypoints, 347 yd, data/cmangos_classicdb/patrol_points.tsv) AGAINST its direction, 7 chunks of 2-4 points (longest 67 yd)
# v2 (menu b5): checks the start point first (within 3 yd of 73.0561,62.1476), prints one 'npc 1721: interact2 result=<word>'
# line in every case (window / silent when met: mmgo.sh wrote its own hand row as well; notmet; walkstopped; ...), walks
# BACK to the go point after a meeting (on along the loop when that is shorter, else the walked chunks in reverse; ROUTE_TALK_BACK=0 stays where it met him)
# and ends with the line 'ROUTE_TALK_END code=<n> why=<word> pos=<x,y>' and the exit codes of hand_1126/route_talk.sh:
#   0 met (and back) | 1 whole loop walked, not met (the loop ends on the go point) | 3 STOP file | 4 flags say
#   falling / swimming / dead | 5 not back (a patrol chunk or a walk back did not arrive) | 6 not at the start |
#   7 position unreadable. NEVER RUN YET. Sends keys to the game (through patrol_b5.sh, mmgo.sh, h.sh).
# menu b5 review: walks the loop with hand_1126/patrol_b5.sh (patrol.sh plus a stop file check before every chunk
# and mmgo.sh's exit 3 / 4 honoured: ends with code 3 / 4); the stop files are data/nav/STOP and
# data/npcmenu/ROUND_STOP (also checked before every walk back chunk)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
. ./navhome.sh && nh_hand || { echo "ROUTE_TALK_END code=9 why=usage pos=unknown"; exit 9; }
# (menu b5b) BARWATCH_STOP + wait for barwatch.exe before the patrol (end 8 barwatch; the file stays in place), and
# one retry of a walk that printed no result word (twice empty: end 2 noexec); see hand_1126/bw_guard.sh
. hand_1126/bw_guard.sh || exit 9
# (2026-11-26, main session) TRIMMED to the first three chunks (the plaza part, 73.06,62.15 -> 76.08,59.15) and
# LOOP=0 (always walks back the chunks it walked, in reverse). Reason: chunk 4 of the full loop passes 26.7 yd from
# 74.26,59.17, inside the 27 yd keep-away area the account owner ordered (2026-11-15). The patroller stands 150 s at
# 76.47,63.65 and at 76.65,60.47, both inside these three chunks. The full lists are kept in patrol_1721.sh.before_trim
# in wowhelper_dev/menu_b5/hand_1126/routes/.
ID=1721; START=73.0561,62.1476; LOOP=0
CH=("73.9332,62.5171 75.1535,63.0161 75.8452,63.8069" "76.4663,63.6532 75.7562,62.9212 75.7448,62.2849 76.0488,60.6507" "76.6483,60.4745 76.3283,60.1957 76.3769,59.6898 76.0826,59.1459")
BK=("75.1535,63.0161 73.9332,62.5171 73.0561,62.1476" "75.7448,62.2849 75.7562,62.9212 76.4663,63.6532 75.8452,63.8069" "76.3769,59.6898 76.3283,60.1957 76.6483,60.4745 76.0488,60.6507")
end() { echo "ROUTE_TALK_END code=$1 why=$2 pos=${3:-unknown}"; exit $1; }
stopf() { for S in data/nav/STOP data/npcmenu/ROUND_STOP; do [ -f "$S" ] && { echo "$S"; return 0; }; done; return 1; }
hudpos() { echo "$1" | grep -a -o "pos=[0-9.,]*" | head -1 | cut -c5- | cut -d, -f1,2; }
yd() { awk -v a="$1" -v b="$2" 'BEGIN{split(a,p,",");split(b,q,",");dx=(p[1]-q[1])*17.7;dy=(p[2]-q[2])*11.8;printf "%.1f", sqrt(dx*dx+dy*dy)}'; }
flagsbad() { case "$1" in *flags1=0x*) F=$(echo "$1" | grep -a -o "flags1=0x[0-9a-f]*" | head -1 | cut -c8-); [ $(( F & 0x3a0 )) -ne 0 ];; *) return 1;; esac; }
if SF=$(stopf); then echo "npc $ID: interact2 result=stopfile ($SF present, nothing walked)"; end 3 stop; fi
H=$(bash hand_1126/h.sh hud); echo "$(date +%T) hud: $H"; P=$(hudpos "$H")
if [ -z "$P" ]; then echo "npc $ID: interact2 result=nopos (hud gave no position)"; end 7 nopos; fi
if flagsbad "$H"; then echo "npc $ID: interact2 result=flags (falling / swimming / dead)"; end 4 flags "$P"; fi
D=$(yd "$P" "$START")
if awk -v d="$D" -v m="${RT_START_YD:-3}" 'BEGIN{exit !(d>m)}'; then
  echo "$(date +%T) PATROL not at the start: the character stands $D yd from the go point $START (limit ${RT_START_YD:-3} yd); nothing walked"
  echo "npc $ID: interact2 result=notstart ($D yd from $START)"; end 6 notstart "$P"; fi
if ! bw_guard; then echo "npc $ID: interact2 result=barwatch (barwatch.exe did not end within ${BW_WAIT_S:-15} s, nothing walked)"; end 8 barwatch "$P"; fi
TMP=../logs/nav2/patrol_${ID}_$(date +%m%d_%H%M%S).out
bash hand_1126/patrol_b5.sh $ID "${CH[@]}" 2>&1 | tee "$TMP"
RC=${PIPESTATUS[0]}
lastpos() { P2=$(hudpos "$(bash hand_1126/h.sh hud)"); echo "${P2:-unknown}"; }
NOTMET=0
case $RC in
  0) ;;
  # (route_fixes B1 2d, 2026-11-26 night) not met: walk ALL the chunks back to the go point (BK in reverse), then
  # end 1 missed there; before, it ended 1 missed at the end of chunk 3 (76.0826,59.1459), 64 yd from the go point,
  # and the round stopped on its 6 yd end check
  1) echo "npc $ID: interact2 result=notmet (whole patrol loop walked, not met)"; NOTMET=1
     if [ "${ROUTE_TALK_BACK:-1}" = "0" ]; then end 1 missed "$(lastpos)"; fi;;
  2) echo "npc $ID: interact2 result=walkstopped (a patrol chunk did not arrive: look at the character)"; end 5 notback "$(lastpos)";;
  3) echo "npc $ID: interact2 result=stopfile (a stop file appeared during the patrol)"; end 3 stop "$(lastpos)";;
  4) echo "npc $ID: interact2 result=flags (falling / swimming / dead during the patrol)"; end 4 flags "$(lastpos)";;
  6) echo "npc $ID: interact2 result=noexec (a patrol chunk printed no result word twice: the executor did not run)"; end 2 noexec "$(lastpos)";;
  8) echo "npc $ID: interact2 result=barwatch (barwatch.exe did not end during the patrol)"; end 8 barwatch "$(lastpos)";;
  *) echo "npc $ID: interact2 result=patrolerror (patrol_b5.sh exit $RC)"; end 5 notback "$(lastpos)";;
esac
N=${#CH[@]}
if [ "$NOTMET" = 1 ]; then
  K=$N
else
K=$(grep -a -o "PATROL npc=$ID result=reached chunk=[0-9]*" "$TMP" | tail -n 1 | sed 's/.*chunk=//')
W=$(grep -a -E "(^| )$ID: .*result=(window|silent)" "$TMP" | tail -n 1 | grep -a -o -E "result=(window|silent)" | head -1 | cut -c8-)
echo "npc $ID: interact2 result=${W:-window} (patrol met after chunk ${K:-?}; mmgo.sh recorded its own hand row)"
if [ "${ROUTE_TALK_BACK:-1}" = "0" ] || [ -z "$K" ]; then end 0 done "$(lastpos)"; fi
fi
if [ "$NOTMET" = 0 ] && [ "$LOOP" = 1 ] && [ $((N-K)) -lt $K ]; then
  echo "$(date +%T) PATROL back: on along the loop, chunks $((K+1))..$N"
  for ((j=K; j<N; j++)); do
    stopf >/dev/null && end 3 stop "$(lastpos)"
    hstep walk ${CH[$j]}; HR=$?; R=$HOUT; echo "$(date +%T) back chunk $((j+1)): $(echo "$R" | cut -c1-90)"
    case $HR in 8) end 8 barwatch "$(lastpos)";; 2) end 5 noexec "$(lastpos)";; esac
    case "$R" in *result=arrived*) ;; *) echo "$(date +%T) PATROL not back: chunk $((j+1)) did not arrive"; end 5 notback "$(lastpos)";; esac
  done
else
  echo "$(date +%T) PATROL back: the chunks walked so far in reverse, $K..1"
  for ((j=K-1; j>=0; j--)); do
    stopf >/dev/null && end 3 stop "$(lastpos)"
    hstep walk ${BK[$j]}; HR=$?; R=$HOUT; echo "$(date +%T) back chunk $((j+1)): $(echo "$R" | cut -c1-90)"
    case $HR in 8) end 8 barwatch "$(lastpos)";; 2) end 5 noexec "$(lastpos)";; esac
    case "$R" in *result=arrived*) ;; *) echo "$(date +%T) PATROL not back: back chunk $((j+1)) did not arrive"; end 5 notback "$(lastpos)";; esac
  done
fi
P=$(lastpos); echo "$(date +%T) PATROL back at $P ($(yd "$P" "$START") yd from the go point $START)"
if [ "$NOTMET" = 1 ]; then end 1 missed "$P"; fi
end 0 done "$P"
