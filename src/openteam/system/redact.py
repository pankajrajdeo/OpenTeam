"""Recognisable secrets, removed before storage and before anything is posted out."""
from __future__ import annotations

import re
from itertools import groupby

_PATTERNS = [
    ("private key", r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----[A-Za-z0-9+/=\\\s:,\-]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----|(?=[^A-Za-z0-9+/=\\\s:,\-]|\Z))"),
    ("API key", r"\bsk-(?=[a-z_\-]*[A-Z0-9])(?:ant-|proj-|svcacct-|or-)?[A-Za-z0-9_\-]{20,}"),
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"),
    ("GitLab token", r"\bglpat-[A-Za-z0-9_\-]{20,}"),
    ("Slack token", r"\bx(?:ox[abeoprs]|app)-[A-Za-z0-9\-]{10,}"),
    ("Slack webhook", r"https://hooks\.slack\.com/services/[A-Za-z0-9/]+"),
    ("AWS key id", r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    ("Bedrock key", r"\b(?:ABSK|bedrock-api-key-)[A-Za-z0-9+/=]{40,}"),
    ("Google key", r"\bAIza[A-Za-z0-9_\-]{35}"),
    ("Google token", r"\bya29\.[A-Za-z0-9_\-.]{20,}"),
    ("Hugging Face token", r"\bhf_[A-Za-z0-9]{30,}"),
    ("package token", r"\b(?:npm_[A-Za-z0-9]{36}|pypi-[A-Za-z0-9_\-]{40,})"),
    ("payment key", r"\b(?:[rs]k_live|whsec)_[A-Za-z0-9]{20,}"),
    ("service token", r"\b(?:gsk_|xai-|dckr_pat_|hvs\.|GOCSPX-|SG\.)(?=[\w.\-]*\d)[\w.\-]{20,}"),
    ("signed token", r"\beyJ[A-Za-z0-9_\-]{6,}\.eyJ[A-Za-z0-9_\-]{6,}\.[A-Za-z0-9_\-]{10,}"),
    ("Telegram token", r"(?<!\d)\d{6,12}:AA[A-Za-z0-9_\-]{30,}"),
    ("openteam token", r"\bcrw_[A-Za-z0-9_\-]{30,}"),
]
_RULES = [(name, re.compile(pattern, re.S)) for name, pattern in _PATTERNS]
# Secrets that only their surroundings give away: (what replaces the value, rule). The first group is kept.
_CONTEXT = [(word, re.compile(rule, re.I)) for word, rule in (
    ("token", r"(\bBearer\s+)[A-Za-z0-9_\-.=+/]{20,}"),
    ("credentials", r"(\bAuthorization[\"']?\s*[:=]\s*[\"']?(?:Basic|Bearer|Token)\s+)(?![$<{])[^\s\"'\[]{6,}"),
    ("cookie", r"(\b(?:Set-)?Cookie[\"']?\s*:\s*[\"']?)[\w.\-]+=[^\s;\"']{8,}[^\n\"']*"),
    ("signature", r"([?&](?:sig|X-Amz-Signature|X-Goog-Signature)=)[A-Za-z0-9%+/=]{16,}"),
    ("password", r"(\bcurl\b[^\n]{0,300}?\s(?:-u|--user)[ =]?[\"']?[^\s:\"']+:)[^\s\"'\[]+"),
    ("password", r"(\b[a-z][a-z0-9+.\-]{0,20}://[^\s:/@]*:)[^\s@/\[]{3,}(?=@)"),
    # A value after a flag of a command: --password x, --api-key=x, --client-secret "x". A variable or a placeholder stays.
    ("secret", r"((?:^|\s)--?(?:[a-z0-9]+-)*(?:password|passwd|passphrase|pass|api-?key|secret|token|access-key|secret-key)[ =][\"']?)(?![$<{%])(?=[^\s\"']*[\d!@#$%^&*])[^\s\"']{8,}"),
    ("password", r"(\b(?:mysql|mariadb|mysqldump|mysqladmin)\b[^\n]{0,200}?\s-p)(?![$<{[])[^\s\"']{4,}"),
)]
# A value given to a name such as AWS_SECRET_ACCESS_KEY, "client_secret" or DB_PASSWORD. Code that only mentions
# such a name (token = get_token(), max_tokens = 4096) has no quoted or random-looking value and is kept.
_AFTER = r"(?:_(?!(?:url|uri|env|path|file|name|type|header|field|endpoint|ref|id)\b)[A-Za-z0-9_]{1,40})?\\?[\"']?\s*[:=]\s*)"
_NAMED = [re.compile(rule, re.I) for rule in (
    r"((?:passwd|password|passphrase)" + _AFTER + r"(?:\"[^\"\n]{8,}\"|'[^'\n]{8,}'|"
    r"(?=[^\s\"'(){}\[\],;]*[\d!@#$%^&*])[^\s\"'(){}\[\],;]{8,}(?![\w(]))",
    r"((?:api[_-]?key|secret|token|(?:access|account|secret)[_-]?key)" + _AFTER +
    r"(?:(\\?[\"'])[^\s\"'\\]{12,}\2|(?=[A-Za-z_\-+/=]*\d)[A-Za-z0-9_\-+/=]{20,})")]


def redact(text: str) -> str:
    if not text:
        return text
    for name, rule in _RULES:
        text = rule.sub(f"[{name} removed]", text)
    for word, rule in _CONTEXT:
        text = rule.sub(rf"\1[{word} removed]", text)
    for rule in _NAMED:
        text = rule.sub(r"\1[secret removed]", text)
    return text


def marked(text: str) -> list[tuple[str, bool]]:
    """The whole text in pieces: (piece, would it be removed as a secret). For the person at the computer only."""
    secret = [False] * len(text)
    for rule, part in [(rule, 0) for _, rule in _RULES] + [(rule, 1) for rule in (*(rule for _, rule in _CONTEXT), *_NAMED)]:
        for m in rule.finditer(text):
            start = m.end(1) if part else m.start()
            secret[start:m.end()] = [True] * (m.end() - start)
    out, at = [], 0
    for hidden, run in groupby(secret):
        end = at + len(list(run))
        out.append((text[at:end], hidden))
        at = end
    return out
