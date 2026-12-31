#!/bin/bash
# tram_to_ironforge.sh - (2026-11-25, main session) the account owner's order: walk to Ironforge.
# Start: the hunter stands at the end of the walked ground in front of the Deeprun Tram portal in Stormwind
# (map 1453, 68.1996,31.8976; navgo walks there). The steps are this morning's hand steps (to-do list T16,
# 11-25 live test), chained; every key hold is checked by the world coordinates before and after:
#   C. walk2 25 yd straight into the portal (ends at the loading screen), wait for the tram instance
#      (map 0, world about 67.8,2491.0, facing south = strip heading 90).
#   D. W holds south along Y 2491.0 to the platform edge (world X 10.4; the edge is 10.1, the car floor 5.6).
#   E. wait for a car that ARRIVES while we watch (cyan crystal count < 500, then >= 2500 twice within 15 %),
#      then one W hold onto the car floor (X about 5.6).
#   F. ride (about 60 s, world Y 2491 -> 8.7); when Y < 100 and the position stands still for 3 reads:
#      S 1500 ms at once (back off the car to the hall side, X about 12.5).
#   G. LEFT 1000 ms (turn round, strip heading +180), W holds north along Y 8.7 to X 65, one last W 1500 ms
#      into the portal; wait for Ironforge (map 1455).
#   H. screenshot, BARWATCH_STOP removed, read-only recorder for one hour (Ironforge has no walked ground yet).
# No retry of a failed key step: any surprise ends the script with the reason and nothing more is sent.
# Never edit this file while it runs.
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
CDPATH= cd "$AT" || exit 9
. ./navhome.sh && nh_hash && nh_exe nav_r21.exe && EXE=$NH_EXE && nh_exe barwatch_probe.exe && PROBE=$NH_EXE || exit 9
SP="$NH_MIXED/wowhelper/tram_hand"
OUTD=../logs/nav2
OUT="$NH_WIN\\logs\\nav2"
OUTF=$NH_MIXED/logs/nav2
Q=../logs/quest_1124
D="$(cygpath -w $Q)"
STAMP=$(date +%m%d_%H%M%S)
LOG=$OUTD/tram_to_if_$STAMP.txt
HASH=$NH_HASH
NAVPFX="anychar;navchar:$HASH;navset:fallms:600;navset:iaclickhbox:1;navset:keyrunwalk:NUMDIV;navset:reaimnoprogress:0;navset:maxreaims:30"
ts() { date +%H:%M:%S.%N | cut -c1-12; }
say() { echo "$(ts) $*" | tee -a $LOG; }
note() { echo "$(ts) $*" >> $LOG; }
fail() { say "END STOPPED: $*"; exit 1; }
running() { tasklist //FI "IMAGENAME eq $1" 2>/dev/null | grep -q "$1"; }
F=""
rd() { F=" $(./nav_rec.exe "$OUT" "navchar:$HASH;hud" 2>&1 | tr '\r\n' '  ')"; }
fld() { echo "$F" | grep -o -E " $1=[^ ]*" | head -1 | cut -d= -f2; }
wx() { fld world | cut -d, -f1; }
wy() { fld world | cut -d, -f2; }
num() { awk -v a="$1" 'BEGIN{exit !(a ~ /^-?[0-9]+(\.[0-9]+)?$/)}'; }
near() { awk -v a="$1" -v b="$2" -v t="$3" 'BEGIN{d=a-b; if(d<0)d=-d; exit !(d<=t)}'; }   # near <a> <b> <tol>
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

# ---- B: start checks, the hand-play monitor off ----
rd
say "start: to Ironforge (tram) map $(fld map) pos $(fld pos) focus $(fld focus)"
[ "$(fld hash)" = "$HASH" ] || fail "B: hash $(fld hash)"
[ "$(fld map)" = "1453" ] || fail "B: map $(fld map), expected 1453"
P=$(fld pos); X=${P%,*}; Y=${P#*,}
awk -v x=$X -v y=$Y 'BEGIN{d=sqrt(((x-68.1996)*17.7)^2+((y-31.8976)*11.8)^2); exit !(d<=2.5)}' || fail "B: at $P, not at the tram entrance point 68.1996,31.8976"
[ ! -f barwatch.sh ] || bash barwatch.sh stop 2>&1 | tail -1 | tee -a $LOG
trap 'rm -f "$NH_POSIX/wowhelper/BARWATCH_STOP"' EXIT
running barwatch.exe && fail "B: barwatch.exe still running"
rm -f $OUTD/nav_stop.flag

# ---- C: into the portal ----
rd
[ "$(fld focus)" = "-" ] || fail "C: an edit box has the focus"
P=$(fld pos); X=${P%,*}; Y=${P#*,}
printf 'map 1453\nscale 17.7 11.8\nmmscale 21.3\nmmscale_in 23.7\np %s %s run\np 69.0843 30.2634 run stop\n' $X $Y > $OUTD/route_tram_portal_$STAMP.txt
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
seen_empty=0; prev=-1; t0=$(date +%s); sent=0
say "E: waiting for a car (edge X $EX)"
while [ $(( $(date +%s) - t0 )) -lt 330 ]; do
  ./$PROBE "$D" "fullshot:tram_poll.png" >/dev/null 2>&1
  r=$(python "$SP/cyan2.py" $Q/tram_poll.png); n=${r% *}
  note "cyan $r"
  case "$n" in ''|*[!0-9]*) continue;; esac
  [ "$n" -lt 500 ] && seen_empty=1
  if [ $seen_empty = 1 ] && [ "$n" -ge 2500 ] && [ "$prev" -ge 2500 ]; then
    d=$(( n - prev )); lim=$(( n * 15 / 100 ))
    if [ ${d#-} -le $lim ]; then
      rd
      near "$(wx)" $EX 0.3 && near "$(wy)" 2491.0 0.5 || fail "E: moved before boarding (world $(fld world))"
      ms=$(awk -v x=$(wx) 'BEGIN{printf "%d", (x-5.6)/9.0*1000}')
      send W $ms 0
      say "E: BOARD sent W $ms ms (cyan $prev -> $n)"; sent=1
      break
    fi
  fi
  prev=$n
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
rm -f BARWATCH_STOP
# navgo's 15-minute recorder (if it still runs) is ended here; no walk2 follows, so the stop flag is safe now.
if running nav_rec.exe; then
  touch $OUTD/nav_stop.flag
  for i in 1 2 3 4 5 6 7 8; do running nav_rec.exe || break; sleep 1; done
fi
rm -f $OUTD/nav_stop.flag
if running nav_rec.exe; then
  say "H: the old recorder did not end; no new one started"
else
  nohup ./nav_rec.exe "$OUT" "navchar:$HASH;hudlog:3600:demo_${STAMP}_ironforge.csv" > $OUTD/rec_${STAMP}_ironforge.txt 2>&1 &
  say "H: recorder started -> demo_${STAMP}_ironforge.csv (3600 s)"
fi
say "END ARRIVED Ironforge pos $(fld pos); screenshot logs/quest_1124/ironforge_arrive_$STAMP.png; BARWATCH_STOP removed"
