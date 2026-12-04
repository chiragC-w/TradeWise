"""Private, fixed-target read transport. No broker SDK, URL input or redirect handling."""

import csv
import hashlib
import http.client
import io
import json
import os
import re
from contextvars import ContextVar
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

from dotenv import dotenv_values
from fastapi import HTTPException

TOKEN_REJECTED = "Dhan rejected the token. Renew it in Dhan, then open Account and select Save & Test."
IST = timezone(timedelta(hours=5, minutes=30))
MASTER = "/api-data/api-scrip-master-detailed.csv"
READS = {"/profile", "/holdings", "/positions", "/fundlimit", "/trades"}
CALCULATIONS = {
    "/optionchain",
    "/optionchain/expirylist",
    "/charts/historical",
    "/marketfeed/quote",
}


session_credentials = ContextVar("dhan_credentials", default=None)


ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


def credentials():
    if session_credentials.get() is not None:
        return session_credentials.get()
    values = dotenv_values(ENV_PATH, interpolate=False, encoding="utf-8-sig")
    return tuple(
        values.get(k, os.environ.get(k, "")) or "" for k in ("DHAN_CLIENT_ID", "DHAN_ACCESS_TOKEN")
    )


def scope():
    client, _ = credentials()
    return hashlib.sha256(client.encode()).hexdigest() if client else "offline"


def exchange(host, method, path, headers, body, limit):
    conn = http.client.HTTPSConnection(host, timeout=20)
    try:
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        if resp.status != 200:
            messages = {
                401: TOKEN_REJECTED,
                403: "Dhan denied this read.",
                429: "Dhan rate limit reached. Wait before refreshing.",
            }
            raise HTTPException(503, messages.get(resp.status, "Dhan read unavailable."))
        raw = resp.read(limit + 1)
        if len(raw) > limit:
            raise HTTPException(502, "Dhan response exceeded the local size limit.")
        return raw
    except (OSError, http.client.HTTPException, UnicodeError, ValueError):
        raise HTTPException(503, "Could not complete the Dhan connection.") from None
    finally:
        conn.close()


def read(method, path, payload=None):
    history = re.fullmatch(r"/trades/\d{4}-\d{2}-\d{2}/\d{4}-\d{2}-\d{2}/\d{1,3}", path)
    if not (
        (method == "GET" and payload is None and (path in READS or history))
        or (method == "POST" and path in CALCULATIONS and isinstance(payload, dict))
    ):
        raise HTTPException(403, "Unlisted broker operation blocked.")
    client, token = credentials()
    if not client or not token:
        raise HTTPException(409, "Offline mode. Open Account and enter your Dhan credentials, or use Chart replay offline.")
    raw = exchange(
        "api.dhan.co",
        method,
        "/v2" + path,
        {"access-token": token, "client-id": client, "Content-Type": "application/json"},
        json.dumps(payload) if payload is not None else None,
        12_000_000,
    )
    try:
        result = json.loads(raw)
    except (ValueError, UnicodeError):
        raise HTTPException(502, "Unexpected Dhan response format.") from None
    rows = result if isinstance(result, list) else [result]
    if any(
        isinstance(r, dict)
        and any(k in r and str(r[k]) != client for k in ("clientId", "dhanClientId"))
        for r in rows
    ):
        raise HTTPException(403, "Broker response belongs to another account.")
    return result


def expiry(value):
    try:
        t = datetime.fromisoformat(str(value))
        return t if t.tzinfo else t.replace(tzinfo=IST)
    except ValueError:
        try:
            return datetime.strptime(str(value), "%d/%m/%Y %H:%M").replace(tzinfo=IST)
        except ValueError:
            return datetime.min.replace(tzinfo=UTC)


def entitlement():
    profile = read("GET", "/profile")
    client, _ = credentials()
    if not isinstance(profile, dict) or str(profile.get("dhanClientId", "")) != client:
        raise HTTPException(403, "Dhan profile identity could not be verified.")
    now = datetime.now(UTC)
    return (
        str(profile.get("dataPlan", "")).lower() == "active"
        and min(expiry(profile.get("tokenValidity")), expiry(profile.get("dataValidity"))) > now
    )


def require_paid():
    if not entitlement():
        raise HTTPException(
            403, "Paid chart research requires a verified active Dhan data subscription."
        )


def period(start, end):
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    if not 0 <= (b - a).days <= 90 or b > datetime.now(IST).date():
        raise ValueError(
            "Choose an ordered range of up to 91 calendar dates ending today or earlier."
        )
    return a.isoformat(), b.isoformat()


def instruments():
    raw = exchange("images.dhan.co", "GET", MASTER, {}, None, 120_000_000)
    with io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8-sig") as stream:
        rows = csv.DictReader(stream)
        if not {"EXCH_ID", "SECURITY_ID", "UNDERLYING_SECURITY_ID", "INSTRUMENT"} <= set(
            rows.fieldnames or []
        ):
            raise ValueError("Dhan instrument columns changed.")
        options, stocks = set(), {}
        today = datetime.now(IST).date().isoformat()
        for row in rows:
            venue, kind = row["EXCH_ID"], row["INSTRUMENT"]
            if venue not in {"NSE", "BSE"}:
                continue
            if kind in {"OPTSTK", "OPTIDX"}:
                try:
                    maturity = date.fromisoformat(row["SM_EXPIRY_DATE"][:10]).isoformat()
                except ValueError:
                    continue
                if maturity >= today:
                    options.add((venue, row["UNDERLYING_SECURITY_ID"]))
            if kind not in {"EQUITY", "INDEX"}:
                continue
            key = (venue, row["SECURITY_ID"])
            stocks[key] = {
                "venue": venue,
                "id": key[1],
                "symbol": row.get("UNDERLYING_SYMBOL") or row["SYMBOL_NAME"],
                "name": row["DISPLAY_NAME"],
                "kind": kind,
            }
    if not stocks:
        raise ValueError("Instrument master contains no supported stocks or indices.")
    return {v["venue"] + ":" + v["id"]: v | {"options": k in options} for k, v in stocks.items()}
