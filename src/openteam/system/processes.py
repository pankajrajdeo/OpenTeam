"""Processes and their groups: when one began, and how a whole group is stopped. It uses no other module."""
from __future__ import annotations

import os
import signal
import subprocess
import time

GRACE_S = 5.0          # between TERM and KILL


def start_time(pid: int) -> float | None:
    try:
        out = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                             env={**os.environ, "LC_ALL": "C"}, timeout=10).stdout.strip()
        return time.mktime(time.strptime(out, "%a %b %d %H:%M:%S %Y")) if out else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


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
