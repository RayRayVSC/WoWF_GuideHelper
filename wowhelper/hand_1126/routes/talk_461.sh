#!/bin/bash
# talk_461.sh - (2026-11-26, menu b5) menu entry point for npc 461, 5520, 6122; the b4 proposal's launcher regenerated
# for route_talk.sh v2 (walks the route, looks, talks by sight, then walks BACK OUT along the reversed route to the
# start point; ROUTE_TALK_BACK=0 stays at the stand). NEVER RUN YET.
# route hand_1126/routes/route_461_in.txt (167.1 yd, start 44.1824,83.4300, csv 1788,1789,1790,1791,1792,1793,1794,1795,1796,1797,1798,1799,1800,1801,1802,1803,1804,1805,)
# exit codes and the last line 'ROUTE_TALK_END code=<n> why=<word> pos=<x,y>': see the head of hand_1126/route_talk.sh
# the menu records each NPC itself (action hand_route) from the 'npc <id>: interact2 result=' lines, so
# --hand-record is off here (ROUTE_TALK_RECORD=0)
# (route_fixes2 fixer 2026-11-27) way in and way back = the 3D-map routes meshgo.sh walked live in mesh round m4
# (both arrived, the window opened; see wowhelper_dev/route_fixes2/out/q2m_report.txt); the way back is
# hand_1126/routes/route_461_back.txt; needs hand_1126/route_talk.sh v5 (ROUTE_TALK_BACKFILE)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_BACKFILE=hand_1126/routes/route_461_back.txt ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 461 39.2400 84.9600 hand_1126/routes/route_461_in.txt 6122:39.2200:85.2300
