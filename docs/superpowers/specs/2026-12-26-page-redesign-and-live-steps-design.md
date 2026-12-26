# Page redesign with live steps

Approved on 2026-12-26 from a clickable mockup.

## Why

The old page showed one line of text while AI worked, and put every fact about a file on one long page.
People could not tell what was happening or what they had to do next.

## Goals

- While anything runs (opening a project, a draft, an approval), show every step: done, running and still to come.
- Show the AI's real thinking and the code as it arrives. Never show made-up progress.
- Each screen has one obvious next action. Details are folded.
- Keep the same rules: nothing changes until a named person approves, and checks that did not run stay visible.

Not goals: chat with the AI, editing drafts on the page, a frontend framework or build step.

## Approaches

1. **Poll `/api/jobs` once a second, with steps in the reply (picked).** The page already polls. No new transport, and it survives a reload.
2. Server-sent events. Smoother, but it needs reconnect handling and holds a thread for each open tab.
3. Only better progress messages. Cheap, but it can't show thinking or code.

## Backend

- `pqshift/steps.py`, `Trail`: a thread-safe list of steps `{key, attempt, state: wait|live|ok|bad, seconds, detail, ...}`.
  It can be called with a message like the old `progress`, so the command line prints what it did before.
- `Question.listen(kind, text)`: a provider calls it with `thinking`, `writing` or `again` (the answer starts over).
  - Antigravity: `agent_thought_chunk` and `agent_message_chunk`.
  - Claude Code: `--output-format stream-json --include-partial-messages`, and the setting `showThinkingSummaries`.
  - Claude API: the stream's `thinking` and `text` events, with `thinking.display = "summarized"`.
- `checks.run_all(..., watch)` reports each named check as it waits, runs and ends.
- Draft steps: `tests` (if on), `read`, then `think`, `write`, `check` for each attempt.
  Opening: `get`, `scan`, `triage` (if AI is on), `rank`. Approving: `check`, `apply`.
- A draft record keeps its steps and thinking (the last 20,000 characters of each). The reviewed hash does not cover them.
- `/api/jobs` returns the steps. `/api/state` items get `becomes`, the algorithms the file should move to.

## Page

- Top bar: project name (opens another project), AI name (sign in, switch), a menu (plan, decision log, other findings).
- Left: "Needs you", "AI is working", "To fix, most urgent first", "Upgraded", then progress and the proposed deadlines.
- Right: one screen for each state: before a draft, working, your review, failed, rejected, upgraded, needs a person.
- Polling must not lose typed text, focus, scroll position or open sections. The page updates changed nodes only.
- All text from code and AI is inserted as text, never as HTML.
- Light and dark, phone width, keyboard, reduced motion.

## Order of work

1. `steps.py`, checks and drafter. 2. Providers. 3. Workspace, approval and the web API. 4. The page. 5. Tests, Docker, README.
