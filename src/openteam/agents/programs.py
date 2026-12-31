"""Installing a program that is missing, from the page on this computer, after the person's yes there.

What runs is the maker's own installer, whose address stands in the adapter. From the request comes only which of the programs it is,
and that is looked up here. The script is fetched whole before a line of it runs, and gets no terminal, so it cannot ask for a password.
"""
from __future__ import annotations

import logging
import os
import signal
import subprocess
import tempfile
import threading
from pathlib import Path

from ..system.callers import refuse
from ..system.routes import route
from . import adapters

log = logging.getLogger("openteam")

CURL = "/usr/bin/curl"
FETCH_S, INSTALL_S = 90, 1200       # it loads a few hundred megabytes


class Programs:
    def __init__(self, core):
        self.core = core
        self.lock = threading.Lock()
        self.now: dict | None = None        # one at a time: {"state", "harness", "message"}
        self.proc: subprocess.Popen | None = None

    def missing(self) -> list[dict]:
        """The built-in programs that are not on this computer, with what the page has to say before it installs one."""
        found = self.core.adapters.available()
        return [{"name": a.name, "label": a.label, "maker": a.maker, "plan": a.plan, "address": a.installer[0], "page": a.installer[2]}
                for a in adapters.ADAPTERS.built_in.values() if a.installer and a.name in found and not found[a.name].get("path")]

    def install(self, args: dict) -> dict:
        adapter = adapters.ADAPTERS.built_in.get(str(args.get("harness")))
        if not adapter or not adapter.installer:
            raise refuse("invalid", "There is no such program.")
        with self.lock:
            if self.now and self.now["state"] == "working":
                if self.now["harness"] == adapter.name:     # pressed twice, or the page was loaded again
                    return self.progress()
                raise refuse("busy", "Another program is being installed. Wait until it is there.", 409)
            if adapter.binary():
                adapters.available(refresh=True)
                raise refuse("there", f"{adapter.label} is on this computer already.", 409)
            self.now = {"state": "working", "harness": adapter.name, "message": ""}
            threading.Thread(target=self._work, args=(self.now, adapter), name="install", daemon=True).start()
        return self.progress()

    def _work(self, now: dict, adapter) -> None:
        address, shell, _ = adapter.installer
        try:
            with tempfile.TemporaryDirectory(prefix="openteam-install-") as folder:
                script = Path(folder) / "install.sh"
                code, _ = self._run(now, [CURL, "-fsSL", "--proto", "=https", "-o", str(script), address], {}, FETCH_S)
                if code:
                    problem = f"The installer of {adapter.maker} could not be fetched. Check the internet connection, then try again."
                elif script.read_bytes()[:2] != b"#!":
                    problem = f"{address} did not answer with an installer. A company network may block it, or it is not offered in your country."
                else:
                    code, said = self._run(now, [shell, str(script)], adapter.installer_env, INSTALL_S)
                    problem = "" if not code and adapter.binary() else f"The installer of {adapter.maker} did not finish. {said}".strip()
        except (OSError, subprocess.SubprocessError) as error:
            log.warning("%s could not be installed: %s", adapter.name, type(error).__name__)
            problem = "The installer could not be started on this computer."
        adapters.available(refresh=True)
        if not problem and now["state"] == "working":
            self._connect(adapter)
        with self.lock:
            if now["state"] == "working":
                now.update(state="failed" if problem else "done", message=problem)

    def _run(self, now: dict, argv: list[str], more: dict, seconds: float) -> tuple[int, str]:
        """The exit code and the last line that was said."""
        with self.lock:
            if now["state"] != "working":
                return 1, ""
            self.proc = proc = subprocess.Popen(argv, env={**adapters.clean_env(), **more}, cwd=str(Path.home()), stdin=subprocess.DEVNULL,
                                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True)
        try:
            said, _ = proc.communicate(timeout=seconds)
        except subprocess.TimeoutExpired:
            self._end(proc)
            return 1, "It took too long."
        lines = [line.strip() for line in said.splitlines() if line.strip()]
        return proc.returncode, lines[-1][:300] if lines else ""

    @staticmethod
    def _connect(adapter) -> None:
        """What `openteam install` does for the programs it finds. A trial run has no copy of its own, and leaves their settings alone."""
        from ..system import install      # it needs the adapters
        if install.script().exists():
            for problem in install.register([(adapter.name, None)]):
                log.warning("a new program was not told about OpenTeam: %s", problem)

    @staticmethod
    def _end(proc) -> None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    def progress(self) -> dict:
        return dict(self.now or {"state": "none"})

    def cancel(self) -> dict:
        with self.lock:
            if self.now and self.now["state"] == "working":
                self.now["state"] = "cancelled"
                if self.proc and self.proc.poll() is None:
                    self._end(self.proc)
        return self.progress()


@route("GET", "/api/programs/flow", "web", here=True)
def _flow(call):
    return call.core.programs.progress()


@route("POST", "/api/programs/install", "web", here=True)
def _install(call):
    return call.core.programs.install(call.args)


@route("POST", "/api/programs/cancel", "web", here=True)
def _cancel(call):
    return call.core.programs.cancel()
