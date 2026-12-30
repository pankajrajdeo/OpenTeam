"""The Teams door with the real daemon parts: server, core, scheduler, runner and the fake harnesses."""
import threading
from pathlib import Path

import pytest
from fake_teams import FakeTeams
from stage import until
from test_teams import link_up, new_bot, send

from crewroom.channels import teams
from crewroom.engine import core as core_module
from crewroom.engine.scheduler import Scheduler
from crewroom.server.http import Server
from crewroom.system.callers import OWNER

FAKES = Path(__file__).parent / "fakes"


@pytest.fixture(params=[True, False], ids=["threads", "flat"])
def daemon(request, tmp_path, monkeypatch):
    home, project = tmp_path / "home", tmp_path / "project"
    project.mkdir()
    home.mkdir()
    monkeypatch.setenv("CREWROOM_HOME", str(home))
    monkeypatch.delenv("CREWROOM_TOKEN", raising=False)
    for variable, name in (("CLAUDE", "claude"), ("CODEX", "codex"), ("AGY", "agy")):
        monkeypatch.setenv(f"CREWROOM_{variable}_BIN", str(FAKES / name))
    (home / "config.toml").write_text(f'[projects]\nmy-app = "{project}"\n[lead]\nmodel = "haiku"\n[teams]\nruns_per_day = 3\n')
    c = core_module.open_core()
    c.ensure_token_files()
    server = Server(c, 0)
    monkeypatch.setenv("CREWROOM_URL", f"http://127.0.0.1:{server.server_port}")
    server.scheduler = Scheduler(c, f"http://127.0.0.1:{server.server_port}/mcp")
    server.scheduler.start()
    threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
    monkeypatch.setattr(teams, "EDIT_EVERY", 0)
    link_up()
    fake = FakeTeams(request.param)
    bot = new_bot(fake)
    yield fake, c, bot
    bot.connection.stop()
    server.scheduler.stop()
    server.shutdown()
    server.server_close()
    c.db.close()


def wait_for(bot, check):
    try:
        until(lambda: bot.step(0.02) or check(), 30)
    except AssertionError:
        raise AssertionError(f"it did not happen in time; the chat holds {bot.connection.app.teams.from_bot()}") from None


def test_conversation_with_the_real_core(daemon, monkeypatch):
    fake, c, bot = daemon
    monkeypatch.setenv("FAKE_CLI", '[[fake tool=ask_user {"question": "Which page?"}]]')
    first = send(fake, bot, "my-app: why does the login fail?")
    thread = first if fake.threads else None
    wait_for(bot, lambda: any("Which page?" in t for t in fake.from_bot()))
    monkeypatch.delenv("FAKE_CLI")
    send(fake, bot, "The admin page [[fake answer=The **fixture** has expired.]]", thread)
    wait_for(bot, lambda: any("The **fixture** has expired." in t for t in fake.from_bot()))
    wait_for(bot, lambda: not teams._load()["progress"])
    room = c.rooms(OWNER)[0]
    assert (room["origin"], room["project"], room["state"]) == ("teams", "my-app", "done") and len(c.rooms(OWNER)) == 1
    assert any(t.startswith("Finished in `my-app`") and "lead (claude haiku): done" in t for t in fake.from_bot())

    send(fake, bot, "wait [[fake hang]]", thread)
    wait_for(bot, lambda: "running" in fake.from_bot()[-1])
    send(fake, bot, "stop", thread)
    wait_for(bot, lambda: c.rooms(OWNER)[0]["state"] == "cancelled" and fake.from_bot()[-1] == "Stopped.  ")
    assert not c.db.value("SELECT count(*) FROM deliveries WHERE door='slack'")

    send(fake, bot, "my-app: another [[fake answer=ok]]")         # the third run of the day
    wait_for(bot, lambda: fake.from_bot()[-1] == "ok  ")
    send(fake, bot, "my-app: one too many")
    assert "3 runs a day" in fake.from_bot()[-1] and len(c.rooms(OWNER)) == 2


def test_members_and_a_team_from_the_machine(daemon, tmp_path):
    fake, c, bot = daemon
    first = send(fake, bot, "my-app: @codex is it safe? [[fake:codex answer=Yes, see a.py:3.]]")
    wait_for(bot, lambda: "**codex**  \n\nYes, see a.py:3.  " in fake.from_bot())
    send(fake, bot, "@crew so what do we do? [[fake:claude answer=We ship.]]", first if fake.threads else None)
    wait_for(bot, lambda: "We ship.  " in fake.from_bot())
    assert len(c.rooms(OWNER)) == 2 and {r["origin"] for r in c.rooms(OWNER)} == {"teams"}

    team = c.start_team(OWNER, task="Check it [[fake answer=All good.]]", cwd=str(tmp_path / "project"), share=True,
                        seats=[{"name": "reader", "harness": "codex", "model": "gpt-6-luna"}])
    assert team["shared_in"] == "teams"                           # the chat app that is on
    wait_for(bot, lambda: any("All good." in t for t in fake.from_bot()))
    report = next(m for m in fake.messages if m.bot and "All good." in m.text)
    assert report.thread is None and report.text.startswith("**reader**  \n\n**Check it")
    where = {"thread": report.id} if fake.threads else {"quote": report.id}
    send(fake, bot, "And the rest? [[fake answer=Also good.]]", **where)
    wait_for(bot, lambda: any("Also good." in t for t in fake.from_bot()))
    assert len(c.rooms(OWNER)) == 3
