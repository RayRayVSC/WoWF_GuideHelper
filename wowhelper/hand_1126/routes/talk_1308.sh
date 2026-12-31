#!/bin/bash
# talk_1308.sh - (2026-11-26, menu b5) menu entry point for npc 1308; the b4 proposal's launcher regenerated
# for route_talk.sh v2 (walks the route, looks, talks by sight, then walks BACK OUT along the reversed route to the
# start point; ROUTE_TALK_BACK=0 stays at the stand). NEVER RUN YET.
# route hand_1126/routes/route_1308_in.txt (43.1 yd, start 48.1604,84.5640, csv 1858,1859,1860,1861,1862,1863,1864,1865,1866,1867,1868,1869,1870,1871,1872)
# exit codes and the last line 'ROUTE_TALK_END code=<n> why=<word> pos=<x,y>': see the head of hand_1126/route_talk.sh
# the menu records each NPC itself (action hand_route) from the 'npc <id>: interact2 result=' lines, so
# --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 1308 47.4400 82.4600 hand_1126/routes/route_1308_in.txt
