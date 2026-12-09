"""Find subtitles H3 burned into a render by itself (it does this on some shouted lines) and print a delogo box.

usage: python burn_scan.py <render.mp4> [--thr 225] [--min 150]

Looks where H3 puts its own subtitles (measured on two 1344x768 renders: centred, y 663-726, i.e. 86-95% of the
height): the strip from 84% to 97% of the height and 20% to 80% of the width. A frame counts as "text" when it has
at least --min near-white pixels (all of R, G, B >= --thr) and they sit in a thin band (at most 7% of the frame
height), which keeps most flashes and lamps out. Runs less than 1 s apart are joined; runs shorter than 0.3 s are
dropped. Prints the runs and a delogo box for prep_clip.sh, "x:y:w:h:t0:t1" in the coordinates of the original
render (the median text box per run, padded by 16 px).

Tested on the six 卜怕苦 v3 renders: both real burned subtitles were found with the right times (a4 3.4-5.3 s,
a6 6.8-14.2 s); white helmets gave short false runs in three clean renders, and the a6 box came out 7 px short at
the bottom before the padding went up to 16 px. Check every run on a full-size frame before blurring it.
Decoding runs on the GPU where available (ffmpeg -hwaccel auto: VideoToolbox on macOS, CUDA/D3D11 on Windows).
"""
import argparse
import json
import subprocess

import numpy as np


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate", "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    s = json.loads(out)["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    return int(s["width"]), int(s["height"]), float(num) / float(den)


def scan(frames, fps, x0, y0, thr=225, min_px=150, max_span=40):
    """frames: uint8 array (n, h, w) of the strip. Returns runs [(t0, t1)] and box (x, y, w, h) or None."""
    bright = frames >= thr
    counts = bright.reshape(len(frames), -1).sum(1)
    text = np.zeros(len(frames), bool)
    for i in np.nonzero(counts >= min_px)[0]:
        rows = np.nonzero(bright[i].sum(1) > 3)[0]
        text[i] = len(rows) > 0 and rows.max() - rows.min() <= max_span
    runs, start = [], None
    for i, c in enumerate(text):
        if c and start is None:
            start = i
        if not c and start is not None:
            runs.append((start / fps, i / fps))
            start = None
    if start is not None:
        runs.append((start / fps, len(frames) / fps))
    merged = []
    for t0, t1 in runs:  # a subtitle flickers below the threshold now and then: join gaps under 1 s
        if merged and t0 - merged[-1][1] < 1.0:
            merged[-1] = (merged[-1][0], t1)
        else:
            merged.append((t0, t1))
    runs = [(t0, t1) for t0, t1 in merged if t1 - t0 >= 0.3]  # one- or two-frame blips are highlights
    # per text frame, the box of its bright pixels; per run, the median box (robust to a passing helmet); union
    boxes = []
    for t0, t1 in runs:
        per = []
        for i in range(int(round(t0 * fps)), min(int(round(t1 * fps)), len(frames))):
            if not text[i]:
                continue
            ys = np.nonzero(bright[i].sum(1) > 3)[0]
            xs = np.nonzero(bright[i].sum(0) > 1)[0]
            if len(ys) and len(xs):
                per.append((xs.min(), ys.min(), xs.max(), ys.max()))
        if per:
            boxes.append(np.median(np.array(per), axis=0))
    if not boxes:
        return runs, None
    b = np.array(boxes)
    xa, ya, xb, yb = b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max()
    return runs, (int(xa) + x0, int(ya) + y0, int(xb - xa + 1), int(yb - ya + 1))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("video")
    ap.add_argument("--thr", type=int, default=225)
    ap.add_argument("--min", type=int, default=150)
    a = ap.parse_args()
    w, h, fps = probe(a.video)
    y0, y1 = int(h * 0.84), int(h * 0.97)
    x0, x1 = int(w * 0.20), int(w * 0.80)
    bw_, bh = x1 - x0, y1 - y0
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "auto", "-i", a.video, "-vf",
                          f"crop={bw_}:{bh}:{x0}:{y0},format=rgb24", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    n = len(raw) // (bw_ * bh * 3)
    # near-white = every channel bright (keeps yellow lamps and orange vests out)
    frames = np.frombuffer(raw, np.uint8)[: n * bw_ * bh * 3].reshape(n, bh, bw_, 3).min(axis=3)
    runs, box = scan(frames, fps, x0, y0, a.thr, a.min, int(h * 0.07))
    print(f"{n} frames at {fps:g} fps, strip x {x0}-{x1}, y {y0}-{y1}")
    for t0, t1 in runs:
        print(f"  bright text {t0:.2f}–{t1:.2f} s")
    if box and runs:
        x, y, bw, bhh = box
        p = 16
        print(f"delogo: {max(x - p, 0)}:{max(y - p, 0)}:{bw + 2 * p}:{bhh + 2 * p}:{runs[0][0]:.2f}:{runs[-1][1]:.2f}")
    else:
        print("no burned-in text found")


if __name__ == "__main__":
    main()
