"""How a project begins: a folder that is chosen from a list, a new and empty one, or one that is fetched from GitHub."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from ..system import config
from ..system.callers import OWNER
from ..system.routes import route
from . import folders, github
from .folders import refuse
from .pulls import told

MOST = 300
FETCH_S = 1200           # a large repository over a slow line
PRIVATE = {"Desktop", "Documents", "Downloads", "Movies", "Music", "Pictures", "Public"}     # macOS asks the person before anybody looks into these


def _branch(folder: Path) -> str | None:
    """The branch of a git repository as its HEAD says it, without starting git; "" when it is on none, None outside git."""
    at = folder / ".git"
    try:
        if at.is_file():                      # a separate copy: the file says where the rest is
            at = folder / at.read_text()[8:].strip()
        said = (at / "HEAD").read_text()
    except (OSError, UnicodeDecodeError):
        return None
    return said.strip().removeprefix("ref: refs/heads/") if said.startswith("ref: ") else ""


def _look(at: Path) -> Path:
    if not at.is_absolute() or not at.is_dir():
        raise refuse("bad_folder", f"{at} is not an existing folder.")
    reason = folders.blocked(str(at))
    if reason:
        raise refuse("folder_blocked", reason, 503, next=folders.BLOCKED_NEXT)
    return at


@route("GET", "/api/folders", "web", here=True)
def _list(call) -> dict:
    """The folders inside `at`, which is the home folder when nothing is said. Hidden ones are left out: they cannot be a project."""
    home = Path.home()
    at = _look(Path(os.path.abspath(Path(str(call.args.get("at") or home)).expanduser())))
    known = {os.path.realpath(Path(str(folder)).expanduser()): name for name, folder in config.load()["projects"].items()}

    def shown(path: Path, look: bool = True) -> dict:
        return {"name": path.name, "path": str(path), "branch": _branch(path) if look else None, "project": known.get(os.path.realpath(path))}
    try:
        with os.scandir(at) as entries:
            names = sorted((e.name for e in entries if not e.name.startswith(".") and e.is_dir() and (at != home or e.name != "Library")), key=str.casefold)
    except OSError as error:
        raise refuse("bad_folder", f"{at} cannot be read: {error.strerror}.") from None
    return {**shown(at), "home": str(home), "up": str(at.parent) if at.parent != at else None, "more": len(names) > MOST,
            "folders": [shown(at / n, at != home or n not in PRIVATE) for n in names[:MOST]]}


def _first(folder: str, name: str) -> None:
    """A repository with a first commit, because separate copies begin at one."""
    mine = [] if folders.git(folder, "config", "user.email").stdout.strip() else ["-c", "user.name=OpenTeam", "-c", "user.email=openteam@localhost"]
    for args in (["init", "-q", "-b", "main"], [*mine, "commit", "-q", "--allow-empty", "-m", f"Begin {name}"]):
        done = folders.git(folder, *args)
        if done.returncode:
            raise refuse("no_git", f"git could not begin the project: {(done.stderr or done.stdout).strip()[-300:]}")


def _fetch(repo: github.Repo, within: str, name: str) -> None:
    """Over https as the person that `gh` is signed in as; without `gh` what everybody may read."""
    args = ("clone", "-q", "--", f"https://{repo.host}/{repo.owner}/{repo.name}.git", name)
    try:
        done = github.git(within, repo, *args, timeout=FETCH_S)
    except github.Trouble as error:
        if error.kind != "missing":
            raise
        done = folders.git(within, *args, timeout=FETCH_S, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if not done.returncode:
        return
    low = done.stderr.lower()
    if any(w in low for w in ("not found", "could not read username", "authentication failed", "http 403", "error: 403", "error: 401")):
        raise refuse("not_found", f"GitHub does not show {repo.owner}/{repo.name} to you, or it does not exist.", 404,
                     next="Check the address. If it is private, run `gh auth login` in a terminal on this computer first.")
    if any(w in low for w in ("could not resolve host", "failed to connect", "timed out", "connection")):
        raise refuse("offline", "GitHub cannot be reached.", 503, next="Check the connection, then try again.")
    raise refuse("not_fetched", f"git could not fetch it: {github.last_words(done.stderr or done.stdout)}", 409)


def _meant(address: str) -> github.Repo:
    """`OWNER/REPO`, or an address as it is copied from the page on GitHub or from its button "Code"."""
    said = address.strip().removesuffix("/")
    short = re.fullmatch(rf"({github.NAME})/({github.NAME})", said)
    web = re.match(rf"(?:https://)?({github.HOST}\.[a-z]+/{github.NAME}/{github.NAME})(?:[/?#].*)?$", said)
    repo = github.Repo("github.com", short[1], short[2].removesuffix(".git")) if short else github.parse(f"https://{web[1]}" if web else said)
    if not repo:
        raise refuse("bad_address", "This is not the address of a repository.", next="It looks like https://github.com/OWNER/REPO, or just OWNER/REPO.")
    return repo


@route("POST", "/api/projects/new", "web", here=True)
def _new(call) -> dict:
    """A project in a new folder `name` inside the folder `within`: empty, or fetched `from` GitHub. What cannot be finished leaves nothing behind."""
    repo = _meant(str(call.args["from"])) if call.args.get("from") else None
    name = str(call.args.get("name") or (repo.name if repo else "")).strip()
    if not folders.NAME.fullmatch(name):
        raise refuse("bad_name", "A project name has up to 48 letters, digits, dots, - and _.")
    if name in config.load()["projects"]:
        raise refuse("bad_name", f"There is a project {name!r} already.")
    within = _look(Path(str(call.args.get("within") or "")).expanduser())
    folder = within / name
    try:
        folder.mkdir()
    except FileExistsError:
        raise refuse("bad_folder", f"There is a folder {name} in {within} already.", next="Take another name, or add that folder as it is.") from None
    except OSError as error:
        raise refuse("bad_folder", f"No folder can be made in {within}: {error.strerror}.") from None
    try:
        call.core._folder(OWNER, str(folder), None)              # the same rules as for any working folder
        with told():
            _fetch(repo, str(within), name) if repo else _first(str(folder), name)
        return folders.save(name, folder)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
