"""The core team's side: the draft that is shown to them, and what they decide."""
from __future__ import annotations

import json
import re

from ...system.redact import redact
from .channel import OPEN
from .text import PAGE, TEXT, line

NEUTRAL = "Thanks. Someone of the team will look at this."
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
            found = re.match(r"\s*(?:\(a person\)\s*)?(ok|send|say|fix|drop|forget)\b\s*(:?)\s*(.*)$", text, re.I | re.S)
            if not found:
                return True                   # the team talking among itself
            word, colon, rest = found[1].lower(), found[2], found[3].strip()
            if (word in ("say", "fix")) != bool(colon) or (word not in ("say", "fix") and rest.strip(" .!")):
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
        if word == "say":
            if not text:
                return "Write your answer after `say:`."
            if q["state"] in ("running", "queued"):
                if q["id"] in self.busy:
                    self.busy[q["id"]].set()
            self.retire_card(agent, q, f"Answered by {line(by, 40)} in their own words.")
            self.post(agent, q["id"], "open", text)
            self.learn(agent, q, text, by)
            self.set(q, state="posted", why=f"{line(by, 40)} answered.", answer=text, turn=q["turn"] + 1)
            self.post(agent, q["id"], "core", "Posted, and saved for next time. Reply `forget` to not keep it.")
            return ""
        if word == "drop":
            if q["state"] not in OPEN:
                return "This one is closed already."
            self.close(agent, q, "dropped", f"{line(by, 40)} dropped it.", f"Dropped by {line(by, 40)}. Nothing was posted.")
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
        self.post(agent, q["id"], "open", "\n\n".join(filter(None, [draft["answer"], f"Sources: {names}" if names else "", CHECKED])))
        self.retire_card(agent, q, f"Sent by {line(by, 40)}.")
        if q["fix"]:
            self.learn(agent, q, draft["answer"], by)
        self.set(q, state="posted", why=f"{line(by, 40)} sent it.", answer=draft["answer"])
        return ""

    def ask_team(self, agent, q, why, tell=False):
        draft = json.loads(q["draft"] or "{}")
        self.retire_card(agent, q, "Replaced by the message below.")
        self.set(q, state="waiting", why=why, draft_no=q["draft_no"] + 1, asked=self.now(), reminded=0)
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
                    "foot": "Or reply in this thread: `ok`, `say: …`, `fix: …`, `drop`, `forget`."}
            self.post(agent, q["id"], "core", "", card=card, kind="card")
        if tell and agent["tell_waiting"] and not q["told"]:
            self.post(agent, q["id"], "open", NEUTRAL)
            self.set(q, told=1)
