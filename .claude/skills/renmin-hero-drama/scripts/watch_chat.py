"""Run douyin-account-breakdown/scripts/watch.py with GEMINI_PROTOCOL=OPENAI_RESPONSE turned into "chat".

GEMINI_PROTOCOL=OPENAI_RESPONSE sends the video as input_file and the gateway answers 400 "Input file must be a
valid PDF"; the chat channel (video_url) works. Any other protocol, e.g. VERTEX, passes through unchanged.
.env and the skill script stay untouched.

usage: watch_chat.py gemini <prompt.txt> <out.md> <video.mp4>   (same arguments as watch.py)
"""
import pathlib
import sys

S = pathlib.Path(__file__).resolve().parents[2] / "douyin-account-breakdown/scripts/watch.py"  # sibling skill
sys.path.insert(0, str(S.parent))
import watch  # noqa: E402

_load = watch.load_env


def load_env() -> dict:
    e = _load()
    if e.get("GEMINI_PROTOCOL", "").upper() == "OPENAI_RESPONSE":
        e["GEMINI_PROTOCOL"] = "chat"
    return e


watch.load_env = load_env
if __name__ == "__main__":
    watch.main()
