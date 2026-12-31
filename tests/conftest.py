"""No test may see the settings, the rooms, the token or the CLIs of the person who runs it."""
import atexit
import os
import shutil
import socket
import tempfile
import threading
from pathlib import Path

import pytest

from openteam.agents.adapters import ADAPTERS
from openteam.projects import folders as projects
from openteam.server.http import Server
from stage import Client, Hub, Stage, configure, connect, git

for name in list(os.environ):
    if name.startswith(("OPENTEAM_", "FAKE_")):
        del os.environ[name]
for name in ("INVOCATION_ID", "XPC_SERVICE_NAME", "NVM_DIR"):       # GitHub runs the tests as a service, and nobody's shell is to be asked here
    os.environ.pop(name, None)
os.environ["OPENTEAM_HOME"] = tempfile.mkdtemp(prefix="openteam-tests-")
os.environ["OPENTEAM_KEYS"] = "file"          # and no test puts a key into the keychain of the person who runs it
# git knows no name here, as on a fresh computer and in CI: what needs one must bring its own
os.environ["GIT_CONFIG_GLOBAL"] = os.path.join(os.environ["OPENTEAM_HOME"], "gitconfig")
with open(os.environ["GIT_CONFIG_GLOBAL"], "w", encoding="utf-8") as _config:
    _config.write("[user]\n\tuseConfigOnly = true\n[init]\n\tdefaultBranch = main\n")
for variable, program in (*((a.env_var, a.program) for a in ADAPTERS.values()), ("OPENTEAM_COPILOT_BIN", "copilot")):
    os.environ[variable] = str(Path(__file__).parent / "fakes" / program)
socket.getfqdn = lambda name="": name        # the stand-ins for Slack and others need no name; on GitHub's Macs the answer takes long
os.environ["OPENTEAM_GH_BIN"] = str(Path(__file__).parent / "fakes" / "gh")
os.environ["FAKE_GH"] = tempfile.mkdtemp(prefix="openteam-gh-")
for _made in (os.environ["OPENTEAM_HOME"], os.environ["FAKE_GH"]):        # nothing of a run stays behind
    atexit.register(shutil.rmtree, _made, ignore_errors=True)


@pytest.fixture(autouse=True)
def enough_memory(monkeypatch):
    """No turn waits for memory because the computer of the test is short of it: the one test that wants that sets its own reading."""
    monkeypatch.setattr("openteam.engine.turns.free_memory", lambda: (1 << 40, 1 << 41))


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


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The server inside the test, over a stage."""
    home = tmp_path / "home"
    monkeypatch.setenv("OPENTEAM_HOME", str(home))
    monkeypatch.delenv("OPENTEAM_PORT", raising=False)
    (tmp_path / "repo").mkdir()
    stage = Stage(home)
    stage.repo = str((tmp_path / "repo").resolve())
    stage.core.ensure_token_files()
    server = Server(stage.core, 0)
    stage.start()
    server.scheduler = stage.scheduler
    threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
    stage.port = server.server_port
    stage.owner = Client(stage.port, (home / "token").read_text().strip())
    stage.slack = Client(stage.port, (home / "slack-token").read_text().strip())
    stage.teams = Client(stage.port, (home / "teams-token").read_text().strip())
    yield stage
    stage.stop()
    server.shutdown()
    server.server_close()


@pytest.fixture
def hub(tmp_path, monkeypatch):
    made = Hub(tmp_path)
    settings = tmp_path / "gitconfig"
    settings.write_text(f'[user]\n name = Sam\n email = sam@example.com\n[url "{tmp_path}/hub/"]\n insteadOf = https://github.com/\n')
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(settings))
    monkeypatch.setenv("FAKE_GH", str(made.folder))
    return made


@pytest.fixture
def ready(stage, home, repo, hub):
    connect(repo)
    configure(home, repo)
    stage.hub, stage.edits = hub, {"a.py": "two\n"}

    def act(seat, spec, tools):
        if "text of a pull request" in spec.prompt.split("## Objective")[-1]:
            return "Here it is.\n\n**Title: Say two instead of one**\n\nIt said one.\n\nChecked with `make test`."
        for name, text in stage.edits.items() if spec.write else ():
            file = projects.Path(spec.cwd) / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text)
        return "Done"
    stage.act = act
    stage.start().core.grant("site", "web")
    return stage
