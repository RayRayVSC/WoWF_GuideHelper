#!/bin/bash
# talk_267118.sh - menu entry point for npc 267118 (written by hand_1126/add_route.py like the menu b5 launchers):
# route_talk.sh walks hand_1126/routes/route_267118_in.txt (start 44.8096,53.5324), looks, talks by sight and walks back out.
# the menu records the NPC itself (action hand_route), so --hand-record is off here (ROUTE_TALK_RECORD=0)
# (2026-11-26 night, wowhelper_dev/harbour_routes/) the route now starts on the upper city at 44.8096,53.5324 instead of
# the harbour point 23.9146,55.0417 (the walking program's way to that point jumps 40 yd down, to-do U35) and goes down
# the great staircase and the ramp: 717 yd, about 85 s with the cheetah aspect, 110 s without it, the same again for the
# way back; RT_TIMEOUT (seconds per walk2, route_talk.sh default 120) is therefore 240 unless the caller sets it.
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
RT_TIMEOUT=${RT_TIMEOUT:-240} ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 267118 26.1200 47.0600 hand_1126/routes/route_267118_in.txt
