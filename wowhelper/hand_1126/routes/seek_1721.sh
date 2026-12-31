#!/bin/bash
# seek_1721.sh - (2026-11-27, walkers3 stub, NEVER RUN LIVE) menu entry point for walking npc 1721: runs the generic
# hand_1126/seek_launch.sh with this id (the menu runs a row script without arguments). SENDS KEYS (through seek.sh).
# SEEK_ROOT (as hand_1126/seek.sh): the wowhelper folder; only the offline tests set it (a scratch tree).
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./../..
CDPATH= cd "${SEEK_ROOT:-$AT}" || exit 9
exec bash hand_1126/seek_launch.sh 1721
