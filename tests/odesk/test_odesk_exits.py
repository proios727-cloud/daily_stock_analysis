import json
from datetime import date
from types import SimpleNamespace

import pytest

from src.odesk.exits import ExitParams, evaluate_exit, stop_level

from tests.odesk._paths import FIXTURES

CASES = json.loads((FIXTURES / "behaviours" / "exits.json").read_text())
D = date.fromisoformat


class Q:
    def __init__(self, contract, day, bid, ask):
        self.contract, self.day, self.bid, self.ask = contract, day, bid, ask

    @property
    def mid(self):
        return (self.bid + self.ask) / 2


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_case(case):
    c = SimpleNamespace(symbol="XYZ", expiration=D(case["expiration"]),
                        strike=case["strike"], right=case["right"])
    path = [Q(c, D(p["day"]), p["bid"], p["ask"]) for p in case["path"]]
    exp = case["expected"]

    def run():
        return evaluate_exit(case["entry_price"], path, D(case["expiration"]),
                             ExitParams.from_dict(case["params"]), D(case["entry_date"]),
                             case["underlying_close_at_expiry"])
    if "error" in exp:
        with pytest.raises(ValueError):
            run()
        return
    r = run()
    assert r.day == D(exp["day"])
    assert r.reason == exp["reason"]
    assert abs(r.price - exp["price"]) <= 1e-9
    assert abs(r.peak_mark - exp["peak_mark"]) <= 1e-9


def test_from_dict():
    assert ExitParams.from_dict(None) == ExitParams()
    with pytest.raises(ValueError):
        ExitParams.from_dict({"bogus": 1})


def test_stop_level_tie_order():
    p = ExitParams()
    assert stop_level(10, 10, p) == (6.5, "hard_stop")
