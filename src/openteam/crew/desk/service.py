"""The one desk of a core, and its clock."""
from __future__ import annotations

import logging
import threading
import time

from ...engine import pause
from .agents import Agents
from .answers import Answers
from .channel import Channel
from .counts import Counts
from .gaps import FORGET_DAYS, Gaps
from .page import Page
from .run import Run
from .sources import Sources
from .team import NOBODY, Team
from .text import line

log = logging.getLogger("openteam.desk")

AT_ONCE = 2


def of(core) -> "Desk":
    """The one desk of a core."""
    found = getattr(core, "desk", None)
    if found is None:
        found = core.desk = Desk(core)
    return found

class Desk(Agents, Sources, Answers, Channel, Team, Run, Counts, Gaps, Page):
    def __init__(self, core, run_turn=None):
        self.core, self.db = core, core.db
        self.run_turn, self.mcp_url, self.now = run_turn, "", time.time
        self.thread = None
        self.busy: dict[int, threading.Event] = {}     # question -> the cancel of its run
        self.copying = threading.Lock()
        self.lock = threading.RLock()                  # one change to a question at a time
        self.recovered = False
        self.learn_until = 0.0
        self.listed = (0.0, "", [])           # Slack's channels, kept while the page asks every few seconds
        self.workers: list[threading.Thread] = []

    def recover(self):
        """After a restart: a turn that only reads is run once more, then the team is asked."""
        with self.lock, self.db.tx():
            self.db.run("DELETE FROM tokens WHERE scope='desk'")
            for q in self.db.all("SELECT * FROM desk_questions WHERE state='running'"):
                if q["attempts"] < 2:
                    self.set(q, state="queued")
                else:
                    self.failed(self.agent(q["agent"]), q, "OpenTeam was restarted twice while it worked.")

    def timers(self):
        now = self.now()
        with self.lock, self.db.tx():
            agents = {a["id"]: a for a in self.agents()}
            for q in self.db.all("SELECT * FROM desk_questions WHERE state='waiting'"):
                agent = agents[q["agent"]]
                if not agent["on"]:
                    continue
                waited = now - (q["asked"] or now)
                if waited >= agent["give_up_hours"] * 3600:
                    self.close(agent, q, "gave_up", "Nobody decided in time. Nothing was posted.", "Nobody decided in time. Nothing was posted.")
                    self.ended(q, "nobody")
                    self.post(agent, q["id"], "core", f"*{agent['name']}*: nobody decided about this question, so nothing was posted:\n"
                                                      f"> {line(q['text'], 300)}")
                    if q["told"]:         # they were told that someone looks
                        self.post(agent, q["id"], "open", NOBODY)
                elif agent["remind_hours"] and not q["reminded"] and waited >= agent["remind_hours"] * 3600:
                    self.set(q, reminded=1)
                    self.post(agent, q["id"], "core", "Reminder: this question still waits for you.")
            for agent in agents.values():
                if agent["on"]:
                    self.weekly(agent)
                old = now - agent["keep_days"] * 86400
                self.db.run("DELETE FROM desk_answers WHERE agent=? AND max(at, coalesce(checked, 0))<?", agent["id"], old)
                self.db.run("DELETE FROM desk_questions WHERE agent=? AND updated<? AND state NOT IN ('queued','running','waiting')", agent["id"], old)
            self.db.run("DELETE FROM desk_gaps WHERE state IN ('hidden','open') AND last<?", now - FORGET_DAYS * 86400)
            self.db.run("DELETE FROM desk_posts WHERE at<?", now - 30 * 86400)
            self.db.run("DELETE FROM desk_runs WHERE at<?", now - 2 * 86400)

    def claim(self) -> int | None:
        with self.lock, self.db.tx():
            if pause.since(self.core):
                return None
            for q in self.db.all("SELECT * FROM desk_questions WHERE state='queued' ORDER BY id"):
                agent = self.agent(q["agent"])
                if (agent["on"] or not q["channel"]) and q["id"] not in self.busy:
                    self.set(q, state="running", attempts=q["attempts"] + 1)
                    self.busy[q["id"]] = threading.Event()
                    return q["id"]
        return None

    def work(self, ident):
        try:
            self.answer(ident, self.busy[ident])
        except Exception:
            log.exception("a channel question failed inside OpenTeam")
        finally:
            self.busy.pop(ident, None)
            with self.db.changed:
                self.db.commits += 1
                self.db.changed.notify_all()

    def run_due(self):
        """Everything that is due, on this thread."""
        if not self.recovered:
            self.recovered = True
            self.recover()
        while (ident := self.claim()) is not None:
            self.work(ident)
        self.timers()

    def start(self, url: str):
        self.mcp_url = url
        with self.lock:
            if self.thread:
                return
            self.thread = threading.Thread(target=self.loop, name="desk", daemon=True)
            self.thread.start()

    def loop(self):
        timed = 0.0
        while not self.core.closing:
            seen = self.db.commits
            try:
                if not self.recovered:
                    self.recovered = True
                    self.recover()
                while len(self.busy) < AT_ONCE and (ident := self.claim()) is not None:
                    self.workers = [t for t in self.workers if t.is_alive()]
                    self.workers.append(threading.Thread(target=self.work, args=(ident,), name=f"desk-{ident}", daemon=True))
                    self.workers[-1].start()
                if time.monotonic() - timed > 5:
                    timed = time.monotonic()
                    self.timers()
            except Exception:
                log.exception("the channel agents failed; they go on")
            with self.db.changed:
                if self.db.commits == seen and not self.core.closing:
                    self.db.changed.wait(1)

    def stop(self, seconds: float = 10):
        """At a clean stop: end the CLIs that answer now. Their questions are run again at the next start."""
        for cancel in list(self.busy.values()):
            cancel.set()
        end = time.monotonic() + seconds
        for thread in self.workers:
            thread.join(max(0.1, end - time.monotonic()))
