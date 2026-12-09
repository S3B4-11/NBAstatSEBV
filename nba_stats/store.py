from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager

import pandas as pd


class Store:
    def __init__(self, path):
        from pathlib import Path

        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS records(kind TEXT, id TEXT, payload TEXT, PRIMARY KEY(kind,id));
                CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY, at REAL, payload TEXT);
                CREATE TABLE IF NOT EXISTS requests(day TEXT PRIMARY KEY, n INTEGER);
                CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, payload TEXT);
                CREATE TABLE IF NOT EXISTS provider_requests(provider TEXT, period TEXT, n INTEGER,
                    PRIMARY KEY(provider,period));
            """)

    @contextmanager
    def connect(self):
        con = sqlite3.connect(self.path, timeout=30)
        try:
            with con:
                yield con
        finally:
            con.close()

    def upsert(self, kind, records):
        with self.connect() as con:
            for r in records:
                key = str(r["id"])
                old = con.execute(
                    "SELECT payload FROM records WHERE kind=? AND id=?", (kind, key)
                ).fetchone()
                merged = json.loads(old[0]) if old else {}
                merged.update({k: v for k, v in r.items() if v is not None})
                con.execute(
                    "INSERT OR REPLACE INTO records VALUES (?,?,?)",
                    (kind, key, json.dumps(merged, allow_nan=False)),
                )

    def frame(self, kind):
        with self.connect() as con:
            rows = con.execute(
                "SELECT payload FROM records WHERE kind=? ORDER BY id", (kind,)
            ).fetchall()
        return pd.DataFrame([json.loads(r[0]) for r in rows])

    def replace(self, kind, records):
        with self.connect() as con:
            con.execute("DELETE FROM records WHERE kind=?", (kind,))
            con.executemany(
                "INSERT INTO records VALUES (?,?,?)",
                [(kind, str(i), json.dumps(r, allow_nan=False)) for i, r in enumerate(records)],
            )

    def cache_get(self, key, ttl):
        with self.connect() as con:
            row = con.execute("SELECT at,payload FROM cache WHERE key=?", (key,)).fetchone()
        return json.loads(row[1]) if row and time.time() - row[0] < ttl else None

    def cache_set(self, key, value):
        with self.connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO cache VALUES (?,?,?)",
                (key, time.time(), json.dumps(value, allow_nan=False)),
            )

    def reserve(self, limit):
        day = str(pd.Timestamp.now(tz="UTC").date())
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("INSERT OR IGNORE INTO requests VALUES (?,0)", (day,))
            n = con.execute("SELECT n FROM requests WHERE day=?", (day,)).fetchone()[0]
            if n >= limit:
                raise RuntimeError(
                    "Presupuesto diario local agotado. Continúa mañana; se conserva el progreso."
                )
            con.execute("UPDATE requests SET n=n+1 WHERE day=?", (day,))

    def claim(self, key, seconds):
        now = time.time()
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT payload FROM state WHERE key=?", (key,)).fetchone()
            if row and now < float(json.loads(row[0])):
                return False
            con.execute(
                "INSERT OR REPLACE INTO state VALUES (?,?)", (key, json.dumps(now + seconds))
            )
        return True

    def reserve_windows(self, provider, windows):
        """Contadores propios, sin respuestas del proveedor. Todo o nada por solicitud."""
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            for period, limit in windows:
                row = con.execute(
                    "SELECT n FROM provider_requests WHERE provider=? AND period=?",
                    (provider, period),
                ).fetchone()
                if row and row[0] >= limit:
                    raise RuntimeError(
                        "Presupuesto local de API-Ninjas alcanzado. Espera la renovación del período."
                    )
            for period, _ in windows:
                con.execute(
                    "INSERT INTO provider_requests VALUES (?,?,1) ON CONFLICT(provider,period) DO UPDATE SET n=n+1",
                    (provider, period),
                )

    def state(self, key, default=None):
        with self.connect() as con:
            row = con.execute("SELECT payload FROM state WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_state(self, key, value):
        with self.connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO state VALUES (?,?)",
                (key, json.dumps(value, allow_nan=False)),
            )
