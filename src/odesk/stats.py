"""Trade statistics and walk-forward validation."""
from __future__ import annotations

import itertools
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta


import numpy as np

MIN_OOS_TRADES = 30
MIN_EFFICIENCY = 0.5
MIN_PROFITABLE_FOLD_SHARE = 0.6
MIN_NEIGHBOR_SHARE = 0.6
MIN_OOS_TSTAT = 2.0


def summary(trades) -> dict:
    r = np.array([float(t.return_pct) for t in trades], dtype=float)
    n = len(r)
    if n == 0:
        return {"n": 0}
    mean = float(r.mean())
    t = float(mean / (r.std(ddof=1) / math.sqrt(n))) if n > 1 else 0.0
    srt = np.sort(r)
    ex_top3 = float(srt[:-3].mean()) if n > 3 else mean
    losses = float(r[r < 0].sum())
    pf = float(r[r > 0].sum() / -losses) if (r < 0).any() else 99.0
    return {
        "n": int(n),
        "mean": mean,
        "t": t,
        "med": float(np.median(r)),
        "win": float((r > 0).mean()),
        "ex_top3": ex_top3,
        "pf": pf,
    }


@dataclass
class TradeStats:
    trades: int
    win_rate: float
    avg_return: float
    expectancy: float
    profit_factor: float
    total_return: float
    max_drawdown: float
    tstat: float = 0.0
    median_return: float = 0.0

    @property
    def score(self) -> float:
        return self.expectancy


def _ret(t) -> float:
    v = t.get("return_pct") if isinstance(t, Mapping) else getattr(t, "return_pct", None)
    return float(v or 0)


def compute_stats(trades) -> TradeStats:
    rets = [_ret(t) for t in trades]
    n = len(rets)
    if n == 0:
        return TradeStats(0, 0, 0, 0, 0, 0, 0)
    wins = [r for r in rets if r > 0]
    losses = [r for r in rets if r <= 0]
    gw = sum(wins)
    gl = -sum(losses)
    if gl > 0:
        pf = gw / gl
    else:
        pf = math.inf if gw > 0 else 0.0
    equity = peak = mdd = 0.0
    for r in rets:
        equity += r
        peak = max(peak, equity)
        mdd = max(mdd, peak - equity)
    mean = sum(rets) / n
    s = sorted(rets)
    mid = n // 2
    med = s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2
    if n > 1:
        sd = math.sqrt(sum((r - mean) ** 2 for r in rets) / (n - 1))
        if sd == 0:
            tstat = math.inf if mean > 0 else 0.0
        else:
            tstat = mean / (sd / math.sqrt(n))
    else:
        tstat = 0.0
    return TradeStats(n, len(wins) / n, mean, mean, pf, sum(rets), mdd, tstat, med)


@dataclass
class Fold:
    train_start: date
    train_end: date
    test_start: date
    test_end: date
    params: dict
    train_stats: TradeStats
    test_stats: TradeStats


@dataclass
class ValidationReport:
    folds: list
    oos_stats: TradeStats
    is_stats: TradeStats
    efficiency: float
    profitable_fold_share: float
    neighbor_share: float | None
    holdout_stats: TradeStats | None
    final_params: dict
    verdict: str
    reasons: list = field(default_factory=list)


def _resolved(trades, end, purge):
    """Purge: keep only trades whose exit is known by `end`, so a training or
    selection window never uses outcomes that land in the period after it."""
    if not purge:
        return list(trades)
    return [t for t in trades if getattr(t, "exit_date", None) is None or t.exit_date <= end]


def _best(run, candidates, s, e, min_trades, purge=False):
    best = None
    best_stats = None
    for p in candidates:
        st = compute_stats(_resolved(run(p, s, e), e, purge))
        if st.trades < min_trades:
            continue
        if best is None or st.expectancy > best_stats.expectancy:
            best, best_stats = p, st
    return best, best_stats


def walk_forward(run, grid, start, end, *, train_days=365, test_days=90,
                 holdout_days=0, min_train_trades=10, purge=True,
                 embargo_days=0) -> ValidationReport:
    """Rolling walk-forward: pick the best grid params on each training window,
    score them on the next test window, then on an untouched holdout.

    purge: drop training/selection trades that exit after their window ends.
    embargo_days: gap between each training window and its test window (and
    before the holdout), so trades still open at the boundary can't leak.
    """
    keys = list(grid)
    candidates = [dict(zip(keys, combo)) for combo in itertools.product(*[grid[k] for k in keys])]
    if not keys or not candidates:
        raise ValueError("grid must define at least one candidate")
    one = timedelta(days=1)
    wf_end = end - timedelta(days=holdout_days) if holdout_days else end
    cursor = start
    folds: list[Fold] = []
    pooled: list = []
    train_exps: list[float] = []
    train_trades = 0
    gap = timedelta(days=embargo_days)
    while cursor + timedelta(days=train_days + embargo_days + test_days) <= wf_end + one:
        tr_s = cursor
        tr_e = cursor + timedelta(days=train_days - 1)
        te_s = tr_e + one + gap
        te_e = tr_e + gap + timedelta(days=test_days)
        best, bst = _best(run, candidates, tr_s, tr_e, min_train_trades, purge)
        if best is not None:
            test_trades = list(run(best, te_s, te_e))
            tst = compute_stats(test_trades)
            folds.append(Fold(tr_s, tr_e, te_s, te_e, best, bst, tst))
            pooled.extend(test_trades)
            train_exps.append(bst.expectancy)
            train_trades += bst.trades
        cursor += timedelta(days=test_days)

    oos = compute_stats(pooled)
    is_mean = sum(train_exps) / len(train_exps) if train_exps else 0.0
    efficiency = oos.expectancy / is_mean if is_mean > 0 else 0.0
    share = (sum(1 for f in folds if f.test_stats.trades > 0 and f.test_stats.expectancy > 0)
             / len(folds)) if folds else 0.0

    final_params, _ = _best(run, candidates, start, wf_end, min_train_trades, purge)
    final_params = final_params or {}
    neighbor_share = None
    if final_params:
        neigh = []
        for k in keys:
            vals = list(grid[k])
            if final_params[k] not in vals:
                continue
            i = vals.index(final_params[k])
            for j in (i - 1, i + 1):
                if 0 <= j < len(vals):
                    neigh.append({**final_params, k: vals[j]})
        if neigh:
            pos = sum(1 for p in neigh
                      if compute_stats(_resolved(run(p, start, wf_end), wf_end, purge)).expectancy > 0)
            neighbor_share = pos / len(neigh)
    holdout = None
    if holdout_days and final_params:
        holdout = compute_stats(run(final_params, wf_end + one + gap, end))

    is_stats = TradeStats(train_trades, 0, is_mean, is_mean, 0, 0, 0)
    reasons: list[str] = []
    if not folds:
        verdict = "INSUFFICIENT_DATA"
        reasons = ["No walk-forward fold had enough training trades."]
    elif oos.trades < MIN_OOS_TRADES:
        verdict = "INSUFFICIENT_DATA"
        reasons = [f"Only {oos.trades} OOS trades (< {MIN_OOS_TRADES}); widen the date range, add tickers or loosen the signal."]
    else:
        if oos.expectancy <= 0:
            reasons.append("Pooled OOS expectancy is not positive.")
        if efficiency < MIN_EFFICIENCY:
            reasons.append(f"Walk-forward efficiency {efficiency:.2f} < {MIN_EFFICIENCY}: in-sample edge mostly disappears OOS.")
        if oos.tstat < MIN_OOS_TSTAT:
            reasons.append(f"OOS mean is not statistically significant (t={oos.tstat:.2f} < {MIN_OOS_TSTAT}); the edge may come from a few outsized winners.")
        if share < MIN_PROFITABLE_FOLD_SHARE:
            reasons.append(f"Only {share:.0%} of OOS folds profitable (< {MIN_PROFITABLE_FOLD_SHARE:.0%}).")
        if neighbor_share is not None and neighbor_share < MIN_NEIGHBOR_SHARE:
            reasons.append(f"Edge is fragile: only {neighbor_share:.0%} of neighbouring params profitable (curve-fit risk).")
        if holdout and holdout.trades and holdout.expectancy <= 0:
            reasons.append("Final untouched holdout is not profitable.")
        if oos.expectancy <= 0 or (holdout and holdout.trades and holdout.expectancy <= 0):
            verdict = "OVERFIT"
        elif reasons:
            verdict = "FRAGILE"
        else:
            verdict = "ROBUST"
    return ValidationReport(folds, oos, is_stats, efficiency, share, neighbor_share,
                            holdout, final_params, verdict, reasons)
