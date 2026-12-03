"""Identify dated exchange restrictions in locally supplied official CSV exports."""

import csv
import http.client
import io
import json
import re
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

from .dhan import IST


def clean(text):
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def records(content, symbol_columns):
    lines = list(csv.reader(io.StringIO(content.lstrip("\ufeff"))))
    for i, cells in enumerate(lines[:8]):
        fields = [clean(k) for k in cells]
        if symbol_columns.intersection(fields):
            return [dict(zip(fields, row)) for row in lines[i + 1 :] if any(x.strip() for x in row)]
    raise ValueError("The report needs an exchange symbol or scrip-code column.")


def parse_date(s):
    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d-%b-%y", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            pass
    raise ValueError("Unrecognised report date. Supply an official dated report.")


def published_ban(content, symbol, today):
    lines = list(csv.reader(io.StringIO(content.lstrip("\ufeff"))))
    if not lines or not lines[0]:
        raise ValueError("Empty ban report.")
    header = re.fullmatch(
        r"Securities in Ban For Trade Date (\d{1,2}-[a-z]{3}-\d{4}):?", lines[0][0].strip(), re.IGNORECASE
    )
    if not header:
        raise ValueError("Unrecognised ban report heading.")
    effective = parse_date(header[1])
    symbols = set()
    for line in lines[1:]:
        if not line or not any(c.strip() for c in line):
            continue
        if len(line) < 2 or not line[0].strip().isdigit() or not line[1].strip():
            raise ValueError("Unrecognised ban report row.")
        symbols.add(line[1].strip().upper())
    found = symbol.upper() in symbols
    finding = "BANNED" if found else "Absent from published list"
    if effective != today:
        return f"Unverified for today. Report effective {effective.isoformat()} · {finding}."
    return f"{finding} · {effective.isoformat()}"


def public_read(path, corporate=False):
    host = "www.nseindia.com" if corporate else "archives.nseindia.com"
    conn = http.client.HTTPSConnection(host, timeout=6)
    try:
        conn.request("GET", path, headers={"Accept": "application/json,text/csv"})
        resp = conn.getresponse()
        if resp.status != 200:
            raise ValueError("Exchange report unavailable.")
        data = resp.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError("Exchange response too large.")
        return data.decode("utf-8-sig")
    finally:
        conn.close()


def evaluate(row, args):
    today = datetime.now(IST).date()
    result = {
        "symbol": row["symbol"],
        "venue": row["venue"],
        "ban": "Unverified",
        "actions": "Unverified",
        "events": [],
        "decision": "NO TRADE",
    }
    cols = {"symbol", "securitycode", "scripcode", "securityid"}
    ids = {str(row["id"]), row["symbol"].upper()}

    def match(r):
        return any(r.get(col, "").strip().upper() in ids for col in cols)

    if args.get("ban"):
        # A master or an undated list cannot establish today's restriction.
        m = re.fullmatch(r"fo_secban_(\d{8})\.csv", args.get("ban_name", ""), re.IGNORECASE)
        if row["venue"] != "NSE":
            raise ValueError("This F&O ban file covers NSE only.")
        if args["ban"].lstrip("\ufeff").lower().startswith("securities in ban for trade date "):
            result["ban"] = published_ban(args["ban"], row["symbol"], today)
        else:
            if not m or datetime.strptime(m[1], "%d%m%Y").date() != today:
                raise ValueError("Select today's fo_secban_DDMMYYYY.csv for the active session.")
            rows = records(args["ban"], cols)
            result["ban"] = (
                "BANNED" if any(match(r) for r in rows) else "Absent from supplied dated list"
            )
    elif args.get("fetch") and row["venue"] == "NSE":
        try:
            result["ban"] = published_ban(
                public_read("/content/fo/fo_secban.csv"), row["symbol"], today
            )
        except (ValueError, OSError, http.client.HTTPException):
            result["ban"] = "Unverified. NSE ban report unavailable or unrecognised."
    if args.get("actions"):
        if date.fromisoformat(args["actions_as_of"]) != today:
            raise ValueError("Use a corporate-action export obtained today.")
        rows = records(args["actions"], cols)
        for r in rows:
            if match(r):
                ex = parse_date(r.get("exdate", ""))
                if today <= ex <= today + timedelta(days=30):
                    result["events"].append(
                        {
                            "ex_date": ex.isoformat(),
                            "purpose": r.get("purpose") or r.get("subject") or "See filing",
                        }
                    )
        result["actions"] = (
            "Event in next 30 days" if result["events"] else "No matching event in supplied rows"
        )
    elif args.get("fetch") and row["venue"] == "NSE" and row.get("kind") == "EQUITY":
        query = urlencode(
            {
                "index": "equities",
                "symbol": row["symbol"],
                "from_date": today.strftime("%d-%m-%Y"),
                "to_date": (today + timedelta(days=30)).strftime("%d-%m-%Y"),
            }
        )
        try:
            data = json.loads(public_read("/api/corporates-corporateActions?" + query, True))
            if not isinstance(data, list):
                raise TypeError("Unexpected corporate report.")
            events = []
            for r in data:
                if str(r["symbol"]).casefold() == row["symbol"].casefold():
                    ex = parse_date(r["exDate"])
                    if today <= ex <= today + timedelta(days=30):
                        events.append({"ex_date": ex.isoformat(), "purpose": r["subject"]})
            result["events"] = events
            result["actions"] = (
                "Event in next 30 days" if events else "No matching event returned by NSE"
            )
        except (ValueError, KeyError, TypeError, OSError, http.client.HTTPException):
            result["actions"] = "Unverified. Import today's official corporate-action export."
    return result
