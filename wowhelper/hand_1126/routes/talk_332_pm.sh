#!/bin/bash
# talk_332.sh - (2026-11-26, menu b5; 2026-12-04 round 7 item 2: npc 6946 moved to talk_6946_pm.sh with own stand)
# for route_talk.sh v2 (walks the route, looks, talks by sight, then walks BACK OUT along the reversed route to the
# start point; ROUTE_TALK_BACK=0 stays at the stand).
# route hand_1126/routes/route_332_in_pm.txt (83.5 yd, start 79.2616,70.6508, csv 1718)
# exit codes and the last line 'ROUTE_TALK_END code=<n> why=<word> pos=<x,y>': see the head of hand_1126/route_talk.sh
# the menu records each NPC itself (action hand_route) from the 'npc <id>: interact2 result=' lines, so
# --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 332 78.3100 70.7400 hand_1126/routes/route_332_in_pm.txt
