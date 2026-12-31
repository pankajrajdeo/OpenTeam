"""The core: secrets, events, the database, the config."""
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

import pytest
from stage import AGENT, SLACK, TEAMS, WEB, configure, refused

from openteam.agents import adapters
from openteam.engine import db
from openteam.engine.core import Core
from openteam.system import config
from openteam.system.callers import OWNER


# ---- the rest ---------------------------------------------------------------------------------------

def test_secrets_are_not_stored(stage, repo):
    key = "sk-ant-" + "a1B2" * 10
    stage.act = lambda seat, spec, tools: f"the key is {key}"
    room = stage.start().team(repo, "a", task=f"use {key}")["room"]
    stage.finish(room)
    dump = "\n".join(stage.core.db._db.iterdump())
    assert key not in dump and "[API key removed]" in dump


def test_events_resume(stage, repo):
    room = stage.start().team(repo, "a")["room"]
    stage.finish(room)
    everything, last = stage.core.events(OWNER, 0, room)
    assert {e["type"] for e in everything} == {"room", "run", "message", "turn"}
    middle = everything[3]["id"]
    assert [e["id"] for e in stage.core.events(OWNER, middle, room)[0]] == [e["id"] for e in everything[4:]]
    assert stage.core.events(OWNER, last, room, 0.05) == ([], last)
    got = []
    waiter = threading.Thread(target=lambda: got.extend(stage.core.events(OWNER, last, room, 10)[0]))
    waiter.start()
    stage.core.say(AGENT, room, text="more")
    waiter.join(2)
    assert got and got[0]["room"] == room


def test_delete_and_prune(stage, repo):
    core = stage.core
    room = stage.team(repo, "a")["room"]
    refused("busy", core.delete_room, room)
    core.cancel(OWNER, room)
    assert core.prune(1) == 0
    core.db.update("rooms", room, updated=time.time() - 3 * 86400)
    assert core.prune(1) == 1 and core.rooms(OWNER) == []
    assert core.db.value("SELECT count(*) FROM messages") == 0


def test_an_archived_conversation_is_out_of_the_list_until_something_is_said_in_it(stage, repo):
    core = stage.core
    room = stage.team(repo, "a")["room"]
    refused("busy", core.shelf.put, WEB, room, archived=True)
    core.cancel(OWNER, room)
    core.shelf.put(WEB, room, pinned=True)
    core.db.update("rooms", room, updated=time.time() - 3 * 86400)
    assert core.prune(1) == 0                                    # pinned ones stay
    kept = core.shelf.put(WEB, room, archived=True)
    assert kept["archived"] and not kept["pinned"]
    assert core.rooms(WEB) == [] and [r["id"] for r in core.rooms(WEB, archived=True)] == [room]
    saved = core.shelf.export(WEB, room)
    assert saved["name"].endswith(".md") and all(m["text"] in saved["text"] for m in core.room(WEB, room)["messages"])
    core.say(WEB, room, text="One more thing")
    assert [r["id"] for r in core.rooms(WEB)] == [room] and core.rooms(WEB, archived=True) == []


def test_login_code_works_once(stage, home):
    code = stage.core.login_code()
    assert stage.core.principal(code) is None
    token = stage.core.session(code)
    assert stage.core.principal(token).scope == "web"
    refused("bad_code", stage.core.session, code)


def test_the_database_is_copied_before_it_is_migrated(tmp_path):
    file = tmp_path / "x.db"
    with closing(sqlite3.connect(file)) as old:
        old.executescript(db.MIGRATIONS[0] + "; PRAGMA user_version=1;")
    db.DB(file)
    copy = tmp_path / f"x.before-{len(db.MIGRATIONS)}.db"
    with closing(sqlite3.connect(copy)) as kept:
        assert kept.execute("PRAGMA user_version").fetchone() == (1,)
    assert copy.stat().st_mode & 0o777 == 0o600


def test_rooms_from_before_teams_stay_in_slack(tmp_path):
    file = tmp_path / "x.db"
    with closing(sqlite3.connect(file)) as old:
        old.executescript(";".join(db.MIGRATIONS[:2]) + "; PRAGMA user_version=2;")
        for name, origin, ref, shared in (("a", "slack", "D1:1", 0), ("b", "mcp", "D1:2", 0), ("c", "mcp", None, 1), ("d", "mcp", None, 0)):
            old.execute("INSERT INTO rooms (id, name, cwd, origin, origin_ref, shared, policy, created, updated) VALUES (?,?,?,?,?,?,?,1,1)",
                        (name, name, "/x", origin, ref, shared, "{}"))
        old.execute("INSERT INTO deliveries (room, kind, text, at) VALUES ('a', 'result', 'done', 1)")
        old.commit()
    core = Core(db.DB(file), None)
    assert {r["id"]: core._home(r) for r in core.db.all("SELECT * FROM rooms")} == {"a": "slack", "b": "slack", "c": "slack", "d": None}
    assert [d["text"] for d in core.deliveries(SLACK)] == ["done"] and core.deliveries(TEAMS) == []


def test_the_core_asks_what_a_harness_can_do_and_never_its_name(stage, repo, monkeypatch):
    claude = adapters.get("claude")
    monkeypatch.setattr(claude, "web", "writing")
    refused("web_not_available", stage.team, repo, {"harness": "claude", "web": True})
    monkeypatch.setattr(claude, "lists_files", False)
    room = stage.start().team(repo, {"name": "a", "harness": "claude"}, {"name": "w", "harness": "claude", "write": True, "web": True})
    stage.finish(room["room"])
    assert "You cannot list or search folders" in stage.prompts("a")[0] and "You cannot list" not in stage.prompts("w")[0]
    monkeypatch.setattr(claude, "read_only_by", "none")
    refused("no_read_only", stage.team, repo, {"harness": "claude"})
    assert stage.core.models(OWNER)["claude"]["read_only"] is None


def test_config(home, monkeypatch):
    home.mkdir()
    text = '# note\nport = 9000\n[projects]\nsite = "/srv/site" # here\n[limits]\nturns = 2\n[lead]\nmodels = ["a", "b"]\n'
    (home / "config.toml").write_text(text)
    loaded = config.load()
    assert loaded["port"] == 9000 and loaded["limits"]["turns"] == 2 and loaded["limits"]["seats"] == 6
    (home / "config.toml").write_text("[limits]\nturns = 0\n")
    with pytest.raises(config.ConfigError):
        config.load()


def test_the_example_config_shows_the_defaults(home):
    home.mkdir()
    (home / "config.toml").write_text((Path(__file__).parent.parent / "config.example.toml").read_text())
    expected = {**config.DEFAULTS, "accounts": {"claude": {}, "codex": {}}}
    assert config.load() == expected


def test_where_changes_are_allowed_a_member_without_a_sandbox_edits_and_asks_beyond(stage, repo, home):
    """Claude has no sandbox. On the page it may still work; in a chat app only where the person can say yes."""
    configure(home, repo)
    core = stage.start().core
    for door in ("web", "slack"):
        core.grant("site", door)

    def spec(p, ref):
        stage.finish(core.say_in_thread(p, origin_ref=ref, text="fix it", to=["claude"], project="site", **({"access": "write"} if p is WEB else {}))["room"])
        return stage.turns[-1][1]
    one = spec(WEB, "web:1")
    assert (one.write, one.ask, one.edits) == (True, True, True) and "that needs no question" in one.prompt
    assert spec(SLACK, "D1:1").write is False
    core.set_decide_from(WEB, "slack", True)
    assert spec(SLACK, "D1:2").edits
    codex = core.say_in_thread(WEB, origin_ref="web:3", text="fix it", to=["codex"], project="site", access="write")["room"]
    stage.finish(codex)
    assert (stage.turns[-1][1].write, stage.turns[-1][1].ask, stage.turns[-1][1].edits) == (True, False, False)
