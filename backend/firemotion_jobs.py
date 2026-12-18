"""Persistent, authenticated FireMotion background job queue.

Jobs and finished media stay on the self-hosted server. Android receives only job
metadata and streams the completed file when the user explicitly saves it.
"""
from __future__ import annotations

import fcntl
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from firemotion_local import render_firemotion_to_path, MAX_PROMPT_CHARS

MAX_VIDEO_SECONDS = 60 * 60
MAX_JOB_SECONDS = 30 * 60 * 60
MAX_ACTIVE_JOBS_PER_INSTALL = 2
RESULT_RETENTION_SECONDS = 7 * 24 * 60 * 60
_POLL_SECONDS = 2.0
_worker_lock = threading.Lock()
_init_lock = threading.Lock()
_store_initialized = False
_worker_thread: threading.Thread | None = None


def storage_root() -> Path:
    configured = os.getenv("FIREMIND_ANIMATION_STORAGE", "/data/firemotion").strip()
    root = Path(configured).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    (root / "results").mkdir(parents=True, exist_ok=True)
    return root


def _db() -> sqlite3.Connection:
    connection = sqlite3.connect(storage_root() / "jobs.sqlite3", timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


def initialize_job_store() -> None:
    global _store_initialized
    with _init_lock:
        if _store_initialized:
            return
        with _db() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS firemotion_jobs (
                    job_id TEXT PRIMARY KEY,
                    install_hash TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    duration_seconds REAL NOT NULL,
                    output_format TEXT NOT NULL,
                    status TEXT NOT NULL,
                    file_path TEXT,
                    file_name TEXT,
                    mime_type TEXT,
                    file_size INTEGER,
                    error_message TEXT,
                    reservation_id TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    deadline_at REAL NOT NULL,
                    started_at REAL,
                    completed_at REAL,
                    quota_settled INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_firemotion_jobs_queue "
                "ON firemotion_jobs(status, created_at)"
            )
            # Blender jobs cannot continue after a process crash. Re-queue them from
            # the beginning while their original 30-hour deadline is still valid.
            connection.execute(
                "UPDATE firemotion_jobs SET status='queued', started_at=NULL, updated_at=? "
                "WHERE status='running'",
                (time.time(),),
            )
        _store_initialized = True

def submit_job(
    install_hash: str,
    prompt: str,
    duration_seconds: float,
    output_format: str,
    reservation_id: str,
) -> dict[str, Any]:
    initialize_job_store()
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT_CHARS:
        raise ValueError(f"Scenario must contain 1 to {MAX_PROMPT_CHARS} characters")
    duration = float(duration_seconds)
    if not 2.0 <= duration <= MAX_VIDEO_SECONDS:
        raise ValueError("Video duration must be between 2 seconds and 1 hour")
    if output_format not in {"mp4", "project-zip"}:
        raise ValueError("Choose MP4 or an editable Blender project ZIP")
    now = time.time()
    job_id = uuid.uuid4().hex
    with _db() as connection:
        active = connection.execute(
            "SELECT COUNT(*) FROM firemotion_jobs "
            "WHERE install_hash=? AND status IN ('queued','running')",
            (install_hash,),
        ).fetchone()[0]
        if active >= MAX_ACTIVE_JOBS_PER_INSTALL:
            raise RuntimeError("You already have two active FireMotion jobs")
        connection.execute(
            """
            INSERT INTO firemotion_jobs (
                job_id, install_hash, prompt, duration_seconds, output_format,
                status, reservation_id, created_at, updated_at, deadline_at
            ) VALUES (?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?)
            """,
            (
                job_id, install_hash, prompt, duration, output_format,
                reservation_id, now, now, now + MAX_JOB_SECONDS,
            ),
        )
    return {
        "job_id": job_id,
        "status": "queued",
        "max_video_seconds": MAX_VIDEO_SECONDS,
        "max_generation_seconds": MAX_JOB_SECONDS,
        "status_url": f"/v1/animation/jobs/{job_id}",
        "download_url": f"/v1/animation/jobs/{job_id}/download",
    }


def _cleanup_expired_results() -> None:
    cutoff = time.time() - RESULT_RETENTION_SECONDS
    with _db() as connection:
        rows = connection.execute(
            "SELECT job_id, file_path FROM firemotion_jobs "
            "WHERE status='completed' AND completed_at < ?",
            (cutoff,),
        ).fetchall()
        for row in rows:
            try:
                path = Path(row["file_path"]).resolve() if row["file_path"] else None
                root = storage_root().resolve()
                if path is not None and root in path.parents:
                    path.unlink(missing_ok=True)
            except OSError:
                continue
            connection.execute(
                "UPDATE firemotion_jobs SET status='expired', prompt='', file_path=NULL, "
                "updated_at=? WHERE job_id=?",
                (time.time(), row["job_id"]),
            )


def _claim_next_job() -> dict[str, Any] | None:
    with _db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT * FROM firemotion_jobs WHERE status='queued' "
            "ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        if row is None:
            connection.commit()
            return None
        connection.execute(
            "UPDATE firemotion_jobs SET status='running', started_at=?, updated_at=? "
            "WHERE job_id=? AND status='queued'",
            (time.time(), time.time(), row["job_id"]),
        )
        connection.commit()
        return dict(row)


def _settle_quota(job: dict[str, Any], success: bool, usage_db: str) -> None:
    from usage_store import settle_reservation

    if job.get("quota_settled"):
        return
    settle_reservation(
        job["install_hash"],
        job["reservation_id"],
        success=success,
        db_path=usage_db,
    )
    with _db() as connection:
        connection.execute(
            "UPDATE firemotion_jobs SET quota_settled=1, updated_at=? WHERE job_id=?",
            (time.time(), job["job_id"]),
        )


def _reconcile_unsettled_reservations(usage_db: str) -> None:
    with _db() as connection:
        rows = connection.execute(
            "SELECT * FROM firemotion_jobs "
            "WHERE status IN ('completed','failed') AND quota_settled=0"
        ).fetchall()
    for row in rows:
        job = dict(row)
        try:
            _settle_quota(job, job["status"] == "completed", usage_db)
        except Exception:
            # Retry on the next maintenance pass if the usage store is unavailable.
            continue


def _run_worker(usage_db: str) -> None:
    # Uvicorn may be configured with multiple processes. A file lock makes the
    # queue globally single-worker across processes and is released on a crash.
    lock_handle = open(storage_root() / "worker.lock", "a+", encoding="utf-8")
    while True:
        try:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            time.sleep(_POLL_SECONDS)

    last_cleanup = 0.0
    while True:
        if time.time() - last_cleanup >= 300:
            try:
                _cleanup_expired_results()
                _reconcile_unsettled_reservations(usage_db)
            except Exception:
                pass
            last_cleanup = time.time()
        job = _claim_next_job()
        if job is None:
            time.sleep(_POLL_SECONDS)
            continue

        job_id = job["job_id"]
        now = time.time()
        remaining = max(0.0, job["deadline_at"] - now)
        extension = ".mp4" if job["output_format"] == "mp4" else ".zip"
        output_path = storage_root() / "results" / f"{job_id}{extension}"
        try:
            # A crash can occur after an output rename but before the completed
            # database update. Rebuild cleanly rather than failing on a stale file.
            output_path.unlink(missing_ok=True)
            if remaining <= 0:
                raise TimeoutError("The 30-hour generation deadline expired while queued")
            output = render_firemotion_to_path(
                job["prompt"],
                duration_seconds=job["duration_seconds"],
                output_format=job["output_format"],
                destination=output_path,
                timeout_seconds=min(MAX_JOB_SECONDS, int(remaining)),
            )
            with _db() as connection:
                connection.execute(
                    """
                    UPDATE firemotion_jobs
                    SET status='completed', prompt='', file_path=?, file_name=?, mime_type=?,
                        file_size=?, updated_at=?, completed_at=?, error_message=NULL
                    WHERE job_id=? AND status='running'
                    """,
                    (
                        str(output_path), output["file_name"], output["mime_type"],
                        output["size_bytes"], time.time(), time.time(), job_id,
                    ),
                )
            _settle_quota(job, True, usage_db)
        except Exception:
            try:
                output_path.unlink(missing_ok=True)
            except OSError:
                pass
            with _db() as connection:
                connection.execute(
                    "UPDATE firemotion_jobs SET status='failed', prompt='', error_message=?, "
                    "updated_at=?, completed_at=? WHERE job_id=?",
                    ("Не удалось завершить рендер. Проверь сервер и повтори попытку.",
                     time.time(), time.time(), job_id),
                )
            try:
                _settle_quota(job, False, usage_db)
            except Exception:
                # The durable reservation ID remains stored for administrative
                # reconciliation if the usage database is temporarily offline.
                pass


def start_worker(usage_db: str) -> None:
    global _worker_thread
    if not _store_initialized:
        initialize_job_store()
    with _worker_lock:
        if _worker_thread is not None and _worker_thread.is_alive():
            return
        _worker_thread = threading.Thread(
            target=_run_worker,
            args=(usage_db,),
            name="firemotion-job-worker",
            daemon=True,
        )
        _worker_thread.start()


def _expire_overdue_queued_jobs(now: float | None = None) -> int:
    """Fail queued jobs once their fixed 30-hour deadline has elapsed."""
    current = time.time() if now is None else float(now)
    message = "Истекли 30 часов с момента постановки задания в очередь."
    with _db() as connection:
        cursor = connection.execute(
            """
            UPDATE firemotion_jobs
            SET status='failed', prompt='', error_message=?, updated_at=?, completed_at=?
            WHERE status='queued' AND deadline_at <= ?
            """,
            (message, current, current, current),
        )
        return int(cursor.rowcount)


def get_job(job_id: str, install_hash: str) -> dict[str, Any] | None:
    if not job_id or len(job_id) != 32 or any(ch not in "0123456789abcdef" for ch in job_id):
        return None
    _expire_overdue_queued_jobs()
    with _db() as connection:
        row = connection.execute(
            "SELECT * FROM firemotion_jobs WHERE job_id=? AND install_hash=?",
            (job_id, install_hash),
        ).fetchone()
    if row is None:
        return None
    item = dict(row)
    result = {
        "job_id": item["job_id"],
        "status": item["status"],
        "duration_seconds": item["duration_seconds"],
        "output_format": item["output_format"],
        "created_at": item["created_at"],
        "updated_at": item["updated_at"],
        "deadline_at": item["deadline_at"],
        "progress_percent": 100 if item["status"] == "completed" else 0,
        "file_name": item["file_name"],
        "mime_type": item["mime_type"],
        "file_size": item["file_size"],
    }
    if item["status"] == "failed":
        result["error"] = item["error_message"] or "Рендер завершился с ошибкой."
    return result


def get_download(job_id: str, install_hash: str) -> dict[str, Any] | None:
    if not job_id or len(job_id) != 32 or any(ch not in "0123456789abcdef" for ch in job_id):
        return None
    with _db() as connection:
        row = connection.execute(
            "SELECT status, file_path, file_name, mime_type, file_size "
            "FROM firemotion_jobs WHERE job_id=? AND install_hash=?",
            (job_id, install_hash),
        ).fetchone()
    if row is None or row["status"] != "completed" or not row["file_path"]:
        return None
    root = storage_root().resolve()
    candidate = Path(row["file_path"]).resolve()
    if root not in candidate.parents or not candidate.is_file():
        return None
    return {
        "path": candidate,
        "file_name": Path(row["file_name"] or candidate.name).name,
        "mime_type": row["mime_type"] or "application/octet-stream",
        "file_size": row["file_size"],
    }
