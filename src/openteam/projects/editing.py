"""One file in the folder of a conversation: as the page reads it, as the person at this computer changes it by hand, and as it was before.

A change by hand is one more row of `edits` (states.py), with HAND in place of a member. So it stands in Changes, can be undone, and is no
work of anybody else. It takes the folder's turn to write, and never lands on a file that is another one than the person began from.
"""
from __future__ import annotations

import codecs
import ctypes
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import stat
import sys
import time
import unicodedata
from collections import Counter
from contextlib import ExitStack, contextmanager, suppress
from pathlib import Path

from ..system import config
from ..system.callers import Refused, refuse, shown_name
from ..system.redact import redact
from ..system.routes import Download, route
from . import folders, formatting, records, states
from .files import picture
from .opening import ways
from .preview import Bytes, _clean, _encoding, _head, _holds_secret, inside, part, view
from .states import HAND, git

TEXT = 1_000_000                # bytes of a text that can be changed by hand; as JSON it still fits into one request
HASHED = 200_000_000            # bytes of a file whose hash is told
MARKS = ((codecs.BOM_UTF32_LE, "utf-32-le"), (codecs.BOM_UTF32_BE, "utf-32-be"), (codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be"))

NOT_HERE = "This file cannot be changed here. Only plain text of up to 1 MB can, on the computer itself, and nothing that seems to hold a password or a key."

ROWS = 300                      # changes in a folder that are looked at for the versions of a file
VERSIONS = 60


log = logging.getLogger("openteam")


# ---- which file, and what it is as text, and back byte for byte --------------------------------------------------------------------

def found_at(folder: str, target: str, listed: bool = False, secret: bool = False) -> Path:
    """The file, by the name that it has on the disk: on a Mac `readme.md` opens README.md too, and a state knows it by one name only.
    `listed`, `secret`: see `inside`."""
    path, base = inside(folder, target, listed, secret), Path(folder).resolve()
    if sys.platform == "darwin":
        import fcntl  # Unix only

        short = path.relative_to(base)
        with open(path, "rb") as file:
            told = Path(os.fsdecode(fcntl.fcntl(file, fcntl.F_GETPATH, bytes(1024)).rstrip(b"\0")))
        real, plain = Path(*told.parts[-len(short.parts):]), lambda name: unicodedata.normalize("NFC", str(name)).casefold()
        if plain(real) == plain(short):              # else it has a second name somewhere
            return base / real
    return path


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _hash(path: Path) -> str | None:
    if path.stat().st_size > HASHED:
        return None
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def read_text(data: bytes) -> tuple[bytes, str, str] | None:
    """(the mark at its beginning, encoding, text), or None when it is no text or could not be written back as it was."""
    mark, encoding = next(((m, e) for m, e in MARKS if data.startswith(m)), (b"", None))
    if not encoding:
        encoding = None if picture(data) or b"\0" in data or data.startswith((b"%PDF-", b"PK\x03\x04")) else _encoding(data)
        if not encoding or encoding == "cp1252" and re.search(rb"[\xc3-\xf4][\x80-\xbf]", data):         # UTF-8 with a broken sign somewhere
            return None
    try:
        text = data[len(mark):].decode(encoding)
        return (mark, encoding, text) if "\0" not in text and text.encode(encoding) == data[len(mark):] else None
    except UnicodeError:
        return None


def editable(p, room: dict, path: Path) -> tuple[bytes, str] | None:
    """The bytes and the text of a file that the person may change by hand here, or None."""
    if p.scope != "web" or p.device or room["archived"] or path.stat().st_size > TEXT or not os.access(path, os.W_OK):
        return None
    data = path.read_bytes()
    found = read_text(data)
    return (data, found[2]) if found and redact(found[2]) == found[2] else None


def with_its_endings(old: str, new: str) -> str:
    """`new` with the line endings of `old`: a text field gives every line the same one. In a file that mixes them the lines before and after
    the change keep theirs."""
    ends, was, now = re.findall("\r\n|\r|\n", old), re.split("\r\n|\r|\n", old), re.split("\r\n|\r|\n", new)
    most = min(len(was), len(now)) - 1
    front = next((i for i in range(most) if was[i] != now[i]), most)
    back = next((i for i in range(most - front) if was[-1 - i] != now[-1 - i]), most - front)
    usual = Counter(ends).most_common(1)[0][0] if ends else "\n"
    ends = [*ends[:front], *[usual] * (len(now) - 1 - front - back), *(ends[-back:] if back else ())]
    return "".join(line + end for line, end in zip(now, [*ends, ""]))


# ---- putting it in place ---------------------------------------------------------------------------------------

class Moved(Exception):
    """The file is another one now."""


def _extras(old: int, new: int) -> None:
    """What a Mac keeps with a file besides its content: tags, where it came from, further rights."""
    if sys.platform == "darwin":
        with suppress(OSError, AttributeError):
            ctypes.CDLL(None).fcopyfile(old, new, None, 0b101)            # COPYFILE_ACL | COPYFILE_XATTR


def replace(base: str, name: str, start: str, data: bytes) -> None:
    """Put `data` in the place of the file `name` in `base`, all at once, if it still is the one with the hash `start`. Each folder on the way is
    opened without following a link, so none that is put there meanwhile leads out."""
    *way, last = Path(name).parts
    held, temp = [os.open(base, os.O_RDONLY | os.O_DIRECTORY)], f".openteam-{secrets.token_hex(6)}"
    old = new = None
    try:
        for part_ in way:
            held.append(os.open(part_, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=held[-1]))
        folder = held[-1]

        def now() -> int:
            return os.open(last, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        old = now()
        info = os.fstat(old)
        if not stat.S_ISREG(info.st_mode):
            raise Moved
        new = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=folder)
        made = os.fstat(new)
        if (made.st_uid, made.st_gid) != (info.st_uid, info.st_gid):
            os.fchown(new, info.st_uid, info.st_gid)
        os.fchmod(new, stat.S_IMODE(info.st_mode))
        _extras(old, new)
        with open(new, "wb", closefd=False) as out:
            out.write(data)
        os.fsync(new)
        with open(now(), "rb") as file:                # once more, at the last moment
            if hashlib.file_digest(file, "sha256").hexdigest() != start:
                raise Moved
        os.rename(temp, last, src_dir_fd=folder, dst_dir_fd=folder)
        with suppress(OSError):
            os.fsync(folder)
    except BaseException:
        if new is not None:
            with suppress(OSError):
                os.unlink(temp, dir_fd=held[-1])
        raise
    finally:
        for one in (*held, old, new):
            if one is not None:
                os.close(one)


# ---- the kept states of one file -------------------------------------------------------------------------------

def _form(top: str, name: str, now: bytes):
    """How the content that a state holds becomes the file in the folder. None: git changes this file when it saves it, by a program or in a way
    that cannot be told from here."""
    if records.of(top):
        return bytes
    said = folders.git(top, "check-attr", "-z", "filter", "ident", "working-tree-encoding", "text", "eol", "--", name).stdout.split("\0")
    has = {what: value for what, value in zip(said[1::3], said[2::3]) if value != "unspecified"}
    if any(has.get(what, "unset") != "unset" for what in ("filter", "ident", "working-tree-encoding")):
        return None
    turns = has.get("text") != "unset" and ("text" in has or "eol" in has or folders.git(top, "config", "--get", "core.autocrlf").stdout.strip() in ("true", "input"))
    return (lambda data: data if b"\r" in data or b"\0" in data else data.replace(b"\n", b"\r\n")) if turns and b"\r\n" in now else bytes


def _blob(top: str, commit: str, name: str) -> bytes | None:
    done = git(top, "cat-file", "blob", f"{commit}:{name}", raw=True)
    return None if done.returncode else done.stdout


def _whose(row: dict) -> str:
    return ("your change" if row["seat"] == HAND else f"{shown_name(row['seat'], 'the lead')}'s change" if row["seat"] else
            "you went back" if row["back"] else "OpenTeam changed it")          # it took work back, or brought the project's present state in


class Editing:
    def __init__(self, core):
        self.core, self.db = core, core.db

    def _where(self, p, room_id: str, target, secret: bool = False) -> tuple[dict, Path]:
        """The conversation and the file, when the person at this computer may change it. A hidden file may be (the tree shows them); one
        whose name looks like a key only when the page says that the person asked to see it."""
        self.core._allow(p, "web")
        room = self.core._room(p, room_id)
        if p.device:
            raise refuse("only_here", "This can only be done on the computer that OpenTeam runs on.", 403)
        if room["archived"]:
            raise refuse("archived", "This conversation is archived, so nothing is changed in it.", 409, next="Take it out of the archive first.")
        path = found_at(room["cwd"], str(target or ""), True, secret)
        if not (Path(room["cwd"]) / str(target)).exists():         # reading may guess that `price.py` is src/price.py; writing never does
            raise refuse("not_found", f"There is no file {target} in the folder of this conversation. Nothing was saved.", 404, next="Copy your text before you close it.")
        if not os.access(path, os.W_OK):
            raise refuse("not_saved", f"{path.name} is write protected. Nothing was changed.", 409, next="Allow changes to it on your computer first.")
        return room, path

    @contextmanager
    def _alone(self, top: str):
        """The folder's turn to write. Refused, with the name, while a member has it."""
        with ExitStack() as holds:
            try:
                holds.enter_context(self.core.states.held(top))
            except Refused as error:
                there = next((i for i, folder in list(self.core.holding.items()) if i > 0 and states.overlap(top, folder)), None)
                seat = there and self.db.value("SELECT seat FROM main.turns WHERE id=?", there)
                who = shown_name(seat) if seat else None
                raise refuse(error.code, f"{who or 'OpenTeam'} is changing files in this folder now. Nothing was saved.", 409, more={"who": who},
                             next="Keep your text open and save it when that is done.") from None
            yield

    def _last(self, top: str, name: str, at: float) -> str | None:
        """The member who changed this file last, when nobody else did since."""
        for row in self.db.all("SELECT seat, ended, files FROM edits WHERE folder=? AND files IS NOT NULL AND ended IS NOT NULL ORDER BY id DESC LIMIT ?", top, ROWS):
            if name in json.loads(row["files"]):
                return shown_name(row["seat"]) if row["seat"] not in (None, HAND) and at <= row["ended"] + 1 else None
        return None

    def _moved(self, p, room: dict, top: str, path: Path) -> Refused:
        """The answer when the file is another one than the person began from, with that one, so that the page can show both."""
        if not path.is_file():
            return refuse("not_found", f"{path.name} is not there any more. Nothing was saved.", 404, next="Copy your text before you close it.")
        at, found = path.stat().st_mtime, editable(p, room, path)
        who = self._last(top, os.path.relpath(path, os.path.realpath(top)), at)
        return refuse("changed", f"{f'{who} changed {path.name}' if who else f'{path.name} was changed'} meanwhile. Nothing was saved.", 409, next="Look at both, then decide which one stays.",
                      more={"who": who, "at": at, "hash": digest(found[0]) if found else _hash(path), "text": found and found[1]})

    def _put(self, p, room: dict, path: Path, start: str | None, make, said: str) -> dict:
        """Change one file: `make` gives its new content from the present one, which must have the hash `start`, if one is given."""
        base = Path(room["cwd"]).resolve()
        top, short = states.top_of(room["cwd"]) or str(base), path.relative_to(base).as_posix()
        name, edit = os.path.relpath(path, os.path.realpath(top)), None
        try:
            with self._alone(top):
                now = path.read_bytes()
                if start is not None and digest(now) != start:
                    with suppress(Refused):
                        if make(now) == now:             # the same request a second time
                            return {"path": short, "hash": digest(now), "edit": None}
                    raise Moved
                new = make(now)
                if new == now:
                    return {"path": short, "hash": start or digest(now), "edit": None}
                edit = self.core.states.begin(room, seat=HAND)
                try:
                    replace(str(base), short, digest(now), new)
                except BaseException:
                    self.core.states.drop(self.db.all("SELECT * FROM edits WHERE id=?", edit))
                    raise
                try:
                    edit = self._kept(room, top, name, edit)
                except Exception:                    # the file is saved, whatever becomes of its record
                    log.exception("no copy was kept of a change by hand")
                    edit = None
        except (Moved, FileNotFoundError):
            raise self._moved(p, room, top, path) from None
        except OSError as error:
            raise refuse("not_saved", f"{path.name} could not be written: {error.strerror or error}. Nothing was changed.", 409, next="Keep your text open and try again.") from None
        with self.db.tx():
            last = self.db.one("SELECT text, sender FROM messages WHERE room=? ORDER BY seq DESC LIMIT 1", room["id"])
            if last and (last["sender"], last["text"]) == ("openteam", said):          # saved again and again: one line is enough
                self.core._event("room", room["id"], None, {"room": room["id"], "state": "edited"})
            else:
                self.core._message(room["id"], None, "openteam", "notice", said, ["human"])
        return {"path": short, "hash": digest(new), "edit": edit}

    def _kept(self, room: dict, top: str, name: str, edit: int | None) -> int | None:
        """Finish the row of a change by hand, and say its number if it can be undone. A member hears of it by this row, so it stays in any case."""
        if edit is None:
            return None
        begun, files = self.db.one("SELECT * FROM edits WHERE id=?", edit), json.dumps({name: "changed"}, ensure_ascii=False)
        done, now = self.core.states.end(edit), (Path(top) / name).read_bytes()
        can = bool(done and done["before"] and done["after"])
        if can:
            form, was, made = _form(top, name, now), _blob(top, done["before"], name), _blob(top, done["after"], name)
            can = bool(form) and was is not None and made is not None and form(made) == now
        if done and (can or not done["before"]):
            self.db.update("edits", edit, files=files)
        else:                                # the states do not hold this file: git is told to leave it out, or it looks like a key
            self.core.states.drop([done] if done else [])
            self.db.insert("edits", **{**begun, "before": None, "why": "no copy of this file is kept", "ended": time.time(), "files": files})
        return edit if can else None

    # ---- what the person does --------------------------------------------------------------------------

    def save(self, p, room_id: str, target, text, start, tidy: bool = False, secret: bool = False) -> dict:
        """The file with this text, if it is still the one that the person began from. With `tidy` the project's formatter and its rules for
        the end of the file are applied first; the page does not ask for that while the person is still typing."""
        room, path = self._where(p, room_id, target, secret)
        if not isinstance(text, str) or not isinstance(start, str) or not start or "\0" in text:
            raise refuse("invalid", "Send the `path`, the whole `text` and the `hash` that it began from.")
        report = {"format": None}
        if tidy:
            text, report = formatting.run(self.core, room, path.relative_to(Path(room["cwd"]).resolve()).as_posix(), text)
        rules = formatting.settings(self.core, self.core._project(room) or room["cwd"])

        def make(now: bytes) -> bytes:
            found = read_text(now) if len(now) <= TEXT else None
            if not found or redact(found[2]) != found[2]:
                raise refuse("not_editable", NOT_HERE, 409)
            mark, encoding, old = found
            try:
                new = mark + (formatting.ends(rules, with_its_endings(old, text)) if tidy else with_its_endings(old, text)).encode(encoding)
            except UnicodeEncodeError as error:
                raise refuse("not_saved", f"{path.name} is saved in an older form of text ({encoding}), which has no sign for “{error.object[error.start].encode('utf-8', 'replace').decode()}”. Nothing was changed.", 409,
                             next="Leave this sign out, or have a member save the file as UTF-8 first.") from None
            if len(new) > TEXT:
                raise refuse("too_long", "A text of more than 1 MB cannot be saved here. Nothing was changed.", 413)
            return new
        return {**self._put(p, room, path, start, make, f"You changed {path.relative_to(Path(room['cwd']).resolve()).as_posix()}."), **report}

    def undo(self, p, room_id: str, ident) -> dict:
        """Take one change by hand back, as long as the file is still what it made of it."""
        row = self.db.one("SELECT * FROM edits WHERE id=? AND seat=?", ident, HAND) if isinstance(ident, int) else None
        if not row or row["room"] not in self.core.family(self.core._room(p, room_id)["id"]):
            raise refuse("not_found", "There is no such change here.", 404)
        if not (row["before"] and row["after"] and states.reached(row)):
            raise refuse("not_kept", "No copy from before this change is kept, so it cannot be undone here.", 409)
        top, name = row["folder"], next(iter(json.loads(row["files"])))
        room, path = self._where(p, room_id, str(Path(top) / name))

        def make(now: bytes) -> bytes:
            form = _form(top, name, now)
            was, made = _blob(top, row["before"], name), _blob(top, row["after"], name)
            if not form or was is None or made is None:
                raise refuse("not_kept", "No copy from before this change is kept, so it cannot be undone here.", 409)
            if form(made) != now:
                raise self._moved(p, room, top, path)
            return form(was)
        return self._put(p, room, path, None, make, f"You took back your change to {path.relative_to(Path(room['cwd']).resolve()).as_posix()}.")

    # ---- earlier versions ------------------------------------------------------------------------------

    def versions(self, room: dict, path: Path) -> list[dict]:
        """The states of this file that are kept, the newest first. Empty when there is only the present one."""
        top = states.top_of(room["cwd"])
        name = os.path.relpath(path, os.path.realpath(top)) if top else ""
        if not top or "\n" in name:
            return []
        rows = [r for r in reversed(self.db.all("SELECT * FROM edits WHERE folder=? AND before IS NOT NULL AND after IS NOT NULL ORDER BY id DESC LIMIT ?", top, ROWS))
                if states.reached(r) and (not r["files"] or name in json.loads(r["files"]))]
        family = self.core.family(room["id"])
        first = self.db.one(f"SELECT * FROM edits WHERE folder=? AND before IS NOT NULL AND room IN ({','.join('?' * len(family))}) ORDER BY id LIMIT 1", top, *family)
        asked = [r[side] for r in rows for side in ("before", "after")] + ([first["before"]] if first else [])
        said = [line.split(" ") for line in git(top, "cat-file", "--batch-check", data="".join(f"{commit}:{name}\n" for commit in asked)).stdout.splitlines()] if rows else []
        if len(said) != len(asked):
            return []
        blobs = [line[0] if line[-1].isdigit() and int(line[-1]) <= records.FILE else None for line in said]
        out: list[dict] = []
        for n, row in enumerate(rows):
            for side, blob, at, words in (("a", blobs[2 * n], row["at"], f"Before {_whose(row)}"), ("b", blobs[2 * n + 1], row["ended"], f"After {_whose(row)}")):
                if out and out[-1]["blob"] == blob:
                    if side == "a" and out[-1]["id"].endswith("b"):          # what one left is what the next one began from
                        out.pop()
                    else:
                        continue
                if blob:
                    out.append({"id": f"{row['id']}{side}", "at": at, "words": words, "now": False, "blob": blob})
        if first and (began := next((v for v in out if int(v["id"][:-1]) >= first["id"]), None)) and began["blob"] == blobs[-1]:
            began["words"] = "When this conversation began"
        now = path.read_bytes() if path.stat().st_size <= records.FILE else b""
        form = _form(top, name, now)
        if not form:
            return []
        if out and form(git(top, "cat-file", "blob", out[-1]["blob"], raw=True).stdout) == now:
            out = [one for one in out if one["blob"] != out[-1]["blob"]]          # and those that are the same as now
        return [{"id": "now", "at": path.stat().st_mtime, "words": "Now", "now": True}, *({k: v for k, v in one.items() if k != "blob"} for one in out[:-VERSIONS - 1:-1])] if out else []

    def version(self, room: dict, path: Path, wanted, now: bytes | None = None) -> bytes:
        """The content of one of them."""
        top, found = states.top_of(room["cwd"]), re.fullmatch(r"(\d{1,15})([ab])", str(wanted))
        row = self.db.one("SELECT * FROM edits WHERE id=? AND folder=?", int(found[1]), top) if found and top else None
        commit = row and row["before" if found[2] == "a" else "after"]
        name = os.path.relpath(path, os.path.realpath(top)) if top else ""
        form = _form(top, name, path.read_bytes() if now is None else now) if commit and states.reached(row) else None
        kept = _blob(top, commit, name) if form else None
        if kept is None:
            raise refuse("not_kept", "This version is not kept any more.", 404)
        return form(kept)

    def put_back(self, p, room_id: str, target, wanted, start) -> dict:
        room, path = self._where(p, room_id, target)
        if not isinstance(start, str) or not start:
            raise refuse("invalid", "Send the `path`, the `version` and the `hash` of the file as it is now.")
        return self._put(p, room, path, start, lambda now: self.version(room, path, wanted, now), f"You put back an earlier version of {path.relative_to(Path(room['cwd']).resolve()).as_posix()}.")


# ---- routes ----------------------------------------------------------------------------------------------------

def shown(args: dict, file: Path, name: str) -> dict:
    """What the page needs to show a file."""
    mark = _hash(file)                       # before it is read: when it changes in between, the page asks once too often and never too rarely
    found = view(file, name, args)
    clean = _clean(found)
    return {**clean, "masked": clean != found, "held": _holds_secret(file), "hash": mark}


def _earlier(call, room: dict, path: Path, short: str):
    """An earlier version, to look at only."""
    data = call.core.editing.version(room, path, call.args["version"])
    folder = config.home() / "run" / f"version-{secrets.token_hex(6)}"          # what shows a file reads one
    folder.mkdir(parents=True, mode=0o700)
    try:
        (folder / path.name).write_bytes(data)
        if call.args.get("part"):
            return Bytes(*part(folder / path.name, path.name, call.args["part"]))
        if "preview" in call.args:
            return {**shown(call.args, folder / path.name, path.name), "path": short, "editable": False, "opens": []}
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if not picture(data):
        raise refuse("not_shown", "An earlier version can only be looked at. Put it back to open or download it.", 409)
    return Bytes(data, picture(data))


@route("GET", r"/api/rooms/([^/]+)/file", "owner", "web")
def _file(call, ident):
    room = call.core._room(call.p, ident)
    path = found_at(room["cwd"], str(call.args.get("path") or ""), "tree" in call.args, "secret" in call.args)
    short = path.relative_to(Path(room["cwd"]).resolve()).as_posix()
    if call.args.get("version"):
        return _earlier(call, room, path, short)
    if "preview" in call.args:
        if call.args.get("part"):
            return Bytes(*part(path, path.name, call.args["part"]))
        found = shown(call.args, path, path.name)
        return {**found, "path": short, "editable": not found["masked"] and not found["held"] and editable(call.p, room, path) is not None, "opens": ways(call.p, path)}
    if "text" in call.args:
        found = editable(call.p, room, path)
        if not found:
            raise refuse("not_editable", NOT_HERE, 409)
        return {"path": short, "text": found[1], "hash": digest(found[0])}
    if _holds_secret(path):
        raise refuse("not_shown", "This file seems to hold a password or a key, so it is not sent to the page. Open it in its folder "
                     "on your computer.", 403)
    head = _head(path, 16)
    kind = picture(head) or ("application/pdf" if head.startswith(b"%PDF-") else "application/octet-stream")
    inline = "download" not in call.args and kind != "application/octet-stream"
    return Download(path, kind, path.name, inline=inline, framed=inline and kind == "application/pdf")


@route("POST", r"/api/rooms/([^/]+)/file", "web", here=True)
def _save(call, ident):
    return call.core.editing.save(call.p, ident, call.args.get("path"), call.args.get("text"), call.args.get("hash"), call.args.get("tidy") is True, call.args.get("secret") is True)


@route("POST", r"/api/rooms/([^/]+)/file-undo", "web", here=True)
def _undo(call, ident):
    return call.core.editing.undo(call.p, ident, call.args.get("edit"))


@route("GET", r"/api/rooms/([^/]+)/file-versions", "owner", "web")
def _versions(call, ident):
    room = call.core._room(call.p, ident)
    path = found_at(room["cwd"], str(call.args.get("path") or ""), "tree" in call.args, "secret" in call.args)
    return {"versions": call.core.editing.versions(room, path)}


@route("POST", r"/api/rooms/([^/]+)/file-versions", "web", here=True)
def _put_back(call, ident):
    return call.core.editing.put_back(call.p, ident, call.args.get("path"), call.args.get("version"), call.args.get("hash"))
