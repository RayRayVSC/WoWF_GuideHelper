#!/bin/bash
# talk_5504.sh - menu entry point for npc 5504 Sheldras Moontree (Park, south of the moonwell), written 2026-12-24 offline (reach_gate_1223)
# route_talk.sh walks hand_1126/routes/route_5504_in.txt (start 36.6040,67.1724), talks and walks back out.
# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 5504 35.8400 67.3800 hand_1126/routes/route_5504_in.txt
