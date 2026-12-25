# Studio: a one-page video maker

The Studio is a single page for making videos without touching the node graph. Work is organized in projects,
one per video. Every visit starts on **选择项目**: open a project or create one. Inside a project you write a
description, pick the length, resolution and aspect ratio, and optionally add reference material. Then press
**生成视频**. The records tab plays, downloads, reuses and deletes past results. ComfyUI is still there:
**打开节点图** reveals it, and the button in the bottom-left corner brings the Studio back.

## MiniMax H3 video

Open [Studio](http://127.0.0.1:8080/_gate/studio) and choose a project. New projects default to
**MiniMax H3** through the gate API at native **480P**, including in ComfyUI Studio.
Standalone Studio works while Colab sleeps. It sends no wake requests or GPU heartbeats. Agents can also
[submit and check tasks through the gate](AGENT_SKILL.md#minimax-h3-video).

Choose 4–15 whole seconds and a native resolution in **清晰度**. Studio defaults to **480P** and also
supports **768P** and **2K**. Each resolution has its own rate. Studio saves the selection with the draft
and restores it on **复用**. API records without a resolution still display their original 768P.

Use the reference tab for images, videos and separate audio files. The frame tab accepts a first frame
and optional last frame with adaptive aspect. **生成视频** uploads the prompt and selected files and
incurs usage charges. Reference videos travel as complete files, including any embedded soundtrack.
The gate accepts inline data URLs with a total JSON body under 64 MiB, including Base64 overhead.
Time anchors, the soundtrack toggle, seeds, previews and Lightning are Colab controls.

Studio saves the task ID in IndexedDB and checks progress while open. Reopen it in the same browser
on the same origin to resume. A successful task downloads the original MP4 into browser storage.
Only cancellable tasks have a cancel button. Deleting a finished record removes its local copy.
Studio never resubmits a creation request automatically. If a connection fails before an ID arrives,
check usage before trying again.

### Choosing a generation mode

The project form and records work with both **MiniMax H3** and **Colab · 工作流**. Selecting Colab in
standalone Studio offers a button to return to the gate. Reselect local files after navigating away.
Switching modes within ComfyUI Studio keeps draft files and leaves any running GPU alone.
In ComfyUI, saved choices take precedence over the [gate default](DEPLOY_LOCAL.md#minimax-h3-setup).
If MiniMax H3 is unavailable, its submit button stays disabled. Selecting Colab is a manual choice.

## Colab setup

On Colab, the Studio is part of the kit's ComfyUI node on the VM (`packages/colab/studio/`, installed by `setup.py` into
`custom_nodes/kit_heartbeat/web/studio/`). ComfyUI serves it, so it works the same in both setups:

- **Through the gate:** open the gate URL; once the GPU is ready you land on the Studio.
- **Through an SSH tunnel to `:8188`:** open the tunnel URL, for example `http://127.0.0.1:18188`.

It appears only when the active profile marks workflows with a `studio` mode
([PROFILES.md](PROFILES.md#studio-modes)). Today that is `minimax-h3-video` and the profiles copied from it.

## Projects and the GPU queue

A project is a name plus its own draft and records. Open several projects to work on several videos at once. The
GPU renders one video at a time, so every project's jobs wait in ComfyUI's single queue, in the order they were
submitted.

- **Drafts:** each project keeps its own description and settings (in `localStorage`) and its own reference files
  (in memory until the page is reloaded, as before). Switching projects never mixes them, even mid-submission.
- **Records:** the records tab shows the open project; **全部项目** shows every project, each card labelled with its
  project. A job carries its project in `extra_data.kit_studio.project`, so another browser rebuilds the same
  projects from `/history`. Records made before projects existed belong to **默认项目**.
- **Deleting a project** deletes its records and saved videos, and cancels its queued jobs.

The **GPU 队列** panel appears above the tabs and on the project picker whenever anything is queued. It lists every
job in run order: the project, the description, the phase and step of the running job, how many jobs are ahead of
each waiting one, and when it should start. Click a row to open that project's records; **取消** removes a waiting
job or interrupts the running one. Jobs queued from the node graph show as 节点图 rows.

Estimates come from runs this browser watched: sampling seconds per second of video (by model family, resolution and
标准 / 闪电), the time before sampling (split into warm runs and runs that first load their models), and the time
after it. Until a setting has one finished run, its jobs and the ones behind them show only their position. Text
and first-frame jobs (`fl2va`) and reference jobs (`ref2va`) run on different DiTs, so a queue that alternates
between them reloads the models at each switch. The panel says how many loads that costs. Submitting jobs of the
same kind back to back is faster.

Step-by-step progress events only reach the page that submitted the job. Another tab or browser sees the job's
position and an estimate, not its steps.

Several tabs on the same origin stay in step. A tab picks up jobs queued by the others and adopts their saved
records, so the reference files of a run stay attached. Project changes made in one tab show up in the others, and a
tab whose open project was deleted elsewhere returns to the picker. Deleted records stay deleted: a running job keeps
going until the interrupt lands, and its history entry is removed after that.

## What the form maps to

| Studio control | What it changes |
| :--- | :--- |
| 画面描述 | The prompt input of the H3 node (or the `PrimitiveStringMultiline` wired into it) |
| 模型: 标准 / 闪电 | The template's Lightning switch (the `PrimitiveBoolean` that drives its `ComfySwitchNode`s) |
| 时长 | The `PrimitiveFloat` (seconds) behind the template's frame-count expression; 24 fps, snapped to 17k+5 frames |
| 清晰度: 480P (default) / 768P | `ResolutionSelector.megapixels`: 0.4 / 1.0 (864×480 / 1376×768 at 16:9) |
| 画幅 | `ResolutionSelector.aspect_ratio`, options read from `/object_info` |
| 复用运动（种子） | Every `RandomNoise.noise_seed`; left empty, a random seed is used and recorded |
| 参考图精度 | `ref_image_size` (`match` or `max`) on the reference node |

Colab drafts and reused settings that previously selected 720P now use 480P. Existing records keep their original dimensions.

The **生成方式** in the reference section picks the workflow:

| Material | Mode | Workflow (`studio:` key) |
| :--- | :--- | :--- |
| None | Text to video | `t2v` |
| 首帧 (+ optional 尾帧) | First/last frame | `i2v` |
| 参考图 / 参考视频 / 参考声音 | References | `r2v` |
| Any 对口型 / 固定画面 anchor | References plus pinned anchors | `keyframes` |

Reference tags follow the order `MiniMaxH3ReferenceToVideo` presents them: images are `<Picture i>`. A
reference video whose soundtrack is used gets its `<Audio j>` right before its `<Video k>`, and standalone audio
comes last. Each tile shows its tag, and clicking the tag inserts it into the description. **插入结构化模板**
writes the six-section prompt layout (`subject_definitions`, `summary`, `retention_analysis`,
`detailed_description`, `overall_soundscape`, `non_diegetic_music`), which reference material needs to work
well.

Anchors pin a picture, a video clip or an audio track at a second (`MiniMaxH3AddGuide`). Picture anchors land on
their frame. Clip and audio anchors are offered but not yet verified, and the form labels them that way.

## How a run is built

The Studio never stores or writes a graph. For each mode it:

1. Loads the installed workflow (`/kit/workflows/<id>.json`, already remapped for the profile's model aliases)
   into the frontend. It takes the frontend's own `graphToPrompt()` result, then closes the temporary tab. This
   happens once per mode per page load.
2. Patches that API prompt (`patch.js`). It sets the values above, replaces the template's sample media with
   uploads (stock `LoadImage`, `LoadVideo` + `GetVideoComponents`, `LoadAudio` nodes), and rebuilds the anchor
   chain by cloning the template's own anchor unit. It then drops nodes no output depends on.
3. Checks every model filename against `/object_info`. If the mode's models are not on the GPU yet (the `ref2va`
   models are fetched on demand), it offers to download them with `POST /_gate/fetch` and shows the size from
   `/kit/info`.
4. Uploads the files with `POST /upload/image` and queues the prompt with `POST /prompt`. The form values travel
   in `extra_data.kit_studio`, so `/history` can rebuild a record on another browser.

Progress comes from ComfyUI's websocket events: phase, sampling steps with a remaining-time estimate, and live
preview frames when **生成中预览** is on. The queue order comes from `GET /queue`, refreshed whenever ComfyUI
broadcasts a queue change and every 10 seconds while anything is queued. That poll and `/history` also cover missed
events. The queue planning (order, estimates, model switches) is a pure module, `queue.js`, unit-tested in
`tests/studio/queue.test.mjs`.

## Where results live

The Colab disk is wiped when the GPU is released, so the Studio copies each finished video into the browser's
IndexedDB (database `kit-studio`). It does the same for the reference files of every run, up to 300 MB each.
Records, playback, download and **复用** keep working after the GPU is gone.

- Storage is per browser and per origin. `127.0.0.1:18188` and `localhost:18188` are different origins.
- Clearing site data deletes the records. Download what matters. **设置** shows usage and can request
  persistent storage, and can download every finished video automatically.
- Deleting a record removes its video and any reference file no other record uses. It also deletes the entry
  from ComfyUI's history.

## Keeping the GPU awake

Behind the gate, the Studio's requests go through the proxy: ComfyUI's websocket counts as an open page and every
request counts as activity. Through an SSH tunnel the gate sees nothing, so the Studio tells it two things at the
gate address in **设置** (default `http://localhost:8080`). Both are no-cors requests, because the gate is another
origin:

- **The page is open:** `GET /_gate/presence?cid=…` every 30 s while the page is open. It counts like the gate's own
  tab for the `page_closed` rule but is not activity, so an open page you stopped using still idles out
  ([AUTO_STOP.md](AUTO_STOP.md)).
- **Someone is working:** `GET /queue` every 30 s while a job is queued or running, a model download is pending, or
  you used the page in the last 10 minutes. It resets the idle timer without waking anything. The gate's own queue
  probe cannot see ComfyUI through a tunnel, so a long render would otherwise look idle.

Both pings are timed by a dedicated Web Worker. Chrome throttles a background tab's own timers to about once a minute
after 5 minutes, which is too slow for the gate's 60-second `page_closed` window. Without the worker, a render
waiting in a background tab got its GPU released mid-run.

The model download button works the same way: it sends a no-cors `POST /_gate/fetch`, then watches `/object_info`
until the files appear.

## Working through an SSH tunnel

Use the tunnel when the gate runs locally (`deploy/docker-compose.local.yml`, container `comfy-gate-local`) and its
ComfyUI proxy cannot reach the VM: a TUN-mode local proxy with fake-IP DNS breaks TLS to `COLAB_TUNNEL_HOST`, so the
gate URL answers 502 once the GPU is ready. Wake and stop still go through the gate; only ComfyUI and the Studio
take the tunnel.

Open it after every wake (Git Bash on Windows shown; on macOS the same commands work without the `export` line):

```bash
export MSYS_NO_PATHCONV=1    # keeps Git Bash from rewriting /tmp paths
# The container's /tmp is a tmpfs: `docker cp` into it silently does nothing, so stream the public key in.
docker exec -i comfy-gate-local sh -c 'cat > /tmp/kit_ed25519.pub' < ~/.ssh/id_ed25519.pub
ssh -i ~/.ssh/id_ed25519 -o IdentitiesOnly=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
  -o "ProxyCommand=docker exec -i comfy-gate-local colab ssh --proxy-mode -s comfy -i /tmp/kit_ed25519.pub" \
  -N -L 127.0.0.1:18188:127.0.0.1:8188 root@colab-runtime
```

Then open `http://127.0.0.1:18188`. For unattended work, the scripts in
[`.claude/skills/h3-video-remake/scripts/`](../.claude/skills/h3-video-remake/scripts/) wrap the rules below:
`wake_retry.sh` (wake, retry on 503, print the hardware), `tunnel_loop.sh` (this tunnel, dialing only while the gate
has a VM, re-streaming the key), `keepalive.sh` (`GET /queue` every 3 minutes), `wait_ready_fetch.sh` (fetch the
on-demand models) and `wait_fetch.py` (wait for a prompt and download its video). The loops run while a flag file in
`outputs/_run/` exists. Things that went wrong in practice:

- **One `colab ssh` per runtime.** A second one gets HTTP 429. `docker exec -i comfy-gate-local colab exec -s comfy`
  (code on stdin) still works while the tunnel holds the slot.
- **Dial only while the gate has a VM.** A reconnect loop that keeps calling `colab ssh -s comfy` after the GPU is
  released makes Colab create a CPU runtime named `comfy`. The orphan sweep stops it, but a wake can land on it
  first. Gate the loop on `/_gate/status` being between `installing` and `ready`.
- **Check the hardware after a wake.** About a minute in, `docker exec comfy-gate-local colab sessions` must show
  `Hardware: G4`, or `H100` / `A100` when the gate fell back (`accelerator` in `/_gate/status` names the choice). A
  CPU VM shows `nvidia-smi: command not found` in `data/state/session.log` and fails after the model download; stop
  and wake again. A 503 from `/tun/m/assign` means no capacity and costs nothing: with
  `COLAB_ACCELERATOR=G4,H100|A100:high-mem` the gate requests the next GPU itself, and when none is free the wake
  fails and can be retried a few minutes later.
- **Keep the gate busy during unattended work.** Jobs sent straight to `127.0.0.1:18188` without the Studio page
  are invisible to the gate. Send `GET http://localhost:8080/queue` every few minutes. The gate also stops after
  `max_session_hours` (6 by default); `POST /_gate/extend` adds an hour, so check `/_gate/status` in long runs.
- **Recreating the gate container keeps the VM but loses the tunnel key** (the tmpfs `/tmp`), and the restored
  state can look idle and trigger `auto:idle` within a minute. Start the keep-alive first, hit `/queue` right
  after the restart, and stream the key in again.
- **Reference models are on demand.** After a fresh wake of the full-precision profile, the ref2va model is not on
  disk yet; the Studio offers the download, or send `POST /_gate/fetch {"workflows":["h3-r2v"]}` and wait about
  3 minutes before submitting.
- **Stop in order.** Kill the reconnect loop first, then `POST /_gate/stop`, then confirm with
  `colab sessions`. A loop left running re-creates the CPU runtime described above.

Other models (for example an inpainting model that cleans reference frames) run on the same VM rather than the
local machine: upload inputs with `POST /upload/image`, pipe a script to `colab exec -s comfy --timeout 300`, and
fetch results from `/view?…&type=output`. Run the model in a child process so its VRAM is released; with H3
resident, about 7 GiB is free.

## Limits

- One model family per profile today: the Studio patches the stock MiniMax-H3 nodes. Other profiles keep App
  mode and the graph.
- The first run after a wake loads the models, which takes several minutes on the full-precision G4 profile.
  So does the first run after switching between text/first-frame and reference modes, because the two use
  different DiTs. The time estimate is learned from your own completed runs.
- ComfyUI keeps its queue and history in memory: a VM restart loses jobs that had not finished, and the Studio
  marks them 已中断.
