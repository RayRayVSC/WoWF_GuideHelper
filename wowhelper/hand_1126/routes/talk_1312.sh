#!/bin/bash
# talk_1312.sh - menu entry point for npc 1312 (written by hand_1126/add_route.py like the menu b5 launchers):
# route_talk.sh walks hand_1126/routes/route_1312_in.txt (start 53.6528,78.8302), looks, talks by sight and walks back out.
# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 1312 52.8600 74.8200 hand_1126/routes/route_1312_in.txt
