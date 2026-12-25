"""Assemble the film on the GPU at the first clip's native size, cropping padded Colab 720P.

usage: python assemble_film.py <project>/film.json <out.mp4> [--size WIDTHxHEIGHT] [--work DIR]

Per segment, one GPU pass (film_kit.encode_segment): crop (H3 720P is 1280x736 -> 1280x720) -> fps 24 -> overlay of
PIL-drawn caption PNGs (yellow narration with fades, white dialogue, optional fade to black via "fade_out") -> GPU
encode. On Windows that is NVDEC (crop in the decoder) -> overlay_cuda -> h264_nvenc; on macOS VideoToolbox decode
-> crop and overlay on the CPU -> h264_videotoolbox. Parts are joined with -c copy. Audio: the H3 tracks joined (10 ms edge fades), loudnorm
-14 LUFS, AAC. No AI badge (the user declares AI on the platform, 2026-11-22).

film.json and the subtitle files are described in film_plan.py. Paths in film.json are relative to its folder.
The work folder (default <project>/_build/film_<out name>/) keeps video.mp4 and audio.wav (dialogue before
loudnorm) for mix_music.py.
"""
import argparse
import json
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import film_kit as K  # noqa: E402
import film_plan as plan  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("film"); ap.add_argument("out")
    ap.add_argument("--size", metavar="WIDTHxHEIGHT", help="Override the first clip's dimensions")
    ap.add_argument("--work")
    a = ap.parse_args()
    film_p = pathlib.Path(a.film).resolve()
    root, film = film_p.parent, json.loads(film_p.read_text(encoding="utf-8"))
    out = pathlib.Path(a.out).resolve()
    if not film:
        ap.error("film.json must contain at least one clip")
    size = plan.parse_size(a.size) if a.size else plan.assembly_size(K.video_size(root / film[0]["file"]))
    styles = plan.styles_for(*size)
    work = pathlib.Path(a.work) if a.work else root / "_build" / f"film_{out.stem}"
    work.mkdir(parents=True, exist_ok=True)

    parts, audio = [], []
    for item in film:
        src = root / item["file"]
        nf = plan.out_frames(K.frame_count(src), K.video_fps(src))
        L = nf / K.FPS
        subs = plan.segment_subs(root / item["seg"], root / item["subs"] if item.get("subs") else None)
        items = []
        for y in subs.get("yellow", []):
            img, x0, y0 = K.text_rgba(y["text"], styles["yellow"])
            items.append(plan.Item(img, x0, y0, y["t0"], min(y["t1"], L - 0.05),
                                   styles["yellow"]["fade_in"], styles["yellow"]["fade_out"]))
        for w in subs.get("white", []):
            img, x0, y0 = K.text_rgba(w["text"], styles["white"])
            items.append(plan.Item(img, x0, y0, w["t0"], min(w["t1"], L)))
        fo = float(item.get("fade_out", 0))
        if fo > 0:  # fade to black on the GPU: a full-frame black overlay whose alpha ramps up over the last fo s
            from PIL import Image
            items.append(plan.Item(Image.new("RGBA", size, (0, 0, 0, 255)), 0, 0, L - fo, L + 1, fo, 0))
        layer = K.overlay_stream(items, nf, work / f"ov_{item['seg']}", size)
        part = work / f"{item['seg']}.mp4"
        how = K.encode_segment(src, layer, nf, part, size)
        x = K.fit_len(K.decode(src), round(L * K.SR))
        edge = int(0.01 * K.SR)
        x[:edge] *= np.linspace(0, 1, edge)[:, None]
        x[-edge:] *= np.linspace(1, 0, edge)[:, None]
        if fo > 0:
            n = int(fo * K.SR)
            x[-n:] *= np.linspace(1, 0, n)[:, None] ** 2
        parts.append(part); audio.append(x)
        print(f"{item['seg']}: {nf} frames {L:.3f}s ({how}), {len(subs.get('yellow', []))} captions, "
              f"{len(subs.get('white', []))} lines")

    K.concat_copy(parts, work / "video.mp4")
    K.write_wav(np.concatenate(audio), work / "audio.wav", limit=False)
    K.mux(work / "video.mp4", work / "audio.wav", out)
    w, h = K.video_size(out)
    print(f"wrote {out}: {w}x{h}, {K.frame_count(out)} frames, {K.duration(out):.3f}s, {K.loudness(out)}, "
          f"GPU decode: {K.gpu_decode_check(out)}")


if __name__ == "__main__":
    main()
