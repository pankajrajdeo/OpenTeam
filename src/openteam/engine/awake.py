"""Keeps the computer from falling asleep by itself while somebody works. One process of the system for everything (`caffeinate` on a
Mac, `systemd-inhibit` on Linux); it ends with OpenTeam, also when OpenTeam is killed. A closed lid still means sleep, and then the
time away does not count."""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from ..system import unit
from ..system.callers import Refused
from ..system.routes import route

log = logging.getLogger("openteam")
# In WSL a lock holds Linux only, and Windows sleeps all the same. Elsewhere on Linux it needs a running systemd (sd_booted(3)).
PROGRAM = ("/usr/bin/caffeinate" if sys.platform == "darwin" else
           shutil.which("systemd-inhibit") if unit.linux() and not unit.wsl() and Path("/run/systemd/system").is_dir() else None)
SOON_S = 12 * 3600        # a pause that is longer than this may be slept through


class Awake:
    def __init__(self, core):
        self.core, self.process, self.refused = core, None, False

    def works(self) -> bool:
        """Is anything under way, or does it go on by itself soon? What waits for the person does not count."""
        return bool(self.core.db.value("SELECT EXISTS (SELECT 1 FROM turns WHERE state='running' OR (state='queued' AND coalesce(not_before,0)<=?)) OR EXISTS (SELECT 1 FROM tasks WHERE room IS NOT NULL "
                                       "AND (state IN ('doing','joining') OR (state='open' AND not_before BETWEEN ? AND ?)))", time.time() + SOON_S, time.time(), time.time() + SOON_S))

    def look(self) -> None:
        wanted = bool(PROGRAM) and not self.refused and self.core._setting("keep_awake", True) and self.works()
        linux = bool(PROGRAM) and PROGRAM.endswith("systemd-inhibit")
        if wanted and linux and self.process and self.process.poll():      # the system does not give the lock: do not ask at every look
            log.warning("the computer cannot be kept awake: systemd-inhibit ended with %s", self.process.returncode)
            self.refused = True
        elif wanted and (not self.process or self.process.poll() is not None):
            # `cat` holds the lock until its input closes, which also happens when OpenTeam is killed.
            args = ([PROGRAM, "--what=idle", "--who=OpenTeam", "--why=Agents are at work", "--mode=block", "cat"] if linux else
                    [PROGRAM, "-i", "-w", str(os.getpid())])
            try:
                self.process = subprocess.Popen(args, stdin=subprocess.PIPE if linux else subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError as error:
                log.warning("the computer cannot be kept awake: %s", error)
        elif not wanted:
            self.end()

    def end(self) -> None:
        if self.process:
            if self.process.stdin:
                self.process.stdin.close()
            else:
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
