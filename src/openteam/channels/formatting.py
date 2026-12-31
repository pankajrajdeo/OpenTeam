"""The words of a chat message: Markdown cut to size, tables, the @names and project names in what a person wrote,
and a step or an action in plain words.
"""
import json
import re
import unicodedata

from ..agents import adapters
from ..system.callers import called

ALIASES = {alias: a.name for a in adapters.ADAPTERS.built_in.values() for alias in a.aliases}
CODE, CODE_LINES = 2500, 40     # of an action in a card; what is longer is allowed on the page only
VERBS = {"command": "Ran", "read": "Read", "edit": "Changed", "search": "Searched", "web": "Looked up", "agent": "Asked",
         "image": "Looked at"}
SAID = {"Read", "Ran", "Edited", "Changed", "Searched", "Looked", "Used", "Wrote", "Created", "Fetched", "Asked", "Deleted"}


def pages(text, style, part, most, width, cut, size=len):
    """Markdown to a list of messages: at most `most` of `part` characters, each with its code fences closed.
    `style(line, code)` writes one line in the way of the chat app, and `size` counts as it does."""
    parts, now, fence = [], "", False
    lines = [line[i:i + width] for line in text.strip().split("\n") for i in range(0, max(len(line), 1), width)]
    for line in lines:
        mark = line.lstrip().startswith("```")
        line = style("```" if mark and not fence else line, fence or mark)     # some apps would print the language name
        if size(now) + size(line) > part and now.strip("`\n"):
            parts.append(now + ("\n```" if fence else ""))
            now = "```" if fence else ""
        fence ^= mark
        now += ("\n" if now else "") + line
    parts.append(now + ("\n```" if fence else ""))
    if len(parts) > most:
        parts = parts[:most]
        parts[-1] += cut
    return parts


def split_tables(text):
    """Markdown as [("text", str) | ("table", rows)], the tables of code blocks left alone."""
    lines, out, plain, fence, i = text.split("\n"), [], [], False, 0

    def cells(line):
        return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]

    while i < len(lines):
        line = lines[i]
        fence ^= line.lstrip().startswith("```")
        rule = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if not fence and "|" in line and "|" in rule and "-" in rule and re.fullmatch(r"[|:\- ]+", rule):
            rows, i = [cells(line)], i + 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(cells(lines[i]))
                i += 1
            width = len(rows[0])
            rows = [[re.sub(r"\*\*|`", "", c) for c in (row + [""] * width)[:width]] for row in rows]
            if "\n".join(plain).strip():
                out.append(("text", "\n".join(plain)))
            out.append(("table", rows))
            plain = []
            continue
        plain.append(line)
        i += 1
    if "\n".join(plain).strip() or not out:
        out.append(("text", "\n".join(plain)))
    return out


def aligned(rows):
    """A table as a code block with columns under each other, for apps without tables."""
    widths = [max(len(row[n]) for row in rows) for n in range(len(rows[0]))]
    lines = ["  ".join(cell.ljust(w) for cell, w in zip(row, widths)).rstrip() for row in rows]
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "```\n" + "\n".join(lines) + "\n```"


def flat_tables(text):
    return "\n".join(part if kind == "text" else aligned(part) for kind, part in split_tables(text))


def visible(text):
    """Characters that hide or reorder text are written out, so that what is allowed is what is read."""
    def show(c):
        hidden = c not in "\n\t " and (unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Zl", "Zp", "Zs") or c in "\u115f\u1160\u3164\uffa0")
        return f"\u27e8U+{ord(c):04X}\u27e9" if hidden else c
    return "".join(map(show, text))


def short_line(text, most=90):
    text = " ".join(str(text).replace("`", "'").split())
    return text if len(text) <= most else text[:most - 1] + "\u2026"


def step_words(step):
    """One step in plain words: "Read price.py", "Ran pytest: failed"."""
    title, verb = short_line(step.get("title") or step["kind"]), VERBS.get(step["kind"], "Used")
    if title.split(" ", 1)[0] not in SAID:
        title = f"{verb} {title}"
    end = {"failed": ": failed", "denied": ": not allowed", "stopped": ": stopped", "running": " \u2026"}
    return title + end.get(step.get("state"), "")


def lasted(seconds):
    s = max(0, int(seconds))
    if s < 60:
        return f"{s} s"
    return f"{s // 60} min {s % 60} s" if s < 3600 else f"{s // 3600} h {s % 3600 // 60} min"


def count_of(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def action(approval):
    """(what would be done as text, whether all of it is there)"""
    detail = approval.get("detail") or {}
    body = detail.get("command") or ""
    if detail.get("diff"):
        body = "\n".join(filter(None, [str(detail.get("path") or ""), str(detail["diff"])]))
    if not body:
        rest = {k: v for k, v in detail.items() if k not in ("step", "edited", "hidden", "touches", "alarm", "fold", "does") and v}
        body = "\n".join(f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, indent=1)}" for k, v in rest.items())
    body = visible(str(body))
    whole = not detail.get("hidden") and not detail.get("secret") and len(body) <= CODE and body.count("\n") < CODE_LINES and not re.search(r"\[[^\]\n]{0,40} removed\]|characters left out", body)
    return "\n".join(body[:CODE].split("\n")[:CODE_LINES]), whole


def names_in(text):
    """The @names of a message, lower case. Addresses and paths such as me@site.org or @types/node do not count."""
    found = [n.lower() for n in re.findall(r"(?<![\w@./-])@([A-Za-z][\w-]*)(?![\w/@-]|\.\w)", text)]
    return list(dict.fromkeys(called(ALIASES.get(n, n)) for n in found))


def before_colon(text, names):
    """`name: task` with a known project name. Returns (project or None, task)."""
    head, _, rest = text.partition(":")
    name = next((n for n in names if head.strip().lower() == n.lower() and rest.strip()), None)
    return (name, rest.strip()) if name else (None, text)


def pick_project(text, names):
    """`name: task`, or a single known project name anywhere in the text. Returns (project or None, task)."""
    name, task = before_colon(text, names)
    if name:
        return name, task
    found = [n for n in names if re.search(rf"(?<![\w./-]){re.escape(n)}(?![\w/-]|\.\w)", text, re.I)]
    return (found[0] if len(found) == 1 else None), text
