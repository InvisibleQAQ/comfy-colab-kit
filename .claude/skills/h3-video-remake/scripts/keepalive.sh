#!/usr/bin/env bash
# Touch the gate every 3 min while $KIT_RUN_DIR/KEEPALIVE_ON exists, so jobs sent through the SSH tunnel (which the
# gate cannot see) do not end in auto:idle. Only the catch-all route (/queue) calls Session.touch(); /_gate/* does not.
#
# start: mkdir -p outputs/_run && touch outputs/_run/KEEPALIVE_ON
#        bash .claude/skills/h3-video-remake/scripts/keepalive.sh > /dev/null 2>&1 &
# stop:  rm outputs/_run/KEEPALIVE_ON   (exits within 3 min)
REPO="$(cd "$(dirname "$0")/../../../.." && pwd)"
RUN_DIR="${KIT_RUN_DIR:-$REPO/outputs/_run}"
GATE_URL="${GATE_URL:-http://localhost:8080}"
FLAG="$RUN_DIR/KEEPALIVE_ON"
while [ -f "$FLAG" ]; do curl -s -m 10 -o /dev/null "$GATE_URL/queue"; sleep 180; done
echo "keepalive stopped"
