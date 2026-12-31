"""Names of files: those that a message can point to with @, and everything that the conversations of a project brought or made.
Nothing hidden, nothing that looks like a key, and nothing that a link leads out of the folder."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from ..system.callers import Refused, shown_name
from ..system.routes import route
from . import folders, records
from .files import SECRET
from .preview import inside
from .search import fold
from .tree import _folder, _status

SHOWN = 12
MOST = 200
LOOKED = 100_000                # names that are looked at in one folder
WALK_S = 2                      # and for how long, where git does not know them
FRESH_S = 5                     # a list that is not older serves the next letter too

_kept: dict[str, tuple[float, list[str]]] = {}
_lock = threading.Lock()


def _open(name: str, hidden: bool = False) -> bool:
    """Neither hidden nor secret by its name, nor in a folder that programs fill. With `hidden`, hidden ones are fine, except `.git`."""
    parts = name.split("/")
    return not (any((p.lower() == ".git" if hidden else p.startswith(".")) or SECRET.match(p) or records.PROGRAMS.match(p) or p == "__pycache__" for p in parts)
                or records.KEYS.match(parts[-1]))


def _walked(folder: str, hidden: bool = False) -> list[str]:
    out, end = [], time.monotonic() + WALK_S
    for at, inner, files in os.walk(folder):
        inner[:] = sorted(f for f in inner if _open(f, hidden))
        out += [os.path.relpath(os.path.join(at, f), folder) for f in files]
        if len(out) > LOOKED or time.monotonic() > end:
            break
    return out


def _all(folder: str, hidden: bool = False) -> list[str]:
    key = f"{folder}\0{hidden}"
    with _lock:                     # one letter after another asks for the same
        at, found = _kept.get(key, (0.0, []))
        if time.monotonic() - at > FRESH_S or not at:
            listed = folders._git(folder, "ls-files", "-co", "--exclude-standard", "-z")
            names = _walked(folder, hidden) if listed is None else [n for n in listed.split("\0") if n]
            found = [n for n in dict.fromkeys(names) if _open(n, hidden)][:LOOKED]
            if len(_kept) > 4:
                _kept.clear()
            _kept[key] = time.monotonic(), found
        return found


def _worth(name: str, asked: str, parts: list[str]) -> tuple | None:
    """How well a name fits: the file's own name first, then its path, then the letters in their order. None: not at all."""
    path = fold(name)
    own, depth = path.rpartition("/")[2], name.count("/")
    if not all(p in path for p in parts):
        letters = iter(path)
        return (6, len(name), depth, name) if len(asked) > 2 and all(c in letters for c in "".join(parts)) else None
    begins = re.search(rf"(^|[\W_]){re.escape(asked)}", own)
    kind = 0 if asked in (own, own.partition(".")[0]) else 1 if own.startswith(asked) else 2 if begins else 3 if asked in own else 4 if asked in path else 5
    return kind, depth, len(name), name


def named(folder: str, query: str) -> list[str]:
    """The files of a folder that fit what is typed, the best first."""
    asked = fold(query.strip())[:200]
    parts = asked.split()
    fits = sorted(filter(None, (_worth(n, asked, parts) for n in _all(folder)))) if parts else sorted((n.count("/"), n.lower(), n) for n in _all(folder))
    out = []
    for *_, name in fits:
        try:                        # git also lists what was just deleted, and links
            inside(folder, os.path.join(folder, name))
        except Refused:
            continue
        out.append(name)
        if len(out) == SHOWN:
            break
    return out


# ---- Quick Open: every file of the folder ----------------------------------------------------------------------

QUICK = 30


def _line(query: str) -> tuple[str, int | None]:
    """`name:12` and `name:12:3` open at a line."""
    found = re.fullmatch(r"(.+?):(\d{1,7})(?::\d{1,7})?", query.strip())
    return (found[1], int(found[2])) if found else (query.strip(), None)


def quick(folder: str, query: str, recent: list[str]) -> list[dict]:
    """The files that fit what is typed, hidden ones included (never `.git`, never a key), the best first; files that were opened lately win
    among those that fit equally well. Nothing typed: the files opened lately, then those with changes."""
    text, line = _line(query)
    asked = fold(text)[:200]
    parts = [p for p in re.split(r"[\s/]+", asked) if p]
    names = _all(folder, hidden=True)
    rank = {n: i for i, n in enumerate(recent)}
    if parts:
        fits = sorted((w[0], 0 if n in rank else 1, rank.get(n, 0), *w[1:], n) for n in names if (w := _worth(n, asked, parts)))
        order = [f[-1] for f in fits]
    else:
        known = set(names)
        changed = [n for n, code in _status(Path(folder))["codes"].items() if code != "ignored" and not n.endswith("/") and n in known and n not in rank]
        order = [*(n for n in recent if n in known), *sorted(changed)]
    out = []
    for name in order:
        try:
            inside(folder, os.path.join(folder, name), listed=True)
        except Refused:
            continue
        out.append({"path": name, "name": name.rpartition("/")[2], "folder": name.rpartition("/")[0], **({"line": line} if line else {}),
                    **({"why": "recent" if name in rank else "changed"} if not parts else {})})
        if len(out) == QUICK:
            break
    return out


# ---- the files of a project ------------------------------------------------------------------------------------

def _put(by: dict, key, entry: dict) -> None:
    if key not in by or by[key]["at"] < entry["at"]:
        by[key] = entry


def of_project(core, name: str, query: str = "") -> dict:
    """What was sent, shown or written in the conversations of a project, each file once as it was last, the newest first."""
    db = core.db
    rooms = {r["id"]: r for r in db.all("SELECT * FROM rooms WHERE project=?", name)}
    called = {i: rooms.get(r["parent_room"] or "", r)["name"] for i, r in rooms.items()}
    ids = json.dumps(list(rooms))
    written: dict[str, dict] = {}
    # What the states of the folder say; and what the members' own tools reported, for a folder of which none are kept.
    rows = db.all("SELECT room, seat, ended AS at, files, folder FROM edits WHERE files IS NOT NULL AND ended IS NOT NULL AND room IN (SELECT value FROM json_each(?)) ORDER BY id DESC", ids)
    told = [(r["room"], r["seat"], r["at"], r["folder"], n) for r in rows for n, kind in json.loads(r["files"]).items() if kind != "deleted"]
    known = {r["room"] for r in rows}
    told += [(s["room"], s["seat"], s["ended"] or s["started"], rooms[s["room"]]["cwd"], s["title"]) for s in db.all(
        "SELECT room, seat, title, started, ended FROM steps WHERE kind='edit' AND state='done' AND room IN (SELECT value FROM json_each(?)) ORDER BY id DESC", ids)
        if s["room"] not in known and not s["title"].startswith(("/", "~"))]
    for room, seat, at, folder, file in sorted(told, key=lambda t: -t[2]):
        if file in written or not _open(file):
            continue
        cwd = os.path.realpath(rooms[room]["cwd"])
        try:                        # in a separate copy that is gone, or deleted since: an older one may still be there
            path = inside(cwd, os.path.join(os.path.realpath(folder), file))
            size = path.stat().st_size
        except (Refused, OSError):
            continue
        written[file] = {"room": room, "path": path.relative_to(cwd).as_posix(), "name": path.name, "size": size, "at": at,
                         "by": "you" if seat == "human" else shown_name(seat) if seat else None, "conversation": called[room]}
    sent: dict[tuple, dict] = {}
    here = {(called[f["room"]], f["name"]) for f in written.values()}
    for f in db.all("SELECT f.*, t.seat FROM files f LEFT JOIN turns t ON t.id=f.turn WHERE f.room IN (SELECT value FROM json_each(?))", ids):
        if f["turn"] and not f["seat"]:                # that turn was set aside when the person went back
            continue
        plain = f["name"].partition("-")[2] if f["source"] != "person" else f["name"]
        if f["source"] != "person" and (called[f["room"]], plain) in here:      # a copy of a file that is in the list itself
            continue
        _put(sent, (plain, f["hash"]), {"id": f["id"], "room": f["room"], "name": plain, "kind": f["kind"], "size": f["size"], "at": f["at"],
                                        "by": "you" if f["source"] == "person" else shown_name(f["seat"]), "conversation": called[f["room"]]})
    parts = fold(query).split()
    out = [f for f in [*written.values(), *sent.values()] if all(p in fold(f"{f.get('path') or f['name']} {f['conversation']}") for p in parts)]
    out.sort(key=lambda f: (-f["at"], f["name"]))
    return {"files": out[:MOST], "more": len(out) > MOST}


@route("GET", r"/api/rooms/([^/]+)/file-names", "owner", "web")
def _names(call, ident):
    room = call.core._room(call.p, ident)
    if room["cwd"] == call.core.work._own_folder() or not Path(room["cwd"]).is_dir():      # talk without a project
        return {"files": []}
    return {"files": named(os.path.realpath(room["cwd"]), str(call.args.get("q") or ""))}


@route("GET", r"/api/rooms/([^/]+)/quick", "owner", "web")
def _quick(call, ident):
    _, base = _folder(call, ident)
    try:
        recent = json.loads(str(call.args.get("recent") or "[]"))
    except ValueError:
        recent = []
    recent = [r for r in recent[:30] if isinstance(r, str)] if isinstance(recent, list) else []
    return {"files": quick(str(base), str(call.args.get("q") or ""), recent)}


@route("GET", r"/api/projects/([^/]+)/file-names", "owner", "web")
def _names_before(call, name):
    return {"files": named(call.core._folder(call.p, None, name)[0], str(call.args.get("q") or ""))}


@route("GET", r"/api/projects/([^/]+)/files", "owner", "web")
def _of_project(call, name):
    call.core._folder(call.p, None, name)
    return of_project(call.core, name, str(call.args.get("q") or ""))
