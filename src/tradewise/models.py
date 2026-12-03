"""European options. Prices are rupees per unit, time is ACT/365F."""

from dataclasses import dataclass, replace
from math import erfc, exp, expm1, isfinite, log, pi, sqrt


def cdf(x: float) -> float:
    return erfc(-x / sqrt(2)) / 2


def finite(value: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return value


@dataclass(frozen=True)
class EuropeanOption:
    asset: str
    right: str
    underlying: float
    strike: float
    years: float
    rate: float
    dividend_yield: float

    def __post_init__(self):
        if self.asset not in {"index_forward", "stock_spot"} or self.right not in {"call", "put"}:
            raise ValueError("Unsupported model or option right")
        for name in ("underlying", "strike", "years", "rate", "dividend_yield"):
            finite(getattr(self, name), name)
        if min(self.underlying, self.strike) <= 0 or self.years < 0:
            raise ValueError("Prices must be positive and time nonnegative")
        if self.asset == "index_forward" and self.dividend_yield != 0:
            raise ValueError("The observed forward already includes carry")

    @property
    def forward(self) -> float:
        if self.asset == "index_forward":
            return self.underlying
        return self.underlying * exp((self.rate - self.dividend_yield) * self.years)

    @property
    def sign(self) -> int:
        return 1 if self.right == "call" else -1

    def bounds(self) -> tuple[float, float]:
        discount = exp(-self.rate * self.years)
        upper = self.forward if self.right == "call" else self.strike
        return discount * max(self.sign * (self.forward - self.strike), 0), discount * upper

    def _d(self, vol: float) -> tuple[float, float]:
        deviation = vol * sqrt(self.years)
        d1 = log(self.forward / self.strike) / deviation + deviation / 2
        return d1, d1 - deviation

    def price(self, vol: float) -> float:
        if finite(vol, "IV") < 0:
            raise ValueError("IV must be nonnegative")
        if not self.years or not vol:
            return self.bounds()[0]
        d1, d2 = self._d(vol)
        z = self.sign
        return (
            exp(-self.rate * self.years)
            * z
            * (self.forward * cdf(z * d1) - self.strike * cdf(z * d2))
        )

    def implied_vol(self, premium: float) -> float:
        lower, upper = self.bounds()
        if not self.years or not lower < finite(premium, "premium") < upper:
            raise ValueError("Premium must be strictly inside identifiable IV bounds before expiry")
        low, high = 0.0, 1.0
        while self.price(high) < premium and high < 128:
            high *= 2
        if self.price(high) < premium:
            raise ValueError("IV could not be bracketed")
        for _ in range(100):
            mid = (low + high) / 2
            if self.price(mid) < premium:
                low = mid
            else:
                high = mid
        result = (low + high) / 2
        if abs(self.price(result) - premium) > 1e-10 * max(1, premium):
            raise ValueError("IV residual exceeds tolerance")
        return result

    def greeks(self, vol: float) -> dict[str, float]:
        if finite(vol, "IV") <= 0 or not self.years:
            raise ValueError("Greeks require positive time and IV")
        d1, _ = self._d(vol)
        discount = exp(-self.rate * self.years)
        root_t = sqrt(self.years)
        density = exp(-d1 * d1 / 2) / sqrt(2 * pi)
        delta = discount * self.forward / self.underlying * self.sign * cdf(self.sign * d1)
        gamma = discount * self.forward * density / (self.underlying**2 * vol * root_t)
        price = self.price(vol)
        theta = self.rate * price - discount * self.forward * density * vol / (2 * root_t)
        rho = -self.years * price
        if self.asset == "stock_spot":
            theta -= (self.rate - self.dividend_yield) * self.underlying * delta
            rho += self.years * self.underlying * delta
        return {
            "delta": delta,
            "gamma": gamma,
            "vega_per_vol_point": discount * self.forward * density * root_t / 100,
            "theta_per_day": theta / 365,
            "rho_per_rate_point": rho / 100,
        }

    def expected_move(self, vol: float, days: float) -> float:
        """One standard deviation of the model price driver, with carry held fixed."""
        if finite(days, "days") < 0 or days > self.years * 365 or finite(vol, "IV") < 0:
            raise ValueError("Expected-move horizon or IV out of range")
        return self.underlying * sqrt(expm1(vol * vol * days / 365))

    def scenario(self, underlying: float, vol: float, elapsed_days: float) -> float:
        if finite(elapsed_days, "elapsed_days") < 0 or elapsed_days > self.years * 365:
            raise ValueError("Scenario time must fall within the contract life")
        return replace(
            self, underlying=underlying, years=max(0, self.years - elapsed_days / 365)
        ).price(vol)
