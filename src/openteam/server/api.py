"""The routes of /api for conversations, work, members and a chat app's posts. Who may call each is what the core allows."""
from __future__ import annotations

from ..system.callers import Refused
from ..system.config import CHATS
from ..system.routes import route

# Every caller: for a route whose operation looks at what was given before it asks who calls. The core decides.
ANY = ("owner", "lead", "seat", "web", *CHATS)


@route("GET", "/api/rooms", *ANY)
def _rooms(call):
    try:
        limit = int(call.args["limit"]) if "limit" in call.args else 50
    except ValueError:
        raise Refused("invalid", "limit must be a whole number.") from None
    return call.core.rooms(call.p, limit, call.args.get("archived") == "1")


@route("GET", "/api/models", "owner", "lead", "web", *CHATS)
def _models(call):
    return call.core.models(call.p, call.args.get("harness"))


@route("GET", "/api/thread", "owner", "web", *CHATS)
def _thread(call):
    return call.core.thread(call.p, call.args.get("origin_ref", ""))


@route("GET", "/api/deliveries", "owner", *CHATS)
def _deliveries(call):
    return call.core.deliveries(call.p)


@route("GET", "/api/rooms/([^/]+)", "owner", "web", *CHATS)
def _room(call, ident):
    return call.core.room(call.p, ident)


@route("GET", "/api/conversations/([^/]+)", "owner", "web")
def _conversation(call, ident):
    return call.core.conversation(call.p, ident)


@route("POST", "/api/tasks", "owner", "web", *CHATS)
def _start(call):
    body = call.args
    return call.core.start_task(call.p, text=body.get("text"), project=body.get("project"), request_id=body.get("request_id"))


@route("POST", "/api/thread", *ANY)
def _say_in_thread(call):
    p, body = call.p, call.args
    before = call.core.db.value("SELECT max(seq) FROM messages") or 0
    done = call.core.say_in_thread(p, origin_ref=body.get("origin_ref"), room=body.get("room"), text=body.get("text"), to=body.get("to"),
                                   project=body.get("project"), request_id=body.get("request_id"), place=body.get("place"),
                                   lead=body.get("lead"), now=body.get("now") is True, web=body.get("web"),
                                   way=body.get("way"), earlier=body.get("earlier") if p.scope in CHATS else None,
                                   files=body.get("files"), access=body.get("access"))
    if body.get("repairs"):            # the findings that this message asks to repair
        call.core.reviews.passed_on(body["repairs"], done["room"], before)
    return done


@route("POST", "/api/members", "owner", "web")
def _save_member(call):
    keys = ("name", "harness", "model", "effort", "role", "account", "skills", "tools", "sub", "web", "was")
    return call.core.save_member(call.p, **{k: call.args.get(k) for k in keys})


@route("POST", "/api/crew", "owner", "web")
def _set_crew(call):
    return call.core.set_crew(call.p, **{k: call.args[k] for k in ("lead", "off") if k in call.args})


@route("POST", "/api/members/([^/]+)/delete", "owner", "web")
def _remove_member(call, name):
    return call.core.remove_member(call.p, name)


@route("POST", "/api/conversations/([^/]+)/access", "owner", "web")
def _set_access(call, ident):
    return call.core.set_access(call.p, ident, call.args.get("access"))


@route("POST", "/api/conversations/([^/]+)/web", "owner", "web")
def _set_web(call, ident):
    return call.core.set_web(call.p, ident, call.args.get("on"))


@route("POST", "/api/rooms/([^/]+)/model", "owner", "web")
def _set_model(call, ident):
    return call.core.conversations.set_model(call.p, ident, call.args.get("seat"), call.args.get("model"), call.args.get("effort"))


@route("POST", "/api/conversations/([^/]+)/rename", "owner", "web")
def _rename(call, ident):
    return call.core.rename(call.p, ident, call.args.get("name"))


@route("POST", "/api/conversations/([^/]+)/delete", "owner", "web")
def _forget(call, ident):
    return call.core.forget(call.p, ident)


@route("POST", "/api/rooms/([^/]+)/say", "owner", "lead", "web", *CHATS)
def _say(call, ident):
    body = call.args
    return call.core.say(call.p, ident, text=body.get("text"), to=body.get("to") or None, request_id=body.get("request_id"),
                         now=body.get("now") is True, files=body.get("files"), access=body.get("access"))


@route("POST", "/api/rooms/([^/]+)/cancel", "owner", "lead", "web", *CHATS)
def _cancel(call, ident):
    return call.core.cancel(call.p, ident, call.args.get("request_id"), call.args.get("run"), call.args.get("seat"))


@route("POST", r"/api/deliveries/(\d+)", "owner", *CHATS)
def _settle(call, ident):
    body = call.args
    return call.core.settle(call.p, int(ident), body.get("state"), body.get("remote_id"), body.get("error"))
