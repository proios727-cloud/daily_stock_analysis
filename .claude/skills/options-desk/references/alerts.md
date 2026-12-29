# Alerts

## Create (only when the user asks)
For each spec in `sized.json["alerts"]` with no `skip`, call `mcp-tv-create-alert` with:
- symbol: the spec's `symbol` (e.g. `NASDAQ:TSLA`)
- condition: `cross_up` / `cross_down` at `price`
- expiration: the spec's `expiration` (4:00 PM New York on expiry day)
- message: `<kind> <price> — <picks>`, with "(provisional, re-base after fill)" on breakeven specs
- notifications: push and popup, unless the user asks for others
- auto_deactivate: true. Without it a level alert re-arms and fires on every cross: on 2026-12-24 one IWM alert fired about 25 times as price chopped around 268.50. An existing alert can be fixed with `mcp-tv-update-alert` (`auto_deactivate: true`); its condition and symbol can't be changed, only deleted and recreated.

Then call `mcp-tv-list-alerts` filtered to each symbol, confirm each alert is active, and save `alerts_created.json`.

## Pine (manual add)
`desk.pine` plots the trigger, invalidation, breakeven and extra levels for the chart's ticker and adds alertconditions (numbered 31+ for extra levels). The user pastes it into the Pine editor, adds it to the chart, and can make alerts from its conditions. Check the output with `mcp-tv-validate-pine-script` before handing it over.

## After a fill
- Re-run sizing with `fill.price`, then update or replace the provisional breakeven alert.
- Premium levels: take profit at 1.5× and 2× the fill, stop at 0.5× the fill. A premium alert is set on the OPRA symbol and lags by 15 minutes, so say so.
- Time stop: about 10 trading days before expiry, given as a date.
- To retire alerts: list them by symbol and delete only the IDs this desk created (from `alerts_created.json`). When a pick is withdrawn, delete all of its alerts: entry and breakeven alerts on a dead setup are noise.
