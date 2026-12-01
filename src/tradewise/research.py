"""Single-contract, fixed-rule walk-forward paper research on completed bars."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal as D
from math import sqrt
from statistics import fmean
from types import SimpleNamespace

import numpy as np
from purged_kfold_validation.domain import InformationInterval
from purged_kfold_validation.leakage import overlapping_candidate_positions

from .archive import Archive
from .calculator import calculate
from .costs import MarketQuote, Tariff, amount, net_sale, trading_day, whole

WARMUP, FOLD, HORIZON = 24, 8, 2
RULE = "trend-projection/1"


def purged_rows(starts, ends, candidates, blocks, embargo):
    """Inclusive bar ordinals on the validated contiguous chart axis."""
    intervals = tuple(
        InformationInterval(np.datetime64(int(a), "s"), np.datetime64(int(b), "s"))
        for a, b in zip(starts, ends, strict=True)
    )
    tests = tuple(i for block in blocks for i in block)
    removed = overlapping_candidate_positions(
        SimpleNamespace(information_intervals=intervals),
        candidate_positions=tuple(candidates),
        protected_positions=tests,
    )
    for block in blocks:
        last = max(ends[i] for i in block)
        removed.update(i for i in candidates if last < starts[i] <= last + embargo)
    return [i for i in candidates if i not in removed]


def fit(data, anchor):
    # The following eight decisions share a frozen coefficient. Only closed labels enter.
    indices = list(range(anchor + 1))
    rows = purged_rows(
        [max(0, i - 6) for i in indices],
        [i + HORIZON for i in indices],
        range(6, anchor),
        [[anchor]],
        2,
    )
    bars = data.bars
    xs, ys = [], []
    for i in rows:
        if trading_day(bars[i - 6]["dt"]) != trading_day(bars[i + HORIZON]["dt"]) or not all(
            data.candle_known(j) for j in range(i - 6, i + HORIZON + 1)
        ):
            continue
        xs.append(bars[i]["close"] / bars[i - 3]["close"] - 1)
        ys.append(bars[i + HORIZON]["close"] / bars[i]["close"] - 1)
    denom = sum(x * x for x in xs)
    return (
        sum(x * y for x, y in zip(xs, ys)) / denom if denom > 1e-14 and len(xs) >= 5 else None,
        len(xs),
    )


def tariff_of(spec):
    fees = dict(spec["tariff"])
    for k in ("first_day", "last_day"):
        fees[k] = date.fromisoformat(fees[k])
    return Tariff(**fees)


def paper_fill(b, slip, factor):
    quote = MarketQuote(b["bid"], b["ask"], slip)
    # Charge incremental spread as adverse slippage relative to the observed side.
    return MarketQuote(
        quote.bid, quote.ask, quote.slip * factor + (factor - 1) * (quote.ask - quote.bid) / 2
    )


@dataclass
class State:
    capital: D
    daily: D
    count: int = 0
    losses: int = 0
    cooldown_until: int = 0


def decision(data, i, model, state, baseline, factor):
    b, spec = data.bars[i], data.spec
    c = spec["contract"]
    no = {"signal": "NO TRADE", "status": "STOP", "reason": "", "forecast": None}

    def veto(reason, *, unavailable=False):
        return {**no, "reason": reason, "analysis_unavailable": unavailable}

    if i < WARMUP:
        return veto(f"Collecting the first {WARMUP} completed bars", unavailable=True)
    beta, samples = model
    if (
        beta is None
        or trading_day(data.bars[i - 6]["dt"]) != trading_day(b["dt"])
        or not all(data.candle_known(j) for j in range(i - 6, i + 1))
    ):
        return veto("Insufficient point-in-time training or candle history", unavailable=True)
    if not data.quote_ok(i) or not b["event_clear"]:
        return veto("Quote, event or trading-status check failed")
    limits = spec["limits"]
    if state.count >= limits["max_trades"] or i < state.cooldown_until or state.daily <= 0:
        return veto("Daily trade, loss budget or cooldown limit reached")
    quote = paper_fill(b, spec["quote"]["slip"], factor)
    lot = c["lot_size"]
    if min(b["bid_units"], b["ask_units"]) < lot or quote.ask - quote.bid > amount(
        limits["max_spread"], "spread"
    ):
        return veto("Insufficient quoted depth or excessive spread")
    bars = data.bars
    close = b["close"]
    driver = (
        b["forward"] if c["model"] == "index_forward" and spec["chart_basis"] == "spot" else close
    )
    fast = close / bars[i - 3]["close"] - 1
    slow = close / bars[i - 6]["close"] - 1
    projected = close * (1 + (close / bars[i - 1]["close"] - 1 if baseline else beta * fast))
    no["forecast"] = {"underlying": projected, "bars": HORIZON, "training_samples": samples}
    direction = 1 if c["right"] == "call" else -1
    if direction * (projected - close) <= 0 or (
        not baseline and min(direction * fast, direction * slow) <= 0
    ):
        return veto("Direction conflicts with the selected option or longer trend")
    exit_time = b["dt"] + timedelta(minutes=HORIZON * data.minutes)
    if exit_time > datetime.fromisoformat(b["session_end"]):
        return veto("Two-bar exit would cross the verified session close")
    expiry = datetime.fromisoformat(spec["expiry"])
    if trading_day(exit_time) >= trading_day(expiry):
        return veto("Expiry-day or settlement exposure")
    try:
        request = {
            **spec,
            "observation": {
                "contract_id": c["id"],
                "venue": c["venue"],
                "observed_at": b["quote_at"],
                "available_at": b["available_at"],
                "source": data.source,
            },
            "as_of": b["time"],
            "planned_exit": exit_time.isoformat(),
            "underlying": driver,
            "quote": {"bid": quote.bid, "ask": quote.ask, "slip": quote.slip},
            "budget": {
                "capital": state.capital,
                "per_trade": spec["budget"]["per_trade"],
                "daily_remaining": state.daily,
            },
            "scenarios": [],
        }
        calc = calculate(request)
        if not calc["lots"]:
            return veto(calc["reason"])
        from .models import EuropeanOption

        opt = EuropeanOption(
            c["model"],
            c["right"],
            driver,
            c["strike"],
            (expiry - b["dt"]).total_seconds() / 31536000,
            spec["rate"],
            spec["dividend_yield"],
        )
        days = HORIZON * data.minutes / 1440
        iv = calc["mid_iv_fraction"]
        fees = tariff_of(spec)
        rows = []
        for label, price, iv_scale in [
            ("Adverse", close - (projected - close), 0.9),
            ("Unchanged", close, 1),
            ("Projection", projected, 1),
        ]:
            # A spot chart supplies the direction. Reprice its paired forward at fixed relative basis.
            mid = opt.scenario(driver * price / close, iv * iv_scale, days)
            sale = max(D(0), D(str(mid)) - (quote.ask - quote.bid) / 2 - quote.slip)
            pnl = paper_pnl(quote.entry, sale, lot, fees, c["venue"], trading_day(b["dt"]), factor)
            rows.append(
                {
                    "name": label,
                    "underlying": price,
                    "iv": iv * iv_scale,
                    "days": days,
                    "net": float(pnl),
                    "estimated_exit": float(sale),
                }
            )
        no.update(iv=iv, scenarios=rows)
        if rows[-1]["net"] <= 0:
            return veto("Projected premium change does not cover spread and costs")
        turnover = quote.entry * lot
        loss = turnover + factor * sum(
            sum(fees.charges(side, turnover, c["venue"], trading_day(b["dt"])).values())
            for side in ("buy", "sell")
        )
        if loss > min(state.capital, state.daily, amount(spec["budget"]["per_trade"], "per trade")):
            return veto("One lot exceeds the budget at this cost level")
        return {
            **no,
            "signal": "BUY " + c["right"].upper(),
            "status": "GO AHEAD",
            "reason": "Trend agrees and projected net P&L is positive",
            "iv": iv,
            "scenarios": rows,
            "entry": float(quote.entry),
            "planned_loss": float(loss),
            "lots": 1,
            "valid_until": (b["dt"] + timedelta(minutes=data.minutes)).isoformat(),
            "risk": "One fully funded lot. Recheck limits at the next available quote.",
        }
    except (ValueError, ArithmeticError) as exc:
        return veto(str(exc), unavailable=True)


def paper_pnl(entry, sale, units, fees, venue, day, factor):
    normal = net_sale(entry, sale, units, fees, venue, day, day)
    gross = (sale - entry) * units
    return gross - factor * (gross - normal)


def simulate(data: Archive, through: int, baseline=False, factor=1):
    spec = data.spec
    limits = spec["limits"]
    for key in ("max_trades", "loss_streak", "cooldown_bars"):
        whole(limits[key], key)
    amount(limits["max_spread"], "max spread")
    c = spec["contract"]
    lot = whole(c["lot_size"], "lot size")
    budget = spec["budget"]
    cap = amount(budget["capital"], "capital")
    max_daily = amount(budget["daily_remaining"], "daily")
    per_trade = amount(budget["per_trade"], "per trade")
    state = State(cap, max_daily)
    fees = tariff_of(spec)
    history, trades, folds = [], [], []
    pending = position = None
    model = (None, 0)
    realized = D(0)
    session_open_pnl = D(0)
    peak = drawdown = D(0)
    unresolved = None
    for i, b in enumerate(data.bars[: through + 1]):
        day = trading_day(b["dt"])
        if i and day != trading_day(data.bars[i - 1]["dt"]):
            if position:
                unresolved = "Archive ended the session before the scheduled exit"
                break
            pending = None
            session_open_pnl = realized
            state = State(cap + realized, max_daily)
        if i >= WARMUP and (i - WARMUP) % FOLD == 0:
            model = fit(data, i)
            folds.append({"start": b["time"], "training": model[1], "net": 0.0, "trades": 0})
        q = paper_fill(b, spec["quote"]["slip"], factor)
        if position and i >= position["exit_index"]:
            if (
                not data.quote_ok(i)
                or b["bid_units"] < lot
                or datetime.fromisoformat(b["quote_at"]) <= datetime.fromisoformat(position["time"])
            ):
                unresolved = "Scheduled exit has no usable bid or sufficient depth"
                break
            pnl = paper_pnl(position["entry"], q.exit, lot, fees, c["venue"], day, factor)
            realized += pnl
            state.capital = cap + realized
            state.daily = max(D(0), min(max_daily, max_daily + realized - session_open_pnl))
            state.losses = state.losses + 1 if pnl < 0 else 0
            if state.losses >= limits["loss_streak"]:
                state.cooldown_until = i + limits["cooldown_bars"] + 1
                state.losses = 0
            trades.append(
                {
                    "signal_at": position["signal_at"],
                    "entry_at": position["time"],
                    "exit_at": b["time"],
                    "entry": float(position["entry"]),
                    "exit": float(q.exit),
                    "units": lot,
                    "net": float(pnl),
                }
            )
            f = folds[position["fold"]]
            f["trades"] += 1
            f["net"] += float(pnl)
            peak = max(peak, realized)
            drawdown = max(drawdown, peak - realized)
            position = None
        if pending:
            dated = (
                date.fromisoformat(c["valid_from"]) <= day <= date.fromisoformat(c["valid_through"])
            )
            if (
                dated
                and data.quote_ok(i)
                and datetime.fromisoformat(b["quote_at"]) > datetime.fromisoformat(pending["time"])
                and b["event_clear"]
                and b["ask_units"] >= lot
                and q.ask - q.bid <= amount(limits["max_spread"], "spread")
                and q.entry <= pending["cap"]
                and paper_pnl(q.entry, pending["target"], lot, fees, c["venue"], day, factor) > 0
            ):
                turnover = q.entry * lot
                cost = turnover + factor * sum(
                    sum(fees.charges(side, turnover, c["venue"], day).values())
                    for side in ("buy", "sell")
                )
                if cost <= min(state.capital, state.daily, per_trade):
                    position = {
                        "entry": q.entry,
                        "time": b["time"],
                        "exit_index": i + 1,
                        "signal_at": pending["time"],
                        "fold": pending["fold"],
                    }
                    state.count += 1
            pending = None
        if position:
            d = {
                "signal": "NO TRADE",
                "status": "SLOW DOWN",
                "reason": "Paper position open",
                "forecast": None,
            }
        else:
            d = decision(data, i, model, state, baseline, factor)
            if d["signal"] != "NO TRADE":
                # Never exceed the entry price used to show the planned loss.
                pending = {
                    "time": b["time"],
                    "target": D(str(d["scenarios"][-1]["estimated_exit"])),
                    "cap": q.entry,
                    "fold": len(folds) - 1,
                }
        history.append({"time": b["time"], **d})
    return {
        "history": history,
        "trades": trades,
        "folds": folds,
        "net": float(realized),
        "drawdown": float(drawdown),
        "unresolved": unresolved or ("Position open at range end" if position else None),
        "pending": bool(pending),
        "return_pct": float(100 * realized / cap) if cap else None,
    }


def backtest(data):
    if len(data.bars) < WARMUP + HORIZON + 1:
        raise ValueError("Select at least 27 consecutive bars for a scored walk-forward test")
    end = len(data.bars) - 1
    run = simulate(data, end)
    results = []
    for mult in (1, 2, 3):
        strategy = run if mult == 1 else simulate(data, end, factor=mult)
        simple = simulate(data, end, baseline=True, factor=mult)
        results.append(
            {
                "cost": mult,
                "rule": strategy["net"],
                "baseline": simple["net"],
                "cash": 0,
                "rule_open": strategy["unresolved"],
                "baseline_open": simple["unresolved"],
            }
        )
    scored = [
        (h["forecast"]["underlying"], data.bars[i]["close"], data.bars[i + HORIZON]["close"])
        for i, h in enumerate(run["history"])
        if h["forecast"]
        and i + HORIZON <= end
        and data.candle_known(i + HORIZON)
        and trading_day(data.bars[i]["dt"]) == trading_day(data.bars[i + HORIZON]["dt"])
    ]
    errors = [projection - actual for projection, _, actual in scored]
    return {k: v for k, v in run.items() if k != "history"} | {
        "stress": results,
        "rule": RULE,
        "verdict": "INCONCLUSIVE",
        "evidence": "No demonstrated edge. This selected range has no independently reserved holdout.",
        "rmse": sqrt(fmean(e * e for e in errors)) if errors else None,
        "unchanged_rmse": sqrt(fmean((start - actual) ** 2 for _, start, actual in scored))
        if scored
        else None,
        "mae": fmean(abs(e) for e in errors) if errors else None,
        "decisions": run["history"],
        "forecasts_scored": len(errors),
        "digest": data.digest,
        "bars": len(data.bars),
    }
