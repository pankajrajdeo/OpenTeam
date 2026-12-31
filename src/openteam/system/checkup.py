"""Two things that the person asks for in the settings: is everything in order here, and is there a newer version. Nothing asks by itself."""
from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.request

from .. import __version__
from . import config, install
from .callers import refuse
from .routes import route

RELEASES = "https://api.github.com/repos/pankajrajdeo/OpenTeam/releases/latest"
UPDATE = ("Open Terminal and run the line that installed OpenTeam once more. It is on https://github.com/pankajrajdeo/OpenTeam. "
          "Your conversations and settings stay.")
WAIT_S = 10

_looking = threading.Lock()


@route("POST", "/api/health", "web", here=True)
def _health(call):
    """What `openteam doctor` finds. It starts each program to ask it, so it may take a minute; everything else goes on meanwhile."""
    if not _looking.acquire(blocking=False):
        raise refuse("busy", "Everything is being checked already.", 409, next="Wait a moment for the result.")
    try:
        found = [*install.checks(), *((False, note, "") for note in install.refused(call.core.accounts.overview()["harnesses"]))]
    finally:
        _looking.release()
    return {"checks": [{"state": "ok" if ok else "note" if ok is None else "fix", "text": what, **({"next": fix} if fix and not ok else {})} for ok, what, fix in found],
            "home": config.shown_home(), "version": __version__}


def _parts(version: str) -> tuple[int, ...] | None:
    found = re.fullmatch(r"v?(\d+(?:\.\d+){0,3})", str(version).strip())
    return tuple(map(int, (found[1] + ".0.0.0").split(".")[:4])) if found else None


@route("POST", "/api/health/version", "web", here=True)
def _version(call):
    """The public list of releases, asked without a sign-in, and without a word about the person or this computer."""
    said = {"version": __version__, "newer": None, "known": False}
    ask = urllib.request.Request(RELEASES, headers={"User-Agent": "OpenTeam", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(ask, timeout=WAIT_S) as reply:
            newest = str(json.loads(reply.read(2_000_000))["tag_name"])
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return {**said, "known": True, "how": "No version has been released yet, so there is nothing to update."}
        return {**said, "how": "GitHub does not answer this question at the moment. Try again later."}
    except (OSError, ValueError, KeyError, TypeError):
        return {**said, "how": "The list of versions could not be reached. Try again when this computer is online."}
    there, here = _parts(newest), _parts(__version__)
    if not there or not here:
        return {**said, "how": "The newest version has a name that cannot be compared. Look on https://github.com/pankajrajdeo/OpenTeam/releases."}
    if there > here:
        return {**said, "known": True, "newer": newest.removeprefix("v"), "how": UPDATE}
    return {**said, "known": True, "how": "This is the newest version."}
