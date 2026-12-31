#!/bin/bash
# talk_6946_pm.sh - (2026-12-04, round 7 item 2) own menu entry point for npc 6946 Renzik "The Shiv"
# route hand_1126/routes/route_6946_in_pm.txt (start 79.2616,70.6508, stand 78.3072,71.0388, 1.23 yd from 6946)
# replaces sharing talk_332_pm.sh whose stand 78.33,70.70 was 5.27 yd from 6946 and clicked 332 (wrong_npc=332)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "$AT" || exit 9
ROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 6946 78.2900 71.1400 hand_1126/routes/route_6946_in_pm.txt
