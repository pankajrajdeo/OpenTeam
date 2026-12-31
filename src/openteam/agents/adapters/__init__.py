"""The coding CLIs. Everything the rest of OpenTeam knows about one is declared on its class, in a file of its own here.

An adapter builds one command for one turn and reads its output line by line. The process itself
belongs to runner.py. The flags of claude, codex and agy were chosen from the live behaviour of the CLIs,
those of the experimental ones from their documentation; change with care. docs/ADAPTERS.md says how to
add one, and tests/test_conformance.py checks every class in ADAPTERS.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import time
import uuid

from ...system import config
from .antigravity import Antigravity
from .base import ADAPTERS, CERT_VARS, Adapter, Invalid, NoCopy, Registration, TurnResult, TurnSpec, _capture, account_dir, clean_env  # noqa: F401
from .claude import Claude
from .codex import Codex
from .copilot import Copilot

ADAPTERS.update((a.name, a) for a in (Claude(), Codex(), Antigravity(), Copilot()))


def get(harness: str) -> Adapter:
    if harness not in ADAPTERS:
        raise Invalid("unknown_harness", f"unknown harness {harness!r}", ADAPTERS)
    return ADAPTERS[harness]


_available: tuple[float, dict] = (0.0, {})


def available(refresh: bool = False) -> dict:
    """Which CLIs are installed and answer. Sign-in is checked by `openteam doctor`, not here."""
    global _available
    if not refresh and time.monotonic() - _available[0] < 60:
        return _available[1]
    result = {}
    for name, adapter in ADAPTERS.items():
        path, version, reason = adapter.binary(), None, None
        if not path:
            reason = f"`{adapter.program}` was not found"
        else:
            try:
                out = _capture([path, "--version"], clean_env(), timeout=15)
                match = re.search(r"\d+\.\d+[\w.\-]*", out)
                version = match.group(0) if match else out.strip()[:60] or None
                if not out:
                    reason = f"`{path} --version` failed"
            except (OSError, subprocess.SubprocessError) as error:
                reason = f"`{path}` did not run: {type(error).__name__}"
        result[name] = {"path": path, "version": version, "ok": reason is None, "reason": reason}
    _available = (time.monotonic(), result)
    return result


def list_models(harness: str, refresh: bool = False) -> list[dict]:
    """The CLI's own catalogue, without a model call. Kept for a day; a stale copy beats none."""
    adapter = get(harness)
    cache = config.home() / f"models-{harness}.json"
    saved = None
    try:
        saved = json.loads(cache.read_text())
        age = time.time() - saved["at"]
    except (OSError, ValueError, KeyError, TypeError):
        age = None
    if saved and not refresh and age < 86400:
        return [{**m, "source": "cache", "age_s": int(age)} for m in saved["models"]]
    try:
        models = adapter.models() if adapter.binary() else []
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        models = []
    if models:
        cache.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temp = cache.with_name(f".{cache.name}.{uuid.uuid4().hex}")
        temp.write_text(json.dumps({"at": time.time(), "models": models}))
        os.replace(temp, cache)
        return [{**m, "source": "live", "age_s": 0} for m in models]
    return [{**m, "source": "cache", "age_s": int(age)} for m in saved["models"]] if saved else []


def validate(harness: str, model: str | None, effort: str | None) -> None:
    adapter = get(harness)
    if effort and effort not in adapter.efforts:
        raise Invalid("invalid_effort", f"{harness} has no effort {effort!r}", adapter.efforts)
    if not model:
        return
    if not re.fullmatch(r"arn:[A-Za-z0-9._:/\[\]\-]+|[A-Za-z0-9][A-Za-z0-9._:@\[\]\-]*", model):   # a Bedrock ARN has a /
        raise Invalid("invalid_model", f"{model!r} is not a model id")
    listed = {m["id"]: m for m in list_models(harness)}
    model, effort = adapter.split_model(model, effort, listed)
    entry = listed.get(model)
    if entry:
        if effort and effort not in entry["efforts"]:
            raise Invalid("invalid_effort", f"{model} does not take effort {effort!r}", entry["efforts"])
    elif listed and not adapter.takes_unlisted(model):
        # refused here, because the CLI would do it only after spending time
        raise Invalid("invalid_model", f"{harness} does not list a model {model!r}", listed)


def tools(harness: str) -> bool:
    return get(harness).tools


def subs(harness: str) -> dict:
    """For people: may this one have sub-agents, and what is there to know about it?"""
    return {"ok": get(harness).subs, "note": get(harness).subs_note, "fixed": get(harness).subs_fixed}


def session_form(harness: str) -> str:
    return get(harness).session_form


SUB = {"depth": 2, "at_once": 3, "model": "same", "effort": None}


def check_sub(harness: str, sub) -> dict | None:
    """The sub-agents a seat may start: how deep (1: they start none themselves), how many at once, and with which model:
    "same" as the seat, "any" that the seat picks, or one id. None when it may start none."""
    if sub is True:
        sub = {"on": True}
    if not sub or not isinstance(sub, dict) or sub.get("on") is False:
        return None
    unknown = set(sub) - set(SUB) - {"on"}
    if unknown:
        raise Invalid("invalid", f"unknown setting for sub-agents: {', '.join(sorted(map(str, unknown)))}", SUB)
    out = {k: sub.get(k) or v for k, v in SUB.items()}
    for key, most in (("depth", 3), ("at_once", 8)):
        if type(out[key]) is not int or not 1 <= out[key] <= most:
            raise Invalid("invalid", f"{key} of sub-agents must be a whole number from 1 to {most}")
    if not get(harness).subs:
        raise Invalid("no_sub_agents", f"{get(harness).label} cannot have sub-agents here. {get(harness).subs_note}")
    if not isinstance(out["model"], str) or not isinstance(out["effort"], (str, type(None))):
        raise Invalid("invalid_model", "the model and the effort of sub-agents are texts")
    validate(harness, None if out["model"] in ("same", "any") else out["model"], out["effort"])
    return out


def newer(version: str | None, tested: str | None) -> bool:
    """Is an installed version newer than the one that was tried?"""
    def parts(text):
        return [int(n) for n in re.findall(r"\d+", text)[:3]]
    return bool(version and tested and parts(version) > parts(tested))


def labels() -> str:
    """The products that can be relied on, for a sentence."""
    return ", ".join(a.label for a in ADAPTERS.values() if not a.experimental)


# ---- what the core asks about a harness; it never looks at the name ------------------------------------------

def read_only(harness: str) -> str | None:
    """What read-only access means for this CLI, in full sentences for people. None when it has no such mode."""
    adapter = get(harness)
    return adapter.read_only if adapter.read_only_by != "none" else None


def lists_files(harness: str) -> bool:
    """Can a read-only seat find out by itself which files there are?"""
    return get(harness).lists_files


def own_rules(harness: str) -> tuple:
    return get(harness).own_rules


def remembered(folder: str) -> list[dict]:
    """What the CLIs' own memories hold about a folder of the person."""
    return [{**found, "label": a.label} for a in ADAPTERS.values() for found in a.remembered(folder)]


def reads_web(harness: str, write: bool) -> bool:
    """Can a seat be given the web?"""
    return get(harness).web == "always" or (write and get(harness).web == "writing")


def asks(harness: str) -> bool:
    """Can a seat ask the person before each change?"""
    return get(harness).asks


def resume_command(harness: str, session: str, cwd: str, account: str | None = None) -> str | None:
    """What a person types to go on with a seat's session in a terminal."""
    adapter = get(harness)
    more = adapter.continues(session)
    if not more:
        return None
    try:
        folder = account_dir(harness, account)
    except Invalid:
        return None
    login = f"{adapter.account_var}={shlex.quote(folder)} " if folder and adapter.account_var else ""
    return f"cd {shlex.quote(cwd)} && {login}{adapter.program} {shlex.join(more)}"


def efforts(harness: str) -> list[str]:
    """Every effort this CLI knows, for a model whose own list is unknown."""
    return list(get(harness).efforts)


def writes_confined(harness: str) -> bool:
    """True when a seat with write access is kept in its folder by the operating system."""
    return get(harness).writes_confined
