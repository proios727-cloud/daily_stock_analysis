"""Entry signals and plan generation."""
from __future__ import annotations

import math
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

HOLIDAY = {
    date(2024, 3, 29): date(2024, 3, 28),
    date(2025, 4, 18): date(2025, 4, 17),
    date(2026, 6, 19): date(2026, 6, 18),
}


def bull_trend(bars: pd.DataFrame) -> list[tuple[date, str]]:
    c = bars["close"].astype(float)
    ma5 = c.rolling(5).mean()
    ma10 = c.rolling(10).mean()
    ma20 = c.rolling(20).mean()
    slope = ma20.diff(3)
    bull = ((ma5 >= ma10) & (ma10 >= ma20) & (slope > 0)).to_numpy()
    bear = ((ma5 <= ma10) & (ma10 <= ma20) & (slope < 0)).to_numpy()
    dates = list(bars["date"])
    out = []
    for i in range(1, len(dates)):
        if bull[i] and not bull[i - 1]:
            out.append((dates[i], "call"))
        elif bear[i] and not bear[i - 1]:
            out.append((dates[i], "put"))
    return out


def _third_friday(y: int, m: int) -> date:
    d = date(y, m, 15)
    d += timedelta(days=(4 - d.weekday()) % 7)
    return d


def expiry(entry: date) -> date:
    y, m = entry.year, entry.month
    for _ in range(4):
        x = _third_friday(y, m)
        x = HOLIDAY.get(x, x)
        if (x - entry).days >= 17:
            return x
        m += 1
        if m > 12:
            m, y = 1, y + 1
    raise ValueError(f"no expiry found for {entry}")


def _end_date(x: date, e: date, end: date) -> date:
    return min(x, e + timedelta(days=21), end)


def plan_from_bars(ticker, bars, start=date(2024, 1, 2), end=date(2026, 11, 24)) -> list[dict]:
    bars = bars.reset_index(drop=True)
    n = len(bars)
    close = bars["close"].astype(float)
    rv = (np.log(close).diff().rolling(20).std() * math.sqrt(252)).to_numpy()
    hh = bars["high"].astype(float).rolling(20).max().shift(1)
    bo = (close > hh).to_numpy()  # NaN comparison -> False
    dates = list(bars["date"])
    idx = {d: i for i, d in enumerate(dates)}
    rows = []
    for d, right in bull_trend(bars):
        if right != "call":
            continue
        i = idx[d]
        if i + 1 >= n:
            continue
        e = dates[i + 1]
        if not (start <= e <= end):
            continue
        if not rv[i] >= 0.15:
            continue
        age = 99
        for k in range(0, 21):
            if i - k >= 0 and bo[i - k]:
                age = k
                break
        if age > 10:
            continue
        S = float(close.iloc[i + 1])
        x = expiry(e)
        T = (x - e).days / 365
        K = S * math.exp(float(rv[i]) ** 2 / 2 * T)
        rows.append({
            "ticker": ticker,
            "signal_date": d.isoformat(),
            "entry_date": e.isoformat(),
            "right": "call",
            "spot": S,
            "rv20": round(float(rv[i]), 4),
            "bo_age": age,
            "target_expiration": x.isoformat(),
            "target_strike": round(K, 2),
            "end_date": _end_date(x, e, end).isoformat(),
        })
    return rows


def plan_from_sig(ticker, text, end=date(2026, 11, 24), start=None) -> list[dict]:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    n = int(lines[0].strip())
    body = lines[1:]
    assert len(body) == n, f"{ticker}: count {n} != {len(body)} lines"
    rows = []
    for ln in body:
        ds, cs, code = ln.split()
        e = date(int(ds[:4]), int(ds[4:6]), int(ds[6:8]))
        if e > end or (start is not None and e < start):
            continue  # same backtest window as plan_from_bars
        S = float(cs)
        code = int(code)
        rv = (code // 100) / 1e4
        age = code % 100
        x = expiry(e)
        T = (x - e).days / 365
        rows.append({
            "ticker": ticker,
            "entry_date": e.isoformat(),
            "right": "call",
            "spot": S,
            "rv20": rv,
            "bo_age": age,
            "target_expiration": x.isoformat(),
            "target_strike": round(S * math.exp(rv ** 2 / 2 * T), 2),
            "end_date": _end_date(x, e, end).isoformat(),
        })
    return rows


def build_all30(orig10: pd.DataFrame, sig_dir: Path) -> pd.DataFrame:
    rows = []
    for p in sorted(Path(sig_dir).glob("*.txt")):
        rows.extend(plan_from_sig(p.stem, p.read_text()))
    new = pd.DataFrame(rows, columns=list(orig10.columns)) if rows else orig10.iloc[0:0]
    out = pd.concat([orig10, new], ignore_index=True)
    return out.sort_values(["ticker", "entry_date"], kind="stable").reset_index(drop=True)
