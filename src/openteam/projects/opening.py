"""What the page asks this computer to do: “Show in Finder” and “Open” for a file of a conversation, System Settings, and Apple's
installer of its command line tools. Only from the page on this computer, only for what the page may show anyway.

A file that an agent wrote is opened only when its ending and its first bytes say that it is a document, a table or a picture. Whatever
could run when it is opened (programs, scripts, web pages, workbooks with macros) is only shown in the Finder."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from ..system.callers import Refused
from ..system.routes import route
from .files import PICTURES, picture
from .preview import inside

OPEN = "/usr/bin/open" if sys.platform == "darwin" else None
TEXTS = {".txt", ".md", ".csv", ".tsv"}
MARKS = {".pdf": b"%PDF-", ".docx": b"PK\x03\x04", ".xlsx": b"PK\x03\x04", ".pptx": b"PK\x03\x04"}
PRIVACY = "x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders"      # Privacy & Security > Files and Folders
FINDER = "Show it in the Finder instead."


def opens(path: Path) -> bool:
    """Is it a document that its program only shows?"""
    kind = path.suffix.lower()
    with open(path, "rb") as file:
        head = file.read(65536)
    if kind in TEXTS:
        return b"\0" not in head and not head.startswith(b"#!")
    if kind in MARKS:
        return head.startswith(MARKS[kind])
    return PICTURES.get(picture(head)) == (".jpg" if kind == ".jpeg" else kind)


def _run(*args: str) -> int:
    return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15).returncode


@route("POST", "/api/open-permissions", "web", here=True)
def _permissions(call):
    """The page of System Settings where a folder is switched on for OpenTeam. Nothing of the request goes into the command."""
    if not OPEN or _run(OPEN, PRIVACY):
        raise Refused("not_opened", "System Settings did not open. Open it yourself: Privacy & Security, then Files and Folders.", 409)
    return {"opened": True}


@route("POST", "/api/apple-tools", "web", here=True)
def _apple_tools(call):
    """Apple's own window that installs git and the rest. Nothing of the request goes into the command."""
    if sys.platform != "darwin" or _run("/usr/bin/xcode-select", "--install"):
        raise Refused("not_opened", "Apple's installer did not open. If its window is open already, finish there. "
                                    "Otherwise open Terminal, type xcode-select --install and press Return.", 409)
    return {"opened": True}


@route("POST", "/api/open", "web", here=True)
def _open(call):
    core, args = call.core, call.args
    if not OPEN:
        raise Refused("not_here", "This works only on a Mac.")
    if args.get("file"):
        row = core.db.one("SELECT * FROM files WHERE id=?", str(args["file"]))
        path = row and core.files.path(row)
        if not path or not path.is_file():
            raise Refused("not_found", "This file is not here any more.", 404)
        if row["room"]:
            core._room(call.p, row["room"])
    else:
        path = inside(core._room(call.p, str(args.get("room")))["cwd"], str(args.get("path") or ""))
    if args.get("what") == "finder":
        failed = _run(OPEN, "-R", str(path))
    elif not opens(path):
        raise Refused("not_opened", f"A file of this kind could start something, so it is not opened from here. {FINDER}", 403)
    elif not _run("/usr/bin/xattr", "-p", "com.apple.LaunchServices.OpenWith", str(path)):      # the file itself names the program that opens it
        raise Refused("not_opened", f"This file asks for a program of its own choice, so it is not opened from here. {FINDER}", 403)
    else:
        failed = _run(OPEN, str(path))
    if failed:
        raise Refused("not_opened", "The computer found no program for this file.", 409)
    return {"opened": path.name}
