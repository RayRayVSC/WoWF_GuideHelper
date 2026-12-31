#!/bin/bash
# talk_14991.sh - (2026-11-26, main session) menu entry point for npc 14991, written like the menu b5 launchers:
# route_talk.sh walks hand_1126/routes/route_14991_in.txt (start 61.8484,73.1464), looks, talks by sight and walks back out reversed.
# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 14991 61.6700 72.7700 hand_1126/routes/route_14991_in.txt
