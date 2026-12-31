"""What is read back: rooms, results, the transcript, the state for the page, and waiting for news."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from .. import __version__
from ..agents import adapters
from ..agents import tools as toolbox
from ..crew import comparing
from ..crew.members import SEAT_FIELDS
from ..crew.memory import TO_PERSON
from ..projects import folders as projects
from ..projects import records, removal
from ..projects.folders import blocked, macos_decides
from ..projects.opening import can_open
from ..system import config
from ..system.callers import Principal, Refused, check_int
from ..system.config import CHATS
from ..system.routes import route
from . import awake, failures, interrupt, outcome, prompts
from .db import ACTIVE
from .posts import gist

RESULT_CHARS = 20_000     # one answer in team_result; the rest is read with read_transcript
log = logging.getLogger("openteam")
TOLD = 40                 # the last turns of a room, whose work is told with what it did
WAIT_S = 45               # clients give up on a call after 60


class Reading:
    def __init__(self, core):
        self.core, self.db = core, core.db

    def rooms(self, p: Principal, limit: int = 50, archived: bool = False) -> list[dict]:
        self.core._allow(p, "owner", "lead", "web", *CHATS)
        rows = self.core.shelf.listed(self.db.all("SELECT * FROM rooms ORDER BY updated DESC"), archived)
        seen, most = [r for r in rows if self.core._visible(p, r) and r["id"] != p.room], check_int(limit, "limit", 1, 500)
        late = set()
        if p.scope == "web" and not archived and len(seen) > most:       # what waits or goes on is never too old for the list
            for group in self.core.yours.conversations():
                late.update(room for rooms in group.values() for r in rooms for room in (r["id"], r["parent_room"]))
        return [self.summary(r) for n, r in enumerate(seen) if n < most or r["id"] in late]

    def room(self, p: Principal, room_id: str) -> dict:
        self.core._allow(p, "owner", "web", *CHATS)
        with self.db.changed:  # one moment, so that last_event fits the rest
            room = self.core._room(p, room_id)
            runs = self.db.all("SELECT * FROM runs WHERE room=? ORDER BY id", room_id)
            turns = self.db.all("SELECT * FROM turns WHERE room=? ORDER BY id", room_id)
            messages = self.core._messages("room=? AND seq>=coalesce((SELECT seq FROM messages WHERE room=? ORDER BY seq "
                                           "DESC LIMIT 1 OFFSET 499), 0)", room_id, room_id)
            children = self.db.all("SELECT * FROM rooms WHERE parent_room=? ORDER BY created", room_id)
            changed = {r["run"] for r in self.db.all("SELECT DISTINCT t.run, e.repo FROM edits e JOIN turns t ON t.id=e.turn WHERE t.room=? AND e.after IS NOT NULL", room_id) if records.is_record(r["repo"])}
            told = {r["id"] for r in runs if not r["parent_run"] and r["ended"]} & {t["run"] for t in turns[-TOLD:]}
            return {
                "room": {**self.summary(room), "cwd": room["cwd"] if p.scope not in CHATS else None,
                         "origin_ref": room["origin_ref"], "created": room["created"], "branch": room["branch"], "base": room["base"],
                         "hours": self.core.lasting.hours(room_id), "copy": projects.is_copy(room["cwd"]), "copy_gone": projects.is_copy(room["cwd"]) and not Path(room["cwd"]).is_dir(),
                         "removal": removal.pending(self.core, room_id) if projects.is_copy(room["cwd"]) and not Path(room["cwd"]).is_dir() else None},
                "seats": [{**{k: s[k] for k in SEAT_FIELDS}, "write": bool(s["write"]), "web": bool(s["web"]),
                           **{k: json.loads(s[k] or "[]") for k in ("skills", "tools")}, "sub": json.loads(s["sub"] or "null"),
                           **({"resume": self.core.adapters.resume_command(s["harness"], s["session_id"], room["cwd"], json.loads(s["session_key"] or "[0,0,null]")[2])}
                              if s["session_id"] and p.scope not in CHATS else {})} for s in self.core._seats(room_id)],
                "runs": [{**{k: r[k] for k in ("id", "room", "parent_run", "ask", "mode", "rounds", "round", "state",
                                               "started", "ended", "error", "until")}, **failures.why(r), "team": self.core.groups.shown(flow := json.loads(r["flow"] or "null")),
                          "two": comparing.of_run(self.core, r, flow),
                          "quiet": self._quiet(r, turns), "changed": r["id"] in changed, "answers": bool(json.loads(r["policy"]).get("answers")),
                          **({"did": outcome.of_run(self.core, r)} if r["id"] in told else {}),
                          "findings": self.db.value("SELECT count(*) FROM findings WHERE run=?", r["id"])} for r in runs],
                "turns": [{**{k: t[k] for k in ("id", "run", "seat", "kind", "round", "state", "attempt", "model",
                                                "error", "started", "ended")}, **failures.why(t), **({"behind": self.core.turns.behind(t), "waits": self.core.turns.waits(t), "paused": self.core.lasting.paused(t, offer=True)} if t["state"] == "queued" and p.scope not in CHATS else {}),
                           "usage": json.loads(t["usage"] or "{}"),
                           **{k: json.loads(t[k] or "[]") for k in ("seqs", "told")}} for t in turns],
                "steps": self.core.steps.of_room(room_id), "approvals": self.core.approvals.of_room(room_id),
                "live": {str(t): v for t, v in self.core.live.items() if any(x["id"] == t for x in turns)},
                "messages": messages, "backs": self.core.backs.of_room(room_id), "tool_asks": self.core.toolasks.of_room(room_id) if p.scope not in CHATS else [], "children": [self.summary(c) for c in children if self.core._visible(p, c)],
                "last_event": self.db.value("SELECT coalesce(max(id),0) FROM events")}

    def summary(self, room: dict) -> dict:
        run = self.core._latest(room["id"])
        return {"id": room["id"], "name": room["name"], "origin": room["origin"], "project": room["project"],
                "state": run["state"] if run else "idle", "ask": run["ask"][:300] if run else None,
                "seats": [s["name"] for s in self.core._seats(room["id"])],
                "busy": [t["seat"] for t in self.db.all("SELECT DISTINCT seat FROM turns WHERE room=? AND state='running'", room["id"])], "paused": self.paused([room["id"]]), "parent_room": room["parent_room"], "ref": self.core.conversations.ref(room),
                "harnesses": {s["name"]: s["harness"] for s in self.core._seats(room["id"])}, "context": self._context(room["id"]),
                "models": {s["name"]: [s["model"], s["effort"]] for s in self.core._seats(room["id"])},
                "in_chat": self.core._chat(room), "lead": bool(room["lead"]), "team": json.loads(room["team"])["team"] if room["team"] else None, "shared": bool(room["shared"]), "updated_at": room["updated"],
                "archived": room["archived"], "pinned": room["pinned"], "news": self.core.yours.news(room),
                "access": room["access"], "web": bool(room["web"]), "tasks": self.core.tasks.count(room["id"]), "pull": self.core.pull_watch.brief(room["id"]),
                "approvals": self.db.value("SELECT count(*) FROM approvals WHERE room=? AND state='pending'", room["id"])}

    def paused(self, rooms: list[str]) -> dict | None:
        """For the list: nobody works here, because a limit is used up."""
        turns = self.db.all(f"SELECT * FROM turns WHERE room IN ({','.join('?' * len(rooms))}) AND state IN ('queued','running')", *rooms)
        waits = [self.core.lasting.paused(t) for t in turns]
        return min(waits, key=lambda w: w["until"]) if waits and all(waits) else None

    def _context(self, room_id: str) -> dict:
        """How much of what its model can hold each member has used, after its latest turn that told it. A session that was lost holds nothing."""
        rows = self.db.all("SELECT t.seat, t.usage FROM turns t JOIN seats s ON s.room=t.room AND s.name=t.seat AND s.session_id=t.session_id "
                           "WHERE t.room=? AND t.usage LIKE '%\"context\"%' ORDER BY t.id", room_id)
        return {r["seat"]: json.loads(r["usage"])["context"] for r in rows if json.loads(r["usage"]).get("context")}

    def _quiet(self, run: dict, turns: list[dict]) -> bool:
        """Did every member say there was nothing new, and is there nothing to see? Then the page may fold the run away."""
        mine = [t for t in turns if t["run"] == run["id"] and t["state"] != "interrupted"]
        if run["state"] != "done" or run["error"] or not mine or not all(
                t["state"] == "done" and json.loads(t["submitted"] or "{}").get("quiet") for t in mine):
            return False
        if any(t["tree"] for t in mine) and run["tree_after"] and json.loads(run["tree_after"]) != json.loads(run["tree_before"] or "{}"):
            return False
        if self.db.one("SELECT 1 FROM edits e JOIN turns t ON t.id=e.turn WHERE t.run=? AND e.after IS NOT NULL", run["id"]):
            return False
        return not (self.db.one("SELECT 1 FROM messages WHERE run=? AND (kind IN ('question','refused') OR files IS NOT NULL)", run["id"])
                    or self.db.one("SELECT 1 FROM steps WHERE run=? AND kind='edit' AND state='done'", run["id"])
                    or self.db.one("SELECT 1 FROM runs WHERE parent_run=?", run["id"]))

    def status(self, p: Principal, room_id: str) -> dict:
        self.core._allow(p, "owner", "lead", "web", *CHATS)
        room = self.core._room(p, room_id)
        run = self.pick(room_id, None)
        turns = self.db.all("SELECT * FROM turns WHERE run=? ORDER BY id", run["id"])
        seats = []
        for seat in self.core._seats(room_id):
            last = next((t for t in reversed(turns) if t["seat"] == seat["name"]), None)
            seats.append({"seat": seat["name"], "harness": seat["harness"], "model": last and last["model"] or seat["model"],
                          "write": bool(seat["write"]), "state": last["state"] if last else "idle",
                          **({"attempt": last["attempt"], "error": last["error"]} if last else {})})
        return {"room": room_id, "name": room["name"], "run": run["id"], "state": run["state"], "mode": run["mode"],
                "round": run["round"], "rounds": run["rounds"], "seats": seats,
                "questions": [{"from": q["sender"], "text": q["text"]} for q in self.core._open_questions(run["id"])],
                "turns_used": len(turns), "elapsed_s": int((run["ended"] or time.time()) - run["started"]), **self.core.backs.told(room_id)}

    def result(self, p: Principal, room_id: str, run_id=None) -> dict:
        self.core._allow(p, "owner", "lead", "web", *CHATS)
        self.core._room(p, room_id)
        run = self.pick(room_id, run_id)
        answers, missing = [], []
        first = {m["sender"]: m for m in self.core._messages(
            "run=? AND kind='answer' AND turn IN (SELECT id FROM turns WHERE kind='round' AND round=1)", run["id"])}
        for name, (turn, message) in self._final(run).items():
            if message:
                text = message["text"]
                entry = {"seat": name, "model": turn["model"], "seq": message["seq"], "answer": text[:RESULT_CHARS],
                         "summary": message.get("summary"), "round": turn["round"]}
                if len(text) > RESULT_CHARS:
                    entry["cut"] = f"{len(text)} characters in all: read_transcript(room, seq={message['seq']})"
                if turn["round"] > 1 and name in first and first[name]["seq"] != message["seq"]:
                    entry["before_checking"] = {"seq": first[name]["seq"], "summary": gist(first[name])}
                answers.append(entry)
            if turn["state"] != "done":
                missing.append({"seat": name, "state": turn["state"], "error": turn["error"]})
        out = {"room": room_id, "run": run["id"], "state": run["state"], "answers": answers, "not_done": missing,
               "error": run["error"],
               "questions": [{"from": q["sender"], "text": q["text"]} for q in self.core._open_questions(run["id"])],
               "notices": [m["text"] for m in self.core._messages("run=? AND kind IN ('notice','refused')", run["id"]) if m["text"] != interrupt.TAKEN_BACK],
               "usage": self._usage(self.db.all("SELECT usage FROM turns WHERE run=?", run["id"])), "warning": prompts.UNTRUSTED, **self.core.backs.told(room_id)}
        if run["state"] == "needs_input":
            out["next"] = ("Ask the user, then pass the answer with continue_team. With several questions, send one answer each "
                           "and name the seat in `to`; without `to` it goes to the oldest question.")
        elif run["state"] in ACTIVE:
            out["next"] = "Still running. Call team_result again; it waits for you."
        return out

    def transcript(self, p: Principal, room_id: str, seq=None, after=0, offset=0, limit=20) -> dict:
        """One entry in full (in pages), or entries after a position."""
        if p.scope == "seat" and room_id != p.room:
            raise Refused("not_found", f"No room {room_id!r}.", 404)
        self.core._room(p, room_id)
        if seq is not None:
            number = check_int(seq, "seq", 1, 2**60)         # in a branch, what was said before it is known by its old number too
            rows = self.core._messages("room=? AND seq=?", room_id, number) or self.core._messages("room=? AND copied=?", room_id, number)
        else:
            rows = self.core._messages("room=? AND seq>?", room_id, check_int(after, "after", 0, 2**60))
        if p.scope in ("seat", "lead"):
            gone = interrupt.withdrawn(self.core, room_id)
            rows = [m for m in rows if m["seq"] not in gone]
        if p.scope != "web":
            rows = [m for m in rows if m["recipients"] != TO_PERSON]      # what waits to be remembered reaches no agent
        if p.scope == "seat":
            turn = self.core._turn(p)
            rows = [m for m in rows if self._seat_sees(turn, m)]
        if seq is not None:
            if not rows:
                raise Refused("not_found", f"No entry {seq} that you can read.", 404)
            offset = check_int(offset, "offset", 0, 2**60)
            text = rows[0]["text"]
            rows[0]["text"] = text[offset:offset + RESULT_CHARS]
            more = offset + RESULT_CHARS if len(text) > offset + RESULT_CHARS else None
            return {"entries": rows, "characters": len(text), "next_offset": more, "warning": prompts.UNTRUSTED}
        page, used = [], 0
        for row in rows[:check_int(limit, "limit", 1, 100)]:
            if len(row["text"]) > prompts.ENTRY_CHARS:
                row["characters"] = len(row["text"])
                row["text"] = row["text"][:prompts.ENTRY_CHARS] + f" [cut; read it with seq={row['seq']}]"
            used += len(row["text"])
            if page and used > 2 * RESULT_CHARS:
                break
            page.append(row)
        return {"entries": page, "next_after": page[-1]["seq"] if len(page) < len(rows) else None, "warning": prompts.UNTRUSTED,
                **(self.core.backs.told(room_id) if p.scope != "seat" else {})}

    def pick(self, room_id: str, run_id) -> dict:
        run = self.core._latest(room_id) if run_id is None else None
        if run_id is not None and self.db.one("SELECT 1 FROM runs WHERE id=? AND room=?", run_id, room_id):
            run = self.core._run(run_id)
        if not run and self.db.one("SELECT 1 FROM main.runs WHERE room=? AND id=coalesce(?,id)", room_id, run_id):
            raise Refused("set_aside", "The person went back to a point before this work, so its result does not count any more.", 404, **self.core.backs.told(room_id))
        if not run:
            raise Refused("not_found", f"No run {run_id} in this room.", 404)
        return run

    def _final(self, run: dict) -> dict[str, tuple[dict, dict | None]]:
        """Per seat: its last turn on the objective, and its last answer to it. Hand-offs do not count.
        A lost turn does, whatever came after it: files may be half changed."""
        out = {}
        for turn in self.db.all("SELECT * FROM turns WHERE run=? AND (kind!='handoff' OR state='lost') "
                                "AND state!='interrupted' ORDER BY id", run["id"]):
            found = self.core._messages("turn=? AND kind='answer'", turn["id"])
            last, answer = out.get(turn["seat"], (turn, None))
            out[turn["seat"]] = (last if last["state"] == "lost" else turn, found[-1] if found else answer)
        return out

    def short(self, room: dict, run: dict) -> str:
        """What a run came to, for a phone: the lead's reply, or each seat's own summary."""
        final = {name: message for name, (_, message) in self._final(run).items() if message}
        if room["lead"] and final:
            text = final["lead"]["text"]
            return text if len(text) <= 3000 else final["lead"].get("summary") or text[:3000] + " ..."
        return "\n\n".join(f"{name}: {gist(m)}" for name, m in final.items())

    @staticmethod
    def _usage(rows: list[dict]) -> dict:
        total = {"input": 0, "cached": 0, "output": 0, "helpers": 0, "cost_usd": 0.0}
        for row in rows:
            for key, value in json.loads(row["usage"] or "{}").items():
                if key in total and value:
                    total[key] += value
        return {**total, "cost_usd": round(total["cost_usd"], 4)}

    @staticmethod
    def _seat_sees(turn: dict, message: dict) -> bool:
        """What this turn was given or may look up. Others' answers of the same round stay hidden."""
        return (message["seq"] <= turn["input_to_seq"] or message["sender"] in (turn["seat"], "human", "coordinator", "lead")
                or turn["seat"] in message["recipients"])

    def models(self, p: Principal, harness=None, refresh=False) -> dict:
        self.core._allow(p, "owner", "lead", "web", *CHATS)
        available = self.core._agents()
        if harness and harness not in available:
            raise Refused("unknown_harness", f"No harness {harness!r}.", allowed=available)
        out = {}
        for name, state in available.items():
            if harness in (None, name):
                out[name] = {"ok": state["ok"], "version": state["version"], "reason": state["reason"],
                             "read_only": self.core.adapters.read_only(name),
                             "efforts": self.core.adapters.efforts(name), "accounts": sorted(config.load()["accounts"].get(name) or {}),
                             "logins": self.core.accounts.choices(name),
                             "models": self.core.adapters.list_models(name, refresh=bool(refresh)) if state["ok"] else []}
        return out

    def state(self, p: Principal) -> dict:
        """What the page reads first, and often. It waits for no program: one that has not answered yet is `looking`."""
        self.core._allow(p, "owner", "web", *CHATS)
        with adapters.at_once():
            return self._state(p)

    def page_ready(self, p: Principal, ms) -> dict:
        """How long the page of this computer took until one could write, for the log and `openteam doctor`."""
        self.core._allow(p, "web")
        ms = check_int(ms, "ms", 0, 3_600_000)
        log.info("page ready in %s ms", ms)
        with self.db.tx():
            self.core._set("page_ready_ms", ms)
        return {}

    def _state(self, p: Principal) -> dict:
        day = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
        loaded = config.load()
        own = config.saved_projects()
        until = {g["project"]: g["expires"] for g in self.core.grants() if g["write"] and g["door"] == p.scope}
        return {"version": __version__, "me": {"scope": p.scope},
                "projects": [{"name": n, "write": self.core._may_write(p.scope, n), "until": until.get(n), "own": n in own, "checks": [c["name"] for c in config.project(n)["checks"]], "folder": str(f) if p.scope not in CHATS else None,
                              "organization": (self.core.organizations.of_project(n) or {}).get("name"),
                              "blocked": (reason := blocked(str(Path(str(f)).expanduser().resolve()), 0.5)), "allow": macos_decides(reason)}
                             for n, f in loaded["projects"].items()],
                "harnesses": {name: {**{k: s[k] for k in ("ok", "version", "reason", "looking", "age") if k in s}, "found": bool(s["path"]), "off": bool(s.get("off")), "subs": self.core.adapters.subs(name), "tools": self.core.adapters.tools(name), **self.core.adapters.kind(name)}
                              for name, s in self.core._agents().items()},
                "members": self.core.members(), "pictures": self.core.pictures.all(), "teams": self.core.groups.listed(), "organizations": self.core.organizations.listed(), "tools": [{"name": n, "free": e["free"], "about": e["about"]} for n, e in toolbox.known().items()] if p.scope not in CHATS else [],
                "lead": self.core._setting("lead"), "leads": self.core.crew.usual_leads(), "keep_awake": self.core._setting("keep_awake", True) if awake.PROGRAM else None, "decide_from": self.core._setting("decide_from", []), "chats": [c for c in CHATS if config.chat_is_on(c)],
                "limits": loaded["limits"], "paused": self.core._setting("paused"), "opens": p.scope == "web" and not p.device and can_open(), "home": config.shown_home() if p.scope == "web" and not p.device else None,
                "needs_tools": p.scope == "web" and not p.device and projects.needs_apple_tools(), "asks": [n for n in self.core._agents() if self.core._can_ask(n)], "modes": {n: list(self.core.adapters.modes(n)) for n in self.core._agents()}, "device": p.device,
                "approvals": len(self.core.approvals.pending()), **self.core.yours.decisions(), "page_ready_ms": self.core._setting("page_ready_ms"), "disk": self.core.upkeep.disk() if p.scope == "web" and not p.device else None,
                "usage_today": {"runs": self.db.value("SELECT count(*) FROM main.runs WHERE started>?", day),
                                **self._usage(self.db.all("SELECT usage FROM main.turns WHERE started>?", day))}}

    def wait(self, p: Principal, room_id: str, seconds: float) -> None:
        """Return when the latest run has finished or needs an answer, or after `seconds`."""
        self.core._room(p, room_id)
        end = time.monotonic() + seconds
        with self.db.changed:
            while not self.core.closing:
                run = self.core._latest(room_id)
                left = end - time.monotonic()
                if not run or run["state"] not in ("queued", "running") or left <= 0:
                    return
                self.db.changed.wait(left)

    def events(self, p: Principal, after: int | None, room_id: str | None = None, seconds: float = 0, live=None) -> tuple[list[dict], int]:
        """Events after an id, waiting for the first one; and the id to go on from. With `live`, a dict in which the caller keeps
        what it has seen of the answers being written, news about these comes too, without an id."""
        self.core._allow(p, "owner", "web", *CHATS)
        if room_id:
            self.core._room(p, room_id)
        end = time.monotonic() + seconds
        with self.db.changed:
            if after is None:
                after = self.db.value("SELECT coalesce(max(id),0) FROM events")
            while True:
                rows = self.db.all("SELECT * FROM events WHERE id>? ORDER BY id LIMIT 200", after)
                if rows:
                    after, known = rows[-1]["id"], {}
                    for row in rows:
                        if row["room"] not in known:
                            room = self.db.one("SELECT * FROM rooms WHERE id=?", row["room"])
                            known[row["room"]] = (self.core._visible(p, room) and room_id in (None, row["room"]) if room
                                                  else not row["room"] and not room_id and p.scope not in CHATS)      # of a project: a task without a conversation
                    out = [{**r, "data": json.loads(r["data"])} for r in rows if known[r["room"]]]
                    if out:
                        return out, after
                    continue
                if live is not None and p.scope not in CHATS:
                    news = []
                    for turn, now in list(self.core.live.items()):
                        if live.get(turn, {"n": 0})["n"] != now["n"]:
                            old, live[turn] = live.get(turn, {"text": ""})["text"], now
                            grown = now["text"].startswith(old)
                            news.append({"id": None, "type": "text", "data": {"turn": turn, "from": len(old) if grown else 0,
                                                                              "text": now["text"][len(old):] if grown else now["text"]}})
                    if news:
                        return news, after
                left = end - time.monotonic()
                if left <= 0 or self.core.closing:
                    return [], after
                self.db.changed.wait(left)


@route("POST", "/api/page-ready", "web", here=True)
def _page_ready(call):
    return call.core.reading.page_ready(call.p, call.args.get("ms"))
