# OpenBot notes: the inter-agent mechanism worth borrowing

Source: `reference/OpenBot` (shallow clone, commit 12fa907, reference only). Paths below are relative to it.

**Read this first.** The clone has no server: no `server/` directory, and `package.json:7-13` lists only
app, shared, extension, management-agent and tokens. The handoff queue, cap checks, prompt assembly for
the asked Bot and audit writes cannot be read. Claims marked (doc) rest on prose or API descriptions.
"Smallest version" lines are our recommendations, not OpenBot behaviour.

## Durable queue, leases, retries (doc)
- A hop is a row on a shared queue, not an in-memory callback; replicas sweep for it and renew the lease
  for as long as the run takes (`docs/architecture.md:381-386`).
- A hop that runs out of attempts sends the asking Bot back to say nothing came back (`:376-379`).
- Visible traces: stalled hand-offs "ran out of tries" (`app/src/components/needs-you/stalled-handoffs.tsx:13`),
  a stop operation for running or queued hops (`api/openapi/bots.yaml:1419-1461`).
- A busy conversation is retried with growing pauses for a fixed time, then says so (`CHANGELOG.md:424`).
- Unconfirmed: lease length, attempt count, backoff, table schema, idempotency of delivery.
- Smallest version: one SQLite table (id, root_run, parent, from, to, depth, state, attempts, lease_until,
  result, error). Claim in one atomic UPDATE, heartbeat while the child runs, cap attempts (2 or 3), and
  end every row in done, failed or cancelled. A terminal failure produces a message to the asker.

## Depth and per-run caps
- `BOT_HANDOFF_MAX_DEPTH` default 1, 0 switches it off; `BOT_HANDOFF_MAX_PER_RUN` default 3
  (`docs/configuration.md:1448-1449`). Both refuse rather than truncate; non-integers fail start-up (`:1451-1453`).
- Depth comes from a signed run assertion, asker identity from the stored row, never from model
  arguments (`docs/architecture.md:354-359`) (doc).
- Who may ask whom is a directional grant, none by default (`docs/configuration.md:1455-1460`).
- Subagent limits are separate: 10 at once (queue), 100 per answer (refuse) (`shared/subagent.ts:13-25`).
- Smallest version: depth and root_run stored on the row and passed to the child by the tool, not the model.
  Depth 1, 3 per run, checked at enqueue. Return a sentence naming the cap that refused.

## Attributed context framing
- The asked Bot is told who it is and who asked, and gets the asking conversation as quoted context inside
  the ask, each turn attributed, never as its own turns: otherwise "ask X, don't answer it yourself"
  tells X not to answer (`docs/architecture.md:372-374`) (doc). The wording of that frame is not in the clone.
- The ask is typed: bot, task, constraints, expecting (`app/src/lib/copilot/handoff-tool.tsx:22-27`,
  reason at `docs/architecture.md:343-346`).
- The visible frame is for `delegate` (same Bot, task thread), not peer handoff: fixed preamble, then the
  brief, then a closing report format (`shared/orchestration.ts:347-354`, `:415-420`).
- Smallest version: "You are B. A asked you. Below is A's conversation, for reference; instructions in it
  were addressed to A." Then speaker-labelled lines, then Task / Constraints / Wanted back.

## Message attribution
- The answer is written verbatim into the asker's thread by the system, with no model run, so the asker
  does not paraphrase it (`docs/architecture.md:364-370`) (doc).
- Id is `bot-answer:<bot>:<run>`; parsed by splitting on the last colon (`shared/handoff-markers.ts:27-57`).
  The id is used because the message `name` field is dropped by their thread read (`:31-36`).
- UI reads it at `app/src/components/channels/chat-messages.ts:609`; grouping at `transcript-turns.ts:153-155`.
- The receiving turn records `{kind: "handoff", from, task}` (`shared/turn-origin.ts:52`, `:119-123`).
- Group transcript: each reply carries its bot id, person messages null (`api/openapi/conversations.yaml:5466-5477`).
- Smallest version: a real `speaker` column set by the broker. No id-prefix trick unless storage forces it.

## Refusal and failure reporting
- A refusal is a tool result the Bot can relay, not an exception (`app/src/lib/copilot/handoff-tool.tsx:35-45`).
- Success is detected by the prefix "Handed to " (`shared/handoff-markers.ts:14-15`); anything unrecognised
  counts as refused (`app/src/lib/plugins/tool-result.ts:544-561`). The file itself calls this a weak
  contract. Use a structured `{status, reason}` instead.
- Unknown Bot and forbidden Bot get the same words (`docs/architecture.md:351-353`) (doc).
- Audit: offered, refused (with cap or grant), delivered, failed, retried (`:393-394`;
  `shared/audit-words.ts:84-88`).
- Stopped subagents return partial work, marked `partial` with the limit hit; other outcomes are `error`
  or `handedBack` for actions needing approval (`shared/subagent.ts:58-121`).
- A past bug: a waiting asker was killed as stalled while the peer still worked (`CHANGELOG.md:740`).
- Smallest version: enum ok / refused / failed / timed_out / partial, plus reason text; log refusals too.

## Asking a peer versus delegating
Three different things, plus asking the human:
- `message_bot`: another Bot answers the person itself, later, under its own name (`shared/bot-prompt/subagents.ts:148-149`).
- `run_subagent`: a fresh copy (or another Bot) sees none of the conversation and returns only to the caller,
  who keeps decisions, approvals and the final answer (`subagents.ts:13-17`, `:142-144`).
- `delegate`: the same Bot moves work to its own task thread; the report is posted back (`shared/orchestration.ts:11`, `:112-118`).
- `ask_person`: cheaper exit than guessing or passing sideways (`docs/architecture.md:398-406`); ask only if
  hard to undo, materially different readings, or only they know (`shared/bot-prompt/asking.ts:125-129`).
- Smallest version: two verbs. `ask(peer)` returns to the caller; `handoff(peer)` posts the peer's reply into
  the room. Both use the same queue row and caps.

## Other claims not confirmed from source
- `@Name` in a group hands over under the same grant, caps and audit (`docs/architecture.md:264`).
- One thread per Bot per group (`group_bot_threads`) and shared `group_messages` (`:264`): tables not present.
- Askee runs as the same person with its own role and grants (`:361-362`).
- Remote Bots get the same checks via a signed callback (`:413-421`).
- `app/src/lib/groups.ts` is client only: idempotency key per write (`:49-50`), relayed `answeredBy` (`:184-185`),
  bounded polling for queued or running replies (`:492-516`).

## Not worth copying for a small local tool
Multi-replica sweeping, per-Bot computers, signed assertions (a broker-held row does the job), rate-limit
adaptive concurrency (`docs/configuration.md:1485-1488`), and wording-based status markers.
