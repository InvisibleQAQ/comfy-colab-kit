"""Offline editorial cues for Chinese science shorts. No file writes or model calls.

Input is a spoken script, not a shot table. Accept plain sentences, [mm:ss.s],
[mm:ss–mm:ss], and the legacy **s01** [mm:ss] …（5.0 秒） format.
Time inferred from prose or a later cue is not evidence of a generation boundary.
"""
import argparse
import json
import math
import re
from dataclasses import asdict, dataclass
from pathlib import Path

CLOCK = r"(\d+):(\d{2}(?:\.\d+)?)"
STAMP = re.compile(rf"\[{CLOCK}(?:\s*[–—~～至-]\s*{CLOCK})?\]")
DURATION = re.compile(r"[（(]\s*(\d+(?:\.\d+)?)\s*秒\s*[）)]\s*$")
SPEAKER = re.compile(
    r"^(?:旁白|男声|女声|画外音|字幕|角色|台词|[一-龥]{1,4}声|[一-龥A-Za-z]{1,8}(?=[（(]))"
    r"(?:[/／][^：:]{1,8})?(?:[（(][^）)]{1,32}[）)])?[：:]\s*"
)
QUESTION = re.compile(r"[？?]|为什么|为何|怎么|如何|凭什么|究竟|难道|[吗呢][。！…]*$")
TURN = re.compile(r"然而|可是|但|偏偏|直到|没想到|却|原来|反而|其实|竟然")
ASK = re.compile(r"点赞|三连|下期见|转发给|记得收藏|(?:请|记得|欢迎|点个|别忘了).{0,5}(?:关注|评论|订阅)|关注我")
NUMBER = re.compile(r"(?:\d+(?:\.\d+)?|[零〇幺一二三四五六七八九十百千万亿两]+)"
                    r"\s*(?:公里|分钟|小时|年|米|万|亿|吨|秒|天|倍|个|株|岁|次|%|度|克|份|成)")
YEAR = re.compile(r"(?:\d{4}|[零〇幺一二三四五六七八九]{4})\s*年")
FILLER = set("的了是在一着把被让为和就都也又还才而与及或么吗呢啊吧这那个们有不人地得")
COMMON = set("我们 他们 你们 自己 已经 这样 现在 时候 开始 为什么 什么 多少 怎么 这里 那里 这个".split())


@dataclass
class Line:
    t: float
    end: float
    text: str
    explicit: bool = False


@dataclass
class Result:
    level: str
    code: str
    message: str


def chars(s: str) -> int:
    return len(re.findall(r"[一-龥]|[A-Za-z]+|\d+", s))


def numbers(s: str) -> list[str]:
    return [x for x in NUMBER.findall(s) if not re.fullmatch(r"[一两]\s*\S", x)]


def clean(s: str) -> str:
    s = re.sub(r"^[-* ]*\*\*s\d+\*\*\s*", "", s.strip(), flags=re.I)
    return SPEAKER.sub("", s.strip(" -*\t")).strip(" “”「」『』\"")


def seconds(m: str, s: str, row: int) -> float:
    if float(s) >= 60:
        raise ValueError(f"第 {row} 行秒数必须小于 60")
    return int(m) * 60 + float(s)


def parse(text: str, cpm: float = 245) -> list[Line]:
    if not math.isfinite(cpm) or cpm <= 0:
        raise ValueError("每分钟字数须为正数")
    cues = []
    for row, raw in enumerate(text.splitlines(), 1):
        if raw.lstrip().startswith(("#", "|")):
            continue
        stamp = STAMP.search(raw)
        if not stamp:
            if re.search(r"\[\d+[:：]", raw):
                raise ValueError(f"第 {row} 行时间码不完整")
            continue
        if STAMP.search(raw, stamp.end()):
            raise ValueError(f"第 {row} 行有多个时间码，请每段独占一行")
        m, s, stop_m, stop_s = stamp.groups()
        start = seconds(m, s, row)
        stop = seconds(stop_m, stop_s, row) if stop_m else None
        body = raw[stamp.end():].strip()
        duration = DURATION.search(body)
        if duration:
            end = start + float(duration[1])
            if stop is not None and not math.isclose(end, stop, abs_tol=1e-6):
                raise ValueError(f"第 {row} 行起止与标注时长不符")
            stop = end
            body = body[:duration.start()]
        if stop is not None and stop <= start:
            raise ValueError(f"第 {row} 行结束时间须晚于开始")
        spoken = clean(body)
        if not chars(spoken):
            raise ValueError(f"第 {row} 行缺少口播")
        cues.append((start, stop, spoken))

    lines = []
    if cues:
        for i, (start, stop, spoken) in enumerate(cues):
            inferred = start + chars(spoken) * 60 / cpm
            if i + 1 < len(cues) and cues[i + 1][0] > start:
                inferred = cues[i + 1][0]
            lines.append(Line(start, stop if stop is not None else inferred, spoken, stop is not None))
    else:
        start = 0.0
        for raw in text.splitlines():
            if raw.lstrip().startswith(("#", "|", "```")):
                continue
            for part in re.split(r"(?<=[。！？!?])", raw):
                spoken = clean(part)
                if chars(spoken):
                    end = start + chars(spoken) * 60 / cpm
                    lines.append(Line(start, end, spoken))
                    start = end
    return lines


def mmss(t: float) -> str:
    return f"{int(t) // 60:02d}:{int(t) % 60:02d}"


def content_grams(s: str) -> set[str]:
    grams = set()
    for run in re.findall(r"[一-龥]+", s):
        for size in range(2, min(len(run), 6) + 1):
            for i in range(len(run) - size + 1):
                word = run[i:i + size]
                if word[0] not in FILLER and word[-1] not in FILLER and word not in COMMON:
                    grams.add(word)
    return grams


def check(lines: list[Line]) -> list[Result]:
    if not lines:
        return [Result("WARN", "PARSE", "没有可读口播，请提供独立文稿")]
    out = []
    total = max(x.end for x in lines)
    if total <= 0:
        return [Result("WARN", "TIMELINE", "时长须大于零")]
    for i, x in enumerate(lines):
        if i and x.t < lines[i - 1].end - 1e-6:
            out.append(Result("WARN", "TIMELINE", f"{mmss(x.t)} 与前段重叠或时间倒序"))
        if x.explicit and x.end - x.t > 15 + 1e-6:
            out.append(Result("WARN", "SEGMENT", f"{mmss(x.t)} 超过 15 秒，核对生成切点"))
    q = next((x for x in lines if QUESTION.search(x.text)), None)
    out.append(Result("PASS" if q and q.t <= 90 else "WARN", "HOOK_QUESTION",
                      f"首个问句线索 {mmss(q.t)}，{q.text[:32]}" if q else "未见显式问句，复查画面悬念"))
    out.append(Result("INFO", "OPENING", "另查前三秒能否认出主体和异常，问号不能替代画面"))
    # Disjoint sets of lines: a short film must not match a sentence against itself.
    window = min(60, total / 3)
    head = [x.text for x in lines if x.t < window]
    tail = [x.text for x in lines if x.t >= window and x.end > total - window]
    common = content_grams(" ".join(head)) & content_grams(" ".join(tail))
    words = []
    for word in sorted(common, key=lambda w: (-len(w), w)):
        if not any(word in longer for longer in words):
            words.append(word)
        if len(words) == 6:
            break
    if not head or not tail:
        out.append(Result("INFO", "CALLBACK", "无法分离首尾，请对看开头与末镜"))
    elif words:
        out.append(Result("INFO", "CALLBACK", "首尾共词 " + "、".join(words) + "，另查动作是否改变含义"))
    else:
        out.append(Result("WARN", "CALLBACK", "未见首尾共词，请复核视觉或声音回扣"))
    ask = next((x for x in lines if x.end > total - 30 and ASK.search(x.text)), None)
    out.append(Result("WARN" if ask else "PASS", "ENDING_NO_ASK",
                      f"{mmss(ask.t)} 可能求互动，{ask.text[:32]}" if ask else "结尾未检出求互动用语"))
    marks = sorted(x.t for x in lines if QUESTION.search(x.text) or TURN.search(x.text))
    gap, at = max((b - a, a) for a, b in zip([0.0] + marks, marks + [total]))
    out.append(Result("INFO", "BEATS", f"问句或转折 {len(marks)} 处，最长间隔 {gap:.1f} 秒，从 {mmss(at)} 起"))
    nums = numbers(" ".join(x.text for x in lines))
    mode = "标注" if all(x.explicit for x in lines) else "含估算"
    rate = sum(chars(x.text) for x in lines) * 60 / total
    out.append(Result("INFO", "STATS", f"{mode} {mmss(total)}，约 {rate:.0f} 字/分，"
                      f"数字线索 {len(nums)} 处，含年份 {sum(bool(YEAR.fullmatch(n)) for n in nums)} 处，请手工对表"))
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("script", type=Path)
    parser.add_argument("--cpm", type=float, default=245)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    try:
        results = check(parse(args.script.read_text(encoding="utf-8-sig"), args.cpm))
    except (OSError, ValueError) as error:
        results = [Result("WARN", "PARSE", str(error))]
    if args.json:
        print(json.dumps([asdict(r) for r in results], ensure_ascii=False, indent=2))
    else:
        for r in results:
            print(f"{r.level:<5} {r.code:<14} {r.message}")
    if any(r.code == "PARSE" for r in results):
        return 2
    return int(args.strict and any(r.level == "WARN" for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
