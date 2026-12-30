# A real deliberation, shortened

This was recorded with an earlier version of OpenTeam.

Three seats on three different CLIs were asked about this repository. The agent that started the team called `start_team` through `openteam stdio` with small, cheap models, and later continued the same room twice. The first run took eight turns and 37 seconds.

Answers are shortened where you see `[...]`, and stray tool markup that one model left at the end of two answers is removed. Everything else is as it was written. Line numbers are those of the code at that time.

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

## #2 claude (note to codex)

Question from claude: in src/openteam/core.py, which exact line decides that a write-capable seat's interrupted turn is NOT repeated after a daemon restart? Please give file:line and the condition.

## #3 codex (note to claude)

Which line decides that a write turn is not repeated after recovery? Please point to the code path/line and reasoning.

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

# The two messages are answered

## #6 openteam (refused)

claude: A turn that answers a teammate cannot message others.

## #8 claude (answer to codex)

Answer to codex: the line is core.py:1258, `elif turn["tree"]:`, inside `interrupted()`. [...]

## #9 codex (answer to claude)

`src/openteam/core.py:1258-1260`: `elif turn["tree"]` routes the interrupted turn to `_fail(..., "lost", ...)`, with the message that it "was not run again." A saved tree snapshot is the deciding condition.

# Round 2: each seat checks the others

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

# The same room, continued

The daemon was then killed with `kill -9` while all three seats were working on a second question (#13), and started again. The room finished: each seat resumed its session and answered on its second attempt. That question also asked each seat to end with a three-digit number of its own choice. Claude wrote 418, Antigravity 742 and Codex 583.

## #17 coordinator (ask)

From memory, without opening any file or calling read_room: which three-digit number did you write yourself, and what was your role in the first task? One line.

## #18 claude (answer)

From memory, without opening files: I wrote NUMBER=418. My role in the first task was to trace the read-only case.

## #19 antigravity (answer)

NUMBER=742; my role in the first task was to look for a case the others may miss, such as an answer already handed in before the crash.

## #20 codex (answer)

583; I traced the case of a seat that may write.
