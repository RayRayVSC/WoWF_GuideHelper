#!/bin/bash
# patrol_2198.sh - (2026-11-26, menu b5) menu entry point for npc 2198 (patrol); the b4 pm launcher regenerated:
# start = program go point 53.6528,78.8302 = cmangos waypoint 4 (0.54 yd from seed.tsv), 0.1 yd from where it was met on 2026-11-26
# the whole loop (85 waypoints, 2209 yd, data/cmangos_classicdb/patrol_points.tsv) AGAINST its direction, 45 chunks of 1-3 waypoints (longest 66.5 yd incl. the approach; waypoint 55 repeats 54 and is left out)
# 2026-11-26 routes_pm_check: the five chunks over 70 yd (5, 13, 21, 24, 26; 72-85 yd) were split into one-waypoint chunks
# v2 (menu b5): checks the start point first (within 3 yd of 53.6528,78.8302), prints one 'npc 2198: interact2 result=<word>'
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
ID=2198; START=53.6528,78.8302; LOOP=1
CH=("55.7602,76.3275 55.3551,75.5436" "56.2839,74.1545 57.5502,73.3681" "59.0069,72.3986 60.1257,71.6725 60.4280,72.3338" "61.2515,73.9784 63.1188,71.9384" "65.2792,69.0774" "64.0986,66.9312" "66.0645,64.0685 66.9073,64.9275" "68.2525,63.2268 69.1237,62.1252" "69.6985,62.7157 71.8412,60.3062" "72.8396,61.7540 74.2899,62.7649" "75.3057,61.4104 76.2361,60.2233" "76.2031,59.0337 74.8122,56.6173" "73.5931,55.0374 72.6293,55.1030" "71.6939,56.2072" "69.9575,52.7678" "71.4517,50.6414 72.3505,49.1643" "72.1303,47.6708 71.1086,46.4984" "69.6981,48.1007 68.7200,49.0823" "67.7474,50.1019 66.4252,51.1266" "64.7427,50.4904 63.7301,48.6196" "62.7950,46.6547 61.7434,44.3859" "60.5029,45.6437 59.5046,46.8317" "60.3933,48.8458" "57.8926,51.8259" "56.6923,50.3712 55.5227,51.3416" "55.3941,53.0207 56.9018,55.7522" "55.1919,57.6938" "53.7494,55.0780" "51.2674,56.2383 50.8757,56.6673" "48.6574,59.3591" "49.6836,61.6486" "48.6445,62.9289 47.8096,64.1945" "47.8457,66.2276 46.8679,67.5778" "45.4854,69.3148 44.2068,70.8645" "45.2182,72.8285 45.5337,74.3566" "46.3900,76.7419 46.4827,77.8970" "45.3857,78.9140 44.1901,80.3376" "44.1366,81.0662 44.1089,82.0443 43.9215,84.6507" "43.8925,85.7160 44.1989,87.0783" "45.0427,87.6774 45.9738,87.9753 47.3132,87.0472" "48.7261,84.6023 49.7393,84.6636" "50.5122,85.0961 51.1646,86.5879" "52.5890,85.9620 53.6181,85.4328" "54.0357,84.7871 54.6308,83.7157 54.7702,81.8673" "54.6855,81.0386 53.6528,78.8302")
BK=("55.7602,76.3275 53.6528,78.8302" "56.2839,74.1545 55.3551,75.5436" "60.1257,71.6725 59.0069,72.3986 57.5502,73.3681" "61.2515,73.9784 60.4280,72.3338" "63.1188,71.9384" "65.2792,69.0774" "66.0645,64.0685 64.0986,66.9312" "68.2525,63.2268 66.9073,64.9275" "69.6985,62.7157 69.1237,62.1252" "72.8396,61.7540 71.8412,60.3062" "75.3057,61.4104 74.2899,62.7649" "76.2031,59.0337 76.2361,60.2233" "73.5931,55.0374 74.8122,56.6173" "72.6293,55.1030" "71.6939,56.2072" "71.4517,50.6414 69.9575,52.7678" "72.1303,47.6708 72.3505,49.1643" "69.6981,48.1007 71.1086,46.4984" "67.7474,50.1019 68.7200,49.0823" "64.7427,50.4904 66.4252,51.1266" "62.7950,46.6547 63.7301,48.6196" "60.5029,45.6437 61.7434,44.3859" "59.5046,46.8317" "60.3933,48.8458" "56.6923,50.3712 57.8926,51.8259" "55.3941,53.0207 55.5227,51.3416" "56.9018,55.7522" "55.1919,57.6938" "51.2674,56.2383 53.7494,55.0780" "50.8757,56.6673" "48.6574,59.3591" "48.6445,62.9289 49.6836,61.6486" "47.8457,66.2276 47.8096,64.1945" "45.4854,69.3148 46.8679,67.5778" "45.2182,72.8285 44.2068,70.8645" "46.3900,76.7419 45.5337,74.3566" "45.3857,78.9140 46.4827,77.8970" "44.1089,82.0443 44.1366,81.0662 44.1901,80.3376" "43.8925,85.7160 43.9215,84.6507" "45.9738,87.9753 45.0427,87.6774 44.1989,87.0783" "48.7261,84.6023 47.3132,87.0472" "50.5122,85.0961 49.7393,84.6636" "52.5890,85.9620 51.1646,86.5879" "54.6308,83.7157 54.0357,84.7871 53.6181,85.4328" "54.6855,81.0386 54.7702,81.8673")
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
case $RC in
  0) ;;
  1) echo "npc $ID: interact2 result=notmet (whole patrol loop walked, not met)"; end 1 missed "$(lastpos)";;
  2) echo "npc $ID: interact2 result=walkstopped (a patrol chunk did not arrive: look at the character)"; end 5 notback "$(lastpos)";;
  3) echo "npc $ID: interact2 result=stopfile (a stop file appeared during the patrol)"; end 3 stop "$(lastpos)";;
  4) echo "npc $ID: interact2 result=flags (falling / swimming / dead during the patrol)"; end 4 flags "$(lastpos)";;
  6) echo "npc $ID: interact2 result=noexec (a patrol chunk printed no result word twice: the executor did not run)"; end 2 noexec "$(lastpos)";;
  8) echo "npc $ID: interact2 result=barwatch (barwatch.exe did not end during the patrol)"; end 8 barwatch "$(lastpos)";;
  *) echo "npc $ID: interact2 result=patrolerror (patrol_b5.sh exit $RC)"; end 5 notback "$(lastpos)";;
esac
K=$(grep -a -o "PATROL npc=$ID result=reached chunk=[0-9]*" "$TMP" | tail -n 1 | sed 's/.*chunk=//')
W=$(grep -a -E "(^| )$ID: .*result=(window|silent)" "$TMP" | tail -n 1 | grep -a -o -E "result=(window|silent)" | head -1 | cut -c8-)
echo "npc $ID: interact2 result=${W:-window} (patrol met after chunk ${K:-?}; mmgo.sh recorded its own hand row)"
if [ "${ROUTE_TALK_BACK:-1}" = "0" ] || [ -z "$K" ]; then end 0 done "$(lastpos)"; fi
N=${#CH[@]}
if [ "$LOOP" = 1 ] && [ $((N-K)) -lt $K ]; then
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
end 0 done "$P"
