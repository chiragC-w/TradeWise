"""Current-Windows-user DPAPI protection. SQLite transactions serialize imports and STOP."""

import ctypes
import json
import os
import sqlite3
from contextlib import contextmanager
from ctypes import wintypes
from datetime import UTC, datetime
from pathlib import Path


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def protect(raw, decrypt=False):
    if os.name != "nt":
        raise ValueError("The account vault requires Windows user encryption.")
    source = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
    inp, out = Blob(len(raw), source), Blob()
    lib = ctypes.WinDLL("crypt32", use_last_error=True)
    fn = lib.CryptUnprotectData if decrypt else lib.CryptProtectData
    if not fn(ctypes.byref(inp), None, None, None, None, 1, ctypes.byref(out)):
        raise ValueError("The account vault is locked or damaged.")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(out.data)


class Vault:
    def __init__(self, db):
        self.db = db

    def get(self, key, default=None):
        row = self.db.execute("SELECT data FROM private WHERE name=?", (key,)).fetchone()
        return json.loads(protect(row[0], True)) if row else default

    def set(self, key, value):
        blob = protect(json.dumps(value, allow_nan=False).encode())
        self.db.execute("INSERT OR REPLACE INTO private VALUES (?,?)", (key, blob))

    def audit(self, event):
        self.db.execute("INSERT INTO audit VALUES (?,?)", (datetime.now(UTC).isoformat(), event))


@contextmanager
def vault():
    folder = Path(os.environ.get("TRADEWISE_DATA_DIR", Path.home() / ".tradewise"))
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder / "workspace.sqlite", timeout=15)
    try:
        with db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS private(name TEXT PRIMARY KEY,data BLOB NOT NULL)"
            )
            db.execute("CREATE TABLE IF NOT EXISTS audit(time TEXT,event TEXT)")
            db.execute("BEGIN IMMEDIATE")
            yield Vault(db)
    finally:
        db.close()


def stopped():
    with vault() as v:
        return v.get("stopped", False)


def stop_state():
    with vault() as v:
        return v.get("stopped", False), v.get("stop_epoch", 0)


def encrypt_legacy_receipts():
    folder = Path(os.environ.get("TRADEWISE_DATA_DIR", Path.home() / ".tradewise"))
    path = folder / "research.sqlite"
    if not path.is_file():
        return
    db = sqlite3.connect(path, timeout=15)
    try:
        with db:
            db.execute("PRAGMA secure_delete=ON")
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='runs'"
            ).fetchone():
                return
            db.execute("BEGIN IMMEDIATE")
            for key, content in db.execute(
                "SELECT id,result FROM runs WHERE typeof(result)='text'"
            ):
                db.execute("UPDATE runs SET result=? WHERE id=?", (protect(content.encode()), key))
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        db.close()
