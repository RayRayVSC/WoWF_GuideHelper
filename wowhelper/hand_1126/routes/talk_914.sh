#!/bin/bash
# talk_914.sh - (2026-11-26, menu b5) menu entry point for npc 914; the b4 proposal's launcher regenerated
# for route_talk.sh v2 (walks the route, looks, talks by sight, then walks BACK OUT along the reversed route to the
# start point; ROUTE_TALK_BACK=0 stays at the stand). NEVER RUN YET.
# route hand_1126/routes/route_914_in.txt (194.5 yd, start 77.0916,65.3984, csv 1548,1549,1550,1551,1552,1553,1554,1555,1556,1557,1558,1559,1560,1561,1562,1563,1564,1565,1566,1567,1568,1569,1570,1571,)
# exit codes and the last line 'ROUTE_TALK_END code=<n> why=<word> pos=<x,y>': see the head of hand_1126/route_talk.sh
# the menu records each NPC itself (action hand_route) from the 'npc <id>: interact2 result=' lines, so
# --hand-record is off here (ROUTE_TALK_RECORD=0)
# (route_fixes B1 1b, 2026-11-26 night, NEVER RUN LIVE) the way back is hand_1126/routes/route_914_back.txt (3D grid
# path from the stand on the upper floor down the stairs to the start; the way in drops 5.2 yd at 80.3028,60.1320,
# which the reversed route would have to climb); needs hand_1126/route_talk.sh v5 (ROUTE_TALK_BACKFILE); route_talk v4
# ignores the variable and walks the reversed route as before
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
# routes4 2026-11-27 (wowhelper_dev/standfix/routes4, NOT WALKED LIVE): npc point = the classic-db spawn (was 80.3400,60.8500 = 5.4 yd off); the way in now ends 2.3 yd from it on the platform
ROUTE_TALK_BACKFILE=hand_1126/routes/route_914_back.txt ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 914 80.1915 61.2584 hand_1126/routes/route_914_in.txt
