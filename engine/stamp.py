"""Stamp the pages in docs/ with a content hash on site.js, style.css, app.js, record.js and shot.js (?v=...), so phones and browsers can
never mix an old page with new styles, and write the app's name from docs/site.js into the page title and the
home-screen manifest. Run after editing the app:
python -m engine.stamp   (tests fail if it is out of date)."""
import glob
import hashlib
import html
import json
import os
import re

from . import config as C

DOCS = os.path.join(C.ROOT, "docs")
FILES = ("style.css", "app.js", "site.js", "record.js", "shot.js")


def version():
    h = hashlib.sha1()
    for f in FILES:
        with open(os.path.join(DOCS, f), "rb") as fh:
            h.update(fh.read())
    return h.hexdigest()[:10]


def stamped(name, s, v):
    """The page text with the current version and app name in it."""
    for f in FILES:
        s = re.sub(r'((?:href|src)="' + re.escape(f) + r')(\?v=[0-9a-f]+)?"', lambda m: f'{m[1]}?v={v}"', s)
    if name == "index.html":
        n, about = html.escape(C.SITE["name"]), html.escape(C.SITE["about"])
        s = re.sub(r"<title>.*?</title>", lambda m: f"<title>{n}</title>", s)
        s = re.sub(r'(<meta name="description" content=")[^"]*', lambda m: m[1] + about, s)
        s = re.sub(r'(<meta name="apple-mobile-web-app-title" content=")[^"]*', lambda m: m[1] + n, s)
        s = re.sub(r'(<b id="weekLabel">)[^<]*', lambda m: m[1] + n, s)
    if name == "manifest.webmanifest":
        s = json.dumps({**json.loads(s), "name": C.SITE["name"], "short_name": C.SITE["name"]}, separators=(",", ":"), ensure_ascii=False)
    return s


def stamp(write=True):
    """Returns the pages that were out of date."""
    v, old = version(), []
    for p in sorted(glob.glob(os.path.join(DOCS, "*.html"))) + [os.path.join(DOCS, "manifest.webmanifest")]:
        with open(p, encoding="utf-8") as f:
            s = f.read()
        new = stamped(os.path.basename(p), s, v)
        if new != s:
            old.append(os.path.basename(p))
            if write:
                with open(p, "w", encoding="utf-8") as f:
                    f.write(new)
    return old


if __name__ == "__main__":
    print(version(), "updated:", stamp() or "nothing")
