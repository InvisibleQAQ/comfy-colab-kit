"""Owner-only MiniMax-H3 adapter. The gateway never sends this key to the VM or browser."""
from __future__ import annotations

import base64
import binascii
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web

from .auth import IDENT
from .config import Settings, read_secret_file

PREFIX = "/_gate/h3-api"
TASK_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
TUNNEL_ORIGINS = {"http://127.0.0.1:18188", "http://localhost:18188"}
ROLES = {"first_frame": "image", "last_frame": "image", "reference_image": "image",
         "reference_video": "video", "reference_audio": "audio"}
MIMES = {"image/png", "image/jpeg", "image/webp", "video/mp4", "video/quicktime",
         "audio/mpeg", "audio/wav", "audio/mp4", "audio/flac"}
RATIOS = {"16:9", "9:16", "1:1", "4:3", "3:4", "21:9", "adaptive"}
DEFAULT_RESOLUTION = "480P"
RESOLUTIONS = (DEFAULT_RESOLUTION, "768P", "2K")
TASK_STATES = {"submitting", "submitted", "pending", "queued", "running", "succeeded",
               "failed", "cancelled", "submission_unknown"}
FAILURE_CODES = {"invalid_input", "unsupported_format", "content_policy", "rate_limited",
                 "insufficient_quota", "timeout", "generation_failed"}


def _key(settings: Settings) -> str:
    try:
        key = read_secret_file(settings.h3_api_key_file)
        return key if key.isascii() and key.isprintable() and " " not in key else ""
    except (OSError, UnicodeError):
        return ""


def _endpoint(settings: Settings) -> str:
    """Only the gate operator can configure the HTTPS video collection URL."""
    try:
        url = read_secret_file(settings.h3_api_url_file).rstrip("/")
        parts = urlsplit(url)
        if (parts.scheme == "https" and parts.hostname and parts.port != 0
                and parts.username is None and not re.search(r"[\s\\?#]", url)):
            return url
    except (OSError, ValueError):
        pass
    return ""


def configured(settings: Settings) -> bool:
    return bool(_key(settings) and _endpoint(settings))


def video_payload(data: dict) -> dict:
    """Accept only the Studio subset, with inline data and no caller-controlled destinations."""
    if not isinstance(data, dict) or set(data) - {"prompt", "duration", "ratio", "assets", "resolution"}:
        raise ValueError("视频生成参数无效")
    resolution = data.get("resolution", DEFAULT_RESOLUTION)
    if not isinstance(resolution, str) or resolution not in RESOLUTIONS:
        raise ValueError("输出清晰度仅支持 " + "、".join(RESOLUTIONS))
    prompt, duration, ratio = (data.get(k) for k in ("prompt", "duration", "ratio"))
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 20000:
        raise ValueError("画面描述需要 1–20000 个字符")
    if type(duration) is not int or not 4 <= duration <= 15:
        raise ValueError("时长必须是 4–15 之间的整数秒")
    if not isinstance(ratio, str) or ratio not in RATIOS:
        raise ValueError("不支持这个画幅")
    assets = data.get("assets", [])
    if not isinstance(assets, list) or len(assets) > 15:
        raise ValueError("素材列表无效")
    counts = Counter()
    for item in assets:
        if not isinstance(item, dict) or set(item) != {"role", "url"}:
            raise ValueError("素材格式无效")
        role, url = item["role"], item["url"]
        if not isinstance(role, str) or role not in ROLES or not isinstance(url, str):
            raise ValueError("素材类型无效")
        counts[role] += 1
        header, _, encoded = url.partition(",")
        mime = header.removeprefix("data:").removesuffix(";base64")
        if (mime not in MIMES or header != f"data:{mime};base64"
                or not mime.startswith(ROLES[role] + "/") or not encoded):
            raise ValueError("素材格式不支持，请检查图片、视频或音频文件类型")
        try:
            base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("素材编码无效") from None
    if counts["first_frame"] or counts["last_frame"]:
        if (counts["first_frame"] != 1 or counts["last_frame"] > 1 or ratio != "adaptive"
                or len(assets) != 1 + counts["last_frame"]):
            raise ValueError("首尾帧需要首帧和自适应画幅，不能与参考素材混用")
    elif counts["reference_audio"] and not (counts["reference_image"] or counts["reference_video"]):
        raise ValueError("参考声音需要搭配参考图片或视频")
    if counts["reference_image"] > 9 or counts["reference_video"] > 3 or counts["reference_audio"] > 3:
        raise ValueError("最多 9 张参考图、3 段视频和 3 段音频")
    return {**data, "model": "MiniMax-H3", "resolution": resolution}


def _reply(headers, http_status=200, **data):
    return web.json_response(data, headers=headers, status=http_status)


async def _relay(request, endpoint, key, headers, suffix, payload):
    # Do not retry POSTs, follow redirects, forward cookies, or echo upstream bodies/headers.
    # Submissions can take minutes to return a task ID; total leaves room for uploading references.
    timeout = aiohttp.ClientTimeout(total=360, sock_connect=15, sock_read=300)
    stream = None
    try:
        async with aiohttp.ClientSession(timeout=timeout) as client:
            async with client.request(request.method, endpoint + suffix, json=payload, allow_redirects=False,
                                      headers={"Authorization": "Bearer " + key}) as resp:
                task = resp.headers.get("X-Media-Task-ID", "")
                retry = resp.headers.get("Retry-After", "")
                if retry.isdigit():
                    headers["Retry-After"] = retry
                if not 200 <= resp.status < 300:
                    if not suffix and TASK_ID.fullmatch(task):
                        return _reply(headers, 202, id=task, status="submission_unknown")
                    code = resp.status if 400 <= resp.status < 600 else 502
                    return _reply(headers, code, message=f"视频请求失败 (HTTP {resp.status})")
                if suffix.endswith("/content"):
                    if resp.content_type != "video/mp4":
                        return _reply(headers, 502, message="尚未收到 MP4 文件")
                    stream = web.StreamResponse(headers={**headers, "Content-Type": "video/mp4"})
                    if resp.content_length is not None:
                        stream.content_length = resp.content_length
                    await stream.prepare(request)
                    async for chunk in resp.content.iter_chunked(256 * 1024):
                        await stream.write(chunk)
                    await stream.write_eof()
                    return stream
                try:
                    result = await resp.json(content_type=None)
                except (ValueError, UnicodeError):
                    result = {}
                if not isinstance(result, dict):
                    result = {}
                task_id = result.get("id") or task or request.match_info.get("task", "")
                if not isinstance(task_id, str) or not TASK_ID.fullmatch(task_id):
                    return _reply(headers, 502, message="未收到任务编号，请先核对用量")
                state = result.get("status")
                if not isinstance(state, str) or state not in TASK_STATES:
                    state = "submission_unknown"
                failure = result.get("failure_code")
                if not isinstance(failure, str) or failure not in FAILURE_CODES:
                    failure = "generation_failed" if state == "failed" else ""
                return _reply(headers, resp.status, id=task_id, status=state,
                              failure_code=failure,
                              result_available=result.get("result_available") is True,
                              cancellable=result.get("cancellable") is True)
    except (aiohttp.ClientError, TimeoutError):
        if stream is not None and stream.prepared:
            raise
        return _reply(headers, 502, message="连接中断，请先核对已有任务")


def install(router, settings: Settings, studio: Path):
    async def page(request):
        return web.FileResponse(Path(__file__).parent / "web/studio.html", headers={"Cache-Control": "no-store"})

    async def asset(request):
        return web.FileResponse(studio / request.match_info["file"], headers={"Cache-Control": "no-cache"})

    async def handler(request):
        origin = request.headers.get("Origin")
        headers = {"Cache-Control": "no-store", "Vary": "Origin"}
        if not request[IDENT].is_owner:
            return _reply(headers, 403, message="只有网关所有者可以使用 MiniMax H3")
        if settings.auth_disabled and request.url.host not in {"localhost", "127.0.0.1", "::1"}:
            return _reply(headers, 403, message="本地模式请通过 localhost 访问网关")
        if settings.auth_disabled and origin in TUNNEL_ORIGINS:
            headers.update({"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, POST",
                            "Access-Control-Allow-Headers": "Content-Type, X-Kit-Studio",
                            "Access-Control-Expose-Headers": "Retry-After"})
        elif origin and origin not in {f"{request.scheme}://{request.host}", f"https://{settings.public_host}"}:
            return _reply(headers, 403, message="请从网关打开视频工作室")
        if request.method == "OPTIONS":
            return web.Response(status=204, headers=headers)
        if request.headers.get("X-Kit-Studio") != "1":
            return _reply(headers, 403, message="需要 Studio 请求头")
        if request.path == PREFIX:
            return _reply(headers, enabled=configured(settings), default_backend=settings.studio_default_backend)
        key, endpoint = _key(settings), _endpoint(settings)
        if not key or not endpoint:
            return _reply(headers, 503, message="MiniMax H3 暂不可用，请联系网关管理员")
        task = request.match_info.get("task")
        if task and not TASK_ID.fullmatch(task):
            return _reply(headers, 400, message="任务编号无效")
        suffix = f"/{task}" if task else ""
        if request.path.endswith("/content"):
            suffix += "/content"
        elif request.path.endswith("/cancel"):
            suffix += "/cancel"
        payload = None
        if not task:
            if request.content_type != "application/json":
                return _reply(headers, 415, message="需要 JSON 请求体")
            try:
                payload = video_payload(await request.json())
            except web.HTTPRequestEntityTooLarge:
                return _reply(headers, 413, message="请求超过网关 64 MiB 限制，请缩小素材")
            except (json.JSONDecodeError, UnicodeError, RecursionError):
                return _reply(headers, 400, message="无效的 JSON 请求")
            except ValueError as e:
                return _reply(headers, 400, message=str(e))
        return await _relay(request, endpoint, key, headers, suffix, payload)

    router.add_get("/_gate/studio", page)
    router.add_get(r"/_gate/studio/{file:studio\.css|studio\.js|patch\.js|queue\.js|h3-api\.js}", asset)
    for method, route in [("GET", ""), ("POST", "/videos"), ("GET", "/videos/{task}"),
                          ("GET", "/videos/{task}/content"), ("POST", "/videos/{task}/cancel")]:
        router.add_route(method, PREFIX + route, handler)
        router.add_options(PREFIX + route, handler)
