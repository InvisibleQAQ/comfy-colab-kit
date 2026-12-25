"""Exercise the actual CLI through a loopback proxy, with in-memory fake providers."""
import asyncio
import base64
import json
import os
import sys
from pathlib import Path

import pytest

from gate.media import ask, autodl, image, speech
from tests.test_media_gate import gate

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts/media.py"
SKILLS = ROOT / ".claude/skills"
TASK = "10000000-0000-0000-0000-000000000001"
PNG = b"\x89PNG\r\n\x1a\nreference"
WAV = b"RIFF0000WAVEvoice"
VIDEO = b"0000ftypvideo"


@pytest.fixture
async def run(tmp_path):
    async with gate(tmp_path) as c:
        # curl must use the sandbox proxy even if NO_PROXY normally skips loopback.
        env = {"CLAUDECODE": "1", "http_proxy": str(c.make_url("/")), "NO_PROXY": "*", "PATH": os.environ["PATH"]}
        (tmp_path / "prompt").write_text("a < b & c")
        (tmp_path / "ref.png").write_bytes(PNG)
        (tmp_path / "clip.mp4").write_bytes(VIDEO)
        (tmp_path / "clip.wav").write_bytes(WAV)
        with (tmp_path / "config").open("a") as f:
            f.write("BAI_LIAN_PROTOCOL=GEMINI\nBAI_LIAN_MODEL=audio\nBAI_LIAN_API_KEY_FILE=key\n"
                    "BAI_LIAN_BASE_URL=https://vendor.example\nGPT_IMAGE_API_KEY_FILE=key\n"
                    "GPT_IMAGE_MODEL=draw\nGPT_IMAGE_BASE_URL=https://vendor.example/v1\n"
                    "AZURE_KEY_FILE=key\nAZURE_REGION=eastus\nAZURE_VOICE='zh-CN-YunjianNeural'\n"
                    "AUTODL_TOKEN_FILE=key\n")

        async def invoke(*args):
            proc = await asyncio.create_subprocess_exec(sys.executable, "-I", *map(str, args), cwd=tmp_path,
                                                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                                                        env=env)
            out, err = await proc.communicate()
            assert proc.returncode == 0, err
            assert b"private-value" not in out + err and b"vendor.example" not in out + err
            return out

        yield invoke


async def test_channels_and_legacy_commands(run, tmp_path, monkeypatch):
    calls = []

    async def provider(url, headers, json):
        assert headers == {"x-goog-api-key": "private-value"}
        parts = json["contents"][0]["parts"]
        assert parts[-1] == {"text": "a < b & c"}
        calls.append(parts[0].get("inlineData", {}).get("mimeType"))
        return {"candidates": [{"content": {"parts": [{"thought": True, "text": "private"}, {"text": "ok"}]}}]}

    monkeypatch.setattr(ask, "fetch", provider)
    assert all(json.loads(await run(CLI, "status")).values())
    await run(CLI, "ask", "gemini", "prompt", "out")
    await run(CLI, "ask", "gemini", "prompt", "out", "--media", "ref.png")
    await run(SKILLS / "h3-video-remake/scripts/llm.py", "qwen", "clip.wav", "prompt", "out")
    await run(SKILLS / "douyin-account-breakdown/scripts/watch.py", "gemini", "prompt", "out", "clip.mp4")
    await run(SKILLS / "renmin-hero-drama/scripts/watch_chat.py", "gemini", "prompt", "out", "clip.mp4")
    assert calls == [None, "image/png", "audio/wav", "video/mp4", "video/mp4"]
    assert (tmp_path / "out").read_text() == "ok"


async def test_image_and_speech(run, tmp_path, monkeypatch):
    async def images(url, headers, **body):
        assert headers == {"Authorization": "Bearer private-value"}
        if url.endswith("/generations"):
            assert body["json"]["model"] == "draw"
        else:
            assert url.endswith("/edits") and body["data"].is_multipart
        return {"data": [{"b64_json": base64.b64encode(PNG).decode()}]}

    async def synthesize(url, headers, data=None, binary=False, method="POST"):
        if method == "GET":
            assert url.endswith("/voices/list")
            return [{"Locale": "zh-CN", "ShortName": "zh-CN-YunjianNeural", "secret": "private-value"}]
        assert binary and headers["Ocp-Apim-Subscription-Key"] == "private-value"
        assert b"zh-CN-YunjianNeural" in data and b"a &lt; b &amp; c" in data
        return WAV

    monkeypatch.setattr(image, "fetch", images)
    monkeypatch.setattr(speech, "fetch", synthesize)
    await run(CLI, "image", "prompt", "img")
    await run(CLI, "image", "prompt", "edit", "--reference", "ref.png")
    assert json.loads(await run(CLI, "voices")) == ["zh-CN-YunjianNeural"]
    await run(CLI, "speech", "prompt", "voice")
    assert (tmp_path / "img").read_bytes() == (tmp_path / "edit").read_bytes() == PNG
    assert (tmp_path / "voice").read_bytes() == WAV


async def test_autodl_one_submission(run, tmp_path, monkeypatch):
    calls = []

    async def provider(url, headers, method, **body):
        calls.append(method)
        assert headers["Authorization"] == "private-value"
        if method == "POST":
            assert url.endswith("/minimax_h3_zm_u24") and body["json"]["duration"] == 5
            assert body["json"]["ref_audio_0"].startswith("data:audio/wav;base64,")
            return {"code": "Success", "data": {"task_id": TASK}}
        assert url.endswith("/result/" + TASK)
        return {"code": "Success", "data": {"status": "SUCCESS", "results": [
            {"url": "https://vendor.example/file.mp4?private-value", "type": "video"}]}}

    async def download(url):
        return VIDEO

    monkeypatch.setattr(autodl, "fetch", provider)
    monkeypatch.setattr(autodl, "download", download)
    (tmp_path / "job.json").write_text('{"prompt":"prompt","duration":5,"audios":["clip.wav"]}')
    await run(SKILLS / "renmin-hero-drama/scripts/autodl.py", "run", "job.json", "out.mp4")
    assert (tmp_path / "out.mp4").read_bytes() == VIDEO
    assert json.loads((tmp_path / "autodl_tasks.jsonl").read_text())["task_id"] == TASK
    assert calls == ["POST", "GET", "GET"]
