"""Desk C backtest engine."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

import pandas as pd

from . import data as _data
from .exits import ExitParams, evaluate_exit

CONTRACT_MULTIPLIER = _data.CONTRACT_MULTIPLIER


@dataclass
class Trade:
    symbol: str
    signal: str
    entry_date: date
    contract: object
    entry_price: float
    exit_date: date
    exit_price: float
    exit_reason: str
    peak_mark: float
    return_pct: float
    pnl_usd: float
    days_held: int


def apply_exclusions(plan: pd.DataFrame) -> pd.DataFrame:
    ed = plan["entry_date"].astype(str)
    drop = ((plan["ticker"] == "NVDA") & (ed < "2024-06-10")) | (
        (plan["ticker"] == "XLE") & (ed < "2026-01-01")
    )
    return plan[~drop].reset_index(drop=True)


def run(plan, paths, bars, ex):
    trades, missing, log = [], [], []
    for ticker in sorted(plan["ticker"].unique()):
        grp = plan[plan["ticker"] == ticker].sort_values("entry_date", kind="stable")
        busy = None
        for row in grp.itertuples(index=False):
            ed_str = str(row.entry_date)
            e = date.fromisoformat(ed_str)
            if busy is not None and e <= busy:
                log.append((ticker, ed_str, "busy"))
                continue
            exp = date.fromisoformat(str(row.target_expiration))
            tk = float(row.target_strike)
            cands = [
                p for p in paths.get((ticker, e), [])
                if p and p[0].contract.expiration == exp and p[0].contract.right == "call"
                and abs(p[0].contract.strike - tk) / tk < 0.10
            ]
            if not cands:
                missing.append((ticker, ed_str))
                continue
            path = min(cands, key=lambda p: (abs(p[0].contract.strike - tk), p[0].contract.strike))
            entry = path[0]
            if (entry.bid <= 0 or entry.spread_pct > 0.15 or len(path) < 2
                    or not any(q.day > e for q in path)):
                log.append((ticker, ed_str, "illiquid"))
                continue
            exp_close = None
            b = bars.get(ticker)
            if b is not None and len(b) and b["date"].max() >= exp:
                exp_close = float(b[b["date"] <= exp]["close"].iloc[-1])
            d = evaluate_exit(entry.ask, path, exp, ex, e, exp_close)
            pnl = (d.price - entry.ask) * CONTRACT_MULTIPLIER - 2 * ex.commission_per_contract
            cost = entry.ask * CONTRACT_MULTIPLIER + ex.commission_per_contract
            trades.append(Trade(ticker, "deskC", e, entry.contract, entry.ask, d.day, d.price,
                                d.reason, d.peak_mark, pnl / cost, pnl, (d.day - e).days))
            busy = d.day
    return trades, missing, log


# The original Desk C study. Its +50% lock could never fire under the +40%
# take-profit, so it is written here as "no profit lock" (same results).
FROZEN_EXITS = ExitParams(take_profit_pct=0.40, max_hold_days=21, lock_trigger_pct=None)

# Exit grid for the walk-forward. Every profit lock arms below every take-profit,
# and None keeps "no lock" as a candidate so training can reject the lock.
EXIT_GRID = {
    "take_profit_pct": [0.40, 0.80],
    "lock_trigger_pct": [None, 0.20, 0.30],
    "lock_floor_pct": [0.10, 0.15],
}


def load_desk_c(data_dir):
    data_dir = Path(data_dir)
    plan = apply_exclusions(pd.read_csv(data_dir / "plan_c_all30.csv", dtype={"entry_date": str, "target_expiration": str}))
    paths = _data.load_paths([data_dir / "options_itm", data_dir / "options_c"])
    bars = {p.stem: _data.load_bars(p) for p in sorted((data_dir / "bars_tv").glob("*.csv"))}
    return plan, paths, bars


def run_desk_c(data_dir, ex=FROZEN_EXITS):
    ex.validate()
    return run(*load_desk_c(data_dir), ex)


def desk_c_runner(data_dir, base=FROZEN_EXITS):
    """Return run(params, start, end) for stats.walk_forward. Each exit setting
    is simulated once over the full plan, then sliced by entry date."""
    plan, paths, bars = load_desk_c(data_dir)
    cache = {}

    def run_params(params, start, end):
        key = tuple(sorted(params.items()))
        if key not in cache:
            ex = replace(base, **params)
            ex.validate()
            cache[key] = run(plan, paths, bars, ex)[0]
        return [t for t in cache[key] if start <= t.entry_date <= end]

    return run_params
