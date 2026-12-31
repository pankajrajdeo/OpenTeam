"""Where a skill can come from: a folder of this computer, a zip file, a folder on GitHub, or a text.

It is only read here, into memory and within limits. Links are left out, a path that leads outside stops everything, and nothing is
started. What was read waits under a key until the person has seen it and says yes, so what is kept is what was shown.
"""
from __future__ import annotations

import os
import re
import secrets
import stat
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from pathlib import Path, PurePosixPath
from typing import NamedTuple
from urllib.parse import quote, unquote, urlsplit

from ..system import outside

MAX_FILES = 300                 # of one skill
MAX_BYTES = 10_000_000          # of one skill, unpacked
MAX_SKILLS = 40                 # in one place
MAX_ENTRIES = 50_000            # in one zip file or below one folder
MAX_DOWNLOAD = 60_000_000
DOWNLOAD_S = 120
WAIT_S = 3600
HOSTS = ("github.com", "codeload.github.com")
LEFT_OUT = {".git", "__MACOSX", ".DS_Store", "__pycache__", "node_modules"}
PROGRAMS = {".sh", ".bash", ".zsh", ".fish", ".command", ".py", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl", ".php", ".lua", ".r", ".ps1", ".bat", ".cmd", ".exe", ".dll",
            ".dylib", ".so", ".jar", ".scpt", ".applescript", ".wasm", ".go", ".swift"}
MAGIC = (b"#!", b"\x7fELF", b"MZ", b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xca\xfe\xba\xbe")


class File(NamedTuple):
    data: bytes
    runs: bool = False          # it is marked as a program


class Found(NamedTuple):
    skills: dict[str, dict[str, File]]      # by the path of the folder
    links: int
    source: dict


class Trouble(Exception):
    """Told to the person as it is."""


def is_program(path: str, file: File) -> bool:
    return file.runs or file.data.startswith(MAGIC) or PurePosixPath(path).suffix.lower() in PROGRAMS


def warnings(files: dict[str, File]) -> list[str]:
    """What the person should know before saying yes to this skill: hidden characters in its texts (the preview could not show them), and
    sentences that aim at the agent. A skill is text that members follow, so it is held to the same eye as any text from outside."""
    seen, found, left = outside.Tidy("", 0), [], 1_000_000
    for path, file in files.items():
        if left > 0 and path.lower().endswith((".md", ".txt", ".markdown")) and not file.runs:
            text = file.data[:left].decode("utf-8", "replace")
            left -= len(text)
            one = outside.tidy(text)
            seen = outside.Tidy("", seen.hidden + one.hidden)
            found += [r for r in outside.steers(one.text) if r not in found]
    return outside.notes(seen, found, kept=True)


def _inside(name: str) -> str:
    """A path in the skill. One that leads elsewhere is no slip but an attack or a damaged file, so nothing of it is taken."""
    parts = name.split("/")
    if not name or len(name) > 300 or len(parts) > 16 or "\\" in name or re.search(r"[\x00-\x1f\x7f]", name) or name.startswith("/") \
            or any(p in ("", ".", "..") or len(p) > 200 for p in parts) or re.match(r"[A-Za-z]:", name):
        raise Trouble("A file in it has a path that leads outside the skill, so nothing was taken.")
    return name


def _roots(names) -> list[str]:
    """The folders with a SKILL.md, without those inside another one."""
    found = sorted({str(PurePosixPath(n).parent) for n in names if PurePosixPath(n).name == "SKILL.md"}, key=lambda p: (p.count("/"), p))
    out: list[str] = []
    for root in ("" if r == "." else r for r in found):
        if not any(o == "" or root.startswith(o + "/") for o in out):
            out.append(root)
    if not out:
        raise Trouble("There is no SKILL.md in it. A skill is a folder with a file of this name.")
    if len(out) > MAX_SKILLS:
        raise Trouble(f"There are more than {MAX_SKILLS} skills in it. Choose the folder of the one you want.")
    return out


def _sorted(names, read) -> dict[str, dict[str, File]]:
    """The files of each skill. `read(name, limit)` gives a File, or None for a link."""
    out = {}
    for root in _roots(names):
        mine = [n for n in names if (not root or n.startswith(root + "/")) and not LEFT_OUT & set(n.split("/"))]
        if len(mine) > MAX_FILES:
            raise Trouble(f"A skill may have at most {MAX_FILES} files. This one has {len(mine)}.")
        files, left = {}, MAX_BYTES
        for name in mine:
            path = _inside(name[len(root) + 1:] if root else name)
            file = read(name, left)
            if file is None:
                continue
            left -= len(file.data)
            if left < 0:
                raise Trouble(f"A skill may have at most {MAX_BYTES // 1_000_000} MB.")
            if any(path.casefold() == p.casefold() for p in files):
                raise Trouble("Two files in it have the same name, so nothing was taken.")
            files[path] = file
        if "SKILL.md" in files:
            out[root] = files
    if not out:
        raise Trouble("Its SKILL.md is only a link. Choose the folder where the file itself is.")
    return out


# ---- a folder ---------------------------------------------------------------------------------------------

def folder(path) -> Found:
    top = Path(str(path or "")).expanduser()
    if not str(path or "").strip() or not top.is_absolute() or not top.is_dir():
        raise Trouble("There is no such folder. Give its whole path.")
    names, links, seen = [], 0, 0
    for at, below, files in os.walk(top, followlinks=False):
        depth = len(Path(at).relative_to(top).parts)
        links += sum(os.path.islink(os.path.join(at, d)) for d in below)
        below[:] = sorted(d for d in below if d not in LEFT_OUT and depth < 15)
        seen += len(files) + len(below)
        if seen > MAX_ENTRIES:
            raise Trouble("This folder is too large. Choose the folder of the skill itself.")
        names += [str(PurePosixPath(os.path.relpath(os.path.join(at, f), top))) for f in sorted(files)]

    def read(name, limit):
        nonlocal links
        try:
            with open(os.open(top / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as file:
                mode = os.fstat(file.fileno()).st_mode
                return File(file.read(limit + 1), bool(mode & 0o100)) if stat.S_ISREG(mode) else None
        except OSError:
            if (top / name).is_symlink():
                links += 1
                return None
            raise Trouble(f"{name} could not be read.") from None
    skills = _sorted(names, read)
    return Found(skills, links, {"from": "folder", "path": str(top)})


# ---- a zip file -------------------------------------------------------------------------------------------

def _unzipped(file, below: str = "") -> tuple[dict, int, str]:
    """(skills, links, the comment). `below`: only what is in this folder of it."""
    links = 0
    try:
        with zipfile.ZipFile(file) as package:
            infos = package.infolist()
            if len(infos) > MAX_ENTRIES:
                raise Trouble("There are too many files in it.")
            here = {i.filename[len(below):]: i for i in infos if i.filename.startswith(below) and not i.is_dir()}

            def read(name, limit):
                nonlocal links
                info = here[name]
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    links += 1
                    return None
                if info.flag_bits & 1:
                    raise Trouble("It is locked with a password. Unpack it yourself, and add the folder.")
                with package.open(info) as part:       # what it says about its size is not believed
                    return File(part.read(limit + 1), bool(mode & 0o100))
            return _sorted(list(here), read), links, package.comment.decode("ascii", "replace")
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError, RuntimeError, OSError, ValueError):
        raise Trouble("This is no zip file, or it is damaged.") from None


def zipped(file, name: str) -> Found:
    skills, links, _ = _unzipped(file)
    return Found(skills, links, {"from": "zip", "name": name[:200]})


# ---- GitHub ----------------------------------------------------------------------------------------------

def _parsed(address) -> tuple[str, str, list[str]]:
    """(owner, repository, what follows after tree/ or blob/)."""
    text = str(address or "").strip()
    parts = urlsplit(text if "://" in text else "https://" + text)
    words = [unquote(w) for w in parts.path.split("/") if w]
    if parts.scheme != "https" or parts.netloc.lower() not in ("github.com", "www.github.com") or len(words) < 2 or not re.fullmatch(r"[A-Za-z0-9-]{1,39}", words[0]) \
            or not re.fullmatch(r"[\w.-]{1,100}", words[1]) or words[1] in (".", "..") or (len(words) > 2 and (words[2] not in ("tree", "blob") or len(words) < 4)):
        raise Trouble("Give the address of a folder on GitHub, such as https://github.com/OWNER/REPOSITORY/tree/main/skills/review.")
    rest = words[3:]
    if any(w in (".", "..") or re.search(r"[\x00-\x1f\\?#]", w) for w in rest):
        raise Trouble("This address could not be read.")
    if len(words) > 2 and words[2] == "blob":
        rest = rest[:-1]
    return words[0], words[1].removesuffix(".git"), rest


class _OnlyGitHub(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, address):
        parts = urlsplit(address)
        return super().redirect_request(request, fp, code, message, headers, address) if parts.scheme == "https" and parts.netloc in HOSTS else None


def _download(address: str):
    """The file, or None when there is none at this address."""
    until, size = time.monotonic() + DOWNLOAD_S, 0
    try:
        with urllib.request.build_opener(_OnlyGitHub).open(urllib.request.Request(address, headers={"User-Agent": "openteam"}), timeout=30) as reply:
            out = tempfile.TemporaryFile()
            while part := reply.read(1 << 16):
                size += len(part)
                if size > MAX_DOWNLOAD:
                    raise Trouble(f"The repository has more than {MAX_DOWNLOAD // 1_000_000} MB. Download the folder yourself, and add it from this computer.")
                if time.monotonic() > until:
                    raise Trouble("GitHub took too long. Try again later.")
                out.write(part)
            return out
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise Trouble("GitHub sent the request to another address, so it was stopped." if error.code in (301, 302, 303, 307, 308)
                      else "GitHub does not take more requests now. Try again later." if error.code in (403, 429) else f"GitHub answered with the error {error.code}. Try again later.") from None
    except OSError as error:
        raise Trouble(f"GitHub could not be reached: {getattr(error, 'reason', None) or error}") from None


def github(address, ref: str | None = None, path: str | None = None) -> Found:
    """`ref` and `path` when they are known from the last time; else the address says them, and a name of a branch may hold a slash."""
    owner, repo, rest = _parsed(address)
    ways = [(ref, path or "")] if ref else [("/".join(rest[:n]), "/".join(rest[n:])) for n in range(1, min(len(rest), 4) + 1)] or [("HEAD", "")]
    for ref, path in ways:
        file = _download(f"https://codeload.github.com/{owner}/{repo}/zip/{quote(ref)}")
        if file:
            break
    else:
        raise Trouble("There is nothing at this address that is open to everyone. Check it, or download the folder and add it from this computer.")
    with file:
        try:
            with zipfile.ZipFile(file) as package:
                top = package.namelist()[0].split("/")[0]
        except (zipfile.BadZipFile, IndexError):
            raise Trouble("GitHub did not send a zip file. Try again later.") from None
        skills, links, commit = _unzipped(file, f"{top}/{path}/" if path else f"{top}/")
    return Found(skills, links, {"from": "github", "url": f"https://github.com/{owner}/{repo}", "ref": ref, "path": path,
                                 "commit": commit if re.fullmatch(r"[0-9a-f]{40}", commit) else None})


# ---- a text ------------------------------------------------------------------------------------------------

def written(text, name=None, about=None) -> Found:
    """A whole SKILL.md as it was pasted, or its text with a name and what it is for."""
    text = str(text or "").replace("\r\n", "\n").strip() + "\n"
    if len(text) > 200_000 or not text.strip():
        raise Trouble("Write what the member should do, in at most 200,000 characters.")
    if not text.startswith("---\n"):
        plain = [" ".join(str(v or "").split()) for v in (name, about)]
        if not all(plain):
            raise Trouble("Give the skill a name, and say what it is for. Members choose it by that.")
        about = plain[1] if re.match(r"\w", plain[1]) and not re.search(r": |:$| #", plain[1]) else '"' + plain[1].replace("\\", "/").replace('"', "'") + '"'   # YAML
        text = f"---\nname: {plain[0]}\ndescription: {about}\n---\n\n{text}"
    return Found({"": {"SKILL.md": File(text.encode())}}, 0, {"from": "text"})


# ---- what waits for the person's yes ---------------------------------------------------------------------------

_waiting: dict[str, tuple[float, Found]] = {}
_lock = threading.Lock()


def hold(found: Found) -> str:
    with _lock:
        for key in [k for k, (until, _) in _waiting.items() if until < time.time()] + list(_waiting)[:-3]:
            _waiting.pop(key, None)
        key = secrets.token_urlsafe(18)
        _waiting[key] = (time.time() + WAIT_S, found)
    return key


def held(key) -> Found:
    with _lock:
        until, found = _waiting.get(str(key)) or (0, None)
    if not found or until < time.time():
        raise Trouble("This took too long, or OpenTeam was started again. Look at the skill once more.")
    return found
