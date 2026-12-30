"""What the team said before: saved answers, and the ones that are closest to a question."""
from __future__ import annotations

import math

from .text import line, words


class Answers:
    def learn(self, agent, q, text, by):
        self.db.run("DELETE FROM desk_answers WHERE question_id=?", q["id"])
        self.db.insert("desk_answers", agent=agent["id"], question_id=q["id"], question=q["text"], text=text, by_who=line(by, 60),
                       channel=agent["core"] or "page", at=self.now())

    def memory(self, agent, text) -> list[dict]:
        """The saved answers of the team that are closest to the question."""
        asked, found = words(text), []
        for row in self.db.all("SELECT * FROM desk_answers WHERE agent=? ORDER BY at DESC LIMIT 2000", agent["id"]):
            known = words(row["question"]) | words(row["text"])
            score = len(asked & known) / math.sqrt(len(known) + 1)
            if len(asked & known) >= 2 or (asked and asked <= known):
                found.append((score, row["id"], row))
        return [row for _, _, row in sorted(found, key=lambda f: f[:2], reverse=True)[:3]]
