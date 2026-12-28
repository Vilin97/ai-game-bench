"""Find the token in a recorded `claude setup-token` session, test it, and save it."""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pyte


def final_screen(recording: str, rows: int, cols: int) -> list[str]:
    """What the terminal showed at the end.

    Claude redraws only the characters that changed and jumps over the rest, so the raw output has
    gaps. Replaying it through a terminal emulator gives the text a person would see.
    """
    if recording.startswith("Script started"):  # header added by `script`
        recording = recording.partition("\n")[2]
    screen = pyte.HistoryScreen(cols, rows, history=5000, ratio=1)
    pyte.Stream(screen).feed(recording)
    above = ["".join(line[x].data for x in range(cols)) for line in screen.history.top]
    return [line.rstrip() for line in [*above, *screen.display]]


def find_wrapped(lines: list[str], start: str) -> str | None:
    """The last run of text beginning with `start`, joined over wrapped lines up to a blank or shorter one."""
    for i in reversed(range(len(lines))):
        if (at := lines[i].find(start)) < 0:
            continue
        parts = [lines[i][at:]]
        for line in lines[i + 1 :]:
            if not line.strip() or " " in line.strip():
                break
            parts.append(line.strip())
        return "".join(parts)
    return None


def find_token(recording: str, rows: int, cols: int) -> str | None:
    found = find_wrapped(final_screen(recording, rows, cols), "sk-ant-")
    return found if found and re.fullmatch(r"[\w-]+", found) else None


def works(token: str) -> bool:
    env = {"HOME": os.environ["HOME"], "PATH": os.environ["PATH"], "CLAUDE_CODE_OAUTH_TOKEN": token}
    cmd = ["claude", "-p", "Reply with exactly: ok", "--model", "claude-haiku-5-5", "--tools", ""]
    with tempfile.TemporaryDirectory() as cwd:
        return subprocess.run(cmd, env=env, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True).returncode == 0


def main() -> None:
    log, out, rows, cols = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    # newline="" keeps carriage returns, which the emulator needs.
    with log.open(errors="replace", newline="") as f:
        token = find_token(f.read(), rows, cols)
    if not token:
        sys.exit("No token was created. Run this again.")
    if not works(token):
        sys.exit(f"Claude rejected the token ({len(token)} characters), so nothing was saved. Tell Claude in the chat.")
    out.touch(mode=0o600)
    out.write_text(f"CLAUDE_CODE_OAUTH_TOKEN={token}\n")
    print(f"It works. Saved to {out}. You can close this tab.")


if __name__ == "__main__":
    main()
