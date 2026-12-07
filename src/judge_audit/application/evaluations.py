"""Evaluation record and failure inspection application service."""

import json
from typing import Any

from judge_audit.infrastructure.db import AuditDatabase


def get_evaluation_detail(*, db: AuditDatabase, evaluation_id: int) -> dict[str, Any] | None:
    """Return full inspection payload for a single judge_evaluations row ID."""
    with db.connect() as conn:
        row = conn.execute(
            "SELECT * FROM judge_evaluations WHERE id = ?",
            (evaluation_id,),
        ).fetchone()
        if row is None:
            return None

        item_row = conn.execute(
            "SELECT track, payload_json FROM items WHERE item_id = ?",
            (row["item_id"],),
        ).fetchone()
        human_row = conn.execute(
            """
            SELECT annotation_id, derived_winner, justification, created_at_utc
            FROM human_annotations
            WHERE item_id = ? AND is_regrade = 0
            ORDER BY id DESC
            LIMIT 1
            """,
            (row["item_id"],),
        ).fetchone()
        call_rows = conn.execute(
            """
            SELECT id, purpose, provider, model_id, returned_model_version,
                   attempt_number, cache_hit, status, status_code,
                   prompt_tokens, completion_tokens, latency_ms,
                   estimated_cost_usd, cost_known, request_id, error_message, created_at_utc
            FROM model_calls
            WHERE run_id = ? AND item_id = ?
            ORDER BY id ASC
            """,
            (row["run_id"], row["item_id"]),
        ).fetchall()

    return {
        "evaluation_id": int(row["id"]),
        "run_id": row["run_id"],
        "item_id": row["item_id"],
        "judge_role": row["judge_role"],
        "condition": row["condition"],
        "presentation_order": row["presentation_order"],
        "raw_output": row["raw_output"],
        "raw_json_valid": bool(row["raw_json_valid"]),
        "pydantic_valid": bool(row["pydantic_valid"]),
        "repair_attempted": bool(row["repair_attempted"]),
        "repair_succeeded": bool(row["repair_succeeded"]),
        "scores": json.loads(row["scores_json"]) if row["scores_json"] else None,
        "proposed_winner": row["proposed_winner"],
        "derived_winner": row["derived_winner"],
        "created_at_utc": row["created_at_utc"],
        "item": (
            {
                "track": item_row["track"],
                "payload": json.loads(item_row["payload_json"]),
            }
            if item_row
            else None
        ),
        "human_annotation": dict(human_row) if human_row else None,
        "model_calls": [dict(c) for c in call_rows],
    }
