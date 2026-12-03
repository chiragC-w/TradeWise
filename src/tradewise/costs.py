"""Explicit historical tariffs and single-position paper risk in INR."""

from dataclasses import dataclass, fields
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

D = Decimal


def amount(value, name: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except ArithmeticError as exc:
        raise ValueError(f"{name} must be a decimal number") from exc
    if not number.is_finite() or number < 0:
        raise ValueError(f"{name} must be finite and nonnegative")
    return number


def whole(value: int, name: str) -> int:
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive whole number")
    return value


@dataclass(frozen=True)
class Tariff:
    venue: str
    source: str
    first_day: date
    last_day: date
    brokerage: Decimal
    exchange_rate: Decimal
    sebi_rate: Decimal
    stamp_buy: Decimal
    stt_sell: Decimal
    stt_exercise: Decimal
    gst: Decimal
    stt_quantum: Decimal
    stamp_quantum: Decimal

    def __post_init__(self):
        if (
            self.venue not in {"NSE", "BSE"}
            or not self.source.strip()
            or self.first_day > self.last_day
        ):
            raise ValueError("Invalid tariff venue, provenance or effective dates")
        for f in fields(self)[4:]:
            object.__setattr__(self, f.name, amount(getattr(self, f.name), f.name))
        if any(
            getattr(self, key) >= 1
            for key in (
                "exchange_rate",
                "sebi_rate",
                "stamp_buy",
                "stt_sell",
                "stt_exercise",
                "gst",
            )
        ):
            raise ValueError("Express tax rates as fractions below one")
        if self.stt_quantum <= 0 or self.stamp_quantum <= 0:
            raise ValueError("Supply positive rounding increments")

    def check(self, venue: str, day: date):
        if self.venue != venue or not self.first_day <= day <= self.last_day:
            raise ValueError("Tariff does not cover this venue and date")

    def charges(self, side: str, turnover: Decimal, venue: str, day: date) -> dict[str, Decimal]:
        """One simulated execution. Exercise turnover is cash-settled intrinsic value."""
        self.check(venue, day)
        base = amount(turnover, "turnover")
        if side not in {"buy", "sell", "cash_exercise"}:
            raise ValueError("Unsupported fee event")
        exercise = side == "cash_exercise"
        brokerage = D(0) if exercise else self.brokerage
        exchange = D(0) if exercise else base * self.exchange_rate
        sebi = D(0) if exercise else base * self.sebi_rate
        tax = base * (self.stt_exercise if exercise else self.stt_sell if side == "sell" else 0)
        stamp = base * self.stamp_buy if side == "buy" else D(0)

        def rounded(value, quantum):
            return (value / quantum).to_integral_value(rounding=ROUND_HALF_UP) * quantum

        return {
            "brokerage": brokerage,
            "exchange": rounded(exchange, D(".01")),
            "sebi": rounded(sebi, D(".01")),
            "stt": rounded(tax, self.stt_quantum),
            "stamp": rounded(stamp, self.stamp_quantum),
            "gst": rounded((brokerage + exchange + sebi) * self.gst, D(".01")),
        }


@dataclass(frozen=True)
class MarketQuote:
    bid: Decimal
    ask: Decimal
    slip: Decimal

    def __post_init__(self):
        for f in fields(self):
            object.__setattr__(self, f.name, amount(getattr(self, f.name), f.name))
        if self.ask <= 0 or self.bid > self.ask:
            raise ValueError("Quote must have a positive ask and uncrossed spread")

    @property
    def entry(self):
        return self.ask + self.slip

    @property
    def exit(self):
        return max(D(0), self.bid - self.slip)


def trading_day(timestamp: datetime) -> date:
    from datetime import timedelta, timezone

    if timestamp.utcoffset() is None:
        raise ValueError("Supply a timezone-aware timestamp")
    return timestamp.astimezone(timezone(timedelta(hours=5, minutes=30))).date()


def size_position(
    *,
    quote: MarketQuote,
    venue: str,
    tariff: Tariff,
    lot_size: int,
    capital,
    per_trade,
    daily_remaining,
    physical: bool,
    as_of: datetime,
    planned_exit: datetime,
    expiry: datetime,
    delivery_cutoff: datetime | None,
) -> dict:
    """One new long. Caller supplies free cash and remaining daily risk after open risk."""
    whole(lot_size, "lot_size")
    if type(physical) is not bool:
        raise ValueError("Physical settlement flag must be explicit")
    day = trading_day(as_of)
    exit_day = trading_day(planned_exit)
    trading_day(expiry)
    tariff.check(venue, day)
    tariff.check(venue, exit_day)
    if planned_exit <= as_of or planned_exit >= expiry:
        return {
            "lots": 0,
            "planned_loss": D(0),
            "reason": "Holding window reaches expiry or is invalid",
        }
    if delivery_cutoff is not None:
        trading_day(delivery_cutoff)
    if physical and (
        delivery_cutoff is None or delivery_cutoff > expiry or planned_exit >= delivery_cutoff
    ):
        return {
            "lots": 0,
            "planned_loss": D(0),
            "reason": "Physical settlement cutoff is missing or reached",
        }
    budget = min(
        amount(capital, "free capital"),
        amount(per_trade, "per trade"),
        amount(daily_remaining, "remaining daily risk"),
    )

    def loss(lots):
        turnover = quote.entry * lot_size * lots
        # At or below entry, sale fees are bounded by the same-premium sale fee.
        return (
            turnover
            + sum(tariff.charges("buy", turnover, venue, day).values())
            + sum(tariff.charges("sell", turnover, venue, exit_day).values())
        )

    lo, hi = 0, int(budget // (quote.entry * lot_size))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if loss(mid) <= budget:
            lo = mid
        else:
            hi = mid - 1
    return {
        "lots": lo,
        "planned_loss": loss(lo) if lo else D(0),
        "reason": "Funded paper exit before cutoff" if lo else "One lot exceeds remaining budget",
    }


def net_sale(entry, exit_price, units, tariff: Tariff, venue, entry_day, exit_day):
    whole(units, "units")
    buy = amount(entry, "entry") * units
    sell = amount(exit_price, "exit") * units
    return (
        sell
        - buy
        - sum(tariff.charges("buy", buy, venue, entry_day).values())
        - sum(tariff.charges("sell", sell, venue, exit_day).values())
    )


def expiry_breakeven(right, strike, entry, units, tariff: Tariff, venue, entry_day, expiry_day):
    """Cash index settlement only. Return premium recovery within one paise per unit."""
    if right not in {"call", "put"}:
        raise ValueError("Unknown option right")
    whole(units, "units")
    strike = amount(strike, "strike")
    paid = amount(entry, "entry") * units
    paid += sum(tariff.charges("buy", paid, venue, entry_day).values())
    tariff.check(venue, expiry_day)
    from decimal import ROUND_CEILING

    required = (paid / units).quantize(D(".01"), rounding=ROUND_CEILING)
    for _ in range(1024):
        charges = tariff.charges("cash_exercise", required * units, venue, expiry_day)
        shortfall = paid + sum(charges.values()) - required * units
        if shortfall <= 0:
            break
        required += (shortfall / units).quantize(D(".01"), rounding=ROUND_CEILING)
    else:
        raise ValueError("Settlement breakeven did not converge")
    return (
        strike + required if right == "call" else strike - required if strike >= required else None
    )
