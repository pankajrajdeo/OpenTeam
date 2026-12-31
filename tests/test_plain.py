"""What a person can allow without seeing it."""
import pytest

from openteam.engine.acts import touches

DANGEROUS = ["rm -rf build", "make test && rm x", "python -c 'import os'", "pytest " + "tests/a_long_file_name.py " * 5]


@pytest.mark.parametrize("command", DANGEROUS)
def test_a_dangerous_or_long_command_is_never_folded(command):
    assert "fold" not in touches("command", {"command": command})


def test_an_everyday_command_folds_but_not_where_something_is_hidden():
    assert touches("command", {"command": "python -m pytest -q"})["fold"]
    assert "fold" not in touches("command", {"command": "make test"}, hidden=True)
