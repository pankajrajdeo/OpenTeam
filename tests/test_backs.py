"""Going back: the states of files, who goes back and how, and that nothing set aside is ever heard of again."""
import json
import subprocess
import threading
import time
from pathlib import Path

import pytest
from stage import AGENT, OWNER, WEB, Stage, git, until

from openteam.agents.adapters import TurnResult
from openteam.engine import backs
from openteam.projects import states
from openteam.system.callers import Refused
from openteam.system.config import home as own_home


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "user"))
    (tmp_path / "home").mkdir()
    (tmp_path / "user").mkdir()
    return tmp_path / "home"


@pytest.fixture
def repo(tmp_path, home):
    folder = tmp_path / "site"
    folder.mkdir()
    (folder / "a.py").write_text("".join(f"line {n}\n" for n in range(1, 13)))
    git(folder, "init", "-q", "-b", "main")
    git(folder, "add", ".")
    git(folder, "commit", "-qm", "first")
    (home / "config.toml").write_text(f'[projects]\nsite = "{folder.resolve()}"\n[lead]\nharness = "codex"\n')
    return folder.resolve()


# ---- files ---------------------------------------------------------------------------------------------------

class Folder:
    """A folder whose states are kept, as the turns of members and the person change it."""
    def __init__(self, repo):
        self.repo, self.count = repo, 0
        self.start = self.save()

    def save(self):
        self.count += 1
        return states.save(str(self.repo), f"refs/openteam/t/{self.count}", "t")[0]

    def line(self, number, text):
        lines = (self.repo / "a.py").read_text().splitlines()
        lines[number - 1] = text
        (self.repo / "a.py").write_text("\n".join(lines) + "\n")

    def turn(self, change):
        before = self.save()
        change()
        return self.save(), before

    def back(self, *changes):
        now = self.save()
        target, unfit = states.fit(str(self.repo), now, list(reversed(changes)))
        states.lay(str(self.repo), now, target)
        return unfit

    def text(self):
        return (self.repo / "a.py").read_text().splitlines()


def test_only_the_chosen_changes_are_taken_out_of_the_files(repo):
    here = Folder(repo)
    (repo / "logo.bin").write_bytes(b"\0one")
    (repo / "old.py").write_text("old\n")
    (repo / "ünd so.txt").write_bytes(b"caf\xe9\r\n")
    begun = here.save()

    def codex():
        here.line(3, "codex")
        (repo / "new.py").write_text("new\n")
        (repo / "old.py").unlink()
        (repo / "logo.bin").write_bytes(b"\0two")
        (repo / "ünd so.txt").write_bytes(b"th\xe9\r\n")
    first = here.turn(codex)
    here.line(10, "mine")                                        # the person, between the two
    second = here.turn(lambda: here.line(6, "claude"))

    assert here.back(first) == []                                # one of two members
    assert [here.text()[n] for n in (2, 5, 9)] == ["line 3", "claude", "mine"]
    assert not (repo / "new.py").exists() and (repo / "old.py").read_text() == "old\n"
    assert (repo / "logo.bin").read_bytes() == b"\0one" and (repo / "ünd so.txt").read_bytes() == b"caf\xe9\r\n"
    assert here.back(second) == [] and here.text()[9] == "mine"
    here.line(10, "line 10")
    assert not subprocess.run(["git", "-C", repo, "diff", "--quiet", begun, "--", "a.py"]).returncode      # exactly as it was


def test_a_file_that_the_person_changed_at_the_same_place_stays_whole_and_is_named(repo):
    here = Folder(repo)
    (repo / "logo.bin").write_bytes(b"\0one")

    def codex():
        here.line(3, "codex")
        here.line(12, "codex")
        (repo / "logo.bin").write_bytes(b"\0two")
        (repo / "b.py").write_text("b\n")
        (repo / "c.py").write_text("c\n")
    change = here.turn(codex)
    here.line(3, "mine")
    (repo / "logo.bin").write_bytes(b"\0mine")
    (repo / "b.py").write_text("b, and mine\n")
    assert here.back(change) == ["a.py", "b.py", "logo.bin"]
    assert here.text()[2] == "mine" and here.text()[11] == "codex"
    assert (repo / "logo.bin").read_bytes() == b"\0mine" and (repo / "b.py").exists() and not (repo / "c.py").exists()
    assert not list((own_home() / "run").iterdir())


# ---- who goes back, and how ------------------------------------------------------------------------------------

@pytest.fixture
def stage(tmp_path, home, monkeypatch):
    monkeypatch.setattr(backs, "WAIT_S", 3)
    made = Stage(tmp_path / "home")
    yield made
    made.stop()


def answers(stage, room):
    return [m for m in stage.core.room(OWNER, room)["messages"] if m["kind"] == "answer"]


@pytest.mark.parametrize("case, after, change, moves", [
    ("all worked", "abc", None, "copy copy copy"),
    ("two worked", "ab", None, "copy copy keep"),
    ("one worked", "b", None, "keep copy keep"),
    ("one worked for the first time", "d", None, "keep keep keep new"),
    ("one failed", "b!", None, "keep copy keep"),
    ("another model since", "ab", "UPDATE seats SET model='big' WHERE name='a'", "fresh copy keep"),
    ("another login since", "ab", "UPDATE seats SET account='other' WHERE name='b'", "copy fresh keep"),
    ("no mark was kept", "ab", "UPDATE turns SET mark=NULL", "fresh copy keep"),            # Codex finds a turn by its time
    ("from before there were marks", "ab", "UPDATE turns SET mark=NULL, session_key=NULL; UPDATE seats SET session_key='[]'", "fresh fresh keep"),
])
def test_only_those_who_worked_after_the_point_go_back(stage, home, repo, case, after, change, moves):
    (home / "config.toml").write_text((home / "config.toml").read_text() + f'[accounts.codex]\nother = "{home}"\n')
    seats = [{"name": n, "harness": h, "model": "small"} for n, h in zip("abcd", ("claude", "codex", "claude", "codex"))]
    first = seats[:3] + (seats[3:] if "d" in after else [])
    stage.start()
    room = stage.team(repo, *[s for s in first if s["name"] != "d"])["room"]
    stage.finish(room)
    if "d" in after:
        stage.core.db.insert("seats", room=room, position=9, name="d", harness="codex", model="small", write=0, web=0)
    point = answers(stage, room)[-1]["seq"]
    if "!" in after:
        stage.act = lambda *_: TurnResult("failed", error="no")
    stage.core.say(WEB, room, text="more", to=list(after.strip("!")))
    stage.finish(room)
    for one in (change or "").split(";"):
        stage.core.db.run(one or "SELECT 1")
    found = stage.core.backs.preview(WEB, room, seq=point)
    assert " ".join(m["move"] for m in found["moves"]) == moves and found["what"] == "talk"
    assert all(m.get("why") for m in found["members"] if m["move"] == "fresh")


def talk(stage, repo, write=True):
    """Two members, one of them may write; the first request makes a file, the second one more. Returns the room and the first answers."""
    def act(seat, spec, tools):
        if spec.write:
            Path(spec.cwd, f"{len(list(repo.glob('*.txt')))}.txt").write_text("x")
        return f"SECRET-{seat} of the second" if "second" in spec.prompt.split("## Objective")[-1] else f"{seat} of the first"
    stage.act = act
    stage.core.grant("site", "web", hours=1)
    stage.start()
    room = stage.team(repo, {"name": "a", "harness": "claude", "model": "small"}, {"name": "b", "harness": "codex", "model": "small", "write": write}, task="the first")["room"]
    stage.finish(room)
    said = answers(stage, room)
    stage.core.say(WEB, room, text="the second, SECRET too")
    stage.finish(room)
    return room, said


def test_nothing_of_what_was_set_aside_is_heard_of_again(stage, repo):
    room, said = talk(stage, repo)
    asked = next(m for m in stage.messages(room, "ask") if "SECRET" in m["text"])
    old = {s["name"]: s["session_id"] for s in stage.core._seats(room)}
    assert stage.core.backs.go(WEB, room, before=asked["seq"], what="both", request_id="r1")["files"] == 1
    assert not (repo / "1.txt").exists() and (repo / "0.txt").exists()
    heard = []

    def act(seat, spec, tools):
        heard.append(tools.call("read_room")["entries"])
        with pytest.raises(Refused):
            tools.call("read_room", seq=asked["seq"])
        heard.append(tools.call("recall", query="SECRET"))
        return "third"
    stage.act, before = act, len(stage.turns)
    stage.core.say(WEB, room, text="the third")
    stage.finish(room)
    new = stage.turns[before:]
    assert len(new) == 2 and "SECRET" not in json.dumps(heard) + "".join(spec.prompt for _, spec in new)
    for seat, spec in new:                                       # each goes on in a copy of what it knew then
        assert spec.copy_of["session"] == old[seat] and spec.session_id is None and spec.copy_of["mark"]
        assert "does not count, and you do not know it. The files were put back too." in spec.prompt
    assert "SECRET" not in json.dumps([stage.core.result(OWNER, room), stage.core.transcript(OWNER, room), stage.core.room(OWNER, room), stage.core.shelf.export(WEB, room)])
    assert stage.core.result(OWNER, room)["went_back"]["messages"] == 3
    [found] = stage.core.search.find(WEB, "SECRET")              # only the person finds it, and sees what it is
    assert found["aside"] and found["room"] == room
    assert stage.core.state(WEB)["usage_today"]["runs"] == 3     # the work was done, and paid for


def test_going_back_is_undone_until_somebody_goes_on(stage, repo):
    room, said = talk(stage, repo)
    core, last = stage.core, said[-1]["seq"]
    for number, (kind, created) in enumerate((("person", 1), ("member", 1), ("member", time.time())), 1):         # answered, done and planned after the point
        core.db.insert("tasks", number=number, room=room, project="site", title="t", kind=kind, state="done", result="SECRET", after="[]", write=0, by_who="lead", created=created,
                       ended=time.time(), told=1)

    def all_of_it():
        return [core.db.all(f"SELECT * FROM {t} WHERE room=? ORDER BY 1", room) for t in ("messages", "turns", "seats", "tasks", "findings")], sorted(f.name for f in repo.glob("*.txt"))
    was = all_of_it()
    seen = core.backs.preview(WEB, room, seq=last)
    assert seen["what"] == "both" and [f["name"] for f in seen["files"]] == ["1.txt"]
    done = core.backs.go(WEB, room, seq=last, what="both", seen=seen["seen"])
    assert {t["number"]: (t["state"], t["result"]) for t in core.tasks.of(room)} == {1: ("open", None), 2: ("stopped", None)}
    assert all_of_it() != was and core.room(OWNER, room)["backs"][0]["can_undo"]
    assert core.backs.undo(WEB, done["back"])["stays"] == []
    assert all_of_it() == was
    [row] = core.room(OWNER, room)["backs"] or [None]
    assert row["state"] == "undone" and not row["can_undo"]

    done = core.backs.go(WEB, room, seq=last, what="both")
    core.say(WEB, room, text="go on", to=["b"])
    stage.finish(room)
    with pytest.raises(Refused, match="Somebody has written or worked here since"):
        core.backs.undo(WEB, done["back"])
    assert not core.room(OWNER, room)["backs"][-1]["can_undo"]


def test_a_member_that_cannot_go_back_starts_fresh_once(stage, repo):
    room, said = talk(stage, repo, write=False)
    old = {s["session_id"] for s in stage.core._seats(room)}
    stage.core.backs.go(WEB, room, seq=said[-1]["seq"], what="talk")
    before = len(stage.turns)
    stage.act = lambda seat, spec, tools: TurnResult("session_lost", error="it has no such message") if spec.copy_of else "fresh"
    stage.core.say(WEB, room, text="the third", to=["a"])
    result = stage.finish(room)
    first, second = [spec for _, spec in stage.turns[before:]]
    assert first.copy_of and not second.copy_of and not {first.session_id, second.session_id} & old
    assert "a of the first" in second.prompt and "SECRET" not in second.prompt
    assert result["answers"][0]["answer"] == "fresh"
    assert result["notices"] == ["a could not go back in its own memory: it has no such message. It starts fresh and reads the conversation up to here."]


def test_files_wait_for_the_others_who_change_them(stage, repo):
    room, said = talk(stage, repo)
    core, hold = stage.core, threading.Event()

    def act(seat, spec, tools):
        while not hold.wait(0.02):                              # a process that takes a moment to end
            pass
        return "late"
    stage.act = act
    other = stage.team(repo, {"name": "z", "harness": "codex", "model": "small", "write": True})["room"]
    until(lambda: core.holding)
    with pytest.raises(Refused, match="Z is changing this folder"):
        core.backs.go(WEB, room, seq=said[-1]["seq"], what="both")
    assert core.backs.go(WEB, room, seq=said[-1]["seq"], what="talk")["count"] == 3          # the words alone can go
    hold.set()
    stage.finish(other)

    hold.clear()
    core.say(WEB, other, text="and then")
    until(lambda: core.holding)
    ask = stage.messages(other, "ask")[-1]["seq"]
    with pytest.raises(Refused, match="still at work"):
        core.backs.go(WEB, other, before=ask, what="both")
    assert core.backs.go(WEB, other, before=ask, what="both", stop=True)["count"] >= 1
    assert not core.holding and not core.signals and len(core.room(OWNER, other)["runs"]) == 1


def test_a_crash_while_going_back_leaves_everything_as_it_was(stage, repo, monkeypatch):
    room, said = talk(stage, repo)
    core = stage.core
    (repo / "mine.txt").write_text("mine")
    monkeypatch.setattr(core.backs, "_mark", lambda *_: (_ for _ in ()).throw(KeyboardInterrupt))
    monkeypatch.setattr(core.backs, "_put_back", lambda *_: None)        # nothing more happens in this process
    with pytest.raises(KeyboardInterrupt):
        core.backs.go(WEB, room, seq=said[-1]["seq"], what="both")
    assert not (repo / "1.txt").exists()
    monkeypatch.undo()
    core.backs.recover()
    assert (repo / "1.txt").exists() and (repo / "mine.txt").read_text() == "mine"
    assert len(answers(stage, room)) == 4 and core.backs.of_room(room) == []
    assert "The files are as they were." in stage.messages(room)[-1]["text"]


def test_a_deleted_conversation_takes_along_what_was_set_aside(stage, repo):
    core = stage.core
    stage.act = lambda seat, spec, tools: Path(spec.cwd, f"{time.time_ns()}.txt").write_text("x") and "SECRET"
    stage.start()
    core.grant("site", "web", hours=1)
    room = core.say_in_thread(WEB, origin_ref="web:1", text="first", to=["codex"], project="site", access="write", place={})["room"]
    stage.finish(room)
    later = core.say_in_thread(WEB, origin_ref="web:1", text="SECRET", to=["claude"], project="site", access="write", place={})["room"]       # a room that began after the point
    stage.finish(later)
    core.backs.go(WEB, room, seq=answers(stage, room)[0]["seq"], what="both")
    with pytest.raises(Refused, match="The person went back"):
        core.status(OWNER, later)
    assert git(repo, "for-each-ref", "refs/openteam/e/") and core.db.one("SELECT 1 FROM main.rooms WHERE id=?", later)
    core.forget(WEB, room)
    for table in ("main.rooms", "main.messages", "main.turns", "main.runs", "main.tasks", "seats", "edits", "backs", "deliveries", "steps", "checks"):
        assert core.db.value(f"SELECT count(*) FROM {table}") == 0, table
    assert git(repo, "for-each-ref", "refs/openteam/") == "" and not core.search.find(WEB, "SECRET")


# ---- two ways from one point -----------------------------------------------------------------------------------

def test_a_branch_has_its_own_files_and_memories_and_the_original_stays(stage, repo):
    room, said = talk(stage, repo)
    core, last = stage.core, said[-1]["seq"]
    (repo / "mine.txt").write_text("written by the person since")
    was = stage.core.room(OWNER, room)
    old = {s["name"]: s["session_id"] for s in core._seats(room)}
    made = core.branches.branch(WEB, room, seq=last, request_id="b1")
    assert core.branches.branch(WEB, room, seq=last, request_id="b1") == made
    there = core.room(OWNER, made["room"])
    folder = Path(there["room"]["cwd"])
    assert folder != repo and (folder / "0.txt").exists() and not (folder / "1.txt").exists() and not (folder / "mine.txt").exists()       # the files of the point
    assert [m["text"] for m in there["messages"][:-1]] == [m["text"] for m in was["messages"] if m["seq"] <= last]
    assert "SECRET" not in json.dumps(there)

    before = len(stage.turns)
    stage.act = lambda seat, spec, tools: spec.write and Path(spec.cwd, "branch.txt").write_text("x") and "" or tools.call("read_room", seq=last)["entries"][0]["text"]       # its old number still leads there
    core.say(WEB, made["room"], text="the other way")
    assert all(a["answer"] == said[-1]["text"] for a in stage.finish(made["room"])["answers"])
    for seat, spec in stage.turns[before:]:                      # each in a copy, nothing twice, and nothing in the old folder
        assert spec.cwd == str(folder) and spec.session_id is None and spec.copy_of["session"] == old[seat]
        assert "SECRET" not in spec.prompt
        assert f"{seat} of the first" not in spec.prompt and "do not hand out the same tasks" in spec.prompt
    new = {s["name"]: s["session_id"] for s in core._seats(made["room"])}
    assert not set(new.values()) & set(old.values()) and {s["name"]: s["session_id"] for s in core._seats(room)} == old
    assert (folder / "branch.txt").exists() and not (repo / "branch.txt").exists() and (repo / "1.txt").exists()
    now = core.room(OWNER, room)
    assert [now[k] for k in ("messages", "turns", "runs")] == [was[k] for k in ("messages", "turns", "runs")]

    ask = next(m for m in stage.messages(made["room"], "ask") if m["text"] == "the other way")       # back to where the branch began: as they were then
    core.backs.go(WEB, made["room"], before=ask["seq"], what="both")
    core.say(WEB, made["room"], text="once more")
    stage.finish(made["room"])
    assert all(spec.copy_of["session"] == old[seat] and f"{seat} of the first" not in spec.prompt for seat, spec in stage.turns[-2:])


def test_keeping_a_branch_takes_all_of_it_or_nothing(stage, repo):
    room, said = talk(stage, repo)                               # 0.txt before the point, 1.txt after it
    core = stage.core
    branch = core.branches.branch(WEB, room, seq=said[-1]["seq"])["room"]
    folder = Path(core.room(OWNER, branch)["room"]["cwd"])
    (folder / "a.py").write_text((folder / "a.py").read_text().replace("line 3\n", "three\n"))
    (folder / "new.txt").write_text("new")
    lines = (repo / "a.py").read_text()
    (repo / "a.py").write_text(lines.replace("line 3\n", "mine\n"))
    look = core.branches.compare(WEB, branch)
    assert look["stuck"] == ["a.py"] and {f["name"]: (bool(f["original"]), bool(f["branch"])) for f in look["files"]} == {"1.txt": (True, False), "a.py": (False, True), "new.txt": (False, True)}
    with pytest.raises(Refused, match=r"a\.py\. Nothing was changed"):
        core.branches.keep(WEB, branch, seen=look["seen"])
    assert (repo / "1.txt").exists() and not (repo / "new.txt").exists()

    (repo / "a.py").write_text(lines.replace("line 10\n", "mine\n"))        # another place: both hold
    kept = core.branches.keep(WEB, branch)
    text = (repo / "a.py").read_text()
    assert kept["room"] == room and not (repo / "1.txt").exists() and (repo / "new.txt").exists() and "three\n" in text and "mine\n" in text
    with pytest.raises(Refused, match="no files"):
        core.branches.keep(WEB, branch)                          # what is kept is not put in twice
    assert core.backs.undo(WEB, kept["back"])["stays"] == []
    assert (repo / "1.txt").exists() and not (repo / "new.txt").exists() and (repo / "a.py").read_text() == lines.replace("line 10\n", "mine\n")
    core.branches.keep(WEB, branch)
    assert (repo / "new.txt").exists()


def test_the_files_go_back_to_a_step_inside_an_answer(stage, repo):
    room, said = talk(stage, repo)
    core, saved = stage.core, lambda title: core.db.one("SELECT * FROM steps WHERE title=? AND saved IS NOT NULL", title)

    def act(seat, spec, tools):
        for name in ("one", "two") if spec.write else ():
            tools.step({"key": name, "kind": "command", "title": f"make {name}", "state": "running"})
            (repo / f"{name}.txt").write_text(name)
            tools.step({"key": name, "state": "done"})
            until(lambda: saved(f"make {name}"))
        (repo / "end.txt").write_text("end")
        return "made"
    stage.act = act
    core.say(WEB, room, text="the third", to=["b"])
    stage.finish(room)
    old, step = {s["name"]: s["session_id"] for s in core._seats(room)}, saved("make one")
    core.branches.branch(WEB, room, seq=said[-1]["seq"])          # its copies have an old time and a new number
    done = core.backs.go(WEB, room, step=step["id"])
    assert (repo / "one.txt").exists() and (repo / "1.txt").exists() and not (repo / "two.txt").exists() and not (repo / "end.txt").exists()
    assert {s["name"]: s["session_id"] for s in core._seats(room)} == old and done["count"] == 0          # its memory stays, and it is told
    stage.act = lambda *_: "fourth"
    core.say(WEB, room, text="the fourth", to=["b"])
    stage.finish(room)
    assert "took back the changes since the step “make one”" in stage.prompts("b")[-1]
