"""Tool servers as other programs and web pages write them down: read here, never started.

`entry` turns one of them into an entry of tools.py. A value that stands there as the name of a variable, such as ${TRACKER_TOKEN}, is not
looked up: a project could name any variable of this computer that way. The person gives it instead.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import tomllib
from pathlib import Path

MOST = 60
KEYISH = re.compile(r"key|token|secret|passw|auth|credential|signature|^sig$|^pat$|^code$", re.I)
VARIABLE = re.compile(r"\$\{(?:env:)?([A-Za-z_][\w:.\-]*?)(?::-([^}]*))?\}|\$([A-Z_][A-Z0-9_]*)")


class Unread(Exception):
    """Told to the person as it is."""


def _filled(text: str) -> tuple[str, bool]:
    """The text with what is known put in, and whether something is missing."""
    missing = False

    def put(m):
        nonlocal missing
        name = m[1] or m[3]
        if name in ("HOME", "USER"):
            return os.environ.get(name) or m[0]
        if m[2] is not None:
            return m[2]
        missing = True
        return m[0]
    return VARIABLE.sub(put, str(text)), missing


def name_of(name, taken=()) -> str:
    """A name that OpenTeam takes, close to the one it had."""
    base = re.sub(r"[^a-z0-9_-]+", "-", str(name or "").lower()).strip("-_")
    base = re.sub(r"^[^a-z]+", "", base)[:24].rstrip("-_") or "tools"
    base = "tools" if base in ("room", "openteam") else base
    found, number = base, 1
    while found in taken:
        number += 1
        found = f"{base[:21]}-{number}"
    return found


def entry(raw: dict) -> dict:
    """{"entry", "needs": names of keys without a value, "problem": why it cannot be used, or None}."""
    if not isinstance(raw, dict):
        raise Unread("A tool server has a `url` or a `command`.")
    kind = str(raw.get("type") or raw.get("transport") or "").lower()
    oauth = raw.get("oauth") if isinstance(raw.get("oauth"), dict) else {}
    url = raw.get("url") or raw.get("httpUrl") or raw.get("serverUrl")
    needs, problem = [], None
    tables = [raw.get(k) or {} for k in ("headers", "http_headers", "env_http_headers", "env")]
    if not all(isinstance(t, dict) for t in tables):
        raise Unread("The keys must be names with values.")

    def pairs(*given):
        out = {}
        for table in given:
            for key, value in table.items():
                text, missing = _filled(value)
                out[str(key)] = "" if missing or not text else text
        needs.extend(k for k, v in out.items() if not v)
        return out
    if url:
        url, missing = _filled(url)
        headers = pairs(tables[0], tables[1], {k: "" for k in tables[2]}, {"Authorization": ""} if raw.get("bearer_token_env_var") else {})
        out = {"url": url, "headers": headers}
        client = oauth.get("clientId") or oauth.get("client_id")
        if client:
            out["client"] = {"id": str(client), "secret": str(oauth.get("clientSecret") or oauth.get("client_secret") or "")}
        if kind in ("sse", "ws"):
            problem = "It speaks an older way (SSE) that OpenTeam does not. Ask its maker for the address that ends in /mcp." if kind == "sse" else "It uses WebSocket, which OpenTeam does not speak."
        elif raw.get("headersHelper") or raw.get("http_headers_helper"):
            problem = "Its key comes from a command each time, which OpenTeam does not run."
        elif missing:
            problem = "Its address holds a variable. Write the whole address."
    elif raw.get("command"):
        command, args = raw["command"], raw.get("args") or []
        if isinstance(command, list):
            command, args = (command or [""])[0], [*command[1:], *args]
        if not isinstance(args, list):
            raise Unread("The arguments of the command must be a list.")
        filled = [_filled(x) for x in (command, *args)]
        forwarded = [v if isinstance(v, str) else str((v or {}).get("name") or "") for v in raw.get("env_vars") or []]
        out = {"command": filled[0][0], "args": [text for text, _ in filled[1:]], "env": pairs({v: "" for v in forwarded if v}, tables[3])}
        if any(missing for _, missing in filled):
            problem = "Its command holds a variable. Write the whole command."
    else:
        raise Unread("A tool server has a `url` or a `command`.")
    return {"entry": out, "needs": needs, "problem": problem}


# ---- what is pasted --------------------------------------------------------------------------------------

def _json(text: str):
    """JSON as people copy it: a piece without its outer braces, a comma too many."""
    for attempt in (text, "{" + text.strip().strip(",") + "}"):
        for tidy in (attempt, re.sub(r",(\s*[}\]])", r"\1", attempt)):
            try:
                return json.loads(tidy)
            except ValueError:
                continue
    return None


def _command(text: str) -> dict | None:
    """`claude mcp add …`, `codex mcp add …` and the like as {name: raw}. Only read: nothing of it is run."""
    try:
        words = shlex.split(re.sub(r"\\\r?\n", " ", text.strip().removeprefix("$ ")))
    except ValueError:
        raise Unread("A quotation mark is missing in this line.") from None
    at = next((i for i in range(len(words) - 1) if words[i] == "mcp" and words[i + 1] in ("add", "add-json")), None)
    if at is None:
        return None
    way, words = words[at + 1], words[at + 2:]
    if way == "add-json":
        rest = [w for i, w in enumerate(words) if not w.startswith("-") and (not i or words[i - 1] not in ("-s", "--scope"))]
        if len(rest) != 2 or not isinstance(_json(rest[1]), dict):
            raise Unread("After `mcp add-json` come a name and the JSON of one server.")
        return {rest[0]: _json(rest[1])}
    found, plain, raw = {"env": {}, "headers": {}}, [], {}
    options = {"-e": "env", "--env": "env", "-H": "headers", "--header": "headers", "-t": "type", "--transport": "type", "--url": "url", "-s": "", "--scope": "",
               "--bearer-token-env-var": "bearer_token_env_var", "--client-id": "client_id", "--oauth-client-id": "client_id", "--oauth-client-secret": "client_secret",
               "--callback-port": "", "--oauth-resource": "", "--oauth-client-registration": "", "-c": "", "--config": "", "--enable": "", "--disable": ""}
    while words:
        word, after = words.pop(0), len(plain) > 1 and not re.match(r"https?://", plain[1])     # after a command, all belongs to it
        if word == "--" and not after:
            plain += words
            break
        name, joined, value = word.partition("=") if word.startswith("--") else (word, "", "")
        if not word.startswith("-") or after:
            plain.append(word)
        elif name in options:
            if not joined:
                if not words:
                    raise Unread(f"A value is missing after {name}.")
                value = words.pop(0)
            what = options[name]
            sign = {"env": "=", "headers": ":"}.get(what)
            while sign:
                key, there, text = value.partition(sign)
                if not there:
                    raise Unread(f"After {name} comes a name, {sign} and a value.")
                found[what][key.strip()] = text.strip()
                if not (words and re.match(r"[A-Za-z_]\w*=" if sign == "=" else r"[A-Za-z][\w-]*: ", words[0])):
                    break
                value = words.pop(0)
            if what and not sign:
                found[what] = value
        elif name != "--client-secret":                    # that one only makes the program ask
            raise Unread(f"{name} is not known here. Fill in the form instead.")
    if not plain:
        raise Unread("The name of the tool server is missing in this line.")
    name, *rest = plain
    url = found.get("url") or (rest[0] if rest and re.match(r"https?://", rest[0]) and found.get("type") != "stdio" else None)
    raw = {"url": url, "headers": found["headers"], "type": found.get("type")} if url else {"command": rest and rest[0], "args": rest[1:], "env": found["env"]}
    if found.get("bearer_token_env_var"):
        raw["bearer_token_env_var"] = found["bearer_token_env_var"]
    if found.get("client_id"):
        raw["oauth"] = {k: found[k] for k in ("client_id", "client_secret") if found.get(k)}
    return {name: raw}


def pasted(text) -> dict[str, dict]:
    """{name: raw} of everything in it: the usual JSON, one entry of it, TOML, an `mcp add` line or an address."""
    text = str(text or "").strip()
    if len(text) > 200_000:
        raise Unread("That is too long for the settings of tool servers.")
    text = re.sub(r"^```\w*\s*|\s*```$", "", text)
    if re.fullmatch(r"https?://\S+", text):
        host = re.sub(r"^https?://|[:/].*", "", text).split(".")
        return {next((p for p in host if p not in ("www", "mcp", "api")), "tools"): {"url": text}}
    found = _json(text) if text[:1] in "{\"" else None
    if found is None and re.search(r"^\s*\[\s*mcp_servers", text, re.M):
        try:
            found = tomllib.loads(text)
        except ValueError:
            pass
    if found is None:
        found = _command(text)
    if not isinstance(found, dict) or not found:
        raise Unread("This could not be read. Paste the JSON from the maker's instructions, a line such as “claude mcp add …”, or the address.")
    if isinstance(found.get("mcp"), dict):
        found = found["mcp"]
    for key in ("mcpServers", "servers", "mcp_servers"):
        if isinstance(found.get(key), dict):
            found = found[key]
            break
    if isinstance(found.get("command"), (str, list)) or isinstance(found.get("url") or found.get("serverUrl") or found.get("httpUrl"), str):
        found = {str(found.get("name") or ""): found}
    found = {str(k): v for k, v in found.items() if isinstance(v, dict)}
    if not found:
        raise Unread("There is no tool server in this text.")
    if len(found) > MOST:
        raise Unread(f"At most {MOST} tool servers can be read at once.")
    return found


# ---- what is shown ---------------------------------------------------------------------------------------

def _random(text: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_\-.~+=%]{20,}", text) and re.search(r"\d", text) and re.search(r"[A-Za-z]", text) and not re.search(r"@|\.(?:js|py|json|git)$", text))


def veiled(entry: dict) -> tuple[str, bool]:
    """The address or the command for people, without what looks like a key in it, and whether something was taken out."""
    from ..system.redact import redact
    if "url" in entry:
        head, _, query = entry["url"].partition("?")
        head = re.sub(r"(//)[^/@]+@", r"\1…@", head)
        head = "/".join("…" if i > 2 and _random(part) else part for i, part in enumerate(head.split("/")))
        parts = [f"{k}=…" if v and (KEYISH.search(k) or _random(v)) else k + eq + v for k, eq, v in (p.partition("=") for p in query.split("&"))] if query else []
        shown = redact(head) + ("?" + "&".join(map(redact, parts)) if query else "")
        return shown, shown != entry["url"]
    words, hide = [], False
    for word in (entry["command"], *entry["args"]):
        flag, eq, value = word.partition("=")
        if hide and not word.startswith("-"):
            word = "…"
        elif eq and value and KEYISH.search(flag) and not value.startswith("…"):
            word = f"{flag}=…"
        elif _random(word) and not re.search(r"-[a-z]{3,}|_[a-z]{3,}", word):
            word = "…"
        hide = word.startswith("-") and not eq and bool(KEYISH.search(word))
        words.append(redact(word))
    return shlex.join(words).replace("'…'", "…"), words != [entry["command"], *entry["args"]]


# ---- where the CLIs keep theirs; the adapters know the paths ----

def settings_file(path: Path) -> dict:
    """What stands in a settings file (JSON or TOML) of a CLI; {} when there is none."""
    try:
        text = path.read_text(encoding="utf-8")
        found = tomllib.loads(text) if path.suffix == ".toml" else json.loads(text or "{}")
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise Unread(f"{str(path).replace(str(Path.home()), '~', 1)} could not be read. Check that it is complete.") from None
    return found if isinstance(found, dict) else {}


def servers_in(table, of: str) -> list[dict]:
    return [{"name": str(name), "raw": raw, "of": of, "off": raw.get("enabled") is False or raw.get("disabled") is True}
            for name, raw in (table if isinstance(table, dict) else {}).items() if isinstance(raw, dict)]
