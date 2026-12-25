"""AutoDL.art ComfyUI workflow API: submit one H3 job, poll, download.

usage:
  autodl.py run    <config.json> <out.mp4>   submit, wait, download (one segment, never a batch)
  autodl.py submit <config.json>             submit only, print task id
  autodl.py wait   <task_id> <out.mp4>       poll an existing task and download

config.json (paths relative to the config's directory):
  {"workflow": "minimax_h3_zm_u24", "duration": 12, "resolution": "768p横",
   "prompt": "prompt_v1.txt", "images": ["../img/a.jpg", ...], "audios": [], "seed": 123}

Claude Code uses the local media gate. Standalone mode uses AUTODL_TOKEN. Images/audios go in as data: URLs (base64).
"""
import os
import sys, json, time, base64, pathlib, mimetypes, urllib.request, urllib.error

USE_GATE = os.getenv("CLAUDECODE") or os.getenv("KIT_MEDIA_GATE") == "1"
if USE_GATE:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[4] / "scripts"))
    import media_client
else:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "h3-video-remake/scripts"))
    import llm

API = "https://www.autodl.art/api/v1/comfyui/comfyui_workflow"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/140 Safari/537.36"


def token():
    e = llm.load_env()
    llm.need(e, "AUTODL_TOKEN")
    return e["AUTODL_TOKEN"].strip()


def call(method, url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": token(), "Content-Type": "application/json", "User-Agent": UA})
    for i in range(5):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as ex:
            msg = ex.read().decode(errors="replace")[:500]
            raise SystemExit(f"HTTP {ex.code}: {msg}")
        except (urllib.error.URLError, TimeoutError) as ex:
            print(f"network error ({ex}), retry {i + 1}/5", flush=True)
            time.sleep(10)
    raise SystemExit("network keeps failing")


def data_url(p):
    """Refs over 1 MB (2-3 MB PNG keyframes) go up as JPEG q92, long side <= 1536: a 5-image job shrinks from ~15 MB
    to ~2 MB of base64, which stops the upload timeouts we saw on slow links. H3 renders 1344x768 anyway."""
    p = pathlib.Path(p)
    mt = mimetypes.guess_type(str(p))[0] or "application/octet-stream"
    raw = p.read_bytes()
    if mt.startswith("image/") and len(raw) > 1_000_000:
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        im.thumbnail((1536, 1536))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=92)
        mt, raw = "image/jpeg", buf.getvalue()
    return f"data:{mt};base64," + base64.b64encode(raw).decode()


def body_from(cfg_path):
    cfg_path = pathlib.Path(cfg_path)
    base = cfg_path.parent
    c = json.loads(cfg_path.read_text(encoding="utf-8"))
    b = {"duration": int(c["duration"]), "resolution": c.get("resolution", "768p横"),
         "prompt": (base / c["prompt"]).read_text(encoding="utf-8")}
    if "seed" in c:
        b["seed"] = int(c["seed"])
    for i, p in enumerate(c.get("images", [])):
        b[f"ref_image_{i}"] = data_url(base / p)
    for i, p in enumerate(c.get("audios", [])):
        b[f"ref_audio_{i}"] = media_client.inline(base / p) if USE_GATE else data_url(base / p)
    return c.get("workflow", "minimax_h3_zm_u24"), b, c


def submit(cfg_path):
    wf, b, c = body_from(cfg_path)
    print(f"submit {wf}: {b['duration']} s {b['resolution']}, prompt {len(b['prompt'])} chars, "
          f"{len(c.get('images', []))} images, {len(c.get('audios', []))} audios", flush=True)
    if USE_GATE:
        if wf != "minimax_h3_zm_u24":
            raise SystemExit("Unsupported gate workflow")
        tid = json.loads(media_client.request("autodl", b))["task_id"]
    else:
        r = call("POST", f"{API}/{wf}", b)
        if r.get("code") != "Success":
            raise SystemExit(f"submit failed: {json.dumps(r, ensure_ascii=False)[:500]}")
        tid = r["data"]["task_id"]
    log = pathlib.Path(cfg_path).parent / "autodl_tasks.jsonl"
    with log.open("a") as f:
        f.write(json.dumps({"task_id": tid, "config": str(cfg_path), "submitted": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                            "duration": b["duration"], "resolution": b["resolution"]}, ensure_ascii=False) + "\n")
    print(f"task {tid}", flush=True)
    return tid


def _get_range(url, part, start, end, log):
    """Fetch bytes [start, end] into part, resuming; reconnect when a connection stalls below 64 KB/s for 20 s
    (one AutoDL download trickled at ~5 KB/s for 80 minutes on a single connection)."""
    for i in range(40):
        have = part.stat().st_size if part.exists() else 0
        if have >= end - start + 1:
            return
        h = {"User-Agent": UA, "Range": f"bytes={start + have}-{end}"}
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r, part.open("ab") as f:
                t0, n0 = time.time(), 0
                while True:
                    chunk = r.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
                    n0 += len(chunk)
                    if time.time() - t0 > 20:
                        if n0 / (time.time() - t0) < 64_000:
                            raise TimeoutError(f"stalled at {n0 / (time.time() - t0) / 1000:.0f} KB/s")
                        t0, n0 = time.time(), 0
        except Exception as ex:  # drop or stall: reconnect and resume
            log(f"range {start}-{end}: {ex}, reconnect {i + 1}")
            time.sleep(2)
    raise SystemExit("download failed")


def download(url, out, parts=4):
    """Parallel range download (4 connections), each resuming on its own; falls back to one stream if the server
    does not report a size."""
    import threading
    out = pathlib.Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Range": "bytes=0-0"}), timeout=30) as r:
            size = int(r.headers.get("Content-Range", "/0").rsplit("/", 1)[1]) if r.status == 206 else 0
    except Exception:
        size = 0
    if size <= 0:
        size, parts = None, 1
    lock = threading.Lock()

    def log(m):
        with lock:
            print(m, flush=True)

    if size is None:  # unknown size: single resumable stream
        part = out.with_suffix(out.suffix + ".part0")
        _get_range(url, part, 0, 1 << 40, log)
        part.rename(out)
    else:
        step = -(-size // parts)
        spans = [(k, k * step, min(size, (k + 1) * step) - 1) for k in range(parts) if k * step < size]
        files = [out.with_suffix(out.suffix + f".part{k}") for k, _, _ in spans]
        th = [threading.Thread(target=_get_range, args=(url, f, a, b, log)) for f, (_, a, b) in zip(files, spans)]
        for t in th:
            t.start()
        for t in th:
            t.join()
        if sum(f.stat().st_size for f in files if f.exists()) != size:
            raise SystemExit("download incomplete")
        with out.open("wb") as o:
            for f in files:
                o.write(f.read_bytes())
                f.unlink()
    dt = time.time() - t0
    print(f"saved {out} {out.stat().st_size} bytes in {dt:.0f} s ({out.stat().st_size / max(dt, 1) / 1000:.0f} KB/s)", flush=True)


def wait(tid, out):
    last = 0
    while True:
        if USE_GATE:
            d = json.loads(media_client.request("autodl-result", {"task_id": tid}))
        else:
            d = call("GET", f"{API}/result/{tid}").get("data") or {}
        st = d.get("status")
        if st == "SUCCESS":
            if USE_GATE:
                video = media_client.request("autodl-result", {"task_id": tid, "download": "mp4"})
                return media_client.save(out, video)
            vids = [x["url"] for x in d.get("results", []) if x.get("type") == "video" or str(x.get("url", "")).split("?")[0].endswith(".mp4")]
            if not vids:
                raise SystemExit(f"no video in results: {json.dumps(d, ensure_ascii=False)[:500]}")
            print(f"SUCCESS after {d.get('duration')} s", flush=True)
            download(vids[0], out)
            return
        if st not in ("QUEUED", "RUNNING"):
            raise SystemExit(f"task {tid} {st}: {json.dumps(d, ensure_ascii=False)[:800]}")
        if time.time() - last > 60:
            print(st if USE_GATE else f"{st} {d.get('duration')} s", flush=True)
            last = time.time()
        time.sleep(15)


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] not in ("run", "submit", "wait"):
        raise SystemExit(__doc__)
    if a[0] == "submit":
        submit(a[1])
    elif a[0] == "wait":
        wait(a[1], a[2])
    else:
        wait(submit(a[1]), a[2])
