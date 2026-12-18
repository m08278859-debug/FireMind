"""Persistent per-install quota accounting and request throttling."""
from __future__ import annotations
import hashlib
import hmac
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

FEATURE_LIMITS = {
    "deep_reasoning": 45,
    "image_generation": 59,
    "video_generation": 59,
    "animation_generation": 20,
}

class QuotaExceeded(Exception):
    def __init__(self, feature: str, limit: int):
        super().__init__(f"{feature} quota exhausted")
        self.feature = feature
        self.limit = limit

class RateLimitExceeded(Exception):
    def __init__(self, retry_after: int):
        super().__init__("request rate exceeded")
        self.retry_after = max(1, retry_after)

def derive_install_hash(install_id: str | None, pepper: str) -> str:
    if not isinstance(install_id, str):
        raise ValueError("A valid installation ID is required")
    try:
        parsed = uuid.UUID(install_id)
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError("A valid installation ID is required") from exc
    if parsed.version != 4 or str(parsed) != install_id.lower():
        raise ValueError("A valid version-4 installation ID is required")
    if (not isinstance(pepper, str) or len(pepper) < 32
            or pepper.lower().startswith(("replace_", "replace-", "change_me", "changeme"))):
        raise RuntimeError("Usage identity secret is not configured")
    return hmac.new(pepper.encode("utf-8"), parsed.bytes, hashlib.sha256).hexdigest()

def _connect(db_path: str) -> sqlite3.Connection:
    if db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=10.0, isolation_level=None)
    conn.execute("PRAGMA busy_timeout=10000")
    if db_path != ":memory:":
        conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS quota_reservations (
            reservation_id TEXT PRIMARY KEY,
            client_hash TEXT NOT NULL,
            feature TEXT NOT NULL,
            state TEXT NOT NULL CHECK(state IN ('reserved','consumed','refunded')),
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_quota_client_feature
            ON quota_reservations(client_hash, feature, state);
        CREATE TABLE IF NOT EXISTS request_events (
            client_hash TEXT NOT NULL,
            occurred_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_request_client_time
            ON request_events(client_hash, occurred_at);
        """
    )
    return conn

def get_usage_snapshot(client_hash: str, db_path: str) -> dict[str, Any]:
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT feature, COUNT(*) FROM quota_reservations
            WHERE client_hash = ? AND state IN ('reserved', 'consumed')
            GROUP BY feature
            """,
            (client_hash,),
        ).fetchall()
    finally:
        conn.close()
    used = {feature: count for feature, count in rows}
    return {
        "scope": "installation",
        "reset_policy": "no_automatic_reset",
        "features": {
            feature: {
                "limit": limit,
                "used": int(used.get(feature, 0)),
                "remaining": max(0, limit - int(used.get(feature, 0))),
            }
            for feature, limit in FEATURE_LIMITS.items()
        },
    }

def reserve_feature(client_hash: str, feature: str, db_path: str) -> str:
    if feature not in FEATURE_LIMITS:
        raise ValueError("Unknown feature")
    conn = _connect(db_path)
    now = time.time()
    reservation_id = str(uuid.uuid4())
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """
            SELECT COUNT(*) FROM quota_reservations
            WHERE client_hash = ? AND feature = ? AND state IN ('reserved', 'consumed')
            """,
            (client_hash, feature),
        ).fetchone()
        used = int(row[0]) if row else 0
        limit = FEATURE_LIMITS[feature]
        if used >= limit:
            conn.rollback()
            raise QuotaExceeded(feature, limit)
        conn.execute(
            """
            INSERT INTO quota_reservations
                (reservation_id, client_hash, feature, state, created_at, updated_at)
            VALUES (?, ?, ?, 'reserved', ?, ?)
            """,
            (reservation_id, client_hash, feature, now, now),
        )
        conn.commit()
        return reservation_id
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.close()

def settle_reservation(
    client_hash: str,
    reservation_id: str,
    *,
    success: bool,
    db_path: str,
) -> str:
    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """
            SELECT state FROM quota_reservations
            WHERE reservation_id = ? AND client_hash = ?
            """,
            (reservation_id, client_hash),
        ).fetchone()
        if row is None:
            conn.rollback()
            raise ValueError("Quota reservation not found")
        state = row[0]
        if state == "reserved":
            state = "consumed" if success else "refunded"
            conn.execute(
                "UPDATE quota_reservations SET state = ?, updated_at = ? WHERE reservation_id = ?",
                (state, time.time(), reservation_id),
            )
        conn.commit()
        return state
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.close()

def consume_feature(client_hash: str, feature: str, db_path: str) -> dict[str, Any]:
    reservation_id = reserve_feature(client_hash, feature, db_path)
    settle_reservation(client_hash, reservation_id, success=True, db_path=db_path)
    return get_usage_snapshot(client_hash, db_path)

def check_request_rate(
    client_hash: str,
    db_path: str,
    *,
    limit: int = 30,
    window_seconds: int = 60,
    now: float | None = None,
) -> None:
    current = time.time() if now is None else now
    cutoff = current - window_seconds
    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """
            SELECT COUNT(*), MIN(occurred_at) FROM request_events
            WHERE client_hash = ? AND occurred_at > ?
            """,
            (client_hash, cutoff),
        ).fetchone()
        count = int(row[0]) if row else 0
        oldest = float(row[1]) if row and row[1] is not None else current
        if count >= limit:
            conn.rollback()
            raise RateLimitExceeded(int(window_seconds - (current - oldest)) + 1)
        conn.execute(
            "INSERT INTO request_events(client_hash, occurred_at) VALUES (?, ?)",
            (client_hash, current),
        )
        conn.execute("DELETE FROM request_events WHERE occurred_at < ?", (current - 3600,))
        conn.commit()
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.close()
