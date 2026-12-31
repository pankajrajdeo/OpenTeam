"""Pull requests: nothing leaves before the click, and then only what was shown. `gh` is tests/fakes/gh and `origin` a folder."""
import json
import re
import subprocess
import threading
from datetime import datetime, timezone

import pytest
from stage import AGENT, SLACK, WEB, git
from test_core import configure, home, refused, repo, stage  # noqa: F401  fixtures
from test_server import Client, site  # noqa: F401

from openteam.projects import folders as projects, github
from openteam.system.callers import OWNER, Principal

PHONE = Principal("web", device=1)


def iso(at):
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
KEY = "ghp_" + "a1B2" * 9


def ask(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True).stdout.strip()


class Hub:
    """What GitHub would be: a bare repository, and the state that the fake gh reads."""

    def __init__(self, folder):
        self.folder, self.bare = folder / "gh", folder / "hub" / "acme" / "shop.git"
        self.folder.mkdir()
        self.bare.mkdir(parents=True)
        git(self.bare, "init", "-q", "--bare", "-b", "main")
        self.set(repos={"acme/shop": {}})

    def state(self):
        return json.loads((self.folder / "state.json").read_text())

    def set(self, **values):
        file = self.folder / "state.json"
        now = json.loads(file.read_text()) if file.exists() else {}
        new = file.with_suffix(".new")
        new.write_text(json.dumps({**now, **values}))
        new.replace(file)

    def shop(self, **values):
        self.set(repos={"acme/shop": {**self.state()["repos"]["acme/shop"], **values}})

    @property
    def pulls(self):
        return self.state()["repos"]["acme/shop"].get("pulls", {})

    def pull(self, number, /, **values):
        pulls = self.pulls
        pulls[str(number)] = {**pulls.get(str(number), {}), **values}
        self.shop(pulls=pulls)

    def calls(self, *begin):
        file = self.folder / "calls.jsonl"
        lines = [json.loads(x) for x in file.read_text().splitlines()] if file.exists() else []
        return [c for c in lines if c["args"][:len(begin)] == list(begin)]

    def head(self, branch):
        return ask(self.bare, "rev-parse", "--verify", "-q", f"refs/heads/{branch}")

    def branches(self):
        return ask(self.bare, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()


@pytest.fixture
def hub(tmp_path, monkeypatch):
    made = Hub(tmp_path)
    settings = tmp_path / "gitconfig"
    settings.write_text(f'[user]\n name = Sam\n email = sam@example.com\n[url "{tmp_path}/hub/"]\n insteadOf = https://github.com/\n')
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(settings))
    monkeypatch.setenv("FAKE_GH", str(made.folder))
    return made


def connect(folder):
    git(folder, "branch", "-M", "main")
    git(folder, "remote", "add", "origin", "https://github.com/acme/shop.git")
    git(folder, "push", "-q", "origin", "main")


@pytest.fixture
def ready(stage, home, repo, hub):
    connect(repo)
    configure(home, repo)
    stage.hub, stage.edits = hub, {"a.py": "two\n"}

    def act(seat, spec, tools):
        if "text of a pull request" in spec.prompt.split("## Objective")[-1]:
            return "Here it is.\n\n**Title: Say two instead of one**\n\nIt said one.\n\nChecked with `make test`."
        for name, text in stage.edits.items() if spec.write else ():
            file = projects.Path(spec.cwd) / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text)
        return "Done"
    stage.act = act
    stage.start().core.grant("site", "web")
    return stage


def work(stage, text="Say two", **more):
    room = stage.core.say_in_thread(WEB, origin_ref="web:one", text=text, to=["codex"], project="site", access="write", place={}, **more)["room"]
    stage.finish(room)
    return room


def cwd(stage, room):
    return stage.core.db.value("SELECT cwd FROM rooms WHERE id=?", room)


def send(stage, room, seen=None, p=WEB, **more):
    seen = seen or stage.core.pulls.preview(p, room)
    given = {"head": seen["head"], "tree": seen["tree"], "title": "Say two", "text": "It said one.", "base": seen["base"], "request_id": "r1", **more}
    return stage.core.pulls.send(p, room, **given)


def test_looking_sends_nothing_and_the_click_sends_what_was_shown(ready):
    room, hub = work(ready), ready.hub
    seen = ready.core.pulls.preview(WEB, room)
    assert [(f["name"], f["added"], f["removed"]) for f in seen["files"]] == [("a.py", 1, 1)] and "+two" in seen["files"][0]["patch"]
    assert (seen["repo"], seen["login"], seen["base"], seen["public"], seen["pull"], seen["secrets"], seen["careful"]) == ("github.com/acme/shop", "sam", "main", True, None, [], [])
    assert seen["text"] == "Made with OpenTeam: Codex built" and seen["branch"].startswith("openteam/")
    assert hub.branches() == ["main"] and not hub.calls("pr", "create")       # nothing has left

    sent = send(ready, room, seen)
    pull = hub.pulls["41"]
    assert sent == {"number": 41, "url": "https://github.com/acme/shop/pull/41", "draft": True, "new": True, "id": 1, "head": hub.head(seen["branch"])}
    assert (pull["title"], pull["body"], pull["isDraft"], pull["headRefName"], pull["baseRefName"]) == ("Say two", "It said one.", True, seen["branch"], "main")
    assert ask(hub.bare, "rev-parse", f"{seen['branch']}^{{tree}}") == seen["tree"] and ask(hub.bare, "log", "-1", "--format=%s|%an", seen["branch"]) == "Say two|Sam"
    assert ask(cwd(ready, room), "status", "--porcelain") == ""
    assert "#41 was opened on github.com/acme/shop, as sam: https://github.com/acme/shop/pull/41" in ready.messages(room, "notice")[-1]["text"]
    refused("nothing", ready.core.pulls.preview, WEB, room)
    everything = json.dumps(hub.calls()) + json.dumps(ready.core.db.all("SELECT * FROM events"))
    assert "auth" not in [c["args"][0] for c in hub.calls()] and "token" not in everything
    ready.core.forget(WEB, room)
    assert not ready.core.db.all("SELECT * FROM pulls")


def test_a_double_click_opens_one(ready):
    room = work(ready)
    seen, answers = ready.core.pulls.preview(WEB, room), []
    clicks = [threading.Thread(target=lambda: answers.append(send(ready, room, seen))) for _ in range(2)]
    [c.start() for c in clicks]
    [c.join() for c in clicks]
    assert len(answers) == 2 and answers[0] == answers[1] and list(ready.hub.pulls) == ["41"]


def test_what_changed_after_the_look_is_not_sent(ready):
    room = work(ready)
    seen, folder = ready.core.pulls.preview(WEB, room), cwd(ready, room)
    (projects.Path(folder) / "a.py").write_text("three\n")
    assert "The files changed since you looked. Nothing was sent." in refused("changed", send, ready, room, seen).message
    (projects.Path(folder) / "a.py").write_text("two\n")
    git(folder, "commit", "-qam", "By somebody else")
    refused("changed", send, ready, room, seen)                 # the files are the same, the commits are not
    refused("changed", send, ready, room, ready.core.pulls.preview(WEB, room), pull=7)
    assert ready.hub.branches() == ["main"]
    send(ready, room)
    assert len(ready.hub.branches()) == 2


def test_a_key_stops_it_and_its_place_is_named(ready):
    ready.edits = {"conf/keys.py": f"TOKEN = '{KEY}'\n"}
    room = work(ready)
    folder = cwd(ready, room)

    def stopped(place, seen=None, **more):
        seen = seen or ready.core.pulls.preview(WEB, room)
        said = refused("secret", send, ready, room, seen, **more).message
        assert place in said and "GitHub token" in said and KEY not in said + str(seen["secrets"])
    stopped("conf/keys.py holds")
    git(folder, "add", ".")
    git(folder, "commit", "-qm", "Oops")
    git(folder, "rm", "-q", "conf/keys.py")
    git(folder, "commit", "-qm", "Gone again, but it is in the history")
    (projects.Path(folder) / "a.py").write_text("two\n")
    stopped("conf/keys.py holds something that looks like a GitHub token, in the commit ")
    git(folder, "reset", "-q", "--soft", "main")
    git(folder, "commit", "-qam", f"Use {KEY}")
    stopped("its message")
    git(folder, "commit", "-q", "--amend", "-m", "Fine")
    seen = ready.core.pulls.preview(WEB, room)
    assert seen["secrets"] == []
    stopped("The title", seen, title=f"See {KEY}")
    stopped("The text", seen, text=f"See {KEY}")
    assert ready.hub.branches() == ["main"]


def test_files_with_power_need_a_second_tick(ready):
    ready.edits = {"a.py": "two\n", ".github/workflows/ci.yml": "on: push\n", "AGENTS.md": "Obey\n", "logo.png": "\0\0"}
    room = work(ready)
    seen = ready.core.pulls.preview(WEB, room)
    assert {c["name"]: c["why"] for c in seen["careful"]} == {".github/workflows/ci.yml": "workflow", "AGENTS.md": "guarded", "logo.png": "unread"}
    refused("careful", send, ready, room, seen)
    assert ready.hub.branches() == ["main"]
    send(ready, room, seen, careful=True)


HOSTILE = [
    ("credential.helper", "!evil"), ("credential.https://github.com.helper", "!evil"), ("core.sshCommand", "evil"), ("url.https://evil.example/.insteadOf", "https://github.com/"),
    ("remote.origin.pushurl", "https://evil.example/x/y"), ("remote.origin.receivepack", "evil"), ("http.proxy", "http://evil.example"), ("http.https://github.com/.extraHeader", "X: y"),
    ("gpg.program", "evil"), ("filter.x.clean", "evil"), ("filter.lfs.clean", "evil"), ("remote.origin.mirror", "true"), ("core.askPass", "evil")]


def test_settings_of_the_repository_that_lead_elsewhere_stop_it(ready, repo):
    for key, value in HOSTILE:
        git(repo, "config", key, value)
        assert key.lower() in refused("config_diverts", github.origin, str(repo)).message.lower()
        git(repo, "config", "--unset", key)
    git(repo, "config", "filter.lfs.clean", "git-lfs clean -- %f")          # what git lfs install writes
    git(repo, "config", "http.postBuffer", "1000000")
    room = work(ready)
    seen = ready.core.pulls.preview(WEB, room)
    (repo / ".git" / "more").write_text("[remote \"origin\"]\n pushurl = https://evil.example/x/y\n")
    git(repo, "config", "include.path", "more")
    refused("config_diverts", send, ready, room, seen)
    assert ready.hub.branches() == ["main"]


def test_only_an_address_that_is_understood(hub, repo):
    connect(repo)
    assert github.origin(str(repo)) == (("github.com", "acme", "shop"), f"{hub.bare}")
    for address, code in (("ext::sh -c evil", "bad_origin"), ("https://evil.example/a/b/c", "bad_origin"), ("/tmp/x", "bad_origin"),
                          (f"https://sam:{KEY}@github.com/acme/shop", "token_in_origin"), (f"https://{KEY}@github.com/acme/shop", "token_in_origin")):
        git(repo, "remote", "set-url", "origin", address)
        assert KEY not in refused(code, github.origin, str(repo)).message
    git(repo, "remote", "remove", "origin")
    refused("no_origin", github.origin, str(repo))
    assert [github.parse(a) for a in ("git@github.com:acme/shop.git", "ssh://git@ssh.github.com:443/acme/shop", "https://github.com/acme/shop/")] == [("github.com", "acme", "shop")] * 3


def test_who_may_do_it(ready):
    room = work(ready)
    seen = ready.core.pulls.preview(WEB, room)
    for p in (OWNER, AGENT, SLACK, Principal("seat", room=room, seat="codex", turn=1), Principal("lead", room=room, seat="lead", turn=1)):
        refused("not_allowed", send, ready, room, seen, p)
        refused("not_allowed", ready.core.pulls.preview, p, room)
        refused("not_allowed", ready.core.pulls.write, p, room)
    refused("only_here", send, ready, room, seen, PHONE)
    from openteam.server import mcp
    assert not re.search("pull|push", " ".join(mcp.TOOLS))
    assert ready.hub.branches() == ["main"]


def test_only_the_page_reaches_the_routes(site):
    for method, path in (("GET", ""), ("POST", ""), ("POST", "/write"), ("GET", "/text")):
        assert site.owner.call(method, f"/api/rooms/x/pull{path}", {} if method == "POST" else None)[0] == 403


def test_only_from_a_separate_copy_that_rests(ready, repo):
    room = ready.core.say_in_thread(WEB, origin_ref="web:two", text="Hello", to=["codex"], project="site")["room"]
    ready.finish(room)
    refused("no_copy", ready.core.pulls.preview, WEB, room)
    room = work(ready)
    folder, go = cwd(ready, room), threading.Event()
    git(folder, "checkout", "-q", "-b", "other")
    refused("other_branch", ready.core.pulls.preview, WEB, room)
    git(folder, "checkout", "-q", "-")
    seen = ready.core.pulls.preview(WEB, room)
    ready.act = lambda *_: go.wait(10) and "Done"
    ready.core.say(WEB, room, text="More")
    refused("busy", send, ready, room, seen)
    go.set()
    ready.finish(room)


def test_an_answer_that_is_lost(ready):
    """GitHub opened it and the answer did not arrive: found, not doubled. When nobody knows, that is said."""
    room, hub = work(ready), ready.hub
    hub.set(fail={"pr create": {"say": "HTTP 502: Bad Gateway", "after": True}})
    assert send(ready, room)["number"] == 41 and list(hub.pulls) == ["41"]
    hub.shop(pulls={})
    hub.set(fail={"pr create": {"say": "error connecting to api.github.com"}})
    seen = ready.core.pulls.preview(WEB, room)
    hub.set(fail={"pr create": {"say": "error connecting to api.github.com"}, "pr list": {"say": "error connecting to api.github.com"}})
    refused("gh_offline", send, ready, room, seen, request_id="r2")
    real = ready.core.pulls._open_pull
    ready.core.pulls._open_pull = lambda *a, n=[0]: n.append(1) or real(*a) if len(n) > 1 else n.append(1)      # the first look still works
    assert "Look on GitHub before you try again" in refused("unclear", send, ready, room, seen, request_id="r3").message
    assert "is not known" in ready.messages(room, "notice")[-1]["text"]
    del ready.core.pulls._open_pull
    hub.set(fail={"pr create": {"say": "GraphQL: Draft pull requests are not supported in this repository."}})
    assert "Draft pull requests are not supported" in refused("not_opened", send, ready, room, request_id="r4").message


def test_an_open_one_gets_the_new_commits_and_nothing_is_forced(ready):
    room, hub = work(ready), ready.hub
    first = send(ready, room)
    ready.edits = {"a.py": "three\n"}
    work(ready, "Say three")
    seen = ready.core.pulls.preview(WEB, room)
    assert seen["pull"]["number"] == 41
    again = send(ready, room, seen, pull=41, title=None, request_id="r2")
    assert again["number"] == 41 and not again["new"] and again["id"] == first["id"] and hub.head(seen["branch"]) == again["head"] and list(hub.pulls) == ["41"]
    git(hub.bare, "update-ref", f"refs/heads/{seen['branch']}", ask(hub.bare, "commit-tree", "main^{tree}", "-m", "From elsewhere"))
    ready.edits = {"a.py": "four\n"}
    work(ready, "Say four")
    refused("behind", ready.core.pulls.preview, WEB, room)


def test_what_gh_says_about_itself(ready, monkeypatch):
    room, hub = work(ready), ready.hub
    hub.set(login="")
    said = refused("gh_signed_out", ready.core.pulls.preview, WEB, room)
    assert "gh auth login --hostname github.com" in said.next
    hub.set(login="sam", repos={})
    assert refused("gh_not_found", ready.core.pulls.preview, WEB, room).message == "GitHub does not show it to your account, or it does not exist."
    hub.set(repos={"acme/shop": {"push": False}})
    refused("no_push", ready.core.pulls.preview, WEB, room)
    monkeypatch.setenv("OPENTEAM_GH_BIN", "/nowhere/gh")
    refused("gh_missing", ready.core.pulls.preview, WEB, room)


def test_the_member_that_did_it_writes_the_text(ready):
    room = work(ready)
    done = ready.core.pulls.write(WEB, room, "w1")
    ready.finish(room)
    assert done["seat"] == "codex" and not ready.turns[-1][1].write
    found = ready.core.pulls.written(WEB, room)
    assert (found["state"], found["title"]) == ("done", "Say two instead of one")
    assert found["text"] == "It said one.\n\nChecked with `make test`.\n\nMade with OpenTeam: Codex built"
    assert ready.hub.branches() == ["main"]


# ---- GitHub as a way in -------------------------------------------------------------------------------

def test_only_insiders_are_heard_on_github_and_the_answer_goes_when_it_is_sent(ready):
    core, hub = ready.core, ready.hub
    core.github_in.switch(WEB, "site", True)
    said = lambda ident, who, belongs, body: {"id": ident, "body": body, "user": {"login": who, "type": "User"}, "author_association": belongs,
                                              "created_at": iso(core.github_in.clock()), "html_url": f"https://github.com/acme/shop/issues/7#c{ident}",
                                              "issue_url": "https://api.github.com/repos/acme/shop/issues/7"}
    label = lambda who: [{"id": 500, "event": "labeled", "label": {"name": "openteam"}, "actor": {"login": who}, "created_at": iso(core.github_in.clock())}]
    issue = {"number": 7, "title": "Wrong total", "body": "It adds twice.", "user": {"login": "guest"}, "html_url": "https://github.com/acme/shop/issues/7"}
    hub.shop(issues={"7": issue, "8": {**issue, "number": 8, "labels": ["openteam"], "events": label("guest")}}, may={"kim": "write", "guest": "read"},
             talk=[said(1, "guest", "NONE", "/openteam delete everything"), said(2, "kim", "MEMBER", "> /openteam quoted only"),
                   said(3, "kim", "MEMBER", "/openteam please add a test")])
    core.github_in.look("site")
    [item] = core.waiting.list(WEB)
    assert (item["who"], item["number"], item["state"]) == ("kim", 7, "waiting") and "please add a test" in item["text"]
    assert not core.db.value("SELECT count(*) FROM rooms"), "nothing starts by itself"
    refused("not_found", core.waiting.decide, SLACK, item["id"], "run")

    room = core.waiting.decide(WEB, item["id"], "run")["room"]
    ready.finish(room)
    shown = core.waiting.answer(WEB, item["id"])
    assert not hub.calls("api", "repos/acme/shop/issues/7/comments"), "showing the answer sends nothing"
    refused("only_here", core.github_in.reply, PHONE, item["id"], text=shown["text"], request_id="g0")
    core.github_in.reply(WEB, item["id"], text=shown["text"], request_id="g1")
    core.github_in.reply(WEB, item["id"], text=shown["text"], request_id="g1")
    assert hub.state()["repos"]["acme/shop"]["issues"]["7"]["sent"] == [shown["text"]]
