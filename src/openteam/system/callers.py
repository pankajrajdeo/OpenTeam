"""Who calls an operation, what an operation says when it refuses, and the checks of what was given. Every package may use this; it uses none."""
from __future__ import annotations

from dataclasses import dataclass

MAX_TEXT = 100_000        # one request or message


class Refused(Exception):
    """An answer the caller can act on: what was wrong, what is allowed, what to do next."""

    def __init__(self, code: str, message: str, status: int = 400, allowed=None, next: str | None = None, field: str | None = None, more: dict | None = None):
        super().__init__(message)
        self.code, self.message, self.status, self.allowed, self.next = code, message, status, allowed, next
        self.field = field           # the field of a form it is about; the page marks it
        self.more = more or {}       # what the page needs to offer a way on, such as the file as it is now

    def body(self) -> dict:
        out = {**self.more, "code": self.code, "message": self.message}
        if self.allowed is not None:
            out["allowed"] = list(self.allowed)
        if self.next:
            out["next"] = self.next
        if self.field:
            out["field"] = self.field
        return out


NOT_A_SEAT = {"human", "coordinator", "lead", "openteam", "all"}
NAMES = NOT_A_SEAT | {"team", "group", "crew", "project", "channel", "here", "everyone", "gemini", "agy", "openai", "anthropic"}      # no member, group or agent is called so


def refuse(code: str, message: str, status: int = 400, **more) -> Refused:
    return Refused(code, message, status, **more)


@dataclass(frozen=True)
class Principal:
    scope: str                  # owner | lead | seat | web | one of CHATS
    room: str | None = None     # lead and seat: the one turn the token was made for
    seat: str | None = None
    turn: int | None = None
    via: str = "api"            # "mcp" when a coding agent holds the owner token
    device: int | None = None   # web: the paired phone it is, if it is one

    @property
    def sender(self) -> str:
        if self.scope == "lead":
            return "lead"
        return "coordinator" if self.scope == "owner" and self.via == "mcp" else "human"


OWNER = Principal("owner")


def check_int(value, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise Refused("invalid", f"{name} must be a whole number from {low} to {high}.")
    return value


def called(name):
    """`@team` is how the lead is addressed. `@crew`, the older word, works too and is what is kept inside."""
    return "crew" if isinstance(name, str) and name.lower() == "team" else name


def shown_name(seat: str, lead: str = "The lead") -> str:
    """A member's name as a person reads it. `lead`: what the lead is called in this place."""
    return lead if seat == "lead" else seat[:1].upper() + seat[1:]


def check_text(value, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise Refused("invalid", f"{name} must be a text that is not empty.")
    if len(value) > MAX_TEXT:
        raise Refused("too_long", f"{name} has {len(value)} characters; the limit is {MAX_TEXT}.",
                      next="Put the material in a file in the working folder and name the file.")
    return value.strip()
