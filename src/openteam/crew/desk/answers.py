"""What the team said before: saved answers, and the ones that are closest to a question."""
from __future__ import annotations

import math
import re

from .text import line, words

STALE_DAYS = 90        # after that an answer is asked about before it is used alone again


class Answers:
    def learn(self, agent, q, text, by):
        self.db.run("DELETE FROM desk_answers WHERE question_id=?", q["id"])
        self.db.insert("desk_answers", checked=self.now(), agent=agent["id"], question_id=q["id"], question=q["text"], text=text, by_who=line(by, 60),
                       channel=agent["core"] or "page", at=self.now())

    @staticmethod
    def cited(sources) -> list[int]:
        """The saved answers among the sources that count."""
        return [int(s["path"][6:]) for s in sources if s["ok"] and re.fullmatch(r"saved:\d+", s["path"])]

    def used(self, draft):
        for ident in self.cited(draft.get("sources", [])):
            self.db.run("UPDATE desk_answers SET used=used+1 WHERE id=?", ident)

    def renew(self, draft, at):
        for ident in self.cited(draft.get("sources", [])):
            self.db.run("UPDATE desk_answers SET checked=? WHERE id=?", at, ident)

    def only_old(self, sources, saved):
        """When an answer rests on nothing but what the team said, and nobody confirmed that for long: the day they said it."""
        cited = self.cited(sources)
        if not cited or len(cited) < sum(s["ok"] for s in sources):
            return None
        return min((a["at"] for a in saved if a["id"] in cited and self.old(a)), default=None)

    def old(self, answer) -> bool:
        return (answer["at"] if answer["checked"] is None else answer["checked"]) < self.now() - STALE_DAYS * 86400

    def learned(self, agent) -> list[dict]:
        rows = self.db.all("SELECT id, question, text, by_who, at, used, checked FROM desk_answers WHERE agent=? ORDER BY at DESC", agent["id"])
        return [{**a, "until": max(a["at"], a["checked"] or 0) + agent["keep_days"] * 86400, "old": self.old(a)} for a in rows]

    def edit_answer(self, ident, text):
        """An edit on the page, or an empty text to forget it."""
        if text:
            self.db.run("UPDATE desk_answers SET text=?, by_who='You', checked=? WHERE id=?", text, self.now(), ident)
        else:
            self.db.run("DELETE FROM desk_answers WHERE id=?", ident)

    def memory(self, agent, text) -> list[dict]:
        """The saved answers of the team that are closest to the question."""
        asked, found = words(text), []
        for row in self.db.all("SELECT * FROM desk_answers WHERE agent=? ORDER BY at DESC LIMIT 2000", agent["id"]):
            known = words(row["question"]) | words(row["text"])
            score = len(asked & known) / math.sqrt(len(known) + 1)
            if len(asked & known) >= 2 or (asked and asked <= known):
                found.append((score, row["id"], row))
        return [row for _, _, row in sorted(found, key=lambda f: f[:2], reverse=True)[:3]]
