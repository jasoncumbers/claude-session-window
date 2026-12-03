#!/usr/bin/env bash
# Installs the session-window skill and its hook into your own Claude Code folder.
# It writes only:
#   <claude folder>/skills/session-window/
#   <claude folder>/hooks/session-window.py
#   its hook entries in <claude folder>/settings.json (your settings are backed up first)
# Your claude folder is $CLAUDE_CONFIG_DIR if you set it, otherwise ~/.claude. Run uninstall.sh to remove it all.
set -euo pipefail

NAME="session-window"
TIMEOUT=5
EVENTS=(UserPromptSubmit PostToolUse Stop)
MARK=".installed-by-claude-$NAME"

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLAUDE_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
CLAUDE_DIR="${CLAUDE_DIR%/}"
SETTINGS="$CLAUDE_DIR/settings.json"
SKILL_DIR="$CLAUDE_DIR/skills/$NAME"
HOOK="$CLAUDE_DIR/hooks/$NAME.py"

if ! python3 -c 'import json, sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
  echo "A working python3 (3.8 or newer) is required. On macOS, run: xcode-select --install"
  echo "Nothing was installed."
  exit 1
fi

if [[ -e "$SKILL_DIR" && ! -e "$SKILL_DIR/$MARK" ]]; then
  echo "$SKILL_DIR already exists and wasn't installed by this repo. Nothing was changed."
  echo "Rename or remove that folder yourself if you want this one instead."
  exit 1
fi
SIGN="installed-from: claude-$NAME"
if [[ -e "$HOOK" ]] && ! grep -q "$SIGN" "$HOOK" 2>/dev/null; then
  echo "$HOOK already exists and wasn't installed by this repo. Nothing was changed."
  exit 1
fi
if [[ -e "$SKILL_DIR" && "${1:-}" != "--force" ]]; then
  echo "$NAME is already installed. Re-run with --force to update it."
  exit 1
fi

# Check the settings file can take every hook entry before copying anything.
python3 "$SRC/tools/register.py" check "$SETTINGS" "${EVENTS[@]}"

mkdir -p "$CLAUDE_DIR/skills" "$CLAUDE_DIR/hooks"
rm -rf "$SKILL_DIR"
cp -R "$SRC/skill/$NAME" "$SKILL_DIR"
touch "$SKILL_DIR/$MARK"
cp "$SRC/hooks/$NAME.py" "$HOOK"
python3 "$SRC/tools/register.py" add "$SETTINGS" "$HOOK" "$TIMEOUT" "${EVENTS[@]}"

echo
echo "Installed $NAME into $CLAUDE_DIR"
echo "Check it works:  python3 \"$HOOK\" --selftest"
echo "It takes effect in your next Claude Code session."
