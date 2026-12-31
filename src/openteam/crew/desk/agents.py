"""The channel agents themselves: what is set for each, which login may answer, and what is missing before it can work."""
from __future__ import annotations

import importlib
import json
import re
import shutil

from ...system import config
from .text import refuse

APPS = {"slack": "Slack", "teams": "Microsoft Teams", "telegram": "Telegram"}
CONNECTED = {"slack": "bot_token", "teams": "client_secret", "telegram": "token"}      # what an app saves when it is connected
DEFAULTS = {"app": "slack", "channel": "", "trigger": "every", "task": "answer", "member": "", "harness": "", "model": None,
            "effort": None, "account": None, "sources": [], "core": "", "deciders": [], "review": "always", "per_person": 5,
            "per_day": 40, "remind_hours": 4, "give_up_hours": 24, "keep_days": 180, "tell_waiting": True, "second_look": True, "confirmed": None}
NUMBERS = {"per_person": (1, 1000), "per_day": (1, 10000), "remind_hours": (0, 720), "give_up_hours": (1, 720), "keep_days": (1, 3650)}


class Agents:
    def agents(self) -> list[dict]:
        rows = self.db.all("SELECT * FROM desk_agents ORDER BY id")
        return [{**DEFAULTS, **json.loads(r["data"]), "id": r["id"], "name": r["name"], "on": bool(r["active"]), "since": r["since"]}
                for r in rows]

    def agent(self, ident) -> dict:
        found = next((a for a in self.agents() if str(a["id"]) == str(ident) or a["name"].lower() == str(ident).lower()), None)
        if not found:
            raise refuse("There is no such channel agent.", "not_found", 404)
        return found

    def engine(self, agent) -> dict:
        """The coding agent, model, effort and login that answer now."""
        if agent["member"]:
            member = self.core._member(agent["member"])
            if not member:
                raise refuse(f"The member {agent['member']} is gone. Choose another for this channel agent.")
            return {k: member.get(k) for k in ("harness", "model", "effort", "account", "role")}
        return {**{k: agent[k] for k in ("harness", "model", "effort", "account")}, "role": None}

    def login(self, harness, account, confirmed=None) -> dict:
        """Whether this login may answer other people. {ok, confirm, why, org, login}"""
        accounts = self.core.accounts
        login = accounts.resolve(harness, account)
        out = {"ok": False, "confirm": False, "why": "", "org": "", "login": login}
        if accounts.kind(harness, login) != "subscription":
            return {**out, "ok": True}
        who = accounts.identity(harness, login)
        if who.get("how") in ("Anthropic Console", "API key"):
            return {**out, "ok": True}
        plan, org = str(who.get("plan") or "").lower(), who.get("org") or ""
        if not who.get("signed_in"):
            return {**out, "why": "OpenTeam could not see what kind of login this is. Sign in again under Accounts, or choose an API key login."}
        if not any(word in plan for word in ("team", "enterprise", "business")):
            return {**out, "why": "This is a personal subscription. Its terms do not allow answering for other people. Choose an API key, "
                                  "Bedrock or Vertex login, or a Team or Enterprise login."}
        done = bool(confirmed) and confirmed.get("login") == login and confirmed.get("org") == org
        return {**out, "ok": done, "confirm": True, "org": org,
                "why": "" if done else "Confirm that your organisation allows this login to answer other people."}

    def answerable(self, harness):
        """Why this coding agent cannot be kept inside the sources; empty when it can."""
        adapter = self.core.accounts.adapter(harness)
        if not adapter:
            return "There is no such coding agent."
        return "" if adapter.confines_reads else adapter.unconfined

    def chat(self, app) -> dict:
        saved = importlib.import_module(f"...channels.{app}", __package__)._load()
        return saved

    def linked_user(self, app) -> str:
        return str((self.chat(app).get("link") or {}).get("user") or "")

    def save(self, args: dict, ident=None) -> dict:
        old = self.agent(ident) if ident else None
        new = {**DEFAULTS, **(old or {}), **{k: v for k, v in args.items() if k in (*DEFAULTS, "name")}}
        new["confirmed"] = old["confirmed"] if old else None
        name = str(new.get("name") or "").strip()
        if not re.fullmatch(r"[\w][\w .\-]{0,39}", name):
            raise refuse("A name has up to 40 letters, digits, spaces, dots and dashes.", field="name")
        others = [a for a in self.agents() if not old or a["id"] != old["id"]]
        if any(a["name"].lower() == name.lower() for a in others):
            raise refuse(f"There is a channel agent called {name} already.", field="name")
        if new["app"] not in APPS:
            raise refuse("A channel agent works in Slack, in Microsoft Teams or in a Telegram group.")
        channel, core = str(new["channel"] or "").strip(), str(new["core"] or "").strip()
        if channel:
            if any(a["app"] == new["app"] and channel in (a["channel"], a["core"]) for a in others):
                raise refuse("Another channel agent uses this channel already.", field="channel")
            if channel == core:
                raise refuse("The channel it answers in and the channel where your team is asked must be two channels.", field="core")
            if channel in self.chat(new["app"]).get("channels", {}):
                raise refuse("This channel is connected to your team under Phone and chat apps. Disconnect it there first: "
                             "what people write here must not reach your team.", field="channel")
        if core and any(a["app"] == new["app"] and a["channel"] == core for a in others):
            raise refuse("Your team would be asked in a channel that another channel agent answers in. Choose a private channel.", field="core")
        if new["trigger"] not in ("every", "mention") or new["task"] not in ("answer", "sort") or new["review"] not in ("always", "sure"):
            raise refuse("That choice is not known.")
        for key, (low, high) in NUMBERS.items():
            if isinstance(new[key], bool) or not isinstance(new[key], int) or not low <= new[key] <= high:
                raise refuse(f"{key.replace('_', ' ').capitalize()} must be a whole number from {low} to {high}.", field=key)
        if not isinstance(new["deciders"], list):
            raise refuse("The people who decide must be a list.")
        new["deciders"] = list(dict.fromkeys(str(u).strip() for u in new["deciders"] if str(u).strip()))[:50]
        if core and not new["deciders"] and self.linked_user(new["app"]):
            new["deciders"] = [self.linked_user(new["app"])]
        if core and not new["deciders"]:
            raise refuse("Choose who may decide, or link yourself to this chat app first.", field="deciders")
        for key in ("member", "model", "effort", "account"):
            new[key] = str(new[key]) if new[key] else ("" if key == "member" else None)
        if not new["member"] and not new["harness"]:
            new["harness"] = next((n for n in self.core.adapters.available() if not self.answerable(n)), "")
        engine = self.engine(new)
        why = self.answerable(engine["harness"])
        if why:
            raise refuse(f"This coding agent cannot be used for a channel. {why}", field="harness")
        if not new["member"]:
            try:
                self.core.adapters.validate(engine["harness"], engine["model"], engine["effort"])
            except Exception as error:
                raise refuse(getattr(error, "message", str(error))) from None
        found = self.login(engine["harness"], engine["account"], new["confirmed"])
        if found["confirm"] and args.get("confirm") is True:
            new["confirmed"] = {"login": found["login"], "org": found["org"], "at": self.now()}
            found = self.login(engine["harness"], engine["account"], new["confirmed"])
        if not found["ok"]:
            raise refuse(found["why"], "login_not_allowed", field="account")
        new["sources"] = self.check_sources(new["sources"])
        data = json.dumps({k: new[k] for k in DEFAULTS})
        with self.db.tx():
            if old:
                self.db.run("UPDATE desk_agents SET name=?, data=? WHERE id=?", name, data, old["id"])
            else:
                old = {"id": self.db.insert("desk_agents", name=name, data=data, active=0, since=self.now())}
        return self.agent(old["id"])

    def switch(self, ident, on) -> dict:
        agent = self.agent(ident)
        if on:
            problems = self.problems(agent)
            if problems:
                raise refuse(problems[0])
        with self.db.tx():
            # what was written while it was off is not answered later
            self.db.run("UPDATE desk_agents SET active=?, since=? WHERE id=?", int(bool(on)),
                        self.now() if on and not agent["on"] else agent["since"], agent["id"])
        return self.agent(agent["id"])

    def problems(self, agent) -> list[str]:
        out = []
        if not agent["channel"]:
            out.append("Choose the channel it answers in.")
        if not agent["sources"]:
            out.append("Add at least one source.")
        for source in agent["sources"]:
            try:
                self.source_path(source)
            except Exception as error:
                out.append(getattr(error, "message", str(error)))
        try:
            engine = self.engine(agent)
            out += [w for w in [self.answerable(engine["harness"])] if w]
            found = self.login(engine["harness"], engine["account"], agent["confirmed"])
            out += [] if found["ok"] else [found["why"]]
        except Exception as error:
            out.append(getattr(error, "message", str(error)))
        saved = self.chat(agent["app"])
        if not saved.get(CONNECTED[agent["app"]]):
            out.append(f"Connect {APPS[agent['app']]} under Phone and chat apps first.")
        elif not saved.get("on"):
            out.append(f"{APPS[agent['app']]} is switched off under Phone and chat apps.")
        elif agent["app"] == "teams":      # it can only post where it was added
            out += [f"The bot is not in {where} any more, or was never added. Add the app there again."
                    for where, ident in (("the channel it answers in", agent["channel"]), ("the channel where your team is asked", agent["core"]))
                    if ident and ident not in (saved.get("places") or {})]
        missing = self.missing_scopes(agent)
        if missing:
            out.append(f"The Slack app lacks {', '.join(missing)}. Add them at api.slack.com/apps, under OAuth and Permissions and "
                       "Event Subscriptions, install the app again and reconnect it under Phone and chat apps.")
        return out

    def missing_scopes(self, agent) -> list[str]:
        if agent["app"] != "slack":
            return []
        scopes = self.chat("slack").get("scopes") or []
        if not scopes:
            return []
        # Public channels need channels:*, private ones groups:*, whose ids begin with G or C: both are asked for.
        return [s for s in ("channels:history", "channels:read", "groups:history", "groups:read") if s not in scopes]

    def remove(self, ident) -> dict:
        agent = self.agent(ident)
        with self.db.tx():
            for row in self.db.all("SELECT id FROM desk_questions WHERE agent=?", agent["id"]):
                if row["id"] in self.busy:
                    self.busy[row["id"]].set()
            for table in ("desk_questions", "desk_answers", "desk_gaps", "desk_posts", "desk_runs"):
                self.db.run(f"DELETE FROM {table} WHERE agent=?", agent["id"])
            self.db.run("DELETE FROM desk_agents WHERE id=?", agent["id"])
        shutil.rmtree(config.home() / "desk" / str(agent["id"]), ignore_errors=True)
        return {"removed": agent["name"]}
