"""Rules of the push-your-luck dice game Can't Stop, for two or more players.

Columns 2-12 have fixed heights. On a turn a player rolls four dice, splits them
into two pairs and advances up to three temporary runners in the columns named by
the pair sums. They may roll again or stop. A roll with no legal advance is a bust
and loses the turn's progress. First to finish three columns wins.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import product

COLUMNS = range(2, 13)
HEIGHT = {2: 3, 3: 5, 4: 7, 5: 9, 6: 11, 7: 13, 8: 11, 9: 9, 10: 7, 11: 5, 12: 3}
RUNNERS = 3
COLUMNS_TO_WIN = 3

Move = tuple[int, ...]  # columns advanced, one entry per step, e.g. (6, 8) or (7, 7)


def pairings(dice: tuple[int, ...]) -> list[tuple[int, int]]:
    """The distinct ways to split four dice into two sums, each sorted."""
    a, b, c, d = dice
    splits = [(a + b, c + d), (a + c, b + d), (a + d, b + c)]
    return sorted({tuple(sorted(s)) for s in splits})


# Every ordered roll of four dice, reduced to its pairings: 1296 equally likely entries.
ALL_ROLLS = [pairings(r) for r in product(range(1, 7), repeat=4)]


@dataclass
class State:
    players: int = 2
    current: int = 0
    progress: list[dict[int, int]] = field(default_factory=list)  # saved steps per column
    claimed: dict[int, int] = field(default_factory=dict)  # column -> player who finished it
    runners: dict[int, int] = field(default_factory=dict)  # column -> step reached this turn

    def __post_init__(self) -> None:
        if not self.progress:
            self.progress = [{} for _ in range(self.players)]

    def copy(self) -> State:
        return State(
            self.players,
            self.current,
            [dict(p) for p in self.progress],
            dict(self.claimed),
            dict(self.runners),
        )

    # --- queries -----------------------------------------------------------------

    def _can_advance(self, col: int) -> bool:
        if col in self.claimed:
            return False
        if col in self.runners:
            return self.runners[col] < HEIGHT[col]
        return len(self.runners) < RUNNERS

    def moves_for(self, pairs: list[tuple[int, int]]) -> list[Move]:
        """Legal moves for a roll given as pairings. Empty means the roll is a bust."""
        out: list[Move] = []
        for a, b in pairs:
            can_a, can_b = self._can_advance(a), self._can_advance(b)
            if a == b:
                if can_a:
                    at = self.runners.get(a, self.progress[self.current].get(a, 0))
                    out.append((a,) * min(2, HEIGHT[a] - at))
            elif can_a and can_b:
                both_new = a not in self.runners and b not in self.runners
                if both_new and RUNNERS - len(self.runners) == 1:
                    out += [(a,), (b,)]  # only one runner left: the player picks
                else:
                    out.append((a, b))
            elif can_a:
                out.append((a,))
            elif can_b:
                out.append((b,))
        return sorted(set(out))

    def moves(self, dice: tuple[int, ...]) -> list[Move]:
        return self.moves_for(pairings(dice))

    def finished_columns(self, player: int, with_runners: bool = False) -> list[int]:
        cols = [c for c, p in self.claimed.items() if p == player]
        if with_runners and player == self.current:
            cols += [c for c, s in self.runners.items() if s == HEIGHT[c]]
        return sorted(cols)

    def stopping_wins(self) -> bool:
        return len(self.finished_columns(self.current, True)) >= COLUMNS_TO_WIN

    def winner(self) -> int | None:
        for p in range(self.players):
            if len(self.finished_columns(p)) >= COLUMNS_TO_WIN:
                return p
        return None

    def bust_probability(self) -> float:
        """Exact chance that the next roll has no legal move."""
        return sum(not self.moves_for(r) for r in ALL_ROLLS) / len(ALL_ROLLS)

    # --- transitions (in place) ----------------------------------------------------

    def advance(self, move: Move) -> None:
        for col in move:
            at = self.runners.get(col, self.progress[self.current].get(col, 0))
            self.runners[col] = at + 1

    def stop(self) -> None:
        """Bank the runners' progress and pass the turn (unless this wins)."""
        me = self.current
        for col, step in self.runners.items():
            self.progress[me][col] = step
            if step == HEIGHT[col]:
                self.claimed[col] = me
                for p in range(self.players):
                    if p != me:
                        self.progress[p].pop(col, None)
        self.runners = {}
        if self.winner() is None:
            self.current = (me + 1) % self.players

    def bust(self) -> None:
        self.runners = {}
        self.current = (self.current + 1) % self.players
