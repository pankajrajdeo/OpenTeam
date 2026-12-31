"""The files as they were before and after everything through which OpenTeam changed a folder, and how a change is taken out again.

Never "the folder as it was": only the chosen changes are taken out, and what anybody else did meanwhile stays. The states are commits
that no branch shows, kept for some weeks: in the git repository of the folder, or in the record that OpenTeam keeps of a folder that is
none (`records.py`). `top` is the top of the repository, or that folder.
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
from . import folders, records, removal
from .folders import refuse
from .records import LINK, git

DAYS = 60
STEP_S = 1               # and one that takes longer than this is not saved after each step
SAVE_S = 20              # a folder that takes longer to read is not saved each time
FILES = 5000             # a change with more of them is kept without their names
HAND = "human"           # in place of a member: the person changed a file on the page
BRIEF = -2**40           # from here down are the numbers of what OpenTeam does in a folder within moments
BEGUN = "this folder became a git repository since, or was one before"
CRASHED = "OpenTeam stopped in the middle, so this work and your own edits cannot be told apart"
WHO = {f"GIT_{role}_{what}": value for role in ("AUTHOR", "COMMITTER") for what, value in (("NAME", "OpenTeam"), ("EMAIL", "openteam@localhost"))}


def top_of(folder: str) -> str:
    return os.path.realpath(folder) if records.of(folder) else folders.top_of(folder)


def state(top: str, seconds: float = SAVE_S, like: str | None = None) -> tuple[str | None, str | None]:
    """The state of all files as a git tree, or why there is none."""
    return records.state(top, seconds, like) if records.of(top) else folders.state(top, seconds)


def ref(ident: int, side: str) -> str:
    return f"refs/openteam/e/{ident}/{side}"


def save(top: str, name: str, message: str, like: str | None = None) -> tuple[str | None, str | None]:
    """The state of all files as a commit, or why there is none."""
    tree, why = state(top, SAVE_S, like)
    return _commit(top, tree, name, message) if tree else (None, why)


def _commit(top: str, tree: str, name: str, message: str) -> tuple[str | None, str | None]:
    head = git(top, "rev-parse", "--verify", "-q", "HEAD").stdout.strip()
    commit = git(top, "commit-tree", tree, *(["-p", head] if head else []), "-m", message, env={**os.environ, **WHO}).stdout.strip()
    if not commit or git(top, "update-ref", name, commit).returncode:
        return None, "git could not save the files"
    return commit, None


def start_of(top: str, saved: str | None) -> tuple[str, str | None]:
    """The commit with which a branch of a conversation begins: a saved state, else all files as they are now, else what is committed, and why."""
    tree, why = (tree_of(top, saved), None) if saved else state(top)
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


def _named(differ: dict[str, tuple]) -> str | None:
    """What happened to each file, as it is kept with a change. None when there are too many."""
    return json.dumps({name: "made" if not was else "deleted" if not now else "changed" for name, (was, now) in differ.items()}, ensure_ascii=False) if 0 < len(differ) <= FILES else None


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
    files = records.entries(top, now)
    begun, unfit = dict(files), set()
    for a, b in changes:
        for name, (was, to) in _differ(top, a, b).items():
            here = files.get(name)
            if here == to or name in unfit or (only is not None and name not in only):
                continue
            if here == was:
                made, fits = to, LINK not in {v[0] for v in (was, to) if v}          # another repository in this one is left alone, and what is not kept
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


def not_kept(top: str, changes: list[tuple[str, str]]) -> dict[str, str]:
    """The files that these changes made or changed, but that no state holds, and why."""
    return {name: records.reason(next(v[1] for v in (to, was) if v and v[0] == LINK)) for a, b in changes for name, (was, to) in _differ(top, a, b).items()
            if any(v and v[0] == LINK for v in (was, to))} if records.of(top) else {}


def lay(top: str, now: str, target: str) -> dict:
    """Make the files that differ between two states what they are in `target`. The files are now as in `now`; no other one is touched."""
    root, differ = Path(top).resolve(), _differ(top, now, target)
    inside = lambda name: (root / name).parent.resolve().is_relative_to(root)          # not through a link that leads out of the folder
    gone = [name for name, (_, to) in differ.items() if not to and inside(name)]
    for name in gone:
        (root / name).unlink(missing_ok=True)
        with suppress(OSError):              # a folder with nothing left in it goes too, as git does it
            for folder in (root / name).parents:
                if folder == root:
                    break
                folder.rmdir()
    back = [name for name, (_, to) in differ.items() if to and inside(name)]         # now that a link which took the place of a folder is gone
    rights = {name: (root / name).lstat().st_mode & 0o777 for name in back if (root / name).is_file() and not (root / name).is_symlink()}
    for some in (back[i:i + 400] for i in range(0, len(back), 400)):
        done = git(top, "restore", f"--source={target}", "--worktree", "--", *(f":(literal){n}" for n in some), timeout=120)
        if done.returncode:
            raise refuse("not_undone", done.stderr.strip()[-300:])
    for name, (_, to) in differ.items() if records.of(top) else ():           # as the person had set who may read them; git knows only whether a file can be started
        if name in rights and not (root / name).is_symlink():
            (root / name).chmod(rights[name] & 0o666 | ((rights[name] & 0o444) >> 2 if to[0] == "100755" else 0))
    return {"restored": back, "removed": gone}


def reached(row: dict) -> bool:
    """Whether the states of this change lie where those of its folder are kept now."""
    return records.is_record(row["repo"]) == bool(records.of(row["folder"])) or not Path(row["folder"]).is_dir()


def told(stays: dict[str, str]) -> str:
    """What was changed but cannot come back, in a sentence for each reason."""
    by: dict[str, list[str]] = {}
    for name, why in stays.items():
        by.setdefault(why, []).append(name)
    return " ".join(f"{', '.join(names[:5])}{f' and {len(names) - 5} more' if len(names) > 5 else ''} {'stays as it is' if len(names) == 1 else 'stay as they are'}, because no copy was kept: {why}." for why, names in by.items())


def overlap(top, folder) -> bool:
    """Whether work in one of these folders can change files of the other."""
    a, b = Path(top).resolve(), Path(folder).resolve()
    return a.is_relative_to(b) or b.is_relative_to(a)


class States:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.next, self.keys = 0.0, count(BRIEF, -1)      # below the numbers of turns and tasks in core.holding
        self.last: dict[int, tuple] = {}                   # turn at work: the last state saved after a step of it, or () when its folder is too large for that

    @contextmanager
    def held(self, top: str):
        """Nobody begins to change this repository meanwhile, whichever of its folders they work in, and nobody is changing it now."""
        root = Path(top).resolve()
        within = lambda folder: overlap(root, folder)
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
        """Before something changes the files of a room. None: no state of this folder can ever be kept."""
        top = top_of(room["cwd"])
        if not top:
            return None
        repo = str(records.of(top) or git(top, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip())
        ident = self.db.insert("edits", folder=top, repo=repo, room=room["id"], turn=turn, task=task, back=back, seat=seat, at=time.time())
        commit, why = save(top, ref(ident, "a"), f"Before change {ident} of OpenTeam")
        self.db.update("edits", ident, before=commit, why=why)
        if why and turn and records.is_record(repo) and not self.db.one("SELECT 1 FROM edits WHERE room=? AND folder=? AND id<? AND why=?", room["id"], top, ident, why):
            with self.db.tx():                   # once, and to the person only
                self.core._message(room["id"], None, "openteam", "notice", f"What is changed in this folder cannot be undone here: {why}.", ["human"])
        return ident

    def would_undo(self, turn_id: int, kind: str, detail: dict) -> bool | None:
        """For an action that waits for a yes: whether it could be undone. An edit can when a copy is kept of every file it names;
        of a command only what it changes in such files, which the page says. None: there is nothing to say."""
        if kind == "read":
            return None
        edit = self.db.one("SELECT folder FROM edits WHERE turn=? AND ended IS NULL AND before IS NOT NULL ORDER BY id DESC LIMIT 1", turn_id)
        if kind == "web" or not edit:
            return False
        if kind != "edit":
            return True
        path = str(detail.get("path") or "")
        if not path:
            return None
        cwd = self.db.value("SELECT r.cwd FROM turns t JOIN rooms r ON r.id=t.room WHERE t.id=?", turn_id)
        names = [path] if os.path.exists(os.path.join(cwd, path)) else path.split(", ")
        return all(records.would_keep(edit["folder"], os.path.join(cwd, os.path.expanduser(name))) for name in names)

    def end(self, ident: int | None) -> dict | None:
        """After it. A change that changed nothing leaves no trace."""
        row = self.db.one("SELECT * FROM edits WHERE id=? AND ended IS NULL", ident)
        if not row:
            return None
        commit, why = None, None if reached(row) else BEGUN
        if row["before"] and not why:
            commit, why = save(row["folder"], ref(ident, "b"), f"After change {ident} of OpenTeam", row["before"])
        if commit and git(row["folder"], "diff-tree", "--quiet", row["before"], commit).returncode == 0:
            self.drop([row])
            return None
        self.db.update("edits", ident, after=commit, why=row["why"] or why, ended=time.time(), files=_named(_differ(row["folder"], row["before"], commit)) if commit else None)
        return {**row, "after": commit}

    def turn_over(self, turn_id: int, now: dict) -> None:
        """The process of a turn is gone, and its folder is not free yet."""
        self.last.pop(turn_id, None)
        same = now == json.loads(self.db.value("SELECT tree FROM turns WHERE id=?", turn_id) or "null")
        for row in self.db.all("SELECT * FROM edits WHERE turn=? AND ended IS NULL", turn_id):
            self.drop([row]) if same and not records.is_record(row["repo"]) else self.end(row["id"])

    def after_step(self, step: dict) -> None:
        """Keep the files as a step of a turn left them. The work does not wait for it: when the next step began meanwhile, or the folder is large, there is none."""
        edit = self.db.one("SELECT * FROM edits WHERE turn=? AND ended IS NULL AND before IS NOT NULL ORDER BY id DESC LIMIT 1", step["turn"])
        if edit and self.last.get(step["turn"]) != ():
            threading.Thread(target=self._after_step, args=(step, edit), daemon=True, name="step-state").start()

    def _after_step(self, step: dict, edit: dict) -> None:
        turn, began = step["turn"], time.monotonic()
        with suppress(OSError, sqlite3.Error):             # OpenTeam ends, or the folder is gone
            tree, _ = state(edit["folder"], STEP_S, edit["before"])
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
            self._unref(repo, idents)
        for row in rows:
            if row["turn"]:
                self.db.run("UPDATE steps SET saved=NULL WHERE saved IS NOT NULL AND turn=?", row["turn"])
            self.db.run("DELETE FROM edits WHERE id=?", row["id"])

    @staticmethod
    def _unref(repo: str, idents: list[int]) -> None:
        if Path(repo).is_dir():
            git_ = records.at if records.is_record(repo) else folders.git
            known = git_(repo, "for-each-ref", "--format=%(refname)", *(ref(i, "") for i in idents)).stdout.split()
            git_(repo, "update-ref", "--stdin", data="".join(f"delete {name}\n" for name in known))
            if records.is_record(repo):
                (Path(repo) / "dropped").touch(mode=0o600)

    def forget(self, rooms: list[str], runs: list[tuple[str, int]]) -> None:
        """Conversations were deleted: nothing of their files is kept either."""
        rows = self.db.all(f"SELECT * FROM edits WHERE room IN ({','.join('?' * len(rooms))})", *rooms)
        self.drop(rows)
        removal.forget(self.core, rooms)
        for record in {Path(r["repo"]) for r in rows if records.is_record(r["repo"])}:
            if not self._used(record, rooms):
                records.remove(record)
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
        for record in records.root().iterdir() if records.root().is_dir() else ():
            self._tidy(record)
        for repo in {r["repo"] for r in self.db.all("SELECT DISTINCT repo FROM edits WHERE ended IS NOT NULL AND before IS NOT NULL")} - {str(r) for r in records.root().glob("*")}:
            self._keep_within(repo)

    def _used(self, record: Path, without=()) -> bool:
        """Whether a conversation still works in the folder of this record."""
        return any(records.of(r["cwd"]) == record for r in self.db.all("SELECT DISTINCT cwd FROM main.rooms WHERE id NOT IN (SELECT value FROM json_each(?))", json.dumps(list(without))))

    def _tidy(self, record: Path) -> None:
        """Nothing is kept for longer than somebody can go back to it, and no record grows without end: then the oldest states go."""
        rows = self.db.all("SELECT * FROM edits WHERE repo=? ORDER BY id", str(record))
        if not rows:
            records.empty(record) if self._used(record) else records.remove(record)
            return
        if not records.untidy(record):
            return
        held = [r for r in rows if r["before"] and r["ended"]]
        if records.tidy(record) > records.RECORD and held:           # once each time: the room is free only when that is an hour old
            some = held[:len(held) // 2 + 1]
            self._unref(str(record), [r["id"] for r in some])
            for r in some:
                self.db.update("edits", r["id"], before=None, after=None, why="the states of this folder took too much room, so the oldest were removed")
                self.db.run("UPDATE steps SET saved=NULL WHERE turn=?", r["turn"])

    def _keep_within(self, repo: str, budget: int = records.RECORD) -> None:
        """The states in a git repository take room in its own store. When they take more than a record may, the oldest go, as there."""
        spent = self.spent(repo)
        held = self.db.all("SELECT * FROM edits WHERE repo=? AND before IS NOT NULL AND ended IS NOT NULL ORDER BY id", repo)
        if spent is None or spent <= budget or not held:
            return
        some = held[:len(held) // 2 + 1]
        self._unref(repo, [r["id"] for r in some])
        for r in some:
            self.db.update("edits", r["id"], before=None, after=None, why="the states of this project took too much room, so the oldest were removed")
            self.db.run("UPDATE steps SET saved=NULL WHERE turn=?", r["turn"])

    @staticmethod
    def spent(repo: str) -> int | None:
        """Bytes that the states take in a git repository beyond its own history. None: git cannot tell."""
        if not Path(repo).is_dir():
            return None
        mine = folders.git(repo, "for-each-ref", "--format=%(refname)", "refs/openteam/e/").stdout.split()
        if not mine:
            return 0
        theirs = folders.git(repo, "for-each-ref", "--format=%(refname)", "refs/heads", "refs/tags", "refs/remotes", "refs/stash").stdout.split()
        done = folders.git(repo, "rev-list", "--objects", "--disk-usage", "--stdin", data="".join(f"{n}\n" for n in mine) + "".join(f"^{n}\n" for n in theirs), timeout=300)
        return int(done.stdout.strip()) if done.returncode == 0 and done.stdout.strip().isdigit() else None

    # ---- what the person changed by hand

    def by_hand(self, cwd: str, since: float) -> set[str]:
        """The files that the person changed on the page in this folder since then, named from its top."""
        if not self.db.one("SELECT 1 FROM edits WHERE seat=? AND at>?", HAND, since):
            return set()
        rows = self.db.all("SELECT files FROM edits WHERE seat=? AND at>? AND folder=? AND files IS NOT NULL", HAND, since, top_of(cwd))
        return {name for row in rows for name in json.loads(row["files"])}

    def mine(self, room: dict) -> list[dict]:
        """The same for one conversation and the page, the latest first. Without `edit` it cannot be undone."""
        family = self.core.family(room["id"])
        rows = self.db.all(f"SELECT * FROM edits WHERE seat=? AND files IS NOT NULL AND room IN ({','.join('?' * len(family))}) ORDER BY id DESC LIMIT 50", HAND, *family)
        return [{"edit": r["id"] if r["before"] and r["after"] else None, "name": name, "at": r["at"]} for r in rows for name in json.loads(r["files"])]

    def not_its_own(self, cwd: str, run: dict) -> set[str]:
        """The files that only the person changed while this run went on. Its trees were taken before and after, so they show them too."""
        since = run["started"] - 60                      # the tree before it is a little older than the run
        mine = self.by_hand(cwd, since)
        rows = self.db.all("SELECT files FROM edits WHERE folder=? AND at>? AND (turn IS NOT NULL OR task IS NOT NULL)", top_of(cwd), since) if mine else []
        return mine - {name for r in rows for name in json.loads(r["files"])} if all(r["files"] for r in rows) else set()

    # ---- what one run changed

    def of_run(self, cwd: str, run: dict, now: dict | None = None) -> dict:
        """The files that a run changed, with their patches; `saved` is the state from before it, if there is one."""
        if records.of(cwd):
            return self._recorded(top_of(cwd), self._rows(cwd, run))
        before = json.loads(run["tree_before"] or "{}")
        names = folders.changed(cwd, before, json.loads(run["tree_after"]) if run["tree_after"] and now is None else now or folders.tree(cwd))
        names = [n for n in names if n not in self.not_its_own(cwd, run)] if names else []
        rows = self._rows(cwd, run) if names else []
        saved = rows[0]["before"] if rows else git(cwd, "rev-parse", "--verify", "-q", f"refs/openteam/{run['id']}").stdout.strip()     # as earlier versions kept it
        return {"names": names, "saved": saved, "files": [], "cut": False, **(folders.diff(cwd, saved or before.get("head") or "HEAD", names) if names else {})}

    def of_talk(self, room: dict) -> dict:
        """The same for everything that a conversation changed in a folder that is no git repository."""
        family = self.core.family(room["id"])
        top = top_of(room["cwd"])
        return self._recorded(top, self.db.all(f"SELECT * FROM edits WHERE folder=? AND room IN ({','.join('?' * len(family))}) ORDER BY id", top, *family))

    def _recorded(self, top: str, rows: list[dict]) -> dict:
        """What these changes did, by the record: the files that they changed and that differ now from the state before the first of them.
        `apart` is what they changed without its content being kept, `left` what is never kept here, and `why` says why there is nothing to show."""
        out = {"names": [], "saved": None, "files": [], "cut": False, "apart": {}, "left": {}, "runs": [], "why": records.as_of_now(next((r["why"] for r in reversed(rows) if not r["before"]), None)) or records.refused(top)}
        rows = [r for r in rows if r["before"] and reached(r)]
        if not rows or not records.of(top):
            return out
        now, why = state(top, like=rows[-1]["before"])
        now = now or rows[-1]["after"]
        if not now:
            return {**out, "why": why}
        changes = [(r["before"], r["after"] or now) for r in rows if r["after"] or not r["ended"]]
        apart = not_kept(top, changes)
        names = {n for a, b in changes for n in _differ(top, a, b)} - apart.keys()
        differ = {n: v for n, v in _differ(top, rows[0]["before"], now).items() if n in names}
        left = {name: why for name, why in records.not_kept(top, now).items() if name not in apart}
        runs = self.db.all("SELECT DISTINCT t.room, t.run FROM turns t WHERE t.id IN (SELECT value FROM json_each(?)) ORDER BY t.run", json.dumps([r["turn"] for r in rows if r["turn"]]))
        return {**out, "runs": [[r["room"], r["run"]] for r in runs], **folders.between(top, rows[0]["before"], now, differ, git), "names": sorted(names), "saved": rows[0]["before"], "apart": apart, "left": left}

    def did(self, cwd: str, *, turn: int | None = None, run: int | None = None) -> list[str] | None:
        """The files that a turn or a run changed, where only the record knows it. None: not known."""
        if not records.of(cwd):
            return None
        rows = self.db.all("SELECT e.* FROM edits e JOIN main.turns t ON t.id=e.turn WHERE (t.id=? OR t.run=?) ORDER BY e.id", turn, run)
        if not all(r["before"] and r["after"] and records.is_record(r["repo"]) and reached(r) for r in rows):
            return None
        return sorted({n for r in rows for n in _differ(r["folder"], r["before"], r["after"])})

    def _rows(self, cwd: str, run: dict) -> list[dict]:
        return self.db.all("SELECT e.* FROM edits e JOIN main.turns t ON t.id=e.turn WHERE t.run=? AND e.folder=? ORDER BY e.id", run["id"], top_of(cwd))

    def take_back(self, room: dict, run: dict) -> dict:
        """Undo what a run changed; what anybody changed since stays. All of it, or nothing when the same place was changed again. What was
        never kept cannot come back: it `stays`, with the reason."""
        cwd, top = room["cwd"], top_of(room["cwd"])
        names = folders.changed(cwd, json.loads(run["tree_before"] or "{}"), json.loads(run["tree_after"] or "{}"))
        names = [n for n in names if n not in self.not_its_own(cwd, run)] if names else []
        rows, old = self._rows(cwd, run), "" if records.of(top) else git(cwd, "rev-parse", "--verify", "-q", f"refs/openteam/{run['id']}").stdout.strip()
        broken = next((r for r in rows if not (r["before"] and r["after"] and reached(r))), None)
        if broken or not (rows or old):
            raise refuse("no_snapshot", f"This cannot be undone here: {broken['why'] or BEGUN}." if broken else
                         "There is no saved state from before this work, so it cannot be undone here.", 409)
        with self.held(top):
            ident = self.begin(room)
            try:
                now = self.db.value("SELECT before FROM edits WHERE id=?", ident)
                if not now:
                    raise refuse("no_snapshot", f"This cannot be undone here: {self.db.value('SELECT why FROM edits WHERE id=?', ident)}.", 409)
                changes = [(r["after"], r["before"]) for r in reversed(rows)]
                stays = not_kept(top, changes)
                if not rows:
                    later = set(folders.changed(cwd, json.loads(run["tree_after"] or "{}"), folders.tree(cwd))) & set(names)
                    target, unfit = (now, sorted(later)) if later else fit(top, now, [(now, old)], names)
                else:
                    target, unfit = fit(top, now, changes)
                unfit = [name for name in unfit if name not in stays]
                if unfit:
                    raise refuse("changed_since", f"Changed again at the same place since then: {', '.join(unfit[:5])}. Nothing was undone.", 409)
                if stays and tree_of(top, now) == target:
                    raise refuse("not_kept", f"Nothing was undone. {told(stays)}", 409)
                done = lay(top, now, target)
            finally:
                self.end(ident)
        return {"names": names or [*done["restored"], *done["removed"]], **done, **({"stays": stays} if stays else {})}
