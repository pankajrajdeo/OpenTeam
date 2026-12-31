"""Processes and their groups: when one began, how a whole group is stopped, and what a failed one may say. It uses only `redact`."""
from __future__ import annotations

import os
import re
import signal
import subprocess
import time

from .redact import redact

GRACE_S = 5.0          # between TERM and KILL


def start_time(pid: int) -> float | None:
    try:
        out = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                             env={**os.environ, "LC_ALL": "C"}, timeout=10).stdout.strip()
        return time.mktime(time.strptime(out, "%a %b %d %H:%M:%S %Y")) if out else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


_COMMAND = re.compile(r"""\bCommand (?:'.*?'|".*?")(?=\s+(?:returned|timed|failed|exited|died|not)\b|\W*$)""")
_QUERY = re.compile(r"(\b[a-z][a-z0-9+.\-]*://[^\s?#\"'<>]*)[?#][^\s\"'<>]*", re.I)
_CODES = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def failure(error: BaseException | str | None = None, said: str = "", *, last: bool = False, limit: int = 200) -> str:
    """What a failed child may say outside this process: to the page, a log, a chat. What happened, then the first line of what it printed
    (`last`: the last). Never the command line that started it, the query of an address, or a secret; one line of `limit` characters."""
    if isinstance(error, subprocess.CalledProcessError):
        head = f"it was stopped by signal {-error.returncode}" if error.returncode < 0 else f"it ended with the exit code {error.returncode}"
    elif isinstance(error, subprocess.TimeoutExpired):
        head = f"it took longer than {error.timeout:g} seconds"
    elif isinstance(error, OSError) and error.strerror:
        head = f"{error.strerror}: {error.filename}" if error.filename else error.strerror      # the file that was not there, never what it was started with
    else:
        head = str(error or "")
    def clean(text: str, end: int) -> str:
        lines = [line.strip() for line in _CODES.sub("", text).splitlines() if line.strip()]
        return _QUERY.sub(r"\1", _COMMAND.sub("The command", lines[end])) if lines else ""
    both = [part for part in (clean(head, 0), clean(said, -1 if last else 0)) if part]
    return redact(": ".join(both))[:limit]


def _group_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
        return True
    except (ProcessLookupError, PermissionError):  # macOS says EPERM when only zombies are left
        return False


def end_group(proc: subprocess.Popen) -> None:
    """KILL the group of a process at once."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def kill_group(pgid: int, proc: subprocess.Popen | None = None) -> None:
    """TERM the whole group, wait, then KILL what is left."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(pgid, sig)
        except (ProcessLookupError, PermissionError):
            break
        end = time.monotonic() + GRACE_S
        while time.monotonic() < end:
            if proc:
                proc.poll()  # reap the leader, or it keeps the group alive
            if not _group_alive(pgid):
                break
            time.sleep(0.05)
        else:
            continue
        break
    if proc:
        try:
            proc.wait(timeout=GRACE_S)
        except subprocess.TimeoutExpired:
            pass
