"""Bankroll simulation: one-contract-per-trade and sizing-policy simulators."""
from __future__ import annotations

import numpy as np
import pandas as pd

MULT = 100
COM = 0.65


def simulate(trades, bankroll=2000.0, commission=0.65) -> dict:
    events = sorted(trades, key=lambda t: (t.entry_date, t.symbol))
    cash = bankroll
    open_ = []
    taken, skipped = [], []
    curve = [(None, bankroll)]

    def close_due(limit):
        nonlocal cash
        due = sorted((p for p in open_ if limit is None or p.exit_date <= limit),
                     key=lambda p: p.exit_date)
        for p in due:
            cash += p.exit_price * MULT - commission
            open_.remove(p)
            curve.append((p.exit_date, cash + sum(q.entry_price * MULT for q in open_)))

    for t in events:
        close_due(t.entry_date)
        cost = t.entry_price * MULT + commission
        if cost <= cash:
            cash -= cost
            open_.append(t)
            taken.append(t)
        else:
            skipped.append(t)
    close_due(None)

    peak, dd = bankroll, 0.0
    for _, e in curve:
        peak = max(peak, e)
        dd = max(dd, (peak - e) / peak)
    return {
        "start": bankroll,
        "end": cash,
        "net_pnl": cash - bankroll,
        "return_pct": cash / bankroll - 1,
        "taken": len(taken),
        "unaffordable": len(skipped),
        "max_dd_pct": dd,
        "unaffordable_list": [
            (t.symbol, t.entry_date.isoformat(), round(t.entry_price * MULT)) for t in skipped
        ],
    }


class _Pos:
    __slots__ = ("exit", "px", "n", "cost", "ret")

    def __init__(self, exit, px, n, cost, ret):
        self.exit, self.px, self.n, self.cost, self.ret = exit, px, n, cost, ret


def sizing_sim(df, frac=None, max_open=99, vault=0.0, pause=None, start=2000.0) -> dict:
    cash = start
    vault_amt = 0.0
    open_: list[_Pos] = []
    closed: list[float] = []
    curve: list[float] = []
    skipped = 0
    hw = start

    def mark():
        return cash + vault_amt + sum(q.cost for q in open_)

    for r in df.itertuples(index=False):
        for q in sorted((q for q in open_ if q.exit <= r.entry), key=lambda q: q.exit):
            cash += q.n * (q.px * MULT - COM)
            open_.remove(q)
            closed.append(q.ret)
            eq = mark()
            if eq > hw:
                move = vault * (eq - hw)
                cash -= move
                vault_amt += move
                hw = eq
            curve.append(mark())
        if len(open_) >= max_open:
            skipped += 1
            continue
        if pause and len(closed) >= pause[0] and float(np.mean(closed[-pause[0]:])) < pause[1]:
            skipped += 1
            continue
        cost1 = r.entry_px * MULT + COM
        if frac is None:
            n = 1
        else:
            n = max(1, int(frac * (cash + sum(q.cost for q in open_)) // cost1))
        n = min(n, int(cash // cost1))
        if n < 1:
            skipped += 1
            continue
        cash -= n * cost1
        open_.append(_Pos(r.exit, r.exit_px, n, n * cost1, r.ret))

    for q in sorted(open_, key=lambda q: q.exit):
        cash += q.n * (q.px * MULT - COM)
        open_.remove(q)
        curve.append(cash + vault_amt + sum(p.cost for p in open_))

    eq = np.array([start] + curve, dtype=float)
    dd = float(np.max(1 - eq / np.maximum.accumulate(eq)))
    return {
        "end": round(cash + vault_amt),
        "vault": round(vault_amt),
        "maxdd": round(dd, 2),
        "skipped": skipped,
    }


_POLICIES = [
    ("A 1 contract (current)", {}),
    ("B max 3 open", dict(max_open=3)),
    ("C max 3 open + vault 50% of new highs", dict(max_open=3, vault=0.5)),
    ("D pause if last 10 closed avg < 0", dict(pause=(10, 0.0))),
    ("E max 3 open + vault 50% + pause", dict(max_open=3, vault=0.5, pause=(10, 0.0))),
    ("F compound 5% of equity/trade", dict(frac=0.05)),
    ("G compound 10%/trade", dict(frac=0.10)),
    ("H compound 20%/trade", dict(frac=0.20)),
    ("I compound 5% + max 3 open + vault 50%", dict(frac=0.05, max_open=3, vault=0.5)),
]


def sizing_table(df) -> pd.DataFrame:
    df = df.sort_values(["entry", "ticker"], kind="stable").reset_index(drop=True)
    years = df["entry"].dt.year
    subsets = [
        ("2024-26", df),
        ("start 2025", df[years >= 2025]),
        ("start 2026", df[years == 2026]),
    ]
    rows = []
    for name, kw in _POLICIES:
        row = {"policy": name}
        for col, sub in subsets:
            r = sizing_sim(sub, **kw)
            row[col] = f"${r['end']:,} dd{r['maxdd']:.0%}"
        rows.append(row)
    return pd.DataFrame(rows, columns=["policy", "2024-26", "start 2025", "start 2026"])
