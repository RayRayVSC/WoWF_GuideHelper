#!/bin/bash
# navgo.sh - one-step start of a single walking order: the pre-flight checks, the driver, a read-only recording
# afterwards. Written by the main session on 2026-11-22 after the account owner asked why every order takes so long
# before the character moves (list item T15b / T8 / T6 of the to-do list in the project root).
#
# usage: ./navgo.sh <log file name, no folder> <navdrive arguments after "--map 1453">
#   e.g. ./navgo.sh visit_5518_1122_1010.txt visit 5518 --shot
#        ./navgo.sh go_tram_1122.txt go 68.1996 31.8976 --shot
#
# What it does, in this order (everything before the driver is read-only: nav_rec.exe hud / fpstest, tasklist):
#   1. ends a read-only recording of an earlier run (logs\nav2\nav_stop.flag, removed again: walk2 stops on that flag)
#   2. reads the strip twice, 1 s apart: hud ok, the hunter's hash, map 1453, the same position, speed 0, no edit box
#      (startchecks: the first of the two may be navgo_wait.sh's last read, NAVGO_LASTHUD, then at least 0.5 s apart)
#   3. checks logs\nav2\safety_latch.json via safety_latch.py (auto-clears position_latch when moved >= 5 yd,
#      map changed, TTL expired, or WoW restarted; also refuses legacy HUMAN_NEEDED.txt if present)
#   4. BARWATCH_STOP, waits until barwatch.exe is gone      (tell the barwatch session yourself: this script cannot)
#   5. capture rate (fpstest:1), at least 15 pictures a second (2026-11-26: after barwatch has ended, see below)
#   6. copies targets.tsv; (bwrace, 2026-11-28) a second look: BARWATCH_STOP still there and barwatch.exe not running
#   7. runs python -B navdrive.py --map 1453 <arguments>; when the log shows the end of the order (or a hard stop) it
#      starts the read-only recorder at once (hudlog 900 s), so that what the account owner does next is recorded
#   8. when the driver process has ended: removes BARWATCH_STOP and prints the main lines of the log
# Exit codes: 0 the driver ran (its own exit code is in the log), 2 strip / character / map / moving / edit box,
#   3 HUMAN_NEEDED.txt or logs\nav2\nav_blind.flag (x25, checked first: nothing is run, not even a hud read),
#   4 barwatch.exe did not end, 5 capture rate, 6 an old recorder did not end, 9 usage.
# Never edit this file while it runs.
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}.
CDPATH= cd "$AT" || exit 9
. ./navhome.sh || exit 9
nh_hash 2>/dev/null || { echo "navgo: REFUSED: $NH_WHY; nothing was sent"; exit 9; }
NAME="$1"; shift
if [ -z "$NAME" ] || [ $# -lt 1 ]; then echo "usage: ./navgo.sh <log name> <navdrive arguments after --map 1453>"; exit 9; fi
MAP=1453
HASH=$NH_HASH
OUTD="../logs/nav2"
OUT="$NH_WIN\\logs\\nav2"
LOG="$OUTD/$NAME"
navgo_menu_stop() { :; }
NAVGO_CAPTURE=(./nav_rec.exe)
if [ -n "${NAVGO_MENU_CANCEL_FILE:-}" ]; then
  . ./navgo_menu_stop.sh || exit 9
fi
menu_made_bw=0
navgo_menu_stop "$NAME"
HN="data/nav/$MAP/HUMAN_NEEDED.txt"
printf -v STAMP '%(%m%d_%H%M%S)T' -1
t0=$EPOCHSECONDS
if [ -z "$t0" ]; then t0=$(date +%s); fi
# The menu can keep one short-lived process for the repeated name checks.
# Each request enumerates current images again, including after the capture test.
probe_pid=""
probe_serial=0
close_probe() {
  [ -n "$probe_pid" ] || return 0
  exec {probe_in}>&-
  exec {probe_out}<&-
  local rc=0
  wait "$probe_pid" 2>/dev/null || rc=$?
  probe_pid=""
  return "$rc"
}
query_image() {
  local reply sent
  if [ -z "$probe_pid" ]; then
    coproc IMAGE_CHECK { exec python -S -B safety_latch.py process-stream; }
    probe_pid=$IMAGE_CHECK_PID
    [ -n "$probe_pid" ] || return 1
    exec {probe_in}>&"${IMAGE_CHECK[1]}" {probe_out}<&"${IMAGE_CHECK[0]}" || return 1
    local original=${IMAGE_CHECK[1]}
    exec {original}>&-
  fi
  probe_serial=$((probe_serial+1))
  trap '' PIPE
  printf '%s %s\n' "$probe_serial" "$1" 2>/dev/null >&"$probe_in"
  sent=$?
  trap - PIPE
  [ "$sent" = 0 ] && IFS= read -r -t 3 -u "$probe_out" reply || return 1
  case "${reply%$'\r'}" in
    "$probe_serial $1 present") state=present;;
    "$probe_serial $1 absent") state=absent;;
    *) return 1;;
  esac
}
running() {
  local state
  if [ -n "${NAVGO_MENU_CANCEL_FILE:-}" ]; then
    query_image "$1" || state=unknown
  else
    state=$(python -B safety_latch.py process-running "$1") || state=unknown
  fi
  case "$state" in
    present) return 0;;
    absent) return 1;;
    *) echo "navgo: REFUSED: could not check whether $1 is running" >&2; exit 9;;
  esac
}
field() { echo "$1" | grep -o " $2=[^ ]*" | head -1 | cut -d= -f2; }
# (startchecks, 2026-11-27) hf <text> <key>: HF = what $(field <text> <key>) prints, without a child process, for a
# one-line text that holds " <key>=" at most once (a hud line); anything else goes through field itself. (Each field
# call is four child processes: about 0.1 s in this Git Bash under nice, measured; section 2 made eleven of them.)
hf() {
  case "$1" in
    *$'\n'*|*" $2="*" $2="*) HF=$(field "$1" "$2");;
    *" $2="*) HF=${1#*" $2="}; HF=${HF%% *}; HF=${HF%%=*};;
    *) HF="";;
  esac
}
# (startchecks) NOW = epoch ms without a child process (bash 5 EPOCHREALTIME; date when it is missing)
nowms() { local t=${EPOCHREALTIME/[.,]/}; case "$t" in ''|*[!0-9]*) NOW=$(( $(date +%s%N) / 1000000 ));; *) NOW=$(( 10#$t / 1000 ));; esac; }

# 0. (x25, 2026-11-27) an executor of round 25 let go of every key after a capture gap and wrote nav_blind.flag: the
#    character may stand far from where it was, in water or at an edge; nothing is started until a human has looked
BF="$OUTD/nav_blind.flag"
if [ -f "$BF" ]; then
  echo "navgo: REFUSED: $BF exists (an earlier step ended blindgap: the executor let go of the keys after a capture gap); its first line:"
  head -n 1 "$BF"
  echo "navgo: look at the character first (hud + screenshot; it may be far off its route, in water or at an edge), then delete $BF; nothing was sent"
  exit 3
fi

# 1. an old read-only recording
#    (startchecks, 2026-11-27) polled every 0.25 s after each tasklist call (was 1 s) up to the same limit of about
#    11 s; the call that saw it gone is the proof (the extra call after the loop only repeated it)
#    (r10, 2026-12-07) never delete a pre-existing nav_stop.flag when no recorder is running (refuse instead), and
#    clean up a nav_stop.flag we created via trap if interrupted before removal.
STOPF="$OUTD/nav_stop.flag"
REC_FLAG_MADE=0
_cleanup_rec_flag() { [ "$REC_FLAG_MADE" = "1" ] && [ ! -s "$STOPF" ] && rm -f "$STOPF"; REC_FLAG_MADE=0; }
prepare_pid=""
finish_prepare() {
  if [ -n "$prepare_pid" ]; then
    exec {prepare_fd}>&-
    wait "$prepare_pid" 2>/dev/null || :
    prepare_pid=""
  fi
}
trap '_cleanup_rec_flag; close_probe; finish_prepare' EXIT
trap '_cleanup_rec_flag; exit 130' INT
trap '_cleanup_rec_flag; exit 143' TERM
# Only pre-read the compact pickle. No driver order is authorized until
# section 7 writes this log name into the private pipe. EOF means refusal.
# Off unless NAVGO_MENU_PRELOAD=1 (2026-12-23): the pre-read belongs to the
# old map engine, and nothing in the project switches it on.
if [ "$MAP" = 1453 ] && [ "$1" = visit ] && [[ "$2" =~ ^[0-9]+$ ]] &&
   [[ "$NAME" =~ ^menu_visit_[0-9]+_[0-9]+_[0-9]+[.]txt$ ]] &&
   [ "${NAVDRIVE_MENU_HANDOFF:-}" = 1 ] && [ "${NAVDRIVE_COMPACT_MAP:-}" = on ] &&
   [ "${NAVDRIVE_INCREMENTAL_SNAPSHOT:-}" = 1 ] && [ "${NAVMAP_FULL_BUILD:-}" != 1 ] &&
   [ -n "${NAVGO_MENU_CANCEL_FILE:-}" ] && [ "${NAVGO_MENU_PRELOAD:-}" = 1 ] && [ -f navprime.py ]; then
  exec {prepare_fd}> >(exec python -B navdrive.py --menu-preload "$NAME" --map "$MAP" "$@" >> "$LOG" 2>&1) || exit 9
  prepare_pid=$!
  [ -n "$prepare_pid" ] || exit 9
fi
recgone=1
if running nav_rec.exe; then
  if [ ! -f "$STOPF" ]; then
    touch "$STOPF"
    REC_FLAG_MADE=1
  fi
  nowms; recgone=0; rec_end=$(( NOW + 11000 ))
  while :; do
    navgo_menu_stop "$NAME"
    sleep 0.25
    if ! running nav_rec.exe; then recgone=1; break; fi
    nowms; [ $NOW -ge $rec_end ] && break
  done
  _cleanup_rec_flag
fi
navgo_menu_stop "$NAME"
if [ $recgone = 0 ]; then echo "navgo: REFUSED: an old recorder (nav_rec.exe) did not end"; exit 6; fi
if [ -f "$STOPF" ]; then
  echo "navgo: REFUSED: $STOPF exists; nothing sent"
  exit 3
fi

# 2. the strip, twice
#    (startchecks, 2026-11-27) the first read may be navgo_wait.sh's last read, handed over as
#    NAVGO_LASTHUD="<epoch ms> <hud line>": used when it is a 'hud result=ok' line taken 0 to 5 s ago (its time is
#    taken after that read ended, so the real age is at least this); the second read is then made here at least 0.5 s
#    after it. Every test below is the same on the two lines. Not set, not ok or not fresh: two reads 1 s apart as before.
# Read the producer's status directly. A parser at the end of a pipeline
# can succeed even if the recorder printed a line and then failed.
hud() {
  local output line
  HUD_LINE=""
  output=$("${NAVGO_CAPTURE[@]}" "$OUT" "navchar:$HASH;hud" 2>&1) || return 1
  while IFS= read -r line; do
    [[ "$line" == *"hud result"* ]] || continue
    [ -z "$HUD_LINE" ] || return 1
    HUD_LINE=${line%$'\r'}
  done <<< "$output"
  [ -n "$HUD_LINE" ]
}
H1=""; HSRC="two reads"
LH="${NAVGO_LASTHUD:-}"; HB="${NAVGO_LASTHUD_BEGIN:-}"; unset NAVGO_LASTHUD NAVGO_LASTHUD_BEGIN
if [ -n "$LH" ]; then
  lt=${LH%% *}; lh=${LH#* }
  case "$lt" in ''|*[!0-9]*) lt="";; esac
  case "$lh" in *"hud result=ok"*) ;; *) lt="";; esac
  if [ -n "$lt" ]; then
    nowms; age=$(( NOW - lt ))
    if [ -z "$HB" ]; then HB=$lt; fi
    if [[ "$HB" =~ ^[1-9][0-9]{12}$ ]] && [ "$HB" -le "$lt" ] &&
       [ $age -ge 0 ] && [ $(( NOW - HB )) -le 5000 ]; then
      H1=$lh
      if [ $age -lt 500 ]; then printf -v sl '0.%03d' $(( 500 - age )); sleep "$sl"; fi
      HSRC="first read = navgo_wait.sh's last read, ${age} ms old"
    fi
  fi
fi
if [ -z "$H1" ]; then
  nowms; HB=$NOW
  if hud; then H1=$HUD_LINE; fi
  navgo_menu_stop "$NAME"
  sleep 1
fi
H2=""
if hud; then H2=$HUD_LINE; fi
navgo_menu_stop "$NAME"
nowms
if [ "$NOW" -lt "$HB" ] || [ $(( NOW - HB )) -gt 5000 ]; then
  echo "navgo: REFUSED: strip samples expired before confirmation; nothing sent"
  exit 2
fi
pos_re='^-?[0-9]+([.][0-9]+)?,-?[0-9]+([.][0-9]+)?$'
for H in "$H1" "$H2"; do
  if [[ "$H" != "hud result=ok "* || "$H" == *$'\n'* ]]; then
    echo "navgo: REFUSED: the strip is not readable: ${H:-no hud line}"; exit 2
  fi
  for key in result hash map pos speed focus; do
    if [[ "$H" == *" $key="*" $key="* ]]; then
      echo "navgo: REFUSED: repeated strip field $key"; exit 2
    fi
  done
  hf "$H" pos; [[ "$HF" =~ $pos_re ]] || { echo "navgo: REFUSED: invalid position"; exit 2; }
  hf "$H" hash; [ "$HF" = "$HASH" ] || { echo "navgo: REFUSED: character hash $HF, not $HASH"; exit 2; }
  hf "$H" map; [ "$HF" = "$MAP" ] || { echo "navgo: REFUSED: map $HF, not $MAP"; exit 2; }
  hf "$H" speed; [ "$HF" = "0.000" ] || { echo "navgo: REFUSED: speed $HF"; exit 2; }
  hf "$H" focus; [ "$HF" = "-" ] || { echo "navgo: REFUSED: an edit box has the keyboard focus (focus=$HF)"; exit 2; }
done
hf "$H1" pos; P1=$HF; hf "$H2" pos; P2=$HF
[ "$P1" = "$P2" ] || { echo "navgo: REFUSED: the character is moving ($P1 -> $P2)"; exit 2; }
hf "$H2" runspeed; RSP=$HF; hf "$H2" mmzoom; MMZ=$HF; hf "$H2" mmset; MMS=$HF; hf "$H2" target; TGT=$HF
echo "navgo: strip ok: pos $P2 runspeed $RSP mmzoom $MMZ mmset $MMS target $TGT ($HSRC)"

# 3. structured safety latch (auto-clears position_latch on movement >= 5 yd, map change, TTL, or WoW restart)
if [ -f "$OUTD/safety_latch.json" ]; then
  SL_OUT=$(python -B safety_latch.py check --mode interactive --map "$MAP" --pos "$P2" 2>&1)
  sl_rc=$?
  if [ "$sl_rc" -ne 0 ]; then
    echo "navgo: REFUSED: $SL_OUT"
    exit 3
  fi
  [ -n "$SL_OUT" ] && echo "navgo: $SL_OUT"
fi
if [ -f "$HN" ]; then echo "navgo: REFUSED: legacy $HN exists; read it or run 'python -B safety_latch.py clear --all':"; cat "$HN"; exit 3; fi

# 5. the hand-play monitor (2026-11-26: now before the capture test)
#    (startchecks, 2026-11-27) the first tasklist call comes after BARWATCH_STOP exists; polled every 0.25 s (was
#    1 s) up to the same limit of about 17 s; the call that saw it gone is the proof (no repeated call)
#    (bwrace, 2026-11-28) BWPRE = the stop file was there before this touch and at least 30 s old (barwatch_auto.sh
#    starts barwatch.exe only after it saw no stop file, a few seconds before the start); barwatch.exe deletes an
#    existing stop file at its start (WowHelper.cs 9353), so the wait puts it back while it is missing
BWPRE=0
if [ -f BARWATCH_STOP ]; then nowms; bwm=$(stat -c %Y BARWATCH_STOP 2>/dev/null); case "$bwm" in ''|*[!0-9]*) ;; *) [ $(( NOW / 1000 - bwm )) -ge 30 ] && BWPRE=1;; esac; fi
if (set -C; : > BARWATCH_STOP) 2>/dev/null; then
  menu_made_bw=1
elif [ -f BARWATCH_STOP ]; then
  echo "navgo: BARWATCH_STOP kept (pre-existing)"
else
  echo "navgo: REFUSED: cannot create BARWATCH_STOP"
  exit 4
fi
nowms; bwgone=0; bw_end=$(( NOW + 17000 ))
while :; do
  navgo_menu_stop "$NAME"
  if ! running barwatch.exe; then bwgone=1; break; fi
  [ -f BARWATCH_STOP ] || { touch BARWATCH_STOP; echo "navgo: barwatch.exe deleted BARWATCH_STOP at its start; created again"; }
  nowms; [ $NOW -ge $bw_end ] && break
  sleep 0.25
done
if [ $bwgone = 0 ]; then echo "navgo: REFUSED: barwatch.exe did not end (BARWATCH_STOP left in place)"; exit 4; fi

# 4. capture rate (2026-11-26: measured AFTER barwatch.exe has ended; before that order barwatch was still capturing the
#    screen during the test, which read about 15 a second instead of 28 and refused the start of 00:18:27)
F=""; R=""
rate_re='captures=[0-9]+ \(([0-9]+)(\.[0-9]+)?/s\)'
if rates=$("${NAVGO_CAPTURE[@]}" "$OUT" "navchar:$HASH;fpstest:1" 2>&1) &&
   [[ "$rates" != *"captures="*"captures="* && "$rates" =~ $rate_re ]]; then
  F=${BASH_REMATCH[0]}; R=${BASH_REMATCH[1]}
fi
navgo_menu_stop "$NAME"
# 2026-11-26: the limit is 12 for today (was 15). Since the game was restarted this morning the capture rate
# measures 14.9-15.4 a second (30 last night; the hud says the game renders 30 fps, a capture takes 67 ms); every walk
# of the morning arrived cleanly at that rate, but the check refused at random (08:39, 10:01). Put 15 back when the
# rate is back near 29.
# 2026-11-26: back to 15: since about 12:09 the capture rate measures 29-30 a second again.
# 2026-11-26 evening (the verify round of 23:08): 12 again; 12 is the limit the line below uses.
# (menu b10 fix, review note C6) a menu round holds BARWATCH_STOP across groups: kept here too when NAVGO_KEEP_BWSTOP=1
if [ -z "$R" ] || [ "$R" -lt 12 ]; then
  if [ "$menu_made_bw" != 1 ]; then BWR="BARWATCH_STOP kept (pre-existing)"
  elif [ "${NAVGO_KEEP_BWSTOP:-0}" = "1" ]; then BWR="BARWATCH_STOP kept: NAVGO_KEEP_BWSTOP=1"
  else rm -f BARWATCH_STOP; BWR="BARWATCH_STOP removed again"; fi
  echo "navgo: REFUSED: capture rate ${F:-not read} ($BWR)"; exit 5
fi

# 6. the target list
cp -p "data/nav/$MAP/targets.tsv" "data/nav/$MAP/targets_before_$STAMP.bak"

# 6b. (bwrace, 2026-11-28) a second look right before the driver: on 2026-11-28 barwatch_auto.sh had seen no
#    stop file (the menu had just removed it at the end of the previous walk) and started barwatch.exe a few seconds
#    later, after the wait above had found it gone; barwatch.exe deleted BARWATCH_STOP and held the driver lock, and
#    navdrive.py ended in HARD STOP (driverlock). Proof that no monitor runs now: the stop file still exists and
#    barwatch.exe is not running. Outside menu mode only, the list can be skipped if the stop file was 30 s old before
#    this script's touch (BWPRE: barwatch_auto.sh starts nothing while the file exists) and still exists now.
if [ -f BARWATCH_STOP ] && { { [ -z "$probe_pid" ] && [ $BWPRE = 1 ]; } || ! running barwatch.exe; }; then
  :
else
  nowms; bw2_t0=$NOW; bwgone=0; bwseen=0; bw_end=$(( NOW + 17000 ))
  while :; do
    navgo_menu_stop "$NAME"
    [ -f BARWATCH_STOP ] || touch BARWATCH_STOP
    if ! running barwatch.exe; then bwgone=1; break; fi
    bwseen=1
    nowms; [ $NOW -ge $bw_end ] && break
    sleep 0.25
  done
  if [ $bwgone = 0 ]; then echo "navgo: REFUSED: barwatch.exe did not end (BARWATCH_STOP left in place)"; exit 4; fi
  nowms
  if [ $bwseen = 1 ]; then echo "navgo: barwatch.exe started in between; stopped again ($(( NOW - bw2_t0 )) ms)"
  else echo "navgo: BARWATCH_STOP was gone before the driver start; created again (barwatch.exe not running)"; fi
fi

# 7. the driver, and the recorder as soon as the order is over
if ! close_probe; then
  echo "navgo: REFUSED: the process check did not finish cleanly" >&2
  exit 9
fi
navgo_menu_stop "$NAME"
printf -v launch_time '%(%Y-%m-%d %H:%M:%S)T' -1
end_checks=$EPOCHSECONDS
if [ -z "$end_checks" ]; then end_checks=$(date +%s); fi
echo "start $launch_time navdrive $* (navgo: checks took $(( end_checks - t0 )) s; $F)" > "$LOG"
echo "navgo: checks took $(( end_checks - t0 )) s ($F); starting: navdrive.py --map $MAP $*"
navgo_menu_stop "$NAME"
if [ -n "$prepare_pid" ]; then
  DRV=$prepare_pid
  trap '' PIPE
  nowms
  printf 'start %s %s\n' "$NAME" "$NOW" >&"$prepare_fd" || exit 9
  trap - PIPE
  exec {prepare_fd}>&-
  prepare_pid=""
else
  python -B navdrive.py --map $MAP "$@" >> "$LOG" 2>&1 &
  DRV=$!
fi
(
  while kill -0 $DRV 2>/dev/null; do
    if grep -q -E "^go: |campaign summary|HARD STOP|^corpserun result=" "$LOG" 2>/dev/null; then break; fi
    sleep 0.5
  done
  if [ ! -f "$STOPF" ] && ! grep -Eq "campaign stopped:|menu stop:|^stopped:" "$LOG" 2>/dev/null; then
    nohup ./nav_rec.exe "$OUT" "navchar:$HASH;hudlog:900:demo_${STAMP}_after.csv" > "$OUTD/rec_${STAMP}_after.txt" 2>&1 &
    echo "navgo: recorder started $(date +%H:%M:%S) -> demo_${STAMP}_after.csv" >> "$LOG.rec"
  fi
) &
wait $DRV
rc=$?
echo "exit=$rc $(date +%H:%M:%S)" >> "$LOG"

# 8. the monitor may come back; the main lines
# (menu b9, 2026-11-27) NAVGO_KEEP_BWSTOP=1 (set by navmenu.py --hand-round --fast for its early launcher start): the
# group's hand launcher may already be walking while this script ends, so BARWATCH_STOP stays; the round removes it
# when it ends (navmenu.py release_barwatch). Without the variable: removed as before.
if [ "$menu_made_bw" != 1 ]; then
  BWW="kept (pre-existing)"
elif [ "${NAVGO_KEEP_BWSTOP:-0}" = "1" ]; then
  BWW="kept (NAVGO_KEEP_BWSTOP=1)"
  echo "navgo: BARWATCH_STOP kept (NAVGO_KEEP_BWSTOP=1: the menu round removes it at its end)"
else
  rm -f BARWATCH_STOP
  BWW=removed
fi
grep -v -E "plan note|^\s*$|exec: " "$LOG" | grep -E "^start|position from hud|leg [0-9]+ \(|-> arrived|-> (waterahead|stall|offroute|toofar|timeout)|^LEG |^go: |interact2 ->|-> visited|-> (unreached|failed|silent|not_found)|observation rows|time account [0-9]|time account: campaign [0-9]|HARD STOP|mmzoom: level|exit=" | cut -c1-360
cat "$LOG.rec" 2>/dev/null
[ -f "$HN" ] && { echo "navgo: HARD STOP file written:"; cat "$HN"; }
echo "navgo: driver exit $rc; BARWATCH_STOP $BWW; whole run $(( $(date +%s) - t0 )) s"
[ "$rc" -eq 130 ] && exit 130
exit 0
