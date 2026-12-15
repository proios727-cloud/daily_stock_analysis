"""python -m src.odesk <data_dir>: run frozen Desk C on saved EOD data, then a purged walk-forward
where each training window picks the exit settings from engine.EXIT_GRID (paper research only)."""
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
WF = dict(train_days=365, test_days=90, holdout_days=120, min_train_trades=5,
          purge=True, embargo_days=engine.FROZEN_EXITS.max_hold_days)
start, end = date(2024, 1, 2), date(2026, 11, 24)
wf = stats.walk_forward(lambda p, a, z: [t for t in trades if a <= t.entry_date <= z], {"fixed": [1]},
                        start, end, **WF)
print(f"walk-forward (frozen exits): {wf.verdict}  OOS n {wf.oos_stats.trades}  exp {wf.oos_stats.expectancy:+.1%}  t {wf.oos_stats.tstat:.2f}")
wf = stats.walk_forward(engine.desk_c_runner(data_dir), engine.EXIT_GRID, start, end, **WF)
print(f"walk-forward (exit grid, training picks): {wf.verdict}  OOS n {wf.oos_stats.trades}  "
      f"exp {wf.oos_stats.expectancy:+.1%}  t {wf.oos_stats.tstat:.2f}  final {wf.final_params}")
for f in wf.folds:
    print(f"  train {f.train_start}..{f.train_end} -> {f.params}  test {f.test_start}..{f.test_end}  "
          f"n {f.test_stats.trades}  exp {f.test_stats.expectancy:+.1%}")
if wf.holdout_stats:
    print(f"  holdout n {wf.holdout_stats.trades}  exp {wf.holdout_stats.expectancy:+.1%}")
for r in wf.reasons:
    print(f"  - {r}")
