"""The agents that a person added besides those that are built in: the known ones of adapters/known.py, an own command, an own address.

They stand in ~/.openteam/agents.json, which only this user can read, and only the page writes it, on this computer: adding an agent makes
a command run. No chat app, phone, agent or project can bring one."""
from __future__ import annotations

import json
import re
import shlex
from urllib.parse import urlsplit

from ..system import config
from ..system import keys as vault
from ..system.callers import NAMES, refuse
from ..system.routes import route
from . import adapters
from .adapters.acp import forget
from .adapters.known import KNOWN
from .remote import Trouble, checked
from .tools import _pairs

MOST = 40


def _write(agents: dict) -> None:
    """Where there is a keychain, a key stands in the file as a pointer to it."""
    agents = {name: {**entry, **({"env": vault.protect_in(f"agent.{name}.env", entry["env"])} if entry.get("env") else {}),
                     **({"secret": vault.protect(f"agent.{name}.secret", entry["secret"])} if entry.get("secret") else {})} for name, entry in agents.items()}
    config.write_private(config.home() / "agents.json", json.dumps(agents, indent=1))


def carried_over(core) -> None:
    """GitHub Copilot was built in once. Who has a member with it keeps it."""
    if not (config.home() / "agents.json").exists() and any(m["harness"] == "copilot" for m in core.members()):
        _write({"copilot": {"kind": "known"}})


def _known(name: str, saved: dict) -> dict:
    known, adapter = KNOWN[name], adapters.made(name, {"kind": "known"})
    path, version, reason = adapter.present()
    return {"id": name, "label": known.label, "about": known.about, "site": known.site, "install": known.install, "command": shlex.join(known.command),
            "installed": bool(path), "added": name in saved, "ok": reason is None, "reason": reason, "version": version, "note": adapter.experimental or None,
            "env": sorted((saved.get(name) or {}).get("env") or {})}


def _own(name: str, entry: dict) -> dict:
    """What the page gets: which names there are, never what they hold."""
    adapter = adapters.about(name)
    _, version, reason = adapter.present()
    out = {"id": name, "label": entry["label"], "kind": entry["kind"], "ok": reason is None, "reason": reason, "version": version, "header": entry.get("header"), "env": sorted(entry.get("env") or {})}
    return {**out, **({"url": entry["url"]} if entry["kind"] == "url" else {"command": shlex.join(entry["command"])})}


def shown(name: str, saved: dict) -> dict:
    return _known(name, saved) if saved[name]["kind"] == "known" else _own(name, saved[name])


def _label(args: dict, was: str | None, saved: dict) -> str:
    label = " ".join(str(args.get("label") or "").split())
    if not 0 < len(label) <= 40 or not label.isprintable():
        raise refuse("invalid", "Give it a name of up to 40 letters.", field="label")
    others = {a.label.lower() for a in adapters.ADAPTERS.built_in.values()} | {k.label.lower() for k in KNOWN.values()} | {
        str(e.get("label")).lower() for n, e in saved.items() if n != was}
    if label.lower() in others:
        raise refuse("bad_name", f"There is an agent called {label} already. Choose another name.", field="label")
    return label


def _id(core, label: str, saved: dict) -> str:
    """A name for it that nobody has: members, groups and agents are all called with @."""
    word = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:20].strip("-") or "agent"
    word = word if word[0].isalpha() else f"agent-{word}"[:20].strip("-")
    taken = {*saved, *KNOWN, *adapters.ADAPTERS, *NAMES}
    for number in range(1, 100):
        name = word if number == 1 else f"{word}-{number}"
        if name not in taken and core.crew.is_free(name):
            return name
    raise refuse("bad_name", "Choose another name.", field="label")


def _command(args: dict, had: dict) -> dict:
    words = args.get("command")
    if not isinstance(words, list) or not 0 < len(words) <= 60 or any(not isinstance(w, str) or not w or re.search(r"[\x00\r\n]", w) or len(w) > 2000 for w in words):
        raise refuse("invalid", "Give the command that starts the agent.", field="command")
    return {"command": words, "env": _env(args, had if words == had.get("command") else {})}


def _env(args: dict, had: dict) -> dict:
    """The variables that the person gives it. A value that is left empty stays as it was, for exactly the same command only."""
    env = {key: value or (had.get("env") or {}).get(key, "") for key, value in _pairs(args.get("env"), "env", r"[A-Za-z_][A-Za-z0-9_]{0,80}").items()}
    if not all(env.values()):
        raise refuse("invalid", f"Give the value of {next(k for k, v in env.items() if not v)}.", field="env")
    return env


def _address(args: dict, had: dict) -> dict:
    try:
        url = checked(args.get("url"))
    except Trouble as error:
        raise refuse("invalid", str(error), field="url") from None
    header, secret = str(args.get("header") or "").strip(), str(args.get("secret") or "")
    if header and not re.fullmatch(r"[A-Za-z0-9-]{1,80}", header) or header.lower() in ("host", "content-length", "content-type", "transfer-encoding", "connection"):
        raise refuse("invalid", "This is not the name of a header for a key. LangSmith’s is X-Api-Key.", field="header")
    if re.search(r"[^\x20-\x7e]", secret) or len(secret) > 8000:
        raise refuse("invalid", "The key has a character that cannot be there.", field="secret")
    if secret and not header:
        raise refuse("invalid", "Give the name of the header that the key goes into, such as X-Api-Key or Authorization.", field="header")
    if header and not secret:              # a key belongs to one place and one header
        before = urlsplit(str(had.get("url")))
        if (before.scheme, before.netloc, had.get("header")) != (*urlsplit(url)[:2], header):
            raise refuse("invalid", "Write the key again: it belongs to the address and the header it was given for." if had.get("secret") else "Give the key.", field="secret")
        secret = had["secret"]
    return {"url": url, "header": header or None, "secret": secret or None}


@route("GET", "/api/agents", "web", here=True)
def _list(call):
    saved = config.saved_agents()
    return {"known": [_known(name, saved) for name in KNOWN], "own": [_own(n, e) for n, e in saved.items() if e.get("kind") in ("command", "url") and n in adapters.ADAPTERS]}


@route("POST", "/api/agents", "web", here=True)
def _save(call):
    args, saved = call.args, config.saved_agents()
    if len(saved) >= MOST and not args.get("was"):
        raise refuse("invalid", f"There can be {MOST} agents at most.")
    if args.get("id"):
        name = str(args["id"])
        if name not in KNOWN:
            raise refuse("not_found", f"OpenTeam knows no agent {name!r}.", 404)
        if name not in saved and not call.core.crew.is_free(name):
            raise refuse("bad_name", f"A member or group is called {name}, and {KNOWN[name].label} needs that name. Rename it first.", 409)
        env = _env(args, saved.get(name) or {}) if "env" in args else (saved.get(name) or {}).get("env")
        _write(saved := {**saved, name: {"kind": "known", **({"env": env} if env else {})}})
        return shown(name, saved)
    was, kind = args.get("was"), args.get("kind")
    had = saved.get(was) if was else {}
    if kind not in ("command", "url"):
        raise refuse("invalid", "An agent has a command or an address.", allowed=("command", "url"))
    if had is None or was and had.get("kind") != kind:
        raise refuse("not_found", f"There is no such agent {was!r} of yours.", 404)
    label = _label(args, was, saved)
    entry = {"kind": kind, "label": label, **(_command if kind == "command" else _address)(args, had)}
    name = was or _id(call.core, label, saved)
    if {k: v for k, v in entry.items() if k != "label"} != {k: v for k, v in had.items() if k != "label"}:
        forget(name)                       # what was seen of it was of another program
    _write(saved := {**saved, name: entry})
    return shown(name, saved)


@route("POST", r"/api/agents/([a-z0-9-]+)/(check|delete)", "web", here=True)
def _act(call, name, what):
    saved = config.saved_agents()
    if name not in saved or name not in adapters.ADAPTERS:
        raise refuse("not_found", f"{KNOWN[name].label if name in KNOWN else name} is not one of your agents. Add it first.", 404)
    adapter = adapters.ADAPTERS[name]
    if what == "check":
        found = adapter.look()
        if found["ok"]:
            adapters.keep_models(name, found["models"])
        return {"ok": found["ok"], "reason": found["reason"], "label": adapter.label, "can": found["can"],
                "models": [{k: m[k] for k in ("id", "name", "efforts")} for m in found["models"]],
                "sign_in": f"To sign in, {adapter.login_help(None)}." if found["signed_in"] is False else None}
    users = [m["name"] for m in call.core.members() if m["harness"] == name]
    if users:
        raise refuse("in_use", f"{', '.join(users)} work{'s' if len(users) == 1 else ''} with {adapter.label}. Give {'this member' if len(users) == 1 else 'these members'} another agent first.", 409)
    vault.drop_in(saved.pop(name))
    _write(saved)
    forget(name)
    call.core.crew.agent_gone(name)
    return {"deleted": name}
