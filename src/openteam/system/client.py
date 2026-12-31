"""How the command line asks the running daemon, and what of its answers may reach a terminal."""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request

from . import config


class Failed(Exception):
    pass


def request(path: str, headers: dict | None = None, timeout: float = 30, body: dict | None = None):
    try:
        token = os.environ.get("OPENTEAM_TOKEN") or (config.home() / "token").read_text().strip()
    except FileNotFoundError:
        raise Failed("there is no token yet: start the daemon (`openteam install` or `openteam serve`)") from None
    data = None if body is None else json.dumps(body).encode()
    ask = urllib.request.Request(config.url() + path, data,
                                 headers={"Authorization": f"Bearer {token}", **({"Content-Type": "application/json"} if data else {}),
                                          **(headers or {})})
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never through a proxy
        return opener.open(ask, timeout=timeout)
    except urllib.error.HTTPError as error:
        try:
            said = json.loads(error.read())["error"]
            raise Failed("\n".join(filter(None, [said["message"], said.get("next")]))) from None
        except (ValueError, KeyError, TypeError):
            raise Failed(f"the daemon answered {error.code}") from None
    except OSError:
        raise Failed(f"the daemon does not answer at {config.url()}; `openteam doctor` says why") from None


def get(path: str):
    with request(path) as reply:
        return json.load(reply)


def post(path: str, body: dict):
    with request(path, timeout=60, body=body) as reply:
        return json.load(reply)


def printable(text) -> str:
    """Agent text must not be able to drive the terminal."""
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", str(text))
