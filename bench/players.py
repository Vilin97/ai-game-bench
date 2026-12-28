"""Players: AI models reached through their subscription CLIs, plus built-in baselines.

A player spec is `provider:model[@effort]`, for example `claude:claude-haiku-5-5`,
`codex:gpt-6.3-astra@low`, `agy:gemini-4-carbon-low`, `baseline:rule28`, `baseline:random`.

Every model gets the same text prompt, no tools and no memory between calls.
"""

from __future__ import annotations

import json
import os
import random
import shlex
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "ai-game-bench"


class ProviderError(RuntimeError):
    """The provider could not answer (login, rate limit, outage). Never the model's fault."""


@dataclass
class Reply:
    text: str
    seconds: float
    usage: dict = field(default_factory=dict)  # input, output, reasoning tokens
    model: str = ""  # model the provider says it used


@dataclass(frozen=True)
class Spec:
    provider: str
    model: str
    effort: str | None = None

    @classmethod
    def parse(cls, text: str) -> Spec:
        provider, sep, rest = text.partition(":")
        if not sep or provider not in PROVIDERS:
            raise ValueError(f"bad player {text!r}: want provider:model, provider in {list(PROVIDERS)}")
        model, _, effort = rest.partition("@")
        return cls(provider, model, effort or None)

    def __str__(self) -> str:
        return f"{self.provider}:{self.model}" + (f"@{self.effort}" if self.effort else "")

    @property
    def is_baseline(self) -> bool:
        return self.provider == "baseline"


def _env() -> dict[str, str]:
    """A small clean environment, so results don't depend on the shell that started the match."""
    env = {k: os.environ[k] for k in ("HOME", "USER", "LANG", "XDG_CONFIG_HOME") if k in os.environ}
    env["PATH"] = f"{Path.home()}/.local/bin:/usr/local/bin:/usr/bin:/bin"
    return env


def _run(cmd: list[str], stdin: str, timeout: float, env: dict[str, str] | None = None) -> tuple[str, float]:
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="bench-") as cwd:  # empty dir: no project files leak in
        try:
            p = subprocess.run(
                cmd, input=stdin, capture_output=True, text=True, timeout=timeout, cwd=cwd, env=env or _env()
            )
        except FileNotFoundError as e:
            raise ProviderError(f"{cmd[0]} is not installed") from e
        except subprocess.TimeoutExpired as e:
            raise ProviderError(f"{cmd[0]} gave no answer in {timeout:.0f}s") from e
    if p.returncode != 0:
        raise ProviderError(f"{cmd[0]} exited {p.returncode}: {(p.stdout + p.stderr).strip()[-600:]}")
    return p.stdout, time.monotonic() - start


def over_ssh(host: str, cmd: list[str], timeout: float) -> list[str]:
    """Run `cmd` on `host`, in a folder of its own, with the prompt still arriving on stdin."""
    remote = f'export PATH="$HOME/.local/bin:$PATH"; d="$HOME/.cache/ai-game-bench"; mkdir -p "$d" && cd "$d" && '
    remote += f"exec timeout {timeout:.0f} {shlex.join(cmd)}"
    # Keep-alives make a silently dropped connection fail within 15 s, so the call is retried.
    options = ["BatchMode=yes", "ConnectTimeout=15", "ServerAliveInterval=5", "ServerAliveCountMax=3"]
    return ["ssh", *(x for o in options for x in ("-o", o)), host, f"bash -c {shlex.quote(remote)}"]


def ask_claude(spec: Spec, system: str, prompt: str, timeout: float) -> Reply:
    env = _env()
    # Claude runs here with a saved token, or on another machine that is already logged in.
    host_file, token_file = CONFIG_DIR / "claude_host", CONFIG_DIR / "claude.env"
    if not host_file.exists() and token_file.exists():
        key, _, value = token_file.read_text().strip().partition("=")
        env[key] = value
    cmd = ["claude", "-p", "--model", spec.model, "--system-prompt", system, "--tools", ""]
    cmd += ["--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands"]
    cmd += ["--no-session-persistence", "--output-format", "json"]
    if spec.effort:
        cmd += ["--effort", spec.effort]
    if host_file.exists():
        cmd = over_ssh(host_file.read_text().strip(), cmd, timeout)
    out, seconds = _run(cmd, prompt, timeout, env)
    data = json.loads(out[out.index("{") :])
    if data.get("is_error"):
        raise ProviderError(f"claude: {data.get('result')}")
    u = data["usage"]
    used = data.get("modelUsage") or {}
    # Claude Code may also call a small helper model; the player is the one that wrote the most.
    model = max(used, key=lambda m: used[m].get("outputTokens", 0)) if used else ""
    return Reply(
        data["result"],
        seconds,
        {
            "input": u["input_tokens"] + u["cache_read_input_tokens"] + u["cache_creation_input_tokens"],
            "output": u["output_tokens"],
            "reasoning": (u.get("output_tokens_details") or {}).get("thinking_tokens", 0),
        },
        model,
    )


def ask_codex(spec: Spec, system: str, prompt: str, timeout: float) -> Reply:
    cmd = ["codex", "exec", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check"]
    cmd += ["-s", "read-only", "--json", "-m", spec.model]
    if spec.effort:
        cmd += ["-c", f'model_reasoning_effort="{spec.effort}"']
    out, seconds = _run([*cmd, "-"], f"{system}\n\n{prompt}", timeout)
    text, usage = "", {}
    for line in out.splitlines():
        if not line.startswith("{"):
            continue
        event = json.loads(line)
        if event["type"] == "item.completed" and event["item"]["type"] == "agent_message":
            text = event["item"]["text"]
        elif event["type"] == "turn.completed":
            u = event["usage"]
            usage = {
                "input": u["input_tokens"],
                "output": u["output_tokens"],
                "reasoning": u.get("reasoning_output_tokens", 0),
            }
        elif event["type"] in ("turn.failed", "error"):
            raise ProviderError(f"codex: {json.dumps(event)[:600]}")
    if not usage:
        raise ProviderError(f"codex gave no answer: {out[-600:]}")
    return Reply(text, seconds, usage)  # codex does not report which model answered


def ask_agy(spec: Spec, system: str, prompt: str, timeout: float) -> Reply:
    cmd = ["agy", "-p", f"{system}\n\n{prompt}", "--model", spec.model, "--sandbox"]
    cmd += ["--disable-slash-commands", "--output-format", "json"]
    if spec.effort:
        cmd += ["--effort", spec.effort]
    out, seconds = _run(cmd, "", timeout)
    data = json.loads(out[out.index("{") :])
    if data.get("status") != "SUCCESS":
        raise ProviderError(f"agy: {out[-600:]}")
    u = data["usage"]
    usage = {"input": u["input_tokens"], "output": u["output_tokens"], "reasoning": u.get("thinking_tokens", 0)}
    return Reply(data["response"], seconds, usage)  # agy does not report which model answered


PROVIDERS = {"claude": ask_claude, "codex": ask_codex, "agy": ask_agy, "baseline": None}


def ask(spec: Spec, system: str, prompt: str, timeout: float = 300, attempts: int = 4) -> Reply:
    """Ask a model, retrying provider failures with a growing pause before giving up."""
    for attempt in range(attempts):
        try:
            return PROVIDERS[spec.provider](spec, system, prompt, timeout)
        except ProviderError:
            if attempt == attempts - 1:
                raise
            time.sleep(5 * 3**attempt + random.random())
    raise AssertionError("unreachable")
