"""An EPUB book as the page reads a document: one chapter at a time, as headings, paragraphs and lists with plain text runs. The chapters'
own markup, styles, scripts and pictures are never passed on; a link goes out only when it is a web or mail address."""
from __future__ import annotations

import posixpath
import re
from html.parser import HTMLParser

HEADS = {f"h{n}": n for n in range(1, 7)}
FLOW = {"p", "div", "blockquote", "pre", "tr", "section", "article", "figcaption", "dt", "dd", "caption"}
SKIP = {"script", "style", "svg", "head", "math", "object", "audio", "video"}
XHTML = ("application/xhtml+xml", "text/html")
CHAPTERS = 2000
BLOCKS = 3000


class _Reader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: list[dict] = []
        self.runs: list[dict] = []
        self.kind, self.skip, self.marks, self.href = "p", 0, {"b": 0, "i": 0}, None

    def flush(self):
        text = "".join(r["text"] for r in self.runs)
        if text.strip() and len(self.blocks) < BLOCKS:
            runs = [{**r, "text": re.sub(r"[ \t\r\n]+", " ", r["text"])} for r in self.runs]
            runs[0]["text"] = runs[0]["text"].lstrip()
            runs[-1]["text"] = runs[-1]["text"].rstrip()
            level = HEADS.get(self.kind)
            self.blocks.append({"t": "h", "level": min(level, 4), "runs": runs} if level else {"t": "li", "level": 0, "ordered": False, "runs": runs} if self.kind == "li" else {"t": "p", "runs": runs})
        self.runs = []

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skip += 1
        elif self.skip:
            return
        elif tag in HEADS or tag in FLOW or tag == "li":
            self.flush()
            self.kind = tag if tag in HEADS or tag == "li" else "p"
        elif tag in ("b", "strong"):
            self.marks["b"] += 1
        elif tag in ("i", "em", "cite"):
            self.marks["i"] += 1
        elif tag == "br":
            self.runs.append({"text": "\n"})
        elif tag == "a":
            link = dict(attrs).get("href") or ""
            self.href = link if re.match(r"(https?|mailto):", link, re.I) else None

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        elif self.skip:
            return
        elif tag in HEADS or tag in FLOW or tag == "li":
            self.flush()
            self.kind = "p"
        elif tag in ("b", "strong"):
            self.marks["b"] = max(0, self.marks["b"] - 1)
        elif tag in ("i", "em", "cite"):
            self.marks["i"] = max(0, self.marks["i"] - 1)
        elif tag == "a":
            self.href = None

    def handle_data(self, data):
        if not self.skip and data:
            self.runs.append({"text": data, **{k: True for k, n in self.marks.items() if n}, **({"href": self.href} if self.href else {})})


class _Titles(HTMLParser):
    """The names of the chapters from the table of contents (the `nav` file of EPUB 3)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found: dict[str, str] = {}
        self.href = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = (dict(attrs).get("href") or "").partition("#")[0]

    def handle_endtag(self, tag):
        if tag == "a":
            self.href = None

    def handle_data(self, data):
        if self.href and data.strip():
            self.found.setdefault(self.href, "")
            self.found[self.href] = (self.found[self.href] + " " + data.strip()).strip()[:200]


def book(path, chapter: int) -> dict:
    """{kind: 'document', blocks, chapters: [{title}], chapter, title}."""
    from .preview import Package, TooBig  # it builds on this module
    with Package(path) as package:
        rootfile = next(package.tree("META-INF/container.xml").iter("rootfile")).get("full-path", "")
        opf, base = package.tree(rootfile), posixpath.dirname(rootfile)
        where = lambda href: posixpath.normpath(posixpath.join(base, href.partition("#")[0])) if href else ""
        items = {i.get("id"): i for i in (opf.find("manifest") if opf.find("manifest") is not None else [])}
        order = [where(items[r.get("idref")].get("href")) for r in (opf.find("spine") if opf.find("spine") is not None else [])
                 if r.get("idref") in items and items[r.get("idref")].get("media-type") in XHTML][:CHAPTERS]
        if not order:
            raise TooBig
        titles: dict[str, str] = {}
        nav = next((where(i.get("href")) for i in items.values() if "nav" in (i.get("properties") or "").split()), None)
        if nav and nav in package.names:
            reader = _Titles()
            reader.feed(package.read(nav).decode("utf-8", "replace"))
            titles = {posixpath.normpath(posixpath.join(posixpath.dirname(nav), h)): t for h, t in reader.found.items()}
        ncx = next((where(i.get("href")) for i in items.values() if i.get("media-type") == "application/x-dtbncx+xml"), None)
        if not titles and ncx and ncx in package.names:
            for point in package.tree(ncx).iter("navPoint"):
                label, src = next(point.iter("text"), None), next(point.iter("content"), None)
                if label is not None and src is not None and label.text:
                    titles.setdefault(posixpath.normpath(posixpath.join(posixpath.dirname(ncx), src.get("src", "").partition("#")[0])), label.text.strip()[:200])
        at = min(max(chapter, 0), len(order) - 1)
        reader = _Reader()
        if order[at] in package.names:
            reader.feed(package.read(order[at]).decode("utf-8", "replace"))
            reader.flush()
        title = next((t.text for t in opf.iter("title") if t.text), "")
        return {"kind": "document", "blocks": reader.blocks, "cut": len(reader.blocks) >= BLOCKS, "title": title[:300], "chapter": at,
                "chapters": [{"title": titles.get(name) or f"Part {i + 1}"} for i, name in enumerate(order)]}
