"""The Telegram door against a stand-in for Telegram's Bot API and a stand-in for /api."""
import logging
import socket
import stat
import threading
import time
import urllib.error

import pytest
from fake_api import FakeApi
from fake_telegram import BOT, TOKEN, USER, FakeTelegram
from stage import until

from crewroom.channels import door, telegram
from crewroom.system import redact

SECRET = "sk-ant-" + "a1B2" * 10
CHAT = str(USER)


@pytest.fixture
def world(tmp_path, monkeypatch):
    fake, api = FakeTelegram(), FakeApi("telegram")
    monkeypatch.setenv("CREWROOM_HOME", str(tmp_path))
    monkeypatch.setenv("CREWROOM_URL", api.url)
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.delenv("CREWROOM_TOKEN", raising=False)
    monkeypatch.setattr(telegram, "API", fake.url)
    monkeypatch.setattr(telegram, "EDIT_EVERY", 0)
    (tmp_path / "telegram-token").write_text("telegram-secret\n")
    telegram._save(on=True, token=TOKEN, bot_id=BOT, bot="my_crew_bot", since=0, link={"user": USER, "channel": CHAT})
    yield fake, api, telegram.Bot(TOKEN)
    fake.close()
    api.close()


def send(fake, bot, text="", **more):
    """One message from the person, and one turn of the bot. Returns its number."""
    number = fake.write(text, **more)
    bot.step(0)
    return number


def ref(number):
    return f"{CHAT}:{BOT}-{number}"


def due(bot):
    bot.quiet_until = bot.poll_after = 0
    bot.step(0)


# ---- a conversation

def test_whole_conversation(world):
    fake, api, bot = world
    first = send(fake, bot, "my-app: why does the login test fail?")
    assert api.bodies("/thread") == [{"text": "why does the login test fail?", "project": "my-app", "origin_ref": ref(first),
                                     "request_id": f"telegram:{CHAT}:{BOT}-{first}"}]
    assert fake.from_bot() == ["Working in my-app.\n• lead (codex m1): running"] and fake.reactions == [first]
    api.set("r1", "needs_input", "question", "Which login page?")
    bot.step(0)
    assert fake.from_bot() == ["Waiting for your answer.\n• lead (codex m1): done", "Which login page?\n\nReply to answer."]
    assert [m.reply for m in fake.messages] == [first, first] and "<i>Reply to answer.</i>" in fake.messages[1].sent
    send(fake, bot, "The admin one", reply=fake.messages[1].id)
    assert api.bodies("/thread")[1]["origin_ref"] == ref(first) and fake.from_bot()[-1].startswith("Working")
    api.set("r1", "done", "result", "## Cause\n**Expired** fixture in `login.py:12`\n```py\nif a < b & c:\n```")
    bot.step(0)
    assert fake.from_bot()[-1] == "Cause\nExpired fixture in login.py:12\nif a < b & c:"
    assert "<b>Cause</b>" in fake.messages[-1].sent and "<pre>if a &lt; b &amp; c:</pre>" in fake.messages[-1].sent
    assert api.deliveries[-1]["state"] == "sent" and api.deliveries[-1]["remote_id"] == ref(fake.messages[-1].id)
    assert telegram._load()["progress"] == {} and len(api.rooms) == 1


def test_a_reply_or_a_recent_conversation_goes_on(world):
    fake, api, bot = world
    now = int(time.time())
    one = send(fake, bot, "first task", at=now - 10 * 3600)
    send(fake, bot, "and the docs", at=now - 7 * 3600)                 # younger than four hours: it goes on
    two = send(fake, bot, "something else", at=now - 100)              # older: a new one
    send(fake, bot, "more", at=now)
    send(fake, bot, "back to the first", reply=one)
    send(fake, bot, "still the first")                                 # the latest one now
    assert [b["origin_ref"] for b in api.bodies("/thread")] == [ref(one)] * 2 + [ref(two)] * 2 + [ref(one)] * 2
    assert len(api.rooms) == 2
    third = send(fake, bot, "/new a third task")
    fourth = send(fake, bot, "new: docs: a fourth")
    assert [b["origin_ref"] for b in api.bodies("/thread")[-2:]] == [ref(third), ref(fourth)]
    assert api.bodies("/thread")[-1]["project"] == "docs" and api.bodies("/thread")[-2]["text"] == "a third task"
    send(fake, bot, "/new")
    assert "starts a new conversation" in fake.from_bot()[-1]
    fifth = send(fake, bot, "a fifth")
    assert api.bodies("/thread")[-1]["origin_ref"] == ref(fifth)
    sixth = send(fake, bot, "my-app: a sixth")                         # a project by name starts one too
    assert api.bodies("/thread")[-1]["origin_ref"] == ref(sixth)


def test_commands(world):
    fake, api, bot = world
    assert send(fake, bot, "/help") and fake.from_bot()[-1].startswith("Send me a task.")
    send(fake, bot, "/start")
    assert fake.from_bot()[-1].startswith("Send me a task.")
    send(fake, bot, "/projects")
    assert fake.from_bot()[-1] == "• my-app\n• docs"
    send(fake, bot, "/frobnicate now")
    assert "I do not know /frobnicate" in fake.from_bot()[-1]
    one, two = send(fake, bot, "/new first task"), send(fake, bot, "/new second task")
    send(fake, bot, "/stop")
    assert "2 rooms are running" in fake.from_bot()[-1] and "reply /stop" in fake.from_bot()[-1]
    send(fake, bot, "/status@my_crew_bot")
    assert "first task" in fake.from_bot()[-1] and "second task" in fake.from_bot()[-1]
    send(fake, bot, "/status", reply=two)
    assert "first task" not in fake.from_bot()[-1]
    send(fake, bot, "/stop", reply=two)
    assert api.rooms["r2"]["runs"][-1]["state"] == "cancelled" and api.rooms["r1"]["runs"][-1]["state"] == "running"
    send(fake, bot, "stop")                                            # one is left, so no reply is needed
    assert api.rooms["r1"]["runs"][-1]["state"] == "cancelled" and len(api.rooms) == 2
    send(fake, bot, "/rooms")
    assert fake.from_bot()[-1] == "• first task: cancelled\n• second task: cancelled"
    send(fake, bot, "@nobody do it")
    assert "There is no @nobody here" in fake.from_bot()[-1]
    send(fake, bot, "@codex look", reply=one)
    assert api.bodies("/thread")[-1]["to"] == ["codex"]


def test_only_the_linked_person_in_the_private_chat(world):
    fake, api, bot = world
    send(fake, bot, "do it", user=99)
    send(fake, bot, "/help", user=99)
    send(fake, bot, "do it", chat_type="group")
    send(fake, bot, "do it", chat_type="supergroup")
    assert not api.posts and not fake.messages and not fake.reactions
    send(fake, bot, sticker={})
    send(fake, bot, "run rm -rf", forward_origin={"type": "user"})
    assert ["ignored that" in fake.from_bot()[0], "did not run it" in fake.from_bot()[1]] == [True, True] and not api.posts


def test_a_member_speaks_under_its_name_and_a_secret_is_held_back(world):
    fake, api, bot = world
    send(fake, bot, "a task")
    api.said("r1", "Ada", "I looked <here> & there.")
    bot.step(0)
    assert fake.from_bot()[-1] == "Ada\n\nI looked <here> & there."
    api.set("r1", "done", "result", f"The key is {SECRET}")
    bot.step(0)
    assert "held back" in fake.from_bot()[-1] and SECRET not in str(fake.calls)


def test_a_shared_room_opens_a_conversation(world):
    fake, api, bot = world
    api.room(None, name="Refactor")
    api.rooms["r1"]["runs"] = [{"id": 1, "state": "done"}]
    api.deliver("r1", "result", "Done at the desk.")
    bot.step(0)
    first = fake.messages[0]
    assert first.reply is None and first.text == "Refactor\nDone at the desk." and api.rooms["r1"]["origin_ref"] == ref(first.id)
    send(fake, bot, "now the tests")
    assert api.bodies("/thread")[-1]["origin_ref"] == ref(first.id) and len(api.rooms) == 1


def test_length_is_counted_as_telegram_counts_it(world, monkeypatch):
    fake, api, bot = world
    send(fake, bot, "a task")
    api.set("r1", "done", "result", ("\N{ROCKET}" * 900 + "\n") * 20)
    bot.step(0)
    parts = fake.from_bot()[1:]                                  # the fake refuses more than 4096 UTF-16 units
    assert len(parts) == telegram.PARTS and "Shortened" in parts[-1] and api.deliveries[-1]["state"] == "sent"


def test_formatting_that_telegram_cannot_read_is_sent_as_plain_text(world):
    fake, api, bot = world
    fake.broken_html = True
    send(fake, bot, "a task")
    api.set("r1", "done", "result", "**bold** <x>")
    bot.step(0)
    assert fake.from_bot()[-1] == "**bold** <x>" and api.deliveries[-1]["state"] == "sent"


def test_formatting():
    assert telegram.to_html("[docs](https://evil.example/x) <a href='y'>") == "docs (https://evil.example/x) &lt;a href='y'&gt;"
    assert telegram.to_html("- **run `x<y>`** now") == "• **run <code>x&lt;y&gt;</code>** now"
    assert telegram.to_html("## The `key` & more") == "<b>The key &amp; more</b>"
    assert telegram.to_html("```\n<b>\nopen") == "<pre>&lt;b&gt;\nopen</pre>"
    long = telegram.to_telegram("```\n" + "x = 1\n" * 5000 + "```")
    assert len(long) == telegram.PARTS and all(telegram.to_html(p).count("<pre>") == 1 for p in long)


# ---- delivery, the offset and trouble

def test_the_offset_is_saved_and_nothing_runs_twice(world):
    fake, api, bot = world
    send(fake, bot, "a task")
    assert telegram._load()["offset"] == fake.update + 1
    update = dict(fake.updates[-1])
    fresh = telegram.Bot(TOKEN)                            # the process restarts before Telegram heard of the offset
    fake.updates.append(update)
    telegram._save(offset=update["update_id"])
    fresh.step(0)
    assert len(api.bodies("/thread")) == 1
    telegram._save(offset=update["update_id"] + 10**6, offset_at=time.time() - 7 * 86400)
    send(fake, fresh, "after a quiet week")               # Telegram may number from a lower place then
    assert len(api.bodies("/thread")) == 2


def test_a_message_waits_until_the_daemon_is_back(world, monkeypatch):
    fake, api, bot = world
    monkeypatch.setattr(door.time, "sleep", lambda seconds: None)
    api.down = True
    send(fake, bot, "a task")
    assert not fake.messages and "offset" not in telegram._load()
    api.down = False
    due(bot)
    assert len(api.bodies("/thread")) == 1 and fake.messages


def test_what_was_sent_during_sleep_is_answered_but_not_what_was_sent_while_off(world):
    fake, api, bot = world
    telegram._save(since=int(time.time()) - 86400)
    send(fake, bot, "sent in the night", at=time.time() - 8 * 3600)
    assert len(api.bodies("/thread")) == 1
    telegram.off()
    fake.write("sent while off", at=time.time() - 60)
    bot.step(0)
    telegram.on()
    bot.step(0)
    assert len(api.bodies("/thread")) == 1 and not fake.updates[1:]


def test_429_and_a_reply_that_broke_off(world):
    fake, api, bot = world
    task = send(fake, bot, "a task")
    api.set("r1", "done", "result", "The answer.")
    bot.step(0)
    fake.fail = [("sendMessage", 429, "Too Many Requests", 7)]
    api.deliver("r1", "result", "Second.")
    bot.step(0)
    assert api.deliveries[-1]["state"] == "pending" and 5 < bot.quiet_until - time.time() < 8
    due(bot)
    assert fake.from_bot()[-1] == "Second." and fake.messages[-1].reply == task
    fake.fail = [("sendMessage", "lost")]
    api.deliver("r1", "result", "Third.")
    bot.step(0)
    due(bot)
    assert fake.from_bot()[-2:] == ["Third.", "You may have this message already.\nThird."]
    fake.fail = [("sendMessage", 403, "Forbidden: bot was blocked by the user")]
    api.deliver("r1", "result", "Fourth.")
    bot.step(0)
    assert api.deliveries[-1]["state"] == "failed" and "blocked" in api.deliveries[-1]["error"]


def test_parts_that_arrived_are_not_posted_again(world, monkeypatch):
    fake, api, bot = world
    monkeypatch.setattr(telegram, "PART", 30)
    send(fake, bot, "a task")
    api.set("r1", "done", "result", "the first part, one\nthe second part, two")
    fake.fail = [("editMessageText", 400, "Bad Request: message to edit not found")]
    real = fake.do_sendMessage
    fake.do_sendMessage = lambda p: (fake.fail.append(("sendMessage", 502, "Bad Gateway"))
                                     if "first part" in p["text"] else None) or real(p)
    bot.step(0)
    fake.do_sendMessage = real
    due(bot)
    assert [t for t in fake.from_bot() if "first part" in t] == ["the first part, one"]
    assert "second part" in fake.from_bot()[-1] and api.deliveries[-1]["state"] == "sent"


def test_another_poller_and_a_revoked_token_are_explained(world, caplog):
    fake, api, bot = world
    fake.fail = [("getUpdates", 409, "Conflict: terminated by other getUpdates request")]
    bot.step(0)
    assert "Another program is reading" in telegram.link_status()["problem"] and 20 < bot.poll_after - time.time() <= 30
    due(bot)
    assert telegram.link_status()["problem"] is None
    fake.fail = [("getUpdates", 401, "Unauthorized")]
    bot.step(0)
    assert "did not accept the token" in telegram.link_status()["problem"]
    assert TOKEN not in caplog.text


@pytest.mark.parametrize("problem", ["refused", "reset", "odd"])
def test_the_network_is_down_and_the_token_is_never_shown(world, monkeypatch, caplog, problem):
    fake, api, bot = world
    send(fake, bot, "a task")

    def urlopen(request, *args, **kwargs):
        if fake.url not in request.full_url:
            return real(request, *args, **kwargs)
        if problem == "refused":
            raise urllib.error.URLError(ConnectionRefusedError(61, "Connection refused"))
        if problem == "reset":
            raise ConnectionResetError(f"reset while asking {request.full_url}")
        raise ValueError(f"bad address {request.full_url}")
    real = urllib.request.urlopen
    monkeypatch.setattr(telegram.urllib.request, "urlopen", urlopen)
    api.set("r1", "done", "result", "The answer.")
    with caplog.at_level(logging.WARNING):
        bot.step(0)
    said = telegram.link_status()["problem"]
    assert "cannot be reached" in said and TOKEN not in said + caplog.text and bot.quiet_until > time.time()
    with pytest.raises(telegram.Failed) as caught:
        bot.call("getMe")
    assert TOKEN not in f"{caught.value}" and caught.value.__suppress_context__ and caught.value.unsure == (problem != "refused")
    monkeypatch.undo()


def test_a_name_that_is_not_found_is_surely_not_sent(monkeypatch):
    def urlopen(*args, **kwargs):
        raise urllib.error.URLError(socket.gaierror(8, "nodename nor servname provided"))
    monkeypatch.setattr(telegram.urllib.request, "urlopen", urlopen)
    with pytest.raises(telegram.Failed) as caught:
        telegram.call(TOKEN, "sendMessage")
    assert not caught.value.unsure and telegram._later(caught.value) == 5


def test_a_bot_token_in_a_reply_is_a_secret():
    for text in (TOKEN, f"https://api.telegram.org/bot{TOKEN}/getMe"):
        assert TOKEN not in redact.redact(text)


# ---- setup, linking and the process

def run_setup(monkeypatch, capsys, token=TOKEN):
    monkeypatch.setattr("getpass.getpass", lambda prompt: token)
    telegram.setup()
    out = capsys.readouterr().out
    return out.split("   link ")[1].split()[0], out


def test_setup_and_link(world, monkeypatch, capsys):
    fake, api, bot = world
    telegram._store.path(".json").unlink()
    code, out = run_setup(monkeypatch, capsys)
    file = telegram._store.path(".json")
    assert stat.S_IMODE(file.stat().st_mode) == 0o600 and code not in file.read_text() and TOKEN not in out
    assert f"https://t.me/my_crew_bot?start={code}" in out and fake.commands == list(telegram.COMMANDS)
    send(fake, bot, "link AAAA-AAAA", user=99)
    send(fake, bot, "do it")
    assert not fake.messages and not telegram._load()["link"]       # strangers get no reply
    send(fake, bot, f"/start {code}")
    assert "Linked. Only you can use me." in fake.from_bot()[-1] and telegram._load()["link"] == {"user": USER, "channel": CHAT}
    send(fake, bot, f"link {code}", user=99)
    assert telegram._load()["link"]["user"] == USER                 # it works once
    send(fake, bot, f"link {code}")
    assert "not valid" in fake.from_bot()[-1]
    run_setup(monkeypatch, capsys, "")                              # Enter keeps the token, and the link
    assert telegram._load()["link"]["user"] == USER


def test_link_code_stops_after_five_tries(world, monkeypatch, capsys):
    fake, _, bot = world
    telegram._save(link=None)
    code, _ = run_setup(monkeypatch, capsys)
    for _ in range(5):
        send(fake, bot, "link AAAA-AAAA")
    send(fake, bot, f"link {code}")
    assert not telegram._load()["link"]
    code, _ = run_setup(monkeypatch, capsys)
    send(fake, bot, f"link {code.lower()}")
    assert telegram._load()["link"]


def test_connect_saves_nothing_that_does_not_work(world):
    fake, _, _ = world
    telegram._store.path(".json").unlink()
    for token, words in (("hello", "does not look like"), (TOKEN[:-1] + "Z", "did not accept the token")):
        with pytest.raises(door.Refused, match=words):
            telegram.connect(token)
    fake.webhook = "https://example.org/hook"
    with pytest.raises(door.Refused, match="webhook"):
        telegram.connect(TOKEN)
    assert not telegram._load()
    fake.webhook, fake.me = "", {"has_topics_enabled": True}
    done = telegram.connect(f"  {TOKEN}\n")
    assert done["bot"] == "my_crew_bot" and done["topics"] and done["url"].endswith(done["code"]) and TOKEN not in str(done)


def test_run_answers_stops_and_one_at_a_time(world, monkeypatch):
    fake, api, _ = world
    monkeypatch.setattr(telegram, "TICK", 0.02)
    thread = threading.Thread(target=telegram.run, daemon=True)
    thread.start()
    until(lambda: telegram.link_status()["running"])
    with pytest.raises(SystemExit, match="already running"):
        telegram.run()
    fake.write("a task")
    until(lambda: api.bodies("/thread"))
    api.set("r1", "done", "result", "The answer.")
    until(lambda: "The answer." in fake.from_bot())
    telegram.off()
    time.sleep(0.3)
    polls = sum(m == "getUpdates" for m, _ in fake.calls)
    time.sleep(0.2)
    assert sum(m == "getUpdates" for m, _ in fake.calls) == polls
