"""The setup and checks of a project: who may save and run them, and what is said about the result."""
import json
import os
import time

import pytest
from crewroom import config
from crewroom.core import OWNER, Principal
from stage import SLACK, WEB, git, until
from test_core import configure, home, refused, repo, stage  # noqa: F401  fixtures
from test_server import Client, site  # noqa: F401

SEAT = Principal("seat", room="r", seat="a", turn=1)
PHONE = Principal("web", device=1)


def save(stage, *checks, setup=""):
    return stage.core.checks.save("site", setup, [{"name": n, "command": c} for n, c in checks])


def talk(stage, **more):
    room = stage.core.say_in_thread(WEB, origin_ref="web:one", text="Do it", to=["codex"], project="site", **more)["room"]
    stage.finish(room)
    return room


def ran(stage, room, **more):
    stage.core.checks.run(WEB, room, **more)
    until(lambda: not stage.core.checks.stops)
    return {c["name"]: c["last"] for c in stage.core.checks.of_room(WEB, room)["checks"]}


@pytest.fixture
def ready(stage, home, repo):
    configure(home, repo)
    stage.start()
    return stage


def test_an_old_list_of_projects_still_loads_and_keeps_what_is_added(stage, home, repo):
    home.mkdir(exist_ok=True)
    (home / "projects.json").write_text(json.dumps({"shop": str(repo)}))
    assert config.load()["projects"] == {"shop": str(repo)}
    stage.core.checks.save("shop", "make deps", [{"name": "Tests", "command": "make test"}])
    from crewroom import projects
    projects.save("store", str(repo), was="shop")              # a new name keeps the rest
    assert config.load()["projects"] == {"store": str(repo)}
    assert config.project("store") == {"folder": str(repo), "setup": "make deps", "checks": [{"name": "Tests", "command": "make test"}]}


def test_config_toml_may_hold_them_and_then_wins(stage, home, repo):
    home.mkdir(exist_ok=True)
    (home / "config.toml").write_text(f'[projects.site]\nfolder = "{repo}"\nchecks = [{{name = "Tests", command = "true"}}]')
    assert config.load()["projects"] == {"site": str(repo)}
    assert [c["name"] for c in stage.core.checks.settings("site")["checks"]] == ["Tests"]
    refused("in_config", save, stage, ("Other", "false"))
    (home / "config.toml").write_text("[projects.site]\nsetup = \"x\"")
    with pytest.raises(config.ConfigError, match="needs a folder"):
        config.load()


def test_what_may_be_saved(ready):
    refused("invalid", save, ready, *[(f"c{n}", "true") for n in range(7)])
    refused("invalid", save, ready, ("Tests", ""))
    refused("bad_name", save, ready, ("Tests", "true"), ("tests", "false"))
    refused("bad_name", save, ready, ("Setup", "true"))
    refused("unknown_project", ready.core.checks.save, "none", "", [])


def test_the_result_says_how_it_ended_and_for_which_files(ready, repo):
    save(ready, ("Good", "echo fine; echo token=ghp_" + "a1" * 20), ("Bad", "echo broken >&2; exit 3"))
    room = talk(ready)
    found = ran(ready, room)
    assert (found["Good"]["state"], found["Good"]["exit"], found["Good"]["current"]) == ("passed", 0, True)
    assert "fine" in found["Good"]["output"] and "ghp_" not in found["Good"]["output"]
    assert (found["Bad"]["state"], found["Bad"]["exit"], found["Bad"]["output"]) == ("failed", 3, "broken")
    (repo / "a.py").write_text("two\n")
    now = {c["name"]: c["last"]["current"] for c in ready.core.checks.of_room(WEB, room)["checks"]}
    assert now == {"Good": False, "Bad": False}
    assert ran(ready, room, names=["Good"])["Bad"]["current"] is False         # only the named one ran again


def test_a_file_that_a_check_leaves_behind_does_not_make_its_result_old(ready):
    save(ready, ("One", "true"), ("Report", "echo x > report.txt"))
    room = talk(ready)
    assert [c["current"] for c in ran(ready, room).values()] == [True, True]


def test_a_check_that_hangs_is_stopped_with_its_children(ready, tmp_path):
    save(ready, ("Hangs", f"sleep 60 & echo $! > {tmp_path}/child; wait"))
    room = talk(ready)
    ready.core.checks.limit = 0.5
    assert ran(ready, room)["Hangs"]["state"] == "timeout"
    child = int((tmp_path / "child").read_text())
    with pytest.raises(ProcessLookupError):
        for _ in range(100):
            os.kill(child, 0)
            time.sleep(0.02)
    ready.core.checks.limit = 60
    ready.core.checks.run(WEB, room)
    refused("busy", ready.core.checks.run, WEB, room)
    until(lambda: ready.core.db.one("SELECT 1 FROM check_runs WHERE state='running' AND pid IS NOT NULL"))
    ready.core.checks.stop(WEB, room)
    until(lambda: not ready.core.checks.stops)
    assert ready.core.checks.of_room(WEB, room)["checks"][0]["last"]["state"] == "stopped"


def test_not_while_a_member_changes_files(ready):
    save(ready, ("Tests", "true"))
    ready.core.grant("site", "web")
    wait = []
    ready.act = lambda seat, spec, tools: until(lambda: wait) and "done"
    room = ready.core.say_in_thread(WEB, origin_ref="web:two", text="Change it", to=["codex"], project="site", access="write")["room"]
    until(lambda: ready.core.writing(ready.core.room(WEB, room)["room"]["cwd"]))
    refused("busy", ready.core.checks.run, WEB, room)
    wait.append(1)
    ready.finish(room)


def test_only_saved_commands_run_and_only_for_the_person_at_this_computer(site, tmp_path):
    configure(tmp_path / "home", tmp_path / "repo")
    site.core.checks.save("site", "", [{"name": "Tests", "command": "true"}])
    room = site.core.say_in_thread(WEB, origin_ref="web:x", text="Hello", to=["codex"], project="site")["room"]
    site.finish(room)
    run, save_ = f"/api/rooms/{room}/checks/run", "/api/projects/site/checks"
    for who in (site.owner, site.slack):               # the owner's token is what a coding agent works with
        for path, body in ((run, {}), (save_, {"checks": []})):
            assert who.call("POST", path, body)[0] == 403
    page = Client(site.port)
    cookie = page.call("POST", "/api/session", {"code": site.core.login_code()})[2].getheader("Set-Cookie").split(";")[0]
    send = lambda path, body: page.call("POST", path, body, Cookie=cookie, Origin=f"http://127.0.0.1:{site.port}")[:2]  # noqa: E731
    assert send(run, {"names": ["touch /tmp/x"]})[1]["error"]["code"] == "not_saved"
    assert send(run, {"command": "touch /tmp/x"}) == (200, {"started": ["Tests"]})
    until(lambda: not site.core.checks.stops)
    from crewroom import routes
    from crewroom.remote import PHONE_POSTS
    for path in (run, save_, run.replace("run", "stop")):
        assert not PHONE_POSTS.fullmatch(path) and routes.find("POST", path)[2] is True


def test_a_new_copy_is_set_up_in_the_copy(ready, repo):
    save(ready, setup="pwd > where.txt")
    room = talk(ready, place={})
    assert ready.core.checks.of_room(WEB, room)["setup"]["last"] is None
    ready.core.checks.run(WEB, room, setup=True)
    until(lambda: not ready.core.checks.stops)
    found = ready.core.checks.of_room(WEB, room)
    assert found["copy"] and found["setup"]["last"]["state"] == "passed"
    assert not (repo / "where.txt").exists()


def test_who_changes_files_is_told_to_run_them(ready):
    save(ready, ("Tests", "make test"), setup="make deps")
    room = talk(ready)
    assert "make test" not in ready.prompts("codex")[-1]                      # it reads only
    ready.core.grant("site", "web")
    ready.core.say(WEB, room, text="Now change it", access="write")
    ready.finish(room)
    assert "- Tests: `make test`" in ready.prompts("codex")[-1] and "`make deps`" in ready.prompts("codex")[-1]


def test_a_member_proposes_and_the_person_saves(ready):
    said = []

    def act(seat, spec, tools):
        said.extend([tools.core.checks.propose(tools.p, name="Tests", command="make test") for _ in range(2)])
        return "done"
    ready.act = act
    room = talk(ready)
    assert [s["proposed"] for s in said] == [True, False]
    found = ready.core.checks.settings("site")
    assert found["checks"] == [] and [(w["name"], w["command"], w["by"]) for w in found["proposals"]] == [("Tests", "make test", "codex")]
    refused("not_saved", ready.core.checks.run, WEB, room)
    assert ready.core.state(WEB)["check_proposals"] == ["site"]
    assert save(ready, ("Tests", "make test"))["proposals"] == []             # what is saved is not proposed any more


def test_a_crash_leaves_no_result_that_looks_real(ready):
    save(ready, ("Tests", "true"))
    room = talk(ready)
    ready.core.db.insert("check_runs", room=room, kind="check", name="Tests", command="true", tree="x", state="running", started=time.time())
    ready.core.checks.recover(lambda pid, at: False)
    assert ready.core.checks.of_room(WEB, room)["checks"][0]["last"]["state"] == "lost"
    ready.core.delete_room(room)
    assert ready.core.db.all("SELECT * FROM check_runs") == []
    refused("not_allowed", ready.core.checks.run, OWNER, room)
    refused("not_allowed", ready.core.checks.run, SLACK, room)
