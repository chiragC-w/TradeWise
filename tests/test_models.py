from dataclasses import replace
from math import exp, sqrt

import pytest
import QuantLib as ql
from hypothesis import given
from hypothesis import strategies as st

from tradewise.models import EuropeanOption


@pytest.mark.parametrize("asset", ["index_forward", "stock_spot"])
@pytest.mark.parametrize("right", ["call", "put"])
@pytest.mark.parametrize("strike", [85, 100, 115])
def test_quantlib_and_finite_differences(asset, right, strike):
    option = EuropeanOption(
        asset, right, 100, strike, 0.25, 0.06, 0.012 if asset == "stock_spot" else 0
    )
    vol = 0.24
    payoff = ql.PlainVanillaPayoff(ql.Option.Call if right == "call" else ql.Option.Put, strike)
    ref = ql.BlackCalculator(payoff, option.forward, vol * sqrt(option.years), exp(-0.06 * 0.25))
    assert option.price(vol) == pytest.approx(ref.value(), abs=1e-10)
    assert option.implied_vol(ref.value()) == pytest.approx(vol, abs=1e-9)
    g = option.greeks(vol)
    up = replace(option, underlying=100.01).price(vol)
    down = replace(option, underlying=99.99).price(vol)
    assert g["delta"] == pytest.approx((up - down) / 0.02, abs=1e-6)
    assert g["gamma"] == pytest.approx((up + down - 2 * ref.value()) / 0.01**2, abs=1e-6)
    assert g["vega_per_vol_point"] == pytest.approx(
        (option.price(vol + 0.0001) - option.price(vol - 0.0001)) * 50, abs=1e-6
    )
    later = replace(option, years=option.years - 0.00001).price(vol)
    earlier = replace(option, years=option.years + 0.00001).price(vol)
    assert g["theta_per_day"] == pytest.approx((later - earlier) / 0.00002 / 365, abs=1e-8)
    higher = replace(option, rate=option.rate + 0.00001).price(vol)
    lower = replace(option, rate=option.rate - 0.00001).price(vol)
    assert g["rho_per_rate_point"] == pytest.approx((higher - lower) / 0.00002 / 100, abs=1e-8)


@given(st.floats(70, 140), st.floats(0.04, 1.5))
def test_bounds_parity_and_vol_monotonicity(spot, vol):
    call = EuropeanOption("stock_spot", "call", spot, 100, 0.5, 0.05, 0.02)
    put = replace(call, right="put")
    assert call.price(vol) - put.price(vol) == pytest.approx(
        spot * exp(-0.01) - 100 * exp(-0.025), abs=1e-10
    )
    for option in (call, put):
        lo, hi = option.bounds()
        assert lo - 1e-12 <= option.price(vol) <= hi + 1e-12
        assert option.price(vol + 0.01) >= option.price(vol) - 1e-12


def test_expiry_and_impossible_prices():
    option = EuropeanOption("index_forward", "put", 98, 100, 0.1, 0.05, 0)
    assert replace(option, years=0).price(0.2) == 2
    for premium in [0, 110, float("nan"), -1]:
        with pytest.raises(ValueError):
            option.implied_vol(premium)
    with pytest.raises(ValueError):
        replace(option, years=0).implied_vol(2)
    with pytest.raises(ValueError):
        replace(option, dividend_yield=0.05)
