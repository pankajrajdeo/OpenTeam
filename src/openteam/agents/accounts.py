"""Logins of the CLIs, the limits of their plans, and what OpenTeam itself used.

Which login a turn runs under is decided here: the one its seat names, else the team's default, else the CLI's usual one.
Limits come only from the CLIs' own commands and events (adapters.py); OpenTeam never reads a saved sign-in. Keys that a
person types for a company cloud go to a file of mode 600 and are never sent back.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from ..system import config
from ..system import keys as vault
from ..system.callers import refuse
from ..system.processes import end_group
from ..system.redact import know
from ..system.routes import route
from . import adapters
from .adapters import newer
from .share import Share

log = logging.getLogger("openteam")

FRESH_S = 300           # limits are asked for again after this long at the soonest
LAGS_S = 300            # so long after a limit was hit, the program's own numbers may still say that there is room
FLOW_S = 900            # a login that is not finished by then is ended
TERMINAL = ("open", "-a", "Terminal")      # opens a script in a window of its own
DAYS = 14
KINDS = {"subscription": "Subscription", "bedrock": "Company account on AWS Bedrock", "api": "Anthropic Console (API)",
         "vertex": "Google Vertex"}
KEYS = {"bedrock": ("AWS_BEARER_TOKEN_BEDROCK", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"),
        "api": ("ANTHROPIC_API_KEY",), "vertex": ("GOOGLE_APPLICATION_CREDENTIALS",)}
THROTTLED = "The company cloud is slowing requests down. This passes by itself: try again in a minute."
ESCAPES = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?]*[ -/]*[@-~]")


def seen(core, harness: str, account: str | None, event: dict) -> None:
    """For the adapters' event stream: keep what an event of a turn says about the limits. Never raises."""
    try:
        core.accounts.seen(harness, account, event)
    except Exception:
        log.exception("an event about limits could not be kept")


def _refused(adapter, version) -> str:
    """Said when a turn could not use a subscription's sign-in. A CLI may stop using it for work without a terminal after an update
    (Claude Code has announced this for `-p`), and then signing in again does not help."""
    said = f"{adapter.label} could not use its sign-in in the last turn."
    if newer(version, adapter.tested):
        return (f"{said} It was updated: this is version {version}, the last one tried with OpenTeam is {adapter.tested}. If it still says "
                "that you are signed in, this version may no longer use that sign-in for work without a terminal.")
    return f"{said} Sign in again, then send your message once more."


def _inside(folder: Path, parent: Path) -> bool:
    return folder.resolve() != parent.resolve() and folder.resolve().is_relative_to(parent.resolve())


def _short(folder) -> str:
    text, home = str(folder), str(Path.home())
    return "~" + text[len(home):] if text == home or text.startswith(home + os.sep) else text


def _words(value, name: str, pattern: str = r"[^\x00\r\n]{0,2000}", field: str = "") -> str:
    value = str(value or "").strip()
    if not (re.fullmatch(pattern, value) or vault.is_reference(value)):       # a reference may hold spaces
        raise refuse("invalid", f"Check the field “{name}”: it has a character that cannot be there, or it is too long.", field=field or name)
    return value


class Accounts:
    def __init__(self, core):
        self.core, self.db = core, core.db
        self.lock = threading.RLock()
        self.used: dict[int, str | None] = {}           # turn -> the login it was started under
        self.tried: dict[tuple, float] = {}             # (harness, login) -> when its limits were last asked for
        self.pending: list[tuple] = []
        self.reader: threading.Thread | None = None
        self.flow: dict | None = None                   # one login at a time
        self.share = Share(self)
        self.known: dict[tuple, tuple] = {}             # (harness, login) -> (when, identity); never stored

    # ---- which login

    def adapter(self, harness: str):
        get = getattr(self.core.adapters, "about", None)
        return get(harness) if get else None

    def entry(self, harness: str, login: str | None) -> dict:
        found = (config.load()["accounts"].get(harness) or {}).get(login) if login else None
        return {} if found is None else dict(found) if isinstance(found, dict) else {"dir": found}

    def kind(self, harness: str, login: str | None) -> str:
        return self.entry(harness, login).get("kind") or "subscription"

    def default(self, harness: str) -> str | None:
        """The login of members that name none."""
        name = self.core._setting("default_accounts", {}).get(harness)
        return name if name in (config.load()["accounts"].get(harness) or {}) else None

    def resolve(self, harness: str, account: str | None) -> str | None:
        """The name of the login, or None for the CLI's usual one."""
        name = account or self.default(harness)
        return None if name == "main" and name not in (config.load()["accounts"].get(harness) or {}) else name

    def take(self, turn_id: int, harness: str, account: str | None) -> str | None:
        login = self.used[turn_id] = self.resolve(harness, account)
        self.share.begins(turn_id, harness, login)
        return login

    def of_turn(self, turn_id: int, seat: dict) -> str | None:
        return self.used[turn_id] if turn_id in self.used else self.resolve(seat["harness"], seat["account"])

    def choices(self, harness: str) -> dict:
        """What the member form needs to know about each login: how it pays and which models it has."""
        out = {}
        for name in config.load()["accounts"].get(harness) or {}:
            entry, kind = self.entry(harness, name), self.kind(harness, name)
            out[name] = {"kind": kind, "models": {k: v for k, v in (entry.get("models") or {}).items() if v},
                         "note": "No web search on Bedrock. A page that you name can still be opened." if kind == "bedrock" else ""}
        return out

    # ---- limits

    def _key(self, harness, login) -> str:
        return f"limits:{harness}:{login or ''}"

    def record(self, harness: str, login: str | None) -> dict:
        return self.core._setting(self._key(harness, login), {})

    def _keep(self, harness: str, login: str | None, found: dict, source: str, began: float | None = None) -> None:
        """Merge what was read now with what is known: an event names only some of the windows. `began`: when the program was asked."""
        with self.db.tx():
            record, now = self.record(harness, login), time.time()
            windows = [w for w in found.get("windows") or [] if w]
            if windows:
                if source == "event":
                    merged = {w["name"]: w for w in record.get("windows") or []}
                    merged.update({w["name"]: w for w in windows})
                    windows = list(merged.values())
                record.update(windows=windows, at=now, source=source, note="")
            if found.get("plan"):
                record["plan"] = found["plan"]
            full = [w for w in record.get("windows") or [] if w["used"] >= 100 and (w["resets_at"] or now + 1) > now]
            if found.get("hit"):
                record["hit"] = {"at": now, "until": found["hit"].get("until"), "window": found["hit"].get("window")}
            elif hit := record.get("hit"):
                if full and not hit.get("until"):
                    hit.update(until=full[-1]["resets_at"], window=full[-1]["name"])
                elif (began or now) >= hit["at"] + LAGS_S and any(w["name"] == hit.get("window") and w["used"] < 100 for w in windows):
                    record.pop("hit")   # only when the very limit that was hit has room again, as told well after it was hit
                    self.core.lasting.has_room(harness, login)
            self.core._set(self._key(harness, login), record)

    def seen(self, harness: str, account: str | None, event: dict) -> None:
        """`account` is the login the turn was started under (TurnSpec.account), so no default applies to it."""
        adapter = self.adapter(harness)
        found = adapter.limits_in(event) if adapter and isinstance(event, dict) else None
        login = None if account == "main" and account not in (config.load()["accounts"].get(harness) or {}) else account
        if found and self.kind(harness, login) == "subscription":
            self._keep(harness, login, found, "event")

    def turned(self, turn: dict, result) -> None:
        """At the end of a turn: note its login, a limit that was hit, and read the numbers again when they are old."""
        login = self.used.pop(turn["id"], None)
        harness = self.db.value("SELECT harness FROM seats WHERE room=? AND name=?", turn["room"], turn["seat"])
        if login and result.usage:
            result.usage = {**result.usage, "login": login}
        paid = self.kind(harness, login) != "subscription"
        if result.status == "quota" and paid:
            # pay by use has no plan limit: this is the cloud slowing down, and a read-only turn may be tried again
            result.status, result.error = "failed", f"{THROTTLED} ({result.error})"
            return
        if paid:
            return
        if result.status == "quota":
            record = self.record(harness, login)
            full = [w for w in record.get("windows") or [] if w["used"] >= 100 and (w["resets_at"] or 0) > time.time()]
            known = record.get("hit") or {}
            until = known.get("until") if (known.get("until") or 0) > time.time() else full[-1]["resets_at"] if full else None
            self._keep(harness, login, {"hit": {"until": until, "window": known.get("window")}}, "turn")
        elif result.status == "auth":
            self.core._set(self._key(harness, login), {**self.record(harness, login), "refused": True})
        elif result.status == "done":
            record = self.record(harness, login)
            if gone := [key for key in ("hit", "refused") if record.pop(key, None)]:
                self.core._set(self._key(harness, login), record)
                if "hit" in gone:
                    self.core.lasting.has_room(harness, login)
        self.want([(harness, login)], force=result.status == "quota")

    def full_until(self, harness: str, account: str | None) -> float | None:
        """When a limit that is known to be used up has room again."""
        hit = self.record(harness, self.resolve(harness, account)).get("hit") or {}
        return hit["until"] if (hit.get("until") or 0) > time.time() else None

    def no_room_until(self, seat: dict) -> float | None:
        """The same for new work of this member: only a limit that its model uses up."""
        hit = self.record(seat["harness"], self.resolve(seat["harness"], seat.get("account"))).get("hit") or {}
        return self.full_until(seat["harness"], seat.get("account")) if self.draws(seat["harness"], hit.get("window") or "", seat.get("model")) else None

    def draws(self, harness: str, window: str, model: str | None) -> bool:
        adapter = self.adapter(harness)
        return adapter.draws(window, model) if adapter else ", " not in window

    def stopped_by_limit(self, run_id: int) -> dict | None:
        """The seat whose used-up limit ended this run, if that is why it failed."""
        return self.db.one("SELECT s.harness, s.account FROM main.turns t JOIN seats s ON s.room=t.room AND s.name=t.seat JOIN main.runs r ON r.id=t.run "
                           "WHERE t.run=? AND r.state='failed' AND t.state='failed' AND t.error LIKE 'quota:%' ORDER BY t.id DESC LIMIT 1", run_id)

    def called(self, harness: str, account: str | None) -> str:
        """A login in words for the person."""
        adapter, login = self.adapter(harness), self.resolve(harness, account)
        return (adapter.label if adapter else harness.title()) + (f" ({login})" if login else "")

    def want(self, keys, force: bool = False) -> None:
        """Read these limits in the background, one after the other."""
        with self.lock:
            for key in keys:
                if key in self.pending or self.core.closing or not self.adapter(key[0]):
                    continue
                if force or time.time() - self.tried.get(key, 0) >= FRESH_S:
                    self.tried[key] = time.time()
                    self.pending.append(key)
            if self.pending and not self.reader:
                self.reader = threading.Thread(target=self._read, name="limits", daemon=True)
                self.reader.start()

    def _read(self) -> None:
        while True:
            with self.lock:
                if not self.pending or self.core.closing:
                    self.reader = None
                    return
                harness, login = self.pending[0]
            began = time.time()
            try:
                adapter = self.adapter(harness)
                found = adapter.limits(self.entry(harness, login)) if adapter.binary() else None
                if found and found.get("windows"):
                    self._keep(harness, login, found, "cli", began)
                    self.share.read(harness, login, began)
                else:
                    with self.db.tx():
                        record = self.record(harness, login)
                        self.core._set(self._key(harness, login), {**record, "note": adapter.no_limits,
                                                                   **({"plan": found["plan"]} if found and found.get("plan") else {})})
            except Exception as error:
                log.warning("the limits of %s could not be read: %s", harness, type(error).__name__)
            finally:
                with self.lock:
                    if (harness, login) in self.pending:
                        self.pending.remove((harness, login))

    # ---- what the page shows

    def _logins(self, harness: str) -> list[str | None]:
        adapter = self.adapter(harness)
        return [None, *((config.load()["accounts"].get(harness) or {}) if not adapter or adapter.account_var else ())]

    def _spent(self) -> tuple[dict, dict]:
        """What OpenTeam used itself: by day and member, and per login that is paid by use."""
        since = date.today() - timedelta(days=DAYS - 1)
        start = time.mktime(since.timetuple())
        month, today = time.time() - 30 * 86400, time.mktime(date.today().timetuple())
        days = {str(since + timedelta(days=i)): {"day": str(since + timedelta(days=i)), "runs": 0, "input": 0, "output": 0}
                for i in range(DAYS)}
        for row in self.db.all("SELECT started FROM main.runs WHERE started>=?", start):
            if day := days.get(str(date.fromtimestamp(row["started"]))):
                day["runs"] += 1
        members, paid = {}, {}
        for row in self.db.all("SELECT t.usage, t.started, s.name, s.harness FROM main.turns t JOIN seats s ON s.room=t.room AND s.name=t.seat "
                               "WHERE t.started>=?", min(start, month)):
            used = json.loads(row["usage"] or "{}")
            tokens = {"input": used.get("input") or 0, "output": used.get("output") or 0}
            if row["started"] >= start:
                one = members.setdefault((row["name"], row["harness"]),
                                         {"name": row["name"], "harness": row["harness"], "turns": 0, "input": 0, "output": 0})
                one["turns"] += 1
                day = days.get(str(date.fromtimestamp(row["started"])))
                for key, value in tokens.items():
                    one[key] += value
                    if day:
                        day[key] += value
            if used.get("login") and row["started"] >= month:
                sums = paid.setdefault((row["harness"], used["login"]),
                                       {name: {"turns": 0, "input": 0, "output": 0, "cost_usd": 0.0} for name in ("today", "month")})
                for name, begin in (("today", today), ("month", month)):
                    if row["started"] >= begin:
                        sums[name]["turns"] += 1
                        sums[name]["cost_usd"] = round(sums[name]["cost_usd"] + (used.get("cost_usd") or 0), 4)
                        for key, value in tokens.items():
                            sums[name][key] += value
        history = {"days": list(days.values()),
                   "members": sorted(members.values(), key=lambda m: -(m["input"] + m["output"]))}
        return history, paid

    def overview(self) -> dict:
        """For every screen: limits per CLI and login. No folders, no addresses."""
        history, paid = self._spent()
        agents = self.core._agents()
        out, wanted, now = [], [], time.time()
        for harness, state in agents.items():
            adapter = self.adapter(harness)
            if adapter and (adapter.experimental or adapter.kind != "cli" or not state.get("path")):
                continue
            default = self.default(harness)
            members = self.core.members()
            logins = []
            for login in self._logins(harness):
                kind = self.kind(harness, login)
                users = [m["name"] for m in members if m["harness"] == harness and self.resolve(harness, m["account"]) == login]
                item = {"account": login, "name": login or "Usual login", "kind": kind, "kind_label": KINDS.get(kind, kind),
                        "default": login == default, "members": users, "limits": None}
                if kind != "subscription":
                    empty = {"turns": 0, "input": 0, "output": 0, "cost_usd": 0.0}
                    item["spent"] = paid.get((harness, login), {"today": empty, "month": empty})
                else:
                    if state["ok"]:
                        wanted.append((harness, login))
                    record = self.record(harness, login)
                    if record:
                        windows = [{**w, "used": None} if w["resets_at"] and w["resets_at"] <= now else w
                                   for w in record.get("windows") or []]
                        hit = record.get("hit")
                        if hit and ((hit.get("until") or hit["at"] + 5 * 3600) <= now):
                            hit = None
                        refused = bool(record.get("refused") and adapter)
                        item["limits"] = {"plan": record.get("plan"), "windows": windows, "at": record.get("at"), "hit": hit, "refused": refused,
                                          "note": _refused(adapter, state.get("version")) if refused else record.get("note") or ""}
                logins.append(item)
            used = next(i for i in logins if i["default"])
            limits = used["limits"] or {}
            read = [w for w in limits.get("windows") or [] if w["used"] is not None]
            tight = max(read, key=lambda w: w["used"], default=None)
            out.append({"name": harness, "label": adapter.label if adapter else harness.title(), "ok": state["ok"],
                        "reason": state["reason"], "one_login": bool(adapter and not adapter.account_var), "default": default,
                        "logins": logins, "paid": used["kind"] != "subscription", "tight": tight,
                        "hit": limits.get("hit")})
        self.want(wanted)
        with self.lock:
            refreshing = bool(self.pending)
        return {"harnesses": out, "history": history, "refreshing": refreshing}

    # ---- the logins, on this computer only

    def _cli(self, harness):
        adapter = self.adapter(str(harness))
        if not adapter:
            raise refuse("invalid", "There is no such coding agent.")
        return adapter

    def identity(self, harness: str, login: str | None) -> dict:
        key = (harness, login)
        found = self.known.get(key)
        if found and time.time() - found[0] < 60:
            return found[1]
        adapter = self.adapter(harness)
        try:
            who = adapter.identity(self.entry(harness, login)) if adapter.binary() else {"signed_in": None}
        except (OSError, ValueError, subprocess.SubprocessError):
            who = {"signed_in": None}
        if who["signed_in"] is None and found:      # the check did not finish: what was known still holds
            who = found[1]
        self.known[key] = (time.time(), who)
        return who

    def own_folder(self, harness: str, name: str) -> Path:
        return config.home() / "logins" / harness / name

    def details(self) -> dict:
        agents, out, asked = self.core._agents(), [], []
        written = config.load()["accounts"]
        saved = config.saved_accounts()
        for harness, state in agents.items():
            adapter = self.adapter(harness)
            if not adapter or adapter.experimental or adapter.kind != "cli" or not state.get("path"):
                continue
            logins = []
            for login in self._logins(harness):
                entry, kind = self.entry(harness, login), self.kind(harness, login)
                folder = Path(str(entry["dir"])).expanduser() if entry.get("dir") else None
                item = {"account": login, "name": login or "Usual login", "kind": kind, "kind_label": KINDS.get(kind, kind),
                        "folder": _short(folder) if folder else "", "own": bool(folder and _inside(folder, config.home() / "logins")),
                        "from_config": bool(login and login not in (saved.get(harness) or {})),
                        "region": entry.get("region") or "", "profile": entry.get("profile") or "",
                        "refresh": entry.get("refresh") or "", "models": entry.get("models") or {},
                        "has_keys": bool(entry.get("secrets"))}
                logins.append(item)
                if kind == "subscription":
                    asked.append((item, harness, login))
            held = {str(Path(str(self.entry(harness, n)["dir"])).expanduser()) for n in written.get(harness) or {}
                    if self.entry(harness, n).get("dir")}
            found = []
            if adapter.found_folders:
                for folder in sorted(Path.home().glob(adapter.found_folders)):
                    if str(folder) not in held and folder.is_dir() and any((folder / f).is_file() for f in adapter.holds_login):
                        found.append({"folder": _short(folder), "name": folder.name.split("-", 1)[1]})
            program = adapter.binary() or adapter.program
            if shutil.which(adapter.program) == program:
                program = adapter.program
            out.append({"name": harness, "label": adapter.label, "default": self.default(harness), "logins": logins, "found": found,
                        "several": bool(adapter.account_var), "kinds": ["subscription", *adapter.kinds],
                        "ways": [{"id": i, "label": words} for i, words, _ in adapter.sign_in_ways],
                        "organizations": adapter.organizations,
                        "by_hand": [f"{shlex.quote(_short(program))} {shlex.join(args)}" for args in adapter.by_hand]})
        with ThreadPoolExecutor(8) as pool:
            for (item, _, _), who in zip(asked, pool.map(lambda a: self.identity(a[1], a[2]), asked)):
                item["identity"] = who
        return {"harnesses": out, "missing": self.core.programs.missing(), "profiles": self.aws_profiles(), "aws": bool(shutil.which("aws")),
                "settings": [_short(f) for f in self._settings_folders()], "keys": {"how": vault.how(), "gap": vault.gap()}}

    @staticmethod
    def aws_profiles() -> list[str]:
        """The names of the profiles only; the values of that file are not kept."""
        path = Path(os.environ.get("AWS_CONFIG_FILE") or Path.home() / ".aws" / "config")
        try:
            lines = path.read_text(errors="replace").splitlines()
        except OSError:
            return []
        found = (re.match(r"\s*\[\s*(?:profile\s+([^\]\s]+)|(default))\s*\]", line) for line in lines)
        return [m[1] or m[2] for m in found if m]

    @staticmethod
    def _settings_folders() -> list[Path]:
        folders = [Path.home() / ".claude", *sorted(Path.home().glob(".claude-*"))]
        return [f for f in folders if (f / "settings.json").is_file()]

    def takeover(self, folder: str) -> tuple[dict, dict]:
        """A company cloud that already works in the terminal: (its settings, its keys) from that folder's settings.json.
        Read only when the person asks for that folder."""
        chosen = next((f for f in self._settings_folders() if _short(f) == folder), None)
        if not chosen:
            raise refuse("not_found", "That folder has no settings to take over.", 404)
        try:
            data = json.loads((chosen / "settings.json").read_text())
            env = {str(k): str(v) for k, v in (data.get("env") or {}).items()}
        except (OSError, ValueError, AttributeError):
            raise refuse("invalid", "The settings file of that folder could not be read.") from None
        on = lambda name: env.get(name, "").lower() not in ("", "0", "false")
        kind = "bedrock" if on("CLAUDE_CODE_USE_BEDROCK") or on("CLAUDE_CODE_USE_MANTLE") else "vertex" if on("CLAUDE_CODE_USE_VERTEX") else None
        if not kind:
            raise refuse("invalid", "The settings of that folder do not set up a company cloud. Choose another folder or fill in the fields.")
        entry = {"kind": kind, "region": env.get("AWS_REGION" if kind == "bedrock" else "CLOUD_ML_REGION", ""),
                 "profile": env.get("AWS_PROFILE", ""), "project": env.get("ANTHROPIC_VERTEX_PROJECT_ID", ""),
                 "base_url": env.get("ANTHROPIC_BEDROCK_BASE_URL", ""), "mantle": on("CLAUDE_CODE_USE_MANTLE"),
                 "models": {f: env[f"ANTHROPIC_DEFAULT_{f.upper()}_MODEL"] for f in ("opus", "sonnet", "haiku")
                            if env.get(f"ANTHROPIC_DEFAULT_{f.upper()}_MODEL")},
                 "refresh": str(data.get("awsAuthRefresh") or data.get("gcpAuthRefresh") or ""),
                 "export": str(data.get("awsCredentialExport") or "")}
        return entry, {k: env[k] for k in KEYS[kind] if env.get(k)}

    def protect(self) -> None:
        """Keys that an earlier version left in the file of a login go to the keychain, if there is one."""
        for harness, logins in config.saved_accounts().items():
            for name, entry in logins.items():
                try:
                    file = Path(entry["secrets"])
                    found = json.loads(file.read_text())
                    now = vault.protect_in(f"login.{harness}.{name}", found)
                except (KeyError, OSError, ValueError, AttributeError, TypeError):
                    continue
                if now != found:
                    config.write_private(file, json.dumps(now))

    def _save(self, harness: str, name: str, entry: dict | None) -> None:
        saved = config.saved_accounts()
        if entry is None:
            saved.get(harness, {}).pop(name, None)
        else:
            saved.setdefault(harness, {})[name] = entry
        config.write_private(config.home() / "logins.json", json.dumps(saved, indent=1))
        self.known.pop((harness, name), None)
        self.tried.pop((harness, name), None)

    def _new_name(self, harness: str, name) -> str:
        name = str(name or "").strip().lower()
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,23}", name) or name == "main":
            raise refuse("bad_name", "A name has up to 24 small letters, digits and hyphens, and begins with a letter.", field="name")
        if name in (config.load()["accounts"].get(harness) or {}):
            raise refuse("bad_name", f"There is a login {name!r} already. Choose another name.", field="name")
        return name

    def add(self, args: dict) -> dict:
        adapter = self._cli(args.get("harness"))
        harness = adapter.name
        if not adapter.account_var:
            raise refuse("one_login", f"{adapter.label} holds one account at a time.")
        kind = str(args.get("kind") or "subscription")
        if kind not in ("subscription", *adapter.kinds):
            raise refuse("invalid", f"{adapter.label} cannot be used that way.")
        with self.lock:
            name = self._new_name(harness, args.get("name"))
            entry, keys = {}, {}
            if args.get("takeover"):
                entry, keys = self.takeover(str(args["takeover"]))
                kind, entry = entry["kind"], {k: v for k, v in entry.items() if v}
            given = args.get("keys") or {}
            keys.update({k: _words(given.get(k), k, r"[\x21-\x7e]{0,4000}", f"key:{k}") for k in KEYS.get(kind, ()) if given.get(k)})
            if kind in ("bedrock", "vertex"):
                for field, pattern in (("region", r"[a-z0-9-]{0,40}"), ("profile", r"[\w.+@=,-]{0,100}"), ("project", r"[a-z0-9:.-]{0,80}"),
                                       ("base_url", r"(https://[^\s]{1,300})?"), ("refresh", r"[^\x00\r\n]{0,500}"), ("export", r"[^\x00\r\n]{0,500}")):
                    if value := _words(args.get(field), field, pattern):
                        entry[field] = value
                models = {f: _words((args.get("models") or {}).get(f), f"{f} model", r"[\w.:/@\[\]-]{0,300}", f"model:{f}") for f in ("opus", "sonnet", "haiku")}
                if any(models.values()):
                    entry["models"] = {f: m for f, m in models.items() if m}
                if args.get("mantle"):
                    entry["mantle"] = True
                if kind == "bedrock" and not entry.get("region") and not entry.get("profile"):
                    raise refuse("invalid", "Choose a region, such as us-east-1, or an AWS profile that names one.", field="region")
                if kind == "vertex" and not (entry.get("project") and entry.get("region")):
                    raise refuse("invalid", "Google Vertex needs a project and a region, such as global.", field="region" if entry.get("project") else "project")
            folder = self.own_folder(harness, name)
            if folder.exists():
                shutil.rmtree(folder)     # a login that never finished
            for one in (config.home(), config.home() / "logins", folder.parent, folder):
                one.mkdir(exist_ok=True, mode=0o700)
                one.chmod(0o700)
            entry["dir"] = str(folder)
            if kind != "subscription":
                entry["kind"] = kind
            if keys:
                entry["secrets"] = str(folder / "keys.json")
                config.write_private(folder / "keys.json", json.dumps(vault.protect_in(f"login.{harness}.{name}", keys)))
                know(f"login:{entry['secrets']}", keys.values())
            if kind in ("bedrock", "vertex") or keys:
                self._save(harness, name, entry)
                return {"state": "done", "harness": harness, "name": name}
            adapter.prepare_login(folder)
            way = str(args.get("way") or ("console" if kind == "api" else adapter.sign_in_ways[0][0]))
            return self._start_login(adapter, name, entry, way, args.get("email"), made=True)

    def again(self, args: dict) -> dict:
        adapter = self._cli(args.get("harness"))
        harness, name = adapter.name, str(args.get("account") or "") or None
        entry = self.entry(harness, name)
        if name is None and adapter.sign_in:
            # The usual login: the program's own command with the person's own settings, as in the Terminal. Where it is kept is up to the program.
            self._idle(harness)
            way = str(args.get("way") or adapter.sign_in_ways[0][0])
            return self._start_login(adapter, None, {}, way, None, made=False)
        if not entry:
            raise refuse("not_found", "There is no such login.", 404)
        if entry.get("kind") in ("bedrock", "vertex"):
            if not entry.get("refresh"):
                raise refuse("invalid", "This login has no sign-in command. Sign in the way your company told you, in the Terminal.")
            argv = shlex.split(entry["refresh"])
            if not argv or not shutil.which(argv[0]):
                missing = argv[0] if argv else "the command"
                raise refuse("missing", f"{missing} is not installed here." + (" Install it with: brew install awscli" if missing == "aws" else ""))
            return self._start(harness, name, entry, argv, adapter.login_env(entry), paste=False, code="", made=False, check=False)
        if not _inside(Path(entry["dir"]).expanduser(), config.home() / "logins"):
            raise refuse("not_ours", "This login was made outside OpenTeam. Sign in again in the Terminal, where you made it.")
        way = str(args.get("way") or ("console" if entry.get("kind") == "api" else adapter.sign_in_ways[0][0]))
        return self._start_login(adapter, name, entry, way, None, made=False)

    def _idle(self, harness: str) -> None:
        if self.db.value("SELECT 1 FROM main.turns t JOIN seats s ON s.room=t.room AND s.name=t.seat WHERE t.state='running' AND s.harness=?", harness):
            raise refuse("busy", "A member is working with this coding agent now. Wait until it has finished.", 409)

    def _start_login(self, adapter, name, entry, way, email, *, made: bool) -> dict:
        more = next((list(args) for ident, _, args in adapter.sign_in_ways if ident == way), None)
        if more is None:
            raise refuse("invalid", "Choose one of the ways to sign in.")
        if email and adapter.sign_in_paste:
            more += ["--email", _words(email, "email", r"[^\s@-][^\s@]{0,100}@[^\s@]{1,100}")]
        device = "--device-auth" in more
        return self._start(adapter.name, name, entry, [adapter.binary() or adapter.program, *adapter.sign_in, *more],
                           adapter.login_env(entry), paste=adapter.sign_in_paste, code=adapter.sign_in_code if device else "",
                           made=made, check=True)

    def _start(self, harness, name, entry, argv, env, *, paste, code, made, check) -> dict:
        """Run a sign-in command of its own maker and follow what it prints. Its output is never stored."""
        with self.lock:
            if self.flow and self.flow["state"] == "waiting":
                if made:
                    shutil.rmtree(entry["dir"], ignore_errors=True)
                raise refuse("busy", "Another login is waiting. Finish or cancel it first.", 409)
            try:
                proc = subprocess.Popen(argv, env=env, cwd=str(Path.home()), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, start_new_session=True)
            except OSError:
                raise refuse("missing", "The program that signs in could not be started.") from None
            flow = self.flow = {"state": "waiting", "harness": harness, "name": name, "url": "", "code": "", "paste": False, "terminal": False,
                                "message": "", "proc": proc}
        threading.Thread(target=self._follow, args=(flow, entry, argv, paste, code, made, check), name="login", daemon=True).start()
        return self.progress()

    def _follow(self, flow, entry, argv, paste, code, made, check) -> None:
        proc, seen = flow["proc"], ""
        timer = threading.Timer(FLOW_S, end_group, (proc,))
        timer.daemon = True
        timer.start()
        try:
            while part := os.read(proc.stdout.fileno(), 4096):
                seen = (seen + part.decode("utf-8", "replace"))[-8000:]
                text = ESCAPES.sub("", seen)
                if not flow["url"]:
                    flow["url"] = next((u.rstrip(".,)") for u in re.findall(r"(https://[^\s\x07\x1b]+)\s", text)), "")
                if code and not flow["code"] and (found := re.search(code, text.split("https://", 1)[-1])):
                    flow["code"] = found[0]
                flow["paste"] = paste and bool(re.search(r"paste .{0,40}code|code here", text, re.I))
            proc.wait(timeout=30)
        except (OSError, subprocess.SubprocessError):
            end_group(proc)
        finally:
            timer.cancel()
        harness, name = flow["harness"], flow["name"]
        ok = (self._in_terminal(flow, entry, argv) if flow["terminal"] else proc.returncode == 0) and flow["state"] == "waiting"
        if ok and check:
            adapter = self.adapter(harness)
            ok = adapter.identity(entry).get("signed_in") is not False
        with self.lock:
            if ok:
                if made:
                    self._save(harness, name, entry)
                self.known.pop((harness, name), None)
                flow["state"] = "done"
                if (entry.get("kind") or "subscription") == "subscription":
                    self.want([(harness, name)], force=True)
            else:
                if made:        # before anybody hears that it failed
                    shutil.rmtree(entry["dir"], ignore_errors=True)
                if flow["state"] == "waiting":
                    lines = [line.strip() for line in ESCAPES.sub("", seen).splitlines() if line.strip() and "https://" not in line]
                    flow.update(state="failed", message=flow["message"] or ("Start it again." if flow["terminal"] else lines[-1][:300] if lines else "The sign-in command ended without a result."))
        proc.stdin.close()
        proc.stdout.close()

    def progress(self) -> dict:
        flow = self.flow
        if not flow:
            return {"state": "none"}
        return {key: value for key, value in flow.items() if key != "proc"}

    def terminal(self) -> dict:
        """The program wants a code. The person gives it to the program itself, in a terminal: OpenTeam takes no part of a sign-in."""
        flow = self.flow
        if not flow or flow["state"] != "waiting" or not flow["paste"]:
            raise refuse("idle", "No login is waiting for a code.", 409)
        flow["terminal"], flow["paste"] = True, False
        end_group(flow["proc"])
        return self.progress()

    def _in_terminal(self, flow, entry, argv) -> bool:
        var = self.adapter(flow["harness"]).account_var
        line = (f"export {var}={shlex.quote(str(entry['dir']))}; " if var and entry.get("dir") else "") + shlex.join(argv)
        script, done = config.home() / "sign-in.command", config.home() / "sign-in.done"
        done.unlink(missing_ok=True)
        config.write_private(script, f"#!/bin/sh\n{line}\ncode=$?\necho $code > {shlex.quote(str(done))}\n[ $code = 0 ] && echo 'You are signed in. Go back to OpenTeam.'\n")
        script.chmod(0o700)
        try:
            if not shutil.which(TERMINAL[0]) or subprocess.run([*TERMINAL, str(script)], capture_output=True, timeout=20).returncode:
                flow["message"] = f"Run this in a terminal instead: {line}"
                return False
            until = time.time() + FLOW_S
            while flow["state"] == "waiting" and time.time() < until and not done.exists():
                time.sleep(0.5)
            return done.exists() and done.read_text().strip() == "0"
        finally:
            script.unlink(missing_ok=True)
            done.unlink(missing_ok=True)

    def cancel(self) -> dict:
        flow = self.flow
        if flow and flow["state"] == "waiting":
            flow["state"] = "cancelled"
            end_group(flow["proc"])
        return self.progress()

    def use_found(self, args: dict) -> dict:
        adapter = self._cli(args.get("harness"))
        harness = adapter.name
        offered = next((h["found"] for h in self.details()["harnesses"] if h["name"] == harness), [])
        chosen = next((f for f in offered if f["folder"] == args.get("folder")), None)
        if not chosen:
            raise refuse("not_found", "That folder holds no login.", 404)
        with self.lock:
            name = self._new_name(harness, args.get("name") or re.sub(r"[^a-z0-9-]", "-", chosen["name"].lower())[:24])
            self._save(harness, name, {"dir": str(Path(chosen["folder"]).expanduser())})
        return {"name": name}

    def set_default(self, args: dict) -> dict:
        harness, name = self._cli(args.get("harness")).name, args.get("account") or None
        if name and name not in (config.load()["accounts"].get(harness) or {}):
            raise refuse("not_found", "There is no such login.", 404)
        with self.db.tx():
            chosen = {**self.core._setting("default_accounts", {}), harness: name}
            self.core._set("default_accounts", {k: v for k, v in chosen.items() if v})
        return {"harness": harness, "default": name}

    def remove(self, args: dict) -> dict:
        """Forget a login. Only a folder that OpenTeam made is deleted."""
        harness, name = self._cli(args.get("harness")).name, str(args.get("account") or "")
        saved = config.saved_accounts().get(harness) or {}
        if name not in saved:
            if name in (config.load()["accounts"].get(harness) or {}):
                raise refuse("from_config", "This login is set in config.toml. Remove it there.")
            raise refuse("not_found", "There is no such login.", 404)
        self._idle(harness)
        folder, own = self.own_folder(harness, name), self.own_folder(harness, name).parent
        self._save(harness, name, None)
        if folder.is_dir() and _inside(folder, own):
            try:
                vault.drop_in(json.loads((folder / "keys.json").read_text()))        # what it holds in the keychain goes too
            except (OSError, ValueError):
                pass
            shutil.rmtree(folder)
        with self.db.tx():
            for table in ("members", "seats"):     # they follow the team's login again, in conversations that go on too
                self.db.run(f"UPDATE {table} SET account=NULL WHERE harness=? AND account=?", harness, name)
            self.db.run("DELETE FROM settings WHERE name=?", self._key(harness, name))
            chosen = self.core._setting("default_accounts", {})
            if chosen.get(harness) == name:
                self.core._set("default_accounts", {k: v for k, v in chosen.items() if k != harness})
        return {"removed": name}

    def check(self, args: dict) -> dict:
        """One tiny turn on a login that is paid by use, when the person asks."""
        adapter = self._cli(args.get("harness"))
        name = str(args.get("account") or "")
        if self.kind(adapter.name, name) == "subscription":
            raise refuse("invalid", "This check is for logins that are paid by use.")
        return adapter.check(self.entry(adapter.name, name))


# ---- routes. Everything that changes logins is for the page on this computer.

@route("GET", "/api/usage", "owner", "web")
def _usage(call):
    with adapters.at_once():      # the page reads this while it starts
        return call.core.accounts.overview()


@route("GET", "/api/logins", "web", here=True)
def _logins(call):
    with adapters.at_once():      # who is signed in is asked without waiting for --version
        return call.core.accounts.details()


@route("GET", "/api/logins/flow", "web", here=True)
def _flow(call):
    return call.core.accounts.progress()


def _post(path: str, act) -> None:
    route("POST", path, "web", here=True)(lambda call: act(call.core.accounts, call.args))


_post("/api/logins", Accounts.add)
_post("/api/logins/again", Accounts.again)
_post("/api/logins/terminal", lambda a, args: a.terminal())
_post("/api/logins/cancel", lambda a, args: a.cancel())
_post("/api/logins/remove", Accounts.remove)
_post("/api/logins/use", Accounts.use_found)
_post("/api/logins/default", Accounts.set_default)
_post("/api/logins/check", Accounts.check)
_post("/api/logins/takeover", lambda a, args: (lambda found: {**found[0], "keys": sorted(found[1])})(a.takeover(str(args.get("folder") or ""))))
