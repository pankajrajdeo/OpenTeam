"""Paths, defaults and config.toml. A missing file means the defaults."""
from __future__ import annotations

import copy
import json
import os
import tomllib
from pathlib import Path

LOOSER = ("edits", "auto")      # the ways of "ask" with less asking: file changes go through, or it works on its own inside a fence; chosen only on the page of this computer
CHATS = ("slack", "teams", "telegram")      # the chat apps; each is also a scope, a door and the name of its files


def app_name(door: str) -> str:
    """A chat app as a text names it."""
    return "Microsoft Teams" if door == "teams" else door.capitalize()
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
               "hours": 4, "runs_per_hour": 40, "auto_per_day": 60, "parallel_turns": 8, "tasks_at_once": 3,
               "tool_calls": 500},
    "slack": {"runs_per_day": 40},
    "teams": {"runs_per_day": 40},
    "telegram": {"runs_per_day": 40},
    "mcp": {},           # [mcp.NAME] url or command: tool servers that members may be given, see tools.py
    "env": {},           # extra environment variables for every CLI that OpenTeam starts
}


class ConfigError(Exception):
    pass


def home() -> Path:
    return Path(os.environ.get("OPENTEAM_HOME") or Path.home() / ".openteam").expanduser()


def shown_home() -> str:
    """The same as a person reads it."""
    folder, user = home(), Path.home()
    return f"~/{folder.relative_to(user).as_posix()}" if folder.is_relative_to(user) else str(folder)


def chat_is_on(name: str) -> bool:
    """Whether the person has set up this chat app and not turned it off."""
    try:
        return bool(json.loads((home() / f"{name}.json").read_text()).get("on"))
    except (OSError, ValueError):
        return False


def projects_file() -> dict:
    """projects.json: {name: {folder?, setup?, checks?, after_join?}}. An entry was only the folder once."""
    try:
        found = json.loads((home() / "projects.json").read_text())
        return {str(k): dict(v) if isinstance(v, dict) else {"folder": str(v)} for k, v in found.items()}
    except (OSError, ValueError, AttributeError):
        return {}


def saved_projects() -> dict:
    """The projects that were added on the page, and their folders."""
    return {name: str(entry["folder"]) for name, entry in projects_file().items() if entry.get("folder")}


def project(name: str) -> dict:
    """{folder, setup, checks: [{name, command}], after_join} of a project. What config.toml says wins."""
    found = _toml().get("projects") or {}
    own = found.get(name)
    entry = {**projects_file().get(name, {}), **(own if isinstance(own, dict) else {"folder": own} if own else {})}
    checks = entry.get("checks") if isinstance(entry.get("checks"), list) else []
    return {"folder": entry.get("folder"), "setup": str(entry.get("setup") or "").strip(),
            "checks": [{"name": str(c["name"]), "command": str(c["command"])} for c in checks
                       if isinstance(c, dict) and c.get("name") and c.get("command")],
            "after_join": entry.get("after_join") is True}       # the person lets the checks run by themselves, see projects/checks.py


def in_config(name: str) -> dict:
    """A project's entry in config.toml as it is written there, which the page does not change."""
    own = (_toml().get("projects") or {}).get(name)
    return own if isinstance(own, dict) else {}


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


def saved_agents() -> dict:
    """The agents that were added on the page, see agents/added.py. Nothing else brings one: no project, and no line of config.toml."""
    try:
        found = json.loads((home() / "agents.json").read_text())
        return {str(k): dict(v) for k, v in found.items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def path() -> Path:
    return home() / "config.toml"


def _toml() -> dict:
    try:
        return tomllib.loads(path().read_text())
    except FileNotFoundError:
        return {}
    except ValueError as error:
        raise ConfigError(f"config.toml is not valid: {error}") from None


def load() -> dict:
    """Read on every call, so a change in the file applies without a restart."""
    result = copy.deepcopy(DEFAULTS)
    for key, value in _toml().items():
        if isinstance(DEFAULTS.get(key), dict):
            if not isinstance(value, dict):
                raise ConfigError(f"config.toml: {key} must be a table")
            result[key].update(value)
        else:
            result[key] = value
    for name, entry in result["projects"].items():      # `project` gives the rest of an entry
        folder = entry.get("folder") if isinstance(entry, dict) else entry
        if not isinstance(folder, str):
            raise ConfigError(f"config.toml: projects.{name} needs a folder")
        result["projects"][name] = folder
    result["projects"] = {**saved_projects(), **result["projects"]}
    result["mcp"] = {**saved_tools(), **result["mcp"]}
    saved = saved_accounts()
    result["accounts"] = {name: {**saved.get(name, {}), **(result["accounts"].get(name) or {})}
                          for name in {*saved, *result["accounts"]}}
    for key, value in result["limits"].items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise ConfigError(f"config.toml: limits.{key} must be a positive number")
    if os.environ.get("OPENTEAM_PORT"):
        result["port"] = int(os.environ["OPENTEAM_PORT"])
    return result


def url() -> str:
    return (os.environ.get("OPENTEAM_URL") or f"http://127.0.0.1:{load()['port']}").rstrip("/")


def write_private(target: Path, text: str) -> None:
    """Replace a file at once, readable by the owner only."""
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = target.with_name(f".{target.name}.{os.getpid()}")
    with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as out:
        out.write(text)
    os.replace(temp, target)
