"""Who signed a program, as macOS itself says it: `codesign` checks the signature and names the maker by the Team ID of Apple's developer
programme. Used before a program is installed, and by `doctor` for the ones that are there. Elsewhere nothing can be said, and it says so."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from typing import NamedTuple

CODESIGN = os.environ.get("OPENTEAM_CODESIGN") or "/usr/bin/codesign"
WAIT_S = 60


class Signature(NamedTuple):
    state: str            # "ok", "other" (a valid signature of somebody else), "unsigned", "broken", "script" or "unchecked"
    team: str | None = None


def possible() -> bool:
    return sys.platform == "darwin" and os.access(CODESIGN, os.X_OK)


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([CODESIGN, *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=WAIT_S)


def of(path: str, team: str) -> Signature:
    """What the signature of the program at `path` says, compared with the Team ID of the maker it should come from."""
    try:
        with open(path, "rb") as file:
            if file.read(2) == b"#!":          # a script has no signature of its own; what runs it is another program
                return Signature("script")
    except OSError:
        return Signature("broken")
    if not possible():
        return Signature("unchecked")
    try:
        checked = _run("--verify", "--strict", path)
        if checked.returncode:
            return Signature("unsigned" if "not signed at all" in checked.stderr else "broken")
        found = re.search(r"^TeamIdentifier=(\S+)$", _run("-dv", "--verbose=2", path).stderr, re.M)
    except (OSError, subprocess.SubprocessError):
        return Signature("broken")
    if not found or found[1] == "not":          # "TeamIdentifier=not set": signed on the computer itself, without a maker
        return Signature("unsigned")
    return Signature("ok" if found[1] == team else "other", found[1])
