"""Read only media settings, including rotated key files, for one request."""
import re
from pathlib import Path
from urllib.parse import urlsplit

PREFIXES = {"gemini": "GEMINI", "qwen": "BAI_LIAN", "image": "GPT_IMAGE",
            "speech": "AZURE", "autodl": "AUTODL"}
MEDIA_KEYS = tuple(p + "_" for p in PREFIXES.values())


def load(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        name, sep, value = line.strip().removeprefix("export ").partition("=")
        if sep and name.strip().startswith(MEDIA_KEYS):
            values[name.strip()] = value.split(" #", 1)[0].strip().strip("\"'")
    return values


def provider(path: Path, values: dict, name: str) -> dict | None:
    prefix = PREFIXES[name] + "_"
    cfg = {k.removeprefix(prefix): v for k, v in values.items() if k.startswith(prefix)}
    field = {"speech": "KEY", "autodl": "TOKEN"}.get(name, "API_KEY")
    try:
        if cfg.get(field + "_FILE"):
            key = (path.parent / cfg[field + "_FILE"]).read_text(encoding="utf-8").strip()
        else:  # Older local configurations store the value in the private file itself.
            key = cfg.get(field, "")
        if not key or not key.isascii() or not key.isprintable():
            return None
        if name == "speech":
            if not re.fullmatch(r"[a-z0-9-]+", cfg.get("REGION", "")):
                return None
        elif name != "autodl":
            url = cfg.get("BASE_URL", "").rstrip("/")
            parts = urlsplit(url)
            if (parts.scheme != "https" or not parts.hostname or parts.username is not None
                    or parts.port == 0 or re.search(r"[\s\\?#]", url) or not cfg.get("MODEL")):
                return None
            if name != "image" and cfg.get("PROTOCOL", "").upper() != "GEMINI":
                return None
            cfg["BASE_URL"] = url
    except (OSError, ValueError):
        return None
    return {**cfg, "key": key}
