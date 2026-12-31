#!/bin/bash
# navgo_wait.sh - (2026-11-25, main session) navgo refused twice because an edit box had the
# keyboard focus (focus=keyboard, then focus=chat): the account owner is typing. Read the hud once a second until
# no edit box has the focus for 5 reads in a row, at most 180 s, then start navgo with the given arguments.
# Nothing is sent to the game before navgo starts (hud reads only; navgo checks the focus again itself).
# 2026-11-25 (the order-taking session, after three refused starts at 20:53-20:54: "the character is moving"
# twice, focus=chat once): the 5 reads must also show the same position and speed 0 (the account owner has let go of
# the character), and a start that navgo refuses at its own check for one of those three reasons (exit 2, nothing sent,
# no driver started) goes back to waiting, at most 3 starts in all, inside the same 180 s. Every other ending of navgo
# is passed on unchanged (its exit code too). navgo.sh is unchanged.
# (startchecks, 2026-11-27) The number of still reads and the gap between reads come from NAVGO_WAIT_READS (2..30,
# default 5) and NAVGO_WAIT_GAP (seconds, 0.5..5, at most 3 decimals, default 1); a value outside those limits, empty
# or not a number is taken as the default (never fewer than 2 still reads, never less than 0.5 s apart: the proof stays
# "no edit box and standing still on reads that lie apart in time"). Unset = today's timing (5 reads, 1 s). The
# menu sets 2 and 0.5 for its own interactive starts only (the owner has just pressed Enter in the menu's console
# window). The last read's line and its time go to navgo.sh as NAVGO_LASTHUD="<epoch ms> <hud line>" (that call
# only): navgo.sh uses it as the first of its two strip reads when it is fresh (see navgo.sh, section 2).
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}.
CDPATH= cd "$AT" || exit 9
. ./navhome.sh || exit 9
nh_hash 2>/dev/null || { echo "navgo: REFUSED: $NH_WHY; nothing was sent"; exit 9; }
OUT="$NH_WIN\\logs\\nav2"
navgo_menu_stop() { :; }
NAVGO_CAPTURE=(./nav_rec.exe)
if [ -n "${NAVGO_MENU_CANCEL_FILE:-}" ]; then
  . ./navgo_menu_stop.sh || exit 9
fi
menu_made_bw=0
navgo_menu_stop "$1"
# (x25, 2026-11-27) nav_blind.flag: refused at once, before the wait (navgo.sh refuses it too, exit 3)
BF="../logs/nav2/nav_blind.flag"
if [ -f "$BF" ]; then
  echo "navgo: REFUSED: (navgo_wait.sh, before waiting) $BF exists (an earlier step ended blindgap: the executor let go of the keys after a capture gap); its first line:"
  head -n 1 "$BF"
  echo "navgo: look at the character first (hud + screenshot; it may be far off its route, in water or at an edge), then delete $BF; nothing was sent"
  exit 3
fi
# (startchecks) the timing; anything that would weaken the proof is the default
READS=5
case "${NAVGO_WAIT_READS:-}" in
  [1-9]|[1-9][0-9]) [ "$NAVGO_WAIT_READS" -ge 2 ] && [ "$NAVGO_WAIT_READS" -le 30 ] && READS=$NAVGO_WAIT_READS;;
esac
GAPMS=1000
GV="${NAVGO_WAIT_GAP:-}"
case "$GV" in
  [0-9]|[0-9].[0-9]|[0-9].[0-9][0-9]|[0-9].[0-9][0-9][0-9])
    gi=${GV%%.*}; gf=""
    case "$GV" in *.*) gf=${GV#*.};; esac
    while [ ${#gf} -lt 3 ]; do gf="${gf}0"; done
    gms=$(( 10#$gi * 1000 + 10#$gf ))
    [ $gms -ge 500 ] && [ $gms -le 5000 ] && GAPMS=$gms;;
esac
printf -v GAP '%d.%03d' $((GAPMS / 1000)) $((GAPMS % 1000))
# (startchecks) NOW = epoch ms without a child process (bash 5 EPOCHREALTIME; date when it is missing)
nowms() { local t=${EPOCHREALTIME/[.,]/}; case "$t" in ''|*[!0-9]*) NOW=$(( $(date +%s%N) / 1000000 ));; *) NOW=$(( 10#$t / 1000 ));; esac; }
# (startchecks) m1 <line> <key>: M = what $(echo "<line>" | grep -o -m1 "<key>[^ ]*") gives, without a child process
# for a one-line text that holds the key at most once (the hud line); anything else goes through that very pipeline
m1() {
  case "$1" in
    *$'\n'*|*"$2"*"$2"*) M=$(echo "$1" | grep -o -m1 "$2[^ ]*");;
    *"$2"*) M=${1#*"$2"}; M="$2${M%% *}";;
    *) M="";;
  esac
}
if [ "$READS" != 5 ] || [ "$GAPMS" != 1000 ]; then
  printf '%(%H:%M:%S)T %s\n' -1 "still reads: $READS, ${GAP} s apart (NAVGO_WAIT_READS / NAVGO_WAIT_GAP)"
fi
[ -z "${NAVGO_MENU_WAIT:-}" ] || printf 'navgo_wait: %s; %d stationary samples, %s s apart\n' "$NAVGO_MENU_WAIT" "$READS" "$GAP"
TMP=$(mktemp) || exit 9
# A synchronous Windows reader starts the same read-only executable for each sample.
# It waits the full gap from the end of one capture to the start of the next. The
# shell still judges each sample, including consecutive failures and position changes.
hud_pid=""
ask_hud_reader() {
  # A child that exits between two samples must not terminate the parent on SIGPIPE.
  trap '' PIPE
  printf 'read\n' >&"$hud_in" 2>/dev/null
  local sent=$?
  trap - PIPE
  [ "$sent" = 0 ] && IFS= read -r -u "$hud_out" h
}
close_hud_reader() {
  [ -n "$hud_pid" ] || return 0
  exec {hud_in}>&-
  exec {hud_out}<&-
  wait "$hud_pid" 2>/dev/null || :
  hud_pid=""
}
if { [ "$READS" -ge 5 ] || [ -n "${NAVGO_MENU_CANCEL_FILE:-}" ]; } && [ -f navhud_samples.py ]; then
  coproc NAV_HUD_READER { exec python -S -B navhud_samples.py "$GAPMS" "$OUT" --stamp; }
  hud_pid=$NAV_HUD_READER_PID
  # A named coprocess's original descriptors may be closed by Bash on child exit.
  exec {hud_in}>&"${NAV_HUD_READER[1]}" {hud_out}<&"${NAV_HUD_READER[0]}"
  # Leave just our duplicate at the write end so closing it delivers EOF.
  original_in=${NAV_HUD_READER[1]}
  exec {original_in}>&-
fi
trap 'close_hud_reader; rm -f "$TMP"' EXIT
t0=$SECONDS; ok=0; nohud=0; last=""; lastpos=""; starts=0
pos_re='^ pos=-?[0-9]+([.][0-9]+)?,-?[0-9]+([.][0-9]+)?$'
while [ $(( SECONDS - t0 )) -lt 180 ]; do
  navgo_menu_stop "$1"
  if [ -n "$hud_pid" ] && ask_hud_reader; then
    navgo_menu_stop "$1"
    # The in-process gap may cross the overall deadline after the loop's top check.
    [ $(( SECONDS - t0 )) -lt 180 ] || break
    h=${h%$'\r'}
    sample_begin=${h%% *}
    h=${h#* }
  else
    if [ -n "$hud_pid" ]; then close_hud_reader; ok=0; lastpos=""; fi
    navgo_menu_stop "$1"
    nowms; sample_begin=$NOW
    h=""
    if output=$("${NAVGO_CAPTURE[@]}" "$OUT" "navchar:$NH_HASH;hud" 2>&1); then
      while IFS= read -r line; do
        [[ "$line" == *"hud result"* ]] || continue
        if [ -n "$h" ]; then h=""; break; fi
        h=${line%$'\r'}
      done <<< "$output"
    fi
  fi
  navgo_menu_stop "$1"
  nowms; th=$NOW
  # Bash may receive an old frame after a delayed process exit or pipe read.
  # The freshness clock starts before capture. Keep the end time for spacing.
  if ! [[ "$sample_begin" =~ ^[1-9][0-9]{12}$ ]] ||
     [ "$sample_begin" -gt "$th" ] || [ $((th - sample_begin)) -gt 5000 ]; then
    h="hud result=fail reason=stale"
  fi
  case "$h" in
    "hud result=ok "*) nohud=0;;
    *)
      nohud=$((nohud+1))
      if [ $nohud -ge 3 ]; then
        echo "$(date +%T) GAVE UP: strip unreadable or game closed ($nohud reads in a row; last ${h:-no hud}); nothing sent"
        exit 2
      fi
      ;;
  esac
  m1 "$h" "focus="; f=$M
  m1 "$h" " pos="; p=$M
  m1 "$h" " speed="; s=$M
  [ -z "$f" ] && f="focus=(no hud)"
  st=$f
  if [ "$nohud" -eq 0 ] && [ "$f" = "focus=-" ] && [[ $p =~ $pos_re ]] && [ "$s" = " speed=0.000" ]; then
    if [ "$p" = "$lastpos" ]; then
      ok=$((ok+1))
    else
      # This frame is the first valid sample at this position. READS counts
      # samples, so two stationary frames need just one interval between them.
      ok=1
      [ -n "$lastpos" ] && st="focus=- moving"
    fi
    lastpos=$p
  else
    [ "$nohud" -eq 0 ] && [ "$f" = "focus=-" ] && st="focus=- moving"
    ok=0; lastpos=""
  fi
  [ "$st" != "$last" ] && printf '%(%H:%M:%S)T %s\n' -1 "$st"
  last=$st
  if [ $ok -ge $READS ]; then
    # navgo may leave a recorder or learner running. Close the request pipe
    # and reap this reader before any long-lived descendants can inherit it.
    close_hud_reader
    navgo_menu_stop "$1"
    starts=$((starts+1))
    printf '%(%H:%M:%S)T %s\n' -1 "no edit box has the focus and the character stood still for $READS reads; starting navgo $* (start $starts of 3)"
    NAVGO_LASTHUD_BEGIN="$sample_begin" NAVGO_LASTHUD="$th $h" ./navgo.sh "$@" | tee "$TMP"
    rc=${PIPESTATUS[0]}
    [ "$rc" = 130 ] && exit 130
    if [ "$rc" = "2" ] && [ $starts -lt 3 ] && grep -q -E "navgo: REFUSED: (the character is moving|speed |an edit box has the keyboard focus)" "$TMP"; then
      echo "$(date +%T) navgo refused at its own check (nothing sent); waiting again"
      ok=0; last=""; lastpos=""
      sleep 1
      continue
    fi
    exit "$rc"
  fi
  [ -n "$hud_pid" ] || sleep "$GAP"
done
navgo_menu_stop "$1"
echo "$(date +%T) GAVE UP: no $READS reads in a row without an edit box and standing still within 180 s (last $last; navgo starts refused: $starts); nothing sent"
exit 3
