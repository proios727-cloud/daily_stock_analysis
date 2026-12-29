# Dashboard ("Options desk", Data artifact type)

The page (`assets/dashboard_index.html`) reads three datasets:
- `picks`: a JSON file (`desk_picks.json`) made by `build_dashboard_data.py`.
- `alerts`: a JSON file (`desk_alerts.json`).
- `quotes`: a live call on connector **"RH TV HFT"** (the name as claude.ai lists it, with spaces), tool `mcp-tv-get-symbol-data-batch`, args `{symbols: <quote_symbols.json>, columns: [close, high, low, bid, ask, iv, delta, update_mode]}`. A loader on the page turns the keyed answer into rows. Calcs give live state, distance to trigger and invalidation, and live bid and ask (natural for spreads).

`dash/settings.updates` is `"5min"`, so a reopen within 5 minutes reuses the last answer and spares the quota.

## Find it first
Call `list_artifacts` with query "Options desk". If it is there, use that slug and go to "Each run". Create a new one only if none exists, so the user doesn't end up with two.

## First time
1. `create_from_type` with the Data type slug and title "Options desk". Save the returned slug in the user's notes or memory.
2. Call `upload_asset` for `desk_picks.json` and `desk_alerts.json`.
3. `db_write` (or `db_write_files`): `dash/meta {title}`, `dash/settings {updates:"5min"}`, `datasets/picks` and `datasets/alerts` (`source: {kind:"file", url:"/_blob/<id>", name, format:"json"}`, `updated: {at: <now ISO Z>, by:"options-desk skill"}`, `schedule: "Replaced when the options-desk skill is run"`, `staleAfterHours: 30`), `datasets/quotes` (call source above), and `files/index.html {text: <page>}`.
4. Read `data/users/<db_whoami id>/check` and `runs`. If no page has opened yet, run the stored query yourself once to confirm it answers.

## Each run
1. Upload the new `desk_picks.json` and `desk_alerts.json`.
2. `db_get` each dataset for its version, then `db_write update` `datasets/picks` and `datasets/alerts` with the new `source.url` and `updated.at`. If the active symbols changed, also update `datasets/quotes` with `source.args.symbols`.
3. `delete_asset` the previous files once nothing names them.
4. Read `check` and `runs`, and tell the user which headline figures changed.

Everyone who can open the dashboard can read the attached files. The live quotes run with each reader's own TradingView connector.
