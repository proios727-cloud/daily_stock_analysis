import json

import pandas as pd
import pytest

from src.odesk.engine import apply_exclusions, run_desk_c

from tests.odesk._paths import FIXTURES

ROOT = FIXTURES
B = json.load(open(ROOT / "behaviours/engine.json"))


@pytest.fixture(scope="module")
def result():
    return run_desk_c(ROOT / "data")


def test_exclusions():
    plan = pd.read_csv(ROOT / "data/plan_c_all30.csv", dtype=str)
    assert len(apply_exclusions(plan)) == B["plan_rows_after_exclusions"]


def test_missing_and_skips(result):
    trades, missing, log = result
    assert missing == [tuple(m) for m in B["missing"]]
    assert [list(x) for x in log] == B["skips"]


def test_trades(result):
    trades = result[0]
    exp = B["trades_full"]
    assert len(trades) == B["trades"] == len(exp)
    for t, x in zip(trades, exp):
        assert (t.symbol, t.entry_date.isoformat(), t.contract.strike, t.contract.expiration.isoformat()) == (x["ticker"], x["entry"], x["strike"], x["exp"])
        assert t.signal == "deskC"
        assert t.exit_date.isoformat() == x["exit"] and t.exit_reason == x["reason"] and t.days_held == x["days"]
        for a, b in [(t.entry_price, x["entry_px"]), (t.exit_price, x["exit_px"]), (t.peak_mark, x["peak_mark"]), (t.return_pct, x["ret"]), (t.pnl_usd, x["pnl"])]:
            assert abs(a - b) <= 1e-9
