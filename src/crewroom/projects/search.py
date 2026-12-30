"""Search over what the person said and what the crew answered, in every conversation.

With SQLite's full-text index (FTS5) where this Python has it, else by comparing text. Triggers keep the index true, so that a deleted
conversation leaves it with its messages.
"""
from __future__ import annotations

import re
import sqlite3
import unicodedata

from ..system.routes import route

KEPT = "(sender='human' OR kind='answer')"
# A team's question also stands in the lead's room, and so does its answer: find the original only.
NOT_A_COPY = "NOT (m.sender='human' AND m.reply_to IN (SELECT seq FROM messages WHERE kind='question' AND reply_to IS NOT NULL))"
BATCH = 500
MOST = 30
AROUND = 45          # characters of the line shown before the hit
LINE = 140


def fold(text: str) -> str:
    """Without capitals and accents, and exactly as long as before, so that places stay the same."""
    return "".join((unicodedata.normalize("NFD", c)[0].lower() or c)[0] for c in text)


def words(query: str) -> list[str]:
    found = re.findall(r"\w+", query)
    return (found or query.split())[:8]


def plain(text: str) -> str:
    """One line without the signs of Markdown."""
    return " ".join(re.sub(r"\*\*|```\w*|`|^#{1,6} |^> |^\|[-| :]+\|$", "", text, flags=re.M).split())


def excerpt(text: str, wanted: list[str]) -> list[list]:
    """The line that fits, as [text, is a hit] pieces."""
    text = plain(text)
    flat = fold(text)
    marks = sorted((m.start(), m.end()) for w in wanted for m in re.finditer(re.escape(fold(w)), flat))
    start = max(0, marks[0][0] - AROUND) if marks else 0
    if start:
        start = text.rfind(" ", 0, start) + 1
    end = min(len(text), start + LINE)
    pieces, at = [["… ", False]] if start else [], start
    for a, b in marks:
        if a >= at and a < end:
            pieces += [[text[at:a], False], [text[a:b], True]]
            at = b
    pieces.append([text[at:max(at, end)] + (" …" if end < len(text) else ""), False])
    return [p for p in pieces if p[0]]


class Search:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.done = False
        self.fts = self._setup()

    def _setup(self) -> bool:
        triggers = self.db.value("SELECT count(*) FROM sqlite_master WHERE type='trigger' AND name LIKE 'search_%'")
        try:
            self.db.run("CREATE VIRTUAL TABLE IF NOT EXISTS temp.probe USING fts5(x)")
        except sqlite3.OperationalError:
            self.db.run("DROP TRIGGER IF EXISTS search_add")  # written by a Python that had it; they would fail here
            self.db.run("DROP TRIGGER IF EXISTS search_drop")
            return False
        if triggers == 2:
            return True
        with self.db.tx():
            for old in ("TRIGGER IF EXISTS search_add", "TRIGGER IF EXISTS search_drop", "TABLE IF EXISTS search"):
                self.db.run(f"DROP {old}")
            self.db.run("CREATE VIRTUAL TABLE search USING fts5(text, tokenize='unicode61 remove_diacritics 2')")
            self.db.run("CREATE TRIGGER search_add AFTER INSERT ON messages WHEN new.sender='human' OR new.kind='answer' "
                        "BEGIN INSERT INTO search(rowid, text) VALUES (new.seq, new.text); END")
            self.db.run("CREATE TRIGGER search_drop AFTER DELETE ON messages BEGIN DELETE FROM search WHERE rowid=old.seq; END")
            # What is there already is indexed afterwards, up to here; the triggers take what comes.
            self.core._set("search", {"at": 0, "until": self.db.value("SELECT coalesce(max(seq),0) FROM messages")})
        return True

    def index_old(self, stopping=None) -> None:
        """Index what was said before there was an index, a few at a time, so that nothing waits for it."""
        while self.fts and not self.done and not (stopping and stopping.is_set()):
            with self.db.tx():
                mark = self.core._setting("search", {"at": 0, "until": 0})
                if mark["at"] >= mark["until"]:
                    self.done = True
                    return
                last = min(mark["until"], self.db.value(
                    "SELECT coalesce(max(seq),?) FROM (SELECT seq FROM messages WHERE seq>? ORDER BY seq LIMIT ?)",
                    mark["until"], mark["at"], BATCH))
                self.db.run(f"INSERT INTO search(rowid, text) SELECT seq, text FROM messages WHERE seq>? AND seq<=? AND {KEPT}",
                            mark["at"], last)
                self.core._set("search", {**mark, "at": last})

    def ranked(self, wanted: list[str], most: int = 200) -> list[dict]:
        """Entries with any of the words, the best first. For agents, who can try other words (recall.py)."""
        columns = f"m.seq, m.room, m.run, m.sender, m.text, m.at FROM messages m"
        rows = []
        if self.fts:
            rows = self.db.all(f"SELECT {columns} JOIN search ON search.rowid=m.seq WHERE search MATCH ? AND {NOT_A_COPY} ORDER BY bm25(search), m.seq DESC LIMIT ?",
                               " OR ".join(f'"{w}"*' for w in wanted), most)
        if not rows:
            likes = " OR ".join("m.text LIKE ? ESCAPE '\\'" for _ in wanted)
            rows = self.db.all(f"SELECT {columns} WHERE {KEPT} AND {NOT_A_COPY} AND ({likes}) ORDER BY m.seq DESC LIMIT ?",
                               *["%" + re.sub(r"([\\%_])", r"\\\1", w) + "%" for w in wanted], most)
        return rows

    def find(self, p, query: str) -> list[dict]:
        self.core._allow(p, "owner", "web")
        wanted = words(str(query or "")[:200])
        if not wanted:
            return []
        rows = []
        columns = f"m.seq, m.room, m.sender, m.text, m.at FROM messages m WHERE {KEPT} AND {NOT_A_COPY}"
        if self.fts and all(re.fullmatch(r"\w+", w) for w in wanted):
            match = " ".join(f'"{w}"*' for w in wanted)
            rows = self.db.all(f"SELECT {columns} AND m.seq IN (SELECT rowid FROM search WHERE search MATCH ?) "
                               "ORDER BY m.seq DESC LIMIT ?", match, MOST * 2)
        if not rows:  # no index, signs that it leaves out, or a language it does not split into words
            likes = " AND ".join("m.text LIKE ? ESCAPE '\\'" for _ in wanted)
            values = ["%" + re.sub(r"([\\%_])", r"\\\1", w) + "%" for w in wanted]
            rows = self.db.all(f"SELECT {columns} AND {likes} ORDER BY m.seq DESC LIMIT ?", *values, MOST * 2)
        rooms = {r["id"]: r for r in self.db.all("SELECT * FROM rooms")}
        out, seen = [], set()
        for row in rows:
            room = rooms.get(row["room"])
            if not room or not self.core._visible(p, room):
                continue
            top = rooms.get(room["parent_room"]) or room
            key = (top["id"], row["sender"], row["text"])
            if key in seen:
                continue
            seen.add(key)
            out.append({"room": top["id"], "name": top["name"], "seq": row["seq"], "sender": row["sender"], "at": row["at"],
                        "line": excerpt(row["text"], wanted)})
        return out[:MOST]


@route("GET", r"/api/search", "owner", "web")
def _search(call):
    return call.core.search.find(call.p, call.args.get("q", ""))
