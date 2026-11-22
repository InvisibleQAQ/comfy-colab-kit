"""Mechanical checks for a two-channel character-short script (caption-only narration + spoken lines).

usage: python drama_check.py <script.md> [--subject 名字] [--cps 6] [--json] [--strict]

Input: a Markdown table whose header holds the columns 时间, 黄字旁白 and 角色台词 (the 画面 column is optional),
one row per shot, as in templates/script_example.md:
    | 0–2.5 s | 银行柜台后…… | 沈墨放弃银行的稳定工作 / 要一个人做游戏 | 主管：「辞职做游戏？你图什么？」 |
  时间      "a–b s" (seconds) or "mm:ss–mm:ss"; "-" or "–" between the two ends.
  黄字旁白  caption lines separated by " / " or "<br>"; a cell starting with （同上 continues the previous caption;
            an empty cell or "—" means no caption.
  角色台词  one or more lines 「speaker：「text」」 separated by "；" or "<br>"; text inside 「」 if present,
            otherwise everything after the first "："; "—" means no line.

Rules (WARN when broken). Thresholds come from the reference short (Douyin 7682360548557655322), measured 2026-11-22:
  HOOK_CAPTION   the first caption is on screen by 1.0 s (reference: 0.1 s)
  HOOK_SUBJECT   with --subject, the first caption names the subject (reference: the protagonist's name in line 1)
  HOOK_CONFLICT  a spoken line ending in ？ or ！ starts by 3.0 s (reference: a question at 0.18 s)
  CAPTION_LINES  a caption has at most 2 lines and each line at most 20 characters (reference: mostly 14-16, max ~20)
  LINE_LENGTH    a spoken line takes at most 3.0 s at --cps characters per second (default 6; reference lines
                 ran 4.4-9.5 cps and 1.2-2.9 s)
  LINE_DIGITS    spoken lines hold no Arabic digits (write the reading, e.g. 三十岁; the caption may show 30岁)
  LINE_FITS_SHOT the spoken lines of a shot fit inside the shot (a line must not cross a cut)
Reference numbers (INFO): shots, mean and longest shot, captions, spoken lines (reference: 95 shots in 189 s,
about 2 s each; the opening 10 s held 5 shots, 3 captions and 4 lines).

The text cannot show whether the 起承转合 is clear or the hook lands: use the checklist in SKILL.md.
Exit code is 0 unless --strict is given and a rule warns.
"""
import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field

PUNCT = set("，。？！、；：「」『』“”‘’（）《》…—·,.?!;:'\"()- 　")


@dataclass
class Row:
    start: float
    end: float
    caption: list = field(default_factory=list)   # caption lines; [] = none; ["^"] = continues previous
    lines: list = field(default_factory=list)     # (speaker, text)


@dataclass
class Result:
    level: str
    code: str
    msg: str


def parse_time(s):
    s = s.strip().rstrip("sS秒").strip()
    m = re.match(r"^([\d:.]+)\s*[–\-~至]\s*([\d:.]+)$", s)
    if not m:
        raise ValueError(f"bad time cell: {s!r}")

    def sec(x):
        if ":" in x:
            mm, ss = x.split(":", 1)
            return int(mm) * 60 + float(ss)
        return float(x)
    return sec(m.group(1)), sec(m.group(2))


def split_cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse(text):
    rows, cols = [], None
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            cols = None  # any non-table line ends the current table
            continue
        cells = split_cells(line)
        if cols is None:
            if any("黄字旁白" in c for c in cells) and any("角色台词" in c for c in cells) and any("时间" in c for c in cells):
                cols = {k: next(i for i, c in enumerate(cells) if k in c) for k in ("时间", "黄字旁白", "角色台词")}
            continue
        if set("".join(cells)) <= set(":- "):
            continue  # separator row
        t0, t1 = parse_time(cells[cols["时间"]])
        cap = cells[cols["黄字旁白"]] if cols["黄字旁白"] < len(cells) else ""
        dia = cells[cols["角色台词"]] if cols["角色台词"] < len(cells) else ""
        row = Row(t0, t1)
        if cap.startswith("（同上") or cap.startswith("(同上"):
            row.caption = ["^"]
        elif cap and cap not in ("—", "-", "–"):
            row.caption = [x.strip() for x in re.split(r"\s*/\s*|<br\s*/?>", cap) if x.strip()]
        if dia and dia not in ("—", "-", "–"):
            for part in re.split(r"；|<br\s*/?>", dia):
                part = part.strip()
                if not part:
                    continue
                spk, _, rest = part.partition("：")
                if not rest:
                    spk, rest = "", part
                q = re.search(r"「(.*)」", rest)
                row.lines.append((spk.strip(), (q.group(1) if q else rest).strip()))
        rows.append(row)
    if not rows:
        raise ValueError("no table with 时间 / 黄字旁白 / 角色台词 columns found")
    return rows


def chars(s):
    return sum(1 for ch in s if ch not in PUNCT and not ch.isspace())


def check(rows, subject=None, cps=6.0):
    out = []
    caps = [r for r in rows if r.caption and r.caption != ["^"]]
    first_cap = caps[0] if caps else None
    if first_cap is None or first_cap.start > 1.0:
        out.append(Result("WARN", "HOOK_CAPTION", "first caption appears at "
                          + (f"{first_cap.start:.1f} s" if first_cap else "never") + "; the reference shows one by 0.1 s"))
    else:
        out.append(Result("PASS", "HOOK_CAPTION", f"first caption at {first_cap.start:.1f} s"))
    if subject:
        if first_cap and any(subject in x for x in first_cap.caption):
            out.append(Result("PASS", "HOOK_SUBJECT", f"first caption names {subject}"))
        else:
            out.append(Result("WARN", "HOOK_SUBJECT", f"first caption does not name {subject}"))
    hook = None
    for r in rows:
        if r.start > 3.0:
            break
        for spk, txt in r.lines:
            if txt.rstrip().endswith(("？", "！", "?", "!")):
                hook = (r.start, txt)
                break
        if hook:
            break
    out.append(Result("PASS", "HOOK_CONFLICT", f"{hook[1]} at {hook[0]:.1f} s") if hook else
               Result("WARN", "HOOK_CONFLICT", "no spoken question or exclamation starts by 3.0 s"))
    bad_cap = [(r.start, c) for r in caps for c in ([f"{len(r.caption)} lines"] if len(r.caption) > 2 else [])
               + [x for x in r.caption if chars(x) > 20]]
    out.append(Result("WARN", "CAPTION_LINES", "; ".join(f"{t:.1f} s: {c}" for t, c in bad_cap)) if bad_cap else
               Result("PASS", "CAPTION_LINES", f"{len(caps)} captions, all ≤2 lines of ≤20 characters"))
    long_l, digit_l, overflow = [], [], []
    for r in rows:
        need = 0.0
        for spk, txt in r.lines:
            d = chars(txt) / cps
            need += d
            if d > 3.0:
                long_l.append(f"{r.start:.1f} s {txt}（约 {d:.1f} s）")
            if re.search(r"\d", txt):
                digit_l.append(f"{r.start:.1f} s {txt}")
        if need > r.end - r.start + 1e-6:
            overflow.append(f"{r.start:.1f}–{r.end:.1f} s needs about {need:.1f} s")
    out.append(Result("WARN", "LINE_LENGTH", "; ".join(long_l)) if long_l else Result("PASS", "LINE_LENGTH", "every line ≤3.0 s"))
    out.append(Result("WARN", "LINE_DIGITS", "; ".join(digit_l)) if digit_l else Result("PASS", "LINE_DIGITS", "no Arabic digits in spoken lines"))
    out.append(Result("WARN", "LINE_FITS_SHOT", "; ".join(overflow)) if overflow else Result("PASS", "LINE_FITS_SHOT", "lines fit their shots"))
    durs = [r.end - r.start for r in rows]
    nlines = sum(len(r.lines) for r in rows)
    out.append(Result("INFO", "STATS", f"{len(rows)} shots over {rows[-1].end - rows[0].start:.1f} s, mean {sum(durs) / len(durs):.1f} s, "
                      f"longest {max(durs):.1f} s; {len(caps)} captions; {nlines} spoken lines (reference: shots about 2 s; "
                      "opening 10 s = 5 shots, 3 captions, 4 lines)"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("script"); ap.add_argument("--subject"); ap.add_argument("--cps", type=float, default=6.0)
    ap.add_argument("--json", action="store_true"); ap.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)
    with open(a.script, encoding="utf-8") as f:
        res = check(parse(f.read()), a.subject, a.cps)
    if a.json:
        print(json.dumps([asdict(r) for r in res], ensure_ascii=False, indent=1))
    else:
        for r in res:
            print(f"{r.level:<5} {r.code:<14} {r.msg}")
    return 1 if a.strict and any(r.level == "WARN" for r in res) else 0


if __name__ == "__main__":
    sys.exit(main())
