#!/bin/bash
# patrol_b5.sh - (2026-11-26, menu b5 review, written offline, NEVER RUN YET) hand_1126/patrol.sh (main session 14:35)
# with stop checks, for the menu's patrol launchers (routes/patrol_<id>.sh). Meets a patrolling NPC by walking its own
# waypoint path AGAINST its direction; after every chunk: look; any NPC of data/npcmenu/wanted_1126.txt that is seen
# gets talked to (mmgo.sh NOWALK=1). SENDS KEYS TO THE GAME (through h.sh and mmgo.sh).
# What differs from patrol.sh: before EVERY chunk the stop files data/nav/STOP and data/npcmenu/ROUND_STOP are checked
# (exit 3), and mmgo.sh's own exit codes are no longer ignored (3 = its STOP check, 4 = flags say falling / swimming /
# dead; any other non-zero exit stops too, as 5).
# (menu b5b) before the first chunk BARWATCH_STOP is created and barwatch.exe must be gone within 15 s (exit 8; the
# file stays); a chunk walk that printed no "result=" word did not run: one retry after 3 s, twice empty = exit 6
# (hand_1126/bw_guard.sh).
# usage: bash hand_1126/patrol_b5.sh <npc id> "<x,y> <x,y> ..." ["<x,y> ..." ...]     one quoted string per chunk
# exit: 0 the wanted NPC was reached | 1 all chunks walked without meeting it | 2 a chunk did not arrive (look at once,
#       never chain on) | 3 a stop file | 4 flags (mmgo.sh exit 4) | 5 mmgo.sh failed otherwise | 6 noexec (a chunk
#       printed no result word twice) | 8 barwatch (barwatch.exe did not end)
# Every exit prints one line 'PATROL npc=<id> result=<word> chunk=<k>'.
# (callers_x25, 2026-11-27) exit 4 also for result=blindgap (executor round 25: a chunk walk or mmgo.sh ended
# blindgap, or the latch file logs/nav2/nav_blind.flag exists): nothing more is sent.
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
CDPATH= cd "$AT" || exit 9
. ./navhome.sh && nh_hand || exit 9
. hand_1126/bw_guard.sh || exit 9
N=$1; shift
K=0
stopf() { for S in data/nav/STOP data/npcmenu/ROUND_STOP; do [ -f "$S" ] && { echo "$S"; return 0; }; done; return 1; }
if [ -f ../logs/nav2/nav_blind.flag ]; then echo "PATROL npc=$N result=blindgap chunk=1 (logs/nav2/nav_blind.flag exists: nothing walked; look at the character, then delete it)"; exit 4; fi
if ! bw_guard; then echo "PATROL npc=$N result=barwatch chunk=1 (barwatch.exe did not end, nothing walked)"; exit 8; fi
for C in "$@"; do
  K=$((K+1))
  if SF=$(stopf); then echo "PATROL npc=$N result=stopfile chunk=$K ($SF present before the chunk)"; exit 3; fi
  hstep walk $C; HR=$?
  R=$HOUT
  echo "$(date +%T) chunk $K: $(echo "$R" | cut -c1-90)"
  case $HR in
    8) echo "PATROL npc=$N result=barwatch chunk=$K (barwatch.exe did not end before the retry)"; exit 8;;
    2) echo "PATROL npc=$N result=noexec chunk=$K (the chunk printed no result word twice)"; exit 6;;
  esac
  case "$R" in *result=blindgap*) echo "PATROL npc=$N result=blindgap chunk=$K (the chunk walk ended blindgap: nothing more sent; look at the character, then delete logs/nav2/nav_blind.flag)"; exit 4;; esac
  case "$R" in *result=arrived*) ;; *) echo "PATROL npc=$N result=walk_stopped chunk=$K"; exit 2;; esac
  L=${C##* }
  M=$(NOWALK=1 bash hand_1126/mmgo.sh $N:${L%,*}:${L#*,} 2>&1)
  MRC=$?
  echo "$M" | grep -a "look:\|result=\|hand-record\|MMGO\|STOP\|flags" | cut -c1-230
  case "$M" in *blindgap*) echo "PATROL npc=$N result=blindgap chunk=$K (mmgo.sh ended blindgap: nothing more sent; look at the character, then delete logs/nav2/nav_blind.flag)"; exit 4;; esac
  if echo "$M" | grep -a "MMGO reached:" | grep -q -w "$N"; then echo "PATROL npc=$N result=reached chunk=$K"; exit 0; fi
  case $MRC in
    0) ;;
    3) echo "PATROL npc=$N result=stopfile chunk=$K (mmgo.sh found the STOP file)"; exit 3;;
    4) echo "PATROL npc=$N result=flags chunk=$K (mmgo.sh: falling / swimming / dead)"; exit 4;;
    *) echo "PATROL npc=$N result=mmgo_failed chunk=$K (mmgo.sh exit $MRC)"; exit 5;;
  esac
done
echo "PATROL npc=$N result=not_met chunks=$K"
exit 1
