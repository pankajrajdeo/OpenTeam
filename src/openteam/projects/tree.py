"""The whole folder of a conversation as a tree: what is in it, what git says of each file, and the changes that the person makes by hand
(new file or folder, rename, move, copy in, delete). Only the page on this computer changes anything.

Hidden files are listed, `.git` never. A file that git ignores and a file that looks like a key are listed and marked; the content of
neither is read here, and a key file is opened only when the person asks for it (`preview.inside`). A link is listed, never followed.
A change by hand is one row of `edits` (states.py), like one in the editor, so it stands in Changes and can be undone as far as a copy is kept.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import threading
import time
from pathlib import Path

from ..system.callers import refuse
from ..system.routes import route
from . import folders, records, states
from .files import SECRET
from .states import HAND

PAGE = 300                      # rows that one answer holds
LISTED = 50_000                 # names of one folder that are read
JOINED = 6                      # folders with one folder in them that make one row
STATUS_S = 4                    # how long what git said is kept; a slow repository waits longer
COUNTED = 20_000                # files that are counted before a deletion
NAME = 255
BAD_NAME = re.compile(r"[\x00-\x1f\x7f/\\]")
WORDS = {"M": "modified", "A": "added", "D": "deleted", "U": "conflict", "?": "untracked", "!": "ignored"}

_kept: dict[str, tuple[float, float, dict]] = {}
_lock = threading.Lock()


# ---- where ------------------------------------------------------------------------------------------------------

def _folder(call, ident: str) -> tuple[dict, Path]:
    room = call.core._room(call.p, ident)
    base = Path(room["cwd"])
    if room["cwd"] == call.core.work._own_folder() or not base.is_dir():          # talk without a project
        raise refuse("no_folder", "This conversation has no project folder.", 404)
    return room, base.resolve()


def _rel(text) -> str:
    """A path inside the folder, written with /, and checked for what it names, not for what exists."""
    text = str(text or "").strip("/")
    if "\0" in text or len(text) > 4000:
        raise refuse("invalid", "This is not a path in the folder.")
    parts = [p for p in text.split("/") if p not in ("", ".")]
    if ".." in parts or any(p.lower() == ".git" for p in parts):
        raise refuse("not_shown", "This place is not shown here.", 403)
    return "/".join(parts)


def _name(text) -> str:
    name = str(text or "").strip()
    if not name or name in (".", "..") or name.lower() == ".git" or BAD_NAME.search(name) or len(name.encode()) > NAME:
        raise refuse("bad_name", "A name has up to 255 characters and none of / or \\. Choose another one.")
    return name


def _dir(base: Path, rel: str) -> Path:
    """The folder `rel`, when it is one inside `base`, and not reached through a link."""
    path = base.joinpath(*rel.split("/")) if rel else base
    try:
        if not path.resolve().is_relative_to(base) or not path.is_dir():
            raise refuse("not_found", f"There is no folder {rel or 'here'}.", 404)
    except (OSError, RuntimeError):
        raise refuse("not_found", "This folder cannot be read.", 404) from None
    return path


def _fds(base: Path, parts: list[str]) -> list[int]:
    """The folder of `parts`, opened one step at a time without following a link: one that is put there meanwhile cannot lead out."""
    held = [os.open(base, os.O_RDONLY | os.O_DIRECTORY)]
    try:
        for part in parts:
            held.append(os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=held[-1]))
    except OSError:
        for one in held:
            os.close(one)
        raise refuse("not_found", "This folder is not there any more.", 404) from None
    return held


def _is_there(name: str, fd: int) -> bool:
    try:
        os.stat(name, dir_fd=fd, follow_symlinks=False)
        return True
    except OSError:
        return False


# ---- what git says ----------------------------------------------------------------------------------------------

def _code(xy: str) -> str:
    if "U" in xy or xy in ("AA", "DD"):
        return "conflict"
    return WORDS["?"] if xy == "??" else WORDS["!"] if xy == "!!" else "added" if "A" in xy else "deleted" if "D" in xy else "modified"


def _status(base: Path) -> dict:
    """{git, codes: {path: code}, sigs: {folder: mark}, dirs: folders with a change} for the paths below `base`. An untracked or ignored folder
    is one entry ending in /."""
    key = str(base)
    with _lock:
        at, took, found = _kept.get(key, (0.0, 0.0, {}))
        if found and time.monotonic() - at < max(STATUS_S, 4 * took):
            return found
        begun = time.monotonic()
        done = folders.git(key, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=normal", "--ignored=traditional", "--", ".", timeout=12)
        top = folders.git(key, "rev-parse", "--show-toplevel").stdout.strip() if done.returncode == 0 else ""
        codes: dict[str, str] = {}
        if top:
            step = os.path.relpath(key, os.path.realpath(top))
            lead = "" if step == "." else step + "/"
            for line in filter(None, done.stdout.split("\0")):
                path = line[3:]
                if path.startswith(lead):
                    codes[path[len(lead):]] = _code(line[:2])
        sigs: dict[str, set] = {}
        dirs: set[str] = set()
        for path, code in codes.items():
            parts = path.rstrip("/").split("/")
            sigs.setdefault("/".join(parts[:-1]), set()).add((parts[-1], code))
            if code != "ignored":
                for i in range(1, len(parts)):
                    dirs.add("/".join(parts[:i]))
                    sigs.setdefault("/".join(parts[:i - 1]), set()).add((parts[i - 1], "has changes"))
        found = {"git": bool(top), "codes": codes, "dirs": dirs, "sigs": {d: hashlib.sha1(repr(sorted(s)).encode()).hexdigest()[:10] for d, s in sigs.items()}}
        _kept[key] = (time.monotonic(), time.monotonic() - begun, found)
        if len(_kept) > 20:
            _kept.pop(next(iter(_kept)))
        return found


def _says(found: dict, path: str, kind: str) -> str | None:
    """What git says of this path: its own entry, or that of a folder above it that is untracked or ignored as a whole."""
    codes = found["codes"]
    own = codes.get(path + "/" if kind == "dir" else path)
    if own:
        return own
    parts = path.split("/")
    for i in range(len(parts) - 1, 0, -1):
        above = codes.get("/".join(parts[:i]) + "/")
        if above:
            return above
    return "has changes" if kind == "dir" and path in found["dirs"] else None


# ---- the listing ------------------------------------------------------------------------------------------------

def _natural(name: str):
    """Names in the order a person counts: file2 before file10, capitals and accents not first."""
    return [(0, int(t), "") if t.isdigit() else (1, 0, t) for t in re.split(r"(\d+)", name.casefold()) if t], name


def _marks(name: str) -> list[str]:
    return [*(["key"] if SECRET.match(name) or records.KEYS.match(name) else []), *(["hidden"] if name.startswith(".") else []),
            *(["made"] if records.PROGRAMS.match(name) else [])]


def _chain(path: Path) -> list[str]:
    """The names of the folders below this one that each hold nothing but one folder."""
    out = []
    for _ in range(JOINED):
        try:
            with os.scandir(path) as entries:
                inner = [e for e in (next(entries, None), next(entries, None)) if e]
            if len(inner) != 1 or inner[0].name.lower() == ".git" or not inner[0].is_dir(follow_symlinks=False):
                break
        except OSError:
            break
        out.append(inner[0].name)
        path = path / inner[0].name
    return out


def listing(base: Path, rel: str, start: int = 0) -> dict:
    here = _dir(base, rel)
    found = _status(base)
    rows, cut = [], False
    try:
        with os.scandir(here) as entries:
            for entry in entries:
                if entry.name.lower() == ".git":
                    continue
                if len(rows) >= LISTED:
                    cut = True
                    break
                rows.append(entry)
    except OSError as error:
        raise refuse("not_found", f"This folder cannot be read: {error.strerror or error}.", 409) from None
    kinds = {}
    for entry in rows:
        try:
            kinds[entry.name] = "link" if entry.is_symlink() else "dir" if entry.is_dir(follow_symlinks=False) else "file"
        except OSError:
            kinds[entry.name] = "file"
    order = sorted(rows, key=lambda e: (kinds[e.name] != "dir", *_natural(e.name)))
    out = []
    for entry in order[start:start + PAGE]:
        kind, path = kinds[entry.name], f"{rel}/{entry.name}" if rel else entry.name
        shown = entry.name
        if kind == "dir":
            more = _chain(here / entry.name) if not records.PROGRAMS.match(entry.name) else []
            shown, path = "/".join([entry.name, *more]), "/".join([path, *more])
        status = _says(found, path, kind)
        try:
            info = entry.stat(follow_symlinks=False)
        except OSError:
            info = None
        out.append({"name": shown, "path": path, "kind": kind, **({"size": info.st_size} if info and kind == "file" else {}),
                    **({"status": status} if status else {}), "marks": _marks(entry.name)})
    return {"path": rel, "entries": out, "total": len(order), "more": start + PAGE < len(order), "cut": cut, "git": found["git"], "stamp": stamp(base, rel)}


def stamp(base: Path, rel: str) -> str:
    """A mark that changes when something is added to or taken out of the folder, or when what git says of a name in it changes."""
    try:
        return f"{os.stat(base.joinpath(*rel.split('/')) if rel else base).st_mtime_ns}:{_status(base)['sigs'].get(rel, '')}"
    except OSError:
        return "gone"


# ---- changes by hand --------------------------------------------------------------------------------------------

def _notice(core, room: dict, said: str) -> None:
    with core.db.tx():
        core._message(room["id"], None, "openteam", "notice", said, ["human"])


def _by_hand(core, p, room: dict, base: Path, said: str, work) -> dict:
    """`work(base)` changes the folder; the change is kept as one by the person, so that it can be undone as far as copies are kept."""
    core._allow(p, "web")
    if p.device:
        raise refuse("only_here", "This can only be done on the computer that OpenTeam runs on.", 403)
    if room["archived"]:
        raise refuse("archived", "This conversation is archived, so nothing is changed in it.", 409, next="Take it out of the archive first.")
    top = states.top_of(room["cwd"]) or str(base)
    with core.editing._alone(top):
        edit = core.states.begin(room, seat=HAND)
        try:
            made = work()
        except BaseException:
            core.states.drop(core.db.all("SELECT * FROM edits WHERE id=?", edit))
            raise
        done = core.states.end(edit)
    _notice(core, room, said.format(**made))
    with _lock:
        _kept.pop(str(base), None)
    can = bool(done and done["before"] and done["after"] and states.reached(done))
    return {**made, "edit": edit if can else None}


def _fail(error: OSError, what: str):
    return refuse("not_saved", f"{what}: {error.strerror or error}. Nothing was changed.", 409)


def make(core, p, ident: str, rel: str, name: str, folder: bool) -> dict:
    room = core._room(p, ident)
    base = Path(room["cwd"]).resolve()
    rel, name = _rel(rel), _name(name)
    _dir(base, rel)

    def work():
        held = _fds(base, rel.split("/") if rel else [])
        try:
            if _is_there(name, held[-1]):
                raise refuse("exists", f"There is a file or folder called {name} here already.", 409, next="Choose another name.")
            try:
                if folder:
                    os.mkdir(name, 0o755, dir_fd=held[-1])
                else:
                    os.close(os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=held[-1]))
            except OSError as error:
                raise _fail(error, f"{name} could not be made") from None
        finally:
            for one in held:
                os.close(one)
        return {"path": f"{rel}/{name}" if rel else name, "name": name}
    return _by_hand(core, p, room, base, f"You made the {'folder' if folder else 'file'} {{path}}.", work)


def move(core, p, ident: str, rel: str, to: str, name: str | None) -> dict:
    """`rel` goes into the folder `to`, under `name` if one is given (a rename keeps the folder)."""
    room = core._room(p, ident)
    base = Path(room["cwd"]).resolve()
    rel, to = _rel(rel), _rel(to)
    if not rel:
        raise refuse("invalid", "The project folder itself is not moved.")
    parts = rel.split("/")
    new = _name(name or parts[-1])
    _dir(base, to)
    if to == rel or to.startswith(rel + "/"):
        raise refuse("invalid", "A folder cannot go into itself.")
    shown = f"{to}/{new}" if to else new
    if shown == rel:
        return {"from": rel, "path": rel, "name": new, "edit": None}

    def work():
        before = _fds(base, parts[:-1])
        try:
            after = _fds(base, to.split("/") if to else [])
        except BaseException:
            for one in before:
                os.close(one)
            raise
        try:
            try:
                os.stat(parts[-1], dir_fd=before[-1], follow_symlinks=False)
            except OSError:
                raise refuse("not_found", f"{parts[-1]} is not there any more.", 404) from None
            if _is_there(new, after[-1]):       # only a change of capitals may name what "is there": on a Mac it is the same file
                was, now = (os.stat(n, dir_fd=fd, follow_symlinks=False) for n, fd in ((parts[-1], before[-1]), (new, after[-1])))
                if not (os.path.samestat(was, now) and new != parts[-1] and new.casefold() == parts[-1].casefold()):
                    raise refuse("exists", f"There is a file or folder called {new} in {to or 'the project folder'} already.", 409, next="Choose another name.")
            try:
                os.rename(parts[-1], new, src_dir_fd=before[-1], dst_dir_fd=after[-1])
            except OSError as error:
                raise _fail(error, f"{parts[-1]} could not be moved") from None
        finally:
            for one in (*before, *after):
                os.close(one)
        return {"from": rel, "path": shown, "name": new}
    verb = "renamed" if to == "/".join(parts[:-1]) else "moved"
    return _by_hand(core, p, room, base, f"You {verb} {{from}} to {{path}}.", work)


def delete(core, p, ident: str, rel: str) -> dict:
    room = core._room(p, ident)
    base = Path(room["cwd"]).resolve()
    rel = _rel(rel)
    if not rel:
        raise refuse("invalid", "The project folder itself is not deleted here.")
    parts = rel.split("/")

    def work():
        held = _fds(base, parts[:-1])
        try:
            try:
                info = os.stat(parts[-1], dir_fd=held[-1], follow_symlinks=False)
            except OSError:
                raise refuse("not_found", f"{parts[-1]} is not there any more.", 404) from None
            try:
                if stat.S_ISDIR(info.st_mode):
                    # What cannot be deleted stays, and the rest goes: then the change is kept as well, so that it can be undone.
                    shutil.rmtree(parts[-1], ignore_errors=True, dir_fd=held[-1])
                    if _is_there(parts[-1], held[-1]):
                        return {"path": rel, "left": True, "did": "deleted a part of"}
                else:
                    os.unlink(parts[-1], dir_fd=held[-1])
            except OSError as error:
                raise _fail(error, f"{parts[-1]} could not be deleted") from None
        finally:
            for one in held:
                os.close(one)
        return {"path": rel, "did": "deleted"}
    return _by_hand(core, p, room, base, "You {did} {path}.", work)


def bring(core, p, ident: str, rel: str, upload: str) -> dict:
    """An uploaded file (`/api/files`) is copied into the folder `rel`, under a name that is free; the upload is then no longer kept."""
    room = core._room(p, ident)
    base = Path(room["cwd"]).resolve()
    rel = _rel(rel)
    _dir(base, rel)
    row = core.db.one("SELECT * FROM files WHERE id=? AND source='person' AND room IS NULL", str(upload))
    source = row and core.files.path(row)
    if not source or not source.is_file():
        raise refuse("not_found", "This file is not here any more. Drop it again.", 404)
    stem, dot, end = row["name"].rpartition(".")
    if not dot or not stem:
        stem, end = row["name"], ""

    def work():
        held = _fds(base, rel.split("/") if rel else [])
        try:
            name, number = row["name"], 1
            while _is_there(name, held[-1]):
                number += 1
                name = f"{stem}-{number}.{end}" if end else f"{stem}-{number}"
            try:
                with open(source, "rb") as src, open(os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=held[-1]), "wb") as out:
                    shutil.copyfileobj(src, out, 1 << 20)
            except OSError as error:
                raise _fail(error, f"{row['name']} could not be copied in") from None
        finally:
            for one in held:
                os.close(one)
        return {"path": f"{rel}/{name}" if rel else name, "name": name}
    done = _by_hand(core, p, room, base, "You added {path}.", work)
    with core.db.tx():
        core.db.run("DELETE FROM files WHERE id=?", row["id"])
    shutil.rmtree(core.files.root / row["folder"], ignore_errors=True)
    return done


def undo(core, p, ident: str, number) -> dict:
    """Take one change by hand back (not a change of one file's text: that has its own, in editing.py), as long as the same places are as it left them."""
    core._allow(p, "web")
    room = core._room(p, ident)
    row = core.db.one("SELECT * FROM edits WHERE id=? AND seat=?", number, HAND) if isinstance(number, int) else None
    if not row or row["room"] not in core.family(room["id"]):
        raise refuse("not_found", "There is no such change here.", 404)
    if not (row["before"] and row["after"] and states.reached(row)):
        raise refuse("not_kept", "No copy from before this change is kept, so it cannot be undone here.", 409)
    if p.device or room["archived"]:
        raise refuse("only_here", "This can only be done on the computer that OpenTeam runs on.", 403)
    top = row["folder"]
    with core.editing._alone(top):
        edit = core.states.begin(room, seat=HAND)
        try:
            now = core.db.value("SELECT before FROM edits WHERE id=?", edit)
            if not now:
                raise refuse("no_snapshot", "This cannot be undone here: no copy of the folder could be kept.", 409)
            target, unfit = states.fit(top, now, [(row["after"], row["before"])])
            if unfit:
                raise refuse("changed_since", f"Changed again since then: {', '.join(unfit[:5])}. Nothing was undone.", 409)
            done = states.lay(top, now, target)
        finally:
            core.states.end(edit)
    _notice(core, room, "You took back a change to the files.")
    with _lock:
        _kept.clear()
    return {"restored": done["restored"], "removed": done["removed"]}


# ---- before a deletion -------------------------------------------------------------------------------------------

def about(base: Path, rel: str) -> dict:
    """What a deletion of this would take away, and whether a copy of it is kept."""
    path = base.joinpath(*rel.split("/")) if rel else base
    try:
        info = path.lstat()
    except OSError:
        raise refuse("not_found", "This is not there any more.", 404) from None
    files = folders_n = size = 0
    cut, end = False, time.monotonic() + 2
    if stat.S_ISDIR(info.st_mode):
        for at, inner, names in os.walk(path):
            folders_n += len(inner)
            files += len(names)
            for n in names:
                try:
                    size += os.lstat(os.path.join(at, n)).st_size
                except OSError:
                    pass
            if files > COUNTED or time.monotonic() > end:
                cut = True
                break
    else:
        files, size = 1, info.st_size
    found = _status(base)
    unkept = [c for c, code in found["codes"].items() if code == "ignored" and (c.rstrip("/") == rel or c.startswith(rel + "/"))]
    inherited = _says(found, rel, "dir" if stat.S_ISDIR(info.st_mode) else "file") == "ignored"
    kept = bool(not inherited and not unkept and (found["git"] or (records.of(str(base)) and records.would_keep(str(base), str(path)))))
    return {"kind": "dir" if stat.S_ISDIR(info.st_mode) else "file", "files": files, "folders": folders_n, "size": size, "cut": cut, "kept": kept,
            "ignored": ([rel] if inherited else [u.rstrip("/").rpartition("/")[2] for u in unkept[:3]])}


# ---- routes ----------------------------------------------------------------------------------------------------

@route("GET", r"/api/rooms/([^/]+)/tree", "owner", "web")
def _tree(call, ident):
    _, base = _folder(call, ident)
    start = str(call.args.get("from") or "0")
    return listing(base, _rel(call.args.get("path")), int(start) if start.isdigit() and len(start) < 9 else 0)


@route("POST", r"/api/rooms/([^/]+)/tree-watch", "owner", "web")
def _watch(call, ident):
    """Which of the folders that the page shows have changed since the mark that it holds."""
    _, base = _folder(call, ident)
    asked = call.args.get("dirs")
    if not isinstance(asked, dict) or len(asked) > 200:
        raise refuse("invalid", "Send `dirs`: the folders that are shown, each with its mark.")
    return {"changed": [d for d, mark in asked.items() if isinstance(d, str) and stamp(base, _rel(d)) != mark]}


@route("GET", r"/api/rooms/([^/]+)/tree-about", "owner", "web")
def _about(call, ident):
    _, base = _folder(call, ident)
    return about(base, _rel(call.args.get("path")))


@route("POST", r"/api/rooms/([^/]+)/tree-do", "web", here=True)
def _do(call, ident):
    call.core._allow(call.p, "web")
    _folder(call, ident)
    what, args = call.args.get("do"), call.args
    if what in ("file", "folder"):
        return make(call.core, call.p, ident, args.get("in"), args.get("name"), what == "folder")
    if what == "move":
        return move(call.core, call.p, ident, args.get("path"), args.get("to") if args.get("to") is not None else "", args.get("name"))
    if what == "rename":
        path = _rel(args.get("path"))
        return move(call.core, call.p, ident, path, path.rpartition("/")[0], args.get("name"))
    if what == "delete":
        return delete(call.core, call.p, ident, args.get("path"))
    if what == "bring":
        return bring(call.core, call.p, ident, args.get("in"), args.get("file"))
    if what == "undo":
        return undo(call.core, call.p, ident, args.get("edit"))
    raise refuse("invalid", "`do` is file, folder, move, rename, delete, bring or undo.")
