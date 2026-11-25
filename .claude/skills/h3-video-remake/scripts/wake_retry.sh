#!/usr/bin/env bash
# Wake the gate and retry until it gets past allocating (G4 capacity 503s cost nothing), then print the Colab
# session so you can confirm "Hardware: G4" (twice at night Colab assigned a CPU VM for the G4 profile).
# Ask the user before running this: the G4 bills about 10 CU/h.
#
# usage: bash .claude/skills/h3-video-remake/scripts/wake_retry.sh [tries=20] [profile=minimax-h3-video-full]
export MSYS_NO_PATHCONV=1
GATE_URL="${GATE_URL:-http://localhost:8080}"
CT="${GATE_CONTAINER:-comfy-gate-local}"
TRIES="${1:-20}"
PROFILE="${2:-minimax-h3-video-full}"
state() { curl -s -m 10 "$GATE_URL/_gate/status" | python -c "import json,sys; print(json.load(sys.stdin)['state'])"; }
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
      sleep 30; docker exec "$CT" colab sessions 2>&1 | grep -v Warning | tail -3; exit 0;;
  esac
  sleep 120
done
echo "gave up"; exit 1
