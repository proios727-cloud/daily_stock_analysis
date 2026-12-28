#!/usr/bin/env python3
"""rank_chain.py — rank OTM option contracts by bid/ask spread against their SAME-TIME chain peers.

Input is a saved TradingView `mcp-tv-get-symbol-data-batch` response (columns at least:
bid, ask, delta, iv, theoPrice, update_mode; plus `close` on the underlying symbols).
All contracts of one chain must come from ONE batch call, so the peer median is same-time.

Peer group = underlying root + expiry. Kept for ranking: >min-dte days, |delta| in band,
bid >= min-bid, theoPrice inside the spread (+/- 1% of mid, min $0.01), OTM if the spot is in the batch.
"Tight" = spread% below the group median. inefficiency_z = robust z (median/MAD); negative = tighter.

With --log, each run appends one line per contract to a JSONL look log, and every contract
gets `tight_looks` / `looks`: looks counted only when at least --look-gap-min minutes apart
(quotes minutes apart on 15-min-delayed data are the same look).

This measures trading cost, not the odds of profit. Use size_trade.py for odds.

Usage:
  python rank_chain.py --quotes batch.json --asof 2026-12-22T10:10:00-05:00 \
      --log looks.jsonl --out ranked.json [--csv ranked.csv]
"""
import argparse
import csv
import json
import os
import statistics
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from desklib import load_quotes, parse_opra, spot_for, dte, mid, spread_pct  # noqa: E402


def args_():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--quotes", required=True)
    p.add_argument("--asof", required=True, help="ISO time of the quotes, with offset, e.g. 2026-12-22T10:10:00-05:00")
    p.add_argument("--delta-min", type=float, default=0.10)
    p.add_argument("--delta-max", type=float, default=0.40)
    p.add_argument("--min-bid", type=float, default=0.10)
    p.add_argument("--min-dte", type=int, default=7)
    p.add_argument("--min-group", type=int, default=5)
    p.add_argument("--theo-tol-pct", type=float, default=1.0,
                   help="theoPrice may sit outside bid/ask by this %% of mid (min $0.01) before the quote is treated as stale. Default 1.0")
    p.add_argument("--log", help="JSONL look log to append to and count from")
    p.add_argument("--look-gap-min", type=int, default=30)
    p.add_argument("--out", required=True)
    p.add_argument("--csv")
    return p.parse_args()


def count_looks(entries, gap_min):
    """entries: list of (datetime, tight_bool). A look counts only if it is >= gap_min after the last
    counted one; the first quote in each window is the one that counts, so fast re-quotes never double count."""
    looks = tight = 0
    last = None
    for at, t in sorted(entries):
        if last is None or (at - last).total_seconds() >= gap_min * 60:
            looks += 1
            tight += 1 if t else 0
            last = at
    return looks, tight


def main():
    a = args_()
    asof_dt = datetime.fromisoformat(a.asof)
    quotes = load_quotes(a.quotes)
    rows, dropped = [], {"not_opra": 0, "no_quote": 0, "dte": 0, "bid": 0, "delta": 0, "theo": 0, "itm": 0}
    for sym, q in quotes.items():
        if not sym.startswith("OPRA:"):
            dropped["not_opra"] += 1
            continue
        o = parse_opra(sym)
        b, k = q.get("bid"), q.get("ask")
        if b is None or k is None or k <= 0:
            dropped["no_quote"] += 1
            continue
        d = dte(o["expiry"], asof_dt.date())
        spot = spot_for(quotes, o["root"])
        call = o["right"] == "C"
        r = {
            "symbol": sym, "root": o["root"], "expiry": o["expiry"].isoformat(), "right": o["right"],
            "strike": o["strike"], "dte": d, "bid": b, "ask": k, "mid": round(mid(b, k), 4),
            "spread_pct": round(spread_pct(b, k), 3) if mid(b, k) > 0 else None,
            "abs_delta": abs(q["delta"]) if q.get("delta") is not None else None,
            "iv": q.get("iv"), "theo": q.get("theoPrice"), "update_mode": q.get("update_mode"), "spot": spot,
        }
        reason = None
        tol = max(0.01, mid(b, k) * a.theo_tol_pct / 100.0)
        if d <= a.min_dte:
            reason = "dte"
        elif b < a.min_bid:
            reason = "bid"
        elif r["abs_delta"] is None or not (a.delta_min <= r["abs_delta"] <= a.delta_max):
            reason = "delta"
        elif r["theo"] is not None and not (b - tol <= r["theo"] <= k + tol):
            reason = "theo"
        elif spot is not None and ((call and o["strike"] <= spot) or ((not call) and o["strike"] >= spot)):
            reason = "itm"
        r["in_band"] = reason is None
        r["excluded_reason"] = reason
        if reason:
            dropped[reason] += 1
        rows.append(r)

    groups = {}
    for r in rows:
        groups.setdefault((r["root"], r["expiry"]), []).append(r)
    summary = []
    for (root, exp), g in groups.items():
        band = [r["spread_pct"] for r in g if r["in_band"] and r["spread_pct"] is not None]
        med = statistics.median(band) if len(band) >= a.min_group else None
        mad = statistics.median([abs(x - med) for x in band]) if med is not None else None
        denom = max(1.4826 * mad, med * 0.05, 0.01) if med is not None else None
        for r in g:
            r["group_median"] = round(med, 3) if med is not None else None
            r["group_n"] = len(band)
            if med is not None and r["spread_pct"] is not None:
                r["inefficiency_z"] = round((r["spread_pct"] - med) / denom, 2)
                r["tight"] = r["spread_pct"] < med
            else:
                r["inefficiency_z"] = None
                r["tight"] = None
        summary.append({"root": root, "expiry": exp, "median_spread_pct": r["group_median"], "n": len(band),
                        "note": None if med is not None else f"fewer than {a.min_group} peers: no median, nothing ranked"})

    if a.log:
        with open(a.log, "a") as f:
            for r in rows:
                if r["tight"] is not None:
                    f.write(json.dumps({"at": asof_dt.isoformat(), "symbol": r["symbol"], "spread_pct": r["spread_pct"],
                                        "median": r["group_median"], "tight": r["tight"]}) + "\n")
        hist = {}
        with open(a.log) as f:
            for line in f:
                if line.strip():
                    e = json.loads(line)
                    hist.setdefault(e["symbol"], []).append((datetime.fromisoformat(e["at"]), e["tight"]))
        for r in rows:
            r["looks"], r["tight_looks"] = count_looks(hist.get(r["symbol"], []), a.look_gap_min)

    ranked = sorted([r for r in rows if r["in_band"] and r["inefficiency_z"] is not None], key=lambda r: r["inefficiency_z"])
    out = {"asof": asof_dt.isoformat(), "groups": summary, "dropped": dropped, "ranked": ranked,
           "all": sorted(rows, key=lambda r: (r["root"], r["expiry"], r["right"], r["strike"]))}
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1)
    if a.csv:
        cols = ["symbol", "dte", "bid", "ask", "spread_pct", "group_median", "inefficiency_z", "tight", "abs_delta", "iv",
                "looks", "tight_looks"]
        with open(a.csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(ranked)
    for s in summary:
        print(f"{s['root']} {s['expiry']}: median {s['median_spread_pct']}% n={s['n']}" + (f"  ({s['note']})" if s["note"] else ""))
    print("dropped:", dropped)
    for r in ranked[:15]:
        lk = f" looks {r.get('tight_looks')}/{r.get('looks')}" if "looks" in r else ""
        print(f"  {r['symbol']:<24} {r['bid']:.2f}/{r['ask']:.2f} {r['spread_pct']:.2f}% vs {r['group_median']:.2f}% z={r['inefficiency_z']:+.2f}{lk}")


if __name__ == "__main__":
    main()
