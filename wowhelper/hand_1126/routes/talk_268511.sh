#!/bin/bash
# talk_268511.sh - menu entry point for npc 268511 (written by hand_1126/add_route.py like the menu b5 launchers):
# route_talk.sh walks hand_1126/routes/route_268511_in.txt (start 44.8096,53.5324), looks, talks by sight and walks back out.
# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)
# (2026-11-26 night, wowhelper_dev/harbour_routes/) the route now starts on the upper city at 44.8096,53.5324 instead of
# the harbour point 23.9146,55.0417 (the walking program's way to that point jumps 40 yd down, to-do U35), goes down the
# great staircase and the ramp, then along the docks where walk2_2637 / 2638 / 2639 walked: 942 yd, about 112 s with the
# cheetah aspect, 145 s without it, the same again for the way back; RT_TIMEOUT (seconds per walk2, route_talk.sh default
# 120) is therefore 240 unless the caller sets it.
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
RT_TIMEOUT=${RT_TIMEOUT:-240} ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 268511 30.4900 28.7500 hand_1126/routes/route_268511_in.txt
