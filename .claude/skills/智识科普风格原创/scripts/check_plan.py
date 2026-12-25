#!/usr/bin/env python3
"""Check storyboard timing, shared keyframes and reveals in Markdown. No media or network access."""
from __future__ import annotations

import argparse
import re
import sys
from decimal import Decimal
from pathlib import Path

FIELDS = "段 起秒 止秒 生成秒 接法 首图 尾图 画面线索 口播 字幕 看清秒 揭晓秒 答案".split()
SAME_CLIP = "起秒 止秒 生成秒 接法 首图 尾图".split()


def cells(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def tables(text):
    """A document can hold several independently timed episodes and unrelated fact tables."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        head = cells(line)
        if not {"段", "起秒", "止秒"}.issubset(head):
            continue
        missing = set(FIELDS) - set(head)
        if missing or len(set(head)) != len(head):
            raise ValueError(f"第 {i+1} 行表头重复或缺列 {'、'.join(sorted(missing))}")
        divider = cells(lines[i + 1]) if i + 1 < len(lines) else []
        if len(divider) != len(head) or not all(re.fullmatch(r":?-+:?", cell) for cell in divider):
            raise ValueError(f"第 {i+1} 行表头后缺少分隔行")
        rows = []
        for j in range(i + 2, len(lines)):
            if not lines[j].strip():
                break
            values = cells(lines[j])
            if len(values) != len(head):
                raise ValueError(f"第 {j+1} 行列数与表头不符")
            rows.append((j + 1, dict(zip(head, values))))
        if not rows:
            raise ValueError(f"第 {i+1} 行分镜表为空")
        yield rows


def seconds(raw):
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", raw):
        raise ValueError(f"时间应为非负秒数，收到 {raw!r}")
    return Decimal(raw)


def check_episode(rows):
    previous = None
    clips = set()
    reveals = 0
    last_answer = None
    for number, row in rows:
        try:
            clip = row["段"]
            if any(not row[k] for k in FIELDS):
                raise ValueError("有空列，无口播、字幕或揭晓请填 —")
            if any(row[k] == "—" for k in ("段", "首图", "尾图", "画面线索")):
                raise ValueError("缺少段号、首尾图或画面线索")
            start, end = seconds(row["起秒"]), seconds(row["止秒"])
            if not start < end <= start + 15:
                raise ValueError("片段时长必须大于 0 且不超过 15 秒")
            duration = row["生成秒"]
            if duration != "—" and not (duration.isascii() and duration.isdigit() and 4 <= int(duration) <= 15):
                raise ValueError("生成秒须为 4–15 整秒，实拍或复用素材填 —")
            if previous and previous["段"] == clip:
                if any(previous[k] != row[k] for k in SAME_CLIP):
                    raise ValueError("同段多问必须共用起止、生成秒、接法和首尾图")
            else:
                if clip in clips:
                    raise ValueError("段号重复且不相邻")
                clips.add(clip)
                if previous:
                    if start != seconds(previous["止秒"]):
                        raise ValueError("画面时间轴有空隙或重叠")
                    if row["接法"] not in {"接", "切"}:
                        raise ValueError("后续镜头用 接 或 切")
                    if row["接法"] == "接" and previous["尾图"] != row["首图"]:
                        raise ValueError("连续镜头首图应与上段尾图相同，换景请标 切")
                elif row["接法"] != "起":
                    raise ValueError("第一段接法填 起")
                last_answer = None
            previous = row
            parts = row["看清秒"], row["揭晓秒"], row["答案"]
            if parts == ("—", "—", "—"):
                continue
            if "—" in parts:
                raise ValueError("看清秒、揭晓秒、答案要同时提供或都填 —")
            seen, answer = seconds(parts[0]), seconds(parts[1])
            if not start <= seen < answer < end:
                raise ValueError("应满足 起秒 ≤ 看清秒 < 揭晓秒 < 止秒")
            if last_answer is not None and answer <= last_answer:
                raise ValueError("同段揭晓时间必须递增")
            last_answer = answer
            reveals += 1
        except ValueError as exc:
            raise ValueError(f"第 {number} 行，段 {row['段']}，{exc}") from exc
    return len(clips), reveals


def check(text):
    counts = [check_episode(rows) for rows in tables(text)]
    if not counts:
        raise ValueError("未找到分镜表，请沿用 references/原创样稿.md 的表头")
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    path = parser.parse_args().plan
    try:
        counts = check(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        print(f"{path}  {exc}", file=sys.stderr)
        return 1
    for i, (clips, answers) in enumerate(counts, 1):
        print(f"表 {i}  {clips} 段，{answers} 次揭晓。请另核画面、口播和事实。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
