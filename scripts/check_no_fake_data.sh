#!/usr/bin/env bash
# No-fake-data guard (BUILD_PROMPT §16). Fails if random or fake-data helpers appear in app code,
# or if app code imports test fixtures. Runs in CI and as a pre-commit hook (.githooks/pre-commit).
set -euo pipefail
cd "$(dirname "$0")/.."

paths=()
for p in frontend/src backend/app; do
  [ -d "$p" ] && paths+=("$p")
done
if [ ${#paths[@]} -eq 0 ]; then
  echo "check_no_fake_data: nothing to scan"
  exit 0
fi

status=0
fake='Math\.random|faker|@faker-js|np\.random|numpy\.random|random\.uniform|random\.randint'
if grep -rnE --include='*.py' --include='*.ts' --include='*.tsx' --include='*.js' --include='*.jsx' "$fake" "${paths[@]}"; then
  echo "FAIL: random or fake-data helpers found in app code (see lines above)." >&2
  status=1
fi

fixtures='(^|[^A-Za-z_])(from|import)[[:space:]]+tests([.[:space:]]|$)|from[[:space:]]+["'"'"'](\.\./)+tests/|["'"'"'][^"'"'"']*tests/fixtures'
if grep -rnE --include='*.py' --include='*.ts' --include='*.tsx' "$fixtures" "${paths[@]}"; then
  echo "FAIL: app code must never import test fixtures (see lines above)." >&2
  status=1
fi

if [ $status -eq 0 ]; then
  echo "check_no_fake_data: OK (${paths[*]})"
fi
exit $status
