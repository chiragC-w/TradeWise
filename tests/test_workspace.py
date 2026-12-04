"""All private broker responses in this file are labelled synthetic test fixtures."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from asgi_client import AppClient
from fastapi import HTTPException

from tradewise import dhan, workspace
from tradewise.archive import Archive
from tradewise.evidence import matched
from tradewise.history import analyze, from_csv, merge
from tradewise.restrictions import evaluate
from tradewise.server import app, token
from tradewise.vault import protect, vault

AUTH = {"x-tradewise": token}
FILLS = """id,segment,product,contract,symbol,stock,time,side,units,price,charges,right,expiry,setup,planned_exit,target,day_limit,cooldown_minutes
1,NSE_FNO,MARGIN,123,PRIVATE_CANARY,TEST,2026-01-01T10:00:00+05:30,BUY,10,20,4,CALL,2026-01-29,trend,2026-01-01T10:10:00+05:30,30,1,10
2,NSE_FNO,MARGIN,123,PRIVATE_CANARY,TEST,2026-01-01T10:15:00+05:30,SELL,4,25,2,CALL,2026-01-29,trend,,,1,10
3,NSE_FNO,MARGIN,123,PRIVATE_CANARY,TEST,2026-01-01T10:25:00+05:30,SELL,6,15,3,CALL,2026-01-29,trend,,,1,10"""
@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("TRADEWISE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(dhan, "credentials", lambda: ("test-client", "secret-test-token"))
    monkeypatch.setattr(dhan, "exchange", lambda *a: pytest.fail("Unexpected external connection"))
    monkeypatch.setattr(workspace, "next_call", {})
    return AppClient(app)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/orders"),
        ("PUT", "/orders/1"),
        ("DELETE", "/orders/1"),
        ("DELETE", "/positions"),
        ("POST", "/positions/convert"),
        ("POST", "/killswitch"),
        ("GET", "https://elsewhere.example"),
        ("POST", "/super/orders"),
        ("GET", "/trades/2020-01-01/2020-01-02/0?redirect=other"),
        ("POST", "/holdings"),
        ("GET", "/positions/../orders"),
    ],
)
def test_no_broker_call_for_unlisted_operation(local, method, path):
    with pytest.raises(HTTPException) as exc:
        dhan.read(method, path, {} if method == "POST" else None)
    assert exc.value.status_code == 403
    assert local.post("/api" + path, headers=AUTH, json={}).status_code in (404, 405)


def test_private_history_encryption_atomic_merge_and_stop(local, tmp_path):
    req = lambda route, body={}: local.post("/api/" + route, headers=AUTH, json=body)
    assert local.post("/api/history").status_code == 403
    r = req("history-csv", {"csv": FILLS}).json()
    assert r["matches"] == 2 and r["open_units"] == 0 and r["net"] == -19
    assert set(r["groups"]) == {
        "stock",
        "option",
        "setup",
        "entry hour IST",
        "weekday",
        "days to expiry",
        "holding minutes",
        "entry units",
    }
    assert r["flags"]["Exit after planned time"]["cases"] == 2
    assert r["flags"]["Profitable exit before price target"]["cases"] == 1
    assert req("history-csv", {"csv": FILLS}).json() == r
    assert req("history-csv", {"csv": FILLS.replace("SELL,4,25", "SELL,4,24")}).status_code == 422
    assert req("history").json() == r
    assert req("stop").json()["stopped"]
    assert req("status").json()["stopped"]
    for route in (
        "account",
        "history-csv",
        "paid-check",
        "paid-chart",
        "backtest",
        "replay",
    ):
        assert req(route).status_code == 423
    assert req("resume").status_code == 200
    assert b"PRIVATE_CANARY" not in (tmp_path / "workspace.sqlite").read_bytes()
    with vault() as v:
        assert v.db.execute("SELECT COUNT(*) FROM audit").fetchone()[0] == 4
    with pytest.raises(ValueError):
        protect(b"damaged ciphertext", True)


def test_unknown_charges_and_reversal():
    rows = from_csv(FILLS.replace("4,25,2,CALL", "4,25,,CALL").replace("SELL,6,15", "SELL,9,15"))
    result = analyze(merge([], rows))
    assert result["net"] is None and result["missing_costs"] == 1 and result["open_units"] == 3


def test_account_reads_and_private_allowlist(local, monkeypatch):
    paths = []

    def transport(host, verb, path, headers, body, limit):
        assert host == "api.dhan.co" and verb == "GET" and body is None
        paths.append(path)
        return json.dumps(
            {
                "/v2/holdings": [
                    {
                        "securityId": "123",
                        "totalQty": 10,
                        "tradingSymbol": "TEST",
                        "dhanClientId": "test-client",
                    }
                ],
                "/v2/positions": [],
                "/v2/fundlimit": {"availabelBalance": 500, "dhanClientId": "test-client"},
            }[path]
        ).encode()

    monkeypatch.setattr(dhan, "exchange", transport)
    response = local.post("/api/account", headers=AUTH)
    assert response.status_code == 200 and "test-client" not in response.text
    assert set(paths) == {"/v2/holdings", "/v2/positions", "/v2/fundlimit"}
    assert local.post("/api/status", headers=AUTH).json()["snapshot"] == response.json()
    monkeypatch.setattr(dhan, "credentials", lambda: ("different-client", "test-token"))
    assert local.post("/api/status", headers=AUTH).json()["snapshot"] is None


def test_paid_data_denied_before_market_read(local, monkeypatch):
    monkeypatch.setattr(
        workspace,
        "catalog",
        {
            "NSE:13": {
                "id": "13",
                "venue": "NSE",
                "kind": "INDEX",
                "symbol": "NIFTY",
                "options": True,
            }
        },
    )
    monkeypatch.setattr(workspace, "catalog_at", datetime.now(UTC).isoformat())
    calls = []
    profile = {
        "dhanClientId": "test-client",
        "tokenValidity": "30/03/2099 15:37",
        "dataValidity": "2099-11-27 09:37:52.0",
        "dataPlan": "Deactive",
    }

    def transport(host, method, path, headers, body, limit):
        calls.append(path)
        if path == "/v2/profile":
            return json.dumps(profile).encode()
        assert method == "POST"
        if path == "/v2/charts/historical":
            assert json.loads(body)["securityId"] == "13"
            assert json.loads(body)["toDate"] == "2026-02-02"
            return json.dumps(series()).encode()
        if path == "/v2/optionchain/expirylist":
            return b'{"data":["2099-12-01"]}'
        if path == "/v2/marketfeed/quote":
            return b'{"data":{"IDX_I":{"13":{"last_price":100}}}}'
        assert path == "/v2/optionchain"
        return b'{"data":{"last_price":100,"oc":{"100":{"ce":{"oi":100}}}}}'

    monkeypatch.setattr(dhan, "exchange", transport)
    args = {
        "key": "NSE:13",
        "chart": "NIFTY",
        "start": "2026-01-01",
        "end": "2026-02-01",
        "paid": True,
    }
    assert local.post("/api/paid-chart", headers=AUTH, json=args).status_code == 403
    assert calls == ["/v2/profile"]
    profile["dataPlan"] = "Active"
    assert local.post("/api/paid-chart", headers=AUTH, json=args).json()["bars"] == 30
    assert local.post("/api/paid-chain", headers=AUTH, json=args).json()["rows"][0]["oi"] == 100
    profile["tokenValidity"] = "01/01/2020 15:00"
    assert not dhan.entitlement()
    calls.clear()
    assert (
        local.post("/api/paid-chart", headers=AUTH, json=args | {"chart": "OTHER"}).status_code
        == 422
    )
    assert not calls


def series():
    dates = [(datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=i)).timestamp() for i in range(30)]
    return {
        "timestamp": dates,
        **{k: list(range(100, 130)) for k in ("open", "high", "low", "close")},
    }


def test_matched_replay_ignores_future_and_marks_sample():
    raw = json.loads((Path(__file__).parents[1] / "examples/synthetic-chart.json").read_text())
    a = matched(Archive.read(raw), 55)
    for row in raw["bars"][56:]:
        for k in ("open", "high", "low", "close"):
            row[k] *= 1.07
    assert a == matched(Archive.read(raw), 55)
    assert a["decision"] == "NO TRADE" and "INSUFFICIENT" in a["evidence"] and a["interval"] is None


def test_exchange_import_is_dated_and_matches_exact_symbol():
    today = datetime.now(dhan.IST).date()
    r = {"symbol": "TEST", "venue": "NSE", "id": "123"}
    params = {
        "ban_name": "fo_secban_" + today.strftime("%d%m%Y") + ".csv",
        "ban": "SrNo,Symbol\n1,TEST",
        "actions_as_of": today.isoformat(),
        "actions": "Symbol,Ex-Date,Purpose\nTEST," + today.isoformat() + ",Split",
    }
    assert evaluate(r, params)["ban"] == "BANNED"
    assert len(evaluate(r, params)["events"]) == 1
    assert not evaluate(r | {"symbol": "OTHER"}, params)["events"]
    with pytest.raises(ValueError):
        evaluate(r, params | {"ban_name": "fo_secban_01012020.csv"})


def test_paged_history_today_and_account_mismatch(local, monkeypatch):
    calls = []
    today = datetime.now(dhan.IST).date().isoformat()
    row = {
        "dhanClientId": "test-client",
        "exchangeTradeId": "52",
        "exchangeSegment": "NSE_FNO",
        "productType": "MARGIN",
        "securityId": "7",
        "exchangeTime": "2026-01-05 10:00:00",
        "customSymbol": "SYNTHETIC",
        "transactionType": "BUY",
        "tradedQuantity": 3,
        "tradedPrice": 20,
        "drvOptionType": "CALL",
        "drvExpiryDate": "2026-01-29",
    }

    def transport(host, verb, path, headers, body, limit):
        calls.append(path)
        if path == "/v2/trades":
            return json.dumps(
                [row | {"exchangeTradeId": "54", "exchangeTime": today + " 10:00:00"}]
            ).encode()
        return json.dumps([] if path.endswith("/1") else [row]).encode()

    monkeypatch.setattr(dhan, "exchange", transport)

    def fetch(a, b):
        return local.post("/api/history-fetch", headers=AUTH, json={"start": a, "end": b})

    assert fetch("2026-01-01", "2026-01-10").json()["fills"] == 1
    assert calls == ["/v2/trades/2026-01-01/2026-01-10/0", "/v2/trades/2026-01-01/2026-01-10/1"]
    assert fetch(today, today).json()["fills"] == 2 and calls[-1] == "/v2/trades"
    row["dhanClientId"] = "another-private-account"
    denied = fetch(today, today)
    assert denied.status_code == 403 and "another-private-account" not in denied.text


def test_damaged_vault_and_inactive_profile_fail_closed(local, monkeypatch):
    with vault() as v:
        v.set("stopped", True)
        v.db.execute("UPDATE private SET data=? WHERE name='stopped'", (b"invalid",))
    assert local.post("/api/account", headers=AUTH).status_code == 422
    monkeypatch.setattr(
        dhan,
        "read",
        lambda *_: {
            "dhanClientId": "test-client",
            "dataPlan": "Active",
            "tokenValidity": "tomorrow",
            "dataValidity": "2099-01-01",
        },
    )
    assert not dhan.entitlement()


def test_structural_and_cost_checks_are_independent(local, monkeypatch):
    response = local.post("/api/example", headers=AUTH).json()
    args = {"id": response["id"], "start": 0, "end": 60, "cursor": 50}
    assert local.post("/api/paid-matches", headers=AUTH, json=args).status_code == 422
    raw = json.loads((Path(__file__).parents[1] / "examples/synthetic-chart.json").read_text())
    # Synthetic fixture intentionally mislabelled to exercise enforcement independent of provenance.
    raw["synthetic"] = False
    args["id"] = local.post("/api/import", headers=AUTH, json=raw).json()["id"]
    monkeypatch.setattr(dhan, "entitlement", lambda: False)
    assert local.post("/api/paid-matches", headers=AUTH, json=args).status_code == 403
    monkeypatch.setattr(dhan, "entitlement", lambda: True)
    report = local.post("/api/paid-matches", headers=AUTH, json=args).json()
    assert report["decision"] == "NO TRADE" and report["as_of"] == raw["bars"][50]["time"]


def test_legacy_receipts_preserve_id_and_remove_plaintext(tmp_path, monkeypatch):
    import sqlite3

    from tradewise.vault import encrypt_legacy_receipts

    monkeypatch.setenv("TRADEWISE_DATA_DIR", str(tmp_path))
    path = tmp_path / "research.sqlite"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE runs(id INTEGER PRIMARY KEY, result TEXT)")
        conn.execute("INSERT INTO runs VALUES(41,'PRIVATE_RECEIPT_CANARY')")
    encrypt_legacy_receipts()
    encrypt_legacy_receipts()
    with sqlite3.connect(path) as conn:
        key, blob = conn.execute("SELECT id,result FROM runs").fetchone()
    assert key == 41 and protect(blob, True) == b"PRIVATE_RECEIPT_CANARY"
    assert b"PRIVATE_RECEIPT_CANARY" not in path.read_bytes()


def test_public_ban_effective_session_and_action_fallback(monkeypatch):
    from tradewise import restrictions

    today = datetime.now(dhan.IST).date()
    symbol = {"id": "123", "venue": "NSE", "kind": "EQUITY", "symbol": "TEST"}

    def exchange_public(path, corporate=False):
        if corporate:
            raise OSError("Unavailable")
        return "Securities in Ban For Trade Date " + today.strftime("%d-%b-%Y") + ":\n1,TEST\n"

    monkeypatch.setattr(restrictions, "public_read", exchange_public)
    r = evaluate(symbol, {"fetch": True})
    assert (
        r["ban"].startswith("BANNED")
        and r["actions"].startswith("Unverified")
        and r["decision"] == "NO TRADE"
    )
    later = exchange_public("").replace(
        today.strftime("%d-%b-%Y"), (today + timedelta(days=1)).strftime("%d-%b-%Y")
    )
    assert restrictions.published_ban(later, "TEST", today).startswith("Unverified for today")


def test_statement_can_supply_missing_charges_without_double_counting():
    first = from_csv(FILLS.replace("4,25,2,CALL", "4,25,,CALL"))
    complete = from_csv(FILLS)
    combined = merge(first, complete)
    assert len(combined) == 3 and analyze(combined)["net"] == -19
    assert merge(combined, first) == combined

def test_snip_match_requires_unique_listing(local, monkeypatch):
    rows = {v: {"symbol": "RLT", "name": "Example Industries", "venue": v} for v in ("NSE", "BSE")}
    monkeypatch.setattr(workspace, "catalog", rows)
    assert workspace.identify_stock({"header": "NSE: RLT"})["match"] == rows["NSE"]
    for header in ("RLT daily", "NSE: RLTBANK", ""):
        assert workspace.identify_stock({"header": header})["match"] is None


def test_stock_projection_only_uses_visible_history(monkeypatch):
    start = datetime(2024, 1, 1, tzinfo=dhan.IST)
    values = list(range(100, 122))
    candles = {k: values.copy() for k in ("open", "high", "low", "close", "volume")}
    candles["timestamp"] = [int((start + timedelta(days=i)).timestamp()) for i in range(len(values))]
    monkeypatch.setattr(workspace, "daily_history", lambda _: (candles, "2024-01-01", "2024-02-01", {}))
    bars = workspace.stock_replay({})["bars"]
    assert bars[-2]["projection"] > 0
    for k in ("open", "high", "low", "close"):
        candles[k][-1] *= 2
    assert workspace.stock_replay({})["bars"][:-1] == bars[:-1]
