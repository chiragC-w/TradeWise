"""Desktop workspace endpoints. Every broker request is constructed from typed local choices."""

import math
import re
from datetime import UTC, date, datetime, timedelta
from statistics import mean, median, pstdev
from threading import Lock
from time import monotonic, sleep

from fastapi import APIRouter, HTTPException

from . import dhan
from .history import analyze, from_csv, merge, normalize
from .restrictions import evaluate
from .vault import stopped, vault

router = APIRouter(prefix="/api")
catalog = {}
catalog_at = None
master_lock = Lock()
HOLDINGS = "securityId exchange tradingSymbol isin totalQty availableQty t1Qty avgCostPrice"
POSITIONS = "securityId tradingSymbol exchangeSegment productType positionType netQty buyAvg sellAvg realizedProfit unrealizedProfit drvExpiryDate drvOptionType drvStrikePrice"
FUNDS = (
    "availabelBalance availableBalance sodLimit utilizedAmount collateralAmount withdrawableBalance"
)
next_call = {}
rate_lock = Lock()


def active():
    if stopped():
        raise HTTPException(423, "Workspace stopped. Resume to continue.")


def checked_read(method, path, payload=None):
    group = (
        "chain"
        if path.startswith("/optionchain")
        else "quote"
        if path == "/marketfeed/quote"
        else "account"
    )
    with rate_lock:
        delay = next_call.get(group, 0) - monotonic()
        if delay > 0:
            sleep(delay)
        next_call[group] = monotonic() + {"chain": 3.1, "quote": 1.1, "account": 0.22}[group]
    active()
    return dhan.read(method, path, payload)


def subset(row, fields):
    if not isinstance(row, dict):
        raise TypeError("Unexpected broker account response.")
    return {k: row[k] for k in fields.split() if k in row}


def now():
    return datetime.now(UTC).isoformat()


@router.post("/status")
def status():
    with vault() as v:
        return {
            "stopped": v.get("stopped", False),
            "snapshot": v.get("account-" + dhan.scope()),
            "catalog_at": catalog_at,
            "instruments": len(catalog),
        }


@router.post("/stop")
def stop():
    with vault() as v:
        v.set("stopped", True)
        v.set("stop_epoch", v.get("stop_epoch", 0) + 1)
        v.audit("STOP")
    return {"stopped": True}


@router.post("/resume")
def resume():
    with vault() as v:
        v.set("stopped", False)
        v.audit("RESUME")
    return {"stopped": False}


@router.post("/account")
def account():
    active()
    scope = dhan.scope()
    snapshot = {"as_of": now()}
    for field, path, fields in (
        ("cash", "/fundlimit", FUNDS),
        ("holdings", "/holdings", HOLDINGS),
        ("positions", "/positions", POSITIONS),
    ):
        raw = checked_read("GET", path)
        if field == "cash":
            snapshot[field] = subset(raw, fields)
            if not snapshot[field]:
                raise ValueError("Missing balance fields.")
        else:
            if not isinstance(raw, list):
                raise ValueError("Missing account rows.")
            snapshot[field] = [subset(r, fields) for r in raw]
    if scope != dhan.scope():
        raise HTTPException(409, "Account changed. Refresh again.")
    with vault() as v:
        if v.get("stopped", False):
            raise HTTPException(423, "Workspace stopped.")
        v.set("account-" + scope, snapshot)
        v.audit("Account snapshot refreshed")
    return snapshot


@router.post("/catalog")
def refresh_catalog():
    global catalog, catalog_at
    active()
    with master_lock:
        found = dhan.instruments()
        catalog, catalog_at = found, now()
    return {"instruments": len(found), "catalog_at": catalog_at}


@router.post("/symbols")
def symbols(args: dict):
    query = args["query"].strip().casefold()
    found = [
        r
        for r in catalog.values()
        if query in (r["symbol"] + " " + r["name"] + " " + r["id"]).casefold()
    ]
    return {
        "items": sorted(
            found, key=lambda r: (r["symbol"].casefold() != query, r["symbol"], r["venue"])
        )[:60],
        "total": len(found),
        "catalog_at": catalog_at,
    }


@router.post("/identify-stock")
def identify_stock(args: dict):
    active()
    header = " " + " ".join(re.findall(r"[A-Z0-9&-]+", args["header"][:500].upper())) + " "
    venues = {v for v in ("NSE", "BSE") if f" {v} " in header}
    found = []
    for row in catalog.values():
        if venues and row["venue"] not in venues:
            continue
        for label in (row["symbol"], row["name"]):
            name = " ".join(re.findall(r"[A-Z0-9&-]+", label.upper()))
            if len(name) >= 2 and not name.isdigit() and f" {name} " in header:
                found.append(row)
                break
    return {"match": found[0] if len(found) == 1 else None}


def saved_history(rows=None, scope=None):
    key = "fills-" + (scope or dhan.scope())
    with vault() as v:
        stored = v.get(key, [])
        if rows is not None:
            if v.get("stopped", False):
                raise HTTPException(423, "Workspace stopped.")
            stored = merge(stored, rows)
            v.set(key, stored)
            v.audit("History import")
    return analyze(stored)


@router.post("/history")
def history():
    return saved_history()


@router.post("/history-csv")
def history_csv(args: dict):
    active()
    return saved_history(from_csv(args["csv"]))


@router.post("/history-fetch")
def history_fetch(args: dict):
    active()
    start, end = dhan.period(args["start"], args["end"])
    scope = dhan.scope()
    all_rows = []
    seen = set()
    if start == end == datetime.now(dhan.IST).date().isoformat():
        raw = checked_read("GET", "/trades")
        if not isinstance(raw, list):
            raise TypeError("Unexpected Dhan trade book.")
        return saved_history([normalize(r) for r in raw], scope)
    for page in range(100):
        rows = checked_read("GET", f"/trades/{start}/{end}/{page}")
        if not isinstance(rows, list):
            raise TypeError("Dhan returned an unexpected history page.")
        if not rows:
            if scope != dhan.scope():
                raise ValueError("Account changed during import.")
            return saved_history(all_rows, scope)
        batch = [normalize(r) for r in rows]
        ids = {(r["id"], r["segment"], r["time"][:10]) for r in batch}
        if ids <= seen:
            raise ValueError("Repeated history page. Import a smaller range or the statement CSV.")
        seen.update(ids)
        all_rows.extend(batch)
    raise ValueError("History page limit reached. Choose a shorter range.")


def selected(args):
    if not catalog_at or datetime.now(UTC) - datetime.fromisoformat(catalog_at) > timedelta(days=1):
        raise ValueError("Refresh the current instrument list.")
    row = catalog.get(args["key"])
    if row is None or args["chart"].strip().casefold() != row["symbol"].strip().casefold():
        raise ValueError("Selected chart and instrument disagree.")
    return row


@router.post("/paid-check")
def paid_check():
    active()
    return {"paid": dhan.entitlement(), "checked": now()}


@router.post("/restrictions")
def check_restrictions(args: dict):
    active()
    row = selected(args)
    return evaluate(row, args)


def matches(series, start, end):
    keys = ("timestamp", "open", "high", "low", "close")
    if (
        not all(isinstance(series.get(k), list) for k in keys)
        or len({len(series[k]) for k in keys}) != 1
    ):
        raise ValueError("Incomplete Dhan candles.")
    closes, dates = [], []
    for ts, o, h, l, c in zip(*(series[k] for k in keys), strict=True):
        day = datetime.fromtimestamp(ts, dhan.IST).date()
        if not start <= day.isoformat() <= end:
            raise ValueError("Dhan returned a candle outside the requested chart dates.")
        if day >= datetime.now(dhan.IST).date():
            continue
        if (
            dates
            and day <= dates[-1]
            or not all(math.isfinite(x) and x > 0 for x in (o, h, l, c))
            or not l <= min(o, c) <= max(o, c) <= h
        ):
            raise ValueError("Invalid or unordered historical candles.")
        closes.append(c)
        dates.append(day)

    def regime(i):
        moves = [closes[j] / closes[j - 1] - 1 for j in range(i - 9, i + 1)]
        change = closes[i] / closes[i - 10] - 1
        if abs(change) <= pstdev(moves) * math.sqrt(10):
            return "Range-bound"
        return "Trending up" if change > 0 else "Trending down"

    if len(closes) < 11:
        raise ValueError("At least eleven completed sessions are required.")
    current = regime(len(closes) - 1)
    cases = [
        (dates[i].isoformat(), 100 * (closes[i + 1] / closes[i] - 1))
        for i in range(10, len(closes) - 1)
        if regime(i) == current
    ]
    values = [c[1] for c in cases]
    return {
        "regime": current,
        "as_of": dates[-1].isoformat(),
        "first": dates[0].isoformat(),
        "bars": len(closes),
        "cases": len(cases),
        "mean_move_pct": mean(values) if values else None,
        "median_move_pct": median(values) if values else None,
        "worst_move_pct": min(values) if values else None,
        "evidence": "INSUFFICIENT EVIDENCE",
        "decision": "NO TRADE",
        "coverage": "Completed daily underlying candles. Historical option bid/ask, charges and option returns are unavailable.",
    }


@router.post("/paid-chart")
def paid_chart(args: dict):
    candles, start, end, row = daily_history(args)
    return matches(candles, start, end) | {
        "symbol": row["symbol"],
        "venue": row["venue"],
        "source": "Dhan daily candles",
    }


def daily_history(args):
    active()
    row = selected(args)
    start, end = dhan.period(args["start"], args["end"])
    dhan.require_paid()
    segment = "IDX_I" if row["kind"] == "INDEX" else row["venue"] + "_EQ"
    candles = checked_read(
        "POST",
        "/charts/historical",
        {
            "securityId": row["id"],
            "exchangeSegment": segment,
            "instrument": row["kind"],
            "expiryCode": 0,
            "oi": False,
            "fromDate": start,
            "toDate": (date.fromisoformat(end) + timedelta(days=1)).isoformat(),
        },
    )
    return candles, start, end, row


@router.post("/stock-replay")
def stock_replay(args: dict):
    end = datetime.now(dhan.IST).date() - timedelta(days=1)
    candles, start, end_date, _ = daily_history(
        args | {"start": (end - timedelta(days=89)).isoformat(), "end": end.isoformat()}
    )
    keys = ("timestamp", "open", "high", "low", "close", "volume")
    bars = []
    previous = ""
    for ts, o, h, low, c, vol in zip(*(candles[k] for k in keys), strict=True):
        when = datetime.fromtimestamp(ts, dhan.IST)
        day = when.date().isoformat()
        if not start <= day <= end_date or day <= previous:
            raise ValueError("Invalid Dhan session dates.")
        if not all(math.isfinite(x) for x in (o, h, low, c, vol)) or not (
            0 < low <= min(o, c) <= max(o, c) <= h and vol >= 0
        ):
            raise ValueError("Invalid Dhan candle.")
        previous = day
        bars.append(
            {"time": when.isoformat(), "open": o, "high": h, "low": low, "close": c, "volume": vol}
        )
        if len(bars) >= 11:
            history = {k: candles[k][: len(bars)] for k in keys}
            summary = matches(history, start, end_date)
            move = summary["median_move_pct"]
            bars[-1].update(
                cases=summary["cases"],
                projection=c * (1 + move / 100) if move is not None else None,
            )
    if not bars:
        raise ValueError("No daily history returned for this stock.")
    return {"bars": bars}


@router.post("/paid-chain")
def paid_chain(args: dict):
    active()
    row = selected(args)
    if not row["options"]:
        raise ValueError("No listed options for this instrument.")
    dhan.require_paid()
    segment = "IDX_I" if row["kind"] == "INDEX" else row["venue"] + "_EQ"
    params = {"UnderlyingScrip": int(row["id"]), "UnderlyingSeg": segment}
    quote = checked_read("POST", "/marketfeed/quote", {segment: [int(row["id"])]})
    expiries = checked_read("POST", "/optionchain/expirylist", params)["data"]
    if not expiries:
        raise ValueError("No expiry returned.")
    expiry = min(x for x in expiries if x >= datetime.now(dhan.IST).date().isoformat())
    chain = checked_read("POST", "/optionchain", params | {"Expiry": expiry})["data"]
    spot = chain["last_price"]
    rows = []
    for strike, sides in sorted(chain["oc"].items(), key=lambda p: abs(float(p[0]) - spot))[:5]:
        for right in ("ce", "pe"):
            if right in sides:
                rows.append(
                    {
                        "strike": strike,
                        "right": right,
                        **subset(
                            sides[right],
                            "top_bid_price top_ask_price top_bid_quantity top_ask_quantity oi volume implied_volatility",
                        ),
                    }
                )
    quoted = subset(quote["data"][segment][str(row["id"])], "last_price last_trade_time")
    warnings = []
    if quoted.get("last_price") != spot:
        warnings.append("Underlying quote and chain spot disagree.")
    if not quoted.get("last_trade_time"):
        warnings.append("Underlying trade timestamp unavailable.")
    warnings.append("Exchange timestamps for individual chain legs are unverified.")
    return {
        "received": now(),
        "expiry": expiry,
        "spot": spot,
        "rows": rows,
        "quote": quoted,
        "health": warnings,
        "decision": "NO TRADE",
        "reason": "Liquidity, exchange restrictions and available risk capacity require verification.",
    }
