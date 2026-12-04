"""Authenticated loopback research service. No broker or execution integration."""

import hashlib
import json
import os
import secrets
import socket
import sqlite3
import sys
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from threading import Thread

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import dhan
from .archive import Archive, example_archive
from .costs import amount
from .credential_settings import router as credentials_router
from .evidence import matched
from .monitor import router as monitor_router
from .research import RULE, backtest, simulate
from .vault import encrypt_legacy_receipts, protect, stop_state
from .workspace import active, router

ROOT = Path(__file__).resolve().parents[2]
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
archives = {}
token = secrets.token_urlsafe(32)
app.include_router(credentials_router)
app.include_router(router)
app.include_router(monitor_router)


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.url.path.startswith("/api/") and not secrets.compare_digest(
        request.headers.get("x-tradewise", ""), token
    ):
        return JSONResponse({"detail": "Desktop session required"}, 403)
    bound = (
        dhan.session_credentials.set(dhan.credentials())
        if request.url.path.startswith("/api/")
        else None
    )
    try:
        gated = request.url.path in {
            "/api/" + r
            for r in (
                "replay",
                "backtest",
                "account",
                "credentials-save",
                "credentials-test",
                "catalog",
                "history-fetch",
                "history-csv",
                "restrictions",
                "paid-check",
                "paid-chart",
                "stock-replay",
                "identify-stock",
                "paid-chain",
                "paid-matches",
                "monitor-sync",
                "monitor-plan",
                "monitor-mark",
                "monitor-demo",
            )
        }
        if gated:
            halted, epoch = stop_state()
            if halted:
                return JSONResponse({"detail": "Workspace stopped. Resume to continue."}, 423)
        response = await call_next(request)
        if gated and stop_state() != (False, epoch):
            return JSONResponse(
                {"detail": "Read interrupted by STOP. Refresh after resuming."}, 423
            )
    except (ValueError, TypeError, KeyError, ArithmeticError, IndexError, AttributeError) as exc:
        detail = str(exc)
        for private in dhan.session_credentials.get() or ():
            if private:
                detail = detail.replace(private, "[redacted]")
        return JSONResponse({"detail": f"Check the input. {detail}"}, 422)
    finally:
        if bound is not None:
            dhan.session_credentials.reset(bound)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def register(raw):
    data = Archive.read(raw)
    if len(archives) >= 24 and data.digest not in archives:
        raise ValueError("Session already has 24 charts. Restart to clear imported history.")
    archives[data.digest] = data
    return data.header()


@app.post("/api/example")
def example():
    return register(
        example_archive(json.loads((ROOT / "examples/synthetic-index.json").read_text()))
    )


@app.post("/api/import")
def upload(raw: dict):
    return register(raw)


@app.post("/api/template")
def archive_template():
    return example_archive(json.loads((ROOT / "examples/synthetic-index.json").read_text()))


def selection(args):
    data = archives.get(args["id"])
    if data is None:
        raise ValueError("Reopen the selected archive")
    a, b = args["start"], args["end"]
    if type(a) is not int or type(b) is not int or not 0 <= a <= b < len(data.bars):
        raise ValueError("Choose a valid first and last completed candle")
    spec = data.spec
    binding = args.get("screen")
    if binding is not None:
        c = spec["contract"]
        if (
            any(type(binding[k]) is not int for k in ("first", "last", "minutes"))
            or binding["symbol"].strip().casefold() != c["symbol"].strip().casefold()
            or binding["venue"] != c["venue"]
            or binding["minutes"] != data.minutes
            or not 0 <= binding["first"] <= a <= b <= binding["last"] < len(data.bars)
        ):
            raise ValueError("Range or identity conflicts with the confirmed screen chart")
    budget = args.get("budget")
    if budget is not None:
        if set(budget) != {"capital", "per_trade", "daily_remaining"}:
            raise ValueError("Supply all three paper risk limits")
        spec = {**spec, "budget": {k: str(amount(v, k)) for k, v in budget.items()}}
    return replace(data, spec=spec, bars=data.bars[a : b + 1])


@app.post("/api/replay")
def replay(args: dict):
    data = selection(args)
    cursor = args["cursor"]
    if type(cursor) is not int or not 0 <= cursor < len(data.bars):
        raise ValueError("Replay cursor outside selected range")
    run = simulate(data, cursor)
    bars = [
        {k: b[k] for k in ("time", "open", "high", "low", "close", "volume")}
        if data.candle_known(i)
        else {"time": b["time"], "missing": True}
        for i, b in enumerate(data.bars[: cursor + 1])
    ]
    d = run["history"][-1] if run["history"] else None
    if run["unresolved"] and run["unresolved"] != "Position open at range end":
        d = {"signal": "NO TRADE", "status": "STOP", "reason": run["unresolved"], "forecast": None}
    return {
        "bars": bars,
        "quote_health": (
            "Usable recorded quote"
            if data.quote_ok(cursor)
            and min(data.bars[cursor][k] for k in ("ask_units", "bid_units"))
            >= data.spec["contract"]["lot_size"]
            else "Missing, stale or insufficient depth/volume"
        ),
        "decision": d,
        "net": run["net"],
        "trades": len(run["trades"]),
        "rule": RULE,
    }


@app.post("/api/backtest")
def run_test(args: dict):
    data = selection(args)
    report = backtest(data)
    report["range"] = [data.bars[0]["time"], data.bars[-1]["time"]]
    report["source"] = data.source
    report["synthetic"] = data.synthetic
    report["contract_id"] = data.spec["contract"]["id"]
    report["config"] = data.spec
    report["screen_match"] = args.get("screen")
    source_files = sorted(Path(__file__).parent.glob("*.py"))
    report["engine_sha256"] = hashlib.sha256(
        b"".join(p.read_bytes() for p in source_files)
    ).hexdigest()
    folder = Path(os.environ.get("TRADEWISE_DATA_DIR", str(Path.home() / ".tradewise")))
    folder.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(folder / "research.sqlite") as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY, created TEXT, result TEXT)"
        )
        receipt = db.execute(
            "INSERT INTO runs(created,result) VALUES (?,?)",
            (datetime.now(UTC).isoformat(), protect(json.dumps(report, allow_nan=False).encode())),
        ).lastrowid
    return report | {"receipt": receipt}


@app.post("/api/paid-matches")
def paid_matches(args: dict):
    active()
    data = selection(args)
    if data.synthetic:
        raise ValueError("Choose a recorded chart archive for paid historical matching.")
    dhan.require_paid()
    return matched(data, args["cursor"])


if (ROOT / "dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "dist", html=True), name="desktop")


def serve():
    encrypt_legacy_receipts()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    print(json.dumps({"port": sock.getsockname()[1], "token": token}), flush=True)
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
    if os.getenv("TRADEWISE_DESKTOP_CHILD") == "1":
        def watch_desktop():
            # EOF arrives on normal close and when the parent process dies.
            sys.stdin.buffer.read()
            server.should_exit = True

        Thread(target=watch_desktop, daemon=True).start()
    server.run(sockets=[sock])
