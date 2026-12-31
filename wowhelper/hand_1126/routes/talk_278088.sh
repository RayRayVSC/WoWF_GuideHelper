#!/bin/bash
# talk_278088.sh - (2026-11-26, main session) menu entry point for npc 278088, written like the menu b5 launchers:
# route_talk.sh v2 walks hand_1126/routes/route_278088_in.txt (start 54.9436,57.0372), looks, talks by sight and walks back out reversed.
# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 278088 50.1200 51.5500 hand_1126/routes/route_278088_in.txt
