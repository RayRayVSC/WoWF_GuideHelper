#!/bin/bash
# talk_5520.sh - (2026-11-27, main session) menu entry point for npc 5520 Spackle Thornberry (cellar of the
# Slaughtered Lamb), in the form of the route_fixes2 q2m launchers (talk_9584.sh).
# Until now 5520 was talked to from 461's stand (talk_461.sh, extra NPC). After route_fixes2 q2m moved that stand, he
# stood 5.6 yd away and was not selected (hand round b10b, 04:00: lostsight, then combat).
# Way in and way back = the 3D-map route meshgo.sh walked live at 02:54-02:56 (mesh round m4: way in 86/86, window on
# the second try at 2.37 yd, way back arrived): logs/nav2/mesh_5520_1127_025419_walked.txt / _back.txt, with the first /
# last point moved 0.7 yd onto the start of the table row 44.1824,83.4300 (as q2m did for the other cellar NPCs).
# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)
# needs hand_1126/route_talk.sh v5 (ROUTE_TALK_BACKFILE)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_BACKFILE=hand_1126/routes/route_5520_back.txt ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 5520 39.5300 84.5300 hand_1126/routes/route_5520_in.txt
