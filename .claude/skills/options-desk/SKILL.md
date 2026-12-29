---
name: options-desk
description: Daily OTM options desk. It checks for events, sets TA levels, quotes a whole chain at one time through TradingView, ranks contracts by how tight their spread is against chain peers, confirms over several separate looks, sizes payoff and odds, writes a Pine indicator, sets TradingView price alerts and keeps an "Options desk" dashboard current. Use it when the user wants opportunistic or cheap option picks, a "desk run", calls or puts on a ticker with entry, stop and breakeven levels, re-quotes or "has anything changed" on their picks, TradingView alerts or Pine for option trades, or a refresh of their options dashboard. Use it even if they only name a ticker and say "best calls", "cheaper call" or "update me".
---

# Options desk

A repeatable daily workflow for finding opportunistic out-of-the-money options. It sizes them honestly and wires up alerts. All times are New York (US Eastern) market time.

The desk measures **cost to trade** (spread against same-time peers) and **market-implied odds** (risk-neutral chance of finishing past breakeven). It does not predict direction. Say that plainly whenever you present picks. Entry levels come from TA and are not backtested.

## Tools

| Need | Tool |
|---|---|
| Option and stock quotes (one batch, ≤50 symbols, options 15 min delayed) | TradingView `mcp-tv-get-symbol-data-batch` |
| Daily bars for TA | TradingView `mcp-tv-get-ohlcv` (or Alpha Vantage `TIME_SERIES_DAILY`) |
| Strikes and expiries | ThetaData `option_list_expirations` / `option_list_strikes` (free tier); or build OPRA symbols directly |
| Earnings / events | Alpha Vantage `EARNINGS_CALENDAR`, TradingView `mcp-tv-get-economic-calendar` |
| Price alerts | TradingView `mcp-tv-create-alert`, `mcp-tv-list-alerts` (always filter by symbol) |
| Pine check | TradingView `mcp-tv-validate-pine-script` |
| Dashboard | claude-artifacts Data type, slug `7dfcf06e-b15d-4b48-aeaf-1d6edfc6d7a0` |

Read `references/data-sources.md` for symbol formats, what is paywalled, and the quota budget.

## Workflow

Keep a work folder per run (e.g. `<scratchpad>/desk-YYYY-MM-DD/`). The look log (`looks.jsonl`) is the exception: keep one per user, across runs, because multi-look confirmation depends on it.

1. **Events check.** Look for earnings, FOMC, CPI or ex-dividend dates before expiry for each ticker. An earnings date inside the window changes IV, so flag it or pick an expiry before it.
2. **TA levels.** Fetch about 250 daily bars, save them as CSV and run `python scripts/ta_levels.py --csv bars.csv --out ta.json`. You get the SMAs and EMAs, RSI, MACD state, ATR, Bollinger bands, pivots, 50-bar range, Fib of the latest swing and unfilled gaps. Pick a **trigger** (the level that confirms the idea) and an **invalidation** (the level that kills it) from these, and write the reason in `basis`. Name a chart pattern only if the levels show it. "Lost SMA10" is honest; "bear flag" without a measured flag is not.
3. **Chain quote: one batch per chain, same time.** Build OPRA symbols (`OPRA:TSLA270115C410.0`) for about 8–12 OTM strikes per side in the chosen expiry. Include the underlying (`NASDAQ:TSLA`). Request columns `close, high, low, bid, ask, delta, iv, theoPrice, update_mode`. Save the raw answer to `batch.json`. One call keeps the peer median same-time. Quotes stitched together from different calls are not comparable.
4. **Rank.** Run `python scripts/rank_chain.py --quotes batch.json --asof <ISO time of the quote, with -05:00> --log looks.jsonl --out ranked.json`. "Tight" means spread % below the median of the same root and expiry (|delta| 0.10–0.40, bid ≥ 0.10, >7 DTE, OTM, theo inside the spread). The script also gives `inefficiency_z` (robust, negative = tighter) and `tight_looks / looks`.
5. **Multi-look confirmation.** A contract that is tight on one look is a candidate. One that is tight on most of 3 or more looks, each at least 30 minutes apart, is confirmed. Quotes taken minutes apart on delayed data are one look, and the script enforces this. Good look times are about 10:15 AM, 12:30 PM and 2:30 PM.
6. **Pick and size.** Write `picks.json` (schema below), one entry per idea. Run `python scripts/size_trade.py --quotes batch.json --picks picks.json --asof <time> --out sized.json --hold-days <days you plan to hold>`. For each pick you get cost, breakeven, P(past breakeven), P(past strike), breakeven distance in SDs, payout at 1 and 2 SD, the rate used, and (with `--hold-days`) what it would be worth at the end of the hold if the stock is down one SD, flat or up one SD, as % of cost. Use that table for swings; don't recompute it by hand. Spreads get mid and natural debit, exit value, round-trip % of mid, max multiple and P(max value). You also get a status: `ok`, `triggered` (the trigger was already crossed today), or `withdraw` (the stock is past invalidation; drop the pick). The output includes de-duplicated alert specs.
7. **Review before presenting.** Check that every number in your write-up comes from `sized.json` or `ranked.json`. Label costs and odds "if bought now at the ask" until the user reports a fill. Put the sensible pick (higher odds, cheaper to trade) beside the potential pick (bigger payout, lower odds). Withdraw anything with status `withdraw` and say why.
8. **Pine.** Run `python scripts/gen_pine.py --sized sized.json --out desk.pine`, then check the output with `mcp-tv-validate-pine-script` before handing it over. The user adds it by hand from the Pine editor.
9. **Alerts: only when the user asks.** Create the alert specs in `sized.json` with `mcp-tv-create-alert`, using simple price crosses on the underlying and an explicit expiration (4:00 PM New York on expiry day, already in the spec). Skip specs marked `skip`. Breakeven alerts are `provisional`; say so. After creating them, list alerts filtered by each symbol to confirm, and save `alerts_created.json` (`[{alert_id, symbol, condition, price}]`). Details are in `references/alerts.md`.
10. **After a fill.** When the user reports a fill price, set `fill: {"price": X}` on that pick and re-run step 6, which re-bases breakeven and odds. Then suggest premium targets (1.5× and 2× the fill), a stop (0.5× the fill) and a time stop (about 10 trading days before expiry). Create those alerts only if the user asks. A premium alert needs the OPRA symbol, which is delayed.
11. **Dashboard.** Run `python scripts/build_dashboard_data.py --sized sized.json --ranked ranked.json --created alerts_created.json --outdir dash/`, then publish or refresh the dashboard as in `references/dashboard.md`.

**Re-quote daily, and whenever the user asks "anything changed?"** Re-run steps 3, 4 and 6 with the same `picks.json` and report changes in status, cost and odds. Re-ranking alone does not count as a new look unless it is at least 30 minutes later.

## picks.json

```json
{"picks": [{
  "id": "tsla-410c", "tier": "Potential", "label": "TSLA 410C Jan15",
  "underlying": "NASDAQ:TSLA", "direction": "bullish",
  "legs": [{"symbol": "OPRA:TSLA270115C410.0", "qty": 1}],
  "trigger": 406.5, "invalidation": 381.7,
  "basis": "trigger = gap-fill start; invalidation = below EMA20 and SMA20 cluster",
  "fill": null,
  "extra_levels": [{"name": "Range high", "price": 430.5, "cross": "up"}]
}]}
```

For a vertical spread, put two legs (`qty` +1 and −1). `tier` is `Sensible` or `Potential`. `extra_levels` adds plot and alert levels.

## Rules, and why

- **Odds are not delta.** Use `p_past_breakeven` (N(d2) at the option's own IV). Delta overstates the chance of profit because it ignores the premium paid.
- **Odds and swing values use the chain's implied rate.** `--rate auto` (the default) calibrates the forward rate from the chain's own near-the-money prices. A zero rate, as earlier versions used, understates calls and overstates time decay when rates are near 5%. Report `rate_used` if anyone asks.
- **Same-time medians only.** Spreads widen and narrow across the day. A peer median from a different time makes any contract look tight or wide at random.
- **Natural and mid for spreads.** Fills happen between them. Showing only mid flatters the trade, so report round-trip % of mid.
- **Withdraw on invalidation, and skip levels already crossed.** An alert on a level the stock is already past fires at once and means nothing.
- **Alerts on the underlying first.** Stock prices are real time. Option quotes are 15 minutes delayed, so premium alerts lag.
- **Quota.** TradingView has a daily tool quota. One batch per chain, one OHLCV per ticker, and `list-alerts` always filtered by symbol (unfiltered it returns more than 100k characters). Don't re-fetch what you saved this run.
- **Not advice.** Present the numbers and their limits. The user decides.

## Files

- `scripts/desklib.py`: shared helpers (OPRA parse, norm CDF, odds).
- `scripts/rank_chain.py`, `size_trade.py`, `ta_levels.py`, `gen_pine.py`, `build_dashboard_data.py`: the steps above; each has `--help`.
- `assets/desk_alerts_template.pine`: the validated Pine template gen_pine fills.
- `assets/dashboard_index.html`: the dashboard page.
- `references/methodology.md`: filters, maths, known pitfalls. Read it before changing thresholds.
- `references/data-sources.md`, `references/alerts.md`, `references/dashboard.md`.
- `assets/fixtures/`: a real 2026-12-22 batch and picks for an offline dry run (`rank_chain` → `size_trade` → `gen_pine` with no live calls).
