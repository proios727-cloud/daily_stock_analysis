# Methodology

## Spread ranking (rank_chain.py)
- spread % = (ask − bid) / mid × 100.
- Peer group = same root and expiry, from one batch. Kept for the median: >7 DTE, |delta| 0.10–0.40, bid ≥ 0.10, OTM (when the spot is in the batch), and theoPrice inside [bid, ask] ± max($0.01, 1% of mid). The group needs at least 5 contracts.
- Every row, even one outside the band, gets the group median, `tight` (spread % < median) and a robust z = (spread % − median) / max(1.4826·MAD, 5% of median, 0.01). The floor stops a very uniform chain from inflating z.
- The theo tolerance used to be a flat ±$0.01. That dropped good contracts whose theo sat a few cents outside the spread and moved the medians. Relative tolerance fixed it. With the filter off the medians move a little (NVDA Jan15 on 2026-12-22: 1.37% filtered vs 1.30% unfiltered) and the conclusions don't change.
- A contract exactly at the median is **not** tight.

## Looks
- A look is a batch quote. Looks count separately only if they are at least 30 minutes apart (greedy, earliest first). Delayed quotes a few minutes apart are the same market snapshot.
- Report "tight on X of Y separate looks", never the raw number of quotes.

## Odds (size_trade.py)
- P(past level) = N(d2), with d2 = [ln(S/K) + (r − ½σ²)T] / (σ√T) and the option's own IV. T is calendar days to expiry ÷ 365, from the dates. For puts it is the mirror image.
- r is the forward rate (interest less dividends). `--rate auto` takes, per root and expiry, the median rate that makes Black-Scholes at each contract's IV equal its theoPrice (or mid), over contracts with |delta| 0.20–0.80, clamped to −2%…10%. On 2026-12-22 that gave 2.6–3.9%, and on 2026-12-28 2.3–4.8%. `--rate 0` reproduces the old zero-rate numbers exactly.
- Hold table (`--hold-days N`): Black-Scholes value N calendar days on, same IV and rate, with the stock moved by one SD over N days (spot × IV × √(N/365)), as % of cost paid. Cost is the ask, so the flat case includes the spread you paid.
- Breakeven: long call K + debit, long put K − debit. Vertical: long strike ± debit, with max value = width.
- Cost basis: the ask (natural debit for a spread) unless `fill.price` is set. Mid is also reported for spreads.
- These are risk-neutral, market-implied numbers. They are not forecasts, and they include no edge from the TA trigger.

## Status
- `withdraw`: the last price is beyond invalidation (bullish: below; bearish: above).
- `triggered`: the day's high or low has strictly crossed the trigger. Equal to the trigger is not a cross, so a trigger at today's low is still pending.
- Alerts are skipped for levels already crossed.

## Pitfalls seen
- Stitching chain quotes from several calls made medians meaningless, so use one batch.
- Counting 6 looks when 2 of them were 4 minutes apart: the real count was 5.
- A pick that had crossed invalidation was kept (NVDA 160C on 2026-12-22). Status now withdraws it automatically.
- Duplicate alerts for picks that share levels (a single option and a spread on the same stock). Alerts are de-duplicated by (symbol, condition, price).
- Strike spelling: TradingView echoes each symbol as requested, so `OPRA:AMZN270115C280` and `...C280.0` are different keys. `load_quotes` now resolves either spelling; still prefer `opra_symbol()` (always `.0` for whole strikes).
- Invalidation touched intraday but closed back above (TSLA 2026-12-28: low 379.78 vs 381.70, last 384.6). Status stays `ok` with a warning, because status uses the last price. Report it as a broken setup and let the user decide; don't present it as a fresh entry.
- Zero-rate bias (found 2026-12-29): with r = 0, a 3-day 'flat' scenario for near-the-money index calls showed −17% to −26%. Calibrated to the market's own option prices it was −7% to −13%. The model price had been compared with a market price that includes the rate. Fixed by `--rate auto`.
