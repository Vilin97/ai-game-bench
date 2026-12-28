"""Turn a match log into numbers: win probability, decision quality, luck, tokens and time.

Win probability is an estimate: each position is played out many times with both sides
following the Rule of 28 policy. A decision's cost is the win probability lost against the
best available choice under the same estimate.
"""

from __future__ import annotations

import json
import random
import statistics
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .cantstop import State
from .policy import play_out

ROLLOUTS = 2000


def _estimate(job: tuple[State, str, int, int]) -> float:
    """Chance that `me` wins after acting `then` in this position (runners already advanced)."""
    s, then, me, rollouts = job
    s = s.copy()
    if then == "stop":
        s.stop()
        if (w := s.winner()) is not None:
            return float(w == me)
    # The same random numbers for every option, so options differ by merit more than by noise.
    return sum(play_out(s.copy(), random.Random(i)) == me for i in range(rollouts)) / rollouts


def analyze(run: Path, rollouts: int = ROLLOUTS) -> dict:
    events = [json.loads(line) for line in (run / "match.jsonl").read_text().splitlines()]
    start, end = events[0], events[-1]
    if end["type"] != "end":
        raise ValueError(f"{run} is not finished")

    # Replay the match, listing every position to estimate.
    s, jobs, plan, timeline = State(), [], [], []
    for e in events[1:-1]:
        me = e["player"]
        assert me == s.current
        step = {"event": e, "before": s.copy()}
        if e["type"] == "bust":
            s.bust()
            plan.append((step, len(jobs), None))
            jobs.append((s.copy(), "roll", me, rollouts))
        else:
            options = []
            for i, move in enumerate(e["moves"]):
                after = s.copy()
                after.advance(move)
                options += [(i, then) for then in ("roll", "stop")]
                jobs += [(after, then, me, rollouts) for then in ("roll", "stop")]
            plan.append((step, len(jobs) - len(options), options))
            s.advance(e["moves"][e["option"]])
            if e["then"] == "stop":
                s.stop()
        timeline.append(step)
    with ProcessPoolExecutor() as pool:
        values = list(pool.map(_estimate, jobs, chunksize=4))

    steps = []
    for step, at, options in plan:
        e = step["event"]
        me = e["player"]
        row = dict(e)
        if options is None:
            row["win"] = values[at]
        else:
            scored = {o: values[at + i] for i, o in enumerate(options)}
            chosen = scored[(e["option"], e["then"])]
            best = max(scored, key=scored.get)
            row |= {"win": chosen, "cost": round(scored[best] - chosen, 4)}
            row["best"] = {"option": best[0], "then": best[1], "win": scored[best]}
        row["win_a"] = round(row["win"] if me == 0 else 1 - row["win"], 4)
        steps.append(row)

    players = []
    for p, name in enumerate(start["players"]):
        mine = [r for r in steps if r["player"] == p]
        decisions = [r for r in mine if r["type"] == "decision"]
        real = [d for d in decisions if d.get("model") is not None and "seconds" in d]
        secs = [d["seconds"] for d in real]
        # The first roll of a turn can't be declined and barely ever busts; risk is what they chose to take.
        chosen_rolls = [r for prev, r in zip(steps, steps[1:]) if r["player"] == p == prev["player"]
                        and prev["type"] == "decision" and prev["then"] == "roll"]
        players.append(
            {
                "name": name,
                "reported_models": sorted({d["model"] for d in real if d["model"]}),
                "columns": end["columns"][p],
                "turns": len({r["turn"] for r in mine}),
                "decisions": len(decisions),
                "busts": sum(r["type"] == "bust" for r in mine),
                "expected_busts": round(sum(r["risk"] for r in mine), 2),
                "mean_risk_taken": round(statistics.fmean(r["risk"] for r in chosen_rolls), 4) if chosen_rolls else 0,
                "mean_cost": round(statistics.fmean(d["cost"] for d in decisions), 4) if decisions else 0,
                "total_cost": round(sum(d["cost"] for d in decisions), 4),
                "big_mistakes": sum(d["cost"] >= 0.05 for d in decisions),
                "invalid_replies": sum(len(d.get("rejected", [])) for d in decisions),
                "forced_moves": sum(bool(d.get("forced")) for d in decisions),
                "median_seconds": round(statistics.median(secs), 2) if secs else None,
                "total_seconds": round(sum(secs), 1),
                "tokens": {k: sum(d["usage"].get(k, 0) for d in real) for k in ("input", "output", "reasoning")},
            }
        )
    result = {
        "game": start["game"],
        "seed": start["seed"],
        "started": start["started"],
        "winner": end["winner"],
        "turns": end["turns"],
        "rollouts": rollouts,
        "players": players,
        "steps": steps,
    }
    (run / "analysis.json").write_text(json.dumps(result, indent=1))
    (run / "report.md").write_text(report(result))
    return result


def report(a: dict) -> str:
    A, B = a["players"]
    winner = a["players"][a["winner"]]["name"] if a["winner"] is not None else "nobody"
    rows = [
        ("Columns won", lambda p: ", ".join(map(str, p["columns"])) or "none"),
        ("Turns / decisions", lambda p: f"{p['turns']} / {p['decisions']}"),
        ("Busts (expected from risk taken)", lambda p: f"{p['busts']} ({p['expected_busts']})"),
        ("Average bust risk when choosing to roll", lambda p: f"{p['mean_risk_taken']:.1%}"),
        ("Win probability lost per decision", lambda p: f"{p['mean_cost']:.2%}"),
        ("Decisions costing 5 points or more", lambda p: str(p["big_mistakes"])),
        ("Invalid replies / forced moves", lambda p: f"{p['invalid_replies']} / {p['forced_moves']}"),
        ("Median seconds per decision", lambda p: str(p["median_seconds"])),
        ("Output tokens (of which reasoning)", lambda p: f"{p['tokens']['output']:,} ({p['tokens']['reasoning']:,})"),
        ("Model reported by provider", lambda p: ", ".join(p["reported_models"]) or "not reported"),
    ]
    lines = [
        f"# {A['name']} vs {B['name']}: Can't Stop",
        "",
        f"Winner: **{winner}** in {a['turns']} turns. Seed {a['seed']}, started {a['started']}.",
        "",
        f"| | {A['name']} | {B['name']} |",
        "|---|---|---|",
        *(f"| {label} | {get(A)} | {get(B)} |" for label, get in rows),
        "",
        f"Win probabilities are estimates from {a['rollouts']} play-outs per option with both sides following "
        "the Rule of 28. One game is mostly luck: it does not show which model is better.",
        "",
    ]
    return "\n".join(lines)
