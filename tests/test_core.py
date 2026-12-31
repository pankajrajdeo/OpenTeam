"""The core: secrets, the database, what may be deleted."""
import sqlite3
import time
from contextlib import closing

from stage import SLACK, TEAMS, WEB, refused

from openteam.agents import adapters
from openteam.engine import db
from openteam.engine.core import Core
from openteam.system.callers import OWNER


def test_secrets_are_not_stored(stage, repo):
    key = "sk-ant-" + "a1B2" * 10
    stage.act = lambda seat, spec, tools: f"the key is {key}"
    room = stage.start().team(repo, "a", task=f"use {key}")["room"]
    stage.finish(room)
    dump = "\n".join(stage.core.db._db.iterdump())
    assert key not in dump and "[API key removed]" in dump


def test_nothing_is_thrown_away_that_is_at_work_or_pinned(stage, repo):
    core = stage.core
    room = stage.team(repo, "a")["room"]
    refused("busy", core.delete_room, room)
    refused("busy", core.shelf.put, WEB, room, archived=True)
    core.cancel(OWNER, room)
    assert core.prune(1) == 0                                    # not old yet
    core.shelf.put(WEB, room, pinned=True)
    core.db.update("rooms", room, updated=time.time() - 3 * 86400)
    assert core.prune(1) == 0                                    # pinned ones stay
    assert core.shelf.put(WEB, room, archived=True)["archived"]
    assert core.rooms(WEB) == [] and [r["id"] for r in core.rooms(WEB, archived=True)] == [room]
    saved = core.shelf.export(WEB, room)
    assert all(m["text"] in saved["text"] for m in core.room(WEB, room)["messages"])
    core.db.update("rooms", room, updated=time.time() - 3 * 86400)
    assert core.prune(1) == 1 and core.rooms(OWNER) == [] and core.db.value("SELECT count(*) FROM messages") == 0


def test_old_data_is_copied_before_it_is_migrated_and_keeps_its_place(tmp_path):
    file = tmp_path / "x.db"
    with closing(sqlite3.connect(file)) as old:
        old.executescript(";".join(db.MIGRATIONS[:2]) + "; PRAGMA user_version=2;")
        for name, origin, ref, shared in (("a", "slack", "D1:1", 0), ("b", "mcp", "D1:2", 0), ("c", "mcp", None, 1), ("d", "mcp", None, 0)):
            old.execute("INSERT INTO rooms (id, name, cwd, origin, origin_ref, shared, policy, created, updated) VALUES (?,?,?,?,?,?,?,1,1)",
                        (name, name, "/x", origin, ref, shared, "{}"))
        old.execute("INSERT INTO deliveries (room, kind, text, at) VALUES ('a', 'result', 'done', 1)")
        old.commit()
    core = Core(db.DB(file), None)
    copy = tmp_path / f"x.before-{len(db.MIGRATIONS)}.db"
    with closing(sqlite3.connect(copy)) as kept:
        assert kept.execute("PRAGMA user_version").fetchone() == (2,)
    assert copy.stat().st_mode & 0o777 == 0o600
    assert {r["id"]: core._home(r) for r in core.db.all("SELECT * FROM rooms")} == {"a": "slack", "b": "slack", "c": "slack", "d": None}
    assert [d["text"] for d in core.deliveries(SLACK)] == ["done"] and core.deliveries(TEAMS) == []


def test_a_harness_without_a_read_only_mode_is_not_used_to_read(stage, repo, monkeypatch):
    claude = adapters.get("claude")
    monkeypatch.setattr(claude, "web", "writing")
    refused("web_not_available", stage.team, repo, {"harness": "claude", "web": True})
    monkeypatch.setattr(claude, "read_only_by", "none")
    refused("no_read_only", stage.team, repo, {"harness": "claude"})
    assert stage.core.models(OWNER)["claude"]["read_only"] is None
