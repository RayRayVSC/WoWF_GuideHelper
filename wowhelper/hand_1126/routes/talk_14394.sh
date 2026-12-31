#!/bin/bash
# talk_14394.sh - (2026-11-26, menu b5) menu entry point for npc 14394; the b4 proposal's launcher regenerated
# for route_talk.sh v2 (walks the route, looks, talks by sight, then walks BACK OUT along the reversed route to the
# start point; ROUTE_TALK_BACK=0 stays at the stand). NEVER RUN YET.
# route hand_1126/routes/route_14394_in.txt (26.0 yd, start 67.3980,83.8992, csv 1170,1171)
# exit codes and the last line 'ROUTE_TALK_END code=<n> why=<word> pos=<x,y>': see the head of hand_1126/route_talk.sh
# the menu records each NPC itself (action hand_route) from the 'npc <id>: interact2 result=' lines, so
# --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 14394 67.1600 85.5100 hand_1126/routes/route_14394_in.txt
