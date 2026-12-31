#!/bin/bash
# talk_5493.sh - menu entry point for npc 5493 Arnold Leland (fishing dock; one stand for him and 5494), written 2026-12-24 offline (reach_gate_1223)
# route_talk.sh walks hand_1126/routes/route_5493_in.txt (start 56.2000,68.7000), talks and walks back out.
# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 5493 54.9900 69.6500 hand_1126/routes/route_5493_in.txt
