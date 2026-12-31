"""What happens to a text that the person saves by hand: a formatter of the project, a final newline, one kind of line ending.

The person sets it for a project, on this computer (`/api/projects/NAME/format`). The formatter is a command without a shell, such as
`prettier --stdin-filepath {file}`: the text goes in on its standard input and the formatted text comes out of its standard output. It runs
with the person's own rights and no sandbox, as a check does, and only when the person saves. When it fails, the text is saved as it was
written and the page says why.
"""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess

from ..agents import adapters
from ..system.callers import refuse
from ..system.processes import end_group
from ..system.redact import redact
from ..system.routes import route

LIMIT_S = 15
MOST = 5_000_000                # bytes of what it may print
ENDS = ("keep", "lf", "crlf")
NONE = {"command": "", "newline": False, "ends": "keep"}


def _key(core, room: dict) -> str:
    return core._project(room) or room["cwd"]


def settings(core, key: str) -> dict:
    found = core._setting("formats", {}).get(key)
    return {**NONE, **{k: v for k, v in (found if isinstance(found, dict) else {}).items() if k in NONE}}


def save(core, project: str, command, newline, ends) -> dict:
    command = str(command or "").strip()
    if len(command) > 500 or "\0" in command or "\n" in command:
        raise refuse("invalid", "A command may have up to 500 characters, in one line.")
    if command:
        try:
            shlex.split(command)
        except ValueError:
            raise refuse("invalid", "The command has a quote that is not closed.") from None
    if ends not in ENDS:
        raise refuse("invalid", "`ends` is keep, lf or crlf.")
    now = {"command": command, "newline": newline is True, "ends": ends}
    with core.db.tx():
        every = core._setting("formats", {})
        if now == NONE:
            every.pop(project, None)
        else:
            every[project] = now
        core._set("formats", every)
    return now


def ends(setting: dict, text: str) -> str:
    """One kind of line ending in the whole text, where the project says so."""
    if setting["ends"] == "keep":
        return text
    flat = text.replace("\r\n", "\n").replace("\r", "\n")
    return flat.replace("\n", "\r\n") if setting["ends"] == "crlf" else flat


def run(core, room: dict, name: str, text: str) -> tuple[str, dict]:
    """The text as the project wants it, and what happened: {format: 'done' | 'failed' | None, program, why}."""
    setting, report = settings(core, _key(core, room)), {"format": None}
    if setting["command"]:
        try:
            argv = [name if part == "{file}" else part.replace("{file}", name) for part in shlex.split(setting["command"])]
        except ValueError:
            argv = []
        report = {"format": "failed", "program": os.path.basename(argv[0]) if argv else ""}
        env = adapters.clean_env()
        program = _find(argv[0] if argv else "", room["cwd"], env)
        if not program:
            report["why"] = f"The program {report['program'] or '(none)'} was not found."
        else:
            made, why = _call([program, *argv[1:]], room["cwd"], env, text)
            if made is None:
                report["why"] = why
            else:
                text, report = made, {**report, "format": "done"}
    if setting["newline"] and text and not text.endswith(("\n", "\r")):
        text += "\r\n" if "\r\n" in text else "\n"
    return ends(setting, text), report


def _find(head: str, cwd: str, env: dict) -> str | None:
    if not head:
        return None
    if "/" in head:
        return shutil.which(head if os.path.isabs(head) else os.path.join(cwd, head))
    return shutil.which(head, path=env.get("PATH"))


def _call(argv: list[str], cwd: str, env: dict, text: str) -> tuple[str | None, str]:
    try:
        proc = subprocess.Popen(argv, cwd=cwd, env={**env, "OPENTEAM_CHILD": "openteam"}, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, start_new_session=True)
    except OSError as error:
        return None, f"It could not be started: {error.strerror or error}."
    try:
        out, err = proc.communicate(text.encode(), timeout=LIMIT_S)
    except subprocess.TimeoutExpired:
        end_group(proc)
        proc.communicate()
        return None, f"It took longer than {LIMIT_S} seconds."
    if proc.returncode or len(out) > MOST or (text.strip() and not out.strip()):
        said = redact(err.decode("utf-8", "replace")).strip().splitlines()
        return None, (said[0][:200] if said else "It stopped with an error and said nothing.")
    return out.decode("utf-8", "replace"), ""


@route("GET", "/api/projects/([^/]+)/format", "owner", "web")
def _get(call, name):
    call.core._folder(call.p, None, name)
    return settings(call.core, name)


@route("POST", "/api/projects/([^/]+)/format", "web", here=True)
def _save(call, name):
    call.core._folder(call.p, None, name)
    return save(call.core, name, call.args.get("command"), call.args.get("newline"), call.args.get("ends"))
