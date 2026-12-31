"""Limits and policy: what is refused, who may do what, one writer at a time."""
import threading

from stage import AGENT, SLACK, WEB, configure, refused, until

from openteam.projects import folders
from openteam.system.callers import OWNER


# ---- limits and policy ------------------------------------------------------------------------------

def test_limits_are_refused_by_name(stage, repo, home):
    configure(home, repo, limits={"seats": 2, "runs_per_hour": 2})
    core = stage.core
    refused("limit_seats", stage.team, repo, "a", "b", "c")
    refused("invalid", stage.team, repo, "a", mode="deliberation")
    refused("one_writer", stage.team, repo, {"harness": "claude", "write": True}, {"harness": "codex", "write": True})
    assert refused("invalid_model", stage.team, repo, {"harness": "claude", "model": "none"}).allowed == ["small", "big"]
    refused("harness_unavailable", stage.team, repo, {"harness": "antigravity"})
    refused("bad_name", stage.team, repo, "a", "A")
    refused("invalid", core.start_team, AGENT, task=" ", seats=[{"harness": "claude"}], cwd=str(repo))
    plan = stage.team(repo, "a", "b", dry_run=True)
    assert plan["turns_planned"] == 2 and core.rooms(OWNER) == []
    room = stage.team(repo, "a")["room"]
    core.cancel(OWNER, room)
    core.cancel(OWNER, stage.team(repo, "a")["room"])
    refused("limit_hour", core.say, AGENT, room, text="more")


def test_turn_limit_is_recorded(stage, repo, home):
    configure(home, repo, limits={"turns": 2})

    def act(seat, spec, tools):
        if seat == "a" and "go on" in spec.prompt:
            refused("limit_turns", tools.message_teammate, to="b", text="?")
        return "ok"
    stage.act = act
    room = stage.start().team(repo, "a", "b")["room"]
    stage.finish(room)
    stage.core.say(AGENT, room, text="go on")
    result = stage.finish(room)
    assert result["state"] == "done" and any("used its 2 turns" in n for n in result["notices"])


def test_folders(stage, repo, home, monkeypatch, tmp_path):
    user = tmp_path / "user"
    (user / ".hidden" / "x").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(user))
    for bad in (user, tmp_path, "/", user / ".hidden", user / ".hidden" / "x", "relative", tmp_path / "missing"):
        refused("bad_folder", stage.team, bad, "a")
    refused("bad_folder", stage.team, tmp_path.parent, "a")
    if (tmp_path / "USER").exists():  # letter case does not matter on this disk
        for bad in (tmp_path / "USER", tmp_path / "USER" / ".hidden", str(tmp_path).upper()):
            refused("bad_folder", stage.team, bad, "a")
    (user / "code").mkdir()
    assert stage.team(user / "code", "a", dry_run=True)["cwd"] == str((user / "code").resolve())
    refused("cwd_required", stage.core.start_team, AGENT, task="x", seats=[{"harness": "claude"}])


def test_a_folder_that_the_system_blocks_is_refused_at_once(stage, repo, monkeypatch):
    """macOS lets an open() of a protected folder hang until the user answers its prompt."""
    answer, real = threading.Event(), folders.os.scandir

    def hangs(folder):
        answer.wait(10)
        return real(folder)
    monkeypatch.setattr(folders.os, "scandir", hangs)
    monkeypatch.setattr(folders.blocked, "__defaults__", (0.1,))
    problem = refused("folder_blocked", stage.team, repo, "a")
    assert "openteamd" in problem.message and "Allow" in problem.next
    refused("folder_blocked", stage.team, repo, "a")
    answer.set()
    until(lambda: folders.blocked(str(repo)) is None)

    def denied(folder):
        raise PermissionError(1, "Operation not permitted")
    monkeypatch.setattr(folders.os, "scandir", denied)
    assert "Operation not permitted" in refused("folder_blocked", stage.team, repo, "a").message


def test_same_request_runs_once(stage, repo):
    first = stage.team(repo, "a", request_id="one")
    assert stage.team(repo, "a", request_id="one") == first and len(stage.core.rooms(OWNER)) == 1
    said = stage.core.say(WEB, first["room"], text="x", request_id="one")  # another door, another request
    assert said == stage.core.say(WEB, first["room"], text="x", request_id="one")
    assert len(stage.messages(first["room"], "ask")) == 2


def test_scopes(stage, repo, home):
    configure(home, repo)
    core = stage.core
    other = stage.team(repo, "z")["room"]
    core.cancel(OWNER, other)
    tried = []

    def act(seat, spec, tools):
        refused("not_allowed", tools.start_team, task="x", seats=[{"harness": "claude"}], cwd=str(repo))
        refused("not_allowed", tools.say, other, text="x")
        refused("not_allowed", tools.rooms)
        refused("not_found", tools.transcript, other)
        tried.append(tools.p)
        return "ok"
    stage.act = act
    stage.finish(stage.start().team(repo, "a")["room"])
    assert tried
    refused("turn_over", core.submit_result, tried[0], answer="too late")

    refused("not_allowed", core.start_team, SLACK, task="x", seats=[{"harness": "claude"}], cwd=str(repo))
    refused("unknown_project", core.start_task, SLACK, text="x", project=str(repo))
    refused("not_found", core.room, SLACK, other)
    refused("not_found", core.say, SLACK, other, text="x")
    assert core.rooms(SLACK) == [] and core.events(SLACK, 0)[0] == []
    refused("not_allowed", core.deliveries, WEB)


def test_one_writer_at_a_time_in_a_folder_and_the_page_says_who_is_there(stage, repo, home):
    configure(home, repo)
    stage.core.grant("site", "web", hours=1)
    gate, together = threading.Event(), []

    def act(seat, spec, tools):
        if spec.write:
            together.append(len(stage.core.holding))
        if "first" in spec.prompt.split("## Objective")[1]:
            gate.wait(10)
        return "done"
    stage.act = act
    stage.start()
    talks = [stage.core.say_in_thread(WEB, origin_ref=f"web:{n}", text=n, to=["codex"], project="site")["room"] for n in ("first", "second", "third")]
    until(lambda: len(stage.turns) == 1)
    lead = stage.core.say_in_thread(WEB, origin_ref="web:q", text="a question", project="site")["room"]
    assert stage.finish(lead)["state"] == "done"                      # a lead does not wait, it only reads meanwhile
    [spec] = [spec for seat, spec in stage.turns if seat == "lead"]
    assert not spec.write and "Someone else is changing files in this folder" in spec.prompt
    waits = stage.core.room(WEB, talks[1])["turns"][0]
    assert waits["state"] == "queued" and waits["behind"] == {"seat": "codex", "room": talks[0], "name": "first"}
    gate.set()
    for room in talks:
        assert stage.finish(room)["state"] == "done"
    assert together == [1, 1, 1] and not stage.core.holding
