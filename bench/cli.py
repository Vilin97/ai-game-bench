"""Command line: play, analyze, render and upload matches, one step at a time or all at once."""

from __future__ import annotations

import argparse
import json
import secrets
from pathlib import Path

from . import analysis, match, players, render, vault, youtube

RUNS = Path("runs")


def check() -> int:
    """Ask each provider one trivial question and report what is missing."""
    bad = 0
    for text in ("claude:claude-haiku-5-5", "claude:claude-sonnet-5-6", "codex:gpt-6.3-astra@low", "agy:gemini-4-carbon-low"):
        spec = players.Spec.parse(text)
        try:
            r = players.ask(spec, "Answer briefly.", "Reply with exactly: ok", timeout=120, attempts=1)
            print(f"ok       {text}  {r.seconds:.1f}s  {r.model}")
        except players.ProviderError as e:
            bad += 1
            print(f"MISSING  {text}\n         {str(e)[-300:]}")
    signed_in = youtube.TOKEN.exists()
    print(f"{'ok      ' if signed_in else 'MISSING '} youtube sign-in")
    return int(bad > 0 or not signed_in)


def main() -> None:
    parser = argparse.ArgumentParser(prog="bench", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (("play", "play one match"), ("run", "play, analyze and render one match")):
        p = sub.add_parser(name, help=text)
        p.add_argument("players", nargs=2, help="provider:model[@effort]; the first one starts")
        p.add_argument("--seed", type=int, help="dice seed (default: random)")
        if name == "run":
            p.add_argument("--upload", choices=["private", "unlisted", "public"], help="also upload to YouTube")
    for name, text in (
        ("resume", "continue an interrupted match"),
        ("analyze", "rebuild the analysis"),
        ("render", "rebuild the video"),
    ):
        sub.add_parser(name, help=text).add_argument("run", type=Path)
    p = sub.add_parser("upload", help="upload a rendered match to YouTube")
    p.add_argument("run", type=Path)
    p.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    p.add_argument("--dry-run", action="store_true", help="print the title and description only")
    sub.add_parser("youtube-login", help="one-time YouTube sign-in")
    p = sub.add_parser("secrets", help="save secrets to Azure Key Vault, or restore them from it")
    p.add_argument("direction", choices=["push", "pull"])
    sub.add_parser("check", help="test every login the bench needs")
    a = parser.parse_args()

    if a.command in ("play", "run"):
        specs = [players.Spec.parse(x) for x in a.players]
        seed = secrets.randbelow(10**6) if a.seed is None else a.seed
        run = match.new_run_dir(RUNS, specs, seed)
        print(f"match folder: {run}")
        match.play(specs, seed, run)
        if a.command == "run":
            analysis.analyze(run)
            print((run / "report.md").read_text())
            print(render.render(run))
            if a.upload:
                print(youtube.upload(run, a.upload))
    elif a.command == "resume":
        start = json.loads((a.run / "match.jsonl").read_text().split("\n", 1)[0])
        match.play([players.Spec.parse(x) for x in start["players"]], start["seed"], a.run)
    elif a.command == "analyze":
        analysis.analyze(a.run)
        print((a.run / "report.md").read_text())
    elif a.command == "render":
        print(render.render(a.run))
    elif a.command == "upload":
        if a.dry_run:
            print(json.dumps(youtube.metadata(a.run, a.privacy), indent=2, ensure_ascii=False))
        else:
            print(youtube.upload(a.run, a.privacy))
    elif a.command == "youtube-login":
        youtube.login()
    elif a.command == "secrets":
        vault.push() if a.direction == "push" else vault.pull()
    elif a.command == "check":
        raise SystemExit(check())
