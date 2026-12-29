#!/usr/bin/env python3
"""build_dashboard_data.py — turn sized.json (+ ranked.json, + created-alert ids) into the two JSON files
the Options Desk dashboard reads: desk_picks.json and desk_alerts.json ({rows, meta} each), plus the
symbol list for the dashboard's live quote query.

Usage:
  python build_dashboard_data.py --sized sized.json --ranked ranked.json \
      [--created alerts_created.json] --outdir dash/
alerts_created.json: list of {"alert_id", "symbol", "condition", "price"} for alerts actually created.
"""
import argparse
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from desklib import opra_symbol, parse_opra  # noqa: E402


def canon(sym):
    """One spelling per contract, so C280 and C280.0 match."""
    try:
        o = parse_opra(sym)
    except (ValueError, TypeError):
        return sym
    return opra_symbol(o["root"], o["expiry"], o["right"], o["strike"])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sized", required=True)
    p.add_argument("--ranked")
    p.add_argument("--created")
    p.add_argument("--outdir", required=True)
    a = p.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    sized = json.load(open(a.sized))
    ranked = {canon(r["symbol"]): r for r in json.load(open(a.ranked))["all"]} if a.ranked else {}
    created = json.load(open(a.created)) if a.created else []
    cmap = {(c["symbol"], c["condition"], round(float(c["price"]), 2)): c["alert_id"] for c in created}
    asof = sized["asof"]

    rows, symbols = [], []
    for pk in sized["picks"]:
        m = pk["metrics"]
        legs = pk["legs"]
        long_leg = next(l["symbol"] for l in legs if l["qty"] > 0)
        short_leg = next((l["symbol"] for l in legs if l["qty"] < 0), None)
        rk = ranked.get(canon(long_leg), {})
        if rk.get("group_median") is None:
            rk = {}  # chain too small for a median: no tight/looks figures
        rows.append({
            "id": pk["id"], "tier": pk["tier"], "label": pk["label"], "direction": pk["direction"],
            "status": pk["status"], "underlying": pk["underlying"], "long_symbol": long_leg, "short_symbol": short_leg or "",
            "spot_at_snapshot": pk["spot"], "trigger": pk["trigger"], "invalidation": pk["invalidation"],
            "breakeven": m["breakeven"], "cost_usd": m["cost_usd"], "cost_per_share": m["cost_per_share"],
            "p_past_breakeven": m["p_past_breakeven"], "dte": pk["dte"], "expiry": pk["expiry"],
            "spread_pct": rk.get("spread_pct") if not short_leg else m.get("round_trip_pct_of_mid"),
            "typical_spread_pct": rk.get("group_median") if not short_leg else None,
            "tight": rk.get("tight") if not short_leg else None,
            "tight_looks": rk.get("tight_looks"), "looks": rk.get("looks"),
            "max_multiple": m.get("max_multiple"), "basis": pk.get("basis", ""),
            "fill_price": (pk.get("fill") or {}).get("price"),
            "notes": "; ".join(pk.get("warnings", [])),
            "snapshot_at": pk.get("asof", asof),  # per pick when picks came from different snapshots
        })
        for s in [pk["underlying"]] + [l["symbol"] for l in legs]:
            if s not in symbols and pk["status"] != "withdraw":
                symbols.append(s)
    al = []
    for x in sized["alerts"]:
        aid = cmap.get((x["symbol"], x["condition"], round(x["price"], 2)))
        al.append({"key": f"{x['symbol']}|{x['condition']}|{x['price']:.2f}", "symbol": x["symbol"], "kind": x["kind"],
                   "condition": x["condition"].replace("_", " "), "price": x["price"],
                   "picks": ", ".join(x["picks"]), "alert_id": str(aid) if aid else "",
                   "state": "live" if aid else ("skipped: " + x["skip"] if x.get("skip") else "not created"),
                   "provisional": bool(x.get("provisional")), "expires": x["expiration"]})
    # Alerts created on the account that no current spec names (e.g. a later level, or one kept
    # from an earlier run) still exist and still fire, so list them too.
    seen = {(x["symbol"], x["condition"], round(x["price"], 2)) for x in sized["alerts"]}
    for c in created:
        k = (c["symbol"], c["condition"], round(float(c["price"]), 2))
        if k in seen:
            continue
        al.append({"key": f"{c['symbol']}|{c['condition']}|{float(c['price']):.2f}", "symbol": c["symbol"],
                   "kind": c.get("kind", "level"), "condition": c["condition"].replace("_", " "),
                   "price": float(c["price"]), "picks": c.get("picks", ""), "alert_id": str(c["alert_id"]),
                   "state": "live", "provisional": False, "expires": c.get("expiration", "")})
    meta = [{"label": "Built by", "value": "options-desk/scripts/build_dashboard_data.py"},
            {"label": "Quotes as of", "value": asof},
            {"label": "Odds", "value": "Risk-neutral chance of finishing past breakeven at expiry, at the option's own IV and the chain-implied rate. Not a forecast."},
            {"label": "Cost basis", "value": "Ask (natural debit for spreads) unless a fill price is recorded."}]
    json.dump({"rows": rows, "meta": meta}, open(os.path.join(a.outdir, "desk_picks.json"), "w"), indent=1)
    json.dump({"rows": al, "meta": meta[:2]}, open(os.path.join(a.outdir, "desk_alerts.json"), "w"), indent=1)
    json.dump(symbols, open(os.path.join(a.outdir, "quote_symbols.json"), "w"))
    print(f"{len(rows)} picks, {len(al)} alerts ({sum(1 for r in al if r['alert_id'])} live), {len(symbols)} quote symbols")
    print("generated", datetime.now().isoformat(timespec="seconds"))


if __name__ == "__main__":
    main()
