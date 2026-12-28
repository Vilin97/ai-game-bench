"""Play one match and log every event, so analysis and video can be rebuilt from the log."""

from __future__ import annotations

import json
import random
import re
import time
from datetime import UTC, datetime
from pathlib import Path

from . import policy
from .cantstop import COLUMNS, HEIGHT, State
from .players import Spec, ask

MAX_TURNS = 200  # safety net; real games end in 15-30 turns
ILLEGAL_RETRIES = 2

SYSTEM = """You are playing the dice game Can't Stop against one opponent. Play to win.

RULES
- The board has columns 2 to 12. Steps needed to finish each: \
2:3, 3:5, 4:7, 5:9, 6:11, 7:13, 8:11, 9:9, 10:7, 11:5, 12:3.
- The first player to finish 3 columns wins.
- On your turn you roll 4 six-sided dice and split them into two pairs. You advance one step in the \
column of each pair's sum (two steps if both sums are equal).
- You have 3 temporary runners per turn. The first time you advance in a column this turn, a runner is \
placed there, starting from your saved progress. Once all 3 are placed, you can only advance in those 3 columns.
- If only one of the two sums can be used, you advance just that one.
- After advancing you choose: "roll" again, or "stop". Stopping saves the runners' progress and ends your turn.
- If a roll gives no legal advance, you bust: all progress made this turn is lost and your turn ends.
- A column is claimed only when you stop with a runner on its last step. Claimed columns are closed to both \
players, and the opponent loses any progress there.

Do not use any tools. Reply with only a JSON object, no other text:
{"option": <number of your chosen option>, "then": "roll" or "stop", "comment": "<one short sentence for viewers \
explaining the choice, at most 20 words>"}"""


def describe(s: State, dice: tuple[int, ...], moves: list, history: list[str]) -> str:
    me, opp = s.current, 1 - s.current
    lines = ["BOARD (saved progress / steps needed)", "column | you | opponent | your runner this turn"]
    for c in COLUMNS:
        if c in s.claimed:
            lines.append(f"{c} | claimed by {'you' if s.claimed[c] == me else 'the opponent'}")
            continue
        runner = f"at {s.runners[c]}/{HEIGHT[c]}" if c in s.runners else "-"
        mine, theirs = s.progress[me].get(c, 0), s.progress[opp].get(c, 0)
        lines.append(f"{c} | {mine}/{HEIGHT[c]} | {theirs}/{HEIGHT[c]} | {runner}")
    lines.append(
        f"Columns claimed: you {len(s.finished_columns(me))}, opponent {len(s.finished_columns(opp))}. "
        f"Runners still free: {3 - len(s.runners)}."
    )
    if history:
        lines += ["", "RECENT TURNS", *history[-6:]]
    lines += ["", f"You rolled {', '.join(map(str, dice))}. Your options:"]
    for i, move in enumerate(moves, 1):
        after = s.copy()
        after.advance(move)
        spots = ", ".join(f"column {c} to {after.runners[c]}/{HEIGHT[c]}" for c in sorted(set(move)))
        lines.append(f"{i}. advance {spots} (free runners after: {3 - len(after.runners)})")
    lines += ["", "Choose an option, and whether you then roll again or stop. Reply with the JSON object only."]
    return "\n".join(lines)


def parse(text: str, options: int) -> tuple[int, str, str]:
    """Read (option index, "roll"/"stop", comment) from a reply, or raise ValueError."""
    found = re.findall(r"\{[^{}]*\}", text)
    if not found:
        raise ValueError("no JSON object in the reply")
    data = json.loads(found[-1])
    option, then = data.get("option"), str(data.get("then", "")).lower()
    if isinstance(option, bool) or not isinstance(option, int) or not 1 <= option <= options:
        raise ValueError(f"option must be a whole number from 1 to {options}, got {option!r}")
    if then not in ("roll", "stop"):
        raise ValueError(f'"then" must be "roll" or "stop", got {then!r}')
    return option - 1, then, " ".join(str(data.get("comment", "")).split())[:220]


def decide(spec: Spec, s: State, dice: tuple[int, ...], moves: list, history: list[str], rng: random.Random) -> dict:
    """One decision, with everything worth logging about how it was made."""
    if spec.is_baseline:
        if spec.model == "random":
            return {"option": rng.randrange(len(moves)), "then": rng.choice(["roll", "stop"]), "comment": ""}
        if spec.model != "rule28":
            raise ValueError(f"unknown baseline {spec.model}")
        option = moves.index(policy.rule28_move(s, moves))
        after = s.copy()
        after.advance(moves[option])
        return {"option": option, "then": "stop" if policy.rule28_stops(after) else "roll", "comment": ""}

    prompt = base = describe(s, dice, moves, history)
    log = {"seconds": 0.0, "usage": {}, "model": "", "rejected": []}
    for _ in range(ILLEGAL_RETRIES + 1):
        reply = ask(spec, SYSTEM, prompt)
        log["seconds"] = round(log["seconds"] + reply.seconds, 2)
        log["model"] = reply.model
        for k, v in reply.usage.items():
            log["usage"][k] = log["usage"].get(k, 0) + v
        try:
            option, then, comment = parse(reply.text, len(moves))
            return {"option": option, "then": then, "comment": comment, **log}
        except ValueError as e:
            log["rejected"].append({"reply": reply.text[:500], "error": str(e)})
            prompt = f"{base}\n\nYour previous reply was not valid ({e}). Reply with the JSON object only."
    # Never let a broken reply stall the match: take the first option and bank it, and say so.
    return {"option": 0, "then": "stop", "comment": "", "forced": True, **log}


def play(specs: list[Spec], seed: int, out: Path, echo=print) -> dict:
    """Play a match into `out`/match.jsonl. An interrupted match resumes from its log."""
    out.mkdir(parents=True, exist_ok=True)
    path = out / "match.jsonl"
    past: list[dict] = []
    started = datetime.now(UTC).isoformat(timespec="seconds")
    if path.exists():
        events = [json.loads(line) for line in path.read_text().splitlines()]
        if events[0]["players"] != [str(s) for s in specs] or events[0]["seed"] != seed:
            raise ValueError(f"{path} holds a different match")
        if events[-1]["type"] == "end":
            return events[-1]
        past = [e for e in events if e["type"] == "decision"]
        started = events[0]["started"]
        echo(f"resuming after {len(past)} decisions")

    # Each seat has its own dice stream, so one side's choices never change the other side's dice.
    dice_rng = [random.Random(f"{seed}/dice/{p}") for p in range(2)]
    choice_rng = random.Random(f"{seed}/choice")
    s = State()
    history: list[str] = []
    turn = 1
    with path.open("w") as f:

        def emit(**event) -> dict:
            f.write(json.dumps(event) + "\n")
            f.flush()
            return event

        emit(
            type="start",
            game="cantstop",
            players=[str(x) for x in specs],
            seed=seed,
            started=started,
        )
        while turn <= MAX_TURNS:
            me = s.current
            name = f"{'AB'[me]}"
            dice = tuple(dice_rng[me].randint(1, 6) for _ in range(4))
            moves = s.moves(dice)
            risk = round(s.bust_probability(), 4)
            if not moves:
                emit(type="bust", turn=turn, player=me, dice=dice, risk=risk, lost=dict(s.runners))
                echo(f"turn {turn} {name}: {dice} BUST (risk was {risk:.0%})")
                history.append(f"Turn {turn}, {{{me}}}: busted")
                s.bust()
                turn += 1
                continue
            told = [h.replace(f"{{{me}}}", "you").replace(f"{{{1 - me}}}", "opponent") for h in history]
            if past:
                old = past.pop(0)
                if tuple(old["dice"]) != dice or old["player"] != me:
                    raise ValueError("the log does not match this seed; start a new match folder")
                d = {k: old[k] for k in old if k not in ("type", "turn", "player", "dice", "moves", "risk")}
            else:
                d = decide(specs[me], s, dice, moves, told, choice_rng)
            emit(type="decision", turn=turn, player=me, dice=dice, moves=moves, risk=risk, **d)
            move = moves[d["option"]]
            s.advance(move)
            echo(f"turn {turn} {name}: {dice} -> {move} then {d['then']}  {d.get('seconds', 0):.1f}s  {d['comment']}")
            if d["then"] == "stop":
                saved = ", ".join(f"{c} to {v}" for c, v in sorted(s.runners.items()))
                history.append(f"Turn {turn}, {{{me}}}: stopped, saved columns {saved}")
                s.stop()
                if s.winner() is not None:
                    break
                turn += 1
        winner = s.winner()
        end = emit(
            type="end",
            winner=winner,
            turns=turn,
            columns=[s.finished_columns(p) for p in range(2)],
            finished=datetime.now(UTC).isoformat(timespec="seconds"),
        )
    return end


def new_run_dir(root: Path, specs: list[Spec], seed: int) -> Path:
    slug = "-vs-".join(re.sub(r"[^a-z0-9.]+", "-", f"{s.model}{'-' + s.effort if s.effort else ''}") for s in specs)
    return root / f"{time.strftime('%Y%m%d-%H%M%S')}-cantstop-{slug}-s{seed}"
