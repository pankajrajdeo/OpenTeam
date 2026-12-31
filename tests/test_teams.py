"""The Teams door against a stand-in for Microsoft's SDK and a stand-in for /api."""
import os
import stat
import time

import pytest
from fake_api import FakeApi
from fake_teams import APP, CHAT, SERVICE, TENANT, USER, FakeTeams, HTTPStatusError, NegotiateError
from stage import running, until

from openteam.channels import teams

SECRET = "sk-ant-" + "a1B2" * 10


@pytest.fixture
def world(tmp_path, monkeypatch):
    yield from make_world(tmp_path, monkeypatch, True)


@pytest.fixture
def flat(tmp_path, monkeypatch):
    yield from make_world(tmp_path, monkeypatch, False)


def make_world(tmp_path, monkeypatch, threads):
    fake, api = FakeTeams(threads), FakeApi("teams")
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path))
    monkeypatch.setenv("OPENTEAM_URL", api.url)
    monkeypatch.delenv("OPENTEAM_TOKEN", raising=False)
    monkeypatch.setattr(teams, "EDIT_EVERY", 0)
    (tmp_path / "teams-token").write_text("teams-secret\n")
    link_up()
    bot = new_bot(fake)
    yield fake, api, bot
    bot.connection.stop()
    api.close()


def link_up():
    teams._save(on=True, client_id=APP, tenant_id=TENANT, client_secret="s",
                link={"user": USER, "channel": CHAT, "service_url": SERVICE})


def new_bot(fake):
    bot = teams.Bot()
    bot.connection = teams.Connection(fake.sdk(), APP, TENANT, "s", bot.inbox.put)
    assert bot.connection.up.wait(5)
    return bot


def send(fake, bot, text, thread=None, **more):
    """Deliver one message and let the bot work. Returns its id."""
    activity = fake.write(text, thread, **more)
    fake.push(activity)
    bot.step(0.01)
    return activity.id


def test_a_conversation_from_task_to_answer(world):
    fake, api, bot = world
    first = send(fake, bot, "my-app: why does the login test fail?")
    ref = f"{CHAT};messageid={first}"
    assert api.bodies("/thread") == [{"text": "why does the login test fail?", "project": "my-app", "origin_ref": ref,
                                     "request_id": f"teams:{CHAT}:{first}"}]
    api.set("r1", "needs_input", "question", "Which login page?")
    bot.step(0)
    send(fake, bot, "The admin one", first)
    assert api.bodies("/thread")[1]["origin_ref"] == ref
    api.set("r1", "done", "result", "**Expired** fixture")
    bot.step(0)
    assert fake.from_bot(first)[-1] == "**Expired** fixture  " and api.deliveries[-1]["state"] == "sent"
    api.deliver("r1", "result", f"the key is {SECRET}")
    bot.step(0)
    assert "held back" in fake.from_bot(first)[-1] and SECRET not in str(fake.messages)


def test_what_an_agent_writes_hides_no_link_and_loads_no_picture():
    one = lambda text: teams.to_teams(text)[0]
    assert one("[docs](https://evil.example/x)") == "docs (https://evil.example/x)  "
    assert one("![a](https://evil.example/pixel.png)") == "a (https://evil.example/pixel.png)  "
    assert one("<a href='x'>a</a>") == "&lt;a href='x'>a&lt;/a>  "
    # where Teams may see text and we saw code, a link still cannot hide its target
    assert "](" not in one("a ` b\nc ` [x](https://evil.example) ` d") and "](" not in one("```\n[x](//evil.example)\n```")
    assert "\n[x]:" not in one("```\n[x]: https://evil.example\n```")


def test_a_chat_without_threads_is_one_conversation(flat):
    fake, api, bot = flat
    send(fake, bot, "first task")
    send(fake, bot, "also the docs folder")
    assert len(api.rooms) == 1
    old = next(m.id for m in fake.messages if m.bot)
    send(fake, bot, "docs: is it complete?")
    assert len(api.rooms) == 2 and api.bodies("/thread")[-1]["project"] == "docs"
    send(fake, bot, "and the first one?", quote=old)
    assert api.bodies("/thread")[-1]["origin_ref"] == api.rooms["r1"]["origin_ref"]


# ---- who may speak

def test_only_the_linked_person_in_the_one_to_one_chat(world):
    fake, api, bot = world
    for more in ({"user": "someone"}, {"tenant": "other"}, {"kind": "groupChat"}, {"kind": "channel"}, {"user": None},
                 {"service_url": "http://smba.example/"}, {"service_url": None}):
        send(fake, bot, "do something", **more)
    odd = fake.write("do something")
    odd.channel_data.tenant.id = "other"                          # the two places must agree
    fake.push(odd)
    bot.step(0)
    send(fake, bot, "link ABCD-EFGH", user="someone")
    assert api.posts == [] and fake.from_bot() == []


# ---- nothing lost, nothing twice

def test_a_post_that_fails_is_not_lost_or_repeated(world, monkeypatch):
    fake, api, bot = world
    activity = fake.write("a task")
    for _ in range(2):                                          # a message that comes twice runs once
        fake.push(activity)
        bot.step(0.01)
    assert len(api.bodies("/thread")) == 1
    thread = activity.id
    monkeypatch.setattr(teams, "PART", 40)
    api.set("r1", "done", "result", "the first part, one\nthe second part, two")
    fake.fail = [None, HTTPStatusError(429, headers={"Retry-After": "7"})]      # the first part arrives, the second not
    bot.step(0)
    assert api.deliveries[-1]["state"] == "pending" and 5 < bot.quiet_until - time.time() < 8
    bot.quiet_until = 0
    bot.step(0)
    assert [t for t in fake.from_bot(thread) if "first part" in t] == ["the first part, one  "]
    assert "second part" in fake.from_bot(thread)[-1] and api.deliveries[-1]["state"] == "sent"
    fake.fail = ["lost"]
    api.deliver("r1", "result", "Third.")
    bot.step(0)
    bot.quiet_until = 0
    bot.step(0)
    assert fake.from_bot(thread)[-2:] == ["Third.  ", "_You may have this message already._\n\nThird.  "]
    fake.fail = [HTTPStatusError(403), HTTPStatusError(403)]
    api.deliver("r1", "result", "Fourth.")
    bot.step(0)
    assert api.deliveries[-1]["state"] == "failed"


# ---- setup and the process

def run_setup(monkeypatch, capsys, fake, answers=(APP, TENANT.upper(), "s")):
    answers = iter(answers)
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    monkeypatch.setattr("getpass.getpass", lambda prompt: next(answers))
    monkeypatch.setattr(teams, "_sdk", fake.sdk)
    teams.setup()
    out = capsys.readouterr().out
    return out.split("   link ")[1].split()[0], out


def test_setup_and_link(world, monkeypatch, capsys):
    fake, api, bot = world
    os.unlink(teams._store.path(".json"))
    fake.refuse = NegotiateError(403)
    with pytest.raises(SystemExit, match="refused socket mode"):     # what does not connect is not saved
        run_setup(monkeypatch, capsys, fake)
    assert not teams._load()
    fake.refuse = None
    code, _ = run_setup(monkeypatch, capsys, fake)
    file = teams._store.path(".json")
    assert stat.S_IMODE(file.stat().st_mode) == 0o600 and code not in file.read_text()
    bot.connection.stop()
    bot = new_bot(fake)
    send(fake, bot, f"link {code}", tenant="other")
    assert not teams._load()["link"]
    send(fake, bot, f"Link {code.lower()}")
    assert teams._load()["link"]["user"] == USER
    send(fake, bot, f"link {code}", user="someone")
    assert teams._load()["link"]["user"] == USER                  # it works once
    run_setup(monkeypatch, capsys, fake, (APP.replace("3", "4"), "", ""))      # another bot, another link
    assert teams._load()["link"] is None
    bot.connection.stop()


def test_run_reconnects_reports_and_stops(world, monkeypatch):
    fake, api, bot = world
    bot.connection.stop()
    monkeypatch.setattr(teams, "_sdk", fake.sdk)
    monkeypatch.setattr(teams, "TICK", 0.02)
    monkeypatch.setattr(teams._serve, "__defaults__", (0.05,))
    fake.refuse, before = NegotiateError(403), fake.starts
    with running(teams):
        until(lambda: fake.starts > before + 1)                       # it tries again by itself
        until(lambda: "refused socket mode" in (teams.link_status()["problem"] or ""))     # between two tries it says "Connecting"
        assert teams.link_status()["running"]
        with pytest.raises(SystemExit, match="already running"):
            teams.run()
        fake.refuse = None
        until(lambda: teams.link_status()["problem"] is None)
        fake.push(fake.write("a task"))
        until(lambda: api.bodies("/thread"))
        fake.drop()                                                   # the SDK itself brings this one back
        until(lambda: teams.link_status()["problem"])
        starts = fake.starts
        fake.drop(terminal=True)                                      # and gives this one up
        until(lambda: fake.starts > starts and teams.link_status()["problem"] is None)
        teams.off()
        until(lambda: fake.apps[-1].ended.is_set())
        fake.write("sent while it is off")
        teams.on()
        until(lambda: not fake.apps[-1].ended.is_set())
        assert len(api.bodies("/thread")) == 1
        teams.off()
        until(lambda: fake.apps[-1].ended.is_set())
