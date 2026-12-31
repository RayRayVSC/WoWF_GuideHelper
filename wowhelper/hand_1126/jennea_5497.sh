#!/bin/bash
# Interactive NPC 5497 only. The five-person mage_tower_tour is unchanged.
set -u
cd "$(dirname "$0")/.." || exit 9
case "${1:-}" in
  street|inside) [ "${HAND_KEEP_WINDOW:-}" = 5497 ] || exit 9 ;;
  exit) ;;
  *) exit 9 ;;
esac
. hand_1126/bw_guard.sh || exit 9
bw_guard || exit 8
exec python -B -u hand_1126/jennea_5497.py "$1"
