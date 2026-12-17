"""Authenticated, brokered P2P compute pool for FireMotion.

Worker peers run approved local inference software on their own machines.
The gateway is only the rendezvous/lease coordinator in this v1 transport:
job payloads and artifacts pass through it. Direct libp2p/WebRTC data channels
and DHT discovery are not implemented yet.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

LEASE_SECONDS = 120
WORKER_STALE_SECONDS = 75
MAX_RESULT_BYTES = 24 * 1024 * 1024
MAX_JOBS_PER_INSTALL = 2
SUPPORTED_CAPABILITIES = {
    "kimodo-soma-rp-v1.2-bvh",
}


def _db_path() -> str:
    return os.getenv("FIREMIND_P2P_DB", "/data/p2p.sqlite3")


def _token_pepper() -> str:
    value = os.getenv("FIREMIND_P2P_TOKEN_PEPPER", "").strip()
    if len(value) < 32 or value.lower().startswith(("replace_", "replace-", "change_me", "changeme")):
        raise RuntimeError("FireMind P2P token pepper is not configured")
    return value


def _connect() -> sqlite3.Connection:
    path = _db_path()
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000")
    if path != ":memory:":
        conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS p2p_workers (
            worker_id TEXT PRIMARY KEY,
            worker_name TEXT NOT NULL,
            capabilities TEXT NOT NULL,
            last_seen REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'online',
            auth_hash TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS p2p_jobs (
            job_id TEXT PRIMARY KEY,
            requester_hash TEXT NOT NULL,
            reservation_id TEXT NOT NULL,
            model_id TEXT NOT NULL,
            capability TEXT NOT NULL,
            output_format TEXT NOT NULL,
            payload TEXT NOT NULL,
            status TEXT NOT NULL,
            worker_id TEXT,
            last_worker_id TEXT,
            lease_until REAL,
            result_b64 TEXT,
            result_sha256 TEXT,
            result_bytes INTEGER,
            quota_settled INTEGER NOT NULL DEFAULT 0,
            error TEXT,
            attempts INTEGER NOT NULL DEFAULT 0,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        );
        """
    )

    # Upgrade databases created by the earlier P2P prototype without deleting
    # their rows. Legacy queued/running jobs are invalidated because they do not
    # carry the new requester ownership and lease metadata.
    migrations = {
        "p2p_workers": {
            "worker_name": "TEXT NOT NULL DEFAULT ''",
            "auth_hash": "TEXT NOT NULL DEFAULT ''",
        },
        "p2p_jobs": {
            "requester_hash": "TEXT NOT NULL DEFAULT ''",
            "reservation_id": "TEXT NOT NULL DEFAULT ''",
            "capability": "TEXT NOT NULL DEFAULT ''",
            "lease_until": "REAL",
            "last_worker_id": "TEXT",
            "result_sha256": "TEXT",
            "result_bytes": "INTEGER",
            "quota_settled": "INTEGER NOT NULL DEFAULT 0",
            "attempts": "INTEGER NOT NULL DEFAULT 0",
        },
    }
    legacy_worker_schema = False
    legacy_job_schema = False
    for table, columns in migrations.items():
        existing = {
            row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        if table == "p2p_workers":
            legacy_worker_schema = "worker_name" not in existing
        if table == "p2p_jobs":
            legacy_job_schema = "requester_hash" not in existing
        for column, definition in columns.items():
            if column not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    # Tokens in the previous schema used a different, unpeppered hash and
    # cannot be authenticated by the current worker API. Revoke every legacy
    # worker identity so they must enroll again with a fresh token.
    if legacy_worker_schema:
        conn.execute("UPDATE p2p_workers SET status='revoked',auth_hash=''")
    else:
        conn.execute(
            "UPDATE p2p_workers SET status='revoked' WHERE auth_hash IS NULL OR auth_hash=''"
        )
    if legacy_job_schema:
        conn.execute(
            """UPDATE p2p_jobs
               SET status='failed', error='Legacy P2P job invalidated during schema upgrade',
                   worker_id=NULL, lease_until=NULL, updated_at=?
               WHERE status IN ('queued','running')""",
            (time.time(),),
        )

    conn.executescript(
        """
        CREATE INDEX IF NOT EXISTS idx_p2p_jobs_queue
            ON p2p_jobs(status, capability, created_at);
        CREATE INDEX IF NOT EXISTS idx_p2p_jobs_requester
            ON p2p_jobs(requester_hash, created_at);
        CREATE INDEX IF NOT EXISTS idx_p2p_workers_seen
            ON p2p_workers(status, last_seen);
        """
    )
    return conn


def _expire_stale_jobs(conn: sqlite3.Connection, now: float) -> int:
    cur = conn.execute(
        """UPDATE p2p_jobs
           SET status='failed',
               error='P2P job expired after 30 minutes without completion',
               worker_id=NULL,lease_until=NULL,updated_at=?
           WHERE status IN ('queued','running') AND created_at<?""",
        (now, now - 1800),
    )
    return cur.rowcount


def _clean_capabilities(value: Any) -> list[str]:
    if not isinstance(value, list) or not value or len(value) > 8:
        raise ValueError("capabilities must be a non-empty list")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or item not in SUPPORTED_CAPABILITIES:
            raise ValueError("unsupported worker capability")
        if item not in result:
            result.append(item)
    return result


def _worker_token_hash(token: str) -> str:
    return hmac.new(_token_pepper().encode("utf-8"), token.encode("utf-8"), hashlib.sha256).hexdigest()


def enrollment_token_matches(candidate: str, configured: str) -> bool:
    if (
        not isinstance(configured, str)
        or len(configured) < 32
        or configured.lower().startswith(("replace_", "replace-", "change_me", "changeme", "example"))
    ):
        return False
    return hmac.compare_digest(candidate.encode("utf-8"), configured.encode("utf-8"))


def register_worker(worker_name: str, capabilities: Any) -> dict[str, Any]:
    if not isinstance(worker_name, str) or not 1 <= len(worker_name.strip()) <= 64:
        raise ValueError("worker_name must contain 1 to 64 characters")
    caps = _clean_capabilities(capabilities)
    worker_id = str(uuid.uuid4())
    worker_token = secrets.token_urlsafe(48)
    now = time.time()
    with _connect() as conn:
        conn.execute(
            """INSERT INTO p2p_workers
               (worker_id,worker_name,capabilities,last_seen,status,auth_hash)
               VALUES(?,?,?,?,?,?)""",
            (
                worker_id,
                worker_name.strip(),
                json.dumps(caps, separators=(",", ":")),
                now,
                "online",
                _worker_token_hash(worker_token),
            ),
        )
    return {
        "worker_id": worker_id,
        "worker_token": worker_token,
        "capabilities": caps,
        "lease_seconds": LEASE_SECONDS,
        "heartbeat_seconds": 20,
    }


def authenticate_worker(worker_id: str, worker_token: str) -> bool:
    if not isinstance(worker_id, str) or not isinstance(worker_token, str) or not worker_token:
        return False
    try:
        candidate = _worker_token_hash(worker_token)
    except RuntimeError:
        return False
    with _connect() as conn:
        row = conn.execute(
            "SELECT auth_hash FROM p2p_workers WHERE worker_id=? AND status='online'",
            (worker_id,),
        ).fetchone()
    return bool(row and hmac.compare_digest(row["auth_hash"], candidate))


def heartbeat_worker(worker_id: str, active_job_id: str | None = None) -> bool:
    now = time.time()
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        worker = conn.execute(
            "UPDATE p2p_workers SET last_seen=?,status='online' WHERE worker_id=?",
            (now, worker_id),
        )
        if worker.rowcount != 1:
            conn.commit()
            return False
        if active_job_id:
            conn.execute(
                """UPDATE p2p_jobs SET lease_until=?,updated_at=?
                   WHERE job_id=? AND worker_id=? AND status='running'""",
                (now + LEASE_SECONDS, now, active_job_id, worker_id),
            )
        conn.commit()
        return True


def online_workers() -> dict[str, Any]:
    cleanup_old_jobs()
    cutoff = time.time() - WORKER_STALE_SECONDS
    with _connect() as conn:
        rows = conn.execute(
            """SELECT worker_id,worker_name,capabilities,last_seen
               FROM p2p_workers
               WHERE last_seen>=? AND status='online'
               ORDER BY last_seen DESC""",
            (cutoff,),
        ).fetchall()
    all_caps: set[str] = set()
    for row in rows:
        all_caps.update(json.loads(row["capabilities"]))
    return {
        "count": len(rows),
        "capabilities": sorted(all_caps),
        "workers": [
            {
                "worker_name": row["worker_name"],
                "capabilities": json.loads(row["capabilities"]),
                "last_seen_seconds_ago": max(0, int(time.time() - row["last_seen"])),
            }
            for row in rows
        ],
    }


def enqueue_job(
    *,
    requester_hash: str,
    reservation_id: str,
    model_id: str,
    capability: str,
    output_format: str,
    payload: dict[str, Any],
) -> str:
    if capability not in SUPPORTED_CAPABILITIES:
        raise ValueError("unsupported P2P capability")
    now = time.time()
    job_id = str(uuid.uuid4())
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _expire_stale_jobs(conn, now)
        cutoff = now - WORKER_STALE_SECONDS
        peer_rows = conn.execute(
            "SELECT capabilities FROM p2p_workers WHERE status='online' AND last_seen>=?",
            (cutoff,),
        ).fetchall()
        available = any(capability in json.loads(row["capabilities"]) for row in peer_rows)
        if not available:
            conn.rollback()
            raise LookupError("No compatible P2P worker is online")
        queued = conn.execute(
            """SELECT COUNT(*) FROM p2p_jobs
               WHERE requester_hash=? AND status IN ('queued','running')""",
            (requester_hash,),
        ).fetchone()[0]
        if queued >= MAX_JOBS_PER_INSTALL:
            conn.rollback()
            raise RuntimeError("Too many active FireMotion jobs for this installation")
        conn.execute(
            """INSERT INTO p2p_jobs
               (job_id,requester_hash,reservation_id,model_id,capability,output_format,
                payload,status,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,'queued',?,?)""",
            (
                job_id,
                requester_hash,
                reservation_id,
                model_id,
                capability,
                output_format,
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                now,
                now,
            ),
        )
        conn.commit()
    return job_id


def claim_job(worker_id: str) -> dict[str, Any] | None:
    now = time.time()
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _expire_stale_jobs(conn, now)
        worker = conn.execute(
            """SELECT capabilities,last_seen FROM p2p_workers
               WHERE worker_id=? AND status='online'""",
            (worker_id,),
        ).fetchone()
        if worker is None or worker["last_seen"] < now - WORKER_STALE_SECONDS:
            conn.commit()
            return None

        # A dropped peer cannot hold a task forever; expired leases return to queue.
        conn.execute(
            """UPDATE p2p_jobs
               SET status=CASE WHEN attempts >= 3 THEN 'failed' ELSE 'queued' END,
                   error=CASE WHEN attempts >= 3 THEN 'Worker lease expired too many times' ELSE error END,
                   last_worker_id=COALESCE(worker_id,last_worker_id),
                   worker_id=NULL,lease_until=NULL,updated_at=?
               WHERE status='running' AND lease_until<?""",
            (now, now),
        )
        caps = json.loads(worker["capabilities"])
        if not caps:
            conn.commit()
            return None
        placeholders = ",".join("?" for _ in caps)
        row = conn.execute(
            f"""SELECT * FROM p2p_jobs
                WHERE status='queued' AND capability IN ({placeholders})
                  AND (last_worker_id IS NULL OR last_worker_id != ?)
                ORDER BY created_at LIMIT 1""",
            tuple(caps) + (worker_id,),
        ).fetchone()
        if row is None:
            conn.commit()
            return None
        conn.execute(
            """UPDATE p2p_jobs
               SET status='running',worker_id=?,lease_until=?,attempts=attempts+1,updated_at=?
               WHERE job_id=? AND status='queued'""",
            (worker_id, now + LEASE_SECONDS, now, row["job_id"]),
        )
        conn.commit()
        return {
            "job_id": row["job_id"],
            "model": row["model_id"],
            "capability": row["capability"],
            "output_format": row["output_format"],
            "payload": json.loads(row["payload"]),
            "lease_seconds": LEASE_SECONDS,
        }


def validate_result(output_format: str, raw: bytes) -> None:
    if not raw or len(raw) > MAX_RESULT_BYTES:
        raise ValueError("result is empty or too large")
    if output_format == "bvh":
        if not raw.lstrip().startswith(b"HIERARCHY"):
            raise ValueError("worker result is not a valid BVH hierarchy")
        if b"MOTION" not in raw[:200_000]:
            raise ValueError("worker BVH is missing its motion section")
    else:
        raise ValueError("unsupported P2P result format")


def complete_job(worker_id: str, job_id: str, result_b64: str) -> dict[str, Any]:
    if not isinstance(result_b64, str) or len(result_b64) > (MAX_RESULT_BYTES * 4 // 3 + 16):
        raise ValueError("result payload is too large")
    try:
        raw = base64.b64decode(result_b64, validate=True)
    except Exception as exc:
        raise ValueError("result must be valid base64") from exc
    now = time.time()
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """SELECT output_format,lease_until FROM p2p_jobs
               WHERE job_id=? AND worker_id=? AND status='running'""",
            (job_id, worker_id),
        ).fetchone()
        if row is None or (row["lease_until"] is not None and row["lease_until"] < now):
            conn.rollback()
            raise ValueError("job not found, lease expired, or not assigned to this worker")
        validate_result(row["output_format"], raw)
        cur = conn.execute(
            """UPDATE p2p_jobs
               SET status='completed',result_b64=?,result_sha256=?,result_bytes=?,
                   lease_until=NULL,updated_at=?
               WHERE job_id=? AND worker_id=? AND status='running'""",
            (
                result_b64,
                hashlib.sha256(raw).hexdigest(),
                len(raw),
                now,
                job_id,
                worker_id,
            ),
        )
        if cur.rowcount != 1:
            conn.rollback()
            raise ValueError("job could not be completed")
        conn.commit()
    return {"job_id": job_id, "status": "completed", "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def fail_job(worker_id: str, job_id: str, error: str) -> str:
    safe_error = " ".join(str(error).split())[:180]
    with _connect() as conn:
        cur = conn.execute(
            """UPDATE p2p_jobs
               SET status=CASE WHEN attempts >= 3 THEN 'failed' ELSE 'queued' END,
                   error=?,last_worker_id=?,worker_id=NULL,lease_until=NULL,updated_at=?
               WHERE job_id=? AND worker_id=? AND status='running'""",
            (safe_error, worker_id, time.time(), job_id, worker_id),
        )
        if cur.rowcount != 1:
            raise ValueError("job not found or not assigned to this worker")
        row = conn.execute("SELECT status FROM p2p_jobs WHERE job_id=?", (job_id,)).fetchone()
        return str(row["status"])


def get_job(job_id: str, requester_hash: str) -> dict[str, Any] | None:
    now = time.time()
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM p2p_jobs WHERE job_id=? AND requester_hash=?",
            (job_id, requester_hash),
        ).fetchone()
        if row is None:
            conn.commit()
            return None
        # Jobs cannot remain indefinitely if the volunteer network disappears.
        if row["status"] in {"queued", "running"} and now - row["created_at"] > 1800:
            conn.execute(
                """UPDATE p2p_jobs SET status='failed',error=?,worker_id=NULL,
                   lease_until=NULL,updated_at=? WHERE job_id=?""",
                ("No P2P worker completed the task before the 30-minute expiry.", now, job_id),
            )
            row = conn.execute(
                "SELECT * FROM p2p_jobs WHERE job_id=? AND requester_hash=?",
                (job_id, requester_hash),
            ).fetchone()
        conn.commit()
    if row is None:
        return None
    return {
        "job_id": row["job_id"],
        "model": row["model_id"],
        "format": row["output_format"],
        "status": row["status"],
        "content_base64": row["result_b64"],
        "sha256": row["result_sha256"],
        "bytes": row["result_bytes"],
        "error": row["error"],
        "reservation_id": row["reservation_id"],
    }


def revoke_worker(worker_id: str) -> bool:
    now = time.time()
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            "UPDATE p2p_workers SET status='revoked',last_seen=? WHERE worker_id=? AND status!='revoked'",
            (now, worker_id),
        )
        if cur.rowcount != 1:
            conn.commit()
            return False
        conn.execute(
            """UPDATE p2p_jobs
               SET status=CASE WHEN attempts >= 3 THEN 'failed' ELSE 'queued' END,
                   error=CASE WHEN attempts >= 3 THEN 'Worker was revoked after repeated attempts' ELSE error END,
                   last_worker_id=?,worker_id=NULL,lease_until=NULL,updated_at=?
               WHERE worker_id=? AND status='running'""",
            (worker_id, now, worker_id),
        )
        conn.commit()
        return True


def admin_workers() -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            """SELECT worker_id,worker_name,capabilities,last_seen,status
               FROM p2p_workers ORDER BY last_seen DESC LIMIT 200"""
        ).fetchall()
    return [
        {
            "worker_id": row["worker_id"],
            "worker_name": row["worker_name"],
            "capabilities": json.loads(row["capabilities"]),
            "last_seen_seconds_ago": max(0, int(time.time() - row["last_seen"])),
            "status": row["status"],
        }
        for row in rows
    ]


def terminal_jobs_pending_quota_settlement(limit: int = 200) -> list[dict[str, Any]]:
    bounded = max(1, min(500, int(limit)))
    with _connect() as conn:
        rows = conn.execute(
            """SELECT job_id,requester_hash,reservation_id,status
               FROM p2p_jobs
               WHERE status IN ('completed','failed','cancelled')
                 AND quota_settled=0 AND reservation_id!=''
               ORDER BY updated_at LIMIT ?""",
            (bounded,),
        ).fetchall()
    return [dict(row) for row in rows]


def mark_quota_settled(job_id: str) -> bool:
    with _connect() as conn:
        cur = conn.execute(
            """UPDATE p2p_jobs SET quota_settled=1,updated_at=?
               WHERE job_id=? AND status IN ('completed','failed','cancelled')
                 AND quota_settled=0""",
            (time.time(), job_id),
        )
        return cur.rowcount == 1


def queued_jobs() -> int:
    with _connect() as conn:
        _expire_stale_jobs(conn, time.time())
        row = conn.execute("SELECT COUNT(*) FROM p2p_jobs WHERE status IN ('queued','running')").fetchone()
    return int(row[0])


def cleanup_old_jobs(older_than_seconds: int = 86_400) -> int:
    cutoff = time.time() - max(3600, older_than_seconds)
    with _connect() as conn:
        cur = conn.execute(
            "DELETE FROM p2p_jobs WHERE created_at<? AND status IN ('completed','failed','cancelled')",
            (cutoff,),
        )
        return cur.rowcount
