# Shared by seek and chase. Keep the planner's exit status and exactly one
# result line. Never treat a flag in a path or gate_why as a result field.
# Usage: planner_reply SEEKPLAN npc command ... | planner_reply REROUTE - command ...
# Outputs PLAN_LINE (diagnostics) and PLAN_WHY (single word for the menu).
planner_reply() {
  local kind=$1 npc=$2 rc=0 line token ok="" why="" id="" mode="" length="" prefix
  local -a fields
  local gate="" policy=${PLAN_GATE:-on}
  shift 2
  PLAN_LINE=""; PLAN_WHY=failed
  case "$kind" in SEEKPLAN|REROUTE) ;; *) return 1;; esac
  line=$("$@" 2>&1 | grep -a -E "^$kind([[:space:]]|$)"
         status=("${PIPESTATUS[@]}")
         [ "${status[1]}" = 0 ] || exit 1
         exit "${status[0]}") || rc=$?
  line=${line%$'\r'}
  [[ -n "$line" && "$line" != *$'\n'* && "$line" != *$'\r'* ]] || return 1
  PLAN_LINE=$line
  IFS=$' \t' read -r -a fields <<< "$line"
  for token in "${fields[@]:1}"; do
    case "$token" in
      ok=*) [ -z "$ok" ] || return 1; ok=$token;;
      why=*) [ -z "$why" ] || return 1; why=$token;;
      npc=*) [ -z "$id" ] || return 1; id=$token;;
      mode=*) [ -z "$mode" ] || return 1; mode=$token;;
      len_yd=*) [ -z "$length" ] || return 1; length=$token;;
      gate=*) [ -z "$gate" ] || return 1; gate=$token;;
    esac
  done
  if [ "$kind" = SEEKPLAN ]; then
    [[ "$npc" =~ ^[0-9]+$ && "$id" = "npc=$npc" ]] || return 1
    prefix="SEEKPLAN $id $ok"
  else
    prefix="REROUTE $ok"
  fi
  [[ "$line" = "$prefix "* ]] || return 1
  if [ "$ok" = ok=0 ]; then
    if [[ "$why" =~ ^why=([a-zA-Z_]+)$ ]]; then PLAN_WHY=${BASH_REMATCH[1]}
    elif [[ "$why" = why=gate_error_* ]]; then PLAN_WHY=gate_error
    fi
    return 1
  fi
  [[ "$rc" = 0 && "$ok" = ok=1 && -z "$why" ]] || return 1
  case "$gate" in
    ""|gate=pass) ;;
    gate=fail|gate=error) [[ "${policy,,}" =~ ^[[:space:]]*warn[[:space:]]*$ ]] || return 1;;
    *) return 1;;
  esac
  if [ "$kind" = SEEKPLAN ]; then
    [[ "$line" = "$prefix $mode start="* && "$mode" =~ ^mode=(loop|line|area)$ ]] || return 1
  else
    [[ "$line" = "$prefix $length points="* && "$length" =~ ^len_yd=[0-9]+([.][0-9]+)?$ ]] || return 1
  fi
  PLAN_WHY=""
  return 0
}
