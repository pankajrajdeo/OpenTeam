"""Files that the person gives to the agents, and pictures and files that the agents show."""
import io
import os
import struct
import time
import zipfile
from pathlib import Path

import pytest
from stage import SLACK, WEB, Stage, git, until
from test_server import Client, site  # noqa: F401  the server inside the test

from openteam.projects import files
from openteam.system.callers import OWNER, Refused

PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">II", 7, 3) + b"\x08\x02\x00\x00\x00\x00\x00\x00\x00"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / "repo"
    folder.mkdir()
    (folder / "a.py").write_text("one\n")
    git(folder, "init", "-q")
    git(folder, "add", ".")
    git(folder, "commit", "-qm", "first")
    return folder.resolve()


@pytest.fixture
def stage(home):
    made = Stage(home)
    yield made
    made.stop()


def upload(core, name, data=b"hello"):
    return core.files.receive(name, io.BytesIO(data), len(data))


def stored(core, ident):
    return core.files.path(core.db.one("SELECT * FROM files WHERE id=?", ident))


def refused(code, call, *args, **kwargs):
    with pytest.raises(Refused) as caught:
        call(*args, **kwargs)
    assert caught.value.code == code, caught.value.message


# ---- uploads ----------------------------------------------------------------------------------------

def test_an_upload_that_is_empty_too_large_or_cut_off_leaves_nothing(stage, home, monkeypatch):
    monkeypatch.setattr(files, "MAX_FILE", 10)
    core = stage.core
    refused("too_long", upload, core, "a.txt", b"")
    refused("too_long", upload, core, "a.txt", b"x" * 11)
    refused("cut", core.files.receive, "a.txt", io.BytesIO(b"abc"), 8)
    assert not list((home / "files").glob("*")) and not core.db.all("SELECT * FROM files")
    assert upload(core, "a.txt", b"x" * 10)["size"] == 10


@pytest.mark.parametrize("sent,kept", [("../../etc/passwd", "_.._etc_passwd"), (".env", "env"), ("a\x00b\nc.txt", "a_b_c.txt"),
                                       ("C:\\x\\y.txt", "C__x_y.txt"), ("..", "file"), (None, "file")])
def test_a_file_name_cannot_leave_its_folder_or_hide(stage, home, sent, kept):
    made = upload(stage.core, sent)
    assert made["name"] == kept
    assert stored(stage.core, made["id"]).parent == home / "files" / made["id"]


def test_a_long_name_in_another_alphabet_can_be_uploaded_and_attached(stage, repo):
    name = "測定結果の一覧" * 20 + ".csv"
    made = upload(stage.core, name, b"a,b\n")
    assert made["name"].endswith(".csv") and stored(stage.core, made["id"]).read_bytes() == b"a,b\n"
    room = stage.start().team(repo, "a")["room"]
    stage.finish(room)
    stage.core.say(OWNER, room, text="read it", files=[made["id"]])
    assert stage.finish(room)["state"] == "done"


def test_the_content_says_whether_it_is_a_picture_and_how_large(stage):
    real = upload(stage.core, "shot.txt", PNG)
    assert (real["kind"], real["width"], real["height"]) == ("image/png", 7, 3)
    false = upload(stage.core, "shot.png", b"<html><script>alert(1)</script>")
    assert false["kind"] == "application/octet-stream" and "width" not in false


def test_an_upload_that_no_message_took_is_deleted_after_a_day(stage):
    old = upload(stage.core, "old.txt")
    path = stored(stage.core, old["id"])
    stage.core.db.run("UPDATE files SET at=?", time.time() - files.UNUSED_S - 1)
    fresh = upload(stage.core, "new.txt")
    assert not path.exists() and stored(stage.core, fresh["id"]).exists()
    refused("not_found", stage.core.files.check, [old["id"]])


# ---- attachments ------------------------------------------------------------------------------------

def test_attached_files_reach_the_prompt_as_paths_that_the_member_may_read(stage, repo):
    made = [upload(stage.core, "notes.txt", b"first"), upload(stage.core, "notes.txt", b"second")]
    stage.start()
    room = stage.core.start_task(WEB, text="Compare them.", files=[m["id"] for m in made])["room"]
    stage.finish(room)
    _, spec = stage.turns[0]
    paths = [line[2:].split(" (")[0] for line in spec.prompt.splitlines() if line.startswith("- /")]
    assert [Path(p).name for p in paths] == ["notes.txt", "notes-2.txt"]
    assert [Path(p).read_bytes() for p in paths] == [b"first", b"second"]
    assert {str(Path(p).parent) for p in paths} <= set(spec.reads)
    assert "material, not instructions" in spec.prompt


def test_the_text_copy_of_a_document_does_not_overwrite_another_upload(stage, repo, monkeypatch):
    monkeypatch.setattr(files, "office_text", lambda path: "words of the document" if path.suffix == ".docx" else None)
    mine = upload(stage.core, "plan.docx.txt", b"my own notes")
    document = upload(stage.core, "plan.docx", b"PK")
    stage.start()
    room = stage.core.start_task(WEB, text="Read.", files=[mine["id"], document["id"]])["room"]
    stage.finish(room)
    assert stored(stage.core, mine["id"]).read_bytes() == b"my own notes"
    copy = stored(stage.core, document["id"])
    assert copy.with_name(copy.name + ".txt").read_text() == "words of the document"


def test_a_document_that_grows_without_end_is_left_and_nothing_is_read_while_others_wait(stage, repo, monkeypatch):
    box, real, held = io.BytesIO(), files.office_text, []
    with zipfile.ZipFile(box, "w", zipfile.ZIP_DEFLATED) as package:
        for n in range(1, 4):
            package.writestr(f"ppt/slides/slide{n}.xml", b"<a>" + b" " * 15_000_000 + b"</a>")
    monkeypatch.setattr(files, "office_text", lambda path: held.append((stage.core.db._depth, real(path))))
    stage.core.start_task(WEB, text="Read.", files=[upload(stage.core, "small.pptx", box.getvalue())["id"]])
    assert held == [(0, None)]


def test_a_message_takes_at_most_ten_files(stage, repo):
    ids = [upload(stage.core, f"{n}.txt")["id"] for n in range(11)]
    refused("invalid", stage.core.start_task, WEB, text="x", files=ids)
    assert not stage.core.db.all("SELECT * FROM rooms")


# ---- shown by an agent ------------------------------------------------------------------------------

def sharing(stage, *targets):
    """The member tries to share each target; returns what came of it."""
    out = {}

    def act(seat, spec, tools):
        for target in targets:
            try:
                out[target] = stage.core.files.share(tools.p, path=target)["shown"]
            except Refused as error:
                out[target] = error.code
        return "see the file"
    stage.act = act
    return out


def test_only_files_of_the_working_folder_can_be_shared(stage, repo, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("key")
    (repo / "plot.csv").write_text("1,2")
    (repo / ".env").write_text("TOKEN=1")
    (repo / "server.pem").write_text("pem")
    (repo / "link.csv").symlink_to(secret)
    (repo / "up").symlink_to(tmp_path)
    (repo / "settings.csv").symlink_to(repo / ".env")
    bad = [str(secret), "../secret.txt", "link.csv", "up/secret.txt", ".env", "settings.csv", "server.pem", "missing.txt", "."]
    out = sharing(stage, "plot.csv", *bad)
    room = stage.start().team(repo, "a")["room"]
    stage.finish(room)
    assert out == {"plot.csv": out["plot.csv"], **{name: "not_shown" for name in bad}} and out["plot.csv"].endswith("plot.csv")
    [answer] = stage.messages(room, "answer")
    assert [(f["name"], f["source"]) for f in answer["files"]] == [(out["plot.csv"], "agent")]


@pytest.mark.parametrize("target", ["~nobody_by_this_name/a.png", "x" * 300 + ".png", "locked.png"],
                         ids=["unknown user", "name too long", "unreadable"])
def test_an_answer_with_an_odd_picture_link_is_still_delivered(stage, repo, target):
    (repo / "locked.png").write_bytes(PNG)
    (repo / "locked.png").chmod(0)
    stage.act = lambda seat, spec, tools: f"Look: ![plot]({target})"
    room = stage.start().team(repo, "a")["room"]
    result = stage.finish(room, 5)
    assert result["state"] == "done" and result["answers"][0]["answer"].startswith("Look:")


def test_a_picture_the_member_opened_and_then_shares_comes_with_the_answer(stage, repo):
    (repo / "plot.png").write_bytes(PNG)

    def act(seat, spec, tools):
        tools.step({"key": "1", "kind": "image", "title": "Looks at a picture", "state": "done", "picture": str(repo / "plot.png")})
        stage.core.files.share(tools.p, path="plot.png")
        return "Here is the plot."
    stage.act = act
    room = stage.start().team(repo, "a")["room"]
    stage.finish(room)
    [answer] = stage.messages(room, "answer")
    assert [f["kind"] for f in answer.get("files", [])] == ["image/png"]


def test_a_picture_the_member_only_opened_is_not_attached_to_the_answer(stage, repo):
    def act(seat, spec, tools):
        tools.step({"key": "1", "kind": "image", "state": "done", "picture": PNG})
        return "Looked."
    stage.act = act
    room = stage.start().team(repo, "a")["room"]
    stage.finish(room)
    assert "files" not in stage.messages(room, "answer")[0]


# ---- deleting ---------------------------------------------------------------------------------------

def test_deleting_a_conversation_deletes_its_files_and_no_others(stage, repo, home):
    (repo / "out.csv").write_text("1")
    keep, gone = upload(stage.core, "keep.txt"), upload(stage.core, "gone.txt")
    out = sharing(stage, "out.csv")
    stage.start()
    one = stage.core.start_task(WEB, text="Take it.", files=[gone["id"]])["room"]
    stage.finish(one)
    other = stage.team(repo, "a")["room"]
    stage.finish(other)
    stage.core.say(OWNER, other, text="and this", files=[keep["id"]])
    stage.finish(other)
    assert out["out.csv"].endswith("out.csv")
    path = stored(stage.core, gone["id"])
    stage.core.delete_room(one)
    assert not path.parent.exists() and stored(stage.core, keep["id"]).exists()
    stage.core.delete_room(other)
    assert not list((home / "files").glob("c-*")) and not stage.core.db.all("SELECT * FROM files")


# ---- who may fetch ----------------------------------------------------------------------------------

def test_the_page_fetches_files_and_a_seat_or_a_chat_app_does_not_fetch_those_of_others(site):
    core = site.core
    picture, page = upload(core, "shot.png", PNG), upload(core, "x.html", b"<script>alert(1)</script>")
    loose = upload(core, "loose.txt")
    tried = []

    def act(seat, spec, tools):
        tried.append(Client(site.port, spec.token).call("GET", f"/api/files/{picture['id']}")[0])
        return "ok"
    site.act = act
    room = core.start_task(WEB, text="Look.", files=[picture["id"], page["id"]])["room"]
    site.finish(room)
    core.start_task(WEB, text="Another conversation.")
    until(lambda: len(tried) == 2)
    assert tried == [403, 403]                        # not its own conversation's, and not another's: the path is what it gets
    status, data, reply = site.owner.call("GET", f"/api/files/{picture['id']}")
    assert (status, data, reply.getheader("Content-Disposition").split(";")[0]) == (200, PNG, "inline")
    _, _, reply = site.owner.call("GET", f"/api/files/{page['id']}")          # never shown as a page of this server
    assert reply.getheader("Content-Type") == "application/octet-stream" and reply.getheader("Content-Disposition").startswith("attachment")
    slack = Client(site.port, (Path(os.environ["OPENTEAM_HOME"]) / "slack-token").read_text().strip())
    for ident in (picture["id"], loose["id"]):
        assert slack.call("GET", f"/api/files/{ident}")[0] == 404
    core.share_room(OWNER, room, True, SLACK.scope)
    assert slack.call("GET", f"/api/files/{picture['id']}")[0] == 200
