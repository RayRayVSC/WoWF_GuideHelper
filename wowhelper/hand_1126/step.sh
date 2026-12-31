#!/bin/bash
# step.sh - (2026-11-26, main session) feel the way along an indoor corridor: short walk2 steps at a heading,
# walking pace, reflex jump off (navset:stalljump:0), no edge test (noedge), from where the hud says the character
# stands. For each heading given it tries that heading and, when the step moved less than 1 yd, the same heading
# +30, -30, +60, -60; it stops at once on a FALLING / SWIM flag or an executor trouble word. Prints one line per try.
# usage: bash hand_1126/step.sh <yd per step> <heading> [<heading> ...]        (sends keys to the game)
#        STAIR=1 FALLMS=1500 bash hand_1126/step.sh ...   for stairs (see the note at the flag test below)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
CDPATH= cd "$AT" || exit 9
. ./navhome.sh && nh_hash && nh_exe nav_r22.exe || exit 9
O=$NH_MIXED/logs/nav2
EXE=$NH_EXE
B="anychar;navchar:$NH_HASH"
P="$B;navset:fallms:600;navset:iaclickhbox:1;navset:keyrunwalk:NUMDIV;navset:reaimnoprogress:0;navset:maxreaims:30;navset:mmwantout:5;navset:combatrun:1;navset:fallms:${FALLMS:-500};navset:stalljump:0"
if tasklist 2>/dev/null | grep -qi "barwatch.exe"; then touch BARWATCH_STOP; for i in 1 2 3 4 5 6 7 8 9 10; do tasklist | grep -qi "barwatch.exe" || break; sleep 1; done; fi
YD=$1; shift
pos() { ./$EXE ../logs/nav2 "$B;hud" 2>&1 | grep -a -o "pos=[0-9.,]*" | head -1 | cut -c5-; }
for H0 in "$@"; do
  moved=0
  for D in 0 30 -30 60 -60; do
    [ -f data/nav/STOP ] && { echo "STOP file"; exit 3; }
    S=$(pos); [ -z "$S" ] && { echo "no hud position"; exit 2; }
    H=$(( (H0 + D + 360) % 360 ))
    T=$(python -c "import math,sys;x,y=[float(v) for v in sys.argv[1].split(',')];h=math.radians(float(sys.argv[2]));d=float(sys.argv[3]);print('%.4f %.4f' % (x+d*math.cos(h)/17.7, y+d*math.sin(h)/11.8))" "$S" $H $YD)
    F=../logs/nav2/route_step_$(date +%H%M%S).txt
    printf 'map 1453\nscale 17.7 11.8\nmmscale 21.3\nmmscale_in 23.7\np %s walk\np %s walk narrow noedge stop\n' "${S/,/ }" "$T" > $F
    W=$(./$EXE ../logs/nav2 "$P;walk2:$O/$(basename $F):12" 2>&1 | grep -a "walk2 result=")
    R=$(echo "$W" | grep -a -o "result=[a-z_]*" | head -1 | cut -c8-); E=$(echo "$W" | grep -a -o " pos=[0-9.,]*" | head -1 | cut -c6-); FL=$(echo "$W" | grep -a -o "flags1=0x[0-9a-f]*" | head -1 | cut -c8-); C=$(echo "$W" | grep -a -o "walk2_[0-9]*\.csv" | head -1)
    M=$(python -c "import math,sys;a=[float(v) for v in sys.argv[1].split(',')];b=[float(v) for v in (sys.argv[2] or sys.argv[1]).split(',')];print('%.1f' % math.hypot((b[0]-a[0])*17.7,(b[1]-a[1])*11.8))" "$S" "$E")
    echo "$(date +%T) heading $H: $R moved $M yd -> ${E:-?} flags1=$FL $C"
    case "$R" in arrived|stall|offroute|edgeahead|voidahead|waterahead|levelchange|timeout) ;; *) echo "trouble word '$R': stopping"; exit 2;; esac
    # STAIR=1 (2026-11-26): on stairs every step sets the FALLING bit for a moment. With STAIR set a FALLING bit alone
    # does not stop the helper: the hud is read again 0.6 s later and only a flag that is still there stops it. SWIM always stops.
    if [ -n "$FL" ] && [ $(( FL & 0x180 )) -ne 0 ]; then echo "FALLING / SWIM flag: stopping"; exit 4; fi
    if [ -n "$FL" ] && [ $(( FL & 0x200 )) -ne 0 ]; then
      if [ -z "$STAIR" ]; then echo "FALLING / SWIM flag: stopping"; exit 4; fi
      sleep 0.6; F2=$(./$EXE ../logs/nav2 "$B;hud" 2>&1 | grep -a -o "flags1=0x[0-9a-f]*" | head -1 | cut -c8-)
      if [ -n "$F2" ] && [ $(( F2 & 0x380 )) -ne 0 ]; then echo "still FALLING / SWIM 0.6 s after the step (flags1=$F2): stopping"; exit 4; fi
    fi
    if python -c "import sys;sys.exit(0 if float(sys.argv[1])>=1.0 else 1)" $M; then moved=1; break; fi
  done
  [ $moved = 1 ] || { echo "no heading of $H0 +-60 moved 1 yd: stopping"; exit 1; }
done
