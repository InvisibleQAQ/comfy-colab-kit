"""Offline regression tests for the original 智识科普 storyboard and its prompt examples."""
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

SKILL = Path(__file__).resolve().parents[1] / ".claude" / "skills" / "智识科普风格原创"
CODEX = SKILL.parents[2] / ".agents" / "skills" / "zhishi-kepu-original"
REFS = SKILL / "references"
SCRIPT = SKILL / "scripts" / "check_plan.py"
spec = importlib.util.spec_from_file_location("zhishi_plan", SCRIPT)
plan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan)


def table(*rows):
    header = "|".join(plan.FIELDS)
    divider = "|".join(["---"] * len(plan.FIELDS))
    return "\n".join(f"|{r}|" for r in (header, divider, *rows))


SETUP = "1|0|5|5|起|远|近|贴近|请看|看这里|—|—|—"
FIRST = "2|5|11.5|6|接|近|平视|横移|看右边|右边|6|7|甲"
SECOND = "2|5|11.5|6|接|近|平视|拉远|—|再看|9|10|乙"
CUT = "3|11.5|14.5|4|切|纸面|纸底|翻转|—|—|—|—|—"


def test_cut_two_reveals_and_duration_different_from_request():
    assert plan.check(table(SETUP, FIRST, SECOND, CUT)) == [(3, 2)]


def test_new_episode_resets_clock_and_allows_a_review_prefix():
    text = table(SETUP) + "\n\n" + table(CUT.replace("切", "起"))
    assert plan.check(text) == [(1, 0), (1, 0)]


def test_existing_footage_does_not_need_a_generation_request():
    actual = SETUP.replace("|5|起|", "|—|起|")
    replay = "2|5|8|—|切|落下前|落下后|回放水滴|听|—|6|7|一滴"
    assert plan.check(table(actual, replay)) == [(2, 1)]


@pytest.mark.parametrize("bad", [
    FIRST.replace("|接|", "|起|"),
    FIRST.replace("|近|", "|断开|"),
    FIRST.replace("|5|11.5|", "|4.9|11.5|"),
    FIRST.replace("|5|11.5|", "|5.1|11.5|"),
    FIRST.replace("11.5", "21"),
    FIRST.replace("|6|接|", "|3|接|"),
    FIRST.replace("|6|接|", "|16|接|"),
    FIRST.replace("|6|接|", "|6.5|接|"),
    FIRST.replace("|6|7|", "|7|7|"),
    FIRST.replace("|6|7|", "|7|6|"),
    FIRST.replace("|6|7|", "|6|11.5|"),
    FIRST.replace("|6|7|", "|4|7|"),
    FIRST.replace("|6|7|", "|—|7|"),
    FIRST.replace("|6|7|", "|6|NaN|"),
    FIRST.replace("横移", ""),
    FIRST.replace("横移|", ""),
])
def test_rejects_broken_timeline_or_missing_fields(bad):
    with pytest.raises(ValueError, match="第 4 行"):
        plan.check(table(SETUP, bad))


@pytest.mark.parametrize("bad", [
    SECOND.replace("|9|10|", "|5.5|6.5|"),
    SECOND.replace("平视", "俯视"),
    SECOND.replace("|6|接|", "|7|接|"),
    SECOND.replace("11.5", "12"),
])
def test_one_clip_only_has_one_time_range_and_ordered_answers(bad):
    with pytest.raises(ValueError):
        plan.check(table(SETUP, FIRST, bad))


def test_cli_rejects_files_without_a_plan(tmp_path):
    path = tmp_path / "原稿.md"
    path.write_text("只有事实表\n|词|来源|\n|---|---|", encoding="utf-8")
    result = subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True)
    assert result.returncode == 1


def test_original_samples_are_runnable():
    assert plan.check((REFS / "原创样稿.md").read_text(encoding="utf-8")) == [(5, 4), (4, 4)]
    assert plan.check((REFS / "一片叶子.md").read_text(encoding="utf-8")) == [(10, 9)]


def test_all_video_examples_pass_real_lint(tmp_path):
    lint = SKILL.parent / "h3-prompt" / "scripts" / "h3_prompt_lint.py"
    examples = []
    for page in REFS.glob("*.md"):
        body = page.read_text(encoding="utf-8")
        matches = re.findall(r"\*\*MiniMax H3 · [^\n]+ · (\d+) 秒\*\*\n\n```text\n(.*?)\n```", body, re.S)
        assert len(matches) == body.count("integrated_multimodal_description:")
        examples.extend(matches)
    assert len(examples) >= 3
    for seconds, prompt in examples:
        path = tmp_path / "prompt.txt"
        path.write_text(prompt, encoding="utf-8")
        result = subprocess.run([sys.executable, str(lint), str(path), "--mode", "fl2va", "--duration", seconds],
                                capture_output=True, text=True)
        assert result.returncode == 0 and "WARN " not in result.stdout, result.stdout + result.stderr


def test_codex_routes_to_the_same_skill():
    canonical = yaml.safe_load((SKILL / "SKILL.md").read_text(encoding="utf-8").split("---", 2)[1])
    entry = (CODEX / "SKILL.md").read_text(encoding="utf-8")
    adapter = yaml.safe_load(entry.split("---", 2)[1])
    ui = yaml.safe_load((CODEX / "agents/openai.yaml").read_text(encoding="utf-8"))["interface"]
    assert adapter["name"] == CODEX.name
    assert adapter["description"] == canonical["description"]
    assert ui["display_name"] == canonical["name"] == SKILL.name
    assert any((CODEX / link).resolve() == SKILL / "SKILL.md" for link in re.findall(r"\]\(([^)]+)\)", entry))


def test_local_links_resolve():
    for page in [*SKILL.rglob("*.md"), CODEX / "SKILL.md"]:
        for link in re.findall(r"\]\(([^)]+)\)", page.read_text(encoding="utf-8")):
            if "://" not in link and not link.startswith("#"):
                assert (page.parent / link.partition("#")[0]).is_file(), (page, link)
