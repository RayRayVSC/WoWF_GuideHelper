# clickpick_lib.sh - (clickpick2, 2026-11-27, written offline, NEVER RUN LIVE in this form) the click pick for the talk
# scripts (route_talk.sh, meshgo.sh, hand_1126/clickpick.sh). SOURCED from the wowhelper folder AFTER
# hand_1126/bw_guard.sh (it sources bw_guard.sh itself when bw_guard is not defined). Sourcing it sends nothing.
# Round 1 = talk3 + fix1 (installed 2026-11-27 / 05:30). Round 2 = this file; plan, critique and notes in
# wowhelper_dev/clickpick2/ (PLAN_clickpick2.md, CRITIQUE_clickpick2.md, NOTES_clickpick2.md).
# Round 4 (wowhelper_dev/clickpick4/NOTES_clickpick4.md, 2026-11-27 night): the bottom interface (unit frame, bars)
# no longer refuses the whole phase; clickpick.py ends the click band above it. Only the phase case changed here.
# Round 4b (wowhelper_dev/clickpick4b/NOTES_clickpick4b.md): one more phase case, why=ui_cut_nolabel (no blind click).
#
# Why: the look reads green name labels; a label of two Chinese characters (Jorgen 4959) or an imp hidden behind the
# own character (Zggi 1733) is not identified. A left click on the body makes the NPC the hard target, then the
# interact key on the hard target answers (2026-11-26 Jorgen; 2026-11-27 the installed pick did it).
# What 05:32 showed (Zggi): a left click on an NPC with something to say OPENS ITS WINDOW (Zardeth's quest window);
# round 1 stopped there with the window open and no way back. Round 2:
#   - a window is a normal event: the wanted NPC's window = reached (closed by interact2's own close: 3.1); another
#     NPC's window is closed by the executor (interact2 with the WANTED id: its NavWin0Handle closes the foreign window
#     with clicks on the close button, strip-checked; 3.2), that NPC is never clicked again, the pick goes on with its
#     next point inside the same click budget; the pick never clicks the X itself and sends no ESC for a window
#     (round 3: the only ESC of the pick is the target clear below, never while a window is open)
#   - every interact2 of the pick has navset:iacloseesc:0 (no ESC) and is followed by a fresh read-only hud (no
#     window, not moved, not turned)
#   - only a window that does not close stops the pick (code 5: the wanted NPC's own, reached; code 6: another's);
#     every other miss is code 1 after a fresh read showed no window and no move: the caller walks its way back
#   - combat (IN_COMBAT, seen 04:00 and 05:23 at the Lamb stands for about 5 s): no click, no turn, no key; a
#     read-only wait of up to 8 s (4 x 2 s, ends at the first clear read), at most 2 waits per pick; a close that
#     ran into combat (interact2's life gate ends it result=combat before any close) is repeated once after the wait
#   - phases (clickpick.py plan): with another NPC within 6 yd and 70 deg (Zardeth for Zggi) phase A turns him behind
#     the own body (face = bearing + s*clamp(d,30,50)), then B (the bearing), then C (35 deg the other way): one turning
#     direction; alone: B first (the proven Jorgen geometry), then 35 deg each side; at least 0.6 s between turns
#     (owner rule 2) and before every return (critique N4)
#   - click points: fixed pixels under the label (default +32 / +55 / +18, small class from data/clickpick/
#     body_class.tsv: +18 / +32 and 30 px to each side), never in the own-body box SELF; labels near a known other
#     NPC's column (neighbours, service NPCs within 6 yd, NPCs learned by a click) are never clicked
#   - before each click a fresh read-only hud when the last one is older than 1.5 s (critique S3); a window seen there
#     or in the click call's leading hud belongs to an earlier click and is handled first
# Round 3 (wowhelper_dev/clickpick3/NOTES_clickpick3.md, 2026-11-27; written offline, NEVER RUN LIVE in this form):
#   - C1 the target clear: live 07:36 the own pet was the hard target and the click on the imp opened Zardeth's
#     window; 07:42 with no hard target the same click picked the imp (one sample each, the cause is not proven).
#     Before the first click of a pick, and before the next click after another NPC's window was closed, a hard
#     target that is another unit is cleared by ONE Escape ("key:ESC:60" in a sending call, then wait 300 ms, a shot
#     and a hud). Only when a read-only hud at most 400 ms old passes the judge (no window, no edit box, life /
#     control clean, standing, not moved) and its target is neither 0 nor the wanted NPC (clickpick.py tclear). Never
#     with target 0 (that ESC would open the game menu), never with a window open. Not cleared by the one press: no
#     second press for that click, logged, the click goes on. At most 3 presses per pick (CLICKPICK_ESC_MAX may lower
#     it). The shot after the press is checked for the game menu: shown, or not readable = code 4, nothing more sent.
#   - C2 the label retry: a click under a label that opened ANOTHER NPC's window no longer marks that label at once:
#     after the window is closed (and the target cleared by C1) the SAME point is clicked once more (once per label);
#     only a second foreign window from that label marks it (and learns that NPC). Click budget 8, window budget 3.
#   - switch CLICKPICK_CLEAR_TARGET (default 1; 0 = round 2: no ESC at all, no retry)
# Left clicks only; no right click; keys only inside interact2 (the interact key on the hard target) and the C1
# Escape; the pick never moves the character (moved 0.3 yd / turned 3 deg = code 4).
# Switch: on for an NPC when CLICKPICK=1 in the environment, or data/npcmenu/clickpick.cfg has "on=1" and its "ids="
#   list holds the id ("ids=*" = every NPC); CLICKPICK=0 wins. hand_1126/clickpick.sh forces it on.
# API
#   clickpick_on <id>             0 = on for this id and usable
#   clickpick_talk <id> <x> <y>   0 reached: CP_LINE = the wanted NPC's own interact2 line (filtered) + " src=clickpick
#                                   clicks=<n> via=<click_window|hardkey>"
#                                 1 not reached, clean (a fresh read: no window, not moved): CP_LINE = the failed
#                                   interact2 line of the wanted NPC when the talk ran, else empty; CP_WHY the reason
#                                 3 a stop file | 4 the owner or the game acted (CP_WHY; nothing more sent)
#                                 5 reached, but the wanted NPC's window did not close (CP_LINE = its window line;
#                                   the caller prints and records it, then ends 4 window_open)
#                                 6 not reached and a window is still open (CP_WIN = "<npc> <itype>", CP_WHY): the
#                                   caller prints result=clickpick_window_open and ends 4 window_open
#                                 8 barwatch.exe did not end
#   CP_FOREIGN: the hard target at the end when it is another NPC (else empty; critique S7, logged)
#   CP_INCOMBAT: 1 when the pick's last read still showed the combat bit (review F3): with code 1 and CP_WHY=combat
#     or CP_INCOMBAT=1 the callers run no old lines (no look / approach / talk by sight), only the miss and the way back
#   (review round 2) a failed read before a close sends nothing (code 4 nohud_before_close); a failed final read
#   twice = code 4 nohud_final, never code 1; code 5 always has CP_LINE "result=window npc=<id> ..." (F2); the lib's
#   own globals are CP_FR / CP_FRS (the callers' CPF flag is theirs, F1)
#   CP_LINE is set ONLY from interact2 lines whose npc= is the wanted id and that come from the own-window close or
#   the hard-target talk (critique M2); a close of another NPC's window never sets it.
# Output: lines "HH:MM:SS clickpick id=<id> ..." only (never "npc <digits>:", never "pos=", never
# "interact2 result="). Raw executor output: <logdir>/clickpick_<id>_<stamp>.<step>; screenshots
# clickpick_<id>_<stamp>_<phase>.png with a .pts file next to each (CLICKPICK_SHOT_KEEP as in round 1).
# env: CLICKPICK, CLICKPICK_MAX (8), CLICKPICK_MAX_YD (4.5), CLICKPICK_WAIT_MS (350), CLICKPICK_LOGDIR
#      (<project>/logs/nav2), CLICKPICK_PY (python), CLICKPICK_EXE (./<EXE of h.sh>),
#      CLICKPICK_EXE_LOGD (../logs/nav2), CLICKPICK_SHOT_KEEP, CLICKPICK_CLEAR_TARGET (1), CLICKPICK_ESC_MAX (3, 0..3)

CP_INIT=""; CP_X=""; CP_B=""; CP_P=""; CP_LOGD=""; CP_PY=""; CP_LOGDIR=""
CP_LINE=""; CP_WHY=""; CP_CLICKS=0; CP_ID=""; CP_WIN=""; CP_FOREIGN=""
CP_LASTTURN=0; CP_HUDF=""; CP_HUDT=0; CP_CWAITS=0; CP_WCLOSES=0; CP_NCALL=0; CP_REF=""; CP_RAW=""
CP_ACT=""; CP_RC=0; CP_LEARNED=""; CP_INCOMBAT=0; CP_FR=""; CP_FRS=""; CP_BLIND=""
CP_ESCS=0; CP_TCL=""

cp_now() { date +%T; }
cp_say() { echo "$(cp_now) clickpick id=$CP_ID $*" | sed -e 's/npc \([0-9]\)/npc_\1/g' -e 's/pos=/xy=/g' -e 's/interact2 result=/press=/g' -e 's/ at \(-\{0,1\}[0-9]\)/ near \1/g'; }
cp_ms() { local n; n=$(date +%s%N 2>/dev/null); case "$n" in *N|'') echo 0;; *) echo $((n / 1000000));; esac; }
cp_stopf() { local S; for S in data/nav/STOP data/npcmenu/ROUND_STOP; do [ -f "$S" ] && { echo "$S"; return 0; }; done; return 1; }
cp_cfg() {
  [ -f data/npcmenu/clickpick.cfg ] || return 0
  grep -a -m 1 "^[[:space:]]*$1[[:space:]]*=" data/npcmenu/clickpick.cfg | cut -d= -f2- | sed 's/#.*//' | tr -d '\r \t'
}
cp_switch() {
  case "${CLICKPICK:-}" in 1) return 0;; 0) return 1;; esac
  [ "$(cp_cfg on)" = 1 ] || return 1
  local L; L=$(cp_cfg ids)
  [ "$L" = "*" ] && return 0
  case ",$L," in *",$1,"*) return 0;; esac
  return 1
}
cp_init() {
  CP_INIT=off
  local C
  declare -F nh_hand >/dev/null || . ./navhome.sh || { cp_say "off: navhome.sh missing"; return 1; }
  nh_hand "$CLICKPICK_EXE" || { cp_say "off: $NH_WHY"; return 1; }
  CP_B=$NH_B
  case "$CP_B;" in *"navchar:$NH_HASH;"*) ;; *) cp_say "off: h.sh B= does not name the character of config.json"; return 1;; esac
  if ! type bw_guard >/dev/null 2>&1; then
    . hand_1126/bw_guard.sh 2>/dev/null || { cp_say "off: hand_1126/bw_guard.sh missing"; return 1; }
  fi
  CP_PY=${CLICKPICK_PY:-python}
  CP_LOGDIR=${CLICKPICK_LOGDIR:-$NH_MIXED/logs/nav2}
  CP_X=$NH_X; CP_LOGD=${CLICKPICK_EXE_LOGD:-../logs/nav2}
  # every interact2 of the pick: no ESC (the executor closes windows by clicks on the close button only)
  CP_P="$NH_P;navset:iacloseesc:0"
  # fix1: the executor's fullshot step takes ONE ':'-field as its file; the shot is passed as a bare name, written
  # into the executor's log folder CP_LOGD; clickpick.py reads it from CP_LOGDIR. Both must be the same folder.
  cp_samedir || return 1
  C=$("$CP_PY" -B hand_1126/clickpick.py check 2>&1 | grep -a -m 1 '^CPCHECK')
  case "$C" in *" ok=1 "*) ;; *) cp_say "off: ${C:-no answer from hand_1126/clickpick.py check}"; return 1;; esac
  CP_INIT=ok
  return 0
}
cp_samedir() {
  local D1 D2
  D1=$(cd "$CP_LOGDIR" 2>/dev/null && pwd -P | tr 'A-Z' 'a-z')
  D2=$(cd "$CP_LOGD" 2>/dev/null && pwd -P | tr 'A-Z' 'a-z')
  if [ -z "$D1" ] || [ -z "$D2" ] || [ "$D1" != "$D2" ]; then
    cp_say "off: CLICKPICK_LOGDIR ($CP_LOGDIR) and CLICKPICK_EXE_LOGD ($CP_LOGD) are not the same existing folder: the executor writes the shot into the second, clickpick.py reads it from the first"
    return 1
  fi
  return 0
}
clickpick_on() { cp_switch "$1" || return 1; [ -z "$CP_INIT" ] && cp_init; [ "$CP_INIT" = ok ]; }

# cp_ro <steps> <file>: a read-only executor call (navchar / hud / wait / fullshot: no driver lock, nothing sent);
# 0 = it printed a hud line
cp_ro() { "$CP_X" $CP_LOGD "navchar:$NH_HASH;$1" < /dev/null > "$2" 2>&1; grep -a -q "hud result=ok" "$2"; }
# cp_read <tag>: one read-only hud into $CP_RAW.<tag>; on success it is the newest hud (CP_HUDF / CP_HUDT)
cp_read() { cp_ro "hud" "$CP_RAW.$1" || return 1; CP_HUDF=$CP_RAW.$1; CP_HUDT=$(cp_ms); return 0; }
# cp_send <steps> <file> <head>: a sending executor call after the stop files and bw_guard; 0 ran | 3 | 8 | 2 the
# executor did not run (no head: the driver lock is busy; nothing was sent)
cp_send() {
  local SF
  if SF=$(cp_stopf); then cp_say "stop file $SF present, nothing sent"; return 3; fi
  # (callers_x25, 2026-11-27) executor round 25: while its latch file exists (a step without fresh frames) nothing is
  # sent, the left clicks (blclick, which the latch does not cover) included; a step of this call that ended blindgap
  # (or was refused by the latch) ends the pick too. Code 3 here = "stop at once" for every caller below;
  # clickpick_talk turns it into code 4 with CP_WHY=blindgap (CP_BLIND=1).
  if [ -f "$CP_LOGD/nav_blind.flag" ]; then CP_BLIND=1; cp_say "the latch file nav_blind.flag is there: nothing sent"; return 3; fi
  bw_guard || return 8
  "$CP_X" $CP_LOGD "$1" < /dev/null > "$2" 2>&1
  if grep -a -q "result=blindgap" "$2"; then CP_BLIND=1; cp_say "a step ended blindgap: nothing more sent"; return 3; fi
  grep -a -q "$3" "$2" || return 2
  return 0
}
cp_field() { echo "$2" | grep -a -o " $1=[^ ]*" | head -n 1 | cut -d= -f2-; }
cp_py() { "$CP_PY" -B hand_1126/clickpick.py "$@" < /dev/null 2>&1; }
# cp_judge <hud file> <ref|-> -> CPJ (the CPJUDGE line); returns its code (0 / 1 / 4)
cp_judge() {
  CPJ=$(cp_py judge --hud "$1" --id "$CP_ID" --x "$CP_NX" --y "$CP_NY" --ref "$2" --max-yd "${CLICKPICK_MAX_YD:-4.5}" | grep -a -m 1 '^CPJUDGE')
  case "$CPJ" in "CPJUDGE code=0 "*) return 0;; "CPJUDGE code=1 "*) return 1;; esac
  return 4
}
# cp_fresh <hud file> -> CP_FR (the CPFRESH line) and the state word in CP_FRS
cp_fresh() { CP_FR=$(cp_py fresh --hud "$1" --ref "${2:-$CP_REF}" | grep -a -m 1 '^CPFRESH'); CP_FRS=$(cp_field state "$CP_FR"); }
cp_turngap() {
  local now el
  now=$(date +%s%N 2>/dev/null); case "$now" in *N|'') sleep 0.6; return 0;; esac
  el=$(( (now - CP_LASTTURN) / 1000000 ))
  [ $CP_LASTTURN -gt 0 ] && [ $el -lt 600 ] && sleep "0.$(printf '%03d' $((600 - el)))"
  return 0
}
cp_turn() {
  local rc
  cp_turngap
  cp_send "$CP_B;face2:$1:3;hud" "$2" "hud result=ok"; rc=$?
  CP_LASTTURN=$(date +%s%N 2>/dev/null); case "$CP_LASTTURN" in *N|'') CP_LASTTURN=0;; esac
  [ $rc -eq 0 ] && { CP_HUDF=$2; CP_HUDT=$(cp_ms); }
  return $rc
}
cp_keep() {
  case "${CLICKPICK_SHOT_KEEP:-}" in 1) return 0;; 0) rm -f "$1"; return 0;; esac
  [ "$2" = 1 ] || rm -f "$1"
}
cp_moved() { awk -v a="$1" -v b="$2" 'BEGIN{split(a,p,",");split(b,q,",");dx=(p[1]-q[1])*17.7;dy=(p[2]-q[2])*11.8;exit !(sqrt(dx*dx+dy*dy)>0.3)}'; }
cp_learn() { case ";$CP_LEARNED;" in *";$1;"*) ;; *) [ -n "$1" ] && [ "$1" != 0 ] && [ "$1" != "$CP_ID" ] && CP_LEARNED="$CP_LEARNED${CP_LEARNED:+;}$1";; esac; }

# cp_cwait: the combat wait (read-only, nothing sent): 0 = the newest read is out of combat (CP_HUDF) | 1 = still in
# combat after about 8 s, or the 2 waits of this pick are used | 4 = a safety word in a read (CP_WHY)
cp_cwait() {
  local k=0 T0 F
  if [ $CP_CWAITS -ge 2 ]; then cp_say "combat: the 2 waits of this pick are used"; return 1; fi
  CP_CWAITS=$((CP_CWAITS + 1)); T0=$(cp_ms)
  while [ $k -lt 4 ]; do
    k=$((k + 1)); F=$CP_RAW.cw${CP_CWAITS}_$k
    cp_ro "hud;wait:1000;hud;wait:1000;hud" "$F" || continue
    CP_HUDF=$F; CP_HUDT=$(cp_ms)
    cp_fresh "$F"
    # the combat bit itself decides (a window may be open at the same time: state=window then)
    if [ "$CP_FRS" = stop ]; then CP_WHY=$(cp_field why "$CP_FR"); cp_say "combat wait $CP_CWAITS: stop why=$CP_WHY"; return 4; fi
    if [ "$(cp_field combat "$CP_FR")" != 1 ] && [ "$CP_FRS" != nohud ]; then
      cp_say "combat wait $CP_CWAITS: clear after $(( ($(cp_ms) - T0) / 1000 )) s (state=$CP_FRS)"; return 0
    fi
  done
  cp_say "combat wait $CP_CWAITS: still in combat after $(( ($(cp_ms) - T0) / 1000 )) s"
  return 1
}

# cp_tclear: round 3 C1, called with CP_HUDF = a read-only hud that just passed the judge (at most 400 ms old).
# CP_TCL: none (nothing sent: switch off, target 0 / the wanted NPC, budget used, the decision said no) | sent (ONE
# Escape was sent; CP_HUDF / CP_HUDT = the hud of that call, which the caller judges again before the click).
# Returns 0 go on | 3 stop file / latch | 4 safety (CP_WHY: game_menu, menu_unknown_after_esc, nohud_after_esc) | 8
cp_tclear() {
  local V A T F PNG RC V2 M T2 MAXE
  CP_TCL=none
  [ "${CLICKPICK_CLEAR_TARGET:-1}" = 0 ] && return 0
  V=$(cp_py tclear --hud "$CP_HUDF" --id "$CP_ID" --x "$CP_NX" --y "$CP_NY" --ref "$CP_REF" --max-yd "${CLICKPICK_MAX_YD:-4.5}" | grep -a -m 1 '^CPTCLEAR')
  A=$(cp_field act "$V"); T=$(cp_field target "$V")
  if [ "$A" != esc ]; then
    case "$T" in ''|0|-|"$CP_ID") ;; *) cp_say "target $T before the click: no Escape (why=$(cp_field why "$V"))";; esac
    return 0
  fi
  MAXE=${CLICKPICK_ESC_MAX:-3}; case "$MAXE" in [0-3]) ;; *) MAXE=3;; esac
  if [ $CP_ESCS -ge $MAXE ]; then cp_say "target $T before the click: the $MAXE Escape press(es) of this pick are used, no press"; return 0; fi
  CP_ESCS=$((CP_ESCS + 1)); CP_NCALL=$((CP_NCALL + 1))
  F=$CP_RAW.e$CP_ESCS; PNG=${CP_RAW##*/}_e$CP_ESCS.png
  cp_say "target $T (another unit) before the click: one Escape ($CP_ESCS of at most $MAXE; no window, no edit box)"
  cp_send "$CP_B;key:ESC:60;wait:300;fullshot:$PNG;hud" "$F" "hud result=ok"; RC=$?
  case $RC in
    3) CP_WHY=stopfile; return 3;;
    8) CP_WHY=barwatch; return 8;;
    2) CP_WHY=nohud_after_esc; cp_say "no hud after the Escape call (the key may have gone out): stop, nothing more sent"; return 4;;
  esac
  CP_TCL=sent; CP_HUDF=$F; CP_HUDT=$(cp_ms)
  V2=$(cp_py tclear --hud "$F" --id "$CP_ID" --x "$CP_NX" --y "$CP_NY" --ref "$CP_REF" --max-yd "${CLICKPICK_MAX_YD:-4.5}" --shot "$CP_LOGDIR/$PNG" | grep -a -m 1 '^CPTCLEAR')
  M=$(cp_field menu "$V2"); T2=$(cp_field target "$V2")
  case "$M" in
    1) cp_keep "$CP_LOGDIR/$PNG" 1; CP_WHY=game_menu
       cp_say "the game menu is open after the Escape (shot $CP_LOGDIR/$PNG kept): stop, nothing more sent"; return 4;;
    0) ;;
    *) cp_keep "$CP_LOGDIR/$PNG" 1; CP_WHY=menu_unknown_after_esc
       cp_say "the shot after the Escape cannot be read for the game menu ($CP_LOGDIR/$PNG): stop, nothing more sent"; return 4;;
  esac
  cp_keep "$CP_LOGDIR/$PNG" 0
  if [ "$T2" = 0 ]; then cp_say "target cleared by the Escape (target=0)"
  else cp_say "target still ${T2:-unknown} after the Escape: no second press for this click, the click goes on"; fi
  return 0
}

# cp_final <why> <code>: the end of a pick that did not reach (critique / plan 6): one fresh read-only hud (one more
# try when it fails). A window makes the code 6, a move 4; no readable hud in two tries makes it 4 (nohud_final:
# code 1 = the way back is only given after a fresh read showed no window and no move; review note). CP_INCOMBAT=1
# when that read still shows the combat bit (review F3: the callers then run no old lines). CP_FOREIGN = another NPC
# as hard target. Returns the code.
cp_final() {
  local why=$1 code=${2:-1} ok=0
  CP_WHY=$why
  if cp_read fin; then ok=1; elif cp_read fin2; then ok=1; fi
  if [ $ok = 1 ]; then
    cp_fresh "$CP_HUDF"
    case "$CP_FRS" in
      window) CP_WIN="$(cp_field win_npc "$CP_FR") $(cp_field itype "$CP_FR")"; CP_WHY=window_open_$why; code=6;;
      stop) CP_WHY=$(cp_field why "$CP_FR"); code=4;;
      clean|combat) ;;
      *) CP_WHY=nohud_final; code=4;;
    esac
    [ "$(cp_field combat "$CP_FR")" = 1 ] && CP_INCOMBAT=1
    local t; t=$(cp_field target "$CP_FR")
    case "$t" in ''|0|None|"$CP_ID") ;; *) CP_FOREIGN=$t;; esac
  else
    CP_WHY=nohud_final; code=4
    cp_say "end: no fresh hud in two reads (code 4, no way back; the pick wanted to end why=$why)"
  fi
  cp_say "end code=$code why=$CP_WHY clicks=$CP_CLICKS closes=$CP_WCLOSES combat_waits=$CP_CWAITS foreign_target=${CP_FOREIGN:--}"
  return $code
}

# cp_close <own|foreign> <win npc> <itype>: close a window with the executor's own close; sets CP_ACT
#   next     the window is gone (closed, or it was gone already) and a fresh read is clean: go on
#   reached  the wanted NPC's own window was closed (CP_LINE set)
#   talk     the own window was gone without proof in the close line: the hard-target talk follows
#   end      CP_RC = 3 / 4 / 5 / 6 / 8 (nothing more sent)
cp_close() {
  local kind=$1 wn=$2 it=$3 try=0 RC V W HEAD F
  CP_ACT=end; CP_RC=6
  while [ $try -lt 2 ]; do
    try=$((try + 1)); CP_NCALL=$((CP_NCALL + 1))
    # a read-only hud right before the close (critique S2): a window that is gone needs no call at all
    CP_FR=""
    # review note: no readable hud right before the close = nothing is sent (code 4)
    if ! cp_read "x${CP_NCALL}r"; then
      CP_WHY=nohud_before_close; CP_RC=4; cp_say "close win_npc=$wn kind=$kind: no hud before the close, nothing sent"; return 0
    fi
    {
      cp_fresh "$CP_HUDF"
      # M1: in combat interact2 closes nothing (its life gate ends it first) and no key may be pressed: wait first
      if [ "$CP_FRS" = window ] && [ "$(cp_field combat "$CP_FR")" = 1 ]; then
        if [ $try -eq 1 ]; then cp_cwait; RC=$?; [ $RC -eq 4 ] && { CP_RC=4; return 0; }; [ $RC -eq 0 ] && continue; fi
        CP_WHY=window_open_combat; CP_WIN="$wn $it"; [ "$kind" = own ] && CP_RC=5 || CP_RC=6
        cp_say "close win_npc=$wn kind=$kind: combat does not end, the window stays open"; return 0
      fi
      case "$CP_FRS" in
        clean|combat) cp_say "close win_npc=$wn kind=$kind: already gone, nothing sent"; CP_ACT=next; [ "$kind" = own ] && CP_ACT=talk; return 0;;
        stop) CP_WHY=$(cp_field why "$CP_FR"); CP_RC=4; return 0;;
        nohud|'') CP_WHY=nohud_before_close; CP_RC=4; cp_say "close win_npc=$wn kind=$kind: no hud before the close, nothing sent"; return 0;;
        window) local wn2; wn2=$(cp_field win_npc "$CP_FR")
                if [ "$wn2" = "$CP_ID" ]; then kind=own; elif [ "$kind" = own ] && [ -n "$wn2" ] && [ "$wn2" != 0 ]; then kind=foreign; fi
                [ -n "$wn2" ] && [ "$wn2" != 0 ] && wn=$wn2;;
      esac
    }
    HEAD=$(cp_field heading "$CP_FR"); case "$HEAD" in ''|-) HEAD=${CP_REF##*,};; esac
    F=$CP_RAW.x$CP_NCALL
    cp_send "$CP_P;interact2:$CP_ID:$CP_NX:$CP_NY:close:0:0:$HEAD" "$F" "interact2 result="; RC=$?
    case $RC in
      3) CP_WHY=stopfile; CP_RC=3; return 0;;
      8) CP_WHY=barwatch; CP_RC=8; return 0;;
      2) CP_WHY=close_noexec; CP_WIN="$wn $it"; [ "$kind" = own ] && CP_RC=5 || CP_RC=6
         cp_say "close win_npc=$wn kind=$kind: not sent (driver lock busy), the window stays open"; return 0;;
    esac
    V=$(cp_py closev --out "$F" --id "$CP_ID" --kind "$kind" | grep -a -m 1 '^CPCLOSE')
    W=$(cp_field word "$V")
    cp_say "close win_npc=$wn kind=$kind word=$W closed=$(cp_field closed "$V") close_how=$(cp_field close_how "$V") close_tries=$(cp_field close_tries "$V") close_esc=$(cp_field close_esc "$V") win0_closed=$(cp_field win0_closed "$V") win0_close_how=$(cp_field win0_close_how "$V")"
    case "$W" in
      combat) if [ $try -eq 1 ]; then cp_cwait; RC=$?; [ $RC -eq 4 ] && { CP_RC=4; return 0; }; [ $RC -eq 0 ] && continue; fi
              CP_WHY=window_open_combat; CP_WIN="$wn $it"; [ "$kind" = own ] && CP_RC=5 || CP_RC=6; return 0;;
      chatfocus) CP_WHY=editbox; CP_RC=4; return 0;;
      foreign|noresult) CP_WHY=close_${W}; CP_WIN="$wn $it"; [ "$kind" = own ] && CP_RC=5 || CP_RC=6;;
      stuck_own) CP_LINE="$(echo "$V" | sed -n 's/^CPCLOSE .* line=//p') src=clickpick clicks=$CP_CLICKS via=click_window"
                 CP_WHY=own_window_not_closed; CP_WIN="$CP_ID $it"; CP_RC=5; return 0;;
      stuck) CP_WHY=window_not_closed; CP_WIN="$wn $it"; CP_RC=6; return 0;;
    esac
    # S1: a fresh read-only hud decides (no window, same position and heading)
    if ! cp_read "x${CP_NCALL}f"; then CP_WHY=nohud_after_close; CP_RC=4; return 0; fi
    cp_fresh "$CP_HUDF"
    case "$CP_FRS" in
      stop) CP_WHY=$(cp_field why "$CP_FR"); CP_RC=4; return 0;;
      window) CP_WIN="$(cp_field win_npc "$CP_FR") $(cp_field itype "$CP_FR")"
              if [ "$W" = reached ] || [ "$W" = silent_hk ]; then
                CP_LINE="$(echo "$V" | sed -n 's/^CPCLOSE .* line=//p') src=clickpick clicks=$CP_CLICKS via=click_window"
                CP_WHY=own_window_still_shown; CP_RC=5
              else CP_WHY=window_still_shown; CP_RC=6; fi
              return 0;;
    esac
    case "$W" in
      reached|silent_hk) CP_LINE="$(echo "$V" | sed -n 's/^CPCLOSE .* line=//p') src=clickpick clicks=$CP_CLICKS via=click_window"; CP_ACT=reached;;
      closed|gone) CP_ACT=next;;
      notwin) CP_ACT=talk;;
      *) CP_ACT=next; [ "$kind" = own ] && CP_ACT=talk;;   # foreign / noresult, and the fresh read shows no window
    esac
    CP_RC=0; return 0
  done
  return 0
}

# cp_window <win npc> <itype> <label key|-> <src> [defer]: a window seen after a click (or before one); sets CP_ACT /
# CP_RC. Round 3: after another NPC's window is closed, CLR_DUE=1 (cp_talk_body's local: the next click is preceded by
# the C1 target clear); "defer" (C2: the first foreign window from this label) neither marks the label nor learns the
# NPC, the caller clicks the same point once more
cp_window() {
  local wn=$1 it=$2 key=$3 src=$4 defer=${5:-}
  if [ "$wn" = "$CP_ID" ]; then
    cp_say "window of the wanted NPC ($src): close it, that is the talk"
    cp_close own "$wn" "$it"
    [ "$CP_ACT" = end ] && cp_say "end code=$CP_RC why=$CP_WHY window=${CP_WIN:--} clicks=$CP_CLICKS closes=$CP_WCLOSES combat_waits=$CP_CWAITS"
    return 0
  fi
  CP_WCLOSES=$((CP_WCLOSES + 1))
  cp_say "window of the NPC numbered ${wn:-0} ($src, itype $it): close $CP_WCLOSES of at most 3"
  cp_close foreign "$wn" "$it"
  [ "$CP_ACT" = end ] && { cp_say "end code=$CP_RC why=$CP_WHY window=${CP_WIN:--} clicks=$CP_CLICKS closes=$CP_WCLOSES combat_waits=$CP_CWAITS"; return 0; }
  [ "$CP_ACT" = reached ] && return 0
  CLR_DUE=1
  if [ "$defer" = defer ] && [ $CP_WCLOSES -le 2 ]; then
    cp_say "label $key kept for one more click at the same point (round 3 C2; NPC ${wn:-0} not learned yet)"
  else
    cp_learn "$wn"
    [ "$key" != "-" ] && [ -n "$key" ] && MARKED="$MARKED${MARKED:+;}$key"
  fi
  if [ $CP_WCLOSES -gt 2 ]; then CP_ACT=end; cp_final too_many_windows 1; CP_RC=$?; fi
  return 0
}

clickpick_talk() {
  local rc
  CP_BLIND=""
  cp_talk_body "$@"; rc=$?
  # (callers_x25) a blindgap (cp_send): a safety stop, nothing more sent; the callers end "why=blindgap"
  if [ -n "$CP_BLIND" ]; then CP_WHY=blindgap; cp_say "end code=4 why=blindgap (look at the character, then delete logs/nav2/nav_blind.flag)"; return 4; fi
  # review F2: a code 5 always carries a well-formed own-window line (some paths leave the window open before any
  # interact2 line of the wanted NPC exists: combat that does not end, a close not sent)
  if [ $rc -eq 5 ]; then
    case "$CP_LINE" in
      result=*) ;;
      *) CP_LINE="result=window npc=$CP_ID how=click closed=0 src=clickpick clicks=$CP_CLICKS via=click_window why=${CP_WHY:-stuck}";;
    esac
  fi
  # owner rule 2 (critique N4): the caller's next turn (the way back) comes at least 0.6 s after the pick's last turn
  cp_turngap
  return $rc
}

cp_talk_body() {
  local ID=$1 X=$2 Y=$3 SHN SHOT ST K RC CPH N MAXC PNG L MARKED="" USED="" PICKED=0 PLAN FACES PF KIND FACE
  local CLK V T0 TURNS=0 IAS=0 IP ACT IV VER RPOS P0 KEY n CL WN IT VV NOW G SF KEY0 SAVE SVER TCOMBAT=0 TWIN=0
  # round 3: CLR_DUE = the C1 target clear is due before the next click (the first click; after a foreign window);
  # RETRIED = labels already clicked a second time after a foreign window (C2); PTA / PI = the phase's points
  local CLR_DUE=1 RETRIED="" RETRY THR PI
  local -a PTA
  CP_ID=$ID; CP_LINE=""; CP_WHY=""; CP_CLICKS=0; CP_NX=$X; CP_NY=$Y; CP_WIN=""; CP_FOREIGN=""
  CP_CWAITS=0; CP_WCLOSES=0; CP_NCALL=0; CP_LEARNED=""; CP_HUDT=0; CP_INCOMBAT=0; CP_ESCS=0; CP_TCL=""
  case "$ID" in ''|*[!0-9]*) CP_WHY=usage; return 1;; esac
  if [ "$CP_INIT" != ok ]; then cp_init || { CP_WHY=off; return 1; }; fi
  MAXC=$("$CP_PY" -B -c "import sys;sys.path.insert(0,'hand_1126');import clickpick_core as c;print(c.clamp_budget(sys.argv[1]))" "${CLICKPICK_MAX:-8}" 2>/dev/null)
  case "$MAXC" in ''|*[!0-9]*) MAXC=8;; esac
  ST=$(date +%m%d_%H%M%S); SHN=clickpick_${ID}_$ST; CP_RAW=$CP_LOGDIR/$SHN
  if SF=$(cp_stopf); then cp_say "stop file $SF present, nothing sent"; CP_WHY=stopfile; return 3; fi
  # 1. the first hud (read-only) and the judge; "moving" may be the end of a walk: one more read after 0.6 s;
  #    combat: the read-only wait first (nothing has been sent yet)
  cp_read h0 || { cp_say "refused why=nohud (nothing sent)"; CP_WHY=nohud; return 1; }
  cp_judge "$CP_HUDF" -; RC=$?
  case "$CPJ" in *" why=moving "*|*" why=flags_moving "*)
    sleep 0.6; cp_read h0b || { CP_WHY=nohud; return 1; }; cp_judge "$CP_HUDF" -; RC=$?;; esac
  if [ $RC -ne 0 ] && [ "$(cp_field why "$CPJ")" = combat ]; then
    cp_cwait; RC=$?
    case $RC in 4) return 4;; 1) cp_final combat 1; return $?;; esac
    cp_judge "$CP_HUDF" -; RC=$?
  fi
  P0=$(cp_field xy "$CPJ"); CP_REF="$P0,$(cp_field heading "$CPJ")"
  if [ $RC -ne 0 ] && [ "$(cp_field why "$CPJ")" = window ]; then
    # a window open before the first click (the look, the approach, or the owner): the wanted NPC's = the talk;
    # another's is closed like any other (it counts in the window budget)
    cp_window "$(cp_field win_npc "$CPJ")" "$(cp_field itype "$CPJ")" - start
    case "$CP_ACT" in
      reached) return 0;;
      end) return $CP_RC;;
      talk) PICKED=1;;
    esac
    cp_judge "$CP_HUDF" -; RC=$?
    P0=$(cp_field xy "$CPJ"); CP_REF="$P0,$(cp_field heading "$CPJ")"
    if [ $RC -ne 0 ] && [ "$(cp_field why "$CPJ")" = window ] && [ $PICKED = 0 ]; then
      CP_WIN="$(cp_field win_npc "$CPJ") $(cp_field itype "$CPJ")"; CP_WHY=window_open_start; cp_say "a second window at the start: nothing more sent"; return 6
    fi
  fi
  if [ $RC -ne 0 ] && [ $PICKED = 0 ]; then
    CP_WHY=$(cp_field why "$CPJ"); cp_say "refused why=${CP_WHY:-unknown} (nothing sent) ${CPJ#CPJUDGE }"
    [ $RC -eq 4 ] && return 4; return 1
  fi
  PLAN=$(cp_py plan --hud "$CP_HUDF" --id "$ID" --x "$X" --y "$Y" | grep -a -m 1 '^CPPLAN')
  FACES=$(cp_field faces "$PLAN" | tr ',' ' ')
  case "$FACES" in ''|-) FACES="B:$(cp_field bearing "$CPJ")";; esac
  cp_say "start xy=$P0 heading=$(cp_field heading "$CPJ") bearing=$(cp_field bearing "$CPJ") dist=$(cp_field dist "$CPJ") target=$(cp_field target "$CPJ") soft=$(cp_field soft "$CPJ") max_clicks=$MAXC ${PLAN#CPPLAN }"
  if [ "$(cp_field target "$CPJ")" = "$ID" ]; then PICKED=1; cp_say "already the hard target: no click"; fi
  # 2. the phases
  K=0
  for PF in $FACES; do
    [ $PICKED = 1 ] && break
    [ $CP_CLICKS -ge $MAXC ] && break
    KIND=${PF%%:*}; FACE=$(awk -v f="${PF#*:}" 'BEGIN{printf "%.0f", f}')
    MARKED=""; USED=""
    cp_turn "$FACE" "$CP_RAW.t$K"; RC=$?
    case $RC in 3) CP_WHY=stopfile; return 3;; 8) CP_WHY=barwatch; return 8;; 2) cp_say "turn not sent (driver lock busy)"; cp_final noexec 1; return $?;; esac
    cp_judge "$CP_RAW.t$K" -; RC=$?
    if [ $RC -ne 0 ]; then
      CP_WHY=$(cp_field why "$CPJ")
      case "$CP_WHY" in
        combat) cp_cwait; RC=$?; case $RC in 4) return 4;; 1) cp_final combat 1; return $?;; esac
                cp_judge "$CP_HUDF" -; RC=$?;;
        window) cp_window "$(cp_field win_npc "$CPJ")" "$(cp_field itype "$CPJ")" - turn
                case "$CP_ACT" in reached) return 0;; end) return $CP_RC;; talk) PICKED=1; break;; esac
                cp_judge "$CP_HUDF" -; RC=$?;;
      esac
      if [ $RC -ne 0 ]; then CP_WHY=$(cp_field why "$CPJ"); cp_say "phase $K stopped after the turn why=$CP_WHY"; [ $RC -eq 4 ] && return 4; cp_final "$CP_WHY" 1; return $?; fi
    fi
    RPOS=$(cp_field xy "$CPJ")
    if cp_moved "$RPOS" "$P0"; then CP_WHY=moved; cp_say "phase $K: the character moved during the turn (xy=$RPOS, start $P0): stop"; return 4; fi
    CP_REF="$RPOS,$(cp_field heading "$CPJ")"
    SHOT=${SHN}_$K.png; PNG=$CP_LOGDIR/$SHOT
    if ! cp_ro "fullshot:$SHOT;hud" "$CP_RAW.s$K"; then cp_say "phase $K: no shot / hud (shot=$PNG)"; K=$((K+1)); continue; fi
    CP_HUDF=$CP_RAW.s$K; CP_HUDT=$(cp_ms)
    cp_judge "$CP_HUDF" "$CP_REF"; RC=$?
    if [ $RC -ne 0 ]; then CP_WHY=$(cp_field why "$CPJ"); cp_say "phase $K stopped at the shot why=$CP_WHY"; cp_keep "$PNG" 0; [ $RC -eq 4 ] && return 4; cp_final "$CP_WHY" 1; return $?; fi
    N=$((MAXC - CP_CLICKS)); [ $N -gt 4 ] && N=4
    CPH=$(cp_py phase --shot "$PNG" --hud "$CP_HUDF" --id "$ID" --x "$X" --y "$Y" --phase $K --kind "$KIND" --budget $N \
          --marked "$MARKED" --used "$USED" --learned "$CP_LEARNED")
    L=$(printf '%s\n' "$CPH" | grep -a -m 1 '^CPPHASE')
    case "$L" in
      *" why=noshot "*) cp_say "phase $K face=$FACE ${L#CPPHASE } shot=$PNG exists=$([ -f "$PNG" ] && echo 1 || echo 0)";;
      *) cp_say "phase $K face=$FACE ${L#CPPHASE }";;
    esac
    case "$L" in
      *" why=ui_frame "*) cp_keep "$PNG" 1; cp_say "an interface frame in the click band: no click at all (shot kept)"; cp_final ui_frame 1; return $?;;
      # clickpick4b: a cut is active and no name label point is left above it; no blind ladder click (keep the shot)
      *" why=ui_cut_nolabel "*) cp_keep "$PNG" 1; cp_say "phase $K: bottom interface seen and no name label point above it: no blind click (shot kept)"; K=$((K+1)); continue;;
      # clickpick4: the bottom interface ends the band (ui_cut); a phase whose every point lay below it keeps its shot
      *" ok=1 "*" points=0 "*" ui_dropped="[1-9]*) cp_keep "$PNG" 1; cp_say "phase $K: every point lay on or under the bottom interface (shot kept)"; K=$((K+1)); continue;;
      *" ok=1 "*) ;;
      *) cp_keep "$PNG" 0; K=$((K+1)); continue;;
    esac
    CLK=0
    # round 3: the points in an array (C2 clicks the same point once more by stepping PI back)
    PTA=()
    while IFS= read -r CL; do
      case "$CL" in CPPT\ *) PTA+=("$CL");; esac
    done <<EOF
$(printf '%s\n' "$CPH" | grep -a '^CPPT ')
EOF
    PI=0
    while [ $PI -lt ${#PTA[@]} ]; do
      CL=${PTA[$PI]}; PI=$((PI + 1))
      [ $CP_CLICKS -ge $MAXC ] && break
      set -- $CL
      KEY=$7
      case ";$MARKED;" in *";$KEY;"*) [ "$KEY" != "-" ] && continue;; esac
      if SF=$(cp_stopf); then cp_say "stop file $SF present before click $((CP_CLICKS+1)), nothing sent"; cp_keep "$PNG" $CLK; CP_WHY=stopfile; return 3; fi
      # S3: a fresh read before the click when the newest hud is older than 1.5 s (round 3: 400 ms while the target
      # clear is due); a window there is handled first. One pass more than round 2: the hud of a C1 Escape call is
      # judged again by this loop before the click.
      G=0
      while [ $G -lt 4 ]; do
        G=$((G + 1))
        NOW=$(cp_ms); THR=1500; [ $CLR_DUE = 1 ] && [ "${CLICKPICK_CLEAR_TARGET:-1}" != 0 ] && THR=400
        if [ $((NOW - CP_HUDT)) -gt $THR ]; then CP_NCALL=$((CP_NCALL + 1)); cp_read "p$CP_NCALL" || { cp_keep "$PNG" $CLK; cp_final nohud 1; return $?; }; fi
        cp_judge "$CP_HUDF" "$CP_REF"; RC=$?
        if [ $RC -eq 0 ]; then
          [ $CLR_DUE = 1 ] || break
          # C1: at most one Escape per click, on this clean hud (no window, no edit box, life / control clean)
          CLR_DUE=0
          cp_tclear; RC=$?
          case $RC in
            3) cp_keep "$PNG" $CLK; return 3;;
            4) cp_keep "$PNG" 1; return 4;;
            8) cp_keep "$PNG" $CLK; return 8;;
          esac
          # an Escape went out: its hud must pass the judge in the next pass (RC=1 = no click if no pass is left)
          if [ "$CP_TCL" = sent ]; then RC=1; continue; fi
          RC=0
          break
        fi
        CP_WHY=$(cp_field why "$CPJ")
        case "$CP_WHY" in
          combat) cp_cwait; RC=$?; case $RC in 4) cp_keep "$PNG" $CLK; return 4;; 1) cp_keep "$PNG" $CLK; cp_final combat 1; return $?;; esac;;
          window) cp_window "$(cp_field win_npc "$CPJ")" "$(cp_field itype "$CPJ")" - before_click
                  case "$CP_ACT" in reached) cp_keep "$PNG" 1; return 0;; end) cp_keep "$PNG" 1; return $CP_RC;; talk) PICKED=1; break 2;; esac;;
          *) cp_say "no click: why=$CP_WHY"; cp_keep "$PNG" $CLK; [ $RC -eq 4 ] && return 4; cp_final "$CP_WHY" 1; return $?;;
        esac
        RC=1
      done
      if [ $RC -ne 0 ]; then cp_keep "$PNG" $CLK; cp_final prejudge_loop 1; return $?; fi
      n=$((CP_CLICKS+1))
      cp_send "$CP_B;hud;blclick:$4:$5;wait:${CLICKPICK_WAIT_MS:-350};hud;wait:400;hud" "$CP_RAW.c$n" "hud result=ok"; RC=$?
      case $RC in
        3) cp_keep "$PNG" $CLK; CP_WHY=stopfile; return 3;;
        8) cp_keep "$PNG" $CLK; CP_WHY=barwatch; return 8;;
        2) cp_say "click $n not sent (driver lock busy)"; cp_keep "$PNG" $CLK; cp_final noexec 1; return $?;;
      esac
      CP_CLICKS=$n; CLK=1; CP_HUDF=$CP_RAW.c$n; CP_HUDT=$(cp_ms)
      V=$(cp_py after --out "$CP_RAW.c$n" --id "$ID" --ref "$CP_REF" | grep -a -m 1 '^CPAFTER')
      case "$V" in *" verdict=window_wait "*)
        # M3: a window whose npc is still 0 in the last read: one more read-only hud 450 ms later decides
        cp_ro "wait:450;hud" "$CP_RAW.c${n}w" && { CP_HUDF=$CP_RAW.c${n}w; CP_HUDT=$(cp_ms); }
        V=$(cp_py after --out "$CP_RAW.c$n" --more "$CP_RAW.c${n}w" --id "$ID" --ref "$CP_REF" | grep -a -m 1 '^CPAFTER')
        case "$V" in *" verdict=window_wait "*) V=$(echo "$V" | sed 's/ verdict=window_wait / verdict=window_unknown /');; esac;;
      esac
      cp_say "click $n px=$2,$3 ($6) -> ${V#CPAFTER }"
      VV=$(cp_field verdict "$V"); WN=$(cp_field win_npc "$V"); IT=$(cp_field itype "$V")
      # a window first seen in the leading hud was not opened by this click: its label is not marked
      case "$V" in *" why=lead_window"*) KEY0=-;; *) KEY0=$KEY;; esac
      case "$VV" in
        picked) PICKED=1; break;;
        other) [ "$KEY" != "-" ] && MARKED="$MARKED${MARKED:+;}$KEY"; cp_learn "$(cp_field target "$V")";;
        none) ;;
        window_own|window_other|window_unknown)
          # round 3 C2: the first foreign window from a label (this click opened it) -> the same point once more
          RETRY=0
          if [ "$VV" = window_other ] && [ "$KEY0" != "-" ] && [ -n "$KEY0" ] && [ "${CLICKPICK_CLEAR_TARGET:-1}" != 0 ]; then
            case ";$RETRIED;" in *";$KEY0;"*) ;; *) RETRY=1;; esac
          fi
          if [ $RETRY = 1 ]; then cp_window "$WN" "$IT" "$KEY0" "click $n" defer; else cp_window "$WN" "$IT" "$KEY0" "click $n"; fi
          case "$CP_ACT" in reached) cp_keep "$PNG" 1; return 0;; end) cp_keep "$PNG" 1; return $CP_RC;; talk) PICKED=1; break;; esac
          if [ $RETRY = 1 ]; then RETRIED="$RETRIED${RETRIED:+;}$KEY0"; PI=$((PI - 1)); fi;;
        combat)
          cp_cwait; RC=$?
          case $RC in 4) cp_keep "$PNG" 1; return 4;; 1) cp_keep "$PNG" 1; cp_final combat 1; return $?;; esac
          # out of combat: the clear read decides what the click did
          cp_fresh "$CP_HUDF"
          case "$CP_FRS" in
            window) cp_window "$(cp_field win_npc "$CP_FR")" "$(cp_field itype "$CP_FR")" "$KEY0" "click $n after combat"
                    case "$CP_ACT" in reached) cp_keep "$PNG" 1; return 0;; end) cp_keep "$PNG" 1; return $CP_RC;; talk) PICKED=1; break;; esac;;
            stop) CP_WHY=$(cp_field why "$CP_FR"); cp_keep "$PNG" 1; return 4;;
            *) case "$(cp_field target "$CP_FR")" in
                 "$ID") PICKED=1; break;;
                 ''|0|None) ;;
                 *) [ "$KEY" != "-" ] && MARKED="$MARKED${MARKED:+;}$KEY"; cp_learn "$(cp_field target "$CP_FR")";;
               esac;;
          esac;;
        *) CP_WHY=$(cp_field why "$V"); cp_keep "$PNG" 1; cp_say "stop why=$CP_WHY"; return 4;;
      esac
      [ "$KEY" != "-" ] && USED="$USED${USED:+;}$KEY=$(( $(printf '%s\n' "$USED" | tr ';' '\n' | grep -a -c "^$KEY=") + 1 ))"
    done
    cp_keep "$PNG" $CLK
    K=$((K+1))
  done
  if [ $PICKED != 1 ]; then cp_say "not picked after $CP_CLICKS click(s)"; cp_final notpicked 1; return $?; fi
  # 3. the hard-target talk
  while [ $IAS -lt 2 ]; do
    if ! cp_read "i$((IAS+TURNS))"; then cp_final nohud 1; return $?; fi
    cp_judge "$CP_HUDF" -; RC=$?
    if [ $RC -ne 0 ]; then
      CP_WHY=$(cp_field why "$CPJ")
      case "$CP_WHY" in
        combat) cp_cwait; RC=$?; case $RC in 4) return 4;; 1) cp_final combat 1; return $?;; esac; continue;;
        window) # review note: bounded (a window that keeps coming back, own or other, ends the pick)
                TWIN=$((TWIN + 1))
                if [ $TWIN -gt 3 ]; then cp_say "a window before the talk for the 4th time: stop"; cp_final window_loop 1; return $?; fi
                cp_window "$(cp_field win_npc "$CPJ")" "$(cp_field itype "$CPJ")" - before_talk
                case "$CP_ACT" in reached) return 0;; end) return $CP_RC;; esac; continue;;
      esac
      cp_say "no talk: why=$CP_WHY"; [ $RC -eq 4 ] && return 4; cp_final "$CP_WHY" 1; return $?
    fi
    CP_REF="$(cp_field xy "$CPJ"),$(cp_field heading "$CPJ")"
    IP=$(cp_py iplan --hud "$CP_HUDF" --id "$ID" --x "$X" --y "$Y" --turns $TURNS | grep -a -m 1 '^CPIPLAN')
    cp_say "talk plan: ${IP#CPIPLAN }"
    ACT=$(cp_field act "$IP"); FACE=$(cp_field face "$IP")
    case "$ACT" in
      interact)
        IAS=$((IAS+1))
        cp_send "$CP_P;interact2:$ID:$X:$Y:close:0:0:$FACE" "$CP_RAW.ia$IAS" "interact2 result="; RC=$?
        case $RC in 3) CP_WHY=stopfile; return 3;; 8) CP_WHY=barwatch; return 8;; 2) cp_say "interact2 not sent (driver lock busy)"; cp_final noexec 1; return $?;; esac
        IV=$(cp_py iverdict --out "$CP_RAW.ia$IAS" --id "$ID" | grep -a -m 1 '^CPIV')
        VER=$(cp_field verdict "$IV")
        # M2: only the wanted NPC's own line becomes CP_LINE
        [ "$VER" != foreign ] && CP_LINE="$(echo "$IV" | sed -n 's/^CPIV verdict=[a-z]* wrong=[^ ]* line=//p') src=clickpick clicks=$CP_CLICKS via=hardkey"
        cp_say "talk $IAS: verdict=$VER wrong=$(cp_field wrong "$IV")"
        # S1: a fresh read-only hud after every interact2 of the pick
        if ! cp_read "ia${IAS}f"; then CP_WHY=nohud_after_talk; return 4; fi
        cp_fresh "$CP_HUDF"
        case "$CP_FRS" in
          stop) CP_WHY=$(cp_field why "$CP_FR"); return 4;;
          window)
            WN=$(cp_field win_npc "$CP_FR"); IT=$(cp_field itype "$CP_FR")
            if [ "$VER" = reached ] && [ "$WN" = "$ID" ]; then
              # the talk's own close left the wanted NPC's window open: one more close (3.1)
              cp_close own "$WN" "$IT"
              case "$CP_ACT" in reached|next|talk) return 0;; esac
              return $CP_RC
            fi
            SAVE=$CP_LINE; SVER=$VER
            cp_window "$WN" "$IT" - after_talk
            case "$CP_ACT" in
              reached) return 0;;
              # reached by the talk, but another window stays open: code 5 (the caller records, then ends window_open)
              end) if [ "$SVER" = reached ] && [ $CP_RC -eq 6 ]; then CP_LINE=$SAVE; CP_RC=5; fi; return $CP_RC;;
            esac
            CP_LINE=$SAVE;;
        esac
        case "$VER" in
          reached) return 0;;
          combat)
            # the life gate ended the talk (nothing was pressed): after a clear wait the same talk once more
            if [ $TCOMBAT -eq 0 ] && cp_cwait; then TCOMBAT=1; IAS=$((IAS-1)); continue; fi
            cp_final combat 1; return $?;;
          wrongwindow) [ $TURNS -ge 2 ] && { cp_final wrongwindow 1; return $?; };;
          *) cp_final "${VER:-none}" 1; return $?;;
        esac;;
      turn)
        [ $TURNS -ge 2 ] && { cp_final soft_other 1; return $?; }
        TURNS=$((TURNS+1))
        cp_turn "$FACE" "$CP_RAW.ta$TURNS"; RC=$?
        case $RC in 3) CP_WHY=stopfile; return 3;; 8) CP_WHY=barwatch; return 8;; 2) cp_final noexec 1; return $?;; esac
        cp_judge "$CP_RAW.ta$TURNS" -; RC=$?
        if [ $RC -ne 0 ] && [ "$(cp_field why "$CPJ")" != combat ] && [ "$(cp_field why "$CPJ")" != window ]; then
          CP_WHY=$(cp_field why "$CPJ"); cp_say "stopped after the turn-away why=$CP_WHY"; [ $RC -eq 4 ] && return 4; cp_final "$CP_WHY" 1; return $?
        fi
        RPOS=$(cp_field xy "$CPJ")
        if cp_moved "$RPOS" "$P0"; then CP_WHY=moved; cp_say "the character moved during the turn-away: stop"; return 4; fi;;
      *) G=$(cp_field why "$IP"); cp_final "${G:-giveup}" 1; return $?;;
    esac
  done
  cp_final "${CP_WHY:-notalk}" 1
  return $?
}
