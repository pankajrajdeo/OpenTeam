"""What each adapter gives its CLI and reads back from it: arguments, events, sessions and models."""
import json
import subprocess

import pytest

from openteam.agents import adapters
from openteam.agents.adapters import Invalid, TurnSpec

SID = "11111111-2222-3333-4444-555555555555"
URL = "http://127.0.0.1:1/mcp"


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))


def build(tmp_path, harness, **kw):
    spec = TurnSpec(harness=harness, prompt="secret prompt", cwd=str(tmp_path), token="tok-123", mcp_url=URL, **kw)
    rundir = tmp_path / "run"
    rundir.mkdir(exist_ok=True)
    return adapters.get(harness).build(spec, rundir)


def test_commands_of_claude_run_only_inside_its_sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(type(adapters.get("claude")), "boxed", True)
    folder = str(tmp_path.resolve())
    for seat, tools, leaves in (({"commands": True}, "Read,Glob,Grep,Bash", False), ({"write": True, "ask": True, "edits": True}, "Bash,", True)):
        argv, _, _ = build(tmp_path, "claude", **seat)
        box = json.loads(argv[argv.index("--settings") + 1])["sandbox"]
        assert argv[argv.index("--tools") + 1].startswith(tools) and "Bash" not in argv[argv.index("--allowedTools") + 1]
        assert box["enabled"] and box["failIfUnavailable"] and box["network"] == {"strictAllowlist": True} and box["allowUnsandboxedCommands"] is leaves
        assert (folder in box["filesystem"]["denyWrite"]) is not leaves and str(tmp_path.resolve() / "home") in box["filesystem"]["denyRead"]
    monkeypatch.setattr(type(adapters.get("claude")), "boxed", False)       # an older version, or no macOS: no commands, or each with a yes
    assert "Bash" not in " ".join(build(tmp_path, "claude", commands=True)[0])
    argv, _, _ = build(tmp_path, "claude", write=True, ask=True, edits=True)
    assert json.loads(argv[argv.index("--settings") + 1]) == {"permissions": {"ask": ["Bash"]}}


def test_auto_cannot_change_anything_outside_the_project(tmp_path, monkeypatch):
    claude = adapters.get("claude")
    monkeypatch.setattr(type(claude), "boxed", True)
    assert "auto" in adapters.modes("claude")
    argv, _, _ = build(tmp_path, "claude", write=True, ask=True, mode="auto")
    found = json.loads(argv[argv.index("--settings") + 1])
    assert found["sandbox"]["allowUnsandboxedCommands"] is False and found["sandbox"]["enabled"]       # commands cannot leave the sandbox, whatever the classifier thinks
    [hook] = found["hooks"]["PreToolUse"]
    assert "Write" in hook["matcher"] and hook["hooks"][0]["command"].endswith(" outside")
    call = lambda tool, **given: json.loads(subprocess.run(hook["hooks"][0]["command"], shell=True, input=json.dumps({"tool_name": tool, "tool_input": given, "cwd": str(tmp_path)}),
                                                           capture_output=True, text=True).stdout)
    assert call("Write", file_path=str(tmp_path / "a.txt")) == {} and call("Edit", file_path="sub/b.py") == {}
    for refused in (call("Write", file_path="/etc/x"), call("Edit", file_path="../x"), call("Write"), call("Bash", command="rm -r -f /var/tmp/x")):
        assert refused["hookSpecificOutput"]["permissionDecision"] == "deny"
    monkeypatch.setattr(type(claude), "boxed", False)
    assert adapters.modes("claude") == ("edits",)                       # without its sandbox it is not offered
    parser = adapters.get("codex").parser(TurnSpec(harness="codex", prompt="x", cwd=str(tmp_path), write=True, ask=True, mode="auto"))
    assert (parser.box, parser.asks, parser.policy()) == ("workspace-write", False, "never")       # nothing escalates past its sandbox, so no reviewer can let anything out


def test_codex_sandbox_every_turn(tmp_path):
    for write, sandbox in ((False, "read-only"), (True, "workspace-write")):
        for session in (None, SID):
            argv, _, _ = build(tmp_path, "codex", write=write, session_id=session)
            assert argv[argv.index("--sandbox") + 1] == sandbox
            assert "--ignore-user-config" in argv and "--ignore-rules" in argv and 'approval_policy="never"' in argv
            assert argv[argv.index("--web-search") + 1] == "disabled"
            assert {"apps", "plugins"} <= {argv[i + 1] for i, a in enumerate(argv) if a == "--disable"}
            if session:
                assert argv.index("--sandbox") < argv.index("resume") and argv[-2:] == [SID, "-"]
            else:
                assert "resume" not in argv and "--no-subagents" in argv


def test_antigravity_rules(tmp_path):
    argv, _, _ = build(tmp_path, "antigravity")
    rules = json.loads(argv[argv.index("--settings") + 1])["permissions"]
    assert {"write_file(*)", "command(*)", "execute_url(*)", "read_url(*)"} <= set(rules["deny"])
    assert argv[argv.index("--agent") + 1] == "openteam-member"
    assert argv[argv.index("--mode") + 1] == "accept-edits"  # the default mode reads files anywhere
    assert f"read_file({tmp_path.resolve()})" in rules["allow"] and "read_file(*)" not in rules["allow"]
    assert (tmp_path / "run" / ".agents" / "mcp_config.json").stat().st_mode & 0o777 == 0o600
    (tmp_path / "second").mkdir()
    argv, _, _ = build(tmp_path / "second", "antigravity", write=True)
    assert argv[argv.index("--mode") + 1] == "accept-edits" and "--agent" not in argv


def test_who_pays_and_certificates_come_from_the_config_only(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path))
    keys = {"codex": "CODEX_API_KEY", "antigravity": "GEMINI_API_KEY"}
    for key in keys.values():
        monkeypatch.setenv(key, "of-the-shell")
    assert not [h for h, key in keys.items() if key in adapters.get(h).login_env({})]
    monkeypatch.setenv("SSL_CERT_FILE", "/from/the/shell")
    assert "SSL_CERT_FILE" not in adapters.clean_env()
    (tmp_path / "config.toml").write_text('[env]\nSSL_CERT_FILE = "/named/by/the/owner"\nCODEX_API_KEY = "chosen"\n')
    assert adapters.clean_env()["SSL_CERT_FILE"] == "/named/by/the/owner"
    assert adapters.get("codex").login_env({})["CODEX_API_KEY"] == "chosen"


def test_a_model_or_effort_that_is_not_one_is_refused():
    adapters.validate("claude", "opus", "high")
    for args in (("claude", "nope", None), ("codex", None, "banana"), ("codex", "-x", None), ("claude", None, "--flag"), ("other", None, None)):
        with pytest.raises(Invalid):
            adapters.validate(*args)
