"""Tests for the script checker shipped with the dayuanjing-kepu-video skill."""
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "script_check", ROOT / ".claude" / "skills" / "dayuanjing-kepu-video" / "scripts" / "script_check.py")
sc = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = sc  # dataclasses resolve annotations through sys.modules
_spec.loader.exec_module(sc)

GOOD = """# 示例
- **s01** [00:00.0] 一块石头在海底躺了五亿年，它到底是什么？（6.0 秒）
- **s02** [00:06.0] 1909年，一位学者劈开了页岩。（5.0 秒）
- **s03** [00:11.0] 可是，他把这块石头画反了。（5.0 秒）
- **s04** [00:16.0] 直到2015年，人们才找到它真正的头。（6.0 秒）
- **s05** [00:22.0] 原来，那块石头一直在海底等着被认出来。（6.0 秒）
"""


def codes(results, level):
    return {r.code for r in results if r.level == level}


def test_good_script_passes_every_rule():
    res = sc.check(sc.parse(GOOD))
    assert codes(res, "WARN") == set()
    assert {"HOOK_QUESTION", "ENDING_NO_ASK"} <= codes(res, "PASS")
    callback = next(r for r in res if r.code == "CALLBACK")
    assert callback.level == "INFO" and "海底" in callback.message  # shared words are listed for a human to judge


def test_segment_duration_sets_the_end_time():
    lines = sc.parse(GOOD)
    assert [x.t for x in lines] == [0.0, 6.0, 11.0, 16.0, 22.0]
    assert lines[-1].end == 28.0
    assert lines[0].text.startswith("一块石头")  # segment id and duration stripped


def test_range_timestamp_and_speaker_label():
    lines = sc.parse("[00:24–00:27] 旁白：为什么一片树叶能让人欲罢不能？\n[00:28] 角色（班廷，英文）：Why me?\n")
    assert (lines[0].t, lines[0].end) == (24.0, 27.0)
    assert lines[0].text == "为什么一片树叶能让人欲罢不能？"
    assert lines[1].text == "Why me?"


def test_ending_that_asks_for_likes_warns():
    script = GOOD + "- **s06** [00:28.0] 喜欢的话记得点赞关注，我们下期见。（5.0 秒）\n"
    assert "ENDING_NO_ASK" in codes(sc.check(sc.parse(script)), "WARN")


def test_late_question_warns():
    lines = [f"[{m:02d}:00] 第{m}分钟，讲了一段平铺直叙的历史。" for m in range(0, 4)]
    lines.append("[04:00] 那它为什么会消失？")
    assert "HOOK_QUESTION" in codes(sc.check(sc.parse("\n".join(lines))), "WARN")


def test_no_shared_words_between_opening_and_ending_warns():
    script = "[00:00] 青铜神树为什么被砸碎？\n[01:30] 中间讲了很多别的事情。\n[03:00] 最后的晚餐很丰盛。\n"
    assert "CALLBACK" in codes(sc.check(sc.parse(script)), "WARN")


def test_plain_text_gets_times_from_reading_speed():
    lines = sc.parse("一二三四五六七八九十。一二三四五。", cpm=60)  # one character per second
    assert [(x.t, x.end) for x in lines] == [(0.0, 10.0), (10.0, 15.0)]


def test_english_words_count_as_one_spoken_unit():
    assert sc.chars("Why the hell 1909年") == 5


def test_precise_numbers_skip_vague_ones_and_count_years():
    assert sc.numbers("1995年，一次实验，2.53米，三十六年，两米") == ["1995年", "2.53米", "三十六年"]
    assert sc.YEAR.fullmatch("一九六四年") and not sc.YEAR.fullmatch("三十六年")


def test_short_script_cannot_match_the_middle_line_against_itself():
    script = "[00:00–00:05] 星星为何消失？\n[00:05–00:10] 深海怪物。\n[00:10–00:15] 鲜花绽放。"
    assert "CALLBACK" in codes(sc.check(sc.parse(script)), "WARN")


def test_only_explicit_durations_flag_long_segments():
    assert "SEGMENT" in codes(sc.check(sc.parse("[00:00–00:15.1] 发生了什么？")), "WARN")
    assert "SEGMENT" not in codes(sc.check(sc.parse("[00:00–00:15] 发生了什么？")), "WARN")
    inferred = sc.parse("[00:00] 灯为什么灭了？\n[00:42] 灯又亮了。")
    assert "SEGMENT" not in codes(sc.check(inferred), "WARN")


@pytest.mark.parametrize("timestamp", ["[00:60]", "[00:03–00:01]", "[00:00–00:00]", "[00:0]"])
def test_bad_timestamp_cannot_fall_back_to_reading_speed(timestamp):
    with pytest.raises(ValueError):
        sc.parse(f"{timestamp} 车轮怎么倒转？")


def test_overlapping_cues_and_inconsistent_duration():
    lines = sc.parse("[00:00–00:06] 镜面为何碎了？\n[00:05] 镜面里的影子。")
    assert "TIMELINE" in codes(sc.check(lines), "WARN")
    with pytest.raises(ValueError):
        sc.parse("[00:00–00:06] 同一个镜头。（9秒）")


def test_worked_example_is_executable_and_ignores_the_storyboard():
    example = Path(sc.__file__).parents[1] / "references" / "wheel.md"
    lines = sc.parse(example.read_text(encoding="utf-8"))
    assert len(lines) == 8
    assert lines[0].text == "车往前，轮子怎么在倒转？"
    assert lines[-1].end == 60
    assert not codes(sc.check(lines), "WARN")


def test_skill_relative_links_resolve_from_the_referring_file():
    skill = Path(sc.__file__).parents[1]
    for page in skill.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)", page.read_text(encoding="utf-8")):
            if link.startswith(("https://", "http://", "#")):
                continue
            target = page.parent / link.partition("#")[0]
            assert target.is_file(), f"{page.relative_to(skill)} -> {link}"


@pytest.mark.parametrize(
    ("args", "expected", "code"),
    [([], 0, "SEGMENT"), (["--strict"], 1, "SEGMENT"), (["--cpm", "0"], 2, "PARSE")],
)
def test_json_cli_exit_codes(tmp_path, args, expected, code):
    script = tmp_path / "稿件.md"
    script.write_text("[00:00–00:19] 为什么？", encoding="utf-8-sig")
    result = subprocess.run([sys.executable, sc.__file__, str(script), "--json", *args],
                            capture_output=True, text=True)
    assert result.returncode == expected
    assert code in {r["code"] for r in json.loads(result.stdout)}
