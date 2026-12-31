#!/bin/bash
# talk_4959.sh - (talk3, 2026-11-27, written offline, NEVER RUN LIVE) menu entry point for npc 4959 Jorgen (lake shore
# inside the city gate; quest-only, nothing for this character). His label of two characters is not read by the look;
# 2026-11-26 one left click on his body made him the hard target and the interact key answered silent
# how=hardkey. No route: the menu's go brings the character to this row's start 76.1688,85.2280 (reached by the
# walking program on 11-26 17:00, 2.8 yd from him); hand_1126/clickpick.sh turns, clicks and talks without moving, so
# the script ends on the start point. Applying this row turns the click pick on for this NPC (CLICKPICK=1 here).
# exit codes and the last line 'ROUTE_TALK_END code=<n> why=<word> pos=<x,y>': see the head of hand_1126/clickpick.sh
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
CLICKPICK=1 exec bash hand_1126/clickpick.sh 4959 76.2900 85.1200 --end --start 76.1688,85.2280:3
