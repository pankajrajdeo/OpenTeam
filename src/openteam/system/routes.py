"""The routes of /api that are not in server/http.py. A module adds its own with @route; http.py looks them up here."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

TABLE: list[tuple] = []


class Download(NamedTuple):
    """An answer that is a file."""
    path: Path
    kind: str
    name: str
    inline: bool = False
    framed: bool = False   # a PDF that the page shows in a frame


@dataclass
class Call:
    server: Any
    core: Any
    p: Any              # who asks
    args: dict          # the query of a GET, the JSON body of a POST


def route(method: str, pattern: str, *scopes: str, here: bool = False):
    """`scopes` may call it. With `here`, only from this computer: never from a paired phone."""
    def keep(function):
        TABLE.append((method, re.compile(pattern), scopes, here, function))
        return function
    return keep


def find(method: str, path: str):
    """(function, scopes, here, groups) of the route for a request, or None."""
    for kind, pattern, scopes, here, function in TABLE:
        match = kind == method and pattern.fullmatch(path)
        if match:
            return function, scopes, here, match.groups()
    return None
