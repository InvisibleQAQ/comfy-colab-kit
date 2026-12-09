#!/usr/bin/env bash
# Keep the SSH tunnel to ComfyUI (127.0.0.1:18188 -> VM :8188) up while $KIT_RUN_DIR/TUNNEL_ON exists.
#
# start: mkdir -p outputs/_run && touch outputs/_run/TUNNEL_ON
#        bash .claude/skills/h3-video-remake/scripts/tunnel_loop.sh > outputs/_run/tunnel.log 2>&1 &
# stop:  rm outputs/_run/TUNNEL_ON, then kill the ssh process (the loop ends when ssh exits).
#        Stop the loop BEFORE POST /_gate/stop (see docs/STUDIO.md).
#
# Only dials `colab ssh` while the gate reports a live VM: with no VM, `colab ssh -s comfy` auto-creates a CPU
# runtime named comfy, which the next G4 wake then lands on (2026-11-22).
# Re-streams the public key into the container when its tmpfs /tmp lost it (container recreated).
#
# env: KIT_RUN_DIR (default <repo>/outputs/_run), GATE_URL (http://localhost:8080), GATE_CONTAINER (comfy-gate-local),
#      KIT_SSH_KEY (~/.ssh/id_ed25519), TUNNEL_PORT (18188), COLAB_SESSION (comfy)
export MSYS_NO_PATHCONV=1
PY=$(command -v python3 || command -v python)  # macOS has no `python`
REPO="$(cd "$(dirname "$0")/../../../.." && pwd)"
RUN_DIR="${KIT_RUN_DIR:-$REPO/outputs/_run}"
GATE_URL="${GATE_URL:-http://localhost:8080}"
CT="${GATE_CONTAINER:-comfy-gate-local}"
KEY="${KIT_SSH_KEY:-$HOME/.ssh/id_ed25519}"
PORT="${TUNNEL_PORT:-18188}"
SESSION="${COLAB_SESSION:-comfy}"
FLAG="$RUN_DIR/TUNNEL_ON"

[ -f "$KEY" ] && [ -f "$KEY.pub" ] || { echo "no ssh key at $KEY (ssh-keygen -t ed25519)"; exit 1; }
while [ -f "$FLAG" ]; do
  st=$(curl -s -m 10 "$GATE_URL/_gate/status" | "$PY" -c "import json,sys; print(json.load(sys.stdin)['state'])" 2>/dev/null)
  case "$st" in
    installing|downloading|booting|smoke_testing|ready) ;;
    *) sleep 20; continue;;
  esac
  docker exec "$CT" sh -c 'test -s /tmp/kit_ed25519.pub' || docker exec -i "$CT" sh -c 'cat > /tmp/kit_ed25519.pub' < "$KEY.pub"
  ssh -i "$KEY" -o IdentitiesOnly=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
    -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes \
    -o "ProxyCommand=docker exec -i $CT colab ssh --proxy-mode -s $SESSION -i /tmp/kit_ed25519.pub" \
    -N -L "127.0.0.1:$PORT:127.0.0.1:8188" root@colab-runtime
  echo "$(date +%T) tunnel exited $? (gate $st)"
  [ -f "$FLAG" ] && sleep 5
done
echo "loop stopped"
