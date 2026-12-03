---
name: session-window
description: Wind a session down and close it before its context runs out: wind down at 50%, close at 60% (both adjustable). Picks a handoff (the work continues next session) or a close (a finish line), runs the project's own /handoff or /close command if it has one, or writes a HANDOFF.md note if it doesn't. Use when the session-window hook's notice appears ("Session window: this session is at N%"), or when the user says "wind down", "wrap this session", "hand off", "close out", "we're near the limit".
---

# Session window: wind down at 50%, close at 60%

**Why:** as a session's context fills up, quality drops and mistakes creep in, and a session that hits the wall
mid-task loses its thread. Closing early with a written handoff means the next session starts fresh and knows exactly
where to pick up.

**The trigger is a hook, not memory.** `hooks/session-window.py` checks how full the context is on every prompt, tool
call and reply-end, and speaks once per line:
- **Wind-down line (default 50%):** "Begin winding down…"
- **Close line (default 60%):** "Wind down now and close…"

It is silent inside subagents and for models whose window size it doesn't know. If the session is compacted, both
notices re-arm. The lines can be changed in `~/.claude/session-window.json`.

## At the wind-down line

1. **Start no new large task.** Small steps that finish the current piece are fine; a new feature, research thread or
   refactor is not.
2. **Finish or checkpoint what's in flight.** Land each change fully checked, or leave it clearly unfinished. Never
   commit half-checked work as done.
3. **Background helpers:** tell every running agent to write its result to a file the next session can read. Write
   those paths down; they go in the handoff.
4. **Plan the close:** decide now whether this ends in a handoff or a close (below), so the close line is just doing it.

## At the close line

Finish the current step, then close. Don't start new work, and don't ask whether to close: the notice is the instruction.

### Handoff or close?

| Hand off when | Close when |
|---|---|
| the work continues next session | a finish line: the deliverable is done |
| items are mid-stream (half-built, waiting on a check) | end of day, or the user said they're done |
| background helpers are still running | nothing is in flight |

When unsure, hand off: it loses nothing, and the next session can still close.

### The project has its own commands

If the project has `/handoff` or `/close` commands (in `.claude/commands/`), run that command in full, as written.

### The project has none: the fallback

1. **Write or update a handoff note:** `HANDOFF.md` at the project root (or the next-steps file the project already
   uses). Cover:
   - **Done** this session.
   - **In flight:** uncommitted files, half-finished changes, running helpers.
   - **Next action:** the literal first step for the next session.
   - **Where reports landed:** the paths helpers wrote to.
2. **Commit only if the user has said commits are fine** in this project. Otherwise leave the changes staged and say so.
3. **Never push** unless the user has told you pushing is fine here.

## What to tell the user (end the turn with these lines)

> Closing: session at N%, closed with a handoff (or a close). Next session starts with: <next action>.
> Committed <hash>, or: changes left uncommitted for you to review.

The first line starts with `Closing:` so other stop checks (such as the keep-working hook) know the stop is on purpose.

If something needs the user's decision, that's a third line, and the only question.
