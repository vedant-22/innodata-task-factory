#!/bin/bash
# make setup: python env, a local clone of the target repo at its base commit, the novelty refs.
set -euo pipefail
cd "$(dirname "$0")/.."
ADAPTER=${1:-adapters/click.yaml}
command -v uv >/dev/null || { echo "uv is required: https://docs.astral.sh/uv/"; exit 1; }
uv sync --locked --all-extras
read -r NAME URL BASE REFS < <(uv run python - "$ADAPTER" <<'PY'
import sys
from taskfactory.config import load_adapter
a = load_adapter(sys.argv[1])
print(a.name, a.repo_url, a.base_commit, ",".join(a.novelty_refs.values()))
PY
)
mkdir -p work
if [ ! -d "work/$NAME/.git" ]; then git clone -q "$URL" "work/$NAME"; fi
git -C "work/$NAME" fetch -q origin "$BASE" ${REFS//,/ } || git -C "work/$NAME" fetch -q origin
git -C "work/$NAME" checkout -q --detach "$BASE"
test "$(git -C "work/$NAME" rev-parse HEAD)" = "$BASE"
echo "work/$NAME at $BASE"
uv run factory --repo "$ADAPTER" doctor
