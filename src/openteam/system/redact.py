"""Recognisable secrets, removed before storage and before anything is posted out."""
from __future__ import annotations

import json
import re
import threading
from itertools import groupby
from urllib.parse import quote, quote_plus

# The address that lets anybody post into a chat or start a flow: a key in itself.
_WEBHOOK = "|".join((
    r"https://hooks\.slack(?:-gov)?\.com/(?:services|triggers|workflows)/[A-Za-z0-9/]+",
    r"https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d{15,22}/[\w\-]{20,}",
    r"https://open\.(?:feishu\.cn|larksuite\.com)/open-apis/bot/(?:v2/)?hook/[0-9a-fA-F\-]{30,}",
    r"https://(?:[\w.\-]+\.webhook\.office\.com/webhookb2|outlook\.office\.com/webhook)/[\w@\-]+/IncomingWebhook/[\w\-]+/[\w\-]+",
    r"https://chat\.googleapis\.com/v1/spaces/[\w\-]+/messages\?[^\s\"'<>]*\bkey=[^\s\"'<>]+",
    r"https://[\w.\-]+\.(?:logic\.azure|api\.powerplatform)\.com(?::\d+)?/[^\s\"'<>`]{1,600}?[?&;]sig=[\w\-%+/=]{20,}",
    r"https://[\w.\-]+(?::\d+)?/hooks/(?=[a-z]*\d)[a-z0-9]{26}\b",         # Mattermost
))
# Keys of services that name their keys. Where the body is only letters and digits it needs a digit, so that a word after the prefix stays.
_VENDORS = "|".join((
    r"r8_(?=[A-Za-z]*\d)[A-Za-z0-9]{37}", r"ntn_(?=[A-Za-z]*\d)[A-Za-z0-9]{36,}", r"lin_api_(?=[A-Za-z]*\d)[A-Za-z0-9]{40}",
    r"pplx-(?=[A-Za-z]*\d)[A-Za-z0-9]{32,}", r"sb_secret_[\w\-]{22,}", r"sbp_[0-9a-f]{40}", r"do[opr]_v1_[0-9a-f]{64}",
    r"shp(?:at|ss|ca|pa|rt)_[0-9a-fA-F]{32}", r"sntry[su]_[A-Za-z0-9+/=_\-]{40,}",
    r"tskey-(?:api|auth|client|scim|webhook)-[A-Za-z0-9]{8,}(?:-[A-Za-z0-9]{16,})?",
    r"dp\.(?:ct|pt|sa|said|scim|audit|st)(?:\.[a-z0-9_\-]{2,35})?\.[A-Za-z0-9]{40,44}", r"ops_eyJ[A-Za-z0-9+/=_\-]{100,}",
    r"dapi[0-9a-f]{32}", r"PMAK-[0-9a-f]{24}-[0-9a-f]{34}", r"pscale_(?:tkn|pw|oauth)_[\w\-.]{32,}", r"fo1_[\w\-]{40,}",
    r"pul-[0-9a-f]{40}", r"ATATT3[A-Za-z0-9_\-=]{60,}", r"[A-Za-z0-9]{14}\.atlasv1\.[A-Za-z0-9_\-]{60,}",
))
_PATTERNS = [
    ("private key", r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----[A-Za-z0-9+/=\\\s:,\-]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----|(?=[^A-Za-z0-9+/=\\\s:,\-]|\Z))"),
    ("API key", r"\bsk-(?=[a-z_\-]*[A-Z0-9])(?:ant-|proj-|svcacct-|or-)?[A-Za-z0-9_\-]{20,}"),
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"),
    ("GitLab token", r"\b(?:glpat|gl(?:dt|rt|cbt|ptt|ft|imt|agent|oas|soat|ffct))-[A-Za-z0-9_\-]{20,}|\bGR1348941[\w\-]{20,}"),
    ("Slack token", r"\bx(?:ox[abeoprs]|app)-[A-Za-z0-9\-]{10,}"),
    ("chat webhook", _WEBHOOK),
    ("AWS key id", r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    ("Bedrock key", r"\b(?:ABSK|bedrock-api-key-)[A-Za-z0-9+/=]{40,}"),
    ("Google key", r"\bAIza[A-Za-z0-9_\-]{35}"),
    ("Google token", r"\bya29\.[A-Za-z0-9_\-.]{20,}"),
    ("Hugging Face token", r"\bhf_[A-Za-z0-9]{30,}"),
    ("package token", r"\b(?:npm_[A-Za-z0-9]{36}|pypi-[A-Za-z0-9_\-]{40,})"),
    ("payment key", r"\b(?:[rs]k_live|whsec)_[A-Za-z0-9]{20,}"),
    ("service token", r"\b(?:gsk_|xai-|dckr_pat_|hvs\.|GOCSPX-|SG\.)(?=[\w.\-]*\d)[\w.\-]{20,}"),
    ("signed token", r"\beyJ[A-Za-z0-9_\-]{6,}\.eyJ[A-Za-z0-9_\-]{6,}\.[A-Za-z0-9_\-]{10,}"),
    ("service key", rf"(?<![A-Za-z0-9])(?:{_VENDORS})"),
    ("Discord token", r"(?<![\w.\-])(?=[^\s]*\d)[MNO][A-Za-z0-9_\-]{23,25}\.[A-Za-z0-9_\-]{6}\.[A-Za-z0-9_\-]{27,38}(?![\w\-])"),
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


# ---- values that are known as secrets: what the person typed as a key, whatever it looks like ----------------------------
# A key that has no shape (a passphrase, an old internal token) is recognised only because it is known. Each place that holds
# keys tells `know` its values; they are removed in four spellings, longest first, before any shape is looked for.
MIN_KNOWN = 8                 # shorter values are ordinary words and numbers
_SECRET_NAME = re.compile(r"pass|secret|token|key|credential|auth|cookie|signature|bearer|private", re.I)
_NOT_ONE = re.compile(r"(?:url|uri|path|file|name|type|ref|id|endpoint)$", re.I)
_known: dict[str, tuple[str, ...]] = {}
_exact: re.Pattern | None = None
_lock = threading.Lock()


def _forms(value: str) -> set[str]:
    return {value, json.dumps(value)[1:-1], json.dumps(value, ensure_ascii=False)[1:-1], quote(value, safe=""), quote(value), quote_plus(value)}


def know(source: str, values) -> None:
    """The secret values that `source` holds now; what it gave before is forgotten. Nothing is stored: the daemon asks again."""
    global _exact
    kept = tuple(sorted({v for v in map(str, values) if len(v) >= MIN_KNOWN and v[0] not in "$<{[~/" and "\n" not in v}))
    with _lock:
        if _known.get(source, ()) == kept:
            return
        _known.pop(source, None)
        if kept:
            _known[source] = kept
        forms = sorted({f for values in _known.values() for v in values for f in _forms(v) if f}, key=lambda f: (-len(f), f))
        _exact = re.compile("|".join(map(re.escape, forms))) if forms else None


def know_named(source: str, pairs) -> None:
    """The same for a table of names and values (a dict, or a list of pairs) (an environment, the headers of a tool server): those named like a secret.
    The part after `Bearer ` or `Basic ` is the secret in a header."""
    found = []
    for name, value in (pairs.items() if isinstance(pairs, dict) else pairs or ()):
        if isinstance(value, str) and _SECRET_NAME.search(str(name)) and not _NOT_ONE.search(str(name)):
            found += [value, *([value.split(None, 1)[1]] if re.match(r"(?:Bearer|Basic|Token)\s+\S", value) else [])]
    know(source, found)


def redact(text: str) -> str:
    if not text:
        return text
    if _exact:
        text = _exact.sub("[secret removed]", text)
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
    for rule, part in [(rule, 0) for rule in (_exact,) if rule] + [(rule, 0) for _, rule in _RULES] + [(rule, 1) for rule in (*(rule for _, rule in _CONTEXT), *_NAMED)]:
        for m in rule.finditer(text):
            start = m.end(1) if part else m.start()
            secret[start:m.end()] = [True] * (m.end() - start)
    out, at = [], 0
    for hidden, run in groupby(secret):
        end = at + len(list(run))
        out.append((text[at:end], hidden))
        at = end
    return out
