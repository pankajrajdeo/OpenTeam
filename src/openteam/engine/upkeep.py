"""The room OpenTeam takes: a warning before the disk is full, and the upkeep of the database.

What fills the database are the outputs of commands and reads that nobody opens again. `reclaim` takes those out for conversations that have been
quiet for a month, and the news that the page needed once, and then gives the room back to the disk. The messages, the answers, the changes,
failed steps and everything of a conversation that is at work stay. With `dry` it only says what it would free.
"""
from __future__ import annotations

import json
import logging
import shutil
import sqlite3
import threading
import time
from pathlib import Path

from ..system import config
from ..system.callers import Refused
from ..system.routes import route
from .backup import at_work
from .db import ACTIVE

log = logging.getLogger("openteam")

GIB = 1 << 30
LOW = (0.10, 20 * GIB)             # a disk is low when less than the smaller of these is free, and short when less than the smaller of CRITICAL
CRITICAL = (0.03, 5 * GIB)
BIG = GIB                          # a database above this has its old outputs taken out by itself
OLD_DAYS = 30
LOOK_S = 60
EVERY_S = 86_400
LONG = 2_000                       # characters; a longer text of a step that was finished long ago goes
KEEP = ("command", "path", "title", "exit", "added", "removed", "items", "model", "effort", "tokens", "now", "why", "by", "step")     # what a line about a step needs
KINDS = ("command", "read", "search", "web", "tool", "think", "agent")       # an edit and a message stay whole
GONE = "[taken out to save room: {} characters]"


def level(free: int, total: int) -> int:
    """0: enough room. 1: low. 2: short."""
    for number, (share, cap) in ((2, CRITICAL), (1, LOW)):
        if free < min(total * share, cap):
            return number
    return 0


def _thin(value, top: bool = True):
    """The same, with each long text out of it, and how many characters that was."""
    if isinstance(value, str):
        return (GONE.format(f"{len(value):,}"), len(value)) if len(value) > LONG else (value, 0)
    if isinstance(value, dict):
        out, freed = {}, 0
        for key, item in value.items():
            if top and key in KEEP:
                out[key] = item
            else:
                out[key], more = _thin(item, False)
                freed += more
        return out, freed
    if isinstance(value, list):
        pairs = [_thin(x, False) for x in value]
        return [p[0] for p in pairs], sum(p[1] for p in pairs)
    return value, 0


class Upkeep:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.seen: tuple[float, dict | None] = (-LOOK_S, None)
        self.next = 0.0
        self.lock = threading.Lock()
        self.looking = threading.Event()

    # ---- the disk

    def _volumes(self) -> list[tuple[Path, str]]:
        """Where OpenTeam keeps its own, the copies it makes and each project: one place for each disk."""
        places = [(config.home(), "OpenTeam’s own folder")]
        from ..projects import folders
        if folders.copies().is_dir():
            places.append((folders.copies(), "the separate copies"))
        for name, where in list(config.load()["projects"].items())[:40]:
            places.append((Path(str(where)).expanduser(), f"the project {name}"))
        out, disks = [], set()
        for path, what in places:
            try:
                disk = path.stat().st_dev
            except OSError:
                continue
            if disk not in disks:
                disks.add(disk)
                out.append((path, what))
        return out

    def disk(self) -> dict | None:
        """The disk that has the least room left of those that matter, or None when all have enough, as it was looked at last."""
        return self.seen[1]

    def look(self) -> None:
        """Look at the disks. A folder on a disk that does not answer would hold up whoever asks, so only a thread of its own does it."""
        worst = None
        for path, what in self._volumes():
            try:
                use = shutil.disk_usage(path)
            except OSError:
                continue
            number = level(use.free, use.total)
            if number and (worst is None or number > worst["level"] or (number == worst["level"] and use.free / use.total < worst["free"] / worst["total"])):
                worst = {"level": number, "free": use.free, "total": use.total, "what": what}
        self.seen = (time.monotonic(), worst)

    # ---- the database

    def size(self) -> int:
        file = config.home() / "openteam.db"
        return sum(p.stat().st_size for p in (file, file.with_name(file.name + "-wal")) if p.exists())

    def storage(self) -> dict:
        page = self.db.value("PRAGMA page_size")
        return {"size": self.size(), "empty": self.db.value("PRAGMA freelist_count") * page, "old_days": OLD_DAYS,
                "free": shutil.disk_usage(config.home()).free, "work": len(at_work(self.core))}

    def reclaim(self, dry: bool = True, compact: bool = True) -> dict:
        """Take out what nobody needs and, if `compact`, give the room back to the disk. With `dry` nothing is changed."""
        if not self.lock.acquire(blocking=False):
            raise Refused("busy", "The room is being cleared now.", 409)
        try:
            return self._reclaim(dry, compact)
        finally:
            self.lock.release()

    def _reclaim(self, dry: bool, compact: bool) -> dict:
        old = time.time() - OLD_DAYS * 86_400
        quiet = "room IN (SELECT id FROM main.rooms WHERE updated<?) AND room NOT IN (SELECT room FROM main.runs WHERE state IN ({}))".format(",".join("?" * len(ACTIVE)))
        args = (old, *ACTIVE)
        freed, steps = 0, 0
        last = 0
        while True:
            rows = self.db.all(f"SELECT id, detail FROM main.steps WHERE id>? AND state='done' AND kind IN ({','.join('?' * len(KINDS))}) AND length(detail)>? AND {quiet} "
                               "ORDER BY id LIMIT 200", last, *KINDS, LONG, *args)
            if not rows:
                break
            last = rows[-1]["id"]
            with self.db.tx():
                for row in rows:
                    detail, more = _thin(json.loads(row["detail"]))
                    if more:
                        freed, steps = freed + more, steps + 1
                        if not dry:
                            self.db.run("UPDATE steps SET detail=? WHERE id=?", json.dumps(detail, ensure_ascii=False), row["id"])
        checks = self.db.one("SELECT count(*) AS n, coalesce(sum(length(output)-?),0) AS bytes FROM check_runs WHERE ended<? AND length(output)>?", LONG, old, 2 * LONG)
        freed += checks["bytes"]
        if checks["n"] and not dry:
            with self.db.tx():
                self.db.run("UPDATE check_runs SET output=substr(output, -?) WHERE ended<? AND length(output)>?", LONG, old, 2 * LONG)
        news = self.db.one("SELECT count(*) AS n, coalesce(sum(length(data)),0) AS bytes FROM events WHERE at<?", old)
        freed += news["bytes"]
        if news["n"] and not dry:
            with self.db.tx():
                self.db.run("DELETE FROM events WHERE at<?", old)
        before, empty = self.size(), self.db.value("PRAGMA freelist_count") * self.db.value("PRAGMA page_size")
        out = {"dry": dry, "steps": steps, "checks": checks["n"], "news": news["n"], "freed": freed, "size": before, "empty": empty, "compacted": False, "why": None}
        if not compact:
            return out
        if at_work(self.core):
            out["why"] = "The room is given back to the disk when nobody is at work."
        elif not dry and shutil.disk_usage(config.home()).free < before + 100_000_000:
            out["why"] = "The disk has too little room to make the database smaller now. It is made smaller the next time."
        elif not dry:
            try:
                self.db.compact()
            except sqlite3.OperationalError:
                out["why"] = "The database is in use at this moment, so it was not made smaller. Try again."
            else:
                out.update(compacted=True, size_after=self.size())
        return out

    # ---- now and then

    def tick(self) -> None:
        """Every minute the disks are looked at; once a day a database over a gibibyte has its old outputs taken out. Making it smaller is for the person to ask."""
        if time.monotonic() - self.seen[0] >= LOOK_S and not self.looking.is_set():
            self.looking.set()
            threading.Thread(target=self._look, daemon=True, name="disk").start()
        if time.monotonic() < self.next:
            return
        self.next = time.monotonic() + EVERY_S
        from ..projects import removal
        removal.expire(self.core)
        if self.size() > BIG:
            threading.Thread(target=self._daily, daemon=True, name="upkeep").start()

    def _look(self) -> None:
        try:
            self.look()
        except Exception:
            log.exception("the disks could not be looked at")
        finally:
            self.seen = (time.monotonic(), self.seen[1])
            self.looking.clear()

    def _daily(self) -> None:
        try:
            done = self.reclaim(dry=False, compact=False)
            log.info("the database was %s MB; %s MB of old output were taken out", done["size"] // 1_000_000, done["freed"] // 1_000_000)
        except Refused:
            pass
        except Exception:
            log.exception("the upkeep of the database failed")


# ---- the ways in -----------------------------------------------------------------------------------------------

@route("GET", "/api/storage", "owner", "web", here=True)
def _storage(call):
    return call.core.upkeep.storage()


@route("POST", "/api/storage/reclaim", "owner", "web", here=True)
def _reclaim(call):
    return call.core.upkeep.reclaim(dry=call.args.get("dry") is not False)

