"""No test may see the settings, the rooms, the token or the CLIs of the person who runs it."""
import os
import socket
import tempfile
from pathlib import Path

import pytest
from stage import Stage, git

from openteam.agents.adapters import ADAPTERS

for name in list(os.environ):
    if name.startswith(("OPENTEAM_", "FAKE_")):
        del os.environ[name]
os.environ["OPENTEAM_HOME"] = tempfile.mkdtemp(prefix="openteam-tests-")
# git knows no name here, as on a fresh computer and in CI: what needs one must bring its own
os.environ["GIT_CONFIG_GLOBAL"] = os.path.join(os.environ["OPENTEAM_HOME"], "gitconfig")
with open(os.environ["GIT_CONFIG_GLOBAL"], "w", encoding="utf-8") as _config:
    _config.write("[user]\n\tuseConfigOnly = true\n[init]\n\tdefaultBranch = main\n")
for variable, program in (*((a.env_var, a.program) for a in ADAPTERS.values()), ("OPENTEAM_COPILOT_BIN", "copilot")):
    os.environ[variable] = str(Path(__file__).parent / "fakes" / program)
socket.getfqdn = lambda name="": name        # the stand-ins for Slack and others need no name; on GitHub's Macs the answer takes long
os.environ["OPENTEAM_GH_BIN"] = str(Path(__file__).parent / "fakes" / "gh")
os.environ["FAKE_GH"] = tempfile.mkdtemp(prefix="openteam-gh-")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("OPENTEAM_PORT", raising=False)
    return tmp_path / "home"


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / "repo"
    folder.mkdir()
    (folder / "a.py").write_text("one\n")
    git(folder, "init", "-q")
    git(folder, "add", ".")
    git(folder, "commit", "-qm", "first")
    return folder.resolve()


@pytest.fixture
def stage(home, tmp_path):
    made = Stage(home)
    yield made
    made.stop()
