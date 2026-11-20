"""Print chosen numbered sections from appraisal files written with prompts/appraise.txt.

usage: python sections.py <nums comma-separated> <file1.md> [file2.md ...]
example: python sections.py 2,10 llm/appraise_*.md   (openings and endings of every sample side by side)

Models format headings inconsistently ("## 13. 完整…", "**13. 完整…**", "13. 完整…"), so a heading is any
line starting with a number plus one of the section names of appraise.txt. Keep NAMES in sync with the prompt.
"""
import pathlib
import re
import sys

NAMES = "一句话|开头|结构|人物|文案|情绪|画面|声音|包装|结尾|传播|强项|打分|完整"
HEAD = r"(?:#{1,3}\s*)?\**(\d+)\.\s*\**\s*(?:" + NAMES + ")"


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    nums = {s.strip() for s in sys.argv[1].split(",")}
    for f in sys.argv[2:]:
        text = pathlib.Path(f).read_text(encoding="utf-8")
        parts = re.split(r"(?m)^(?=" + HEAD + ")", text)
        print(f"########## {pathlib.Path(f).stem}")
        for p in parts:
            m = re.match(HEAD, p)
            if m and m.group(1) in nums:
                print(p.strip())
        print()


if __name__ == "__main__":
    main()
