import json
import math
from dataclasses import dataclass
from datetime import date, timedelta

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
                     train_days=365, test_days=90, holdout_days=120, min_train_trades=5,
                     purge=False)  # original (unpurged) behaviour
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


def test_walk_forward_purge_and_embargo():
    # A training trade that exits after its window would leak test-period outcomes.
    leak = T(date(2024, 12, 20), date(2025, 1, 15), 5.0)
    base = [T(date(2024, 1, 10) + timedelta(days=7 * i), date(2024, 1, 20) + timedelta(days=7 * i), 0.01)
            for i in range(40)]
    trades = base + [leak]
    run = lambda p, s, e: [t for t in trades if s <= t.entry_date <= e]  # noqa: E731
    kw = dict(train_days=365, test_days=90, min_train_trades=5)
    leaky = walk_forward(run, {"fixed": [1]}, date(2024, 1, 1), date(2025, 6, 30), purge=False, **kw)
    clean = walk_forward(run, {"fixed": [1]}, date(2024, 1, 1), date(2025, 6, 30), purge=True, **kw)
    assert leaky.folds[0].train_stats.trades == clean.folds[0].train_stats.trades + 1
    assert clean.folds[0].train_stats.expectancy < leaky.folds[0].train_stats.expectancy
    gapped = walk_forward(run, {"fixed": [1]}, date(2024, 1, 1), date(2025, 6, 30),
                          embargo_days=21, **kw)
    f = gapped.folds[0]
    assert (f.test_start - f.train_end).days == 22
