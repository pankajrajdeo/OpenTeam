"""The Teams door against a stand-in for Microsoft's SDK and a stand-in for /api."""
import os
import re
import stat
import sys
import threading
import time
from pathlib import Path

import pytest

from crewroom import door, teams
from fake_api import FakeApi
from fake_teams import APP, CHAT, SERVICE, TENANT, USER, FakeTeams, HTTPStatusError, NegotiateError
from stage import until

SECRET = "sk-ant-" + "a1B2" * 10


@pytest.fixture(params=[True, False], ids=["threads", "flat"])
def anywhere(request, tmp_path, monkeypatch):
    """A linked bot, in a chat with threads and in one without."""
    yield from make_world(tmp_path, monkeypatch, request.param)


@pytest.fixture
def world(tmp_path, monkeypatch):
    yield from make_world(tmp_path, monkeypatch, True)


@pytest.fixture
def flat(tmp_path, monkeypatch):
    yield from make_world(tmp_path, monkeypatch, False)


def make_world(tmp_path, monkeypatch, threads):
    fake, api = FakeTeams(threads), FakeApi("teams")
    monkeypatch.setenv("CREWROOM_HOME", str(tmp_path))
    monkeypatch.setenv("CREWROOM_URL", api.url)
    monkeypatch.delenv("CREWROOM_TOKEN", raising=False)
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


# ---- a conversation

def test_whole_conversation(anywhere):
    fake, api, bot = anywhere
    first = send(fake, bot, "my-app: why does the login test fail?")
    ref = f"{CHAT};messageid={first}"
    assert api.bodies("/thread") == [{"text": "why does the login test fail?", "project": "my-app", "origin_ref": ref,
                                     "request_id": f"teams:{CHAT}:{first}"}]
    assert fake.from_bot() == ["Working in `my-app`.  \n• lead (codex m1): running  "]
    api.set("r1", "needs_input", "question", "Which login page?")
    bot.step(0)
    assert fake.from_bot() == ["Waiting for your answer.  \n• lead (codex m1): done  ", "Which login page?  \n\n_Reply to answer._  "]
    thread = first if fake.threads else None
    assert [m.thread for m in fake.messages if m.bot] == [thread, thread]

    send(fake, bot, "The admin one", thread)
    assert api.bodies("/thread")[1]["origin_ref"] == ref and len(fake.from_bot()) == 3
    api.set("r1", "done", "result", "## Cause\n**Expired** fixture in `login.py:12`")
    bot.step(0)
    assert fake.from_bot()[3] == "## Cause  \n**Expired** fixture in `login.py:12`  "
    assert api.deliveries[-1]["state"] == "sent" and api.deliveries[-1]["remote_id"].startswith(f"{CHAT};messageid=")
    api.start("r1")
    api.set("r1", "failed", "failure", "The usage limit was reached.")
    bot.step(0)
    assert fake.from_bot()[-1] == "**This did not finish.**  \nThe usage limit was reached.  "
    assert teams._load()["progress"] == {} and len(api.rooms) == 1


def test_every_top_level_message_is_a_conversation_where_there_are_threads(world):
    fake, api, bot = world
    one, two = send(fake, bot, "first task"), send(fake, bot, "second task")
    assert len(api.rooms) == 2
    send(fake, bot, "stop", two)
    assert api.rooms["r2"]["runs"][-1]["state"] == "cancelled" and api.rooms["r1"]["runs"][-1]["state"] == "running"
    bot.step(0)
    assert fake.from_bot(two)[-1] == "Stopped.  " and "Stopped." not in fake.from_bot(one)[-1]
    assert "first task" in fake.from_bot(send(fake, bot, "status"))[0]
    assert fake.from_bot(send(fake, bot, "rooms")) == ["• first task: running  \n• second task: cancelled  "]


def test_a_chat_without_threads_is_one_conversation_until_a_new_one_starts(flat):
    fake, api, bot = flat
    send(fake, bot, "first task")
    send(fake, bot, "also the docs folder")
    assert len(api.rooms) == 1 and len(fake.from_bot()) == 1      # it goes on; the busy room keeps its progress message
    old = next(m.id for m in fake.messages if m.bot)
    send(fake, bot, "docs: is it complete?")
    assert len(api.rooms) == 2 and api.bodies("/thread")[-1]["project"] == "docs"
    send(fake, bot, "status")
    assert "docs" in fake.from_bot()[-1] and "first" not in fake.from_bot()[-1]
    send(fake, bot, "and the first one?", quote=old)
    assert api.bodies("/thread")[-1]["origin_ref"] == api.rooms["r1"]["origin_ref"]
    send(fake, bot, "go on")                                      # the quoted conversation is the current one now
    assert api.bodies("/thread")[-1]["origin_ref"] == api.rooms["r1"]["origin_ref"] and len(api.rooms) == 2


def test_project_starts_a_new_conversation_in_it(anywhere):
    fake, api, bot = anywhere
    send(fake, bot, "hello")
    send(fake, bot, "project nope")
    assert "There is no project `nope`. Projects: my-app, docs." in fake.from_bot()[-1]
    send(fake, bot, "Project MY-APP")
    assert "work in the project `my-app`" in fake.from_bot()[-1] and len(api.bodies("/thread")) == 1
    send(fake, bot, "look at the tests")
    assert api.bodies("/thread")[-1]["project"] == "my-app" and len(api.rooms) == 2
    send(fake, bot, "project none")
    send(fake, bot, "just a question")
    assert "project" not in api.bodies("/thread")[-1] and len(api.rooms) == 3


def test_commands_and_names(world):
    fake, api, bot = world
    help_text = "".join(fake.from_bot(send(fake, bot, "Help")))
    for said in ("Reply to go on", "public preview", "asleep, off or offline is not delivered later", "work or school account"):
        assert said in help_text
    assert fake.from_bot(send(fake, bot, "projects")) == ["• `my-app`  \n• `docs`  "]
    assert fake.from_bot(send(fake, bot, "stop")) == ["Nothing is running.  "]
    assert "There is no `@bob` here" in fake.from_bot(send(fake, bot, "@bob what do you think?"))[0]
    send(fake, bot, "@codex and @gemini, is it safe?")
    assert api.bodies("/thread")[-1]["to"] == ["codex", "antigravity"]
    send(fake, bot, "@crew what now?")
    assert api.bodies("/thread")[-1]["to"] == ["crew"]


def test_what_a_message_says(world):
    fake, _, _ = world
    mention = teams_mention("28:b", "<at>Crewroom</at>")
    assert teams._plain(fake.write("<at>Crewroom</at>&nbsp;hello\xa0you", entities=[mention])) == "@crew hello you"
    assert teams._plain(fake.write("ask <at>Codex Smith</at>", entities=[teams_mention("29:x", "<at>Codex Smith</at>")])) == "ask (a person)"
    assert teams._plain(fake.write('<quoted messageId="17"/> go on')) == "go on"


def teams_mention(who, text):
    from types import SimpleNamespace as Obj
    return Obj(type="mention", text=text, mentioned=Obj(id=who))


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


def test_a_message_that_comes_twice_runs_once(world):
    fake, api, bot = world
    activity = fake.write("a task")
    for _ in range(2):
        fake.push(activity)
        bot.step(0.01)
    assert len(api.bodies("/thread")) == 1


def test_files_are_not_read(world):
    fake, api, bot = world
    said = fake.from_bot(send(fake, bot, "look at this", files=["application/vnd.microsoft.teams.file.download.info"]))
    assert said == ["I read text only and ignored that file. Send the task as text.  "] and api.posts == []


def test_nothing_happens_while_it_is_off(world):
    fake, api, bot = world
    teams.off()
    send(fake, bot, "do something")
    assert api.posts == [] and fake.from_bot() == []


def test_a_refusal_and_a_silent_daemon_are_told(world, monkeypatch):
    fake, api, bot = world
    monkeypatch.setattr(door.time, "sleep", lambda s: None)
    api.refuse = {"code": "limit", "message": "Teams may start 40 runs a day, and they are used up.", "next": "Raise it."}
    assert fake.from_bot(send(fake, bot, "go")) == ["Teams may start 40 runs a day, and they are used up.  \nRaise it.  "]
    api.refuse, api.down = None, True
    assert "is not answering" in fake.from_bot(send(fake, bot, "go"))[0]


# ---- what goes out

def test_a_member_speaks_under_its_name(world):
    fake, api, bot = world
    thread = send(fake, bot, "a task")
    api.said("r1", "codex", "Yes, see a.py:3.")
    bot.step(0)
    assert fake.from_bot(thread)[-1] == "**codex**  \n\nYes, see a.py:3.  "


def test_a_secret_is_held_back(world):
    fake, api, bot = world
    thread = send(fake, bot, "a task")
    api.set("r1", "done", "result", f"the key is {SECRET}")
    bot.step(0)
    assert "held back" in fake.from_bot(thread)[-1] and SECRET not in str(fake.messages)


def test_a_shared_room_opens_at_the_top_and_is_continued(anywhere):
    fake, api, bot = anywhere
    room = api.room(None, name="Fix the parser")
    api.start(room)
    api.deliver(room, "result", "All good.")
    api.deliver(room, "result", "One more thing.")
    bot.step(0)
    bot.step(0)
    opened, more = [m for m in fake.messages if m.bot]
    assert opened.text == "**Fix the parser**  \nAll good.  " and opened.thread is None
    assert more.thread == (opened.id if fake.threads else None)
    assert api.rooms[room]["origin_ref"] == f"{CHAT};messageid={opened.id}"
    send(fake, bot, "go on", **({"thread": opened.id} if fake.threads else {"quote": opened.id}))
    assert api.bodies("/say") == [] and api.bodies("/thread")[-1]["origin_ref"] == api.rooms[room]["origin_ref"]


def test_threads_that_teams_names_but_refuses(world):
    fake, api, bot = world
    bot.connection.app.reply = lambda chat, thread, message, service_url=None: refuse_threads()
    send(fake, bot, "a task")
    assert fake.from_bot() and teams._load()["flat"] == "refused"
    send(fake, bot, "more of it")
    assert len(api.rooms) == 1
    del bot.connection.app.reply
    send(fake, bot, "here is a thread", next(m.id for m in fake.messages if not m.bot))      # the account got threads
    assert teams._load()["flat"] is None


async def refuse_threads():
    raise HTTPStatusError(400, "Reply chains is not allowed in this thread type.")


def test_a_reply_that_broke_off(world):
    fake, api, bot = world
    thread = send(fake, bot, "a task")
    api.set("r1", "done", "result", "The answer.")
    bot.step(0)
    fake.fail = [HTTPStatusError(429, headers={"Retry-After": "7"})]
    api.deliver("r1", "result", "Second.")
    bot.step(0)
    assert api.deliveries[-1]["state"] == "pending" and 5 < bot.quiet_until - time.time() < 8
    bot.quiet_until = 0
    bot.step(0)
    assert fake.from_bot(thread)[-1] == "Second.  "                     # surely not posted before, so no word about it
    fake.fail = ["lost"]
    api.deliver("r1", "result", "Third.")
    bot.step(0)
    bot.quiet_until = 0
    bot.step(0)
    assert fake.from_bot(thread)[-2:] == ["Third.  ", "_You may have this message already._\n\nThird.  "]
    fake.fail = [HTTPStatusError(403), HTTPStatusError(403)]
    api.deliver("r1", "result", "Fourth.")
    bot.step(0)
    assert api.deliveries[-1]["state"] == "failed" and teams._load().get("flat") is None


def test_parts_that_arrived_are_not_posted_again(world, monkeypatch):
    fake, api, bot = world
    monkeypatch.setattr(teams, "PART", 40)
    thread = send(fake, bot, "a task")
    api.set("r1", "done", "result", "the first part, one\nthe second part, two")
    fake.fail = [None, None, HTTPStatusError(503)]                # the progress message, the first part, the second
    bot.step(0)
    bot.quiet_until = 0
    bot.step(0)
    assert [t for t in fake.from_bot(thread) if "first part" in t] == ["the first part, one  "]
    assert "second part" in fake.from_bot(thread)[-1] and api.deliveries[-1]["state"] == "sent"


def test_formatting():
    one = lambda text: teams.to_teams(text)[0]
    assert one("a\nb\n\nc") == "a  \nb  \n\nc  "
    assert one("[docs](https://evil.example/x)") == "docs (https://evil.example/x)  "
    assert one("![a](https://evil.example/pixel.png)") == "a (https://evil.example/pixel.png)  "
    assert one("[docs][1]\n[1]: https://evil.example") == "\\[docs]\\[1]  \n\\[1]: https://evil.example  "
    assert one("<a href='x'>a</a> & $HOME $x") == "&lt;a href='x'>a&lt;/a> &amp; \\$HOME \\$x  "
    assert one("- [ ] open\n- [x] done") == "- [ ] open  \n- [x] done  "
    assert one("run `a[i](b) < $c` now") == "run `a[i](b) < $c` now  "
    assert one("```python\nif a < b[0]:\n```\nend") == "```\nif a < b[0]:\n```\nend  "
    # where Teams may see text and we saw code, a link still cannot hide its target
    assert "](" not in one("a ` b\nc ` [x](https://evil.example) ` d") and "](" not in one("```\n[x](//evil.example)\n```")
    assert "\n[x]:" not in one("```\n[x]: https://evil.example\n```")
    long = teams.to_teams("```\n" + "x = 1\n" * 20_000 + "```")
    assert len(long) == teams.PARTS and all(p.count("```") == 2 for p in long) and "Shortened" in long[-1]
    assert max(len(p) for p in long) < teams.PART + 200


# ---- setup, status and the process

def test_the_guide_has_the_text_for_the_administrator():
    guide = (Path(__file__).parent.parent / "docs/TEAMS.md").read_text()
    assert teams.ADMIN in re.sub(r"^> ?", "", guide, flags=re.M)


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
    code, out = run_setup(monkeypatch, capsys, fake)
    for said in ("public preview", "not delivered later", "teams app create --name Crewroom --messaging-mode socket", "Upload custom apps",
                 "register one Microsoft Entra application", "*.service.signalr.net"):
        assert said in out
    file = teams._store.path(".json")
    assert stat.S_IMODE(file.stat().st_mode) == 0o600 and code not in file.read_text() and teams._load()["tenant_id"] == TENANT
    bot.connection.stop()
    bot = new_bot(fake)
    send(fake, bot, "link AAAA-AAAA", user="someone")             # a code is waiting, so a wrong one is answered
    assert "not valid" in fake.from_bot()[-1]
    send(fake, bot, f"link {code}", tenant="other")
    assert not teams._load()["link"]
    send(fake, bot, f"Link {code.lower()}")
    assert "Linked. Only you can use me." in fake.from_bot()[-1] and teams._load()["link"]["user"] == USER
    send(fake, bot, f"link {code}", user="someone")
    assert teams._load()["link"]["user"] == USER                  # it works once
    run_setup(monkeypatch, capsys, fake, ("", "", ""))            # Enter keeps the values, and the link
    assert teams._load()["link"]["user"] == USER
    other = APP.replace("3", "4")
    run_setup(monkeypatch, capsys, fake, (other, "", ""))         # another bot, another link
    assert teams._load()["link"] is None
    bot.connection.stop()


def test_link_code_expires_and_stops_after_five_tries(world, monkeypatch, capsys):
    fake, _, bot = world
    teams._save(link=None)
    code, _ = run_setup(monkeypatch, capsys, fake)
    bot.connection.stop()
    bot = new_bot(fake)
    for _ in range(5):
        send(fake, bot, "link AAAA-AAAA")
    send(fake, bot, f"link {code}")
    assert not teams._load()["link"]
    code, _ = run_setup(monkeypatch, capsys, fake)
    bot.connection.stop()
    bot = new_bot(fake)
    monkeypatch.setattr(door.time, "time", lambda now=time.time: now() + 601)
    send(fake, bot, f"link {code}")
    assert not teams._load()["link"]
    monkeypatch.undo()
    bot.connection.stop()


def test_setup_refuses_what_does_not_connect(world, monkeypatch, capsys):
    fake, _, _ = world
    os.unlink(teams._store.path(".json"))
    with pytest.raises(SystemExit, match="CLIENT_ID has the form"):
        run_setup(monkeypatch, capsys, fake, ("my app", TENANT, "s"))
    for error, words in ((NegotiateError(403), "refused socket mode"), (ValueError("invalid_client"), "did not accept")):
        fake.refuse = error
        with pytest.raises(SystemExit, match=words):
            run_setup(monkeypatch, capsys, fake)
        assert not teams._load()


def test_run_reconnects_reports_and_stops(world, monkeypatch):
    fake, api, bot = world
    bot.connection.stop()
    monkeypatch.setattr(teams, "_sdk", fake.sdk)
    monkeypatch.setattr(teams, "TICK", 0.02)
    monkeypatch.setattr(teams._serve, "__defaults__", (0.05,))
    fake.refuse, before = NegotiateError(403), fake.starts
    threading.Thread(target=teams.run, daemon=True).start()
    until(lambda: fake.starts > before + 1)                       # it tries again by itself
    assert "refused socket mode" in teams.link_status()["problem"] and teams.link_status()["running"]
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


def test_missing_package_and_old_python(monkeypatch):
    monkeypatch.setitem(sys.modules, "microsoft_teams.api", None)
    with pytest.raises(SystemExit, match=r"crewroom\[teams\]" if sys.version_info >= teams.PYTHON else "needs Python 3.11"):
        teams._sdk()
    monkeypatch.setattr(teams, "PYTHON", (99, 0))
    with pytest.raises(SystemExit, match="needs Python 3.11 or later"):
        teams._sdk()
