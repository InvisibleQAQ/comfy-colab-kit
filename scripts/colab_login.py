"""One-off Colab OAuth login that persists inside the container.

google-colab-cli 0.8 stores its token in the OS keyring; the gate container has none,
so `colab sessions` would ask to sign in on every call. The CLI still reads the legacy
file ~/.config/colab-cli/token.json (HOME=/data/home -> ./data on the host), and only
deletes it after a successful keyring save, so writing it once is enough.
Never prints the token.

usage (local Docker gate, see docs/DEPLOY_LOCAL.md):
  cp scripts/colab_login.py data/
  docker exec -it comfy-gate-local python /data/colab_login.py      # Git Bash: prefix MSYS_NO_PATHCONV=1
Open the printed Google URL, tick every permission, paste the code back. Check with `colab sessions`.
"""
import json
import os
import sys
from importlib import resources

from colab_cli import auth

cfg = json.loads(resources.files("colab_cli").joinpath("oauth_config.json").read_text())
try:
    creds = auth._run_remote_flow(cfg)
except Warning as w:  # oauthlib raises this when Google grants fewer scopes than requested
    missing = sorted(set(getattr(w, "old_scope", None) or []) - set(getattr(w, "new_scope", None) or []))
    print("\n授权不完整：Google 只授予了部分权限，缺少：", file=sys.stderr)
    for s in missing:
        print("  - " + s, file=sys.stderr)
    print("请重新运行本命令，在 Google 授权页勾选全部权限（Select all / 全选），"
          "尤其是 Colaboratory、Google Cloud 和 Google Drive 那几项。", file=sys.stderr)
    sys.exit(2)
path = auth.LEGACY_TOKEN_PATH
os.makedirs(os.path.dirname(path), exist_ok=True)
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.write(creds.to_json())
print(f"\nOK: token saved to {path} (not printed).")
