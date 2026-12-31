"""A change by hand on the page: it loses nobody's work, is nobody else's work, and only the person at this computer makes one."""
import hashlib
import json
import stat

import pytest

from openteam.projects import editing, folders, grep, listing, preview, tree
from openteam.system import routes
from openteam.system.callers import Principal, Refused
from stage import OWNER, WEB, git, refused

LINES = "".join(f"line {n}\n" for n in range(1, 13))


@pytest.fixture(params=["git", "plain"])
def place(request, home, tmp_path):
    folder = tmp_path / "shop"
    folder.mkdir()
    (folder / "a.md").write_text(LINES)
    (folder / "b.md").write_text("b\n")
    if request.param == "git":
        git(folder, "init", "-q")
        git(folder, "add", ".")
        git(folder, "commit", "-qm", "first")
    home.mkdir(exist_ok=True)
    (home / "config.toml").write_text(f'[projects]\nsite = "{folder.resolve()}"\n')
    return folder.resolve()


@pytest.fixture
def shop(place, stage):
    stage.core.grant("site", "web", hours=1)
    stage.folder = place
    return stage.start()


def work(stage, change, room=None):
    """One request in which Ada does this to the files."""
    stage.act = lambda seat, spec, tools: change() or "done"
    if room:
        stage.core.say(WEB, room, text="more")
    else:
        room = stage.team(stage.folder, {"name": "ada", "harness": "claude", "model": "small", "write": True})["room"]
    stage.finish(room)
    return room


def line(file, number, text):
    lines = file.read_text().splitlines()
    lines[number - 1] = text
    file.write_text("\n".join(lines) + "\n")


def mark(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def save(stage, room, name, text, start=None):
    return stage.core.editing.save(WEB, room, name, text, start or mark(stage.folder / name))


def test_a_save_never_lands_on_what_somebody_else_wrote_and_keeps_the_form_of_the_file(shop, monkeypatch):
    file = shop.folder / "a.md"
    room = work(shop, lambda: line(file, 1, "ADA"))
    file.write_bytes(b"\xef\xbb\xbfone\r\ntwo\nthree\r\nf\xc3\xbcnf\r\n")
    file.chmod(0o640)
    save(shop, room, "a.md", "one\ntwo\n3\nfünf\n")
    assert file.read_bytes() == b"\xef\xbb\xbfone\r\ntwo\n3\r\nf\xc3\xbcnf\r\n" and stat.S_IMODE(file.stat().st_mode) == 0o640
    began = mark(file)
    work(shop, lambda: file.write_text("Ada's\n"), room)
    found = refused("changed", save, shop, room, "a.md", "mine\n", began)
    assert found.more == {"who": "Ada", "at": file.stat().st_mtime, "hash": mark(file), "text": "Ada's\n"} and file.read_text() == "Ada's\n"
    begin = shop.core.states.begin
    monkeypatch.setattr(shop.core.states, "begin", lambda *args, **more: (begin(*args, **more), file.write_text("at the last moment\n"))[0])
    refused("changed", save, shop, room, "a.md", "mine\n")
    assert file.read_text() == "at the last moment\n" and not [f for f in shop.folder.iterdir() if f.name.startswith(".openteam")]
    assert not shop.core.db.one("SELECT 1 FROM edits WHERE ended IS NULL")


def test_nothing_hidden_secret_or_outside_is_written(shop, tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    (out / "x.md").write_text("x\n")
    (shop.folder / "way").symlink_to(out)
    (shop.folder / ".env").write_text("A=1\n")
    (shop.folder / "keys.py").write_text('PASSWORD = "hunter2-hunter2"\n')
    (shop.folder / "sub").mkdir()
    (shop.folder / "sub" / "x.md").write_text("x\n")
    room = work(shop, lambda: None)
    for name in ("way/x.md", "../out/x.md", str(out / "x.md"), ".env", "keys.py", "x.md"):          # the last one is sub/x.md, which only reading may guess
        file = next(f for f in (shop.folder / name, shop.folder / "sub" / name) if f.exists())
        with pytest.raises(Refused):
            shop.core.editing.save(WEB, room, name, "mine\n", mark(file))
    begin = shop.core.states.begin

    def swapped(*args, **more):                      # a link takes the place of the folder while the file is being saved
        ident = begin(*args, **more)
        (shop.folder / "sub").rename(shop.folder / "was")
        (shop.folder / "sub").symlink_to(out)
        return ident
    monkeypatch.setattr(shop.core.states, "begin", swapped)
    with pytest.raises(Refused):
        save(shop, room, "sub/x.md", "mine\n")
    assert (out / "x.md").read_text() == (shop.folder / "was" / "x.md").read_text() == "x\n" and len(list(out.iterdir())) == 1


@pytest.mark.parametrize("place", ["plain"], indirect=True)          # who may does not depend on the kind of folder
def test_only_the_person_at_this_computer_changes_files_by_hand(shop):
    for path in ("/api/rooms/r/file", "/api/rooms/r/file-undo", "/api/rooms/r/file-versions", "/api/open", "/api/health", "/api/health/version"):
        _, scopes, here, _ = routes.find("POST", path)
        assert scopes == ("web",) and here, path
    room = work(shop, lambda: None)
    for p in (OWNER, Principal("slack"), Principal("web", device=1)):
        with pytest.raises(Refused):
            shop.core.editing.save(p, room, "a.md", "mine\n", mark(shop.folder / "a.md"))
    assert (shop.folder / "a.md").read_text() == LINES


def test_a_change_by_hand_waits_for_the_member_who_writes_and_is_not_the_members_work(shop):
    file, tried = shop.folder / "a.md", []
    room = work(shop, lambda: line(file, 1, "ADA"))
    before = shop.core._latest(room)["id"]

    def writes():
        tried.append(refused("busy", save, shop, room, "b.md", "mine\n").more)
        line(file, 3, "ADA AGAIN")
    work(shop, writes, room)
    assert tried == [{"who": "Ada"}] and (shop.folder / "b.md").read_text() == "b\n"
    # Between two turns of one run: what the run shows, and what taking it back takes back, is Ada's alone.
    core, run = shop.core, shop.core._latest(room)["id"]
    core.db.update("runs", run, ended=None, state="needs_input")
    done = save(shop, room, "b.md", "mine\n")
    core.db.update("runs", run, ended=core.db.value("SELECT max(ended) FROM edits"), state="done", tree_after=json.dumps(folders.tree(str(shop.folder))))
    assert [f["name"] for f in folders.shown(core, core._room(OWNER, room), run)["files"]] == ["a.md"]
    assert [(m["edit"], m["name"]) for m in folders.shown(core, core._room(OWNER, room))["mine"]] == [(done["edit"], "b.md")]
    core.states.take_back(core._room(OWNER, room), core._run(run))
    assert (shop.folder / "b.md").read_text() == "mine\n" and "ADA AGAIN" not in file.read_text() and "ADA" in file.read_text() and before < run
    work(shop, lambda: None, room)
    assert "changed these files by hand since your last turn: b.md" in shop.prompts("ada")[-1]


def test_going_back_leaves_what_the_person_changed_by_hand(shop):
    file = shop.folder / "a.md"
    room = work(shop, lambda: line(shop.folder / "b.md", 1, "B"))
    point = shop.messages(room, "answer")[-1]["seq"]
    work(shop, lambda: line(file, 2, "ADA"), room)
    save(shop, room, "a.md", file.read_text().replace("line 12", "MINE"))
    core = shop.core
    core.backs.go(WEB, room, seq=point, what="files")
    assert file.read_text() == LINES.replace("line 12", "MINE")
    work(shop, lambda: line(file, 5, "ADA"), room)
    save(shop, room, "a.md", file.read_text().replace("ADA", "BOTH"))
    found = core.backs.preview(WEB, room, seq=point, what="files")
    assert [f["name"] for f in found["stays"]] == ["a.md"] and not found["files"]


def test_earlier_versions_come_back_and_every_change_by_hand_can_be_undone(shop):
    file, core = shop.folder / "a.md", shop.core
    room = work(shop, lambda: line(file, 1, "FIRST"))
    work(shop, lambda: line(file, 1, "SECOND"), room)
    here = core._room(WEB, room)
    found = core.editing.versions(here, file)
    assert [v["words"] for v in found] == ["Now", "Before Ada's change", "When this conversation began"]
    done = core.editing.put_back(WEB, room, "a.md", found[-1]["id"], mark(file))
    assert file.read_text() == LINES and done["hash"] == mark(file)
    again = core.editing.undo(WEB, room, done["edit"])
    assert file.read_text().startswith("SECOND\n")
    line(file, 3, "somebody else")
    assert refused("changed", core.editing.undo, WEB, room, again["edit"]).more["text"] == file.read_text()
    refused("changed", core.editing.put_back, WEB, room, "a.md", found[-1]["id"], done["hash"])
    assert "somebody else" in file.read_text()


@pytest.mark.parametrize("place", ["git"], indirect=True)            # one way of writing a file for both kinds
def test_a_crash_while_a_file_is_saved_leaves_the_old_one_whole(shop, monkeypatch):
    room = work(shop, lambda: None)
    monkeypatch.setattr(editing.os, "rename", lambda *args, **more: (_ for _ in ()).throw(OSError(28, "No space left on device")))
    assert "No space left" in refused("not_saved", save, shop, room, "a.md", "mine\n").message
    assert (shop.folder / "a.md").read_text() == LINES and sorted(f.name for f in shop.folder.iterdir() if f.name != ".git") == ["a.md", "b.md"]
    assert not shop.core.states.mine(shop.core._room(WEB, room))


@pytest.mark.parametrize("place", ["git"], indirect=True)
def test_the_tree_shows_everything_reads_neither_ignored_nor_secret_files_and_a_change_can_be_undone(shop):
    core, folder = shop.core, shop.folder
    (folder / ".gitignore").write_text("build/\n")
    (folder / "build").mkdir()
    (folder / "build" / "out.txt").write_text("needle\n")
    (folder / ".env").write_text("needle=1\n")
    (folder / "src").mkdir()
    (folder / "src" / "a.py").write_text("needle\n")
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "more")
    room = work(shop, lambda: None)
    seen = {e["name"]: e for e in tree.listing(folder, "")["entries"]}
    assert ".git" not in seen and seen["build"]["status"] == "ignored" and "key" in seen[".env"]["marks"] and ".gitignore" in seen
    assert [f["path"] for f in grep.look(folder, {"q": "needle"})["files"]] == ["src/a.py"]
    assert [f["path"] for f in listing.quick(str(folder), "out", [])] == [] and ".env" not in {f["path"] for f in listing.quick(str(folder), ".", [])}
    for hidden in (".git/config", "../x"):
        with pytest.raises(Refused):
            tree.listing(folder, hidden)
    refused("not_shown", preview.inside, str(folder), ".env", True)
    assert preview.inside(str(folder), ".env", True, True).name == ".env" and preview.inside(str(folder), ".gitignore", True).name == ".gitignore"
    tree.make(core, WEB, room, "src", "b.py", False)
    refused("exists", tree.make, core, WEB, room, "src", "b.py", False)
    assert tree.move(core, WEB, room, "src/b.py", "", None)["path"] == "b.py" and (folder / "b.py").exists()
    gone = tree.delete(core, WEB, room, "src/a.py")
    assert not (folder / "src" / "a.py").exists() and gone["edit"]
    tree.undo(core, WEB, room, gone["edit"])
    assert (folder / "src" / "a.py").read_text() == "needle\n"
    (folder / "src" / "kept").mkdir()                   # a folder of which a part cannot be deleted: what went is told, and comes back
    (folder / "src" / "kept" / "c.py").write_text("c\n")
    (folder / "src" / "kept").chmod(0o555)
    part = tree.delete(core, WEB, room, "src")
    (folder / "src" / "kept").chmod(0o755)
    assert part["left"] and not (folder / "src" / "a.py").exists()
    tree.undo(core, WEB, room, part["edit"])
    assert (folder / "src" / "a.py").read_text() == "needle\n" and (folder / "src" / "kept" / "c.py").exists()
    for p in (OWNER, Principal("slack"), Principal("web", device=1)):
        with pytest.raises(Refused):
            tree.delete(core, p, room, "src/a.py")
    refused("invalid", tree.delete, core, WEB, room, "")
    assert (folder / "src" / "a.py").exists()
