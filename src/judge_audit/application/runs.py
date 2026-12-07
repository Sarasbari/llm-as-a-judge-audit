"""Run management and database initialization application services."""

import json
from pathlib import Path
from typing import Any

from judge_audit.infrastructure.db import AuditDatabase


def init_database(*, db_path: Path) -> Path:
    """Initialize SQLite schema at db_path without altering existing records."""
    AuditDatabase(db_path)
    return db_path


def list_runs(*, db: AuditDatabase, limit: int = 50) -> list[dict[str, Any]]:
    """Return persisted experiment runs ordered newest first."""
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT run_id, run_type, config_snapshot_json, status,
                   created_at_utc, completed_at_utc
            FROM experiment_runs
            ORDER BY created_at_utc DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [
        {
            "run_id": row["run_id"],
            "run_type": row["run_type"],
            "status": row["status"],
            "config_snapshot": json.loads(row["config_snapshot_json"]),
            "created_at_utc": row["created_at_utc"],
            "completed_at_utc": row["completed_at_utc"],
        }
        for row in rows
    ]


def get_run_detail(*, db: AuditDatabase, run_id: str) -> dict[str, Any] | None:
    """Return detailed run record, usage totals, and evaluation counts."""
    with db.connect() as conn:
        row = conn.execute(
            """
            SELECT run_id, run_type, config_snapshot_json, status,
                   created_at_utc, completed_at_utc
            FROM experiment_runs
            WHERE run_id = ?
            """,
            (run_id,),
        ).fetchone()
    if row is None:
        return None
    usage = db.get_run_usage_totals(run_id)
    role_usage = db.get_role_usage_and_latency(run_id)
    evals = db.get_judge_evaluations(run_id=run_id)
    pairs = db.get_candidate_pairs_for_run(run_id)
    return {
        "run_id": row["run_id"],
        "run_type": row["run_type"],
        "status": row["status"],
        "config_snapshot": json.loads(row["config_snapshot_json"]),
        "created_at_utc": row["created_at_utc"],
        "completed_at_utc": row["completed_at_utc"],
        "candidate_pair_count": len(pairs),
        "judge_evaluation_count": len(evals),
        "usage": usage,
        "role_usage": role_usage,
    }
