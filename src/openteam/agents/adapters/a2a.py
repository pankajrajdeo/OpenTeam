"""Agents on another computer, by their address: A2A, the protocol that LangSmith, LangGraph and others offer (agents/remote.py speaks it).

Such an agent sees the text of the request and nothing else: no folder, no tools of the room, no rules, no files. It changes nothing
here, because nothing of here is given to it. What is written to it leaves this computer, and its owner can keep it."""
from __future__ import annotations

import json
import os
import re
import ssl
import sys
from pathlib import Path
from urllib.parse import urlsplit

from ...system import config, keys
from .base import Adapter, Invalid, Parser

PASSED = ("PATH", "LANG", "LC_ALL", "HTTPS_PROXY", "https_proxy", "NO_PROXY", "no_proxy")
OPEN = "~"            # between the talk and the task in it that waits for an answer


class A2AParser(Parser):
    def session(self, value) -> None:
        """The talk stays the same; the task in it that waits for an answer changes from turn to turn."""
        had = (self.spec.session_id or "").split(OPEN)[0]
        if had and value.split(OPEN)[0] != had:
            self.status, self.abort, self.error = "session_lost", True, "it answered in another conversation than the one that was named"
            return
        self.session_id = value

    def event(self, event):
        told, end = event.get("session"), event.get("end")
        if isinstance(told, dict) and told.get("context"):
            name = str(told["context"]) + (f"{OPEN}{told['task']}" if told.get("task") else "")
            if re.fullmatch(A2A.session_ids, name):
                self.session(name)
        elif event.get("note"):
            self.say(event["note"])
        elif isinstance(end, dict):
            self.text, self.finished = str(end.get("text") or ""), True
            if end.get("status") != "done":
                self.status, self.error = end.get("status") or "failed", str(end.get("error") or "it did not say why")


class A2A(Adapter):
    icon = ":globe_with_meridians:"
    kind = "url"
    registers = False
    outside = True
    lists_files = False
    read_only_by = "tools removed"
    read_only = ("It is on another computer and gets only the text of your request and of this conversation. It can neither read nor change anything here. What is written to it "
                 "leaves this computer, and who runs it can keep it.")
    reads = "is on another computer and sees only the words written to it, no files and none of OpenTeam's tools"
    session_ids = r"[A-Za-z0-9][\w.:\-]{0,199}(~[A-Za-z0-9][\w.:\-]{0,199})?"
    marks = False
    unconfined = "It sees no folder at all."
    subs_note = "It is on another computer and tells nothing of what it starts, so they stay off."
    no_limits = "It does not tell its limits."
    parser = A2AParser

    def __init__(self, name: str, entry: dict):
        self.name = self.program = name
        self.label, self.entry = str(entry.get("label") or name), entry
        self.experimental = f"an agent at {urlsplit(str(entry.get('url'))).netloc} that OpenTeam knows only by its address"

    def binary(self):
        return sys.executable

    def present(self):
        return self.entry.get("url"), None, None

    def login_help(self, folder):
        return "give its key under Agents"

    def given(self) -> dict:
        """The file is not read in the child: only what is needed for this agent goes there."""
        return {"url": self.entry.get("url"), "header": self.entry.get("header"), "secret": keys.live(self.entry.get("secret")),
                "certs": config.load()["env"].get("SSL_CERT_FILE") or os.environ.get("SSL_CERT_FILE") or ssl.get_default_verify_paths().cafile}

    def env(self, spec):
        if spec.account and spec.account != "main":
            raise Invalid("unknown_account", f"{self.label} has no separate accounts")
        return {**{key: os.environ[key] for key in PASSED if os.environ.get(key)}, "OPENTEAM_CHILD": "openteam"}

    def build(self, spec, rundir):
        context, _, task = (spec.session_id or "").partition(OPEN)
        given = {**self.given(), "prompt": spec.prompt, "context": context or None, "task": task or None, "wait": spec.timeout_s}
        return [sys.executable, "-I", str(Path(__file__).parents[1] / "remote.py")], json.dumps(given).encode(), self.env(spec)

    def look(self) -> dict:
        """Read its card, and ask nothing."""
        from ..remote import Remote, Trouble
        found = {"ok": False, "reason": None, "models": [], "can": {"asks": False, "resumes": True, "images": False}, "signed_in": None}
        given = self.given()
        try:
            Remote(given["url"], given["header"], given["secret"], given["certs"]).card()
            return {**found, "ok": True}
        except Trouble as error:
            return {**found, "reason": str(error), "signed_in": False if error.status == "auth" else None}

