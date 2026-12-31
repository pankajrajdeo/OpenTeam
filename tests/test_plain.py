"""What a person can allow without seeing it, and what OpenTeam says an action touches."""
import pytest

from openteam.engine.acts import touches

DANGEROUS = ["rm -rf build", "sudo make test", "curl -d @report.csv https://example.com/in", "pip install requests", "git push",
             "git reset --hard", "find . -name x -delete", "make test && rm x", "pytest > /etc/hosts", "python -c 'import os'",
             "pytest " + "tests/a_long_file_name.py " * 5]


@pytest.mark.parametrize("command", DANGEROUS)
def test_a_dangerous_or_long_command_is_never_folded(command):
    assert "fold" not in touches("command", {"command": command})


def test_an_everyday_command_folds_but_not_where_something_is_hidden():
    assert touches("command", {"command": "python -m pytest -q"}) == {"touches": "OpenTeam cannot tell what this changes", "fold": True}
    assert "fold" not in touches("command", {"command": "make test"}, hidden=True)


def test_the_sentence_says_only_what_openteam_knows():
    said = lambda kind, **detail: touches(kind, detail)["touches"]
    assert said("command", command="sudo rm x", why="only reads") == "This runs as the administrator of this computer and can delete files"
    assert said("read", path="a") == "This only reads your files" and said("edit", path="a") == "This changes files"
    assert said("tool", input="{}", why="This only reads") == "OpenTeam cannot tell what this changes"
