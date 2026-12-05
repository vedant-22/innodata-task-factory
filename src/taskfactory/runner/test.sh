#!/bin/bash
# Verifier entry point. Runs offline. The grader writes /logs/verifier/reward.txt.
# Order matters: lists and runner are copied out of reach before any candidate code runs,
# tests run as an unprivileged user with a time limit, the grader runs last as an isolated interpreter.
main() {
  set -u
  local REPO=/app TESTS=/tests LOG=/logs/verifier SAFE=/root/tf RUN=/tmp/tfrun PLUG=/opt/tfplugin TUID=4242
  local REG_TIMEOUT="${TF_REG_TIMEOUT:-300}" FEAT_TIMEOUT="${TF_FEAT_TIMEOUT:-120}"
  mkdir -p "$LOG"

  # Preflight. Only a broken runner gives "no reward file" (Harbor reports null = crash).
  python -I -S -c "import json, re, os" || { echo "runner preflight failed: python"; return 1; }
  [ -f "$TESTS/fail_to_pass.json" ] && [ -f "$TESTS/pass_to_pass.json" ] && [ -f "$TESTS/runner/grade.py" ] \
    || { echo "runner preflight failed: test lists or runner missing"; return 1; }

  # 1. Freeze lists and runner where the test user cannot read or write.
  if [ "$(id -u)" != "0" ]; then SAFE=$(mktemp -d /tmp/tfsafe.XXXXXX) || return 1; PLUG="$SAFE/plugin"; fi
  install -d -m 700 "$SAFE" || return 1
  cp -R "$TESTS/runner" "$TESTS/fail_to_pass.json" "$TESTS/pass_to_pass.json" "$SAFE/" || return 1
  install -d -m 755 "$PLUG" && cp "$SAFE/runner/tf_reporter.py" "$PLUG/" || return 1

  # 2. Hidden tests go onto the tree only now, plus two known-answer sentinel tests with random names.
  cd "$REPO" || return 1
  cp "$TESTS"/test_*.py "$REPO/tests/" || return 1
  local TAG; TAG=$(od -An -N6 -tx1 /dev/urandom | tr -d ' \n')
  local SENT="tests/test_s${TAG}.py"
  printf 'def test_a%s():\n    assert True\n\n\ndef test_b%s():\n    assert False\n' "$TAG" "$TAG" > "$REPO/$SENT"
  printf '{"pass": "%s::test_a%s", "fail": "%s::test_b%s"}' "$SENT" "$TAG" "$SENT" "$TAG" > "$SAFE/sentinel.json"
  local REG=() FEAT=()
  mapfile -t REG  < <(python -I -S "$SAFE/runner/files_of.py" "$SAFE/pass_to_pass.json")
  mapfile -t FEAT < <(python -I -S "$SAFE/runner/files_of.py" "$SAFE/fail_to_pass.json")

  # 3. Drop privileges for everything that imports candidate code. Never crash if that is impossible.
  local DROP=() PRIV=0
  if [ "$(id -u)" = "0" ] && command -v setpriv >/dev/null 2>&1; then
    DROP=(setpriv --reuid="$TUID" --regid="$TUID" --clear-groups); PRIV=1
    install -d -m 700 -o "$TUID" -g "$TUID" "$RUN" "$RUN/home"
  else
    mkdir -p "$RUN/home"
  fi
  run_lane() {
    local name=$1 limit=$2; shift 2
    "${DROP[@]}" env -i PATH="$PATH" HOME="$RUN/home" LANG=C.UTF-8 LC_ALL=C.UTF-8 TZ=UTC TERM=dumb \
      PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PLUG" \
      timeout -k 10 "$limit" python -m pytest -p tf_reporter -p no:cacheprovider -q --no-header --tb=short \
      --tf-report="$RUN/$name.jsonl" --junitxml="$RUN/$name.xml" "$@" "$SENT" > "$RUN/$name.log" 2>&1
    echo $? > "$SAFE/$name.exit"
    echo "$name pytest exit: $(cat "$SAFE/$name.exit")"
  }
  # Two processes: a collection error in a feature file can never stop the regression run.
  run_lane regression "$REG_TIMEOUT" "${REG[@]}"
  run_lane feature "$FEAT_TIMEOUT" "${FEAT[@]}"

  # 4. No process of the test user survives into grading.
  if [ "$PRIV" = 1 ]; then "${DROP[@]}" bash -c 'kill -9 -1' >/dev/null 2>&1; fi

  # 5. Keep the logs as evidence, then grade from the frozen copy with an isolated interpreter.
  local f
  for f in regression.log feature.log regression.jsonl feature.jsonl regression.xml feature.xml; do
    [ -f "$RUN/$f" ] && [ ! -L "$RUN/$f" ] && cp "$RUN/$f" "$LOG/$f" 2>/dev/null
  done
  tail -n 6 "$LOG/regression.log" "$LOG/feature.log" 2>/dev/null
  python -I -S "$SAFE/runner/grade.py" "$SAFE" "$RUN" "$LOG" "$PRIV" "$REPO/src/click"
}
main "$@"; exit $?
