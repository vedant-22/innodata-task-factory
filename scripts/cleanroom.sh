#!/bin/bash
# Clean-room check: a fresh clone of this repo, then `make setup && make verify`, nothing else.
# Usage: bash scripts/cleanroom.sh <n>   (clones into ~/tf-cleanroom-<n>, which must not exist yet)
set -euo pipefail
SRC=$(cd "$(dirname "$0")/.." && pwd)
N=${1:?give a number for the folder name}
DEST="$HOME/tf-cleanroom-$N"
test ! -e "$DEST" || { echo "$DEST already exists, pick another number"; exit 1; }
START=$(date +%s)
git clone -q "$SRC" "$DEST"
cd "$DEST"
echo "cleanroom: $(git rev-parse HEAD) in $DEST"
# No absolute home paths in code, config or task packages. Raw harbor result files under evidence/ keep theirs.
if git grep -nI -e "$HOME" -e "/Users/" -- . ':!outputs/*/evidence' ':!plan' ':!smoke' ':!ops' ':!scripts/cleanroom.sh'; then
  echo "cleanroom: FAIL, absolute paths found above"; exit 1
fi
make setup
make verify
echo "cleanroom: PASS in $(( $(date +%s) - START )) s (fresh clone, make setup, make verify)"
