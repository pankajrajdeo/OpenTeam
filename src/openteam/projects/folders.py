"""Projects: the folders that agents work in, their branches, separate copies of them, and what changed there."""
from __future__ import annotations

import errno
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from ..system import config, unit
from ..system.callers import OWNER, refuse
from ..system.routes import route

MAX_DIFF = 400_000
LISTED = 200                     # files that are named as not kept
NAME = re.compile(r"[A-Za-z0-9][\w.\-]{0,47}")


# Settings that name a program. In a repository's own configuration an agent, or whoever made the folder, could have put one.
NAMES_A_PROGRAM = (r"^(filter\..+\.(clean|smudge|process|required)|merge\..+\.driver|hook\..+\.command|remote\..+\.(uploadpack|vcs)|core\.(sshcommand|askpass)|"
                   r"credential\.(.+\.)?helper|lfs\.(extension|customtransfer|standalonetransferagent).*)$")
LFS = re.compile(r"git-lfs (clean|smudge|filter-process)( --skip)?( -- %f)?")
QUIET = [x for setting in ("core.hooksPath=/dev/null", "core.fsmonitor=false", "commit.gpgSign=false", "merge.verifySignatures=false", "log.showSignature=false",
                           "gpg.program=false", "gc.auto=0", "maintenance.auto=false", "submodule.recurse=false", "diff.ignoreSubmodules=dirty") for x in ("-c", setting)]


_found: list = ["", 0.0]         # git, and when it was looked for in vain


def _program() -> str:
    """On a Mac /usr/bin/git only looks for the real one, each time, and that takes longer than most of what is asked of it. Where there is
    none it opens a dialog of the system, so it is not started then. Empty: no git, which may change while OpenTeam runs."""
    if _found[0] or time.monotonic() < _found[1]:
        return _found[0]
    real = shutil.which("git") or ""
    if sys.platform == "darwin" and real == "/usr/bin/git":
        ask = lambda *args: subprocess.run(args, capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL).stdout.strip()
        try:
            real = ask("xcode-select", "-p") and (ask("xcrun", "--find", "git") or real)
        except (OSError, subprocess.SubprocessError):
            pass
    _found[:] = real, time.monotonic() + 30
    return real


def has_git() -> bool:
    return bool(_program())


def needs_apple_tools() -> bool:
    """Is this a Mac without git, which Apple's command line tools would bring?"""
    return sys.platform == "darwin" and not has_git()


def _without_programs(cwd: str, writes: bool) -> dict | None:
    """The environment in which git uses the programs of the user's own configuration and none of the repository's. A filter
    that is left out makes a command that `writes` fail: without it, git would save or bring back the wrong content."""
    try:
        listed = subprocess.run([_program(), "-C", cwd, "config", "--show-scope", "-z", "--get-regexp", NAMES_A_PROGRAM], capture_output=True, text=True,
                                errors="surrogateescape", timeout=15, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    if listed.returncode not in (0, 1):      # 1: there are none
        return None
    fields = listed.stdout.split("\0")
    # The git of Apple calls the scope of its own settings "unknown".
    found = [(scope not in ("local", "worktree"), *entry.partition("\n")[::2]) for scope, entry in zip(fields[::2], fields[1::2])]
    users = {key: value for mine, key, value in found if mine}
    theirs = [(key, value) for mine, key, value in found if not mine]
    lfs = not any(not key.startswith(("filter.", "merge.", "hook.")) for key, _ in theirs)      # else git-lfs would start one of them
    now: dict[str, str] = {}
    for key, value in theirs:
        kind, last = key.split(".")[0], key.rsplit(".", 1)
        if kind == "filter" and last[1] != "required" and users.get(key) != value and not (lfs and key.startswith("filter.lfs.") and LFS.fullmatch(value)):
            now |= {key: users.get(key, ""), **({} if key in users else {f"{last[0]}.required": "true" if writes else "false"})}
        elif kind == "merge":
            now[key] = users.get(key, "git merge-file %A %O %B")         # what git does itself
        elif kind == "hook":
            now[f"{last[0]}.enabled"] = "false"
    if not lfs:
        now |= {f"filter.lfs.{part}": "" for part in ("clean", "smudge", "process")} | {"filter.lfs.required": "true" if writes else "false"}
    count = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
    pairs = {f"GIT_CONFIG_{word}_{n}": text for n, pair in enumerate(now.items(), count) for word, text in zip(("KEY", "VALUE"), pair)}
    return {**pairs, "GIT_CONFIG_COUNT": str(count + len(now)), "GIT_ALLOW_PROTOCOL": "https:http:ssh" if lfs else "none"}


NAMED = {"user.name": "OpenTeam", "user.email": "openteam@localhost"}


def git(cwd: str, *args, timeout: float = 30, env=None, data=None, raw: bool = False) -> subprocess.CompletedProcess:
    """Run git without any program that the repository itself names: hooks, filters, comparisons, signatures and pagers. `data` is what it
    reads; with `raw` that and its output are bytes, as a file is."""
    at = 0
    while args[at] == "-c":
        at += 2
    does = args[at]
    if does == "diff":
        args = (*args[:at + 1], "--no-ext-diff", "--no-textconv", "--ignore-submodules=dirty", *args[at + 1:])
    elif does == "status":
        args = (*args[:at + 1], "--ignore-submodules=dirty", *args[at + 1:])
    if does in ("status", "diff", "add", "commit", "merge", "restore", "reset", "worktree", "update-index"):       # the others read no file of the folder
        safe = _without_programs(cwd, does in ("add", "restore"))
        if safe is None:                 # rather nothing than a program we know nothing of
            return subprocess.CompletedProcess(args, 1, b"" if raw else "", "The configuration of this repository could not be read.")
        env = {**(env or os.environ), **safe}
    if does in ("commit", "merge", "commit-tree"):      # git records nothing without a name, and not everybody has told it one
        args = (*(part for key, own in NAMED.items() if not git(cwd, "config", key).stdout.strip() for part in ("-c", f"{key}={own}")), *args)
    return start(cwd, args, timeout, env, data, raw)


def start(cwd: str, args, timeout: float, env, data, raw: bool) -> subprocess.CompletedProcess:
    try:
        return subprocess.run([_program(), "--no-optional-locks", "--no-pager", *QUIET, "-C", cwd, *args], capture_output=True, timeout=timeout, env=env,
                              **({} if raw else {"text": True, "errors": "replace"}), **({"stdin": subprocess.DEVNULL} if data is None else {"input": data}))
    except (OSError, subprocess.SubprocessError) as error:
        return subprocess.CompletedProcess(args, 1, b"" if raw else "", str(error))


def add(folder: str, env=None, timeout: float = 120, without=()) -> subprocess.CompletedProcess:
    """Put every change into the index. First files that only look changed are settled, so that a filter that is left out stops only real changes."""
    git(folder, "update-index", "-q", "--refresh", env=env, timeout=timeout)
    return git(folder, "add", "-A", ":/", *(f":(top,exclude,literal){name}" for name in without), env=env, timeout=timeout)


def copies() -> Path:
    """Not in ~/.openteam: OpenTeam's keys are there, and agents get to work in these folders."""
    return config.home() / "copies" if os.environ.get("OPENTEAM_HOME") else Path.home() / "OpenTeam copies"


def is_copy(folder: str) -> bool:
    return Path(folder).is_relative_to(copies().resolve())


def branches(folder: str) -> dict:
    """The branches of a project, the latest first, and the one it usually is on; empty when it is no git repository."""
    listed = git(folder, "for-each-ref", "--sort=-committerdate", "--count=200", "--format=%(refname:short)", "refs/heads")
    if listed.returncode:
        return {"git": False, "current": None, "usual": None, "branches": [], "changed": 0}
    now = git(folder, "branch", "--show-current").stdout.strip()
    changed = git(folder, "status", "--porcelain", "-z", "--no-renames").stdout
    names = listed.stdout.split()
    remote = git(folder, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").stdout.strip().removeprefix("origin/")
    usual = next((b for b in (remote, "main", "master") if b in names), names[0] if len(names) == 1 else None)
    return {"git": True, "current": now or None, "usual": usual, "branches": names, "changed": len(changed.strip("\0").split("\0")) if changed else 0}


def make_copy(folder: str, base: str | None, title: str, start: str | None = None, name: str | None = None, own: bool = False) -> tuple[str, str, str]:
    """A separate copy (git worktree) of the project on a new branch. Returns its folder, the branch and the base. With `start` it
    begins there, and `base` is only what it is compared with; `own` says that this start is the person's own work."""
    state = branches(folder)
    if not state["git"]:
        raise refuse("no_git", "This project is not a git repository, so there can be no separate copy.", next="Work in the folder itself.")
    base = base or state["current"] or "HEAD"
    if base != "HEAD" and not start and base not in state["branches"]:
        raise refuse("unknown_branch", f"There is no branch {base!r}.", 404, allowed=state["branches"][:30])
    top = Path(git(folder, "rev-parse", "--show-toplevel").stdout.strip()).resolve()
    words = "-".join(re.findall(r"[a-z0-9]+", title.lower())[:5])[:40].strip("-") or "task"
    branch = f"{name or 'openteam/' + words}-{secrets.token_hex(2)}"
    if base == "HEAD":     # no branch is checked out: keep the commit, or "what changed" would compare the copy with itself
        base = git(folder, "rev-parse", "HEAD").stdout.strip() or base
    target = copies() / f"{top.name}-{branch.partition('/')[2].replace('/', '-')}"
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    done = git(str(top), "worktree", "add", "-b", branch, "--", str(target), start or base, timeout=300)
    if done.returncode:
        raise refuse("copy_failed", f"git could not make the copy: {done.stderr.strip()[-300:]}")
    inside = target.resolve() / Path(folder).resolve().relative_to(top)     # the project may be a part of a repository
    inside.mkdir(parents=True, exist_ok=True)
    if own or not start:          # the files of the person that git does not know do not belong beside somebody else's code
        _bring(top, target)
    return str(inside), branch, base


def _bring(top: Path, target: Path) -> None:
    """A copy has only what is committed. Ignored files that the project names in .worktreeinclude are copied too."""
    try:
        wanted = (top / ".worktreeinclude").read_text().splitlines()
    except OSError:
        return
    patterns = [w.strip() for w in wanted if w.strip() and not w.strip().startswith("#")]
    if not patterns:
        return
    ignored = git(str(top), "ls-files", "-o", "-i", "-z", "--exclude-standard").stdout.split("\0")
    named = set(git(str(top), "ls-files", "-o", "-i", "-z", *(f"--exclude={p}" for p in patterns)).stdout.split("\0"))
    for name in [n for n in ignored if n and n in named][:500]:
        source, goal = top / name, target / name
        if source.is_file() and not source.is_symlink() and source.stat().st_size < 50_000_000:
            goal.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, goal)


def top_of(folder: str) -> str:
    """The top of the git repository that this folder is in; empty when it is in none."""
    return git(folder, "rev-parse", "--show-toplevel").stdout.strip()


# ---- the state of all files ------------------------------------------------------------------------------------

LARGE = 200_000_000      # bytes of files that git does not know: with more, the state is not saved


def files_tree(folder: str) -> str | None:
    """The state of all files, uncommitted and new ones included, as the id of a git tree. None: no git, or too much to read."""
    return state(folder)[0]


def state(folder: str, seconds: float = 120) -> tuple[str | None, str | None]:
    """The same, and why there is none."""
    top, began, size, inner = git(folder, "rev-parse", "--show-toplevel").stdout.strip(), time.monotonic(), 0, []
    if not top:
        return None, "it is not a git repository"
    for name in filter(None, git(top, "ls-files", "-o", "--exclude-standard", "-z").stdout.split("\0")):
        if name.endswith("/"):               # a repository in this one: git would keep its name, not its files
            inner.append(name)
            continue
        try:
            size += os.lstat(os.path.join(top, name)).st_size
        except OSError:
            pass
        if size > LARGE:
            return None, "the folder holds too many new files to save"
    index = config.home() / "run" / f"index-{secrets.token_hex(6)}"
    index.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    env = {**os.environ, "GIT_INDEX_FILE": str(index)}
    try:
        own = Path(git(top, "rev-parse", "--path-format=absolute", "--git-path", "index").stdout.strip())
        if own.is_file():
            shutil.copy2(own, index)         # unchanged files are not read again
        if add(top, env, seconds, inner).returncode:
            return None, "the folder is too large to save each time" if time.monotonic() - began > seconds else "git could not save the files"
        return git(top, "write-tree", env=env).stdout.strip() or None, "git could not save the files"
    finally:
        index.unlink(missing_ok=True)


def remove_copy(folder: str, branch: str) -> dict:
    """Remove a separate copy. Its branch stays when it holds commits; changes that were not committed must be gone or saved first."""
    if not is_copy(folder):
        raise refuse("invalid", "This conversation works in the project's own folder.")
    top = git(folder, "rev-parse", "--show-toplevel").stdout.strip()
    main = git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()
    if git(folder, "status", "--porcelain").stdout.strip():
        raise refuse("not_saved", "This copy has changes that are not committed.", 409, next="Save them on the branch first, or discard them.")
    done = git(str(Path(main).parent), "worktree", "remove", top)
    if done.returncode:
        raise refuse("copy_failed", done.stderr.strip()[-300:])
    return {"removed": folder, "branch": branch}


# ---- the list of projects --------------------------------------------------------------------------------------

def save(name, folder, was=None) -> dict:
    """Add a project to the page's own list. Those in config.toml are changed there."""
    name = str(name or "").strip()
    if not NAME.fullmatch(name):
        raise refuse("bad_name", "A project name has up to 48 letters, digits, dots, - and _.")
    path = Path(str(folder or "")).expanduser()
    if not path.is_absolute() or not path.is_dir():
        raise refuse("bad_folder", f"{folder} is not an existing folder.")
    known = config.projects_file()
    if name in config.load()["projects"] and name != was:
        raise refuse("bad_name", f"There is a project {name!r} already.")
    known[name] = {**(known.pop(was, None) or known.get(name) or {}), "folder": str(path)}
    config.write_private(config.home() / "projects.json", json.dumps(known, indent=1))
    return {"name": name, "folder": str(path)}


@route("POST", "/api/projects", "owner", "web", here=True)
def _save(call):
    path = Path(str(call.args.get("folder") or "")).expanduser()
    if path.is_absolute():
        call.core._folder(OWNER, str(path), None)      # the same rules as for any working folder
    was, made = call.args.get("was"), save(call.args.get("name") or path.name, path, call.args.get("was"))
    if was and was != made["name"]:
        call.core.tasks.moved(was, made["name"])
    return made


@route("POST", "/api/projects/([^/]+)/delete", "owner", "web", here=True)
def _delete(call, name):
    known = config.projects_file()
    if not known.get(name, {}).get("folder"):
        raise refuse("not_found", f"{name!r} is not in the page's list. Projects in config.toml are removed there.", 404)
    del known[name]
    config.write_private(config.home() / "projects.json", json.dumps(known, indent=1))
    call.core.tasks.moved(name, None)
    return {"removed": name}


@route("POST", "/api/choose-folder", "owner", "web", here=True)
def _choose(call):
    """The system's own dialog, on the screen of this computer."""
    asks = "Which folder holds the skill?" if call.args.get("for") == "skill" else "Which folder may the team work in?"
    if sys.platform != "darwin":
        return {"folder": _linux_dialog(asks)}
    done = subprocess.run(["/usr/bin/osascript", "-e", 'tell application "System Events" to activate', "-e",
                           f'POSIX path of (choose folder with prompt "{asks}")'],
                          capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
    return {"folder": done.stdout.strip().rstrip("/") or None}


def _linux_dialog(asks: str) -> str | None:
    """With zenity (GNOME) or kdialog (KDE), whichever is there."""
    env = unit.desktop_env()
    found = {"zenity": shutil.which("zenity"), "kdialog": shutil.which("kdialog")}
    order = ("kdialog", "zenity") if "KDE" in env.get("XDG_CURRENT_DESKTOP", "") else ("zenity", "kdialog")
    name = next((n for n in order if found[n]), None)
    if not name or not unit.desktop():
        raise refuse("not_available", "Type the path of the folder. A dialog needs a desktop with zenity or kdialog.")
    args = (["--file-selection", "--directory", f"--title={asks}"] if name == "zenity"
            else ["--title", asks, "--getexistingdirectory", str(Path.home())])
    done = subprocess.run([found[name], *args], env=env, capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
    return done.stdout.strip().rstrip("/") or None if done.returncode == 0 else None


@route("POST", "/api/settings-file/show", "owner", "web", here=True)
def _show_settings(call):
    """Shows config.toml in Finder, or the folder it belongs in while there is none."""
    from . import opening  # it builds on this module

    file = config.path()
    if not opening.can_open() or (opening.show(file) if file.is_file() else opening._run(opening.OPEN, str(file.parent))):
        raise refuse("not_available", f"The settings file is {file}.")
    return {}


@route("POST", "/api/projects/([^/]+)/allow", "web", here=True)
def _allow(call, name):
    """The person at this computer lets the team change files of a project from the page for some hours, or ends that."""
    hours = call.args.get("hours")
    if hours == 0:
        return {"ended": call.core.revoke(name, "web")}
    if not isinstance(hours, (int, float)) or not 0 < hours <= 24:
        raise refuse("invalid", "`hours` must be more than 0 and at most 24.")
    return call.core.grant(name, "web", True, hours)


@route("GET", "/api/projects/([^/]+)/branches", "owner", "web")
def _branches(call, name):
    from . import github  # it imports this module
    folder, _ = call.core._folder(call.p, None, name)
    repo = github.parse(git(folder, "config", "--get", "remote.origin.url").stdout.strip())
    return {**branches(folder), "web": f"https://{repo.full}" if repo and repo.host == "github.com" else None}


# ---- the state of a folder -------------------------------------------------------------------------------------

def _git(cwd: str, *args) -> str | None:
    done = git(cwd, *args, timeout=15)
    return done.stdout if done.returncode == 0 else None


def tree(cwd: str) -> dict:
    """HEAD and the state of every changed file; empty outside a git repository."""
    # every new file by its name: a folder as one entry would hide edits inside it, and undo would put back the whole folder
    status = _git(cwd, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all")
    if status is None:
        return {}
    top = (_git(cwd, "rev-parse", "--show-toplevel") or cwd).strip()
    files = {}
    for line in filter(None, status.split("\0")):
        try:
            info = (Path(top) / line[3:]).stat()
            files[line[3:]] = f"{line[:2]} {info.st_size} {info.st_mtime_ns}"
        except OSError:
            files[line[3:]] = line[:2]
    return {"head": (_git(cwd, "rev-parse", "HEAD") or "").strip(), "files": files}


def tree_changes(cwd: str, before: dict, after: dict) -> list[str]:
    """Names of the files that differ between two states, commits included."""
    if not before or not after or before == after:
        return []
    names = {n for n in before["files"].keys() | after["files"].keys()
             if before["files"].get(n) != after["files"].get(n)}
    if before["head"] != after["head"]:
        between = _git(cwd, "diff", "--name-only", "-z", before["head"], after["head"], "--") if before["head"] else None
        names.update(filter(None, (between or "").split("\0")))
        names.add(f"(HEAD moved from {before['head'][:9] or 'nothing'} to {after['head'][:9]})")
    return sorted(names)


_probes: dict[str, tuple[threading.Thread, list]] = {}


def blocked(folder: str, seconds: float = 3) -> str | None:
    """Why this process cannot read a folder, or None. While macOS shows its permission prompt, opening a folder
    such as Desktop does not return at all, so a thread tries it; one that still waits is asked again."""
    thread, found = _probes.get(folder) or (None, [])
    if not thread or not thread.is_alive():
        found = []

        def probe():
            try:
                with os.scandir(folder) as entries:
                    next(entries, None)
                found.append(None)
            except OSError as error:
                found.append(error)
        thread = threading.Thread(target=probe, daemon=True)
        _probes[folder] = thread, found
        thread.start()
    thread.join(seconds)
    if not found:
        return (f"macOS has not let OpenTeam read {folder} yet. It is probably asking you now: click Allow in the question that names OpenTeam."
                if sys.platform == "darwin" else f"The system does not let OpenTeam read {folder} yet.")
    if isinstance(found[0], FileNotFoundError):
        return f"The folder {folder} is not there any more."
    if found[0] and found[0].errno == errno.EPERM and sys.platform == "darwin":      # a file's own rights give EACCES
        return f"macOS has not allowed OpenTeam to read {folder}."
    return f"OpenTeam may not read {folder}: {found[0].strerror}." if found[0] else None


def macos_decides(reason: str | None) -> bool:
    """Is that a permission that the person gives in System Settings?"""
    return bool(reason) and reason.startswith("macOS ")


BLOCKED_NEXT = ("The user has to click Allow in that question, or switch the folder on for OpenTeam in System Settings > "
                "Privacy & Security > Files and Folders. Then try again. Do not work around it.")


def _files(cwd: str, most: int = 300) -> list[str]:
    listed = _git(cwd, "ls-files", "-co", "--exclude-standard")
    if listed is not None:
        files = listed.splitlines()
    else:
        files = []
        for folder, folders, names in os.walk(cwd):
            folders[:] = sorted(f for f in folders if not f.startswith("."))
            files += [os.path.relpath(os.path.join(folder, n), cwd) for n in sorted(names) if not n.startswith(".")]
            if len(files) > 10 * most:
                break
    return files[:most] + ([f"... and {len(files) - most} more"] if len(files) > most else [])


def _names(items: list[str], most: int = 30) -> str:
    return ", ".join(items[:most]) + (f" and {len(items) - most} more" if len(items) > most else "")


def _same(a: Path, b: Path) -> bool:
    """The same folder, whatever the spelling: macOS ignores letter case and has aliases such as /System/Volumes/Data."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


# ---- what changed ----------------------------------------------------------------------------------------------

def diff(folder: str, base: str, names: list[str] | None = None) -> dict:
    """The files that differ from `base`, each with its patch. New files that git does not know yet are included."""
    top = git(folder, "rev-parse", "--show-toplevel").stdout.strip()
    within = str(Path(folder).resolve().relative_to(Path(top).resolve())) if top else "."
    limit = ["--", *(names or [within])]
    counted = git(top or folder, "diff", "--no-renames", "--numstat", "-z", base, *limit)
    if counted.returncode:
        return {"files": [], "cut": False}
    files, used, cut = [], 0, False
    for line in filter(None, counted.stdout.split("\0")):
        added, removed, name = line.split("\t", 2)
        patch = "" if used > MAX_DIFF else git(top, "diff", "--no-renames", base, "--", name).stdout
        used += len(patch)
        cut = cut or used > MAX_DIFF
        files.append({"name": name, "added": int(added) if added.isdigit() else None, "removed": int(removed) if removed.isdigit() else None,
                      "patch": patch[:MAX_DIFF], "new": "\nnew file mode" in patch[:300], "gone": "\ndeleted file mode" in patch[:300]})
    known = {f["name"] for f in files}
    fresh = git(top, "ls-files", "-o", "--exclude-standard", "-z", "--", within if names is None else ".").stdout.split("\0")
    for name in [n for n in fresh if n and n not in known and (names is None or n in names)][:200]:
        path = Path(top) / name
        try:
            data = b"" if path.is_symlink() or path.stat().st_size > 200_000 else path.read_bytes()
        except OSError:
            continue
        lines = [] if b"\0" in data else data.decode("utf-8", "replace").splitlines()
        used += len(data)
        cut = cut or used > MAX_DIFF
        files.append({"name": name, "added": len(lines) or None, "removed": 0 if lines else None, "new": True, "gone": False,
                      "patch": f"@@ -0,0 +1,{len(lines)} @@\n" + "\n".join("+" + x for x in lines) if lines and used <= MAX_DIFF else ""})
    return {"files": sorted(files, key=lambda f: f["name"]), "cut": cut}


def between(top: str, a: str, b: str, differ: dict[str, tuple], git=git) -> dict:
    """The same between two states, for these files: what each is in `a` and in `b`, or None. One that is no text has no patch."""
    files, used = [], 0
    for name, n in counts(top, a, b, git).items():
        if name in differ:
            patch = "" if used > MAX_DIFF or n["added"] is None else git(top, "diff", "--no-ext-diff", "--no-textconv", "--no-renames", a, b, "--", f":(literal){name}").stdout
            used += len(patch)
            files.append({"name": name, **n, "patch": patch[:MAX_DIFF], "new": not differ[name][0], "gone": not differ[name][1]})
    return {"files": sorted(files, key=lambda f: f["name"]), "cut": used > MAX_DIFF}


def counts(top: str, a: str, b: str, git=git) -> dict[str, dict]:
    """The files that differ between two states, with the lines added and removed; None where these are not counted."""
    rows = [line.split("\t", 2) for line in git(top, "diff", "--no-renames", "--numstat", "-z", a, b, timeout=120).stdout.split("\0") if line]
    return {name: {"added": int(added) if added.isdigit() else None, "removed": int(removed) if removed.isdigit() else None} for added, removed, name in rows}


def changed(cwd: str, before: dict, after: dict) -> list[str]:
    return [n for n in tree_changes(cwd, before, after) if not n.startswith("(HEAD moved")]


def shown(core, room: dict, run_id: int = 0) -> dict:
    """What the changes panel shows: the files that a run changed, compared with the commit it began from. Without one:
    everything not committed, or for a separate copy everything since it was made. Each file comes with its parts."""
    from ..crew import orders  # it builds on this module
    here = branches(room["cwd"]) if Path(room["cwd"]).is_dir() else {"git": False, "current": None}
    out = {"git": here["git"], "branch": here["current"], "base": room["base"], "copy": is_copy(room["cwd"]), "files": [], "cut": False}
    if not here["git"]:
        return _shown_plain(core, room, run_id, out)
    out["top"] = top = git(room["cwd"], "rev-parse", "--show-toplevel").stdout.strip()
    if run_id:
        run = core.reading.pick(room["id"], run_id)
        found = core.states.of_run(room["cwd"], run)
        out["undo"] = bool(found["saved"] and found["names"] and run["state"] not in ("queued", "running", "needs_input"))
    else:
        base = room.get("start") or (git(room["cwd"], "merge-base", room["base"], "HEAD").stdout.strip() if out["copy"] and room["base"] else "HEAD")
        found = diff(room["cwd"], base or "HEAD")
        out["mine"] = core.states.mine(room)
    return {**out, "files": [{**f, "parts": orders.parts(top, f)} for f in found["files"]], "cut": found["cut"]}


def _shown_plain(core, room: dict, run_id: int, out: dict) -> dict:
    """The same in a folder that is no git repository, by the record that OpenTeam keeps of it: what this run or this conversation changed.
    `kept` says whether there is one; `apart` and `left` are lists of [name, why], see `States._recorded`."""
    from ..crew import orders
    from . import records
    if not records.of(room["cwd"]):
        return {**out, "kept": False, "why": None}
    top = os.path.realpath(room["cwd"])
    run = core.reading.pick(room["id"], run_id) if run_id else None
    found = core.states.of_run(room["cwd"], run) if run else core.states.of_talk(room)
    if not run:
        out["mine"] = core.states.mine(room)
    lists = {k: [[name, why] for name, why in sorted(found[k].items())[:LISTED]] for k in ("apart", "left")}
    return {**out, "top": top, "kept": bool(found["saved"]) or not found["why"], "why": found["why"], **lists, "more": max(0, len(found["left"]) - LISTED), "cut": found["cut"],
            "runs": found["runs"], "undo": bool(run and found["files"] and run["state"] not in ("queued", "running", "needs_input")),
            "files": [{**f, "parts": orders.parts(top, f)} for f in found["files"]]}


@route("GET", "/api/rooms/([^/]+)/changes", "owner", "web")
def _changes(call, ident):
    """What `shown` finds for `run` or all of it, with the "Seen" marks, the findings and the order to read in."""
    from ..crew import findings, orders  # they build on this module
    core = call.core
    asked = str(call.args.get("run") or "")
    run = int(asked) if asked.isdigit() else 0
    if asked:
        core.reading.pick(ident, run)
    out = shown(core, core._room(call.p, ident), run)
    top = out.pop("top", None)
    if not top:
        return out
    seen = {(r["path"], r["hash"]) for r in core.db.all("SELECT path, hash FROM seen WHERE room=?", ident)}
    out["findings"] = findings.listed(core, ident, top)
    out["order"] = orders.listed(core, ident, run, out["files"])
    out["review"] = core.reviews.shown(ident)
    for f in out["files"]:
        f["parts"] = [{"id": p["id"], "hash": p["hash"], "seen": (f["name"], p["hash"]) in seen} for p in f["parts"]]
        f["seen"] = all(p["seen"] for p in f["parts"])
    return out


@route("POST", "/api/rooms/([^/]+)/seen", "owner", "web")
def _seen(call, ident):
    """Mark parts of a file's changes as seen, or take the marks away. A mark lasts as long as its lines are changed."""
    core = call.core
    core._room(call.p, ident)
    path, hashes, on = call.args.get("path"), call.args.get("hashes"), call.args.get("on")
    if (not isinstance(path, str) or not 0 < len(path) <= 1000 or not isinstance(on, bool) or not isinstance(hashes, list)
            or not 0 < len(hashes) <= 1000 or not all(re.fullmatch(r"[0-9a-f]{16}", str(h)) for h in hashes)):
        raise refuse("invalid", "Say which file, its `hashes` and whether they are seen.")
    with core.db.tx():
        for hashed in hashes:
            core.db.run("DELETE FROM seen WHERE room=? AND path=? AND hash=?", ident, path, hashed)
            if on:
                core.db.insert("seen", room=ident, path=path, hash=hashed, at=time.time())
    return {"path": path, "seen": on}


@route("POST", "/api/rooms/([^/]+)/undo", "owner", "web")
def _undo(call, ident):
    """Take back what one run changed. Refused when the same place was changed again after it."""
    from .states import told
    core, room = call.core, call.core._room(call.p, ident)
    run = core.reading.pick(ident, int(call.args.get("run") or 0))
    if run["state"] in ("queued", "running", "needs_input") or core.writing(room["cwd"]):
        raise refuse("busy", "The team is still at work in this folder.", 409, next="Wait for it to finish, or stop it.")
    done = core.states.take_back(room, run)
    names = done.pop("names")
    with core.db.tx():
        core._message(ident, None, "openteam", "notice", f"The changes of this work were taken back: {', '.join(names[:10])}. "
                      "What was changed in other places since then stays." + (f" {told(done['stays'])}" if "stays" in done else ""))
    return done


@route("POST", "/api/rooms/([^/]+)/copy", "owner", "web")
def _copy(call, ident):
    """`save` commits what is in a separate copy on its branch; `remove` removes the copy and keeps the branch."""
    core, room = call.core, call.core._room(call.p, ident)
    if not is_copy(room["cwd"]):
        raise refuse("invalid", "This conversation works in the project's own folder.")
    if any(core._active(r) for r in core.family(ident)):
        raise refuse("busy", "The team is still at work here.", 409, next="Wait for it to finish, or stop it.")
    if call.args.get("do") == "save":
        git(room["cwd"], "add", "-A", ".")
        done = git(room["cwd"], "commit", "-q", "-m", str(call.args.get("message") or room["name"])[:500], timeout=120)
        if done.returncode and "nothing to commit" not in done.stdout:
            raise refuse("not_saved", (done.stderr or done.stdout).strip()[-300:])
        return {"branch": room["branch"], "commit": git(room["cwd"], "rev-parse", "--short", "HEAD").stdout.strip()}
    if call.args.get("do") == "remove":
        return remove_copy(room["cwd"], room["branch"])
    raise refuse("invalid", "`do` must be save or remove.", allowed=["save", "remove"])


def forget_copy(folder: str) -> None:
    """After the removal of a conversation: its copy goes too when nothing in it is unsaved."""
    if is_copy(folder) and Path(folder).is_dir():
        try:
            remove_copy(folder, "")
        except Exception:
            return
        shutil.rmtree(folder, ignore_errors=True)
