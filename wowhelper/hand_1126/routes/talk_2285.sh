#!/bin/bash
# talk_2285.sh - menu entry point for npc 2285 Count Remington Ridgewell (Stormwind Keep, lower hall), written 2026-12-24 offline (reach_gate_1223)
# route_talk.sh walks hand_1126/routes/route_2285_in.txt (start 75.0532,44.4332), talks and walks back out.
# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 2285 76.9400 47.8300 hand_1126/routes/route_2285_in.txt
