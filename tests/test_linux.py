"""Linux, written from the documentation of systemd, xdg-open, zenity and WSL, and tried with stand-in programs in a test home."""
import os
import shlex
import shutil
import subprocess
import time
from types import SimpleNamespace

import pytest

from openteam.engine import awake
from openteam.projects import folders, opening
from openteam.server import http
from openteam.system import install, unit
from openteam.system.callers import Principal, Refused


def program(folder, name, body):
    """A stand-in on the PATH: it writes its arguments, one line per call, to `calls.log` beside it."""
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / name
    file.write_text(f'#!/bin/sh\nprintf "%s\\n" "$0 $*" >> "{folder}/calls.log"\n{body}\n')
    file.chmod(0o755)
    return file


def asked(machine):
    """What the stand-in for systemctl was asked, without its name and `--user`."""
    return [line.split(" --user ", 1)[1] for line in said(machine.bin) if not line.endswith("show-environment")]


def said(folder, count=0):
    """What the stand-ins were called with; with `count`, it waits (up to 5 s) until a process that was just started has written that many."""
    for _ in range(100 if count else 1):
        log = folder / "calls.log"
        lines = log.read_text().splitlines() if log.exists() else []
        if len(lines) >= count:
            return lines
        time.sleep(0.05)
    return lines


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """A Linux user: a home with a space in it, coding programs in a folder with a space in it, and a stand-in for systemctl."""
    home = tmp_path / "user home"
    tools = tmp_path / "coding tools"
    for name in ("claude", "codex", "agy"):
        program(tools, name, "")
    program(tmp_path / "bin", "systemctl", "")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("OPENTEAM_HOME", str(home / ".openteam"))
    monkeypatch.setenv("OPENTEAM_PORT", "18933")
    monkeypatch.setenv("OPENTEAM_SYSTEMCTL", str(tmp_path / "bin" / "systemctl"))
    for name in ("OPENTEAM_LAUNCHCTL", "DISPLAY", "WAYLAND_DISPLAY", "XDG_CURRENT_DESKTOP", "INVOCATION_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PATH", f"{tools}:{os.environ['PATH']}")
    monkeypatch.setattr(install, "blocked_projects", lambda wait=0: [])
    monkeypatch.setattr(unit, "linux", lambda: True)
    monkeypatch.setattr(unit, "PROC_VERSION", tmp_path / "proc-version")
    (tmp_path / "proc-version").write_text("Linux version 6.8.0-45-generic (buildd@lcy02) (gcc 13.2.0)\n")
    return SimpleNamespace(home=home, tools=tools, bin=tmp_path / "bin", path=tmp_path)


def test_the_service_is_written_once_runs_with_full_paths_and_is_removed(machine, monkeypatch, capsys):
    assert install.manager() == "systemd"
    assert install.install() == 0
    file = unit.path(install.DAEMON)
    assert file == machine.home / ".config" / "systemd" / "user" / "openteam.service"
    text = file.read_text()

    # the program and its arguments: one word each, the spaces of the home inside the quotes, `:` against $ and %
    start = next(line for line in text.splitlines() if line.startswith("ExecStart="))
    argv = shlex.split(start.removeprefix("ExecStart="))
    assert argv == [":" + str(install.daemon_python()), str(install.script()), "serve"] and " " in argv[1]
    # it restarts after a crash and not after a clean stop, and gets longer to stop than the daemon takes to give up (17 s)
    assert "Restart=on-failure" in text and "Restart=always" not in text
    assert unit.STOP_S > http.LEAVE_S and f"TimeoutStopSec={unit.STOP_S}" in text
    # a service has a shorter PATH: the folders of the coding programs are in it, as they were found when it was set up
    env = dict(shlex.split(line.removeprefix("Environment="))[0].split("=", 1) for line in text.splitlines() if line.startswith("Environment="))
    assert str(machine.tools) in env["PATH"].split(":")
    assert env["OPENTEAM_HOME"] == str(machine.home / ".openteam") and env["OPENTEAM_PORT"] == "18933"
    assert asked(machine) == ["daemon-reload", "enable openteam.service", "restart openteam.service"]
    assert "loginctl enable-linger" in capsys.readouterr().out          # no desktop session in the test: the person is told once, nothing is run

    # systemd's own check, where there is one; only what it says about this file counts
    if shutil.which("systemd-analyze"):
        checked = subprocess.run(["systemd-analyze", "--user", "verify", str(file)], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        assert "openteam.service" not in checked.stdout + checked.stderr, checked.stderr

    # the second install writes nothing, and says nothing to systemd about a file
    before = file.stat().st_mtime_ns
    (machine.bin / "calls.log").unlink()
    assert install.install() == 0
    assert file.stat().st_mtime_ns == before and not (machine.home / ".openteam" / "backup").exists()
    assert "daemon-reload" not in asked(machine)

    (machine.bin / "calls.log").unlink()
    assert install.uninstall() == 0
    assert not file.exists() and asked(machine) == ["disable --now openteam.service", "daemon-reload"]


def test_without_a_service_manager_it_says_how_to_start_it(machine, monkeypatch, capsys):
    monkeypatch.delenv("OPENTEAM_SYSTEMCTL")
    monkeypatch.setattr(unit, "available", lambda: False)
    monkeypatch.setattr(install.sys, "platform", "linux")        # this test may run on a Mac
    assert install.manager() is None
    install.load_job(install.DAEMON)
    assert f"{install.script()} serve" in capsys.readouterr().out and not unit.path(install.DAEMON).exists()
    monkeypatch.setattr(unit, "wsl", lambda: True)
    install.load_job(install.DAEMON)
    assert "systemd=true" in capsys.readouterr().out


def test_on_a_desktop_files_open_the_folder_dialog_works_and_the_lock_is_held(machine, monkeypatch):
    desktop = machine.path / "desktop"
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(opening, "OPEN", str(program(desktop, "xdg-open", "")))
    paper = machine.path / "a folder" / "paper one.pdf"
    paper.parent.mkdir()
    paper.write_bytes(b"%PDF-1.7")
    # opening: xdg-open knows a document and a folder, not "the text editor"; each argument stays one argument
    web = Principal("web")
    assert opening.can_open() and opening.ways(web, paper) == ["open", "finder"]
    assert opening._run(opening.OPEN, str(paper)) == 0 and opening.show(paper) == 0
    assert said(desktop) == [f"{opening.OPEN} {paper}", f"{opening.OPEN} {paper.parent}"]
    monkeypatch.delenv("DISPLAY")
    assert not opening.can_open()      # no window to open it in

    # the folder dialog: zenity, kdialog on KDE, and the typed path when neither is there
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setenv("PATH", f"{desktop}:{os.environ['PATH']}")
    program(desktop, "zenity", 'echo "/home/ada/the project/"')
    assert folders._linux_dialog("Which folder?") == "/home/ada/the project"
    assert said(desktop)[-1].endswith("zenity --file-selection --directory --title=Which folder?")
    program(desktop, "kdialog", "exit 1")           # asked to choose, the person pressed Cancel
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    assert folders._linux_dialog("Which folder?") is None and "--getexistingdirectory" in said(desktop)[-1]
    for name in ("zenity", "kdialog"):
        (desktop / name).unlink()
    with pytest.raises(Refused, match="Type the path"):
        folders._linux_dialog("Which folder?")

    # a service starts before the desktop has told systemd where its windows go: it is asked then
    monkeypatch.delenv("DISPLAY")
    program(machine.bin, "systemctl", 'echo "DISPLAY=:1"; echo "OTHER=x"')
    assert unit.desktop() and unit.desktop_env()["DISPLAY"] == ":1" and "OTHER" not in unit.desktop_env()
    program(machine.bin, "systemctl", "")
    assert unit.headless()

    # keep awake: systemd-inhibit holds the lock for as long as `cat` reads, and OpenTeam's end closes that input
    program(desktop, "systemd-inhibit", 'while [ "${1#--}" != "$1" ]; do shift; done; exec "$@"')
    monkeypatch.setattr(awake, "PROGRAM", str(desktop / "systemd-inhibit"))
    keep = awake.Awake(SimpleNamespace(_setting=lambda name, default=None: default))
    monkeypatch.setattr(keep, "works", lambda: True)
    before = len(said(desktop))
    keep.look()
    assert keep.process.poll() is None
    assert said(desktop, before + 1)[-1].endswith("systemd-inhibit --what=idle --who=OpenTeam --why=Agents are at work --mode=block cat")
    keep.end()
    assert keep.process is None
    program(desktop, "systemd-inhibit", "exit 1")        # the system refuses the lock: it is not asked again at every look
    keep.look()
    keep.process.wait(5)
    keep.look()
    calls = len(said(desktop))
    keep.look()
    assert keep.refused and len(said(desktop)) == calls


def test_in_wsl_the_page_opens_in_the_windows_browser_and_what_does_not_work_is_said(machine, monkeypatch, capsys):
    (machine.path / "proc-version").write_text("Linux version 5.15.153.1-microsoft-standard-WSL2 (root@1234) (gcc)\n")
    windows = machine.path / "windows"
    assert unit.wsl() and not unit.headless()
    link = "http://127.0.0.1:8790/#code=abc123"
    monkeypatch.setenv("PATH", f"{windows}:/usr/bin:/bin")
    program(windows, "wslview", "")
    unit.browse(link)
    assert said(windows) == [f"{windows}/wslview {link}"]
    (windows / "wslview").unlink()
    program(windows, "cmd.exe", "")
    unit.browse(link)
    assert said(windows)[-1] == f"{windows}/cmd.exe /c start  {link}"
    (windows / "cmd.exe").write_text("#!/bin/sh\nexit 1\n")        # Windows did not open it: the link is printed
    unit.browse(link)
    assert link in capsys.readouterr().out
    note = unit.note()
    assert "beta" in note and "last WSL window" in note and "inside WSL" in note
