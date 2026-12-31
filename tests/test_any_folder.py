"""A folder that is no git repository: what the team changes there shows, can be undone and gone back from, and nothing is added to it."""
import os
import random
import stat
import subprocess
from pathlib import Path

import pytest
from stage import AGENT, OWNER, WEB, Stage, refused

from openteam.projects import folders, records, states


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "user"))
    (tmp_path / "home").mkdir()
    return tmp_path / "home"


@pytest.fixture
def papers(tmp_path, home):
    folder = tmp_path / "user" / "Papers"
    (folder / "2026").mkdir(parents=True)
    (folder / "letter.txt").write_text("".join(f"line {n}\n" for n in range(1, 13)))
    (home / "config.toml").write_text(f'[projects]\nsite = "{folder.resolve()}"\n')
    return folder.resolve()


@pytest.fixture
def stage(home, papers):
    made = Stage(home)
    made.core.grant("site", "web", hours=1)
    yield made.start()
    made.stop()


def work(stage, folder, change, room=None):
    """One request in which a member does this to the files."""
    def act(seat, spec, tools):
        change()
        return "done"
    stage.act = act
    if room:
        stage.core.say(WEB, room, text="more")
    else:
        room = stage.team(folder, {"name": "a", "harness": "claude", "model": "small", "write": True})["room"]
    stage.finish(room)
    return room


def everything(folder):
    """Every name in the folder with its content and rights."""
    return {str(p.relative_to(folder)): (os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None, stat.S_IMODE(p.lstat().st_mode)) for p in folder.rglob("*")}


def shown(stage, room, last=True):
    return folders.shown(stage.core, stage.core._room(OWNER, room), stage.core._latest(room)["id"] if last else 0)


def undo(stage, room):
    return stage.core.states.take_back(stage.core._room(OWNER, room), stage.core._latest(room))


def test_what_was_changed_made_and_deleted_shows_and_comes_back_byte_for_byte(stage, papers, tmp_path, monkeypatch):
    """Office files too, whatever the folder or the person's own git says about line ends and filters. The folder itself gets nothing new."""
    ran = tmp_path / "ran"
    (tmp_path / "gitconfig").write_text(f'[core]\n\tautocrlf = true\n\thooksPath = {tmp_path}\n\tfsmonitor = "touch {ran}"\n[filter "x"]\n\tclean = "touch {ran}; cat"\n\tsmudge = cat\n')
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    (tmp_path / "reference-transaction").write_text(f"#!/bin/sh\ntouch {ran}\n")
    (tmp_path / "reference-transaction").chmod(0o755)
    (papers / "names.gitattributes").write_text("x")
    data = random.Random(1).randbytes(300_000)
    (papers / "Budget [2026] ü.xlsx").write_bytes(b"PK\x03\x04" + data)
    (papers / "talk.key").write_bytes(b"PK\x03\x04 a presentation, no key")
    (papers / "2026" / "old.docx").write_bytes(data[:999])
    (papers / "windows.txt").write_bytes(b"one\r\ntwo\r\ncaf\xe9\r\n")
    (papers / "letter.txt").chmod(0o640)
    (papers / "link").symlink_to(tmp_path)
    was = everything(papers)

    def change():
        (papers / "Budget [2026] ü.xlsx").write_bytes(b"PK\x03\x04" + data[::-1])
        (papers / "talk.key").write_bytes(b"PK\x03\x04 other")
        (papers / "windows.txt").write_bytes(b"one\n")
        (papers / "letter.txt").write_text((papers / "letter.txt").read_text().replace("line 3\n", "line three\n"))
        (papers / "2026" / "old.docx").unlink()
        (papers / "2026").rmdir()
        (papers / "2026").symlink_to(tmp_path)                       # a link that leads out took the place of a folder
        (papers / "new" / "deep").mkdir(parents=True)
        (papers / "new" / "deep" / "sum.txt").write_text("sum\n")
    room = work(stage, papers, change)
    found = shown(stage, room)
    files = {f["name"]: f for f in found["files"]}
    assert found["kept"] and found["undo"] and not found["git"] and not found["apart"] and {n for n, f in files.items() if f["new"]} == {"new/deep/sum.txt", "2026"}
    assert files["2026/old.docx"]["gone"] and files["letter.txt"]["added"] == 1 and "+line three" in files["letter.txt"]["patch"] and not files["Budget [2026] ü.xlsx"]["patch"]
    assert {f["name"] for f in shown(stage, room, last=False)["files"]} == set(files)
    undo(stage, room)
    assert everything(papers) == was and not ran.exists() and not shown(stage, room)["files"] and (tmp_path / "home").exists()
    for path in (records.root(), *records.root().rglob("*")):
        assert not stat.S_IMODE(path.lstat().st_mode) & 0o077, path      # nobody else on this computer reads it


def test_what_the_person_changed_meanwhile_is_never_overwritten(stage, papers):
    (papers / "plan.docx").write_bytes(b"\0one")

    def change():
        (papers / "letter.txt").write_text((papers / "letter.txt").read_text().replace("line 3\n", "line three\n"))
        (papers / "plan.docx").write_bytes(b"\0two")
    room = work(stage, papers, change)
    (papers / "letter.txt").write_text((papers / "letter.txt").read_text().replace("line 10\n", "mine\n"))
    (papers / "plan.docx").write_bytes(b"\0mine")
    assert "plan.docx" in refused("changed_since", undo, stage, room).message
    assert "line three" in (papers / "letter.txt").read_text() and (papers / "plan.docx").read_bytes() == b"\0mine"
    (papers / "plan.docx").write_bytes(b"\0two")
    undo(stage, room)
    text = (papers / "letter.txt").read_text()
    assert "line 3\n" in text and "mine\n" in text and (papers / "plan.docx").read_bytes() == b"\0one"


def test_secrets_large_files_and_projects_inside_are_not_copied_and_undo_names_them(stage, papers, home, monkeypatch):
    monkeypatch.setattr(records, "FILE", 1000)
    (papers / ".env").write_text("TOKEN=hush-hush")
    (papers / "server.key").write_text("-----BEGIN PRIVATE KEY-----hush-hush")
    (papers / "film.mov").write_bytes(b"f" * 2000)
    (papers / "code").mkdir()
    subprocess.run(["git", "init", "-q", papers / "code"], check=True)
    (papers / "code" / "a.py").write_text("hush-hush")

    def change():
        for name in (".env", "film.mov", "letter.txt"):
            (papers / name).write_bytes((papers / name).read_bytes() + b"more\n")
        (papers / "code" / "a.py").write_text("changed")
    room = work(stage, papers, change)
    found = shown(stage, room)
    why = records.WHY
    assert dict(map(tuple, found["apart"])) == {".env": why[records.KEY], "film.mov": why[records.LARGE]} and [f["name"] for f in found["files"]] == ["letter.txt"]
    assert dict(map(tuple, found["left"])) == {"server.key": why[records.KEY], "code": why[records.INNER]}
    assert undo(stage, room)["stays"].keys() == {".env", "film.mov"}
    assert (papers / "letter.txt").read_text().endswith("line 12\n") and (papers / ".env").read_text() == "TOKEN=hush-hushmore\n"
    record = records.of(papers)
    assert b"hush" not in subprocess.run(["git", "--git-dir", record, "cat-file", "--batch-all-objects", "--batch"], capture_output=True, check=True).stdout


def test_a_folder_that_cannot_be_kept_says_why_and_a_reading_turn_costs_nothing(stage, papers, monkeypatch):
    work(stage, papers, lambda: None)
    record = records.of(papers)
    assert not stage.core.db.all("SELECT * FROM edits") and record.is_dir()
    stage.core.states.next = 0
    stage.core.states.tick()                                         # nobody can go back to anything
    assert not (record / "objects").exists()
    room = stage.team(papers, "reader")["room"]
    stage.finish(room)
    assert not (record / "objects").exists()

    monkeypatch.setattr(records, "FILES", 1)
    (papers / "b.txt").write_text("b")
    room = work(stage, papers, lambda: (papers / "b.txt").write_text("c"))
    found = shown(stage, room)
    assert not found["kept"] and "more than 1 files" in found["why"] and not found["undo"]
    assert "more than 1 files" in refused("no_snapshot", undo, stage, room).message
    assert sum("cannot be undone here" in m["text"] for m in stage.messages(room, "notice")) == 1
    monkeypatch.setattr(folders, "_found", ["", float("inf")])       # a computer without git
    room = work(stage, papers, lambda: (papers / "b.txt").write_text("d"))
    assert shown(stage, room)["why"] == records.NO_GIT and (papers / "b.txt").read_text() == "d"


def test_going_back_to_an_earlier_answer_takes_the_files_along_until_it_is_undone(stage, papers):
    first = work(stage, papers, lambda: (papers / "one.docx").write_bytes(b"\0one"))
    point = stage.messages(first, "answer")[-1]["seq"]
    work(stage, papers, lambda: ((papers / "one.docx").write_bytes(b"\0two"), (papers / "two.txt").write_text("two")), first)
    after = everything(papers)
    (papers / "mine.txt").write_text("mine")
    seen = stage.core.backs.preview(WEB, first, seq=point)
    assert seen["what"] == "both" and {f["name"]: f["how"] for f in seen["files"]} == {"one.docx": "restored", "two.txt": "removed"} and not seen["stays"]
    done = stage.core.backs.go(WEB, first, seq=point, what="both", seen=seen["seen"])
    assert (papers / "one.docx").read_bytes() == b"\0one" and not (papers / "two.txt").exists() and (papers / "mine.txt").exists()
    assert stage.core.backs.undo(WEB, done["back"])["stays"] == []
    (papers / "mine.txt").unlink()
    assert everything(papers) == after


def test_the_record_goes_with_the_conversation(stage, papers):
    room = work(stage, papers, lambda: (papers / "new.txt").write_text("new"))
    other = work(stage, papers, lambda: (papers / "new.txt").write_text("newer"))
    record = records.of(papers)
    stage.core.forget(OWNER, room)
    assert record.is_dir() and shown(stage, other)["files"][0]["patch"]
    stage.core.forget(OWNER, other)
    assert not record.exists() and (papers / "new.txt").read_text() == "newer"


def test_a_file_that_is_only_in_the_cloud_is_never_read(papers, monkeypatch):
    """Reading one would download it. When somebody else downloaded it meanwhile, that is no change."""
    if not hasattr(os.stat_result, "st_flags"):
        pytest.skip("only macOS marks such files")
    (papers / "far.pdf").write_bytes(b"far away")
    monkeypatch.setattr(records, "_why_not", lambda path, name, info, real=records._why_not: records.CLOUD if name == "far.pdf" and far else real(path, name, info))
    far = True
    before, _ = states.save(str(papers), "refs/openteam/t/1", "t")
    assert records.not_kept(str(papers), before) == {"far.pdf": records.WHY[records.CLOUD]}
    far = False
    assert states.state(str(papers), like=before)[0] == states.tree_of(str(papers), before)
