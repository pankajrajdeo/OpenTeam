# A real deliberation, shortened

What `deliberation` produces: each member answers alone, then checks the others. This was recorded with an earlier version of OpenTeam, so the file paths and line numbers in the answers are of that time (the code now decides this in `src/openteam/engine/turns.py`).

Three members on three CLIs, with small models, were asked about this repository. The first task took eight steps and 37 seconds. Cuts are marked `[...]`, and the short notes that claude and codex sent each other are left out.

```json
{
  "name": "Can a crash repeat work?",
  "mode": "deliberation",
  "seats": [
    {"name": "claude", "harness": "claude", "model": "haiku", "effort": "low",
     "role": "Trace the read-only case. In your first turn, use message_teammate once to ask codex which line decides that a write turn is not repeated, before you submit."},
    {"name": "codex", "harness": "codex", "model": "gpt-6-luna", "effort": "low",
     "role": "Trace the case of a seat that may write."},
    {"name": "antigravity", "harness": "antigravity", "model": "gemini-4-hydrogen-low",
     "role": "Look for a case the others may miss, such as an answer already handed in before the crash."}
  ]
}
```

## #1 coordinator (ask)

This repository is OpenTeam, a daemon that runs coding CLIs as seats of a saved room. Question: if the daemon is killed while a seat is working, can that seat's work be repeated after the restart, and does the answer differ between a read-only seat and a seat that may write files? The code that decides is in src/openteam/core.py (look at `interrupted`, `recover` and `finish_turn`). Finished answer: at most 120 words, each claim with file:line.

# Round 1: nobody sees the others

## #4 claude (answer)

Answer: after a crash, a read-only turn can be repeated; a seat that may write is not repeated. The decision is in `interrupted()`.

Claims:
1. `interrupted()` checks in order: a submitted answer is committed (core.py:1256-1257); then `elif turn["tree"]:` fails the turn as "lost" with "It was not run again; check the files and decide" (core.py:1258-1260); then `elif clean or turn["attempt"] < ATTEMPTS:` requeues the turn with the INTERRUPTED note (core.py:1261-1263); otherwise it fails as "interrupted twice" (core.py:1264-1265).
2. `tree` is stored only when the seat may write: `before = tree(room["cwd"]) if write else None` (core.py:1085) [...]

Uncertain / not checked:
- I did not run the tests or reproduce a crash. [...]
- I messaged codex for its deciding line but had no reply when I finished, so this answer does not depend on it.

## #5 antigravity (answer)

Yes, if no answer was submitted yet, a read-only seat's interrupted turn is repeated once, whereas a write-enabled seat's turn is not repeated. If either seat already called `submit_result` before the crash, its answer is committed and not repeated. [...]

Not checked: did not run tests or verify `turns.attempt` default in `db.py`.

## #7 codex (answer)

Yes, a crashed seat's turn can be repeated, but only when OpenTeam recorded no pre-turn file tree (the read-only case). [...] The turn captures `tree` at start [src/openteam/core.py:1123-1124]; write permission is derived from the run policy [src/openteam/core.py:675]. Uncertainty: this is based on the tree snapshot being present, not a fresh per-seat permission check during recovery.

# Round 2: each member checks the others

## #10 antigravity (answer)

[the same answer as in round 1]

## #11 claude (answer)

Answer: after a daemon kill, a turn with no submitted answer is repeated only if it had no file-tree snapshot, which means it was read-only. It is then repeated once (attempt 1 to 2), then failed. A write-capable turn is never repeated: it is marked "lost". A submitted answer is committed in both cases.

Claims: [...]

4. A read-only turn has no tree, so it is requeued while `attempt < ATTEMPTS` (core.py:1261-1263; ATTEMPTS=2 at core.py:31). `attempt` defaults to 1 (db.py:39), so the first crash requeues it with attempt 2 and a second crash fails it as "interrupted twice" (core.py:1264-1265). [...]
6. codex's line 675 is a fresh permission check when a run starts (`_may_write` at core.py:675), not during recovery. Recovery uses only the saved tree.

Disagreement: none on substance. antigravity's citations check out.

## #12 codex (answer)

After a crash, an interrupted turn with a saved tree is not repeated; a turn with no saved tree may be retried once. If an answer was already submitted, OpenTeam commits it instead [src/openteam/core.py:1256-1263]. [...] Turn preparation sets `tree` only when the effective seat/run write flag is true, otherwise `None` [src/openteam/core.py:1084-1085,1123-1124]; thus may-write turns are protected from replay. [...]

# Later

The conversation was continued, the daemon was killed with `kill -9` while all three members were working, and started again. Each member resumed its session, answered on its second attempt and still remembered its first task.
