#!/usr/bin/env bash
# The sing-box that ships with the desktop app (official release, no patch) must run the config orcore writes.
# Run from the repository root; needs Go and Python.
set -euo pipefail

work="${RUNNER_TEMP:-/tmp}/orcore-singbox"
rm -rf "$work"; mkdir -p "$work"
sb="$(python tools/prepare_core.py --singbox-only | tail -n 1 | tr -d '\r')"

"$sb" version | tee "$work/version.txt"
grep -q with_utls "$work/version.txt" || { echo "ERROR: this sing-box has no uTLS (relays need it)"; exit 1; }

(cd orcore && ORCORE_SAMPLE_CONFIG="$work/sample.json" go test -count=1 -run '^TestAppConfig$' .)
test -s "$work/sample.json"
"$sb" check -c "$work/sample.json"

# "check" does not start anything; orcore removes auto_detect_interface, so start it once too.
"$sb" run -c "$work/sample.json" > "$work/run.log" 2>&1 &
pid=$!
sleep 6
if ! kill -0 "$pid" 2>/dev/null; then
  cat "$work/run.log"
  echo "ERROR: sing-box stopped at start"
  exit 1
fi
kill "$pid" 2>/dev/null || true
wait "$pid" 2>/dev/null || true
cat "$work/run.log"
echo "sing-box accepts and starts the orcore config"
