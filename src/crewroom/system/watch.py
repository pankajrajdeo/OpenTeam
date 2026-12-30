"""`crewroom watch`: a conversation in the terminal while it is at work, with every member, its sub-agents and what each does now.

It only looks. Questions and approvals are answered on the page or in the chat app; the last line says when one waits.
"""
from __future__ import annotations

import shutil
import sys
import time

MARK = {"running": "●", "queued": "○", "done": "✓", "failed": "✗", "denied": "✗", "timeout": "✗", "lost": "✗", "needs_input": "?",
        "cancelled": "■", "stopped": "■", "interrupted": "■"}
COLOUR = {"●": "36", "✓": "32", "✗": "31", "?": "33", "○": "2", "■": "2"}
WORDS = {"needs_input": "waits for you", "running": "at work", "queued": "waits for its turn", "lost": "lost"}
VERB = {"command": "runs", "read": "reads", "edit": "changes", "search": "looks for", "web": "on the web:", "tool": "uses", "image": "looks at",
        "think": "thinks:", "say": "says:", "plan": "plans"}
STEPS = 3            # steps shown under a member, beside its sub-agents


def lasted(start, end, now) -> str:
    if not start:
        return ""
    s = int(max(0, (end or now) - start))
    return f"{s // 3600}:{s % 3600 // 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


def tokens(count) -> str:
    return "" if not count else f"{count / 1000:.0f}k tokens" if count >= 1000 else f"{count} tokens"


def _step(step: dict, now: float) -> str:
    words = step["title"] if step["kind"] == "agent" else f"{VERB.get(step['kind'], '')} {step['title']}".strip()
    more = [step.get("model"), lasted(step["started"], step["ended"], now) if step["kind"] in ("agent", "command") else "", tokens(step.get("tokens"))]
    return f"{MARK.get(step['state'], ' ')} {words}" + "".join(f" · {m}" for m in more if m)


def _under(steps: list[dict], parent, front: str, now: float) -> list[str]:
    """The steps below one step or turn: all sub-agents, and the last few of the rest."""
    mine = [s for s in steps if s.get("parent") == parent and s["kind"] not in ("think", "say")]
    late = [s for s in mine if s["kind"] != "agent"][-STEPS:]
    shown = [s for s in mine if s["kind"] == "agent" or s in late]
    out, left = [], len(mine) - len(shown)
    if left:
        out.append(f"{front}{'├' if shown else '└'} {left} more {'step' if left == 1 else 'steps'} before")
    for i, step in enumerate(shown):
        last = i == len(shown) - 1
        out.append(f"{front}{'└' if last else '├'} {_step(step, now)}")
        if step["kind"] == "agent":
            out += _under(steps, step["key"], front + ("  " if last else "│ "), now)
    return out


def lines(found: dict, now: float) -> list[str]:
    """The conversation as lines of text, without colours."""
    rooms = found["rooms"]
    first = rooms[0]["room"]
    state = next((s for s in ("needs_input", "running", "queued") if any(r["runs"] and r["runs"][-1]["state"] == s for r in rooms)), None) \
        or (rooms[0]["runs"][-1]["state"] if rooms[0]["runs"] else "done")
    out = [first["name"].split("\n")[0], " · ".join(filter(None, [first.get("project"), WORDS.get(state, state)])), ""]
    for i, whole in enumerate(rooms):
        if not whole["runs"]:
            continue
        run, inner = whole["runs"][-1], "" if i == 0 else "  "
        if i:
            phase = (run.get("team") or {}).get("phase")
            out.append(f"{MARK.get(run['state'], ' ')} {whole['room']['name'].splitlines()[0]}" + (f" · {phase}" if phase else ""))
        for seat in whole["seats"]:
            turns = [t for t in whole["turns"] if t["run"] == run["id"] and t["seat"] == seat["name"] and t["state"] != "interrupted"]
            if not turns:
                out.append(f"{inner}○ {seat['name']}")
                continue
            turn = turns[-1]
            who = " ".join(filter(None, [seat["harness"] if seat["harness"].lower() != seat["name"].lower() else "", turn.get("model") or seat.get("model")]))
            used = (turn.get("usage") or {}).get("output")
            facts = [who, lasted(turn["started"], turn["ended"], now), tokens(used), f"{len(turns)} turns" if len(turns) > 1 else "", (turn.get("error") or "")[:160]]
            out.append(f"{inner}{MARK.get(turn['state'], ' ')} {seat['name']}" + "".join(f" · {f}" for f in facts if f))
            steps = [s for s in whole["steps"] if s["turn"] == turn["id"]]
            if turn["state"] == "running":
                out += _under(steps, None, inner + "  ", now)
                text = (whole.get("live") or {}).get(str(turn["id"])) or {}
                said = " ".join(str(text.get("text") or "").split())
                if said:
                    out.append(f"{inner}  “…{said[-160:]}”")
            elif any(s["kind"] == "agent" for s in steps):
                count = sum(s["kind"] == "agent" for s in steps)
                out.append(f"{inner}  {count} {'sub-agent' if count == 1 else 'sub-agents'}, {len(steps) - count} steps")
    waits = [m for r in rooms if r["runs"] and r["runs"][-1]["state"] == "needs_input" for m in r["messages"] if m["kind"] == "question"][-1:]
    asks = [a for r in rooms for a in r["approvals"] if a["state"] == "pending"]
    if waits:
        out += ["", f"? {waits[0]['sender']} asks: {' '.join(waits[0]['text'].split())}"]
    for one in asks:
        out += ["", f"? {one['seat']} asks for your yes: {one['title']}"]
    return out


def _fit(text: str, width: int, colour: bool) -> str:
    text = text if len(text) <= width else text[:width - 1] + "…"
    if colour:
        for mark, code in COLOUR.items():
            text = text.replace(mark, f"\x1b[{code}m{mark}\x1b[0m", 1)
    return text


def run(get, printable, room: str | None, once: bool) -> None:
    if not room:
        rooms = get("/api/rooms?limit=50")
        rooms = [r for r in rooms if r["state"] in ("running", "queued", "needs_input")] or rooms
        if not rooms:
            print("No conversation yet.")
            return
        room = rooms[0]["id"]
    live, drawn = sys.stdout.isatty() and not once, 0
    try:
        while True:
            found = get(f"/api/conversations/{room}")
            size = shutil.get_terminal_size()
            shown = [_fit(printable(one).replace("\n", " "), size.columns, live) for one in lines(found, time.time())]
            if live and len(shown) > size.lines - 1:      # a line above the screen could not be drawn again
                shown = shown[:2] + [f"… {len(shown) - size.lines + 4} lines above"] + shown[-(size.lines - 4):]
            print((f"\x1b[{drawn}A\x1b[J" if drawn else "") + "\n".join(shown), flush=True)
            drawn = len(shown)
            if not live or not any(r["runs"] and r["runs"][-1]["state"] in ("running", "queued", "needs_input") for r in found["rooms"]):
                return
            time.sleep(1)
    except KeyboardInterrupt:
        pass
