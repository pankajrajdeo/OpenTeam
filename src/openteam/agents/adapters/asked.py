"""A question of a tool server to the person (MCP elicitation), as one question with choices or one field to write in.

Only that is shown. A longer form, a link to open and a password are refused, with a sentence that tells the agent why."""
from __future__ import annotations

import re

SKIP = "No answer"
SECRET = re.compile(r"pass(word|phrase|code)|secret|\btoken\b|api.?key|credential|\bpin\b", re.I)
FEW = 6     # so many choices are shown as buttons, more only as words


def as_question(server: str, asked: dict) -> tuple[str, dict | None]:
    """(the words for the person, the answers it can have: {"what the person writes": content}), where None as a key stands for any
    words of the person; or (why it cannot be put to the person, None). `asked` has `message`, `mode` and `schema`."""
    if asked.get("mode") == "url":
        return f"{server} wants the person to open a link. OpenTeam opens no links for a tool server. Tell the person what {server} needs, and go on without it.", None
    fields = (asked.get("schema") or {}).get("properties") or {}
    words = f"The tool server {server} asks: {asked.get('message') or ''}".strip()
    if not fields:
        return words, {"Yes": {}, "No": None}
    [(name, field), *more] = fields.items()
    kind, label = (field or {}).get("type"), str((field or {}).get("title") or name)
    if SECRET.search(f"{name} {label} {field.get('description') or ''} {asked.get('message') or ''}"):
        return f"{server} asks for something that looks like a password or a key. That does not belong into a conversation: the person sets it under Tools > Services.", None
    if more or kind not in ("boolean", "string", "number", "integer"):
        return f"{server} shows a form that OpenTeam cannot show to the person. Ask the person yourself for what is needed, and give it to the tool if it takes it.", None
    words += "\n\n" + ": ".join(filter(None, [label, field.get("description")]))
    if kind == "boolean":
        return words, {"Yes": {name: True}, "No": {name: False}, SKIP: None}
    named = field.get("oneOf") or [{"const": v, "title": t} for v, t in zip(field.get("enum") or [], field.get("enumNames") or field.get("enum") or [])]
    if len(named) > FEW:
        words += "\n\nChoices: " + ", ".join(str(o.get("title") or o.get("const")) for o in named)
    if named:
        return words, {**{str(o.get("title") or o.get("const")): {name: o.get("const")} for o in named}, SKIP: None}
    return words, {None: (name, kind), SKIP: None}


def choices(answers: dict) -> list[str]:
    """The buttons."""
    found = [a for a in answers if a is not None]
    return found if len(found) <= FEW + 1 else [SKIP]


def chosen(answers: dict, said: str) -> tuple[bool, dict | None]:
    """(does what the person wrote fit, the content for the tool server; None: the person did not want to answer)."""
    said, names = said.strip(), [a for a in answers if a is not None]
    if said.isdigit() and None not in answers and said not in names and 0 < int(said) <= len(names):
        said = names[int(said) - 1]
    for name in names:
        if said.casefold() == name.casefold():
            return True, answers[name]
    if None not in answers:
        return False, None
    field, kind = answers[None]
    if kind == "string":
        return True, {field: said}
    try:
        return True, {field: int(said) if kind == "integer" else float(said.replace(",", "."))}
    except ValueError:
        return False, None
