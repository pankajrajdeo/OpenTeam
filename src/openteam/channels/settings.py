"""Settings > Phone and chat apps: connect Slack, Microsoft Teams and Telegram from the page, on the computer itself only.

It saves what each chat app's own `setup` saves and starts or stops its process. A token comes in once, is checked with
the app's service and written for this user only (mode 0600); it is never sent back and never logged.
"""
from __future__ import annotations

import importlib
import importlib.util
import subprocess
import sys
import threading
from pathlib import Path

from ..agents import adapters
from ..system import config, install
from ..system.callers import Refused
from ..system.routes import route
from . import calls
from .saved import new_code

APPS = "(slack|teams|telegram)"
# What `setup` saved, forgotten by Disconnect.
FORGET = {"slack": ("bot_token", "app_token", "team", "bot_user", "bot", "workspace", "scopes"),
          "teams": ("client_id", "tenant_id", "client_secret", "places", "in_teams", "people", "desk_at"),
          "telegram": ("token", "bot_id", "bot")}
CONFIGURED = {"slack": "bot_token", "teams": "client_secret", "telegram": "token"}
INSTALLS: dict[str, dict] = {}


def app(name):
    return importlib.import_module(f".{name}", __package__)


def refuse(message, code="invalid", status=400):
    return Refused(code, message, status)


def has_sdk(name) -> bool:
    if name not in install.SDKS:
        return True
    try:
        return importlib.util.find_spec(install.SDKS[name][0]) is not None
    except ImportError:
        return False


def installed() -> bool:
    """Whether this is the installed OpenTeam, which has its own jobs. A trial run must not touch those."""
    return install.script().exists() and Path(sys.prefix).resolve() == install.venv().resolve()


def start(name):
    if not installed():
        return app(name).on()
    try:
        install.chat_on(name)
    except (install.InstallError, OSError, subprocess.SubprocessError) as error:
        raise refuse(f"{config.app_name(name)} is saved, but its process could not be started: {error} "
                     "Run `openteam doctor` on this computer.", "not_started", 500) from None


def stop(name):
    if not installed():
        return app(name).off()
    try:
        install.chat_off(name)
    except (install.InstallError, OSError, subprocess.SubprocessError):
        app(name).off()       # the process stops by itself when it is off


def overview(core) -> dict:
    decide, out = core._setting("decide_from", []), {}
    for name in config.CHATS:
        module = app(name)
        saved, status = module._load(), module.link_status()
        who = {"slack": " in ".join(filter(None, [saved.get("bot"), saved.get("workspace")])),
               "telegram": f"@{saved['bot']}" if saved.get("bot") else "", "teams": ""}[name]
        out[name] = {**status, "problem": status.get("problem"), "who": who, "decide": name in decide, "tell": core.posts.told_to() == name,
                     "install": INSTALLS.get(name), "sdk": has_sdk(name), "starts": installed()}
    scopes = app("slack")._load().get("scopes")
    out["slack"]["outdated"] = bool(scopes) and "files:write" not in scopes
    slack = app("slack")
    out["slack"].update(manifest_link=slack.manifest_link(), manifest=slack.MANIFEST)
    return out


@route("GET", "/api/channels", "web", here=True)
def _overview(call):
    return overview(call.core)


@route("POST", f"/api/channels/{APPS}/connect", "web", here=True)
def _connect(call, name):
    if not has_sdk(name):
        raise refuse(f"{config.app_name(name)} needs one more package first. Press Install {config.app_name(name)} support.")
    keys = {"slack": ("app_token", "bot_token"), "teams": ("client_id", "tenant_id", "client_secret"), "telegram": ("token",)}[name]
    given = [str(call.args.get(key) or "").strip() for key in keys]
    module = app(name)
    try:
        done = module.connect(*given)
    except calls.Refused as error:
        raise refuse(_hidden(str(error), given), "not_accepted") from None
    except Exception as error:       # its text may quote what was sent
        raise refuse(f"That could not be checked ({type(error).__name__}). Look at your network and try again.", "not_accepted") from None
    if not module._load().get("link"):
        call.core.set_decide_from(call.p, name, False)       # another person or bot: deciding is off until switched on
        call.core.posts.set_tell(call.p, name, False)
    start(name)
    return {"code": done["code"], "url": done.get("url"), "apps": overview(call.core)}


def _hidden(text, secrets):
    for value in secrets:
        if len(value) > 7:
            text = text.replace(value, "(hidden)")
    return text


@route("POST", f"/api/channels/{APPS}/code", "web", here=True)
def _code(call, name):
    module = app(name)
    saved = module._load()
    if not saved.get(CONFIGURED[name]):
        raise refuse(f"Connect {config.app_name(name)} first.")
    code, waiting = new_code()
    module._save(code=waiting)
    start(name)
    url = f"https://t.me/{saved['bot']}?start={code}" if name == "telegram" else None
    return {"code": code, "url": url, "apps": overview(call.core)}


@route("POST", f"/api/channels/{APPS}/start", "web", here=True)
def _start(call, name):
    if not app(name)._load().get(CONFIGURED[name]):
        raise refuse(f"Connect {config.app_name(name)} first.")
    start(name)
    return overview(call.core)


@route("POST", f"/api/channels/{APPS}/disconnect", "web", here=True)
def _disconnect(call, name):
    stop(name)
    app(name)._save(**{key: None for key in FORGET[name]}, on=False, link=None, code=None, problem=None, channels={}, access={},
                    progress={}, cards={}, posting=None)
    call.core.set_decide_from(call.p, name, False)
    call.core.posts.set_tell(call.p, name, False)
    return overview(call.core)


@route("POST", f"/api/channels/{APPS}/decide", "web", here=True)
def _decide(call, name):
    call.core.set_decide_from(call.p, name, call.args.get("on"))
    return overview(call.core)


@route("POST", f"/api/channels/{APPS}/tell", "web", here=True)
def _tell(call, name):
    call.core.posts.set_tell(call.p, name, call.args.get("on"))
    return overview(call.core)


# ---- the SDK of a chat app, installed only after a click ---------------------------------------

def _pip(package):
    python = install.venv_python() if Path(sys.prefix).resolve() == install.venv().resolve() else Path(sys.executable)
    return [str(python), "-m", "pip", "install", "--disable-pip-version-check", "--progress-bar", "off", package]


def _install(name, state):
    try:
        process = subprocess.Popen(_pip(install.SDKS[name][1]), env=adapters.clean_env(), stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, errors="replace")
        killer = threading.Timer(600, process.kill)
        killer.start()
        last = []
        for line in process.stdout:
            if line.strip():
                state["line"] = line.strip()[:200]
                last = [*last, state["line"]][-3:]
        process.wait()
        killer.cancel()
        importlib.invalidate_caches()
        if process.returncode or not has_sdk(name):
            state.update(state="failed", error=" ".join(last)[:400] or "pip did not finish.")
        else:
            state["state"] = "done"
    except OSError as error:
        state.update(state="failed", error=str(error)[:400])


@route("POST", f"/api/channels/{APPS}/install", "web", here=True)
def _add_sdk(call, name):
    if name not in install.SDKS:
        raise refuse(f"{config.app_name(name)} needs nothing more.")
    if sys.prefix == sys.base_prefix:
        raise refuse(f"OpenTeam does not run in its own Python folder here. On this computer run: pip install '{install.SDKS[name][1]}'")
    if not has_sdk(name) and (INSTALLS.get(name) or {}).get("state") != "running":
        state = INSTALLS[name] = {"state": "running", "line": "Starting.", "error": None}
        threading.Thread(target=_install, args=(name, state), daemon=True).start()
    return overview(call.core)


# ---- the Slack channels the bot is in ----------------------------------------------------------

def _channels(core) -> dict:
    slack = app("slack")
    saved = slack._load()
    if not saved.get("bot_token"):
        raise refuse("Connect Slack first.")
    found, problem = {}, None
    try:
        cursor = None
        for _ in range(5):
            reply = slack.client(saved["bot_token"]).users_conversations(types="private_channel", exclude_archived=True, limit=200,
                                                                         **({"cursor": cursor} if cursor else {}))
            found.update({c["id"]: c.get("name") or c["id"] for c in reply["channels"]})
            cursor = (reply.get("response_metadata") or {}).get("next_cursor")
            if not cursor:
                break
    except SystemExit as error:
        problem = str(error)
    except Exception as error:
        problem = ("Slack does not accept the sign-in any more. Disconnect it and connect it again." if slack._reason(error) in slack.BROKEN
                   else f"Slack did not list the channels ({slack._reason(error)[:100]}). Try again in a minute.")
    chosen, access = saved.get("channels", {}), saved.get("access", {})
    return {"problem": problem, "projects": list(config.load()["projects"]),
            "channels": [{"id": ident, "name": found.get(ident, ident), "gone": not problem and ident not in found,
                          "project": chosen.get(ident), "access": access.get(ident, "read")}
                         for ident in sorted({*found, *chosen}, key=lambda i: found.get(i, i))]}


@route("GET", "/api/channels/slack/channels", "web", here=True)
def _list(call):
    return _channels(call.core)


@route("POST", r"/api/channels/slack/channels/([CG][A-Z0-9]{1,20})", "web", here=True)
def _set_channel(call, ident):
    slack = app("slack")
    saved = slack._load()
    if not saved.get("bot_token"):
        raise refuse("Connect Slack first.")
    project, access = call.args.get("project") or None, call.args.get("access") or "read"
    if project and project not in config.load()["projects"]:
        raise refuse("There is no such project. Add it first.", "unknown_project", 404)
    if access not in ("read", "ask"):
        raise refuse("A channel is read only or asks first.")
    if access == "ask" and "slack" not in call.core._setting("decide_from", []):
        raise refuse("Switch on Say yes from Slack first. Without it nobody could allow a step there.")
    channels = {k: v for k, v in saved.get("channels", {}).items() if k != ident}
    choices = {k: v for k, v in saved.get("access", {}).items() if k != ident}
    if project:
        channels[ident] = project
        if access == "ask":
            choices[ident] = access
    slack._save(channels=channels, access=choices)
    return {"id": ident, "project": project, "access": choices.get(ident, "read")}
