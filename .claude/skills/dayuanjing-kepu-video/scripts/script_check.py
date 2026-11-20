"""Mechanical checks for a narrated science-short script (大圆镜 style).

usage: python script_check.py <script.md|txt> [--cpm 245] [--json] [--strict]

Input, either:
  timed lines - any line holding a [mm:ss], [mm:ss.s] or [mm:ss–mm:ss] timestamp, e.g.
                "- **s01** [00:00.3] 1995年……（13.2 秒）" or "[00:07] 男声：一——".
                Lines without a timestamp (headings, notes) are ignored.
  plain text  - no timestamps at all; sentences get times from the reading speed --cpm (characters per
                minute, default 245, the 大圆镜 narration speed).

Rules (WARN when broken), each held by 10 or all 11 of the 大圆镜 samples:
  HOOK_QUESTION  an explicit question within the first 90 s (the 大圆镜 baseline counts character lines too)
  ENDING_NO_ASK  the last 30 s do not ask for likes, follows or comments
  CALLBACK       WARN only when the first and last 60 s share no content word at all; otherwise INFO listing
                 the shared words. A topic noun alone (三星堆、茶叶) is enough to share, so judge by hand.
Reference numbers (INFO), printed next to the 大圆镜 range so the script can be compared:
  BEATS          turn or question lines per minute, longest stretch without one
  STATS          length, characters per minute, precise numbers per minute (years counted separately),
                 「你」 count

The text cannot show whether one metaphor holds the film together, whether each metaphor is drawn on screen,
or whether the ending elevates the subject: use the checklist in SKILL.md for those.
Exit code is 0 unless --strict is given and a rule warns.

Calibration, 2026-11-19, on Qwen transcripts of 11 大圆镜 samples (section 13 of the local, untracked
00_da_yuan_jing_learning/llm/appraise_<key>.md); a threshold that 大圆镜 itself fails is a wrong threshold.
  sample        likes   first question  beats/min  longest gap s  numbers/min  years
  三星堆        245.9万  00:01 (char)    2.5        81             1.7          3
  端粒与凋亡    142.0万  01:14           2.2        61             1.3          6
  水稻           83.0万  00:58           1.9        68             2.7          3
  麻醉           76.4万  00:05 (char)    2.1        140            0.3          1
  怪诞虫         56.5万  00:06           2.7        93             1.6          4
  玩梗           31.3万  00:27           2.5        79             1.0          7
  小麦           28.6万  00:01 (char)    1.4        102            2.3          6
  茶叶           27.4万  00:24           2.2        64             1.3          5
  年薪50万       13.1万  00:00           4.2        42             2.6          4
  胰岛素         12.1万  00:26 (char)    2.1        85             2.3          4
  淋病            1.0万  06:54           1.3        82             2.5          9
  GTA v3 script     -    01:51           1.7        84             5.8          16
"(char)" marks a character line: one short character line is how 大圆镜 gets a question in early.
None of these numbers tracks likes; they are reference ranges, not targets.
"""
import argparse
import json
import pathlib
import re
import sys
from dataclasses import asdict, dataclass

TS = re.compile(r"\[(\d{1,2}):(\d{2}(?:\.\d+)?)(?:\s*[–—\-~～至]\s*(\d{1,2}):(\d{2}(?:\.\d+)?))?\]")
DUR = re.compile(r"[（(]\s*(\d+(?:\.\d+)?)\s*秒\s*[）)]\s*$")
LABEL = re.compile(r"^(?:(?:旁白|女声|男声|角色|台词|字幕|画外音|[一-龥]{1,4}声)(?:[/／][^\s：:]{1,6})?"
                   r"|[一-龥A-Za-z]{1,6}(?=[（(]))(?:[（(][^）)]{0,16}[）)])?[：:]")
QUESTION = re.compile(r"[？?]|[吗呢么][。！!…—\s]*$|为什么|为何|怎么|如何|是谁|难道|凭什么|到底|究竟|哪[里儿个些]|多少")
TURN = re.compile(r"可是|然而|但是|但|不过|却|没想到|竟然|其实|真相|反而|偏偏|谁知|直到"
                  r"|(?:^|[，。！？；\s])可(?![以能怕爱靠口乐见惜])")
ASK = re.compile(r"点赞|关注|三连|评论区|订阅|下期见|转发给|记得收藏")
NUMBER = re.compile(r"\d+(?:\.\d+)?\s*(?:年|米|万|亿|吨|秒|分钟|小时|天|倍|个|株|岁|次|%|度|公里|克|份)"
                    r"|[一二三四五六七八九十百千万两]+(?:年|米|万|亿|吨|秒|分钟|小时|天|倍|株|岁|次|成)")
YEAR = re.compile(r"\d{4}\s*年|[零〇一二三四五六七八九]{4}年")
VAGUE = re.compile(r"[一两]\s*\S")  # 一次、一株、两米: not a precise number
CJK = re.compile(r"[一-龥]+")
FUNC = set("的了是在一着把被让为和就都也又还才而与及或么吗呢啊吧这那个们有不人地得")
COMMON = set("我们 他们 你们 它们 没有 什么 就是 但是 可是 自己 已经 不是 还是 这样 那么 因为 所以 如果 时候 现在 "
             "一样 起来 出来 下去 知道 真的 这些 那些 之后 之前 一下 怎么 为了 成了 到了 开始 发现 作为 而是".split())
HOOK_S, CALLBACK_S, ASK_S = 90.0, 60.0, 30.0
# min-max of the calibration table in the module docstring
REF_BEATS, REF_GAP, REF_CPM, REF_NUM = (1.3, 4.2), (42, 140), (207, 288), (0.3, 2.7)


@dataclass
class Line:
    t: float
    end: float
    text: str


@dataclass
class Result:
    level: str  # PASS | WARN | INFO
    code: str
    message: str


def clean(s: str) -> str:
    s = DUR.sub("", s).strip()
    s = re.sub(r"\*\*[^*]*\*\*", "", s)  # **s01** segment ids
    s = s.strip(" -*\t“”\"「」『』")
    return LABEL.sub("", s).strip(" “”\"「」")


def chars(s: str) -> int:
    """Spoken units: each Chinese character, each English word and each digit run counts as one."""
    return len(re.findall(r"[一-龥]|[A-Za-z]+|\d+", s))


def parse(text: str, cpm: float = 245) -> list[Line]:
    timed = []
    for raw in text.splitlines():
        m = TS.search(raw)
        if not m:
            continue
        t = int(m.group(1)) * 60 + float(m.group(2))
        dm = DUR.search(raw)
        d = float(dm.group(1)) if dm else None
        if d is None and m.group(3):  # [mm:ss–mm:ss] range
            d = int(m.group(3)) * 60 + float(m.group(4)) - t
        body = clean(raw[m.end():])
        if body:
            timed.append((t, d if d and d > 0 else None, body))
    if timed:
        out = []
        for i, (t, d, body) in enumerate(timed):
            nxt = timed[i + 1][0] if i + 1 < len(timed) else None
            end = t + d if d else (nxt if nxt is not None and nxt > t else t + chars(body) * 60 / cpm)
            out.append(Line(t, end, body))
        return out
    out, t = [], 0.0
    for sent in re.split(r"(?<=[。！？!?])|\n", text):
        sent = clean(sent)
        if not sent or sent.startswith("#"):
            continue
        d = chars(sent) * 60 / cpm
        out.append(Line(t, t + d, sent))
        t += d
    return out


def mmss(t: float) -> str:
    return f"{int(t) // 60:02d}:{int(t) % 60:02d}"


def content_grams(s: str, lo: int = 2, hi: int = 6) -> set[str]:
    grams = set()
    for run in CJK.findall(s):
        for n in range(lo, min(hi, len(run)) + 1):
            for i in range(len(run) - n + 1):
                g = run[i:i + n]
                if g[0] not in FUNC and g[-1] not in FUNC and g not in COMMON:
                    grams.add(g)
    return grams


def numbers(s: str) -> list[str]:
    """Precise numbers with a unit (2.53米、三十六年、1995年); a bare 一/两 plus a unit does not count."""
    return [n for n in NUMBER.findall(s) if not VAGUE.fullmatch(n)]


def check(lines: list[Line]) -> list[Result]:
    if not lines:
        return [Result("WARN", "PARSE", "no lines found")]
    total = max(x.end for x in lines)
    minutes = total / 60
    res = []

    q = next((x for x in lines if QUESTION.search(x.text)), None)
    found = f"first question at {mmss(q.t)}: {q.text[:40]}" if q else "no question in the whole script"
    ok = q is not None and q.t <= HOOK_S
    res.append(Result("PASS" if ok else "WARN", "HOOK_QUESTION",
                      found + ("" if ok else f" (10 of 11 大圆镜 samples: within 0-74 s)")))

    head = " ".join(x.text for x in lines if x.t < CALLBACK_S)
    tail = " ".join(x.text for x in lines if x.end > total - CALLBACK_S)
    shared = content_grams(head) & content_grams(tail)
    shared = sorted((w for w in shared if not any(w != o and w in o for o in shared)), key=len, reverse=True)
    res.append(Result("INFO" if shared else "WARN", "CALLBACK",
                      f"first and last {CALLBACK_S:.0f} s share: {'、'.join(shared[:6])} (judge whether it is a real callback)"
                      if shared else f"no content word shared between the first and last {CALLBACK_S:.0f} s"))

    asks = [x for x in lines if x.end > total - ASK_S and ASK.search(x.text)]
    res.append(Result("WARN" if asks else "PASS", "ENDING_NO_ASK",
                      f"asks the audience at {mmss(asks[0].t)}: {asks[0].text[:40]}" if asks
                      else "the ending does not ask for likes, follows or comments"))

    beats = [x.t for x in lines if TURN.search(x.text) or QUESTION.search(x.text)]
    marks = [0.0] + beats + [total]
    g, a, b = max((y - x, x, y) for x, y in zip(marks, marks[1:]))
    res.append(Result("INFO", "BEATS", f"{len(beats) / minutes:.1f} turn or question lines per minute "
                      f"(大圆镜 {REF_BEATS[0]}-{REF_BEATS[1]}); longest stretch without one {g:.0f} s, "
                      f"{mmss(a)}-{mmss(b)} (大圆镜 {REF_GAP[0]}-{REF_GAP[1]} s)"))

    nums = [n for x in lines for n in numbers(x.text)]
    years = sum(bool(YEAR.fullmatch(n)) for n in nums)
    you = sum(x.text.count("你") for x in lines)
    n_chars = sum(chars(x.text) for x in lines)
    res.append(Result("INFO", "STATS", f"{mmss(total)} long; {n_chars / minutes:.0f} chars/min "
                      f"(大圆镜 {REF_CPM[0]}-{REF_CPM[1]}); {len(nums) / minutes:.1f} precise numbers/min "
                      f"(大圆镜 {REF_NUM[0]}-{REF_NUM[1]}), {years} of them years; 「你」 x{you}"))
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("script")
    ap.add_argument("--cpm", type=float, default=245)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    res = check(parse(pathlib.Path(a.script).read_text(encoding="utf-8"), a.cpm))
    if a.json:
        print(json.dumps([asdict(r) for r in res], ensure_ascii=False, indent=1))
    else:
        for r in res:
            print(f"{r.level:<5} {r.code:<14} {r.message}")
    sys.exit(1 if a.strict and any(r.level == "WARN" for r in res) else 0)


if __name__ == "__main__":
    main()
