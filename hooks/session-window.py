#!/usr/bin/env python3
# installed-from: claude-session-window (https://github.com/jasoncumbers/claude-session-window)
"""Session window guard: a Claude Code hook. Wind down at 50% of the context window, close at 60%.

Why: quality drops and mistakes rise as a session's context fills up, and a session that hits the wall mid-task loses
its thread. Wrapping up early, with a written handoff, means the next session starts clean and knows exactly where to
pick up.

What it does: reads how full the session's context window is (from the last reply's token usage in the transcript) and
tells Claude, once each:
  wind_down (default 50%): start nothing big, finish or checkpoint what's in flight, plan the close.
  close     (default 60%): finish the current step, then hand off or close (skill: session-window).
A session first seen past the close line gets only the close notice. If the percent later drops well below the
wind-down line (the session was compacted), both notices re-arm.

Events: UserPromptSubmit and PostToolUse get the notice as added context (nothing is blocked). Stop gets
{"decision": "block"} with the notice, only if it wasn't delivered yet and stop_hook_active is false, so it can't loop.

Silent when: the model's window size is unknown, the hook fires inside a subagent, or anything fails. Always exits 0.

Per-session state lives in <claude folder>/state/session-window/ (files older than 30 days are deleted).

Settings (optional), in <claude folder>/session-window.json:
  {"wind_down": 50, "close": 60, "windows": {"<regex on the model id>": <tokens>, ...}}
Your "windows" entries are checked before the built-in ones. Test it with:  python3 session-window.py --selftest
"""
import json
import os
import re
import sys
import tempfile

CLAUDE_DIR = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
CONFIG = os.environ.get("SESSION_WINDOW_CONFIG") or os.path.join(CLAUDE_DIR, "session-window.json")
STATE_DIR = os.environ.get("SESSION_WINDOW_STATE_DIR") or os.path.join(CLAUDE_DIR, "state", "session-window")
EVENTS = ("UserPromptSubmit", "PostToolUse", "Stop")
SESSION_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
TAIL_BYTES = 6_000_000

# Built-in context window sizes by model id, from Anthropic's model table (checked 2026-12). First match wins; a model
# that matches nothing is unknown, and the hook stays silent for it. Add your own in session-window.json.
DEFAULT_WINDOWS = [
    (r"\[1m\]", 1_000_000),                                              # a session explicitly on a 1M window
    (r"(^|[.:/])claude-(opus|sonnet|haiku|fable|mythos)-5(\b|-)", 1_000_000),      # Claude 5 family
    (r"(^|[.:/])claude-(opus-4-[6-9]|sonnet-4-[6-9])(\b|-)", 1_000_000),           # Opus 4.6+, Sonnet 4.6+
    (r"(^|[.:/])claude-haiku-4-5(\b|-)", 200_000),                                # Haiku 4.5
    (r"(^|[.:/])claude-(opus|sonnet)-4(-[0-5])?(\b|-)", 200_000),                 # older Claude 4: the standard window
]
STATE_MAX_AGE_DAYS = 30


def load_config():
    cfg = {"wind_down": 50, "close": 60, "windows": []}
    try:
        with open(CONFIG, encoding="utf-8") as f:
            user = json.load(f)
        if isinstance(user, dict):
            if isinstance(user.get("wind_down"), (int, float)):
                cfg["wind_down"] = int(user["wind_down"])
            if isinstance(user.get("close"), (int, float)):
                cfg["close"] = int(user["close"])
            if isinstance(user.get("windows"), dict):
                cfg["windows"] = [(k, int(v)) for k, v in user["windows"].items() if isinstance(v, (int, float))]
    except (OSError, ValueError):
        pass
    if not 0 < cfg["wind_down"] < cfg["close"] <= 100:
        cfg["wind_down"], cfg["close"] = 50, 60
    return cfg


def window_for(model, cfg):
    for pattern, tokens in cfg["windows"] + DEFAULT_WINDOWS:
        try:
            if re.search(pattern, model or ""):
                return tokens
        except re.error:
            continue
    return None


def transcript_tail(path):
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(max(0, size - TAIL_BYTES))
            return f.read().split(b"\n")
    except Exception:
        return []


def percent(lines, cfg):
    """Whole-number percent of the window used by the last main-thread reply, or None."""
    for raw in reversed(lines):
        try:
            d = json.loads(raw)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        msg = d.get("message")
        if d.get("type") != "assistant" or d.get("isSidechain") or not isinstance(msg, dict):
            continue
        u = msg.get("usage")
        if not isinstance(u, dict):
            continue
        used = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        if used > 0:
            win = window_for(msg.get("model"), cfg)
            return min(100, round(used * 100 / win)) if win else None
    return None


def notice(kind, pct, cfg):
    if kind == "close":
        return (f"Session window: this session is at {pct}% of its context. Wind down now and close: hand off if the "
                f"work continues next session, close if this is a finish line (skill: session-window). Finish the "
                f"current step first; don't start new work.")
    return (f"Session window: this session is at {pct}% of its context. Begin winding down: start no new large task, "
            f"finish or checkpoint what's in flight, have helpers save their results to files, and plan the close. "
            f"At {cfg['close']}% close the session (skill: session-window).")


def prune_state(folder):
    """Delete per-session state files older than STATE_MAX_AGE_DAYS (best effort)."""
    import time
    cutoff = time.time() - STATE_MAX_AGE_DAYS * 86400
    try:
        for name in os.listdir(folder):
            p = os.path.join(folder, name)
            if name.endswith(".json") and os.path.getmtime(p) < cutoff:
                os.unlink(p)
    except OSError:
        pass


def save_state(path, state):
    if not os.path.exists(path):
        prune_state(os.path.dirname(path))            # a new session: tidy up old ones
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(state, f)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except Exception:
            pass
        raise


def decide(data):
    """The hook's output as a dict, or None for silence."""
    if not isinstance(data, dict):
        return None
    event = data.get("hook_event_name")
    if event not in EVENTS or data.get("agent_id"):
        return None                                   # not ours, or inside a subagent
    if event == "Stop" and data.get("stop_hook_active"):
        return None                                   # already continuing from a Stop block: never loop
    sid = data.get("session_id")
    tp = data.get("transcript_path") or ""
    if not isinstance(sid, str) or not SESSION_ID.match(sid) or not tp or f"{os.sep}subagents{os.sep}" in tp:
        return None

    cfg = load_config()
    pct = percent(transcript_tail(tp), cfg)
    if pct is None:
        return None

    path = os.path.join(STATE_DIR, sid + ".json")
    state, corrupt = {}, False
    if os.path.exists(path):
        try:
            with open(path) as f:
                state = json.load(f)
            if not isinstance(state, dict) or not isinstance(state.get("fired", []), list):
                raise ValueError
        except Exception:
            state, corrupt = {}, True
    fired = [x for x in state.get("fired", []) if x in ("wind_down", "close")]

    if corrupt:                                       # unknown what was delivered: repair quietly, speak next event
        save_state(path, {"fired": []})
        return None
    rearm_below = max(1, cfg["wind_down"] - 5)
    if fired and pct < rearm_below:                   # compacted: the window is fresh again, re-arm both notices
        save_state(path, {"fired": []})
        return None

    kind = "close" if pct >= cfg["close"] else "wind_down" if pct >= cfg["wind_down"] else None
    if kind is None or kind in fired:
        return None
    save_state(path, {"fired": sorted(set(fired) | {"wind_down", kind})})   # saved first: a failed save means no
    text = notice(kind, pct, cfg)                                           # notice, never a repeat on every call
    if event == "Stop":
        return {"decision": "block", "reason": text}
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}


def main():
    try:
        out = decide(json.load(sys.stdin))
    except Exception:
        return
    if out:
        sys.stdout.write(json.dumps(out))


# ---------------------------------------------------------------- selftest

def selftest():
    import shutil
    import subprocess
    import time
    root = tempfile.mkdtemp(prefix="session-window-test-")
    env = {**os.environ, "SESSION_WINDOW_STATE_DIR": os.path.join(root, "state"),
           "SESSION_WINDOW_CONFIG": os.path.join(root, "none.json")}
    results = []

    def transcript(name, pct, model="claude-opus-5-5", sidechain=False, pad=0, window=1_000_000):
        p = os.path.join(root, name + ".jsonl")
        used = pct * window // 100
        recs = [{"type": "user", "isSidechain": sidechain, "message": {"role": "user", "content": "hi"}}]
        if pad:
            recs.append({"type": "user", "message": {"content": "x" * pad}})
        recs.append({"type": "assistant", "isSidechain": sidechain, "message": {
            "model": model, "usage": {"input_tokens": 10, "cache_creation_input_tokens": 0,
                                      "cache_read_input_tokens": used - 10}}})
        with open(p, "w") as f:
            f.write("\n".join(json.dumps(r) for r in recs) + "\n")
        return p

    def run(raw, extra_env=None):
        t = time.time()
        r = subprocess.run([sys.executable, os.path.realpath(__file__)], input=raw, capture_output=True, text=True,
                           env={**env, **(extra_env or {})}, timeout=10)
        return r.returncode, r.stdout, int((time.time() - t) * 1000)

    def hook(sid, tp, event="PostToolUse", extra_env=None, **extra):
        return run(json.dumps({"session_id": sid, "transcript_path": tp, "hook_event_name": event, **extra}), extra_env)

    def check(name, got, want_kind, want_pct=None):
        code, out, ms = got
        ok = code == 0
        if want_kind is None:
            ok = ok and out == ""
        else:
            try:
                d = json.loads(out)
                text = d.get("reason") or d["hookSpecificOutput"]["additionalContext"]
                ok = ok and (("Wind down now" in text) if want_kind == "close" else ("Begin winding down" in text))
                ok = ok and f"at {want_pct}%" in text
            except Exception:
                ok = False
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  {name}  ({ms} ms)")

    a = "sess-a"
    check("40% -> nothing", hook(a, transcript("a40", 40), "UserPromptSubmit"), None)
    check("49% -> nothing", hook(a, transcript("a49", 49)), None)
    check("52% -> wind-down", hook(a, transcript("a52", 52), "UserPromptSubmit"), "wind_down", 52)
    check("52% again -> nothing (once)", hook(a, transcript("a52", 52)), None)
    check("55% Stop -> nothing (already delivered)", hook(a, transcript("a55", 55), "Stop"), None)
    check("61% -> close", hook(a, transcript("a61", 61)), "close", 61)
    check("63% -> nothing (once)", hook(a, transcript("a63", 63), "UserPromptSubmit"), None)

    b = "sess-b"
    check("62% Stop with stop_hook_active -> nothing", hook(b, transcript("b62", 62), "Stop", stop_hook_active=True),
          None)
    check("62% Stop -> close", hook(b, transcript("b62", 62), "Stop"), "close", 62)
    code, out, _ = hook("sess-b2", transcript("b62", 62), "Stop")
    results.append(json.loads(out or "{}").get("decision") == "block")
    print(f"{'PASS' if results[-1] else 'FAIL'}  Stop output carries decision=block")
    check("first seen past close: wind-down never follows", hook(b, transcript("b52", 52), "UserPromptSubmit"), None)

    check("subagent (sidechain) transcript -> nothing", hook("sess-c", transcript("c70", 70, sidechain=True)), None)
    check("agent_id set -> nothing", hook("sess-c2", transcript("c70m", 70), agent_id="abc"), None)
    check("unknown model -> nothing", hook("sess-d", transcript("d70", 70, model="some-other-model")), None)
    check("Sonnet 4.5 uses a 200k window",
          hook("sess-d4", transcript("d4", 55, model="claude-sonnet-4-5", window=200_000)), "wind_down", 55)
    check("Haiku 4.5 uses a 200k window",
          hook("sess-d5", transcript("d5", 55, model="claude-haiku-4-5", window=200_000)), "wind_down", 55)
    check("Opus 4.8 uses a 1M window (12% -> silent)",
          hook("sess-d6", transcript("d6", 12, model="claude-opus-4-8")), None)
    check("Opus 4.8 at 61% of 1M -> close",
          hook("sess-d7", transcript("d7", 61, model="claude-opus-4-8")), "close", 61)
    check("Sonnet 4.6 uses a 1M window",
          hook("sess-d8", transcript("d8", 52, model="claude-sonnet-4-6")), "wind_down", 52)
    check("a Bedrock id is sized too",
          hook("sess-db", transcript("db", 52, model="us.anthropic.claude-opus-4-8")), "wind_down", 52)
    check("Mythos 5.2 uses a 1M window",
          hook("sess-d9", transcript("d9", 52, model="claude-mythos-5-2")), "wind_down", 52)
    check("bad session id -> nothing", hook("../evil", transcript("e70", 70)), None)

    os.makedirs(env["SESSION_WINDOW_STATE_DIR"], exist_ok=True)
    with open(os.path.join(env["SESSION_WINDOW_STATE_DIR"], "sess-f.json"), "w") as f:
        f.write("{not json")
    check("corrupted state -> nothing", hook("sess-f", transcript("f52", 52)), None)
    check("...then recovers -> wind-down", hook("sess-f", transcript("f52", 52)), "wind_down", 52)
    check("missing transcript -> nothing", hook("sess-g", os.path.join(root, "nope.jsonl")), None)
    check("garbage stdin -> nothing", run("\x00 not json"), None)
    check("empty stdin -> nothing", run(""), None)
    check("unrelated event -> nothing", hook("sess-h", transcript("h70", 70), "SessionStart"), None)

    check("compacted to 20% -> nothing (re-arm)", hook(a, transcript("a20", 20)), None)
    check("climbs to 51% again -> wind-down again", hook(a, transcript("a51", 51)), "wind_down", 51)

    cfgp = os.path.join(root, "cfg.json")
    with open(cfgp, "w") as f:
        json.dump({"wind_down": 30, "close": 40, "windows": {"^my-model$": 100_000}}, f)
    ce = {"SESSION_WINDOW_CONFIG": cfgp}
    check("custom thresholds: 35% -> wind-down", hook("sess-i", transcript("i35", 35), extra_env=ce), "wind_down", 35)
    check("custom window for a custom model",
          hook("sess-j", transcript("j45", 45, model="my-model", window=100_000), extra_env=ce), "close", 45)

    code, out, ms = hook("sess-big", transcript("big", 64, pad=9_000_000))
    ok = code == 0 and "Wind down now" in out and ms < 500
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  9 MB transcript at 64% -> close in {ms} ms (< 500)")

    print(f"\n{sum(results)}/{len(results)} passed")
    shutil.rmtree(root, ignore_errors=True)
    return 0 if all(results) else 1


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(selftest())
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
