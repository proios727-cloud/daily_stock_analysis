"""Shared helpers for the options-desk scripts (standard library only)."""
import json
import math
import re
from datetime import date, datetime

OPRA_RE = re.compile(r"^(?:OPRA:)?([A-Z.]+?)(\d{6})([CP])(\d+(?:\.\d+)?)$")


def parse_opra(sym):
    """'OPRA:TSLA270115C410.0' -> {'root':'TSLA','expiry':date(2027,1,15),'right':'C','strike':410.0}."""
    m = OPRA_RE.match(sym)
    if not m:
        raise ValueError(f"not an OPRA symbol: {sym}")
    root, ymd, right, strike = m.groups()
    exp = date(2000 + int(ymd[:2]), int(ymd[2:4]), int(ymd[4:6]))
    return {"root": root, "expiry": exp, "right": right, "strike": float(strike)}


def opra_symbol(root, expiry, right, strike):
    """Build the TradingView OPRA symbol. expiry: date or 'YYYY-MM-DD'."""
    if isinstance(expiry, str):
        expiry = datetime.strptime(expiry, "%Y-%m-%d").date()
    s = f"{float(strike):.1f}" if float(strike) == int(float(strike)) else f"{float(strike):g}"
    return f"OPRA:{root}{expiry:%y%m%d}{right}{s}"


def load_quotes(path):
    """Load a saved mcp-tv-get-symbol-data-batch response (or a merge of several). Returns {symbol: record}."""
    with open(path) as f:
        raw = json.load(f)
    data = raw.get("data", raw) if isinstance(raw, dict) else {}
    return data


def spot_for(quotes, root):
    """Find the underlying's last price in the batch: any non-OPRA key ending in ':ROOT'."""
    for k, v in quotes.items():
        if not k.startswith("OPRA:") and k.split(":")[-1] == root and v.get("close") is not None:
            return float(v["close"])
    return None


def parse_asof(s):
    if s is None:
        return date.today()
    return datetime.fromisoformat(s).date() if "T" in s else datetime.strptime(s, "%Y-%m-%d").date()


def dte(expiry, asof):
    return (expiry - asof).days


def norm_cdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def prob_beyond(spot, level, iv, days, call):
    """Risk-neutral P(S_T > level) for calls, P(S_T < level) for puts (lognormal, r=0). Not a forecast."""
    if not (spot and level and iv and days and days > 0):
        return None
    t = days / 365.0
    d2 = (math.log(spot / level) - 0.5 * iv * iv * t) / (iv * math.sqrt(t))
    return norm_cdf(d2) if call else norm_cdf(-d2)


def one_sd(spot, iv, days):
    return spot * iv * math.sqrt(days / 365.0)


def mid(b, a):
    return (b + a) / 2.0


def spread_pct(b, a):
    m = mid(b, a)
    return (a - b) / m * 100.0 if m > 0 else None
