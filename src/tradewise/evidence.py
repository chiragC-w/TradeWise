"""Exploratory matched outcomes at a selected replay clock. No future rows enter simulation."""

import itertools
import math
import random
from collections import defaultdict
from dataclasses import replace
from statistics import mean, median, pstdev

from .models import EuropeanOption
from .research import simulate


def regime(data, i):
    if i < 20 or not all(data.candle_known(j) for j in range(i - 20, i + 1)):
        return None
    prices = [b["close"] for b in data.bars[i - 20 : i + 1]]
    returns = [math.log(b / a) for a, b in itertools.pairwise(prices)]
    old, recent = pstdev(returns[:10]), pstdev(returns[10:])
    change = sum(returns[10:])
    if recent > 0 and recent > 2 * old:
        return "Volatile"
    if abs(change) <= recent * math.sqrt(10):
        return "Range-bound"
    return "Trending up" if change > 0 else "Trending down"


def matched(data, cursor):
    if type(cursor) is not int or not 0 <= cursor < len(data.bars):
        raise ValueError("Replay clock outside selected chart.")
    data = replace(data, bars=data.bars[: cursor + 1])
    run = simulate(data, cursor)
    times = {b["time"]: i for i, b in enumerate(data.bars)}
    current = regime(data, cursor)
    signals = {d["time"]: d["signal"] for d in run["history"]}
    current_signal = signals.get(data.bars[cursor]["time"], "NO TRADE")
    trades = [
        t
        for t in run["trades"]
        if current
        and current_signal.startswith("BUY ")
        and signals.get(t["signal_at"]) == current_signal
        and regime(data, times[t["signal_at"]]) == current
        and times[t["exit_at"]] < cursor
    ]
    returns = [t["net"] for t in trades]
    wins = [v for v in returns if v > 0]
    losses = [v for v in returns if v < 0]
    equity = peak = drawdown = 0
    streak = longest = 0
    daily = defaultdict(list)
    for t in trades:
        equity += t["net"]
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
        streak = streak + 1 if t["net"] < 0 else 0
        longest = max(longest, streak)
        daily[t["exit_at"][:10]].append(t["net"])
    fees = sum((t["exit"] - t["entry"]) * t["units"] - t["net"] for t in trades)
    metrics = {
        "Average win": mean(wins) if wins else None,
        "Average loss": mean(losses) if losses else None,
        "Expectancy": mean(returns) if returns else None,
        "Median": median(returns) if returns else None,
        "Worst case": min(returns) if returns else None,
        "Maximum drawdown": drawdown if trades else None,
        "Total charges": fees if trades else None,
    }
    interval = None
    if len(daily) >= 20:
        blocks = list(daily.values())
        rng = random.Random(8203)
        means = sorted(
            mean(x for group in rng.choices(blocks, k=len(blocks)) for x in group)
            for _ in range(1000)
        )
        interval = [means[24], means[974]]
    capital = float(data.spec["budget"]["capital"])
    ivs = []
    theta = None
    for i, b in enumerate(data.bars):
        if not data.quote_ok(i):
            continue
        c = data.spec["contract"]
        from datetime import datetime

        years = (datetime.fromisoformat(data.spec["expiry"]) - b["dt"]).total_seconds() / 31536000
        driver = (
            b["forward"]
            if c["model"] == "index_forward" and data.spec["chart_basis"] == "spot"
            else b["close"]
        )
        try:
            option = EuropeanOption(
                c["model"],
                c["right"],
                driver,
                c["strike"],
                years,
                data.spec["rate"],
                data.spec["dividend_yield"],
            )
            mid = (float(b["bid"]) + float(b["ask"])) / 2
            vol = option.implied_vol(mid)
            if i == cursor:
                theta = 100 * option.greeks(vol)["theta_per_day"] / mid
                rank = 100 * sum(v <= vol for v in ivs) / len(ivs) if ivs else None
                break
            ivs.append(vol)
        except (ValueError, ArithmeticError):
            continue
    else:
        rank = None
    return {
        "as_of": data.bars[-1]["time"],
        "regime": current or "Unknown",
        "setup": current_signal,
        "cases": len(trades),
        "sessions": len(daily),
        "win_rate": 100 * len(wins) / len(trades) if trades else None,
        "longest_loss_streak": longest,
        "iv_percentile": rank,
        "theta_pct_per_day": theta,
        "interval": interval,
        "capital": capital,
        "metrics": [
            {
                "metric": k,
                "INR": v,
                "capital_pct": 100 * v / capital if v is not None and capital else None,
            }
            for k, v in metrics.items()
        ],
        "label": "HISTORICAL",
        "decision": "NO TRADE",
        "evidence": "INSUFFICIENT EVIDENCE. Exploratory matches share this archive. No independent holdout has established an edge.",
    }
