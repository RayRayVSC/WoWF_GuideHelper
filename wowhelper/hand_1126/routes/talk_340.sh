#!/bin/bash
# talk_340.sh - (2026-11-26, menu b5) menu entry point for npc 340; the b4 proposal's launcher regenerated
# for route_talk.sh v2 (walks the route, looks, talks by sight, then walks BACK OUT along the reversed route to the
# start point; ROUTE_TALK_BACK=0 stays at the stand). NEVER RUN YET.
# route hand_1126/routes/route_340_in.txt (66.5 yd, start 77.0260,53.0960, csv 1776,1777,1778,1779,1780)
# exit codes and the last line 'ROUTE_TALK_END code=<n> why=<word> pos=<x,y>': see the head of hand_1126/route_talk.sh
# the menu records each NPC itself (action hand_route) from the 'npc <id>: interact2 result=' lines, so
# --hand-record is off here (ROUTE_TALK_RECORD=0)
# (route_fixes2 q5, 2026-11-27, NEVER RUN LIVE) the way back is hand_1126/routes/route_340_back.txt: the way in reversed
# down the stairs, then straight to the start west of the bar counter (no chord onto the counter tip, walk2_2934);
# needs hand_1126/route_talk.sh v5 (ROUTE_TALK_BACKFILE)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_BACKFILE=hand_1126/routes/route_340_back.txt ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 340 77.4700 52.6900 hand_1126/routes/route_340_in.txt
