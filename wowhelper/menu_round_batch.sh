#!/bin/bash
# menu_round_batch.sh - (2026-11-25, the order-taking session; v2 2026-11-26) a round of NPC visits in
# batches: the ids of a list go to the driver <size> at a time as ONE order each,
#     bash navgo_wait.sh menu_batch_<label>_<nn>.txt campaign --ids <id,id,...> --revisit [$ROUND_EXTRA]
# so the fixed cost of an order (checks, map load, the cache save at the end: about 60 s) is paid once per batch and
# not once per NPC (the account owner, 2026-11-25: use the character's time well; 22:58: faster).
# This script sends nothing itself; it starts navgo_wait.sh, reads the driver log and decides whether to go on.
#
# v4: refuses to start while another round is alive (data/npcmenu/ROUND_RUNNING holds its pid).
# usage: [ROUND_EXTRA="--explore"] bash menu_round_batch.sh <list file: one npc id per line> <label> [batch size, default 10]
# Written per batch:
#   ../logs/nav2/menu_batch_<label>_<nn>.txt   the driver log (navgo's), .out = navgo's own output
#   data/npcmenu/round_<label>_batches.tsv     one line per batch: log name, navgo exit, seconds, ids, driver exit line
#   data/npcmenu/round_<label>_notrun.txt      ids of a started batch without any result line in its log
#   data/npcmenu/menu_runs.tsv                 one row per NPC with a result (navmenu.py --batch-record, after each batch)
# Stops (exit code 3): before a batch when data/npcmenu/ROUND_STOP or data/nav/1453/HUMAN_NEEDED.txt exists; after a
#   batch whose log has a HARD STOP, a "stopped" line or no exit line; after 3 starts in a row that navgo refused;
#   v2: after TWO batches in a row that ended "stuck" at the same place (a dead end: no route to any target from where
#   the character stands; one stuck batch alone is normal in a list of NPCs without a known route).
#   v3 (2026-11-26): after a batch of 3 or more targets in which no leg was walked and none was reached (the
#   character stood on the lower floor of the mining house for three batches, 01:38-01:48).
# v2 (analysis of the night of 2026-11-25, items 2, 10, 11): a revisit result is written by the driver as
#   "NOTICE: target <id> was visited before; this pass ended <state>" and counts as a result here (shown as
#   <id>:revisit_<state>; silent / no_dialogue count as reached); each batch is recorded in the menu's runs file at
#   once; the ids not yet sent are written to data/npcmenu/round_<label>_rest.txt when the round ends early.
# To stop a walk that is running: data/nav/STOP (the driver's own stop file).
# Never edit this file while it runs (replace it with mv: a running copy keeps the old file).
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}.
CDPATH= cd "$AT" || exit 9
LIST="$1"; LABEL="$2"; SIZE="${3:-10}"; EXTRA="${ROUND_EXTRA:-}"   # ROUND_EXTRA: more campaign arguments, e.g. --explore
if [ ! -f "$LIST" ] || [ -z "$LABEL" ]; then echo "usage: bash menu_round_batch.sh <list file> <label> [batch size]"; exit 9; fi
case "$SIZE" in ''|*[!0-9]*|0) echo "batch size must be a whole number above 0"; exit 9;; esac
OUTD=../logs/nav2
LOG=$OUTD/menu_round_$LABEL.txt
STOPF=data/npcmenu/ROUND_STOP
HN=data/nav/1453/HUMAN_NEEDED.txt
MAN=data/npcmenu/round_${LABEL}_batches.tsv
NOTRUN=data/npcmenu/round_${LABEL}_notrun.txt
REST=data/npcmenu/round_${LABEL}_rest.txt
say() { echo "$(date +%H:%M:%S) $*" | tee -a $LOG; }
mapfile -t IDS < <(tr -d '\r' < "$LIST" | awk '$1 ~ /^[0-9]+$/ {print $1}')
total=${#IDS[@]}
[ "$total" -gt 0 ] || { echo "no npc id in $LIST"; exit 9; }
# v4 (2026-11-26): one round at a time. At 03:17 a second round and two single orders were started while an
# earlier round was still alive (its stop files had been removed too early); the executor's single-driver lock refused
# the second driver, nothing was sent twice, but both rounds ended with a hard stop. The mark holds this script's pid.
RUNMARK=data/npcmenu/ROUND_RUNNING
# menu b5 (2026-11-26): "navmenu.py --hand-round --live" writes the mark too, as win:<Windows pid> (a Python process
# has no Git Bash pid that kill -0 could test); such a pid is looked up with tasklist.
# menu b5 review: a tasklist that fails or prints nothing counts as alive (navmenu.py does the same: refuse rather than
# run two rounds); and the menu's lock data/npcmenu/menu_live.lock (Windows pid of a navmenu.py that walks: a detail
# page action or a --hand-round) refuses the round too.
winalive() {
  case "$1" in ''|*[!0-9]*) return 0;; esac
  tl=$(tasklist //FI "PID eq $1" //NH 2>/dev/null); trc=$?
  [ $trc -ne 0 ] && return 0
  [ -z "$(echo "$tl" | tr -d ' \r\n')" ] && return 0
  echo "$tl" | grep -q " $1 "
}
if [ -f "$RUNMARK" ]; then
  op=$(head -n 1 "$RUNMARK" | awk '{print $1}')
  alive=0
  case "$op" in
    win:*) winalive "${op#win:}" && alive=1;;
    *) [ -n "$op" ] && kill -0 "$op" 2>/dev/null && alive=1;;
  esac
  if [ $alive = 1 ]; then echo "REFUSED: another round is running (pid $op: $(sed -n 2p "$RUNMARK")); stop it with data/npcmenu/ROUND_STOP and wait until $RUNMARK is gone"; exit 8; fi
fi
MLOCK=data/npcmenu/menu_live.lock
if [ -f "$MLOCK" ]; then
  lp=$(head -n 1 "$MLOCK" | awk '{print $1}')
  if [ -n "$lp" ] && winalive "$lp"; then echo "REFUSED: the menu walks (lock $MLOCK, Windows pid $lp: $(head -n 1 "$MLOCK" | cut -c1-60)); wait until it has ended"; exit 8; fi
fi
{ echo "$$"; echo "$LABEL started $(date +%H:%M:%S)"; } > "$RUNMARK"
trap 'rm -f "$RUNMARK"' EXIT
say "batch round $LABEL: $total NPC(s) from $LIST, $SIZE per batch${EXTRA:+, extra arguments: $EXTRA}"
i=0; k=0; refused=0; reached=0; tried=0; ENDED=0; laststuck=""
while [ $i -lt $total ]; do
  if [ -f "$STOPF" ]; then say "END stopped by $STOPF before batch $((k+1)) ($i of $total ids started)"; ENDED=1; break; fi
  if [ -f "$OUTD/safety_latch.json" ] || [ -f "$OUTD/nav_blind.flag" ]; then
    SL_OUT=$(python -B safety_latch.py check --mode batch --map 1453 2>&1)
    if [ $? -ne 0 ]; then say "END safety latch active before batch $((k+1)) ($i of $total ids started): $(echo "$SL_OUT" | tr '\n' ' ' | cut -c1-220)"; ENDED=1; break; fi
  fi
  if [ -f "$HN" ]; then say "END $HN exists before batch $((k+1)) ($i of $total ids started): $(tail -n 2 $HN | tr '\n' ' ' | cut -c1-220)"; ENDED=1; break; fi
  chunk=("${IDS[@]:$i:$SIZE}")
  csv=$(IFS=,; echo "${chunk[*]}")
  k=$((k+1))
  LN=menu_batch_${LABEL}_$(printf %02d $k).txt
  if [ -e "$OUTD/$LN" ]; then say "END the log name $LN exists already (label used before?)"; ENDED=1; break; fi
  t0=$(date +%s)
  bash navgo_wait.sh "$LN" campaign --ids "$csv" --revisit $EXTRA > "$OUTD/${LN%.txt}.out" 2>&1
  rc=$?
  el=$(( $(date +%s) - t0 ))
  if [ ! -s "$OUTD/$LN" ]; then
    refused=$((refused+1))
    say "batch $k ($csv): NOT started (navgo exit $rc after $el s: $(grep -a -E 'REFUSED|GAVE UP' "$OUTD/${LN%.txt}.out" | tail -n 1 | cut -c1-160)); refused in a row: $refused"
    if [ $refused -ge 3 ]; then say "END 3 starts in a row were refused: look at the capture rate, the display, the game window, an open edit box"; ENDED=1; break; fi
    k=$((k-1)); mv -f "$OUTD/${LN%.txt}.out" "$OUTD/${LN%.txt}_refused_$(date +%H%M%S).out"
    sleep 20
    continue
  fi
  refused=0
  i=$((i+${#chunk[@]}))
  tried=$((tried+${#chunk[@]}))
  ex=$(grep -a -E "^exit=" "$OUTD/$LN" | tail -n 1 | cut -c1-40)
  printf '%s\t%s\t%s\t%s\t%s\n' "$LN" "$rc" "$el" "$csv" "${ex:-none}" >> "$MAN"
  res=$(grep -a -o -E "target [0-9]+ -> [a-z_]+|NOTICE: target [0-9]+ was visited before; this pass ended [a-z_]+" "$OUTD/$LN" | awk '$1=="NOTICE:"{print $3":revisit_"$NF; next}{print $2":"$4}' | tr '\n' ' ')
  ok=$(grep -a -c -E "target [0-9]+ -> (visited|silent|no_dialogue)|NOTICE: target [0-9]+ was visited before; this pass ended (silent|no_dialogue)" "$OUTD/$LN")
  reached=$((reached+ok))
  missing=""
  for id in "${chunk[@]}"; do
    grep -a -q -E "target $id -> |NOTICE: target $id was visited before" "$OUTD/$LN" || { missing="$missing $id"; echo "$id" >> "$NOTRUN"; }
  done
  say "batch $k: ${#chunk[@]} ids in $el s, reached $ok; ${ex:-no exit line}; results: ${res:-none}${missing:+; no result for:$missing}"
  br=$(python -B navmenu.py --batch-record "$LN" --ids "$csv" --batch-command "navgo_wait.sh $LN campaign --ids $csv --revisit $EXTRA" --navgo-exit "$rc" 2>&1 | tail -n 1 | cut -c1-200)
  say "batch $k: recorded in the menu: ${br:-no answer from navmenu.py --batch-record}"
  legs=$(grep -a -c "^LEG [0-9]" "$OUTD/$LN")
  noreach=$(grep -a -c "known ground does not reach the stand options" "$OUTD/$LN")
  if [ "$legs" = 0 ] && [ "$noreach" -ge 3 ] && [ "$ok" = 0 ]; then say "END batch $k: no leg walked for ${#chunk[@]} targets and none reached: the character may stand where known ground does not lead out (a pocket, another floor); look before going on"; ENDED=1; break; fi
  if grep -a -q "HARD STOP" "$OUTD/$LN"; then say "END batch $k ended with: $(grep -a 'HARD STOP' "$OUTD/$LN" | tail -n 1 | cut -c1-260)"; ENDED=1; break; fi
  if grep -a -q -E "^(campaign )?stopped: |campaign stopped" "$OUTD/$LN"; then say "END batch $k was stopped: $(grep -a -E 'stopped' "$OUTD/$LN" | tail -n 1 | cut -c1-200)"; ENDED=1; break; fi
  if [ -z "$ex" ]; then say "END batch $k has no exit line"; ENDED=1; break; fi
  st=$(grep -a -o -E "campaign: stuck: no route to any target from [0-9.]+,[0-9.]+" "$OUTD/$LN" | tail -n 1 | awk '{print $NF}')
  if [ -n "$st" ]; then
    if [ "$st" = "$laststuck" ]; then say "END two batches in a row ended stuck at $st: a dead end? (no route to any target from there)"; ENDED=1; break; fi
    say "batch $k ended stuck at $st (no route to two targets in a row from there); going on with the next batch"
    laststuck="$st"
  else
    laststuck=""
  fi
done
if [ $ENDED = 1 ] && [ $i -lt $total ]; then
  printf '%s\n' "${IDS[@]:$i}" > "$REST"
  say "ids not sent: $((total-i)), written to $REST"
fi
say "batch round $LABEL summary: $tried of $total ids sent in $k batch(es), reached $reached"
[ $ENDED = 1 ] && exit 3
exit 0
