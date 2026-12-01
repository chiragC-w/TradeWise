"""Local account settings. Only connection status leaves these handlers."""

import io
import os
import tempfile
from datetime import UTC, datetime
from threading import Lock

from dotenv.parser import parse_stream
from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from . import dhan
from .workspace import active, checked_read

router = APIRouter(prefix="/api")
lock = Lock()
KEYS = ("DHAN_CLIENT_ID", "DHAN_ACCESS_TOKEN")


def status(pair, state=None):
    client, token = pair
    return {
        "configured": bool(client and token),
        "client": ("****" + client[-4:] if len(client) > 4 else "****") if client else "",
        "status": state or ("configured" if client and token else "offline"),
    }


@router.get("/credentials-status")
def credential_status():
    return status(dhan.credentials())


def persist(pair):
    path = dhan.ENV_PATH
    temp = None
    try:
        try:
            raw = path.read_bytes()
            original = raw.decode("utf-8-sig")
        except FileNotFoundError:
            raw = b""
            original = ""
        parts = []
        for binding in parse_stream(io.StringIO(original)):
            if binding.error:
                raise HTTPException(
                    409, "Settings file has an unreadable line. Correct it and retry."
                )
            line = binding.original.string
            if binding.key in KEYS:
                # The parser includes preceding empty lines with the binding.
                parts.append(line[: len(line) - len(line.lstrip("\r\n"))])
            else:
                parts.append(line)
        ending = "\r\n" if "\r\n" in original else "\n"
        content = "".join(parts)
        if content and not content.endswith(("\r", "\n")):
            content += ending
        for key, value in zip(KEYS, pair, strict=True):
            content += f"{key}={value}{ending}"
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = stream.name
            stream.write(
                content.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")
            )
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    except (OSError, UnicodeError):
        raise HTTPException(
            503, "Could not update local settings. Check folder access and retry."
        ) from None
    finally:
        if temp and os.path.exists(temp):
            os.unlink(temp)


def probe(pair):
    if not all(pair):
        return status(pair)
    bound = dhan.session_credentials.set(pair)
    try:
        profile = checked_read("GET", "/profile")
        if not isinstance(profile, dict) or str(profile.get("dhanClientId", "")) != pair[0]:
            return status(pair, "rejected")
        if "tokenValidity" in profile and dhan.expiry(profile["tokenValidity"]) <= datetime.now(
            UTC
        ):
            return status(pair, "expired")
        return status(pair, "connected")
    except HTTPException as exc:
        if exc.status_code == 423:
            raise
        rejected = exc.status_code == 403 or exc.detail in (
            dhan.TOKEN_REJECTED,
            "Dhan denied this read.",
        )
        return status(pair, "rejected" if rejected else "unreachable")
    finally:
        dhan.session_credentials.reset(bound)


def save(pair):
    with lock:
        active()
        persist(pair)
        return probe(pair)


@router.post("/credentials-save")
async def save_credentials(request: Request):
    try:
        data = await request.json()
    except (ValueError, UnicodeError):
        raise HTTPException(422, "Enter both your Client ID and access token.") from None
    if not isinstance(data, dict):
        data = {}
    pair = tuple(data.get(k) for k in ("client", "token"))
    if any(
        not isinstance(v, str)
        or not v
        or len(v) > 8192
        or not v.isascii()
        or not v.isprintable()
        or any(c.isspace() or c in "'\"\\#" for c in v)
        for v in pair
    ):
        raise HTTPException(
            422, "Enter both values exactly as issued by Dhan, without spaces or quotes."
        )
    return await run_in_threadpool(save, pair)


@router.post("/credentials-test")
def test_connection():
    active()
    return probe(dhan.credentials())


@router.post("/credentials-clear")
def clear_credentials():
    with lock:
        persist(("", ""))
    return status(("", ""))
