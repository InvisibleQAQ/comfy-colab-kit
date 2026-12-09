"""Mechanical checks for a 「人民的超级英雄」 story script (a foreign IP character comes to China, gets a Chinese
name and uses its power for the people).

usage: python story_check.py <script.md> [--json] [--strict]

Input (see templates/script_template.md):
  Setting lines anywhere in the file:
    - 原名：苦力怕          the IP's own name
    - 中文名：卜怕苦        the name the people give it
    - 主角：卜怕苦          optional; the speaker label the hero has in the 台词 column (default: 中文名)
    - 称呼：卜怕苦、卜工    optional; what other people call the hero (default: the 中文名 and, for a three-character
                            name, its last two characters, e.g. 史爱民 -> 爱民)
  One Markdown shot table whose header holds 时间, 幕, 台词 and 标记 (段, 画面, 花字 are optional):
    | 0–1.5 s | s01 | 起 | 画面… | 花字… | 大娘：「这孩子咋蹲井边？」 | #认IP |
  时间  "a–b s" (seconds) or "mm:ss–mm:ss".
  幕    起 / 承 / 转 / 合.
  台词  one or more 「speaker：「text」」 separated by "；" or "<br>"; "—" means none.
  标记  space-separated tags:
        #认IP        the IP is recognisable in this shot (silhouette, face, signature prop)
        #赐名        the naming scene
        #好事:<名>   one good deed (one tag per deed; repeat the same name on its later shots)
        #回扣:<键>   a planted line or prop and its callbacks (same key each time)
        #遇险        someone (usually a child) is in danger
        #高潮        the climax
        #归属        the hero's identity / family line (「往后村里的事也算我一个」「回家吃饭」)
        #预告        a next-episode teaser
        #期数卡      the series end card (「超级人民 · 第 N 期」)

Rules (WARN when broken). Thresholds come from the 2026-12-07 breakdown of 7 Douyin samples
(references/viral_breakdown.md): story films 万磁侠 27.7万, 贞子 20.5万, 变形机器人 18.8万, 队长 12.2万 likes;
montage films 我的世界 8.3万 and 一个力气比较大的群众 4.6万; our own montage cut 卜怕苦 v3 is the counter-example.
  LENGTH       the film runs 120–255 s (story hits 133–250 s; the montages 46–82 s)
  HOOK_LINE    the first spoken line starts by 1.0 s (hits 0–1 s)
  HOOK_IP      a shot starting before 5 s is tagged #认IP or names the IP in its 台词 / 花字
  ACTS         起, 承, 转, 合 all present and in that order
  DENSITY      at least 80 spoken Chinese characters per minute (hits 90–198; 雷神 81; v3 38). Characters, not
               lines: the hits' transcripts count subtitle cards, and one sentence often spans several cards.
  NAME_SPOKEN  someone other than the hero calls it by its Chinese name (hits: all 5 story films)
  DEEDS        at least 4 different #好事 (hits 4–10)
  CLIMAX       a #高潮 shot starts between 55% and 92% of the film (hits 65–88%)
  CALLBACK     some #回扣 key is used at least twice, first in 起/承 and again in 转/合
  ENDING       a #归属 or #预告 shot starts in the last 20% of the film
  SEGMENT      with a 段 column, every segment spans at most 15 s (the H3 limit)
  LINE_DIGITS  spoken lines hold no Arabic digits (write the reading)
  LINE_FITS    a shot's lines fit in the shot at 6 characters per second (+0.3 s)
INFO: ELDER (a supporting speaker in at least 3 of the 4 acts: 贞子, 队长, 雷神 have one; 万磁侠 and 变形机器人
rotate their supporting cast, so it is not a rule), #赐名 (4 of 5 story films have a naming scene), #遇险 (4 of 5),
#期数卡, counts per act, deed order.

The text cannot show whether the jokes land or the deeds really grow: use the checklist in SKILL.md.
Exit code is 0 unless --strict is given and a rule warns.
"""
import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field

ACTS = ["起", "承", "转", "合"]
PUNCT = set("，。？！、；：「」『』“”‘’（）《》…—·,.?!;:'\"()- 　")
CPS = 6.0


@dataclass
class Row:
    start: float
    end: float
    act: str
    seg: str = ""
    caption: str = ""
    lines: list = field(default_factory=list)   # (speaker, text)
    tags: list = field(default_factory=list)    # "#好事:破冰" etc.


@dataclass
class Script:
    rows: list
    ip: str = ""
    name: str = ""
    hero: str = ""
    calls: list = field(default_factory=list)   # what others call the hero; empty = given_names(name)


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


def parse_lines(cell):
    cell = cell.strip()
    if cell in ("", "—", "-", "–"):
        return []
    out = []
    for part in re.split(r"；|<br\s*/?>", cell):
        part = part.strip()
        if not part or part in ("—", "-"):
            continue
        m = re.match(r"^([^：:「]+)[：:]\s*(.*)$", part)
        if not m:
            out.append(("", part))
            continue
        spk, text = m.group(1).strip(), m.group(2).strip()
        q = re.search(r"「(.*)」", text)
        out.append((spk, q.group(1) if q else text))
    return out


def parse(text):
    meta = {}
    for k in ("原名", "中文名", "主角", "称呼"):
        m = re.search(rf"^\s*[-*]?\s*{k}[：:]\s*(\S+)", text, re.M)
        if m:
            meta[k] = m.group(1).strip()
    rows, cols = [], None
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            cols = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cols is None:
            if all(any(k in c for c in cells) for k in ("时间", "幕", "台词", "标记")):
                cols = {}
                for k in ("时间", "段", "幕", "花字", "台词", "标记"):
                    hit = [i for i, c in enumerate(cells) if k in c]
                    if hit:
                        cols[k] = hit[0]
            continue
        if all(set(c) <= set(":- ") for c in cells):
            continue  # the |---| line

        def get(k):
            i = cols.get(k)
            return cells[i] if i is not None and i < len(cells) else ""
        t0, t1 = parse_time(get("时间"))
        rows.append(Row(t0, t1, get("幕").strip(), get("段").strip(), get("花字").strip(),
                        parse_lines(get("台词")), re.findall(r"#\S+", get("标记"))))
    name = meta.get("中文名", "")
    calls = [x for x in re.split(r"[、，,/]", meta.get("称呼", "")) if x]
    return Script(rows, meta.get("原名", ""), name, meta.get("主角", name), calls)


def given_names(name):
    """The full Chinese name and, for a three-character name, the two-character given name (史爱民 -> 爱民)."""
    out = {name} if name else set()
    if len(name) == 3:
        out.add(name[1:])
    return out


def is_hero(speaker, sc):
    return bool(speaker) and any(x and x in speaker for x in (sc.hero, sc.name, sc.ip))


def tag_values(rows, prefix):
    return [(r, t.split(":", 1)[1]) for r in rows for t in r.tags if t.startswith(prefix + ":") and ":" in t]


def check(sc):
    res = []
    rows = sc.rows

    def add(level, code, msg):
        res.append(Result(level, code, msg))
    if not rows:
        return [Result("WARN", "PARSE", "no shot table with 时间 / 幕 / 台词 / 标记 columns found")]
    total = max(r.end for r in rows)
    lines = [(r, spk, txt) for r in rows for spk, txt in r.lines]

    ok = 120 <= total <= 255
    add("PASS" if ok else "WARN", "LENGTH", f"film runs {total:.0f} s (hits 133–250 s; montages 46–82 s)")

    first = min((r.start for r, _, _ in lines), default=None)
    ok = first is not None and first <= 1.0
    add("PASS" if ok else "WARN", "HOOK_LINE",
        f"first spoken line at {first:.1f} s" if first is not None else "no spoken line at all")

    names = [x for x in (sc.ip, sc.name) if x]
    ok = any(r.start < 5 and ("#认IP" in r.tags or any(n in r.caption or any(n in t for _, t in r.lines)
                                                       for n in names)) for r in rows)
    add("PASS" if ok else "WARN", "HOOK_IP", "the IP is recognisable or named before 5 s" if ok
        else "no shot before 5 s is tagged #认IP or names the IP")

    seen = [a for a in dict.fromkeys(r.act for r in rows) if a]
    ok = seen == ACTS
    add("PASS" if ok else "WARN", "ACTS", f"acts in order: {' '.join(seen) or '—'}")

    chars = sum(len(re.findall(r"[\u4e00-\u9fff]", t)) for _, _, t in lines)
    per_min = chars / total * 60
    add("PASS" if per_min >= 80 else "WARN", "DENSITY",
        f"{chars} spoken characters, {per_min:.0f} per minute, {len(lines)} lines (hits 90–198; montage v3 38)")

    gn = set(sc.calls) or given_names(sc.name)
    callers = [(r, spk, t) for r, spk, t in lines if not is_hero(spk, sc) and any(g in t for g in gn)]
    if not sc.name:
        add("WARN", "NAME_SPOKEN", "no 「中文名：」 line in the script")
    else:
        add("PASS" if callers else "WARN", "NAME_SPOKEN",
            f"{callers[0][1] or '?'} at {callers[0][0].start:.1f} s: 「{callers[0][2]}」" if callers
            else f"nobody but the hero says 「{'」 or 「'.join(sorted(gn))}」")

    acts_by = {}
    for r, spk, _ in lines:
        if spk and not is_hero(spk, sc):
            acts_by.setdefault(spk, set()).add(r.act)
    best = max(acts_by.items(), key=lambda kv: len(kv[1]), default=(None, set()))
    add("INFO", "ELDER", (f"{best[0]} speaks in {len(best[1])} acts" if best[0] else "no supporting speaker at all")
        + " (贞子, 队长, 雷神 keep one 大娘 / 老妇 across at least 3 acts)")

    deeds = list(dict.fromkeys(v for _, v in tag_values(rows, "#好事")))
    add("PASS" if len(deeds) >= 4 else "WARN", "DEEDS", f"{len(deeds)} different deeds (hits 4–10)")

    cl = [r for r in rows if "#高潮" in r.tags]
    if cl:
        pos = cl[0].start / total
        add("PASS" if 0.55 <= pos <= 0.92 else "WARN", "CLIMAX", f"climax at {pos:.0%} of the film (hits 65–88%)")
    else:
        add("WARN", "CLIMAX", "no shot tagged #高潮")

    cb = {}
    for r, v in tag_values(rows, "#回扣"):
        cb.setdefault(v, []).append(r.act)
    good = [k for k, a in cb.items() if len(a) >= 2 and a[0] in ("起", "承") and a[-1] in ("转", "合")]
    add("PASS" if good else "WARN", "CALLBACK",
        f"callbacks planted early and paid off late: {', '.join(good)}" if good
        else "no #回扣 key is planted in 起/承 and used again in 转/合")

    end = [r for r in rows if r.start >= 0.8 * total and ("#归属" in r.tags or "#预告" in r.tags)]
    add("PASS" if end else "WARN", "ENDING", "identity line or teaser in the last 20%" if end
        else "no #归属 or #预告 shot in the last 20% of the film")

    if any(r.seg for r in rows):
        spans = {}
        for r in rows:
            if r.seg:
                a, b = spans.get(r.seg, (r.start, r.end))
                spans[r.seg] = (min(a, r.start), max(b, r.end))
        long = [f"{k} {b - a:.1f} s" for k, (a, b) in spans.items() if b - a > 15.0 + 1e-6]
        add("WARN" if long else "PASS", "SEGMENT", "segments over 15 s: " + ", ".join(long) if long
            else f"{len(spans)} segments, all at most 15 s")

    dig = [f"{r.start:.1f} s 「{t}」" for r, _, t in lines if re.search(r"[0-9０-９]", t)]
    add("WARN" if dig else "PASS", "LINE_DIGITS", "Arabic digits in spoken lines: " + "; ".join(dig) if dig
        else "no Arabic digits in spoken lines")

    over = []
    for r in rows:
        need = sum(len([c for c in t if c not in PUNCT]) for _, t in r.lines) / CPS
        if r.lines and need > (r.end - r.start) + 0.3:
            over.append(f"{r.start:.1f}–{r.end:.1f} s needs {need:.1f} s")
    add("WARN" if over else "PASS", "LINE_FITS", "lines too long for the shot: " + "; ".join(over) if over
        else "every shot's lines fit at 6 characters per second")

    add("INFO", "NAMING", "naming scene (#赐名) present" if any("#赐名" in r.tags for r in rows)
        else "no #赐名 scene (4 of 5 story films have one; 万磁侠 shows the name as a caption instead)")
    add("INFO", "DANGER", "#遇险 present" if any("#遇险" in r.tags for r in rows)
        else "no #遇险 shot (4 of 5 story films put a child or an elder in danger)")
    add("INFO", "CARD", "#期数卡 present" if any("#期数卡" in r.tags for r in rows)
        else "no #期数卡 (队长 ends on 「超级人民 · 第四期」, 万磁侠 on 「未完待续」)")
    per_act = {a: sum(1 for r, _, _ in lines if r.act == a) for a in ACTS}
    add("INFO", "COUNTS", f"{len(rows)} shots; lines per act {per_act}; deeds in order: {' → '.join(deeds) or '—'}")
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("script")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    with open(a.script, encoding="utf-8") as f:
        res = check(parse(f.read()))
    if a.json:
        print(json.dumps([asdict(r) for r in res], ensure_ascii=False, indent=1))
    else:
        for r in res:
            print(f"{r.level:4s} [{r.code}] {r.msg}")
    warns = sum(r.level == "WARN" for r in res)
    print(f"{warns} WARN", file=sys.stderr)
    sys.exit(1 if a.strict and warns else 0)


if __name__ == "__main__":
    main()
