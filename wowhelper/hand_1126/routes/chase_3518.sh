#!/bin/bash
# chase_3518.sh - (2026-11-27, chase round 2 stub, NEVER RUN LIVE) menu entry point for walking npc 3518: runs the generic
# hand_1126/chase_launch.sh with this id (the menu runs a row script without arguments). SENDS KEYS (through chase.sh).
# CHASE_ROOT (as hand_1126/chase.sh): the wowhelper folder; only the offline tests set it (a scratch tree).
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "${CHASE_ROOT:-$AT}" || exit 9
exec bash hand_1126/chase_launch.sh 3518
