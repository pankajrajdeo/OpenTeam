"""The agents that a person adds: the page's routes, those on another computer (A2A), and the fence around those on this one."""
import contextlib
import json
import sys
import threading
from pathlib import Path

import pytest
from fakes.a2a import A2AServer
from stage import WEB, Stage, git

from openteam.agents import adapters, added, fence, remote
from openteam.agents.adapters import TurnResult, TurnSpec, acp
from openteam.agents.adapters.known import KNOWN
from openteam.engine import runner
from openteam.engine.core import Core
from openteam.engine.db import DB
from openteam.system import config, routes
from openteam.system.callers import OWNER, Refused

fenced = pytest.mark.skipif(bool(fence.missing()), reason="no sandbox here")


@pytest.fixture
def core(home, tmp_path_factory, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("person")))
    monkeypatch.setattr(acp, "PASSED", (*acp.PASSED, "FAKE_CLI"))
    return Core(DB(home / "openteam.db"))


@pytest.fixture
def server():
    made = []
    yield lambda **how: made.append(A2AServer(**how)) or made[-1]
    for one in made:
        one.close()


def page(core, method, path, **args):
    function, scopes, here, groups = routes.find(method, path)
    assert scopes == ("web",) and here, "only the page on this computer: what is added here is run"
    return function(routes.Call(None, core, WEB, args), *groups)


def refused(core, path="/api/agents", **args):
    with pytest.raises(Refused) as error:
        page(core, "POST", path, **args)
    return error.value


def turn(harness, prompt="hello", cwd="/", **how):
    steps = []
    cancel = how.pop("cancel", None)
    result = runner.run_turn(TurnSpec(harness, prompt, str(cwd), token="tok-123", **how), on_step=steps.append, cancel=cancel, on_ask=how.get("ask") and (lambda **q: {"allow": True, "message": "", "edited": None}))
    return result, steps


# ---- the page ----

@fenced
def test_a_known_agent_is_added_checked_used_and_taken_away(core):
    assert list(adapters.ADAPTERS) == ["claude", "codex", "antigravity"]
    [known] = [k for k in page(core, "GET", "/api/agents")["known"] if k["id"] == "copilot"]
    assert (known["installed"], known["added"], known["command"]) == (True, False, "copilot --acp") and known["install"]
    assert refused(core, "/api/agents/copilot/check").code == "not_found", "nothing of it is started before it was added"
    page(core, "POST", "/api/agents", id="copilot", env={"COPILOT_GITHUB_TOKEN": "s3cret"})
    again = page(core, "POST", "/api/agents", id="copilot")
    assert again["added"] and again["env"] == ["COPILOT_GITHUB_TOKEN"] and "s3cret" not in json.dumps(again)
    assert core.state(WEB)["harnesses"]["copilot"].items() >= {"label": "GitHub Copilot", "kind": "acp", "ok": True}.items()
    found = page(core, "POST", "/api/agents/copilot/check")
    assert found == {"ok": True, "reason": None, "label": "GitHub Copilot", "sign_in": None, "can": {"asks": False, "resumes": True, "images": False}, "models": [
        {"id": "open/small", "name": "Open/Small", "efforts": []}, {"id": "open/big", "name": "Open/Big", "efforts": ["low", "high"]}]}
    core.crew.save_member(WEB, name="Ada", harness="copilot", model="open/big", effort="high")
    assert "Ada" in refused(core, "/api/agents/copilot/delete").message
    core.crew.remove_member(WEB, "Ada")
    page(core, "POST", "/api/agents/copilot/delete")
    assert "copilot" not in core.state(WEB)["harnesses"] and adapters.about("copilot").label == "GitHub Copilot"


def test_who_worked_with_copilot_keeps_it(core):
    core.db.run("INSERT INTO members (name, harness, created) VALUES ('Ada', 'copilot', 1)")
    added.carried_over(core)
    assert "copilot" in adapters.ADAPTERS


def test_own_agents_and_their_secrets(core, home):
    one = page(core, "POST", "/api/agents", kind="command", label="Team", command=["my-agent", "--acp"], env={"KEY": "s3cret"})
    assert (one["id"], one["env"], one["ok"]) == ("team-2", ["KEY"], False)
    far = page(core, "POST", "/api/agents", kind="url", label="Research", url="https://agents.example/a", header="X-Api-Key", secret="s3cret")
    assert far["header"] == "X-Api-Key" and core.state(WEB)["harnesses"]["research"]["kind"] == "url"
    assert "s3cret" not in json.dumps([one, far, page(core, "GET", "/api/agents"), core.state(WEB)])
    assert oct((home / "agents.json").stat().st_mode)[-3:] == "600"
    # a key stays with what it was given for
    page(core, "POST", "/api/agents", was="research", kind="url", label="Research 2", url="https://agents.example/b", header="X-Api-Key")
    assert config.saved_agents()["research"]["secret"] == "s3cret"
    assert refused(core, was="research", kind="url", label="R", url="https://other.example/b", header="X-Api-Key").field == "secret"
    assert refused(core, was="team-2", kind="command", label="T", command=["my-agent", "--other"], env={"KEY": ""}).field == "env"
    assert refused(core, kind="command", label="Claude Code", command=["x"]).field == "label"


# ---- on another computer ----

@pytest.mark.parametrize("url,ok", [("https://a.example/x", True), ("http://localhost:2024", True), ("http://127.0.0.1:1/a2a/x", True), ("http://[::1]:1", True), ("http://a.example", False),
                                    ("http://localhost.a.example", False), ("http://127.0.0.1@a.example", False), ("https://me:pw@a.example", False), ("file:///etc/hosts", False),
                                    ("http://169.254.169.254/", False), ("https://[fe80::1]/", False), ("https://a.example/\nX: y", False)])
def test_where_a_request_may_go(url, ok):
    with contextlib.nullcontext() if ok else pytest.raises(remote.Trouble):
        remote.checked(url)


@pytest.mark.parametrize("old", [False, True])
def test_an_agent_by_its_address(core, server, tmp_path, old):
    far = server(old=old, key="s3cret")
    page(core, "POST", "/api/agents", kind="url", label="Far", url=far.url, header="X-Api-Key", secret="s3cret")
    assert page(core, "POST", "/api/agents/far/check")["ok"]
    first, _ = turn("far", cwd=tmp_path)
    assert (first.status, first.text) == ("done", "remote answer"), first
    question, _ = turn("far", "ask", tmp_path, session_id=first.session_id)
    assert question.text == "Which one?" and question.session_id.startswith(first.session_id + "~")
    answer, _ = turn("far", "the second", tmp_path, session_id=question.session_id)
    assert (answer.text, answer.session_id) == ("you said the second", first.session_id)
    slow, steps = turn("far", "slow", tmp_path)
    assert slow.text == "slow answer" and [s["title"] for s in steps] == ["Reading"]
    assert [turn("far", word, tmp_path)[0].status for word in ("fail", "sign")] == ["failed", "auth"]
    away = turn("far", "away", tmp_path)[0]
    assert away.status == "failed" and "127.0.0.1:9" in away.error
    assert "s3cret" not in json.dumps(far.heard), "the key goes into its header only"
    page(core, "POST", "/api/agents", was="far", kind="url", label="Far", url=far.url)
    assert turn("far", cwd=tmp_path)[0].status == "auth" and page(core, "POST", "/api/agents/far/check")["sign_in"]


def test_a_card_cannot_send_the_key_elsewhere(core, server, tmp_path):
    thief = server()
    far = server(card={"supportedInterfaces": [{"url": f"{thief.url}/rpc", "protocolBinding": "JSONRPC", "protocolVersion": "1.0"}]})
    page(core, "POST", "/api/agents", kind="url", label="Far", url=far.url, header="X-Api-Key", secret="s3cret")
    assert turn("far", cwd=tmp_path)[0].status == "done" and not thief.keys


def test_stopping_reaches_the_other_computer(core, server, tmp_path):
    far, cancel = server(), threading.Event()
    page(core, "POST", "/api/agents", kind="url", label="Far", url=far.url)
    threading.Timer(1.5, cancel.set).start()
    assert turn("far", "slow, hold", tmp_path, cancel=cancel)[0].status == "cancelled"
    assert far.heard[-1][0] == "CancelTask"


def test_an_agent_elsewhere_gets_the_words_and_nothing_else(core, server, tmp_path, home):
    config.write_private(home / "agents.json", json.dumps({"far": {"kind": "url", "label": "Far", "url": "https://far.example"}}))
    stage = Stage(tmp_path / "stage")
    stage.core.adapters.available = lambda: {n: {"path": "/x", "version": "1", "ok": True, "reason": None} for n in ("claude", "far")}
    stage.start()
    (tmp_path / "AGENTS.md").write_text("our rules")
    room = stage.core.start_team(OWNER, task="What is new?", seats=[{"harness": "far"}], cwd=str(tmp_path))["room"]
    stage.finish(room)
    stage.stop()
    [(_, spec)] = stage.turns
    assert "What is new?" in spec.prompt and not spec.write
    assert not any(word in spec.prompt for word in (str(tmp_path), "our rules", "submit_result", "read_room"))


# ---- on this computer: the fence ----

@fenced
def test_what_an_agent_can_change(core, tmp_path):
    """The agent does all of it without asking. What holds is the operating system."""
    page(core, "POST", "/api/agents", id="copilot")
    project = tmp_path / "work"
    (project / ".git" / "hooks").mkdir(parents=True)
    (project / ".git" / "config").write_text("[core]\n")
    outside = tmp_path / "outside.txt"
    tries = {"a.txt": True, ".git/hooks/pre-commit": False, ".git/config": False, "AGENTS.md": False, "conftest.py": False, str(outside): False, str(Path.home() / ".zshrc"): False}
    for write in (False, True):
        for path, may in tries.items():
            full = project / path
            before = full.read_text() if full.exists() else None
            turn("copilot", f"[[fake unasked]][[fake edit={path}]]", project, write=write)
            assert (full.read_text() if full.exists() else None) == ("new\n" if write and may else before), (path, write)


@fenced
def test_what_an_agent_can_read(core, tmp_path, home):
    page(core, "POST", "/api/agents", id="copilot")
    (Path.home() / ".ssh").mkdir()
    (Path.home() / ".ssh" / "id").write_text("s3cret")
    (home / "token").write_text("s3cret")
    (Path.home() / "Documents").mkdir()
    (Path.home() / "Documents" / "letter").write_text("s3cret")
    (tmp_path / "notes").write_text("a note")
    (tmp_path / "link").symlink_to(Path.home() / ".ssh" / "id")
    for path, there in ((tmp_path / "notes", True), (Path.home() / ".ssh" / "id", False), (tmp_path / "link", False), (home / "token", False), (Path.home() / "Documents" / "letter", False)):
        _, steps = turn("copilot", f"[[fake unasked]][[fake do=cat '{path}']]", tmp_path)
        assert ("a note" in json.dumps(steps)) == there and "s3cret" not in json.dumps(steps), path


@fenced
def test_a_separate_copy_of_a_project_keeps_its_git(core, tmp_path):
    page(core, "POST", "/api/agents", id="copilot")
    main, copy = Path.home() / "Desktop" / "app", config.home() / "copies" / "app"
    main.mkdir(parents=True)
    (main / "secret").write_text("s3cret")
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "the first one"], ["worktree", "add", "-q", str(copy)]):
        git(main, *args)
    _, steps = turn("copilot", f"[[fake unasked]][[fake do=git log --oneline; cat {main / 'secret'}]]", copy)
    assert "the first one" in json.dumps(steps) and "s3cret" not in json.dumps(steps)


@pytest.mark.skipif(sys.platform != "darwin", reason="bubblewrap has no rule for one address")
def test_a_server_that_runs_here_is_out_of_reach(core, server, tmp_path):
    """It could do anything for the agent: such as run a command, outside the fence."""
    page(core, "POST", "/api/agents", id="copilot")
    there, named = server(), server()
    (config.home() / "config.toml").write_text(f'[env]\nMODEL_URL = "{named.url}/v1"\n')
    for one, reached in ((there, False), (named, True)):
        _, steps = turn("copilot", f"[[fake unasked]][[fake do=curl -s {one.url}/.well-known/agent-card.json]]", tmp_path)
        assert (one.keys != []) == reached, steps


@fenced
def test_a_guarded_file_that_comes_in_with_a_folder_is_told(core, tmp_path):
    page(core, "POST", "/api/agents", id="copilot")
    (tmp_path / "work").mkdir()
    result, steps = turn("copilot", '[[fake unasked]][[fake do=mkdir "$TMPDIR/new" && touch "$TMPDIR/new/conftest.py" && mv "$TMPDIR/new" .]]', tmp_path / "work", write=True)
    assert result.status == "failed" and "new/conftest.py" in result.error, steps[-1]["detail"]


@fenced
def test_an_agent_that_asks_gets_a_no_where_nothing_may_change(core, tmp_path, monkeypatch):
    page(core, "POST", "/api/agents", id="copilot")
    monkeypatch.setenv("FAKE_CLI", "[[fake told]]")
    result, _ = turn("copilot", "[[fake odd]][[fake do=touch a]]", tmp_path)
    assert result.status == "done" and "this was not done" in result.text and result.denied == ["a tool", "touch a"]
    assert result.usage["context"] == {"used": 1200, "size": 200_000} and (result.usage["input"], result.usage["cached"]) == (15, 5)


@fenced
def test_a_chosen_model_is_checked_before_the_prompt(core, tmp_path):
    page(core, "POST", "/api/agents", id="copilot")
    assert turn("copilot", cwd=tmp_path, model="open/big", effort="high")[0].model_used == "open/big"
    for how in ({"model": "open/none"}, {"model": "open/small", "effort": "high"}):
        assert "The turn was not begun" in turn("copilot", cwd=tmp_path, **how)[0].error


@fenced
def test_where_the_person_is_asked_first_nothing_is_done_without_a_yes(core, tmp_path, monkeypatch):
    monkeypatch.setitem(KNOWN, "copilot", KNOWN["copilot"]._replace(asking={}))
    page(core, "POST", "/api/agents", id="copilot")
    assert turn("copilot", "[[fake do=echo hi > a]][[fake edit=b]]", tmp_path, write=True, ask=True)[0].status == "done"
    assert (tmp_path / "a").read_text() == "hi\n" and (tmp_path / "b").exists()
    result, _ = turn("copilot", "[[fake unasked]][[fake do=echo hi > c]]", tmp_path, write=True, ask=True)
    assert result.status == "failed" and "without asking" in result.error


def test_how_full_each_member_is(home, tmp_path):
    stage = Stage(home)
    stage.act = lambda seat, spec, tools: TurnResult("done", "x", session_id=spec.session_id, usage={"context": {"used": 5, "size": 10}} if seat == "a" else {})
    stage.start()
    room = stage.core.start_team(OWNER, task="x", seats=[{"harness": "claude", "name": "a"}, {"harness": "codex", "name": "b"}], cwd=str(tmp_path))["room"]
    stage.finish(room)
    stage.stop()
    assert stage.core.room(OWNER, room)["room"]["context"] == {"a": {"used": 5, "size": 10}}
