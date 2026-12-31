"""What happens to a pull request comes back: its checks, its comments, and whether it was merged.

`gh` is asked every few minutes, and what it says is worked out here without a model. It is shown in the conversation. Only when
the person switched it on does a member go on with it by itself, with the rights it had, and even then nothing is sent.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from ..crew.routines import person_spoke
from ..engine import prompts
from ..system.redact import redact
from ..system.routes import route
from . import folders as projects
from . import github
from .pulls import told

log = logging.getLogger("openteam")
refuse = projects.refuse

RUNNING_S, RESTING_S, SLOWEST_S = 120, 600, 3600
APPEAR_S = 1800          # the first check may take this long to appear
IDLE_S = 3 * 86400
WAKES, COMMENTS, REPAIRS = 3, 10, 5      # by itself: for one commit, for comments, and in a row without a word of the person
INSIDERS = ("OWNER", "MEMBER", "COLLABORATOR")
FIELDS = "state,isDraft,title,mergeable,reviewDecision,headRefOid,baseRefName,statusCheckRollup,reviews,comments,updatedAt"
LOG_LINES, LOG_CHARS, SAID = 120, 8_000, 4_000
ENDS = {"SUCCESS": "passed", "NEUTRAL": "passed", "SKIPPED": "skipped", "FAILURE": "failed", "ERROR": "failed", "TIMED_OUT": "failed", "STARTUP_FAILURE": "failed"}
SOON = {"PENDING", "EXPECTED", "", None}
RULES = """What to do:
- Find the cause of each failed check first. If this work caused it, repair it, and run the same check here if you can. If this work cannot have caused it, show that with the log and leave it. Never call a failure flaky that you cannot explain, and never make a commit only to start the checks again.
- A comment that shows a clear mistake: repair it. One that you disagree with: say so, with evidence from the files. One about taste or about what is wanted: ask the person with `ask_user`.
- If you may only read here, give the exact change instead of making it.
- Nothing that you do is sent to GitHub. The person looks at it and sends it. End with one short answer for each point."""


class PullWatch:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.clock = time.time
        self.looking = threading.Lock()

    # ---- reading

    def tick(self) -> None:
        now = self.clock()
        for row in self.db.all("SELECT * FROM pulls WHERE state='open' AND watch=1 AND room IN (SELECT id FROM rooms) AND coalesce(next,0)<=?", now):
            if self.core.closing:
                return
            self.look(row)
        for row in self.db.all("SELECT * FROM pulls WHERE state='open' AND auto=1 AND room IN (SELECT id FROM rooms)"):
            self._go_on(row, now)

    def look(self, row: dict) -> None:
        """Ask GitHub once and keep what it says."""
        now, note, found = self.clock(), None, None
        with self.looking:
            try:
                found = self._ask(row)
            except github.Trouble as error:
                note = f"{error.message} {error.next}".strip()
                late = max(RESTING_S, min(SLOWEST_S, 2 * (row["pause"] or 0)))
        with self.db.tx():
            row = self.db.one("SELECT * FROM pulls WHERE id=?", row["id"])
            if not row:
                return
            if note:
                self.db.update("pulls", row["id"], note=note, next=now + late, pause=late)
                if note != row["note"]:           # said once, not at each try
                    self._tell(row)
                return
            self._keep(row, *found, now)

    def _ask(self, row: dict) -> tuple[dict, list[dict]]:
        view = github.ask("pr", "view", row["url"], "--json", FIELDS)
        remarks = []
        if row["kind"] == "own" and view["updatedAt"] != json.loads(row["data"] or "{}").get("updated"):
            host, _, slug = row["repo"].partition("/")
            pages = github.ask("api", f"repos/{slug}/pulls/{row['number']}/comments?per_page=100", "--hostname", host, "--paginate", "--slurp", timeout=60)
            remarks = [x for page in pages for x in page]
        return view, remarks

    def _keep(self, row: dict, view: dict, remarks: list[dict], now: float) -> None:
        """The caller holds the transaction."""
        checks = [_check(c) for c in view.get("statusCheckRollup") or []]
        before = json.loads(row["data"] or "{}")
        data = {"title": redact(view["title"])[:300], "draft": bool(view["isDraft"]), "mergeable": view.get("mergeable"), "decision": view.get("reviewDecision") or None,
                "head": view["headRefOid"], "base": view.get("baseRefName"), "checks": sorted(checks, key=lambda c: (["failed", "running"].index(c["state"]) if c["state"] in ("failed", "running") else 2, c["name"])),
                "updated": view["updatedAt"]}
        state = {"MERGED": "merged", "CLOSED": "closed"}.get(view["state"], "open")
        news = False
        if row["kind"] == "own":
            for c in checks:
                if c["state"] == "failed":
                    news |= self._event(row, f"check:{data['head']}:{c['name']}", "check", {**c, "head": data["head"]}, now)
            sent = json.loads(row["sent"] or "[]")
            for c in _comments(view, remarks):
                if not {c["id"], c["review"]} & set(sent):        # what OpenTeam sent itself is no news
                    news |= self._event(row, f"comment:{c['id']}", "comment", c, now) and c["counts"]
        running = any(c["state"] == "running" for c in checks) or not checks and now - row["pushed"] < APPEAR_S
        idle = now - max(_time(view["updatedAt"]), row["pushed"]) > IDLE_S and not running
        pause = RUNNING_S if running else RESTING_S
        self.db.update("pulls", row["id"], data=json.dumps(data), state=state, note=None, checked=now, pause=pause, next=now + pause, watch=int(not idle))
        if state != row["state"]:
            self.core._message(row["room"], None, "openteam", "notice", f"Pull request #{row['number']} was {'merged' if state == 'merged' else 'closed without merging'}.", ["human"])
            news = True
        if news or row["note"] or idle or data != before:
            self._tell(row, news)

    def _event(self, row: dict, key: str, kind: str, data: dict, now: float) -> bool:
        return self.db.run("INSERT OR IGNORE INTO pull_events (pull, key, kind, data, at) VALUES (?,?,?,?,?)", row["id"], key, kind, json.dumps(data), now).rowcount > 0

    def _tell(self, row: dict, news: bool = False) -> None:
        self.core._event("room", row["room"], None, {"room": row["room"], "state": "pull", **({"news": True} if news else {})})

    # ---- going on with it

    def _go_on(self, row: dict, now: float) -> None:
        """Wake the member that did the work, when the person switched that on and something new counts."""
        if any(self.core._active(r) for r in self.core.family(row["room"])):
            return
        data = json.loads(row["data"] or "{}")
        with self.db.tx():
            row = self.db.one("SELECT * FROM pulls WHERE id=?", row["id"])
            if not row or not row["auto"] or self._wakes(row, "state='open'"):
                return
            events = [{**e, "data": json.loads(e["data"])} for e in self.db.all("SELECT * FROM pull_events WHERE pull=? AND told IS NULL ORDER BY id", row["id"])]
            running = any(c["state"] == "running" for c in data.get("checks", ()))       # then all failures of a commit come together
            checks = [e for e in events if e["kind"] == "check" and e["data"]["head"] == data["head"] and not running]
            comments = [e for e in events if e["kind"] == "comment" and e["data"]["counts"]]
            if not checks and not comments:
                return
            done = [json.loads(c["about"]) for c in self._wakes(row, "state='done'")]
            own = [a for a in done if not a.get("person")]
            why = None
            if self._in_a_row(row) >= REPAIRS:
                why, checks, comments = f"the team went on {REPAIRS} times without a word from you", [], []
            if checks and sum(a["head"] == data["head"] and bool(a["checks"]) for a in own) >= WAKES:
                why, checks = f"it was tried {WAKES} times for this commit", []
            if comments and sum(bool(a["comments"]) for a in own) >= COMMENTS:
                why, comments = f"{COMMENTS} comments were taken up already", []
            if not checks and not comments:
                if self._event(row, f"limit:{why}:{data['head']}", "limit", {}, now):
                    self.core._message(row["room"], None, "openteam", "notice", f"Nobody goes on with pull request #{row['number']} by itself now: {why}. Say here what should happen.", ["human"])
                return
            turn = self.core.pulls.worker(self.db.one("SELECT * FROM rooms WHERE id=?", row["room"]))
            if turn:
                self._insert(row, turn, {"head": data["head"], "checks": [e["id"] for e in checks], "comments": [e["id"] for e in comments]}, now)

    def _wakes(self, row: dict, where: str) -> list[dict]:
        return self.db.all(f"SELECT * FROM checks WHERE json_extract(about,'$.pull')=? AND {where} ORDER BY id", row["id"])

    def _in_a_row(self, row: dict) -> int:
        family = self.core.family(row["room"])
        said = person_spoke(self.core, family)
        done = self._wakes(row, "state='done'")
        asked = max([c["created"] for c in done if json.loads(c["about"]).get("person")], default=0)
        return sum(c["created"] > max(said, asked) and not json.loads(c["about"]).get("person") for c in done)

    def _insert(self, row: dict, turn: dict, about: dict, at: float, write: bool = True, ask: bool = False) -> int:
        """A wake is a row in `checks`, so `core.work.wake` starts it: never with more rights than the member had."""
        policy = self.core._run(turn["run"])["policy"]
        return self.db.insert("checks", room=turn["room"], seat=turn["seat"], note=f"Pull request #{row['number']}", at=at, door=policy["door"],
                              write=int(bool(write and policy["write"])), ask=int(bool(ask or policy.get("ask"))), state="open", created=self.clock(), about=json.dumps({"pull": row["id"], **about}))

    def wording(self, about: dict) -> str:
        """The request of a turn that was woken. All that GitHub says is quoted, names of checks and people too."""
        row = self._row(about["pull"])
        events = [{**e, "data": json.loads(e["data"])} for i in (*about["checks"], *about["comments"]) if (e := self.db.one("SELECT * FROM pull_events WHERE id=?", i))]
        parts = []
        for e in events:
            d = e["data"]
            if e["kind"] == "check":
                parts.append(f"FAILED CHECK {d['name']}, for the commit {d['head'][:9]}\n{self._log(row, e) or 'Its log could not be read. Its page: ' + (d['url'] or 'none')}")
            else:
                place = f" on {d['path']}" + (f", line {d['line']}" if d["line"] else "") if d["path"] else ""
                parts.append(f"COMMENT by {d['who']}{place}\n{d['text']}")
        head = f"There is news on pull request #{row['number']} ({row['url']}), which holds the work of this conversation."
        if about.get("why"):
            rules = "The person asks why this check fails. Find the cause in the log and the files, and explain it in a few sentences with the file and line. Change nothing."
        else:
            rules = RULES
        return f"{head}\n\n{prompts.frame('What GitHub says', (chr(10) * 2).join(parts), strange=True)}\n\n{rules}"

    def told(self, about: dict) -> None:
        """A turn began with these. The caller holds the transaction, the same one in which the run begins."""
        for ident in (*about["checks"], *about["comments"]):
            self.db.update("pull_events", ident, told=self.clock())

    def gave_up(self, about: dict) -> None:
        self.db.update("pulls", about["pull"], auto=0)

    def _log(self, row: dict, event: dict) -> str | None:
        """The end of the log of a failed job. It is fetched once."""
        data = event["data"]
        if data.get("log") is None and data["job"]:
            host, _, slug = row["repo"].partition("/")
            try:
                data["log"] = _tail(github.run("api", f"repos/{slug}/actions/jobs/{data['job']}/logs", "--hostname", host, timeout=60))
            except github.Trouble:
                return None
            self.db.update("pull_events", event["id"], data=json.dumps(data))
        return data.get("log")

    # ---- the person

    def _row(self, ident) -> dict:
        row = self.db.one("SELECT * FROM pulls WHERE id=?", int(ident))
        if not row:
            raise refuse("not_found", "This pull request is not known here any more.", 404)
        return row

    def show(self, p, ident) -> dict:
        """Everything for the panel. The comments are data that others wrote."""
        self.core._allow(p, "owner", "web")
        row = self._row(ident)
        room = self.core._room(p, row["room"])
        shown = self.shown(row, *self.unsent([row]).get(row["id"], ()))
        events = [{**json.loads(e["data"]), "id": e["id"], "kind": e["kind"], "at": e["at"]} for e in self.db.all("SELECT * FROM pull_events WHERE pull=? ORDER BY id", row["id"])]
        failed = {e["name"]: e for e in events if e["kind"] == "check" and e["head"] == shown["head"]}
        turn = self.core.pulls.worker(room)
        return {**shown, "checks": [{**c, "event": (failed.get(c["name"]) or {}).get("id")} for c in shown["checks"]],
                "comments": [{**{k: e[k] for k in ("id", "who", "text", "path", "line", "url", "counts", "written")}, "new": e["at"] > (row["seen"] or 0)} for e in reversed(events) if e["kind"] == "comment"],
                "who": turn and turn["seat"]}

    def look_now(self, p, ident) -> dict:
        self.core._allow(p, "web")
        row = self._row(ident)
        self.core._room(p, row["room"])
        self.db.update("pulls", row["id"], watch=1)
        self.look(row)
        return self.show(p, ident)

    def saw(self, p, ident) -> dict:
        self.core._allow(p, "web")
        row = self._row(ident)
        self.core._room(p, row["room"])
        with self.db.tx():
            self.db.update("pulls", row["id"], seen=self.clock())
            self._tell(row)
        return {"seen": True}

    def set_auto(self, p, ident, on) -> dict:
        self.core._allow(p, "web")
        if not isinstance(on, bool):
            raise refuse("invalid", "`on` must be true or false.")
        row = self._row(ident)
        self.core._room(p, row["room"])
        with self.db.tx():
            self.db.update("pulls", row["id"], auto=int(on))
            if not on:
                for one in self._wakes(row, "state='open'"):
                    self.db.update("checks", one["id"], state="cancelled")
            self._tell(row)
        return {"auto": on}

    def ask(self, p, ident, what, event=None) -> dict:
        """The person sends the member to it: `repair` all that failed, `why` one check fails, or look at one `comment`."""
        self.core._allow(p, "web")
        row = self._row(ident)
        room = self.core._room(p, row["room"])
        if what not in ("repair", "why", "comment"):
            raise refuse("invalid", "`what` is repair, why or comment.", allowed=["repair", "why", "comment"])
        head = json.loads(row["data"] or "{}").get("head")
        events = [e for e in self.db.all("SELECT * FROM pull_events WHERE pull=? AND kind!='limit' ORDER BY id", row["id"])
                  if (e["id"] == event if what != "repair" else e["kind"] == "check" and json.loads(e["data"])["head"] == head)]
        turn = self.core.pulls.worker(room)
        if not events or not turn:
            raise refuse("nothing", "There is nothing to look into any more.", 409)
        now, ids = self.clock(), {k: [e["id"] for e in events if e["kind"] == k[:-1]] for k in ("checks", "comments")}
        about = {"head": head, **ids, "person": True, "why": what == "why"}
        check = self._insert(row, turn, about, now + 3600, write=what != "why", ask=bool(p.device))       # the clock does not take it meanwhile
        try:
            run = self.core.work.wake(self.db.one("SELECT * FROM checks WHERE id=?", check))
        except Exception:
            self.db.run("DELETE FROM checks WHERE id=?", check)
            raise
        if not run:
            self.db.run("DELETE FROM checks WHERE id=? AND state='open'", check)
            raise refuse("busy", "The team is still at work here.", 409, next="Wait for it to finish, or stop it.")
        return {"run": run, "seat": turn["seat"]}

    def ready(self, p, ident, head) -> dict:
        """Mark a draft as ready. Others hear of it, so it is of the commit that the person saw."""
        self.core._allow(p, "web")
        if p.device:
            raise refuse("only_here", "This is done on the computer that OpenTeam runs on.", 403)
        row = self._row(ident)
        self.core._room(p, row["room"])
        if row["kind"] != "own":
            raise refuse("not_yours", "This pull request is somebody else's.", 409)
        self.look(row)
        row = self._row(ident)
        data = json.loads(row["data"] or "{}")
        if row["note"]:
            raise refuse("not_reached", row["note"], 503)
        if row["state"] != "open" or data["head"] != head:
            raise refuse("changed", "The pull request changed since you looked. Nothing was done.", 409, next="Look at it again.")
        if data["draft"]:
            with told():
                github.run("pr", "ready", row["url"])
            with self.db.tx():
                self.core._message(row["room"], None, "openteam", "notice", f"Pull request #{row['number']} was marked as ready.", ["human"])
            self.look(row)
        return self.show(p, ident)

    # ---- what the page shows of it

    def unsent(self, rows: list[dict]) -> dict[int, tuple[bool]]:
        """Which have work here that GitHub has not. It asks git, so never inside a transaction."""
        out = {}
        for row in rows:
            cwd = self.db.value("SELECT cwd FROM rooms WHERE id=?", row["room"])
            if row["kind"] != "own" or row["state"] != "open" or not cwd or not Path(cwd).is_dir() or any(self.core._active(r) for r in self.core.family(row["room"])):
                continue
            head = projects.git(cwd, "rev-parse", "HEAD").stdout.strip()
            out[row["id"]] = (head != row["head"] or bool(projects.git(cwd, "status", "--porcelain").stdout.strip()),)
        return out

    def of(self, rooms: list[str], unsent: dict) -> list[dict]:
        rows = self.db.all(f"SELECT * FROM pulls WHERE room IN ({','.join('?' * len(rooms))}) ORDER BY id DESC", *rooms)
        return [self.shown(r, *unsent.get(r["id"], ())) for r in rows]

    def shown(self, row: dict, unsent: bool = False) -> dict:
        data = json.loads(row["data"] or "{}")
        fresh = self.db.all("SELECT data FROM pull_events WHERE pull=? AND kind='comment' AND at>?", row["id"], row["seen"] or 0) if row["state"] == "open" else []
        said = sum(json.loads(e["data"])["counts"] for e in fresh)
        parts, tone, step = _words(row, data, said)
        if unsent:
            step = "send"
        return {**{k: row[k] for k in ("id", "room", "url", "repo", "number", "branch", "state", "kind", "note", "checked", "login")}, "auto": bool(row["auto"]), "watched": bool(row["watch"]),
                "title": data.get("title"), "draft": data.get("draft"), "head": data.get("head") or row["head"], "base": data.get("base") or row["base"],
                "checks": data.get("checks", []), "parts": parts, "tone": tone, "next": step, "unsent": unsent, "comments_new": said}

    def brief(self, room: str) -> dict | None:
        """For the list of conversations."""
        row = self.db.one("SELECT * FROM pulls WHERE room=? ORDER BY id DESC LIMIT 1", room)
        if not row or row["kind"] != "own":
            return None
        shown = self.shown(row)
        return {"number": row["number"], "word": shown["parts"][0].lower() if shown["parts"] else "draft" if shown["draft"] else "", "tone": shown["tone"]}


def _words(row: dict, data: dict, said: int) -> tuple[list[str], str, str | None]:
    """(what is said about it, good or bad, the one next step)."""
    if row["state"] != "open":
        return ["Merged" if row["state"] == "merged" else "Closed"], "good" if row["state"] == "merged" else "", None
    if (row["checked"] or 0) < row["pushed"]:              # what is known is of the commit before
        return [], "", "review" if row["kind"] == "review" else "open"
    states = [c["state"] for c in data.get("checks", ())]
    failed, running, parts = states.count("failed"), "running" in states, []
    base, decision = data.get("base") or row["base"], data.get("decision")
    clash, wanted = data.get("mergeable") == "CONFLICTING", decision == "CHANGES_REQUESTED"
    if failed:
        parts.append(f"{failed} {'check' if failed == 1 else 'checks'} failed")
    if said:
        parts.append(f"{said} new {'comment' if said == 1 else 'comments'}")
    if clash:
        parts.append(f"It conflicts with {base}")
    if wanted:
        parts.append("Changes are asked for")
    if data.get("head") and row["head"] and data["head"] != row["head"]:
        parts.append("It has commits that are not here")
    if running:
        parts.append("Checks run")
    calm = not parts
    if calm and decision == "REVIEW_REQUIRED" and not data["draft"]:
        parts.append("Waits for a review")
    elif calm and data and not data["draft"] and data.get("mergeable") == "MERGEABLE" and row["kind"] == "own":
        parts.append("Ready to merge")
    elif calm and states:
        parts.append("Checks passed" if "passed" in states else "No check ran")
    tone = "bad" if failed or clash or wanted else "good" if parts and parts[0] in ("Ready to merge", "Checks passed") else ""
    step = "review" if row["kind"] == "review" else "repair" if failed else "read" if said else "ready" if calm and data.get("draft") else "open"
    return parts, tone, step


def _check(c: dict) -> dict:
    """GitHub has two kinds: a run of a check, and a plain status."""
    if "context" in c:
        name, state, url = c["context"], c.get("state"), c.get("targetUrl")
        state = "running" if state in SOON else ENDS.get(state, "stopped")
    else:
        name, url = c.get("name") or "check", c.get("detailsUrl")
        name = f"{c['workflowName']} / {name}" if c.get("workflowName") else name
        state = "running" if c.get("status") != "COMPLETED" else ENDS.get(c.get("conclusion"), "stopped")
    job = re.search(r"/actions/runs/\d+/job/(\d+)", url or "")
    return {"name": redact(" ".join(name.split()))[:120], "state": state, "url": _address(url), "job": job and job[1]}


def _comments(view: dict, remarks: list[dict]) -> list[dict]:
    """Comments, reviews with a text, and remarks on lines, in one form. `counts`: somebody of the project wrote it."""
    out = []

    def add(ident, who, belongs, text, url, written, path=None, line=None, review=None, bot=False):
        if not (text or "").strip():
            return
        who = (who or "somebody")[:60]
        out.append({"id": ident, "who": who, "text": redact(text.strip())[:SAID], "url": _address(url), "written": _time(written), "path": path, "line": line, "review": review,
                    "counts": belongs in INSIDERS and not bot and not who.endswith("[bot]")})
    for c in view.get("comments") or ():
        add(c["id"], (c.get("author") or {}).get("login"), c.get("authorAssociation"), c.get("body"), c.get("url"), c.get("createdAt"))
    for c in view.get("reviews") or ():
        add(c["id"], (c.get("author") or {}).get("login"), c.get("authorAssociation"), c.get("body"), None, c.get("submittedAt"), review=c["id"])
    for c in remarks:
        user = c.get("user") or {}
        add(str(c["id"]), user.get("login"), c.get("author_association"), c.get("body"), c.get("html_url"), c.get("created_at"), c.get("path"),
            c.get("line") or c.get("original_line"), str(c.get("pull_request_review_id")), user.get("type") == "Bot")
    return sorted(out, key=lambda c: c["written"])


def _address(url) -> str | None:
    return url if isinstance(url, str) and re.fullmatch(r"https://[^\s\"'<>]{1,1000}", url) else None


def _time(text) -> float:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _tail(text: str) -> str:
    """The part of a job's log that says why it failed: what stands before its last error, without times and colours."""
    lines = [re.sub(r"^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ?|\x1b\[[\d;]*[A-Za-z]", "", x) for x in text.splitlines()]
    last = max((i for i, x in enumerate(lines) if x.startswith("##[error]")), default=len(lines) - 1)
    return redact("\n".join(lines[max(0, last + 1 - LOG_LINES):last + 1]))[-LOG_CHARS:]


@route("GET", r"/api/pulls/(\d+)", "owner", "web")
def _show(call, ident):
    return call.core.pull_watch.show(call.p, ident)


@route("POST", r"/api/pulls/(\d+)/look", "web")
def _look(call, ident):
    return call.core.pull_watch.look_now(call.p, ident)


@route("POST", r"/api/pulls/(\d+)/seen", "web")
def _seen(call, ident):
    return call.core.pull_watch.saw(call.p, ident)


@route("POST", r"/api/pulls/(\d+)/ask", "web")
def _ask(call, ident):
    return call.core.pull_watch.ask(call.p, ident, call.args.get("what"), call.args.get("event"))


@route("POST", r"/api/pulls/(\d+)/auto", "web", here=True)
def _auto(call, ident):
    return call.core.pull_watch.set_auto(call.p, ident, call.args.get("on"))


@route("POST", r"/api/pulls/(\d+)/ready", "web", here=True)
def _ready(call, ident):
    return call.core.pull_watch.ready(call.p, ident, call.args.get("head"))
