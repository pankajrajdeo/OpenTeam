"""What the page shows of the channel agents."""
from __future__ import annotations

import importlib
import json
import time

from ...system import config
from .agents import APPS, CONNECTED


class Page:
    def shown(self, q) -> dict:
        draft = json.loads(q["draft"] or "{}")
        return {"id": q["id"], "agent": q["agent"], "who": q["who"], "text": q["text"], "state": q["state"], "why": q["why"],
                "would": q["would"], "answer": q["answer"], "draft": draft.get("answer", ""), "sources": draft.get("sources", []),
                "note": draft.get("note", ""), "internal": draft.get("internal", False), "at": q["updated"],
                "correctable": bool(q["answer_ref"]), "taken_back": q["taken_back"],
                "saved": bool(self.db.value("SELECT 1 FROM desk_answers WHERE question_id=?", q["id"]))}

    def slack_channels(self, saved) -> tuple[list, str]:
        at, token, listed = self.listed
        if token == saved["bot_token"] and time.time() - at < 20:
            return listed, ""
        slack = importlib.import_module("...channels.slack", __package__)
        kinds = [kind for kind, scope in (("public_channel", "channels:read"), ("private_channel", "groups:read"))
                 if scope in (saved.get("scopes") or [scope])]
        try:
            listed = slack.client(saved["bot_token"]).users_conversations(types=",".join(kinds), exclude_archived=True, limit=200)["channels"]
        except (Exception, SystemExit) as error:
            return [], f"Slack did not list the channels ({slack._reason(error)[:80]})."
        self.listed = (time.time(), saved["bot_token"], listed)
        return listed, ""

    def channels(self, app) -> dict:
        """The channels and people to choose from."""
        saved, seen = self.chat(app), self.core._setting("desk_seen", {}).get(app, {})
        configured = bool(saved.get(CONNECTED[app]))
        found = {ident: {"id": ident, "name": v["title"] or ident, "people": v["people"]} for ident, v in seen.items()
                 if ident.startswith(("-", "C", "G"))}
        if app == "teams":                 # where the bot is now; `every`: whether it gets messages that do not mention it
            people = {ident: seen.get(ident, {}).get("people", {}) for ident in saved.get("places") or {}}
            found = {ident: {"id": ident, "name": place["name"] or f"Group chat with {', '.join(list(people[ident].values())[:3]) or 'nobody seen yet'}",
                             "people": people[ident], "kind": place["kind"], "every": bool(place.get("all"))}
                     for ident, place in (saved.get("places") or {}).items()}
        problem = ""
        if app == "slack" and configured:
            listed, problem = self.slack_channels(saved)
            for c in listed:
                found.setdefault(c["id"], {"id": c["id"], "people": {}})["name"] = c.get("name") or c["id"]
        return {"ready": configured and bool(saved.get("on")), "configured": configured, "problem": problem,
                "me": str((saved.get("link") or {}).get("user") or ""), "bot": saved.get("bot") or "",
                "channels": sorted(found.values(), key=lambda c: c["name"])}

    def overview(self) -> dict:
        self.learn_until = self.now() + 900
        agents = self.agents()
        rows = self.db.all("SELECT * FROM desk_questions ORDER BY updated DESC LIMIT 300")
        coding = [{"name": n, "why": self.answerable(n)} for n in self.core.adapters.available()]
        logins = {}
        for one in coding:
            if not one["why"]:
                names = [None, *(config.load()["accounts"].get(one["name"]) or {})]
                logins[one["name"]] = [{"account": n or "", "name": n or "Usual login", **self.login(one["name"], n)} for n in names]
        return {"agents": [{**a, "problems": self.problems(a), "learned": len(self.learned(a)), "counted": self.counted(a), "advice": self.advice(a)} for a in agents],
                "waiting": [self.shown(q) for q in rows if q["state"] == "waiting" and q["channel"]],
                "recent": [self.shown(q) for q in rows if q["state"] != "waiting" and q["channel"]][:40],
                "trials": [self.shown(q) for q in rows if not q["channel"]],
                "gaps": [g for a in agents for g in self.gaps(a)],
                "apps": {app: self.channels(app) for app in APPS}, "coding": coding, "logins": logins,
                "projects": list(config.load()["projects"]), "members": [m for m in self.core.members() if not self.answerable(m["harness"])]}
