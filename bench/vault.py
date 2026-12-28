"""Back up the bench's secrets to Azure Key Vault and restore them on another machine.

The bench itself reads the local files, so unattended matches don't depend on an Azure sign-in.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .players import CONFIG_DIR

VAULT = os.environ.get("BENCH_VAULT", "vas-default")
SECRETS = {  # local file -> secret name
    "claude.env": "ai-game-bench-claude-env",
    "youtube_client.json": "ai-game-bench-youtube-client",
    "youtube_token.json": "ai-game-bench-youtube-token",
}


def _az(*args: str) -> str:
    p = subprocess.run(["az", "keyvault", "secret", *args, "--vault-name", VAULT], capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(f"Azure Key Vault: {p.stderr.strip()[-400:]}")
    return p.stdout


def push() -> None:
    """Save each local secret and read it back to confirm. Values never appear in the command line."""
    for file, name in SECRETS.items():
        path = CONFIG_DIR / file
        if not path.exists():
            print(f"skipped  {file} (not set up yet)")
            continue
        _az("set", "--name", name, "--file", str(path), "--encoding", "utf-8", "--output", "none")
        if _az("show", "--name", name, "--query", "value", "--output", "tsv").strip() != path.read_text().strip():
            raise SystemExit(f"{name} does not match {file} after saving")
        print(f"saved    {file} -> {VAULT}/{name}")


def pull() -> None:
    """Restore secrets that are missing here. Existing files are never overwritten."""
    CONFIG_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    stored = _az("list", "--query", "[].name", "--output", "tsv").split()
    for file, name in SECRETS.items():
        path: Path = CONFIG_DIR / file
        if path.exists():
            print(f"kept     {file} (already here)")
        elif name not in stored:
            print(f"missing  {name} is not in {VAULT}")
        else:
            value = _az("show", "--name", name, "--query", "value", "--output", "tsv").strip()
            path.touch(mode=0o600)
            path.write_text(value + "\n")
            print(f"restored {file}")
