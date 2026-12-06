#!/bin/bash
# Checks to run before the repo goes public. Exits non-zero on any problem.
set -uo pipefail
cd "$(dirname "$0")/.."
fail=0
ok()  { echo "  ok    $*"; }
bad() { echo "  FAIL  $*"; fail=1; }
echo "prepush checks"
# 1. no secrets in tracked files or in history
if git grep -nIE 'sk-ant-[A-Za-z0-9_-]{20,}|CLAUDE_CODE_OAUTH_TOKEN=[^ ]+|ANTHROPIC_API_KEY=[^ "$]+' -- . ':!scripts/prepush.sh' >/dev/null; then bad "secret-like string in tracked files"; else ok "no secrets in tracked files"; fi
if git log --all -p | grep -qE 'sk-ant-[A-Za-z0-9_-]{20,}'; then bad "API key pattern in git history"; else ok "no API key pattern in history"; fi
git ls-files | grep -qE '(^|/)\.env$' && bad ".env is tracked" || ok ".env not tracked"
# 2. no file GitHub would refuse (100 MB) or warn about (50 MB)
big=$(git ls-files -z | xargs -0 stat -f '%z %N' 2>/dev/null | awk '$1>50000000')
[ -z "$big" ] && ok "no tracked file over 50 MB" || bad "large files: $big"
# 3. no absolute home paths
git grep -nI -e "$HOME" -- . ':!scripts/cleanroom.sh' ':!scripts/prepush.sh' >/dev/null && bad "absolute home paths in tracked files" || ok "no absolute home paths"
# 4. working tree committed
dirty=$(git status --porcelain --untracked-files=no)
[ -z "$dirty" ] && ok "tracked files committed" || bad "uncommitted changes: $dirty"
# 5. unit tests and writing style
uv run pytest -q -m "not docker" >/tmp/prepush_tests.log 2>&1 && ok "unit tests" || bad "unit tests (see /tmp/prepush_tests.log)"
for f in README.md docs/TECHNICAL.md docs/VIDEO_SCRIPT.md; do
  python3 plan/slop_scan.py "$f" >/dev/null 2>&1 && ok "style scan $f" || bad "style scan $f"
done
[ $fail -eq 0 ] && echo "prepush: all checks passed" || echo "prepush: fix the FAIL lines above"
exit $fail
