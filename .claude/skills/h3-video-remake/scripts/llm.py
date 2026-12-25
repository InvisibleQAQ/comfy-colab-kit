"""Ask a video model (Gemini) or an audio model (Qwen omni) about a reference clip.

Claude Code uses the local media gate. Standalone mode reads keys from the nearest `.env`
(searched upward from the current directory, then from this script);
they are never printed. Needed variables:
  For GEMINI_PROTOCOL=GEMINI or BAI_LIAN_PROTOCOL=GEMINI, set the matching *_MODEL, *_BASE_URL (gateway root)
  and *_API_KEY_FILE (relative to .env). Both commands use generateContent with the requests package.
  GEMINI_BASE_URL, GEMINI_API_KEY, GEMINI_MODEL, GEMINI_PROTOCOL (OPENAI_RESPONSE or chat)
  BAI_LIAN_BASE_URL, BAI_LIAN_API_KEY, BAI_LIAN_MODEL (an omni model that takes input_audio, e.g. qwen3.5-omni-plus)
  GEMINI_PROTOCOL=VERTEX / BAI_LIAN_PROTOCOL=VERTEX: send that word's media to GEMINI_MODEL / BAI_LIAN_MODEL on
  Vertex AI instead (e.g. gemini-4-neon for both). Needs VERTEX_PROJECT, optional VERTEX_LOCATION (global),
  VERTEX_FPS (2), VERTEX_THINKING (medium); no key: `gcloud auth application-default login` + google-genai.

usage:
  python llm.py gemini <video.mp4> <prompt.txt> <out.txt>
  python llm.py qwen   <audio.mp3|wav> <prompt.txt> <out.txt>
"""
import base64
import os
import pathlib
import sys
import time


def find_env() -> pathlib.Path:
    for start in (pathlib.Path.cwd(), pathlib.Path(__file__).resolve().parent):
        for d in (start, *start.parents):
            if (d / ".env").is_file():
                return d / ".env"
    sys.exit("no .env found (looked upward from the current directory and from this script)")


def load_env() -> dict:
    out = {}
    for line in find_env().read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def need(e: dict, *keys: str) -> None:
    missing = [k for k in keys if not e.get(k)]
    if missing:
        sys.exit("missing in .env: " + ", ".join(missing))


def b64(path: str) -> str:
    return base64.b64encode(pathlib.Path(path).read_bytes()).decode()


AUDIO_MIME = {"mp3": "audio/mpeg", "wav": "audio/wav", "m4a": "audio/mp4", "aac": "audio/aac",
              "flac": "audio/flac", "ogg": "audio/ogg"}


def gemini_api(e: dict, prefix: str, media: str, mime: str, prompt: str, *, timeout: int = 600,
               attempts: int = 3) -> str:
    """Send one complete media file to the Gemini gateway."""
    import requests

    need(e, prefix + "_BASE_URL", prefix + "_MODEL", prefix + "_API_KEY_FILE")
    key = (find_env().parent / e[prefix + "_API_KEY_FILE"]).read_text(encoding="utf-8").strip()
    if not key:
        sys.exit(f"empty {prefix}_API_KEY_FILE")
    root = e[prefix + "_BASE_URL"].rstrip("/")
    model = e[prefix + "_MODEL"]
    # The gateway can discard a part sent with the SDK's snake_case mime_type.
    parts = [{"inlineData": {"mimeType": mime, "data": b64(media)}}, {"text": prompt}]
    # Some upstream failures arrive as a complete HTTP 200 assistant message.
    failures = {
        "I encountered an error doing what you asked. Could you try again?",
        "I seem to be encountering an error. Can I try something else for you?",
        "I'm having a hard time fulfilling your request. Can I help you with something else instead?",
        "我是一个文本 AI，这超出了我的能力范围。",
        "我只会生成文本，你提出的问题超出了我的程序逻辑范畴。",
        "我只是一个语言模型，理解不了这个问题，因此没法帮上忙。",
    }
    for attempt in range(attempts):
        if attempt:
            time.sleep(15 * attempt)
        response = requests.post(
            f"{root}/v1beta/models/{model}:generateContent", headers={"x-goog-api-key": key},
            json={"contents": [{"role": "user", "parts": parts}]}, timeout=timeout, allow_redirects=False)
        if response.status_code != 200:
            if response.status_code in (429, 500, 502, 503, 504) and attempt + 1 < attempts:
                continue
            raise RuntimeError(f"Gemini {model}: HTTP {response.status_code}")
        candidates = response.json().get("candidates") or []
        output = candidates[0].get("content", {}).get("parts", []) if candidates else []
        text = "".join(p.get("text", "") for p in output if not p.get("thought")).strip()
        if text and text not in failures:
            return text
    raise RuntimeError(f"Gemini {model} returned an empty reply or an upstream error")


def vertex(e: dict, model: str, media: str, mime: str, prompt: str) -> str:
    """Gemini on Vertex AI with Application Default Credentials (no API key)."""
    need(e, "VERTEX_PROJECT")
    from google import genai  # only the VERTEX protocol needs google-genai
    from google.genai import types
    client = genai.Client(vertexai=True, project=e["VERTEX_PROJECT"], location=e.get("VERTEX_LOCATION") or "global",
                          http_options=types.HttpOptions(timeout=600_000))
    meta = types.VideoMetadata(fps=float(e.get("VERTEX_FPS") or 2)) if mime.startswith("video/") else None
    part = types.Part(inline_data=types.Blob(data=pathlib.Path(media).read_bytes(), mime_type=mime),
                      video_metadata=meta)
    cfg = types.GenerateContentConfig(
        thinking_config=types.ThinkingConfig(thinking_level=e.get("VERTEX_THINKING") or "medium"))
    for attempt in range(4):
        try:
            return client.models.generate_content(model=model, contents=[part, prompt], config=cfg).text or ""
        except Exception as ex:  # shared Gemini 4 capacity answers 429/503 now and then; anything else is final
            if attempt == 3 or not any(s in str(ex) for s in ("429", "RESOURCE_EXHAUSTED", "503", "UNAVAILABLE")):
                raise
            print(f"retry {attempt}: {str(ex)[:120]}", file=sys.stderr, flush=True)
            time.sleep(15 * (attempt + 1))


def gemini(e: dict, media: str, prompt: str) -> str:
    if e.get("GEMINI_PROTOCOL", "").upper() == "GEMINI":
        return gemini_api(e, "GEMINI", media, "video/mp4", prompt)
    if e.get("GEMINI_PROTOCOL", "").upper() == "VERTEX":
        need(e, "GEMINI_MODEL")
        return vertex(e, e["GEMINI_MODEL"], media, "video/mp4", prompt)
    need(e, "GEMINI_BASE_URL", "GEMINI_API_KEY", "GEMINI_MODEL")
    from openai import OpenAI
    client = OpenAI(api_key=e["GEMINI_API_KEY"], base_url=e["GEMINI_BASE_URL"], timeout=600)
    data_url = "data:video/mp4;base64," + b64(media)
    if e.get("GEMINI_PROTOCOL", "").upper() == "OPENAI_RESPONSE":
        r = client.responses.create(model=e["GEMINI_MODEL"], input=[{"role": "user", "content": [
            {"type": "input_file", "filename": pathlib.Path(media).name, "file_data": data_url},
            {"type": "input_text", "text": prompt}]}])
        return r.output_text
    r = client.chat.completions.create(model=e["GEMINI_MODEL"], messages=[{"role": "user", "content": [
        {"type": "video_url", "video_url": {"url": data_url}}, {"type": "text", "text": prompt}]}])
    return r.choices[0].message.content


def qwen(e: dict, media: str, prompt: str) -> str:
    fmt = pathlib.Path(media).suffix.lstrip(".").lower()
    if e.get("BAI_LIAN_PROTOCOL", "").upper() == "GEMINI":
        if fmt not in AUDIO_MIME:
            sys.exit(f"unsupported audio format for Gemini: .{fmt} (use one of {', '.join(AUDIO_MIME)})")
        return gemini_api(e, "BAI_LIAN", media, AUDIO_MIME[fmt], prompt)
    if e.get("BAI_LIAN_PROTOCOL", "").upper() == "VERTEX":
        need(e, "BAI_LIAN_MODEL")
        if fmt not in AUDIO_MIME:
            sys.exit(f"unsupported audio format for Vertex: .{fmt} (use one of {', '.join(AUDIO_MIME)})")
        return vertex(e, e["BAI_LIAN_MODEL"], media, AUDIO_MIME[fmt], prompt)
    need(e, "BAI_LIAN_BASE_URL", "BAI_LIAN_API_KEY", "BAI_LIAN_MODEL")
    from openai import OpenAI
    client = OpenAI(api_key=e["BAI_LIAN_API_KEY"], base_url=e["BAI_LIAN_BASE_URL"], timeout=600)
    # omni models only answer in streaming mode
    stream = client.chat.completions.create(model=e["BAI_LIAN_MODEL"], stream=True, modalities=["text"],
        messages=[{"role": "user", "content": [
            {"type": "input_audio", "input_audio": {"data": f"data:;base64,{b64(media)}", "format": fmt}},
            {"type": "text", "text": prompt}]}])
    parts = []
    for chunk in stream:
        if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
            parts.append(chunk.choices[0].delta.content)
    return "".join(parts)


def main() -> None:
    if len(sys.argv) != 5 or sys.argv[1] not in ("gemini", "qwen"):
        sys.exit(__doc__)
    which, media, prompt_file, out = sys.argv[1:5]
    if os.getenv("CLAUDECODE") or os.getenv("KIT_MEDIA_GATE") == "1":
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[4] / "scripts"))
        from media_client import ask
        return ask(which, media, prompt_file, out)
    prompt = pathlib.Path(prompt_file).read_text(encoding="utf-8")
    t = time.time()
    text = (gemini if which == "gemini" else qwen)(load_env(), media, prompt)
    pathlib.Path(out).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(out).write_text(text, encoding="utf-8")
    print(f"{which}: {len(text)} chars in {time.time() - t:.0f}s -> {out}")


if __name__ == "__main__":
    main()
