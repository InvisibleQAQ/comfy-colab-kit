"""Rendering side of the film scripts: ffprobe/ffmpeg calls, audio as numpy, PIL-drawn captions, GPU encode.

Needs Python numpy, Pillow and scipy, and ffmpeg/ffprobe on PATH with the GPU backend of this machine
(film_plan.video_backend; KIT_VIDEO_BACKEND overrides):
  cuda          Windows + RTX 4090: NVDEC h264_cuvid, scale_cuda, overlay_cuda, h264_nvenc. Nothing on the CPU.
  videotoolbox  macOS (Homebrew ffmpeg): VideoToolbox decode, scale_vt, h264_videotoolbox. FFmpeg has no VideoToolbox
                overlay, so on the Mac the caption overlay (an alpha blend) and the crop (no pixel copy) run on the CPU;
                the user accepted that on 2026-12-07. Decode, scaling and encoding stay on the GPU.
PIL only draws transparent PNGs. Never libx264/libx265 or CPU scaling.

Fonts: the narration font is Source Han Serif SC Heavy, the dialogue font Noto Sans SC Bold (both SIL OFL). They are
looked up in $KIT_FONT_DIR, the Windows font folders, then the usual Linux/macOS folders, under several file names.
Glyphs the narration font lacks (ASCII space, 《》「」，“”) are drawn with the dialogue font.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import film_plan as plan  # noqa: E402

FPS, SR = plan.FPS, 48000
NVENC = ["-c:v", "h264_nvenc", "-preset", "p6", "-tune", "hq", "-rc", "vbr", "-cq", "17", "-b:v", "0",
         "-spatial-aq", "1", "-profile:v", "high", "-g", "48", "-bf", "2"]
COLOR = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
CUDA = ["-init_hw_device", "cuda=cu", "-filter_hw_device", "cu"]
NVDEC = ["-hwaccel", "cuda", "-hwaccel_device", "cu", "-hwaccel_output_format", "cuda"]
# setparams only tags frames BT.709/tv (metadata, also on CUDA frames): the -colorspace output options make FFmpeg 8
# negotiate BT.709 at the end of the graph, and an untagged input would get an auto-scaler that cannot take CUDA frames.
TAG = "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709"
OVERLAY = "[1:v]format=yuva420p,hwupload[o];[m][o]overlay_cuda=x=0:y=0:shortest=1[v]"
# VideoToolbox: -q:v 75 measured SSIM 0.986 against a lossless encode of a 720p test clip (2026-12-07; not compared
# with NVENC -cq 17). Every part gets the same settings, so the SPS/PPS match and the parts join with -c copy.
VTENC = ["-c:v", "h264_videotoolbox", "-q:v", "75", "-profile:v", "high", "-g", "48"]
VTDEC = ["-hwaccel", "videotoolbox"]
VT_OVERLAY = "[1:v]format=yuva420p[o];[m][o]overlay=x=0:y=0:shortest=1:format=yuv420[v]"
BACKEND = plan.video_backend()

FONT_FILES = {
    "serif_heavy": ["Source Han Serif SC Heavy (TrueType).ttf", "SourceHanSerifSC-Heavy.otf", "SourceHanSerifCN-Heavy.otf",
                    "SourceHanSerif-Heavy.ttc", "NotoSerifSC-Black.otf", "NotoSerifCJKsc-Black.otf"],
    "sans_bold": ["Noto Sans SC Bold (TrueType).otf", "NotoSansSC-Bold.otf", "NotoSansSC-Bold.ttf",
                  "NotoSansCJKsc-Bold.otf", "NotoSansCJK-Bold.ttc"],
}


# ---------- ffmpeg / ffprobe ----------

def run(*cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        sys.exit(f"failed: {' '.join(map(str, cmd))[:600]}\n{r.stderr[-2000:]}")
    return r


def probe(path, entries, stream="v:0", extra=()) -> dict:
    r = run("ffprobe", "-v", "error", "-select_streams", stream, *extra, "-show_entries", entries,
            "-of", "default=nw=1", path).stdout
    return dict(line.split("=", 1) for line in r.strip().splitlines() if "=" in line)


def frame_count(path) -> int:
    return int(probe(path, "stream=nb_read_packets", extra=("-count_packets",))["nb_read_packets"])


def video_fps(path) -> float:
    n, d = probe(path, "stream=r_frame_rate")["r_frame_rate"].split("/")
    return int(n) / int(d)


def video_size(path) -> tuple[int, int]:
    s = probe(path, "stream=width,height")
    return int(s["width"]), int(s["height"])


def codec(path) -> str:
    return probe(path, "stream=codec_name")["codec_name"]


def duration(path) -> float:
    return float(probe(path, "format=duration")["duration"])


def decode(path, ss=0.0, t=None, af=None) -> np.ndarray:
    """Audio as float32 stereo at 48 kHz, shape (n, 2)."""
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{ss}", "-i", str(path)] + (["-t", f"{t}"] if t else []) + \
          ["-vn"] + (["-af", af] if af else []) + ["-ac", "2", "-ar", str(SR), "-f", "f32le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def fit_len(x: np.ndarray, n: int) -> np.ndarray:
    return x[:n] if len(x) >= n else np.pad(x, ((0, n - len(x)), (0, 0)))


def rms_db(x) -> float:
    return float(20 * np.log10(np.sqrt(np.mean(np.square(x))) + 1e-9)) if len(x) else -120.0


def span_samples(x: np.ndarray, spans) -> np.ndarray:
    parts = [x[max(0, int(a * SR)):max(0, int(b * SR))] for a, b in spans]
    parts = [p for p in parts if len(p)]
    return np.concatenate(parts) if parts else x[:0]


def loudness(path) -> dict:
    """loudnorm measurement plus ebur128 integrated loudness as a cross-check."""
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-filter_complex",
                          "[0:a]aresample=48000,asplit[a][b];[a]loudnorm=print_format=json;[b]ebur128=framelog=quiet",
                          "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    j = json.loads(err[err.find("{"):err.find("}") + 1])
    eb = re.findall(r"I:\s+(-?[0-9.]+) LUFS", err)
    return {"I": float(j["input_i"]), "TP": float(j["input_tp"]), "LRA": float(j["input_lra"]),
            "EBU": float(eb[-1]) if eb else float("nan")}


def write_wav(x: np.ndarray, out, limit=True) -> None:
    raw = pathlib.Path(str(out) + ".f32")
    x.astype(np.float32).tofile(raw)
    run("ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", raw,
        *(["-af", "alimiter=limit=0.95:attack=2:release=50:level=false"] if limit else []),
        "-c:a", "pcm_f32le", "-ar", str(SR), out)
    raw.unlink()


def mux(video, audio, out, normalize=True) -> None:
    """Video stream copy + AAC audio, loudness-normalized to -14 LUFS (the user's delivery level)."""
    run("ffmpeg", "-v", "error", "-y", "-i", video, "-i", audio, "-map", "0:v", "-map", "1:a",
        *(["-af", "loudnorm=I=-14:TP=-1.5:LRA=11"] if normalize else []),
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-movflags", "+faststart", out)


def gpu_decode_check(path) -> str:
    err = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", BACKEND, "-i", str(path), "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stderr.strip()
    return "clean" if not err else err[:300]


# ---------- fonts and caption drawing ----------

def _font_dirs() -> list[pathlib.Path]:
    dirs = [os.environ.get("KIT_FONT_DIR", ""), "C:/Windows/Fonts",
            os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Fonts"),
            os.path.expanduser("~/.local/share/fonts"), os.path.expanduser("~/.fonts"), "/usr/share/fonts",
            "/usr/local/share/fonts", os.path.expanduser("~/Library/Fonts"), "/Library/Fonts"]
    return [pathlib.Path(d) for d in dirs if d and "%" not in d and pathlib.Path(d).is_dir()]


_FONT_PATHS: dict[str, str] = {}
_FONTS: dict = {}


def font_path(key: str) -> str:
    if key in _FONT_PATHS:
        return _FONT_PATHS[key]
    dirs = _font_dirs()
    for name in FONT_FILES[key]:
        for d in dirs:
            if (d / name).is_file():
                _FONT_PATHS[key] = str(d / name)
                return _FONT_PATHS[key]
    for name in FONT_FILES[key]:   # Linux/macOS keep fonts in subfolders; the Windows folders are flat
        for d in dirs:
            if "windows" not in d.as_posix().lower():
                hit = next(d.rglob(name), None)
                if hit:
                    _FONT_PATHS[key] = str(hit)
                    return _FONT_PATHS[key]
    sys.exit(f"font {key} not found: install one of {FONT_FILES[key]} (SIL OFL, free) or set KIT_FONT_DIR")


def font(key: str, size: int):
    if (key, size) not in _FONTS:
        _FONTS[key, size] = ImageFont.truetype(font_path(key), size)
    return _FONTS[key, size]


def _mask(f, ch):
    im = Image.new("L", (3 * f.size, 2 * f.size))
    ImageDraw.Draw(im).text((f.size // 2, int(1.5 * f.size)), ch, font=f, fill=255, anchor="ls")
    return np.asarray(im)


_MISSING: dict = {}


def missing(f, ch) -> bool:
    """True when the font draws ch as its notdef box (compared with a private-use code point)."""
    k = (f.path, f.size, ch)
    if k not in _MISSING:
        _MISSING[k] = ch != " " and bool((_mask(f, ch) == _mask(f, "\U000F0000")).all())
    return _MISSING[k]


def _runs_of(row: str):
    """Split a row into runs of ASCII letters/digits (drawn stretched by digit_sx) and everything else."""
    return [m.group(0) for m in re.finditer(r"[0-9A-Za-z.%]+|[^0-9A-Za-z.%]+", row)]


def _pieces(row: str, st: dict):
    """[(text, font, sx, advance)] for one row: main font runs (digits stretched), fallback glyphs, spaces."""
    f, fb = font(st["font"], st["size"]), font("sans_bold", st["size"])
    out = []
    for r in _runs_of(row):
        buf = ""
        for ch in r + "\0":
            if ch == "\0" or ch == " " or missing(f, ch):
                if buf:
                    sx = st["digit_sx"] if buf[0].isascii() and buf[0].isalnum() else 1.0
                    out.append((buf, f, sx, f.getlength(buf) * sx))
                    buf = ""
                if ch == " ":
                    out.append(("", None, 1.0, 0.3 * st["size"]))
                elif ch != "\0":
                    out.append((ch, fb, 1.0, fb.getlength(ch)))
            else:
                buf += ch
    return out


def _row_advance(row, st) -> float:
    return sum(p[3] for p in _pieces(row, st))


def coverage(text: str, st: dict):
    """Anti-aliased glyph coverage (float 0..1) in a local box; returns (cov, left, top)."""
    rows, pad = text.split("\n"), 48
    left = min(st["x"] - (_row_advance(r, st) / 2 if st["align"] == "center" else 0) for r in rows)
    width = max(_row_advance(r, st) for r in rows)
    x0, y0 = int(left) - pad, st["baseline"] - st["size"] - pad
    y1 = st["baseline"] + (len(rows) - 1) * st["pitch"] + int(st["size"] * 0.35) + pad
    canvas = Image.new("L", (int(width) + 2 * pad + 4, y1 - y0))
    for i, row in enumerate(rows):
        pen = st["x"] - (_row_advance(row, st) / 2 if st["align"] == "center" else 0)
        base = st["baseline"] + i * st["pitch"]
        for txt, f, sx, adv in _pieces(row, st):
            if f is not None and sx == 1.0:
                ImageDraw.Draw(canvas).text((pen - x0, base - y0), txt, font=f, fill=255, anchor="ls")
            elif f is not None:  # draw at native width, stretch horizontally, max-merge
                tmp = Image.new("L", (int(f.getlength(txt)) + 8, canvas.height))
                ImageDraw.Draw(tmp).text((4, base - y0), txt, font=f, fill=255, anchor="ls")
                tmp = tmp.resize((round(tmp.width * sx), tmp.height), Image.LANCZOS)
                lay = Image.new("L", canvas.size)
                lay.paste(tmp, (round(pen - x0 - 4 * sx), 0))
                canvas = Image.fromarray(np.maximum(np.asarray(canvas), np.asarray(lay)))
            pen += adv
    return np.asarray(canvas, np.float32) / 255.0, x0, y0


def text_rgba(text: str, st: dict):
    """RGBA crop of one caption with its dark glow/shadow, and its top-left position in the frame."""
    e = st["edge"]
    cov, x0, y0 = coverage(text, st)
    dist = ndi.distance_transform_edt(cov < 0.5)

    def grow(r):
        return np.maximum(cov, np.clip(r + 0.5 - dist, 0, 1)) if r > 0 else cov

    a_o = e["Ao"] * grow(e["wo"])
    a_s = e["As"] * ndi.gaussian_filter(ndi.shift(grow(e["rs"]), (e["dy"], e["dx"]), order=1), e["ss"])
    a_g = e["Ag"] * ndi.gaussian_filter(grow(e["rg"]), e["sg"])
    dark = 1 - (1 - a_o) * (1 - a_s) * (1 - a_g)
    alpha = cov + (1 - cov) * dark                         # fill over black
    rgb = np.array(st["fill"], np.float32)[None, None] * (cov / np.maximum(alpha, 1e-6))[..., None]
    img = np.dstack([np.clip(rgb, 0, 255), np.clip(alpha * 255, 0, 255)]).round().astype(np.uint8)
    return Image.fromarray(img, "RGBA"), x0, y0


def _paste(canvas, img, x, y):
    W, H = canvas.size
    l, t = max(0, -x), max(0, -y)
    r, b = min(img.width, W - x), min(img.height, H - y)
    if r > l and b > t:
        canvas.alpha_composite(img.crop((l, t, r, b)), dest=(x + l, y + t))


def overlay_stream(items: list, nf: int, d: pathlib.Path, size: tuple[int, int]) -> pathlib.Path:
    """One full-frame PNG per run of frames with the same overlay state, played through an ffconcat list."""
    d.mkdir(parents=True, exist_ok=True)
    for old in d.glob("o_*.png"):
        old.unlink()
    runs = plan.overlay_runs(items, nf)
    names, lines = {}, ["ffconcat version 1.0"]
    for state, n in runs:
        if state not in names:
            canvas = Image.new("RGBA", size)
            for i, a in state:
                it, img = items[i], items[i].img
                if a < 0.999:
                    img = img.copy()
                    img.putalpha(img.getchannel("A").point(lambda v, a=a: int(v * a + 0.5)))
                _paste(canvas, img, it.x, it.y)
            names[state] = f"o_{len(names):04d}.png"
            canvas.save(d / names[state], compress_level=1)
        # option framerate: without it each PNG gets image2's 1/25 s timebase and about half of the state changes
        # reach overlay_cuda one frame late
        lines += [f"file '{names[state]}'", f"option framerate {FPS}", f"duration {n / FPS:.6f}"]
    lines += [f"file '{names[runs[-1][0]]}'", f"option framerate {FPS}"]  # the last duration is dropped otherwise
    lst = d / "list.ffconcat"
    lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lst


# ---------- GPU encode ----------

def encode_segment(src, overlay_list, nf: int, out, size: tuple[int, int]) -> str:
    """One segment with its caption overlay, on this machine's GPU backend. Every segment goes through the same
    settings, so the parts can be joined with -c copy. Returns how it fitted."""
    if BACKEND == "videotoolbox":
        return _encode_segment_vt(src, overlay_list, nf, out, size)
    return _encode_segment_cuda(src, overlay_list, nf, out, size)


def _check_out(out, nf: int, size: tuple[int, int], hint: str) -> None:
    got, osz = frame_count(out), video_size(out)
    if osz != size:
        sys.exit(f"{out} is {osz[0]}x{osz[1]}, not {size[0]}x{size[1]}: {hint}")
    if got != nf:
        sys.exit(f"{out}: {got} frames, expected {nf}")


def _encode_segment_vt(src, overlay_list, nf: int, out, size: tuple[int, int]) -> str:
    """macOS: VideoToolbox decode -> crop (1280x736 -> 1280x720) or scale_vt down -> fps 24 -> overlay -> VideoToolbox
    encode. The crop and the overlay run on the CPU (no VideoToolbox overlay in FFmpeg); see the module docstring."""
    W, H = size
    sw, sh = video_size(src)
    crop = plan.decoder_crop(sw, sh, W, H)
    if crop:
        top, _bottom, left, _right = crop
        dec, chain = VTDEC, f"{TAG},crop={W}:{H}:{left}:{top},fps={FPS},format=yuv420p"
        how = f"crop {sw}x{sh} -> {W}x{H}"
    elif sw >= W and sh >= H:
        dec = [*VTDEC, "-hwaccel_output_format", "videotoolbox_vld"]
        chain = f"{TAG},fps={FPS},scale_vt=w={W}:h={H},hwdownload,format=nv12,format=yuv420p,setsar=1"
        how = f"scale down {sw}x{sh} -> {W}x{H}"
    else:
        sys.exit(f"{src} is {sw}x{sh}, smaller than {W}x{H}: never upscale; assemble at the render size (--size)")
    run("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *dec, "-i", src,
        "-f", "concat", "-safe", "0", "-i", overlay_list,
        "-filter_complex", f"[0:v]{chain},setpts=PTS-STARTPTS[m];{VT_OVERLAY}", "-map", "[v]", "-frames:v", str(nf),
        "-an", *VTENC, *COLOR, "-video_track_timescale", "12288", out)
    _check_out(out, nf, size, "check the crop / scale_vt step")
    return how


def _encode_segment_cuda(src, overlay_list, nf: int, out, size: tuple[int, int]) -> str:
    """Windows RTX 4090: NVDEC -> crop in the decoder (1280x736 -> 1280x720) or scale_cuda down -> fps 24 ->
    overlay_cuda -> NVENC."""
    W, H = size
    sw, sh = video_size(src)
    crop = plan.decoder_crop(sw, sh, W, H)
    if crop:
        dec = ["-c:v", f"{codec(src)}_cuvid", "-crop", "x".join(map(str, crop))]
        chain, how = f"{TAG},fps={FPS},scale_cuda=format=yuv420p", f"crop {sw}x{sh} -> {W}x{H}"
    elif sw >= W and sh >= H:
        dec = []
        chain = f"{TAG},fps={FPS},scale_cuda={W}:{H}:interp_algo=lanczos:format=yuv420p,setsar=1"
        how = f"scale down {sw}x{sh} -> {W}x{H}"
    else:
        sys.exit(f"{src} is {sw}x{sh}, smaller than {W}x{H}: never upscale; assemble at the render size (--size)")
    bsf = plan.bitstream_crop(W, H)
    bsf_args = ["-bsf:v", "h264_metadata=" + ":".join(f"{k}={v}" for k, v in bsf.items())] if bsf else []
    run("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *CUDA, *NVDEC, *dec, "-i", src,
        "-f", "concat", "-safe", "0", "-i", overlay_list,
        "-filter_complex", f"[0:v]{chain},setpts=PTS-STARTPTS[m];{OVERLAY}", "-map", "[v]", "-frames:v", str(nf),
        "-an", *NVENC, *COLOR, *bsf_args, "-video_track_timescale", "12288", out)
    _check_out(out, nf, size, "revisit the overlay_cuda padding crop")
    return how


def concat_copy(parts: list[pathlib.Path], out: pathlib.Path) -> None:
    hashes = {p.name: probe(p, "stream=extradata_hash", extra=("-show_data_hash", "MD5")).get("extradata_hash")
              for p in parts}
    if len(set(hashes.values())) != 1:
        print("WARNING parameter sets differ between parts:", hashes)
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in parts), encoding="utf-8")
    run("ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out)
