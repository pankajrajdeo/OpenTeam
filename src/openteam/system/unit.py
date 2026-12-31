"""Linux: the systemd user service that keeps OpenTeam running, and what a desktop or WSL needs.

Beta: written from the documentation and tried with stand-ins, not yet on a real machine.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

STOP_S = 25                 # systemd kills after this; above LEAVE_S in server/http.py
SESSION = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE", "DESKTOP_SESSION")
PROC_VERSION = Path("/proc/version")
NO_SYSTEMD_IN_WSL = ("To turn systemd on in WSL, add the two lines `[boot]` and `systemd=true` to /etc/wsl.conf, run `wsl.exe --shutdown` "
                     "in Windows, then install again.")


def linux() -> bool:
    return sys.platform.startswith("linux")


def wsl() -> bool:
    """Is this Linux inside Windows? Its kernel says so."""
    try:
        return linux() and "microsoft" in PROC_VERSION.read_text(errors="replace").lower()
    except OSError:
        return False


def _tool() -> str | None:
    """None when systemd must not be touched: HOME is not this user's real home, as in a test or a trial run."""
    given = os.environ.get("OPENTEAM_SYSTEMCTL")      # a stand-in, for tests
    if given or not linux():
        return given
    import pwd

    return "systemctl" if Path.home() == Path(pwd.getpwuid(os.getuid()).pw_dir) else None


def systemctl(*args: str) -> subprocess.CompletedProcess | None:
    tool = _tool()
    if not tool:
        return None
    try:
        return subprocess.run([tool, "--user", *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as error:
        return subprocess.CompletedProcess(args, 1, "", str(error))


def available() -> bool:
    """Is there a systemd that keeps services for this user?"""
    if os.environ.get("OPENTEAM_SYSTEMCTL"):
        return True
    if not linux() or not Path("/run/systemd/system").is_dir():      # sd_booted(3)
        return False
    try:
        return subprocess.run(["systemctl", "--user", "show-environment"], stdin=subprocess.DEVNULL, capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def name(label: str) -> str:
    """The unit of a job: com.openteam.daemon is openteam.service, com.openteam.slack is openteam-slack.service."""
    job = label.rsplit(".", 1)[1]
    return "openteam.service" if job == "daemon" else f"openteam-{job}.service"


def path(label: str) -> Path:
    base = os.environ.get("XDG_CONFIG_HOME", "")
    return (Path(base) if base.startswith("/") else Path.home() / ".config") / "systemd" / "user" / name(label)


def _value(text: str) -> str:
    return text.replace("%", "%%")          # systemd reads % as the start of a specifier


def _quoted(text: str) -> str:
    return '"' + _value(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def text(args: list[str], env: dict[str, str], folder: str, log: str) -> str:
    """The unit file. `:` before the program keeps systemd from reading $ in a path as a variable. `mixed` asks only OpenTeam to
    stop, which stops its agents itself; what is left afterwards is killed."""
    program, *rest = args
    return "\n".join([
        "# Written by `openteam install`, which writes it again; `openteam uninstall` removes it.",
        "[Unit]", "Description=OpenTeam", "",
        "[Service]",
        "ExecStart=" + " ".join([_quoted(":" + program), *map(_quoted, rest)]),
        *(f"Environment={_quoted(f'{key}={value}')}" for key, value in env.items()),
        f"WorkingDirectory={_value(folder)}",
        "Restart=on-failure", "RestartSec=10", f"TimeoutStopSec={STOP_S}", "KillMode=mixed",
        f"StandardOutput=append:{_value(log)}", f"StandardError=append:{_value(log)}", "",
        "[Install]", "WantedBy=default.target", ""])


def desktop_env() -> dict:
    """The environment for a window on the desktop. A service can start before the desktop has told systemd where its windows go,
    so that is asked for when it is needed."""
    env = dict(os.environ)
    if linux() and not (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
        done = systemctl("show-environment")
        for line in done.stdout.splitlines() if done and done.returncode == 0 else ():
            key, _, value = line.partition("=")
            if key in SESSION and value:
                env[key] = value
    return env


def desktop() -> bool:
    env = desktop_env()
    return bool(env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"))


def headless() -> bool:
    """A Linux machine without a screen of its own, such as one reached over SSH."""
    return linux() and not wsl() and not desktop()


def browse(link: str) -> None:
    """Open the page: in WSL with the browser of Windows."""
    if not wsl():
        webbrowser.open(link)
        return
    viewer = shutil.which("wslview")
    command = [viewer, link] if viewer else [shutil.which("cmd.exe") or "/mnt/c/Windows/System32/cmd.exe", "/c", "start", "", link]
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=30).returncode
    except (OSError, subprocess.SubprocessError):
        done = 1
    if done:
        print(f"Open this page in your Windows browser: {link}")


def note() -> str:
    """What a person should know after the service was set up, or nothing."""
    if wsl():
        return ("WSL is a beta here, not yet tried on a real machine. Windows stops WSL, and OpenTeam with it, some time after the last "
                "WSL window is closed, so keep one open. Install the coding programs inside WSL, not only in Windows.")
    if not desktop():
        return ("OpenTeam stops when you log out of this machine. `loginctl enable-linger` would keep it running after that and "
                "start it when the machine starts; this was not done.")
    return ""
