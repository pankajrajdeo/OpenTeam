"""The words of a question: cleaned, compared, and what an answer may name."""
from __future__ import annotations

import re
import time

from ...system.callers import Refused

TEXT = 4_000                          # of a question, a correction or an answer
ANSWER = 2_000                        # of a draft, so that the team reads all of it in one message before "ok"
PAGE = "OpenTeam page"
HUMAN = "The person asked for a person."
OPEN = ("queued", "running", "waiting")
STOP = set("the a an and or of to in on for is are was be do does did how what why when where which who it this that with my our your "
           "i we you can could should would not no yes from at as by if there here has have had will just get use".split())


ADDRESS = re.compile(r"""[a-z][a-z0-9+.\-]*://[^\s<>|"'`)\]]+ | [^\s<>|"'`()\[\]:/@]*@\w[\w.\-]* |
    (?:[\w\-]+\.)+[^\W\d_]{2,}(?::\d+)?(?:[/?\#][^\s<>|"'`)\]]*)?""", re.I | re.X)



def refuse(message, code="invalid", status=400, field=None):
    return Refused(code, message, status, field=field)


def line(text, most=200):
    text = " ".join(str(text or "").split())
    return text if len(text) <= most else text[:most - 1] + "\u2026"


def words(text):
    return {w for w in re.findall(r"[a-z0-9_]{2,}", str(text).lower()) if w not in STOP}


def day(at) -> str:
    t = time.localtime(at)
    return f"{t.tm_mday} {time.strftime('%B', t)}" + ("" if t.tm_year == time.localtime().tm_year else f" {t.tm_year}")


def addresses(text) -> set[str]:
    """The links, web addresses, mail addresses and @names in a text."""
    return {re.sub(r"^https?://(www\.)?", "", a.lower()).rstrip(".,;:!?*_~/") for a in ADDRESS.findall(text)}
