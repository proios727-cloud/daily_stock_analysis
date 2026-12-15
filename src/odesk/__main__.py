"""python -m src.odesk <data_dir>: run frozen Desk C on saved EOD data and print the summary (paper research only)."""
import sys
from datetime import date
from pathlib import Path
from . import bankroll, engine, stats

if len(sys.argv) < 2:
    sys.exit("usage: python -m src.odesk <data_dir>  (e.g. unpack tests/fixtures/odesk/data.tar.gz first)")
data_dir = Path(sys.argv[1])
trades, missing, log = engine.run_desk_c(data_dir)
s = stats.summary(trades)
if not s["n"]:
    sys.exit(f"no trades (missing {len(missing)}, skips {len(log)})")
print(f"trades {s['n']}  mean {s['mean']:+.1%}  t {s['t']:.2f}  median {s['med']:+.1%}  win {s['win']:.0%}  pf {s['pf']:.2f}")
print(f"missing {len(missing)}  skips {len(log)}")
b = bankroll.simulate(trades)
print(f"$2k one-lot: end ${b['end']:,.0f}  max DD {b['max_dd_pct']:.0%}  unaffordable {b['unaffordable']}")
wf = stats.walk_forward(lambda p, a, z: [t for t in trades if a <= t.entry_date <= z], {"fixed": [1]},
                        date(2024, 1, 2), date(2026, 11, 24), holdout_days=120, min_train_trades=5)
print(f"walk-forward: {wf.verdict}  OOS n {wf.oos_stats.trades}  exp {wf.oos_stats.expectancy:+.1%}  t {wf.oos_stats.tstat:.2f}")
