"""SQLite: schema, migrations and short transactions behind one lock.

`changed` is notified after every commit, so whoever waits for news wakes at once.
"""
from __future__ import annotations

import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

# the states of a run that is not over, and of one that is at work
ACTIVE = ("queued", "running", "needs_input")
LIVE = "('queued','running')"
TEAM_RUNS = "WHERE parent_run=? AND room NOT IN (SELECT child_room FROM tasks WHERE child_room IS NOT NULL)"   # the tasks of the list are no teams

MIGRATIONS = ["""
CREATE TABLE rooms (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, cwd TEXT NOT NULL, project TEXT, parent_room TEXT,
  lead INTEGER NOT NULL DEFAULT 0, shared INTEGER NOT NULL DEFAULT 0, origin TEXT NOT NULL, origin_ref TEXT, policy TEXT NOT NULL,
  created REAL NOT NULL, updated REAL NOT NULL);
CREATE INDEX rooms_ref ON rooms(origin_ref);
CREATE TABLE tokens (
  hash TEXT PRIMARY KEY, scope TEXT NOT NULL, room TEXT, seat TEXT, turn INTEGER, expires REAL);
CREATE TABLE grants (
  project TEXT NOT NULL, door TEXT NOT NULL, write INTEGER NOT NULL, expires REAL NOT NULL,
  PRIMARY KEY (project, door));
CREATE TABLE seats (
  room TEXT NOT NULL, position INTEGER NOT NULL, name TEXT NOT NULL, harness TEXT NOT NULL,
  model TEXT, effort TEXT, role TEXT, account TEXT, write INTEGER NOT NULL DEFAULT 0,
  web INTEGER NOT NULL DEFAULT 0, session_id TEXT, session_key TEXT, cli_version TEXT,
  last_seq_seen INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (room, name));
CREATE TABLE runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL, parent_run INTEGER, ask TEXT NOT NULL,
  mode TEXT NOT NULL, rounds INTEGER NOT NULL, round INTEGER NOT NULL DEFAULT 1, base_seq INTEGER NOT NULL,
  seats TEXT NOT NULL, policy TEXT NOT NULL, state TEXT NOT NULL,
  started REAL NOT NULL, deadline REAL NOT NULL, ended REAL, tree_before TEXT, tree_after TEXT, error TEXT);
CREATE INDEX runs_room ON runs(room);
CREATE INDEX runs_state ON runs(state);
CREATE TABLE turns (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run INTEGER NOT NULL, room TEXT NOT NULL, seat TEXT NOT NULL,
  kind TEXT NOT NULL, round INTEGER NOT NULL, depth INTEGER NOT NULL DEFAULT 0, parent_turn INTEGER,
  seqs TEXT NOT NULL DEFAULT '[]', state TEXT NOT NULL, attempt INTEGER NOT NULL DEFAULT 1, note TEXT,
  input_from_seq INTEGER, input_to_seq INTEGER NOT NULL, pid INTEGER, pid_started REAL, session_id TEXT,
  tree TEXT, submitted TEXT, model TEXT, usage TEXT, error TEXT, started REAL, ended REAL);
CREATE INDEX turns_run ON turns(run);
CREATE INDEX turns_state ON turns(state);
CREATE TABLE messages (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL, run INTEGER, turn INTEGER, sender TEXT NOT NULL,
  recipients TEXT NOT NULL, kind TEXT NOT NULL, reply_to INTEGER, ref_run INTEGER, text TEXT NOT NULL,
  summary TEXT, at REAL NOT NULL);
CREATE INDEX messages_room ON messages(room, seq);
CREATE TABLE events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL, run INTEGER, type TEXT NOT NULL,
  data TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX events_room ON events(room, id);
CREATE TABLE requests (
  source TEXT NOT NULL, external_id TEXT NOT NULL, result TEXT NOT NULL, at REAL NOT NULL,
  PRIMARY KEY (source, external_id));
CREATE TABLE deliveries (
  id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL, run INTEGER, kind TEXT NOT NULL,
  text TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
  remote_id TEXT, error TEXT, at REAL NOT NULL);
""", "ALTER TABLE deliveries ADD COLUMN sender TEXT", """
ALTER TABLE deliveries ADD COLUMN door TEXT;
UPDATE deliveries SET door='slack';
ALTER TABLE rooms ADD COLUMN shared_door TEXT;
UPDATE rooms SET shared_door='slack' WHERE shared=1 OR origin_ref IS NOT NULL;
ALTER TABLE rooms ADD COLUMN talk TEXT;
CREATE TABLE members (name TEXT PRIMARY KEY COLLATE NOCASE, harness TEXT NOT NULL, model TEXT, effort TEXT, role TEXT, account TEXT,
  created REAL NOT NULL);
CREATE TABLE settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
""", """
ALTER TABLE rooms ADD COLUMN access TEXT;
ALTER TABLE rooms ADD COLUMN branch TEXT;
ALTER TABLE rooms ADD COLUMN base TEXT;
ALTER TABLE messages ADD COLUMN files TEXT;
ALTER TABLE messages ADD COLUMN options TEXT;
ALTER TABLE members ADD COLUMN access TEXT;
ALTER TABLE members ADD COLUMN skills TEXT;
ALTER TABLE members ADD COLUMN tools TEXT;
ALTER TABLE seats ADD COLUMN skills TEXT;
ALTER TABLE seats ADD COLUMN tools TEXT;
ALTER TABLE deliveries ADD COLUMN about INTEGER;
CREATE TABLE steps (
  id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL, run INTEGER NOT NULL, turn INTEGER NOT NULL, seat TEXT NOT NULL,
  key TEXT NOT NULL, parent TEXT, kind TEXT NOT NULL, title TEXT NOT NULL, state TEXT NOT NULL, detail TEXT NOT NULL, file TEXT,
  started REAL NOT NULL, ended REAL);
CREATE UNIQUE INDEX steps_key ON steps(turn, key);
CREATE INDEX steps_room ON steps(room);
CREATE TABLE approvals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL, run INTEGER NOT NULL, turn INTEGER NOT NULL, seat TEXT NOT NULL,
  key TEXT, kind TEXT NOT NULL, title TEXT NOT NULL, detail TEXT NOT NULL, scopes TEXT NOT NULL, state TEXT NOT NULL, scope TEXT,
  note TEXT, door TEXT, at REAL NOT NULL, decided REAL);
CREATE INDEX approvals_room ON approvals(room);
CREATE INDEX approvals_state ON approvals(state);
CREATE TABLE files (
  id TEXT PRIMARY KEY, room TEXT, turn INTEGER, folder TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL, size INTEGER NOT NULL,
  width INTEGER, height INTEGER, hash TEXT NOT NULL, source TEXT NOT NULL, caption TEXT, ref TEXT, at REAL NOT NULL);
CREATE INDEX files_room ON files(room);
""", """
CREATE TABLE devices (
  id INTEGER PRIMARY KEY AUTOINCREMENT, hash TEXT NOT NULL UNIQUE, name TEXT NOT NULL, login TEXT NOT NULL, paired REAL NOT NULL,
  seen REAL NOT NULL, push TEXT);
ALTER TABLE rooms ADD COLUMN web INTEGER NOT NULL DEFAULT 0;
ALTER TABLE members ADD COLUMN web INTEGER NOT NULL DEFAULT 0;
ALTER TABLE seats ADD COLUMN sub TEXT;
ALTER TABLE members ADD COLUMN sub TEXT;
""", """
ALTER TABLE turns ADD COLUMN told TEXT;
CREATE TABLE routines (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, text TEXT NOT NULL, target TEXT, project TEXT, access TEXT NOT NULL,
  place TEXT NOT NULL, same INTEGER NOT NULL, schedule TEXT NOT NULL, next REAL, retry REAL, paused TEXT, failures INTEGER NOT NULL DEFAULT 0,
  note TEXT, room TEXT, created REAL NOT NULL);
CREATE TABLE routine_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, routine INTEGER NOT NULL, due REAL NOT NULL, at REAL NOT NULL, state TEXT NOT NULL,
  room TEXT, run INTEGER, error TEXT);
CREATE INDEX routine_runs_of ON routine_runs(routine, id);
CREATE TABLE checks (
  id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL, seat TEXT NOT NULL, note TEXT NOT NULL, at REAL NOT NULL, retry REAL,
  door TEXT NOT NULL, write INTEGER NOT NULL, ask INTEGER NOT NULL, state TEXT NOT NULL, created REAL NOT NULL);
CREATE INDEX checks_state ON checks(state);
""", """
CREATE TABLE desk_agents (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE, data TEXT NOT NULL,
  active INTEGER NOT NULL, since REAL NOT NULL);
CREATE TABLE desk_questions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, agent INTEGER NOT NULL, channel TEXT NOT NULL, root TEXT NOT NULL, user TEXT NOT NULL,
  who TEXT NOT NULL, text TEXT NOT NULL, state TEXT NOT NULL, why TEXT, would TEXT, draft TEXT, answer TEXT, submitted TEXT, fix TEXT,
  turn INTEGER NOT NULL DEFAULT 0, draft_no INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
  widened INTEGER NOT NULL DEFAULT 0, session TEXT, session_key TEXT, refs TEXT NOT NULL, core_refs TEXT NOT NULL, core_ref TEXT,
  card_ref TEXT, told INTEGER NOT NULL DEFAULT 0, asked REAL, reminded INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL,
  updated REAL NOT NULL);
CREATE INDEX desk_questions_state ON desk_questions(state);
CREATE TABLE desk_answers (id INTEGER PRIMARY KEY AUTOINCREMENT, agent INTEGER NOT NULL, question_id INTEGER, question TEXT NOT NULL,
  text TEXT NOT NULL, by_who TEXT NOT NULL, channel TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE desk_posts (id INTEGER PRIMARY KEY AUTOINCREMENT, agent INTEGER NOT NULL, question INTEGER NOT NULL, app TEXT NOT NULL,
  channel TEXT NOT NULL, role TEXT NOT NULL, kind TEXT NOT NULL, card TEXT NOT NULL, target TEXT, state TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE desk_runs (agent INTEGER NOT NULL, user TEXT NOT NULL, at REAL NOT NULL);
""", """
CREATE TABLE saved_teams (
  name TEXT PRIMARY KEY COLLATE NOCASE, about TEXT, spec TEXT NOT NULL, version TEXT NOT NULL, created REAL NOT NULL);
ALTER TABLE rooms ADD COLUMN team TEXT;
ALTER TABLE runs ADD COLUMN flow TEXT;
""", """
CREATE TABLE memory_proposals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT, text TEXT NOT NULL, why TEXT, replaces TEXT, rewrite INTEGER NOT NULL DEFAULT 0, base TEXT,
  by TEXT NOT NULL, room TEXT, door TEXT NOT NULL, read_web INTEGER NOT NULL DEFAULT 0, used_tools INTEGER NOT NULL DEFAULT 0,
  cleaned INTEGER NOT NULL DEFAULT 0, at REAL NOT NULL);
CREATE TABLE memory_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT, at REAL NOT NULL, by_who TEXT NOT NULL, room TEXT, action TEXT NOT NULL,
  before TEXT NOT NULL, after TEXT NOT NULL);
ALTER TABLE messages ADD COLUMN who TEXT;
""", """
CREATE TABLE tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT, room TEXT, run INTEGER, number INTEGER NOT NULL, title TEXT NOT NULL, text TEXT,
  kind TEXT NOT NULL, who TEXT, seat TEXT, after TEXT NOT NULL, write INTEGER NOT NULL, state TEXT NOT NULL, asked INTEGER,
  told INTEGER NOT NULL, child_room TEXT, child_run INTEGER, tries INTEGER NOT NULL DEFAULT 0, repairs INTEGER NOT NULL DEFAULT 0, files TEXT,
  result TEXT, error TEXT, by_who TEXT NOT NULL, created REAL NOT NULL, started REAL, ended REAL);
CREATE INDEX tasks_room ON tasks(room);
CREATE INDEX tasks_child ON tasks(child_room);
CREATE INDEX tasks_project ON tasks(project);
ALTER TABLE rooms ADD COLUMN crew TEXT;
""", """
CREATE TABLE seen (room TEXT NOT NULL, path TEXT NOT NULL, hash TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY (room, path, hash));
""", """
CREATE TABLE findings (
  id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL, run INTEGER NOT NULL, turn INTEGER NOT NULL, seat TEXT NOT NULL,
  path TEXT, line INTEGER, end INTEGER, quote TEXT, title TEXT NOT NULL, why TEXT NOT NULL, fix TEXT NOT NULL, weight TEXT NOT NULL,
  state TEXT NOT NULL, note TEXT, by TEXT, at REAL NOT NULL);
CREATE INDEX findings_room ON findings(room);
""", """
CREATE TABLE orders (
  id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL, run INTEGER NOT NULL, tree TEXT NOT NULL, parts TEXT NOT NULL,
  seq INTEGER NOT NULL, seat TEXT NOT NULL, steps TEXT, at REAL NOT NULL);
""", """
CREATE TABLE check_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL, run INTEGER, kind TEXT NOT NULL, name TEXT NOT NULL, command TEXT NOT NULL,
  tree TEXT, after TEXT, state TEXT NOT NULL, exit INTEGER, output TEXT, pid INTEGER, pid_started REAL, started REAL NOT NULL, ended REAL);
CREATE INDEX check_runs_room ON check_runs(room);
""", """
CREATE TABLE pulls (
  id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL, url TEXT NOT NULL, repo TEXT NOT NULL, number INTEGER NOT NULL,
  branch TEXT, base TEXT, head TEXT, state TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL, UNIQUE (room, url));
ALTER TABLE rooms ADD COLUMN pull_text INTEGER;
""", """
ALTER TABLE pulls ADD COLUMN kind TEXT NOT NULL DEFAULT 'own';
ALTER TABLE pulls ADD COLUMN login TEXT;
ALTER TABLE pulls ADD COLUMN data TEXT;
ALTER TABLE pulls ADD COLUMN sent TEXT;
ALTER TABLE pulls ADD COLUMN note TEXT;
ALTER TABLE pulls ADD COLUMN auto INTEGER NOT NULL DEFAULT 0;
ALTER TABLE pulls ADD COLUMN watch INTEGER NOT NULL DEFAULT 1;
ALTER TABLE pulls ADD COLUMN pushed REAL NOT NULL DEFAULT 0;
ALTER TABLE pulls ADD COLUMN seen REAL;
ALTER TABLE pulls ADD COLUMN checked REAL;
ALTER TABLE pulls ADD COLUMN pause REAL;
ALTER TABLE pulls ADD COLUMN next REAL;
CREATE TABLE pull_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, pull INTEGER NOT NULL, key TEXT NOT NULL, kind TEXT NOT NULL, data TEXT NOT NULL, told REAL,
  at REAL NOT NULL, UNIQUE (pull, key));
ALTER TABLE checks ADD COLUMN about TEXT;
""", """
UPDATE approvals SET key=NULL;
""", """
ALTER TABLE rooms ADD COLUMN archived REAL;
ALTER TABLE rooms ADD COLUMN pinned REAL;
""", """
ALTER TABLE memory_history ADD COLUMN why TEXT;
ALTER TABLE memory_history ADD COLUMN seq INTEGER;
ALTER TABLE memory_proposals ADD COLUMN seq INTEGER;
""", """
ALTER TABLE tasks ADD COLUMN done_when TEXT;
ALTER TABLE tasks ADD COLUMN checked INTEGER;
ALTER TABLE tasks ADD COLUMN onto TEXT;
ALTER TABLE tasks ADD COLUMN not_before REAL;
ALTER TABLE tasks ADD COLUMN waits INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tasks ADD COLUMN reminded REAL;
UPDATE tasks SET reminded=1 WHERE kind='person';
ALTER TABLE rooms ADD COLUMN checked TEXT;
""", """
ALTER TABLE routines ADD COLUMN look TEXT;
ALTER TABLE routines ADD COLUMN seen TEXT;
ALTER TABLE routines ADD COLUMN until TEXT;
ALTER TABLE routine_runs ADD COLUMN looks INTEGER NOT NULL DEFAULT 1;
""", """
ALTER TABLE desk_questions ADD COLUMN answer_ref TEXT;
ALTER TABLE desk_questions ADD COLUMN taken_back REAL;
ALTER TABLE desk_questions ADD COLUMN stage TEXT;
ALTER TABLE desk_questions ADD COLUMN outcome TEXT;
ALTER TABLE desk_questions ADD COLUMN decided REAL;
ALTER TABLE desk_answers ADD COLUMN used INTEGER NOT NULL DEFAULT 0;
ALTER TABLE desk_answers ADD COLUMN checked REAL;
CREATE TABLE desk_gaps (id INTEGER PRIMARY KEY AUTOINCREMENT, agent INTEGER NOT NULL, topic TEXT NOT NULL, words TEXT NOT NULL,
  questions TEXT NOT NULL, last REAL NOT NULL, state TEXT NOT NULL, begun REAL);
""", """
CREATE TABLE edits (
  id INTEGER PRIMARY KEY AUTOINCREMENT, folder TEXT NOT NULL, repo TEXT NOT NULL, room TEXT NOT NULL, turn INTEGER, task INTEGER, back INTEGER, seat TEXT,
  before TEXT, after TEXT, why TEXT, at REAL NOT NULL, ended REAL);
CREATE INDEX edits_folder ON edits(folder, at);
CREATE TABLE backs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL, kind TEXT NOT NULL, after_seq INTEGER NOT NULL, step INTEGER, seq INTEGER,
  data TEXT NOT NULL, state TEXT NOT NULL, at REAL NOT NULL);
ALTER TABLE messages ADD COLUMN aside INTEGER;
ALTER TABLE turns ADD COLUMN aside INTEGER;
ALTER TABLE runs ADD COLUMN aside INTEGER;
ALTER TABLE tasks ADD COLUMN aside INTEGER;
ALTER TABLE rooms ADD COLUMN aside INTEGER;
ALTER TABLE turns ADD COLUMN mark TEXT;
ALTER TABLE turns ADD COLUMN session_key TEXT;
ALTER TABLE seats ADD COLUMN copy_of TEXT;
""", """
ALTER TABLE runs ADD COLUMN until REAL;
ALTER TABLE rooms ADD COLUMN hours REAL;
ALTER TABLE turns ADD COLUMN not_before REAL;
ALTER TABLE turns ADD COLUMN waits INTEGER NOT NULL DEFAULT 0;
""", """
ALTER TABLE tasks ADD COLUMN progress TEXT;
ALTER TABLE tasks ADD COLUMN progress_at REAL;
ALTER TABLE tasks ADD COLUMN taken REAL;
ALTER TABLE tasks ADD COLUMN taken_from TEXT;
ALTER TABLE runs ADD COLUMN task INTEGER;
UPDATE runs SET task=(SELECT id FROM tasks WHERE child_run=runs.id);
CREATE INDEX runs_task ON runs(task);
ALTER TABLE routines ADD COLUMN allowed TEXT;
CREATE TABLE proposals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, data TEXT NOT NULL, project TEXT, by TEXT NOT NULL, room TEXT NOT NULL,
  seq INTEGER, cleaned INTEGER NOT NULL DEFAULT 0, at REAL NOT NULL);
""",
# Reaching further: what colleagues and GitHub ask for, the tools a member asked for, where a routine posts, and into which chat a post goes.
"""
CREATE TABLE waiting (
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, door TEXT, channel TEXT NOT NULL, ref TEXT NOT NULL, key TEXT NOT NULL UNIQUE,
  who TEXT NOT NULL, text TEXT NOT NULL, names TEXT NOT NULL DEFAULT '[]', earlier TEXT NOT NULL DEFAULT '[]', project TEXT NOT NULL, data TEXT NOT NULL DEFAULT '{}',
  state TEXT NOT NULL DEFAULT 'waiting', room TEXT, replied TEXT, at REAL NOT NULL);
CREATE TABLE tool_asks (
  id INTEGER PRIMARY KEY AUTOINCREMENT, top TEXT NOT NULL, room TEXT NOT NULL, seat TEXT NOT NULL, name TEXT NOT NULL COLLATE NOCASE, why TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'open', at REAL NOT NULL, UNIQUE (top, name));
ALTER TABLE routines ADD COLUMN post TEXT;
ALTER TABLE deliveries ADD COLUMN place TEXT;
""", """
ALTER TABLE messages ADD COLUMN copied INTEGER;
ALTER TABLE rooms ADD COLUMN branch_of TEXT;
ALTER TABLE rooms ADD COLUMN branch_seq INTEGER;
ALTER TABLE rooms ADD COLUMN start TEXT;
ALTER TABLE seats ADD COLUMN born TEXT;
""", """
ALTER TABLE steps ADD COLUMN saved TEXT;
""", """
UPDATE seats SET session_key=json_set(session_key, '$[1]', NULL) WHERE json_array_length(session_key)>1;
UPDATE turns SET session_key=json_set(session_key, '$[1]', NULL) WHERE json_array_length(session_key)>1;
""", """
ALTER TABLE seats ADD COLUMN memory_given TEXT;
ALTER TABLE memory_history ADD COLUMN path TEXT;
ALTER TABLE memory_history ADD COLUMN run INTEGER;
ALTER TABLE memory_proposals ADD COLUMN path TEXT;
ALTER TABLE memory_proposals ADD COLUMN title TEXT;
ALTER TABLE memory_proposals ADD COLUMN about TEXT;
ALTER TABLE memory_proposals ADD COLUMN kind TEXT;
ALTER TABLE memory_proposals ADD COLUMN reason TEXT;
""", """
ALTER TABLE routines ADD COLUMN web INTEGER NOT NULL DEFAULT 1;
""",
# What each change did to which files, so that the end of a piece of work is told without asking git; and until when the person has looked.
"""
ALTER TABLE edits ADD COLUMN files TEXT;
CREATE INDEX edits_turn ON edits(turn);
ALTER TABLE rooms ADD COLUMN looked REAL;
UPDATE rooms SET looked=updated;
""",
# Each time a change was checked by a second agent (crew/review.py); and the messages with which the person sent a finding to be repaired.
"""
CREATE TABLE reviews (
  id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT, home TEXT, run INTEGER, project TEXT NOT NULL, seat TEXT, harness TEXT, edit INTEGER NOT NULL,
  tree TEXT, round INTEGER NOT NULL, auto INTEGER NOT NULL, state TEXT NOT NULL, found INTEGER NOT NULL DEFAULT 0, why TEXT, at REAL NOT NULL, ended REAL);
CREATE INDEX reviews_project ON reviews(project, state, found);
CREATE INDEX reviews_home ON reviews(home);
ALTER TABLE findings ADD COLUMN asked TEXT;
""",
# Projects that work toward one goal (crew/organizations.py). What is remembered for one is kept under its id, so a new name moves nothing.
"""
CREATE TABLE organizations (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE, goal TEXT NOT NULL DEFAULT '', created REAL NOT NULL, updated REAL NOT NULL);
""",
# What the person allowed for longer than one action: the first words of a command, or a tool, for a conversation or a project (engine/allowances.py).
"""
CREATE TABLE allowances (
  id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT NOT NULL, room TEXT, project TEXT, kind TEXT NOT NULL, pattern TEXT NOT NULL, words TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX allowances_room ON allowances(room);
CREATE INDEX allowances_project ON allowances(project);
"""]

# What the person set aside by going back is left out wherever these are read: a view of the same name stands before each table, for this
# connection. Only a query that names the table itself (`main.messages`) sees everything. So a forgotten condition cannot leak it.
SHOWN = {**dict.fromkeys(("messages", "turns", "runs", "tasks", "rooms"), "aside IS NULL"),
         "findings": "turn NOT IN (SELECT id FROM main.turns WHERE aside IS NOT NULL)"}
WRITES = re.compile(rf"\A\s*(?:UPDATE|DELETE FROM|INSERT INTO)\s+(?=(?:{'|'.join(SHOWN)})\b)")


class DB:
    def __init__(self, path: Path | str):
        path = self.path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.close(os.open(path, os.O_RDWR | os.O_CREAT, 0o600))
        self._lock = threading.RLock()
        self.changed = threading.Condition(self._lock)
        self._depth = 0
        self.commits = 0
        self._db = sqlite3.connect(path, timeout=10, isolation_level=None, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")      # what was done must be known after a power cut too, or it is done twice
        version = self.value("PRAGMA user_version")
        if 0 < version < len(MIGRATIONS):
            copy = path.with_name(f"{path.stem}.before-{len(MIGRATIONS)}{path.suffix}")
            copy.unlink(missing_ok=True)
            self._db.execute("VACUUM INTO ?", (str(copy),))
            copy.chmod(0o600)
        with self.tx():
            version = self.value("PRAGMA user_version")
            if version > len(MIGRATIONS):
                raise RuntimeError("the database was written by a newer version of OpenTeam")
            for number, script in enumerate(MIGRATIONS[version:], version + 1):
                for statement in script.split(";"):
                    if statement.strip():
                        self._db.execute(statement)
                self._db.execute(f"PRAGMA user_version={number}")
        for name, which in SHOWN.items():
            self._db.execute(f"CREATE TEMP VIEW {name} AS SELECT * FROM main.{name} WHERE {which}")

    @contextmanager
    def tx(self):
        """One transaction. An inner one joins the outer one."""
        with self._lock:
            if self._depth:
                yield self
                return
            self._db.execute("BEGIN IMMEDIATE")
            self._depth = 1
            before = self._db.total_changes
            try:
                yield self
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            finally:
                self._depth = 0
            if self._db.total_changes == before:    # only looked: whoever waits would wake, look in turn, and never rest
                return
            self.commits += 1
            self.changed.notify_all()

    def run(self, sql: str, *args) -> sqlite3.Cursor:
        with self._lock:
            return self._db.execute(WRITES.sub(r"\g<0>main.", sql), args)       # a view cannot be written to

    def all(self, sql: str, *args) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self._db.execute(sql, args)]

    def one(self, sql: str, *args) -> dict | None:
        rows = self.all(sql, *args)
        return rows[0] if rows else None

    def value(self, sql: str, *args):
        with self._lock:
            row = self._db.execute(sql, args).fetchone()
            return row[0] if row else None

    def insert(self, table: str, **values) -> int:
        with self.tx():
            names = ", ".join(values)
            marks = ", ".join("?" * len(values))
            return self.run(f"INSERT INTO {table} ({names}) VALUES ({marks})", *values.values()).lastrowid

    def update(self, table: str, row_id, **values) -> None:
        with self.tx():
            self.run(f"UPDATE {table} SET {', '.join(f'{k}=?' for k in values)} WHERE id=?", *values.values(), row_id)

    def replace_with(self, source: Path | str) -> None:
        """Make the database what the file `source` holds, while it is in use. Nothing else reads or writes meanwhile."""
        with self._lock:
            if self._depth:
                raise RuntimeError("the database is in the middle of a change")
            other = sqlite3.connect(f"{Path(source).resolve().as_uri()}?mode=ro", uri=True)
            try:
                if other.execute("PRAGMA page_size").fetchone()[0] != self.value("PRAGMA page_size"):
                    raise ValueError("the copy was made with another page size")
                other.backup(self._db)
            finally:
                other.close()
            self.commits += 1
            self.changed.notify_all()

    def compact(self) -> None:
        """Give the room of what was deleted back to the disk. Everything waits for it. It is done on a connection of its own: the views that
        stand before the tables in this one would make the new indexes fail."""
        with self._lock:
            other = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            try:
                other.execute("VACUUM")
                other.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                other.close()

    def close(self) -> None:
        with self._lock:
            self._db.close()
