"""The Studio gateway has no reason to wake Colab or contact an actual model in these tests."""
from contextlib import asynccontextmanager

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from gate import h3_api
from gate.app import SESSION
from gate.state import State
from tests.test_app import client

BASE = "/_gate/h3-api"
VIDEOS = BASE + "/videos"
TASK = "10000000-0000-0000-0000-000000000001"
HEADERS = {"X-Kit-Studio": "1"}
BODY = {"prompt": "street", "duration": 5, "ratio": "16:9"}
IMAGE = {"role": "reference_image", "url": "data:image/png;base64,YQ=="}
VIDEO = {"role": "reference_video", "url": "data:video/mp4;base64,Yg=="}
FIRST = {**IMAGE, "role": "first_frame"}
LAST = {**IMAGE, "role": "last_frame"}


@asynccontextmanager
async def gate(tmp_path, **env):
    path = tmp_path / "secret"
    path.write_text("test-only")
    endpoint = tmp_path / "url"
    endpoint.write_text("https://api.vendor.example/v1/videos/")
    c, app = await client(tmp_path, H3_API_KEY_FILE=str(path), H3_API_URL_FILE=str(endpoint), **env)
    try:
        yield c
        assert app[SESSION].machine.state == State.SLEEPING
    finally:
        await c.close()


async def test_studio_without_colab(tmp_path):
    async with gate(tmp_path, WAKE_ON_VISIT="true") as c:
        for path in ["/_gate/studio", *("/_gate/studio/" + name for name in
                     ["studio.js", "h3-api.js", "patch.js", "queue.js", "studio.css"])]:
            res = await c.get(path)
            assert res.status == 200
            text = await res.text()
            assert "test-only" not in text and "vendor.example" not in text
            if path.endswith("studio.js"):
                assert "MiniMax H3" in text
        assert await (await c.get(BASE, headers=HEADERS)).json() == {"enabled": True, "default_backend": "api"}
        (tmp_path / "secret").unlink()
        assert await (await c.get(BASE, headers=HEADERS)).json() == {"enabled": False, "default_backend": "api"}
        assert (await c.post(VIDEOS, headers=HEADERS, json=BODY)).status == 503


async def test_private_endpoint_and_wake_page(tmp_path):
    async with gate(tmp_path) as c:
        html = await (await c.get("/")).text()
        assert "MiniMax H3" in html and '"h3_api": true' in html
        assert "vendor.example" not in html and "test-only" not in html
        for url in ["", "http://api.vendor.example/videos", "https://user@api.vendor.example/videos",
                    "https://api.vendor.example:bad/videos",
                    "https://api.vendor.example/videos?token=value", "https://api.vendor.example/videos#part"]:
            (tmp_path / "url").write_text(url)
            assert not (await (await c.get(BASE, headers=HEADERS)).json())["enabled"]
            r = await c.post(VIDEOS, headers=HEADERS, json=BODY)
            message = (await r.json())["message"]
            assert r.status == 503 and "MiniMax H3" in message and "vendor.example" not in message


async def test_agent_only_sees_public_task_fields(tmp_path, monkeypatch):
    async def source(req):
        return web.json_response({"id": TASK, "status": "failed", "failure_code": "VENDOR.100",
                                  "message": "vendor.example", "url": "https://vendor.example/video"},
                                 headers={"X-Vendor": "vendor.example"})

    fake = web.Application()
    fake.router.add_get("/videos/" + TASK, source)
    token = tmp_path / "gate-token"
    token.write_text("local-test-token")
    async with TestServer(fake) as server, gate(tmp_path, AGENT_TOKEN_FILE=str(token)) as c:
        monkeypatch.setattr(h3_api, "_endpoint", lambda settings: str(server.make_url("/videos")))
        r = await c.get(VIDEOS + "/" + TASK, headers={**HEADERS, "Authorization": "Bearer local-test-token"})
        assert r.status == 200 and "X-Vendor" not in r.headers
        assert await r.json() == {"id": TASK, "status": "failed", "failure_code": "generation_failed",
                                  "cancellable": False, "result_available": False}


async def test_owner_and_origin(tmp_path):
    async with gate(tmp_path, OWNER_EMAILS="owner@example.com") as c:
        assert (await c.get(BASE, headers=HEADERS)).status == 403
        assert (await c.post(VIDEOS, headers=HEADERS, json=BODY)).status == 403
    async with gate(tmp_path) as c:
        assert (await c.post(VIDEOS, json=BODY)).status == 403
        assert (await c.post(VIDEOS, headers=HEADERS, data="{}")).status == 415
        assert (await c.get(VIDEOS + "/non-task", headers=HEADERS)).status == 400
        for origin in ["https://example.org", "null", "http://127.0.0.1:19999"]:
            r = await c.post(VIDEOS, json=BODY, headers={**HEADERS, "Origin": origin})
            assert r.status == 403 and "Access-Control-Allow-Origin" not in r.headers
        for origin in h3_api.TUNNEL_ORIGINS:
            r = await c.options(VIDEOS, headers={"Origin": origin})
            assert r.status == 204 and r.headers["Access-Control-Allow-Origin"] == origin
            assert "X-Kit-Studio" in r.headers["Access-Control-Allow-Headers"]


@pytest.mark.parametrize("changes", [
    {"duration": 3}, {"duration": 16}, {"duration": 5.5}, {"prompt": " "}, {"ratio": "3:2"},
    {"model": "other"}, {"resolution": "1080P"}, {"resolution": "4K"}, {"resolution": []},
    {"assets": [FIRST]}, {"assets": [LAST], "ratio": "adaptive"},
    {"assets": [FIRST, IMAGE], "ratio": "adaptive"}, {"assets": [VIDEO] * 4},
    {"assets": [{**IMAGE, "url": "https://example.org/media.png"}]}, {"assets": [{**VIDEO, "role": "first_frame"}]},
    {"assets": [{**IMAGE, "url": "data:image/png;base64,??"}]}, {"assets": [{"role": "anchor"}]},
])
def test_reject_invalid_video(changes):
    with pytest.raises(ValueError):
        h3_api.video_payload({**BODY, **changes})


async def test_studio_can_default_to_colab(tmp_path):
    async with gate(tmp_path, STUDIO_DEFAULT_BACKEND="colab") as c:
        assert await (await c.get(BASE, headers=HEADERS)).json() == {"enabled": True, "default_backend": "colab"}


def test_adaptive_frames():
    data = {**BODY, "assets": [FIRST, LAST], "ratio": "adaptive"}
    assert h3_api.video_payload(data) == {**data, "model": "MiniMax-H3", "resolution": "480P"}


@pytest.mark.parametrize("resolution", [None, "480P", "768P", "2K"])
async def test_round_trip(tmp_path, monkeypatch, resolution):
    calls = []
    data = {**BODY, "assets": [IMAGE, VIDEO]}
    if resolution is not None:
        data["resolution"] = resolution

    async def provider(req):
        assert req.headers["Authorization"] == "Bearer test-only"
        assert "Cookie" not in req.headers
        calls.append((req.method, req.path))
        if req.path == "/videos":
            assert await req.json() == {**data, "model": "MiniMax-H3", "resolution": resolution or "480P"}
            return web.json_response({"id": TASK, "status": "submitted", "private": "test-only"}, status=202)
        if req.path.endswith("/cancel"):
            return web.json_response({"id": TASK, "status": "cancelled"})
        if req.path.endswith("/content"):
            return web.Response(body=b"mp4" * 100000, content_type="video/mp4")
        return web.json_response({"id": TASK, "status": "succeeded", "result_available": True})

    fake = web.Application()
    fake.router.add_route("*", "/{path:.*}", provider)
    async with TestServer(fake) as server, gate(tmp_path) as c:
        monkeypatch.setattr(h3_api, "_endpoint", lambda settings: str(server.make_url("/videos")))
        r = await c.post(VIDEOS, headers=HEADERS, json=data)
        assert r.status == 202 and "test-only" not in await r.text()
        assert (await r.json())["id"] == TASK
        target = VIDEOS + "/" + TASK
        assert (await (await c.get(target, headers=HEADERS)).json())["result_available"]
        video = await c.get(target + "/content", headers=HEADERS)
        assert video.content_type == "video/mp4" and await video.read() == b"mp4" * 100000
        assert (await (await c.post(target + "/cancel", headers=HEADERS)).json())["status"] == "cancelled"
    assert calls == [("POST", "/videos"), ("GET", "/videos/" + TASK), ("GET", "/videos/" + TASK + "/content"),
                     ("POST", "/videos/" + TASK + "/cancel")]


async def test_ambiguous_submission_never_retried(tmp_path, monkeypatch):
    calls = []

    async def provider(req):
        calls.append(req.path)
        return web.Response(status=503, text="test-only", headers={"X-Media-Task-ID": TASK, "Retry-After": "30"})

    fake = web.Application()
    fake.router.add_post("/videos", provider)
    async with TestServer(fake) as server, gate(tmp_path) as c:
        monkeypatch.setattr(h3_api, "_endpoint", lambda settings: str(server.make_url("/videos")))
        result = await c.post(VIDEOS, json=BODY, headers=HEADERS)
        assert result.status == 202 and result.headers["Retry-After"] == "30"
        assert await result.json() == {"id": TASK, "status": "submission_unknown"}
    assert calls == ["/videos"]
