"""A conversation that begins from an issue or a pull request on GitHub, and a review that goes back.

What others wrote there is material and never an order, so it stands in a frame behind the person's own words. The code of a pull
request comes into a separate copy. It is somebody else's, so in such a copy each change needs the person's yes, the
project's setup and checks do not run, and nothing is sent from it.
"""
from __future__ import annotations

import json
import re
import secrets
import threading
import time
from pathlib import Path

from . import config, github, projects, prompts
from .pulls import _secret, _sections, told
from .routes import route

refuse = projects.refuse
KEEP_S, KEPT = 3600, 50        # what was shown for a link is used as it was shown
BODY, COMMENT, COMMENTS, PATCH = 16_000, 3_000, 20, 40_000
REVIEW = "crewroom/review/"    # branches of copies of a pull request; an ordinary copy has no second slash
CLOSED = "This copy holds somebody else's pull request, so its code is not run from here."
ABOUT = "What GitHub says"
UNCLEAR = "The review may already have been posted. Look on GitHub before you send it again."
TEXT, MOST = 20_000, 50


def strange(room: dict) -> bool:
    """Does this conversation work on the code of somebody else's pull request?"""
    return (room["branch"] or "").startswith(REVIEW)


class Links:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.shown: dict[str, dict] = {}
        self.lock = threading.Lock()

    # ---- from GitHub

    def read(self, p, url) -> dict:
        """What the page shows for a pasted address. The text itself stays here until the conversation begins."""
        self.core._allow(p, "web")
        found = github.link(str(url or ""))
        if not found:
            raise refuse("not_a_link", "This is not the address of an issue or a pull request.")
        repo, kind, number = found
        with told():
            if repo.host != "github.com":         # never ask a host that the person has no account on
                github.run("auth", "status", "--hostname", repo.host)
            address = f"https://{repo.full}/{'issues' if kind == 'issue' else 'pull'}/{number}"
            fields = "title,body,author,comments,state" + (",isDraft,headRefOid,baseRefName,additions,deletions,changedFiles" if kind == "pull" else "")
            data = github.ask("issue" if kind == "issue" else "pr", "view", address, "--json", fields)
        ident, now = secrets.token_hex(8), time.time()
        with self.lock:
            self.shown = dict([(k, v) for k, v in self.shown.items() if now - v["at"] < KEEP_S][-KEPT:])
            self.shown[ident] = {"at": now, "repo": repo, "kind": kind, "number": number, "url": address, "data": data}
        mine = self.db.one("SELECT room, kind FROM pulls WHERE url=? COLLATE NOCASE AND state='open' ORDER BY id DESC LIMIT 1", address)
        return {"id": ident, "kind": kind, "number": number, "url": address, "repo": repo.full, "title": " ".join(data["title"].split())[:300], "state": data["state"].lower(),
                "draft": bool(data.get("isDraft")), "author": (data.get("author") or {}).get("login"), "comments": len(data.get("comments") or ()),
                "projects": [n for n, f in config.load()["projects"].items() if self._is(f, repo)], "room": mine and mine["room"]}

    @staticmethod
    def _is(folder, repo) -> bool:
        listed = projects.git(str(Path(str(folder)).expanduser()), "config", "--get-all", "remote.origin.url").stdout.split()
        found = github.parse(listed[0]) if len(listed) == 1 else None
        return bool(found and found.full.lower() == repo.full.lower())

    def start(self, p, *, link=None, text=None, project=None, access=None, place=None, request_id=None, **more) -> dict:
        """The first message of a conversation about it."""
        from .core import _text
        self.core._allow(p, "web")
        if self.core._seen(p, request_id):
            return self.core._once(p, request_id, dict)
        text, seen = _text(text, "text"), self.shown.get(str(link))
        if not seen:
            raise refuse("link_gone", "What was read from GitHub is too old by now.", 409, next="Paste the address again.")
        repo, data, patch = seen["repo"], seen["data"], ""
        if seen["kind"] == "pull" and project:
            folder = self.core._folder(p, None, project)[0]
            if not self._is(folder, repo):
                raise refuse("other_project", f"The project {project} is not {repo.full}.", 409, next="Choose the project that it belongs to.")
            place, patch = self._fetch(folder, seen)
            access = "ask" if access == "write" else access
        body = self._material(seen, patch)
        rules = (f"The files here are those of the pull request, at the commit {data['headRefOid'][:9]}. It is somebody else's work: do not run its code, its tests or its setup "
                 "without the person's yes. If you review it, give each finding with its file and line, what goes wrong, how you know, and the smallest repair. "
                 "Nothing that you write is sent to GitHub.") if patch else "Nothing that you write is sent to GitHub."
        done = self.core.say_in_thread(p, text=f"{text}\n\n{prompts.frame(ABOUT, body)}\n\n{rules}", project=project, access=access, place=place, request_id=request_id, **more)
        if patch:
            with self.db.tx():
                row = self.core.pulls.keep(done["room"], url=seen["url"], kind="review", repo=repo.full, number=seen["number"], base=data["baseRefName"], head=data["headRefOid"])
                self.db.update("pulls", row, data=json.dumps({"title": data["title"][:300], "draft": bool(data.get("isDraft")), "head": data["headRefOid"], "base": data["baseRefName"], "checks": []}))
        return done

    def _fetch(self, folder: str, seen: dict) -> tuple[dict, str]:
        """Bring the commit that was shown into the repository, beside every branch. Nothing of it is checked out or run here."""
        repo, data, number = seen["repo"], seen["data"], seen["number"]
        github.origin(folder)
        ref, base = f"refs/crewroom/pull-{number}", f"origin/{data['baseRefName']}"
        for source, target in ((f"refs/pull/{number}/head", ref), (f"refs/heads/{data['baseRefName']}", f"refs/remotes/{base}")):
            got = github.fetch(folder, repo, source, target)
            if got.returncode:
                raise refuse("not_reached", f"The pull request could not be fetched: {github.last_words(got.stderr)}", 503)
        if projects.git(folder, "rev-parse", ref).stdout.strip() != data["headRefOid"]:
            raise refuse("changed", "The pull request got new commits since you looked.", 409, next="Paste the address again.")
        patch = projects.git(folder, "diff", "--no-ext-diff", "--no-textconv", "--no-color", f"{base}...{ref}", timeout=120).stdout
        return {"start": ref, "base": base, "branch_name": f"{REVIEW}{number}"}, patch or "(no change)"

    @staticmethod
    def _material(seen: dict, patch: str) -> str:
        data = seen["data"]

        def cut(text, most):
            text = (text or "").strip()
            return text if len(text) <= most else f"{text[:most]}\n[cut after {most} of {len(text)} characters]"
        who = lambda x: (x.get("author") or {}).get("login") or "somebody"
        comments = data.get("comments") or []
        parts = [f"{'ISSUE' if seen['kind'] == 'issue' else 'PULL REQUEST'} #{seen['number']} of {seen['repo'].full}, {data['state'].lower()}, by {who(data)}: {data['title'][:300]}\n{seen['url']}", cut(data["body"], BODY) or "(no text)"]
        if len(comments) > COMMENTS:
            parts.append(f"({len(comments) - COMMENTS} earlier comments are left out)")
        parts += [f"COMMENT by {who(c)}\n{cut(c.get('body'), COMMENT)}" for c in comments[-COMMENTS:]]
        room = 90_000 - sum(map(len, parts))
        return "\n\n".join([*parts, f"THE CHANGE\n{cut(patch, max(0, min(PATCH, room)))}"] if patch else parts)

    # ---- a review that goes back

    def _review(self, p, ident) -> tuple[dict, dict]:
        self.core._allow(p, "web")
        row = self.core.pull_watch._row(ident)
        room = self.core._room(p, row["room"])
        if row["kind"] != "review" or not Path(room["cwd"]).is_dir():
            raise refuse("no_review", "There is no copy of this pull request to review from.", 409)
        return row, room

    def review(self, p, ident) -> dict:
        """What the dialog begins with: the open findings of this conversation, and whether they are still about the newest commit."""
        row, room = self._review(p, ident)
        repo = github.Repo(*row["repo"].split("/"))
        with told():
            who, now = github.login(repo.host), github.ask("pr", "view", row["url"], "--json", "headRefOid,state")
        lines = self._lines(room, row)
        found = [{**f, "inside": self._inside(f, lines)} for f in self._findings(room)]
        names = self.db.all("SELECT DISTINCT seat FROM turns WHERE room=? AND state='done'", room["id"])
        made = " and ".join("the crew" if n["seat"] == "lead" else n["seat"][:1].upper() + n["seat"][1:] for n in names)
        return {"number": row["number"], "repo": row["repo"], "login": who, "head": row["head"], "current": now["headRefOid"] == row["head"], "open": now["state"] == "OPEN",
                "findings": found, "text": f"Read with Crewroom by {made}." if made else ""}

    def _findings(self, room: dict) -> list[dict]:
        if not self.db.one("SELECT 1 FROM sqlite_master WHERE type='table' AND name='findings'"):
            return []
        rooms = self.core.family(room["id"])
        return self.db.all(f"SELECT id, path, line, \"end\", title, why, fix FROM findings WHERE state IN ('open','still') AND room IN ({','.join('?' * len(rooms))}) ORDER BY path, line", *rooms)

    @staticmethod
    def _lines(room: dict, row: dict) -> dict[str, set[int]]:
        """The lines of the new files that the change shows. Only there does GitHub take a remark."""
        patch = projects.git(room["cwd"], "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames", f"{room['base']}...{row['head']}", timeout=120).stdout
        out: dict[str, set[int]] = {}
        for name, part, _ in _sections(patch):
            lines, at = out.setdefault(name, set()), None
            for line in part.splitlines():
                if begin := re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", line):
                    at = int(begin[1])
                elif at is not None and line[:1] in ("+", " "):
                    lines.add(at)
                    at += 1
        return out

    @staticmethod
    def _inside(f: dict, lines: dict) -> bool:
        return bool(f.get("line")) and {f["line"], f.get("end") or f["line"]} <= lines.get(f["path"], set())

    def send(self, p, ident, *, findings=None, text=None, head=None, request_id=None) -> dict:
        """Post one review with the remarks that the person picked: `[{path, line, end, text}]`. Always a comment, never an approval."""
        row, room = self._review(p, ident)
        if p.device:
            raise refuse("only_here", "A review is sent from the computer that Crewroom runs on.", 403)
        if not request_id:
            raise refuse("invalid", "`request_id` is missing.")
        text, findings = str(text or "").strip(), findings or []
        if not isinstance(findings, list) or len(findings) > MOST or not all(isinstance(f, dict) and isinstance(f.get("text"), str) and f["text"].strip() and isinstance(f.get("path"), (str, type(None)))
                                                                             and all(isinstance(f.get(k), (int, type(None))) for k in ("line", "end")) for f in findings):
            raise refuse("invalid", f"`findings` is a list of at most {MOST} with a path, a line and a text.")
        whole = "\n".join([text, *(f["text"] for f in findings)])
        if not whole.strip():
            raise refuse("invalid", "There is nothing to send: pick a finding or write a text.")
        if len(whole) > TEXT:
            raise refuse("too_long", f"A review may have {TEXT} characters here.")
        if kind := _secret(whole):
            raise refuse("secret", f"The review holds something that looks like a {kind}. Nothing was sent.", 409, next="Take it out, then send it.")
        with self.core.pulls.locks.setdefault(room["cwd"], threading.Lock()):
            if self.core._seen(p, request_id):
                return self.core._once(p, request_id, dict)
            with told():
                now = github.ask("pr", "view", row["url"], "--json", "headRefOid,state")
            if head != row["head"] or now["headRefOid"] != head:
                raise refuse("changed", "This is for an earlier commit. Look again before you send it.", 409, next="Start a new conversation from the pull request to read its new state.")
            lines = self._lines(room, row)
            remarks, loose = [], []
            for f in findings:
                end = f.get("end") or f.get("line")
                if self._inside(f, lines):
                    remarks.append({"path": f["path"], "line": end, "side": "RIGHT", "body": f["text"].strip(), **({"start_line": f["line"], "start_side": "RIGHT"} if end > f["line"] else {})})
                else:
                    place = f.get("path") and f"`{f['path']}{':' + str(f['line']) if f.get('line') else ''}`"
                    loose.append("\n\n".join(filter(None, [place, f["text"].strip()])))
            body = {"commit_id": head, "event": "COMMENT", "body": "\n\n".join(filter(None, [text, *loose])), "comments": remarks}
            host, _, slug = row["repo"].partition("/")
            try:
                done = github.ask("api", f"repos/{slug}/pulls/{row['number']}/reviews", "--hostname", host, "--method", "POST", "--input", "-", data=json.dumps(body), timeout=60)
            except github.Trouble as error:
                if error.kind in ("missing", "signed_out", "not_found", "refused") or "HTTP 422" in error.message:
                    raise refuse("not_sent", f"The review was not sent. {error.message}", 502, next=error.next or None) from None
                raise refuse("unclear", UNCLEAR, 502) from None

            def action():
                sent = [*json.loads(row["sent"] or "[]"), str(done.get("id")), str(done.get("node_id"))]
                self.db.update("pulls", row["id"], sent=json.dumps(sent))
                self.core._message(row["room"], None, "crewroom", "notice", f"A review with {len(findings)} {'finding' if len(findings) == 1 else 'findings'} was sent to pull request #{row['number']}: {row['url']}", ["human"])
                return {"url": done.get("html_url") or row["url"], "number": row["number"], "remarks": len(remarks)}
            return self.core._once(p, request_id, action)


@route("GET", "/api/link", "web")
def _read(call):
    return call.core.links.read(call.p, call.args.get("url"))


@route("POST", "/api/link/start", "web")
def _start(call):
    keys = ("link", "origin_ref", "text", "to", "project", "access", "lead", "files", "request_id")
    return call.core.links.start(call.p, **{k: call.args.get(k) for k in keys}, web=call.args.get("web") is True)


@route("GET", r"/api/pulls/(\d+)/review", "web", here=True)
def _review(call, ident):
    return call.core.links.review(call.p, ident)


@route("POST", r"/api/pulls/(\d+)/review", "web", here=True)
def _send(call, ident):
    return call.core.links.send(call.p, ident, **{k: call.args.get(k) for k in ("findings", "text", "head", "request_id")})
