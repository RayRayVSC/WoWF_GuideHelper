# Sourced by the still-read gate and by the launcher after it takes over.
NAVGO_CAPTURE=(python -S -B navgo_capture.py)

navgo_menu_stop() {
  [ -n "${NAVGO_MENU_CANCEL_FILE:-}" ] && [ -f "$NAVGO_MENU_CANCEL_FILE" ] || return 0
  local message='stopped: menu cancelled before the walking driver started'
  printf '%s\n' "$message"
  case "$1" in
    ''|.|..|*/*|*\\*) ;;
    *) printf '%s\n' "$message" >>"../logs/nav2/$1" ;;
  esac
  if [ "${menu_made_bw:-0}" = 1 ] && [ "${NAVGO_KEEP_BWSTOP:-0}" != 1 ]; then
    rm -f BARWATCH_STOP
  elif [ -f BARWATCH_STOP ] && [ "${menu_made_bw:-0}" != 1 ]; then
    echo "navgo: BARWATCH_STOP kept (pre-existing)"
  elif [ -f BARWATCH_STOP ]; then
    echo "navgo: BARWATCH_STOP kept (NAVGO_KEEP_BWSTOP=1)"
  fi
  exit 130
}
