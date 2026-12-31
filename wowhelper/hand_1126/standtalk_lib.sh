# standtalk_lib.sh - (talk5, 2026-11-27, written offline, NEVER RUN LIVE) the talk at a stand WITHOUT the look round.
# SOURCED by hand_1126/route_talk.sh v8, hand_1126/meshgo.sh and hand_1126/mage_tower_tour_b5.sh from the wowhelper
# folder (or a test tree). Sourcing it sends nothing and prints nothing; the helpers below send nothing either: the
# callers run the one executor call themselves (route_talk / meshgo through "h.sh softtalk", the tour through its own
# executor line).
# Why (the account owner, 2026-11-27, npc 267118): after the way in the look round (look:6:8) turned the
# character through six headings for 13 s and right-clicked every label in view; the wanted NPC's window opened six
# times although the game's soft target was already that NPC (one interact key press would have opened it), and the
# clicks on neighbours made them the target ("you must be closer to interact"). The owner's order: remove the turn
# round. Now: one call that faces the NPC's listed point and presses the interact key ONLY while the game's soft
# target is the wanted NPC (the executor's softwait step: NavSoftPress, WowHelperNav.cs about 10452-10545).
#
#   st_geom <from x,y> <to x,y>   ST_D = distance in yd (one decimal, map scale 17.7 x 11.8), ST_B = bearing as an
#                                 integer 0..359 (0 = east, 90 = south, as pl_bearing / face2), "-" nearer than 1 yd;
#                                 1 (ST_D = ST_B = "") when a point is not "x,y"
#   st_soft <hud line of h.sh hud> the soft= id of the line, or empty
#   st_near                       0 when ST_D <= ST_FAR_YD (default 4.5): the stand is near enough for the key
#   st_face <id> <soft id>        the bearing argument of "h.sh softtalk": "-" (no turn) when the soft target is this
#                                 NPC already or ST_B is "-", else ST_B
#   st_steps <id> <face arg>      the executor steps of that call: "softwait:<id>:1" (face "-") or
#                                 "face2:<B>:5;softwait:<id>:2" (the same steps approach_core.py face_steps builds)
#   st_judge <output> <id>        reads the call's output (the face2 / softwait / interact2 result lines) and sets
#     ST_WORD  window   the wanted NPC's window opened (interact2 line src=soft_softwait, result=window, npc=<id>)
#              silent   the press on the soft target produced nothing (result=silent how=soft: the same word the
#                       stepping interact2 gives for such an NPC; v7 counted it the same way)
#              nosoft   the soft target never became the NPC within the wait (softwait result=timeout): nothing pressed
#              nowindow a press without that window (nowindow, wrongwindow: the executor closed a wrong window itself)
#              none     no result line at all (the executor did not run)
#              blindgap a result=blindgap anywhere (executor round 25): the caller stops as for any blindgap
#              other    any other word (moved, combat, chatfocus, stopped, hudlost, leftover, notsent, ...)
#     ST_LINE  one line that starts with "result=" for the caller's per-NPC verdict (window / silent / other), at most
#              about 190 characters; ST_SW = the softwait word, ST_IA = the interact2 word ("-" when missing)
#     ST_F2    (talk5b) the face2 result word of the call, empty without a face2: printed in the callers' log line
#              only, never used for a verdict
# Never prints "npc <digits>:" (navmenu.py's parse_hand_output takes every such line as a per-NPC verdict).

ST_D=""; ST_B=""; ST_WORD=none; ST_LINE=""; ST_SW=-; ST_IA=-; ST_F2=""

st_geom() {
  local R
  ST_D=""; ST_B=""
  case "$1,$2" in *[!0-9.,-]*|,*|*,) return 1;; esac
  R=$(awk -v a="$1" -v b="$2" 'BEGIN{if(split(a,p,",")!=2||split(b,q,",")!=2)exit 1;dx=(q[1]-p[1])*17.7;dy=(q[2]-p[2])*11.8;d=sqrt(dx*dx+dy*dy);
    if(d<1)h="-"; else {h=atan2(dy,dx)*180/3.14159265; if(h<0)h+=360; h=sprintf("%.0f",h); if(h==360)h=0}
    printf "%.1f %s", d, h}') || return 1
  [ -n "$R" ] || return 1
  ST_D=${R% *}; ST_B=${R#* }
  return 0
}
st_soft() { echo "$1" | grep -a -o "soft=[0-9]*" | head -n 1 | cut -c6-; }
st_near() { [ -n "$ST_D" ] && awk -v d="$ST_D" -v m="${ST_FAR_YD:-4.5}" 'BEGIN{exit !(d<=m)}'; }
st_face() { if [ "$2" = "$1" ] || [ "$ST_B" = "-" ] || [ -z "$ST_B" ]; then echo "-"; else echo "$ST_B"; fi; }
st_steps() { if [ "$2" = "-" ]; then echo "softwait:$1:1"; else echo "face2:$2:5;softwait:$1:2"; fi; }
# st_f <name> <line>: the value of " name=" in the line (the first one)
st_f() { echo "$2" | grep -a -o " $1=[^ ]*" | head -n 1 | cut -d= -f2-; }
st_judge() {
  local O=$1 ID=$2 SWL IAL N H
  ST_WORD=none; ST_LINE=""; ST_SW=-; ST_IA=-; ST_F2=""
  # (talk5b) face2's result word, for the log line only (never part of a verdict); empty when the call had no face2
  ST_F2=$(echo "$O" | tr '\t' '\n' | grep -a -o "face2 result=[^ ]*" | head -n 1 | cut -c14-)
  SWL=$(echo "$O" | tr '\t' '\n' | grep -a -o "softwait result=.*" | head -n 1)
  IAL=$(echo "$O" | tr '\t' '\n' | grep -a -o "interact2 result=.*" | head -n 1)
  [ -n "$SWL" ] && ST_SW=$(echo "$SWL" | cut -c17- | cut -d' ' -f1)
  [ -n "$IAL" ] && ST_IA=$(echo "$IAL" | cut -c18- | cut -d' ' -f1)
  case "$O" in
    *result=blindgap*) ST_WORD=blindgap; ST_LINE="result=blindgap (the stand talk: face2 / softwait ended blindgap)"; return 0;;
  esac
  if [ -z "$SWL" ] && [ -z "$IAL" ]; then ST_WORD=none; ST_LINE="result=none (the stand talk printed no result line)"; return 0; fi
  N=$(st_f npc "$IAL"); H=$(st_f how "$IAL")
  case "$ST_IA" in
    window) if [ "$N" = "$ID" ]; then ST_WORD=window
              ST_LINE="result=window how=${H:-key} npc=$N presses=$(st_f presses "$IAL") closed=$(st_f closed "$IAL") wrong_npc=$(st_f wrong_npc "$IAL") pos=$(st_f pos "$IAL") src=soft_softwait (stand talk: one key press on the soft target, no look)"
            else ST_WORD=nowindow; ST_LINE="result=nowindow (the stand talk: a window of npc=${N:--}, not of the wanted one)"; fi
            return 0;;
    silent) if [ "$H" = soft ]; then ST_WORD=silent
              ST_LINE="result=silent how=soft npc=$N presses=$(st_f presses "$IAL") pos=$(st_f pos "$IAL") src=soft_softwait (stand talk: the press on the soft target produced nothing)"
            else ST_WORD=nowindow; ST_LINE="result=nowindow (the stand talk: silent how=${H:--})"; fi
            return 0;;
    nowindow|wrongwindow) ST_WORD=nowindow; ST_LINE="result=$ST_IA (the stand talk: pressed on the soft target, no window of this NPC)"; return 0;;
    -) ;;
    *) ST_WORD=other; ST_LINE="result=standtalk_$ST_IA (the stand talk's press ended $ST_IA; no stepping talk after it)"; return 0;;
  esac
  case "$ST_SW" in
    timeout) ST_WORD=nosoft; ST_LINE="result=nosoft (the stand talk: the soft target did not become this NPC, nothing pressed)";;
    -) ST_WORD=none; ST_LINE="result=none (the stand talk printed no softwait line)";;
    *) ST_WORD=other; ST_LINE="result=standtalk_$ST_SW (the stand talk's softwait ended $ST_SW; no stepping talk after it)";;
  esac
  return 0
}
# (stay_window, 2026-11-28, written offline, NEVER RUN LIVE) st_judge_keep <output of "h.sh keeptalk"> <id>: st_judge,
# then the cases the executor step standtalk adds (it ends before softwait on some words and then prints only its own
# "standtalk result=" line): no softwait / interact2 line (ST_WORD none) and a standtalk word ->
#   stand_far            ST_WORD nosoft (nothing turned or pressed; the stepping talk follows, as for a soft target
#                        that never came)
#   noexe / bad          ST_WORD none (nothing sent: the caller's stepping talk follows, as for "none" today)
#   any other word       ST_WORD other, ST_LINE "result=standtalk_<word> (...)": no stepping talk after it (moving,
#                        flags, chatfocus, menu, stopped, notexpected, hudlost, ...), as st_judge does for a softwait
#                        that ended on such a word
# A window seen by the step is judged by st_judge from its interact2 line (closed=- with close 0).
st_judge_keep() {
  local W
  st_judge "$1" "$2"
  [ "$ST_WORD" = none ] || return 0
  W=$(echo "$1" | tr '\t' '\n' | grep -a -o "standtalk result=[a-z_]*\|keeptalk result=[a-z_]*" | head -n 1 | cut -d= -f2)
  case "$W" in
    '') ;;
    stand_far) ST_WORD=nosoft; ST_LINE="result=nosoft (the keep talk: stand_far, nothing pressed)";;
    noexe|bad) ST_WORD=none; ST_LINE="result=none (the keep talk did not run: keeptalk result=$W)";;
    blindgap) ST_WORD=blindgap; ST_LINE="result=blindgap (the keep talk ended blindgap)";;
    *) ST_WORD=other; ST_LINE="result=standtalk_$W (the keep talk's standtalk ended $W before softwait; no stepping talk after it)";;
  esac
  return 0
}
