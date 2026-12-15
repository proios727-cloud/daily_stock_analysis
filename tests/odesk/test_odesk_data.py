from datetime import date

from src.odesk.data import (CONTRACT_MULTIPLIER, Contract, Quote, load_bars,
                             load_paths, load_quote_csv)

from tests.odesk._paths import FIXTURES

D = FIXTURES / "data"


def test_multiplier():
    assert CONTRACT_MULTIPLIER == 100


def test_real_quote():
    qs = load_quote_csv(D / "options_c/AAPL/call_20240621_185.000_20240506.csv", "AAPL")
    q = qs[0]
    assert q.day == date(2024, 5, 6) and q.bid == 4.05 and q.ask == 4.15
    assert q.contract == Contract("AAPL", date(2024, 6, 21), 185.0, "call")
    assert [x.day for x in qs] == sorted(x.day for x in qs)


def test_mid_spread():
    c = Contract("X", date(2024, 1, 1), 1.0, "call")
    q = Quote(c, date(2024, 1, 1), 1.0, 1.2)
    assert abs(q.mid - 1.1) < 1e-12
    assert abs(q.spread_pct - 0.2 / 1.1) < 1e-12
    assert Quote(c, date(2024, 1, 1), 0.0, 0.0).spread_pct == float("inf")


def test_filter(tmp_path):
    f = tmp_path / "call_20240621_197.5_20240506.csv"
    f.write_text("date,bid,ask,volume\n"
                 "2024-05-07 00:00:00,1.0,1.2,5\n"
                 "2024-05-06,1.0,1.1,3\n"
                 "2024-05-08,0.0,0.0,0\n"
                 "2024-05-09,2.0,1.5,1\n")
    qs = load_quote_csv(f, "ZZ")
    assert [q.day for q in qs] == [date(2024, 5, 6), date(2024, 5, 7)]
    assert qs[0].volume == 3 and qs[0].contract.strike == 197.5


def test_load_paths_count():
    roots = [D / "options_itm", D / "options_c"]
    expected = 0
    for r in roots:
        for f in r.glob("*/call_*.csv"):
            lines = f.read_text().splitlines()[1:]
            ok = False
            for ln in lines:
                p = ln.split(",")
                if float(p[2]) > 0 and float(p[2]) >= float(p[1]):
                    ok = True
                    break
            expected += ok
    out = load_paths(roots)
    assert sum(len(v) for v in out.values()) == expected
    assert all(isinstance(k[1], date) for k in out)


def test_bars():
    b = load_bars(D / "bars_tv/SPY.csv")
    assert b.iloc[0]["date"] == date(2023, 10, 2)
    assert abs(b.iloc[0]["close"] - 427.31) < 1e-9
    assert all(isinstance(d, date) for d in b["date"])
    assert list(b["date"]) == sorted(b["date"])
    assert b.index[0] == 0
