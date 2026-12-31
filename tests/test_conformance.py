"""The contract that every adapter must keep, checked with its fake. A new adapter is tested here without a change to
this file; what is special about one CLI belongs in test_adapters.py. docs/ADAPTERS.md explains the rules."""
import os
import re
import threading
import time
from pathlib import Path

import pytest

from openteam.agents import adapters, fence
from openteam.agents.adapters import Invalid, TurnSpec, acp
from openteam.engine import runner
from openteam.system import config, install, processes

FAKES = Path(__file__).parent / "fakes"
SID = "11111111-2222-3333-4444-555555555555"
URL = "http://127.0.0.1:1/mcp"
KINDS = {"tools removed", "sandbox", "rules", "none"}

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
    result = runner.run_turn(spec, on_start=lambda *a: seen.update(start=a), on_session=lambda s: seen.update(session=s),
                             cancel=cancel)
    return result, seen


def command(tmp_path, harness, **kw):
    """argv, stdin and environment of a turn, with the folder that is new every time taken out of argv."""
    rundir = tmp_path / f"run-{len(list(tmp_path.glob('run-*')))}"
    rundir.mkdir()
    spec = TurnSpec(harness=harness, prompt="secret prompt", cwd=str(tmp_path), token="tok-123", mcp_url=URL, **kw)
    argv, stdin, env = adapters.get(harness).build(spec, rundir)
    return [a.replace(str(rundir), "RUNDIR") for a in argv], stdin, env


@every
def test_it_declares_what_others_must_know(harness):
    a = adapters.get(harness)
    assert re.fullmatch(r"[a-z][a-z0-9-]*", a.name) and a.label and a.program and re.fullmatch(r":[\w-]+:", a.icon)
    assert a.read_only_by in KINDS and a.web in ("always", "writing", "never")
    assert a.read_only_by == "none" or (a.read_only and a.reads)
    assert bool(a.tested) != bool(a.experimental), "either a version that was really tried, or why it is experimental"
    assert bool(a.account_var) == bool(a.account_option)
    assert a.login and (FAKES / a.program).exists()
    others = [n for b in adapters.ADAPTERS.values() if b is not a for n in (b.name, *b.aliases)]
    assert not {a.name, *a.aliases} & set(others)


@every
@pytest.mark.parametrize("write", [False, True])
@pytest.mark.parametrize("session", [None, SID])
def test_token_and_prompt_stay_out_of_argv(tmp_path, harness, write, session):
    argv, stdin, env = command(tmp_path, harness, write=write, session_id=session)
    assert "tok-123" not in " ".join(argv) and "secret prompt" not in " ".join(argv)
    assert adapters.get(harness).parser(TurnSpec(harness, "", ".")).duplex or b"secret prompt" in stdin
    assert env["OPENTEAM_CHILD"] == "openteam" and env.get("OPENTEAM_TOKEN") in ("tok-123", None)


@every
def test_a_seat_inherits_nothing_that_changes_the_cli(tmp_path, harness, monkeypatch):
    names = ("SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS", "CLAUDECODE", "CLAUDE_CODE_SESSION_ID")
    for name in names:
        monkeypatch.setenv(name, "parent")
    assert not set(names) & set(command(tmp_path, harness)[2])


@every
def test_read_only_is_set_on_every_turn(tmp_path, harness, monkeypatch):
    """What makes a first turn read-only is there again when the session is resumed, and nothing that only a writer
    gets. The options are found by comparing the two commands, so an adapter cannot forget to name one."""
    monkeypatch.setattr(fence, "_servers", lambda allowed: [])         # the servers of this computer change between two looks
    if adapters.get(harness).read_only_by == "none":
        assert turn(tmp_path, harness)[0].status == "failed"
        return
    first, resumed, writer = (set(command(tmp_path, harness, session_id=s, write=w)[0])
                              for s, w in ((None, False), (SID, False), (None, True)))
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
    assert {"cached", "cost_usd", "cumulative"} <= set(second.usage)
    assert not list((tmp_path / "home" / "run").iterdir())


@every
@pytest.mark.parametrize("directive,status", [("quota", "quota"), ("auth", "auth"), ("crash", "failed"), ("empty", "failed")])
def test_a_failure_is_never_an_answer(tmp_path, harness, directive, status):
    result, _ = turn(tmp_path, harness, f"[[fake {directive}]]")
    assert result.status == status and result.error, result


@every
def test_a_lost_session_is_reported(tmp_path, harness, monkeypatch):
    monkeypatch.setenv("FAKE_CLI", "[[fake lost]]")
    assert turn(tmp_path, harness, session_id=SID)[0].status == "session_lost"
    result, seen = turn(tmp_path, harness, session_id="--my session")
    assert result.status == "session_lost" and "start" not in seen


@every
@pytest.mark.parametrize("error", ["400 messages.3.content.0: Invalid `signature` in `thinking` block", "The file or media data is empty, corrupted, or malformed."])
def test_a_session_that_can_never_go_on_is_lost(tmp_path, harness, error):
    result, _ = turn(tmp_path, harness, f"[[fake error={error}]]", session_id=SID)
    assert result.status == "session_lost" and not result.began
    assert turn(tmp_path, harness, f"[[fake error={error}]]")[0].began, "a new session is not started over without end"


@every
def test_a_missing_tool_server_is_not_hidden(tmp_path, harness):
    result, _ = turn(tmp_path, harness, "[[fake nomcp]]")
    assert result.mcp_connected is not True and (result.status == "failed" or result.mcp_connected is None)


@every
def test_cancel_and_timeout_end_every_process(tmp_path, harness):
    def gone(pid):
        for _ in range(100):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return True
            time.sleep(0.05)
        return False

    cancel = threading.Event()
    threading.Timer(1.5, cancel.set).start()
    result, seen = turn(tmp_path, harness, "[[fake child]][[fake hang]]", cancel=cancel)
    assert result.status == "cancelled" and gone(seen["start"][0]) and gone(int(Path(os.environ["FAKE_STATE"], "child.pid").read_text()))
    result, seen = turn(tmp_path, harness, "[[fake child]][[fake hang]]", timeout_s=1.5)
    assert result.status == "timeout" and gone(seen["start"][0]) and gone(int(Path(os.environ["FAKE_STATE"], "child.pid").read_text()))


@every
def test_models_and_efforts(harness):
    for model in adapters.list_models(harness):
        adapters.validate(harness, model["id"], None)
        for effort in model["efforts"]:
            adapters.validate(harness, model["id"], effort)
    for bad in ("banana", "--flag"):
        with pytest.raises(Invalid):
            adapters.validate(harness, None, bad)
    with pytest.raises(Invalid):
        adapters.validate(harness, "--flag", None)


@every
def test_a_copy_of_a_session_goes_on_from_one_place_under_a_new_id(tmp_path, harness, monkeypatch):
    if adapters.get(harness).forks == "none":
        assert turn(tmp_path, harness, copy_of={"session": SID, "mark": "x", "started": 1, "ended": 2})[0].status == "session_lost"
        return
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


@every
def test_accounts(tmp_path, harness):
    (tmp_path / "home" / "config.toml").write_text(f'[accounts.{harness}]\nwork = "{tmp_path}/login"\n')
    a = adapters.get(harness)
    if a.account_var:
        assert command(tmp_path, harness, account="work")[2][a.account_var] == f"{tmp_path}/login"
        assert a.client_env("/x")[a.account_var] == "/x" and a.account_var not in a.client_env(None)
    else:
        with pytest.raises(Invalid):
            command(tmp_path, harness, account="work")


@every
def test_registration_and_sign_in(harness):
    a = adapters.get(harness)
    ours = a.registration("openteam", ["/bin/python", "/bin/openteam", "stdio"], ["OPENTEAM_PORT=1"])
    assert ours.add[-3:] == ["/bin/python", "/bin/openteam", "stdio"] and {"openteam", "OPENTEAM_PORT=1"} <= set(ours.add)
    assert "openteam" in ours.remove and (ours.listed or "openteam" in ours.check)
    good, text, fix = install._signed_in(harness, None)
    assert good is (True if a.login_check else None) and harness in text and a.login in fix
