"""Write an HTML contact sheet that the browser renders: one paused <video> tile per timestamp.

usage: python sheet_html.py [--cols=N] <out.html> <video.mp4> <t1> <t2> ...

Each tile uses a media fragment (#t=start,start+0.08) so the browser seeks there and stops. Open the page in
BrowserOS with page.goto("file:///...") inside a run script (the navigate tool refuses file: URLs), then take
the picture with the screenshot tool. This is the still-frame route that keeps video decoding off the CPU:
on 2026-11-19 chrome://media-internals showed every tile of a 12-tile H.264 proxy sheet and a 4-tile HEVC
original sheet decoded by D3D11VideoDecoder with kIsPlatformVideoDecoder = true. Recheck there (open
media-internals first, then load the sheet) if the machine, the browser or the tile count changes a lot.

Use the proxy with 6 columns for an overview; use the original with 2 columns to read subtitles and on-screen
text when a quote has to be verified.
"""
import html
import pathlib
import sys


def mmss(t: float) -> str:
    return f"{int(t) // 60:02d}:{int(t) % 60:02d}"


def main() -> None:
    args = sys.argv[1:]
    cols = 6
    if args and args[0].startswith("--cols="):
        cols = int(args.pop(0).split("=", 1)[1])
    if len(args) < 3:
        sys.exit(__doc__)
    out, video, *ts = args
    src = html.escape(pathlib.Path(video).resolve().as_uri())
    tiles = "\n".join(
        f'<figure><video muted preload="auto" src="{src}#t={float(t):.2f},{float(t) + 0.08:.2f}" autoplay></video>'
        f"<figcaption>{mmss(float(t))}</figcaption></figure>" for t in ts)
    page = f"""<!doctype html><meta charset="utf-8"><style>
body{{margin:0;background:#111;color:#fff;font:14px sans-serif}}
main{{display:grid;grid-template-columns:repeat({cols},1fr);gap:4px;padding:4px}}
figure{{margin:0;position:relative}} video{{width:100%;display:block}}
figcaption{{position:absolute;top:2px;left:2px;background:#000c;padding:1px 4px}}
</style><main>{tiles}</main>"""
    pathlib.Path(out).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(out).write_text(page, encoding="utf-8")
    print(out, len(ts), "tiles")


if __name__ == "__main__":
    main()
