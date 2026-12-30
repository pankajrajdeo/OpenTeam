"""Skills: folders with a SKILL.md that a member of the crew is given."""
import pytest

from crewroom import skills
from crewroom.core import OWNER, Refused
from stage import WEB, Stage


@pytest.fixture(autouse=True)
def places(tmp_path, monkeypatch):
    """A home folder of its own: the person's skills are not read."""
    monkeypatch.setenv("HOME", str(tmp_path / "user"))
    monkeypatch.setenv("CREWROOM_HOME", str(tmp_path / "home"))
    (tmp_path / "repo").mkdir()
    return {"crewroom": tmp_path / "home" / "skills", "claude": tmp_path / "user" / ".claude" / "skills",
            "codex": tmp_path / "user" / ".codex" / "skills", "shared": tmp_path / "user" / ".agents" / "skills",
            "project": tmp_path / "repo" / ".claude" / "skills"}


@pytest.fixture
def stage(tmp_path):
    made = Stage(tmp_path / "home")
    (tmp_path / "home").mkdir(exist_ok=True)
    yield made
    made.stop()


def make(root, folder, text=None):
    (root / folder).mkdir(parents=True)
    (root / folder / "SKILL.md").write_bytes(text if isinstance(text, bytes) else
                                             (text if text is not None else f"---\nname: {folder}\ndescription: Does {folder}.\n---\nSteps.\n").encode())
    return (root / folder).resolve()


def test_skills_are_found_in_every_place_with_what_they_are_for(places, tmp_path):
    for place in ("crewroom", "claude", "codex", "shared", "project"):
        make(places[place], f"skill-{place}")
    make(places["claude"], "long", '---\nname: "figures"\ndescription: >\n  Makes figures\n  for a paper.\n---\n')
    found = skills.find(str(tmp_path / "repo"))
    assert {name: s["from"] for name, s in found.items()} == {
        "figures": "Claude Code", "skill-claude": "Claude Code", "skill-codex": "Codex", "skill-crewroom": "Crewroom",
        "skill-project": "Project", "skill-shared": "Shared"}
    assert found["figures"]["description"] == "Makes figures for a paper."
    assert "skill-project" not in skills.find()


def test_a_bad_skill_file_does_not_hide_the_others(places):
    root = places["claude"]
    make(root, "plain", "No head at all.\n")
    make(root, "binary", b"---\nname: \xff\xfe\ndescription:\n---\n")
    make(root, "empty-name", "---\nname:\ndescription: x\n---\n")
    make(root, "open-head", "---\nname: never-closed\n")
    make(root, "good")
    (root / "no-file").mkdir()
    (root / "folder-as-file" / "SKILL.md").mkdir(parents=True)
    (root / "a-file").write_text("not a folder")
    found = skills.find()
    assert set(found) == {"plain", "��", "empty-name", "open-head", "good"}
    assert found["plain"]["description"] == ""


def test_of_two_skills_with_one_name_the_one_of_crewroom_counts(places):
    for place in ("codex", "claude", "crewroom"):
        make(places[place], "review", f"---\nname: review\ndescription: from {place}\n---\n")
    assert skills.find()["review"]["description"] == "from crewroom"


@pytest.mark.xfail(strict=True, reason="find() says the project's own skills come first, but those of Crewroom and of the person "
                                       "win; letting a repository replace a member's skill is a decision")
def test_a_skill_of_the_project_comes_before_one_of_the_same_name(places, tmp_path):
    make(places["crewroom"], "review")
    mine = make(places["project"], "review")
    assert skills.find(str(tmp_path / "repo"))["review"]["folder"] == str(mine)


def test_a_member_is_told_its_skills_and_may_read_their_folders(places, stage):
    folder = make(places["claude"], "figures")
    make(places["claude"], "other")
    stage.core.save_member(WEB, name="ada", harness="claude", skills=["figures", "figures"])
    stage.start()
    room = stage.core.say_in_thread(WEB, origin_ref="web:1", text="Plot it.", to=["ada"])["room"]
    stage.finish(room)
    _, spec = stage.turns[0]
    assert "figures" in spec.prompt and "Does figures." in spec.prompt and str(folder) in spec.prompt
    assert "Does other." not in spec.prompt
    assert str(folder) in spec.reads and len(spec.reads) == 1


def test_a_removed_skill_is_named_to_a_new_caller_and_an_open_conversation_goes_on(places, stage):
    folder = make(places["crewroom"], "figures")
    stage.core.save_member(WEB, name="ada", harness="claude", skills=["figures"])
    stage.start()
    room = stage.core.say_in_thread(WEB, origin_ref="web:1", text="Plot it.", to=["ada"])["room"]
    stage.finish(room)
    (folder / "SKILL.md").unlink()
    stage.core.say(OWNER, room, text="Again.")
    assert stage.finish(room)["state"] == "done" and stage.turns[-1][1].reads == []
    with pytest.raises(Refused) as caught:
        stage.core.say_in_thread(WEB, origin_ref="web:2", text="Plot it.", to=["ada"])
    assert caught.value.code == "unknown_skill" and "figures" in caught.value.message


def test_a_skill_that_is_not_there_cannot_be_given(places, stage):
    make(places["claude"], "figures")
    for names in (["nothing"], "figures", ["figures"] * 21):
        with pytest.raises(Refused):
            stage.core.save_member(WEB, name="ada", harness="claude", skills=names)
    assert stage.core.members() == []
