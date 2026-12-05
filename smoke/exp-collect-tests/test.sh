#!/bin/bash
# Verifier entry point. Runs offline. Writes /logs/verifier/reward.txt.
set -u
REPO=/app
TESTS=/tests
LOG=/logs/verifier
mkdir -p "$LOG"

# Preflight: if the harness itself cannot run, write no reward (Harbor reports null = crash).
python -c "import pytest, json, sys" || { echo "harness preflight failed"; exit 1; }
[ -f "$TESTS/fail_to_pass.json" ] && [ -f "$TESTS/pass_to_pass.json" ] || { echo "missing test lists"; exit 1; }

cd "$REPO" || exit 1
# Hidden tests go onto the tree only now, after the agent has finished.
cp -R "$TESTS/repo_overlay/." "$REPO/"

export PYTHONPATH="$TESTS/harness${PYTHONPATH:+:$PYTHONPATH}"
COMMON="-p ctf_reporter -p no:cacheprovider -q --no-header -rN --tb=short"

# Two processes: a collection error in a feature file can never stop the regression run.
mapfile -t REG_FILES < <(python "$TESTS/harness/files_of.py" "$TESTS/pass_to_pass.json")
mapfile -t FEAT_FILES < <(python "$TESTS/harness/files_of.py" "$TESTS/fail_to_pass.json")

python -m pytest $COMMON --ctf-report="$LOG/regression.json" "${REG_FILES[@]}" > "$LOG/regression.log" 2>&1
echo "regression pytest exit: $?"
python -m pytest $COMMON --ctf-report="$LOG/feature.json" "${FEAT_FILES[@]}" > "$LOG/feature.log" 2>&1
echo "feature pytest exit: $?"
tail -n 15 "$LOG/regression.log" "$LOG/feature.log"

python "$TESTS/harness/grade.py" "$TESTS" "$LOG"
