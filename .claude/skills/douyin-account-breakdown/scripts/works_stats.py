"""Monthly, per-era and per-topic like statistics for the works.json written by parse_works.py.

usage: python works_stats.py <works.json> [--labels labels.json] [--era NAME:YYYY-MM-DD:YYYY-MM-DD ...]
                             [--hit 200000] [--min-month 2] [--out stats.md]

--labels  JSON file {"names": {"CODE": "显示名", ...}, "labels": {"<work id>": "CODE", ...}} written by hand
          after reading works.csv (template: templates/labels_example.json). Every work must be labelled;
          unlabelled ids are listed and the script exits 1. The labels are also written back into
          works.json as `topic`.
--era     one growth stage, repeatable, in date order, e.g. --era "第二波:2026-07-01:2026-12-31".
--hit     like count that counts as a hit in the era table (default 200000).
--min-month  months with fewer works are left out of the monthly table and listed under it (default 2).

Medians, not means: one viral work moves a mean several times over.
"""
import argparse
import json
import pathlib
import statistics as st
import sys
from decimal import ROUND_HALF_UP, Decimal


def wan(x: float | None) -> str:
    """1.55e4 -> "1.6 万" (round half up, as people round by hand; f-strings would give 1.5)."""
    if x is None:
        return "–"
    return f"{Decimal(str(x / 1e4)).quantize(Decimal('0.1'), ROUND_HALF_UP)} 万"


def med(xs: list[float]) -> float | None:
    return st.median(xs) if xs else None


def monthly(works: list[dict], min_month: int) -> list[str]:
    by = {}
    for w in works:
        by.setdefault(w["date"][:7], []).append(w["likes"])
    out = ["| 月份 | 发布 | 点赞中位数 | 当月最高 |", "| :--- | ---: | ---: | ---: |"]
    small = []
    for m in sorted(by):
        xs = by[m]
        if len(xs) < min_month:
            small.append(f"{m}（{len(xs)} 条）")
            continue
        out.append(f"| {m} | {len(xs)} | {wan(med(xs))} | {wan(max(xs))} |")
    if small:
        out += ["", "未列入的月份：" + "、".join(small) + "。"]
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("works")
    ap.add_argument("--labels")
    ap.add_argument("--era", action="append", default=[])
    ap.add_argument("--hit", type=float, default=2e5)
    ap.add_argument("--min-month", type=int, default=2)
    ap.add_argument("--out")
    a = ap.parse_args()

    p = pathlib.Path(a.works)
    works = [w for w in json.loads(p.read_text(encoding="utf-8")) if w.get("likes") is not None]
    eras = [tuple(e.rsplit(":", 2)) for e in a.era]
    lines = ["## 月度", ""] + monthly(works, a.min_month)

    names = {}
    if a.labels:
        lab = json.loads(pathlib.Path(a.labels).read_text(encoding="utf-8"))
        names, labels = lab["names"], lab["labels"]
        missing = [w for w in works if w["id"] not in labels]
        unknown = sorted({c for c in labels.values() if c not in names})
        if missing or unknown:
            for w in missing:
                print("unlabelled", w["id"], w["date"], w["desc"][:30], file=sys.stderr)
            if unknown:
                print("codes missing from names:", ", ".join(unknown), file=sys.stderr)
            sys.exit(1)
        allw = json.loads(p.read_text(encoding="utf-8"))
        for w in allw:
            if w["id"] in labels:
                w["topic"] = labels[w["id"]]
        p.write_text(json.dumps(allw, ensure_ascii=False, indent=1), encoding="utf-8")
        for w in works:
            w["topic"] = labels[w["id"]]

    if eras:
        head = f"| 阶段 | 作品数 | 点赞中位数 | 点赞 ≥ {a.hit / 1e4:g} 万的条数 |" + (" 主要题材 |" if names else "")
        lines += ["", "## 阶段", "", head, "| :--- | ---: | ---: | ---: |" + (" :--- |" if names else "")]
        for name, lo, hi in eras:
            xs = [w for w in works if lo <= w["date"] <= hi]
            row = f"| {name}（{lo} ~ {hi}） | {len(xs)} | {wan(med([w['likes'] for w in xs]))} | " \
                  f"{sum(w['likes'] >= a.hit for w in xs)} |"
            if names:
                mix = {}
                for w in xs:
                    mix[w["topic"]] = mix.get(w["topic"], 0) + 1
                row += " " + "、".join(f"{names[k]} {v}" for k, v in sorted(mix.items(), key=lambda kv: -kv[1])[:3]) + " |"
            lines.append(row)

    if names:
        cols = "".join(f" {e[0]}（数量 / 中位数） |" for e in eras)
        lines += ["", "## 题材", "", "| 题材 | 作品数 | 点赞中位数 | 最高 |" + cols,
                  "| :--- | ---: | ---: | ---: |" + " ---: |" * len(eras)]
        used = [c for c in names if any(w["topic"] == c for w in works)]
        for c in sorted(used, key=lambda c: -med([w["likes"] for w in works if w["topic"] == c])):
            xs = [w for w in works if w["topic"] == c]
            cells = ""
            for _, lo, hi in eras:
                ys = [w["likes"] for w in xs if lo <= w["date"] <= hi]
                cells += f" {len(ys)} / {wan(med(ys))} |" if ys else " – |"
            lines.append(f"| {names[c]} | {len(xs)} | {wan(med([w['likes'] for w in xs]))} | "
                         f"{wan(max(w['likes'] for w in xs))} |" + cells)

    text = "\n".join(lines) + "\n"
    if a.out:
        pathlib.Path(a.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
