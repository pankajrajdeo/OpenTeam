import json

import pytest

from openteam.agents import adapters
from openteam.agents.adapters import Invalid, TurnSpec
from openteam.engine.lasting import PASSES

SID = "11111111-2222-3333-4444-555555555555"
URL = "http://127.0.0.1:1/mcp"


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))


def build(tmp_path, harness, **kw):
    spec = TurnSpec(harness=harness, prompt="secret prompt", cwd=str(tmp_path), token="tok-123",
                    mcp_url=URL, **kw)
    rundir = tmp_path / "run"
    rundir.mkdir(exist_ok=True)
    return adapters.get(harness).build(spec, rundir)


def test_claude_read_only(tmp_path):
    argv, _, _ = build(tmp_path, "claude", session_id=SID)
    assert argv[argv.index("--permission-mode") + 1] == "dontAsk"
    assert argv[argv.index("--tools") + 1] == "Read,Glob,Grep"
    assert argv[argv.index("--allowedTools") + 1] == "mcp__room"
    assert "--strict-mcp-config" in argv and "plan" not in argv
    assert argv[-2:] == ["--resume", SID]
    server = json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]["room"]
    assert server["type"] == "http" and server["url"] == URL


@pytest.mark.parametrize("write,sandbox", [(False, "read-only"), (True, "workspace-write")])
@pytest.mark.parametrize("session", [None, SID])
def test_codex_sandbox_every_turn(tmp_path, write, sandbox, session):
    argv, _, _ = build(tmp_path, "codex", write=write, session_id=session)
    assert argv[argv.index("--sandbox") + 1] == sandbox
    assert "--ignore-user-config" in argv and argv[argv.index("--web-search") + 1] == "disabled"
    assert {"apps", "plugins"} <= {argv[i + 1] for i, a in enumerate(argv) if a == "--disable"}
    if session:
        assert argv.index("--sandbox") < argv.index("resume") and argv[-2:] == [SID, "-"]
        assert "--no-subagents" not in argv
    else:
        assert "resume" not in argv and "--no-subagents" in argv


def test_antigravity_rules(tmp_path):
    argv, _, _ = build(tmp_path, "antigravity")
    rules = json.loads(argv[argv.index("--settings") + 1])["permissions"]
    assert {"write_file(*)", "command(*)"} <= set(rules["deny"])
    assert argv[argv.index("--agent") + 1] == "openteam-member"
    assert argv[argv.index("--mode") + 1] == "accept-edits"  # the default mode reads files anywhere
    assert f"read_file({tmp_path.resolve()})" in rules["allow"] and "read_file(*)" not in rules["allow"]
    config = tmp_path / "run" / ".agents" / "mcp_config.json"
    assert config.stat().st_mode & 0o777 == 0o600


def test_antigravity_write_is_explicit(tmp_path):
    argv, _, _ = build(tmp_path, "antigravity", write=True)
    assert argv[argv.index("--mode") + 1] == "accept-edits" and "--agent" not in argv


def test_env_from_the_config(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path))
    keys = {"codex": "CODEX_API_KEY", "antigravity": "GEMINI_API_KEY"}         # they would change who pays
    for key in keys.values():
        monkeypatch.setenv(key, "of-the-shell")
    assert not [h for h, key in keys.items() if key in adapters.get(h).login_env({})]
    monkeypatch.setenv("SSL_CERT_FILE", "/from/the/shell")
    assert "SSL_CERT_FILE" not in adapters.clean_env()
    (tmp_path / "config.toml").write_text('[env]\nSSL_CERT_FILE = "/named/by/the/owner"\n')
    assert adapters.clean_env()["SSL_CERT_FILE"] == "/named/by/the/owner"
    (tmp_path / "config.toml").write_text('[env]\nCODEX_API_KEY = "chosen"\n')
    assert adapters.get("codex").login_env({})["CODEX_API_KEY"] == "chosen"


def test_models_and_validate():
    assert [m["id"] for m in adapters.list_models("codex")] == ["gpt-6-luna"]
    assert adapters.list_models("codex")[0]["source"] == "cache"
    assert adapters.list_models("antigravity")[0]["efforts"] == ["low", "high"]
    adapters.validate("claude", "opus", "high")
    adapters.validate("claude", "claude-unlisted-1", None)
    adapters.validate("antigravity", "gemini-4-hydrogen-low", None)
    for args in (("claude", "haiku", "low"), ("claude", "nope", None), ("codex", "gpt-nope", None),
                 ("codex", None, "banana"), ("codex", "-x", None), ("other", None, None),
                 ("antigravity", "gemini-4-hydrogen-low", "high")):
        with pytest.raises(Invalid):
            adapters.validate(*args)


def test_available():
    found = adapters.available(refresh=True)
    assert all(v["ok"] and v["version"] == "9.9.9" for v in found.values()), found


def options(argv):
    return dict(a.split("=", 1) for a in argv if a.startswith("--") and "=" in a)


@pytest.mark.parametrize("session", [None, SID])
def test_copilot_read_only(tmp_path, session):
    argv, _, env = build(tmp_path, "copilot", session_id=session)
    given = options(argv)
    tools = given["--available-tools"].split(",")
    assert {t for t in tools if not t.startswith("room-")} == {"view", "grep", "rg", "glob"}
    assert {"room-submit_result", "room-read_room", "room-start_team"} <= set(tools)
    assert given["--deny-tool"] == "shell,write,memory,url" and given["--allow-tool"] == "room"
    assert not [a for a in argv if a.startswith(("--allow-all", "--yolo", "--trust", "--add-dir"))] and "--disallow-temp-dir" in argv
    server = json.loads(given["--additional-mcp-config"])["mcpServers"]["room"]
    assert server["url"] == URL and server["headers"] == {"Authorization": "Bearer ${OPENTEAM_TOKEN}"}
    assert given.get("--resume") == session
    assert env["COPILOT_HOME"] == str(tmp_path / "home" / "copilot")  # nothing of the user's own settings


def test_copilot_cannot_be_opened_from_the_config(tmp_path):
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "config.toml").write_text('[env]\nCOPILOT_ALLOW_ALL = "true"\nCOPILOT_GITHUB_TOKEN = "t"\n')
    env = build(tmp_path, "copilot")[2]
    assert "COPILOT_ALLOW_ALL" not in env and env["COPILOT_GITHUB_TOKEN"] == "t"


def test_newer_versions():
    assert adapters.newer("2.1.312", "2.1.311") and adapters.newer("2.10.0", "2.9.9") and adapters.newer("1.0.0-rc.1", "0.180.0")
    assert not adapters.newer("2.1.311", "2.1.311") and not adapters.newer("2.1.99", "2.1.311") and not adapters.newer(None, "1.0")


NOTICE = {"type": "result", "result": "noted", "origin": {"kind": "task-notification"}}
REJECTED = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected"}}


def failing(words, **more):
    return {"type": "result", "is_error": True, "result": words, **more}


@pytest.mark.parametrize("events,status,words", [
    ([NOTICE, {"type": "result", "result": "the answer"}, NOTICE], "done", None),
    ([failing("You've hit your channel's monthly spend limit")], "quota", ""),
    ([REJECTED, failing("Something else")], "quota", ""),
    ([{**REJECTED, "rate_limit_info": {"status": "rejected", "isUsingOverage": True}}, failing("Something else")], "failed", "Something else"),
    ([failing("API Error: Server is temporarily limiting requests (not your usage limit)", api_error_status=429)], "failed", "API Error"),
    ([failing("Claude Code 2.1.1 does not support this model; version 2.2.0 or newer is required.")], "failed", "Update Claude Code, then"),
    ([failing("There's an issue with the selected model (x). It may not exist or you may not have access to it.")], "failed", "Choose another model")])
def test_the_end_of_a_turn_of_claude_is_told_in_plain_words(events, status, words):
    parser = adapters.get("claude").parser(TurnSpec("claude", "hi", "."))
    for event in events:
        parser.event(event)
    result = parser.finish(1 if status != "done" else 0, "")
    assert result.status == status and (result.text == "the answer" if status == "done" else words in result.error and events[-1]["result"] in result.error), result
    assert bool(PASSES.search(result.error or "")) == ("temporarily" in str(events)), "the words that lasting work looks for stay"


@pytest.mark.parametrize("error,words", [
    ("The 'gpt-x' model is not supported when using Codex with a ChatGPT account.", "Choose another model"),
    ("The 'gpt-x' model requires a newer version of Codex. Please upgrade to the latest app or CLI and try again.", "Update Codex, then"),
    ("thread 1 already has an active writer", "Close it there, then")])
def test_an_error_of_codex_says_what_to_do(error, words):
    parser = adapters.get("codex").parser(TurnSpec("codex", "hi", ".", write=True, ask=True))
    parser.event({"id": "turn", "error": {"message": error}})
    result = parser.finish(0, "")
    assert result.status == "failed" and words in result.error and result.error.endswith(error)
