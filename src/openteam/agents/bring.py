"""Tool servers that are written down elsewhere already: in the other programs of this computer, or in what the person pasted.

Nothing is read before the person asks for it, nothing in the other programs is changed, and no value of a key goes to the page: it
names the source again when it keeps one, and the keys are taken from there.
"""
from __future__ import annotations

from ..system.callers import Refused
from ..system.routes import route
from . import adapters, foreign, signin, tools


def _folder(call, project) -> str | None:
    return str(call.core._folder(call.p, None, project)[0]) if project else None


def _seen(name: str, raw: dict, taken: set, here: dict[tuple, str]) -> dict:
    """One of them for the page."""
    found = {"name": name, "keys": [], "needs": [], "problem": None, "veiled": False, "url": None, "command": None, "here": None, "client": None}
    try:
        read = foreign.entry(raw)
        entry = tools.checked("x", read["entry"])
    except (foreign.Unread, Refused) as error:
        return {**found, "as": foreign.name_of(name, taken), "problem": getattr(error, "message", None) or str(error)}
    text, veiled = foreign.veiled(entry)
    return {**found, "as": foreign.name_of(name, taken), "url" if "url" in entry else "command": text, "veiled": veiled, "needs": read["needs"], "problem": read["problem"],
            "keys": list(entry.get("headers") or entry.get("env") or {}), "client": (entry.get("client") or {}).get("id"), "here": here.get(tools.place(entry))}


def _ours() -> tuple[set, dict]:
    known = tools.known()
    return set(known), {tools.place(entry): name for name, entry in known.items()}


@route("GET", "/api/tools/elsewhere", "web", here=True)
def _elsewhere(call):
    """What the coding agents on this computer have, each with where it stands."""
    folder, out, seen, (taken, here) = _folder(call, call.args.get("project")), [], {}, _ours()
    for name, adapter in adapters.ADAPTERS.items():
        try:
            found, problem = adapter.servers(folder), None
        except foreign.Unread as error:
            found, problem = [], str(error)
        if problem:
            out.append({"from": name, "label": adapter.label, "problem": problem})
        for server in (s for s in found if s["name"] not in tools.OURS):
            row = {**_seen(server["name"], server["raw"], taken, here), "from": name, "label": adapter.label, "of": server["of"], "off": server["off"], "also": []}
            twin = seen.get(row["url"] or row["command"]) if not row["problem"] else None
            if twin:         # the same in two programs is one; the one with its keys counts
                if row["keys"] and not twin["keys"]:
                    row = {**row, "as": twin["as"], "also": [*twin["also"], twin["label"]]}
                    twin.clear()
                    twin.update(row)
                elif adapter.label not in (twin["label"], *twin["also"]):
                    twin["also"].append(adapter.label)
                continue
            taken.add(row["as"])
            seen[row["url"] or row["command"] or row["as"]] = row
            out.append(row)
    return out


def _raw(call, source: dict) -> dict:
    if source.get("pasted"):
        found = foreign.pasted(source["pasted"])
    else:
        adapter = adapters.ADAPTERS.get(source.get("from"))
        found = {s["name"]: s["raw"] for s in (adapter.servers(_folder(call, source.get("project"))) if adapter else []) if s["of"] == source.get("of")}
    if source.get("name") not in found:
        raise foreign.Unread("It is no longer there. Look again.")
    return found[source["name"]]


@route("POST", "/api/tools/read", "web", here=True)
def _read(call):
    """What stands in a pasted text. Nothing in it is run."""
    taken, here = _ours()
    try:
        return [_seen(name, raw, taken, here) for name, raw in foreign.pasted(call.args.get("text")).items()]
    except foreign.Unread as error:
        raise Refused("not_read", str(error)) from None


@route("POST", "/api/tools/bring", "web", here=True)
def _bring(call):
    """Try one and keep it as ours. What the page sends beside `source` was changed in the form."""
    try:
        lent = foreign.entry(_raw(call, call.args.get("source") or {}))
    except foreign.Unread as error:
        raise Refused("not_read", str(error)) from None
    return tools.save(call.args, lent["entry"])


@route("GET", "/api/tools/return-address", "web", here=True)
def _back(call):
    return {"url": signin.back(str(call.args.get("url") or ""))}
