#!/bin/bash
# talk_1733.sh - (talk3, 2026-11-27, written offline, NEVER RUN LIVE) menu entry point for npc 1733 Zggi, the imp
# beside Zardeth of the Black Claw (1435) in the cellar of the Slaughtered Lamb (quest-only, nothing for this character;
# npc_notes.tsv: nointeract). The way in and the way back are the installed routes of 1435 (route_fixes2 q2m, walked
# live by meshgo in mesh round m4); the stand 40.1448,85.1194 is 2.51 yd from Zggi. The look opens 1435's window and
# interact2 answers wrongwindow (logs/nav2/menu_mesh_1733_1127_031735.txt): so the click pick runs FIRST for 1733
# (CLICKPICK_FIRST), turns away from 1435 before the key (the key goes to the soft target) and counts only a window of
# 1733 or silent how=hardkey with target=1733 and soft=0. Applying this row turns the click pick on for this NPC.
# exit codes and the last line 'ROUTE_TALK_END code=<n> why=<word> pos=<x,y>': see the head of hand_1126/route_talk.sh
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
CLICKPICK=1 CLICKPICK_FIRST=1733 ROUTE_TALK_BACKFILE=hand_1126/routes/route_1435_back.txt ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 1733 40.2100 85.3100 hand_1126/routes/route_1435_in.txt
