#!/bin/bash
# talk_15103.sh - menu entry point for npc 15103 Stormpike Emissary (holiday, there only while the Alterac Valley weekend runs; the stand of 14991, not seen yet), written 2026-12-24 offline (reach_gate_1223)
# route_talk.sh walks hand_1126/routes/route_14991_in.txt (start 61.8484,73.1464), talks and walks back out.
# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 15103 61.6700 72.7700 hand_1126/routes/route_14991_in.txt
