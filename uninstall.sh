#!/usr/bin/env bash
# Removes the session-window skill, its hook file, and its hook entries in settings.json (backed up first).
# It removes only what this repo's install.sh put there.
set -euo pipefail
NAME="session-window"
MARK=".installed-by-claude-$NAME"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLAUDE_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
CLAUDE_DIR="${CLAUDE_DIR%/}"
SKILL_DIR="$CLAUDE_DIR/skills/$NAME"
HOOK="$CLAUDE_DIR/hooks/$NAME.py"

SIGN="installed-from: claude-$NAME"
if ! python3 -c 'import json' >/dev/null 2>&1; then
  echo "python3 is needed to remove the hook entries from settings.json safely. Nothing was changed."
  exit 1
fi
# Entries first (only this repo's exact hook command); the hook file is deleted only after its entries are gone,
# and only if it carries this repo's signature line.
python3 "$SRC/tools/register.py" remove "$CLAUDE_DIR/settings.json" "$HOOK"
if [[ -e "$HOOK" ]]; then
  if grep -q "$SIGN" "$HOOK" 2>/dev/null; then rm -f "$HOOK"; else echo "$HOOK isn't this repo's file, so it was left alone."; fi
fi
if [[ -e "$SKILL_DIR/$MARK" ]]; then
  rm -rf "$SKILL_DIR"
elif [[ -e "$SKILL_DIR" ]]; then
  echo "$SKILL_DIR wasn't installed by this repo, so it was left alone."
fi
echo "Removed $NAME from $CLAUDE_DIR (whatever of it was there)."
