"""Ask a video model to watch and listen to one video and answer a prompt.

usage: python watch.py <gemini|qwen> <prompt.txt> <out.md> <video.mp4>

Claude Code uses the local media gate. Standalone mode reads keys from the nearest `.env`
(searched upward from the current directory, then from this script) and
are never printed. Needed variables:
  gemini: GEMINI_BASE_URL, GEMINI_API_KEY, GEMINI_MODEL, optional GEMINI_PROTOCOL (OPENAI_RESPONSE or chat)
  qwen:   BAI_LIAN_BASE_URL, BAI_LIAN_API_KEY, BAI_LIAN_MODEL (an omni model that takes video, e.g.
          qwen3.5-omni-plus; omni models only answer in streaming mode)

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


def gemini(e: dict, video: str, data_url: str, prompt: str) -> str:
    need(e, "GEMINI_BASE_URL", "GEMINI_API_KEY", "GEMINI_MODEL")
    from openai import OpenAI
    client = OpenAI(api_key=e["GEMINI_API_KEY"], base_url=e["GEMINI_BASE_URL"], timeout=1800)
    if e.get("GEMINI_PROTOCOL", "").upper() == "OPENAI_RESPONSE":
        r = client.responses.create(model=e["GEMINI_MODEL"], input=[{"role": "user", "content": [
            {"type": "input_file", "filename": pathlib.Path(video).name, "file_data": data_url},
            {"type": "input_text", "text": prompt}]}])
        return r.output_text
    r = client.chat.completions.create(model=e["GEMINI_MODEL"], messages=[{"role": "user", "content": [
        {"type": "video_url", "video_url": {"url": data_url}}, {"type": "text", "text": prompt}]}])
    return r.choices[0].message.content or ""


def qwen(e: dict, video: str, data_url: str, prompt: str) -> str:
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
    data_url = "data:video/mp4;base64," + base64.b64encode(pathlib.Path(video).read_bytes()).decode()
    ask = gemini if which == "gemini" else qwen
    t = time.time()
    for attempt in range(3):
        try:
            text = ask(e, video, data_url, prompt)
            if text.strip():
                break
            print("empty answer, retry", attempt, flush=True)
        except Exception as ex:  # transient gateway errors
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
