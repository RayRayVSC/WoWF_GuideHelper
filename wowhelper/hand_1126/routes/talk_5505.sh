#!/bin/bash
# talk_5505.sh - menu entry point for npc 5505 Theridran (Park, lawn of the moonwell, up the ramp from the east), written 2026-12-24 offline (reach_gate_1223)
# route_talk.sh walks hand_1126/routes/route_5505_in.txt (start 37.6224,64.1332), talks and walks back out.
# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 5505 36.1100 64.3900 hand_1126/routes/route_5505_in.txt
