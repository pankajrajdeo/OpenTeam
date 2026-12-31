"""The sessions that a CLI saved on this computer by itself: where they lie and what one holds. Each adapter names its reader
(`Adapter.past`); agents/history.py lists, keeps and searches what they find.

They only read. Nothing here writes, moves or deletes a file of a CLI, and nothing is sent anywhere. The formats were learnt from the
makers' documentation and from files of the CLIs; a line that does not fit is passed over, never guessed at.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from ...system import acts
from ...system.outside import line

BIGGEST = 256 * 1024 * 1024     # a larger file is listed, but not read


class Unreadable(Exception):
    """The file is no session that we can read. Says why, for people."""


@dataclass
class Said:
    who: str                    # "person", "agent" or "tools" (what the agent did, one line)
    text: str
    at: float | None = None


@dataclass
class Past:
    id: str
    folder: str | None = None
    branch: str | None = None
    model: str | None = None
    title: str = ""
    started: float | None = None
    updated: float | None = None
    said: list[Said] = field(default_factory=list)

    @property
    def count(self) -> int:
        return sum(s.who != "tools" for s in self.said)

    def add(self, who: str, text: str, at: float | None) -> None:
        text = text.strip()
        if not text:
            return
        if who == "tools" and self.said and self.said[-1].who == "tools":
            self.said[-1].text += "\n" + text        # one line for each stretch of work between two messages
            return
        self.said.append(Said(who, text, at))
        if who == "person" and not self.title:
            self.title = line(text, 120)

    def seen(self, at: float | None) -> None:
        if at:
            self.started = min(self.started or at, at)
            self.updated = max(self.updated or at, at)


def moment(value) -> float | None:
    """A time as the CLIs write it: ISO 8601, or seconds or milliseconds since 1970."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value / 1000 if value > 1e11 else float(value)
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def did(cwd: str, name: str, given) -> str:
    """One call to a tool, as a few words."""
    given = given if isinstance(given, dict) else {}
    if cwd and str(given.get("path") or "").rstrip("/") == cwd.rstrip("/"):
        given = {k: v for k, v in given.items() if k != "path"}       # the folder of the session itself goes without saying
    kind, title, _ = acts.describe(cwd or ".", str(name), {k: v for k, v in given.items() if k not in ("old_string", "new_string", "content", "new_source")})
    verb = {"command": "Ran", "edit": "Changed", "read": "Read", "image": "Looked at", "search": "Searched for", "web": "Looked up",
            "plan": "Made", "agent": "Gave a sub-agent"}.get(kind, "Used")
    return f"{verb} {line(title, 160)}"


def records(path: Path):
    """The JSON objects of a file of lines. Unreadable when not one line is such an object."""
    found = bad = 0
    try:
        with path.open("rb") as lines:
            for raw in lines:
                try:
                    record = json.loads(raw)
                except ValueError:
                    bad += raw.strip() != b""
                    continue
                if isinstance(record, dict):
                    found += 1
                    yield record
    except OSError as error:
        raise Unreadable(f"It could not be opened: {error.strerror or error}.") from None
    if not found and bad:
        raise Unreadable("Its lines are not in the format of a session.")


def looking(file: Path, act):
    """`act` on a database of a CLI, which is only read."""
    for how in ("mode=ro", "immutable=1"):      # the first fails when the CLI is not running and has left its database closed
        try:
            with contextlib.closing(sqlite3.connect(f"file:{quote(str(file))}?{how}", uri=True, timeout=2)) as db:
                return act(db)
        except sqlite3.Error:
            if how != "mode=ro":
                raise


def texts(content, kinds=("text", "input_text", "output_text")) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n\n".join(str(b.get("text") or "") for b in content if isinstance(b, dict) and b.get("type") in kinds)
    return ""


class Reader:
    """Where one CLI keeps its sessions, and how one is read."""

    def usual(self) -> Path:
        """The folder of the CLI's usual login."""
        raise NotImplementedError

    def files(self, folder: Path) -> list[Path]:
        """Its session files in one login folder."""
        raise NotImplementedError

    def read(self, path: Path) -> Past:
        raise NotImplementedError

    def carry(self, path: Path, home: Path) -> None:
        """Copy a session into `home`, the folder of OpenTeam, for a CLI that OpenTeam runs with a folder of its own. The original stays."""

    def problem(self, path: Path) -> str | None:
        size = path.stat().st_size
        return f"It is too large to read here ({size // 1024 // 1024} MB)." if size > BIGGEST else None

    @staticmethod
    def glob(folder: Path, pattern: str) -> list[Path]:
        try:
            return [p for p in folder.glob(pattern) if p.is_file() and not p.is_symlink()]
        except OSError:
            return []


# ---- Claude Code: <login>/projects/<folder name>/<session id>.jsonl ------------------------------------------------------------

CLAUDE_SAID_BY_IT = re.compile(r"\A\s*<(local-command-stdout|local-command-stderr|local-command-caveat|system-reminder|bash-stdout|bash-stderr|user-prompt-submit-hook)>")
CLAUDE_COMMAND = re.compile(r"<command-name>\s*(\S+)\s*</command-name>(?:.*?<command-args>(.*?)</command-args>)?", re.S)


class ClaudeSessions(Reader):
    def usual(self):
        return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")

    def files(self, folder):
        return self.glob(folder / "projects", "*/*.jsonl")

    def read(self, path):
        past = Past(id=path.stem)
        named = {}
        for r in records(path):
            kind, at = r.get("type"), moment(r.get("timestamp"))
            if kind in ("custom-title", "ai-title", "summary"):
                named.setdefault(kind, str(r.get("customTitle") or r.get("aiTitle") or r.get("summary") or ""))
                continue
            if kind not in ("user", "assistant") or r.get("isSidechain"):
                continue
            past.seen(at)
            past.folder = past.folder or (str(r["cwd"]) if r.get("cwd") else None)
            past.branch = str(r["gitBranch"]) if r.get("gitBranch") and r["gitBranch"] != "HEAD" else past.branch
            message = r.get("message") if isinstance(r.get("message"), dict) else {}
            content = message.get("content")
            if kind == "assistant":
                past.model = str(message.get("model")) if message.get("model") and not str(message["model"]).startswith("<") else past.model
                past.add("agent", texts(content), at)
                for block in content if isinstance(content, list) else ():
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        past.add("tools", did(past.folder, block.get("name") or "tool", block.get("input")), at)
            elif not (r.get("isMeta") or r.get("isCompactSummary")):
                text = texts(content)
                command = CLAUDE_COMMAND.search(text)
                if command:
                    text = f"{command[1]} {command[2] or ''}".strip()
                elif CLAUDE_SAID_BY_IT.match(text):
                    continue
                past.add("person", text, at)
        title = named.get("custom-title") or named.get("ai-title") or named.get("summary")
        past.title = line(title, 120) if title else past.title
        return past


# ---- Codex: <CODEX_HOME>/sessions/YYYY/MM/DD/rollout-<time>-<id>.jsonl ------------------------------------------------------

CODEX_ID = re.compile(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})(?:_[0-9a-f-]{36})?\.jsonl$")
CODEX_OWN = re.compile(r"\A\s*(<(environment_context|user_instructions|user_shell_command|turn_aborted|INSTRUCTIONS)>|# AGENTS\.md instructions)")
CODEX_COMMANDS = ("shell", "local_shell", "exec_command", "container.exec", "shell_command")


class CodexSessions(Reader):
    def usual(self):
        return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")

    def files(self, folder):
        return self.glob(folder / "sessions", "**/rollout-*.jsonl") + self.glob(folder / "archived_sessions", "rollout-*.jsonl")

    def read(self, path):
        found = CODEX_ID.search(path.name)
        past = Past(id=found[1] if found else "")
        for r in records(path):
            kind, at = r.get("type"), moment(r.get("timestamp"))
            body = r.get("payload") if isinstance(r.get("payload"), dict) else {}
            if kind == "session_meta":
                past.id = str(body.get("id") or past.id)
                past.folder = past.folder or (str(body["cwd"]) if body.get("cwd") else None)
                git = body.get("git") if isinstance(body.get("git"), dict) else {}
                past.branch = str(git["branch"]) if git.get("branch") else past.branch
                past.seen(moment(body.get("timestamp")) or at)
            elif kind == "turn_context":
                past.model = str(body["model"]) if body.get("model") else past.model
                past.folder = past.folder or (str(body["cwd"]) if body.get("cwd") else None)
            elif kind == "response_item":
                past.seen(at)
                self.item(past, body, at)
        if not past.id:
            raise Unreadable("It names no session.")
        return past

    def item(self, past: Past, body: dict, at) -> None:
        kind = body.get("type")
        if kind == "message":
            text = texts(body.get("content"))
            if body.get("role") == "assistant":
                past.add("agent", text, at)
            elif body.get("role") == "user" and not CODEX_OWN.match(text):
                past.add("person", text, at)
        elif kind in ("function_call", "custom_tool_call", "local_shell_call"):
            name = str(body.get("name") or ("shell" if kind == "local_shell_call" else "tool"))
            given = body.get("arguments") or body.get("input") or body.get("action") or {}
            if isinstance(given, str):
                try:
                    given = json.loads(given)
                except ValueError:
                    given = {"patch": given} if name == "apply_patch" else {"input": given}
            given = given if isinstance(given, dict) else {}
            if name in CODEX_COMMANDS or kind == "local_shell_call":
                command = given.get("command") or given.get("cmd") or ""
                command = command[-1] if isinstance(command, list) and command[:2] in (["bash", "-lc"], ["zsh", "-lc"], ["sh", "-c"]) else command
                past.add("tools", f"Ran {line(' '.join(command) if isinstance(command, list) else command, 160)}", at)
            elif name == "apply_patch":
                files = re.findall(r"^\*\*\* (?:Update|Add|Delete) File: (.+)$", str(given.get("patch") or given.get("input") or ""), re.M)
                past.add("tools", f"Changed {', '.join(line(f, 80) for f in files[:4]) or 'files'}", at)
            else:
                past.add("tools", did(past.folder, name, given), at)


# ---- Antigravity CLI: ~/.gemini/antigravity-cli/brain/<conversation>/.system_generated/logs/transcript.jsonl ---------------------

AGY_REQUEST = re.compile(r"<USER_REQUEST>(.*?)(?:</USER_REQUEST>|\Z)", re.S)


class AntigravitySessions(Reader):
    def __init__(self):
        self._folders: dict[Path, tuple[float, dict]] = {}

    def usual(self):
        return Path.home() / ".gemini" / "antigravity-cli"

    def files(self, folder):
        found = []
        for logs in self.glob(folder / "brain", "*/.system_generated/logs/transcript*.jsonl"):
            if logs.name == "transcript.jsonl" or (logs.name == "transcript_full.jsonl" and not logs.with_name("transcript.jsonl").is_file()):
                found.append(logs)
        return found

    def where(self, root: Path) -> dict:
        """Which folder each conversation worked in, from the CLI's own lists: that of its conversations, and that of prompts, which not
        every version writes. Of both only the number of the conversation and its folder are taken. Read again when one of them changed."""
        lists = root / "conversation_summaries.db", root / "history.jsonl"
        stamps = tuple(file.stat().st_mtime if file.is_file() else None for file in (*lists, Path(f"{lists[0]}-wal")))
        if self._folders.get(root, (None,))[0] != stamps:
            self._folders[root] = (stamps, {**self._prompted(lists[1]), **self._listed(lists[0])})
        return self._folders[root][1]

    @staticmethod
    def _prompted(file: Path) -> dict:
        if not file.is_file() or file.stat().st_size > 32 * 1024 * 1024:
            return {}
        return {r["conversationId"]: r["workspace"] for r in records(file)
                if isinstance(r.get("conversationId"), str) and isinstance(r.get("workspace"), str) and r["workspace"].startswith("/")}

    @staticmethod
    def _listed(file: Path) -> dict:
        if not file.is_file():
            return {}
        try:
            rows = looking(file, lambda db: db.execute("SELECT conversation_id, workspace_uris FROM conversation_summaries").fetchall())
        except sqlite3.Error:
            return {}
        found = {}
        for ident, places in rows:
            with contextlib.suppress(ValueError, TypeError, IndexError, AttributeError):
                place = urlsplit(json.loads(places)[0])
                if place.scheme == "file" and place.path.startswith("/"):
                    found[ident] = unquote(place.path)
        return found

    def carry(self, path, home):
        """OpenTeam runs this CLI in a folder of its own, where it does not find what was begun in a terminal."""
        root, ident = path.parents[4], path.parents[2].name
        kept, wanted = root / "conversations" / f"{ident}.db", home / "antigravity" / "antigravity-cli" / "conversations" / f"{ident}.db"
        if wanted.exists() or not kept.is_file():
            return
        shutil.copytree(path.parents[2], home / "antigravity" / "antigravity-cli" / "brain" / ident, symlinks=True, dirs_exist_ok=True)
        wanted.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        half = wanted.with_suffix(".part")
        half.unlink(missing_ok=True)
        with contextlib.closing(sqlite3.connect(half)) as copy:
            looking(kept, lambda db: db.backup(copy))
        half.chmod(0o600)
        half.replace(wanted)

    def read(self, path):
        conversation = path.parents[2]
        past = Past(id=conversation.name, folder=self.where(conversation.parents[1]).get(conversation.name))
        for r in records(path):
            at, source, kind, content = moment(r.get("created_at")), r.get("source"), r.get("type"), r.get("content")
            content = content if isinstance(content, str) else ""      # a step may hold only calls of tools
            past.seen(at)
            if source in ("USER_EXPLICIT", "USER") and kind in ("USER_INPUT", "REQUEST"):
                found = AGY_REQUEST.search(content)
                past.add("person", found[1] if found else content, at)
            elif source == "MODEL" and kind == "PLANNER_RESPONSE":
                past.model = r["model"] if isinstance(r.get("model"), str) else past.model
                past.add("agent", content, at)
                for call in r.get("tool_calls") or []:
                    if isinstance(call, dict):
                        past.add("tools", did(past.folder, call.get("name") or "tool", self._given(call.get("args"))), at)
        return past

    @staticmethod
    def _given(args) -> dict:
        """What a tool was given: each value is JSON inside a string. A path goes by the name that the other CLIs use."""
        out = {}
        for key, value in (args.items() if isinstance(args, dict) else ()):
            with contextlib.suppress(ValueError, TypeError):
                value = json.loads(value)
            out["path" if key == "Path" else key] = value
        return out
