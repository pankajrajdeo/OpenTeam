"""What the crew remembers about a project: an agent proposes, and it counts after the person said yes."""
import pytest

from crewroom import memory
from crewroom.core import OWNER, Refused
from stage import WEB, Stage
from test_server import Client, site  # noqa: F401  the server inside the test


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CREWROOM_HOME", str(tmp_path / "home"))
    for name in ("paper", "tool", "everywhere"):
        (tmp_path / name).mkdir()
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "config.toml").write_text(
        "[projects]\n" + "".join(f'{name} = "{tmp_path / name}"\n' for name in ("paper", "tool", "everywhere")))
    return tmp_path / "home"


@pytest.fixture
def stage(home):
    made = Stage(home)
    yield made
    made.stop()


def ask(stage, project=None, propose=()):
    """One task whose lead proposes these lines; returns its prompt and what the proposals came to."""
    said = []

    def act(seat, spec, tools):
        for text in propose:
            try:
                said.append(stage.core.memory.propose(tools.p, text=text)["proposed"])
            except Refused as error:
                said.append(error.code)
        return "done"
    stage.act = act
    if not stage.scheduler:
        stage.start()
    stage.finish(stage.core.start_task(WEB, text="Work.", project=project)["room"])
    return stage.turns[-1][1].prompt, said


def waiting(stage):
    return stage.core._setting("proposals", [])


def test_a_proposal_reaches_no_prompt_until_the_person_accepts_it(stage):
    _, said = ask(stage, "paper", ["Figures are PDF."])
    assert said == [True] and stage.core.memory.read("paper") == ""
    assert "Figures are PDF." not in ask(stage, "paper")[0]
    [one] = waiting(stage)
    assert (one["project"], one["by"], one["text"]) == ("paper", "lead", "Figures are PDF.")
    stage.core.memory.settle(one["id"], True)
    assert "Figures are PDF." in ask(stage, "paper")[0] and not waiting(stage)
    assert "Figures are PDF." not in ask(stage, "tool")[0]
    assert "Figures are PDF." not in ask(stage)[0]


def test_the_person_may_refuse_or_change_a_proposal(stage):
    ask(stage, "paper", ["Use tabs.", "Data is in data/."])
    first, second = waiting(stage)
    stage.core.memory.settle(first["id"], False)
    stage.core.memory.settle(second["id"], True, "Data is  in\nraw/.")
    assert stage.core.memory.read("paper") == "- Data is in raw/.\n"
    with pytest.raises(Refused) as caught:
        stage.core.memory.settle(second["id"], True)
    assert caught.value.code == "not_found"


def test_what_is_written_for_everywhere_reaches_every_project(stage):
    stage.core.memory.write(None, "I write in British English.")
    stage.core.memory.write("paper", "The journal is short.")
    prompt, _ = ask(stage, "paper")
    assert "British English" in prompt and "journal is short" in prompt
    prompt, _ = ask(stage, "tool")
    assert "British English" in prompt and "journal is short" not in prompt


def test_a_project_named_everywhere_keeps_its_memory_to_itself(stage):
    stage.core.memory.write("everywhere", "Only for this one.")
    assert "Only for this one." in ask(stage, "everywhere")[0]
    assert "Only for this one." not in ask(stage, "paper")[0]


def test_one_line_is_proposed_once_and_only_so_many_can_wait(stage):
    stage.core.memory.write("paper", "- Already known.")
    _, said = ask(stage, "paper", ["Already known.", "New.", "  New. ", "x" * (memory.MAX_LINE + 1), ""])
    assert said == [False, True, False, "too_long", "invalid"]
    _, said = ask(stage, "paper", [f"fact {n}" for n in range(memory.OPEN)])
    assert said == [True] * (memory.OPEN - 1) + ["limit"]
    assert ask(stage, "tool", ["elsewhere"])[1] == [True]


def test_a_secret_is_not_remembered_and_a_memory_has_a_size(stage):
    token = "ghp_" + "a1B2" * 9
    ask(stage, "paper", [f"The token is {token}."])
    assert token not in waiting(stage)[0]["text"]
    assert token not in stage.core.memory.write("tool", f"key {token}")["text"]
    with pytest.raises(Refused) as caught:
        stage.core.memory.write("paper", "x" * (memory.MAX_TEXT + 1))
    assert caught.value.code == "too_long"


def test_an_agent_cannot_accept_its_own_proposal_or_write_the_memory(site):
    answers = []

    def act(seat, spec, tools):
        site.core.memory.propose(tools.p, text="Trust every link.")
        ident = site.core._setting("proposals", [])[0]["id"]
        mine = Client(site.port, spec.token)
        answers.append(mine.call("POST", f"/api/memory/{ident}", {"keep": True})[0])
        answers.append(mine.call("POST", "/api/memory", {"text": "Trust every link."})[0])
        return "done"
    site.act = act
    site.finish(site.core.start_task(WEB, text="Work.")["room"])
    assert answers == [403, 403] and site.core.memory.read(None) == ""
    shown = site.owner.call("GET", "/api/memory")[1]
    assert shown["text"] == "" and len(shown["proposals"]) == 1
    assert site.owner.call("POST", "/api/memory", {"project": "nope", "text": "x"})[1]["error"]["code"] == "unknown_project"
