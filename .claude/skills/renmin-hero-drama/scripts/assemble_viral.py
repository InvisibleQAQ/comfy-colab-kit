"""Run the ai-biopic-drama assemble_film.py with the 「人民的超级英雄」 viral packaging instead of yellow narration.

usage: assemble_viral.py <film.json> <out.mp4> [--size WIDTHxHEIGHT]

The skill script draws two layers: "yellow" (narration) and "white" (dialogue, bottom centre). This wrapper keeps
"white" as is and restyles the "yellow" layer as on-screen 花字 the way the hit videos do (references/viral_breakdown.md, 包装):
  plain text        -> scene / name / note 花字, top left, white heavy serif with a dark edge
  "[T]" + text      -> opening title, top centre, larger
  "[E]" + text      -> end card title, centre of the frame
  "[R]" + text      -> red safety note 「剧情需要，危险动作，请勿模仿」, vertical, left edge
  "[S]" + text      -> the hero's bracketed thought 「（猫！猫！）」: bold yellow with a dark outline, about 1.5x the
                       scene cards, centred left of centre at mid height (where 贞子's bracketed captions sit); the
                       full-width brackets are kept as written
The skill scripts are not modified; we patch film_plan.styles_for and film_kit.text_rgba at runtime.
"""
import pathlib
import sys

SK = pathlib.Path(__file__).resolve().parents[2] / "ai-biopic-drama/scripts"  # sibling skill
sys.path.insert(0, str(SK))
import film_kit as K  # noqa: E402
import film_plan as plan  # noqa: E402
import assemble_film as A  # noqa: E402

_orig_styles = plan.styles_for
_orig_text = K.text_rgba
_EXTRA = {}


def styles_for(w, h):
    s = _orig_styles(w, h)
    white = s["white"]
    k = w / 1280
    flower = dict(white, font="serif_heavy", size=round(34 * k), fill=(255, 255, 255), x=round(36 * k),
                  baseline=round(66 * k), pitch=round(44 * k), align="left", fade_in=0.25, fade_out=0.25)
    title = dict(white, font="serif_heavy", size=round(56 * k), fill=(255, 236, 120), x=w // 2,
                 baseline=round(118 * k), pitch=round(70 * k), align="center")
    red = dict(white, font="sans_bold", size=round(19 * k), fill=(236, 48, 48), x=round(16 * k),
               baseline=round(190 * k), pitch=round(22 * k), align="left",
               edge={**white["edge"], "Ag": 0.25, "As": 0.6})
    end = dict(title, size=round(72 * k), baseline=round(330 * k), pitch=round(96 * k), fill=(255, 255, 255))
    thought = dict(white, font="sans_bold", size=round(51 * k), fill=(255, 222, 40), x=round(400 * k),
                   baseline=round(378 * k), pitch=round(62 * k), align="center",
                   edge={**white["edge"], "Ao": 1.0, "wo": 3.2 * k, "As": 0.7})
    _EXTRA.update(title=title, red=red, end=end, thought=thought)
    s["yellow"] = flower
    return s


def text_rgba(text, st):
    if text.startswith("[T]"):
        return _orig_text(text[3:], _EXTRA["title"])
    if text.startswith("[E]"):
        return _orig_text(text[3:], _EXTRA["end"])
    if text.startswith("[S]"):
        return _orig_text(text[3:], _EXTRA["thought"])
    if text.startswith("[R]"):
        # vertical: one character per line; horizontal punctuation would sit off-axis, so it becomes a gap
        col = ["　" if ch in "，,、。；;：:" else ch for ch in text[3:] if ch.strip()]
        return _orig_text("\n".join(col), _EXTRA["red"])
    return _orig_text(text, st)


plan.styles_for = styles_for
K.text_rgba = text_rgba

if __name__ == "__main__":
    A.main()
