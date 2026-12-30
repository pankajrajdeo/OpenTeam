"""What people keep asking and the sources do not say. Kept quiet until it is asked a second time.

A gap holds the numbers of its questions and never who asked them.
"""
from __future__ import annotations

import json

from ...system import config
from ...system.redact import redact
from .text import line, refuse, words

FORGET_DAYS = 90


class Gaps:
    def gap(self, agent, q, missing=""):
        """A question that the sources did not settle. `missing` is what the agent said is not in them."""
        asked = words(missing) or words(q["text"])
        rows = self.db.all("SELECT * FROM desk_gaps WHERE agent=?", agent["id"])
        if not asked or any(q["id"] in json.loads(g["questions"]) for g in rows):
            return
        alike = [(len(asked & known), g) for g in rows for known in [set(g["words"].split())]
                 if len(asked & known) >= 2 or asked <= known or known <= asked]
        if not alike:
            self.db.insert("desk_gaps", agent=agent["id"], topic=redact(line(missing or q["text"], 90)), words=" ".join(sorted(asked)),
                           questions=json.dumps([q["id"]]), last=self.now(), state="hidden")
            return
        found = max(alike, key=lambda a: a[0])[1]
        if found["state"] != "not_a_gap":
            # the agent's few words say it better than a whole question
            topic = redact(line(missing, 90)) if missing and len(missing) < len(found["topic"]) else found["topic"]
            self.db.update("desk_gaps", found["id"], topic=topic, questions=json.dumps([*json.loads(found["questions"]), q["id"]][-200:]), last=self.now(),
                           state="open", begun=None if found["state"] == "written" else found["begun"])

    def gaps(self, agent) -> list[dict]:
        """The open ones, the most asked first, each with its last questions and what was answered."""
        out = []
        project = next((s["project"] for s in agent["sources"] if s.get("project") in config.load()["projects"]), "")
        for g in self.db.all("SELECT * FROM desk_gaps WHERE agent=? AND state='open'", agent["id"]):
            asked = json.loads(g["questions"])
            marks = ",".join("?" * len(asked[-20:]))
            rows = self.db.all(f"SELECT text, answer FROM desk_questions WHERE id IN ({marks}) ORDER BY id DESC", *asked[-20:])
            out.append({"id": g["id"], "agent": agent["id"], "topic": g["topic"], "asked": len(asked), "last": g["last"], "begun": g["begun"],
                        "project": project, "questions": rows})
        return sorted(out, key=lambda g: -g["asked"])

    def settle_gap(self, ident, word, other=None):
        found = self.db.one("SELECT * FROM desk_gaps WHERE id=?", ident)
        if not found:
            raise refuse("This is not on the list any more.", "not_found", 404)
        if word == "begun":
            return self.db.update("desk_gaps", ident, begun=self.now())
        if word in ("written", "not_a_gap", "open"):      # open: the person took it back
            return self.db.update("desk_gaps", ident, state=word)
        with self.db.tx():
            into = self.db.one("SELECT * FROM desk_gaps WHERE id=? AND agent=? AND id!=?", other, found["agent"], ident)
            if word != "join" or not into:
                raise refuse("Choose what to do with it.")
            asked = sorted({*json.loads(into["questions"]), *json.loads(found["questions"])})
            self.db.update("desk_gaps", into["id"], questions=json.dumps(asked[-200:]), last=max(into["last"], found["last"]),
                           words=" ".join(sorted({*into["words"].split(), *found["words"].split()})))
            self.db.run("DELETE FROM desk_gaps WHERE id=?", ident)
