import importlib
import json
import os
import plistlib
import subprocess
from pathlib import Path

import pytest

from openteam.system import app, config, install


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
    monkeypatch.setattr(install, "blocked_projects", lambda wait=0: [])      # no daemon answers here: it would be waited for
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
    assert {c["harness"] for c in added} == {"claude", "codex", "agy"} and len(added) == 8
    assert added[0]["argv"][-1] == "stdio"

    (tmp_path / "calls.log").unlink()
    assert install.uninstall() == 0
    removed = [c for c in calls(tmp_path) if c["argv"][:2] == ["mcp", "remove"]]
    assert len(removed) == 4
    assert not install.plist_path(install.DAEMON).exists() and not install.venv().exists()
    assert (home / ".openteam").is_dir()


def test_install_does_not_interrupt_working_agents(home, tmp_path):
    from openteam.engine import db
    store = db.DB(home / ".openteam" / "openteam.db")
    store.insert("turns", run=1, room="r", seat="a", kind="round", round=1, state="running", input_to_seq=1)
    with pytest.raises(install.InstallError, match="at work"):
        install.install()
    assert not (tmp_path / "launchctl.log").exists()


def test_only_the_real_home_touches_launchd_and_without_it_the_person_is_told(home, capsys, monkeypatch):
    monkeypatch.delenv("OPENTEAM_LAUNCHCTL")
    assert install._launchctl("print", "gui/0/x") is None
    monkeypatch.setattr(install.sys, "platform", "linux")
    assert install.install() == 0
    assert f"{install.script()} serve" in capsys.readouterr().out and not (home / "Library").exists()
    assert install.uninstall() == 0


def test_a_chat_app_has_a_job_and_a_line_in_doctor(home, tmp_path, monkeypatch):
    name = "teams"
    said = lambda: [(ok, text) for ok, text, _ in install._chat_checks(name)]
    app, title = importlib.import_module(f"openteam.channels.{name}"), "Microsoft Teams" if name == "teams" else name.capitalize()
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
            assert said() == [(False, f"{title}: Microsoft refused.")]
    install.chat_off(name)
    assert not job.exists() and not app._load()["on"]
    install.chat_on(name)
    install.uninstall()
    assert not job.exists()


def test_the_mac_app_is_built_follows_a_new_version_and_is_removed(home, tmp_path, monkeypatch):
    swiftc = tmp_path / "swiftc"   # writes the program that the real one would
    swiftc.write_text(f'#!/bin/sh\necho built >> "{tmp_path}/swiftc.log"\nwhile [ "$1" != -o ]; do shift; done\necho x > "$2"\n')
    swiftc.chmod(0o755)
    monkeypatch.setenv("OPENTEAM_SWIFTC", str(swiftc))
    built = lambda: (tmp_path / "swiftc.log").read_text().count("built")
    with pytest.raises(install.InstallError, match="openteam install"):
        app.add()
    assert install.install() == 0 and not app.path().exists()   # nobody asked for the app
    assert app.add() == 0
    found = app.info(app.path())
    assert found["OpenTeamCommand"] == install.command("open", "--no-browser") and app.current(found)
    assert found["OpenTeamEnvironment"]["OPENTEAM_HOME"] == str(home / ".openteam")
    assert found["NSMicrophoneUsageDescription"]

    assert install.install() == 0 and built() == 1              # the same version: left alone
    monkeypatch.setattr(app, "__version__", "9.9.9")
    assert [ok for ok, _, _ in app.check()] == [False]
    assert install.install() == 0 and built() == 2 and app.current(app.info(app.path()))

    swiftc.write_text("#!/bin/sh\nexit 1\n")                    # a failed build keeps the app that works
    with pytest.raises(install.InstallError, match="compiled"):
        app.add()
    assert app.current(app.info(app.path()))
    assert install.uninstall() == 0 and not app.path().exists()
