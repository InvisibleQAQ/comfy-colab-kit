# Local media services

The [Claude Code commands](../CLAUDE.md#media-apis-in-claude-code) use Python 3 and curl.
They send text and inline media to the gate on `127.0.0.1:8080`. The gate selects the provider,
model and credentials. It works while Colab sleeps.

## Operator setup

Use [local Compose](DEPLOY_LOCAL.md). It mounts the private configuration read-only at
`MEDIA_CONFIG_FILE=/run/media.env`. Keep the port bound to loopback. Any local process
with access to this unauthenticated port can make billable requests.

| Command | Private settings |
|---|---|
| `ask gemini` | `GEMINI_PROTOCOL=GEMINI`, `GEMINI_MODEL`, `GEMINI_BASE_URL`, `GEMINI_API_KEY_FILE` |
| `ask qwen` | `BAI_LIAN_PROTOCOL=GEMINI`, `BAI_LIAN_MODEL`, `BAI_LIAN_BASE_URL`, `BAI_LIAN_API_KEY_FILE` |
| `image` | `GPT_IMAGE_BASE_URL`, `GPT_IMAGE_MODEL`, `GPT_IMAGE_API_KEY_FILE` |
| `voices`, `speech` | `AZURE_REGION`, `AZURE_KEY_FILE`, optional `AZURE_VOICE` |
| AutoDL skill | `AUTODL_TOKEN_FILE` |

Use HTTPS gateway roots for Gemini and the API base including its version for Images.
The two analysis channels use Gemini's native `generateContent` protocol. Standalone skill
scripts retain their other transports outside Claude Code. Key paths are relative to the
configuration file, so `secrets/example` resolves under `/run/secrets` in Compose.
The gate rereads these files for each call. Make them readable by the gate user.

After upgrading, run `docker compose -f deploy/docker-compose.local.yml up -d` from the host.
Check `python3 scripts/media.py status` for configuration availability. It makes no provider
requests. `python3 scripts/media.py voices` checks Azure access without synthesizing audio.

## Requests

The local owner routes require `X-Kit-Media: 1` and reject browser origins.
`GET /_gate/media` returns readiness flags. `POST /_gate/media/{operation}` accepts JSON
up to 64 MiB including base64. Use UTF-8 prompts and one optional MP4, audio clip or image
for analysis. Speech takes plain text and returns 24 kHz mono WAV.

The AutoDL fallback uses the existing single-segment configuration and records the task ID.
After approval, submit once and resume with the saved ID if interrupted.

```sh
script=.claude/skills/renmin-hero-drama/scripts/autodl.py
KIT_MEDIA_GATE=1 python3 "$script" submit outputs/seg01/config.json
KIT_MEDIA_GATE=1 python3 "$script" wait "$TASK_ID" outputs/seg01/render.mp4
```
