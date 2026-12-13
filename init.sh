#!/usr/bin/env bash
# init.sh - get the app to a known-good state before any new work (LITE: start known-good).
# Reads install/start/health/smoke from .harness/harness.json ("init" block) so this file stays generic.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p .harness

get() {
  python3 -B - "$1" <<'PY'
import json, sys
c = json.load(open(".harness/harness.json", encoding="utf-8-sig"))
print((c.get("init") or {}).get(sys.argv[1], ""))
PY
}
INSTALL="$(get install)"; START="$(get start)"; HEALTH="$(get health)"; SMOKE="$(get smoke)"

[ -n "$SMOKE" ] || { echo "INIT FAILED: no init.smoke command in .harness/harness.json. Without a smoke test there is no known-good state."; exit 1; }

if [ -n "$INSTALL" ]; then bash -c "$INSTALL" || { echo "INIT FAILED: install step failed: $INSTALL"; exit 1; }; fi

if [ -n "$START" ]; then
  bash -c "$START" > .harness/dev.log 2>&1 &
  echo $! > .harness/dev.pid
fi

if [ -n "$HEALTH" ]; then
  ok=0
  for _ in $(seq 1 30); do
    if bash -c "$HEALTH" > /dev/null 2>&1; then ok=1; break; fi
    sleep 1
  done
  [ "$ok" = 1 ] || { echo "INIT FAILED: app did not become healthy ($HEALTH), see .harness/dev.log"; exit 1; }
fi

bash -c "$SMOKE" || { echo "INIT FAILED: smoke test is red ($SMOKE). Fix this before new work."; exit 1; }
echo "INIT OK: smoke green ($SMOKE)"
