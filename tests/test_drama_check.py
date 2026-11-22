"""Tests for the two-channel script checker shipped with the ai-biopic-drama skill."""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "drama_check", ROOT / ".claude" / "skills" / "ai-biopic-drama" / "scripts" / "drama_check.py")
dc = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = dc  # dataclasses resolve annotations through sys.modules
_spec.loader.exec_module(dc)

GOOD = """# 虚构示例
| 时间 | 画面 | 黄字旁白 | 角色台词 |
| :-- | :-- | :-- | :-- |
| 0–2.5 s | 主管拿着辞呈抬头 | 沈墨放弃银行的稳定工作 / 要一个人做游戏 | 主管：「辞职做游戏？你图什么？」 |
| 2.5–4.5 s | 沈墨放下工牌 | （同上，继续停留） | 沈墨：「图我自己想做。」 |
| 4.5–6.5 s | 过肩，主管逼近 | 他的父母劝他 / 朋友笑他 | 主管：「你都快三十了！」 |
| 00:06.5–00:10 | 抱着纸箱走出大门 | （同上） | — |
"""

BAD = """| 时间 | 黄字旁白 | 角色台词 |
| --- | --- | --- |
| 0–2 s | — | — |
| 2–3 s | 第一行 / 第二行 / 第三行 | 主管：「你都快30岁了，放弃这份稳定的工作到底是图什么呢」 |
| 3–5 s | 这一行旁白写得实在是太长了已经超过了二十个字的上限 | 沈墨：「嗯」；主管：「好」 |
"""


def codes(results, level):
    return {r.code for r in results if r.level == level}


def test_good_script_passes_every_rule():
    res = dc.check(dc.parse(GOOD), subject="沈墨")
    assert codes(res, "WARN") == set()
    assert {"HOOK_CAPTION", "HOOK_SUBJECT", "HOOK_CONFLICT", "CAPTION_LINES", "LINE_LENGTH",
            "LINE_DIGITS", "LINE_FITS_SHOT"} <= codes(res, "PASS")
    stats = next(r for r in res if r.code == "STATS")
    assert "4 shots" in stats.msg and "2 captions" in stats.msg and "3 spoken lines" in stats.msg


def test_bad_script_trips_every_rule():
    res = dc.check(dc.parse(BAD), subject="沈墨")
    assert {"HOOK_CAPTION", "HOOK_SUBJECT", "HOOK_CONFLICT", "CAPTION_LINES", "LINE_LENGTH",
            "LINE_DIGITS", "LINE_FITS_SHOT"} <= codes(res, "WARN")


def test_parse_reads_speakers_continuations_and_mmss_times():
    rows = dc.parse(GOOD)
    assert rows[0].lines == [("主管", "辞职做游戏？你图什么？")]
    assert rows[1].caption == ["^"]
    assert (rows[3].start, rows[3].end) == (6.5, 10.0)
    assert rows[3].lines == []
    assert dc.parse(BAD)[2].lines == [("沈墨", "嗯"), ("主管", "好")]


def test_cps_changes_line_length():
    slow = dc.check(dc.parse(GOOD), cps=2.0)
    assert "LINE_LENGTH" in codes(slow, "WARN")


def test_missing_table_is_an_error():
    with pytest.raises(ValueError):
        dc.parse("no table here")


def test_cli_strict_exit_code(tmp_path):
    good, bad = tmp_path / "good.md", tmp_path / "bad.md"
    good.write_text(GOOD, encoding="utf-8")
    bad.write_text(BAD, encoding="utf-8")
    assert dc.main([str(good), "--strict"]) == 0
    assert dc.main([str(bad), "--strict"]) == 1
    assert dc.main([str(bad)]) == 0


def test_template_passes():
    tpl = ROOT / ".claude" / "skills" / "ai-biopic-drama" / "templates" / "script_example.md"
    res = dc.check(dc.parse(tpl.read_text(encoding="utf-8")), subject="沈墨")
    assert codes(res, "WARN") == set()


def test_reference_example_opening_passes():
    ex = ROOT / ".claude" / "skills" / "ai-biopic-drama" / "references" / "example_miyazaki.md"
    rows = dc.parse(ex.read_text(encoding="utf-8"))
    assert len(rows) == 5  # only the opening table has the 时间 / 黄字旁白 / 角色台词 columns
    res = dc.check(rows, subject="宫崎英高")
    assert codes(res, "WARN") == set()


def test_text_line_right_after_a_table_ends_it():
    text = GOOD.rstrip() + (
        "\n说明文字\n"
        "| 段 | 时间 | 黄字旁白 | 角色台词 |\n"
        "| -- | -- | -- | -- |\n"
        "| s1 | 0–3 s | 甲 | 乙：「好？」 |\n")
    rows = dc.parse(text)
    assert len(rows) == 5 and rows[-1].lines == [("乙", "好？")]
