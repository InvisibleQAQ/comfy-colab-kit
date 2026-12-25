"""Call local media services from Claude Code."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # Also works with python -I.
from media_client import ask, inline, request, save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status", help="check configuration without calling any provider")
    voices = commands.add_parser("voices", help="list available speech voices")
    voices.add_argument("--locale", default="zh-CN")
    query = commands.add_parser("ask", help="analyze text or one image, video or audio clip")
    query.add_argument("channel", choices=["gemini", "qwen"])
    query.add_argument("--media")
    image = commands.add_parser("image", help="generate an image or edit one reference")
    image.add_argument("--size", default="1024x1024")
    image.add_argument("--reference")
    speech = commands.add_parser("speech", help="synthesize plain text to WAV")
    speech.add_argument("--voice")
    for command in (query, image, speech):
        command.add_argument("prompt", type=Path, help="UTF-8 text file")
        command.add_argument("output")

    args = parser.parse_args()
    if args.action == "status":
        print(request().decode())
    elif args.action == "voices":
        print(request("voices", {"locale": args.locale}).decode())
    elif args.action == "ask":
        ask(args.channel, args.media, args.prompt, args.output)
    elif args.action == "image":
        data = {"prompt": args.prompt.read_text(encoding="utf-8"), "size": args.size}
        if args.reference:
            data["reference"] = inline(args.reference)
        save(args.output, request("image", data))
    else:
        data = {"text": args.prompt.read_text(encoding="utf-8")}
        if args.voice:
            data["voice"] = args.voice
        save(args.output, request("speech", data))


if __name__ == "__main__":
    main()
