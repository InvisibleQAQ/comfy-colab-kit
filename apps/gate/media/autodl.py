"""One AutoDL workflow. Only return a task ID, a state or the finished MP4."""
import re

from aiohttp import web

from .inputs import AUDIO, IMAGES, InvalidInput, asset, fields
from .upstream import download, fetch

API = "https://www.autodl.art/api/v1/comfyui/comfyui_workflow"
WORKFLOW = "minimax_h3_zm_u24"
TASK = re.compile(r"[\da-fA-F]{8}(?:-[\da-fA-F]{4}){3}-[\da-fA-F]{12}")


async def call(cfg, path, **body):
    result = await fetch(API + "/" + path, method="POST" if body else "GET",
                         headers={"Authorization": cfg["key"], "User-Agent": "Mozilla/5.0"}, **body)
    if result["code"] != "Success":
        raise ValueError
    return result["data"]


async def submit(cfg, data):
    duration = data.get("duration")
    if type(duration) is not int or not 4 <= duration <= 15 or type(data.get("seed", 0)) is not int:
        raise InvalidInput
    if data.get("resolution") not in ("768p横", "768p竖"):
        raise InvalidInput
    if not isinstance(data.get("prompt"), str) or not data["prompt"].strip():
        raise InvalidInput
    for key in data.keys() - {"duration", "seed", "resolution", "prompt"}:
        if not re.fullmatch(r"ref_(image_[0-8]|audio_[0-2])", key) or not isinstance(data[key], str):
            raise InvalidInput
        asset(data[key], IMAGES if "image" in key else AUDIO)
    task = (await call(cfg, WORKFLOW, json=data))["task_id"]
    if not TASK.fullmatch(task):
        raise ValueError
    return web.json_response({"task_id": task})


async def result(cfg, data):
    fields(data, ["task_id"], ["download"])
    if not TASK.fullmatch(data["task_id"]) or data.get("download", "mp4") != "mp4":
        raise InvalidInput
    task = await call(cfg, "result/" + data["task_id"])
    status = task["status"]
    if status not in ("QUEUED", "RUNNING", "SUCCESS", "FAILED"):
        raise ValueError
    if "download" not in data:
        return web.json_response({"status": status})
    if status != "SUCCESS":
        raise ValueError
    for item in task["results"]:
        if item.get("type") == "video" or item["url"].split("?")[0].endswith(".mp4"):
            video = await download(item["url"])
            if video[4:8] != b"ftyp":
                raise ValueError
            return web.Response(body=video, content_type="video/mp4")
    raise ValueError
