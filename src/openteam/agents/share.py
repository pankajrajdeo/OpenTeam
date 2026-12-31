"""How much of a limit one piece of work took: the difference between two readings of the program's own meter.

Said only when it is known: one reading from right before the work and one from right after it, in the same five hours, and nothing
else of OpenTeam used that program between them. What the person does with it outside of OpenTeam cannot be seen here, which is why
the page says "about". There is no guess and no price.
"""
from __future__ import annotations

import json
import time
from contextlib import contextmanager

WINDOW = "5 hours"
FRESH_S = 300             # a reading that is older says nothing about the moment at which work begins
SOON_S = 20               # a reading that was asked for when the work began may come so much later
SHORT_S = 30              # work that took less is not measured, and nobody is asked twice within this time


class Share:
    def __init__(self, accounts):
        self.accounts, self.core, self.db = accounts, accounts.core, accounts.core.db
        self.first: dict[tuple, dict] = {}         # (run, harness, login) -> the meter when it began, or since when it is asked for
        self.over: dict[tuple, list[int]] = {}     # (harness, login) -> work that ended and waits for its second reading
        self.others: dict[str, list] = {}          # harness -> how many channel agents use it now, and when the last one ended

    @contextmanager
    def elsewhere(self, harness: str):
        """Around what uses a program without a turn of a conversation."""
        one = self.others.setdefault(harness, [0, 0.0])
        one[0] += 1
        try:
            yield
        finally:
            one[:] = one[0] - 1, time.time()

    def _family(self, run: int) -> list[int]:
        return [r["id"] for r in self.db.all("WITH RECURSIVE f(id) AS (VALUES(?) UNION SELECT r.id FROM main.runs r JOIN f ON r.parent_run=f.id) SELECT id FROM f", run)]

    def _meter(self, harness, login) -> dict | None:
        """The last reading that the program itself gave when it was asked."""
        record = self.accounts.record(harness, login)
        window = next((w for w in record.get("windows") or [] if w["name"] == WINDOW and w["used"] is not None and w["resets_at"]), None)
        return {"at": record["at"], "used": window["used"], "ends": window["resets_at"]} if window and record.get("source") == "cli" else None

    def _used_by_others(self, harness: str, since: float, family: list[int]) -> bool:
        now, desk = time.time(), self.others.get(harness, (0, 0.0))
        return bool(desk[0] or desk[1] >= since or self.db.one("SELECT 1 FROM tasks WHERE taken IS NOT NULL AND state='open'") or self.db.one(
            "SELECT 1 FROM main.turns t JOIN seats s ON s.room=t.room AND s.name=t.seat WHERE s.harness=? AND t.started IS NOT NULL AND "
            f"coalesce(t.ended,?)>=? AND t.run NOT IN ({','.join('?' * len(family))})", harness, now, since, *family))

    def begins(self, turn_id: int, harness: str, login: str | None) -> None:
        """A turn is about to start. For the first one of a piece of work with this login the meter is noted."""
        run = self.db.value("WITH RECURSIVE up(id, above) AS (SELECT r.id, r.parent_run FROM main.runs r JOIN main.turns t ON t.run=r.id WHERE t.id=? UNION "
                            "SELECT r.id, r.parent_run FROM main.runs r JOIN up ON r.id=up.above) SELECT id FROM up WHERE above IS NULL", turn_id)
        key = (run, harness, login)
        if run is None or key in self.first or self.accounts.kind(harness, login) != "subscription":
            return
        meter, now = self._meter(harness, login), time.time()
        if meter and now - meter["at"] < FRESH_S and not self._used_by_others(harness, meter["at"], [run]):
            self.first[key] = meter
        else:
            self.first[key] = {"asked": now}
            self.accounts.want([(harness, login)], force=now - self.accounts.tried.get((harness, login), 0) > SHORT_S)

    def ended(self, run: dict) -> None:
        """A piece of work is over: the meter is read once more. The caller holds the transaction."""
        for key in [k for k in self.first if k[0] == run["id"]]:
            if time.time() - run["started"] < SHORT_S or "used" not in self.first[key]:
                self.first.pop(key)
                continue
            self.over.setdefault(key[1:], []).append(run["id"])
            with self.accounts.lock:
                if key[1:] in self.accounts.pending:        # that reading may have begun too early
                    self.accounts.pending.append(key[1:])
            self.accounts.want([key[1:]], force=True)

    def read(self, harness: str, login: str | None, began: float) -> None:
        """The program told its limits, asked at `began`."""
        meter = self._meter(harness, login)
        for key, one in list(self.first.items()):
            if key[1:] == (harness, login) and "asked" in one:
                if meter and one["asked"] <= began + 1 and meter["at"] - one["asked"] <= SOON_S:
                    self.first[key] = meter
                else:
                    self.first.pop(key)
        for run in self.over.pop((harness, login), []):
            first, family = self.first.get((run, harness, login)), self._family(run)
            marks = ",".join("?" * len(family))
            last = self.db.one(f"SELECT t.id, t.room, t.usage, t.ended FROM main.turns t JOIN seats s ON s.room=t.room AND s.name=t.seat WHERE s.harness=? AND t.run IN ({marks}) "
                               "AND t.ended IS NOT NULL ORDER BY t.ended DESC LIMIT 1", harness, *family)
            if last and first and began < last["ended"] - 1:
                self.over.setdefault((harness, login), []).append(run)       # the next reading counts
                continue
            self.first.pop((run, harness, login), None)
            if not (first and last and meter) or abs(meter["ends"] - first["ends"]) > 120 or meter["used"] <= first["used"] or self._used_by_others(harness, first["at"], family):
                continue
            with self.db.tx():
                self.db.update("turns", last["id"], usage=json.dumps({**json.loads(last["usage"] or "{}"), "share": {"harness": harness, "percent": meter["used"] - first["used"]}}))
                self.core._event("room", last["room"], run, {"room": last["room"], "state": "used"})
