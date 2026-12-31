#!/bin/bash
# talk_5517.sh - (2026-11-26, main session) menu entry point for npc 5517, written like the menu b5 launchers:
# route_talk.sh v2 walks hand_1126/routes/route_5517_in.txt (start 67.6220,36.1988), looks, talks by sight and walks back out reversed.
# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 5517 68.0000 35.9900 hand_1126/routes/route_5517_in.txt
