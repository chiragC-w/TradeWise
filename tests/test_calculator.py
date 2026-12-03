import json
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest

from tradewise.calculator import calculate
from tradewise.costs import MarketQuote, Tariff, net_sale


@pytest.fixture
def case():
    return json.loads((Path(__file__).parents[1] / "examples/synthetic-index.json").read_text())


@pytest.fixture
def tariff(case):
    data = dict(case["tariff"])
    for k in ("first_day", "last_day"):
        data[k] = date.fromisoformat(data[k])
    return Tariff(**data)


def test_fee_bases_rounding_and_exercise(tariff):
    day = date(2026, 1, 5)
    buy = tariff.charges("buy", D(10000), "NSE", day)
    assert buy == {
        "brokerage": D(1),
        "exchange": D(10),
        "sebi": D(".1"),
        "stt": 0,
        "stamp": 1,
        "gst": D("2.00"),
    }
    sale = tariff.charges("sell", D(10500), "NSE", day)
    assert sale["stamp"] == 0 and sale["stt"] == 11
    exercise = tariff.charges("cash_exercise", D(2500), "NSE", day)
    assert sum(exercise.values()) == 3
    assert net_sale(100, 105, 100, tariff, "NSE", day, day) == 500 - sum(buy.values()) - sum(
        sale.values()
    )


def test_end_to_end_and_maximum_loss(case):
    out = calculate(case)
    assert out["units"] == 30 and out["lots"] == 3
    assert out["entry_per_unit"] == D("2.65")
    # 79.50 premium + two simulated 1.27 fee bills + .01 stamp.
    assert out["planned_loss"] == D("82.05")
    assert out["market_mid"] == 2.5
    assert len(out["scenarios"]) == 3
    assert out["scenarios"][0]["net_pnl"] < out["scenarios"][2]["net_pnl"]
    assert out["cash_expiry_breakeven"] > 102.65
    case["contract"]["lot_size"] = 100
    assert calculate(case)["lots"] == 0


@pytest.mark.parametrize("key", ["capital", "per_trade", "daily_remaining"])
def test_each_limit_vetoes(case, key):
    case["budget"][key] = 0
    assert calculate(case)["status"] == "NO TRADE"


@pytest.mark.parametrize("cutoff", [None, "2026-01-05T12:00:00+05:30"])
def test_physical_cutoff(case, cutoff):
    case["contract"].update(model="stock_spot", settlement="physical")
    case["dividend_model_verified"] = True
    case["delivery_cutoff"] = cutoff
    assert calculate(case)["status"] == "NO TRADE"


def test_stock_scenarios_and_no_physical_cash_breakeven(case):
    case["contract"].update(model="stock_spot", settlement="physical", right="put")
    case.update(
        dividend_model_verified=True,
        dividend_yield=0.02,
        delivery_cutoff="2026-01-28T12:00:00+05:30",
    )
    out = calculate(case)
    assert out["greeks_per_unit"]["delta"] < 0 and "cash_expiry_breakeven" not in out


def test_bad_inputs(case):
    case["forward_maturity"] = "2026-02-01T12:00:00+05:30"
    with pytest.raises(ValueError, match="maturity"):
        calculate(case)
    case["forward_maturity"] = case["expiry"]
    case["tariff"]["venue"] = "BSE"
    with pytest.raises(ValueError, match="Tariff"):
        calculate(case)
    case["tariff"]["venue"] = "NSE"
    case["tariff"]["last_day"] = "2026-01-04"
    with pytest.raises(ValueError, match="Tariff"):
        calculate(case)


@pytest.mark.parametrize("bid,ask,slip", [(2, 1, 0), (0, 0, 0), (1, 2, -1), ("NaN", 2, 0)])
def test_invalid_quote(bid, ask, slip):
    with pytest.raises(ValueError):
        MarketQuote(bid, ask, slip)


@pytest.mark.parametrize(
    "field,value,message",
    [
        ("contract_id", "OTHER", "disagree"),
        ("venue", "BSE", "disagree"),
        ("available_at", "2026-01-05T10:00:01+05:30", "unavailable"),
        ("observed_at", "2026-01-05T09:59:50+05:30", "Stale"),
        ("source", "", "unsourced"),
    ],
)
def test_point_in_time_quote(case, field, value, message):
    case["observation"][field] = value
    with pytest.raises(ValueError, match=message):
        calculate(case)


def test_breakeven_matches_rounded_cashflows(case, tariff):
    report = calculate(case)
    units = report["units"]
    day = date(2026, 1, 5)
    intrinsic = report["cash_expiry_breakeven"] - D(100)
    paid = report["entry_per_unit"] * units + sum(report["buy_charges"].values())
    for value, recovers_cost in [(intrinsic, True), (intrinsic - D(".01"), False)]:
        tax = sum(tariff.charges("cash_exercise", value * units, "NSE", day).values())
        assert (value * units - tax >= paid) is recovers_cost


def test_bse_snapshot(case):
    case["tariff"]["venue"] = case["contract"]["venue"] = case["observation"]["venue"] = "BSE"
    assert calculate(case)["lots"] == 3


def test_rejects_undefined_iv_without_fallback(case):
    case["underlying"] = 200
    with pytest.raises(ValueError, match="IV bounds"):
        calculate(case)
