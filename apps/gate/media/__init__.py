"""Owner-only local media operations. Never expose a generic proxy or config reader."""
from pathlib import Path

import aiohttp
from aiohttp import web

from ..auth import IDENT
from . import ask, autodl, config, image, speech
from .inputs import InvalidInput
from .upstream import ProviderError

PREFIX = "/_gate/media"
ACTIONS = {
    "gemini": ("gemini", ask.analyze),
    "qwen": ("qwen", ask.analyze),
    "image": ("image", image.generate),
    "speech": ("speech", speech.synthesize),
    "voices": ("speech", speech.voices),
    "autodl": ("autodl", autodl.submit),
    "autodl-result": ("autodl", autodl.result),
}


def error(status, message):
    return web.json_response({"error": message}, status=status, headers={"Cache-Control": "no-store"})


def install(router, settings):
    async def handler(request):
        if (not settings.auth_disabled or not request[IDENT].is_owner
                or request.url.host not in {"127.0.0.1", "localhost", "::1"}
                or "Origin" in request.headers or request.headers.get("X-Kit-Media") != "1"):
            return error(403, "Local owner access required")
        if not settings.media_config_file:
            return error(503, "Media configuration unavailable")
        path = Path(settings.media_config_file)
        try:
            values = config.load(path)
        except (OSError, ValueError):
            return error(503, "Media configuration unavailable")
        action = request.match_info.get("action")
        if action is None:
            ready = {name: bool(config.provider(path, values, name)) for name in config.PREFIXES}
            return web.json_response(ready, headers={"Cache-Control": "no-store"})
        if action not in ACTIONS:
            return error(404, "Unknown media operation")
        if request.content_type != "application/json":
            return error(415, "Expected JSON")
        try:
            data = await request.json()
        except web.HTTPRequestEntityTooLarge:
            return error(413, "Maximum request size is 64 MiB")
        except (ValueError, RecursionError):
            return error(400, "Invalid JSON")
        if not isinstance(data, dict):
            return error(400, "Expected an object")
        provider, run = ACTIONS[action]
        cfg = config.provider(path, values, provider)
        if not cfg:
            return error(503, "Provider unavailable")
        try:
            response = await run(cfg, data)
            if cfg["key"].encode() in response.body:
                return error(502, "Invalid provider response")
        except InvalidInput:
            return error(400, "Invalid media parameters")
        except ProviderError as exc:
            return error(502, f"Provider HTTP {exc.status}")
        except (aiohttp.ClientError, OSError, ValueError, TypeError, LookupError, AttributeError, RecursionError):
            return error(502, "Provider unavailable or invalid response")
        response.headers["Cache-Control"] = "no-store"
        return response

    router.add_get(PREFIX, handler)
    router.add_post(PREFIX + "/{action}", handler)
