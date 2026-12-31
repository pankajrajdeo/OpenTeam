"""Runs queued turns. All decisions are in core.py; this owns the threads.

The dispatcher sleeps until something is committed. Each turn has one thread, which blocks in
runner.run_turn. At a clean stop the CLIs are ended and their turns are put back or marked lost.
"""
from __future__ import annotations

import logging
import shutil
import threading
import time

from ..agents.adapters import TurnResult, TurnSpec
from ..crew import stall
from ..system import config
from ..system.processes import failure
from . import pause, runner
from .awake import Awake
from .core import Core

log = logging.getLogger("openteam")
MARKER = "openteam"  # OPENTEAM_CHILD=openteam is in the environment of every CLI that a turn starts
TICK_S = 1.0
PULLS_S = 5.0
MEMORY_LOOK_S = 10.0    # how often the memory of the turns at work is read


class Scheduler:
    def __init__(self, core: Core, mcp_url: str, run_turn=None, kill_orphan=None):
        self.awake = Awake(core) if run_turn is None else None
        if run_turn is None:
            run_turn, kill_orphan = runner.run_turn, runner.kill_orphan
        self.core, self.mcp_url, self.run_turn = core, mcp_url, run_turn
        self.kill_orphan = kill_orphan or (lambda *_: False)
        self.beat = time.monotonic()
        self.memory_at = 0.0
        self.stopping = threading.Event()
        self.recovered = threading.Event()
        self.threads: list[threading.Thread] = []
        self.main = threading.Thread(target=self._loop, name="scheduler", daemon=True)
        # Routines have a thread of their own: starting one may read a large project, and turns must not wait for that.
        self.timer = threading.Thread(target=self._timer, name="routines", daemon=True)
        self.joiner = threading.Thread(target=self._shared, name="tasks", daemon=True)      # makes copies and joins them, which may take a while
        self.pulls = threading.Thread(target=self._pulls, name="pulls", daemon=True)      # it waits for the network

    def start(self) -> None:
        self.main.start()
        self.timer.start()
        self.joiner.start()
        self.pulls.start()

    def _shared(self) -> None:
        db = self.core.db
        while not self.stopping.is_set():
            seen = db.commits
            if self.recovered.is_set() and not pause.since(self.core):
                try:
                    self.core.tasks.tick()
                    stall.look(self.core)
                except Exception:
                    log.exception("the tasks failed; they go on")
            with db.changed:
                if db.commits == seen and not self.stopping.is_set():
                    db.changed.wait(TICK_S)

    def _pulls(self) -> None:
        while not self.stopping.is_set():
            try:
                self.core.pull_watch.tick()
                self.core.github_in.tick()
            except Exception:
                log.exception("looking at GitHub failed; it goes on")
            self.stopping.wait(PULLS_S)

    def _timer(self) -> None:
        while not self.stopping.is_set():
            try:
                self.core.search.index_old(self.stopping)
                self.core.routines.tick()
                if not pause.since(self.core):
                    self.core.memory.tick()
                self.core.states.tick()
                self.core.backups.tick()
                self.core.upkeep.tick()
            except Exception:
                log.exception("the routines failed; they go on")
            self.stopping.wait(TICK_S)

    def _recover(self) -> None:
        """Before the first turn, but not before the daemon answers: ending old processes can take seconds."""
        while not self.stopping.is_set():
            try:
                self.core.recover(lambda pid, started: self.kill_orphan(pid, started, MARKER))
                shutil.rmtree(config.home() / "run", ignore_errors=True)  # turn folders of a crashed daemon; they may hold a token
                self.recovered.set()
                return
            except Exception:
                log.exception("recovery failed; it is tried again")
                self.stopping.wait(TICK_S)

    def stop(self, seconds: float = 15) -> None:
        self.stopping.set()
        self.core.closing = True
        self.core.checks.stop_all()
        with self.core.db.changed:
            for signal in list(self.core.signals.values()):
                signal.set()
            self.core.db.changed.notify_all()
        if self.awake:
            self.awake.end()
        end = time.monotonic() + seconds
        for thread in [self.main, self.timer, self.joiner, *self.threads]:
            if thread.is_alive():
                thread.join(max(0.1, end - time.monotonic()))

    def _loop(self) -> None:
        self._recover()
        db = self.core.db
        ahead = time.time() - time.monotonic()  # grows when the machine sleeps
        while not self.stopping.is_set():
            seen = db.commits
            try:
                while not self.stopping.is_set() and (turn := self._take()):
                    self.threads = [t for t in self.threads if t.is_alive()]
                    self.threads.append(threading.Thread(target=self._work, args=turn, name=f"turn-{turn[0]}", daemon=True))
                    self.threads[-1].start()
                slept, ahead = time.time() - time.monotonic() - ahead, time.time() - time.monotonic()
                paused = pause.since(self.core)
                if not paused:                  # a pause is added to the runs as a whole when it ends
                    if slept > 5:
                        self.core.slept(slept)
                    self.core.expire()
                    self._memory()
                if self.awake:
                    self.awake.end() if paused else self.awake.look()
                self.beat = time.monotonic()
            except Exception:
                log.exception("the scheduler failed; it goes on")
                self.stopping.wait(TICK_S)
            with db.changed:
                if db.commits == seen and not self.stopping.is_set():
                    db.changed.wait(TICK_S)

    def _memory(self) -> None:
        """A turn that takes very much memory with all it started is stopped, and the person asked whether it goes on."""
        if time.monotonic() - self.memory_at < MEMORY_LOOK_S or not self.core.signals:
            return
        self.memory_at = time.monotonic()
        ids = list(self.core.signals)
        at_work = {r["id"]: r["pid"] for r in self.core.db.all(f"SELECT id, pid FROM main.turns WHERE state='running' AND pid IS NOT NULL AND id IN ({','.join('?' * len(ids))})", *ids)}
        if at_work:
            self.core.steps.watch.memory(at_work)

    def _take(self) -> tuple[int, threading.Event] | None:
        with self.core.db.changed:  # the signal exists before anyone can cancel the claimed turn
            turn_id = None if self.stopping.is_set() or pause.since(self.core) else self.core.claim()
            if turn_id is None:
                return None
            cancel = self.core.signals[turn_id] = threading.Event()
            return turn_id, cancel

    def _work(self, turn_id: int, cancel: threading.Event) -> None:
        core = self.core
        try:
            try:
                spec = TurnSpec(**core.prepare(turn_id), mcp_url=self.mcp_url)
                result = self.run_turn(spec, on_start=lambda pid, at: core.started(turn_id, pid, at),
                                       on_session=lambda sid: core.session_named(turn_id, sid), cancel=cancel,
                                       on_step=lambda step: core.steps.record(turn_id, step),
                                       on_text=lambda text: core.tell_live(turn_id, text),
                                       on_limits=lambda raw: core.limits_seen(turn_id, raw),
                                       on_ask=lambda **asked: (core.questions.put(turn_id, asked["title"], **asked["detail"], gone=cancel.is_set) if asked["kind"] == "question"
                                                               else core.approvals.ask(turn_id, gone=cancel.is_set, **asked)))
            except Exception as error:
                log.exception("turn %s failed inside OpenTeam", turn_id)
                result = TurnResult("failed", error=f"internal error: {type(error).__name__}: {failure(error)}")
            now_tree = core.turn_tree(turn_id)
            core.states.turn_over(turn_id, now_tree)
            why = core.steps.watch.take(turn_id)          # OpenTeam stopped it itself: it went round in circles, or took very much
            if self.stopping.is_set() and result.status == "cancelled":
                core.interrupted(turn_id, now_tree, clean=True)
            elif result.status == "cancelled" and pause.since(core):
                pause.stopped(core, turn_id, now_tree)
            elif result.status == "cancelled" and why:
                stall.stopped(core, turn_id, why, now_tree)
            else:
                core.finish_turn(turn_id, result, now_tree)
        except Exception:
            log.exception("turn %s could not be saved", turn_id)  # it stays `running`: the next start recovers it
        finally:
            with core.db.changed:
                core.signals.pop(turn_id, None)
                core.holding.pop(turn_id, None)
                core.db.commits += 1  # its seat is free now
                core.db.changed.notify_all()
