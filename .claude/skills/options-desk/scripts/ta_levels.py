#!/usr/bin/env python3
"""ta_levels.py — daily technical levels for choosing entry triggers and invalidation.

Input: daily OHLCV CSV with columns timestamp(or date),open,high,low,close,volume, any row order
(e.g. Alpha Vantage TIME_SERIES_DAILY saved as CSV). Uses the last row as "today's close".
Output JSON: SMA10/20/50/100/200, EMA10/20/50, RSI14 (Wilder), MACD 12/26/9, ATR14 (Wilder),
Bollinger 20/2, classic floor pivots for the NEXT session, 50-bar range, Fibonacci retracements of
the largest move inside that range, unfilled gaps in the last 60 bars, volume vs 20-day average.

These are descriptive levels. Label patterns honestly: two pivots within 1.5% are "equal highs/lows",
not a confirmed double top/bottom; a MACD below its signal but closing in is "narrowing", not "crossing".

Usage: python ta_levels.py --csv tsla_daily.csv --out tsla_levels.json
"""
import argparse
import csv
import json


def sma(xs, n):
    return sum(xs[-n:]) / n if len(xs) >= n else None


def ema_series(xs, n):
    if len(xs) < n:
        return []
    k = 2 / (n + 1)
    e = [sum(xs[:n]) / n]
    for x in xs[n:]:
        e.append(x * k + e[-1] * (1 - k))
    return [None] * (n - 1) + e


def wilder(vals, n):
    if len(vals) < n:
        return None
    a = sum(vals[:n]) / n
    for v in vals[n:]:
        a = (a * (n - 1) + v) / n
    return a


def rsi(closes, n=14):
    ch = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    g, l = wilder([max(c, 0) for c in ch], n), wilder([max(-c, 0) for c in ch], n)
    if g is None:
        return None
    return 100.0 if l == 0 else 100 - 100 / (1 + g / l)


def r(x, d=2):
    return None if x is None else round(x, d)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--csv", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--range-bars", type=int, default=50)
    a = p.parse_args()
    rows = list(csv.DictReader(open(a.csv)))
    key = "timestamp" if "timestamp" in rows[0] else "date"
    rows.sort(key=lambda x: x[key])
    D = [x[key] for x in rows]
    O, H, L, C, V = ([float(x[c]) for x in rows] for c in ("open", "high", "low", "close", "volume"))
    e12, e26 = ema_series(C, 12), ema_series(C, 26)
    macd = [x - y for x, y in zip(e12, e26) if x is not None and y is not None]
    sig = ema_series(macd, 9)
    tr = [H[0] - L[0]] + [max(H[i] - L[i], abs(H[i] - C[i - 1]), abs(L[i] - C[i - 1])) for i in range(1, len(C))]
    mid20 = sma(C, 20)
    sd20 = (sum((c - mid20) ** 2 for c in C[-20:]) / 20) ** 0.5 if mid20 else None
    ph, pl, pc = H[-1], L[-1], C[-1]
    P = (ph + pl + pc) / 3
    n = min(a.range_bars, len(C))
    rh, rl = H[-n:], L[-n:]
    hi_i, lo_i = max(range(n), key=lambda i: rh[i]), min(range(n), key=lambda i: rl[i])
    # Fib of the most recent swing: from the later range extreme to the opposite extreme printed after it
    # (e.g. range high Dec 3 -> lowest low since). If the later extreme is the last bar, use the full range leg.
    last_i = max(hi_i, lo_i)
    if last_i < n - 2:
        if last_i == hi_i:
            j = last_i + 1 + min(range(n - last_i - 1), key=lambda k: rl[last_i + 1 + k])
            a_, b_, up = rh[hi_i], rl[j], False
            ad, bd = D[-n + hi_i], D[-n + j]
        else:
            j = last_i + 1 + max(range(n - last_i - 1), key=lambda k: rh[last_i + 1 + k])
            a_, b_, up = rl[lo_i], rh[j], True
            ad, bd = D[-n + lo_i], D[-n + j]
    else:
        up = hi_i > lo_i
        a_, b_ = (rl[lo_i], rh[hi_i]) if up else (rh[hi_i], rl[lo_i])
        ad, bd = (D[-n + lo_i], D[-n + hi_i]) if up else (D[-n + hi_i], D[-n + lo_i])
    leg = {"from": r(a_), "to": r(b_), "from_date": ad, "to_date": bd, "direction": "up" if up else "down"}
    # retracement of the leg: for a down-leg, levels measured back up from the low
    fib = {str(f): r(b_ + (a_ - b_) * f) for f in (0.382, 0.5, 0.618, 0.786)}
    gaps = []
    start = max(1, len(C) - 60)
    for i in range(start, len(C)):
        if L[i] > H[i - 1]:      # gap up: zone H[i-1]..L[i]
            top, bot = L[i], H[i - 1]
            later = min(L[i + 1:], default=None)
            if later is None or later > bot:
                gaps.append({"date": D[i], "type": "up", "zone": [r(bot), r(min(top, later) if later else top)], "filled": False})
        elif H[i] < L[i - 1]:    # gap down: zone H[i]..L[i-1]
            bot, top = H[i], L[i - 1]
            later = max(H[i + 1:], default=None)
            if later is None or later < top:
                gaps.append({"date": D[i], "type": "down", "zone": [r(max(bot, later) if later else bot), r(top)], "filled": False})
    e10, e20, e50 = ema_series(C, 10), ema_series(C, 20), ema_series(C, 50)
    out = {
        "last_date": D[-1], "close": pc, "bars": len(C),
        "sma": {k: r(sma(C, k)) for k in (10, 20, 50, 100, 200)},
        "ema": {"10": r(e10[-1]) if e10 else None, "20": r(e20[-1]) if e20 else None, "50": r(e50[-1]) if e50 else None},
        "rsi14": r(rsi(C), 1),
        "macd": {"line": r(macd[-1]) if macd else None, "signal": r(sig[-1]) if sig else None,
                 "state": None if not sig else ("above signal" if macd[-1] > sig[-1] else
                          ("below signal, narrowing" if abs(macd[-1] - sig[-1]) < abs(macd[-2] - sig[-2]) else "below signal, widening"))},
        "atr14": r(wilder(tr[1:], 14)),
        "bollinger": {"lower": r(mid20 - 2 * sd20) if mid20 else None, "mid": r(mid20), "upper": r(mid20 + 2 * sd20) if mid20 else None},
        "pivots_next_session": {"P": r(P), "R1": r(2 * P - pl), "R2": r(P + ph - pl), "S1": r(2 * P - ph), "S2": r(P - (ph - pl))},
        "range": {"bars": n, "high": r(rh[hi_i]), "high_date": D[-n + hi_i], "low": r(rl[lo_i]), "low_date": D[-n + lo_i]},
        "fib_leg": leg, "fib": fib,
        "unfilled_gaps_60": gaps,
        "volume_vs_20d": r(V[-1] / (sum(V[-21:-1]) / 20), 2) if len(V) > 21 else None,
    }
    json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
