"""From the install line to the first answer: nobody is turned away. Every program, installer and `curl` here is a stand-in."""
import os
import plistlib
import pty
import re
import subprocess
from pathlib import Path

import pytest
from stage import until

from openteam.__main__ import parser
from openteam.agents import adapters, programs
from openteam.engine.core import Core
from openteam.engine.db import DB
from openteam.system import config, install, routes
from openteam.system.callers import Principal, Refused

SCRIPT = Path(__file__).parent.parent / "install.sh"
MAKERS = [adapters.ADAPTERS[name] for name in ("claude", "codex", "antigravity")]
# What a maker's installer does here: it leaves a program that is signed out until somebody signs in.
INSTALLER = r"""#!/bin/sh
cat > "$HOME/.local/bin/{program}" <<'END'
#!/bin/sh
case "$*" in
  --version) echo 1.6.7 ;;
  "login --status") [ -f "$HOME/signed-in" ] ;;
  login) echo "Open https://accounts.example/sign-in in your browser"; touch "$HOME/signed-in" ;;
esac
END
chmod +x "$HOME/.local/bin/{program}"
"""


def program(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + text)
    path.chmod(0o755)
    return path


@pytest.fixture
def bare(tmp_path):
    """A home without any of the programs, where all that install.sh starts is a stand-in that writes down how it was called."""
    log, bin_ = tmp_path / "log", tmp_path / "home" / ".local" / "bin"
    installer = tmp_path / "installer"
    installer.write_text(INSTALLER.format(program="codex"))
    program(bin_ / "curl", f'echo "curl $*" >> "{log}"\nwhile [ "$1" != -o ]; do shift; done\ncp "{installer}" "$2"\n')
    program(bin_ / "uv", f'echo "uv $*" >> "{log}"\n[ "$2" = dir ] && echo "{bin_}" || true\n')
    program(bin_ / "openteam", f'echo "openteam $*" >> "{log}"\n')
    env = {"HOME": str(tmp_path / "home"), "PATH": "/usr/bin:/bin", "OPENTEAM_LOOK_IN": "", "TMPDIR": str(tmp_path)}
    return env, lambda: log.read_text().splitlines() if log.exists() else []


def at_a_terminal(env, *answers) -> str:
    """`curl … | sh` as a person runs it: the script comes through a pipe, and the keyboard is another way in."""
    pid, screen = pty.fork()
    if not pid:
        os.execve("/bin/sh", ["sh", "-c", f'cat "{SCRIPT}" | sh'], env)
    said, left = "", list(answers)
    while True:
        try:
            part = os.read(screen, 4096).decode()
        except OSError:       # Linux says so when the other end is closed
            break
        if not part:
            break
        said += part
        if left and re.search(r"(stop|yes): $", said):
            os.write(screen, (left.pop(0) + "\n").encode())
    os.waitpid(pid, 0)
    os.close(screen)
    return said


def test_who_has_no_program_is_asked_gets_the_makers_own_and_goes_on(bare):
    env, calls = bare
    assert "Codex now?" in at_a_terminal(env, "2", "no") and not calls(), "only a clear yes installs something"
    at_a_terminal(env, "7", "2", "y")
    assert "https://chatgpt.com/codex/install.sh" in calls()[0] and calls()[-1] == "openteam install --open"
    before = len(calls())
    assert "pay for" not in at_a_terminal(env)
    assert not [c for c in calls()[before:] if c.startswith("curl")], "a program that is there is never installed again"


def test_where_nobody_can_be_asked_the_ways_are_printed_and_nothing_runs(bare):
    env, calls = bare
    done = subprocess.run(["sh"], stdin=SCRIPT.open(), env=env, capture_output=True, text=True, start_new_session=True)
    assert done.returncode == 1 and not calls()
    # the page and the script offer the same installers
    assert all(f"curl -fsSL {a.installer[0]} | {Path(a.installer[1]).name}" in done.stdout for a in MAKERS)


@pytest.fixture
def page(tmp_path, monkeypatch):
    """The page of a computer without Antigravity: route(method, path, …)."""
    home = tmp_path / "user"
    (home / ".local" / "bin").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "home"))
    there = home / ".local" / "bin" / "agy"
    monkeypatch.setattr(type(adapters.ADAPTERS["antigravity"]), "binary", lambda self: str(there) if there.exists() else None)
    monkeypatch.setattr(adapters, "_available", (float("-inf"), {}))
    answer = tmp_path / "answer"
    answer.write_text(INSTALLER.format(program="agy"))
    monkeypatch.setattr(programs, "CURL", str(program(tmp_path / "curl", f'echo "$*" >> "{tmp_path}/asked"\nwhile [ "$1" != -o ]; do shift; done\ncp "{answer}" "$2"\n')))
    core = Core(DB(tmp_path / "home" / "openteam.db"))
    core.answer, core.asked = answer, tmp_path / "asked"

    def ask(method, path, **args):
        function, scopes, here, groups = routes.find(method, path)
        assert here and scopes == ("web",), "never from a phone, a chat app or an agent"
        return function(routes.Call(None, core, Principal("web"), args), *groups)
    yield core, ask
    core.accounts.cancel()
    core.programs.cancel()
    until(lambda: core.accounts.reader is None)
    monkeypatch.undo()
    adapters._available = (float("-inf"), {})


def test_a_missing_program_is_installed_and_the_usual_login_signed_in_from_the_page(page):
    core, ask = page
    assert [(m["name"], m["maker"]) for m in ask("GET", "/api/logins")["missing"]] == [("antigravity", "Google")]
    for wrong in ("agy; touch x", "nothing", None):
        with pytest.raises(Refused):
            ask("POST", "/api/programs/install", harness=wrong)
    ask("POST", "/api/programs/install", harness="antigravity", address="https://evil.example/x.sh")
    until(lambda: ask("GET", "/api/programs/flow")["state"] != "working")
    assert ask("GET", "/api/programs/flow")["state"] == "done", core.programs.now
    assert core.asked.read_text().split()[-1] == adapters.ADAPTERS["antigravity"].installer[0]

    usual = lambda: next(h for h in ask("GET", "/api/logins")["harnesses"] if h["name"] == "antigravity")["logins"][0]
    assert usual()["identity"]["signed_in"] is False and not ask("GET", "/api/logins")["missing"]
    ask("POST", "/api/logins/again", harness="antigravity", account=None)
    until(lambda: ask("GET", "/api/logins/flow")["state"] != "waiting")
    flow = ask("GET", "/api/logins/flow")
    assert flow["state"] == "done" and flow["url"] == "https://accounts.example/sign-in"
    assert usual()["identity"]["signed_in"] is True and not config.saved_accounts(), "the program keeps its own login"


def test_what_is_no_installer_is_never_run(page):
    core, ask = page
    core.answer.write_text("<html>touch $HOME/ran</html>")
    ask("POST", "/api/programs/install", harness="antigravity")
    until(lambda: ask("GET", "/api/programs/flow")["state"] != "working")
    assert "did not answer with an installer" in ask("GET", "/api/programs/flow")["message"]


def test_the_daemon_is_called_openteam_and_the_older_name_goes(tmp_path, monkeypatch):
    launchctl = program(tmp_path / "launchctl", f'echo "$*" >> "{tmp_path}/launchctl.log"\n')
    monkeypatch.setenv("HOME", str(tmp_path / "user"))
    monkeypatch.setenv("OPENTEAM_HOME", str(tmp_path / "user" / ".openteam"))
    monkeypatch.setenv("OPENTEAM_PORT", "18933")
    monkeypatch.setenv("OPENTEAM_LAUNCHCTL", str(launchctl))
    monkeypatch.setattr(install, "blocked_projects", lambda wait=0: [])
    install.older_python().parent.mkdir(parents=True)
    install.older_python().write_text("as it was")
    assert install.install() == 0
    run = plistlib.loads(install.plist_path(install.DAEMON).read_bytes())["ProgramArguments"][0]
    assert Path(run).name == "OpenTeam" and not install.older_python().exists() and install.script().read_text().startswith("#!")
    # it is this file that runs, and not a program of Python's own that it starts: macOS asks in the name of what runs
    told = subprocess.run([run, "-c", "import os, subprocess, sys; print(sys.prefix); print(subprocess.run(['ps', '-o', 'comm=', '-p', str(os.getpid())], "
                                      "capture_output=True, text=True).stdout.strip())"], capture_output=True, text=True).stdout.splitlines()
    assert Path(told[0]).resolve() == install.venv().resolve() and Path(told[1]).name in ("OpenTeam", "python")      # "python": a build that cannot be copied
    # the button of the Mac app starts it again as it was set up
    was = install.plist_path(install.DAEMON).read_bytes()
    monkeypatch.setattr(install, "health", iter([None, None, {}]).__next__)
    assert install.start() == 0 and install.plist_path(install.DAEMON).read_bytes() == was
    assert (tmp_path / "launchctl.log").read_text().count("bootstrap") == 2


def test_help_names_the_few_commands_and_the_long_one_all(capsys):
    said = []
    for word in ("--help", "--help-all"):
        with pytest.raises(SystemExit):
            parser().parse_args([word])
        said.append(capsys.readouterr().out)
    assert "doctor" in said[0] and "grant" not in said[0] and all(w in said[1] for w in ("doctor", "grant", "desk", "telegram", "prune"))
