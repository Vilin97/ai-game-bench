#!/usr/bin/env bash
# One-time setup: create a long-lived Claude subscription token and store it
# outside the repo, readable only by you. The bench loads it for `claude -p`.
# You only approve in the browser: the token is captured, tested and saved for you.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
cd "$(dirname "$0")/.."
dir="${XDG_CONFIG_HOME:-$HOME/.config}/ai-game-bench"
mkdir -p "$dir" && chmod 700 "$dir"
log="$(umask 077; mktemp "$dir/login.XXXXXX")"
trap 'rm -f "$log"' EXIT
read -r rows cols < <(stty size)

echo "Open the link below, approve, and paste the code back here if it asks for one."
echo "You don't need to copy the token it prints."
echo
script -q -e -c "claude setup-token" "$log"
clear
printf '\033[3J'
echo "Testing the token..."
uv run --quiet python scripts/save_claude_token.py "$log" "$dir/claude.env" "$rows" "$cols"
