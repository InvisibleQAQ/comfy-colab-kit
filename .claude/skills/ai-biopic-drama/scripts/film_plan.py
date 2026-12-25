"""Planning helpers for the film scripts: subtitle timing, caption styles, crops, overlay runs, GPU backend.

Standard library only, so tests/test_film_plan.py runs without ffmpeg, numpy or a GPU. The rendering side is
film_kit.py; the command-line tools are assemble_film.py and mix_music.py.

Project layout these helpers read (paths relative to the project folder that holds film.json):
  film.json            [{"seg": "seg01", "file": "seg01/v1_std720.mp4", "fade_out": 0.5, "subs": "seg01/subs.json"}, ...]
                       fade_out and subs are optional.
  segNN/subs.json      {"yellow": [{"t0", "t1", "text"}], "white": [{"t0", "t1", "text"}]} on the segment clock
                       (subs_v1.json is read too). When absent, subtitles come from:
  segNN/config.json    "captions": [[t0, t1, text], ...]       yellow narration (caption only, never voiced)
  segNN/speech.json    "lines": [[start, end, speaker, text], ...]  measured speech in the H3 render -> white lines
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

FPS = 24
LEAD, TAIL = 0.08, 0.15          # a white line shows 0.08 s before the voice starts and stays 0.15 s after it ends
GAP, SEP = 0.10, 0.02            # it leaves the screen 0.1 s before the next line starts; lines never overlap

# Caption styles measured on the 1080p reference short (宫崎英高, see references/production.md step 8) and scaled
# by width / 1920. edge: black glow (Ag, blur sg, grown rg px) + drop shadow (As, offset dx/dy, blur ss, grown rs px)
# + edge darkening (Ao, grown wo px), fitted to the darkening around the original glyphs (rms < 0.01).
REF_W = 1920
STYLES_1080 = {
    "yellow": {"font": "serif_heavy", "size": 78, "fill": (253, 245, 141), "x": 109, "baseline": 735, "pitch": 79,
               "align": "left", "digit_sx": 1.0, "fade_in": 0.5, "fade_out": 0.38,
               "edge": {"Ao": 0.35, "wo": 0.0, "As": 0.87, "dx": 3.07, "dy": 2.85, "ss": 3.30, "rs": 3.24,
                        "Ag": 0.31, "sg": 10.29, "rg": 0.86}},
    "white": {"font": "sans_bold", "size": 62, "fill": (255, 255, 255), "x": 960, "baseline": 958, "pitch": 70,
              "align": "center", "digit_sx": 1.2, "fade_in": 0.0, "fade_out": 0.0,
              "edge": {"Ao": 0.08, "wo": 2.90, "As": 0.80, "dx": 5.38, "dy": 2.92, "ss": 2.87, "rs": 3.68,
                       "Ag": 0.35, "sg": 5.28, "rg": 0.61}},
}
_EDGE_LENGTHS = ("wo", "dx", "dy", "ss", "rs", "sg", "rg")   # pixel lengths scale; the A* opacities do not


def styles_for(width: int, height: int) -> dict:
    """Caption styles for a landscape frame, scaled from the 1080p measurements (1280x720 -> 2/3)."""
    if width < height:
        raise ValueError(f"{width}x{height}: caption styles are measured for landscape films only")
    s = width / REF_W
    out = {}
    for kind, st in STYLES_1080.items():
        st = dict(st)
        for k in ("size", "x", "baseline", "pitch"):
            st[k] = round(st[k] * s)
        st["edge"] = {k: (v * s if k in _EDGE_LENGTHS else v) for k, v in st["edge"].items()}
        out[kind] = st
    return out


def parse_size(text: str) -> tuple[int, int]:
    w, h = text.lower().split("x")
    return int(w), int(h)


def assembly_size(source: tuple[int, int]) -> tuple[int, int]:
    """Keep native MiniMax H3 dimensions, with the existing crop for padded Colab 720P."""
    return (1280, 720) if source == (1280, 736) else source


BACKENDS = ("cuda", "videotoolbox")


def video_backend(platform: str | None = None, env: dict | None = None) -> str:
    """GPU video backend for this machine: "videotoolbox" on macOS, "cuda" elsewhere (the Windows RTX 4090).
    KIT_VIDEO_BACKEND overrides the choice."""
    platform = sys.platform if platform is None else platform
    env = os.environ if env is None else env
    forced = (env.get("KIT_VIDEO_BACKEND") or "").strip().lower()
    if forced:
        if forced not in BACKENDS:
            raise ValueError(f"KIT_VIDEO_BACKEND={forced!r}: use one of {', '.join(BACKENDS)}")
        return forced
    return "videotoolbox" if platform == "darwin" else "cuda"


def decoder_crop(src_w: int, src_h: int, out_w: int, out_h: int) -> tuple[int, int, int, int] | None:
    """(top, bottom, left, right) to crop (in the NVDEC decoder on CUDA, with a crop filter on VideoToolbox), or None
    when the source is not a padded out size. H3 720P renders 1280x736: crop 8 rows top and bottom, no scaling (never upscale, user rule 2026-11-23)."""
    dw, dh = src_w - out_w, src_h - out_h
    if dw < 0 or dh < 0 or dw > 32 or dh > 32:
        return None
    return dh // 2, dh - dh // 2, dw // 2, dw - dw // 2


def bitstream_crop(width: int, height: int, align: int = 32) -> dict:
    """CUDA only: overlay_cuda hands NVENC frames padded to a multiple of 32 (720 -> 736 rows, green padding);
    h264_metadata marks the padding as cropped in the SPS without touching the picture."""
    out = {}
    if width % align:
        out["crop_right"] = -width % align
    if height % align:
        out["crop_bottom"] = -height % align
    return out


def out_frames(n_src: int, fps_src: float, fps: int = FPS) -> int:
    return round(n_src / fps_src * fps)


def white_from_lines(lines: list) -> list[dict]:
    """White dialogue subtitles from measured speech lines [start, end, speaker, text]."""
    white: list[dict] = []
    lines = sorted(lines, key=lambda x: x[0])
    for i, (a, b, _spk, text) in enumerate(lines):
        t0, t1 = max(0.0, a - LEAD), b + TAIL
        if i + 1 < len(lines):
            t1 = min(t1, lines[i + 1][0] - GAP)
        if white:
            t0 = max(t0, white[-1]["t1"] + SEP)
        white.append({"t0": round(t0, 3), "t1": round(t1, 3), "text": text})
    return white


def _read(p: pathlib.Path):
    return json.loads(p.read_text(encoding="utf-8"))


def segment_subs(seg_dir: pathlib.Path, override: pathlib.Path | None = None) -> dict:
    """{"yellow": [...], "white": [...]} for one segment (see the module docstring for the lookup order)."""
    if override is not None:
        return _read(override)
    for name in ("subs.json", "subs_v1.json"):
        if (seg_dir / name).exists():
            return _read(seg_dir / name)
    cfg = _read(seg_dir / "config.json") if (seg_dir / "config.json").exists() else {}
    yellow = [{"t0": a, "t1": b, "text": t} for a, b, t in cfg.get("captions", [])]
    sp = seg_dir / "speech.json"
    white = white_from_lines(_read(sp)["lines"]) if sp.exists() else []
    return {"yellow": yellow, "white": white}


def segment_line_spans(seg_dir: pathlib.Path, override: pathlib.Path | None = None) -> list[tuple[float, float]]:
    """Where people speak in one segment (segment clock), for ducking the music: speech.json when present,
    otherwise the white subtitles with their lead and tail taken off."""
    sp = seg_dir / "speech.json"
    if override is None and sp.exists():
        return [(float(x[0]), float(x[1])) for x in _read(sp)["lines"]]
    return [(w["t0"] + LEAD, w["t1"] - TAIL) for w in segment_subs(seg_dir, override).get("white", [])]


class Item:
    """One overlay image shown from t0 to t1 with optional fades (alpha curve as in the reference short)."""

    def __init__(self, img, x, y, t0, t1, fin=0.0, fout=0.0):
        self.img, self.x, self.y, self.t0, self.t1, self.fin, self.fout = img, x, y, t0, t1, fin, fout

    def alpha(self, t: float) -> float:
        if not (self.t0 <= t < self.t1):
            return 0.0
        a = 1.0
        if self.fin > 0 and t < self.t0 + self.fin:
            a = min(a, 1 - (1 - (t - self.t0) / self.fin) ** 1.5)
        if self.fout > 0 and t > self.t1 - self.fout:
            a = min(a, (1 - (t - (self.t1 - self.fout)) / self.fout) ** 1.5)
        return max(0.0, min(1.0, a))


def overlay_runs(items: list[Item], nf: int, fps: int = FPS) -> list[list]:
    """[[state, n_frames], ...]: consecutive frames with the same on-screen state share one PNG.
    state = ((item index, alpha rounded to 0.001), ...), sampled at frame centres."""
    runs: list[list] = []
    for k in range(nf):
        t = (k + 0.5) / fps
        state = tuple((i, round(a, 3)) for i, it in enumerate(items) if (a := it.alpha(t)) > 0.004)
        if runs and runs[-1][0] == state:
            runs[-1][1] += 1
        else:
            runs.append([state, 1])
    return runs
