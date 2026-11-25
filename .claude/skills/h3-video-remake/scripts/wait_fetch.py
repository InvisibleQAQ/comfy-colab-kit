"""Wait for one ComfyUI prompt to finish, then download its video output. Touches the gate while it waits.

usage: python wait_fetch.py <prompt_id|latest> <out.mp4> [--base http://127.0.0.1:18188] [--gate http://localhost:8080]
                            [--timeout 1800]
"latest" takes the newest running or pending prompt. Exits 1 on an execution error or interrupt (prints the message),
and 2 when the gate has gone to sleep (max_session_hours, idle stop, CPU VM), so a waiting agent notices.
Download the file right away: it is gone once the VM is released.
"""
import argparse
import json
import sys
import time
import urllib.parse
import urllib.request


def get(base: str, path: str):
    with urllib.request.urlopen(base + path, timeout=30) as r:
        return json.loads(r.read())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pid"); ap.add_argument("out")
    ap.add_argument("--base", default="http://127.0.0.1:18188")
    ap.add_argument("--gate", default="http://localhost:8080")
    ap.add_argument("--timeout", type=int, default=1800)
    a = ap.parse_args()

    pid = a.pid
    if pid == "latest":
        q = get(a.base, "/queue")
        items = q["queue_running"] + q["queue_pending"]
        if not items:
            sys.exit("queue empty")
        pid = items[-1][1]
    t0, h = time.time(), {}
    while True:
        try:
            h = get(a.base, f"/history/{pid}")
        except Exception as ex:  # noqa: BLE001 - the tunnel drops now and then; keep waiting
            print("history error", ex, flush=True)
            h = {}
        if pid in h:
            st = h[pid].get("status", {})
            if st.get("completed") or st.get("status_str") in ("success", "error"):
                break
        try:  # the catch-all route counts as activity; /_gate/status tells us whether the VM is still there
            urllib.request.urlopen(a.gate + "/queue", timeout=10).read()
            state = get(a.gate, "/_gate/status").get("state")
            if state in ("sleeping", "failed"):
                print(f"gate is {state}: the VM is gone", flush=True)
                sys.exit(2)
        except SystemExit:
            raise
        except Exception:  # noqa: BLE001
            pass
        if time.time() - t0 > a.timeout:
            sys.exit("timeout")
        time.sleep(10)

    st = h[pid]["status"]
    print("status", st.get("status_str"), "elapsed", round(time.time() - t0), "s", flush=True)
    if st.get("status_str") != "success":
        for m in st.get("messages", []):
            if m[0] in ("execution_error", "execution_interrupted"):
                print(json.dumps(m[1])[:1500])
        sys.exit(1)
    vids = [f for o in h[pid]["outputs"].values() for k in ("videos", "gifs", "images") for f in o.get(k, [])
            if str(f.get("filename", "")).endswith((".mp4", ".webm", ".mov"))]
    if not vids:
        sys.exit("no video output: " + json.dumps(h[pid]["outputs"])[:800])
    f = vids[0]
    url = a.base + "/view?" + urllib.parse.urlencode(
        {"filename": f["filename"], "subfolder": f.get("subfolder", ""), "type": f.get("type", "output")})
    urllib.request.urlretrieve(url, a.out)
    print("saved", a.out, f["filename"])


if __name__ == "__main__":
    main()
