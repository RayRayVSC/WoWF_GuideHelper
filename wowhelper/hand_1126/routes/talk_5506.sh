#!/bin/bash
# talk_5506.sh - menu entry point for npc 5506 Maldryn (Park, lawn of the moonwell, up the ramp from the east), written 2026-12-24 offline (reach_gate_1223)
# route_talk.sh walks hand_1126/routes/route_5506_in.txt (start 37.6224,64.1332), talks and walks back out.
# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 5506 34.4400 65.1800 hand_1126/routes/route_5506_in.txt
