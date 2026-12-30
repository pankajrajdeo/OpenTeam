"""What a routine looks at before it wakes anyone: files, a branch, or what a command says. No model is asked.

A command runs with the person's own rights, outside every sandbox, so only the page on this computer saves one.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from ..agents import adapters
from ..projects import folders as projects, github
from ..system.redact import redact

KINDS = ("files", "git", "command")
LIMIT_S = 60
MOST_FILES, NAMES, LINES, SHOWN_CHARS, KEPT_CHARS = 2000, 30, 30, 2000, 4000
SKIP = {"node_modules", "__pycache__", "venv", "dist", "build", "target"}     # and every hidden folder and file


def _refuse(code: str, message: str, **more):
    from ..engine.core import Refused
    return Refused(code, message, **more)


def _failed(why: str):
    return _refuse("look_failed", why)


def check(value, folder: Path) -> dict:
    """The look as it is saved."""
    if not isinstance(value, dict) or value.get("kind") not in KINDS:
        raise _refuse("invalid", "Choose what it looks at.")
    kind = value["kind"]
    if kind == "files":
        paths = [p.strip() for p in value.get("paths") or () if isinstance(p, str) and p.strip()][:20]
        if not paths:
            raise _refuse("invalid", "Name at least one file or folder of the project.")
        for path in paths:
            if not _inside(folder, path).exists():
                raise _refuse("invalid", f"There is no {path!r} in this project.")
        _files(folder, paths)
        return {"kind": kind, "paths": paths}
    word = str(value.get("ref" if kind == "git" else "run") or "").strip()
    if not word or len(word) > 1000 or "\0" in word:
        raise _refuse("invalid", "Name the branch." if kind == "git" else "Give the command, 1000 characters at most.")
    if kind == "git" and (word.startswith("-") or any(c.isspace() for c in word)):
        raise _refuse("invalid", "That is not the name of a branch.")
    return {"kind": kind, "ref" if kind == "git" else "run": word}


def look(folder: Path, spec: dict, seen: dict | None) -> dict:
    """{"same", "seen", "told"}: what was found, and in words what changed since `seen`."""
    if not folder.is_dir():
        raise _failed("The folder of the project is not there.")
    return {"files": _look_files, "git": _look_git, "command": _look_command}[spec["kind"]](folder, spec, seen)


# ---- files -----------------------------------------------------------------------------------------

def _inside(folder: Path, path: str) -> Path:
    found = (folder / path).resolve()
    if not found.is_relative_to(folder.resolve()):
        raise _refuse("invalid", f"{path!r} is outside the project.")
    return found


def _files(folder: Path, paths: list[str]) -> dict[str, list]:
    root, found = folder.resolve(), {}

    def note(file: Path):
        try:
            stat = file.lstat()
        except OSError:
            return
        found[str(file.relative_to(root))] = [stat.st_size, stat.st_mtime_ns]
        if len(found) > MOST_FILES:
            raise _refuse("too_many", f"Name a narrower folder: this is more than {MOST_FILES} files.")

    for path in paths:
        start = _inside(folder, path)
        if start.is_file():
            note(start)
        for here, folders, names in os.walk(start):
            folders[:] = [f for f in folders if not f.startswith(".") and f not in SKIP]
            for name in names:
                if not name.startswith("."):
                    note(Path(here) / name)
    return found


def _look_files(folder: Path, spec: dict, seen: dict | None) -> dict:
    now = _files(folder, spec["paths"])
    before = (seen or {}).get("files", {})
    changes = [f"{'new' if name not in before else 'gone' if name not in now else 'changed'}: {name}"
               for name in sorted(set(now) | set(before)) if now.get(name) != before.get(name)]
    if len(changes) > NAMES:
        changes = [*changes[:NAMES], f"and {len(changes) - NAMES} more"]
    return {"same": seen is not None and now == before, "seen": {"files": now}, "told": "\n".join(changes)}


# ---- a branch ----------------------------------------------------------------------------------------

def _git(folder: Path, *args: str, **more):
    done = projects.git(str(folder), *args, **more)
    if done.returncode:
        raise _failed(redact(done.stderr.strip().splitlines()[-1] if done.stderr.strip() else "git could not do that.")[:300])
    return done.stdout.strip()


def _look_git(folder: Path, spec: dict, seen: dict | None) -> dict:
    ref = spec["ref"]
    remote = ref.split("/")[0]
    if "/" in ref and remote in _git(folder, "remote").split():
        # The repository's own settings are within an agent's reach: none of them may start a program on the way.
        listed = _git(folder, "config", "--list", "--show-scope", "-z").split("\0")
        for scope, entry in zip(listed[::2], listed[1::2]):
            key, _, value = entry.partition("\n")
            if scope in ("local", "worktree") and github._diverts(key, value):
                raise _failed(f"The settings of this repository contain `{key}`, which could start a program. Nothing was fetched.")
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "https:http:ssh:file"}
        _git(folder, "fetch", "--quiet", "--recurse-submodules=no", remote, timeout=LIMIT_S, env=env)
    commit = _git(folder, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    before = (seen or {}).get("commit")
    told = ""
    if before and before != commit:
        log = projects.git(str(folder), "log", "--oneline", f"--max-count={LINES}", f"{before}..{commit}").stdout.strip()
        told = redact(log) or f"The branch is now at {commit[:12]}, and no commit of before leads there."
    return {"same": before == commit, "seen": {"commit": commit}, "told": told}


# ---- a command ----------------------------------------------------------------------------------------

def _look_command(folder: Path, spec: dict, seen: dict | None) -> dict:
    from ..engine.runner import _kill_group
    with tempfile.TemporaryFile() as out:
        try:
            proc = subprocess.Popen([shutil.which("sh") or "/bin/sh", "-c", spec["run"]], cwd=folder, env=adapters.clean_env(),
                                    stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as error:
            raise _failed(str(error)) from None
        try:
            code = proc.wait(LIMIT_S)
        except subprocess.TimeoutExpired:
            raise _failed(f"The command did not end within {LIMIT_S} seconds.") from None
        finally:
            _kill_group(proc.pid, proc)      # also what it left running
        out.seek(0)
        text = redact(out.read(4 * KEPT_CHARS).decode("utf-8", "replace"))[:KEPT_CHARS]
    if code in (126, 127):
        raise _failed("The command could not be run: " + (text.strip()[-300:] or "it was not found."))
    now = {"exit": code, "output": text}
    told = ""
    if seen and seen != now:
        part = lambda one: f"(exit code {one['exit']})\n{one['output'][:SHOWN_CHARS]}"
        told = f"Before: {part(seen)}\n\nNow: {part(now)}"
    return {"same": seen == now, "seen": now, "told": told}
