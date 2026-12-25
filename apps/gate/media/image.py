"""Generate an image or edit one reference via the configured Images API."""
import base64
import re

from aiohttp import FormData, web

from .inputs import IMAGES, InvalidInput, asset, fields
from .upstream import download, fetch


async def generate(cfg, data):
    fields(data, ["prompt"], ["size", "reference"])
    size = data.get("size", "1024x1024")
    if not re.fullmatch(r"auto|[1-9]\d{2,3}x[1-9]\d{2,3}", size):
        raise InvalidInput
    url = cfg["BASE_URL"] + "/images/"
    headers = {"Authorization": "Bearer " + cfg["key"]}
    body = {"model": cfg["MODEL"], "prompt": data["prompt"], "size": size}
    if "reference" in data:
        mime, _, raw = asset(data["reference"], IMAGES)
        form = FormData(body)
        form.add_field("image", raw, filename="ref." + mime.split("/")[1], content_type=mime)
        result = await fetch(url + "edits", headers=headers, data=form)
    else:
        result = await fetch(url + "generations", headers=headers, json={**body, "n": 1})
    item = result["data"][0]
    raw = (base64.b64decode(item["b64_json"], validate=True) if item.get("b64_json")
           else await download(item["url"]))
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif raw.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        raise ValueError
    return web.Response(body=raw, content_type=mime)
