"""The contract that every adapter must keep, checked with its fake. A new adapter is tested here without a change to
this file; what is special about one CLI belongs in test_adapters.py. docs/ADAPTERS.md explains the rules."""
import os
import re
import threading
import time
from pathlib import Path

import pytest
from stage import until

from openteam.agents import adapters, fence
from openteam.agents.adapters import TurnSpec, acp
from openteam.engine import runner
from openteam.system import config, processes

FAKES = Path(__file__).parent / "fakes"
SID = "11111111-2222-3333-4444-555555555555"
URL = "http://127.0.0.1:1/mcp"

every = pytest.mark.parametrize("harness", [*adapters.ADAPTERS.built_in, pytest.param("copilot", marks=pytest.mark.skipif(bool(fence.missing()), reason="no sandbox here"))])      # the last one stands for all that speak ACP


@pytest.fixture(autouse=True)
def env(tmp_path, tmp_path_factory, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    person = tmp_path_factory.mktemp("person")
    state = person / ".copilot"      # the one place where an agent in the fence can write in each turn
    state.mkdir()
    monkeypatch.setenv("HOME", str(person))
    monkeypatch.setenv("FAKE_STATE", str(state))
    monkeypatch.setattr(acp, "PASSED", (*acp.PASSED, "FAKE_STATE", "FAKE_CLI"))
    config.write_private(tmp_path / "home" / "agents.json", '{"copilot": {"kind": "known"}}')
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "starts.log"))
    monkeypatch.setattr(processes, "GRACE_S", 1.0)


def turn(tmp_path, harness, prompt="hello", cancel=None, **kw):
    seen = {}
    spec = TurnSpec(harness=harness, prompt=prompt, cwd=str(tmp_path), token="tok-123", **{"mcp_url": URL, **kw})
    result = runner.run_turn(spec, on_start=lambda *a: seen.update(start=a), on_session=lambda s: seen.update(session=s), cancel=cancel)
    return result, seen


def command(tmp_path, harness, **kw):
    """argv, stdin and environment of a turn, with the folder that is new every time taken out of argv."""
    rundir = tmp_path / f"run-{len(list(tmp_path.glob('run-*')))}"
    rundir.mkdir()
    spec = TurnSpec(harness=harness, prompt="secret prompt", cwd=str(tmp_path), token="tok-123", mcp_url=URL, **kw)
    argv, stdin, env = adapters.get(harness).build(spec, rundir)
    return [a.replace(str(rundir), "RUNDIR") for a in argv], stdin, env


def words(argv):
    """The words of a command as a set. A mount of bubblewrap stays with its two paths: read-only and writing differ only in it."""
    out, rest = set(), iter(argv)
    for word in rest:
        out.add(f"{word} {next(rest)} {next(rest)}" if word in ("--bind", "--ro-bind", "--bind-try", "--ro-bind-try") else word)
    return out


@every
def test_read_only_on_every_turn_and_nothing_secret_on_the_command_line(tmp_path, harness, monkeypatch):
    """What makes a first turn read-only is there again when the session is resumed, and nothing that only a writer
    gets. The options are found by comparing the two commands, so an adapter cannot forget to name one."""
    monkeypatch.setattr(fence, "_servers", lambda allowed: [])         # the servers of this computer change between two looks
    inherited = ("SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS", "CLAUDECODE", "CLAUDE_CODE_SESSION_ID")
    for name in inherited:
        monkeypatch.setenv(name, "parent")
    commands = [command(tmp_path, harness, session_id=s, write=w) for s, w in ((None, False), (SID, False), (None, True))]
    for argv, stdin, env in commands:
        assert "tok-123" not in " ".join(argv) and "secret prompt" not in " ".join(argv)
        assert adapters.get(harness).parser(TurnSpec(harness, "", ".")).duplex or b"secret prompt" in stdin
        assert env["OPENTEAM_CHILD"] == "openteam" and env.get("OPENTEAM_TOKEN") in ("tok-123", None)
        assert not set(inherited) & set(env)
    first, resumed, writer = (words(c[0]) for c in commands)
    limits, rights = first - writer, writer - first
    assert limits and limits <= resumed
    assert not rights & resumed


@every
def test_first_turn_and_resumed_turn(tmp_path, harness):
    first, seen = turn(tmp_path, harness, "[[fake answer=one]]")
    assert (first.status, first.text) == ("done", "one"), first
    assert first.session_id and seen["session"] == first.session_id and seen["start"][0] > 1
    assert re.fullmatch(adapters.get(harness).session_ids, first.session_id)
    if not adapters.get(harness).resume:
        assert turn(tmp_path, harness, session_id=first.session_id)[0].status == "session_lost"
        return
    second, _ = turn(tmp_path, harness, session_id=first.session_id, usage_before=first.usage["cumulative"])
    assert second.status == "done" and second.session_id == first.session_id
    for key in ("input", "output"):  # of this turn only, also when the CLI counts over the whole session
        assert first.usage[key] == second.usage[key] > 0
    assert not list((tmp_path / "home" / "run").iterdir())


@every
def test_a_failure_is_never_an_answer(tmp_path, harness, monkeypatch):
    for directive, status in (("quota", "quota"), ("auth", "auth"), ("crash", "failed"), ("empty", "failed")):
        result, _ = turn(tmp_path, harness, f"[[fake {directive}]]")
        assert result.status == status and result.error, (directive, result)
    result, _ = turn(tmp_path, harness, "[[fake nomcp]]")          # a missing tool server is not hidden
    assert result.mcp_connected is not True and (result.status == "failed" or result.mcp_connected is None)
    broken = "[[fake error=400 messages.3.content.0: Invalid `signature` in `thinking` block]]"
    result, _ = turn(tmp_path, harness, broken, session_id=SID)    # a session that can never go on
    assert result.status == "session_lost" and not result.began
    assert turn(tmp_path, harness, broken)[0].began, "a new session is not started over without end"
    result, seen = turn(tmp_path, harness, session_id="--my session")
    assert result.status == "session_lost" and "start" not in seen
    monkeypatch.setenv("FAKE_CLI", "[[fake lost]]")
    assert turn(tmp_path, harness, session_id=SID)[0].status == "session_lost"


def gone(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


@every
def test_cancel_and_timeout_end_every_process(tmp_path, harness):
    beat = Path(os.environ["FAKE_STATE"], "child.beat")     # the child of the CLI touches it as long as it lives

    def ended(status, **how):
        beat.unlink(missing_ok=True)
        result, seen = turn(tmp_path, harness, "[[fake child]][[fake hang]]", **how)
        assert result.status == status
        until(lambda: gone(seen["start"][0]) and (not beat.exists() or time.time() - beat.stat().st_mtime > 1))

    cancel = threading.Event()
    threading.Thread(target=lambda: until(beat.exists, 30) and cancel.set(), daemon=True).start()
    ended("cancelled", cancel=cancel)
    assert beat.exists(), "the child ran"
    ended("timeout", timeout_s=1.5)


@pytest.mark.parametrize("harness", [n for n, a in adapters.ADAPTERS.built_in.items() if a.forks != "none"])
def test_a_copy_of_a_session_goes_on_from_one_place_under_a_new_id(tmp_path, harness, monkeypatch):
    first, _ = turn(tmp_path, harness)
    place = {"session": first.session_id, "mark": first.mark, "started": time.time() - 60, "ended": time.time() + 1}
    assert first.mark or not adapters.get(harness).marks
    copy, seen = turn(tmp_path, harness, copy_of=place, usage_before=first.usage["cumulative"])
    assert copy.status == "done" and copy.session_id == seen["session"] != first.session_id
    assert copy.usage["input"] == first.usage["input"]                       # it counts on from the old session
    assert turn(tmp_path, harness, session_id=first.session_id)[0].session_id == first.session_id      # which is still there
    assert turn(tmp_path, harness, copy_of={**place, "mark": "elsewhere"})[0].status == "session_lost"
    monkeypatch.setenv("FAKE_CLI", "[[fake same]]")                          # a CLI that works on in the old session
    lost, seen = turn(tmp_path, harness, copy_of=place)
    assert lost.status == "session_lost" and "session" not in seen
