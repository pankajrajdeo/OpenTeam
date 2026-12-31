"""One file in the folder of a conversation, as the page reads it and as the person at this computer changes it by hand."""
from __future__ import annotations

import codecs
import hashlib
import os
import re
from pathlib import Path

from ..system.callers import refuse
from ..system.redact import redact
from ..system.routes import Download, route
from .files import picture
from .opening import ways
from .preview import Bytes, _clean, _encoding, _head, _holds_secret, inside, part, view

TEXT = 1_000_000                # bytes of a text that can be changed by hand; as JSON it still fits into one request
HASHED = 200_000_000            # bytes of a file whose hash is told
MARKS = ((codecs.BOM_UTF32_LE, "utf-32-le"), (codecs.BOM_UTF32_BE, "utf-32-be"), (codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be"))

NOT_HERE = "This file cannot be changed here. Only plain text of up to 1 MB can, on the computer itself, and nothing that seems to hold a password or a key."


# ---- a file as text, and back byte for byte --------------------------------------------------------------------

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


# ---- reading ---------------------------------------------------------------------------------------------------

def shown(call, room: dict, path: Path) -> dict:
    """What the page needs to show a file, and what can be done with it."""
    mark = _hash(path)                       # before it is read: when it changes in between, the page asks once too often and never too rarely
    found = view(path, path.name, call.args)
    clean = _clean(found)
    masked, held = clean != found, _holds_secret(path)
    return {**clean, "path": path.relative_to(Path(room["cwd"]).resolve()).as_posix(), "masked": masked, "held": held, "hash": mark,
            "editable": not masked and not held and editable(call.p, room, path) is not None, "opens": ways(call.p, path)}


@route("GET", r"/api/rooms/([^/]+)/file", "owner", "web")
def _file(call, ident):
    room = call.core._room(call.p, ident)
    path = inside(room["cwd"], str(call.args.get("path") or ""))
    if "preview" in call.args:
        return Bytes(*part(path, path.name, call.args["part"])) if call.args.get("part") else shown(call, room, path)
    if "text" in call.args:
        found = editable(call.p, room, path)
        if not found:
            raise refuse("not_editable", NOT_HERE, 409)
        return {"path": path.relative_to(Path(room["cwd"]).resolve()).as_posix(), "text": found[1], "hash": digest(found[0])}
    if _holds_secret(path):
        raise refuse("not_shown", "This file seems to hold a password or a key, so it is not sent to the page. Open it in its folder "
                     "on your computer.", 403)
    head = _head(path, 16)
    kind = picture(head) or ("application/pdf" if head.startswith(b"%PDF-") else "application/octet-stream")
    inline = "download" not in call.args and kind != "application/octet-stream"
    return Download(path, kind, path.name, inline=inline, framed=inline and kind == "application/pdf")
