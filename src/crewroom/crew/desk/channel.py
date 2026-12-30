"""The channel side: what a chat door hands over, and the queue of what it posts."""
from __future__ import annotations

import json
import re
import time

from ...system.redact import redact
from .team import ASKED, WRONG
from .text import OPEN, PAGE, TEXT, line, refuse

CHATTER = re.compile(r"(?:(?:thanks?(?: you)?(?: (?:a lot|so much|very much))?|thx|ty|ok(?:ay)?|great|nice|cool|perfect|got it|np|no problem|sure|yes|no|hi|hello|hey"
                     r"|good (?:morning|night)|lol|\+1)[\s,.!]*)+|[\W_]*|(?::[\w+-]+:\s*)+", re.I)


class Channel:
    def watched(self, app) -> dict:
        agents = [a for a in self.agents() if a["app"] == app]
        return {"listen": [a["channel"] for a in agents if a["on"] and a["channel"]],
                "core": sorted({a["core"] for a in agents if a["on"] and a["core"]}),
                # to learn which groups there are, while a channel agent exists or its page was just open
                "learn": bool(agents) or self.now() < self.learn_until,
                # off: what people write there is still never for the crew
                "off": [a["channel"] for a in agents if not a["on"] and a["channel"]]}

    def saw(self, app, channel, title, user, who):
        """Channels and people that a door has seen, to choose from on the page."""
        with self.db.tx():
            seen = self.core._setting("desk_seen", {})
            found = seen.setdefault(app, {}).setdefault(channel, {"title": "", "people": {}})
            before = json.dumps(found)
            found["title"] = line(title, 80) or found["title"]
            if user and len(found["people"]) < 200:
                found["people"][user] = line(who, 60) or found["people"].get(user, "")
            if json.dumps(found) != before:
                self.core._set("desk_seen", seen)

    def heard(self, app, *, channel, msg, thread=None, user="", who="", text="", mentioned=False, at=None, title="") -> bool:
        """One message of a channel. True when it was for a channel agent, so that the door does nothing else with it."""
        channel, msg, user = str(channel), str(msg), str(user)
        thread, text = str(thread or msg), str(text or "").strip()[:TEXT]
        self.saw(app, channel, title, user, who)
        agents = [a for a in self.agents() if a["app"] == app]
        listener = next((a for a in agents if a["channel"] == channel), None)
        if not listener:
            return any(a["core"] == channel for a in agents) and self.decision_words(app, channel, thread, msg, user, who, text)
        at = float(at or self.now())
        if not listener["on"] or at < (int(listener["since"]) if at.is_integer() else listener["since"]) or not text:    # Telegram counts in whole seconds
            return True
        with self.lock, self.db.tx():
            if not self.db.run("INSERT OR IGNORE INTO requests VALUES (?,?,?,?)", f"desk:{app}", f"{channel}:{msg}", "{}", self.now()).rowcount:
                return True
            question = self.find(listener["id"], channel, thread) if thread != msg else None
            if question:
                self.follow_up(listener, question, user, who, text)
            elif not (listener["trigger"] == "mention" and not mentioned) and (thread == msg or mentioned):
                self.new(listener, channel, msg, thread, user, who, text)
        return True

    def find(self, agent, channel, ref) -> dict | None:
        rows = self.db.all("SELECT * FROM desk_questions WHERE agent=? AND channel=? ORDER BY id DESC LIMIT 500", agent, channel)
        return next((q for q in rows if ref == q["root"] or ref in json.loads(q["refs"])), None)

    def over_limit(self, agent, user) -> str:
        day = time.mktime(time.localtime(self.now())[:3] + (0, 0, 0, 0, 0, -1))
        if self.db.value("SELECT count(*) FROM desk_runs WHERE agent=? AND user=? AND at>=?", agent["id"], user, day) >= agent["per_person"]:
            return "This person has asked as often as is allowed for one day."
        if self.db.value("SELECT count(*) FROM desk_runs WHERE agent=? AND at>=?", agent["id"], day) >= agent["per_day"]:
            return "The limit of questions for one day is reached."
        return ""

    def new(self, agent, channel, msg, root, user, who, text):
        if CHATTER.fullmatch(text):
            return
        why, text = self.over_limit(agent, user), redact(text)
        ident = self.db.insert("desk_questions", agent=agent["id"], channel=channel, root=root, user=user, who=line(who, 60), text=text,
                               state="skipped" if why else "queued", outcome="over_limit" if why else None, why=why, refs="[]", core_refs="[]", created=self.now(), updated=self.now())
        if not why:
            self.db.insert("desk_runs", agent=agent["id"], user=user, at=self.now())
        elif agent["core"] and self.core._setting(f"desk_limit:{agent['id']}", "") != time.strftime("%Y-%m-%d", time.localtime(self.now())):
            self.core._set(f"desk_limit:{agent['id']}", time.strftime("%Y-%m-%d", time.localtime(self.now())))
            self.post(agent, ident, "core", f"*{agent['name']}*: {why} Questions over the limit are listed on the {PAGE} and are not answered.")

    def follow_up(self, agent, q, user, who, text):
        wrong = WRONG.match(text) if user in agent["deciders"] and q["answer_ref"] else None
        if wrong:           # an answer it gave alone has no thread in the core channel
            self.decide(agent, q, "wrong", wrong[1] or "", self.name_of(agent["app"], agent["core"], user, who))
            return
        if user != q["user"]:
            # someone of the core team who answers in the thread has taken it over, whether or not they may decide
            team = {*agent["deciders"], *self.core._setting("desk_seen", {}).get(agent["app"], {}).get(agent["core"], {}).get("people", {})}
            if user in team and q["state"] in OPEN and not CHATTER.fullmatch(text):
                self.close(agent, q, "handled", "Someone of the team answered in the channel.", "Closed: the team answered in the channel.")
                self.ended(q, "team")
            return
        if text.lower().strip(" .!") in ("human", "a human", "person"):
            if q["state"] != "waiting":
                self.ask_team(agent, q, "The person asked for a person.", tell=ASKED)
            return
        if CHATTER.fullmatch(text):
            return
        why, text = self.over_limit(agent, user), redact(text)
        if why:
            return self.set(q, text=f"{q['text']}\n\nThen: {text}"[-TEXT:], why=why)
        self.db.insert("desk_runs", agent=agent["id"], user=user, at=self.now())
        self.retire_card(agent, q, "A follow-up came in, so this draft is replaced.")
        if q["fix"]:                       # what the team said among themselves, also in the session, is not for the one who asks
            self.set(q, fix=None, session=None, widened=1)
        self.set(q, text=f"{q['text']}\n\nThen: {text}"[-TEXT:], state="queued", stage=None, why="", turn=q["turn"] + 1, draft_no=q["draft_no"] + 1)

    def set(self, q, **values):
        self.db.update("desk_questions", q["id"], **values, updated=self.now())
        q.update(values)

    def question(self, ident) -> dict:
        row = self.db.one("SELECT * FROM desk_questions WHERE id=?", ident)
        if not row:
            raise refuse("This question is not here any more.", "not_found", 404)
        return row

    # ---- the queue of posts --------------------------------------------------------------------------------------

    def post(self, agent, question, role, text, *, card=None, kind="say", target=None, to=""):
        """Queue a message. `role` is "open" (the thread of the question) or "core" (the team's channel). `kind`: say, card,
        edit (of the message `target`), or answer, which can be taken back once its place is known. `to`: whom it must reach.
        Without a question it is a message of its own in the core channel."""
        q = self.db.one("SELECT * FROM desk_questions WHERE id=?", question) if question else None
        channel = q["channel"] if role == "open" else agent["core"]
        if not channel or (q and not q["channel"]):
            return
        card = card or {"text": text, "code": None, "foot": None, "buttons": [], "to": to}
        if kind == "answer":
            self.set(q, answer_ref=None)
        self.db.insert("desk_posts", agent=agent["id"], question=question or 0, app=agent["app"], channel=channel, role=role, kind=kind,
                       card=json.dumps(card), target=target, state="pending", at=self.now())

    def outbox(self, app) -> list[dict]:
        live = {a["id"]: a for a in self.agents() if a["app"] == app and a["on"]}
        out = []
        for row in self.db.all("SELECT * FROM desk_posts WHERE app=? AND state='pending' ORDER BY id LIMIT 50", app):
            if row["agent"] not in live:
                continue
            q = self.db.one("SELECT * FROM desk_questions WHERE id=?", row["question"])
            if not q and row["question"]:
                continue
            thread = q and (q["root"] if row["role"] == "open" else q["core_ref"])
            out.append({"id": row["id"], "channel": row["channel"], "kind": "say" if row["kind"] == "answer" else row["kind"],
                        "target": row["target"], "thread": thread, "sender": live[row["agent"]]["name"], "card": json.loads(row["card"])})
        return out

    def settle(self, app, ident, state, remote=None):
        with self.lock, self.db.tx():
            row = self.db.one("SELECT * FROM desk_posts WHERE id=? AND app=?", ident, app)
            if not row or row["state"] != "pending":
                return
            self.db.run("UPDATE desk_posts SET state=? WHERE id=?", "sent" if state == "sent" else "failed", ident)
            q = self.db.one("SELECT * FROM desk_questions WHERE id=?", row["question"])
            if not q:
                return
            if row["kind"] == "edit" and row["role"] == "open":
                return self.corrected(q, state == "sent")
            if state != "sent":
                if row["kind"] == "answer" and q["state"] == "posted":
                    self.set(q, state="failed", why="The answer could not be posted. Is the bot still in the channel?")
                    self.ended(q, "failed")
                return
            if not remote or row["kind"] == "edit":
                return
            key = "refs" if row["role"] == "open" else "core_refs"
            values = {key: json.dumps([*json.loads(q[key]), str(remote)][-40:])}
            if row["role"] == "core" and not q["core_ref"]:
                values["core_ref"] = str(remote)
            if row["kind"] == "card":
                values["card_ref"] = str(remote)
            if row["kind"] == "answer":
                values["answer_ref"] = str(remote)
            self.set(q, **values)

    def corrected(self, q, done):
        """The door changed a posted answer, or could not. The team hears which."""
        agent = self.agent(q["agent"])
        said = ("The answer is corrected in the channel, and the person who asked is told there." if done else
                "The wrong answer could not be changed in the channel. The person who asked is told below it.")
        if not done or q["state"] == "posted":
            self.post(agent, q["id"], "core", said if q["core_ref"] else f"*{agent['name']}*: {said}\n> {line(q['text'], 300)}")

    def retire_card(self, agent, q, outcome):
        """Take the buttons off the draft, wherever it got to."""
        self.db.run("DELETE FROM desk_posts WHERE question=? AND kind='card' AND state='pending'", q["id"])
        if q.get("card_ref"):
            self.post(agent, q["id"], "core", f"{outcome}\n\n> {line(q['text'], 300)}", kind="edit", target=q["card_ref"])
            self.set(q, card_ref=None)

    def close(self, agent, q, state, why, outcome):
        if q["id"] in self.busy:
            self.busy[q["id"]].set()
        self.retire_card(agent, q, outcome)
        self.set(q, state=state, why=why, turn=q["turn"] + 1)
