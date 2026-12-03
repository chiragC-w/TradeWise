"""Stateless offline calculation entry point for the desktop backend and research CLI."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from math import isclose

from .costs import (
    MarketQuote,
    Tariff,
    amount,
    expiry_breakeven,
    net_sale,
    size_position,
    trading_day,
)
from .models import EuropeanOption

RULE_VERSION = "paper-calculator/1"


def calculate(spec: dict) -> dict:
    contract = spec["contract"]
    as_of, exit_at, expiry = (
        datetime.fromisoformat(spec[k]) for k in ("as_of", "planned_exit", "expiry")
    )
    for t in (as_of, exit_at, expiry):
        trading_day(t)
    if expiry <= as_of:
        raise ValueError("Contract is expired")
    if contract["exercise"] != "European":
        raise ValueError("Only verified European exercise is supported")
    if contract["settlement"] not in {"cash", "physical"} or not contract["source"].strip():
        raise ValueError("Supply settlement terms and contract provenance")
    if not contract["symbol"].strip() or not contract["id"].strip():
        raise ValueError("Supply a symbol and a unique contract identifier")
    if (
        not date.fromisoformat(contract["valid_from"])
        <= trading_day(as_of)
        <= date.fromisoformat(contract["valid_through"])
    ):
        raise ValueError("Contract snapshot does not cover the observation")
    observation = spec["observation"]
    if observation["contract_id"] != contract["id"] or observation["venue"] != contract["venue"]:
        raise ValueError("Quote and selected contract disagree")
    observed, available = (
        datetime.fromisoformat(observation[k]) for k in ("observed_at", "available_at")
    )
    for timestamp in (observed, available):
        trading_day(timestamp)
    if not observed <= available <= as_of:
        raise ValueError("Observation unavailable at decision time")
    age = (as_of - observed).total_seconds()
    if age > amount(spec["max_age_seconds"], "maximum age") or not observation["source"].strip():
        raise ValueError("Stale or unsourced observation")
    physical = contract["settlement"] == "physical"
    model = contract["model"]
    if model == "index_forward" and datetime.fromisoformat(spec["forward_maturity"]) != expiry:
        raise ValueError("Supply a maturity-matched index forward")
    if model == "stock_spot" and spec.get("dividend_model_verified") is not True:
        raise ValueError("Dividend assumptions and corporate actions must be verified")
    years = (expiry - as_of).total_seconds() / (365 * 86400)
    option = EuropeanOption(
        model,
        contract["right"],
        spec["underlying"],
        contract["strike"],
        years,
        spec["rate"],
        spec["dividend_yield"],
    )
    quote = MarketQuote(**spec["quote"])
    tariff_data = dict(spec["tariff"])
    for key in ("first_day", "last_day"):
        tariff_data[key] = date.fromisoformat(tariff_data[key])
    tariff = Tariff(**tariff_data)
    venue = contract["venue"]
    today = trading_day(as_of)
    cutoff = spec.get("delivery_cutoff")
    size = size_position(
        quote=quote,
        venue=venue,
        tariff=tariff,
        lot_size=contract["lot_size"],
        physical=physical,
        as_of=as_of,
        planned_exit=exit_at,
        expiry=expiry,
        delivery_cutoff=datetime.fromisoformat(cutoff) if cutoff else None,
        **spec["budget"],
    )
    if not size["lots"]:
        return {"rule": RULE_VERSION, "contract": contract["id"], "status": "NO TRADE", **size}
    premium = float((quote.bid + quote.ask) / 2)
    iv = option.implied_vol(premium)
    units = size["lots"] * contract["lot_size"]
    holding_days = (exit_at - as_of).total_seconds() / 86400
    out = {
        "rule": RULE_VERSION,
        "contract": contract["id"],
        "as_of": as_of.isoformat(),
        "status": "CALCULATION ONLY",
        **size,
        "units": units,
        "entry_per_unit": quote.entry,
        "mid_iv_fraction": iv,
        "market_mid": premium,
        "observation_source": observation["source"],
        "age_seconds": age,
        "greeks_per_unit": option.greeks(iv),
        "one_sigma_price_move": option.expected_move(iv, holding_days),
        "buy_charges": tariff.charges("buy", quote.entry * units, venue, today),
        "scenarios": [],
    }
    if not physical:
        out["cash_expiry_breakeven"] = expiry_breakeven(
            contract["right"],
            contract["strike"],
            quote.entry,
            units,
            tariff,
            venue,
            today,
            trading_day(expiry),
        )
    for row in spec["scenarios"]:
        days = row["elapsed_days"]
        if days < 0 or (days > holding_days and not isclose(days, holding_days, abs_tol=1e-12)):
            raise ValueError("Scenario exceeds planned holding period")
        mark = option.scenario(row["underlying"], row["iv"], days)
        half_spread = amount(row["exit_half_spread"], "exit half spread")
        estimated_bid = max(Decimal(0), Decimal(str(mark)) - half_spread)
        executable = max(Decimal(0), estimated_bid - quote.slip)
        scenario_day = trading_day(as_of + timedelta(days=days))
        out["scenarios"].append(
            {
                **row,
                "model_mid": mark,
                "estimated_exit": executable,
                "net_pnl": net_sale(
                    quote.entry, executable, units, tariff, venue, today, scenario_day
                ),
            }
        )
    return out
