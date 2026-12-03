"""Execution ledger. FIFO assumes the imported period begins flat for each product/contract."""

import csv
import io
from collections import defaultdict, deque
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from .dhan import IST

COSTS = (
    "sebiTax",
    "stt",
    "brokerageCharges",
    "serviceTax",
    "exchangeTransactionCharges",
    "stampDuty",
)
GROUPS = (
    "stock",
    "option",
    "setup",
    "entry hour IST",
    "weekday",
    "days to expiry",
    "holding minutes",
    "entry units",
)


def number(value, *, positive=False):
    try:
        n = Decimal(str(value))
    except (ValueError, InvalidOperation):
        raise ValueError("Supply a decimal number.") from None
    if not n.is_finite() or n < 0 or (positive and n == 0) or n > 10**15:
        raise ValueError("Number outside the supported range.")
    return n


def stamp(value):
    t = datetime.fromisoformat(value)
    return (t if t.tzinfo else t.replace(tzinfo=IST)).astimezone(IST)


def normalize(row):
    dhan = "exchangeTradeId" in row
    if dhan:
        charge = (
            sum(number(row[k]) for k in COSTS)
            if all(row.get(k) not in (None, "") for k in COSTS)
            else ""
        )
        row = {
            "id": row["exchangeTradeId"],
            "segment": row["exchangeSegment"],
            "product": row["productType"],
            "contract": row["securityId"],
            "symbol": row.get("customSymbol") or row["securityId"],
            "stock": row.get("underlyingSymbol"),
            "time": row["exchangeTime"],
            "side": row["transactionType"],
            "units": row["tradedQuantity"],
            "price": row["tradedPrice"],
            "charges": charge,
            "right": row.get("drvOptionType"),
            "expiry": row.get("drvExpiryDate"),
        }
    r = {
        k: str(row.get(k) or "").strip()
        for k in (
            "id",
            "segment",
            "product",
            "contract",
            "symbol",
            "stock",
            "right",
            "expiry",
            "setup",
            "side",
            "planned_exit",
            "target",
            "day_limit",
            "cooldown_minutes",
        )
    }
    if not all(r[k] for k in ("id", "segment", "contract", "symbol", "product")):
        raise ValueError("Each execution needs an ID, segment, product, contract and symbol.")
    r["side"] = r["side"].upper()
    if r["side"] not in {"BUY", "SELL"}:
        raise ValueError("Side must be BUY or SELL.")
    r["time"] = stamp(row["time"]).isoformat()
    units = number(row["units"], positive=True)
    if units != units.to_integral_value():
        raise ValueError("Quantity must be whole units.")
    r["units"], r["price"] = int(units), str(number(row["price"], positive=True).normalize())
    r["charges"] = (
        None if row.get("charges") in (None, "") else str(number(row["charges"]).normalize())
    )
    if r["expiry"] in ("NA", "0001-01-01"):
        r["expiry"] = ""
    if r["expiry"]:
        r["expiry"] = date.fromisoformat(r["expiry"][:10]).isoformat()
    if r["planned_exit"]:
        r["planned_exit"] = stamp(r["planned_exit"]).isoformat()
    for k in ("day_limit", "cooldown_minutes", "target"):
        if r[k]:
            r[k] = str(number(r[k], positive=True))
    return r


def from_csv(content):
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    rows = list(reader)
    if not rows or len(rows) > 50000:
        raise ValueError("Choose a CSV with 1 to 50,000 executions.")
    return [normalize(r) for r in rows]


def merge(old, incoming):
    def key(r):
        return (r["segment"], r["time"][:10], r["id"])

    indexed = {key(r): r for r in old}
    optional = {
        "charges",
        "stock",
        "right",
        "expiry",
        "setup",
        "planned_exit",
        "target",
        "day_limit",
        "cooldown_minutes",
    }
    for r in incoming:
        k = key(r)
        if k not in indexed:
            indexed[k] = r
            continue
        combined = indexed[k].copy()
        for field, value in r.items():
            if field in optional and value in (None, ""):
                continue
            if field in optional and combined[field] in (None, ""):
                combined[field] = value
            elif combined[field] != value:
                raise ValueError(
                    "Conflicting versions of an execution. Reconcile the source statement."
                )
        indexed[k] = combined
    return sorted(indexed.values(), key=lambda r: (r["time"], r["id"]))


def analyze(rows):
    books, entries, last_loss = defaultdict(deque), defaultdict(int), {}
    groups = {g: {} for g in GROUPS}
    flags = {
        k: {"eligible": 0, "cases": 0, "examples": []}
        for k in (
            "Entries above daily limit",
            "Re-entry inside loss cooldown",
            "Added at a worse unrealised P&L",
            "Exit after planned time",
            "Profitable exit before price target",
        )
    }

    def observe(name, hit, r):
        f = flags[name]
        f["eligible"] += 1
        if hit:
            f["cases"] += 1
            if len(f["examples"]) < 5:
                f["examples"].append(r["symbol"] + " · " + r["time"])

    gross_total = net_total = Decimal(0)
    matches = unknown = 0
    for r in rows:
        book = books[(r["segment"], r["product"], r["contract"])]
        left = r["units"]
        p, t = Decimal(r["price"]), stamp(r["time"])
        sign = 1 if r["side"] == "BUY" else -1
        while left and book and book[0][0]["side"] != r["side"]:
            e, remaining = book[0]
            qty = min(left, remaining)
            gross = -sign * (p - Decimal(e["price"])) * qty
            net = None
            if None not in (e["charges"], r["charges"]):
                net = gross - qty * (
                    Decimal(e["charges"]) / e["units"] + Decimal(r["charges"]) / r["units"]
                )
                net_total += net
                if net < 0:
                    last_loss[t.date()] = t
            else:
                unknown += 1
            gross_total += gross
            matches += 1
            et = stamp(e["time"])
            vals = (
                e["stock"] or (e["symbol"] if e["right"] in ("", "NA") else "Unknown"),
                e["right"] or "Unknown",
                e["setup"] or "Unknown",
                et.strftime("%H:00"),
                et.strftime("%A"),
                (date.fromisoformat(e["expiry"]) - et.date()).days if e["expiry"] else "Unknown",
                int((t - et).total_seconds() // 60),
                e["units"],
            )
            for g, val in zip(GROUPS, vals, strict=True):
                acc = groups[g].setdefault(
                    str(val), {"matches": 0, "missing_costs": 0, "net": Decimal(0)}
                )
                acc["matches"] += 1
                if net is None:
                    acc["missing_costs"] += 1
                else:
                    acc["net"] += net
            if e["planned_exit"]:
                observe("Exit after planned time", t > stamp(e["planned_exit"]), r)
            if e["target"] and net is not None and net > 0:
                observe(
                    "Profitable exit before price target", sign * (p - Decimal(e["target"])) > 0, r
                )
            left -= qty
            book[0][1] -= qty
            if not book[0][1]:
                book.popleft()
        if left:
            entries[t.date()] += 1
            if r["day_limit"]:
                observe("Entries above daily limit", entries[t.date()] > Decimal(r["day_limit"]), r)
            if r["cooldown_minutes"] and t.date() in last_loss:
                elapsed = (t - last_loss[t.date()]).total_seconds() / 60
                observe("Re-entry inside loss cooldown", elapsed < float(r["cooldown_minutes"]), r)
            if book:
                average = sum(Decimal(e["price"]) * q for e, q in book) / sum(q for _, q in book)
                observe("Added at a worse unrealised P&L", sign * (p - average) < 0, r)
            book.append([r, left])
    for cells in groups.values():
        for cell in cells.values():
            cell["net"] = None if cell["missing_costs"] else round(float(cell["net"]), 2)
    return {
        "fills": len(rows),
        "matches": matches,
        "missing_costs": unknown,
        "gross": round(float(gross_total), 2),
        "net": None if unknown else round(float(net_total), 2),
        "open_units": sum(q for book in books.values() for _, q in book),
        "groups": groups,
        "flags": flags,
    }
