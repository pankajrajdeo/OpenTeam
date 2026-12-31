"""Logins, limits and what OpenTeam used, with the fake CLIs. No network, no model, no real login."""
import json
import os
import stat
import subprocess
import time
from pathlib import Path

import pytest
from stage import until

from openteam.agents import accounts, adapters
from openteam.engine.core import Core
from openteam.engine.db import DB
from openteam.engine.scheduler import Scheduler
from openteam.system import config, routes
from openteam.system.callers import Principal, Refused
from openteam.system.redact import redact

WEB = Principal("web")


@pytest.fixture
def core(tmp_path, monkeypatch):
    for name in ("home", "user", "repo"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "user"))
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "log"))
    for name in list(os.environ):
        if name.startswith(("ANTHROPIC_", "AWS_", "CLAUDE_", "CODEX_HOME")):
            monkeypatch.delenv(name)
    monkeypatch.setattr(adapters, "_available", (0.0, {}))
    core = Core(DB(tmp_path / "home" / "openteam.db"))
    core.tmp = tmp_path
    scheduler = Scheduler(core, "http://127.0.0.1:1/mcp")
    scheduler.start()
    yield core
    scheduler.stop()
    core.accounts.cancel()
    until(lambda: core.accounts.reader is None)


def route(core, method, path, **args):
    function, _, here, groups = routes.find(method, path)
    assert here or path == "/api/usage"
    return function(routes.Call(None, core, WEB, args), *groups)


def usage(core):
    core.accounts.overview()
    until(lambda: not core.accounts.pending)
    return {h["name"]: h for h in core.accounts.overview()["harnesses"]}


def turns(core):
    log = core.tmp / "log"
    return [json.loads(line) for line in log.read_text().splitlines() if '"stdin": ""' not in line] if log.exists() else []


def say(core, text, ref="web:a", **more):
    room = core.say_in_thread(WEB, origin_ref=ref, text=text, **more)["room"]
    until(lambda: core.room(WEB, room)["runs"][-1]["state"] not in ("queued", "running"))
    return core.room(WEB, room)


def login(core, name="work", harness="claude", **more):
    started = route(core, "POST", "/api/logins", harness=harness, name=name, **more)
    if started["state"] == "waiting" and harness == "claude":
        until(lambda: core.accounts.progress()["paste"])
        route(core, "POST", "/api/logins/code", code="good")
    until(lambda: core.accounts.progress()["state"] != "waiting")
    return started


def test_the_limits_of_each_cli_are_read_and_nothing_personal_goes_with_them(core, monkeypatch):
    (core.tmp / "user" / "fake-account").write_text("someone@example.com")
    found = usage(core)
    assert [w["name"] for w in found["claude"]["logins"][0]["limits"]["windows"]] == ["5 hours", "Week"]
    assert found["claude"]["tight"]["used"] == 41 and found["codex"]["tight"]["name"] == "5 hours"
    assert found["antigravity"]["tight"]["name"] == "5 hours, Gemini" and found["antigravity"]["one_login"]
    assert "@" not in json.dumps(found) and str(core.tmp) not in json.dumps(found)
    # asked again only after five minutes
    monkeypatch.setenv("FAKE_USED", "90")
    assert usage(core)["claude"]["tight"]["used"] == 41
    core.accounts.tried.clear()
    assert usage(core)["claude"]["tight"]["used"] == 90


def test_a_limit_that_an_event_says_was_hit_names_who_cannot_work_until_when(core):
    core.save_member(WEB, name="Ada", harness="claude")
    usage(core)
    reset = int(time.time()) + 3600
    accounts.seen(core, "claude", None, {"type": "rate_limit_event", "rate_limit_info": {
        "status": "rejected", "rateLimitType": "five_hour", "resetsAt": reset,
        "unifiedWindows": {"five_hour": {"utilization": 1.02, "resetsAt": reset}}}})
    claude = usage(core)["claude"]
    assert claude["hit"] == {"at": claude["hit"]["at"], "until": reset, "window": "5 hours"}
    assert claude["tight"]["used"] == 100 and claude["logins"][0]["members"] == ["Ada"]
    assert [w["name"] for w in claude["logins"][0]["limits"]["windows"]] == ["5 hours", "Week"]   # the other one stays
    accounts.seen(core, "codex", None, {"rateLimits": {"primary": {"usedPercent": 63, "windowDurationMins": 300, "resetsAt": reset}}})
    accounts.seen(core, "codex", None, {"type": "turn.started"})
    assert usage(core)["codex"]["tight"]["used"] == 63
    # an event belongs to the login its turn ran under, not to whatever is the default now
    config.path().write_text('[accounts.codex]\nwork = "/nowhere"\n')
    route(core, "POST", "/api/logins/default", harness="codex", account="work")
    accounts.seen(core, "codex", None, {"rateLimits": {"primary": {"usedPercent": 70, "windowDurationMins": 300, "resetsAt": reset}}})
    assert core.accounts.record("codex", None)["windows"][0]["used"] == 70 and not core.accounts.record("codex", "work")


def test_a_turn_that_hits_the_limit_is_marked_and_a_later_good_one_clears_it(core):
    say(core, "[[fake quota]]", to=["claude"])
    assert usage(core)["claude"]["hit"]
    say(core, "again", ref="web:b", to=["claude"])
    assert not usage(core)["claude"]["hit"]


def test_members_without_a_login_of_their_own_follow_the_crews_and_a_change_starts_a_new_session(core):
    login(core)
    folder = config.home() / "logins" / "claude" / "work"
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    say(core, "first", to=["claude"])
    assert "CLAUDE_CONFIG_DIR" not in turns(core)[-1]["env"]
    route(core, "POST", "/api/logins/default", harness="claude", account="work")
    room = say(core, "second", to=["claude"])
    assert turns(core)[-1]["env"]["CLAUDE_CONFIG_DIR"] == str(folder) and "--resume" not in turns(core)[-1]["argv"]
    assert any("account, folder or sub-agents changed" in m["text"] for m in room["messages"])
    say(core, "third", to=["claude"])
    assert "--resume" in turns(core)[-1]["argv"]                                   # the same login: the same session
    core.save_member(WEB, name="Old", harness="claude", account="main")          # a member can keep the usual one
    say(core, "fourth", ref="web:b", to=["Old"])
    assert "CLAUDE_CONFIG_DIR" not in turns(core)[-1]["env"]


def test_who_pays_never_comes_from_variables_that_happen_to_be_set(core, monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK", "AWS_BEARER_TOKEN_BEDROCK", "AWS_PROFILE"):
        monkeypatch.setenv(name, "stray")
    say(core, "hello", to=["claude"])
    env = turns(core)[-1]["env"]
    assert not [k for k in env if k.startswith(("ANTHROPIC_", "AWS_", "CLAUDE_CODE_USE_"))]


def test_a_company_cloud_login_has_its_own_settings_and_its_key_is_never_shown(core, monkeypatch):
    monkeypatch.setenv("AWS_PROFILE", "stray")
    key = "ABSK" + "a1B2c3D4" * 8
    arn = "arn:aws:bedrock:us-east-2:123456789012:application-inference-profile/abc123"
    assert route(core, "POST", "/api/logins", harness="claude", name="company", kind="bedrock", region="us-east-2",
                 refresh="aws sso login --profile work", models={"sonnet": arn, "haiku": "us.anthropic.claude-haiku"},
                 keys={"AWS_BEARER_TOKEN_BEDROCK": key, "PATH": "/nowhere"})["state"] == "done"
    keys = config.home() / "logins" / "claude" / "company" / "keys.json"
    assert stat.S_IMODE(keys.stat().st_mode) == 0o600 and "PATH" not in keys.read_text()
    core.save_member(WEB, name="Bo", harness="claude", account="company", model=arn)
    say(core, "[[fake answer=ok]]", to=["Bo"])
    turn = turns(core)[-1]
    env, argv = turn["env"], turn["argv"]
    assert env["CLAUDE_CODE_USE_BEDROCK"] == "1" and env["AWS_REGION"] == "us-east-2" and env["AWS_BEARER_TOKEN_BEDROCK"] == key
    assert env["ANTHROPIC_DEFAULT_SONNET_MODEL"] == arn and "AWS_PROFILE" not in env and env["CLAUDE_CONFIG_DIR"] == str(keys.parent)
    assert json.loads(argv[argv.index("--settings") + 1]) == {"awsAuthRefresh": "aws sso login --profile work"}
    assert argv[argv.index("--model") + 1] == arn and not any(key in a for a in argv)
    for answer in (route(core, "GET", "/api/logins"), core.accounts.overview(), core.models(WEB, "claude")):
        assert key not in json.dumps(answer)
    assert key not in redact(f"the key is {key}")
    company = usage(core)["claude"]["logins"][1]
    assert company["limits"] is None and company["spent"]["today"]["turns"] == 1 and company["spent"]["month"]["cost_usd"] == 0.01
    # a throttling answer is not a used-up plan
    room = say(core, "[[fake error=429 ThrottlingException: Too many requests]]", ref="web:b", to=["Bo"])
    assert "slowing requests down" in room["runs"][-1]["error"] and "quota" not in room["runs"][-1]["error"]
    assert not usage(core)["claude"]["hit"]
    seat = adapters.TurnSpec("claude", "p", str(core.tmp), web=True, account="company")
    argv = adapters.get("claude").build(seat, core.tmp)[0]
    assert "WebFetch" in argv[argv.index("--tools") + 1] and "WebSearch" not in " ".join(argv)


def test_checking_a_cloud_login_says_in_plain_words_what_is_wrong(core, monkeypatch):
    route(core, "POST", "/api/logins", harness="claude", name="company", kind="bedrock", region="eu-west-1", models={"haiku": "eu.anthropic.h"})
    good = route(core, "POST", "/api/logins/check", harness="claude", account="company")
    assert good["ok"] and good["model"] == "eu.anthropic.h"
    for said, problem in (("ExpiredTokenException: The security token included in the request is expired", "expired"),
                          ("AccessDeniedException: You don't have access to the model with the specified model ID", "access"),
                          ("Invocation with on-demand throughput isn't supported", "model"),
                          ("getaddrinfo ENOTFOUND bedrock-runtime.xx.amazonaws.com", "region"),
                          ("ThrottlingException", "throttled")):
        monkeypatch.setenv("FAKE_CLI", f"[[fake error={said}]]")
        assert route(core, "POST", "/api/logins/check", harness="claude", account="company")["problem"] == problem


def test_settings_that_work_in_the_terminal_are_taken_over_only_when_asked(core):
    folder = core.tmp / "user" / ".claude"
    folder.mkdir()
    (folder / "settings.json").write_text(json.dumps({"awsAuthRefresh": "aws sso login", "env": {
        "CLAUDE_CODE_USE_BEDROCK": "1", "AWS_REGION": "us-west-2", "ANTHROPIC_DEFAULT_OPUS_MODEL": "us.anthropic.o",
        "AWS_BEARER_TOKEN_BEDROCK": "secret-value", "OTHER": "x"}}))
    assert route(core, "GET", "/api/logins")["settings"] == ["~/.claude"]
    found = route(core, "POST", "/api/logins/takeover", folder="~/.claude")
    assert found["keys"] == ["AWS_BEARER_TOKEN_BEDROCK"] and "secret-value" not in json.dumps(found)
    assert found["region"] == "us-west-2" and found["models"] == {"opus": "us.anthropic.o"}
    route(core, "POST", "/api/logins", harness="claude", name="company", takeover="~/.claude")
    env = adapters.get("claude").login_env(core.accounts.entry("claude", "company"))
    assert env["AWS_BEARER_TOKEN_BEDROCK"] == "secret-value" and "OTHER" not in env


def test_a_login_waits_for_its_code_and_a_wrong_or_cancelled_one_leaves_nothing(core, monkeypatch):
    route(core, "POST", "/api/logins", harness="claude", name="work", way="sso")
    until(lambda: core.accounts.progress()["paste"])
    assert core.accounts.progress()["url"] == "https://claude.example/oauth?state=abc"
    with pytest.raises(Refused, match="Another login"):
        route(core, "POST", "/api/logins", harness="codex", name="two")
    route(core, "POST", "/api/logins/code", code="bad")
    until(lambda: core.accounts.progress()["state"] != "waiting")
    assert core.accounts.progress()["state"] == "failed" and "not accepted" in core.accounts.progress()["message"]
    assert not (config.home() / "logins" / "claude" / "work").exists() and "claude" not in config.load()["accounts"]

    monkeypatch.setenv("FAKE_LOGIN_S", "hang")
    route(core, "POST", "/api/logins", harness="codex", name="other", way="device")
    until(lambda: core.accounts.progress()["code"])
    assert core.accounts.progress()["code"] == "ABCD-12345"
    assert route(core, "POST", "/api/logins/cancel")["state"] == "cancelled"
    until(lambda: not (config.home() / "logins" / "codex" / "other").exists())

    monkeypatch.setenv("FAKE_LOGIN_S", "0")
    login(core, "second", "codex")
    assert core.accounts.progress()["state"] == "done"
    folder = config.home() / "logins" / "codex" / "second"
    assert 'cli_auth_credentials_store = "file"' in (folder / "config.toml").read_text()


def test_logins_found_here_can_be_used_and_only_openteams_own_folders_are_deleted(core):
    theirs = core.tmp / "user" / ".codex-personal"
    theirs.mkdir()
    (theirs / "auth.json").write_text("{}")
    (core.tmp / "user" / ".claude-empty").mkdir()
    listed = {h["name"]: h for h in route(core, "GET", "/api/logins")["harnesses"]}
    assert listed["codex"]["found"] == [{"folder": "~/.codex-personal", "name": "personal"}] and listed["claude"]["found"] == []
    assert listed["antigravity"]["by_hand"][0].endswith(" logout") and not listed["antigravity"]["several"]
    route(core, "POST", "/api/logins/use", harness="codex", folder="~/.codex-personal")
    with pytest.raises(Refused, match="outside OpenTeam"):
        route(core, "POST", "/api/logins/again", harness="codex", account="personal")
    core.save_member(WEB, name="Cy", harness="codex", account="personal")
    route(core, "POST", "/api/logins/default", harness="codex", account="personal")
    route(core, "POST", "/api/logins/remove", harness="codex", account="personal")
    assert (theirs / "auth.json").exists() and core.members()[0]["account"] is None and core.accounts.default("codex") is None
    login(core)
    say(core, "with it", to=["claude"], ref="web:w")
    core.db.run("UPDATE seats SET account='work' WHERE harness='claude'")
    route(core, "POST", "/api/logins/remove", harness="claude", account="work")
    assert say(core, "without it", to=["claude"], ref="web:w")["runs"][-1]["state"] == "done"
    assert not (config.home() / "logins" / "claude" / "work").exists()
    config.path().write_text('[accounts.claude]\nfixed = "/somewhere"\n')
    with pytest.raises(Refused, match="config.toml"):
        route(core, "POST", "/api/logins/remove", harness="claude", account="fixed")


def test_every_change_to_logins_is_for_this_computer_only():
    paths = ["/api/logins", "/api/logins/flow", *(f"/api/logins{p}" for p in (
        "", "/again", "/code", "/cancel", "/remove", "/use", "/default", "/check", "/takeover"))]
    for method, path in [("GET", p) for p in paths[:2]] + [("POST", p) for p in paths[2:]]:
        function, scopes, here, _ = routes.find(method, path)
        assert here and scopes == ("web",), path


def test_what_openteam_used_is_counted_by_day_and_member(core):
    core.save_member(WEB, name="Ada", harness="claude")
    say(core, "one", to=["Ada"])
    say(core, "two", ref="web:b", to=["codex"])
    history = core.accounts.overview()["history"]
    assert len(history["days"]) == 14 and history["days"][-1]["runs"] == 2 and history["days"][-1]["input"] == 200
    assert {(m["name"], m["harness"], m["turns"]) for m in history["members"]} == {("Ada", "claude", 1), ("codex", "codex", 1)}


@pytest.mark.parametrize("harness", ["claude", "codex", "antigravity"])
def test_a_check_of_the_sign_in_that_takes_too_long_is_not_signed_out(core, harness, monkeypatch):
    def slow(argv, **_):
        raise subprocess.TimeoutExpired(argv, 30)
    before = core.accounts.identity(harness, None)
    assert before["signed_in"]
    monkeypatch.setattr(adapters.base.subprocess, "run", slow)
    core.accounts.known[harness, None] = (0, before)       # long ago, so it is asked again
    assert core.accounts.identity(harness, None) == before
    core.accounts.known.clear()
    assert core.accounts.identity(harness, None)["signed_in"] is None
