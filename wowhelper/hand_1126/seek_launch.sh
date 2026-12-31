#!/bin/bash
# seek_launch.sh - (2026-11-27, walkers3, wowhelper_dev/walkers3, written offline, NEVER RUN LIVE) the menu entry
# point of a hand_routes.tsv row for a WALKING NPC through hand_1126/seek.sh (the twin of hand_1126/chase_launch.sh).
# seek.sh walks the NPC's loop in chunks against his direction and LOOKS after each chunk; it reached 1721 and 3518
# from the menu's --seek-round on 2026-11-27 04:4x-05:0x, while chase.sh has not reached anyone from the menu.
# SENDS KEYS (through hand_1126/seek.sh).
# usage: bash hand_1126/seek_launch.sh <npc_id>      (digits only)
# Output: seek.sh's lines, then ONE verdict line and the end line (the contract of hand_1126/route_talk.sh):
#   npc <id>: interact2 result=<word> (seek code=<c> why=<w> back=<b> chunks=<n> secs=<n>[ how=<h>])
#   ROUTE_TALK_END code=<n> why=<word> pos=<x,y>
# The verdict word is seek's result (window / silent) when seek.sh reached the NPC (SEEK_END code 0 or 5, or its own
# "SEEK reached npc <id>:" line), else a word that says why (notmet, notback, the why of SEEK_END, blindgap, ...).
# SEEK_END -> ROUTE_TALK_END (the menu's --hand-round goes on only after 0 / 1, and only when the end position is
# within 6 yd of the row's start point; code 5 = notback: the menu tries its 3D way home, else it stops):
#   0 reached (back ok / skipped)                               -> 0 done
#   6 not met (loop_walked / line_waited / timelimit), back ok / skipped -> 1 <why>
#   4 stall / walk_offroute / walk_toofar / walk_timeout with back=ok   -> 1 <why>  (walked back to the start)
#   4 any other why (walk_<safety word>, look_<w>, talk_<w>, flags, noexec, leadin_<w>, ...) -> 4 <why>
#   5 notback_<w> with w = stall / offroute / toofar / timeout / noroute / noz / gap -> 5 notback_<w>
#   5 notback_<any other w> (moved, noexec, noresult, a gate word, water, fall, a safety word) -> 4 notback_<w>
#   2 notstart -> 6 notstart | 2 plan_<w> -> 2 plan_<w> | 3 -> 3 stop | 7 -> 7 nopos | 8 -> 8 barwatch | 9 -> 9
#   6 with back other than ok / skipped -> 5 notback (cannot happen with today's seek.sh; safe side)
#   no SEEK_END line -> 9 noend
#   BLINDGAP (executor round 25): the latch file ../logs/nav2/nav_blind.flag present before the start -> seek.sh is
#   not started, 'npc <id>: interact2 result=blindgap (...)', ROUTE_TALK_END code=4 why=blindgap; a why that
#   contains 'blindgap' (walk_blindgap, look_blindgap, talk_blindgap, notback_blindgap, ...) -> code 4 with that
#   why kept (the menu's blind_seen reads it and stops the round); the latch file present after seek.sh ended
#   while the why does not name it -> code 4 why=blindgap.
# ROUTE_TALK_END why stays one word of [A-Za-z_] (navmenu RX_RT_END).
# The menu records the NPC itself (action hand_route, from the verdict line): SEEK_RECORD=0, so seek.sh never calls
# navmenu.py --hand-record and the NPC is recorded exactly once.
# SEEK_ROOT (as hand_1126/seek.sh): the wowhelper folder; only the offline tests set it (a scratch tree).
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
CDPATH= cd "${SEEK_ROOT:-$AT}" || exit 9
end() { echo "ROUTE_TALK_END code=$1 why=$2 pos=${3:-unknown}"; exit $1; }
ID=${1:-}
case "$ID" in ''|*[!0-9]*) echo "usage: seek_launch.sh <npc_id>"; end 9 usage;; esac
[ $# -eq 1 ] || { echo "usage: seek_launch.sh <npc_id>"; end 9 usage; }
[ -f hand_1126/seek.sh ] || { echo "npc $ID: interact2 result=noscript (hand_1126/seek.sh missing)"; end 9 usage; }
BLINDF=../logs/nav2/nav_blind.flag
if [ -f "$BLINDF" ]; then
  echo "npc $ID: interact2 result=blindgap (latch file present before the start: nothing sent; blindgap: look at the character, then delete logs/nav2/nav_blind.flag)"
  end 4 blindgap
fi
TMP=../logs/nav2/seek_launch_${ID}_$(date +%m%d_%H%M%S).out
SEEK_RECORD=0 bash hand_1126/seek.sh "$ID" 2>&1 | tee "$TMP"
RC=${PIPESTATUS[0]}
L=$(grep -a "SEEK_END " "$TMP" | tail -n 1)
L=${L#*SEEK_END }
f() { echo " $L" | tr ' ' '\n' | grep -a -m 1 "^$1=" | cut -d= -f2-; }
C=$(f code); W=$(f why); P=$(f pos); BK=$(f back); R=$(f result); CHN=$(f chunks); SECS=$(f secs)
if [ -z "$L" ] || [ -z "$C" ]; then
  echo "npc $ID: interact2 result=noend (seek.sh exit $RC without a SEEK_END line)"
  end 9 noend "$(grep -a -o "pos=[0-9.]*,[0-9.]*" "$TMP" | tail -n 1 | cut -c5-)"
fi
case "$W" in ''|*[!A-Za-z_]*) W=error;; esac
case "$P" in ''|unknown) P=unknown;; esac
DET="seek code=$C why=$W back=${BK:--} chunks=${CHN:--} secs=${SECS:--}"
# reached: seek's result word, only with seek's own reached (code 0 / 5, or its 'SEEK reached npc <id>:' line)
V=""
case "$R" in
  window|silent)
    if [ "$C" = 0 ] || [ "$C" = 5 ] || grep -a -q "SEEK reached npc $ID: " "$TMP"; then
      V=$R
      if [ "$R" = silent ]; then
        # (review round) the proof line: the line right before seek's 'SEEK reached npc <id>: silent' line when it
        # has result=silent (approach_try's 'approach toward bearing ..: result=silent ...' and pick_lib's
        # 'talk_hard id=..: result=silent how=hardkey ...' are printed just before reached()); its FIRST non-empty
        # how=<word> (the approach line carries two: '... how=hardkey ... sight_state=key how= '; navmenu
        # first_how() reads the first). Reached line without such a line before it (follow_try's polls do not echo
        # the talk line): how=hardkey, since every silent reach of seek.sh is gated on how=hardkey (seek.sh
        # approach_try / follow_try, pick_lib talk_hard). No reached line: the last result=silent line of the
        # output other than SEEK_END itself. The verdict carries exactly one how=.
        RL=$(grep -a -n "SEEK reached npc $ID: silent" "$TMP" | tail -n 1 | cut -d: -f1)
        H=$(awk -v n="${RL:-0}" '(n > 0 && NR >= n) { exit } /result=silent/ && !/SEEK_END / { l = $0; ln = NR }
          END { if (n > 0 && ln != n - 1) exit
                if (match(l, /(^|[^A-Za-z0-9_])how=[A-Za-z_]+/)) { t = substr(l, RSTART, RLENGTH); sub(/^.*how=/, "", t); print t } }' "$TMP")
        [ -z "$H" ] && [ -n "$RL" ] && H=hardkey
        [ -n "$H" ] && DET="$DET how=$H"
      fi
    fi;;
esac
# the end code
case "$W" in
  *blindgap*) NC=4; NW=$W;;
  *)
    case "$C" in
      0) NC=0; NW=done;;
      6) case "$BK" in ok|skipped) NC=1; NW=$W;; *) NC=5; NW=notback;; esac;;
      4) NC=4; NW=$W
         case "$W" in stall|walk_offroute|walk_toofar|walk_timeout) [ "$BK" = ok ] && NC=1;; esac;;
      5) NW=$W
         case "$W" in notback_stall|notback_offroute|notback_toofar|notback_timeout|notback_noroute|notback_noz|notback_gap) NC=5;;
           *) NC=4;; esac;;
      2) if [ "$W" = notstart ]; then NC=6; NW=notstart; else NC=2; NW=$W; fi;;
      3) NC=3; NW=stop;;
      7) NC=7; NW=nopos;;
      8) NC=8; NW=barwatch;;
      *) NC=9; NW=$W;;
    esac;;
esac
if [ -f "$BLINDF" ]; then
  case "$NW" in *blindgap*) ;; *) echo "seek_launch: the latch file $BLINDF exists after seek.sh: stopping (was code $NC $NW)"; NC=4; NW=blindgap;; esac
fi
if [ -z "$V" ]; then
  case "$NW" in
    *blindgap*) V=$NW;;
    *) case "$C" in 6) V=notmet;; 5) V=notback;; *) V=$W;; esac;;
  esac
fi
echo "npc $ID: interact2 result=$V ($DET)"
end "$NC" "$NW" "$P"
