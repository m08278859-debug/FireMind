"""Brokered peer-compute mesh for FireMotion.

The gateway handles discovery, leases, and task coordination only. A worker
device performs inference locally. This first version transfers task/result
payloads through the coordinator; direct WebRTC data channels are a later
transport upgrade, not falsely advertised as implemented here.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import hashlib
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any

LEASE_SECONDS = 90
MAX_RESULT_BYTES = 30 * 1024 * 1024


def _db_path() -> str:
    return os.getenv("FIREMIND_P2P_DB", "/data/p2p.sqlite3")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS p2p_workers (
            worker_id TEXT PRIMARY KEY,
            capabilities TEXT NOT NULL,
            last_seen REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'online',
            auth_hash TEXT NOT NULL DEFAULT ''
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS p2p_jobs (
            job_id TEXT PRIMARY KEY,
            model_id TEXT NOT NULL,
            output_format TEXT NOT NULL,
            payload TEXT NOT NULL,
            status TEXT NOT NULL,
            worker_id TEXT,
            result_b64 TEXT,
            error TEXT,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        )
    """)
    conn.commit()
    return conn


def _clean_capabilities(value: Any) -> list[str]:
    if not isinstance(value, list) or not value or len(value) > 24:
        raise ValueError("capabilities must be a non-empty list")
    result: list[str] = []
    allowed = {"kimodo-3d", "uthana-3d", "wan-video", "image-generation", "blender-render"}
    for item in value:
        if not isinstance(item, str) or item not in allowed:
            raise ValueError("unsupported worker capability")
        if item not in result:
            result.append(item)
    return result


def register_worker(worker_id: str, capabilities: Any) -> dict[str, Any]:
    if not isinstance(worker_id, str) or not 8 <= len(worker_id) <= 80:
        raise ValueError("worker_id must contain 8 to 80 characters")
    caps = _clean_capabilities(capabilities)
    now = time.time()
    worker_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(worker_token.encode("utf-8")).hexdigest()
    with _connect() as conn:
        conn.execute(
            """INSERT INTO p2p_workers(worker_id, capabilities, last_seen, status, auth_hash)
               VALUES(?,?,?,'online',?)
               ON CONFLICT(worker_id) DO UPDATE SET
               capabilities=excluded.capabilities,last_seen=excluded.last_seen,
               status='online',auth_hash=excluded.auth_hash""",
            (worker_id, json.dumps(caps), now, token_hash),
        )
    return {"worker_id": worker_id, "worker_token": worker_token, "capabilities": caps, "lease_seconds": LEASE_SECONDS}


def authenticate_worker(worker_id: str, worker_token: str) -> bool:
    token_hash = hashlib.sha256(worker_token.encode("utf-8")).hexdigest()
    with _connect() as conn:
        row = conn.execute(
            "SELECT auth_hash FROM p2p_workers WHERE worker_id=? AND status='online'",
            (worker_id,),
        ).fetchone()
    return bool(row and secrets.compare_digest(row["auth_hash"], token_hash))


def heartbeat_worker(worker_id: str) -> bool:
    now = time.time()
    with _connect() as conn:
        cur = conn.execute(
            "UPDATE p2p_workers SET last_seen=?, status='online' WHERE worker_id=?",
            (now, worker_id),
        )
        return cur.rowcount == 1


def online_workers() -> list[dict[str, Any]]:
    cutoff = time.time() - LEASE_SECONDS
    with _connect() as conn:
        rows = conn.execute(
            "SELECT worker_id,capabilities,last_seen FROM p2p_workers WHERE last_seen>=? AND status='online'",
            (cutoff,),
        ).fetchall()
    return [
        {"worker_id": row["worker_id"], "capabilities": json.loads(row["capabilities"]),
         "last_seen_seconds_ago": max(0, int(time.time() - row["last_seen"]))}
        for row in rows
    ]


def enqueue_job(model_id: str, output_format: str, payload: dict[str, Any]) -> str:
    job_id = secrets.token_urlsafe(24)
    now = time.time()
    with _connect() as conn:
        conn.execute(
            """INSERT INTO p2p_jobs(job_id,model_id,output_format,payload,status,created_at,updated_at)
               VALUES(?,?,?,?, 'queued', ?, ?)""",
            (job_id, model_id, output_format, json.dumps(payload), now, now),
        )
    return job_id


def claim_job(worker_id: str) -> dict[str, Any] | None:
    now = time.time()
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        worker = conn.execute(
            "SELECT capabilities,last_seen FROM p2p_workers WHERE worker_id=? AND status='online'",
            (worker_id,),
        ).fetchone()
        if worker is None or worker["last_seen"] < now - LEASE_SECONDS:
            conn.commit()
            return None
        caps = set(json.loads(worker["capabilities"]))
        placeholders = ",".join("?" for _ in caps)
        row = conn.execute(
            f"SELECT * FROM p2p_jobs WHERE status='queued' AND model_id IN ({placeholders}) ORDER BY created_at LIMIT 1",
            tuple(caps),
        ).fetchone()
        if row is None:
            conn.commit()
            return None
        conn.execute(
            "UPDATE p2p_jobs SET status='running',worker_id=?,updated_at=? WHERE job_id=? AND status='queued'",
            (worker_id, now, row["job_id"]),
        )
        conn.commit()
        return {
            "job_id": row["job_id"],
            "model": row["model_id"],
            "output_format": row["output_format"],
            "payload": json.loads(row["payload"]),
            "lease_seconds": LEASE_SECONDS,
        }


def complete_job(worker_id: str, job_id: str, result_b64: str) -> dict[str, Any]:
    if not isinstance(result_b64, str) or len(result_b64) > (MAX_RESULT_BYTES * 4 // 3 + 16):
        raise ValueError("result payload is too large")
    try:
        raw = base64.b64decode(result_b64, validate=True)
    except Exception as exc:
        raise ValueError("result must be valid base64") from exc
    if not raw or len(raw) > MAX_RESULT_BYTES:
        raise ValueError("result is empty or too large")
    now = time.time()
    with _connect() as conn:
        cur = conn.execute(
            """UPDATE p2p_jobs SET status='completed',result_b64=?,updated_at=?
               WHERE job_id=? AND worker_id=? AND status='running'""",
            (result_b64, now, job_id, worker_id),
        )
        if cur.rowcount != 1:
            raise ValueError("job not found, expired, or not assigned to this worker")
    return {"job_id": job_id, "status": "completed", "bytes": len(raw)}


def fail_job(worker_id: str, job_id: str, error: str) -> None:
    safe_error = " ".join(str(error).split())[:240]
    with _connect() as conn:
        cur = conn.execute(
            """UPDATE p2p_jobs SET status='failed',error=?,updated_at=?
               WHERE job_id=? AND worker_id=? AND status='running'""",
            (safe_error, time.time(), job_id, worker_id),
        )
        if cur.rowcount != 1:
            raise ValueError("job not found or not assigned to this worker")


def get_job(job_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM p2p_jobs WHERE job_id=?", (job_id,)).fetchone()
    if row is None:
        return None
    return {
        "job_id": row["job_id"], "model": row["model_id"], "format": row["output_format"],
        "status": row["status"], "result_b64": row["result_b64"], "error": row["error"],
    }


async def wait_for_job(job_id: str, timeout_seconds: int = 600) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        job = get_job(job_id)
        if job is None:
            raise RuntimeError("P2P job disappeared")
        if job["status"] in {"completed", "failed", "rejected"}:
            return job
        await asyncio.sleep(1)
    raise TimeoutError("No compatible P2P worker completed the task before timeout")
