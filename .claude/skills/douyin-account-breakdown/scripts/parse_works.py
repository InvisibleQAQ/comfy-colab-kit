"""Turn a BrowserOS dump of a Douyin profile grid into works.json and works.csv.

usage: python parse_works.py <dump.json> <out_dir> --author <account name>

<dump.json> is what the grid-extraction run script in SKILL.md returns: {"items": [...]}, or the same object
wrapped by BrowserOS as {"value": {"items": [...]}}. Every item has `id`, `kind` (video | note) and `text`,
the link text of one grid card, which reads "<author>：<desc> <middle> <desc>". <middle> holds the Tag flags
(置顶 …) and the like count. Cards whose text does not start with "<author>：" (recommendations, ads) are
skipped and counted.

Likes are read only from <middle>, never from the description: a caption such as "2025年" must not become
2025 likes. The publish date comes from the aweme id (top 32 bits = unix seconds, shown in UTC+8); it can
differ from the date on the page by one day.
"""
import argparse
import csv
import datetime as dt
import json
import pathlib
import re

CST = dt.timezone(dt.timedelta(hours=8))


def split_card(body: str) -> tuple[str, str]:
    """Return (desc, middle): the longest prefix that is also the suffix, with a short middle between."""
    for n in range(len(body) // 2, 0, -1):
        if body[:n] == body[-n:] and len(body) - 2 * n < 60:
            return body[:n], body[n:-n].strip()
    return body, ""


def parse_likes(middle: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?万|\d+)\s*$", middle)
    if not m:
        return None
    s = m.group(1)
    return float(s[:-1]) * 1e4 if s.endswith("万") else float(s)


def parse(items: list[dict], author: str) -> tuple[list[dict], int]:
    prefix = author + "："
    rows, skipped, seen = [], 0, set()
    for it in items:
        txt = it["text"]
        if not txt.startswith(prefix) or it["id"] in seen:
            skipped += 1
            continue
        seen.add(it["id"])
        desc, middle = split_card(txt[len(prefix):])
        flags = re.findall(r"Tag: (\S+)", middle)
        date = dt.datetime.fromtimestamp(int(it["id"]) >> 32, CST).strftime("%Y-%m-%d")
        rows.append({"id": it["id"], "kind": it["kind"], "date": date, "likes": parse_likes(middle),
                     "pinned": "置顶" in flags, "flags": flags, "desc": desc.strip(),
                     "hashtags": re.findall(r"#([^\s#@]+)", desc),
                     "url": f"https://www.douyin.com/{it['kind']}/{it['id']}"})
    rows.sort(key=lambda r: (r["date"], r["id"]), reverse=True)
    return rows, skipped


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dump")
    ap.add_argument("out_dir")
    ap.add_argument("--author", required=True, help="account display name exactly as it prefixes each card")
    a = ap.parse_args()
    raw = json.loads(pathlib.Path(a.dump).read_text(encoding="utf-8"))
    items = (raw.get("value") or raw)["items"]
    rows, skipped = parse(items, a.author)
    out = pathlib.Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "works.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(out / "works.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "likes", "pinned", "id", "desc"])
        for r in rows:
            w.writerow([r["date"], r["likes"], int(r["pinned"]), r["id"], r["desc"][:80]])
    total = sum(r["likes"] or 0 for r in rows)
    print(f"{len(rows)} works, {skipped} other cards skipped, {sum(r['likes'] is None for r in rows)} without likes, "
          f"likes total {total / 1e4:.1f}万 (compare with 获赞 on the profile)")


if __name__ == "__main__":
    main()
