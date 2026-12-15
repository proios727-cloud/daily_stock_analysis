"""Data loading: option quotes and underlying bars."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

CONTRACT_MULTIPLIER = 100


@dataclass(frozen=True)
class Contract:
    symbol: str
    expiration: date
    strike: float
    right: str  # "call" | "put"


@dataclass(frozen=True)
class Quote:
    contract: Contract
    day: date
    bid: float
    ask: float
    volume: int | None = None

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2

    @property
    def spread_pct(self) -> float:
        m = self.mid
        return (self.ask - self.bid) / m if m > 0 else float("inf")


def _ymd(s: str) -> date:
    return date(int(s[0:4]), int(s[4:6]), int(s[6:8]))


def load_quote_csv(path, ticker) -> list[Quote]:
    path = Path(path)
    parts = path.stem.split("_")
    contract = Contract(ticker, _ymd(parts[1]), float(parts[2]), parts[0])
    out: list[Quote] = []
    with open(path, newline="") as fh:
        for row in csv.DictReader(fh):
            bid = float(row["bid"])
            ask = float(row["ask"])
            if not (ask > 0 and ask >= bid):
                continue
            vol = row.get("volume")
            volume = int(float(vol)) if vol not in (None, "") else None
            out.append(Quote(contract, date.fromisoformat(row["date"][:10]), bid, ask, volume))
    out.sort(key=lambda q: q.day)
    return out


def load_paths(roots, pattern: str = "call_*.csv") -> dict[tuple[str, date], list[list[Quote]]]:
    out: dict[tuple[str, date], list[list[Quote]]] = {}
    for root in roots:
        root = Path(root)
        for sub in sorted(p for p in root.iterdir() if p.is_dir()):
            for f in sorted(sub.glob(pattern), key=lambda p: p.name):
                quotes = load_quote_csv(f, sub.name)
                if not quotes:
                    continue
                out.setdefault((sub.name, quotes[0].day), []).append(quotes)
    return out


def load_bars(path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df.sort_values("date").reset_index(drop=True)
