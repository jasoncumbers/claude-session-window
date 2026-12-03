# session-window: close Claude sessions before they run out of room

Long Claude Code sessions get worse as the context window fills up: answers get sloppier, earlier decisions get
forgotten, and a session that hits the wall mid-task loses its thread.

This hook watches how full the window is and steps in twice:

- **At 50%:** "Begin winding down." Claude starts nothing big, finishes or checkpoints what's in flight, and plans
  the close.
- **At 60%:** "Close now." Claude finishes the current step, then writes a handoff note (or runs your project's own
  `/handoff` or `/close` command) so the next session picks up exactly where this one left off.

Both lines can be changed.

Built by Jason Cumbers.

## Install

Requires [Claude Code](https://claude.com/claude-code) and python3. macOS and Linux.

```bash
git clone https://github.com/jasoncumbers/claude-session-window.git
cd claude-session-window
./install.sh
```

The installer writes only to your own Claude folder (`~/.claude`, or `$CLAUDE_CONFIG_DIR` if you set it):

```
~/.claude/skills/session-window/SKILL.md
~/.claude/hooks/session-window.py
three hook entries (UserPromptSubmit, PostToolUse, Stop) in ~/.claude/settings.json   (backed up first)
```

It starts working in your next Claude Code session. To check the hook itself:

```bash
python3 ~/.claude/hooks/session-window.py --selftest
```

## Settings (optional)

Create `~/.claude/session-window.json`:

```json
{
  "wind_down": 50,
  "close": 60,
  "windows": { "^my-custom-model": 400000 }
}
```

- `wind_down` and `close` are percents of the context window.
- `windows` maps a model id pattern (a regular expression) to its window size in tokens. Yours are checked first.
  Built in, from Anthropic's model table: every Claude 5 model, Opus 4.6 and later and Sonnet 4.6 and later at
  1,000,000 tokens; Haiku 4.5 and older Claude 4 models at 200,000. If you run an older model on a 1M window, add it
  here. Models it can't size, it stays silent for.

## How it behaves

- Each notice is given **once** per session. If the session gets compacted, they re-arm.
- At reply-end it blocks the stop once to deliver the notice. It can't loop.
- It never speaks inside subagents.
- It reads only the tail of the transcript (fast even on huge sessions) and fails silent: any error means no notice,
  never a broken session.
- Its small per-session state lives in `state/session-window/` inside your Claude folder; files older than 30 days
  are deleted.
- It also runs in headless `claude -p` runs: one that crosses the close line gets one "close now" notice before it
  ends.
- If you also use [keep-working](https://github.com/jasoncumbers/claude-keep-working), the two agree: at the close
  line Claude wraps up and ends with a `Closing:` line, which keep-working accepts.

Pairs well with [/create](https://github.com/jasoncumbers/claude-create-skill), whose projects come with `/handoff` and
`/close` commands this skill will use.

## Uninstall

```bash
./uninstall.sh
```

It removes the skill, the hook file, and only its own entries in `settings.json` (backed up first).

## License

MIT. See [LICENSE](LICENSE).
