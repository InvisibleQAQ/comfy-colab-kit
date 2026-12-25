"""Tests for the planning helpers behind the ai-biopic-drama film scripts (stdlib only, no ffmpeg or GPU)."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "film_plan", ROOT / ".claude" / "skills" / "ai-biopic-drama" / "scripts" / "film_plan.py")
fp = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = fp
_spec.loader.exec_module(fp)


def test_assembly_preserves_native_size_except_padded_colab_720p():
    for size in [(864, 480), (480, 864), (1344, 768), (1376, 768), (2048, 1152), (1280, 720)]:
        assert fp.assembly_size(size) == size
    assert fp.assembly_size((1280, 736)) == (1280, 720)


def test_h3_720p_is_cropped_in_the_decoder_not_scaled():
    assert fp.decoder_crop(1280, 736, 1280, 720) == (8, 8, 0, 0)
    assert fp.decoder_crop(1280, 720, 1280, 720) == (0, 0, 0, 0)
    assert fp.decoder_crop(1920, 1080, 1280, 720) is None      # needs a real downscale
    assert fp.decoder_crop(864, 480, 1280, 720) is None        # smaller: never upscale


def test_video_backend_follows_the_platform():
    assert fp.video_backend("darwin", {}) == "videotoolbox"     # the M4 Mac
    assert fp.video_backend("win32", {}) == "cuda"              # the Windows RTX 4090
    assert fp.video_backend("linux", {}) == "cuda"
    assert fp.video_backend("darwin", {"KIT_VIDEO_BACKEND": "CUDA "}) == "cuda"
    assert fp.video_backend("win32", {"KIT_VIDEO_BACKEND": ""}) == "cuda"
    with pytest.raises(ValueError):
        fp.video_backend("darwin", {"KIT_VIDEO_BACKEND": "libx264"})


def test_overlay_padding_is_marked_cropped():
    assert fp.bitstream_crop(864, 480) == {}
    assert fp.bitstream_crop(1280, 720) == {"crop_bottom": 16}
    assert fp.bitstream_crop(1920, 1080) == {"crop_bottom": 8}
    assert fp.bitstream_crop(1080, 1920) == {"crop_right": 8}
    assert fp.bitstream_crop(1280, 736) == {}


def test_styles_scale_from_1080p_measurements():
    native = fp.styles_for(864, 480)
    assert native["yellow"]["size"] == 35 and native["white"]["size"] == 28
    assert native["white"]["x"] == 432 and native["yellow"]["x"] == 49
    st = fp.styles_for(1280, 720)
    assert st["yellow"]["size"] == 52 and st["white"]["size"] == 41
    assert st["white"]["x"] == 640 and st["yellow"]["x"] == 73
    assert st["yellow"]["edge"]["As"] == fp.STYLES_1080["yellow"]["edge"]["As"]   # opacities unchanged
    assert st["yellow"]["edge"]["sg"] == pytest.approx(10.29 * 2 / 3)
    assert fp.styles_for(1920, 1080)["white"]["baseline"] == 958
    with pytest.raises(ValueError):
        fp.styles_for(720, 1280)


def test_white_lines_lead_tail_and_never_overlap():
    w = fp.white_from_lines([[2.0, 3.0, "B", "second"], [0.05, 1.95, "A", "first"]])
    assert [x["text"] for x in w] == ["first", "second"]
    assert w[0]["t0"] == 0.0                         # lead clamped at 0
    assert w[0]["t1"] == pytest.approx(1.9)          # leaves 0.1 s before the next line starts
    assert w[1]["t0"] == pytest.approx(1.92)         # 0.02 s after the previous one, not the full 0.08 lead
    assert w[1]["t1"] == pytest.approx(3.15)


def test_segment_subs_lookup_order(tmp_path):
    seg = tmp_path / "seg01"
    seg.mkdir()
    (seg / "config.json").write_text(json.dumps({"captions": [[0.1, 3.0, "旁白\n第二行"]]}), encoding="utf-8")
    (seg / "speech.json").write_text(json.dumps({"lines": [[0.5, 1.5, "S1", "台词"]]}), encoding="utf-8")
    subs = fp.segment_subs(seg)
    assert subs["yellow"] == [{"t0": 0.1, "t1": 3.0, "text": "旁白\n第二行"}]
    assert subs["white"][0]["text"] == "台词" and subs["white"][0]["t0"] == pytest.approx(0.42)
    assert fp.segment_line_spans(seg) == [(0.5, 1.5)]

    (seg / "subs_v1.json").write_text(json.dumps({"yellow": [], "white": [{"t0": 1.0, "t1": 2.0, "text": "x"}]}),
                                      encoding="utf-8")
    assert fp.segment_subs(seg)["white"][0]["text"] == "x"
    over = tmp_path / "other.json"
    over.write_text(json.dumps({"white": [{"t0": 0.08, "t1": 1.15, "text": "y"}]}), encoding="utf-8")
    assert fp.segment_subs(seg, over)["white"][0]["text"] == "y"
    assert fp.segment_line_spans(seg, over) == [pytest.approx((0.16, 1.0))]


def test_missing_files_give_empty_layers(tmp_path):
    seg = tmp_path / "seg02"
    seg.mkdir()
    assert fp.segment_subs(seg) == {"yellow": [], "white": []}
    assert fp.segment_line_spans(seg) == []


def test_overlay_runs_group_frames_and_follow_fades():
    items = [fp.Item("a", 0, 0, 0.0, 1.0), fp.Item("b", 0, 0, 0.5, 1.0, fin=0.25)]
    runs = fp.overlay_runs(items, 36, fps=24)
    assert sum(n for _, n in runs) == 36
    assert runs[0] == [((0, 1.0),), 12]              # frames 0-11: only item a
    assert runs[-1] == [(), 12]                      # 1.0-1.5 s: nothing on screen
    fade = [s for s, _ in runs if len(s) == 2]
    alphas = [dict(s)[1] for s in fade]
    assert alphas == sorted(alphas) and alphas[-1] == 1.0   # item b fades in, then holds


def test_out_frames():
    assert fp.out_frames(328, 24.0) == 328
    assert fp.out_frames(250, 25.0) == 240
