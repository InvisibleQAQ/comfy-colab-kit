"""Contact sheet with time labels, plus an optional sheet of the bottom subtitle band.

usage: python sheet.py <video> <start> <end> <step> <out.jpg> [--cols 6] [--cell 320] [--subs]
--subs also writes <out>_subs.jpg: the bottom-centre subtitle band of each frame at half resolution.
"""
import argparse
import io
import subprocess

from PIL import Image, ImageDraw, ImageFont


def label_font():
    for path in ("C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                 "/System/Library/Fonts/Helvetica.ttc"):
        try:
            return ImageFont.truetype(path, 18)
        except OSError:
            continue
    return ImageFont.load_default()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("video"); ap.add_argument("start", type=float); ap.add_argument("end", type=float)
    ap.add_argument("step", type=float); ap.add_argument("out")
    ap.add_argument("--cols", type=int, default=6); ap.add_argument("--cell", type=int, default=320)
    ap.add_argument("--subs", action="store_true")
    a = ap.parse_args()

    def grab(t):
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", a.video, "-frames:v", "1",
                            "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
        return Image.open(io.BytesIO(r.stdout)).convert("RGB")

    font = label_font()
    ts, t = [], a.start
    while t < a.end - 1e-6:
        ts.append(round(t, 3)); t += a.step
    frames = [grab(t) for t in ts]
    W, H = frames[0].size
    cw = a.cell; ch = round(H * cw / W)
    rows = (len(frames) + a.cols - 1) // a.cols
    sheet = Image.new("RGB", (cw * a.cols, ch * rows), "black")
    d = ImageDraw.Draw(sheet)
    for i, (f, t) in enumerate(zip(frames, ts)):
        x, y = (i % a.cols) * cw, (i // a.cols) * ch
        sheet.paste(f.resize((cw, ch)), (x, y))
        d.rectangle([x, y, x + 74, y + 22], fill="black"); d.text((x + 3, y + 1), f"{t:.2f}", fill="yellow", font=font)
    sheet.save(a.out, quality=85)
    if a.subs:
        bw, bh = int(W * 0.5), int(H * 0.09)
        x0, y0 = (W - bw) // 2, int(H * 0.80)
        sw, sh, cols = bw // 2, bh // 2, 3
        rows = (len(frames) + cols - 1) // cols
        s2 = Image.new("RGB", (sw * cols, sh * rows), "black"); d2 = ImageDraw.Draw(s2)
        for i, (f, t) in enumerate(zip(frames, ts)):
            x, y = (i % cols) * sw, (i // cols) * sh
            s2.paste(f.crop((x0, y0, x0 + bw, y0 + bh)).resize((sw, sh)), (x, y))
            d2.text((x + 2, y + 1), f"{t:.2f}", fill="yellow", font=font)
        s2.save(a.out.replace(".jpg", "_subs.jpg"), quality=85)
    print(a.out, len(frames), "frames")


if __name__ == "__main__":
    main()
