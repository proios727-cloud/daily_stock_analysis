# Data sources

## TradingView (connector "RH TV HFT")
- `mcp-tv-get-symbol-data-batch`: up to 50 symbols per call. Its answer is `{data: {SYMBOL: {col: value}}, missing, success}`, keyed by symbol rather than given as rows.
  - Options: `OPRA:<ROOT><YYMMDD><C|P><strike>.0`, e.g. `OPRA:IWM270115P262.0`. They give bid, ask, delta, iv and theoPrice. `update_mode` is `delayed_streaming_900`, i.e. 15 minutes delayed.
  - Stocks and ETFs: `NASDAQ:TSLA`, `NASDAQ:NVDA`, `AMEX:IWM`, `AMEX:SPY`. They give close, high and low in real time (`streaming`). **bid and ask are always null** for stocks, so use close.
  - An unknown symbol is listed in `missing` and never comes back as zeros. Check `missing_count`.
- `mcp-tv-get-ohlcv`: daily bars for TA.
- `mcp-tv-create-alert`: simple price conditions only (cross up or down, greater or less than). Give an explicit expiration.
- `mcp-tv-list-alerts`: always pass a symbol filter, since the unfiltered answer runs past 100k characters.
- `mcp-tv-validate-pine-script`: run it before handing Pine over.
- Daily quota. A typical run is 1 batch per chain, 1 OHLCV per ticker, 1–10 alerts and 1 validation.

## ThetaData (free tier)
- Works: `option_list_expirations`, `option_list_strikes`, `stock_snapshot_quote` (may lag), `calendar_open_today`.
- Paywalled on free: option snapshot quotes, Greeks and history. Use TradingView for quotes.

## Alpha Vantage
- `EARNINGS_CALENDAR` (CSV, 3-month horizon), `COMPANY_OVERVIEW`, `TIME_SERIES_DAILY`.
- `REALTIME_OPTIONS` is premium-only. The free key returns an info message rather than data.
- The free key allows about 25 calls a day, so use it for events and fundamentals only.

## Times
- Write every `--asof` as ISO with a New York offset (`-05:00` in winter, `-04:00` in summer).
- Alert expiry is 4:00 PM New York on the option's expiry day, as UTC (e.g. `2027-01-15T21:00:00Z`). `size_trade.py` computes it with zoneinfo.
