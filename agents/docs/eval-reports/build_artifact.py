#!/usr/bin/env python3
"""Turn a standalone interactive report into a Claude Artifact payload.

Why this exists: the Artifact CSP admits Google Fonts and nothing else, so the
MathJax CDN <script> these reports rely on is blocked and every formula silently
disappears. This inlines MathJax so the published page renders the same as the
local file, and strips the document wrapper the Artifact runtime supplies itself.

The committed .html stays the single source of truth; the artifact payload is a
derived build, never edited by hand.

    python3 build_artifact.py <report.html> [-o out.html] [--mathjax cached.js]

The MathJax bundle (~2 MB) is downloaded once and cached next to this script.
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys
import urllib.request

MATHJAX_URL = "https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-svg.js"
HERE = pathlib.Path(__file__).resolve().parent
CACHE = HERE / ".mathjax-tex-svg.js"          # gitignored; re-downloaded on demand


def load_mathjax(explicit: pathlib.Path | None) -> str:
    if explicit:
        return explicit.read_text(encoding="utf-8")
    if not CACHE.exists():
        print(f"[build] downloading MathJax -> {CACHE.name}", file=sys.stderr)
        with urllib.request.urlopen(MATHJAX_URL, timeout=120) as r:
            CACHE.write_bytes(r.read())
    return CACHE.read_text(encoding="utf-8")


def build(src: pathlib.Path, mathjax: str) -> str:
    html = src.read_text(encoding="utf-8")

    style = re.search(r"<style>(.*?)</style>", html, re.S).group(1)
    fonts = re.search(r'(<link href="https://fonts\.googleapis\.com[^>]*>)', html).group(1)
    title = re.search(r"<title>(.*?)</title>", html, re.S).group(1).strip()
    mjcfg = re.search(r"(window\.MathJax=\{.*?\};?)\s*</script>", html, re.S).group(1)

    body = html.split("<body>", 1)[1].rsplit("</body>", 1)[0]
    own_js = re.findall(r"<script>(.*?)</script>", body, re.S)[-1]
    body_html = body.rsplit("<script>", 1)[0].rstrip()

    # MathJax config must precede the library; the library goes last so 2 MB of
    # JavaScript does not block first paint.
    return "\n".join([
        f"<title>{title}</title>",
        fonts,
        f"<style>\n{style}\n</style>",
        body_html,
        f"<script>\n{own_js}\n</script>",
        f"<script>\n{mjcfg}\n</script>",
        f"<script>\n{mathjax}\n</script>",
    ])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", type=pathlib.Path, help="the committed report .html")
    ap.add_argument("-o", "--out", type=pathlib.Path, help="output path (default: <source>.artifact.html)")
    ap.add_argument("--mathjax", type=pathlib.Path, help="use this MathJax bundle instead of downloading")
    args = ap.parse_args()

    out = args.out or args.source.with_suffix(".artifact.html")
    doc = build(args.source, load_mathjax(args.mathjax))
    out.write_text(doc, encoding="utf-8")

    for tag in ("<!doctype", "<html", "<head>", "<body", "</body>", "</html>"):
        if re.search(re.escape(tag), doc[: doc.index("__webpack_modules__")], re.I):
            sys.exit(f"error: wrapper tag {tag} survived into the page portion")

    print(f"[build] {out}  ({len(doc.encode('utf-8')) / 1024 / 1024:.2f} MB, 16 MB limit)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
