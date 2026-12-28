"""Built-in players, also used to estimate win probability by playing positions out."""

from __future__ import annotations

import random

from .cantstop import ALL_ROLLS, HEIGHT, Move, State

# Michael Keller's "Rule of 28": rarer columns cost more; stop once the turn is worth 28.
WEIGHT = {c: 1 + abs(7 - c) for c in HEIGHT}


def turn_score(s: State) -> int:
    """Rule-of-28 value of the current turn's progress."""
    if not s.runners:
        return 0
    saved = s.progress[s.current]
    score = sum(WEIGHT[c] * (step - saved.get(c, 0) + 1) for c, step in s.runners.items())
    cols = list(s.runners)
    if len(cols) == 3:
        if all(c % 2 for c in cols):
            score += 2
        elif not any(c % 2 for c in cols):
            score -= 2
        if all(c < 8 for c in cols) or all(c > 6 for c in cols):
            score += 4
    return score


def rule28_move(s: State, moves: list[Move]) -> Move:
    """Prefer moves that keep runners free, then ones that cover the most of a column."""

    def value(move: Move) -> float:
        gain = sum(1 / HEIGHT[c] for c in move)
        new = len({c for c in move if c not in s.runners})
        depth = sum(s.progress[s.current].get(c, 0) / HEIGHT[c] for c in set(move))
        return gain + 0.3 * depth - 0.25 * new

    return max(moves, key=value)


def rule28_stops(s: State) -> bool:
    if s.stopping_wins():
        return True
    if len(s.runners) < 3:
        return False
    return turn_score(s) >= 28


def play_out(s: State, rng: random.Random) -> int:
    """Finish the game from here with both sides playing Rule of 28. The next act is a roll."""
    while True:
        moves = s.moves_for(rng.choice(ALL_ROLLS))
        if not moves:
            s.bust()
            continue
        s.advance(rule28_move(s, moves) if len(moves) > 1 else moves[0])
        if rule28_stops(s):
            s.stop()
            if (w := s.winner()) is not None:
                return w
