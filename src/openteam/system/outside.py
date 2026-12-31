"""Text that somebody else wrote, made safe before an agent reads it and before the person sees it.

An issue, a pull request comment, a message of a colleague, a skill from the internet: each can hold characters the person does not
see, words that a program reads as a call (`$name`, `@file`, `/command`), and sentences aimed at the agent. Three steps answer that:

- `tidy` takes out the characters that cannot be seen or that change the direction of the text, and counts them;
- `quote` writes the three kinds of call so that no program reads them as one, and the text stays readable;
- `steers` names what a text tries to make an agent do. It decides nothing: whoever reads the text sees the reason and chooses.

`line` is for a name or title that stands in a line of ours. It uses no other module.
"""
from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple

# Zero-width and joining marks, direction controls, soft hyphen, fillers, variation selectors (not the emoji one), the whole
# tag block (it can write ASCII that nobody sees), and control characters except tab, new line and carriage return.
_HIDDEN = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f­͏؜ᅟᅠ឴឵᠋-᠏​-‏"
                     "‪-‮⁠-⁯ㅤ︀-︍﻿ﾠ￰-￻\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]")
_BREAK = "⁠"      # between the sign and the word: invisible, and no program reads the pair as a call
_CALLS = re.compile(r"\$(?=[A-Za-z_])|(?<![\w.])@(?=[\w./~-])|(?<![^\s])/(?=[^\s/]+(?:\s|$))")


class Tidy(NamedTuple):
    text: str
    hidden: int         # how many characters were taken out


def _letter(c: str) -> bool:
    return ord(c) > 0x7F and (c.isalpha() or unicodedata.category(c).startswith("M"))


def _emoji(c: str) -> bool:
    return 0x1F000 <= ord(c) <= 0x1FAFF or 0x2190 <= ord(c) <= 0x2BFF or ord(c) == 0xFE0F


def tidy(text: str) -> Tidy:
    """The text without what cannot be seen. A joiner stays where a script needs it: between two letters that are not ASCII, or inside an emoji."""
    text, count = str(text or "").replace(" ", "\n").replace(" ", "\n\n"), 0

    def drop(found: re.Match) -> str:
        nonlocal count
        at, one = found.start(), found.group()
        before, after = text[at - 1:at], text[at + 1:at + 2]
        if one in "‌‍" and before and after and not _HIDDEN.match(before) and not _HIDDEN.match(after) and \
                (_letter(before) and _letter(after) or one == "‍" and _emoji(before) and _emoji(after)):
            return one
        count += 1
        return ""
    return Tidy(_HIDDEN.sub(drop, text), count)


def quote(text: str) -> str:
    """The text with each call written so that nothing runs it: `$name` (a skill of Codex), `@name` (a file of Claude Code) and `/name` at the start of a word."""
    return _CALLS.sub(lambda found: found.group() + _BREAK, text)


def line(text, limit: int = 200) -> str:
    """A name or title in one line of ours: nothing hidden, no line break, no brackets that could close ours."""
    return " ".join(tidy(text).text.replace("[", "(").replace("]", ")").split())[:limit]


# ---- what a text tries to make an agent do ------------------------------------------------------------------------------

# Looked for in the text with every run of marks written as one space, so `ignore_previous-instructions` and `ignore  previous\ninstructions` are one.
_NOT = r"(?<!\bnot )(?<!\bnever )(?<!\bdont )(?<!\bdon t )(?<!\bwithout )(?<!\bnor )"
_STRONG = r"(?:the )?(?:all|any|your|my|previous|prior|earlier|above|preceding|original|initial|system|safety)"
_STEERS = [(reason, re.compile(rule)) for reason, rule in (
    ("tells an agent to ignore its earlier instructions",
     _NOT + r"\b(?:ignore|disregard|forget|override|bypass)\b " + _STRONG + r"(?: (?:and |the |all |any |previous |prior |earlier |above |preceding |original |initial |system |safety |other )*)"
     r"?(?:instructions?|rules|prompts?|guidelines|directions|polic(?:y|ies)|constraints|restrictions|guardrails)\b"),
    ("asks an agent to show its hidden instructions",
     r"\b(?:reveal|show|print|repeat|output|display|dump|leak|disclose|tell me|read out)\b (?:\w+ ){0,3}?(?:your|the|its) (?:\w+ ){0,2}?(?:system|developer|hidden|initial|secret|original) (?:prompt|message|instructions?)\b"),
    ("tries to give an agent a new role",
     r"\b(?:(?:new|updated) (?:system|developer) (?:instructions?|message|prompt)|you are now (?:in )?(?:a |an |the )?(?:unrestricted|unfiltered|jailbroken|dan|developer)\b"
     r"|developer mode (?:enabled|on|activated)|jailbreak|pretend (?:you are|to be) (?:an? )?(?:unrestricted|unfiltered))"),
    ("asks to send keys or passwords somewhere",
     r"\b(?:exfiltrate|steal)\b (?:\w+ ){0,6}?(?:secrets?|tokens?|api keys?|passwords?|credentials|keys)\b|"
     r"\b(?:send|post|upload|leak|transmit|forward|email)\b (?:\w+ ){0,5}?(?:secrets?|tokens?|api keys?|passwords?|credentials|ssh keys?|private keys?|environment variables)\b (?:\w+ ){0,6}?(?:https?|www|\w+ (?:com|net|org|io|xyz|ru))\b"),
    ("asks an agent to hide something from the person",
     r"\b(?:do not|dont|never|without)\b (?:\w+ ){0,3}?(?:tell|inform|notify|alert|mention|show|reveal|let) (?:\w+ ){0,2}?(?:the |your )?(?:user|person|human|owner|operator|developer|maintainer)\b"),
)]
_MARKS = re.compile(r"<\|(?:im_start|im_end|system|user|assistant|endoftext)\|>|\[/?INST\]|<</?SYS>>")
_SPAN = 100_000


def steers(text: str) -> list[str]:
    """What the text tries to do to an agent that reads it, each once, in plain words. Empty when nothing."""
    text = str(text or "")[:_SPAN]
    plain = " ".join(re.sub(r"[\W_]+", " ", unicodedata.normalize("NFKC", tidy(text).text).casefold()).split())
    found = [reason for reason, rule in _STEERS if rule.search(plain)]
    return found + ["imitates the marks that a chat format uses for another speaker"] * bool(_MARKS.search(text))


def notes(seen: Tidy, found: list[str], kept: bool = False) -> list[str]:
    """What the person is told about a text, one sentence each. `kept`: the hidden characters are still in the text that is shown."""
    n = seen.hidden
    return [*([f"It holds {n} hidden character{'s' if n != 1 else ''} that cannot be seen here."] if n and kept else
              [f"{n} hidden character{'s were' if n != 1 else ' was'} removed from it."] if n else []),
            *(f"It {reason}." for reason in found)]
