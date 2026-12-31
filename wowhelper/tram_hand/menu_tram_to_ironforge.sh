#!/bin/bash
# menu_tram_to_ironforge.sh - (2026-12-02, travel menu; staged in wowhelper_dev/travel_routes/menu) the entry "tram to
# Ironforge" of the Stormwind page of navmenu.py (the group "out of the city"): the account owner's order of 2026-12-02
# (two routes out of Stormwind: 1. the Deeprun Tram to Ironforge, 2. Goldshire), approved item by item 21:30.
# From anywhere in Stormwind the walking program knows:
#   0. refused, nothing sent: logs/nav2/nav_blind.flag, data/npcmenu/ROUND_RUNNING or data/nav/STOP exists; or
#      data/npcmenu/menu_live.lock exists and is not the lock of the menu that started this script (MENU_LIVE_PID equal
#      to the pid written first in the lock, the handshake of the two elwynn_hand scripts); or TRAM_RULE is not old / new;
#      or the tram script of that rule is not there.
#   A. bash navgo_wait.sh <log> go 68.1996 31.8976 --shot (the end of walked ground in front of the tram portal), with
#      NAVGO_KEEP_BWSTOP=1 (BARWATCH_STOP stays until this script ends). By default (the main session's review,
#      2026-12-03) the script goes on only when navgo_wait.sh has ENDED: the walking program's wrap-up after its result
#      (the map build and the cache write of about 2.7 GB) is over before the tram script reads the screen for its car
#      decision. TRAM_GO_EARLY=1 (only that value; default 0): it goes on at the go's final result ("go: arrived"
#      followed by the report-first marker: the driver sends nothing after it), as elwynn_hand/to_goldshire_r28.sh step
#      A does. One strip read: on map 1453 within 2.5 yd of the point (the tram script refuses beyond 2.5 yd too), else
#      the end.
#   B. a stop file of the owner (logs/nav2/nav_stop.flag: the menu's Ctrl+C; data/nav/STOP) ends it before the tram part.
#   C. the tram script, chosen by TRAM_RULE: old = tram_hand/tram_to_ironforge_car700.sh (installed 2026-11-26);
#      new (the default) = tram_hand/tram_to_ironforge_car700_v2.sh (the tram_fix version, staged by
#      wowhelper_dev/travel_routes/tram). Its own last 'END ARRIVED' / 'END STOPPED: ...' line decides; one strip read
#      for the end position.
# Before its end line the script waits for the go's navgo_wait.sh (no driver is left behind), then prints its reason line
# and one last line:
#   TRAVEL_END code=<n> why=<word> pos=<x,y> map=<id>
#   code 0 why=arrived; 1 tram_stopped / tram_noend / stopfile (after the go); 2 go_refused (navgo's checks, or
#   no character set: nothing walked) / go_failed / go_far / go_noread; 3 blindflag / round / stopfile / menulock / badrule / noscript (before
#   anything was sent). The exit code is the code. pos / map: the last strip read ('-' when none).
# Every key step is sent once (no retries). The only paths are relative to the wowhelper folder below.
# Never edit this file while it runs.
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
CDPATH= cd "$AT" || exit 9
. ./navhome.sh || exit 9
nh_hash 2>/dev/null
OUTD=../logs/nav2
OUT="$NH_WIN\\logs\\nav2"
STAMP=$(date +%m%d_%H%M%S)
LOG=$OUTD/tramtrip_$STAMP.txt
GOLOG=tramtrip_go_$STAMP.txt
GOOUT=tramtrip_go_${STAMP}_navgo.txt
HASH=$NH_HASH
TX=68.1996; TY=31.8976
P=-; M=-; NG=""
say() { echo "$(date +%H:%M:%S) $*" | tee -a $LOG; }
hud_all() { ./nav_rec.exe "$OUT" "navchar:$HASH;hud" 2>&1; }
hud() { hud_all | grep -a -m1 "hud result"; }
field() { echo "$1" | grep -o " $2=[^ ]*" | head -1 | cut -d= -f2; }
where() {
  local H W header
  P=-; M=-
  H=$(hud_all) || return 0
  H=${H//$'\015'/ }
  case "$H" in
    *"hud result="*"hud result="*) return 0;;
    *"hud result=ok "*)
      # navchar prints the requested hash first. Trust only the actual
      # character hash in this HUD's summary, not the command's echo.
      H=${H#*hud result=ok }
      header=" ${H%%$'\n'*}"
      [[ "$(field "$header" hash)" = "$HASH" ]] || return 0
      M=$(field "$header" map)
      [[ "$M" =~ ^[0-9]+$ ]] || { M=-; return 0; }
      if [ "$M" = 0 ]; then
        # There is no zone position in the tram. Use this same HUD's world X,Y.
        H=" ${H//$'\n'/ }"
        [[ "$H" != *" world="*" world="* ]] || return 0
        W=$(field "$H" world)
        if [[ "$W" =~ ^(-?[0-9]+[.][0-9]+,-?[0-9]+[.][0-9]+),-?[0-9]+([.][0-9]+)?$ ]]; then
          P=${BASH_REMATCH[1]}
        fi
      else P=$(field "$header" pos); fi;;
  esac
}
end() {   # end <code> <why> <reason line>: the reason, the go's navgo_wait.sh collected, the end line
  say "$3"
  if [ -n "$NG" ]; then wait $NG 2>/dev/null; NG=""; fi
  echo "TRAVEL_END code=$1 why=$2 pos=${P:--} map=${M:--}" | tee -a $LOG
  exit $1
}

# 0. checks (nothing is sent)
[ -n "$HASH" ] || end 2 go_refused "REFUSED: $NH_WHY; nothing sent"
[ -e $OUTD/nav_blind.flag ] && end 3 blindflag "REFUSED: $OUTD/nav_blind.flag exists; nothing sent"
[ -e data/npcmenu/ROUND_RUNNING ] && end 3 round "REFUSED: a menu round is running; nothing sent"
[ -e data/nav/STOP ] && end 3 stopfile "REFUSED: data/nav/STOP exists; nothing sent"
if [ -e data/npcmenu/menu_live.lock ]; then
  LKP=$(head -n 1 data/npcmenu/menu_live.lock 2>/dev/null | cut -d' ' -f1 | tr -d '\r')
  MLP="${MENU_LIVE_PID:-}"
  case "$LKP" in ''|*[!0-9]*) LKP=x;; esac
  case "$MLP" in ''|*[!0-9]*) MLP=y;; esac
  [ "$LKP" = "$MLP" ] || end 3 menulock "REFUSED: a menu walk is running (menu_live.lock); nothing sent"
fi
RULE="${TRAM_RULE:-new}"
case "$RULE" in
  old) TS=tram_hand/tram_to_ironforge_car700.sh;;
  new) TS=tram_hand/tram_to_ironforge_car700_v2.sh;;
  *) end 3 badrule "REFUSED: TRAM_RULE=$RULE (old or new); nothing sent";;
esac
[ -f "$TS" ] || end 3 noscript "REFUSED: $TS missing (TRAM_RULE=$RULE); nothing sent"
EARLY=0; [ "${TRAM_GO_EARLY:-0}" = "1" ] && EARLY=1
if [ $EARLY = 1 ]; then GOWAY="at the go's final result (TRAM_GO_EARLY=1)"; else GOWAY="when navgo_wait.sh has ended"; fi
say "start: tram to Ironforge (TRAM_RULE=$RULE: $TS); A the walking program to the tram entrance $TX,$TY, on $GOWAY"

# A. the walking program to the tram entrance; the script goes on when navgo_wait.sh has ended (TRAM_GO_EARLY=1: at the
#    go's final result)
[ ! -e "$OUTD/nav_stop.flag" ] && [ ! -e data/nav/STOP ] || end 1 stopfile "A: stop requested"
TRAM_OWNER=$(python -B -S tram_hand/stop_guard.py claim bw) || end 3 stopfile "A: cannot hold monitor"
tram_done() {
  # A still-running launcher needs its hold, including on interrupted exits.
  if [ -n "$NG" ] && kill -0 "$NG" 2>/dev/null; then
    echo "tram hold bw: pending launcher" >> "$LOG"
    return
  fi
  python -B -S tram_hand/stop_guard.py release bw "$TRAM_OWNER" >> "$LOG" 2>&1
}
trap tram_done EXIT
NAVDRIVE_MENU_HANDOFF=1 NAVGO_KEEP_BWSTOP=1 bash navgo_wait.sh $GOLOG go $TX $TY --shot > $OUTD/$GOOUT 2>&1 &
NG=$!
GRC=""
if [ $EARLY = 1 ]; then
  n=0
  while [ $n -lt 1200 ]; do
    if grep -q "^go: arrived" $OUTD/$GOLOG 2>/dev/null && grep -q "report first: the result line above is final" $OUTD/$GOLOG 2>/dev/null; then break; fi
    kill -0 $NG 2>/dev/null || break
    sleep 0.5; n=$((n+1))
  done
else
  wait $NG; GRC=$?; NG=""
fi
GL=$(grep -a "^go: " $OUTD/$GOLOG 2>/dev/null | tail -1)
case "$GL" in
  "go: arrived"*) [ -n "$NG" ] && { grep -q "report first: the result line above is final" $OUTD/$GOLOG 2>/dev/null || { wait $NG; NG=""; }; };;
  "go: near"*) [ -n "$NG" ] && { wait $NG; NG=""; };;
  *)
    if [ -n "$NG" ]; then wait $NG; GRC=$?; NG=""; fi
    if [ ! -s $OUTD/$GOLOG ]; then
      L=$(grep -a -E "REFUSED|GAVE UP" $OUTD/$GOOUT 2>/dev/null | tail -1)
      end 2 go_refused "A: the walking program did not start: ${L:-navgo_wait.sh exit $GRC, no driver log}"
    fi
    L=$(grep -a -E "HARD STOP \(|^go: " $OUTD/$GOLOG 2>/dev/null | tail -1)
    where
    end 2 go_failed "A: the walk to the tram entrance did not arrive: ${L:-no go result line (navgo_wait.sh exit $GRC)}";;
esac
H=$(hud)
case "$H" in *"hud result=ok"*) ;; *) end 2 go_noread "A: strip not readable after the go: ${H:-no hud line}";; esac
P=$(field "$H" pos); M=$(field "$H" map); X=${P%,*}; Y=${P#*,}
[ "$M" = "1453" ] || end 2 go_far "A: map $M at $P after the go (expected 1453)"
D=$(awk -v a="$X" -v b="$Y" -v c="$TX" -v d="$TY" 'BEGIN{printf "%.2f", sqrt(((a-c)*17.7)^2+((b-d)*11.8)^2)}')
awk -v d="$D" 'BEGIN{exit !(d<=2.5)}' || end 2 go_far "A: at $P, $D yd from the tram entrance $TX,$TY (limit 2.5)"
if [ -n "$NG" ]; then GS="navgo_wait.sh still finishing (TRAM_GO_EARLY=1)"; else GS="navgo_wait.sh ended"; fi
say "A: at the tram entrance ($P, $D yd from $TX,$TY; $GL; $GS)"

# B. a stop file of the owner: nothing more is started
if [ -e $OUTD/nav_stop.flag ] || [ -e data/nav/STOP ]; then
  end 1 stopfile "B: a stop file is there (logs/nav2/nav_stop.flag or data/nav/STOP): the tram part is not started"
fi

# C. the tram script; its END line decides
say "C: $TS"
bash $TS 2>&1 | tee -a $LOG
E=$(grep -a -E "END (ARRIVED|STOPPED)" $LOG | tail -1)
where
case "$E" in
  *"END ARRIVED"*) end 0 arrived "C: $E";;
  *"END STOPPED"*) end 1 tram_stopped "C: $E";;
  *) end 1 tram_noend "C: the tram script ended without its END line";;
esac
