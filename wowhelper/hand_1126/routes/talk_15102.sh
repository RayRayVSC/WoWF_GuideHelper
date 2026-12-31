#!/bin/bash
# talk_15102.sh - menu entry point for npc 15102 Silverwing Emissary (holiday, there only while the Warsong Gulch weekend runs; the stand of 14991, her window opened there on 2026-12-04), written 2026-12-24 offline (reach_gate_1223)
# route_talk.sh walks hand_1126/routes/route_14991_in.txt (start 61.8484,73.1464), talks and walks back out.
# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 15102 61.6700 72.7700 hand_1126/routes/route_14991_in.txt
