#!/bin/bash
# mage_tower_tour_b5.sh v7 - (2026-11-27, talk6, written offline, NEVER RUN LIVE) = v6 plus a stand per sanctum NPC
#   from the table hand_1126/mage_tower/stands.tsv (format in wowhelper_dev/talk6/LAUNCHER_SYNTAX.md section 2; absent,
#   or MT_STANDS=0: exactly v6). Today the four sanctum NPCs were pressed from 10-13 yd (the red line "you must be
#   closer"). Per row, before that NPC's talk: the window closed (hud npc= / itype= 0, else interact2 close; still
#   open: no leg; itype with npc=0: (talk6c) code 4 window_open), stop files, the latch, flags; (talk6b) more than
#   RT_BACK_YD (2) from the previous stand: first a straight walk back to it (walkto, 8 yd cap, arrived required; over
#   8 yd = no leg and no further leg: v6's talk from here; (talk6c) walked and not arrived = code 5, see below); the
#   character within 3 yd of the leg's first
#   point (else no leg and no further leg), the walk with v6's retry; arrived -> v6's talk (stand talk first);
#   (talk6b) a soft non-arrival -> this NPC and every later one "result=leg_notarrived", no further key, code 5
#   notback; blindgap -> code 4; another word -> code 4 legstop. Row "back" (every leg arrived) replaces the straight
#   walkto to route S; (talk6b) before it the position is read: more than 1.5 yd from the back leg's first point ->
#   walkto the last stand first ((talk6c N3) the back leg's first point); over 8 yd (no walk) -> v6's walkto 50.1028
#   86.0448 instead of the back leg; (talk6c M1) walked and not arrived -> code 5 notback. End line with the table:
#   v6's fields, then " legs=<arrived>/<given> leg_fail=<id|-> leg_skip=<id|-> stand=<k>". A bad table: code 9 usage
#   before anything is sent.
#   talk6b (2026-11-27, written offline, NEVER RUN LIVE): the review's M1, M2, M3, N1; wowhelper_dev/talk6b/.
#   talk6c (2026-11-27, written offline, NEVER RUN LIVE): the re-review's fixes (wowhelper_dev/talk6c/). M1: a walk back
#   to the stand before a leg, or to the back leg's first point, that did not arrive ends the tour at once (the rest
#   "result=leg_notarrived", code 5 notback; no v6 talk, no v6 walkto after it); over 8 yd (no walk) stays "no leg" /
#   "v6's walkto". M2: check (stop file, latch, flags) right before each leg's walk2, and stop file + latch right
#   before every walkto's walk2. S1: flags after the window close before a leg. N1: walk back when the character is
#   more than RT_BACK_YD from the stand OR from the leg's first point; after it within RT_BACK_YD of that point (else
#   code 4 legstop). N3: the back leg's walk back goes to the back leg's FIRST point. N4: an itype-only window before a
#   leg = code 4 window_open, nothing more sent.
# mage_tower_tour_b5.sh v6 - (2026-11-27, menu b10, written offline, NEVER RUN; v5 = the 01:20 edit of the main
# session, run live 01:21-01:26) changes against v5:
#   1) the portal of routes A and B is judged by hand_1126/mt_portal.py instead of "within 6 yd of the landing":
#      "judge" reads the walk's own csv: a step of 6 yd or more from a row holding W, landing within 2.5 yd of the
#      destination, and NO later step of 5 yd or more (01:22, walk2_2959.csv: the portal fired, then the character
#      was back in the sanctum); then "settle" reads the hud 8 times 1 s apart (one executor hud step each, nothing
#      sent): still, the frame counter advancing (not a freeze), more than 5 s, within 2.5 yd of the destination.
#      The tower's rooms overlap in the map plane (331's stand is 2.27 yd from route B's landing), so a position
#      alone never counts.
#   2) no portal -> route A: code 2 noroute with a "route in:" line; route B: code 5 notback. A jump that is not
#      "through" -> code 5 portal_back (the floor is unknown: nothing more is walked). The blind "key:W:800" press
#      of v5 after route B is gone.
#   3) route G (the way down from the landing) only after the talk to 5694 answered (window, or silent on the hard
#      target): [guess, not checked] 5694 cannot be the in-reach hard target from the sanctum; check it once by hand.
#   4) MT_ROOT, MT_EXE, MT_GUARD, MT_LOGDIR (defaults = the live values) so that a test can never touch the live
#      folder by accident; nothing else reads them.
#   NOT fixed here (critique M4): while walk2 runs after the jump it may keep steering (2959: facing 315 -> 177 for
#   15 s on the landing). Only an executor change (end the walk on a jump) fixes that. Until then menu b10 never puts
#   this script into a round; run it by hand and watch it.
# (talk5, 2026-11-27, written offline, NEVER RUN LIVE) before each stepping interact2 below: the stand talk of
#   hand_1126/standtalk_lib.sh (this script never ran a look round): within 4.5 yd of the NPC's listed point ONE call
#   face2:<B>:5;softwait:<id>:2 (softwait:<id>:1 when the soft target is the NPC already; the key only while the soft
#   target is that NPC); his window = the talk. Anything else: the interact2 line of v6 as before. Farther than 4.5 yd:
#   "stand_far npc=<id> d=<D>", the end line gets stand_far=<ids|->. blindgap: code 4 as every step.
# Start: the character stands at 51.3464,86.8108 (street east of the tower).
# exit codes / end line (ROUTE_TALK_END code=<n> why=<word> pos=<x,y>):
#   0 done | 1 missed | 2 noroute (route A did not arrive and no portal fired) | 3 stop | 4 flags (or (callers_x25)
#   blindgap: a step ended blindgap or logs/nav2/nav_blind.flag exists) |
#   5 notback / portal_back / noexec (the character is inside the tower or on its ramp: look at it) | 6 notstart |
#   7 nopos | 8 barwatch (before route A: nothing walked)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
ROOT=${MT_ROOT:-$AT}
CDPATH= cd "$ROOT" || exit 9
. ./navhome.sh && nh_hash || { echo "ROUTE_TALK_END code=9 why=usage pos=unknown"; exit 9; }
R=$(pwd -W 2>/dev/null || pwd)/hand_1126/mage_tower
EXE=${MT_EXE:-$(python -c "import json;print(json.load(open('data/nav/config.json',encoding='utf-8'))['exe'])")}
LG=${MT_LOGDIR:-$NH_MIXED/logs/nav2}
B="anychar;navchar:$NH_HASH"
P="$(python -c "import json;print(';'.join(json.load(open('data/nav/config.json',encoding='utf-8'))['prefix_steps']))");navset:combatrun:1;navset:fallms:1000"
SX=51.3464; SY=86.8108
IDS="5498 331 5497 2485 5694"
DONE=""; MISS=0; T5694=""
if [ -n "$MT_GUARD" ]; then . "$MT_GUARD" || exit 9; else . hand_1126/bw_guard.sh || exit 9; fi
# >>> talk3 (2026-11-27, written offline, NEVER RUN LIVE; merged by hand into v6): approach r1.1
# (hand_1126/approach_lib.sh; it runs h.sh's EXE, round 23 or later); missing or off = the old talk lines. Its raw
# files go to $LG (MT_LOGDIR keeps tests out of the live folder).
. hand_1126/approach_lib.sh 2>/dev/null || { approach_on() { return 1; }; approach_ctx() { :; }; approach_reset() { :; }; }
APPROACH_LOGDIR=${APPROACH_LOGDIR:-$LG}
# <<< talk3
SFAR=""
end() { echo "ROUTE_TALK_END code=$1 why=$2 pos=${3:-unknown} stand_far=${SFAR:--}${TLG:+ legs=$TKS/$TLG leg_fail=${TLF:--} leg_skip=${TLS:--} stand=$TKS}"; exit $1; }
TLG=""; TKS=0   # talk6 (v7): no table until it is read below (the end line stays v6's)
. hand_1126/standtalk_lib.sh 2>/dev/null || { echo "mage tower: hand_1126/standtalk_lib.sh missing"; end 9 usage; }
hudl() { ./$EXE "$LG" "$B;hud" 2>&1; }
pos() { hudl | grep -a -o "pos=[0-9.,]*" | head -1 | cut -c5- | cut -d, -f1,2; }
near() { python -c "import sys,math;x,y=[float(v) for v in sys.argv[1].split(',')];print(1 if math.hypot((x-float(sys.argv[2]))*17.7,(y-float(sys.argv[3]))*11.8)<=float(sys.argv[4]) else 0)" "$(pos)" $1 $2 $3 2>/dev/null; }
stopf() { for S in data/nav/STOP data/npcmenu/ROUND_STOP; do [ -f "$S" ] && { echo "$S"; return 0; }; done; return 1; }
rest() { for I in $IDS; do case " $DONE " in *" $I "*) ;; *) echo "npc $I: interact2 result=$1 ($2)";; esac; done; }
fail() { echo "$(date +%T) STOPPED: $3 (position $(pos)); BARWATCH_STOP left in place"; rest $2 "$3"; end $1 $2 "$(pos)"; }
# (callers_x25, 2026-11-27) executor round 25: after a blindgap (a step without fresh frames) its latch file
# ../logs/nav2/nav_blind.flag stays until a person has looked; this script's executor (config.json "exe", nav_r22)
# does not read it, so the script checks it before every walk and talk; a step that ended blindgap ends it too
blindchk() { if [ -f ../logs/nav2/nav_blind.flag ]; then fail 4 blindgap "logs/nav2/nav_blind.flag exists ($(head -n 1 ../logs/nav2/nav_blind.flag 2>/dev/null | cut -c1-120)): look at the character, then delete it; nothing more sent"; fi; }
check() {
  if SF=$(stopf); then echo "$(date +%T) stop file $SF present"; rest stopfile "$SF present"; end 3 stop "$(pos)"; fi
  blindchk
  H=$(hudl)
  case "$H" in *flags1=0x*) F=$(echo "$H" | grep -a -o "flags1=0x[0-9a-fA-F]*" | head -1 | cut -c8-)
    if [ $(( F & 0x3a0 )) -ne 0 ]; then echo "$(date +%T) flags say falling / swimming / dead: stopping"; rest flags "falling / swimming / dead"; end 4 flags "$(pos)"; fi;; esac
}
# (talk6c S1) flagsl <hud line>: 0 = the flags in that line say falling / swimming / dead (check's own test)
flagsl() { local F; case "$1" in *flags1=0x*) F=$(echo "$1" | grep -a -o "flags1=0x[0-9a-fA-F]*" | head -1 | cut -c8-); [ $(( F & 0x3a0 )) -ne 0 ] && return 0;; esac; return 1; }
# portal <walk2 output line> <dest x> <dest y>: 0 = through (jump proven, settled at the destination);
# 1 = no portal fired; 2 = a jump that is not "through" (the floor is unknown)
portal() {
  local CSV J S
  CSV=$(echo "$1" | grep -a -o "log=[^ ]*\.csv" | head -1 | cut -c5- | tr '\\' '/')
  [ -n "$CSV" ] || { echo "$(date +%T) portal: no csv named in the walk2 line"; return 2; }
  J=$(python -B hand_1126/mt_portal.py judge --csv "$CSV" --dest "$2,$3")
  echo "$(date +%T) portal judge: $J"
  case "$J" in
    *verdict=nojump*) return 1;;
    *verdict=jumped*) ;;
    *) return 2;;
  esac
  S=$(python -B hand_1126/mt_portal.py settle --exe "./$EXE" --logs "$LG" --steps "$B;hud" --dest "$2,$3")
  echo "$(date +%T) portal settle: $S"
  case "$S" in *verdict=settled*) return 0;; *) return 2;; esac
}
# walk <route file> <timeout> <code if not arrived> [<portal dest x> <portal dest y>]
walk() {
  check
  W=$(./$EXE "$LG" "$P;walk2:$R/$1:${2:-60}" 2>&1 | grep -a "walk2 result=")
  if [ -z "$W" ]; then
    echo "$(date +%T) $1: no walk2 result line (the executor did not run); one retry in ${BW_RETRY_S:-3} s"
    sleep ${BW_RETRY_S:-3}
    bw_guard || { echo "$(date +%T) STOPPED: barwatch.exe did not end before the retry of $1"; rest barwatch "barwatch.exe did not end"; end 8 barwatch "$(pos)"; }
    check
    W=$(./$EXE "$LG" "$P;walk2:$R/$1:${2:-60}" 2>&1 | grep -a "walk2 result=")
    if [ -z "$W" ]; then
      if [ "$3" = 2 ]; then fail 2 noexec "$1 printed no result line twice"; else fail 5 noexec "$1 printed no result line twice"; fi
    fi
  fi
  echo "$(date +%T) $1: $(echo "$W" | cut -c1-140)"
  [ "$3" = 2 ] && echo "$(date +%T) route in: $(echo "$W" | sed 's/^.*walk2 //' | cut -c1-200) route=$R/$1"
  case "$W" in *result=blindgap*) fail 4 blindgap "$1 ended blindgap: look at the character, then delete logs/nav2/nav_blind.flag; nothing more sent";; esac
  if [ -n "$4" ]; then
    # a route that ends IN a portal: walk2's own result word does not decide, the portal check does
    portal "$W" $4 $5; PR=$?
    case $PR in
      0) echo "$(date +%T) $1: through the portal (jump proven, settled near $4,$5)"; return 0;;
      1) if [ "$3" = 2 ]; then fail 2 noroute "$1: the portal did not fire"; else fail 5 notback "$1: the portal did not fire"; fi;;
      *) fail 5 portal_back "$1: a jump that is not 'through' (second jump, landing far, freeze or still moving): the floor is unknown, nothing more is walked";;
    esac
  fi
  case "$W" in
    *result=arrived*) ;;
    *) if [ "$3" = 2 ]; then fail 2 noroute "$1 did not arrive"; else fail 5 notback "$1 did not arrive"; fi;;
  esac
}
# walkto <x> <y> <timeout>: (route_fixes B1 2e) a straight walk2 from where a talk left the character to the first
# point of the next route; within 1.5 yd no walk; more than 8 yd: code 5
# (talk6b) a 4th argument "soft": more than 8 yd (no walk) returns 1, (talk6c) a soft non-arrival (the leg words; the
# word in WTW) returns 2 (the caller ends the tour), instead of ending here; a blindgap, noexec, barwatch or any other
# word still ends the tour as without it; (talk6c M2) the stop file and the latch are checked again right before the
# walk2 (after the position read; every walkto, with or without "soft")
walkto() {
  check
  local PS D F W WW
  PS=$(pos)
  [ -n "$PS" ] || fail 5 notback "no position before the walk to $1,$2"
  D=$(awk -v a="$PS" -v x="$1" -v y="$2" 'BEGIN{split(a,p,",");dx=(p[1]-x)*17.7;dy=(p[2]-y)*11.8;printf "%.1f", sqrt(dx*dx+dy*dy)}')
  if awk -v d="$D" 'BEGIN{exit !(d<=1.5)}'; then echo "$(date +%T) walkto $1,$2: $D yd away, no walk"; return 0; fi
  if [ "$4" = soft ] && awk -v d="$D" 'BEGIN{exit !(d>8)}'; then echo "$(date +%T) walkto $1,$2: $D yd away (over 8 yd): no walk"; return 1; fi
  if awk -v d="$D" 'BEGIN{exit !(d>8)}'; then fail 5 notback "the talk left the character $D yd from $1,$2 (over 8 yd)"; fi
  F=mt_walkto_$(date +%H%M%S).txt
  printf 'map 1453\nscale 17.7 11.8\nmmscale 21.3\nmmscale_in 23.7\np %s run\np %s %s run narrow stop\n' "${PS/,/ }" "$1" "$2" > "$LG/$F"
  if SF=$(stopf); then echo "$(date +%T) stop file $SF present (right before the walk to $1,$2)"; rest stopfile "$SF present"; end 3 stop "$PS"; fi
  blindchk
  W=$(./$EXE "$LG" "$P;walk2:$LG/$F:${3:-20}" 2>&1 | grep -a "walk2 result=")
  if [ -z "$W" ]; then
    echo "$(date +%T) walkto $1,$2: no walk2 result line (the executor did not run); one retry in ${BW_RETRY_S:-3} s"
    sleep ${BW_RETRY_S:-3}
    bw_guard || { echo "$(date +%T) STOPPED: barwatch.exe did not end before the retry of walkto"; rest barwatch "barwatch.exe did not end"; end 8 barwatch "$(pos)"; }
    check
    W=$(./$EXE "$LG" "$P;walk2:$LG/$F:${3:-20}" 2>&1 | grep -a "walk2 result=")
    [ -n "$W" ] || fail 5 noexec "walkto $1,$2 printed no result line twice"
  fi
  echo "$(date +%T) walkto $1,$2 ($D yd): $(echo "$W" | cut -c1-110)"
  case "$W" in *result=blindgap*) fail 4 blindgap "the walk to $1,$2 ended blindgap: look at the character, then delete logs/nav2/nav_blind.flag; nothing more sent";; esac
  if [ "$4" = soft ]; then
    WW=$(echo "$W" | grep -a -o "result=[a-z_]*" | head -1 | cut -c8-); WTW=$WW
    case " stall offroute timeout toofar notexact slowcapture edgeahead voidahead waterahead nojump " in *" $WW "*) return 2;; esac
  fi
  case "$W" in *result=arrived*) ;; *) fail 5 notback "the walk to $1,$2 did not arrive";; esac
}
talk() {
  # >>> talk3: the continuous approach first. Floor: the sanctum (z 29.7) or Andromath's landing (z 148.7), the heights
  # of the database (the "levels" area of nogo.tsv needs a declared floor). The 4th argument (the facing interact2
  # starts with) is not passed: it is not the NPC's bearing. 0 = reached (5694: T5694=ok, else v6 refuses route G);
  # 5 / 6 = a miss without the old stepping line; 1 = the old interact2 line below.
  blindchk
  if approach_on; then
    # 5694 comes after walks of this script: the last position of the approach before them is no owner check
    case "$1" in 5694) approach_reset; approach_ctx z:148.7;; *) approach_ctx z:29.7;; esac
    approach_talk "$1" "$2" "$3"; APRC=$?
    case $APRC in
      0) I="interact2 $AP_LINE"; echo "$(date +%T) npc $1: $(echo "$I" | cut -c1-150)"; DONE="$DONE $1"; [ "$1" = 5694 ] && T5694=ok; return 0;;
      5) echo "$(date +%T) npc $1: interact2 result=approach_${AP_WHY:-soft} (the approach ended softly, nothing more sent)"; MISS=$((MISS+1)); DONE="$DONE $1"; return 0;;
      6) I="interact2 $AP_LINE"; echo "$(date +%T) npc $1: $(echo "$I" | cut -c1-150)"; MISS=$((MISS+1)); DONE="$DONE $1"; return 0;;
      3) echo "$(date +%T) stop file during the approach"; rest stopfile "a stop file during the approach"; end 3 stop "$(pos)";;
      8) echo "$(date +%T) STOPPED: barwatch.exe did not end during the approach"; rest barwatch "barwatch.exe did not end"; end 8 barwatch "$(pos)";;
      4) case "$AP_WHY" in *blindgap*) fail 4 blindgap "the approach to $1 ended $AP_WHY: look at the character, then delete logs/nav2/nav_blind.flag; nothing more sent";; esac
         echo "$(date +%T) STOPPED by the approach: ${AP_WHY:-flags}"; rest "${AP_WHY:-flags}" "the approach stopped, nothing more sent"; end 4 flags "$(pos)";;
    esac
  fi
  # <<< talk3
  # >>> talk5: the stand talk first (no look): within 4.5 yd one face + key call; his window ends this talk
  local STH STP STF SO
  STH=$(hudl | grep -a -m 1 "hud result=ok"); STP=$(echo "$STH" | grep -a -o "pos=[0-9.,]*" | head -1 | cut -c5- | cut -d, -f1,2)
  if [ -n "$STP" ] && st_geom "$STP" "$2,$3"; then
    if st_near; then
      STF=$(st_face "$1" "$(st_soft "$STH")")
      SO=$(./$EXE "$LG" "$P;$(st_steps "$1" "$STF")" 2>&1 | grep -a "face2 result=\|softwait result=\|interact2 result=" | cut -c1-600 | tr '\n' '\t')
      st_judge "$SO" "$1"
      echo "$(date +%T) stand talk id=$1 d=$ST_D bearing=$ST_B face=$STF: $ST_WORD (softwait=$ST_SW press=$ST_IA)"
      case $ST_WORD in
        blindgap) fail 4 blindgap "the stand talk to $1 ended blindgap: look at the character, then delete logs/nav2/nav_blind.flag; nothing more sent";;
        window) echo "$(date +%T) npc $1: interact2 $(echo "$ST_LINE" | cut -c1-150)"; DONE="$DONE $1"; [ "$1" = 5694 ] && T5694=ok; return 0;;
      esac
    else
      SFAR="$SFAR${SFAR:+,}$1"; echo "$(date +%T) stand_far npc=$1 d=$ST_D (more than ${ST_FAR_YD:-4.5} yd from the listed point $2,$3)"
    fi
  fi
  # <<< talk5
  I=$(./$EXE "$LG" "$P;navset:iamaxyd:${5:-24};interact2:$1:$2:$3:close:8:${5:-24}${4:+:$4}" 2>&1 | grep -a "interact2 result=")
  echo "$(date +%T) npc $1: $(echo "$I" | cut -c1-150)"
  case "$I" in *result=blindgap*) fail 4 blindgap "the talk to $1 ended blindgap: look at the character, then delete logs/nav2/nav_blind.flag; nothing more sent";; esac
  case "$I" in
    *result=window*|*result=silent*how=hardkey*) DONE="$DONE $1"; [ "$1" = 5694 ] && T5694=ok;;
    *) MISS=$((MISS+1)); DONE="$DONE $1";;
  esac
}
# >>> talk6 (v7): the stand table, read and checked before anything is sent. TLG = legs given (empty = no table = v6),
# TKS = legs arrived, TLFILE[id] = a row's leg file, TLF = the leg that did not arrive (talk6b: the tour ends there),
# TLSTOP / TLS = a leg was not walked (no further leg), TLB = the "back" leg file, TSTAND = the stand the character was
# last brought to (the portal landing, then each arrived leg's last point)
TLG=""; TKS=0; TLF=""; TLS=""; TLSTOP=""; TLB=""; declare -A TLFILE=()
LANDX=48.1900; LANDY=88.1800; RSX=50.1028; RSY=86.0448; TSTAND="$LANDX,$LANDY"
ydp() { awk -v a="$1" -v b="$2" 'BEGIN{split(a,p,",");split(b,q,",");dx=(p[1]-q[1])*17.7;dy=(p[2]-q[2])*11.8;printf "%.1f", sqrt(dx*dx+dy*dy)}'; }
fpt() { grep -a -m 1 '^p ' "$1" | awk '{print $2","$3}'; }
lpt() { grep -a '^p ' "$1" | tail -n 1 | awk '{print $2","$3}'; }
TSF=${MT_STANDS_FILE:-hand_1126/mage_tower/stands.tsv}
if [ "${MT_STANDS:-1}" != 0 ] && [ -f "$TSF" ]; then
  THDR=""
  while IFS=$'\t' read -r TI TFN TNOTE || [ -n "$TI" ]; do
    TI=${TI%$'\r'}; TFN=${TFN%$'\r'}
    case "$TI" in ''|'#'*) continue;; esac
    if [ -z "$THDR" ]; then
      { [ "$TI" = npc_id ] && [ "$TFN" = leg_file ]; } || { echo "mage tower: $TSF: the header must be npc_id<TAB>leg_file<TAB>note"; end 9 usage; }
      THDR=1; continue
    fi
    case " 5498 331 5497 2485 back " in *" $TI "*) ;; *) echo "mage tower: $TSF: row '$TI' is not 5498, 331, 5497, 2485 or back"; end 9 usage;; esac
    case "$TFN" in ''|*/*|*\\*|*' '*) echo "mage tower: $TSF: row $TI: bad leg file name '$TFN'"; end 9 usage;; esac
    [ -z "${TLFILE[$TI]}" ] || { echo "mage tower: $TSF: row $TI twice"; end 9 usage; }
    [ -f "$R/$TFN" ] || { echo "mage tower: $TSF: row $TI: $R/$TFN not found"; end 9 usage; }
    [ "$(grep -a -c '^p ' "$R/$TFN")" -ge 2 ] || { echo "mage tower: $TSF: row $TI: $TFN has fewer than two points"; end 9 usage; }
    TLFILE[$TI]=$TFN
  done < "$TSF"
  [ -n "$THDR" ] || { echo "mage tower: $TSF: no header line"; end 9 usage; }
  TPREV="$LANDX,$LANDY"; TN=0
  for TI in 5498 331 5497 2485; do
    [ -n "${TLFILE[$TI]}" ] || continue
    TD=$(ydp "$(fpt "$R/${TLFILE[$TI]}")" "$TPREV")
    if awk -v d="$TD" 'BEGIN{exit !(d>1.0)}'; then echo "mage tower: $TSF: the leg to $TI starts $TD yd from the previous stand $TPREV (limit 1 yd)"; end 9 usage; fi
    TPREV=$(lpt "$R/${TLFILE[$TI]}"); TN=$((TN+1))
  done
  if [ -n "${TLFILE[back]}" ]; then
    [ $TN -ge 1 ] || { echo "mage tower: $TSF: a back row needs at least one NPC row"; end 9 usage; }
    TD=$(ydp "$(fpt "$R/${TLFILE[back]}")" "$TPREV")
    if awk -v d="$TD" 'BEGIN{exit !(d>1.0)}'; then echo "mage tower: $TSF: the back leg starts $TD yd from the last stand $TPREV (limit 1 yd)"; end 9 usage; fi
    TD=$(ydp "$(lpt "$R/${TLFILE[back]}")" "$RSX,$RSY")
    if awk -v d="$TD" 'BEGIN{exit !(d>1.0)}'; then echo "mage tower: $TSF: the back leg ends $TD yd from route S's start $RSX,$RSY (limit 1 yd)"; end 9 usage; fi
    TLB=${TLFILE[back]}
  fi
  if [ $TN -ge 1 ]; then TLG=$TN; echo "$(date +%T) mage tower: stand table $TSF: $TN legs${TLB:+, back leg $TLB}"; fi
fi
# tleg <id> <prev id> <prev x> <prev y>: the leg to <id>'s stand (rows of the table only). 0 = arrived or nothing to do,
# 1 = not walked and NO walk started (TLSTOP: no hud, a window that stays open, over 8 yd from the stand, the leg's
# start out of reach); everything else ends the tour here ((talk6b) a soft non-arrival too: code 5 notback; (talk6c)
# also the walk back that did not arrive)
tleg() {
  local I=$1 LGF HL WN WT PW D DS DM TF1 W WW WR
  { [ -n "$TLG" ] && [ -n "${TLFILE[$I]}" ] && [ -z "$TLSTOP" ]; } || return 0
  LGF=${TLFILE[$I]}
  check
  HL=$(hudl | grep -a -m 1 "hud result="); WN=$(st_f npc "$HL"); WT=$(st_f itype "$HL"); PW=$(echo "$HL" | grep -a -o "pos=[0-9.,]*" | head -1 | cut -c5- | cut -d, -f1,2)
  if [ -z "$PW" ] || [ -z "$WN" ] || [ -z "$WT" ]; then TLSTOP=1; TLS=$I; echo "$(date +%T) leg npc=$I skipped why=nohud"; return 1; fi
  # (talk6b N1, talk6c N4) a window with an itype but no NPC: no close tried, nothing more sent, code 4 window_open
  if [ "$WN" = 0 ] && [ "$WT" != 0 ]; then fail 4 window_open "a window with itype=$WT and npc=0 is open before the leg to $I (not an NPC's window, no close tried); nothing more sent"; fi
  if [ "$WN" != 0 ]; then
    if SF=$(stopf); then echo "$(date +%T) stop file $SF present"; rest stopfile "$SF present"; end 3 stop "$PW"; fi
    W=$(./$EXE "$LG" "$P;navset:iamaxyd:10;interact2:$WN:$3:$4:close:0:10" 2>&1 | grep -a "interact2 result=")
    echo "$(date +%T) leg npc=$I: a window is open, close by interact2 on $WN: $(echo "$W" | sed 's/ npc=/ win_npc=/' | cut -c1-140)"
    case "$W" in *result=blindgap*) fail 4 blindgap "the window close before the leg to $I ended blindgap: look at the character, then delete logs/nav2/nav_blind.flag; nothing more sent";; esac
    HL=$(hudl | grep -a -m 1 "hud result="); WN=$(st_f npc "$HL"); WT=$(st_f itype "$HL")
    # (talk6c S1) the flags after the window close, as route_talk.sh does since talk6b
    if flagsl "$HL"; then echo "$(date +%T) flags say falling / swimming / dead: stopping"; rest flags "after the window close before the leg to $I"; end 4 flags "$PW"; fi
    if [ "$WN" != 0 ] || [ "$WT" != 0 ]; then TLSTOP=1; TLS=$I; echo "$(date +%T) leg npc=$I skipped why=window_open (npc=${WN:-?} itype=${WT:-?})"; return 1; fi
  fi
  # (talk6b M1) a stepping talk may have moved the character up to 3 yd off the previous stand: further than RT_BACK_YD
  # (2) from it, first a straight walk back to it (walkto: stop file, latch and flags by check, 8 yd cap, arrived
  # required); (talk6c) over 8 yd = no walk, no leg and no further leg, v6's talks from here; walked and not arrived =
  # the end of the tour (code 5 notback)
  # (talk6c N1) also when the leg's first point (up to 1.0 yd off the stand) is more than RT_BACK_YD away
  TF1=$(fpt "$R/$LGF")
  DS=$(ydp "$PW" "$TSTAND"); D=$(ydp "$PW" "$TF1")
  DM=$(awk -v a="$DS" -v b="$D" 'BEGIN{print (a>b)?a:b}')
  if awk -v d="$DM" -v m="${RT_BACK_YD:-2}" 'BEGIN{exit !(d>m)}'; then
    echo "$(date +%T) leg npc=$I: the character stands at $PW, $DS yd from the stand $TSTAND ($D yd from the leg's first point): to the stand first"
    walkto ${TSTAND%,*} ${TSTAND#*,} 20 soft; WR=$?
    case $WR in
      1) TLSTOP=1; TLS=$I; echo "$(date +%T) leg npc=$I skipped why=stand_over_8yd (no walk back: over 8 yd from the stand $TSTAND)"; return 1;;
      # (talk6c M1) the walk back did not arrive: no v6 talk, no walkto after it
      2) TLF=$I; echo "$(date +%T) STOPPED: the walk back to the stand $TSTAND before the leg to $I did not arrive ($WTW); no further key, no further walk (position $(pos)); BARWATCH_STOP left in place"
         rest leg_notarrived "the walk back to the stand before the leg to $I ended $WTW; nothing more sent"; end 5 notback "$(pos)";;
    esac
    check
    PW=$(pos)
    if [ -z "$PW" ]; then echo "$(date +%T) STOPPED: no position after the walk back to the stand before the leg to $I; BARWATCH_STOP left in place"; rest leg_nohud "no position after the walk back to the stand before the leg to $I; nothing more sent"; end 4 legstop; fi
    # (talk6c N1) after the walk back the leg's first point within RT_BACK_YD
    D=$(ydp "$PW" "$TF1")
    if awk -v d="$D" -v m="${RT_BACK_YD:-2}" 'BEGIN{exit !(d>m)}'; then
      echo "$(date +%T) STOPPED: after the walk back the character stands at $PW, $D yd from the first point $TF1 of the leg to $I (limit ${RT_BACK_YD:-2} yd); nothing more sent; BARWATCH_STOP left in place"
      rest leg_notatstart "after the walk back $D yd from the first point of the leg to $I; nothing more sent"; end 4 legstop "$PW"
    fi
  fi
  D=$(ydp "$PW" "$TF1")
  if awk -v d="$D" 'BEGIN{exit !(d>3)}'; then TLSTOP=1; TLS=$I; echo "$(date +%T) leg npc=$I skipped why=notatstart ($D yd from the leg's first point, limit 3 yd)"; return 1; fi
  # (talk6c M2) stop file, latch and flags right before the leg's walk2 (also after the window close and the walk back)
  check
  W=$(./$EXE "$LG" "$P;walk2:$R/$LGF:20" 2>&1 | grep -a "walk2 result=")
  if [ -z "$W" ]; then
    echo "$(date +%T) $LGF: no walk2 result line (the executor did not run); one retry in ${BW_RETRY_S:-3} s"
    sleep ${BW_RETRY_S:-3}
    bw_guard || { echo "$(date +%T) STOPPED: barwatch.exe did not end before the retry of $LGF"; rest barwatch "barwatch.exe did not end"; end 8 barwatch "$(pos)"; }
    check
    W=$(./$EXE "$LG" "$P;walk2:$R/$LGF:20" 2>&1 | grep -a "walk2 result=")
    [ -n "$W" ] || fail 5 noexec "$LGF printed no result line twice"
  fi
  echo "$(date +%T) leg npc=$I $LGF: $(echo "$W" | cut -c1-140)"
  case "$W" in *result=blindgap*) fail 4 blindgap "the leg $LGF ended blindgap: look at the character, then delete logs/nav2/nav_blind.flag; nothing more sent";; esac
  WW=$(echo "$W" | grep -a -o "result=[a-z_]*" | head -1 | cut -c8-)
  if [ "$WW" != arrived ]; then
    case " stall offroute timeout toofar notexact slowcapture edgeahead voidahead waterahead nojump " in
      # (talk6b M3) no key after a walk that did not arrive: this NPC and every later one leg_notarrived, code 5
      *" $WW "*) TLF=$I; echo "$(date +%T) STOPPED: the leg to $I did not arrive ($WW); no further key, no further walk (position $(pos)); BARWATCH_STOP left in place"
         rest leg_notarrived "the leg to $I ended $WW; nothing more sent"; end 5 notback "$(pos)";;
    esac
    fail 4 legstop "the leg $LGF ended '${WW:-no word}'; nothing more sent"
  fi
  check
  TKS=$((TKS+1)); TSTAND=$(lpt "$R/$LGF")
  return 0
}
# <<< talk6
bw_guard || { rest barwatch "barwatch.exe did not end within ${BW_WAIT_S:-15} s, nothing walked"; end 8 barwatch; }
PS=$(pos)
if [ -z "$PS" ]; then rest nopos "the hud gave no position"; end 7 nopos; fi
[ "$(near $SX $SY 4)" = 1 ] || { echo "$(date +%T) the character is not at the start $SX,$SY (at $PS)"; rest notstart "not within 4 yd of $SX,$SY"; end 6 notstart "$PS"; }
walk route_A_foot_to_top_portal.txt 70 2 48.19 88.18
tleg 5498 0 48.21 87.22; talk 5498 48.21 87.22
tleg 331 5498 48.21 87.22; talk 331 49.25 87.77 356
tleg 5497 331 49.25 87.77; talk 5497 49.56 85.80 319 34
tleg 2485 5497 49.56 85.80; talk 2485 50.39 85.99 353
# >>> talk6 (v7): the back leg only when every leg arrived (talk6b: a leg that did not arrive ended the tour in tleg).
# (talk6b M2) the talk to 2485 may have moved the character (stepping talk, up to 3 yd): the position is read first;
# more than 1.5 yd from the back leg's first point -> a walkto first (8 yd cap, arrived required).
# (talk6c N3) the walk back goes to the back leg's FIRST point (the shipped table starts it exactly at the last stand);
# over 8 yd (no walk) -> v6's walkto; (talk6c M1) walked and not arrived -> code 5 notback, nothing more sent
if [ -n "$TLB" ] && [ "$TKS" = "$TLG" ]; then
  TBOK=1; TBP=$(pos); TB1=$(fpt "$R/$TLB")
  if [ -z "$TBP" ]; then TBOK=""; echo "$(date +%T) back leg: no position before it: v6's walkto instead"
  else
    TBD=$(ydp "$TBP" "$TB1")
    if awk -v d="$TBD" 'BEGIN{exit !(d>1.5)}'; then
      echo "$(date +%T) back leg: the character stands at $TBP, $TBD yd from its first point $TB1: to that point first"
      walkto ${TB1%,*} ${TB1#*,} 20 soft; TBR=$?
      case $TBR in
        1) TBOK=""; echo "$(date +%T) back leg: over 8 yd from its first point, no walk: v6's walkto instead";;
        2) echo "$(date +%T) STOPPED: the walk to the back leg's first point $TB1 did not arrive ($WTW); no further key, no further walk (position $(pos)); BARWATCH_STOP left in place"
           rest leg_notarrived "the walk to the back leg's first point ended $WTW; nothing more sent"; end 5 notback "$(pos)";;
      esac
    fi
  fi
  if [ -n "$TBOK" ]; then walk "$TLB" 20 5; else walkto 50.1028 86.0448 20; fi
else walkto 50.1028 86.0448 20; fi
# <<< talk6
walk route_S_sanctum_back.txt 40 5
walk route_B_sanctum_to_exit_portal.txt 20 5 48.95 87.90
walk route_C_landing_to_andromath.txt 20 5
talk 5694 48.71 87.62 "" 10
# (v6) the landing floor is proven only by the answer of 5694 [guess: he cannot answer from the sanctum]
[ "$T5694" = ok ] || fail 5 notback "5694 did not answer: the landing floor is not proven, route G is not walked"
walkto 48.9104 87.9608 20
walk route_G_landing_down_and_out.txt 60 5
walk route_Z_foot_out_of_zone.txt 30 5
PE=$(pos)
if [ -z "$PE" ]; then end 7 nopos; fi
[ "$(near $SX $SY 4)" = 1 ] || { echo "$(date +%T) tour ended at $PE, not within 4 yd of the start $SX,$SY"; end 5 notback "$PE"; }
echo "$(date +%T) tour ended at $PE (BARWATCH_STOP left in place)"
if [ $MISS -eq 0 ]; then end 0 done "$PE"; else end 1 missed "$PE"; fi
