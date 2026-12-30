"""Pull requests: the work of a separate copy goes to GitHub, by the click of the person on this computer.

What leaves is exactly what the person saw. The dialog shows a commit and the state of the files (a git tree) with the text; the
click names both again, and everything stops when one of them is not the same any more. Members have no tool for any of this, and
neither the owner's token, which coding agents hold, nor a phone nor a chat app can do it.
"""
from __future__ import annotations

import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from ..engine.approvals import guarded
from ..system.redact import redact
from ..system.routes import route
from . import folders as projects, github

refuse = projects.refuse
LONG = 8_000_000         # characters of a change that are looked through for keys
TITLE, TEXT = 256, 60_000
SOON_S = 15              # then GitHub is asked for the first time what became of it
UNCLEAR = "The branch was sent. Whether the pull request was opened is not known. Look on GitHub before you try again."
AGAIN = "Close this and open it again to see what is there now."


class Pulls:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.locks: dict[str, threading.Lock] = {}      # one sending at a time from a folder

    # ---- what would be sent

    def _place(self, p, ident: str) -> dict:
        """The conversation, when it has a separate copy of its own to send."""
        self.core._allow(p, "web")
        room = self.core._room(p, ident)
        if not projects.is_copy(room["cwd"]):
            raise refuse("no_copy", "This conversation works in the project's own folder. Pull requests are opened from a separate copy.", 409,
                         next="Start a conversation with \"Separate copy\", below the message box.")
        if not Path(room["cwd"]).is_dir():
            raise refuse("copy_gone", f"The separate copy of this conversation was removed. Its work is on the branch {room['branch']}.", 409)
        if room["branch"] and room["branch"].startswith("crewroom/review/"):
            raise refuse("not_yours", "This copy holds somebody else's pull request, so nothing is sent from it.", 409)
        self.core._readable(room["cwd"])
        now = projects.git(room["cwd"], "branch", "--show-current").stdout.strip()
        if not room["branch"] or now != room["branch"]:
            raise refuse("other_branch", f"This copy is on {'the branch ' + now if now else 'no branch'} now, and not on its own, {room['branch']}. Nothing is sent.", 409,
                         next=f"Ask the crew to go back to {room['branch']}.")
        self._quiet(room)
        return room

    def _quiet(self, room: dict) -> None:
        if any(self.core._active(r) for r in self.core.family(room["id"])) or self.core.writing(room["cwd"]):
            raise refuse("busy", "The crew is still at work here.", 409, next="Wait for it to finish, or stop it.")

    def preview(self, p, ident: str, base: str | None = None) -> dict:
        """Everything the dialog shows. It asks GitHub, and sends nothing."""
        room = self._place(p, ident)
        cwd, branch = room["cwd"], room["branch"]
        repo, address = github.origin(cwd)
        with told(), ThreadPoolExecutor(4) as pool:
            who = pool.submit(github.login, repo.host)
            about = pool.submit(github.ask, "api", f"repos/{repo.slug}", "--hostname", repo.host)
            open_now = pool.submit(self._open_pull, repo, branch)
            heads = self._heads(cwd, repo)
            who, about, open_now = who.result(), about.result(), open_now.result()
        if not (about.get("permissions") or {}).get("push"):
            raise refuse("no_push", f"{who} may not send branches to {repo.full}.", 403, next="Ask its owner for the right to write there.")
        default = about.get("default_branch")
        base = (open_now or {}).get("baseRefName") or base or (room["base"] if room["base"] in heads else default)
        if base not in heads:
            raise refuse("unknown_branch", f"There is no branch {base!r} on {repo.full}.", 404, allowed=sorted(heads)[:30])
        if branch in (base, default):
            raise refuse("own_branch", f"{branch} is the branch that others work from, so it is not sent from here.", 409)
        target = f"refs/remotes/origin/{base}"
        got = github.fetch(cwd, repo, f"refs/heads/{base}", target)
        if got.returncode:
            raise refuse("not_reached", f"The branch {base} could not be fetched: {github.last_words(got.stderr)}", 503)
        head, tree = self._state(cwd)
        start = projects.git(cwd, "merge-base", "HEAD", target).stdout.strip()
        if not start:
            raise refuse("unrelated", f"This branch and {base} on GitHub have no commit in common.", 409, next="Choose another branch.")
        if heads.get(branch) and projects.git(cwd, "merge-base", "--is-ancestor", heads[branch], "HEAD").returncode:
            raise refuse("behind", "GitHub has commits on this branch that this copy does not have. Nothing is sent.", 409,
                         next="Ask the crew to bring them in, and look at the result.")
        saved = projects.git(cwd, "rev-parse", "HEAD^{tree}").stdout.strip() == tree
        if projects.git(cwd, "diff", "--quiet", start, tree).returncode == 0:
            raise refuse("nothing", f"There is no change to send: the files are as on {base}.", 409)
        if saved and heads.get(branch) == head and open_now:
            raise refuse("nothing", f"GitHub has everything already, in pull request #{open_now['number']}.", 409)
        top = projects.git(cwd, "rev-parse", "--show-toplevel").stdout.strip()
        files, found, unread = self._look(top, start, head, tree, not saved)
        checks = self.core.checks.of_room(p, ident)
        return {"head": head, "tree": tree, "branch": branch, "base": base, "bases": sorted(heads.keys() - {branch}, key=lambda b: (b != default, b))[:200],
                "repo": repo.full, "public": about.get("private") is False, "address": address if github.parse(address) != repo else None, "login": who,
                "ssh": bool(re.match(r"ssh://|[\w.\-]+@", address)),
                "commits": self._commits(cwd, target, not saved), "files": files, "careful": self._careful(top, files, unread), "secrets": found,
                "checks": [{"name": c["name"], "last": c["last"] and {k: c["last"][k] for k in ("id", "state", "exit", "started", "ended", "current")}} for c in checks["checks"]],
                "pull": open_now and {"number": open_now["number"], "url": open_now["url"], "draft": bool(open_now["isDraft"]), "title": open_now["title"]},
                "title": self._first_name(ident), "text": self.footer(ident), "writer": (self.worker(room) or {}).get("seat"), "written": self.written(p, ident)}

    def _heads(self, cwd: str, repo) -> dict[str, str]:
        listed = github.git(cwd, repo, "ls-remote", "--heads", "origin", timeout=60)
        if listed.returncode:
            raise refuse("not_reached", f"The repository on {repo.host} could not be read: {github.last_words(listed.stderr)}", 503,
                         next="Check that `gh auth status` in a terminal shows the right account, then try again.")
        pairs = (line.split("\t", 1) for line in listed.stdout.splitlines() if "\t" in line)
        return {name.removeprefix("refs/heads/"): sha for sha, name in pairs}

    @staticmethod
    def _open_pull(repo, branch: str) -> dict | None:
        found = github.ask("pr", "list", "-R", repo.full, "--head", branch, "--state", "open", "--json",
                           "number,url,isDraft,title,baseRefName,headRefOid,isCrossRepository")
        return next((x for x in found if not x.get("isCrossRepository")), None)       # a fork may have a branch of the same name

    @staticmethod
    def _state(cwd: str) -> tuple[str, str]:
        head, tree = projects.git(cwd, "rev-parse", "HEAD").stdout.strip(), projects.files_tree(cwd)
        if not head or not tree:
            raise refuse("too_much", "The files of this copy cannot be read as a whole: git does not answer, or there is too much that it does not know yet.", 409,
                         next="Look for large new files that belong into .gitignore.")
        return head, tree

    @staticmethod
    def _commits(cwd: str, target: str, open_files: bool) -> list[str]:
        """The titles of the commits that go along; everybody can read them."""
        listed = projects.git(cwd, "log", "--format=%h %s", "-n", "50", f"{target}..HEAD").stdout.splitlines()
        return [*(["What is not committed yet, as one commit with the title below"] if open_files else []), *(redact(x)[:200] for x in listed)]

    def _look(self, top: str, start: str, head: str, tree: str, open_files: bool) -> tuple[list[dict], list[dict], set[str]]:
        """(the files, where something looks like a key, the files that could not be looked through)."""
        quiet = ("--no-ext-diff", "--no-textconv", "--no-renames", "--no-color")
        shown = projects.git(top, "diff", *quiet, start, tree, timeout=120).stdout
        files, unread, used = [], set(), 0
        parts = {name: (patch, added) for name, patch, added in _sections(shown[:LONG])}
        for line in filter(None, projects.git(top, "diff", *quiet, "--numstat", "-z", start, tree, timeout=120).stdout.split("\0")):
            added, removed, name = line.split("\t", 2)
            patch = parts.get(name, ("", ""))[0]
            if added == "-" or name not in parts:
                unread.add(name)
            used += len(patch)
            files.append({"name": name, "added": int(added) if added.isdigit() else None, "removed": int(removed) if removed.isdigit() else None,
                          "patch": patch if used <= projects.MAX_DIFF else "", "new": "\nnew file mode" in patch[:400], "gone": "\ndeleted file mode" in patch[:400]})
        found = [{"file": redact(name), "kind": kind, "commit": None} for name, (_, added) in parts.items() if (kind := _secret(f"{name}\n{added}"))]
        # A key that a later commit took out again is still in the commits, and those go along.
        mark = "\x01"
        history = projects.git(top, "log", "-p", *quiet, "--diff-merges=first-parent", f"--format={mark}%h%n%B{mark}", head, "--not", "--remotes=origin", timeout=120).stdout
        if len(history) > LONG:
            unread.add("The earlier commits of this branch")
        pieces = history[:LONG].split(mark)[1:]
        for said, patches in zip(pieces[::2], pieces[1::2]):
            commit, _, message = said.partition("\n")
            if kind := _secret(message):
                found.append({"file": "its message", "kind": kind, "commit": commit})
            known = {f["file"] for f in found}
            found += [{"file": redact(name), "kind": kind, "commit": commit} for name, _, added in _sections(patches)
                      if name not in known and (kind := _secret(f"{name}\n{added}"))]
        return files, found, unread

    @staticmethod
    def _careful(top: str, files: list[dict], unread: set[str]) -> list[dict]:
        """What the person has to look at and tick before it is sent."""
        out = []
        for f in files:
            why = "workflow" if f["name"].startswith(".github/workflows/") else "guarded" if guarded(top, f["name"]) else "unread" if f["name"] in unread else None
            if why:
                out.append({"name": f["name"], "why": why})
        return out + [{"name": name, "why": "unread"} for name in sorted(unread - {f["name"] for f in files})]

    # ---- its text

    def footer(self, ident: str) -> str:
        """Who did it. The person sees the line in the text and may change it."""
        did: dict[tuple, str] = {}
        rooms = self.core.family(ident)
        for t in self.db.all(f"SELECT t.*, r.lead FROM turns t JOIN rooms r ON r.id=t.room WHERE t.state='done' AND t.room IN ({','.join('?' * len(rooms))}) ORDER BY t.id", *rooms):
            who = (t["seat"], t["model"])
            if json.loads(t["submitted"] or "{}").get("findings"):
                did[who] = "checked"
            elif t["tree"] and self._changed_files(t):
                did[who] = "built"
            else:
                did.setdefault(who, "")
        if not did:
            return ""
        names = {who: ("the crew" if who[0] == "lead" else who[0][:1].upper() + who[0][1:]) + (f" ({who[1]})" if who[1] else "") for who in did}
        parts = [" and ".join(names[w] for w in did if did[w] == part) + f" {part or 'took part'}" for part in ("built", "checked", "") if part in did.values()]
        return "Made with Crewroom: " + ", ".join(parts)

    def _changed_files(self, turn: dict) -> bool:
        run = self.core._run(turn["run"])
        cwd = self.db.value("SELECT cwd FROM rooms WHERE id=?", turn["room"])
        return bool(run["tree_after"] and projects.changed(cwd, json.loads(run["tree_before"] or "{}"), json.loads(run["tree_after"])))

    def _first_name(self, ident: str) -> str:
        rooms = self.core.family(ident)
        return self.db.value(f"SELECT name FROM rooms WHERE id IN ({','.join('?' * len(rooms))}) ORDER BY created LIMIT 1", *rooms)

    def worker(self, room: dict) -> dict | None:
        """The last turn of the member to ask about this work: who changed its files last, else who worked here last."""
        rooms = self.core.family(room["id"])
        turns = self.db.all(f"SELECT t.* FROM turns t JOIN rooms r ON r.id=t.room WHERE r.cwd=? AND r.id IN ({','.join('?' * len(rooms))}) ORDER BY t.id DESC", room["cwd"], *rooms)
        return next((t for t in turns if t["tree"] and self._changed_files(t)), turns[0] if turns else None)

    def write(self, p, ident: str, request_id=None) -> dict:
        """Ask that member for a title and a text. It only reads; nothing is sent with it."""
        room = self._place(p, ident)
        turn = self.worker(room)
        if not turn:
            raise refuse("nobody", "Nobody worked here yet who could write it.", 409)
        base = room["base"] or "the project's main branch"
        ask = (f"Write the title and the text of a pull request for the work on this branch, compared with {base}. Read the changes first. People who did not follow "
               "this conversation read it. First line: `Title: ` and at most 70 characters that say what is different now. Then an empty line and the text: why it "
               "was needed, what changed in behaviour, how it was checked with the real result, and what is open. Say \"not checked\" where nothing was checked. "
               "No praise, no list of files, under 200 words, Markdown. Your whole answer is that title and text; nothing is sent before the person has read it.")
        before, seat = _tree(room["cwd"]), turn["seat"]

        def action():
            return {"run": self.core._begin(turn["room"], "crewroom", ask, [seat], "parallel", {"door": "web", "write": False}, before), "seat": seat}
        done = self.core._once(p, request_id, action)
        with self.db.tx():
            self.db.run("UPDATE rooms SET pull_text=? WHERE id=?", done["run"], ident)
        return done

    def written(self, p, ident: str) -> dict | None:
        """How far that is: {"state": "working" | "done" | "failed", "seat", "title", "text"}."""
        self.core._allow(p, "web")
        rooms = self.core.family(self.core._room(p, ident)["id"])
        asked = self.db.value(f"SELECT max(pull_text) FROM rooms WHERE id IN ({','.join('?' * len(rooms))})", *rooms)
        run = self.db.one("SELECT * FROM runs WHERE id=?", asked) if asked else None
        if not run:
            return None
        seat = json.loads(run["seats"])[0]
        answer = self.db.value("SELECT text FROM messages WHERE run=? AND kind='answer' ORDER BY seq DESC LIMIT 1", asked)
        if run["state"] in ("queued", "running", "needs_input"):
            return {"state": "working", "seat": seat}
        found = re.search(r"^[#*_\s]*Title:[*_\s]*(.+?)[*_\s]*$", answer or "", re.M | re.I)
        if not found:
            return {"state": "failed", "seat": seat}
        footer = self.footer(ident)
        return {"state": "done", "seat": seat, "run": asked, "title": found[1].strip("`\"")[:TITLE],
                "text": answer[found.end():].strip() + (f"\n\n{footer}" if footer else "")}

    # ---- the click

    def send(self, p, ident: str, *, head=None, tree=None, title=None, text=None, base=None, draft=True, careful=False, pull=None,
             request_id=None) -> dict:
        """Commit what is open, send the branch, and open the pull request. `head` and `tree` are what the person looked at; `pull` is
        the number of the open one that only gets new commits."""
        from ..engine.core import _text
        self.core._allow(p, "web")
        if p.device:
            raise refuse("only_here", "Pull requests are opened on the computer that Crewroom runs on.", 403)
        title = " ".join(_text(title or (pull and "More work on this"), "The title").split())
        text = str(text or "").strip()
        if len(title) > TITLE or len(text) > TEXT:
            raise refuse("too_long", f"The title may have {TITLE} characters and the text {TEXT}.")
        for name, said in (("title", title), ("text", text)):
            if kind := _secret(said):
                raise refuse("secret", f"The {name} holds something that looks like a {kind}. Nothing was sent.", 409, next=f"Take it out of the {name}, then send it.")
        if not request_id:
            raise refuse("invalid", "`request_id` is missing.")
        with self.locks.setdefault(self.core._room(p, ident)["cwd"], threading.Lock()):
            if self.core._seen(p, request_id):
                return self.core._once(p, request_id, dict)
            seen = self.preview(p, ident, base)
            if pull and (seen["pull"] or {}).get("number") != pull:
                raise refuse("changed", f"Pull request #{pull} is not open any more. Nothing was sent.", 409, next=AGAIN)
            if (seen["head"], seen["tree"]) != (head, tree) or not seen["pull"] and seen["base"] != base:
                raise refuse("changed", "The files changed since you looked. Nothing was sent.", 409, next=AGAIN)
            if seen["secrets"]:
                raise refuse("secret", f"{_places(seen['secrets'])}. Nothing was sent.", 409)
            if seen["careful"] and careful is not True:
                raise refuse("careful", f"Look at these files and tick that you did: {', '.join(c['name'] for c in seen['careful'][:10])}. Nothing was sent.", 409)
            return self._send(p, self.core._room(p, ident), seen, title, text, bool(draft), str(request_id))

    def _send(self, p, room: dict, seen: dict, title: str, text: str, draft: bool, request_id: str) -> dict:
        cwd, branch = room["cwd"], room["branch"]
        commit = self._commit(cwd, branch, seen["head"], seen["tree"], title)
        repo, _ = github.origin(cwd)          # once more, directly before it is used
        pushed = github.git(cwd, repo, "push", "--porcelain", "--no-follow-tags", "--recurse-submodules=no", "--no-signed", "origin",
                            f"{commit}:refs/heads/{branch}", timeout=300)
        if pushed.returncode:
            said = pushed.stdout + pushed.stderr
            if "[rejected]" in said:
                raise refuse("behind", "GitHub has commits on this branch that this copy does not have. Nothing was sent.", 409, next="Ask the crew to bring them in, and look at the result.")
            raise refuse("not_sent", f"The branch was not sent: {github.last_words(said)}", 502, next="The work is committed on the branch here. Repair the cause, then try again.")
        pull = seen["pull"]
        if not pull:
            pull = self._open(repo, room, seen["base"], title, text, draft)
        found = {"number": pull["number"], "url": pull["url"], "draft": pull["draft"], "new": not seen["pull"]}

        def action():
            row = self.keep(room["id"], url=found["url"], repo=repo.full, number=found["number"], branch=branch, base=seen["base"], head=commit, login=seen["login"])
            words = f"{'Draft' if found['draft'] else 'Pull request'} #{found['number']} was opened" if found["new"] else f"The new commits were sent to pull request #{found['number']}"
            self.core._message(room["id"], None, "crewroom", "notice", f"{words} on {repo.full}, as {seen['login']}: {found['url']}", ["human"])
            return {**found, "id": row, "head": commit}
        return self.core._once(p, request_id, action)

    def keep(self, room: str, *, url: str, **values) -> int:
        """The row of a pull request in this conversation. The caller holds the transaction."""
        now, family = self.core.pull_watch.clock(), self.core.family(room)
        values.update(state="open", pushed=now, watch=1, note=None, pause=None, next=now + SOON_S, updated=now)
        row = self.db.value(f"SELECT id FROM pulls WHERE url=? AND room IN ({','.join('?' * len(family))})", url, *family)
        if row:
            self.db.update("pulls", row, **values)
        else:
            row = self.db.insert("pulls", room=room, url=url, **values, created=now)
        self.core._event("room", room, None, {"room": room, "state": "pull"})
        return row

    @staticmethod
    def _commit(cwd: str, branch: str, head: str, tree: str, title: str) -> str:
        """A commit of exactly the tree that was shown. Whatever a program writes meanwhile stays out of it."""
        if projects.git(cwd, "rev-parse", f"{head}^{{tree}}").stdout.strip() == tree:
            return head
        sign = ["-S"] if projects.git(cwd, "config", "--bool", "commit.gpgsign").stdout.strip() == "true" else []
        made = projects.git(cwd, "commit-tree", *sign, tree, "-p", head, "-m", title, timeout=120)
        commit = made.stdout.strip()
        if made.returncode or projects.git(cwd, "update-ref", f"refs/heads/{branch}", commit, head).returncode:
            raise refuse("not_saved", f"The changes could not be committed: {github.last_words(made.stderr)} Nothing was sent.", 409)
        projects.git(cwd, "reset", "-q", timeout=120)       # the index follows; no file is touched
        return commit

    def _open(self, repo, room: dict, base: str, title: str, text: str, draft: bool) -> dict:
        said = ""
        try:
            said = github.run("pr", "create", "-R", repo.full, "--head", room["branch"], "--base", base, f"--title={title}", "--body-file", "-",
                              *(["--draft"] if draft else []), data=text, timeout=60)
        except github.Trouble as error:
            why = error
        else:
            why = None
        for line in said.split():
            found = github.link(line)
            if found and found[0].full.lower() == repo.full.lower() and found[1] == "pull":
                return {"number": found[2], "url": line, "draft": draft}
        try:                                                 # it may have been opened although the answer was lost
            there = self._open_pull(repo, room["branch"])
            if there:
                return {"number": there["number"], "url": there["url"], "draft": bool(there["isDraft"])}
            if why and why.kind == "failed":                 # GitHub answered, and it is not there
                raise refuse("not_opened", f"The branch was sent, and the pull request was not opened. {why.message}", 502, next="Repair the cause, then try again: what was sent is not sent twice.")
        except github.Trouble:
            pass
        with self.db.tx():
            self.core._message(room["id"], None, "crewroom", "notice", f"{UNCLEAR} It is the branch {room['branch']} on {repo.full}.", ["human"])
        raise refuse("unclear", UNCLEAR, 502)


@contextmanager
def told():
    """What went wrong with gh, as an answer for the person."""
    try:
        yield
    except github.Trouble as error:
        raise refuse(f"gh_{error.kind}", error.message, {"offline": 503, "not_found": 404}.get(error.kind, 409), next=error.next or None) from None


def _tree(cwd: str) -> dict:
    from ..engine.core import tree
    return tree(cwd)


def _secret(text: str) -> str | None:
    """What kind of key this text seems to hold, or None."""
    clean = redact(text)
    if clean == text:
        return None
    for old, new in zip(text.splitlines(), clean.splitlines()):
        found = re.search(r"\[([\w ]+) removed\]", new) if old != new else None
        if found:
            return found[1]
    return "secret"


def _places(found: list[dict]) -> str:
    said = [f"{f['file']} holds something that looks like a {f['kind']}" + (f", in the commit {f['commit']}" if f["commit"] else "") for f in found[:5]]
    return "; ".join(said) + (f"; and {len(found) - 5} more" if len(found) > 5 else "")


def _sections(patch: str) -> list[tuple[str, str, str]]:
    """(name, the patch, the lines it adds) of each file. Inside a file every line of git begins with a sign, so a file cannot
    pretend that another one begins."""
    out = []
    for part in re.split(r"^(?=diff --git )", patch, flags=re.M):
        if not part.startswith("diff --git "):
            continue
        header, cut, rest = part.partition("\n@@ ")
        name = next((x[4:] for x in reversed(header.splitlines()) if x.startswith(("+++ ", "--- ")) and x[4:] != "/dev/null"), None)
        name = _name(name) if name else _name(header.splitlines()[0].rpartition(" b/")[2], bare=True)
        out.append((name, part, "\n".join(x[1:] for x in rest.splitlines() if x.startswith("+")) if cut else ""))
    return out


def _name(name: str, bare: bool = False) -> str:
    """A path as git writes it in a patch: with a/ or b/, and quoted when it is unusual."""
    name = name.rstrip("\t")
    if name.startswith('"') or bare and name.endswith('"'):
        name = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), name.strip('"')).replace('\\"', '"').replace("\\\\", "\\")
        name = name.encode("latin-1", "replace").decode("utf-8", "replace")
    return name if bare else name[2:]


# ---- the page ---------------------------------------------------------------------------------------------------

@route("GET", "/api/rooms/([^/]+)/pull", "web", here=True)
def _preview(call, ident):
    return call.core.pulls.preview(call.p, ident, call.args.get("base") or None)


@route("POST", "/api/rooms/([^/]+)/pull", "web", here=True)
def _send(call, ident):
    return call.core.pulls.send(call.p, ident, **{k: call.args.get(k) for k in ("head", "tree", "title", "text", "base", "draft", "careful", "pull", "request_id")})


@route("POST", "/api/rooms/([^/]+)/pull/write", "web", here=True)
def _write(call, ident):
    return call.core.pulls.write(call.p, ident, call.args.get("request_id"))


@route("GET", "/api/rooms/([^/]+)/pull/text", "web", here=True)
def _text_of(call, ident):
    return call.core.pulls.written(call.p, ident)
