"""Median pitch (F0) per time window, to tell voices apart and catch a line spoken in the wrong voice.

usage: python f0.py <media> [a-b ...]      (no windows = the whole file)
Autocorrelation on 40 ms Hann frames (16 kHz mono, 10 ms hop, 60-400 Hz, voiced when the peak is above 0.45 of
frame energy). Numpy only. PBZ v3: Liang 143-184 Hz vs Christian 104-124 Hz exposed a 「来」 in the wrong voice.
"""
import subprocess
import sys

import numpy as np

SR = 16000


def load(path: str, a: float | None = None, b: float | None = None) -> np.ndarray:
    win = ["-ss", str(a), "-t", str(b - a)] if a is not None else []
    raw = subprocess.run(["ffmpeg", "-v", "error", *win, "-i", path, "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768


def f0(x: np.ndarray) -> np.ndarray:
    out, n, hop = [], 640, 160
    lo, hi = SR // 400, SR // 60
    w = np.hanning(n)
    for i in range(0, len(x) - n, hop):
        fr = x[i:i + n] * w
        if np.sqrt((fr ** 2).mean()) < 0.01:
            continue
        ac = np.correlate(fr, fr, "full")[n - 1:]
        k = lo + int(np.argmax(ac[lo:hi]))
        if ac[k] > 0.45 * ac[0]:
            out.append(SR / k)
    return np.array(out)


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    path, wins = sys.argv[1], sys.argv[2:]
    for w in wins or [None]:
        a, b = map(float, w.split("-")) if w else (None, None)
        v = f0(load(path, a, b))
        label = w or "whole"
        if len(v):
            print(f"{label:>12}  median F0 {np.median(v):6.1f} Hz  p25 {np.percentile(v, 25):6.1f}  "
                  f"p75 {np.percentile(v, 75):6.1f}  voiced frames {len(v)}")
        else:
            print(f"{label:>12}  no voiced frames")


if __name__ == "__main__":
    main()
