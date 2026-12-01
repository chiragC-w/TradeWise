"""Synthetic position and quote observations; no private broker connection."""

from datetime import UTC, datetime, timedelta

import pytest
from asgi_client import AppClient
from fastapi import HTTPException

from tradewise import dhan, monitor
from tradewise.server import app, token

AUTH = {"x-tradewise": token}
T = datetime(2026, 1, 5, 5, 0, tzinfo=UTC)


def position(qty=10, buys=10, sells=0):
    return {
        "exchangeSegment": "NSE_FNO",
        "securityId": "123",
        "productType": "INTRADAY",
        "tradingSymbol": "SYNTHETIC CALL",
        "drvOptionType": "CALL",
        "drvExpiryDate": "2026-01-29",
        "costPrice": 100,
        "netQty": qty,
        "dayBuyQty": buys,
        "daySellQty": sells,
    }


def setup_watch(qty=10):
    state = monitor.empty()
    monitor.reconcile(state, [position(qty, max(0, qty), max(0, -qty))], T)
    row = next(iter(state["open"].values()))
    monitor.attach(
        row,
        {
            "stop": "95" if qty > 0 else "105",
            "target": "110" if qty > 0 else "90",
            "exit_at": (T + timedelta(hours=1)).isoformat(),
        },
        T,
    )
    return state, row


@pytest.mark.parametrize(
    ("quantity", "price", "trigger"),
    [
        (10, 95, "Stop reached"),
        (10, 110, "Target reached"),
        (-10, 105, "Stop reached"),
        (-10, 90, "Target reached"),
    ],
)
def test_rules_both_sides(quantity, price, trigger):
    _, row = setup_watch(quantity)
    monitor.evaluate(row, 100, T, T, "Test quote")
    assert row["advice"] == "Monitor"
    later = T + timedelta(seconds=1)
    monitor.evaluate(row, price, later, later, "Test quote")
    assert row["advice"] == trigger
    monitor.evaluate(
        row, 100, later + timedelta(seconds=1), later + timedelta(seconds=1), "Test quote"
    )
    assert row["advice"] == trigger and row["qty"] == quantity


def test_stale_price_missing_price_and_time_exit():
    _, row = setup_watch()
    monitor.evaluate(row, 90, T, T + timedelta(seconds=31), "Test quote")
    assert row["advice"] == "Check price"
    monitor.evaluate(row, None, None, T + timedelta(hours=1), "No quote")
    assert row["advice"] == "Time exit due"


def test_conflicting_or_regressing_readings_suspend_price_advice():
    _, row = setup_watch()
    t = T + timedelta(seconds=5)
    monitor.evaluate(row, 100, t, t, "Manual last trade")
    monitor.evaluate(row, 94, t, t, "Dhan last trade")
    assert row["advice"] == "Check price" and row["mark"] is None and row["quality_note"]
    monitor.evaluate(row, 94, T, t, "Dhan last trade")
    assert row["advice"] == "Check price" and row["trigger"] is None
    monitor.evaluate(row, 94, t + timedelta(seconds=1), t + timedelta(seconds=1), "Dhan last trade")
    assert row["advice"] == "Stop reached"


def test_manual_monitor_persists_scoped_plan_and_rejects_stale_snapshot(tmp_path, monkeypatch):
    monkeypatch.setenv("TRADEWISE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(dhan, "credentials", lambda: ("test-account", "fake-token"))
    monkeypatch.setattr(monitor, "checked_read", lambda *args: [position()])
    monkeypatch.setattr(monitor, "clock", lambda: T)
    client = AppClient(app, headers=AUTH)
    assert AppClient(app).post("/api/monitor-sync", json={}).status_code == 403
    row = client.post("/api/monitor-sync", json={}).json()["positions"][0]
    args = {
        "id": row["id"],
        "stop": 95,
        "target": 110,
        "exit_at": (T + timedelta(minutes=5)).isoformat(),
    }
    assert client.post("/api/monitor-plan", json=args).status_code == 200
    mark = {"id": row["id"], "price": "94.5", "observed_at": T.isoformat()}
    assert (
        client.post("/api/monitor-mark", json=mark).json()["positions"][0]["advice"]
        == "Stop reached"
    )
    again = AppClient(app, headers=AUTH).post("/api/monitor-sync", json={}).json()
    assert again["positions"][0]["trigger"]["observation"]["price"] == 94.5
    assert sum(e["reason"] == "Stop reached" for e in again["events"]) == 1
    assert b"SYNTHETIC CALL" not in (tmp_path / "workspace.sqlite").read_bytes()
    monkeypatch.setattr(monitor, "clock", lambda: T + timedelta(minutes=1))
    assert client.post("/api/monitor-mark", json=mark).status_code == 409
    monkeypatch.setattr(dhan, "credentials", lambda: ("other-account", "other-token"))
    assert client.post("/api/monitor-sync", json={}).json()["positions"][0]["plan"] is None


def test_partial_reversal_close_reopen_and_missed_round_trip():
    state, row = setup_watch()
    identity = row["id"]
    monitor.reconcile(state, [position(6, 10, 4)], T)
    assert row["qty"] == 6 and row["plan"] and row["id"] == identity
    monitor.reconcile(state, [position(6, 16, 10)], T)
    row = next(iter(state["open"].values()))
    assert row["id"] != identity and row["plan"] is None
    monitor.reconcile(state, [position(-2, 16, 18)], T)
    short = next(iter(state["open"].values()))
    assert short["qty"] == -2 and short["id"] != row["id"]
    monitor.reconcile(state, [], T)
    assert not state["open"]
    monitor.reconcile(state, [position()], T)
    assert next(iter(state["open"].values()))["plan"] is None


def test_http_monitor_free_paid_and_stop(tmp_path, monkeypatch):
    monkeypatch.setenv("TRADEWISE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(dhan, "credentials", lambda: ("test-account", "fake-token"))
    monkeypatch.setattr(monitor, "clock", lambda: T)
    calls = []

    def read(method, path, payload=None):
        calls.append((method, path))
        if path == "/positions":
            return [position()]
        if path == "/marketfeed/quote":
            return {
                "data": {
                    "NSE_FNO": {
                        "123": {"last_price": 111, "last_trade_time": "05/01/2026 10:30:00"}
                    }
                }
            }
        pytest.fail(path)

    monkeypatch.setattr(monitor, "checked_read", read)
    client = AppClient(app, headers=AUTH)
    row = client.post("/api/monitor-sync", json={}).json()["positions"][0]
    assert calls == [("GET", "/positions")]
    args = {
        "id": row["id"],
        "stop": "95",
        "target": "110",
        "exit_at": (T + timedelta(hours=1)).isoformat(),
    }
    assert client.post("/api/monitor-plan", json=args).status_code == 200
    assert client.post("/api/monitor-plan", json=args).status_code == 409

    def denied():
        raise HTTPException(403, "Data subscription unavailable")

    monkeypatch.setattr(dhan, "require_paid", denied)
    r = client.post("/api/monitor-sync", json={"paid": True}).json()
    assert r["positions"][0]["advice"] == "Check price" and all(
        p != "/marketfeed/quote" for _, p in calls
    )
    monkeypatch.setattr(dhan, "require_paid", lambda: None)
    assert (
        client.post("/api/monitor-sync", json={"paid": True}).json()["positions"][0]["advice"]
        == "Target reached"
    )
    client.post("/api/stop")
    count = len(calls)
    assert client.post("/api/monitor-sync", json={}).status_code == 423 and len(calls) == count


def test_latched_target_can_escalate_to_stop_and_deadline():
    _, row = setup_watch()
    monitor.evaluate(row, 112, T, T, "Test quote")
    later = T + timedelta(seconds=5)
    monitor.evaluate(row, 93, later, later, "Test quote")
    assert row["advice"] == "Stop reached"
    assert row["trigger"]["reason"] == "Target reached"
    monitor.evaluate(row, None, None, T + timedelta(hours=1), "")
    assert row["advice"] == "Time exit due"


def test_expiry_review_preserves_subsequent_price_alerts():
    _, row = setup_watch()
    row["expiry"] = T.date().isoformat()
    monitor.evaluate(row, None, None, T, "")
    assert row["advice"] == "Review expiry"
    monitor.evaluate(row, 93, T, T, "Test quote")
    assert row["advice"] == "Stop reached"


def test_slow_position_request_is_stale_even_if_quotes_return_immediately(tmp_path, monkeypatch):
    monkeypatch.setenv("TRADEWISE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(dhan, "credentials", lambda: ("test-client", "fake-token"))
    latest = [T]
    monkeypatch.setattr(monitor, "clock", lambda: latest[0])

    def delayed_read(*args):
        latest[0] += timedelta(seconds=31)
        return [position()]

    monkeypatch.setattr(monitor, "checked_read", delayed_read)
    response = AppClient(app, headers=AUTH).post("/api/monitor-sync", json={})
    assert response.status_code == 503


@pytest.mark.parametrize("second", [position(0), position(6, -1, -7)])
def test_ambiguous_snapshot_cannot_retire_a_plan(second):
    state, _ = setup_watch()
    rows = [position(), second] if second["netQty"] == 0 else [second]
    with pytest.raises(ValueError):
        monitor.reconcile(state, rows, T)
