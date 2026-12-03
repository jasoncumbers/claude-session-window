#!/usr/bin/env python3
"""Add or remove one hook's entries in a Claude Code settings.json, safely.

    register.py check  <settings.json> <Event> [<Event> ...]
    register.py add    <settings.json> <hook-file> <timeout> <Event> [<Event> ...]
    register.py remove <settings.json> <hook-file>

check:  exit 0 if every named event can be registered without touching anything else; else say why and exit 1.
add:    registers <hook-file> under each event in ONE write. An event that already runs this exact file is left alone
        (so a reinstall never doubles a hook). Hooks that run some other file are never touched.
remove: deletes every hook entry whose command runs this exact file, then drops groups and events left empty.
        Prints how many it removed (0 if none).

Safety:
- A settings file that exists but isn't valid JSON, or has an unexpected shape, is never touched: exit 1.
- Before any change, the current file is copied to settings.json.bak-<timestamp> (never overwriting an older backup).
- The new contents are written through a symlink if settings.json is one, keep the file's mode, and are written to a
  temp file and moved into place, so a crash can't leave half a file. Non-ASCII text stays as written.
- Every other setting and every other hook is kept as it was.

The hook command it writes only runs the hook while the file exists, so a hook file deleted by hand can never leave
Claude Code blocked:   if [ -f '<file>' ]; then python3 '<file>'; fi   (the path shell-quoted)
"""
import json
import os
import re
import shlex
import shutil
import stat
import sys
import tempfile
import time


def fail(msg):
    print(msg, file=sys.stderr)
    sys.exit(1)


def load(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        fail(f"Can't read {path} as JSON ({e}). Nothing was changed. Fix the file, then run this again.")
    if not isinstance(data, dict):
        fail(f"{path} isn't a JSON object. Nothing was changed.")
    if not isinstance(data.get("hooks", {}), dict):
        fail(f"'hooks' in {path} isn't an object. Nothing was changed.")
    return data


def validate(data, path, events):
    for event in events:
        groups = data.get("hooks", {}).get(event, [])
        if not isinstance(groups, list):
            fail(f"hooks.{event} in {path} isn't a list. Nothing was changed.")
        for g in groups:
            if not isinstance(g, dict) or not isinstance(g.get("hooks", []), list):
                fail(f"An entry under hooks.{event} in {path} has an unexpected shape. Nothing was changed.")
            for h in g.get("hooks", []):
                if not isinstance(h, dict) or not isinstance(h.get("command", ""), str):
                    fail(f"A hook under hooks.{event} in {path} has an unexpected shape. Nothing was changed.")


def save(path, data):
    real = os.path.realpath(path)                       # write through a symlink, never replace it
    folder = os.path.dirname(real)
    os.makedirs(folder, exist_ok=True)
    mode = None
    if os.path.exists(real):
        mode = stat.S_IMODE(os.stat(real).st_mode)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup, n = f"{real}.bak-{stamp}", 1
        while os.path.exists(backup):                   # never overwrite an earlier backup
            backup, n = f"{real}.bak-{stamp}-{n}", n + 1
        shutil.copy2(real, backup)
        print(f"Backed up your settings to {backup}")
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".settings-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.chmod(tmp, mode if mode is not None else 0o644)
        os.replace(tmp, real)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def runs_file(command, hook_file):
    """True when a hook command is the one this tool writes for this exact file."""
    return isinstance(command, str) and command == command_for(hook_file)


def command_for(hook_file):
    q = shlex.quote(hook_file)
    return f"if [ -f {q} ]; then python3 {q}; fi"


def check(path, events):
    validate(load(path), path, events)


def add(path, hook_file, timeout, events):
    data = load(path)
    validate(data, path, events)
    name = os.path.basename(hook_file)
    changed = []
    for event in events:
        groups = data.setdefault("hooks", {}).setdefault(event, [])
        already = any(runs_file(h.get("command"), hook_file) for g in groups for h in g.get("hooks", []))
        if already:
            print(f"{event}: a {name} hook is already registered; left as is.")
            continue
        groups.append({"hooks": [{"type": "command", "command": command_for(hook_file), "timeout": int(timeout)}]})
        changed.append(event)
    if changed:
        save(path, data)
        print(f"Registered {name} for {', '.join(changed)} in {path}")


def remove(path, hook_file):
    if not os.path.exists(path):
        print("0 hook entries removed (no settings file).")
        return
    data = load(path)
    hooks = data.get("hooks", {})
    removed = 0
    for event in list(hooks):
        groups = hooks[event]
        if not isinstance(groups, list):
            continue
        kept_groups = []
        for g in groups:
            if not isinstance(g, dict) or not isinstance(g.get("hooks"), list):
                kept_groups.append(g)
                continue
            kept = [h for h in g["hooks"] if not (isinstance(h, dict) and runs_file(h.get("command"), hook_file))]
            removed += len(g["hooks"]) - len(kept)
            if kept:
                kept_groups.append({**g, "hooks": kept})
        if kept_groups:
            hooks[event] = kept_groups
        else:
            del hooks[event]
    if removed:
        if not hooks:
            data.pop("hooks", None)
        save(path, data)
    print(f"{removed} hook entries removed.")


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) >= 3 and a[0] == "check":
        check(a[1], a[2:])
    elif len(a) >= 5 and a[0] == "add":
        add(a[1], a[2], a[3], a[4:])
    elif len(a) == 3 and a[0] == "remove":
        remove(a[1], a[2])
    else:
        sys.exit(__doc__)
