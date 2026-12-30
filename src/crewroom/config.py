"""Paths, defaults and config.toml. A missing file means the defaults."""
from __future__ import annotations

import ast
import copy
import json
import os
import re
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python 3.10
    tomllib = None

CHATS = ("slack", "teams")      # the chat apps; each is also a scope, a door and the name of its files

DEFAULTS = {
    "port": 8790,
    "projects": {},      # name = "/path/to/folder": the only folders the web page and the chat apps can use
    "accounts": {},      # [accounts.claude] name = "/path/to/login/folder"
    "lead": {"harness": None, "model": None, "effort": None, "account": None,
             "models": [],        # models its teams may use; empty means any
             "max_teams": 3},     # team runs it may start for one request
    "limits": {"seats": 6, "turns": 24, "minutes": 30, "turn_minutes": 15,
               "active_runs": 8, "runs_per_hour": 40, "parallel_turns": 8},
    "slack": {"runs_per_day": 40},
    "teams": {"runs_per_day": 40},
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


def path() -> Path:
    return home() / "config.toml"


def _small_toml(text: str) -> dict:
    """The part of TOML this file needs, for Python 3.10: tables and one-line values."""
    out: dict = {}
    table = out
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        head = re.fullmatch(r"\[([\w.\-]+)\]\s*(#.*)?", line)
        if head:
            table = out
            for part in head.group(1).split("."):
                table = table.setdefault(part, {})
            continue
        pair = re.fullmatch(r"\"?([\w\-]+)\"?\s*=\s*(.+)", line)
        try:
            value = pair.group(2)
            word = re.fullmatch(r"(true|false)\s*(#.*)?", value)
            table[pair.group(1)] = word.group(1) == "true" if word else ast.literal_eval(value)
        except (AttributeError, ValueError, SyntaxError):
            raise ConfigError(f"config.toml line {number} is not understood: {line}") from None
    return out


def load() -> dict:
    """Read on every call, so a change in the file applies without a restart."""
    result = copy.deepcopy(DEFAULTS)
    try:
        text = path().read_text()
    except FileNotFoundError:
        text = ""
    try:
        found = tomllib.loads(text) if tomllib else _small_toml(text)
    except ValueError as error:
        raise ConfigError(f"config.toml is not valid: {error}") from None
    for key, value in found.items():
        if isinstance(DEFAULTS.get(key), dict):
            if not isinstance(value, dict):
                raise ConfigError(f"config.toml: {key} must be a table")
            result[key].update(value)
        else:
            result[key] = value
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
