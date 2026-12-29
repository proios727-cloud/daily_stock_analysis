#!/usr/bin/env python3
"""size_trade.py — price each pick in picks.json off a saved TradingView batch quote.

For every pick: cost, breakeven, distance in 1-sd units, risk-neutral odds of finishing past
breakeven (NOT delta), payout multiples, spread round-trip cost, and a status:
  ok        — setup intact, entry trigger not yet crossed
  triggered — trigger already crossed today (entry would be a chase; re-check price)
  withdraw  — invalidation crossed: drop the pick, do not alert it
Numbers are "if bought now at the ask" unless the pick has a `fill`, in which case BE uses the fill.

Odds use a forward rate. --rate auto (default) takes the median rate implied by the chain's own
near-the-money option prices, per root and expiry; --rate 0.04 fixes it; --rate 0 reproduces the
old zero-rate numbers. --hold-days N adds what each pick would be worth N calendar days later if the
stock is down one SD, flat, or up one SD over those N days (same IV, same rate), as % of cost.

Also writes the TradingView price-alert specs (entry, invalidation, breakeven, extra levels),
skipping levels already crossed and expiring at the option's expiry, 4:00 PM New York time.

Usage:
  python size_trade.py --quotes batch.json --picks picks.json --asof 2026-12-22T10:10:00-05:00 --out sized.json \
      [--rate auto|0.04] [--hold-days 3]
"""
import argparse
import json
import os
import sys
from datetime import datetime, time
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from desklib import load_quotes, parse_opra, dte, mid, prob_beyond, one_sd, bs_price, chain_rate  # noqa: E402

NY = ZoneInfo("America/New_York")


def a_():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--quotes", required=True)
    p.add_argument("--picks", required=True)
    p.add_argument("--asof", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--rate", default="auto", help="auto (chain-implied, default) or a fixed annual rate such as 0.04")
    p.add_argument("--hold-days", type=int, help="also value each pick this many calendar days later")
    return p.parse_args()


def r2(x):
    return None if x is None else round(x, 2)


def expiry_utc(exp):
    return datetime.combine(exp, time(16, 0), NY).astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")


def crossed(level, direction_up, spot, hi, lo):
    """Has price already been through `level` today in the alert's direction?"""
    if level is None or spot is None:
        return False
    # strict against the day's extreme: a trigger set AT today's low/high is a "new low/high" alert, not crossed
    if direction_up:
        return spot >= level or (hi is not None and hi > level)
    return spot <= level or (lo is not None and lo < level)


def hold_table(legs, quotes, spot, days, cost, rate, hold):
    """Value after `hold` days if the stock is down 1 SD, flat or up 1 SD over the hold, as % of cost."""
    if not hold or not cost or hold >= days:
        return None
    ivs = [quotes[l["symbol"]].get("iv") for l in legs]
    if not all(ivs):
        return None
    move = spot * ivs[0] * (hold / 365.0) ** 0.5
    left = days - hold
    out = {"hold_days": hold, "move_1sd": r2(move)}
    for name, s in (("down_1sd", spot - move), ("flat", spot), ("up_1sd", spot + move)):
        v = 0.0
        for l, iv in zip(legs, ivs):
            o = parse_opra(l["symbol"])
            v += l["qty"] * bs_price(s, o["strike"], iv, left, o["right"] == "C", rate)
        out[name + "_value"] = r2(v)
        out[name + "_pct"] = r2((v / cost - 1) * 100)
    return out


def size_single(leg, q, o, spot, days, fill, rate=0.0):
    call = o["right"] == "C"
    cost = fill if fill is not None else q["ask"]
    be = o["strike"] + cost if call else o["strike"] - cost
    iv = q.get("iv")
    sd = one_sd(spot, iv, days) if (spot and iv) else None
    out = {"kind": "single", "cost_per_share": r2(cost), "cost_usd": r2(cost * 100), "bid": q["bid"], "ask": q["ask"],
           "breakeven": r2(be), "iv": iv, "abs_delta": abs(q["delta"]) if q.get("delta") is not None else None,
           "p_past_breakeven": r2(prob_beyond(spot, be, iv, days, call, rate)),
           "p_past_strike": r2(prob_beyond(spot, o["strike"], iv, days, call, rate))}
    if sd:
        out["breakeven_sd"] = r2(abs(be - spot) / sd)
        out["one_sd_move"] = r2(sd)
        for n in (1, 2):
            tgt = spot + n * sd if call else spot - n * sd
            val = max(0.0, tgt - o["strike"]) if call else max(0.0, o["strike"] - tgt)
            out[f"payout_at_{n}sd"] = r2(val / cost) if cost else None
    out["dist_to_breakeven_pct"] = r2((be / spot - 1) * 100) if spot else None
    return out, call


def size_vertical(legs, quotes, spot, days, fill, rate=0.0):
    lo_leg, hi_leg = (legs[0], legs[1]) if legs[0]["qty"] > 0 else (legs[1], legs[0])
    ql, qs = quotes[lo_leg["symbol"]], quotes[hi_leg["symbol"]]
    ol, os_ = parse_opra(lo_leg["symbol"]), parse_opra(hi_leg["symbol"])
    call = ol["right"] == "C"
    width = abs(os_["strike"] - ol["strike"])
    d_mid = mid(ql["bid"], ql["ask"]) - mid(qs["bid"], qs["ask"])
    d_nat = ql["ask"] - qs["bid"]            # what you pay crossing both spreads
    d_exit = ql["bid"] - qs["ask"]           # what you get selling it back right away
    cost = fill if fill is not None else d_nat
    be_mid = ol["strike"] + d_mid if call else ol["strike"] - d_mid
    be = ol["strike"] + cost if call else ol["strike"] - cost
    iv = (ql.get("iv") + qs.get("iv")) / 2 if ql.get("iv") and qs.get("iv") else None
    return {"kind": "vertical", "long": lo_leg["symbol"], "short": hi_leg["symbol"], "width": width,
            "debit_mid": r2(d_mid), "debit_natural": r2(d_nat), "exit_now": r2(d_exit),
            "round_trip_pct_of_mid": r2((d_nat - d_exit) / d_mid * 100) if d_mid > 0 else None,
            "cost_per_share": r2(cost), "cost_usd": r2(cost * 100),
            "breakeven": r2(be), "breakeven_at_mid": r2(be_mid),
            "max_multiple": r2(width / cost) if cost > 0 else None,
            "max_multiple_at_mid": r2(width / d_mid) if d_mid > 0 else None,
            "p_past_breakeven": r2(prob_beyond(spot, be, iv, days, call, rate)),
            "p_max_value": r2(prob_beyond(spot, os_["strike"], iv, days, call, rate)),
            "dist_to_breakeven_pct": r2((be / spot - 1) * 100) if spot else None}, call


def main():
    a = a_()
    quotes = load_quotes(a.quotes)
    cfg = json.load(open(a.picks))
    asof = datetime.fromisoformat(a.asof)
    sized, alerts, problems = [], [], []
    rate_cache = {}
    for p in cfg["picks"]:
        u = quotes.get(p["underlying"], {})
        spot, hi, lo = u.get("close"), u.get("high"), u.get("low")
        missing = [l["symbol"] for l in p["legs"] if l["symbol"] not in quotes or quotes[l["symbol"]].get("ask") is None]
        if spot is None or missing:
            problems.append({"id": p["id"], "missing": missing or [p["underlying"]]})
            continue
        exp = parse_opra(p["legs"][0]["symbol"])["expiry"]
        days = dte(exp, asof.date())
        fill = (p.get("fill") or {}).get("price")
        o0 = parse_opra(p["legs"][0]["symbol"])
        if a.rate == "auto":
            key = (o0["root"], exp)
            if key not in rate_cache:
                rate_cache[key] = chain_rate(quotes, o0["root"], exp, spot, days)
            rate, n = rate_cache[key]
            src = f"chain-implied median of {n} contracts" if rate is not None else "no usable contracts: r=0"
            rate = rate or 0.0
        else:
            rate, src = float(a.rate), "fixed"
        if len(p["legs"]) == 1:
            m, call = size_single(p["legs"][0], quotes[p["legs"][0]["symbol"]], o0, spot, days, fill, rate)
        else:
            m, call = size_vertical(p["legs"], quotes, spot, days, fill, rate)
        m["rate_used"] = round(rate, 4)
        m["rate_source"] = src
        ht = hold_table(p["legs"], quotes, spot, days, m["cost_per_share"], rate, a.hold_days)
        if ht:
            m["hold"] = ht
        bull = p["direction"] == "bullish"
        inv_hit = crossed(p.get("invalidation"), not bull, spot, hi, lo) if spot is not None else False
        # invalidation counts on the LAST price only: an intraday poke is a warning, a print beyond it withdraws
        inv_now = (spot < p["invalidation"]) if bull else (spot > p["invalidation"])
        trig_hit = crossed(p.get("trigger"), bull, spot, hi, lo)
        status = "withdraw" if inv_now else ("triggered" if trig_hit else "ok")
        warn = []
        if inv_hit and not inv_now:
            warn.append("invalidation touched intraday")
        if fill is None:
            warn.append("breakeven assumes buying now at the ask; re-base after your fill")
        rec = dict(p, spot=spot, day_high=hi, day_low=lo, dte=days, expiry=exp.isoformat(), status=status,
                   warnings=warn, metrics=m,
                   dist_to_trigger_pct=r2((p["trigger"] / spot - 1) * 100) if p.get("trigger") else None,
                   dist_to_invalidation_pct=r2((p["invalidation"] / spot - 1) * 100) if p.get("invalidation") else None)
        sized.append(rec)
        if status == "withdraw":
            continue
        root = p["underlying"].split(":")[-1]
        lvls = [("entry", p.get("trigger"), bull, f"entry trigger for {p['label']}"),
                ("invalidation", p.get("invalidation"), not bull, f"{p['label']} setup invalidated - skip entry / review exit"),
                ("breakeven", m["breakeven"], bull, f"{p['label']} at expiry breakeven - consider trimming")]
        lvls += [(x["name"], x["price"], x["cross"] == "up", x.get("note", x["name"])) for x in p.get("extra_levels", [])]
        for kind, price, up, note in lvls:
            if price is None:
                continue
            spec = {"pick": p["id"], "kind": kind, "symbol": p["underlying"], "price": round(price, 2),
                    "condition": "cross_up" if up else "cross_down",
                    "name": f"DSA {root} {kind} {price:.2f} ({p['label']})"[:300],
                    "message": f"DSA {root} crossed {'UP' if up else 'DOWN'} {price:.2f} - {note}. Re-quote before acting.",
                    "expiration": expiry_utc(exp), "provisional": kind == "breakeven" and fill is None}
            if kind != "invalidation" and crossed(price, up, spot, hi, lo):
                spec["skip"] = "already crossed today"
            alerts.append(spec)
    # one alert per (symbol, direction, price): picks that share a level share the alert
    merged = {}
    for x in alerts:
        k = (x["symbol"], x["condition"], x["price"])
        if k in merged:
            m0 = merged[k]
            m0["picks"].append(x["pick"])
            m0["provisional"] = m0["provisional"] or x["provisional"]
            continue
        x["picks"] = [x.pop("pick")]
        merged[k] = x
    alerts = list(merged.values())
    for x in alerts:
        if len(x["picks"]) > 1:
            labels = [p["label"] for p in cfg["picks"] if p["id"] in x["picks"]]
            root = x["symbol"].split(":")[-1]
            x["name"] = f"DSA {root} {x['kind']} {x['price']:.2f} ({' / '.join(labels)})"[:300]
    out = {"asof": asof.isoformat(), "picks": sized, "alerts": alerts, "problems": problems}
    json.dump(out, open(a.out, "w"), indent=1)
    for s in sized:
        m = s["metrics"]
        print(f"{s['id']:<14} {s['status']:<9} spot {s['spot']} cost ${m['cost_usd']} BE {m['breakeven']} "
              f"P(past BE) {m['p_past_breakeven']} " + ("; ".join(s["warnings"])))
    live = [x for x in alerts if not x.get("skip")]
    print(f"alerts: {len(live)} to create, {len(alerts) - len(live)} skipped (already crossed)")
    if problems:
        print("problems:", problems)


if __name__ == "__main__":
    main()
