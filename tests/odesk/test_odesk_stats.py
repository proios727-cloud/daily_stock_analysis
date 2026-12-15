import json
import math
from dataclasses import dataclass
from datetime import date

import pytest

from src.odesk.stats import compute_stats, summary, walk_forward

from tests.odesk._paths import FIXTURES

B = FIXTURES / "behaviours"
EXP = json.load(open(B / "stats.json"))


@dataclass
class T:
    entry_date: date
    exit_date: date
    return_pct: float


TRADES = [
    T(date.fromisoformat(t["entry"]), date.fromisoformat(t["exit"]), t["ret"])
    for t in json.load(open(B / "engine.json"))["trades_full"]
]


def close(a, b):
    if isinstance(a, float) and math.isinf(a):
        return a == b
    return abs(a - b) <= 1e-9


def check(got, exp):
    assert set(got) == set(exp)
    for k in exp:
        if isinstance(exp[k], float):
            assert close(got[k], exp[k]), k
        else:
            assert got[k] == exp[k], k


def test_summary():
    e = EXP["run_c_stats"]
    check(summary(TRADES), e["ALL"])
    check(summary([t for t in TRADES if t.entry_date.year <= 2025]), e["2024-25"])
    check(summary([t for t in TRADES if t.entry_date.year == 2026]), e["2026"])
    assert summary([]) == e["empty"]
    check(summary(TRADES[:3]), e["three"])


def test_compute_stats():
    e = EXP["compute_stats"]
    for got, key in ((TRADES, "ALL"), (TRADES[:10], "first10"), ([], "empty")):
        check(vars(compute_stats(got)), e[key])


def test_compute_stats_edges():
    assert compute_stats([{"return_pct": 1.0}]).profit_factor == math.inf
    assert compute_stats([{"return_pct": None}]).trades == 1


def test_walk_forward():
    e = EXP["walk_forward"]
    r = walk_forward(lambda p, s, en: [t for t in TRADES if s <= t.entry_date <= en],
                     {"fixed": [1]}, date(2024, 1, 2), date(2026, 11, 24),
                     train_days=365, test_days=90, holdout_days=120, min_train_trades=5)
    assert r.verdict == e["verdict"]
    assert r.reasons == e["reasons"]
    assert close(r.efficiency, e["efficiency"])
    assert close(r.profitable_fold_share, e["profitable_fold_share"])
    check(vars(r.oos_stats), e["oos"])
    check(vars(r.holdout_stats), e["holdout"])
    assert len(r.folds) == len(e["folds"])
    for f, x in zip(r.folds, e["folds"]):
        assert f.train_start.isoformat() == x["train_start"]
        assert f.train_end.isoformat() == x["train_end"]
        assert f.test_start.isoformat() == x["test_start"]
        assert f.test_end.isoformat() == x["test_end"]
        assert f.test_stats.trades == x["test_n"]
        assert close(f.test_stats.expectancy, x["test_exp"])


def test_empty_grid():
    with pytest.raises(ValueError):
        walk_forward(lambda p, s, e: [], {"a": []}, date(2024, 1, 1), date(2025, 1, 1))
