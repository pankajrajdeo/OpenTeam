"""Processes and their groups: when one began, how a whole tree of them is stopped, how much memory a tree and the computer have,
and what a failed one may say. It uses only `redact`."""
from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import time

from .redact import redact

GRACE_S = 5.0          # between TERM and KILL
LOOKS_S = (0.3, 0.7, 1.5, 2.5)     # after the KILL: how long to wait before each new look for what is still there
MEMORY_S = 2.0         # how long a reading of the free memory is good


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


def _gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return False
    except (ProcessLookupError, PermissionError):
        return True


def end_group(proc: subprocess.Popen) -> None:
    """KILL the group of a process at once."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


# ---- the table of processes -----------------------------------------------------------------------------------

def table() -> dict[int, tuple[int, int, int, bool, str]]:
    """Every process: pid -> (parent, group, memory in KB, only a zombie, when it began). Empty when `ps` cannot be asked."""
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid=,pgid=,rss=,stat=,lstart="], capture_output=True, text=True,
                             env={**os.environ, "LC_ALL": "C"}, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    rows = {}
    for line in out.splitlines():
        try:
            pid, parent, group, rss, stat, began = line.split(None, 5)
            rows[int(pid)] = (int(parent), int(group), int(rss), stat.startswith("Z"), began.strip())
        except ValueError:
            continue
    return rows


def _below(rows: dict, roots) -> set[int]:
    """The roots that are there, and every process that descends from one of them."""
    kids: dict[int, list[int]] = {}
    for pid, row in rows.items():
        kids.setdefault(row[0], []).append(pid)
    found, todo = set(), [r for r in roots if r in rows]
    while todo:
        pid = todo.pop()
        if pid not in found:
            found.add(pid)
            todo.extend(kids.get(pid, ()))
    return found


def tree_memory(leaders: list[int]) -> dict[int, int]:
    """For each process: the bytes of memory that it, all that descends from it and all of its group take together."""
    rows = table()
    out = {}
    for leader in (p for p in leaders if p > 1):
        mine = _below(rows, [leader]) | {p for p, row in rows.items() if row[1] == leader}
        out[leader] = sum(rows[p][2] for p in mine if not rows[p][3]) * 1024
    return out


class _Tree:
    """What a process leaves behind when it is stopped. A child that began a group or a session of its own is not found by the group of
    its parent, and one whose parent has gone is not found by its parent either. So everything that was seen to belong to the tree is
    remembered with the time it began, which tells it from a later process with the same number, and only what is remembered leads on."""

    def __init__(self, leader: int):
        self.leader, self.first, self.seen, self.reach = leader, True, {}, set()
        self.me = {os.getpid(), os.getpgrp(), 0, 1}

    def look(self) -> set[int]:
        """The processes of the tree that live now: those of the group of the leader and its descendants, and later whatever descends
        from, or shares a group with, a process that was seen before."""
        rows = table()
        if self.first:
            roots, groups, self.first = {self.leader}, {self.leader}, False
        else:
            roots = {p for p, began in self.seen.items() if p in rows and rows[p][4] == began}
            groups = {rows[p][1] for p in roots}
        found = (_below(rows, roots) | {p for p, row in rows.items() if row[1] in groups}) - self.me
        for pid in found:
            self.seen[pid] = rows[pid][4]
        living = {p for p in found if not rows[p][3]}
        self.reach = {rows[p][1] for p in living} - self.me
        return living

    def send(self, sig: int, living: set[int]) -> None:
        for group in self.reach:
            try:
                os.killpg(group, sig)
            except (ProcessLookupError, PermissionError):
                pass
        for pid in living:
            try:
                os.kill(pid, sig)
            except (ProcessLookupError, PermissionError):
                pass

    def over(self, living: set[int], proc, seconds: float) -> bool:
        """Wait until nothing of the tree is left, at most this long."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if proc:
                proc.poll()  # reap the leader, or it keeps the group alive
            if not any(_group_alive(g) for g in self.reach) and all(_gone(p) for p in living):
                return True
            time.sleep(0.05)
        return not self.look()


def kill_group(pgid: int, proc: subprocess.Popen | None = None, hang_up=None) -> None:
    """Stop a whole tree: TERM, wait, then KILL what is left. Then look again, because a child that left the group of its parent, or
    began a new process meanwhile, still runs, and it may hold a dev server or a tool server of the run. `hang_up` closes the terminal of a shell. It is called once
    it is known what the shell started: when the shell has gone, nothing leads to its background jobs any more."""
    tree = _Tree(pgid)
    living = tree.look()
    if hang_up:
        hang_up()
    for sig in (signal.SIGTERM, signal.SIGKILL):
        tree.send(sig, living)
        if tree.over(living, proc, GRACE_S):
            break
    for wait in LOOKS_S:
        living = tree.look()
        if not living:
            break
        tree.send(signal.SIGKILL, living)
        time.sleep(wait)
    if proc:
        try:
            proc.wait(timeout=GRACE_S)
        except subprocess.TimeoutExpired:
            pass


# ---- memory --------------------------------------------------------------------------------------------------------

_known: tuple[float, tuple[int, int] | None] = (-MEMORY_S, None)


def _sysctl(name: str) -> int | None:
    try:
        return int(subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, timeout=5).stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def free_memory() -> tuple[int, int] | None:
    """(bytes that a new program can have without the computer swapping, bytes in all), or None where the system does not say. A
    reading is good for two seconds, because the scheduler asks at every look."""
    global _known
    if time.monotonic() - _known[0] < MEMORY_S:
        return _known[1]
    found = None
    if sys.platform == "darwin":
        level, total = _sysctl("kern.memorystatus_level"), _sysctl("hw.memsize")      # the share that the system itself counts as free
        found = (total * level // 100, total) if level is not None and total else None
    else:
        try:
            with open("/proc/meminfo", encoding="ascii") as meminfo:
                kb = {k: int(v.split()[0]) for k, v in (line.split(":", 1) for line in meminfo if ":" in line)}
            found = (kb["MemAvailable"] * 1024, kb["MemTotal"] * 1024)
        except (OSError, ValueError, KeyError):
            pass
    _known = (time.monotonic(), found)
    return found
