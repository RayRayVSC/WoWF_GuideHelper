#!/bin/bash
# talk_7410.sh - menu entry point for npc 7410 Thelman Slatefist (throne room, only with the owner's two confirmations), written 2026-12-24 offline (reach_gate_1223)
# route_talk.sh walks hand_1126/routes/route_7410_in.txt (start 79.2172,38.5148), talks and walks back out.
# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 7410 79.4300 37.0100 hand_1126/routes/route_7410_in.txt
