"""Overview dashboard summary service backed strictly by SQLite records."""

from typing import Any

from judge_audit.application.runs import list_runs
from judge_audit.infrastructure.db import AuditDatabase


def get_dashboard_summary(*, db: AuditDatabase) -> dict[str, Any]:
    """Return factual overview counters and recent runs without fabricating metrics."""
    with db.connect() as conn:
        counts_row = conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM experiment_runs) AS total_runs,
                (SELECT COUNT(*) FROM items) AS total_items,
                (SELECT COUNT(*) FROM candidate_responses) AS total_candidates,
                (SELECT COUNT(*) FROM judge_evaluations) AS total_evaluations,
                (SELECT COUNT(*) FROM human_annotations WHERE is_regrade = 0)
                    AS total_human_annotations,
                (SELECT COUNT(*) FROM model_calls WHERE cache_hit = 0) AS total_network_calls
            """
        ).fetchone()
    recent_runs = list_runs(db=db, limit=10)
    return {
        "total_runs": int(counts_row["total_runs"]),
        "total_items": int(counts_row["total_items"]),
        "total_candidates": int(counts_row["total_candidates"]),
        "total_evaluations": int(counts_row["total_evaluations"]),
        "total_human_annotations": int(counts_row["total_human_annotations"]),
        "total_network_calls": int(counts_row["total_network_calls"]),
        "recent_runs": recent_runs,
    }
