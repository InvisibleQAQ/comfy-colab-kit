#!/usr/bin/env bash
# Wait until the gate is ready, then fetch the on-demand models of one workflow and wait for the fetch to finish.
# After a fresh wake of minimax-h3-video-full only fl2va is installed; ref2va (about 68 GB, about 3 min) is on demand,
# and the Studio submit silently does nothing until it is there.
#
# usage: bash .claude/skills/h3-video-remake/scripts/wait_ready_fetch.sh [workflow=h3-r2v]
GATE_URL="${GATE_URL:-http://localhost:8080}"
WF="${1:-h3-r2v}"
PY=$(command -v python3 || command -v python)  # macOS has no `python`
for i in $(seq 1 60); do
  st=$(curl -s -m 10 "$GATE_URL/_gate/status" | "$PY" -c "import json,sys; print(json.load(sys.stdin)['state'])")
  [ "$st" = "ready" ] && break
  case "$st" in sleeping|failed) echo "$(date +%T) gate $st"; exit 1;; esac
  sleep 30
done
echo "$(date +%T) ready; fetching $WF"
curl -s -m 30 -X POST -H 'Content-Type: application/json' -d "{\"workflows\":[\"$WF\"]}" "$GATE_URL/_gate/fetch"; echo
for i in $(seq 1 60); do
  sleep 20
  f=$(curl -s -m 10 "$GATE_URL/_gate/status" | "$PY" -c "import json,sys; m=json.load(sys.stdin)['models']; print(len(m['fetching']), m['fetch_error'] or '-', ','.join(m['on_demand']))")
  case "$f" in 0\ -*) echo "$(date +%T) fetch done: $f"; exit 0;; esac
done
echo "fetch timeout: $f"; exit 1
