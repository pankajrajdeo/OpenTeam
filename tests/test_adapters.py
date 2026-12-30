import json
from pathlib import Path

import pytest

from crewroom import adapters
from crewroom.adapters import Invalid, TurnSpec

FAKES = Path(__file__).parent / "fakes"
SID = "11111111-2222-3333-4444-555555555555"
URL = "http://127.0.0.1:1/mcp"


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("CREWROOM_HOME", str(tmp_path / "home"))
    for name, variable in (("claude", "CLAUDE"), ("codex", "CODEX"), ("agy", "AGY")):
        monkeypatch.setenv(f"CREWROOM_{variable}_BIN", str(FAKES / name))
    for key in ("SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS", "CLAUDECODE", "CLAUDE_CODE_SESSION_ID"):
        monkeypatch.setenv(key, "parent")


def build(tmp_path, harness, **kw):
    spec = TurnSpec(harness=harness, prompt="secret prompt", cwd=str(tmp_path), token="tok-123",
                    mcp_url=URL, **kw)
    rundir = tmp_path / "run"
    rundir.mkdir(exist_ok=True)
    return adapters.get(harness).build(spec, rundir)


@pytest.mark.parametrize("harness", ["claude", "codex", "antigravity"])
@pytest.mark.parametrize("write", [False, True])
def test_token_and_prompt_stay_out_of_argv(tmp_path, harness, write):
    argv, stdin, env = build(tmp_path, harness, write=write)
    assert "tok-123" not in " ".join(argv) and "secret prompt" not in " ".join(argv)
    assert b"secret prompt" in stdin
    assert env["CREWROOM_TOKEN"] == "tok-123"
    assert not {"SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS", "CLAUDECODE", "CLAUDE_CODE_SESSION_ID"} & set(env)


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
    assert argv[argv.index("--agent") + 1] == "crewroom-reader"
    assert argv[argv.index("--mode") + 1] == "accept-edits"  # the default mode reads files anywhere
    assert f"read_file({tmp_path.resolve()})" in rules["allow"] and "read_file(*)" not in rules["allow"]
    config = tmp_path / "run" / ".agents" / "mcp_config.json"
    assert config.stat().st_mode & 0o777 == 0o600


def test_antigravity_write_is_explicit(tmp_path):
    argv, _, _ = build(tmp_path, "antigravity", write=True)
    assert argv[argv.index("--mode") + 1] == "accept-edits" and "--agent" not in argv


def test_env_from_the_config(tmp_path, monkeypatch):
    monkeypatch.setenv("CREWROOM_HOME", str(tmp_path))
    monkeypatch.setenv("SSL_CERT_FILE", "/from/the/shell")
    assert "SSL_CERT_FILE" not in adapters.clean_env()
    (tmp_path / "config.toml").write_text('[env]\nSSL_CERT_FILE = "/named/by/the/owner"\n')
    assert adapters.clean_env()["SSL_CERT_FILE"] == "/named/by/the/owner"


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
