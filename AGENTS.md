# AGENTS.md — Comfy Colab Kit

Guide for AI coding agents working **on** this repository.
- To **use** a deployed gate (wake, generate, stop), read [docs/AGENT_SKILL.md](docs/AGENT_SKILL.md) or use [skills/comfy-colab-kit/](skills/comfy-colab-kit/).
- To **maintain** workflow UI & App Mode forms, read [docs/APP_MODE.md](docs/APP_MODE.md) or use [skills/comfy-workflow-ui/](skills/comfy-workflow-ui/).
- To **create original shorts in the 智识科普 style**, use [智识科普风格原创](.claude/skills/智识科普风格原创/SKILL.md) for series planning, visual questions, scripts, prompts, sound and delivery. Its storyboard checker is tested by `tests/test_zhishi_plan.py`.
- To **remake a reference video** segment by segment with MiniMax-H3 (picture, characters, voices, subtitles), use [.claude/skills/h3-video-remake/](.claude/skills/h3-video-remake/).
- To **write or check a MiniMax-H3 prompt** (T2V, first/last frame, references, pinned anchors, dialogue), use [.claude/skills/h3-prompt/](.claude/skills/h3-prompt/); its lint is tested by `tests/test_h3_prompt_lint.py`.
- To **analyze why a Douyin account works** (profile grid, collections, contrast samples, GPU proxies, model viewing, evidence-labelled report), use [.claude/skills/douyin-account-breakdown/](.claude/skills/douyin-account-breakdown/); its grid parser is tested by `tests/test_douyin_parse_works.py`.
- To **make a science short the 大圆镜 way** (what makes 大圆镜科普 work and how to absorb it, from topic and unifying metaphor through script, storyboard, AI visuals, sound and packaging to cover and caption), use [.claude/skills/dayuanjing-kepu-video/](.claude/skills/dayuanjing-kepu-video/); its optional script checker is tested by `tests/test_kepu_script_check.py`.
- To **make a photoreal AI character short** of a real person (game creator, founder, athlete) the way the hit 宫崎英高 short does it (caption-only narration plus spoken lines, a hook in the first seconds, a clear 起承转合, two-second shots, how the magnetic lead voice and the voice contrasts are built plus a 10-voice library cut from it, H3 production, packaging, pre-publish checks, and what remaking it taught us), use [.claude/skills/ai-biopic-drama/](.claude/skills/ai-biopic-drama/); its script checker is tested by `tests/test_drama_check.py`.
- To **make a 「人民的超级英雄」 story short** (a foreign hero, villain or monster comes to China, an elder gives it a Chinese name, its harmful power turns into public works one deed at a time, a disaster climax and a 「one of us」 ending), use [.claude/skills/renmin-hero-drama/](.claude/skills/renmin-hero-drama/): beat measurements of the Douyin hits, the technique catalogue, AutoDL fallback, burned-subtitle scan, 花字 packaging; its story checker and subtitle scanner are tested by `tests/test_renmin_story_check.py`.
- To **scaffold a new model profile** or **adapt a fork of this gateway for another Colab GPU workload** (vLLM, Ollama, Forge, Gradio, etc.), read [docs/AGENT_SCAFFOLDING.md](docs/AGENT_SCAFFOLDING.md).
- To **make any video**, read [Making videos](#-making-videos) at the end of this file first, then the skill for the film type.

---

## 🧭 Monorepo Module Map

The repository is structured as a clean engineering monorepo:

| Path | Primary Module | Role | Notes |
|---|---|---|---|
| `apps/gate/` | Gateway App | aiohttp gateway, auth middleware, background loop, state machine | `build_app(settings, colab, profiles, run_background)` is the test seam |
| `apps/gate/web/` | Web UI | Wake page (`index.html`), `bg.js`, `overlay.js` (App ⇄ Graph via `Comfy.ToggleLinear`) | Zero-RTT SSR-like injection, no build step |
| `apps/site/` | Landing App | Promo marketing & architecture documentation showcase | Pure static HTML/CSS/JS (Cloudflare Pages) |
| `packages/colab/` | VM Runtime | Runs in Colab kernel; prints `KIT_STAGE/KIT_PROGRESS/KIT_READY/KIT_FAILED` | stdlib + huggingface_hub only |
| `packages/colab/studio/` | Studio page | One-page video maker shipped as the kit node's frontend extension (`docs/STUDIO.md`) | Patches the frontend's `graphToPrompt()` output only; `patch.js` and `queue.js` are unit-tested by `tests/studio/` |
| `packages/cli/` | CLI Tool | `ckit` command line utility for operators and agents | Python stdlib CLI |
| `packages/schemas/` | Schema Package | JSON schema (`profile.schema.json`) | Validates all profiles |
| `profiles/examples/` | Community Profiles | `moss-image` (primary), `flux-klein`, `wan-ltx-video`, `sd-latest`, `qwen-image`, `minimax-h3-image`, `minimax-h3-video` | Community workflows only |
| `profiles/custom/` | User Profiles | User-defined custom model profiles mount | Re-read dynamically on wake |
| `deploy/` | Deployment | Dockerfile, compose, Caddyfile snippet | Container run as uid 10001 |
| `docs/` | Documentation | Product & architecture guides, including `docs/APP_MODE.md` | English only, no secrets |
| `skills/` | Agent Skills | Operator skill (`comfy-colab-kit`) & UI skill (`comfy-workflow-ui`) | Self-contained agent runbooks |
| `scripts/` | Tooling | `check-secrets.sh`, `validate-profile.py`, `cf-setup.sh` | Run before commit |
| `tests/` | Tests | Pytest test suite | Run with `python3 -m pytest -q` |

## 🔁 State machine

```
sleeping → allocating → installing → downloading → booting → smoke_testing → ready
   ▲            └──────────── any boot state ─── fail ──→ failed ──→ stopping ─┐
   └──────────────────────────────── stopping ←── stop (any non-sleeping) ─────┘
ready → switching → (downloading | booting | ready)          failed → allocating (retry)
installing|downloading → ready   (setup found ComfyUI already running on a reused VM)
```

Billing states (CU accrues): every boot state, `ready`, `switching`, `failed` — except that `allocating` and
`failed` accrue only once Colab has assigned a VM (`Session.vm_assigned`); a `colab new` that keeps answering 503
creates no VM and costs nothing.

## 🚨 Rules that must not be broken

1. **Zero secrets in git.** No tokens, keys, cookies, real e-mails or private hostnames in code, docs, tests or
   profiles. Secrets are `*_FILE` paths only. Run `scripts/check-secrets.sh` before every commit.
2. **The gate is the only holder of the Colab token** and the only caller of `colab new/stop`.
3. **One VM per gate.** All wakes go through `Session.wake()` under `Session.lock`; joining must stay the default.
4. **Verify the Access JWT** (RS256, AUD, issuer) before trusting any identity; owner checks use the JWT e-mail.
5. **Profiles reference, never vendor, models.** Workflows must be community-published with `source` + `license`;
   do not author workflows. Vendor a workflow file (unchanged, with `upstream_url` + `upstream_sha256`) only
   when it is Apache-2.0 or MIT; anything else (no license, GPL, non-OSI, gated) → reference by URL.
6. Keep `schemas/profile.schema.json`, `gate/profiles.py`, `docs/PROFILES.md` and tests consistent.
6b. **Never hand-edit `assets/architecture/flow*.svg`.** They are generated by
   `python3 scripts/build-architecture-svg.py`; edit the generator instead. The layout is *computed*:
   Graphviz (through `scripts/dot-layout.mjs`) decides where every box goes and how every line
   reaches it, so there are no coordinates to derive by hand. The generator only draws what a box
   looks like. Two guards keep it honest: `tests/test_architecture_svg.py` checks the structural
   invariants, and `scripts/check-svg-layout.py` opens the rendered SVG in a real browser and fails
   on text that overflows its box, text that collides, or a moving light that is not bound to a
   drawn path. The layout step needs `npm install` (Graphviz is shipped as WebAssembly, so no
   system package is required).
6d. **The layout checker has a twin in the svg-illustration skill.**
   `scripts/check-svg-layout.py` and
   `~/.claude/skills/svg-illustration/scripts/svg_layout_check.py` are the same
   file. Change a rule in one, copy it to the other, and `diff` them — otherwise
   the skill teaches one set of rules while CI enforces another.
6e. **The bench in the top right is generated too.** `node scripts/build-hero.mjs` builds
   `assets/architecture/hero.svg` from the anatomy kit (`scripts/kit/`), and the diagram
   generator inlines it. Edit the builder, never the SVG. It has to stay pure vector and
   filter-free: the diagram is shown as an `<img>`, where a script does not run and a blur
   filter is repainted every frame.
6c. **`assets/architecture/flow.spec.json` is the diagram's source of truth.** Every box, its size,
   its wording in both languages and every wire is declared there — no coordinates, no drawing
   instructions. Change the picture by changing the spec, then re-run the generator. The Python
   side only knows how to *draw* a kind of box; it must not carry wording of its own.
7. `docs/` contains finished product documentation only — no scratch notes, no TODO dumps.

## ⚠️ Known pitfalls

- ComfyUI rejects requests whose `Origin` host differs from `Host`; the proxy rewrites both to the backend host.
- SSE and `/ws` need streaming through Caddy (`flush_interval -1`, no read timeout).
- `colab exec` output stops when the gate restarts; the session re-attaches by probing the backend.
- App-mode metadata keys (`extra.linearData`, `extra.linearMode`) come from the ComfyUI frontend ≥ 1.41.13;
  pin `frontend.package` in profiles. Never serialize `widgets` on node JSON dictionaries; widget labels
  persist through canonical backing slots with `widget: {name: wname}` (see `docs/APP_MODE.md`).
- macOS ships bash 3.2: shell scripts must avoid `mapfile`, `${var,,}` etc.
- The Studio overlay sits on top of a live ComfyUI page: it must swallow key, paste and drop events (ComfyUI's
  Ctrl+Enter would queue the hidden graph) and close the temporary tab each conversion opens (the frontend
  restores open tabs on reload).
- Through an SSH tunnel the gate cannot see the Studio: it renews a `/_gate/presence` lease and pings `/queue`
  from a Web Worker timer. A background tab's own timers drop to about once a minute after 5 minutes, and that
  let `page_closed` release the GPU mid-render.

## 🧪 Tests & verification

```bash
pip install -e ".[dev]"
python -m pytest -q                 # state machine, auth, auto-stop config, profiles/schema, shared session, app
python scripts/validate-profile.py  # all example profiles
bash scripts/check-secrets.sh       # must print "secret scan: clean"
```

Tests never call Google or Cloudflare: `tests/fakes.py::FakeColab` replaces the CLI.

## 🚀 Version bump & Release SOP

Automated release pipelines trigger **strictly on git tags (`v*`)**:
- `.github/workflows/publish-ghcr.yml`: builds and pushes Docker images (`ghcr.io/firetable/comfy-colab-kit:<tag>`, `latest`)
- `.github/workflows/release.yml`: builds Python wheels/sdists via `python -m build` and publishes a GitHub Release with assets

### 1. Synchronize Version Numbers
When releasing a new version `vX.Y.Z`, bump the version string across all 5 canonical locations:
- `pyproject.toml` (`[project].version`)
- `apps/gate/__init__.py` (`__version__`)
- `apps/gate/openapi.yaml` (`info.version`)
- `packages/cli/cli.py` (`CLI_VERSION`)
- `packages/cli/mcp_server.py` (`SERVER_VERSION` & `DEFAULT_UA` `ckit/X.Y.Z`)

### 2. Verify Pre-flight Checks
Run the full test suite and scanners:
```bash
python -m pytest -q
python scripts/validate-profile.py
bash scripts/check-secrets.sh
```

### 3. Commit and Tag
```bash
git add pyproject.toml apps/gate/__init__.py apps/gate/openapi.yaml packages/cli/cli.py packages/cli/mcp_server.py AGENTS.md
git commit -m "chore(release): bump version to vX.Y.Z"
git push origin main

git tag -a vX.Y.Z -m "Release vX.Y.Z: <summary of changes>"
git push origin vX.Y.Z
```

### 4. Monitor CI Release Workflows
Check GitHub Actions progress until both `publish-ghcr` and `release` workflows are green:
```bash
gh run list --limit 4
```

## 📝 Commit conventions

English-only Conventional Commits: `<type>(<scope>): <imperative summary>` — e.g. `feat(gate): add extend endpoint`.
Stage files by explicit path (never `git add -A`).

## 🎬 Making videos

The user's standing rules for AI video work. They hold for every film type; the skills carry the details and
the evidence. Work products go to `outputs/` (gitignored).

**Google Drive delivery.** Use **BrowserOS neo** to upload every completed video, including a requested
review cut, directly into its Google Drive folder. Reuse the folder for the same request. Create a new
folder only as needed. Check the parent folder for existing numbers and take the next available number
from `01` through `99`. Use `NN_YYYY-MM-DD_HH时_项目名` with the current local date and hour (`00`–`23`)
when creating the folder, for example `01_2026-12-25_19时_田里六个字`. Verify that the video is in the
folder and return both links to the user.

| Film type | Modeled on | Skill |
|---|---|---|
| Original visual quiz or explainer | 智识科普 (names, idioms, comparisons and processes) | [智识科普风格原创](.claude/skills/智识科普风格原创/SKILL.md) |
| Segment-by-segment remake of a reference video | Douyin shorts (a tank short, the 宫崎英高 short) | [h3-video-remake](.claude/skills/h3-video-remake/) |
| Science short | 大圆镜科普 (our GTA film) | [dayuanjing-kepu-video](.claude/skills/dayuanjing-kepu-video/) |
| Character drama about a real person | the 宫崎英高 comeback short (our 《影之刃零》 film) | [ai-biopic-drama](.claude/skills/ai-biopic-drama/) |
| 「人民的超级英雄」 story (a foreign IP character serves the people in China) | the 万磁侠 / 贞子 / 变形机器人 / 队长 hits (our 卜怕苦 film) | [renmin-hero-drama](.claude/skills/renmin-hero-drama/) |
| 3D nostalgia short with a fixed trio of kids (remake or same formula) | the 书呆与怪胎 account (偷菜 / 黑网吧 / GTA6 hits; our 偷菜 remake) | [shudai-guaitai-drama](.claude/skills/shudai-guaitai-drama/) |

Before a new kind of film, break down a hit account with
[douyin-account-breakdown](.claude/skills/douyin-account-breakdown/) and turn what it teaches into a skill.
Write and lint every H3 prompt with [h3-prompt](.claude/skills/h3-prompt/).

1. **Topic and facts.** A fact sheet in which every number has a source.
2. **Structure.** Learn a hit's structure (起承转合, or one unifying metaphor), never its plot. Name the subject
   and show the conflict in the first 3 s. End by elevating the subject itself, not with a real-world lesson.
3. **Script.** A shot table: picture, caption narration, spoken lines. Run the skill's checker. Write numbers
   the way they must be spoken: 911 → 「九幺幺」 (subtitle 9·11); a 1 inside a digit string is read 幺.
4. **Characters and assets.** GPT-image draws the character refs and each shot's first frame. A recurring
   character keeps one ref image and one voice for the whole film; only a different age may change the face.
   - **Real people: a resemblance, never an exact likeness** (神似即可，禁止一模一样).
   - **Real things** (companies, logos, game covers, products, landmarks) **may be exact**: use the real image
     (Wikimedia) as the reference, composite it into a first frame, generate in Studio 首尾帧 mode.
   - Speakers: in remakes and adaptations the user assigns every line (ask, never trust a model's guess); in
     original films the script decides.
5. **Segments.** At most 15 s each, with boundaries on real cuts.
6. **Generation.** Default to **MiniMax H3** through the gate API at native **768P**. Use 2K only on request.
   Open [Studio](http://127.0.0.1:8080/_gate/studio) via BrowserOS neo, select **MiniMax H3** and use
   `studioUpload` for files. No GPU wake, SSH tunnel or further setup is needed. For programmatic access,
   use the [gate's MiniMax H3 endpoints](docs/AGENT_SKILL.md#minimax-h3-video).
   Record the task ID and check it before retrying an uncertain submission. For both modes submit one
   segment, wait, download and check it before the next. Never queue a batch.

   **Colab only when requested.** Ask the user before every wake (the G4 costs about 10 CU/h). When Colab has no G4 the gate falls
   back to an H100 or an 80 GB A100 (`COLAB_ACCELERATOR=G4,H100|A100:high-mem`, one VM at a time); `accelerator` in
   `/_gate/status` says which one you got. Wake `minimax-h3-video-full`,
   open the SSH tunnel and a keep-alive ([docs/STUDIO.md](docs/STUDIO.md#working-through-an-ssh-tunnel)),
   drive the Studio with BrowserOS neo without real clicks (uploads through the saved `studioUpload` helper;
   never reload or close ComfyUI tabs mid-run). Full bf16, standard 20 steps, Lightning off, 720P (768P only
   if asked).
7. **Per-segment QC.** The `GEMINI_*` model watches the picture; the `BAI_LIAN_*` model (Qwen omni, or Gemini on
   Vertex AI when `BAI_LIAN_PROTOCOL=VERTEX`) hears the lines and speakers; add F0 measurements and contact sheets. Redo only the failing segment. Remakes add an A/B clip.
8. **Assembly, on the local GPU only.** The scripts pick the backend from the platform
   (`KIT_VIDEO_BACKEND=cuda|videotoolbox` overrides):
   - Windows, RTX 4090: NVDEC, `scale_cuda`, `overlay_cuda`, NVENC (plus a libplacebo/Vulkan pass from the BtbN
     ffmpeg).
   - macOS (Apple Silicon, Homebrew ffmpeg): VideoToolbox decode, `scale_vt`, `h264_videotoolbox`. FFmpeg has no
     VideoToolbox overlay, so on the Mac the caption overlay and the crop are the only CPU filters allowed
     (user decision, 2026-12-07).

   Never libx264/libx265 or other CPU filters (`scale`, `ass`, `subtitles`); `-c copy` and audio work are fine.
   For MiniMax H3, use native 768P by default or native 2K when requested. Keep the source MP4 at the selected
   resolution. For Colab 720P, crop to
   1280×720 (720×1280 vertical). Never upscale. Subtitles are PIL-drawn transparent
   PNGs fed to one overlay. Music ducks under speech;
   loudness −14 LUFS. Never burn in an AI label (「AI生成」 badge, watermark); the user declares AI on the
   platform.
9. **Title, cover, caption.** The title states the character arc or a hook. Covers: GPT-image on a poster
   template, then zoom into every glyph and redraw wrong ones in PIL. Avatars, logos and titles start from the
   content, never from the obvious pun on a name.
10. **Before publishing.** Run `yuwen-publish-precheck` on script, caption and cover text.
11. **Wrap-up.** If Colab was used, stop the tunnel loop, then the G4, and confirm with `colab sessions`. Write a HANDOFF. After
    the user accepts the film, fold the lessons into the skill.

Always:
- ML inference (LaMa and the like) runs on the G4 through `colab exec`; the local GPU (the 4090 on Windows,
  VideoToolbox on the Mac) is for ffmpeg only.
- Use the model name alone in H3 instructions, the UI, replies and handoffs. Describe generation as
  「用 MiniMax H3 生成视频」 or, for Colab, 「用 G4 跑 MiniMax H3 工作流生成」. Local assembly is 「拼接」.
- `.env` values are read, never printed or committed. GPT-image runs through `gpt-image-2-skill` with
  `--provider openai` and `.env` `GPT_IMAGE_*`; the relay changes often, so read it fresh each time.
- `gpt-image-2-skill`, `rea-video`, `yuwen-publish-precheck` and BrowserOS neo are user-level tools, not part
  of this repo. If one is missing, say so instead of working around it silently.
