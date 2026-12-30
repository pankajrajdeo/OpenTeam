import importlib
import json
import os
import plistlib
import shutil
import subprocess
from pathlib import Path

import pytest

from openteam.__main__ import hours, main, parser
from openteam.system import config, install


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A temporary HOME with fake clients and a fake launchctl: nothing real is touched."""
    home = tmp_path / "user home"  # a space, as some real folders have
    (home / "work-profile").mkdir(parents=True)
    launchctl = tmp_path / "launchctl"
    launchctl.write_text(f'#!/bin/sh\necho "$@" >> "{tmp_path}/launchctl.log"\n')
    launchctl.chmod(0o755)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("OPENTEAM_HOME", str(home / ".openteam"))
    monkeypatch.setenv("OPENTEAM_PORT", "18932")
    monkeypatch.setenv("OPENTEAM_LAUNCHCTL", str(launchctl))
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "calls.log"))
    return home


def calls(tmp_path):
    log = tmp_path / "calls.log"
    return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []


def test_dry_run_changes_nothing(home, tmp_path, capsys):
    assert install.install({"claude": [str(home / "work-profile")]}, dry=True) == 0
    assert install.uninstall(dry=True) == 0
    assert sorted(p.name for p in home.iterdir()) == ["work-profile"]
    assert not calls(tmp_path) and not (tmp_path / "launchctl.log").exists()
    assert "would register" in capsys.readouterr().out


def test_install_twice_then_uninstall(home, tmp_path):
    profile = str((home / "work-profile").resolve())
    assert install.install({"claude": [profile]}) == 0
    assert install.install() == 0  # idempotent, and it remembers the profile

    data = plistlib.loads(install.plist_path(install.DAEMON).read_bytes())
    assert data["Label"] == "com.openteam.daemon" and data["KeepAlive"] and data["RunAtLoad"]
    assert data["ProgramArguments"][-1] == "serve" and data["ThrottleInterval"]
    assert data["EnvironmentVariables"]["OPENTEAM_HOME"] == str(home / ".openteam")
    assert "/usr/bin" in data["EnvironmentVariables"]["PATH"]
    assert "bootstrap" in (tmp_path / "launchctl.log").read_text()

    # the copy runs by itself, also from a folder that holds another `openteam`
    trap = tmp_path / "trap" / "openteam"
    trap.mkdir(parents=True)
    (trap / "__init__.py").write_text("raise SystemExit('imported the wrong openteam')")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    done = subprocess.run(install.command("--version"), cwd=trap.parent, env=env, capture_output=True, text=True)
    assert done.stdout.strip() == "0.1.0", done.stderr
    assert not list(install.venv().rglob("__editable__*"))

    added = [c for c in calls(tmp_path) if c["argv"][:2] == ["mcp", "add"]]
    profiles = {c["env"].get("CLAUDE_CONFIG_DIR") for c in added if c["harness"] == "claude"}
    assert profiles == {None, profile}
    assert {c["harness"] for c in added} == {"claude", "codex", "agy", "copilot"} and len(added) == 10
    assert added[0]["argv"][-1] == "stdio"

    (tmp_path / "calls.log").unlink()
    assert install.uninstall() == 0
    removed = [c for c in calls(tmp_path) if c["argv"][:2] == ["mcp", "remove"]]
    assert len(removed) == 5
    assert not install.plist_path(install.DAEMON).exists() and not install.venv().exists()
    assert (home / ".openteam").is_dir()


def test_install_does_not_interrupt_working_agents(home, tmp_path):
    from openteam.engine import db
    store = db.DB(home / ".openteam" / "openteam.db")
    store.insert("turns", run=1, room="r", seat="a", kind="round", round=1, state="running", input_to_seq=1)
    with pytest.raises(install.InstallError, match="at work"):
        install.install()
    assert not (tmp_path / "launchctl.log").exists()


def test_real_launchd_is_never_touched_from_another_home(home, monkeypatch):
    monkeypatch.delenv("OPENTEAM_LAUNCHCTL")
    assert install._launchctl("print", "gui/0/x") is None


def test_without_launchd_the_person_is_told_what_to_start(home, capsys, monkeypatch):
    monkeypatch.delenv("OPENTEAM_LAUNCHCTL")
    monkeypatch.setattr(install.sys, "platform", "linux")
    assert install.install() == 0
    assert f"{install.script()} serve" in capsys.readouterr().out and not (home / "Library").exists()
    install.doctor()
    assert "plist" not in capsys.readouterr().out
    assert install.uninstall() == 0


def test_doctor_says_what_to_fix(home, capsys, monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", "/nowhere")
    assert install.doctor() == 1
    out = capsys.readouterr().out
    assert "run `openteam install`" in out and "unset SSL_CERT_FILE" in out
    assert "claude is signed in" in out and "codex is signed in" in out
    assert "note claude 9.9.9 is newer than 2.1.311" in out and "note copilot is experimental" in out


def test_an_installation_remembers_its_logins(home):
    (home / ".openteam").mkdir()
    (home / ".openteam" / "install.json").write_text(json.dumps({"claude_profiles": ["/a"], "codex_homes": ["/b"]}))
    assert [(h, f) for h, f in install.targets() if f] == [("claude", str(Path("/a").resolve())), ("codex", str(Path("/b").resolve()))]


def test_an_old_python_is_told_so():
    old = next((p for p in ("/usr/bin/python3", "python3.9", "python3.10") if shutil.which(p) and subprocess.run(
        [p, "-c", "import sys; sys.exit(sys.version_info >= (3, 11))"]).returncode == 0), None)
    if not old:
        pytest.skip("no Python before 3.11 here")
    done = subprocess.run([old, "-m", "openteam", "install", "--dry-run"], cwd=Path(__file__).parent.parent / "src",
                          capture_output=True, text=True)
    assert done.returncode == 1 and "needs Python 3.11" in done.stderr and "Traceback" not in done.stderr


@pytest.mark.parametrize("name", config.CHATS)
def test_a_chat_app_has_a_job_and_a_line_in_doctor(home, tmp_path, monkeypatch, name):
    said = lambda: [(ok, text) for ok, text, _ in install._chat_checks(name)]
    app, title = importlib.import_module(f"openteam.channels.{name}"), name.capitalize()
    monkeypatch.setattr(install, "ensure_sdk", lambda *a, **k: None)
    assert said() == [(None, f"{title} is not set up")]
    app._save(client_secret="s", bot_token="s", token="s")
    assert said() == [(None, f"{title} is off")]
    install.chat_on(name)
    assert said() == [(False, f"{title} is on but no person is linked")]
    app._save(link={"user": "u", "channel": "c"})
    assert said() == [(False, f"{title} process is not running")]
    job = install.plist_path(f"com.openteam.{name}")
    data = plistlib.loads(job.read_bytes())
    assert data["ProgramArguments"][-2:] == [name, "run"] and data["KeepAlive"]
    with app._only_one():
        assert said() == [(True, f"{title} process is running")]
        if name == "teams":
            app._save(problem="Microsoft refused.")
            assert said() == [(False, "Teams: Microsoft refused.")]
    install.chat_off(name)
    assert not job.exists() and not app._load()["on"]
    install.chat_on(name)
    install.uninstall()
    assert not job.exists()


def test_command_line():
    assert hours("30m") == 0.5 and hours("2d") == 48
    for line in ("serve", "stdio", "install --dry-run --claude-profile a --claude-profile b", "uninstall",
                 "status", "doctor", "open", "tail", "tail abc", "export abc --json",
                 "grant --project p --write --door slack --expires 8h", "prune --days 3", "delete a b",
                 "share abc --off", "slack on", "slack off", "slack setup", "slack run", "slack status",
                 "grant --project p --write --door teams", "share abc --door teams", "teams on", "teams off", "teams setup",
                 "teams run", "teams status", "grant --project p --write --door telegram", "share abc --door telegram",
                 "telegram on", "telegram off", "telegram setup", "telegram run", "telegram status"):
        assert parser().parse_args(line.split()).run


def test_status_without_a_daemon(home, capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["status"])
    assert stopped.value.code == 1 and "token" in capsys.readouterr().err
