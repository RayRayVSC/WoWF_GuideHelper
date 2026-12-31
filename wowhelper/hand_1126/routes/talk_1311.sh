#!/bin/bash
# talk_1311.sh - (2026-11-26, menu b5) menu entry point for npc 1311; the b4 proposal's launcher regenerated
# for route_talk.sh v2 (walks the route, looks, talks by sight, then walks BACK OUT along the reversed route to the
# start point; ROUTE_TALK_BACK=0 stays at the stand). NEVER RUN YET.
# route hand_1126/routes/route_1311_in.txt (99.7 yd, start 51.3460,86.8128, csv 1442,1443,1444,1445,1446,1447,1448)
# exit codes and the last line 'ROUTE_TALK_END code=<n> why=<word> pos=<x,y>': see the head of hand_1126/route_talk.sh
# the menu records each NPC itself (action hand_route) from the 'npc <id>: interact2 result=' lines, so
# --hand-record is off here (ROUTE_TALK_RECORD=0)
# (route_fixes p6 review fix, 2026-11-27, NEVER RUN LIVE) the way back is hand_1126/routes/route_1311_back.txt: the
# reversed route without the way-in jump points (the way back goes down the two steps); needs
# hand_1126/route_talk.sh v5 (ROUTE_TALK_BACKFILE); route_talk v4 ignores the variable and walks the reversed route
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_BACKFILE=hand_1126/routes/route_1311_back.txt ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 1311 51.4500 94.1000 hand_1126/routes/route_1311_in.txt
