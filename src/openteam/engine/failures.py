"""Why a turn or a piece of work did not end well, in a few named reasons, each with what a person can do about it.

The program's own words stay beside it: this only gives them a name. A failure that fits no reason has none, and is told as before.
"""
from __future__ import annotations

import re

from ..agents.adapters.base import classify

# key: (what happened, what to do). Words of docs/guide.md and the page.
REASONS = {
    "auth": ("It is not signed in.", "Sign in again under Settings > Accounts, then send your message again."),
    "quota": ("The limit is used up.", "Wait until it has room again, or choose another account or model for this member."),
    "capacity": ("The service is too busy.", "This usually passes. Send your message again in a few minutes."),
    "network": ("The connection to the service broke.", "Check the internet connection, then send your message again."),
    "filter": ("The service did not want to answer this.", "Say it in other words, or choose another model."),
    "model": ("This model is not available.", "Choose another model for this member."),
    "context": ("The conversation is too long for this model.", "Start a new conversation, or choose a model that holds more."),
    "program": ("The program is not on this computer.", "Install it under Team > Agents, or choose another member."),
    "timeout": ("It ran out of time.", "Ask for a smaller step, or send your message again."),
    "stalled": ("Nothing new came from it for a long time.", "It may have stopped working. Send your message again, and if that happens again, choose another model."),
}

# After quota and auth, which the program's own error already names: the first that fits.
PATTERNS = (
    ("program", r"could not start \S+: .{0,80}(no such file|not found|permission denied|exec format)|command not found|is not installed|cannot be found on this computer"),
    ("context", r"prompt is too long|ran out of room in the model|exceeds? the context window|context.length.exceeded|maximum context length|context window (is|was) (full|exceeded)"),
    ("model", r"model_not_found|model .{0,60}(not found|does not exist|is not available|not supported|has been (retired|deprecated))|"
              r"may not exist or you may not have access|not have access to (the )?(\S+ )?model|unknown model|invalid model"),
    ("filter", r"content.{0,20}(filter|polic)|usage polic|safety (system|filter|setting)|moderation|flagged as|blocked by .{0,30}(polic|filter|safety)"),
    ("network", r"connection (\w+ )?(reset|refused|closed|lost|error|failed|aborted|timed out)|network (error|is unreachable)|stream disconnected|fetch failed|"
                r"ECONN\w+|ENOTFOUND|EAI_AGAIN|ETIMEDOUT|could not resolve|getaddrinfo|no route to host|offline"),
    ("capacity", r"overloaded|temporarily limiting requests|at capacity|high demand|temporarily unavailable|service unavailable|bad gateway|"
                 r"gateway time.?out|internal server error|\b(?:500|502|503|504|529)\b"),
)
COMPILED = tuple((key, re.compile(pattern, re.I)) for key, pattern in PATTERNS)


def reason(state: str, error: str | None) -> str | None:
    """The key of the reason, or None where there is none that fits: it was stopped, or ended well, or the words say too little."""
    if state in ("done", "cancelled", "interrupted", "queued", "running", "needs_input") or not error:
        return None
    if state == "timeout":
        return "stalled" if re.search(r"nothing new came", error) else "timeout"
    if (kind := classify(error)) != "failed":
        return kind
    return next((key for key, pattern in COMPILED if pattern.search(error)), None)


def named(state: str, error: str | None) -> dict | None:
    """{"reason", "says", "next"} for the page, the chat apps and the member's own page."""
    key = reason(state, error)
    return {"reason": key, "says": REASONS[key][0], "next": REASONS[key][1]} if key else None


def why(row: dict) -> dict:
    """What to add to a run or a turn that is read back: {"why": ...} when its failure has a reason."""
    found = named(row["state"], row["error"])
    return {"why": found} if found else {}
