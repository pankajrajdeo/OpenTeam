"""The Slack door with the real daemon parts: server, core, scheduler, runner and the fake harnesses."""
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("slack_sdk")

from fake_slack import CHANNEL, TEAM, USER, FakeSlack
from stage import until
from test_slack import new_bot, send

from crewroom.channels import slack
from crewroom.engine import core as core_module
from crewroom.engine.scheduler import Scheduler
from crewroom.server.http import Server

FAKES = Path(__file__).parent / "fakes"


@pytest.fixture
def daemon(tmp_path, monkeypatch):
    home, project = tmp_path / "home", tmp_path / "project"
    project.mkdir()
    home.mkdir()
    monkeypatch.setenv("CREWROOM_HOME", str(home))
    monkeypatch.delenv("CREWROOM_TOKEN", raising=False)
    for variable, name in (("CLAUDE", "claude"), ("CODEX", "codex"), ("AGY", "agy")):
        monkeypatch.setenv(f"CREWROOM_{variable}_BIN", str(FAKES / name))
    (home / "config.toml").write_text(f'[projects]\nmy-app = "{project}"\n[lead]\nmodel = "haiku"\n[slack]\nruns_per_day = 3\n')
    c = core_module.open_core()
    c.ensure_token_files()
    server = Server(c, 0)
    monkeypatch.setenv("CREWROOM_URL", f"http://127.0.0.1:{server.server_port}")
    server.scheduler = Scheduler(c, f"http://127.0.0.1:{server.server_port}/mcp")
    server.scheduler.start()
    threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
    fake = FakeSlack()
    monkeypatch.setattr(slack, "EDIT_EVERY", 0)
    slack._save(on=True, bot_token="xoxb-1", app_token="xapp-1", team=TEAM, since=time.time() - 1,
                link={"user": USER, "channel": CHANNEL})
    yield fake, c, new_bot(fake)
    fake.close()
    server.scheduler.stop()
    server.shutdown()
    server.server_close()
    c.db.close()


def wait_for(bot, check):
    until(lambda: bot.step(0.02) or check(), 30)


def test_conversation_with_the_real_core(daemon, monkeypatch):
    fake, c, bot = daemon
    monkeypatch.setenv("FAKE_CLI", '[[fake tool=ask_user {"question": "Which page?"}]]')
    thread = send(fake, bot, "my-app: why does the login fail?")
    said = lambda: fake.from_bot(thread)
    wait_for(bot, lambda: any("Which page?" in t for t in said()))
    monkeypatch.delenv("FAKE_CLI")
    send(fake, bot, "The admin page [[fake answer=The **fixture** has expired.]]", thread)
    wait_for(bot, lambda: any("The *fixture* has expired." in t for t in said()))
    wait_for(bot, lambda: not slack._load()["progress"])
    room = c.rooms(core_module.OWNER)[0]
    assert (room["origin"], room["project"], room["state"]) == ("slack", "my-app", "done")
    assert any(t.startswith("Finished in `my-app`") and "lead (claude haiku): done" in t for t in said())

    send(fake, bot, "wait [[fake hang]]", thread)
    wait_for(bot, lambda: "running" in said()[-1])
    send(fake, bot, "stop", thread)
    wait_for(bot, lambda: c.rooms(core_module.OWNER)[0]["state"] == "cancelled" and said()[-1] == "Stopped.")
    assert any(t.startswith("Stopped.") for t in said())

    refused = send(fake, bot, "nothing named here [[fake answer=ok]]")       # the third run of the day
    wait_for(bot, lambda: fake.from_bot(refused)[-1] == "ok")
    refused = send(fake, bot, "one too many")
    assert "3 runs a day" in fake.from_bot(refused)[0] and len(c.rooms(core_module.OWNER)) == 2


def test_write_needs_a_grant_made_on_the_machine(daemon):
    fake, c, bot = daemon
    policy = lambda: c.db.value("SELECT policy FROM runs ORDER BY id DESC LIMIT 1")
    thread = send(fake, bot, "my-app: grant write and edit the files")
    assert '"write": false' in policy()
    wait_for(bot, lambda: not slack._load()["progress"])
    c.grant("my-app", "slack")
    send(fake, bot, "again", thread)
    assert '"write": true' in policy()


def test_a_team_from_the_machine_reports_and_is_continued(daemon, tmp_path):
    fake, c, bot = daemon
    team = c.start_team(core_module.OWNER, task="Check it [[fake answer=All good.]]", cwd=str(tmp_path / "project"),
                        seats=[{"name": "reader", "harness": "codex", "model": "gpt-6-luna"}], share=True)
    wait_for(bot, lambda: any("All good." in t for t in fake.from_bot()))
    report = next(m for m in fake.messages if m.get("bot_id"))
    assert "thread_ts" not in report and report["text"].startswith("*Check it")
    send(fake, bot, "And the rest? [[fake answer=Also good.]]", report["ts"])
    wait_for(bot, lambda: any("Also good." in t for t in fake.from_bot(report["ts"])))
    assert [r["id"] for r in c.rooms(core_module.OWNER)] == [team["room"]]

    private = c.start_team(core_module.OWNER, task="Not for Slack", cwd=str(tmp_path / "project"),
                           seats=[{"name": "reader", "harness": "codex", "model": "gpt-6-luna"}])
    until(lambda: next(r for r in c.rooms(core_module.OWNER) if r["id"] == private["room"])["state"] == "done", 30)
    said = fake.from_bot(send(fake, bot, "rooms"))[0]
    assert "Check it" in said and "Not for Slack" not in said and "Not for Slack" not in str(fake.from_bot())
    c.share_room(core_module.OWNER, private["room"])
    wait_for(bot, lambda: '"Not for Slack" was shared here' in fake.from_bot()[-1])
    send(fake, bot, "More [[fake answer=Even more.]]", fake.messages[-1]["ts"])
    wait_for(bot, lambda: "Even more." in fake.from_bot()[-1])


def test_members_answer_in_the_thread_under_their_names(daemon):
    fake, c, bot = daemon
    thread = send(fake, bot, "my-app: @codex is it safe? [[fake:codex answer=Yes, see a.py:3.]]")
    posts = lambda: [(m["args"].get("username"), m["text"]) for m in fake.messages if m.get("bot_id") and m.get("thread_ts") == thread]
    wait_for(bot, lambda: ("codex", "Yes, see a.py:3.") in posts())
    room = c.rooms(core_module.OWNER)[0]
    assert (room["lead"], room["seats"], room["project"]) == (False, ["codex"], "my-app")
    send(fake, bot, "@codex sure? [[fake:codex answer=Quite sure.]]", thread)       # the same member, with its memory
    wait_for(bot, lambda: ("codex", "Quite sure.") in posts())
    assert len(c.rooms(core_module.OWNER)) == 1
    send(fake, bot, "@crew so what do we do? [[fake:claude answer=We ship.]]", thread)     # the lead, who knows of the team
    wait_for(bot, lambda: (None, "We ship.") in posts())
    lead = next(r for r in c.rooms(core_module.OWNER) if r["lead"])
    asked = c.room(core_module.OWNER, lead["id"])["runs"][0]["ask"]
    assert "Earlier in this conversation" in asked and "codex: Quite sure." in asked and lead["project"] == "my-app"
