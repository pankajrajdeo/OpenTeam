"""The Telegram door against a stand-in for Telegram's Bot API and a stand-in for /api."""
import logging
import stat
import time
import urllib.request

import pytest

from fake_api import FakeApi
from fake_telegram import BOT, TOKEN, USER, FakeTelegram
from openteam.channels import door, telegram
from openteam.system import redact
from stage import running, until

SECRET = "sk-ant-" + "a1B2" * 10
CHAT = str(USER)


@pytest.fixture
def world(tmp_path, monkeypatch):
    fake, api = FakeTelegram(), FakeApi("telegram")
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path))
    monkeypatch.setenv("OPENTEAM_URL", api.url)
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.delenv("OPENTEAM_TOKEN", raising=False)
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


def test_a_conversation_from_task_to_answer(world):
    fake, api, bot = world
    first = send(fake, bot, "my-app: why does the login test fail?")
    assert api.bodies("/thread") == [{"text": "why does the login test fail?", "project": "my-app", "origin_ref": ref(first),
                                     "request_id": f"telegram:{CHAT}:{BOT}-{first}"}]
    api.set("r1", "needs_input", "question", "Which login page?")
    bot.step(0)
    send(fake, bot, "The admin one", reply=fake.messages[-1].id)
    assert api.bodies("/thread")[1]["origin_ref"] == ref(first)
    api.set("r1", "done", "result", "**Expired** [docs](https://evil.example/x) <a href='y'>\n```\nif a < b & c:\n```")
    bot.step(0)
    sent = fake.messages[-1].sent                      # what an agent writes is text, and a link shows where it goes
    assert "<b>Expired</b> docs (https://evil.example/x) &lt;a href='y'&gt;" in sent and "<pre>if a &lt; b &amp; c:</pre>" in sent
    assert api.deliveries[-1]["state"] == "sent"
    api.deliver("r1", "result", f"The key is {SECRET}")
    bot.step(0)
    assert "held back" in fake.from_bot()[-1] and SECRET not in str(fake.calls)


def test_only_the_linked_person_in_the_private_chat(world):
    fake, api, bot = world
    send(fake, bot, "do it", user=99)
    send(fake, bot, "/help", user=99)
    send(fake, bot, "do it", chat_type="group")
    send(fake, bot, "do it", chat_type="supergroup")
    assert not api.posts and not fake.messages and not fake.reactions
    send(fake, bot, "run rm -rf", forward_origin={"type": "user"})     # words of somebody else
    assert "did not run it" in fake.from_bot()[0] and not api.posts


def test_every_message_runs_once_also_after_a_restart_or_a_daemon_that_was_down(world, monkeypatch):
    fake, api, bot = world
    monkeypatch.setattr(door.time, "sleep", lambda seconds: None)
    api.down = True
    send(fake, bot, "a task")
    assert not fake.messages and "offset" not in telegram._load()
    api.down = False
    update = dict(fake.updates[-1])
    due(bot)
    assert len(api.bodies("/thread")) == 1 and telegram._load()["offset"] == fake.update + 1
    fresh = telegram.Bot(TOKEN)                        # the process restarts before Telegram heard of the offset
    fake.updates.append(update)
    telegram._save(offset=update["update_id"])
    fresh.step(0)
    assert len(api.bodies("/thread")) == 1
    telegram.off()
    fake.write("sent while off", at=time.time() - 60)
    fresh.step(0)
    telegram.on()
    fresh.step(0)
    assert len(api.bodies("/thread")) == 1


def test_a_post_that_fails_is_not_lost_or_repeated(world, monkeypatch):
    fake, api, bot = world
    send(fake, bot, "a task")
    fake.fail = [("sendMessage", 429, "Too Many Requests", 7)]
    api.deliver("r1", "result", "Second.")
    bot.step(0)
    assert api.deliveries[-1]["state"] == "pending" and 5 < bot.quiet_until - time.time() < 8
    due(bot)
    assert fake.from_bot()[-1] == "Second."
    fake.fail = [("sendMessage", "lost")]
    api.deliver("r1", "result", "Third.")
    bot.step(0)
    due(bot)
    assert fake.from_bot()[-2:] == ["Third.", "You may have this message already.\nThird."]
    fake.broken_html = True                              # formatting that Telegram cannot read goes as plain text
    api.deliver("r1", "result", "**bold** <x>")
    bot.step(0)
    assert fake.from_bot()[-1] == "**bold** <x>"
    fake.broken_html = False
    monkeypatch.setattr(telegram, "PART", 30)
    api.deliver("r1", "result", "the first part, one\nthe second part, two")
    real = fake.do_sendMessage
    fake.do_sendMessage = lambda p: (fake.fail.append(("sendMessage", 502, "Bad Gateway"))
                                     if "first part" in p["text"] else None) or real(p)
    bot.step(0)
    fake.do_sendMessage = real
    due(bot)
    assert [t for t in fake.from_bot() if "first part" in t] == ["the first part, one"] and "second part" in fake.from_bot()[-1]
    fake.fail = [("sendMessage", 403, "Forbidden: bot was blocked by the user")]
    api.deliver("r1", "result", "Fourth.")
    bot.step(0)
    assert api.deliveries[-1]["state"] == "failed" and "blocked" in api.deliveries[-1]["error"]


def test_the_network_is_down_and_the_token_is_never_shown(world, monkeypatch, caplog):
    fake, api, bot = world
    send(fake, bot, "a task")
    real = urllib.request.urlopen

    def urlopen(request, *args, **kwargs):
        if fake.url not in request.full_url:
            return real(request, *args, **kwargs)
        raise ConnectionResetError(f"reset while asking {request.full_url}")     # the address holds the token
    monkeypatch.setattr(telegram.urllib.request, "urlopen", urlopen)
    api.set("r1", "done", "result", "The answer.")
    with caplog.at_level(logging.WARNING):
        bot.step(0)
    said = telegram.link_status()["problem"]
    assert "cannot be reached" in said and TOKEN not in said + caplog.text and bot.quiet_until > time.time()
    with pytest.raises(telegram.Failed) as caught:
        bot.call("getMe")
    assert TOKEN not in f"{caught.value}" and caught.value.__suppress_context__ and caught.value.unsure
    assert TOKEN not in redact.redact(f"https://api.telegram.org/bot{TOKEN}/getMe")


# ---- setup, linking and the process

def run_setup(monkeypatch, capsys, token=TOKEN):
    monkeypatch.setattr("getpass.getpass", lambda prompt: token)
    telegram.setup()
    out = capsys.readouterr().out
    return out.split("   link ")[1].split()[0], out


def test_setup_and_link(world, monkeypatch, capsys):
    fake, api, bot = world
    telegram._store.path(".json").unlink()
    with pytest.raises(door.Refused, match="did not accept the token"):
        telegram.connect(TOKEN[:-1] + "Z")
    fake.webhook = "https://example.org/hook"                       # somebody else reads this bot
    with pytest.raises(door.Refused, match="webhook"):
        telegram.connect(TOKEN)
    assert not telegram._load()
    fake.webhook = ""
    code, out = run_setup(monkeypatch, capsys)
    file = telegram._store.path(".json")
    assert stat.S_IMODE(file.stat().st_mode) == 0o600 and code not in file.read_text() and TOKEN not in out
    send(fake, bot, "link AAAA-AAAA", user=99)
    send(fake, bot, "do it")
    assert not fake.messages and not telegram._load()["link"]       # strangers get no reply
    send(fake, bot, f"/start {code}")
    assert telegram._load()["link"] == {"user": USER, "channel": CHAT}
    send(fake, bot, f"link {code}", user=99)
    assert telegram._load()["link"]["user"] == USER                 # it works once
    telegram._save(link=None)
    code, _ = run_setup(monkeypatch, capsys)
    for _ in range(5):
        send(fake, bot, "link AAAA-AAAA")
    send(fake, bot, f"link {code}")                                 # five wrong tries end a code
    assert not telegram._load()["link"]


def test_run_answers_and_runs_only_once_at_a_time(world, monkeypatch):
    fake, api, _ = world
    monkeypatch.setattr(telegram, "TICK", 0.02)
    with running(telegram):
        until(lambda: telegram.link_status()["running"])
        with pytest.raises(SystemExit, match="already running"):
            telegram.run()
        fake.write("a task")
        until(lambda: api.bodies("/thread"))
        api.set("r1", "done", "result", "The answer.")
        until(lambda: "The answer." in fake.from_bot())
