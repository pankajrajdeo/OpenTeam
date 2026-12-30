"""Recognisable secrets, removed before storage and before anything is posted out."""
from __future__ import annotations

import re

_PATTERNS = [
    ("private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"),
    ("API key", r"\bsk-(?:ant-|proj-|svcacct-|or-)?[A-Za-z0-9_\-]{20,}"),
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"),
    ("GitLab token", r"\bglpat-[A-Za-z0-9_\-]{20,}"),
    ("Slack token", r"\bx(?:ox[abeoprs]|app)-[A-Za-z0-9\-]{10,}"),
    ("Slack webhook", r"https://hooks\.slack\.com/services/[A-Za-z0-9/]+"),
    ("AWS key id", r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    ("Google key", r"\bAIza[A-Za-z0-9_\-]{35}"),
    ("Google token", r"\bya29\.[A-Za-z0-9_\-.]{20,}"),
    ("Hugging Face token", r"\bhf_[A-Za-z0-9]{30,}"),
    ("package token", r"\b(?:npm_[A-Za-z0-9]{36}|pypi-[A-Za-z0-9_\-]{40,})"),
    ("payment key", r"\b[rs]k_live_[A-Za-z0-9]{20,}"),
    ("signed token", r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
    ("crewroom token", r"\bcrw_[A-Za-z0-9_\-]{30,}"),
]
_RULES = [(name, re.compile(pattern, re.S)) for name, pattern in _PATTERNS]
_BEARER = re.compile(r"(\bBearer\s+)([A-Za-z0-9_\-.=+/]{20,})", re.I)
_URL = re.compile(r"(\b[a-z][a-z0-9+.\-]*://[^\s:/@]+:)([^\s@/]{3,})(@)", re.I)
# A long value given to a name such as AWS_SECRET_ACCESS_KEY or "client_secret". Code that only
# mentions such a name (token = get_token()) has no quoted or random-looking value and is kept.
_NAMED = re.compile(r"((?:api_?key|secret|token|passwd|password|access_?key)[A-Za-z0-9_]*[\"']?\s*[:=]\s*)"
                    r"(?:([\"'])([^\s\"']{12,})\2|((?=[A-Za-z_\-+/=]*\d)[A-Za-z0-9_\-+/=]{20,}))", re.I)


def redact(text: str) -> str:
    if not text:
        return text
    for name, rule in _RULES:
        text = rule.sub(f"[{name} removed]", text)
    text = _BEARER.sub(r"\1[token removed]", text)
    text = _URL.sub(r"\1[password removed]\3", text)
    return _NAMED.sub(lambda m: m.group(1) + "[secret removed]", text)
