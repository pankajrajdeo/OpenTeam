"""The coding CLIs. Everything the rest of OpenTeam knows about one is declared on its class, in a file of its own here.

An adapter builds one command for one turn and reads its output line by line. The process itself
belongs to runner.py. The flags of claude, codex and agy were chosen from the live behaviour of the CLIs,
those of the experimental ones from their documentation; change with care. docs/develop/adapters.md says how to
add one, and tests/test_conformance.py checks every class in ADAPTERS.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from ...system import config
from .antigravity import Antigravity
from .base import ADAPTERS, CERT_VARS, Adapter, Invalid, NoCopy, Registration, TurnResult, TurnSpec, _capture, account_dir, clean_env  # noqa: F401
from .claude import Claude
from .codex import Codex
from .known import KNOWN, made

ADAPTERS.built_in.update((a.name, a) for a in (Claude(), Codex(), Antigravity()))
_added: tuple[dict | None, dict] = (None, {})
_making = threading.Lock()


def _now() -> dict[str, Adapter]:
    """Those that the person added. The file is read each time, and an adapter is made anew only when its entry changed."""
    global _added
    saved = {name: entry for name, entry in config.saved_agents().items() if name not in ADAPTERS.built_in}
    with _making:
        if saved != _added[0]:
            before, had = _added[0] or {}, _added[1]
            _added = saved, {n: had[n] if n in had and before.get(n) == e else a for n, e in saved.items() if (a := made(n, e))}
        return _added[1]


ADAPTERS.added = _now


def get(harness: str) -> Adapter:
    try:
        return ADAPTERS[harness]
    except KeyError:
        raise Invalid("unknown_harness", f"unknown harness {harness!r}", ADAPTERS) from None


class Gone(Adapter):
    """In place of an agent that the person has taken away: earlier conversations still name it."""

    def __init__(self, name):
        self.name = self.program = name
        self.label = KNOWN[name].label if name in KNOWN else name

    def binary(self):
        return None

    def refuses(self, cwd):
        return f"{self.label} is not one of your agents any more. Add it again, or go on with another one."


def about(harness: str) -> Adapter:
    """What is known of the harness of a seat, also when it is gone."""
    return ADAPTERS.get(harness) or Gone(harness)


FRESH_S = 60      # so long an answer counts before the program is asked again
_known: dict[str, dict] = {}      # what each program last said to --version. `asked`: in this process
_home: Path | None = None
_looks: dict[str, threading.Event] = {}      # those that are being asked
_lock = threading.Lock()
_quick = threading.local()


@contextmanager
def at_once():
    """For what the page reads: inside, `available` waits for no program. It says what is known and asks meanwhile."""
    before = getattr(_quick, "on", False)
    _quick.on = True
    try:
        yield
    finally:
        _quick.on = before


def available(refresh: bool = False) -> dict:
    """Which CLIs are installed and answer. Sign-in is checked by `openteam doctor`, not here.

    Each is asked in a thread of its own, and the last answer is kept, also for the next start. Whoever is about to start work
    waits for a program of which nothing good is known. `refresh`: ask all of them anew and wait."""
    _recall()
    out, pending = {}, []
    for name, adapter in ADAPTERS.built_in.items():
        path = adapter.binary()
        if not path:      # seen without starting anything, so a program that is gone is never "ready"
            out[name] = {"path": None, "version": None, "ok": False, "reason": f"`{adapter.program}` was not found"}
            continue
        last = _known.get(name)
        if refresh or not last or last["path"] != path or not last["asked"] or time.time() - last["at"] >= FRESH_S:
            done = _look(name, adapter, refresh)
            if refresh or not last or last["path"] != path or last["reason"]:
                pending.append((name, done))
        out[name] = path
    if not getattr(_quick, "on", False):
        for _, done in pending:
            done.wait()
    for name, path in list(out.items()):
        if not isinstance(path, str):
            continue
        last = _known.get(name)
        if not last or last["path"] != path:
            out[name] = {"path": path, "version": None, "ok": False, "reason": None, "looking": True}
            continue
        out[name] = {"path": path, "version": last["version"], "ok": last["reason"] is None, "reason": last["reason"],
                     **({"age": max(0, int(time.time() - last["at"]))} if name in _looks else {})}      # old, and being asked again
    return {**out, **{name: _present(a) for name, a in _now().items()}}       # for these no program is started


def _look(name: str, adapter: Adapter, anew: bool) -> threading.Event:
    with _lock:
        if name in _looks and not anew:
            return _looks[name]
        done = _looks[name] = threading.Event()

    def ask():
        found = None
        try:
            found = adapter.present()
        finally:
            with _lock:
                if found:
                    _known[name] = {"path": found[0], "version": found[1], "reason": found[2], "at": time.time(), "asked": True}
                    _keep()
                if _looks.get(name) is done:
                    del _looks[name]
            done.set()

    threading.Thread(target=ask, daemon=True, name=f"look-{name}").start()
    return done


def _recall() -> None:
    """The answers of the last run, read once."""
    global _home
    with _lock:
        if _home == config.home():
            return
        _home = config.home()
        _known.clear()
        try:
            for name, last in json.loads((_home / "programs.json").read_text()).items():
                _known[name] = {"path": str(last["path"]), "version": last["version"], "reason": last["reason"],
                                "at": float(last["at"]), "asked": False}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass


def _keep() -> None:
    """Best effort: without the file the next start asks and waits for the answers."""
    try:
        temp = _home / f".programs.{uuid.uuid4().hex}"
        temp.write_text(json.dumps({n: {k: v for k, v in last.items() if k != "asked"} for n, last in _known.items()}))
        os.replace(temp, _home / "programs.json")
    except OSError:
        pass


def _present(adapter: Adapter) -> dict:
    path, version, reason = adapter.present()
    return {"path": path, "version": version, "ok": reason is None, "reason": reason}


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
    if not refresh and (adapter.kind != "cli" or saved and age < 86400):      # the page asks an added agent when the person wants to know (added.py)
        if not saved:
            return []
        return [{**m, "source": "cache", "age_s": int(age)} for m in saved["models"]]
    try:
        models = adapter.models() if adapter.binary() else []
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        models = []
    if models:
        keep_models(harness, models)
        return [{**m, "source": "live", "age_s": 0} for m in models]
    return [{**m, "source": "cache", "age_s": int(age)} for m in saved["models"]] if saved else []


def keep_models(harness: str, models: list[dict]) -> None:
    cache = config.home() / f"models-{harness}.json"
    cache.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = cache.with_name(f".{cache.name}.{uuid.uuid4().hex}")
    temp.write_text(json.dumps({"at": time.time(), "models": models}))
    os.replace(temp, cache)


def validate(harness: str, model: str | None, effort: str | None) -> None:
    adapter = get(harness)
    if effort and effort not in adapter.efforts:
        raise Invalid("invalid_effort", f"{harness} has no effort {effort!r}", adapter.efforts)
    if not model:
        return
    listed = {m["id"]: m for m in list_models(harness)}
    if model not in listed and not re.fullmatch(adapter.model_ids, model):
        raise Invalid("invalid_model", f"{model!r} is not a model id")
    model, effort = adapter.split_model(model, effort, listed)
    entry = listed.get(model)
    if entry:
        if effort and effort not in entry["efforts"]:
            raise Invalid("invalid_effort", f"{model} does not take effort {effort!r}", entry["efforts"])
    elif listed and not adapter.takes_unlisted(model):
        # refused here, because the CLI would do it only after spending time
        raise Invalid("invalid_model", f"{harness} does not list a model {model!r}", listed)


def tools(harness: str) -> bool:
    return about(harness).tools


def subs(harness: str) -> dict:
    """For people: may this one have sub-agents, and what is there to know about it?"""
    return {"ok": about(harness).subs, "note": about(harness).subs_note, "fixed": about(harness).subs_fixed}


def session_form(harness: str) -> str:
    return about(harness).session_form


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


def kind(harness: str) -> dict:
    """What to call it, and which sort it is: "cli" is built in, "acp" and "url" were added by the person."""
    return {"label": about(harness).label, "kind": about(harness).kind}


def outside(harness: str) -> bool:
    """Is it on another computer? What is written to it leaves this one."""
    return about(harness).outside


def newer(version: str | None, tested: str | None) -> bool:
    """Is an installed version newer than the one that was tried?"""
    def parts(text):
        return [int(n) for n in re.findall(r"\d+", text)[:3]]
    return bool(version and tested and parts(version) > parts(tested))


def programs() -> list[str]:
    """The commands of the agents that can be added, for the PATH of the daemon."""
    return list(dict.fromkeys(known.command[0] for known in KNOWN.values()))


def labels() -> str:
    """The products that can be relied on, for a sentence."""
    return ", ".join(a.label for a in ADAPTERS.values() if not a.experimental)


# ---- what the core asks about a harness; it never looks at the name ------------------------------------------

def read_only(harness: str) -> str | None:
    """What read-only access means for this CLI, in full sentences for people. None when it has no such mode."""
    adapter = about(harness)
    return adapter.read_only if adapter.read_only_by != "none" else None


def lists_files(harness: str) -> bool:
    """Can a read-only seat find out by itself which files there are?"""
    return about(harness).lists_files


def own_rules(harness: str) -> tuple:
    return about(harness).own_rules


def remembered(folder: str) -> list[dict]:
    """What the CLIs' own memories hold about a folder of the person."""
    return [{**found, "label": a.label} for a in ADAPTERS.values() for found in a.remembered(folder)]


def boxed(harness: str) -> bool:
    """Do its commands run in a sandbox of its own, so that a seat that only reads may run the tests too?"""
    return about(harness).boxed


def reads_web(harness: str, write: bool) -> bool:
    """Can a seat be given the web?"""
    return about(harness).web == "always" or (write and about(harness).web == "writing")


def asks(harness: str) -> bool:
    """Can a seat ask the person before each change?"""
    return about(harness).asks


def modes(harness: str) -> tuple:
    """Which of the modes "edits" and "auto" a seat keeps to. For the others it asks as always."""
    return about(harness).modes if about(harness).asks else ()


def resume_command(harness: str, session: str, cwd: str, account: str | None = None) -> str | None:
    """What a person types to go on with a seat's session in a terminal."""
    adapter = about(harness)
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
    return about(harness).writes_confined
