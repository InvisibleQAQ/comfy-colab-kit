"""Ask a video model to watch and listen to one video and answer a prompt.

usage: python watch.py <gemini|qwen> <prompt.txt> <out.md> <video.mp4>

Claude Code uses the local media gate. Standalone mode reads keys from the nearest `.env`
(searched upward from the current directory, then from this script) and
are never printed. Needed variables:
  For GEMINI_PROTOCOL=GEMINI or BAI_LIAN_PROTOCOL=GEMINI, set the matching *_MODEL, *_BASE_URL (gateway root)
  and *_API_KEY_FILE (relative to .env). Both commands send the MP4 to Gemini generateContent.
  gemini: GEMINI_BASE_URL, GEMINI_API_KEY, GEMINI_MODEL, optional GEMINI_PROTOCOL (OPENAI_RESPONSE or chat)
  qwen:   BAI_LIAN_BASE_URL, BAI_LIAN_API_KEY, BAI_LIAN_MODEL (an omni model that takes video, e.g.
          qwen3.5-omni-plus; omni models only answer in streaming mode)
  Vertex: GEMINI_PROTOCOL=VERTEX (or BAI_LIAN_PROTOCOL=VERTEX) sends that word's video to GEMINI_MODEL
          (BAI_LIAN_MODEL) on Vertex AI instead, e.g. gemini-4-neon, which sees the picture and hears the
          audio. Needs VERTEX_PROJECT, optional VERTEX_LOCATION (global), VERTEX_FPS (2), VERTEX_THINKING
          (medium); no key: it uses `gcloud auth application-default login` and the google-genai package.

Send a GPU-made proxy (proxy_gpu.sh, ~10 MB for 7 minutes), not the original: the video goes inline as a
base64 data URL. Transient gateway errors and empty answers are retried 3 times, 20 s apart.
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


def vertex(e: dict, model: str, video: str, prompt: str) -> str:
    """Gemini on Vertex AI with Application Default Credentials; sees the frames and hears the audio track."""
    need(e, "VERTEX_PROJECT")
    from google import genai  # only the VERTEX protocol needs google-genai
    from google.genai import types
    client = genai.Client(vertexai=True, project=e["VERTEX_PROJECT"], location=e.get("VERTEX_LOCATION") or "global",
                          http_options=types.HttpOptions(timeout=1_800_000))
    part = types.Part(inline_data=types.Blob(data=pathlib.Path(video).read_bytes(), mime_type="video/mp4"),
                      video_metadata=types.VideoMetadata(fps=float(e.get("VERTEX_FPS") or 2)))
    r = client.models.generate_content(model=model, contents=[part, prompt], config=types.GenerateContentConfig(
        thinking_config=types.ThinkingConfig(thinking_level=e.get("VERTEX_THINKING") or "medium")))
    return r.text or ""


def gemini(e: dict, video: str, data_url: str, prompt: str) -> str:
    if e.get("GEMINI_PROTOCOL", "").upper() == "VERTEX":
        need(e, "GEMINI_MODEL")
        return vertex(e, e["GEMINI_MODEL"], video, prompt)
    need(e, "GEMINI_BASE_URL", "GEMINI_API_KEY", "GEMINI_MODEL")
    from openai import OpenAI
    client = OpenAI(api_key=e["GEMINI_API_KEY"], base_url=e["GEMINI_BASE_URL"], timeout=1800)
    # WATCH_GEMINI_PROTOCOL in the process env overrides .env (the responses API rejects video on some gateways)
    if os.environ.get("WATCH_GEMINI_PROTOCOL", e.get("GEMINI_PROTOCOL", "")).upper() == "OPENAI_RESPONSE":
        r = client.responses.create(model=e["GEMINI_MODEL"], input=[{"role": "user", "content": [
            {"type": "input_file", "filename": pathlib.Path(video).name, "file_data": data_url},
            {"type": "input_text", "text": prompt}]}])
        return r.output_text
    r = client.chat.completions.create(model=e["GEMINI_MODEL"], messages=[{"role": "user", "content": [
        {"type": "video_url", "video_url": {"url": data_url}}, {"type": "text", "text": prompt}]}])
    return r.choices[0].message.content or ""


def qwen(e: dict, video: str, data_url: str, prompt: str) -> str:
    if e.get("BAI_LIAN_PROTOCOL", "").upper() == "VERTEX":
        need(e, "BAI_LIAN_MODEL")
        return vertex(e, e["BAI_LIAN_MODEL"], video, prompt)
    need(e, "BAI_LIAN_BASE_URL", "BAI_LIAN_API_KEY", "BAI_LIAN_MODEL")
    from openai import OpenAI
    client = OpenAI(api_key=e["BAI_LIAN_API_KEY"], base_url=e["BAI_LIAN_BASE_URL"], timeout=1800)
    stream = client.chat.completions.create(
        model=e["BAI_LIAN_MODEL"], stream=True, modalities=["text"],
        messages=[{"role": "user", "content": [
            {"type": "video_url", "video_url": {"url": data_url}}, {"type": "text", "text": prompt}]}])
    parts = []
    for chunk in stream:
        if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
            parts.append(chunk.choices[0].delta.content)
    return "".join(parts)


def main() -> None:
    if len(sys.argv) != 5 or sys.argv[1] not in ("gemini", "qwen"):
        sys.exit(__doc__)
    which, prompt_file, out, video = sys.argv[1:5]
    if os.getenv("CLAUDECODE") or os.getenv("KIT_MEDIA_GATE") == "1":
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[4] / "scripts"))
        from media_client import ask
        return ask(which, video, prompt_file, out)
    e = load_env()
    prompt = pathlib.Path(prompt_file).read_text(encoding="utf-8")
    prefix = "GEMINI" if which == "gemini" else "BAI_LIAN"
    native = e.get(prefix + "_PROTOCOL", "").upper() == "GEMINI"
    if native:
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "h3-video-remake/scripts"))
        from llm import gemini_api
    else:
        data_url = "data:video/mp4;base64," + base64.b64encode(pathlib.Path(video).read_bytes()).decode()
        ask = gemini if which == "gemini" else qwen
    t = time.time()
    for attempt in range(3):
        try:
            if native:
                text = gemini_api(e, prefix, video, "video/mp4", prompt, timeout=1800, attempts=1)
            else:
                text = ask(e, video, data_url, prompt)
            if text.strip():
                break
            print("empty answer, retry", attempt, flush=True)
        except Exception as ex:  # transient gateway errors
            if type(ex).__name__ in ("DefaultCredentialsError", "RefreshError"):
                sys.exit("Vertex AI login is missing or expired: ask the user to run "
                         "`gcloud auth application-default login`.")
            if "eligible paid billing account" in str(ex):
                # Vertex gates some models (seen on gemini-4-*) by billing account; retrying does not help
                sys.exit(f"{which}: Vertex refuses this model for this billing account (403 'eligible paid billing "
                         "account'). Ask the user before switching to another model.")
            if "model_not_found" in str(ex) or "No available channel" in str(ex):
                # the gateway has no channel for this model: retrying will not help
                sys.exit(f"{which} is down on the gateway ({type(ex).__name__}: {str(ex)[:200]}). "
                         "Ask the user before switching to the other model.")
            print("retry", attempt, type(ex).__name__, str(ex)[:300], flush=True)
        time.sleep(20)
    else:
        sys.exit(f"{which} failed after 3 attempts")
    pathlib.Path(out).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(out).write_text(text, encoding="utf-8")
    print(f"{which}: {len(text)} chars in {time.time() - t:.0f}s -> {out}")


if __name__ == "__main__":
    main()
