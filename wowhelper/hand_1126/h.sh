#!/bin/bash
# h.sh - (2026-11-26, main session) one hand step on the character per call, for the screenshot-guided walks of the
# night of the account owner's goal. Stops barwatch first (BARWATCH_STOP stays; remove it when the hand work ends).
# usage: h.sh hud | shot <name> | face <deg> | fwd <ms> | back <ms> | look | talk <id> <x> <y> [steps] [sight] [face]
#        | walk <x,y> [<x,y> ...]   (route from where the character stands through the points, run pace, narrow)
#        | route <file> [timeout] | cleartarget [keep_id]   (see the comment above cleartarget below)
#        | hudw   (talk6, 2026-11-27, written offline, NEVER RUN LIVE: the executor's whole first "hud result=" line, read
#          only, nothing sent; route_talk.sh v9 reads its npc= / itype= (a window open) and pos= before a leg)
#        | softtalk <id> <bearing|->   (talk5, 2026-11-27, written offline, NEVER RUN LIVE: the talk at a stand without
#          the look round, hand_1126/standtalk_lib.sh: "-" = softwait:<id>:1 (no turn), else face2:<bearing>:5;
#          softwait:<id>:2; the key is pressed only while the game's soft target is <id>. Prints the face2 / softwait /
#          interact2 result lines on one line, tab separated.)
# (talk5) talk and softtalk keep the raw executor output of the last such call in logs/nav2/h_talk_last.txt (overwritten
# by the next one; for diagnosis); talk's field list takes "how=" only as a whole word (close_how= is no second how=)
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
CDPATH= cd "$AT" || exit 9
. ./navhome.sh && nh_hash || exit 9
HASH=$NH_HASH
O=$NH_MIXED/logs/nav2
# seek.sh, chase.sh, pick_lib.sh, approach_lib.sh and clickpick_lib.sh read the lines EXE=, B= and P= as text and put
# the character's number in the place of $HASH: keep their form
EXE=nav_r28.exe
B="anychar;navchar:$HASH;navset:turnrate:0.18"
P="$B;navset:fallms:600;navset:iaclickhbox:1;navset:keyrunwalk:NUMDIV;navset:reaimnoprogress:0;navset:maxreaims:30;navset:mmwantout:5;navset:combatrun:1;navset:fallms:1000"
# (stay_window, 2026-11-28, written offline, NEVER RUN LIVE) two additions for the owner's own start from the menu
# ("take me there and leave his window open"); without them nothing changes:
#  - talk: the environment word H_IA_MODE=keep (set by the caller on that one call only) gives interact2 the mode keep
#    instead of close: the wanted NPC's window stays open; another NPC's window is still closed by the executor.
#    Any other value or none = close, exactly as before.
#  - keeptalk <id> <x> <y> [maxyd]: the stand talk with the window left open. One call of the executor KEEP_EXE
#    (round 29 or later: the step standtalk; EXE above is round 28, which has no such step):
#    standtalk:<id>:<x>:<y>:<maxyd, default 4.5>:2:off:0 = no target clear (off; the callers clear first), face the
#    point, softwait 2 s, the key only on the soft target, close 0 = the window stays open. Prints the face2 /
#    softwait / interact2 / standtalk result lines on one line, tab separated (cut at 700 characters each).
#    KEEP_EXE and the "exe" of config.json missing: "keeptalk result=noexe" and nothing is sent.
KEEP_EXE=nav_r32.exe
nh_exe "$EXE" && EXE=$NH_EXE || exit 9
if tasklist 2>/dev/null | grep -qi "barwatch.exe"; then touch BARWATCH_STOP; for i in 1 2 3 4 5 6 7 8 9 10; do tasklist | grep -qi "barwatch.exe" || break; sleep 1; done; fi
hud() { ./$EXE ../logs/nav2 "$B;hud" 2>&1 | grep -a -o "pos=[0-9.,]*\|facing=[0-9.]*\|flags1=0x[0-9a-fA-F]*\|target=[0-9]*\|soft=[0-9]*" | awk '!s[$0]++' | tr '\n' ' '; echo; }
# cleartarget [keep_id] (2026-11-27, wowhelper_dev/cleartarget/, written offline, NEVER RUN LIVE): ONE Escape clears a
# hard target that is another unit (interact2 skips its key presses for a foreign hard target: NavIaKeyDecide). Read-only
# hud -> decide -> at most one sending call "hud;key:ESC:60;wait:300;fullshot;hud" -> the shot checked for the game menu
# (hand_1126/clickpick.py tclear --shot, clickpick3). Never with target 0, a window, an edit box, moving, bad flags.
# One line: "cleartarget result=<none|cleared|still|window|editbox|moving|flags|nohud|menu|blindgap> target= after= why="
# exit 0 = go on (none cleared still window editbox moving), 4 = stop (flags nohud menu blindgap)
cthud() { awk -v w="$1" '/hud result=ok/{n++; if(w=="first"&&n>1)next; s=substr($0,index($0,"hud result=ok")); split("",g); k=split(s,a," "); for(i=1;i<=k;i++){e=index(a[i],"="); if(e>1){q=substr(a[i],1,e-1); if(!(q in g)) g[q]=substr(a[i],e+1)}}
  L=""; split("map hash flags1 flags2 target npc itype speed focus",f," "); for(i=1;i<=9;i++) L=L ((f[i] in g)&&g[f[i]]!=""?g[f[i]]:"?") " "} END{if(n) print L}'; }
ctdec() { local m h f1 f2 t np it sp fo F1 F2; read -r m h f1 f2 t np it sp fo <<< "$1"; CTT=${t:--}
  [ -n "$m" ] || { CTW=nohud; CTY=nohud; return; }
  [ "$h" = "$HASH" ] || { CTW=nohud; CTY=hash_$h; return; }
  [ "$m" = "${CT_MAP:-1453}" ] || { CTW=nohud; CTY=map_$m; return; }
  [[ $f1 =~ ^0x[0-9a-fA-F]{5}$ && $f2 =~ ^0x[0-9a-fA-F]{5}$ && $t =~ ^[0-9]+$ && $np =~ ^[0-9]+$ && $it =~ ^[0-9]+$ ]] || { CTW=nohud; CTY=fields; return; }
  F1=$((f1)); F2=$((f2))
  (( (F1 & 7) == 7 )) || { CTW=flags; CTY=invalid_$f1; return; }
  (( F1 & 0x3BE0 )) && { CTW=flags; CTY=bad_$f1; return; }
  (( F1 & 0x20000 )) || { CTW=flags; CTY=no_control_$f1; return; }
  { [ "$fo" != "-" ] || (( F2 & 0x30000 )); } && { CTW=editbox; CTY=focus_${fo}_$f2; return; }
  { (( F2 & 0x3FE8 )) || [ "$np" != 0 ] || [ "$it" != 0 ]; } && { CTW=window; CTY=npc_${np}_$f2; return; }
  { (( F1 & 0x4000 )) || ! [[ $sp =~ ^0(\.0+)?$ ]]; } && { CTW=moving; CTY=speed_${sp}_$f1; return; }
  [ "$t" = 0 ] && { CTW=none; CTY=target0; return; }
  (( F2 & 1 )) || { CTW=none; CTY=no_target_bit; return; }
  [ "$t" = "$2" ] && { CTW=none; CTY=keep; return; }
  CTW=esc; CTY=target_$t; }
cleartarget() {
  local K=${1:-x} H0 T0 A RAW PNG M C S
  ctsay() { echo "cleartarget result=$1 target=$CT0 after=${2:--} why=$3"; case $1 in flags|nohud|menu|blindgap) exit 4;; esac; exit 0; }
  CT0=-
  for S in data/nav/STOP data/npcmenu/ROUND_STOP; do [ -f "$S" ] && ctsay none - stopfile; done
  [ -f ../logs/nav2/nav_blind.flag ] && ctsay blindgap - latch
  H0=$(./$EXE ../logs/nav2 "$B;hud" 2>&1 | cthud first); T0=$(date +%s%N)
  ctdec "$H0" "$K"; CT0=$CTT
  [ $CTW = esc ] || ctsay $CTW - $CTY
  A=$(( ($(date +%s%N) - T0) / 1000000 )); [ $A -gt ${CT_MAX_AGE_MS:-1500} ] && ctsay none - stale_${A}ms
  RAW=../logs/nav2/cleartarget_$(date +%m%d_%H%M%S)_$$; PNG=${RAW##*/}.png
  ./$EXE ../logs/nav2 "$B;hud;key:ESC:60;wait:300;fullshot:$PNG;hud" > $RAW.txt 2>&1
  grep -a -q "result=blindgap" $RAW.txt && ctsay blindgap - "in_the_escape_call_age_${A}ms"
  C=$(grep -a -c "hud result=ok" $RAW.txt); ctdec "$(cthud first < $RAW.txt)" "$K"; S=$CTY
  [ "$C" -ge 2 ] || ctsay nohud - "huds_$C"
  M=$("${CLICKPICK_PY:-python}" -B hand_1126/clickpick.py tclear --hud $RAW.txt --id 0 --x 0 --y 0 --shot ../logs/nav2/$PNG < /dev/null 2>&1 | grep -a -m 1 '^CPTCLEAR' | grep -a -o " menu=[^ ]*" | cut -c7-)
  ctdec "$(cthud last < $RAW.txt)" "$K"
  [ "$M" = 0 ] && rm -f ../logs/nav2/$PNG
  [ "$M" = 0 ] || ctsay menu $CTT "menu_${M:-unknown}_shot_$PNG"
  case $CTW in nohud|flags) ctsay $CTW $CTT "after_$CTY";; esac
  [ "$CTT" = 0 ] && ctsay cleared 0 "esc_pre_$S"
  ctsay still $CTT "esc_pre_$S"; }
case "$1" in
 hud) hud;;
 hudw) ./$EXE ../logs/nav2 "$B;hud" 2>&1 | grep -a -m 1 "hud result=" | cut -c1-600;;
 shot) nh_exe barwatch_probe.exe || exit 9; ./$NH_EXE ../logs/nav2 "fullshot:hand_$2.png" 2>&1 | tail -n 1 | cut -c1-40; echo "logs/nav2/hand_$2.png";;
 face) ./$EXE ../logs/nav2 "$B;face2:$2" 2>&1 | grep -a "face2 result" | cut -c1-70;;
 fwd) ./$EXE ../logs/nav2 "$B;key:W:$2" >/dev/null 2>&1; hud;;
 back) ./$EXE ../logs/nav2 "$B;key:S:$2" >/dev/null 2>&1; hud;;
 look) ./$EXE ../logs/nav2 "$P;look:6:8" 2>&1 | grep -a "look result=" | grep -a -o "pos=[0-9.,]*\|seen=[^ ]*\|opened=[^ ]*\|part=[^ ]*" | tr '\n' ' '; echo;;
 talk) IM=close; [ "${H_IA_MODE:-}" = keep ] && IM=keep
   ./$EXE ../logs/nav2 "$P;navset:iamaxyd:${6:-22};interact2:$2:$3:$4:$IM:${5:-6}:${6:-22}${7:+:$7}" 2>&1 | tee ../logs/nav2/h_talk_last.txt | grep -a "interact2 result=" | grep -a -o "result=[a-z]*\|stand=[^ ]*\|\<how=[a-z]*\|dist_yd=[0-9.]*\|wrong_npc=[^ ]*\|seen_ids=[^ ]*\|pos=[0-9.,]*\|sight_state=[a-z]*\|path=[^ ]*" | tr '\n' ' '; echo;;
 walk) shift; S=$(./$EXE ../logs/nav2 "$B;hud" 2>&1 | grep -a -o "pos=[0-9.,]*" | head -1 | cut -c5-); F=../logs/nav2/route_hand_$(date +%H%M%S).txt; { printf 'map 1453\nscale 17.7 11.8\nmmscale 21.3\nmmscale_in 23.7\np %s run\n' "${S/,/ }"; n=$#; i=0; for q in "$@"; do i=$((i+1)); if [ $i = $n ]; then echo "p ${q/,/ } run narrow stop"; else echo "p ${q/,/ } run narrow"; fi; done; } > $F; ./$EXE ../logs/nav2 "$P;walk2:$O/$(basename $F):40" 2>&1 | grep -a "walk2 result=" | grep -a -o "result=[a-z]*\|idx=[0-9/]*\|pos=[0-9.,]*\|stall_jumps=[0-9]*\|log=[^ ]*" | tr '\n' ' '; echo "$(basename $F)";;
 softtalk) case "$2" in ''|*[!0-9]*) echo "softtalk result=bad (npc id)"; exit 9;; esac
   case "$3" in -) S="softwait:$2:1";; ''|*[!0-9]*) echo "softtalk result=bad (bearing)"; exit 9;; *) S="face2:$3:5;softwait:$2:2";; esac
   ./$EXE ../logs/nav2 "$P;$S" > ../logs/nav2/h_talk_last.txt 2>&1
   grep -a "face2 result=\|softwait result=\|interact2 result=" ../logs/nav2/h_talk_last.txt | cut -c1-600 | tr '\n' '\t'; echo;;
 keeptalk) case "$2" in ''|*[!0-9]*) echo "keeptalk result=bad (npc id)"; exit 9;; esac
   for V in "$3" "$4" "${5:-4.5}"; do case "$V" in ''|*[!0-9.]*|*.*.*) echo "keeptalk result=bad (number: $V)"; exit 9;; esac; done
   nh_exe "$KEEP_EXE" || { echo "keeptalk result=noexe ($KEEP_EXE missing; nothing sent)"; exit 9; }
   ./$NH_EXE ../logs/nav2 "$P;standtalk:$2:$3:$4:${5:-4.5}:2:off:0" > ../logs/nav2/h_talk_last.txt 2>&1
   grep -a "face2 result=\|softwait result=\|interact2 result=\|standtalk result=" ../logs/nav2/h_talk_last.txt | cut -c1-700 | tr '\n' '\t'; echo;;
 cleartarget) cleartarget "$2";;
 route) ./$EXE ../logs/nav2 "$P;walk2:$2:${3:-40}" 2>&1 | grep -a "walk2 result=" | grep -a -o "result=[a-z]*\|idx=[0-9/]*\|pos=[0-9.,]*\|log=[^ ]*" | tr '\n' ' '; echo;;
 *) echo "usage: see the head of this file"; exit 9;;
esac
