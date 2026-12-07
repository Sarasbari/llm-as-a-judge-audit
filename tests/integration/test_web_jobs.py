"""Integration tests for Phase 2 durable worker, migrations, and annotation sessions."""

import asyncio
import shutil
import sqlite3
from pathlib import Path

import pytest

from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.web_jobs.repository import WebJobsRepository
from judge_audit.web_jobs.worker import WebWorker


def test_migration_preserves_populated_database_copy(tmp_path: Path) -> None:
    source_db = Path("results/judge_audit.db")
    if not source_db.exists():
        pytest.skip("Populated results/judge_audit.db not present")

    copy_db = tmp_path / "judge_audit_copy.db"
    shutil.copy2(source_db, copy_db)

    def _counts(path: Path) -> dict[str, int]:
        conn = sqlite3.connect(path)
        try:
            tables = [
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                )
            ]
            return {t: int(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]) for t in tables}
        finally:
            conn.close()

    before = _counts(copy_db)
    AuditDatabase(copy_db)  # Runs idempotent init_schema()
    after = _counts(copy_db)

    for table, count in before.items():
        assert after[table] == count

    for new_table in ("web_jobs", "run_events", "annotation_sessions", "dataset_versions"):
        assert new_table in after


def test_job_idempotency_lease_recovery_and_control_transitions(tmp_path: Path) -> None:
    db = AuditDatabase(tmp_path / "jobs.db")
    db.create_run(run_id="r_job", run_type="generate", config_snapshot={})
    repo = WebJobsRepository(db)

    job1, created1 = repo.enqueue_job(
        run_id="r_job",
        job_type="generate",
        payload={"limit": 2, "use_mock": True},
        idempotency_key="idem-123",
        progress_total=2,
    )
    job2, created2 = repo.enqueue_job(
        run_id="r_job",
        job_type="generate",
        payload={"limit": 2, "use_mock": True},
        idempotency_key="idem-123",
        progress_total=2,
    )
    assert created1 is True
    assert created2 is False
    assert job1.job_id == job2.job_id

    claimed = repo.claim_next_job(worker_id="w1", lease_seconds=10)
    assert claimed is not None
    assert claimed.state == "running"
    assert claimed.attempt_number == 1

    # Simulate lease expiration recovery
    recovered = repo.requeue_expired_leases(now_utc="2099-01-01T00:00:00+00:00")
    assert recovered == 1
    reclaimed = repo.claim_next_job(worker_id="w2", lease_seconds=60)
    assert reclaimed is not None
    assert reclaimed.attempt_number == 2

    # Request pause -> worker honors control signal cleanly
    paused_req = repo.request_control(job_id=reclaimed.job_id, signal="pause")
    assert paused_req.control_signal == "pause"

    sig = repo.heartbeat_job(job_id=reclaimed.job_id, worker_id="w2")
    assert sig == "pause"
    paused_job = repo.transition_job(
        job_id=reclaimed.job_id,
        target_state="paused",
        event_type="job_paused",
    )
    assert paused_job.state == "paused"

    cancelled = repo.request_control(job_id=paused_job.job_id, signal="cancel")
    assert cancelled.state == "cancelled"

    events = repo.list_run_events(run_id="r_job")
    assert [e.event_type for e in events] == [
        "job_queued",
        "job_started",
        "job_lease_requeued",
        "job_started",
        "job_paused",
        "job_cancelled",
    ]


def test_worker_executes_generation_and_judging_end_to_end(tmp_path: Path) -> None:
    db = AuditDatabase(tmp_path / "worker.db")
    db.create_run(run_id="r_wrk", run_type="generate", config_snapshot={})
    repo = WebJobsRepository(db)

    repo.enqueue_job(
        run_id="r_wrk",
        job_type="generate",
        payload={"limit": 2, "use_mock": True},
        idempotency_key="w-gen-1",
    )
    repo.enqueue_job(
        run_id="r_wrk",
        job_type="judge_baseline",
        payload={"limit": 2, "role": "judge_c", "use_mock": True},
        idempotency_key="w-judge-1",
    )

    worker = WebWorker(db=db, worker_id="test-worker")
    j1 = asyncio.run(worker.run_once())
    j2 = asyncio.run(worker.run_once())
    j3 = asyncio.run(worker.run_once())

    assert j1 is not None and j1.state == "completed"
    assert j2 is not None and j2.state == "completed"
    assert j3 is None
    assert len(db.get_candidate_pairs_for_run("r_wrk")) == 2
    assert len(db.get_judge_evaluations(run_id="r_wrk")) == 2


def test_annotation_session_single_submit_and_expiry(tmp_path: Path) -> None:
    db = AuditDatabase(tmp_path / "sess.db")
    db.upsert_item(item_id="q1", track="track_a", payload={"question": "Q1"})
    repo = WebJobsRepository(db)

    sess = repo.create_annotation_session(
        run_id="r1",
        item_id="q1",
        is_regrade=False,
        presentation_order=("B", "A"),
        identity_mapping={"Option 1": "generator_b", "Option 2": "generator_a"},
        ttl_seconds=3600,
    )
    claimed = repo.claim_annotation_session_for_submit(session_id=sess.session_id)
    assert claimed.state == "submitted"

    with pytest.raises(ValueError, match="already submitted"):
        repo.claim_annotation_session_for_submit(session_id=sess.session_id)

    expired = repo.create_annotation_session(
        run_id="r1",
        item_id="q1",
        is_regrade=False,
        presentation_order=("A", "B"),
        identity_mapping={"Option 1": "generator_a", "Option 2": "generator_b"},
        ttl_seconds=60,
    )
    with pytest.raises(ValueError, match="expired"):
        repo.claim_annotation_session_for_submit(
            session_id=expired.session_id,
            now_utc="2099-01-01T00:00:00+00:00",
        )
