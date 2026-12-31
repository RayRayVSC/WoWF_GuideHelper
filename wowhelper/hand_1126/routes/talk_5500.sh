#!/bin/bash
# talk_5500.sh - (2026-11-26, menu b5) menu entry point for npc 5500, 1313; the b4 proposal's launcher regenerated
# for route_talk.sh v2 (walks the route, looks, talks by sight, then walks BACK OUT along the reversed route to the
# start point; ROUTE_TALK_BACK=0 stays at the stand). NEVER RUN YET.
# route hand_1126/routes/route_5500_in.txt (24.4 yd, start 54.3924,84.2624, csv 1244,1245,1246,1247,1248 + interact2 2.8 yd; fixed by handwalks_check)
# exit codes and the last line 'ROUTE_TALK_END code=<n> why=<word> pos=<x,y>': see the head of hand_1126/route_talk.sh
# the menu records each NPC itself (action hand_route) from the 'npc <id>: interact2 result=' lines, so
# --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
# routes4 2026-11-27 (wowhelper_dev/standfix/routes4, NOT WALKED LIVE): each NPC talked to from its own stand 2.0-3.5 yd from its classic-db spawn (the NPC points below); legs: route_5500_leg_1313.txt; way back from the last stand: route_5500_back.txt; needs route_talk.sh v9 (talk6), v8 ignores the two variables and talks from one stand
ROUTE_TALK_LEGS=1313=hand_1126/routes/route_5500_leg_1313.txt ROUTE_TALK_LEGBACK=hand_1126/routes/route_5500_back.txt ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 5500 55.4657 85.6495 hand_1126/routes/route_5500_in.txt 1313:55.8939:85.6322
