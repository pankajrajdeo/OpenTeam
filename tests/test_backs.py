"""Going back: the states of files, who goes back and how, and that nothing set aside is ever heard of again."""
import subprocess

import pytest
from stage import git

from crewroom.projects import states
from crewroom.system.config import home as own_home


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CREWROOM_HOME", str(tmp_path / "home"))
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
        return states.save(str(self.repo), f"refs/crewroom/t/{self.count}", "t")[0]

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
