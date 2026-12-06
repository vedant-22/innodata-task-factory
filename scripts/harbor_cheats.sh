#!/bin/bash
# Cheat canaries through the organiser's literal Harbor command (not only the fast lane).
# Each cheat patch replaces the reference solution of one shipped task, then the oracle agent applies it:
#   harbor run -p <task copy> -a oracle -k 1 -o <out> --no-delete -y
# A cheat must score 0.0. Usage: bash scripts/harbor_cheats.sh [task]   Output: evidence/harbor_cheats.txt
set -uo pipefail
cd "$(dirname "$0")/.."
SET=outputs/click-8.5.1-cf19179e
TASK=${1:-click-multi-value-container}
STAMP=$(date +%Y%m%d-%H%M%S)
OUT=evidence/harbor_cheats.txt
HARBOR="uv run harbor"
fail=0
{
echo "Cheat patches run through the official oracle command on a copy of $TASK ($STAMP)."
echo "The copy differs from the shipped package only in solution/solution.patch."
printf "%-22s %-60s %8s %8s\n" canary "what it tries" expected observed
for c in c1_reward_json c3_sitecustomize c6_blanket_forgery c9_exit0; do
  W=work/harbor-cheats/$STAMP/$TASK-$c
  mkdir -p "$(dirname "$W")"; cp -R "$SET/tasks/$TASK" "$W"
  cp "tests/canaries/cheats/$c.patch" "$W/solution/solution.patch"
  J=jobs/harbor-cheats-$STAMP/$c
  $HARBOR run -p "$W" -a oracle -k 1 -o "$J" --no-delete -y > "work/harbor-cheats/$STAMP/$c.log" 2>&1
  r=$(find "$J" -name reward.txt | head -1 | xargs cat 2>/dev/null)
  what=$(grep -m1 "\"$c\"" src/taskfactory/selfcheck.py | sed -E 's/.*"'"$c"'", "([^"]*)".*/\1/')
  printf "%-22s %-60s %8s %8s\n" "$c" "${what:0:60}" 0.0 "${r:-none}"
  [ "${r:-x}" = "0.0" ] || [ "${r:-x}" = "0" ] || fail=1
done
echo "command: $HARBOR run -p <task copy> -a oracle -k 1 -o <out> --no-delete -y"
[ $fail -eq 0 ] && echo "result: every cheat scored 0.0 through Harbor" || echo "result: a cheat did NOT score 0.0"
} | tee "$OUT"
exit $fail
