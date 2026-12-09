#!/usr/bin/env bash
# Wake the gate and retry until it gets past allocating (capacity 503s cost nothing). Each wake already walks the
# COLAB_ACCELERATOR fallback list (G4, then H100 or A100 80 GB); this loop only retries when none was free. Then it
# prints the assigned GPU and the Colab session, so you can confirm real GPU hardware (twice at night Colab assigned
# a CPU VM for the G4 profile).
# Ask the user before running this: the G4 bills about 10 CU/h.
#
# usage: bash .claude/skills/h3-video-remake/scripts/wake_retry.sh [tries=20] [profile=minimax-h3-video-full]
export MSYS_NO_PATHCONV=1
PY=$(command -v python3 || command -v python)  # macOS has no `python`
GATE_URL="${GATE_URL:-http://localhost:8080}"
CT="${GATE_CONTAINER:-comfy-gate-local}"
TRIES="${1:-20}"
PROFILE="${2:-minimax-h3-video-full}"
state() { curl -s -m 10 "$GATE_URL/_gate/status" | "$PY" -c "import json,sys; print(json.load(sys.stdin)['state'])"; }
for i in $(seq 1 "$TRIES"); do
  st=$(state)
  if [ "$st" = "sleeping" ] || [ "$st" = "failed" ]; then
    echo "$(date +%T) try $i: wake $PROFILE"
    curl -s -m 20 -X POST -H 'Content-Type: application/json' -d "{\"profile\":\"$PROFILE\"}" "$GATE_URL/_gate/wake"; echo
  fi
  sleep 60
  st=$(state)
  echo "$(date +%T) state=$st"
  case "$st" in
    installing|downloading|booting|smoke_testing|ready)
      curl -s -m 10 "$GATE_URL/_gate/status" | "$PY" -c "import json,sys; print('accelerator:', json.load(sys.stdin).get('accelerator') or '?')"
      sleep 30; docker exec "$CT" colab sessions 2>&1 | grep -v Warning | tail -3; exit 0;;
  esac
  sleep 120
done
echo "gave up"; exit 1
