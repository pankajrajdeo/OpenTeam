"""Search in every conversation: its title and all that was said in it.

A word counts most where it stands as a word or begins one (BM25 of SQLite's full-text index), less where it stands inside one ("total" in
"cartTotal"), and least where a word is only like it ("reciept"). A conversation counts as a whole: its words may stand in different messages.
Without FTS5 in this Python the text itself is compared. Triggers keep the index true, so that a deleted conversation leaves it.
"""
from __future__ import annotations

import re
import sqlite3
import time
import unicodedata

from ..system.routes import route

SAID = "sender<>'openteam'"
KEPT = "(m.sender='human' OR m.kind='answer')"          # what an agent may recall
# A team's question also stands in the lead's room, and so does its answer; a branch holds what was said before it: find the original only.
NOT_A_COPY = "NOT (m.sender='human' AND m.reply_to IN (SELECT seq FROM messages WHERE kind='question' AND reply_to IS NOT NULL))" \
             " AND (m.copied IS NULL OR m.copied NOT IN (SELECT seq FROM main.messages))"
TRIGGERS = {
    "search_add": f"CREATE TRIGGER search_add AFTER INSERT ON messages WHEN new.{SAID} "
                  "BEGIN INSERT INTO search(rowid, text) VALUES (new.seq, new.text); END",
    "search_drop": "CREATE TRIGGER search_drop AFTER DELETE ON messages BEGIN DELETE FROM search WHERE rowid=old.seq; END"}
BATCH = 500
MOST = 30
AROUND = 45                 # characters of the line shown before the hit
LINE = 140
INSIDE, ALIKE = 0.5, 0.35   # worth of a word that only contains the one looked for, or is only like it
ASIDE = 0.5                  # and of one that was set aside when the person went back
TITLE = 2                   # worth of a word in the title: more than in any message


def fold(text: str) -> str:
    """Without capitals and accents, and exactly as long as before, so that places stay the same."""
    return "".join((unicodedata.normalize("NFD", c)[0].lower() or c)[0] for c in text)


def words(query: str) -> list[str]:
    found = re.findall(r"\w+", query)
    return (found or query.split())[:8]


def plain(text: str) -> str:
    """One line without the signs of Markdown."""
    return " ".join(re.sub(r"\*\*|```\w*|`|^#{1,6} |^> |^\|[-| :]+\|$", "", text, flags=re.M).split())


# ---- words that are near the one looked for ---------------------------------------------------------

def edits(a: str, b: str, most: int) -> int:
    """Letters to change, add, leave out or swap with the next, to get from one word to the other; not counted out beyond `most`."""
    before, last = [], list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        now = [i]
        for j, y in enumerate(b, 1):
            now.append(min(last[j] + 1, now[-1] + 1, last[j - 1] + (x != y)))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                now[-1] = min(now[-1], before[j - 2] + 1)
        if min(now) > most:
            return most + 1
        before, last = last, now
    return last[-1]


def slips(word: str) -> int:
    """How many wrong letters are forgiven. None in a number or a short word: 124 is not 123, and "form" is not "from"."""
    return 0 if len(word) < 5 or not word.isalpha() else 1 if len(word) < 8 else 2


def akin(word: str, terms) -> tuple[list[str], list[str]]:
    """The terms that have the folded word inside, and those that are like it."""
    most, inside, alike = slips(word), [], []
    pairs = {word[i:i + 2] for i in range(len(word) - 1)}
    enough = len(pairs) - 3 * most          # one slip spoils three pairs of letters at most
    for term in terms:
        if word in term:
            if not term.startswith(word):
                inside.append(term)
        elif most and abs(len(term) - len(word)) <= most and sum(p in term for p in pairs) >= enough and edits(word, term, most) <= most:
            alike.append(term)
    return inside[:200], alike[:40]


# ---- what is shown ----------------------------------------------------------------------------------

def pieces(text: str, wanted: list[str], start: int = 0, end: int | None = None) -> list[list]:
    """The text as [text, is a hit] pieces."""
    end, flat, out, at = len(text) if end is None else end, fold(text), [], start
    for a, b in sorted({m.span() for w in wanted for m in re.finditer(re.escape(fold(w)), flat)}, key=lambda s: (s[0], -s[1])):
        if at <= a < end:
            out += [[text[at:a], False], [text[a:b], True]]
            at = b
    return [p for p in [*out, [text[at:max(at, end)], False]] if p[0]]


def excerpt(text: str, wanted: list[str]) -> list[list]:
    """The line with the most of the words, as [text, is a hit] pieces."""
    text = plain(text)
    flat = fold(text)
    marks = sorted((m.start(), w) for w in wanted for m in re.finditer(re.escape(fold(w)), flat))[:300]
    best = max(marks, key=lambda mark: len({w for at, w in marks if mark[0] <= at < mark[0] + LINE - AROUND}), default=(0, ""))[0]
    start = max(0, best - AROUND)
    if start:
        start = text.rfind(" ", 0, start) + 1
    end = min(len(text), start + LINE)
    return [*([["… ", False]] if start else []), *pieces(text, wanted, start, end), *([[" …", False]] if end < len(text) else [])]


class Search:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.done = False
        self.terms: tuple = (None, [])          # every word of the index, and up to which message
        self.fts = self._setup()

    def _setup(self) -> bool:
        there = {r["name"]: r["sql"] for r in self.db.all("SELECT name, sql FROM sqlite_master WHERE type='trigger' AND name LIKE 'search_%'")}
        try:
            self.db.run("CREATE VIRTUAL TABLE IF NOT EXISTS temp.probe USING fts5(x)")
        except sqlite3.OperationalError:
            self.db.run("DROP TRIGGER IF EXISTS search_add")  # written by a Python that had it; they would fail here
            self.db.run("DROP TRIGGER IF EXISTS search_drop")
            return False
        if there != TRIGGERS:       # there is no index yet, or an earlier version made it
            with self.db.tx():
                for old in ("TRIGGER IF EXISTS search_add", "TRIGGER IF EXISTS search_drop", "TABLE IF EXISTS search"):
                    self.db.run(f"DROP {old}")
                self.db.run("CREATE VIRTUAL TABLE search USING fts5(text, tokenize='unicode61 remove_diacritics 2')")
                for trigger in TRIGGERS.values():
                    self.db.run(trigger.replace("TRIGGER ", "TRIGGER main.", 1))       # it is kept without that word
                # What is there already is indexed afterwards, up to here; the triggers take what comes.
                self.core._set("search", {"at": 0, "until": self.db.value("SELECT coalesce(max(seq),0) FROM main.messages")})
        self.db.run("CREATE VIRTUAL TABLE IF NOT EXISTS temp.search_terms USING fts5vocab(main, search, row)")      # every word in it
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
                    "SELECT coalesce(max(seq),?) FROM (SELECT seq FROM main.messages WHERE seq>? ORDER BY seq LIMIT ?)",
                    mark["until"], mark["at"], BATCH))
                self.db.run(f"INSERT INTO search(rowid, text) SELECT seq, text FROM main.messages WHERE seq>? AND seq<=? AND {SAID}",
                            mark["at"], last)
                self.core._set("search", {**mark, "at": last})

    def _akin(self, word: str) -> tuple[list[str], list[str]]:
        if len(word) < 3 and word.isascii():
            return [], []
        upto = (self.db.value("SELECT max(seq) FROM main.messages"), self.done)
        if self.terms[0] != upto:
            self.terms = (upto, [r["term"] for r in self.db.all("SELECT term FROM temp.search_terms")])
        return akin(fold(word), self.terms[1])

    def ranked(self, wanted: list[str], most: int = 200) -> list[dict]:
        """Entries with any of the words, the best first. For agents, who can try other words (recall.py)."""
        columns = "m.seq, m.room, m.run, m.sender, m.text, m.at FROM messages m"
        rows = []
        if self.fts:
            near = [f'"{x}"' for w in wanted for some in self._akin(w) for x in some]
            rows = self.db.all(f"SELECT {columns} JOIN search ON search.rowid=m.seq WHERE search MATCH ? AND {KEPT} AND {NOT_A_COPY} "
                               "ORDER BY bm25(search), m.seq DESC LIMIT ?", " OR ".join([f'"{w}"*' for w in wanted] + near), most)
        if not rows:
            likes = " OR ".join("m.text LIKE ? ESCAPE '\\'" for _ in wanted)
            rows = self.db.all(f"SELECT {columns} WHERE {KEPT} AND {NOT_A_COPY} AND ({likes}) ORDER BY m.seq DESC LIMIT ?",
                               *["%" + re.sub(r"([\\%_])", r"\\\1", w) + "%" for w in wanted], most)
        return rows

    def _said(self, word: str) -> tuple[dict[int, tuple[str, float]], list[str]]:
        """What the person can find, also what was set aside when they went back: that is worth less. The messages with this word or one near it, as {seq: (room, its worth from 0 to 1)}, and the words that are only like it."""
        said = f"m.{SAID} AND {NOT_A_COPY}"
        if not self.fts or not re.fullmatch(r"\w+", word):     # no index, or signs that it leaves out
            rows = self.db.all(f"SELECT m.seq, m.room, m.aside FROM main.messages m WHERE {said} AND m.text LIKE ? ESCAPE '\\'",
                               "%" + re.sub(r"([\\%_])", r"\\\1", word) + "%")
            return {r["seq"]: (r["room"], ASIDE if r["aside"] else 1.0) for r in rows}, []
        inside, alike = self._akin(word)
        out: dict[int, tuple[str, float]] = {}
        for match, worth in ([f'"{word}"*'], 1.0), ([f'"{x}"' for x in inside], INSIDE), ([f'"{x}"' for x in alike], ALIKE):
            for r in self.db.all("SELECT m.seq, m.room, m.aside, -bm25(search) AS good FROM search JOIN main.messages m ON m.seq=search.rowid "
                                 f"WHERE search MATCH ? AND {said}", " OR ".join(match)) if match else ():
                value = (ASIDE if r["aside"] else 1) * worth * r["good"] / (r["good"] + 1)      # a rare word is worth more, and none without bound
                if r["seq"] not in out or value > out[r["seq"]][1]:
                    out[r["seq"]] = (r["room"], value)
        return out, alike

    def find(self, p, query: str) -> list[dict]:
        """The conversations that fit, the best first, each with the line that fits best."""
        self.core._allow(p, "owner", "web")
        wanted = list(dict.fromkeys(words(str(query or "")[:200])))
        if not wanted:
            return []
        rooms = {r["id"]: r for r in self.db.all("SELECT * FROM rooms") if self.core._visible(p, r)}
        top_of = {i: r["parent_room"] if r["parent_room"] in rooms else i for i, r in rooms.items()}
        for r in self.db.all("SELECT r.*, b.room AS back FROM main.rooms r JOIN backs b ON b.id=r.aside"):        # begun after the point to which the person went back
            if r["back"] in rooms:
                top_of[r["id"]] = top_of[r["back"]]
        titles = {i: re.findall(r"\w+", fold(f"{rooms[i]['name']} {rooms[i]['project'] or ''}")) for i in set(top_of.values())}
        worth = {i: [0.0] * len(wanted) for i in titles}                # conversation -> what each word is worth in it
        lines: dict[str, dict[int, float]] = {i: {} for i in titles}    # conversation -> message -> what it is worth
        shown = list(wanted)
        for n, word in enumerate(wanted):
            said, alike = self._said(word)
            shown += alike
            for seq, (room, value) in said.items():
                if room in top_of:
                    top = top_of[room]
                    worth[top][n] = max(worth[top][n], value)
                    lines[top][seq] = lines[top].get(seq, 0) + value
            flat = fold(word)
            for top, title in titles.items():
                inside, alike = akin(flat, title)
                shown += alike
                value = 1 if any(t.startswith(flat) for t in title) else INSIDE if inside or flat in fold(rooms[top]["name"]) else ALIKE if alike else 0
                worth[top][n] = max(worth[top][n], TITLE * value)
        now, order = time.time(), []
        for top, values in worth.items():
            share = sum(v > 0 for v in values) / len(wanted)
            if share >= 0.5:
                together = max(lines[top].values(), default=0)      # better when the words stand in one message
                fresh = 1 + 0.2 / (1 + max(0, now - rooms[top]["updated"]) / (30 * 86400))
                order.append(((sum(values) + together) * share ** 2 * fresh, rooms[top]["updated"], top))
        return [self._shown(rooms[top], lines[top], shown) for *_, top in sorted(order, reverse=True)[:MOST]]

    def _shown(self, room: dict, line: dict[int, float], words: list[str]) -> dict:
        """One conversation in the list; found by its title alone, it shows how it began."""
        said = self.db.one("SELECT * FROM main.messages WHERE seq=?", max(line, key=lambda s: (line[s], s))) if line else \
            self.db.one(f"SELECT * FROM messages WHERE room=? AND {SAID} ORDER BY seq LIMIT 1", room["id"])
        return {"room": room["id"], "name": room["name"], "title": pieces(room["name"], words), "archived": bool(room["archived"]), "messages": len(line),
                **({k: said[k] for k in ("seq", "sender", "at")} if said else {"seq": None, "sender": None, "at": room["updated"]}),
                **({"aside": True} if said and said["aside"] else {}), "line": excerpt(said["text"], words) if said else []}


@route("GET", r"/api/search", "owner", "web")
def _search(call):
    return call.core.search.find(call.p, call.args.get("q", ""))
