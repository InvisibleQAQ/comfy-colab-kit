"""The local media gate never needs live credentials or a running Colab."""
from contextlib import asynccontextmanager

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from gate.app import SESSION
from gate.media import upstream
from gate.state import State
from tests.test_app import client

BASE = "/_gate/media"
HEADERS = {"X-Kit-Media": "1"}


@asynccontextmanager
async def gate(tmp_path, **env):
    path = tmp_path / "config"
    path.write_text("GEMINI_PROTOCOL=GEMINI\nGEMINI_MODEL=test\nGEMINI_API_KEY_FILE=key\n"
                    "GEMINI_BASE_URL=https://vendor.example\n")
    (tmp_path / "key").write_text("private-value")
    c, app = await client(tmp_path, WAKE_ON_VISIT="true", MEDIA_CONFIG_FILE=str(path), **env)
    try:
        yield c
        assert app[SESSION].machine.state == State.SLEEPING
    finally:
        await c.close()


async def test_owner_and_local_only(tmp_path):
    async with gate(tmp_path, OWNER_EMAILS="owner@example.com") as c:
        assert (await c.get(BASE, headers=HEADERS)).status == 403
    async with gate(tmp_path) as c:
        for headers in [{}, {**HEADERS, "Origin": "null"}, {**HEADERS, "Host": "remote.example"}]:
            assert (await c.get(BASE, headers=headers)).status == 403
            assert (await c.post(BASE + "/image", headers=headers, json={})).status == 403
        assert (await c.post(BASE + "/config", headers=HEADERS, json={})).status == 404
        assert (await c.post(BASE + "/gemini", headers=HEADERS, data="{}")).status == 415


async def test_rotated_config_and_missing_keys(tmp_path):
    async with gate(tmp_path) as c:
        ready = {"gemini": True, "qwen": False, "image": False, "speech": False, "autodl": False}
        assert await (await c.get(BASE, headers=HEADERS)).json() == ready
        (tmp_path / "key").unlink()
        assert await (await c.get(BASE, headers=HEADERS)).json() == {**ready, "gemini": False}
        (tmp_path / "config").write_text("AZURE_REGION='eastus'\nAZURE_KEY_FILE=missing\n")
        r = await c.post(BASE + "/speech", headers=HEADERS, json={"text": "hi"})
        assert r.status == 503 and "missing" not in await r.text()


@pytest.mark.parametrize("data", [[], {}, {"prompt": " "}, {"prompt": "hi", "url": "https://example.org"},
                                  {"prompt": "hi", "headers": {}}, {"prompt": "hi", "model": "other"},
                                  {"prompt": "hi", "media": "/etc/passwd"},
                                  {"prompt": "hi", "media": "data:video/mp4;base64,!"}])
async def test_reject_untrusted_fields(tmp_path, data):
    async with gate(tmp_path) as c:
        assert (await c.post(BASE + "/gemini", json=data, headers=HEADERS)).status == 400


async def test_no_redirects_or_upstream_error_leaks(tmp_path, monkeypatch):
    calls = []

    async def provider(req):
        calls.append(req.path)
        return web.Response(status=307, text="private-value", headers={"Location": "/private"})

    fake = web.Application()
    fake.router.add_post("/test", provider)
    async with TestServer(fake) as server, gate(tmp_path) as c:
        original = upstream.fetch

        async def relay(url, **kwargs):
            return await original(server.make_url("/test"), **kwargs)

        monkeypatch.setattr("gate.media.ask.fetch", relay)
        r = await c.post(BASE + "/gemini", json={"prompt": "hi"}, headers=HEADERS)
        assert r.status == 502 and await r.json() == {"error": "Provider HTTP 307"}
        assert "Location" not in r.headers and calls == ["/test"]


@pytest.mark.parametrize("url", ["http://vendor.example/", "https://127.0.0.1/", "https://[::1]/",
                                 "file:///tmp/find", "https://user@vendor.example/"])
async def test_download_rejects_unsafe_urls(url):
    with pytest.raises(ValueError):
        await upstream.download(url)


async def test_no_secrets_in_success_or_failure(tmp_path, monkeypatch):
    async def echo(url, headers, **kwargs):
        return {"candidates": [{"content": {"parts": [{"text": headers["x-goog-api-key"]}]}}]}

    async def broken(url, **kwargs):
        raise ValueError("vendor.example: private-value")

    async with gate(tmp_path) as c:
        for fn in [echo, broken]:
            monkeypatch.setattr("gate.media.ask.fetch", fn)
            r = await c.post(BASE + "/gemini", json={"prompt": "test"}, headers=HEADERS)
            assert r.status == 502 and "private-value" not in await r.text()
            assert "vendor.example" not in await r.text()


async def test_remote_gate_rejects_even_owner_token(tmp_path):
    token = tmp_path / "owner-token"
    token.write_text("local-test")
    async with gate(tmp_path, AUTH_DISABLED="false", CF_ACCESS_TEAM_DOMAIN="t.example",
                    CF_ACCESS_AUD="test", AGENT_TOKEN_FILE=str(token)) as c:
        r = await c.get(BASE, headers={**HEADERS, "Authorization": "Bearer local-test"})
        assert r.status == 403
