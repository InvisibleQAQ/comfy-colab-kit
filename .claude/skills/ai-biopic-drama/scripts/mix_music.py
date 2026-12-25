"""Lay a music bed under an assembled film: duck under every spoken line, fade out with the ending.

usage: python mix_music.py <project>/film.json <work_dir> <music> <out.mp4> [--offset 0] [--gap -12] [--duck 9]

work_dir: the folder assemble_film.py left (video.mp4 + audio.wav, the dialogue before loudnorm).
Line times per segment: speech.json "lines", else the white subtitles (film_plan.segment_line_spans); segment starts
follow the clip lengths in film.json order, exactly as assemble_film.py cut them.
Music gain: a static gain puts the music's median 1 s RMS at <gap> dB relative to the dialogue's speech RMS (the
song keeps its own dynamics, so its climax stays louder); during lines (0.25 s before to 0.45 s after) it drops by
<duck> dB with ~0.3 s ramps; it never rises above speech -5 dB (1 s RMS). Fades: 0.3 s in, 3.5 s out.
Mix -> loudnorm -14 LUFS -> mux with the film's video (stream copy).
--offset: start the song this many seconds in (PBZ v3 started at 0 so the climax at 192 s hit 「四百万了！」).
--start: film time (s) where the song enters, after a silent cold open; the 0.3 s fade-in moves there (1.5 s when
  start > 0). Use it with --offset to land the song's own ending on the end card when the film outlasts the song.
--mute A-B (repeatable): drop the music to silence between film times A and B with 0.6 s ramps, for a held silence
  (卜怕苦 v11: the hush after the creeper is buried, before its hiss).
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
    ap.add_argument("film"); ap.add_argument("work"); ap.add_argument("music"); ap.add_argument("out")
    ap.add_argument("--offset", type=float, default=0.0)
    ap.add_argument("--gap", type=float, default=-12.0)
    ap.add_argument("--duck", type=float, default=9.0)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--mute", action="append", default=[], metavar="A-B")
    a = ap.parse_args()
    film_p = pathlib.Path(a.film).resolve()
    root, film = film_p.parent, json.loads(film_p.read_text(encoding="utf-8"))
    work = pathlib.Path(a.work)
    dia = K.decode(work / "audio.wav")
    N, SR = len(dia), K.SR

    spans, t = [], 0.0
    for item in film:
        src = root / item["file"]
        L = plan.out_frames(K.frame_count(src), K.video_fps(src)) / K.FPS
        override = root / item["subs"] if item.get("subs") else None
        spans += [(t + s, t + e) for s, e in plan.segment_line_spans(root / item["seg"], override)]
        t += L
    speech_db = K.rms_db(K.span_samples(dia, spans))

    s0 = int(a.start * SR)
    mus = K.fit_len(K.decode(pathlib.Path(a.music), ss=a.offset, t=max(1.0, (N - s0) / SR + 1)), N - s0)
    mus = np.concatenate([np.zeros((s0, mus.shape[1]), mus.dtype), mus]) if s0 else mus
    win = SR
    body = mus[s0:]
    k = len(body) // win
    med_db = float(np.median(20 * np.log10(np.sqrt((body[:k * win] ** 2).reshape(k, -1).mean(1)) + 1e-9)))
    base = speech_db + a.gap - med_db                          # static gain in dB

    hop = SR // 100                                            # ducking envelope (dB), 10 ms resolution, smoothed
    env = np.zeros(N // hop + 1)
    for s, e in spans:
        env[max(0, int((s - 0.25) * 100)):int((e + 0.45) * 100)] = -a.duck
    ker = np.hanning(31); ker /= ker.sum()
    env = np.convolve(env, ker, "same")
    g = np.repeat(10 ** ((base + env) / 20), hop)[:N]
    m1 = mus * g[:, None]
    pw = (m1 ** 2).mean(1)
    cs = np.concatenate([[0.0], np.cumsum(pw, dtype=np.float64)])
    lo, hi = np.clip(np.arange(N) - win // 2, 0, N), np.clip(np.arange(N) + win // 2, 0, N)
    r = np.sqrt((cs[hi] - cs[lo]) / np.maximum(hi - lo, 1)).astype(np.float32) + 1e-9   # 1 s moving RMS
    m1 *= np.minimum(1.0, 10 ** ((speech_db - 5) / 20) / r)[:, None]
    fo, fi = int(3.5 * SR), int((1.5 if s0 else 0.3) * SR)
    m1[-fo:] *= np.linspace(1, 0, fo)[:, None] ** 2
    m1[s0:s0 + fi] *= np.linspace(0, 1, len(m1[s0:s0 + fi]))[:, None]
    for spec in a.mute:
        ma, mb = (float(x) for x in spec.split("-"))
        mg = np.ones(N, np.float32)
        ia, ib, rp = int(ma * SR), int(mb * SR), int(0.6 * SR)
        mg[ia:ib] = 0.0
        mg[max(0, ia - rp):ia] = np.linspace(1, 0, ia - max(0, ia - rp))
        mg[ib:ib + rp] = np.linspace(0, 1, len(mg[ib:ib + rp]))
        m1 *= mg[:, None]
        print(f"music muted {ma:.2f}-{mb:.2f} s")
    sp_m = K.rms_db(K.span_samples(m1, spans))
    gap_mask = np.ones(N, bool)
    for s, e in spans:
        gap_mask[int(s * SR):int(e * SR)] = False
    print(f"speech {speech_db:.1f} dBFS | music median raw {med_db:.1f} -> gain {base:+.1f} dB | music under lines "
          f"{sp_m:.1f} dBFS ({sp_m - speech_db:+.1f} vs speech), in gaps {K.rms_db(m1[gap_mask]):.1f} dBFS")
    K.write_wav(dia + m1, work / "mix_music.wav")
    K.mux(work / "video.mp4", work / "mix_music.wav", a.out)
    print("wrote", a.out, f"{K.duration(a.out):.3f}s", K.loudness(a.out))


if __name__ == "__main__":
    main()
