#!/bin/bash
# route_talk.sh v9 - (2026-11-27, talk6, written offline, NEVER RUN LIVE) = v8 plus LEGS: a further NPC of a group may
#    have its own stand, reached by a leg file from the previous stand (the account owner's rule 4: "you must be closer
#    to interact" = the stand is too far: correct the route). Two optional environment variables (syntax and checks in
#    wowhelper_dev/talk6/LAUNCHER_SYNTAX.md): ROUTE_TALK_LEGS=<id>=<leg file>[,<id>=<leg file>...] and
#    ROUTE_TALK_LEGBACK=<way back from the LAST stand>. Without ROUTE_TALK_LEGS this script is v8, step for step and
#    with the same end line. Per leg: the window closed (hud npc= / itype= 0, else "h.sh talk <npc> <x> <y> 0 10"; still
#    open = no leg; (talk6c N4) a window with itype but npc=0 = code 4 window_open, nothing more sent), stop files, the
#    blind-gap latch, flags; (talk6b/talk6c N1) the character more than RT_BACK_YD (2) from the previous stand OR from
#    the leg's first point (a stepping talk moved it): first back to that stand (approach_way + "h.sh walk", the way
#    back's "to the stand first"; (talk6c N2) more than 8 yd from the stand = no walk, no leg, the rest talked to the
#    v8 way from here); (talk6c M1) that walk not arrived = the rest "result=leg_notarrived", code 5 notback, nothing
#    more sent; after it more than RT_BACK_YD from the leg's first point (or no hud) = code 4 legstop; then within
#    RT_START_YD of the leg's first point (else no leg, as above); (talk6c M2) stop file and latch right before
#    "h.sh route <leg>" with the way in's checks; arrived -> flags, the target clear, the v8 talk.
#    (talk6b) A soft non-arrival of the leg (stall offroute timeout toofar notexact slowcapture edgeahead voidahead
#    waterahead nojump): the leg's NPC and every later one get "result=leg_notarrived", NO further key and NO way back
#    (code 5 notback: a walk that did not arrive is never followed by another walk, look or talk); blindgap: code 4
#    blindgap; any other word: code 4 why=legstop. The way back from stand k > 0: to the stand first (RT_BACK_YD, as
#    v8), then ROUTE_TALK_LEGBACK when every leg arrived, else each walked leg reversed (rev_route.py) and then v8's way
#    back from the first stand.
#    End line with legs: v8's fields, then " legs=<walked>/<given> leg_fail=<id|-> leg_skip=<id|-> stand=<k>".
#    talk6b (2026-11-27, written offline, NEVER RUN LIVE): the review's M1 (back to the previous stand before a leg),
#    M3 (no key after a leg that did not arrive), S1 (flags before a leg), N1 (no close on an itype-only window); the
#    start line still says "route_talk v9" (navmenu.py RX_RT_ROUTE reads "v<digits>"). wowhelper_dev/talk6b/.
#    talk6c (2026-11-27, written offline, NEVER RUN LIVE): the re-review's M1 (a walk back before a leg that did not
#    arrive ends the script: code 5 notback, no stepping talk after it), M2 (stop file and latch right before every
#    walk of a leg: the walk back, the leg, the walk to the stand of the way back), N1 (walk back also when the leg's
#    first point is more than RT_BACK_YD away; after it that distance must be at most RT_BACK_YD), N2 (8 yd cap on the
#    walk back), N4 (an itype-only window before a leg = code 4 window_open). wowhelper_dev/talk6c/.
# route_talk.sh v8 -(2026-11-27, talk5, written offline, NEVER RUN LIVE) = v7 WITHOUT THE LOOK ROUND (the account
#    owner, 16:43: "remove the turn round in place"; at 267118 the look turned 13 s and opened the window six times
#    while the soft target was already the NPC). After the way in and the target clear, per NPC: read the hud, D / B =
#    distance and bearing to the NPC's listed point (hand_1126/standtalk_lib.sh, 17.7 x 11.8). D <= 4.5 yd: ONE call
#    "h.sh softtalk" (face2:<B>:5;softwait:<id>:2, or softwait:<id>:1 when the soft target is the NPC already): the key
#    only while the soft target is the wanted NPC. Its window (or silent how=soft) is the verdict. No window, or
#    D > 4.5 yd ("stand_far npc=<id> d=<D>" printed; the end line gets stand_far=<ids|->): the stepping talk of v7
#    exactly as v7 sent it when its look saw nothing: "h.sh talk <id> <x> <y> 10 28", NO facing argument (talk5b: a
#    facing switches interact2 into a mode that does not trust the listed point); its second try "h.sh talk <id> <x>
#    <y> 0 28", no facing, no second look. A stop file is checked right before "h.sh softtalk" (code 3). No "h.sh
#    look" in any branch. The pick by key (keys.cfg) runs when the soft target
#    never came or D > 4.5 (v7: when the look did not see the NPC). A "silent how=soft" of the stand talk (an NPC with
#    nothing to say) also runs the click pick when it is on for that id: v7 got the quest-only proof (silent
#    how=hardkey) from the look's label click; without the pick such an NPC now ends silent how=soft, which navmenu.py
#    qo_proof does not count. See wowhelper_dev/talk5b/NOTES_talk5b.md.
# route_talk.sh v7 - (2026-11-27, cleartarget job, written offline, NEVER RUN LIVE) = v6 plus: after the way in, once
#    per stand, "h.sh cleartarget <npc_id>" (ONE Escape when another unit is the hard target: interact2 skips its key
#    presses for a foreign hard target); code 4 why=cleartarget_<menu|flags|nohud> stops; env RT_CLEAR_TARGET=0 = v6.
# route_talk.sh v6 - (2026-11-27, callers_x25 job M, written offline, NEVER RUN LIVE) = v5 plus: stops on the executor
#    round 25 word blindgap and its latch file logs/nav2/nav_blind.flag (code 4 why=blindgap; see below).
# route_talk.sh v5 - (2026-11-26 night, route_fixes B1, written offline, NEVER RUN LIVE) = v4 plus:
#    1) RT_BACK_YD default 3 -> 2 yd: walk2 ends "offroute" at once when the character is more than 2 x 0.5 + 1.5 =
#       2.5 yd off a "narrow" segment (WowHelperNav.cs TnCrossNarrow 0.5, line 2898). Seen 23:51 (talk_1349.sh,
#       verify v1f): after the second talk the character stood 2.9 yd from the stand, under the old 3 yd limit, so no
#       walk to the stand came first, and the reversed route ended "offroute idx=1/22" at once (walk2_2843.csv, 0 yd
#       moved) -> code 5 -> the round stopped. Now any distance over 2 yd first walks to the stand (h.sh walk, the
#       straight line back along which interact2 came).
#    2) optional env ROUTE_TALK_BACKFILE=<route file> (absolute, or relative to wowhelper/): the way back walks this
#       file instead of the reversed route (rev_route.py), for routes whose way in drops down a ledge the reversed file
#       would have to climb (5479 / 5480 / 914: 5.2 yd at 80.3028,60.1320). Checked before anything is walked: it must
#       exist, hold points, start within 1 yd of the route's last point (the stand) and end within RT_START_YD of the
#       route's first point; otherwise code 9 usage, nothing walked. Unset = exactly v4.
# route_talk.sh v4 - (2026-11-26 evening, talk round 2, written offline, NEVER RUN LIVE) = v3 plus:
#    1) the look's opened= is matched by EXACT npc id (v3's glob took opened=1482@.. for npc 482); flags1 is read
#       only as a full five-digit hex value (upper or lower case; a cut value is unknown) - both from
#       hand_1126/pick_lib.sh (sourced, must be installed next to this file);
#    2) when data/npcmenu/keys.cfg sets TARGET_FRIEND_KEY (F1..F12) and the look neither opened nor saw the NPC:
#       pick_talk of pick_lib.sh (the key pressed until the hud's target is the NPC, then the interact key on the
#       hard target, the "far" / "handed" recoveries); not reached that way -> the talk by sight and the second try
#       exactly as v3. A stop file during the pick ends with code 3, barwatch.exe that would not end with code 8.
#       Without the key the script behaves as v3 (apart from 1).
# route_talk.sh v3 - (2026-11-26, menu b5b, written offline, NEVER RUN LIVE; v2 = menu b5, run live in round trial1
# 16:49; v1 = the menu b4 proposal) walk one replayable route file with h.sh route, look round, talk by sight to each
# NPC given, then walk BACK OUT along the same route reversed (hand_1126/rev_route.py ->
# logs/nav2/route_back_<id>_<stamp>.txt), so the character ends on the route's start point, which is ground the
# walking program knows. SENDS KEYS TO THE GAME (through h.sh).
# v3 (menu b5b): 1) before the way in BARWATCH_STOP is created and barwatch.exe must be gone within 15 s, else code 8
#    (hand_1126/bw_guard.sh; the file stays in place, navmenu.py removes it when the hand work has ended);
#    2) a walk step that printed no "result=" word at all did not run: one retry after 3 s (bw_guard again); twice
#    empty = code 2 why=noexec; 3) a talk that ended blocked / lostsight / notseen / nowindow / wrongwindow gets ONE
#    second attempt: the look round once more (a window it opens counts), then talk with steps 0 (no walking).
# usage (from the wowhelper folder): bash hand_1126/route_talk.sh <npc_id> <npc_x> <npc_y> <route file> [<id:x:y> ...]
#   <route file>: absolute (E:/...) or relative to wowhelper/ (e.g. hand_1126/routes/route_1323_in.txt)
#   extra <id:x:y>: more NPCs that answer from the same stand (talked to after the first one)
# env: RT_TIMEOUT          walk2 timeout in seconds for the way in and for the way back (default 120)
#      RT_START_YD         how far the character may stand from the route's first point before anything is walked
#                          (default 3 yd)
#      RT_BACK_YD          (menu b5 review) how far the talks may have moved the character from the stand (the route's
#                          last point) before the way back starts; further away it first walks to the stand (h.sh walk)
#                          and ends with code 5 when that does not arrive (default 2 yd since v5; v4: 3 yd)
#      ROUTE_TALK_BACKFILE (v5) the way back walks this route file instead of the reversed route (see v5 above)
#      ROUTE_TALK_BACK=0   stay at the stand (no walk back out)
#      ROUTE_TALK_RECORD=0 do not call navmenu.py --hand-record (the menu writes its own hand_route row per NPC from
#                          the "npc <id>: interact2 result=<word>" lines this script prints)
#      BW_WAIT_S, BW_RETRY_S: see hand_1126/bw_guard.sh
# Rule: a walk that does not end with result=arrived is never followed by another walk (no look, no talk, no way back).
# exit codes (the last line is always "ROUTE_TALK_END code=<n> why=<word> pos=<x,y|unknown>"):
#   0 done      every NPC answered (window, or silent on the hard target) and the character is back on the start point
#               (or ROUTE_TALK_BACK=0)
#   1 missed    some NPC did not answer; back on the start point (or ROUTE_TALK_BACK=0)
#   2 noroute   route not arrived: the way in did not end with result=arrived (the character stands somewhere on the
#               route: look at it); why=noexec: the way in printed no result word twice (the executor did not run)
#   3 stop      the STOP file data/nav/STOP or data/npcmenu/ROUND_STOP exists (checked before the way in and before
#               the way back)
#   4 flags     the flags say falling / swimming / dead (checked before the way in and after it);
#               (callers_x25) why=blindgap: a walk, a talk, the approach or the click pick ended result=blindgap
#               (executor round 25), or the latch file logs/nav2/nav_blind.flag exists: nothing more sent, no way
#               back, the NPCs still without a verdict get "result=blindgap" lines
#   5 notback   the walk back out did not arrive (the character stands somewhere on the route: look at it); why=noexec
#               when a walk of the way back printed no result word twice; (talk6b) also a leg that did not arrive (its
#               NPC and the later ones "result=leg_notarrived", nothing more sent); (talk6c) also the walk back to the
#               stand before a leg that did not arrive (the same lines)
#   6 notstart  the character stands more than RT_START_YD yd from the route's first point (nothing walked)
#   7 nopos     the hud gave no position (nothing walked)
#   8 barwatch  barwatch.exe was still running 15 s after BARWATCH_STOP was created (before the way in: nothing
#               walked; before a retry of the way back: the character stands at the stand or on the route)
#   9 usage     bad arguments, route file missing or without points, rev_route.py failed
# Per NPC "npc <id>: interact2 result=<word> ..." lines (window / silent / ... from interact2, or noroute / noexec /
# barwatch / stopfile / flags / notstart / nopos when nothing was talked). With a second talk attempt an NPC has two
# such lines; the LAST one is the verdict (parse_hand_output in navmenu.py keeps the last line of each NPC).
# (v4) env for fake-run tests only: ROUTE_TALK_HOME (the wowhelper folder, default the one this file is in),
#      ROUTE_TALK_LOGDIR (the folder of route_back_*.txt, default <project>/logs/nav2); also PICK_* of pick_lib.sh
AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..
CDPATH= cd "${ROUTE_TALK_HOME:-$AT}" || exit 9
. ./navhome.sh && nh_hand || { echo "ROUTE_TALK_END code=9 why=usage pos=unknown"; exit 9; }
. hand_1126/bw_guard.sh || exit 9
. hand_1126/pick_lib.sh || { echo "route_talk: hand_1126/pick_lib.sh missing"; echo "ROUTE_TALK_END code=9 why=usage pos=unknown"; exit 9; }
. hand_1126/standtalk_lib.sh || { echo "route_talk: hand_1126/standtalk_lib.sh missing"; echo "ROUTE_TALK_END code=9 why=usage pos=unknown stand_far=-"; exit 9; }
SFAR=""
# >>> talk3 (2026-11-27, written offline, NEVER RUN LIVE): approach r1.1 (hand_1126/approach_lib.sh: one continuous
# move to talking range and the key, shaped by the owner's three walking rules) and the click pick
# (hand_1126/clickpick_lib.sh: left clicks on the body of an NPC whose label is not read, then the hard-target key).
# Both are off unless switched on (APPROACH=1 / approach.cfg, CLICKPICK=1 / clickpick.cfg); missing = the old lines.
# Approach codes: 0 reached, 1 old lines, 3 / 4 / 8 end, 5 this NPC and the rest missed -> way back, 6 no rule-shaped
# route (turned and pressed where it stands; no stepping talk). CLICKPICK_FIRST=<id,...>: the pick runs first for
# those ids. The pick is also the last resort after notseen / wrongwindow / nowindow / stepsout / nolabel / code 6.
# See wowhelper_dev/talk3/NOTES_talk3.md. (clickpick2, 2026-11-27: pick codes 5 / 6 below, wowhelper_dev/clickpick2/.)
. hand_1126/approach_lib.sh 2>/dev/null || { approach_on() { return 1; }; approach_way() { AP_WAY=""; }; approach_reset() { :; }; approach_ctx() { :; }; }
. hand_1126/clickpick_lib.sh 2>/dev/null || { clickpick_on() { return 1; }; }
# cpick <id> <x> <y> <first word>: 0 = reached (T = the pick's verdict line); 1 = not (T = interact2's line when it
# ran, a failed word; else unchanged); a stop file / safety stop / barwatch end the script like the other paths
cpick() {
  local rc
  clickpick_talk "$1" "$2" "$3"; rc=$?
  # the pick turned the character (face2, +-25, turn-away): forget the approach's owner reference (AP_LASTHEAD /
  # AP_LASTPOS) so the next approach precheck does not read the pick's own turn as owner_turned (code 4); the
  # floor hint AP_PREV and the trail stay (the pick never moves the character). Harmless without approach_lib.sh.
  AP_LASTPOS=-; AP_LASTHEAD=-
  # (clickpick2) codes 5 / 6: a window stays open (5 = the wanted NPC's own: reached, recorded first, critique S4;
  # 6 = another NPC's or one without an NPC): no way back, END code 4 why=window_open stops the round. Code 1 = a
  # clean miss (the pick checked: no window, not moved): the old lines / the way back follow as for any miss.
  case $rc in
    0) T=$CP_LINE; echo "$(date +%T) npc $1: interact2 ${T:0:190} (click pick, first was $4)"; return 0;;
    3) SF=$(stopf); echo "$(date +%T) npc $1: interact2 result=stopfile (${SF:-a stop file} present during the click pick)"; end 3 stop "$(lastpos)";;
    4) if blindt "$CP_WHY"; then blindstop $((N-1)) "the click pick ended blindgap"; fi
       echo "$(date +%T) npc $1: interact2 result=clickpick_${CP_WHY:-stop} (the click pick stopped: the owner or the game acted; nothing more sent, no way back)"; end 4 flags "$(lastpos)";;
    5) T=$CP_LINE; echo "$(date +%T) npc $1: interact2 ${T:0:190} (click pick, first was $4; its window did not close: ${CP_WHY:-stuck})"
       rec $1 window "click pick, window not closed; ${T:0:60}"
       echo "$(date +%T) ROUTE_TALK stopped: a window is still open (the NPC numbered ${CP_WIN%% *}, itype ${CP_WIN##* }); nothing more sent, no way back"
       end 4 window_open "$(lastpos)";;
    6) echo "$(date +%T) npc $1: interact2 result=clickpick_window_open (a window is still open: itype ${CP_WIN##* }, the NPC numbered ${CP_WIN%% *}; ${CP_WHY:-stuck}; nothing more sent, no way back)"
       end 4 window_open "$(lastpos)";;
    8) echo "$(date +%T) npc $1: interact2 result=barwatch (barwatch.exe did not end during the click pick)"; end 8 barwatch "$(lastpos)";;
  esac
  [ -n "$CP_FOREIGN" ] && echo "$(date +%T) the click pick left the NPC numbered $CP_FOREIGN as the hard target (logged; critique S7)"
  if [ -n "$CP_LINE" ]; then T=$CP_LINE; echo "$(date +%T) npc $1: interact2 ${T:0:190} (click pick, first was $4)"; fi
  return 1
}
# <<< talk3
end() { echo "ROUTE_TALK_END code=$1 why=$2 pos=${3:-unknown} stand_far=${SFAR:--}${LEGG:+ legs=$KS/$LEGG leg_fail=${LEGF:--} leg_skip=${LEGS_SKIP:--} stand=$KS}"; exit $1; }
LEGG=""; KS=0   # talk6 (v9): no legs until ROUTE_TALK_LEGS is read below (the end line stays v8's)
if [ $# -lt 4 ]; then echo "usage: route_talk.sh <npc_id> <npc_x> <npc_y> <route file> [<id:x:y> ...]"; end 9 usage; fi
ID=$1; X=$2; Y=$3; RF=$4; shift 4
EXTRA=("$@")
case "$ID" in ''|*[!0-9]*) echo "route_talk: npc id must be a number: $ID"; end 9 usage;; esac
case "$RF" in [A-Za-z]:/*|/*) ;; *) RF=$(pwd -W 2>/dev/null || pwd)/$RF;; esac
if [ ! -f "$RF" ]; then echo "route_talk: route file not found: $RF"; end 9 usage; fi
FP=$(grep -a -m 1 '^p ' "$RF" | awk '{print $2","$3}')
LP=$(grep -a '^p ' "$RF" | tail -n 1 | awk '{print $2","$3}')
if [ -z "$FP" ]; then echo "route_talk: no point in $RF"; end 9 usage; fi
# >>> stay_window (2026-11-28, written offline, NEVER RUN LIVE): HAND_KEEP_WINDOW=<npc id> (set by navmenu.py for the
# account owner's own start only; the rounds never set it): talk ONLY to that NPC of the route (a launcher shared by
# several NPCs walks the legs up to his stand and talks to nobody else), his window is LEFT OPEN (the stand talk through
# "h.sh keeptalk": standtalk close 0; the stepping talks with H_IA_MODE=keep: interact2 keep; the pick by key with
# PL_IAMODE=keep; another NPC's window is still closed by the executor), and when he answered (window, or silent on the
# hard target) NOTHING more is sent: no way back, the end line follows ("ROUTE_TALK_KEEP npc=<id> ..."). Not reached:
# the way back exactly as without the word (ROUTE_TALK_BACK still decides). The approach and the click pick are off for
# this run (both close windows on several paths; both are off by default). Without the word: v9 unchanged.
KEEPID=${HAND_KEEP_WINDOW:-}; KEPT=""; KM=close
# stay_window: h.sh talk with interact2 keep for the picked NPC (KM=keep); otherwise exactly the call of before
htalk() { if [ "$KM" = keep ]; then H_IA_MODE=keep bash hand_1126/h.sh talk "$@"; else bash hand_1126/h.sh talk "$@"; fi; }
if [ -n "$KEEPID" ]; then
  case "$KEEPID" in *[!0-9]*) echo "route_talk: HAND_KEEP_WINDOW must be an npc id: $KEEPID"; end 9 usage;; esac
  KOK=""; for A in "$ID:$X:$Y" "${EXTRA[@]}"; do [ "${A%%:*}" = "$KEEPID" ] && KOK=1; done
  [ -n "$KOK" ] || { echo "route_talk: HAND_KEEP_WINDOW=$KEEPID is not one of the NPCs of this route"; end 9 usage; }
  grep -a -q '^ keeptalk)' hand_1126/h.sh || { echo "route_talk: hand_1126/h.sh has no keeptalk (the stay_window hand scripts are installed together)"; end 9 usage; }
  APPROACH=0; CLICKPICK=0; CLICKPICK_FIRST=""
fi
# <<< stay_window
# Only a fresh hard target proves a silent click for a quest-only NPC.
quest_click_selected() {
  local id=$1 talk=$2 hud ST_D
  [[ " $talk " == *" result=silent "* && " $talk " == *" how=click "* ]] || return 1
  [[ " $talk " == *" wrong_npc=- "* && ",${SFAR:-}," != *",$id,"* ]] || return 1
  ST_D=$(st_f dist_yd "$talk")
  [[ $ST_D =~ ^[0-9]+([.][0-9]+)?$ ]] && st_near || return 1
  if stopf >/dev/null || blindf; then return 1; fi
  hud=$(bash hand_1126/h.sh hudw) || return 1
  [[ " $hud " == *" hud result=ok "* && " $hud " == *" map=1453 "* &&
     " $hud " == *" hash=$NH_HASH "* && " $hud " == *" target=$id "* ]]
}

hudpos() { echo "$1" | grep -a -o "pos=[0-9.,]*" | head -1 | cut -c5- | cut -d, -f1,2; }
yd() { awk -v a="$1" -v b="$2" 'BEGIN{split(a,p,",");split(b,q,",");dx=(p[1]-q[1])*17.7;dy=(p[2]-q[2])*11.8;printf "%.1f", sqrt(dx*dx+dy*dy)}'; }
# (v5) a way-back file of its own: checked here, before anything is walked
XB=""
if [ -n "$ROUTE_TALK_BACKFILE" ]; then
  XB=$ROUTE_TALK_BACKFILE
  case "$XB" in [A-Za-z]:/*|/*) ;; *) XB=$(pwd -W 2>/dev/null || pwd)/$XB;; esac
  if [ ! -f "$XB" ]; then echo "route_talk: way-back file not found: $XB"; end 9 usage; fi
  XF=$(grep -a -m 1 '^p ' "$XB" | awk '{print $2","$3}')
  XL=$(grep -a '^p ' "$XB" | tail -n 1 | awk '{print $2","$3}')
  if [ -z "$XF" ]; then echo "route_talk: no point in the way-back file $XB"; end 9 usage; fi
  if awk -v d="$(yd "$XF" "$LP")" 'BEGIN{exit !(d>1.0)}'; then
    echo "route_talk: the way-back file starts at $XF, $(yd "$XF" "$LP") yd from the route's last point $LP (limit 1 yd)"; end 9 usage
  fi
  if awk -v d="$(yd "$XL" "$FP")" -v m="${RT_START_YD:-3}" 'BEGIN{exit !(d>m)}'; then
    echo "route_talk: the way-back file ends at $XL, $(yd "$XL" "$FP") yd from the route's first point $FP (limit ${RT_START_YD:-3} yd)"; end 9 usage
  fi
fi
# >>> talk6 (v9): the legs, checked here before anything is walked (LAUNCHER_SYNTAX.md). LEGG = legs given (empty =
# no legs = v8), KS = the stand the character is at (0 = the way in's last point LP; k = the k-th leg's last point),
# STAND[k] its point, LEGW[k] / LEGI[k] the k-th arrived leg's file / NPC id, LEGF / LEGS_SKIP = the NPC whose leg did
# not arrive / was not walked, LEGSTOP = no further leg (talk6b: a leg that did not arrive ends the script at once)
LEGG=""; KS=0; LEGF=""; LEGS_SKIP=""; LEGSTOP=""; LB=""
declare -A LEGFILE=(); STAND=("$LP"); LEGW=(""); LEGI=("")
rtabs() { case "$1" in [A-Za-z]:/*|/*) echo "$1";; *) echo "$(pwd -W 2>/dev/null || pwd)/$1";; esac; }
if [ -n "$ROUTE_TALK_LEGS" ]; then
  IFS=, read -r -a LGA <<< "$ROUTE_TALK_LEGS"
  for E in "${LGA[@]}"; do
    LI=${E%%=*}; LFI=${E#*=}
    case "$LI" in ''|*[!0-9]*) echo "route_talk: ROUTE_TALK_LEGS entry '$E': the id must be a number"; end 9 usage;; esac
    case "$E" in *=*) ;; *) echo "route_talk: ROUTE_TALK_LEGS entry '$E' is not <id>=<file>"; end 9 usage;; esac
    case "$LFI" in ''|*[\ =]*) echo "route_talk: ROUTE_TALK_LEGS entry '$E': bad file name"; end 9 usage;; esac
    [ -z "${LEGFILE[$LI]}" ] || { echo "route_talk: ROUTE_TALK_LEGS names $LI twice"; end 9 usage; }
    LOK=""; for A in "${EXTRA[@]}"; do [ "${A%%:*}" = "$LI" ] && LOK=1; done
    [ -n "$LOK" ] || { echo "route_talk: ROUTE_TALK_LEGS names $LI, which is not one of the further NPCs"; end 9 usage; }
    LEGFILE[$LI]=$(rtabs "$LFI")
  done
  LEGG=${#LEGFILE[@]}
  LPREV=$LP
  for A in "${EXTRA[@]}"; do
    LI=${A%%:*}; LFI=${LEGFILE[$LI]}
    [ -n "$LFI" ] || continue
    [ -f "$LFI" ] || { LEGG=""; echo "route_talk: leg file not found: $LFI"; end 9 usage; }
    LN=$(grep -a -c '^p ' "$LFI"); LF1=$(grep -a -m 1 '^p ' "$LFI" | awk '{print $2","$3}'); LFL=$(grep -a '^p ' "$LFI" | tail -n 1 | awk '{print $2","$3}')
    [ "$LN" -ge 2 ] || { LEGG=""; echo "route_talk: the leg file $LFI has fewer than two points"; end 9 usage; }
    if awk -v d="$(yd "$LF1" "$LPREV")" 'BEGIN{exit !(d>1.0)}'; then
      LEGG=""; echo "route_talk: the leg to $LI starts at $LF1, $(yd "$LF1" "$LPREV") yd from the previous stand $LPREV (limit 1 yd)"; end 9 usage
    fi
    LPREV=$LFL
  done
  if [ -n "$ROUTE_TALK_LEGBACK" ]; then
    LB=$(rtabs "$ROUTE_TALK_LEGBACK")
    [ -f "$LB" ] || { LEGG=""; echo "route_talk: ROUTE_TALK_LEGBACK not found: $LB"; end 9 usage; }
    LF1=$(grep -a -m 1 '^p ' "$LB" | awk '{print $2","$3}'); LFL=$(grep -a '^p ' "$LB" | tail -n 1 | awk '{print $2","$3}')
    [ -n "$LF1" ] || { LEGG=""; echo "route_talk: no point in ROUTE_TALK_LEGBACK $LB"; end 9 usage; }
    if awk -v d="$(yd "$LF1" "$LPREV")" 'BEGIN{exit !(d>1.0)}'; then
      LEGG=""; echo "route_talk: ROUTE_TALK_LEGBACK starts at $LF1, $(yd "$LF1" "$LPREV") yd from the last stand $LPREV (limit 1 yd)"; end 9 usage
    fi
    if awk -v d="$(yd "$LFL" "$FP")" -v m="${RT_START_YD:-3}" 'BEGIN{exit !(d>m)}'; then
      LEGG=""; echo "route_talk: ROUTE_TALK_LEGBACK ends at $LFL, $(yd "$LFL" "$FP") yd from the route's first point $FP (limit ${RT_START_YD:-3} yd)"; end 9 usage
    fi
  fi
elif [ -n "$ROUTE_TALK_LEGBACK" ]; then
  echo "route_talk: ROUTE_TALK_LEGBACK needs ROUTE_TALK_LEGS"; end 9 usage
fi
# <<< talk6
# flagsbad (v4): from pick_lib.sh (a full five-digit flags1 value only, upper or lower case hex)
allnpc() { for A in "$ID:$X:$Y" "${EXTRA[@]}"; do echo "npc ${A%%:*}: interact2 result=$1 ($2)"; done; }
lastpos() { P2=$(hudpos "$(bash hand_1126/h.sh hud)"); echo "${P2:-unknown}"; }
# (menu b5 review) the driver's stop file, and the round's stop file (written by navmenu.py --hand-round on Ctrl+C)
stopf() { for S in data/nav/STOP data/npcmenu/ROUND_STOP; do [ -f "$S" ] && { echo "$S"; return 0; }; done; return 1; }
# (callers_x25, 2026-11-27) executor round 25: a step without fresh frames ends "result=blindgap" and writes the
# latch file ../logs/nav2/nav_blind.flag (next to the executor's log folder); while it exists every round-25 sending
# step refuses ("result=blindgap reason=latch (nothing sent; ...)"). After a blindgap nothing more is sent: no next
# NPC, no way back, no record; the end is "ROUTE_TALK_END code=4 why=blindgap" (code 4 = safety stop, the round stops).
BLINDF=../logs/nav2/nav_blind.flag
blindt() { case "$1" in *blindgap*) return 0;; esac; return 1; }
blindf() { [ -f "$BLINDF" ]; }
blindsay() { echo "$(date +%T) ROUTE_TALK stopped: blindgap ($1); nothing more sent, no way back; look at the character, then delete logs/nav2/nav_blind.flag$(blindf && echo " (it says: $(head -n 1 "$BLINDF" 2>/dev/null | cut -c1-160))")"; }
# blindstop <index of the first NPC in ALLN still without a verdict> <what>: their verdict lines, then the end
blindstop() {
  local B
  blindsay "$2"
  for B in "${ALLN[@]:$1}"; do echo "$(date +%T) npc ${B%%:*}: interact2 result=blindgap ($2)"; done
  end 4 blindgap "$(lastpos)"
}
rec() {
  if [ "${ROUTE_TALK_RECORD:-1}" = "0" ]; then return 0; fi
  python -B navmenu.py --hand-record --npc $1 --result $2 --note "route_talk $(date +%m-%d\ %H:%M): $3" 2>&1 | tail -n 1 | cut -c1-50
}
# >>> talk6 (v9) leg helpers; none of them prints "npc <digits>:" except as a per-NPC verdict line
# restnpc <word> <text>: the verdict lines of the NPC N of the loop and every later one (ALLN index N-1 on)
restnpc() { local B; for B in "${ALLN[@]:$((N-1))}"; do echo "$(date +%T) npc ${B%%:*}: interact2 result=$1 ($2)"; done; }
LEGSOFT=" stall offroute timeout toofar notexact slowcapture edgeahead voidahead waterahead nojump "
# legwalk <id>: the leg to npc <id>'s own stand. Returns 0 = arrived (KS, STAND, LEGW, LEGI advanced, flags checked,
# target cleared), 1 = not walked and NO walk started (LEGSTOP, LEGS_SKIP set: no readable hud, a window that stays
# open, more than 8 yd from the stand, the leg's start out of reach); every other outcome ends the script here (stop
# file, latch / blindgap, barwatch, noexec, flags, (talk6b) a leg that did not arrive = code 5 notback, (talk6c) the
# walk back that did not arrive = code 5 notback, an itype-only window = code 4 window_open, another word)
legwalk() {
  local I=$1 LF=${LEGFILE[$1]} LF1 HW WN WT PW D DS DM SREF CL CW CX CY HR W WW B
  LF1=$(grep -a -m 1 '^p ' "$LF" | awk '{print $2","$3}')
  if SF=$(stopf); then restnpc stopfile "$SF present before the leg to $I"; end 3 stop "$(lastpos)"; fi
  if blindf; then blindstop $((N-1)) "the latch file is there before the leg to $I"; fi
  # (2) the previous talk's window must be closed: hud npc= and itype= 0
  HW=$(bash hand_1126/h.sh hudw); WN=$(st_f npc "$HW"); WT=$(st_f itype "$HW"); PW=$(hudpos "$HW")
  if [ -z "$PW" ] || [ -z "$WN" ] || [ -z "$WT" ]; then
    LEGSTOP=1; LEGS_SKIP=$I; echo "$(date +%T) leg npc=$I skipped why=nohud (no readable hud before the leg: ${HW:0:100}); the rest is talked to from here"; return 1
  fi
  # (talk6b S1) flags on the hud line before the leg, as before the way in
  if flagsbad "$HW"; then echo "$(date +%T) flags say falling / swimming / dead: stopping"; restnpc flags "before the leg to $I"; end 4 flags "$PW"; fi
  # (talk6b N1, talk6c N4) a window with an itype but no NPC (not an NPC's window): no close tried, nothing more sent,
  # code 4 window_open (as the click pick ends for an unknown window)
  if [ "$WN" = 0 ] && [ "$WT" != 0 ]; then
    echo "$(date +%T) ROUTE_TALK stopped: a window is open with itype=$WT and npc=0 before the leg to $I (not an NPC's window, no close tried); nothing more sent, no way back"
    restnpc window_open "a window with itype=$WT and npc=0 is open before the leg to $I; nothing more sent"; end 4 window_open "$PW"
  fi
  if [ "$WN" != 0 ]; then
    # the existing way of closing a window: interact2 with steps 0 on the window's NPC
    CX=$PREVX; CY=$PREVY; CW=$WN
    for B in "${ALLN[@]}"; do [ "${B%%:*}" = "$WN" ] && { CX=$(echo "$B" | cut -d: -f2); CY=$(echo "$B" | cut -d: -f3); }; done
    if SF=$(stopf); then restnpc stopfile "$SF present before the window close"; end 3 stop "$PW"; fi
    CL=$(bash hand_1126/h.sh talk $CW $CX $CY 0 10)
    echo "$(date +%T) leg npc=$I: a window is open (npc=$WN itype=$WT): close by interact2 on $CW: ${CL:0:160}"
    if blindt "$CL"; then blindstop $((N-1)) "the window close before the leg to $I ended blindgap"; fi
    HW=$(bash hand_1126/h.sh hudw); WN=$(st_f npc "$HW"); WT=$(st_f itype "$HW"); PW=$(hudpos "$HW")
    # (talk6b S1) flags after the close's re-read
    if flagsbad "$HW"; then echo "$(date +%T) flags say falling / swimming / dead: stopping"; restnpc flags "after the window close before the leg to $I"; end 4 flags "${PW:-$(lastpos)}"; fi
    if [ "$WN" != 0 ] || [ "$WT" != 0 ] || [ -z "$PW" ]; then
      LEGSTOP=1; LEGS_SKIP=$I; echo "$(date +%T) leg npc=$I skipped why=window_open (npc=${WN:-?} itype=${WT:-?} after the close); the rest is talked to from here"; return 1
    fi
  fi
  # (talk6b M1) a stepping talk may have moved the character up to 3 yd off the previous stand: the leg's first straight
  # segment from there could cut a counter or a stair. Further than RT_BACK_YD (2) from that stand: first back to it,
  # the way legback does it (approach_way + h.sh walk, stop file and latch before, result=arrived required)
  # (talk6c N1) the leg's first point may lie up to 1.0 yd off the stand: walk back when the character is more than
  # RT_BACK_YD from the stand OR from the leg's first point
  SREF=${STAND[$KS]}
  DS=$(yd "$PW" "$SREF"); D=$(yd "$PW" "$LF1")
  DM=$(awk -v a="$DS" -v b="$D" 'BEGIN{print (a>b)?a:b}')
  if awk -v d="$DM" -v m="${RT_BACK_YD:-2}" 'BEGIN{exit !(d>m)}'; then
    # (talk6c N2) the 8 yd cap of the tour's walkto: farther from the stand nothing is walked, the leg is skipped
    if awk -v d="$DS" 'BEGIN{exit !(d>8)}'; then
      LEGSTOP=1; LEGS_SKIP=$I; echo "$(date +%T) leg npc=$I skipped why=stand_over_8yd (the character stands at $PW, $DS yd from the stand $SREF: over 8 yd, no walk back); the rest is talked to from here"; return 1
    fi
    if SF=$(stopf); then restnpc stopfile "$SF present before the walk to the stand before the leg to $I"; end 3 stop "$PW"; fi
    if blindf; then blindstop $((N-1)) "the latch file is there before the walk to the stand before the leg to $I"; fi
    approach_way "$SREF" "$PW"
    hstep walk $AP_WAY "$SREF"; HR=$?
    W=$HOUT
    echo "$(date +%T) leg npc=$I: to the stand $SREF first ($DS yd; $D yd from the leg's first point): ${W:0:160}"
    case $HR in
      8) restnpc barwatch "barwatch.exe did not end before the retry of the walk to the stand before the leg to $I"; end 8 barwatch "$(lastpos)";;
      2) echo "$(date +%T) ROUTE_TALK stopped: the walk to the stand before the leg to $I printed no result word twice (the executor did not run); no way back"
         restnpc noexec "the walk to the stand before the leg to $I did not run twice"; end 5 noexec "$(lastpos)";;
    esac
    if blindt "$W"; then blindstop $((N-1)) "the walk to the stand before the leg to $I ended blindgap"; fi
    WW=$(echo "$W" | grep -a -o "result=[a-z_]*" | head -1 | cut -c8-)
    if [ "$WW" != arrived ]; then
      case "$LEGSOFT" in
        # (talk6c M1) a walk that did not arrive is never followed by another walk, look or talk: no stepping talk
        # from here, no way back; the leg's NPC and every later one leg_notarrived, code 5 notback
        *" $WW "*) LEGF=$I; WP=$(hudpos "$W")
           echo "$(date +%T) ROUTE_TALK stopped: the walk back to the stand $SREF before the leg to $I did not arrive ($WW); no further key, no way back (a walk that did not arrive is never followed by another walk, look or talk)"
           restnpc leg_notarrived "the walk back to the stand before the leg to $I ended $WW; nothing more sent"
           end 5 notback "${WP:-$(lastpos)}";;
      esac
      echo "$(date +%T) ROUTE_TALK stopped: the walk to the stand before the leg to $I ended '${WW:-no word}'; nothing more sent, no way back"
      restnpc "leg_${WW:-noword}" "the walk to the stand before the leg to $I ended ${WW:-without a word}"; end 4 legstop "$(hudpos "$W")"
    fi
    HW=$(bash hand_1126/h.sh hudw); PW=$(hudpos "$HW")
    # (talk6c) after a walk the rest is never talked to from an unknown place: no hud = code 4 legstop
    if [ -z "$PW" ]; then
      echo "$(date +%T) ROUTE_TALK stopped: no readable hud after the walk back to the stand before the leg to $I (${HW:0:100}); nothing more sent, no way back"
      restnpc leg_nohud "no readable hud after the walk back to the stand before the leg to $I; nothing more sent"; end 4 legstop "$(lastpos)"
    fi
    if flagsbad "$HW"; then echo "$(date +%T) flags say falling / swimming / dead: stopping"; restnpc flags "after the walk to the stand before the leg to $I"; end 4 flags "$PW"; fi
    # (talk6c N1) after the walk back the leg's first point must be within RT_BACK_YD
    D=$(yd "$PW" "$LF1")
    if awk -v d="$D" -v m="${RT_BACK_YD:-2}" 'BEGIN{exit !(d>m)}'; then
      echo "$(date +%T) ROUTE_TALK stopped: after the walk back the character stands at $PW, $D yd from the first point $LF1 of the leg to $I (limit ${RT_BACK_YD:-2} yd); nothing more sent, no way back"
      restnpc leg_notatstart "after the walk back $D yd from the first point of the leg to $I; nothing more sent"; end 4 legstop "$PW"
    fi
  fi
  D=$(yd "$PW" "$LF1")
  if awk -v d="$D" -v m="${RT_START_YD:-3}" 'BEGIN{exit !(d>m)}'; then
    LEGSTOP=1; LEGS_SKIP=$I; echo "$(date +%T) leg npc=$I skipped why=notatstart (the character stands at $PW, $D yd from the leg's first point $LF1, limit ${RT_START_YD:-3} yd); the rest is talked to from here"; return 1
  fi
  # (talk6c M2) the stop file (and the latch) right before the leg's walk: also after the window close and the walk back
  if SF=$(stopf); then restnpc stopfile "$SF present right before the leg to $I"; end 3 stop "$PW"; fi
  if blindf; then blindstop $((N-1)) "the latch file is there before the leg to $I"; fi
  hstep route "$LF" ${RT_TIMEOUT:-120}; HR=$?
  W=$HOUT
  echo "$(date +%T) leg npc=$I in: ${W:0:200}"
  case $HR in
    8) restnpc barwatch "barwatch.exe did not end before the retry of the leg to $I"; end 8 barwatch "$(lastpos)";;
    2) echo "$(date +%T) ROUTE_TALK stopped: the leg to $I printed no result word twice (the executor did not run); no way back"
       restnpc noexec "the leg to $I did not run twice"; end 5 noexec "$(lastpos)";;
  esac
  if blindt "$W"; then blindstop $((N-1)) "the leg to $I ended blindgap"; fi
  WW=$(echo "$W" | grep -a -o "result=[a-z_]*" | head -1 | cut -c8-)
  if [ "$WW" != arrived ]; then
    case "$LEGSOFT" in
      *" $WW "*) LEGF=$I; WP=$(hudpos "$W")
         # (talk6b M3) no key after a walk that did not arrive: the verdict lines of the rest, then code 5 notback
         echo "$(date +%T) ROUTE_TALK stopped: the leg to $I did not arrive ($WW); no further key, no way back (a walk that did not arrive is never followed by another walk, look or talk)"
         restnpc leg_notarrived "the leg to $I ended $WW; nothing more sent"
         end 5 notback "${WP:-$(lastpos)}";;
    esac
    echo "$(date +%T) ROUTE_TALK stopped: the leg to $I ended '${WW:-no word}'; nothing more sent, no way back"
    restnpc "leg_${WW:-noword}" "the leg to $I ended ${WW:-without a word}"; end 4 legstop "$(hudpos "$W")"
  fi
  H=$(bash hand_1126/h.sh hud); echo "$(date +%T) hud: $H"
  if flagsbad "$H"; then echo "$(date +%T) flags say falling / swimming / dead: stopping"; restnpc flags "after the leg to $I"; end 4 flags "$(hudpos "$H")"; fi
  KS=$((KS+1)); STAND[$KS]=$(grep -a '^p ' "$LF" | tail -n 1 | awk '{print $2","$3}'); LEGW[$KS]=$LF; LEGI[$KS]=$I
  approach_reset
  # the target clear of v7, once per stand
  if [ "${RT_CLEAR_TARGET:-1}" != 0 ]; then
    if blindf; then blindstop $((N-1)) "the latch file is there before the target clear"; fi
    CT=$(bash hand_1126/h.sh cleartarget $I); echo "$(date +%T) ${CT:0:200}"
    CW=$(echo "$CT" | grep -a -o "cleartarget result=[a-z]*" | head -1 | cut -c20-)
    case "$CW" in
      none|cleared|still|window|editbox|moving) ;;
      blindgap) blindstop $((N-1)) "the target clear ended blindgap";;
      *) echo "$(date +%T) ROUTE_TALK stopped: the target clear said ${CW:-nothing}; nothing more sent, no way back"
         restnpc "cleartarget_${CW:-noanswer}" "the target clear stopped the stand"; end 4 "cleartarget_${CW:-noanswer}" "$(hudpos "$H")";;
    esac
  fi
  return 0
}
# legback: the way back from stand KS > 0 (never returns). LEGBACK when every leg arrived, else each arrived leg
# reversed (last first) and then v8's way back from the first stand (the launcher's back file or the way in reversed)
legback() {
  local SREF=${STAND[$KS]} BFS=() i F R2 P DB W HR
  if [ "$KS" -eq "$LEGG" ] && [ -n "$LB" ]; then
    BFS=("$LB"); R2="$LB (ROUTE_TALK_LEGBACK, from the last stand)"
  else
    for ((i=KS; i>=1; i--)); do
      F=${ROUTE_TALK_LOGDIR:-$NH_MIXED/logs/nav2}/route_legback_${ID}_${LEGI[$i]}_$(date +%m%d_%H%M%S).txt
      R2=$(python -B hand_1126/rev_route.py "${LEGW[$i]}" "$F" 2>&1)
      if [ $? -ne 0 ] || [ ! -s "$F" ]; then echo "route_talk: rev_route.py failed on the leg to ${LEGI[$i]}: ${R2:0:200}"; end 9 usage "$(lastpos)"; fi
      BFS+=("$F")
    done
    if [ -n "$XB" ]; then BFS+=("$XB")
    else
      F=${ROUTE_TALK_LOGDIR:-$NH_MIXED/logs/nav2}/route_back_${ID}_$(date +%m%d_%H%M%S).txt
      R2=$(python -B hand_1126/rev_route.py "$RF" "$F" 2>&1)
      if [ $? -ne 0 ] || [ ! -s "$F" ]; then echo "route_talk: rev_route.py failed: ${R2:0:200}"; end 9 usage "$(lastpos)"; fi
      BFS+=("$F")
    fi
    R2="${#BFS[@]} files: the walked legs reversed, then the way back from the first stand"
  fi
  P=$(lastpos)
  if [ "$P" = unknown ]; then echo "$(date +%T) ROUTE_TALK no position before the way back: no walk"; end 7 nopos; fi
  DB=$(yd "$P" "$SREF")
  echo "$(date +%T) way back from stand $KS: $R2; the character stands at $P, $DB yd from the stand $SREF"
  if awk -v d="$DB" -v m="${RT_BACK_YD:-2}" 'BEGIN{exit !(d>m)}'; then
    # (talk6c M2) the stop file and the latch right before the walk to the stand (the check before legback came before
    # rev_route.py and a hud read)
    if SF=$(stopf); then echo "$(date +%T) STOP file $SF present: no walk to the stand, no way back"; end 3 stop "$P"; fi
    if blindf; then blindsay "the latch file is there before the walk to the stand"; end 4 blindgap "$P"; fi
    approach_way "$SREF" "$P"
    hstep walk $AP_WAY "$SREF"; HR=$?
    W=$HOUT
    echo "$(date +%T) to the stand first ($DB yd): ${W:0:160}"
    case $HR in
      8) end 8 barwatch "$(lastpos)";;
      2) echo "$(date +%T) ROUTE_TALK not back: the walk to the stand printed no result word twice"; end 5 noexec "$(lastpos)";;
    esac
    if blindt "$W"; then blindsay "the walk to the stand ended blindgap"; end 4 blindgap "$(lastpos)"; fi
    case "$W" in *result=arrived*) ;; *) echo "$(date +%T) ROUTE_TALK not back: the walk to the stand $SREF did not arrive; no way back"; end 5 notback "$(lastpos)";; esac
  fi
  for F in "${BFS[@]}"; do
    if SF=$(stopf); then echo "$(date +%T) STOP file $SF present: no further way back"; end 3 stop "$(lastpos)"; fi
    if blindf; then blindsay "the latch file is there before a part of the way back"; end 4 blindgap "$(lastpos)"; fi
    hstep route "$F" ${RT_TIMEOUT:-120}; HR=$?
    W=$HOUT
    echo "$(date +%T) route back ($(basename "$F")): ${W:0:200}"
    case $HR in
      8) end 8 barwatch "$(lastpos)";;
      2) echo "$(date +%T) ROUTE_TALK not back: the way back printed no result word twice"; end 5 noexec "$(lastpos)";;
    esac
    if blindt "$W"; then WP=$(hudpos "$W"); blindsay "the way back ended blindgap"; end 4 blindgap "${WP:-$(lastpos)}"; fi
    case "$W" in
      *result=arrived*) ;;
      *) WP=$(hudpos "$W"); echo "$(date +%T) ROUTE_TALK not back: $(basename "$F") did not arrive (no result=arrived); no further walk"
         end 5 notback "${WP:-$(lastpos)}";;
    esac
  done
  P=$(lastpos)
  echo "$(date +%T) ROUTE_TALK back at $P ($(yd "$P" "$FP") yd from the route's first point $FP)"
  end $CODE $WHY "$P"
}
# <<< talk6
# (menu b5b) the face (bearing) of npc $1 in a look line $2, or empty when he was not seen: seenface of pick_lib.sh
# (v4; the same answer as v3's), and openedid (exact id) for the look's opened= list
echo "$(date +%T) route_talk v9 npc=$ID route=$RF first=$FP last=$LP back=${ROUTE_TALK_BACK:-1}${KEEPID:+ keep=$KEEPID}${XB:+ backfile=$XB}${LEGG:+ legs=$LEGG${LB:+ legback=$LB}}"
if SF=$(stopf); then allnpc stopfile "$SF present, nothing walked"; end 3 stop; fi
H=$(bash hand_1126/h.sh hud); echo "$(date +%T) hud: $H"
P=$(hudpos "$H")
if [ -z "$P" ]; then allnpc nopos "the hud gave no position, nothing walked"; end 7 nopos; fi
if flagsbad "$H"; then echo "$(date +%T) flags say falling / swimming / dead: stopping"; allnpc flags "before the way in"; end 4 flags "$P"; fi
D=$(yd "$P" "$FP")
if awk -v d="$D" -v m="${RT_START_YD:-3}" 'BEGIN{exit !(d>m)}'; then
  echo "$(date +%T) ROUTE_TALK not at the start: the character stands at $P, $D yd from the route's first point $FP (limit ${RT_START_YD:-3} yd); nothing walked"
  allnpc notstart "$D yd from $FP"
  end 6 notstart "$P"
fi
if blindf; then blindsay "the latch file is there before the way in"; allnpc blindgap "nav_blind.flag present, nothing walked"; end 4 blindgap "$P"; fi
# (menu b5b) the monitor must be gone before the first step that sends anything; BARWATCH_STOP stays in place
if ! bw_guard; then
  allnpc barwatch "barwatch.exe did not end within ${BW_WAIT_S:-15} s, nothing walked"
  end 8 barwatch "$P"
fi
hstep route "$RF" ${RT_TIMEOUT:-120}; HR=$?
W=$HOUT
echo "$(date +%T) route in: ${W:0:200}"
case $HR in
  8) allnpc barwatch "barwatch.exe did not end before the retry of the way in, nothing walked"
     end 8 barwatch "$(lastpos)";;
  2) echo "$(date +%T) ROUTE_TALK stopped: the way in printed no result word twice (the executor did not run); nothing walked"
     allnpc noexec "the way in did not run twice"
     end 2 noexec "$(lastpos)";;
esac
if blindt "$W"; then WP=$(hudpos "$W"); blindsay "the way in ended blindgap"; allnpc blindgap "the way in ended blindgap"; end 4 blindgap "${WP:-$(lastpos)}"; fi
case "$W" in
  *result=arrived*) ;;
  *) WP=$(hudpos "$W")
     echo "$(date +%T) ROUTE_TALK stopped: the way in did not arrive (no result=arrived); no look, no talk, no way back"
     allnpc noroute "the way in did not arrive"
     end 2 noroute "${WP:-$(lastpos)}";;
esac
H=$(bash hand_1126/h.sh hud); echo "$(date +%T) hud: $H"
if flagsbad "$H"; then echo "$(date +%T) flags say falling / swimming / dead: stopping"; allnpc flags "after the way in"; end 4 flags "$(hudpos "$H")"; fi
# >>> cleartarget (v7): once per stand, before the look / talk / approach / click pick: one Escape clears a hard target
# that is another unit (h.sh cleartarget <keep id>); stop (code 4) on menu / flags / nohud / blindgap
if [ "${RT_CLEAR_TARGET:-1}" != 0 ]; then
  if blindf; then blindsay "the latch file is there before the target clear"; allnpc blindgap "nav_blind.flag present before the target clear"; end 4 blindgap "$(hudpos "$H")"; fi
  CT=$(bash hand_1126/h.sh cleartarget ${KEEPID:-$ID}); echo "$(date +%T) ${CT:0:200}"
  CW=$(echo "$CT" | grep -a -o "cleartarget result=[a-z]*" | head -1 | cut -c20-)
  case "$CW" in
    none|cleared|still|window|editbox|moving) ;;
    blindgap) blindsay "the target clear ended blindgap"; allnpc blindgap "the target clear ended blindgap"; end 4 blindgap "$(hudpos "$H")";;
    *) echo "$(date +%T) ROUTE_TALK stopped: the target clear said ${CW:-nothing}; nothing more sent, no way back"
       allnpc "cleartarget_${CW:-noanswer}" "the target clear stopped the stand"; end 4 "cleartarget_${CW:-noanswer}" "$(hudpos "$H")";;
  esac
fi
# <<< cleartarget
# >>> talk3: with the approach on, the look round runs only for an NPC the approach did not reach
approach_reset; approach_ctx "route:$RF"
# (talk5) no look round here any more (v7 ran "h.sh look" when the approach was off)
L=""
ALLN=("$ID:$X:$Y" "${EXTRA[@]}")
# <<< talk3
DONE=""; N=0; MISS=0
for A in "$ID:$X:$Y" "${EXTRA[@]}"; do
  IFS=: read -r I AX AY <<< "$A"
  N=$((N+1))
  # stay_window: after the picked NPC nothing more (no further leg, no further talk)
  if [ -n "$KEEPID" ] && [ -n "$KEPT" ]; then break; fi
  if blindf; then blindstop $((N-1)) "the latch file is there before the talk"; fi
  # >>> talk6 (v9): the leg to this NPC's own stand (only with ROUTE_TALK_LEGS); (talk6b) a leg that does not arrive
  # ends the script inside legwalk (code 5 notback, no further key)
  if [ -n "$LEGG" ] && [ -n "${LEGFILE[$I]}" ] && [ -z "$LEGSTOP" ]; then legwalk "$I"; fi
  PREVI=$I; PREVX=$AX; PREVY=$AY
  # <<< talk6
  # stay_window: only the picked NPC is talked to (his legs above are walked; no verdict line for the others)
  if [ -n "$KEEPID" ] && [ "$I" != "$KEEPID" ]; then echo "$(date +%T) keep: no talk to $I (the owner picked $KEEPID only)"; continue; fi
  KM=close; [ -n "$KEEPID" ] && KM=keep
  # >>> talk3: the pick first (CLICKPICK_FIRST), then the approach; APRC 0 = reached (T set), 1 = the old lines,
  # 6 = no rule-shaped route (T set, no stepping talk)
  T=""; APRC=1; CPF=""
  case ",${CLICKPICK_FIRST:-}," in
    *",$I,"*) if clickpick_on "$I"; then CPF=1; cpick "$I" "$AX" "$AY" first && APRC=0; fi;;
  esac
  # (clickpick2 review F3) the pick gave up because of combat (or its last read was still in combat): no old lines
  # (h.sh's P has navset:combatrun:1, its face2 / walk2 would turn or step in that combat); APRC 7 = the miss, then
  # the way back
  if [ $APRC -ne 0 ] && [ -n "$CPF" ] && { [ "$CP_WHY" = combat ] || [ "${CP_INCOMBAT:-0}" = 1 ]; }; then
    APRC=7; T="result=clickpick_combat (the click pick ended in combat; no old lines in combat, the way back follows)"
    echo "$(date +%T) npc $I: interact2 $T"
  fi
  if [ $APRC -ne 0 ] && [ $APRC -ne 7 ] && approach_on; then
    approach_talk "$I" "$AX" "$AY"; APRC=$?
    case $APRC in
      0) T=$AP_LINE; echo "$(date +%T) npc $I: interact2 ${T:0:190}";;
      3) SF=$(stopf); echo "$(date +%T) npc $I: interact2 result=stopfile (${SF:-a stop file} present during the approach)"
         end 3 stop "$(lastpos)";;
      8) echo "$(date +%T) npc $I: interact2 result=barwatch (barwatch.exe did not end during the approach)"
         end 8 barwatch "$(lastpos)";;
      4) if blindt "$AP_WHY"; then blindstop $((N-1)) "the approach ended $AP_WHY"; fi
         echo "$(date +%T) npc $I: interact2 result=${AP_WHY:-flags} (the approach stopped, nothing more sent)"
         end 4 flags "$(lastpos)";;
      5) for B in "${ALLN[@]:$((N-1))}"; do
           echo "$(date +%T) npc ${B%%:*}: interact2 result=approach_${AP_WHY:-soft} (the approach ended softly; no more talks, the way back follows)"
           MISS=$((MISS+1))
         done
         break;;
      6) T=$AP_LINE; echo "$(date +%T) npc $I: interact2 ${T:0:190}";;
      *) APRC=1;;
    esac
  fi
  if [ $APRC -eq 1 ]; then
  # <<< talk3
  # >>> talk5: (a) the stand talk: one call, face B + the key on the soft target, when D <= 4.5 yd; no look round
  T=""; NOSOFT=""
  STH=$(bash hand_1126/h.sh hud); STP=$(hudpos "$STH")
  [ -n "$STP" ] && st_geom "$STP" "$AX,$AY" || { ST_D=""; ST_B=""; }
  if [ -z "$ST_D" ]; then
    NOSOFT=1; echo "$(date +%T) stand talk for id=$I: no position in the hud (${STH:0:80}): no key press, the stepping talk follows"
  elif ! st_near; then
    NOSOFT=1; SFAR="$SFAR${SFAR:+,}$I"
    echo "$(date +%T) stand_far npc=$I d=$ST_D (more than ${ST_FAR_YD:-4.5} yd from the listed point $AX,$AY: the stand is too far for the key, fix the route)"
  else
    # (talk5b) a stop file is noticed before the key call (as meshgo.sh; the per-NPC line of a stop file, code 3)
    if SF=$(stopf); then echo "$(date +%T) npc $I: interact2 result=stopfile ($SF present before the stand talk)"; end 3 stop "$(lastpos)"; fi
    STF=$(st_face "$I" "$(st_soft "$STH")")
    if [ "$KM" = keep ]; then SO=$(bash hand_1126/h.sh keeptalk $I $AX $AY ${ST_FAR_YD:-4.5}); st_judge_keep "$SO" "$I"
    else SO=$(bash hand_1126/h.sh softtalk $I $STF); st_judge "$SO" "$I"; fi
    echo "$(date +%T) stand talk id=$I d=$ST_D bearing=${ST_B:--} face=$STF${ST_F2:+ face2=$ST_F2}: $ST_WORD (softwait=$ST_SW press=$ST_IA) ${SO:0:200}"
    case $ST_WORD in
      window|silent|other) T=$ST_LINE; echo "$(date +%T) npc $I: interact2 ${T:0:190}";;
      blindgap) blindstop $((N-1)) "the stand talk ended blindgap";;
      nosoft) NOSOFT=1;;
    esac
  fi
  # (b) as v7 from here, without the look: the pick by key only when the soft target never came (v7: not seen)
  if [ -z "$T" ] && [ -n "$NOSOFT" ] && pick_on; then
  # <<< talk5
    if [ "$KM" = keep ]; then PL_IAMODE=keep pick_talk "$I" "$AX" "$AY" "$L"; else pick_talk "$I" "$AX" "$AY" "$L"; fi; PRC=$?
    case $PRC in
      0) T=$PT_LINE; echo "$(date +%T) npc $I: interact2 ${T:0:190} (picked by the target key)";;
      3) SF=$(stopf); echo "$(date +%T) npc $I: interact2 result=stopfile (${SF:-a stop file} present during the pick)"
         end 3 stop "$(lastpos)";;
      8) echo "$(date +%T) npc $I: interact2 result=barwatch (barwatch.exe did not end during the pick)"
         end 8 barwatch "$(lastpos)";;
      *) if blindt "$PT_LINE"; then blindstop $((N-1)) "the pick's talk ended blindgap"; fi
         echo "$(date +%T) pick for id=$I did not reach it: the talk by sight follows";;
    esac
  fi
  if [ -z "$T" ]; then
  # (talk5b) no facing argument: v7's call when its look did not see the NPC (a facing switches interact2 into a mode
  # that does not trust the listed point)
  T=$(htalk $I $AX $AY 10 28)
  echo "$(date +%T) npc $I: interact2 ${T:0:190}"
  # (menu b5b) one second attempt after these words (482 at 16:52: result=blocked 8.5 yd away behind the counter,
  # the same stand gave silent how=hardkey in the morning): the look once more, then a talk without walking
  case "$T" in
    *result=window*|*result=silent*how=hardkey*) ;;
    *result=blocked*|*result=lostsight*|*result=notseen*|*result=nowindow*|*result=wrongwindow*)
      W1=$(echo "$T" | grep -a -o "result=[a-z]*" | head -1 | cut -c8-)
      # (talk5) no second look; (talk5b) the talk without walking and without a facing (v7's call when its look saw nothing)
      echo "$(date +%T) second try for id=$I after $W1: no look"
      T=$(htalk $I $AX $AY 0 28)
      echo "$(date +%T) npc $I: interact2 ${T:0:190} (second try, first was $W1)";;
  esac
  fi
  # >>> talk3
  fi
  if blindt "$T"; then blindstop $((N-1)) "the talk ended blindgap"; fi
  # the click pick as the last resort (never moves the character): after the words the label reader leaves
  case "$T" in
    *result=window*|*result=silent*how=hardkey*) ;;
    *) W1=$(echo "$T" | grep -a -o "result=[a-z_]*" | head -1 | cut -c8-)
       case "$W1:$T" in
         notseen:*|wrongwindow:*|nowindow:*|stepsout:*|nolabel:*|*sight_state=nolabel*|*rule=no_rule_route*|silent:*src=soft_softwait*)
           if [ -z "$CPF" ] && clickpick_on "$I"; then cpick "$I" "$AX" "$AY" "${W1:-none}"; fi;;
       esac;;
  esac
  # <<< talk3
  if blindt "$T"; then blindstop $((N-1)) "the click pick ended blindgap"; fi
  case "$T" in
    *result=window*) rec $I window "interact2 by sight; ${T:0:60}"; DONE="$DONE $I";;
    *result=silent*how=hardkey*) rec $I silent "hard target silent; ${T:0:60}"; DONE="$DONE $I";;
    *result=silent*how=click*)
      if [[ ",${HAND_QUEST_NOTHING:-}," == *",$I,"* ]]; then
        if quest_click_selected "$I" "$T"; then
          rec "$I" silent "fresh HUD hard target $I after click; ${T:0:60}"
          DONE="$DONE $I"
        else
          echo "$(date +%T) npc $I: interact2 result=unconfirmed (quest click; ${T:0:190})"
          MISS=$((MISS+1))
        fi
      else
        MISS=$((MISS+1))
      fi;;
    *) MISS=$((MISS+1));;
  esac
  [ -n "$KEEPID" ] && KEPT=1      # stay_window: the picked NPC had his talk
done
echo "$(date +%T) ROUTE_TALK reached:${DONE:- none} of $N"
if [ $MISS -eq 0 ]; then CODE=0; WHY=done; else CODE=1; WHY=missed; fi
# >>> stay_window: the picked NPC answered: nothing more is sent (his window stays open, the character stays)
if [ -n "$KEEPID" ]; then
  case " $DONE " in
    *" $KEEPID "*) echo "$(date +%T) ROUTE_TALK_KEEP npc=$KEEPID: his window is left open (or he is the hard target), the character stays at the stand; no way back, nothing more sent"
       end $CODE $WHY "$(lastpos)";;
  esac
  echo "$(date +%T) ROUTE_TALK_KEEP npc=$KEEPID did not answer: the end as without the keep word"
fi
# <<< stay_window
if [ "${ROUTE_TALK_BACK:-1}" = "0" ]; then
  echo "$(date +%T) ROUTE_TALK_BACK=0: staying at the stand"
  end $CODE $WHY "$(lastpos)"
fi
if SF=$(stopf); then echo "$(date +%T) STOP file $SF present: no way back"; end 3 stop "$(lastpos)"; fi
if blindf; then blindsay "the latch file is there before the way back"; end 4 blindgap "$(lastpos)"; fi
[ "$KS" -gt 0 ] && legback   # talk6 (v9): from a leg's stand (never returns)
if [ -n "$XB" ]; then
  # (v5) the launcher's own way back (checked at the top)
  BF=$XB; R="$XB (way-back file of the launcher, $(grep -a -c '^p ' "$XB") points)"
else
BF=${ROUTE_TALK_LOGDIR:-$NH_MIXED/logs/nav2}/route_back_${ID}_$(date +%m%d_%H%M%S).txt
R=$(python -B hand_1126/rev_route.py "$RF" "$BF" 2>&1)
if [ $? -ne 0 ] || [ ! -s "$BF" ]; then echo "route_talk: rev_route.py failed: ${R:0:200}"; end 9 usage "$(lastpos)"; fi
fi
P=$(lastpos)
if [ "$P" = unknown ]; then echo "$(date +%T) ROUTE_TALK no position before the way back: no walk"; end 7 nopos; fi
DB=$(yd "$P" "$LP")
echo "$(date +%T) way back: $R; the character stands at $P, $DB yd from the stand $LP"
# (menu b5 review) the talks (interact2 steps toward each NPC) may have moved the character off the route: back to
# the stand first, so that the reversed route does not start with a straight line through a wall or off a stair
if awk -v d="$DB" -v m="${RT_BACK_YD:-2}" 'BEGIN{exit !(d>m)}'; then
  # >>> talk3: back along the approach trail first (AP_WAY is empty when the approach did not move)
  approach_way "$LP" "$P"
  hstep walk $AP_WAY "$LP"; HR=$?
  # <<< talk3
  W=$HOUT
  echo "$(date +%T) to the stand first ($DB yd): ${W:0:160}"
  case $HR in
    8) end 8 barwatch "$(lastpos)";;
    2) echo "$(date +%T) ROUTE_TALK not back: the walk to the stand printed no result word twice"; end 5 noexec "$(lastpos)";;
  esac
  if blindt "$W"; then blindsay "the walk to the stand ended blindgap"; end 4 blindgap "$(lastpos)"; fi
  case "$W" in
    *result=arrived*) ;;
    *) echo "$(date +%T) ROUTE_TALK not back: the walk to the stand $LP did not arrive; no way back"
       end 5 notback "$(lastpos)";;
  esac
fi
hstep route "$BF" ${RT_TIMEOUT:-120}; HR=$?
W=$HOUT
echo "$(date +%T) route back: ${W:0:200}"
case $HR in
  8) end 8 barwatch "$(lastpos)";;
  2) echo "$(date +%T) ROUTE_TALK not back: the way back printed no result word twice"; end 5 noexec "$(lastpos)";;
esac
if blindt "$W"; then WP=$(hudpos "$W"); blindsay "the way back ended blindgap"; end 4 blindgap "${WP:-$(lastpos)}"; fi
case "$W" in
  *result=arrived*) ;;
  *) WP=$(hudpos "$W")
     echo "$(date +%T) ROUTE_TALK not back: the way back out did not arrive (no result=arrived); no further walk"
     end 5 notback "${WP:-$(lastpos)}";;
esac
P=$(lastpos)
echo "$(date +%T) ROUTE_TALK back at $P ($(yd "$P" "$FP") yd from the route's first point $FP)"
end $CODE $WHY "$P"
