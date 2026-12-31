"""Two answers side by side: where they agree and where they differ, for "Check each other" with two members, begun on the page.

With its answer each member hands in the statements that it stands on (`claims`). In the checking round it says to each statement of
the other whether it is right (`compare`). Code joins the two, no model: what one wrote and the other found right is agreement, and what
either of them disputes is a difference. A list that cannot be read is no list: the page shows the text of that check instead.
"""
from __future__ import annotations

import json

from ..engine import prompts
from ..system.redact import redact

MOST = 8              # statements of one answer
CHARS = 400           # of one statement or reason
VERDICTS = ("agree", "differ", "changed")


def _line(value) -> str:
    return redact(" ".join(str(value or "").split()))[:CHARS]


def claims(raw) -> list[str] | None:
    """The statements of one answer, or None when it is not a list of them."""
    if not isinstance(raw, list) or not all(isinstance(c, str) for c in raw):
        return None
    out = [line for line in map(_line, raw) if line]
    return out if 0 < len(out) <= MOST else None


def compare(raw, mine: int, theirs: int) -> list[dict] | None:
    """What a member says to the statements of the other, which has `theirs` of them. One entry that makes no sense makes the list
    unreadable: left out, it could be the one that disagrees."""
    if not isinstance(raw, list) or not raw:
        return None
    out: dict[int, dict] = {}
    for one in raw:
        claim, own, verdict = (one.get(k) for k in ("claim", "mine", "verdict")) if isinstance(one, dict) else (None, None, None)
        why = _line(one.get("why")) if isinstance(one, dict) else ""
        if (verdict not in VERDICTS or not isinstance(claim, int) or not 0 < claim <= theirs or own is not None and (not isinstance(own, int) or not 0 < own <= mine)
                or claim in out or verdict == "differ" and not why):
            return None
        out[claim] = {"claim": claim, "mine": own, "verdict": verdict, "why": why}
    return list(out.values())


def join(names: list[str], said: dict[str, list[str]], checked: dict[str, list[dict]]) -> dict:
    """`said`: the statements of each; `checked`: what each says to those of the other. Statements about the same thing become one row."""
    other = {names[0]: names[1], names[1]: names[0]}
    of: dict[tuple, tuple] = {}

    def root(x):
        while of.setdefault(x, x) != x:
            x = of[x]
        return x

    entries = [(name, one) for name in names for one in checked.get(name) or ()]
    for name, one in entries:
        theirs = (other[name], one["claim"])
        root(theirs)
        if one["mine"]:
            of[root((name, one["mine"]))] = root(theirs)
    rows: dict[tuple, list] = {}
    for name, one in entries:
        rows.setdefault(root((other[name], one["claim"])), []).append((name, one))
    place = lambda key: min((names.index(n), i) for n, i in of if root((n, i)) == key)
    agree, differ = [], []
    for key in sorted(rows, key=place):
        row = rows[key]
        disputes, changed = ({n for n, o in row if o["verdict"] == word} for word in ("differ", "changed"))
        gave_in = next(iter(changed)) if len(changed) == 1 and not changed & disputes else None
        if (disputes or changed) and not gave_in:
            side = lambda n: {"text": " ".join(said[n][i - 1] for m, i in sorted(of) if m == n and root((m, i)) == key),
                              "why": " ".join(o["why"] for m, o in row if m == n and o["verdict"] == "differ")}
            differ.append({"sides": {n: side(n) for n in names}})
        else:       # the words of the one, which the other found right
            name, one = next((n, o) for n, o in sorted(row, key=lambda r: names.index(r[0]), reverse=True) if not gave_in or o["verdict"] == "changed")
            agree.append({"text": said[other[name]][one["claim"] - 1], "changed": gave_in})
    return {"agree": agree, "differ": differ, "left": sum((n, i + 1) not in of for n in names for i in range(len(said[n]))) if entries else 0}


def lines(found: dict, title=lambda name: name) -> str:
    """The same as text: for a file, and for the lead."""
    out = []
    if found["agree"]:
        out += ["**They agree on**\n" + "\n".join(f"- {row['text']}" + (f" ({title(row['changed'])} thought otherwise before the check.)" if row["changed"] else "") for row in found["agree"])]
    if found["differ"]:
        out += ["**They differ on**\n" + "\n".join("- " + "\n  ".join(
            f"{title(n)}: {' '.join(filter(None, [s['text'], s['why'] and (f'Why: ' if s['text'] else '') + s['why']])) or 'does not agree.'}" for n, s in row["sides"].items()) for row in found["differ"])]
    elif found["agree"]:
        out += ["They found no difference."]
    return "\n\n".join(out + ([f"{found['left']} {'statement was' if found['left'] == 1 else 'statements were'} not compared."] if found["left"] else []))


# ---- what a run holds. `core` gives the rows -----------------------------------------------------------

def pair(run: dict, flow: dict | None) -> list[str] | None:
    """The two of a run in which two check each other."""
    names = run["seats"] if isinstance(run["seats"], list) else json.loads(run["seats"] or "[]")
    return names if flow and flow["way"] == "deliberation" and len(names) == 2 else None


def rounds(flow: dict) -> dict[str, int | None]:
    first = 2 if flow["ask_me"]["plan"] else 1
    return {"open": first, "settle": first + 1, **flow.get("rounds_of", {})}


def _handed(core, run: int, number: int, key: str) -> dict:
    rows = core.db.all("SELECT seat, submitted FROM turns WHERE run=? AND round=? AND kind IN ('round','inbox') AND state='done' ORDER BY id", run, number)
    return {r["seat"]: found for r in rows if (found := json.loads(r["submitted"] or "{}").get(key))}


def of_run(core, run: dict, flow: dict | None) -> dict | None:
    """For the page: which rounds hold the answers and the checks, whose check could be read, and what follows from them."""
    names = pair(run, flow)
    if not names:
        return None
    at = rounds(flow)
    said = _handed(core, run["id"], at["open"], "claims")
    read = _handed(core, run["id"], at["settle"], "compare") if len(said) == 2 else {}
    found = join(names, said, read) if read else {"agree": [], "differ": [], "left": 0}
    policy = run["policy"] if isinstance(run["policy"], dict) else json.loads(run["policy"])
    return {"names": names, "open": at["open"], "settle": at["settle"], "asked": policy["door"] == "web", "read": [n for n in names if n in read], **found}


def expects(core, turn: dict) -> dict | None:
    """What this turn is to hand in beside its answer: {"claims"} or {"mine", "theirs", "other"}; None where nobody lays two answers side by side."""
    run = core._run(turn["run"])
    names, phase = pair(run, run["flow"]), core.teams.phase(run, turn["seat"])
    if not names or run["policy"]["door"] != "web" or phase not in ("open", "settle"):
        return None
    other = next(n for n in names if n != turn["seat"])
    if phase == "open":
        return {"claims": True, "other": other}
    said = _handed(core, run["id"], rounds(run["flow"])["open"], "claims")
    return {"mine": said[turn["seat"]], "theirs": said[other], "other": other} if len(said) == 2 else None


def handed_in(core, turn: dict, given_claims, given_compare) -> dict:
    due = expects(core, turn)
    if not due:
        return {}
    key, value = ("claims", claims(given_claims)) if "claims" in due else ("compare", compare(given_compare, len(due["mine"]), len(due["theirs"])))
    return {key: value} if value else {}


# ---- what the prompts say ------------------------------------------------------------------------------

def told(core, turn: dict) -> str | None:
    due = expects(core, turn)
    if not due:
        return None
    if "claims" in due:
        return ("With your answer hand in `claims`: the two to five statements it stands on, the most important first. Each is one plain sentence that a person "
                "understands without the rest, and that can be right or wrong. Later they are set against those of the other answer.")
    numbered = lambda who, all_: f"{who}\n" + "\n".join(f"{i}. {c}" for i, c in enumerate(all_, 1))
    return (f"With your answer hand in `compare`: one entry for each statement of {due['other']} below that you could check. `claim` is its number, `mine` the number of your "
            "own statement about the same thing, if there is one. `verdict` is \"agree\" when it is right or says the same as you, \"differ\" when you still hold it to be "
            "wrong or hold something else, \"changed\" when you held something else before and now find theirs right. `why` is one plain sentence with your evidence. "
            "The person reads these lists beside the two answers. Never write \"agree\" where you have a doubt; what you could not check you leave out, and it is shown as "
            "not compared.\n\n" + prompts.frame("The statements", numbered(f"Of {due['other']}", due["theirs"]) + "\n\n" + numbered("Yours", due["mine"])))


def told_lead(core, run: dict) -> str | None:
    """The person sees the two answers and the list already, so the lead does not write them once more."""
    found = of_run(core, run, run["flow"])
    if not found or not found["asked"] or not found["read"]:
        return None
    return ("The person sees both answers side by side, and below them the list that follows. OpenTeam made it from what the two handed in. Do not repeat the answers or the "
            "list. Say in at most five sentences what follows for the question, and what the person has to decide. Where the two differ, say which one the evidence supports, "
            "or that it stays open. Do not call anything agreed that the list does not.\n\n" + prompts.frame("The list", lines(found)))
