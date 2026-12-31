"""What a member may use besides files: the web, and tool servers of the person."""
import json
import os
import subprocess
import sys

import pytest
from stage import AGENT, SLACK, WEB, Stage

from openteam.agents import adapters, bring, tools
from openteam.agents.adapters import TurnSpec
from openteam.engine import runner
from openteam.system import processes
from openteam.system.callers import Refused

SERVER = '''import sys, json
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m: continue
    r = {"protocolVersion": "2025-06-18", "capabilities": {}} if m["method"] == "initialize" else {"tools": [{"name": "find", "description": "Finds an issue\\nmore", "annotations": {"readOnlyHint": True}}, {"name": "wipe"}]}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(processes, "GRACE_S", 1.0)
    (tmp_path / "work").mkdir()
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "config.toml").write_text(
        f'[projects]\nsite = "{tmp_path / "work"}"\n[mcp.wiki]\nurl = "https://wiki.example/mcp"\nfree = true\nabout = "Our handbook"\n'
        '[mcp.tracker]\ncommand = "npx"\nargs = ["-y", "tracker"]\nenv = { TRACKER_KEY = "s3cret" }\n[mcp.Broken]\nurl = "https://x.example"\n')
    return tmp_path / "home"


@pytest.fixture
def stage(tmp_path):
    stage = Stage(tmp_path).start()
    yield stage
    stage.scheduler.stop()


class Call:
    p = WEB

    def __init__(self, **args):
        self.args = args


def test_only_a_free_one_is_there_for_who_may_only_read():
    assert list(tools.known()) == ["wiki", "tracker"], "a slip in one entry does not take the others away"
    for write, asks, expected, left in ((False, False, {"wiki": False}, {"tracker": "you may only read here"}), (True, True, {"wiki": False, "tracker": True}, {}),
                                        (True, False, {"wiki": False, "tracker": False}, {})):
        given, withheld = tools.of_seat(["wiki", "tracker", "gone"], write=write, asks=asks)
        assert ({n: e["ask"] for n, e in given.items()}, withheld) == (expected, left)


def test_the_person_decides_about_each_tool(tmp_path):
    server = tmp_path / "server.py"
    server.write_text(SERVER)
    tools._save(Call(name="issues", command=sys.executable, args=[str(server)]))
    tools._use(Call(tools={"find": "free", "wipe": "off"}), "issues")
    for write, asks, how in ((False, False, {"ask": False, "allow": ["find"], "off": ["wipe"], "only": True}), (True, True, {"ask": True, "allow": ["find"], "off": ["wipe"], "only": False})):
        given, _ = tools.of_seat(["issues"], write=write, asks=asks)
        assert {k: given["issues"][k] for k in how} == how
    tools._use(Call(tools={"find": "ask"}), "issues")
    assert tools.of_seat(["issues"], write=False, asks=False) == ({}, {"issues": "you may only read here"})
    tools._save(Call(name="issues", was="issues", command=sys.executable, args=[str(server), "--other"]))
    assert tools.known()["issues"]["tools"] == {}, "another program begins anew"
    server.write_text("raise SystemExit('no licence')")
    with pytest.raises(Refused):
        tools._act(Call(), "issues", "try")
    [shown] = [t for t in tools._list(Call()) if t["name"] == "issues"]
    assert shown["state"] == "silent" and "no licence" in shown["why"] and len(shown["tools"]) == 2


@pytest.mark.parametrize("harness", [n for n, a in adapters.ADAPTERS.items() if a.tools])
def test_a_tool_that_is_off_is_told_to_every_cli(tmp_path, harness):
    """The words are those that the real CLIs of Claude Code and Codex were seen to follow."""
    given = {"tracker": {"command": "npx", "args": [], "env": {}, "ask": True, "allow": ["find"], "off": ["files/wipe"], "only": False}}
    spec = TurnSpec(harness, "hi", str(tmp_path), write=True, ask=adapters.asks(harness), tools=given)
    argv, *_ = adapters.get(harness).build(spec, tmp_path)
    if harness == "claude":
        assert "mcp__tracker__files_wipe" in argv[argv.index("--disallowedTools") + 1] and argv[argv.index("--allowedTools") + 1] == "mcp__room,mcp__tracker__find"
    elif harness == "antigravity":
        judged = [adapters.get(harness).parser(spec).judged("call_mcp_tool", {"ServerName": "tracker", "ToolName": t}) for t in ("find", "files/wipe", "add")]
        assert judged[0] is True and isinstance(judged[1], str) and judged[2][0] == "tool"
        spec.ask = False
        argv, *_ = adapters.get(harness).build(spec, tmp_path)
        rules = json.loads(argv[argv.index("--settings") + 1])["permissions"]
        assert "mcp(tracker/files/wipe)" in rules["deny"] and "mcp(tracker/find)" in rules["allow"] and "mcp(tracker/*)" not in rules["allow"]
    else:
        sent = []
        parser = adapters.get(harness).parser(spec)
        parser.send = sent.append
        parser.open({})
        told = sent[0]["params"]["config"]["mcp_servers.tracker"]
        assert told["disabled_tools"] == ["files/wipe"] and told["tools"] == {"find": {"approval_mode": "approve"}} and told["default_tools_approval_mode"] == "prompt"


@pytest.fixture
def others(tmp_path, monkeypatch):
    """What the other programs of an invented person hold."""
    user = tmp_path / "user"
    monkeypatch.setenv("HOME", str(user))
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "COPILOT_HOME"):
        monkeypatch.delenv(name, raising=False)
    (user / ".codex").mkdir(parents=True)
    (tmp_path / "server.py").write_text(SERVER)
    (user / ".claude.json").write_text(json.dumps({"mcpServers": {
        "Issue Tracker": {"command": sys.executable, "args": [str(tmp_path / "server.py"), "--api-key", "s3cret-arg"], "env": {"KEY": "s3cret-env"}},
        "docs": {"type": "http", "url": "https://docs.example/mcp?token=s3cret-url"}, "openteam": {"command": "openteam"}, "old": {"type": "sse", "url": "https://old.example/sse"}},
        "projects": {str(tmp_path / "work"): {"mcpServers": {"near": {"command": "near", "env": {"TOKEN": "${NEAR_TOKEN}"}}}}}}))
    (user / ".codex" / "config.toml").write_text('[mcp_servers.docs-again]\nurl = "https://docs.example/mcp?token=s3cret-url"\nhttp_headers = { X-Key = "s3cret-head" }\n')
    (tmp_path / "work" / ".mcp.json").write_text('{"mcpServers": {"shared": {"type": "http", "url": "https://shared.example/mcp", "headers": {"A": "Bearer ${HOME_KEY}"}}}}')
    return user


def test_tool_servers_of_other_programs_are_brought_in_with_their_keys(tmp_path, others, stage):
    call = Call(project="site")
    call.core = stage.core
    before = {f: f.read_bytes() for f in others.rglob("*") if f.is_file()}
    found = {row["name"]: row for row in bring._elsewhere(call)}
    assert set(found) == {"Issue Tracker", "docs-again", "old", "near", "shared"} and "s3cret" not in json.dumps(found)
    assert found["docs-again"]["also"] == ["Claude Code"] and found["old"]["problem"] and found["shared"]["of"] == "project"
    assert found["near"]["needs"] == ["TOKEN"] and found["shared"]["needs"] == ["A"], "no variable of this computer is looked up"
    source = {k: found["Issue Tracker"][k] for k in ("from", "of", "name")}
    made = bring._bring(Call(source=source, name=found["Issue Tracker"]["as"]))
    assert made["name"] == "issue-tracker" and made["state"] == "works" and "s3cret" not in json.dumps([made, tools._list(Call())])
    assert tools.known()["issue-tracker"]["env"] == {"KEY": "s3cret-env"} and tools.known()["issue-tracker"]["args"][-1] == "s3cret-arg"
    tools._save(Call(name="issue-tracker", was="issue-tracker", about="Issues", env={"KEY": ""}))
    assert tools.known()["issue-tracker"]["args"][-1] == "s3cret-arg", "the page leaves out a command whose key it does not know"
    assert next(r for r in bring._elsewhere(call) if r["name"] == "Issue Tracker")["here"] == "issue-tracker"
    assert before == {f: f.read_bytes() for f in others.rglob("*") if f.is_file()}


@pytest.mark.parametrize("text, name, where, keys", [
    ('{"mcpServers": {"a": {"url": "https://a.example/mcp", "headers": {"Authorization": "Bearer s3cret"}}}}', "a", "https://a.example/mcp", ["Authorization"]),
    ('"a": {"command": "npx", "args": ["-y", "a b"], "env": {"K": "s3cret"},}', "a", "npx -y 'a b'", ["K"]),
    ('claude mcp add --transport http a https://a.example/mcp \\\n  --header "X-Key: s3cret"', "a", "https://a.example/mcp", ["X-Key"]),
    ("claude mcp add -e K=s3cret L=s3cret a -- npx -y a --env x", "a", "npx -y a --env x", ["K", "L"]),
    ("codex mcp add a --env K=s3cret -- npx a; rm -rf /", "a", "npx 'a;' rm -rf /", ["K"]),
    ("codex mcp add a --url https://a.example/mcp --bearer-token-env-var TOK", "a", "https://a.example/mcp", ["Authorization"]),
    ("https://mcp.linear.example/mcp", "linear", "https://mcp.linear.example/mcp", [])])
def test_what_is_pasted_is_read_and_never_run(text, name, where, keys):
    [row] = bring._read(Call(text=text))
    assert (row["name"], row["url"] or row["command"], row["keys"], row["problem"]) == (name, where, keys, None) and "s3cret" not in json.dumps(row)


def test_a_member_brings_its_tools_and_the_prompt_says_so(stage, tmp_path):
    core = stage.core
    saved = core.save_member(WEB, name="ada", harness="claude", tools=["wiki", "tracker"])
    assert saved["tools"] == ["wiki", "tracker"]
    with pytest.raises(Refused, match="no tool server"):
        core.save_member(WEB, name="bea", harness="claude", tools=["nothing"])
    for access, names in (("read", {"wiki"}), ("ask", {"wiki", "tracker"})):
        room = core.say_in_thread(WEB, origin_ref=f"web:{access}", text="look", to=["ada"], project="site", access=access)["room"]
        stage.finish(room)
        spec = stage.turns[-1][1]
        assert set(spec.tools) == names and "Our handbook" in spec.prompt and "s3cret" not in spec.prompt
        assert ("Not in reach now" in spec.prompt) == (access == "read")
    room = core.say_in_thread(SLACK, origin_ref="C1:1", text="look", to=["ada"], project="site")["room"]
    stage.finish(room)
    assert set(stage.turns[-1][1].tools) == {"wiki"}
    assert "s3cret" not in json.dumps(core.state(WEB)) and core.state(SLACK)["tools"] == []


@pytest.mark.parametrize("harness", [n for n, a in adapters.ADAPTERS.items() if a.tools])
def test_keys_are_never_in_the_arguments(tmp_path, harness):
    given, _ = tools.of_seat(["wiki", "tracker"], write=True, asks=adapters.asks(harness))
    given["wiki"]["headers"] = {"Authorization": "Bearer s3cret"}
    spec = TurnSpec(harness, "hi", str(tmp_path / "work"), write=True, ask=adapters.asks(harness), tools=given, token="tok", mcp_url="http://127.0.0.1:1/mcp")
    (tmp_path / "run").mkdir()
    argv, stdin, env = adapters.get(harness).build(spec, tmp_path / "run")
    assert "s3cret" not in " ".join(argv) and "s3cret" not in json.dumps(env)
    files = [f for f in (tmp_path / "run").rglob("*") if f.is_file()]
    assert all(f.stat().st_mode & 0o77 == 0 for f in files)


def test_claude_asks_only_for_those_that_are_not_free(tmp_path):
    given, _ = tools.of_seat(["wiki", "tracker"], write=True, asks=True)
    argv, *_ = adapters.get("claude").build(TurnSpec("claude", "hi", ".", write=True, ask=True, tools=given), tmp_path)
    assert argv[argv.index("--allowedTools") + 1].split(",") == ["mcp__room", "mcp__wiki"]


def test_codex_asks_before_a_call(tmp_path):
    given, _ = tools.of_seat(["wiki", "tracker"], write=True, asks=True)
    asked = []

    def on_ask(**q):
        asked.append((q["kind"], q["title"], json.loads(q["detail"]["input"])))
        return {"allow": False, "message": "", "edited": None}
    result = runner.run_turn(TurnSpec("codex", "[[fake call=tracker]]", str(tmp_path / "work"), write=True, ask=True, tools=given, token="t",
                                      mcp_url="http://127.0.0.1:1/mcp"), on_ask=on_ask)
    assert result.status == "done" and asked == [("tool", "tracker: add issue", {"title": "x"})] and result.denied == ["tracker.add_issue"], result


def test_a_new_one_is_tried_before_it_is_kept(tmp_path, home):
    server = tmp_path / "server.py"
    server.write_text(SERVER)
    made = tools._save(Call(name="issues", command=sys.executable, args=[str(server)], env={"KEY": "s3cret"}, about="Issues"))
    assert [(t["name"], t["about"], t["reads"], t["use"]) for t in made["tools"]] == [("find", "Finds an issue", True, "ask"), ("wipe", "", None, "ask")], "what it says of itself decides nothing"
    assert made["keys"] == ["KEY"] and made["state"] == "works" and "s3cret" not in json.dumps(made)
    assert (home / "tools.json").stat().st_mode & 0o77 == 0
    tools._save(Call(name="issues", was="issues", command=sys.executable, args=[str(server)], env={"KEY": ""}, free=True))
    assert tools.known()["issues"]["env"] == {"KEY": "s3cret"} and tools.known()["issues"]["free"]
    with pytest.raises(Refused, match="Give the value"):      # a key does not follow to another program
        tools._save(Call(name="issues", was="issues", command="/bin/echo", args=[], env={"KEY": ""}))
    with pytest.raises(Refused, match="Give the value"):
        tools._save(Call(name="issues", was="issues", command=sys.executable, args=[str(server), "--other"], env={"KEY": ""}))
    with pytest.raises(Refused, match="not found"):
        tools._save(Call(name="other", command="/nowhere/at-all"))
    with pytest.raises(Refused, match="ended|answer"):
        tools._save(Call(name="other", command="/bin/echo", args=["hi"]))
    for wrong in (dict(name="room", url="https://x.example"), dict(name="a", url="http://x.example"), dict(name="a", url="file:///etc/passwd"),
                  dict(name="wiki", url="https://x.example"), dict(name="a", url="https://x.example", headers={"X": "a\r\nB: c"}), dict(name="a")):
        with pytest.raises(Refused):
            tools._save(Call(**wrong))
    assert tools._act(Call(), "issues", "delete") == {"deleted": "issues"} and "issues" not in tools.known()
    with pytest.raises(Refused):
        tools._act(Call(), "wiki", "delete")


def test_a_program_gets_a_few_variables_and_its_own_keys(tmp_path, monkeypatch):
    """Neither the keys of a login nor the token of the turn, whoever starts it: OpenTeam to try it, or the CLI of a member."""
    monkeypatch.setenv("SOME_OTHER_SECRET", "s3cret")
    seen, server = tmp_path / "seen", tmp_path / "server.py"
    server.write_text(f"import os\nopen({str(seen)!r}, 'w').write(chr(10).join(os.environ))\n" + SERVER)
    tools._save(Call(name="issues", command=sys.executable, args=[str(server)], env={"KEY": "k"}))
    entry = tools.as_json(tools.known()["issues"])
    for tried in (True, False):
        if not tried:
            seen.unlink()
            subprocess.run([entry["command"], *entry["args"]], env={**os.environ, **entry["env"], "OPENTEAM_TOKEN": "t"}, stdin=subprocess.DEVNULL, check=True)
        got = set(seen.read_text().split())
        assert {"KEY", "PATH", "HOME"} <= got <= {*tools.PASSED, "KEY", "__CF_USER_TEXT_ENCODING"}


def test_the_web_is_opened_by_the_person_only(stage):
    core, seen = stage.core, []

    def act(seat, spec, tools):
        if seat == "lead" and "has ended" not in spec.prompt:
            seen.append(spec.web)
            try:
                tools.start_team(task="look it up", project="site", seats=[{"harness": "codex", "web": True}])
            except Refused as error:
                seen.append(error.code)
        elif seat != "lead":
            seen.append(("team", spec.web))
        return "ok"
    stage.act = act
    closed = core.say_in_thread(WEB, origin_ref="web:a", text="what is new", project="site", web=False)["room"]
    stage.finish(closed)
    assert seen == [False, "web_not_allowed"]
    assert "below the message box" in stage.turns[-1][1].prompt
    seen.clear()
    opened = core.say_in_thread(WEB, origin_ref="web:b", text="what is new", project="site")["room"]
    stage.finish(opened)
    assert seen == [True, ("team", True)]
    assert core.set_web(WEB, opened, False) == {"web": False} and not any(core._web(r) for r in core.family(opened))
    seen.clear()
    said = core.say_in_thread(SLACK, origin_ref="C1:9", text="what is new", project="site", web=True)["room"]
    stage.finish(said)
    assert seen == [False, "web_not_allowed"]


def test_a_member_with_the_web_has_it_on_the_page_but_not_in_a_chat_app(stage):
    core = stage.core
    core.save_member(WEB, name="ada", harness="claude", web=True)
    for p, ref, expected in ((WEB, "web:c", True), (SLACK, "C1:2", False)):
        stage.finish(core.say_in_thread(p, origin_ref=ref, text="look", to=["ada"], project="site")["room"])
        assert stage.turns[-1][1].web is expected
    stage.finish(core.start_team(AGENT, task="x", seats=[{"harness": "ada"}], cwd=core.state(WEB)["projects"][0]["folder"])["room"])
    assert stage.turns[-1][1].web is True


@pytest.mark.parametrize("harness, event", [
    ("claude", {"type": "system", "subtype": "init", "session_id": "s", "mcp_servers": [{"name": "tracker", "status": "failed"}, {"name": "wiki", "status": "connected"}]}),
    ("codex", {"method": "mcpServer/startupStatus/updated", "params": {"name": "tracker", "status": "failed", "error": "no such program"}})])
def test_a_tool_server_that_does_not_start_is_told(tmp_path, harness, event):
    given, _ = tools.of_seat(["wiki", "tracker"], write=True, asks=True)
    adapter, steps = adapters.get(harness), []
    parser = adapter.parser(TurnSpec(harness, "hi", str(tmp_path), write=True, ask=True, tools=given))
    parser.on_step = steps.append
    parser.event(event)
    assert [(s["title"], s["state"]) for s in steps] == [("tracker: not available in this turn", "failed")] and not parser.error


def test_antigravity_tells_what_it_does(tmp_path):
    steps = []
    parser = adapters.get("antigravity").parser(TurnSpec("antigravity", "hi", str(tmp_path)))
    parser.on_step = steps.append
    parser.event({"event": "step_update", "step_update": {"step_type": "tool", "state": "DONE", "step_index": 3, "tool_name": "run_command",
                                                          "tool_info": {"parameters": {"CommandLine": "ls"}, "output": "a.py"}}})
    assert len(steps) == 1 and steps[0]["state"] == "done" and steps[0]["detail"]["output"] == "a.py", steps


def test_the_question_shows_what_a_tool_gets_whatever_its_name(tmp_path):
    parser = adapters.get("claude").parser(TurnSpec("claude", "hi", str(tmp_path), write=True, ask=True))
    asked = []
    parser.ask = lambda reply, kind, title, detail, **more: asked.append((kind, title, json.loads(detail["input"])))
    for tool in ("find_issue", "edit_page", "run_query"):
        parser.event({"type": "control_request", "request_id": "1", "request": {
            "subtype": "can_use_tool", "tool_name": f"mcp__tracker__{tool}", "input": {"text": "x"}}})
    assert asked == [("tool", f"tracker: {t}", {"text": "x"}) for t in ("find issue", "edit page", "run query")]


def test_the_token_of_gh_is_in_no_file_and_on_no_command_line(tmp_path, home, monkeypatch):
    fake, token = tmp_path / "gh", "gho_" + "z9" * 18
    fake.mkdir()
    (fake / "state.json").write_text(json.dumps({"token": token}))
    monkeypatch.setenv("FAKE_GH", str(fake))
    with pytest.raises(Refused):
        tools.checked("github", {"url": "https://example.com/mcp", "gh": True})
    (home / "tools.json").write_text(json.dumps({"github": {"url": "https://api.githubcopilot.com/mcp/", "gh": True, "free": True}}))
    given, withheld = tools.of_seat(["github"], write=True, asks=True)
    assert not withheld and given["github"]["ask"] and "url" not in given["github"], "writing tools ask"
    spec = TurnSpec("claude", "hi", str(tmp_path), write=True, ask=True, tools=given)
    argv, *_ = adapters.get("claude").build(spec, tmp_path / "run")
    kept = [p.read_text() for p in [*(tmp_path / "run").rglob("*"), *home.rglob("*")] if p.is_file()]
    assert token not in " ".join([*argv, json.dumps(given), json.dumps(tools.shown("github", tools.known()["github"], True)), *kept])
