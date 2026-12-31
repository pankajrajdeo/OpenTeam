"""Keys and tokens that the person gave OpenTeam: where they are kept, and the references that stand for one that is kept elsewhere.

A saved value goes to the macOS Keychain, or on Linux to the Secret Service (GNOME Keyring, KWallet), and the file that held it keeps only a
pointer, `openteam-key://NAME`. Where there is neither, it stays in the file, which only the user can read, and the page says so. A person
can also write a reference in place of a key: `op://vault/item/field` (1Password) or `aws-sm://SECRET_ID?region=…&field=…` (AWS Secrets
Manager). It is read when a program starts, and is never stored here. A value never goes into an argument of a command.
"""
from __future__ import annotations

import base64
import functools
import hashlib
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import shellenv
from .redact import redact
from .routes import route

log = logging.getLogger("openteam")

POINTER = "openteam-key://"
NAME = re.compile(r"[\w.:@-]{1,120}")
OP = re.compile(r"op://[\w .@:+-]{1,80}(/[\w .@:+-]{1,80}){2,3}(\?[\w=&-]{1,60})?")
AWS = re.compile(r"aws-sm://([\w/+=.@:-]{1,512})(\?region=([a-z0-9-]{1,30}))?((?:&|\?)field=([\w.-]{1,100}))?")
FAST_S, OP_S, AWS_S = 3, 45, 20
KEPT_S = 60

_kept: dict[str, tuple[float, str]] = {}


class Trouble(Exception):
    """A key could not be read or saved. The message is for the person and never holds the value."""


# ---- where keys are kept -------------------------------------------------------------------------------------------------------

def _tool(name: str, own: str) -> str | None:
    return os.environ.get(own) or shutil.which(name, path=shellenv.merged(os.environ).get("PATH"))


def how() -> str:
    """"keychain", "secret-service" or "file"."""
    return "file" if os.environ.get("OPENTEAM_KEYS") == "file" else _where()


@functools.cache
def _where() -> str:
    if sys.platform == "darwin":
        return "keychain" if _tool("security", "OPENTEAM_SECURITY_BIN") else "file"
    tool = _tool("secret-tool", "OPENTEAM_SECRET_TOOL")
    if not tool:
        return "file"
    try:       # a missing item says nothing; a computer without a keyring says why
        said = subprocess.run([tool, "lookup", "service", _service(), "account", "probe"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=FAST_S)
    except (OSError, subprocess.SubprocessError):
        return "file"
    return "file" if said.stderr.strip() else "secret-service"


def gap() -> str | None:
    """Why keys are not safer than a file here, and what would make them so; None when they are."""
    if how() != "file":
        return None
    if sys.platform == "darwin":
        return "The keychain of this Mac could not be used, so keys stay in a file that only you can read."
    return ("Keys stay in a file that only you can read. This computer has no keyring that OpenTeam can reach: "
            "install `libsecret-tools` and sign in to a desktop with GNOME Keyring or KWallet, and new keys are kept there.")


def _service() -> str:
    """One name for all items of this OpenTeam. A copy with a home of its own has a name of its own, so that a trial never meets the real keys."""
    home = os.environ.get("OPENTEAM_HOME")
    return "OpenTeam" if not home else f"OpenTeam {hashlib.sha256(str(Path(home).expanduser()).encode()).hexdigest()[:8]}"


def _put(name: str, value: str) -> None:
    if how() == "keychain":
        coded = "v1:" + base64.b64encode(value.encode()).decode()       # nothing in it needs quoting, and a line break cannot end the command
        # `security -i` reads its commands from input: the value is in no argument of a command, where `ps` shows it
        done = subprocess.run([_tool("security", "OPENTEAM_SECURITY_BIN"), "-i"], input=f"add-generic-password -U -s '{_service()}' -a '{name}' -l 'OpenTeam' -w {coded}\n",
                              capture_output=True, text=True, timeout=FAST_S)
        if done.returncode or done.stderr.strip():
            raise Trouble("The keychain did not take the key.")
    else:
        done = subprocess.run([_tool("secret-tool", "OPENTEAM_SECRET_TOOL"), "store", "--label=OpenTeam", "service", _service(), "account", name],
                              input=value, capture_output=True, text=True, timeout=FAST_S)
        if done.returncode:
            raise Trouble("The keyring did not take the key.")


def _get(name: str) -> str | None:
    if how() == "keychain":
        done = subprocess.run([_tool("security", "OPENTEAM_SECURITY_BIN"), "find-generic-password", "-s", _service(), "-a", name, "-w"], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=FAST_S)
        text = done.stdout.strip()
        return base64.b64decode(text[3:]).decode() if not done.returncode and text.startswith("v1:") else None
    done = subprocess.run([_tool("secret-tool", "OPENTEAM_SECRET_TOOL"), "lookup", "service", _service(), "account", name], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=FAST_S)
    return done.stdout if not done.returncode and done.stdout else None


def _drop(name: str) -> None:
    argv = ([_tool("security", "OPENTEAM_SECURITY_BIN"), "delete-generic-password", "-s", _service(), "-a", name] if how() == "keychain"
            else [_tool("secret-tool", "OPENTEAM_SECRET_TOOL"), "clear", "service", _service(), "account", name])
    subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, timeout=FAST_S)


# ---- what files hold ---------------------------------------------------------------------------------------------------------------

def is_pointer(text) -> bool:
    return isinstance(text, str) and text.startswith(POINTER) and bool(NAME.fullmatch(text[len(POINTER):]))


def _split(text: str) -> tuple[str, str]:
    """A header may say how it is meant before the key: "Bearer op://…". That part stays as it is."""
    found = re.fullmatch(r"((?:Bearer|Basic|Token) )?(.*)", text, re.S)
    return found[1] or "", found[2]


def is_reference(text) -> bool:
    if not isinstance(text, str):
        return False
    rest = _split(text)[1]
    return bool(OP.fullmatch(rest) or AWS.fullmatch(rest))


def protect(name: str, value):
    """What a file should hold in place of `value`: a pointer, once the value is in the keychain. The value itself where nothing safer is
    possible. A reference, a pointer or an empty value stays as it is. A key that was not saved is never lost."""
    if not isinstance(value, str) or not value or is_pointer(value) or is_reference(value) or how() == "file" or not NAME.fullmatch(name):
        return value
    try:
        _put(name, value)
    except (OSError, subprocess.SubprocessError, Trouble) as error:
        log.warning("a key could not be put into the keychain, so it stays in its file: %s", type(error).__name__)
        return value
    return POINTER + name


def protect_in(owner: str, found: dict) -> dict:
    """The same for the values of a dict, each under its own name."""
    return {key: protect(f"{owner}.{key}", value) for key, value in found.items()}


def live(text, strict: bool = False):
    """The value that a pointer or a reference stands for; anything else as it is. Where it cannot be read, "" and a line in the log, or with
    `strict` an exception that says why."""
    if not (is_pointer(text) or is_reference(text)):
        return text
    try:
        return _read(text)
    except Trouble as error:
        if strict:
            raise
        log.warning("a key could not be read: %s", error)
        return ""


def live_in(found):
    """A dict or list with everything in it made live."""
    if isinstance(found, dict):
        return {key: live_in(value) for key, value in found.items()}
    if isinstance(found, list):
        return [live_in(value) for value in found]
    return live(found)


def drop_in(found) -> None:
    """Take the keys out of the keychain that a dict or list points to, when what holds them is removed."""
    if isinstance(found, dict):
        found = list(found.values())
    for one in found if isinstance(found, list) else [found]:
        if is_pointer(one):
            try:
                _drop(one[len(POINTER):])
            except (OSError, subprocess.SubprocessError):
                pass
        elif isinstance(one, (dict, list)):
            drop_in(one)


def _read(text: str) -> str:
    if is_pointer(text):
        try:
            value = _get(text[len(POINTER):])
        except (OSError, subprocess.SubprocessError, ValueError):
            value = None
        if value is None:
            raise Trouble("A key that was saved in the keychain is not there any more. Write it again.")
        return value
    before, text = _split(text)
    kept = _kept.get(text)
    if kept and time.monotonic() - kept[0] < KEPT_S:
        return before + kept[1]
    value = _op(text) if text.startswith("op://") else _aws(text)
    _kept[text] = (time.monotonic(), value)
    return before + value


def _ask(argv: list[str], wait: float, what: str) -> str:
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=wait, env=shellenv.merged(os.environ))
    except subprocess.TimeoutExpired:
        raise Trouble(f"{what} did not answer in {wait:.0f} seconds. Is it unlocked and signed in?") from None
    except OSError:
        raise Trouble(f"{what} could not be started.") from None
    if done.returncode:
        log.info("%s did not give a key: %s", what, redact(next((x.strip() for x in done.stderr.splitlines() if x.strip()), ""))[:200])
        raise Trouble(f"{what} did not give the key. Check the names in the reference and your sign-in to {what}, then try again.")
    return done.stdout.removesuffix("\n")


def _op(text: str) -> str:
    tool = _tool("op", "OPENTEAM_OP_BIN")
    if not tool:
        raise Trouble("The 1Password command line (op) was not found. Install it, then try again.")
    return _ask([tool, "read", "--no-newline", text], OP_S, "1Password")


def _aws(text: str) -> str:
    tool = _tool("aws", "OPENTEAM_AWS_BIN")
    if not tool:
        raise Trouble("The AWS command line (aws) was not found. Install it, then try again.")
    found = AWS.fullmatch(text)
    secret, region, field = found[1], found[3], found[5]
    got = _ask([tool, "secretsmanager", "get-secret-value", "--secret-id", secret, "--query", "SecretString", "--output", "text",
                *(["--region", region] if region else [])], AWS_S, "AWS Secrets Manager")
    if not field:
        return got
    import json
    try:
        return str(json.loads(got)[field])
    except (ValueError, KeyError, TypeError):
        raise Trouble(f"The secret has no field “{field}”.") from None


def check(text: str) -> dict:
    """Can this be read? {"ok", "how", "message"}; never the value."""
    text = _split(text)[1] if is_reference(text) else text
    if text.startswith("op://"):
        name = "1Password"
    elif text.startswith("aws-sm://"):
        name = "AWS Secrets Manager"
    else:
        return {"ok": False, "how": None, "message": "That is not a reference. Write one as op://vault/item/field or aws-sm://secret-id."}
    if not is_reference(text):
        return {"ok": False, "how": name, "message": "That reference does not have the shape that " + name + " uses."}
    _kept.pop(text, None)
    try:
        live(text, strict=True)
    except Trouble as error:
        return {"ok": False, "how": name, "message": str(error)}
    return {"ok": True, "how": name, "message": f"Found in {name}. The value is not shown."}


@route("POST", "/api/keys/check", "web", here=True)
def _check(call):
    """Can this reference be read? Says so, and never shows the value."""
    return check(str(call.args.get("reference") or "").strip())
