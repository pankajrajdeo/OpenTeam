"""The ways in: the page, the chat doors and the command line."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from ...system import config
from ...system.redact import redact
from ...system.routes import route
from .service import Desk, of
from .text import TEXT, refuse


def _desk(call) -> Desk:
    desk = of(call.core)
    if call.server is not None:
        desk.start(f"http://127.0.0.1:{call.server.server_port}/mcp")
    return desk


@route("GET", "/api/desk", "web", here=True)
def _overview(call):
    return _desk(call).overview()


@route("GET", "/api/desk/list", "owner", "web", here=True)
def _list(call):
    desk = _desk(call)
    return [{"name": a["name"], "app": a["app"], "channel": a["channel"], "on": a["on"],
             "waiting": desk.db.value("SELECT count(*) FROM desk_questions WHERE agent=? AND state='waiting' AND channel!=''", a["id"])}
            for a in desk.agents()]


@route("GET", "/api/desk/check/([^/]+)", "owner", "web", here=True)
def _check(call, name):
    desk = _desk(call)
    agent = desk.agent(name)
    problems = desk.problems(agent)
    left = [] if any("source" in p.lower() for p in problems) else desk.sync(agent)
    return {"name": agent["name"], "on": agent["on"], "problems": problems, "left_out": left[:20]}


@route("POST", "/api/desk/agents", "web", here=True)
def _add(call):
    return _desk(call).save(call.args)


@route("POST", r"/api/desk/agents/(\d+)", "web", here=True)
def _change(call, ident):
    return _desk(call).save(call.args, ident)


@route("POST", r"/api/desk/agents/(\d+)/delete", "web", here=True)
def _remove(call, ident):
    return _desk(call).remove(ident)


@route("POST", "/api/desk/agents/([^/]+)/on", "owner", "web", here=True)
def _switch(call, name):
    return _desk(call).switch(name, call.args.get("on") is True)


@route("POST", r"/api/desk/agents/(\d+)/try", "web", here=True)
def _try(call, ident):
    return _desk(call).trial(ident, call.args.get("question"))


@route("POST", r"/api/desk/questions/(\d+)", "web", here=True)
def _decide(call, ident):
    desk = _desk(call)
    word = call.args.get("do")
    if word not in ("send", "say", "fix", "drop", "forget", "wrong"):
        raise refuse("Choose send, say, fix, drop, forget or wrong.")
    with desk.lock, desk.db.tx():
        q = desk.question(int(ident))
        if not q["channel"]:
            raise refuse("A try is never posted.")
        note = desk.decide(desk.agent(q["agent"]), q, word, str(call.args.get("text") or ""), "You")
    return {"note": note}


@route("GET", r"/api/desk/agents/(\d+)/answers", "web", here=True)
def _learned(call, ident):
    desk = _desk(call)
    return desk.learned(desk.agent(ident))


@route("POST", r"/api/desk/answers/(\d+)", "web", here=True)
def _answer(call, ident):
    desk = _desk(call)
    text = redact(str(call.args.get("text") or "").strip())[:TEXT]
    if not text and call.args.get("delete") is not True:
        raise refuse("The answer is empty. Forget it instead.")
    desk.edit_answer(int(ident), "" if call.args.get("delete") is True else text)
    return {"ok": True}


@route("POST", r"/api/desk/gaps/(\d+)", "web", here=True)
def _gap(call, ident):
    _desk(call).settle_gap(int(ident), call.args.get("do"), call.args.get("with"))
    return {"ok": True}


# What a chat door asks. Its token says which app it is.

@route("GET", "/api/desk/door", *config.CHATS)
def _watched(call):
    return _desk(call).watched(call.p.scope)


@route("POST", "/api/desk/door/message", *config.CHATS)
def _heard(call):
    keys = ("channel", "msg", "thread", "user", "who", "text", "mentioned", "at", "title")
    return {"mine": _desk(call).heard(call.p.scope, **{k: call.args[k] for k in keys if call.args.get(k) is not None})}


@route("POST", "/api/desk/door/press", *config.CHATS)
def _press(call):
    return {"note": _desk(call).press(call.p.scope, channel=call.args.get("channel"), user=call.args.get("user"), data=call.args.get("data"))}


@route("GET", "/api/desk/door/outbox", *config.CHATS)
def _outbox(call):
    return _desk(call).outbox(call.p.scope)


@route("POST", r"/api/desk/door/outbox/(\d+)", *config.CHATS)
def _settle(call, ident):
    _desk(call).settle(call.p.scope, int(ident), call.args.get("state"), call.args.get("remote_id"))
    return {"ok": True}


# ---- the command line --------------------------------------------------------------------------------------------

def cli(args) -> int:
    """`openteam desk list|on|off|check NAME`, over the running daemon."""
    from ...__main__ import Failed, get, printable

    def post(path, body):
        token = os.environ.get("OPENTEAM_TOKEN") or (config.home() / "token").read_text().strip()
        ask = urllib.request.Request(config.url() + path, json.dumps(body).encode(),
                                     {"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(ask, timeout=60) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as error:
            raise Failed(json.loads(error.read())["error"]["message"]) from None
        except OSError:
            raise Failed("OpenTeam is not running; `openteam doctor` says why") from None

    if args.action == "list":
        found = get("/api/desk/list")
        for a in found:
            waiting = f", {a['waiting']} waiting for you" if a["waiting"] else ""
            print(printable(f"{a['name']}: {'on' if a['on'] else 'off'}, {a['app']} {a['channel'] or '(no channel)'}{waiting}"))
        if not found:
            print("No channel agent yet. Make one on the page, under Settings, Phone and chat apps, Channel agents.")
        return 0
    if not args.name:
        raise Failed(f"say which one: openteam desk {args.action} NAME")
    name = urllib.parse.quote(args.name, safe="")
    if args.action == "check":
        found = get(f"/api/desk/check/{name}")
        for text in [*found["problems"], *(f"Left out: {x}" for x in found["left_out"])]:
            print(printable(text))
        if not found["problems"]:
            print(f"{printable(found['name'])} is ready and {'on' if found['on'] else 'off'}.")
        return 1 if found["problems"] else 0
    done = post(f"/api/desk/agents/{name}/on", {"on": args.action == "on"})
    print(printable(f"{done['name']} is {'on' if done['on'] else 'off'}."))
    return 0
