"""What the page shows of a file: tables, documents, slides, code. Always data, never HTML, and always bounded.

A file is one of a message (/api/files/ID) or one inside the folder of a conversation (/api/rooms/ID/file).
"""
from __future__ import annotations

import base64
import codecs
import csv
import io
import json
import posixpath
import re
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree
from xml.parsers import expat

from ..system.redact import redact
from ..system.routes import Download, route
from .files import PICTURES, SECRET, dimensions, picture, refuse

ROWS = 500                      # in one page of a table
COLUMNS = 200
CELL = 2000                     # characters of one cell
TEXT = 2_000_000                # bytes of text that the page gets
LINES = 30_000
SCAN = 200_000_000              # bytes of a CSV file read to count its rows
PART = 100_000_000              # unpacked bytes of one part of an Office file
PACKAGE = 400_000_000           # and of all parts that are read
STRINGS = 30_000_000            # characters of the shared strings of a workbook
NOTEBOOK = 30_000_000
BLOCKS = 3000

LANGUAGES = {".py": "python", ".pyw": "python", ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".jsx": "javascript",
             ".ts": "typescript", ".tsx": "typescript", ".json": "json", ".jsonl": "json", ".sh": "bash", ".bash": "bash",
             ".zsh": "bash", ".sql": "sql", ".r": "r", ".rmd": "r", ".yaml": "yaml", ".yml": "yaml", ".html": "html", ".htm": "html",
             ".xml": "html", ".svg": "html", ".css": "css", ".diff": "diff", ".patch": "diff", ".mmd": "mermaid"}


class TooBig(ValueError):
    pass


# ---- text ------------------------------------------------------------------------------------------------------

def _encoding(head: bytes) -> str | None:
    """How to read the text, or None when it is not text."""
    for mark, name in ((codecs.BOM_UTF32_LE, "utf-32"), (codecs.BOM_UTF32_BE, "utf-32"), (codecs.BOM_UTF8, "utf-8-sig"),
                       (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16")):
        if head.startswith(mark):
            return name
    if b"\0" in head:
        return None
    try:
        codecs.getincrementaldecoder("utf-8")().decode(head)        # the last letter may be cut in half
        return "utf-8"
    except UnicodeDecodeError:
        return "cp1252"


def _read(path: Path, most: int = TEXT) -> tuple[str | None, bool]:
    with open(path, "rb") as file:
        data = file.read(most + 1)
    cut = len(data) > most
    encoding = _encoding(data[:65536])
    if not encoding:
        return None, cut
    return data[:most].decode(encoding, "replace").replace("\r\n", "\n").replace("\r", "\n"), cut


def _text(path: Path, suffix: str) -> dict:
    if suffix in (".json", ".ipynb") and path.stat().st_size <= TEXT:
        text, cut = _read(path)
        if text is not None and max(map(len, text.split("\n"))) > 200:      # one long line; else the line numbers stay
            try:
                text = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
            except (ValueError, RecursionError):
                pass
    else:
        text, cut = _read(path)
    if text is None:
        return {"kind": "none", "why": "This kind of file cannot be shown here."}
    lines = text.split("\n")
    if len(lines) > LINES:
        text, cut = "\n".join(lines[:LINES]), True
    if suffix in (".md", ".markdown"):
        return {"kind": "markdown", "text": text, "cut": cut}
    language = LANGUAGES.get(suffix, "")
    return {"kind": "code" if language else "text", "language": language, "text": text, "cut": cut}


# ---- tables ----------------------------------------------------------------------------------------------------

NUMBER = re.compile(r"\s*[-+]?(\d[\d,]*(\.\d*)?|\.\d+)([eE][-+]?\d+)?\s*%?\s*")
DATE = re.compile(r"\d{4}-\d\d-\d\d([ T]\d\d:\d\d(:\d\d(\.\d+)?)?)?|\d\d:\d\d(:\d\d)?")
MISSING = {"", "NA", "N/A", "NaN", "nan", "null", "-"}


def _types(rows: list[list], width: int) -> list[str]:
    out = []
    for n in range(width):
        values = [r[n] for r in rows if n < len(r) and isinstance(r[n], str) and r[n] not in MISSING]
        kind = next((name for name, rule in (("number", NUMBER), ("date", DATE)) if values and all(rule.fullmatch(v) for v in values)), "text")
        out.append(kind)
    return out


def _csv(path: Path, suffix: str, start: int) -> dict:
    with open(path, "rb") as file:
        head = file.read(65536)
    encoding = _encoding(head)
    if not encoding:
        return {"kind": "none", "why": "This file is named like a table, but it does not contain text."}
    sample = head.decode(encoding, "ignore")
    first = sample.split("\n", 1)[0]
    delimiter = "\t" if suffix in (".tsv", ".tab") else None
    if not delimiter:
        try:
            delimiter = csv.Sniffer().sniff(sample[:sample.rfind("\n") + 1 or None][:20000], ",;\t|").delimiter
        except csv.Error:
            delimiter = max(",;\t|", key=first.count) if any(c in first for c in ",;\t|") else ","
    csv.field_size_limit(10_000_000)
    header, rows, total, width, cut, counted = [], [], 0, 0, False, True
    with open(path, "rb") as raw:
        lines = io.TextIOWrapper(raw, encoding=encoding, errors="replace", newline="")
        try:
            for i, row in enumerate(csv.reader(lines, delimiter=delimiter)):
                if i == 0 or start < i <= start + ROWS:
                    width, cut = max(width, len(row)), cut or len(row) > COLUMNS
                    row = [cell[:CELL] for cell in row[:COLUMNS]]
                    if i:
                        rows.append(row)
                    else:
                        header = row
                total = i
                if i % 10000 == 0 and i > start + ROWS and raw.tell() > SCAN:
                    counted = False
                    break
        except csv.Error:
            return _text(path, ".txt")
    width = min(width, COLUMNS)
    header = header + [""] * (width - len(header))
    return {"kind": "table", "header": header, "rows": rows, "from": start, "total": total, "counted": counted, "columns_cut": cut,
            "types": _types(rows, width), "delimiter": delimiter}


# ---- Office files: a zip of XML, read without ever following what the XML asks for ------------------------------

class Package:
    def __init__(self, path: Path):
        self.zip = zipfile.ZipFile(path)
        self.left = PACKAGE
        if len(self.zip.infolist()) > 20000:
            raise TooBig
        self.names = set(self.zip.namelist())

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.zip.close()

    def read(self, name: str) -> bytes:
        size = self.zip.getinfo(name).file_size     # zipfile never gives more than this
        self.left -= size
        if size > PART or self.left < 0:
            raise TooBig
        return self.zip.read(name)

    def parse(self, name: str, start, end, data) -> None:
        def refused(*_):        # these formats have no DOCTYPE; one could name other files or grow without end
            raise ValueError("not an Office file")

        def short(key: str) -> str:
            space, _, local = key.rpartition("}")
            return f"r:{local}" if space.endswith("relationships") else local

        parser = expat.ParserCreate(namespace_separator="}")
        parser.buffer_text = True
        parser.StartDoctypeDeclHandler = refused
        parser.StartElementHandler = lambda tag, a: start(tag.rpartition("}")[2], {short(k): v for k, v in a.items()})
        parser.EndElementHandler = lambda tag: end(tag.rpartition("}")[2])
        parser.CharacterDataHandler = data
        parser.Parse(self.read(name), True)

    def tree(self, name: str):
        """The part as elements with short names."""
        builder = ElementTree.TreeBuilder()
        self.parse(name, builder.start, builder.end, builder.data)
        return builder.close()

    def rels(self, part: str) -> dict[str, tuple[str, str, bool]]:
        """id -> (target, kind, outside) of what a part refers to."""
        folder, _, name = part.rpartition("/")
        found = f"{folder}/_rels/{name}.rels"
        out = {}
        if found in self.names:
            for one in self.tree(found):
                target, outside = one.get("Target", ""), one.get("TargetMode") == "External"
                if not outside:
                    target = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))
                out[one.get("Id")] = (target, one.get("Type", "").rpartition("/")[2], outside)
        return out


def _column(ref: str) -> int:
    n = 0
    for letter in ref:
        if not "A" <= letter <= "Z":
            break
        n = n * 26 + ord(letter) - 64
    return n - 1


def _letters(n: int) -> str:
    out = ""
    n += 1
    while n:
        n, rest = divmod(n - 1, 26)
        out = chr(65 + rest) + out
    return out


DATE_FORMATS = {*range(14, 23), *range(27, 37), *range(45, 48), *range(50, 59)}


def _styles(package: Package) -> list[str]:
    """For each cell style: "date", "percent" or nothing."""
    if "xl/styles.xml" not in package.names:
        return []
    root = package.tree("xl/styles.xml")
    codes = {f.get("numFmtId"): f.get("formatCode", "") for f in root.iter("numFmt")}

    def kind(ident: str) -> str:
        code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", codes.get(ident, ""))
        if int(ident) in DATE_FORMATS or re.search(r"[ymdhs]", code, re.I) and "General" not in code:
            return "date"
        return "percent" if int(ident) in (9, 10) or "%" in code else ""

    styles = root.find("cellXfs")
    return [kind(x.get("numFmtId", "0")) for x in styles] if styles is not None else []


def _value(cell: dict, shared: list[str], styles: list[str], epoch: datetime) -> tuple[str, str]:
    """(what the cell shows, its type)."""
    kind, value = cell.get("t", "n"), cell.get("v")
    if kind == "inlineStr":
        return cell.get("is", ""), "text"
    if not value:           # a formula that no program has worked out yet is shown as written
        return (f"={cell['f']}", "text") if cell.get("f") else ("", "")
    if kind == "s":
        return (shared[int(value)] if value.isdigit() and int(value) < len(shared) else ""), "text"
    if kind == "b":
        return ("TRUE" if value == "1" else "FALSE"), "text"
    if kind != "n":
        return value, "date" if kind == "d" else "text"
    try:
        number, style = float(value), int(cell.get("s", 0))
        style = styles[style] if 0 <= style < len(styles) else ""
        if style == "date":
            at = epoch + timedelta(days=number, microseconds=500_000)       # rounds to the second
            if 0 <= number < 1:
                return at.strftime("%H:%M:%S"), "date"
            return at.strftime("%Y-%m-%d" if number == int(number) else "%Y-%m-%d %H:%M"), "date"
        if style == "percent":
            return f"{number * 100:.10g}%", "number"
        return f"{number:.15g}", "number"
    except (ValueError, OverflowError):
        return value, "text"


class _Sheet:
    """Reads one worksheet as it streams by and keeps the rows of one page."""

    def __init__(self, shared, styles, epoch, start):
        self.shared, self.styles, self.epoch, self.start = shared, styles, epoch, start
        self.first, self.rows, self.kinds, self.merges = {}, {}, {}, []
        self.last, self.row, self.at, self.width, self.cut = -1, -1, -1, 0, False
        self.cell, self.words, self.inside = None, [], None

    def open(self, tag, a):
        if tag == "row":
            self.row = int(a["r"]) - 1 if a.get("r", "").isdigit() else self.row + 1
            self.at = -1
        elif tag == "c":
            self.at = _column(a["r"]) if a.get("r") else self.at + 1
            self.cell = a
        elif tag in ("v", "f") or (tag == "t" and self.cell is not None):
            self.inside, self.words = tag, []
        elif tag == "mergeCell" and len(self.merges) < 20000:
            ends = [re.fullmatch(r"([A-Z]+)(\d+)", x) for x in a.get("ref", "").split(":")]
            if len(ends) == 2 and all(ends):
                self.merges.append(tuple((int(e[2]) - 1, _column(e[1])) for e in ends))

    def text(self, data):
        if self.inside:
            self.words.append(data)

    def close(self, tag):
        if tag == self.inside:
            key = "is" if tag == "t" else tag
            self.cell[key] = (self.cell.get(key, "") if tag == "t" else "") + "".join(self.words)
            self.inside = None
        elif tag == "c" and self.cell is not None:
            cell, self.cell = self.cell, None
            value, kind = _value(cell, self.shared, self.styles, self.epoch)
            if not value:
                return
            self.last = max(self.last, self.row)
            if self.at >= COLUMNS:
                self.cut = True
                return
            self.width = max(self.width, self.at + 1)
            if self.row == 0:
                self.first[self.at] = (value[:CELL], kind)
            if self.start <= self.row <= self.start + ROWS:     # one more, in case the first row is the header
                self.rows.setdefault(self.row, {})[self.at] = value[:CELL]
                self.kinds.setdefault(self.row, {})[self.at] = kind


def _xlsx(path: Path, sheet: int, start: int) -> dict:
    with Package(path) as package:
        book = package.tree("xl/workbook.xml")
        rels = package.rels("xl/workbook.xml")
        sheets = [(s.get("name", "Sheet"), rels.get(s.get("r:id"), ("", "", False))[0], s.get("state")) for s in book.iter("sheet")]
        sheets = [s for s in sheets if s[1] in package.names]
        if not sheets:
            return {"kind": "none", "why": "This workbook has no sheets that can be shown."}
        sheet = sheet if 0 <= sheet < len(sheets) else 0
        epoch = datetime(1904, 1, 1) if any(p.get("date1904") in ("1", "true") for p in book.iter("workbookPr")) else datetime(1899, 12, 30)
        shared: list[str] = []
        if "xl/sharedStrings.xml" in package.names:
            words, on, size = [], [False, False], [0]       # inside <t>, inside the reading of a word (rPh)

            def open_(tag, a):
                if tag == "si":
                    words.clear()
                on[0], on[1] = tag == "t", on[1] or tag == "rPh"

            def close(tag):
                on[0], on[1] = False, on[1] and tag != "rPh"
                if tag == "si":
                    shared.append("".join(words)[:CELL])
                    size[0] += len(shared[-1])
                    if size[0] > STRINGS:
                        raise TooBig

            package.parse("xl/sharedStrings.xml", open_, close, lambda d: words.append(d) if on[0] and not on[1] else None)
        # The first row is row 0 of the sheet; `start` counts the rows after a header.
        probe = _Sheet(shared, _styles(package), epoch, start)
        package.parse(sheets[sheet][1], probe.open, probe.close, probe.text)

    width, total = probe.width, probe.last + 1
    heads = len(probe.first) >= 2 and total > 1 and all(k == "text" for _, k in probe.first.values()) \
        and not any(a[0] == 0 for a, _ in probe.merges)
    skip = 1 if heads else 0
    header = [probe.first.get(n, ("", ""))[0] for n in range(width)] if heads else [_letters(n) for n in range(width)]
    begin, end = start + skip, min(total, start + skip + ROWS)
    rows = [[probe.rows.get(r, {}).get(n, "") for n in range(width)] for r in range(begin, end)]
    kinds = [{probe.kinds.get(r, {}).get(n) for r in range(begin, end)} - {None} for n in range(width)]
    spans = []
    for (top, left), (bottom, right) in probe.merges:
        high, low = max(top, begin), min(bottom, end - 1)
        if high <= low and left < width:
            r, c, down, across = high - begin, left, low - high + 1, min(right, width - 1) - left + 1
            if down > 1 or across > 1:
                if high != top:
                    rows[r][c] = probe.rows.get(top, {}).get(left, "")
                spans.append([r, c, down, across])
    return {"kind": "table", "sheets": [name + (" (hidden)" if state in ("hidden", "veryHidden") else "") for name, _, state in sheets], "sheet": sheet,
            "header": header, "letters": not heads, "rows": rows, "from": start, "first": begin + 1, "total": max(0, total - skip),
            "counted": True, "columns_cut": probe.cut, "types": [k.pop() if len(k) == 1 else "text" for k in kinds], "spans": spans}


# ---- Word and PowerPoint ---------------------------------------------------------------------------------------

def _on(node, tag: str) -> bool:
    found = node.find(tag) if node is not None else None
    return found is not None and found.get("val") not in ("0", "false", "none")


def _merge(runs: list[dict], run: dict) -> None:
    """Word cuts one sentence into many runs; neighbours that look alike become one."""
    if runs and {k: v for k, v in runs[-1].items() if k != "text"} == {k: v for k, v in run.items() if k != "text"}:
        runs[-1]["text"] += run["text"]
    elif run["text"]:
        runs.append(run)


def _picture_block(blip, rels, package: Package, box=None) -> dict | None:
    target = rels.get(blip.get("r:embed"), ("", "", True))
    if target[2] or target[0] not in package.names:
        return None
    block = {"t": "img", "part": target[0]}
    if box is not None:                         # the size in the document, in English metric units
        for key, attr in (("width", "cx"), ("height", "cy")):
            if box.get(attr, "").isdigit():
                block[key] = max(1, int(box.get(attr)) // 9525)
    return block


class _Word:
    def __init__(self, package: Package):
        self.package, self.rels, self.count, self.cut = package, package.rels("word/document.xml"), 0, False
        self.levels = {}                        # (list number, level) -> ordered
        if "word/numbering.xml" in package.names:
            root = package.tree("word/numbering.xml")
            shapes = {a.get("abstractNumId"): {lvl.get("ilvl"): lvl.find("numFmt") for lvl in a.findall("lvl")} for a in root.findall("abstractNum")}
            for one in root.findall("num"):
                ref = one.find("abstractNumId")
                for level, form in shapes.get(ref.get("val") if ref is not None else None, {}).items():
                    self.levels[one.get("numId"), level] = form is not None and form.get("val") not in ("bullet", "none")
        self.styles = {}
        if "word/styles.xml" in package.names:
            for style in package.tree("word/styles.xml").findall("style"):
                name = style.find("name")
                if name is not None:
                    self.styles[style.get("styleId")] = name.get("val", "")

    def runs(self, node, runs: list, pictures: list, href=None, depth=0):
        for child in node:
            if child.tag == "r":
                look = child.find("rPr")
                mark = {k: True for k, tag in (("b", "b"), ("i", "i")) if _on(look, tag)}
                if href:
                    mark["href"] = href
                for part in child:
                    words = part.text or "" if part.tag == "t" else {"tab": "\t", "br": "\n", "cr": "\n", "noBreakHyphen": "-"}.get(part.tag)
                    if words:
                        _merge(runs, {"text": words, **mark})
                    elif part.tag in ("drawing", "pict", "object", "AlternateContent"):
                        box = next(part.iter("extent"), None)
                        for blip in part.iter("blip"):
                            found = _picture_block(blip, self.rels, self.package, box)
                            if found:
                                pictures.append(found)
                                break
            elif child.tag == "hyperlink":
                target = self.rels.get(child.get("r:id"), ("", "", False))
                safe = target[0] if target[2] and re.match(r"(https?|mailto):", target[0], re.I) else None
                self.runs(child, runs, pictures, safe, depth + 1)
            elif child.tag in ("ins", "smartTag", "sdt", "sdtContent", "fldSimple") and depth < 20:
                self.runs(child, runs, pictures, href, depth + 1)

    def paragraph(self, node) -> list[dict]:
        runs, pictures = [], []
        self.runs(node, runs, pictures)
        look = node.find("pPr")
        style = look.find("pStyle") if look is not None else None
        name = self.styles.get(style.get("val"), style.get("val") or "") if style is not None else ""
        number = look.find("numPr") if look is not None else None
        out = []
        if runs:
            heading = re.match(r"(?i)heading ?(\d)", name)
            if heading or name.lower() in ("title", "subtitle"):
                level = int(heading[1]) if heading else 1 if name.lower() == "title" else 2
                out.append({"t": "h", "level": min(level, 4), "runs": runs})
            elif number is not None or name.lower().startswith("list "):
                ident = number.find("numId") if number is not None else None
                level = number.find("ilvl") if number is not None else None
                level = level.get("val", "0") if level is not None else "0"
                ordered = self.levels.get((ident.get("val"), level), False) if ident is not None else "number" in name.lower()
                out.append({"t": "li", "level": min(int(level) if level.isdigit() else 0, 5), "ordered": ordered, "runs": runs})
            else:
                out.append({"t": "p", "runs": runs})
        return out + pictures

    def table(self, node, depth: int) -> dict:
        rows, above = [], {}
        for tr in node.findall("tr"):
            row, column = [], 0
            for tc in tr.findall("tc"):
                look = tc.find("tcPr")
                wide = look.find("gridSpan") if look is not None else None
                across = int(wide.get("val")) if wide is not None and wide.get("val", "").isdigit() else 1
                down = look.find("vMerge") if look is not None else None
                if down is not None and down.get("val") != "restart" and column in above:
                    above[column]["rowspan"] = above[column].get("rowspan", 1) + 1
                else:
                    cell = {"blocks": self.blocks(tc, depth + 1), **({"colspan": min(across, 100)} if across > 1 else {})}
                    if down is not None:
                        above[column] = cell
                    else:
                        above.pop(column, None)
                    row.append(cell)
                column += across
            rows.append(row)
        return {"t": "table", "rows": rows}

    def blocks(self, node, depth=0) -> list[dict]:
        out = []
        for child in node:
            if self.count >= BLOCKS:
                self.cut = True
                break
            if child.tag == "p":
                found = self.paragraph(child)
            elif child.tag == "tbl" and depth < 4:
                found = [self.table(child, depth)]
            elif child.tag in ("sdt", "sdtContent", "customXml", "ins") and depth < 20:
                found = self.blocks(child, depth + 1)
                self.count -= len(found)
            else:
                continue
            self.count += len(found)
            out += found
        return out


def _docx(path: Path) -> dict:
    with Package(path) as package:
        word = _Word(package)
        body = package.tree("word/document.xml").find("body")
        blocks = word.blocks(body) if body is not None else []
    return {"kind": "document", "blocks": blocks, "cut": word.cut}


def _paragraphs(node) -> list[dict]:
    out = []
    for p in node.iter("p"):
        runs = []
        for child in p:
            words = "".join(t.text or "" for t in child.iter("t")) if child.tag in ("r", "fld") else "\n" if child.tag == "br" else ""
            look = child.find("rPr")
            mark = {k: True for k in ("b", "i") if look is not None and look.get(k) in ("1", "true")}
            _merge(runs, {"text": words, **mark})
        if runs:
            level = p.find("pPr")
            level = level.get("lvl", "0") if level is not None else "0"
            out.append({"t": "p", "level": min(int(level) if level.isdigit() else 0, 5), "runs": runs})
    return out


def _slide_table(node) -> dict:
    return {"t": "table", "rows": [[{"blocks": _paragraphs(tc), **({"colspan": int(tc.get("gridSpan"))} if tc.get("gridSpan", "").isdigit() else {}),
                                     **({"rowspan": int(tc.get("rowSpan"))} if tc.get("rowSpan", "").isdigit() else {})}
                                    for tc in tr.findall("tc") if tc.get("hMerge") != "1" and tc.get("vMerge") != "1"] for tr in node.findall("tr")]}


def _pptx(path: Path) -> dict:
    with Package(path) as package:
        rels = package.rels("ppt/presentation.xml")
        order = [rels.get(s.get("r:id"), ("", "", False))[0] for s in package.tree("ppt/presentation.xml").iter("sldId")]
        order = [name for name in order if name in package.names]
        slides = []
        for name in order[:300]:
            refs = package.rels(name)
            slide = {"title": "", "blocks": [], "notes": []}

            def walk(node, depth=0):
                for child in node:
                    if child.tag == "sp":
                        hold = next(child.iter("ph"), None)
                        words = _paragraphs(child)
                        if hold is not None and hold.get("type") in ("title", "ctrTitle") and not slide["title"]:
                            slide["title"] = " ".join(r["text"] for p in words for r in p["runs"])[:500]
                        elif hold is None or hold.get("type") not in ("sldNum", "dt", "ftr"):
                            slide["blocks"] += words
                    elif child.tag == "pic":
                        blip = next(child.iter("blip"), None)
                        found = blip is not None and _picture_block(blip, refs, package, next(child.iter("ext"), None))
                        if found:
                            slide["blocks"].append(found)
                    elif child.tag == "tbl":
                        slide["blocks"].append(_slide_table(child))
                    elif depth < 20:
                        walk(child, depth + 1)

            walk(package.tree(name))
            notes = next((t for t, kind, outside in refs.values() if kind == "notesSlide" and not outside and t in package.names), None)
            if notes:
                for shape in package.tree(notes).iter("sp"):
                    hold = next(shape.iter("ph"), None)
                    if hold is not None and hold.get("type") == "body":
                        slide["notes"] += _paragraphs(shape)
            slides.append(slide)
    return {"kind": "slides", "slides": slides, "cut": len(order) > 300}


# ---- notebooks -------------------------------------------------------------------------------------------------

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def _joined(value) -> str:
    return "".join(map(str, value)) if isinstance(value, list) else str(value or "")


def _notebook(path: Path) -> dict:
    if path.stat().st_size > NOTEBOOK:
        raise TooBig
    book = json.loads(path.read_bytes())
    language = str((book.get("metadata", {}).get("kernelspec") or {}).get("language") or "python").lower()
    blocks, left, cut = [], TEXT, False

    def add(kind, words, **more):
        nonlocal left, cut
        if len(words) > min(left, 100_000):
            words, cut = words[:min(left, 100_000)], True
        left -= len(words)
        if words:
            blocks.append({"t": kind, "text": words, **more})

    for i, cell in enumerate(book.get("cells", [])):
        if len(blocks) >= BLOCKS:
            cut = True
            break
        kind = cell.get("cell_type")
        if kind == "markdown":
            add("md", _joined(cell.get("source")))
            continue
        add("code", _joined(cell.get("source")), language=language if kind == "code" else "", count=cell.get("execution_count"))
        for j, out in enumerate(cell.get("outputs") or []):
            data = out.get("data") or {}
            if "text/latex" in data:
                add("math", _joined(data["text/latex"]))
            elif "image/svg+xml" in data:
                add("svg", _joined(data["image/svg+xml"]))
            elif "image/png" in data or "image/jpeg" in data:
                blocks.append({"t": "img", "part": f"{i}.{j}"})
            elif out.get("output_type") == "error":
                add("out", ANSI.sub("", "\n".join(out.get("traceback") or [])) or f"{out.get('ename')}: {out.get('evalue')}", bad=True)
            else:
                add("out", ANSI.sub("", _joined(out.get("text") or data.get("text/plain"))))
    return {"kind": "document", "blocks": blocks, "cut": cut}


# ---- one file --------------------------------------------------------------------------------------------------

def _head(path: Path, most: int = 65536) -> bytes:
    with open(path, "rb") as file:
        return file.read(most)


def view(path: Path, name: str, args: dict) -> dict:
    """What the page needs to show the file."""
    def number(key):
        value = str(args.get(key) or "0")
        return int(value) if value.isdigit() and len(value) < 10 else 0

    suffix, size, head = Path(name).suffix.lower(), path.stat().st_size, _head(path)
    kind = picture(head)
    try:
        if kind:
            width, height = dimensions(kind, head)
            found = {"kind": "image", "width": width, "height": height}
        elif head.startswith(b"%PDF-"):
            found = {"kind": "pdf"}
        elif not size:
            found = {"kind": "text", "language": "", "text": "", "cut": False}
        elif suffix in (".csv", ".tsv", ".tab"):
            found = _csv(path, suffix, number("from"))
        elif suffix in (".xlsx", ".xlsm"):
            found = _xlsx(path, number("sheet"), number("from"))
        elif suffix == ".docx":
            found = _docx(path)
        elif suffix == ".pptx":
            found = _pptx(path)
        elif suffix == ".ipynb":
            try:
                found = _notebook(path)
            except (ValueError, AttributeError, TypeError, RecursionError) as error:
                if isinstance(error, TooBig):
                    raise
                found = _text(path, suffix)
        else:
            found = _text(path, suffix)
    except TooBig:
        found = {"kind": "none", "why": "This file is too large to show here. Download it to open it."}
    except (KeyError, IndexError, ValueError, TypeError, AttributeError, RecursionError, RuntimeError, NotImplementedError, EOFError,
            zipfile.BadZipFile, expat.ExpatError, ElementTree.ParseError):
        found = {"kind": "none", "why": "This file is damaged or protected, so it cannot be shown here. Download it to open it."}
    return {"name": name, "size": size, **found}


def part(path: Path, name: str, wanted: str) -> Download | tuple[bytes, str]:
    """A picture inside a document or a notebook. Only what really is a picture is given out."""
    data = None
    try:
        if Path(name).suffix.lower() == ".ipynb":
            cell, _, output = wanted.partition(".")
            if path.stat().st_size <= NOTEBOOK and cell.isdigit() and output.isdigit():
                found = json.loads(path.read_bytes())["cells"][int(cell)]["outputs"][int(output)]["data"]
                data = base64.b64decode(_joined(found.get("image/png") or found.get("image/jpeg")))
        elif re.fullmatch(r"(word|ppt|xl)/.+", wanted):
            with Package(path) as package:
                data = package.read(wanted)
    except (OSError, KeyError, IndexError, ValueError, TypeError, AttributeError, RuntimeError, zipfile.BadZipFile):
        data = None
    kind = data and picture(data)
    if not kind:
        raise refuse("not_found", "This picture cannot be shown.", 404)
    return data, kind


# ---- routes ----------------------------------------------------------------------------------------------------

def inside(folder: str, target: str) -> Path:
    """A file in the folder of a conversation. Not hidden, not secret, and not reached through a link that leads out."""
    hidden = refuse("not_shown", "This file is not shown here: it is hidden, may hold passwords or keys, or lies outside the folder of "
                    "this conversation.", 403)
    if not target or "\0" in target or len(target) > 4000:
        raise hidden
    base = Path(folder).resolve()
    asked = Path(target)
    try:
        path = (asked if asked.is_absolute() else base / asked).resolve()
        if not asked.is_absolute() and not path.exists():
            path = _only(base, asked.as_posix()) or path
        if not path.is_relative_to(base):
            raise hidden
        names = [*path.relative_to(base).parts, *([] if asked.is_absolute() else (p for p in asked.parts if p != ".."))]
        if any(n.startswith(".") or SECRET.match(n) for n in names):
            raise hidden
        if not path.is_file():
            raise refuse("not_found", f"There is no file {target} in the folder of this conversation.", 404)
    except (OSError, RuntimeError):
        raise refuse("not_found", "This file cannot be read.", 404) from None
    return path


def _only(base: Path, name: str) -> Path | None:
    """An answer often names `price.py` for src/price.py: that file, when the folder has exactly one such."""
    from ..engine.core import _files
    found = [f for f in _files(str(base), 20_000) if f == name or f.endswith(f"/{name}")]
    return (base / found[0]).resolve() if len(found) == 1 else None


def _holds_secret(path: Path) -> bool:
    with open(path, "rb") as file:
        head = file.read(65536)
        encoding = _encoding(head)
        if not encoding or head.startswith((b"%PDF-", b"PK\x03\x04")) or picture(head):
            return False
        text = (head + file.read(20_000_000)).decode(encoding, "replace")
    return redact(text) != text


def _clean(value):
    """Remove what looks like a password or key from every string of an answer."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return {k: _clean(v) for k, v in value.items()} if isinstance(value, dict) else value


class Bytes:
    """A picture that is in memory, in the shape the server sends as a file."""

    def __init__(self, data: bytes, kind: str):
        self.data, self.kind = data, kind


@route("GET", r"/api/files/(f-[0-9a-f]+)/preview", "owner", "web")
def _preview(call, ident):
    row = call.core.db.one("SELECT * FROM files WHERE id=?", ident)
    if row and row["room"]:
        call.core._room(call.p, row["room"])
    path = row and call.core.files.path(row)
    if not path or not path.is_file():
        raise refuse("not_found", "This file is not here any more.", 404)
    name = row["name"].partition("-")[2] if row["source"] != "person" else row["name"]
    if call.args.get("part"):
        return Bytes(*part(path, name, call.args["part"]))
    return view(path, name, call.args)


@route("GET", r"/api/rooms/([^/]+)/file", "owner", "web")
def _room_file(call, ident):
    room = call.core._room(call.p, ident)
    target = str(call.args.get("path") or "")
    path = inside(room["cwd"], target)
    relative = path.relative_to(Path(room["cwd"]).resolve()).as_posix()
    if "preview" in call.args:
        if call.args.get("part"):
            return Bytes(*part(path, path.name, call.args["part"]))
        found = view(path, path.name, call.args)
        clean = _clean(found)
        return {**clean, "path": relative, "masked": clean != found, "held": _holds_secret(path)}
    if _holds_secret(path):
        raise refuse("not_shown", "This file seems to hold a password or a key, so it is not sent to the page. Open it in its folder "
                     "on your computer.", 403)
    head = _head(path, 16)
    kind = picture(head) or ("application/pdf" if head.startswith(b"%PDF-") else "application/octet-stream")
    shown = "download" not in call.args and kind != "application/octet-stream"
    return Download(path, kind, path.name, inline=shown, framed=shown and kind == "application/pdf")
