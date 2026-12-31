"""The files as they were before and after everything through which OpenTeam changed a folder, and how a change is taken out again.

Never "the folder as it was": only the chosen changes are taken out, and what anybody else did meanwhile stays. The states are commits
that no branch shows, kept for some weeks.
"""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager, suppress
from itertools import count
from pathlib import Path

from ..system import config
from . import folders
from .folders import git, refuse

DAYS = 60
STEP_S = 1               # and one that takes longer than this is not saved after each step
SAVE_S = 20              # a folder that takes longer to read is not saved each time
CRASHED = "OpenTeam stopped in the middle, so this work and your own edits cannot be told apart"
WHO = {f"GIT_{role}_{what}": value for role in ("AUTHOR", "COMMITTER") for what, value in (("NAME", "OpenTeam"), ("EMAIL", "openteam@localhost"))}


def top_of(folder: str) -> str:
    return git(folder, "rev-parse", "--show-toplevel").stdout.strip()


def ref(ident: int, side: str) -> str:
    return f"refs/openteam/e/{ident}/{side}"


def save(top: str, name: str, message: str) -> tuple[str | None, str | None]:
    """The state of all files as a commit, or why there is none."""
    tree, why = folders.state(top, SAVE_S)
    return _commit(top, tree, name, message) if tree else (None, why)


def _commit(top: str, tree: str, name: str, message: str) -> tuple[str | None, str | None]:
    head = git(top, "rev-parse", "--verify", "-q", "HEAD").stdout.strip()
    commit = git(top, "commit-tree", tree, *(["-p", head] if head else []), "-m", message, env={**os.environ, **WHO}).stdout.strip()
    if not commit or git(top, "update-ref", name, commit).returncode:
        return None, "git could not save the files"
    return commit, None


def start_of(top: str, saved: str | None) -> tuple[str, str | None]:
    """The commit with which a branch of a conversation begins: a saved state, else all files as they are now, else what is committed, and why."""
    tree, why = (tree_of(top, saved), None) if saved else folders.state(top, SAVE_S)
    head = git(top, "rev-parse", "--verify", "-q", f"{saved}^" if saved else "HEAD").stdout.strip()
    if not tree:
        return head, why
    commit = git(top, "commit-tree", tree, *(["-p", head] if head else []), "-m", "State when this branch began", env={**os.environ, **WHO}).stdout.strip()
    return commit or head, None if commit else "git could not save the files"


def kept_ref(room: str) -> str:
    return f"refs/openteam/b/{room}"


# ---- taking changes out ----------------------------------------------------------------------------------------

def _differ(top: str, a: str, b: str) -> dict[str, tuple]:
    """Each file that differs: what it is in `a` and in `b`, as (mode, content) or None."""
    fields = git(top, "diff-tree", "-r", "-z", "--no-renames", "--raw", a, b, raw=True, timeout=120).stdout.split(b"\0")
    out = {}
    for head, name in zip(fields[::2], fields[1::2]):
        was, now, old, new, _ = head.decode().lstrip(":").split(" ")
        out[os.fsdecode(name)] = tuple(None if mode == "000000" else (mode, what) for mode, what in ((was, old), (now, new)))
    return out


def _joined(top: str, now: tuple, was: tuple, to: tuple) -> tuple | None:
    """Three versions of a text as one, when git can join them without a doubt."""
    if not all(version and version[0].startswith("100") for version in (now, was, to)):
        return None
    folder = config.home() / "run" / f"fit-{secrets.token_hex(6)}"
    folder.mkdir(parents=True, mode=0o700)
    try:
        for name, version in (("now", now), ("was", was), ("to", to)):
            (folder / name).write_bytes(git(top, "cat-file", "blob", version[1], raw=True).stdout)
        done = git(top, "merge-file", "-p", *(str(folder / name) for name in ("now", "was", "to")), raw=True)
        if done.returncode:                  # places that both changed, or no text
            return None
        (folder / "now").write_bytes(done.stdout)
        made = git(top, "hash-object", "-w", "--no-filters", str(folder / "now")).stdout.strip()
        return (to[0] if now[0] == was[0] else now[0], made) if made else None
    finally:
        for name in ("now", "was", "to"):
            (folder / name).unlink(missing_ok=True)
        folder.rmdir()


def fit(top: str, now: str, changes: list[tuple[str, str]], only=None) -> tuple[str, list[str]]:
    """Take changes out of the state `now`: each is (from, to), the latest first. Returns the state to reach and the files that stay as they
    are, because somebody else changed the same place since."""
    listed = git(top, "ls-tree", "-r", "-z", now, raw=True, timeout=120).stdout.split(b"\0")
    files = {}
    for entry in filter(None, listed):
        head, _, name = entry.partition(b"\t")
        mode, _, what = head.decode().split(" ")
        files[os.fsdecode(name)] = (mode, what)
    begun, unfit = dict(files), set()
    for a, b in changes:
        for name, (was, to) in _differ(top, a, b).items():
            here = files.get(name)
            if here == to or name in unfit or (only is not None and name not in only):
                continue
            if here == was:
                made, fits = to, "160000" not in {v[0] for v in (was, to) if v}          # another repository in this one is left alone
            else:
                made = _joined(top, here, was, to)
                fits = made is not None
            if not fits:
                unfit.add(name)
            elif made:
                files[name] = made
            else:
                del files[name]
    for name in unfit:                       # one that fits half way stays whole
        files.pop(name, None)
        if name in begun:
            files[name] = begun[name]
    new = {n: files.get(n) for n in begun.keys() | files.keys() if begun.get(n) != files.get(n)}
    if not new:
        return tree_of(top, now), sorted(unfit)
    index = config.home() / "run" / f"index-{secrets.token_hex(6)}"
    index.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    env = {**os.environ, "GIT_INDEX_FILE": str(index)}
    try:
        told = b"".join(os.fsencode(f"{v[0]} {v[1]}\t{n}" if v else f"0 {'0' * len(now)}\t{n}") + b"\0" for n, v in sorted(new.items(), key=lambda pair: pair[1] is not None))
        if git(top, "read-tree", now, env=env).returncode or git(top, "update-index", "-z", "--index-info", env=env, data=told, raw=True, timeout=120).returncode:
            raise refuse("not_undone", "git could not put the files together. Nothing was changed.", 409)
        made = git(top, "write-tree", env=env).stdout.strip()
        if not made:
            raise refuse("not_undone", "git could not put the files together. Nothing was changed.", 409)
        return made, sorted(unfit)
    finally:
        index.unlink(missing_ok=True)


def tree_of(top: str, commit: str) -> str:
    return git(top, "rev-parse", f"{commit}^{{tree}}").stdout.strip()


def names(top: str, now: str, target: str) -> list[tuple[str, str]]:
    """The files that `lay` would change, and how."""
    return [(name, "removed" if to is None else "restored" if here else "brought back") for name, (here, to) in sorted(_differ(top, now, target).items())]


def lay(top: str, now: str, target: str) -> dict:
    """Make the files that differ between two states what they are in `target`. The files are now as in `now`; no other one is touched."""
    back, gone = [], []
    root = Path(top).resolve()
    for name, (_, to) in _differ(top, now, target).items():
        if (root / name).parent.resolve().is_relative_to(root):          # not through a link that leads out of the folder
            (back if to else gone).append(name)
    for name in gone:
        (root / name).unlink(missing_ok=True)
        with suppress(OSError):              # a folder with nothing left in it goes too, as git does it
            for folder in (root / name).parents:
                if folder == root:
                    break
                folder.rmdir()
    for some in (back[i:i + 400] for i in range(0, len(back), 400)):
        done = git(top, "restore", f"--source={target}", "--worktree", "--", *(f":(literal){n}" for n in some), timeout=120)
        if done.returncode:
            raise refuse("not_undone", done.stderr.strip()[-300:])
    return {"restored": back, "removed": gone}


class States:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.next, self.keys = 0.0, count(-2**40, -1)      # below the numbers of turns and tasks in core.holding
        self.last: dict[int, tuple] = {}                   # turn at work: the last state saved after a step of it, or () when its folder is too large for that

    @contextmanager
    def held(self, top: str):
        """Nobody begins to change this repository meanwhile, whichever of its folders they work in, and nobody is changing it now."""
        root = Path(top).resolve()
        within = lambda folder: Path(folder).resolve().is_relative_to(root)
        ours = [r["cwd"] for r in self.db.all("SELECT DISTINCT cwd FROM main.rooms") if within(r["cwd"])]
        with self.db.changed:
            if any(within(folder) for folder in list(self.core.holding.values())):
                raise refuse("busy", "Somebody is changing files in this folder now.", 409, next="Wait for it to finish, or stop it.")
            keys = [next(self.keys) for _ in ours]
            self.core.holding.update(zip(keys, ours))
        try:
            yield
        finally:
            with self.db.changed:
                for key in keys:
                    self.core.holding.pop(key, None)
                self.db.commits += 1
                self.db.changed.notify_all()

    # ---- keeping them

    def begin(self, room: dict, *, turn=None, task=None, back=None, seat=None) -> int | None:
        """Before something changes the files of a room. None: no git here."""
        top = top_of(room["cwd"])
        if not top:
            return None
        repo = git(top, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()
        ident = self.db.insert("edits", folder=top, repo=repo, room=room["id"], turn=turn, task=task, back=back, seat=seat, at=time.time())
        commit, why = save(top, ref(ident, "a"), f"Before change {ident} of OpenTeam")
        self.db.update("edits", ident, before=commit, why=why)
        return ident

    def end(self, ident: int | None) -> dict | None:
        """After it. A change that changed nothing leaves no trace."""
        row = self.db.one("SELECT * FROM edits WHERE id=? AND ended IS NULL", ident)
        if not row:
            return None
        commit, why = save(row["folder"], ref(ident, "b"), f"After change {ident} of OpenTeam") if row["before"] else (None, None)
        if commit and git(row["folder"], "diff-tree", "--quiet", row["before"], commit).returncode == 0:
            self.drop([row])
            return None
        self.db.update("edits", ident, after=commit, why=row["why"] or why, ended=time.time())
        return {**row, "after": commit}

    def turn_over(self, turn_id: int, now: dict) -> None:
        """The process of a turn is gone, and its folder is not free yet."""
        self.last.pop(turn_id, None)
        same = now == json.loads(self.db.value("SELECT tree FROM turns WHERE id=?", turn_id) or "null")
        for row in self.db.all("SELECT * FROM edits WHERE turn=? AND ended IS NULL", turn_id):
            self.drop([row]) if same else self.end(row["id"])

    def after_step(self, step: dict) -> None:
        """Keep the files as a step of a turn left them. The work does not wait for it: when the next step began meanwhile, or the folder is large, there is none."""
        edit = self.db.one("SELECT * FROM edits WHERE turn=? AND ended IS NULL AND before IS NOT NULL ORDER BY id DESC LIMIT 1", step["turn"])
        if edit and self.last.get(step["turn"]) != ():
            threading.Thread(target=self._after_step, args=(step, edit), daemon=True, name="step-state").start()

    def _after_step(self, step: dict, edit: dict) -> None:
        turn, began = step["turn"], time.monotonic()
        with suppress(OSError, sqlite3.Error):             # OpenTeam ends, or the folder is gone
            tree, _ = folders.state(edit["folder"], STEP_S)
            if not tree or time.monotonic() - began > STEP_S:
                self.last[turn] = ()
                return
            last = self.last.get(turn)
            commit = last[1] if last and last[0] == tree else _commit(edit["folder"], tree, ref(edit["id"], f"s{step['id']}"), f"After a step of change {edit['id']} of OpenTeam")[0]
            with self.db.tx():
                if not commit or self.db.one("SELECT 1 FROM steps WHERE turn=? AND (id>? OR state='running') AND kind IN ('command','edit','tool','agent')", turn, step["id"]) or not self.db.one(
                        "SELECT 1 FROM edits WHERE id=? AND ended IS NULL", edit["id"]):
                    return
                self.last[turn] = (tree, commit)
                self.db.update("steps", step["id"], saved=commit)
                self.core._event("step", step["room"], step["run"], self.core.steps.shown(self.db.one("SELECT * FROM steps WHERE id=?", step["id"])))

    def recover(self) -> None:
        """OpenTeam ended in the middle of these changes. In a separate copy only the team works, and its work goes on there: what is there now is its own."""
        for row in self.db.all("SELECT * FROM edits WHERE ended IS NULL"):
            if folders.is_copy(row["folder"]) and Path(row["folder"]).is_dir():
                self.end(row["id"])
        self.db.run("UPDATE edits SET why=coalesce(why,?), ended=? WHERE ended IS NULL", CRASHED, time.time())

    def drop(self, rows: list[dict]) -> None:
        by: dict[str, list[int]] = {}
        for row in rows:
            by.setdefault(row["repo"], []).append(row["id"])           # a separate copy may be gone; its states are kept in the project
        for repo, idents in by.items():
            if Path(repo).is_dir():
                known = git(repo, "for-each-ref", "--format=%(refname)", *(ref(i, "") for i in idents)).stdout.split()
                git(repo, "update-ref", "--stdin", data="".join(f"delete {name}\n" for name in known))
        for row in rows:
            if row["turn"]:
                self.db.run("UPDATE steps SET saved=NULL WHERE saved IS NOT NULL AND turn=?", row["turn"])
            self.db.run("DELETE FROM edits WHERE id=?", row["id"])

    def forget(self, rooms: list[str], runs: list[tuple[str, int]]) -> None:
        """Conversations were deleted: nothing of their files is kept either."""
        self.drop(self.db.all(f"SELECT * FROM edits WHERE room IN ({','.join('?' * len(rooms))})", *rooms))
        for cwd in {cwd for cwd, _ in runs}:                   # as earlier versions kept them
            if Path(cwd).is_dir():
                git(cwd, "update-ref", "--stdin", data="".join(f"delete refs/openteam/{run}\n" for where, run in runs if where == cwd))

    def tick(self) -> None:
        """Now and then: remove the states that are old, and those of conversations that were deleted."""
        if time.monotonic() < self.next:
            return
        self.next = time.monotonic() + 3600
        old = self.db.all("SELECT * FROM edits WHERE ended IS NOT NULL AND (at<? OR room NOT IN (SELECT id FROM main.rooms)) LIMIT 500", time.time() - DAYS * 86400)
        if old:
            self.drop(old)

    # ---- what one run changed

    def of_run(self, cwd: str, run: dict, now: dict | None = None) -> dict:
        """The files that a run changed, with their patches; `saved` is the state from before it, if there is one."""
        before = json.loads(run["tree_before"] or "{}")
        names = folders.changed(cwd, before, json.loads(run["tree_after"]) if run["tree_after"] and now is None else now or folders.tree(cwd))
        rows = self._rows(cwd, run) if names else []
        saved = rows[0]["before"] if rows else git(cwd, "rev-parse", "--verify", "-q", f"refs/openteam/{run['id']}").stdout.strip()     # as earlier versions kept it
        return {"names": names, "saved": saved, "files": [], "cut": False, **(folders.diff(cwd, saved or before.get("head") or "HEAD", names) if names else {})}

    def _rows(self, cwd: str, run: dict) -> list[dict]:
        return self.db.all("SELECT e.* FROM edits e JOIN main.turns t ON t.id=e.turn WHERE t.run=? AND e.folder=? ORDER BY e.id", run["id"], top_of(cwd))

    def take_back(self, room: dict, run: dict) -> dict:
        """Undo what a run changed; what anybody changed since stays. All of it, or nothing when the same place was changed again."""
        cwd, top = room["cwd"], top_of(room["cwd"])
        names = folders.changed(cwd, json.loads(run["tree_before"] or "{}"), json.loads(run["tree_after"] or "{}"))
        rows, old = self._rows(cwd, run), git(cwd, "rev-parse", "--verify", "-q", f"refs/openteam/{run['id']}").stdout.strip()
        broken = next((r for r in rows if not (r["before"] and r["after"])), None)
        if broken or not (rows or old):
            raise refuse("no_snapshot", f"This cannot be undone here: {broken['why']}." if broken else
                         "There is no saved state from before this work, so it cannot be undone here.", 409)
        with self.held(top):
            ident = self.begin(room)
            try:
                now = self.db.value("SELECT before FROM edits WHERE id=?", ident)
                if not now:
                    raise refuse("no_snapshot", f"This cannot be undone here: {self.db.value('SELECT why FROM edits WHERE id=?', ident)}.", 409)
                if not rows:
                    later = set(folders.changed(cwd, json.loads(run["tree_after"] or "{}"), folders.tree(cwd))) & set(names)
                    target, unfit = (now, sorted(later)) if later else fit(top, now, [(now, old)], names)
                else:
                    target, unfit = fit(top, now, [(r["after"], r["before"]) for r in reversed(rows)])
                if unfit:
                    raise refuse("changed_since", f"Changed again at the same place since then: {', '.join(unfit[:5])}. Nothing was undone.", 409)
                done = lay(top, now, target)
            finally:
                self.end(ident)
        return {"names": names, **done}
