"""Read-only lifecycle and exit-plan monitor for Dhan's net option positions."""

from datetime import UTC, date, datetime, timedelta
from threading import Lock
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException

from . import dhan
from .history import number
from .vault import stop_state, vault
from .workspace import checked_read

router = APIRouter(prefix="/api")
lock = Lock()
MAX_AGE = 30
ALERT_PRIORITY = {"Review expiry": 1, "Target reached": 2, "Stop reached": 3, "Time exit due": 4}


def clock():
    return datetime.now(UTC)


def empty():
    return {"open": {}, "events": [], "as_of": None}


def event(state, row, at, reason):
    state["events"].append(
        {
            "time": at.isoformat(),
            "symbol": row["symbol"],
            "reason": reason,
            "qty": row["qty"],
            "position_id": row["id"],
            "plan": row["plan"],
            "trigger": row["trigger"],
            "active_alert": row.get("active_alert"),
        }
    )
    state["events"] = state["events"][-200:]


def units(value):
    if isinstance(value, bool) or value is None or int(value) != float(value):
        raise ValueError("Incomplete broker quantity. Refresh positions.")
    return int(value)


def reconcile(state, positions, at, *, new_id=uuid4):
    if not isinstance(positions, list):
        raise TypeError("Incomplete broker position snapshot.")
    seen = set()
    open_keys = set()
    for p in positions:
        segment = p["exchangeSegment"]
        if segment not in ("NSE_FNO", "BSE_FNO"):
            continue
        qty = units(p["netQty"])
        security = str(p["securityId"])
        product = p["productType"]
        if (
            not security.isascii()
            or not security.isdigit()
            or not product
            or not p["tradingSymbol"]
        ):
            raise ValueError("Incomplete broker instrument identity.")
        key = f"{segment}/{product}/{security}"
        if key in seen:
            raise ValueError("Conflicting duplicate position in broker snapshot.")
        seen.add(key)
        if not qty:
            continue
        right = p["drvOptionType"]
        if right in ("NA", "XX") and key not in state["open"]:
            continue
        if right not in ("CALL", "PUT", "CE", "PE"):
            raise ValueError("Unknown derivative type. Verify broker positions.")
        open_keys.add(key)
        entry = float(number(p["costPrice"])) if p.get("costPrice") is not None else None
        counts = [
            units(p[k]) if p.get(k) is not None else None for k in ("dayBuyQty", "daySellQty")
        ]
        if any(value is not None and value < 0 for value in counts):
            raise ValueError("Negative broker execution totals. Refresh positions.")
        expiry = date.fromisoformat(p["drvExpiryDate"][:10]).isoformat()
        session = at.astimezone(dhan.IST).date().isoformat()
        row = state["open"].get(key)
        new = True
        if row:
            change = qty - row["qty"]
            expected = [max(change, 0), max(-change, 0)]
            same_flow = (
                None not in counts + row["counts"]
                and [x - y for x, y in zip(counts, row["counts"], strict=True)] == expected
            )
            new = (
                row["session"] != session
                or qty * row["qty"] <= 0
                or abs(qty) > abs(row["qty"])
                or row["entry"] != entry
                or row["symbol"] != p["tradingSymbol"]
                or row["expiry"] != expiry
                or (
                    not same_flow
                    and (change != 0 or row["plan"] is not None or counts != row["counts"])
                )
            )
            if new:
                event(
                    state, row, at, "Exposure or execution history changed. Previous plan retired."
                )
            elif change:
                row["qty"] = qty
                event(state, row, at, "Partial exit observed")
        if new:
            row = {
                "id": new_id().hex,
                "symbol": p["tradingSymbol"],
                "security": security,
                "segment": segment,
                "product": product,
                "expiry": expiry,
                "entry": entry,
                "session": session,
                "plan": None,
                "trigger": None,
                "mark": None,
                "qty": qty,
                "advice": "Set exit plan",
            }
            state["open"][key] = row
            event(state, row, at, "Open position observed")
        row.update(qty=qty, counts=counts)
    for key in state["open"].keys() - open_keys:
        removed = state["open"].pop(key)
        removed["qty"] = 0
        event(state, removed, at, "Closed in broker positions")
    state["as_of"] = at.isoformat()


def attach(row, args, at):
    if row["plan"]:
        raise HTTPException(409, "An exit plan is already active for this position.")
    if not row["entry"] or None in row["counts"]:
        raise ValueError("A verified broker cost basis and execution quantities are required.")
    stop = float(number(args["stop"], positive=True))
    target = float(number(args["target"], positive=True))
    reference = row["entry"]
    if not (stop < reference < target if row["qty"] > 0 else target < reference < stop):
        raise ValueError("For longs use stop < cost < target. For shorts use target < cost < stop.")
    deadline = datetime.fromisoformat(args["exit_at"])
    if (
        deadline.tzinfo is None
        or deadline <= at
        or deadline.astimezone(dhan.IST).date() > date.fromisoformat(row["expiry"])
    ):
        raise ValueError("Choose a future time with timezone on or before contract expiry.")
    if (
        row["product"] == "INTRADAY"
        and deadline.astimezone(dhan.IST).date() != at.astimezone(dhan.IST).date()
    ):
        raise ValueError("For an intraday position, choose an exit during today's session.")
    row["plan"] = {
        "stop": stop,
        "target": target,
        "exit_at": deadline.isoformat(),
        "created": at.isoformat(),
    }
    row["mark"] = None


def evaluate(row, price, observed, at, source):
    row["mark"] = None
    row["quality_note"] = None
    plan = row["plan"]
    if price is not None and observed is not None and observed.tzinfo is not None:
        age = (at - observed).total_seconds()
        if 0 <= age <= MAX_AGE and (
            not plan or observed >= datetime.fromisoformat(plan["created"])
        ):
            mark = float(number(price, positive=True))
            last = row.get("last_observation")
            if last and observed < datetime.fromisoformat(last["time"]):
                row["quality_note"] = "Out-of-order observation. Confirm a newer exchange trade."
            elif (
                last and observed == datetime.fromisoformat(last["time"]) and mark != last["price"]
            ):
                row["quality_note"] = (
                    "Prices disagree at the same source time. Confirm a newer trade."
                )
                row["conflict_at"] = observed.isoformat()
            elif not row.get("conflict_at") or observed > datetime.fromisoformat(
                row["conflict_at"]
            ):
                row["mark"] = {"price": mark, "time": observed.isoformat(), "source": source}
                row["last_observation"] = row["mark"]
    today = at.astimezone(dhan.IST).date()
    if not plan:
        row["advice"] = (
            "Review expiry" if today >= date.fromisoformat(row["expiry"]) else "Set exit plan"
        )
        return
    reason = None
    if at >= datetime.fromisoformat(plan["exit_at"]):
        reason = "Time exit due"
    elif row["mark"]:
        sign = 1 if row["qty"] > 0 else -1
        if sign * (row["mark"]["price"] - plan["stop"]) <= 0:
            reason = "Stop reached"
        elif sign * (row["mark"]["price"] - plan["target"]) >= 0:
            reason = "Target reached"
    if reason is None and today >= date.fromisoformat(row["expiry"]):
        reason = "Review expiry"
    active = row.get("active_alert") or row["trigger"]
    if reason and (active is None or ALERT_PRIORITY[reason] > ALERT_PRIORITY[active["reason"]]):
        active = {"reason": reason, "time": at.isoformat(), "observation": row["mark"]}
        row["trigger"] = row["trigger"] or active
    row["active_alert"] = active
    row["advice"] = active["reason"] if active else ("Monitor" if row["mark"] else "Check price")


def snapshot(state, warning=None):
    return {
        "positions": list(state["open"].values()),
        "events": state["events"][-20:][::-1],
        "as_of": state["as_of"],
        "warning": warning,
        "max_age": MAX_AGE,
    }


def checked_epoch():
    halted, epoch = stop_state()
    if halted:
        raise HTTPException(423, "Workspace stopped.")
    return epoch


def verify(v, epoch):
    if v.get("stopped", False) or epoch != v.get("stop_epoch", 0):
        raise HTTPException(423, "Monitor interrupted by STOP.")


def key():
    return "monitor-" + dhan.scope()


def price_from_feed(raw, row):
    try:
        item = raw["data"][row["segment"]][row["security"]]
        observed = datetime.strptime(item["last_trade_time"], "%d/%m/%Y %H:%M:%S").replace(
            tzinfo=dhan.IST
        )
        return float(number(item["last_price"], positive=True)), observed
    except (TypeError, KeyError, ValueError):
        return None, None


@router.post("/monitor-sync")
def sync(args: dict):
    with lock:
        epoch = checked_epoch()
        account = key()
        read_at = clock()
        raw = checked_read("GET", "/positions")
        with vault() as v:
            state = v.get(account, empty())
        reconcile(state, raw, read_at)
        feed = {}
        warning = None
        paid = args.get("paid") is True
        if paid and state["open"]:
            try:
                dhan.require_paid()
                ids = {}
                for row in state["open"].values():
                    ids.setdefault(row["segment"], set()).add(int(row["security"]))
                feed = checked_read(
                    "POST", "/marketfeed/quote", {s: sorted(keys) for s, keys in ids.items()}
                )
            except HTTPException as exc:
                warning = str(exc.detail)
        at = clock()
        if not 0 <= (at - read_at).total_seconds() <= MAX_AGE:
            raise HTTPException(503, "Position snapshot expired during refresh. Refresh again.")
        for row in state["open"].values():
            old = row["advice"]
            if paid:
                price, t = price_from_feed(feed, row)
                source = "Dhan last trade"
            else:
                manual = (
                    row["mark"]
                    if (row["mark"] or {}).get("source") == "Manual last trade"
                    else None
                )
                price, t = (
                    (manual["price"], datetime.fromisoformat(manual["time"]))
                    if manual
                    else (None, None)
                )
                source = "Manual last trade"
            evaluate(row, price, t, at, source)
            if row["trigger"] and row["advice"] != old:
                event(state, row, at, row["advice"])
        with vault() as v:
            verify(v, epoch)
            v.set(account, state)
        return snapshot(state, warning)


def update(args, *, plan):
    with lock:
        epoch = checked_epoch()
        with vault() as v:
            verify(v, epoch)
            account = key()
            state = v.get(account, empty())
            at = clock()
            row = next((r for r in state["open"].values() if r["id"] == args["id"]), None)
            if (
                row is None
                or not 0 <= (at - datetime.fromisoformat(state["as_of"])).total_seconds() <= MAX_AGE
            ):
                raise HTTPException(
                    409, "Position changed or snapshot expired. Refresh positions first."
                )
            if plan:
                attach(row, args, at)
                evaluate(row, None, None, at, "")
                event(state, row, at, "Exit plan saved")
            else:
                observed = datetime.fromisoformat(args["observed_at"])
                if observed.tzinfo is None or not 0 <= (at - observed).total_seconds() <= MAX_AGE:
                    raise ValueError(
                        "Supply the trade time shown on the source, within the last 30 seconds."
                    )
                if row["plan"] and observed < datetime.fromisoformat(row["plan"]["created"]):
                    raise ValueError("Use a trade observed after the plan was saved.")
                if row["mark"] and observed < datetime.fromisoformat(row["mark"]["time"]):
                    raise ValueError("Reading predates the latest observation.")
                old = row["advice"]
                evaluate(row, args["price"], observed, at, "Manual last trade")
                if row["trigger"] and row["advice"] != old:
                    event(state, row, at, row["advice"])
            v.set(account, state)
            return snapshot(state)


@router.post("/monitor-plan")
def save_plan(args: dict):
    return update(args, plan=True)


@router.post("/monitor-mark")
def manual_mark(args: dict):
    return update(args, plan=False)


@router.post("/monitor-demo")
def demo(args: dict):
    """Replay a fixed example through the same rules without reading or writing an account."""
    step = args.get("step", 0)
    if type(step) is not int or not 0 <= step <= 4:
        raise ValueError("Choose a walkthrough step from 0 to 4.")
    start = datetime(2026, 1, 5, 5, 0, tzinfo=UTC)
    state = empty()
    p = {
        "exchangeSegment": "NSE_FNO",
        "securityId": "1",
        "productType": "INTRADAY",
        "tradingSymbol": "EXAMPLE CALL",
        "drvOptionType": "CALL",
        "drvExpiryDate": "2026-01-29",
        "costPrice": 100,
        "netQty": 10,
        "dayBuyQty": 10,
        "daySellQty": 0,
    }
    for i, (qty, price) in enumerate(((10, 100), (10, 103), (6, 101), (6, 94), (0, None))):
        at = start + timedelta(minutes=i)
        # Every walkthrough step reconstructs the same single synthetic position.
        reconcile(state, [p | {"netQty": qty, "daySellQty": 10 - qty}], at, new_id=lambda: UUID(int=1))
        for row in state["open"].values():
            if not row["plan"]:
                attach(
                    row,
                    {
                        "stop": 95,
                        "target": 110,
                        "exit_at": (start + timedelta(hours=1)).isoformat(),
                    },
                    at,
                )
            evaluate(row, price, at, at, "Synthetic last trade")
            if row["trigger"]:
                event(state, row, at, row["advice"])
        if i == step:
            break
    return snapshot(state)
