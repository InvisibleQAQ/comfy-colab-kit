# CLAUDE.md

Read [AGENTS.md](AGENTS.md) first — it is the source of truth for this repository.

The six rules that matter most:

1. Never commit or print secrets; secrets are `*_FILE` paths. Run `bash scripts/check-secrets.sh` before committing.
2. Only `gate/session.py` (`Session.wake` / `Session.stop`) may start or stop Colab; one VM per gate, wakes join.
3. Identity comes from the verified Cloudflare Access JWT, never from a plain header.
4. Profiles reference community workflows and models by public URL with source + license; never author or vendor them.
5. Workflows stay untouched: never serialize `widgets` or inject artificial inputs into node JSON; App mode config lives strictly in `extra.linearData` (see `docs/APP_MODE.md` and `skills/comfy-workflow-ui/SKILL.md`).
6. `python -m pytest -q` must pass; keep schema, `gate/profiles.py`, docs and tests in sync.

Making a video (remake, science short, character drama, 「人民的超级英雄」 story): follow **Making videos** at the end of AGENTS.md before
anything else. Real people get a resemblance, never an exact likeness; real companies and logos may be exact.

**Google Drive delivery.** Use **BrowserOS neo** to upload every completed video, including a requested
review cut, directly into its Google Drive folder. Reuse the folder for the same request. Create a new
folder only as needed. Check the parent folder for existing numbers and take the next available number
from `01` through `99`. Use `NN_YYYY-MM-DD_HH时_项目名` with the current local date and hour (`00`–`23`)
when creating the folder, for example `01_2026-12-25_19时_田里六个字`. Verify that the video is in the
folder and return both links to the user.

## Media APIs in Claude Code

Keep the sandbox enabled. Never open, source or copy private configuration, even when a skill
asks for provider settings. Use the local gate from the repo root. Start with
`python3 scripts/media.py status`. A missing provider or an unreachable gate requires operator attention.

```sh
python3 scripts/media.py ask gemini outputs/prompt.txt outputs/analysis.md --media outputs/clip.mp4
python3 scripts/media.py ask qwen outputs/prompt.txt outputs/lines.txt --media outputs/voice.wav
python3 scripts/media.py image outputs/prompt.txt outputs/frame.png --size 1536x1024
python3 scripts/media.py voices --locale zh-CN
python3 scripts/media.py speech outputs/lines.txt outputs/voice.wav --voice zh-CN-YunjianNeural
```

Omit `--media` for text only. Add `--reference outputs/ref.png` to edit one image.
The existing `llm.py`, `watch.py` and `autodl.py` commands select the gate under Claude Code.
Use `KIT_MEDIA_GATE=1` when a launcher strips `CLAUDECODE`. For video, default to **MiniMax H3** through the
[gate API](docs/AGENT_SKILL.md#minimax-h3-video) at native **480P**. Use 768P, 2K or Colab only on request.
Get approval before using AutoDL and check the task ID before retrying any uncertain submission.
See [local media services](docs/MEDIA_API.md) for configuration and limits.
