import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from tradewise.server import app, token
from tradewise.vault import protect

client = TestClient(app)
auth = {"x-tradewise": token}


def test_selected_range_replay_and_order_boundary(tmp_path, monkeypatch):
    monkeypatch.setenv("TRADEWISE_DATA_DIR", str(tmp_path))
    h = client.post("/api/example", headers=auth).json()
    args = {
        "id": h["id"],
        "start": 3,
        "end": 66,
        "cursor": 25,
        "screen": {
            "symbol": h["contract"]["symbol"],
            "venue": "NSE",
            "minutes": 3,
            "first": 3,
            "last": 66,
        },
    }
    r = client.post("/api/replay", json=args, headers=auth)
    assert r.status_code == 200
    frame = r.json()
    assert len(frame["bars"]) == 26 and frame["bars"][-1]["time"] == h["times"][28]
    assert "stress" not in frame and "folds" not in frame
    assert client.post("/api/replay", json=args).status_code == 403
    for url in ("/api/orders", "/api/modify", "/orders", "/api/cancel"):
        assert client.post(url, headers=auth, json={}).status_code in (404, 405)
    assert client.post("/api/backtest", headers=auth, json=args | {"end": 78}).status_code == 422
    assert (
        client.post(
            "/api/backtest", headers=auth, json=args | {"screen": args["screen"] | {"minutes": 5}}
        ).status_code
        == 422
    )
    assert client.post("/api/backtest", headers=auth, json=args | {"end": 24}).status_code == 422
    args["budget"] = {"capital": "0", "daily_remaining": "1500", "per_trade": "700"}
    report = client.post("/api/backtest", headers=auth, json=args).json()
    assert not report["trades"] and report["range"] == [h["times"][3], h["times"][66]]
    with sqlite3.connect(tmp_path / "research.sqlite") as db:
        stored = json.loads(
            protect(
                db.execute("SELECT result FROM runs WHERE id=?", (report["receipt"],)).fetchone()[
                    0
                ],
                True,
            )
        )
    assert (
        stored["screen_match"] == args["screen"]
        and stored["engine_sha256"] == report["engine_sha256"]
    )
    assert stored["config"]["budget"]["capital"] == "0"


def test_late_candle_hidden_and_bad_import_preserves_selection(tmp_path, monkeypatch):
    monkeypatch.setenv("TRADEWISE_DATA_DIR", str(tmp_path))
    raw = json.loads((Path(__file__).parents[1] / "examples/synthetic-chart.json").read_text())
    raw["bars"][25]["available_at"] = raw["bars"][26]["time"]
    h = client.post("/api/import", json=raw, headers=auth).json()
    raw["bars"][26]["contract_id"] = "wrong contract"
    assert client.post("/api/import", json=raw, headers=auth).status_code == 422
    args = {"id": h["id"], "start": 0, "end": 79, "cursor": 25}
    frame = client.post("/api/replay", json=args, headers=auth).json()
    assert frame["bars"][-1] == {"time": h["times"][25], "missing": True}
    assert frame["decision"]["signal"] == "NO TRADE"


def test_replay_preserves_computed_historical_signal(tmp_path, monkeypatch):
    monkeypatch.setenv("TRADEWISE_DATA_DIR", str(tmp_path))
    h = client.post("/api/example", headers=auth).json()
    args = {"id": h["id"], "start": 0, "end": 79}
    signals = {
        client.post("/api/replay", headers=auth, json=args | {"cursor": i}).json()
        ["decision"]["signal"] for i in range(40)
    }
    assert {"BUY CALL", "NO TRADE"} <= signals


def test_invalid_binding_cannot_authorize_replay(tmp_path, monkeypatch):
    monkeypatch.setenv("TRADEWISE_DATA_DIR", str(tmp_path))
    h = client.post("/api/example", headers=auth).json()
    args = {"id": h["id"], "start": 0, "end": 60, "cursor": 24}
    for screen in ({}, {"symbol": h["contract"]["symbol"], "venue": "NSE",
                        "first": False, "last": 79, "minutes": 3}):
        assert client.post("/api/replay", headers=auth, json=args | {"screen": screen}).status_code == 422
