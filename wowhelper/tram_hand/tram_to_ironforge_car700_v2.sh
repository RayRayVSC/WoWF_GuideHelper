#!/bin/bash
# tram_to_ironforge_car700_v2.sh - (2026-12-02, wowhelper_dev/travel_routes/tram, staged for review) the install
# candidate of the NEW car rule, side by side with the installed tram_to_ironforge_car700.sh (that file stays as it
# is). = wowhelper_dev/tram_fix/tram_hand/tram_to_ironforge_car700.sh of 2026-11-26 (sha1 eecfabe6...), changed only:
#   - the last output line is always "TRAVEL_END code=<n> why=<word> pos=<x,y> map=<id>" (printed by the EXIT trap,
#     after the script's own END line): code = the exit status (0 arrived in Ironforge, 1 stopped, 2 TRAM_DRY end,
#     9 bad settings); why = one word (see te_why below); pos = the map position, or the world X,Y while map=0 (the
#     tram instance has no map position); "unknown" when no strip could be read;
#   - Only a locally created, unchanged monitor hold is released on exit.
#   - TRAM_DRY=1 ends with exit 2 instead of 0 (no key was sent and the character still stands at the platform edge);
#   - the two Chinese words of the original header and start line are written in English (ASCII-only .sh rule).
# Executables as in the tram_fix version: ./nav_rec.exe (reads), ./nav_r21.exe (keys, walk2), ./barwatch_probe.exe
# (pictures). Helpers: tram_hand/tram_ourcar.py + tram_hand/cyan3.py (installed next to this file).
# ---- original header (tram_fix version) ----
# tram_to_ironforge.sh - (2026-11-25, main session) the account owner's order "walk to Ironforge".
# Start: the hunter stands at the end of the walked ground in front of the Deeprun Tram portal in Stormwind
# (map 1453, 68.1996,31.8976; navgo walks there). The steps are this morning's hand steps (to-do list T16,
# "11-25 test"), chained; every key hold is checked by the world coordinates before and after:
#   C. walk2 25 yd straight into the portal (ends at the loading screen), wait for the tram instance
#      (map 0, world about 67.8,2491.0, facing south = strip heading 90).
#   D. W holds south along Y 2491.0 to the platform edge (world X 10.4; the edge is 10.1, the car floor 5.6).
#   E. wait for a car that ARRIVES while we watch (cyan crystal count < 500, then >= 2500 twice within 15 %),
#      then one W hold onto the car floor (X about 5.6).
#   F. ride (about 60 s, world Y 2491 -> 8.7); when Y < 100 and the position stands still for 3 reads:
#      S 1500 ms at once (back off the car to the hall side, X about 12.5).
#   G. LEFT 1000 ms (turn round, strip heading +180), W holds north along Y 8.7 to X 65, one last W 1500 ms
#      into the portal; wait for Ironforge (map 1455).
#   H. screenshot, release owned hold, read-only recorder for one hour (Ironforge has no walked ground yet).
# No retry of a failed key step: any surprise ends the script with the reason and nothing more is sent.
# tram_fix (2026-11-26, wowhelper_dev/tram_fix/tram_fix_notes.md): step E decides by tram_hand/tram_ourcar.py
# (car on OUR track = crystals low in the picture), check 2 before the key, TRAM_DRY=1 = no boarding key.
# TRAM_TEST_WH (unset in real use) points the script at a folder of fake executables for the offline tests;
# unset, every path is the same as before (tram_fix, 2026-11-26).
# Never edit this file while it runs.
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
CDPATH= cd "${TRAM_TEST_WH:-$AT}" && . ./navhome.sh && nh_hash || { echo "TRAVEL_END code=9 why=usage pos=unknown map=unknown"; exit 9; }
# (v2) the result line for the menu, printed by the EXIT trap after everything else. TE_WHY is set before each exit;
# the strip is read once more (read-only) when the readers are defined (TE_READY=1); TE_BWSTOP is set in step B.
TE_WHY=usage; TE_READY=0; TE_BWSTOP=""; F=""
te_f() { local re=" $1=([^ ]*)"; [[ $F =~ $re ]] && printf '%s' "${BASH_REMATCH[1]}"; }   # field of the last strip read
te_why() {  # te_why <fail message>: the one-word reason of a stop
  case "$1" in
    "B: barwatch"*) TE_WHY=barwatch;;
    B:*) TE_WHY=start;;
    C:*) TE_WHY=portal_in;;
    D:*) TE_WHY=edge;;
    "E: car image"*) TE_WHY=car_image;;
    "E: no new car"*) TE_WHY=no_car;;
    "E: moved"*) TE_WHY=moved;;
    "E: not on the car floor"*) TE_WHY=not_on_car;;
    E:*) TE_WHY=car;;
    "F: the car did not leave"*) TE_WHY=car_stood;;
    "F: ride watch"*) TE_WHY=ride;;
    F:*) TE_WHY=exit_step;;
    "G: heading"*) TE_WHY=turn;;
    "G: Ironforge not reached"*) TE_WHY=portal_out;;
    G:*) TE_WHY=walk_out;;
    "key "*) TE_WHY=keyguard;;
    *) TE_WHY=stopped;;
  esac
}
travel_end() {
  local c=$? F0 m p w
  if [ "$TE_READY" = 1 ]; then F0=$F; rd; [ -n "$(te_f map)" ] || F=$F0; fi
  if [ -n "$TE_BWSTOP" ]; then
    python -B -S tram_hand/stop_guard.py release bw "$TE_BWSTOP" >> "$LOG" 2>&1
  fi
  m=$(te_f map); p=$(te_f pos); w=$(te_f world)
  if [ "$m" = "0" ] && [ -n "$w" ]; then p=${w%,*}; fi
  [ -n "$p" ] || p=unknown
  [ -n "$m" ] || m=unknown
  [ -n "$LOG" ] && echo "$(date +%H:%M:%S.%N | cut -c1-12) TRAVEL_END code=$c why=$TE_WHY pos=$p map=$m" >> "$LOG"
  echo "TRAVEL_END code=$c why=$TE_WHY pos=$p map=$m"
}
trap travel_end EXIT
WHA="$PWD"
SP="$(cygpath -m "$WHA")/tram_hand"
OUTD=../logs/nav2
OUT="$(cygpath -w $OUTD)"
OUTF="$(cygpath -m $OUTD)"
Q=../logs/quest_1124
D="$(cygpath -w $Q)"
STAMP=$(date +%m%d_%H%M%S)
LOG=$OUTD/tram_to_if_$STAMP.txt
CAR_MIN=${CAR_MIN:-700}           # tram_fix: the count part of the car decision (was the literal 700 in step E)
EMPTY_MAX=${EMPTY_MAX:-500}       # tram_fix: was the literal 500 in step E
case "$CAR_MIN$EMPTY_MAX" in *[!0-9]*) echo "CAR_MIN / EMPTY_MAX must be whole numbers"; exit 9;; esac
[ "$CAR_MIN" -gt "$EMPTY_MAX" ] || { echo "CAR_MIN must be larger than EMPTY_MAX"; exit 9; }
CHECK2=${TRAM_CHECK2:-veto}       # check 2 before the boarding key: veto (default) or log (tram_fix, 2026-11-26)
case "$CHECK2" in veto|log) ;; *) echo "TRAM_CHECK2 must be veto or log"; exit 9;; esac
nh_exe nav_r21.exe && EXE=$NH_EXE && nh_exe barwatch_probe.exe && PROBE=$NH_EXE || exit 9
TE_WHY=stopped
HASH=$NH_HASH
NAVPFX="anychar;navchar:$HASH;navset:fallms:600;navset:iaclickhbox:1;navset:keyrunwalk:NUMDIV;navset:reaimnoprogress:0;navset:maxreaims:30"
ts() { date +%H:%M:%S.%N | cut -c1-12; }
say() { echo "$(ts) $*" | tee -a $LOG; }
note() { echo "$(ts) $*" >> $LOG; }
fail() { say "END STOPPED: $*"; te_why "$*"; exit 1; }
running() {
  local rows
  rows=$(tasklist //FI "IMAGENAME eq $1" 2>/dev/null) || return 0
  [ -n "$rows" ] || return 0
  grep -iFq -- "$1" <<< "$rows"
}
F=""
rd() { F=" $(./nav_rec.exe "$OUT" "navchar:$HASH;hud" 2>&1 | tr '\r\n' '  ')"; }
fld() { echo "$F" | grep -o -E " $1=[^ ]*" | head -1 | cut -d= -f2; }
wx() { fld world | cut -d, -f1; }
wy() { fld world | cut -d, -f2; }
num() { awk -v a="$1" 'BEGIN{exit !(a ~ /^-?[0-9]+(\.[0-9]+)?$/)}'; }
near() { awk -v a="$1" -v b="$2" -v t="$3" 'BEGIN{d=a-b; if(d<0)d=-d; exit !(d<=t)}'; }   # near <a> <b> <tol>
shot() {
  local tmp="tram_fresh_${STAMP}_$$.png"
  tram_ready && [ ! -e "$OUTD/nav_blind.flag" ] || fail "E: stop requested or monitor hold lost"
  [[ ! -e "$Q/$tmp" && ! -L "$Q/$tmp" ]] &&
    /usr/bin/timeout 10 ./$PROBE "$D" "fullshot:$tmp" >/dev/null 2>&1 &&
    [ -s "$Q/$tmp" ] && mv -f -- "$Q/$tmp" "$Q/$1" || fail "E: car image capture failed"
}
# A failed capture or classifier is not evidence of an empty platform.
tram_scan() {
  local phase=$1 png mode text rc=0
  local side='(-|[0-9]+x[0-9]+@[0-9]+)' top='(-|[0-9]+x[0-9]+)'
  local floor_rx="^(FLOOR|NOFLOOR) left=$side right=$side big=([0-9]+) largest=$top$"
  local poll_rx='^(OURCAR|PARTIAL|EMPTY) n=(0|[1-9][0-9]{0,5}) row=(-1|[1-6][0-9]{2}) nlow=[0-9]+ car_min=([0-9]+) empty_max=([0-9]+) row_min=460$'
  case "$phase" in poll|floor) ;; *) fail "E: car image bad mode";; esac
  png=tram_$phase.png
  shot "$png"
  mode=$(cygpath -m "$Q/$png") || fail "E: car image path failed"
  if [ "$phase" = poll ]; then
    text=$(/usr/bin/timeout 10 python "$SP/tram_ourcar.py" poll "$mode" "$CAR_MIN" "$EMPTY_MAX") || rc=$?
  else
    text=$(/usr/bin/timeout 10 python "$SP/tram_ourcar.py" floor "$mode") || rc=$?
  fi
  text=${text%$'\015'}
  if [ "$rc" = 0 ] && [[ ! "$text" =~ [[:cntrl:]] ]]; then
    if [ "$phase" = poll ] &&
        [[ "$text" =~ $poll_rx ]]; then
      v=${BASH_REMATCH[1]}; n=${BASH_REMATCH[2]}; row=${BASH_REMATCH[3]}
      if [[ "${BASH_REMATCH[4]}" = "$CAR_MIN" && "${BASH_REMATCH[5]}" = "$EMPTY_MAX" ]] &&
          { [ "$v" != OURCAR ] || { [ "$n" -ge "$CAR_MIN" ] && [ "$row" -ge 150 ] && [ "$row" -lt 700 ]; }; }; then
        r=$text
        return 0
      fi
    elif [ "$phase" = floor ] &&
        [[ "$text" =~ $floor_rx ]] &&
        { [[ "${BASH_REMATCH[1]}" = NOFLOOR ]] ||
          { [[ "${BASH_REMATCH[2]}" != - && "${BASH_REMATCH[3]}" != - && "${BASH_REMATCH[5]}" != - ]] &&
            [ "${BASH_REMATCH[4]}" -ge 2 ]; }; }; then
      c2=$text
      return 0
    fi
  fi
  cp -f "$Q/$png" "$OUTD/tram_error_${STAMP}_$png" 2>/dev/null
  case "$text" in
    ERR\ size_*) fail "E: car image size unsupported ($phase): ${text:0:90}";;
    *) note "car image $phase rc=$rc: ${text:0:120}"; fail "E: car image invalid ($phase rc=$rc)";;
  esac
}
# TRAM_DRY=1 (tram_fix, 2026-11-26): called at the boarding decision instead of the key. Sends nothing, polls on
# for the car's whole stop (until 3 polls in a row are not OURCAR, at most 60 s), logs every verdict, keeps the
# first two pictures after the decision and the first one without the car, ends the script without a key.
dry_watch() {  # dry_watch <ms> <counts> <rows> <check 2 line>
  local t i=0 seen=0 gone=0 r v n row
  say "E: WOULD BOARD: W $1 ms from world $(fld world) (cyan $2, row $3; check 2: $4); TRAM_DRY=1, no key"
  t=$(date +%s)
  while [ $(( $(date +%s) - t )) -lt 60 ] && [ $gone -lt 3 ]; do
    tram_scan poll
    i=$((i+1))
    note "dry $i: car $r"
    [ $i -le 2 ] && cp -f $Q/tram_poll.png $OUTD/tram_car_${STAMP}_after$i.png 2>/dev/null
    case "$v" in
      OURCAR) seen=$((seen+1)); gone=0;;
      EMPTY|PARTIAL) gone=$((gone+1)); [ $gone = 1 ] && cp -f $Q/tram_poll.png $OUTD/tram_car_${STAMP}_gone.png 2>/dev/null;;
    esac
  done
  say "E: DRY watch: OURCAR in $seen of $i polls during $(( $(date +%s) - t )) s after the decision; car gone: $([ $gone -ge 3 ] && echo yes || echo no)"
  rd
  say "END DRY: no key sent after the boarding decision (world $(fld world)); pictures logs/nav2/tram_car_${STAMP}_*.png"
  TE_WHY=dry
  exit 2
}
# One key hold; uses the strip read just before (F): no edit box, the expected map.
send() {  # send <key> <ms> <map>
  [ "$(fld focus)" = "-" ] || fail "key $1: an edit box has the focus ($(fld focus))"
  [ "$(fld map)" = "$3" ] || fail "key $1: map $(fld map), expected $3"
  ./$EXE "$OUT" "anychar;navchar:$HASH;key:$1:$2" 2>&1 | grep -a -E "ERROR|REFUSED|another helper" | head -2
  note "key $1 $2 ms (world $(fld world))"
}
# W holds along world X toward the target (dir -1 = X gets smaller, 1 = larger), stopping short of it:
# a long hold leaves 6 yd, the last ones aim 0.36 yd short; done within 0.45 yd; never more than 0.5 yd past.
walk_x() {  # walk_x <target X> <dir> <Y expected> <map> <label>
  local tgt=$1 dir=$2 yexp=$3 i X Y rem ms prev=""
  for i in 1 2 3 4 5 6 7 8; do
    rd; X=$(wx); Y=$(wy)
    num "$X" && num "$Y" || fail "$5: no world position ($F)"
    near $Y $yexp 1.0 || fail "$5: world Y $Y, expected $yexp (X $X)"
    rem=$(awk -v x=$X -v t=$tgt -v d=$dir 'BEGIN{printf "%.2f", (t-x)*d}')
    awk -v r=$rem 'BEGIN{exit !(r<-0.5)}' && fail "$5: past the target (X $X, target $tgt)"
    awk -v r=$rem 'BEGIN{exit !(r<=0.45)}' && { say "$5: at X $X (target $tgt), Y $Y"; return 0; }
    if [ -n "$prev" ]; then awk -v r=$rem -v p=$prev 'BEGIN{exit !(r<p-0.2)}' || fail "$5: the last hold did not bring X nearer (X $X, left $rem yd, before $prev yd)"; fi
    prev=$rem
    ms=$(awk -v r=$rem 'BEGIN{ if (r>12) m=(r-6)/9.0*1000; else m=r/9.0*1000-40; if(m>5000)m=5000; if(m<60)m=60; printf "%d", m}')
    send W $ms $4
    note "$5: W $ms ms from X $X (left $rem yd)"
    sleep 0.3
  done
  fail "$5: not at the target after 8 holds (X $X, target $tgt)"
}
TE_READY=1

# ---- B: start checks, the hand-play monitor off ----
rd
say "start: to Ironforge (tram, v2) map $(fld map) pos $(fld pos) focus $(fld focus)"
[ "$(fld hash)" = "$HASH" ] || fail "B: hash $(fld hash)"
[ "$(fld map)" = "1453" ] || fail "B: map $(fld map), expected 1453"
P=$(fld pos); X=${P%,*}; Y=${P#*,}
awk -v x=$X -v y=$Y 'BEGIN{d=sqrt(((x-68.1996)*17.7)^2+((y-31.8976)*11.8)^2); exit !(d<=2.5)}' || fail "B: at $P, not at the tram entrance point 68.1996,31.8976"
tram_ready() {
  [ ! -e "$OUTD/nav_stop.flag" ] && [ ! -e data/nav/STOP ] && [ -f BARWATCH_STOP ]
}
TE_BWSTOP=$(python -B -S tram_hand/stop_guard.py claim bw) || fail "B: cannot hold monitor"
for hold_i in $(seq 1 20); do
  tram_ready || fail "B: stop requested or monitor hold lost"
  running barwatch.exe || break
  sleep 0.5
done
running barwatch.exe && fail "B: barwatch.exe still running"
tram_ready || fail "B: stop requested or monitor hold lost"

# ---- C: into the portal ----
rd
[ "$(fld focus)" = "-" ] || fail "C: an edit box has the focus"
P=$(fld pos); X=${P%,*}; Y=${P#*,}
printf 'map 1453\nscale 17.7 11.8\nmmscale 21.3\nmmscale_in 23.7\np %s %s run\np 69.0843 30.2634 run stop\n' $X $Y > $OUTD/route_tram_portal_$STAMP.txt
tram_ready || fail "C: stop requested or monitor hold lost"
W=$(./$EXE "$OUT" "$NAVPFX;walk2:$OUTF/route_tram_portal_$STAMP.txt:20" 2>&1 | grep -a "walk2 result=")
say "C: ${W:0:160}"
ok=0
for i in $(seq 1 60); do
  sleep 0.7; rd
  if [ "$(fld map)" = "0" ] && num "$(wx)" && near "$(wx)" 67.8 3 && near "$(wy)" 2491.0 3; then ok=1; break; fi
done
[ $ok = 1 ] || fail "C: not in the tram station after the portal walk (map $(fld map) pos $(fld pos) world $(fld world))"
say "C: in the tram station: world $(fld world) heading $(fld heading)"
near "$(fld heading)" 90 3 || fail "C: strip heading $(fld heading), expected 90 (facing south)"
sleep 1.5

# ---- D: to the platform edge ----
walk_x 10.4 -1 2491.0 0 "D"
rd; EX=$(wx)
awk -v x=$EX 'BEGIN{exit !(x>=10.05 && x<=10.9)}' || fail "D: at X $EX, not at the platform edge"

# ---- E: a car that arrives while we watch, then step on ----
# Car decision (tram_fix, 2026-11-26): tram_ourcar.py. OURCAR = median crystal row >= 460 and count >= CAR_MIN (a
# far-track car alone is never OURCAR: rows 304-370 in every log); EMPTY = no car on OUR track. Board only after an
# EMPTY poll and then two OURCAR polls in a row (count within 15 %, row within 40 px = the car stands), and after
# check 2 on a fresh picture (FLOOR = big crystals on both sides of the character; TRAM_CHECK2=veto stops the step).
seen_empty=0; prev=-1; prow=-1; pv=""; t0=$(date +%s); sent=0
say "E: waiting for a car (edge X $EX; TRAM_DRY=${TRAM_DRY:-0} TRAM_CHECK2=$CHECK2)"
while [ $(( $(date +%s) - t0 )) -lt 330 ]; do
  tram_scan poll
  note "car $r"
  [ "$v" = EMPTY ] && seen_empty=1
  if [ $seen_empty = 1 ] && [ "$v" = OURCAR ] && [ "$pv" = OURCAR ]; then
    d=$(( n - prev )); lim=$(( n * 15 / 100 )); dr=$(( row - prow ))
    if [ ${d#-} -le $lim ] && [ ${dr#-} -le 40 ]; then
      tram_scan floor
      cp -f $Q/tram_poll.png $OUTD/tram_car_${STAMP}_poll2.png 2>/dev/null
      cp -f $Q/tram_floor.png $OUTD/tram_car_${STAMP}_floor.png 2>/dev/null
      [ "$TRAM_DRY" = 1 ] && cp -f $Q/tram_poll_prev.png $OUTD/tram_car_${STAMP}_poll1.png 2>/dev/null
      say "E: car on our track (cyan $prev -> $n, row $prow -> $row); check 2: $c2"
      if [ "${c2%% *}" != FLOOR ] && [ "$CHECK2" = veto ]; then
        say "E: check 2 found no car floor in front: NO KEY, waiting for a new car (pictures logs/nav2/tram_car_${STAMP}_*.png)"
        seen_empty=0; pv=""; prev=-1; prow=-1
        continue
      fi
      tram_ready && [ ! -e "$OUTD/nav_blind.flag" ] || fail "E: stop requested or monitor hold lost"
      rd
      near "$(wx)" $EX 0.3 && near "$(wy)" 2491.0 0.5 || fail "E: moved before boarding (world $(fld world))"
      ms=$(awk -v x=$(wx) 'BEGIN{printf "%d", (x-5.6)/9.0*1000}')
      [ "$TRAM_DRY" = 1 ] && dry_watch "$ms" "$prev -> $n" "$prow -> $row" "$c2"
      tram_ready && [ ! -e "$OUTD/nav_blind.flag" ] || fail "E: stop requested or monitor hold lost"
      send W $ms 0
      say "E: BOARD sent W $ms ms (cyan $prev -> $n, row $prow -> $row)"; sent=1
      break
    fi
  fi
  pv=$v; prev=$n; prow=$row
  [ "$TRAM_DRY" = 1 ] && cp -f $Q/tram_poll.png $Q/tram_poll_prev.png 2>/dev/null
done
[ $sent = 1 ] || fail "E: no new car within 330 s, nothing sent"
sleep 0.3; rd
say "E: after the step: world $(fld world)"
awk -v x=$(wx) 'BEGIN{exit !(x>=4.4 && x<=7.0)}' || fail "E: not on the car floor (world $(fld world))"

# ---- F: ride, and off the car the moment it stands still at the Ironforge end ----
t1=$(date +%s); moved=0; still=0; lastp=""; out=0
while [ $(( $(date +%s) - t1 )) -lt 240 ]; do
  rd; X=$(wx); Y=$(wy); p="$X,$Y"
  if ! num "$Y"; then note "nopos"; sleep 0.2; continue; fi
  if [ "$p" = "$lastp" ]; then still=$((still+1)); else still=0; fi
  lastp=$p
  if [ $moved = 0 ] && awk -v y=$Y 'BEGIN{exit !(y<2400)}'; then moved=1; say "F: RIDE moving (world $p)"; fi
  note "$p still=$still"
  if [ $moved = 0 ] && [ $(( $(date +%s) - t1 )) -ge 45 ]; then fail "F: the car did not leave within 45 s (world $p)"; fi
  if awk -v y=$Y 'BEGIN{exit !(y<100)}' && [ $still -ge 3 ]; then
    send S 1500 0
    say "F: EXIT sent S 1500 ms at world $p"; out=1
    break
  fi
  sleep 0.15
done
[ $out = 1 ] || fail "F: ride watch timeout (world $lastp)"
sleep 0.3; rd
say "F: after the step back: world $(fld world) heading $(fld heading)"
awk -v x=$(wx) 'BEGIN{exit !(x>=11.3 && x<=13.9)}' && near "$(wy)" 8.7 1.0 || fail "F: not on the Ironforge hall side (world $(fld world))"

# ---- G: turn round, north to the portal ----
# Measured 2026-11-25: LEFT makes the strip heading SMALLER in here, a 1000 ms hold turned 182.9 deg
# (one frame of the game = about 3 deg more or less), and a 12-16 ms tap turns one frame (3.06 deg).
# So: the long hold, then at most 3 one-frame taps until the heading is within 1.6 deg of H0 + 180.
H0=$(fld heading)
HT=$(awk -v a=$H0 'BEGIN{d=a+180; while(d>=360)d-=360; printf "%.2f", d}')
send LEFT 1000 0
for i in 1 2 3 4; do
  sleep 0.4; rd; H1=$(fld heading)
  ERR=$(awk -v h=$H1 -v t=$HT 'BEGIN{d=h-t; while(d>180)d-=360; while(d<=-180)d+=360; printf "%.2f", d}')
  say "G: heading $H1 (target $HT, off by $ERR deg)"
  near $ERR 0 1.6 && break
  [ $i = 4 ] && fail "G: heading $H1 after 3 taps, target $HT"
  if awk -v e=$ERR 'BEGIN{exit !(e>0)}'; then send LEFT 12 0; else send RIGHT 12 0; fi
done
walk_x 65.0 1 8.7 0 "G"
rd
send W 1500 0
say "G: W 1500 ms into the portal (from world $(fld world))"
ok=0; extra=0; t2=$(date +%s)
for i in $(seq 1 70); do
  sleep 0.7; rd
  if [ "$(fld map)" = "1455" ]; then ok=1; break; fi
  if [ $extra = 0 ] && [ $(( $(date +%s) - t2 )) -ge 6 ] && [ "$(fld map)" = "0" ] && num "$(wx)" && near "$(wy)" 8.7 1.0 && awk -v x=$(wx) 'BEGIN{exit !(x>=60 && x<75)}'; then
    extra=1; send W 1000 0; say "G: still in the station at world $(fld world): one more W 1000 ms"
  fi
done
[ $ok = 1 ] || fail "G: Ironforge not reached (map $(fld map) pos $(fld pos) world $(fld world))"
sleep 1; rd
say "G: Ironforge: map $(fld map) pos $(fld pos) heading $(fld heading)"

# ---- H: picture, monitor back, recorder ----
./$PROBE "$D" "fullshot:ironforge_arrive_$STAMP.png" >/dev/null 2>&1
# Respect a stop arriving while the recorder is being drained.
REC_READY=1
if tram_ready && running nav_rec.exe; then
  if REC_OWNER=$(python -B -S tram_hand/stop_guard.py claim rec); then
    for i in 1 2 3 4 5 6 7 8; do running nav_rec.exe || break; sleep 1; done
    if running nav_rec.exe; then
      REC_READY=0
    else
      python -B -S tram_hand/stop_guard.py release rec "$REC_OWNER" >> "$LOG" 2>&1 || REC_READY=0
    fi
  else
    REC_READY=0
  fi
fi
if [ "$REC_READY" != 1 ] || ! tram_ready; then
  say "H: stop requested or recorder exit unverified; no new one started"
elif running nav_rec.exe; then
  say "H: the old recorder did not end; no new one started"
else
  nohup ./nav_rec.exe "$OUT" "navchar:$HASH;hudlog:3600:demo_${STAMP}_ironforge.csv" > $OUTD/rec_${STAMP}_ironforge.txt 2>&1 &
  say "H: recorder started -> demo_${STAMP}_ironforge.csv (3600 s)"
fi
TE_WHY=arrived
say "END ARRIVED Ironforge pos $(fld pos); screenshot logs/quest_1124/ironforge_arrive_$STAMP.png; monitor hold checked at exit"
