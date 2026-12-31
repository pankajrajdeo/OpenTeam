"""The record of a folder that is no git repository: how its files were before and after the team's work, so that Changes, undo and going back
work there too.

It is a git directory in OpenTeam's own folder, with the person's folder as its work tree. Nothing is added to that folder, and neither the
person's own settings of git nor anything in the folder has a say in it. What is not kept stands in a saved state under its name with a mark
in place of its content (`_mark`), so a change to it is seen, named, and never undone by mistake.
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import threading
import time
from collections import defaultdict
from contextlib import suppress
from pathlib import Path

from ..system import config
from . import folders
from .files import SECRET

FILE = 50_000_000               # bytes of one file; a larger one is not kept
ALL = 1_000_000_000             # bytes of all files together, and how many: with more there is no record
FILES = 20_000
SEEN = 100_000                  # so many names are looked at
FIRST_S = 60                    # so long the first time may take: all of it is read and copied
FREE = 1_000_000_000            # bytes that stay free on the disk
RECORD = 5_000_000_000          # bytes of one record; beyond that its oldest states go
LINK = "160000"                 # the mode under which git notes a thing that it does not hold: here a file that is not kept
IN_CLOUD = 0x40000000           # SF_DATALESS of macOS: reading such a file or folder would download it

WHY = {1: "it looks like a file with a password or a key", 2: f"it is larger than {FILE // 1_000_000} MB", 3: "it is hidden", 4: "it is in the cloud and not on this computer",
       5: "it is a project with a history of its own", 6: "it cannot be read", 7: "a program made it, or keeps its data in it"}
KEY, LARGE, HIDDEN, CLOUD, INNER, CLOSED, MADE = WHY

KEYS = re.compile(r"(.*\.(env|kdbx?|ppk|jks|keystore|gpg|ovpn|mobileprovision)|((client[-_])?secrets?|credentials?)(\.(json|ya?ml|toml|ini|txt|csv))?|service[-_]account.*\.json|(pass(word|wort)s?|passwd)(\..+)?)$", re.I)
NOISE = re.compile(r"(\.DS_Store|\.localized|Icon\r|Thumbs\.db|desktop\.ini|__pycache__|\._.*|~\$.*|\.~lock\..*#|\.Trash.*|\.Spotlight-V100|\.fseventsd|\.TemporaryItems)$", re.I)     # comes and goes by itself
PROGRAMS = re.compile(r"(node_modules|bower_components|.*\.(app|photoslibrary|musiclibrary|tvlibrary|sparsebundle|vmwarevm|utm))$", re.I)

NO_GIT = ("the command line tools of Apple are not on this Mac. To get them, open Terminal, type `xcode-select --install` and press Return" if sys.platform == "darwin" else
          "the program `git` is not on this computer. Install it")
NO_GIT_THEN = "the command line tools of Apple were not on this Mac at that time"
SETTINGS = """[core]
\trepositoryformatversion = 0
\tbare = false
\tfilemode = true
\tsymlinks = true
\tignorecase = false
\tprecomposeunicode = false
\tprotectNTFS = false
\tautocrlf = false
\tcompression = 0
\tsharedRepository = 0600
\tattributesFile = /dev/null
\texcludesFile = /dev/null
\tfsyncMethod = batch
"""
AS_IT_IS = "* -text !eol -ident !filter !working-tree-encoding !merge !diff\n"          # wins over a .gitattributes in the folder

_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)


# ---- which folder has one --------------------------------------------------------------------------------------

def of(folder: str) -> Path | None:
    """Where the record of this folder is or would be. None for a git repository, a part of one, and OpenTeam's own folder."""
    real = os.path.realpath(folder)
    if any(os.path.lexists(os.path.join(at, ".git")) for at in (real, *map(str, Path(real).parents))) or Path(real).is_relative_to(config.home().resolve()) or not os.path.isdir(real):
        return None
    return root() / hashlib.sha256(os.fsencode(real)).hexdigest()[:24]


def root() -> Path:
    return config.home().resolve() / "records"


def is_record(repo: str) -> bool:
    return Path(repo).parent == root()


def would_keep(top: str, path: str) -> bool:
    """Whether a state of the folder `top` holds the file at `path`, so that a change to it can be undone. It need not be there yet."""
    full, base = Path(os.path.realpath(path)), Path(os.path.realpath(top))
    if full == base or not full.is_relative_to(base):
        return False
    parts = full.relative_to(base).parts
    above = [base.joinpath(*parts[:i]) for i in range(1, len(parts))]
    if ".git" in parts or any(os.path.lexists(a / ".git") for a in above):          # a project with a history of its own
        return False
    if not of(top):                     # git keeps all but what it is told to ignore
        return folders.git(top, "check-ignore", "-q", "--", str(full)).returncode == 1
    if NOISE.match(full.name) or any(p.startswith(".") or PROGRAMS.match(p) for p in parts[:-1]) or any((a / "pyvenv.cfg").exists() for a in above):
        return False
    try:
        info = full.lstat()
    except OSError:                     # a new file
        return not (full.name.startswith(".") or _secret(str(full), full.name))
    return _why_not(str(full), full.name, info) is None


def refused(folder: str) -> str | None:
    """Why no state of this folder is kept, whatever is in it. The words follow a colon."""
    real, home = Path(os.path.realpath(folder)), Path.home().resolve()
    if home.is_relative_to(real):
        return "this is your whole home folder" if home == real else "this folder holds the home folders of this computer"
    if real.is_relative_to(home / "Library"):
        return "this is where the programs of this Mac keep their data"
    return None if folders.has_git() else NO_GIT


def as_of_now(why: str | None) -> str | None:
    """A reason that was written down with a change, once git has come in between."""
    return NO_GIT_THEN if why == NO_GIT and folders.has_git() else why


def since(folder: str) -> float:
    """From when on every change of the team is in the record."""
    try:
        return (of(folder) / "HEAD").stat().st_mtime
    except (OSError, TypeError):
        return time.time()


# ---- git with this record --------------------------------------------------------------------------------------

def git(top: str, *args, env=None, **more) -> subprocess.CompletedProcess:
    """`folders.git` for a git repository; for any other folder the same with its record."""
    record = of(top)
    return at(record, *args, top=top, env=env, **more) if record else folders.git(top, *args, env=env, **more)


def at(record: Path | str, *args, top: str | None = None, env=None, timeout: float = 30, data=None, raw: bool = False) -> subprocess.CompletedProcess:
    own = {k: v for k, v in (env or {}).items() if k.startswith(("GIT_INDEX_", "GIT_AUTHOR_", "GIT_COMMITTER_"))} if env else {}
    clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return folders.start(top or str(record), args, timeout, {**clean, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_ATTR_NOSYSTEM": "1", "GIT_ALLOW_PROTOCOL": "none",
                                                            "GIT_DIR": str(record), **({"GIT_WORK_TREE": top} if top else {}), **own}, data, raw)


def _ready(record: Path, top: str) -> None:
    if not (record / "HEAD").exists():
        for folder in (record.parent, record, record / "info"):
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        for name, text in (("config", SETTINGS), ("info/attributes", AS_IT_IS), ("folder", top), ("HEAD", "ref: refs/heads/none\n")):
            config.write_private(record / name, text)
    for folder in ("objects", "refs"):
        (record / folder).mkdir(exist_ok=True, mode=0o700)


# ---- what is in the folder ------------------------------------------------------------------------------------

def _mark(why: int, info: os.stat_result | None = None) -> str:
    """What stands for a thing that is not kept: the reason, and its size and time, so that a change to it shows. A folder is not looked into."""
    if info is None:
        return f"{why:02x}{0:038x}"
    return f"{why:02x}{info.st_size:014x}{hashlib.sha256(str(info.st_mtime_ns).encode()).hexdigest()[:24]}"


def reason(mark: str) -> str:
    return WHY.get(int(mark[:2], 16), WHY[CLOSED])


def _secret(path: str, name: str) -> bool:
    if not (SECRET.match(name) or KEYS.match(name)):
        return False
    if name.lower().endswith(".key"):                 # a presentation of Keynote is a zip file
        with suppress(OSError), open(path, "rb") as file:
            return file.read(4) != b"PK\x03\x04"
    return True


def _why_not(path: str, name: str, info: os.stat_result) -> int | None:
    """Why this file is not kept."""
    if getattr(info, "st_flags", 0) & IN_CLOUD:
        return CLOUD
    if not stat.S_ISREG(info.st_mode):
        return CLOSED
    if _secret(path, name):
        return KEY
    if name.startswith("."):
        return HIDDEN
    if info.st_size > FILE:
        return LARGE
    return None if os.access(path, os.R_OK) else CLOSED


def _look(top: str, end: float) -> tuple[list[str], dict[str, str], int, str | None]:
    """The files to keep, what is not kept with its mark, the bytes, and why this folder cannot be kept. No link is followed, and nothing is read."""
    keep, apart, size, seen, todo = [], {}, 0, 0, [""]
    while todo:
        folder = todo.pop()
        try:
            with os.scandir(os.path.join(top, folder)) as entries:
                entries = list(entries)
        except OSError:
            if not folder:
                return [], {}, 0, "this folder cannot be read"
            apart[folder] = _mark(CLOSED)
            continue
        names = {e.name for e in entries}
        if folder and (".git" in names or "pyvenv.cfg" in names):
            apart[folder] = _mark(INNER if ".git" in names else MADE)
            continue
        seen += len(entries)
        for entry in entries:
            if NOISE.match(entry.name):
                continue
            name = os.path.join(folder, entry.name)
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if stat.S_ISDIR(info.st_mode):
                why = (CLOUD if getattr(info, "st_flags", 0) & IN_CLOUD else HIDDEN if entry.name.startswith(".") else MADE if PROGRAMS.match(entry.name) else None)
                if why:
                    apart[name] = _mark(why)
                else:
                    todo.append(name)
            elif stat.S_ISLNK(info.st_mode) and not entry.name.startswith("."):
                keep.append(name)
            elif why := _why_not(entry.path, entry.name, info):
                apart[name] = _mark(why, info)
            else:
                keep.append(name)
                size += info.st_size
        if seen > SEEN or len(keep) > FILES:
            return [], {}, 0, f"this folder holds more than {FILES:,} files"
        if size > ALL:
            return [], {}, 0, f"the files in this folder are larger than {ALL // 1_000_000_000} GB together"
        if time.monotonic() > end:
            return [], {}, 0, "reading this folder takes too long"
    return keep, apart, size, None


# ---- its state -------------------------------------------------------------------------------------------------

def state(top: str, seconds: float, like: str | None = None) -> tuple[str | None, str | None]:
    """The state of all files as a git tree, or why there is none. `like` is an earlier state: a file that was only downloaded since is no change."""
    if why := refused(top):
        return None, why
    record = of(top)
    end = time.monotonic() + (seconds if seconds < 10 or (record / "index").exists() else FIRST_S)
    lock = _locks[str(record)]
    if not lock.acquire(timeout=seconds):
        return None, "reading this folder takes too long"
    try:
        _ready(record, top)
        return _state(record, top, end, like)
    except OSError as error:
        return None, f"it could not be saved ({error.strerror or error})"
    finally:
        lock.release()


def _state(record: Path, top: str, end: float, like: str | None) -> tuple[str | None, str | None]:
    keep, apart, size, why = _look(top, end)
    if why:
        return None, why
    own, index = record / "index", record / f"index-{secrets.token_hex(6)}"
    if shutil.disk_usage(record).free < FREE + (0 if own.exists() else size):
        return None, "this disk has too little free space"
    for name, (mode, mark) in entries(top, like).items() if like else ():
        if mode == LINK and int(mark[:2], 16) == CLOUD and name not in apart:
            with suppress(OSError):
                if _mark(CLOUD, os.lstat(os.path.join(top, name))) == mark:
                    apart[name] = mark
    kept = set(keep) - apart.keys()
    git = lambda *args, **more: at(record, *args, top=top, env={"GIT_INDEX_FILE": str(index)}, timeout=max(0.1, end - time.monotonic()), raw=True, **more)
    try:
        if own.exists():
            shutil.copy2(own, index)         # unchanged files are not read again
        had = _entries(git("ls-files", "-s", "-z").stdout) if own.exists() else {}
        gone = [n for n, (mode, mark) in had.items() if (mode == LINK or n not in kept) and apart.get(n) != mark]
        told = [f"0 {'0' * 40}\t{n}" for n in gone] + [f"{LINK} {mark}\t{n}" for n, mark in apart.items() if had.get(n) != (LINK, mark)]
        packs = [] if own.exists() or not _packs() else ["-c", "core.bigFileThreshold=1"]         # the first time all go into one file, three times as fast as one for each
        lines = lambda names: b"".join(os.fsencode(n) + b"\0" for n in names)
        done = told and git("update-index", "-z", "--index-info", data=lines(told)).returncode or git(*packs, "update-index", "--add", "--remove", "--replace", "-z", "--stdin", data=lines(sorted(kept))).returncode
        tree = "" if done else git("write-tree").stdout.decode().strip()
        if not tree:
            return None, "reading this folder takes too long" if time.monotonic() > end else "a file changed while it was read, or could not be read"
        os.replace(index, own)
        return tree, None
    finally:
        for left in (index, Path(f"{index}.lock")):
            left.unlink(missing_ok=True)


def _packs() -> bool:
    """Older ones would make a pack for each file."""
    found = re.search(r"(\d+)\.(\d+)", folders.start(os.sep, ["--version"], 15, None, None, False).stdout)
    return bool(found) and (int(found[1]), int(found[2])) >= (2, 37)


def _entries(listed: bytes) -> dict[str, tuple[str, str]]:
    """Name, mode and content of each line of `ls-files -s` and `ls-tree`."""
    out = {}
    for line in filter(None, listed.split(b"\0")):
        head, _, name = line.partition(b"\t")
        parts = head.decode().split(" ")
        out[os.fsdecode(name)] = (parts[0], parts[1] if len(parts[1]) == 40 else parts[2])
    return out


def entries(top: str, tree: str) -> dict[str, tuple[str, str]]:
    return _entries(git(top, "ls-tree", "-r", "-z", tree, raw=True, timeout=120).stdout)


def not_kept(top: str, tree: str) -> dict[str, str]:
    """What this state only names, and why."""
    return {name: reason(mark) for name, (mode, mark) in entries(top, tree).items() if mode == LINK}


# ---- the end of it ---------------------------------------------------------------------------------------------

def folder_of(record: Path) -> str:
    try:
        return (record / "folder").read_text()
    except OSError:
        return ""


def remove(record: Path) -> None:
    with _locks[str(record)]:
        shutil.rmtree(record, ignore_errors=True)


def empty(record: Path) -> None:
    """No state is needed any more, but since when it is kept stays known."""
    with _locks[str(record)]:
        for name in ("objects", "refs", "logs"):
            shutil.rmtree(record / name, ignore_errors=True)
        for name in ("index", "packed-refs", "tidy", "dropped"):
            (record / name).unlink(missing_ok=True)


def tidy(record: Path) -> int:
    """Remove the contents that no state names any more, and say how many bytes are left. One that was written just now may be about to be named."""
    with _locks[str(record)]:
        if (record / "dropped").exists():
            at(record, "repack", "-A", "-d", "-q", "--window=0", "--unpack-unreachable=1.hour.ago", timeout=600)
        at(record, "prune", "--expire=1.hour.ago", timeout=300)
        (record / "dropped").unlink(missing_ok=True)
        if at(record, "prune", "-n", "--expire=now", timeout=300).stdout:         # what was too new for it: next time
            (record / "dropped").touch(mode=0o600)
        (record / "tidy").touch(mode=0o600)
        return sum(f.stat().st_size for f in (record / "objects").rglob("*") if f.is_file())


def untidy(record: Path) -> bool:
    """Whether anything was kept or dropped since."""
    try:
        return (record / "dropped").exists() or (record / "index").stat().st_mtime > (record / "tidy").stat().st_mtime
    except OSError:
        return (record / "index").exists()
