"""Quick check of one H3 render against its segment folder: length, where speech is, what Qwen omni hears, a sheet.

usage: python qc_seg.py <segNN folder> <render.mp4>

Reads segNN/config.json ("dur", optional "speech" = original line times for remakes) and segNN/lines.txt (one
expected line per row). Prints the render length, speech intervals (silencedetect), Qwen's transcription with
start/end, speaker letter and a voice note, whether it hears music or extra voices, and the expected lines.
Writes segNN/qc/<render>_qc.txt (Qwen's answer) and segNN/sheet_<render>.jpg (one frame every 0.5 s).
Then look at the sheet yourself and measure F0 per line with f0.py when two speakers could be confused.
Needs the h3-video-remake scripts (remake_tools.py, llm.py) and BAI_LIAN_* in the repo .env ("Qwen" here means
whatever llm.py's `qwen` word points at: Qwen omni, or Gemini on Vertex AI with BAI_LIAN_PROTOCOL=VERTEX).
"""
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REMAKE = HERE.parents[1] / "h3-video-remake" / "scripts"
PROMPT = ("这是一段约 %.0f 秒的短剧音轨。请逐句转写你听到的所有人声（含语气词），每句给起止秒数（精确到 0.1）、"
          "说话人（A/B/C 区分不同嗓音）、音色一句话。再回答：有没有背景音乐？有没有多余的、重复的或含糊不清的人声？"
          '只输出 JSON：{"lines":[{"start","end","speaker","text","voice"}],"bgm":"...","extra":"..."}')


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    seg, mp4 = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2]).resolve()
    cfg = json.loads((seg / "config.json").read_text(encoding="utf-8"))
    tag = mp4.stem
    qc = seg / "qc"
    qc.mkdir(exist_ok=True)

    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(mp4)], capture_output=True, text=True).stdout.strip())
    print(f"{seg.name} {tag}: {dur:.3f} s (planned {float(cfg.get('dur', 0)):.3f} s)")
    sp = subprocess.run([sys.executable, str(REMAKE / "remake_tools.py"), "speech", str(mp4)],
                        capture_output=True, text=True).stdout
    iv = [tuple(map(float, m)) for m in re.findall(r"([\d.]+)-\s*([\d.]+)", sp)]
    print("speech:", " ".join(f"{a:.2f}-{b:.2f}" for a, b in iv if b - a >= 0.15))
    if cfg.get("speech"):
        print("original:", " | ".join(f"{s[0]:.2f}-{s[1]:.2f} {s[2]}" for s in cfg["speech"]))

    mp3, prompt, out = qc / f"{tag}_qc.mp3", qc / "qc_prompt.txt", qc / f"{tag}_qc.txt"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp4), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k",
                    str(mp3)], check=True)
    prompt.write_text(PROMPT % dur, encoding="utf-8")
    r = subprocess.run([sys.executable, str(REMAKE / "llm.py"), "qwen", str(mp3), str(prompt), str(out)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=seg)
    if not out.exists():
        print("qwen failed:", (r.stderr or r.stdout)[-800:])
    else:
        txt = out.read_text(encoding="utf-8")
        try:
            j = json.loads(txt[txt.index("{"):txt.rindex("}") + 1])
            for x in j.get("lines", []):
                print(f"  heard {x.get('start')}-{x.get('end')} {x.get('speaker')}: {x.get('text')}  [{x.get('voice', '')}]")
            print("  bgm:", j.get("bgm"), "| extra:", j.get("extra"))
        except ValueError:
            print(txt[:800])
    lines_p = seg / "lines.txt"
    if lines_p.exists():
        lines = [x.strip() for x in lines_p.read_text(encoding="utf-8").splitlines() if x.strip()]
        print("expected:", " | ".join(lines))

    sheet = seg / f"sheet_{tag}.jpg"
    subprocess.run([sys.executable, str(HERE / "sheet.py"), str(mp4), "0", f"{dur - 0.05:.2f}", "0.5", str(sheet),
                    "--cols", "8", "--cell", "240"], capture_output=True)
    print("sheet:", sheet)


if __name__ == "__main__":
    main()
