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
    mt = mimetypes.guess_type(str(p))[0] or "application/octet-stream"
    return f"data:{mt};base64," + base64.b64encode(pathlib.Path(p).read_bytes()).decode()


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


def download(url, out):
    out = pathlib.Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_suffix(out.suffix + ".part")
    for i in range(20):
        have = part.stat().st_size if part.exists() else 0
        h = {"User-Agent": UA}
        if have:
            h["Range"] = f"bytes={have}-"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=120) as r, part.open("ab" if have else "wb") as f:
                while True:
                    chunk = r.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
            part.rename(out)
            print(f"saved {out} {out.stat().st_size} bytes", flush=True)
            return
        except urllib.error.HTTPError as ex:
            if ex.code == 416:  # already complete
                part.rename(out)
                return
            print(f"download HTTP {ex.code}, retry {i + 1}", flush=True)
        except Exception as ex:  # network drop: resume
            print(f"download interrupted ({ex}), resume {i + 1}", flush=True)
        time.sleep(5)
    raise SystemExit("download failed")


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
