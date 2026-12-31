#!/bin/bash
# talk_1323.sh - (2026-11-26, menu b5) menu entry point for npc 1323, 1341; the b4 proposal's launcher regenerated
# for route_talk.sh v2 (walks the route, looks, talks by sight, then walks BACK OUT along the reversed route to the
# start point; ROUTE_TALK_BACK=0 stays at the stand). NEVER RUN YET.
# route hand_1126/routes/route_1323_in.txt (19.8 yd, start 76.1924,60.6664, csv 1208,1209,1210,1211,1212,1213,1214,1215,1216,1217,1218)
# exit codes and the last line 'ROUTE_TALK_END code=<n> why=<word> pos=<x,y>': see the head of hand_1126/route_talk.sh
# the menu records each NPC itself (action hand_route) from the 'npc <id>: interact2 result=' lines, so
# --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
# routes4 2026-11-27 (wowhelper_dev/standfix/routes4, NOT WALKED LIVE): each NPC talked to from its own stand 2.0-3.5 yd from its classic-db spawn (the NPC points below); legs: route_1323_leg_1341.txt; way back from the last stand: route_1323_back.txt; needs route_talk.sh v9 (talk6), v8 ignores the two variables and talks from one stand
ROUTE_TALK_LEGS=1341=hand_1126/routes/route_1323_leg_1341.txt ROUTE_TALK_LEGBACK=hand_1126/routes/route_1323_back.txt ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 1323 77.1722 60.9882 hand_1126/routes/route_1323_in.txt 1341:77.5129:61.2973
