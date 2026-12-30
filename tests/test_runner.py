import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from crewroom import runner
from crewroom.runner import TurnSpec, kill_orphan, run_turn

FAKES = Path(__file__).parent / "fakes"
HARNESSES = ["claude", "codex", "antigravity"]


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("CREWROOM_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAKE_STATE", str(tmp_path))
    for name, variable in (("claude", "CLAUDE"), ("codex", "CODEX"), ("agy", "AGY")):
        monkeypatch.setenv(f"CREWROOM_{variable}_BIN", str(FAKES / name))
    monkeypatch.setattr(runner, "GRACE_S", 1.0)


def turn(tmp_path, harness, prompt="hello", **kw):
    events = {}
    spec = TurnSpec(harness=harness, prompt=prompt, cwd=str(tmp_path), **kw)
    result = run_turn(spec, on_start=lambda *a: events.update(start=a),
                      on_session=lambda s: events.update(session=s))
    return result, events


@pytest.mark.parametrize("harness", HARNESSES)
def test_fresh_and_resumed(tmp_path, harness):
    first, events = turn(tmp_path, harness, "[[fake answer=one]]", token="t", mcp_url="http://127.0.0.1:1/mcp")
    assert (first.status, first.text) == ("done", "one"), first
    assert events["session"] == first.session_id and events["start"][0] > 1
    assert first.usage["output"] == 5
    second, _ = turn(tmp_path, harness, session_id=first.session_id,
                     usage_before=first.usage["cumulative"])
    assert second.status == "done" and second.session_id == first.session_id
    assert second.usage["output"] == 5  # this turn only, although the CLI totals grew
    if harness == "claude":
        assert second.usage["cost_usd"] == pytest.approx(0.01)
        assert second.usage["cumulative"]["cost_usd"] == pytest.approx(0.02)
    if harness == "codex":
        assert second.usage["input"] == 100 and second.usage["cumulative"]["input"] == 200
    assert not list((tmp_path / "home" / "run").iterdir())


@pytest.mark.parametrize("harness", HARNESSES)
@pytest.mark.parametrize("directive,status", [("quota", "quota"), ("auth", "auth"), ("crash", "failed"),
                                              ("empty", "failed")])
def test_failures(tmp_path, harness, directive, status):
    result, _ = turn(tmp_path, harness, f"[[fake {directive}]]")
    assert result.status == status and result.error, result


@pytest.mark.parametrize("harness", HARNESSES)
def test_lost_session(tmp_path, harness):
    result, events = turn(tmp_path, harness, "[[fake lost]]", session_id="0" * 8 + "-0000-0000-0000-" + "0" * 12)
    assert result.status == "session_lost", result


def test_session_id_must_be_a_uuid(tmp_path):
    result, events = turn(tmp_path, "codex", session_id="my-session")
    assert result.status == "session_lost" and "start" not in events


@pytest.mark.parametrize("harness", ["claude", "codex"])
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


@pytest.mark.parametrize("harness", HARNESSES)
def test_timeout_ends_the_group(tmp_path, harness):
    result, events = turn(tmp_path, harness, "[[fake child]][[fake hang]]", timeout_s=1.5)
    assert result.status == "timeout"
    assert gone(events["start"][0]) and gone(int((tmp_path / "child.pid").read_text()))


def test_cancel(tmp_path):
    cancel = threading.Event()
    spec = TurnSpec(harness="claude", prompt="[[fake hang]]", cwd=str(tmp_path))
    threading.Timer(0.8, cancel.set).start()
    began = time.monotonic()
    result = run_turn(spec, cancel=cancel)
    assert result.status == "cancelled" and result.session_id and time.monotonic() - began < 10


def test_leftover_child_does_not_hold_the_turn(tmp_path):
    began = time.monotonic()
    result, _ = turn(tmp_path, "codex", "[[fake child]]")
    assert result.status == "done" and time.monotonic() - began < 15
    assert gone(int((tmp_path / "child.pid").read_text()))


def test_large_prompt_does_not_deadlock(tmp_path):
    result, _ = turn(tmp_path, "claude", "x" * 2_000_000 + "[[fake answer=ok]]", timeout_s=30)
    assert result.text == "ok"


def test_missing_binary(tmp_path, monkeypatch):
    monkeypatch.setenv("CREWROOM_CODEX_BIN", str(tmp_path / "nope"))
    result, _ = turn(tmp_path, "codex")
    assert result.status == "failed" and "could not start" in result.error


def test_kill_orphan_finds_what_a_dead_cli_left(tmp_path):
    started = time.time()
    leader = subprocess.Popen(["/bin/sh", "-c", "sleep 60 & echo $!"], start_new_session=True, stdout=subprocess.PIPE, text=True)
    child = int(leader.stdout.readline())
    leader.wait()
    try:
        assert not kill_orphan(leader.pid, started + 100, "crewroom")
        assert not kill_orphan(leader.pid, 5.0, "crewroom")  # before the last boot
        os.kill(child, 0)
        assert kill_orphan(leader.pid, started, "crewroom") and gone(child)
        assert not kill_orphan(leader.pid, started, "crewroom")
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
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "crewroom-marker"],
                            start_new_session=True)
    try:
        started = runner._start_time(proc.pid)
        assert not kill_orphan(proc.pid, started - 100, "crewroom-marker")
        assert not kill_orphan(proc.pid, started, "something-else")
        assert proc.poll() is None
        threading.Thread(target=proc.wait, daemon=True).start()
        assert kill_orphan(proc.pid, started, "crewroom-marker")
        assert gone(proc.pid)
    finally:
        if proc.poll() is None:
            proc.kill()
