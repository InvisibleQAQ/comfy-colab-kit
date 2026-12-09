"""Tests for the story checker and the burned-subtitle scanner shipped with the renmin-hero-drama skill."""
import importlib.util
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SK = ROOT / ".claude" / "skills" / "renmin-hero-drama"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses resolve annotations through sys.modules
    spec.loader.exec_module(mod)
    return mod


sc = _load("story_check", SK / "scripts" / "story_check.py")
bs = _load("burn_scan", SK / "scripts" / "burn_scan.py")

HEAD = """- 原名：克拉肯
- 中文名：柯卫海
- 主角：柯卫海

| 时间 | 段 | 幕 | 画面 | 花字 | 台词 | 标记 |
| :-- | :-- | :-- | :-- | :-- | :-- | :-- |
"""


def table(rows):
    out = []
    for t0, t1, seg, act, line, tags in rows:
        out.append(f"| {t0}–{t1} s | {seg} | {act} | 画面 | — | {line} | {tags} |")
    return HEAD + "\n".join(out) + "\n"


def story():
    """A 135 s story in 3 s shots: every rule should pass."""
    acts = [("起", 0, 21), ("承", 21, 60), ("转", 60, 120), ("合", 120, 135)]
    rows, t, i = [], 0, 0
    for act, a, b in acts:
        while t < b:
            seg = f"s{t // 15 + 1:02d}"
            line, tags = "宋大娘：「来，先吃口热饭再说。」", ""
            if t == 0:
                line, tags = "渔民：「它要掀船！」", "#认IP #回扣:掀船"
            elif t == 24:
                line, tags = "支书：「往后就叫你柯卫海。」", "#赐名"
            elif t == 30:
                line, tags = "柯卫海：「拉网。」", "#好事:拉网"
            elif t == 42:
                line, tags = "小海：「卫海拖船回来了！」", "#好事:拖船"
            elif t == 66:
                line, tags = "支书：「码头塌了！」", "#好事:托码头"
            elif t == 81:
                line, tags = "宋大娘：「海堤开口子了！」", "#好事:堵海堤 #遇险"
            elif t == 99:
                line, tags = "宋大娘：「卫海，把船托起来！」", "#好事:救渔民 #高潮 #回扣:掀船"
            elif t == 126:
                line, tags = "柯卫海：「嗯哪，回家。」", "#归属"
            elif t == 132:
                line, tags = "—", "#期数卡"
            rows.append((t, t + 3, seg, act, line, tags))
            t += 3
            i += 1
    return table(rows)


MONTAGE = """- 原名：苦力怕
- 中文名：卜怕苦
- 主角：卜怕苦

| 时间 | 幕 | 台词 | 标记 |
| :-- | :-- | :-- | :-- |
| 0–14 s | 起 | 群众：「苦力怕来了！」 | #认IP #好事:塌方 |
| 14–26 s | 承 | — | #好事:山火 |
| 26–38 s | 承 | 老乡：「中！」 | #好事:冰坝 |
| 38–50 s | 转 | 指挥员：「炸药运不上去了！」 | #好事:堰塞湖 #高潮 |
| 50–62 s | 转 | 工人：「水位降了！」；老奶奶：「这回炸房子，炸得好！」 | #好事:拆危楼 |
| 62–77 s | 合 | 技术员：「卜工好，我是新来的技术员！」；卜怕苦：「小伙子，我小时候爆过你呢。」 | #好事:隧道 |
| 77–82 s | 合 | — | #期数卡 |
"""


def codes(results, level):
    return {r.code for r in results if r.level == level}


def test_story_passes_every_rule():
    res = sc.check(sc.parse(story()))
    assert codes(res, "WARN") == set(), [r for r in res if r.level == "WARN"]
    assert {"LENGTH", "HOOK_LINE", "HOOK_IP", "ACTS", "DENSITY", "NAME_SPOKEN", "DEEDS", "CLIMAX", "CALLBACK",
            "ENDING", "SEGMENT", "LINE_DIGITS", "LINE_FITS"} <= codes(res, "PASS")


def test_montage_cut_fails_where_v3_fell_short():
    warns = codes(sc.check(sc.parse(MONTAGE)), "WARN")
    assert {"LENGTH", "DENSITY", "CALLBACK", "ENDING"} <= warns
    # v3 only had 「卜工好」: with the default guess (卜怕苦 / 怕苦) nobody calls it by name
    assert "NAME_SPOKEN" in warns
    assert "DEEDS" not in warns  # six deeds is enough; the montage lacks story, not deeds


def test_name_said_only_by_the_hero_does_not_count():
    text = story().replace("支书：「往后就叫你柯卫海。」", "柯卫海：「我叫柯卫海。」").replace(
        "小海：「卫海拖船回来了！」", "小海：「拖船回来了！」").replace(
        "宋大娘：「卫海，把船托起来！」", "宋大娘：「把船托起来！」")
    assert "NAME_SPOKEN" in codes(sc.check(sc.parse(text)), "WARN")


def test_calls_line_overrides_the_given_name_guess():
    # 卜怕苦's given-name guess 「怕苦」 would match 「咱这儿不兴怕苦」; a 称呼 line pins the real forms of address
    text = MONTAGE.replace("- 主角：卜怕苦", "- 主角：卜怕苦\n- 称呼：卜怕苦、卜工").replace(
        "老乡：「中！」", "队长：「咱这儿不兴怕苦。」")
    s = sc.parse(text)
    assert s.calls == ["卜怕苦", "卜工"]
    res = {r.code: r for r in sc.check(s)}
    assert res["NAME_SPOKEN"].level == "PASS" and "卜工好" in res["NAME_SPOKEN"].msg
    s.calls = []  # without it the guess hits the wrong line first
    assert "不兴怕苦" in {r.code: r for r in sc.check(s)}["NAME_SPOKEN"].msg


def test_density_counts_characters_not_lines():
    thin = story().replace("宋大娘：「来，先吃口热饭再说。」", "宋大娘：「嗯。」")
    res = {r.code: r for r in sc.check(sc.parse(thin))}
    assert res["DENSITY"].level == "WARN"


def test_given_name_counts_for_three_character_names():
    assert sc.given_names("史爱民") == {"史爱民", "爱民"}
    assert sc.given_names("贞妮子") == {"贞妮子", "妮子"}
    assert sc.given_names("") == set()


def test_late_first_line_and_late_climax_warn():
    text = story().replace("| 0–3 s | s01 | 起 | 画面 | — | 渔民：「它要掀船！」 |", "| 0–3 s | s01 | 起 | 画面 | — | — |")
    text = text.replace("#好事:救渔民 #高潮 #回扣:掀船", "#好事:救渔民 #回扣:掀船").replace("| #归属 |", "| #归属 #高潮 |")
    warns = codes(sc.check(sc.parse(text)), "WARN")
    assert "CLIMAX" in warns  # 126 s of 135 s = 93%
    assert "HOOK_LINE" in warns  # the first line now comes at 3 s


def test_callback_must_come_back_late():
    text = story().replace("#好事:救渔民 #高潮 #回扣:掀船", "#好事:救渔民 #高潮")
    assert "CALLBACK" in codes(sc.check(sc.parse(text)), "WARN")


def test_digits_and_long_lines_and_long_segments_warn():
    text = story().replace("宋大娘：「海堤开口子了！」", "宋大娘：「海堤开了30米的口子，大家赶紧扛沙袋上去堵住它！」")
    text = text.replace("| 3–6 s | s01 |", "| 3–6 s | s09 |")  # s09 now spans 3 s to 135 s
    warns = codes(sc.check(sc.parse(text)), "WARN")
    assert {"LINE_DIGITS", "LINE_FITS", "SEGMENT"} <= warns


def test_missing_table_is_reported():
    res = sc.check(sc.parse("# 没有表格"))
    assert [r.code for r in res] == ["PARSE"]


def test_template_parses():
    s = sc.parse((SK / "templates" / "script_template.md").read_text(encoding="utf-8"))
    assert s.name == "柯卫海" and s.ip == "克拉肯" and len(s.rows) == 8
    assert s.rows[0].lines == [("渔民甲", "它要掀船！")]


def _frames(n=48, h=60, w=400, text=range(12, 36), box=(150, 20, 100, 16)):
    f = np.full((n, h, w), 40, np.uint8)
    x, y, bw, bh = box
    for i in text:
        f[i, y:y + bh, x:x + bw:3] = 255  # striped like glyph strokes
    return f


def test_burn_scan_finds_steady_text_and_its_box():
    runs, box = bs.scan(_frames(), fps=24, x0=100, y0=500)
    assert runs == [(0.5, 1.5)]
    x, y, w, h = box
    assert 245 <= x <= 255 and y == 520 and 95 <= w <= 100 and h == 16


def test_burn_scan_ignores_blips_and_tall_bright_areas():
    f = _frames(text=[5, 6])  # two frames: a highlight, not a subtitle
    runs, box = bs.scan(f, fps=24, x0=0, y0=0)
    assert runs == [] and box is None
    tall = np.full((24, 60, 400), 40, np.uint8)
    tall[:, 0:60, 100:200] = 255  # a white helmet filling the strip's height
    assert bs.scan(tall, fps=24, x0=0, y0=0, max_span=40) == ([], None)
