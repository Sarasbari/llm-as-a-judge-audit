"""SQLite repository for durable web jobs, run events, annotation sessions, and dataset versions."""

import json
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, cast

from judge_audit.infrastructure.db import AuditDatabase, utc_now_iso
from judge_audit.web_jobs.models import (
    ControlSignal,
    DatasetVersionRecord,
    JobState,
    JobType,
    RunEvent,
    ServerAnnotationSession,
    SessionState,
    WebJob,
    validate_job_transition,
)


def _row_to_job(row: sqlite3.Row) -> WebJob:
    return WebJob(
        job_id=str(row["job_id"]),
        run_id=str(row["run_id"]),
        job_type=cast(JobType, str(row["job_type"])),
        payload=json.loads(row["payload_json"]),
        state=cast(JobState, str(row["state"])),
        idempotency_key=str(row["idempotency_key"]),
        attempt_number=int(row["attempt_number"]),
        worker_id=row["worker_id"],
        lease_expires_at_utc=row["lease_expires_at_utc"],
        heartbeat_at_utc=row["heartbeat_at_utc"],
        progress_completed=int(row["progress_completed"]),
        progress_total=row["progress_total"],
        control_signal=cast(ControlSignal | None, row["control_signal"]),
        error=json.loads(row["error_json"]) if row["error_json"] else None,
        created_at_utc=str(row["created_at_utc"]),
        updated_at_utc=str(row["updated_at_utc"]),
    )


class WebJobsRepository:
    """Repository managing durable jobs, ordered SSE events, and private annotation sessions."""

    def __init__(self, db: AuditDatabase) -> None:
        self._db = db

    def enqueue_job(
        self,
        *,
        run_id: str,
        job_type: JobType,
        payload: dict[str, Any],
        idempotency_key: str,
        progress_total: int | None = None,
    ) -> tuple[WebJob, bool]:
        """Enqueue a job idempotently; return (job, created_new)."""
        now = utc_now_iso()
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        with self._db.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM web_jobs WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if existing is not None:
                return _row_to_job(existing), False

            conn.execute(
                """
                INSERT INTO web_jobs (
                    job_id, run_id, job_type, payload_json, state, idempotency_key,
                    attempt_number, progress_completed, progress_total,
                    created_at_utc, updated_at_utc
                ) VALUES (?, ?, ?, ?, 'queued', ?, 0, 0, ?, ?, ?)
                """,
                (
                    job_id,
                    run_id,
                    job_type,
                    json.dumps(payload, sort_keys=True),
                    idempotency_key,
                    progress_total,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO run_events (run_id, job_id, event_type, payload_json, created_at_utc)
                VALUES (?, ?, 'job_queued', ?, ?)
                """,
                (run_id, job_id, json.dumps({"job_type": job_type}), now),
            )
            row = conn.execute("SELECT * FROM web_jobs WHERE job_id = ?", (job_id,)).fetchone()
            assert row is not None
            return _row_to_job(row), True

    def get_job(self, job_id: str) -> WebJob | None:
        """Fetch a job by job_id."""
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM web_jobs WHERE job_id = ?", (job_id,)).fetchone()
        return _row_to_job(row) if row is not None else None

    def list_jobs_for_run(self, run_id: str) -> list[WebJob]:
        """Return all jobs associated with a run_id."""
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM web_jobs WHERE run_id = ? ORDER BY created_at_utc ASC",
                (run_id,),
            ).fetchall()
        return [_row_to_job(r) for r in rows]

    def claim_next_job(self, *, worker_id: str, lease_seconds: int = 120) -> WebJob | None:
        """Atomically claim the oldest queued job for execution."""
        now_dt = datetime.now(UTC)
        now = now_dt.isoformat()
        lease_exp = (now_dt + timedelta(seconds=lease_seconds)).isoformat()

        with self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM web_jobs
                WHERE state = 'queued'
                ORDER BY created_at_utc ASC
                LIMIT 1
                """
            ).fetchone()
            if row is None:
                return None

            job = _row_to_job(row)
            validate_job_transition(job.state, "running")
            conn.execute(
                """
                UPDATE web_jobs
                SET state = 'running',
                    attempt_number = attempt_number + 1,
                    worker_id = ?,
                    heartbeat_at_utc = ?,
                    lease_expires_at_utc = ?,
                    control_signal = NULL,
                    updated_at_utc = ?
                WHERE job_id = ? AND state = 'queued'
                """,
                (worker_id, now, lease_exp, now, job.job_id),
            )
            conn.execute(
                """
                INSERT INTO run_events (run_id, job_id, event_type, payload_json, created_at_utc)
                VALUES (?, ?, 'job_started', ?, ?)
                """,
                (
                    job.run_id,
                    job.job_id,
                    json.dumps({"worker_id": worker_id, "attempt": job.attempt_number + 1}),
                    now,
                ),
            )
            updated = conn.execute(
                "SELECT * FROM web_jobs WHERE job_id = ?", (job.job_id,)
            ).fetchone()
            assert updated is not None
            return _row_to_job(updated)

    def heartbeat_job(
        self,
        *,
        job_id: str,
        worker_id: str,
        lease_seconds: int = 120,
        progress_completed: int | None = None,
    ) -> ControlSignal | None:
        """Extend lease and update progress; return active control signal if requested."""
        now_dt = datetime.now(UTC)
        now = now_dt.isoformat()
        lease_exp = (now_dt + timedelta(seconds=lease_seconds)).isoformat()
        with self._db.connect() as conn:
            if progress_completed is not None:
                conn.execute(
                    """
                    UPDATE web_jobs
                    SET heartbeat_at_utc = ?, lease_expires_at_utc = ?,
                        progress_completed = ?, updated_at_utc = ?
                    WHERE job_id = ? AND worker_id = ? AND state = 'running'
                    """,
                    (now, lease_exp, progress_completed, now, job_id, worker_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE web_jobs
                    SET heartbeat_at_utc = ?, lease_expires_at_utc = ?, updated_at_utc = ?
                    WHERE job_id = ? AND worker_id = ? AND state = 'running'
                    """,
                    (now, lease_exp, now, job_id, worker_id),
                )
            row = conn.execute(
                "SELECT control_signal FROM web_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
        if row is None or row["control_signal"] is None:
            return None
        return cast(ControlSignal, str(row["control_signal"]))

    def request_control(self, *, job_id: str, signal: ControlSignal) -> WebJob:
        """Request pause or cancel; queued/paused jobs cancel immediately."""
        now = utc_now_iso()
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM web_jobs WHERE job_id = ?", (job_id,)).fetchone()
            if row is None:
                raise KeyError(f"Unknown job_id: {job_id}")
            job = _row_to_job(row)

            if signal == "cancel" and job.state in {"queued", "paused"}:
                validate_job_transition(job.state, "cancelled")
                conn.execute(
                    """
                    UPDATE web_jobs
                    SET state = 'cancelled', control_signal = NULL, updated_at_utc = ?
                    WHERE job_id = ?
                    """,
                    (now, job_id),
                )
                conn.execute(
                    """
                    INSERT INTO run_events (
                        run_id, job_id, event_type, payload_json, created_at_utc
                    )
                    VALUES (?, ?, 'job_cancelled', '{}', ?)
                    """,
                    (job.run_id, job_id, now),
                )
            elif job.state == "running":
                conn.execute(
                    "UPDATE web_jobs SET control_signal = ?, updated_at_utc = ? WHERE job_id = ?",
                    (signal, now, job_id),
                )
            elif signal == "pause" and job.state == "paused":
                pass
            else:
                raise ValueError(f"Cannot apply signal '{signal}' to job in state '{job.state}'")

            updated = conn.execute("SELECT * FROM web_jobs WHERE job_id = ?", (job_id,)).fetchone()
            assert updated is not None
            return _row_to_job(updated)

    def transition_job(
        self,
        *,
        job_id: str,
        target_state: JobState,
        event_type: str,
        event_payload: dict[str, Any] | None = None,
        progress_completed: int | None = None,
        error: dict[str, Any] | None = None,
    ) -> WebJob:
        """Validate and persist a durable job state transition plus run_event."""
        now = utc_now_iso()
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM web_jobs WHERE job_id = ?", (job_id,)).fetchone()
            if row is None:
                raise KeyError(f"Unknown job_id: {job_id}")
            job = _row_to_job(row)
            validate_job_transition(job.state, target_state)

            new_progress = (
                progress_completed if progress_completed is not None else job.progress_completed
            )
            clear_worker = target_state in {"queued", "paused", "completed", "failed", "cancelled"}
            conn.execute(
                """
                UPDATE web_jobs
                SET state = ?,
                    worker_id = CASE WHEN ? THEN NULL ELSE worker_id END,
                    lease_expires_at_utc = CASE WHEN ? THEN NULL ELSE lease_expires_at_utc END,
                    control_signal = NULL,
                    progress_completed = ?,
                    error_json = ?,
                    updated_at_utc = ?
                WHERE job_id = ?
                """,
                (
                    target_state,
                    int(clear_worker),
                    int(clear_worker),
                    new_progress,
                    json.dumps(error, sort_keys=True) if error is not None else None,
                    now,
                    job_id,
                ),
            )
            conn.execute(
                """
                INSERT INTO run_events (run_id, job_id, event_type, payload_json, created_at_utc)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    job.run_id,
                    job_id,
                    event_type,
                    json.dumps(event_payload or {}, sort_keys=True),
                    now,
                ),
            )
            updated = conn.execute("SELECT * FROM web_jobs WHERE job_id = ?", (job_id,)).fetchone()
            assert updated is not None
            return _row_to_job(updated)

    def requeue_expired_leases(self, *, now_utc: str | None = None) -> int:
        """Recover jobs stuck in 'running' whose worker lease expired."""
        now = now_utc or utc_now_iso()
        with self._db.connect() as conn:
            stale = conn.execute(
                """
                SELECT job_id, run_id FROM web_jobs
                WHERE state = 'running'
                  AND lease_expires_at_utc IS NOT NULL
                  AND lease_expires_at_utc <= ?
                """,
                (now,),
            ).fetchall()
            for row in stale:
                conn.execute(
                    """
                    UPDATE web_jobs
                    SET state = 'queued', worker_id = NULL, lease_expires_at_utc = NULL,
                        control_signal = NULL, updated_at_utc = ?
                    WHERE job_id = ?
                    """,
                    (now, row["job_id"]),
                )
                conn.execute(
                    """
                    INSERT INTO run_events (
                        run_id, job_id, event_type, payload_json, created_at_utc
                    )
                    VALUES (?, ?, 'job_lease_requeued', '{}', ?)
                    """,
                    (row["run_id"], row["job_id"], now),
                )
        return len(stale)

    def append_run_event(
        self,
        *,
        run_id: str,
        event_type: str,
        payload: dict[str, Any],
        job_id: str | None = None,
    ) -> int:
        """Append an ordered event for a run and return its event_id."""
        now = utc_now_iso()
        with self._db.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO run_events (run_id, job_id, event_type, payload_json, created_at_utc)
                VALUES (?, ?, ?, ?, ?)
                """,
                (run_id, job_id, event_type, json.dumps(payload, sort_keys=True), now),
            )
            assert cur.lastrowid is not None
            return int(cur.lastrowid)

    def list_run_events(self, *, run_id: str, after_event_id: int = 0) -> list[RunEvent]:
        """Fetch ordered run_events strictly after after_event_id."""
        with self._db.connect() as conn:
            rows = conn.execute(
                """
                SELECT event_id, run_id, job_id, event_type, payload_json, created_at_utc
                FROM run_events
                WHERE run_id = ? AND event_id > ?
                ORDER BY event_id ASC
                """,
                (run_id, after_event_id),
            ).fetchall()
        return [
            RunEvent(
                event_id=int(r["event_id"]),
                run_id=str(r["run_id"]),
                job_id=r["job_id"],
                event_type=str(r["event_type"]),
                payload=json.loads(r["payload_json"]),
                created_at_utc=str(r["created_at_utc"]),
            )
            for r in rows
        ]

    def create_annotation_session(
        self,
        *,
        run_id: str,
        item_id: str,
        is_regrade: bool,
        presentation_order: tuple[Literal["A", "B"], Literal["A", "B"]],
        identity_mapping: dict[str, str],
        ttl_seconds: int = 3600,
    ) -> ServerAnnotationSession:
        """Persist a private blind annotation session with server-only identity_mapping."""
        now_dt = datetime.now(UTC)
        now = now_dt.isoformat()
        expires = (now_dt + timedelta(seconds=ttl_seconds)).isoformat()
        session_id = f"sess_{uuid.uuid4().hex[:16]}"
        with self._db.connect() as conn:
            conn.execute(
                """
                INSERT INTO annotation_sessions (
                    session_id, run_id, item_id, is_regrade,
                    presentation_order_json, identity_mapping_json,
                    state, expires_at_utc, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?)
                """,
                (
                    session_id,
                    run_id,
                    item_id,
                    int(is_regrade),
                    json.dumps(list(presentation_order)),
                    json.dumps(identity_mapping, sort_keys=True),
                    expires,
                    now,
                ),
            )
        return ServerAnnotationSession(
            session_id=session_id,
            run_id=run_id,
            item_id=item_id,
            is_regrade=is_regrade,
            presentation_order=presentation_order,
            identity_mapping=identity_mapping,
            state="open",
            expires_at_utc=expires,
            created_at_utc=now,
            submitted_at_utc=None,
        )

    def get_annotation_session(self, session_id: str) -> ServerAnnotationSession | None:
        """Fetch a server-side annotation session by ID."""
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM annotation_sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        if row is None:
            return None
        order_list = json.loads(row["presentation_order_json"])
        order_pair = cast(
            tuple[Literal["A", "B"], Literal["A", "B"]],
            (str(order_list[0]), str(order_list[1])),
        )
        return ServerAnnotationSession(
            session_id=str(row["session_id"]),
            run_id=str(row["run_id"]),
            item_id=str(row["item_id"]),
            is_regrade=bool(row["is_regrade"]),
            presentation_order=order_pair,
            identity_mapping=json.loads(row["identity_mapping_json"]),
            state=cast(SessionState, str(row["state"])),
            expires_at_utc=str(row["expires_at_utc"]),
            created_at_utc=str(row["created_at_utc"]),
            submitted_at_utc=row["submitted_at_utc"],
        )

    def claim_annotation_session_for_submit(
        self,
        *,
        session_id: str,
        now_utc: str | None = None,
    ) -> ServerAnnotationSession:
        """Atomically mark an open, unexpired annotation session as submitted."""
        now = now_utc or utc_now_iso()
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM annotation_sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if row is None:
                raise KeyError(f"Unknown annotation session: {session_id}")
            if row["state"] == "submitted":
                raise ValueError("Annotation session already submitted")
            if row["state"] == "expired" or str(row["expires_at_utc"]) <= now:
                conn.execute(
                    "UPDATE annotation_sessions SET state = 'expired' WHERE session_id = ?",
                    (session_id,),
                )
                raise ValueError("Annotation session has expired")

            conn.execute(
                """
                UPDATE annotation_sessions
                SET state = 'submitted', submitted_at_utc = ?
                WHERE session_id = ? AND state = 'open'
                """,
                (now, session_id),
            )
            updated = conn.execute(
                "SELECT * FROM annotation_sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            assert updated is not None
        sess = self.get_annotation_session(session_id)
        assert sess is not None
        return sess

    def register_dataset_version(
        self,
        *,
        dataset_id: str,
        track: str,
        filename: str,
        sha256: str,
        record_count: int,
        provenance: dict[str, Any],
        artifact_path: str,
    ) -> DatasetVersionRecord:
        """Persist an immutable uploaded dataset version."""
        version_id = f"{dataset_id}_{sha256[:12]}"
        now = utc_now_iso()
        with self._db.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM dataset_versions WHERE dataset_id = ? AND sha256 = ?",
                (dataset_id, sha256),
            ).fetchone()
            if existing is not None:
                return DatasetVersionRecord(
                    version_id=str(existing["version_id"]),
                    dataset_id=str(existing["dataset_id"]),
                    track=str(existing["track"]),
                    filename=str(existing["filename"]),
                    sha256=str(existing["sha256"]),
                    record_count=int(existing["record_count"]),
                    provenance=json.loads(existing["provenance_json"]),
                    artifact_path=str(existing["artifact_path"]),
                    created_at_utc=str(existing["created_at_utc"]),
                )

            conn.execute(
                """
                INSERT INTO dataset_versions (
                    version_id, dataset_id, track, filename, sha256,
                    record_count, provenance_json, artifact_path, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    version_id,
                    dataset_id,
                    track,
                    filename,
                    sha256,
                    record_count,
                    json.dumps(provenance, sort_keys=True),
                    artifact_path,
                    now,
                ),
            )
        return DatasetVersionRecord(
            version_id=version_id,
            dataset_id=dataset_id,
            track=track,
            filename=filename,
            sha256=sha256,
            record_count=record_count,
            provenance=provenance,
            artifact_path=artifact_path,
            created_at_utc=now,
        )

    def list_dataset_versions(self) -> list[DatasetVersionRecord]:
        """List registered immutable dataset versions."""
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM dataset_versions ORDER BY created_at_utc DESC"
            ).fetchall()
        return [
            DatasetVersionRecord(
                version_id=str(r["version_id"]),
                dataset_id=str(r["dataset_id"]),
                track=str(r["track"]),
                filename=str(r["filename"]),
                sha256=str(r["sha256"]),
                record_count=int(r["record_count"]),
                provenance=json.loads(r["provenance_json"]),
                artifact_path=str(r["artifact_path"]),
                created_at_utc=str(r["created_at_utc"]),
            )
            for r in rows
        ]
