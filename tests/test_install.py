"""Installing, the login item and the app: what is written and run, with a temporary HOME and stand-ins."""
import json
import os
import plistlib
import subprocess

import pytest

from openteam import __version__
from openteam.system import app, install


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


def test_install_twice_then_uninstall(home, tmp_path):
    profile = str((home / "work-profile").resolve())
    assert install.install({"claude": [profile]}) == 0
    assert install.install() == 0  # idempotent, and it remembers the profile

    data = plistlib.loads(install.plist_path(install.DAEMON).read_bytes())
    assert data["KeepAlive"] and data["RunAtLoad"] and data["ProgramArguments"][-1] == "serve"
    assert data["EnvironmentVariables"]["OPENTEAM_HOME"] == str(home / ".openteam")
    assert "/usr/bin" in data["EnvironmentVariables"]["PATH"]
    assert "bootstrap" in (tmp_path / "launchctl.log").read_text()

    # the copy runs by itself, also from a folder that holds another `openteam`
    trap = tmp_path / "trap" / "openteam"
    trap.mkdir(parents=True)
    (trap / "__init__.py").write_text("raise SystemExit('imported the wrong openteam')")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    done = subprocess.run(install.command("--version"), cwd=trap.parent, env=env, capture_output=True, text=True)
    assert done.stdout.strip() == __version__, done.stderr
    assert not list(install.venv().rglob("__editable__*"))

    added = [c for c in calls(tmp_path) if c["argv"][:2] == ["mcp", "add"]]
    profiles = {c["env"].get("CLAUDE_CONFIG_DIR") for c in added if c["harness"] == "claude"}
    assert profiles == {None, profile}
    assert {c["harness"] for c in added} == {"claude", "codex", "agy"}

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


def test_a_chat_app_has_a_job_that_goes_when_it_is_off_or_uninstalled(home, monkeypatch):
    from openteam.channels import teams
    monkeypatch.setattr(install, "ensure_sdk", lambda *a, **k: None)
    teams._save(client_secret="s", link={"user": "u", "channel": "c"})
    install.chat_on("teams")
    job = install.plist_path("com.openteam.teams")
    data = plistlib.loads(job.read_bytes())
    assert data["ProgramArguments"][-2:] == ["teams", "run"] and data["KeepAlive"]
    install.chat_off("teams")
    assert not job.exists() and not teams._load()["on"]
    install.chat_on("teams")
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

    assert install.install() == 0 and built() == 1              # the same version: left alone
    monkeypatch.setattr(app, "__version__", "9.9.9")
    assert [ok for ok, _, _ in app.check()] == [False]
    assert install.install() == 0 and built() == 2 and app.current(app.info(app.path()))

    swiftc.write_text("#!/bin/sh\nexit 1\n")                    # a failed build keeps the app that works
    with pytest.raises(install.InstallError, match="compiled"):
        app.add()
    assert app.current(app.info(app.path()))
    assert install.uninstall() == 0 and not app.path().exists()


def test_doctor_says_who_signed_each_program_and_what_a_project_needs(home, tmp_path, monkeypatch):
    from openteam.agents import adapters
    from openteam.system import config, signing

    codesign = tmp_path / "codesign"        # the file says whose it is: BIN:TEAM, or nothing
    codesign.write_text('#!/bin/sh\nfor last; do :; done\ncase "$*" in\n*--verify*) grep -q "BIN:" "$last" || { echo "$last: code object is not signed at all" >&2; exit 1; };;\n'
                        '*) echo "TeamIdentifier=$(sed s/BIN://  "$last")" >&2;;\nesac\n')
    codesign.chmod(0o755)
    monkeypatch.setattr(signing, "CODESIGN", str(codesign))
    monkeypatch.setattr(signing, "possible", lambda: True)
    claude = adapters.ADAPTERS["claude"]
    for text, ok, line in (("BIN:Q6L2SF6YDW", True, "is signed by Anthropic"), ("BIN:SOMEONE", False, "somebody else than Anthropic"), ("plain", None, "is not signed by Anthropic")):
        binary = tmp_path / "claude"
        binary.write_text(text)
        found = install._signed("claude", claude, str(binary))
        assert found[0] is ok and line in found[1], found

    (home / ".openteam").mkdir()
    (home / ".openteam" / "projects.json").write_text(json.dumps({"app": {"folder": str(tmp_path), "setup": "FAKE=1 nosuchtool install\ncd web && ls", "checks": [{"name": "t", "command": "make test"}]}}))
    monkeypatch.setattr(config, "load", lambda: {"projects": {"app": str(tmp_path)}})
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    said = [text for ok, text, fix in install._tools_of_projects()]
    assert said == ["project app: `nosuchtool` is started by its setup or checks and was not found"], "cd, ls and make are there or builtin"


def test_deleting_the_data_with_the_uninstall_makes_a_backup_first_and_deletes_nothing_when_that_fails(home, monkeypatch, capsys):
    import sys
    import tarfile

    from openteam import __main__ as cli
    from openteam.engine import backup, db
    from openteam.system.callers import Refused
    folder = home / ".openteam"
    store = db.DB(folder / "openteam.db")
    store.insert("rooms", id="r", name="my work", cwd="/x", origin="web", policy="{}", created=1, updated=1)
    store.close()
    (folder / "agents.json").write_text("a key")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda *_: "y")
    real = backup.make
    monkeypatch.setattr(backup, "make", lambda *a, **k: (_ for _ in ()).throw(Refused("disk_full", "no room", 507)))
    with pytest.raises(Refused):
        cli.goodbye({}, False)
    assert (folder / "openteam.db").exists() and (folder / "agents.json").exists()          # nothing was deleted
    monkeypatch.setattr(backup, "make", real)
    assert cli.goodbye({}, False) == 0
    kept = list(home.glob("openteam-*-before-delete.tar.gz"))
    assert len(kept) == 1 and not folder.exists()
    with tarfile.open(kept[0]) as tar:
        assert "openteam.db" in tar.getnames() and not any("agents" in n for n in tar.getnames())
