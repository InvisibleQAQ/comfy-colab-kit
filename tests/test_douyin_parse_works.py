"""Tests for the profile-grid parser shipped with the douyin-account-breakdown skill."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "parse_works", ROOT / ".claude" / "skills" / "douyin-account-breakdown" / "scripts" / "parse_works.py")
pw = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = pw
_spec.loader.exec_module(pw)

# aweme id whose top 32 bits are 1786800000 (2026-08-15 UTC+8)
ID = str(1786800000 << 32 | 12345)


def card(desc: str, middle: str) -> dict:
    return {"id": ID, "kind": "video", "text": f"测试号：{desc} {middle} {desc}"}


def test_likes_come_from_the_middle_not_the_caption():
    rows, skipped = pw.parse([card("2025年的一次发现 #科普", "Tag: 置顶 56.5万")], "测试号")
    assert skipped == 0
    (r,) = rows
    assert r["likes"] == 565000.0
    assert r["pinned"] is True
    assert r["desc"] == "2025年的一次发现 #科普"
    assert r["hashtags"] == ["科普"]


def test_plain_like_count_and_date_from_id():
    (r,), _ = pw.parse([card("一条作品", "1987")], "测试号")
    assert r["likes"] == 1987.0
    assert r["date"] == "2026-08-15"
    assert r["url"] == f"https://www.douyin.com/video/{ID}"


def test_other_accounts_and_duplicates_are_skipped():
    items = [card("一条作品", "3.2万"), card("一条作品", "3.2万"),
             {"id": "1", "kind": "video", "text": "别的号：推荐 1万 推荐"}]
    rows, skipped = pw.parse(items, "测试号")
    assert len(rows) == 1 and skipped == 2
