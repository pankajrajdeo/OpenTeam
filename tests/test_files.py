"""Files that the person gives to the agents, and pictures and files that the agents show."""
import io
import os
import struct
from pathlib import Path

import pytest
from stage import SLACK, WEB, until
from test_server import Client, site  # noqa: F401, F811  the server inside the test

from openteam.system.callers import OWNER, Refused

PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">II", 7, 3) + b"\x08\x02\x00\x00\x00\x00\x00\x00\x00"


def upload(core, name, data=b"hello"):
    return core.files.receive(name, io.BytesIO(data), len(data))


def stored(core, ident):
    return core.files.path(core.db.one("SELECT * FROM files WHERE id=?", ident))


def refused(code, call, *args, **kwargs):
    with pytest.raises(Refused) as caught:
        call(*args, **kwargs)
    assert caught.value.code == code, caught.value.message


# ---- uploads ----------------------------------------------------------------------------------------


def test_a_file_name_cannot_leave_its_folder_or_hide(stage, home):
    for sent, kept in (("../../etc/passwd", "_.._etc_passwd"), (".env", "env"), ("a\x00b\nc.txt", "a_b_c.txt"), ("..", "file")):
        made = upload(stage.core, sent)
        assert made["name"] == kept and stored(stage.core, made["id"]).parent == home / "files" / made["id"]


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

def test_the_page_fetches_files_and_a_seat_or_a_chat_app_does_not_fetch_those_of_others(site):  # noqa: F811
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
