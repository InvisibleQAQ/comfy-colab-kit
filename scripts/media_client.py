"""File and HTTP transport for the local gate. No SDK or provider credentials."""
import base64
import json
import os
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

GATE = "http://127.0.0.1:8080/_gate/media"
MIME = {".mp4": "video/mp4", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4",
        ".aac": "audio/aac", ".flac": "audio/flac", ".ogg": "audio/ogg", ".png": "image/png",
        ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


def inline(filename):
    path = Path(filename)
    mime = MIME.get(path.suffix.lower())
    if not mime:
        raise SystemExit("Unsupported media format")
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def request(action="", data=None):
    # Claude Code may require its loopback proxy even for localhost.
    proxy = os.getenv("http_proxy") or os.getenv("HTTP_PROXY", "")
    local = urlsplit(proxy).hostname in ("127.0.0.1", "localhost", "::1")
    args = ["curl", "-q", "-sS", "--max-time", "1900", "--noproxy", "" if local else "*",
            "-H", "X-Kit-Media: 1", "-w", "%{http_code}"]
    body = None
    if data is not None:
        args.extend(["-H", "Content-Type: application/json", "--data-binary", "@-"])
        body = json.dumps(data, ensure_ascii=False).encode()
    result = subprocess.run([*args, GATE + ("/" + action if action else "")], input=body,
                            env={**os.environ, "http_proxy": proxy if local else ""}, capture_output=True)
    if result.returncode:
        raise SystemExit("Gate connection failed. Check task status before resubmitting.")
    raw, status = result.stdout[:-3], result.stdout[-3:]
    if status != b"200":
        raise SystemExit(f"Media gate HTTP {status.decode()}. Check configuration, inputs and existing tasks.")
    return raw


def save(path, raw):
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(raw)
    print(f"Saved {len(raw)} bytes to {out}")


def ask(channel, media, prompt, out):
    data = {"prompt": Path(prompt).read_text(encoding="utf-8")}
    if media:
        data["media"] = inline(media)
    save(out, request(channel, data))
