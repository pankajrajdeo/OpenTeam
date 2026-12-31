"""Runs one turn: one CLI process in its own process group, streamed, bounded and always reaped."""
from __future__ import annotations

import json
import logging
import os
import queue
import re
import shutil
import signal
import subprocess
import threading
import time
import uuid
from collections import deque
from dataclasses import replace

from ..agents.adapters import Invalid, NoCopy, TurnResult, TurnSpec, get
from ..system.config import ConfigError, home

log = logging.getLogger("openteam")

__all__ = ["run_turn", "kill_orphan", "TurnSpec", "TurnResult", "Invalid"]

MAX_LINE = 40_000_000  # a longer output line is dropped
STDERR_LINES = 60
GRACE_S = 5.0          # between TERM and KILL
ENDING_S = 10.0        # between the answer of a CLI that was asked over its input and its own end
SILENT_S = 600         # a turn without `still_s` ends when nothing at all came for this long; twice as long while a command or tool runs
LINGER_S = 2.0         # output still open this long after the CLI exited: something it started holds it


def _start_time(pid: int) -> float | None:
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


def _kill_group(pgid: int, proc: subprocess.Popen | None = None) -> None:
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


def _left_over(pid: int, pid_started: float) -> bool:
    """The CLI is gone: does something it started still run? Every turn has its own session and group, whose
    number is not given to a new process while a member lives. The marker cannot be asked for here: macOS hides
    the environment of its own programs, such as the shell."""
    booted = time.time() - time.clock_gettime(getattr(time, "CLOCK_BOOTTIME", time.CLOCK_MONOTONIC))
    if pid_started < booted - 1:
        return False
    try:
        listed = subprocess.run(["ps", "-axo", "pid=,pgid="], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    ours = []
    for member in (int(p) for p, group in map(str.split, listed.splitlines()) if int(group) == pid):
        started = _start_time(member)
        try:
            ours.append(started is None or (os.getsid(member) == pid and started >= pid_started - 1))
        except ProcessLookupError:  # it ended just now
            pass
    return bool(ours) and all(ours)


def kill_orphan(pid: int, pid_started: float, marker: str) -> bool:
    """Stop the group of a turn left behind by a crashed daemon. The pid may since belong to someone
    else, so the start time and a marker in the command line or environment must both match."""
    if not pid or pid <= 1 or not pid_started or not marker:
        return False
    started = _start_time(pid)
    if started is None:
        if not _left_over(pid, float(pid_started)):
            return False
        _kill_group(pid)
        return True
    if abs(started - float(pid_started)) > 1:
        return False
    try:
        if os.getpgid(pid) != pid:  # we always start a turn as a group leader
            return False
        shown = subprocess.run(["ps", "eww", "-o", "command=", "-p", str(pid)], capture_output=True,
                               text=True, errors="replace", timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    if marker.lower() not in shown.lower():
        return False
    _kill_group(pid)
    return True


def _feed(pipe, outbox: queue.Queue) -> None:
    """Writes what is put into the outbox, until None closes the input."""
    try:
        while (data := outbox.get()) is not None:
            pipe.write(data)
            pipe.flush()
        pipe.close()
    except (OSError, ValueError):
        pass  # the CLI exited without reading; its own error says why


def _read_lines(pipe, put) -> None:
    """Lines of any length without unbounded memory."""
    skipping = False
    try:
        while True:
            line = pipe.readline(MAX_LINE)
            if not line:
                break
            whole = line.endswith(b"\n") or len(line) < MAX_LINE
            if whole and not skipping:
                put(line.decode("utf-8", "replace"))
            skipping = not whole
    except (OSError, ValueError):
        pass
    put(None)


def run_turn(spec: TurnSpec, *, on_start=None, on_session=None, cancel: threading.Event | None = None,
             on_step=None, on_text=None, on_limits=None, on_ask=None) -> TurnResult:
    """Run one turn to its end. The callbacks are called on the calling thread, except on_ask.

    on_start(pid, pid_started) comes right after launch, on_session(session_id) as soon as the CLI names its session.
    on_step(step), on_text(text) and on_limits(raw) are for whoever watches; an error in one of them does not end the turn.
    on_ask(**question) blocks until the person decided and returns {"allow", "message", "edited"}. While it waits, the
    time of the turn stands still. With the kind "question" the message is what the person answered.
    """
    cancel = cancel or threading.Event()
    if cancel.is_set():
        return TurnResult("cancelled", session_id=spec.session_id, error="cancelled before it started")
    rundir = home() / "run" / uuid.uuid4().hex
    try:
        rundir.mkdir(parents=True, mode=0o700)
        return _run(spec, rundir, on_start, on_session, cancel, on_step, on_text, on_limits, on_ask)
    except (Invalid, ConfigError, OSError) as error:  # a bad account or folder ends this turn only
        return TurnResult("failed", error=str(error))
    finally:
        shutil.rmtree(rundir, ignore_errors=True)


def _copied(adapter, spec: TurnSpec) -> TurnSpec:
    """Before a turn that works on in a copy of an earlier session: the copy, unless `build` asks for it with its arguments."""
    old = spec.copy_of["session"]
    if adapter.forks == "none" or not re.fullmatch(adapter.session_ids, old) or (adapter.marks and not spec.copy_of.get("mark")):
        raise NoCopy(f"{adapter.label} has no way to do that")
    made = adapter.fork(spec)
    if made is not None and (made == old or not re.fullmatch(adapter.session_ids, made)):
        raise NoCopy(f"{adapter.label} did not make a copy")
    return replace(spec, session_id=made)


def _run(spec, rundir, on_start, on_session, cancel, on_step=None, on_text=None, on_limits=None, on_ask=None) -> TurnResult:
    adapter = get(spec.harness)
    if spec.session_id and not (adapter.resume and re.fullmatch(adapter.session_ids, spec.session_id)):
        return TurnResult("session_lost", error="the saved session id has the wrong form" if adapter.resume
                          else f"{adapter.name} cannot resume a session")
    refused = adapter.refuses(spec.cwd)
    if not spec.write and adapter.read_only_by == "none":
        refused = f"{adapter.name} has no read-only mode that is enforced"
    if refused:
        return TurnResult("failed", error=refused)
    if spec.copy_of:
        try:
            spec = _copied(adapter, spec)
        except NoCopy as error:
            return TurnResult("session_lost", error=str(error))
    argv, stdin, env = adapter.build(spec, rundir)
    parser = adapter.parser(spec)
    try:
        proc = subprocess.Popen(argv, cwd=spec.cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, start_new_session=True)
    except OSError as error:
        return TurnResult("failed", error=f"could not start {spec.harness}: {error}")

    outbox: queue.Queue = queue.Queue()
    outbox.put(stdin)
    if not parser.duplex:
        outbox.put(None)
    asking: set[threading.Thread] = set()
    heard = [time.monotonic()]                  # when something new came last
    working: dict[str, str] = {}                # the commands and tools that run now

    def stepped(step):
        if step.get("state") == "running" and step.get("kind") not in (None, "plan", "say", "think"):
            working[step["key"]] = str(step.get("detail", {}).get("command") or step.get("title") or "a tool").strip()
        elif step.get("state") not in (None, "running"):
            working.pop(step["key"], None)
        if on_step:
            on_step(step)

    def quietly(function):
        def told(value):
            heard[0] = time.monotonic()
            try:
                function(value)
            except Exception:
                log.exception("a step could not be shown")
        return told

    def ask(reply, question):
        def wait():
            decision = {"allow": False, "message": "OpenTeam could not ask the person.", "edited": None}
            try:
                decision = on_ask(**question)
            except Exception:
                log.exception("the person could not be asked")
            if not closed.is_set():
                reply(decision)
        if question["detail"].get("later"):       # nobody waits for it, and it must be there before the turn ends
            return wait()
        thread = threading.Thread(target=wait, name="ask", daemon=True)
        asking.add(thread)
        thread.start()

    for name, function in (("on_step", stepped), ("on_text", on_text), ("on_limits", on_limits)):
        if function:
            setattr(parser, name, quietly(function))
    parser.send = lambda message: outbox.put((json.dumps(message) + "\n").encode())
    parser.on_ask = ask if on_ask else None

    lines: queue.Queue = queue.Queue(maxsize=200)  # a full queue slows the CLI instead of growing
    closed = threading.Event()
    errors: deque = deque(maxlen=STDERR_LINES)

    def put(item):
        while not closed.is_set():
            try:
                return lines.put(item, timeout=0.2)
            except queue.Full:
                pass

    def read_errors():
        try:
            for raw in iter(lambda: proc.stderr.readline(4096), b""):
                errors.append(raw.decode("utf-8", "replace"))
        except (OSError, ValueError):
            pass

    threads = [threading.Thread(target=_feed, args=(proc.stdin, outbox), daemon=True),
               threading.Thread(target=_read_lines, args=(proc.stdout, put), daemon=True),
               threading.Thread(target=read_errors, daemon=True)]
    stopped = None
    try:
        for thread in threads:
            thread.start()
        if on_start:
            on_start(proc.pid, _start_time(proc.pid) or float(int(time.time())))
        deadline = time.monotonic() + spec.timeout_s
        exited = ending = None
        silent = False
        reported = False
        before = time.monotonic()
        while True:
            now = time.monotonic()
            asking.difference_update([thread for thread in list(asking) if not thread.is_alive()])    # an answer can lead to the next question
            if asking:
                deadline, heard[0] = deadline + now - before, now
            before = now
            if cancel.is_set():
                stopped = "cancelled"
                break
            silent = now - heard[0] > (spec.still_s or SILENT_S) * (2 if working else 1)
            if now > deadline or silent:
                stopped = "timeout"
                break
            if proc.poll() is not None:
                exited = exited or now
                if now - exited > LINGER_S:
                    break
            if ending and now > ending:  # it has answered, and does not leave by itself
                break
            try:
                line = lines.get(timeout=0.1)
            except queue.Empty:
                continue
            if line is None:
                # stdout is closed; the process may still be working towards its exit
                while proc.poll() is None and not cancel.is_set() and time.monotonic() < deadline:
                    time.sleep(0.05)
                if proc.poll() is None:
                    stopped = "cancelled" if cancel.is_set() else "timeout"
                break
            if not working:              # while a tool runs, only its own news count: a CLI may go on saying that it waits
                heard[0] = now
            parser.feed(line)
            if parser.session_id and not reported:
                reported = True
                if on_session:
                    on_session(parser.session_id)
            if parser.abort:
                break
            if parser.duplex and parser.finished and not ending:
                outbox.put(None)
                ending = now + ENDING_S
    finally:
        closed.set()
        outbox.put(None)
        _kill_group(proc.pid, proc)  # also sweeps up anything the CLI left running
        for thread in threads:
            thread.join(timeout=2)
        for index, pipe in ((1, proc.stdout), (2, proc.stderr)):
            if not threads[index].is_alive():  # closing under a blocked reader would hang
                pipe.close()

    code = proc.returncode if proc.returncode is not None else -1
    result = parser.finish(code, "".join(errors))
    if stopped:
        result.status = stopped
        hangs = f" This was still running: `{list(working.values())[-1][:300]}`" if working else ""
        result.error = "cancelled" if stopped != "timeout" else (
            f"nothing new came from it for {(spec.still_s or SILENT_S) * (2 if working else 1) / 60:g} minutes." if silent else f"no result within {int(spec.timeout_s)} s.") + hangs
    if result.error and spec.token:
        result.error = result.error.replace(spec.token, "***")
    return result
