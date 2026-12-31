"""Search in the files of a folder: the words or a pattern, whole words or any, capitals or not, only some files. A hit opens at its line.

ripgrep does it where this computer has it, else a reader of the files that git lists, with its own limits. Either way: only the folder of the
conversation, files that git ignores and key files are not read, hidden files are (never `.git`), a link is not followed, no more than
500 hits and no more than 12 seconds, and a line that holds a password or key is shown with it hidden. The text that is looked for goes to
ripgrep on its standard input, not into its command line.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import signal
import subprocess
import time
from contextlib import suppress
from pathlib import Path

from ..system.callers import refuse
from ..system.redact import redact
from ..system.routes import route
from . import records
from .files import SECRET
from .listing import _all
from .search import AROUND, LINE
from .tree import _dir, _folder, _rel

MOST = 500                  # hits
EACH = 50                   # hits in one file
SECONDS = 12
BIG = 2_000_000             # bytes of a file that is read
WIDE = 2_000                # characters of a line that are looked at
FILES = 100_000
GLOBS = 8
NESTED = re.compile(r"\((?:[^()\\]|\\.)*[+*](?:[^()\\]|\\.)*\)[+*{]")      # a group that repeats a repeat can take forever in re
KEYS = ("!.env*", "!.netrc", "!.npmrc", "!.pypirc", "!id_rsa*", "!id_dsa*", "!id_ecdsa*", "!id_ed25519*", "!*.pem", "!*.key", "!*.p12", "!*.pfx", "!*.keychain-db",
        "!*.kdb", "!*.kdbx", "!*.ppk", "!*.jks", "!*.keystore", "!*.gpg", "!*.ovpn", "!*.mobileprovision", "!credential*", "!secret*", "!client_secret*",
        "!service-account*.json", "!service_account*.json", "!password*", "!passwd*")      # said to ripgrep as well, so that it does not even read them


def _readable(name: str) -> bool:
    """Not a key by its name, nor in `.git`, nor in a folder that programs fill."""
    parts = name.split("/")
    return not (any(p.lower() == ".git" or SECRET.match(p) or records.PROGRAMS.match(p) or p == "__pycache__" for p in parts) or records.KEYS.match(parts[-1]))


def _globs(text) -> list[str]:
    found = [g.strip() for g in re.split(r"[,\n]", str(text or "")) if g.strip()]
    if len(found) > GLOBS or any(len(g) > 200 or "\0" in g or g.startswith("/") or ".." in g for g in found):
        raise refuse("invalid", f"Name up to {GLOBS} file patterns, such as *.py, src/** or !*.min.js.")
    return found


def _pieces(text: str, start: int, end: int) -> list[list]:
    """The line as [text, is a hit] pieces, cut around the hit."""
    text = text.rstrip("\r\n")
    if redact(text) != text:
        return [[redact(text)[:LINE], False]]
    first = max(0, start - AROUND)
    last = min(len(text), max(end, first + LINE))
    return [p for p in ([["… ", False]] if first else []) + [[text[first:start], False], [text[start:end], True], [text[end:last], False]] +
            ([[" …", False]] if last < len(text) else []) if p[0]]


def _rg(base: Path, where: str, words: str, regex: bool, word: bool, case: bool, include: list[str], exclude: list[str]) -> dict:
    cmd = [shutil.which("rg"), "--json", "--no-config", "--no-ignore-parent", "--no-ignore-global", "--hidden", "--max-count", str(EACH),
           "--max-filesize", str(BIG), "--max-columns", str(WIDE), "--no-messages", "--file", "-", "--glob", "!.git", "--glob", "!node_modules",
           *("--case-sensitive" if case else "--ignore-case",), *(["--word-regexp"] if word else []), *([] if regex else ["--fixed-strings"])]
    for pattern in (*include, *(f"!{e}" for e in exclude), *KEYS):          # the last one wins
        cmd += ["--glob", pattern]
    cmd += ["--", where or "."]
    proc = subprocess.Popen(cmd, cwd=base, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
    proc.stdin.write(words.encode())
    proc.stdin.close()
    files: dict[str, list] = {}
    hits, end, cut = 0, time.monotonic() + SECONDS, None
    try:
        for line in proc.stdout:
            if time.monotonic() > end:
                cut = "time"
                break
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if item.get("type") != "match":
                continue
            data = item["data"]
            name = data["path"].get("text", "").removeprefix("./")
            text = data["lines"].get("text")
            if text is None or not _readable(name):
                continue
            for m in data.get("submatches", [])[:1]:
                before = len(text.encode()[:m["start"]].decode(errors="ignore"))
                inner = len(text.encode()[m["start"]:m["end"]].decode(errors="ignore"))
                files.setdefault(name, []).append({"line": data["line_number"], "text": _pieces(text, before, before + inner)})
                hits += 1
            if hits >= MOST:
                cut = "hits"
                break
    finally:
        stopped = proc.poll() is None
        if stopped:
            with suppress(OSError):
                os.killpg(proc.pid, signal.SIGKILL)         # it reads files only, and it began a group of its own
        proc.wait()
    return None if proc.returncode not in (0, 1) and not stopped and not hits else {"files": files, "cut": cut, "engine": "ripgrep"}      # None: it could not run


def _python(base: Path, where: str, words: str, regex: bool, word: bool, case: bool, include: list[str], exclude: list[str]) -> dict:
    flags = 0 if case else re.IGNORECASE
    source = words if regex else re.escape(words)
    if regex and NESTED.search(words):
        raise refuse("bad_pattern", "This pattern could take too long to search with. Write it without a repeat inside a repeat.", 400)
    try:
        found = re.compile(rf"\b(?:{source})\b" if word else source, flags | re.MULTILINE)
    except re.error as error:
        raise refuse("bad_pattern", f"This is not a pattern: {error}.", 400) from None
    keep = [g for g in include if not g.startswith("!")]
    leave = [*exclude, *(g[1:] for g in include if g.startswith("!"))]
    wanted = lambda name: (not keep or any(fnmatch.fnmatch(name, g) or fnmatch.fnmatch(name.rpartition("/")[2], g) or (g.endswith("/**") and name.startswith(g[:-2])) for g in keep)) and \
        not any(fnmatch.fnmatch(name, g) or fnmatch.fnmatch(name.rpartition("/")[2], g) or (g.endswith("/**") and name.startswith(g[:-2])) for g in leave)
    files: dict[str, list] = {}
    hits, end, cut, lead = 0, time.monotonic() + SECONDS, None, where + "/" if where else ""
    names = _all(str(base), hidden=True)
    for name in names:
        if (lead and not name.startswith(lead)) or not _readable(name) or not wanted(name):
            continue
        if time.monotonic() > end:
            cut = "time"
            break
        path = base / name
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > BIG:
                continue
            with open(path, "rb") as file:
                data = file.read(BIG)
        except OSError:
            continue
        if b"\0" in data[:8192]:
            continue
        mine = []
        for number, line in enumerate(data.decode("utf-8", "replace").split("\n"), 1):
            m = found.search(line[:WIDE])
            if m:
                mine.append({"line": number, "text": _pieces(line, m.start(), m.end())})
                if len(mine) >= EACH:
                    break
        if mine:
            files[name] = mine
            hits += len(mine)
            if hits >= MOST:
                cut = "hits"
                break
    return {"files": files, "cut": cut, "engine": "python"}


def look(base: Path, args: dict) -> dict:
    words = str(args.get("q") or "")
    if not words.strip():
        raise refuse("invalid", "Type what to look for.")
    if len(words) > 500 or "\0" in words:
        raise refuse("too_long", "Search text may have up to 500 characters.")
    where = _rel(args.get("in"))
    _dir(base, where)
    flags = [args.get(k) in (True, "1", 1) for k in ("regex", "word", "case")]
    include, exclude = _globs(args.get("include")), _globs(args.get("exclude"))
    begun, found = time.monotonic(), None
    if shutil.which("rg"):
        if flags[0]:
            try:
                re.compile(words)       # ripgrep says it in its own way; this is a pattern that is wrong in both
            except re.error as error:
                raise refuse("bad_pattern", f"This is not a pattern: {error}.", 400) from None
        found = _rg(base, where, words, *flags, include, exclude)
    found = found or _python(base, where, words, *flags, include, exclude)
    rows = [{"path": name, "hits": hits} for name, hits in sorted(found["files"].items())]
    return {"files": rows, "hits": sum(len(r["hits"]) for r in rows), "cut": found["cut"], "engine": found["engine"], "took": round(time.monotonic() - begun, 2)}


@route("GET", r"/api/rooms/([^/]+)/grep", "owner", "web")
def _grep(call, ident):
    _, base = _folder(call, ident)
    return look(base, call.args)
