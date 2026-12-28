"""Find the token in a recorded `claude setup-token` session, test it, and save it."""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def find_token(recording: str) -> str | None:
    """The last token shown. Narrow terminals wrap it over several lines, up to a blank line."""
    text = re.sub(r"\x1b\[(\d*)C", lambda m: " " * int(m[1] or 1), recording)  # cursor moves used as spaces
    text = re.sub(r"\x1b(\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(\x07|\x1b\\)|[@-_])", "", text).replace("\r", "")
    found = re.findall(r"sk-ant-[\w-]+(?:[ ]*\n[ ]*[\w-]+(?=[ ]*(?:\n|$)))*", text)
    return re.sub(r"\s", "", found[-1]) if found else None


def works(token: str) -> bool:
    env = {"HOME": os.environ["HOME"], "PATH": os.environ["PATH"], "CLAUDE_CODE_OAUTH_TOKEN": token}
    cmd = ["claude", "-p", "Reply with exactly: ok", "--model", "claude-haiku-5-5", "--tools", ""]
    with tempfile.TemporaryDirectory() as cwd:
        return subprocess.run(cmd, env=env, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True).returncode == 0


def main() -> None:
    log, out = map(Path, sys.argv[1:])
    token = find_token(log.read_text(errors="replace"))
    if not token:
        sys.exit("No token was created. Run this again.")
    if not works(token):
        sys.exit(f"Claude rejected the token ({len(token)} characters), so nothing was saved. Tell Claude in the chat.")
    out.touch(mode=0o600)
    out.write_text(f"CLAUDE_CODE_OAUTH_TOKEN={token}\n")
    print(f"It works. Saved to {out}. You can close this tab.")


if __name__ == "__main__":
    main()
