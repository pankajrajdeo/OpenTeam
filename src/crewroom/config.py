"""Paths, defaults and config.toml. A missing file means the defaults."""
from __future__ import annotations

import copy
import json
import os
import tomllib
from pathlib import Path

CHATS = ("slack", "teams", "telegram")      # the chat apps; each is also a scope, a door and the name of its files
PRIVATE = {"slack": "D"}                     # how the place of a private talk begins, for an app where there are others too

DEFAULTS = {
    "port": 8790,
    "remote": {"port": 8791},   # the listener for a paired phone, behind `tailscale serve`
    "projects": {},      # name = "/path/to/folder": the only folders the web page and the chat apps can use
    "accounts": {},      # [accounts.claude] name = "/path/to/login/folder"
    "lead": {"harness": None, "model": None, "effort": None, "account": None,
             "models": [],        # models its teams may use; empty means any
             "max_teams": 3},     # team runs it may start for one request
    "limits": {"seats": 6, "turns": 24, "minutes": 30, "turn_minutes": 15,
               "active_runs": 8, "runs_per_hour": 40, "parallel_turns": 8},
    "slack": {"runs_per_day": 40},
    "teams": {"runs_per_day": 40},
    "telegram": {"runs_per_day": 40},
    "mcp": {},           # [mcp.NAME] url or command: tool servers that members may be given, see tools.py
    "env": {},           # extra environment variables for every CLI that Crewroom starts
}


class ConfigError(Exception):
    pass


def home() -> Path:
    return Path(os.environ.get("CREWROOM_HOME") or Path.home() / ".crewroom").expanduser()


def chat_is_on(name: str) -> bool:
    """Whether the person has set up this chat app and not turned it off."""
    try:
        return bool(json.loads((home() / f"{name}.json").read_text()).get("on"))
    except (OSError, ValueError):
        return False


def saved_projects() -> dict:
    """The projects that were added on the page."""
    try:
        found = json.loads((home() / "projects.json").read_text())
        return {str(k): str(v) for k, v in found.items()}
    except (OSError, ValueError, AttributeError):
        return {}


def saved_accounts() -> dict:
    """The logins that were added on the page."""
    try:
        found = json.loads((home() / "logins.json").read_text())
        return {str(k): dict(v) for k, v in found.items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def saved_tools() -> dict:
    """The tool servers that were added on the page."""
    try:
        found = json.loads((home() / "tools.json").read_text())
        return {str(k): dict(v) for k, v in found.items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def path() -> Path:
    return home() / "config.toml"


def load() -> dict:
    """Read on every call, so a change in the file applies without a restart."""
    result = copy.deepcopy(DEFAULTS)
    try:
        text = path().read_text()
    except FileNotFoundError:
        text = ""
    try:
        found = tomllib.loads(text)
    except ValueError as error:
        raise ConfigError(f"config.toml is not valid: {error}") from None
    for key, value in found.items():
        if isinstance(DEFAULTS.get(key), dict):
            if not isinstance(value, dict):
                raise ConfigError(f"config.toml: {key} must be a table")
            result[key].update(value)
        else:
            result[key] = value
    result["projects"] = {**saved_projects(), **result["projects"]}
    result["mcp"] = {**saved_tools(), **result["mcp"]}
    saved = saved_accounts()
    result["accounts"] = {name: {**saved.get(name, {}), **(result["accounts"].get(name) or {})}
                          for name in {*saved, *result["accounts"]}}
    for key, value in result["limits"].items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise ConfigError(f"config.toml: limits.{key} must be a positive number")
    if os.environ.get("CREWROOM_PORT"):
        result["port"] = int(os.environ["CREWROOM_PORT"])
    return result


def url() -> str:
    return (os.environ.get("CREWROOM_URL") or f"http://127.0.0.1:{load()['port']}").rstrip("/")


def write_private(target: Path, text: str) -> None:
    """Replace a file at once, readable by the owner only."""
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = target.with_name(f".{target.name}.{os.getpid()}")
    with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as out:
        out.write(text)
    os.replace(temp, target)
