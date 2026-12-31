#!/bin/bash
# talk_12336.sh - (2026-11-26, menu b5) menu entry point for npc 12336; the b4 proposal's launcher regenerated
# for route_talk.sh v2 (walks the route, looks, talks by sight, then walks BACK OUT along the reversed route to the
# start point; ROUTE_TALK_BACK=0 stays at the stand). NEVER RUN YET.
# route hand_1126/routes/route_12336_in.txt (93.1 yd, start 52.1540,45.6204 inside the Cathedral; three hand-walked
# parts joined offline, never walked as one file; spiral stairs down to the crypt; Brother Crowley at 52.62,43.18)
# exit codes and the last line 'ROUTE_TALK_END code=<n> why=<word> pos=<x,y>': see the head of hand_1126/route_talk.sh
# the menu records each NPC itself (action hand_route) from the 'npc <id>: interact2 result=' lines, so
# --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 12336 52.6200 43.1800 hand_1126/routes/route_12336_in.txt
