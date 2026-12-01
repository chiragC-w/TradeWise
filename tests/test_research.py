import copy
import json
from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradewise.archive import Archive
from tradewise.research import backtest, fit, purged_rows, simulate, tariff_of


@pytest.fixture
def raw():
    return json.loads((Path(__file__).parents[1] / "examples/synthetic-chart.json").read_text())


def test_regression_both_sides_and_embargo():
    rows = list(range(160))
    safe = purged_rows(rows, [i + 5 for i in rows], rows, [range(100, 111)], 2)
    assert safe == list(range(95)) + list(range(118, 160))


@given(st.lists(st.integers(0, 7), min_size=32, max_size=32), st.integers(0, 3))
def test_irregular_intervals_and_two_blocks(horizons, embargo):
    starts = [i // 2 for i in range(32)]  # two assets at each timestamp
    ends = [a + h for a, h in zip(starts, horizons)]
    blocks = [[6, 7, 8, 9], [20, 21]]
    safe = purged_rows(starts, ends, range(32), blocks, embargo)
    oracle = []
    for i in range(32):
        if all(
            all(ends[i] < starts[j] or starts[i] > ends[j] for j in block)
            and not max(ends[j] for j in block) < starts[i] <= max(ends[j] for j in block) + embargo
            for block in blocks
        ):
            oracle.append(i)
    assert safe == oracle


def test_projection_against_independent_linear_algebra(raw):
    a = Archive.read(raw)
    beta, n = fit(a, 24)
    closes = np.array([b["close"] for b in a.bars])
    # Test feature history begins at 18. Last training label must mature by 17.
    ix = np.arange(6, 16)
    x = closes[ix] / closes[ix - 3] - 1
    y = closes[ix + 2] / closes[ix] - 1
    independent = np.linalg.lstsq(x[:, None], y, rcond=None)[0][0]
    assert n == 10 and beta == pytest.approx(independent, abs=1e-12)


@pytest.mark.parametrize("cut", [25, 43, 64])
def test_truncation_replay_and_future_mutation(raw, cut):
    a = Archive.read(raw)
    expected = simulate(a, len(a.bars) - 1)["history"][: cut + 1]
    assert simulate(replace(a, bars=a.bars[: cut + 1]), cut)["history"] == expected
    changed = copy.deepcopy(raw)
    for b in changed["bars"][cut + 1 :]:
        for k in ("open", "high", "low", "close", "bid", "ask"):
            b[k] *= 1.4
    assert simulate(Archive.read(changed), len(a.bars) - 1)["history"][: cut + 1] == expected


def test_recorded_fills_and_decimal_cashflows(raw):
    a = Archive.read(raw)
    r = backtest(a)
    assert r["trades"] and len(r["folds"]) == 7
    assert r["verdict"] == "INCONCLUSIVE"
    by_time = {b["time"]: b for b in a.bars}
    fees = tariff_of(a.spec)
    total = D(0)
    for t in r["trades"]:
        assert t["signal_at"] < t["entry_at"] < t["exit_at"]
        start, end = by_time[t["entry_at"]], by_time[t["exit_at"]]
        assert t["units"] <= min(start["ask_units"], end["bid_units"])
        assert t["entry"] == pytest.approx(start["ask"] + 0.01)
        signal = next(h for h in r["decisions"] if h["time"] == t["signal_at"])
        assert t["entry"] <= signal["entry"]
        assert -t["net"] <= signal["planned_loss"]
        assert t["exit"] == pytest.approx(end["bid"] - 0.01)
        buy, sell = (D(str(t[k])) * t["units"] for k in ("entry", "exit"))
        day = start["dt"].date()
        net = (
            sell
            - buy
            - sum(fees.charges("buy", buy, "NSE", day).values())
            - sum(fees.charges("sell", sell, "NSE", day).values())
        )
        assert t["net"] == float(net)
        total += net
    assert r["net"] == float(total)
    assert all(s["cash"] == 0 for s in r["stress"])


@pytest.mark.parametrize("kind", ["mismatch", "gap", "early", "missing forward", "bad volume"])
def test_reject_bad_archive(raw, kind):
    if kind == "mismatch":
        raw["bars"][0]["contract_id"] = "OTHER"
    if kind == "gap":
        raw["bars"].pop(10)
    if kind == "early":
        raw["bars"][5]["available_at"] = raw["bars"][4]["time"]
    if kind == "missing forward":
        raw["snapshot"]["chart_basis"] = "spot"
    if kind == "bad volume":
        raw["bars"][0]["option_volume"] = -1
    with pytest.raises((ValueError, KeyError)):
        Archive.read(raw)


def test_index_spot_requires_and_uses_paired_forward(raw):
    raw["snapshot"]["chart_basis"] = "spot"
    for b in raw["bars"]:
        b["forward"] = b["close"] + 0.25
    r = simulate(Archive.read(raw), 79)
    assert any(h["signal"] == "BUY CALL" for h in r["history"])


@pytest.mark.parametrize(
    "field,value",
    [("event_clear", False), ("ask_units", 0), ("trading", False), ("option_volume", 0)],
)
def test_veto_even_in_a_trend(raw, field, value):
    for b in raw["bars"]:
        b[field] = value
    r = simulate(Archive.read(raw), 79)
    assert not r["trades"] and all(h["signal"] == "NO TRADE" for h in r["history"])


def test_unfillable_exit_never_books_a_fictitious_profit(raw):
    r = backtest(Archive.read(raw))
    first = r["trades"][0]
    next(b for b in raw["bars"] if b["time"] == first["exit_at"])["bid_units"] = 0
    r = backtest(Archive.read(raw))
    assert r["unresolved"] and not r["trades"] and r["net"] == 0


def test_multi_session_never_fills_across_midnight(raw):
    from datetime import datetime, timedelta

    second = copy.deepcopy(raw["bars"])
    for b in second:
        for key in ("time", "session_end", "quote_at", "available_at"):
            b[key] = (datetime.fromisoformat(b[key]) + timedelta(days=1)).isoformat()
    raw["bars"].extend(second)
    run = backtest(Archive.read(raw))
    assert run["trades"] and not run["unresolved"]
    assert all(
        t["signal_at"][:10] == t["entry_at"][:10] == t["exit_at"][:10] for t in run["trades"]
    )
    assert all(h["signal"] == "NO TRADE" for h in run["decisions"][80:86])


def test_disallows_reusing_signal_quote_as_next_fill(raw):
    first = backtest(Archive.read(raw))["trades"][0]
    raw["snapshot"]["max_age_seconds"] = 999
    b = next(b for b in raw["bars"] if b["time"] == first["entry_at"])
    b["quote_at"] = first["signal_at"]
    trades = backtest(Archive.read(raw))["trades"]
    assert all(t["entry_at"] != first["entry_at"] for t in trades)


def test_stock_put_decision_and_settlement_cutoff(raw):
    spec = raw["snapshot"]
    spec.update(
        chart_basis="spot", dividend_model_verified=True, delivery_cutoff=raw["bars"][-1]["time"]
    )
    spec["contract"].update(model="stock_spot", right="put", strike=106, settlement="physical")
    for b in raw["bars"]:
        # An in-the-money synthetic put exercises the downside-signal path.
        from datetime import datetime

        from tradewise.models import EuropeanOption

        years = (
            datetime.fromisoformat(spec["expiry"]) - datetime.fromisoformat(b["time"])
        ).total_seconds() / 31536000
        mark = EuropeanOption("stock_spot", "put", b["close"], 106, years, 0.04, 0).price(0.24)
        b["bid"], b["ask"] = round(mark - 0.025, 2), round(mark + 0.025, 2)
    assert any(h["signal"] == "BUY PUT" for h in simulate(Archive.read(raw), 79)["history"])
    spec["delivery_cutoff"] = raw["bars"][0]["time"]
    assert not backtest(Archive.read(raw))["trades"]


def test_flat_recent_trend_after_training_is_neutral(raw):
    for bar in raw["bars"][18:25]:
        bar.update(open=100, high=100, low=100, close=100)
    result = simulate(Archive.read(raw), 24)["history"][-1]
    assert result["signal"] == "NO TRADE"
    assert result["forecast"]["underlying"] == 100
    assert "Direction conflicts" in result["reason"]
