# bw_guard.sh - (2026-11-26, menu b5b, written offline, NEVER RUN LIVE) sourced by the menu's hand launchers
# (route_talk.sh, patrol_b5.sh, routes/wait_4982.sh, routes/patrol_*.sh, mage_tower_tour_b5.sh) from the wowhelper
# folder. Sends nothing to the game: it only reads the process list and creates BARWATCH_STOP.
# Why (first live hand round, 2026-11-26, npc 14394): navgo.sh removes BARWATCH_STOP when the program walk to
# the start point ends; barwatch_auto.sh then starts barwatch.exe again within seconds; barwatch.exe holds the
# single-driver lock, the executor refuses ("another helper process is already driving the character ... nothing
# sent") and h.sh route printed nothing: "route in: " empty -> code 2 noroute although nothing had been walked.
# h.sh's own check (at the start of each call) loses that race when barwatch.exe starts a moment later.
# Rules: BARWATCH_STOP is created and NEVER removed here (barwatch_auto.sh does not start barwatch.exe while it
# exists); navmenu.py removes it when the hand action / the hand round has ended (menu b5b).
# env: BW_WAIT_S   seconds to wait for barwatch.exe to end (default 15, polled once a second)
#      BW_RETRY_S  pause before the one retry of a walk step that came back without a result word (default 3)

bw_running() { tasklist 2>/dev/null | grep -qi "barwatch.exe"; }

# bw_guard: create BARWATCH_STOP, wait until barwatch.exe is gone. 0 = gone, 1 = still running after BW_WAIT_S s.
bw_guard() {
  # Preserve a held marker's mtime: the menu uses it to detect an owner rewrite.
  if [ ! -f BARWATCH_STOP ]; then
    (set -C; : > BARWATCH_STOP) 2>/dev/null || [ -f BARWATCH_STOP ] || return 1
  fi
  local i=0
  while bw_running; do
    if [ $i -ge ${BW_WAIT_S:-15} ]; then
      echo "$(date +%T) BARWATCH barwatch.exe still running after $i s (BARWATCH_STOP in place)"
      return 1
    fi
    [ $i -eq 0 ] && echo "$(date +%T) BARWATCH barwatch.exe is running: BARWATCH_STOP created, waiting up to ${BW_WAIT_S:-15} s"
    sleep 1
    i=$((i+1))
  done
  [ $i -gt 0 ] && echo "$(date +%T) BARWATCH barwatch.exe gone after $i s"
  return 0
}

# hstep <h.sh arguments>: one walk step through h.sh (route / walk); its output in HOUT.
# A step whose output has NO "result=" word did not run (the executor refused or did not start): that is "not
# started", not "not arrived": wait BW_RETRY_S s, bw_guard again, run the same step ONCE more.
# A step that returned any result word (arrived or not) is never retried here.
# returns 0 = a result word came back (look at HOUT) | 8 = barwatch.exe did not end before the retry |
#         2 = both tries without a result word (noexec)
hstep() {
  HOUT=$(bash hand_1126/h.sh "$@")
  case "$HOUT" in *result=*) return 0;; esac
  echo "$(date +%T) STEP h.sh $1: no result word (the executor did not run; output: ${HOUT:0:120}); one retry in ${BW_RETRY_S:-3} s"
  sleep ${BW_RETRY_S:-3}
  bw_guard || return 8
  HOUT=$(bash hand_1126/h.sh "$@")
  case "$HOUT" in *result=*) echo "$(date +%T) STEP h.sh $1: the retry ran"; return 0;; esac
  echo "$(date +%T) STEP h.sh $1: no result word again (noexec; output: ${HOUT:0:120})"
  return 2
}
