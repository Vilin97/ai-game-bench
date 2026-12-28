import random
from itertools import combinations, product

from bench.cantstop import ALL_ROLLS, HEIGHT, State, pairings


def test_pairings():
    assert pairings((1, 2, 3, 4)) == [(3, 7), (4, 6), (5, 5)]
    assert pairings((6, 6, 6, 6)) == [(12, 12)]
    assert len(ALL_ROLLS) == 1296


def test_known_bust_probability():
    # Published value: with runners on 6, 7 and 8 a roll succeeds 1192/1296 = 92% of the time.
    s = State(runners={6: 1, 7: 1, 8: 1})
    assert round((1 - s.bust_probability()) * 1296) == 1192
    s = State(runners={2: 1, 3: 1, 12: 1})
    assert round((1 - s.bust_probability()) * 1296) == 568  # 44%


def test_bust_probability_matches_brute_force():
    # With all runners placed on an open board, a roll works if any two dice sum to a runner.
    for cols in combinations(HEIGHT, 3):
        ok = sum(
            any(x + y in cols for x, y in combinations(r, 2))
            for r in product(range(1, 7), repeat=4)
        )
        s = State(runners=dict.fromkeys(cols, 1))
        assert round((1 - s.bust_probability()) * 1296) == ok


def test_free_runner_never_busts_on_open_board():
    assert State(runners={2: 1, 12: 1}).bust_probability() == 0


def test_last_runner_forces_a_choice():
    s = State(runners={2: 1, 3: 1})
    assert s.moves_for([(6, 8)]) == [(6,), (8,)]
    assert s.moves_for([(3, 8)]) == [(3, 8)]


def test_double_is_capped_at_the_top():
    s = State(runners={2: 2})
    assert s.moves_for([(2, 2)]) == [(2,)]
    s.advance((2,))
    assert s.moves_for([(2, 2)]) == []


def test_stop_claims_and_clears_opponent():
    s = State(progress=[{}, {2: 2}], runners={2: 3, 7: 4})
    s.stop()
    assert s.claimed == {2: 0} and s.progress[0][7] == 4
    assert 2 not in s.progress[1] and s.current == 1
    assert s.moves_for([(2, 2)]) == []


def test_bust_loses_progress():
    s = State(progress=[{7: 3}, {}], runners={7: 9})
    s.bust()
    assert s.progress[0] == {7: 3} and s.current == 1 and not s.runners


def test_random_games_keep_invariants():
    rng = random.Random(1)
    for _ in range(300):
        s = State()
        for _ in range(5000):
            moves = s.moves_for(rng.choice(ALL_ROLLS))
            if not moves:
                s.bust()
            else:
                s.advance(rng.choice(moves))
                assert len(s.runners) <= 3
                assert all(v <= HEIGHT[c] and c not in s.claimed for c, v in s.runners.items())
                if s.stopping_wins() or rng.random() < 0.3:
                    s.stop()
            if s.winner() is not None:
                break
        assert s.winner() is not None
