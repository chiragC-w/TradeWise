"""One selected price chart, with time-aligned, per-contract top-of-book observations."""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import sin

from .costs import MarketQuote, amount, trading_day, whole
from .models import EuropeanOption, finite


@dataclass
class Archive:
    spec: dict
    bars: list
    minutes: int
    synthetic: bool
    source: str
    digest: str

    @classmethod
    def read(cls, raw):
        if raw["format"] != "tradewise-chart-v1":
            raise ValueError("Choose a TradeWise chart archive in JSON format")
        spec = raw["snapshot"]
        contract = spec["contract"]
        if not all(
            isinstance(contract[k], str) and contract[k].strip() for k in ("id", "symbol", "source")
        ):
            raise ValueError("Supply contract identity and its source")
        if contract["venue"] not in {"NSE", "BSE"} or contract["right"] not in {"call", "put"}:
            raise ValueError("Choose an NSE/BSE call or put")
        if contract["settlement"] not in {"cash", "physical"} or contract["exercise"] != "European":
            raise ValueError("Unsupported settlement or exercise style")
        whole(contract["lot_size"], "lot size")
        for field in ("capital", "per_trade", "daily_remaining"):
            amount(spec["budget"][field], field)
        for field in ("max_trades", "loss_streak", "cooldown_bars"):
            whole(spec["limits"][field], field)
        amount(spec["limits"]["max_spread"], "maximum spread")
        amount(spec["max_age_seconds"], "maximum age")
        trading_day(datetime.fromisoformat(spec["expiry"]))
        finite(contract["strike"], "strike")
        finite(spec["rate"], "rate")
        finite(spec["dividend_yield"], "dividend yield")
        basis = spec["chart_basis"]
        if (contract["model"], basis) not in {
            ("index_forward", "spot"),
            ("index_forward", "forward"),
            ("stock_spot", "spot"),
        }:
            raise ValueError("Identify whether the selected underlying chart shows spot or forward")
        if not spec["volume_source"].strip():
            raise ValueError("Identify the traded series supplying candle volume")
        minutes = whole(raw["minutes"], "bar minutes")
        source = raw["source"]
        if not isinstance(source, str) or not source.strip() or type(raw["synthetic"]) is not bool:
            raise ValueError("Identify the archive source and synthetic status")
        bars = []
        if not isinstance(raw["bars"], list) or not 1 <= len(raw["bars"]) <= 5000:
            raise ValueError("Supply 1–5000 completed bars for one graph")
        for i, item in enumerate(raw["bars"]):
            b = dict(item)
            t = datetime.fromisoformat(b["time"])
            trading_day(t)
            if i and (
                t <= bars[-1]["dt"]
                or (
                    trading_day(t) == trading_day(bars[-1]["dt"])
                    and (t - bars[-1]["dt"]).total_seconds() != minutes * 60
                )
            ):
                raise ValueError(
                    f"Bar {i + 1}: gap or interval mismatch. Import a contiguous session range."
                )
            if b["contract_id"] != contract["id"] or b["venue"] != contract["venue"]:
                raise ValueError(f"Bar {i + 1}: quote belongs to another contract or exchange")
            for k in ("open", "high", "low", "close", "volume"):
                finite(b[k], k)
            if (
                not 0
                < b["low"]
                <= min(b["open"], b["close"])
                <= max(b["open"], b["close"])
                <= b["high"]
                or b["volume"] < 0
            ):
                raise ValueError(f"Bar {i + 1}: invalid OHLC or volume")
            if any(type(b[k]) is not int or b[k] < 0 for k in ("bid_units", "ask_units")):
                raise ValueError(f"Bar {i + 1}: invalid quoted depth")
            for k in ("event_clear", "trading"):
                if type(b[k]) is not bool:
                    raise ValueError(f"Bar {i + 1}: supply an explicit {k} flag")
            b["dt"] = t
            session_end = datetime.fromisoformat(b["session_end"])
            if trading_day(session_end) != trading_day(t) or t > session_end:
                raise ValueError(f"Bar {i + 1}: candle outside verified session")
            for k in ("available_at", "quote_at"):
                trading_day(datetime.fromisoformat(b[k]))
            if datetime.fromisoformat(b["available_at"]) < t:
                raise ValueError(
                    f"Bar {i + 1}: closing candle cannot be published before its close"
                )
            if (
                contract["model"] == "index_forward"
                and basis == "spot"
                and finite(b["forward"], "synchronized maturity-matched forward") <= 0
            ):
                raise ValueError("Missing positive matched forward for index spot chart")
            if type(b["option_volume"]) is not int or b["option_volume"] < 0:
                raise ValueError("Supply option traded volume in underlying units")
            MarketQuote(b["bid"], b["ask"], spec["quote"]["slip"])
            bars.append(b)
        terms_available = datetime.fromisoformat(spec["terms_available_at"])
        trading_day(terms_available)
        if terms_available > bars[0]["dt"]:
            raise ValueError(
                "Contract, rate, dividend and tariff snapshot must be known at range start"
            )
        digest = hashlib.sha256(
            json.dumps(raw, sort_keys=True, allow_nan=False).encode()
        ).hexdigest()
        return cls(spec, bars, minutes, raw["synthetic"], source, digest)

    def header(self):
        contract = self.spec["contract"]
        return {
            "id": self.digest,
            "source": self.source,
            "synthetic": self.synthetic,
            "minutes": self.minutes,
            "contract": contract,
            "expiry": self.spec["expiry"],
            "times": [b["time"] for b in self.bars],
            "budget": self.spec["budget"],
            "max_age_seconds": self.spec["max_age_seconds"],
            "limits": self.spec["limits"],
            "tariff_source": self.spec["tariff"]["source"],
            "slippage": self.spec["quote"]["slip"],
            "basis": self.spec["chart_basis"],
            "volume_source": self.spec["volume_source"],
        }

    def quote_ok(self, i):
        b = self.bars[i]
        quote_at = datetime.fromisoformat(b["quote_at"])
        available = datetime.fromisoformat(b["available_at"])
        return (
            quote_at <= available <= b["dt"]
            and (b["dt"] - quote_at).total_seconds()
            <= amount(self.spec["max_age_seconds"], "max age")
            and b["trading"]
            and b["volume"] > 0
            and b["option_volume"] >= self.spec["contract"]["lot_size"]
            and amount(b["bid"], "bid") > 0
        )

    def candle_known(self, i):
        return datetime.fromisoformat(self.bars[i]["available_at"]) <= self.bars[i]["dt"]


def example_archive(template):
    """A deterministic, intentionally artificial path, never loaded as a market feed."""
    spec = json.loads(json.dumps(template))
    spec["chart_basis"] = "forward"
    spec["terms_available_at"] = spec["as_of"]
    spec["volume_source"] = "Synthetic forward volume"
    spec["budget"] = {"capital": 10000, "per_trade": 700, "daily_remaining": 1500}
    spec["limits"] = {"max_trades": 8, "loss_streak": 2, "cooldown_bars": 4, "max_spread": 0.16}
    spec["quote"]["slip"] = 0.01
    start = datetime.fromisoformat(spec["as_of"])
    expiry = datetime.fromisoformat(spec["expiry"])
    bars = []
    previous = 100
    for i in range(80):
        t = start + timedelta(minutes=i * 3)
        close = round(100 + 1.8 * sin(i / 6) + 0.035 * i + 0.13 * sin(i * 1.8), 2)
        opt = EuropeanOption(
            "index_forward", "call", close, 100, (expiry - t).total_seconds() / 31536000, 0.04, 0
        )
        fair = opt.price(0.24)
        bars.append(
            {
                "time": t.isoformat(),
                "available_at": t.isoformat(),
                "quote_at": t.isoformat(),
                "open": previous,
                "high": round(max(close, previous) + 0.07, 2),
                "low": round(min(close, previous) - 0.06, 2),
                "close": close,
                "volume": 800 + i % 17 * 12,
                "bid": round(fair - 0.025, 2),
                "ask": round(fair + 0.025, 2),
                "bid_units": 500,
                "session_end": (start + timedelta(minutes=79 * 3)).isoformat(),
                "option_volume": 1200,
                "ask_units": 500,
                "event_clear": True,
                "trading": True,
                "contract_id": spec["contract"]["id"],
                "venue": "NSE",
            }
        )
        previous = close
    return {
        "format": "tradewise-chart-v1",
        "synthetic": True,
        "source": "Generated teaching example",
        "minutes": 3,
        "snapshot": spec,
        "bars": bars,
    }
