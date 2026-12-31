"""What the page asks this computer to do: “Show in Finder”, “Open” and “Open in your text editor” for a file of a conversation, System
Settings, and Apple's installer of its command line tools. Only from the page on this computer, only for what the page may show anyway.
On Linux `xdg-open` opens a document or a file's folder; it has no way to ask for the text editor.

A file that an agent wrote is opened only when its ending and its first bytes say that it is a document, a table or a picture. Whatever
could run when it is opened (programs, scripts, web pages, workbooks with macros) is only shown in the Finder. A text of any kind may go to the text editor, which reads it and starts nothing."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from ..system import config, unit
from ..system.callers import Refused
from ..system.routes import route
from .files import PICTURES, picture
from .preview import _encoding, inside

OPEN = "/usr/bin/open" if sys.platform == "darwin" else shutil.which("xdg-open") if unit.linux() else None
TEXTS = {".txt", ".md", ".csv", ".tsv"}
MARKS = {".pdf": b"%PDF-", ".docx": b"PK\x03\x04", ".xlsx": b"PK\x03\x04", ".pptx": b"PK\x03\x04"}
PRIVACY = "x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders"      # Privacy & Security > Files and Folders
LAID_OUT = {".html", ".htm", ".xhtml", ".xht", ".shtml", ".mht", ".mhtml", ".webarchive", ".rtf", ".rtfd", ".doc", ".docx", ".odt"}      # TextEdit draws these, pictures from the web included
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


def edits(path: Path) -> bool:
    """Is it a text, by its bytes, that every editor shows as it stands?"""
    with open(path, "rb") as file:
        head = file.read(65536)
    return path.suffix.lower() not in LAID_OUT and not head.startswith((b"%PDF-", b"PK\x03\x04", b"{\\rtf")) and not picture(head) and _encoding(head) is not None


def _xdg() -> bool:
    return bool(OPEN) and OPEN.endswith("xdg-open")


def can_open() -> bool:
    """Is there a program that opens things, and on Linux a desktop for its window?"""
    return bool(OPEN) and (not _xdg() or unit.desktop())


def ways(p, path: Path) -> list[str]:
    """What can be done with this file on this computer, for whoever sits at it."""
    if p.scope != "web" or p.device or not can_open():
        return []
    return [*(["open"] if opens(path) else []), *(["editor"] if not _xdg() and edits(path) else []), "finder"]


def _run(*args: str) -> int:
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if not (args[0] == OPEN and _xdg()):
        return subprocess.run(args, timeout=15, **quiet).returncode
    # In a scope of its own, or a restart of the service would close what the person opened from the page.
    if os.environ.get("INVOCATION_ID") and shutil.which("systemd-run"):
        args = ("systemd-run", "--user", "--scope", "--quiet", "--", *args)
    opened = subprocess.Popen(args, env=unit.desktop_env(), start_new_session=True, **quiet)
    try:
        return opened.wait(10)
    except subprocess.TimeoutExpired:      # without a desktop's own opener, xdg-open stays as long as the program that it started
        return 0


def show(path: Path) -> int:
    """The file marked in the Finder; on Linux the folder that holds it."""
    return _run(OPEN, str(path.parent)) if _xdg() else _run(OPEN, "-R", str(path))


@route("POST", "/api/open-permissions", "web", here=True)
def _permissions(call):
    """The page of System Settings where a folder is switched on for OpenTeam. Nothing of the request goes into the command."""
    if not OPEN or _xdg() or _run(OPEN, PRIVACY):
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
    if not can_open():
        raise Refused("not_here", "This computer has no program that opens files.")
    if args.get("what") == "home":           # where OpenTeam keeps everything; nothing of the request goes into the command
        if _run(OPEN, str(config.home())):
            raise Refused("not_opened", f"The folder {config.shown_home()} did not open.", 409)
        return {"opened": config.shown_home()}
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
        failed = show(path)
    elif args.get("what") == "editor":
        if _xdg() or not edits(path):
            raise Refused("not_opened", f"This file is no plain text, so it does not go to the text editor. {FINDER}", 403)
        failed = _run(OPEN, "-t", str(path))         # always the editor, whatever the file says or could start
    elif not opens(path):
        raise Refused("not_opened", f"A file of this kind could start something, so it is not opened from here. {FINDER}", 403)
    elif not _xdg() and not _run("/usr/bin/xattr", "-p", "com.apple.LaunchServices.OpenWith", str(path)):      # the file itself names the program that opens it
        raise Refused("not_opened", f"This file asks for a program of its own choice, so it is not opened from here. {FINDER}", 403)
    else:
        failed = _run(OPEN, str(path))
    if failed:
        raise Refused("not_opened", "The computer found no program for this file.", 409)
    return {"opened": path.name}
