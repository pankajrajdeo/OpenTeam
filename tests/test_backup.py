"""Backups, restoring, the upkeep of the database and the warning about the disk: what is never lost, and what is never taken back."""
import json
import tarfile
import threading
import time

import pytest

from openteam.engine import backup, upkeep
from openteam.system.callers import OWNER, Refused
from stage import WEB, until


def room_of(stage, tmp_path, name="a"):
    stage.start()
    made = stage.team(tmp_path, name)["room"]
    stage.finish(made)
    return made


def test_a_backup_keeps_no_keys_and_a_restore_waits_for_work_and_keeps_the_present(stage, tmp_path, home):
    first = room_of(stage, tmp_path)
    (home / "config.toml").write_text("[limits]\nseats = 3\n")
    (home / "memory").mkdir()
    (home / "memory" / "everywhere.md").write_text("remember this\n")
    for secret in ("agents.json", "logins.json", "token"):
        (home / secret).write_text("secret")
    done = stage.core.backups.make("manual")
    with tarfile.open(backup.folder() / done["name"]) as tar:
        names = tar.getnames()
    assert {"manifest.json", "openteam.db", "settings/config.toml", "settings/memory/everywhere.md"} <= set(names) and not any("agents" in n or "logins" in n or n.endswith("token") for n in names)

    second = room_of(stage, tmp_path, "b")
    (home / "config.toml").write_text("[limits]\nseats = 5\n")
    stage.core.db.run("INSERT INTO grants VALUES ('site','web',1,?)", time.time() + 999)         # made on this computer after the backup

    go, release = threading.Event(), threading.Event()
    stage.act = lambda seat, spec, tools: (go.set(), release.wait(10), "done")[2]
    third = stage.team(tmp_path, "c")["room"]
    until(go.is_set)
    with pytest.raises(Refused) as busy:
        stage.core.backups.restore(done["name"])
    assert busy.value.code == "busy" and {r["id"] for r in stage.core.rooms(OWNER)} >= {first, second}          # nothing was changed
    assert not [b for b in backup.listed() if b["kind"] == "before-restore"]
    release.set()
    stage.finish(third)

    back = stage.core.backups.restore(done["name"])
    now = {r["id"] for r in stage.core.rooms(OWNER)}
    assert first in now and second not in now and third not in now and "seats = 3" in (home / "config.toml").read_text()
    assert stage.core.db.value("SELECT count(*) FROM grants") == 1                  # who may write is not rolled back
    stage.core.backups.restore(back["before"])                                      # the present was kept: it comes back
    assert {first, second, third} <= {r["id"] for r in stage.core.rooms(OWNER)}


def test_what_is_kept_is_the_days_the_weeks_and_what_was_asked_for():
    day = 86_400
    items = [{"name": f"auto{n}", "at": 100 * day - n * day, "kind": "auto", "size": 1} for n in range(60)]
    items += [{"name": f"manual{n}", "at": 100 * day - n * day, "kind": "manual", "size": 1} for n in range(15)]
    items.sort(key=lambda b: -b["at"])
    kept = backup.keep(items, 100 * day)
    assert {f"auto{n}" for n in range(14)} <= kept and "auto59" not in kept
    assert len({n for n in kept if n.startswith("auto") and int(n[4:]) >= 14}) in range(6, 9)          # a week each, for two months
    assert sum(n.startswith("manual") for n in kept) == 10 and "manual0" in kept and "manual14" not in kept


def test_reclaim_takes_out_old_output_only_and_says_so_first(stage, tmp_path):
    old, now = room_of(stage, tmp_path), None
    now = stage.team(tmp_path, "a")["room"]
    stage.finish(now)
    db = stage.core.db
    long_ago = time.time() - 90 * 86_400
    with db.tx():
        db.run("UPDATE rooms SET updated=? WHERE id=?", long_ago, old)
        for room, state in ((old, "done"), (old, "failed"), (now, "done")):
            turn = db.value("SELECT id FROM turns WHERE room=? LIMIT 1", room)
            db.insert("steps", room=room, run=1, turn=turn, seat="a", key=f"{room}{state}", kind="command", title="ls", state=state,
                      detail=json.dumps({"command": "ls", "output": "x" * 50_000}), started=long_ago)
        db.run("UPDATE check_runs SET output=NULL")
    saying = stage.core.upkeep.reclaim(dry=True)
    assert saying["steps"] == 1 and saying["freed"] >= 50_000 and db.value("SELECT sum(length(detail)) FROM steps") > 150_000
    done = stage.core.upkeep.reclaim(dry=False, compact=False)
    left = {r["id"]: r["detail"] for r in db.all("SELECT * FROM steps")}
    assert done["steps"] == 1 and sum(len(v) > 50_000 for v in left.values()) == 2 and "taken out" in next(v for v in left.values() if len(v) < 50_000)
    assert db.value("SELECT count(*) FROM messages WHERE room=?", old) and json.loads(next(v for v in left.values() if len(v) < 50_000))["command"] == "ls"


def test_the_page_is_warned_before_the_disk_is_full(stage, monkeypatch):
    assert upkeep.level(500 * upkeep.GIB, 1000 * upkeep.GIB) == 0
    assert upkeep.level(15 * upkeep.GIB, 1000 * upkeep.GIB) == 1 and upkeep.level(3 * upkeep.GIB, 1000 * upkeep.GIB) == 2
    assert upkeep.level(5 * upkeep.GIB, 100 * upkeep.GIB) == 1 and upkeep.level(2 * upkeep.GIB, 100 * upkeep.GIB) == 2
    monkeypatch.setattr("shutil.disk_usage", lambda path: type("U", (), {"free": 2 * upkeep.GIB, "total": 100 * upkeep.GIB})())
    assert stage.core.state(WEB)["disk"] is None          # nothing is read for a page that asks
    stage.core.upkeep.look()
    assert stage.core.state(WEB)["disk"]["level"] == 2
