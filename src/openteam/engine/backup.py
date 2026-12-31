"""Backups of what OpenTeam keeps: made every day and on demand, kept for a while, and put back.

A backup is one file, `openteam-DATE-TIME-KIND.tar.gz`, in `~/.openteam/backups` or the folder that `[backup] folder` of config.toml names. It holds the
database (made with SQLite's own copy, so it is whole while OpenTeam works) and the small files that are the person's own: config.toml, the list of
projects, tools and skills, and what the team remembers. It never holds keys, tokens or sign-ins, so that a copy in a cloud folder gives nothing away,
nor the attachments, the saved states of files or the programs' models, which are large and can be made again or fetched again.

Restoring replaces all of that. It waits while anybody is at work, makes a backup of the present first, and keeps who may sign in and write as it is now:
what was granted on this computer is never rolled back by a file.
"""
from __future__ import annotations

import io
import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
import tarfile
import threading
import time
from pathlib import Path, PurePosixPath

from .. import __version__
from ..system import config
from ..system.callers import Refused
from ..system.routes import route
from .db import ACTIVE, DB, MIGRATIONS

log = logging.getLogger("openteam")

FORMAT = 1
KINDS = ("auto", "manual", "before-restore", "before-delete", "imported")
FILES = ("config.toml", "projects.json", "tools.json", "skills.json")
FOLDERS = ("memory", "skills")
ACCESS = ("tokens", "devices", "grants")         # who may sign in and write: never taken back by a restore
EVERY_S = 86_400
LOOK_S = 600
RETRY_S = 3_600
DAILY_DAYS, WEEKLY_WEEKS, OTHERS = 14, 8, 10        # what is kept: each day of two weeks, each week of two months, ten that the person asked for
PART = 100_000_000                                  # bytes of one small file of the settings
STAMP = "%Y%m%d-%H%M%S"
NAME = re.compile(rf"openteam-(\d{{8}}-\d{{6}})(-\d+)?-({'|'.join(KINDS)})\.tar\.gz")


def _named(kind: str, stamp: str, more: int = 0) -> str:
    return f"openteam-{stamp}{f'-{more}' if more else ''}-{kind}.tar.gz"


def folder() -> Path:
    where = str((config.load().get("backup") or {}).get("folder") or "").strip()
    if not where:
        return config.home() / "backups"
    path = Path(where).expanduser()
    if not path.is_absolute():
        raise config.ConfigError("config.toml: backup.folder must be a full path")
    return path


def shown(path: Path) -> str:
    user = Path.home()
    return f"~/{path.relative_to(user).as_posix()}" if path.is_relative_to(user) else str(path)


def _parse(name: str) -> tuple[float, str] | None:
    """When a backup was made and why, from its name."""
    found = NAME.fullmatch(name)
    try:
        return (time.mktime(time.strptime(found[1], STAMP)), found[3]) if found else None
    except (ValueError, OverflowError):
        return None


def listed(where: Path | None = None) -> list[dict]:
    """The backups there are, the newest first."""
    out = []
    for item in (where or folder()).glob("openteam-*.tar.gz") if (where or folder()).is_dir() else ():
        found = _parse(item.name)
        if found and item.is_file():
            out.append({"name": item.name, "at": found[0], "kind": found[1], "size": item.stat().st_size})
    return sorted(out, key=lambda b: (b["at"], b["name"]), reverse=True)


def keep(items: list[dict], now: float | None = None) -> set[str]:
    """Which backups stay: the automatic ones of the last days, one of each week for some weeks, and the latest that the person made."""
    now = now or time.time()
    stay = {i["name"] for i in items if i["kind"] == "auto" and now - i["at"] <= DAILY_DAYS * 86_400}
    weeks: dict[int, str] = {}
    for i in items:            # the newest of a week stays
        if i["kind"] == "auto" and now - i["at"] <= WEEKLY_WEEKS * 7 * 86_400:
            weeks.setdefault(int(i["at"] // (7 * 86_400)), i["name"])
    others = [i["name"] for i in items if i["kind"] != "auto"][:OTHERS]
    return stay | set(weeks.values()) | set(others)


def prune(where: Path | None = None, now: float | None = None) -> int:
    where = where or folder()
    items = listed(where)
    gone = [i["name"] for i in items if i["name"] not in keep(items, now)]
    for name in gone:
        (where / name).unlink(missing_ok=True)
    for left in (*where.glob(".making-*"), *where.glob(".restoring-*")) if where.is_dir() else ():       # an earlier one that broke off
        if time.time() - left.stat().st_mtime > 86_400:
            shutil.rmtree(left, ignore_errors=True)
    return len(gone)


# ---- making one ------------------------------------------------------------------------------------------------

def snapshot(source: Path, target: Path) -> int:
    """A whole copy of a database that is in use, and its version of the schema. The copy is looked at before it is trusted."""
    one = sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
    two = sqlite3.connect(target)
    try:
        one.backup(two)
        two.execute("PRAGMA journal_mode=DELETE")
        if two.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise Refused("damaged", "The database itself is damaged, so no backup was made from it.", 500,
                          next="Restore the latest backup with `openteam restore`.")
        return two.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.Error as error:
        raise Refused("not_saved", f"The database could not be copied: {error}.", 500) from None
    finally:
        one.close()
        two.close()


def _free(path: Path) -> int:
    probe = path
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    return shutil.disk_usage(probe).free


def make(kind: str = "manual", where: Path | None = None, now: float | None = None) -> dict:
    """Write one backup. `where` is another folder than the usual."""
    source = config.home() / "openteam.db"
    where = where or folder()
    if not source.exists():
        raise Refused("nothing", "OpenTeam has saved nothing yet, so there is nothing to back up.", 409)
    size = source.stat().st_size + (source.with_name(source.name + "-wal").stat().st_size if source.with_name(source.name + "-wal").exists() else 0)
    if _free(where) < 2 * size + 50_000_000:
        raise Refused("disk_full", f"There is too little room on the disk of {shown(where)} for a backup. It needs about {(2 * size + 50_000_000) // 1_000_000:,} MB.", 507,
                      next="Free some room, or name a folder on another disk under [backup] in config.toml.")
    stamp, more = time.strftime(STAMP, time.localtime(now)), 0
    while (final := where / _named(kind, stamp, more)).exists():
        more += 1
    try:
        where.mkdir(parents=True, exist_ok=True, mode=0o700)
        work = where / f".making-{secrets.token_hex(4)}"
        work.mkdir(mode=0o700)
    except OSError as error:
        raise Refused("not_saved", f"Backups cannot be written to {shown(where)}: {error.strerror or error}.", 500,
                      next="Name another folder under [backup] in config.toml.") from None
    try:
        schema = snapshot(source, work / "openteam.db")
        manifest = json.dumps({"format": FORMAT, "openteam": __version__, "at": now or time.time(), "kind": kind, "schema": schema}).encode()
        with tarfile.open(work / "out.tar.gz", "w:gz", compresslevel=3) as tar:
            info = tarfile.TarInfo("manifest.json")
            info.size, info.mtime = len(manifest), int(time.time())
            tar.addfile(info, io.BytesIO(manifest))
            tar.add(work / "openteam.db", "openteam.db")
            for name in FILES:
                path = config.home() / name
                if path.is_file() and not path.is_symlink() and path.stat().st_size <= PART:
                    tar.add(path, f"settings/{name}")
            for name in FOLDERS:
                for path in sorted((config.home() / name).rglob("*")) if (config.home() / name).is_dir() else ():
                    if path.is_file() and not path.is_symlink() and path.stat().st_size <= PART:
                        tar.add(path, f"settings/{name}/{path.relative_to(config.home() / name).as_posix()}")
        os.chmod(work / "out.tar.gz", 0o600)
        os.replace(work / "out.tar.gz", final)
    except OSError as error:
        raise Refused("not_saved", f"The backup could not be written to {shown(where)}: {error.strerror or error}.", 500) from None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return {"name": final.name, "at": _parse(final.name)[0], "kind": kind, "size": final.stat().st_size, "folder": shown(where)}


# ---- putting one back ------------------------------------------------------------------------------------------

def unpack(path: Path, into: Path) -> dict:
    """Read a backup into a folder, and say what it is. Only what a backup holds is written, and only inside the folder."""
    bad = Refused("not_backup", "This file is not a backup that OpenTeam made.", 400)
    try:
        with tarfile.open(path, "r:gz") as tar:
            members = {m.name: m for m in tar.getmembers()}
            manifest = json.loads(tar.extractfile(members["manifest.json"]).read(100_000))
            if manifest.get("format") != FORMAT or "openteam.db" not in members or not members["openteam.db"].isreg():
                raise bad
            for name, member in members.items():
                parts = PurePosixPath(name).parts
                if name == "openteam.db":
                    target = into / name
                elif parts[:1] == ("settings",) and len(parts) > 1 and member.isreg() and ".." not in parts and not PurePosixPath(name).is_absolute() and (
                        (len(parts) == 2 and parts[1] in FILES) or (len(parts) > 2 and parts[1] in FOLDERS)) and member.size <= PART:
                    target = into.joinpath(*parts)
                else:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                with tar.extractfile(member) as source, open(target, "wb") as out:
                    shutil.copyfileobj(source, out)
    except (tarfile.TarError, EOFError, KeyError, ValueError, AttributeError):
        raise bad from None
    except OSError as error:
        raise Refused("not_saved", f"The backup could not be read: {error.strerror or error}.", 500) from None
    return manifest


def _rows(db: sqlite3.Connection, table: str) -> list[dict]:
    db.row_factory = sqlite3.Row
    return [dict(r) for r in db.execute(f"SELECT * FROM {table}")]


def _access(source: Path) -> dict[str, list[dict]]:
    """Who may sign in and write now, from a database that is in use."""
    if not source.exists():
        return {}
    db = sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
    try:
        return {t: _rows(db, t) for t in ACCESS}
    except sqlite3.Error:
        return {}
    finally:
        db.close()


def prepare(stage: Path, access: dict[str, list[dict]]) -> dict:
    """The database of a backup, checked, brought up to date with this version, and with who may sign in and write now. Returns its manifest facts."""
    file = stage / "openteam.db"
    check = sqlite3.connect(file)
    try:
        problem = check.execute("PRAGMA integrity_check").fetchone()[0]
        version = check.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.Error as error:
        problem, version = str(error), 0
    finally:
        check.close()
    if problem != "ok":
        raise Refused("damaged", "This backup is damaged, so nothing was changed.", 400, next="Take an earlier one.")
    if version > len(MIGRATIONS):
        raise Refused("too_new", "This backup was made by a newer OpenTeam than this one, so nothing was changed.", 409, next="Update OpenTeam first.")
    db = DB(file)                              # brings it to the schema of this version
    try:
        with db.tx():
            for table, rows in access.items():
                db.run(f"DELETE FROM {table}")
                for row in rows:
                    db.run(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", *row.values())
        rooms = db.value("SELECT count(*) FROM main.rooms")
    finally:
        db.close()
    return {"rooms": rooms}


def put_settings_back(stage: Path) -> None:
    """The small files of a backup replace those that are there; the folders become what they were."""
    home, source = config.home(), stage / "settings"
    for name in FILES:
        if (source / name).is_file():
            config.write_private(home / name, (source / name).read_text(encoding="utf-8", errors="surrogateescape"))
    for name in FOLDERS:
        new, old = home / f".{name}.new", home / f".{name}.old"
        shutil.rmtree(new, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)
        if (source / name).is_dir():
            shutil.copytree(source / name, new)
        if (home / name).exists():
            os.replace(home / name, old)
        if new.exists():
            os.replace(new, home / name)
        shutil.rmtree(old, ignore_errors=True)


def named(value: str) -> Path:
    """A backup of the folder by its name, or a file anywhere that the person points to."""
    here = folder() / value
    if value and "/" not in value and here.is_file():
        return here
    path = Path(value).expanduser()
    if not path.is_file():
        raise Refused("not_found", f"There is no backup {value!r}.", 404, next="`openteam restore` lists them.")
    return path


def restore_offline(value: str) -> dict:
    """With nothing running: the database file is replaced. What is there now is kept as a backup first."""
    path = named(value)
    home = config.home()
    stage = folder() / f".restoring-{secrets.token_hex(4)}"
    stage.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        manifest = unpack(path, stage)
        prepare(stage, _access(home / "openteam.db"))
        before = make("before-restore") if (home / "openteam.db").exists() else None
        for name in ("openteam.db-wal", "openteam.db-shm"):
            (home / name).unlink(missing_ok=True)
        shutil.copyfile(stage / "openteam.db", home / ".openteam.db.new")
        os.chmod(home / ".openteam.db.new", 0o600)
        os.replace(home / ".openteam.db.new", home / "openteam.db")
        put_settings_back(stage)
        prune()
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return {"restored": path.name, "at": manifest["at"], "before": before and before["name"]}


def take_in(value: str) -> str:
    """A backup from anywhere is looked at and put among the others. Returns its name."""
    path = named(value)
    if path.parent == folder() and _parse(path.name):
        return path.name
    with_manifest = Path(config.home() / "run" / f"look-{secrets.token_hex(4)}")
    with_manifest.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        manifest = unpack(path, with_manifest)
    finally:
        shutil.rmtree(with_manifest, ignore_errors=True)
    where = folder()
    where.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp, more = time.strftime(STAMP, time.localtime(manifest["at"])), 0
    while (target := where / _named("imported", stamp, more)).exists():
        more += 1
    shutil.copyfile(path, target)
    os.chmod(target, 0o600)
    return target.name


# ---- in the daemon ---------------------------------------------------------------------------------------------

def at_work(core) -> list[str]:
    """The conversations in which somebody is at work, or waits for the person, or a check runs."""
    names = [r["name"] for r in core.db.all(f"SELECT DISTINCT o.name FROM main.runs r JOIN main.rooms o ON o.id=r.room WHERE r.state IN ({','.join('?' * len(ACTIVE))}) "
                                            "ORDER BY o.name", *ACTIVE)]
    names += [r["name"] for r in core.db.all("SELECT DISTINCT o.name FROM check_runs c JOIN main.rooms o ON o.id=c.room WHERE c.state='running'")]
    return list(dict.fromkeys(names))


class Backups:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.lock = threading.Lock()
        self.next = 0.0

    def status(self) -> dict:
        items = listed()
        failed = self.core._setting("backup_failed")
        return {"folder": shown(folder()), "backups": items[:40], "last": items[0] if items else None, "failed": failed,
                "work": len(at_work(self.core)), "making": self.lock.locked()}

    def make(self, kind: str = "manual") -> dict:
        if not self.lock.acquire(blocking=False):
            raise Refused("busy", "A backup is being made now.", 409)
        try:
            done = make(kind)
            prune()
            with self.db.tx():
                self.core._set("backup_failed", None)
            return done
        except Refused as error:
            if kind == "auto":
                with self.db.tx():
                    self.core._set("backup_failed", {"at": time.time(), "why": error.message, "next": error.next})
            raise
        finally:
            self.lock.release()

    def tick(self) -> None:
        """Once a day, when something changed since the last backup, and once there is something to keep."""
        if time.monotonic() < self.next or self.lock.locked():
            return
        self.next = time.monotonic() + LOOK_S
        now = time.time()
        failed = self.core._setting("backup_failed")
        if failed and now - failed["at"] < RETRY_S:
            return
        last = max((i["at"] for i in listed() if i["kind"] in ("auto", "manual")), default=0)
        db = config.home() / "openteam.db"
        changed = max((p.stat().st_mtime for p in (db, db.with_name(db.name + "-wal")) if p.exists()), default=0)
        if now - last < EVERY_S or (last and changed < last) or not self.db.value("SELECT 1 FROM main.rooms LIMIT 1"):
            return
        threading.Thread(target=self._auto, daemon=True, name="backup").start()

    def _auto(self) -> None:
        try:
            self.make("auto")
        except Refused as error:
            log.warning("the daily backup failed: %s", error.message)
        except Exception:
            log.exception("the daily backup failed")

    def restore(self, name: str) -> dict:
        """Put a backup of the folder back. It waits while somebody works, and what is there now is kept first."""
        if _parse(name) is None or not (folder() / name).is_file():
            raise Refused("not_found", "This backup is not there any more.", 404)
        if not self.lock.acquire(blocking=False):
            raise Refused("busy", "A backup is being made now. Try again in a moment.", 409)
        stage = folder() / f".restoring-{secrets.token_hex(4)}"
        try:
            self._idle()
            stage.mkdir(parents=True, exist_ok=True, mode=0o700)
            manifest = unpack(folder() / name, stage)
            prepare(stage, {t: self.db.all(f"SELECT * FROM {t}") for t in ACCESS})
            with self.db.changed:                      # the database's own lock: nobody can begin now
                self._idle()
                before = make("before-restore")
                try:
                    self.db.replace_with(stage / "openteam.db")
                except (ValueError, sqlite3.Error) as error:
                    raise Refused("not_restored", f"The backup could not be put back: {error}. Nothing was changed.", 500) from None
                try:
                    put_settings_back(stage)
                except OSError as error:
                    raise Refused("half", f"The conversations were put back, but the settings could not: {error.strerror or error}.", 500,
                                  next=f"What was there before is in the backup {before['name']}.") from None
            prune()
            return {"restored": name, "at": manifest["at"], "before": before["name"]}
        finally:
            shutil.rmtree(stage, ignore_errors=True)
            self.lock.release()

    def _idle(self) -> None:
        if self.core.holding:
            raise Refused("busy", "Files are being changed now, so nothing was put back.", 409, next="Try again in a moment.")
        busy = at_work(self.core)
        if busy:
            what = f"“{busy[0]}”" if len(busy) == 1 else f"{len(busy)} conversations"
            raise Refused("busy", f"The team is at work in {what}, so nothing was put back.", 409, next="Wait until it is done, or stop it, then restore.")


# ---- the ways in -----------------------------------------------------------------------------------------------

@route("GET", "/api/backups", "owner", "web", here=True)
def _status(call):
    return call.core.backups.status()


@route("POST", "/api/backups", "owner", "web", here=True)
def _make(call):
    return call.core.backups.make("manual")


@route("POST", "/api/backups/restore", "owner", "web", here=True)
def _restore(call):
    return call.core.backups.restore(str(call.args.get("name") or ""))


@route("POST", "/api/backups/import", "owner", here=True)
def _import(call):
    """For the command line while the daemon runs: a file that the person names is put among the backups."""
    return {"name": take_in(str(call.args.get("path") or ""))}
