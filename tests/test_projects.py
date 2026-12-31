"""Projects: adding one from the page, separate copies, what changed there, and taking it back."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from openteam.crew import joining
from openteam.projects import begin  # noqa: F401  the first adds routes
from openteam.projects import folders as projects
from openteam.system import config, routes
from openteam.system.callers import OWNER, Refused
from stage import WEB, git


@pytest.fixture(autouse=True)
def user(tmp_path, monkeypatch):
    """A home folder of its own, so that neither the person's git settings nor folders are used."""
    folder = tmp_path / "user"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "t")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "t@example.com")
    return folder


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir(exist_ok=True)
    return tmp_path / "home"


@pytest.fixture
def repo(tmp_path, home):
    folder = tmp_path / "site"
    folder.mkdir()
    (folder / "a.py").write_text("one\n")
    (folder / "b.py").write_text("two\n")
    git(folder, "init", "-q", "-b", "main")
    git(folder, "add", ".")
    git(folder, "commit", "-qm", "first")
    (home / "config.toml").write_text(f'[projects]\nsite = "{folder.resolve()}"\n[lead]\nharness = "codex"\n')
    return folder.resolve()


def says(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=True).stdout.strip()


def ask(site, method, path, body=None):
    status, data, _ = site.owner.call(method, path, body)
    return data if status == 200 else data["error"]["code"]


def writes(**files):
    """A member that writes these files; None deletes one."""
    def act(seat, spec, tools):
        for name, text in files.items():
            path = Path(spec.cwd) / name.replace("__", "/").replace("_", ".")
            if text is None:
                path.unlink()
            else:
                path.parent.mkdir(exist_ok=True)
                path.write_text(text)
        return "done"
    return act


def run(stage, repo, act, **more):
    """One write task in the project; returns the room."""
    stage.act = act
    if not stage.scheduler:
        stage.core.grant("site", "web")
        stage.start()
    room = stage.core.start_task(WEB, text="change it", project="site", access="write", **more)["room"]
    stage.finish(room)
    return room


def route(stage, method, path, args):
    from openteam.system import routes
    function, _, _, groups = routes.find(method, path)
    return function(routes.Call(None, stage.core, WEB, args), *groups)


def undo(stage, room):
    return route(stage, "POST", f"/api/rooms/{room}/undo", {"run": stage.core.room(OWNER, room)["runs"][-1]["id"]})


def changes(stage, room, last=False):
    args = {"run": str(stage.core.room(OWNER, room)["runs"][-1]["id"])} if last else {}
    return route(stage, "GET", f"/api/rooms/{room}/changes", args)


# ---- the list of projects ---------------------------------------------------------------------------

def test_a_folder_added_on_the_page_is_a_project(site, tmp_path, user):
    (user / "work" / "paper").mkdir(parents=True)
    assert ask(site, "POST", "/api/projects", {"folder": "~/work/paper"}) == {"name": "paper", "folder": str(user / "work" / "paper")}
    assert config.load()["projects"]["paper"] == str(user / "work" / "paper")
    assert ask(site, "POST", "/api/projects", {"folder": str(tmp_path / "repo"), "name": "paper"}) == "bad_name"
    (user / ".ssh").mkdir()                                      # nothing hidden or too wide
    for folder in ("~", "~/.ssh"):
        assert ask(site, "POST", "/api/projects", {"folder": str(folder), "name": "x"}) == "bad_folder", folder


# ---- separate copies --------------------------------------------------------------------------------

def test_a_separate_copy_leaves_the_project_alone_and_the_whole_conversation_works_there(site, repo, home):
    git(repo, "branch", "other")
    listed = ask(site, "GET", "/api/projects/site/branches")
    assert listed["current"] == "main" == listed["usual"] and sorted(listed["branches"]) == ["main", "other"] and listed["changed"] == 0
    site.core.grant("site", "web")
    folders = []

    def act(seat, spec, tools):
        folders.append(spec.cwd)
        if len(folders) == 1:
            (Path(spec.cwd) / "a.py").write_text("changed in the copy\n")
        return "done"
    site.act = act
    room = site.core.start_task(WEB, text="Fix the thing", project="site", access="write", place={"branch": "other"})["room"]
    site.finish(room)
    site.core.say(WEB, room, text="again")
    site.finish(room)
    assert folders[0] == folders[1] != str(repo)
    assert Path(folders[0]).is_relative_to(home / "copies") and says(folders[0], "branch", "--show-current").startswith("openteam/fix-the-thing-")
    assert (repo / "a.py").read_text() == "one\n" and says(repo, "status", "--porcelain") == ""
    with pytest.raises(Refused) as caught:                  # a branch name is never read as an option of git
        site.core.start_task(WEB, text="x", project="site", place={"branch": "--force"})
    assert caught.value.code == "unknown_branch"


def test_no_program_that_a_repository_names_is_run(repo, tmp_path, monkeypatch):
    """Only the user's own filters run, such as the one of git LFS. What the repository's own would have changed is not saved without it."""
    ran, tool = tmp_path / "ran", tmp_path / "tool"
    tool.write_text(f"#!/bin/sh\necho $1 >> {ran}\ncat\n")
    tool.chmod(0o755)
    (tmp_path / "gitconfig").write_text(f'[filter "mine"]\n\tclean = "{tool} mine"\n\tsmudge = "{tool} mine"\n\trequired = true\n')
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    (repo / ".gitattributes").write_text("*.txt filter=a=b diff=x\n*.md merge=x\n*.dat filter=mine\n")
    for name in ("one.txt", "two.md", "three.dat"):
        (repo / name).write_text("one\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "files")
    ran.unlink()
    for key in ("filter.a=b.clean", "filter.a=b.smudge", "filter.mine.clean", "filter.mine.smudge", "diff.x.textconv", "diff.external", "merge.x.driver", "gpg.program", "core.pager",
                "core.fsmonitor"):
        git(repo, "config", key, f"{tool} theirs")
    git(repo, "config", "commit.gpgSign", "true")
    folder, branch, base = projects.make_copy(str(repo), None, "Work")
    for name in ("one.txt", "two.md", "three.dat"):         # not written in the same second as the index, so git need not read them again
        os.utime(Path(folder) / name, (1, 1)), os.utime(repo / name, (1, 1))
    (Path(folder) / "two.md").write_text("two\n")
    (Path(folder) / "three.dat").write_text("two\n")
    assert projects.tree(folder)["files"].keys() == {"two.md", "three.dat"} and len(projects.diff(folder, base)["files"]) == 2
    assert joining.commit(folder, "Work") is None
    (repo / "two.md").write_text("three\n")
    assert joining.commit(str(repo), "Meanwhile") is None
    assert projects.git(str(repo), "merge", "--no-edit", branch).returncode and "<<<<<<<" in (repo / "two.md").read_text()
    (Path(folder) / "one.txt").write_text("two\n")
    assert projects.files_tree(folder) is None and "a=b" in joining.commit(folder, "More")
    assert set(ran.read_text().split()) == {"mine"}


def test_removing_a_copy_keeps_what_was_not_saved_and_brings_it_back(stage, repo):
    room = run(stage, repo, writes(new_py="n\n"), place={})
    folder = Path(stage.core.room(OWNER, room)["room"]["cwd"])
    (folder / "a.py").write_text("changed by hand\n")
    (folder / "notes").mkdir()
    (folder / "notes" / "mine.txt").write_text("not in git yet\n")
    (folder / "inner").mkdir()
    git(folder / "inner", "init", "-q")
    (folder / "inner" / "x").write_text("x")
    seen = route(stage, "GET", f"/api/rooms/{room}/copy", {})
    assert seen["count"] >= 3 and "a.py" in seen["files"] and "inner" in seen["blocked"]          # a repository inside cannot be kept by this
    with pytest.raises(Refused) as caught:
        route(stage, "POST", f"/api/rooms/{room}/copy", {"do": "remove"})
    assert caught.value.code == "not_saved" and (folder / "new.py").exists()
    shutil.rmtree(folder / "inner")
    info = stage.core.room(OWNER, room)["room"]
    gone = route(stage, "POST", f"/api/rooms/{room}/copy", {"do": "remove"})
    assert not folder.exists() and gone["kept"] >= 3 and says(repo, "rev-parse", "--verify", f"refs/openteam/removed/{gone['undo']}")
    assert stage.core.room(OWNER, room)["room"]["removal"]["id"] == gone["undo"]
    git(repo, "checkout", "-q", info["branch"])                 # the branch moves on while the copy is away
    (repo / "b.py").write_text("committed meanwhile\n")
    git(repo, "commit", "-qam", "meanwhile")
    git(repo, "checkout", "-q", "main")
    done = route(stage, "POST", f"/api/rooms/{room}/copy", {"do": "back", "id": gone["undo"]})
    assert done["stays"] == [] and (folder / "b.py").read_text() == "committed meanwhile\n" and (folder / "a.py").read_text() == "changed by hand\n" and (folder / "notes" / "mine.txt").read_text() == "not in git yet\n"
    assert says(folder, "status", "--porcelain").count("\n") >= 2 and stage.core.room(OWNER, room)["room"]["removal"] is None
    route(stage, "POST", f"/api/rooms/{room}/copy", {"do": "save", "message": "keep"})
    route(stage, "POST", f"/api/rooms/{room}/copy", {"do": "remove"})
    assert not folder.exists() and says(repo, "show", f"{info['branch']}:new.py") == "n"      # saved work stays on the branch
    other = run(stage, repo, writes(more_py="m\n"), place={})
    folder = Path(stage.core.room(OWNER, other)["room"]["cwd"])
    stage.core.delete_room(other)
    assert (folder / "more.py").exists()                    # deleting the conversation does not throw work away


def test_the_states_in_a_git_repository_stay_within_their_room_and_the_oldest_go_first(stage, repo):
    one = run(stage, repo, writes(one_py="1\n"))
    two = run(stage, repo, writes(two_py="2\n"))
    db, gitdir = stage.core.db, str(repo / ".git")
    assert stage.core.states.spent(gitdir) > 0
    stage.core.states._keep_within(gitdir, budget=1 << 40)
    assert not db.one("SELECT 1 FROM edits WHERE before IS NULL")
    stage.core.states._keep_within(gitdir, budget=0)
    gone = db.all("SELECT * FROM edits WHERE before IS NULL")
    assert {g["room"] for g in gone} == {one, two} and all("too much room" in g["why"] for g in gone)
    assert not says(repo, "for-each-ref", "refs/openteam/e/")


# ---- what changed, and taking it back ---------------------------------------------------------------

def test_undo_puts_back_what_the_run_changed_and_leaves_the_persons_edits(stage, repo):
    (repo / "b.py").write_text("my edit before\n")
    (repo / "mine.txt").write_text("my new file\n")
    (repo / "a.py").write_text("my uncommitted a\n")
    (repo / "notes").mkdir()
    (repo / "notes" / "mine.md").write_text("mine\n")

    def act(seat, spec, tools):
        (repo / "a.py").unlink()
        (repo / "made.py").write_text("m\n")
        (repo / "notes" / "mine.md").write_text("agent's\n")
        (repo / "cloned").mkdir()
        (repo / "cloned" / "x").write_text("x")
        git(repo / "cloned", "init", "-q")
        return "done"
    room = run(stage, repo, act)
    (repo / "b.py").write_text("my edit after\n")
    (repo / "later.txt").write_text("later\n")
    found = changes(stage, room, last=True)
    assert found["undo"] and {"a.py", "made.py", "notes/mine.md"} <= {f["name"] for f in found["files"]}
    assert undo(stage, room) == {"restored": ["a.py", "notes/mine.md"], "removed": ["made.py"]}
    assert (repo / "cloned" / "x").exists() and (repo / "notes" / "mine.md").read_text() == "mine\n"
    assert {p.name: p.read_text() for p in repo.iterdir() if p.is_file()} == {
        "a.py": "my uncommitted a\n", "b.py": "my edit after\n", "mine.txt": "my new file\n", "later.txt": "later\n"}
    assert "taken back" in stage.messages(room, "notice")[-1]["text"]


def test_a_project_begins_in_a_new_folder_or_from_github(stage, user, home, monkeypatch):
    """What agents then work in: a repository with a first commit, inside the folder that was chosen, and nothing left over when it fails."""
    def ask(method, path, **args):
        function, scopes, here, _ = routes.find(method, path)
        assert scopes == ("web",) and here                  # the page on this computer, no phone and no agent
        try:
            return function(routes.Call(None, stage.core, WEB, args))
        except Refused as error:
            return error.code

    within = user / "code"
    within.mkdir()
    made = ask("POST", "/api/projects/new", name="fresh", within=str(within))
    assert made == {"name": "fresh", "folder": str(within / "fresh")} and projects.branches(made["folder"])["current"] == "main"
    assert projects.make_copy(made["folder"], None, "try")          # members can work apart from the first day

    source = user / "sources" / "acme" / "shop.git"
    source.mkdir(parents=True)
    git(source, "init", "-q", "-b", "main")
    git(source, "commit", "-q", "--allow-empty", "-m", "first")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(user / "gitconfig"))
    (user / "gitconfig").write_text(f'[url "file://{user}/sources/"]\n\tinsteadOf = https://github.com/\n')
    for address, name in (("acme/shop", None), ("https://github.com/acme/shop/tree/main", "shop-2")):
        ask("POST", "/api/projects/new", **{"from": address, "name": name, "within": str(within)})
    assert says(within / "shop-2", "log", "--format=%s") == "first" and "shop" in config.load()["projects"]

    for body, code in (({"from": "acme/none"}, "not_fetched"), ({"from": "ext::sh -c id"}, "bad_address"), ({"name": "fresh"}, "bad_name"), ({"name": "../up"}, "bad_name"),
                       ({"name": "other", "within": str(user / "no")}, "bad_folder")):
        assert ask("POST", "/api/projects/new", **{"within": str(within), **body}) == code
    assert not (within / "none").exists()

