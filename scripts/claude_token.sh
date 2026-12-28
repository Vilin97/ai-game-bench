#!/usr/bin/env bash
# One-time setup: create a long-lived Claude subscription token and store it
# outside the repo, readable only by you. The bench loads it for `claude -p`.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
dir="${XDG_CONFIG_HOME:-$HOME/.config}/ai-game-bench"
mkdir -p "$dir" && chmod 700 "$dir"

echo "Step 1: open the link below, approve, and paste the code back here if asked."
echo
claude setup-token
echo
echo "Step 2: copy the token printed above (starts with sk-ant-) and paste it here."
echo "It stays hidden while you paste. Then press Enter."
read -rs token
token="$(printf %s "$token" | tr -d '[:space:]')"
case "$token" in
  sk-ant-*) ;;
  *) echo "That does not look like a Claude token; nothing was saved. Run this again."; exit 1 ;;
esac
( umask 077; printf 'CLAUDE_CODE_OAUTH_TOKEN=%s\n' "$token" > "$dir/claude.env" )
clear
printf '\033[3J'
echo "Saved to $dir/claude.env. You can close this tab."
