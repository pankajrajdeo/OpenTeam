"""Keeps the computer from falling asleep by itself while somebody works. One process of macOS for everything; it ends with OpenTeam,
also when OpenTeam is killed. A closed lid still means sleep, and then the time away does not count."""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import time

from ..system.callers import Refused
from ..system.routes import route

log = logging.getLogger("openteam")
PROGRAM = "/usr/bin/caffeinate" if sys.platform == "darwin" else None
SOON_S = 12 * 3600        # a pause that is longer than this may be slept through


class Awake:
    def __init__(self, core):
        self.core, self.process = core, None

    def works(self) -> bool:
        """Is anything under way, or does it go on by itself soon? What waits for the person does not count."""
        return bool(self.core.db.value("SELECT EXISTS (SELECT 1 FROM turns WHERE state='running' OR (state='queued' AND coalesce(not_before,0)<=?)) OR EXISTS (SELECT 1 FROM tasks WHERE room IS NOT NULL "
                                       "AND (state IN ('doing','joining') OR (state='open' AND not_before BETWEEN ? AND ?)))", time.time() + SOON_S, time.time(), time.time() + SOON_S))

    def look(self) -> None:
        wanted = bool(PROGRAM) and self.core._setting("keep_awake", True) and self.works()
        if wanted and (not self.process or self.process.poll() is not None):
            try:
                self.process = subprocess.Popen([PROGRAM, "-i", "-w", str(os.getpid())], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError as error:
                log.warning("the computer cannot be kept awake: %s", error)
        elif not wanted:
            self.end()

    def end(self) -> None:
        if self.process:
            self.process.terminate()
            self.process.wait(5)
            self.process = None


@route("POST", "/api/keep-awake", "owner", "web", here=True)
def _set(call):
    on = call.args.get("on")
    if not isinstance(on, bool):
        raise Refused("invalid", "Say true or false.")
    with call.core.db.tx():
        call.core._set("keep_awake", on)
    return {"keep_awake": on}
