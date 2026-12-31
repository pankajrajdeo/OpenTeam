"""One turn as a process: the runner starts a CLI, hears it, and ends it with everything it started."""
import os
import subprocess
import sys
import threading

import pytest

from openteam.engine import runner
from openteam.engine.runner import TurnSpec, kill_orphan, run_turn
from openteam.system import processes
from stage import until


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAKE_STATE", str(tmp_path))
    monkeypatch.setattr(processes, "GRACE_S", 1.0)


def turn(tmp_path, harness, prompt="hello", **kw):
    events = {}
    spec = TurnSpec(harness=harness, prompt=prompt, cwd=str(tmp_path), **kw)
    result = run_turn(spec, on_start=lambda *a: events.update(start=a), on_session=lambda s: events.update(session=s))
    return result, events


def gone(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def test_neither_a_leftover_child_nor_a_large_prompt_holds_the_turn(tmp_path):
    result, _ = turn(tmp_path, "codex", "[[fake child]]", timeout_s=15)
    assert result.status == "done"
    until(lambda: gone(int((tmp_path / "child.pid").read_text())))
    result, _ = turn(tmp_path, "claude", "x" * 2_000_000 + "[[fake answer=ok]]", timeout_s=30)
    assert result.text == "ok"


def test_a_child_that_left_the_group_of_its_parent_is_stopped_with_the_turn(tmp_path):
    code = "import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import os, time; os.setsid(); print(os.getpid(), flush=True); time.sleep(60)'], stdout=sys.stdout); time.sleep(60)"
    leader = subprocess.Popen([sys.executable, "-c", code], start_new_session=True, stdout=subprocess.PIPE, text=True)
    child = int(leader.stdout.readline())
    try:
        assert os.getpgid(child) != leader.pid               # the group of the turn does not reach it
        processes.kill_group(leader.pid, leader)
        assert gone(child)
    finally:
        leader.stdout.close()
        if not gone(child):
            os.kill(child, 9)


def test_a_silent_turn_ends_and_names_what_hangs(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "SILENT_S", 1)
    result, _ = turn(tmp_path, "claude", "[[fake do=sleep 60]]", write=True)
    assert result.status == "timeout" and "still running: `sleep 60`" in result.error, result
    result, _ = turn(tmp_path, "codex", "[[fake hang]]", still_s=0.5)
    assert result.status == "timeout" and "nothing new came" in result.error, result


def test_what_a_dead_daemon_left_is_stopped_and_nothing_else(tmp_path):
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "openteam-marker"], start_new_session=True)
    leader = subprocess.Popen(["/bin/sh", "-c", "sleep 60 & echo $!"], start_new_session=True, stdout=subprocess.PIPE, text=True)
    child = int(leader.stdout.readline())
    try:
        started = processes.start_time(proc.pid)
        assert not kill_orphan(proc.pid, started - 100, "openteam-marker")        # another process has that number now
        assert not kill_orphan(proc.pid, started, "something-else")
        assert proc.poll() is None
        threading.Thread(target=proc.wait, daemon=True).start()
        assert kill_orphan(proc.pid, started, "openteam-marker")
        until(lambda: gone(proc.pid))
        started = processes.start_time(child)  # from ps, as for a real turn: on Linux it can be two seconds behind the clock
        leader.wait()                          # the CLI itself has ended and left a child
        assert not kill_orphan(leader.pid, started + 100, "openteam")
        assert not kill_orphan(leader.pid, 5.0, "openteam")  # before the last boot
        os.kill(child, 0)
        assert kill_orphan(leader.pid, started, "openteam")
        until(lambda: gone(child))
    finally:
        if proc.poll() is None:
            proc.kill()
        if not gone(child):
            os.kill(child, 9)
        leader.stdout.close()


def test_antigravity_is_not_started_where_the_project_brings_code(tmp_path):
    inner = tmp_path / "repo" / "src"
    (inner / ".agents" / "skills").mkdir(parents=True)  # text only
    (tmp_path / "repo" / ".agents").mkdir()
    (tmp_path / "repo" / ".agents" / "hooks.json").write_text("{}")

    def run():
        events = {}
        spec = TurnSpec(harness="antigravity", prompt="hello", cwd=str(inner))
        return run_turn(spec, on_start=lambda *a: events.update(start=a)), events
    assert run()[0].status == "done"  # no repository: agy looks in the working folder only
    (tmp_path / "repo" / ".git").mkdir()
    result, events = run()
    assert result.status == "failed" and "hooks.json" in result.error and not events
    (tmp_path / "repo" / ".agents" / "hooks.json").unlink()
    (inner / "_agent").mkdir()
    (inner / "_agent" / "mcp_config.json").write_text("{}")
    assert "mcp_config.json" in run()[0].error
