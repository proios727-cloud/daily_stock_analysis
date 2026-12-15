import json
from datetime import date

import numpy as np
import pandas as pd

from src.odesk.signals import bull_trend, build_all30, expiry, plan_from_bars, plan_from_sig

from tests.odesk._paths import FIXTURES

ROOT = FIXTURES
DATA = ROOT / "data"


def _bars(t):
    df = pd.read_csv(DATA / "bars_tv" / f"{t}.csv")
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df


def _assert_frames(a, b):
    assert list(a.columns) == list(b.columns)
    assert len(a) == len(b)
    for c in a.columns:
        if a[c].dtype.kind == "f":
            np.testing.assert_allclose(a[c].to_numpy(), b[c].to_numpy(), atol=1e-9, rtol=0)
        else:
            assert a[c].astype(str).tolist() == b[c].astype(str).tolist(), c


def test_expiry_cases():
    cases = json.load(open(ROOT / "behaviours" / "signals.json"))["expiry_cases"]
    assert cases
    for c in cases:
        assert expiry(date.fromisoformat(c["entry"])) == date.fromisoformat(c["expiry"]), c


def test_bull_trend_basic():
    d = [date(2024, 1, 1) + pd.Timedelta(days=i) for i in range(40)]
    bars = pd.DataFrame({"date": d, "close": np.arange(40, dtype=float)})
    sig = bull_trend(bars)
    assert len(sig) == 1 and sig[0][1] == "call"


def test_plan_orig10_regen():
    saved = pd.read_csv(DATA / "plan_c_orig10.csv")
    assert len(saved) == 134
    parts = []
    for t in saved["ticker"].unique():
        parts.append(pd.DataFrame(plan_from_bars(t, _bars(t)), columns=list(saved.columns)))
    got = pd.concat(parts, ignore_index=True)
    exp = saved.sort_values("ticker", kind="stable").reset_index(drop=True)
    _assert_frames(got, exp)


def test_plan_from_sig_count_assert():
    try:
        plan_from_sig("X", "2\n20240124 174.14 330201\n")
    except AssertionError:
        return
    raise AssertionError("expected assertion")


def test_build_all30():
    orig = pd.read_csv(DATA / "plan_c_orig10.csv").drop(columns=["signal_date"])
    got = build_all30(orig, DATA / "sig")
    exp = pd.read_csv(DATA / "plan_c_all30.csv")
    assert len(exp) == 425 and exp["ticker"].nunique() == 30
    _assert_frames(got, exp)


def test_plan_from_sig_drops_entries_outside_window():
    from src.odesk.signals import plan_from_sig
    text = "2\n20260302 100.0 250005\n20261201 100.0 250005\n"
    rows = plan_from_sig("XYZ", text, end=date(2026, 11, 24))
    assert [r["entry_date"] for r in rows] == ["2026-03-02"]
