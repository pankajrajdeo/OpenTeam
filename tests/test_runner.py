import os
import subprocess
import sys
import threading
import time

import pytest

from openteam.engine import runner
from openteam.engine.runner import TurnSpec, kill_orphan, run_turn
from openteam.system import processes


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAKE_STATE", str(tmp_path))
    monkeypatch.setattr(processes, "GRACE_S", 1.0)


def turn(tmp_path, harness, prompt="hello", **kw):
    events = {}
    spec = TurnSpec(harness=harness, prompt=prompt, cwd=str(tmp_path), **kw)
    result = run_turn(spec, on_start=lambda *a: events.update(start=a),
                      on_session=lambda s: events.update(session=s))
    return result, events


@pytest.mark.parametrize("harness,key,share,total", [("claude", "cost_usd", 0.01, 0.02), ("codex", "input", 100, 200)])
def test_totals_of_a_session_are_split_into_turns(tmp_path, harness, key, share, total):
    first, _ = turn(tmp_path, harness)
    second, _ = turn(tmp_path, harness, session_id=first.session_id, usage_before=first.usage["cumulative"])
    assert second.usage[key] == pytest.approx(share) and second.usage["cumulative"][key] == pytest.approx(total)


@pytest.mark.parametrize("harness", ["claude", "codex", "copilot"])  # agy does not report it
def test_missing_mcp_server_is_not_success(tmp_path, harness):
    result, _ = turn(tmp_path, harness, "[[fake nomcp]]", mcp_url="http://127.0.0.1:1/mcp")
    assert result.status == "failed" and result.mcp_connected is False


def test_denied_tool_is_reported(tmp_path):
    result, _ = turn(tmp_path, "claude", "[[fake deny=Bash]]")
    assert result.denied == ["Bash"] and result.status == "done"


def gone(pid):
    for _ in range(100):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


def test_leftover_child_does_not_hold_the_turn(tmp_path):
    began = time.monotonic()
    result, _ = turn(tmp_path, "codex", "[[fake child]]")
    assert result.status == "done" and time.monotonic() - began < 15
    assert gone(int((tmp_path / "child.pid").read_text()))


def test_a_turn_that_may_last_ends_when_nothing_new_comes(tmp_path):
    result, _ = turn(tmp_path, "codex", "[[fake hang]]", still_s=1)
    assert result.status == "timeout" and "nothing new came" in result.error


@pytest.mark.parametrize("prompt,limits,words", [
    ("[[fake hang]]", {"silent": 1}, "nothing new came from it for"),
    ("[[fake do=sleep 60]]", {"silent": 1}, "still running: `sleep 60`"),
    ("[[fake do=sleep 60]]", {"timeout_s": 2}, "no result within 2 s. This was still running: `sleep 60`"),
    ("[[fake do=sleep 1.5]]", {"silent": 1}, None)])
def test_a_silent_turn_ends_and_names_what_hangs(tmp_path, monkeypatch, prompt, limits, words):
    monkeypatch.setattr(runner, "SILENT_S", limits.pop("silent", 60))
    result, _ = turn(tmp_path, "claude", prompt, write=True, **limits)
    assert (result.status == "timeout" and words in result.error) if words else result.status == "done", result


def test_large_prompt_does_not_deadlock(tmp_path):
    result, _ = turn(tmp_path, "claude", "x" * 2_000_000 + "[[fake answer=ok]]", timeout_s=30)
    assert result.text == "ok"


def test_missing_binary(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_CODEX_BIN", str(tmp_path / "nope"))
    result, _ = turn(tmp_path, "codex")
    assert result.status == "failed" and "could not start" in result.error


def test_kill_orphan_finds_what_a_dead_cli_left(tmp_path):
    leader = subprocess.Popen(["/bin/sh", "-c", "sleep 60 & echo $!"], start_new_session=True, stdout=subprocess.PIPE, text=True)
    child = int(leader.stdout.readline())
    started = processes.start_time(child)  # from ps, as for a real turn: on Linux it can be two seconds behind the clock
    leader.wait()
    try:
        assert not kill_orphan(leader.pid, started + 100, "openteam")
        assert not kill_orphan(leader.pid, 5.0, "openteam")  # before the last boot
        os.kill(child, 0)
        assert kill_orphan(leader.pid, started, "openteam") and gone(child)
        assert not kill_orphan(leader.pid, started, "openteam")
    finally:
        if not gone(child):
            os.kill(child, 9)
        leader.stdout.close()


@pytest.mark.parametrize("write", [False, True])
def test_antigravity_is_not_started_where_the_project_brings_code(tmp_path, write):
    inner = tmp_path / "repo" / "src"
    (inner / ".agents" / "skills").mkdir(parents=True)  # text only
    (tmp_path / "repo" / ".agents").mkdir()
    (tmp_path / "repo" / ".agents" / "hooks.json").write_text("{}")

    def run():
        events = {}
        spec = TurnSpec(harness="antigravity", prompt="hello", cwd=str(inner), write=write)
        return run_turn(spec, on_start=lambda *a: events.update(start=a)), events
    assert run()[0].status == "done"  # no repository: agy looks in the working folder only
    (tmp_path / "repo" / ".git").mkdir()
    result, events = run()
    assert result.status == "failed" and "hooks.json" in result.error and not events
    (tmp_path / "repo" / ".agents" / "hooks.json").unlink()
    (inner / "_agent").mkdir()
    (inner / "_agent" / "mcp_config.json").write_text("{}")
    assert "mcp_config.json" in run()[0].error


def test_kill_orphan_checks_identity(tmp_path):
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "openteam-marker"],
                            start_new_session=True)
    try:
        started = processes.start_time(proc.pid)
        assert not kill_orphan(proc.pid, started - 100, "openteam-marker")
        assert not kill_orphan(proc.pid, started, "something-else")
        assert proc.poll() is None
        threading.Thread(target=proc.wait, daemon=True).start()
        assert kill_orphan(proc.pid, started, "openteam-marker")
        assert gone(proc.pid)
    finally:
        if proc.poll() is None:
            proc.kill()


def test_copilot_is_stopped_when_it_starts_over(tmp_path):
    first, _ = turn(tmp_path, "copilot")
    result, _ = turn(tmp_path, "copilot", "[[fake forgot]]", session_id=first.session_id)
    assert result.status == "session_lost" and not result.text


def test_copilot_is_not_started_where_the_project_brings_language_servers(tmp_path):
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "lsp.json").write_text("{}")
    result, events = turn(tmp_path, "copilot")
    assert result.status == "failed" and "lsp.json" in result.error and not events
