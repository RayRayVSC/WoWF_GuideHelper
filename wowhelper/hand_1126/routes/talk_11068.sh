#!/bin/bash
# talk_11068.sh - (2026-11-26, menu b5) menu entry point for npc 11068, 1318, 1317; the b4 proposal's launcher regenerated
# for route_talk.sh v2 (walks the route, looks, talks by sight, then walks BACK OUT along the reversed route to the
# start point; ROUTE_TALK_BACK=0 stays at the stand). NEVER RUN YET.
# route hand_1126/routes/route_11068_in.txt (16.4 yd, start 53.6596,72.7312, csv 1180,1181)
# exit codes and the last line 'ROUTE_TALK_END code=<n> why=<word> pos=<x,y>': see the head of hand_1126/route_talk.sh
# the menu records each NPC itself (action hand_route) from the 'npc <id>: interact2 result=' lines, so
# --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
# routes4 2026-11-27 (wowhelper_dev/standfix/routes4, NOT WALKED LIVE): each NPC talked to from its own stand 2.0-3.5 yd from its classic-db spawn (the NPC points below); legs: route_11068_leg_1318.txt; way back from the last stand: route_11068_back.txt; needs route_talk.sh v9 (talk6), v8 ignores the two variables and talks from one stand; 1317 is talked to from 1318's stand (no leg)
ROUTE_TALK_LEGS=1318=hand_1126/routes/route_11068_leg_1318.txt ROUTE_TALK_LEGBACK=hand_1126/routes/route_11068_back.txt ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 11068 53.0312 73.7298 hand_1126/routes/route_11068_in.txt 1318:52.8021:74.2590 1317:52.9023:74.4584
