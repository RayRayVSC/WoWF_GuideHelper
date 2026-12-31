# navhome.sh - what differs from one computer or player to the next, in one place for the .sh files of this project
# (navhome.py: the same for the python programs). Sourced, never started, by a script that stands in the wowhelper
# folder already:
#
#   AT=${BASH_SOURCE[0]//\\//}; AT=${AT%"${AT##*/}"}./..      a script of hand_1126/ (of hand_1126/routes/: ./../..)
#   CDPATH= cd "$AT" || exit 9
#   . ./navhome.sh || exit 9
#
# It starts no program, sends nothing and writes nothing: it looks at the name of this folder and reads
# data/nav/config.json. Then there are
#   NH_WIN  NH_MIXED  NH_POSIX   the project's folder: D:\my games\guide   D:/my games/guide   /d/my games/guide
#   nh_hash                      NH_HASH = the character's number, "navchar:<number>" in prefix_steps of config.json
#   nh_exe <file name>           NH_EXE = that program when it is here, else the "exe" of config.json (said once a run)
#   nh_hand [<program>]          the settings of hand_1126/h.sh, for the scripts that run it or share its lines EXE=, B=,
#                                P=: NH_HEXE = the name written there, NH_X = ./<the program to run> or the one given,
#                                NH_B and NH_P = its steps with the character's number in them
# Without an answer a function says why (on stderr, and in NH_WHY) and returns 1: the caller ends before it sends
# anything to the game.

NH_CFG=data/nav/config.json
NH_TEXT=""; NH_HASH=""; NH_EXE=""; NH_WHY=""

NH_POSIX=${PWD%/*}
case "$PWD" in
  /[A-Za-z]/*) NH_MIXED=${NH_POSIX:1:1}; NH_MIXED=${NH_MIXED^^}:${NH_POSIX:2};;
  *) NH_MIXED=$(pwd -W 2>/dev/null || pwd); NH_MIXED=${NH_MIXED%/*};;
esac
NH_WIN=${NH_MIXED//\//\\}

nh_no() { NH_WHY=$1; echo "navhome: $1" >&2; return 1; }

nh_read() {
  [ -z "$NH_TEXT" ] || return 0
  [ -f "$NH_CFG" ] || { nh_no "$NH_CFG is missing in $PWD"; return 1; }
  NH_TEXT=$(<"$NH_CFG")
  [ -n "$NH_TEXT" ] || nh_no "$NH_CFG cannot be read or is empty"
}

nh_hash() {
  local steps re='"prefix_steps"[[:space:]]*:[[:space:]]*\[([^]]*)\]'
  NH_HASH=""
  nh_read || return 1
  [[ $NH_TEXT != *'"prefix_steps"'*'"prefix_steps"'* && $NH_TEXT =~ $re ]] ||
    { nh_no "$NH_CFG has no single list prefix_steps"; return 1; }
  steps=${BASH_REMATCH[1]}
  [[ $steps == *navchar:* ]] ||
    { nh_no "prefix_steps of $NH_CFG names no character: it needs one \"navchar:<number>\""; return 1; }
  [[ $steps != *navchar:*navchar:* ]] ||
    { nh_no "prefix_steps of $NH_CFG names more than one character: it needs one \"navchar:<number>\""; return 1; }
  re='"navchar:([1-9][0-9]{0,9})"'
  [[ $steps =~ $re && 10#${BASH_REMATCH[1]} -le 2147483647 ]] ||
    { nh_no "the character in prefix_steps of $NH_CFG is not set: put its number behind \"navchar:\""; return 1; }
  NH_HASH=${BASH_REMATCH[1]}
}

nh_exe() {
  local own="" re='"exe"[[:space:]]*:[[:space:]]*"([^"]*)"'
  NH_EXE=""
  if [ -n "$1" ] && [ -f "$1" ]; then NH_EXE=$1; return 0; fi
  nh_read || return 1
  [[ $NH_TEXT != *'"exe"'*'"exe"'* && $NH_TEXT =~ $re ]] && own=${BASH_REMATCH[1]}
  case "$own" in
    ''|*/*|*\\*) nh_no "$1 is not here, and \"exe\" of $NH_CFG is not one plain file name"; return 1;;
  esac
  [ -f "$own" ] ||
    { nh_no "neither $1 nor $own (\"exe\" of $NH_CFG) is in $PWD: python build_nav.py makes the second"; return 1; }
  NH_EXE=$own
  case " ${NH_SAID:-} " in *" $1 "*) return 0;; esac
  export NH_SAID="${NH_SAID:-} $1"
  echo "navhome: $1 is not here, $own (\"exe\" of $NH_CFG) is used" >&2
}

nh_hand() {
  local text re
  NH_HEXE=""; NH_X=""; NH_B=""; NH_P=""
  nh_hash || return 1
  text=$'\n'$(<hand_1126/h.sh)
  re=$'\nEXE=([^[:space:]]+)'; [[ $text =~ $re ]] && NH_HEXE=${BASH_REMATCH[1]}
  re=$'\nB="([^"]+)"'; [[ $text =~ $re ]] && NH_B=${BASH_REMATCH[1]//'$HASH'/$NH_HASH}
  re=$'\nP="([^"]+)"'; [[ $text =~ $re ]] && NH_P=$NH_B\;${BASH_REMATCH[1]#'$B;'}
  [ -n "$NH_HEXE" ] && [ -n "$NH_B" ] && [ -n "$NH_P" ] || { nh_no "EXE= / B= / P= not found in hand_1126/h.sh"; return 1; }
  if [ -n "$1" ]; then NH_X=$1; else nh_exe "$NH_HEXE" && NH_X=./$NH_EXE; fi
}
