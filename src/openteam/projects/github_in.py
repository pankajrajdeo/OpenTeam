"""GitHub as a way in, off unless the person switched it on for a project: a comment that begins "/openteam", or the label
`openteam`, on an issue or a pull request. `gh` is asked every few minutes; there is no server and no webhook.

Only the owner, members and collaborators of the repository are heard. What they wrote is kept for the person to run or
ignore (engine/waiting.py). An answer goes back as a comment only when the person sends it, as shown.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import datetime, timezone

from ..system import config
from ..system.callers import Principal, Refused, check_text
from ..system.routes import route
from . import folders as projects
from . import github
from .pulls import _secret, told
from .pullwatch import INSIDERS

log = logging.getLogger("openteam")
refuse = projects.refuse

EVERY_S = 180
LABEL = "openteam"
CALLED = re.compile(r"(?mi)^[ \t]*/openteam(?![\w/-])[ \t]*[,:]?")      # no "@": that would notify whoever has the name; a quoted line begins with ">"
MAY_LABEL = ("admin", "maintain", "write", "triage")
TEXT, SENT = 60_000, 200
UNCLEAR = "The comment may already be there. Look on GitHub before you send it again."


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _at(iso: str) -> float:
    return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()


def _pages(path: str, host: str) -> list[dict]:
    return [x for page in github.ask("api", path, "--hostname", host, "--paginate", "--slurp", timeout=60) for x in page]


class GitHubIn:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.clock = time.time
        self.looking, self.sending = threading.Lock(), threading.Lock()

    def _all(self) -> dict:
        return self.core._setting("github_in", {})

    def _set(self, project: str, **values) -> None:
        """Change what is kept of a project; the switch being off stays off."""
        with self.db.tx():
            kept = self._all()
            if project in kept:
                self.core._set("github_in", {**kept, project: {**kept[project], **values}})

    def state(self, p: Principal) -> dict:
        self.core._allow(p, "web")
        return {name: {"repo": kept["repo"], "problem": kept.get("problem"), "looked": kept.get("looked")}
                for name, kept in self._all().items()}

    def switch(self, p: Principal, project, on) -> dict:
        self.core._allow(p, "web")
        folders = config.load()["projects"]
        if project not in folders or not isinstance(on, bool):
            raise Refused("invalid", "Name a project and say on or off.", allowed=list(folders))
        repo = None
        if on:
            folder = self.core._folder(p, None, project)[0]
            with told():
                repo = github.origin(folder)[0]
                github.login(repo.host)
        with self.db.tx():
            kept = {k: v for k, v in self._all().items() if k != project}
            if on:
                now = self.clock()
                kept[project] = {"repo": repo.full, "on_at": now, "since": now, "looked": None, "problem": None, "sent": []}
            else:
                self.db.run("UPDATE waiting SET state='ignored' WHERE channel=? AND state='waiting'", f"github:{project}")
            self.core._set("github_in", kept)
            self.core.waiting._changed()
        return self.state(p)

    # ---- looking

    def tick(self) -> None:
        now = self.clock()
        for project, kept in self._all().items():
            if self.core.closing:
                return
            if project in config.load()["projects"] and now - (kept.get("looked") or 0) >= EVERY_S:
                self.look(project)

    def look(self, project: str) -> None:
        """Ask GitHub once. What cannot be asked is said on the project's page, and asked again later."""
        with self.looking:
            kept, now = self._all().get(project), self.clock()
            if not kept:
                return
            try:
                folder = self.core._folder(Principal("web"), None, project)[0]
                repo = github.origin(folder)[0]
                if repo.full != kept["repo"]:
                    raise github.Trouble("failed", f"`origin` is not {kept['repo']} any more.", "Switch it off and on again.")
                since = _iso(max(kept["on_at"], kept["since"] - 120))
                found = [*self._comments(repo, kept, since), *self._labelled(repo, kept, since)]
            except (github.Trouble, Refused, KeyError, TypeError, ValueError) as error:
                note = redacted(error)
                self._set(project, looked=now, problem=note)
                if note != kept.get("problem"):
                    self.core.waiting._changed()
                return
            full = False
            for item in found:
                full |= self.core.waiting.add("github", key=item["key"], channel=f"github:{project}", ref=f"web:github-{repo.slug}-{item['data']['number']}",
                                              who=item["who"], text=item["text"], project=project, data={**item["data"], "repo": repo.full}) is None
            self._set(project, looked=now, problem="Too many requests wait; newer ones are taken when you have decided some." if full else None,
                      **({} if full else {"since": now}))

    def _seen(self, key: str) -> bool:
        return bool(self.db.value("SELECT 1 FROM waiting WHERE key=?", key))

    def _comments(self, repo, kept: dict, since: str):
        for c in _pages(f"repos/{repo.slug}/issues/comments?since={since}&sort=created&direction=asc&per_page=100", repo.host):
            body, user = c.get("body") or "", c.get("user") or {}
            key = f"github:{repo.full}:comment:{c['id']}"
            if (c.get("author_association") not in INSIDERS or user.get("type") == "Bot" or not CALLED.search(body) or str(c["id"]) in kept["sent"]
                    or _at(c["created_at"]) < kept["on_at"] - 1 or self._seen(key)):
                continue
            number = int(c["issue_url"].rsplit("/", 1)[1])
            issue = github.ask("api", f"repos/{repo.slug}/issues/{number}", "--hostname", repo.host)
            title = " ".join(str(issue.get("title")).split())[:200]
            words = CALLED.sub("", body, count=1).strip()
            yield {"key": key, "who": user.get("login"), "text": f"{words}\n\n(A comment on #{number}, \"{title}\".)",
                   "data": {"number": number, "title": title, "url": c["html_url"]}}

    def _labelled(self, repo, kept: dict, since: str):
        for issue in github.ask("api", f"repos/{repo.slug}/issues?labels={LABEL}&state=open&since={since}&per_page=100", "--hostname", repo.host):
            number = int(issue["number"])
            events = [e for e in _pages(f"repos/{repo.slug}/issues/{number}/events?per_page=100", repo.host)
                      if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == LABEL]
            if not events or _at(events[-1]["created_at"]) < kept["on_at"] - 1:
                continue
            key, who = f"github:{repo.full}:label:{events[-1]['id']}", str((events[-1].get("actor") or {}).get("login"))
            if self._seen(key) or not re.fullmatch(r"[\w.\-]{1,100}", who):
                continue
            # A template can label what an outsider opens, so who put the label there is asked, not only that it is there.
            may = github.ask("api", f"repos/{repo.slug}/collaborators/{who}/permission", "--hostname", repo.host)
            if (may.get("role_name") or may.get("permission")) not in MAY_LABEL:
                continue
            title = " ".join(str(issue.get("title")).split())[:200]
            author = (issue.get("user") or {}).get("login")
            yield {"key": key, "who": who, "text": f"{who} put the label {LABEL} on #{number}, \"{title}\", opened by {author}:\n\n{(issue.get('body') or '(no text)').strip()}",
                   "data": {"number": number, "title": title, "url": issue["html_url"]}}

    # ---- the answer back

    def reply(self, p: Principal, ident, *, text=None, request_id=None) -> dict:
        """One comment on the issue or pull request, with the text that the person saw and sent."""
        self.core._allow(p, "web")
        if p.device:
            raise Refused("only_here", "An answer is sent to GitHub from the computer that OpenTeam runs on.", 403)
        if not request_id:
            raise Refused("invalid", "`request_id` is missing.")
        text = check_text(text, "text")
        if len(text) > TEXT:
            raise refuse("too_long", f"A comment may have {TEXT} characters here.")
        if kind := _secret(text):
            raise refuse("secret", f"The answer holds something that looks like a {kind}. Nothing was sent.", 409, next="Take it out, then send it.")
        with self.sending:
            if self.core._seen(p, request_id):
                return self.core._once(p, request_id, dict)
            found = self.core.waiting.answer(p, ident)
            host, _, slug = found["repo"].partition("/")
            try:
                done = github.ask("api", f"repos/{slug}/issues/{found['number']}/comments", "--hostname", host, "--method", "POST", "--input", "-",
                                  data=json.dumps({"body": text}), timeout=60)
            except github.Trouble as error:
                if error.kind in ("missing", "signed_out", "not_found", "refused"):
                    raise refuse("not_sent", f"The answer was not sent. {error.message}", 502, next=error.next or None) from None
                raise refuse("unclear", UNCLEAR, 502) from None

            def action():
                row = self.core.waiting.get(p, ident)
                url = done.get("html_url") or found["url"]
                self.db.update("waiting", row["id"], replied=url)
                kept = self._all().get(row["project"])
                if kept:
                    self._set(row["project"], sent=[*kept["sent"], str(done.get("id"))][-SENT:])
                if row["room"] and self.db.one("SELECT 1 FROM rooms WHERE id=?", row["room"]):
                    self.core._message(row["room"], None, "openteam", "notice", f"The answer was sent to #{found['number']}: {url}", ["human"])
                self.core.waiting._changed()
                return {"url": url, "number": found["number"]}
            return self.core._once(p, request_id, action)


def redacted(error: Exception) -> str:
    said = " ".join(filter(None, [getattr(error, "message", None), getattr(error, "next", None)])) or f"{type(error).__name__}: GitHub gave an answer that is not understood."
    return said[:300]


@route("GET", "/api/github-in", "web")
def _state(call):
    return call.core.github_in.state(call.p)


@route("POST", "/api/github-in", "web", here=True)
def _switch(call):
    return call.core.github_in.switch(call.p, call.args.get("project"), call.args.get("on"))


@route("GET", r"/api/waiting/(\d+)/reply", "web")
def _answer(call, ident):
    return call.core.waiting.answer(call.p, ident)


@route("POST", r"/api/waiting/(\d+)/reply", "web", here=True)
def _reply(call, ident):
    return call.core.github_in.reply(call.p, ident, text=call.args.get("text"), request_id=call.args.get("request_id"))
