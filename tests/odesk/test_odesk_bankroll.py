import json
from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest

from src.odesk.bankroll import simulate, sizing_table

from tests.odesk._paths import FIXTURES

B = FIXTURES / "behaviours"
EXP = json.load(open(B / "bankroll.json"))
TR = [
    SimpleNamespace(
        symbol=t["ticker"],
        entry_date=date.fromisoformat(t["entry"]),
        exit_date=date.fromisoformat(t["exit"]),
        entry_price=t["entry_px"],
        exit_price=t["exit_px"],
        return_pct=t["ret"],
    )
    for t in json.load(open(B / "engine.json"))["trades_full"]
]


def _check(res, exp):
    assert set(res) == set(exp)
    for k, v in exp.items():
        if k == "unaffordable_list":
            assert [list(x) for x in res[k]] == v
        elif isinstance(v, float):
            assert res[k] == pytest.approx(v, abs=1e-6)
        else:
            assert res[k] == v


@pytest.mark.parametrize("key", ["all", "2024", "2025", "2026"])
def test_simulate(key):
    ts = TR if key == "all" else [t for t in TR if t.entry_date.year == int(key)]
    _check(simulate(ts), EXP[key])


def test_simulate_500():
    _check(simulate(TR, bankroll=500.0), EXP["bankroll_500"])


def test_sizing_table():
    # Rows B (max 3 open) and G (compound 10%) show lower max DD than the original
    # (87% vs 97%, 91% vs 94%): the original counted
    # positions still open at the end of the run as zero equity (fixed 2026-12-15).
    df = pd.read_csv(B / "trades_c_all30.csv", parse_dates=["entry", "exit"])
    got = sizing_table(df)
    exp = pd.read_csv(B / "sizing_c.csv", dtype=str)
    assert list(got.columns) == list(exp.columns)
    assert got.astype(str).values.tolist() == exp.values.tolist()


def test_simulate_end_of_run_no_false_drawdown():
    from datetime import date
    from types import SimpleNamespace as NS
    flat = [NS(symbol=s, entry_date=date(2025, 1, 2), exit_date=date(2025, 1, 10 + i),
               entry_price=5.0, exit_price=5.0) for i, s in enumerate("AB")]
    assert simulate(flat)["max_dd_pct"] < 0.01
