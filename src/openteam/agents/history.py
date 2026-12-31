"""Earlier sessions: what the person's own CLIs saved on this computer, listed and searched.

Only the programs that the person chose are read (`chosen`), in the login folders that OpenTeam knows for them, and only to be listed
here. Their files are never written, moved or sent. What is learnt of each file is kept in a cache of our own (`earlier.db` in the
home of OpenTeam, readable by the owner only), with its text cleaned and secrets removed. A file is read again only when its size or
time changed. The cache can be thrown away at any moment: the next look builds it anew.

The words of a search may carry `agent:`, `since:`, `folder:` and `branch:`. Everything else is looked for in the titles and texts.
"""
from __future__ import annotations

import hashlib
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from ..system import config
from ..system.outside import line, tidy
from ..system.redact import redact
from .adapters import ADAPTERS, account_dir
from .adapters.past import Past, Unreadable

FORM = 2                    # the cache is made anew when this changes
TEXT = 24_000               # characters of each session that can be searched
FRESH_S = 30                # a look that is younger is not made again
PAGE = 50
SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
  path TEXT PRIMARY KEY, key TEXT NOT NULL UNIQUE, harness TEXT NOT NULL, account TEXT NOT NULL, size INTEGER NOT NULL, mtime REAL NOT NULL,
  id TEXT, folder TEXT, branch TEXT, model TEXT, title TEXT, started REAL, updated REAL, count INTEGER NOT NULL DEFAULT 0, problem TEXT);
CREATE INDEX IF NOT EXISTS sessions_updated ON sessions(updated);
CREATE TABLE IF NOT EXISTS brought (harness TEXT NOT NULL, id TEXT NOT NULL, room TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY (harness, id));
"""


def readers() -> dict:
    """The programs that keep sessions we can read, by name."""
    return {name: a for name, a in ADAPTERS.items() if a.past}


def logins(name: str) -> list[tuple[str, Path]]:
    """(login, folder) of each login of a program: its usual one, then those of the config."""
    adapter, out = ADAPTERS[name], []
    accounts = config.load()["accounts"].get(name) or {}
    if "main" not in accounts:
        out.append(("main", adapter.past.usual()))
    for login in accounts:
        folder = account_dir(name, login) if adapter.account_var else None
        if folder and all(Path(folder) != f for _, f in out):
            out.append((login, Path(folder)))
    return out


def clean(text: str) -> str:
    return redact(tidy(text).text)


def key_of(path: str) -> str:
    return hashlib.sha256(path.encode()).hexdigest()[:16]


# ---- what a search asks --------------------------------------------------------------------------------------------------------

ASKS = re.compile(r'(?i)\b(agent|since|folder|branch):(?:"([^"]*)"|(\S+))')
SPANS = {"h": 3600, "d": 86400, "w": 7 * 86400, "m": 30 * 86400, "y": 365 * 86400}


def since(value: str, now: float) -> float | None:
    """`3d`, `2w`, `12h`, `today`, `yesterday` or a date such as 2026-05-01."""
    value = value.lower()
    midnight = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
    if value in ("today", "yesterday"):
        return (midnight - timedelta(days=value == "yesterday")).timestamp()
    found = re.fullmatch(r"(\d+)\s*([hdwmy])", value)
    if found:
        return now - int(found[1]) * SPANS[found[2]]
    try:
        return datetime.fromisoformat(value).timestamp()
    except ValueError:
        return None


def ask(query: str, now: float | None = None) -> dict:
    """{"agent", "since", "folder", "branch", "words", "wrong"} from what the person typed."""
    out, now = {"words": [], "wrong": []}, now or time.time()
    for found in ASKS.finditer(query or ""):
        name, value = found[1].lower(), found[2] if found[2] is not None else found[3]
        if name == "since":
            at = since(value, now)
            if at is None:
                out["wrong"].append(f"since:{value}")
                continue
            value = at
        elif name == "agent":
            wanted = value.lower()
            match = [n for n, a in readers().items() if n.startswith(wanted) or a.label.lower().startswith(wanted) or wanted in a.aliases]
            if not match:
                out["wrong"].append(f"agent:{value}")
                continue
            value = match
        out[name] = value
    out["words"] = [w for w in re.findall(r'[^\s"]+', ASKS.sub(" ", query or "")) if w.strip("*")][:12]
    return out


def matching(words: list[str]) -> str:
    """The words as an FTS5 query: all of them, each also as the start of a longer word."""
    return " ".join('"' + w.replace('"', "").strip("*") + '"*' for w in words if w.replace('"', "").strip("*"))


# ---- the cache -----------------------------------------------------------------------------------------------------------------

class History:
    def __init__(self, path: Path | None = None):
        self.path = path or config.home() / "earlier.db"
        self._lock = threading.RLock()
        self._db: sqlite3.Connection | None = None
        self._scan: threading.Thread | None = None
        self._wanted: set[str] = set()          # the programs chosen now: a look under way reads no other, and stores none
        self._again = False
        self.state = {"scanning": False, "read": 0, "total": 0, "at": 0.0}

    def db(self) -> sqlite3.Connection:
        with self._lock:
            if self._db is None:
                self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                self.path.touch(mode=0o600, exist_ok=True)
                db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None, timeout=10)
                db.row_factory = sqlite3.Row
                if db.execute("PRAGMA user_version").fetchone()[0] != FORM:
                    db.executescript("DROP TABLE IF EXISTS sessions; DROP TABLE IF EXISTS words;")
                db.executescript(SCHEMA)
                try:
                    db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(key UNINDEXED, title, text, tokenize='unicode61 remove_diacritics 2')")
                except sqlite3.OperationalError:     # an SQLite without full text: words are then looked for in the titles
                    pass
                db.execute(f"PRAGMA user_version={FORM}")
                self._db = db
            return self._db

    def _has_words(self) -> bool:
        return bool(self.db().execute("SELECT 1 FROM sqlite_master WHERE name='words'").fetchone())

    def look(self, chosen: list[str], again: bool = False) -> None:
        """Read what changed, in the background. Nothing when one was made a moment ago; `again` looks anew all the same,
        after the look that is under way."""
        with self._lock:
            self._wanted = set(chosen)
            if self._scan and self._scan.is_alive():
                self._again = self._again or again
                return
            if not again and time.time() - self.state["at"] < FRESH_S:
                return
            self.state = {**self.state, "scanning": True, "read": 0, "total": 0}
            self._scan = threading.Thread(target=self._look, args=(list(chosen),), name="earlier-sessions", daemon=True)
            self._scan.start()

    def wait(self, seconds: float = 30) -> None:
        end = time.monotonic() + seconds
        while (scan := self._scan) and scan.is_alive() and time.monotonic() < end:
            scan.join(0.05)

    def _look(self, chosen: list[str]) -> None:
        try:
            found = []
            for name in chosen:
                if name in readers():
                    for login, folder in logins(name):
                        found += [(name, login, path) for path in ADAPTERS[name].past.files(folder)]
            self.state["total"] = len(found)
            with self._lock:
                known = {r["path"]: (r["size"], r["mtime"]) for r in self.db().execute("SELECT path, size, mtime FROM sessions").fetchall()}
            for n, (name, login, path) in enumerate(found, 1):
                if name in self._wanted:
                    self._one(name, login, path, known.get(str(path)))
                self.state["read"] = n
            here = {str(p) for _, _, p in found}
            with self._lock:
                db = self.db()
                gone = [r["path"] for r in db.execute(f"SELECT path FROM sessions WHERE harness IN ({','.join('?' * len(chosen))})", chosen)
                        if r["path"] not in here] if chosen else []
                for path in gone:
                    self._drop(path)
        finally:
            with self._lock:
                self.state = {**self.state, "scanning": False, "at": time.time()}
                again, self._again, self._scan = self._again, False, None
            if again:
                self.look(sorted(self._wanted), again=True)

    def _one(self, name: str, login: str, path: Path, before) -> None:
        try:
            stat = path.stat()
        except OSError:
            return
        if before == (stat.st_size, stat.st_mtime):
            return
        reader, row = ADAPTERS[name].past, {"id": None, "folder": None, "branch": None, "model": None, "title": None, "started": None,
                                            "updated": stat.st_mtime, "count": 0, "problem": None}
        text = ""
        try:
            row["problem"] = reader.problem(path)
            if not row["problem"]:
                past = reader.read(path)
                row.update(id=past.id, folder=past.folder, branch=past.branch and line(past.branch, 120), model=past.model and line(past.model, 80),
                           title=clean(past.title) or None, started=past.started, updated=past.updated or stat.st_mtime, count=past.count)
                text = clean("\n".join(s.text for s in past.said if s.who != "tools")[:TEXT])
                if not past.count:
                    row["problem"] = "empty"
        except Unreadable as why:
            row["problem"] = str(why)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as error:   # a format we do not know: say so, go on
            row["problem"] = f"It could not be read: {type(error).__name__}."
        with self._lock:
            if name not in self._wanted:        # untaken meanwhile: nothing of it is kept
                return
            db, key = self.db(), key_of(str(path))
            db.execute("BEGIN")
            db.execute("INSERT OR REPLACE INTO sessions (path, key, harness, account, size, mtime, id, folder, branch, model, title, started, updated, count, problem) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (str(path), key, name, login, stat.st_size, stat.st_mtime, *row.values()))
            if self._has_words():
                db.execute("DELETE FROM words WHERE key=?", (key,))
                db.execute("INSERT INTO words (key, title, text) VALUES (?,?,?)", (key, row["title"] or "", text))
            db.execute("COMMIT")

    def _drop(self, path: str) -> None:
        db = self.db()
        if self._has_words():
            db.execute("DELETE FROM words WHERE key=?", (key_of(path),))
        db.execute("DELETE FROM sessions WHERE path=?", (path,))

    def forget(self, names: list[str]) -> None:
        """What was kept of these programs. Their own files stay as they are."""
        with self._lock:
            for name in names:
                for r in self.db().execute("SELECT path FROM sessions WHERE harness=?", (name,)).fetchall():
                    self._drop(r["path"])

    # ---- reading the cache --------------------------------------------------------------------------------------------------------

    def find(self, chosen: list[str], query: str = "", ours=(), folder: str | None = None, after: int = 0, limit: int = PAGE) -> dict:
        """One page of the sessions, the newest first. `ours`: ids that OpenTeam made itself; they are not listed, unless brought in."""
        asked, db = ask(query), self.db()
        names = [n for n in chosen if n in (asked.get("agent") or chosen)]
        where, args = [f"s.harness IN ({','.join('?' * len(names))})", "s.problem IS NULL"], [*names]
        if "since" in asked:
            where.append("s.updated >= ?")
            args.append(asked["since"])
        for part in ("folder", "branch"):
            if part in asked:
                where.append(f"s.{part} LIKE ? ESCAPE '\\'")
                args.append("%" + re.sub(r"([%_\\])", r"\\\1", asked[part]) + "%")
        if folder:
            where.append("(s.folder = ? OR s.folder LIKE ? ESCAPE '\\')")
            args += [folder, re.sub(r"([%_\\])", r"\\\1", folder.rstrip("/")) + "/%"]
        words = matching(asked["words"])
        if words and self._has_words():
            where.append("s.key IN (SELECT key FROM words WHERE words MATCH ?)")
            args.append(words)
        elif words:
            for w in asked["words"]:
                where.append("s.title LIKE ?")
                args.append(f"%{w}%")
        if not names:
            where = ["0"]
        with self._lock:
            db.execute("CREATE TEMP TABLE IF NOT EXISTS ours (id TEXT PRIMARY KEY)")
            db.execute("DELETE FROM ours")
            db.executemany("INSERT OR IGNORE INTO ours VALUES (?)", [(i,) for i in ours if i])
            base = ("FROM sessions s LEFT JOIN brought b ON b.harness=s.harness AND b.id=s.id WHERE " +
                    " AND ".join([*where, "(s.id NOT IN (SELECT id FROM ours) OR b.room IS NOT NULL)"]))
            rows = [dict(r) for r in db.execute(f"SELECT s.*, b.room {base} ORDER BY s.updated DESC LIMIT ? OFFSET ?", (*args, limit + 1, after))]
            total = db.execute(f"SELECT count(*) {base}", args).fetchone()[0]
            them = ",".join("?" * len(chosen)) or "NULL"
            problems = [dict(r) for r in db.execute(f"SELECT path, harness, problem FROM sessions WHERE problem IS NOT NULL AND problem != 'empty' "
                                                     f"AND harness IN ({them}) ORDER BY mtime DESC LIMIT 20", chosen)]
            every = db.execute(f"SELECT count(*) FROM sessions WHERE problem IS NULL AND harness IN ({them})", chosen).fetchone()[0]
        return {"sessions": rows[:limit], "more": len(rows) > limit, "total": total, "every": every, "problems": problems,
                "wrong": asked["wrong"], "after": after}

    def row(self, key: str) -> dict | None:
        with self._lock:
            found = self.db().execute("SELECT s.*, b.room FROM sessions s LEFT JOIN brought b ON b.harness=s.harness AND b.id=s.id WHERE s.key=?",
                                      (str(key),)).fetchone()
        return dict(found) if found else None

    def read(self, row: dict) -> Past:
        """The whole session as it is in its file now."""
        reader, path = ADAPTERS[row["harness"]].past, Path(row["path"])
        problem = reader.problem(path) if path.is_file() else "The file is not there any more."
        if problem:
            raise Unreadable(problem)
        return reader.read(path)

    def brought(self, harness: str, session: str, room: str) -> None:
        with self._lock:
            self.db().execute("INSERT OR REPLACE INTO brought VALUES (?,?,?,?)", (harness, session, room, time.time()))

    def unbring(self, room: str) -> None:
        """The conversation was deleted: the session is no longer brought in."""
        with self._lock:
            self.db().execute("DELETE FROM brought WHERE room=?", (room,))
