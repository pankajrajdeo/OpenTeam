"""The core team's side: the draft that is shown to them, and what they decide."""
from __future__ import annotations

import json
import re

from ...system.redact import redact
from .text import ANSWER, HUMAN, OPEN, PAGE, TEXT, day, line

# Said to the person who asked while the team looks: why it waits, and no promise of a time.
UNSURE = "I am not sure about this one, so I asked the team."
CHECKING = "A person of the team looks at this before I answer."
ASKED = "I asked the team to look at this."
NOBODY = "Nobody of the team has answered this yet. It stays on their list."
WRONG = re.compile(r"\s*wrong\b\s*(?::\s*(.*)|[.!\s]*)$", re.I | re.S)
CHECKED = "_An AI wrote this and a person of the team checked it._"


class Team:
    def decision_words(self, app, channel, thread, msg, user, who, text) -> bool:
        """A message in a core channel. Only a reply to one of our drafts is ours."""
        with self.lock:
            rows = self.db.all("SELECT q.* FROM desk_questions q JOIN desk_agents a ON a.id=q.agent WHERE q.core_ref IS NOT NULL "
                               "ORDER BY q.id DESC LIMIT 500")
            q = next((q for q in rows if thread != msg and thread in [q["core_ref"], *json.loads(q["core_refs"])]), None)
            if not q:
                return False
            agent = self.agent(q["agent"])
            if agent["app"] != app or agent["core"] != channel:
                return False
            found = re.match(r"\s*(?:\(a person\)\s*)?(ok|send|say|fix|drop|forget|wrong)\b\s*(:?)\s*(.*)$", text, re.I | re.S)
            if not found:
                return True                   # the team talking among itself
            word, colon, rest = found[1].lower(), found[2], found[3].strip()
            if word != "wrong" and (word in ("say", "fix")) != bool(colon) or (not colon and rest.strip(" .!")):
                return True
            with self.db.tx():
                if not self.db.run("INSERT OR IGNORE INTO requests VALUES (?,?,?,?)", f"desk:{app}", f"{channel}:{msg}", "{}", self.now()).rowcount:
                    return True
                if user not in agent["deciders"]:
                    self.post(agent, q["id"], "core", "Only the people chosen for this channel agent can decide.")
                elif not agent["on"]:
                    self.post(agent, q["id"], "core", "This channel agent is switched off.")
                else:
                    note = self.decide(agent, q, word, rest, self.name_of(app, channel, user, who))
                    if note:
                        self.post(agent, q["id"], "core", note)
            return True

    def name_of(self, app, channel, user, who="") -> str:
        seen = self.core._setting("desk_seen", {}).get(app, {}).get(channel, {}).get("people", {})
        return who or seen.get(user) or ("you" if user == self.linked_user(app) else user)

    def press(self, app, *, channel, user, data) -> str:
        """A button of a draft. Returns a note for the person who pressed, or ""."""
        found = re.fullmatch(r"d:(\d+):(\d+):(send|drop|change)", str(data))
        with self.lock, self.db.tx():
            q = found and self.db.one("SELECT * FROM desk_questions WHERE id=?", int(found[1]))
            if not q:
                return f"This is no longer open. Look at the {PAGE}."
            agent = self.agent(q["agent"])
            if agent["app"] != app or agent["core"] != str(channel) or str(user) not in agent["deciders"]:
                return "Only the people chosen for this channel agent can decide."
            if not agent["on"]:
                return "This channel agent is switched off."
            if q["state"] != "waiting" or int(found[2]) != q["draft_no"]:
                return "This draft was decided or replaced already."
            if found[3] == "change":
                return "Reply in the thread: `say: your own words`, or `fix: what to change` and it writes again."
            return self.decide(agent, q, found[3], "", self.name_of(app, str(channel), str(user)))

    def decide(self, agent, q, word, text, by) -> str:
        """One decision of the core team, from the channel or the page. Returns a note, or "" when all is said."""
        text = redact(text.strip())[:TEXT]
        draft = json.loads(q["draft"] or "{}")
        if word == "forget":
            gone = self.db.run("DELETE FROM desk_answers WHERE question_id=?", q["id"]).rowcount
            return "The saved answer is forgotten." if gone else "Nothing was saved from this question."
        if word == "wrong":
            return self.take_back(agent, q, draft, text, by)
        if word == "say":
            if not text:
                return "Write your answer after `say:`."
            asked_for_person = q["why"] == HUMAN
            if q["state"] in ("running", "queued"):
                if q["id"] in self.busy:
                    self.busy[q["id"]].set()
            self.retire_card(agent, q, f"Answered by {line(by, 40)} in their own words.")
            self.post(agent, q["id"], "open", text, kind="answer")
            self.learn(agent, q, text, by)
            self.set(q, state="posted", why=f"{line(by, 40)} answered.", answer=text, turn=q["turn"] + 1)
            self.ended(q, "own_words")
            if draft and not asked_for_person and agent["task"] == "answer":
                self.gap(agent, q)
            self.post(agent, q["id"], "core", "Posted, and saved for next time. Reply `forget` to not keep it.")
            return ""
        if word == "drop":
            if q["state"] not in OPEN:
                return "This one is closed already."
            self.close(agent, q, "dropped", f"{line(by, 40)} dropped it.", f"Dropped by {line(by, 40)}. Nothing was posted.")
            self.ended(q, "dropped")
            return ""
        if q["state"] != "waiting":
            return "This one is closed already."
        if word == "fix":
            if not text:
                return "Write what to change after `fix:`."
            self.retire_card(agent, q, "Writing it again with your correction.")
            self.set(q, state="queued", why="", fix=f"{q['fix'] or ''}\n{text}".strip(), draft_no=q["draft_no"] + 1, turn=q["turn"] + 1)
            return ""
        if not draft.get("answer"):
            return "There is no draft to send. Reply `say: your answer`."
        names = self.shown_sources(draft)
        self.post(agent, q["id"], "open", "\n\n".join(filter(None, [draft["answer"], f"Sources: {names}" if names else "", CHECKED])), kind="answer")
        self.retire_card(agent, q, f"Sent by {line(by, 40)}.")
        self.used(draft)
        self.renew(draft, self.now())
        if q["fix"]:
            self.learn(agent, q, draft["answer"], by)
        self.set(q, state="posted", why=f"{line(by, 40)} sent it.", answer=draft["answer"])
        self.ended(q, "changed" if q["fix"] else "sent")
        return ""

    def take_back(self, agent, q, draft, text, by) -> str:
        """Correct a posted answer where it stands, and tell the person who asked: an edit alone tells nobody."""
        if not q["answer_ref"]:
            return "There is no posted answer to take back."
        if q["id"] in self.busy:
            self.busy[q["id"]].set()
        if text:
            here = f"_The team corrected this answer on {day(self.now())}._\n\n{text if len(text) <= ANSWER else 'The right answer is in the next message.'}"
            told = f"The answer above was wrong. This is right:\n\n{text}"
        else:
            here = f"_This answer was wrong. The team took it back on {day(self.now())}._"
            told = "The answer above was wrong. The team took it back and looks at your question again."
        self.post(agent, q["id"], "open", here, kind="edit", target=q["answer_ref"])
        self.post(agent, q["id"], "open", told, to=q["user"])
        self.db.run("DELETE FROM desk_answers WHERE question_id=?", q["id"])
        self.renew(draft, 0)              # what it rested on is asked about before it is used alone again
        # the session still holds the wrong answer
        self.set(q, taken_back=self.now(), answer=text, draft=None, session=None, told=1, turn=q["turn"] + 1)
        if text:
            self.retire_card(agent, q, f"{line(by, 40)} corrected the answer.")
            self.learn(agent, q, text, by)
            self.set(q, state="posted", why=f"{line(by, 40)} corrected the answer.")
        else:
            self.ask_team(agent, q, f"{line(by, 40)} took the answer back.")
        return ""

    def ask_team(self, agent, q, why, tell=""):
        """Show the team the question with the draft. `tell` is what the person who asked hears, once."""
        draft = json.loads(q["draft"] or "{}")
        self.retire_card(agent, q, "Replaced by the message below.")
        self.set(q, state="waiting", stage=None, why=why, draft_no=q["draft_no"] + 1, asked=self.now(), reminded=0)
        if agent["core"]:
            asked = q["text"] if len(q["text"]) <= 700 else q["text"][:700] + "\u2026"
            body = [f"*{agent['name']}* needs you. Question from {q['who'] or 'someone'}:", "\n".join(f"> {x}" for x in asked.splitlines()),
                    f"Why: {why}"]
            if draft.get("answer"):
                body += ["Draft:", draft["answer"]]
                cited = [f"`{s['path']}`" + ("" if s["ok"] else f" ({s['problem']})") for s in draft.get("sources", [])]
                body += [f"Sources: {', '.join(cited)}"] if cited else []
            if draft.get("internal"):
                body.append("Internal files were in reach while this was written. Check that nothing internal is in it.")
            if draft.get("note"):
                body.append(f"Note: {draft['note']}")
            n = q["draft_no"]
            buttons = ([("Send", f"d:{q['id']}:{n}:send", "primary")] if draft.get("answer") else []) + \
                [("Change", f"d:{q['id']}:{n}:change", ""), ("Drop", f"d:{q['id']}:{n}:drop", "danger")]
            card = {"text": "\n".join(body), "code": None, "buttons": buttons,
                    "foot": "Or reply in this thread: `ok`, `say: …`, `fix: …`, `drop`, `forget`. After it is posted: `wrong: …`."}
            self.post(agent, q["id"], "core", "", card=card, kind="card")
        if tell and agent["tell_waiting"] and not q["told"]:
            self.post(agent, q["id"], "open", tell)
            self.set(q, told=1)
