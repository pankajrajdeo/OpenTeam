"""Projects: adding one from the page, separate copies, what changed there, and taking it back."""
import os
import subprocess
from pathlib import Path

import pytest
from stage import WEB, Stage, git
from test_server import site  # noqa: F401  the server inside the test

from openteam.crew import joining
from openteam.projects import begin, folders as projects  # noqa: F401  the first adds routes
from openteam.system import config, routes
from openteam.system.callers import OWNER, Refused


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


@pytest.fixture
def stage(home):
    made = Stage(home)
    yield made
    made.stop()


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
    assert ask(site, "POST", "/api/projects", {"folder": "~/work/paper", "name": "article", "was": "paper"})["name"] == "article"
    assert list(config.load()["projects"]) == ["article"]
    assert ask(site, "POST", "/api/projects/article/delete", {}) == {"removed": "article"} and not config.load()["projects"]


def test_a_folder_that_is_missing_hidden_or_too_wide_cannot_be_added(site, tmp_path, user):
    (user / ".ssh").mkdir()
    (tmp_path / "file.txt").write_text("x")
    for folder in ("", "relative/place", "~/nothing-here", "~", tmp_path, "/", "~/.ssh", tmp_path / "file.txt"):
        assert ask(site, "POST", "/api/projects", {"folder": str(folder), "name": "x"}) == "bad_folder", folder
    assert not config.load()["projects"]


def test_a_system_folder_cannot_be_added(site):
    assert ask(site, "POST", "/api/projects", {"folder": "/etc", "name": "etc"}) == "bad_folder"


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


def test_a_team_that_the_lead_starts_works_in_the_same_copy(stage, repo):
    seen = {}

    def act(seat, spec, tools):
        seen[seat] = spec.cwd
        if seat == "lead" and len(seen) == 1:
            stage.core.start_team(tools.p, task="look", project="site", seats=[{"harness": "claude", "name": "a"}])
        return "done"
    stage.act = act
    stage.start()
    room = stage.core.start_task(WEB, text="look", project="site", place={})["room"]
    stage.finish(room)
    assert seen["a"] == seen["lead"] != str(repo)


def test_a_copy_has_the_ignored_files_that_the_project_names(stage, repo):
    (repo / ".gitignore").write_text("*.local\n")
    (repo / ".worktreeinclude").write_text("# settings\nsettings.local\n")
    (repo / "settings.local").write_text("s")
    (repo / "other.local").write_text("o")
    seen = {}
    stage.act = lambda seat, spec, tools: seen.setdefault("there", sorted(p.name for p in Path(spec.cwd).glob("*.local"))) and "ok"
    stage.start()
    stage.finish(stage.core.start_task(WEB, text="look", project="site", place={})["room"])
    assert seen["there"] == ["settings.local"]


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


def test_a_copy_needs_git_and_an_existing_branch(stage, repo, tmp_path, home):
    plain = tmp_path / "plain"
    plain.mkdir()
    (home / "config.toml").write_text(f'[projects]\nsite = "{repo}"\nplain = "{plain}"\n')
    for project, branch, code in (("plain", None, "no_git"), ("site", "nope", "unknown_branch"), ("site", "--force", "unknown_branch")):
        with pytest.raises(Refused) as caught:
            stage.core.start_task(WEB, text="x", project=project, place={"branch": branch})
        assert caught.value.code == code
    assert not stage.core.db.all("SELECT * FROM rooms")


def test_a_copy_with_changes_is_kept_until_they_are_saved(stage, repo):
    room = run(stage, repo, writes(new_py="n\n"), place={})
    folder = Path(stage.core.room(OWNER, room)["room"]["cwd"])
    with pytest.raises(Refused) as caught:
        route(stage, "POST", f"/api/rooms/{room}/copy", {"do": "remove"})
    assert caught.value.code == "not_saved" and (folder / "new.py").exists()
    stage.core.delete_room(room)
    assert (folder / "new.py").exists()                     # deleting the conversation does not throw work away


def test_saved_work_stays_on_the_branch_when_the_copy_goes(stage, repo):
    room = run(stage, repo, writes(new_py="n\n"), place={})
    info = stage.core.room(OWNER, room)["room"]
    route(stage, "POST", f"/api/rooms/{room}/copy", {"do": "save", "message": "keep"})
    assert [f["name"] for f in changes(stage, room)["files"]] == ["new.py"]          # everything since the copy was made
    route(stage, "POST", f"/api/rooms/{room}/copy", {"do": "remove"})
    assert not Path(info["cwd"]).exists() and says(repo, "show", f"{info['branch']}:new.py") == "n"
    with pytest.raises(Refused) as caught:
        stage.core.say(WEB, room, text="more")
    assert caught.value.code == "copy_gone"


def test_a_copy_of_a_checkout_without_a_branch_still_shows_its_saved_work(stage, repo):
    git(repo, "checkout", "-q", "--detach")
    room = run(stage, repo, writes(new_py="n\n"), place={})
    route(stage, "POST", f"/api/rooms/{room}/copy", {"do": "save"})
    assert [f["name"] for f in changes(stage, room)["files"]] == ["new.py"]


def test_deleting_a_conversation_removes_its_unchanged_copy(stage, repo):
    room = run(stage, repo, writes(), place={})
    folder = Path(stage.core.room(OWNER, room)["room"]["cwd"])
    stage.core.delete_room(room)
    assert not folder.exists() and str(folder) not in says(repo, "worktree", "list")


# ---- what changed, and taking it back ---------------------------------------------------------------

def test_undo_puts_back_what_the_run_changed_and_leaves_the_persons_edits(stage, repo):
    (repo / "b.py").write_text("my edit before\n")
    (repo / "mine.txt").write_text("my new file\n")
    (repo / "a.py").write_text("my uncommitted a\n")
    room = run(stage, repo, writes(a_py="agent\n", made_py="m\n"))
    (repo / "b.py").write_text("my edit after\n")
    (repo / "later.txt").write_text("later\n")
    found = changes(stage, room, last=True)
    assert found["undo"] and [f["name"] for f in found["files"]] == ["a.py", "made.py"]
    assert "-my uncommitted a\n+agent" in found["files"][0]["patch"]
    assert undo(stage, room) == {"restored": ["a.py"], "removed": ["made.py"]}
    assert {p.name: p.read_text() for p in repo.iterdir() if p.is_file()} == {
        "a.py": "my uncommitted a\n", "b.py": "my edit after\n", "mine.txt": "my new file\n", "later.txt": "later\n"}
    assert "took back" in stage.messages(room, "notice")[-1]["text"]


def test_undo_brings_back_a_deleted_file_and_one_that_the_run_committed(stage, repo):
    def act(seat, spec, tools):
        (repo / "a.py").unlink()
        (repo / "b.py").write_text("committed by the agent\n")
        git(repo, "commit", "-qm", "agent", "b.py")
        return "done"
    room = run(stage, repo, act)
    assert undo(stage, room)["restored"] == ["a.py", "b.py"]
    assert (repo / "a.py").read_text() == "one\n" and (repo / "b.py").read_text() == "two\n"


def test_undo_is_refused_for_a_file_changed_again_and_then_nothing_is_undone(stage, repo):
    room = run(stage, repo, writes(a_py="agent\n", b_py="agent\n"))
    (repo / "a.py").write_text("mine, on top of the agent's\n")
    with pytest.raises(Refused) as caught:
        undo(stage, room)
    assert caught.value.code == "changed_since" and "a.py" in caught.value.message
    assert (repo / "b.py").read_text() == "agent\n"


def test_undo_removes_a_folder_of_new_files_that_the_run_made(stage, repo):
    room = run(stage, repo, writes(docs__one_md="1\n", docs__two_md="2\n"))
    assert [f["name"] for f in changes(stage, room, last=True)["files"]] == ["docs/one.md", "docs/two.md"]
    assert undo(stage, room)["removed"] == ["docs/one.md", "docs/two.md"]
    assert not list((repo / "docs").glob("*"))


def test_undo_keeps_the_persons_later_edit_in_a_folder_that_git_does_not_know(stage, repo):
    (repo / "notes").mkdir()
    (repo / "notes" / "mine.md").write_text("mine\n")
    (repo / "notes" / "plan.md").write_text("plan\n")
    room = run(stage, repo, writes(notes__plan_md="agent's plan\n", notes__extra_md="x\n"))
    (repo / "notes" / "mine.md").write_text("edited after the run\n")
    undo(stage, room)
    assert {p.name: p.read_text() for p in (repo / "notes").iterdir()} == {"mine.md": "edited after the run\n", "plan.md": "plan\n"}


def test_undo_leaves_a_repository_that_the_run_made_inside_the_project(stage, repo):
    def act(seat, spec, tools):
        (repo / "a.py").write_text("agent\n")
        (repo / "cloned").mkdir()
        (repo / "cloned" / "x").write_text("x")
        git(repo / "cloned", "init", "-q")
        return "done"
    room = run(stage, repo, act)
    assert undo(stage, room) == {"restored": ["a.py"], "removed": []}
    assert (repo / "cloned" / "x").exists()


def test_a_folder_without_git_shows_no_changes_and_cannot_be_undone(stage, tmp_path, home):
    plain = tmp_path / "plain"
    plain.mkdir()
    (home / "config.toml").write_text(f'[projects]\nsite = "{plain}"\n')
    room = run(stage, plain, writes(a_py="x\n"))
    assert changes(stage, room, last=True) == {"git": False, "branch": None, "base": None, "copy": False, "files": [], "cut": False}
    with pytest.raises(Refused) as caught:
        undo(stage, room)
    assert caught.value.code == "no_snapshot" and (plain / "a.py").read_text() == "x\n"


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

    found = ask("GET", "/api/folders", at=str(within))
    assert [(f["name"], f["branch"], f["project"]) for f in found["folders"]] == [("fresh", "main", "fresh"), ("shop", "main", "shop"), ("shop-2", "main", "shop-2")]
