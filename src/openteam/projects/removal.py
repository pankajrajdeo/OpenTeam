"""Removing a separate copy without losing work.

What was not saved on its branch is kept first, as a commit that no branch shows (`refs/openteam/removed/ID`, in the project's own git store, never
pushed), and the copy is then taken away. The branch stays as it was. For two weeks the copy can be brought back: the same folder on the same branch,
with the unsaved work laid over it the way `states.fit` lays any change over files that moved on since. What is kept is said before the removal.

A repository inside the copy cannot be kept by this, so a copy with changes in one is not removed. Files that git ignores are not kept either.
"""
from __future__ import annotations

import os
import secrets
import shutil
import time
from pathlib import Path

from ..system.routes import route
from . import states
from .folders import git, is_copy, refuse

DAYS = 14
LISTED = 30                      # names of files that are shown
KEY = "removed_copies"
REF = "refs/openteam/removed"


def _entries(core) -> list[dict]:
    return core._setting(KEY, [])


def _write(core, entries: list[dict]) -> None:
    with core.db.tx():
        core._set(KEY, entries)


def pending(core, room_id: str) -> dict | None:
    """What of a removed copy of this conversation can still be brought back."""
    mine = [e for e in _entries(core) if e["room"] == room_id]
    if not mine:
        return None
    return {**{k: mine[-1][k] for k in ("id", "at", "count", "branch")}, "until": mine[-1]["at"] + DAYS * 86_400}


def _unref(entries: list[dict]) -> None:
    for e in entries:
        if e.get("commit") and Path(e["repo"]).is_dir():
            git(e["repo"], "update-ref", "-d", f"{REF}/{e['id']}")


def expire(core) -> None:
    """Whatever was kept for longer than two weeks goes."""
    old = [e for e in _entries(core) if e["at"] < time.time() - DAYS * 86_400]
    if old:
        _unref(old)
        _write(core, [e for e in _entries(core) if e not in old])


def forget(core, rooms: list[str]) -> None:
    """Conversations were deleted: nothing of their copies is kept either."""
    gone = [e for e in _entries(core) if e["room"] in rooms]
    if gone:
        _unref(gone)
        _write(core, [e for e in _entries(core) if e not in gone])


def _top(folder: str) -> str:
    return git(folder, "rev-parse", "--show-toplevel").stdout.strip()


def look(core, room: dict) -> dict:
    """What removing this copy would keep, and what stops it."""
    folder = room["cwd"]
    if not is_copy(folder):
        raise refuse("invalid", "This conversation works in the project's own folder.")
    if not Path(folder).is_dir():
        return {"gone": True, "removal": pending(core, room["id"])}
    top = _top(folder)
    listed = git(top, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all").stdout
    names = [e[3:] for e in listed.split("\0") if e]
    commits = git(top, "rev-list", "--count", f"{room['base']}..HEAD").stdout.strip()
    inner = [n for n in git(top, "ls-files", "-o", "--exclude-standard", "-z").stdout.split("\0") if n.endswith("/")]
    dirty = [n for n in inner if git(os.path.join(top, n), "status", "--porcelain").stdout.strip()]
    family = core.family(room["id"])
    checks = core.db.all(f"SELECT DISTINCT name FROM check_runs WHERE state='running' AND room IN ({','.join('?' * len(family))})", *family)
    return {"gone": False, "branch": room["branch"], "count": len(names), "files": names[:LISTED], "commits": int(commits) if commits.isdigit() else None,
            "checks": [c["name"] for c in checks], "days": DAYS,
            "blocked": f"A folder inside holds a repository of its own with changes ({', '.join(dirty[:3])}). They cannot be kept here: save them in that repository first." if dirty else None}


def remove(core, room: dict) -> dict:
    """Keep what was not saved, then take the copy away."""
    if not Path(room["cwd"]).is_dir():
        raise refuse("copy_gone", "This copy was removed already.")
    if any(core._active(r) for r in core.family(room["id"])):
        raise refuse("busy", "The team is still at work here.", 409, next="Wait for it to finish, or stop it.")
    seen = look(core, room)
    if seen["blocked"]:
        raise refuse("not_saved", seen["blocked"], 409)
    folder, top = room["cwd"], _top(room["cwd"])
    repo = git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()
    parent = git(top, "rev-parse", "HEAD").stdout.strip()
    ident = secrets.token_hex(4)
    with core.states.held(top):
        stop = core.checks.stops.get(folder)               # what runs in it stops first
        if stop:
            stop.set()
            end = time.monotonic() + 6
            while folder in core.checks.stops and time.monotonic() < end:
                time.sleep(0.05)
        commit = None
        if seen["count"]:
            commit, why = states.save(top, f"{REF}/{ident}", "Work that was not saved when the copy was removed")
            if not commit:
                raise refuse("not_saved", f"What is not saved in this copy could not be kept, so it was not removed: {why}.", 409, next="Save it on its branch first.")
        done = git(str(Path(repo).parent), "worktree", "remove", "--force", top)
        if done.returncode:
            if commit:
                git(repo, "update-ref", "-d", f"{REF}/{ident}")
            raise refuse("copy_failed", done.stderr.strip()[-300:])
        shutil.rmtree(top, ignore_errors=True)
        entry = {"id": ident, "room": room["id"], "folder": folder, "top": top, "repo": repo, "branch": room["branch"], "parent": parent, "commit": commit,
                 "count": seen["count"], "at": time.time()}
        _write(core, [*_entries(core), entry])
    return {"removed": folder, "branch": room["branch"], "kept": seen["count"], "undo": ident, "until": entry["at"] + DAYS * 86_400}


def bring_back(core, room: dict, ident: str | None = None) -> dict:
    """The copy as it was removed: its folder on its branch, and the work that was not saved laid over it."""
    found = [e for e in _entries(core) if e["room"] == room["id"] and (not ident or e["id"] == ident)]
    if not found:
        raise refuse("not_found", "Nothing of this copy is kept any more.", 404)
    entry = found[-1]
    folder, top = Path(entry["folder"]), Path(entry["top"])
    if top.exists():
        raise refuse("invalid", "The copy is there already.")
    added = git(str(Path(entry["repo"]).parent), "worktree", "add", "--", str(top), entry["branch"], timeout=300)
    if added.returncode:
        raise refuse("copy_failed", f"The copy could not be made again: {added.stderr.strip()[-300:]}", 409,
                     next=f"The branch {entry['branch']} may be open elsewhere. Then it has to be closed there first.")
    folder.mkdir(parents=True, exist_ok=True)
    stays: list[str] = []
    if entry["commit"]:
        now = states.tree_of(str(top), "HEAD")
        target, stays = states.fit(str(top), now, [(entry["parent"], entry["commit"])])
        states.lay(str(top), now, target)
    _unref([entry])
    _write(core, [e for e in _entries(core) if e["id"] != entry["id"]])
    return {"restored": entry["folder"], "branch": entry["branch"], "files": entry["count"] - len(stays), "stays": stays}


# ---- the ways in -----------------------------------------------------------------------------------------------

@route("GET", "/api/rooms/([^/]+)/copy", "owner", "web")
def _look(call, ident):
    return look(call.core, call.core._room(call.p, ident))


@route("POST", "/api/rooms/([^/]+)/copy", "owner", "web")
def _copy(call, ident):
    """`save` commits what is in a separate copy on its branch; `remove` keeps what is not saved and removes the copy; `back` brings it back."""
    core, room = call.core, call.core._room(call.p, ident)
    what = call.args.get("do")
    if what == "back":
        return bring_back(core, room, call.args.get("id"))
    if not is_copy(room["cwd"]):
        raise refuse("invalid", "This conversation works in the project's own folder.")
    if what == "save":
        if any(core._active(r) for r in core.family(ident)):
            raise refuse("busy", "The team is still at work here.", 409, next="Wait for it to finish, or stop it.")
        git(room["cwd"], "add", "-A", ".")
        done = git(room["cwd"], "commit", "-q", "-m", str(call.args.get("message") or room["name"])[:500], timeout=120)
        if done.returncode and "nothing to commit" not in done.stdout:
            raise refuse("not_saved", (done.stderr or done.stdout).strip()[-300:])
        return {"branch": room["branch"], "commit": git(room["cwd"], "rev-parse", "--short", "HEAD").stdout.strip()}
    if what == "remove":
        return remove(core, room)
    raise refuse("invalid", "`do` must be save, remove or back.", allowed=["save", "remove", "back"])
