"""Gemini generateContent for both configured analysis channels."""
from aiohttp import web

from .inputs import AUDIO, IMAGES, asset, fields
from .upstream import fetch


async def analyze(cfg, data):
    fields(data, ["prompt"], ["media"])
    parts = []
    if "media" in data:
        mime, encoded, _ = asset(data["media"], IMAGES | AUDIO | {"video/mp4"})
        parts.append({"inlineData": {"mimeType": mime, "data": encoded}})
    parts.append({"text": data["prompt"]})
    result = await fetch(f"{cfg['BASE_URL']}/v1beta/models/{cfg['MODEL']}:generateContent",
                         headers={"x-goog-api-key": cfg["key"]},
                         json={"contents": [{"role": "user", "parts": parts}]})
    output = result["candidates"][0]["content"]["parts"]
    text = "".join(p.get("text", "") for p in output if not p.get("thought")).strip()
    if not text or cfg["BASE_URL"] in text:
        raise ValueError
    return web.Response(text=text)
