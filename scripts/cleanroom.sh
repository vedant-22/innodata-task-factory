#!/bin/bash
# Clean-room check: a fresh clone of this repo, then `make setup && make verify`, run the way a judge would:
# an empty HOME, an empty uv cache, no ~/.local/bin on PATH (so no uv-tool harbor and no claude CLI),
# Docker reached through an explicit socket. Usage: bash scripts/cleanroom.sh <n>  (clones into ~/tf-cleanroom-<n>)
set -euo pipefail
SRC=$(cd "$(dirname "$0")/.." && pwd)
N=${1:?give a number for the folder name}
DEST="$HOME/tf-cleanroom-$N"
test ! -e "$DEST" || { echo "$DEST already exists, pick another number"; exit 1; }
START=$(date +%s)
git clone -q "$SRC" "$DEST"
cd "$DEST"
echo "cleanroom: $(git rev-parse HEAD) in $DEST"
# No absolute home paths anywhere in the repo.
if git grep -nI -e "$HOME" -- . ':!scripts/cleanroom.sh'; then
  echo "cleanroom: FAIL, absolute paths found above"; exit 1
fi
mkdir -p .cleanroom/home .cleanroom/uv .cleanroom/docker
# A plain Docker client config: the compose plugin location and nothing else (no credentials).
printf '{"cliPluginsExtraDirs": ["/opt/homebrew/lib/docker/cli-plugins", "/usr/local/lib/docker/cli-plugins"]}\n' \
  > .cleanroom/docker/config.json
SOCK=${DOCKER_SOCK:-unix://$HOME/.colima/default/docker.sock}
run() {
  env -i HOME="$DEST/.cleanroom/home" USER="$USER" LANG=C.UTF-8 \
    PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
    UV_CACHE_DIR="$DEST/.cleanroom/uv" DOCKER_HOST="$SOCK" DOCKER_CONFIG="$DEST/.cleanroom/docker" "$@"
}
run bash -c 'command -v claude && echo "claude CLI visible" || echo "no claude CLI on PATH (as on a judge machine)"'
run make setup
run make verify
echo "cleanroom: PASS in $(( $(date +%s) - START )) s (fresh clone, empty HOME and uv cache, make setup, make verify)"
