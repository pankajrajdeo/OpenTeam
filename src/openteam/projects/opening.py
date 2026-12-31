"""What the page asks this computer to do: “Show in Finder”, “Open”, “Open in your text editor” and “Open in” an editor that is installed (Visual
Studio Code, Cursor, Zed, JetBrains, Xcode and more) for a file or the folder of a conversation, System Settings, and Apple's installer of its command line tools. Only from the page on this computer, only for what the page may show anyway.
On Linux `xdg-open` opens a document or a file's folder; it has no way to ask for the text editor.

A file that an agent wrote is opened only when its ending and its first bytes say that it is a document, a table or a picture. Whatever
could run when it is opened (programs, scripts, web pages, workbooks with macros) is only shown in the Finder. A text of any kind may go to the text editor, which reads it and starts nothing."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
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


# ---- editors that are installed ----------------------------------------------------------------------------------

# id, name, the programs on a Mac, the command on the PATH, the command inside the program (so that it works without the PATH), how a line is named
_G, _COLON, _LINE = "-g {file}:{line}", "{file}:{line}", "--line {line} {file}"
_JET = (("idea", "IntelliJ IDEA", ("IntelliJ IDEA.app", "IntelliJ IDEA CE.app", "IntelliJ IDEA Ultimate.app")), ("pycharm", "PyCharm", ("PyCharm.app", "PyCharm CE.app", "PyCharm Professional.app")),
        ("webstorm", "WebStorm", ("WebStorm.app",)), ("goland", "GoLand", ("GoLand.app",)), ("rubymine", "RubyMine", ("RubyMine.app",)), ("phpstorm", "PhpStorm", ("PhpStorm.app",)),
        ("clion", "CLion", ("CLion.app",)), ("rider", "Rider", ("Rider.app",)), ("rustrover", "RustRover", ("RustRover.app",)), ("datagrip", "DataGrip", ("DataGrip.app",)))
EDITORS = {
    "vscode": ("Visual Studio Code", ("Visual Studio Code.app", "Visual Studio Code - Insiders.app"), "code", "Contents/Resources/app/bin/code", _G),
    "cursor": ("Cursor", ("Cursor.app",), "cursor", "Contents/Resources/app/bin/cursor", _G),
    "windsurf": ("Windsurf", ("Windsurf.app",), "windsurf", "Contents/Resources/app/bin/windsurf", _G),
    "zed": ("Zed", ("Zed.app", "Zed Preview.app"), "zed", "Contents/MacOS/cli", _COLON),
    "sublime": ("Sublime Text", ("Sublime Text.app",), "subl", "Contents/SharedSupport/bin/subl", _COLON),
    "xcode": ("Xcode", ("Xcode.app",), "xed", None, _LINE),
    **{name: (title, apps, name, f"Contents/MacOS/{name}", _LINE) for name, title, apps in _JET},
}
_seen: tuple[float, list[dict]] = (0.0, [])


def _program(editor: str) -> tuple[Path | None, str | None]:
    """Where the program of an editor is (a Mac) and its command, or None for what is not installed."""
    _, apps, command, inner, _ = EDITORS[editor]
    if sys.platform == "darwin":
        for app in apps:
            for folder in (Path("/Applications"), Path.home() / "Applications"):
                if (folder / app).is_dir():
                    return folder / app, str((folder / app / inner)) if inner and (folder / app / inner).is_file() else shutil.which(command)
        return None, None
    found = shutil.which(command) if unit.linux() else None
    return (Path(found), found) if found else (None, None)


def installed() -> list[dict]:
    """The editors on this computer, for one minute remembered."""
    global _seen
    if time.monotonic() - _seen[0] > 60 or not _seen[0]:
        _seen = time.monotonic(), [{"id": i, "name": EDITORS[i][0]} for i in EDITORS if _program(i)[0]]
    return _seen[1]


def launch(editor: str, path: Path, line: int | None = None) -> int:
    """Start the editor on a file or a folder, at a line where the program can. 0 when it began; it stays as long as it runs."""
    program, command = _program(editor)
    if not program:
        return 1
    form = EDITORS[editor][4]
    if command and line and path.is_file():
        args = [command, *(x.format(file=str(path), line=line) for x in form.split(" "))]
    elif sys.platform == "darwin":
        args = [OPEN, "-a", str(program), str(path)]
    else:
        args = [command, str(path)]
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    try:
        started = subprocess.Popen(args, env=unit.desktop_env() if unit.linux() else None, start_new_session=True, **quiet)
    except OSError:
        return 1
    threading.Thread(target=started.wait, daemon=True).start()
    try:
        return started.wait(3)
    except subprocess.TimeoutExpired:      # a launcher that stays is the program itself
        return 0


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


def remember(core, room: dict, editor: str) -> None:
    """The editor that the person used last, for each project."""
    project = core._project(room) or room["cwd"]
    with core.db.tx():
        core._set("editors", {**core._setting("editors", {}), project: editor})


@route("GET", r"/api/rooms/([^/]+)/editors", "web", here=True)
def _editors(call, ident):
    """The editors that can be offered for this conversation's folder, and the one used last in its project."""
    room = call.core._room(call.p, ident)
    chosen = call.core._setting("editors", {}).get(call.core._project(room) or room["cwd"])
    here = installed()
    return {"editors": here, "chosen": chosen if any(e["id"] == chosen for e in here) else None}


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
        room = core._room(call.p, str(args.get("room")))
        # the folder itself goes to an editor; a file from the tree may be hidden, and a key file only when the person asked for it
        path = Path(room["cwd"]).resolve() if args.get("what") == "app" and not args.get("path") else inside(room["cwd"], str(args.get("path") or ""), "tree" in args, "secret" in args)
    if args.get("what") == "app":
        editor = str(args.get("app"))
        line = args.get("line")
        if editor not in EDITORS or not _program(editor)[0]:
            raise Refused("not_found", "This editor is not installed on this computer.", 404)
        if launch(editor, path, line if isinstance(line, int) and 0 < line < 10_000_000 else None):
            raise Refused("not_opened", f"{EDITORS[editor][0]} did not open. Open it yourself and choose the folder there.", 409)
        remember(core, room, editor)
        return {"opened": path.name}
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
