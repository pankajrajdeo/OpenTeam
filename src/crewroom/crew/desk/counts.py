"""How often a channel agent answered alone, how often the team stepped in, and how often nobody did. No model run.

A question counts as what was done with it. That the person who asked said nothing more is never counted as success.
"""
from __future__ import annotations

import statistics
import time

from .text import OPEN

DAY = 86_400
ENDS = {"alone": "answered alone", "sent": "sent as drafted", "changed": "changed by the team", "own_words": "answered by the team in its own words",
        "team": "answered by a teammate in the channel", "sorted": "sorted", "dropped": "dropped", "nobody": "nobody decided",
        "failed": "could not be posted", "over_limit": "over the limit", "open": "still open"}
DECIDED = ("sent", "changed", "own_words", "dropped")


def lasted(seconds) -> str:
    minutes = max(1, round(seconds / 60))
    many, unit = (minutes, "minute") if minutes < 90 else (round(minutes / 60), "hour")
    return f"{many} {unit}{'' if many == 1 else 's'}"


class Counts:
    def ended(self, q, outcome):
        """What became of a question. One that was taken back stays what it was, or the count would flatter."""
        if not q["taken_back"]:
            self.set(q, outcome=outcome, **({"decided": self.now()} if outcome in DECIDED else {}))

    def counts(self, agent, days) -> dict:
        found = {name: 0 for name in ENDS}
        back, took = dict(found), []
        for q in self.db.all("SELECT state, outcome, taken_back, asked, decided FROM desk_questions WHERE agent=? AND channel!='' AND created>=?",
                             agent["id"], self.now() - days * DAY):
            end = "open" if q["state"] in OPEN else q["outcome"]
            if end in ENDS:
                found[end] += 1
                back[end] += bool(q["taken_back"])
                took += [q["decided"] - q["asked"]] if end in DECIDED and q["asked"] else []
        return {"ends": found, "back": back, "all": sum(found.values()), "took": statistics.median(took) if took else None}

    def counted(self, agent, days=7) -> str:
        """The counts as one line for people, or "" when nobody asked anything."""
        seen = self.counts(agent, days)
        if not seen["all"]:
            return ""
        parts = [f"{n} {ENDS[end]}" + (f" ({seen['back'][end]} taken back)" if seen["back"][end] else "") for end, n in seen["ends"].items() if n]
        return (f"Last {days} days: {seen['all']} question{'' if seen['all'] == 1 else 's'}. {', '.join(parts)}."
                + (f" The team usually decided within {lasted(seen['took'])}." if seen["took"] is not None else ""))

    def advice(self, agent) -> str:
        """At most one, from the last 30 days: first what is wrong, then what could be easier."""
        seen = self.counts(agent, 30)
        ends, back = seen["ends"], seen["back"]
        drafts = sum(ends[e] for e in DECIDED)
        if agent["review"] == "sure" and ends["alone"] >= 5 and back["alone"] >= ends["alone"] / 10:
            return f"The team took back {back['alone']} of {ends['alone']} answers that it gave alone. Let the team see every answer first."
        if ends["nobody"] >= 2 and ends["nobody"] >= (drafts + ends["nobody"]) / 5:
            return f"Nobody decided on {ends['nobody']} questions. Add someone who may decide."
        if agent["review"] == "always" and agent["task"] == "answer" and drafts >= 10 and ends["sent"] - back["sent"] >= drafts * .8:
            return f"The team sent {ends['sent']} of {drafts} drafts unchanged. It could answer alone when it is sure."
        return ""

    def weekly(self, agent):
        """The line of the week for the core channel, at the first chance after Monday 9:00."""
        now = time.localtime(self.now())
        monday = time.mktime((now.tm_year, now.tm_mon, now.tm_mday - now.tm_wday, 9, 0, 0, 0, 0, -1))
        if self.now() < monday:
            monday = time.mktime((now.tm_year, now.tm_mon, now.tm_mday - now.tm_wday - 7, 9, 0, 0, 0, 0, -1))
        key, week = f"desk_week:{agent['id']}", time.strftime("%Y-%m-%d", time.localtime(monday))
        last = self.core._setting(key, "")
        if last == week:
            return
        self.core._set(key, week)
        said = self.counted(agent)
        if gaps := self.gaps(agent)[:5]:
            said = f"{said}\nAsked more than once and not in the sources: {'; '.join(g['topic'].rstrip(' .?!') for g in gaps)}.".strip()
        if last and said:                  # a new agent has no week behind it yet
            self.post(agent, None, "core", f"*{agent['name']}*: {said}")
