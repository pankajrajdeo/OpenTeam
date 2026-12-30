"""Skills: folders with a SKILL.md that a member of the crew is given."""
import io
import stat
import zipfile

import pytest
from stage import WEB, Stage

from openteam.crew import skill_sources, skills
from openteam.system.callers import OWNER, Refused


@pytest.fixture(autouse=True)
def places(tmp_path, monkeypatch):
    """A home folder of its own: the person's skills are not read."""
    monkeypatch.setenv("HOME", str(tmp_path / "user"))
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    (tmp_path / "repo").mkdir()
    return {"openteam": tmp_path / "home" / "skills", "claude": tmp_path / "user" / ".claude" / "skills",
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
    for place in ("openteam", "claude", "codex", "shared", "project"):
        make(places[place], f"skill-{place}")
    make(places["claude"], "long", '---\nname: "figures"\ndescription: >\n  Makes figures\n  for a paper.\n---\n')
    found = skills.find(str(tmp_path / "repo"))
    assert {name: s["from"] for name, s in found.items()} == {
        "figures": "Claude Code", "skill-claude": "Claude Code", "skill-codex": "Codex", "skill-openteam": "OpenTeam",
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


def test_of_two_skills_with_one_name_the_one_of_openteam_counts(places):
    for place in ("codex", "claude", "openteam"):
        make(places[place], "review", f"---\nname: review\ndescription: from {place}\n---\n")
    assert skills.find()["review"]["description"] == "from openteam"


def test_a_repository_cannot_replace_a_skill_that_a_member_was_given(places, tmp_path):
    mine = make(places["openteam"], "review")
    make(places["project"], "review")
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
    folder = make(places["openteam"], "figures")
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


class Call:
    p = WEB

    def __init__(self, core=None, **args):
        self.core, self.args = core, args


def packed(files, links=(), comment=b""):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as package:
        for name, text in files.items():
            package.writestr(name, text)
        for name in links:
            info = zipfile.ZipInfo(name)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            package.writestr(info, "/etc/passwd")
        package.comment = comment
    out.seek(0)
    return out


HEAD = "---\nname: Figures\ndescription: Makes figures.\n---\n"


def test_a_skill_is_shown_before_it_is_kept_and_only_ours_are_removed(places, stage, tmp_path):
    theirs = make(places["claude"], "other")
    source = make(tmp_path, "figures", HEAD + "Steps.\n")
    (source / "plot.py").write_text("print(1)")
    (source / "data").mkdir()
    (source / "data" / "secret").symlink_to("/etc/passwd")
    seen = skills._look_at(Call(folder=str(source)))
    [one] = seen["skills"]
    assert [(f["path"], f["program"]) for f in one["files"]] == [("SKILL.md", False), ("plot.py", True)] and seen["links"] == 1 and "Steps." in one["text"]
    assert "Figures" not in skills.find(), "looking keeps nothing"
    (source / "plot.py").write_text("print('changed after it was shown')")
    skills._add(Call(token=seen["token"], path=""))
    assert (places["openteam"] / "figures" / "plot.py").read_text() == "print(1)"
    with pytest.raises(Refused, match="already"):
        skills._add(Call(token=seen["token"], path=""))
    stage.core.save_member(WEB, name="ada", harness="claude", skills=["other"])
    stage.core.giving.set("skills", "Figures", ["ada"])
    assert stage.core.members()[0]["skills"] == ["other", "Figures"]
    skills._remove(Call(stage.core, name="Figures"))
    assert not (places["openteam"] / "figures").exists() and source.exists() and stage.core.members()[0]["skills"] == ["other"]
    with pytest.raises(Refused, match="kept in OpenTeam"):
        skills._remove(Call(stage.core, name="other"))
    assert theirs.exists()


@pytest.mark.parametrize("files, links, says", [
    ({"a/SKILL.md": HEAD, "a/../../evil": "x"}, (), "leads outside"), ({"SKILL.md": HEAD, "/etc/x": "x"}, (), "leads outside"), ({"SKILL.md": HEAD, "a\\..\\x": "x"}, (), "leads outside"),
    ({"SKILL.md": HEAD, "big": b"0" * 10_000_001}, (), "at most 10 MB"), ({"SKILL.md": HEAD, **{f"f{i}": "" for i in range(300)}}, (), "at most 300 files"),
    ({"SKILL.md": HEAD, "A": "1", "a": "2"}, (), "same name"), ({"a": "x"}, (), "no SKILL.md"), ({}, ["SKILL.md"], "only a link")])
def test_a_zip_file_that_wants_too_much_is_not_taken(files, links, says):
    with pytest.raises(skill_sources.Trouble, match=says):
        skill_sources.zipped(packed(files, links), "x.zip")


def test_a_skill_from_github_changes_only_after_the_difference_was_seen(places, stage, monkeypatch):
    asked, there = [], {"text": "One.\n"}

    def download(address):
        asked.append(address)
        return packed({"r-main/skills/figures/SKILL.md": HEAD + there["text"], "r-main/README.md": "x", "r-main/../../evil": "x"}, comment=b"a" * 40) if "feature/x" in address else None
    monkeypatch.setattr(skill_sources, "_download", download)
    seen = skills._look_at(Call(github="https://github.com/o/r/tree/feature/x/skills/figures"))
    assert asked == ["https://codeload.github.com/o/r/zip/feature", "https://codeload.github.com/o/r/zip/feature/x"], "a branch may have a slash"
    skills._add(Call(token=seen["token"], path=""))
    assert skills._newer(Call(name="Figures")) == {"changes": []}
    there["text"] = "Two.\n"
    newer = skills._newer(Call(name="Figures"))
    assert "-One.\n+Two." in newer["changes"][0]["diff"] and "One." in (places["openteam"] / "figures" / "SKILL.md").read_text()
    skills._add(Call(token=newer["token"], path="", replace=True))
    assert "Two." in (places["openteam"] / "figures" / "SKILL.md").read_text()
    for wrong in ("https://evil.example/o/r", "https://github.com.evil.example/o/r", "http://github.com/o/r", "https://github.com/o/r/tree/main/../../x", "file:///etc/passwd", "https://u@github.com/o/r"):
        with pytest.raises(Refused, match="GitHub|could not be read"):
            skills._look_at(Call(github=wrong))
    follow = skill_sources._OnlyGitHub().redirect_request
    request = skill_sources.urllib.request.Request("https://codeload.github.com/o/r/zip/main")
    assert follow(request, None, 302, "", {}, "https://evil.example/x") is None and follow(request, None, 302, "", {}, "http://github.com/x") is None
