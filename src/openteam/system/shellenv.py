"""The person's real environment, for a daemon that a service manager started.

Started by launchd or systemd, OpenTeam has almost no PATH and none of what a person's shell files set: a Node from nvm or asdf, proxies, the
SSH agent. Programs that OpenTeam starts then fail where the same command works in a Terminal. So the login shell is asked once what it
sets, and its answer is added to what the daemon has. In a daemon that a person started in a Terminal this does nothing.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from collections.abc import Mapping

from .processes import end_group

WAIT_S, KEPT_S = 8, 60
MARK = "__OPENTEAM_ENV__"
# What the bootstrap shell gets from the service, so that its own files find a home, a language and a place for temporary files.
START = ("HOME", "USER", "LOGNAME", "SHELL", "PATH", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "SSH_AUTH_SOCK", "DISPLAY", "XDG_RUNTIME_DIR")
OWN = ("HOME", "USER", "LOGNAME", "SHELL", "TMPDIR")      # who and where the daemon itself is: no shell file changes that
LEAVE = ("_", "SHLVL", "PWD", "OLDPWD", "TERM", "TERM_PROGRAM", "TERM_SESSION_ID")      # of that shell itself, not of the person's computer

_lock = threading.Lock()
_kept: tuple[float, dict] = (float("-inf"), {})      # not 0: this clock begins when the computer starts


def service() -> bool:
    """Was this process started by a service manager, not by a person in a Terminal?"""
    if sys.platform == "darwin":
        return os.environ.get("XPC_SERVICE_NAME", "0") not in ("", "0")
    return bool(os.environ.get("INVOCATION_ID"))


def _login_shell() -> str | None:
    shell = os.environ.get("SHELL") or ""
    if not shell:
        try:
            import pwd
            shell = pwd.getpwuid(os.getuid()).pw_shell
        except (ImportError, KeyError, OSError):
            return None
    return shell if os.path.isabs(shell) and os.access(shell, os.X_OK) else None


def _ask() -> dict:
    shell = _login_shell()
    if not shell:
        return {}
    start = {key: os.environ[key] for key in START if os.environ.get(key)}
    try:
        proc = subprocess.Popen([shell, "-ilc", f"printf '{MARK}'; /usr/bin/env -0; printf '{MARK}'"], env=start, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return {}
    try:
        out, _ = proc.communicate(timeout=WAIT_S)
    except subprocess.TimeoutExpired:
        end_group(proc)          # what its files started stays no longer than the answer was waited for
        proc.communicate()
        return {}
    parts = out.decode("utf-8", "replace").split(MARK)
    if len(parts) < 3:
        return {}
    pairs = (line.partition("=") for line in parts[1].split("\0") if "=" in line)
    return {key: value for key, _, value in pairs if key.isidentifier() and key not in LEAVE and not key.startswith("OPENTEAM_")}


def real() -> dict:
    """What the login shell sets, kept for a minute; empty where the daemon was started by a person, or the shell did not answer in time."""
    global _kept
    if not service():
        return {}
    with _lock:
        if time.monotonic() - _kept[0] > KEPT_S:
            _kept = (time.monotonic(), _ask())
        return dict(_kept[1])


def merged(base: Mapping) -> dict:
    """`base` with what the person's shell adds. Its PATH comes first, so that the person's own programs win, then that of the service."""
    own, shell = dict(base), real()
    if not shell:
        return own
    folders = [*shell.get("PATH", "").split(os.pathsep), *own.get("PATH", "").split(os.pathsep)]
    out = {**own, **{key: value for key, value in shell.items() if not key.startswith("OPENTEAM_") and not (key in OWN and key in own)}}
    out["PATH"] = os.pathsep.join(dict.fromkeys(f for f in folders if f))
    return out
