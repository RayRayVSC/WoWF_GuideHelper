#!/bin/bash
# talk_1304.sh - menu entry point for npc 1304 (written by hand_1126/add_route.py like the menu b5 launchers):
# route_talk.sh walks hand_1126/routes/route_1304_in.txt (start 44.1744,83.3708), looks, talks by sight and walks back out.
# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)
# (route_fixes2 fixer 2026-11-27) way in and way back = the 3D-map routes meshgo.sh walked live in mesh round m4
# (both arrived, the window opened; see wowhelper_dev/route_fixes2/out/q2m_report.txt); the way back is
# hand_1126/routes/route_1304_back.txt; needs hand_1126/route_talk.sh v5 (ROUTE_TALK_BACKFILE)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_BACKFILE=hand_1126/routes/route_1304_back.txt ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 1304 42.4400 76.9200 hand_1126/routes/route_1304_in.txt
