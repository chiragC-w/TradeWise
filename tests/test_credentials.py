"""Account settings are tested without reading a user's .env or contacting Dhan."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from asgi_client import AppClient
from fastapi import HTTPException

from tradewise import dhan
from tradewise.server import app, token


@pytest.fixture
def settings(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    monkeypatch.setattr(dhan, "ENV_PATH", path)
    monkeypatch.setenv("TRADEWISE_DATA_DIR", str(tmp_path))
    for key in ("DHAN_CLIENT_ID", "DHAN_ACCESS_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    return path, AppClient(app, headers={"x-tradewise": token})


def test_save_update_clear_and_profile_only(settings, monkeypatch, caplog):
    path, api = settings
    original = b"# keep settings\r\nTRADEWISE_DATA_DIR=local\r\n"
    path.write_bytes(original + b"export DHAN_CLIENT_ID=old\r\nDHAN_ACCESS_TOKEN=old\r\n")
    calls = []

    def exchange(host, method, route, headers, body, limit):
        calls.append((host, method, route, headers["access-token"], body))
        return json.dumps({"dhanClientId": headers["client-id"], "private": "PRIVATE"}).encode()

    monkeypatch.setattr(dhan, "exchange", exchange)
    for secret in ("token-canary-first", "token-canary-second"):
        response = api.post(
            "/api/credentials-save", json={"client": "CLIENT00123", "token": secret}
        )
        assert response.json() == {"configured": True, "client": "****0123", "status": "connected"}
        assert calls[-1] == ("api.dhan.co", "GET", "/v2/profile", secret, None)
        assert path.read_bytes().startswith(original)
        assert path.read_text().count("DHAN_ACCESS_TOKEN=") == 1
        assert dhan.credentials() == ("CLIENT00123", secret)
    assert "token-canary-first" not in path.read_text()
    assert api.request("GET", "/api/credentials-status").json()["status"] == "configured"
    assert len(calls) == 2
    monkeypatch.setenv("DHAN_ACCESS_TOKEN", "inherited")
    assert api.post("/api/credentials-clear").json() == {
        "configured": False,
        "client": "",
        "status": "offline",
    }
    assert dhan.credentials() == ("", "")
    assert path.read_bytes().startswith(original)
    assert "canary" not in path.read_text() + caplog.text
    assert len(calls) == 2


def test_rejected_inputs_and_broker_errors_are_redacted(settings, monkeypatch):
    path, api = settings
    secret = "token-CANARY"
    for payload in (
        {"client": "", "token": secret},
        {"client": "id", "token": secret + "\nBAD=1"},
        [secret],
    ):
        response = api.post("/api/credentials-save", json=payload)
        assert response.status_code == 422 and secret not in response.text
    assert not path.exists()
    unauthorized = AppClient(app).post(
        "/api/credentials-save", json={"client": "id", "token": secret}
    )
    assert unauthorized.status_code == 403 and not path.exists()

    def denied(*args):
        raise HTTPException(503, dhan.TOKEN_REJECTED)

    monkeypatch.setattr(dhan, "exchange", denied)
    response = api.post("/api/credentials-save", json={"client": "short", "token": secret})
    assert response.json()["status"] == "rejected" and secret not in response.text
    monkeypatch.setattr(
        dhan, "exchange", lambda *a: b'{"dhanClientId":"short","tokenValidity":"2020-01-01"}'
    )
    assert api.post("/api/credentials-test").json()["status"] == "expired"
    api.post("/api/stop")
    assert api.post("/api/credentials-test").status_code == 423
    assert api.post("/api/credentials-clear").status_code == 200


def test_failed_replace_preserves_settings(settings, monkeypatch):
    path, api = settings
    path.write_text("OTHER=keep")

    def fail(*args):
        raise PermissionError

    monkeypatch.setattr("tradewise.credential_settings.os.replace", fail)
    r = api.post("/api/credentials-save", json={"client": "client", "token": "secret-canary"})
    assert r.status_code == 503 and "secret-canary" not in r.text
    assert path.read_text() == "OTHER=keep"


def test_service_stops_when_desktop_pipe_closes(tmp_path):
    # The same EOF is delivered by Windows when the parent exits unexpectedly.
    run = subprocess.Popen(
        [sys.executable, "-c", "from tradewise.server import serve; serve()"],
        cwd=tmp_path,
        env={
            **os.environ,
            "TRADEWISE_DATA_DIR": str(tmp_path),
            "TRADEWISE_DESKTOP_CHILD": "1",
            "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
        },
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        _, errors = run.communicate(timeout=15)
        assert run.returncode == 0, errors.decode()
    finally:
        if run.poll() is None:
            run.kill()
            run.wait()
